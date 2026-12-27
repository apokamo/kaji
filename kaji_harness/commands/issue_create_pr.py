"""``kaji issue criteria`` and ``kaji issue create-pr`` (Issue #800, #815).

``criteria`` gives the reviewer the completion criteria and their digest. ``create-pr`` checks
that the version and the criteria are the ones that ``review-code`` / ``verify-code`` passed,
updates the Issue body, pushes exactly that version, and creates the PR from it. It does not
decide whether the workflow needs these checks: the caller gives ``--no-code-review`` when
``pr_requires_code_review`` is false.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from kaji_harness.close_follow_up import FollowUpError, read_checks
from kaji_harness.commands.exit_codes import EXIT_INVALID_INPUT, EXIT_OK, EXIT_RUNTIME_ERROR
from kaji_harness.commands.issue_body import set_pr_note, update_issue_body
from kaji_harness.commands.output import _emit_json, _read_body_arg
from kaji_harness.completion_criteria import check_criteria, read_criteria
from kaji_harness.config import KajiConfig
from kaji_harness.design_dir import LEGACY_DESIGN_DIR
from kaji_harness.errors import (
    HarnessError,
    VerdictMarkerMalformedError,
    VerdictMarkerMetaMissingError,
    VerdictMarkerNotFoundError,
)
from kaji_harness.providers import IssueProvider, normalize_id
from kaji_harness.providers.context import read_worktree_note, set_design_note_line
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.verdict_history import PassedReview, resolve_passed_review

#: Every ``result`` of ``create-pr``. The names from ``created`` on mean that the PR exists.
CreatePrResult = Literal[
    "invalid_pr_body",
    "blocked",
    "issue_not_updated",
    "issue_unconfirmed",
    "not_pushed",
    "create_failed",
    "created_version_unconfirmed",
    "created_issue_not_updated",
    "created_issue_unconfirmed",
    "created",
]

_RETRY = "run the same command again"

# The source of the rule: docs/dev/shared_skill_rules.md, "Auto-close keyword avoidance".
_CLOSES_AN_ISSUE = re.compile(
    r"\b(?:clos(?:e[sd]?|ing)|fix(?:e[sd]|ing)?|resolv(?:e[sd]?|ing)|implement(?:s|ing|ed)?)"
    r"(?:\s*:?\s*#[0-9]"
    r"|(?:\s*:\s*|\s+)(?:[\w.-]+/[\w.-]+#|https?://github\.com/[^/\s]+/[^/\s]+/issues/)[0-9])",
    re.IGNORECASE,
)


class _StopError(HarnessError):
    """``create-pr`` cannot go on.

    Attributes:
        next_action: What to do next.
        result: The ``result`` to print.
    """

    def __init__(
        self, reason: str, next_action: str, *, result: CreatePrResult = "blocked"
    ) -> None:
        self.next_action = next_action
        self.result = result
        super().__init__(reason)


@dataclass(frozen=True)
class _Request:
    """The arguments of ``create-pr``, with the settings filled in."""

    issue_id: str
    worktree: Path
    title: str
    body: str
    base: str
    code_review: bool
    remote: str
    design_dir: str


@dataclass
class _Progress:
    """What is done so far. ``None`` means not known."""

    issue_id: str
    done: list[str] = field(default_factory=list)
    head: str | None = None
    branch: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class _Plan:
    """What to write and push after every check has passed."""

    head: str
    branch: str
    before: str
    after: str


def handle_issue_criteria(provider: IssueProvider, rest: list[str]) -> int:
    """``kaji issue criteria <id>``: print the completion criteria that a review must compare.

    Args:
        provider: Active provider implementation.
        rest: Arguments after ``kaji issue criteria``.

    Returns:
        ``EXIT_OK`` with one JSON line; otherwise a non-zero code and an empty stdout.
    """
    parser = argparse.ArgumentParser(prog="kaji issue criteria", add_help=True)
    parser.add_argument("issue_id", type=str)
    namespace = parser.parse_args(rest)
    try:
        issue_id = normalize_id(namespace.issue_id)
    except ValueError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT
    try:
        criteria = read_criteria(provider.view_issue(issue_id).body)
    except GitHubProviderError as exc:
        _report(str(exc), _RETRY)
        return EXIT_RUNTIME_ERROR
    except FollowUpError as exc:
        _report(str(exc), exc.fix)
        return EXIT_RUNTIME_ERROR
    return _emit_json(
        {"issue": issue_id, "digest": criteria.digest, "text": criteria.text}, jq_expr=None
    )


def handle_issue_create_pr(config: KajiConfig, provider: IssueProvider, rest: list[str]) -> int:
    """``kaji issue create-pr <id> --worktree PATH --title TEXT --body-file PATH``.

    Args:
        config: Loaded configuration (the design directory, the remote and the base branch).
        provider: Active provider implementation.
        rest: Arguments after ``kaji issue create-pr``.

    Returns:
        ``EXIT_OK`` for ``created``, ``EXIT_RUNTIME_ERROR`` for every other ``result``,
        ``EXIT_INVALID_INPUT`` (no JSON) for bad arguments.
    """
    try:
        request = _parse_request(config, rest)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT
    progress = _Progress(request.issue_id)
    result: CreatePrResult = "created"
    try:
        _create_pr(provider, request, progress)
    except _StopError as exc:
        _report(str(exc), exc.next_action)
        result = exc.result
    payload = {
        "issue": progress.issue_id,
        "result": result,
        "done": progress.done,
        "head": progress.head,
        "branch": progress.branch,
        "pr": f"gh:{_pr_number(progress.url)}" if progress.url else None,
        "url": progress.url,
    }
    _emit_json(payload, jq_expr=None)
    return EXIT_OK if result == "created" else EXIT_RUNTIME_ERROR


def find_closing_errors(body: str, issue_id: str) -> list[str]:
    """Return how the PR body breaks the rule for text that closes an Issue.

    The body needs exactly one line that is only ``Closes #<issue_id>``, and nothing else in it may
    close an Issue.

    Args:
        body: The PR body.
        issue_id: Normalized Issue ID.

    Returns:
        One message per problem; empty when the body is right.
    """
    required = f"Closes #{issue_id}"
    lines = [line.rstrip() for line in body.split("\n")]
    count = lines.count(required)
    errors = []
    if count != 1:
        errors.append(f"the PR body needs exactly one line that is only '{required}', not {count}")
    errors.extend(
        f"this line of the PR body also closes an Issue: {line.strip()}"
        for line in lines
        if line != required and _CLOSES_AN_ISSUE.search(line)
    )
    return errors


def _parse_request(config: KajiConfig, rest: list[str]) -> _Request:
    """Read the arguments and the settings.

    Raises:
        ValueError: An argument is not usable.
        OSError: The body file cannot be read.
    """
    parser = argparse.ArgumentParser(prog="kaji issue create-pr", add_help=True)
    parser.add_argument("issue_id", type=str)
    parser.add_argument("--worktree", required=True, type=Path, help="Worktree to push from.")
    parser.add_argument("--title", required=True, type=str)
    parser.add_argument(
        "--body-file", required=True, type=str, help="File with the PR body ('-': standard input)."
    )
    parser.add_argument("--base", type=str, help="Default: provider.github.default_branch.")
    parser.add_argument(
        "--no-code-review",
        action="store_true",
        help="The workflow has no review-code step, so do not require its PASS.",
    )
    namespace = parser.parse_args(rest)
    assert config.provider is not None  # get_provider() has already required it
    github = config.provider.github
    base = github.default_branch if namespace.base is None else namespace.base
    if not namespace.title.strip() or not base.strip():
        raise ValueError("--title and --base must not be empty")
    return _Request(
        issue_id=normalize_id(namespace.issue_id),
        worktree=namespace.worktree,
        title=namespace.title,
        body=_read_body_arg(None, namespace.body_file) or "",
        base=base,
        code_review=not namespace.no_code_review,
        remote=github.git_remote,
        design_dir=config.paths.design_dir or LEGACY_DESIGN_DIR,
    )


def _create_pr(provider: IssueProvider, request: _Request, progress: _Progress) -> None:
    """Run every step in order, and record in ``progress`` what is done.

    Raises:
        _StopError: A step did not succeed. The later steps were not tried.
    """
    issue_id = request.issue_id
    errors = find_closing_errors(request.body, issue_id)
    if errors:
        raise _StopError(
            "\n".join(errors),
            f"keep one line 'Closes #{issue_id}', write the others like 'Fixes #<N>', and "
            f"{_RETRY}. Nothing was written",
            result="invalid_pr_body",
        )
    if request.code_review:
        _send_passed_version(provider, request, progress)
    else:
        _send_head(request, progress)

    try:
        url = provider.create_pull_request(
            worktree=request.worktree,
            title=request.title,
            body=request.body,
            base=request.base,
            # With --head, gh does not push the local branch, which may have moved.
            head=progress.branch if request.code_review else None,
        )
    except GitHubProviderError as exc:
        raise _StopError(
            str(exc),
            "check 'gh auth status', and look for the PR, which may exist, with "
            f"'kaji pr list --head {progress.branch} --state open'",
            result="create_failed",
        ) from exc
    progress.url = url
    progress.done.append("pr")
    if request.code_review:
        _require_pr_version(provider, issue_id, url, progress.head)
    _write_pr_line(provider, issue_id, url)
    progress.done.append("pr_line")


def _send_passed_version(provider: IssueProvider, request: _Request, progress: _Progress) -> None:
    """Confirm the passed version, update the Issue body, and push that version."""
    issue_id = request.issue_id
    plan = _plan(provider, issue_id, request.worktree, request.design_dir)
    progress.head, progress.branch = plan.head, plan.branch
    if plan.after != plan.before:
        state, error = update_issue_body(provider, issue_id, before=plan.before, after=plan.after)
        if state == "not_updated":
            raise _StopError(str(error), _RETRY, result="issue_not_updated")
        if state == "unconfirmed":
            raise _StopError(
                str(error),
                f"check the Issue body by hand, then {_resume(issue_id, 'pr')}",
                result="issue_unconfirmed",
            )
    progress.done.append("criteria")
    _push_passed_version(request, plan, progress)


def _send_head(request: _Request, progress: _Progress) -> None:
    """Push HEAD as it is, for a workflow without a code review."""
    worktree = request.worktree
    progress.head = _git_output(worktree, "rev-parse", "HEAD").strip()
    branch = _git(worktree, "symbolic-ref", "--short", "HEAD")
    if branch.returncode != 0:
        raise _StopError(
            f"HEAD of the worktree is not on a branch: {_detail(branch)}",
            f"check out the branch of Issue {request.issue_id} in {worktree}, then {_RETRY}",
        )
    progress.branch = branch.stdout.strip()
    proc = _git(worktree, "push", "-u", request.remote, "HEAD")
    if proc.returncode != 0:
        raise _StopError(
            f"git push failed: {_detail(proc)}",
            f"fix the cause, then {_resume(request.issue_id, 'pr')}",
            result="not_pushed",
        )
    progress.done.append("push")


def _require_pr_version(
    provider: IssueProvider, issue_id: str, url: str, passed: str | None
) -> None:
    """Confirm the version of the created PR.

    GitHub cannot create a PR on the condition of a SHA, so this comes after the creation.
    """
    try:
        head = provider.view_pull_request(int(_pr_number(url))).head_sha
    except GitHubProviderError as exc:
        reason = f"the version of {url} is not confirmed as the passed {passed}: {exc}"
    else:
        if head == passed:
            return
        reason = f"{url} was created at {head}, not at the passed {passed}"
    raise _StopError(
        reason,
        f"close {url}, then {_resume(issue_id)}",
        result="created_version_unconfirmed",
    )


def _write_pr_line(provider: IssueProvider, issue_id: str, url: str) -> None:
    number = _pr_number(url)
    result, error = set_pr_note(provider, issue_id, number)
    if error is None:
        return
    if result == "not_updated":
        raise _StopError(
            f"{url} was created, but the Issue body is as before: {error}",
            f"write the PR line later with 'kaji issue set-pr-note {issue_id} --pr gh:{number}'",
            result="created_issue_not_updated",
        )
    raise _StopError(
        f"{url} was created, but the state of the Issue body is not known: {error}",
        f"check the Issue body with 'kaji issue view {issue_id}' and its edit history on GitHub, "
        f"then {_resume(issue_id, 'review-poll')}",
        result="created_issue_unconfirmed",
    )


def _pr_number(url: str) -> str:
    return url.rpartition("/")[2]


def _resume(issue_id: str, step: str = "review-code") -> str:
    return f"run 'kaji run <workflow> {issue_id} --from {step}'"


def _report(reason: str, next_action: str) -> None:
    sys.stderr.write(f"Error: {reason}\nNext: {next_action}\n")


# ============================================================
# Checks (nothing is written)
# ============================================================


def _plan(provider: IssueProvider, issue_id: str, worktree: Path, design_dir: str) -> _Plan:
    """Confirm the version and the criteria, and build the new body.

    Raises:
        _StopError: Something differs from the review, or cannot be read.
    """
    try:
        comments = provider.list_issue_comments_strict(issue_id)
        before = provider.view_issue(issue_id).body
    except GitHubProviderError as exc:
        raise _StopError(str(exc), _RETRY) from exc
    try:
        review = resolve_passed_review(comments)
    except (
        VerdictMarkerNotFoundError,
        VerdictMarkerMalformedError,
        VerdictMarkerMetaMissingError,
    ) as exc:
        raise _StopError(
            f"no usable PASS of review-code / verify-code: {exc}",
            f"{_resume(issue_id)}. For a dev-small Issue handled by hand, give 'dev-small' to "
            "/kaji-i-pr instead",
        ) from exc
    _require_passed_version(worktree, review, issue_id)
    try:
        if read_criteria(before).digest != review.criteria:
            raise _StopError(
                "the completion criteria are not the ones that review-code compared",
                f"{_resume(issue_id)} to compare the added or changed criteria",
            )
        designs = _committed_designs(worktree, review.head, design_dir, issue_id)
        branch = read_worktree_note(before, issue_id).branch
        after = set_design_note_line(check_criteria(before), designs)
        left = read_checks(after).other_headings
    except FollowUpError as exc:
        raise _StopError(str(exc), f"{exc.fix}. Then {_resume(issue_id)}") from exc
    except ValueError as exc:
        raise _StopError(
            str(exc), "fix the NOTE at the top of the Issue body, then run the same command again"
        ) from exc
    if left:
        raise _StopError(
            f"unchecked criteria would be left below: {', '.join(left)}",
            f"fix these items in the Issue body, then {_resume(issue_id)}",
        )
    return _Plan(head=review.head, branch=branch, before=before, after=after)


def _require_passed_version(worktree: Path, review: PassedReview, issue_id: str) -> None:
    head = _git_output(worktree, "rev-parse", "HEAD").strip()
    if head != review.head:
        raise _StopError(
            f"HEAD of the worktree is {head}, but the review passed {review.head}",
            f"{_resume(issue_id)} to review the added commits",
        )
    changes = _git_output(worktree, "status", "--porcelain", "--untracked-files=normal")
    if changes.strip():
        raise _StopError(
            f"the worktree has uncommitted changes:\n{changes.rstrip()}",
            f"remove them when they are not needed; otherwise commit them and {_resume(issue_id)}",
        )


def _committed_designs(worktree: Path, head: str, design_dir: str, issue_id: str) -> list[str]:
    """Return the design documents of the Issue in the passed version, in name order."""
    listed = _git_output(
        worktree, "ls-tree", "-z", "--full-tree", "--name-only", head, f"{design_dir}/"
    )
    name = re.compile(rf"{re.escape(design_dir)}/issue-{re.escape(issue_id)}-[^/]*\.md")
    designs = sorted(path for path in listed.split("\0") if name.fullmatch(path))
    if not designs:
        raise _StopError(
            f"{head} has no design document {design_dir}/issue-{issue_id}-*.md",
            f"commit the design document, then {_resume(issue_id)}",
        )
    return designs


# ============================================================
# Push
# ============================================================


def _push_passed_version(request: _Request, plan: _Plan, progress: _Progress) -> None:
    """Push the passed commit itself, and confirm that the remote is at it.

    HEAD may have moved since the checks, so the commit is named. git sets no upstream for such a
    push, but ``kaji-pr-fix`` pushes with it, so it is set here.
    """
    worktree, remote = request.worktree, request.remote
    ref = f"refs/heads/{plan.branch}"
    review_again = _resume(request.issue_id)
    fix_cause = f"fix the cause, then {_resume(request.issue_id, 'pr')}"

    proc = _git(worktree, "push", remote, f"{plan.head}:{ref}")
    if proc.returncode != 0:
        raise _StopError(
            f"git push failed: {_detail(proc)}",
            f"compare {remote}/{plan.branch} with {plan.head}. When the remote has other commits, "
            f"take them into the branch and {review_again}; otherwise {fix_cause}",
            result="not_pushed",
        )
    progress.done.append("push")
    for name, value in (("remote", remote), ("merge", ref)):
        proc = _git(worktree, "config", f"branch.{plan.branch}.{name}", value)
        if proc.returncode != 0:
            raise _StopError(f"git config failed: {_detail(proc)}", fix_cause, result="not_pushed")
    proc = _git(worktree, "ls-remote", remote, ref)
    if proc.returncode != 0:
        raise _StopError(f"git ls-remote failed: {_detail(proc)}", fix_cause, result="not_pushed")
    # Compare everything: ls-remote also lists a ref that only ends with this name.
    if proc.stdout.split() != [plan.head, ref]:
        raise _StopError(
            f"{ref} on {remote} is not {plan.head} after the push: {proc.stdout.strip() or 'none'}",
            f"find out which commits were pushed, then {review_again}",
            result="not_pushed",
        )


def _git_output(worktree: Path, *args: str) -> str:
    proc = _git(worktree, *args)
    if proc.returncode != 0:
        raise _StopError(f"git {args[0]} failed: {_detail(proc)}", _RETRY)
    return proc.stdout


def _git(worktree: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(worktree), *args],
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
    )


def _detail(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"

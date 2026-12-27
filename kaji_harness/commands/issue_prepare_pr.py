"""``kaji issue criteria`` and ``kaji issue prepare-pr`` (Issue #800).

``criteria`` gives the reviewer the completion criteria and their digest. ``prepare-pr`` checks
that the version and the criteria are the ones that ``review-code`` / ``verify-code`` passed,
updates the Issue body, and pushes exactly that version. It does not decide whether the workflow
needs this check: ``pr_requires_code_review`` in the prompt does.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from kaji_harness.close_follow_up import FollowUpError, read_checks
from kaji_harness.commands.exit_codes import EXIT_INVALID_INPUT, EXIT_OK, EXIT_RUNTIME_ERROR
from kaji_harness.commands.issue_body import update_issue_body
from kaji_harness.commands.output import _emit_json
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

_RETRY = "run the same command again"


class _BlockedError(HarnessError):
    """The version, the criteria, the worktree or the body cannot be confirmed.

    Attributes:
        next_action: What to do before running the command again.
    """

    def __init__(self, reason: str, next_action: str) -> None:
        self.next_action = next_action
        super().__init__(reason)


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


def handle_issue_prepare_pr(config: KajiConfig, provider: IssueProvider, rest: list[str]) -> int:
    """``kaji issue prepare-pr <id> --worktree PATH [--commit]``.

    Args:
        config: Loaded configuration (the design directory and the remote).
        provider: Active provider implementation.
        rest: Arguments after ``kaji issue prepare-pr``.

    Returns:
        ``EXIT_OK`` for ``updated`` / ``unchanged``, ``EXIT_RUNTIME_ERROR`` for every other
        ``result``, ``EXIT_INVALID_INPUT`` (no JSON) for bad arguments.
    """
    parser = argparse.ArgumentParser(prog="kaji issue prepare-pr", add_help=True)
    parser.add_argument("issue_id", type=str)
    parser.add_argument("--worktree", required=True, type=Path)
    parser.add_argument(
        "--commit",
        action="store_true",
        help="No-op; accepted for compatibility with existing skill invocations.",
    )
    namespace = parser.parse_args(rest)
    try:
        issue_id = normalize_id(namespace.issue_id)
    except ValueError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT
    assert config.provider is not None  # get_provider() has already required it
    remote = config.provider.github.git_remote
    worktree: Path = namespace.worktree

    try:
        plan = _plan(provider, issue_id, worktree, config.paths.design_dir or LEGACY_DESIGN_DIR)
    except _BlockedError as exc:
        _report(str(exc), exc.next_action)
        return _finish(issue_id, "blocked")

    result = "unchanged"
    if plan.after != plan.before:
        state, error = update_issue_body(provider, issue_id, before=plan.before, after=plan.after)
        if error is not None:
            _report(error, _RETRY if state == "not_updated" else "check the Issue body by hand")
            return _finish(issue_id, state, plan)
        result = "updated"

    push_error = _push(worktree, remote, plan)
    if push_error is not None:
        _report(
            push_error,
            f"compare {remote}/{plan.branch} with {plan.head}. When the remote has other "
            f"commits, take them into the branch and {_resume(issue_id)}; otherwise {_RETRY}",
        )
        return _finish(issue_id, "not_pushed", plan)
    return _finish(issue_id, result, plan)


def _resume(issue_id: str) -> str:
    return f"run 'kaji run <workflow> {issue_id} --from review-code'"


def _report(reason: str, next_action: str) -> None:
    sys.stderr.write(f"Error: {reason}\nNext: {next_action}\n")


def _finish(issue_id: str, result: str, plan: _Plan | None = None) -> int:
    payload = {
        "issue": issue_id,
        "result": result,
        "head": plan.head if plan else None,
        "branch": plan.branch if plan else None,
    }
    _emit_json(payload, jq_expr=None)
    return EXIT_OK if result in ("updated", "unchanged") else EXIT_RUNTIME_ERROR


# ============================================================
# Checks (nothing is written)
# ============================================================


def _plan(provider: IssueProvider, issue_id: str, worktree: Path, design_dir: str) -> _Plan:
    """Confirm the version and the criteria, and build the new body.

    Raises:
        _BlockedError: Something differs from the review, or cannot be read.
    """
    try:
        comments = provider.list_issue_comments_strict(issue_id)
        before = provider.view_issue(issue_id).body
    except GitHubProviderError as exc:
        raise _BlockedError(str(exc), _RETRY) from exc
    try:
        review = resolve_passed_review(comments)
    except (
        VerdictMarkerNotFoundError,
        VerdictMarkerMalformedError,
        VerdictMarkerMetaMissingError,
    ) as exc:
        raise _BlockedError(
            f"no usable PASS of review-code / verify-code: {exc}",
            f"{_resume(issue_id)}. For a dev-small Issue handled by hand, give 'dev-small' to "
            "/kaji-i-pr instead",
        ) from exc
    _require_passed_version(worktree, review, issue_id)
    try:
        if read_criteria(before).digest != review.criteria:
            raise _BlockedError(
                "the completion criteria are not the ones that review-code compared",
                f"{_resume(issue_id)} to compare the added or changed criteria",
            )
        designs = _committed_designs(worktree, review.head, design_dir, issue_id)
        branch = read_worktree_note(before, issue_id).branch
        after = set_design_note_line(check_criteria(before), designs)
        left = read_checks(after).other_headings
    except FollowUpError as exc:
        raise _BlockedError(str(exc), f"{exc.fix}. Then {_resume(issue_id)}") from exc
    except ValueError as exc:
        raise _BlockedError(
            str(exc), "fix the NOTE at the top of the Issue body, then run the same command again"
        ) from exc
    if left:
        raise _BlockedError(
            f"unchecked criteria would be left below: {', '.join(left)}",
            f"fix these items in the Issue body, then {_resume(issue_id)}",
        )
    return _Plan(head=review.head, branch=branch, before=before, after=after)


def _require_passed_version(worktree: Path, review: PassedReview, issue_id: str) -> None:
    head = _git_output(worktree, "rev-parse", "HEAD").strip()
    if head != review.head:
        raise _BlockedError(
            f"HEAD of the worktree is {head}, but the review passed {review.head}",
            f"{_resume(issue_id)} to review the added commits",
        )
    changes = _git_output(worktree, "status", "--porcelain", "--untracked-files=normal")
    if changes.strip():
        raise _BlockedError(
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
        raise _BlockedError(
            f"{head} has no design document {design_dir}/issue-{issue_id}-*.md",
            f"commit the design document, then {_resume(issue_id)}",
        )
    return designs


# ============================================================
# Push
# ============================================================


def _push(worktree: Path, remote: str, plan: _Plan) -> str | None:
    """Push the passed commit itself, and return why the remote is not at it (``None``: it is).

    HEAD may have moved since the checks, so the commit is named. git sets no upstream for such a
    push, but ``kaji-pr-fix`` pushes with it, so it is set here.
    """
    ref = f"refs/heads/{plan.branch}"
    for args in (
        ("push", remote, f"{plan.head}:{ref}"),
        ("config", f"branch.{plan.branch}.remote", remote),
        ("config", f"branch.{plan.branch}.merge", ref),
    ):
        proc = _git(worktree, *args)
        if proc.returncode != 0:
            return f"git {args[0]} failed: {_detail(proc)}"
    proc = _git(worktree, "ls-remote", remote, ref)
    if proc.returncode != 0:
        return f"git ls-remote failed: {_detail(proc)}"
    if proc.stdout.split() != [plan.head, ref]:
        return (
            f"{ref} on {remote} is not {plan.head} after the push: {proc.stdout.strip() or 'none'}"
        )
    return None


def _git_output(worktree: Path, *args: str) -> str:
    proc = _git(worktree, *args)
    if proc.returncode != 0:
        raise _BlockedError(f"git {args[0]} failed: {_detail(proc)}", _RETRY)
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

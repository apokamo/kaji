"""``apply``: run the approved ops with reconciliation, records, and resume (Issue #546).

Every write goes through ``IssueProvider``. ``applied.jsonl`` gets an ``intent`` line right
before each write and a ``result`` line right after it. An op with only an ``intent`` is
reconciled with the external state; "done" is decided only by a result or by the evidence of
our own side effect. The guards ``pre`` / ``post`` / ``conflict`` of each Issue decide whether
the Issue may be written, and every later op re-reads the Issue right before its write and
stops unless only this sweep's own done ops explain the current state (design: "apply").
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from kaji_harness.providers import IssueProvider
from kaji_harness.scripts.maintainer_sweep.checklist import ChecklistError, check_items
from kaji_harness.scripts.maintainer_sweep.github import (
    CommentSnapshot,
    IssueSnapshot,
    SweepGitHubError,
    SweepReader,
)
from kaji_harness.scripts.maintainer_sweep.models import (
    AppliedRecord,
    Collected,
    GuardKind,
    Op,
    SweepInputError,
    append_applied,
    load_applied,
    load_ops,
    sha256_text,
)
from kaji_harness.scripts.maintainer_sweep.table import (
    PlanValidationError,
    axis_labels,
    build_plan,
    comment_body,
    comment_marker,
)

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_RUNTIME_ERROR = 3
EXIT_CONFLICT = 4

#: Timeline events that do not change the Issue (GitHub does not bump ``updated_at`` for a
#: reference from elsewhere; our own comment can add mentions). Any other event, including an
#: unknown one, counts as a change.
_PASSIVE_EVENTS = frozenset(
    {"cross-referenced", "referenced", "mentioned", "subscribed", "unsubscribed"}
)

#: Runs ``mark-done`` for an Issue (``watch_labels.apply_action`` in production).
MarkDone = Callable[[IssueProvider, int], None]


class ApplyStopError(Exception):
    """``apply`` stops with ``code`` (nothing more is written)."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        super().__init__(message)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def verify_target_repo(collected: Collected, target_repo: str) -> None:
    """Refuse to write to a repo other than the one the plan was built (and approved) for.

    The plan SHA binds ``collected.repo``; the write provider and the GET client are built
    from the current config. A mismatch (config changed between collect / approval and apply,
    including a resume that reuses ``applied.jsonl``) must stop before any side effect.

    Args:
        collected: ``collected.json`` (its ``repo`` is in the approved plan).
        target_repo: ``provider.github.repo`` of the current config.

    Raises:
        ApplyStopError: Exit 2 when the repos differ.
    """
    if collected.repo != target_repo:
        raise ApplyStopError(
            EXIT_INVALID_INPUT,
            f"the approved plan is for repo {collected.repo!r}, but the current config "
            f"targets {target_repo!r}; nothing was written",
        )


def verify_approval(collected: Collected, sweep_dir: Path, approved_sha: str) -> list[Op]:
    """Rebuild the plan and bind it to the approved SHA and ``ops.json``.

    Args:
        collected: ``collected.json``.
        sweep_dir: The sweep folder.
        approved_sha: ``--approved-plan-sha``.

    Returns:
        The approved ops.

    Raises:
        ApplyStopError: Exit 2 when the plan changed after approval or does not validate.
    """
    try:
        plan = build_plan(collected, sweep_dir)
        ops_file = load_ops(sweep_dir / "ops.json")
    except PlanValidationError as exc:
        raise ApplyStopError(
            EXIT_INVALID_INPUT, "plan does not validate:\n" + "\n".join(exc.violations)
        ) from exc
    except SweepInputError as exc:
        raise ApplyStopError(EXIT_INVALID_INPUT, str(exc)) from exc
    if plan.sha256 != approved_sha:
        raise ApplyStopError(
            EXIT_INVALID_INPUT,
            f"plan-sha256 is {plan.sha256}, not the approved {approved_sha}; "
            "show the plan again with `table` and get a new approval",
        )
    if (
        ops_file.plan_sha256 != plan.sha256
        or ops_file.sweep_id != collected.sweep_id
        or ops_file.ops != plan.ops
    ):
        raise ApplyStopError(
            EXIT_INVALID_INPUT,
            "ops.json does not match the approved plan; rerun `table --ops-output`",
        )
    return plan.ops


@dataclass
class _Journal:
    path: Path
    records: list[AppliedRecord] = field(default_factory=list)

    def results(self) -> set[int]:
        return {r.seq for r in self.records if r.phase == "result" and r.seq is not None}

    def intents(self) -> set[int]:
        return {r.seq for r in self.records if r.phase == "intent" and r.seq is not None}

    def has_guard(self, issue: int, guard: GuardKind) -> bool:
        return any(r.issue == issue and r.guard == guard for r in self.records)

    def add(self, record: AppliedRecord) -> None:
        append_applied(self.path, record)
        self.records.append(record)

    def op(self, op: Op, phase: str, evidence: dict[str, str] | None = None) -> None:
        self.add(
            AppliedRecord.model_validate(
                {
                    "issue": op.issue,
                    "seq": op.seq,
                    "op": op.op,
                    "phase": phase,
                    "at": _now(),
                    "evidence": evidence,
                }
            )
        )

    def guard(self, issue: int, guard: GuardKind, observed: str) -> None:
        self.add(AppliedRecord(issue=issue, guard=guard, at=_now(), observed_updated_at=observed))


@dataclass
class Applier:
    """Runs the approved ops of one sweep.

    Attributes:
        sweep_dir: The sweep folder.
        collected: ``collected.json``.
        ops: The approved ops (seq order).
        provider: Write path.
        reader: GET path.
        mark_done: ``mark-done`` implementation.
    """

    sweep_dir: Path
    collected: Collected
    ops: list[Op]
    provider: IssueProvider
    reader: SweepReader
    mark_done: MarkDone
    journal: _Journal = field(init=False)

    def __post_init__(self) -> None:
        path = self.sweep_dir / "applied.jsonl"
        self.journal = _Journal(path=path, records=load_applied(path))

    def run(self) -> list[str]:
        """Run every op not yet done.

        Returns:
            One line per op (done or skipped as already done).

        Raises:
            ApplyStopError: When a guard, reconciliation, or write stops the run.
        """
        for op in self.ops:
            if op.op == "comment" and op.comment_file is not None:
                path = self.sweep_dir / op.comment_file
                if not path.is_file() or not path.read_text(encoding="utf-8").strip():
                    raise ApplyStopError(EXIT_INVALID_INPUT, f"{op.comment_file} is missing")
        order: list[int] = []
        for op in self.ops:
            if op.issue not in order:
                order.append(op.issue)
        for number in order:
            self._apply_issue(number, [op for op in self.ops if op.issue == number])
        return [f"seq {op.seq}: #{op.issue} {op.op} done" for op in self.ops]

    def remaining(self) -> tuple[list[int], list[int]]:
        """Return ``(done seqs, remaining seqs)``."""
        done = self.journal.results()
        return (
            [op.seq for op in self.ops if op.seq in done],
            [op.seq for op in self.ops if op.seq not in done],
        )

    # -------- per Issue --------

    def _get_issue(self, number: int) -> IssueSnapshot:
        try:
            return self.reader.get_issue(number)
        except SweepGitHubError as exc:
            raise ApplyStopError(EXIT_RUNTIME_ERROR, f"#{number}: GET failed: {exc}") from exc

    def _approved_comment(self, first: Op) -> str:
        """Return the comment body the maintainer approved, as ``apply`` posts it."""
        assert first.comment_file is not None
        text = (self.sweep_dir / first.comment_file).read_text(encoding="utf-8")
        if sha256_text(text) != first.comment_sha256:
            raise ApplyStopError(
                EXIT_INVALID_INPUT, f"#{first.issue}: {first.comment_file} changed after approval"
            )
        return comment_body(text, self.collected.sweep_id, first.seq)

    def _find_own_comment(self, first: Op) -> CommentSnapshot | None:
        marker = comment_marker(self.collected.sweep_id, first.seq)
        try:
            comments = self.reader.list_comments(first.issue)
        except SweepGitHubError as exc:
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{first.issue}: cannot list comments: {exc}"
            ) from exc
        for comment in comments:
            if marker in (line.rstrip("\r") for line in comment.body.split("\n")):
                return comment
        return None

    def _apply_issue(self, number: int, issue_ops: list[Op]) -> None:
        if self.journal.has_guard(number, "conflict"):
            raise ApplyStopError(
                EXIT_CONFLICT,
                f"#{number}: a conflict is recorded in this sweep; start a new sweep",
            )
        first = issue_ops[0]
        results = self.journal.results()
        if first.seq in results:
            first_state = "done"
        elif first.seq in self.journal.intents():
            own = self._find_own_comment(first)
            if own is not None:
                self.journal.op(first, "result", {"url": own.url, "created_at": own.created_at})
                first_state = "done"
            else:
                first_state = "pending"
        else:
            first_state = "pending"
        if first_state == "pending":
            self._post_first_comment(number, first)
        if not self.journal.has_guard(number, "post"):
            self._post_guard(number, first)
        for op in issue_ops[1:]:
            self._apply_op(op, first)

    def _post_first_comment(self, number: int, first: Op) -> None:
        updated_at = self._get_issue(number).updated_at
        if updated_at != first.updated_at:
            self.journal.guard(number, "conflict", updated_at)
            raise ApplyStopError(
                EXIT_CONFLICT,
                f"#{number}: updated_at changed since collect "
                f"({first.updated_at} → {updated_at}); not written",
            )
        self.journal.guard(number, "pre", updated_at)
        body = self._approved_comment(first)
        self.journal.op(first, "intent")
        try:
            posted = self.provider.comment_issue(str(number), body)
        except Exception as exc:  # noqa: BLE001 — a GitHub write failure is the exit 3 contract
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{number}: comment failed: {type(exc).__name__}: {exc}"
            ) from exc
        self.journal.op(first, "result", {"url": posted.ref})

    def _changes_since_comment(self, number: int, own: CommentSnapshot) -> list[str]:
        """Return the timeline events at or after our comment that change the Issue.

        Our own comment is skipped here; the callers compare its body with the approved one.
        The actor is not used: the maintainer may work with the same account as the sweep.
        """
        try:
            timeline = self.reader.list_timeline(number)
        except SweepGitHubError as exc:
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{number}: cannot list the timeline: {exc}"
            ) from exc
        if all(item.url != own.url for item in timeline):
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR,
                f"#{number}: the timeline does not show our comment yet; rerun apply",
            )
        own_at = _parse_time(own.created_at)
        return [
            f"{item.event} at {item.at}"
            for item in timeline
            if item.url != own.url
            and item.event not in _PASSIVE_EVENTS
            and _parse_time(item.at) >= own_at
        ]

    def _post_guard(self, number: int, first: Op) -> None:
        """Check, once after our first comment, that nobody else changed the Issue.

        ``updated_at`` cannot decide this: GitHub can bump it a second after ``created_at`` of
        our own comment (Issue #708). The timeline shows changes that were undone as well; the
        comparison with ``collected.json`` covers body edits, which have no timeline event, and
        a change made after the timeline GET.
        """
        own = self._find_own_comment(first)
        if own is None:
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{number}: own comment (seq {first.seq}) not found"
            )
        problems = self._changes_since_comment(number, own)
        if own.body != self._approved_comment(first):
            problems.append("our comment was edited")
        current = self._get_issue(number)
        collected = self.collected.issue(number)
        if current.title != collected.title:
            problems.append("title")
        if sha256_text(current.body) != collected.body_sha256:
            problems.append("body")
        if sorted(current.labels) != sorted(collected.labels):
            problems.append("labels")
        if current.state != "open":
            problems.append(f"state ({current.state})")
        if problems:
            self.journal.guard(number, "conflict", current.updated_at)
            raise ApplyStopError(
                EXIT_CONFLICT,
                f"#{number}: changed by someone after our comment "
                f"({', '.join(problems)}); start a new sweep",
            )
        self.journal.guard(number, "post", current.updated_at)

    # -------- remaining ops --------

    def _reconcile(self, op: Op) -> bool:
        """Return ``True`` if an intent-only op is already done (raise on a third state)."""
        current = self._get_issue(op.issue)
        if op.op == "check-items":
            digest = sha256_text(current.body)
            if digest == op.new_body_sha256:
                return True
            if digest == op.body_sha256:
                return False
            raise ApplyStopError(EXIT_CONFLICT, f"#{op.issue}: body changed by someone")
        if op.op == "labels":
            axes = axis_labels(current.labels, self.collected.incident_labels)
            if axes == op.labels_after:
                return True
            if axes == op.labels_before:
                return False
            raise ApplyStopError(EXIT_CONFLICT, f"#{op.issue}: labels changed by someone")
        if op.op == "close":
            return current.state == "closed"
        state_labels = [label for label in current.labels if label.startswith("state:")]
        return state_labels == ["state:done"]

    def _expected_state(self, number: int) -> tuple[str, list[str], bool]:
        """Return the body SHA, the incident axes, and ``closed`` that our own writes explain.

        Starts from ``collected.json`` and applies the ops of this Issue that have a result.
        """
        issue = self.collected.issue(number)
        body_sha = issue.body_sha256
        axes = axis_labels(issue.labels, self.collected.incident_labels)
        closed = False
        done = self.journal.results()
        for op in self.ops:
            if op.issue != number or op.seq not in done:
                continue
            if op.op == "check-items" and op.new_body_sha256 is not None:
                body_sha = op.new_body_sha256
            elif op.op == "labels" and op.labels_after is not None:
                axes = op.labels_after
            elif op.op == "close":
                closed = True
        return body_sha, axes, closed

    def _revalidate(self, op: Op, first: Op) -> str:
        """Check, right before a remaining op, that only our own writes changed the Issue.

        The ``post`` guard covers the time up to our first comment; it is not a permanent
        permission. Before each later write (in the first run and on a resume after a stop)
        the current title, body, incident axes, state, and comments (the text of ours included)
        must equal what the done ops of this sweep explain. Anything else is a change by
        someone else: record ``conflict``.

        Returns:
            The current body.

        Raises:
            ApplyStopError: Exit 4 on a change by someone else, exit 3 when a GET fails.
        """
        current = self._get_issue(op.issue)
        own = self._find_own_comment(first)
        if own is None:
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{op.issue}: own comment (seq {first.seq}) not found"
            )
        try:
            comments = self.reader.list_comments(op.issue)
        except SweepGitHubError as exc:
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR, f"#{op.issue}: cannot list comments: {exc}"
            ) from exc
        body_sha, axes, closed = self._expected_state(op.issue)
        problems: list[str] = []
        if current.title != self.collected.issue(op.issue).title:
            problems.append("title")
        if sha256_text(current.body) != body_sha:
            problems.append("body")
        if axis_labels(current.labels, self.collected.incident_labels) != axes:
            problems.append("status/cause labels")
        if (current.state == "closed") != closed:
            problems.append(f"state ({current.state})")
        if own.body != self._approved_comment(first):
            problems.append("our comment was edited")
        own_at = _parse_time(own.created_at)
        if any(c.url != own.url and _parse_time(c.created_at) >= own_at for c in comments):
            problems.append("a comment after ours")
        if problems:
            self.journal.guard(op.issue, "conflict", current.updated_at)
            raise ApplyStopError(
                EXIT_CONFLICT,
                f"#{op.issue}: changed by someone since our writes ({', '.join(problems)}); "
                f"seq {op.seq} {op.op} not written; start a new sweep",
            )
        return current.body

    def _apply_op(self, op: Op, first: Op) -> None:
        if op.seq in self.journal.results():
            return
        if op.seq in self.journal.intents() and self._reconcile(op):
            self.journal.op(op, "result", {"reconciled": "true"})
            return
        body = self._revalidate(op, first)
        new_body: str | None = None
        if op.op == "check-items":
            assert op.items is not None
            try:
                new_body = check_items(body, op.items)
            except ChecklistError as exc:
                raise ApplyStopError(EXIT_CONFLICT, f"#{op.issue}: {exc}") from exc
        self.journal.op(op, "intent")
        try:
            self._execute(op, new_body)
        except Exception as exc:  # noqa: BLE001 — a GitHub write failure is the exit 3 contract
            raise ApplyStopError(
                EXIT_RUNTIME_ERROR,
                f"#{op.issue}: {op.op} failed: {type(exc).__name__}: {exc}",
            ) from exc
        self.journal.op(op, "result")

    def _execute(self, op: Op, new_body: str | None) -> None:
        issue_id = str(op.issue)
        if op.op == "check-items":
            self.provider.edit_issue(issue_id, body=new_body)
        elif op.op == "labels":
            self.provider.edit_issue(
                issue_id, add_labels=op.add_labels, remove_labels=op.remove_labels
            )
        elif op.op == "close":
            self.provider.close_issue(issue_id, reason=op.close_reason)
        elif op.op == "mark-done":
            self.mark_done(self.provider, op.issue)

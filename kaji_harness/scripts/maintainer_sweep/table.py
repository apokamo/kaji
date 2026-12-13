"""Judgement validation, op list, and plan rendering of a maintainer sweep (Issue #546).

Pure functions: the caller reads the files and passes their contents in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from kaji_harness.scripts.maintainer_sweep.checklist import ChecklistError, check_items
from kaji_harness.scripts.maintainer_sweep.models import (
    Collected,
    FollowupJudgement,
    IncidentJudgement,
    IncidentLabels,
    Judgement,
    LabelChange,
    Op,
    SweepIssue,
    load_judgements_raw,
    sha256_text,
)

COMMENT_MARKER_PREFIX = "<!-- kaji-maintainer-sweep:"


class PlanValidationError(ValueError):
    """Judgements or comment files violate the plan contract.

    Attributes:
        violations: Every violation found (not only the first one).
    """

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("; ".join(violations))


@dataclass(frozen=True)
class Plan:
    """What the maintainer approves.

    Attributes:
        text: Table, op list, and full comment bodies (without the ``plan-sha256`` line).
        sha256: SHA-256 of the canonical form of the plan.
        ops: The op list in seq order.
    """

    text: str
    sha256: str
    ops: list[Op]


def comment_marker(sweep_id: str, seq: int) -> str:
    """Return the hidden marker line appended to a posted comment."""
    return f"{COMMENT_MARKER_PREFIX} sweep={sweep_id} seq={seq} -->"


def comment_body(text: str, sweep_id: str, seq: int) -> str:
    """Return the body that ``apply`` posts (comment file + hidden marker line)."""
    return text.rstrip("\n") + "\n\n" + comment_marker(sweep_id, seq) + "\n"


def comment_relpath(number: int) -> str:
    """Return the comment file path relative to the sweep folder."""
    return f"comments/{number}.md"


# --------------------------------------------------------------------------- #
# incident labels
# --------------------------------------------------------------------------- #


def incident_axes(labels: IncidentLabels) -> tuple[frozenset[str], frozenset[str]]:
    """Return the status axis and the cause axis label names."""
    kind = labels.kind_label
    status = frozenset({labels.initial_status_label, f"{kind}:mitigated", f"{kind}:resolved"})
    cause = frozenset(
        {
            f"{kind}:cause:internal",
            f"{kind}:cause:upstream",
            f"{kind}:cause:environment",
            labels.transient_label,
        }
    )
    return status, cause


def axis_labels(labels: list[str] | set[str] | frozenset[str], cfg: IncidentLabels) -> list[str]:
    """Return the sorted labels of ``labels`` that belong to the two axes."""
    status, cause = incident_axes(cfg)
    return sorted(set(labels) & (status | cause))


def validate_label_change(
    issue: SweepIssue, change: LabelChange, cfg: IncidentLabels, repo_labels: list[str]
) -> tuple[list[str], list[str]]:
    """Validate an incident label change on the set of labels after approval.

    Args:
        issue: The collected incident.
        change: ``labels`` of the judgement.
        cfg: ``[incident]`` label names.
        repo_labels: Label names that exist on the repo.

    Returns:
        ``(violations, labels after approval)``.
    """
    prefix = f"#{issue.number}"
    status, cause = incident_axes(cfg)
    axes = status | cause
    current = set(issue.labels)
    add, remove = set(change.add), set(change.remove)
    violations: list[str] = []
    for label in sorted(add - axes):
        violations.append(f"{prefix}: labels.add {label!r} is not a status/cause label")
    for label in sorted(remove - axes):
        violations.append(f"{prefix}: labels.remove {label!r} is not a status/cause label")
    for label in sorted(add & current):
        violations.append(f"{prefix}: labels.add {label!r} is already on the Issue")
    for label in sorted(remove - current):
        violations.append(f"{prefix}: labels.remove {label!r} is not on the Issue")
    for label in sorted(add & remove):
        violations.append(f"{prefix}: {label!r} is in both labels.add and labels.remove")
    for label in sorted(add - set(repo_labels)):
        violations.append(f"{prefix}: labels.add {label!r} does not exist on the repo")
    after = (current - remove) | add
    final_status = after & {f"{cfg.kind_label}:mitigated", f"{cfg.kind_label}:resolved"}
    if len(final_status) != 1 or cfg.initial_status_label in after:
        violations.append(
            f"{prefix}: after approval the status axis must be exactly one of mitigated/resolved "
            f"(got {sorted(after & status)})"
        )
    final_cause = after & (cause - {cfg.transient_label})
    if len(final_cause) != 1 or cfg.transient_label in after:
        violations.append(
            f"{prefix}: after approval the cause axis must be exactly one of "
            f"internal/upstream/environment (got {sorted(after & cause)})"
        )
    if cfg.transient_label in add:
        violations.append(f"{prefix}: {cfg.transient_label!r} cannot be added")
    return violations, sorted(after)


# --------------------------------------------------------------------------- #
# judgements
# --------------------------------------------------------------------------- #


def effective_timing(issue: SweepIssue, judgement: FollowupJudgement) -> str:
    """Return the timing status after applying ``timing_override``."""
    assert issue.timing is not None
    if judgement.timing_override is not None:
        return judgement.timing_override.status
    return issue.timing.status


def _validate_followup(issue: SweepIssue, j: FollowupJudgement) -> list[str]:
    prefix = f"#{issue.number}"
    violations: list[str] = []
    assert issue.timing is not None and issue.checklist is not None
    raw_status = issue.timing.status
    if j.timing_override is not None and raw_status not in ("unknown", "unspecified"):
        violations.append(f"{prefix}: timing_override is allowed only for unknown/unspecified")
    if j.timing_override is None and raw_status in ("unknown", "unspecified"):
        violations.append(f"{prefix}: timing is {raw_status}; timing_override is required")
    if j.excluded:
        return violations
    timing = effective_timing(issue, j)
    if timing == "not_yet" and j.action != "none":
        violations.append(f"{prefix}: timing is not_yet; only action 'none' is allowed")
    unchecked = issue.checklist.unchecked_numbers()
    items = j.items or []
    human_items = {n for task in j.human_tasks for n in task.items}
    if set(items) & human_items:
        violations.append(f"{prefix}: items in human_tasks cannot be checked")
    if j.action in ("close", "check-only") and issue.checklist.error is not None:
        violations.append(f"{prefix}: checklist error ({issue.checklist.error}); cannot {j.action}")
    elif j.action == "close":
        if sorted(items) != sorted(unchecked) or len(items) != len(set(items)):
            violations.append(
                f"{prefix}: action close requires items == all unchecked items {unchecked}"
            )
    elif j.action == "check-only":
        if not items:
            violations.append(f"{prefix}: action check-only requires non-empty items")
        elif not set(items) <= set(unchecked) or len(items) != len(set(items)):
            violations.append(f"{prefix}: items {items} must be unchecked items {unchecked}")
    elif j.items is not None:
        violations.append(f"{prefix}: items is not allowed for action {j.action}")
    return violations


def _validate_incident(
    issue: SweepIssue, j: IncidentJudgement, collected: Collected
) -> tuple[list[str], list[str] | None]:
    prefix = f"#{issue.number}"
    violations: list[str] = []
    if j.excluded:
        return violations, None
    after: list[str] | None = None
    if j.proposal == "incident-cycle":
        if j.action != "none":
            violations.append(f"{prefix}: proposal incident-cycle allows only action 'none'")
        if j.labels is not None or j.merge_into is not None:
            violations.append(f"{prefix}: incident-cycle cannot have labels or merge_into")
    elif j.proposal == "merge":
        if j.labels is not None:
            violations.append(f"{prefix}: merge cannot have labels")
        if j.merge_into is None or j.merge_into == issue.number:
            violations.append(f"{prefix}: merge requires merge_into of another Issue")
    else:
        if j.merge_into is not None:
            violations.append(f"{prefix}: merge_into is allowed only for proposal merge")
        if j.action == "close":
            change = j.labels if j.labels is not None else LabelChange()
            label_violations, after = validate_label_change(
                issue, change, collected.incident_labels, collected.labels
            )
            violations.extend(label_violations)
        elif j.labels is not None:
            violations.append(f"{prefix}: labels is allowed only with action close")
    return violations, after


def validate_judgements(
    collected: Collected, raw: dict[int, dict[str, object]]
) -> tuple[dict[int, Judgement], list[str]]:
    """Validate judgements against ``collected`` and list every violation.

    Args:
        collected: ``collected.json``.
        raw: ``judgements.json`` keyed by Issue number.

    Returns:
        ``(parsed judgements, violations)``.
    """
    violations: list[str] = []
    expected = {issue.number for issue in collected.issues}
    for number in sorted(expected - set(raw)):
        violations.append(f"#{number}: missing in judgements.json")
    for number in sorted(set(raw) - expected):
        violations.append(f"#{number}: not a collected Issue (extra judgement)")
    parsed: dict[int, Judgement] = {}
    for issue in collected.issues:
        if issue.number not in raw:
            continue
        try:
            judgement: Judgement
            if issue.kind == "followup":
                judgement = FollowupJudgement.model_validate(raw[issue.number])
                violations.extend(_validate_followup(issue, judgement))
            else:
                judgement = IncidentJudgement.model_validate(raw[issue.number])
                violations.extend(_validate_incident(issue, judgement, collected)[0])
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(part) for part in err["loc"])
                violations.append(f"#{issue.number}: {loc}: {err['msg']}")
            continue
        parsed[issue.number] = judgement
    return parsed, violations


# --------------------------------------------------------------------------- #
# ops
# --------------------------------------------------------------------------- #


def build_ops(
    collected: Collected, judgements: dict[int, Judgement], comments: dict[int, str]
) -> tuple[list[Op], list[str]]:
    """Build the seq-numbered op list in the fixed order of each row.

    Args:
        collected: ``collected.json``.
        judgements: Validated judgements.
        comments: Comment file contents keyed by Issue number (missing = no file).

    Returns:
        ``(ops, violations)`` (a missing or empty comment file of an Issue with ops is a
        violation).
    """
    ops: list[Op] = []
    violations: list[str] = []
    for issue in sorted(collected.issues, key=lambda item: item.number):
        judgement = judgements.get(issue.number)
        if judgement is None or judgement.excluded or judgement.action == "none":
            continue
        try:
            planned = _ops_for(issue, judgement, collected)
        except ChecklistError as exc:
            violations.append(f"#{issue.number}: cannot check items: {exc}")
            continue
        if not planned:
            continue
        text = comments.get(issue.number, "")
        if not text.strip():
            violations.append(
                f"#{issue.number}: {comment_relpath(issue.number)} is missing or empty"
            )
            continue
        for index, fields in enumerate(planned):
            if fields["op"] == "comment":
                fields["comment_file"] = comment_relpath(issue.number)
                fields["comment_sha256"] = sha256_text(text)
            if index == 0:
                fields["updated_at"] = issue.updated_at
            ops.append(Op.model_validate({"seq": len(ops) + 1, "issue": issue.number, **fields}))
    return ops, violations


def _ops_for(
    issue: SweepIssue, judgement: Judgement, collected: Collected
) -> list[dict[str, object]]:
    planned: list[dict[str, object]] = [{"op": "comment"}]
    if isinstance(judgement, FollowupJudgement):
        if judgement.action == "progress-comment":
            return planned
        items = sorted(judgement.items or [])
        if items:
            new_body = check_items(issue.body, items)
            planned.append(
                {
                    "op": "check-items",
                    "items": items,
                    "body_sha256": issue.body_sha256,
                    "new_body_sha256": sha256_text(new_body),
                }
            )
        if judgement.action == "close":
            planned.append({"op": "close", "close_reason": "completed"})
            if collected.watch_declared:
                planned.append({"op": "mark-done"})
        return planned
    if judgement.proposal == "merge":
        planned.append({"op": "close", "close_reason": "not planned"})
        return planned
    if judgement.proposal != "close-with-basis":
        return []
    change = judgement.labels if judgement.labels is not None else LabelChange()
    _, after = validate_label_change(issue, change, collected.incident_labels, collected.labels)
    if set(after) != set(issue.labels):
        cfg = collected.incident_labels
        planned.append(
            {
                "op": "labels",
                "add_labels": sorted(change.add),
                "remove_labels": sorted(change.remove),
                "labels_before": axis_labels(issue.labels, cfg),
                "labels_after": axis_labels(after, cfg),
            }
        )
    planned.append({"op": "close", "close_reason": "completed"})
    return planned


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())


def _op_summary(op: Op) -> str:
    if op.op == "check-items":
        return f"check-items {op.items}"
    if op.op == "close":
        return f"close({op.close_reason})"
    if op.op == "labels":
        return f"labels {op.labels_before} → {op.labels_after}"
    return op.op


def render_table(collected: Collected, judgements: dict[int, Judgement], ops: list[Op]) -> str:
    """Render the judgement table and the human task / incident-cycle / not-yet blocks."""
    lines = [
        "| Kind | Issue / title | Timing | Check result | Alternative means / scope | Proposal | Ops after approval |",
        "|---|---|---|---|---|---|---|",
    ]
    human: list[str] = []
    cycles: list[str] = []
    not_yet: list[str] = []
    for issue in sorted(collected.issues, key=lambda item: item.number):
        j = judgements[issue.number]
        issue_ops = [op for op in ops if op.issue == issue.number]
        planned = " → ".join(_op_summary(op) for op in issue_ops) or "none"
        if isinstance(j, FollowupJudgement):
            kind = "follow-up"
            assert issue.timing is not None
            timing = effective_timing(issue, j)
            when = timing
            if j.timing_override is not None:
                when = f"{timing} (LLM: {j.timing_override.reason})"
            proposal: str = j.action
            for task in j.human_tasks:
                human.append(f"- #{issue.number} items {task.items}: {task.who} — {task.what}")
            if timing == "not_yet":
                not_yet.append(f"- #{issue.number} {issue.title}")
        else:
            kind = "incident"
            when = (
                f"filed {issue.age_days} days ago / {issue.occurrences} recurrences / "
                f"report {'yes' if issue.has_report else 'no'}"
            )
            proposal = j.proposal + (f" → #{j.merge_into}" if j.merge_into else "")
            if j.proposal == "incident-cycle" and not j.excluded:
                cycles.append(f"- `/kaji-incident-cycle {issue.number}`")
        alternative = (
            f"⚠ {j.alternative}" if isinstance(j, FollowupJudgement) and j.alternative else "-"
        )
        if j.excluded:
            planned = f"excluded (proposal: {proposal})"
        lines.append(
            "| "
            + " | ".join(
                _cell(cell)
                for cell in (
                    kind,
                    f"#{issue.number} {issue.title}",
                    when,
                    j.check,
                    alternative,
                    proposal,
                    planned,
                )
            )
            + " |"
        )
    blocks = [
        "\n".join(lines),
        "### Human tasks (who runs what)\n\n" + ("\n".join(human) or "- none"),
        "### `/kaji-incident-cycle` proposals (commands the maintainer starts)\n\n"
        + ("\n".join(cycles) or "- none"),
        "### Issues whose time has not come\n\n" + ("\n".join(not_yet) or "- none"),
    ]
    return "\n\n".join(blocks) + "\n"


def _render_ops(collected: Collected, ops: list[Op], comments: dict[int, str]) -> str:
    lines = ["## Writes after approval", "", f"Repo: `{collected.repo}`", ""]
    if not ops:
        lines.append("- no write")
    for op in ops:
        detail = ""
        if op.op == "comment":
            detail = f" ({op.comment_file}, sha256 {op.comment_sha256})"
        elif op.op == "check-items":
            assert op.items is not None
            issue = collected.issue(op.issue)
            assert issue.checklist is not None
            texts = [issue.checklist.items[n - 1].text for n in op.items]
            detail = " " + "; ".join(f"[{n}] {t}" for n, t in zip(op.items, texts, strict=True))
        elif op.op == "labels":
            detail = (
                f" now {op.labels_before} → after approval {op.labels_after}"
                f" (add {op.add_labels}, remove {op.remove_labels})"
            )
        elif op.op == "close":
            detail = f" reason={op.close_reason}"
        elif op.op == "mark-done":
            detail = " add state:done and remove the other state:* labels"
        lines.append(f"- seq {op.seq}: #{op.issue} {op.op}{detail}")
    lines.extend(["", "### Comment bodies (full text)", ""])
    for op in ops:
        if op.op != "comment":
            continue
        lines.append(f"----- #{op.issue} seq {op.seq} -----")
        lines.append(comment_body(comments[op.issue], collected.sweep_id, op.seq).rstrip("\n"))
        lines.append("----- end -----")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def plan_sha256(collected: Collected, ops: list[Op], comments: dict[int, str], table: str) -> str:
    """Return the SHA-256 of the canonical form of the plan."""
    canonical = {
        "repo": collected.repo,
        "sweep_id": collected.sweep_id,
        "ops": [op.model_dump(mode="json") for op in ops],
        "comments": {
            str(op.issue): sha256_text(comments[op.issue]) for op in ops if op.op == "comment"
        },
        "table": table,
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_text(encoded)


def read_comments(sweep_dir: Path, numbers: list[int]) -> dict[int, str]:
    """Read ``comments/<n>.md`` of ``numbers`` that exist."""
    comments: dict[int, str] = {}
    for number in numbers:
        path = sweep_dir / comment_relpath(number)
        if path.is_file():
            comments[number] = path.read_text(encoding="utf-8")
    return comments


def build_plan(collected: Collected, sweep_dir: Path) -> Plan:
    """Validate the judgements of ``sweep_dir`` and build the plan.

    Args:
        collected: ``collected.json``.
        sweep_dir: The sweep folder (``judgements.json`` and ``comments/``).

    Returns:
        The plan.

    Raises:
        PlanValidationError: With every violation of judgements and comment files.
        SweepInputError: If ``judgements.json`` cannot be read.
    """
    raw = load_judgements_raw(sweep_dir / "judgements.json")
    judgements, violations = validate_judgements(collected, raw)
    if violations:
        raise PlanValidationError(violations)
    comments = read_comments(sweep_dir, [issue.number for issue in collected.issues])
    ops, violations = build_ops(collected, judgements, comments)
    if violations:
        raise PlanValidationError(violations)
    table = render_table(collected, judgements, ops)
    text = table + "\n" + _render_ops(collected, ops, comments)
    return Plan(text=text, sha256=plan_sha256(collected, ops, comments, table), ops=ops)

"""Shared builders for the maintainer sweep tests (Issue #546)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from kaji_harness.scripts.maintainer_sweep.checklist import parse_checklist
from kaji_harness.scripts.maintainer_sweep.models import (
    Collected,
    IncidentLabels,
    SweepIssue,
    sha256_text,
)
from kaji_harness.scripts.maintainer_sweep.timing import judge_timing

REPO = "owner/name"
TODAY = date(2026, 12, 13)
K = "kaji:incident"
INCIDENT_LABELS = IncidentLabels(
    kind_label=K,
    initial_status_label=f"{K}:investigating",
    transient_label=f"{K}:cause:transient",
)
REPO_LABELS = sorted(
    [
        K,
        f"{K}:investigating",
        f"{K}:mitigated",
        f"{K}:resolved",
        f"{K}:cause:internal",
        f"{K}:cause:upstream",
        f"{K}:cause:environment",
        f"{K}:cause:transient",
        "type:bug",
        "state:done",
        "state:planned",
        "state:running",
        "state:aborted",
        "state:needs-maintainer",
        "state:hold",
    ]
)


def followup_body(
    timing_lines: list[str] | None = None,
    items: list[str] | None = None,
    heading: str = "## When it can be checked",
    items_heading: str = "## Unchecked items",
) -> str:
    """Build a follow-up body in the kaji-issue-close template shape."""
    lines = ["<!-- kaji-follow-up-parent: #100 -->", "", "## Parent Issue", "", "- #100 parent", ""]
    lines += [items_heading, ""]
    lines += items if items is not None else ["- [ ] first check", "- [ ] second check"]
    lines += [""]
    if timing_lines is not None:
        lines += [heading, ""] + timing_lines + [""]
    lines += ["## Reference docs", "", "- docs/dev/x.md", ""]
    return "\n".join(lines)


def make_followup(
    number: int,
    body: str | None = None,
    *,
    updated_at: str = "2026-12-01T00:00:00Z",
    closed: dict[int, bool | None] | None = None,
) -> SweepIssue:
    """Build a collected follow-up (timing decided with fake resolvers)."""
    text = body if body is not None else followup_body(["- 即時"])
    states = closed or {}
    timing = judge_timing(text, TODAY, lambda n: states.get(n, True), lambda tag: True)
    return SweepIssue(
        number=number,
        title=f"follow-up {number}",
        kind="followup",
        created_at="2026-11-01T00:00:00Z",
        updated_at=updated_at,
        body=text,
        body_sha256=sha256_text(text),
        labels=[],
        parent=100,
        timing=timing,
        checklist=parse_checklist(text),
    )


def make_incident(
    number: int,
    labels: list[str] | None = None,
    *,
    updated_at: str = "2026-12-01T00:00:00Z",
) -> SweepIssue:
    """Build a collected incident (default: mitigated + cause:upstream)."""
    body = "incident body"
    return SweepIssue(
        number=number,
        title=f"incident {number}",
        kind="incident",
        created_at="2026-11-01T00:00:00Z",
        updated_at=updated_at,
        body=body,
        body_sha256=sha256_text(body),
        labels=labels
        if labels is not None
        else [K, f"{K}:mitigated", f"{K}:cause:upstream", "type:bug"],
        age_days=42,
        occurrences=1,
        last_occurrence_at="2026-11-02T00:00:00Z",
        has_report=True,
    )


def make_collected(
    issues: list[SweepIssue], *, watch_declared: bool = True, sweep_id: str = "s-261213-090000"
) -> Collected:
    """Build ``collected.json`` content."""
    return Collected(
        schema_version=1,
        sweep_id=sweep_id,
        repo=REPO,
        collected_at="2026-12-13T09:00:00+09:00",
        today=TODAY.isoformat(),
        labels=REPO_LABELS,
        watch_declared=watch_declared,
        incident_labels=INCIDENT_LABELS,
        issues=issues,
    )


def write_sweep(
    sweep_dir: Path,
    collected: Collected,
    judgements: dict[str, object],
    comments: dict[int, str] | None = None,
) -> None:
    """Write ``collected.json`` / ``judgements.json`` / ``comments/<n>.md`` into ``sweep_dir``."""
    (sweep_dir / "comments").mkdir(parents=True, exist_ok=True)
    (sweep_dir / "collected.json").write_text(collected.model_dump_json(indent=2), "utf-8")
    (sweep_dir / "judgements.json").write_text(json.dumps(judgements, ensure_ascii=False), "utf-8")
    for number, text in (comments or {}).items():
        (sweep_dir / "comments" / f"{number}.md").write_text(text, "utf-8")

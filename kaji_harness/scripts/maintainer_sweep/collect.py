"""``collect``: gather open follow-up / incident Issues and decide their timing (Issue #546)."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from kaji_harness.recovery.incident import parse_occurrence_markers
from kaji_harness.scripts.maintainer_sweep.checklist import parse_checklist
from kaji_harness.scripts.maintainer_sweep.github import SweepGitHub, to_snapshot
from kaji_harness.scripts.maintainer_sweep.models import (
    SCHEMA_VERSION,
    Collected,
    IncidentLabels,
    SweepIssue,
    sha256_text,
    write_json_atomic,
)
from kaji_harness.scripts.maintainer_sweep.timing import judge_timing

_FOLLOWUP_MARKER_RE = re.compile(r"<!-- kaji-follow-up-parent: #(\d+) -->")
_REPORT_MARKER_RE = re.compile(r"<!-- kaji-verdict: step=report status=[A-Z_]+[ -]")


def sweep_root(artifacts_dir: Path) -> Path:
    """Return the folder that holds every sweep."""
    return artifacts_dir / "_watch" / "kaji-maintainer-sweep"


def new_sweep_id(artifacts_dir: Path, moment: datetime) -> str:
    """Return a sweep-id that does not collide (``-2`` etc. within the same second)."""
    base = f"s-{moment.strftime('%y%m%d-%H%M%S')}"
    candidate, n = base, 1
    while (sweep_root(artifacts_dir) / candidate).exists():
        n += 1
        candidate = f"{base}-{n}"
    return candidate


def find_followup_parent(body: str) -> int | None:
    """Return the parent of the first line that is entirely a follow-up marker.

    Only a trailing CR of each line is removed; a line with a CR inside is not a marker.
    """
    for line in body.split("\n"):
        if line.endswith("\r"):
            line = line[:-1]
        if "\r" in line:
            continue
        match = _FOLLOWUP_MARKER_RE.fullmatch(line)
        if match is not None:
            return int(match.group(1))
    return None


def _has_report(comment_bodies: list[str]) -> bool:
    for body in comment_bodies:
        first = body.split("\n", 1)[0].rstrip("\r")
        if _REPORT_MARKER_RE.match(first + " "):
            return True
    return False


def _age_days(created_at: str, today: date) -> int:
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00")).date()
    except ValueError:
        return 0
    return (today - created).days


def collect_issues(
    client: SweepGitHub,
    *,
    sweep_id: str,
    today: date,
    collected_at: str,
    incident_labels: IncidentLabels,
    watch_declared: bool,
) -> Collected:
    """Collect every open follow-up / incident Issue and decide its timing.

    Args:
        client: GET-only GitHub client.
        sweep_id: The new sweep-id.
        today: The date used for ``日付:``.
        collected_at: ISO time of the collection.
        incident_labels: ``[incident]`` label names.
        watch_declared: Whether the tracked config declares ``[watch]``.

    Returns:
        ``collected.json`` content.

    Raises:
        SweepGitHubError: If any GET fails (except a 404 that the timing rules allow).
    """
    raw_issues = client.list_open_issues()
    repo_labels = client.list_labels()
    issues: list[SweepIssue] = []
    for payload in raw_issues:
        snapshot = to_snapshot(payload)
        common = {
            "number": snapshot.number,
            "title": snapshot.title,
            "created_at": snapshot.created_at,
            "updated_at": snapshot.updated_at,
            "body": snapshot.body,
            "body_sha256": sha256_text(snapshot.body),
            "labels": snapshot.labels,
        }
        parent = find_followup_parent(snapshot.body)
        if parent is not None:
            timing = judge_timing(
                snapshot.body, today, client.issue_closed, client.release_published
            )
            issues.append(
                SweepIssue.model_validate(
                    {
                        **common,
                        "kind": "followup",
                        "parent": parent,
                        "timing": timing,
                        "checklist": parse_checklist(snapshot.body),
                    }
                )
            )
        elif incident_labels.kind_label in snapshot.labels:
            comments = client.list_comments(snapshot.number)
            occurrences = [
                comment for comment in comments if parse_occurrence_markers(comment.body)
            ]
            last = max((c.created_at for c in occurrences), default=None)
            issues.append(
                SweepIssue.model_validate(
                    {
                        **common,
                        "kind": "incident",
                        "age_days": _age_days(snapshot.created_at, today),
                        "occurrences": sum(
                            len(parse_occurrence_markers(c.body)) for c in occurrences
                        ),
                        "last_occurrence_at": last,
                        "has_report": _has_report([c.body for c in comments]),
                    }
                )
            )
    issues.sort(key=lambda issue: issue.number)
    return Collected(
        schema_version=SCHEMA_VERSION,
        sweep_id=sweep_id,
        repo=client.repo,
        collected_at=collected_at,
        today=today.isoformat(),
        labels=sorted(repo_labels),
        watch_declared=watch_declared,
        incident_labels=incident_labels,
        issues=issues,
    )


def write_collected(sweep_dir: Path, collected: Collected) -> Path:
    """Create the sweep folder and write ``collected.json``."""
    sweep_dir.mkdir(parents=True, exist_ok=False)
    (sweep_dir / "comments").mkdir()
    path = sweep_dir / "collected.json"
    write_json_atomic(path, collected.model_dump_json(indent=2) + "\n")
    return path

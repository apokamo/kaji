"""Data models of a maintainer sweep (Issue #546).

Every file of the sweep folder is read back later (``collected.json`` / ``ops.json`` /
``applied.jsonl``) or written by the LLM (``judgements.json``), so all of them are validated
with Pydantic (``extra="forbid"``).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

SCHEMA_VERSION: Literal[1] = 1

IssueKind = Literal["followup", "incident"]
TimingStatus = Literal["due", "not_yet", "unknown", "unspecified"]
LineStatus = Literal["due", "not_yet", "unknown"]
LineForm = Literal["immediate", "date", "close", "release", "other", "unreadable"]
FollowupAction = Literal["close", "check-only", "progress-comment", "none"]
IncidentProposal = Literal["incident-cycle", "close-with-basis", "merge"]
IncidentAction = Literal["close", "none"]
OpKind = Literal["comment", "check-items", "labels", "close", "mark-done"]
CloseReason = Literal["completed", "not planned"]
GuardKind = Literal["pre", "post", "conflict"]


class SweepInputError(ValueError):
    """A sweep file is missing or does not satisfy its schema."""


def sha256_text(text: str) -> str:
    """Return the hex SHA-256 of the UTF-8 encoding of ``text``."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimingLine(_Strict):
    """One condition line of ``## When it can be checked``."""

    text: str
    form: LineForm
    status: LineStatus
    detail: str = ""


class Timing(_Strict):
    """Decision of the whole timing section."""

    status: TimingStatus
    lines: list[TimingLine] = Field(default_factory=list)
    detail: str = ""


class ChecklistItem(_Strict):
    """One checkbox of the unchecked-items section (numbered from 1)."""

    number: int = Field(ge=1)
    checked: bool
    text: str


class Checklist(_Strict):
    """Checkboxes of the unchecked-items section, or why they cannot be read."""

    items: list[ChecklistItem] = Field(default_factory=list)
    error: str | None = None

    def unchecked_numbers(self) -> list[int]:
        """Return the numbers of the items that are still ``[ ]``."""
        return [item.number for item in self.items if not item.checked]


class IncidentLabels(_Strict):
    """``[incident]`` label names used for the label transition."""

    kind_label: str
    initial_status_label: str
    transient_label: str


class SweepIssue(_Strict):
    """One open Issue collected by ``collect``."""

    number: int = Field(ge=1)
    title: str
    kind: IssueKind
    created_at: str
    updated_at: str
    body: str
    body_sha256: str
    labels: list[str]
    parent: int | None = None
    timing: Timing | None = None
    checklist: Checklist | None = None
    age_days: int | None = None
    occurrences: int | None = None
    last_occurrence_at: str | None = None
    has_report: bool | None = None


class Collected(_Strict):
    """``collected.json`` (schema v1)."""

    schema_version: Literal[1]
    sweep_id: str
    repo: str
    collected_at: str
    today: str
    labels: list[str]
    watch_declared: bool
    incident_labels: IncidentLabels
    issues: list[SweepIssue]

    def issue(self, number: int) -> SweepIssue:
        """Return the collected Issue ``number``.

        Raises:
            KeyError: If the Issue was not collected.
        """
        for issue in self.issues:
            if issue.number == number:
                return issue
        raise KeyError(number)


class TimingOverride(_Strict):
    """LLM decision for an ``unknown`` / ``unspecified`` timing."""

    status: Literal["due", "not_yet"]
    reason: str

    @field_validator("reason")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason must not be empty")
        return value


class HumanTask(_Strict):
    """A check that only a person can run (D4)."""

    items: list[int]
    who: str = Field(min_length=1)
    what: str = Field(min_length=1)


class LabelChange(_Strict):
    """Incident label change (``add`` / ``remove``)."""

    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class FollowupJudgement(_Strict):
    """Judgement of a follow-up Issue."""

    check: str = Field(min_length=1)
    action: FollowupAction
    alternative: str | None = None
    items: list[int] | None = None
    timing_override: TimingOverride | None = None
    human_tasks: list[HumanTask] = Field(default_factory=list)
    excluded: bool = False


class IncidentJudgement(_Strict):
    """Judgement of an incident Issue."""

    check: str = Field(min_length=1)
    proposal: IncidentProposal
    action: IncidentAction
    labels: LabelChange | None = None
    merge_into: int | None = Field(default=None, ge=1)
    excluded: bool = False


Judgement = FollowupJudgement | IncidentJudgement


class Op(_Strict):
    """One approved write (``ops.json``)."""

    seq: int = Field(ge=1)
    issue: int = Field(ge=1)
    op: OpKind
    comment_file: str | None = None
    comment_sha256: str | None = None
    items: list[int] | None = None
    body_sha256: str | None = None
    new_body_sha256: str | None = None
    labels_before: list[str] | None = None
    labels_after: list[str] | None = None
    add_labels: list[str] | None = None
    remove_labels: list[str] | None = None
    close_reason: CloseReason | None = None
    updated_at: str | None = None


class OpsFile(_Strict):
    """``ops.json``."""

    schema_version: Literal[1]
    sweep_id: str
    plan_sha256: str
    ops: list[Op]


class AppliedRecord(_Strict):
    """One line of ``applied.jsonl`` (an op intent / result, or an Issue guard)."""

    issue: int
    at: str
    seq: int | None = None
    op: OpKind | None = None
    phase: Literal["intent", "result"] | None = None
    evidence: dict[str, str] | None = None
    guard: GuardKind | None = None
    observed_updated_at: str | None = None


def write_json_atomic(path: Path, payload: str) -> None:
    """Write ``payload`` to ``path`` atomically (tmp file + ``os.replace``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)


def load_collected(path: Path) -> Collected:
    """Read and validate ``collected.json``.

    Raises:
        SweepInputError: If the file is missing or invalid.
    """
    try:
        return Collected.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SweepInputError(f"collected.json not found: {path}") from None
    except ValidationError as exc:
        raise SweepInputError(f"invalid collected.json: {exc}") from exc


def load_ops(path: Path) -> OpsFile:
    """Read and validate ``ops.json``.

    Raises:
        SweepInputError: If the file is missing or invalid.
    """
    try:
        return OpsFile.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SweepInputError(f"ops.json not found (run table --ops-output): {path}") from None
    except ValidationError as exc:
        raise SweepInputError(f"invalid ops.json: {exc}") from exc


def load_judgements_raw(path: Path) -> dict[int, dict[str, object]]:
    """Read ``judgements.json`` as ``{issue number: raw object}``.

    The per-kind schema is validated by ``table.validate_judgements`` (it needs the collected
    kind of each Issue).

    Raises:
        SweepInputError: If the file is missing, not JSON, or not an object of objects keyed by
            Issue numbers.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SweepInputError(f"judgements.json not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise SweepInputError(f"judgements.json is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise SweepInputError("judgements.json must be an object keyed by Issue number")
    result: dict[int, dict[str, object]] = {}
    for key, value in raw.items():
        if not (isinstance(key, str) and key.isdigit() and int(key) >= 1):
            raise SweepInputError(f"judgements.json key is not an Issue number: {key!r}")
        if not isinstance(value, dict):
            raise SweepInputError(f"judgements.json[{key}] must be an object")
        result[int(key)] = value
    return result


def load_applied(path: Path) -> list[AppliedRecord]:
    """Read ``applied.jsonl`` (missing file = no records).

    Raises:
        SweepInputError: If a line is not a valid record.
    """
    if not path.exists():
        return []
    records: list[AppliedRecord] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(AppliedRecord.model_validate_json(line))
        except ValidationError as exc:
            raise SweepInputError(f"invalid applied.jsonl line {lineno}: {exc}") from exc
    return records


def append_applied(path: Path, record: AppliedRecord) -> None:
    """Append one record to ``applied.jsonl`` and flush it to disk."""
    with path.open("a", encoding="utf-8") as handle:
        handle.write(record.model_dump_json(exclude_none=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())

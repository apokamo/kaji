"""Tier profiles: resolve workflow step tiers to agent / model / effort (Issue #612).

A workflow step may declare only ``tier:``. The repository's tracked
``.kaji/config.toml`` maps tiers to ``agent`` / ``model`` / ``effort`` in named
profiles (``[profiles.<profile>.tiers.<tier>]``). Developers pick a profile with
``kaji run --profile`` or ``[execution] profile`` in ``config.local.toml``.

kaji itself ships no tier names, default mapping or model names: a workflow that
uses tiers without a selected profile is rejected instead of being filled in.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .agents import AGENT_CAPABILITIES
from .errors import ProfileRecordError, WorkflowValidationError
from .models import Workflow
from .workflow import TIER_NAME_PATTERN, validate_workflow

DEFAULT_PROFILE_NAME = "default"
PROFILE_RECORD_FILENAME = "profile.json"
PROFILE_RECORD_SCHEMA_VERSION: Literal[1] = 1

ProfileSource = Literal["cli", "config.local", "config", "default", "none"]


class TierBinding(BaseModel):
    """Agent, model and effort that one tier resolves to in a profile."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    agent: str
    model: str
    effort: str

    @field_validator("agent")
    @classmethod
    def _validate_agent(cls, value: str) -> str:
        if value not in AGENT_CAPABILITIES:
            raise ValueError(f"unknown agent {value!r} (allowed: {sorted(AGENT_CAPABILITIES)})")
        return value

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value

    @model_validator(mode="after")
    def _validate_effort(self) -> TierBinding:
        allowed = AGENT_CAPABILITIES[self.agent].effort_allowed
        if allowed is not None and self.effort not in allowed:
            raise ValueError(
                f"effort {self.effort!r} is not valid for agent {self.agent!r} "
                f"(allowed: {sorted(allowed)})"
            )
        return self


class Profile(BaseModel):
    """A named mapping from tier names to ``TierBinding``."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    tiers: dict[str, TierBinding] = Field(min_length=1)

    @field_validator("tiers")
    @classmethod
    def _validate_tier_names(cls, value: dict[str, TierBinding]) -> dict[str, TierBinding]:
        for tier in value:
            if not TIER_NAME_PATTERN.fullmatch(tier):
                raise ValueError(f"tier name {tier!r} must match {TIER_NAME_PATTERN.pattern}")
        return value


def parse_profiles(raw: object) -> dict[str, Profile]:
    """Validate the raw ``[profiles]`` table of ``.kaji/config.toml``.

    Args:
        raw: The parsed TOML value of ``profiles`` (``None`` when absent).

    Returns:
        Profiles keyed by name, in definition order. Empty when ``raw`` is None.

    Raises:
        ValueError: If the table, a profile name or a profile body is invalid.
            The message names the offending profile.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("[profiles] must be a table")
    profiles: dict[str, Profile] = {}
    for name, body in raw.items():
        if not TIER_NAME_PATTERN.fullmatch(name):
            raise ValueError(f"profile name {name!r} must match {TIER_NAME_PATTERN.pattern}")
        try:
            profiles[name] = Profile.model_validate(body)
        except ValidationError as e:
            details = "; ".join(
                f"profiles.{name}.{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
                if err["loc"]
                else f"profiles.{name}: {err['msg']}"
                for err in e.errors()
            )
            raise ValueError(f"[profile {name}] {details}") from e
    return profiles


@dataclass(frozen=True)
class ProfileSelection:
    """The profile chosen for a run and where the choice came from.

    Attributes:
        name: Profile name, or None when nothing is selected (source ``none``).
        source: ``cli`` / ``config.local`` / ``config`` / ``default`` / ``none``.
    """

    name: str | None
    source: ProfileSource


def select_profile(
    cli: str | None,
    configured: str | None,
    configured_source: Literal["config", "config.local"] | None,
    profiles: Mapping[str, Profile],
) -> ProfileSelection:
    """Select the profile by precedence: cli > config.local > config > ``default``.

    Args:
        cli: ``--profile`` value (including one passed by an automatic resume).
        configured: ``[execution] profile`` after the local overlay merge.
        configured_source: Which file set ``configured``.
        profiles: Profiles defined in the tracked config.

    Returns:
        The selection. Source ``none`` (name None) when nothing applies.

    Raises:
        WorkflowValidationError: If an explicitly named profile is not defined.
    """
    if cli is not None:
        selection = ProfileSelection(name=cli, source="cli")
    elif configured is not None and configured_source is not None:
        selection = ProfileSelection(name=configured, source=configured_source)
    elif DEFAULT_PROFILE_NAME in profiles:
        return ProfileSelection(name=DEFAULT_PROFILE_NAME, source="default")
    else:
        return ProfileSelection(name=None, source="none")
    if selection.name not in profiles:
        defined = ", ".join(profiles) or "(none)"
        raise WorkflowValidationError(
            f"[profile {selection.name}] Profile '{selection.name}' selected by "
            f"{selection.source} is not defined in .kaji/config.toml (defined: {defined})"
        )
    return selection


def uses_tiers(workflow: Workflow) -> bool:
    """Return whether any step of the workflow declares ``tier``."""
    return any(step.tier is not None for step in workflow.steps)


def apply_profile(
    workflow: Workflow,
    selection: ProfileSelection,
    profiles: Mapping[str, Profile],
) -> Workflow:
    """Fill tier-form steps with the selected profile's agent / model / effort.

    Direct-form and agent-less steps are kept as they are. The returned workflow
    is a new object that downstream validation and the runner can consume.

    Args:
        workflow: Workflow parsed by ``load_workflow``.
        selection: The selected profile.
        profiles: Profiles defined in the tracked config.

    Returns:
        The resolved workflow (the same object when no step uses a tier).

    Raises:
        WorkflowValidationError: If no profile is selected while tiers are used,
            or a tier is missing from the profile. Messages carry the profile name.
    """
    if not uses_tiers(workflow):
        return workflow
    if selection.name is None:
        tier_steps = ", ".join(step.id for step in workflow.steps if step.tier is not None)
        raise WorkflowValidationError(
            f"[profile {DEFAULT_PROFILE_NAME}] Workflow '{workflow.name}' uses tiers "
            f"(steps: {tier_steps}) but no profile is selected and profile "
            f"'{DEFAULT_PROFILE_NAME}' is not defined in .kaji/config.toml"
        )
    profile = profiles[selection.name]
    errors: list[str] = []
    resolved_steps = []
    for step in workflow.steps:
        if step.tier is None:
            resolved_steps.append(step)
            continue
        binding = profile.tiers.get(step.tier)
        if binding is None:
            errors.append(
                f"[profile {selection.name}] Step '{step.id}' uses tier '{step.tier}', "
                f"which is not defined in profile '{selection.name}' "
                f"(defined: {', '.join(profile.tiers)})"
            )
            continue
        resolved_steps.append(
            dataclasses.replace(
                step, agent=binding.agent, model=binding.model, effort=binding.effort
            )
        )
    if errors:
        raise WorkflowValidationError(errors)
    return dataclasses.replace(workflow, steps=resolved_steps)


def validate_resolved_workflow(workflow: Workflow, profile_name: str | None) -> None:
    """Run ``validate_workflow`` (L2) and prefix its errors with the profile name.

    Args:
        workflow: Workflow returned by ``apply_profile``.
        profile_name: Profile used for the resolution, or None when none applied.

    Raises:
        WorkflowValidationError: If L2 validation fails.
    """
    try:
        validate_workflow(workflow)
    except WorkflowValidationError as e:
        raise WorkflowValidationError(prefix_profile_errors(e.errors, profile_name)) from e


def prefix_profile_errors(messages: list[str], profile_name: str | None) -> list[str]:
    """Return ``messages`` with each one starting with ``[profile <name>]``.

    Messages that already carry a profile prefix are kept, and nothing is
    prefixed when ``profile_name`` is None (no profile applied).
    """
    if profile_name is None:
        return list(messages)
    prefix = f"[profile {profile_name}] "
    return [msg if msg.startswith("[profile ") else prefix + msg for msg in messages]


@dataclass(frozen=True)
class ResolvedStepRow:
    """One row of the resolved step table and of ``profile.json``."""

    id: str
    tier: str | None
    agent: str | None
    model: str | None
    effort: str | None


def resolved_rows(workflow: Workflow) -> list[ResolvedStepRow]:
    """Return the resolved agent / model / effort of every step, in order."""
    return [
        ResolvedStepRow(
            id=step.id, tier=step.tier, agent=step.agent, model=step.model, effort=step.effort
        )
        for step in workflow.steps
    ]


def format_resolved_table(workflow: Workflow) -> str:
    """Format the resolved steps as a fixed-width table.

    The TIER column shows ``(direct)`` for direct-form steps and ``-`` for
    agent-less steps.

    Args:
        workflow: Workflow returned by ``apply_profile``.

    Returns:
        The table text without a trailing newline.
    """
    header = ("STEP", "TIER", "AGENT", "MODEL", "EFFORT")
    rows: list[tuple[str, str, str, str, str]] = []
    for row in resolved_rows(workflow):
        if row.tier is not None:
            tier = row.tier
        elif row.agent is not None:
            tier = "(direct)"
        else:
            tier = "-"
        rows.append((row.id, tier, row.agent or "-", row.model or "-", row.effort or "-"))
    widths = [max(len(cells[i]) for cells in [header, *rows]) for i in range(len(header))]
    lines = [
        "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)).rstrip()
        for cells in [header, *rows]
    ]
    return "\n".join(lines)


def format_selection(selection: ProfileSelection) -> str:
    """Format the selection line shown before the resolved table."""
    name = selection.name if selection.name is not None else "(none)"
    return f"profile={name} (source={selection.source})"


class _ProfileRecordStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    tier: str | None
    agent: str | None
    model: str | None
    effort: str | None


class ProfileRecord(BaseModel):
    """Schema of ``runs/<run_id>/profile.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    profile: str | None
    source: ProfileSource
    workflow: str
    steps: list[_ProfileRecordStep]


def write_profile_record(run_dir: Path, selection: ProfileSelection, workflow: Workflow) -> Path:
    """Write ``profile.json`` with the profile name and every resolved step.

    The profile definition itself is not copied: a resume inherits only the
    name and reads the mapping from the config at resume time.

    Args:
        run_dir: ``runs/<run_id>/`` directory of the run.
        selection: The selected profile.
        workflow: Workflow returned by ``apply_profile``.

    Returns:
        Path of the written file.
    """
    record = ProfileRecord(
        schema_version=PROFILE_RECORD_SCHEMA_VERSION,
        profile=selection.name,
        source=selection.source,
        workflow=workflow.name,
        steps=[_ProfileRecordStep(**dataclasses.asdict(row)) for row in resolved_rows(workflow)],
    )
    path = run_dir / PROFILE_RECORD_FILENAME
    path.write_text(
        json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def read_profile_name(run_dir: Path) -> str | None:
    """Read the profile name recorded for a run.

    Args:
        run_dir: ``runs/<run_id>/`` directory of the parent run.

    Returns:
        The recorded profile name. None when the record is missing (runs made
        before Issue #612) or records no profile (``profile: null``).

    Raises:
        ProfileRecordError: The record exists but cannot be read or does not
            validate. The parent's profile name is then unknown, so callers stop
            the automatic resume before launching a child run.
    """
    path = run_dir / PROFILE_RECORD_FILENAME
    if not path.exists():
        return None
    try:
        record = ProfileRecord.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProfileRecordError(path, f"{type(exc).__name__}: {exc}") from exc
    except ValidationError as exc:
        messages = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'record'}: {item['msg']}"
            for item in exc.errors(include_url=False)
        )
        raise ProfileRecordError(path, messages) from exc
    return record.profile

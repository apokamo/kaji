"""Load and validate series YAML files against repository workflows."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ValidationError

from ..config import KajiConfig
from ..errors import ProfileRecordError, SeriesValidationError, WorkflowValidationError
from ..preflight import preflight_workflow
from ..profiles import (
    ProfileSelection,
    apply_profile,
    prefix_profile_errors,
    read_profile_name,
    select_profile,
    uses_tiers,
)
from ..workflow import load_workflow
from .models import SeriesConfig
from .state import SeriesState

#: Member statuses that ``--resume`` resumes from the parent run (see
#: ``SeriesRunner.run`` and ``SeriesRunner._reconcile_resume``).
_RESUMED_STATUSES: frozenset[str] = frozenset({"failed", "interrupted", "running"})


#: Where a member's profile name comes from (Issue #612 / #638)
MemberProfileOrigin = Literal["inherited", "recorded", "member", "current"]

_ORIGIN_LABELS: dict[str, str] = {
    "inherited": "inherited profile",
    "recorded": "recorded profile",
    "member": "member profile",
    "current": "profile",
}


@dataclass(frozen=True)
class MemberProfile:
    """The effective profile of one series member (Issue #612 / #638).

    Attributes:
        selection: Profile used for preflight and for the member's child run.
        origin: ``inherited`` (the name recorded by the parent run of a resumed
            failed / interrupted member), ``recorded`` (the name the series state
            recorded at start), ``member`` (the member's ``profile`` in the series
            YAML) or ``current`` (the configured selection).
    """

    selection: ProfileSelection
    origin: MemberProfileOrigin

    @property
    def label(self) -> str:
        """Return the origin as displayed by ``validate-series`` and ``--dry-run``."""
        if self.origin == "current":
            return f"current: {self.selection.source}"
        return self.origin

    def format_line(self, number: int, issue: int, workflow: str) -> str:
        """Return the ``<n>. issue #<issue>: <workflow> profile=<name> (<origin>)`` line."""
        name = self.selection.name or "(none)"
        return f"{number}. issue #{issue}: {workflow} profile={name} ({self.label})"


def _format_pydantic_errors(error: ValidationError) -> list[str]:
    """Render stable field-oriented Pydantic validation messages."""
    rendered: list[str] = []
    for item in error.errors(include_url=False):
        location = ".".join(str(part) for part in item["loc"]) or "series"
        rendered.append(f"{location}: {item['msg']}")
    return rendered


def load_series(path: Path, config: KajiConfig) -> SeriesConfig:
    """Load one series file and validate every member with the current selection.

    ``kaji run-series --resume`` instead combines :func:`parse_series`,
    :func:`inherited_member_profiles`, :func:`recorded_member_profiles` and
    :func:`validate_series_members` (Issue #612 / #638).

    Raises:
        SeriesValidationError: YAML, schema, path, profile or workflow validation fails.
    """
    series = parse_series(path)
    validate_series_members(series, config, {})
    return series


def series_state_path(artifacts_dir: Path, series_id: str) -> Path:
    """Return the durable state path of a series."""
    return artifacts_dir / "_series" / series_id / "state.json"


def parse_series(path: Path) -> SeriesConfig:
    """Parse and schema-validate a series file without checking its workflows.

    Raises:
        SeriesValidationError: The file cannot be read, parsed or validated.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SeriesValidationError(f"could not read {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise SeriesValidationError(f"could not read {path}: not UTF-8 text: {exc}") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SeriesValidationError(f"YAML parse error: {exc}") from exc
    try:
        series = SeriesConfig.model_validate(raw)
    except ValidationError as exc:
        raise SeriesValidationError(_format_pydantic_errors(exc)) from exc
    return series


def member_profiles(
    series: SeriesConfig,
    config: KajiConfig,
    inherited_profiles: Mapping[int, str],
    recorded_profiles: Mapping[int, str] | None = None,
) -> list[MemberProfile]:
    """Return the effective profile of every member, in member order.

    Precedence: the parent run's record (``inherited``) > the name the series state
    recorded at start (``recorded``) > the member's ``profile`` > the configured
    selection (``config.local`` > ``config`` > ``default``).

    Args:
        series: The validated series.
        config: Repository configuration (profiles and the configured selection).
        inherited_profiles: Member index → name recorded by the parent run.
        recorded_profiles: Member index → name recorded in the series state.

    Raises:
        SeriesValidationError: A selected profile is not defined in the config.
            Messages name the member, where the name came from and the profile.
    """
    recorded = recorded_profiles or {}
    profiles: list[MemberProfile] = []
    errors: list[str] = []
    for index, member in enumerate(series.members):
        candidates: tuple[tuple[str | None, MemberProfileOrigin], ...] = (
            (inherited_profiles.get(index), "inherited"),
            (recorded.get(index), "recorded"),
            (member.profile, "member"),
        )
        explicit: str | None = None
        origin: MemberProfileOrigin = "current"
        for name, source in candidates:
            if name is not None:
                explicit, origin = name, source
                break
        try:
            selection = select_profile(
                explicit,
                config.execution.profile,
                config.execution.profile_source,
                config.profiles,
            )
        except WorkflowValidationError as exc:
            label = _ORIGIN_LABELS[origin]
            errors.extend(
                f"members.{index} (issue #{member.issue}) {label}: {error}" for error in exc.errors
            )
            continue
        profiles.append(MemberProfile(selection=selection, origin=origin))
    if errors:
        raise SeriesValidationError(errors)
    return profiles


def recorded_member_profiles(
    state_path: Path,
    issue_closed: Callable[[int], bool],
) -> dict[int, str]:
    """Read the profile names the series state recorded for members ``--resume`` starts.

    Only a member that ``SeriesRunner`` actually starts uses its recorded name: a
    ``completed`` member is skipped, and a member whose Issue is closed now is either
    skipped as completed or stops the series before it starts. Their recorded names
    are neither read nor required to name a defined profile (Issue #638).

    Args:
        state_path: The series' ``state.json``. Absent → no recorded names.
        issue_closed: Whether the given Issue number is closed now (provider).

    Returns:
        Member index → recorded profile name (members recorded as null are absent).

    Raises:
        SeriesValidationError: The state file cannot be read or validated.
    """
    if not state_path.is_file():
        return {}
    state = SeriesState.load(state_path)
    recorded: dict[int, str] = {}
    for index, member in enumerate(state.members):
        if member.status == "completed" or member.profile is None:
            continue
        if issue_closed(member.issue):
            continue
        recorded[index] = member.profile
    return recorded


def inherited_member_profiles(
    state_path: Path,
    artifacts_dir: Path,
    issue_closed: Callable[[int], bool],
) -> dict[int, str]:
    """Read the profile names that ``--resume`` inherits for the members it resumes.

    The resumed members are the failed / interrupted ones and a member left
    ``running`` by a stopped series (``SeriesRunner._reconcile_resume`` turns it
    into ``interrupted``) whose Issue is still open. ``SeriesRunner`` never
    resumes a member whose Issue is closed: closed/completed is skipped as
    completed and any other closed state stops the series, so such a member's
    parent record is neither read nor required to name a defined profile. The
    parent run is the latest run of the member's Issue, the same run that the
    retry planner resumes. Members without a record, or whose record has
    ``profile: null``, are absent (current selection).

    Args:
        state_path: The series' ``state.json``. Absent → no inheritance.
        artifacts_dir: Repository artifacts directory.
        issue_closed: Whether the given Issue number is closed now (provider).

    Returns:
        Member index → inherited profile name.

    Raises:
        SeriesValidationError: A parent run's ``profile.json`` exists but cannot be
            read or validated (the inherited name is unknown).
    """
    if not state_path.is_file():
        return {}
    state = SeriesState.load(state_path)
    inherited: dict[int, str] = {}
    errors: list[str] = []
    for index, member in enumerate(state.members):
        if member.status not in _RESUMED_STATUSES:
            continue
        runs_dir = artifacts_dir / str(member.issue) / "runs"
        if not runs_dir.is_dir():
            continue
        candidates = sorted(path for path in runs_dir.iterdir() if path.is_dir())
        if not candidates or issue_closed(member.issue):
            continue
        try:
            name = read_profile_name(candidates[-1])
        except ProfileRecordError as exc:
            errors.append(f"members.{index} (issue #{member.issue}) inherited profile: {exc}")
            continue
        if name is not None:
            inherited[index] = name
    if errors:
        raise SeriesValidationError(errors)
    return inherited


def validate_series_members(
    series: SeriesConfig,
    config: KajiConfig,
    inherited_profiles: Mapping[int, str],
    recorded_profiles: Mapping[int, str] | None = None,
) -> None:
    """Validate every member workflow, resolved with the member's effective profile.

    Raises:
        SeriesValidationError: A path, profile or workflow is invalid.
    """
    selections = member_profiles(series, config, inherited_profiles, recorded_profiles)
    errors: list[str] = []
    repo_root = config.repo_root.resolve()
    for index, member in enumerate(series.members):
        candidate = repo_root / member.workflow
        resolved = candidate.resolve()
        try:
            resolved.relative_to(repo_root)
        except ValueError:
            errors.append(
                f"members.{index}.workflow must resolve inside repo root: {member.workflow}"
            )
            continue
        if not resolved.is_file():
            errors.append(f"members.{index}.workflow not found: {member.workflow}")
            continue
        selection = selections[index].selection
        try:
            workflow = apply_profile(load_workflow(resolved), selection, config.profiles)
            result = preflight_workflow(
                workflow,
                project_root=repo_root,
                skill_dir=config.paths.skill_dir,
            )
        except WorkflowValidationError as exc:
            errors.extend(
                f"members.{index}.workflow is invalid ({member.workflow}): {error}"
                for error in exc.errors
            )
            continue
        except OSError as exc:
            errors.append(
                f"members.{index}.workflow could not be loaded ({member.workflow}): {exc}"
            )
            continue
        if result.errors:
            profile_name = selection.name if uses_tiers(workflow) else None
            errors.extend(
                f"members.{index}.workflow is invalid ({member.workflow}): {error}"
                for error in prefix_profile_errors(result.errors, profile_name)
            )
            continue
        if workflow.requires_provider not in {"github", "any"}:
            errors.append(
                f"members.{index}.workflow requires provider "
                f"{workflow.requires_provider!r}, expected 'github' or 'any'"
            )
    if errors:
        raise SeriesValidationError(errors)

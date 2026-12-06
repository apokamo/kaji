"""Load and validate series YAML files against repository workflows."""

from __future__ import annotations

from collections.abc import Mapping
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


@dataclass(frozen=True)
class MemberProfile:
    """The effective profile of one series member (Issue #612).

    Attributes:
        selection: Profile used for preflight and for the member's child run.
        origin: ``current`` (the current selection) or ``inherited`` (the name
            recorded by the parent run of a resumed failed / interrupted member).
    """

    selection: ProfileSelection
    origin: Literal["current", "inherited"]


def _format_pydantic_errors(error: ValidationError) -> list[str]:
    """Render stable field-oriented Pydantic validation messages."""
    rendered: list[str] = []
    for item in error.errors(include_url=False):
        location = ".".join(str(part) for part in item["loc"]) or "series"
        rendered.append(f"{location}: {item['msg']}")
    return rendered


def load_series(
    path: Path,
    config: KajiConfig,
    resume_artifacts_dir: Path | None = None,
) -> SeriesConfig:
    """Load one series file and validate every referenced workflow.

    Args:
        path: Series YAML path.
        config: Repository configuration.
        resume_artifacts_dir: Artifacts directory when the series is resumed. Members
            that ``--resume`` retries are then validated with the profile name
            recorded by their parent run (Issue #612); others use the current selection.

    Raises:
        SeriesValidationError: YAML, schema, path, profile or workflow validation fails.
    """
    series = parse_series(path)
    inherited = (
        inherited_member_profiles(
            series_state_path(resume_artifacts_dir, series.id), resume_artifacts_dir
        )
        if resume_artifacts_dir is not None
        else {}
    )
    validate_series_members(series, config, inherited)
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
) -> list[MemberProfile]:
    """Return the effective profile of every member, in member order.

    Raises:
        SeriesValidationError: A selected (current or inherited) profile is not
            defined in the config. Messages name the member and the profile.
    """
    profiles: list[MemberProfile] = []
    errors: list[str] = []
    for index, member in enumerate(series.members):
        inherited = inherited_profiles.get(index)
        try:
            selection = select_profile(
                inherited,
                config.execution.profile,
                config.execution.profile_source,
                config.profiles,
            )
        except WorkflowValidationError as exc:
            label = "inherited profile" if inherited is not None else "profile"
            errors.extend(
                f"members.{index} (issue #{member.issue}) {label}: {error}" for error in exc.errors
            )
            continue
        origin: Literal["current", "inherited"] = (
            "inherited" if inherited is not None else "current"
        )
        profiles.append(MemberProfile(selection=selection, origin=origin))
    if errors:
        raise SeriesValidationError(errors)
    return profiles


def inherited_member_profiles(state_path: Path, artifacts_dir: Path) -> dict[int, str]:
    """Read the profile names that ``--resume`` inherits for the members it resumes.

    The resumed members are the failed / interrupted ones and a member left
    ``running`` by a stopped series: ``SeriesRunner._reconcile_resume`` turns the
    latter into ``interrupted`` (then resumed) or ``completed`` (then skipped, so
    the inherited name is unused). The parent run is the latest run of the
    member's Issue, the same run that the retry planner resumes. Members without
    a record, or whose record has ``profile: null``, are absent (current selection).

    Args:
        state_path: The series' ``state.json``. Absent → no inheritance.
        artifacts_dir: Repository artifacts directory.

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
        if not candidates:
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
) -> None:
    """Validate every member workflow, resolved with the member's effective profile.

    Raises:
        SeriesValidationError: A path, profile or workflow is invalid.
    """
    selections = member_profiles(series, config, inherited_profiles)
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

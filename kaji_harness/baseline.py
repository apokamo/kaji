"""Deterministic pytest baseline models and comparison logic."""

from __future__ import annotations

import configparser
import json
import tomllib
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kaji_harness.fsio import atomic_write

BASELINE_SCHEMA_VERSION: Literal[1] = 1
MASS_FAILURE_THRESHOLD = 10

BaselineStatus = Literal["clean", "known_failures", "blocked", "invalid", "not_applicable"]
FailureKind = Literal["FAILED", "ERROR"]
#: Why a repository is not measured (Issue #669): it declares no pytest configuration, or the
#: measuring interpreter cannot import pytest.
NotApplicableReason = Literal["no_pytest_config", "pytest_unavailable"]
#: Recorded in a not_applicable artifact and its evidence comment.
NOT_APPLICABLE_NOTE = (
    "no known-failure allowance: later steps run every gate of the repository's commit"
    " procedure as is"
)
#: Files whose contents can declare a pytest configuration.
PYTEST_CONFIG_FILES = ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini")


#: Full SHA-1 or SHA-256 commit ID. The value is passed to git, so anything else in a corrupted
#: artifact (a NUL, a ref name, ...) must fail validation instead (Issue #761).
COMMIT_ID_PATTERN = r"^([0-9a-f]{40}|[0-9a-f]{64})$"


class BaselineFailure(BaseModel):
    """One lossless pytest failure identity and human-readable summary."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    nodeid: str = Field(min_length=1)
    kind: FailureKind
    error_type: str = Field(min_length=1)
    message_head: str = ""

    @property
    def key(self) -> str:
        """Return the stable regression comparison key."""
        return f"{self.nodeid} | {self.kind} | {self.error_type}"


class BaselineSummary(BaseModel):
    """Machine-readable pytest summary counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    collected: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    errors: int = Field(ge=0)
    skipped: int = Field(ge=0)


class BaselineArtifact(BaseModel):
    """Validated source-of-truth artifact for one pre-implementation baseline."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    issue_id: str = Field(min_length=1)
    branch: str = Field(min_length=1)
    measured_commit: str = Field(pattern=COMMIT_ID_PATTERN)
    measured_at: datetime
    pytest_exit_code: int | None
    summary: BaselineSummary
    status: BaselineStatus
    stop_reason: str | None
    failures: list[BaselineFailure]
    note: str | None = None

    @model_validator(mode="after")
    def validate_classification(self) -> BaselineArtifact:
        """Reject artifacts whose status contradicts their structured report."""
        if self.status == "not_applicable":
            no_report = (
                self.pytest_exit_code is None
                and not self.failures
                and self.summary
                == BaselineSummary(collected=0, passed=0, failed=0, errors=0, skipped=0)
            )
            if self.stop_reason not in get_args(NotApplicableReason) or not no_report:
                raise ValueError(
                    "not_applicable baseline artifact requires a known reason and no pytest report"
                )
            if self.note != NOT_APPLICABLE_NOTE:
                raise ValueError("not_applicable baseline artifact must record the allowance note")
            return self
        if self.pytest_exit_code is None:
            raise ValueError("measured baseline artifact requires pytest_exit_code")
        classified_status, classified_reason = classify_baseline(
            self.pytest_exit_code,
            self.summary,
            self.failures,
        )
        if self.status == "invalid":
            if not self.stop_reason:
                raise ValueError("invalid baseline artifact requires stop_reason")
            return self
        if self.status != classified_status or self.stop_reason != classified_reason:
            raise ValueError("baseline status does not match exit code and failure report")
        return self


class FailureComparison(BaseModel):
    """Set comparison between baseline and current pytest failures."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Literal["ok", "regression"]
    regressions: list[str]
    matched_baseline: list[str]
    resolved: list[str]


class ScopeEvaluation(BaseModel):
    """Overlap result for agent-selected implementation scope paths."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Literal["ok", "stop"]
    stop: bool
    overlapping: list[str]
    baseline_status: BaselineStatus
    measured_commit: str


class PluginReport(BaseModel):
    """Validated JSON emitted by the internal pytest plugin."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: BaselineSummary
    failures: list[BaselineFailure]


def has_pytest_config(config_texts: Mapping[str, str]) -> bool:
    """Return whether the repository declares a pytest configuration.

    Args:
        config_texts: Contents of the files in ``PYTEST_CONFIG_FILES`` that exist at the
            repository root, keyed by file name. Other keys are ignored.

    Returns:
        True for ``[tool.pytest.ini_options]`` in ``pyproject.toml``, any ``pytest.ini``,
        ``[tool:pytest]`` in ``setup.cfg`` or ``[pytest]`` in ``tox.ini``. A file that cannot
        be parsed counts as a declaration, so the measurement runs and fails closed.
    """
    if "pytest.ini" in config_texts:
        return True
    pyproject = config_texts.get("pyproject.toml")
    if pyproject is not None:
        try:
            tool = tomllib.loads(pyproject).get("tool", {})
        except tomllib.TOMLDecodeError:
            return True
        pytest_table = tool.get("pytest", {}) if isinstance(tool, dict) else {}
        if isinstance(pytest_table, dict) and "ini_options" in pytest_table:
            return True
    for name, section in (("setup.cfg", "tool:pytest"), ("tox.ini", "pytest")):
        text = config_texts.get(name)
        if text is None:
            continue
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(text)
        except configparser.Error:
            return True
        if parser.has_section(section):
            return True
    return False


def not_applicable_reason(
    *, has_config: bool, pytest_importable: bool
) -> NotApplicableReason | None:
    """Decide whether the baseline is measured.

    Args:
        has_config: Whether the repository declares a pytest configuration.
        pytest_importable: Whether the measuring interpreter can import pytest.

    Returns:
        The not_applicable reason, or None when the baseline is measured as before.
    """
    if not has_config:
        return "no_pytest_config"
    if not pytest_importable:
        return "pytest_unavailable"
    return None


def classify_baseline(
    pytest_exit_code: int,
    summary: BaselineSummary,
    failures: list[BaselineFailure],
) -> tuple[BaselineStatus, str | None]:
    """Classify a validated pytest report with fail-closed exit handling."""
    if pytest_exit_code not in (0, 1):
        return "invalid", f"unexpected_exit_code:{pytest_exit_code}"

    failed_count = sum(failure.kind == "FAILED" for failure in failures)
    error_count = sum(failure.kind == "ERROR" for failure in failures)
    report_is_consistent = (
        summary.failed == failed_count
        and summary.errors == error_count
        and len(failures) == summary.failed + summary.errors
    )
    if not report_is_consistent:
        return "invalid", "inconsistent_report"

    failure_count = len(failures)
    if pytest_exit_code == 0:
        if failure_count != 0:
            return "invalid", "inconsistent_report"
        return "clean", None
    if failure_count == 0:
        return "invalid", "inconsistent_report"
    if failure_count > MASS_FAILURE_THRESHOLD:
        return "blocked", "mass_failures"
    return "known_failures", None


def compare_failures(
    baseline: list[BaselineFailure],
    current: list[BaselineFailure],
) -> FailureComparison:
    """Compare failures by the stable ``(nodeid, kind, error_type)`` key."""
    baseline_keys = {failure.key for failure in baseline}
    current_keys = {failure.key for failure in current}
    regressions = sorted(current_keys - baseline_keys)
    return FailureComparison(
        verdict="regression" if regressions else "ok",
        regressions=regressions,
        matched_baseline=sorted(current_keys & baseline_keys),
        resolved=sorted(baseline_keys - current_keys),
    )


def evaluate_scope(artifact: BaselineArtifact, scopes: list[str]) -> ScopeEvaluation:
    """Evaluate exact-file and directory-prefix overlap with baseline failures."""
    normalized_scopes = [PurePosixPath(scope).as_posix().rstrip("/") for scope in scopes]
    overlapping: list[str] = []
    for failure in artifact.failures:
        failure_path = PurePosixPath(failure.nodeid.split("::", 1)[0]).as_posix()
        if any(
            failure_path == scope or failure_path.startswith(scope + "/")
            for scope in normalized_scopes
        ):
            overlapping.append(failure.nodeid)
    overlapping = sorted(set(overlapping))
    return ScopeEvaluation(
        verdict="stop" if overlapping else "ok",
        stop=bool(overlapping),
        overlapping=overlapping,
        baseline_status=artifact.status,
        measured_commit=artifact.measured_commit,
    )


def save_artifact(path: Path, artifact: BaselineArtifact) -> None:
    """Atomically write one validated baseline artifact."""
    content = json.dumps(artifact.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
    atomic_write(path, content)


def load_artifact(path: Path) -> BaselineArtifact:
    """Load and validate one baseline artifact."""
    return BaselineArtifact.model_validate_json(path.read_text(encoding="utf-8"))


def load_plugin_report(path: Path) -> PluginReport:
    """Load and validate a lossless report emitted by the pytest plugin."""
    return PluginReport.model_validate_json(path.read_text(encoding="utf-8"))

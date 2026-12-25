"""Deterministic entrypoint for pytest baseline measurement and comparison."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import ValidationError

from kaji_harness.baseline import (
    BASELINE_SCHEMA_VERSION,
    NOT_APPLICABLE_NOTE,
    PYTEST_CONFIG_FILES,
    BaselineArtifact,
    BaselineStatus,
    BaselineSummary,
    NotApplicableReason,
    classify_baseline,
    compare_failures,
    evaluate_scope,
    has_pytest_config,
    load_artifact,
    load_plugin_report,
    not_applicable_reason,
    save_artifact,
)
from kaji_harness.config import KajiConfig
from kaji_harness.design_dir import LEGACY_DESIGN_DIR
from kaji_harness.errors import ConfigNotFoundError, MainWorktreeResolutionError
from kaji_harness.fsio import atomic_write
from kaji_harness.providers import get_provider, resolve_main_worktree

ARTIFACT_RELATIVE_PATH = Path(".kaji-artifacts/baseline/baseline.json")
REPORT_DIRECTORY = Path(".kaji-artifacts/baseline")
PASS_STATUSES: frozenset[BaselineStatus] = frozenset({"clean", "known_failures", "not_applicable"})
"""Baseline statuses that let the workflow go on to the implementation."""


def _git(worktree: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run one git command in the selected worktree."""
    return subprocess.run(
        ["git", *args],
        cwd=worktree,
        check=check,
        capture_output=True,
        text=True,
    )


def _effective_design_dir(worktree: Path) -> str:
    """Return ``[paths].design_dir`` of the worktree's tracked config (legacy default if unset).

    ``design_dir`` is read from the tracked ``.kaji/config.toml`` only, so discovering from
    the feature worktree is correct. A worktree without any kaji config (non-kaji fixture)
    falls back to the legacy default; an invalid config still fails loud.
    """
    try:
        config = KajiConfig.discover(worktree)
    except ConfigNotFoundError:
        return LEGACY_DESIGN_DIR
    return config.paths.design_dir or LEGACY_DESIGN_DIR


def _has_implementation_commit(worktree: Path, base_ref: str) -> bool:
    """Return whether HEAD contains a non-design commit beyond ``base_ref``.

    Args:
        worktree: Feature worktree whose HEAD is inspected.
        base_ref: Remote-side default branch ref (``<git_remote>/<default_branch>``).
            The local default branch is not used because it can lag behind the
            remote, which would count commits merged outside kaji as implementation.

    Returns:
        True when ``base_ref..HEAD`` has a commit touching paths outside the design dir.
    """
    design_dir = _effective_design_dir(worktree)
    result = _git(
        worktree,
        "log",
        "--format=%H",
        f"{base_ref}..HEAD",
        "--",
        ".",
        f":(exclude){design_dir}/**",
    )
    return bool(result.stdout.strip())


def _resolves_to_commit(worktree: Path, ref: str) -> bool:
    """Return whether ``ref`` resolves to a commit in the worktree."""
    result = _git(worktree, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    return result.returncode == 0


def _is_ancestor(worktree: Path, ancestor: str) -> bool:
    """Return whether one commit is an ancestor of worktree HEAD."""
    result = _git(worktree, "merge-base", "--is-ancestor", ancestor, "HEAD", check=False)
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def _is_dirty(worktree: Path) -> bool:
    """Return whether tracked or untracked worktree files are present."""
    return bool(_git(worktree, "status", "--porcelain").stdout.strip())


def _measuring_python(worktree: Path) -> Path:
    """Return the interpreter that runs the baseline pytest."""
    return worktree / ".venv" / "bin" / "python"


PYTEST_UNAVAILABLE_EXIT = 3
"""Exit code the import probe uses when pytest or the baseline plugin is not installed.

The exit code alone is not evidence: anything run during an import can exit 3 too. The probe
also prints ``PROBE_UNAVAILABLE_MARKER`` with a per-run nonce and the missing module name.
"""

PROBE_UNAVAILABLE_MARKER = "kaji-baseline-probe: module-not-installed"
"""Prefix of the stdout line the import probe prints only when an allowed module is missing."""

PROBE_NONCE_ENV = "KAJI_BASELINE_PROBE_NONCE"
"""Environment variable carrying the per-run nonce that the probe echoes back."""

_PROBE_MISSING_MODULES = ("pytest", "kaji_harness", "kaji_harness.pytest_baseline_plugin")

_IMPORT_PROBE = f"""
import os
import sys
try:
    import pytest
    import kaji_harness.pytest_baseline_plugin
except ModuleNotFoundError as error:
    if error.name in {_PROBE_MISSING_MODULES!r}:
        nonce = os.environ.get({PROBE_NONCE_ENV!r}, "")
        sys.stdout.write({PROBE_UNAVAILABLE_MARKER!r} + " " + nonce + " " + error.name + "\\n")
        sys.stdout.flush()
        sys.exit({PYTEST_UNAVAILABLE_EXIT})
    raise
"""


def _probe_reports_missing_module(stdout: str, nonce: str) -> bool:
    """Return whether the probe output names one allowed missing module with this run's nonce."""
    expected = {f"{PROBE_UNAVAILABLE_MARKER} {nonce} {module}" for module in _PROBE_MISSING_MODULES}
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    return bool(lines) and lines[-1] in expected


def _pytest_importable(worktree: Path) -> bool:
    """Return whether the measuring interpreter can import pytest and the baseline plugin.

    False only when the interpreter is absent, or when the probe proves that ``pytest`` /
    ``kaji_harness`` / the baseline plugin is not installed: exit ``PYTEST_UNAVAILABLE_EXIT``
    **and** a last stdout line ``PROBE_UNAVAILABLE_MARKER <nonce> <module>`` that echoes this
    run's random nonce and an allowed module name. Anything else is not evidence that pytest
    is missing: exit 3 without that line (for example ``SystemExit(3)`` raised while importing
    a module), another non-zero exit (a crash inside an import, 127 from a broken interpreter,
    a signal) and a launch error (``OSError``) return True, so the measurement itself fails
    closed as ``invalid`` (ABORT) instead of becoming a ``not_applicable`` PASS.
    """
    python = _measuring_python(worktree)
    if not python.exists():
        return False
    nonce = secrets.token_hex(16)
    env = os.environ.copy()
    env[PROBE_NONCE_ENV] = nonce
    try:
        result = subprocess.run(
            [str(python), "-c", _IMPORT_PROBE],
            cwd=worktree,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return True
    if result.returncode != PYTEST_UNAVAILABLE_EXIT:
        return True
    return not _probe_reports_missing_module(result.stdout, nonce)


def _not_applicable_reason(worktree: Path) -> NotApplicableReason | None:
    """Decide from the repository's declaration and the interpreter whether to measure."""
    config_texts = {
        name: (worktree / name).read_text(encoding="utf-8", errors="replace")
        for name in PYTEST_CONFIG_FILES
        if (worktree / name).is_file()
    }
    has_config = has_pytest_config(config_texts)
    return not_applicable_reason(
        has_config=has_config,
        pytest_importable=has_config and _pytest_importable(worktree),
    )


def _run_pytest(worktree: Path, report_path: Path) -> int:
    """Run pytest with the lossless plugin and return its exact exit code."""
    report_path.unlink(missing_ok=True)
    env = os.environ.copy()
    env["KAJI_BASELINE_REPORT_PATH"] = str(report_path)
    try:
        result = subprocess.run(
            [
                str(_measuring_python(worktree)),
                "-m",
                "pytest",
                "-p",
                "kaji_harness.pytest_baseline_plugin",
                "-n",
                "0",
            ],
            cwd=worktree,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        sys.stderr.write(f"pytest launch failed: {type(exc).__name__}: {exc}\n")
        return 127
    if result.stdout:
        sys.stderr.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode


def _artifact_path(worktree: Path) -> Path:
    """Return the fixed branch-scoped artifact path."""
    return worktree / ARTIFACT_RELATIVE_PATH


def _build_invalid_artifact(
    *,
    issue_id: str,
    branch: str,
    measured_commit: str,
    exit_code: int,
    stop_reason: str,
) -> BaselineArtifact:
    """Build a validated invalid artifact for a completed measurement attempt."""
    return BaselineArtifact(
        schema_version=BASELINE_SCHEMA_VERSION,
        issue_id=issue_id,
        branch=branch,
        measured_commit=measured_commit,
        measured_at=datetime.now(UTC),
        pytest_exit_code=exit_code,
        summary=BaselineSummary(collected=0, passed=0, failed=0, errors=0, skipped=0),
        status="invalid",
        stop_reason=stop_reason,
        failures=[],
    )


def _build_not_applicable_artifact(
    *,
    issue_id: str,
    branch: str,
    measured_commit: str,
    reason: NotApplicableReason,
) -> BaselineArtifact:
    """Build the artifact of a repository whose baseline is not measured (Issue #669)."""
    return BaselineArtifact(
        schema_version=BASELINE_SCHEMA_VERSION,
        issue_id=issue_id,
        branch=branch,
        measured_commit=measured_commit,
        measured_at=datetime.now(UTC),
        pytest_exit_code=None,
        summary=BaselineSummary(collected=0, passed=0, failed=0, errors=0, skipped=0),
        status="not_applicable",
        stop_reason=reason,
        failures=[],
        note=NOT_APPLICABLE_NOTE,
    )


def _format_comment(artifact: BaselineArtifact) -> str:
    """Render a deterministic evidence comment from one artifact."""
    lines = [
        "## Baseline Check result",
        "",
        "### Environment",
        "",
        f"- **Commit**: `{artifact.measured_commit}`",
        "- **Command**: `pytest`",
        f"- **Status**: `{artifact.status}`",
        f"- **pytest exit code**: `{artifact.pytest_exit_code}`",
        "",
        "### Baseline failures",
        "",
        "| nodeid | kind | error_type | Summary |",
        "|--------|------|------------|------|",
    ]
    for failure in artifact.failures:
        message = failure.message_head.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{failure.nodeid}` | {failure.kind} | {failure.error_type} | {message} |")
    if not artifact.failures:
        lines.append("| — | — | — | no failure report |")
    lines.extend(
        [
            "",
            "### Regression comparison key",
            "",
            "The artifact's `(nodeid, kind, error_type)` is the comparison key.",
        ]
    )
    if artifact.status == "not_applicable":
        lines.extend(
            [
                "",
                f"- **Not measured**: `{artifact.stop_reason}`",
                f"- **Known-failure allowance**: {artifact.note}",
            ]
        )
    elif artifact.stop_reason:
        lines.extend(["", f"- **Stop reason**: `{artifact.stop_reason}`"])
    return "\n".join(lines) + "\n"


def _resolve_run_config(worktree: Path, default_branch: str) -> KajiConfig:
    """Discover the config that selected the active run's provider.

    ``git worktree add`` does not copy the gitignored ``.kaji/config.local.toml``
    overlay into a feature worktree, so discovering from ``worktree`` can resolve
    ``provider.type`` from the tracked ``.kaji/config.toml`` even while the run
    itself uses the overlay's provider. Discover from the main worktree, which
    owns the overlay, and fall back to ``worktree`` only when the main worktree
    is unresolvable (non-git fixture / git CLI absent).
    """
    try:
        main_root = resolve_main_worktree(start_dir=worktree, default_branch=default_branch)
    except MainWorktreeResolutionError:
        return KajiConfig.discover(worktree)
    return KajiConfig.discover(main_root)


def _assert_provider_matches_run(config: KajiConfig) -> None:
    """Fail loud when the resolved provider differs from the runner's selection.

    Posting baseline evidence to the wrong forge is silent and unrecoverable, so
    a divergence must stop the step (design: comment failure emits no verdict and
    exits non-zero) instead of reaching ``comment_issue``.
    """
    expected = os.environ.get("KAJI_PROVIDER_TYPE", "").strip()
    if not expected:
        return
    resolved = config.provider.type if config.provider is not None else None
    if resolved != expected:
        raise ValueError(
            f"provider mismatch: the runner selected provider.type={expected!r} but "
            f"config discovery resolved {resolved!r} from {config.repo_root}. "
            "Baseline evidence was not posted. Check .kaji/config.local.toml."
        )


def _post_comment(
    worktree: Path,
    issue_id: str,
    artifact: BaselineArtifact,
    default_branch: str,
) -> None:
    """Post baseline evidence through the active provider."""
    config = _resolve_run_config(worktree, default_branch)
    _assert_provider_matches_run(config)
    provider = get_provider(config)
    provider.comment_issue(issue_id, _format_comment(artifact))


def _verdict_fields(
    artifact: BaselineArtifact,
    *,
    reused: bool = False,
) -> dict[str, str]:
    """Map artifact status to the workflow verdict contract."""
    status = "PASS" if artifact.status in PASS_STATUSES else "ABORT"
    evidence = (
        f"baseline_status={artifact.status}; measured_commit={artifact.measured_commit}; "
        f"pytest_exit_code={artifact.pytest_exit_code}; failures={len(artifact.failures)}; "
        f"reused={str(reused).lower()}"
    )
    if artifact.status == "not_applicable":
        evidence += f"; not_measured={artifact.stop_reason}; {artifact.note}"
    suggestion = ""
    if status == "ABORT":
        suggestion = (
            "Resolve the stop_reason and rerun the baseline step. If the artifact was lost after"
            " implementation commits, move the commits to another branch and measure again, or"
            " let a human decide how to proceed without a baseline."
        )
    return {
        "status": status,
        "reason": f"deterministic baseline classification: {artifact.status}",
        "evidence": evidence,
        "suggestion": suggestion,
    }


def _emit_verdict(fields: dict[str, str], verdict_path: Path | None) -> None:
    """Write artifact-primary pure YAML, then emit the compatible stdout block."""
    pure_yaml = yaml.safe_dump(fields, allow_unicode=True, sort_keys=False)
    if verdict_path is not None:
        atomic_write(verdict_path, pure_yaml)
    sys.stdout.write("---VERDICT---\n" + pure_yaml + "---END_VERDICT---\n")


_DEFAULT_GUARD_SUGGESTION = (
    "Clean the working tree and rerun. If the pre-change baseline cannot be restored after"
    " implementation commits, move the commits aside and measure again, or let a human decide."
)


def _emit_guard_abort(
    reason: str,
    evidence: str,
    verdict_path: Path | None,
    suggestion: str = _DEFAULT_GUARD_SUGGESTION,
) -> int:
    """Emit a policy ABORT without creating or overwriting the baseline artifact."""
    _emit_verdict(
        {
            "status": "ABORT",
            "reason": reason,
            "evidence": evidence,
            "suggestion": suggestion,
        },
        verdict_path,
    )
    return 0


def _load_reusable_artifact(worktree: Path) -> tuple[BaselineArtifact | None, str]:
    """Load the stored baseline when it was measured on an ancestor of HEAD.

    Args:
        worktree: Feature worktree that holds the artifact.

    Returns:
        The artifact and an empty string, or None and the evidence that a
        ``baseline_unrecoverable_post_implement`` ABORT reports.
    """
    try:
        artifact = load_artifact(_artifact_path(worktree))
    except (OSError, ValueError):
        return None, "implementation commit exists and no valid baseline artifact can be reused"
    # git merge-base fails instead of answering "no" when the commit does not exist.
    if not _resolves_to_commit(worktree, artifact.measured_commit) or not _is_ancestor(
        worktree, artifact.measured_commit
    ):
        return None, "artifact measured_commit is not an ancestor of current HEAD"
    return artifact, ""


def _reuse_artifact(
    worktree: Path,
    issue_id: str,
    artifact: BaselineArtifact,
    default_branch: str,
    verdict_path: Path | None,
) -> int:
    """Emit the verdict of the stored baseline without measuring or rewriting it."""
    if artifact.status != "clean":
        _post_comment(worktree, issue_id, artifact, default_branch)
    _emit_verdict(_verdict_fields(artifact, reused=True), verdict_path)
    return 0


def _measure(
    *,
    worktree: Path,
    issue_id: str,
    branch: str,
    git_remote: str,
    default_branch: str,
    verdict_path: Path | None,
) -> int:
    """Reuse the stored pre-implementation baseline, or measure it when that is safe."""
    stored, unusable_evidence = _load_reusable_artifact(worktree)
    if stored is not None and stored.status in PASS_STATUSES:
        return _reuse_artifact(worktree, issue_id, stored, default_branch, verdict_path)
    base_ref = f"{git_remote}/{default_branch}"
    if not _resolves_to_commit(worktree, base_ref):
        return _emit_guard_abort(
            "baseline_base_ref_unresolvable",
            f"{base_ref} does not resolve to a commit in {worktree}",
            verdict_path,
            suggestion=(
                f"Fetch {base_ref} with git fetch {git_remote} {default_branch}, then rerun."
                " If the remote name or default branch differs, check the"
                " provider.<type>.git_remote / default_branch settings."
            ),
        )
    if _has_implementation_commit(worktree, base_ref):
        if stored is None:
            return _emit_guard_abort(
                "baseline_unrecoverable_post_implement",
                unusable_evidence,
                verdict_path,
            )
        return _reuse_artifact(worktree, issue_id, stored, default_branch, verdict_path)

    if _is_dirty(worktree):
        return _emit_guard_abort(
            "dirty_worktree",
            "git status --porcelain returned implementation-uncommitted paths",
            verdict_path,
        )

    measured_commit = _git(worktree, "rev-parse", "HEAD").stdout.strip()
    reason = _not_applicable_reason(worktree)
    if reason is not None:
        artifact = _build_not_applicable_artifact(
            issue_id=issue_id,
            branch=branch,
            measured_commit=measured_commit,
            reason=reason,
        )
        save_artifact(_artifact_path(worktree), artifact)
        _post_comment(worktree, issue_id, artifact, default_branch)
        _emit_verdict(_verdict_fields(artifact), verdict_path)
        return 0
    report_path = worktree / REPORT_DIRECTORY / "report-measure.json"
    exit_code = _run_pytest(worktree, report_path)
    try:
        report = load_plugin_report(report_path)
    except (FileNotFoundError, ValidationError, ValueError):
        artifact = _build_invalid_artifact(
            issue_id=issue_id,
            branch=branch,
            measured_commit=measured_commit,
            exit_code=exit_code,
            stop_reason="report_missing_or_invalid",
        )
    else:
        status, stop_reason = classify_baseline(exit_code, report.summary, report.failures)
        artifact = BaselineArtifact(
            schema_version=BASELINE_SCHEMA_VERSION,
            issue_id=issue_id,
            branch=branch,
            measured_commit=measured_commit,
            measured_at=datetime.now(UTC),
            pytest_exit_code=exit_code,
            summary=report.summary,
            status=status,
            stop_reason=stop_reason,
            failures=report.failures,
        )
    save_artifact(_artifact_path(worktree), artifact)
    if artifact.status != "clean":
        _post_comment(worktree, issue_id, artifact, default_branch)
    _emit_verdict(_verdict_fields(artifact), verdict_path)
    return 0


def _evaluate(worktree: Path, scopes: list[str]) -> int:
    """Print the deterministic same-area evaluation as one JSON object."""
    artifact_path = _artifact_path(worktree)
    try:
        artifact = load_artifact(artifact_path)
    except (FileNotFoundError, ValidationError, ValueError):
        print(json.dumps({"verdict": "missing_baseline", "stop": True, "overlapping": []}))
        return 0
    if not _is_ancestor(worktree, artifact.measured_commit):
        print(json.dumps({"verdict": "stale_baseline", "stop": True, "overlapping": []}))
        return 0
    print(evaluate_scope(artifact, scopes).model_dump_json())
    return 0


def _compare(worktree: Path) -> int:
    """Run current pytest and print a deterministic regression comparison."""
    artifact_path = _artifact_path(worktree)
    try:
        artifact = load_artifact(artifact_path)
    except (FileNotFoundError, ValidationError, ValueError):
        print(json.dumps({"verdict": "missing_baseline", "regressions": []}))
        return 0
    if not _is_ancestor(worktree, artifact.measured_commit):
        print(json.dumps({"verdict": "stale_baseline", "regressions": []}))
        return 0
    report_path = worktree / REPORT_DIRECTORY / "report-compare.json"
    exit_code = _run_pytest(worktree, report_path)
    try:
        report = load_plugin_report(report_path)
    except (FileNotFoundError, ValidationError, ValueError):
        print(
            json.dumps(
                {
                    "verdict": "regression",
                    "regressions": ["pytest report missing or invalid"],
                    "current_exit_code": exit_code,
                }
            )
        )
        return 0
    comparison = compare_failures(artifact.failures, report.failures)
    payload = comparison.model_dump(mode="json")
    current_status, current_stop_reason = classify_baseline(
        exit_code,
        report.summary,
        report.failures,
    )
    if current_status in {"blocked", "invalid"}:
        payload["verdict"] = "regression"
        payload["regressions"] = [
            *payload["regressions"],
            current_stop_reason or current_status,
        ]
    payload.update(
        {
            "current_exit_code": exit_code,
            "measured_commit": artifact.measured_commit,
            "current_commit": _git(worktree, "rev-parse", "HEAD").stdout.strip(),
        }
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse mode and environment-overridable entrypoint arguments."""
    parser = argparse.ArgumentParser(prog="baseline-precheck")
    parser.add_argument("--worktree", default=os.environ.get("KAJI_WORKTREE_DIR"))
    parser.add_argument("--issue", default=os.environ.get("KAJI_ISSUE_ID"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--evaluate", action="store_true")
    modes.add_argument("--compare", action="store_true")
    parser.add_argument("--scope", action="append", default=[])
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Dispatch measure, evaluate, or compare mode."""
    args = _parse_args(argv)
    if not args.worktree:
        raise ValueError("KAJI_WORKTREE_DIR or --worktree is required")
    worktree = Path(args.worktree).resolve(strict=True)
    if args.evaluate:
        if not args.scope:
            raise ValueError("--evaluate requires at least one --scope")
        return _evaluate(worktree, list(args.scope))
    if args.compare:
        return _compare(worktree)
    if not args.issue:
        raise ValueError("KAJI_ISSUE_ID or --issue is required in measure mode")
    verdict_path_raw = os.environ.get("KAJI_VERDICT_PATH")
    verdict_path = Path(verdict_path_raw) if verdict_path_raw else None
    branch = (
        os.environ.get("KAJI_BRANCH_NAME")
        or _git(worktree, "branch", "--show-current").stdout.strip()
    )
    default_branch = os.environ.get("KAJI_DEFAULT_BRANCH", "main")
    git_remote = os.environ.get("KAJI_GIT_REMOTE", "origin")
    return _measure(
        worktree=worktree,
        issue_id=str(args.issue),
        branch=branch,
        git_remote=git_remote,
        default_branch=default_branch,
        verdict_path=verdict_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())

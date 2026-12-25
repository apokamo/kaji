"""Network-free subprocess coverage for sequential series CLI commands."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_WORKTREE_ROOT = Path(__file__).resolve().parents[1]


def _kaji(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run this checkout's kaji (not whichever ``kaji`` is on PATH) as a subprocess."""
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_WORKTREE_ROOT}{os.pathsep}{existing}" if existing else str(_WORKTREE_ROOT)
    )
    return subprocess.run(
        [sys.executable, "-m", "kaji_harness.cli_main", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.fixture
def series_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Create a minimal GitHub-configured repo without external provider access."""
    kaji_dir = tmp_path / ".kaji"
    workflow_dir = kaji_dir / "wf" / "official"
    series_dir = kaji_dir / "series"
    workflow_dir.mkdir(parents=True)
    series_dir.mkdir()
    (kaji_dir / "config.toml").write_text(
        "[paths]\n"
        'artifacts_dir = "artifacts"\n'
        'skill_dir = ".claude/skills"\n'
        "[execution]\n"
        "default_timeout = 60\n"
        "[provider]\n"
        'type = "github"\n'
        "[provider.github]\n"
        'repo = "owner/name"\n',
        encoding="utf-8",
    )
    (workflow_dir / "dev.yaml").write_text(
        "name: dev\n"
        "description: test\n"
        "requires_provider: github\n"
        "execution_policy: auto\n"
        "steps:\n"
        "  - id: done\n"
        '    exec: ["true"]\n'
        "    on:\n"
        "      PASS: end\n",
        encoding="utf-8",
    )
    series = series_dir / "acceptance.yaml"
    series.write_text(
        "id: acceptance\n"
        "parent_issue: 291\n"
        "strategy: sequential\n"
        "members:\n"
        "  - issue: 282\n"
        "    workflow: .kaji/wf/official/dev.yaml\n"
        "on_failure: stop\n",
        encoding="utf-8",
    )
    return tmp_path, series


def test_validate_series_real_cli(series_repo: tuple[Path, Path]) -> None:
    repo, series = series_repo
    result = subprocess.run(
        ["kaji", "validate-series", str(series)],
        cwd=repo,
        env=checkout_env(),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "1 members" in result.stdout


def test_validate_series_aggregates_multiple_files(
    series_repo: tuple[Path, Path],
) -> None:
    repo, series = series_repo
    second = series.with_name("second.yaml")
    second.write_text(
        series.read_text(encoding="utf-8").replace("id: acceptance", "id: second"),
        encoding="utf-8",
    )
    result = subprocess.run(
        ["kaji", "validate-series", str(series), str(second)],
        cwd=repo,
        env=checkout_env(),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert str(series) in result.stdout
    assert str(second) in result.stdout

    second.write_text("id: Bad_ID\nmembers: []\n", encoding="utf-8")
    mixed = subprocess.run(
        ["kaji", "validate-series", str(series), str(second)],
        cwd=repo,
        env=checkout_env(),
        capture_output=True,
        text=True,
    )
    assert mixed.returncode == 1
    assert str(series) in mixed.stdout
    assert str(second) in mixed.stderr


def test_run_series_dry_run_has_no_side_effects(series_repo: tuple[Path, Path]) -> None:
    repo, series = series_repo
    result = subprocess.run(
        ["kaji", "run-series", str(series), "--dry-run"],
        cwd=repo,
        env=checkout_env(),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "issue #282" in result.stdout
    assert "sha256:" in result.stdout
    assert not (repo / "artifacts" / "_series").exists()


def test_validate_series_real_cli_reports_schema_error(
    series_repo: tuple[Path, Path],
) -> None:
    repo, series = series_repo
    series.write_text("id: Bad_ID\nmembers: []\n", encoding="utf-8")
    result = subprocess.run(
        ["kaji", "validate-series", str(series)],
        cwd=repo,
        env=checkout_env(),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "id" in result.stderr
    assert "members" in result.stderr


def test_member_profile_through_the_real_cli(series_repo: tuple[Path, Path]) -> None:
    """Issue #638 OB 1: ``profile`` on a member was rejected by the real CLI."""
    repo, series = series_repo
    config = repo / ".kaji" / "config.toml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "[profiles.default.tiers]\n"
        + 'create-strong = { agent = "claude", model = "opus", effort = "high" }\n'
        + "[profiles.thorough.tiers]\n"
        + 'create-strong = { agent = "claude", model = "sonnet", effort = "high" }\n',
        encoding="utf-8",
    )
    series.write_text(
        series.read_text(encoding="utf-8").replace(
            "    workflow: .kaji/wf/official/dev.yaml\n",
            "    workflow: .kaji/wf/official/dev.yaml\n    profile: thorough\n",
        ),
        encoding="utf-8",
    )
    validated = _kaji("validate-series", str(series), cwd=repo)
    assert validated.returncode == 0, validated.stderr
    assert "profile=thorough (member)" in validated.stdout
    planned = _kaji("run-series", str(series), "--dry-run", cwd=repo)
    assert planned.returncode == 0, planned.stderr
    assert "1. issue #282: .kaji/wf/official/dev.yaml profile=thorough (member)" in planned.stdout
    assert not (repo / "artifacts" / "_series").exists()


def test_validate_series_non_utf8_file_has_no_traceback(series_repo: tuple[Path, Path]) -> None:
    """Issue #714: the process ends with a per-file error and validates the rest."""
    repo, series = series_repo
    bad = series.with_name("bad.yaml")
    bad.write_bytes(b"id: \xff\xfe\n")
    result = _kaji("validate-series", str(bad), str(series), cwd=repo)
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert f"could not read {bad}: not UTF-8 text: " in result.stderr
    assert f"✓ {series} (1 members)" in result.stdout

"""``kaji config default-branch`` を検証する（Issue #589）。

手動起動の ``/kaji-pr-verify`` は harness が注入する ``[default_branch]`` を持たないため、この
コマンドで overlay 込みの ``provider.github.default_branch`` を取得する。

- medium: in-process の CLI handler と tmp の config ファイル
"""

from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from kaji_harness.commands.main import main

_GITHUB = '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/name"\n'


def _write_config(repo: Path, *, provider: str = _GITHUB, overlay: str = "") -> Path:
    kaji_dir = repo / ".kaji"
    kaji_dir.mkdir(parents=True, exist_ok=True)
    (kaji_dir / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n" + provider,
        encoding="utf-8",
    )
    if overlay:
        (kaji_dir / "config.local.toml").write_text(overlay, encoding="utf-8")
    return repo


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = main(argv)
        except SystemExit as e:
            rc = int(e.code) if isinstance(e.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


@pytest.mark.medium
class TestConfigDefaultBranchCommand:
    def test_unset_prints_main(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo")
        rc, stdout, stderr = _run_cli(["config", "default-branch", "--workdir", str(repo)])
        assert rc == 0, stderr
        assert stdout == "main\n"

    def test_configured_prints_value(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo", provider=_GITHUB + 'default_branch = "trunk"\n')
        rc, stdout, stderr = _run_cli(["config", "default-branch", "--workdir", str(repo)])
        assert rc == 0, stderr
        assert stdout == "trunk\n"

    def test_overlay_overrides_tracked_value(self, tmp_path: Path) -> None:
        repo = _write_config(
            tmp_path / "repo",
            overlay='[provider.github]\nrepo = "owner/name"\ndefault_branch = "develop"\n',
        )
        rc, stdout, stderr = _run_cli(["config", "default-branch", "--workdir", str(repo)])
        assert rc == 0, stderr
        assert stdout == "develop\n"

    def test_missing_config_exits_2(self, outside_project_tmp_path: Path) -> None:
        rc, stdout, stderr = _run_cli(
            ["config", "default-branch", "--workdir", str(outside_project_tmp_path)]
        )
        assert rc == 2
        assert stdout == ""
        assert "Error:" in stderr

    def test_missing_provider_exits_2(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo", provider="")
        rc, stdout, stderr = _run_cli(["config", "default-branch", "--workdir", str(repo)])
        assert rc == 2
        assert stdout == ""
        assert "Error:" in stderr

    def test_invalid_workdir_exits_2(self, tmp_path: Path) -> None:
        rc, stdout, stderr = _run_cli(
            ["config", "default-branch", "--workdir", str(tmp_path / "nope")]
        )
        assert rc == 2
        assert stdout == ""
        assert "is not a valid directory" in stderr

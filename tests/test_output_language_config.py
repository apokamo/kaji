"""``[output] language`` と ``kaji config output-language`` を検証する（Issue #582）。

- small: ``KajiConfig._load`` による ``[output]`` の解析と検証
- medium: in-process の CLI handler と tmp の config ファイル
- large: 実 subprocess で ``kaji config output-language`` を起動する
"""

from __future__ import annotations

import io
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from kaji_harness.commands.main import main
from kaji_harness.config import KajiConfig
from kaji_harness.errors import ConfigLoadError

_BASE = (
    '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
    "[execution]\ndefault_timeout = 1800\n\n"
    '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/name"\n\n'
)


def _write_config(repo: Path, extra: str = "", *, overlay: str = "") -> Path:
    kaji_dir = repo / ".kaji"
    kaji_dir.mkdir(parents=True, exist_ok=True)
    (kaji_dir / "config.toml").write_text(_BASE + extra, encoding="utf-8")
    if overlay:
        (kaji_dir / "config.local.toml").write_text(overlay, encoding="utf-8")
    return repo


def _load(repo: Path) -> KajiConfig:
    return KajiConfig._load(repo / ".kaji" / "config.toml")


@pytest.mark.small
class TestOutputLanguageParsing:
    def test_missing_section_defaults_to_en(self, tmp_path: Path) -> None:
        assert _load(_write_config(tmp_path)).output.language == "en"

    def test_missing_key_defaults_to_en(self, tmp_path: Path) -> None:
        assert _load(_write_config(tmp_path, "[output]\n")).output.language == "en"

    @pytest.mark.parametrize("tag", ["ja", "en", "pt-BR", "zh-Hant", "ja-JP"])
    def test_valid_tag_is_kept(self, tmp_path: Path, tag: str) -> None:
        repo = _write_config(tmp_path, f'[output]\nlanguage = "{tag}"\n')
        assert _load(repo).output.language == tag

    @pytest.mark.parametrize(
        "value",
        ['""', '" ja"', '"ja "', '"ja\\n"', '"日本語"', "1", '"j"', '"ja_JP"', '"-ja"'],
    )
    def test_invalid_value_raises(self, tmp_path: Path, value: str) -> None:
        repo = _write_config(tmp_path, f"[output]\nlanguage = {value}\n")
        with pytest.raises(ConfigLoadError, match="output"):
            _load(repo)

    def test_non_table_section_raises(self, tmp_path: Path) -> None:
        # top-level key は最初の table header より前に置く必要がある
        kaji_dir = tmp_path / ".kaji"
        kaji_dir.mkdir(parents=True)
        (kaji_dir / "config.toml").write_text('output = "ja"\n' + _BASE, encoding="utf-8")
        repo = tmp_path
        with pytest.raises(ConfigLoadError, match=r"\[output\] must be a table"):
            _load(repo)

    def test_unknown_key_raises(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path, '[output]\nlanguage = "ja"\nlang = "ja"\n')
        with pytest.raises(ConfigLoadError, match="output"):
            _load(repo)

    def test_overlay_does_not_override(self, tmp_path: Path) -> None:
        repo = _write_config(
            tmp_path, '[output]\nlanguage = "ja"\n', overlay='[output]\nlanguage = "fr"\n'
        )
        assert _load(repo).output.language == "ja"

    def test_overlay_only_does_not_set(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path, overlay='[output]\nlanguage = "fr"\n')
        assert _load(repo).output.language == "en"


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = main(argv)
        except SystemExit as e:
            rc = int(e.code) if isinstance(e.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


@pytest.mark.medium
class TestConfigOutputLanguageCommand:
    def test_unset_prints_en(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo")
        rc, stdout, stderr = _run_cli(["config", "output-language", "--workdir", str(repo)])
        assert rc == 0, stderr
        assert stdout == "en\n"

    def test_configured_prints_value(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo", '[output]\nlanguage = "ja"\n')
        rc, stdout, stderr = _run_cli(["config", "output-language", "--workdir", str(repo)])
        assert rc == 0, stderr
        assert stdout == "ja\n"

    def test_invalid_value_exits_2(self, tmp_path: Path) -> None:
        repo = _write_config(tmp_path / "repo", '[output]\nlanguage = "日本語"\n')
        rc, stdout, stderr = _run_cli(["config", "output-language", "--workdir", str(repo)])
        assert rc == 2
        assert stdout == ""
        assert "Error:" in stderr

    def test_missing_config_exits_2(self, outside_project_tmp_path: Path) -> None:
        rc, stdout, stderr = _run_cli(
            ["config", "output-language", "--workdir", str(outside_project_tmp_path)]
        )
        assert rc == 2
        assert stdout == ""
        assert "Error:" in stderr

    def test_invalid_workdir_exits_2(self, tmp_path: Path) -> None:
        rc, stdout, stderr = _run_cli(
            ["config", "output-language", "--workdir", str(tmp_path / "nope")]
        )
        assert rc == 2
        assert stdout == ""
        assert "is not a valid directory" in stderr


@pytest.mark.large
@pytest.mark.large_local
def test_output_language_cli_subprocess(tmp_path: Path) -> None:
    repo = _write_config(tmp_path / "repo", '[output]\nlanguage = "ja"\n')
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kaji_harness.cli_main",
            "config",
            "output-language",
            "--workdir",
            str(repo),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ja\n"

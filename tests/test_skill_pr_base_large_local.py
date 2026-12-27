"""手で実行した ``kaji-i-pr`` が、PR の作成先を設定から決めることを検証する（Issue #814）。

Step 4 のブロックを、この checkout の ``kaji`` と代わりの ``gh`` で実行し、``gh`` に届いた引数を見る。
代わりの ``kaji`` では、設定を読むコマンドの名前やオプションの誤りを見つけられない。network は使わない。
workflow から実行したときは ``tests/test_skill_passed_version.py`` が確かめる。
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks, install_kaji

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-i-pr" / "SKILL.md"
_STUB_GH = """#!/bin/sh
[ "$1" = --version ] && echo "gh version 2.83.0 (2025-01-01)" && exit 0
echo "$1 $2 $3 $4" >> "$STUB_LOG"
echo "https://github.com/o/r/pull/42"
"""
_CONFIG = """[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"

[execution]
default_timeout = 1800

[provider]
type = "github"

[provider.github]
repo = "o/r"
"""


def _create_pr(tmp_path: Path, setting: str) -> tuple[str, str, str]:
    """ブロックを実行し、``abort_reason``、``pr_ref``、``gh`` の呼び出しの記録を返す。"""
    worktree, fake_bin, log = tmp_path / "worktree", tmp_path / "bin", tmp_path / "log"
    (worktree / ".kaji").mkdir(parents=True)
    (worktree / ".kaji" / "config.toml").write_text(_CONFIG + setting, encoding="utf-8")
    install_kaji(fake_bin)
    (fake_bin / "gh").write_text(_STUB_GH, encoding="utf-8")
    (fake_bin / "gh").chmod(0o755)
    log.touch()
    [block] = [
        block
        for block in extract_shell_blocks(_SKILL.read_text(encoding="utf-8"))
        if "kaji pr create" in block
    ]
    script = block.replace("[worktree_dir]", str(worktree))
    proc = subprocess.run(
        ["bash", "-c", f'{script}\nprintf "%s\\n%s\\n" "$abort_reason" "${{pr_ref:-}}"'],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_LOG": str(log),
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    reason, pr_ref = proc.stdout.splitlines()
    return reason, pr_ref, log.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("setting", "base"), [('default_branch = "develop"\n', "develop"), ("", "main")]
)
def test_manual_run_uses_the_configured_branch(tmp_path: Path, setting: str, base: str) -> None:
    reason, pr_ref, calls = _create_pr(tmp_path, setting)
    assert (reason, pr_ref) == ("", "gh:42")
    assert f"pr create --base {base}" in calls


def test_manual_run_stops_when_the_config_is_invalid(tmp_path: Path) -> None:
    """``main`` に切り替えず、PR を作る前に止まる。"""
    reason, pr_ref, calls = _create_pr(tmp_path, "default_branch = 1\n")
    assert "kaji config default-branch exited with rc=2" in reason
    assert "No PR was created" in reason
    assert (pr_ref, calls) == ("", "")

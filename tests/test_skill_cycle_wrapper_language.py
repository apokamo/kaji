"""手動起動の 2 ラッパー（``kaji-review-cycle`` / ``incident-cycle``）の verdict と出力言語（Issue #582）。

SKILL.md の bash ブロックを抽出し、``kaji`` を stub に差し替えて実 ``bash`` で実行する（subprocess のため
large_local）。確かめること:

- 出力言語 ``en``（未設定・取得失敗を含む）では最終の ``---VERDICT---`` ブロックを出す
- それ以外の言語では ``---VERDICT---`` を出さず、言語と英語の下書き ``---VERDICT_DRAFT---`` を出す
  （agent が人の読む 3 フィールドを出力言語で書き直す。skill の本文に日本語訳を置かないため）
- 終了コード → status の対応（0 → PASS、それ以外 → ABORT）と、引数なしの ABORT は言語に関係なく同じ
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_WRAPPERS = ("kaji-review-cycle", "kaji-incident-cycle")

# stub の kaji: `config output-language` は STUB_LANG を返す（STUB_LANG_FAIL=1 なら失敗）。
# `run` は STUB_EXIT で終わり、STUB_ABORT_MARKER=1 なら stderr に harness の ABORT 行を出す。
_STUB = """#!/usr/bin/env bash
if [ "$1" = config ] && [ "$2" = output-language ]; then
    [ "${STUB_LANG_FAIL:-0}" = 1 ] && { echo "config error" >&2; exit 2; }
    printf '%s\\n' "$STUB_LANG"
    exit 0
fi
if [ "$1" = run ]; then
    [ "${STUB_ABORT_MARKER:-0}" = 1 ] && echo "Workflow aborted: stub" >&2
    exit "${STUB_EXIT:-0}"
fi
exit 99
"""


def _block(skill: str) -> str:
    text = (_SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
    blocks = [b for b in extract_shell_blocks(text) if "emit_verdict()" in b]
    assert len(blocks) == 1, (skill, len(blocks))
    return blocks[0]


def _run(
    skill: str,
    tmp_path: Path,
    *,
    arguments: str = "42",
    lang: str = "en",
    lang_fail: bool = False,
    exit_code: int = 0,
    abort_marker: bool = False,
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "kaji"
    stub.write_text(_STUB, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "ARGUMENTS": arguments,
        "STUB_LANG": lang,
        "STUB_LANG_FAIL": "1" if lang_fail else "0",
        "STUB_EXIT": str(exit_code),
        "STUB_ABORT_MARKER": "1" if abort_marker else "0",
    }
    return subprocess.run(
        ["bash", "-c", _block(skill)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env=env,
        cwd=tmp_path,
    )


def _status(stdout: str, begin: str, end: str) -> str:
    match = re.search(
        rf"^{re.escape(begin)}\nstatus: (\S+)\n(.*?)^{re.escape(end)}$", stdout, re.S | re.M
    )
    assert match is not None, stdout
    for field in ("reason: |", "evidence: |", "suggestion: |"):
        assert field in match.group(2), (field, stdout)
    return match.group(1)


@pytest.mark.parametrize("skill", _WRAPPERS)
def test_skill_says_how_to_apply_output_language(skill: str) -> None:
    text = (_SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "_shared/output-language.md" in text
    assert "fixed strings written by the script" not in text
    assert "---VERDICT_DRAFT---" in text
    assert "kaji config output-language" in _block(skill)


@pytest.mark.parametrize("skill", _WRAPPERS)
@pytest.mark.parametrize(
    ("exit_code", "abort_marker", "expected"),
    [
        (0, False, "PASS"),
        (1, True, "ABORT"),
        (1, False, "ABORT"),
        (2, False, "ABORT"),
        (3, False, "ABORT"),
    ],
)
@pytest.mark.parametrize(
    ("lang", "lang_fail"),
    [("en", False), ("en-US", False), ("", False), ("ja", True)],
    ids=["en", "en-US", "empty", "config-failure"],
)
def test_english_prints_final_verdict(
    skill: str,
    exit_code: int,
    abort_marker: bool,
    expected: str,
    lang: str,
    lang_fail: bool,
    tmp_path: Path,
) -> None:
    proc = _run(
        skill,
        tmp_path,
        lang=lang,
        lang_fail=lang_fail,
        exit_code=exit_code,
        abort_marker=abort_marker,
    )
    assert proc.returncode == 0, proc.stderr
    assert _status(proc.stdout, "---VERDICT---", "---END_VERDICT---") == expected
    assert "---VERDICT_DRAFT---" not in proc.stdout
    assert "output_language:" not in proc.stdout
    assert f"exited with code {exit_code}." in proc.stdout


@pytest.mark.parametrize("skill", _WRAPPERS)
@pytest.mark.parametrize(
    ("exit_code", "abort_marker", "expected"),
    [(0, False, "PASS"), (1, True, "ABORT"), (2, False, "ABORT")],
)
@pytest.mark.parametrize("lang", ["ja", "pt-BR"])
def test_other_language_prints_draft_for_the_agent(
    skill: str, exit_code: int, abort_marker: bool, expected: str, lang: str, tmp_path: Path
) -> None:
    proc = _run(skill, tmp_path, lang=lang, exit_code=exit_code, abort_marker=abort_marker)
    assert proc.returncode == 0, proc.stderr
    assert "---VERDICT---" not in proc.stdout
    assert f"output_language: {lang}\n---VERDICT_DRAFT---\n" in proc.stdout
    assert _status(proc.stdout, "---VERDICT_DRAFT---", "---END_VERDICT_DRAFT---") == expected


@pytest.mark.parametrize("skill", _WRAPPERS)
@pytest.mark.parametrize(
    ("lang", "begin", "end"),
    [
        ("en", "---VERDICT---", "---END_VERDICT---"),
        ("ja", "---VERDICT_DRAFT---", "---END_VERDICT_DRAFT---"),
    ],
)
def test_missing_argument_aborts_without_running(
    skill: str, lang: str, begin: str, end: str, tmp_path: Path
) -> None:
    proc = _run(skill, tmp_path, arguments="", lang=lang, exit_code=0)
    assert proc.returncode == 2
    assert f"usage: /{skill} <" in proc.stderr
    assert _status(proc.stdout, begin, end) == "ABORT"
    assert "$ARGUMENTS was empty" in proc.stdout

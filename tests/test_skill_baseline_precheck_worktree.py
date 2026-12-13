"""Skill / docs の baseline_precheck 実行例の静的検証。

agent step には ``KAJI_WORKTREE_DIR`` が注入されないため、``--compare`` /
``--evaluate`` を ``--worktree`` なしで実行すると ``ValueError`` になる（#430）。
また、kaji を隔離環境（``uv tool install`` など）に入れた場合、shell の ``python`` は
``kaji_harness`` を import できないため、実行例はインストール済み ``kaji`` の interpreter
（``"$KAJI_PY"``）を使う（#669 PR review）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / ".claude" / "skills"
BASELINE_DOC = REPO_ROOT / "docs" / "dev" / "baseline-check.md"
BASELINE_DOC_JA = REPO_ROOT / "docs" / "dev" / "baseline-check.ja.md"

COMMAND_PATTERN = re.compile(r"-m kaji_harness\.scripts\.baseline_precheck[^`\n]*")
MODE_PATTERN = re.compile(r"--(compare|evaluate)\b")
#: shell の ``python`` / ``python3`` で直接起動する形（パス付きの interpreter や ``"$KAJI_PY"`` は除く）。
BARE_PYTHON_PATTERN = re.compile(
    r"(?<![\w$\"/.-])python3? -m kaji_harness\.scripts\.baseline_precheck\b"
)


def _join_continuations(text: str) -> list[str]:
    """行継続（末尾 ``\\``）で分かれた行を 1 行に結合する。"""
    return re.sub(r"\\\n\s*", " ", text).splitlines()


def _commands_missing_worktree(text: str) -> list[str]:
    """``--compare`` / ``--evaluate`` を使い ``--worktree`` を含まないコマンドを返す。"""
    missing: list[str] = []
    for line in _join_continuations(text):
        for match in COMMAND_PATTERN.finditer(line):
            command = match.group(0)
            if MODE_PATTERN.search(command) and "--worktree" not in command:
                missing.append(command.strip())
    return missing


def _bare_python_commands(text: str) -> list[str]:
    """shell の ``python`` で baseline_precheck を起動する行を返す。"""
    return [line.strip() for line in text.splitlines() if BARE_PYTHON_PATTERN.search(line)]


def _target_files() -> list[Path]:
    return [*sorted(SKILL_DIR.rglob("*.md")), BASELINE_DOC, BASELINE_DOC_JA]


@pytest.mark.small
@pytest.mark.parametrize(
    ("text", "expected_missing"),
    [
        ("python -m kaji_harness.scripts.baseline_precheck --compare\n", 1),
        ("`python -m kaji_harness.scripts.baseline_precheck --compare` を使う\n", 1),
        ("python -m kaji_harness.scripts.baseline_precheck \\\n  --evaluate --scope a\n", 1),
        (
            "python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare\n",
            0,
        ),
        (
            "python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \\\n"
            "  --evaluate --scope a --scope b\n",
            0,
        ),
        ("exec_script: kaji_harness.scripts.baseline_precheck\n", 0),
        ("python -m kaji_harness.scripts.baseline_precheck\n", 0),
        ('"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --compare\n', 1),
        (
            '"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \\\n'
            "  --evaluate --scope a\n",
            0,
        ),
    ],
)
def test_commands_missing_worktree_detection(text: str, expected_missing: int) -> None:
    """検出ロジック: 行継続を結合し、比較・評価モードで --worktree 欠落のみを検出する。"""
    assert len(_commands_missing_worktree(text)) == expected_missing


@pytest.mark.medium
def test_baseline_precheck_commands_pass_worktree() -> None:
    """Skill / baseline-check.md の --compare / --evaluate 実行例がすべて --worktree を含む。"""
    assert BASELINE_DOC.is_file()
    violations: list[str] = []
    for path in _target_files():
        rel = path.relative_to(REPO_ROOT)
        for command in _commands_missing_worktree(path.read_text(encoding="utf-8")):
            violations.append(f"{rel}: {command}")
    assert not violations, "baseline_precheck commands without --worktree:\n  " + "\n  ".join(
        violations
    )


@pytest.mark.small
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("python -m kaji_harness.scripts.baseline_precheck --worktree w --compare\n", 1),
        ("  python3 -m kaji_harness.scripts.baseline_precheck --worktree w \\\n", 1),
        ("`python -m kaji_harness.scripts.baseline_precheck` を使う\n", 1),
        ('"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree w --compare\n', 0),
        ("/opt/kaji/bin/python -m kaji_harness.scripts.baseline_precheck --compare\n", 0),
        ("exec_script: kaji_harness.scripts.baseline_precheck\n", 0),
    ],
)
def test_bare_python_detection(text: str, expected: int) -> None:
    """検出ロジック: shell の python で直接起動する形だけを検出する。"""
    assert len(_bare_python_commands(text)) == expected


@pytest.mark.medium
def test_baseline_precheck_commands_use_kaji_interpreter() -> None:
    """Skill / baseline-check の実行例は shell の python ではなく kaji の interpreter を使う。"""
    violations: list[str] = []
    for path in _target_files():
        rel = path.relative_to(REPO_ROOT)
        for command in _bare_python_commands(path.read_text(encoding="utf-8")):
            violations.append(f"{rel}: {command}")
    assert not violations, (
        "baseline_precheck commands run with the shell python:\n  " + "\n  ".join(violations)
    )

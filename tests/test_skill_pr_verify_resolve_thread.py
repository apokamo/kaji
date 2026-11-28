"""pr-verify SKILL.md のレビュースレッド解決手順を検証する（Issue #528 / #589）。

- medium: 集約は agent が SKILL.md に従って行う手順であり kaji のコードではないため、手順の欠落を
  キー文字列の存在確認で検出する（文面の言い回しに過度に依存しない）
- large (large_local): Step 3.5 の resolve-thread ブロックを抽出し、``kaji`` スタブを置いた実 ``bash``
  （通常 / ``-e``）で実行して、CLI の起動回数・出力行・一時ファイルの後始末を検証する（Issue #589）
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks, find_cross_block_references

_SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "pr-verify" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return _SKILL.read_text(encoding="utf-8")


@pytest.mark.medium
def test_calls_resolve_thread_with_root_comment_id(text: str) -> None:
    assert "kaji pr resolve-thread [pr_id] --comment [root_comment_id]" in text


@pytest.mark.medium
def test_review_comments_fetch_includes_id_and_in_reply_to_id(text: str) -> None:
    fetch_lines = [ln for ln in text.splitlines() if "kaji pr review-comments [pr_id]" in ln]
    assert fetch_lines, "review-comments fetch command missing"
    assert any("id: .id" in ln and "in_reply_to_id: .in_reply_to_id" in ln for ln in fetch_lines)


@pytest.mark.medium
def test_has_thread_resolution_step(text: str) -> None:
    assert "### Step 3.5: 確認済みスレッドの解決" in text


@pytest.mark.medium
def test_thread_aggregation_rules(text: str) -> None:
    # 根コメント ID でスレッドごとにグループ化する
    assert "根コメント ID" in text
    assert "in_reply_to_id" in text
    # 1 件でも未解消・再反論・一部受け入れが残るスレッドは resolve しない
    for keyword in ("要再修正", "再反論", "一部受け入れ"):
        assert keyword in text
    assert "開いたまま" in text
    # 解決対象スレッドごとに 1 回だけ実行する
    assert "1 回だけ" in text


@pytest.mark.medium
def test_failure_does_not_change_verdict(text: str) -> None:
    assert "スレッド解決の成否は status に影響しない" in text


@pytest.mark.medium
def test_result_comment_has_thread_resolution_table(text: str) -> None:
    # Approve / Changes Requested の両テンプレートに表がある
    assert text.count("### レビュースレッドの解決") >= 2
    for result in ("resolved", "already_resolved", "失敗:", "未解決のまま:"):
        assert result in text


@pytest.mark.medium
def test_completion_report_lists_unresolved_threads(text: str) -> None:
    report = text.split("### Step 5: 完了報告", 1)[1].split("## Verdict 出力", 1)[0]
    assert "解決できなかったスレッド" in report


# ============================================================
# Issue #589: Step 3.5 のブロックが単体で resolve-thread を起動する
# ============================================================

_STEP_3_5 = "### Step 3.5: 確認済みスレッドの解決"
_RESOLVE_CALL = "kaji pr resolve-thread [pr_id] --comment [root_comment_id]"


def _step_3_5(text: str) -> str:
    begin = text.index(_STEP_3_5)
    return text[begin : text.index("### Step 4:", begin)]


def _resolve_thread_blocks(markdown: str) -> list[str]:
    return [block for block in extract_shell_blocks(markdown) if _RESOLVE_CALL in block]


def _resolve_thread_block() -> str:
    blocks = _resolve_thread_blocks(_step_3_5(_SKILL.read_text(encoding="utf-8")))
    assert len(blocks) == 1, blocks
    return blocks[0]


@pytest.mark.medium
def test_resolve_thread_block_does_not_reference_err_file_across_blocks(text: str) -> None:
    """``err_file`` を参照するブロックは、同じブロック（= 同じシェル）で代入している。"""
    assert len(_resolve_thread_blocks(_step_3_5(text))) == 1
    assert find_cross_block_references(extract_shell_blocks(text), "err_file") == []


@pytest.mark.medium
def test_resolve_thread_block_creates_err_file_under_skill_tmp_dir() -> None:
    block = _resolve_thread_block()
    assert re.search(r'^err_file=\$\(mktemp "\[skill_tmp_dir\]/', block, re.MULTILINE), block
    # CLI 呼び出しを if の条件に置き、errexit 下でも報告と後始末に到達させる
    assert re.search(
        r"^if out=\$\(kaji pr resolve-thread \[pr_id\] --comment \[root_comment_id\] "
        r'2>"\$err_file"\); then$',
        block,
        re.MULTILINE,
    ), block
    assert re.search(r"^\s*rc=\$\?$", block, re.MULTILINE), block
    assert 'rm -f "$err_file"' in block


@pytest.mark.medium
def test_step_3_5_resolves_skill_tmp_dir_before_running(text: str) -> None:
    step = _step_3_5(text)
    assert "skill-tmp-resolve.md" in step
    # 解決できなければ resolve-thread を実行せず失敗として転記する
    assert "一時ディレクトリを解決できない" in step


# `kaji` スタブ: 呼び出しごとに引数を 1 行で追記し、KAJI_STUB_MODE に応じて応答する
_KAJI_STUB = """\
#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$KAJI_STUB_CALLS"
case $KAJI_STUB_MODE in
  resolved) printf '{"result":"resolved"}\\n' ;;
  already_resolved) printf '{"result":"already_resolved"}\\n' ;;
  fail2) printf 'error: comment not in PR threads\\ndetail line two\\n' >&2; exit 2 ;;
  fail3) printf 'error: permission denied\\ndetail line two\\n' >&2; exit 3 ;;
esac
"""


@dataclass(frozen=True)
class _BlockRun:
    returncode: int
    stdout: str
    calls: list[str]


def _run_resolve_block(
    tmp_path: Path, *, mode: str, shell_flags: list[str], skill_tmp_dir: Path
) -> _BlockRun:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "kaji"
    stub.write_text(_KAJI_STUB, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    calls_file = tmp_path / "calls.txt"

    script = (
        _resolve_thread_block()
        .replace("[pr_id]", "123")
        .replace("[root_comment_id]", "456")
        .replace("[skill_tmp_dir]", str(skill_tmp_dir))
    )
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
    env["KAJI_STUB_MODE"] = mode
    env["KAJI_STUB_CALLS"] = str(calls_file)
    # 修正前ブロックは呼び出し元の環境の err_file に依存していた。未設定で実行する
    env.pop("err_file", None)
    completed = subprocess.run(
        ["bash", *shell_flags, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=30,
        check=False,
    )
    calls = calls_file.read_text(encoding="utf-8").splitlines() if calls_file.exists() else []
    return _BlockRun(completed.returncode, completed.stdout, calls)


_SHELLS = [pytest.param([], id="bash"), pytest.param(["-e"], id="bash-e")]


@pytest.fixture()
def skill_tmp_dir(tmp_path: Path) -> Path:
    path = tmp_path / "skill tmp"
    path.mkdir()
    return path


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("shell_flags", _SHELLS)
@pytest.mark.parametrize("result", ["resolved", "already_resolved"])
def test_resolve_block_runs_cli_and_reports_success(
    tmp_path: Path, skill_tmp_dir: Path, shell_flags: list[str], result: str
) -> None:
    run = _run_resolve_block(
        tmp_path, mode=result, shell_flags=shell_flags, skill_tmp_dir=skill_tmp_dir
    )

    assert run.returncode == 0
    assert run.calls == ["pr resolve-thread 123 --comment 456"]
    assert run.stdout.splitlines() == [f"456: {result} (rc=0)"]
    assert list(skill_tmp_dir.iterdir()) == []


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("shell_flags", _SHELLS)
@pytest.mark.parametrize(("mode", "exit_code"), [("fail2", 2), ("fail3", 3)])
def test_resolve_block_reports_cli_exit_code_on_failure(
    tmp_path: Path, skill_tmp_dir: Path, shell_flags: list[str], mode: str, exit_code: int
) -> None:
    run = _run_resolve_block(
        tmp_path, mode=mode, shell_flags=shell_flags, skill_tmp_dir=skill_tmp_dir
    )

    assert run.returncode == 0
    assert run.calls == ["pr resolve-thread 123 --comment 456"]
    lines = run.stdout.splitlines()
    assert len(lines) == 1, run.stdout
    assert lines[0].startswith(f"456: 失敗 (rc={exit_code}): "), lines[0]
    assert "error: " in lines[0]
    assert "detail line two" in lines[0]
    assert list(skill_tmp_dir.iterdir()) == []


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("shell_flags", _SHELLS)
def test_resolve_block_does_not_run_cli_without_stderr_file(
    tmp_path: Path, shell_flags: list[str]
) -> None:
    run = _run_resolve_block(
        tmp_path,
        mode="resolved",
        shell_flags=shell_flags,
        skill_tmp_dir=tmp_path / "missing dir",
    )

    assert run.returncode != 0
    assert run.calls == []
    assert run.stdout.splitlines() == ["456: 失敗 (stderr の保存先を作成できない)"]

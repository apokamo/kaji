"""pr-verify SKILL.md のレビュースレッド解決手順を検証する（Issue #528 / #589）。

- medium: 集約は agent が SKILL.md に従って行う手順であり kaji のコードではないため、手順の欠落を
  キー文字列の存在確認で検出する（文面の言い回しに過度に依存しない）
- large (large_local): Step 3.5 の resolve-thread ブロックを抽出し、``kaji`` スタブを置いた実 ``bash``
  （通常 / ``-e``）で実行して、CLI の起動回数・出力行・一時ファイルの後始末を検証する（Issue #589）
- large (large_local): 手動起動（``KAJI_TMP_DIR`` / ``default_branch`` 未注入）で既定ブランチが ``trunk`` の
  repo でも、``kaji config default-branch`` → 共通 resolver → resolve-thread ブロックが通ることを検証する
"""

from __future__ import annotations

import os
import re
import shlex
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

import kaji_harness
from tests.test_issue_close_reviewed_sha import extract_shell_blocks, find_cross_block_references

_SKILL = (
    Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-pr-verify" / "SKILL.md"
)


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
    assert "### Step 3.5: Resolve confirmed threads" in text


# スレッド集約の規則（結果区分の語）は tests/test_skill_rebuttal.py::
# test_pr_verify_thread_aggregation_uses_result_words が Step 3.5 の節の中で検査する（Issue #591）。


@pytest.mark.medium
def test_failure_does_not_change_verdict(text: str) -> None:
    assert "Whether threads were resolved does not affect the status" in text


@pytest.mark.medium
def test_result_comment_has_thread_resolution_table(text: str) -> None:
    # Approve / Changes Requested の両テンプレートに表がある
    assert text.count("### Resolving review threads") >= 2
    for result in ("resolved", "already_resolved", "Failed:", "Left unresolved:"):
        assert result in text


@pytest.mark.medium
def test_completion_report_lists_unresolved_threads(text: str) -> None:
    report = text.split("### Step 5: Completion report", 1)[1].split("## Verdict output", 1)[0]
    assert "Threads that could not be resolved" in report


# ============================================================
# Issue #589: Step 3.5 のブロックが単体で resolve-thread を起動する
# ============================================================

_STEP_3_5 = "### Step 3.5: Resolve confirmed threads"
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
    assert "could not resolve the temporary directory" in step


_DEFAULT_BRANCH_CMD = "cd [worktree_dir] && kaji config default-branch"


@pytest.mark.medium
def test_step_3_5_resolves_default_branch_when_not_injected(text: str) -> None:
    """手動起動では ``[default_branch]`` が注入されないため、provider 設定から取得する。"""
    step = _step_3_5(text)
    assert any(block.strip() == _DEFAULT_BRANCH_CMD for block in extract_shell_blocks(step)), step
    # 取得手順は resolver の参照より後、resolve-thread ブロックより前にある
    assert step.index("skill-tmp-resolve.md") < step.index(_DEFAULT_BRANCH_CMD)
    assert step.index(_DEFAULT_BRANCH_CMD) < step.index(_RESOLVE_CALL)
    # 取得に失敗したら resolve-thread を実行しない（一時ディレクトリの解決失敗と同じ扱い）
    after = step.split(_DEFAULT_BRANCH_CMD, 1)[1].split(_RESOLVE_CALL, 1)[0]
    assert "exits non-zero" in after
    assert "could not resolve the temporary directory" in after
    # 入力表にも手動起動時の取得元を書く
    row = next(ln for ln in text.splitlines() if ln.startswith("| `default_branch` |"))
    assert "kaji config default-branch" in row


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
    assert lines[0].startswith(f"456: failed (rc={exit_code}): "), lines[0]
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
    assert run.stdout.splitlines() == ["456: failed (could not create the stderr location)"]


# ============================================================
# Issue #589 review: 手動起動で既定ブランチが main 以外の repo
# ============================================================

_TMP_RESOLVE_DOC = _SKILL.parent.parent / "_shared" / "skill-tmp-resolve.md"
_TMP_RESOLVE_RE = re.compile(r"```(?:bash|sh)\n(# kaji-skill-tmp-resolve\n.*?)\n```", re.DOTALL)
_TRUNK_CONFIG = (
    '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
    "[execution]\ndefault_timeout = 1800\n\n"
    '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/name"\n'
    'default_branch = "trunk"\n'
)


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("KAJI_TMP_DIR", None)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "kaji-test"
        env[f"GIT_{role}_EMAIL"] = "kaji-test@example.com"
    return env


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env=_git_env(), capture_output=True, check=True)


@dataclass(frozen=True)
class _TrunkRepo:
    trunk: Path
    feat: Path


@pytest.fixture()
def trunk_repo(outside_project_tmp_path: Path) -> _TrunkRepo:
    """既定ブランチ ``trunk`` の checkout と feature worktree。config は ``default_branch = "trunk"``。"""
    trunk = outside_project_tmp_path / "trunk checkout"
    trunk.mkdir()
    _git(trunk, "init", "-q", "-b", "trunk")
    (trunk / ".kaji").mkdir()
    (trunk / ".kaji" / "config.toml").write_text(_TRUNK_CONFIG, encoding="utf-8")
    _git(trunk, "add", ".kaji/config.toml")
    _git(trunk, "commit", "-q", "-m", "init")
    feat = outside_project_tmp_path / "feat"
    _git(trunk, "worktree", "add", "-q", "-b", "fix/589", str(feat))
    return _TrunkRepo(trunk=trunk, feat=feat)


def _manual_env() -> dict[str, str]:
    """手動起動の環境: ``KAJI_TMP_DIR`` 未設定。tmp repo から対象 checkout の kaji_harness を import させる。"""
    env = _git_env()
    env["PYTHONPATH"] = str(Path(kaji_harness.__file__).resolve().parent.parent)
    return env


def _kaji_config_default_branch(cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "kaji_harness.cli_main", "config", "default-branch"],
        cwd=cwd,
        env=_manual_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _run_tmp_resolver(cwd: Path, *, default_branch: str) -> subprocess.CompletedProcess[str]:
    blocks = _TMP_RESOLVE_RE.findall(_TMP_RESOLVE_DOC.read_text(encoding="utf-8"))
    assert len(blocks) == 1, blocks
    # [default_branch] は here-document の値の行に実値をそのまま置く（Issue #602 の置換規則）
    script = (
        blocks[0]
        .replace("'[issue_id]'", shlex.quote("589"))
        .replace("[default_branch]", default_branch)
    )
    return subprocess.run(
        ["sh", "-c", script],
        cwd=cwd,
        env=_manual_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("assumed", ["[default_branch]", "main"])
def test_resolver_fails_without_configured_default_branch(
    trunk_repo: _TrunkRepo, assumed: str
) -> None:
    """プレースホルダーのまま、または main を仮定すると trunk の checkout を特定できない（指摘の再現）。"""
    result = _run_tmp_resolver(trunk_repo.feat, default_branch=assumed)
    assert result.returncode == 1, result.stdout
    assert result.stdout == ""


@pytest.mark.large
@pytest.mark.large_local
def test_manual_path_resolves_trunk_and_runs_resolve_thread(
    trunk_repo: _TrunkRepo, tmp_path: Path
) -> None:
    branch = _kaji_config_default_branch(trunk_repo.feat)
    assert branch.returncode == 0, branch.stderr
    assert branch.stdout == "trunk\n"

    resolved = _run_tmp_resolver(trunk_repo.feat, default_branch=branch.stdout.strip())
    assert resolved.returncode == 0, resolved.stderr
    lines = resolved.stdout.splitlines()
    assert len(lines) == 1, resolved.stdout
    skill_tmp_dir = Path(lines[0])
    issue_dir = (trunk_repo.trunk / "tmp" / "kaji" / "589").resolve()
    assert skill_tmp_dir.parent == issue_dir
    assert skill_tmp_dir.name.startswith("manual-")

    run = _run_resolve_block(
        tmp_path, mode="resolved", shell_flags=["-e"], skill_tmp_dir=skill_tmp_dir
    )
    assert run.returncode == 0
    assert run.calls == ["pr resolve-thread 123 --comment 456"]
    assert run.stdout.splitlines() == ["456: resolved (rc=0)"]
    assert list(skill_tmp_dir.iterdir()) == []

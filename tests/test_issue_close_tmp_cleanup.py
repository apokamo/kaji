"""kaji-issue-close SKILL.md の Step 5.6（Issue の一時作業ディレクトリ削除）を検証する（Issue #509）。

- small: SKILL.md の静的構造（識別コメント付きブロック、Step 順序、Step 6 の報告行、BSD 互換）
- large (large_local): 抽出したブロックを実 ``bash`` で実行し、実 ``git`` で作った
  bare + linked worktree 構成の fixture に対する削除結果を検証する

fixture は ``outside_project_tmp_path`` に作る。workflow 内の ``tmp_path`` は kaji repo 内になり、
fixture 構築に失敗すると subprocess の ``git worktree list`` が実 repo を返しうるため。
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

_SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/kaji-issue-close/SKILL.md"
_BLOCK_RE = re.compile(r"```(?:bash|sh)\n(# kaji-issue-tmp-cleanup\n.*?)\n```", re.DOTALL)
_RESULT_PREFIX = "TMP_CLEANUP_RESULT="
_ISSUE = "509"
_REPORT_ROW = "| Temporary directory | [tmp_cleanup_result] |"


def _skill_text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _cleanup_block() -> str:
    blocks = _BLOCK_RE.findall(_skill_text())
    assert len(blocks) == 1, f"expected exactly one kaji-issue-tmp-cleanup block, got {len(blocks)}"
    return str(blocks[0])


def _between(text: str, start: str, end: str) -> str:
    """``start`` 見出しから ``end`` 見出しの直前までを返す（code block 内の見出しで切らない）。"""
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


# ============================================================
# Small: SKILL.md の静的構造
# ============================================================


@pytest.mark.small
def test_cleanup_block_is_extractable_once() -> None:
    block = _cleanup_block()
    for placeholder in ("[issue_id]", "[default_branch]", "[close_via_harness]"):
        assert block.count(placeholder) == 1, placeholder


@pytest.mark.small
def test_step_5_6_is_between_issue_close_and_report() -> None:
    text = _skill_text()
    step_5_5 = text.index("### Step 5.5: Close the Issue")
    step_5_6 = text.index("### Step 5.6: Delete the Issue's temporary work directory")
    step_6 = text.index("### Step 6: Completion report")
    assert step_5_5 < step_5_6 < step_6
    assert step_5_6 < text.index("# kaji-issue-tmp-cleanup") < step_6


@pytest.mark.small
@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("#### 6a. Post the Issue comment", "#### 6b. stdout report"),
        ("#### 6b. stdout report", "## Verdict output"),
    ],
)
def test_report_tables_include_tmp_cleanup_result(start: str, end: str) -> None:
    assert _REPORT_ROW in _between(_skill_text(), start, end)


@pytest.mark.small
def test_cleanup_block_avoids_non_bsd_commands() -> None:
    block = _cleanup_block()
    assert "realpath" not in block
    assert "readlink" not in block
    assert re.search(r"\bfind\b[^\n]*-delete", block) is None


_DEFAULT_BRANCH_RECEIVE = (
    "DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .\n"
    "[default_branch]\n"
    "KAJI:DEFAULT_BRANCH:EOF\n"
    ")\n"
)


@pytest.mark.small
def test_cleanup_block_receives_default_branch_via_heredoc() -> None:
    # Issue #602: '[default_branch]' の埋め込みは ' を含む有効な名前で構文エラーになる。
    # 受け取りは Step 2 と同じ字面にし、コマンド解決の失敗を || : で吸収する形に戻さない
    block = _cleanup_block()
    receive = block.split("sh -s <<")[0]
    assert block.count("[default_branch]") == 1
    assert block.count(_DEFAULT_BRANCH_RECEIVE) == 1
    assert "DEFAULT_BRANCH='" not in block
    assert "2>/dev/null || :" not in receive
    assert "|| :" not in receive
    assert "DEFAULT_BRANCH=$DEFAULT_BRANCH \\\n" in block


@pytest.mark.small
def test_cleanup_block_reads_worktree_list_nul_separated() -> None:
    block = _cleanup_block()
    assert "git worktree list --porcelain -z" in block
    assert re.search(r"git worktree list --porcelain(?! -z)", block) is None


@pytest.mark.small
def test_step_5_6_states_default_branch_substitution_rule() -> None:
    section = _between(_skill_text(), "### Step 5.6:", "# kaji-issue-tmp-cleanup")
    assert "do not escape" in section
    assert "`:`" in section
    assert "control character" in section
    assert "NUL" in section
    assert "bytes of the value before it enters the shell" in section
    assert "--porcelain -z" in section
    assert "Git 2.36" in section


@pytest.mark.small
def test_step_5_6_states_byte_level_judgement_pipeline() -> None:
    section = _between(_skill_text(), "### Step 5.6:", "# kaji-issue-tmp-cleanup")
    assert "LC_ALL=C tr -cd '\\000-\\011\\013-\\037\\177:' | wc -c" in section
    assert "kaji config default-branch | wc -l" in section


# ============================================================
# Large (large_local): 実 bash / git での削除挙動
# ============================================================


@dataclass(frozen=True)
class _Repo:
    """bare repo（``.bare``）+ main / feature の linked worktree からなる fixture。"""

    root: Path
    bare: Path
    main: Path
    feat: Path

    @property
    def kaji_tmp(self) -> Path:
        return self.main / "tmp" / "kaji"

    @property
    def target(self) -> Path:
        return self.kaji_tmp / _ISSUE


_TERMINATOR = "KAJI:DEFAULT_BRANCH:EOF"


@dataclass(frozen=True)
class _TerminatorTrap:
    """PATH の先頭に置く、here-document の終端と同名の実行ファイル（Issue #602）。"""

    bin_dir: Path
    marker: Path


@pytest.fixture()
def terminator_trap(tmp_path: Path) -> _TerminatorTrap:
    """呼ばれたら印のファイルを作り、有効なブランチ名 ``main`` を出力するコマンドを用意する。

    外側シェルで終端行がコマンドとして解決されると、印が残り、出力がブランチ名として使われうる。
    """
    bin_dir = tmp_path / "trap-bin"
    bin_dir.mkdir()
    assert os.pathsep not in str(bin_dir)
    marker = tmp_path / "terminator-called"
    command = bin_dir / _TERMINATOR
    command.write_text(f"#!/bin/sh\n: > {shlex.quote(str(marker))}\necho main\n", encoding="utf-8")
    command.chmod(0o755)
    return _TerminatorTrap(bin_dir=bin_dir, marker=marker)


_REPO_ROOT = Path(__file__).resolve().parent.parent
_KAJI_CLI = "import sys; from kaji_harness.cli_main import main; sys.exit(main())"
_KAJI_CONFIG = (
    '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
    '[execution]\ndefault_timeout = 1800\n\n[provider]\ntype = "github"\n\n'
    '[provider.github]\nrepo = "owner/name"\n'
)


def _cli_default_branch(workdir: Path, toml_value: str) -> bytes:
    """隔離した ``.kaji/config.toml`` から ``kaji config default-branch`` で値を bytes のまま取得する。

    CLI は値の後に LF を 1 つ付けて出力するため、末尾が LF であることを確かめてから
    ちょうど 1 バイトだけ除く（``rstrip`` で値自体の末尾 LF まで除かない）。

    Args:
        workdir: 設定を置く dir（存在しなくてよい）。
        toml_value: TOML の基本文字列としての値（``ma\\u0000in`` のようなエスケープを含めてよい）。

    Returns:
        CLI の stdout から、CLI が付けた末尾 LF 1 バイトだけを除いた bytes。
    """
    (workdir / ".kaji").mkdir(parents=True)
    (workdir / ".kaji" / "config.toml").write_text(
        f'{_KAJI_CONFIG}default_branch = "{toml_value}"\n', encoding="utf-8"
    )
    proc = subprocess.run(
        [sys.executable, "-c", _KAJI_CLI, "config", "default-branch", "--workdir", str(workdir)],
        cwd=workdir,
        env={**os.environ, "PYTHONPATH": str(_REPO_ROOT)},
        capture_output=True,
        check=True,
    )
    assert proc.stdout.endswith(b"\n"), proc.stdout
    return proc.stdout[:-1]


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("KAJI_TMP_DIR", None)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "kaji-test"
        env[f"GIT_{role}_EMAIL"] = "kaji-test@example.com"
    return env


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=cwd, env=_git_env(), capture_output=True, text=True, check=True
    )
    return proc.stdout


@pytest.fixture()
def repo(outside_project_tmp_path: Path) -> _Repo:
    root = outside_project_tmp_path
    seed = root / "seed"
    seed.mkdir()
    _git(seed, "init", "-q", "-b", "main")
    (seed / "README.md").write_text("seed\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-q", "-m", "init")
    bare = root / ".bare"
    _git(root, "clone", "-q", "--bare", str(seed), str(bare))
    main = root / "main"
    feat = root / "feat"
    _git(bare, "worktree", "add", "-q", str(main), "main")
    _git(bare, "worktree", "add", "-q", "-b", "feat/1", str(feat))
    return _Repo(root=root, bare=bare, main=main, feat=feat)


def _write(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _tree(path: Path) -> dict[str, str]:
    """``path`` 配下を symlink を辿らずに列挙し、相対パス → 種別/内容 の dict にする。"""
    entries: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in [*dirnames, *filenames]:
            child = Path(dirpath) / name
            rel = str(child.relative_to(path))
            if child.is_symlink():
                entries[rel] = f"-> {os.readlink(child)}"
            elif child.is_dir():
                entries[rel] = "<dir>"
            else:
                entries[rel] = child.read_text(encoding="utf-8", errors="surrogateescape")
    return entries


def _assert_fixture_resolves_main(repo: _Repo, cwd: Path) -> None:
    """subprocess の cwd から見た default branch checkout が fixture の main であることを確認する。"""
    porcelain = _git(cwd, "worktree", "list", "--porcelain")
    mains = [
        block.splitlines()[0].removeprefix("worktree ")
        for block in porcelain.strip().split("\n\n")
        if "branch refs/heads/main" in block.splitlines()
    ]
    assert mains == [str(repo.main)], porcelain


# 置換規則で値全体を ":" に写すバイト: ASCII 制御文字（0x00–0x1F・0x7F。NUL・LF・CR を含む）と ":"
_REPLACED_BYTES = frozenset([*range(0x00, 0x20), 0x7F, ord(":")])


def _substitute_default_branch(block: str, value: str | bytes) -> str:
    """SKILL の置換規則どおりに ``[default_branch]`` を置く（Issue #602）。

    判定は値がシェルに入る前のバイト列で行う。値はエスケープせずそのまま 1 行として置き、
    制御文字または ``:`` を 1 つでも含む値は値全体の代わりに ``:`` を置く。
    """
    raw = value.encode("utf-8") if isinstance(value, str) else value
    line = ":" if any(byte in _REPLACED_BYTES for byte in raw) else raw.decode("utf-8")
    return block.replace("[default_branch]", line)


def _render(
    *,
    main_repo: Path,
    issue_id: str = _ISSUE,
    default_branch: str | bytes = "main",
    close_via_harness: str = "0",
) -> str:
    script = (
        _cleanup_block()
        .replace("'[main_repo]'", shlex.quote(str(main_repo)))
        .replace("'[issue_id]'", shlex.quote(issue_id))
        .replace("'[close_via_harness]'", shlex.quote(close_via_harness))
    )
    return _substitute_default_branch(script, default_branch)


def _run(
    repo: _Repo,
    *,
    issue_id: str = _ISSUE,
    default_branch: str | bytes = "main",
    close_via_harness: str = "0",
    kaji_tmp_dir: str | Path | None = None,
    cwd: Path | None = None,
    main_repo: Path | None = None,
    check_fixture: bool = True,
    errexit: bool = False,
    trap: _TerminatorTrap | None = None,
) -> str:
    run_cwd = repo.feat if cwd is None else cwd
    if check_fixture:
        _assert_fixture_resolves_main(repo, run_cwd)
    script = _render(
        main_repo=repo.main if main_repo is None else main_repo,
        issue_id=issue_id,
        default_branch=default_branch,
        close_via_harness=close_via_harness,
    )
    if errexit:
        # 外側シェルで errexit が有効でも、default branch 名の受け取りで止まらないことを確かめる
        script = "set -e\n" + script
    env = _git_env()
    if kaji_tmp_dir is not None:
        env["KAJI_TMP_DIR"] = str(kaji_tmp_dir)
    if trap is not None:
        env["PATH"] = f"{trap.bin_dir}{os.pathsep}{env['PATH']}"
    # スクリプトはファイルに書いて渡す（エージェントが書き込んで実行する経路と同じ）。argv は NUL を
    # 渡せず、置換規則が NUL を見落とした場合にシェルが NUL を落とす挙動を観測できないため
    with tempfile.TemporaryDirectory() as script_dir:
        script_path = Path(script_dir) / "block.sh"
        script_path.write_bytes(script.encode("utf-8"))
        proc = subprocess.run(
            ["bash", str(script_path)],
            cwd=run_cwd,
            env=env,
            capture_output=True,
            text=True,
        )
    if trap is not None:
        assert not trap.marker.exists(), (
            "外側シェルで here-document の終端行がコマンドとして実行された"
        )
    assert proc.returncode == 0, proc.stderr
    results = [line for line in proc.stdout.splitlines() if line.startswith(_RESULT_PREFIX)]
    assert len(results) == 1, proc.stdout
    return results[0].removeprefix(_RESULT_PREFIX)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("cwd_name", ["feat", "main"])
def test_deletes_only_issue_dir_of_default_branch_checkout(repo: _Repo, cwd_name: str) -> None:
    _write(repo.target / "0001" / "a.txt")
    _write(repo.kaji_tmp / ".gitignore", "*\n")
    _write(repo.kaji_tmp / "510" / "0001" / "keep.txt", "other issue")
    _write(repo.bare / "tmp" / "kaji" / _ISSUE / "bare.txt", "bare")
    _write(repo.feat / "tmp" / "kaji" / _ISSUE / "feat.txt", "feat")

    result = _run(repo, cwd=getattr(repo, cwd_name))

    assert result == "deleted"
    assert not repo.target.exists()
    assert (repo.kaji_tmp / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert (repo.kaji_tmp / "510" / "0001" / "keep.txt").read_text(encoding="utf-8") == (
        "other issue"
    )
    assert (repo.bare / "tmp" / "kaji" / _ISSUE / "bare.txt").exists()
    assert (repo.feat / "tmp" / "kaji" / _ISSUE / "feat.txt").exists()


@pytest.mark.large
@pytest.mark.large_local
def test_skips_when_default_branch_checkout_is_missing(repo: _Repo) -> None:
    _write(repo.target / "0001" / "a.txt")
    before = _tree(repo.root)

    result = _run(repo, default_branch="no-such-branch")

    assert result.startswith("skipped (")
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("linked", ["tmp", "tmp/kaji"])
def test_skips_when_ancestor_is_symlink(repo: _Repo, linked: str) -> None:
    external = repo.root / "external" / Path(linked).name
    _write((external / "kaji" if linked == "tmp" else external) / _ISSUE / "f")
    link = repo.main / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(external, target_is_directory=True)
    assert (repo.target / "f").read_text(encoding="utf-8") == "x"  # symlink 経由で見える
    before = _tree(repo.root / "external")

    result = _run(repo)

    assert result.startswith("skipped (")
    assert _tree(repo.root / "external") == before
    assert (repo.target / "f").exists()


@pytest.mark.large
@pytest.mark.large_local
def test_protects_running_attempt_dir_in_numbered_layout(repo: _Repo) -> None:
    _write(repo.target / "0001" / "a.txt")
    _write(repo.target / "0002" / "pytest-of-u" / "b.txt")
    _write(repo.target / "0003" / "c.txt", "running")
    _write(repo.target / "0003" / "scratchpad" / "d.txt", "scratch")
    _write(repo.target / "top.txt")
    keep = repo.target / "0003"

    result = _run(repo, close_via_harness="1", kaji_tmp_dir=keep)

    assert result == f"deleted (kept the running attempt dir: {keep})"
    assert _tree(repo.target) == {
        "0003": "<dir>",
        "0003/c.txt": "running",
        "0003/scratchpad": "<dir>",
        "0003/scratchpad/d.txt": "scratch",
    }


@pytest.mark.large
@pytest.mark.large_local
def test_protects_running_attempt_dir_and_ancestors_in_run_id_layout(repo: _Repo) -> None:
    run = repo.target / "261018140038"
    _write(run / "design" / "attempt-001" / "x")
    _write(run / "close" / "attempt-002" / "y")
    _write(run / "close" / "attempt-001" / "z", "running")
    _write(run / "run.log")
    _write(repo.target / "261017000000" / "implement" / "attempt-001" / "w")
    keep = run / "close" / "attempt-001"

    result = _run(repo, close_via_harness="1", kaji_tmp_dir=keep)

    assert result == f"deleted (kept the running attempt dir: {keep})"
    assert _tree(repo.target) == {
        "261018140038": "<dir>",
        "261018140038/close": "<dir>",
        "261018140038/close/attempt-001": "<dir>",
        "261018140038/close/attempt-001/z": "running",
    }


@pytest.mark.large
@pytest.mark.large_local
def test_manual_close_deletes_whole_issue_dir(repo: _Repo) -> None:
    _write(repo.target / "0001" / "a.txt")
    _write(repo.target / "0002" / "b.txt")

    result = _run(repo)

    assert result == "deleted"
    assert not repo.target.exists()
    assert repo.kaji_tmp.is_dir()


@pytest.mark.large
@pytest.mark.large_local
def test_reports_absent_issue_dir(repo: _Repo) -> None:
    _write(repo.kaji_tmp / "510" / "a.txt")
    before = _tree(repo.root)

    result = _run(repo)

    assert result == "nothing to delete"
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("issue_id", ["", "../x", "12a", "[issue_id]"])
def test_skips_invalid_issue_id(repo: _Repo, issue_id: str) -> None:
    _write(repo.target / "a.txt")
    _write(repo.main / "tmp" / "x" / "outside.txt")
    _write(repo.kaji_tmp / "12" / "b.txt")
    before = _tree(repo.root)

    result = _run(repo, issue_id=issue_id)

    assert result.startswith("skipped (")
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_skips_when_issue_dir_is_symlink(repo: _Repo) -> None:
    linked = _write(repo.kaji_tmp / "510" / "keep.txt", "other issue").parent
    repo.target.symlink_to(linked, target_is_directory=True)
    before = _tree(repo.root)

    result = _run(repo)

    assert result.startswith("skipped (")
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    "kaji_tmp_dir_kind", ["missing", "empty", "issue_dir", "issue_dir_ancestor", "filesystem_root"]
)
def test_skips_when_kaji_tmp_dir_cannot_be_protected(repo: _Repo, kaji_tmp_dir_kind: str) -> None:
    _write(repo.target / "0001" / "a.txt")
    kaji_tmp_dir = {
        "missing": str(repo.target / "9999"),
        "empty": "",
        "issue_dir": str(repo.target),
        "issue_dir_ancestor": str(repo.kaji_tmp),
        "filesystem_root": "/",
    }[kaji_tmp_dir_kind]
    before = _tree(repo.root)

    result = _run(repo, close_via_harness="1", kaji_tmp_dir=kaji_tmp_dir)

    assert result.startswith("skipped (")
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("close_via_harness", ["1", "[close_via_harness]"])
def test_skips_without_kaji_tmp_dir_unless_manual(repo: _Repo, close_via_harness: str) -> None:
    _write(repo.target / "0001" / "a.txt")
    before = _tree(repo.root)

    result = _run(repo, close_via_harness=close_via_harness)

    assert result.startswith("skipped (")
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_deletes_whole_issue_dir_when_kaji_tmp_dir_is_outside(repo: _Repo) -> None:
    _write(repo.target / "0001" / "a.txt")
    elsewhere = _write(repo.root / "elsewhere" / "0001" / "running.txt", "running").parent

    result = _run(repo, close_via_harness="1", kaji_tmp_dir=elsewhere)

    assert result == "deleted"
    assert not repo.target.exists()
    assert (elsewhere / "running.txt").read_text(encoding="utf-8") == "running"


@pytest.mark.large
@pytest.mark.large_local
def test_does_not_follow_symlink_inside_issue_dir(repo: _Repo) -> None:
    other = _write(repo.kaji_tmp / "510" / "keep.txt", "other issue").parent
    repo.target.mkdir(parents=True)
    (repo.target / "link").symlink_to(other, target_is_directory=True)
    (repo.target / "file-link").symlink_to(other / "keep.txt")

    result = _run(repo)

    assert result == "deleted"
    assert not repo.target.exists()
    assert (other / "keep.txt").read_text(encoding="utf-8") == "other issue"


@pytest.mark.large
@pytest.mark.large_local
def test_deletes_dotfiles(repo: _Repo) -> None:
    _write(repo.target / ".hidden")
    _write(repo.target / ".hidden-dir" / "x")
    _write(repo.target / "..odd")
    _write(repo.target / "0002" / "keep.txt", "running")
    _write(repo.target / "0002" / ".scratch", "running-dot")
    keep = repo.target / "0002"

    result = _run(repo, close_via_harness="1", kaji_tmp_dir=keep)

    assert result == f"deleted (kept the running attempt dir: {keep})"
    assert _tree(repo.target) == {
        "0002": "<dir>",
        "0002/keep.txt": "running",
        "0002/.scratch": "running-dot",
    }


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory write permission")
def test_reports_partial_failure_and_exits_zero(repo: _Repo) -> None:
    locked = repo.target / "0001" / "locked"
    _write(locked / "a.txt")
    _write(repo.target / "0002" / "b.txt")
    locked.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        result = _run(repo)
    finally:
        locked.chmod(stat.S_IRWXU)

    assert result == f"partially failed (manual action needed: {repo.target / '0001'})"
    assert (locked / "a.txt").exists()
    assert not (repo.target / "0002").exists()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory read permission")
@pytest.mark.parametrize(
    ("files", "unreadable", "close_via_harness", "keep"),
    [
        (("0001/a.txt", "0002/b.txt"), "", "0", None),
        (("0001/a.txt", "0002/b.txt"), "", "1", "0002"),
        # 列挙不能 dir に到達するまで、保護対象の祖先の各段に兄弟がない（何も削除していない）
        (
            ("261018140038/close/attempt-002/old.txt", "261018140038/close/attempt-001/c.txt"),
            "261018140038/close",
            "1",
            "261018140038/close/attempt-001",
        ),
    ],
    ids=["manual-issue-dir", "numbered-issue-dir", "run-id-ancestor"],
)
def test_skips_when_directory_cannot_be_listed_before_deletion(
    repo: _Repo, files: tuple[str, ...], unreadable: str, close_via_harness: str, keep: str | None
) -> None:
    for rel in files:
        _write(repo.target / rel)
    before = _tree(repo.root)
    locked = repo.target / unreadable
    locked.chmod(stat.S_IWUSR | stat.S_IXUSR)
    try:
        result = _run(
            repo,
            close_via_harness=close_via_harness,
            kaji_tmp_dir=None if keep is None else repo.target / keep,
        )
    finally:
        locked.chmod(stat.S_IRWXU)

    assert result == f"skipped (cannot list: {locked})"
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory read permission")
def test_reports_partial_failure_when_ancestor_cannot_be_listed_after_deletion(
    repo: _Repo,
) -> None:
    run = repo.target / "261018140038"
    _write(repo.target / "0001" / "a.txt")
    old = _write(run / "close" / "attempt-002" / "old.txt")
    _write(run / "close" / "attempt-001" / "c.txt", "running")
    keep = run / "close" / "attempt-001"
    locked = run / "close"
    locked.chmod(stat.S_IWUSR | stat.S_IXUSR)
    try:
        result = _run(repo, close_via_harness="1", kaji_tmp_dir=keep)
    finally:
        locked.chmod(stat.S_IRWXU)

    assert result == f"partially failed (manual action needed: {locked})"
    assert not (repo.target / "0001").exists()
    assert old.exists()
    assert (keep / "c.txt").read_text(encoding="utf-8") == "running"


# ============================================================
# Large (large_local): main checkout の選択と default branch 名の受け取り（Issue #602）
# ============================================================

_RESOLVE_DOC = _SKILL.parent.parent / "_shared" / "skill-tmp-resolve.md"
_RESOLVE_BLOCK_RE = re.compile(r"```(?:bash|sh)\n(# kaji-skill-tmp-resolve\n.*?)\n```", re.DOTALL)
_STEP_2_BLOCK_RE = re.compile(r"```bash\n(# kaji-close-main-repo\n.*?)\n```", re.DOTALL)
_QUOTED_BRANCH = "release'o"
# 検証を通らない default branch 名。改行を含む値は置換規則で ":" になる
_INVALID_BRANCHES = [
    "bad..name",
    "[default_branch]",
    "KAJI:DEFAULT_BRANCH:EOF",
    "main\n",
    "KAJI:DEFAULT_BRANCH:EOF\necho (",
    "ma\nin",
    "feat:x",
    "ma\rin",
]
# 設定（TOML の基本文字列）に書く NUL 含有値。NUL を除くと有効な ``main`` になる（Issue #602）
_CLI_NUL_BRANCHES = ["ma\\u0000in", "main\\u0000"]
_NUL_BRANCHES = ["ma\x00in", "main\x00"]
_SHELLS = [["sh"], ["bash"], ["bash", "--posix"]]


def _make_plain_repo(root: Path, main_name: str) -> _Repo:
    """非 bare の main checkout（名前は ``main_name``）+ feature worktree の fixture。"""
    main = root / main_name
    _git(root, "init", "-q", "-b", "main", str(main))
    _git(main, "commit", "-q", "--allow-empty", "-m", "init")
    feat = root / "feat"
    _git(main, "worktree", "add", "-q", "-b", "fix/602", str(feat))
    return _Repo(root=root, bare=main / ".git", main=main, feat=feat)


def _run_unsafe(repo: _Repo) -> str:
    """main checkout を選べない fixture で、Step 2 が記録しうる feature worktree を起点に実行する。"""
    return _run(repo, main_repo=repo.feat, check_fixture=False)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", [_QUOTED_BRANCH, *_INVALID_BRANCHES, *_NUL_BRANCHES])
@pytest.mark.parametrize("shell", _SHELLS, ids=" ".join)
def test_cleanup_block_parses_with_any_default_branch(branch: str, shell: list[str]) -> None:
    script = _render(main_repo=Path("/nonexistent/main"), default_branch=branch)

    syntax = subprocess.run([*shell, "-n", "-c", script], capture_output=True, text=True)

    assert syntax.returncode == 0, syntax.stderr


@pytest.mark.large
@pytest.mark.large_local
def test_does_not_delete_sibling_of_main_checkout_path_with_newline(
    outside_project_tmp_path: Path,
) -> None:
    # 再現手順 A: 行単位の読み取りでは "main<改行>checkout" が兄弟 dir "main" に切り詰められる
    repo = _make_plain_repo(outside_project_tmp_path, "main\ncheckout")
    keep = outside_project_tmp_path / "main" / "tmp" / "kaji" / _ISSUE / "keep-me"
    keep.mkdir(parents=True)
    before = _tree(repo.root)

    result = _run_unsafe(repo)

    assert result.startswith("skipped ("), result
    assert "newline" in result
    assert keep.is_dir()
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_manual_close_uses_checkout_of_quoted_default_branch(repo: _Repo) -> None:
    _git(repo.root, "check-ref-format", "--branch", _QUOTED_BRANCH)
    rel = repo.root / "rel"
    _git(repo.bare, "worktree", "add", "-q", "-b", _QUOTED_BRANCH, str(rel), "main")
    target = rel / "tmp" / "kaji" / _ISSUE
    _write(target / "0001" / "a.txt")
    _write(repo.target / "0001" / "b.txt")

    result = _run(
        repo, default_branch=_QUOTED_BRANCH, main_repo=rel, check_fixture=False, errexit=True
    )

    assert result == "deleted"
    assert not target.exists()
    assert (repo.target / "0001" / "b.txt").exists()


@pytest.mark.large
@pytest.mark.large_local
def test_harness_close_keeps_running_attempt_with_quoted_default_branch(repo: _Repo) -> None:
    rel = repo.root / "rel"
    _git(repo.bare, "worktree", "add", "-q", "-b", _QUOTED_BRANCH, str(rel), "main")
    target = rel / "tmp" / "kaji" / _ISSUE
    _write(target / "0001" / "a.txt")
    _write(target / "note.txt")
    _write(target / "0002" / "keep.txt", "running")
    keep = target / "0002"

    result = _run(
        repo,
        default_branch=_QUOTED_BRANCH,
        close_via_harness="1",
        kaji_tmp_dir=keep,
        main_repo=rel,
        check_fixture=False,
        errexit=True,
    )

    assert result == f"deleted (kept the running attempt dir: {keep.resolve()})"
    assert _tree(target) == {"0002": "<dir>", "0002/keep.txt": "running"}


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("close_via_harness", ["0", "1"])
@pytest.mark.parametrize("branch", _INVALID_BRANCHES)
def test_skips_on_invalid_default_branch(
    repo: _Repo, branch: str, close_via_harness: str, terminator_trap: _TerminatorTrap
) -> None:
    _write(repo.target / "0001" / "a.txt")
    _write(repo.target / "0002" / "keep.txt")
    before = _tree(repo.root)

    result = _run(
        repo,
        default_branch=branch,
        close_via_harness=close_via_harness,
        kaji_tmp_dir=repo.target / "0002" if close_via_harness == "1" else None,
        errexit=True,
        trap=terminator_trap,
    )

    assert result.startswith("skipped (invalid default branch name"), result
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("close_via_harness", ["0", "1"])
@pytest.mark.parametrize("toml_value", _CLI_NUL_BRANCHES)
def test_skips_on_nul_default_branch_from_config(
    repo: _Repo,
    toml_value: str,
    close_via_harness: str,
    tmp_path: Path,
    terminator_trap: _TerminatorTrap,
) -> None:
    # シェルは NUL を保持できず、NUL を落とした "main" は実在する checkout を選んでしまう
    branch = _cli_default_branch(tmp_path / "cli-config", toml_value)
    assert b"\x00" in branch
    assert branch.replace(b"\x00", b"") == b"main"
    _write(repo.target / "0001" / "a.txt")
    _write(repo.target / "0002" / "keep.txt")
    before = _tree(repo.root)

    result = _run(
        repo,
        default_branch=branch,
        close_via_harness=close_via_harness,
        kaji_tmp_dir=repo.target / "0002" if close_via_harness == "1" else None,
        errexit=True,
        trap=terminator_trap,
    )

    assert result.startswith("skipped (invalid default branch name"), result
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_all_blocks_select_main_checkout_path_with_control_byte(
    outside_project_tmp_path: Path,
) -> None:
    # Step 2 と同じく、改行と ' 以外のバイト（0x01 を含む）を含む checkout は選ぶ
    repo = _make_plain_repo(outside_project_tmp_path, "ma\x01in")
    main_real = os.path.realpath(repo.main)

    step_2 = subprocess.run(
        [
            "bash",
            "-c",
            _substitute_default_branch(_STEP_2_BLOCK_RE.findall(_skill_text())[0], "main"),
        ],
        cwd=repo.feat,
        env=_git_env(),
        capture_output=True,
        text=True,
    )
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    assert f"MAIN_REPO={main_real}" in step_2.stdout.splitlines()

    resolver_script = _substitute_default_branch(
        _RESOLVE_BLOCK_RE.findall(_RESOLVE_DOC.read_text(encoding="utf-8"))[0], "main"
    ).replace("'[issue_id]'", _ISSUE)
    resolver = subprocess.run(
        ["sh", "-c", resolver_script], cwd=repo.feat, env=_git_env(), capture_output=True, text=True
    )
    assert resolver.returncode == 0, resolver.stderr
    assert Path(resolver.stdout.strip()).parent == Path(main_real) / "tmp" / "kaji" / _ISSUE

    result = _run(repo, main_repo=repo.main, check_fixture=False)

    assert result == "deleted"
    assert not (repo.main / "tmp" / "kaji" / _ISSUE).exists()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    ("main_name", "reason"),
    [("m\x01a\nb\x02c", "newline"), ("ma'in", "contains '")],
    ids=["newline-with-control-bytes", "single-quote"],
)
def test_skips_unsafe_main_checkout_path(
    outside_project_tmp_path: Path, main_name: str, reason: str
) -> None:
    repo = _make_plain_repo(outside_project_tmp_path, main_name)
    _write(repo.main / "tmp" / "kaji" / _ISSUE / "a.txt")
    before = _tree(repo.root)

    result = _run_unsafe(repo)

    assert result.startswith("skipped ("), result
    assert reason in result
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_skips_prunable_main_checkout(repo: _Repo) -> None:
    shutil.rmtree(repo.main)
    assert "prunable" in _git(repo.bare, "worktree", "list", "--porcelain")
    _write(repo.feat / "tmp" / "kaji" / _ISSUE / "a.txt")
    before = _tree(repo.root)

    result = _run_unsafe(repo)

    assert result.startswith("skipped ("), result
    assert "prunable" in result
    assert _tree(repo.root) == before

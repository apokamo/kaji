"""kaji-issue-close SKILL.md の main checkout の求め方とブロックまたぎ参照を検証する（Issue #593）。

Bash tool は呼び出しのたびに新しいシェルを起動するため、Step 2 で代入した ``$MAIN_REPO`` は
別のブロックに届かない。また ``git worktree list | head -1`` は bare 構成では ``.bare`` を返す。
次を固定する。

- Step 2 は default branch を checkout した worktree（ちょうど 1 件）を求め、検証・記録・``cd`` を
  1 ブロックで行う。0 件・複数件・一覧取得の失敗・改行や ``'`` を含むパスでは ABORT する
- Step 4 は文脈変数 ``[main_repo]`` を埋め込み、削除直前に起動元と checkout を数え直してから
  ``git -C`` で削除する
- Step 4 より後のブロックは先頭で ``[main_repo]`` に ``cd`` する

- small: ``find_cross_block_references`` を ``MAIN_REPO`` に適用したときの判定
- medium: SKILL.md の静的構造
- large (large_local): 抽出したブロックを実 ``bash`` / 実 ``git`` で実行する。fixture は
  ``outside_project_tmp_path`` に作る（kaji repo 内では fixture 構築の失敗時に実 repo を拾いうるため）
"""

from __future__ import annotations

import os
import re
import shlex
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks, find_cross_block_references
from tests.test_issue_close_tmp_cleanup import _substitute_default_branch
from tests.test_skill_tmp_paths import _resolve_block

_SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/kaji-issue-close/SKILL.md"
# 言語指定のある bash / sh フェンスだけを対象にする（verdict 例・報告例の言語指定なしフェンスは実行しない）
_EXPLICIT_SHELL_BLOCK_RE = re.compile(
    r"^(?P<indent>[ \t]*)```(?:bash|sh)[ \t]*\n(?P<body>.*?)\n(?P=indent)```",
    re.DOTALL | re.MULTILINE,
)
_PREAMBLE_ASSIGN = "MAIN_REPO='[main_repo]'"
_PREAMBLE_CD = 'cd -- "$MAIN_REPO" || {'
# here-document の終端は Git の ref 名に使えない文字（``:``）を含み、有効なブランチ名と一致しない
_DEFAULT_BRANCH_TERMINATOR = "KAJI:DEFAULT_BRANCH:EOF"
# $(...) が値の末尾の改行まで落とさないよう、番兵 "." を付けて受け取り、番兵と here-document が
# 足した改行 1 つだけを外す（末尾に改行を持つ値は変換されずに check-ref-format で拒否される）
_DEFAULT_BRANCH_HEREDOC = (
    f"DEFAULT_BRANCH=$(cat <<'{_DEFAULT_BRANCH_TERMINATOR}' && printf .\n"
    f"[default_branch]\n{_DEFAULT_BRANCH_TERMINATOR}\n)\n"
    'DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}'
)
_HEREDOC_TERMINATOR_RE = re.compile(
    r"^DEFAULT_BRANCH=\$\(cat <<'(?P<word>[^'\n]+)' && printf \.$", re.MULTILINE
)
_ISSUE = "593"
_FEAT_NAME = f"kaji-fix-{_ISSUE}"


def _skill_text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _between(text: str, start: str, end: str) -> str:
    """``start`` 見出しから ``end`` 見出しの直前までを返す。"""
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


def _explicit_shell_blocks(markdown: str) -> list[str]:
    """言語指定のある bash / sh フェンスの本文を返す。

    ``extract_shell_blocks`` はファイル全体に掛けると言語指定なしの閉じフェンスを開きフェンスと
    取り違えるため、ファイル全体の走査には言語指定のある開きフェンスだけを起点にするこの関数を使う。

    Args:
        markdown: 検査対象の markdown 文字列。

    Returns:
        各コードブロックの本文（フェンス行を除く）。
    """
    return [m["body"] for m in _EXPLICIT_SHELL_BLOCK_RE.finditer(markdown)]


def _marked_block(marker: str) -> str:
    blocks = [b for b in _explicit_shell_blocks(_skill_text()) if b.startswith(f"{marker}\n")]
    assert len(blocks) == 1, f"expected exactly one {marker} block, got {len(blocks)}"
    return blocks[0]


def _step_2_block() -> str:
    return _marked_block("# kaji-close-main-repo")


def _step_2_1_block() -> str:
    return _marked_block("# kaji-close-start-dir")


def _step_4_block() -> str:
    section = _between(_skill_text(), "### Step 4:", "### Step 4.5")
    blocks = [b for b in extract_shell_blocks(section) if "worktree remove" in b]
    assert len(blocks) == 1, blocks
    return blocks[0]


def _step_5_block() -> str:
    section = _between(_skill_text(), "### Step 5:", "### Step 5.4")
    blocks = [b for b in extract_shell_blocks(section) if "git pull" in b]
    assert len(blocks) == 1, blocks
    return blocks[0]


# ============================================================
# Small: ブロックまたぎ検出の判定
# ============================================================

_BEFORE_FIX = """\
### Step 2

```bash
MAIN_REPO=$(git worktree list | head -1 | cut -d' ' -f1)
```

```bash
cd "$MAIN_REPO"
```

### Step 4

```bash
git worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```
"""

_AFTER_FIX = """\
### Step 2

```bash
MAIN_REPO=$(CDPATH= cd -P -- "${MAINS[0]}" && pwd -P)
echo "MAIN_REPO=$MAIN_REPO"
cd -- "$MAIN_REPO"
```

### Step 4

```bash
MAIN_REPO='[main_repo]'
git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```
"""


@pytest.mark.small
def test_cross_block_main_repo_detected_in_before_fix_form() -> None:
    assert find_cross_block_references(extract_shell_blocks(_BEFORE_FIX), "MAIN_REPO") == [1, 2]


@pytest.mark.small
def test_cross_block_main_repo_not_detected_in_after_fix_form() -> None:
    assert find_cross_block_references(extract_shell_blocks(_AFTER_FIX), "MAIN_REPO") == []


# ============================================================
# Medium: SKILL.md の静的構造
# ============================================================


@pytest.mark.medium
@pytest.mark.parametrize(
    ("start", "end"), [("### Step 2:", "### Step 2.5"), ("### Step 4:", "### Step 4.5")]
)
def test_step_blocks_do_not_reference_main_repo_across_blocks(start: str, end: str) -> None:
    blocks = extract_shell_blocks(_between(_skill_text(), start, end))
    assert any("MAIN_REPO" in block for block in blocks)
    assert find_cross_block_references(blocks, "MAIN_REPO") == []


@pytest.mark.medium
def test_skill_does_not_use_first_worktree_list_line() -> None:
    assert "git worktree list | head -1" not in _skill_text()


@pytest.mark.medium
def test_step_2_block_selects_default_branch_checkout_and_enters_it() -> None:
    block = _step_2_block()
    assert block.count("worktree list --porcelain -z") == 1
    assert "read -r -d ''" in block
    assert '"branch refs/heads/$DEFAULT_BRANCH"' in block
    assert _DEFAULT_BRANCH_HEREDOC in block
    assert "kaji-list-exit" in block
    assert "printf 'MAIN_REPO=%s\\n' \"$MAIN_REPO\"" in block
    assert 'echo "MAIN_REPO' not in block
    assert block.rstrip().endswith('cd -- "$MAIN_REPO"')
    assert "mapfile" not in block


@pytest.mark.medium
def test_step_4_block_rechecks_before_removing() -> None:
    block = _step_4_block()
    assert block.splitlines()[0] == _PREAMBLE_ASSIGN
    assert block.count("worktree list --porcelain -z") == 1
    assert "kaji-list-exit" in block
    start_dir = block.index("pwd -P")
    listing = block.index('git -C "$MAIN_REPO" worktree list --porcelain -z')
    remove = block.index(
        'git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"'
    )
    assert start_dir < listing < remove


@pytest.mark.medium
def test_step_4_block_embeds_default_branch_without_quoting() -> None:
    block = _step_4_block()
    assert _DEFAULT_BRANCH_HEREDOC in block
    assert "DEFAULT_BRANCH='" not in block
    assert 'git check-ref-format "refs/heads/$DEFAULT_BRANCH"' in block
    # 末尾の改行を落とさないよう、番兵付きで物理パスを得る
    assert "pwd -P && printf ." in block
    assert "prunable" in block
    assert "--git-common-dir" in block


@pytest.mark.medium
def test_step_2_and_step_4_state_abort_conditions() -> None:
    text = _skill_text()
    step_2 = _between(text, "### Step 2:", "### Step 2.1")
    assert "ABORT" in step_2
    assert "do not go on to Step 2.5 or later" in step_2
    assert "[main_repo]" in step_2
    step_4 = _between(text, "### Step 4:", "### Step 4.5")
    assert "without removing anything" in step_4
    assert "ABORT" in step_4
    assert "do not run the merge of Step 3 again" in step_4
    abort_rows = [
        line
        for line in _between(
            text, "### Status criteria", "The result of deleting the temporary directory"
        ).splitlines()
        if line.startswith("| ABORT |")
    ]
    assert len(abort_rows) == 1
    assert "failure to identify the main checkout" in abort_rows[0]


@pytest.mark.medium
def test_step_2_1_checks_start_dir_before_merge() -> None:
    section = _between(_skill_text(), "### Step 2.1:", "### Step 2.5")
    block = _step_2_1_block()
    assert block.splitlines()[1] == _PREAMBLE_ASSIGN
    assert "pwd -P" in block
    assert "merge" in section
    assert "ABORT" in section


@pytest.mark.medium
def test_step_5_6_note_no_longer_relies_on_step_2_bare_behavior() -> None:
    step_5_6 = _between(_skill_text(), "### Step 5.6:", "### Step 6:")
    assert "`.bare` (not a checkout)" not in step_5_6
    assert "[main_repo]" in step_5_6


def _post_removal_blocks() -> list[str]:
    text = _skill_text()
    sections = [
        _between(text, "## Common: transfer of Post-workflow checks", "### When provider=github"),
        _between(text, "### Step 4.5", "## Verdict output"),
    ]
    return [block for section in sections for block in _explicit_shell_blocks(section)]


@pytest.mark.medium
def test_post_removal_blocks_enter_main_checkout_first() -> None:
    blocks = _post_removal_blocks()
    assert len(blocks) >= 9, len(blocks)
    for block in blocks:
        lines = block.splitlines()
        if lines[0].startswith("# kaji-"):
            lines = lines[1:]
        assert lines[0] == _PREAMBLE_ASSIGN, block
        assert lines[1].startswith(_PREAMBLE_CD), block
        assert "ABORT" in lines[1], block
        assert block.count("[main_repo]") == 1, block


@pytest.mark.medium
def test_main_repo_placeholder_is_always_single_quoted() -> None:
    for block in _explicit_shell_blocks(_skill_text()):
        assert block.count("[main_repo]") == block.count("'[main_repo]'"), block


_RESOLVE_PREFIX_RE = re.compile(r"`(MAIN_REPO='\[main_repo\]'; cd -- [^`\n]*)`")


def _resolve_prefixes() -> list[str]:
    """共通移管手順と Step 5.4 が skill-tmp-resolve のブロックの前に置く 1 行を返す。"""
    text = _skill_text()
    sections = [
        _between(
            text, "## Common: transfer of Post-workflow checks", "### 2. Check the parent marker"
        ),
        _between(text, "### Step 5.4:", "### Step 5.5:"),
    ]
    return [p for section in sections for p in _RESOLVE_PREFIX_RE.findall(section)]


def _resolve_prefix() -> str:
    prefixes = _resolve_prefixes()
    assert len(prefixes) == 2, prefixes
    assert prefixes[0] == prefixes[1], prefixes
    return prefixes[0]


@pytest.mark.medium
def test_step_5_4_runs_skill_tmp_resolve_from_main_checkout() -> None:
    step_5_4 = _between(_skill_text(), "### Step 5.4:", "### Step 5.5:")
    assert "skill-tmp-resolve" in step_5_4
    prefix = _resolve_prefix()
    # 共有ブロックは複数の文から成るため、`&&` では cd の失敗で後続の解決を止められない（review-code 指摘 1）
    assert not prefix.rstrip().endswith("&&"), prefix
    assert 'cd -- "$MAIN_REPO" || {' in prefix
    assert "exit 1; }" in prefix
    assert ">&2" in prefix


# ============================================================
# Large (large_local): 実 bash / git での挙動
# ============================================================


@dataclass(frozen=True)
class _Repo:
    """bare repo（``.bare``）+ main / feature の linked worktree からなる fixture。"""

    root: Path
    bare: Path
    main: Path
    feat: Path

    @property
    def main_real(self) -> str:
        return os.path.realpath(self.main)


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "MAIN_REPO"))}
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


def _make_repo(root: Path, main_name: str = "main") -> _Repo:
    seed = root / "seed"
    seed.mkdir()
    _git(seed, "init", "-q", "-b", "main")
    (seed / "README.md").write_text("seed\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-q", "-m", "init")
    bare = root / ".bare"
    _git(root, "clone", "-q", "--bare", str(seed), str(bare))
    main = root / main_name
    feat = root / _FEAT_NAME
    _git(bare, "worktree", "add", "-q", str(main), "main")
    _git(bare, "worktree", "add", "-q", "-b", f"fix/{_ISSUE}", str(feat))
    return _Repo(root=root, bare=bare, main=main, feat=feat)


@pytest.fixture()
def repo(outside_project_tmp_path: Path) -> _Repo:
    return _make_repo(outside_project_tmp_path)


def _render(block: str, *, main_repo: str | None = None, branch: str | None = "main") -> str:
    """プレースホルダを置換する。``branch=None`` は ``[default_branch]`` を未置換のまま残す。

    ``[default_branch]`` は SKILL の指示どおり実値をそのまま（エスケープせず）置く。
    """
    script = block
    if main_repo is not None:
        script = script.replace("'[main_repo]'", shlex.quote(main_repo))
    if branch is not None:
        script = script.replace("[default_branch]", branch)
    return (
        script.replace("[git_remote]", "origin")
        .replace("[prefix]", "fix")
        .replace("[issue_id]", _ISSUE)
    )


def _run(
    script: str, cwd: Path, *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    # 終了時の作業ディレクトリを観測する（ABORT の exit でも出力される）
    traced = 'trap \'printf "PWD_AFTER=%s\\n" "$(pwd -P)"\' EXIT\n' + script
    return subprocess.run(
        ["bash", "-c", traced],
        cwd=cwd,
        env=_git_env() if env is None else env,
        capture_output=True,
        text=True,
    )


def _main_repo_lines(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if line.startswith("MAIN_REPO=")]


def _pwd_after(stdout: str) -> str:
    lines = [line for line in stdout.splitlines() if line.startswith("PWD_AFTER=")]
    assert len(lines) == 1, stdout
    return lines[0].removeprefix("PWD_AFTER=")


def _registered(repo: _Repo) -> str:
    return _git(repo.bare, "worktree", "list", "--porcelain")


def _assert_step_2_aborted(proc: subprocess.CompletedProcess[str], cwd: Path) -> None:
    assert proc.returncode != 0, proc.stdout
    assert "ABORT" in proc.stdout
    assert _main_repo_lines(proc.stdout) == []
    assert _pwd_after(proc.stdout) == os.path.realpath(cwd)


def _assert_step_4_aborted(proc: subprocess.CompletedProcess[str], repo: _Repo) -> None:
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "ABORT" in proc.stdout
    assert repo.feat.is_dir()
    assert str(repo.feat) in _registered(repo)


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_resolves_main_checkout_not_bare(repo: _Repo) -> None:
    proc = _run(_render(_step_2_block()), repo.feat)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _main_repo_lines(proc.stdout) == [f"MAIN_REPO={repo.main_real}"]
    assert _pwd_after(proc.stdout) == repo.main_real


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("layout", ["missing", "duplicated"])
def test_step_2_aborts_unless_exactly_one_checkout(repo: _Repo, layout: str) -> None:
    if layout == "missing":
        _git(repo.main, "checkout", "-q", "--detach")
    else:
        _git(repo.bare, "worktree", "add", "-q", "--force", str(repo.root / "main2"), "main")

    proc = _run(_render(_step_2_block()), repo.feat)

    _assert_step_2_aborted(proc, repo.feat)
    assert "expected exactly one checkout of main" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_aborts_when_worktree_list_fails(repo: _Repo) -> None:
    outside = repo.root / "not-a-repo"
    outside.mkdir()

    proc = _run(_render(_step_2_block()), outside)

    _assert_step_2_aborted(proc, outside)


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_aborts_on_newline_in_main_checkout_path(outside_project_tmp_path: Path) -> None:
    repo = _make_repo(outside_project_tmp_path, main_name="main\ncheckout")
    (outside_project_tmp_path / "main").mkdir()

    proc = _run(_render(_step_2_block()), repo.feat)

    _assert_step_2_aborted(proc, repo.feat)
    assert "contains a newline or single quote" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_aborts_on_single_quote_in_main_checkout_path(
    outside_project_tmp_path: Path,
) -> None:
    repo = _make_repo(outside_project_tmp_path, main_name="ma'in")

    proc = _run(_render(_step_2_block()), repo.feat)

    _assert_step_2_aborted(proc, repo.feat)
    assert "contains a newline or single quote" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_step_4_removes_feature_worktree_from_main_checkout(repo: _Repo) -> None:
    proc = _run(_render(_step_4_block(), main_repo=repo.main_real), repo.main)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not repo.feat.exists()
    assert str(repo.feat) not in _registered(repo)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("start", ["root", "feat"])
def test_step_4_aborts_when_not_started_in_main_checkout(repo: _Repo, start: str) -> None:
    proc = _run(_render(_step_4_block(), main_repo=repo.main_real), getattr(repo, start))

    _assert_step_4_aborted(proc, repo)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("value", ["unreplaced", "empty", "relative", "feat", "bare"])
def test_step_4_aborts_on_invalid_main_repo(repo: _Repo, value: str) -> None:
    main_repo = {
        "unreplaced": None,
        "empty": "",
        "relative": "main",
        "feat": os.path.realpath(repo.feat),
        "bare": os.path.realpath(repo.bare),
    }[value]

    proc = _run(_render(_step_4_block(), main_repo=main_repo), repo.main)

    _assert_step_4_aborted(proc, repo)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("layout", ["missing", "duplicated"])
def test_step_4_aborts_when_layout_changed_after_step_2(repo: _Repo, layout: str) -> None:
    step_2 = _run(_render(_step_2_block()), repo.feat)
    assert _main_repo_lines(step_2.stdout) == [f"MAIN_REPO={repo.main_real}"]
    if layout == "missing":
        _git(repo.main, "checkout", "-q", "--detach")
    else:
        _git(repo.bare, "worktree", "add", "-q", "--force", str(repo.root / "main2"), "main")

    proc = _run(_render(_step_4_block(), main_repo=repo.main_real), repo.main)

    _assert_step_4_aborted(proc, repo)


_FAILING_GIT_STUB = """\
#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_LOG"
case " $* " in
  *" worktree list "*)
    printf 'worktree %s\\0HEAD 0000000000000000000000000000000000000000\\0branch refs/heads/main\\0\\0' \
      "$STUB_MAIN"
    exit 42 ;;
esac
exit 0
"""


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_abort_when_worktree_list_exits_non_zero_after_records(repo: _Repo) -> None:
    bin_dir = repo.root / "stub-bin"
    bin_dir.mkdir()
    stub = bin_dir / "git"
    stub.write_text(_FAILING_GIT_STUB, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    log = repo.root / "stub.log"
    env = _git_env()
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        STUB_LOG=str(log),
        STUB_MAIN=repo.main_real,
    )

    step_2 = _run(_render(_step_2_block()), repo.feat, env=env)
    _assert_step_2_aborted(step_2, repo.feat)
    assert "exit 42" in step_2.stdout

    step_4 = _run(_render(_step_4_block(), main_repo=repo.main_real), repo.main, env=env)
    assert step_4.returncode != 0
    assert "exit 42" in step_4.stdout
    assert "worktree remove" not in log.read_text(encoding="utf-8")
    assert repo.feat.is_dir()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("start", ["main", "feat"])
def test_step_2_1_requires_main_checkout_as_start_dir(repo: _Repo, start: str) -> None:
    proc = _run(_render(_step_2_1_block(), main_repo=repo.main_real), getattr(repo, start))

    if start == "main":
        assert proc.returncode == 0, proc.stdout
        assert f"START_DIR={repo.main_real}" in proc.stdout
    else:
        assert proc.returncode != 0
        assert "ABORT" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_independent_calls_after_removal_start_in_main_checkout(repo: _Repo) -> None:
    step_2 = _run(_render(_step_2_block()), repo.main)
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    (line,) = _main_repo_lines(step_2.stdout)
    main_repo = line.removeprefix("MAIN_REPO=")
    assert main_repo == repo.main_real

    for block in (_step_2_1_block(), _step_4_block(), _step_5_block()):
        proc = _run(_render(block, main_repo=main_repo), repo.main)
        assert proc.returncode == 0, block + proc.stdout + proc.stderr

    assert not repo.feat.exists()
    # 削除済みの worktree を起動元にした呼び出しはプロセス自体が起動できない（起動元の確認が要る根拠）
    with pytest.raises(FileNotFoundError):
        subprocess.run(["bash", "-c", "true"], cwd=repo.feat, env=_git_env(), check=False)


@pytest.mark.large
@pytest.mark.large_local
def test_main_repo_with_shell_metacharacters_is_embedded_as_data(
    outside_project_tmp_path: Path,
) -> None:
    repo = _make_repo(outside_project_tmp_path, main_name='ma in"$x`y\\z')
    step_2 = _run(_render(_step_2_block()), repo.feat)
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    (line,) = _main_repo_lines(step_2.stdout)
    main_repo = line.removeprefix("MAIN_REPO=")
    assert main_repo == repo.main_real

    script = _render(_step_5_block(), main_repo=main_repo)
    syntax = subprocess.run(["bash", "-n", "-c", script], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    proc = _run(script, repo.main)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _pwd_after(proc.stdout) == repo.main_real


# ---- review-code 指摘 1: 物理パスを文字を失わずに検証・記録する ----


def _replace_main_with_symlink(repo: _Repo, target_name: str) -> None:
    """main checkout を ``target_name`` に移し、元の場所をそこへのシンボリックリンクにする。

    worktree の登録（``.bare/worktrees/main/gitdir``）はリンク経由で有効なまま残るため、
    porcelain は元のパス（リンク）を返し、prunable にもならない。
    """
    target = repo.root / target_name
    repo.main.rename(target)
    repo.main.symlink_to(target)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("target_name", ["actual\n", "act'ual"])
def test_step_2_aborts_when_symlink_resolves_to_unsafe_path(repo: _Repo, target_name: str) -> None:
    _replace_main_with_symlink(repo, target_name)
    # 末尾の改行が落ちると別のディレクトリ actual を指してしまう（review-code の再現）
    (repo.root / "actual").mkdir()
    assert "prunable" not in _registered(repo)

    proc = _run(_render(_step_2_block()), repo.feat)

    _assert_step_2_aborted(proc, repo.feat)
    assert "resolved main checkout path" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_step_4_aborts_when_main_moved_to_path_with_trailing_newline(repo: _Repo) -> None:
    step_2 = _run(_render(_step_2_block()), repo.feat)
    assert _main_repo_lines(step_2.stdout) == [f"MAIN_REPO={repo.main_real}"]
    _git(repo.main, "checkout", "-q", "--detach")
    _git(repo.bare, "worktree", "add", "-q", str(repo.root / "main\n"), "main")

    proc = _run(_render(_step_4_block(), main_repo=repo.main_real), repo.main)

    _assert_step_4_aborted(proc, repo)


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_records_path_verbatim_under_xpg_echo(outside_project_tmp_path: Path) -> None:
    repo = _make_repo(outside_project_tmp_path, main_name="ma\\tin")
    assert "\\t" in repo.main_real

    proc = _run("shopt -s xpg_echo\n" + _render(_step_2_block()), repo.feat)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _main_repo_lines(proc.stdout) == [f"MAIN_REPO={repo.main_real}"]


# ---- review-code 指摘 2: 起動元と同じリポジトリの有効な checkout であることを確かめる ----


def _move_main_without_git(repo: _Repo) -> None:
    """linked main を Git の登録を更新せずに移し、元の場所を空ディレクトリにする。"""
    repo.main.rename(repo.root / "moved")
    repo.main.mkdir()


def _init_foreign_repo(path: Path) -> None:
    _git(path, "init", "-q", "-b", "main")
    (path / "other.txt").write_text("other\n", encoding="utf-8")
    _git(path, "add", "other.txt")
    _git(path, "commit", "-q", "-m", "other")


@pytest.mark.large
@pytest.mark.large_local
def test_step_2_aborts_on_prunable_main_registration(repo: _Repo) -> None:
    _move_main_without_git(repo)
    assert "prunable" in _registered(repo)

    proc = _run(_render(_step_2_block()), repo.feat)

    _assert_step_2_aborted(proc, repo.feat)
    assert "prunable" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_abort_when_foreign_repo_occupies_old_main_path(repo: _Repo) -> None:
    _move_main_without_git(repo)
    _init_foreign_repo(repo.main)
    assert "prunable" not in _registered(repo)

    step_2 = _run(_render(_step_2_block()), repo.feat)
    _assert_step_2_aborted(step_2, repo.feat)
    assert "does not belong to the repository" in step_2.stdout

    # 起動元（古い登録先）の別 repo から一覧を取っても、削除対象と別の repo なら削除しない
    step_4 = _run(_render(_step_4_block(), main_repo=repo.main_real), repo.main)
    _assert_step_4_aborted(step_4, repo)
    assert "feature worktree is not a working tree" in step_4.stdout


# ---- review-code 指摘 3: default branch を値として安全に渡す ----

_QUOTED_BRANCH = "release'o"


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_blocks_parse_with_quoted_default_branch(which: str) -> None:
    block = {"step_2": _step_2_block, "step_4": _step_4_block}[which]()
    script = _render(block, main_repo="/tmp/main", branch=_QUOTED_BRANCH)

    syntax = subprocess.run(["bash", "-n", "-c", script], capture_output=True, text=True)

    assert syntax.returncode == 0, syntax.stderr


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_select_checkout_of_quoted_default_branch(repo: _Repo) -> None:
    _git(repo.root, "check-ref-format", "--branch", _QUOTED_BRANCH)
    rel = repo.root / "rel"
    _git(repo.bare, "worktree", "add", "-q", "-b", _QUOTED_BRANCH, str(rel), "main")
    rel_real = os.path.realpath(rel)

    step_2 = _run(_render(_step_2_block(), branch=_QUOTED_BRANCH), repo.feat)
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    assert _main_repo_lines(step_2.stdout) == [f"MAIN_REPO={rel_real}"]
    assert _pwd_after(step_2.stdout) == rel_real

    step_4 = _run(_render(_step_4_block(), main_repo=rel_real, branch=_QUOTED_BRANCH), rel)
    assert step_4.returncode == 0, step_4.stdout + step_4.stderr
    assert not repo.feat.exists()


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_abort_on_unreplaced_default_branch(repo: _Repo) -> None:
    step_2 = _run(_render(_step_2_block(), branch=None), repo.feat)
    _assert_step_2_aborted(step_2, repo.feat)
    assert "invalid default branch name" in step_2.stdout

    step_4 = _run(_render(_step_4_block(), main_repo=repo.main_real, branch=None), repo.main)
    _assert_step_4_aborted(step_4, repo)


# ---- final-check 指摘 1: here-document の終端と同名の有効なブランチを失わない ----

# 以前の終端。``git check-ref-format --branch`` に通る有効なブランチ名
_FORMER_TERMINATOR_BRANCH = "KAJI_DEFAULT_BRANCH_EOF"


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_default_branch_heredoc_terminator_is_not_a_valid_branch_name(which: str) -> None:
    block = {"step_2": _step_2_block, "step_4": _step_4_block}[which]()
    words = _HEREDOC_TERMINATOR_RE.findall(block)
    assert words == [_DEFAULT_BRANCH_TERMINATOR]
    assert f"\n{_DEFAULT_BRANCH_TERMINATOR}\n)" in block

    check = subprocess.run(
        ["git", "check-ref-format", "--branch", _DEFAULT_BRANCH_TERMINATOR],
        capture_output=True,
        text=True,
    )

    assert check.returncode != 0, check.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_select_checkout_of_branch_named_like_former_terminator(repo: _Repo) -> None:
    _git(repo.root, "check-ref-format", "--branch", _FORMER_TERMINATOR_BRANCH)
    other = repo.root / "other"
    _git(repo.bare, "worktree", "add", "-q", "-b", _FORMER_TERMINATOR_BRANCH, str(other), "main")
    other_real = os.path.realpath(other)

    step_2 = _run(_render(_step_2_block(), branch=_FORMER_TERMINATOR_BRANCH), repo.feat)
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    assert _main_repo_lines(step_2.stdout) == [f"MAIN_REPO={other_real}"]
    assert _pwd_after(step_2.stdout) == other_real

    step_4 = _run(
        _render(_step_4_block(), main_repo=other_real, branch=_FORMER_TERMINATOR_BRANCH), other
    )
    assert step_4.returncode == 0, step_4.stdout + step_4.stderr
    assert not repo.feat.exists()


# ---- review-code（2 回目）指摘 1: default branch 名を変換せずに検証する ----


@pytest.mark.medium
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_default_branch_is_defined_after_nl_and_validated_verbatim(which: str) -> None:
    block = {"step_2": _step_2_block, "step_4": _step_4_block}[which]()
    nl = block.index("NL='\n'")
    heredoc = block.index(_DEFAULT_BRANCH_HEREDOC)
    check = block.index('git check-ref-format "refs/heads/$DEFAULT_BRANCH"')
    assert nl < heredoc < check


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", ["main\n", "main\n\n"])
def test_blocks_abort_on_default_branch_with_trailing_newline(repo: _Repo, branch: str) -> None:
    # Git は末尾に改行を持つ名前を拒否する。ブロックも同じ値を変換せずに検証し、移動・削除しない
    check = subprocess.run(
        ["git", "check-ref-format", f"refs/heads/{branch}"], capture_output=True, text=True
    )
    assert check.returncode != 0

    step_2 = _run(_render(_step_2_block(), branch=branch), repo.feat)
    _assert_step_2_aborted(step_2, repo.feat)
    assert "invalid default branch name" in step_2.stdout

    step_4 = _run(_render(_step_4_block(), main_repo=repo.main_real, branch=branch), repo.main)
    _assert_step_4_aborted(step_4, repo)
    assert "invalid default branch name" in step_4.stdout


# ---- review-code 指摘 1（cycle 2）: Step 5.4 で main checkout へ移動できなければ解決に進まない ----


def _run_step_5_4_resolve(
    main_repo: str, kaji_tmp_dir: Path, cwd: Path, *, errexit: bool
) -> subprocess.CompletedProcess[str]:
    """Step 5.4 の手順どおり、前置きの 1 行と skill-tmp-resolve のブロックを 1 回の bash で実行する。"""
    script = _render(_resolve_prefix() + "\n" + _resolve_block(), main_repo=main_repo)
    env = _git_env()
    env["KAJI_TMP_DIR"] = str(kaji_tmp_dir)
    argv = ["bash", "-e", "-c", script] if errexit else ["bash", "-c", script]
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("errexit", [True, False])
def test_step_5_4_resolve_stops_when_main_checkout_is_unreachable(
    outside_project_tmp_path: Path, errexit: bool
) -> None:
    attempt = outside_project_tmp_path / "attempt"
    attempt.mkdir()
    isolated = outside_project_tmp_path / "isolated"
    isolated.mkdir()
    missing = outside_project_tmp_path / "no-such-main"

    proc = _run_step_5_4_resolve(str(missing), attempt, isolated, errexit=errexit)

    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert proc.stdout == ""
    assert "ABORT: cannot enter main checkout" in proc.stderr


@pytest.mark.large
@pytest.mark.large_local
def test_step_5_4_resolve_returns_kaji_tmp_dir_from_main_checkout(repo: _Repo) -> None:
    attempt = repo.root / "attempt"
    attempt.mkdir()

    proc = _run_step_5_4_resolve(repo.main_real, attempt, repo.root, errexit=True)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [os.path.realpath(attempt)]


# ---- Issue #608: Step 2 / Step 4 にも Step 5.6 と同じ default branch の置換規則を適用する ----

# 終端と同じ値。``:`` を含むため、置換規則で値全体が ``:`` になる
_TERMINATOR_VALUE = _DEFAULT_BRANCH_TERMINATOR
# 置換規則で ``:`` になる不正値（終端と同じ値、終端の後に続く行、制御文字、NUL）
_SUBSTITUTED_BRANCHES = [
    _TERMINATOR_VALUE,
    f"{_TERMINATOR_VALUE}\necho (",
    "main\n",
    "ma\rin",
    "feat:x",
    "ma\x00in",
    "main\x00",
]
_STEP_SECTIONS = {
    "step_2": ("### Step 2:", "# kaji-close-main-repo"),
    "step_4": ("### Step 4:", "MAIN_REPO='[main_repo]'"),
}


@dataclass(frozen=True)
class _TerminatorTrap:
    """PATH の先頭に置く、here-document の終端と同名の実行ファイル。"""

    bin_dir: Path
    marker: Path

    def env(self) -> dict[str, str]:
        env = _git_env()
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env['PATH']}"
        return env


@pytest.fixture()
def terminator_trap(outside_project_tmp_path: Path) -> _TerminatorTrap:
    """呼ばれたら印のファイルを作り、有効なブランチ名 ``main`` を出力するコマンドを用意する。"""
    bin_dir = outside_project_tmp_path / "trap-bin"
    bin_dir.mkdir()
    assert os.pathsep not in str(bin_dir)
    marker = outside_project_tmp_path / "terminator-called"
    command = bin_dir / _DEFAULT_BRANCH_TERMINATOR
    command.write_text(f"#!/bin/sh\n: > {shlex.quote(str(marker))}\necho main\n", encoding="utf-8")
    command.chmod(0o755)
    return _TerminatorTrap(bin_dir=bin_dir, marker=marker)


def _render_substituted(block: str, value: str, *, main_repo: str | None = None) -> str:
    """``[default_branch]`` 以外を置換し、``[default_branch]`` は SKILL の置換規則どおりに置く。"""
    assert block.count("[default_branch]") == 1, block
    return _substitute_default_branch(_render(block, main_repo=main_repo, branch=None), value)


@pytest.mark.small
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_step_states_default_branch_substitution_rule(which: str) -> None:
    section = _between(_skill_text(), *_STEP_SECTIONS[which])
    assert "do not\nescape" in section
    assert "ASCII control character (0x00–0x1F, 0x7F" in section
    assert "NUL, LF, and CR" in section
    assert "put a single `:` instead of the whole value" in section
    assert "bytes of the value before it enters the shell" in section
    assert "NUL is already lost" in section


@pytest.mark.small
def test_step_2_states_byte_level_judgement_pipeline() -> None:
    section = _between(_skill_text(), *_STEP_SECTIONS["step_2"])
    assert "LC_ALL=C tr -cd '\\000-\\011\\013-\\037\\177:' | wc -c" in section
    assert "kaji config default-branch | wc -l" in section


@pytest.mark.medium
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_step_block_comment_states_default_branch_substitution_rule(which: str) -> None:
    block = {"step_2": _step_2_block, "step_4": _step_4_block}[which]()
    heredoc = block.index(_DEFAULT_BRANCH_HEREDOC)
    head = block[:heredoc]
    assert "put : instead of the whole value" in head
    assert "Decide on the bytes before the value enters the shell" in head


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("which", ["step_2", "step_4"])
def test_terminator_trap_detects_unsubstituted_terminator_value(
    repo: _Repo, terminator_trap: _TerminatorTrap, which: str
) -> None:
    # 対照: 置換規則を適用しない値では終端行がコマンドとして実行される（罠が有効であることの確認）
    if which == "step_2":
        proc = _run(
            _render(_step_2_block(), branch=_TERMINATOR_VALUE), repo.feat, env=terminator_trap.env()
        )
    else:
        proc = _run(
            _render(_step_4_block(), main_repo=repo.main_real, branch=_TERMINATOR_VALUE),
            repo.main,
            env=terminator_trap.env(),
        )

    assert terminator_trap.marker.exists(), proc.stdout + proc.stderr
    assert proc.returncode != 0, proc.stdout


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", _SUBSTITUTED_BRANCHES)
def test_step_2_aborts_without_running_terminator_after_substitution(
    repo: _Repo, terminator_trap: _TerminatorTrap, branch: str
) -> None:
    script = _render_substituted(_step_2_block(), branch)
    assert f"\n:\n{_DEFAULT_BRANCH_TERMINATOR}\n)" in script

    proc = _run(script, repo.feat, env=terminator_trap.env())

    assert not terminator_trap.marker.exists(), "here-document の終端行がコマンドとして実行された"
    _assert_step_2_aborted(proc, repo.feat)
    assert "ABORT: invalid default branch name: :\n" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", _SUBSTITUTED_BRANCHES)
def test_step_4_aborts_without_running_terminator_after_substitution(
    repo: _Repo, terminator_trap: _TerminatorTrap, branch: str
) -> None:
    script = _render_substituted(_step_4_block(), branch, main_repo=repo.main_real)
    assert f"\n:\n{_DEFAULT_BRANCH_TERMINATOR}\n)" in script

    proc = _run(script, repo.main, env=terminator_trap.env())

    assert not terminator_trap.marker.exists(), "here-document の終端行がコマンドとして実行された"
    _assert_step_4_aborted(proc, repo)
    assert "ABORT: invalid default branch name: :\n" in proc.stdout


@pytest.mark.large
@pytest.mark.large_local
def test_blocks_keep_valid_default_branch_after_substitution(
    repo: _Repo, terminator_trap: _TerminatorTrap
) -> None:
    # 正しい名前は置換規則で変わらず、Step 2 / Step 4 の処理も変わらない
    step_2 = _run(
        _render_substituted(_step_2_block(), "main"), repo.feat, env=terminator_trap.env()
    )
    assert step_2.returncode == 0, step_2.stdout + step_2.stderr
    assert _main_repo_lines(step_2.stdout) == [f"MAIN_REPO={repo.main_real}"]

    step_4 = _run(
        _render_substituted(_step_4_block(), "main", main_repo=repo.main_real),
        repo.main,
        env=terminator_trap.env(),
    )
    assert step_4.returncode == 0, step_4.stdout + step_4.stderr
    assert not repo.feat.exists()
    assert not terminator_trap.marker.exists()

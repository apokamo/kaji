"""skill の一時ファイル置き場を Issue / attempt ごとに分ける契約を検証する（Issue #548）。

- small: 共通手順 ``_shared/skill-tmp-resolve.md`` の静的構造と、利用側 skill の参照・置換
- medium: ``.claude/skills/**/*.md`` 全件を走査し、``[issue_id]`` を含まない絶対 ``/tmp/`` パスと、
  コマンド中の未引用の ``[skill_tmp_dir]`` を禁止する
- large (large_local): 共通手順のブロックを実 ``sh`` で実行し、実 ``git`` で作った
  bare + linked worktree 構成の fixture に対する解決結果を検証する。空白を含む checkout では、
  解決した値を埋め込んだ利用側コマンドを実 ``bash`` で実行し、意図したファイルを読み書きすることを検証する

fixture は ``outside_project_tmp_path`` に作る。workflow 内の ``tmp_path`` は kaji repo 内になり、
fixture 構築に失敗すると subprocess の ``git worktree list`` が実 repo を返しうるため。
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILL_DIR = _REPO_ROOT / ".claude" / "skills"
_RESOLVE_DOC = _SKILL_DIR / "_shared" / "skill-tmp-resolve.md"
_BLOCK_RE = re.compile(r"```(?:bash|sh)\n(# kaji-skill-tmp-resolve\n.*?)\n```", re.DOTALL)
# 直前が行頭・空白・引用符・バッククォート・`(`・`=` の `/tmp/` を絶対パスとみなす。
# `$BASE/tmp/...`、`<main checkout>/tmp/...`、`${TMPDIR:-/tmp}/...` は対象外。
_ABSOLUTE_TMP_RE = re.compile(r"(?<![^\s\"'`(=])/tmp/[^\s\"'`)]*")
_TMP_USERS = [
    "kaji-issue-close/SKILL.md",
    "kaji-i-dev-final-check/SKILL.md",
    "kaji-i-doc-final-check/SKILL.md",
    "kaji-issue-design/SKILL.md",
    "_shared/implement-by-type/refactor.md",
    "kaji-pr-verify/SKILL.md",
]
_ISSUE = "548"
_FENCE_RE = re.compile(r"^\s*```")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
# 直前が `"` でない `[skill_tmp_dir]`。checkout パスは空白を含みうるため、コマンド中では必ず引用する
_UNQUOTED_TMP_DIR_RE = re.compile(r'(?<!")\[skill_tmp_dir\]')


def _resolve_block() -> str:
    blocks = _BLOCK_RE.findall(_RESOLVE_DOC.read_text(encoding="utf-8"))
    assert len(blocks) == 1, f"expected exactly one kaji-skill-tmp-resolve block, got {len(blocks)}"
    return str(blocks[0])


def _fixed_tmp_paths(text: str) -> list[tuple[int, str]]:
    """``text`` から ``[issue_id]`` を含まない絶対 ``/tmp/`` パスを (行番号, パス) で返す。"""
    found: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in _ABSOLUTE_TMP_RE.finditer(line):
            if "[issue_id]" not in match.group(0):
                found.append((lineno, match.group(0)))
    return found


def _unquoted_tmp_dir_uses(text: str) -> list[tuple[int, str]]:
    """コマンド中で引用されていない ``[skill_tmp_dir]`` を含む行を (行番号, 行) で返す。

    コマンドとみなすのは fenced code block の行と、空白を含む inline code span。
    空白を含まない inline code（例: `` `[skill_tmp_dir]/issue-body.md` ``）は文中のパス言及として扱う。
    """
    found: list[tuple[int, str]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            commands = [line]
        else:
            commands = [s for s in _INLINE_CODE_RE.findall(line) if re.search(r"\s", s)]
        if any(_UNQUOTED_TMP_DIR_RE.search(command) for command in commands):
            found.append((lineno, line))
    return found


# ============================================================
# Small: 共通手順と利用側 skill の静的構造
# ============================================================


@pytest.mark.small
def test_resolve_block_is_extractable_once() -> None:
    block = _resolve_block()
    for placeholder in ("[issue_id]", "[default_branch]"):
        assert block.count(placeholder) == 1, placeholder


@pytest.mark.small
def test_resolve_block_avoids_non_bsd_commands() -> None:
    block = _resolve_block()
    assert "realpath" not in block
    assert "readlink" not in block
    assert "--tmpdir" not in block


_DEFAULT_BRANCH_RECEIVE = (
    "DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .\n"
    "[default_branch]\n"
    "KAJI:DEFAULT_BRANCH:EOF\n"
    ")\n"
)
_CLOSE_SKILL = _SKILL_DIR / "kaji-issue-close" / "SKILL.md"
_CLEANUP_BLOCK_RE = re.compile(r"```(?:bash|sh)\n(# kaji-issue-tmp-cleanup\n.*?)\n```", re.DOTALL)
_SELECT_MAIN_RE = re.compile(r"# >>> kaji-select-main.*?# <<< kaji-select-main\n", re.DOTALL)


@pytest.mark.small
def test_resolve_block_receives_default_branch_via_heredoc() -> None:
    # Issue #602: '[default_branch]' の埋め込みは ' を含む有効な名前で構文エラーになる。
    # 受け取りは kaji-issue-close Step 2 と同じ字面にし、コマンド解決の失敗を || : で吸収する形に戻さない
    block = _resolve_block()
    receive = block.split("sh -s <<")[0]
    assert block.count("[default_branch]") == 1
    assert block.count(_DEFAULT_BRANCH_RECEIVE) == 1
    assert "DEFAULT_BRANCH='" not in block
    assert "2>/dev/null || :" not in receive
    assert "|| :" not in receive
    assert "DEFAULT_BRANCH=$DEFAULT_BRANCH ISSUE_ID='[issue_id]' sh -s <<" in block


@pytest.mark.small
def test_resolve_block_reads_worktree_list_nul_separated() -> None:
    block = _resolve_block()
    assert "git worktree list --porcelain -z" in block
    assert re.search(r"git worktree list --porcelain(?! -z)", block) is None


@pytest.mark.small
def test_select_main_is_identical_in_resolver_and_issue_close() -> None:
    cleanup = _CLEANUP_BLOCK_RE.findall(_CLOSE_SKILL.read_text(encoding="utf-8"))
    assert len(cleanup) == 1
    resolver_regions = _SELECT_MAIN_RE.findall(_resolve_block())
    cleanup_regions = _SELECT_MAIN_RE.findall(cleanup[0])
    assert len(resolver_regions) == 1
    assert resolver_regions == cleanup_regions


@pytest.mark.small
def test_resolve_doc_states_default_branch_substitution_rule() -> None:
    text = _RESOLVE_DOC.read_text(encoding="utf-8")
    procedure = text[text.index("## Procedure") : text.index("```sh")]
    assert "without escaping it" in procedure
    assert "`:`" in procedure
    assert "control character" in procedure
    assert "NUL" in procedure
    assert "bytes before the value enters the shell" in procedure
    assert "Git 2.36" in procedure


@pytest.mark.small
def test_resolve_doc_states_byte_level_judgement_pipeline() -> None:
    text = _RESOLVE_DOC.read_text(encoding="utf-8")
    procedure = text[text.index("## Procedure") : text.index("```sh")]
    assert "LC_ALL=C tr -cd '\\000-\\011\\013-\\037\\177:' | wc -c" in procedure
    assert "kaji config default-branch | wc -l" in procedure


@pytest.mark.small
@pytest.mark.parametrize("rel", _TMP_USERS)
def test_tmp_users_reference_resolver_and_placeholder(rel: str) -> None:
    text = (_SKILL_DIR / rel).read_text(encoding="utf-8")
    assert "skill-tmp-resolve.md" in text, rel
    assert "[skill_tmp_dir]/" in text, rel


@pytest.mark.small
def test_release_tracking_plan_does_not_pass_through_file() -> None:
    text = (_SKILL_DIR / "kaji-release" / "SKILL.md").read_text(encoding="utf-8")
    assert "/tmp/" not in text
    assert "[skill_tmp_dir]" not in text
    assert "open-tracking.json" not in text


@pytest.mark.small
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("cat /tmp/issue-body.md", ["/tmp/issue-body.md"]),
        ("see `/tmp/kaji-follow-up-body.md`", ["/tmp/kaji-follow-up-body.md"]),
        ('x="/tmp/a"', ["/tmp/a"]),
        ("--body-file=/tmp/a.md", ["/tmp/a.md"]),
        ("(/tmp/a)", ["/tmp/a"]),
        ("git worktree add /tmp/kaji-incident-review-[issue_id] HEAD", []),
        ("TARGET=$BASE/tmp/kaji/$ISSUE_ID", []),
        ("`<main checkout>/tmp/kaji/[issue_id]/`", []),
        ('mktemp "${TMPDIR:-/tmp}/kaji-grill-me.XXXXXX"', []),
        ("`/tmp` へ fallback しない", []),
    ],
)
def test_fixed_tmp_path_detection(text: str, expected: list[str]) -> None:
    assert [path for _, path in _fixed_tmp_paths(text)] == expected


@pytest.mark.small
@pytest.mark.parametrize(
    ("text", "expected_lines"),
    [
        ("```bash\nkaji issue view 1 > [skill_tmp_dir]/a.md\n```", [2]),
        ('```bash\nkaji issue view 1 > "[skill_tmp_dir]/a.md"\n```', []),
        ('```bash\n  [skill_tmp_dir]/a.json > "[skill_tmp_dir]/b.txt"\n```', [2]),
        ("`kaji issue edit 1 --body-file [skill_tmp_dir]/a.md` で反映", [1]),
        ('`kaji issue edit 1 --body-file "[skill_tmp_dir]/a.md"` で反映', []),
        ("本文を `[skill_tmp_dir]/a.md` に取得する", []),
        ("置き場 `[skill_tmp_dir]` を解決する", []),
        ("文中の [skill_tmp_dir]/a.md は対象外", []),
    ],
)
def test_unquoted_tmp_dir_detection(text: str, expected_lines: list[int]) -> None:
    assert [lineno for lineno, _ in _unquoted_tmp_dir_uses(text)] == expected_lines


# ============================================================
# Medium: .claude/skills 全体の固定 /tmp パス禁止（Red → Green の再現テスト）
# ============================================================


@pytest.mark.medium
def test_no_fixed_tmp_paths_in_skills() -> None:
    """``.claude/skills/`` に Issue 番号を含まない絶対 ``/tmp/`` パスが残っていない。"""
    violations: list[str] = []
    for path in sorted(_SKILL_DIR.rglob("*.md")):
        rel = path.relative_to(_REPO_ROOT)
        for lineno, fixed in _fixed_tmp_paths(path.read_text(encoding="utf-8")):
            violations.append(f"{rel}:{lineno}: {fixed}")
    assert not violations, "fixed /tmp paths found:\n  " + "\n  ".join(violations)


@pytest.mark.medium
def test_tmp_dir_is_quoted_in_skill_commands() -> None:
    """コマンド中の ``[skill_tmp_dir]`` がすべて二重引用符で囲まれている（空白を含む checkout で分割しない）。"""
    violations: list[str] = []
    for path in sorted(_SKILL_DIR.rglob("*.md")):
        rel = path.relative_to(_REPO_ROOT)
        for lineno, line in _unquoted_tmp_dir_uses(path.read_text(encoding="utf-8")):
            violations.append(f"{rel}:{lineno}: {line.strip()}")
    assert not violations, "unquoted [skill_tmp_dir] found:\n  " + "\n  ".join(violations)


# ============================================================
# Large (large_local): 実 sh / git での解決挙動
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


@dataclass(frozen=True)
class _Result:
    returncode: int
    stdout: str
    stderr: str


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


def _make_repo(root: Path) -> _Repo:
    root.mkdir(parents=True, exist_ok=True)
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
    (root / "systmp").mkdir()
    return _Repo(root=root, bare=bare, main=main, feat=feat)


@pytest.fixture()
def repo(outside_project_tmp_path: Path) -> _Repo:
    return _make_repo(outside_project_tmp_path)


@pytest.fixture()
def spaced_repo(outside_project_tmp_path: Path) -> _Repo:
    """checkout の絶対パスが空白を含む fixture（レビュー MF-1 の再現条件）。"""
    return _make_repo(outside_project_tmp_path / "repo with spaces")


def _tree(path: Path) -> list[str]:
    """``path`` 配下の相対パス一覧を symlink を辿らずに返す。"""
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in [*dirnames, *filenames]:
            entries.append(str((Path(dirpath) / name).relative_to(path)))
    return sorted(entries)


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


def _render(issue_id: str = _ISSUE, default_branch: str | bytes = "main") -> str:
    return _substitute_default_branch(
        _resolve_block().replace("'[issue_id]'", shlex.quote(issue_id)), default_branch
    )


def _run(
    repo: _Repo,
    *,
    issue_id: str = _ISSUE,
    default_branch: str | bytes = "main",
    kaji_tmp_dir: str | Path | None = None,
    cwd: Path | None = None,
    errexit: bool = False,
    trap: _TerminatorTrap | None = None,
) -> _Result:
    script = _render(issue_id, default_branch)
    if errexit:
        # 外側シェルで errexit が有効でも、default branch 名の受け取りで止まらないことを確かめる
        script = "set -e\n" + script
    env = _git_env()
    # 解決ブロックが /tmp（TMPDIR）に何も作らないことを fixture 内で観測する
    env["TMPDIR"] = str(repo.root / "systmp")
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
            ["sh", str(script_path)],
            cwd=repo.feat if cwd is None else cwd,
            env=env,
            capture_output=True,
            text=True,
        )
    if trap is not None:
        assert not trap.marker.exists(), (
            "外側シェルで here-document の終端行がコマンドとして実行された"
        )
    return _Result(proc.returncode, proc.stdout, proc.stderr)


def _single_line(result: _Result) -> Path:
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 1, result.stdout
    return Path(lines[0])


@pytest.mark.large
@pytest.mark.large_local
def test_uses_kaji_tmp_dir_physical_path(repo: _Repo) -> None:
    attempt = repo.root / "attempt" / "0001"
    attempt.mkdir(parents=True)
    link = repo.root / "attempt-link"
    link.symlink_to(attempt, target_is_directory=True)

    resolved = _single_line(_run(repo, kaji_tmp_dir=link))

    assert resolved == attempt.resolve()
    assert not (repo.main / "tmp").exists()
    assert _tree(repo.root / "systmp") == []


@pytest.mark.large
@pytest.mark.large_local
def test_fails_without_fallback_when_kaji_tmp_dir_is_missing(repo: _Repo) -> None:
    before = _tree(repo.root)

    result = _run(repo, kaji_tmp_dir=repo.root / "does-not-exist")

    assert result.returncode != 0
    assert result.stdout == ""
    assert "KAJI_TMP_DIR" in result.stderr
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("cwd_name", ["feat", "main"])
def test_manual_creates_unique_dir_under_default_branch_checkout(
    repo: _Repo, cwd_name: str
) -> None:
    cwd = getattr(repo, cwd_name)

    first = _single_line(_run(repo, cwd=cwd))
    second = _single_line(_run(repo, cwd=cwd))

    issue_dir = repo.kaji_tmp.resolve() / _ISSUE
    for resolved in (first, second):
        assert resolved.is_absolute()
        assert resolved.parent == issue_dir
        assert resolved.name.startswith("manual-")
        assert resolved.is_dir()
        assert list(resolved.iterdir()) == []
    assert first != second
    assert (repo.kaji_tmp / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert not (repo.feat / "tmp").exists()
    assert not (repo.bare / "tmp").exists()
    assert _tree(repo.root / "systmp") == []


@pytest.mark.large
@pytest.mark.large_local
def test_manual_keeps_existing_gitignore(repo: _Repo) -> None:
    repo.kaji_tmp.mkdir(parents=True)
    (repo.kaji_tmp / ".gitignore").write_text("custom\n", encoding="utf-8")

    _single_line(_run(repo))

    assert (repo.kaji_tmp / ".gitignore").read_text(encoding="utf-8") == "custom\n"


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    ("issue_id", "default_branch"),
    [
        ("", "main"),
        ("../x", "main"),
        ("12a", "main"),
        ("[issue_id]", "main"),
        (_ISSUE, "no-such-branch"),
    ],
)
def test_manual_fails_without_creating_anything(
    repo: _Repo, issue_id: str, default_branch: str
) -> None:
    before = _tree(repo.root)

    result = _run(repo, issue_id=issue_id, default_branch=default_branch)

    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr != ""
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_manual_fails_when_default_branch_checkout_is_ambiguous(repo: _Repo) -> None:
    # 同じ branch を 2 つの worktree が持つ状態（--force で作れる）を 1 件に特定できないとして扱う
    _git(repo.bare, "worktree", "add", "-q", "--force", str(repo.root / "main2"), "main")
    before = _tree(repo.root)

    result = _run(repo)

    assert result.returncode != 0
    assert result.stdout == ""
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_manual_fails_outside_git_repository(repo: _Repo) -> None:
    outside = repo.root / "not-a-repo"
    outside.mkdir()
    before = _tree(repo.root)

    result = _run(repo, cwd=outside)

    assert result.returncode != 0
    assert result.stdout == ""
    assert _tree(repo.root) == before


# `kaji issue view` は固定本文を出力し、`kaji issue edit --body-file <path>` は <path> の内容を
# KAJI_TEST_EDITED へ写す無副作用の stub。引数の分割を観測するため、受け取った引数もそのまま記録する。
_KAJI_STUB = """\
kaji() {
  printf '%s\\n' "$@" > "$KAJI_TEST_ARGS"
  case $2 in
    view) printf 'issue body\\n' ;;
    edit)
      while [ $# -gt 0 ]; do
        if [ "$1" = --body-file ]; then cat -- "$2" > "$KAJI_TEST_EDITED"; return; fi
        shift
      done
      return 1 ;;
  esac
}
"""


def _issue_body_block(rel: str) -> str:
    """利用側 skill から本文の取得・編集を行う bash block を 1 つ取り出す。"""
    text = (_SKILL_DIR / rel).read_text(encoding="utf-8")
    blocks = [
        block
        for block in re.findall(r"```bash\n(.*?)\n```", text, re.DOTALL)
        if "[skill_tmp_dir]/issue-body.md" in block and "--body-file" in block
    ]
    assert len(blocks) == 1, f"{rel}: expected one issue-body block, got {len(blocks)}"
    return str(blocks[0])


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    "rel", ["kaji-i-dev-final-check/SKILL.md", "kaji-i-doc-final-check/SKILL.md"]
)
def test_issue_body_commands_use_resolved_dir_with_spaces(spaced_repo: _Repo, rel: str) -> None:
    """空白を含む checkout で、解決した値を埋め込んだ本文の取得・編集が意図したファイルを使う。"""
    tmp_dir = _single_line(_run(spaced_repo))
    assert " " in str(tmp_dir)
    before = _tree(spaced_repo.root)
    edited = spaced_repo.root / "systmp" / "edited.md"
    args = spaced_repo.root / "systmp" / "args.txt"
    script = (
        _issue_body_block(rel)
        .replace("[issue_id]", _ISSUE)
        .replace("[skill_tmp_dir]", str(tmp_dir))
    )
    env = _git_env()
    env["KAJI_TEST_EDITED"] = str(edited)
    env["KAJI_TEST_ARGS"] = str(args)

    proc = subprocess.run(
        ["bash", "-c", _KAJI_STUB + script],
        cwd=spaced_repo.feat,
        env=env,
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 0, proc.stderr
    assert (tmp_dir / "issue-body.md").read_text(encoding="utf-8") == "issue body\n"
    assert edited.read_text(encoding="utf-8") == "issue body\n"
    assert args.read_text(encoding="utf-8").splitlines()[-1] == f"{tmp_dir}/issue-body.md"
    created = set(_tree(spaced_repo.root)) - set(before)
    tmp_rel = str(tmp_dir.relative_to(spaced_repo.root.resolve()))
    assert created == {f"{tmp_rel}/issue-body.md", "systmp/edited.md", "systmp/args.txt"}


# ============================================================
# Large (large_local): main checkout の選択と default branch 名の受け取り（Issue #602）
# ============================================================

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
_NUL_BRANCHES = ["ma\x00in", "main\x00"]
# 設定（TOML の基本文字列）に書く NUL 含有値。NUL を除くと有効な ``main`` になる
_CLI_NUL_BRANCHES = ["ma\\u0000in", "main\\u0000"]
_TERMINATOR = "KAJI:DEFAULT_BRANCH:EOF"
_SHELLS = [["sh"], ["bash"], ["bash", "--posix"]]


@dataclass(frozen=True)
class _TerminatorTrap:
    """PATH の先頭に置く、here-document の終端と同名の実行ファイル。"""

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


def _make_plain_repo(root: Path, main_name: str) -> _Repo:
    """非 bare の main checkout（名前は ``main_name``）+ feature worktree の fixture。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "systmp").mkdir(exist_ok=True)
    main = root / main_name
    _git(root, "init", "-q", "-b", "main", str(main))
    _git(main, "commit", "-q", "--allow-empty", "-m", "init")
    feat = root / "feat"
    _git(main, "worktree", "add", "-q", "-b", "fix/602", str(feat))
    return _Repo(root=root, bare=main / ".git", main=main, feat=feat)


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", [_QUOTED_BRANCH, *_INVALID_BRANCHES, *_NUL_BRANCHES])
@pytest.mark.parametrize("shell", _SHELLS, ids=" ".join)
def test_resolve_block_parses_with_any_default_branch(branch: str, shell: list[str]) -> None:
    syntax = subprocess.run(
        [*shell, "-n", "-c", _render(default_branch=branch)], capture_output=True, text=True
    )

    assert syntax.returncode == 0, syntax.stderr


@pytest.mark.large
@pytest.mark.large_local
def test_manual_does_not_use_sibling_of_main_checkout_path_with_newline(
    outside_project_tmp_path: Path,
) -> None:
    # 再現手順 A: 行単位の読み取りでは "main<改行>checkout" が兄弟 dir "main" に切り詰められる
    repo = _make_plain_repo(outside_project_tmp_path, "main\ncheckout")
    sibling = repo.root / "main"
    (sibling / "tmp" / "kaji" / _ISSUE / "keep-me").mkdir(parents=True)
    before = _tree(repo.root)

    result = _run(repo)

    assert result.returncode != 0, result.stdout
    assert result.stdout == ""
    assert "newline" in result.stderr
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_manual_uses_checkout_of_quoted_default_branch(repo: _Repo) -> None:
    _git(repo.root, "check-ref-format", "--branch", _QUOTED_BRANCH)
    rel = repo.root / "rel"
    _git(repo.bare, "worktree", "add", "-q", "-b", _QUOTED_BRANCH, str(rel), "main")

    resolved = _single_line(_run(repo, default_branch=_QUOTED_BRANCH, errexit=True))

    assert resolved.parent == rel.resolve() / "tmp" / "kaji" / _ISSUE
    assert resolved.name.startswith("manual-")
    assert not (repo.main / "tmp").exists()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", _INVALID_BRANCHES)
def test_manual_fails_on_invalid_default_branch(
    repo: _Repo, branch: str, terminator_trap: _TerminatorTrap
) -> None:
    before = _tree(repo.root)

    result = _run(repo, default_branch=branch, errexit=True, trap=terminator_trap)

    assert result.returncode != 0, result.stdout
    assert result.stdout == ""
    assert "invalid default branch name" in result.stderr
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("branch", [_QUOTED_BRANCH, *_INVALID_BRANCHES])
def test_harness_returns_kaji_tmp_dir_without_validating_default_branch(
    repo: _Repo, branch: str, terminator_trap: _TerminatorTrap
) -> None:
    attempt = repo.root / "attempt" / "0001"
    attempt.mkdir(parents=True)

    resolved = _single_line(
        _run(repo, default_branch=branch, kaji_tmp_dir=attempt, errexit=True, trap=terminator_trap)
    )

    assert resolved == attempt.resolve()
    assert not (repo.main / "tmp").exists()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    ("toml_value", "embedded"),
    [
        ("main", "main"),
        (_QUOTED_BRANCH, _QUOTED_BRANCH),
        ("main\\n", ":"),
        *[(value, ":") for value in _CLI_NUL_BRANCHES],
    ],
)
def test_cli_default_branch_follows_substitution_rule(
    outside_project_tmp_path: Path, toml_value: str, embedded: str
) -> None:
    # CLI が付けた末尾 LF を 1 バイトだけ除いた値に置換規則を適用する。生の stdout を渡すと、
    # CLI の LF だけで ":" になり NUL の判定が欠けていても区別できない
    branch = _cli_default_branch(outside_project_tmp_path / "cli-config", toml_value)

    assert _substitute_default_branch("[default_branch]", branch) == embedded
    if embedded != ":":
        _git(outside_project_tmp_path, "check-ref-format", f"refs/heads/{embedded}")
    if b"\x00" in branch:
        # NUL の判定だけで ":" になる（LF・":"・他の制御文字を含まない）
        others = _REPLACED_BYTES - {0x00}
        assert not any(byte in others for byte in branch), branch


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("toml_value", _CLI_NUL_BRANCHES)
def test_manual_fails_on_nul_default_branch_from_config(
    repo: _Repo, toml_value: str, tmp_path: Path, terminator_trap: _TerminatorTrap
) -> None:
    # シェルは NUL を保持できず、NUL を落とした "main" は実在する checkout を選んでしまう
    branch = _cli_default_branch(tmp_path / "cli-config", toml_value)
    assert branch.replace(b"\x00", b"") == b"main"
    before = _tree(repo.root)

    result = _run(repo, default_branch=branch, errexit=True, trap=terminator_trap)

    assert result.returncode != 0, result.stdout
    assert result.stdout == ""
    assert "invalid default branch name" in result.stderr
    assert _tree(repo.root) == before
    assert not (repo.main / "tmp").exists()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize("toml_value", _CLI_NUL_BRANCHES)
def test_harness_returns_kaji_tmp_dir_with_nul_default_branch_from_config(
    repo: _Repo, toml_value: str, tmp_path: Path, terminator_trap: _TerminatorTrap
) -> None:
    branch = _cli_default_branch(tmp_path / "cli-config", toml_value)
    attempt = repo.root / "attempt" / "0001"
    attempt.mkdir(parents=True)

    resolved = _single_line(
        _run(repo, default_branch=branch, kaji_tmp_dir=attempt, errexit=True, trap=terminator_trap)
    )

    assert resolved == attempt.resolve()
    assert not (repo.main / "tmp").exists()


@pytest.mark.large
@pytest.mark.large_local
def test_manual_uses_main_checkout_path_with_control_byte(outside_project_tmp_path: Path) -> None:
    # Step 2 と同じく、改行と ' 以外のバイト（0x01 を含む）は受け入れる
    repo = _make_plain_repo(outside_project_tmp_path, "ma\x01in")

    resolved = _single_line(_run(repo))

    assert resolved.parent == repo.main.resolve() / "tmp" / "kaji" / _ISSUE
    assert resolved.is_dir()


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    ("main_name", "reason"),
    [("m\x01a\nb\x02c", "newline"), ("ma'in", "contains '")],
    ids=["newline-with-control-bytes", "single-quote"],
)
def test_manual_rejects_unsafe_main_checkout_path(
    outside_project_tmp_path: Path, main_name: str, reason: str
) -> None:
    repo = _make_plain_repo(outside_project_tmp_path, main_name)
    before = _tree(repo.root)

    result = _run(repo)

    assert result.returncode != 0, result.stdout
    assert result.stdout == ""
    assert reason in result.stderr
    assert _tree(repo.root) == before


@pytest.mark.large
@pytest.mark.large_local
def test_manual_rejects_prunable_main_checkout(repo: _Repo) -> None:
    shutil.rmtree(repo.main)
    assert "prunable" in _git(repo.bare, "worktree", "list", "--porcelain")
    before = _tree(repo.root)

    result = _run(repo)

    assert result.returncode != 0, result.stdout
    assert result.stdout == ""
    assert "prunable" in result.stderr
    assert _tree(repo.root) == before

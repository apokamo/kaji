"""skill の一時ファイル置き場を Issue / attempt ごとに分ける契約を検証する（Issue #548）。

- small: 共通手順 ``_shared/skill-tmp-resolve.md`` の静的構造と、利用側 skill の参照・置換
- medium: ``.claude/skills/**/*.md`` 全件を走査し、``[issue_id]`` を含まない絶対 ``/tmp/`` パスと、
  コマンド中の未引用の ``[skill_tmp_dir]`` を禁止する
- large (large_local): 共通手順のブロックを実 ``sh`` で実行し、空白を含む checkout で解決した値を
  埋め込んだ利用側コマンドが、意図したファイルを読み書きすることを検証する

解決と削除そのものは ``tests/test_issue_tmp_dir.py`` で検証する（Issue #721）。

fixture は ``outside_project_tmp_path`` に作る。workflow 内の ``tmp_path`` は kaji repo 内になり、
fixture 構築に失敗すると subprocess の ``git worktree list`` が実 repo を返しうるため。
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.issue_close_helpers import CONFIG, Checkouts, git_env, make_checkouts
from tests.skill_blocks import install_kaji

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILL_DIR = _REPO_ROOT / ".claude" / "skills"
_RESOLVE_DOC = _SKILL_DIR / "_shared" / "skill-tmp-resolve.md"
_BLOCK_RE = re.compile(r"```(?:bash|sh)\n(# kaji-skill-tmp-resolve\n.*?)\n```", re.DOTALL)
# 直前が行頭・空白・引用符・バッククォート・`(`・`=` の `/tmp/` を絶対パスとみなす。
# `$BASE/tmp/...`、`<main checkout>/tmp/...`、`${TMPDIR:-/tmp}/...` は対象外。
_ABSOLUTE_TMP_RE = re.compile(r"(?<![^\s\"'`(=])/tmp/[^\s\"'`)]*")
_TMP_USERS = [
    "kaji-i-doc-final-check/SKILL.md",
    "kaji-issue-design/SKILL.md",
    "kaji-issue-fix-ready/SKILL.md",
    "_shared/implement-by-type/refactor.md",
]
_ISSUE = "548"
_CONFIG = CONFIG.format(default_branch="main", remote="origin")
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
    assert block.splitlines()[1:] == ["kaji issue tmp-dir [issue_id]"]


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


def _tree(path: Path) -> set[str]:
    """``path`` 配下のファイルの相対パスを返す。"""
    return {str(entry.relative_to(path)) for entry in path.rglob("*") if entry.is_file()}


def _resolve(repo: Checkouts, *, before: str = "", **env: str) -> subprocess.CompletedProcess[str]:
    """共通手順のブロックを、feature worktree で実行する。``before`` は前に置くコマンド。"""
    kaji = install_kaji(repo.root / "bin")
    return subprocess.run(
        ["sh", "-c", before + _resolve_block().replace("[issue_id]", _ISSUE)],
        cwd=repo.feature,
        env={**git_env(), "PATH": f"{kaji.parent}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture()
def spaced_repo(outside_project_tmp_path: Path) -> Checkouts:
    """checkout の絶対パスが空白を含む fixture。"""
    return make_checkouts(
        outside_project_tmp_path / "repo with spaces", files={".kaji/config.toml": _CONFIG}
    )


@pytest.mark.large
@pytest.mark.large_local
def test_resolve_block_works_on_both_routes_and_after_a_cd_line(spaced_repo: Checkouts) -> None:
    attempt = spaced_repo.root / "attempt"
    attempt.mkdir()
    via_harness = _resolve(spaced_repo, KAJI_TMP_DIR=str(attempt))
    assert (via_harness.returncode, via_harness.stdout) == (0, f"{attempt}\n")
    # 旧版の kaji-issue-close は、このブロックの前に cd の行を置いて実行する
    manual = _resolve(spaced_repo, before=f"cd -- '{spaced_repo.main}' || exit 1\n")
    assert manual.returncode == 0, manual.stderr
    assert Path(manual.stdout.strip()).parent == spaced_repo.main / "tmp/kaji" / _ISSUE


@pytest.mark.large
@pytest.mark.large_local
def test_resolve_block_uses_the_configured_default_branch(outside_project_tmp_path: Path) -> None:
    """既定の branch が ``main`` でない repository でも、手動起動でその checkout に作る。"""
    repo = make_checkouts(
        outside_project_tmp_path / "repo",
        main_name="trunk",
        default_branch="trunk",
        files={".kaji/config.toml": CONFIG.format(default_branch="trunk", remote="origin")},
    )
    manual = _resolve(repo)
    assert manual.returncode == 0, manual.stderr
    [line] = manual.stdout.splitlines()
    assert Path(line).parent == repo.main / "tmp/kaji" / _ISSUE
    assert Path(line).name.startswith("manual-")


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
    "rel", ["kaji-i-doc-final-check/SKILL.md", "kaji-issue-fix-ready/SKILL.md"]
)
def test_issue_body_commands_use_resolved_dir_with_spaces(spaced_repo: Checkouts, rel: str) -> None:
    """空白を含む checkout で、解決した値を埋め込んだ本文の取得・編集が意図したファイルを使う。"""
    tmp_dir = Path(_resolve(spaced_repo).stdout.strip())
    assert " " in str(tmp_dir)
    before = _tree(spaced_repo.root)
    edited, args = spaced_repo.root / "edited.md", spaced_repo.root / "args.txt"
    script = (
        _issue_body_block(rel)
        .replace("[issue_id]", _ISSUE)
        .replace("[skill_tmp_dir]", str(tmp_dir))
    )

    proc = subprocess.run(
        ["bash", "-c", _KAJI_STUB + script],
        cwd=spaced_repo.feature,
        env={**git_env(), "KAJI_TEST_EDITED": str(edited), "KAJI_TEST_ARGS": str(args)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    assert (tmp_dir / "issue-body.md").read_text(encoding="utf-8") == "issue body\n"
    assert edited.read_text(encoding="utf-8") == "issue body\n"
    assert args.read_text(encoding="utf-8").splitlines()[-1] == f"{tmp_dir}/issue-body.md"
    created = _tree(spaced_repo.root) - before
    tmp_rel = str(tmp_dir.relative_to(spaced_repo.root))
    assert created == {f"{tmp_rel}/issue-body.md", "edited.md", "args.txt"}

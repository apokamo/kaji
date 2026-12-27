"""設計とコードの指摘に対応する 2 つの skill の取り決めを検証する（Issue #789）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語か、
書かれているコマンドの実行結果で照合する（ファイル I/O と git を使うため medium）。

- 指摘への対応の条件（反論、``ABORT``、commit しない場合、gate の失敗）が残っていること
- 手順が、共通の規約と、先に整理した skill に合っていること
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from kaji_harness.commands.issue import _read_verdicts_parser
from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_FIX_DESIGN = "kaji-issue-fix-design"
_FIX_CODE = "kaji-issue-fix-code"
_FIX_SKILLS = (_FIX_DESIGN, _FIX_CODE)


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。"""
    start = text.index(begin)
    return text[start : text.index(end, start + len(begin))]


def _step(name: str, number: int) -> str:
    return _section(_skill(name), f"### Step {number}: ", "\n## " if number == 5 else "\n### Step ")


def _flat(text: str) -> str:
    return " ".join(text.split())


# ============================================================
# 維持: 指摘への対応の条件
# ============================================================


@pytest.mark.parametrize("name", _FIX_SKILLS)
def test_rebuttals_follow_the_shared_rules(name: str) -> None:
    items = [_flat(item) for item in re.split(r"^- ", _step(name, 2), flags=re.MULTILINE)]
    assert "_shared/rebuttal.md" in _step(name, 2)
    assert any("§ 2" in item and "Rebut" in item for item in items)
    assert any("§ 3" in item and "What to write in a `Rebuttal` row" in item for item in items)
    human = next(item for item in items if re.search(r"needs? a human decision", item))
    assert "one-way door" in human and "`ABORT`" in human


@pytest.mark.parametrize("name", _FIX_SKILLS)
def test_rebutted_rows_change_nothing(name: str) -> None:
    fix = _flat(_step(name, 3))
    assert "only for `Agree` rows" in fix
    assert re.search(r"Do not (fix|change anything for) `Rebuttal` rows", fix)
    commit = _flat(_step(name, 4))
    assert re.search(r"every row is `Rebuttal`[^.]*, do not create a commit", commit)


def test_fix_code_fails_the_gate_without_a_usable_comparison() -> None:
    gate = _flat(_step(_FIX_CODE, 3))
    assert "do not commit until all criteria are met" in gate
    assert "must report 0 regressions" in gate
    assert re.search(
        r"(stale or missing|missing or stale) baseline is a fail(ure|ed gate), not a pass", gate
    )
    assert "docs/dev/baseline-check.md" in gate


@pytest.mark.parametrize(
    ("verify", "fix"),
    [("kaji-issue-verify-design", _FIX_DESIGN), ("kaji-issue-verify-code", _FIX_CODE)],
)
def test_verify_skills_name_the_heading_of_the_fix_report(verify: str, fix: str) -> None:
    headings = re.findall(r'fix report \("([^"]+)"\)', _skill(verify))
    assert headings
    for heading in headings:
        assert f"\n# {heading}\n" in _step(fix, 5)


# ============================================================
# 整理: 共通の規約と、先に整理した skill との一致
# ============================================================


@pytest.mark.parametrize(
    "name", (*_FIX_SKILLS, "kaji-issue-verify-design", "kaji-issue-verify-code")
)
def test_worktree_is_resolved_only_in_a_manual_run(name: str) -> None:
    item = _flat(_section(_step(name, 1), "1. ", "\n2. "))
    given, _, manual = item.partition("In a manual run")
    assert "`[worktree_dir]` from the context variables" in given
    assert "worktree-resolve.md" not in given
    assert "worktree-resolve.md" in manual
    assert "`ABORT`" in manual and "/kaji-issue-start" in manual


def test_fix_design_separates_sources_from_missing_decisions() -> None:
    section = _section(_step(_FIX_DESIGN, 2), "#### When a finding asks for a source", "\n#### ")
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("| ")
    ]
    actions = {row[0]: row[1] for row in rows}
    primary = actions["A primary source"]
    decision = actions["The source of a human decision"]
    missing = actions["A human decision that you cannot find"]

    # 読めない出典の扱いと、出典の書き方は、正本の実在する見出しを指す
    rule = "Accessibility rule for primary sources"
    assert rule in primary and "`kaji-issue-design`" in primary
    assert f"\n### {rule}\n" in _skill("kaji-issue-design")
    record = "Provenance record format"
    assert record in decision and "_shared/critical-decision-checklist.md" in decision
    checklist = (_SKILLS / "_shared" / "critical-decision-checklist.md").read_text(encoding="utf-8")
    assert f"\n## {record}\n" in checklist
    # 正本の表の写しを置かない
    assert "Public URL" not in section

    # 見つからない決定は、変えられるものだけを仮定にし、それ以外は止める
    assert "Do not write it as a human decision" in missing
    assumption, _, stop = missing.partition("AI assumption")
    assert "changed later" in assumption
    assert "where later steps check it" in stop
    abort = stop[stop.index("where later steps check it") :]
    assert "hard to change later" in abort and "cannot tell" in abort
    assert "contradict" in abort and "`ABORT`" in abort


def test_fix_code_points_to_the_baseline_rules_without_copying_them() -> None:
    gate = _step(_FIX_CODE, 3)
    assert "_shared/project-procedures.md#baseline-artifact" in gate
    for status in ("`clean`", "`not_applicable`"):
        assert status not in _skill(_FIX_CODE), status
    # 記録がないだけでは「baseline の工程がない workflow」とみなさない
    assert re.search(r"without a baseline step only when you can confirm", _flat(gate))


def test_fix_code_stops_before_editing_a_file_with_unrelated_changes() -> None:
    step = _step(_FIX_CODE, 3)
    check, separator, _ = step.partition("**Fix the code**")
    assert separator
    assert "git -C [worktree_dir] status" in check
    row = next(line for line in check.splitlines() if "a file you are going to fix" in line)
    condition, action = row.strip().strip("|").split("|")
    assert "cannot tell" in condition
    assert "before changing" in action
    assert "do not commit" in action and "`ABORT`" in action
    assert _skill(_FIX_CODE).index("git -C [worktree_dir] status") < _skill(_FIX_CODE).index(
        "commit -m"
    )


def _git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(
        ["git", *identity, *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def _fix_code_command(step: int, word: str) -> str:
    """fix-code の Step にある、``word`` を含むコマンドブロックを返す。"""
    blocks = [block for block in extract_shell_blocks(_step(_FIX_CODE, step)) if word in block]
    assert len(blocks) == 1, blocks
    return blocks[0]


def _run(command: str, repo: Path, **placeholders: str) -> str:
    values = {"[worktree_dir]": str(repo), "[issue_ref]": "#42", **placeholders}
    for placeholder, value in values.items():
        command = command.replace(placeholder, value)
    identity = {
        f"GIT_{role}_{key}": value
        for role in ("AUTHOR", "COMMITTER")
        for key, value in (("NAME", "t"), ("EMAIL", "t@example.com"))
    }
    result = subprocess.run(
        ["bash", "-c", command],
        cwd=repo,
        env={**os.environ, **identity},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture
def dirty_repo(tmp_path: Path) -> Path:
    """stage 済み・stage していない・未追跡の変更が 1 つずつある git repo。"""
    for name in ("fix.txt", "removed.txt", "old.txt", "staged.txt", "unstaged.txt"):
        (tmp_path / name).write_text(f"{name}\n", encoding="utf-8")
    _git(tmp_path, "init")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    for name in ("staged.txt", "unstaged.txt", "untracked.txt"):
        (tmp_path / name).write_text("user's change\n", encoding="utf-8")
    _git(tmp_path, "add", "staged.txt")
    return tmp_path


_USER_CHANGES = ["M  staged.txt", " M unstaged.txt", "?? untracked.txt"]


def _status(repo: Path) -> list[str]:
    return _git(repo, "status", "--porcelain", "--untracked-files=all").splitlines()


def test_fix_code_check_lists_every_kind_of_existing_change(dirty_repo: Path) -> None:
    (dirty_repo / "new_dir").mkdir()
    (dirty_repo / "new_dir" / "inside.txt").write_text("x\n", encoding="utf-8")
    before = _status(dirty_repo)
    listed = _run(_fix_code_command(3, "git -C"), dirty_repo).splitlines()
    # 未追跡のディレクトリも、直すファイルと照合できるようにファイル単位で出る
    assert sorted(listed) == sorted([*_USER_CHANGES, "?? new_dir/inside.txt"])
    assert _status(dirty_repo) == before


def test_fix_code_commits_only_the_files_of_the_fix(dirty_repo: Path) -> None:
    (dirty_repo / "fix.txt").write_text("fixed\n", encoding="utf-8")
    (dirty_repo / "added.txt").write_text("added\n", encoding="utf-8")
    (dirty_repo / "removed.txt").unlink()
    (dirty_repo / "old.txt").rename(dirty_repo / "new.txt")
    files = ["fix.txt", "added.txt", "removed.txt", "old.txt", "new.txt"]

    command = _fix_code_command(4, "commit -m")
    _run(command, dirty_repo, **{"<fix-files>": shlex.join(files)})

    committed = _git(dirty_repo, "show", "--no-renames", "--name-only", "--format=", "HEAD")
    assert sorted(committed.split()) == sorted(files)
    assert sorted(_status(dirty_repo)) == sorted(_USER_CHANGES)
    assert _git(dirty_repo, "show", ":staged.txt") == "user's change\n"
    assert (dirty_repo / "unstaged.txt").read_text(encoding="utf-8") == "user's change\n"


def test_fix_code_commit_takes_file_names_literally(tmp_path: Path) -> None:
    """git のパターンに見える名前を直しても、一致する別ファイルの部分ステージを変えない。"""
    changed, removed, added = "[id].tsx", "[old].tsx", "[new] page.tsx"
    others = ("i.tsx", "o.tsx")
    for name in (changed, removed, *others):
        (tmp_path / name).write_text("initial\n", encoding="utf-8")
    _git(tmp_path, "init")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    for content in ("staged\n", "worktree\n"):
        for name in others:
            (tmp_path / name).write_text(content, encoding="utf-8")
        if content == "staged\n":
            _git(tmp_path, "add", *others)
    for name in (changed, added):
        (tmp_path / name).write_text("fixed\n", encoding="utf-8")
    (tmp_path / removed).unlink()
    files = [changed, removed, added]

    command = _fix_code_command(4, "commit -m")
    _run(command, tmp_path, **{"<fix-files>": shlex.join(files)})

    committed = _git(tmp_path, "show", "--no-renames", "--name-only", "--format=", "-z", "HEAD")
    assert sorted(filter(None, committed.split("\0"))) == sorted(files)
    assert _status(tmp_path) == [f"MM {name}" for name in others]
    for name in others:
        assert _git(tmp_path, "show", f":{name}") == "staged\n"
        assert (tmp_path / name).read_text(encoding="utf-8") == "worktree\n"
    # 引用しないと、git に渡る前にシェルが別ファイルの名前へ展開する
    assert "Quote each path" in _flat(_step(_FIX_CODE, 4))


@pytest.mark.parametrize(
    ("name", "heading"),
    [
        ("skill-authoring.md", "### Getting review results in fix skills"),
        ("skill-authoring.ja.md", "### fix スキルのレビュー結果取得"),
    ],
)
def test_skill_authoring_shows_the_call_of_the_fix_skills(name: str, heading: str) -> None:
    text = (_ROOT / "docs" / "dev" / name).read_text(encoding="utf-8")
    # 例のコードブロックの中にも見出しがあるので、次の「## 」の節までを見る
    section = _section(text, heading, "\n## ")
    steps = {
        _read_verdicts_parser()
        .parse_args(shlex.split(args.replace("[issue_id]", "1"), comments=True))
        .for_step
        for args in re.findall(r"^\s*kaji issue read-verdicts (.*)$", section, flags=re.MULTILINE)
    }
    assert steps == {"fix-ready", "fix-design", "fix-code"}

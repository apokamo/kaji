"""設計・コード・PR の指摘に対応する 3 つの skill の取り決めを検証する（Issue #789 / #807）。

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
_PR_FIX = "kaji-pr-fix"
_FIX_SKILLS = (_FIX_DESIGN, _FIX_CODE)
#: 修正の commit の手順（``_shared/fix-commit.md``）を使う skill
_COMMIT_SKILLS = (_FIX_CODE, _PR_FIX)
_COMMIT_CHECK = "## 1. Check the changes that are already there"
_COMMIT_GATE = "## 2. Pass condition of the gate"
_COMMIT_FILES = "## 3. Commit only the files of the fix"


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。"""
    start = text.index(begin)
    return text[start : text.index(end, start + len(begin))]


def _step(name: str, number: int) -> str:
    return _section(_skill(name), f"### Step {number}: ", "\n## " if number == 5 else "\n### Step ")


def _commit_rules(heading: str) -> str:
    """修正の commit の手順の正本から、``heading`` の節を返す。"""
    text = (_SKILLS / "_shared" / "fix-commit.md").read_text(encoding="utf-8")
    return _section(f"{text}\n## ", heading, "\n## ")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _rows(text: str) -> list[list[str]]:
    """``text`` にある表の行を、見出しと区切りの行を除いて返す。"""
    lines = [line.strip() for line in text.splitlines()]
    cells = [
        [cell.strip() for cell in line.strip("|").split(" | ")]
        for line in lines
        if re.fullmatch(r"\| .* \|", line)
    ]
    return cells[1:]


# ============================================================
# 維持: 指摘への対応の条件
# ============================================================


@pytest.mark.parametrize("name", (*_FIX_SKILLS, _PR_FIX))
def test_rebuttals_follow_the_shared_rules(name: str) -> None:
    items = [_flat(item) for item in re.split(r"^- ", _step(name, 2), flags=re.MULTILINE)]
    assert "_shared/rebuttal.md" in _step(name, 2)
    assert any("§ 2" in item and "Rebut" in item for item in items)
    assert any("§ 3" in item and "What to write in a `Rebuttal` row" in item for item in items)
    human = next(item for item in items if re.search(r"needs? a human decision", item))
    assert "one-way door" in human and "`ABORT`" in human


@pytest.mark.parametrize("name", (*_FIX_SKILLS, _PR_FIX))
def test_rebutted_rows_change_nothing(name: str) -> None:
    fix = _flat(_step(name, 3))
    assert "only for `Agree` rows" in fix
    assert re.search(r"Do not (fix|change anything for) `Rebuttal` rows", fix)
    commit = _flat(_step(name, 4))
    assert re.search(r"every row is `Rebuttal`[^.]*, do not create a commit", commit)


def test_gate_fails_without_a_usable_comparison() -> None:
    gate = _flat(_commit_rules(_COMMIT_GATE))
    assert re.search(r"do not commit until all criteria are met", gate, re.IGNORECASE)
    assert "must report 0 regressions" in gate
    assert "missing or stale baseline is a failed gate, not a pass" in gate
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


@pytest.mark.parametrize("name", _COMMIT_SKILLS)
def test_fix_skills_point_to_the_commit_rules_without_copying_them(name: str) -> None:
    fix, commit = _step(name, 3), _step(name, 4)
    link = "_shared/fix-commit.md#"
    check, separator, rest = fix.partition("**Fix the code**")
    assert separator
    # 始める前の変更の確認は、修正の前にある
    assert f"{link}1-check-the-changes-that-are-already-there" in check
    assert f"{link}2-pass-condition-of-the-gate" in rest
    assert f"{link}3-commit-only-the-files-of-the-fix" in commit
    for heading in (_COMMIT_CHECK, _COMMIT_GATE, _COMMIT_FILES):
        assert _commit_rules(heading)
    for copied in ("--porcelain", "--literal-pathspecs", "git add", "0 regressions", "stale"):
        assert copied not in _skill(name), copied


def test_commit_rules_point_to_the_baseline_rules_without_copying_them() -> None:
    gate = _commit_rules(_COMMIT_GATE)
    assert "project-procedures.md#baseline-artifact" in gate
    for status in ("`clean`", "`not_applicable`"):
        assert status not in gate, status
    # 記録がないだけでは「baseline の工程がない workflow」とみなさない
    assert re.search(r"without a baseline step only when you can confirm", _flat(gate))


def test_fix_stops_before_editing_a_file_with_unrelated_changes() -> None:
    check = _commit_rules(_COMMIT_CHECK)
    assert "git -C [worktree_dir] status" in check
    condition, action = next(row for row in _rows(check) if "a file you are going to fix" in row[0])
    assert "cannot tell" in condition
    assert "before changing" in action
    assert "do not commit" in action and "`ABORT`" in action


def _git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(
        ["git", *identity, *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def _commit_rules_command(heading: str) -> str:
    """修正の commit の手順の節にある、ただ 1 つのコマンドブロックを返す。"""
    blocks = extract_shell_blocks(_commit_rules(heading))
    assert len(blocks) == 1, blocks
    return blocks[0]


def _commit_message(name: str) -> str:
    """skill が commit の手順に渡す文を返す。"""
    messages = re.findall(r"`(fix: [^`]+)`", _step(name, 4))
    assert len(messages) == 1, messages
    return str(messages[0])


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


def test_check_lists_every_kind_of_existing_change(dirty_repo: Path) -> None:
    (dirty_repo / "new_dir").mkdir()
    (dirty_repo / "new_dir" / "inside.txt").write_text("x\n", encoding="utf-8")
    before = _status(dirty_repo)
    listed = _run(_commit_rules_command(_COMMIT_CHECK), dirty_repo).splitlines()
    # 未追跡のディレクトリも、直すファイルと照合できるようにファイル単位で出る
    assert sorted(listed) == sorted([*_USER_CHANGES, "?? new_dir/inside.txt"])
    assert _status(dirty_repo) == before


@pytest.mark.parametrize("name", _COMMIT_SKILLS)
def test_commits_only_the_files_of_the_fix(name: str, dirty_repo: Path) -> None:
    (dirty_repo / "fix.txt").write_text("fixed\n", encoding="utf-8")
    (dirty_repo / "added.txt").write_text("added\n", encoding="utf-8")
    (dirty_repo / "removed.txt").unlink()
    (dirty_repo / "old.txt").rename(dirty_repo / "new.txt")
    files = ["fix.txt", "added.txt", "removed.txt", "old.txt", "new.txt"]

    # 文の中の [issue_ref] も置き換わるように、commit の文を先に入れる
    command = _commit_rules_command(_COMMIT_FILES).replace("<message>", _commit_message(name))
    _run(command, dirty_repo, **{"<fix-files>": shlex.join(files)})
    subject = _git(dirty_repo, "log", "-1", "--format=%s").strip()
    assert subject.startswith("fix: address ") and subject.endswith("review feedback for #42")

    committed = _git(dirty_repo, "show", "--no-renames", "--name-only", "--format=", "HEAD")
    assert sorted(committed.split()) == sorted(files)
    assert sorted(_status(dirty_repo)) == sorted(_USER_CHANGES)
    assert _git(dirty_repo, "show", ":staged.txt") == "user's change\n"
    assert (dirty_repo / "unstaged.txt").read_text(encoding="utf-8") == "user's change\n"


def test_commit_takes_file_names_literally(tmp_path: Path) -> None:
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

    command = _commit_rules_command(_COMMIT_FILES)
    _run(command, tmp_path, **{"<fix-files>": shlex.join(files)})

    committed = _git(tmp_path, "show", "--no-renames", "--name-only", "--format=", "-z", "HEAD")
    assert sorted(filter(None, committed.split("\0"))) == sorted(files)
    assert _status(tmp_path) == [f"MM {name}" for name in others]
    for name in others:
        assert _git(tmp_path, "show", f":{name}") == "staged\n"
        assert (tmp_path / name).read_text(encoding="utf-8") == "worktree\n"
    # 引用しないと、git に渡る前にシェルが別ファイルの名前へ展開する
    assert "Quote each path" in _flat(_commit_rules(_COMMIT_FILES))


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


# ============================================================
# 整理: pr-fix の入力と ABORT
# ============================================================


def _pr_fix_item(title: str) -> str:
    """pr-fix の Step 1 から、太字の ``title`` で始まる番号の項目を返す。"""
    step = _step(_PR_FIX, 1)
    items = re.split(r"^\d+\. ", step, flags=re.MULTILINE)
    return next(item for item in items if item.startswith(f"**{title}**"))


def test_pr_fix_uses_the_manual_rules_only_in_a_manual_run() -> None:
    """再開で差し戻し元を特定できないとき、手で始めたときの決め方で代えない。"""
    rows = _rows(_pr_fix_item("Find the step that sent the PR back"))
    manual = [condition for condition, action in rows if "manual run" in action]
    assert len(manual) == 1
    assert "no `verdict_path`" in manual[0]

    resumed = next(action for condition, action in rows if condition.startswith("`none`"))
    assert "previous run" in resumed
    abort = resumed[resumed.index("`ABORT`") :]
    for reason in ("`other`", "no earlier run", "cannot be read", "after its `ended`"):
        assert reason in abort, reason

    unreadable = next(action for condition, action in rows if "`run.log`" in condition)
    assert unreadable.startswith("`ABORT`")


def test_pr_fix_input_depends_on_the_step_that_sent_the_pr_back() -> None:
    inputs = dict(_rows(_pr_fix_item("Choose the input")))
    poll = inputs["`review-poll`"]
    assert "Codex review of the current head" in poll and "`ABORT`" in poll
    result = inputs["`review`, `pr-verify`"]
    assert "Remaining items" in result and "between `started` and `ended`" in result
    other = next(action for step, action in inputs.items() if "another name" in step)
    assert "`codex-review-state:`" in other and "between `started` and `ended`" in other
    manual = inputs["A manual run"]
    assert manual.index("latest Changes Requested") < manual.index("Codex review")
    # 閉じた指摘を、もう一度入力にしない
    assert re.search(r"`ABORT` if [^.]*Approve", manual)


def test_pr_fix_never_replaces_the_chosen_input() -> None:
    item = _pr_fix_item("Choose the input")
    rules = [_flat(rule) for rule in re.split(r"^ *- ", item, flags=re.MULTILINE)[1:]]
    codex = next(rule for rule in rules if "`199175422`" in rule)
    assert "`commit_id`" in codex and "not by its state" in codex
    latest = next(rule for rule in rules if "`submitted_at`" in rule)
    assert "manual run" in latest and "largest `id`" in latest
    only = next(rule for rule in rules if "earlier version" in rule)
    assert "another person" in only and "`COMMENTED`" in only
    stop = next(rule for rule in rules if "fetch fails" in rule)
    assert "`ABORT`" in stop and "not the same as no candidate" in stop


def test_pr_fix_maps_a_review_without_remaining_items_by_review_id() -> None:
    mapping = _flat(_pr_fix_item("Map a review that has no Remaining items"))
    assert "`pull_request_review_id`" in mapping and "`in_reply_to_id` is null" in mapping
    assert re.search(r"Do not tie them by [^.]*time", mapping)
    assert "ascending `id`" in mapping and "one row" in mapping
    assert '"Input mapping"' in mapping
    assert "Input mapping" in _skill(_PR_FIX).split("#### 5.2", 1)[1]


def test_pr_fix_pushes_the_fix_without_rewriting_the_history() -> None:
    step = _step(_PR_FIX, 4)
    assert "do not rewrite the history" in _flat(step)
    assert step.index("fix-commit.md#3") < step.index("git push [git_remote]")
    assert "--force" not in step


def test_pr_fix_lists_every_reason_for_abort() -> None:
    text = _skill(_PR_FIX)
    rows = _rows(text[text.index("### Status selection criteria") :])
    aborts = [condition for status, condition in rows if status == "ABORT"]
    for reason in (
        "provider",
        "input cannot be identified",
        "human decision",
        "not of this fix",
        "`test` / `commit`",
        "Cannot fix",
    ):
        assert sum(reason in condition for condition in aborts) == 1, reason
    assert len(aborts) == 6
    assert "critical-decision-checklist.md" in text[text.index("### Status selection criteria") :]

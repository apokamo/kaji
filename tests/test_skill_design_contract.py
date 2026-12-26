"""設計書を扱う skill の取り決めを検証する（Issue #745、#751、#763、#778、#779）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語で照合する
（ファイル I/O のため medium）。

- 既存の設計書を上書きしないための Step 1.6 の分岐と、設計書を探す場所・書く場所の一致
- 「長時間 acceptance の配置」の節を、該当する検証があるときだけ求めること
- 設計書を扱う skill が、``[paths] design_dir`` で設定した場所を見ること
- 出典の不足や人の決定からの逸脱があっても、設計のレビューを最後まで行うこと
- 設計のレビューで確かめる内容が残り、名前で指す節が実在すること
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_DESIGN = _SKILLS / "kaji-issue-design" / "SKILL.md"
_REVIEW_DESIGN = _SKILLS / "kaji-issue-review-design" / "SKILL.md"
_VERIFY_DESIGN = _SKILLS / "kaji-issue-verify-design" / "SKILL.md"

_RESERVE_FORMULA = "min(max(300 seconds, 0.1 × T), 0.25 × T)"


def _section(path: Path, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。"""
    text = path.read_text(encoding="utf-8")
    start = text.index(begin)
    return text[start : text.index(end, start + len(begin))]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _branch_rows() -> list[tuple[list[str], str]]:
    """Step 1.6 の分岐の表を、(観測 1〜3 の列, 行うこと) の並びで返す。"""
    section = _section(_DESIGN, "### Step 1.6:", "\n### ")
    rows: list[tuple[list[str], str]] = []
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4:
            rows.append((cells[:3], cells[3]))
    return rows


# ============================================================
# 設計書の上書きを防ぐ分岐
# ============================================================


def test_design_stops_when_send_backs_cannot_be_read() -> None:
    """読み取りの失敗を「差し戻しなし」と扱うと、既存の設計書を初回として上書きする。"""
    actions = [action for cells, action in _branch_rows() if "exit code other than 0" in cells[2]]
    assert len(actions) == 1
    assert "ABORT" in actions[0]
    assert "stderr" in actions[0]


@pytest.mark.parametrize(
    ("observations", "expected"),
    [(["✓", "✓", "✓"], "Step 1.7"), (["✓", "✓", "✗"], "ABORT")],
)
def test_design_branches_on_open_send_back(observations: list[str], expected: str) -> None:
    actions = [action for cells, action in _branch_rows() if cells == observations]
    assert len(actions) == 1
    assert expected in actions[0]


def test_design_restarts_on_new_send_back_without_implementation_commits() -> None:
    """実装の commit の前に戻されたときも、初回として設計書を書き直さない（Issue #763）。"""
    rows = _branch_rows()
    restarts = [
        index
        for index, (cells, action) in enumerate(rows)
        if cells[:2] == ["✓", "✗"] and "Step 1.7" in action
    ]
    assert len(restarts) == 1
    condition = rows[restarts[0]][0][2]
    assert condition.startswith("✓")
    assert "`latest_open_after_pass` is `true`" in condition
    # 最初に合った行を採るため、初回の行より後ろにあると使われない
    first_runs = [i for i, (cells, _) in enumerate(rows) if cells == ["any", "any", "any"]]
    assert first_runs == [len(rows) - 1]
    assert restarts[0] < first_runs[0]
    assert "Step 2" in rows[first_runs[0]][1]


def test_design_commands_use_the_injected_design_path() -> None:
    """探す場所と書く場所がずれると、``design_dir`` を変えた repo で既存の設計書を見落とす。"""
    blocks = extract_shell_blocks(_DESIGN.read_text(encoding="utf-8"))
    assert [block for block in blocks if "draft/design" in block] == []
    commands = "\n".join(blocks)
    assert "[worktree_dir]/[design_dir]/issue-[issue_id]-*.md" in commands
    assert "git add [design_dir]/" in commands


@pytest.mark.parametrize(
    ("later_file", "expected_commits"),
    [
        ("src/app.py", 1),
        ("docs/guide.md", 1),  # 設計書と同じディレクトリの別文書
        ("docs/issue-745-assets/guide.md", 1),  # 名前が似たディレクトリの中の文書
        ("docs/issue-745-test.md", 0),  # 設計書だけの修正
    ],
)
def test_design_detects_later_commits_next_to_the_design_document(
    tmp_path: Path, later_file: str, expected_commits: int
) -> None:
    """設計書以外まで除くと、別文書だけの commit を見落とし、設計書を初回として上書きする。"""

    def git(*args: str) -> None:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *args], cwd=tmp_path, check=True, capture_output=True)

    def commit(name: str, content: str) -> None:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        git("add", name)
        git("commit", "-m", name)

    git("init")
    commit("README.md", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    commit("docs/issue-745-test.md", "design")
    commit(later_file, "later")

    section = _section(_DESIGN, "### Step 1.6:", "\n### ")
    commands = [line for line in section.splitlines() if ":(exclude" in line]
    assert len(commands) == 1
    command = commands[0]
    for placeholder, value in {
        "[worktree_dir]": str(tmp_path),
        "[git_remote]": "origin",
        "[default_branch]": "main",
        "[design_dir]": "docs",
        "[issue_id]": "745",
    }.items():
        command = command.replace(placeholder, value)
    result = subprocess.run(["sh", "-c", command], check=True, capture_output=True, text=True)
    assert len(result.stdout.splitlines()) == expected_commits


# ============================================================
# 長時間 acceptance の配置: 該当するときだけ
# ============================================================


def test_design_asks_for_long_running_acceptance_only_when_it_applies() -> None:
    step = _section(_DESIGN, "### Step 2: ", "\n### Step 2.5")
    template, _, rule = step.partition("\n```\n")
    assert "Placement of long-running acceptance" not in template
    rule = _flat(rule)
    assert "`### Placement of long-running acceptance`" in rule
    assert "only when" in rule
    assert "25%" in rule
    assert _RESERVE_FORMULA in rule


def test_review_design_judges_long_running_acceptance_by_applicability() -> None:
    criteria = _flat(_section(_REVIEW_DESIGN, "4. **Testability", "\n5. **"))
    begin = criteria.index("**Long-running acceptance**")
    item = criteria[begin : criteria.index("**Changes that require new tests", begin)]
    assert "applies" in item and "25%" in item
    # 設計 skill の条件とは範囲が違うため、参照に置き換えると判定が変わる
    for condition in ("nested full workflow", "external agent", "repeated in a fresh environment"):
        assert condition in item
    applies = item[item.index("Something applies") : item.index("Nothing applies")]
    assert "neither (a) nor (b)" in applies
    assert "`RETRY`" in applies
    assert "even when the subsection is missing" in applies
    bounded = applies[applies.index("(a)") : applies.index("(b)")]
    assert "fits within the timeout" in bounded
    assert "`kaji-issue-design` Step 2" in bounded
    nothing = item[item.index("Nothing applies") :]
    assert "not a finding" in nothing


# ============================================================
# 出典の不足や決定からの逸脱: レビューを最後まで行う（Issue #778）
# ============================================================
# ``type:*`` ラベルが 1 つに決まらないときの差し戻しは、この取り決めの対象外（今の動作のまま）。


def _gate_decision() -> list[str]:
    """Step 1.5 の判定順の項目 1〜3 を、番号順に返す。"""
    section = _section(_REVIEW_DESIGN, "#### Order of the Gate Check decision", "\n### Step 2:")
    items = re.split(r"^\d\. ", section.partition("\nFor `ABORT`")[0], flags=re.MULTILINE)[1:]
    assert len(items) == 3
    return [_flat(item) for item in items]


def test_review_design_has_no_report_that_skips_the_review() -> None:
    """``RETRY`` の後に ``review-design`` は再実行されないので、省いたレビューは補われない。"""
    gate = _flat(_section(_REVIEW_DESIGN, "### Step 1.5:", "\n### Step 2:"))
    for phrase in ("early return", "do not enter the main review", "The review ends here"):
        assert phrase not in gate
    blocks = extract_shell_blocks(_REVIEW_DESIGN.read_text(encoding="utf-8"))
    report = _only([block for block in blocks if "kaji issue comment" in block])
    assert "--verdict-status <STATUS>" in report


def test_review_design_notes_fixable_gaps_and_goes_on() -> None:
    fixable = _gate_decision()[2]
    assert "primary sources or provenance is insufficient" in fixable
    assert "overwrites, weakens, or demotes" in fixable
    assert "go on to Step 2" in fixable
    assert "Must Fix" in fixable
    assert "one report of Step 3" in fixable


def test_review_design_aborts_before_the_review_on_undecided_one_way_door() -> None:
    stop = _gate_decision()[1]
    assert "undecided one-way door" in stop
    assert "contradiction between sources of truth" in stop
    assert "do not proceed to the normal review; `ABORT`" in stop


def test_review_design_enters_the_review_unless_aborted() -> None:
    opening = _flat(_section(_REVIEW_DESIGN, "### Step 2:", "\n#### "))
    assert "unless" in opening and "`ABORT`" in opening
    assert "are listed" not in opening
    # 指摘を控えた後に ABORT の条件が見つかったとき
    assert "even when Must Fix items have been noted" in opening


def test_review_design_continues_without_an_accessible_source() -> None:
    section = _flat(
        _section(_REVIEW_DESIGN, "#### When a primary source is missing or cannot", "\n#### ")
    )
    assert "Continue the review" in section
    assert "each design claim that could not be verified" in section
    assert "evidence it needs" in section
    assert "Remaining items" in section


def test_verify_design_checks_that_added_sources_support_the_claim() -> None:
    judge = _section(_VERIFY_DESIGN, "#### 2.1 ", "\n#### ")
    row = next(line for line in judge.splitlines() if "| Added a primary source" in line)
    assert "You opened it" in row
    assert "supports the claim" in row
    assert "cannot be opened or does not support the claim" in row
    assert "`Unresolved / remains`" in row
    rule = "Accessibility rule for primary sources"
    assert f'"{rule}" in `kaji-issue-design`' in row
    assert f"\n### {rule}\n" in _DESIGN.read_text(encoding="utf-8")
    # 指摘が挙げていない主張まで調べない
    assert "only the claims that the finding names" in _flat(judge)


def test_verify_design_scope_stays_on_findings_and_fix() -> None:
    scope = _flat(_section(_VERIFY_DESIGN, "#### 2.2 ", "\n### "))
    included, separator, excluded = scope.partition("not a reason for a send-back:")
    assert separator
    assert re.search(
        r"included in the verdict \(`RETRY`\) only when .* caused by the fix", included
    )
    assert "`Unrelated discovery`" in excluded


# ============================================================
# 設計のレビューで確かめる内容と、節の名前による参照（Issue #779）
# ============================================================


def _headings(text: str) -> list[str]:
    return re.findall(r"^#+ (.+)$", text, flags=re.MULTILINE)


def _test_criterion() -> str:
    return _flat(_section(_REVIEW_DESIGN, "4. **Testability", "\n5. **"))


def test_review_design_sends_back_omitted_tests() -> None:
    """導入先のテスト規約に省略の基準がなくても、差し戻しの条件が効くように skill に残す。"""
    criterion = _test_criterion()
    begin = criterion.index("**Changes that require new tests")
    middle = criterion.index("**Illegitimate reasons for omission**")
    required, illegitimate = criterion[begin:middle], criterion[middle:]
    for change in (
        "domain logic",
        "conditional branches",
        "data conversion",
        "API contracts",
        "recurrence of past incidents",
    ):
        assert change in required
    assert "omits tests, it is Changes Requested" in required
    for reason in ("too long to run", "staging", "no API key", "DB is not running", "Small tests"):
        assert reason in illegitimate
    assert "it is Changes Requested" in illegitimate


def test_review_design_keeps_review_criteria_in_order() -> None:
    criteria = _section(_REVIEW_DESIGN, "#### Review criteria", "\n### ")
    assert re.findall(r"^(\d)\. \*\*([\w ]+)", criteria, flags=re.MULTILINE) == [
        ("1", "Abstraction and separation of responsibilities "),
        ("2", "Interface design "),
        ("3", "Reliability and edge cases "),
        ("4", "Testability "),
        ("5", "Affected documents"),
    ]


@pytest.mark.parametrize("name", ["development_workflow.md", "development_workflow.ja.md"])
def test_development_workflow_points_to_existing_review_design_sections(name: str) -> None:
    """skill の節だけを消して文書の表を直し忘れると、確かめる場所にたどり着けない。"""
    text = (_ROOT / "docs" / "dev" / name).read_text(encoding="utf-8")
    checked = 0
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        for place in re.findall(r"`/kaji-issue-review-design` (Step [^|`]*)", line):
            sections = [
                _section(_REVIEW_DESIGN, f"\n### Step {number}: ", "\n### ")
                for number in re.findall(r"Step (\d+(?:\.\d+)?)", place)
            ]
            assert sections, line
            headings = [heading for section in sections for heading in _headings(section)]
            for named in re.findall(r'"([^"]+)"|「([^」]+)」|\(([^)]+)\)|（([^）]+)）', place):
                assert any("".join(named) in heading for heading in headings), line
                checked += 1
    assert checked > 0


def test_review_design_names_existing_testing_convention_sections() -> None:
    names = re.findall(r'"([^"]+)" section', _test_criterion())
    assert names
    convention = (_ROOT / "docs" / "dev" / "testing-convention.md").read_text(encoding="utf-8")
    assert [name for name in names if name not in _headings(convention)] == []


def test_review_design_checks_key_decisions_once_in_the_gate_check() -> None:
    """``ABORT`` はレビューの前に決めるので、重要判断の確認も Step 1.5 で終える。"""
    check = _gate_decision()[0]
    assert "_shared/critical-decision-checklist.md" in check
    human = check[check.index("**Human decisions**") : check.index("**AI assumptions**")]
    assert "source can be traced" in human
    assert "overwriting or weakening" in human
    assumptions = check[check.index("**AI assumptions**") : check.index("**One-way doors**")]
    assert "basis" in assumptions
    assert "later step checks" in assumptions
    assert "undecided" in check[check.index("**One-way doors**") :]
    review = _section(_REVIEW_DESIGN, "### Step 2:", "\n### ")
    assert [heading for heading in _headings(review) if "decision" in heading.lower()] == []


def test_review_design_separates_optional_and_required_per_type() -> None:
    """任意の項目や条件付きの項目を、不足として差し戻さない。"""
    section = _section(_REVIEW_DESIGN, "#### Get the type and weight", "\n#### ")
    entries = {
        name: _flat(body)
        for name, body in re.findall(
            r"^- \*\*(\w+)\*\*(.*?)(?=^- \*\*|^\n|\Z)", section, flags=re.MULTILINE | re.DOTALL
        )
    }
    assert {"feat", "bug", "refactor", "docs"} <= set(entries)
    assert "alternatives is **optional**" in entries["feat"]
    assert "reproduction test (**required**)" in entries["bug"]
    assert "bridging test only when the existing tests are not enough" in entries["refactor"]


# ============================================================
# 設計書の場所: 設定した ``design_dir`` に従う（Issue #751）
# ============================================================

_SKILLS_READING_DESIGN = [
    "kaji-issue-review-design",
    "kaji-issue-fix-design",
    "kaji-issue-verify-design",
    "kaji-issue-review-code",
    "kaji-i-doc-review",
    "kaji-i-doc-update",
]
_CONFIGURED_DIR = "designs/issues"
_DEFAULT_DIR = "draft/design"


def _skill_text(skill: str) -> str:
    return (_SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")


def _only(commands: list[str]) -> str:
    assert len(commands) == 1, commands
    return commands[0]


def _read_command(skill: str) -> str:
    """設計書を読むコマンドブロックを返す。"""
    blocks = extract_shell_blocks(_skill_text(skill))
    return _only([block for block in blocks if "issue-[issue_id]-*.md" in block])


def _run_skill_command(
    command: str, worktree: Path, design_dir: str, **placeholders: str
) -> subprocess.CompletedProcess[str]:
    """skill のコマンドを、``design_path`` が渡されたときの値に置き換えて実行する。"""
    # 後半を実在するファイル名と変え、設計の後に Issue のタイトルが変わった状態にする
    design_path = PurePosixPath(design_dir) / "issue-42-renamed-title.md"
    values = {
        "[worktree_dir]": str(worktree),
        "[design_dir]": str(design_path.parent),
        "[issue_id]": "42",
        "[issue_ref]": "#42",
        **placeholders,
    }
    for placeholder, value in values.items():
        command = command.replace(placeholder, value)
    return subprocess.run(["bash", "-c", command], cwd=worktree, capture_output=True, text=True)


def _write_design(worktree: Path, design_dir: str, content: str) -> None:
    path = worktree / design_dir / "issue-42-original-title.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _git(worktree: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    result = subprocess.run(
        ["git", *identity, *args], cwd=worktree, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


@pytest.fixture
def configured_repo(tmp_path: Path) -> Path:
    """設定先に設計書、既定の場所に同じ Issue の古い設計書がある git repo。"""
    _write_design(tmp_path, _CONFIGURED_DIR, "current design\n")
    _write_design(tmp_path, _DEFAULT_DIR, "old design\n")
    _git(tmp_path, "init")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "design")
    return tmp_path


@pytest.mark.parametrize("skill", _SKILLS_READING_DESIGN)
def test_skill_reads_the_design_in_the_configured_directory(
    configured_repo: Path, skill: str
) -> None:
    result = _run_skill_command(_read_command(skill), configured_repo, _CONFIGURED_DIR)
    assert (result.returncode, result.stdout) == (0, "current design\n"), result.stderr


@pytest.mark.parametrize("skill", _SKILLS_READING_DESIGN)
def test_skill_reads_the_design_in_the_default_directory(tmp_path: Path, skill: str) -> None:
    _write_design(tmp_path, _DEFAULT_DIR, "default design\n")
    result = _run_skill_command(_read_command(skill), tmp_path, _DEFAULT_DIR)
    assert (result.returncode, result.stdout) == (0, "default design\n"), result.stderr


def test_doc_update_continues_without_a_design_document(tmp_path: Path) -> None:
    command = _read_command("kaji-i-doc-update")
    result = _run_skill_command(command, tmp_path, _CONFIGURED_DIR)
    assert result.returncode == 0, result.stderr
    assert "skipping" in result.stdout


def test_fix_design_stages_the_design_in_the_configured_directory(configured_repo: Path) -> None:
    _write_design(configured_repo, _CONFIGURED_DIR, "fixed design\n")
    blocks = extract_shell_blocks(_skill_text("kaji-issue-fix-design"))
    command = _only([block for block in blocks if "git add" in block])
    stage, separator, _ = command.partition(" && git commit")
    assert separator
    result = _run_skill_command(stage, configured_repo, _CONFIGURED_DIR)
    assert result.returncode == 0, result.stderr
    staged = _git(configured_repo, "diff", "--cached", "--name-only")
    assert staged == f"{_CONFIGURED_DIR}/issue-42-original-title.md"


def test_verify_design_shows_the_fix_in_the_configured_directory(configured_repo: Path) -> None:
    before = _git(configured_repo, "rev-parse", "HEAD")
    _write_design(configured_repo, _CONFIGURED_DIR, "fixed design\n")
    _git(configured_repo, "commit", "-am", "fix design")
    text = _skill_text("kaji-issue-verify-design")
    command = _only(re.findall(r"`(git -C \[worktree_dir\] diff [^`]*)`", text))
    result = _run_skill_command(
        command,
        configured_repo,
        _CONFIGURED_DIR,
        **{"<pre-fix SHA>": before, "<post-fix SHA>": "HEAD"},
    )
    assert result.returncode == 0, result.stderr
    assert "+fixed design" in result.stdout


def test_skills_do_not_hardcode_the_design_directory() -> None:
    """コマンドではない記述も守る。固定の場所は、設定が既定値の kaji 自身では誤りに気づけない。"""
    # 設計書を読まないことを述べるために既定の場所を挙げている
    exempt = _SKILLS / "kaji-issue-small-change-execute" / "SKILL.md"
    documents = sorted(_SKILLS.rglob("*.md"))
    assert exempt in documents
    hardcoded = [
        str(path.relative_to(_SKILLS))
        for path in documents
        if path != exempt and _DEFAULT_DIR in path.read_text(encoding="utf-8")
    ]
    assert hardcoded == []


def test_skills_using_design_dir_say_how_to_resolve_it() -> None:
    """workflow からの起動と手での起動のどちらかの決め方が欠けると、場所が定まらない。"""
    users = {
        path.parent.name: text
        for path in sorted(_SKILLS.glob("*/SKILL.md"))
        if "[design_dir]" in (text := path.read_text(encoding="utf-8"))
    }
    assert set(_SKILLS_READING_DESIGN) <= set(users)
    unresolved = [
        name
        for name, text in users.items()
        if "directory part of `design_path`" not in _flat(text)
        or "output of `kaji config design-dir`" not in _flat(text)
    ]
    assert unresolved == []

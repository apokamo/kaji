"""``kaji-issue-design`` の分岐と、``kaji-issue-review-design`` との取り決めを検証する（Issue #745）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語で照合する
（ファイル I/O のため medium）。

- 既存の設計書を上書きしないための Step 1.6 の分岐と、設計書を探す場所・書く場所の一致
- 「長時間 acceptance の配置」の節を、該当する検証があるときだけ求めること
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_DESIGN = _SKILLS / "kaji-issue-design" / "SKILL.md"
_REVIEW_DESIGN = _SKILLS / "kaji-issue-review-design" / "SKILL.md"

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
    applies = item[item.index("Something applies") : item.index("Nothing applies")]
    assert "neither (a) nor (b)" in applies
    assert "`RETRY`" in applies
    assert "even when the subsection is missing" in applies
    nothing = item[item.index("Nothing applies") :]
    assert "not a finding" in nothing

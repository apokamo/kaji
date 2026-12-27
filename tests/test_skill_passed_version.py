"""合格した版と完了条件を、レビューから PR まで引き渡す skill の取り決めを検証する（Issue #800）。

- 2 つのレビュー skill が marker に metadata を付け、完了条件の未達を残件表の行にすること
- ``kaji-i-pr`` が、経路を過去の判定から決めないこと

``kaji-i-pr`` の結果の表は ``tests/test_issue_create_pr.py`` が、実行するコマンドは
``tests/test_issue_create_pr_large_local.py`` が確かめる。
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    start = text.index(f"\n{heading}")
    level = heading.split(" ")[0]
    end = re.search(rf"^#{{1,{len(level)}}} ", text[start + len(heading) + 1 :], re.MULTILINE)
    return text[start : start + len(heading) + 1 + end.start()] if end else text[start:]


def _flat(text: str) -> str:
    return " ".join(text.split())


# ============================================================
# レビュー skill
# ============================================================


@pytest.mark.parametrize(
    ("name", "step", "keys"),
    [
        ("kaji-issue-review-code", "review-code", ["criteria", "head"]),
        ("kaji-issue-verify-code", "verify-code", ["head"]),
    ],
)
def test_review_records_the_passed_version(name: str, step: str, keys: list[str]) -> None:
    [block] = [
        block for block in extract_shell_blocks(_skill(name)) if f"--verdict-step {step}" in block
    ]
    assert sorted(re.findall(r"--verdict-meta (\w+)=", block)) == keys


@pytest.mark.parametrize(
    ("path", "heading", "condition"),
    [
        ("kaji-issue-review-code/SKILL.md", "### Step 1.5: ", "**Pass"),
        # kaji-issue-verify-code と kaji-pr-verify が使う
        ("_shared/verify-gate.md", "", "## 2. Pass condition"),
    ],
)
def test_the_worktree_is_clean_before_and_after_the_runs(
    path: str, heading: str, condition: str
) -> None:
    """検査中に消えた変更は、終了後の確認だけでは見えない。"""
    text = (_SKILLS / path).read_text(encoding="utf-8")
    section = _flat(_section(text, heading) if heading else text)
    command = "git status --porcelain --untracked-files=normal"
    assert section.index(command) < section.index(condition)
    assert f"both before and after the runs, `{command}` prints nothing" in section


def test_review_code_checks_every_criterion() -> None:
    section = _flat(_section(_skill("kaji-issue-review-code"), "### Step 2.5: "))
    assert "kaji issue criteria [issue_id]" in section
    assert "one row of the Remaining items per condition" in section
    assert "another kind or means does not satisfy it" in section
    after_merge = section[section.index("only after the merge") :]
    assert "`ABORT`" in after_merge and "Do not edit the Issue body" in after_merge
    status = _section(_skill("kaji-issue-review-code"), "### Choosing the status")
    passed = next(line for line in status.splitlines() if line.startswith("| PASS |"))
    assert "every Completion criterion" in passed


def test_review_code_compares_the_documents() -> None:
    text = _skill("kaji-issue-review-code")
    documents = _flat(text[text.index("5. **Documents**") : text.index("### Step 2.5: ")])
    assert '"Affected documents" of the design document' in documents
    assert "contradict the change" in documents
    assert "Do not fix documents here" in documents


def test_verify_code_sends_back_a_known_unmet_criterion() -> None:
    section = _flat(_section(_skill("kaji-issue-verify-code"), "#### 2.2 "))
    rule = section[section.index("- A Completion criterion") : section.index("The following are")]
    assert "relates neither to the findings nor to the fix" in rule
    assert "`Finding N`" in rule and "`Initial`" in rule and "`RETRY`" in rule
    assert "Do not check every criterion again" in rule


# ============================================================
# kaji-i-pr
# ============================================================


def test_pr_route_is_not_decided_from_the_history() -> None:
    section = _section(_skill("kaji-i-pr"), "### Step 1.5: ")
    assert "`pr_requires_code_review`" in section
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("|")
    ][2:]
    assert [row[1] for row in rows] == ["`false`", "`false`", "`true`"]
    assert "type:docs" in rows[0][0] and "dev-small" in rows[1][0]


# ============================================================
# 削除した skill への案内
# ============================================================


def test_no_guidance_to_the_removed_skill_is_left() -> None:
    """利用者への告知（CHANGELOG）と過去の設計書・記録のほかに、案内を残さない。"""
    proc = subprocess.run(
        ["git", "grep", "-lE", "kaji-i-dev-final-check|promote-design"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in (0, 1), proc.stderr
    allowed = ("CHANGELOG.md", "draft/design/", "experiments/", "tests/")
    assert [path for path in proc.stdout.splitlines() if not path.startswith(allowed)] == []

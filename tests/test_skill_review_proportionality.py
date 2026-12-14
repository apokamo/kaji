"""設計・コードのレビューで必須の結果と手段を分ける共有規則（Issue #696）を skill の文言で検証する。

skill は agent 向けの手順書で kaji のコードではないため、正本 ``_shared/review-proportionality.md`` の節・語と、
対象 6 skill からの参照・テンプレートの文言をキー文字列で確かめる（ファイル I/O のため medium）。
``_shared/rebuttal.md`` の既存契約は ``tests/test_skill_rebuttal.py`` が引き続き検査する。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_RULE = _SKILLS / "_shared" / "review-proportionality.md"
_REF = "_shared/review-proportionality.md"
_FILE_NAME = "review-proportionality.md"

REVIEW_SKILLS = ("kaji-issue-review-design", "kaji-issue-review-code")
FIX_SKILLS = ("kaji-issue-fix-design", "kaji-issue-fix-code")
VERIFY_SKILLS = ("kaji-issue-verify-design", "kaji-issue-verify-code")
TARGET_SKILLS = REVIEW_SKILLS + FIX_SKILLS + VERIFY_SKILLS

SECTION_HEADINGS = (
    "## 1. Scope",
    "## 2. Writing a required outcome (review side)",
    "## 3. Scope of an agreed fix (fix side)",
    "## 4. Rejecting the request itself",
    "## 5. Verifying the fix (verify side)",
    "## 6. Examples",
)
OBSERVATION_KINDS = (
    "Regression caused by the fix",
    "Suggestion on the fix",
    "Unrelated discovery",
)
DISPOSITION_HEADER = "| Finding | Disposition | Reason | Evidence |"

# Examples 表の行（先頭セルの書き出し）と、期待判定の列に含まれるべき判定
EXPECTED_EXAMPLES: dict[str, str] = {
    "Alternative fix accepted": "`Fixed`",
    "Rebuttal accepted": "`Rebuttal accepted / finding withdrawn`",
    "Rebuttal rejected": "`Rebuttal rejected / remains`",
    "Same cause not resolved": "`Unresolved / remains`",
    "Simplification suggestion": "`Suggestion on the fix`",
    "Regression": "`Regression N`",
}


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, heading: str, next_prefix: str) -> str:
    begin = text.index(heading)
    end = text.find(next_prefix, begin + len(heading))
    return text[begin : end if end != -1 else len(text)]


def _flat(text: str) -> str:
    """折り返しで行をまたぐ語句を照合できるよう、連続する空白と引用の ``>`` を 1 つの空白にまとめる。"""
    return re.sub(r"\s*\n>?\s*|\s+", " ", text)


def _table_rows(section: str) -> list[list[str]]:
    """Markdown 表の本文行をセルに分けて返す（見出し行と区切り行は除く）。"""
    lines = [line for line in section.splitlines() if line.startswith("| ")]
    body = [line for line in lines[1:] if not re.match(r"^\|[-| ]+\|$", line)]
    return [[cell.strip() for cell in line.strip().strip("|").split(" | ")] for line in body]


@pytest.fixture(scope="module")
def rule() -> str:
    return _RULE.read_text(encoding="utf-8")


# ============================================================
# 正本 _shared/review-proportionality.md
# ============================================================


@pytest.mark.medium
def test_rule_has_six_sections(rule: str) -> None:
    positions = [rule.index(heading) for heading in SECTION_HEADINGS]
    assert positions == sorted(positions)


@pytest.mark.medium
def test_rule_scope_is_limited_to_six_skills_and_keeps_rebuttal(rule: str) -> None:
    section = _flat(_section(rule, "## 1. Scope", "\n## "))
    for name in TARGET_SKILLS:
        assert f"`{name}`" in section, name
    assert "Other reviews, fixes, and verifications do not apply this file" in section
    assert "does not replace [rebuttal.md](rebuttal.md)" in section
    assert "verdict values" in section
    assert "columns of the Remaining items and the Disposition table" in section


@pytest.mark.medium
def test_rule_b1_writes_required_outcome_and_reason(rule: str) -> None:
    section = _flat(_section(rule, "## 2. Writing a required outcome", "\n## "))
    assert "**required outcome**" in section and "**reason**" in section
    assert "only when the governing contract" in section
    assert "one piece of evidence" in section
    assert "do not limit the pass condition" in section
    # 任意の実装例は残件表ではなく本文へ
    assert "Optional implementation examples" in section
    assert "Should Fix" in section and "not in the Remaining items" in section
    # Basis・版・ID・引き継ぎ規則は rebuttal.md のまま
    assert "[rebuttal.md](rebuttal.md) § 1.2" in section
    # review-design の早期 RETRY にも同じ書き方を適用する
    assert "early `RETRY`" in section
    assert "cannot be verified" in section
    assert "generic list of missing items" in section
    # verify の残件の最小修正も未達の結果として書く
    for word in ("`Unresolved / remains`", "`Rebuttal rejected / remains`", "`Partially accepted`"):
        assert word in section, word
    assert "outcome that is not met yet" in section


@pytest.mark.medium
def test_rule_f_keeps_agreed_fix_proportionate(rule: str) -> None:
    section = _flat(_section(rule, "## 3. Scope of an agreed fix", "\n## "))
    for option in ("deletion", "reuse of existing handling", "local fix"):
        assert option in section, option
    for responsibility in ("write target", "persistent state", "dependency", "retries"):
        assert responsibility in section, responsibility
    assert "existing Reason column" in section
    assert "cannot be met without it" in section and "risk that remains" in section
    assert "where the requirement is met after the removal" in section
    assert "Do not list alternatives for every row" in section
    assert "new column" in section
    assert "is `Agree`, not `Rebuttal`" in section


@pytest.mark.medium
def test_rule_condition_4_compares_three_items(rule: str) -> None:
    section = _flat(_section(rule, "## 4. Rejecting the request itself", "\n## "))
    assert "§ 2 and § 3" in section
    for item in (
        "**Benefit**",
        "**Maintenance cost and new failures**",
        "**Remaining risk and its acceptable range**",
    ):
        assert item in section, item
    # 認めない反論
    assert "complexity" in section and "working time" in section
    assert "required protection" in section and "required test" in section
    # 人の判断が必要な場合は停止する（既存規則）
    assert "human decision" in section
    assert "critical-decision-checklist.md" in section


@pytest.mark.medium
def test_rule_rebuttal_keeps_all_four_conditions(rule: str) -> None:
    """要求自体を退ける反論を「結果自体が不要」に限定せず、rebuttal.md §2 の条件 1・2 も使える。"""
    section = _flat(_section(rule, "## 4. Rejecting the request itself", "\n## "))
    assert "the finding needs no change" in section
    assert "Any of the four conditions of [rebuttal.md](rebuttal.md) § 2" in section
    assert "does not require claiming that the required outcome itself is unneeded" in section
    # 必須の保護は必要なまま、既存処理が満たしていれば反論できる（条件 1・2）
    assert "required protection is still needed" in section
    assert "condition 1 or condition 2" in section
    # 別解で実在の問題を解消する場合は Agree のまま
    assert "stays `Agree`" in section
    # 反論を「必要な結果が不要」と主張する場合に限定する書き方へ戻っていない
    assert "claim that the required outcome is not needed" not in section


@pytest.mark.medium
def test_rule_verify_side(rule: str) -> None:
    section = _flat(_section(rule, "## 5. Verifying the fix", "\n## "))
    assert "git diff <pre-fix SHA>..<post-fix SHA>" in section
    assert "different from the example" in section and "`Fixed`" in section
    assert "same cause" in section and "`Unresolved / remains`" in section
    assert "not a new `Regression N`" in section
    assert "simpler option" in section
    for kind in OBSERVATION_KINDS:
        assert f"`{kind}`" in section, kind
    assert "Observations outside the verdict" in section
    assert "not handed to `kaji-i-dev-final-check` as a regression" in section
    # 回帰の扱いは rebuttal.md § 5 のまま
    assert "[rebuttal.md](rebuttal.md) § 5" in section
    assert "`RETRY`" in section and "only records and reports" in section
    assert "line count" in section
    # 条件 4 の反論の独立照合
    assert "evidence, the alternative, and the remaining risk" in section
    # 累積比較は条件付き・省略時は記録・閉じた残件は再開しない
    assert "**Cumulative comparison (conditional)**" in section
    assert "initially reviewed version" in section
    assert "cumulative comparison skipped" in section
    assert "judgment stays based on the current diff" in section
    assert "Closed items are not reopened" in section


@pytest.mark.medium
def test_rule_cumulative_comparison_trigger(rule: str) -> None:
    """累積比較は、入力の Regression 行の Basis から回帰の修正が同じ箇所に次の回帰を生んだと追える場合だけ行う。"""
    section = _flat(_section(rule, "## 5. Verifying the fix", "\n## "))
    begin = section.index("**Cumulative comparison (conditional)**")
    end = section.find(" - ", begin)
    item = section[begin : end if end != -1 else len(section)]
    trigger = item[: item.index("If you can identify")]
    assert "only when the Basis of a `Regression N` row in the input Remaining items" in trigger
    assert "a fix for a regression introduced the next regression in the same place" in trigger
    # 発動条件を外して全件の修正に広げる書き方を許さない
    assert "every fix" not in item


@pytest.mark.medium
def test_rule_examples_cover_expected_results(rule: str) -> None:
    rows = _table_rows(_section(rule, "## 6. Examples", "\n## "))
    assert len(rows) == len(EXPECTED_EXAMPLES)
    for prefix, expected in EXPECTED_EXAMPLES.items():
        matches = [row for row in rows if row[0].startswith(f"{prefix}:")]
        assert len(matches) == 1, prefix
        assert expected in matches[0][-1], (prefix, matches[0][-1])
    simplification = next(row for row in rows if row[0].startswith("Simplification suggestion:"))
    assert "`Fixed`" in simplification[-1]
    assert "not a reason for a send-back" in simplification[-1]


@pytest.mark.medium
def test_rule_condition_4_examples_are_concrete(rule: str) -> None:
    rows = _table_rows(_section(rule, "## 6. Examples", "\n## "))
    accepted = next(row for row in rows if row[0].startswith("Rebuttal accepted:"))
    rejected = next(row for row in rows if row[0].startswith("Rebuttal rejected:"))
    for row in (accepted, rejected):
        assert "condition 4" in row[1]
        for item in ("**Evidence**", "**Alternative**", "**Remaining risk**"):
            assert item in row[1], (row[0], item)
    for item in ("**Benefit**", "**Maintenance cost and new failures**", "**Acceptable because**"):
        assert item in accepted[-1], item
    assert "small" in accepted[-1] and "no side effects" in accepted[-1]
    assert "does not apply when" in accepted[-1]
    assert "not acceptable" in rejected[-1]


@pytest.mark.medium
def test_rule_has_no_issue_numbers_or_unbundled_docs(rule: str) -> None:
    """配布先では Issue 番号が別の Issue を指し、未登録の docs は同梱されない。"""
    assert re.search(r"#\d", rule) is None
    assert "docs/rfc/" not in rule
    mentioned = set(re.findall(r"docs/[\w./-]+\.md", rule))
    assert mentioned <= {"docs/dev/shared_skill_rules.md"}


@pytest.mark.medium
def test_rule_is_referenced_only_by_target_skills() -> None:
    """他の利用先（doc / incident / PR / ready / small-change / final-check など）に影響しない。"""
    referrers = {
        str(path.relative_to(_SKILLS))
        for path in _SKILLS.rglob("*.md")
        if path != _RULE and _FILE_NAME in path.read_text(encoding="utf-8")
    }
    assert referrers == {f"{name}/SKILL.md" for name in TARGET_SKILLS}


# ============================================================
# 対象 6 skill の配線
# ============================================================


@pytest.mark.medium
@pytest.mark.parametrize("name", TARGET_SKILLS)
def test_skill_lists_rule_in_common_rules(name: str) -> None:
    section = _section(_skill(name), "## Common rules", "\n## ")
    assert f"[{_REF}](../{_REF})" in section


@pytest.mark.medium
@pytest.mark.parametrize("name", REVIEW_SKILLS)
def test_review_skill_template_requires_outcome(name: str) -> None:
    text = _skill(name)
    section = _section(text, "## Findings (Must Fix)", "## Staged check of the Completion criteria")
    findings = _section(section, "## Findings (Must Fix)", "## Remaining items")
    assert "Optional implementation examples" in findings
    remaining = _section(section, "## Remaining items", "\n## ")
    assert "| ID | Summary | Basis | Origin |" in remaining
    assert f"{_REF} § 2" in remaining
    row = next(line for line in remaining.splitlines() if line.startswith("| Finding 1 |"))
    assert "required outcome" in row and "reason" in row
    assert "only when the contract specifies it" in row


@pytest.mark.medium
def test_review_design_early_return_names_unverifiable_claim() -> None:
    text = _skill("kaji-issue-review-design")
    start = text.index("#### Primary sources or provenance not listed properly")
    section = text[start : text.index("**The review ends here.", start)]
    assert "## Remaining items" in section
    row = next(line for line in section.splitlines() if line.startswith("| Finding 1 |"))
    assert "cannot be verified" in row and "reason" in row


@pytest.mark.medium
@pytest.mark.parametrize("name", FIX_SKILLS)
def test_fix_skill_step2_applies_rule_without_new_columns(name: str) -> None:
    text = _skill(name)
    step2 = _flat(_section(text, "### Step 2:", "\n### Step 3:"))
    assert f"[{_REF}](../{_REF}) § 3" in step2
    assert "§ 4" in step2
    assert "`Agree`, not a `Rebuttal`" in step2
    headers = [line for line in text.splitlines() if line.startswith("| Finding | Disposition")]
    assert headers and all(line == DISPOSITION_HEADER for line in headers)
    agree_row = next(
        line for line in text.splitlines() if line.startswith("| Finding 1: (summary) |")
    )
    assert "added responsibility" in agree_row


@pytest.mark.medium
def test_fix_code_step3_chooses_smallest_change() -> None:
    step3 = _flat(_section(_skill("kaji-issue-fix-code"), "### Step 3:", "\n### Step 4:"))
    assert "smallest change that meets the required outcome" in step3


@pytest.mark.medium
@pytest.mark.parametrize("name", VERIFY_SKILLS)
def test_verify_skill_step2_applies_rule(name: str) -> None:
    step2 = _flat(_section(_skill(name), "### Step 2:", "\n### Step 3:"))
    assert f"[{_REF}](../{_REF}) § 5" in step2
    assert "same cause" in step2
    assert "Run the Cumulative comparison only under the condition in § 5" in step2
    assert "`Suggestion on the fix`" in step2


@pytest.mark.medium
@pytest.mark.parametrize(
    ("name", "header"),
    (
        ("kaji-issue-verify-design", "| Discovery | Severity | Recommended action |"),
        ("kaji-issue-verify-code", "| ID / discovery | Kind | Basis | Recommended action |"),
    ),
)
def test_verify_skill_observations_separate_kinds(name: str, header: str) -> None:
    text = _skill(name)
    remaining = _section(text, "## Remaining items (for Changes Requested)", "\n## ")
    assert "outcome not met yet" in remaining
    observations = _section(text, "## Observations outside the verdict", "\n## ")
    assert header in observations
    # 列は増やさず、種別は既存の列（verify-code は Kind、verify-design は Discovery の先頭）に書く
    rows = _table_rows(observations)
    assert all(len(row) == header.count(" | ") + 1 for row in rows), rows
    kind_cells = [row[1] if name == "kaji-issue-verify-code" else row[0] for row in rows]
    assert any(cell.startswith("Suggestion on the fix") for cell in kind_cells)
    assert any(cell.startswith("Unrelated discovery") for cell in kind_cells)
    note = _flat(observations)
    assert "not a reason for a send-back" in note
    if name == "kaji-issue-verify-code":
        assert any(cell.startswith("Regression caused by the fix") for cell in kind_cells)
        assert "judges only the `Regression caused by the fix` rows" in note
    else:
        assert not any(cell.startswith("Regression") for cell in kind_cells)
        assert "included in the judgment above" in note

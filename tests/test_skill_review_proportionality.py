"""設計・コードのレビューの共有規則を skill の文言で検証する。

必須の結果と手段の分離（Issue #696）と、``Must Fix`` の定義（Issue #739）を対象とする。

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
_REBUTTAL = _SKILLS / "_shared" / "rebuttal.md"
_REF = "_shared/review-proportionality.md"
_FILE_NAME = "review-proportionality.md"

REVIEW_SKILLS = ("kaji-issue-review-design", "kaji-issue-review-code")
FIX_SKILLS = ("kaji-issue-fix-design", "kaji-issue-fix-code")
VERIFY_SKILLS = ("kaji-issue-verify-design", "kaji-issue-verify-code")
TARGET_SKILLS = REVIEW_SKILLS + FIX_SKILLS + VERIFY_SKILLS

SECTION_HEADINGS = (
    "## 1. Scope",
    "## 2. `Must Fix`: definition and required outcome (review side)",
    "## 3. Scope of an agreed fix (fix side)",
    "## 4. Rejecting the request itself",
    "## 5. Verifying the fix (verify side)",
    "## 6. Examples",
)
OBSERVATION_KINDS = (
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
    section = _flat(_section(rule, "## 2. `Must Fix`", "\n## "))
    assert "**required outcome**" in section and "**reason**" in section
    assert "only when the governing contract" in section
    assert "one piece of evidence" in section
    assert "do not limit the pass condition" in section
    # 任意の実装例は残件表ではなく本文へ
    assert "Optional implementation examples" in section
    assert "Should Fix" in section and "not in the Remaining items" in section
    # Basis・版・ID・引き継ぎ規則は rebuttal.md のまま
    assert "[rebuttal.md](rebuttal.md) § 1.2" in section
    # 出典が足りないときの指摘は、確かめられない主張を名指しする
    assert "cannot be verified" in section
    assert "generic list of missing items" in section
    # verify の残件の最小修正も未達の結果として書く
    for word in ("`Unresolved / remains`", "`Rebuttal rejected / remains`", "`Partially accepted`"):
        assert word in section, word
    assert "outcome that is not met yet" in section


def _must_fix_conditions(rule: str) -> dict[int, str]:
    """§ 2 の番号付きの条件 1〜3 を、番号ごとの本文で返す。"""
    section = _section(rule, "## 2. `Must Fix`", "\n## ")
    listed = section[: section.index("Every other finding is `Should Fix`")]
    items = re.split(r"^(\d)\. ", listed, flags=re.MULTILINE)[1:]
    return {int(n): _flat(body) for n, body in zip(items[::2], items[1::2], strict=True)}


@pytest.mark.medium
def test_must_fix_has_three_conditions(rule: str) -> None:
    conditions = _must_fix_conditions(rule)
    assert sorted(conditions) == [1, 2, 3]
    # 1: 今までどおり差し戻すもの
    for word in (
        "Completion criteria",
        "human decision",
        "required convention",
        "quality gate",
        "lacks a test that the design or the conventions require",
        "implementation cannot start",
    ):
        assert word in conditions[1], word
    # 2: 起こる経路を Basis に書く
    assert "supported use" in conditions[2]
    assert "Write in the Basis whose operation, or input from where, leads to it" in conditions[2]
    # 3: まれでもよい。失うものを Basis に書く
    assert "cannot be undone" in conditions[3] and "safety problem" in conditions[3]
    assert "even rarely" in conditions[3]
    assert "Write in the Basis what is lost or exposed, and how" in conditions[3]


@pytest.mark.medium
def test_finding_outside_definition_stays_as_should_fix(rule: str) -> None:
    section = _flat(_section(rule, "## 2. `Must Fix`", "\n## "))
    assert "Report everything you find, then sort it" in section
    assert "only when at least one of these holds" in section
    assert (
        "Every other finding is `Should Fix`: keep it in the report, but not in the Remaining items "
        "or as a reason for a send-back." in section
    )
    assert "does not make a finding `Must Fix`" in section


@pytest.mark.medium
def test_condition_1_covers_general_requirements_but_needs_a_basis(rule: str) -> None:
    """違反が確認できれば列挙も実害の立証も求めず、対象に入る根拠がない仮説は 2 と 3 で判定する。"""
    section = _flat(_section(rule, "## 2. `Must Fix`", "\n## "))
    assert "Condition 1 needs neither proof of harm nor an input" in section
    assert "a general requirement covers every case in its scope" in section
    assert "It needs a basis that the case is in that scope" in section
    assert "judge by 2 and 3" in section
    assert "only from a detail of the design document" in section


@pytest.mark.medium
def test_direct_send_backs_are_unchanged(rule: str) -> None:
    section = _flat(_section(rule, "## 2. `Must Fix`", "\n## "))
    begin = section.index("Send-backs a skill states directly")
    item = section[begin : section.index("stay as is", begin)]
    for word in ("sources", "provenance", "labels", "tests", "evidence", "failed gates"):
        assert word in item, word


@pytest.mark.medium
def test_rebuttal_accepts_not_a_must_fix_only_in_design_and_code_cycles(rule: str) -> None:
    text = _REBUTTAL.read_text(encoding="utf-8")
    section = _section(text, "## 2. When a rebuttal is allowed", "\n## ")
    # 4 条件の番号は変えない
    assert re.findall(r"^(\d)\. \*\*", section, flags=re.MULTILINE) == ["1", "2", "3", "4"]
    opening = _flat(section[: section.index("1. **Factual error**")])
    assert "only when one of the following four conditions applies or" in opening
    assert "in the design and code review cycles only" in opening
    assert "`Not a Must Fix`" in opening
    last = _flat(section.strip().split("\n\n")[-1])
    assert "In the design and code review cycles (review, fix, verify)" in last
    assert "[review-proportionality.md](review-proportionality.md) § 2 defines `Must Fix`" in last
    assert "Other reviews follow their own skill" in last

    # 書き方（§ 4）と判定（§ 5）
    writing = _flat(_section(rule, "## 4. Rejecting the request itself", "\n## "))
    assert "`Not a Must Fix`" in writing
    assert "why each of the three conditions of § 2 does not apply" in writing
    judging = _flat(_section(rule, "## 5. Verifying the fix", "\n## "))
    begin = judging.index("`Rebuttal` rows that claim `Not a Must Fix`")
    item = judging[begin : judging.index(" - ", begin)]
    assert "yourself" in item and "§ 2" in item
    assert "only when none of the three conditions applies" in item


@pytest.mark.medium
def test_rule_f_keeps_agreed_fix_proportionate(rule: str) -> None:
    section = _flat(_section(rule, "## 3. Scope of an agreed fix", "\n## "))
    # 選ぶ基準は変更の大きさではなく、必要な結果と全体のシンプルさ
    assert "required outcome" in section and "whole simplest" in section
    assert "Do not choose by the size of the change" in section
    assert "contract, safety, and the required tests" in section
    assert "local fix" not in section
    # 責務を足す前に、削除と再利用を確かめる
    assert "Before adding a responsibility" in section
    for option in ("deletion", "reuse of existing handling"):
        assert option in section, option
    # 必要な構造の変更は修正に含め、関係のないリファクタリングは混ぜない
    assert "structural change that the required outcome needs is part of the fix" in section
    assert "Do not mix in refactoring unrelated to it" in section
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
    begin = section.index('"Observations outside the verdict"')
    kinds = section[begin : section.index("When the diff newly introduces", begin)]
    for kind in OBSERVATION_KINDS:
        assert f"`{kind}`" in kinds, kind
    assert "two kinds" in kinds
    assert "`Regression caused by the fix`" not in section
    # 回帰は設計でもコードでも判定に含める（rebuttal.md § 5）
    assert "[rebuttal.md](rebuttal.md) § 5" in section
    assert "`RETRY`" in section
    assert "kaji-i-dev-final-check" not in section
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
    regression = next(row for row in rows if row[0].startswith("Regression:"))
    assert "`RETRY`" in regression[-1]
    assert "outside the verdict" not in regression[-1]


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
    """他の利用先（doc / incident / PR / ready / small-change / final-check など）は直接参照しない。

    共通の ``rebuttal.md`` は、設計・コードのレビューに限って定義の場所を示す。
    """
    referrers = {
        str(path.relative_to(_SKILLS))
        for path in _SKILLS.rglob("*.md")
        if path != _RULE and _FILE_NAME in path.read_text(encoding="utf-8")
    }
    assert referrers == {f"{name}/SKILL.md" for name in TARGET_SKILLS} | {"_shared/rebuttal.md"}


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
@pytest.mark.parametrize("name", REVIEW_SKILLS)
def test_review_skill_sorts_findings_by_definition(name: str) -> None:
    """共通ルール・観点・雛形のどこからも、必須かどうかは § 2 で決める。"""
    text = _skill(name)
    common = _section(text, "## Common rules", "\n## ")
    rule_line = next(line for line in common.splitlines() if f"[{_REF}]" in line)
    assert "definition of `Must Fix`" in rule_line and "§ 2" in rule_line
    step2 = _flat(_section(text, "### Step 2:", "\n### Step 2.5"))
    assert f"[{_REF}](../{_REF}) § 2" in step2
    template = _section(
        text, "## Findings (Must Fix)", "## Staged check of the Completion criteria"
    )
    findings = _section(template, "## Findings (Must Fix)", "## Remaining items")
    assert "condition" in findings and f"{_REF} § 2" in findings
    row = next(line for line in template.splitlines() if line.startswith("| Finding 1 |"))
    basis = row.split(" | ")[2]
    assert "path" in basis and "loss" in basis
    suggestions = template[template.index("(Should Fix)") :]
    assert "every finding that is not a Must Fix" in suggestions
    assert "uncertain" in suggestions
    assert "no Must Fix" in next(line for line in text.splitlines() if "[ ] Approve" in line)


@pytest.mark.medium
def test_review_design_weight_does_not_decide_must_fix() -> None:
    text = _flat(_skill("kaji-issue-review-design"))
    begin = text.index("**Applying the weighting**")
    note = text[begin : text.index("#### Review criteria", begin)]
    assert "where to look closely" in note
    assert "decide CR with a Must Fix" not in text


@pytest.mark.medium
def test_review_code_aspects_are_sorted_by_definition() -> None:
    """type 別の観点の ❌ も含め、共通観点の冒頭で § 2 による振り分けを求める。"""
    text = _skill("kaji-issue-review-code")
    intro = _flat(_section(text, "#### Common aspects", "\n1. **"))
    assert "For every finding, including a ❌ of the type-specific aspects" in intro
    assert f"decide Must / Should by [{_REF}](../{_REF}) § 2" in intro


@pytest.mark.medium
def test_review_code_back_needs_design_must_fix() -> None:
    status = _section(_skill("kaji-issue-review-code"), "### Choosing the status", "\n> ")
    row = next(line for line in status.splitlines() if line.startswith("| BACK |"))
    assert "`Must Fix` in the design" in row


@pytest.mark.medium
@pytest.mark.parametrize("name", FIX_SKILLS)
def test_fix_skill_step2_applies_rule_without_new_columns(name: str) -> None:
    text = _skill(name)
    step2 = _flat(_section(text, "### Step 2:", "\n### Step 3:"))
    # 規則は写さず、どの場面でどの節に従うかを示す
    assert re.search(rf"fix of each `Agree` row [^.]*\[{_REF}\]\(\.\./{_REF}\) § 3", step2)
    assert re.search(rf"reject the request itself, [^.]*\[{_REF}\]\(\.\./{_REF}\) § 4", step2)
    headers = [line for line in text.splitlines() if line.startswith("| Finding | Disposition")]
    assert headers and all(line == DISPOSITION_HEADER for line in headers)
    agree_row = next(
        line for line in text.splitlines() if line.startswith("| Finding 1: (summary) |")
    )
    assert "added responsibility" in agree_row


@pytest.mark.medium
@pytest.mark.parametrize("name", FIX_SKILLS)
def test_fix_skill_leaves_the_choice_of_fix_to_the_rule(name: str) -> None:
    """選び方は § 3 だけに書き、skill は変更の小ささで選ばせず、同じ列挙も繰り返さない。"""
    text = _flat(_skill(name))
    for wording in ("smallest change", "local fix", "reuse of existing handling"):
        assert wording not in text, wording


@pytest.mark.medium
@pytest.mark.parametrize("name", VERIFY_SKILLS)
def test_verify_skill_step2_applies_rule(name: str) -> None:
    """決まりは § 5 にだけ書き、skill はそれを使う場面を示す。"""
    judge = _section(_skill(name), "#### 2.1 ", "\n#### ")
    items = [_flat(item) for item in re.split(r"^- ", judge, flags=re.MULTILINE)[1:]]
    section5 = f"[{_REF}](../{_REF}) § 5"
    agree = next(item for item in items if item.startswith("`Agree` rows"))
    assert section5 in agree
    assert "required outcome" in agree
    assert "differs from the example" in agree and "same cause" in agree
    rebuttal = next(item for item in items if item.startswith("`Rebuttal` rows"))
    assert section5 in rebuttal
    assert "condition 4" in rebuttal and "`Not a Must Fix`" in rebuttal
    cumulative = next(item for item in items if item.startswith("Cumulative comparison"))
    assert "only under the condition" in cumulative and section5 in cumulative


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
    assert not any("Regression" in cell for row in rows for cell in row)
    assert "Regressions caused by the fix are included in the" in note

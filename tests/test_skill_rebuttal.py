"""レビュー指摘への反論の共有の決まり（Issue #591）を skill の文言で検証する。

skill は agent 向けの手順書で kaji のコードではないため、正本 ``_shared/rebuttal.md`` の節・語と、
各 skill からの参照・判定条件・旧語の不在をキー文字列で確かめる（ファイル I/O のため medium）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_REBUTTAL = _SKILLS / "_shared" / "rebuttal.md"
_REF = "_shared/rebuttal.md"

FIX_SKILLS = (
    "kaji-issue-fix-ready",
    "kaji-issue-fix-design",
    "kaji-issue-fix-code",
    "kaji-i-doc-fix",
    "kaji-pr-fix",
    "kaji-incident-fix",
    "kaji-issue-small-change-execute",
)
VERIFY_SKILLS = (
    "kaji-issue-review-ready",
    "kaji-issue-verify-design",
    "kaji-issue-verify-code",
    "kaji-i-doc-verify",
    "kaji-pr-verify",
    "kaji-incident-verify",
    "kaji-issue-small-change-review",
)
FINAL_CHECK_SKILLS = ("kaji-i-dev-final-check", "kaji-i-doc-final-check")
REENTRY_SKILLS = ("kaji-issue-design", "kaji-issue-implement", "kaji-i-doc-update")

RESULT_WORDS = (
    "Fixed",
    "Unresolved / remains",
    "Rebuttal accepted / finding withdrawn",
    "Rebuttal rejected / remains",
    "Partially accepted",
)
OLD_WORDS = ("再反論する", "一部受け入れ", "反論受理", "要再修正", "反論の論理的妥当性")
DEFINITION_HEADINGS = ("When a rebuttal is allowed", "What a rebuttal must contain")

# 方針 2a の表: 修正側が入力にする marker の step id
FIX_INPUT_STEPS: dict[str, tuple[str, ...]] = {
    "kaji-issue-fix-ready": ("step=review-ready",),
    "kaji-issue-fix-design": ("step=review-design", "step=verify-design"),
    "kaji-issue-fix-code": ("step=review-code", "step=verify-code"),
    "kaji-i-doc-fix": ("step=doc-review", "step=doc-verify"),
    "kaji-incident-fix": ("step=review", "step=verify"),
    "kaji-pr-fix": ("Changes Requested",),
    "kaji-issue-small-change-execute": ("review-change", "verify-change"),
}


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _numbered_items(section: str) -> list[str]:
    """番号付きリストの各項目を、折り返した継続行を含めて 1 文字列にまとめて返す。"""
    items: list[str] = []
    for line in section.splitlines():
        if re.match(r"^\d+\. ", line):
            items.append(line)
        elif items and line.startswith("   ") and line.strip():
            items[-1] += line.strip()
        elif not line.strip() and items:
            items.append("")
    return [item for item in items if item]


def _section(text: str, heading: str, next_prefix: str) -> str:
    begin = text.index(heading)
    end = text.find(next_prefix, begin + len(heading))
    return text[begin : end if end != -1 else len(text)]


def _flat(text: str) -> str:
    """折り返しで行をまたぐ語句を照合できるよう、連続する空白を 1 つの空白にまとめる。"""
    return re.sub(r"\s+", " ", text)


@pytest.fixture(scope="module")
def rebuttal() -> str:
    return _REBUTTAL.read_text(encoding="utf-8")


# ============================================================
# 正本 _shared/rebuttal.md
# ============================================================


@pytest.mark.medium
def test_rebuttal_has_six_sections(rebuttal: str) -> None:
    for heading in (
        "## 1. Disposition table",
        "## 2. When a rebuttal is allowed",
        "## 3. What a rebuttal must contain",
        "## 4. Judging a rebuttal",
        "## 5. Regressions from the fix and new findings",
        "## 6. Send-backs from the final check",
    ):
        assert heading in rebuttal, heading


@pytest.mark.medium
def test_rebuttal_defines_terms(rebuttal: str) -> None:
    assert "| Finding | Disposition | Reason | Evidence |" in rebuttal
    for word in RESULT_WORDS:
        assert f"`{word}`" in rebuttal, word
    for condition in (
        "Factual error",
        "Already satisfies the governing contract",
        "Fixing as the finding says would conflict with the governing contract",
        "The cost or side effects of the fix outweigh the benefit",
    ):
        assert condition in rebuttal, condition
    for viewpoint in ("**Logic**", "**Technical**", "**Trade-off**"):
        assert viewpoint in rebuttal, viewpoint
    for item in ("**Evidence**", "**Alternative**", "**Remaining risk**"):
        assert item in rebuttal, item
    assert "Preference or lack of time is not a rebuttal" in rebuttal


@pytest.mark.medium
def test_rebuttal_defines_remaining_table_and_versions(rebuttal: str) -> None:
    assert "| ID | Summary | Basis | Origin |" in rebuttal
    assert "the single latest" in rebuttal
    for item in (
        "pre-fix SHA",
        "post-fix SHA",
        "the text before the change",
        "sha256sum",
        "the comment URL of the Remaining items used as input",
    ):
        assert item in rebuttal, item
    assert "Do not fill in the diff base with `HEAD~1`" in rebuttal


@pytest.mark.medium
def test_rebuttal_defines_child_ids_and_missing_cases(rebuttal: str) -> None:
    assert "`Finding N.1`" in rebuttal
    assert "do not revert to the parent ID" in rebuttal
    assert "The parent ID closes when all its child IDs are closed" in rebuttal
    assert "**Not recorded**" in rebuttal
    assert "**Unreachable**" in rebuttal
    assert "regression check not applicable" in rebuttal


@pytest.mark.medium
def test_rebuttal_has_one_regression_rule_for_every_verifying_side(rebuttal: str) -> None:
    """修正による退行は、確認側のどの skill でも判定に含める。skill ごとの表や例外はない。"""
    section = _section(rebuttal, "## 5. Regressions from the fix and new findings", "\n## ")
    assert not [line for line in section.splitlines() if line.startswith("|")]
    flat = _flat(section)
    assert flat.count("in the verdict (`RETRY`)") == 1
    begin = flat.index("in the verdict (`RETRY`)")
    rule = flat[flat.rindex(". ", 0, begin) : begin]
    assert "verifying side" in rule and "regression" in rule
    # スレッドの数え方の注記だけは残す
    note = flat[begin : flat.index("The following checks")]
    assert "`kaji-pr-verify`" in note and "population for thread aggregation" in note
    assert "kaji-i-dev-final-check" not in flat


@pytest.mark.medium
def test_rebuttal_exempts_verify_code_test_and_gate_failures(rebuttal: str) -> None:
    """合格の条件を満たさないことは「発見」ではなく、判定外に書いて済ませられない。"""
    section = _section(rebuttal, "## 5. Regressions from the fix and new findings", "\n## ")
    listed = section[section.index("The following checks") :]
    items = [_flat(item) for item in re.split(r"^- ", listed, flags=re.MULTILINE)[1:]]
    verify_code = [item for item in items if "`kaji-issue-verify-code`" in item]
    assert len(verify_code) == 1
    assert "tests" in verify_code[0] and "gate" in verify_code[0]
    # 既存の 3 つの確認は残る
    assert sum("verify-change" in item for item in items) == 2
    assert sum("`kaji-issue-review-ready`" in item for item in items) == 1
    opening = _flat(section[: section.index("- **Regression from the fix**")])
    assert "not a finding" in opening


@pytest.mark.medium
def test_rebuttal_verifying_side_output_has_three_sources(rebuttal: str) -> None:
    """元の指摘がすべて閉じても、検査で見つけたものが残件表で修正側に渡る。"""
    section = _section(rebuttal, "### 1.2 Remaining items and handoff", "\n### ")
    begin = section.index("- **Verifying side output**")
    output = _flat(section[begin : section.index("\n\n", begin)])
    for source in ("rows that are not closed", "regressions", "checks listed in § 5"):
        assert source in output, source
    id_row = next(line for line in section.splitlines() if line.startswith("| ID | `Finding N`"))
    assert "checks listed in § 5" in id_row
    fix_code = next(ln for ln in section.splitlines() if ln.startswith("| `kaji-issue-fix-code` |"))
    assert "outside the verdict" not in fix_code


@pytest.mark.medium
def test_rebuttal_final_check_rules(rebuttal: str) -> None:
    section = _section(rebuttal, "## 6. Send-backs from the final check", "\n## ")
    for reason in (
        "Completion criteria not yet met",
        "Previous findings that are not closed",
        "Regressions from the immediately preceding fix",
    ):
        assert reason in section, reason
    assert "reruns final-check itself is not counted" in section
    assert "step=final-check status=BACK" in section


@pytest.mark.medium
def test_rebuttal_head_match_is_scoped_to_immediate_verify(rebuttal: str) -> None:
    """HEAD との一致は修正直後の確認だけに求め、final-check は ancestor と後続変更で判定する。"""
    section = _section(rebuttal, "### 1.3 Versions to verify", "\n### ")
    assert "Verification right after the fix" in section
    assert "a match with HEAD is not required" in section
    assert "git merge-base --is-ancestor <post-fix SHA> HEAD" in section
    assert "git diff <post-fix SHA>..HEAD" in section


# ============================================================
# 各 skill からの参照と手順
# ============================================================


@pytest.mark.medium
@pytest.mark.parametrize("name", FIX_SKILLS + VERIFY_SKILLS + FINAL_CHECK_SKILLS + REENTRY_SKILLS)
def test_skill_references_rebuttal(name: str) -> None:
    assert _REF in _skill(name)


@pytest.mark.medium
@pytest.mark.parametrize("name", FIX_SKILLS)
def test_fix_skill_has_disposition_table_and_input(name: str) -> None:
    text = _skill(name)
    assert "| Finding | Disposition | Reason | Evidence |" in text
    assert "Disposition table" in text
    assert "Input:" in text
    if name == "kaji-issue-fix-ready":
        # Issue 本文が対象のため、版は変更前の文と変更後の文で書く
        assert "text before the change" in text and "text after the change" in text
    else:
        assert "pre-fix" in text and "post-fix" in text
    for step in FIX_INPUT_STEPS[name]:
        assert step in text, (name, step)


@pytest.mark.medium
def test_incident_fix_uses_child_ids() -> None:
    text = _skill("kaji-incident-fix")
    assert "Finding N.1" in text
    assert "一部対応" not in text
    assert "Partially addressed" not in text


INITIAL_REVIEW_SKILLS = (
    "kaji-issue-review-ready",
    "kaji-issue-review-design",
    "kaji-issue-review-code",
    "kaji-i-doc-review",
    "kaji-incident-review",
    "kaji-review",
    "kaji-issue-small-change-review",
)


@pytest.mark.medium
@pytest.mark.parametrize("name", INITIAL_REVIEW_SKILLS)
def test_initial_review_skill_outputs_remaining_table(name: str) -> None:
    """初回レビューの RETRY 報告も残件表を持ち、修正側の入力と揃う（rebuttal.md § 1.2）。"""
    text = _skill(name)
    assert "Remaining items" in text
    assert (
        "| ID | Summary | Basis | Origin |" in text or "`| ID | Summary | Basis | Origin |`" in text
    )


@pytest.mark.medium
def test_pr_fix_maps_external_review_to_finding_ids() -> None:
    text = _skill("kaji-pr-fix")
    assert "Mapping an external review that has no Remaining items" in text
    assert "inline comment" in text
    assert "Input mapping" in text
    # レビュー ID で inline comment の所属を結び付ける（同じレビュアーの複数レビューを区別する）
    assert "pull_request_review_id: .pull_request_review_id" in text
    assert "kaji pr reviews [pr_id] --jq '.[] | {id: .id," in text
    assert "# rebuttal: pr-fix-external-review" in text
    # kaji pr reviews / review-comments は全ページを 1 つの配列にして返す（Issue #597）。
    # 件数による ABORT（1 ページ目が埋まったら止める暫定扱い）は外し、取得失敗（非 0）だけで ABORT する
    assert "fetch all pages and combine them into one array before applying `--jq`" in text
    assert "If the fetch succeeds, proceed with the" in text
    assert "mapping regardless of the count" in text
    for removed in (
        "最初の 1 ページ",
        "first page",
        "length >= 30",
        "FULL_PAGE",
        "abort_full_page",
        "30 件以上",
        "30 or more",
    ):
        assert removed not in text, removed
    assert "sort_by(.submitted_at, .id) | last" in text


@pytest.mark.medium
def test_rebuttal_pr_fix_row_requires_all_pages_without_count_abort() -> None:
    """共有ルール § 1.2 の pr-fix 行も、全ページ取得・取得失敗で ABORT・件数では止めないで pr-fix と一致する。"""
    text = _REBUTTAL.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| `kaji-pr-fix` |"))
    assert "fetch all pages of the reviews and inline comments (`ABORT` if fetching fails)" in row
    for removed in ("1 ページ", "30 件", "first page", "30 items"):
        assert removed not in row, removed


@pytest.mark.medium
def test_pr_fix_replies_only_to_input_inline_ids() -> None:
    """返信先は入力（残件表・外部レビューの対応付け）に結び付いた inline comment ID だけ（一般取得の全件ではない）。"""
    text = _skill("kaji-pr-fix")
    begin = text.index("#### 5.1 Thread replies to inline comments")
    step = text[begin : text.index("#### 5.2", begin)]
    assert "fetched in Step 1" not in step
    assert "REPLY_IDS" in step
    assert "the inline comment ID in the basis" in step
    assert "Do not reply" in step
    # pr-verify の RETRY 後も、閉じていない行の ID が次の返信先になる
    assert "carries the same IDs over" in step
    assert "REPLY_IDS=$(" in text
    assert "it is not the list of reply targets" in text
    rebuttal = _REBUTTAL.read_text(encoding="utf-8")
    assert "**IDs of inline PR findings**" in rebuttal
    verify = _skill("kaji-pr-verify")
    assert "carry over the inline comment ID" in verify


@pytest.mark.medium
@pytest.mark.parametrize("skill", ["kaji-i-dev-final-check", "kaji-i-doc-final-check"])
def test_final_check_retry_report_has_residual_table(skill: str) -> None:
    """final-check の RETRY 報告にも残件表を載せる（RETRY は BACK 系の回数に数えない）。"""
    text = _skill(skill)
    section = text[text.index("### Remaining items") :]
    note = section.splitlines()[2]
    assert "and RETRY" in note and "is not counted" in note
    assert "Only" not in note


@pytest.mark.medium
def test_design_fail_safe_does_not_suggest_reposting_consumed_back() -> None:
    section = " ".join(_section(_skill("kaji-issue-design"), "### Step 1.6:", "\n### ").split())
    assert "after the latest `design` `PASS` comment" in section
    begin = section.index("- **No send-back comment**")
    without_marker = section.index("- **A send-back comment without a verdict marker**")
    assert "already handled, so do not repost it" in section[begin:without_marker]
    assert "repost only that comment" in section[without_marker:]
    assert "the latest BACK verdict comment" not in section


@pytest.mark.medium
def test_incident_fix_keeps_pre_fix_copy_and_verify_compares() -> None:
    fix = _skill("kaji-incident-fix")
    verify = _skill("kaji-incident-verify")
    assert "versions/report.$PRE_SHA.md" in fix
    assert "Copy of the pre-fix text" in fix
    assert "Copy of the pre-fix text" in verify
    assert "diff -u" in verify
    assert "**Unreachable**" in verify and "**Not recorded**" in verify


@pytest.mark.medium
@pytest.mark.parametrize("name", VERIFY_SKILLS)
def test_verify_skill_uses_result_words_and_regression_rule(name: str) -> None:
    text = _skill(name)
    for word in RESULT_WORDS:
        assert word in text, (name, word)
    assert re.search(r"regressions? (?:caused by|introduced by|from) the fix", text, re.IGNORECASE)
    assert "included in the verdict" in text.lower(), name
    assert "only recorded and reported" not in text.lower(), name
    assert "report-unrelated-issues.md" in text


@pytest.mark.medium
@pytest.mark.parametrize("name", ("kaji-issue-verify-code", "kaji-pr-verify"))
def test_verify_skill_does_not_diff_against_head_parent(name: str) -> None:
    text = _skill(name)
    assert "git diff HEAD~1" not in text
    assert "pre-fix SHA" in text


@pytest.mark.medium
@pytest.mark.parametrize("name", FINAL_CHECK_SKILLS)
def test_final_check_limits_second_back(name: str) -> None:
    text = _skill(name)
    assert "Judgment on the previous send-back" in text
    for reason in (
        "Completion criteria that are not met yet",
        "Previous findings that are not closed",
        "Regressions caused by the latest fix",
    ):
        assert reason in text, (name, reason)
    assert "are not counted" in text
    assert "kaji issue read-verdicts [issue_id] --for final-check" in text
    assert "an ancestor of HEAD" in text, name


@pytest.mark.medium
@pytest.mark.parametrize("name", REENTRY_SKILLS)
def test_reentry_skill_builds_disposition_table(name: str) -> None:
    text = _skill(name)
    assert "final-check" in text
    assert "Disposition table" in text


# ============================================================
# 重複の排除と旧語
# ============================================================


@pytest.mark.medium
def test_old_words_and_definitions_only_in_rebuttal() -> None:
    offenders: list[tuple[str, str]] = []
    for path in sorted(_SKILLS.rglob("*.md")):
        if path == _REBUTTAL:
            continue
        text = path.read_text(encoding="utf-8")
        for word in OLD_WORDS:
            if word in text:
                offenders.append((str(path.relative_to(_ROOT)), word))
        for heading in DEFINITION_HEADINGS:
            if any(
                line.lstrip("#").strip().endswith(heading)
                for line in text.splitlines()
                if line.startswith("#")
            ):
                offenders.append((str(path.relative_to(_ROOT)), heading))
    assert offenders == []


@pytest.mark.medium
@pytest.mark.parametrize("doc", ("development_workflow.md", "shared_skill_rules.md"))
def test_docs_drop_no_new_findings_wording(doc: str) -> None:
    text = (_ROOT / "docs" / "dev" / doc).read_text(encoding="utf-8")
    assert "新規指摘不可" not in text
    assert "rebuttal.md" in text


@pytest.mark.medium
@pytest.mark.parametrize(
    ("doc", "anchor", "words"),
    (
        ("shared_skill_rules.md", "New findings on the verifying side", ("tests", "gate")),
        ("shared_skill_rules.ja.md", "確認側の新規指摘", ("テスト", "gate")),
        ("workflow_completion_criteria.md", "new findings on the checking side", ("tests", "gate")),
        ("workflow_completion_criteria.ja.md", "確認側の新規指摘", ("テスト", "gate")),
    ),
)
def test_docs_do_not_exclude_test_and_gate_failures(
    doc: str, anchor: str, words: tuple[str, ...]
) -> None:
    """確認側の新規指摘を「退行に限る」とだけ書かず、verify-code の失敗の判定を別に示す。"""
    text = (_ROOT / "docs" / "dev" / doc).read_text(encoding="utf-8")
    begin = text.index(anchor)
    paragraph = text[begin : text.index("\n\n", begin)]
    assert "kaji-issue-verify-code" in paragraph
    assert "§ 5" in paragraph
    for word in words:
        assert word in paragraph, word


@pytest.mark.medium
def test_shared_skill_rules_lists_rebuttal_in_reference_table() -> None:
    text = (_ROOT / "docs" / "dev" / "shared_skill_rules.md").read_text(encoding="utf-8")
    assert "新規指摘を行わない原則" not in text
    assert "_shared/rebuttal.md" in text


@pytest.mark.medium
def test_report_unrelated_issues_has_verify_usage() -> None:
    text = (_SKILLS / "_shared" / "report-unrelated-issues.md").read_text(encoding="utf-8")
    section = _section(text, "## Use on the verifying side", "\n## ")
    assert "Observations outside the verdict" in section
    assert "git diff [git_remote]/[default_branch]...HEAD" in section


# ============================================================
# verify-code の判定（修正による退行と、テスト・gate の失敗）
# ============================================================


def _status_rows(text: str) -> dict[str, str]:
    section = _section(text, "### Choosing the status", "\n## ")
    rows = [line for line in section.splitlines() if re.match(r"^\| [A-Z]+ \|", line)]
    return {row.split("|")[1].strip(): row for row in rows}


def _failure_rows() -> list[list[str]]:
    section = _section(_skill("kaji-issue-verify-code"), "#### 2.3 ", "\n#### ")
    lines = [line for line in section.splitlines() if line.startswith("| ")]
    return [[cell.strip() for cell in line.strip().strip("|").split(" | ")] for line in lines[1:]]


@pytest.mark.medium
def test_verify_code_template_puts_regression_in_remaining_items() -> None:
    text = _skill("kaji-issue-verify-code")
    decision = _section(text, "## Decision on the Disposition table", "\n## ")
    assert "| Finding | Result | Reason |" in decision
    assert "| Regression 1 | (included in the verdict) |" in decision
    remaining = _section(text, "## Remaining items (for Changes Requested)", "\n## ")
    assert "| ID | Summary | Basis | Origin |" in remaining
    origins = {
        line.split("|")[1].strip(): line.split("|")[-2].strip()
        for line in remaining.splitlines()
        if re.match(r"^\| (Finding|Regression) \d", line)
    }
    assert origins["Regression 1"] == "`Regression`"
    # 失敗だけで差し戻すときの、新しい Finding の行
    assert "`Initial`" in origins.values()


@pytest.mark.medium
def test_verify_code_status_covers_regressions_failures_and_comparison() -> None:
    text = _skill("kaji-issue-verify-code")
    rows = _status_rows(text)
    assert set(rows) == {"PASS", "RETRY", "ABORT"}
    assert "no regression" in rows["PASS"]
    assert "tests" in rows["PASS"] and "gate" in rows["PASS"]
    assert "Remaining items" in rows["RETRY"]
    assert "Regression N" in rows["RETRY"] and "2.3" in rows["RETRY"]
    assert "comparison" in rows["ABORT"]
    section = _flat(_section(text, "### Choosing the status", "\n## "))
    assert "`ABORT` takes priority over `RETRY`" in section


@pytest.mark.medium
def test_verify_code_pass_condition_reads_the_comparison_verdict() -> None:
    """比較は記録がない・古い場合も exit 0 で空の regressions を返すので、verdict まで見る。"""
    step1 = _flat(_section(_skill("kaji-issue-verify-code"), "### Step 1:", "\n### Step 2:"))
    assert "`known_failures`" in step1
    assert "`verdict: ok`" in step1 and "`regressions: []`" in step1
    assert "known failures that remain do not fail" in step1


@pytest.mark.medium
def test_verify_code_sorts_failures_by_cause() -> None:
    rows = _failure_rows()
    by_finding = next(row for row in rows if "input finding" in row[0])
    # 1 つの結果区分に固定せず、§ 4 と元の ID に従う
    assert "§ 4" in by_finding[1] and "original ID" in by_finding[1]
    assert not any(f"`{word}`" in by_finding[1] for word in RESULT_WORDS)
    by_fix = next(row for row in rows if "fix diff" in row[0])
    assert "`Regression N`" in by_fix[1]
    unknown = next(row for row in rows if "`Finding N`" in row[1])
    assert "cannot be confirmed" in unknown[0] and "changing this branch" in unknown[0]
    assert "`Initial`" in unknown[1]
    aborts = [row[0] for row in rows if "`ABORT`" in row[1]]
    assert len(aborts) == 2
    assert any("does not fix" in cause for cause in aborts)
    assert any("comparison" in cause for cause in aborts)


@pytest.mark.medium
def test_fix_code_decides_each_regression_row() -> None:
    text = _skill("kaji-issue-fix-code")
    step2 = _flat(_section(text, "### Step 2:", "\n### Step 3:"))
    sentence = step2[: step2.index("build the Disposition table")]
    assert "**one at a time**" in sentence and "`Regression N`" in sentence


@pytest.mark.medium
def test_dev_final_check_does_not_read_observations_of_verify_code() -> None:
    text = _skill("kaji-i-dev-final-check")
    assert "Observations outside the verdict from verify-code" not in text
    assert "does not include regressions" not in text


# ============================================================
# 共通ルールで狭めないもの（verify-change）
# ============================================================


@pytest.mark.medium
def test_small_change_review_keeps_full_review_and_head_checks() -> None:
    text = _skill("kaji-issue-small-change-review")
    assert "ancestor" in text
    assert "new findings allowed" in text
    for condition in (
        "verification failure on HEAD",
        "completion criteria unmet on HEAD",
        "mismatch between the report and reality",
        "dirty",
    ):
        assert condition in text, condition
    assert "completion criteria that cannot be met on the lightweight route" in text
    assert "修正差分起因の問題" not in text


@pytest.mark.medium
def test_small_change_review_judges_disposition_table_in_full_review_path() -> None:
    """全体レビューへ分岐しても処置表の行ごとの判定を行う（指摘を元の ID で返す）。"""
    text = _skill("kaji-issue-small-change-review")
    assert "**Judging the Disposition table (required on both paths)**" in text
    assert "Even when you go on to the full review" in text
    assert "original ID" in text


# ============================================================
# pr-verify のスレッド集約（Step 3.5 の節の中だけで検査）
# ============================================================


@pytest.mark.medium
def test_pr_verify_thread_aggregation_uses_result_words() -> None:
    text = _skill("kaji-pr-verify")
    begin = text.index("### Step 3.5: Resolve confirmed threads")
    step = text[begin : text.index("### Step 4:", begin)]
    assert "root comment ID" in step
    assert "in_reply_to_id" in step
    items = _numbered_items(step)
    resolve_item = next(item for item in items if "is a resolve target" in item)
    assert RESULT_WORDS[0] in resolve_item and RESULT_WORDS[2] in resolve_item
    keep_open = next(
        item for item in items if "leave it open" in item and "remains in the group" in item
    )
    for word in (RESULT_WORDS[1], RESULT_WORDS[3], RESULT_WORDS[4]):
        assert word in keep_open, word
    regression = [ln for ln in step.splitlines() if "regression from the fix" in ln]
    assert any("population" in ln for ln in regression)
    examples = [ln for ln in step.splitlines() if ln.startswith("| ")]
    for word in RESULT_WORDS[1:]:
        assert any(word in ln for ln in examples), word
    assert "once only" in step

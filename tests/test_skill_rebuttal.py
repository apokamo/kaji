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
    "issue-fix-ready",
    "issue-fix-design",
    "issue-fix-code",
    "i-doc-fix",
    "pr-fix",
    "incident-fix",
    "issue-small-change-execute",
)
VERIFY_SKILLS = (
    "issue-review-ready",
    "issue-verify-design",
    "issue-verify-code",
    "i-doc-verify",
    "pr-verify",
    "incident-verify",
    "issue-small-change-review",
)
FINAL_CHECK_SKILLS = ("i-dev-final-check", "i-doc-final-check")
REENTRY_SKILLS = ("issue-design", "issue-implement", "i-doc-update")

RESULT_WORDS = (
    "修正済み",
    "未解消 / 残存",
    "反論採用 / 指摘撤回",
    "反論不採用 / 残存",
    "一部採用",
)
OLD_WORDS = ("再反論する", "一部受け入れ", "反論受理", "要再修正", "反論の論理的妥当性")
DEFINITION_HEADINGS = ("反論してよい場合", "反論に書くこと")

# 方針 2a の表: 修正側が入力にする marker の step id
FIX_INPUT_STEPS: dict[str, tuple[str, ...]] = {
    "issue-fix-ready": ("step=review-ready",),
    "issue-fix-design": ("step=review-design", "step=verify-design"),
    "issue-fix-code": ("step=review-code", "step=verify-code"),
    "i-doc-fix": ("step=doc-review", "step=doc-verify"),
    "incident-fix": ("step=review", "step=verify"),
    "pr-fix": ("Changes Requested",),
    "issue-small-change-execute": ("review-change", "verify-change"),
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


@pytest.fixture(scope="module")
def rebuttal() -> str:
    return _REBUTTAL.read_text(encoding="utf-8")


# ============================================================
# 正本 _shared/rebuttal.md
# ============================================================


@pytest.mark.medium
def test_rebuttal_has_six_sections(rebuttal: str) -> None:
    for heading in (
        "## 1. 処置表",
        "## 2. 反論してよい場合",
        "## 3. 反論に書くこと",
        "## 4. 反論の判定",
        "## 5. 修正による退行と新しい発見",
        "## 6. 最終確認の差し戻し",
    ):
        assert heading in rebuttal, heading


@pytest.mark.medium
def test_rebuttal_defines_terms(rebuttal: str) -> None:
    assert "| 指摘 | 処置 | 理由 | 証跡 |" in rebuttal
    for word in RESULT_WORDS:
        assert f"`{word}`" in rebuttal, word
    for condition in (
        "事実誤認",
        "正規の契約をすでに満たす",
        "指摘どおりに直すと正規の契約と衝突する",
        "修正のコストや副作用が利益を上回る",
    ):
        assert condition in rebuttal, condition
    for viewpoint in ("**論理**", "**技術**", "**トレードオフ**"):
        assert viewpoint in rebuttal, viewpoint
    for item in ("**証跡**", "**代わりの案**", "**残るリスク**"):
        assert item in rebuttal, item
    assert "好みや時間不足は反論にならない" in rebuttal


@pytest.mark.medium
def test_rebuttal_defines_remaining_table_and_versions(rebuttal: str) -> None:
    assert "| ID | 要旨 | 根拠 | 由来 |" in rebuttal
    assert "最新の 1 件" in rebuttal
    for item in (
        "修正前 SHA",
        "修正後 SHA",
        "変更前の文",
        "sha256sum",
        "入力にした残件表のコメント URL",
    ):
        assert item in rebuttal, item
    assert "HEAD~1` で補わない" in rebuttal


@pytest.mark.medium
def test_rebuttal_defines_child_ids_and_missing_cases(rebuttal: str) -> None:
    assert "`指摘 N.1`" in rebuttal
    assert "親 ID に戻さない" in rebuttal
    assert "子 ID がすべて閉じたときに閉じる" in rebuttal
    assert "**未記録**" in rebuttal
    assert "**参照不能**" in rebuttal
    assert "退行の確認対象外" in rebuttal


@pytest.mark.medium
def test_rebuttal_regression_table_covers_verify_skills(rebuttal: str) -> None:
    table = _section(rebuttal, "確認側の退行の扱い", "\n\n次の確認は")
    rows = {
        line.split("|")[1].strip(): line for line in table.splitlines() if line.startswith("| `")
    }
    for skill in VERIFY_SKILLS:
        matches = [row for key, row in rows.items() if f"`{skill}`" in key]
        assert len(matches) == 1, skill
        if skill == "issue-verify-code":
            assert "記録・報告だけ" in matches[0]
        else:
            assert "判定に含める（`RETRY`）" in matches[0], skill


@pytest.mark.medium
def test_rebuttal_final_check_rules(rebuttal: str) -> None:
    section = _section(rebuttal, "## 6. 最終確認の差し戻し", "\n## ")
    for reason in (
        "まだ満たしていない完了条件",
        "前回の指摘のうち閉じていないもの",
        "直前の修正による退行",
    ):
        assert reason in section, reason
    assert "`RETRY` は数えない" in section
    assert "step=final-check status=BACK" in section


@pytest.mark.medium
def test_rebuttal_head_match_is_scoped_to_immediate_verify(rebuttal: str) -> None:
    """HEAD との一致は修正直後の確認だけに求め、final-check は ancestor と後続変更で判定する。"""
    section = _section(rebuttal, "### 1.3 確認対象の版", "\n### ")
    assert "修正の直後の確認" in section
    assert "HEAD との一致は求めない" in section
    assert "git merge-base --is-ancestor <修正後 SHA> HEAD" in section
    assert "git diff <修正後 SHA>..HEAD" in section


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
    assert "| 指摘 | 処置 | 理由 | 証跡 |" in text
    assert "処置表" in text
    assert "入力:" in text
    if name == "issue-fix-ready":
        # Issue 本文が対象のため、版は変更前の文と変更後の文で書く
        assert "変更前の文" in text and "変更後の文" in text
    else:
        assert "修正前" in text and "修正後" in text
    for step in FIX_INPUT_STEPS[name]:
        assert step in text, (name, step)


@pytest.mark.medium
def test_incident_fix_uses_child_ids() -> None:
    text = _skill("incident-fix")
    assert "指摘 N.1" in text
    assert "一部対応" not in text


INITIAL_REVIEW_SKILLS = (
    "issue-review-ready",
    "issue-review-design",
    "issue-review-code",
    "i-doc-review",
    "incident-review",
    "review",
    "issue-small-change-review",
)


@pytest.mark.medium
@pytest.mark.parametrize("name", INITIAL_REVIEW_SKILLS)
def test_initial_review_skill_outputs_remaining_table(name: str) -> None:
    """初回レビューの RETRY 報告も残件表を持ち、修正側の入力と揃う（rebuttal.md § 1.2）。"""
    text = _skill(name)
    assert "残件表" in text
    assert "| ID | 要旨 | 根拠 | 由来 |" in text or "`| ID | 要旨 | 根拠 | 由来 |`" in text


@pytest.mark.medium
def test_review_design_early_return_has_remaining_table() -> None:
    text = _skill("issue-review-design")
    start = text.index("#### 一次情報または provenance の記載不備")
    end = text.index("**この時点でレビュー終了。", start)
    section = text[start:end]
    assert "## 残件表" in section
    assert "| 指摘 1 |" in section


@pytest.mark.medium
def test_pr_fix_maps_external_review_to_finding_ids() -> None:
    text = _skill("pr-fix")
    assert "残件表を持たない外部レビューの対応付け" in text
    assert "inline comment" in text
    assert "入力の対応付け" in text
    # レビュー ID で inline comment の所属を結び付ける（同じレビュアーの複数レビューを区別する）
    assert "pull_request_review_id: .pull_request_review_id" in text
    assert "kaji pr reviews [pr_id] --jq '.[] | {id: .id," in text
    assert "# rebuttal: pr-fix-external-review" in text
    # kaji pr reviews / review-comments は全ページを 1 つの配列にして返す（Issue #597）。
    # 件数による ABORT（1 ページ目が埋まったら止める暫定扱い）は外し、取得失敗（非 0）だけで ABORT する
    assert "全ページを取得して 1 つの配列にしてから `--jq` を適用する" in text
    assert "取得に成功した場合は件数にかかわらず" in text
    for removed in ("最初の 1 ページ", "length >= 30", "FULL_PAGE", "abort_full_page", "30 件以上"):
        assert removed not in text, removed
    assert "sort_by(.submitted_at, .id) | last" in text


@pytest.mark.medium
def test_rebuttal_pr_fix_row_requires_all_pages_without_count_abort() -> None:
    """共有ルール § 1.2 の pr-fix 行も、全ページ取得・取得失敗で ABORT・件数では止めないで pr-fix と一致する。"""
    text = _REBUTTAL.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| `pr-fix` |"))
    assert "全ページ取得し（取得に失敗したら `ABORT`）" in row
    for removed in ("1 ページ", "30 件"):
        assert removed not in row, removed


@pytest.mark.medium
def test_pr_fix_replies_only_to_input_inline_ids() -> None:
    """返信先は入力（残件表・外部レビューの対応付け）に結び付いた inline comment ID だけ（一般取得の全件ではない）。"""
    text = _skill("pr-fix")
    begin = text.index("#### 5.1 インラインコメントへの thread 返信")
    step = text[begin : text.index("#### 5.2", begin)]
    assert "Step 1 で取得した各" not in step
    assert "REPLY_IDS" in step
    assert "根拠にある inline comment ID" in step
    assert "返信しない" in step
    # pr-verify の RETRY 後も、閉じていない行の ID が次の返信先になる
    assert "引き継ぐ" in step
    assert "REPLY_IDS=$(" in text
    assert "返信先の一覧ではない" in text
    rebuttal = _REBUTTAL.read_text(encoding="utf-8")
    assert "**PR の inline 指摘の ID**" in rebuttal
    verify = _skill("pr-verify")
    assert "inline comment ID を引き継ぐ" in verify


@pytest.mark.medium
@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
def test_final_check_retry_report_has_residual_table(skill: str) -> None:
    """final-check の RETRY 報告にも残件表を載せる（RETRY は BACK 系の回数に数えない）。"""
    text = _skill(skill)
    section = text[text.index("### 残件表") :]
    note = section.splitlines()[2]
    assert "RETRY の場合" in note and "回数に数えない" in note
    assert "場合のみ" not in note


@pytest.mark.medium
def test_design_fail_safe_does_not_suggest_reposting_consumed_back() -> None:
    text = _skill("issue-design")
    start = text.index("**fail-safe ABORT（設計書あり + 設計後コミットあり + マーカーなし）**")
    section = text[start : text.index("> **マーカー単一情報源と誤検出防止**", start)]
    assert "直近の `design PASS` より後に差し戻しコメントが無い" in section
    assert "どの判定コメントも再投稿しない" in section
    assert "処理済みの差し戻しなので再投稿しない" in section
    assert "marker の無い差し戻しコメントがある場合のみ" in section
    assert "直近の BACK 判定コメントを" not in section


@pytest.mark.medium
def test_incident_fix_keeps_pre_fix_copy_and_verify_compares() -> None:
    fix = _skill("incident-fix")
    verify = _skill("incident-verify")
    assert "versions/report.$PRE_SHA.md" in fix
    assert "修正前本文の写し" in fix
    assert "修正前本文の写し" in verify
    assert "diff -u" in verify
    assert "**参照不能**" in verify and "**未記録**" in verify


@pytest.mark.medium
@pytest.mark.parametrize("name", VERIFY_SKILLS)
def test_verify_skill_uses_result_words_and_regression_rule(name: str) -> None:
    text = _skill(name)
    for word in RESULT_WORDS:
        assert word in text, (name, word)
    assert "修正による退行" in text
    expected = "記録・報告だけ" if name == "issue-verify-code" else "判定に含める"
    assert expected in text, name
    assert "report-unrelated-issues.md" in text


@pytest.mark.medium
@pytest.mark.parametrize("name", ("issue-verify-code", "pr-verify"))
def test_verify_skill_does_not_diff_against_head_parent(name: str) -> None:
    text = _skill(name)
    assert "git diff HEAD~1" not in text
    assert "修正前 SHA" in text


@pytest.mark.medium
@pytest.mark.parametrize("name", FINAL_CHECK_SKILLS)
def test_final_check_limits_second_back(name: str) -> None:
    text = _skill(name)
    assert "前回の差し戻しへの判定" in text
    for reason in (
        "まだ満たしていない完了条件",
        "前回の指摘のうち閉じていないもの",
        "直前の修正による退行",
    ):
        assert reason in text, (name, reason)
    assert "回数に数えない" in text
    assert "# rebuttal: final-check-back-count" in text
    assert "HEAD の ancestor" in text, name


@pytest.mark.medium
@pytest.mark.parametrize("name", REENTRY_SKILLS)
def test_reentry_skill_builds_disposition_table(name: str) -> None:
    text = _skill(name)
    assert "final-check" in text
    assert "処置表" in text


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
def test_shared_skill_rules_lists_rebuttal_in_reference_table() -> None:
    text = (_ROOT / "docs" / "dev" / "shared_skill_rules.md").read_text(encoding="utf-8")
    assert "新規指摘を行わない原則" not in text
    assert "_shared/rebuttal.md" in text


@pytest.mark.medium
def test_report_unrelated_issues_has_verify_usage() -> None:
    text = (_SKILLS / "_shared" / "report-unrelated-issues.md").read_text(encoding="utf-8")
    section = _section(text, "## 確認側での使い方", "\n## ")
    assert "判定外の観察" in section
    assert "git diff [git_remote]/[default_branch]...HEAD" in section


# ============================================================
# 共通ルールで狭めないもの（verify-change）
# ============================================================


@pytest.mark.medium
def test_small_change_review_keeps_full_review_and_head_checks() -> None:
    text = _skill("issue-small-change-review")
    assert "ancestor" in text
    assert "新規指摘可" in text or "新規指摘を" in text
    for condition in (
        "HEAD での検証失敗",
        "HEAD で未充足の完了条件",
        "報告と実物の不一致",
        "dirty",
    ):
        assert condition in text, condition
    assert "軽量経路で満たせない完了条件" in text
    assert "修正差分起因の問題" not in text


@pytest.mark.medium
def test_small_change_review_judges_disposition_table_in_full_review_path() -> None:
    """全体レビューへ分岐しても処置表の行ごとの判定を行う（指摘を元の ID で返す）。"""
    text = _skill("issue-small-change-review")
    assert "**処置表の判定（どちらの経路でも必須）**" in text
    assert "全体レビューへ進む場合も" in text
    assert "元の ID" in text


# ============================================================
# pr-verify のスレッド集約（Step 3.5 の節の中だけで検査）
# ============================================================


@pytest.mark.medium
def test_pr_verify_thread_aggregation_uses_result_words() -> None:
    text = _skill("pr-verify")
    begin = text.index("### Step 3.5: 確認済みスレッドの解決")
    step = text[begin : text.index("### Step 4:", begin)]
    assert "根コメント ID" in step
    assert "in_reply_to_id" in step
    items = _numbered_items(step)
    resolve_item = next(item for item in items if "解決対象とする" in item)
    assert "修正済み" in resolve_item and "反論採用 / 指摘撤回" in resolve_item
    keep_open = next(item for item in items if "開いたまま" in item and "残る" in item)
    for word in ("未解消 / 残存", "反論不採用 / 残存", "一部採用"):
        assert word in keep_open, word
    regression = [ln for ln in step.splitlines() if "修正による退行" in ln]
    assert any("母集団" in ln for ln in regression)
    examples = [ln for ln in step.splitlines() if ln.startswith("| ")]
    for word in RESULT_WORDS[1:]:
        assert any(word in ln for ln in examples), word
    assert "1 回だけ" in step

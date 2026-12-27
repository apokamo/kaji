"""設計とコードの指摘への対応を確認する 2 つの skill の取り決めを検証する（Issue #795）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語か、
指した先の節の実在で照合する（ファイル I/O のため medium）。

- 確認の条件（記録がない行、反論、判定に含めないもの）が残っていること
- 手順が、共通の規約と、先に整理した skill に合っていること

次の取り決めは、ほかのファイルが検査する。

- 結果の区分と、テスト・gate の失敗の判定: ``test_skill_rebuttal.py``
- 渡された ``worktree_dir`` を使うこと: ``test_skill_fix_contract.py``
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_VERIFY_DESIGN = "kaji-issue-verify-design"
_VERIFY_CODE = "kaji-issue-verify-code"
_VERIFY_SKILLS = (_VERIFY_DESIGN, _VERIFY_CODE)
_REBUTTAL = "_shared/rebuttal.md"
_VERIFY_GATE = "_shared/verify-gate.md"


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。``end`` がなければ最後までを返す。"""
    start = text.index(begin)
    stop = text.find(end, start + len(begin))
    return text[start : stop if stop != -1 else len(text)]


def _step(name: str, number: int) -> str:
    return _section(_skill(name), f"### Step {number}: ", "\n### ")


def _substeps(name: str) -> dict[str, str]:
    """Step 2 の小節を、番号（``2.1`` など）で引けるように返す。"""
    parts = re.split(r"^#### (\d\.\d) ", _step(name, 2), flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def _row_item(name: str, disposition: str) -> str:
    """Step 2.1 の、``disposition`` の行の判断を述べた項目を返す。"""
    items = re.split(r"^- ", _substeps(name)["2.1"], flags=re.MULTILINE)
    return _flat(next(item for item in items if item.startswith(f"`{disposition}` rows")))


def _flat(text: str) -> str:
    return " ".join(text.split())


# ============================================================
# 維持: 確認の条件
# ============================================================


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
def test_missing_table_or_version_leaves_the_rows_unresolved(name: str) -> None:
    step = _flat(_step(name, 1))
    rule = re.search(r"If the Disposition table or the versions? (?:is|are) missing.*?§ 1\.4", step)
    assert rule
    assert "`Unresolved / remains`" in rule.group()
    assert _REBUTTAL in step


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
def test_fix_diff_uses_the_versions_of_the_disposition_table(name: str) -> None:
    step = _step(name, 1)
    commands = [*extract_shell_blocks(step), *re.findall(r"`(git [^`]*)`", step)]
    diffs = [command for command in commands if re.search(r"\bdiff\b", command)]
    assert len(diffs) == 1, diffs
    assert "<pre-fix SHA>..<post-fix SHA>" in diffs[0]
    assert re.search(r"versions? line of the Disposition table", _flat(step))


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
def test_rebuttals_are_judged_and_never_ignored(name: str) -> None:
    assert re.search(r"(never|not) ignore", _row_item(name, "Rebuttal"))
    assert re.search(r"viewpoints of \[_shared/rebuttal\.md\]\S+ § 4", _flat(_step(name, 2)))


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
@pytest.mark.parametrize(
    "kind", ["`Should Fix`-level", "`Suggestion on the fix`", "`Unrelated discovery`"]
)
def test_other_discoveries_do_not_send_the_work_back(name: str, kind: str) -> None:
    excluded = r"not a reason for a send-back|not included? in the (verdict|decision)"
    sections = [_flat(text) for text in _substeps(name).values() if kind in text]
    assert any(re.search(excluded, text.replace("*", "")) for text in sections)


def test_verify_code_leaves_the_rows_unresolved_when_head_moved() -> None:
    rule = re.search(
        r"If the post-fix SHA differs from HEAD.*?\.(?: |$)", _flat(_step(_VERIFY_CODE, 1))
    )
    assert rule
    assert "`Unresolved / remains`" in rule.group()


# ============================================================
# 整理: 共通の規約と、先に整理した skill との一致
# ============================================================


def test_verify_design_accepts_a_missing_decision_rewritten_as_an_assumption() -> None:
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        for line in _substeps(_VERIFY_DESIGN)["2.1"].splitlines()
        if line.lstrip().startswith("| ")
    ]
    condition = next(row[1] for row in rows if "AI assumption" in row[0])

    # 書き直し方は、正本の実在する見出しを指す
    heading = "When a finding asks for a source"
    assert f'"{heading}" in `kaji-issue-fix-design`' in condition
    assert f"\n#### {heading}\n" in _skill("kaji-issue-fix-design")

    # 人の決定がないことと、方針が元のままであることは、どの行でも確かめる
    assert "you find no human decision" in condition
    assert "the policy itself is unchanged" in condition
    assert "where later steps check it" in condition
    # 人の決定として示していたかは、出典の欄だけで判断しない
    assert "in any column" in condition
    # 「記録されていた」の記述は、人の決定として示していた行だけの追加条件で、
    # 示していなかった行を未解消にする理由にならない
    assert "Only when the pre-fix design document presented" in condition
    unresolved = next(s for s in condition.split(". ") if "`Unresolved / remains`" in s)
    assert "condition that applies" in unresolved
    assert "does not replace a missing primary source" in condition


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
def test_unreachable_version_follows_the_shared_rule(name: str) -> None:
    """記録がない場合（未解消）と、記録はあるが参照できない場合を取り違えないようにする。"""
    assert re.search(r"version cannot be referenced\W[^.]*§ 1\.4", _flat(_step(name, 1)))
    rebuttal = (_SKILLS / _REBUTTAL).read_text(encoding="utf-8")
    assert "**Unreachable**" in _section(rebuttal, "\n### 1.4 ", "\n## ")


@pytest.mark.parametrize("name", _VERIFY_SKILLS)
def test_scope_of_new_findings_is_stated_in_one_place(name: str) -> None:
    scope = _substeps(name)["2.2"]
    assert f"[{_REBUTTAL}](../{_REBUTTAL}) § 5" in scope
    included, separator, excluded = scope.partition("not a reason for a send-back:")
    assert separator
    assert "`Regression N`" in included and "`RETRY`" in included
    for kind in ("`Should Fix`-level", "`Suggestion on the fix`", "`Unrelated discovery`"):
        assert kind in excluded, kind
        others = [number for number, text in _substeps(name).items() if kind in text]
        assert others == ["2.2"], kind
    assert "report-unrelated-issues.md" in excluded


def test_verify_code_includes_failures_through_the_shared_rule() -> None:
    included = _substeps(_VERIFY_CODE)["2.2"].partition("not a reason for a send-back:")[0]
    assert "tests or the gate" in included and "2.3" in included
    # status の表と報告の雛形が 2.3 を指しているので、2.3 が失敗の判定であり続ける
    failures = _substeps(_VERIFY_CODE)["2.3"]
    assert failures.startswith("Failures of the tests or the gate")
    assert f"[{_VERIFY_GATE}](../{_VERIFY_GATE}) § 3" in failures
    # rebuttal.md § 5 は、同じ節を番号で指す
    rebuttal = (_SKILLS / _REBUTTAL).read_text(encoding="utf-8")
    assert "(verify-gate.md) § 3" in _flat(_section(rebuttal, "\n## 5. ", "\n## "))
    shared = (_SKILLS / _VERIFY_GATE).read_text(encoding="utf-8")
    assert "| Cause | Handling |" in _section(shared, "\n## 3. ", "\n## ")


def test_verify_gate_points_to_the_baseline_rules_without_copying_them() -> None:
    shared = (_SKILLS / _VERIFY_GATE).read_text(encoding="utf-8")
    runs = _section(shared, "\n## 1. ", "\n## ")
    assert "(project-procedures.md#baseline-artifact)" in runs
    for status in ("`clean`", "`not_applicable`"):
        for text in (shared, _skill(_VERIFY_CODE)):
            assert status not in text, status
    # 記録がないだけでは「baseline の工程がない workflow」とみなさない
    assert "without a baseline step only when you can confirm" in _flat(runs)

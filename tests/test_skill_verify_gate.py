"""テストと gate の共通の決まりと、``kaji-pr-verify`` の判定を検証する（Issue #810）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節・表の行・要点の語で
照合する（ファイル I/O のため medium）。

- 合格の条件と失敗の振り分けが ``_shared/verify-gate.md`` だけにあり、確認の 2 つの skill がそれを指すこと
- ``kaji-pr-verify`` が、テストした版と PR の head を比べてから、スレッドの解決と投稿に進むこと

PR の最初のレビュー（``kaji-review``）の使い方は ``test_skill_pr_review.py`` が検査する。

合格の条件と振り分けの表の中身は ``test_skill_rebuttal.py`` が、スレッドの解決の手順は
``test_skill_pr_verify_resolve_thread.py`` が検査する。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_GATE = "_shared/verify-gate.md"
_VERIFY_CODE = "kaji-issue-verify-code"
_PR_VERIFY = "kaji-pr-verify"
_REVIEW_POST = "Approve and Changes Requested"


def _skill(name: str) -> str:
    return (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。``end`` がなければ最後までを返す。"""
    start = text.index(begin)
    stop = text.find(end, start + len(begin))
    return text[start : stop if stop != -1 else len(text)]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _pr_step(number: str) -> str:
    return _section(_skill(_PR_VERIFY), f"### Step {number}: ", "\n### Step ")


def _pr_status() -> dict[str, str]:
    section = _section(_skill(_PR_VERIFY), "### Status selection criteria", "\n## ")
    rows = [line for line in section.splitlines() if re.match(r"^\| [A-Z]+ \|", line)]
    return {row.split("|")[1].strip(): row for row in rows}


def _pr_posts() -> dict[str, str]:
    """Step 4 の投稿の雛形を、判定ごとに返す。"""
    parts = re.split(r"^#### For (.+)$", _pr_step("4"), flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


# ============================================================
# 共通の決まり
# ============================================================


@pytest.mark.parametrize("name", (_VERIFY_CODE, _PR_VERIFY))
def test_verify_skills_point_to_the_shared_rules_without_copying_them(name: str) -> None:
    shared = (_SKILLS / _GATE).read_text(encoding="utf-8")
    text = _skill(name)
    for number in ("1", "2", "3"):
        assert re.search(rf"^## {number}\. ", shared, re.MULTILINE), number
        assert re.search(rf"{re.escape(f'[{_GATE}](../{_GATE})')} § {number}", _flat(text)), number
    # 合格の条件と振り分けの表は、共通の文書だけにある
    for rule in ("`verdict: ok`", "| Cause | Handling |", "git status --porcelain"):
        assert rule in shared, rule
        assert rule not in text, rule


def test_shared_rules_leave_the_skill_specific_rules_out() -> None:
    shared = (_SKILLS / _GATE).read_text(encoding="utf-8")
    # 比例性の規約は、設計とコードの 6 つの skill だけが使う
    assert "review-proportionality" not in shared
    # baseline がないときの判定が違う skill は使わない
    assert _GATE not in _skill("kaji-issue-review-code")


# ============================================================
# kaji-pr-verify の判定
# ============================================================


def test_pr_verify_status_covers_the_gate_and_the_versions() -> None:
    rows = _pr_status()
    assert set(rows) == {"PASS", "RETRY", "ABORT"}
    for word in ("no regression", "tests", "gate", "head of the PR"):
        assert word in rows["PASS"], word
    for word in ("Remaining items", "`Regression N`", "new `Finding N`"):
        assert word in rows["RETRY"], word
    for word in (
        "differs from the head of the PR",
        "missing required procedure",
        "comparison is impossible",
        "changing this branch does not fix",
        "needs a human decision",
        "undecided one-way door",
        "PR or the worktree is not found",
        "fetching the reviews or the head of the PR failed",
        "provider mismatch",
    ):
        assert word in rows["ABORT"], word
    section = _flat(_section(_skill(_PR_VERIFY), "### Status selection criteria", "\n## "))
    assert "`ABORT` takes priority over `RETRY`" in section


def test_pr_verify_compares_the_tested_version_with_the_pr_head() -> None:
    step = _pr_step("3")
    [command] = [block for block in extract_shell_blocks(step) if "headRefOid" in block]
    assert command.strip() == "kaji pr view [pr_id] --json headRefOid --jq .headRefOid"
    flat = _flat(step)
    # すべてのコマンドが終わった後に取り、取れなければ一致とみなさない
    assert "After all commands have finished" in flat
    assert re.search(r"fails or prints nothing[^.]*`ABORT`", flat)
    rows = [line.strip() for line in step.splitlines()]
    [differs] = [row for row in rows if row.startswith("| H ≠ P")]
    assert "`ABORT`" in differs
    [table_only] = [row for row in rows if row.startswith("| H = P, T ≠ H")]
    assert "`Unresolved / remains`" in table_only and "`ABORT`" not in table_only


def test_pr_verify_compares_before_resolving_threads_and_posting() -> None:
    text = _skill(_PR_VERIFY)
    assert text.index("--json headRefOid") < text.index("### Step 3.5: ") < text.index("### Step 4")
    assert "do not resolve any thread" in _flat(_pr_step("3"))


def test_pr_verify_tells_how_to_resume_from_a_version_mismatch() -> None:
    section = _section(_skill(_PR_VERIFY), "### Status selection criteria", "\n## ")
    rows = [line for line in section.splitlines() if "--from" in line]
    assert len(rows) == 2
    assert "ancestor" in rows[0] and "push" in rows[0] and "--from pr-verify" in rows[0]
    assert "person" in rows[1] and "--from review-poll" in rows[1]
    flat = _flat(section)
    assert "both versions" in flat
    assert "Do not push or merge here" in flat


def test_pr_verify_resolves_threads_by_the_result_after_the_gate() -> None:
    """``Fixed`` とした指摘がテストの失敗で未解消に変わったとき、そのスレッドを閉じない。"""
    intro = _flat(_section(_pr_step("3.5"), "### Step 3.5: ", "\n1. "))
    assert "after Step 3" in intro and "no longer `Fixed`" in intro


def test_pr_verify_posts_the_versions_and_every_command() -> None:
    posts = _pr_posts()
    assert set(posts) == {_REVIEW_POST, "ABORT"}
    for name, post in posts.items():
        assert "Tested HEAD" in post and "Head of the PR" in post, name
        assert "| Command | Exit code | Result |" in post, name
    # 比較のときの結果と、失敗を入れた行の両方を書く
    [command] = [line for line in posts[_REVIEW_POST].splitlines() if "each command" in line]
    for word in ("`verdict`", "`regressions`", "failure"):
        assert word in command, word
    # pr-fix は Approve と Changes Requested の結果を入力の選択に使うので、どちらでも投稿しない
    [abort] = extract_shell_blocks(posts["ABORT"])
    assert "kaji pr comment [pr_id]" in abort and "kaji pr review" not in abort


def test_pr_verify_has_one_template_for_both_review_states() -> None:
    post = _pr_posts()[_REVIEW_POST]
    [template] = [b for b in extract_shell_blocks(_skill(_PR_VERIFY)) if "kaji pr review [" in b]
    assert template in post
    assert template.startswith("kaji pr review [pr_id] <OPTION> ")
    guide = _flat(post[: post.index(template)])
    assert re.search(r"`<OPTION>`[^.]*`--approve`[^.]*`--request-changes`", guide)
    assert re.search(r"For Approve, leave out [^.]*Remaining items", guide)
    decisions = _section(template, "### Disposition table decisions", "\n### ")
    for word in (
        "`Fixed`",
        "`Unresolved / remains`",
        "`Rebuttal accepted / finding withdrawn`",
        "`Rebuttal rejected / remains`",
        "`Partially accepted`",
        "| Regression 1 |",
        "Step 3",
    ):
        assert word in decisions, word
    remaining = _section(template, "### Remaining items", "\n### ")
    assert "| ID | Summary | Basis | Origin |" in remaining
    origins = [line.split("|")[-2].strip() for line in remaining.splitlines() if "| " in line]
    assert {"`Unresolved / remains`", "`Regression`", "`Initial`"} <= set(origins)
    # 判定外の発見は、判定によらず書く
    assert "### Observations outside the verdict" in template


def test_shared_rules_confirm_that_the_workflow_has_no_baseline_step() -> None:
    """2 つの条件は共通の文書だけにあり、PR を扱う skill は写しを持たない（Issue #812）。"""
    shared = (_SKILLS / _GATE).read_text(encoding="utf-8")
    runs = _flat(_section(shared, "## 1. ", "\n## "))
    # /kaji-review-cycle は docs の PR にも dev.yaml を使う
    rule = "o not decide it from the workflow that runs now"
    for word in ("`type:docs`", "`kaji-baseline-precheck`", rule):
        assert word in runs, word
        for name in (_PR_VERIFY, "kaji-review"):
            assert word not in _flat(_skill(name)), (name, word)


def test_pr_verify_stops_when_the_context_is_incomplete() -> None:
    flat = _flat(_pr_step("1"))
    assert re.search(r"worktree[^.]*does not exist[^.]*`ABORT`", flat)
    assert re.search(r"If any of these commands fails[^.]*`ABORT`", flat)
    assert re.search(r"version cannot be referenced\W[^.]*§ 1\.4", flat)


def test_pr_verify_does_not_infer_a_missing_disposition_row() -> None:
    """処置表か版の記録がない行を、差分から推し量って解消としない。"""
    flat = _flat(_pr_step("1"))
    assert re.search(
        r"If the Disposition table or the versions are missing[^.]*`Unresolved / remains`"
        r"[^.]*§ 1\.4",
        flat,
    )


def test_pr_verify_never_ignores_a_rebuttal() -> None:
    section = _section(_skill(_PR_VERIFY), "#### 2.1 ", "\n#### ")
    entry = _flat(section[section.index("- `Rebuttal` rows") :])
    assert re.search(r"\b(never|not) ignore\b", entry)


def test_pr_verify_keeps_what_does_not_send_the_work_back() -> None:
    section = _flat(_section(_skill(_PR_VERIFY), "#### 2.2 ", "\n### "))
    included, excluded = section.split("not a reason for a send-back", 1)
    assert re.search(r"`Must Fix`[^:]*\(`Regression N`\): `RETRY`", included)
    assert re.search(r"failure of the tests or the gate[^.]*Step 3", included)
    assert "`Should Fix`" in excluded and "only report it" in excluded
    assert "report-unrelated-issues.md" in excluded


# ============================================================
# 制限を受けない確認の一覧
# ============================================================


@pytest.mark.parametrize(
    ("path", "anchor", "words"),
    [
        (".claude/skills/_shared/rebuttal.md", "- The tests and the gate that", ("`PASS`",)),
        ("docs/dev/shared_skill_rules.md", "However, the checks listed", ("tests", "gate")),
        ("docs/dev/shared_skill_rules.ja.md", "ただし `rebuttal.md` § 5", ("テスト", "gate")),
        (
            "docs/dev/workflow_completion_criteria.md",
            "The checks listed in its § 5",
            ("tests", "gate"),
        ),
        ("docs/dev/workflow_completion_criteria.ja.md", "同 § 5 に挙げた検査", ("テスト", "gate")),
    ],
)
def test_the_gate_of_both_skills_is_listed_as_not_limited(
    path: str, anchor: str, words: tuple[str, ...]
) -> None:
    text = (_ROOT / path).read_text(encoding="utf-8")
    entry = _section(text, anchor, "\n- " if path.endswith("rebuttal.md") else "\n")
    for word in (f"`{_VERIFY_CODE}`", f"`{_PR_VERIFY}`", *words):
        assert word in entry, word


@pytest.mark.parametrize("doc", ("shared_skill_rules.md", "shared_skill_rules.ja.md"))
def test_shared_rules_document_lists_the_file(doc: str) -> None:
    text = (_ROOT / "docs" / "dev" / doc).read_text(encoding="utf-8")
    [row] = [line for line in text.splitlines() if line.startswith("|") and _GATE in line]
    for name in (_VERIFY_CODE, _PR_VERIFY, "kaji-review"):
        assert f"`{name}`" in row, name

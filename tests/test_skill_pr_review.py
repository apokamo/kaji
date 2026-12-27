"""PR の最初のレビュー（``kaji-review``）の手順と判定を検証する（Issue #812、#813）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節・表の行・要点の語で
照合する（ファイル I/O のため medium）。

- 合格した版と PR の head が同じときだけ、テストと gate を省くこと
- レビューした差分と PR の差分が同じことを、読む前と投稿の前に確かめること
- 基準、前からある指摘、``ABORT`` の条件が手順から決まること
- 読むもの、見ること、報告に書くことが、それぞれ 1 か所にあること

次の取り決めは、ほかのファイルが検査する。

- ``read-verdicts`` の呼び出し: ``test_skill_read_verdicts_contract.py``
- 走らせ方・合格の条件・振り分けの中身: ``test_skill_verify_gate.py``、``test_skill_rebuttal.py``
- PR の決め方: ``test_skill_pr_target.py``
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
_REVIEW_POST = "Approve and Changes Requested"
_BASE = """base="$(kaji pr view [pr_id] --json baseRefName --jq '.baseRefName | @uri')" &&"""
_COMPARE = 'gh api "repos/<owner>/<repo>/compare/$base...<P>" --jq .merge_base_commit.sha'


def _skill() -> str:
    return (_SKILLS / "kaji-review" / "SKILL.md").read_text(encoding="utf-8")


def _section(text: str, begin: str, end: str) -> str:
    """``begin`` から次の ``end`` の手前までを返す。``end`` がなければ最後までを返す。"""
    start = text.index(begin)
    stop = text.find(end, start + len(begin))
    return text[start : stop if stop != -1 else len(text)]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _step(number: int) -> str:
    steps = _section(_skill(), "## Steps", "\n## Verdict output")
    return _section(steps, f"### Step {number}: ", "\n### Step ")


def _rows(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("| ")]


def _row(text: str, begin: str) -> str:
    [row] = [line for line in _rows(text) if line.startswith(begin)]
    return row


def _status() -> dict[str, str]:
    section = _section(_skill(), "### Status selection criteria", "\n### ")
    return {
        row.split("|")[1].strip(): row for row in _rows(section) if re.match(r"^\| [A-Z]+ \|", row)
    }


def _posts() -> dict[str, str]:
    """Step 6 の投稿の雛形を、判定ごとに返す。"""
    parts = re.split(r"^#### For (.+)$", _step(6), flags=re.MULTILINE)
    return {
        name: next(b for b in extract_shell_blocks(body) if "--body-file" in b)
        for name, body in zip(parts[1::2], parts[2::2], strict=True)
    }


# ============================================================
# 使う範囲
# ============================================================


def test_the_skill_is_only_for_the_first_review() -> None:
    text = _skill()
    # frontmatter ではなく、手順を読み始める前の本文にある
    intro = _flat(_section(text, "\n# ", "\n### Step 0"))
    assert re.search(r"\*\*(new|first) reviews?\*\*", intro)
    assert re.search(r"fix[^.]*`/kaji-pr-verify`|`/kaji-pr-verify`[^.]*fix", intro)


# ============================================================
# テストと gate
# ============================================================


def test_the_runs_are_skipped_only_for_the_passed_head() -> None:
    step = _step(4)
    skipped = _row(step, "| `passed` is there and `passed.head` is P")
    assert "Do not run" in skipped
    for word in ("step", "`created_at`", "`head`", "commands and results"):
        assert word in skipped, word
    rest = _row(step, "| Anything else")
    for number in ("1", "2", "3"):
        assert f"[{_GATE}](../{_GATE}) § {number}" in rest, number
    flat = _flat(step)
    # 取得の失敗を「合格した版がない」と取り違えない
    assert re.search(r"exit code is not 0[^.]*`ABORT`", flat)
    assert re.search(r"`passed: null` is a normal result", flat)


def test_the_shared_rules_are_not_copied() -> None:
    text = _skill()
    shared = (_SKILLS / _GATE).read_text(encoding="utf-8")
    for rule in ("`verdict: ok`", "| Cause | Handling |", "Every `test` command that the gate"):
        assert rule in shared, rule
        assert rule not in text, rule


def test_own_reproductions_stay_free() -> None:
    flat = _flat(_step(4))
    assert re.search(r"tests and reproductions[^.]*free in both cases", flat)


def test_a_pr_made_by_hand_has_no_baseline_step() -> None:
    assert re.search(r"no baseline step[^.]*no workflow created the PR", _flat(_step(4)))


def test_shared_rules_tell_which_rows_apply_to_the_first_review() -> None:
    shared = (_SKILLS / _GATE).read_text(encoding="utf-8")
    assert "`kaji-review`" in shared[: shared.index("## 1. ")]
    rule = _flat(_section(shared, "## 3. ", "\n## "))
    assert re.search(r"first review of a PR has no input finding and no fix diff", rule)


# ============================================================
# 版と差分の起点
# ============================================================


def test_the_versions_are_compared_before_reading_and_before_posting() -> None:
    for number in (2, 6):
        blocks = "\n".join(extract_shell_blocks(_step(number)))
        assert "kaji pr view [pr_id] --json headRefOid,baseRefName,url" in blocks, number
        # branch 名は `$(...)` を含められる。名前をコマンドに書き写さず、変数と符号化で渡す
        assert f"{_BASE}\n{_COMPARE}" in blocks, number
        assert "<base>" not in blocks, number
        assert "git rev-parse HEAD" in blocks, number
        assert "`ABORT`" in _step(number), number
    # 2 回目は、どの投稿よりも前にある
    step = _step(6)
    assert step.index(_COMPARE) < step.index("#### For ")


def test_the_first_comparison_needs_a_clean_worktree_at_the_pr_head() -> None:
    step = _step(2)
    assert "git status --porcelain --untracked-files=normal" in step
    flat = _flat(step)
    assert "H = P" in flat
    assert re.search(r"do not start the review", flat)
    # 失敗しても stdout にエラーの JSON が出る
    assert re.search(r"only the output of exit code 0 is M", flat)


def test_the_second_comparison_looks_at_the_start_of_the_diff() -> None:
    flat = _flat(_section(_step(6), "### Step 6", "\n#### "))
    # 検査を省いたときも比べる
    assert "also when Step 4 did not run" in flat
    # base の名前は取り直す
    assert re.search(r"gets the base name again", flat)
    assert re.search(r"M cannot be obtained[^.]*`ABORT`", flat)
    # base が進んだだけなら差分は変わらない
    assert re.search(r"base only moved forward[^.]*M is the same[^.]*continue", flat)


def test_the_diff_starts_at_the_merge_base_from_github() -> None:
    blocks = extract_shell_blocks(_step(3))
    diffs = [line for block in blocks for line in block.splitlines() if "git diff" in line]
    assert diffs == ["cd [worktree_dir] && git diff <M> <P>"]
    # 手元の追跡 ref は古いことがある
    assert "[git_remote]/[default_branch]" not in _skill()


def test_each_version_mismatch_has_a_way_to_resume() -> None:
    section = _section(_skill(), "### How to resume", "\n## ")
    for begin, word in (
        ("| P is an ancestor of H", "Push"),
        ("| H is an ancestor of P", "Fast-forward"),
        ("| Neither", "person"),
        ("| The worktree has uncommitted", "Commit"),
        ("| Only M differs", "base"),
    ):
        assert word in _row(section, begin), begin
    flat = _flat(section)
    assert "kaji run <workflow> [issue_id] --from review" in flat
    assert "--before close" in flat
    assert re.search(r"both versions", flat)
    assert "Do not push or merge here" in flat


# ============================================================
# 基準と、前からある指摘
# ============================================================


def test_the_issue_body_is_the_contract_without_a_design_document() -> None:
    flat = _flat(_step(5))
    assert re.search(r"Otherwise[^.]*Decisions and Completion criteria of the Issue body", flat)
    assert re.search(r"not depend on the workflow or on a verdict marker", flat)
    # 否定まで照合する。否定がなければ、設計書がないだけで差し戻す指示になる
    denied = r"(?:not|never|neither\b[^.]*\bnor) a reason to send the PR back"
    assert re.search(rf"missing design document alone is {denied}", flat)
    assert "resolve-verdict" not in _skill()


def test_everything_is_read_before_the_decision_in_one_step() -> None:
    blocks = "\n".join(extract_shell_blocks(_step(3))) + "\n"
    for command in (
        "kaji pr view [pr_id]\n",
        "git diff <M> <P>",
        "kaji pr review-comments [pr_id]",
        "kaji pr reviews [pr_id]",
        "--json comments",
    ):
        assert command in blocks, command
        # 読むものの一覧を、ほかの節に重ねて書かない
        assert _skill().count(command) == 1, command
    flat = _flat(_step(3))
    assert re.search(r"Do not decide before[^.]*all of these[^.]*contract of Step 5", flat)
    assert re.search(r"fails[^.]*`ABORT`[^.]*do not treat it as \"none\"", flat)


def _look_at(topic: str) -> str:
    """Step 5 の、見ることの一覧から 1 項目を返す。"""
    section = _section(_step(5), "#### What to look at", "\n#### ")
    [item] = re.findall(
        rf"^\d\. \*\*{topic}\*\*: .*?(?=^\d\. |^$)", section, re.MULTILINE | re.DOTALL
    )
    return _flat(item)


def test_the_review_looks_at_five_topics() -> None:
    assert "contract" in _look_at("Contract")
    code = _look_at("Code")
    for word in ("swallowed", "boundary", "null", "names", "responsibilities", "duplication"):
        assert word in code, word
    assert "conventions of the `develop` procedure" in code
    tests = _look_at("Tests")
    assert re.search(r"verification that the contract defines[^?]*design review approved", tests)
    assert re.search(r"behavior that the diff adds or changes", tests)
    # 検証をすべて行っていても、恒久テストを足さない理由は別に確かめる
    assert re.search(r"no permanent test[^?]*reason[^?]*conventions of the `test` procedure", tests)
    assert re.search(r"change that the contract does not cover", _look_at("Scope"))


def test_the_diff_decides_which_documents_need_an_update() -> None:
    documents = _look_at("Documents")
    assert re.search(r"search[^.]*\bdocuments\b[^.]*\bdiff\b", documents)
    # 一覧にない文書の漏れも見る。「影響なし」の文書は、変更のために要るときだけ対象にする
    assert re.search(r"does not list can need an update", documents)
    assert re.search(r"not affected needs none unless the change requires it", documents)
    assert re.search(r"contradict the change", documents)
    assert re.search(r"permanent documents that the contract decided on exist", documents)


def test_every_problem_is_reported_and_sorted_without_grades() -> None:
    flat = _flat(_section(_step(5), "#### What to look at", "\n#### "))
    assert re.search(r"Report every problem you find", flat)
    assert re.search(r"`Must Fix` \([^)]*before the merge[^)]*Remaining items\)", flat)
    assert re.search(r"`Should Fix` \([^)]*does not send the PR back\)", flat)
    for grade in ("✅", "⚠️", "❌", "| Aspect |"):
        assert grade not in _skill(), grade
    # 見ることは、この skill だけで分かる
    assert "kaji-issue-review-code" not in _skill()


def test_existing_findings_are_sorted_by_whether_they_still_apply() -> None:
    section = _section(_step(5), "#### Existing findings", "\n#### ")
    applies = _row(section, "| It still applies")
    for word in ("Remaining items", "`Initial`", "root comment ID", "URL"):
        assert word in applies, word
    closed = _row(section, "| It was fixed")
    assert "withdrawn" in closed and "rebuttal" in closed and "Leave it out" in closed
    assert "§ 1.2" in closed and "§ 4" in closed
    assert "not a remaining item" in _row(section, "| An optional suggestion")
    assert re.search(r"whoever wrote", _flat(section))
    assert re.search(r"Do not post the same finding as a new comment", _flat(section))


# ============================================================
# status と投稿
# ============================================================


def test_status_lists_every_condition() -> None:
    rows = _status()
    assert set(rows) == {"PASS", "RETRY", "ABORT"}
    for word in ("No remaining item", "tests and the gate", "both comparisons", "Approve posted"):
        assert word in rows["PASS"], word
    for word in ("Remaining items", "existing", "tests or the gate", "Changes Requested posted"):
        assert word in rows["RETRY"], word
    for word in (
        "comparison of the versions",
        "missing required procedure",
        "comparison with the baseline is impossible",
        "changing this branch does not fix",
        "undecided one-way door",
        "needs a human decision",
        "PR or the worktree is not found",
        "cannot be narrowed down to one",
        "fetching the reviews, the head of the PR, the start of the diff, or the verdicts failed",
        "provider mismatch",
    ):
        assert word in rows["ABORT"], word
    section = _flat(_section(_skill(), "### Status selection criteria", "\n### "))
    assert "`ABORT` takes priority over `RETRY`" in section


def test_every_post_has_the_versions_and_the_tests() -> None:
    posts = _posts()
    assert set(posts) == {_REVIEW_POST, "ABORT"}
    for name, post in posts.items():
        assert re.search(r"Reviewed diff\W+<full SHA of M>\.\.<full SHA of P> \(base: ", post), name
        assert "### Tests and gate" in post, name
    gate = _section(posts[_REVIEW_POST], "### Tests and gate", "\n### ")
    assert "Not run again" in gate and "| Command | Exit code | Result |" in gate
    # ABORT は上の雛形を使うが、走らなかったコマンドも書く
    gate = _section(posts["ABORT"], "### Tests and gate", "\n### ")
    assert "template above" in gate and '"not run"' in gate


def test_the_basis_of_an_approval_is_what_was_compared() -> None:
    compared = _flat(_section(_posts()[_REVIEW_POST], "### What was compared", "\n### "))
    for word in ("contract", "code", "tests", "documents", "reproductions", "places", "commands"):
        assert word in compared, word
    assert "also when nothing was found" in compared


def test_an_abort_keeps_the_findings_in_an_ordinary_comment() -> None:
    post = _posts()["ABORT"]
    # pr-fix は Approve と Changes Requested を入力の選択に使う
    assert post.startswith("kaji pr comment [pr_id] ")
    assert "kaji pr review" not in post
    assert "How to resume" in post and "Findings so far" in post
    assert "| ID | Summary | Basis | Origin |" not in post
    guide = _flat(_section(_step(6), "#### For ABORT", "\n```"))
    assert re.search(r"Step 4 or later", guide)
    assert re.search(r"earlier `ABORT`, post nothing", guide)
    assert re.search(r"posting fails[^.]*status stays `ABORT`", guide)
    # 環境の失敗と実害のある指摘が同時にあっても、評価を終えてから止まる
    assert re.search(r"`ABORT` decided here[^.]*go on to Step 5", _flat(_step(4)))


def _omitted_for_approve(guide: str, post: str) -> set[str]:
    """``guide`` が Approve のときに省くよう指示している、雛形 ``post`` の見出しを返す。"""
    omissions = [
        sentence.lower()
        for sentence in re.split(r"(?<=\.)\s+", guide)
        if re.search(r"\b(?:leave out|omit|drop|skip|remove)\b", sentence, re.IGNORECASE)
    ]
    for sentence in omissions:
        assert not re.search(r"\b(?:not|never)\b|changes requested", sentence), sentence
    assert any("approve" in sentence for sentence in omissions)
    # 見出しは、括弧の補足を付けずに書かれることもある
    return {
        heading
        for heading in re.findall(r"^### (.+)$", post, re.MULTILINE)
        if any(heading.split(" (")[0].lower() in sentence for sentence in omissions)
    }


def test_the_formal_reviews_share_one_template() -> None:
    posts = [b for b in extract_shell_blocks(_skill()) if "kaji pr review [pr_id]" in b]
    assert posts == [_posts()[_REVIEW_POST]]
    [post] = posts
    assert post.startswith("kaji pr review [pr_id] <OPTION> --body-file -")
    heading = f"#### For {_REVIEW_POST}\n"
    guide = _flat(_section(_step(6), heading, "\n```").removeprefix(heading))
    for option in ("`<OPTION>`", "`--approve`", "`--request-changes`"):
        assert option in guide, option
    # 合格のときに省くのは、この 2 つだけである。任意の改善は書く
    assert _omitted_for_approve(guide, post) == {"Findings (Must Fix)", "Remaining items"}
    # 自分の PR では state が画面に出ないので、判定を本文に書く
    assert "- Decision: (Approve / Changes Requested)" in post
    remaining = _section(post, "### Remaining items", "\n### ")
    assert "| ID | Summary | Basis | Origin |" in remaining
    assert "root comment ID" in _row(remaining, "| Finding 1")
    for heading in ("### Findings (Must Fix)", "### Suggestions (Should Fix)"):
        assert heading in post, heading


def test_the_auto_close_rule_applies_to_the_body_of_a_review() -> None:
    step = _step(6)
    # 正本は commit と PR の説明を対象にしているので、レビューの本文に使うことはこの skill が伝える
    rule = _flat(step[step.rindex("\n```\n") :])
    assert "docs/dev/shared_skill_rules.md" in rule
    assert re.search(r"auto.close", rule, re.IGNORECASE)
    assert "body" in rule and "`Finding N`" in rule
    assert re.search(r"\b(?:never|not) write\b", rule)


def test_the_closing_keywords_are_listed_only_in_the_shared_rule() -> None:
    for word in ("Clos(e", "Fix(e", "Resolv(e", "Implement(s"):
        assert word not in _skill(), word


# ============================================================
# 文書
# ============================================================


@pytest.mark.parametrize("doc", ("shared_skill_rules.md", "shared_skill_rules.ja.md"))
def test_the_document_lists_the_reader_of_the_passed_version(doc: str) -> None:
    text = (_ROOT / "docs" / "dev" / doc).read_text(encoding="utf-8")
    [row] = [line for line in text.splitlines() if line.strip().startswith("| `review` |")]
    assert "`kaji-review`" in row and "`review-code`" in row and "`verify-code`" in row

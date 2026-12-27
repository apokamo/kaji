"""合格した版と完了条件を、レビューから PR まで引き渡す skill の取り決めを検証する（Issue #800）。

- 2 つのレビュー skill が marker に metadata を付け、完了条件の未達を残件表の行にすること
- ``kaji-i-pr`` が、``prepare-pr`` の結果ごとの動きを決め、PR の作成の前後で版を確かめること

PR を作る bash のブロックは、代わりの ``kaji`` と ``git`` で実際に実行する。ほかは節の中の要点の語で照合する。
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_PASSED, _OTHER = "a" * 40, "b" * 40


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


def test_pr_actions_cover_every_result() -> None:
    section = _section(_skill("kaji-i-pr"), "### Step 1.6: ")
    rows = {
        result: line
        for line in section.splitlines()
        if line.startswith("|")
        for result in re.findall(r"`(\w+)`", line.split("|")[1])
    }
    assert "Step 4" in rows["updated"] and rows["updated"] == rows["unchanged"]
    assert "`RETRY`" in rows["not_updated"]
    for result in ("blocked", "unconfirmed", "not_pushed"):
        assert "`ABORT`" in rows[result]
    assert "do not commit, run `git absorb`, run `git push`" in section


_STUB_GIT = """#!/bin/sh
echo "git $*" >> "$STUB_LOG"
[ -n "$STUB_REMOTE" ] && printf '%s\\t%s\\n' "$STUB_REMOTE" "$STUB_REMOTE_REF"
exit "$STUB_REMOTE_RC"
"""
_STUB_KAJI = """#!/bin/sh
echo "kaji $1 $2 $3 $4 $5 $6" >> "$STUB_LOG"
[ "$2" = create ] && echo "https://github.com/o/r/pull/42"
[ "$2" = view ] && echo "$STUB_CREATED" && exit "$STUB_VIEW_RC"
exit 0
"""


def _create_pr(
    tmp_path: Path,
    *,
    passed: str,
    base: str = "main",
    remote: str = "",
    remote_ref: str = "refs/heads/feat/12",
    remote_rc: int = 0,
    created: str = "",
    view_rc: int = 0,
) -> dict[str, object]:
    [block] = [b for b in extract_shell_blocks(_skill("kaji-i-pr")) if "kaji pr create" in b]
    script = (
        block.replace('base_branch=""', f'base_branch="{base}"', 1)
        .replace('passed_head=""', f'passed_head="{passed}"', 1)
        .replace('passed_branch=""', 'passed_branch="feat/12"' if passed else 'passed_branch=""', 1)
        .replace("[worktree_dir]", str(tmp_path))
        .replace("[git_remote]", "upstream")
    )
    fake_bin, log = tmp_path / "bin", tmp_path / "log"
    fake_bin.mkdir()
    for name, text in (("git", _STUB_GIT), ("kaji", _STUB_KAJI)):
        (fake_bin / name).write_text(text, encoding="utf-8")
        (fake_bin / name).chmod(0o755)
    log.touch()
    proc = subprocess.run(
        ["bash", "-c", f'{script}\nprintf "%s\\n%s\\n" "$abort_reason" "${{pr_ref:-}}"'],
        env={
            **os.environ,
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_LOG": str(log),
            "STUB_REMOTE": remote,
            "STUB_REMOTE_REF": remote_ref,
            "STUB_REMOTE_RC": str(remote_rc),
            "STUB_CREATED": created,
            "STUB_VIEW_RC": str(view_rc),
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    reason, pr_ref = proc.stdout.splitlines()
    return {"reason": reason, "pr_ref": pr_ref, "calls": log.read_text(encoding="utf-8")}


def test_pr_is_created_at_the_passed_version(tmp_path: Path) -> None:
    result = _create_pr(tmp_path, passed=_PASSED, remote=_PASSED, created=_PASSED)
    assert (result["reason"], result["pr_ref"]) == ("", "gh:42")
    calls = str(result["calls"]).splitlines()
    assert [call.split()[0:3] for call in calls] == [
        ["git", "-C", str(tmp_path)],
        ["kaji", "pr", "create"],
        ["kaji", "pr", "view"],
    ]
    assert "ls-remote upstream refs/heads/feat/12" in calls[0]
    assert "--base main --head feat/12" in calls[1]


@pytest.mark.parametrize(
    ("remote", "remote_ref", "remote_rc"),
    [
        (_OTHER, "refs/heads/feat/12", 0),
        ("", "", 0),
        # 一致する SHA を出した後の失敗と、末尾だけが一致する別の ref
        (_PASSED, "refs/heads/feat/12", 128),
        (_PASSED, "refs/heads/example/refs/heads/feat/12", 0),
    ],
)
def test_pr_is_not_created_unless_the_remote_is_confirmed(
    tmp_path: Path, remote: str, remote_ref: str, remote_rc: int
) -> None:
    result = _create_pr(
        tmp_path, passed=_PASSED, remote=remote, remote_ref=remote_ref, remote_rc=remote_rc
    )
    assert "No PR was created" in str(result["reason"])
    assert result["pr_ref"] == ""
    assert "kaji pr create" not in str(result["calls"])


@pytest.mark.parametrize(("created", "view_rc"), [(_OTHER, 0), ("", 0), (_PASSED, 3)])
def test_a_pr_stops_unless_its_version_is_confirmed(
    tmp_path: Path, created: str, view_rc: int
) -> None:
    result = _create_pr(tmp_path, passed=_PASSED, remote=_PASSED, created=created, view_rc=view_rc)
    assert "https://github.com/o/r/pull/42" in str(result["reason"])
    assert _PASSED in str(result["reason"])
    assert result["pr_ref"] == ""


def test_other_routes_create_the_pr_as_before(tmp_path: Path) -> None:
    result = _create_pr(tmp_path, passed="")
    assert (result["reason"], result["pr_ref"]) == ("", "gh:42")
    [call] = str(result["calls"]).splitlines()
    assert "--base main" in call and "--head" not in call


@pytest.mark.parametrize("passed", [_PASSED, ""])
def test_pr_goes_to_the_default_branch_given_by_the_workflow(tmp_path: Path, passed: str) -> None:
    """``--head`` のある dev と、ない docs・dev-small の両方で確かめる（Issue #814）。

    手で実行したときは ``tests/test_skill_pr_base_large_local.py`` が確かめる。
    """
    result = _create_pr(tmp_path, passed=passed, base="develop", remote=passed, created=passed)
    assert (result["reason"], result["pr_ref"]) == ("", "gh:42")
    calls = str(result["calls"])
    assert "kaji pr create --base develop " in calls
    assert "kaji config" not in calls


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

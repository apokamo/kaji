"""``kaji close`` の判断を検証する（Issue #721。Small）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kaji_harness.commands.parser import create_parser
from kaji_harness.errors import CloseInputError, CloseStoppedError, ConfigLoadError
from kaji_harness.issue_close import CloseReport, check_follow_up, choose_target, resolve_start
from kaji_harness.providers import PullRequest
from kaji_harness.providers.context import WorktreeNote, read_worktree_note
from kaji_harness.scripts.watch_labels import watch_declared

pytestmark = pytest.mark.small


def _pr(number: int, state: str) -> PullRequest:
    return PullRequest(
        number=number,
        url=f"https://github.com/owner/name/pull/{number}",
        state=state,  # type: ignore[arg-type]
        head_branch="refactor/721",
        head_sha="a" * 40,
        is_cross_repository=False,
    )


# ============================================================
# 対象の PR
# ============================================================


@pytest.mark.parametrize(
    ("noted", "on_branch", "expected"),
    [
        # NOTE の PR が分かる
        ("OPEN", [(1, "OPEN")], 1),
        ("OPEN", [(1, "OPEN"), (2, "MERGED")], 1),
        ("OPEN", [(1, "OPEN"), (2, "OPEN")], 1),
        ("MERGED", [(1, "MERGED")], 1),
        ("MERGED", [(1, "MERGED"), (2, "MERGED")], 1),
        ("MERGED", [(1, "MERGED"), (2, "OPEN")], None),
        ("CLOSED", [(1, "CLOSED")], None),
        ("CLOSED", [(1, "CLOSED"), (2, "OPEN")], 2),
        ("CLOSED", [(1, "CLOSED"), (2, "MERGED")], 2),
        ("CLOSED", [(1, "CLOSED"), (2, "MERGED"), (3, "OPEN")], None),
        # NOTE に PR の行がない
        (None, [], None),
        (None, [(1, "OPEN")], 1),
        (None, [(1, "MERGED")], 1),
        (None, [(1, "CLOSED")], None),
        (None, [(1, "OPEN"), (2, "CLOSED")], 1),
        (None, [(1, "OPEN"), (2, "OPEN")], None),
        (None, [(1, "MERGED"), (2, "MERGED")], None),
        (None, [(1, "MERGED"), (2, "OPEN")], None),
    ],
)
def test_choose_target(
    noted: str | None, on_branch: list[tuple[int, str]], expected: int | None
) -> None:
    noted_pr = None if noted is None else _pr(1, noted)
    prs = [_pr(number, state) for number, state in on_branch]
    if expected is None:
        with pytest.raises(CloseStoppedError, match="cannot decide which pull request"):
            choose_target(noted_pr, prs)
    else:
        assert choose_target(noted_pr, prs).number == expected


# ============================================================
# NOTE
# ============================================================

_WORKTREE = "> **Worktree**: `../kaji-refactor-721`"
_BRANCH = "> **Branch**: `refactor/721`"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize(("pr_line", "number"), [("", None), ("> **PR**: gh:730", 730)])
def test_reads_the_note(newline: str, pr_line: str, number: int | None) -> None:
    lines = ["> [!NOTE]", _WORKTREE, _BRANCH, *([pr_line] if pr_line else []), "", "本文"]
    found = read_worktree_note(newline.join(lines), "721")
    assert found == WorktreeNote("kaji-refactor-721", "refactor/721", number)


@pytest.mark.parametrize(
    "lines",
    [
        [],
        ["本文", "", "> [!NOTE]", _WORKTREE, _BRANCH],
        ["> [!NOTE]", _BRANCH],
        ["> [!NOTE]", _WORKTREE],
        ["> [!NOTE]", _WORKTREE, _WORKTREE, _BRANCH],
        ["> [!NOTE]", _WORKTREE, _BRANCH, _BRANCH],
        ["> [!NOTE]", "> **Worktree**: `../kaji-refactor-722`", "> **Branch**: `refactor/722`"],
        ["> [!NOTE]", "> **Worktree**: `../kaji-refactor-722`", _BRANCH],
        ["> [!NOTE]", "> **Worktree**: `../../kaji-refactor-721`", _BRANCH],
        ["> [!NOTE]", "> **Worktree**: `/x/kaji-refactor-721`", _BRANCH],
        ["> [!NOTE]", "> **Worktree**: `../kaji-feat-721`", _BRANCH],
        ["> [!NOTE]", "> **Worktree**: ../kaji-refactor-721", _BRANCH],
        ["> [!NOTE]", _WORKTREE, "> **Branch**: `--force/721`"],
        ["> [!NOTE]", _WORKTREE, _BRANCH, "> **PR**: soon"],
        ["> [!NOTE]", _WORKTREE, _BRANCH, "> **PR**: gh:1", "> **PR**: gh:2"],
    ],
)
def test_rejects_other_notes(lines: list[str]) -> None:
    with pytest.raises(ValueError):
        read_worktree_note("\n".join(lines), "721")


# ============================================================
# 起動の経路
# ============================================================


def _contract(directory: Path, verdict_path: Path | None = None) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "verdict-contract.json"
    payload = {
        "schema_version": 1,
        "issue_id": "721",
        "run_id": "261225000000",
        "step_id": "close",
        "attempt": 1,
        "verdict_path": str(verdict_path or directory / "verdict.yaml"),
        "valid_statuses": ["PASS", "ABORT"],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _attempt(root: Path, step: str = "close") -> Path:
    return root / "721" / "runs" / "261225000000" / "steps" / step / "attempt-001"


def test_manual_start_has_no_run() -> None:
    assert resolve_start("721", current_verdict_path=None, environ={}) is None


@pytest.mark.parametrize("with_contract", [True, False])
def test_harness_start_returns_the_run_of_the_verdict_path(
    tmp_path: Path, with_contract: bool
) -> None:
    attempt = _attempt(tmp_path)
    environ = {"KAJI_VERDICT_CONTRACT": _contract(attempt)} if with_contract else {}
    run = resolve_start("721", current_verdict_path=str(attempt / "verdict.yaml"), environ=environ)
    assert run is not None
    assert run.run_dir == attempt.parents[2]


def test_manual_is_rejected_inside_an_agent_step(tmp_path: Path) -> None:
    environ = {"KAJI_VERDICT_CONTRACT": _contract(_attempt(tmp_path))}
    with pytest.raises(CloseInputError, match="--manual is not allowed inside a kaji agent step"):
        resolve_start("721", current_verdict_path=None, environ=environ)


def test_another_verdict_path_is_rejected_inside_an_agent_step(tmp_path: Path) -> None:
    environ = {"KAJI_VERDICT_CONTRACT": _contract(_attempt(tmp_path))}
    other = _attempt(tmp_path / "other") / "verdict.yaml"
    with pytest.raises(CloseInputError, match="is not the verdict path of this step"):
        resolve_start("721", current_verdict_path=str(other), environ=environ)


@pytest.mark.parametrize("manual", [True, False])
def test_broken_contract_is_rejected(tmp_path: Path, manual: bool) -> None:
    path = _attempt(tmp_path) / "verdict.yaml"
    with pytest.raises(CloseInputError, match="verdict contract not found"):
        resolve_start(
            "721",
            current_verdict_path=None if manual else str(path),
            environ={"KAJI_VERDICT_CONTRACT": str(tmp_path / "missing.json")},
        )


@pytest.mark.parametrize("path", ["", "verdict.yaml", "/x/verdict.yaml"])
def test_malformed_verdict_path_is_rejected(path: str) -> None:
    with pytest.raises(CloseInputError):
        resolve_start("721", current_verdict_path=path, environ={})


def test_verdict_path_of_another_issue_is_rejected(tmp_path: Path) -> None:
    path = _attempt(tmp_path) / "verdict.yaml"
    with pytest.raises(CloseInputError):
        resolve_start("722", current_verdict_path=str(path), environ={})


# ============================================================
# 引き継ぎの確認
# ============================================================

_MARKER = "<!-- kaji-follow-up-issue: 731 -->"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_accepts_the_follow_up_named_by_the_only_marker(newline: str) -> None:
    body = newline.join(
        ["本文", f"例: `{_MARKER}`", "<!-- kaji-follow-up-issue: x -->", _MARKER, ""]
    )
    check_follow_up(body, "731")


@pytest.mark.parametrize(
    "body",
    [
        "本文",
        f"例: {_MARKER}",
        _MARKER.replace("731", "732"),
        f"{_MARKER}\n{_MARKER}",
        f"{_MARKER}\n{_MARKER.replace('731', '732')}",
        _MARKER.replace("issue: ", "issue: \r"),
    ],
)
def test_rejects_a_follow_up_without_its_only_marker(body: str) -> None:
    with pytest.raises(CloseStoppedError, match="exactly one follow-up marker"):
        check_follow_up(body, "731")


_ITEM = "- [ ] リリース後に確認する"


def _criteria(*lines: str, heading: str = "### ワークフロー完了後の確認項目") -> str:
    return "\n".join(["## 完了条件", "- [ ] 前の項目", heading, *lines])


@pytest.mark.parametrize(
    "body",
    [
        _criteria(_ITEM),
        _criteria(_ITEM + "\r"),
        _criteria("- [x] 済み", _ITEM),
        _criteria("#### 確認できる時期", "- 即時", "#### その他", _ITEM),
        _criteria("```", "# コード", "```", _ITEM),
        _criteria("### 次の小節", _ITEM),
        "## Completion criteria\n### Post-workflow checks\n- [ ] check later",
        "## Completion criteria\n### Post-workflow checks ###\n* [ ] check later",
    ],
)
def test_none_is_rejected_while_items_are_unchecked(body: str) -> None:
    with pytest.raises(CloseStoppedError, match="unchecked post-workflow checks"):
        check_follow_up(body, None)


@pytest.mark.parametrize(
    "body",
    [
        "本文",
        _criteria("- なし"),
        _criteria("- [x] 済み"),
        _criteria("#### 確認できる時期", _ITEM),
        _criteria("```", _ITEM, "```"),
        _criteria("~~~~", "~~~", _ITEM, "~~~~"),
        _criteria("- [x] 済み", "## 次の節", _ITEM),
        "\n".join(["## 概要", "### ワークフロー完了後の確認項目", _ITEM]),
        "\n".join(["```", _criteria(_ITEM), "```"]),
        "## 完了条件\n- [ ] 前の項目",
    ],
)
def test_none_is_accepted_when_nothing_is_left(body: str) -> None:
    check_follow_up(body, None)


# ============================================================
# [watch] の有無
# ============================================================


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", False),
        ("[provider]\ntype = 'x'\n", False),
        ("[watch]\n", True),
        ("[watch]\nunknown_new_key = 1\n[new_section]\nx = 1\n", True),
    ],
)
def test_watch_declared_ignores_other_settings(tmp_path: Path, text: str, expected: bool) -> None:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    assert watch_declared(path) is expected


@pytest.mark.parametrize("content", [b"watch = true\n", b"[watch\n", b"\xff", None])
def test_watch_declared_fails_on_unreadable_config(tmp_path: Path, content: bytes | None) -> None:
    path = tmp_path / "config.toml"
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(ConfigLoadError):
        watch_declared(path)


# ============================================================
# 出力と引数
# ============================================================


def test_report_json_of_a_finished_stage() -> None:
    report = CloseReport("721", "cleanup", 730, {"pull_result": "updated"}, next_kaji="/s/kaji")
    assert report.as_json() == {
        "issue": "721",
        "pr": 730,
        "phase": "cleanup",
        "outcome": "done",
        "results": {"pull_result": "updated"},
        "next_kaji": "/s/kaji",
        "reason": None,
        "resume": None,
    }


def test_report_json_of_a_stopped_stage() -> None:
    report = CloseReport(
        "721", "finish", 730, {}, reason="r", resume="do this", mark_done_exit_code=3
    )
    payload = report.as_json()
    assert payload["outcome"] == "stopped"
    assert (payload["reason"], payload["resume"]) == ("r", "do this")
    assert payload["mark_done_exit_code"] == 3
    assert "next_kaji" not in payload


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["merge", "721"],
        ["merge", "721", "--manual", "--current-verdict-path", "/x"],
        ["cleanup", "721"],
        ["cleanup", "721", "--pr", "0"],
        ["cleanup", "721", "--pr", "x"],
        ["finish", "721", "--pr", "1", "--manual"],
        ["finish", "721", "--pr", "1", "--follow-up", "none"],
        ["unknown", "721"],
    ],
)
def test_missing_or_conflicting_arguments_exit_2(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        create_parser().parse_args(["close", *argv])
    assert raised.value.code == 2
    assert capsys.readouterr().out == ""


def test_pr_number_is_parsed() -> None:
    args: Any = create_parser().parse_args(["close", "cleanup", "721", "--pr", "730"])
    assert args.pr == 730

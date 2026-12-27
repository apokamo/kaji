"""``kaji issue read-verdicts`` の読み取り規則と終了コード（Issue #720）。

skill の bash / jq にあった場合分けを、コメントの列を直接渡して確かめる。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from kaji_harness.commands.issue import _handle_issue_read_verdicts
from kaji_harness.errors import (
    VerdictMarkerMalformedError,
    VerdictMarkerMetaMissingError,
    VerdictMarkerNotFoundError,
)
from kaji_harness.providers import Comment
from kaji_harness.providers.github import GitHubProvider, GitHubProviderError
from kaji_harness.verdict_history import READ_RULES, read_verdicts, resolve_passed_review

pytestmark = pytest.mark.small

_Line = Callable[[str, str], str]


def _marker(step: str, status: str) -> str:
    return f"<!-- kaji-verdict: step={step} status={status} -->\n本文 {step} {status}"


def _with_meta(step: str, status: str) -> str:
    return f"<!-- kaji-verdict: step={step} status={status} attempt=a1 run=r1 -->\nmeta {step}"


def _trailing_text(step: str, status: str) -> str:
    return f"<!-- kaji-verdict: step={step} status={status} --> は例です。\n説明 {step} {status}"


def _duplicate_key(step: str, status: str) -> str:
    return f"<!-- kaji-verdict: step={step} status={status} run=r1 a=1 run=r2 -->\n説明 {step}"


_INVALID = pytest.mark.parametrize(
    "invalid", [_trailing_text, _duplicate_key], ids=["text", "dup-key"]
)


def _comments(bodies: list[str]) -> list[Comment]:
    return [
        Comment(author="a", body=body, created_at=f"2026-12-25T00:00:{i:02d}Z")
        for i, body in enumerate(bodies)
    ]


def _read(for_step: str, bodies: list[str]) -> dict[str, object]:
    return read_verdicts(_comments(bodies), for_step)


def _state(for_step: str, bodies: list[str]) -> object:
    return _read(for_step, bodies)["state"]


def _bodies(for_step: str, bodies: list[str]) -> list[str]:
    inputs = _read(for_step, bodies)["inputs"]
    assert isinstance(inputs, list)
    return [entry["body"] for entry in inputs]


def _latest_open(bodies: list[str], for_step: str = "design") -> str | None:
    entry = _read(for_step, bodies)["latest_open"]
    if entry is None:
        return None
    assert isinstance(entry, dict)
    return str(entry["body"])


# ============================================================
# 通算: final-check
# ============================================================


@pytest.mark.parametrize(
    ("bodies", "expected"),
    [
        ([], 0),
        ([_marker("implement", "PASS"), _marker("final-check", "RETRY")], 0),
        (
            [
                _marker("final-check", "BACK_IMPLEMENT"),
                _marker("implement", "PASS"),
                _marker("final-check", "RETRY"),
            ],
            1,
        ),
        (
            [
                "引用\n<!-- kaji-verdict: step=final-check status=BACK -->",
                _marker("final-check", "BACK_FALLBACK"),
                _marker("review-code", "BACK"),
                _marker("final-check", "BACK"),
                _marker("final-check", "BACK_DESIGN"),
            ],
            2,
        ),
    ],
    ids=["empty", "retry-only", "processed-back-still-counts", "quote-fallback-other-step"],
)
def test_final_check_count(bodies: list[str], expected: int) -> None:
    assert _read("final-check", bodies) == {"for": "final-check", "back_count": expected}


@_INVALID
def test_final_check_ignores_invalid_marker(invalid: _Line) -> None:
    bodies = [
        invalid("final-check", "BACK_IMPLEMENT"),
        invalid("final-check", "BACK"),
        _with_meta("final-check", "BACK_DESIGN"),
    ]
    assert _read("final-check", bodies)["back_count"] == 1


# ============================================================
# 差し戻し: implement / doc-update / design
# ============================================================

_RECEIVERS = pytest.mark.parametrize(
    ("receiver", "back"), [("implement", "BACK_IMPLEMENT"), ("doc-update", "BACK")]
)


@_RECEIVERS
def test_receiver_none_open_closed(receiver: str, back: str) -> None:
    passed, sent_back = _marker(receiver, "PASS"), _marker("final-check", back)
    none = {
        "for": receiver,
        "state": "none",
        "open_count": 0,
        "latest_open": None,
        "latest_open_after_pass": False,
    }
    assert _read(receiver, []) == none
    assert _read(receiver, [passed, _marker("final-check", "BACK_DESIGN")]) == none
    assert _read(receiver, [passed, sent_back]) == {
        "for": receiver,
        "state": "open",
        "open_count": 1,
        "latest_open": {
            "step": "final-check",
            "status": back,
            "created_at": "2026-12-25T00:00:01Z",
            "body": sent_back,
        },
        "latest_open_after_pass": True,
    }
    assert _read(receiver, [passed, sent_back, passed]) == {**none, "state": "closed"}


@_RECEIVERS
def test_receiver_checkpoint_does_not_consume(receiver: str, back: str) -> None:
    bodies = [_marker("final-check", back), _marker(receiver, "RETRY"), _marker(receiver, "ABORT")]
    assert _state(receiver, bodies) == "open"
    assert _state(receiver, [*bodies, _marker(receiver, "PASS")]) == "closed"


@_RECEIVERS
def test_receiver_ignores_back_of_other_steps(receiver: str, back: str) -> None:
    assert _state(receiver, [_marker("review-code", back)]) == "none"


@_RECEIVERS
@_INVALID
def test_receiver_ignores_invalid_marker(receiver: str, back: str, invalid: _Line) -> None:
    assert _state(receiver, [_marker("final-check", back), invalid(receiver, "PASS")]) == "open"
    assert _state(receiver, [invalid("final-check", back)]) == "none"


def test_design_consumed_final_check_back_is_closed() -> None:
    bodies = [_marker("final-check", "BACK_DESIGN"), _marker("design", "PASS")]
    assert _read("design", bodies) == {
        "for": "design",
        "state": "closed",
        "open_count": 0,
        "latest_open": None,
        "latest_open_after_pass": False,
    }


def test_design_second_send_back_is_selected() -> None:
    second = _marker("final-check", "BACK_DESIGN") + " 2 回目"
    bodies = [_marker("final-check", "BACK_DESIGN"), _marker("design", "PASS"), second]
    assert _read("design", bodies)["open_count"] == 1
    assert _latest_open(bodies) == second


def test_design_bare_back_is_never_consumed() -> None:
    """最終確認以外からの BACK は、後に design PASS があっても数え続ける（今の動作）。"""
    bodies = [
        _marker("review-code", "BACK"),
        _marker("design", "PASS"),
        _marker("final-check", "BACK_DESIGN"),
        _marker("design", "PASS"),
    ]
    assert _read("design", bodies)["open_count"] == 1
    assert _latest_open(bodies) == bodies[0]
    # final-check の BACK（BACK_DESIGN ではない）も処理済みにならない
    assert _state("design", [_marker("final-check", "BACK"), _marker("design", "PASS")]) == "open"


@pytest.mark.parametrize(
    ("verdicts", "open_count", "expected"),
    [
        ([("design", "PASS"), ("implement", "BACK")], 1, True),
        ([("design", "PASS"), ("implement", "BACK"), ("design", "PASS")], 1, False),
        ([("design", "PASS"), ("implement", "BACK"), ("design", "ABORT")], 1, True),
        (
            [
                ("design", "PASS"),
                ("implement", "BACK"),
                ("design", "PASS"),
                ("implement", "BACK"),
            ],
            2,
            True,
        ),
        ([("implement", "BACK")], 1, True),
        ([("design", "PASS")], 0, False),
    ],
    ids=["back", "handled", "abort-does-not-handle", "new-back", "no-pass", "no-back"],
)
def test_design_latest_open_after_pass(
    verdicts: list[tuple[str, str]], open_count: int, expected: bool
) -> None:
    """対応済みの差し戻しも数え続けるため、最後の design PASS より後かどうかを別に返す（Issue #763）。"""
    result = _read("design", [_marker(step, status) for step, status in verdicts])
    assert result["open_count"] == open_count
    assert result["latest_open_after_pass"] is expected


def test_design_ignores_other_statuses() -> None:
    bodies = [
        _marker("final-check", "BACK_IMPLEMENT"),
        _marker("review-poll", "BACK_FALLBACK"),
        "引用 <!-- kaji-verdict: step=final-check status=BACK_DESIGN -->",
    ]
    assert _state("design", bodies) == "none"


def test_design_repost_of_unmarked_back_is_selected() -> None:
    bodies = [
        _marker("final-check", "BACK_DESIGN") + " 1 回目",
        _marker("design", "PASS"),
        "marker 無しの差し戻し 2 回目",
    ]
    assert _read("design", bodies)["open_count"] == 0
    repost = _marker("final-check", "BACK_DESIGN") + " 2 回目の再投稿"
    assert _latest_open([*bodies, repost]) == repost


@_INVALID
def test_design_ignores_invalid_marker(invalid: _Line) -> None:
    bodies = [
        _marker("final-check", "BACK_DESIGN"),
        invalid("design", "PASS"),
        invalid("review-code", "BACK"),
    ]
    assert _read("design", bodies)["open_count"] == 1
    assert _latest_open(bodies) == bodies[0]


# ============================================================
# 再レビュー: review-ready
# ============================================================

_RR_RETRY = _marker("review-ready", "RETRY")
_FR_PASS = _marker("fix-ready", "PASS")


@pytest.mark.parametrize(
    ("bodies", "expected"),
    [
        ([], "normal"),
        ([_RR_RETRY], "normal"),
        ([_FR_PASS], "normal"),
        ([_FR_PASS, _RR_RETRY], "normal"),
        ([_RR_RETRY, _marker("fix-ready", "ABORT")], "normal"),
        ([_RR_RETRY, _FR_PASS], "rereview"),
        ([_RR_RETRY, _FR_PASS, _marker("review-ready", "PASS")], "normal"),
        ([_RR_RETRY, _FR_PASS, _marker("review-ready", "ABORT")], "normal"),
        ([_RR_RETRY, _FR_PASS, _RR_RETRY], "normal"),
        ([_RR_RETRY, _FR_PASS, _trailing_text("review-ready", "PASS")], "rereview"),
        ([_RR_RETRY, _FR_PASS, _duplicate_key("review-ready", "PASS")], "rereview"),
    ],
)
def test_review_ready_state(bodies: list[str], expected: str) -> None:
    assert _read("review-ready", bodies) == {"for": "review-ready", "state": expected}


# ============================================================
# 入力: fix-design / fix-code / dev-small
# ============================================================

_RETRY_INPUTS = pytest.mark.parametrize(
    ("for_step", "review", "verify", "fix"),
    [
        ("fix-design", "review-design", "verify-design", "fix-design"),
        ("fix-code", "review-code", "verify-code", "fix-code"),
        ("fix-change", "review-change", "verify-change", "fix-change"),
    ],
)


@_RETRY_INPUTS
def test_fix_input_selects_latest_retry(for_step: str, review: str, verify: str, fix: str) -> None:
    bodies = [
        _marker(review, "RETRY"),
        _marker(fix, "PASS"),
        _marker(verify, "RETRY"),
        _marker(fix, "PASS"),
        _marker(verify, "PASS"),
        _marker("review-poll", "RETRY"),
    ]
    assert _bodies(for_step, bodies) == [bodies[2]]


@_RETRY_INPUTS
@_INVALID
def test_fix_input_ignores_invalid_marker(
    for_step: str, review: str, verify: str, fix: str, invalid: _Line
) -> None:
    bodies = [_with_meta(review, "RETRY"), invalid(verify, "RETRY")]
    assert _bodies(for_step, bodies) == [bodies[0]]


@pytest.mark.parametrize(
    "for_step", ["fix-design", "fix-code", "fix-change", "review-change", "verify-change"]
)
def test_required_input_missing(for_step: str) -> None:
    with pytest.raises(VerdictMarkerNotFoundError):
        _read(for_step, ["marker の無い報告", _marker("design", "PASS")])


def test_change_first_run_has_no_input() -> None:
    assert _read("change", [_marker("change", "PASS")]) == {"for": "change", "inputs": []}


def test_change_selects_latest_retry() -> None:
    bodies = [_marker("change", "RETRY") + " 1", _marker("change", "RETRY") + " 2"]
    assert _bodies("change", bodies) == [bodies[1]]


def test_review_change_selects_latest_pass() -> None:
    bodies = [
        _marker("change", "PASS") + " 1",
        _marker("change", "PASS") + " 2",
        _marker("change", "RETRY"),
    ]
    assert _bodies("review-change", bodies) == [bodies[1]]


def test_verify_change_returns_pass_then_retry() -> None:
    fixed, retry = _marker("fix-change", "PASS"), _marker("review-change", "RETRY")
    result = _read("verify-change", [_marker("review-change", "RETRY") + " old", retry, fixed])
    assert result == {
        "for": "verify-change",
        "inputs": [
            {
                "step": "fix-change",
                "status": "PASS",
                "created_at": "2026-12-25T00:00:02Z",
                "body": fixed,
            },
            {
                "step": "review-change",
                "status": "RETRY",
                "created_at": "2026-12-25T00:00:01Z",
                "body": retry,
            },
        ],
    }


@pytest.mark.parametrize(
    "body", [_marker("fix-change", "PASS"), _marker("review-change", "RETRY")], ids=["fix", "retry"]
)
def test_verify_change_requires_both(body: str) -> None:
    with pytest.raises(VerdictMarkerNotFoundError):
        _read("verify-change", [body])


@pytest.mark.parametrize(
    ("for_step", "step", "status"),
    [
        ("change", "change", "RETRY"),
        ("fix-change", "verify-change", "RETRY"),
        ("review-change", "change", "PASS"),
    ],
)
def test_dev_small_follows_marker_grammar(for_step: str, step: str, status: str) -> None:
    """以前の固定文字列の照合から変わる 2 点: metadata 付きは選び、後ろに文字が続く行は選ばない。"""
    meta = _with_meta(step, status)
    assert _bodies(for_step, [meta, _trailing_text(step, status)]) == [meta]


# ============================================================
# 入力: fix-ready（最新の候補 1 件だけを見る）
# ============================================================


def test_fix_ready_returns_latest_retry() -> None:
    bodies = [_RR_RETRY + " old", _marker("review-ready", "PASS"), _RR_RETRY + " new"]
    assert _bodies("fix-ready", bodies) == [bodies[2]]
    assert _bodies("fix-ready", [_with_meta("review-ready", "RETRY")])


@pytest.mark.parametrize(
    "other",
    [
        _marker("fix-ready", "PASS"),
        _marker("review-readyx", "PASS"),
        f"## 作業報告\n{_marker('review-ready', 'PASS')}",
    ],
)
def test_fix_ready_ignores_non_candidates(other: str) -> None:
    assert _bodies("fix-ready", [_RR_RETRY, other]) == [_RR_RETRY]


@pytest.mark.parametrize("bodies", [[], ["## レディネスレビュー\n\n### 指摘事項\n- x"]])
def test_fix_ready_without_marker(bodies: list[str]) -> None:
    with pytest.raises(VerdictMarkerNotFoundError):
        _read("fix-ready", bodies)


@pytest.mark.parametrize("status", ["PASS", "ABORT", "BACK"])
def test_fix_ready_latest_not_retry(status: str) -> None:
    with pytest.raises(VerdictMarkerNotFoundError, match=status):
        _read("fix-ready", [_RR_RETRY, _marker("review-ready", status)])


@pytest.mark.parametrize(
    "first_line",
    [
        "<!-- kaji-verdict: step=review-ready status=RETRY",
        "<!-- kaji-verdict: step=review-ready -->",
        "<!-- kaji-verdict: step=review-ready status=RETRY Key=v -->",
        "<!-- kaji-verdict: step=review-ready status=RETRY key=v key=w -->",
        "<!-- kaji-verdict: step=review-ready status=RETRY key=v key=v -->",
        "<!-- kaji-verdict: step=review-ready status=RETRY key=a=b -->",
        "<!-- kaji-verdict: step=review-ready status=retry -->",
        "<!-- kaji-verdict: step=review-ready status=RETRY --> extra",
        "<!-- kaji-verdict: step=review-ready status=RETRY -->\r",
    ],
)
def test_fix_ready_malformed_latest_never_falls_back(first_line: str) -> None:
    with pytest.raises(VerdictMarkerMalformedError) as excinfo:
        _read("fix-ready", [_RR_RETRY, f"{first_line}\nbroken"])
    assert repr(first_line) in str(excinfo.value)


# ============================================================
# 1 行目の境界
# ============================================================


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("", 0),
        ("\n<!-- kaji-verdict: step=final-check status=BACK -->", 0),
        ("<!-- kaji-verdict: step=final-check status=BACK -->", 1),
        ("<!-- kaji-verdict: step=final-check status=BACK -->\r\n本文", 1),
        ("<!-- kaji-verdict: step=final-check status=BACK -->\r\r\n本文", 0),
        ("<!-- kaji-verdict: step=final-check status=BACK -->\u2028本文", 0),
        ("<!-- kaji-verdict: step=final-check status=BACK -->\x0b本文", 0),
        (" <!-- kaji-verdict: step=final-check status=BACK -->", 0),
    ],
)
def test_first_line_boundary(body: str, expected: int) -> None:
    assert _read("final-check", [body])["back_count"] == expected


# ============================================================
# CLI: 引数・終了コード・出力
# ============================================================


class _Provider(GitHubProvider):
    """検証付きの取得だけを in-memory に置き換える。ほかの取得を使えば失敗する。"""

    def __init__(self, tmp_path: Path, bodies: list[str], error: Exception | None = None) -> None:
        super().__init__(repo="owner/name", repo_root=tmp_path)
        self.bodies = bodies
        self.error = error
        self.requested: list[str] = []

    def list_issue_comments_strict(self, issue_id: str) -> list[Comment]:
        self.requested.append(issue_id)
        if self.error is not None:
            raise self.error
        return _comments(self.bodies)

    def list_issue_comments_all(self, issue_id: str) -> list[Comment]:
        raise AssertionError("read-verdicts must use the strict fetch")


def test_cli_success_prints_one_json_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = _Provider(tmp_path, [_marker("review-code", "RETRY")])
    assert _handle_issue_read_verdicts(provider, ["gh:12", "--for", "fix-code"]) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert json.loads(out)["inputs"][0]["body"] == _marker("review-code", "RETRY")
    assert provider.requested == ["12"]


@pytest.mark.parametrize("for_step", sorted(READ_RULES))
def test_cli_fetch_failure_is_never_an_empty_history(
    for_step: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = _Provider(tmp_path, [], GitHubProviderError("boom"))
    assert _handle_issue_read_verdicts(provider, ["12", "--for", for_step]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "boom" in captured.err


@pytest.mark.parametrize(
    ("for_step", "bodies", "code", "message"),
    [
        ("fix-code", [], 4, "review-code"),
        ("fix-ready", [_marker("review-ready", "PASS")], 4, "PASS"),
        ("fix-ready", ["<!-- kaji-verdict: step=review-ready broken"], 5, "broken"),
    ],
)
def test_cli_rule_failures(
    for_step: str,
    bodies: list[str],
    code: int,
    message: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = _handle_issue_read_verdicts(_Provider(tmp_path, bodies), ["12", "--for", for_step])
    captured = capsys.readouterr()
    assert (rc, captured.out) == (code, "")
    assert message in captured.err


@pytest.mark.parametrize("args", [["12", "--for", "review-code"], ["12"], ["--for", "design"]])
def test_cli_usage_error(
    args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = _Provider(tmp_path, [])
    with pytest.raises(SystemExit) as excinfo:
        _handle_issue_read_verdicts(provider, args)
    assert excinfo.value.code == 2
    assert capsys.readouterr().out == ""
    assert provider.requested == []


def test_cli_invalid_issue_id(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    provider = _Provider(tmp_path, [])
    assert _handle_issue_read_verdicts(provider, ["abc/def", "--for", "design"]) == 2
    assert capsys.readouterr().out == ""
    assert provider.requested == []


def test_cli_never_reads_the_artifact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attempt = tmp_path / ".kaji-artifacts/12/runs/260903210335/steps/review-code/attempt-001"
    attempt.mkdir(parents=True)
    verdict = attempt / "verdict.yaml"
    verdict.write_text("status: RETRY\nreason: r\nevidence: e\nsuggestion: ''\n", encoding="utf-8")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict))
    rc = _handle_issue_read_verdicts(_Provider(tmp_path, []), ["12", "--for", "fix-code"])
    assert rc == 4


# ============================================================
# 合格した版と、照合した完了条件（Issue #800）
# ============================================================


def _passed(step: str, status: str = "PASS", **meta: str) -> str:
    fields = "".join(f" {key}={value}" for key, value in sorted(meta.items()))
    return f"<!-- kaji-verdict: step={step} status={status}{fields} -->\n本文"


_REVIEW_PASS = _passed("review-code", head="aaa", criteria="c1")
_REVIEW_RETRY = _passed("review-code", "RETRY", criteria="c1")
_VERIFY_PASS = _passed("verify-code", head="bbb")


@pytest.mark.parametrize(
    ("bodies", "head", "criteria"),
    [
        pytest.param([_REVIEW_PASS], "aaa", "c1", id="review"),
        pytest.param([_REVIEW_RETRY, _VERIFY_PASS], "bbb", "c1", id="verify"),
        pytest.param(
            [
                _REVIEW_RETRY,
                _passed("verify-code", "RETRY"),
                _marker("fix-code", "PASS"),
                _VERIFY_PASS,
            ],
            "bbb",
            "c1",
            id="second-verify",
        ),
        pytest.param(
            [_REVIEW_RETRY, _VERIFY_PASS, _passed("review-code", head="ccc", criteria="c2")],
            "ccc",
            "c2",
            id="reviewed-again",
        ),
        pytest.param(
            [_REVIEW_PASS, _marker("pr", "RETRY"), _marker("final-check", "PASS"), "説明"],
            "aaa",
            "c1",
            id="other-steps-after-it",
        ),
        pytest.param([_REVIEW_PASS.replace("\n", "\r\n")], "aaa", "c1", id="crlf"),
    ],
)
def test_passed_review(bodies: list[str], head: str, criteria: str) -> None:
    passed = resolve_passed_review(_comments(bodies))
    assert (passed.head, passed.criteria) == (head, criteria)


@pytest.mark.parametrize(
    ("bodies", "error", "message"),
    [
        pytest.param([], VerdictMarkerNotFoundError, "no verdict marker", id="empty"),
        pytest.param(
            [_marker("review-change", "PASS"), _marker("final-check", "PASS")],
            VerdictMarkerNotFoundError,
            "no verdict marker",
            id="only-other-routes",
        ),
        pytest.param(
            [_REVIEW_PASS, _passed("review-code", "RETRY", criteria="c1")],
            VerdictMarkerNotFoundError,
            "review-code.*RETRY",
            id="retry-after-pass",
        ),
        pytest.param(
            [_REVIEW_PASS, _passed("verify-code", "ABORT")],
            VerdictMarkerNotFoundError,
            "verify-code.*ABORT",
            id="abort-after-pass",
        ),
        pytest.param(
            [_REVIEW_PASS, _trailing_text("verify-code", "PASS")],
            VerdictMarkerMalformedError,
            "verify-code",
            id="malformed-latest",
        ),
        pytest.param(
            [_passed("review-code", criteria="c1")],
            VerdictMarkerMetaMissingError,
            "head",
            id="no-head",
        ),
        pytest.param(
            [_passed("review-code", head="aaa")],
            VerdictMarkerMetaMissingError,
            "criteria",
            id="no-criteria",
        ),
        pytest.param(
            [_REVIEW_PASS, _passed("review-code", "RETRY"), _VERIFY_PASS],
            VerdictMarkerMetaMissingError,
            "criteria",
            id="latest-review-without-criteria",
        ),
        pytest.param([_VERIFY_PASS], VerdictMarkerNotFoundError, "review-code", id="only-verify"),
        pytest.param(
            [_REVIEW_PASS, _duplicate_key("review-code", "RETRY"), _VERIFY_PASS],
            VerdictMarkerMalformedError,
            "review-code",
            id="malformed-review",
        ),
    ],
)
def test_no_passed_review(bodies: list[str], error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        resolve_passed_review(_comments(bodies))


# ============================================================
# --for review: 合格した版を、始める step が読む（Issue #812）
# ============================================================


def _posted_at(position: int) -> str:
    return f"2026-12-25T00:00:{position:02d}Z"


@pytest.mark.parametrize(
    ("bodies", "position", "step", "head"),
    [
        pytest.param([_REVIEW_PASS], 0, "review-code", "aaa", id="review"),
        pytest.param([_REVIEW_RETRY, _VERIFY_PASS, "説明"], 1, "verify-code", "bbb", id="verify"),
        pytest.param(
            [_REVIEW_PASS, _VERIFY_PASS, _passed("review-code", head="ccc", criteria="c2")],
            2,
            "review-code",
            "ccc",
            id="reviewed-again",
        ),
        pytest.param([_REVIEW_PASS, _REVIEW_PASS], 1, "review-code", "aaa", id="latest-of-same"),
    ],
)
def test_review_reads_the_passed_verdict(
    bodies: list[str], position: int, step: str, head: str
) -> None:
    """選んだ判定そのものを返す。``head`` だけでなく、本文と時刻も同じコメントのものである。"""
    assert _read("review", bodies) == {
        "for": "review",
        "passed": {
            "step": step,
            "status": "PASS",
            "created_at": _posted_at(position),
            "body": bodies[position],
            "head": head,
        },
        "reason": None,
    }


@pytest.mark.parametrize(
    ("bodies", "reason"),
    [
        pytest.param([], "no verdict marker", id="empty"),
        pytest.param(
            [_marker("review-change", "PASS"), _marker("doc-review", "PASS")],
            "no verdict marker",
            id="only-other-routes",
        ),
        pytest.param([_REVIEW_PASS, _REVIEW_RETRY], "review-code.*RETRY", id="retry-after-pass"),
        pytest.param(
            [_REVIEW_PASS, _passed("verify-code", "ABORT")],
            "verify-code.*ABORT",
            id="abort-after-pass",
        ),
        pytest.param(
            [_REVIEW_PASS, _trailing_text("verify-code", "PASS")],
            "verify-code.*malformed",
            id="malformed-latest",
        ),
        pytest.param(
            [_REVIEW_PASS, _passed("review-code", criteria="c1")], "head", id="latest-without-head"
        ),
        pytest.param([_passed("review-code", head="aaa")], "criteria", id="no-criteria"),
    ],
)
def test_review_without_a_passed_version_tells_the_reason(bodies: list[str], reason: str) -> None:
    """合格した版がないのは正常な結果で、古い合格には戻らない。"""
    result = _read("review", bodies)
    assert (result["for"], result["passed"]) == ("review", None)
    assert re.search(reason, str(result["reason"]))


def test_cli_review_without_a_passed_version_succeeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = _Provider(tmp_path, [_REVIEW_PASS, _REVIEW_RETRY])
    assert _handle_issue_read_verdicts(provider, ["12", "--for", "review"]) == 0
    captured = capsys.readouterr()
    assert captured.out.count("\n") == 1
    assert json.loads(captured.out)["passed"] is None
    assert captured.err == ""


def test_cli_review_never_reads_the_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    attempt = tmp_path / ".kaji-artifacts/12/runs/260903210335/steps/review-code/attempt-001"
    attempt.mkdir(parents=True)
    verdict = attempt / "verdict.yaml"
    verdict.write_text("status: PASS\nreason: r\nevidence: e\nsuggestion: ''\n", encoding="utf-8")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict))
    assert _handle_issue_read_verdicts(_Provider(tmp_path, []), ["12", "--for", "review"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is None

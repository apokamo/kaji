"""Small tests: timing, markers, checklist, judgement validation, ops, plan (Issue #546)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import date

import pytest

from kaji_harness.scripts.maintainer_sweep.checklist import (
    ChecklistError,
    check_items,
    parse_checklist,
    verify_only_items_changed,
)
from kaji_harness.scripts.maintainer_sweep.collect import find_followup_parent
from kaji_harness.scripts.maintainer_sweep.github import (
    SweepGitHub,
    SweepGitHubError,
    TimelineItem,
)
from kaji_harness.scripts.maintainer_sweep.models import Collected, Op
from kaji_harness.scripts.maintainer_sweep.table import (
    build_ops,
    comment_body,
    plan_sha256,
    render_table,
    validate_judgements,
)
from kaji_harness.scripts.maintainer_sweep.timing import judge_line, judge_timing
from tests.maintainer_sweep_helpers import (
    TODAY,
    K,
    followup_body,
    make_collected,
    make_followup,
    make_incident,
)

pytestmark = pytest.mark.small


def _closed(state: bool | None) -> Callable[[int], bool | None]:
    return lambda number: state


def _judge(line: str, *, closed: bool | None = True, published: bool = True) -> str:
    return judge_line(line, TODAY, lambda n: closed, lambda tag: published).status


# --------------------------------------------------------------------------- timing


@pytest.mark.parametrize(
    ("line", "closed", "published", "expected"),
    [
        ("- 即時", True, True, "due"),
        ("- 日付: 2026-12-13 以降", True, True, "due"),
        ("- 日付: 2026-12-14 以降", True, True, "not_yet"),
        ("- close: #546 の close の後", True, True, "due"),
        ("- close: #546 の close の後", False, True, "not_yet"),
        ("- close: #546 の close の後", None, True, "unknown"),
        ("- release: v0.25.0 の後", True, True, "due"),
        ("- release: v0.25.0 の後", True, False, "not_yet"),
        ("- その他: 利用側で確認できた後", True, True, "unknown"),
        ("- 営業日: 3 日後", True, True, "unknown"),
        ("- close: #546 の close の後（見回りの導入後）", False, True, "not_yet"),
        ("- 即時（注記）", True, True, "due"),
    ],
)
def test_judge_line_forms(line: str, closed: bool | None, published: bool, expected: str) -> None:
    assert _judge(line, closed=closed, published=published) == expected


def test_timing_and_of_lines() -> None:
    def judge(lines: list[str], closed: bool = True) -> str:
        return judge_timing(followup_body(lines), TODAY, lambda n: closed, lambda t: True).status

    assert judge(["- 即時", "- close: #1 の close の後"]) == "due"
    assert judge(["- 即時", "- close: #1 の close の後"], closed=False) == "not_yet"
    assert judge(["- その他: x", "- 即時"]) == "unknown"
    assert judge(["- その他: x", "- close: #1 の close の後"], closed=False) == "not_yet"


def test_timing_without_section_or_lines_is_unspecified() -> None:
    assert judge_timing(followup_body(None), TODAY, _closed(True), lambda t: True).status == (
        "unspecified"
    )
    assert judge_timing(followup_body([]), TODAY, _closed(True), lambda t: True).status == (
        "unspecified"
    )


def test_timing_reads_japanese_heading_and_rejects_duplicates() -> None:
    body = followup_body(["- 即時"], heading="## 確認できる時期")
    assert judge_timing(body, TODAY, _closed(True), lambda t: True).status == "due"
    dup = body + "\n## When it can be checked\n\n- 即時\n"
    timing = judge_timing(dup, TODAY, _closed(True), lambda t: True)
    assert timing.status == "unknown"
    assert "duplicated" in timing.detail


def test_timing_resolvers_not_called_without_need() -> None:
    def boom(_: object) -> bool:
        raise AssertionError("resolver must not be called")

    assert judge_timing(followup_body(["- 即時"]), TODAY, boom, boom).status == "due"


# --------------------------------------------------------------------------- marker


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("<!-- kaji-follow-up-parent: #12 -->\nbody", 12),
        ("x\r\n<!-- kaji-follow-up-parent: #12 -->\r\nbody", 12),
        ("| `<!-- kaji-follow-up-parent: #12 -->` |", None),
        ("see `<!-- kaji-follow-up-parent: #12 -->`", None),
        ("<!-- kaji-follow-up-parent: #12 --> trailing", None),
        ("<!-- kaji-follow-up-parent: #abc -->", None),
        ("<!-- kaji-follow-up-parent: #1\r2 -->", None),
        ("no marker", None),
    ],
)
def test_followup_marker_whole_line_only(body: str, expected: int | None) -> None:
    assert find_followup_parent(body) == expected


# --------------------------------------------------------------------------- checklist


def test_checklist_numbering_and_check() -> None:
    body = followup_body(["- 即時"], items=["- [ ] a", "- [x] b", "- [ ] c"])
    checklist = parse_checklist(body)
    assert [(i.number, i.checked, i.text) for i in checklist.items] == [
        (1, False, "a"),
        (2, True, "b"),
        (3, False, "c"),
    ]
    new = check_items(body, [3])
    assert "- [x] c" in new and "- [ ] a" in new
    verify_only_items_changed(body, new, [3])


def test_checklist_keeps_crlf() -> None:
    body = followup_body(["- 即時"]).replace("\n", "\r\n")
    new = check_items(body, [1])
    assert new == body.replace("- [ ] first check", "- [x] first check", 1)


def test_checklist_rejects_checked_or_missing_items() -> None:
    body = followup_body(["- 即時"], items=["- [x] a", "- [ ] b"])
    with pytest.raises(ChecklistError, match="already checked"):
        check_items(body, [1])
    with pytest.raises(ChecklistError, match="does not exist"):
        check_items(body, [3])


def test_verify_rejects_other_changes() -> None:
    body = followup_body(["- 即時"])
    tampered = check_items(body, [1]).replace("parent", "PARENT")
    with pytest.raises(ChecklistError):
        verify_only_items_changed(body, tampered, [1])


def test_checklist_duplicated_or_missing_section_is_error() -> None:
    body = followup_body(["- 即時"])
    assert parse_checklist(body + "\n## 未完了の確認項目\n\n- [ ] z\n").error is not None
    assert parse_checklist("no sections").error is not None
    japanese = followup_body(["- 即時"], items_heading="## 未完了の確認項目")
    assert parse_checklist(japanese).error is None


# --------------------------------------------------------------------------- judgements


def _fu(action: str, **extra: object) -> dict[str, object]:
    return {"check": "読んで確かめた", "action": action, **extra}


def _violations(collected: Collected, raw: dict[int, dict[str, object]]) -> list[str]:
    return validate_judgements(collected, raw)[1]


def test_missing_and_extra_judgements_are_listed_together() -> None:
    collected = make_collected([make_followup(1), make_followup(2)])
    violations = _violations(collected, {1: _fu("none"), 9: _fu("none")})
    assert any("#2: missing" in v for v in violations)
    assert any("#9: not a collected" in v for v in violations)


def test_not_yet_allows_only_none() -> None:
    body = followup_body(["- close: #5 の close の後"])
    collected = make_collected([make_followup(1, body, closed={5: False})])
    assert _violations(collected, {1: _fu("progress-comment")})
    assert not _violations(collected, {1: _fu("none")})


def test_timing_override_rules() -> None:
    other = followup_body(["- その他: 利用側で確認"])
    collected = make_collected([make_followup(1, other), make_followup(2)])
    violations = _violations(collected, {1: _fu("none"), 2: _fu("none")})
    assert any("#1: timing is unknown; timing_override is required" in v for v in violations)
    override = {"status": "due", "reason": "利用側で確認済み"}
    assert not _violations(
        collected, {1: _fu("progress-comment", timing_override=override), 2: _fu("none")}
    )
    assert _violations(
        collected,
        {1: _fu("none", timing_override=override), 2: _fu("none", timing_override=override)},
    )
    empty = {"status": "due", "reason": "  "}
    assert _violations(collected, {1: _fu("none", timing_override=empty), 2: _fu("none")})


def test_close_and_check_only_items() -> None:
    collected = make_collected([make_followup(1)])
    assert not _violations(collected, {1: _fu("close", items=[1, 2])})
    assert _violations(collected, {1: _fu("close", items=[1])})
    assert not _violations(collected, {1: _fu("check-only", items=[2])})
    assert _violations(collected, {1: _fu("check-only", items=[])})
    assert _violations(collected, {1: _fu("check-only", items=[3])})
    assert _violations(collected, {1: _fu("progress-comment", items=[1])})


def test_human_tasks_cannot_be_checked() -> None:
    collected = make_collected([make_followup(1)])
    task = [{"items": [2], "who": "保守者", "what": "Herdr で動かす"}]
    assert not _violations(collected, {1: _fu("check-only", items=[1], human_tasks=task)})
    assert any(
        "human_tasks" in v
        for v in _violations(collected, {1: _fu("check-only", items=[2], human_tasks=task)})
    )


def test_checklist_error_blocks_close() -> None:
    collected = make_collected(
        [
            make_followup(
                1, "<!-- kaji-follow-up-parent: #1 -->\n## When it can be checked\n\n- 即時\n"
            )
        ]
    )
    assert _violations(collected, {1: _fu("close", items=[])})


def _inc(proposal: str, action: str, **extra: object) -> dict[str, object]:
    return {"check": "再発なし", "proposal": proposal, "action": action, **extra}


def test_incident_resolved_transition_from_mitigated_upstream() -> None:
    collected = make_collected([make_incident(7)])
    ok = {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]}
    assert not _violations(collected, {7: _inc("close-with-basis", "close", labels=ok)})
    cause = {"add": [f"{K}:cause:internal"], "remove": [f"{K}:cause:upstream"]}
    assert not _violations(collected, {7: _inc("close-with-basis", "close", labels=cause)})


@pytest.mark.parametrize(
    "labels",
    [
        {"add": [f"{K}:resolved"]},  # two status labels remain
        {"add": [f"{K}:mitigated"]},  # already on the Issue
        {"remove": [f"{K}:resolved"]},  # not on the Issue
        {"add": ["type:bug"]},  # keep axis
        {"remove": [K]},  # kind label
        {"add": [f"{K}:cause:transient"], "remove": [f"{K}:cause:upstream"]},
        {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated", f"{K}:cause:upstream"]},
    ],
)
def test_incident_label_transition_rejections(labels: dict[str, list[str]]) -> None:
    collected = make_collected([make_incident(7)])
    assert _violations(collected, {7: _inc("close-with-basis", "close", labels=labels)})


def test_incident_initial_status_and_transient_must_go() -> None:
    issue = make_incident(7, [K, f"{K}:investigating", f"{K}:cause:transient"])
    collected = make_collected([issue])
    keep = {"add": [f"{K}:resolved", f"{K}:cause:internal"]}
    assert _violations(collected, {7: _inc("close-with-basis", "close", labels=keep)})
    swap = {
        "add": [f"{K}:resolved", f"{K}:cause:internal"],
        "remove": [f"{K}:investigating", f"{K}:cause:transient"],
    }
    assert not _violations(collected, {7: _inc("close-with-basis", "close", labels=swap)})


def test_incident_label_must_exist_on_repo() -> None:
    issue = make_incident(7)
    collected = make_collected([issue]).model_copy(update={"labels": [K]})
    ok = {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]}
    assert any(
        "does not exist" in v
        for v in _violations(collected, {7: _inc("close-with-basis", "close", labels=ok)})
    )


def test_incident_cycle_and_merge_rules() -> None:
    collected = make_collected([make_incident(7)])
    assert _violations(collected, {7: _inc("incident-cycle", "close")})
    assert not _violations(collected, {7: _inc("incident-cycle", "none")})
    assert _violations(collected, {7: _inc("merge", "close", merge_into=7)})
    assert _violations(collected, {7: _inc("merge", "close")})
    assert not _violations(collected, {7: _inc("merge", "close", merge_into=3)})


@pytest.mark.parametrize("target", [0, -5])
def test_merge_into_must_be_a_positive_issue_number(target: int) -> None:
    collected = make_collected([make_incident(7)])
    violations = _violations(collected, {7: _inc("merge", "close", merge_into=target)})
    assert any("merge_into" in v for v in violations)


def test_unknown_fields_are_rejected() -> None:
    collected = make_collected([make_followup(1)])
    assert _violations(collected, {1: _fu("none", surprise=True)})


# --------------------------------------------------------------------------- ops


def _ops(
    collected: Collected, raw: dict[int, dict[str, object]], comments: dict[int, str]
) -> list[Op]:
    judgements, violations = validate_judgements(collected, raw)
    assert violations == []
    ops, violations = build_ops(collected, judgements, comments)
    assert violations == []
    return ops


def test_op_order_per_row_kind() -> None:
    collected = make_collected(
        [make_followup(1), make_followup(2), make_followup(3), make_incident(7), make_incident(8)]
    )
    raw: dict[int, dict[str, object]] = {
        1: _fu("close", items=[1, 2]),
        2: _fu("check-only", items=[1]),
        3: _fu("progress-comment"),
        7: _inc(
            "close-with-basis",
            "close",
            labels={"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]},
        ),
        8: _inc("merge", "close", merge_into=7),
    }
    ops = _ops(collected, raw, {n: f"comment {n}" for n in raw})
    assert [(op.seq, op.issue, op.op) for op in ops] == [
        (1, 1, "comment"),
        (2, 1, "check-items"),
        (3, 1, "close"),
        (4, 1, "mark-done"),
        (5, 2, "comment"),
        (6, 2, "check-items"),
        (7, 3, "comment"),
        (8, 7, "comment"),
        (9, 7, "labels"),
        (10, 7, "close"),
        (11, 8, "comment"),
        (12, 8, "close"),
    ]
    assert ops[1].body_sha256 == collected.issue(1).body_sha256
    assert ops[0].updated_at == collected.issue(1).updated_at
    assert ops[11].close_reason == "not planned"
    assert ops[8].labels_before == [f"{K}:cause:upstream", f"{K}:mitigated"]
    assert ops[8].labels_after == [f"{K}:cause:upstream", f"{K}:resolved"]


def test_no_mark_done_without_watch_and_no_labels_without_change() -> None:
    issue = make_incident(7, [K, f"{K}:resolved", f"{K}:cause:upstream"])
    collected = make_collected([make_followup(1), issue], watch_declared=False)
    raw: dict[int, dict[str, object]] = {
        1: _fu("close", items=[1, 2]),
        7: _inc("close-with-basis", "close"),
    }
    ops = _ops(collected, raw, {1: "c1", 7: "c7"})
    assert [op.op for op in ops] == ["comment", "check-items", "close", "comment", "close"]


def test_excluded_and_none_rows_have_no_ops() -> None:
    collected = make_collected([make_followup(1), make_incident(7)])
    raw: dict[int, dict[str, object]] = {
        1: _fu("close", items=[1, 2], excluded=True),
        7: _inc("incident-cycle", "none"),
    }
    assert _ops(collected, raw, {}) == []
    judgements, _ = validate_judgements(collected, raw)
    table = render_table(collected, judgements, [])
    assert "excluded (proposal: close)" in table
    assert "`/kaji-incident-cycle 7`" in table


def test_missing_comment_file_is_violation() -> None:
    collected = make_collected([make_followup(1)])
    judgements, _ = validate_judgements(collected, {1: _fu("progress-comment")})
    _, violations = build_ops(collected, judgements, {1: "  \n"})
    assert violations == ["#1: comments/1.md is missing or empty"]


# --------------------------------------------------------------------------- plan


def _plan_sha(
    collected: Collected, raw: dict[int, dict[str, object]], comments: dict[int, str]
) -> str:
    judgements, violations = validate_judgements(collected, raw)
    assert violations == []
    ops, _ = build_ops(collected, judgements, comments)
    return plan_sha256(collected, ops, comments, render_table(collected, judgements, ops))


def test_table_columns_warning_and_blocks() -> None:
    collected = make_collected([make_followup(1)])
    task = [{"items": [2], "who": "保守者", "what": "Herdr で起動する"}]
    raw: dict[int, dict[str, object]] = {
        1: _fu("check-only", items=[1], alternative="CLI で代わりに確かめた", human_tasks=task)
    }
    judgements, _ = validate_judgements(collected, raw)
    ops, _ = build_ops(collected, judgements, {1: "c"})
    table = render_table(collected, judgements, ops)
    assert table.splitlines()[0] == (
        "| Kind | Issue / title | Timing | Check result | Alternative means / scope | Proposal | Ops after approval |"
    )
    assert "⚠ CLI で代わりに確かめた" in table
    assert "保守者 — Herdr で起動する" in table
    assert "comment → check-items [1]" in table


def test_plan_sha_is_deterministic_and_sensitive() -> None:
    collected = make_collected([make_followup(1), make_incident(7)])
    labels = {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]}
    raw: dict[int, dict[str, object]] = {
        1: _fu("check-only", items=[1]),
        7: _inc("close-with-basis", "close", labels=labels),
    }
    comments = {1: "evidence", 7: "basis"}
    base = _plan_sha(collected, raw, comments)
    assert base == _plan_sha(collected, raw, comments)
    cause_labels = {
        "add": [f"{K}:resolved", f"{K}:cause:internal"],
        "remove": [f"{K}:mitigated", f"{K}:cause:upstream"],
    }
    variants: list[tuple[dict[int, dict[str, object]], dict[int, str]]] = [
        ({**raw, 1: _fu("check-only", items=[2])}, comments),
        ({**raw, 1: _fu("check-only", items=[1], alternative="x")}, comments),
        ({**raw, 1: {"check": "読んで確かめた!", "action": "check-only", "items": [1]}}, comments),
        ({**raw, 7: _inc("close-with-basis", "close", labels=cause_labels)}, comments),
        ({**raw, 7: _inc("merge", "close", merge_into=3)}, comments),
        (raw, {1: "evidence!", 7: "basis"}),
    ]
    for variant_raw, variant_comments in variants:
        assert _plan_sha(collected, variant_raw, variant_comments) != base


def test_comment_body_carries_hidden_marker() -> None:
    body = comment_body("evidence\n\n", "s-1", 3)
    assert body == "evidence\n\n<!-- kaji-maintainer-sweep: sweep=s-1 seq=3 -->\n"
    assert "kaji-verdict" not in body


def test_date_today_threshold() -> None:
    line = judge_line("- 日付: 2026-12-13 以降", date(2026, 12, 12), _closed(True), lambda t: True)
    assert line.status == "not_yet"


# --------------------------------------------------------------------------- timeline (#708)


def _timeline(items: list[dict[str, object]]) -> list[TimelineItem]:
    def runner(args: list[str]) -> subprocess.CompletedProcess[str]:
        assert args[-1] == "repos/owner/name/issues/10/timeline?per_page=100"
        return subprocess.CompletedProcess(args, 0, json.dumps([items]), "")

    return SweepGitHub("owner/name", runner=runner).list_timeline(10)


def test_timeline_uses_the_edit_time_of_a_comment() -> None:
    created, edited = "2026-12-13T00:00:00Z", "2026-12-13T00:01:00Z"
    items: list[dict[str, object]] = [
        {"event": "labeled", "created_at": created},
        {"event": "commented", "created_at": created, "updated_at": edited, "html_url": "u"},
    ]
    assert _timeline(items) == [
        TimelineItem(event="labeled", at=created, url=""),
        TimelineItem(event="commented", at=edited, url="u"),
    ]


def test_timeline_item_without_time_is_an_error() -> None:
    with pytest.raises(SweepGitHubError, match="has no time"):
        _timeline([{"event": "committed"}])

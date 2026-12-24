"""marker の書式を ``markers.py`` に集めても、3 か所の呼び出し元の判定が変わらないことを確かめる（Issue #720）。

どの呼び出し元も正規の文法より緩く候補を選ぶ。緩さは契約の一部なので、ここで固定する。
"""

from __future__ import annotations

import pytest

from kaji_harness.errors import VerdictMarkerMalformedError, VerdictMarkerNotFoundError
from kaji_harness.providers import Comment
from kaji_harness.scripts.maintainer_sweep.collect import _has_report
from kaji_harness.verdict import _comment_step_scope_allows
from kaji_harness.verdict_history import resolve_latest_verdict

pytestmark = pytest.mark.small


def _comment(body: str) -> Comment:
    return Comment(author="a", body=body, created_at="2026-12-25T00:00:00Z")


@pytest.mark.parametrize(
    "body",
    [
        "<!-- kaji-verdict: step=design status=retry -->",
        "<!-- kaji-verdict: step=design ",
        "<!-- kaji-verdict: step=design status=PASS --> extra",
    ],
)
def test_resolve_latest_keeps_malformed_candidate(body: str) -> None:
    older = _comment("<!-- kaji-verdict: step=design status=PASS -->")
    with pytest.raises(VerdictMarkerMalformedError):
        resolve_latest_verdict([older, _comment(body)], step="design")


@pytest.mark.parametrize(
    "body",
    [
        "",
        "本文",
        "<!-- kaji-verdict: step=design",
        "<!-- kaji-verdict: step=designx status=PASS -->",
        " <!-- kaji-verdict: step=design status=PASS -->",
        "引用\n<!-- kaji-verdict: step=design status=PASS -->",
    ],
)
def test_resolve_latest_skips_non_candidate(body: str) -> None:
    with pytest.raises(VerdictMarkerNotFoundError):
        resolve_latest_verdict([_comment(body)], step="design")


@pytest.mark.parametrize("separator", ["\n", "\r\n", "\r", "\u2028"])
def test_resolve_latest_splits_first_line_with_splitlines(separator: str) -> None:
    body = f"<!-- kaji-verdict: step=design status=PASS -->{separator}本文"
    assert resolve_latest_verdict([_comment(body)], step="design").status == "PASS"


@pytest.mark.parametrize(
    ("body", "allowed"),
    [
        ("", True),
        ("marker の無い報告", True),
        ("<!-- kaji-verdict:step=design status=PASS -->", True),
        ("引用\n<!-- kaji-verdict: step=other status=PASS -->", True),
        ("<!-- kaji-verdict: step=design status=PASS -->\n本文", True),
        ("<!-- kaji-verdict: step=design status=PASS run=r1 -->", True),
        ("<!-- kaji-verdict: step=other status=PASS -->", False),
        ("<!-- kaji-verdict: step=design status=PASS --> extra", False),
        ("<!-- kaji-verdict: broken", False),
    ],
)
def test_comment_step_scope(body: str, allowed: bool) -> None:
    assert _comment_step_scope_allows(_comment(body), "design") is allowed


@pytest.mark.parametrize(
    ("first_line", "expected"),
    [
        ("<!-- kaji-verdict: step=report status=PASS -->", True),
        ("<!-- kaji-verdict: step=report status=PASS run=r1 -->", True),
        ("<!-- kaji-verdict: step=report status=PASS -->\r\r", True),
        ("<!-- kaji-verdict: step=report status=PASS --> extra", True),
        ("<!-- kaji-verdict: step=report status=DONE -->", True),
        ("<!-- kaji-verdict: step=report status=PASS", True),
        ("<!-- kaji-verdict: step=report status=PASS-->", True),
        ("<!-- kaji-verdict: step=report status=pass -->", False),
        ("<!-- kaji-verdict: step=report status=BACK_2 -->", False),
        ("<!-- kaji-verdict: step=reporter status=PASS -->", False),
        (" <!-- kaji-verdict: step=report status=PASS -->", False),
        ("", False),
    ],
)
def test_sweep_report_detection_stays_loose(first_line: str, expected: bool) -> None:
    assert _has_report([f"{first_line}\n本文"]) is expected
    assert _has_report([f"引用\n{first_line}"]) is False

"""以前の close が jq で行っていた合否を ``load_evidence()`` が変えないことを確かめる（Issue #721）。

正解データは、``d8376952`` の ``tests/test_issue_close_evidence_jq.py`` の例を、同じ commit の
``kaji-issue-close/SKILL.md`` Step 2.5.3 の jq で判定した結果である。jq は撤去したため、作り直さない。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from kaji_harness.review_poll_evidence import load_evidence

pytestmark = pytest.mark.medium

_FIXTURE = Path(__file__).parent / "fixtures" / "review_poll_evidence" / "jq_verdicts_d8376952.json"
_CASES: list[dict[str, Any]] = json.loads(_FIXTURE.read_text(encoding="utf-8"))["cases"]


def _accepts(evidence: dict[str, Any], path: Path) -> bool:
    path.write_text(json.dumps(evidence), encoding="utf-8")
    try:
        load_evidence(path)
    except ValidationError:
        return False
    return True


@pytest.mark.parametrize("case", _CASES, ids=[case["name"] for case in _CASES])
def test_accepts_exactly_what_the_removed_jq_accepted(case: dict[str, Any], tmp_path: Path) -> None:
    assert _accepts(case["evidence"], tmp_path / "evidence.json") == (case["jq"] == "OK")


def test_no_example_was_dropped() -> None:
    accepted = [case["name"] for case in _CASES if case["jq"] == "OK"]
    assert (len(_CASES), len(accepted)) == (160, 17)
    versions = {case["evidence"].get("schema_version") for case in _CASES}
    assert {1, 2, 3, 4} <= {version for version in versions if type(version) is int}

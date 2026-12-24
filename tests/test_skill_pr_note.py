"""Tests for ``kaji-i-pr`` Step 5: adding the PR number to the Issue body (Issue #713).

The step used to leave the whole edit to the agent (fetch the body, rebuild it, replace it),
and a failing edit command replaced the body with an empty one. The step now runs one CLI
command. These tests run the bash block of the SKILL.md with a stub ``kaji`` and check the
documented mapping from the command result to the step status.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

_SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-i-pr" / "SKILL.md"

_STUB_KAJI = r"""#!/usr/bin/env python3
import json, os, sys

with open(os.environ["STUB_KAJI_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:3] == ["issue", "view"]:
    print("original body")
"""


def _section(start: str, end: str) -> str:
    text = _SKILL.read_text(encoding="utf-8")
    match = re.search(rf"^### {start}:.*?(?=^{end})", text, re.M | re.S)
    assert match is not None, f"{start} not found in {_SKILL}"
    return match.group(0)


def _step5_rows() -> list[list[str]]:
    """Return the cells of each data row of the result table in Step 5."""
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in _section("Step 5", "### Step 6:").splitlines()
        if line.startswith("|")
    ]
    assert len(rows) > 2, "Step 5 has no result table"
    return rows[2:]


def test_step5_block_only_calls_set_pr_note(tmp_path: Path) -> None:
    blocks = re.findall(r"^```bash\n(.*?)^```$", _section("Step 5", "### Step 6:"), re.M | re.S)
    assert len(blocks) == 1
    script = blocks[0].replace("[issue_id]", "713").replace("[pr_ref]", "gh:715")

    stub = tmp_path / "bin" / "kaji"
    stub.parent.mkdir()
    stub.write_text(_STUB_KAJI, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "kaji.log"
    proc = subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
            "STUB_KAJI_LOG": str(log),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )

    assert proc.returncode == 0, proc.stderr
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    assert calls == [["issue", "set-pr-note", "713", "--commit", "--pr", "gh:715"]]


def test_step5_passes_only_confirmed_results() -> None:
    """``PASS`` needs a result that proves the body is intact."""
    passing = [row for row in _step5_rows() if "`PASS`" in row[1]]
    assert len(passing) == 2
    success, not_updated = passing
    for result in ("`added`", "`updated`", "`unchanged`", "exit 0"):
        assert result in success[0]
    assert "`not_updated`" in not_updated[0]
    assert "exit 3" in not_updated[0]
    assert all("`unconfirmed`" not in row[0] and "exit 1" not in row[0] for row in passing)


def test_step5_aborts_when_the_outcome_is_unknown() -> None:
    """A run without the result JSON (exit 1) is not reported as "not updated"."""
    aborting = [row for row in _step5_rows() if "`ABORT`" in row[1]]
    assert len(aborting) == 1
    condition, _, report = aborting[0]
    for text in ("`unconfirmed`", "no JSON", "exit 1"):
        assert text in condition
    assert "review-poll" in report


def test_report_and_status_criteria_carry_the_issue_body_result() -> None:
    assert "| Issue body |" in _section("Step 6", "## Out of scope")
    criteria = _SKILL.read_text(encoding="utf-8").split("### Status selection criteria", 1)[1]
    abort_row = next(line for line in criteria.splitlines() if line.startswith("| ABORT |"))
    assert "Step 5" in abort_row

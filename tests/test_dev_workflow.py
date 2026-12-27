"""Tests for .kaji/wf/official/dev.yaml workflow structure.

Verifies:
- a PASS of review-code or verify-code goes straight to the PR (Issue #800)
- the docs workflow keeps its own final check

The historical "stop at PR creation, no close step" assertions (#93) are
dropped: dev.yaml now runs through review-poll to close, and stopping before
PR review is expressed by
`kaji run .kaji/wf/official/dev.yaml <id> --before review-poll` instead of a
dedicated workflow YAML.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kaji_harness.commands.main import main
from kaji_harness.workflow import load_workflow, validate_workflow
from tests.repo_profiles import load_repo_workflow, repo_profile_names

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_WORKFLOW_PATH = REPO_ROOT / ".kaji" / "wf" / "official" / "dev.yaml"


# ============================================================
# Medium tests — YAML structure verification (reads the real dev.yaml)
# ============================================================


class TestDevWorkflowStructure:
    """Medium: verify official dev.yaml workflow structure."""

    @pytest.mark.medium
    def test_workflow_passes_validation(self) -> None:
        """Workflow must pass validate_workflow."""
        for profile in repo_profile_names():
            validate_workflow(load_repo_workflow(DEV_WORKFLOW_PATH, profile))

    @pytest.mark.medium
    def test_passed_review_goes_straight_to_the_pr(self) -> None:
        """合格の後に、版を変えうる工程を挟まない。"""
        wf = load_workflow(DEV_WORKFLOW_PATH)
        for step_id in ("review-code", "verify-code"):
            step = wf.find_step(step_id)
            assert step is not None
            assert step.on["PASS"] == "pr"
            assert step.on["RETRY"] == "fix-code"
        assert wf.find_step("final-check") is None
        assert "final-check" not in [cycle.name for cycle in wf.cycles]

    @pytest.mark.medium
    def test_docs_workflow_keeps_its_final_check(self) -> None:
        wf = load_workflow(DEV_WORKFLOW_PATH.with_name("docs.yaml"))
        step = wf.find_step("final-check")
        assert step is not None
        assert step.skill == "kaji-i-doc-final-check"
        assert step.on == {
            "PASS": "pr",
            "RETRY": "final-check",
            "BACK": "doc-update",
            "ABORT": "end",
        }


# ============================================================
# Medium tests — CLI validation integration
# ============================================================


class TestDevWorkflowMedium:
    """Medium: validate via CLI with real file I/O."""

    @pytest.mark.medium
    def test_kaji_validate_dev(self) -> None:
        """kaji validate should pass for dev.yaml."""
        exit_code = main(["validate", str(DEV_WORKFLOW_PATH)])
        assert exit_code == 0

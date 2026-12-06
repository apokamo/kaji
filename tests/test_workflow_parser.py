"""Tests for YAML workflow parsing.

Covers load_workflow_from_str, load_workflow, and Workflow helper methods.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from kaji_harness.errors import WorkflowValidationError
from kaji_harness.models import CycleDefinition, Step, Workflow
from kaji_harness.workflow import load_workflow, load_workflow_from_str, validate_workflow

# ============================================================
# Shared YAML fixtures (embedded strings)
# ============================================================

MINIMAL_WORKFLOW_YAML = dedent("""\
    name: minimal-wf
    description: A minimal two-step workflow
    execution_policy: auto
    steps:
      - id: step_a
        skill: analyse
        agent: claude
        model: test-model
        effort: medium
        on:
          PASS: step_b
      - id: step_b
        skill: review
        agent: codex
        model: test-model
        effort: medium
        on:
          PASS: end
          RETRY: step_a
""")

FULL_WORKFLOW_YAML = dedent("""\
    name: full-wf
    description: Full workflow with cycles
    execution_policy: auto
    steps:
      - id: design
        skill: design
        agent: claude
        model: future-model-name
        effort: high
        max_budget_usd: 5.0
        timeout: 600
        on:
          PASS: implement
          ABORT: end
      - id: implement
        skill: implement
        agent: claude
        effort: medium
        model: claude-sonnet-4-20250514
        resume: design
        on:
          PASS: review
          ABORT: end
      - id: review
        skill: review
        agent: codex
        model: test-model
        effort: medium
        on:
          PASS: end
          RETRY: implement
    cycles:
      impl-loop:
        entry: implement
        loop:
          - implement
          - review
        max_iterations: 3
        on_exhaust: ABORT
""")


# ============================================================
# Test class: Parsing
# ============================================================


class TestWorkflowParsing:
    """Tests for load_workflow_from_str basic parsing."""

    @pytest.mark.small
    def test_parse_minimal_workflow(self) -> None:
        """Parse valid minimal workflow with 2 steps and no cycles."""
        wf = load_workflow_from_str(MINIMAL_WORKFLOW_YAML)

        assert wf.name == "minimal-wf"
        assert wf.description == "A minimal two-step workflow"
        assert len(wf.steps) == 2
        assert wf.steps[0].id == "step_a"
        assert wf.steps[1].id == "step_b"

    @pytest.mark.small
    def test_parse_full_workflow_with_cycles(self) -> None:
        """Parse workflow containing steps and cycle definitions."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        assert wf.name == "full-wf"
        assert len(wf.steps) == 3
        assert len(wf.cycles) == 1
        assert wf.cycles[0].name == "impl-loop"
        assert wf.cycles[0].entry == "implement"
        assert wf.cycles[0].loop == ["implement", "review"]
        assert wf.cycles[0].max_iterations == 3
        assert wf.cycles[0].on_exhaust == "ABORT"

    @pytest.mark.small
    def test_all_step_fields_parsed(self) -> None:
        """All optional step fields (model, effort, max_budget_usd, etc.) are parsed."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        design = wf.find_step("design")
        assert design is not None
        assert design.model == "future-model-name"
        assert design.effort == "high"
        assert design.max_budget_usd == 5.0
        assert design.timeout == 600

        impl = wf.find_step("implement")
        assert impl is not None
        assert impl.resume == "design"
        assert impl.on == {"PASS": "review", "ABORT": "end"}

    @pytest.mark.small
    def test_missing_execution_policy_raises_validation_error(self) -> None:
        """Missing execution_policy raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError, match="'execution_policy' is required"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_optional_step_fields_default_to_none(self) -> None:
        """Optional step fields default to None when not specified."""
        wf = load_workflow_from_str(MINIMAL_WORKFLOW_YAML)

        step_a = wf.find_step("step_a")
        assert step_a is not None
        assert step_a.tier is None
        assert step_a.max_budget_usd is None
        assert step_a.timeout is None
        assert step_a.resume is None

    @pytest.mark.small
    def test_empty_cycles_when_no_cycles_section(self) -> None:
        """cycles list is empty when YAML has no cycles section."""
        wf = load_workflow_from_str(MINIMAL_WORKFLOW_YAML)

        assert wf.cycles == []

    @pytest.mark.small
    def test_yaml_1_1_on_key_parsed_correctly(self) -> None:
        """YAML 1.1 interprets bare 'on' as True; parser handles this fallback."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)
        wf = load_workflow_from_str(yaml_str)

        step = wf.find_step("step1")
        assert step is not None
        assert step.on == {"PASS": "end"}

    @pytest.mark.small
    def test_max_turns_in_yaml_is_silently_ignored(self) -> None:
        """`max_turns:` in step YAML is parsed without error and does not become a Step attribute.

        Contract: claude `--max-turns` was removed upstream (v2.1.x), so the Step field
        was deleted. Existing workflow YAML containing `max_turns:` must continue to parse
        (silent ignore) — this protects against accidental fail-fast regression if a future
        change adds unknown-key detection to parse_workflow.
        """
        yaml_str = dedent("""\
            name: legacy-wf
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                max_turns: 10
                on:
                  PASS: end
        """)
        wf = load_workflow_from_str(yaml_str)

        step = wf.find_step("step1")
        assert step is not None
        assert not hasattr(step, "max_turns")

    @pytest.mark.small
    def test_workflow_without_inject_verdict_parses_successfully(self) -> None:
        """'inject_verdict' を含まない workflow は削除後も従来どおり成功する（回帰防止、#383）。"""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)
        wf = load_workflow_from_str(yaml_str)

        step = wf.find_step("step1")
        assert step is not None
        assert not hasattr(step, "inject_verdict")


# ============================================================
# Test class: removed step keys（#383）
# ============================================================


class TestRemovedStepKeys:
    """'inject_verdict' は削除済み step キー。値ではなくキーの存在だけで
    L1 parse 時に migration error となる（silent ignore はしない、ADR 008）。"""

    @pytest.mark.small
    def test_inject_verdict_true_raises_migration_error(self) -> None:
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                inject_verdict: true
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError) as exc_info:
            load_workflow_from_str(yaml_str)

        message = str(exc_info.value)
        assert "inject_verdict" in message
        assert "resume" in message
        assert "kaji issue resolve-verdict" in message
        assert "#383" in message

    @pytest.mark.small
    def test_inject_verdict_false_also_raises_migration_error(self) -> None:
        """判定は値ではなくキーの存在。明示 false でも受理しない。"""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                inject_verdict: false
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError, match="inject_verdict"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_inject_verdict_non_bool_value_raises_migration_error_not_type_error(self) -> None:
        """旧 `'inject_verdict' must be a boolean` 型検証パスは消滅し、migration error になる。"""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                inject_verdict: "yes"
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError) as exc_info:
            load_workflow_from_str(yaml_str)

        message = str(exc_info.value)
        assert "was removed from the workflow step schema" in message
        assert "must be a boolean" not in message

    @pytest.mark.small
    def test_exec_step_with_inject_verdict_raises_migration_error_not_forbidden_key(self) -> None:
        """exec-step + 削除済みキーは汎用の `must not set` ではなく移行手順つきエラーになる。"""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                exec: ["true"]
                inject_verdict: true
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError) as exc_info:
            load_workflow_from_str(yaml_str)

        message = str(exc_info.value)
        assert "was removed from the workflow step schema" in message
        assert "must not set" not in message

    @pytest.mark.small
    @pytest.mark.parametrize("step_id", ["fix\ncode", "fix code"])
    def test_error_message_stays_single_line_for_line_separator_step_id(self, step_id: str) -> None:
        """改行 / U+2028 を含む step ID でも repr() エスケープにより 1 行のまま（#381 Must Fix）。"""
        yaml_str = (
            "name: test\nexecution_policy: auto\nsteps:\n"
            f"  - id: {step_id!r}\n    skill: s\n    agent: claude\n    model: test-model\n    effort: medium\n"
            "    inject_verdict: true\n    on:\n      PASS: end\n"
        )

        with pytest.raises(WorkflowValidationError) as exc_info:
            load_workflow_from_str(yaml_str)

        message = str(exc_info.value)
        assert len(message.splitlines()) == 1

    @pytest.mark.small
    def test_unrelated_unknown_key_is_still_silently_ignored(self) -> None:
        """未知キー一般の方針は変更しない。削除済みキーの named rejection のみが対象。"""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                bogus_key: 1
                on:
                  PASS: end
        """)

        wf = load_workflow_from_str(yaml_str)

        step = wf.find_step("step1")
        assert step is not None
        assert not hasattr(step, "bogus_key")


# ============================================================
# Test class: Workflow helper methods
# ============================================================


class TestWorkflowHelpers:
    """Tests for Workflow.find_step, find_start_step, find_cycle_for_step."""

    @pytest.mark.small
    def test_find_step_returns_correct_step(self) -> None:
        """find_step returns the Step with the matching id."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        step = wf.find_step("review")
        assert step is not None
        assert step.id == "review"
        assert step.agent == "codex"

    @pytest.mark.small
    def test_find_step_returns_none_for_unknown(self) -> None:
        """find_step returns None when step id does not exist."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        assert wf.find_step("nonexistent") is None

    @pytest.mark.small
    def test_find_start_step_returns_first_step(self) -> None:
        """find_start_step returns the first step in the list."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        start = wf.find_start_step()
        assert start.id == "design"

    @pytest.mark.small
    def test_find_cycle_for_step_entry(self) -> None:
        """find_cycle_for_step returns cycle when step is the entry."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        cycle = wf.find_cycle_for_step("implement")
        assert cycle is not None
        assert cycle.name == "impl-loop"

    @pytest.mark.small
    def test_find_cycle_for_step_in_loop(self) -> None:
        """find_cycle_for_step returns cycle when step is in the loop list."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        cycle = wf.find_cycle_for_step("review")
        assert cycle is not None
        assert cycle.name == "impl-loop"

    @pytest.mark.small
    def test_find_cycle_for_step_returns_none_for_unrelated(self) -> None:
        """find_cycle_for_step returns None for a step not in any cycle."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        assert wf.find_cycle_for_step("design") is None


# ============================================================
# Test class: File-based loading
# ============================================================


class TestFileBasedLoading:
    """Medium: tests for load_workflow (file path-based, real file I/O)."""

    @pytest.mark.medium
    def test_load_workflow_from_file(self, tmp_path: Path) -> None:
        """load_workflow reads and parses a YAML file from disk."""
        wf_file = tmp_path / "workflow.yaml"
        wf_file.write_text(MINIMAL_WORKFLOW_YAML, encoding="utf-8")

        wf = load_workflow(wf_file)

        assert wf.name == "minimal-wf"
        assert len(wf.steps) == 2


# ============================================================
# Test class: Error handling
# ============================================================


class TestParsingErrors:
    """Tests for error handling in load_workflow_from_str."""

    @pytest.mark.small
    @pytest.mark.parametrize(
        ("field", "yaml_value"),
        [
            ("name", "[invalid]"),
            ("description", "[invalid]"),
            ("execution_policy", "[auto]"),
            ("skill", "[invalid]"),
            ("model", "[invalid]"),
            ("max_budget_usd", "invalid"),
        ],
    )
    def test_invalid_field_types_raise_validation_error(self, field: str, yaml_value: str) -> None:
        """Workflow and skill-step fields reject values outside their documented types."""
        workflow_field = field in {"name", "description", "execution_policy"}
        workflow_value = f"{field}: {yaml_value}\n" if workflow_field else ""
        step_value = f"    {field}: {yaml_value}\n" if not workflow_field else ""
        model_line = "" if field == "model" else "    model: test-model\n"
        yaml_str = (
            f"name: test\ndescription: test\nexecution_policy: auto\n{workflow_value}"
            f"steps:\n  - id: only\n    skill: test-skill\n{step_value}"
            f"    agent: claude\n{model_line}    effort: medium\n    on:\n      PASS: end\n"
        )

        with pytest.raises(WorkflowValidationError, match=field):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_huge_max_budget_usd_raises_validation_error(self) -> None:
        """A max_budget_usd too large for float raises WorkflowValidationError, not OverflowError."""
        yaml_str = (
            "name: t\ndescription: t\nexecution_policy: auto\nsteps:\n  - id: s\n"
            "    skill: x\n    agent: claude\n    model: test-model\n    effort: medium\n"
            "    max_budget_usd: " + "9" * 1000 + "\n"
            "    on: {PASS: end}\n"
        )

        with pytest.raises(WorkflowValidationError, match="max_budget_usd"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_invalid_yaml_syntax_raises_validation_error(self) -> None:
        """Malformed YAML syntax raises WorkflowValidationError."""
        bad_yaml = "name: test\nsteps:\n  - id: [unclosed"

        with pytest.raises(WorkflowValidationError, match="YAML parse error"):
            load_workflow_from_str(bad_yaml)

    @pytest.mark.small
    def test_non_mapping_root_raises_validation_error(self) -> None:
        """Non-mapping root (e.g. a list) raises WorkflowValidationError."""
        with pytest.raises(WorkflowValidationError, match="must be a YAML mapping"):
            load_workflow_from_str("- item1\n- item2")

    @pytest.mark.small
    def test_steps_null_raises_validation_error(self) -> None:
        """steps: null raises WorkflowValidationError."""
        yaml_str = "name: test\nsteps: null"

        with pytest.raises(WorkflowValidationError, match="'steps' must be a list, got null"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_steps_not_a_list_raises_validation_error(self) -> None:
        """steps as a scalar raises WorkflowValidationError."""
        yaml_str = "name: test\nsteps: not-a-list"

        with pytest.raises(WorkflowValidationError, match="'steps' must be a list"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_not_mapping_raises_validation_error(self) -> None:
        """Step item that is a plain string raises WorkflowValidationError."""
        yaml_str = "name: test\nsteps:\n  - just-a-string"

        with pytest.raises(WorkflowValidationError, match="Step at index 0 must be a mapping"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_missing_id_raises_validation_error(self) -> None:
        """Step missing 'id' raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - skill: s
                agent: claude
                model: test-model
                effort: medium
        """)

        with pytest.raises(WorkflowValidationError, match="missing required key.*id"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_missing_skill_raises_validation_error(self) -> None:
        """Step with neither 'skill' nor 'exec' raises WorkflowValidationError.

        Issue #205: ``skill`` は単独必須ではなくなり、``skill`` / ``exec`` の
        どちらか 1 つが必須となった。両方欠落時は exactly-one 違反として fail する。
        """
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                agent: claude
                model: test-model
                effort: medium
        """)

        with pytest.raises(WorkflowValidationError, match="exactly one of 'skill' or 'exec'"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_without_agent_is_allowed(self) -> None:
        """Issue #204: ``agent`` becomes optional at L1 (schema); skill metadata
        L2 preflight decides whether the omission is valid (exec_script skill)."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                on:
                  PASS: end
        """)
        wf = load_workflow_from_str(yaml_str)
        assert wf.steps[0].agent is None

    @pytest.mark.small
    def test_step_missing_multiple_keys_reports_all(self) -> None:
        """Step missing multiple required keys reports all missing keys."""
        yaml_str = dedent("""\
            name: test
            steps:
              - on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError, match="missing required key"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_invalid_execution_policy_raises_validation_error(self) -> None:
        """Typo in execution_policy raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            execution_policy: yolo
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError, match="execution_policy must be one of"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_valid_execution_policies_accepted(self) -> None:
        """All valid execution_policy values are accepted."""
        for policy in ("auto", "sandbox", "interactive"):
            yaml_str = dedent(f"""\
                name: test
                execution_policy: {policy}
                steps:
                  - id: step1
                    skill: s
                    agent: claude
                    model: test-model
                    effort: medium
                    on:
                      PASS: end
            """)
            wf = load_workflow_from_str(yaml_str)
            assert wf.execution_policy == policy

    @pytest.mark.small
    def test_cycle_missing_required_keys_raises_validation_error(self) -> None:
        """Cycle missing required keys raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
        """)

        with pytest.raises(WorkflowValidationError, match="Cycle 'my-cycle' missing required"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_missing_on_raises_validation_error(self) -> None:
        """Step without 'on' key raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
        """)

        with pytest.raises(WorkflowValidationError, match="missing required key 'on'"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_null_raises_validation_error(self) -> None:
        """Step with on: null raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on: null
        """)

        with pytest.raises(WorkflowValidationError, match="'on' must be a mapping"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_empty_mapping_raises_validation_error(self) -> None:
        """Step with on: {} raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on: {}
        """)

        with pytest.raises(WorkflowValidationError, match="'on' must not be empty"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_scalar_raises_validation_error(self) -> None:
        """step.on as a scalar string raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on: nope
        """)

        with pytest.raises(WorkflowValidationError, match="'on' must be a mapping.*str"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_list_raises_validation_error(self) -> None:
        """step.on as a list raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  - PASS
        """)

        with pytest.raises(WorkflowValidationError, match="'on' must be a mapping.*list"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_loop_not_list_raises_validation_error(self) -> None:
        """cycle.loop as an integer raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop: 123
                max_iterations: 3
                on_exhaust: ABORT
        """)

        with pytest.raises(WorkflowValidationError, match="'loop' must be a list.*int"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_loop_string_raises_validation_error(self) -> None:
        """cycle.loop as a string raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop: foo
                max_iterations: 3
                on_exhaust: ABORT
        """)

        with pytest.raises(WorkflowValidationError, match="'loop' must be a list.*str"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_max_iterations_string_raises_validation_error(self) -> None:
        """cycle.max_iterations as a string raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop:
                  - step1
                max_iterations: oops
                on_exhaust: ABORT
        """)

        with pytest.raises(WorkflowValidationError, match="'max_iterations' must be an integer"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_max_iterations_zero_raises_validation_error(self) -> None:
        """cycle.max_iterations of 0 raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop:
                  - step1
                max_iterations: 0
                on_exhaust: ABORT
        """)

        with pytest.raises(WorkflowValidationError, match="'max_iterations' must be >= 1"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_max_iterations_negative_raises_validation_error(self) -> None:
        """cycle.max_iterations of -1 raises WorkflowValidationError."""
        yaml_str = dedent("""\
            name: test
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop:
                  - step1
                max_iterations: -1
                on_exhaust: ABORT
        """)

        with pytest.raises(WorkflowValidationError, match="'max_iterations' must be >= 1"):
            load_workflow_from_str(yaml_str)


class TestStepIdAndVerdictTypeGuards:
    """Issue #357: non-string step id / verdict values must raise
    WorkflowValidationError at parse time instead of a raw TypeError from
    validate_workflow(), and hashable-but-invalid values must not be silently
    accepted."""

    @pytest.mark.small
    def test_step_id_list_raises_validation_error(self) -> None:
        """step.id as a list raises WorkflowValidationError instead of TypeError."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: [a, b]
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step at index 0 'id' must be a string, got list"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_id_null_raises_validation_error(self) -> None:
        """step.id: null is no longer silently accepted."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: null
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError,
            match=r"Step at index 0 'id' must be a string, got NoneType",
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_id_empty_string_raises_validation_error(self) -> None:
        """step.id: "" is no longer silently accepted."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: ""
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step at index 0 'id' must not be empty"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_id_int_raises_validation_error(self) -> None:
        """step.id: 1 (int) is no longer silently accepted."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: 1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step at index 0 'id' must be a string, got int"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_id_bool_raises_validation_error(self) -> None:
        """step.id: true (bool) is no longer silently accepted."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: true
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step at index 0 'id' must be a string, got bool"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_resume_list_raises_validation_error(self) -> None:
        """step.resume as a list raises a type error instead of the misleading
        'resumes unknown step' message."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                resume: [x]
                on:
                  PASS: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step 'a' 'resume' must be a string, got list"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_resume_empty_string_raises_validation_error(self) -> None:
        """step.resume: "" is no longer silently accepted (step ID rule requires
        non-empty str)."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                resume: ""
                on:
                  PASS: end
        """)

        with pytest.raises(WorkflowValidationError, match=r"Step 'a' 'resume' must not be empty"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_key_null_raises_validation_error(self) -> None:
        """A non-string key in step.on (YAML null) raises WorkflowValidationError
        instead of TypeError from re.match()."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  null: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step 'a' 'on' keys must be strings, got NoneType"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_step_on_key_int_raises_validation_error(self) -> None:
        """A non-string key in step.on (int) raises WorkflowValidationError instead
        of TypeError from re.match()."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  1: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Step 'a' 'on' keys must be strings, got int"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_entry_list_raises_validation_error(self) -> None:
        """cycle.entry as a list raises WorkflowValidationError instead of TypeError."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: [a]
                loop:
                  - a
                max_iterations: 2
                on_exhaust: end
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Cycle 'c' 'entry' must be a string, got list"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_entry_empty_string_raises_validation_error(self) -> None:
        """cycle.entry: "" is no longer left to the misleading 'entry step not
        found' message."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: ""
                loop:
                  - a
                max_iterations: 2
                on_exhaust: end
        """)

        with pytest.raises(WorkflowValidationError, match=r"Cycle 'c' 'entry' must not be empty"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_loop_element_list_raises_validation_error(self) -> None:
        """cycle.loop containing a non-string element raises WorkflowValidationError
        instead of TypeError from set(cycle.loop)."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: a
                loop:
                  - [a]
                max_iterations: 2
                on_exhaust: end
        """)

        with pytest.raises(
            WorkflowValidationError,
            match=r"Cycle 'c' 'loop' elements must be non-empty strings, got \['a'\]",
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_loop_element_empty_string_raises_validation_error(self) -> None:
        """cycle.loop containing "" is no longer left to a misleading 'loop step
        not found' message."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: a
                loop:
                  - ""
                max_iterations: 2
                on_exhaust: end
        """)

        with pytest.raises(
            WorkflowValidationError,
            match=r"Cycle 'c' 'loop' elements must be non-empty strings, got ''",
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_on_exhaust_list_raises_validation_error(self) -> None:
        """cycle.on_exhaust as a list raises WorkflowValidationError instead of
        TypeError from re.match()."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: a
                loop:
                  - a
                max_iterations: 2
                on_exhaust: [end]
        """)

        with pytest.raises(
            WorkflowValidationError, match=r"Cycle 'c' 'on_exhaust' must be a string, got list"
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_cycle_on_exhaust_empty_string_reports_invalid_verdict(self) -> None:
        """cycle.on_exhaust: "" is a str, so L1 accepts it (verdict fields require
        str only, not non-empty); L2's existing verdict validity check reports it."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              c:
                entry: a
                loop:
                  - a
                max_iterations: 2
                on_exhaust: ""
        """)

        wf = load_workflow_from_str(yaml_str)
        with pytest.raises(WorkflowValidationError, match=r"Cycle 'c' on_exhaust '' is invalid"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_on_key_empty_string_reports_invalid_verdict(self) -> None:
        """step.on key "" is a str, so L1 accepts it (verdict fields require str
        only, not non-empty); L2's existing verdict validity check reports it."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: a
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
                  "": end
        """)

        wf = load_workflow_from_str(yaml_str)
        with pytest.raises(WorkflowValidationError, match=r"has invalid verdict ''"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_valid_string_step_id_and_verdicts_still_parse(self) -> None:
        """Normal string id / resume / cycle references still parse unchanged."""
        wf = load_workflow_from_str(FULL_WORKFLOW_YAML)

        assert wf.steps[1].id == "implement"
        assert wf.steps[1].resume == "design"
        assert wf.cycles[0].entry == "implement"
        assert wf.cycles[0].loop == ["implement", "review"]
        assert wf.cycles[0].on_exhaust == "ABORT"


class TestValidationErrors:
    """Tests for validate_workflow catching structural issues."""

    @pytest.mark.small
    def test_empty_steps_raises_validation_error(self) -> None:
        """Workflow with steps: [] raises WorkflowValidationError on validation."""
        yaml_str = "name: test\nexecution_policy: auto\nsteps: []"
        wf = load_workflow_from_str(yaml_str)

        with pytest.raises(WorkflowValidationError, match="at least one step"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_empty_cycle_loop_raises_validation_error(self) -> None:
        """Cycle with loop: [] raises WorkflowValidationError on validation."""
        yaml_str = dedent("""\
            name: test
            execution_policy: auto
            steps:
              - id: step1
                skill: s
                agent: claude
                model: test-model
                effort: medium
                on:
                  PASS: end
            cycles:
              my-cycle:
                entry: step1
                loop: []
                max_iterations: 3
                on_exhaust: ABORT
        """)
        wf = load_workflow_from_str(yaml_str)

        with pytest.raises(WorkflowValidationError, match="loop must not be empty"):
            validate_workflow(wf)


# ============================================================
# Test class: validate_workflow schema invariants (direct model construction)
# ============================================================


def _make_valid_step(step_id: str = "step1") -> Step:
    """Helper to construct a minimal valid Step."""
    return Step(id=step_id, skill="s", agent="claude", on={"PASS": "end"})


def _make_valid_workflow(*, extra_step: Step | None = None) -> Workflow:
    """Helper to construct a minimal valid Workflow."""
    steps = [_make_valid_step()]
    if extra_step:
        steps.append(extra_step)
    return Workflow(name="test", description="", execution_policy="auto", steps=steps)


class TestValidateWorkflowSchemaInvariants:
    """validate_workflow enforces schema invariants even on directly-constructed models.

    This guards against callers that bypass load_workflow / _parse_workflow
    and construct Workflow / Step / CycleDefinition objects by hand.
    """

    # --- execution_policy ---

    @pytest.mark.small
    def test_invalid_execution_policy_direct_construction_raises(self) -> None:
        """execution_policy typo on directly-constructed Workflow raises WorkflowValidationError."""
        wf = _make_valid_workflow()
        wf.execution_policy = "yolo"  # bypass parser

        with pytest.raises(WorkflowValidationError, match="execution_policy must be one of"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_all_valid_execution_policies_pass_direct_construction(self) -> None:
        """All three valid execution_policy values pass validate_workflow."""
        for policy in ("auto", "sandbox", "interactive"):
            wf = _make_valid_workflow()
            wf.execution_policy = policy
            validate_workflow(wf)  # must not raise

    # --- step.on schema ---

    @pytest.mark.small
    def test_step_on_empty_dict_direct_construction_raises(self) -> None:
        """Step with on={} on directly-constructed model raises WorkflowValidationError."""
        step = Step(id="step1", skill="s", agent="claude", on={})
        wf = Workflow(name="test", description="", execution_policy="auto", steps=[step])

        with pytest.raises(WorkflowValidationError, match="'on' must be a non-empty mapping"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_step_on_non_dict_direct_construction_raises(self) -> None:
        """Step with on=None on directly-constructed model raises WorkflowValidationError."""
        step = Step(id="step1", skill="s", agent="claude")
        step.on = None  # type: ignore[assignment]  # bypass type system
        wf = Workflow(name="test", description="", execution_policy="auto", steps=[step])

        with pytest.raises(WorkflowValidationError, match="'on' must be a non-empty mapping"):
            validate_workflow(wf)

    # --- cycle.loop schema ---

    @pytest.mark.small
    def test_cycle_loop_non_list_direct_construction_raises(self) -> None:
        """CycleDefinition with loop=123 on directly-constructed model raises WorkflowValidationError."""
        step = _make_valid_step()
        cycle = CycleDefinition(
            name="c",
            entry="step1",
            loop=123,
            max_iterations=3,
            on_exhaust="ABORT",  # type: ignore[arg-type]
        )
        wf = Workflow(
            name="test", description="", execution_policy="auto", steps=[step], cycles=[cycle]
        )

        with pytest.raises(WorkflowValidationError, match="'loop' must be a list"):
            validate_workflow(wf)

    # --- cycle.max_iterations schema ---

    @pytest.mark.small
    def test_cycle_max_iterations_string_direct_construction_raises(self) -> None:
        """CycleDefinition with max_iterations='oops' raises WorkflowValidationError."""
        step = _make_valid_step("step1")
        step2 = Step(id="step2", skill="s", agent="claude", on={"PASS": "end", "RETRY": "step1"})
        cycle = CycleDefinition(
            name="c",
            entry="step1",
            loop=["step1", "step2"],
            max_iterations="oops",  # type: ignore[arg-type]
            on_exhaust="ABORT",
        )
        wf = Workflow(
            name="test",
            description="",
            execution_policy="auto",
            steps=[step, step2],
            cycles=[cycle],
        )

        with pytest.raises(WorkflowValidationError, match="'max_iterations' must be an integer"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_cycle_max_iterations_zero_direct_construction_raises(self) -> None:
        """CycleDefinition with max_iterations=0 raises WorkflowValidationError."""
        step = _make_valid_step("step1")
        step2 = Step(id="step2", skill="s", agent="claude", on={"PASS": "end", "RETRY": "step1"})
        cycle = CycleDefinition(
            name="c",
            entry="step1",
            loop=["step1", "step2"],
            max_iterations=0,
            on_exhaust="ABORT",
        )
        wf = Workflow(
            name="test",
            description="",
            execution_policy="auto",
            steps=[step, step2],
            cycles=[cycle],
        )

        with pytest.raises(
            WorkflowValidationError, match="'max_iterations' must be an integer >= 1"
        ):
            validate_workflow(wf)

    @pytest.mark.small
    def test_cycle_max_iterations_bool_direct_construction_raises(self) -> None:
        """CycleDefinition with max_iterations=True (bool) raises WorkflowValidationError."""
        step = _make_valid_step("step1")
        step2 = Step(id="step2", skill="s", agent="claude", on={"PASS": "end", "RETRY": "step1"})
        cycle = CycleDefinition(
            name="c",
            entry="step1",
            loop=["step1", "step2"],
            max_iterations=True,  # type: ignore[arg-type]  # bool subclasses int
            on_exhaust="ABORT",
        )
        wf = Workflow(
            name="test",
            description="",
            execution_policy="auto",
            steps=[step, step2],
            cycles=[cycle],
        )

        with pytest.raises(WorkflowValidationError, match="'max_iterations' must be an integer"):
            validate_workflow(wf)

    # --- invalid step.on + cycle combination ---

    @pytest.mark.small
    def test_invalid_on_step_in_single_step_cycle_does_not_raise_attribute_error(self) -> None:
        """Invalid step.on in a single-step cycle yields WorkflowValidationError, not AttributeError."""
        step = Step(id="impl", skill="s", agent="claude")
        step.on = None  # type: ignore[assignment]
        cycle = CycleDefinition(
            name="c", entry="impl", loop=["impl"], max_iterations=3, on_exhaust="ABORT"
        )
        wf = Workflow(
            name="test",
            description="",
            execution_policy="auto",
            steps=[step],
            cycles=[cycle],
        )

        # Must raise WorkflowValidationError (not AttributeError) even for cycle path
        with pytest.raises(WorkflowValidationError, match="'on' must be a non-empty mapping"):
            validate_workflow(wf)

    @pytest.mark.small
    def test_invalid_on_step_in_multi_step_cycle_does_not_raise_attribute_error(self) -> None:
        """Invalid step.on in a multi-step cycle yields WorkflowValidationError, not AttributeError."""
        step1 = Step(id="review", skill="s", agent="claude")
        step1.on = None  # type: ignore[assignment]
        step2 = Step(id="fix", skill="s", agent="claude", on={"PASS": "end", "RETRY": "review"})
        cycle = CycleDefinition(
            name="c", entry="review", loop=["review", "fix"], max_iterations=3, on_exhaust="ABORT"
        )
        wf = Workflow(
            name="test",
            description="",
            execution_policy="auto",
            steps=[step1, step2],
            cycles=[cycle],
        )

        # Must raise WorkflowValidationError (not AttributeError) even for multi-step cycle path
        with pytest.raises(WorkflowValidationError, match="'on' must be a non-empty mapping"):
            validate_workflow(wf)


# ============================================================
# Test class: effort validator (agent-specific allowed values)
# ============================================================


def _effort_workflow_yaml(agent: str, effort: object) -> str:
    """Build a single-step workflow YAML for effort validator tests."""
    effort_repr = "null" if effort is None else effort if isinstance(effort, int) else f"'{effort}'"
    return dedent(f"""\
        name: t
        execution_policy: auto
        steps:
          - id: only
            skill: s
            agent: {agent}
            model: test-model
            effort: {effort_repr}
            on:
              PASS: end
    """)


class TestEffortValidator:
    """Effort 値の agent 別 allowed values 検証 (Issue local-pc5090-16 A)."""

    @pytest.mark.small
    def test_parse_rejects_uppercase_effort_for_codex(self) -> None:
        """codex agent に大文字 effort 'High' を渡すと WorkflowValidationError."""
        with pytest.raises(
            WorkflowValidationError,
            match=r"effort 'High' is not valid for agent 'codex'",
        ):
            load_workflow_from_str(_effort_workflow_yaml("codex", "High"))

    @pytest.mark.small
    def test_parse_rejects_uppercase_effort_for_claude(self) -> None:
        """claude agent に大文字 effort 'xHigh' を渡すと WorkflowValidationError."""
        with pytest.raises(
            WorkflowValidationError,
            match=r"effort 'xHigh' is not valid for agent 'claude'",
        ):
            load_workflow_from_str(_effort_workflow_yaml("claude", "xHigh"))

    @pytest.mark.small
    def test_parse_accepts_claude_specific_effort(self) -> None:
        """claude 専用 effort 'max' は claude では accept される."""
        wf = load_workflow_from_str(_effort_workflow_yaml("claude", "max"))
        assert wf.find_step("only").effort == "max"  # type: ignore[union-attr]

    @pytest.mark.small
    def test_parse_rejects_claude_specific_effort_on_codex(self) -> None:
        """claude 専用 'max' を codex に渡すと reject."""
        with pytest.raises(
            WorkflowValidationError,
            match=r"effort 'max' is not valid for agent 'codex'",
        ):
            load_workflow_from_str(_effort_workflow_yaml("codex", "max"))

    @pytest.mark.small
    def test_parse_accepts_codex_specific_effort(self) -> None:
        """codex 専用 effort 'minimal' は codex では accept される."""
        wf = load_workflow_from_str(_effort_workflow_yaml("codex", "minimal"))
        assert wf.find_step("only").effort == "minimal"  # type: ignore[union-attr]

    @pytest.mark.small
    def test_parse_rejects_codex_specific_effort_on_claude(self) -> None:
        """codex 専用 'minimal' を claude に渡すと reject."""
        with pytest.raises(
            WorkflowValidationError,
            match=r"effort 'minimal' is not valid for agent 'claude'",
        ):
            load_workflow_from_str(_effort_workflow_yaml("claude", "minimal"))

    @pytest.mark.small
    def test_parse_accepts_common_subset_effort(self) -> None:
        """common subset (low/medium/high/xhigh) は両 agent で accept."""
        for agent in ("claude", "codex"):
            for value in ("low", "medium", "high", "xhigh"):
                wf = load_workflow_from_str(_effort_workflow_yaml(agent, value))
                step = wf.find_step("only")
                assert step is not None
                assert step.effort == value

    @pytest.mark.small
    def test_parse_skips_effort_validation_for_unregistered_agent(self) -> None:
        """effort 許容値が未登録の agent は parser で passthrough する。"""
        wf = load_workflow_from_str(_effort_workflow_yaml("unregistered-agent", "anything"))
        step = wf.find_step("only")
        assert step is not None
        assert step.effort == "anything"

    @pytest.mark.small
    def test_parse_rejects_non_string_effort(self) -> None:
        """effort が string 以外 (int) の場合は型エラーで reject."""
        yaml_str = dedent("""\
            name: t
            execution_policy: auto
            steps:
              - id: only
                skill: s
                agent: claude
                model: test-model
                effort: 42
                on:
                  PASS: end
        """)
        with pytest.raises(
            WorkflowValidationError,
            match=r"'effort' must be a string, got int",
        ):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    def test_parse_rejects_missing_effort_in_direct_form(self) -> None:
        """直接形で effort だけを省くと L1 エラー（Issue #612 決定事項 2）."""
        yaml_str = dedent("""\
            name: t
            execution_policy: auto
            steps:
              - id: only
                skill: s
                agent: codex
                model: test-model
                on:
                  PASS: end
        """)
        with pytest.raises(WorkflowValidationError, match="sets agent, model but not effort"):
            load_workflow_from_str(yaml_str)

    @pytest.mark.small
    @pytest.mark.parametrize("effort", ["low", "medium", "high"])
    def test_parse_accepts_antigravity_effort(self, effort: str) -> None:
        """AGY が公開する effort 列挙値を受理する。"""
        workflow = load_workflow_from_str(_effort_workflow_yaml("antigravity", effort))

        step = workflow.find_step("only")
        assert step is not None
        assert step.effort == effort

    @pytest.mark.small
    def test_parse_rejects_unsupported_antigravity_effort(self) -> None:
        """AGY が公開しない xhigh を parse 時に拒否する。"""
        with pytest.raises(
            WorkflowValidationError,
            match=r"effort 'xhigh' is not valid for agent 'antigravity'",
        ):
            load_workflow_from_str(_effort_workflow_yaml("antigravity", "xhigh"))

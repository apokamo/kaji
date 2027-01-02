"""Tests for prompt building.

Covers build_prompt: skill reference, issue number injection,
step_id inclusion, valid statuses, verdict format, cycle variable
injection, and previous_verdict handling.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from kaji_harness.cli import build_cli_args
from kaji_harness.deadline import AttemptDeadline
from kaji_harness.models import CycleDefinition, Step, Verdict, Workflow
from kaji_harness.prompt import build_prompt, skill_invocation_line
from kaji_harness.providers import PRContext
from kaji_harness.state import SessionState
from kaji_harness.verdict import STRICT_PATTERN
from kaji_harness.workflow import load_workflow

from .conftest import make_issue_context

# ============================================================
# Helpers
# ============================================================

_SKILL_ROOT = "/repo/main/.claude/skills"


def _make_step(
    step_id: str = "implement",
    skill: str = "implement-skill",
    agent: str = "claude",
    on: dict[str, str] | None = None,
    resume: str | None = None,
) -> Step:
    """Create a Step with sensible defaults."""
    return Step(
        id=step_id,
        skill=skill,
        agent=agent,
        on=on or {"PASS": "review", "RETRY": "implement"},
        resume=resume,
    )


def _make_workflow(
    steps: list[Step] | None = None,
    cycles: list[CycleDefinition] | None = None,
) -> Workflow:
    """Create a Workflow with sensible defaults."""
    return Workflow(
        name="test-workflow",
        description="A test workflow",
        execution_policy="sequential",
        steps=steps or [_make_step()],
        cycles=cycles or [],
    )


def _make_state(
    issue: str = "42",
    last_transition_verdict: Verdict | None = None,
) -> SessionState:
    """Create a SessionState without filesystem side effects."""
    with patch.object(SessionState, "_persist"):
        state = SessionState(
            issue_number=issue,
            artifacts_dir=Path("/tmp/fake-artifacts"),
            sessions={},
            step_history=[],
            cycle_counts={},
            last_completed_step=None,
            last_transition_verdict=last_transition_verdict,
        )
    return state


# ============================================================
# 1. Basic prompt contains skill name reference
# ============================================================


@pytest.mark.small
class TestPromptContainsSkillName:
    """build_prompt output references the skill name."""

    def test_prompt_contains_skill(self) -> None:
        step = _make_step(skill="design-skill")
        workflow = _make_workflow(steps=[step])
        state = _make_state()

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "design-skill" in prompt


# ============================================================
# 2. Basic prompt contains issue number
# ============================================================


@pytest.mark.small
class TestPromptContainsIssueNumber:
    """build_prompt output contains the issue number."""

    def test_prompt_contains_issue(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="123")

        prompt = build_prompt(
            step,
            issue="123",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="123"),
            skill_root=_SKILL_ROOT,
        )

        assert "123" in prompt

    def test_prompt_emits_only_issue_id_and_issue_ref(self) -> None:
        """Phase 2: provider 中立変数 issue_id / issue_ref のみを注入する。

        Phase 1 で過渡的に併存していた issue_number alias は撤去済みのため、
        注入辞書に残っていないことを明示的に検証する。
        """
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="123")

        prompt = build_prompt(
            step,
            issue="123",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="123"),
            skill_root=_SKILL_ROOT,
        )

        assert "- issue_id: 123" in prompt
        assert "- issue_ref: #123" in prompt
        assert "issue_number" not in prompt


# ============================================================
# 3. Basic prompt contains step_id
# ============================================================


@pytest.mark.small
class TestPromptContainsStepId:
    """build_prompt output contains the step id."""

    def test_prompt_contains_step_id(self) -> None:
        step = _make_step(step_id="review-step")
        workflow = _make_workflow(steps=[step])
        state = _make_state()

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "review-step" in prompt


# ============================================================
# 4. Basic prompt contains valid statuses from step.on keys
# ============================================================


@pytest.mark.small
class TestPromptContainsValidStatuses:
    """build_prompt output includes the valid status values from step.on."""

    def test_prompt_contains_statuses(self) -> None:
        step = _make_step(on={"PASS": "__end__", "RETRY": "implement", "BACK": "design"})
        workflow = _make_workflow(steps=[step])
        state = _make_state()

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "PASS" in prompt
        assert "RETRY" in prompt
        assert "BACK" in prompt


# ============================================================
# 5. Prompt contains verdict output format instructions
# ============================================================


@pytest.mark.small
class TestPromptContainsVerdictFormat:
    """build_prompt output includes verdict format markers."""

    def test_prompt_contains_verdict_format(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state()

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "---VERDICT---" in prompt
        assert "---END_VERDICT---" in prompt


# ============================================================
# 6. Cycle variables injected when step is in a cycle
# ============================================================


@pytest.mark.small
class TestCycleVariablesInjected:
    """build_prompt includes cycle_count and max_iterations when step is in a cycle."""

    def test_cycle_variables_present(self) -> None:
        step = _make_step(step_id="implement")
        cycle = CycleDefinition(
            name="impl-loop",
            entry="implement",
            loop=["implement", "review"],
            max_iterations=3,
            on_exhaust="__end__",
        )
        workflow = _make_workflow(steps=[step], cycles=[cycle])
        state = _make_state()
        state.cycle_counts["impl-loop"] = 1

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        # Should contain the current iteration count and max
        assert "1" in prompt
        assert "3" in prompt


# ============================================================
# 7. Cycle variables NOT injected when step is not in a cycle
# ============================================================


@pytest.mark.small
class TestNoCycleVariablesWhenNotInCycle:
    """build_prompt does not include cycle info when the step is not in any cycle."""

    def test_no_cycle_variables(self) -> None:
        step = _make_step(step_id="standalone")
        workflow = _make_workflow(steps=[step], cycles=[])
        state = _make_state()

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "max_iterations" not in prompt.lower()
        assert "cycle_count" not in prompt.lower()


# ============================================================
# 8. previous_verdict injected when step has resume AND state has verdict
# ============================================================


@pytest.mark.small
class TestPreviousVerdictInjected:
    """build_prompt includes previous verdict when step.resume is set and state has a verdict."""

    def test_previous_verdict_present(self) -> None:
        prev_verdict = Verdict(
            status="RETRY",
            reason="Tests failed",
            evidence="pytest: 3 failed",
            suggestion="Fix import errors",
        )
        step = _make_step(resume="design")
        workflow = _make_workflow(steps=[step])
        state = _make_state(last_transition_verdict=prev_verdict)

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "RETRY" in prompt
        assert "Tests failed" in prompt


# ============================================================
# 9. previous_verdict NOT injected when step has no resume
# ============================================================


@pytest.mark.small
class TestNoPreviousVerdictWithoutResume:
    """build_prompt does not include previous verdict when step.resume is None."""

    def test_no_previous_verdict_without_resume(self) -> None:
        prev_verdict = Verdict(
            status="RETRY",
            reason="Tests failed",
            evidence="pytest: 3 failed",
            suggestion="Fix import errors",
        )
        step = _make_step(resume=None)
        workflow = _make_workflow(steps=[step])
        state = _make_state(last_transition_verdict=prev_verdict)

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        # The previous verdict's specific reason should NOT appear
        assert "Tests failed" not in prompt


# ============================================================
# 10. previous_verdict NOT injected when state has no verdict
# ============================================================


@pytest.mark.small
class TestNoPreviousVerdictWhenStateEmpty:
    """build_prompt does not include previous verdict when state has no verdict."""

    def test_no_previous_verdict_when_none(self) -> None:
        step = _make_step(resume="design")
        workflow = _make_workflow(steps=[step])
        state = _make_state(last_transition_verdict=None)

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        # Should not contain previous verdict markers
        # (The prompt should still be valid, just without previous verdict section)
        assert "previous_verdict" not in prompt.lower() or "none" in prompt.lower()


# ============================================================
# 11. pr_context (Issue local-pc5090-7)
# ============================================================


@pytest.mark.small
class TestPrContextInjection:
    """Issue local-pc5090-7: pr_id / pr_ref are conditionally injected via pr_context."""

    def test_pr_context_none_omits_pr_variables(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="42")

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "- pr_id:" not in prompt
        assert "- pr_ref:" not in prompt

    def test_pr_context_present_injects_pr_variables(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="42")

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            pr_context=PRContext(pr_id="42", pr_ref="gl:42"),
            skill_root=_SKILL_ROOT,
        )

        assert "- pr_id: 42" in prompt
        assert "- pr_ref: gl:42" in prompt

    def test_pr_context_default_is_none(self) -> None:
        """Backward compatibility: no-arg call works with default None."""
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="42")

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        assert "- issue_id: 42" in prompt


# ============================================================
# 12. verdict_path injection + 出力要件契約 (Issue #220)
# ============================================================


@pytest.mark.small
class TestVerdictPathInjection:
    """Issue #220: verdict_path 注入と verdict.yaml 保存 + comment 末尾追記契約。"""

    def test_verdict_path_present_injects_variable_and_contract(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="42")

        path = "/abs/.kaji-artifacts/42/runs/2606041200/steps/implement/attempt-001/verdict.yaml"
        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            verdict_path=path,
            skill_root=_SKILL_ROOT,
        )

        # context 変数として注入される
        assert f"- verdict_path: {path}" in prompt
        # 出力要件に保存先 path と comment 末尾追記契約が含まれる
        assert f"`{path}`" in prompt
        assert "to the end of the work-report Issue comment" in prompt
        assert "the harness's completion trigger" in prompt
        assert prompt.index("to the end of the work-report Issue comment") < prompt.index(
            "kaji verdict publish"
        )
        # stdout 互換 block も残る
        assert "---VERDICT---" in prompt
        assert "---END_VERDICT---" in prompt

    def test_verdict_path_none_uses_placeholder_and_omits_variable(self) -> None:
        step = _make_step()
        workflow = _make_workflow(steps=[step])
        state = _make_state(issue="42")

        prompt = build_prompt(
            step,
            issue="42",
            state=state,
            workflow=workflow,
            issue_context=make_issue_context(issue_id="42"),
            skill_root=_SKILL_ROOT,
        )

        # 注入されない（context header に出ない）
        assert "- verdict_path:" not in prompt
        # placeholder で契約はレンダリングされる
        assert "[verdict_path]" in prompt


# ============================================================
# 12b. verdict 出力例が YAML として読める (Issue #536)
# ============================================================

_VERDICT_KEYS = {"status", "reason", "evidence", "suggestion"}
_BLOCK_SCALAR_KEYS = ("reason", "evidence", "suggestion")
_VERDICT_PATH = "/abs/.kaji-artifacts/42/runs/2606041200/steps/implement/attempt-001/verdict.yaml"


def _prompt_for_example(on: dict[str, str], verdict_path: str | None) -> str:
    step = _make_step(on=on)
    return build_prompt(
        step,
        issue="42",
        state=_make_state(issue="42"),
        workflow=_make_workflow(steps=[step]),
        issue_context=make_issue_context(issue_id="42"),
        verdict_path=verdict_path,
        skill_root=_SKILL_ROOT,
    )


def _delimiter_example(prompt: str) -> str:
    """出力要件の ``---VERDICT---`` block の本文を返す。"""
    match = STRICT_PATTERN.search(prompt)
    assert match is not None
    return match.group(1)


_EXAMPLE_CASES = [
    pytest.param({"PASS": "review", "ABORT": "__end__"}, _VERDICT_PATH, id="pass-abort-path"),
    pytest.param({"PASS": "review", "ABORT": "__end__"}, None, id="pass-abort-placeholder"),
    pytest.param(
        {"PASS": "review", "RETRY": "implement", "BACK": "design"},
        _VERDICT_PATH,
        id="pass-retry-back-path",
    ),
    pytest.param(
        {"PASS": "review", "RETRY": "implement", "BACK": "design"},
        None,
        id="pass-retry-back-placeholder",
    ),
]


@pytest.mark.small
class TestVerdictExampleIsValidYaml:
    """Issue #536: 出力例をそのまま写しても ``yaml.safe_load`` で読める。"""

    @pytest.mark.parametrize(("on", "verdict_path"), _EXAMPLE_CASES)
    def test_delimiter_example_is_yaml_mapping(
        self, on: dict[str, str], verdict_path: str | None
    ) -> None:
        data = yaml.safe_load(_delimiter_example(_prompt_for_example(on, verdict_path)))

        assert isinstance(data, dict)
        assert set(data) == _VERDICT_KEYS
        assert "ABORT/BACK" not in str(data["suggestion"])

    @pytest.mark.parametrize(("on", "verdict_path"), _EXAMPLE_CASES)
    def test_examples_use_block_scalars(self, on: dict[str, str], verdict_path: str | None) -> None:
        prompt = _prompt_for_example(on, verdict_path)

        lines = _delimiter_example(prompt).splitlines()
        for key in _BLOCK_SCALAR_KEYS:
            assert f"{key}: |" in lines, f"{key} must be a literal block scalar"


# ============================================================
# 12c. verdict.yaml は kaji verdict publish で公開する (Issue #568)
# ============================================================


def _publish_command_block(prompt: str) -> str:
    """出力要件の手順 3 に示される bash code block の本文を返す。"""
    lines = prompt.splitlines()
    step3 = next(i for i, line in enumerate(lines) if line.startswith("3. "))
    start = next(i for i in range(step3, len(lines)) if lines[i] == "```bash")
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "```")
    return "\n".join(lines[start + 1 : end])


@pytest.mark.small
class TestVerdictPublishInstruction:
    """Issue #568: agent に verdict.yaml を手書きさせず、publish コマンドを示す。"""

    @pytest.mark.parametrize(("on", "verdict_path"), _EXAMPLE_CASES)
    def test_step3_shows_publish_command_with_quoted_heredocs(
        self, on: dict[str, str], verdict_path: str | None
    ) -> None:
        prompt = _prompt_for_example(on, verdict_path)
        command = _publish_command_block(prompt)

        assert command.startswith("kaji verdict publish --status=STATUS")
        for field in ("reason", "evidence", "suggestion"):
            assert f"""--{field}="$(cat <<'KAJI_VERDICT_EOF'""" in command
        assert f"Replace `STATUS` with exactly one of {' | '.join(on)}" in prompt

    @pytest.mark.parametrize(("on", "verdict_path"), _EXAMPLE_CASES)
    def test_no_handwritten_yaml_instruction(
        self, on: dict[str, str], verdict_path: str | None
    ) -> None:
        prompt = _prompt_for_example(on, verdict_path)
        target = verdict_path or "[verdict_path]"

        assert "pure YAML" not in prompt
        assert f"saved to `{target}`" not in prompt
        assert f"Do not write to `{target}` directly" in prompt
        assert f"Do not hand-write `{target}`" in prompt

    def test_exit_code_guidance(self) -> None:
        prompt = _prompt_for_example({"PASS": "review", "ABORT": "__end__"}, _VERDICT_PATH)

        assert "exit 0: published" in prompt
        assert "exit 1: invalid input" in prompt
        assert "rerun the same command" in prompt
        assert "exit 2 / 3: rerunning will not help" in prompt

    def test_comment_and_stdout_steps_precede_publish(self) -> None:
        prompt = _prompt_for_example({"PASS": "review", "ABORT": "__end__"}, _VERDICT_PATH)

        comment = prompt.index(
            "1. Append the following `---VERDICT---` block to the end of the work-report"
        )
        stdout = prompt.index("2. For compatibility, also print the same block to stdout")
        publish = prompt.index("3. Finally, publish the same content with the following command")
        assert comment < stdout < publish
        assert "Writing rules (notes outside the YAML)" in prompt


# ============================================================
# Attempt deadline (Issue #421)
# ============================================================


def _deadline(timeout: int, started_at: datetime) -> AttemptDeadline:
    return AttemptDeadline(timeout_seconds=timeout, started_at=started_at, started_monotonic=1000.0)


def _prompt_with_deadline(step: Step, deadline: AttemptDeadline | None) -> str:
    return build_prompt(
        step,
        issue="42",
        state=_make_state(issue="42"),
        workflow=_make_workflow(steps=[step]),
        issue_context=make_issue_context(issue_id="42"),
        verdict_path="/tmp/v.yaml",
        attempt_deadline=deadline,
        skill_root=_SKILL_ROOT,
    )


@pytest.mark.small
class TestAttemptDeadlineInjection:
    """prompt が attempt の timeout 秒数と UTC 絶対 deadline を表示する（Issue #421）。"""

    def test_reproduces_incident_393_timeout_visible_in_prompt(self) -> None:
        """OB: timeout=6000 の implement prompt に timeout / deadline が出なかった。"""
        step = Step(
            id="implement",
            skill="kaji-issue-implement",
            agent="codex",
            timeout=6000,
            on={"PASS": "end", "RETRY": "implement", "ABORT": "end"},
        )
        started = datetime(2026, 10, 3, 4, 27, 28, 987654, tzinfo=UTC)

        prompt = _prompt_with_deadline(step, _deadline(6000, started))

        assert "- step_timeout_seconds: 6000" in prompt
        assert "- attempt_started_at_utc: 2026-10-03T04:27:28Z" in prompt
        assert "- attempt_deadline_utc: 2026-10-03T06:07:28Z" in prompt

    def test_subsecond_is_truncated_toward_earlier_deadline(self) -> None:
        started = datetime(2026, 10, 3, 4, 27, 28, 999999, tzinfo=UTC)

        prompt = _prompt_with_deadline(_make_step(), _deadline(60, started))

        assert "- attempt_deadline_utc: 2026-10-03T04:28:28Z" in prompt

    def test_deadline_section_present_before_output_requirements(self) -> None:
        started = datetime(2026, 10, 3, 4, 27, 28, tzinfo=UTC)

        prompt = _prompt_with_deadline(_make_step(), _deadline(6000, started))

        assert "## Execution deadline" in prompt
        assert (
            "2026-10-03T06:07:28Z"
            in prompt.split("## Execution deadline")[1].split("## Output requirements")[0]
        )
        assert prompt.index("## Execution deadline") < prompt.index("## Output requirements")
        assert "date -u +%Y-%m-%dT%H:%M:%SZ" in prompt

    def test_none_omits_variables_and_section(self) -> None:
        prompt = _prompt_with_deadline(_make_step(), None)

        assert "step_timeout_seconds" not in prompt
        assert "attempt_started_at_utc" not in prompt
        assert "attempt_deadline_utc" not in prompt
        assert "## Execution deadline" not in prompt

    def test_tiny_timeout_is_rendered(self) -> None:
        started = datetime(2026, 10, 3, 23, 59, 59, tzinfo=UTC)

        prompt = _prompt_with_deadline(_make_step(), _deadline(1, started))

        assert "- step_timeout_seconds: 1" in prompt
        assert "- attempt_deadline_utc: 2026-10-04T00:00:00Z" in prompt

    def test_section_does_not_recommend_status_outside_candidates(self) -> None:
        """on に RETRY がない step の prompt に RETRY が現れない。"""
        step = _make_step(on={"PASS": "end", "ABORT": "end"})
        started = datetime(2026, 10, 3, 4, 27, 28, tzinfo=UTC)

        prompt = _prompt_with_deadline(step, _deadline(6000, started))

        assert "RETRY" not in prompt
        assert "status: PASS | ABORT" in prompt


# ============================================================
# Issue #408: skill invocation line is backend-specific
# ============================================================


def _build(step: Step) -> str:
    return build_prompt(
        step,
        issue="42",
        state=_make_state(),
        workflow=_make_workflow(steps=[step]),
        issue_context=make_issue_context(issue_id="42"),
        skill_root=_SKILL_ROOT,
    )


@pytest.mark.small
class TestSkillInvocationLine:
    """Codex は ``$<skill>`` mention、それ以外は従来のバッククォート形式。"""

    def test_codex_uses_dollar_mention(self) -> None:
        step = _make_step(skill="review", agent="codex")

        assert skill_invocation_line(step) == "$review — run this skill."

    @pytest.mark.parametrize("agent", ["claude", "antigravity"])
    def test_other_agents_keep_backtick_form(self, agent: str) -> None:
        step = _make_step(skill="review", agent=agent)

        assert skill_invocation_line(step) == "Run the skill `review`."

    def test_codex_prompt_first_line_is_dollar_mention(self) -> None:
        """再現テスト: 修正前は先頭行がバッククォート形式で FAIL する。"""
        prompt = _build(_make_step(skill="review", agent="codex"))

        assert prompt.splitlines()[0] == "$review — run this skill."
        assert "the skill `review`" not in prompt

    @pytest.mark.parametrize("agent", ["claude", "antigravity"])
    def test_non_codex_prompt_first_line_unchanged(self, agent: str) -> None:
        prompt = _build(_make_step(skill="review", agent=agent))

        assert prompt.splitlines()[0] == "Run the skill `review`."

    def test_body_after_first_line_is_backend_independent(self) -> None:
        codex_body = _build(_make_step(agent="codex")).splitlines()[1:]
        claude_body = _build(_make_step(agent="claude")).splitlines()[1:]

        assert codex_body == claude_body

    @pytest.mark.parametrize("session_id", [None, "thread-1"])
    def test_codex_cli_positional_prompt_starts_with_mention(self, session_id: str | None) -> None:
        """新規・resume とも build_prompt 出力経由で最終位置引数が ``$<skill> `` で始まる。"""
        step = _make_step(skill="review", agent="codex")
        prompt = _build(step)

        args = build_cli_args(step, prompt, Path("/work"), session_id, "auto")

        assert args[-1].startswith("$review ")


# ============================================================
# Output language (Issue #582)
# ============================================================

_CJK_RE = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")


def _build_full(
    output_language: str | None = None,
    skill_root: str = _SKILL_ROOT,
    agent: str = "claude",
) -> str:
    """deadline・verdict_path・cycle・previous_verdict を含む最大構成の prompt を返す。"""
    step = _make_step(resume="implement", agent=agent)
    cycle = CycleDefinition(
        name="impl", entry="implement", loop=["implement"], max_iterations=3, on_exhaust="ABORT"
    )
    verdict = Verdict(status="RETRY", reason="r", evidence="e", suggestion="s")
    deadline = AttemptDeadline.start(timeout_seconds=600)
    language_kwargs: dict[str, str] = {}
    if output_language is not None:
        language_kwargs["output_language"] = output_language
    return build_prompt(
        step,
        "42",
        _make_state(last_transition_verdict=verdict),
        _make_workflow(steps=[step], cycles=[cycle]),
        issue_context=make_issue_context(issue_id="42"),
        pr_context=PRContext(pr_id="7", pr_ref="#7"),
        verdict_path="/tmp/verdict.yaml",
        attempt_deadline=deadline,
        skill_root=skill_root,
        **language_kwargs,
    )


@pytest.mark.small
class TestOutputLanguage:
    """``output_language`` 変数と ``## Output language`` 節（Issue #582）。"""

    def test_configured_language_is_injected(self) -> None:
        prompt = _build_full(output_language="ja")
        assert "- output_language: ja" in prompt
        section = prompt.split("## Output language")[1].split("## ")[0]
        assert "`ja`" in section

    def test_default_language_is_en_and_section_is_present(self) -> None:
        prompt = _build_full()
        assert "- output_language: en" in prompt
        section = prompt.split("## Output language")[1].split("## ")[0]
        assert "`en`" in section

    def test_section_precedes_output_requirements(self) -> None:
        prompt = _build_full(output_language="ja")
        assert prompt.index("## Output language") < prompt.index("## Output requirements")

    @pytest.mark.parametrize("language", ["en", "ja"])
    def test_prompt_has_no_japanese_text(self, language: str) -> None:
        prompt = _build_full(output_language=language)
        assert _CJK_RE.findall(prompt) == []


# ============================================================
# Skill source (Issue #728)
# ============================================================


def _skill_source_section(prompt: str) -> str:
    return prompt.split("## Skill source\n")[1].split("\n## ")[0]


@pytest.mark.small
class TestSkillSource:
    """従う skill files の写しを、起動した checkout の絶対パスで示す（Issue #728）。"""

    def test_section_names_the_copy_to_follow(self) -> None:
        section = _skill_source_section(_build_full(skill_root="/repo/main/.claude/skills"))

        assert "Follow the skill files" in section
        assert "`/repo/main/.claude/skills`" in section
        assert "`_shared/`" in section
        assert "even after you move to `worktree_dir`" in section

    def test_copy_in_another_checkout_is_a_deliverable(self) -> None:
        section = _skill_source_section(_build_full())

        assert "another checkout" in section
        assert "is a deliverable" in section
        assert "do not follow it as the procedure of this step" in section

    def test_rule_excludes_repository_procedures_and_quality_gate(self) -> None:
        section = _skill_source_section(_build_full())

        assert "covers only the skill files" in section
        assert "`AGENTS.md`" in section
        assert "quality gate" in section

    def test_section_follows_context_variables(self) -> None:
        headings = [line for line in _build_full().splitlines() if line.startswith("## ")]

        start = headings.index("## Context variables")
        assert headings[start + 1] == "## Skill source"
        assert headings.index("## Skill source") < headings.index("## Output requirements")

    @pytest.mark.parametrize("agent", ["codex", "antigravity"])
    def test_section_is_the_same_for_every_agent(self, agent: str) -> None:
        assert _skill_source_section(_build_full(agent=agent)) == _skill_source_section(
            _build_full(agent="claude")
        )


@pytest.mark.medium
class TestSharedRuleFiles:
    """``_shared/`` の共通文書は、案内先にあるものだけを示す（Issue #781 / #841 / #842）。"""

    @pytest.mark.parametrize("skill_dir", [".claude/skills", "tools/skills"])
    @pytest.mark.parametrize(
        "present",
        [
            (),
            ("principles.md",),
            ("output-language.md",),
            ("principles.md", "output-language.md"),
        ],
    )
    def test_prompt_names_only_the_files_that_exist(
        self, tmp_path: Path, skill_dir: str, present: tuple[str, ...]
    ) -> None:
        skill_root = tmp_path / skill_dir
        shared = skill_root / "_shared"
        skill_root.mkdir(parents=True)
        for name in present:
            shared.mkdir(exist_ok=True)
            (shared / name).write_text("rules\n", encoding="utf-8")

        prompt = _build_full(output_language="ja", skill_root=str(skill_root))

        language_section = prompt.split("## Output language\n")[1].split("\n## ")[0]
        for name, section, line in (
            (
                "principles.md",
                _skill_source_section(prompt),
                f"- Read `{shared}/principles.md` first and follow it in every decision of this step",
            ),
            (
                "output-language.md",
                language_section,
                f"- Follow `{shared}/output-language.md` for how to write and read headings",
            ),
        ):
            assert (name in prompt) is (name in present)
            assert (line in section.splitlines()) is (name in present)
        # 言語の値と、その言語で書く指示は、規則のファイルがなくても残る
        assert "- output_language: ja\n" in prompt
        assert "Write the human-readable artifacts of this step in `ja`" in language_section
        # 行を省いても、節の間の空行は 1 行のまま
        assert "\n\n\n" not in prompt


@pytest.mark.medium
@pytest.mark.parametrize("step_id", ["pr", None])
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("official/dev.yaml", "true"),
        ("official/docs.yaml", "false"),
        ("custom/dev/dev-small.yaml", "false"),
    ],
)
def test_pr_requires_code_review_follows_the_workflow(
    path: str, expected: str, step_id: str | None
) -> None:
    """値は workflow の定義だけで決まり、始めた工程には左右されない（Issue #800）。"""
    root = Path(__file__).resolve().parent.parent
    workflow = load_workflow(root / ".kaji/wf" / path)
    step = next(
        step for step in workflow.steps if step.skill and (step_id is None or step.id == step_id)
    )
    prompt = build_prompt(
        step,
        issue="42",
        state=_make_state(),
        workflow=workflow,
        issue_context=make_issue_context(issue_id="42"),
        skill_root=_SKILL_ROOT,
    )
    assert f"\n- pr_requires_code_review: {expected}\n" in prompt

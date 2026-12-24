"""判定コメントを投稿する skill が verdict marker を常に付けることを確認する（#547, #554）。

marker の無い作業報告は runner の comment fallback で全 step の候補に残るため、
review-ready / fix / verify / i-doc 系の判定コメントと、final-check（docs 系）/
start / close の報告コメントにも ``--verdict-step`` / ``--verdict-status`` を付ける。marker を読む側は
``kaji issue read-verdicts`` で、``tests/test_verdict_history.py`` が検証する（#720）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parent.parent
_SKILLS = _REPO / ".claude/skills"
_WORKFLOWS = _REPO / ".kaji/wf"

# skill -> workflow YAML 上の step id（設計書「skill と step id の対応」）。
_PRODUCER_STEP_IDS: dict[str, str] = {
    "kaji-issue-review-ready": "review-ready",
    "kaji-issue-fix-ready": "fix-ready",
    "kaji-issue-fix-design": "fix-design",
    "kaji-issue-verify-design": "verify-design",
    "kaji-issue-fix-code": "fix-code",
    "kaji-issue-verify-code": "verify-code",
    "kaji-i-doc-update": "doc-update",
    "kaji-i-doc-review": "doc-review",
    "kaji-i-doc-fix": "doc-fix",
    "kaji-i-doc-verify": "doc-verify",
    "kaji-i-doc-final-check": "final-check",
    "kaji-issue-close": "close",
}
# kaji-issue-start は Issue #569 で exec_script（``kaji_harness.issue_start``）へ移り、SKILL.md から
# コメントを投稿しない。start marker の付与と PASS 時のみの投稿は ``tests/test_issue_start.py`` /
# ``tests/test_issue_start_large_local.py`` が検証する。

# 成功時だけ報告コメントを投稿する skill。marker の status は返却 status と一致させるため PASS 固定。
_PASS_ONLY_REPORTERS: tuple[str, ...] = ("kaji-issue-close",)

_COMMENT_START_RE = re.compile(r'^[ \t]*(?:kaji|"\$KAJI") issue comment\b', re.MULTILINE)
_BODY_ARG_RE = re.compile(r"--body(?:-file)?\b")
_STEP_FLAG_RE = re.compile(r"--verdict-step (?P<step>\S+) --verdict-status (?P<status>\S+)")
_STATUS_TOKEN_RE = re.compile(r"^(<STATUS>|PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)$")


def _read_skill(skill: str) -> str:
    return (_SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")


def _comment_commands(text: str) -> list[str]:
    """SKILL.md 内の ``kaji issue comment`` 呼び出し（起動スクリプト経由を含む）を、行継続を含む 1 コマンド単位で返す。"""
    commands: list[str] = []
    for match in _COMMENT_START_RE.finditer(text):
        lines: list[str] = []
        for line in text[match.start() :].splitlines():
            lines.append(line)
            if not line.rstrip().endswith("\\"):
                break
        commands.append("\n".join(lines))
    return commands


def _verdict_flags(command: str) -> tuple[str, str] | None:
    """body 引数より前にある ``--verdict-step`` / ``--verdict-status`` の値を返す。"""
    body = _BODY_ARG_RE.search(command)
    head = command[: body.start()] if body else command
    flags = _STEP_FLAG_RE.search(head)
    if flags is None:
        return None
    return flags.group("step"), flags.group("status")


def _workflow_step_ids() -> dict[str, set[str]]:
    step_ids: dict[str, set[str]] = {}
    for path in sorted(_WORKFLOWS.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for step in data.get("steps", []) or []:
            if "skill" in step:
                step_ids.setdefault(step["skill"], set()).add(step["id"])
    return step_ids


@pytest.mark.small
class TestProducerSkillsAttachVerdictMarker:
    """判定・報告コメントを投稿する skill が常に marker を付ける（OB の回帰）。"""

    @pytest.mark.parametrize(("skill", "step_id"), sorted(_PRODUCER_STEP_IDS.items()))
    def test_every_comment_command_has_verdict_flags(self, skill: str, step_id: str) -> None:
        commands = _comment_commands(_read_skill(skill))
        assert commands, f"{skill}: kaji issue comment の呼び出しが無い"
        for command in commands:
            flags = _verdict_flags(command)
            assert flags is not None, f"{skill}: body 引数より前に verdict フラグが無い\n{command}"
            step, status = flags
            assert step == step_id, f"{skill}: --verdict-step {step} (期待: {step_id})"
            assert _STATUS_TOKEN_RE.match(status), f"{skill}: --verdict-status {status}"

    def test_review_ready_templates_fix_each_status(self) -> None:
        commands = _comment_commands(_read_skill("kaji-issue-review-ready"))
        statuses = sorted(flags[1] for c in commands if (flags := _verdict_flags(c)))
        assert statuses == ["ABORT", "PASS", "RETRY"]

    @pytest.mark.parametrize("skill", _PASS_ONLY_REPORTERS)
    def test_success_only_reports_fix_pass(self, skill: str) -> None:
        commands = _comment_commands(_read_skill(skill))
        statuses = [flags[1] for c in commands if (flags := _verdict_flags(c))]
        assert statuses == ["PASS"], f"{skill}: --verdict-status {statuses}"

    def test_fix_ready_uses_marker_instead_of_heading_search(self) -> None:
        text = _read_skill("kaji-issue-fix-ready")
        assert 'from the latest "Readiness review" comment' not in text
        assert "step=review-ready" in text


@pytest.mark.medium
class TestProducerStepIdsMatchWorkflows:
    """SKILL.md の ``--verdict-step`` が全 workflow の step id と一致する。"""

    @pytest.mark.parametrize(("skill", "step_id"), sorted(_PRODUCER_STEP_IDS.items()))
    def test_skill_maps_to_single_step_id(self, skill: str, step_id: str) -> None:
        step_ids = _workflow_step_ids().get(skill)
        assert step_ids == {step_id}, f"{skill}: workflow 上の step id = {step_ids}"
        flagged = {
            flags[0] for c in _comment_commands(_read_skill(skill)) if (flags := _verdict_flags(c))
        }
        assert flagged == {step_id}

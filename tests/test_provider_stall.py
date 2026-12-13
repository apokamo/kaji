"""Issue #661: provider-error stall detection, bounded continue resends and early exit.

Small tests pin the resend-prompt screen predicate and the shared ``continue-ledger.json``
contract. Medium tests drive ``execute_interactive_terminal_herdr`` with an in-process fake
Herdr (patched at ``_run_herdr``), a fake clock (``time`` in the Herdr module) and a real
``terminal.log`` / recorder state file in ``tmp_path``.
"""

from __future__ import annotations

import json
import multiprocessing
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from kaji_harness import continue_ledger
from kaji_harness.cli import is_transient_error_text
from kaji_harness.continue_ledger import LedgerOwner
from kaji_harness.errors import (
    CLIExecutionError,
    ContinueSendRefused,
    StepTimeoutError,
    WatchPreconditionError,
)
from kaji_harness.interactive_terminal_common import claude_resend_prompt_error
from kaji_harness.interactive_terminal_herdr import execute_interactive_terminal_herdr
from kaji_harness.interactive_terminal_recorder import state_path
from kaji_harness.models import Step
from kaji_harness.recovery.classify import _classify_dispatch
from kaji_harness.recovery.snapshot import FailureSnapshot
from kaji_harness.watch import service
from kaji_harness.watch.models import StepArtifactsModel, WatchEventFile
from tests.test_interactive_terminal_herdr_session import _ORIGIN, FakeHerdr

_HERDR = "kaji_harness.interactive_terminal_herdr"

# #613 の実ログ（run 261202021853）の末尾を縮めたもの。ANSI・NBSP・`\r` の redraw を残す。
_REAL_TAIL = (
    "\x1b[2K\x1b[1G\x1b[38;5;246m●\x1b[39m\r\n"
    "\x1b[31m●\x1b[39mAPI Error: Connection lost\r\n"
    "mid-response. The response above may be\r\n"
    "incomplete.\r\n"
    "\x1b[2m❯\xa0Resend your message to try again\x1b[22m\r\n"
    "\x1b[2m(shift+tab o cycle)\x1b[22m\r"
    "\x1b[2KChecking for updates…\r"
)
_WORK_OUTPUT = "● Reading files…\r\n⎿ ok\r\n"


# ============================================================
# Small: resend-prompt screen predicate
# ============================================================


@pytest.mark.small
class TestClaudeResendPromptError:
    def test_real_log_tail_matches(self) -> None:
        assert claude_resend_prompt_error(_WORK_OUTPUT + _REAL_TAIL) == "try again"

    @pytest.mark.parametrize("redraws", [2, 50])
    def test_footer_only_redraws_still_match(self, redraws: int) -> None:
        """PR #664 review: 停止中の足元の再描画が何行積もっても、画面が同じなら一致を保つ。"""
        footer = "\x1b[2KChecking for updates…\r" * redraws + "\x1b[2m(shift+tab o cycle)\x1b[22m\r"
        assert claude_resend_prompt_error(_WORK_OUTPUT + _REAL_TAIL + footer) == "try again"

    def test_reply_after_footer_redraws_does_not_match(self) -> None:
        footer = "\x1b[2KChecking for updates…\r" * 5
        text = _REAL_TAIL + footer + "● continuing the work\r\n" + footer
        assert claude_resend_prompt_error(text) is None

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                "● Please try again after changing the fixture.\r\n● Done.\r\n❯ \r\n",
                id="plain-try-again-then-empty-input",
            ),
            pytest.param(_REAL_TAIL + "● continuing the work\r\n", id="recovered-short-reply"),
            pytest.param(
                "● working\r\n❯\xa0Resend your message to try again\r\n(shift+tab o cycle)\r\n",
                id="no-api-error-before-prompt",
            ),
            pytest.param(_REAL_TAIL + "✻ Thinking… (3s)\r\n", id="spinner-after-prompt"),
            pytest.param(
                "● The screen said: API Error: Connection lost and "
                "❯ Resend your message to try again\r\n● next step\r\n",
                id="quoted-in-reply",
            ),
            pytest.param("", id="empty"),
        ],
    )
    def test_false_positives_do_not_match(self, text: str) -> None:
        assert claude_resend_prompt_error(text) is None


# ============================================================
# Small: continue ledger
# ============================================================


def _seed(attempt: Path, records: list[dict[str, Any]]) -> None:
    attempt.mkdir(parents=True, exist_ok=True)
    (attempt / continue_ledger.CONTINUE_LEDGER_FILENAME).write_text(
        json.dumps({"schema_version": 1, "records": records}), encoding="utf-8"
    )


def _rec(sender: str, claimed: float, result: str, settled: float | None) -> dict[str, Any]:
    return {
        "sender": sender,
        "claimed_at": claimed,
        "lease_until": claimed + continue_ledger.CONTINUE_LEASE_SECONDS,
        "result": result,
        "settled_at": settled,
    }


@pytest.mark.small
class TestContinueLedger:
    def test_empty_ledger_may_send_not_give_up(self, tmp_path: Path) -> None:
        view = continue_ledger.inspect(tmp_path, now=0.0)
        assert (view.may_send, view.may_give_up, view.sends) == (True, False, 0)

    def test_claim_records_pending_before_send(self, tmp_path: Path) -> None:
        number = continue_ledger.claim(tmp_path, sender="runner", now=10.0)
        assert number == 1
        data = json.loads((tmp_path / continue_ledger.CONTINUE_LEDGER_FILENAME).read_text())
        assert data["records"][0]["result"] == "pending"
        assert data["records"][0]["lease_until"] == 70.0

    @pytest.mark.parametrize(
        ("records", "now", "may_send", "may_give_up"),
        [
            pytest.param([_rec("runner", 0, "sent", 1)], 100.0, False, False, id="cooldown"),
            pytest.param([_rec("runner", 0, "sent", 1)], 121.0, True, False, id="after-cooldown"),
            pytest.param(
                [_rec("runner", 0, "sent", 1)] * 2 + [_rec("watch-triage", 300, "pending", None)],
                330.0,
                False,
                False,
                id="live-pending",
            ),
            pytest.param(
                [_rec("runner", 0, "sent", 1), _rec("runner", 200, "pending", None)],
                260.0,
                False,
                False,
                id="lease-expired-pending-in-grace",
            ),
            pytest.param(
                [_rec("runner", 0, "sent", 1), _rec("runner", 200, "pending", None)],
                380.0,
                False,
                True,
                id="lease-expired-pending-after-grace",
            ),
            pytest.param(
                [_rec("runner", t, "sent", t + 1) for t in (0, 200, 400)],
                500.0,
                False,
                False,
                id="limit-in-grace",
            ),
            pytest.param(
                [_rec("runner", t, "sent", t + 1) for t in (0, 200, 400)],
                521.0,
                False,
                True,
                id="limit-after-grace",
            ),
            pytest.param([_rec("runner", 0, "uncertain", 1)], 50.0, False, False, id="uncertain"),
            pytest.param(
                [_rec("runner", 0, "uncertain", 1)], 121.0, False, True, id="uncertain-after-grace"
            ),
            pytest.param([_rec("runner", 0, "failed", 1)], 121.0, True, False, id="failed-retry"),
        ],
    )
    def test_inspect_table(
        self,
        tmp_path: Path,
        records: list[dict[str, Any]],
        now: float,
        may_send: bool,
        may_give_up: bool,
    ) -> None:
        _seed(tmp_path, records)
        view = continue_ledger.inspect(tmp_path, now=now)
        assert (view.may_send, view.may_give_up) == (may_send, may_give_up)

    def test_broken_ledger_neither_sends_nor_gives_up(self, tmp_path: Path) -> None:
        (tmp_path / continue_ledger.CONTINUE_LEDGER_FILENAME).write_text("{", encoding="utf-8")
        view = continue_ledger.inspect(tmp_path, now=1000.0)
        assert (view.may_send, view.may_give_up, view.valid) == (False, False, False)
        assert continue_ledger.claim(tmp_path, sender="runner", now=1000.0) is None

    def test_late_settle_after_lease_is_refused(self, tmp_path: Path) -> None:
        number = continue_ledger.claim(tmp_path, sender="runner", now=0.0)
        assert number is not None
        assert continue_ledger.settle(tmp_path, number, "sent", now=60.0) is False
        view = continue_ledger.inspect(tmp_path, now=61.0)
        assert view.has_uncertain and not view.may_send

    def test_claim_rechecks_under_lock(self, tmp_path: Path) -> None:
        """inspect と claim の間に他方が claim したら、後の claim は拒否される。"""
        assert continue_ledger.inspect(tmp_path, now=0.0).may_send
        assert continue_ledger.claim(tmp_path, sender="watch-triage", now=0.0) == 1
        assert continue_ledger.claim(tmp_path, sender="runner", now=0.0) is None

    def test_alternating_senders_never_exceed_limit(self, tmp_path: Path) -> None:
        now = 0.0
        claimed = 0
        for index in range(10):
            sender = "runner" if index % 2 == 0 else "watch-triage"
            number = continue_ledger.claim(tmp_path, sender=sender, now=now)
            if number is not None:
                claimed += 1
                assert continue_ledger.settle(tmp_path, number, "sent", now=now + 1)
            now += 200.0
        assert claimed == continue_ledger.CONTINUE_MAX_SENDS

    def test_owner_round_trip(self, tmp_path: Path) -> None:
        owner = LedgerOwner(pane_id="w1:p2", origin_pane=_ORIGIN, kaji_run="run-1")
        continue_ledger.register_owner(tmp_path, owner)
        assert continue_ledger.read_owner(tmp_path) == owner


def _claim_in_child(attempt: str, sender: str, queue: Any) -> None:
    queue.put(continue_ledger.claim(Path(attempt), sender=sender, now=0.0))  # type: ignore[arg-type]


@pytest.mark.medium
def test_concurrent_claims_from_two_processes_are_serialized(tmp_path: Path) -> None:
    context = multiprocessing.get_context("fork")
    queue = context.Queue()
    workers = [
        context.Process(target=_claim_in_child, args=(str(tmp_path), sender, queue))
        for sender in ("runner", "watch-triage")
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
    results = sorted((queue.get(timeout=5) for _ in workers), key=lambda value: value or 0)
    assert results == [None, 1]


# ============================================================
# Small: the early-exit detail classifies as a recovery candidate
# ============================================================


def _snapshot(error: str, step: str = "implement") -> FailureSnapshot:
    return FailureSnapshot(
        run_id="r", run_dir=Path("/nonexistent"), failed_step=step, attempt_error=error
    )


@pytest.mark.small
def test_early_exit_detail_is_transient_candidate(tmp_path: Path) -> None:
    from kaji_harness.interactive_terminal_herdr import (
        _PROVIDER_STALL_PREFIX,
        _recorded_exit_detail,
    )

    log = tmp_path / "terminal.log"
    log.write_text(_WORK_OUTPUT + _REAL_TAIL, encoding="utf-8")
    state_path(log).write_text("recording\n", encoding="ascii")
    detail, kind = _recorded_exit_detail(log, prefix=_PROVIDER_STALL_PREFIX)
    assert kind == "provider_error"
    error = CLIExecutionError("implement", 1, detail)
    assert is_transient_error_text(str(error))
    classified = _classify_dispatch(_snapshot(str(error)), "CLIExecutionError")
    assert classified.recoverability_hint == "candidate"


# ============================================================
# Medium: the verdict-wait loop
# ============================================================


@dataclass
class StallHerdr(FakeHerdr):
    """FakeHerdr with ``agent_status``, input requests and a clock-stamped call log."""

    agent_status: str | None = "idle"
    send_text_errors: list[str | None] = field(default_factory=list)
    send_keys_errors: list[str | None] = field(default_factory=list)
    sends: list[float] = field(default_factory=list)
    clock: Callable[[], float] = lambda: 0.0
    on_enter: Callable[[], None] | None = None
    fail_pane_get: bool = False
    foreign_tokens: bool = False

    def _info(self, pane: Any) -> dict[str, object]:
        info = super()._info(pane)
        if self.foreign_tokens and pane.pane_id != _ORIGIN:
            info["tokens"] = {"kaji_origin": "w9:p9", "kaji_run": "other"}
        if self.agent_status is not None:
            info["agent_status"] = self.agent_status
        return info

    def _dispatch(self, arguments: list[str]) -> str:
        command = arguments[:2]
        if command == ["pane", "get"] and self.fail_pane_get and arguments[2] != _ORIGIN:
            raise self._fail("pane get failed")
        if command == ["pane", "send-text"]:
            error = self.send_text_errors.pop(0) if self.send_text_errors else None
            if error == "timeout":
                raise CLIExecutionError("interactive_terminal", 124, "Herdr command timed out")
            if error == "fail":
                raise self._fail("send-text rejected")
            self.sends.append(self.clock())
            return ""
        if command == ["pane", "send-keys"]:
            error = self.send_keys_errors.pop(0) if self.send_keys_errors else None
            if error == "fail":
                raise self._fail("send-keys rejected")
            if self.on_enter is not None:
                self.on_enter()
            return ""
        return super()._dispatch(arguments)


class Clock:
    """Fake ``time`` module: ``sleep`` advances both clocks and runs the scenario tick."""

    def __init__(self) -> None:
        self.now = 0.0
        self.on_tick: Callable[[float], None] | None = None

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.on_tick is not None:
            self.on_tick(self.now)


class Scenario:
    def __init__(self, root: Path, herdr: StallHerdr, clock: Clock) -> None:
        self.attempt = root / "attempt-001"
        self.attempt.mkdir()
        self.log = self.attempt / "terminal.log"
        self.verdict = self.attempt / "verdict.yaml"
        self.herdr = herdr
        self.clock = clock
        self.recorder_state: str | None = "recording"
        self.screen = _WORK_OUTPUT + _REAL_TAIL
        herdr.on_run = self._on_run
        herdr.clock = clock.monotonic

    def _on_run(self, pane_id: str) -> None:
        self.log.write_text(self.screen, encoding="utf-8")
        if self.recorder_state is not None:
            state_path(self.log).write_text(self.recorder_state + "\n", encoding="ascii")

    def append(self, text: str) -> None:
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(text)

    def publish_verdict(self) -> None:
        self.verdict.write_text("status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8")

    def run(self, *, agent: str = "claude", timeout: int = 1200) -> Any:
        prompt = self.attempt / "prompt.txt"
        prompt.write_text("do work", encoding="utf-8")
        return execute_interactive_terminal_herdr(
            step=Step(id="implement", skill="implement", agent=agent),
            prompt_path=prompt,
            verdict_path=self.verdict,
            workdir=self.attempt.parent,
            timeout=timeout,
        )

    def metadata(self) -> dict[str, Any]:
        return dict(json.loads((self.attempt / "pane-metadata.json").read_text(encoding="utf-8")))

    def ledger(self) -> list[dict[str, Any]]:
        path = self.attempt / continue_ledger.CONTINUE_LEDGER_FILENAME
        records: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["records"]
        return records

    def seed(self, records: list[dict[str, Any]]) -> None:
        path = self.attempt / continue_ledger.CONTINUE_LEDGER_FILENAME
        path.write_text(json.dumps({"schema_version": 1, "records": records}), encoding="utf-8")


@pytest.fixture
def scenario(tmp_path: Path) -> Iterator[Scenario]:
    clock = Clock()
    herdr = StallHerdr()
    with (
        patch(f"{_HERDR}._run_herdr", side_effect=herdr),
        patch(f"{_HERDR}._preflight_herdr", return_value=("herdr", _ORIGIN, "herdr 0.9.5")),
        patch(f"{_HERDR}._wait_for_herdr_launcher_start"),
        patch(f"{_HERDR}.time", clock),
    ):
        yield Scenario(tmp_path, herdr, clock)


def _input_calls(herdr: StallHerdr) -> list[list[str]]:
    return [
        call for call in herdr.calls if call[:2] in (["pane", "send-text"], ["pane", "send-keys"])
    ]


@pytest.mark.medium
class TestProviderStallLoop:
    def test_stall_sends_continue_then_enter_once(self, scenario: Scenario) -> None:
        def recover() -> None:
            scenario.append("● resumed work\r\n")
            scenario.clock.on_tick = lambda now: scenario.publish_verdict() if now >= 130 else None

        scenario.herdr.on_enter = recover
        result = scenario.run()
        pane_id = scenario.metadata()["pane_id"]
        assert _input_calls(scenario.herdr) == [
            ["pane", "send-text", pane_id, "continue"],
            ["pane", "send-keys", pane_id, "Enter"],
        ]
        assert result.session_id is not None
        assert [(r["sender"], r["result"]) for r in scenario.ledger()] == [("runner", "sent")]
        assert scenario.metadata()["provider_stall"] == {
            "resends": 1,
            "outcome": "recovered_or_pending",
        }

    def test_gives_up_after_limit_with_transient_error(self, scenario: Scenario) -> None:
        with pytest.raises(CLIExecutionError) as raised:
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == [120.0, 240.0, 360.0]
        assert scenario.clock.now == 480.0  # 期限 3600 秒より前
        assert "try again" in str(raised.value)
        assert raised.value.session_resolution is not None
        metadata = scenario.metadata()
        assert metadata["provider_stall"] == {"resends": 3, "outcome": "gave_up"}
        assert metadata["terminal_diagnostic"]["kind"] == "provider_error"
        assert scenario.herdr.calls_of("close")
        classified = _classify_dispatch(_snapshot(str(raised.value)), "CLIExecutionError")
        assert classified.recoverability_hint == "candidate"

    @pytest.mark.parametrize(
        "setup",
        [
            pytest.param(lambda s: setattr(s.herdr, "agent_status", "blocked"), id="blocked"),
            pytest.param(lambda s: setattr(s.herdr, "agent_status", "working"), id="working"),
            pytest.param(lambda s: setattr(s.herdr, "agent_status", "unknown"), id="unknown"),
            pytest.param(lambda s: setattr(s.herdr, "agent_status", None), id="missing"),
            pytest.param(
                lambda s: setattr(
                    s.clock, "on_tick", lambda now: setattr(s.herdr, "foreign_tokens", True)
                ),
                id="not-owned",
            ),
            pytest.param(lambda s: setattr(s, "recorder_state", "incomplete EIO"), id="incomplete"),
            pytest.param(lambda s: setattr(s, "recorder_state", None), id="state-unknown"),
            pytest.param(lambda s: setattr(s, "screen", _WORK_OUTPUT), id="normal-screen"),
        ],
    )
    def test_not_allowed_state_does_nothing(
        self, scenario: Scenario, setup: Callable[[Scenario], None]
    ) -> None:
        setup(scenario)
        with pytest.raises(StepTimeoutError):
            scenario.run(timeout=600)
        assert _input_calls(scenario.herdr) == []

    def test_pane_get_failure_does_nothing(self, scenario: Scenario) -> None:
        scenario.clock.on_tick = lambda now: setattr(scenario.herdr, "fail_pane_get", True)
        with pytest.raises(StepTimeoutError):
            scenario.run(timeout=600)
        assert _input_calls(scenario.herdr) == []

    def test_codex_agent_does_nothing(self, scenario: Scenario) -> None:
        with pytest.raises(StepTimeoutError):
            scenario.run(agent="codex", timeout=600)
        assert _input_calls(scenario.herdr) == []

    def test_growing_output_does_nothing(self, scenario: Scenario) -> None:
        scenario.clock.on_tick = lambda now: scenario.append(".")
        with pytest.raises(StepTimeoutError):
            scenario.run(timeout=600)
        assert _input_calls(scenario.herdr) == []

    def test_redraw_shorter_than_stall_window_never_checks(self, scenario: Scenario) -> None:
        """時間方向の限界: 120 秒未満の周期の再描画が続くと判定せず、従来どおり期限で終わる。"""

        def redraw(now: float) -> None:
            if now % 100 == 0:
                scenario.append("\rChecking for updates…\r")

        scenario.clock.on_tick = redraw
        with pytest.raises(StepTimeoutError):
            scenario.run(timeout=1200)
        assert _input_calls(scenario.herdr) == []

    def test_send_keys_failure_is_uncertain_and_stops_sends(self, scenario: Scenario) -> None:
        scenario.herdr.send_keys_errors = ["fail"]
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == [120.0]
        assert scenario.ledger()[0]["result"] == "uncertain"
        assert scenario.clock.now >= 120.0 + continue_ledger.RECOVERY_GRACE_SECONDS
        assert scenario.metadata()["provider_stall"]["outcome"] == "gave_up"

    def test_send_text_timeout_is_uncertain(self, scenario: Scenario) -> None:
        scenario.herdr.send_text_errors = ["timeout"]
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert [r["result"] for r in scenario.ledger()] == ["uncertain"]
        assert len(scenario.herdr.calls_of("send-text")) == 1
        assert scenario.herdr.calls_of("send-keys") == []

    def test_send_text_error_is_failed_and_budget_consumed(self, scenario: Scenario) -> None:
        scenario.herdr.send_text_errors = ["fail"]
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert [r["result"] for r in scenario.ledger()] == ["failed", "sent", "sent"]
        assert len(scenario.herdr.calls_of("send-text")) == 3

    def test_recent_watch_send_defers_runner(self, scenario: Scenario) -> None:
        scenario.seed([_rec("watch-triage", 100, "sent", 101)])
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends[0] == 240.0
        assert len(scenario.ledger()) == continue_ledger.CONTINUE_MAX_SENDS

    def test_two_watch_sends_leave_one_for_runner(self, scenario: Scenario) -> None:
        scenario.seed([_rec("watch-triage", 0, "sent", 1), _rec("watch-triage", 2, "sent", 3)])
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == [240.0]
        assert scenario.clock.now == 360.0

    def test_live_watch_send_blocks_send_and_close_then_lease_expiry(
        self, scenario: Scenario
    ) -> None:
        scenario.seed(
            [
                _rec("watch-triage", 0, "sent", 1),
                _rec("watch-triage", 2, "sent", 3),
                _rec("watch-triage", 110, "pending", None),
            ]
        )
        closes_at: list[float] = []
        scenario.clock.on_tick = lambda now: (
            closes_at.append(now) if scenario.herdr.calls_of("close") and not closes_at else None
        )
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == []
        # lease の期限 170 + 猶予 120 以後の最初の判定（t=360）で早期終了する
        assert scenario.clock.now == 360.0

    def test_settled_third_send_waits_grace_before_close(self, scenario: Scenario) -> None:
        scenario.seed([_rec("watch-triage", t, "sent", t + 1) for t in (0, 50, 118)])
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == []
        assert scenario.clock.now == 240.0

    def test_grace_checks_do_not_postpone_give_up(self, scenario: Scenario) -> None:
        """verify-design (a): 送信中・猶予内の判定を挟んでも、猶予後の判定で早期終了する。"""
        scenario.seed(
            [
                _rec("runner", 0, "sent", 1),
                _rec("runner", 2, "sent", 3),
                _rec("watch-triage", 119, "pending", None),
            ]
        )

        def settle_third(now: float) -> None:
            if now == 122.0:
                assert continue_ledger.settle(scenario.attempt, 3, "sent", now=now)

        scenario.clock.on_tick = settle_third
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert scenario.herdr.sends == []
        assert scenario.clock.now == 360.0

    def test_echo_after_settle_still_gives_up(self, scenario: Scenario) -> None:
        """verify-design (c): settle の後に届いた echo で恒久的に妨げられない。"""

        def echo() -> None:
            sent_at = scenario.clock.now

            def tick(now: float) -> None:
                if now == sent_at + 4:
                    # 再送の echo の後、再び同じ provider error の再送待ち画面になる
                    scenario.append("continue\r\n" + _REAL_TAIL)

            scenario.clock.on_tick = tick

        scenario.herdr.on_enter = echo
        with pytest.raises(CLIExecutionError):
            scenario.run(timeout=3600)
        assert len(scenario.herdr.sends) == 3
        assert scenario.clock.now < 3600

    def test_output_growth_after_last_send_completes_with_verdict(self, scenario: Scenario) -> None:
        """verify-design (d): 猶予内に出力が増え続ければ早期終了せず verdict で完了する。"""
        scenario.seed([_rec("runner", -400, "sent", -399), _rec("runner", -200, "sent", -199)])

        def recover() -> None:
            def tick(now: float) -> None:
                scenario.append("● working\r\n")
                if now >= 600:
                    scenario.publish_verdict()

            scenario.clock.on_tick = tick

        scenario.herdr.on_enter = recover
        result = scenario.run(timeout=3600)
        assert result is not None
        assert scenario.herdr.sends == [120.0]
        assert scenario.metadata()["provider_stall"]["resends"] == 1


# ============================================================
# Medium: kaji watch send-continue
# ============================================================


@dataclass
class _WatchHerdr:
    status: str | None = "idle"
    result: str = "sent"
    sent: list[str] = field(default_factory=list)

    def owned_agent_status(self, pane_id: str, origin_pane: str, run_id: str) -> str | None:
        return self.status

    def send_continue(self, pane_id: str) -> str:
        self.sent.append(pane_id)
        return self.result


def _deps(herdr: _WatchHerdr) -> Any:
    return SimpleNamespace(herdr=herdr, store=None)


@pytest.fixture
def watch_attempt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    attempt = tmp_path / "attempt-001"
    attempt.mkdir()
    continue_ledger.register_owner(
        attempt, LedgerOwner(pane_id="w1:p2", origin_pane=_ORIGIN, kaji_run="run-1")
    )
    event = WatchEventFile(
        key="k",
        kind="pane_idle",
        issue=661,
        detected_at="2026-12-13T00:00:00Z",
        artifacts=StepArtifactsModel(attempt_dir=str(attempt)),
    )
    monkeypatch.setattr(service, "_read_event", lambda store, path: event)
    return attempt


@pytest.mark.medium
class TestSendContinueCommand:
    def test_claimed_send_is_recorded(self, watch_attempt: Path) -> None:
        herdr = _WatchHerdr()
        result = service.send_continue(_deps(herdr), Path("event.json"))
        assert result == {"number": 1, "result": "sent", "pane_id": "w1:p2"}
        assert herdr.sent == ["w1:p2"]
        records = json.loads(
            (watch_attempt / continue_ledger.CONTINUE_LEDGER_FILENAME).read_text()
        )["records"]
        assert [(r["sender"], r["result"]) for r in records] == [("watch-triage", "sent")]

    @pytest.mark.parametrize(
        "records",
        [
            pytest.param([_rec("runner", 9e12, "sent", 9e12)], id="runner-cooldown"),
            pytest.param([_rec("runner", t, "sent", t + 1) for t in (0, 1, 2)], id="limit"),
            pytest.param([_rec("runner", 0, "uncertain", 1)], id="uncertain"),
        ],
    )
    def test_refused_claim_does_not_send(
        self, watch_attempt: Path, records: list[dict[str, Any]]
    ) -> None:
        path = watch_attempt / continue_ledger.CONTINUE_LEDGER_FILENAME
        data = json.loads(path.read_text())
        data["records"] = records
        path.write_text(json.dumps(data))
        herdr = _WatchHerdr()
        with pytest.raises(ContinueSendRefused):
            service.send_continue(_deps(herdr), Path("event.json"))
        assert herdr.sent == []

    @pytest.mark.parametrize("status", [None, "blocked", "working", "unknown"])
    def test_unconfirmed_ownership_or_status_settles_failed_without_send(
        self, watch_attempt: Path, status: str | None
    ) -> None:
        herdr = _WatchHerdr(status=status)
        with pytest.raises(WatchPreconditionError):
            service.send_continue(_deps(herdr), Path("event.json"))
        assert herdr.sent == []
        records = json.loads(
            (watch_attempt / continue_ledger.CONTINUE_LEDGER_FILENAME).read_text()
        )["records"]
        assert [r["result"] for r in records] == ["failed"]

    def test_cli_maps_refusal_to_exit_6(
        self, watch_attempt: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from kaji_harness.commands import watch as watch_command

        def refuse(deps: Any, event: Path) -> dict[str, Any]:
            raise ContinueSendRefused(str(watch_attempt))

        context = SimpleNamespace()
        monkeypatch.setattr(watch_command.KajiConfig, "discover", lambda start_dir: object())
        monkeypatch.setattr(watch_command, "check_watch_preconditions", lambda *a, **k: context)
        monkeypatch.setattr(watch_command.service, "default_herdr", lambda ctx: object())
        monkeypatch.setattr(watch_command.service, "make_deps", lambda ctx, herdr: object())
        monkeypatch.setattr(watch_command.service, "send_continue", refuse)
        args = SimpleNamespace(watch_command="send-continue", workdir=".", event="e.json")
        assert watch_command.cmd_watch(args) == 6  # type: ignore[arg-type]


@pytest.mark.small
def test_watch_triage_sends_continue_only_through_the_ledger_command() -> None:
    text = (
        Path(__file__).resolve().parents[1] / ".claude/skills/kaji-watch-triage/SKILL.md"
    ).read_text(encoding="utf-8")
    assert "kaji watch send-continue --event <event-file>" in text
    assert "On exit 6" in text
    assert "herdr pane send-text <pane.pane_id> continue" not in text

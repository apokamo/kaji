"""Large-local E2E: ``kaji watch`` CLI wiring (Issue #543).

実 ``kaji`` CLI を subprocess で起動し、PATH 先頭の fake ``gh`` で外部依存なしに
parser → command → package の配線を通しで検証する。Herdr の外で動かす。
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness import continue_ledger
from kaji_harness.runstate.process import current_process_record
from kaji_harness.watch.models import EventState, PaneIdleState, WatchState
from kaji_harness.watch.store import WatchStore
from tests.fake_herdr_cli import write_executable
from tests.runstate_helpers import start, step_start, write_config, write_run

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_FAKE_GH = r"""
import json, sys
args = sys.argv[1:]
labels = ["state:planned", "state:running", "state:aborted", "state:done", "state:hold",
          "state:needs-maintainer"]
if args[:2] == ["label", "list"]:
    print(json.dumps([{"name": n, "description": "", "color": "ffffff"} for n in labels]))
    sys.exit(0)
if args[:1] == ["api"]:
    query = args[-1]
    issues = []
    if "state%3Arunning" in query:
        issues = [{"number": 101, "title": "t", "body": "", "state": "open",
                   "state_reason": None, "labels": [{"name": "state:running"}]}]
    print(json.dumps([issues]))
    sys.exit(0)
print("unexpected gh call: " + " ".join(args), file=sys.stderr)
sys.exit(1)
"""


@pytest.fixture
def repo(outside_project_tmp_path: Path) -> Path:
    write_config(outside_project_tmp_path)
    bin_dir = outside_project_tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n{_FAKE_GH}", encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return outside_project_tmp_path


def _kaji(repo: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
    env.update(extra)
    env["PATH"] = f"{repo / 'bin'}{os.pathsep}{env['PATH']}"
    root = Path(__file__).resolve().parents[1]
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing}" if existing else str(root)
    return subprocess.run(
        [sys.executable, "-m", "kaji_harness.cli_main", *args, "--workdir", str(repo)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _declare(repo: Path) -> None:
    path = repo / ".kaji" / "config.toml"
    path.write_text(path.read_text(encoding="utf-8") + "\n[watch]\n", encoding="utf-8")


def test_without_watch_exit_2(repo: Path) -> None:
    result = _kaji(repo, "watch", "once", "--dry-run")
    assert result.returncode == 2
    assert "[watch]" in result.stderr


def test_dry_run_and_status_json(repo: Path) -> None:
    _declare(repo)
    once = _kaji(repo, "watch", "once", "--dry-run")
    assert once.returncode == 0, once.stderr
    plan = json.loads(once.stdout)
    assert plan["schema_version"] == 1
    assert plan["herdr"] == "unavailable"
    assert [(i["issue"], i["target_label"]) for i in plan["issues"]] == [(101, "state:planned")]
    status = _kaji(repo, "watch", "status", "--json")
    assert status.returncode == 0, status.stderr
    document = json.loads(status.stdout)
    assert document["schema_version"] == 1
    assert document["issues"][0]["current_label"] == "state:running"
    assert not (repo / ".kaji-artifacts" / "_watch").exists()


def test_once_outside_herdr_exit_2(repo: Path) -> None:
    _declare(repo)
    result = _kaji(repo, "watch", "once")
    assert result.returncode == 2
    assert "Herdr" in result.stderr


def _pane_idle_event(repo: Path) -> Path:
    from kaji_harness.watch.models import WatchEventFile
    from kaji_harness.watch.store import WatchStore

    return WatchStore(repo / ".kaji-artifacts").write_event(
        WatchEventFile(
            key="101:pane_idle:261115000000:implement:1:0",
            kind="pane_idle",
            issue=101,
            detected_at="2026-11-15T03:00:00+00:00",
            run_id="261115000000",
            workflow="dev",
            step="implement",
            attempt=1,
            anchor="none",
        )
    )


def test_auto_recovery_limit_exit_5_and_recoveries(repo: Path) -> None:
    """Issue #545: 上限で exit 5、``recoveries --json`` / ``events --json`` の配線。"""
    _declare(repo)
    event = str(_pane_idle_event(repo))
    codes = []
    stderr = ""
    for _ in range(4):
        result = _kaji(
            repo,
            "watch",
            "record",
            "--event",
            event,
            "--outcome",
            "continue-sent",
            "--reason",
            "Selected model is at capacity",
        )
        codes.append(result.returncode)
        stderr = result.stderr
    assert codes == [0, 0, 0, 5]
    assert len([line for line in stderr.splitlines() if "limit" in line]) == 1
    dialog = _kaji(
        repo,
        "watch",
        "record",
        "--event",
        event,
        "--outcome",
        "dialog-answered",
        "--reason",
        "trust",
        "--path",
        "/etc",
    )
    assert dialog.returncode == 2
    listing = _kaji(repo, "watch", "recoveries", "--json")
    assert listing.returncode == 0, listing.stderr
    document = json.loads(listing.stdout)
    assert document["schema_version"] == 1
    assert [(r["count"], r["limit"]) for r in document["recoveries"]] == [(1, 3), (2, 3), (3, 3)]
    events = _kaji(repo, "watch", "events", "--json")
    assert events.returncode == 0, events.stderr
    assert json.loads(events.stdout)["schema_version"] == 3


def test_events_show_skipped_launch(repo: Path) -> None:
    """Issue #737: 起動を取りやめた event が ``skipped`` と表示される（JSON は schema v3）。"""
    _declare(repo)
    key = "101:aborted:261115000000"
    event = EventState(
        key=key,
        kind="aborted",
        issue=101,
        run_id="261115000000",
        detected_at="2026-11-15T03:00:00+00:00",
        event_file=str(repo / "event.json"),
        launch_status="skipped",
    )
    WatchStore(repo / ".kaji-artifacts").save_state(WatchState(events={key: event}))
    text = _kaji(repo, "watch", "events")
    assert text.returncode == 0, text.stderr
    assert text.stdout.splitlines() == [f"{key}  skipped  {repo / 'event.json'}"]
    listing = _kaji(repo, "watch", "events", "--json")
    assert listing.returncode == 0, listing.stderr
    document = json.loads(listing.stdout)
    assert document["schema_version"] == 3
    assert [(e["key"], e["launch_status"]) for e in document["events"]] == [(key, "skipped")]


def test_retry_outside_herdr_exit_2(repo: Path) -> None:
    _declare(repo)
    result = _kaji(repo, "watch", "retry", "--event", str(_pane_idle_event(repo)), "--reason", "x")
    assert result.returncode == 2
    assert "Herdr" in result.stderr


_RUN_ID = "261223192100"
_RUN_TOKEN = "29b4037f-d5d6-43a7-8ef4-bab17e84b17f"
_FAKE_HERDR = r"""
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["tab", "list"]:
    result = {"type": "tab_list", "tabs": []}
elif args[:2] == ["pane", "list"]:
    result = {"type": "pane_list", "panes": []}
elif args == ["pane", "get", "w1:p2"]:
    result = {"type": "pane_info", "pane": {
        "pane_id": "w1:p2", "workspace_id": "w1", "agent_status": "done",
        "tokens": {"kaji_origin": "w1:p1", "kaji_run": os.environ["FAKE_PANE_RUN"]}}}
else:
    print("unexpected herdr call: " + " ".join(args), file=sys.stderr)
    sys.exit(1)
print(json.dumps({"id": "x", "result": result}))
"""


@pytest.mark.parametrize(("token", "kinds"), [(_RUN_TOKEN, ["pane_idle"]), ("other-run", [])])
def test_running_pane_in_status_and_pane_idle_plan(
    repo: Path, token: str, kinds: list[str]
) -> None:
    """Issue #709: 実行中の run の pane が ``status`` に出て、``pane_idle`` が計画に入る。"""
    _declare(repo)
    write_executable(repo / "bin" / "herdr", _FAKE_HERDR)
    artifacts = repo / ".kaji-artifacts"
    run_dir = write_run(
        artifacts,
        "101",
        _RUN_ID,
        [start(), step_start("question")],
        process=current_process_record("run", run_id=_RUN_ID),
    )
    attempt = run_dir / "steps" / "question" / "attempt-001"
    attempt.mkdir(parents=True)
    continue_ledger.register_owner(
        attempt,
        continue_ledger.LedgerOwner(pane_id="w1:p2", origin_pane="w1:p1", kaji_run=_RUN_TOKEN),
    )
    idle = PaneIdleState(run_id=_RUN_ID, step="question", attempt=1, idle_polls=1)
    WatchStore(artifacts).save_state(WatchState(pane_idle={"101": idle}))

    status = _kaji(repo, "status", "--json", "101")
    assert status.returncode == 0, status.stderr
    document = json.loads(status.stdout)
    assert document["schema_version"] == 1
    latest = document["issues"][0]["latest_run"]
    assert latest["termination"] == "running"
    assert latest["pane"] == {
        "backend": "herdr",
        "pane_id": "w1:p2",
        "origin_pane": "w1:p1",
        "kaji_run": _RUN_TOKEN,
    }

    once = _kaji(
        repo,
        "watch",
        "once",
        "--dry-run",
        HERDR_ENV="1",
        HERDR_PANE_ID="w1:p1",
        HERDR_WORKSPACE_ID="w1",
        FAKE_PANE_RUN=token,
    )
    assert once.returncode == 0, once.stderr
    plan = json.loads(once.stdout)
    assert plan["herdr"] == "available"
    assert [event["kind"] for event in plan["events"]] == kinds

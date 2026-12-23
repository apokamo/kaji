"""Large-local E2E: ``kaji watch`` creates tabs in the right workspace (Issue #627・#705).

実 ``kaji`` CLI を subprocess で起動し、PATH 先頭の fake ``gh`` と fake ``herdr`` で外部依存なしに
``[execution] herdr_workspace``（``retry`` は event の記録）→ ``check_watch_preconditions`` →
``service`` → ``herdr tab create --workspace`` の配線を、プロセス境界を越えて通しで検証する。
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness.watch.models import WatchEventFile
from kaji_harness.watch.store import RECORDS_FILE, WatchStore
from tests.fake_herdr_cli import (
    FAKE_HERDR,
    created_workspaces,
    read_calls,
    set_herdr_workspace,
    write_executable,
)
from tests.runstate_helpers import write_config

pytestmark = [pytest.mark.large, pytest.mark.large_local]

EVENT_KEY = "101:aborted:261115000000"

_FAKE_GH = r"""
import json, sys
args = sys.argv[1:]
labels = ["state:planned", "state:running", "state:aborted", "state:done", "state:hold",
          "state:needs-maintainer"]
if args[:2] == ["label", "list"]:
    print(json.dumps([{"name": n, "description": "", "color": "ffffff"} for n in labels]))
    sys.exit(0)
if args[:1] == ["api"]:
    print(json.dumps([[]]))
    sys.exit(0)
print("unexpected gh call: " + " ".join(args), file=sys.stderr)
sys.exit(1)
"""


@pytest.fixture
def repo(outside_project_tmp_path: Path) -> Path:
    write_config(outside_project_tmp_path)
    config = outside_project_tmp_path / ".kaji" / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + "\n[watch]\n", encoding="utf-8")
    workflow = outside_project_tmp_path / ".kaji" / "wf" / "official" / "dev.yaml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text("name: dev\nsteps: []\n", encoding="utf-8")
    bin_dir = outside_project_tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "gh", _FAKE_GH)
    write_executable(bin_dir / "herdr", FAKE_HERDR)
    return outside_project_tmp_path


def _kaji(
    repo: Path, *args: str, workspace: str | None, **extra: str
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "FAKE_HERDR_"))}
    env.update(extra)
    env["PATH"] = f"{repo / 'bin'}{os.pathsep}{env['PATH']}"
    env["FAKE_HERDR_LOG"] = str(repo / "herdr.jsonl")
    env["HERDR_ENV"] = "1"
    env["HERDR_PANE_ID"] = f"{workspace or 'w0'}:p0"
    if workspace is not None:
        env["HERDR_WORKSPACE_ID"] = workspace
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


def _log(repo: Path) -> Path:
    return repo / "herdr.jsonl"


def _created(repo: Path) -> list[str]:
    return [workspace for _, workspace in created_workspaces(_log(repo))]


def _event(repo: Path, workspace: str | None) -> Path:
    return WatchStore(repo / ".kaji-artifacts").write_event(
        WatchEventFile(
            key=EVENT_KEY,
            kind="aborted",
            issue=101,
            detected_at="2026-11-15T03:00:00+00:00",
            run_id="261115000000",
            workflow="dev",
            step="implement",
            attempt=1,
            failed_step="implement",
            anchor="member:261115000000",
            herdr_workspace_id=workspace,
        )
    )


def _records(repo: Path) -> Path:
    return repo / ".kaji-artifacts" / "_watch" / RECORDS_FILE


@pytest.mark.parametrize("inherited", ["wGV", None])
def test_start_and_once_use_configured_workspace(repo: Path, inherited: str | None) -> None:
    """#705: 継承した ``HERDR_WORKSPACE_ID`` が別の workspace でも、無くても、設定した先を使う。"""
    set_herdr_workspace(repo, '"kaji"')
    result = _kaji(repo, "watch", "start", workspace=inherited)
    assert result.returncode == 0, result.stderr
    assert created_workspaces(_log(repo)) == [("kaji-watch", "w1")]
    runs = [args for args in read_calls(_log(repo)) if args[:2] == ["pane", "run"]]
    assert len(runs) == 1 and runs[0][2] == "w1:p1"
    loop_argv = shlex.split(runs[0][3])
    assert loop_argv[loop_argv.index("--herdr-workspace") + 1] == "w1"
    store = WatchStore(repo / ".kaji-artifacts")
    assert store.load_origin() is None
    once = _kaji(repo, "watch", "once", workspace=inherited)
    assert once.returncode == 0, once.stderr
    origin = store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "w1"


def test_retry_uses_event_workspace_not_caller_workspace(repo: Path) -> None:
    event = _event(repo, "wA")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 0, result.stderr
    assert _created(repo) == ["wA"]


def test_retry_of_legacy_event_without_record_exits_2_before_quota(repo: Path) -> None:
    event = _event(repo, None)
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 2
    assert "no recorded workspace" in result.stderr
    assert not _records(repo).exists()
    assert _created(repo) == []


def test_retry_of_legacy_event_uses_claimed_origin(repo: Path) -> None:
    event = _event(repo, None)
    store = WatchStore(repo / ".kaji-artifacts")
    store.claim_event_origin(EVENT_KEY, lambda: ("wA", "loop_origin"))
    store.save_origin("wB", "wB:p1")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 0, result.stderr
    assert _created(repo) == ["wA"]


def test_start_without_setting_exits_2(repo: Path) -> None:
    """#705: 環境変数があっても、設定が無ければ起動しない。"""
    result = _kaji(repo, "watch", "start", workspace="wGV")
    assert result.returncode == 2
    assert "[execution] herdr_workspace is not set" in result.stderr
    assert "herdr workspace list" in result.stderr
    assert WatchStore(repo / ".kaji-artifacts").load_origin() is None
    assert _created(repo) == []


def test_start_when_workspace_list_fails_exits_2(repo: Path) -> None:
    set_herdr_workspace(repo, '"kaji"')
    result = _kaji(repo, "watch", "start", workspace="wGV", FAKE_HERDR_WORKSPACES_RC="1")
    assert result.returncode == 2
    assert "herdr server is not running" in result.stderr
    assert _created(repo) == []


def test_retry_to_closed_workspace_exits_3_without_fallback(repo: Path) -> None:
    event = _event(repo, "wGONE")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 3
    assert "workspace_not_found" in result.stderr or "wGONE" in result.stderr
    assert _created(repo) == ["wGONE"]

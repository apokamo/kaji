"""Large-local E2E: ``kaji watch`` creates tabs in the recorded workspace (Issue #627).

実 ``kaji`` CLI を subprocess で起動し、PATH 先頭の fake ``gh`` と fake ``herdr`` で外部依存なしに
``HERDR_WORKSPACE_ID`` → ``check_watch_preconditions`` → ``service`` → ``herdr tab create --workspace``
の配線を、プロセス境界を越えて通しで検証する。fake ``herdr`` は受け取った argv を JSON Lines に記録する。
"""

from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness.watch.models import WatchEventFile
from kaji_harness.watch.store import RECORDS_FILE, WatchStore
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

_FAKE_HERDR = r"""
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_HERDR_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["tab", "list"]:
    print(json.dumps({"id": "cli:tab:list", "result": {"type": "tab_list", "tabs": []}}))
elif args[:2] == ["pane", "list"]:
    print(json.dumps({"id": "cli:pane:list", "result": {"type": "pane_list", "panes": []}}))
elif args[:2] == ["tab", "create"]:
    ws = args[args.index("--workspace") + 1] if "--workspace" in args else "wFOCUSED"
    if ws == "wGONE":
        print(json.dumps({"error": {"code": "workspace_not_found",
                                    "message": "workspace wGONE not found"},
                          "id": "cli:tab:create"}))
        sys.exit(1)
    print(json.dumps({"id": "cli:tab:create", "result": {
        "type": "tab_created",
        "tab": {"tab_id": ws + ":t1", "workspace_id": ws},
        "root_pane": {"pane_id": ws + ":p1", "workspace_id": ws}}}))
elif args[:2] == ["pane", "run"]:
    print(json.dumps({"id": "cli:pane:run", "result": {"type": "ok"}}))
else:
    print("unexpected herdr call: " + " ".join(args), file=sys.stderr)
    sys.exit(1)
"""


def _executable(path: Path, body: str) -> None:
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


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
    _executable(bin_dir / "gh", _FAKE_GH)
    _executable(bin_dir / "herdr", _FAKE_HERDR)
    return outside_project_tmp_path


def _kaji(repo: Path, *args: str, workspace: str | None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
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


def _herdr_calls(repo: Path) -> list[list[str]]:
    path = repo / "herdr.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _tab_creates(repo: Path) -> list[list[str]]:
    return [args for args in _herdr_calls(repo) if args[:2] == ["tab", "create"]]


def _workspace_of(args: list[str]) -> str | None:
    return args[args.index("--workspace") + 1] if "--workspace" in args else None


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


def test_start_creates_watch_tab_in_caller_workspace_and_once_records_origin(repo: Path) -> None:
    result = _kaji(repo, "watch", "start", workspace="wA")
    assert result.returncode == 0, result.stderr
    creates = _tab_creates(repo)
    assert [_workspace_of(args) for args in creates] == ["wA"]
    runs = [args for args in _herdr_calls(repo) if args[:2] == ["pane", "run"]]
    assert len(runs) == 1 and runs[0][2] == "wA:p1"
    loop_argv = shlex.split(runs[0][3])
    assert loop_argv[loop_argv.index("--herdr-workspace") + 1] == "wA"
    store = WatchStore(repo / ".kaji-artifacts")
    assert store.load_origin() is None
    once = _kaji(repo, "watch", "once", workspace="wA")
    assert once.returncode == 0, once.stderr
    origin = store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"


def test_retry_uses_event_workspace_not_caller_workspace(repo: Path) -> None:
    event = _event(repo, "wA")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 0, result.stderr
    assert [_workspace_of(args) for args in _tab_creates(repo)] == ["wA"]


def test_retry_of_legacy_event_without_record_exits_2_before_quota(repo: Path) -> None:
    event = _event(repo, None)
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 2
    assert "no recorded workspace" in result.stderr
    assert not _records(repo).exists()
    assert _tab_creates(repo) == []


def test_retry_of_legacy_event_uses_claimed_origin(repo: Path) -> None:
    event = _event(repo, None)
    store = WatchStore(repo / ".kaji-artifacts")
    store.claim_event_origin(EVENT_KEY, lambda: ("wA", "loop_origin"))
    store.save_origin("wB", "wB:p1")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 0, result.stderr
    assert [_workspace_of(args) for args in _tab_creates(repo)] == ["wA"]


def test_start_without_workspace_exits_2(repo: Path) -> None:
    result = _kaji(repo, "watch", "start", workspace=None)
    assert result.returncode == 2
    assert "HERDR_WORKSPACE_ID" in result.stderr
    assert WatchStore(repo / ".kaji-artifacts").load_origin() is None
    assert _tab_creates(repo) == []


def test_retry_to_closed_workspace_exits_3_without_fallback(repo: Path) -> None:
    event = _event(repo, "wGONE")
    result = _kaji(repo, "watch", "retry", "--event", str(event), "--reason", "x", workspace="wC")
    assert result.returncode == 3
    assert "workspace_not_found" in result.stderr or "wGONE" in result.stderr
    creates = _tab_creates(repo)
    assert [_workspace_of(args) for args in creates] == ["wGONE"]

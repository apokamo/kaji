"""Large-local: the maintainer sweep through real processes and a stub ``gh`` (Issue #546).

A stateful stub ``gh`` on ``PATH`` serves the GETs (``gh api``) and the writes
(``gh issue comment|edit|close|view``) from a JSON state file. The test runs
``python -m kaji_harness.scripts.maintainer_sweep collect → table → table --ops-output →
apply`` as processes and checks the ``gh`` argv order and that a resume from
``applied.jsonl`` does not write twice. No network access.

large_forge for ``apply`` is not added: it closes and comments on real Issues and there is no
isolated repo (same decision as ``test_recovery_incident_large_local.py``). The GET-only
``collect`` is covered by ``test_maintainer_sweep_large_forge.py``.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.maintainer_sweep_helpers import K, followup_body
from tests.maintainer_sweep_world import write_config

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_REPO_ROOT = Path(__file__).resolve().parent.parent

_STUB_GH = r"""#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
state_path = os.environ["STUB_GH_STATE"]
with open(os.environ["STUB_GH_ARGV_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
with open(state_path, encoding="utf-8") as f:
    state = json.load(f)

def save():
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f)

def tick(seconds=10):
    state["clock"] += seconds
    return "2026-12-13T00:%02d:%02dZ" % (state["clock"] // 60, state["clock"] % 60)

def payload(issue):
    out = {k: v for k, v in issue.items() if k not in ("labels", "comments")}
    out["labels"] = [{"name": n} for n in issue["labels"]]
    return out

def opt(name):
    return [args[i + 1] for i, a in enumerate(args) if a == name]

if args[:1] == ["--version"]:
    print("gh version 2.80.0 (2025-09-01)")
    sys.exit(0)
if args[:2] == ["label", "list"]:
    print(json.dumps([{"name": n, "description": "", "color": ""} for n in state["labels"]]))
    sys.exit(0)
if args[:1] == ["api"]:
    path = args[-1].split("?")[0].split("/", 3)[3]
    parts = path.split("/")
    if parts == ["issues"]:
        items = [payload(i) for i in state["issues"].values() if i["state"] == "open"]
        items.append({"number": 99, "pull_request": {}, "labels": []})
        print(json.dumps([items[:2], items[2:]]))
    elif parts == ["labels"]:
        print(json.dumps([[{"name": n} for n in state["labels"]]]))
    elif parts[0] == "releases":
        sys.stderr.write("gh: Not Found (HTTP 404)\n")
        sys.exit(1)
    elif parts[2:] == ["timeline"]:
        comments = state["issues"][parts[1]]["comments"]
        print(json.dumps([[{"event": "commented", **c} for c in comments]]))
    elif len(parts) == 3:
        print(json.dumps([state["issues"][parts[1]]["comments"]]))
    else:
        issue = state["issues"].get(parts[1])
        if issue is None:
            sys.stderr.write("gh: Not Found (HTTP 404)\n")
            sys.exit(1)
        print(json.dumps(payload(issue)))
    sys.exit(0)
if args[:1] == ["issue"]:
    issue = state["issues"][args[2]]
    if args[1] == "view":
        out = payload(issue)
        out["state"] = issue["state"].upper()
        out["comments"] = []
        print(json.dumps(out))
        sys.exit(0)
    if args[1] in state.get("fail_once", []):
        state["fail_once"].remove(args[1])
        save()
        sys.stderr.write("HTTP 502\n")
        sys.exit(1)
    now = tick()
    if args[1] == "comment":
        url = "https://github.com/owner/name/issues/%s#c%d" % (args[2], len(issue["comments"]))
        issue["comments"].append({"body": opt("--body")[0], "created_at": now, "html_url": url})
        print(url)
        now = tick(1)  # GitHub can bump updated_at a second after the comment (#708)
    elif args[1] == "edit":
        if opt("--body-file") == ["-"]:
            issue["body"] = sys.stdin.read()
        issue["labels"] = [n for n in issue["labels"] if n not in opt("--remove-label")]
        issue["labels"] += [n for n in opt("--add-label") if n not in issue["labels"]]
    elif args[1] == "close":
        issue["state"] = "closed"
    issue["updated_at"] = now
    save()
    sys.exit(0)
sys.stderr.write("unexpected gh call: %r\n" % (args,))
sys.exit(2)
"""


def _issue(number: int, body: str, labels: list[str]) -> dict[str, object]:
    return {
        "number": number,
        "title": f"issue {number}",
        "state": "open",
        "created_at": "2026-11-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
        "body": body,
        "labels": labels,
        "comments": [],
    }


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "gh"
    stub.write_text(_STUB_GH, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    state = {
        "clock": 0,
        "labels": [
            K,
            f"{K}:mitigated",
            f"{K}:resolved",
            f"{K}:cause:upstream",
            "state:planned",
            "state:running",
            "state:aborted",
            "state:done",
            "state:needs-maintainer",
            "state:hold",
        ],
        "issues": {
            "10": _issue(10, followup_body(["- 即時"]), ["state:needs-maintainer"]),
            "20": _issue(20, "incident", [K, f"{K}:mitigated", f"{K}:cause:upstream"]),
        },
    }
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    write_config(tmp_path / "repo")
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_GH_STATE": str(tmp_path / "state.json"),
        "STUB_GH_ARGV_LOG": str(tmp_path / "argv.log"),
        "ROOT": str(tmp_path),
    }


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    workdir = str(Path(env["ROOT"]) / "repo")
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "kaji_harness.scripts.maintainer_sweep",
            *args,
            "--workdir",
            workdir,
        ],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _writes(env: dict[str, str]) -> list[list[str]]:
    log = Path(env["STUB_GH_ARGV_LOG"])
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    return [c for c in calls if c[:1] == ["issue"] and c[1] in ("comment", "edit", "close")]


def _prepare(env: dict[str, str]) -> tuple[str, str]:
    collected = _run(env, "collect", "--today", "2026-12-13")
    assert collected.returncode == 0, collected.stderr
    sweep_dir = Path(re.search(r"^dir: (.+)$", collected.stdout, re.M).group(1))  # type: ignore[union-attr]
    judgements = {
        "10": {"check": "読んで確かめた", "action": "close", "items": [1, 2]},
        "20": {
            "check": "再発なし",
            "proposal": "close-with-basis",
            "action": "close",
            "labels": {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]},
        },
    }
    (sweep_dir / "judgements.json").write_text(json.dumps(judgements), "utf-8")
    (sweep_dir / "comments" / "10.md").write_text("証跡", "utf-8")
    (sweep_dir / "comments" / "20.md").write_text("根拠", "utf-8")
    shown = _run(env, "table", "--sweep", sweep_dir.name)
    assert shown.returncode == 0, shown.stderr
    sha = re.search(r"^plan-sha256: ([0-9a-f]{64})$", shown.stdout, re.M).group(1)  # type: ignore[union-attr]
    assert "| Kind | Issue / title |" in shown.stdout
    assert _writes(env) == []
    ops = _run(env, "table", "--sweep", sweep_dir.name, "--ops-output")
    assert ops.returncode == 0, ops.stderr
    assert f"plan-sha256: {sha}" in ops.stdout
    return sweep_dir.name, sha


def test_end_to_end_order_and_no_double_write(env: dict[str, str]) -> None:
    sweep, sha = _prepare(env)
    assert _writes(env) == []
    applied = _run(env, "apply", "--sweep", sweep, "--approved-plan-sha", sha)
    assert applied.returncode == 0, applied.stderr
    order = [
        (c[1], c[2], "--body" in c or "--body-file" in c, "--add-label" in c) for c in _writes(env)
    ]
    assert order == [
        ("comment", "10", True, False),
        ("edit", "10", True, False),
        ("close", "10", False, False),
        ("edit", "10", False, True),
        ("comment", "20", True, False),
        ("edit", "20", False, True),
        ("close", "20", False, False),
    ]
    before = len(_writes(env))
    again = _run(env, "apply", "--sweep", sweep, "--approved-plan-sha", sha)
    assert again.returncode == 0, again.stderr
    assert len(_writes(env)) == before


def test_resume_after_write_failure(env: dict[str, str]) -> None:
    sweep, sha = _prepare(env)
    state_path = Path(env["STUB_GH_STATE"])
    state = json.loads(state_path.read_text("utf-8"))
    state["fail_once"] = ["close"]
    state_path.write_text(json.dumps(state), "utf-8")
    failed = _run(env, "apply", "--sweep", sweep, "--approved-plan-sha", sha)
    assert failed.returncode == 3
    assert "remaining seqs: [3, 4, 5, 6, 7]" in failed.stderr
    resumed = _run(env, "apply", "--sweep", sweep, "--approved-plan-sha", sha)
    assert resumed.returncode == 0, resumed.stderr
    comments = [c for c in _writes(env) if c[1] == "comment"]
    assert [c[2] for c in comments] == ["10", "20"]
    final = json.loads(state_path.read_text("utf-8"))
    assert final["issues"]["10"]["state"] == "closed"
    assert final["issues"]["10"]["labels"] == ["state:done"]

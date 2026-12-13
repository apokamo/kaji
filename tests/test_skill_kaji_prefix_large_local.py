"""Large-local E2E: a fresh checkout starts and ends workflows with the ``kaji-`` names (#669).

The checkout is built from the working tree (tracked files plus uncommitted and new files),
so the renamed state is verified even before it is committed. No network, GitHub, real agent
or billing: ``claude`` and ``gh`` are fakes on ``PATH`` (same approach as
``tests/test_verdict_artifact_e2e_large_local.py``).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness.skill import load_skill_metadata

pytestmark = [pytest.mark.large, pytest.mark.large_local]

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_FAKE_CLAUDE = '''#!/usr/bin/env python3
"""Fake claude: record the first prompt line, write a PASS verdict artifact."""
import json
import os
import re
import sys

prompt = sys.argv[-1]
with open(os.environ["FAKE_AGENT_LOG"], "a", encoding="utf-8") as log:
    log.write(prompt.splitlines()[0] + "\\n")
m = re.search(r"^- verdict_path: (.+)$", prompt, re.M)
if m:
    with open(m.group(1).strip(), "w", encoding="utf-8") as f:
        f.write("status: PASS\\nreason: fake\\nevidence: fake agent\\nsuggestion: ''\\n")
print(json.dumps({"type": "system", "subtype": "init", "session_id": "fake-sess"}))
print(json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.0}))
'''

_FAKE_GH = '''#!/usr/bin/env python3
"""Fake gh: deterministic Issue / PR answers."""
import json
import sys

args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("gh version 2.83.0 (2025-01-01)")
    sys.exit(0)
if args[:2] == ["issue", "view"]:
    print(json.dumps({
        "number": int(args[2]), "title": "e2e", "body": "body", "state": "OPEN",
        "stateReason": None, "labels": [{"name": "type:feature"}], "comments": [],
    }))
    sys.exit(0)
if args[:2] == ["pr", "list"]:
    print("[]")
    sys.exit(0)
sys.stderr.write(f"fake gh: unsupported args {args}\\n")
sys.exit(1)
'''


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "user.email=e2e@example.invalid", "-c", "user.name=e2e", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """Copy the working tree (tracked, modified and new files) into a fresh repository."""
    listed = _git(PROJECT_ROOT, "ls-files", "--cached", "--others", "--exclude-standard")
    target = tmp_path / "checkout"
    for rel in sorted(set(listed.splitlines())):
        source = PROJECT_ROOT / rel
        dest = target / rel
        if not source.exists() and not source.is_symlink():
            continue  # deleted in the working tree
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            os.symlink(os.readlink(source), dest)
        else:
            shutil.copy2(source, dest)
    _git(target, "init", "-q", "--initial-branch=main")
    _git(target, "add", "-A")
    _git(target, "commit", "-q", "-m", "chore: fresh checkout")
    return target


def _env(tmp_path: Path, checkout: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("claude", _FAKE_CLAUDE), ("gh", _FAKE_GH)):
        fake = bin_dir / name
        fake.write_text(body, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # Import the checkout's kaji_harness, not an editable install of another worktree.
    env["PYTHONPATH"] = str(checkout)
    env["FAKE_AGENT_LOG"] = str(tmp_path / "agent.log")
    return env


def _kaji(checkout: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "kaji_harness.cli_main", *args],
        cwd=checkout,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _workflows(checkout: Path) -> list[str]:
    return sorted(str(p.relative_to(checkout)) for p in (checkout / ".kaji" / "wf").rglob("*.yaml"))


def test_fresh_checkout_validates_every_workflow_and_profile(
    tmp_path: Path, checkout: Path
) -> None:
    result = _kaji(checkout, _env(tmp_path, checkout), "validate", *_workflows(checkout))
    assert result.returncode == 0, result.stdout + result.stderr


def test_fresh_checkout_starts_and_ends_with_new_names(tmp_path: Path, checkout: Path) -> None:
    env = _env(tmp_path, checkout)
    workflow = ".kaji/wf/official/dev.yaml"

    started = _kaji(
        checkout,
        env,
        "run",
        workflow,
        "99",
        "--from",
        "review-ready",
        "--before",
        "start",
        "--profile",
        "claude-only",
        "--workdir",
        str(checkout),
    )
    assert started.returncode == 0, started.stdout + started.stderr

    closed = _kaji(
        checkout,
        env,
        "run",
        workflow,
        "99",
        "--from",
        "close",
        "--profile",
        "claude-only",
        "--workdir",
        str(checkout),
    )
    assert closed.returncode == 0, closed.stdout + closed.stderr

    prompts = (tmp_path / "agent.log").read_text(encoding="utf-8").splitlines()
    assert prompts == [
        "Run the skill `kaji-issue-review-ready`.",
        "Run the skill `kaji-issue-close`.",
    ]
    # The start step is an exec_script skill: it resolves under the new name only.
    metadata = load_skill_metadata("kaji-issue-start", checkout, ".claude/skills")
    assert metadata.exec_script == "kaji_harness.scripts.issue_start"
    assert not (checkout / ".claude" / "skills" / "issue-start").exists()


def test_old_skill_name_has_no_alias(tmp_path: Path, checkout: Path) -> None:
    workflow = checkout / ".kaji" / "wf" / "official" / "dev.yaml"
    text = workflow.read_text(encoding="utf-8")
    assert "    skill: kaji-issue-close\n" in text
    workflow.write_text(
        text.replace("    skill: kaji-issue-close\n", "    skill: issue-close\n"), encoding="utf-8"
    )
    env = _env(tmp_path, checkout)

    validated = _kaji(checkout, env, "validate", ".kaji/wf/official/dev.yaml")
    assert validated.returncode != 0
    assert "issue-close" in validated.stdout + validated.stderr

    run = _kaji(
        checkout,
        env,
        "run",
        ".kaji/wf/official/dev.yaml",
        "99",
        "--from",
        "close",
        "--profile",
        "claude-only",
        "--workdir",
        str(checkout),
    )
    assert run.returncode != 0
    assert not (tmp_path / "agent.log").exists()

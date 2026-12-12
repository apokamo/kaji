"""Large-forge: ``collect`` against the real repo is GET-only and complete (Issue #546).

Runs ``python -m kaji_harness.scripts.maintainer_sweep collect`` against the repo of this
checkout's ``.kaji/config.toml`` through a logging ``gh`` shim (it forwards to the real
``gh``). Checks that the collected follow-up / incident Issue numbers match an independent
count made with ``gh api`` and that every ``gh`` call was a GET. Requires an authenticated
``gh`` (``docs/reference/testing-size-guide.md`` § Large subdivision markers).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness.config import KajiConfig

pytestmark = [pytest.mark.large, pytest.mark.large_forge]

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MARKER_RE = re.compile(r"<!-- kaji-follow-up-parent: #\d+ -->")
_WRITE_FLAGS = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"}


def _independent_numbers(gh: str, repo: str, kind_label: str) -> tuple[set[int], set[int]]:
    proc = subprocess.run(
        [gh, "api", "--paginate", "--slurp", f"repos/{repo}/issues?state=open&per_page=100"],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    followups: set[int] = set()
    incidents: set[int] = set()
    for page in json.loads(proc.stdout):
        for item in page:
            if "pull_request" in item:
                continue
            lines = [line.removesuffix("\r") for line in (item.get("body") or "").split("\n")]
            if any("\r" not in line and _MARKER_RE.fullmatch(line) for line in lines):
                followups.add(item["number"])
            elif kind_label in {label["name"] for label in item["labels"]}:
                incidents.add(item["number"])
    return followups, incidents


def test_collect_is_get_only_and_complete(tmp_path: Path) -> None:
    real_gh = shutil.which("gh")
    assert real_gh is not None, "gh CLI is required for large_forge"
    config = KajiConfig.discover(_REPO_ROOT)
    assert config.provider is not None
    repo = config.provider.github.repo
    root = tmp_path / "repo"
    (root / ".kaji").mkdir(parents=True)
    (root / ".kaji" / "config.toml").write_text(
        f'[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = "{tmp_path / "artifacts"}"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        f'[provider]\ntype = "github"\n\n[provider.github]\nrepo = "{repo}"\n\n'
        f'[incident]\nkind_label = "{config.incident.kind_label}"\n',
        encoding="utf-8",
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "gh"
    log = tmp_path / "argv.log"
    shim.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        f"with open({str(log)!r}, 'a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        f"os.execv({real_gh!r}, [{real_gh!r}, *sys.argv[1:]])\n",
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kaji_harness.scripts.maintainer_sweep",
            "collect",
            "--workdir",
            str(root),
        ],
        cwd=_REPO_ROOT,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    sweep_dir = Path(re.search(r"^dir: (.+)$", proc.stdout, re.M).group(1))  # type: ignore[union-attr]
    collected = json.loads((sweep_dir / "collected.json").read_text("utf-8"))
    got_followups = {i["number"] for i in collected["issues"] if i["kind"] == "followup"}
    got_incidents = {i["number"] for i in collected["issues"] if i["kind"] == "incident"}
    followups, incidents = _independent_numbers(real_gh, repo, config.incident.kind_label)
    assert got_followups == followups
    assert got_incidents == incidents
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    assert calls, "collect made no gh call"
    for call in calls:
        assert call[:1] == ["api"], call
        assert not _WRITE_FLAGS & set(call), call

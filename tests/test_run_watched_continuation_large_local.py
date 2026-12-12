"""Large-local E2E: ``run_watched plan`` continues a stopped series (Issue #639).

実際に ``python -m kaji_harness.scripts.run_watched plan`` を subprocess で起動し、PATH 先頭の
fake ``gh`` と、止まった series の ``state.json`` と YAML を置いた tmp の repo で、
parser → ``KajiConfig`` → provider → ``run_plan`` → JSON 出力の配線を通しで確かめる。
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from kaji_harness.series.models import SeriesConfig, SeriesMember
from kaji_harness.series.state import SeriesState
from tests.runstate_helpers import write_config

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_FAKE_GH = r"""
import json, sys
args = sys.argv[1:]
labels = {"638": ["state:aborted"], "639": ["state:planned"]}
if args[:1] == ["--version"]:
    print("gh version 2.80.0 (2026-01-01)")
    sys.exit(0)
if args[:2] == ["issue", "view"] and args[2] in labels:
    print(json.dumps({"number": int(args[2]), "title": "t", "body": "", "state": "OPEN",
                      "stateReason": None, "comments": [],
                      "labels": [{"name": n} for n in labels[args[2]]]}))
    sys.exit(0)
if args[:2] == ["pr", "list"]:
    print("[]")
    sys.exit(0)
print("unexpected gh call: " + " ".join(args), file=sys.stderr)
sys.exit(1)
"""

_PROFILES = """
[profiles.default.tiers]
create-strong = { agent = "claude", model = "opus", effort = "high" }
[profiles.thorough.tiers]
create-strong = { agent = "claude", model = "opus", effort = "max" }
"""

_DEV = ".kaji/wf/official/dev.yaml"


@pytest.fixture
def repo(outside_project_tmp_path: Path) -> Path:
    root = outside_project_tmp_path
    config = write_config(root)
    config.write_text(config.read_text(encoding="utf-8") + _PROFILES, encoding="utf-8")
    (root / ".kaji" / "wf" / "official").mkdir(parents=True)
    (root / _DEV).write_text("name: dev\n", encoding="utf-8")
    bin_dir = root / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n{_FAKE_GH}", encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    series = SeriesConfig(
        id="s638-639",
        strategy="sequential",
        members=[
            SeriesMember(issue=638, workflow=_DEV),
            SeriesMember(issue=639, workflow=_DEV, profile="thorough"),
        ],
        on_failure="stop",
    )
    yaml_path = root / ".kaji" / "series" / "s638-639.yaml"
    yaml_path.parent.mkdir(parents=True)
    yaml_path.write_text(
        yaml.safe_dump(series.model_dump(mode="json", exclude_none=True), sort_keys=False),
        encoding="utf-8",
    )
    state = SeriesState.create(series)
    state.status = "stopped"
    state.members[0].status = "failed"
    state_path = root / ".kaji-artifacts" / "_series" / "s638-639" / "state.json"
    state_path.parent.mkdir(parents=True)
    state.save(state_path)
    return root


def _plan(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
    env["PATH"] = f"{repo / 'bin'}{os.pathsep}{env['PATH']}"
    root = Path(__file__).resolve().parents[1]
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing}" if existing else str(root)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "kaji_harness.scripts.run_watched",
            "--workdir",
            str(repo),
            "plan",
            *args,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_cli_plan_continues_the_stopped_series(repo: Path) -> None:
    yaml_path = repo / ".kaji" / "series" / "s638-639.yaml"
    state_path = repo / ".kaji-artifacts" / "_series" / "s638-639" / "state.json"
    before = (yaml_path.read_bytes(), state_path.read_bytes())
    result = _plan(repo, "--issues", "638,639", "--workflow", "dev")
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["members"] == [
        {
            "issue": 639,
            "workflow": _DEV,
            "profile": "thorough",
            "continues": "s638-639",
            "effective_profile": "thorough",
            "profile_origin": "previous_series",
        }
    ]
    assert document["excluded"] == [{"issue": 638, "reason": "state_label"}]
    assert document["continuations"] == {"639": "s638-639"}
    assert document["continuation_error"] is None
    assert document["approval_required"] is True
    assert document["draft_id"]
    assert (yaml_path.read_bytes(), state_path.read_bytes()) == before


def test_cli_member_option_overrides_the_inherited_profile(repo: Path) -> None:
    result = _plan(repo, "--issues", "639", "--member", "639=dev:default")
    assert result.returncode == 0, result.stderr
    member = json.loads(result.stdout)["members"][0]
    assert (member["profile"], member["profile_origin"], member["continues"]) == (
        "default",
        "specified",
        "s638-639",
    )

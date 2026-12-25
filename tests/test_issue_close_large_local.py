"""Large-local: ``kaji close`` を別 process で、``merge`` から完了コメントまで通す（Issue #721）。

remote はローカルの bare repository、``gh`` は代役を使う。main の更新で ``kaji`` が壊れる場合も、
``cleanup`` が作った起動スクリプトだけで最後まで進むことを確かめる。
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness.self_command import KAJI_CLI_BOOTSTRAP
from kaji_harness.verdict import load_verdict_yaml
from tests.issue_close_helpers import (
    BRANCH,
    ISSUE,
    PR,
    Result,
    World,
    make_breaking_world,
    make_world,
    note,
)

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_UNCHECKED = "\n## 完了条件\n\n### ワークフロー完了後の確認項目\n\n- [ ] 後で確認する\n"
_MARKER = "\n<!-- kaji-follow-up-issue: 731 -->\n"
_VERDICT = "---VERDICT---\nstatus: PASS\nreason: r\nevidence: e\nsuggestion:\n---END_VERDICT---\n"


def _write_contract(world: World) -> dict[str, str]:
    """runner が agent の step に渡す環境変数を作る。"""
    path = world.verdict_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    contract = path.parent / "verdict-contract.json"
    payload = {
        "schema_version": 1,
        "issue_id": ISSUE,
        "run_id": path.parents[3].name,
        "step_id": "close",
        "attempt": 1,
        "verdict_path": str(path),
        "valid_statuses": ["PASS", "ABORT"],
    }
    contract.write_text(json.dumps(payload), encoding="utf-8")
    attempt_tmp = world.tmp / "0002"
    attempt_tmp.mkdir(parents=True)
    return {"KAJI_VERDICT_CONTRACT": str(contract), "KAJI_TMP_DIR": str(attempt_tmp)}


def _ok(result: Result) -> Result:
    assert result.code == 0, result
    return result


def _merge_and_cleanup(world: World, env: dict[str, str]) -> Path:
    how = ["--current-verdict-path", str(world.verdict_path())] if env else ["--manual"]
    _ok(world.kaji("close", "merge", ISSUE, *how, env=env))
    done = _ok(world.kaji("close", "cleanup", ISSUE, "--pr", str(PR), env=env))
    return Path(done.report["next_kaji"])


def _transfer(world: World, launcher: Path, env: dict[str, str]) -> None:
    """skill の引き継ぎと同じ順に、起動スクリプトだけで follow-up を作る。"""
    found = _ok(world.kaji("issue", "tmp-dir", ISSUE, launcher=launcher, env=env))
    tmp = Path(found.stdout.strip())
    assert tmp.is_relative_to(world.tmp)
    body = tmp / "follow-up.md"
    body.write_text(f"<!-- kaji-follow-up-parent: #{ISSUE} -->\n", encoding="utf-8")
    args = ("--title", "[follow-up]", "--body-file", str(body))
    created = _ok(world.kaji("issue", "create", *args, launcher=launcher, env=env))
    assert created.stdout.strip().endswith("/731")
    _ok(world.kaji("close", "mark-follow-up", "731", launcher=launcher, env=env))
    view = ("issue", "view", ISSUE, "--json", "body", "-q", ".body")
    current = _ok(world.kaji(*view, launcher=launcher, env=env)).stdout
    parent = tmp / "parent.md"
    parent.write_text(current + _MARKER, encoding="utf-8")
    edit = ("issue", "edit", ISSUE, "--commit", "--body-file", str(parent))
    _ok(world.kaji(*edit, launcher=launcher, env=env))


def _finish(world: World, launcher: Path, env: dict[str, str], follow_up: str = "731") -> Result:
    how = ["--current-verdict-path", str(world.verdict_path())] if env else ["--manual"]
    args = ("close", "finish", ISSUE, "--pr", str(PR), *how, "--follow-up", follow_up)
    return world.kaji(*args, launcher=launcher, env=env)


def _comment(world: World, launcher: Path, env: dict[str, str]) -> None:
    marks = ("--verdict-step", "close", "--verdict-status", "PASS")
    args = ("issue", "comment", ISSUE, "--commit", *marks, "--body-file", "-")
    _ok(world.kaji(*args, launcher=launcher, env=env, stdin=f"## Issue close 完了\n\n{_VERDICT}"))
    assert world.issue()["comments"][-1].startswith("<!-- kaji-verdict: step=close status=PASS -->")


def _assert_closed(world: World) -> None:
    assert world.issue()["state"] == "CLOSED"
    assert world.issue()["labels"] == ["state:done"]
    assert not world.feature.exists()
    assert world.local_branches() == world.remote_branches() == {"main"}
    assert len(world.gh_calls("pr", "merge")) == 1


@pytest.mark.parametrize("via_harness", [True, False], ids=["harness", "manual"])
@pytest.mark.parametrize("breaking", [True, False], ids=["breaking-update", "normal-update"])
def test_runs_from_merge_to_the_completion_report(
    outside_project_tmp_path: Path, via_harness: bool, breaking: bool
) -> None:
    make = make_breaking_world if breaking else make_world
    world = make(outside_project_tmp_path)
    world.update_issue(body=note(extra=_UNCHECKED))
    world.review_poll()
    env = _write_contract(world) if via_harness else {}

    launcher = _merge_and_cleanup(world, env)
    assert (world.kaji("--version").code != 0) is breaking
    _transfer(world, launcher, env)
    assert world.issue("731")["labels"] == ["state:needs-maintainer"]
    result = _ok(_finish(world, launcher, env))
    kept = f"deleted (kept the running attempt dir: {world.tmp / '0002'})"
    assert result.results["tmp_cleanup_result"] == (kept if via_harness else "deleted")
    _comment(world, launcher, env)
    _assert_closed(world)
    if via_harness:
        publish = ("--status=PASS", "--reason=r", "--evidence=e", "--suggestion=")
        _ok(world.kaji("verdict", "publish", *publish, launcher=launcher, env=env))
        assert load_verdict_yaml(world.verdict_path(), {"PASS", "ABORT"}).status == "PASS"


def test_starts_in_the_harness_and_continues_by_hand(outside_project_tmp_path: Path) -> None:
    world = make_world(outside_project_tmp_path)
    world.update_issue(body=note(extra=_UNCHECKED))
    world.review_poll()
    env = _write_contract(world)
    (world.tmp / "0001").mkdir()
    launcher = _merge_and_cleanup(world, env)
    assert _finish(world, launcher, env).code == 1  # 引き継ぎの途中で止まる

    _transfer(world, launcher, {})
    result = _ok(_finish(world, launcher, {}))
    assert result.results["tmp_cleanup_result"] == "deleted"
    assert not world.tmp.exists()
    _comment(world, launcher, {})
    _assert_closed(world)


@pytest.mark.parametrize("via_harness", [True, False], ids=["harness", "manual"])
@pytest.mark.parametrize("code", [2, 3])
def test_failed_label_is_repaired_by_the_printed_command_only(
    outside_project_tmp_path: Path, via_harness: bool, code: int
) -> None:
    world = make_breaking_world(outside_project_tmp_path)
    world.review_poll()
    env = _write_contract(world) if via_harness else {}
    launcher = _merge_and_cleanup(world, env)
    labels = world.state["labels"]
    world.update(**({"labels": []} if code == 2 else {"fail": ["issue edit"]}))
    result = _finish(world, launcher, env, "none")
    assert result.code == 1
    assert result.report["mark_done_exit_code"] == code

    world.update(labels=labels, fail=[])
    before = world.writes()
    command = result.report["resume"].split(": ", 1)[1]
    done = subprocess.run(
        ["sh", "-c", command], cwd="/", env=world.env, capture_output=True, text=True, check=False
    )
    assert (done.returncode, done.stdout) == (0, f"watch labels: mark-done #{ISSUE}\n"), done
    assert set(world.writes()[len(before) :]) == {"issue edit"}
    assert world.issue()["labels"] == ["state:done"]


_FAKE_CLAUDE = r'''
"""agent の代役: prompt の値を使い、close の手順を実際の bash で実行する。"""
import json, os, re, subprocess, sys

prompt = sys.argv[-1]
verdict_path = re.search(r"/\S+/steps/close/attempt-001/verdict\.yaml", prompt).group(0)
kaji = os.environ["FAKE_KAJI"]


def run(command):
    done = subprocess.run(["bash", "-c", command], capture_output=True, text=True)
    with open(os.environ["FAKE_RECORD"], "a", encoding="utf-8") as f:
        f.write(json.dumps([command, done.returncode, done.stdout, done.stderr]) + "\n")
    done.check_returncode()
    return done.stdout


pr = json.loads(run(f"{kaji} close merge 721 --current-verdict-path '{verdict_path}'"))["pr"]
next_kaji = json.loads(run(f"{kaji} close cleanup 721 --pr {pr}"))["next_kaji"]
run(
    f"'{next_kaji}' close finish 721 --pr {pr} --current-verdict-path '{verdict_path}' "
    "--follow-up none"
)
run(
    f"'{next_kaji}' issue comment 721 --commit --verdict-step close --verdict-status PASS "
    "--body-file - <<'EOF'\n## done\nEOF"
)
run(f"'{next_kaji}' verdict publish --status=PASS --reason=r --evidence=e --suggestion=")
print(json.dumps({"type": "system", "subtype": "init", "session_id": "fake"}))
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}))
print(json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.0}))
'''

_WORKFLOW = """\
name: e2e-close
description: a single close step that updates the running kaji
requires_provider: github
execution_policy: auto

steps:
  - id: close
    skill: e2e-close
    agent: claude
    model: test-model
    effort: medium
    on:
      PASS: end
      ABORT: end
"""


def test_runner_accepts_the_verdict_after_a_breaking_update(outside_project_tmp_path: Path) -> None:
    world = make_breaking_world(outside_project_tmp_path)
    skill = world.main / ".claude/skills/e2e-close/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("# e2e-close\n", encoding="utf-8")
    workflow = world.repo.root / "workflow.yaml"
    workflow.write_text(_WORKFLOW, encoding="utf-8")
    claude = world.repo.root / "bin" / "claude"
    claude.write_text(f"#!{sys.executable} -S\n{_FAKE_CLAUDE}", encoding="utf-8")
    claude.chmod(0o755)
    record = world.repo.root / "record.jsonl"
    prefix = [sys.executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, str(world.main)]

    result = world.kaji(
        "run", str(workflow), ISSUE, "--workdir", str(world.main),
        env={"FAKE_KAJI": shlex.join(prefix), "FAKE_RECORD": str(record)},
    )  # fmt: skip

    log = record.read_text(encoding="utf-8") if record.exists() else "(no record)"
    assert result.code == 0, (result, log)
    assert world.kaji("--version").code != 0
    _assert_closed(world)
    runs = [path for path in (world.main / ".kaji-artifacts" / ISSUE / "runs").iterdir()]
    assert len(runs) == 1
    attempt = runs[0] / "steps/close/attempt-001"
    assert load_verdict_yaml(attempt / "verdict.yaml", {"PASS", "ABORT"}).status == "PASS"
    kept = [path.name for path in world.tmp.iterdir()]
    assert len(kept) == 1, kept  # 実行中の attempt の一時ディレクトリだけが残る


def test_launcher_keeps_local_settings_and_handles_quoted_paths(
    outside_project_tmp_path: Path,
) -> None:
    world = make_world(outside_project_tmp_path, main_name='m "$(id)" n')
    overlay = world.main / ".kaji/config.local.toml"
    overlay.write_text("[execution]\ndefault_timeout = 1234\n", encoding="utf-8")
    launcher = _merge_and_cleanup(world, {})
    copied = launcher.parent / ".kaji/config.local.toml"
    assert copied.read_text(encoding="utf-8") == overlay.read_text(encoding="utf-8")
    assert oct(launcher.parent.stat().st_mode & 0o777) == "0o700"
    _ok(_finish(world, launcher, {}, "none"))
    _assert_closed(world)
    assert BRANCH not in world.local_branches()
    assert os.access(launcher, os.X_OK)

"""Large-local E2E: Herdr 起動前確認の古い ``HERDR_PANE_ID`` 診断と配下判定 (Issue #659)。

実際の ``kaji run``（CLI → runner → dispatch → ``_preflight_herdr``）を subprocess で起動し、
``HERDR_BIN_PATH`` に置いた偽の ``herdr`` で外部への依存をなくす。偽の ``herdr`` は受け取った
argv を JSON Lines に記録し、``--version`` / ``status`` / ``pane current`` / ``pane process-info``
と、起動前確認の後の ``pane get`` / ``pane list`` / ``pane layout`` に決めた応答を返す。
``pane split`` は記録したうえで失敗させる（観点は起動前確認とその前後の副作用だけ）。

agent・ネットワーク・実際の Herdr サーバーは使わない。実際の Herdr の応答の形（設計書 L4）は
恒久テストにせず、implement の変更固有の確認で実測する（設計書 § テスト戦略）。
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from kaji_harness.commands.exit_codes import EXIT_RUNTIME_ERROR

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_STALE_PANE_ID = "w1:pZZZ"
_PANE_CURRENT_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:current"}'
)
_WORKAROUNDS = (
    "run kaji from a shell in a Herdr pane",
    "codex --no-daemon",
    "--agent-runner headless",
)
_CAUSE = "Codex's shared app-server daemon"
_NOT_DESCENDANT = "does not run under that pane's shell"

_FAKE_HERDR = """\
import json, os, sys

args = sys.argv[1:]
with open(os.environ["FAKE_HERDR_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
pane_id = os.environ["HERDR_PANE_ID"]


def respond(result):
    print(json.dumps({"id": "fake", "result": result}))
    sys.exit(0)


if args == ["--version"]:
    print("herdr 0.9.5")
    sys.exit(0)
if args == ["status"]:
    print("server: running")
    sys.exit(0)
if args == ["pane", "current", "--current"]:
    if os.environ["FAKE_HERDR_MODE"] == "pane_not_found":
        print(os.environ["FAKE_HERDR_NOT_FOUND"], file=sys.stderr)
        sys.exit(1)
    respond({"type": "pane_current", "pane": {"pane_id": pane_id}})
if args[:3] == ["pane", "process-info", "--pane"]:
    shell_pid = int(os.environ["FAKE_HERDR_SHELL_PID"])
    respond({
        "type": "pane_process_info",
        "process_info": {"pane_id": args[3], "shell_pid": shell_pid, "foreground_processes": []},
    })
if args[:2] == ["pane", "get"]:
    respond({"type": "pane_info", "pane": {"pane_id": args[2], "workspace_id": "w1"}})
if args[:2] == ["pane", "list"]:
    respond({"type": "pane_list", "panes": []})
if args[:2] == ["pane", "layout"]:
    respond({
        "type": "pane_layout",
        "layout": {"panes": [{"pane_id": pane_id, "rect": {"x": 0, "y": 0}}]},
    })
if args[:2] == ["pane", "split"]:
    print('{"error":{"code":"fake_split_refused","message":"fake"},"id":"cli:pane:split"}',
          file=sys.stderr)
    sys.exit(1)
print("fake herdr: unsupported args: " + " ".join(args), file=sys.stderr)
sys.exit(2)
"""

# Issue #448: github provider で実行するため、fake ``gh`` が最小の応答を返す
# （tests/test_attempt_deadline_e2e_large_local.py と同じ組み立て方）。
_FAKE_GH = """\
import json, sys

args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("gh version 2.60.0 (fake)")
elif args[:2] == ["issue", "view"]:
    print(json.dumps({
        "number": int(args[2]), "title": "test issue", "body": "body", "state": "OPEN",
        "stateReason": "", "labels": [{"name": "type:bug"}], "comments": [],
    }))
elif args[:2] == ["issue", "comment"]:
    print("https://github.com/owner/name/issues/" + args[2] + "#issuecomment-1")
elif args[:2] == ["pr", "list"]:
    print("[]")
elif args[:1] == ["api"]:
    print("[[]]")
else:
    print("fake gh: unsupported args: " + " ".join(args), file=sys.stderr)
    sys.exit(1)
"""


def _install_script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(repo)], check=True)
    kaji_dir = repo / ".kaji"
    kaji_dir.mkdir()
    (kaji_dir / "config.toml").write_text(
        '[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = ".kaji-artifacts"\n\n'
        "[execution]\ndefault_timeout = 600\n\n"
        '[provider]\ntype = "github"\n\n'
        '[provider.github]\nrepo = "owner/name"\n'
    )
    skill_dir = repo / ".claude" / "skills" / "e2e-impl"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# e2e-impl\n\nfixture agent skill for E2E.\n")
    (repo / "workflow.yaml").write_text(
        "name: e2e-herdr-preflight\n"
        "description: herdr preflight diagnostics\n"
        "requires_provider: any\n"
        "execution_policy: auto\n\n"
        "steps:\n"
        "  - id: implement\n"
        "    skill: e2e-impl\n"
        "    agent: claude\n    model: test-model\n    effort: medium\n"
        "    timeout: 60\n"
        "    on:\n"
        "      PASS: end\n"
        "      ABORT: end\n"
    )
    return repo


def _run_kaji(
    tmp_path: Path, *, mode: str, shell_pid: int
) -> tuple[subprocess.CompletedProcess[str], list[list[str]], Path]:
    repo = _make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    _install_script(bin_dir / "gh", _FAKE_GH)
    fake_herdr = _install_script(tmp_path / "fake-herdr" / "herdr", _FAKE_HERDR)
    herdr_log = tmp_path / "herdr-calls.jsonl"
    env = {key: value for key, value in os.environ.items() if not key.startswith("HERDR_")}
    env.update(
        {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HERDR_ENV": "1",
            "HERDR_PANE_ID": _STALE_PANE_ID,
            "HERDR_BIN_PATH": str(fake_herdr),
            "FAKE_HERDR_LOG": str(herdr_log),
            "FAKE_HERDR_MODE": mode,
            "FAKE_HERDR_NOT_FOUND": _PANE_CURRENT_NOT_FOUND,
            "FAKE_HERDR_SHELL_PID": str(shell_pid),
        }
    )
    worktree_root = Path(__file__).resolve().parents[1]
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{worktree_root}{os.pathsep}{existing_pp}" if existing_pp else str(worktree_root)
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kaji_harness.cli_main",
            "run",
            str(repo / "workflow.yaml"),
            "99",
            "--workdir",
            str(repo),
            "--agent-runner",
            "interactive-terminal",
            "--interactive-terminal-backend",
            "herdr",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    calls = [
        json.loads(line)
        for line in herdr_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return proc, calls, repo


def _result_error(repo: Path) -> str:
    runs = repo / ".kaji-artifacts" / "99" / "runs"
    run_dirs = [path for path in runs.iterdir() if path.is_dir()]
    assert len(run_dirs) == 1, f"expected 1 run dir, got {run_dirs}"
    result_path = run_dirs[0] / "steps" / "implement" / "attempt-001" / "result.json"
    return str(json.loads(result_path.read_text(encoding="utf-8"))["error"])


@pytest.fixture
def unrelated_pid() -> Iterator[int]:
    """``kaji`` の祖先ではない生きたプロセスの PID（存在するが配下にいない pane の shell）。"""
    process = subprocess.Popen(["sleep", "60"])
    try:
        yield process.pid
    finally:
        process.kill()
        process.wait()


def test_stale_pane_id_reports_diagnostic_without_pane_operations(tmp_path: Path) -> None:
    """L1・L2: 診断が stderr と ``result.json`` まで届き、pane 操作が 1 度も起きない。"""
    proc, calls, repo = _run_kaji(tmp_path, mode="pane_not_found", shell_pid=os.getpid())

    # 終了コードは他の CLIExecutionError と同じ（Issue「重要な決定」3: 公開の終了コードを変えない）。
    assert proc.returncode == EXIT_RUNTIME_ERROR, proc.stdout
    error = _result_error(repo)
    for output in (proc.stderr, error):
        assert f"HERDR_PANE_ID='{_STALE_PANE_ID}'" in output
        assert _CAUSE in output
        for workaround in _WORKAROUNDS:
            assert workaround in output
        assert _PANE_CURRENT_NOT_FOUND in output
    assert error.startswith(
        "CLIExecutionError: Step 'interactive_terminal' CLI exited with code 1: "
    )
    assert calls == [["--version"], ["status"], ["pane", "current", "--current"]]


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="requires Linux /proc")
def test_existing_pane_not_ancestor_warns_and_continues(tmp_path: Path, unrelated_pid: int) -> None:
    """L3: 祖先でない ``shell_pid`` では WARNING を出し、起動前確認の後の処理へ進む。"""
    proc, calls, repo = _run_kaji(tmp_path, mode="ok", shell_pid=unrelated_pid)

    assert _NOT_DESCENDANT in proc.stderr
    assert f"HERDR_PANE_ID='{_STALE_PANE_ID}'" in proc.stderr
    assert ["pane", "process-info", "--pane", _STALE_PANE_ID] in calls
    assert any(call[:2] == ["pane", "split"] for call in calls)
    assert proc.returncode == EXIT_RUNTIME_ERROR
    assert "fake_split_refused" in _result_error(repo)


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="requires Linux /proc")
def test_correct_origin_has_no_warning(tmp_path: Path) -> None:
    """L3: ``shell_pid`` が ``kaji`` の祖先（pytest のプロセス）なら WARNING を出さない。"""
    proc, calls, repo = _run_kaji(tmp_path, mode="ok", shell_pid=os.getpid())

    assert _NOT_DESCENDANT not in proc.stderr
    assert "pane_not_found" not in proc.stderr
    assert any(call[:2] == ["pane", "split"] for call in calls)
    assert "fake_split_refused" in _result_error(repo)

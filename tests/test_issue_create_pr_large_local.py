"""``criteria`` → metadata 付きの ``comment`` → ``create-pr`` を別プロセスで続けて実行する（Issue #800 / #815）。

PR を作るコマンドと、途中で止まった後に調べるコマンドは、``kaji-i-pr`` に書いたものをそのまま実行する。
代わりの ``gh`` は、本文・コメント・PR をファイルに持つ。remote は実際の bare repository。network は使わない。
実際の GitHub API を使うテストは加えない。PR を作るには使い捨てのリポジトリが要り、このプロジェクトにはない。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.skill_blocks import extract_shell_blocks, install_kaji

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-i-pr" / "SKILL.md"
_URL = "https://github.com/o/r/pull/42"
# STUB_GH_KILL の時点で、呼び出し元の kaji を強制終了する
_STUB_GH = r"""#!/usr/bin/env python3
import json, os, signal, subprocess, sys

args = sys.argv[1:]
state_path = os.environ["STUB_GH_STATE"]
with open(state_path, encoding="utf-8", newline="") as f:
    state = json.load(f)


def save():
    with open(state_path, "w", encoding="utf-8", newline="") as f:
        json.dump(state, f)


def kill_kaji(moment):
    if os.environ.get("STUB_GH_KILL") == moment:
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)


def option(name):
    return args[args.index(name) + 1]


state["calls"].append(args)
save()
if args[:1] == ["--version"]:
    print("gh version 2.83.0 (2025-01-01)")
elif args[:2] == ["issue", "view"]:
    print(json.dumps({"number": 12, "title": "t", "state": "OPEN", "body": state["body"]}))
elif args[:2] == ["issue", "edit"] and args[-2:] == ["--body-file", "-"]:
    state["body"] = sys.stdin.buffer.read().decode("utf-8")
    save()
    if "**PR**" in state["body"]:
        kill_kaji("note")
elif args[:2] == ["issue", "comment"]:
    body = (
        sys.stdin.buffer.read().decode("utf-8")
        if "--body-file" in args
        else args[args.index("--body") + 1]
    )
    state["comments"].append(
        {"body": body, "created_at": "2026-12-27T00:00:00Z", "user": {"login": "kamo"}}
    )
    save()
    print("https://github.com/o/r/issues/12#issuecomment-1")
elif args[:1] == ["api"] and args[-1].startswith("repos/o/r/issues/12/comments"):
    print(json.dumps([state["comments"]]))
elif args[:2] == ["pr", "create"]:
    kill_kaji("before-create")
    head = subprocess.run(
        ["git", "ls-remote", "origin", "refs/heads/feat/12"], capture_output=True, text=True
    ).stdout.split()[0]
    state["pr"] = {
        "number": 42,
        "url": "https://github.com/o/r/pull/42",
        "state": "OPEN",
        "baseRefName": option("--base"),
        "headRefName": "feat/12",
        "headRefOid": head,
        "isCrossRepository": False,
        "body": sys.stdin.buffer.read().decode("utf-8"),
    }
    save()
    kill_kaji("after-create")
    print(state["pr"]["url"])
elif args[:2] in (["pr", "view"], ["pr", "list"]):
    fields = option("--json").split(",")
    found = [{name: state["pr"][name] for name in fields}] if state["pr"] else []
    print(json.dumps(found if args[1] == "list" else found[0]))
else:
    sys.exit("unexpected gh call: %r" % (args,))
"""
_CONFIG = """[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"

[execution]
default_timeout = 1800

[provider]
type = "github"

[provider.github]
repo = "o/r"
{github}"""
_BODY = (
    "> [!NOTE]\r\n> **Worktree**: `../kaji-feat-12`\r\n> **Branch**: `feat/12`\r\n\r\n"
    "## 完了条件\r\n\r\n- [ ] 条件\r\n\r\n"
    "### ワークフロー完了後の確認項目\r\n\r\n- [ ] 後で確かめる\r\n"
)
_AFTER = _BODY.replace("- [ ] 条件", "- [x] 条件").replace(
    "`feat/12`\r\n", "`feat/12`\r\n> **Design**: `draft/design/issue-12-a.md`\r\n"
)


def _with_pr_line(body: str) -> str:
    return body.replace("`feat/12`\r\n", "`feat/12`\r\n> **PR**: gh:42\r\n")


def _git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class _Env:
    def __init__(self, tmp_path: Path, github: str = "") -> None:
        self.worktree = tmp_path / "kaji-feat-12"
        self.remote = tmp_path / "remote.git"
        self.state = tmp_path / "state.json"
        stub = tmp_path / "bin" / "gh"
        stub.parent.mkdir()
        stub.write_text(_STUB_GH, encoding="utf-8")
        stub.chmod(0o755)
        self.state.write_text(
            json.dumps({"body": _BODY, "comments": [], "pr": None, "calls": []}), encoding="utf-8"
        )
        _git(tmp_path, "init", "-q", "--bare", str(self.remote))
        _git(tmp_path, "init", "-q", "--initial-branch=feat/12", str(self.worktree))
        _git(self.worktree, "remote", "add", "origin", str(self.remote))
        for path, text in (
            (".kaji/config.toml", _CONFIG.format(github=github)),
            ("draft/design/issue-12-a.md", "# design\n"),
        ):
            (self.worktree / path).parent.mkdir(parents=True, exist_ok=True)
            (self.worktree / path).write_text(text, encoding="utf-8")
        self.commit()
        install_kaji(stub.parent)
        self.environ = {
            **os.environ,
            "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
            "STUB_GH_STATE": str(self.state),
        }

    def commit(self) -> None:
        _git(self.worktree, "add", "-A")
        _git(self.worktree, "commit", "-q", "--allow-empty", "-m", "c")
        self.head = _git(self.worktree, "rev-parse", "HEAD")

    def read(self, key: str) -> Any:
        return json.loads(self.state.read_text(encoding="utf-8"))[key]

    def remote_head(self) -> str:
        return _git(self.remote, "for-each-ref", "--format=%(objectname)", "refs/heads/feat/12")

    def kaji(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.bash('kaji issue "$@"', *args)

    def bash(self, script: str, *args: str, kill: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-c", script, "bash", *args],
            cwd=self.worktree,
            env={**self.environ, "STUB_GH_KILL": kill},
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def create_pr(
        self, *, base: str = "main", review: bool = True, kill: str = ""
    ) -> subprocess.CompletedProcess[str]:
        """``kaji-i-pr`` の PR を作るブロックを実行する。``base`` が空なら ``--base`` を省く。"""
        block = _skill_block("kaji issue create-pr")
        option = " --base [default_branch]"
        assert option in block
        command = option.replace("[default_branch]", base) if base else ""
        script = block.replace(option, command + ("" if review else " --no-code-review"))
        return self.bash(self.fill(script), kill=kill)

    def fill(self, text: str) -> str:
        for name, value in (
            ("[worktree_dir]", str(self.worktree)),
            ("[issue_id]", "12"),
            ("[issue_ref]", "#12"),
            ("[branch]", "feat/12"),
        ):
            text = text.replace(name, value)
        return text

    def pass_review(self) -> None:
        criteria = self.kaji("criteria", "12")
        assert criteria.returncode == 0, criteria.stderr
        comment = self.kaji(
            *("comment", "12", "--commit", "--verdict-step", "review-code"),
            *("--verdict-status", "PASS", "--verdict-meta", f"head={self.head}"),
            *("--verdict-meta", f"criteria={json.loads(criteria.stdout)['digest']}"),
            *("--body", "合格"),
        )
        assert comment.returncode == 0, comment.stderr


def _skill_block(command: str) -> str:
    [block] = [
        block
        for block in extract_shell_blocks(_SKILL.read_text(encoding="utf-8"))
        if command in block
    ]
    return block


def _created(env: _Env, done: list[str]) -> dict[str, object]:
    return {
        "issue": "12",
        "result": "created",
        "done": done,
        "head": env.head,
        "branch": "feat/12",
        "pr": "gh:42",
        "url": _URL,
    }


def test_from_the_review_to_the_pr(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    blocked = env.create_pr()
    assert blocked.returncode == 3, blocked.stderr
    assert json.loads(blocked.stdout)["result"] == "blocked"
    assert "--from review-code" in blocked.stderr
    assert (env.read("body"), env.remote_head(), env.read("pr")) == (_BODY, "", None)

    env.pass_review()
    proc = env.create_pr()
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == _created(env, ["criteria", "push", "pr", "pr_line"])
    assert env.read("body") == _with_pr_line(_AFTER)
    assert env.remote_head() == env.head
    assert env.read("pr")["body"].count("\nCloses #12\n") == 1
    [create] = [call for call in env.read("calls") if call[:2] == ["pr", "create"]]
    assert create[create.index("--head") + 1] == "feat/12"


def test_other_routes(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    proc = env.create_pr(review=False)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == _created(env, ["push", "pr", "pr_line"])
    assert env.read("body") == _with_pr_line(_BODY)
    [create] = [call for call in env.read("calls") if call[:2] == ["pr", "create"]]
    assert "--head" not in create


@pytest.mark.parametrize(
    ("setting", "base"), [('default_branch = "develop"\n', "develop"), ("", "main")]
)
def test_a_manual_run_uses_the_configured_branch(tmp_path: Path, setting: str, base: str) -> None:
    env = _Env(tmp_path, setting)
    env.pass_review()
    proc = env.create_pr(base="")
    assert proc.returncode == 0, proc.stderr
    assert env.read("pr")["baseRefName"] == base


def test_an_invalid_config_stops_before_everything(tmp_path: Path) -> None:
    """``main`` に切り替えず、``gh`` も呼ばない。"""
    env = _Env(tmp_path, "default_branch = 1\n")
    proc = env.create_pr(base="")
    assert (proc.returncode, proc.stdout) == (2, "")
    assert "default_branch" in proc.stderr
    assert (env.read("calls"), env.remote_head()) == ([], "")


@pytest.mark.parametrize("moment", ["before-create", "after-create", "note"])
def test_what_to_do_when_the_command_was_killed(tmp_path: Path, moment: str) -> None:
    """結果を読めなくても、skill に書いた読み取りで、PR の有無と版が分かる。"""
    env = _Env(tmp_path)
    env.pass_review()
    killed = env.create_pr(kill=moment)
    assert killed.returncode != 0
    assert killed.stdout == ""
    assert env.remote_head() == env.head  # push は済んでいる

    listed = env.bash(env.fill(_skill_block("kaji pr list")))
    assert listed.returncode == 0, listed.stderr
    found = json.loads(listed.stdout)
    if moment == "before-create":
        assert found == []
        assert json.loads(env.create_pr().stdout)["result"] == "created"
        return

    text = _SKILL.read_text(encoding="utf-8")
    [read_passed] = set(re.findall(r"`(kaji issue read-verdicts [^`]*)`", text))
    passed = json.loads(env.bash(env.fill(read_passed)).stdout)["passed"]["head"]
    assert [(pr["url"], pr["headRefOid"], pr["baseRefName"]) for pr in found] == [
        (_URL, passed, "main")
    ]
    [set_note] = set(re.findall(r"`(kaji issue set-pr-note [^`]*)`", text))
    noted = env.bash(env.fill(set_note).replace("<n>", "42").replace("<id>", "12"))
    assert noted.returncode == 0, noted.stderr
    assert json.loads(noted.stdout)["result"] == ("unchanged" if moment == "note" else "added")
    assert env.read("body") == _with_pr_line(_AFTER)


def test_criteria(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    proc = env.kaji("criteria", "12")
    assert proc.returncode == 0, proc.stderr
    read = json.loads(proc.stdout)
    assert (read["issue"], read["text"]) == ("12", "\r\n- [ ] 条件\r\n\r\n")


def test_criteria_that_cannot_be_read(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    env.state.write_text(
        json.dumps({"body": "## 受け入れ基準\n- [ ] 条件\n", "comments": [], "calls": []}),
        encoding="utf-8",
    )
    proc = env.kaji("criteria", "12")
    assert (proc.returncode, proc.stdout) == (3, "")
    assert "Rename the heading" in proc.stderr
    assert env.kaji("criteria", "a/b").returncode == 2
    assert env.kaji("criteria").returncode == 2

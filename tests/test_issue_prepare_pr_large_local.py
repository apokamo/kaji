"""``criteria`` → metadata 付きの ``comment`` → ``prepare-pr`` を別プロセスで続けて実行する（Issue #800）。

代わりの ``gh`` は、本文とコメントをファイルに持つ。remote は実際の bare repository。network は使わない。
実際の GitHub API を使うテストは加えない。通信はどれも ``read-verdicts`` と ``set-pr-note`` が既に使っている。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_STUB_GH = r"""#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
state_path = os.environ["STUB_GH_STATE"]
with open(state_path, encoding="utf-8", newline="") as f:
    state = json.load(f)


def save():
    with open(state_path, "w", encoding="utf-8", newline="") as f:
        json.dump(state, f)


if args[:1] == ["--version"]:
    print("gh version 2.83.0 (2025-01-01)")
elif args[:2] == ["issue", "view"]:
    print(json.dumps({"number": 12, "title": "t", "state": "OPEN", "body": state["body"]}))
elif args[:2] == ["issue", "edit"] and args[-2:] == ["--body-file", "-"]:
    state["body"] = sys.stdin.buffer.read().decode("utf-8")
    save()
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
"""
_BODY = (
    "> [!NOTE]\r\n> **Worktree**: `../kaji-feat-12`\r\n> **Branch**: `feat/12`\r\n\r\n"
    "## 完了条件\r\n\r\n- [ ] 条件\r\n\r\n"
    "### ワークフロー完了後の確認項目\r\n\r\n- [ ] 後で確かめる\r\n"
)
_AFTER = _BODY.replace("- [ ] 条件", "- [x] 条件").replace(
    "`feat/12`\r\n", "`feat/12`\r\n> **Design**: `draft/design/issue-12-a.md`\r\n"
)


def _git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class _Env:
    def __init__(self, tmp_path: Path) -> None:
        self.worktree = tmp_path / "kaji-feat-12"
        self.remote = tmp_path / "remote.git"
        self.state = tmp_path / "state.json"
        stub = tmp_path / "bin" / "gh"
        stub.parent.mkdir()
        stub.write_text(_STUB_GH, encoding="utf-8")
        stub.chmod(0o755)
        self.state.write_text(json.dumps({"body": _BODY, "comments": []}), encoding="utf-8")
        _git(tmp_path, "init", "-q", "--bare", str(self.remote))
        _git(tmp_path, "init", "-q", "--initial-branch=feat/12", str(self.worktree))
        _git(self.worktree, "remote", "add", "origin", str(self.remote))
        for path, text in (
            (".kaji/config.toml", _CONFIG),
            ("draft/design/issue-12-a.md", "# design\n"),
        ):
            (self.worktree / path).parent.mkdir(parents=True, exist_ok=True)
            (self.worktree / path).write_text(text, encoding="utf-8")
        self.commit()
        self.environ = {
            **checkout_env(),
            "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
            "STUB_GH_STATE": str(self.state),
        }

    def commit(self) -> None:
        _git(self.worktree, "add", "-A")
        _git(self.worktree, "commit", "-q", "--allow-empty", "-m", "c")
        self.head = _git(self.worktree, "rev-parse", "HEAD")

    def body(self) -> str:
        body: str = json.loads(self.state.read_text(encoding="utf-8"))["body"]
        return body

    def remote_head(self) -> str:
        return _git(self.remote, "for-each-ref", "--format=%(objectname)", "refs/heads/feat/12")

    def kaji(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "kaji_harness.cli_main", "issue", *args],
            cwd=self.worktree,
            env=self.environ,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def prepare_pr(self) -> subprocess.CompletedProcess[str]:
        return self.kaji("prepare-pr", "12", "--commit", "--worktree", str(self.worktree))


def test_from_the_review_to_the_push(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    criteria = env.kaji("criteria", "12")
    assert criteria.returncode == 0, criteria.stderr
    read = json.loads(criteria.stdout)
    assert (read["issue"], read["text"]) == ("12", "\r\n- [ ] 条件\r\n\r\n")

    blocked = env.prepare_pr()
    assert blocked.returncode == 3
    assert json.loads(blocked.stdout)["result"] == "blocked"
    assert "--from review-code" in blocked.stderr
    assert (env.body(), env.remote_head()) == (_BODY, "")

    comment = env.kaji(
        *("comment", "12", "--commit", "--verdict-step", "review-code"),
        *("--verdict-status", "PASS", "--verdict-meta", f"head={env.head}"),
        *("--verdict-meta", f"criteria={read['digest']}", "--body", "合格"),
    )
    assert comment.returncode == 0, comment.stderr

    for result in ("updated", "unchanged"):
        proc = env.prepare_pr()
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {
            "issue": "12",
            "result": result,
            "head": env.head,
            "branch": "feat/12",
        }
        assert env.body() == _AFTER
        assert env.remote_head() == env.head

    passed = env.head
    env.commit()
    moved = env.prepare_pr()
    assert (moved.returncode, json.loads(moved.stdout)["result"]) == (3, "blocked")
    assert env.remote_head() == passed


def test_criteria_that_cannot_be_read(tmp_path: Path) -> None:
    env = _Env(tmp_path)
    env.state.write_text(
        json.dumps({"body": "## 受け入れ基準\n- [ ] 条件\n", "comments": []}), encoding="utf-8"
    )
    proc = env.kaji("criteria", "12")
    assert (proc.returncode, proc.stdout) == (3, "")
    assert "Rename the heading" in proc.stderr
    assert env.kaji("criteria", "a/b").returncode == 2
    assert env.kaji("criteria").returncode == 2

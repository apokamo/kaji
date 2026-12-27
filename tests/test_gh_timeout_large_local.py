"""Large (local): 返らない ``gh`` を実際のプロセスで起動し、``kaji`` が先へ進むことを確かめる（Issue #783）。

``PATH`` の先頭に 2 つのスクリプトを置く。

- ``gh``: 指定した呼び出しだけ、指定した回数だけ ``FAKE_GH_SECONDS`` 秒待つ。待ち始めと、待ち終えて
  自分で終わったことを記録する
- ``kaji``: 時間制限と polling の間隔を短くしてから、テスト対象の ``main`` を呼ぶ。runner は ``PATH``
  を工程に引き継ぐので、``exec: [kaji, pr, review-poll]`` の子プロセスにも同じ制限が入る
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest
import yaml

from kaji_harness.review_poll_evidence import EVIDENCE_FILENAME, load_evidence
from tests.conftest import checkout_env
from tests.runstate_helpers import write_config
from tests.test_review_poll_large_local import HEAD, _data

pytestmark = [pytest.mark.large, pytest.mark.large_local]

#: ``gh`` が自分で終わるまでの時間。``kaji`` の制限（1 秒）より十分長い。
HANG_SECONDS = 15
#: 1 件の上限（秒）。
TEST_LIMIT = 30

_FAKE_GH = r"""
import json, os, sys, time

args = sys.argv[1:]
command = " ".join(args)
data = json.load(open(os.environ["FAKE_GH_DATA"]))


def log(event):
    with open(os.environ["FAKE_GH_LOG"], "a") as stream:
        stream.write(json.dumps({"event": event, "args": args}) + "\n")


def launches(part):
    with open(os.environ["FAKE_GH_LOG"]) as stream:
        entries = [json.loads(line) for line in stream]
    return sum(e["event"] == "start" and part in " ".join(e["args"]) for e in entries)


log("start")
for part, count in data["hang"].items():
    if part in command and launches(part) <= count:
        time.sleep(float(os.environ["FAKE_GH_SECONDS"]))
        log("finished by itself")

if args == ["--version"]:
    print("gh version 2.80.0 (2025-09-01)")
elif args[:2] == ["issue", "view"]:
    note = "> [!NOTE]\n> **Worktree**: `../kaji-fix-1`\n> **Branch**: `fix/1`\n"
    print(json.dumps({"number": 1, "title": "t", "body": note, "state": "OPEN", "stateReason": "",
                      "labels": [{"name": "type:bug"}], "comments": []}))
elif args[:2] == ["pr", "list"]:
    repo = args[args.index("--repo") + 1]
    found = {"number": 163, "url": "https://github.com/%s/pull/163" % repo, "state": "OPEN",
             "headRefName": "fix/1", "headRefOid": data["heads"][repo], "isCrossRepository": False}
    hidden = args[args.index("--state") + 1] == "open" and not data["linked_pr"]
    print(json.dumps([] if hidden else [found]))
elif args[:2] == ["pr", "view"]:
    assert args[args.index("--jq") + 1] == ".commits[-1].committedDate", args
    print(data["pr_view"]["committedDate"])
elif args[:2] == ["pr", "comment"]:
    sys.stdout.write("received: " + sys.stdin.read())
    sys.stderr.write("from gh\n")
    sys.exit(8)
elif args[0] == "api" and args[-1].endswith("/pulls/163"):
    owner, repo = args[-1].split("/")[1:3]
    print(json.dumps({**data["pulls"], "head": {"sha": data["heads"][owner + "/" + repo]}}))
elif args[0] == "api":
    print(json.dumps(data["pages"].get(args[-1].rsplit("/", 1)[1], [[]])))
else:
    sys.exit("unexpected gh invocation: %r" % (args,))
"""

_KAJI = """
import sys

from kaji_harness import gh
from kaji_harness.cli_main import main
from kaji_harness.scripts import codex_review_poll

gh.GH_TIMEOUT_SECONDS = 1.0
codex_review_poll.POLL_INTERVAL_SEC = 0.2
sys.exit(main())
"""

_WORKFLOW = """\
name: gh-timeout
description: only the review-poll step of the official workflow
requires_provider: github
execution_policy: auto

steps:
  - id: review-poll
    exec: [kaji, pr, review-poll]
    on:
      PASS: end
      RETRY: end
      ABORT: end
"""


@dataclass
class World:
    """``owner/repo`` を設定に持つ repository と、``PATH`` に置いた ``gh`` / ``kaji``。"""

    root: Path
    env: dict[str, str]

    @property
    def repo(self) -> Path:
        return self.root / "main"

    def gh(self, hang: dict[str, int], **data: object) -> None:
        """``gh`` の応答と、返らない呼び出し（引数の一部 → 回数）を決める。

        ``linked_pr`` が偽なら、harness の最初の確認では開いた PR が見えない。harness は番号を
        渡さず、PR を決める問い合わせは ``review-poll`` だけが行う。
        """
        payload = {**_data(), "heads": {"owner/repo": HEAD}, "linked_pr": True, "hang": hang}
        (self.root / "gh-data.json").write_text(json.dumps({**payload, **data}), encoding="utf-8")

    def kaji(self, *args: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["kaji", *args],
            cwd=self.repo,
            env={**self.env, **env},
            input=stdin,
            capture_output=True,
            text=True,
            timeout=TEST_LIMIT,
        )

    def run(self) -> subprocess.CompletedProcess[str]:
        return self.kaji("run", str(self.repo / "workflow.yaml"), "1")

    def launches(self, part: str, event: str = "start") -> int:
        lines = (self.root / "gh-log.jsonl").read_text(encoding="utf-8").splitlines()
        return sum(
            entry["event"] == event and part in " ".join(entry["args"])
            for entry in map(json.loads, lines)
        )

    @property
    def cut_short(self) -> bool:
        """返らない ``gh`` が、自分で終わる前にすべて打ち切られたか。"""
        return self.launches("", "finished by itself") == 0

    @property
    def attempt(self) -> Path:
        (run_dir,) = (self.repo / ".kaji-artifacts" / "1" / "runs").iterdir()
        return run_dir / "steps" / "review-poll" / "attempt-001"

    @property
    def verdict(self) -> dict[str, str]:
        text = (self.attempt / "verdict.yaml").read_text(encoding="utf-8")
        return cast(dict[str, str], yaml.safe_load(text))


def _executable(path: Path, body: str) -> None:
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def world(tmp_path: Path) -> World:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _executable(bin_dir / "gh", _FAKE_GH)
    _executable(bin_dir / "kaji", _KAJI)
    log = tmp_path / "gh-log.jsonl"
    log.touch()
    env = {
        **checkout_env(),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_DATA": str(tmp_path / "gh-data.json"),
        "FAKE_GH_LOG": str(log),
        "FAKE_GH_SECONDS": str(HANG_SECONDS),
    }
    # このテスト自体が工程の中で動くことがある
    for name in [name for name in env if name.startswith("KAJI_")]:
        del env[name]

    main = tmp_path / "main"
    config = write_config(main)
    config.write_text(config.read_text().replace("owner/name", "owner/repo"), encoding="utf-8")
    (main / "workflow.yaml").write_text(_WORKFLOW, encoding="utf-8")
    for args in (
        ["init", "-q", "--initial-branch=main"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"],
        ["remote", "add", "origin", "https://github.com/owner/repo.git"],
        ["worktree", "add", "-q", "-b", "fix/1", str(tmp_path / "kaji-fix-1")],
    ):
        subprocess.run(["git", "-C", str(main), *args], check=True)
    return World(tmp_path, env)


class TestReviewPoll:
    @pytest.mark.parametrize(
        ("hang", "linked_pr"),
        [
            pytest.param("issues/163/comments", True, id="during-polling"),
            pytest.param("--state all", False, id="entry-candidates"),
            pytest.param("commits --jq", True, id="entry-commit-date"),
        ],
    )
    def test_one_hang_still_reaches_the_decision(
        self, world: World, hang: str, linked_pr: bool
    ) -> None:
        world.gh({hang: 1}, linked_pr=linked_pr)
        proc = world.run()
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert world.verdict["status"] == "PASS"
        assert load_evidence(world.attempt / EVIDENCE_FILENAME).reviewed_head.sha == HEAD
        assert world.launches(hang) == 2
        assert world.cut_short
        assert ("api_retry:1/3" in proc.stdout) is hang.endswith("/comments")

    def test_two_hangs_at_the_entry_fail_the_step(self, world: World) -> None:
        world.gh({"--state all": 9}, linked_pr=False)
        proc = world.run()
        assert proc.returncode != 0
        assert "'gh pr list' did not finish within 1 seconds" in proc.stdout + proc.stderr
        assert not (world.attempt / "verdict.yaml").exists()
        assert not (world.attempt / EVIDENCE_FILENAME).exists()
        assert world.launches("--state all") == 2
        assert world.cut_short

    def test_three_hangs_abort_without_evidence(self, world: World) -> None:
        world.gh({"issues/163/comments": 9})
        proc = world.run()
        assert proc.returncode != 0
        assert world.verdict["status"] == "ABORT"
        assert (
            "gh api failed 3 times in a row: 'gh api' did not finish" in world.verdict["evidence"]
        )
        assert not (world.attempt / EVIDENCE_FILENAME).exists()
        assert world.launches("issues/163/comments") == 3
        assert world.cut_short

    def test_same_number_in_the_fork_is_not_read(self, world: World) -> None:
        """remote が fork を指していても、PR もレビューも設定の repo から読む（Issue #816）。"""
        subprocess.run(
            ["git", "-C", str(world.repo), "remote", "set-url", "origin"]
            + ["https://github.com/fork/repo.git"],
            check=True,
        )
        world.gh({}, heads={"owner/repo": HEAD, "fork/repo": "1" * 40})
        proc = world.run()
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert world.verdict["status"] == "PASS"
        repository = load_evidence(world.attempt / EVIDENCE_FILENAME).repository
        assert (repository.owner, repository.name) == ("owner", "repo")
        assert world.launches("fork") == 0


class TestBeforeSteps:
    @pytest.mark.parametrize("hang", ["issue view", "pr list --repo owner/repo --head"])
    def test_one_hang_still_starts_the_step(self, world: World, hang: str) -> None:
        world.gh({hang: 1})
        proc = world.run()
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert world.verdict["status"] == "PASS"
        assert world.cut_short

    def test_issue_that_cannot_be_read_ends_the_run(self, world: World) -> None:
        world.gh({"issue view": 9})
        proc = world.run()
        assert proc.returncode != 0
        assert "'gh issue view' did not finish within 1 seconds" in proc.stderr
        assert world.launches("issue view") == 2
        assert world.launches("/pulls/163") == 0
        assert world.cut_short

    def test_pull_request_that_cannot_be_searched_is_a_warning(self, world: World) -> None:
        world.gh({"--head fix/1": 2})
        proc = world.run()
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "WARNING: resolve_pr_context" in proc.stderr
        assert "'gh pr list' did not finish within 1 seconds" in proc.stderr
        assert world.verdict["status"] == "PASS"
        assert world.cut_short


class TestForward:
    ARGS = ("pr", "comment", "163", "--body-file", "-")

    @pytest.mark.parametrize("args", [ARGS, ("issue", "view", "1")], ids=["pr", "issue"])
    def test_limited_in_a_step(self, world: World, args: tuple[str, ...]) -> None:
        world.gh({" ".join(args[:2]): 9})
        proc = world.kaji(*args, stdin="text\n", KAJI_TMP_DIR=str(world.root))
        assert proc.returncode == 3
        assert proc.stdout == ""
        assert f"'gh {args[0]} {args[1]}' did not finish within 1 seconds" in proc.stderr
        assert "the change may already be done" in proc.stderr
        assert world.launches("") == 1
        assert world.cut_short

    def test_waits_for_a_person(self, world: World) -> None:
        world.gh({"pr comment": 1})
        proc = world.kaji(*self.ARGS, stdin="text\n", FAKE_GH_SECONDS="2")
        assert (proc.returncode, proc.stdout, proc.stderr) == (8, "received: text\n", "from gh\n")
        assert world.launches("", "finished by itself") == 1

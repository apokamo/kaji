"""``kaji close`` のテストが共有する、実際の Git repository と ``gh`` の代役（Issue #721）。

``gh`` の代役は、状態を JSON ファイルに持ち、呼び出しをすべて記録する。merge は、ローカルの
bare repository に実際の merge commit を作る。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

from kaji_harness import issue_close
from kaji_harness.cli_main import main
from kaji_harness.close_launcher import LauncherContext
from kaji_harness.commands import close as close_command
from kaji_harness.self_command import KAJI_CLI_BOOTSTRAP
from kaji_harness.watch.constants import CONTRACT_LABELS
from tests.test_review_poll_evidence import _valid_payload_v3

REPO_ROOT = Path(__file__).resolve().parent.parent
ISSUE = "721"
BRANCH = "refactor/721"
WORKTREE = "kaji-refactor-721"
REPO = "owner/name"
PR = 730
RUN_ID = "261225000000"

CONFIG = """\
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
worktree_prefix = "kaji"

[execution]
default_timeout = 1800

[provider]
type = "github"

[provider.github]
repo = "owner/name"
default_branch = "{default_branch}"
git_remote = "{remote}"
"""

_FAKE_GH = r"""
import json, os, subprocess, sys
state_path = os.environ["FAKE_GH_STATE"]
argv = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\n")
if argv[:1] == ["--version"]:
    print("gh version 2.100.0 (2026-12-01)")
    sys.exit(0)
with open(state_path, encoding="utf-8") as f:
    state = json.load(f)
name = " ".join(argv[:2])

def opt(*names):
    values = [argv[i + 1] for i, a in enumerate(argv) if a in names]
    return values[-1] if values else None

def opts(name):
    return [argv[i + 1] for i, a in enumerate(argv) if a == name]

def save():
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)

def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)

def body_arg():
    path = opt("--body-file", "-F")
    if path == "-":
        return sys.stdin.read()
    if path is not None:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    return opt("--body", "-b")

def emit(payload):
    fields = opt("--json")
    keys = fields.split(",")
    pick = lambda item: {k: item[k] for k in keys}
    result = [pick(i) for i in payload] if isinstance(payload, list) else pick(payload)
    expr = opt("-q", "--jq")
    if expr is None:
        print(json.dumps(result))
    elif expr == ".commits[-1].committedDate":
        print(result["commits"][-1]["committedDate"])
    else:
        value = result[expr[1:]]
        print(value if isinstance(value, str) else json.dumps(value))

def git(*args):
    subprocess.run(["git", "-C", state["merger"], *args], check=True, capture_output=True)

def issue(number):
    if number not in state["issues"]:
        fail("GraphQL: Could not resolve to an issue")
    found = state["issues"][number]
    return {"number": int(number), "stateReason": "", **found,
            "labels": [{"name": n} for n in found["labels"]],
            "comments": [{"author": {"login": "u"}, "body": b, "createdAt": "2026-12-25T00:00:00Z"}
                         for b in found["comments"]]}

if any(name == f for f in state["fail"]):
    fail("simulated failure: " + name)
# "<呼び出しの先頭>": それまでに成功させる回数
for prefix, left in state["fail_after"].items():
    if " ".join(argv).startswith(prefix):
        if left == 0:
            fail("simulated failure: " + prefix)
        state["fail_after"][prefix] -= 1
        save()
if name == "issue view":
    emit(issue(argv[2]))
elif name == "issue edit":
    target = state["issues"][argv[2]]
    text = body_arg()
    if text is not None and not state["drop_body_edits"]:
        target["body"] = text
    labels = [n for n in target["labels"] if n not in opts("--remove-label")]
    target["labels"] = labels + [n for n in opts("--add-label") if n not in labels]
    save()
elif name == "issue comment":
    state["issues"][argv[2]]["comments"].append(body_arg())
    save()
    print("https://github.com/owner/name/issues/%s#issuecomment-1" % argv[2])
elif name == "issue close":
    state["issues"][argv[2]]["state"] = "CLOSED"
    save()
elif name == "issue list":
    emit([issue(n) for n, i in state["issues"].items() if i["state"] == "OPEN"])
elif name == "issue create":
    number = str(state["next_issue"])
    state["next_issue"] += 1
    state["issues"][number] = {"title": opt("--title"), "body": body_arg(), "state": "OPEN",
                               "labels": [], "comments": []}
    for other, changes in state["on_create"].items():
        state["issues"][other].update(changes)
    save()
    print("https://github.com/owner/name/issues/" + number)
elif name == "label list":
    print(json.dumps([{"name": n, "description": "", "color": ""} for n in state["labels"]]))
elif name == "pr view":
    if state["lag"]:
        state["lag"] -= 1
        save()
        shown = [{**p, "state": "OPEN"} for p in state["prs"]]
    else:
        shown = state["prs"]
    found = [p for p in shown if str(p["number"]) == argv[2]]
    if not found:
        fail("no pull requests found")
    emit(found[0])
elif name == "pr list":
    wanted = opt("--state").upper()
    emit([p for p in state["prs"]
          if p["headRefName"] == opt("--head") and wanted in ("ALL", p["state"])])
elif name == "pr merge":
    pr = [p for p in state["prs"] if str(p["number"]) == argv[2]][0]
    mode = state["merge"]
    expected = opt("--match-head-commit")
    if mode == "reject" or (expected is not None and expected != pr["headRefOid"]):
        fail("GraphQL: Head branch was modified. Review and try the merge again.")
    if mode == "queue":
        print("will be added to the merge queue")
        sys.exit(0)
    if pr["state"] == "OPEN":
        git("fetch", "-q", "origin")
        git("checkout", "-q", "-B", state["default"], "origin/" + state["default"])
        git("merge", "-q", "--no-ff", "-m", "merge", pr["headRefOid"])
        git("push", "-q", "origin", "HEAD:refs/heads/" + state["default"])
        pr["state"] = "MERGED"
        if mode == "lag":
            state["lag"] = 2
        save()
    if mode == "lost":
        fail("error connecting to api.github.com")
elif argv[0] == "api" and "/issues?state=open&" in argv[-1]:
    # REST は PR も Issue として返す。page_size 件ごとに page を分ける
    rows = [{"number": int(n), "title": i["title"], "body": i["body"], "state": "open", "labels": []}
            for n, i in state["issues"].items() if i["state"] == "OPEN"]
    rows = [{**r, "pull_request": {}} for r in state["pr_rows"]] + rows
    size = state["page_size"]
    print(json.dumps([rows[i:i + size] for i in range(0, len(rows), size)] or [[]]))
elif argv[0] == "api" and "/comments" in argv[-1]:
    number = argv[-1].split("/issues/")[1].split("/")[0]
    print(json.dumps([[{"body": b, "created_at": "2026-12-25T00:00:00Z", "user": {"login": "u"}}
                       for b in state["issues"][number]["comments"]]]))
else:
    fail("unexpected gh call: " + " ".join(argv))
"""


def git_env() -> dict[str, str]:
    """実 repository・実行中の attempt の設定を受け継がない環境変数を返す。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "KAJI_"))}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "kaji-test"
        env[f"GIT_{role}_EMAIL"] = "kaji-test@example.com"
    return env


def git(cwd: Path, *args: str) -> str:
    """Git を実行し、標準出力を返す。失敗したら例外にする。"""
    proc = subprocess.run(
        ["git", *args], cwd=cwd, env=git_env(), capture_output=True, text=True, check=True
    )
    return proc.stdout.strip()


@dataclass(frozen=True)
class Checkouts:
    """1 つの repository の main checkout と feature worktree。"""

    root: Path
    main: Path
    feature: Path
    git_dir: Path


def make_checkouts(
    root: Path,
    *,
    main_name: str = "main",
    default_branch: str = "main",
    bare: bool = True,
    remote: str = "origin",
    files: Mapping[str, str] | None = None,
    prepare: Callable[[Path], None] | None = None,
) -> Checkouts:
    """remote・main checkout・feature worktree を作る。

    Args:
        root: 置き場所。
        main_name: main checkout のディレクトリ名。
        default_branch: default branch 名。
        bare: ``.bare`` と linked worktree の構成にするか。``False`` なら通常の clone。
        remote: remote 名。
        files: 最初の commit に入れるファイル。
        prepare: 最初の commit の前に seed を編集する関数。
    """
    seed = root / "seed"
    seed.mkdir(parents=True)
    git(seed, "init", "-q", "-b", default_branch)
    for name, text in {"README.md": "seed\n", **(files or {})}.items():
        (seed / name).parent.mkdir(parents=True, exist_ok=True)
        (seed / name).write_text(text, encoding="utf-8")
    if prepare is not None:
        prepare(seed)
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "init")
    git(root, "clone", "-q", "--bare", str(seed), "remote.git")
    main, feature = root / main_name, root / WORKTREE
    if bare:
        git_dir = root / ".bare"
        git(root, "clone", "-q", "--bare", "-o", remote, "remote.git", str(git_dir))
        git(git_dir, "config", f"remote.{remote}.fetch", f"+refs/heads/*:refs/remotes/{remote}/*")
        git(git_dir, "worktree", "add", "-q", str(main), default_branch)
    else:
        git(root, "clone", "-q", "-o", remote, "remote.git", str(main))
        git_dir = main / ".git"
    git(main, "worktree", "add", "-q", "-b", BRANCH, str(feature))
    return Checkouts(root=root, main=main.resolve(), feature=feature, git_dir=git_dir)


def note(*, pr: int | None = PR, extra: str = "") -> str:
    """Issue 本文を NOTE 付きで返す。"""
    pr_line = "" if pr is None else f"> **PR**: gh:{pr}\n"
    return (
        f"> [!NOTE]\n> **Worktree**: `../{WORKTREE}`\n> **Branch**: `{BRANCH}`\n{pr_line}"
        f"\n## 概要\n\n本文\n{extra}"
    )


@dataclass(frozen=True)
class Result:
    """``kaji`` 1 回の結果。"""

    code: int
    stdout: str
    stderr: str

    @property
    def report(self) -> dict[str, Any]:
        """標準出力の JSON 1 行。"""
        lines = self.stdout.splitlines()
        assert len(lines) == 1, (self.stdout, self.stderr)
        loaded: dict[str, Any] = json.loads(lines[0])
        return loaded

    @property
    def results(self) -> dict[str, str]:
        """報告の ``results``。"""
        found: dict[str, str] = self.report["results"]
        return found


@dataclass
class World:
    """close の対象になる repository と GitHub の状態。

    Attributes:
        repo: Git の checkout。
        env: ``gh`` の代役を PATH の先頭に持つ環境変数。
        import_root: ``kaji_harness`` を読み込む場所。
    """

    repo: Checkouts
    env: dict[str, str]
    state_path: Path
    log_path: Path
    import_root: Path = REPO_ROOT
    remote: str = "origin"
    default_branch: str = "main"

    @property
    def main(self) -> Path:
        return self.repo.main

    @property
    def feature(self) -> Path:
        return self.repo.feature

    @property
    def tmp(self) -> Path:
        """Issue の一時作業ディレクトリ。"""
        return self.main / "tmp" / "kaji" / ISSUE

    @property
    def state(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.state_path.read_text(encoding="utf-8"))
        return loaded

    def update(self, **changes: Any) -> None:
        """GitHub の状態を書き換える。"""
        self.state_path.write_text(json.dumps({**self.state, **changes}), encoding="utf-8")

    def update_issue(self, number: str = ISSUE, **changes: Any) -> None:
        """Issue 1 件の状態を書き換える。"""
        issues = self.state["issues"]
        issues[number] = {**issues.get(number, _issue()), **changes}
        self.update(issues=issues)

    def issue(self, number: str = ISSUE) -> dict[str, Any]:
        found: dict[str, Any] = self.state["issues"][number]
        return found

    def pr(self, number: int = PR, **changes: Any) -> dict[str, Any]:
        """PR 1 件を追加または書き換えて返す。"""
        prs = {p["number"]: p for p in self.state["prs"]}
        base = prs.get(number) or {
            "number": number,
            "url": f"https://github.com/{REPO}/pull/{number}",
            "state": "OPEN",
            "headRefName": BRANCH,
            "headRefOid": self.head(),
            "isCrossRepository": False,
            "commits": [{"committedDate": "2026-12-25T00:00:00Z"}],
        }
        prs[number] = {**base, **changes}
        self.update(prs=list(prs.values()))
        found: dict[str, Any] = prs[number]
        return found

    def head(self) -> str:
        """remote の feature branch の head。branch がなければ remote の main の head。"""
        refs = git(
            self.repo.root / "remote.git", "for-each-ref", "--format=%(refname) %(objectname)"
        )
        table = dict(line.split(" ") for line in refs.splitlines())
        return table.get(f"refs/heads/{BRANCH}", table[f"refs/heads/{self.default_branch}"])

    def remote_branches(self) -> set[str]:
        out = git(
            self.repo.root / "remote.git", "for-each-ref", "--format=%(refname:short)", "refs/heads"
        )
        return set(out.split())

    def local_branches(self) -> set[str]:
        out = git(self.main, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        return set(out.split())

    def gh_calls(self, *prefix: str) -> list[list[str]]:
        """記録した ``gh`` の呼び出しのうち、``prefix`` で始まるものを返す。"""
        if not self.log_path.exists():
            return []
        calls = [json.loads(line) for line in self.log_path.read_text("utf-8").splitlines()]
        return [call for call in calls if call[: len(prefix)] == list(prefix)]

    def writes(self) -> list[str]:
        """GitHub を変更した呼び出しを、順に ``<対象> <操作>`` で返す。"""
        changing = {"merge", "close", "edit", "comment", "create"}
        return [" ".join(call[:2]) for call in self.gh_calls() if set(call[1:2]) & changing]

    # --- 起動 ---

    def kaji(
        self,
        *args: str,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        launcher: Path | None = None,
        stdin: str | None = None,
    ) -> Result:
        """``kaji`` を別 process で起動する。``launcher`` があれば、そのスクリプトから起動する。"""
        prefix = (
            [sys.executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, str(self.import_root)]
            if launcher is None
            else [str(launcher)]
        )
        proc = subprocess.run(
            [*prefix, *args],
            cwd=cwd or self.main,
            env={**self.env, **(env or {})},
            input=stdin,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        return Result(proc.returncode, proc.stdout, proc.stderr)

    def call(
        self,
        *args: str,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        launcher: Path | None = None,
    ) -> Result:
        """``kaji`` を同じ process で呼ぶ。``launcher`` は、起動スクリプトから呼ばれた状態にする。"""
        context = None if launcher is None else LauncherContext(launcher, self.main)
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, {**self.env, **(env or {})}, clear=True),
            patch.object(close_command, "current_launcher", return_value=context),
            patch.object(issue_close, "_MERGED_CHECK_INTERVAL", 0),
            contextlib.chdir(cwd or (self.main if launcher is None else launcher.parent)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            try:
                code = main(list(args))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        return Result(code, out.getvalue(), err.getvalue())

    # --- harness の run ---

    def verdict_path(self, step: str = "close") -> Path:
        run = self.main / ".kaji-artifacts" / ISSUE / "runs" / RUN_ID
        return run / "steps" / step / "attempt-001" / "verdict.yaml"

    def review_poll(self, status: str = "PASS", **evidence: Any) -> dict[str, Any]:
        """``review-poll`` の判定と、現在の PR に合う承認証跡を作り、証跡を返す。"""
        path = self.verdict_path("review-poll")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"status: {status}\nreason: r\nevidence: e\nsuggestion: s\n", encoding="utf-8"
        )
        payload = approval_evidence(self.pr(), **evidence)
        (path.parent / "review-poll-evidence.json").write_text(json.dumps(payload), "utf-8")
        return payload


def approval_evidence(pr: Mapping[str, Any], **overrides: Any) -> dict[str, Any]:
    """PR の現在の head を承認した v3 の証跡を返す。"""
    old = _valid_payload_v3()
    text = json.dumps(old)
    text = text.replace(old["reviewed_head"]["sha"], pr["headRefOid"])
    payload: dict[str, Any] = json.loads(text)
    owner, name = REPO.split("/")
    payload["repository"] = {"owner": owner, "name": name}
    payload["pull_request"] = {"number": pr["number"], "url": pr["url"]}
    payload["approval"]["reaction"]["api_path"] = f"repos/{REPO}/issues/{pr['number']}/reactions"
    return {**payload, **overrides}


def make_breaking_world(root: Path) -> World:
    """main の更新で、``kaji`` が import できず、設定も読めなくなる状態を作る。

    ``kaji`` は、開発時と同じく main checkout の ``kaji_harness`` から動く。
    """

    def copy_harness(seed: Path) -> None:
        shutil.copytree(
            REPO_ROOT / "kaji_harness",
            seed / "kaji_harness",
            ignore=shutil.ignore_patterns("__pycache__"),
        )

    world = make_world(
        root,
        prepare=copy_harness,
        feature_files={
            "kaji_harness/__init__.py": "raise RuntimeError('broken by the update')\n",
            ".kaji/config.toml": "[watch]\n[schema]\nversion = 99\n",
        },
    )
    world.import_root = world.main
    return world


def _issue(**changes: Any) -> dict[str, Any]:
    return {"title": "t", "body": "", "state": "OPEN", "labels": [], "comments": [], **changes}


def make_world(
    root: Path,
    *,
    watch: bool = True,
    language: str = "en",
    feature_files: Mapping[str, str] | None = None,
    **checkouts: Any,
) -> World:
    """merge できる PR を 1 つ持つ状態を作る。

    Args:
        root: git の外の空のディレクトリ。
        watch: 設定で ``[watch]`` を宣言するか。
        language: 設定の ``[output] language``。
        feature_files: feature branch の commit で置き換えるファイル。
        checkouts: ``make_checkouts()`` の引数。
    """
    remote = checkouts.get("remote", "origin")
    default = checkouts.get("default_branch", "main")
    config = CONFIG.format(default_branch=default, remote=remote) + ("\n[watch]\n" if watch else "")
    config += f'\n[output]\nlanguage = "{language}"\n'
    files = {
        ".kaji/config.toml": config,
        ".gitignore": "/tmp/\n/.kaji-artifacts/\n__pycache__/\n/.kaji/config.local.toml\n",
        **checkouts.pop("files", {}),
    }
    repo = make_checkouts(root, files=files, **checkouts)
    for name, text in {"feature.txt": "feature\n", **(feature_files or {})}.items():
        (repo.feature / name).parent.mkdir(parents=True, exist_ok=True)
        (repo.feature / name).write_text(text, encoding="utf-8")
    git(repo.feature, "add", "-A")
    git(repo.feature, "commit", "-q", "-m", "feature")
    git(repo.feature, "push", "-q", remote, BRANCH)
    git(root, "clone", "-q", "remote.git", "merger")

    bin_dir = root / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(f"#!{sys.executable} -S\n{_FAKE_GH}", encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    state_path, log_path = root / "gh-state.json", root / "gh-log.jsonl"
    state = {
        "issues": {ISSUE: _issue(title="題名", body=note(), labels=["state:running"])},
        "prs": [],
        "labels": list(CONTRACT_LABELS),
        "next_issue": 731,
        "merger": str(root / "merger"),
        "default": default,
        "merge": "ok",
        "lag": 0,
        "fail": [],
        "fail_after": {},
        "drop_body_edits": False,
        "on_create": {},
        "pr_rows": [],
        "page_size": 100,
    }
    state_path.write_text(json.dumps(state), encoding="utf-8")
    env = {
        **git_env(),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_STATE": str(state_path),
        "FAKE_GH_LOG": str(log_path),
    }
    world = World(repo, env, state_path, log_path, remote=remote, default_branch=default)
    world.pr()
    return world

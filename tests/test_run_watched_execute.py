"""Medium tests: ``run_watched plan`` / ``execute`` (Issue #543 A2・A3・M3・M7・M8).

tmp の git repo（bare の remote 付き）で git は実物を使い、GitHub provider と Herdr は fake。
"""

from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from kaji_harness.errors import WatchPreconditionError
from kaji_harness.profiles import parse_profiles
from kaji_harness.providers import Issue, Label
from kaji_harness.scripts import run_watched
from kaji_harness.scripts.run_watched import (
    ExecuteDeps,
    Git,
    PlanDeps,
    RunWatchedError,
    TabReceipt,
    load_draft,
    run_execute,
    run_plan,
    save_draft,
)
from kaji_harness.self_command import SelfCommandError, kaji_command_prefix
from kaji_harness.series.models import SeriesConfig, SeriesMember
from kaji_harness.series.state import SeriesState
from kaji_harness.watch.herdr import TabRef
from kaji_harness.watch.store import WatchStore
from tests.self_command_helpers import kaji_tail

pytestmark = pytest.mark.medium

NOW = datetime(2026, 11, 15, 3, 1, tzinfo=UTC)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


# ---------------------------------------------------------------------------
# fakes
# ---------------------------------------------------------------------------


@dataclass
class FakeIssue:
    state: str = "open"
    labels: set[str] = field(default_factory=set)


class FakeProvider:
    def __init__(self, issues: dict[int, FakeIssue]) -> None:
        self.issues = issues
        self.add_calls: list[tuple[str, list[str]]] = []
        self.fail_after_edit = False
        self.pr_branches: set[str] = set()
        self.worktree_dirs: dict[int, str] = {}

    def view_issue(self, issue_id: str) -> Issue:
        data = self.issues[int(issue_id)]
        return Issue(
            id=issue_id,
            title="t",
            body="",
            state=data.state,
            labels=[Label(name=n) for n in sorted(data.labels)],
        )

    def edit_issue(
        self,
        issue_id: str,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> Issue:
        self.add_calls.append((issue_id, list(add_labels or [])))
        self.issues[int(issue_id)].labels.update(add_labels or [])
        if self.fail_after_edit:
            self.fail_after_edit = False
            raise RuntimeError("injected: after label")
        return self.view_issue(issue_id)

    def resolve_issue_context(self, issue_id: str) -> Any:
        @dataclass
        class _Ctx:
            branch_prefix: str = "feat"
            worktree_dir: str = ""

        return _Ctx(worktree_dir=self.worktree_dirs.get(int(issue_id), ""))

    def has_open_pull_request(self, branch_name: str) -> bool:
        return branch_name in self.pr_branches


class FakeHerdr:
    def __init__(self) -> None:
        self.tabs: list[TabRef] = []
        self.created: list[str] = []
        #: create_tab が受け取った作り先 workspace（#627）
        self.workspaces: list[str] = []
        self.runs: list[tuple[str, str]] = []
        self.fail_after_create = False
        self.fail_after_run = False

    def list_tabs(self) -> list[TabRef]:
        return list(self.tabs)

    def create_tab(self, label: str, cwd: Path, workspace: str) -> tuple[str, str]:
        n = len(self.created) + 1
        self.created.append(label)
        self.workspaces.append(workspace)
        self.tabs.append(
            TabRef(tab_id=f"t_{n}", pane_id=f"p_{n}", label=label, workspace_id=workspace)
        )
        if self.fail_after_create:
            self.fail_after_create = False
            raise RuntimeError("injected: after tab create")
        return f"t_{n}", f"p_{n}"

    def run_in_pane(self, pane_id: str, command: str) -> None:
        self.runs.append((pane_id, command))
        if self.fail_after_run:
            self.fail_after_run = False
            raise RuntimeError("injected: after pane run")

    def close_tab(self, tab_id: str) -> None:
        self.tabs = [t for t in self.tabs if t.tab_id != tab_id]

    def pane_foreground(self, pane_id: str) -> tuple[str, list[str]]:
        commands = [cmd for pane, cmd in self.runs if pane == pane_id]
        return ("active", commands) if commands else ("shell_only", [])

    def owned_agent_status(self, pane_id: str, origin_pane: str, run_id: str) -> str | None:
        return "unknown"


@dataclass
class Env:
    repo: Path
    remote: Path
    artifacts: Path
    provider: FakeProvider
    herdr: FakeHerdr
    validate_rc: int = 0
    watch_calls: int = 0
    preflight_error: Exception | None = None
    commands: list[list[str]] = field(default_factory=list)
    #: 起動先の workspace（[execution] herdr_workspace から解決した ID。#705）
    workspace: str | None = "wA"

    def deps(self) -> ExecuteDeps:
        def _preflight() -> None:
            if self.preflight_error is not None:
                raise self.preflight_error

        def _watch() -> str:
            self.watch_calls += 1
            return "watch started (pane p_w)"

        def _run_command(argv: list[str]) -> int:
            self.commands.append(argv)
            return self.validate_rc

        return ExecuteDeps(
            preflight=_preflight,
            provider=self.provider,
            herdr=self.herdr,
            artifacts_dir=self.artifacts,
            repo_root=self.repo,
            git_remote="origin",
            default_branch="main",
            run_command=_run_command,
            watch_start=_watch,
            kaji_prefix=kaji_command_prefix(),
            herdr_workspace=self.workspace,
        )

    def plan(self) -> str:
        code, document = run_plan(
            PlanDeps(provider=self.provider, artifacts_dir=self.artifacts, repo_root=self.repo),
            [101, 102],
            workflow="dev",
            member_workflows={},
            chosen_by_skill=False,
            order_ambiguous=False,
            now=NOW,
        )
        assert code == 0, document
        return str(document["draft_id"])

    def remote_log(self) -> list[str]:
        return _git(self.remote, "log", "--format=%s", "main").splitlines()

    def remote_head(self) -> str:
        return _git(self.remote, "rev-parse", "main")


@pytest.fixture
def env(tmp_path: Path) -> Env:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@example.invalid")
    wf = repo / ".kaji" / "wf" / "official"
    wf.mkdir(parents=True)
    (wf / "dev.yaml").write_text("name: dev\n", encoding="utf-8")
    (wf / "docs.yaml").write_text("name: docs\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "origin", "main")
    provider = FakeProvider({101: FakeIssue(), 102: FakeIssue()})
    return Env(repo, remote, tmp_path / "artifacts", provider, FakeHerdr())


def _yaml(env: Env, draft_id: str) -> Path:
    return env.repo / load_draft(env.artifacts, draft_id).yaml_path


def _assert_converged(env: Env, draft_id: str) -> None:
    assert env.remote_log() == [
        "chore(series): add rw-101-102-2611150301 for #101, #102",
        "init",
    ]
    parent, head = _git(env.remote, "rev-parse", "main~1"), env.remote_head()
    diff = _git(env.remote, "diff-tree", "--no-commit-id", "-r", "--name-status", parent, head)
    assert diff == f"A\t{load_draft(env.artifacts, draft_id).yaml_path}"
    assert _git(env.repo, "rev-parse", "HEAD") == head
    for issue in (101, 102):
        assert "state:planned" in env.provider.issues[issue].labels
    assert [issue for issue, labels in env.provider.add_calls if labels] == ["101", "102"]
    assert env.herdr.created == ["kaji-series-rw-101-102-2611150301"]
    assert len(env.herdr.runs) == 1
    # 先頭は動いている Python の絶対パス、サブコマンド以降は修正前と同じ（Issue #590）
    line = shlex.split(env.herdr.runs[0][1])
    assert Path(line[0]).is_absolute()
    assert kaji_tail(line) == ["run-series", load_draft(env.artifacts, draft_id).yaml_path]


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


def test_plan_saves_draft_and_reports_exclusions(env: Env) -> None:
    env.provider.issues[103] = FakeIssue(labels={"state:hold"})
    env.provider.issues[104] = FakeIssue(labels={"wf:docs"})
    env.provider.pr_branches.add("feat/105")
    env.provider.issues[105] = FakeIssue()
    code, document = run_plan(
        PlanDeps(provider=env.provider, artifacts_dir=env.artifacts, repo_root=env.repo),
        [101, 103, 104, 105],
        workflow="dev",
        member_workflows={},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0
    assert document["members"] == [
        {
            "issue": 101,
            "workflow": ".kaji/wf/official/dev.yaml",
            "profile": None,
            "continues": None,
            "effective_profile": None,
            "profile_origin": "config",
        }
    ]
    assert {(e["issue"], e["reason"]) for e in document["excluded"]} == {
        (103, "state_label"),
        (104, "workflow_mismatch"),
        (105, "worktree_or_pr"),
    }
    assert document["approval_required"] is True
    draft = load_draft(env.artifacts, document["draft_id"])
    assert draft.series_id == "rw-101-101-2611150301"
    assert draft.yaml_path == ".kaji/series/rw-101-101-2611150301.yaml"
    assert env.provider.add_calls == []


def test_plan_excludes_worktree_without_run_artifact(env: Env, tmp_path: Path) -> None:
    """run artifact も PR も無い worktree（手動の kaji-issue-start 等）も除外する（PR #576 review）。"""
    worktree = tmp_path / "kaji-feat-106"
    worktree.mkdir()
    env.provider.issues[106] = FakeIssue()
    env.provider.worktree_dirs[106] = str(worktree)
    env.provider.worktree_dirs[101] = str(tmp_path / "missing")
    code, document = run_plan(
        PlanDeps(provider=env.provider, artifacts_dir=env.artifacts, repo_root=env.repo),
        [101, 106],
        workflow="dev",
        member_workflows={},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0
    assert document["members"] == [
        {
            "issue": 101,
            "workflow": ".kaji/wf/official/dev.yaml",
            "profile": None,
            "continues": None,
            "effective_profile": None,
            "profile_origin": "config",
        }
    ]
    assert document["excluded"] == [{"issue": 106, "reason": "worktree_or_pr"}]


def test_plan_needs_selection_without_workflow(env: Env) -> None:
    env.provider.issues[102].labels.add("wf:docs")
    code, document = run_plan(
        PlanDeps(provider=env.provider, artifacts_dir=env.artifacts, repo_root=env.repo),
        [101, 102],
        workflow=None,
        member_workflows={},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0
    assert document["needs_selection"] == [101]
    assert document["draft_id"] is None
    assert not (env.artifacts / "_watch" / "run-watched").exists()


def test_plan_exits_2_when_no_member(env: Env) -> None:
    env.provider.issues[101].state = "CLOSED"
    env.provider.issues[102].labels.add("state:done")
    code, document = run_plan(
        PlanDeps(provider=env.provider, artifacts_dir=env.artifacts, repo_root=env.repo),
        [101, 102],
        workflow="dev",
        member_workflows={},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 2
    assert document["draft_id"] is None


_PROFILES = parse_profiles(
    {
        name: {"tiers": {"create-strong": {"agent": "claude", "model": "opus", "effort": "high"}}}
        for name in ("default", "claude-only", "thorough")
    }
)


def _profile_deps(env: Env) -> PlanDeps:
    return PlanDeps(
        provider=env.provider,
        artifacts_dir=env.artifacts,
        repo_root=env.repo,
        profiles=_PROFILES,
        configured_profile="claude-only",
        configured_source="config.local",
    )


def test_plan_takes_a_profile_per_issue(env: Env) -> None:
    """Issue #638 OB 3: ``dev:thorough`` was resolved as a workflow name."""
    code, document = run_plan(
        _profile_deps(env),
        [101, 102],
        workflow=None,
        member_workflows={101: "dev", 102: "dev:thorough"},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0, document
    assert document["members"] == [
        {
            "issue": 101,
            "workflow": ".kaji/wf/official/dev.yaml",
            "profile": None,
            "continues": None,
            "effective_profile": "claude-only",
            "profile_origin": "config",
        },
        {
            "issue": 102,
            "workflow": ".kaji/wf/official/dev.yaml",
            "profile": "thorough",
            "continues": None,
            "effective_profile": "thorough",
            "profile_origin": "specified",
        },
    ]
    draft = load_draft(env.artifacts, document["draft_id"])
    assert [member.profile for member in draft.members] == [None, "thorough"]
    content = yaml.safe_load(run_watched._yaml_content(draft))
    assert content["members"] == [
        {"issue": 101, "workflow": ".kaji/wf/official/dev.yaml"},
        {"issue": 102, "workflow": ".kaji/wf/official/dev.yaml", "profile": "thorough"},
    ]


def test_plan_workflow_option_takes_a_profile_for_every_member(env: Env) -> None:
    code, document = run_plan(
        _profile_deps(env),
        [101, 102],
        workflow="dev:thorough",
        member_workflows={102: "dev"},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0, document
    assert [(m["profile"], m["profile_origin"]) for m in document["members"]] == [
        ("thorough", "specified"),
        (None, "config"),
    ]


def test_plan_rejects_an_undefined_profile_without_a_draft(env: Env) -> None:
    code, document = run_plan(
        _profile_deps(env),
        [101, 102],
        workflow="dev",
        member_workflows={102: "dev:nope"},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 2
    assert "#102" in document["error"]
    assert "nope" in document["error"]
    assert document["draft_id"] is None
    assert not (env.artifacts / "_watch" / "run-watched").exists()


def test_plan_rejects_a_malformed_profile_spec(env: Env) -> None:
    with pytest.raises(ValueError, match="dev:Bad"):
        run_plan(
            _profile_deps(env),
            [101],
            workflow=None,
            member_workflows={101: "dev:Bad"},
            chosen_by_skill=False,
            order_ambiguous=False,
            now=NOW,
        )


def test_draft_without_member_profiles_still_loads(env: Env) -> None:
    draft_id = env.plan()
    path = env.artifacts / "_watch" / "run-watched" / f"{draft_id}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    for member in payload["members"]:
        del member["profile"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert [member.profile for member in load_draft(env.artifacts, draft_id).members] == [
        None,
        None,
    ]


# ---------------------------------------------------------------------------
# execute
# ---------------------------------------------------------------------------


def test_execute_happy_path_and_idempotent_rerun(env: Env) -> None:
    draft_id = env.plan()
    result = run_execute(env.deps(), draft_id)
    assert result["series_id"] == "rw-101-102-2611150301"
    assert result["commit"] == env.remote_head()
    assert result["series_pane"] == "p_1"
    assert result["watch"] == "watch started (pane p_w)"
    _assert_converged(env, draft_id)

    again = run_execute(env.deps(), draft_id)
    assert again["commit"] == result["commit"]
    _assert_converged(env, draft_id)
    assert env.watch_calls == 2


def test_commit_receipt_is_recovered_after_crash_before_result(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = env.plan()
    original = Git.out

    def crash_after_commit(self: Git, *args: str) -> str:
        out = original(self, *args)
        if args[0] == "commit":
            raise RuntimeError("injected: after commit, before result")
        return out

    monkeypatch.setattr(Git, "out", crash_after_commit)
    with pytest.raises(RuntimeError, match="after commit"):
        run_execute(env.deps(), draft_id)
    monkeypatch.setattr(Git, "out", original)
    receipts = load_draft(env.artifacts, draft_id).receipts
    assert receipts.commit_intent is not None and receipts.commit is None
    assert env.remote_log() == ["init"]

    run_execute(env.deps(), draft_id)
    _assert_converged(env, draft_id)
    assert load_draft(env.artifacts, draft_id).receipts.commit is not None


def test_commit_is_retried_once_after_crash_between_intent_and_commit(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = env.plan()
    original = Git.out

    def crash_before_add(self: Git, *args: str) -> str:
        if args[0] == "add":
            raise RuntimeError("injected: after intent, before commit")
        return original(self, *args)

    monkeypatch.setattr(Git, "out", crash_before_add)
    with pytest.raises(RuntimeError, match="before commit"):
        run_execute(env.deps(), draft_id)
    monkeypatch.setattr(Git, "out", original)
    assert load_draft(env.artifacts, draft_id).receipts.commit_intent is not None

    run_execute(env.deps(), draft_id)
    _assert_converged(env, draft_id)


def _crash_after_intent(env: Env, monkeypatch: pytest.MonkeyPatch, draft_id: str) -> None:
    original = Git.out

    def crash_before_add(self: Git, *args: str) -> str:
        if args[0] == "add":
            raise RuntimeError("injected")
        return original(self, *args)

    monkeypatch.setattr(Git, "out", crash_before_add)
    with pytest.raises(RuntimeError):
        run_execute(env.deps(), draft_id)
    monkeypatch.setattr(Git, "out", original)


@pytest.mark.parametrize("variant", ["unrelated", "extra_file", "other_blob", "other_message"])
def test_foreign_head_commit_is_rejected_and_not_pushed(
    env: Env, monkeypatch: pytest.MonkeyPatch, variant: str
) -> None:
    draft_id = env.plan()
    _crash_after_intent(env, monkeypatch, draft_id)
    yaml_path = load_draft(env.artifacts, draft_id).yaml_path
    message = "chore(series): add rw-101-102-2611150301 for #101, #102"
    if variant == "unrelated":
        (env.repo / "other.txt").write_text("x\n", encoding="utf-8")
        _git(env.repo, "add", "other.txt")
    elif variant == "extra_file":
        (env.repo / "other.txt").write_text("x\n", encoding="utf-8")
        _git(env.repo, "add", "other.txt", yaml_path)
    elif variant == "other_blob":
        (env.repo / yaml_path).write_text("id: changed\n", encoding="utf-8")
        _git(env.repo, "add", yaml_path)
    else:
        _git(env.repo, "add", yaml_path)
        message = "chore: something else"
    _git(env.repo, "commit", "-m", message)
    local_head = _git(env.repo, "rev-parse", "HEAD")

    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert env.remote_log() == ["init"]
    assert _git(env.repo, "rev-parse", "HEAD") == local_head
    assert env.provider.add_calls == []
    assert env.herdr.created == []


@pytest.mark.parametrize("stage", ["yaml", "push", "label", "tab", "pane_run"])
def test_interrupted_stage_resumes_without_duplicates(
    env: Env, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    draft_id = env.plan()
    if stage == "yaml":
        original_gen = run_watched.generate_series_yaml

        def crash_after_yaml(*args: Any, **kwargs: Any) -> Path:
            original_gen(*args, **kwargs)
            raise RuntimeError("injected: after yaml")

        monkeypatch.setattr(run_watched, "generate_series_yaml", crash_after_yaml)
    elif stage == "push":
        original_run = Git.run

        def crash_after_push(self: Git, *args: str, check: bool = True) -> Any:
            result = original_run(self, *args, check=check)
            if args[0] == "push":
                raise RuntimeError("injected: after push")
            return result

        monkeypatch.setattr(Git, "run", crash_after_push)
    elif stage == "label":
        env.provider.fail_after_edit = True
    elif stage == "tab":
        env.herdr.fail_after_create = True
    else:
        env.herdr.fail_after_run = True

    with pytest.raises(RuntimeError, match="injected"):
        run_execute(env.deps(), draft_id)
    monkeypatch.undo()

    run_execute(env.deps(), draft_id)
    _assert_converged(env, draft_id)


def test_push_failure_retries_push_when_remote_unchanged(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = env.plan()
    original_run = Git.run

    def failing_push(self: Git, *args: str, check: bool = True) -> Any:
        if args[0] == "push":
            return subprocess.CompletedProcess(args, 1, "", "rejected")
        return original_run(self, *args, check=check)

    monkeypatch.setattr(Git, "run", failing_push)
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 3
    monkeypatch.undo()
    assert env.remote_log() == ["init"]

    run_execute(env.deps(), draft_id)
    _assert_converged(env, draft_id)


def test_push_stops_with_exit_3_when_remote_moved(
    env: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    draft_id = env.plan()
    original_run = Git.run

    def failing_push(self: Git, *args: str, check: bool = True) -> Any:
        if args[0] == "push":
            return subprocess.CompletedProcess(args, 1, "", "rejected")
        return original_run(self, *args, check=check)

    monkeypatch.setattr(Git, "run", failing_push)
    with pytest.raises(RunWatchedError):
        run_execute(env.deps(), draft_id)
    monkeypatch.undo()

    other = tmp_path / "other"
    _git(tmp_path, "clone", str(env.remote), str(other))
    _git(other, "config", "user.name", "o")
    _git(other, "config", "user.email", "o@example.invalid")
    (other / "x.txt").write_text("x\n", encoding="utf-8")
    _git(other, "add", "x.txt")
    _git(other, "commit", "-m", "someone else")
    _git(other, "push", "origin", "main")
    moved = env.remote_head()

    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 3
    assert env.remote_head() == moved
    assert env.provider.add_calls == []


@pytest.mark.parametrize("change", ["closed", "hold", "wf_added", "wf_switched"])
def test_recheck_stops_before_side_effects_on_external_change(env: Env, change: str) -> None:
    if change == "wf_switched":
        env.provider.issues[102].labels.add("wf:dev")
    draft_id = env.plan()
    if change == "closed":
        env.provider.issues[102].state = "CLOSED"
    elif change == "hold":
        env.provider.issues[102].labels.add("state:hold")
    elif change == "wf_added":
        # plan --workflow dev の後に wf:docs が付いた: 古い workflow で起動しない
        env.provider.issues[101].labels.add("wf:docs")
    else:
        env.provider.issues[102].labels.discard("wf:dev")
        env.provider.issues[102].labels.add("wf:docs")
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert not _yaml(env, draft_id).exists()
    assert env.remote_log() == ["init"]
    assert env.provider.add_calls == []


def test_recheck_between_stages_stops_before_labels(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = env.plan()
    original_push = run_watched._Executor.push

    def push_then_hold(self: Any, sha: str) -> None:
        original_push(self, sha)
        env.provider.issues[101].labels.add("state:hold")

    monkeypatch.setattr(run_watched._Executor, "push", push_then_hold)
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert env.provider.add_calls == []
    assert env.herdr.created == []


def test_recheck_between_stages_detects_wf_label_change(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = env.plan()
    original_push = run_watched._Executor.push

    def push_then_relabel(self: Any, sha: str) -> None:
        original_push(self, sha)
        env.provider.issues[101].labels.add("wf:docs")

    monkeypatch.setattr(run_watched._Executor, "push", push_then_relabel)
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert "wf" in str(exc.value)
    assert env.provider.add_calls == []
    assert env.herdr.created == []


def test_rerun_reuses_own_tab_when_pane_list_lacks_pane(env: Env) -> None:
    # Herdr の一覧から pane を解決できなくても、自分の receipt でタブを再利用する
    draft_id = env.plan()
    env.herdr.fail_after_create = True
    with pytest.raises(RuntimeError, match="after tab create"):
        run_execute(env.deps(), draft_id)
    # 応答を失ったので receipt はない。タブは pane 不明で残る → 人手の解決（exit 3）
    env.herdr.tabs = [TabRef(t.tab_id, None, t.label, t.workspace_id) for t in env.herdr.tabs]
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 3
    assert env.herdr.created == ["kaji-series-rw-101-102-2611150301"]
    assert env.herdr.runs == []


def test_rerun_after_pane_run_failure_uses_receipt_pane(env: Env) -> None:
    draft_id = env.plan()
    env.herdr.fail_after_run = True
    with pytest.raises(RuntimeError, match="after pane run"):
        run_execute(env.deps(), draft_id)
    env.herdr.tabs = [TabRef(t.tab_id, None, t.label, t.workspace_id) for t in env.herdr.tabs]
    result = run_execute(env.deps(), draft_id)
    assert result["series_pane"] == "p_1"
    assert env.herdr.created == ["kaji-series-rw-101-102-2611150301"]
    assert len(env.herdr.runs) == 1


def test_existing_yaml_with_other_content_is_not_overwritten(env: Env) -> None:
    draft_id = env.plan()
    path = _yaml(env, draft_id)
    path.parent.mkdir(parents=True)
    path.write_text("id: someone-else\n", encoding="utf-8")
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert path.read_text(encoding="utf-8") == "id: someone-else\n"
    assert env.remote_log() == ["init"]


def test_unrelated_ahead_commit_is_rejected_at_stage_0(env: Env) -> None:
    draft_id = env.plan()
    (env.repo / "local.txt").write_text("x\n", encoding="utf-8")
    _git(env.repo, "add", "local.txt")
    _git(env.repo, "commit", "-m", "local work")
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert not _yaml(env, draft_id).exists()
    assert env.remote_log() == ["init"]
    assert env.provider.add_calls == []


def test_validation_failure_changes_no_labels_or_tabs(env: Env) -> None:
    draft_id = env.plan()
    env.validate_rc = 1
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert env.remote_log() == ["init"]
    assert env.provider.add_calls == []
    assert env.herdr.created == [] and env.herdr.runs == []


def test_validate_runs_running_kaji_with_unchanged_tail(env: Env) -> None:
    draft_id = env.plan()
    run_execute(env.deps(), draft_id)
    path = str(_yaml(env, draft_id))
    assert [kaji_tail(argv) for argv in env.commands] == [
        ["validate-series", path],
        ["run-series", path, "--dry-run"],
    ]


def test_precondition_failure_leaves_no_side_effects(env: Env) -> None:
    draft_id = env.plan()
    env.preflight_error = WatchPreconditionError("herdr", "outside Herdr")
    with pytest.raises(WatchPreconditionError):
        run_execute(env.deps(), draft_id)
    assert not _yaml(env, draft_id).exists()
    assert _git(env.repo, "log", "--format=%s") == "init"
    assert env.remote_log() == ["init"]
    assert env.provider.add_calls == []
    assert env.herdr.created == [] and env.watch_calls == 0


def _assert_rejected_at_stage_0(env: Env, draft_id: str, checkout: Path, actual: str) -> None:
    """``checkout`` から実行した execute が段 0 の branch 判定で止まり、何も書かないことを確かめる。"""
    deps = replace(env.deps(), repo_root=checkout)
    with pytest.raises(RunWatchedError) as exc:
        run_execute(deps, draft_id)
    assert exc.value.exit_code == 2
    message = str(exc.value)
    assert "checkout of the default branch main" in message
    assert "the main checkout or a linked worktree" in message
    assert f"got {actual}" in message
    assert not (checkout / load_draft(env.artifacts, draft_id).yaml_path).exists()
    assert env.remote_log() == ["init"]
    assert env.provider.add_calls == []
    assert env.herdr.created == [] and env.herdr.runs == []


def test_execute_rejects_worktree_checkout(env: Env, tmp_path: Path) -> None:
    """feature branch の linked worktree は段 0 で exit 2（Issue #640: 今と同じく止まる）。"""
    draft_id = env.plan()
    worktree = tmp_path / "wt"
    _git(env.repo, "worktree", "add", "-b", "side", str(worktree))
    _assert_rejected_at_stage_0(env, draft_id, worktree, "branch 'side'")


def test_execute_rejects_main_checkout_on_other_branch(env: Env) -> None:
    """通常の clone の main checkout でも default branch 以外なら段 0 で exit 2（#640）。"""
    draft_id = env.plan()
    _git(env.repo, "checkout", "-b", "other")
    _assert_rejected_at_stage_0(env, draft_id, env.repo, "branch 'other'")


def test_execute_rejects_detached_head_worktree(env: Env, tmp_path: Path) -> None:
    """detached HEAD の linked worktree は段 0 で exit 2（#640）。"""
    draft_id = env.plan()
    worktree = tmp_path / "detached"
    _git(env.repo, "worktree", "add", "--detach", str(worktree))
    _assert_rejected_at_stage_0(env, draft_id, worktree, "a detached HEAD")


def test_execute_accepts_linked_worktree_of_default_branch(env: Env, tmp_path: Path) -> None:
    """通常の clone でも main を checkout した linked worktree なら段 0 を通る（#640 案 A）。"""
    draft_id = env.plan()
    _git(env.repo, "checkout", "-b", "other")
    worktree = tmp_path / "main-wt"
    _git(env.repo, "worktree", "add", str(worktree), "main")
    linked = replace(env, repo=worktree)
    run_execute(linked.deps(), draft_id)
    _assert_converged(linked, draft_id)
    assert not (env.repo / load_draft(env.artifacts, draft_id).yaml_path).exists()


# ---------------------------------------------------------------------------
# bare repo 構成（<lay>/.bare + <lay>/main の linked worktree。Issue #640）
# ---------------------------------------------------------------------------


@pytest.fixture
def bare_layout(env: Env, tmp_path: Path) -> Env:
    """``env`` の remote を bare clone し、``main`` を linked worktree ``<lay>/main`` に置いた Env。"""
    lay = tmp_path / "lay"
    lay.mkdir()
    bare = lay / ".bare"
    _git(lay, "clone", "--bare", str(env.remote), str(bare))
    _git(bare, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    _git(bare, "fetch", "origin")
    _git(bare, "config", "user.name", "t")
    _git(bare, "config", "user.email", "t@example.invalid")
    _git(bare, "worktree", "add", str(lay / "main"), "main")
    return replace(env, repo=lay / "main")


def test_bare_layout_main_worktree_is_a_linked_worktree(bare_layout: Env) -> None:
    """fixture の前提: ``main/`` の git-dir と common-dir は一致しない（変更前の段 0 が拒んだ構成）。"""
    git_dir = Path(_git(bare_layout.repo, "rev-parse", "--absolute-git-dir")).resolve()
    common = Path(_git(bare_layout.repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = bare_layout.repo / common
    assert git_dir != common.resolve()
    assert common.resolve() == (bare_layout.repo.parent / ".bare").resolve()


def test_execute_from_bare_layout_main_worktree(bare_layout: Env) -> None:
    """bare repo 構成の ``main/`` から execute が段 0 を通り、push・ラベル・タブまで進む（#640）。"""
    draft_id = bare_layout.plan()
    run_execute(bare_layout.deps(), draft_id)
    _assert_converged(bare_layout, draft_id)
    assert _yaml(bare_layout, draft_id).is_file()


def test_execute_rejects_bare_layout_feature_worktree(bare_layout: Env) -> None:
    """bare repo 構成の feature worktree は段 0 で exit 2（#640: 今と同じく止まる）。"""
    draft_id = bare_layout.plan()
    feature = bare_layout.repo.parent / "kaji-feat-1"
    _git(bare_layout.repo.parent / ".bare", "worktree", "add", "-b", "feat/1", str(feature))
    _assert_rejected_at_stage_0(bare_layout, draft_id, feature, "branch 'feat/1'")


def test_bare_layout_config_discovery_resolves_the_main_worktree(bare_layout: Env) -> None:
    """``main/`` を起点にした ``KajiConfig.discover`` の repo_root は ``main/``（``.bare`` ではない）。"""
    from kaji_harness.config import KajiConfig
    from tests.runstate_helpers import write_config

    write_config(bare_layout.repo)
    start = bare_layout.repo / ".kaji" / "wf"
    assert KajiConfig.discover(start_dir=start).repo_root == bare_layout.repo.resolve()


# ---------------------------------------------------------------------------
# CLI の exit code（M7）
# ---------------------------------------------------------------------------


def test_cli_execute_without_watch_declaration_exits_2(
    outside_project_tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.runstate_helpers import write_config

    write_config(outside_project_tmp_path)
    code = run_watched.main(
        ["--workdir", str(outside_project_tmp_path), "execute", "--draft", "d-x"]
    )
    assert code == 2
    assert "[watch] is not declared" in capsys.readouterr().err
    assert not (outside_project_tmp_path / ".kaji" / "series").exists()


def test_cli_execute_without_python_exits_2_before_side_effects(
    outside_project_tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from tests.runstate_helpers import write_config

    def _raise() -> list[str]:
        raise SelfCommandError("cannot launch kaji as a child process: injected")

    write_config(outside_project_tmp_path)
    monkeypatch.setattr(run_watched, "kaji_command_prefix", _raise)
    preflight_calls: list[object] = []
    monkeypatch.setattr(
        run_watched, "check_watch_preconditions", lambda *a, **k: preflight_calls.append(a)
    )
    code = run_watched.main(
        ["--workdir", str(outside_project_tmp_path), "execute", "--draft", "d-x"]
    )
    assert code == 2
    assert "Error: cannot launch kaji as a child process: injected" in capsys.readouterr().err
    # 段 1 より前で止まる: preflight も YAML・receipt も作らない
    assert preflight_calls == []
    assert not (outside_project_tmp_path / ".kaji" / "series").exists()


def test_cli_rejects_invalid_issue_list(outside_project_tmp_path: Path) -> None:
    from tests.runstate_helpers import write_config

    write_config(outside_project_tmp_path)
    code = run_watched.main(["--workdir", str(outside_project_tmp_path), "plan", "--issues", "1,1"])
    assert code == 2


def _plan_with_open_prs(
    root: Path, monkeypatch: pytest.MonkeyPatch, prs: dict[str, list[int]] | None
) -> int:
    """実際の provider で Issue 101 と 102 の ``plan`` を動かす。``prs`` が ``None`` なら取得に失敗する。"""
    from tests.runstate_helpers import write_config

    write_config(root)
    workflow = root / ".kaji" / "wf" / "official" / "dev.yaml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: dev\n", encoding="utf-8")
    _git(root, "init", "-b", "main")
    real_run = subprocess.run

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if argv[0] != "gh":
            return real_run(argv, **kwargs)
        if argv[1:3] == ["issue", "view"]:
            labels = [{"name": "type:feature"}]
            issue = {"number": int(argv[3]), "title": "t", "body": "", "state": "OPEN"}
            payload: object = {**issue, "labels": labels, "comments": []}
        elif prs is None:
            return subprocess.CompletedProcess(argv, 1, "", "API down")
        else:
            branch = argv[argv.index("--head") + 1]
            payload = [{"number": n, "headRefName": branch} for n in prs.get(branch, [])]
        return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("subprocess.run", run)
    return run_watched.main(
        ["--workdir", str(root), "plan", "--issues", "101,102", "--workflow", "dev"]
    )


def test_cli_plan_excludes_only_the_issue_with_two_open_prs(
    outside_project_tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """開いた PR が 2 つあることは「ある」であり、ほかの Issue の計画を止めない（Issue #816）。"""
    code = _plan_with_open_prs(outside_project_tmp_path, monkeypatch, {"feat/101": [1, 2]})
    captured = capsys.readouterr()
    assert code == 0, captured.err
    document = json.loads(captured.out)
    assert document["excluded"] == [{"issue": 101, "reason": "worktree_or_pr"}]
    assert [member["issue"] for member in document["members"]] == [102]


def test_cli_plan_stops_when_the_open_prs_cannot_be_read(
    outside_project_tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = _plan_with_open_prs(outside_project_tmp_path, monkeypatch, None)
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "API down" in captured.err


def test_plan_twice_in_same_second_does_not_overwrite_draft(env: Env) -> None:
    first = env.plan()
    second = env.plan()
    assert first != second
    assert load_draft(env.artifacts, first).draft_id == first
    assert load_draft(env.artifacts, second).draft_id == second


# ---------------------------------------------------------------------------
# 起動元 workspace（Issue #627）
# ---------------------------------------------------------------------------


def _origin(env: Env, issue: int) -> Any:
    return WatchStore(env.artifacts).load_issue_origin_record(issue)


def test_execute_records_caller_workspace_and_creates_tabs_there(
    env: Env, outside_project_tmp_path: Path
) -> None:
    """#627: series タブと ``kaji-watch`` タブを、呼び出し元の pane の workspace に作る。"""
    from kaji_harness.watch import service
    from tests.test_watch_loop import _context

    draft_id = env.plan()
    context = replace(_context(outside_project_tmp_path), herdr_workspace_id="wA")
    deps = replace(env.deps(), watch_start=lambda: service.start(context, env.herdr))
    run_execute(deps, draft_id)
    assert load_draft(env.artifacts, draft_id).receipts.herdr_workspace_id == "wA"
    assert list(zip(env.herdr.created, env.herdr.workspaces, strict=True)) == [
        ("kaji-series-rw-101-102-2611150301", "wA"),
        ("kaji-watch", "wA"),
    ]
    assert "--herdr-workspace wA" in env.herdr.runs[-1][1]
    assert [_origin(env, issue).herdr_workspace_id for issue in (101, 102)] == ["wA", "wA"]


def test_member_origin_is_written_before_label_stage(env: Env) -> None:
    draft_id = env.plan()
    seen: list[tuple[str, str | None]] = []
    original = env.provider.edit_issue

    def edit_issue(issue_id: str, **kwargs: Any) -> Issue:
        seen.append((issue_id, WatchStore(env.artifacts).load_issue_origin(int(issue_id))))
        return original(issue_id, **kwargs)

    env.provider.edit_issue = edit_issue  # type: ignore[method-assign]
    run_execute(env.deps(), draft_id)
    assert seen == [("101", "wA"), ("102", "wA")]


def test_rerun_from_same_workspace_keeps_member_origin(env: Env) -> None:
    draft_id = env.plan()
    env.provider.fail_after_edit = True
    with pytest.raises(RuntimeError, match="after label"):
        run_execute(env.deps(), draft_id)
    before = _origin(env, 102)
    assert before is not None
    run_execute(env.deps(), draft_id)
    after = _origin(env, 102)
    assert after is not None and after.recorded_at == before.recorded_at
    assert env.herdr.workspaces == ["wA"]


def test_rerun_from_other_workspace_is_rejected_before_side_effects(env: Env) -> None:
    draft_id = env.plan()
    env.provider.fail_after_edit = True
    with pytest.raises(RuntimeError, match="after label"):
        run_execute(env.deps(), draft_id)
    receipts_before = load_draft(env.artifacts, draft_id).receipts.model_dump()
    remote_before = env.remote_head()
    labels_before = list(env.provider.add_calls)
    env.workspace = "wB"
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    message = str(exc.value)
    assert "started in workspace wA" in message and "wB" in message
    assert "herdr_workspace" in message and "herdr workspace list" in message
    assert load_draft(env.artifacts, draft_id).receipts.model_dump() == receipts_before
    assert env.remote_head() == remote_before
    assert env.provider.add_calls == labels_before
    assert env.herdr.created == [] and env.herdr.runs == []
    assert _origin(env, 101).herdr_workspace_id == "wA"


def test_execute_without_workspace_is_rejected(env: Env) -> None:
    draft_id = env.plan()
    env.workspace = None
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert load_draft(env.artifacts, draft_id).receipts.herdr_workspace_id is None
    assert env.herdr.created == []


def test_execute_while_watch_runs_elsewhere_keeps_watch_origin(env: Env) -> None:
    """A で watch が動いている間に B で execute: series・member は B、``origin.json`` は A のまま。"""
    store = WatchStore(env.artifacts)
    store.acquire_lock("wA:p9")
    store.save_origin("wA", "wA:p9")
    try:
        draft_id = env.plan()
        env.workspace = "wB"
        run_execute(env.deps(), draft_id)
    finally:
        store.release_lock()
    assert env.herdr.workspaces == ["wB"]
    assert _origin(env, 101).herdr_workspace_id == "wB"
    origin = store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"


def test_series_shell_tab_in_other_workspace_is_not_reused(env: Env) -> None:
    """#627 D6: 別 workspace のシェル待ち series タブは再利用せず、起動元に作る。"""
    draft_id = env.plan()
    env.herdr.tabs = [TabRef("w4:t1", "w4:p1", "kaji-series-rw-101-102-2611150301", "w4")]
    run_execute(env.deps(), draft_id)
    assert env.herdr.workspaces == ["wA"]
    assert all(pane != "w4:p1" for pane, _ in env.herdr.runs)


def test_series_running_in_other_workspace_is_not_launched_twice(env: Env) -> None:
    """#627 D6: 前景が ``run-series`` のタブは workspace に関係なく起動済みとして扱う。"""
    draft_id = env.plan()
    env.herdr.tabs = [TabRef("w4:t1", "w4:p1", "kaji-series-rw-101-102-2611150301", "w4")]
    env.herdr.runs.append(("w4:p1", "kaji run-series .kaji/series/x.yaml"))
    result = run_execute(env.deps(), draft_id)
    assert result["series_pane"] == "w4:p1"
    assert env.herdr.created == []


def test_stale_receipt_tab_in_other_workspace_is_not_reused(env: Env) -> None:
    """#627 D6: receipt が指すタブでも、別 workspace のシェル待ちタブは再利用しない。

    修正前の execute が画面の workspace（wB）にタブを作り、receipt 保存後・``pane run`` 前に
    止まった draft を、起動元 wA から再実行する。
    """
    draft_id = env.plan()
    draft = load_draft(env.artifacts, draft_id)
    draft.receipts.tab = TabReceipt(tab_id="wB:t1", pane_id="wB:p1")
    save_draft(env.artifacts, draft)
    env.herdr.tabs = [TabRef("wB:t1", "wB:p1", "kaji-series-" + draft.series_id, "wB")]
    result = run_execute(env.deps(), draft_id)
    assert env.herdr.workspaces == ["wA"]
    assert result["series_pane"] == "p_1"
    assert all(pane != "wB:p1" for pane, _ in env.herdr.runs)
    assert load_draft(env.artifacts, draft_id).receipts.tab == TabReceipt(
        tab_id="t_1", pane_id="p_1"
    )


# ---------------------------------------------------------------------------
# continuation of a stopped series (Issue #639)
# ---------------------------------------------------------------------------

_PREV = "s100-102"


def _stopped_series(env: Env) -> tuple[Path, Path]:
    """#100 で止まり #102（pending, thorough）が残った series を置き、YAML を commit する。"""
    config = SeriesConfig(
        id=_PREV,
        strategy="sequential",
        members=[
            SeriesMember(issue=100, workflow=".kaji/wf/official/dev.yaml"),
            SeriesMember(issue=102, workflow=".kaji/wf/official/dev.yaml", profile="thorough"),
        ],
        on_failure="stop",
    )
    yaml_path = env.repo / ".kaji" / "series" / f"{_PREV}.yaml"
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    yaml_path.write_text(
        yaml.safe_dump(config.model_dump(mode="json", exclude_none=True), sort_keys=False),
        encoding="utf-8",
    )
    _git(env.repo, "add", ".")
    _git(env.repo, "commit", "-m", "add prev series")
    _git(env.repo, "push", "origin", "main")
    state = SeriesState.create(config)
    state.status = "stopped"
    state.members[0].status = "failed"
    state_path = env.artifacts / "_series" / _PREV / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state.save(state_path)
    env.provider.issues[102].labels.add("state:planned")
    return yaml_path, state_path


def _plan_continuation(env: Env) -> str:
    code, document = run_plan(
        _profile_deps(env),
        [101, 102],
        workflow="dev",
        member_workflows={},
        chosen_by_skill=False,
        order_ambiguous=False,
        now=NOW,
    )
    assert code == 0, document
    assert document["continuations"] == {"102": _PREV}
    return str(document["draft_id"])


def test_execute_continuation_keeps_planned_and_the_stopped_series(env: Env) -> None:
    yaml_path, state_path = _stopped_series(env)
    before = (yaml_path.read_bytes(), state_path.read_bytes())
    draft_id = _plan_continuation(env)
    run_execute(env.deps(), draft_id)
    # 続きの #102 は state:planned が付いたままで、edit_issue を呼ばない
    assert [issue for issue, labels in env.provider.add_calls if labels] == ["101"]
    assert "state:planned" in env.provider.issues[102].labels
    assert (yaml_path.read_bytes(), state_path.read_bytes()) == before
    assert env.remote_log() == [
        "chore(series): add rw-101-102-2611150301 for #101, #102",
        "add prev series",
        "init",
    ]
    new_yaml = load_draft(env.artifacts, draft_id).yaml_path
    diff = _git(env.remote, "diff-tree", "--no-commit-id", "-r", "--name-status", "main~1", "main")
    assert diff == f"A\t{new_yaml}"
    content = yaml.safe_load((env.repo / new_yaml).read_text(encoding="utf-8"))
    assert content["members"][1] == {
        "issue": 102,
        "workflow": ".kaji/wf/official/dev.yaml",
        "profile": "thorough",
    }
    assert len(env.herdr.runs) == 1


@pytest.mark.parametrize("change", ["resumed", "broken"])
def test_recheck_stops_when_the_continuation_changed(env: Env, change: str) -> None:
    _, state_path = _stopped_series(env)
    draft_id = _plan_continuation(env)
    if change == "resumed":
        state = SeriesState.load(state_path)
        state.status = "running"
        state.save(state_path)
    else:
        state_path.write_text("{", encoding="utf-8")
    with pytest.raises(RunWatchedError) as exc:
        run_execute(env.deps(), draft_id)
    assert exc.value.exit_code == 2
    assert "#102" in str(exc.value)
    assert _PREV in str(exc.value)
    assert not _yaml(env, draft_id).exists()
    assert env.remote_log() == ["add prev series", "init"]
    assert env.provider.add_calls == []
    assert env.herdr.created == []

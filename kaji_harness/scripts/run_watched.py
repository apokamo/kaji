"""Deterministic helpers for ``/kaji-run-watched`` (Issue #543 A2・A3).

``plan`` は読み取り・分類・承認の要否の計算・draft の保存を行い、GitHub には書かない。
``execute`` は draft の段（前提の検証 → series YAML → 検証 → commit / push → ``state:planned``
→ series のタブと起動 → 監視の起動）を順に実行する。各段は外部の結果との照合で済んだかを
判定し、receipt を副作用の直前（intent）と直後（result）に draft へ保存する（M3・M8）。

CLI::

    python -m kaji_harness.scripts.run_watched plan --issues 101,102 [--workflow dev]
        [--member 102=dev:thorough]
    python -m kaji_harness.scripts.run_watched execute --draft <draft-id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from ..artifacts import resolve_artifacts_dir
from ..config import KajiConfig
from ..errors import (
    ConfigLoadError,
    ConfigNotFoundError,
    ContinuationProfileError,
    HarnessError,
    RunWatchedError,
    WatchPreconditionError,
    WorkflowValidationError,
)
from ..profiles import Profile, select_profile
from ..providers import Issue
from ..runstate.query import collect_status, list_series
from ..self_command import SelfCommandError, kaji_argv, kaji_command_prefix
from ..series.generator import generate_series_yaml
from ..series.models import SeriesConfig, SeriesMember, parse_workflow_spec
from ..watch.herdr import (
    SERIES_TAB_PREFIX,
    CliHerdrClient,
    HerdrClient,
    foreground_has,
    tabs_with_label,
)
from ..watch.preflight import check_watch_preconditions
from ..watch.store import WatchStore
from ..watch.workflows import WorkflowResolutionError, resolve_workflow_name, workflow_files
from .run_watched_continuation import find_continuations, previous_series_profiles

ExclusionReason = Literal[
    "closed",
    "state_label",
    "state_conflict",
    "workflow_mismatch",
    "wf_unresolvable",
    "wf_ambiguous",
    "run_alive_or_unknown",
    "worktree_or_pr",
]
_BLOCKING_STATE_LABELS = frozenset(
    {
        "state:planned",
        "state:running",
        "state:aborted",
        "state:done",
        "state:hold",
        "state:needs-maintainer",
    }
)


def resolve_workflow_arg(value: str, repo_root: Path) -> Path:
    """引数（stem・ファイル名・パス）を workflow YAML に解決する。

    Raises:
        WorkflowResolutionError: 0 個（unresolvable）または 2 個以上（ambiguous）に一致する場合。
    """
    candidate = (repo_root / value).resolve()
    if ("/" in value or value.endswith(".yaml")) and candidate.is_file():
        return candidate
    stem = Path(value).name.removesuffix(".yaml")
    matches = [p for p in workflow_files(repo_root / ".kaji" / "wf") if p.stem == stem]
    if not matches:
        raise WorkflowResolutionError("unresolvable", f"workflow not found: {value}")
    if len(matches) > 1:
        raise WorkflowResolutionError("ambiguous", f"workflow is ambiguous: {value}")
    return matches[0]


def resolve_wf_label(name: str, repo_root: Path) -> Path:
    """``wf:<name>`` を ``name:`` が一致する workflow YAML（ちょうど 1 個）に解決する。

    Raises:
        WorkflowResolutionError: 0 個（unresolvable）または 2 個以上（ambiguous）の場合。
    """
    try:
        return resolve_workflow_name(name, repo_root)
    except WorkflowResolutionError as exc:
        message = (
            "matches no workflow" if exc.reason == "unresolvable" else "matches several workflows"
        )
        raise WorkflowResolutionError(exc.reason, f"wf:{name} {message}") from None


def make_series_id(issues: list[int], now: datetime) -> str:
    """``rw-<最初の issue>-<最後の issue>-<YYMMDDHHMM>`` を返す。"""
    return f"rw-{issues[0]}-{issues[-1]}-{now.strftime('%y%m%d%H%M')}"


@dataclass(frozen=True)
class IssueFacts:
    """``plan`` の分類に使う 1 Issue の事実。

    Attributes:
        issue: Issue 番号。
        state: ``open`` / ``closed``。
        labels: 付いているラベル。
        any_run_alive: #540 の値（``None`` は判定不能）。
        launching: #540 の値（``None`` は判定不能）。
        has_worktree_or_pr: worktree または open の PR が残っている。
    """

    issue: int
    state: str
    labels: tuple[str, ...]
    any_run_alive: bool | None
    launching: bool | None
    has_worktree_or_pr: bool


def classify(
    facts: IssueFacts,
    *,
    workflow_arg: Path | None,
    wf_label_path: Path | None,
    continues: str | None = None,
) -> ExclusionReason | None:
    """除外の理由（なければ ``None``）を返す。

    Args:
        facts: Issue の事実。
        workflow_arg: 引数で指定された workflow（解決済み）。
        wf_label_path: ``wf:*`` ラベルから解決した workflow（ラベルがなければ ``None``）。
        continues: 止まった series の続きなら、その series の ID（Issue #639）。続きの
            ``state:planned`` だけは除外しない。ほかの判定は変えない。
    """
    if facts.state.lower() != "open":
        return "closed"
    state_labels = [label for label in facts.labels if label.startswith("state:")]
    if len(state_labels) >= 2:
        return "state_conflict"
    continuing = continues is not None and state_labels == ["state:planned"]
    if not continuing and any(label in _BLOCKING_STATE_LABELS for label in state_labels):
        return "state_label"
    if workflow_arg is not None and wf_label_path is not None and workflow_arg != wf_label_path:
        return "workflow_mismatch"
    if facts.any_run_alive is not False or facts.launching is not False:
        return "run_alive_or_unknown"
    if facts.has_worktree_or_pr:
        return "worktree_or_pr"
    return None


def approval_required(
    *, chosen_by_skill: bool, order_ambiguous: bool, excluded: int, continuations: int = 0
) -> bool:
    """承認が要るかを返す。

    skill が workflow を選んだ・順番が曖昧・除外が 1 件以上・止まった series の続きの member が
    1 件以上（Issue #639）のとき承認が要る。
    """
    return chosen_by_skill or order_ambiguous or excluded > 0 or continuations > 0


# ---------------------------------------------------------------------------
# draft（Pydantic で検証する。LLM は手で書かない）
# ---------------------------------------------------------------------------

JsonDict = dict[str, Any]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftMember(_Strict):
    """series に入る 1 Issue（workflow は repo 相対パス）。

    ``profile`` は ``--member <issue>=<workflow>:<profile>`` などで指定した profile 名（Issue #638）、
    または止まった series の YAML から引き継いだ profile 名（Issue #639）。None なら series YAML に
    ``profile`` を書かず、起動時の設定で決まる。``continues`` は止まった series の続きなら
    その series の ID（Issue #639）。
    """

    issue: int
    workflow: str
    profile: str | None = None
    continues: str | None = None


class DraftExclusion(_Strict):
    """除外した Issue と理由。"""

    issue: int
    reason: str


class IssueSnapshot(_Strict):
    """``plan`` 時点の Issue の状態（段 1 の期待状態の基準）。"""

    state: str
    labels: list[str]


class CommitIntent(_Strict):
    """commit の前に保存する照合情報（``is_own_series_commit`` の入力）。"""

    parent: str
    yaml_path: str
    yaml_blob: str
    message: str


class CommitResult(_Strict):
    """commit の結果。"""

    sha: str
    parent: str


class TabReceipt(_Strict):
    """series のタブ。"""

    tab_id: str
    pane_id: str


class Receipts(_Strict):
    """各段の receipt（識別子と期待状態）。"""

    yaml_sha256: str | None = None
    commit_intent: CommitIntent | None = None
    commit: CommitResult | None = None
    pushed: bool = False
    label_intent: list[int] = []
    labels_done: list[int] = []
    tab: TabReceipt | None = None
    launch_intent: bool = False
    series_pane: str | None = None
    watch: str | None = None
    #: この draft の起動先 workspace（最初の ``execute`` で確定し、以後は変えない。#627 D7）
    herdr_workspace_id: str | None = None


class Draft(_Strict):
    """``<artifacts>/_watch/run-watched/<draft-id>.json`` の内容（schema v1）。"""

    schema_version: Literal[1] = 1
    draft_id: str
    created_at: str
    series_id: str
    yaml_path: str
    members: list[DraftMember]
    excluded: list[DraftExclusion]
    approval_required: bool
    snapshot: dict[str, IssueSnapshot]
    receipts: Receipts = Receipts()


def draft_dir(artifacts_dir: Path) -> Path:
    """draft の保存先 directory。"""
    return artifacts_dir / "_watch" / "run-watched"


def save_draft(artifacts_dir: Path, draft: Draft) -> Path:
    """draft を原子的に保存する。"""
    directory = draft_dir(artifacts_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{draft.draft_id}.json"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(draft.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_draft(artifacts_dir: Path, draft_id: str) -> Draft:
    """draft を読み込む。

    Raises:
        RunWatchedError: 存在しない・不正な draft の場合（exit 2）。
    """
    if "/" in draft_id or draft_id.startswith("."):
        raise RunWatchedError(2, f"invalid draft id: {draft_id}")
    path = draft_dir(artifacts_dir) / f"{draft_id}.json"
    try:
        return Draft.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RunWatchedError(2, f"draft not found: {draft_id}") from exc
    except (OSError, ValidationError) as exc:
        raise RunWatchedError(2, f"draft is invalid: {draft_id}: {exc}") from exc


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


class PlanProvider(Protocol):
    """``plan`` が使う provider の読み取り操作。"""

    def view_issue(self, issue_id: str) -> Issue:
        """Issue を取得する。"""
        ...

    def resolve_issue_context(self, issue_id: str) -> Any:
        """``branch_prefix`` を持つ Issue context。"""
        ...

    def resolve_pr_context(self, branch_name: str) -> Any:
        """open の PR（無ければ ``None``）。"""
        ...


@dataclass(frozen=True)
class PlanDeps:
    """``plan`` の依存。

    ``profiles`` / ``configured_profile`` / ``configured_source`` は、指定した profile の
    検査と、設定まで含めて今解決した profile の表示に使う（Issue #638）。
    """

    provider: PlanProvider
    artifacts_dir: Path
    repo_root: Path
    profiles: Mapping[str, Profile] = field(default_factory=dict)
    configured_profile: str | None = None
    configured_source: Literal["config", "config.local"] | None = None


#: 段 1 の再検査で snapshot と照合するラベルの接頭辞
_RECHECK_PREFIXES = ("state:", "wf:")


def _labels(issue: Issue) -> tuple[str, ...]:
    return tuple(sorted(label.name for label in issue.labels))


def _existing_dir(value: object) -> bool:
    return isinstance(value, str) and bool(value) and Path(value).exists()


def _has_worktree_or_pr(deps: PlanDeps, issue: int, latest_run: JsonDict | None) -> bool:
    """worktree（最新 run の記録、または provider が解決する位置）か open の PR が残っているか。

    run artifact の無い worktree（手動の ``kaji-issue-start`` 等）も検出するため、
    ``latest_run.worktree_dir`` に加えて Issue context の ``worktree_dir`` も確かめる。
    """
    if _existing_dir((latest_run or {}).get("worktree_dir")):
        return True
    try:
        context = deps.provider.resolve_issue_context(str(issue))
        if _existing_dir(getattr(context, "worktree_dir", None)):
            return True
        branch = f"{context.branch_prefix}/{issue}"
        return deps.provider.resolve_pr_context(branch) is not None
    except (HarnessError, OSError, ValueError):
        # 判定できなければ除外する（保守側）
        return True


def gather_facts(deps: PlanDeps, issue: int) -> tuple[IssueFacts, Issue]:
    """Issue の状態・#540 の生存判定・worktree / PR を集める。"""
    view = deps.provider.view_issue(str(issue))
    document = collect_status(deps.artifacts_dir, [str(issue)])
    entry: JsonDict = document["issues"][0] if document.get("issues") else {}
    latest = entry.get("latest_run")
    facts = IssueFacts(
        issue=issue,
        state=view.state,
        labels=_labels(view),
        any_run_alive=entry.get("any_run_alive"),
        launching=entry.get("launching"),
        has_worktree_or_pr=_has_worktree_or_pr(
            deps, issue, latest if isinstance(latest, dict) else None
        ),
    )
    return facts, view


def _relative(path: Path, repo_root: Path) -> str:
    return path.resolve().relative_to(repo_root.resolve()).as_posix()


def _new_draft_id(artifacts_dir: Path, moment: datetime) -> str:
    """既存の draft と衝突しない draft-id（同じ秒の 2 回目以降は ``-2`` 等を付ける）。"""
    base = f"d-{moment.strftime('%y%m%d-%H%M%S')}"
    candidate, n = base, 1
    while (draft_dir(artifacts_dir) / f"{candidate}.json").exists():
        n += 1
        candidate = f"{base}-{n}"
    return candidate


ProfileOrigin = Literal["specified", "previous_series", "config"]


@dataclass
class _InheritedProfiles:
    """止まった series の YAML から引き継ぐ profile（series ごとに 1 回だけ読む）。"""

    deps: PlanDeps
    loaded: dict[str, dict[int, str | None] | ContinuationProfileError] = field(
        default_factory=dict
    )

    def get(self, series_id: str, issue: int) -> str | None:
        """止まった series の YAML の member の ``profile`` を返す。

        Raises:
            ContinuationProfileError: その series の YAML を確かめられない場合。
        """
        if series_id not in self.loaded:
            try:
                self.loaded[series_id] = previous_series_profiles(
                    self.deps.repo_root, self.deps.artifacts_dir, series_id
                )
            except ContinuationProfileError as exc:
                self.loaded[series_id] = exc
        result = self.loaded[series_id]
        if isinstance(result, ContinuationProfileError):
            raise result
        return result.get(issue)


def run_plan(
    deps: PlanDeps,
    issues: Sequence[int],
    *,
    workflow: str | None,
    member_workflows: dict[int, str],
    chosen_by_skill: bool,
    order_ambiguous: bool,
    now: datetime | None = None,
) -> tuple[int, JsonDict]:
    """``plan`` を実行し ``(exit code, 出力 JSON)`` を返す。GitHub には書かない。

    ``workflow`` と ``member_workflows`` の値は ``<workflow>[:<profile>]``（Issue #638）。
    止まった series に ``pending`` のまま残った ``state:planned`` の Issue は、その series の
    続きとして受け付け、前の series の YAML の member の ``profile`` を既定にする（Issue #639）。

    Raises:
        ValueError: ``<workflow>[:<profile>]`` の書式に合わない値がある場合。
    """
    moment = now or datetime.now(UTC)
    default_spec = parse_workflow_spec(workflow) if workflow is not None else None
    member_specs = {issue: parse_workflow_spec(value) for issue, value in member_workflows.items()}
    members: list[DraftMember] = []
    member_rows: list[JsonDict] = []
    profile_errors: list[str] = []
    continuation_errors: list[str] = []
    excluded: list[DraftExclusion] = []
    needs_selection: list[int] = []
    snapshot: dict[str, IssueSnapshot] = {}
    gathered = [gather_facts(deps, issue) for issue in issues]
    planned = [
        facts.issue
        for facts, _ in gathered
        if facts.state.lower() == "open" and "state:planned" in facts.labels
    ]
    found = find_continuations(deps.artifacts_dir, planned)
    inherited = _InheritedProfiles(deps)
    for facts, view in gathered:
        issue = facts.issue
        snapshot[str(issue)] = IssueSnapshot(state=view.state, labels=list(facts.labels))
        continues = found.by_issue.get(issue)
        spec = member_specs.get(issue, default_spec)
        arg_value, specified_profile = spec if spec is not None else (None, None)
        arg_path: Path | None = None
        label_path: Path | None = None
        reason: str | None = None
        try:
            if arg_value is not None:
                arg_path = resolve_workflow_arg(arg_value, deps.repo_root)
            wf_labels = [name for name in facts.labels if name.startswith("wf:")]
            if len(wf_labels) > 1:
                raise WorkflowResolutionError("ambiguous", "several wf:* labels")
            if wf_labels:
                label_path = resolve_wf_label(wf_labels[0].removeprefix("wf:"), deps.repo_root)
        except WorkflowResolutionError as exc:
            reason = "wf_ambiguous" if exc.reason == "ambiguous" else "wf_unresolvable"
        if reason is None:
            reason = classify(
                facts, workflow_arg=arg_path, wf_label_path=label_path, continues=continues
            )
        if reason is not None:
            excluded.append(DraftExclusion(issue=issue, reason=reason))
            continue
        chosen = arg_path or label_path
        if chosen is None:
            needs_selection.append(issue)
            continue
        # wf:* ラベルは workflow だけを決める。profile は引数の明示 > 前の series の YAML > 設定
        profile = specified_profile if arg_path is not None else None
        origin: ProfileOrigin = "specified" if profile is not None else "config"
        if profile is None and continues is not None:
            try:
                profile = inherited.get(continues, issue)
            except ContinuationProfileError as exc:
                continuation_errors.append(
                    f"#{issue}: {exc}; specify the profile with "
                    f"--member {issue}=<workflow>:<profile>"
                )
                continue
            if profile is not None:
                origin = "previous_series"
        try:
            selection = select_profile(
                profile, deps.configured_profile, deps.configured_source, deps.profiles
            )
        except WorkflowValidationError:
            source = f" from series {continues}" if origin == "previous_series" else ""
            profile_errors.append(f"#{issue}: profile {profile!r}{source} is not defined")
            continue
        member = DraftMember(
            issue=issue,
            workflow=_relative(chosen, deps.repo_root),
            profile=profile,
            continues=continues,
        )
        members.append(member)
        member_rows.append(
            {
                **member.model_dump(),
                "effective_profile": selection.name,
                "profile_origin": origin,
            }
        )
    document: JsonDict = {
        "draft_id": None,
        "members": member_rows,
        "excluded": [e.model_dump() for e in excluded],
        "needs_selection": needs_selection,
        "continuations": {str(issue): sid for issue, sid in found.by_issue.items()},
        "continuation_error": found.error,
        "approval_required": approval_required(
            chosen_by_skill=chosen_by_skill,
            order_ambiguous=order_ambiguous,
            excluded=len(excluded),
            continuations=sum(1 for m in members if m.continues is not None),
        ),
    }
    if profile_errors or continuation_errors:
        messages: list[str] = []
        if profile_errors:
            defined = ", ".join(deps.profiles) or "(none)"
            messages.append(f"undefined profile: {'; '.join(profile_errors)} (defined: {defined})")
        if continuation_errors:
            messages.append(f"previous series profile: {'; '.join(continuation_errors)}")
        document["error"] = "; ".join(messages)
        return 2, document
    if needs_selection:
        return 0, document
    if not members:
        document["error"] = "no issue can join the series"
        return 2, document
    series_id = make_series_id([m.issue for m in members], moment)
    draft = Draft(
        draft_id=_new_draft_id(deps.artifacts_dir, moment),
        created_at=moment.isoformat(),
        series_id=series_id,
        yaml_path=f".kaji/series/{series_id}.yaml",
        members=members,
        excluded=excluded,
        approval_required=document["approval_required"],
        snapshot=snapshot,
    )
    save_draft(deps.artifacts_dir, draft)
    document.update(draft_id=draft.draft_id, series_id=series_id, yaml=draft.yaml_path)
    return 0, document


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------


class Git:
    """default branch を checkout した checkout に対する git の実行（実物の ``git`` を使う）。"""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        """git を実行する。

        Raises:
            RunWatchedError: ``check`` で失敗した場合（exit 2）。
        """
        result = subprocess.run(
            ["git", *args], cwd=self.repo_root, capture_output=True, text=True, check=False
        )
        if check and result.returncode != 0:
            raise RunWatchedError(2, f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result

    def out(self, *args: str) -> str:
        """git を実行し標準出力（前後の空白を除く）を返す。"""
        return self.run(*args).stdout.strip()

    def rev(self, ref: str) -> str:
        """ref の sha。"""
        return self.out("rev-parse", "--verify", ref)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        """``ancestor`` が ``descendant`` の祖先（同一を含む）か。"""
        return (
            self.run("merge-base", "--is-ancestor", ancestor, descendant, check=False).returncode
            == 0
        )


def is_own_series_commit(git: Git, intent: CommitIntent, sha: str) -> bool:
    """``sha`` が ``intent`` の commit（自分の series YAML の追加 1 件）か（段 0・段 4 で共有）。"""
    parents = git.run("rev-list", "--parents", "-n", "1", sha, check=False).stdout.split()
    if len(parents) != 2 or parents[1] != intent.parent:
        return False
    diff = git.run(
        "diff-tree", "--no-commit-id", "-r", "--name-status", intent.parent, sha, check=False
    ).stdout.strip()
    if diff != f"A\t{intent.yaml_path}":
        return False
    blob = git.run("rev-parse", f"{sha}:{intent.yaml_path}", check=False).stdout.strip()
    if blob != intent.yaml_blob:
        return False
    message = git.run("log", "-1", "--format=%B", sha, check=False).stdout.rstrip("\n")
    return message == intent.message


# ---------------------------------------------------------------------------
# execute
# ---------------------------------------------------------------------------


class ExecuteProvider(Protocol):
    """``execute`` が使う provider の操作。"""

    def view_issue(self, issue_id: str) -> Issue:
        """Issue を取得する。"""
        ...

    def edit_issue(
        self,
        issue_id: str,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> Issue:
        """Issue を更新する。"""
        ...


@dataclass
class ExecuteDeps:
    """``execute`` の依存（テストは fake を注入する）。

    Attributes:
        preflight: 前提の検証（``check_watch_preconditions``）。
        provider: GitHub provider。
        herdr: Herdr の client。
        artifacts_dir: artifacts の root。
        repo_root: default branch を checkout した checkout（main checkout か linked
            worktree）の root。
        git_remote: push 先の remote。
        default_branch: 既定 branch。
        run_command: ``kaji validate-series`` 等を実行し exit code を返す。
        watch_start: ``kaji watch start`` 相当（出力する 1 行を返す）。
        kaji_prefix: 動いている kaji を起動する argv の先頭部分（``kaji_command_prefix()``。
            Issue #590）。validate と launch はこれにサブコマンド以降を足す。
        herdr_workspace: 起動先の workspace（``[execution] herdr_workspace`` から解決した ID。#705）。
    """

    preflight: Callable[[], None]
    provider: ExecuteProvider
    herdr: HerdrClient
    artifacts_dir: Path
    repo_root: Path
    git_remote: str
    default_branch: str
    run_command: Callable[[list[str]], int]
    watch_start: Callable[[], str]
    kaji_prefix: Sequence[str]
    herdr_workspace: str | None = None


def _yaml_content(draft: Draft) -> str:
    config = SeriesConfig(
        id=draft.series_id,
        strategy="sequential",
        members=[
            SeriesMember(issue=m.issue, workflow=m.workflow, profile=m.profile)
            for m in draft.members
        ],
        on_failure="stop",
    )
    payload = config.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def commit_message(draft: Draft) -> str:
    """series YAML の commit message（完全な文字列）。"""
    refs = ", ".join(f"#{m.issue}" for m in draft.members)
    return f"chore(series): add {draft.series_id} for {refs}"


class _Executor:
    def __init__(self, deps: ExecuteDeps, draft: Draft) -> None:
        self.deps = deps
        self.draft = draft
        self.git = Git(deps.repo_root)
        self.remote_ref = f"refs/remotes/{deps.git_remote}/{deps.default_branch}"
        self.done: list[str] = []

    @property
    def receipts(self) -> Receipts:
        return self.draft.receipts

    def save(self) -> None:
        save_draft(self.deps.artifacts_dir, self.draft)

    def fail(self, code: int, message: str) -> RunWatchedError:
        done = ", ".join(self.done) or "none"
        return RunWatchedError(code, f"{message} (completed stages: {done})")

    # 段 0
    def check_git(self) -> None:
        git = self.git
        # checkout の種類（main checkout か linked worktree か）は問わない。守るのは
        # default branch 上で commit / push することで、branch の完全一致がその保証（#640）。
        # detached HEAD では symbolic-ref が失敗し、空文字になる
        branch = git.run("symbolic-ref", "--short", "HEAD", check=False).stdout.strip()
        if branch != self.deps.default_branch:
            actual = f"branch {branch!r}" if branch else "a detached HEAD"
            raise self.fail(
                2,
                "run_watched execute must run in a checkout of the default branch "
                f"{self.deps.default_branch} (the main checkout or a linked worktree), "
                f"got {actual}",
            )
        staged = [p for p in git.out("diff", "--cached", "--name-only").splitlines() if p]
        if any(path != self.draft.yaml_path for path in staged):
            raise self.fail(2, f"index has staged changes other than the series YAML: {staged}")
        git.out("fetch", self.deps.git_remote, self.deps.default_branch)
        head = git.rev("HEAD")
        remote = git.rev(self.remote_ref)
        if head == remote:
            return
        intent = self.receipts.commit_intent
        if intent is not None and is_own_series_commit(git, intent, head):
            if intent.parent == remote or git.is_ancestor(head, remote):
                return
            # 自分の commit だが remote が先に進んだ: 段 4 と同じく人手の解決を求める
            raise self.fail(
                3,
                f"{self.deps.git_remote}/{self.deps.default_branch} moved; resolve by hand "
                f"(e.g. git reset --soft {intent.parent[:12]}). No rebase or force push was done",
            )
        raise self.fail(
            2,
            f"HEAD {head[:12]} differs from {self.deps.git_remote}/{self.deps.default_branch} "
            f"{remote[:12]} and is not this series commit",
        )

    # 段 6 の照合
    def series_launched(self) -> bool:
        for series in list_series(self.deps.artifacts_dir):
            if series.get("id") != self.draft.series_id:
                continue
            if series.get("status") is not None:
                return True
            for member in series.get("members") or []:
                if member.get("run_id") is not None or member.get("child_pid") is not None:
                    return True
        return False

    # 段 1
    def recheck(self) -> None:
        mine = set(self.receipts.label_intent) | set(self.receipts.labels_done)
        for member in self.draft.members:
            key = str(member.issue)
            snap = self.draft.snapshot[key]
            view = self.deps.provider.view_issue(key)
            if view.state.lower() != "open":
                raise self.fail(2, f"#{member.issue} is no longer open")
            # plan の判断に使った state:* と wf:* を照合する（自分の state:planned だけ許す）
            current = {n for n in _labels(view) if n.startswith(_RECHECK_PREFIXES)}
            expected = {n for n in snap.labels if n.startswith(_RECHECK_PREFIXES)}
            allowed = [expected]
            if member.issue in mine:
                allowed.append(expected | {"state:planned"})
            if current not in allowed:
                raise self.fail(
                    2,
                    f"#{member.issue} state/wf labels changed: {sorted(current)}"
                    f" (expected {sorted(expected)})",
                )
        self.recheck_continuations()
        document = collect_status(
            self.deps.artifacts_dir, [str(m.issue) for m in self.draft.members]
        )
        for entry in document.get("issues", []):
            if entry.get("any_run_alive") is not False or entry.get("launching") is not False:
                raise self.fail(2, f"#{entry.get('issue')} has a live or unknown run")

    def recheck_continuations(self) -> None:
        """draft の続きの member が、今も同じ止まった series の続きかを確かめる（Issue #639）。

        止まった series が ``--resume`` された・state を読めなくなった等で変わっていれば止める。
        """
        continuing = {m.issue: m.continues for m in self.draft.members if m.continues is not None}
        if not continuing:
            return
        found = find_continuations(self.deps.artifacts_dir, list(continuing))
        for issue, series_id in continuing.items():
            current = found.by_issue.get(issue)
            if current != series_id:
                detail = found.error or f"now {current or 'not a continuation'}"
                raise self.fail(2, f"#{issue} no longer continues series {series_id}: {detail}")

    # 段 2
    def ensure_yaml(self) -> Path:
        path = self.deps.repo_root / self.draft.yaml_path
        content = _yaml_content(self.draft)
        expected = self.receipts.yaml_sha256 or _sha256(content)
        if path.exists():
            if _sha256(path.read_text(encoding="utf-8")) != expected:
                raise self.fail(2, f"existing series YAML differs; refusing to overwrite: {path}")
        else:
            self.receipts.yaml_sha256 = expected
            self.save()
            generate_series_yaml(
                SeriesConfig.model_validate(yaml.safe_load(content)), path, update=False
            )
        if self.receipts.yaml_sha256 is None:
            self.receipts.yaml_sha256 = expected
            self.save()
        self.done.append("yaml")
        return path

    # 段 3
    def validate(self, path: Path) -> None:
        for argv in (
            kaji_argv(self.deps.kaji_prefix, "validate-series", str(path)),
            kaji_argv(self.deps.kaji_prefix, "run-series", str(path), "--dry-run"),
        ):
            if self.deps.run_command(argv) != 0:
                raise self.fail(2, f"{shlex.join(argv)} failed")
        self.done.append("validate")

    # 段 4
    def commit(self) -> str:
        git = self.git
        receipts = self.receipts
        if receipts.commit is None:
            head = git.rev("HEAD")
            remote = git.rev(self.remote_ref)
            intent = receipts.commit_intent
            if intent is not None and is_own_series_commit(git, intent, head):
                receipts.commit = CommitResult(sha=head, parent=intent.parent)
                self.save()
            elif head == remote:
                yaml_path = self.draft.yaml_path
                receipts.commit_intent = CommitIntent(
                    parent=remote,
                    yaml_path=yaml_path,
                    yaml_blob=git.out("hash-object", "--", yaml_path),
                    message=commit_message(self.draft),
                )
                self.save()
                git.out("add", "--", yaml_path)
                staged = [p for p in git.out("diff", "--cached", "--name-only").splitlines() if p]
                if staged != [yaml_path]:
                    raise self.fail(2, f"unexpected staged files: {staged}")
                git.out("commit", "-m", receipts.commit_intent.message)
                receipts.commit = CommitResult(sha=git.rev("HEAD"), parent=remote)
                self.save()
            else:
                raise self.fail(2, "HEAD is neither the remote nor this series commit")
        self.done.append("commit")
        return receipts.commit.sha

    def push(self, sha: str) -> None:
        git = self.git
        commit = self.receipts.commit
        assert commit is not None  # noqa: S101 - commit() の後でだけ呼ぶ
        git.out("fetch", self.deps.git_remote, self.deps.default_branch)
        remote = git.rev(self.remote_ref)
        if not git.is_ancestor(sha, remote):
            if remote != commit.parent:
                raise self.fail(
                    3,
                    f"{self.deps.git_remote}/{self.deps.default_branch} moved; resolve by hand "
                    f"(e.g. git reset --soft {commit.parent[:12]}). No rebase or force push was done",
                )
            if git.rev("HEAD") != sha:
                raise self.fail(2, "HEAD is not the series commit; refusing to push")
            pushed = git.run(
                "push",
                self.deps.git_remote,
                f"{sha}:refs/heads/{self.deps.default_branch}",
                check=False,
            )
            if pushed.returncode != 0:
                raise self.fail(3, f"git push failed: {pushed.stderr.strip()}")
        self.receipts.pushed = True
        self.save()
        self.done.append("push")

    def check_origin(self) -> str:
        """draft の起動先を確定し、起動先を変えた再実行を副作用の前に拒否する（#627 D7・#705）。"""
        workspace = self.deps.herdr_workspace
        if not workspace:
            raise self.fail(
                2, "run_watched execute requires the workspace of [execution] herdr_workspace"
            )
        recorded = self.receipts.herdr_workspace_id
        if recorded is not None and recorded != workspace:
            raise self.fail(
                2,
                f"draft {self.draft.draft_id} was started in workspace {recorded}, but "
                f"[execution] herdr_workspace now resolves to {workspace}. Run "
                f"`herdr workspace list`, set herdr_workspace back to the label of {recorded} in "
                f"{self.deps.repo_root / '.kaji' / 'config.local.toml'}, and re-run execute with "
                "the same draft",
            )
        if recorded is None:
            self.receipts.herdr_workspace_id = workspace
            self.save()
        return workspace

    def record_member_origins(self, workspace: str) -> None:
        """段 5 より前に、まだラベルを付けていない member の起動元を書く（#627 D3）。

        同じ draft の再実行で、既に同じ series の記録があれば書き換えない。
        """
        store = WatchStore(self.deps.artifacts_dir)
        for member in self.draft.members:
            if member.issue in self.receipts.labels_done:
                continue
            existing = store.load_issue_origin_record(member.issue)
            if existing is not None and existing.series_id == self.draft.series_id:
                continue
            store.save_issue_origin(member.issue, workspace, self.draft.series_id)

    # 段 5
    def label(self, launched: bool) -> None:
        receipts = self.receipts
        for member in self.draft.members:
            if launched and member.issue in receipts.labels_done:
                continue
            key = str(member.issue)
            if "state:planned" not in _labels(self.deps.provider.view_issue(key)):
                if member.issue not in receipts.label_intent:
                    receipts.label_intent.append(member.issue)
                    self.save()
                self.deps.provider.edit_issue(key, add_labels=["state:planned"])
            if member.issue not in receipts.labels_done:
                receipts.labels_done.append(member.issue)
                self.save()
        self.done.append("labels")

    # 段 6
    def launch(self, path: Path, workspace: str) -> None:
        herdr = self.deps.herdr
        label = f"{SERIES_TAB_PREFIX}{self.draft.series_id}"
        command = shlex.join(kaji_argv(self.deps.kaji_prefix, "run-series", self.draft.yaml_path))
        receipt = self.receipts.tab
        pane_id: str | None = None
        reusable: str | None = None
        for tab in tabs_with_label(herdr.list_tabs(), label):
            tab_pane = tab.pane_id
            if tab_pane is None and receipt is not None and receipt.tab_id == tab.tab_id:
                # pane を一覧から解決できないときは、自分が作ったタブの receipt で補う
                tab_pane = receipt.pane_id
            # 起動元にあるタブだけを自分のものとする（#627 D6）。receipt の一致は、Herdr が
            # workspace を返さないタブに限って補う（別 workspace と分かるタブの再利用根拠にしない）
            ours = tab.workspace_id == workspace or (
                tab.workspace_id is None and receipt is not None and receipt.tab_id == tab.tab_id
            )
            if tab_pane is None:
                if ours:
                    raise self.fail(3, f"cannot resolve the pane of tab {label}")
                continue
            foreground, commands = herdr.pane_foreground(tab_pane)
            if foreground_has(commands, "run-series"):
                # 起動済み（workspace に関係なく二重起動を防ぐ。#627 D6）
                self.receipts.series_pane = tab_pane
                self.save()
                self.done.append("launch")
                return
            if not ours:
                # 起動元の外にあるシェル待ちのタブは再利用しない（#627 D6）
                continue
            if foreground != "shell_only":
                raise self.fail(2, f"tab {label} is busy with another command")
            if reusable is None:
                reusable = tab_pane
        pane_id = reusable
        if pane_id is None:
            tab_id, pane_id = herdr.create_tab(label, self.deps.repo_root, workspace)
            self.receipts.tab = TabReceipt(tab_id=tab_id, pane_id=pane_id)
            self.save()
        self.receipts.launch_intent = True
        self.save()
        herdr.run_in_pane(pane_id, command)
        self.receipts.series_pane = pane_id
        self.save()
        self.done.append("launch")

    def run(self) -> JsonDict:
        self.deps.preflight()
        workspace = self.check_origin()
        self.check_git()
        launched = self.series_launched()
        if not launched:
            self.recheck()
        path = self.ensure_yaml()
        self.validate(path)
        if not launched:
            self.recheck()
        sha = self.commit()
        self.push(sha)
        if not launched:
            self.recheck()
        self.record_member_origins(workspace)
        self.label(launched)
        if self.series_launched():
            self.done.append("launch")
        else:
            self.recheck()
            self.launch(path, workspace)
        self.receipts.watch = self.deps.watch_start()
        self.save()
        return {
            "series_id": self.draft.series_id,
            "yaml": self.draft.yaml_path,
            "commit": sha,
            "series_pane": self.receipts.series_pane,
            "watch": self.receipts.watch,
        }


def run_execute(deps: ExecuteDeps, draft_id: str) -> JsonDict:
    """``execute`` を実行し、出力 JSON を返す。

    Raises:
        RunWatchedError: 前提違反・相違（exit 2）、解決に人手が要る状況（exit 3）。
        WatchPreconditionError: ``[watch]``・ラベル・Herdr の前提違反（exit 2）。
    """
    draft = load_draft(deps.artifacts_dir, draft_id)
    return _Executor(deps, draft).run()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def create_parser() -> argparse.ArgumentParser:
    """CLI の parser。"""
    parser = argparse.ArgumentParser(description="deterministic steps of /kaji-run-watched")
    parser.add_argument("--workdir", default=".", help="Working directory of the repo")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="classify Issues and save a draft (no GitHub writes)")
    plan.add_argument("--issues", required=True, help="comma separated Issue numbers (in order)")
    plan.add_argument(
        "--workflow",
        help="workflow stem, file name or path for all members, optionally :<profile>",
    )
    plan.add_argument(
        "--member", action="append", default=[], help="<issue>=<workflow>[:<profile>]"
    )
    plan.add_argument("--chosen-by-skill", action="store_true")
    plan.add_argument("--order-ambiguous", action="store_true")
    execute = sub.add_parser("execute", help="run the stages of a saved draft")
    execute.add_argument("--draft", required=True)
    return parser


def _parse_issues(value: str) -> list[int]:
    issues = [int(part.strip().lstrip("#")) for part in value.split(",") if part.strip()]
    if not issues or any(issue <= 0 for issue in issues) or len(set(issues)) != len(issues):
        raise ValueError(f"invalid --issues: {value}")
    return issues


def _parse_members(values: list[str]) -> dict[int, str]:
    """``<issue>=<workflow>[:<profile>]`` を Issue ごとの値にする（profile の分割は ``run_plan``）。"""
    result: dict[int, str] = {}
    for value in values:
        issue, sep, workflow = value.partition("=")
        if not sep or not workflow:
            raise ValueError(f"invalid --member: {value}")
        result[int(issue.strip().lstrip("#"))] = workflow.strip()
    return result


def _run_command(argv: list[str]) -> int:
    return subprocess.run(argv, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    """CLI の entrypoint（0 = 成功、2 = 前提違反・相違、3 = 人手での解決・予期しない例外）。"""
    args = create_parser().parse_args(argv)
    try:
        config = KajiConfig.discover(start_dir=Path(args.workdir).resolve())
        artifacts_dir = resolve_artifacts_dir(config)
        if args.command == "plan":
            from ..providers import get_provider

            code, document = run_plan(
                PlanDeps(
                    provider=get_provider(config),
                    artifacts_dir=artifacts_dir,
                    repo_root=config.repo_root,
                    profiles=config.profiles,
                    configured_profile=config.execution.profile,
                    configured_source=config.execution.profile_source,
                ),
                _parse_issues(args.issues),
                workflow=args.workflow,
                member_workflows=_parse_members(args.member),
                chosen_by_skill=args.chosen_by_skill,
                order_ambiguous=args.order_ambiguous,
            )
            print(json.dumps(document, ensure_ascii=False))
            return code
        # 段 1 より前に解決する（失敗しても YAML・commit・label・タブ・receipt を作らない。Issue #590）
        kaji_prefix = kaji_command_prefix()
        context = check_watch_preconditions(config, require_herdr=True, workspace_from="config")
        herdr = CliHerdrClient(context.herdr_bin or "herdr")
        github = config.provider.github if config.provider is not None else None

        def _watch_start() -> str:
            from ..watch import service

            return service.start(context, herdr)

        deps = ExecuteDeps(
            preflight=lambda: None,
            provider=context.provider,
            herdr=herdr,
            artifacts_dir=artifacts_dir,
            repo_root=config.repo_root,
            git_remote=github.git_remote if github is not None else "origin",
            default_branch=github.default_branch if github is not None else "main",
            run_command=_run_command,
            watch_start=_watch_start,
            kaji_prefix=kaji_prefix,
            herdr_workspace=context.herdr_workspace_id,
        )
        print(json.dumps(run_execute(deps, args.draft), ensure_ascii=False))
        return 0
    except (
        ConfigNotFoundError,
        ConfigLoadError,
        WatchPreconditionError,
        SelfCommandError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except RunWatchedError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001 - 予期しない例外は exit 3
        print(f"Error: unexpected failure: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())

"""GitHubProvider: ``gh`` CLI 経由の Issue CRUD + IssueContext 解決。

Phase 1-2 で `cli_main.py` 上に書かれていた pass-through wrapper を
provider 化する。**Phase 3-ab の段階では `cli_main.py` の dispatcher は
切替えない**ため、本クラスは PR-3c で `get_provider()` 経由で初めて呼ばれる
（phase3-design.md § ロールアウト戦略, L226-244）。

外部挙動は変えず、構造のみ provider に集約する。
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Final, Literal, NoReturn, cast
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, StrictStr, TypeAdapter, ValidationError

from ..gh import GhCall, GhTimeoutError, run_gh
from ._mappings import labels_to_branch_prefix
from .context import (
    build_branch_name,
    build_design_path,
    build_worktree_dir,
    derive_slug_from_title,
    format_issue_ref,
)
from .models import Comment, Issue, IssueContext, Label, PullRequest


class GitHubProviderError(RuntimeError):
    """``gh`` CLI 起動失敗 / 戻り値非ゼロ等。"""


class _StrictRestComment(BaseModel):
    """REST の Issue コメントのうち、判定の読み取りに欠かせない項目（Issue #720）。"""

    body: StrictStr
    created_at: Annotated[StrictStr, Field(min_length=1)]


# ``--slurp`` の出力。コメントが 0 件でもページは 1 つある（``[[]]``）ため、空の外側配列は異常とする。
_STRICT_COMMENT_PAGES: Final[TypeAdapter[list[list[_StrictRestComment]]]] = TypeAdapter(
    Annotated[list[list[_StrictRestComment]], Field(min_length=1)]
)


class _PullRequestPayload(BaseModel):
    """``gh pr view`` / ``gh pr list`` の応答のうち、merge と削除の判断に使う項目（Issue #721）。"""

    model_config = ConfigDict(strict=True)

    number: int = Field(gt=0)
    url: str = Field(min_length=1)
    state: Literal["OPEN", "CLOSED", "MERGED"]
    headRefName: str = Field(min_length=1)  # noqa: N815 — gh の JSON の項目名
    headRefOid: str = Field(pattern=r"^[0-9a-f]{40}$")  # noqa: N815
    isCrossRepository: bool  # noqa: N815

    def as_model(self) -> PullRequest:
        return PullRequest(
            number=self.number,
            url=self.url,
            state=self.state,
            head_branch=self.headRefName,
            head_sha=self.headRefOid,
            is_cross_repository=self.isCrossRepository,
        )


_PULL_REQUEST_FIELDS: Final = ",".join(_PullRequestPayload.model_fields)
_PULL_REQUEST_PAGE: Final[TypeAdapter[list[_PullRequestPayload]]] = TypeAdapter(
    list[_PullRequestPayload]
)
# 同じ branch 名の PR がこの件数に達したら、取りこぼしを疑って失敗にする。
_PULL_REQUEST_LIMIT: Final = 200
_PULL_REQUEST_URL: Final = re.compile(r"https://github\.com/[^/]+/[^/]+/pull/[1-9][0-9]*")


def _reject_json_constant(name: str) -> NoReturn:
    """``json.loads`` が既定で受理する、JSON の文法にない定数（``NaN`` など）を拒否する。"""
    raise ValueError(f"{name} is not valid JSON")


# kaji marker: review state を comment body 先頭に埋め込む HTML コメント。
# 1 行目に置き、2 行目以降が user body。GitHub UI 上では HTML コメントとして
# 不可視のため、UI の review 体験を壊さない。self-PR では ``gh pr review --approve``
# が GitHub API で 422 拒否されるため、本 marker 付き comment を Issue Comments API
# に投稿することで approve シグナルを表現する（``cli_main._github_pr_review`` 参照）。
_KAJI_REVIEW_MARKER_PREFIX = "<!-- kaji-review: state="
_KAJI_REVIEW_MARKER_SUFFIX = " -->"

_REVIEW_STATES_VALID = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED"}

# Issue #372: kaji が要求する gh の最低 version（Issue #671: kaji doctor と共有するため公開名）。`view_issue()` の
# `--json stateReason` は gh v2.50.0 で `IssueFields` に追加された field で
# あり、それ未満は `Unknown JSON field: "stateReason"` で exit 1 になる。
MIN_GH_VERSION: Final[tuple[int, int, int]] = (2, 50, 0)
GH_VERSION_RE: Final = re.compile(r"^gh version (\d+)\.(\d+)\.(\d+)")
_GH_INSTALL_URL: Final = "https://github.com/cli/cli#installation"


def build_kaji_review_marker(state: str) -> str:
    """``state`` から marker 文字列（先頭行のみ、改行なし）を組み立てる。

    Args:
        state: ``APPROVED`` / ``CHANGES_REQUESTED`` / ``COMMENTED`` のいずれか。

    Raises:
        ValueError: 不明な state。
    """
    if state not in _REVIEW_STATES_VALID:
        raise ValueError(f"invalid review state {state!r}: expected one of {_REVIEW_STATES_VALID}")
    return f"{_KAJI_REVIEW_MARKER_PREFIX}{state}{_KAJI_REVIEW_MARKER_SUFFIX}"


def _comment_url(stdout: str) -> str:
    """``gh issue comment`` stdout から作成コメント URL を取り出す。

    Issue #288: 取得できない場合（空 stdout / URL 形式でない）は空文字を返し、
    コメント投稿自体は失敗させない（``ref`` は best-effort な参照値）。
    """
    first_line = stdout.strip().splitlines()[0].strip() if stdout.strip() else ""
    return first_line if first_line.startswith(("http://", "https://")) else ""


@dataclass
class GitHubProvider:
    """``gh`` CLI を subprocess で叩く provider。

    Attributes:
        repo: ``owner/name`` 形式。``provider.github.repo`` config 由来。
        repo_root: 設計書 path / worktree path 計算に必要。
        default_branch: ``provider.github.default_branch`` config 由来。``main`` 等。
            `IssueContext.default_branch` の source として用いる
            （phase3d-design.md § 2 / § 3）。
        git_remote: ``provider.github.git_remote`` config 由来。default ``"origin"``。
            `IssueContext.git_remote` の source。skill 内 ``git push`` / ``git fetch``
            等の対象 remote 名。
        worktree_prefix: ``[paths].worktree_prefix`` config 由来。worktree dir 名の
            先頭 segment。空文字（無設定）なら ``build_worktree_dir`` 側で ``"kaji"``
            にフォールバックする（Issue #215）。
        design_dir: ``[paths].design_dir`` config 由来。``IssueContext.design_path`` の
            directory。空文字（無設定）なら ``build_design_path`` 側で legacy default
            ``draft/design`` にフォールバックする（Issue #397）。
        retry_reads: 読み取りの ``gh`` が時間切れになったとき、1 回だけやり直すか（Issue #783）。
            呼び出し側が繰り返す読み取りには ``without_read_retry()`` を使う。
    """

    repo: str
    repo_root: Path
    default_branch: str = "main"
    git_remote: str = "origin"
    worktree_prefix: str = ""
    design_dir: str = ""
    retry_reads: bool = True

    # gh version probe の memo（Issue #372）。dataclass の等価性・repr からは除外する。
    _gh_version: tuple[int, int, int] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _gh_version_probed: bool = field(default=False, init=False, repr=False, compare=False)

    @property
    def is_readonly(self) -> bool:
        return False

    def without_read_retry(self) -> GitHubProvider:
        """読み取りの時間切れをやり直さない複製を返す。

        呼び出し側が同じ読み取りを繰り返すときに使う（Issue #783）。
        """
        clone = copy.copy(self)
        clone.retry_reads = False
        return clone

    # -------- 内部 ----------

    @property
    def _read(self) -> GhCall:
        return GhCall.READ if self.retry_reads else GhCall.READ_ONCE

    def _detect_gh_version(self) -> tuple[int, int, int] | None:
        """``gh --version`` を起動し ``(major, minor, patch)`` を返す。

        解析できない場合（未知フォーマット・probe 失敗）は ``None``（fail-open）。
        ``_run_gh()`` の内部で使われるため、無限再帰を避けて ``run_gh`` を
        直接呼ぶ。

        Returns:
            解析できた場合は int 3 要素の tuple。解析不能なら ``None``。
        """
        try:
            proc = run_gh(
                ["--version"], call=self._read, check=False, capture_output=True, text=True
            )
        except (OSError, GhTimeoutError):
            return None
        if proc.returncode != 0:
            return None
        first_line = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
        match = GH_VERSION_RE.match(first_line)
        if match is None:
            return None
        major, minor, patch = (int(group) for group in match.groups())
        return (major, minor, patch)

    def _ensure_gh_version(self) -> None:
        """``gh`` version が ``MIN_GH_VERSION`` 未満なら actionable な例外を送出する。

        probe 結果はインスタンス内で memo 化し、以降の呼び出しは ``gh --version``
        を再実行しない。

        Raises:
            GitHubProviderError: 検出した version が ``MIN_GH_VERSION`` 未満の場合。
        """
        if not self._gh_version_probed:
            self._gh_version = self._detect_gh_version()
            self._gh_version_probed = True
        version = self._gh_version
        if version is None:
            return  # fail-open: 独自ビルド等を無条件に弾かない
        if version < MIN_GH_VERSION:
            detected = ".".join(str(part) for part in version)
            required = ".".join(str(part) for part in MIN_GH_VERSION)
            raise GitHubProviderError(
                f"gh {detected} is too old for provider.type='github' "
                f"(kaji requires gh >= {required}). kaji requests the `stateReason` "
                f"JSON field when reading issues, which gh added in v{required}; "
                'older gh exits with `Unknown JSON field: "stateReason"`. '
                f"Upgrade GitHub CLI: {_GH_INSTALL_URL}"
            )

    def _run_gh(
        self,
        *args: str,
        call: GhCall,
        capture: bool = True,
        stdin_text: str | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """``gh`` を subprocess で起動。

        Phase 3-ab では ``--repo`` を明示し、cwd 非依存で動作する。

        Args:
            args: ``gh`` に渡す引数。
            call: 呼び出しの用途（読み取りは ``self._read``、書き込みは ``GhCall.WRITE``）。
            capture: stdout / stderr を取得するか。
            stdin_text: 標準入力に渡す文字列。``None`` なら渡さない。
            cwd: ``gh`` を動かす場所。``None`` なら今の場所。

        Raises:
            GitHubProviderError: ``gh`` がない、起動できない、または時間内に終わらなかった。
        """
        if shutil.which("gh") is None:
            raise GitHubProviderError(
                "'gh' CLI not found in PATH. Install GitHub CLI to use provider.type='github'."
            )
        self._ensure_gh_version()
        try:
            return run_gh(
                args,
                call=call,
                check=False,
                capture_output=capture,
                text=True,
                input=stdin_text,
                cwd=cwd,
            )
        except OSError as exc:
            raise GitHubProviderError(f"failed to invoke 'gh': {exc}") from exc
        except GhTimeoutError as exc:
            raise GitHubProviderError(str(exc)) from exc

    def _gh_json(self, *args: str) -> object:
        """``gh ... --json ...`` を起動し JSON を parse して返す。"""
        proc = self._run_gh(*args, call=self._read)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise GitHubProviderError(f"gh returned invalid JSON: {exc}") from exc

    def _gh_api_pages(
        self, *args: str, parse_constant: Callable[[str], object] | None = None
    ) -> list[object]:
        """``gh api --paginate --slurp`` を起動し、page の配列を加工せずに返す。

        ``gh api --paginate`` は page ごとに別々の JSON を出力するため、既存 ``_gh_json``
        （stdout 全体への単一 ``json.loads``）は 2 page 以上で invalid JSON になる。``--slurp``
        は「各 page の JSON を要素として包んだ外側配列」を返すので、それを 1 回 parse する。

        Args:
            args: ``gh api --paginate --slurp`` に続ける引数。
            parse_constant: ``NaN`` / ``Infinity`` / ``-Infinity`` の扱い（``json.loads`` に渡す）。
                ``None`` なら ``json.loads`` の既定どおり受理する。
        """
        proc = self._run_gh("api", "--paginate", "--slurp", *args, call=self._read)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh api failed (exit {proc.returncode}): "
                f"{proc.stderr.strip() or proc.stdout.strip()}"
            )
        try:
            pages = json.loads(proc.stdout, parse_constant=parse_constant)
        except json.JSONDecodeError as exc:
            raise GitHubProviderError(f"gh api returned invalid JSON: {exc}") from exc
        if not isinstance(pages, list):
            raise GitHubProviderError("gh api --slurp did not return an outer array")
        return pages

    def _gh_json_slurp(self, *args: str) -> list[object]:
        """複数 page の JSON を 1 段 flatten して返す（list endpoint 専用、Issue #304）。"""
        pages = self._gh_api_pages(*args)
        flattened: list[object] = []
        for page in pages:
            if isinstance(page, list):
                flattened.extend(page)
            else:
                flattened.append(page)
        return flattened

    @staticmethod
    def _parse_rest_issue(payload: dict[str, object]) -> Issue:
        """GitHub REST ``GET /repos/{repo}/issues`` の 1 要素を `Issue` に写像する。"""
        labels_raw = payload.get("labels", []) or []
        labels: list[Label] = []
        if isinstance(labels_raw, list):
            for entry in labels_raw:
                if isinstance(entry, dict):
                    labels.append(Label(name=str(entry.get("name", "") or "")))
                elif isinstance(entry, str):
                    labels.append(Label(name=entry))
        number = payload.get("number")
        title = str(payload.get("title", "") or "")
        return Issue(
            id=str(number) if number is not None else "",
            title=title,
            body=str(payload.get("body", "") or ""),
            state=str(payload.get("state", "open") or "open").lower(),
            labels=labels,
            comments=[],
            slug=derive_slug_from_title(title),
        )

    @staticmethod
    def _parse_rest_comment(payload: dict[str, object]) -> Comment:
        """GitHub REST ``GET /repos/{repo}/issues/{n}/comments`` の 1 要素を `Comment` に写像する。"""
        user = payload.get("user")
        author = ""
        if isinstance(user, dict):
            author = str(user.get("login", "") or "")
        return Comment(
            author=author,
            body=str(payload.get("body", "") or ""),
            created_at=str(payload.get("created_at", "") or ""),
        )

    @staticmethod
    def _parse_issue_payload(payload: dict[str, object]) -> Issue:
        """``gh issue view --json ...`` 出力を `Issue` に詰める。"""
        labels_raw = payload.get("labels", []) or []
        labels: list[Label] = []
        if isinstance(labels_raw, list):
            for entry in labels_raw:
                if isinstance(entry, dict):
                    labels.append(
                        Label(
                            name=str(entry.get("name", "")),
                            description=str(entry.get("description", "") or ""),
                            color=str(entry.get("color", "") or ""),
                        )
                    )
                elif isinstance(entry, str):
                    labels.append(Label(name=entry))
        comments_raw = payload.get("comments", []) or []
        comments: list[Comment] = []
        if isinstance(comments_raw, list):
            for entry in comments_raw:
                if isinstance(entry, dict):
                    author_obj = entry.get("author")
                    author = ""
                    if isinstance(author_obj, dict):
                        author = str(author_obj.get("login", "") or "")
                    elif isinstance(author_obj, str):
                        author = author_obj
                    comments.append(
                        Comment(
                            author=author,
                            body=str(entry.get("body", "") or ""),
                            created_at=str(entry.get("createdAt", "") or ""),
                        )
                    )
        number = payload.get("number")
        title = str(payload.get("title", "") or "")
        return Issue(
            id=str(number) if number is not None else "",
            title=title,
            body=str(payload.get("body", "") or ""),
            state=str(payload.get("state", "open") or "open").lower(),
            labels=labels,
            comments=comments,
            slug=derive_slug_from_title(title),
            state_reason=str(payload.get("stateReason", "") or "").lower(),
        )

    # -------- CRUD ----------

    def create_issue(
        self,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
        slug: str | None = None,
    ) -> Issue:
        # `slug` は GitHub では title 由来で導出するため引数は受け取るが採用しない
        del slug
        args = ["issue", "create", "--repo", self.repo, "--title", title, "--body", body]
        for label in labels or []:
            args.extend(["--label", label])
        proc = self._run_gh(*args, call=GhCall.WRITE)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh issue create failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        # gh issue create は URL を stdout に出すので末尾の数値を取り出す
        url = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
        issue_number = url.rsplit("/", 1)[-1]
        if not issue_number.isdigit():
            raise GitHubProviderError(
                f"gh issue create did not return a recognizable issue URL: {proc.stdout!r}"
            )
        return self.view_issue(issue_number)

    def view_issue(self, issue_id: str) -> Issue:
        """Issue を 1 件取得する。

        取得できなかった本文を空本文として返すと、書き戻す呼び出し側が元の本文を失う。
        そのため ``body`` が文字列でない応答は失敗にする（空文字列は正当な空本文、Issue #713）。

        Raises:
            GitHubProviderError: ``gh`` が失敗した、または応答に文字列の ``body`` がない。
        """
        payload = self._gh_json(
            "issue",
            "view",
            issue_id,
            "--repo",
            self.repo,
            "--json",
            "number,title,body,state,stateReason,labels,comments",
        )
        if not isinstance(payload, dict):
            raise GitHubProviderError("gh issue view returned non-object JSON")
        if not isinstance(payload.get("body"), str):
            raise GitHubProviderError("gh issue view returned no string 'body'")
        return self._parse_issue_payload(payload)

    def edit_issue(
        self,
        issue_id: str,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> Issue:
        """Issue を更新し、更新後の Issue を取得して返す。

        本文は標準入力で渡す。引数 1 つの長さには OS の上限があり、長い本文を渡せないため
        （Issue #713）。

        Raises:
            GitHubProviderError: 更新、または更新後の取得に失敗した。
        """
        args = ["issue", "edit", issue_id, "--repo", self.repo]
        if title is not None:
            args.extend(["--title", title])
        if body is not None:
            args.extend(["--body-file", "-"])
        for label in add_labels or []:
            args.extend(["--add-label", label])
        for label in remove_labels or []:
            args.extend(["--remove-label", label])
        proc = self._run_gh(*args, call=GhCall.WRITE, stdin_text=body)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh issue edit failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return self.view_issue(issue_id)

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        proc = self._run_gh(
            "issue", "comment", issue_id, "--repo", self.repo, "--body", body, call=GhCall.WRITE
        )
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh issue comment failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        # gh issue comment は created_at / author を返さない。Phase 3-ab では
        # 詳細不要として最小情報のみ返す。詳細が要る呼び出しは view_issue 経由。
        # Issue #288: stdout 1 行目の作成コメント URL を `Comment.ref` に載せる
        # （gh CLI の `CommentableRun` が `--quiet` 以外で必ず出力する）。
        return Comment(author="", body=body, created_at="", ref=_comment_url(proc.stdout))

    def close_issue(self, issue_id: str, reason: str | None = None) -> Issue:
        args = ["issue", "close", issue_id, "--repo", self.repo]
        if reason:
            args.extend(["--reason", reason])
        proc = self._run_gh(*args, call=GhCall.WRITE)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh issue close failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return self.view_issue(issue_id)

    def list_issues(
        self,
        *,
        state: str = "open",
        labels: list[str] | None = None,
        limit: int | None = None,
    ) -> list[Issue]:
        args = [
            "issue",
            "list",
            "--repo",
            self.repo,
            "--state",
            state,
            "--json",
            "number,title,body,state,labels",
        ]
        if labels:
            args.extend(["--label", ",".join(labels)])
        if limit is not None:
            args.extend(["--limit", str(limit)])
        payload = self._gh_json(*args)
        if not isinstance(payload, list):
            raise GitHubProviderError("gh issue list returned non-array JSON")
        result: list[Issue] = []
        for entry in payload:
            if isinstance(entry, dict):
                result.append(self._parse_issue_payload(entry))
        return result

    def list_labels(self) -> list[Label]:
        payload = self._gh_json(
            "label",
            "list",
            "--repo",
            self.repo,
            "--json",
            "name,description,color",
            "--limit",
            "200",
        )
        if not isinstance(payload, list):
            raise GitHubProviderError("gh label list returned non-array JSON")
        out: list[Label] = []
        for entry in payload:
            if isinstance(entry, dict):
                out.append(
                    Label(
                        name=str(entry.get("name", "")),
                        description=str(entry.get("description", "") or ""),
                        color=str(entry.get("color", "") or ""),
                    )
                )
        return out

    def list_labels_all(self) -> list[Label]:
        """repo のラベルを件数の上限なく全件返す（``gh api --paginate --slurp``、Issue #584）。

        ``list_labels()`` は 200 件で打ち切るため、不足ラベルの判定にはこちらを使う。

        Raises:
            GitHubProviderError: ``gh`` が無い・失敗した・不正な JSON を返した。
        """
        raw = self._gh_json_slurp(f"repos/{self.repo}/labels?per_page=100")
        out: list[Label] = []
        for entry in raw:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                raise GitHubProviderError("gh api returned a label without a name")
            out.append(
                Label(
                    name=str(entry["name"]),
                    description=str(entry.get("description", "") or ""),
                    color=str(entry.get("color", "") or ""),
                )
            )
        return out

    def create_label(self, name: str, color: str, description: str) -> bool:
        """ラベルを 1 つ作る（``gh label create``、``--force`` なし、Issue #584）。

        既存ラベルの名前・色・説明は変えない。

        Returns:
            作成したら ``True``。同名のラベルが既にあった（取得と作成の間に他者が作った）なら
            ``False``。

        Raises:
            GitHubProviderError: 作成に失敗した（権限不足・未認証・通信失敗など）。
        """
        proc = self._run_gh(
            "label",
            "create",
            name,
            "--repo",
            self.repo,
            "--color",
            color,
            "--description",
            description,
            call=GhCall.WRITE,
        )
        if proc.returncode == 0:
            return True
        message = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        if "already exists" in message.lower():
            return False
        raise GitHubProviderError(
            f"gh label create {name!r} failed (exit {proc.returncode}): {message}"
        )

    # -------- Incident search (Issue #304) ----------

    def search_issues_all(self, *, labels: list[str], state: str = "all") -> list[Issue]:
        """label で絞った Issue を全件 pagination で返す（``gh api --paginate --slurp``）。

        REST ``GET /repos/{repo}/issues`` は PR も返す（GitHub は全 PR を issue とみなす）ため、
        ``pull_request`` キーを持つ要素は flatten 後に除外する。``gh issue list --limit`` は
        上限依存があるため使わない（全件 pagination の契約 — #303 決定 F）。
        """
        query = f"repos/{self.repo}/issues?state={state}"
        if labels:
            # ラベル名ごとに percent-encode し、区切りのカンマだけを生のまま残す。
            query += "&labels=" + ",".join(quote(name, safe="") for name in labels)
        query += "&per_page=100"
        raw = self._gh_json_slurp(query)
        result: list[Issue] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            if "pull_request" in entry:
                continue
            result.append(self._parse_rest_issue(entry))
        return result

    def _issue_comments_query(self, issue_id: str) -> str:
        return f"repos/{self.repo}/issues/{issue_id}/comments?per_page=100"

    def list_issue_comments_all(self, issue_id: str) -> list[Comment]:
        """対象 Issue の全コメントを pagination で取得する（``gh api --paginate --slurp``）。"""
        raw = self._gh_json_slurp(self._issue_comments_query(issue_id))
        result: list[Comment] = []
        for entry in raw:
            if isinstance(entry, dict):
                result.append(self._parse_rest_comment(entry))
        return result

    def list_issue_comments_strict(self, issue_id: str) -> list[Comment]:
        """全コメントを取得し、page・要素・必須項目のどれかが壊れていれば失敗する（Issue #720）。

        ``list_issue_comments_all()`` は辞書でない要素を捨て、欠けた本文を空文字にする。
        差し戻しの有無を読む用途では、その欠落が「差し戻しなし」に見えるため使えない。

        Raises:
            GitHubProviderError: 取得に失敗した、または応答を解釈できない。
        """
        try:
            pages = self._gh_api_pages(
                self._issue_comments_query(issue_id), parse_constant=_reject_json_constant
            )
        except (ValueError, RecursionError) as exc:
            # UTF-8 でない出力、JSON にない定数、桁数や深さの上限を超えてデコードできない値。
            raise GitHubProviderError(f"gh api returned undecodable output: {exc}") from exc
        try:
            _STRICT_COMMENT_PAGES.validate_python(pages)
        except ValidationError as exc:
            first = exc.errors(include_url=False, include_input=False)[0]
            location = ".".join(str(part) for part in first["loc"]) or "response"
            raise GitHubProviderError(
                f"gh api returned an unexpected comment list: {location}: {first['msg']}"
            ) from exc
        return [
            self._parse_rest_comment(entry)
            for page in cast("list[list[dict[str, object]]]", pages)
            for entry in page
        ]

    # -------- Context ----------

    def resolve_issue_context(self, issue_id: str) -> IssueContext:
        """label / title から `IssueContext` を組み立てる。

        Phase 3-ab では view_issue を 1 度呼び、label と title の両方を取得する。
        cache 戦略は `prompt.py` 側（kaji run プロセス境界）で適用する想定
        （phase3-design.md § IssueContext の解決タイミング, L314-322）。
        """
        issue = self.view_issue(issue_id)
        label_names = [label.name for label in issue.labels]
        prefix, fallback = labels_to_branch_prefix(label_names)
        slug = issue.slug or derive_slug_from_title(issue.title)
        return IssueContext(
            issue_id=issue.id,
            issue_ref=format_issue_ref(issue.id),
            issue_input=issue.id,
            slug=slug,
            branch_prefix=prefix,
            branch_name=build_branch_name(prefix, issue.id),
            worktree_dir=build_worktree_dir(prefix, issue.id, self.repo_root, self.worktree_prefix),
            design_path=build_design_path(issue.id, slug, self.design_dir),
            provider_type="github",
            branch_prefix_fallback=fallback,
            default_branch=self.default_branch,
            git_remote=self.git_remote,
        )

    # -------- Pull request (Issue #721) ----------

    def has_open_pull_request(self, branch_name: str) -> bool:
        """head が ``branch_name`` の、開いた PR があるか。

        どの PR を扱うかは ``pull_request_target`` が決める。fork にある同名の branch の PR も数える。

        Args:
            branch_name: head の branch 名。

        Returns:
            1 件以上あれば真。

        Raises:
            GitHubProviderError: 取得に失敗した、または応答が期待と違う。
        """
        payload = self._gh_json(
            "pr",
            "list",
            "--repo",
            self.repo,
            "--head",
            branch_name,
            "--state",
            "open",
            "--json",
            "number,headRefName",
        )
        if not isinstance(payload, list):
            raise GitHubProviderError("gh pr list returned non-array JSON")
        return bool(payload)

    def create_pull_request(
        self, *, worktree: Path, title: str, body: str, base: str, head: str | None
    ) -> str:
        """PR を作り、その URL を返す（Issue #815）。

        Args:
            worktree: PR にする branch の worktree。``gh`` をここで動かす。
            title: PR の題名。
            body: PR の本文。
            base: 作成先の branch。
            head: PR にする branch。渡すと、``gh`` は手元の branch を push しない。
                ``None`` なら ``worktree`` の branch を ``gh`` が選ぶ。

        Returns:
            作った PR の URL。

        Raises:
            GitHubProviderError: ``gh`` が失敗した、時間切れになった、または出力の最後の行が PR の
                URL でない。PR ができていないとは限らない。
        """
        args = ["pr", "create", "--repo", self.repo, "--base", base]
        if head is not None:
            args.extend(["--head", head])
        args.extend(["--title", title, "--body-file", "-"])
        proc = self._run_gh(*args, call=GhCall.WRITE, stdin_text=body, cwd=worktree)
        output = "\n".join(text for text in (proc.stderr.strip(), proc.stdout.strip()) if text)
        if proc.returncode != 0:
            raise GitHubProviderError(f"gh pr create failed (exit {proc.returncode}): {output}")
        url = proc.stdout.rstrip("\n").rpartition("\n")[2]
        if _PULL_REQUEST_URL.fullmatch(url) is None:
            raise GitHubProviderError(
                f"the last line of gh pr create is not the URL of a pull request: {output}"
            )
        return url

    def view_pull_request(self, number: int) -> PullRequest:
        """PR 1 件の現在の状態を番号で取得する。

        Args:
            number: PR の番号。

        Returns:
            現在の状態。

        Raises:
            GitHubProviderError: 取得に失敗した、応答が期待と違う、または別の番号の PR が返った。
        """
        payload = self._gh_json(
            "pr", "view", str(number), "--repo", self.repo, "--json", _PULL_REQUEST_FIELDS
        )
        try:
            pull_request = _PullRequestPayload.model_validate(payload).as_model()
        except ValidationError as exc:
            raise GitHubProviderError(f"gh pr view returned unexpected data: {exc}") from exc
        if pull_request.number != number:
            raise GitHubProviderError(
                f"gh pr view returned PR #{pull_request.number} for PR #{number}"
            )
        return pull_request

    def list_branch_pull_requests(self, branch_name: str) -> list[PullRequest]:
        """head が ``branch_name`` の、この repository の PR を、状態を問わず返す。

        fork にある同名の branch の PR は含めない。

        Args:
            branch_name: head の branch 名。

        Returns:
            一致する PR。

        Raises:
            GitHubProviderError: 取得に失敗した、応答が期待と違う、または件数が多すぎる。
        """
        payload = self._gh_json(
            "pr",
            "list",
            "--repo",
            self.repo,
            "--head",
            branch_name,
            "--state",
            "all",
            "--limit",
            str(_PULL_REQUEST_LIMIT),
            "--json",
            _PULL_REQUEST_FIELDS,
        )
        try:
            entries = _PULL_REQUEST_PAGE.validate_python(payload)
        except ValidationError as exc:
            raise GitHubProviderError(f"gh pr list returned unexpected data: {exc}") from exc
        if len(entries) >= _PULL_REQUEST_LIMIT:
            raise GitHubProviderError(
                f"too many pull requests for branch {branch_name!r} (>= {_PULL_REQUEST_LIMIT})"
            )
        pull_requests = [entry.as_model() for entry in entries]
        return [
            pull_request
            for pull_request in pull_requests
            if pull_request.head_branch == branch_name and not pull_request.is_cross_repository
        ]

    def merge_pull_request(self, number: int, *, match_head_commit: str | None) -> None:
        """PR を merge commit で merge する。

        ``gh`` は merge queue に入れただけでも成功で終わる。merge されたことは、呼び出し側が
        ``view_pull_request()`` で確かめる。

        Args:
            number: PR の番号。
            match_head_commit: 承認済みの head の full SHA。head がこれと違えば GitHub が拒否する。
                ``None`` は、照合の対象外の経路でだけ使う。

        Raises:
            GitHubProviderError: ``gh`` が失敗した。merge されていないとは限らない。
        """
        args = ["pr", "merge", str(number), "--repo", self.repo, "--merge"]
        if match_head_commit is not None:
            args.extend(["--match-head-commit", match_head_commit])
        proc = self._run_gh(*args, call=GhCall.WRITE)
        if proc.returncode != 0:
            raise GitHubProviderError(
                f"gh pr merge failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )

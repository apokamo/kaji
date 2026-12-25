"""Shared preconditions for ``kaji watch`` entry points (Issue #543 D1・D4・M7).

5 つのサブコマンド・内部 loop・``run_watched execute``・``watch_labels`` が同じ関数で
前提を検証する。書き込みを行う入口は、最初の副作用（lock 以外）より前にこれを呼ぶ。
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from ..config import KajiConfig, WatchConfig
from ..errors import CLIExecutionError, CLINotFoundError, WatchPreconditionError
from ..interactive_terminal_herdr import HerdrWorkspace, list_workspaces, resolve_herdr_cli
from ..providers import IssueProvider, get_provider
from .constants import CONTRACT_LABELS


@dataclass(frozen=True)
class WatchContext:
    """前提を満たした実行文脈。

    Attributes:
        config: 読み込んだ config。
        watch: tracked の ``[watch]``。
        provider: GitHub provider。
        repo: provider の repo（``owner/name``）。
        herdr_bin: 解決した ``herdr``（Herdr を要求も観測もしなかった、または観測で満たさなかった場合は ``None``）。
        herdr_pane_id: 呼び出し元の pane（同上）。
        herdr_workspace_id: 起動先の workspace（同上）。``[execution] herdr_workspace`` から解決した
            ID（#705）か、呼び出し元の pane の workspace（#627）。``workspace_from`` で決まる。
    """

    config: KajiConfig
    watch: WatchConfig
    provider: IssueProvider
    repo: str
    herdr_bin: str | None
    herdr_pane_id: str | None
    herdr_workspace_id: str | None = None


def check_herdr(
    env: Mapping[str, str] | None = None,
    resolver: Callable[[], str] = resolve_herdr_cli,
    *,
    caller_workspace: Literal["require", "observe", "ignore"] = "require",
) -> tuple[str, str, str | None]:
    """Herdr の前提（``HERDR_ENV=1``・``HERDR_PANE_ID``・``HERDR_WORKSPACE_ID``・``herdr``）を検証する。

    Args:
        env: 環境変数（テスト用）。
        resolver: ``herdr`` の解決（テスト用）。
        caller_workspace: ``HERDR_WORKSPACE_ID`` の扱い。``require`` は必須（呼び出し元の
            workspace を使う書き込みの入口）、``observe`` は無ければ ``None``（読み取りの観測）、
            ``ignore`` は読まずに ``None``（設定から起動先を決める入口。#705）。

    Returns:
        ``(herdr の実行パス, 呼び出し元の pane_id, 呼び出し元の workspace_id)``。

    Raises:
        WatchPreconditionError: Herdr の外、``HERDR_WORKSPACE_ID`` が無い（#627）、または
            ``herdr`` が解決できない場合。
    """
    environ = os.environ if env is None else env
    if environ.get("HERDR_ENV") != "1" or not environ.get("HERDR_PANE_ID"):
        raise WatchPreconditionError(
            "herdr", "kaji watch must run inside a Herdr pane (HERDR_ENV=1 and HERDR_PANE_ID)"
        )
    workspace: str | None = None
    if caller_workspace != "ignore":
        workspace = environ.get("HERDR_WORKSPACE_ID") or None
    if workspace is None and caller_workspace == "require":
        raise WatchPreconditionError(
            "herdr", "kaji watch requires HERDR_WORKSPACE_ID of the calling Herdr pane"
        )
    try:
        herdr = resolver()
    except CLINotFoundError as exc:
        raise WatchPreconditionError("herdr", str(exc)) from exc
    return herdr, environ["HERDR_PANE_ID"], workspace


def resolve_configured_workspace(
    config: KajiConfig,
    herdr: str,
    lister: Callable[[str], list[HerdrWorkspace]] = list_workspaces,
) -> str:
    """``[execution] herdr_workspace`` の表示名を workspace ID に解決する（読み取りのみ。#705）。

    ``label`` が完全一致する workspace がちょうど 1 件のときだけ、その ID を返す。ID・番号としての
    解釈、部分一致、環境変数やフォーカスへのフォールバックはしない。

    Args:
        config: 読み込んだ config。
        herdr: 解決した ``herdr``。
        lister: workspace の一覧の取得（テスト用）。

    Returns:
        起動先の workspace ID。

    Raises:
        WatchPreconditionError: 未設定、または ID が一意に決まらない場合（``reason="workspace"``）。
    """
    name = config.execution.herdr_workspace
    local_path = config.repo_root / ".kaji" / "config.local.toml"
    if name is None:
        raise WatchPreconditionError(
            "workspace",
            "[execution] herdr_workspace is not set. Run `herdr workspace list`, then add "
            f'herdr_workspace = "<label>" under [execution] in {local_path}',
        )
    tracked = config.execution.herdr_workspace_source == "config"
    path = config.repo_root / ".kaji" / "config.toml" if tracked else local_path
    setting = f"[execution] herdr_workspace = {name!r} ({path})"
    try:
        workspaces = lister(herdr)
    except (CLIExecutionError, OSError, UnicodeDecodeError) as exc:
        detail = exc.stderr if isinstance(exc, CLIExecutionError) else str(exc)
        raise WatchPreconditionError(
            "workspace",
            f"cannot resolve {setting}: `herdr workspace list` failed: {detail.strip()}. "
            "Run `herdr workspace list` to check Herdr",
        ) from exc
    matches = [item.workspace_id for item in workspaces if item.label == name]
    if not matches:
        labels = ", ".join(repr(item.label) for item in workspaces) or "none"
        raise WatchPreconditionError(
            "workspace",
            f"{setting} matches no Herdr workspace (labels: {labels}). "
            "Run `herdr workspace list` and set the exact label",
        )
    if len(matches) > 1:
        raise WatchPreconditionError(
            "workspace",
            f"{setting} matches {len(matches)} Herdr workspaces ({', '.join(matches)}). "
            "Run `herdr workspace list` and rename one of them so that the label is unique",
        )
    return matches[0]


def check_contract_labels(provider: IssueProvider) -> None:
    """契約の 6 ラベルが GitHub にあることを検証する。

    Args:
        provider: GitHub provider。

    Raises:
        WatchPreconditionError: ラベルが不足している場合（``reason="labels"``）。
    """
    existing = {label.name for label in provider.list_labels()}
    missing = [name for name in CONTRACT_LABELS if name not in existing]
    if missing:
        raise WatchPreconditionError(
            "labels",
            "[watch] is declared but contract labels are missing on GitHub: " + ", ".join(missing),
        )


def check_watch_preconditions(
    config: KajiConfig,
    *,
    require_herdr: bool,
    probe_herdr: bool = False,
    workspace_from: Literal["caller", "config"] = "caller",
    provider: IssueProvider | None = None,
    env: Mapping[str, str] | None = None,
    herdr_resolver: Callable[[], str] = resolve_herdr_cli,
    workspace_lister: Callable[[str], list[HerdrWorkspace]] = list_workspaces,
) -> WatchContext:
    """``[watch]`` の宣言・github provider・Herdr・契約の 6 ラベルを順に検証する。

    Args:
        config: 読み込んだ config。
        require_herdr: Herdr の前提を求めるか（書き込みを行う入口）。
        probe_herdr: ``require_herdr`` が偽のとき、Herdr の前提を満たしていれば解決する
            （読み取りの入口。満たさなくてもエラーにせず ``None`` のままにする）。
        workspace_from: ``require_herdr`` が真のときの起動先の決め方。``config`` は新しく起動先を
            決める入口（``watch start``・通常の ``watch once``・``run_watched execute``）で、
            ``[execution] herdr_workspace`` だけを使い ``HERDR_WORKSPACE_ID`` を見ない（#705）。
            ``caller`` は呼び出し元の pane の workspace。
        provider: 注入する provider（省略時は ``get_provider``）。
        env: 環境変数（テスト用）。
        herdr_resolver: ``herdr`` の解決（テスト用）。
        workspace_lister: workspace の一覧の取得（テスト用）。

    Returns:
        前提を満たした実行文脈。

    Raises:
        WatchPreconditionError: いずれかの前提を満たさない場合（``reason`` で種類を示す）。
    """
    if config.watch is None:
        raise WatchPreconditionError(
            "not_declared", "[watch] is not declared in the tracked .kaji/config.toml"
        )
    if config.provider is None or config.provider.type != "github":
        raise WatchPreconditionError("provider", "kaji watch requires provider.type = 'github'")
    herdr_bin: str | None = None
    herdr_pane: str | None = None
    herdr_workspace: str | None = None
    if require_herdr:
        from_config = workspace_from == "config"
        herdr_bin, herdr_pane, herdr_workspace = check_herdr(
            env, herdr_resolver, caller_workspace="ignore" if from_config else "require"
        )
        if from_config:
            herdr_workspace = resolve_configured_workspace(config, herdr_bin, workspace_lister)
    elif probe_herdr:
        try:
            herdr_bin, herdr_pane, herdr_workspace = check_herdr(
                env, herdr_resolver, caller_workspace="observe"
            )
        except WatchPreconditionError:
            herdr_bin, herdr_pane, herdr_workspace = None, None, None
    resolved = provider if provider is not None else get_provider(config)
    check_contract_labels(resolved)
    return WatchContext(
        config=config,
        watch=config.watch,
        provider=resolved,
        repo=config.provider.github.repo,
        herdr_bin=herdr_bin,
        herdr_pane_id=herdr_pane,
        herdr_workspace_id=herdr_workspace,
    )

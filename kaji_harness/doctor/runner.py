"""``kaji doctor`` の依存関係つき順次実行と共有の文脈（Issue #671）。"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Protocol

from kaji_harness.config import KajiConfig
from kaji_harness.models import Workflow

from . import proc
from .model import CheckResult, Status
from .redact import class_name


class GitRunner(Protocol):
    """``proc.run_git`` と同じ形の呼び出し口。"""

    def __call__(self, args: Sequence[str], *, cwd: Path) -> proc.ProcResult:
        """``git <args>`` を起動する。"""
        ...


class GhRunner(Protocol):
    """``proc.run_gh`` と同じ形の呼び出し口。"""

    def __call__(
        self, args: Sequence[str], *, cwd: Path, token: str | None = None
    ) -> proc.ProcResult:
        """``gh <args>`` を起動する。"""
        ...


def _running_version() -> str:
    try:
        return version("kaji")
    except PackageNotFoundError:
        return "unknown"


@dataclass
class DoctorContext:
    """項目間で共有する読み取り結果と外部呼び出し口（テストで差し替える）。

    ``root`` などは、それを作る項目が成功したときだけ埋まる。依存先が NG の項目は実行されない
    ので、依存先が埋める値は実行時には必ずある。

    Attributes:
        cwd: doctor を起動したディレクトリ。
        which: 実行ファイルの PATH 探索（agent CLI は起動しない）。
        git: ``git`` の呼び出し口。
        gh: ``gh`` の呼び出し口。
        running_version: 実行中の kaji の版。
        root: ``git rev-parse --show-toplevel`` の結果。
        config: 実効設定（overlay 後）。
        shared_repo: ``config.toml`` だけの ``provider.github.repo``（未設定なら ``None``）。
        gh_token: ``gh auth token`` で読み出したトークン（表示しない）。
        workflows: 読み込めた公式 workflow（repo 相対パス → 定義）。
    """

    cwd: Path
    which: Callable[[str], str | None] = shutil.which
    git: GitRunner = proc.run_git
    gh: GhRunner = proc.run_gh
    running_version: str = field(default_factory=_running_version)
    root: Path | None = None
    config: KajiConfig | None = None
    shared_repo: str | None = None
    gh_token: str | None = field(default=None, repr=False)
    workflows: dict[str, Workflow] | None = None

    def require_root(self) -> Path:
        """``git`` 項目が埋めた root を返す。"""
        if self.root is None:
            raise RuntimeError("git root is not resolved")
        return self.root

    def require_config(self) -> KajiConfig:
        """``config`` 項目が埋めた実効設定を返す。"""
        if self.config is None:
            raise RuntimeError("config is not loaded")
        return self.config


@dataclass(frozen=True)
class Check:
    """診断項目の定義。

    Attributes:
        id: 項目の ID。
        depends_on: 先に実行される項目の ID。どれかが NG ならこの項目は実行しない。
        run: 判定する関数。
    """

    id: str
    depends_on: tuple[str, ...]
    run: Callable[[DoctorContext], CheckResult]


def run_checks(checks: Sequence[Check], ctx: DoctorContext) -> list[CheckResult]:
    """固定順に実行する。1 件の NG や例外で打ち切らない。

    依存先が NG の項目は実行せずに NG とし、理由に前提の ID を書く。項目内の想定外の例外は
    その項目の NG にする（理由はクラス名だけ。メッセージは表示しない）。

    Raises:
        ValueError: ``depends_on`` がまだ実行していない項目を指す（定義の誤り）。
    """
    results: dict[str, CheckResult] = {}
    for check in checks:
        unknown = [dep for dep in check.depends_on if dep not in results]
        if unknown:
            raise ValueError(f"check {check.id} depends on later or unknown checks: {unknown}")
        failed = [dep for dep in check.depends_on if results[dep].status is Status.NG]
        if failed:
            results[check.id] = CheckResult(
                check.id,
                Status.NG,
                f"cannot check: prerequisite {failed[0]} is NG",
                (f"fix {failed[0]}, then run kaji doctor again",),
            )
            continue
        try:
            results[check.id] = check.run(ctx)
        except Exception as exc:  # noqa: BLE001 - 1 項目の失敗で全体を打ち切らない
            results[check.id] = CheckResult(
                check.id,
                Status.NG,
                f"unexpected error while checking ({class_name(exc)})",
                ("run kaji doctor again; if it keeps failing, report the error class",),
            )
    return list(results.values())


def has_ng(results: Sequence[CheckResult]) -> bool:
    """NG が 1 件以上あるか（終了値の判定）。"""
    return any(result.status is Status.NG for result in results)

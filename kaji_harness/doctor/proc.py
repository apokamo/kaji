"""``kaji doctor`` の外部コマンド呼び出し口（Issue #671）。

doctor が起動する ``gh`` / ``git`` はすべてここを通す。引数の列で（``gh`` は ``kaji_harness.gh`` で）起動し、時間制限・
``capture_output``・``check=False`` を必ず付ける。時間切れと起動失敗は ``returncode=None`` で返し、
呼び出し側が「確認できない」（NG）にする。標準エラーは返さない（表示に使わせないため）。
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .. import gh

#: ``gh`` 1 回の時間制限（秒）。テストでは短く差し替える。
GH_TIMEOUT_SECONDS = 30.0
#: ``git`` 1 回の時間制限（秒）。
GIT_TIMEOUT_SECONDS = 10.0

#: ``gh`` に更新確認の状態ファイルを書かせず、対話の問い合わせもさせない。
_GH_QUIET_ENV = {"GH_NO_UPDATE_NOTIFIER": "1", "GH_PROMPT_DISABLED": "1"}


@dataclass(frozen=True)
class ProcResult:
    """外部コマンド 1 回の結果。

    Attributes:
        returncode: 終了値。時間切れ・起動失敗なら ``None``。
        stdout: 標準出力（表示には使わず、doctor が解析するだけ）。
        timed_out: 時間切れなら ``True``。
    """

    returncode: int | None
    stdout: str = ""
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        """終了値 0 で終わったか。"""
        return self.returncode == 0

    @property
    def ran(self) -> bool:
        """起動でき、時間内に終わったか。"""
        return self.returncode is not None


def run_git(args: Sequence[str], *, cwd: Path) -> ProcResult:
    """``git <args>`` を時間制限つきで読み取り専用に起動する。"""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return ProcResult(returncode=None, timed_out=True)
    except OSError:
        return ProcResult(returncode=None)
    return ProcResult(returncode=proc.returncode, stdout=proc.stdout)


def run_gh(args: Sequence[str], *, cwd: Path, token: str | None = None) -> ProcResult:
    """``gh <args>`` を時間制限つきで起動する。

    Args:
        args: ``gh`` に渡す引数。
        cwd: 作業ディレクトリ。
        token: 渡すと子プロセスの環境変数 ``GH_TOKEN`` にだけ入れる（doctor 自身の環境は
            変えない）。環境変数のトークンは gh が更新しないため、資格情報を書き換えない。
    """
    env = {**os.environ, **_GH_QUIET_ENV}
    if token is not None:
        env["GH_TOKEN"] = token
    try:
        proc = gh.run_gh(
            args,
            call=gh.GhCall.READ_ONCE,
            timeout=GH_TIMEOUT_SECONDS,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except gh.GhTimeoutError:
        return ProcResult(returncode=None, timed_out=True)
    except OSError:
        return ProcResult(returncode=None)
    return ProcResult(returncode=proc.returncode, stdout=proc.stdout)

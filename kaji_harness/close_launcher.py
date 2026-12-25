"""main の更新より後の ``kaji`` を、更新前の写しから動かす（Issue #721）。

``kaji`` は main checkout のコードで動くため、close の途中で main を更新すると、動くコードが
入れ替わる。``kaji close cleanup`` は更新の直前に、実行中の ``kaji_harness`` と設定の写し、
起動スクリプトを作る。引き継ぎ・``finish``・完了コメント・``kaji verdict publish`` は、すべて
このスクリプトから呼ぶ。更新後のコードが import できなくても、最後まで進める。

``self_command`` は import する場所を固定するだけで、その場所のファイルの書き換えからは守らない。
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .config import KajiConfig
from .errors import CloseStoppedError
from .issue_tmp import issue_tmp_dir_of
from .self_command import kaji_command_prefix, kaji_import_root

MAIN_CHECKOUT_ENV = "KAJI_CLOSE_MAIN_CHECKOUT"
LAUNCHER_NAME = "kaji"
_SNAPSHOT_DIR = "close-kaji"
_PACKAGE = "kaji_harness"
_CONFIG_FILES = ("config.toml", "config.local.toml")


@dataclass(frozen=True)
class LauncherContext:
    """起動スクリプトから動いている ``kaji`` の文脈。

    Attributes:
        launcher: 起動スクリプトの絶対パス。
        main_checkout: ``cleanup`` が選んだ main checkout。
    """

    launcher: Path
    main_checkout: Path


def current_launcher(environ: Mapping[str, str]) -> LauncherContext | None:
    """起動スクリプトから動いていれば、その文脈を返す。

    環境変数だけでなく、読み込んだ ``kaji_harness`` の隣にスクリプトがあることも確かめる。

    Args:
        environ: 環境変数。

    Returns:
        文脈。通常の ``kaji`` として動いていれば ``None``。
    """
    main_checkout = environ.get(MAIN_CHECKOUT_ENV, "")
    launcher = kaji_import_root() / LAUNCHER_NAME
    if not os.path.isabs(main_checkout) or not launcher.is_file():
        return None
    return LauncherContext(launcher=launcher, main_checkout=Path(main_checkout))


def prepare_launcher(config: KajiConfig, *, main_checkout: Path, issue_id: str) -> Path:
    """実行中の ``kaji`` の写しと起動スクリプトを作り、動くことを確かめる。

    写しは削除しない。時間をおいた再実行にも使う。設定の写しを含むため、所有者だけが読める
    ディレクトリに置く。

    Args:
        config: 実行中の設定。更新前の ``.kaji/`` の場所を決める。
        main_checkout: ``select_main_checkout()`` が選んだ checkout。
        issue_id: 正規化済みの Issue ID。

    Returns:
        起動スクリプトの絶対パス。

    Raises:
        CloseStoppedError: 置き場所が Issue の一時ディレクトリの中になる、または起動できない。
        OSError: 写しを作れない。
    """
    parent = _snapshot_parent(config, main_checkout, issue_id)
    parent.mkdir(parents=True, exist_ok=True)
    snapshot = Path(tempfile.mkdtemp(dir=parent)).resolve()  # mkdtemp は 0o700 で作る
    shutil.copytree(
        kaji_import_root() / _PACKAGE,
        snapshot / _PACKAGE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (snapshot / ".kaji").mkdir()
    for name in _CONFIG_FILES:
        source = config.repo_root / ".kaji" / name
        if source.exists():
            shutil.copyfile(source, snapshot / ".kaji" / name)
    launcher = snapshot / LAUNCHER_NAME
    launcher.write_text(_launcher_script(snapshot, main_checkout), encoding="utf-8")
    launcher.chmod(0o700)
    _check_launcher(launcher)
    return launcher


def _snapshot_parent(config: KajiConfig, main_checkout: Path, issue_id: str) -> Path:
    artifacts = Path(config.paths.artifacts_dir).expanduser()
    parent = main_checkout / artifacts / issue_id / _SNAPSHOT_DIR  # 絶対パスならそれ自体になる
    issue_tmp = Path(os.path.realpath(issue_tmp_dir_of(main_checkout, issue_id)))
    if Path(os.path.realpath(parent)).is_relative_to(issue_tmp):
        raise CloseStoppedError(
            f"cannot keep a copy of kaji in {parent}: it is inside {issue_tmp}, which "
            "`kaji close finish` deletes. Set [paths] artifacts_dir to another place"
        )
    if any(char in os.path.realpath(parent) for char in "'\n"):
        # skill は起動スクリプトの path を単一引用符の中に書く
        raise CloseStoppedError(f"the path contains a newline or a single quote: {str(parent)!r}")
    return parent


def _launcher_script(snapshot: Path, main_checkout: Path) -> str:
    command = kaji_command_prefix(import_root=snapshot)
    return (
        "#!/bin/sh\n"
        "# kaji as it was before `kaji close cleanup` updated the main checkout.\n"
        f"{MAIN_CHECKOUT_ENV}={shlex.quote(str(main_checkout))}\n"
        "PYTHONDONTWRITEBYTECODE=1\n"
        f"export {MAIN_CHECKOUT_ENV} PYTHONDONTWRITEBYTECODE\n"
        f"cd -- {shlex.quote(str(snapshot))} || exit 2\n"
        f'exec {shlex.join(command)} "$@"\n'
    )


def _check_launcher(launcher: Path) -> None:
    proc = subprocess.run(
        [str(launcher), "--version"],
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
    )
    if proc.returncode != 0:
        raise CloseStoppedError(
            f"the copy of kaji does not start (exit {proc.returncode}): {proc.stderr.strip()}"
        )

"""例外から表示してよい構造化情報だけを取り出す（Issue #671）。

例外のメッセージ（``str(exc)``）・pydantic の ``msg`` / ``input``・子プロセスの出力は、
不正な入力値や秘密値を含み得るので表示しない。表示するのはクラス名・repo 相対パス・
TOML の行と列・pydantic のエラー位置（``loc``）だけ。
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from pydantic import ValidationError

# Python 3.14 未満の ``TOMLDecodeError`` は行・列を属性に持たず、固定の文言の末尾にだけ書く。
_TOML_POSITION_RE = re.compile(r"\(at line (\d+), column (\d+)\)")


def class_name(exc: BaseException) -> str:
    """例外のクラス名。"""
    return type(exc).__name__


def relative_path(path: Path | str | None, root: Path) -> str:
    """``root`` 配下なら repo 相対パス、そうでなければファイル名だけ。"""
    if path is None:
        return "(unknown file)"
    candidate = Path(path)
    try:
        return candidate.relative_to(root).as_posix()
    except ValueError:
        return candidate.name


def _locations(exc: ValidationError) -> str:
    locs = []
    for error in exc.errors():
        loc = ".".join(str(part) for part in error.get("loc", ()))
        locs.append(loc or "(root)")
    unique = list(dict.fromkeys(locs))
    return ", ".join(unique[:5])


def _toml_position(exc: tomllib.TOMLDecodeError) -> str:
    """行・列の数字だけを取り出す（文言そのものは表示しない）。"""
    lineno = getattr(exc, "lineno", None)
    colno = getattr(exc, "colno", None)
    if isinstance(lineno, int) and isinstance(colno, int):
        return f"invalid TOML at line {lineno}, column {colno}"
    match = _TOML_POSITION_RE.search(str(exc))
    if match is None:
        return "invalid TOML"
    return f"invalid TOML at line {match.group(1)}, column {match.group(2)}"


def cause_detail(exc: BaseException) -> str:
    """原因の例外から行・列または ``loc`` を返す。無ければ空文字。"""
    cause = exc.__cause__
    if isinstance(cause, tomllib.TOMLDecodeError):
        return _toml_position(cause)
    if isinstance(cause, ValidationError):
        return f"invalid value at {_locations(cause)}"
    return ""


def summarize(exc: BaseException, *, path: Path | str | None, root: Path) -> str:
    """``<相対パス>: <クラス名>[ (<行列 / loc>)]`` を返す。"""
    detail = cause_detail(exc)
    suffix = f" ({detail})" if detail else ""
    return f"{relative_path(path, root)}: {class_name(exc)}{suffix}"

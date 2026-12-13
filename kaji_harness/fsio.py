"""atomic な filesystem 書き込み helper (foundation 層)。

baseline artifact / review-poll 証跡 / series 状態などの書き込みが使う。kaji 固有の
概念を含まない純粋な filesystem utility であり、`kaji_harness` 内部への import を
一切持たない。

Issue #285: 以前は provider 実装の private 関数だったため package 境界を越える
private import が生じていた。foundation 層へ切り出して利用者が下位層を見る形に
是正した（ADR 009）。
"""

from __future__ import annotations

import contextlib
import os
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PublishOutcome:
    """``atomic_publish_new`` の結果。

    Attributes:
        path: 公開したファイルのパス。
        cleanup_error: 公開確定（``os.link`` 成功）後に一時ファイルを削除できなかった場合の
            ``OSError``。公開自体は有効なため送出せずにここへ入れる。
    """

    path: Path
    cleanup_error: OSError | None = None


def _write_all(fd: int, data: bytes) -> None:
    """short write に備えて ``data`` を書ききる。"""
    written = 0
    while written < len(data):
        n = os.write(fd, data[written:])
        if n <= 0:
            raise OSError(f"os.write returned non-positive count {n}")
        written += n


def atomic_write(path: Path, content: str) -> None:
    """``*.tmp`` → ``os.replace`` による atomic な text 書き込み。

    部分書き込みが残らないため、git の add/commit 段で中間状態を取り込まない
    （phase3-design.md § Issue ファイル / コメントファイルの atomic 書き込み）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_new(path: Path, content: str) -> None:
    """``O_CREAT | O_EXCL`` で新規ファイルとして atomic に書き込む。

    既存ファイルがある場合は ``FileExistsError`` を投げる。``path.open("x")`` は
    buffering / kill 時の 0 byte file 懸念があるため、``os.open`` で fd を作って
    bytes を loop で書ききる（phase3d-preflight-design § 5）。

    POSIX ``write(2)`` は short write を許す契約なので、返り値が要求 byte 数より
    少ない場合に備えて残バイトを再 write する。``n <= 0`` は通常起きないが、
    EINTR を裸で晒さないため最低限の defensive な扱いとする。

    既存 ``atomic_write()`` は edit / close 等の上書き用として残す。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(path, flags, 0o644)
    try:
        data = content.encode("utf-8")
        written = 0
        while written < len(data):
            n = os.write(fd, data[written:])
            if n <= 0:
                raise OSError(f"os.write returned non-positive count {n}")
            written += n
    finally:
        os.close(fd)


_TEMP_NAME_ATTEMPTS = 100


def _create_unique_temp(path: Path, mode: int = 0o644) -> tuple[int, str]:
    """``path`` と同じディレクトリに一意名の一時ファイルを新規作成し、fd と名前を返す。

    ``O_CREAT | O_EXCL`` と ``mode``（既定 ``0o644``）で作るため、権限には呼び出し元の umask が
    そのまま適用される（``atomic_write`` / ``atomic_write_new`` と同じ）。新規ファイルの公開では、
    作成後に ``fchmod`` で権限を設定し直すと umask が効かず、``umask 077`` の利用者の内容を
    他ユーザーへ読める状態で公開してしまうため行わない（Issue #568 MF1）。
    ``O_EXCL`` はシンボリックリンクを含む既存エントリで失敗するので、名前の衝突時だけ
    別の名前で作り直す。
    """
    for _ in range(_TEMP_NAME_ATTEMPTS):
        tmp_name = str(path.parent / f".{path.name}.{secrets.token_hex(8)}.tmp")
        try:
            fd = os.open(tmp_name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        except FileExistsError:
            continue
        return fd, tmp_name
    # FileExistsError にすると呼び出し側が「公開先が既にある」と誤認するため、素の OSError にする
    raise OSError(f"could not create a unique temporary file next to {path}")


def atomic_publish_new_bytes(path: Path, data: bytes) -> PublishOutcome:
    """完成したバイト列を、上書きせず 1 回の操作で ``path`` に公開する（Issue #584）。

    ``atomic_publish_new`` のバイト列版。同梱資材のようにバイト単位でそのまま置く内容に使う。

    同じディレクトリに一意名の一時ファイル（``.<name>.<random>.tmp``、権限は umask に従う）を
    作り、write → fsync → ``os.link(tmp, path)`` → 一時ファイルの unlink の順に行う。``os.link`` は宛先が
    既にあれば ``EEXIST`` で失敗し、成功すると書き込み済みの inode が一度に見える（POSIX
    ``link(2)``）。そのため途中状態は外から見えず、既存ファイルも上書きしない。

    ``os.link`` の成功を公開の確定点とする。link 前の失敗では一時ファイルを削除して例外を
    送出し、``path`` は作らない。link 後の一時ファイル削除の失敗は送出せず
    ``PublishOutcome.cleanup_error`` に入れて返す（公開済みの ``path`` には触れない）。

    Args:
        path: 公開先。親ディレクトリは存在している必要がある。
        data: 書き込む完成済みのバイト列。

    Returns:
        公開結果。

    Raises:
        FileExistsError: ``path`` が既に存在する。
        OSError: link 前の一時ファイル作成・書き込み・fsync・link に失敗した（hard link を
            作れないファイルシステムを含む）。
    """
    fd, tmp_name = _create_unique_temp(path)
    try:
        try:
            _write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.link(tmp_name, path)
    except BaseException:
        # 公開前の失敗。元の例外を優先し、一時ファイルの削除失敗では置き換えない
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    try:
        os.unlink(tmp_name)
    except OSError as exc:
        return PublishOutcome(path=path, cleanup_error=exc)
    return PublishOutcome(path=path)


def atomic_replace_existing(path: Path, data: bytes) -> PublishOutcome:
    """既存の通常ファイル ``path`` を、権限を変えずに 1 回の操作で置き換える（Issue #584）。

    固定名の一時ファイル（``atomic_write`` の ``<name>.tmp``）は使わない。同じディレクトリに
    一意名の一時ファイルを ``O_EXCL`` と mode ``0o600`` で新規作成する（既存のファイルやリンクを
    開かず、書き込み中も所有者以外は読めない）。write → fsync の後、置き換える前に一時ファイルの
    権限を ``path`` の現在の権限ビットに合わせ、``os.replace`` で置き換える。権限は元のファイルと
    同じになり、広がらない。``os.replace`` は ``path`` がリンクでもリンク先に書かない。

    Args:
        path: 置き換える既存の通常ファイル。
        data: 書き込む完成済みのバイト列（改行の変換はしない）。

    Returns:
        置き換えの結果。``cleanup_error`` は常に ``None``（置き換え後に消す一時ファイルは無い）。

    Raises:
        FileNotFoundError: ``path`` が無い。
        OSError: ``path`` が通常ファイルでない、または一時ファイルの作成・書き込み・fsync・
            権限の設定・置き換えに失敗した（失敗時は一時ファイルを消し、``path`` は元のまま）。
    """
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise OSError(f"not a regular file: {path}")
    fd, tmp_name = _create_unique_temp(path, 0o600)
    try:
        try:
            _write_all(fd, data)
            os.fsync(fd)
            os.fchmod(fd, stat.S_IMODE(st.st_mode))
        finally:
            os.close(fd)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    return PublishOutcome(path=path)


def atomic_publish_new(path: Path, content: str) -> PublishOutcome:
    """完成した内容を、上書きせず 1 回の操作で ``path`` に公開する。

    UTF-8 に符号化して ``atomic_publish_new_bytes`` と同じ手順で公開する（同じディレクトリの
    一意名の一時ファイルに write → fsync → ``os.link`` → 一時ファイルの unlink）。

    Args:
        path: 公開先。親ディレクトリは存在している必要がある。
        content: UTF-8 で書き込む完成済みの内容。

    Returns:
        公開結果。

    Raises:
        FileExistsError: ``path`` が既に存在する。
        OSError: link 前の一時ファイル作成・書き込み・fsync・link に失敗した。
    """
    return atomic_publish_new_bytes(path, content.encode("utf-8"))

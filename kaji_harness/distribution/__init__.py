"""インストール済み kaji に同梱した公式資材の読み出し（Issue #670）。

wheel / sdist には、ビルド時に allowlist（``allowlist.toml``）で選んだ公式 workflow・skill・
agent 定義・kaji 文書と、初期化専用のプロファイル雛形が ``data/`` として入る。この module は
それを読み出すだけの葉で、import してよい kaji モジュールは ``kaji_harness.errors`` だけ。
設定・プロファイル・workflow・実行・再開の層はこの module を import しない（ADR 014 の改訂）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from kaji_harness.errors import BundleIntegrityError, BundleUnavailableError

DATA_DIRNAME = "data"
FILES_DIRNAME = "files"
INDEX_FILENAME = "index.json"
PROFILES_FILENAME = "profiles.toml"


def _check_install_path(value: str) -> str:
    """正規化済みの repo 相対パスであること（``..``・``.``・空の要素を拒む）。

    導入先パスは格納パス（``data/files/`` 配下）と導入先 repo の両方へ解決されるため、
    どちらの範囲からも出られない形だけを受け付ける。
    """
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"not a normalized repository-relative path: {value!r}")
    return value


InstallPath = Annotated[
    str,
    Field(pattern=r"^\.[A-Za-z0-9_-]+/[A-Za-z0-9_.\-/]+$"),
    AfterValidator(_check_install_path),
]


class BundleIndexEntry(BaseModel):
    """``index.json`` の 1 ファイル分。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: InstallPath
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class BundleIndex(BaseModel):
    """配布データの ``index.json``（ビルドで書き、実行時に読み戻す永続成果物）。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = Field(alias="schema")
    kaji_version: str = Field(min_length=1)
    skills: tuple[str, ...]
    files: tuple[BundleIndexEntry, ...]


def storage_path_for(install_path: str) -> str:
    """導入先パスを配布データ内の格納パスに写す（先頭のドットディレクトリはドットを外す）。"""
    head, _, rest = install_path.partition("/")
    return f"{FILES_DIRNAME}/{head.removeprefix('.')}/{rest}"


@dataclass(frozen=True)
class BundledFile:
    """同梱資材の 1 ファイル。``path`` は導入先の repo 相対パス。"""

    path: PurePosixPath
    sha256: str
    _data: Traversable

    def read_bytes(self) -> bytes:
        """内容のバイト列。"""
        return self._data.joinpath(storage_path_for(self.path.as_posix())).read_bytes()


@dataclass(frozen=True)
class Bundle:
    """インストール済みの配布データ。"""

    kaji_version: str
    skills: tuple[str, ...]
    _files: tuple[BundledFile, ...]
    _data: Traversable

    def files(self) -> tuple[BundledFile, ...]:
        """全ファイル（導入先パスの順）。"""
        return self._files

    def profiles_template(self) -> str:
        """初期化専用のプロファイル雛形（``[profiles.<name>.tiers]`` の表だけの TOML）。"""
        return self._data.joinpath(PROFILES_FILENAME).read_text(encoding="utf-8")


def _default_data_dir() -> Traversable:
    return resources.files(__name__).joinpath(DATA_DIRNAME)


def _iter_files(root: Traversable, prefix: str) -> list[str]:
    found: list[str] = []
    for child in root.iterdir():
        name = f"{prefix}/{child.name}"
        if child.name == "__pycache__":
            continue  # 導入時の byte-compile（pip）が同梱の .py から作る
        if child.is_dir():
            found.extend(_iter_files(child, name))
        elif child.is_file():
            found.append(name)
    return found


def load_bundle_from(data: Traversable) -> Bundle:
    """``data``（配布データのディレクトリ）を読み、ハッシュを照合して返す。

    Raises:
        BundleUnavailableError: 配布データが無い。
        BundleIntegrityError: ``index.json`` が検証に通らない、ハッシュが合わない、一覧に無いファイルがある。
    """
    index_file = data.joinpath(INDEX_FILENAME)
    if not index_file.is_file():
        raise BundleUnavailableError(str(data))
    try:
        index = BundleIndex.model_validate_json(index_file.read_bytes())
    except ValidationError as exc:
        raise BundleIntegrityError(f"invalid {INDEX_FILENAME}: {exc}") from exc
    if not data.joinpath(PROFILES_FILENAME).is_file():
        raise BundleIntegrityError(f"{PROFILES_FILENAME} is missing")
    files: list[BundledFile] = []
    listed: set[str] = set()
    for entry in index.files:
        storage = storage_path_for(entry.path)
        listed.add(storage)
        target = data.joinpath(storage)
        if not target.is_file():
            raise BundleIntegrityError(f"{entry.path} is listed but missing")
        if hashlib.sha256(target.read_bytes()).hexdigest() != entry.sha256:
            raise BundleIntegrityError(f"sha256 mismatch for {entry.path}")
        files.append(BundledFile(PurePosixPath(entry.path), entry.sha256, data))
    files_root = data.joinpath(FILES_DIRNAME)
    present = set(_iter_files(files_root, FILES_DIRNAME)) if files_root.is_dir() else set()
    unlisted = sorted(present - listed)
    if unlisted:
        raise BundleIntegrityError(f"files not listed in {INDEX_FILENAME}: {unlisted[:5]}")
    return Bundle(
        kaji_version=index.kaji_version,
        skills=index.skills,
        _files=tuple(sorted(files, key=lambda f: f.path.as_posix())),
        _data=data,
    )


def load_bundle() -> Bundle:
    """インストール済みの kaji に同梱された配布データを読む。

    正本（repo の ``.kaji/wf/official/`` など）へは暗黙にフォールバックしない。

    Raises:
        BundleUnavailableError: 配布データが無い（editable install など）。
        BundleIntegrityError: 配布データが壊れている。
    """
    return load_bundle_from(_default_data_dir())


__all__ = [
    "Bundle",
    "BundleIndex",
    "BundleIndexEntry",
    "BundledFile",
    "load_bundle",
    "load_bundle_from",
]

"""``.kaji/manifest.json``: ``kaji init`` が配布した資材の記録（Issue #584）。

Git 管理する共有ファイル。初回導入のときだけ書き、再実行では読むだけで書き換えない。
配布した workflow・skill・agent 定義・kaji 文書のパスと SHA-256、Codex 用のリンクを記録し、
設定（``config.toml``・``config.local.toml``・``.gitignore``）と利用者の文書は記録しない。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

MANIFEST_PATH = ".kaji/manifest.json"
OFFICIAL_WORKFLOW_DIR = ".kaji/wf/official"


def is_official_workflow(path: str) -> bool:
    """``path`` が公式 workflow（``.kaji/wf/official/*.yaml``）か。"""
    prefix = f"{OFFICIAL_WORKFLOW_DIR}/"
    name = path.removeprefix(prefix)
    return path.startswith(prefix) and "/" not in name and name.endswith(".yaml")


def _check_repo_path(value: str) -> str:
    """正規化済みの repo 相対パス（絶対パス・``..``・``.``・空の要素・``\\``・NUL を拒む）。"""
    if value.startswith("/") or "\\" in value or "\0" in value:
        raise ValueError(f"not a repository-relative path: {value!r}")
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"not a normalized repository-relative path: {value!r}")
    return value


def _check_link_target(value: str) -> str:
    """相対リンク先（絶対パス・空の要素・NUL を拒む。``..`` は親へ上がるために許す）。"""
    if not value or value.startswith("/") or "\\" in value or "\0" in value:
        raise ValueError(f"not a relative link target: {value!r}")
    if any(part in ("", ".") for part in value.split("/")):
        raise ValueError(f"not a normalized relative link target: {value!r}")
    return value


RepoPath = Annotated[str, Field(min_length=1), AfterValidator(_check_repo_path)]
LinkTarget = Annotated[str, Field(min_length=1), AfterValidator(_check_link_target)]


class ManifestFile(BaseModel):
    """配布したファイル 1 つ。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RepoPath
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ManifestLink(BaseModel):
    """配布したシンボリックリンク 1 つ。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RepoPath
    target: LinkTarget


class RepoManifest(BaseModel):
    """``.kaji/manifest.json`` の永続スキーマ。

    ``files`` と ``links`` は空にできず、``files`` は公式 workflow を 1 つ以上含む。空の manifest を
    受け入れると、資材をすべて消しても検査対象が 0 件のまま「導入済み」と判定してしまうため。
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_version: Literal[1] = Field(default=1, alias="schema")
    kaji_version: str = Field(min_length=1)
    files: tuple[ManifestFile, ...] = Field(min_length=1)
    links: tuple[ManifestLink, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _has_official_workflow(self) -> RepoManifest:
        if not any(is_official_workflow(f.path) for f in self.files):
            raise ValueError(
                f"files must include an official workflow ({OFFICIAL_WORKFLOW_DIR}/*.yaml)"
            )
        return self


class ManifestError(ValueError):
    """manifest を読めない、または検証に通らない。"""


def render_manifest(manifest: RepoManifest) -> str:
    """manifest を書き込む JSON テキストにする（パスの順、末尾改行つき）。"""
    document = {
        "schema": manifest.schema_version,
        "kaji_version": manifest.kaji_version,
        "files": [
            {"path": f.path, "sha256": f.sha256}
            for f in sorted(manifest.files, key=lambda f: f.path)
        ],
        "links": [
            {"path": link.path, "target": link.target}
            for link in sorted(manifest.links, key=lambda link: link.path)
        ],
    }
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def parse_manifest(text: str) -> RepoManifest:
    """manifest の JSON テキストを検証して返す。

    Raises:
        ManifestError: JSON として壊れている、またはスキーマに合わない。
    """
    try:
        return RepoManifest.model_validate_json(text)
    except ValidationError as exc:
        raise ManifestError(f"invalid {MANIFEST_PATH}: {exc}") from exc


def read_manifest(path: Path) -> RepoManifest:
    """``path`` の manifest を読む。

    Raises:
        ManifestError: 読めない、または検証に通らない。
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestError(f"cannot read {MANIFEST_PATH}: {exc}") from exc
    return parse_manifest(text)

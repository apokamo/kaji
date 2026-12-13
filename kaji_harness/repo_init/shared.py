"""共有ファイル（``config.toml``・同梱資材・リンク・``.gitignore``・manifest）の生成と新規作成（Issue #584）。

書き込みはすべて新規作成で、上書きも削除もしない。ファイルは ``fsio.atomic_publish_new_bytes``
（一時ファイル → fsync → ``os.link``）で公開し、``.kaji/config.toml`` を最後に公開する。
ディレクトリの作成ではリンクをたどらない。
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from kaji_harness.distribution import Bundle, load_bundle
from kaji_harness.fsio import atomic_publish_new_bytes

from .manifest import (
    MANIFEST_PATH,
    OFFICIAL_WORKFLOW_DIR,
    ManifestFile,
    ManifestLink,
    RepoManifest,
    render_manifest,
)
from .state import CONFIG_PATH, ExpectedFile, ExpectedLink

KAJI_GITIGNORE_PATH = ".kaji/.gitignore"
KAJI_GITIGNORE = "config.local.toml\n"
ARTIFACTS_GITIGNORE_PATH = ".kaji-artifacts/.gitignore"
ARTIFACTS_GITIGNORE = "*\n!.gitignore\n"
ARTIFACTS_DIR = ".kaji-artifacts"
SKILL_DIR = ".claude/skills"
SKILL_LINK_DIR = ".agents/skills"
#: ``[execution] default_timeout`` is required by ``KajiConfig``; same value as kaji's own config.
DEFAULT_TIMEOUT_SECONDS = 2400

__all__ = [
    "ARTIFACTS_GITIGNORE_PATH",
    "Bundle",
    "KAJI_GITIGNORE_PATH",
    "OFFICIAL_WORKFLOW_DIR",
    "PlannedFile",
    "SharedPlan",
    "SharedWriteError",
    "WriteReport",
    "bundle_manifest",
    "classification_inputs",
    "load_installed_bundle",
    "plan_shared",
    "render_config",
    "skill_link",
    "toml_string",
    "write_shared",
]


def load_installed_bundle() -> Bundle:
    """インストール済み kaji の同梱資材を読む（``distribution.load_bundle``）。

    Raises:
        BundleUnavailableError: 同梱資材が無い（editable install など）。
        BundleIntegrityError: 同梱資材が壊れている。
    """
    return load_bundle()


def skill_link(name: str) -> ExpectedLink:
    """Codex から skill を参照する ``.agents/skills/<name>`` リンク。"""
    return ExpectedLink(path=f"{SKILL_LINK_DIR}/{name}", target=f"../../{SKILL_DIR}/{name}")


def toml_string(value: str) -> str:
    """TOML の basic string（``"..."``）として ``value`` を書く。

    ``json.dumps`` の既定（``ensure_ascii=True``）は BMP 外の文字（``main🚀`` の絵文字など）を
    UTF-16 サロゲートの ``\\uXXXX`` 2 つにするが、TOML の ``\\uXXXX`` は Unicode スカラー値しか
    受け付けない。そこで非 ASCII はそのまま書き、``json.dumps`` がエスケープしない U+007F（DEL）
    だけを足してエスケープする（TOML の basic string はタブ以外の制御文字を生で書けない）。
    ``"``・``\\``・U+0000–U+001F は ``json.dumps`` が TOML でも有効な形でエスケープする。
    """
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def render_config(
    *, profiles_template: str, repo: str, default_branch: str, git_remote: str
) -> str:
    """初回導入で書く ``.kaji/config.toml`` の本文。"""
    return (
        "# kaji shared settings, written by `kaji init`. Commit this file.\n"
        "# Personal settings (your profile) go to .kaji/config.local.toml, which is not tracked.\n"
        "\n"
        "[paths]\n"
        f"artifacts_dir = {toml_string(ARTIFACTS_DIR)}\n"
        f"skill_dir = {toml_string(SKILL_DIR)}\n"
        "\n"
        "[execution]\n"
        f"default_timeout = {DEFAULT_TIMEOUT_SECONDS}\n"
        "\n"
        "[provider]\n"
        'type = "github"\n'
        "\n"
        "[provider.github]\n"
        f"repo = {toml_string(repo)}\n"
        f"default_branch = {toml_string(default_branch)}\n"
        f"git_remote = {toml_string(git_remote)}\n"
        "\n"
        f"{profiles_template}"
    )


def bundle_manifest(bundle: Bundle) -> RepoManifest:
    """同梱資材から書く manifest（同梱 index の ``path`` と ``sha256`` をそのまま写す）。"""
    return RepoManifest(
        kaji_version=bundle.kaji_version,
        files=tuple(ManifestFile(path=f.path.as_posix(), sha256=f.sha256) for f in bundle.files()),
        links=tuple(
            ManifestLink(path=link.path, target=link.target)
            for link in (skill_link(name) for name in sorted(bundle.skills))
        ),
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def classification_inputs(
    manifest: RepoManifest, *, manifest_is_planned: bool
) -> tuple[list[ExpectedFile], list[ExpectedLink], list[ExpectedFile]]:
    """状態判別に渡す管理対象のファイル・リンクと付随ファイル。

    Args:
        manifest: 既存の manifest、または同梱資材から作る予定の manifest。
        manifest_is_planned: ``True`` なら manifest は作る予定のもので、既存の
            ``manifest.json`` の内容を予定と比べる。``False`` なら既存の manifest で、内容は問わない。
    """
    files = [ExpectedFile(f.path, f.sha256) for f in manifest.files]
    links = [ExpectedLink(link.path, link.target) for link in manifest.links]
    extras = [
        ExpectedFile(KAJI_GITIGNORE_PATH, _sha256(KAJI_GITIGNORE)),
        ExpectedFile(ARTIFACTS_GITIGNORE_PATH, _sha256(ARTIFACTS_GITIGNORE)),
        ExpectedFile(
            MANIFEST_PATH, _sha256(render_manifest(manifest)) if manifest_is_planned else None
        ),
        ExpectedFile(CONFIG_PATH, None),
    ]
    return files, links, extras


@dataclass(frozen=True)
class PlannedFile:
    """新規作成するファイル。"""

    path: str
    data: bytes


@dataclass(frozen=True)
class SharedPlan:
    """初回導入で書く内容。書く順序は ``files`` → ``links`` → ``tail``（``config.toml`` が最後）。"""

    files: tuple[PlannedFile, ...]
    links: tuple[ExpectedLink, ...]
    tail: tuple[PlannedFile, ...]
    manifest: RepoManifest


def plan_shared(bundle: Bundle, config_text: str) -> SharedPlan:
    """同梱資材と ``config.toml`` の本文から、書く内容を決める。"""
    manifest = bundle_manifest(bundle)
    return SharedPlan(
        files=tuple(PlannedFile(f.path.as_posix(), f.read_bytes()) for f in bundle.files()),
        links=tuple(ExpectedLink(link.path, link.target) for link in manifest.links),
        tail=(
            PlannedFile(KAJI_GITIGNORE_PATH, KAJI_GITIGNORE.encode("utf-8")),
            PlannedFile(ARTIFACTS_GITIGNORE_PATH, ARTIFACTS_GITIGNORE.encode("utf-8")),
            PlannedFile(MANIFEST_PATH, render_manifest(manifest).encode("utf-8")),
            PlannedFile(CONFIG_PATH, config_text.encode("utf-8")),
        ),
        manifest=manifest,
    )


@dataclass
class WriteReport:
    """書いたパス（書いた順）と、一時ファイルを消せなかった警告。"""

    written: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SharedWriteError(RuntimeError):
    """共有ファイルの書き込みに失敗した。``written`` は失敗までに公開したパス。"""

    def __init__(self, path: str, cause: OSError, written: list[str]) -> None:
        super().__init__(f"failed to write {path}: {cause}")
        self.path = path
        self.cause = cause
        self.written = written


def _ensure_dirs(root: Path, rel_dir: str) -> None:
    """repo 内のディレクトリを、リンクをたどらずに作る（既存の祖先は通常ディレクトリであること）。"""
    current = root
    for part in rel_dir.split("/"):
        if not part:
            continue
        current = current / part
        try:
            os.mkdir(current)
        except FileExistsError:
            if not stat.S_ISDIR(os.lstat(current).st_mode):
                raise NotADirectoryError(
                    f"{current.relative_to(root).as_posix()} is not a directory"
                ) from None


def _parent(rel: str) -> str:
    return rel.rpartition("/")[0]


def write_shared(root: Path, plan: SharedPlan) -> WriteReport:
    """共有ファイルを新規作成する（既存なら失敗し、上書きしない）。

    Raises:
        SharedWriteError: いずれかの書き込みに失敗した。それまでに公開したパスを持つ。
    """
    report = WriteReport()

    def publish(item: PlannedFile) -> None:
        try:
            _ensure_dirs(root, _parent(item.path))
            outcome = atomic_publish_new_bytes(root / item.path, item.data)
        except OSError as exc:
            raise SharedWriteError(item.path, exc, list(report.written)) from exc
        report.written.append(item.path)
        if outcome.cleanup_error is not None:
            report.warnings.append(
                f"published {item.path} but could not remove its temporary file: "
                f"{outcome.cleanup_error}"
            )

    for item in plan.files:
        publish(item)
    for link in plan.links:
        try:
            _ensure_dirs(root, _parent(link.path))
            os.symlink(link.target, root / link.path)
        except OSError as exc:
            raise SharedWriteError(link.path, exc, list(report.written)) from exc
        report.written.append(link.path)
    for item in plan.tail:
        publish(item)
    return report

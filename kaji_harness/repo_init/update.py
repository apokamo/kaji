"""``kaji update``: 旧配布時・現状・新配布物の 3 者比較と適用（Issue #673）。

``.kaji/manifest.json`` を旧配布時の記録、インストール済み kaji の同梱資材を新配布物として、
管理対象の各パスを分類する（``plan_update``。読み取りだけ）。適用（``apply_update``）は未編集の
管理対象だけを更新・削除し、新規資材を未占有の場所に追加する。各書き込みの直前に、そのパスが
計画時の状態のままかを再確認する。manifest の置き換え（``replace_manifest``）は呼び出し側が
適用と検証の後に最後に行う。
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from kaji_harness.distribution import Bundle, BundledFile
from kaji_harness.fsio import atomic_publish_new_bytes, atomic_replace_existing

from .manifest import MANIFEST_PATH, ManifestError, RepoManifest, parse_manifest, render_manifest
from .shared import SKILL_DIR, SKILL_LINK_DIR, _ensure_dirs, bundle_manifest, skill_link
from .state import _bad_parent, _kind_name

#: ファイルを更新・削除・追加してよい領域（``docs/dev/distribution.md`` § What ships の配布先）。
MANAGED_FILE_DIRS = (".kaji/wf/official", SKILL_DIR, ".claude/agents", ".kaji/docs")

EntryKind = Literal["file", "link"]


class UpdateAction(StrEnum):
    """1 パスの分類。"""

    ADD = "add"
    UPDATE = "update"
    REMOVE = "remove"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"


class ConflictReason(StrEnum):
    """衝突の理由。"""

    EDITED = "edited"
    DELETED = "deleted"
    OCCUPIED = "occupied"
    WRONG_KIND = "wrong kind"
    INVALID_PARENT = "invalid parent"


class ObservedKind(StrEnum):
    """作業ツリーで見たパスの状態（リンクはたどらない）。"""

    ABSENT = "absent"
    #: 期待する種別（ファイルなら通常ファイル、リンクならシンボリックリンク）。``value`` を持つ
    MATCHING_KIND = "matching kind"
    OTHER_KIND = "other kind"
    BAD_PARENT = "bad parent"


@dataclass(frozen=True)
class Observation:
    """1 パスの現状。``value`` はファイルなら sha256、リンクならリンク先。"""

    kind: ObservedKind
    value: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class PathPlan:
    """1 パスの計画。``old`` / ``new`` はファイルなら sha256、リンクならリンク先（無ければ ``None``）。"""

    path: str
    kind: EntryKind
    action: UpdateAction
    reason: ConflictReason | None
    old: str | None
    new: str | None
    detail: str = ""


@dataclass(frozen=True)
class UpdatePlan:
    """分類結果と manifest の新旧。"""

    old_version: str
    new_version: str
    entries: tuple[PathPlan, ...]
    manifest_text: str
    current_manifest_text: str

    def of(self, action: UpdateAction) -> tuple[PathPlan, ...]:
        """``action`` に分類したパス（パスの順）。"""
        return tuple(e for e in self.entries if e.action is action)

    @property
    def conflicts(self) -> tuple[PathPlan, ...]:
        """衝突したパス。"""
        return self.of(UpdateAction.CONFLICT)

    @property
    def manifest_changes(self) -> bool:
        """manifest のテキストが変わるか。"""
        return self.manifest_text != self.current_manifest_text

    @property
    def is_noop(self) -> bool:
        """全パスが変更なしで、manifest もバイト一致する（書くものが無い）。"""
        return not self.manifest_changes and all(
            e.action is UpdateAction.UNCHANGED for e in self.entries
        )


def is_managed_file(path: str) -> bool:
    """``path`` が更新してよい管理領域のファイルか。"""
    return any(path.startswith(f"{root}/") for root in MANAGED_FILE_DIRS)


def is_managed_link(path: str, target: str) -> bool:
    """``path`` が ``.agents/skills/<name>`` で、``../../.claude/skills/<name>`` を指すか。"""
    prefix = f"{SKILL_LINK_DIR}/"
    name = path.removeprefix(prefix)
    if not path.startswith(prefix) or not name or "/" in name:
        return False
    return target == skill_link(name).target


def _managed_root(path: str) -> str:
    """削除で空になったディレクトリを消してよい境界（管理領域の root）。"""
    for root in (*MANAGED_FILE_DIRS, SKILL_LINK_DIR):
        if path.startswith(f"{root}/"):
            return root
    raise ValueError(f"not a managed path: {path}")


def check_manifest_entries(manifest: RepoManifest) -> list[str]:
    """分類の前に manifest を検査し、問題（重複・管理領域外・期待形でないリンク）を列挙する。

    1 件でもあれば manifest は壊れているとみなす。パスごとに旧の値が 1 つに決まらない
    manifest では「未編集」を一意に判定できないため、集約や後勝ちで値を選ばない。
    """
    problems: list[str] = []
    file_values: defaultdict[str, list[str]] = defaultdict(list)
    for entry in manifest.files:
        file_values[entry.path].append(entry.sha256)
    link_values: defaultdict[str, list[str]] = defaultdict(list)
    for link in manifest.links:
        link_values[link.path].append(link.target)
    for section, values in (("files", file_values), ("links", link_values)):
        for path, recorded in values.items():
            if len(recorded) > 1:
                problems.append(
                    f"{path} is recorded more than once in {section} ({', '.join(recorded)})"
                )
    for path in sorted(file_values.keys() & link_values.keys()):
        problems.append(f"{path} is recorded in both files and links")
    for path in file_values:
        if not is_managed_file(path) and path not in link_values:
            problems.append(f"{path} is outside the files kaji update manages")
    for path, targets in link_values.items():
        if path in file_values:
            continue
        if not all(is_managed_link(path, target) for target in targets):
            problems.append(
                f"{path} -> {', '.join(targets)} is not a skill link kaji update manages"
            )
    return problems


def check_bundle_paths(bundle: Bundle) -> list[str]:
    """同梱資材が管理領域の外を指していないか（kaji 側の不具合の検出）。"""
    problems = [
        f"{f.path.as_posix()} is outside the managed areas"
        for f in bundle.files()
        if not is_managed_file(f.path.as_posix())
    ]
    for name in bundle.skills:
        link = skill_link(name)
        if not is_managed_link(link.path, link.target):
            problems.append(f"skill name {name!r} does not make a valid skill link")
    return problems


def check_bundle_manifest(bundle: Bundle) -> list[str]:
    """同梱資材から書く manifest を適用前に作り、壊れていないかを検査する（kaji 側の不具合の検出）。

    同梱 index のパスの重複・スキーマ違反（skill が 0 件など）・読み戻せない内容を列挙する。
    1 件でもあれば、書いた manifest が次回の ``kaji update`` で壊れているとみなされるため、
    ツリーに触れる前に止める。
    """
    problems: list[str] = []
    for label, names in (
        ("file", [f.path.as_posix() for f in bundle.files()]),
        ("skill", list(bundle.skills)),
    ):
        seen: set[str] = set()
        for name in names:
            if name in seen:
                problems.append(f"{label} {name} is listed more than once in the bundle index")
            seen.add(name)
    if problems:
        return problems
    try:
        text = new_manifest_text(bundle)
        problems.extend(check_manifest_entries(parse_manifest(text)))
    except (ValidationError, ManifestError) as exc:
        problems.append(f"the manifest built from the bundle is invalid: {exc}")
    return problems


def new_manifest_text(bundle: Bundle) -> str:
    """新配布物の manifest テキスト（``kaji init`` が書くものと同じ）。"""
    return render_manifest(bundle_manifest(bundle))


def classify_entry(
    old: str | None, new: str | None, current: Observation
) -> tuple[UpdateAction, ConflictReason | None]:
    """旧・新・現から 1 パスの分類を決める（設計書 § パスごとの分類の表）。"""
    if current.kind is ObservedKind.BAD_PARENT:
        return UpdateAction.CONFLICT, ConflictReason.INVALID_PARENT
    if current.kind is ObservedKind.ABSENT:
        if old is not None and new is not None:
            return UpdateAction.CONFLICT, ConflictReason.DELETED
        if new is not None:
            return UpdateAction.ADD, None
        return UpdateAction.UNCHANGED, None
    if current.kind is ObservedKind.MATCHING_KIND:
        if new is not None and current.value == new:
            return UpdateAction.UNCHANGED, None
        if old is not None and current.value == old:
            return (UpdateAction.UPDATE if new is not None else UpdateAction.REMOVE), None
        if old is not None:
            return UpdateAction.CONFLICT, ConflictReason.EDITED
        return UpdateAction.CONFLICT, ConflictReason.OCCUPIED
    if old is None:
        return UpdateAction.CONFLICT, ConflictReason.OCCUPIED
    return UpdateAction.CONFLICT, ConflictReason.WRONG_KIND


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observe(root: Path, rel: str, kind: EntryKind) -> Observation:
    """``rel`` の現状を ``lstat`` で調べる（リンクはたどらない）。

    Raises:
        OSError: パスを検査できない。
    """
    bad = _bad_parent(root, rel)
    if bad is not None:
        return Observation(ObservedKind.BAD_PARENT, detail=f"{bad} is not a directory")
    target = root / rel
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return Observation(ObservedKind.ABSENT)
    if kind == "file" and stat.S_ISREG(st.st_mode):
        return Observation(ObservedKind.MATCHING_KIND, value=_sha256_file(target))
    if kind == "link" and stat.S_ISLNK(st.st_mode):
        return Observation(ObservedKind.MATCHING_KIND, value=os.readlink(target))
    return Observation(ObservedKind.OTHER_KIND, detail=f"is {_kind_name(st.st_mode)}")


def _detail(
    kind: EntryKind, action: UpdateAction, reason: ConflictReason | None, current: Observation
) -> str:
    if action is not UpdateAction.CONFLICT:
        return ""
    if reason is ConflictReason.DELETED:
        return "recorded but missing"
    if current.kind is ObservedKind.MATCHING_KIND:
        if kind == "link":
            return f"links to {current.value}"
        return "content differs from the recorded and the bundled version"
    return current.detail


def plan_update(
    root: Path, manifest: RepoManifest, bundle: Bundle, current_manifest_text: str
) -> UpdatePlan:
    """管理対象の全パスを分類する（読み取りだけ）。

    ``manifest`` は ``check_manifest_entries`` が問題を返さないもの（パスごとに旧の値が 1 つ）。

    Raises:
        OSError: パスを検査できない。
    """
    old: dict[str, tuple[EntryKind, str]] = {f.path: ("file", f.sha256) for f in manifest.files}
    old.update({link.path: ("link", link.target) for link in manifest.links})
    new: dict[str, tuple[EntryKind, str]] = {
        f.path.as_posix(): ("file", f.sha256) for f in bundle.files()
    }
    for name in bundle.skills:
        link = skill_link(name)
        new[link.path] = ("link", link.target)
    entries: list[PathPlan] = []
    for path in sorted(old.keys() | new.keys()):
        old_kind, old_value = old.get(path, (None, None))
        new_kind, new_value = new.get(path, (None, None))
        kind: EntryKind = new_kind or old_kind or "file"
        current = observe(root, path, kind)
        action, reason = classify_entry(old_value, new_value, current)
        entries.append(
            PathPlan(
                path=path,
                kind=kind,
                action=action,
                reason=reason,
                old=old_value,
                new=new_value,
                detail=_detail(kind, action, reason, current),
            )
        )
    return UpdatePlan(
        old_version=manifest.kaji_version,
        new_version=bundle.kaji_version,
        entries=tuple(entries),
        manifest_text=new_manifest_text(bundle),
        current_manifest_text=current_manifest_text,
    )


@dataclass(frozen=True)
class CleanupWarning:
    """追加したファイルは公開済みだが、一時ファイル ``tmp``（repo 相対）を消せなかった。"""

    path: str
    tmp: str
    error: str


@dataclass
class ApplyReport:
    """適用したパス（適用した順）と、公開後に一時ファイルを消せなかった警告。"""

    applied: list[str] = field(default_factory=list)
    warnings: list[CleanupWarning] = field(default_factory=list)


class UpdateApplyError(RuntimeError):
    """適用途中の失敗。``applied`` と ``warnings`` は失敗までの結果。"""

    def __init__(
        self, path: str, cause: str, applied: list[str], warnings: list[CleanupWarning]
    ) -> None:
        super().__init__(f"failed to update {path}: {cause}")
        self.path = path
        self.cause = cause
        self.applied = applied
        self.warnings = warnings


def _expect_unchanged(root: Path, entry: PathPlan, expected: Observation) -> None:
    """書き込みの直前に、``entry`` が計画時の状態のままかを確かめる。

    Raises:
        _Changed: 計画時から変わった。
        OSError: パスを検査できない。
    """
    current = observe(root, entry.path, entry.kind)
    if current.kind is not expected.kind or current.value != expected.value:
        raise _Changed(f"it changed after the plan was made ({_describe(current)})")


def _describe(current: Observation) -> str:
    if current.kind is ObservedKind.ABSENT:
        return "now missing"
    if current.kind is ObservedKind.MATCHING_KIND:
        return "now has other content"
    return f"now {current.detail}"


class _Changed(Exception):
    """書き込み直前の再確認で、計画時の状態と違った。"""


def _planned_bytes(entry: PathPlan, contents: dict[str, BundledFile]) -> bytes:
    """同梱資材から ``entry`` の内容を読み、計画時の sha256（``entry.new``）と一致するときだけ返す。

    計画後（承認待ちの間など）に同梱資材が変わると、manifest に記録する sha256 と違う内容を
    書いてしまうため、書くバイト列そのものを照合する。

    Raises:
        _Changed: 計画時の sha256 と一致しない。
        OSError: 読み出せない。
    """
    data = contents[entry.path].read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != entry.new:
        raise _Changed(
            f"the bundled file changed after the plan was made (sha256 {actual}, planned "
            f"{entry.new}); if kaji was not upgraded meanwhile, reinstall it "
            "(uv tool install --reinstall kaji)"
        )
    return data


def _prune_empty_dirs(root: Path, rel: str) -> None:
    """削除で空になった親ディレクトリを、管理領域の root の手前まで消す（空でなければ残す）。"""
    stop = _managed_root(rel)
    parent = rel.rpartition("/")[0]
    while parent != stop and parent.startswith(f"{stop}/"):
        try:
            os.rmdir(root / parent)
        except OSError:
            return
        parent = parent.rpartition("/")[0]


def apply_update(root: Path, plan: UpdatePlan, bundle: Bundle) -> ApplyReport:
    """計画を適用する（追加 → 更新 → 削除 → リンク）。manifest は書かない。

    衝突のある計画は渡さないこと。

    Raises:
        UpdateApplyError: 書き込み・再確認に失敗した。それまでに適用したパスと警告を持つ。
    """
    if plan.conflicts:
        raise ValueError("a plan with conflicts cannot be applied")
    contents = {f.path.as_posix(): f for f in bundle.files()}
    report = ApplyReport()
    files = [e for e in plan.entries if e.kind == "file"]
    links = [e for e in plan.entries if e.kind == "link"]
    ordered = [
        *(e for e in files if e.action is UpdateAction.ADD),
        *(e for e in files if e.action is UpdateAction.UPDATE),
        *(e for e in files if e.action is UpdateAction.REMOVE),
        *(e for e in links if e.action is UpdateAction.ADD),
        *(e for e in links if e.action is UpdateAction.UPDATE),
        *(e for e in links if e.action is UpdateAction.REMOVE),
    ]
    for entry in ordered:
        try:
            _apply_one(root, entry, contents, report)
        except (_Changed, OSError) as exc:
            raise UpdateApplyError(
                entry.path, str(exc), list(report.applied), list(report.warnings)
            ) from exc
        report.applied.append(entry.path)
    return report


def _apply_one(
    root: Path, entry: PathPlan, contents: dict[str, BundledFile], report: ApplyReport
) -> None:
    target = root / entry.path
    parent = entry.path.rpartition("/")[0]
    if entry.action is UpdateAction.ADD:
        _expect_unchanged(root, entry, Observation(ObservedKind.ABSENT))
        if entry.kind == "link":
            assert entry.new is not None
            _ensure_dirs(root, parent)
            os.symlink(entry.new, target)
            return
        data = _planned_bytes(entry, contents)
        _ensure_dirs(root, parent)
        outcome = atomic_publish_new_bytes(target, data)
        error = outcome.cleanup_error
        if error is not None:
            leftover = Path(error.filename) if error.filename else None
            tmp = (
                os.path.relpath(leftover, root)
                if leftover is not None
                else f"{parent}/.{target.name}.*.tmp"
            )
            report.warnings.append(CleanupWarning(entry.path, tmp, error.strerror or str(error)))
        return
    _expect_unchanged(root, entry, Observation(ObservedKind.MATCHING_KIND, value=entry.old))
    if entry.action is UpdateAction.UPDATE:
        if entry.kind == "link":
            assert entry.new is not None
            os.unlink(target)
            os.symlink(entry.new, target)
            return
        atomic_replace_existing(target, _planned_bytes(entry, contents))
        return
    os.unlink(target)
    _prune_empty_dirs(root, entry.path)


def check_kaji_dir(root: Path) -> str | None:
    """``.kaji`` が通常ディレクトリで、manifest が通常ファイルのままかを ``lstat`` で確かめる。

    計画後に ``.kaji`` が repo 外を指すリンクへ替わると、内容の比較だけでは気付かずに repo 外の
    設定を読み、manifest を書いてしまう。読み書きの直前に種別を再確認するために使う。

    Returns:
        問題の説明（問題が無ければ ``None``）。

    Raises:
        OSError: パスを検査できない。
    """
    kaji_dir, _, name = MANIFEST_PATH.rpartition("/")
    try:
        kaji_mode = os.lstat(root / kaji_dir).st_mode
    except FileNotFoundError:
        return f"{kaji_dir} is now missing"
    if not stat.S_ISDIR(kaji_mode):
        return f"{kaji_dir} is now {_kind_name(kaji_mode)}, not a directory"
    try:
        mode = os.lstat(root / kaji_dir / name).st_mode
    except FileNotFoundError:
        return f"{MANIFEST_PATH} is now missing"
    if not stat.S_ISREG(mode):
        return f"{MANIFEST_PATH} is now {_kind_name(mode)}, not a regular file"
    return None


def replace_manifest(root: Path, plan: UpdatePlan) -> None:
    """``.kaji/manifest.json`` を新しい内容に置き換える（計画時の種別と内容のままであること）。

    Raises:
        UpdateApplyError: manifest か ``.kaji`` が計画時から変わった、または置き換えに失敗した。
    """
    path = root / MANIFEST_PATH
    try:
        problem = check_kaji_dir(root)
        if problem is not None:
            raise _Changed(f"it changed after the plan was made ({problem})")
        current = path.read_bytes().decode("utf-8")
        if current != plan.current_manifest_text:
            raise _Changed("it changed after the plan was made")
        atomic_replace_existing(path, plan.manifest_text.encode("utf-8"))
    except (_Changed, OSError, UnicodeDecodeError) as exc:
        raise UpdateApplyError(MANIFEST_PATH, str(exc), [], []) from exc


__all__ = [
    "ApplyReport",
    "CleanupWarning",
    "ConflictReason",
    "MANAGED_FILE_DIRS",
    "Observation",
    "ObservedKind",
    "PathPlan",
    "UpdateAction",
    "UpdateApplyError",
    "UpdatePlan",
    "apply_update",
    "check_bundle_manifest",
    "check_bundle_paths",
    "check_kaji_dir",
    "check_manifest_entries",
    "classify_entry",
    "is_managed_file",
    "is_managed_link",
    "new_manifest_text",
    "observe",
    "plan_update",
    "replace_manifest",
]

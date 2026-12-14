"""``kaji update`` subcommand (Issue #673).

Brings the official workflows, skills, agent definitions, kaji docs, and Codex skill links copied by
``kaji init`` up to the bundled assets of the installed kaji, without losing the user's edits:
``.kaji/manifest.json`` (what was distributed), the working tree, and the bundled assets are
compared, and only unedited managed paths are updated or removed. Any conflict stops the whole
update before anything is written. The manifest is rewritten last, only after every write and the
validation succeeded. The pure logic and file operations live in ``kaji_harness.repo_init``; this
module handles arguments, interaction, output, and exit codes.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import BundleIntegrityError, BundleUnavailableError
from ..repo_init import (
    CONFIG_PATH,
    MANIFEST_PATH,
    OFFICIAL_WORKFLOW_DIR,
    Bundle,
    CleanupWarning,
    ConflictReason,
    GitCommandError,
    ManifestError,
    PathPlan,
    RepoManifest,
    UpdateAction,
    UpdateApplyError,
    UpdatePlan,
    apply_update,
    check_bundle_manifest,
    check_bundle_paths,
    check_kaji_dir,
    check_manifest_entries,
    load_installed_bundle,
    parse_manifest,
    plan_update,
    replace_manifest,
    toplevel,
)
from .exit_codes import EXIT_ABORT, EXIT_INVALID_INPUT, EXIT_OK, EXIT_RUNTIME_ERROR
from .install_validation import NOT_READ, find_unreadable_workflows, validate_installed

GUIDE = "docs/guides/adopting-kaji.md"
CONFLICT_GUIDE = f"{GUIDE}#resolving-update-conflicts"
RECOVERY_GUIDE = f"{GUIDE}#when-kaji-update-stops-partway"
_KAJI_DIR = ".kaji"
_RESTORE_MANIFEST = (
    f"restore {MANIFEST_PATH} from Git (git checkout -- {MANIFEST_PATH}), then rerun kaji update"
)
_RESTORE_MANIFEST_REV = (
    f"restore it from Git: find the last good version with `git log -- {MANIFEST_PATH}`, "
    f"then `git checkout <rev> -- {MANIFEST_PATH}`, and rerun kaji update"
)
_UNDO_WITH_GIT = (
    "or undo with Git: compare the applied paths with `git status` and `git diff`, restore only "
    "the updated or removed tracked paths with `git restore -- <paths>`, and delete only the "
    f"untracked files you confirmed this run added (see {RECOVERY_GUIDE})"
)
_FIX_UNREADABLE_WORKFLOWS = (
    f"kaji update validates every *.yaml in {OFFICIAL_WORKFLOW_DIR} and {NOT_READ}: replace each "
    "path above with a regular file inside the repository, or move it out of "
    f"{OFFICIAL_WORKFLOW_DIR} (kaji does not ship it), then rerun kaji update"
)
_RESTORE_KAJI_DIR = (
    f"make {_KAJI_DIR} a regular directory inside the repository again (see `git status`; "
    "kaji update does not read or write through a link), then rerun kaji update"
)
_EDITED_LINK_STEP = (
    "edited (link): note where your link points now (shown above) if you still need it, put back "
    "the link kaji installed (`rm <path> && ln -s <installed target> <path>`), rerun kaji update, "
    "then re-create your link if you still need it (under another name for a skill kaji still "
    "ships, so the next update does not stop on it)"
)
_CONFLICT_STEPS: dict[ConflictReason, str] = {
    ConflictReason.EDITED: (
        "edited: commit your edits, restore the version kaji installed (the one whose sha256 is "
        "shown, found with `git log -- <path>` and `git show <rev>:<path>`), rerun kaji update, "
        "then re-apply the edits you still need"
    ),
    ConflictReason.DELETED: (
        "deleted: restore the file from Git (`git checkout -- <path>`), then rerun kaji update"
    ),
    ConflictReason.OCCUPIED: (
        "occupied: move your file away (kaji update adds a file there), then rerun kaji update"
    ),
    ConflictReason.WRONG_KIND: (
        "wrong kind: put back what kaji installed (`git checkout -- <path>`), then rerun "
        "kaji update"
    ),
    ConflictReason.INVALID_PARENT: (
        "invalid parent: make the parent a regular directory inside the repository again, "
        "then rerun kaji update"
    ),
}


@dataclass(frozen=True)
class UpdateOptions:
    """Command-line options of ``kaji update``."""

    dry_run: bool = False
    yes: bool = False


def _is_interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


@dataclass
class UpdateEnvironment:
    """External effects of ``kaji update`` (replaced in tests)."""

    cwd: Path = field(default_factory=Path.cwd)
    interactive: bool = field(default_factory=_is_interactive)
    ask: Callable[[str], str] = input
    load_bundle: Callable[[], Bundle] = load_installed_bundle


class _Stop(Exception):
    """Ends ``kaji update`` with an exit code after the message was printed."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _fail(code: int, problem: str, *next_steps: str) -> _Stop:
    print(f"kaji update: {problem}", file=sys.stderr)
    for step in next_steps:
        print(f"  next: {step}", file=sys.stderr)
    return _Stop(code)


def cmd_update(args: argparse.Namespace) -> int:
    """Execute the ``update`` subcommand."""
    options = UpdateOptions(dry_run=args.dry_run, yes=args.yes)
    return run_update(options, UpdateEnvironment())


def run_update(options: UpdateOptions, env: UpdateEnvironment) -> int:
    """Run ``kaji update`` and return the exit code."""
    try:
        return _run(options, env)
    except _Stop as stop:
        return stop.code


def _run(options: UpdateOptions, env: UpdateEnvironment) -> int:
    try:
        root = toplevel(env.cwd)
    except GitCommandError as exc:
        raise _fail(
            EXIT_INVALID_INPUT,
            f"not inside a git repository ({exc})",
            "cd into the repository where kaji is installed, then run: kaji update",
        ) from exc
    manifest, manifest_text = _read_manifest(root)
    _check_config(root)
    bundle = _load_bundle(env)
    try:
        plan = plan_update(root, manifest, bundle, manifest_text)
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc

    _print_plan(plan)
    unreadable = _unreadable_workflows(root, plan)
    if plan.conflicts or unreadable:
        if plan.conflicts:
            _print_conflicts(plan.conflicts)
        if unreadable:
            _print_unreadable_workflows(unreadable)
        return EXIT_ABORT
    if plan.is_noop:
        print("already up to date: nothing to change")
        return EXIT_OK
    if options.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    if not options.yes:
        if not env.interactive:
            raise _fail(
                EXIT_INVALID_INPUT,
                "approval is needed but there is no terminal; nothing was changed",
                "review the plan above, then apply it with: kaji update --yes",
            )
        if not _confirm(env):
            print("kaji update: declined; nothing was changed")
            return EXIT_OK
    problem = _kaji_dir_problem(root)
    if problem is not None:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"{problem} after the plan was made; nothing was changed",
            _RESTORE_KAJI_DIR,
        )
    _apply(root, plan, bundle)
    _print_next_steps()
    return EXIT_OK


# ---------------------------------------------------------------- sources


def _not_installed() -> _Stop:
    return _fail(
        EXIT_ABORT,
        f"{MANIFEST_PATH} is missing: kaji update works only in repositories where kaji init "
        "installed kaji",
        f"if you deleted it, restore it with: git checkout -- {MANIFEST_PATH}",
        "repositories made from the starter have no manifest and are not updated by kaji update",
    )


def _lstat_mode(path: Path) -> int | None:
    try:
        return os.lstat(path).st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc


def _read_manifest(root: Path) -> tuple[RepoManifest, str]:
    """Read the manifest strictly: ``.kaji`` and the manifest are read only as regular entries."""
    kaji_mode = _lstat_mode(root / _KAJI_DIR)
    if kaji_mode is None:
        raise _not_installed()
    if not stat.S_ISDIR(kaji_mode):
        raise _fail(
            EXIT_ABORT,
            f"{_KAJI_DIR} is not a directory (a file or a symbolic link); nothing is read through it",
            f"restore {_KAJI_DIR} from Git (see `git status`), then rerun kaji update",
        )
    path = root / MANIFEST_PATH
    mode = _lstat_mode(path)
    if mode is None:
        raise _not_installed()
    if not stat.S_ISREG(mode):
        raise _fail(EXIT_ABORT, f"{MANIFEST_PATH} is not a regular file", _RESTORE_MANIFEST)
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(
            EXIT_ABORT, f"{MANIFEST_PATH} is not UTF-8 text: {exc}", _RESTORE_MANIFEST
        ) from exc
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot read {MANIFEST_PATH}: {exc}") from exc
    try:
        manifest = parse_manifest(text)
    except ManifestError as exc:
        raise _fail(EXIT_ABORT, str(exc), _RESTORE_MANIFEST) from exc
    problems = check_manifest_entries(manifest)
    if problems:
        print(f"kaji update: {MANIFEST_PATH} has invalid entries:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        raise _fail(
            EXIT_ABORT,
            f"{MANIFEST_PATH} is broken ({len(problems)} problems); nothing was changed",
            _RESTORE_MANIFEST_REV,
        )
    return manifest, text


def _check_config(root: Path) -> None:
    mode = _lstat_mode(root / CONFIG_PATH)
    if mode is None or not stat.S_ISREG(mode):
        raise _fail(
            EXIT_ABORT,
            f"{CONFIG_PATH} is missing or not a regular file",
            f"restore it from Git (git checkout -- {CONFIG_PATH}), then rerun kaji update",
        )


def _load_bundle(env: UpdateEnvironment) -> Bundle:
    try:
        bundle = env.load_bundle()
    except BundleUnavailableError as exc:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            "this kaji has no bundled assets (editable install?), so there is nothing to "
            "update from",
            "install a released kaji (uv tool install kaji), then rerun kaji update",
        ) from exc
    except BundleIntegrityError as exc:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"the bundled assets are broken: {exc}",
            "reinstall kaji (uv tool install --reinstall kaji), then rerun kaji update",
        ) from exc
    problems = check_bundle_paths(bundle)
    if problems:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"the bundled assets include paths kaji update does not manage (kaji bug): "
            f"{'; '.join(problems[:5])}",
            "reinstall kaji (uv tool install --reinstall kaji); report it if it persists",
        )
    problems = check_bundle_manifest(bundle)
    if problems:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"the bundled assets are broken and do not make a valid {MANIFEST_PATH} (kaji bug); "
            f"nothing was changed: {'; '.join(problems[:5])}",
            "reinstall kaji (uv tool install --reinstall kaji); report it if it persists",
        )
    return bundle


def _unreadable_workflows(root: Path, plan: UpdatePlan) -> list[tuple[str, str]]:
    """Validation targets that are not regular files inside the repository (checked before writing).

    Managed paths are left to the plan: a link there is already a conflict (wrong kind).
    """
    managed = {entry.path for entry in plan.entries}
    try:
        found = find_unreadable_workflows(root, OFFICIAL_WORKFLOW_DIR)
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc
    return [(path, what) for path, what in found if path not in managed]


def _kaji_dir_problem(root: Path) -> str | None:
    try:
        return check_kaji_dir(root)
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc


# ---------------------------------------------------------------- apply


def _confirm(env: UpdateEnvironment) -> bool:
    try:
        answer = env.ask("Apply these changes? [y/N]: ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _print_warnings(warnings: Sequence[CleanupWarning]) -> None:
    for warning in warnings:
        print(
            f"warning: published {warning.path} but could not remove its temporary file "
            f"{warning.tmp}: {warning.error}",
            file=sys.stderr,
        )
        print(f"  next: remove it before committing: rm {warning.tmp}", file=sys.stderr)


def _stopped_partway(cause: str, applied: Sequence[str], fix: str) -> _Stop:
    """Report a failure after writing started: the cause, the applied paths, and how to recover."""
    print(f"kaji update: {cause}", file=sys.stderr)
    print(f"  applied before the failure ({len(applied)}):", file=sys.stderr)
    for path in applied:
        print(f"    {path}", file=sys.stderr)
    return _fail(
        EXIT_RUNTIME_ERROR,
        f"the update stopped partway; {MANIFEST_PATH} was not changed",
        fix,
        _UNDO_WITH_GIT,
    )


def _apply(root: Path, plan: UpdatePlan, bundle: Bundle) -> None:
    try:
        report = apply_update(root, plan, bundle)
    except UpdateApplyError as exc:
        _print_warnings(exc.warnings)
        raise _stopped_partway(
            str(exc),
            exc.applied,
            "fix the cause, then rerun kaji update (applied paths now count as unchanged, so "
            "only the rest is applied)",
        ) from exc
    _print_warnings(report.warnings)
    print(f"applied: {len(report.applied)} paths")
    try:
        problem = check_kaji_dir(root)
    except OSError as exc:
        # 書き込み後の失敗なので、適用前の _kaji_dir_problem と違い適用済み一覧と復旧手順を出す
        raise _stopped_partway(
            f"cannot inspect the repository: {exc}; the workflows were not validated",
            report.applied,
            "fix the cause, then rerun kaji update (applied paths now count as unchanged, so "
            "only the manifest is left to write)",
        ) from exc
    if problem is not None:
        raise _stopped_partway(
            f"{problem} after the plan was made; the workflows were not validated",
            report.applied,
            _RESTORE_KAJI_DIR,
        )
    errors = validate_installed(root, OFFICIAL_WORKFLOW_DIR)
    if errors:
        print("validation: FAILED", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        raise _stopped_partway(
            "the updated workflows do not validate with every profile",
            report.applied,
            f"fix the paths named in the errors above (kaji update does not migrate settings: fix "
            f"{CONFIG_PATH} for profile errors; replace a workflow that is a link with a regular "
            f"file, or move a workflow kaji does not ship out of {OFFICIAL_WORKFLOW_DIR}), then "
            "rerun kaji update (only the manifest is left to write)",
        )
    try:
        replace_manifest(root, plan)
    except UpdateApplyError as exc:
        raise _stopped_partway(
            f"{exc}; the other paths are already applied",
            report.applied,
            "fix the cause, then rerun kaji update (only the manifest is left to write)",
        ) from exc
    print(f"manifest: wrote {MANIFEST_PATH} (kaji {plan.new_version})")


# ---------------------------------------------------------------- output


def _print_paths(title: str, entries: Sequence[PathPlan]) -> None:
    if not entries:
        return
    print(f"  {title} ({len(entries)}):")
    for entry in entries:
        print(f"    {entry.path}")


def _print_plan(plan: UpdatePlan) -> None:
    print(f"kaji update: kaji {plan.old_version} → kaji {plan.new_version}")
    _print_paths("add", plan.of(UpdateAction.ADD))
    _print_paths("update", plan.of(UpdateAction.UPDATE))
    _print_paths("remove", plan.of(UpdateAction.REMOVE))
    print(f"  unchanged: {len(plan.of(UpdateAction.UNCHANGED))}")
    if plan.conflicts:
        print(f"  conflicts: {len(plan.conflicts)} (listed on stderr)")
    manifest = "rewrite" if plan.manifest_changes else "unchanged"
    print(f"  manifest: {manifest} {MANIFEST_PATH}")


def _conflict_line(entry: PathPlan) -> str:
    assert entry.reason is not None
    detail = entry.detail
    if entry.reason is ConflictReason.EDITED:
        if entry.kind == "file":
            detail = f"{detail}; recorded sha256 {entry.old}"
        else:
            detail = f"{detail}; kaji installed a link to {entry.old}"
    return f"  {entry.reason}: {entry.path} ({detail})"


def _conflict_steps(conflicts: Sequence[PathPlan]) -> list[str]:
    steps: list[str] = []
    for reason in ConflictReason:
        kinds = {entry.kind for entry in conflicts if entry.reason is reason}
        if reason is ConflictReason.EDITED and "link" in kinds:
            if "file" in kinds:
                steps.append(_CONFLICT_STEPS[reason])
            steps.append(_EDITED_LINK_STEP)
        elif kinds:
            steps.append(_CONFLICT_STEPS[reason])
    return steps


def _print_conflicts(conflicts: Sequence[PathPlan]) -> None:
    print(
        f"kaji update: {len(conflicts)} conflicts; nothing was changed (the whole update waits "
        "until they are resolved)",
        file=sys.stderr,
    )
    for entry in conflicts:
        print(_conflict_line(entry), file=sys.stderr)
    for step in _conflict_steps(conflicts):
        print(f"  next: {step}", file=sys.stderr)
    print(f"  guide: {CONFLICT_GUIDE}", file=sys.stderr)


def _print_unreadable_workflows(unreadable: Sequence[tuple[str, str]]) -> None:
    print(
        f"kaji update: {len(unreadable)} paths in {OFFICIAL_WORKFLOW_DIR} cannot be validated "
        "without following a link; nothing was changed",
        file=sys.stderr,
    )
    for path, what in unreadable:
        print(f"  {path} ({what})", file=sys.stderr)
    print(f"  next: {_FIX_UNREADABLE_WORKFLOWS}", file=sys.stderr)
    print(f"  guide: {CONFLICT_GUIDE}", file=sys.stderr)


def _print_next_steps() -> None:
    print("next steps:")
    print("  review the changes: git status && git diff")
    print(
        '  commit them: git add .kaji .claude .agents && git commit -m "chore: update kaji assets"'
    )
    print("  new skills may need new GitHub labels: kaji init --setup-labels")
    print("  check the setup: kaji doctor")

"""``kaji init`` subcommand (Issue #584).

Adopts kaji into an existing GitHub repository: installs the bundled official workflows, skills,
and shared settings on the first run, sets only the personal profile on later runs (for example
after a teammate clones an adopted repository), and creates missing GitHub labels only after
approval. The pure logic and file operations live in ``kaji_harness.repo_init``; this module
handles arguments, interaction, output, and exit codes.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..config import IncidentConfig, KajiConfig
from ..errors import (
    BundleIntegrityError,
    BundleUnavailableError,
    ConfigLoadError,
    ConfigNotFoundError,
    WorkflowValidationError,
)
from ..fsio import atomic_publish_new, atomic_replace_existing
from ..preflight import preflight_workflow
from ..profiles import (
    Profile,
    ProfileSelection,
    apply_profile,
    parse_profiles,
    prefix_profile_errors,
)
from ..providers.github import GitHubProvider
from ..repo_init import (
    CONFIG_PATH,
    LOCAL_CONFIG_PATH,
    MANIFEST_PATH,
    OFFICIAL_WORKFLOW_DIR,
    Bundle,
    GitCommandError,
    LabelClient,
    LabelPlan,
    LabelSpec,
    LocalConfigError,
    ManifestError,
    PathReport,
    PathStatus,
    RemoteCandidate,
    RemoteResolutionError,
    RepoManifest,
    RepoState,
    RepoStateKind,
    SharedWriteError,
    bundle_manifest,
    check_local_config_path,
    classification_inputs,
    classify_repo,
    create_missing,
    default_branch,
    is_ignored,
    list_remotes,
    load_installed_bundle,
    plan_labels,
    plan_shared,
    profile_binaries,
    profile_candidates,
    read_local_config,
    read_manifest,
    render_config,
    required_labels,
    resolve_remote,
    set_profile_text,
    toplevel,
    write_shared,
)
from ..workflow import load_workflow
from .exit_codes import EXIT_ABORT, EXIT_INVALID_INPUT, EXIT_OK, EXIT_RUNTIME_ERROR

_ABSENT_LIST_LIMIT = 20
_KAJI_DIR = ".kaji"
_SHARED_ADD = "git add .kaji .claude .agents .kaji-artifacts/.gitignore"


@dataclass(frozen=True)
class InitOptions:
    """Command-line options of ``kaji init``."""

    profile: str | None = None
    remote: str | None = None
    setup_labels: bool = False
    dry_run: bool = False


def _default_label_client(repo: str, root: Path) -> LabelClient:
    return GitHubProvider(repo=repo, repo_root=root)


def _is_interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


@dataclass
class InitEnvironment:
    """External effects of ``kaji init`` (replaced in tests)."""

    cwd: Path = field(default_factory=Path.cwd)
    interactive: bool = field(default_factory=_is_interactive)
    which: Callable[[str], str | None] = shutil.which
    ask: Callable[[str], str] = input
    load_bundle: Callable[[], Bundle] = load_installed_bundle
    label_client: Callable[[str, Path], LabelClient] = _default_label_client


class _Stop(Exception):
    """Ends ``kaji init`` with an exit code after the message was printed."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _fail(code: int, problem: str, *next_steps: str) -> _Stop:
    print(f"kaji init: {problem}", file=sys.stderr)
    for step in next_steps:
        print(f"  next: {step}", file=sys.stderr)
    return _Stop(code)


def cmd_init(args: argparse.Namespace) -> int:
    """Execute the ``init`` subcommand."""
    options = InitOptions(
        profile=args.profile,
        remote=args.remote,
        setup_labels=args.setup_labels,
        dry_run=args.dry_run,
    )
    return run_init(options, InitEnvironment())


@dataclass
class _Shared:
    """Shared settings: what the tracked config holds or will hold."""

    profiles: dict[str, Profile]
    incident: IncidentConfig
    repo: str | None
    remote: RemoteCandidate | None = None
    remote_candidates: tuple[RemoteCandidate, ...] = ()
    branch: str | None = None
    config_text: str | None = None
    #: ``provider.github.repo`` set by the personal ``config.local.toml`` (labels never go there).
    overlay_repo: str | None = None


@dataclass
class _LocalPlan:
    before: str | None
    after: str | None
    new_text: str | None
    candidates: tuple[str, ...]
    recommended: str | None
    warnings: list[str] = field(default_factory=list)


def run_init(options: InitOptions, env: InitEnvironment) -> int:
    """Run ``kaji init`` and return the exit code."""
    try:
        return _run(options, env)
    except _Stop as stop:
        return stop.code


def _run(options: InitOptions, env: InitEnvironment) -> int:
    try:
        root = toplevel(env.cwd)
    except GitCommandError as exc:
        raise _fail(
            EXIT_INVALID_INPUT,
            f"not inside a git repository ({exc})",
            "cd into the repository you want to adopt kaji in, then run: kaji init",
        ) from exc
    manifest, bundle = _load_sources(root, env)
    state = _classify(root, manifest, bundle)
    if state.kind is RepoStateKind.BLOCKED:
        _print_blocked(state)
        return EXIT_ABORT
    fresh = state.kind is RepoStateKind.FRESH

    try:
        problem = check_local_config_path(root, installed=not fresh)
    except GitCommandError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"git failed: {exc}") from exc
    if problem is not None:
        raise _fail(
            EXIT_INVALID_INPUT,
            problem,
            f"fix {LOCAL_CONFIG_PATH} (it must be an untracked, ignored regular file), "
            "then rerun kaji init",
        )
    try:
        local = read_local_config(root / LOCAL_CONFIG_PATH)
    except LocalConfigError as exc:
        raise _fail(
            EXIT_INVALID_INPUT, str(exc), f"fix {LOCAL_CONFIG_PATH}, then rerun kaji init"
        ) from exc

    shared = (
        _plan_fresh_shared(root, options, env, bundle) if fresh else _load_installed(root, options)
    )
    shared.overlay_repo = _overlay_repo(local.text)
    local_plan = _plan_local(options, env, shared.profiles, local.text, local.profile)
    labels = _plan_label_check(root, options, env, shared, fresh)

    if options.dry_run:
        _print_dry_run(fresh, state, shared, local_plan, labels, bundle)
        return EXIT_OK

    if labels is not None:
        _print_label_target(shared, "")  # before the question, so the answer names the repository
    approve = options.setup_labels
    if fresh and not approve and env.interactive and labels and labels.missing:
        assert shared.repo is not None
        approve = _ask_labels(env, labels.missing, shared.repo)

    if fresh:
        assert bundle is not None and shared.config_text is not None
        _write_shared_files(root, bundle, shared.config_text)
    if local_plan.new_text is not None:
        _write_local(root, local.text is not None, local_plan.new_text)

    _print_summary(fresh, state, shared, local_plan)
    label_code = _apply_labels(root, env, shared, labels, approve)
    errors = _validate_installed(root)
    if errors:
        print("validation: FAILED", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        raise _fail(
            EXIT_RUNTIME_ERROR,
            "the installed workflows do not validate with every profile",
            "fix the errors above, then check with: kaji validate .kaji/wf/official/*.yaml",
        )
    _print_next_steps(fresh)
    return label_code


# ---------------------------------------------------------------- sources and state


def _kaji_dir_is_usable(root: Path) -> bool:
    """``.kaji`` が無いか通常のディレクトリか（ファイル・リンクなら ``False``。リンクはたどらない）。"""
    try:
        st = os.lstat(root / _KAJI_DIR)
    except FileNotFoundError:
        return True
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc
    return stat.S_ISDIR(st.st_mode)


def _read_manifest_if_present(root: Path) -> RepoManifest | None:
    manifest_path = root / MANIFEST_PATH
    try:
        is_manifest = stat.S_ISREG(os.lstat(manifest_path).st_mode)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc
    if not is_manifest:
        return None
    try:
        return read_manifest(manifest_path)
    except ManifestError as exc:
        raise _fail(
            EXIT_ABORT,
            str(exc),
            f"restore {MANIFEST_PATH} from Git (git checkout -- {MANIFEST_PATH}), "
            "then rerun kaji init",
        ) from exc


def _load_sources(root: Path, env: InitEnvironment) -> tuple[RepoManifest | None, Bundle | None]:
    # .kaji itself is checked before the manifest: a regular file would make the manifest lstat
    # fail, and a link would make kaji init read a manifest outside the repository.
    kaji_dir_usable = _kaji_dir_is_usable(root)
    if kaji_dir_usable:
        manifest = _read_manifest_if_present(root)
        if manifest is not None:
            return manifest, None
    try:
        return None, env.load_bundle()
    except (BundleUnavailableError, BundleIntegrityError) as exc:
        if not kaji_dir_usable:
            # Without the bundle the full list cannot be built; .kaji alone already blocks.
            _print_blocked(
                RepoState(
                    RepoStateKind.BLOCKED,
                    (
                        PathReport(
                            _KAJI_DIR, PathStatus.BAD_PARENT, f"{_KAJI_DIR} is not a directory"
                        ),
                    ),
                )
            )
            raise _Stop(EXIT_ABORT) from exc
        if isinstance(exc, BundleIntegrityError):
            raise _fail(
                EXIT_RUNTIME_ERROR,
                f"the bundled assets are broken: {exc}",
                "reinstall kaji (uv tool install --reinstall kaji), then rerun kaji init",
            ) from exc
        raise _fail(
            EXIT_RUNTIME_ERROR,
            "this kaji has no bundled assets (editable install?), so it cannot tell whether "
            f"the repository is new or adopted from a starter ({MANIFEST_PATH} is missing)",
            "install a released kaji (uv tool install kaji), then rerun kaji init",
        ) from exc


def _classify(root: Path, manifest: RepoManifest | None, bundle: Bundle | None) -> RepoState:
    if manifest is not None:
        files, links, extras = classification_inputs(manifest, manifest_is_planned=False)
    else:
        assert bundle is not None
        files, links, extras = classification_inputs(
            bundle_manifest(bundle), manifest_is_planned=True
        )
    try:
        return classify_repo(root, managed_files=files, managed_links=links, extra_files=extras)
    except OSError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"cannot inspect the repository: {exc}") from exc


def _print_blocked(state: RepoState) -> None:
    print(
        "kaji init: stopped before writing anything: the repository is partly adopted or has "
        "files in the way of kaji's shared files",
        file=sys.stderr,
    )
    for status in PathStatus:
        reports = [r for r in state.reports if r.status is status]
        if not reports:
            continue
        print(f"  {status.value} ({len(reports)}):", file=sys.stderr)
        shown = reports[:_ABSENT_LIST_LIMIT] if status is PathStatus.ABSENT else reports
        for report in shown:
            detail = f"  ({report.detail})" if report.detail else ""
            print(f"    {report.path}{detail}", file=sys.stderr)
        if len(shown) < len(reports):
            print(f"    ... and {len(reports) - len(shown)} more", file=sys.stderr)
    print(
        "  next: kaji init never deletes or overwrites files. If an earlier kaji init stopped "
        "half-way, check `git status`, remove the untracked files listed as "
        f"'{PathStatus.SAME.value}' and the files kaji init creates ({MANIFEST_PATH}, "
        ".kaji/.gitignore, .kaji-artifacts/.gitignore, .agents/skills/*), then rerun kaji init. "
        "Otherwise rename or move the conflicting paths first.",
        file=sys.stderr,
    )


# ---------------------------------------------------------------- shared settings


def _choose(env: InitEnvironment, title: str, options: Sequence[str], default: int | None) -> int:
    print(title)
    for index, label in enumerate(options):
        marker = " (recommended)" if index == default else ""
        print(f"  {index + 1}) {label}{marker}")
    hint = f" (default {default + 1})" if default is not None else ""
    try:
        answer = env.ask(f"Choose 1-{len(options)}{hint}: ").strip()
    except EOFError as exc:
        raise _fail(EXIT_INVALID_INPUT, "no answer was given") from exc
    if not answer and default is not None:
        return default
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return int(answer) - 1
    raise _fail(EXIT_INVALID_INPUT, f"invalid choice: {answer!r}", "rerun kaji init")


def _plan_fresh_shared(
    root: Path, options: InitOptions, env: InitEnvironment, bundle: Bundle | None
) -> _Shared:
    assert bundle is not None
    try:
        profiles = parse_profiles(tomllib.loads(bundle.profiles_template()).get("profiles"))
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"the bundled profile template is broken: {exc}",
            "reinstall kaji (uv tool install --reinstall kaji), then rerun kaji init",
        ) from exc
    try:
        remotes = list_remotes(root)
    except GitCommandError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"git failed: {exc}") from exc
    try:
        choice = resolve_remote(remotes, options.remote)
    except RemoteResolutionError as exc:
        raise _fail(
            EXIT_INVALID_INPUT,
            str(exc),
            "add a GitHub remote (git remote add origin git@github.com:<owner>/<repo>.git) "
            "or pick one with: kaji init --remote <name>",
        ) from exc
    shared = _Shared(
        profiles=profiles,
        incident=IncidentConfig(),
        repo=None,
        remote=choice.chosen,
        remote_candidates=choice.candidates,
    )
    if shared.remote is None and not options.dry_run:
        labels = [f"{c.name} -> {c.repo}" for c in choice.candidates]
        if not env.interactive:
            raise _fail(
                EXIT_INVALID_INPUT,
                "several git remotes point to different GitHub repositories: " + ", ".join(labels),
                "choose one with: kaji init --remote <name>",
            )
        index = _choose(env, "Which GitHub repository does this checkout belong to?", labels, None)
        shared.remote = choice.candidates[index]
    if shared.remote is not None:
        shared.repo = shared.remote.repo
        try:
            shared.branch = default_branch(root, shared.remote.name)
        except GitCommandError as exc:
            raise _fail(EXIT_RUNTIME_ERROR, f"git failed: {exc}") from exc
        shared.config_text = render_config(
            profiles_template=bundle.profiles_template(),
            repo=shared.remote.repo,
            default_branch=shared.branch,
            git_remote=shared.remote.name,
        )
    return shared


def _tracked_repo(root: Path) -> str | None:
    """``provider.github.repo`` of the tracked ``config.toml`` alone (no personal overlay)."""
    try:
        data = tomllib.loads((root / CONFIG_PATH).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise _fail(
            EXIT_INVALID_INPUT, f"cannot read {CONFIG_PATH}: {exc}", f"fix {CONFIG_PATH}"
        ) from exc
    return _github_repo(data)


def _github_repo(data: dict[str, object]) -> str | None:
    provider = data.get("provider")
    github = provider.get("github") if isinstance(provider, dict) else None
    repo = github.get("repo") if isinstance(github, dict) else None
    return repo if isinstance(repo, str) and repo else None


def _overlay_repo(local_text: str | None) -> str | None:
    """``provider.github.repo`` of ``config.local.toml`` (already parsed once, so valid TOML)."""
    if not local_text:
        return None
    try:
        return _github_repo(tomllib.loads(local_text))
    except tomllib.TOMLDecodeError:
        return None


def _check_installed_remote(root: Path, requested: str, repo: str | None) -> None:
    """An explicit ``--remote`` in an adopted repository must exist and match the shared repo."""
    try:
        remotes = list_remotes(root)
    except GitCommandError as exc:
        raise _fail(EXIT_RUNTIME_ERROR, f"git failed: {exc}") from exc
    try:
        chosen = resolve_remote(remotes, requested).chosen
    except RemoteResolutionError as exc:
        raise _fail(
            EXIT_INVALID_INPUT,
            str(exc),
            "kaji is already adopted here, so --remote is not needed: rerun kaji init without it",
        ) from exc
    assert chosen is not None
    if repo is None or chosen.repo.casefold() != repo.casefold():
        shared_repo = repo or "(not set)"
        raise _fail(
            EXIT_INVALID_INPUT,
            f"git remote {requested!r} points to {chosen.repo}, but provider.github.repo in "
            f"{CONFIG_PATH} is {shared_repo}; kaji init does not change the shared settings of an "
            "adopted repository",
            "rerun kaji init without --remote (labels go to provider.github.repo of "
            f"{CONFIG_PATH}), or fix {CONFIG_PATH} first",
        )


def _load_installed(root: Path, options: InitOptions) -> _Shared:
    try:
        config = KajiConfig.discover(root)
    except (ConfigLoadError, ConfigNotFoundError) as exc:
        raise _fail(
            EXIT_INVALID_INPUT, str(exc), f"fix {CONFIG_PATH}, then rerun kaji init"
        ) from exc
    if not config.profiles:
        raise _fail(
            EXIT_INVALID_INPUT,
            f"{CONFIG_PATH} defines no [profiles]",
            f"add [profiles.<name>.tiers] tables to {CONFIG_PATH} (see "
            "docs/reference/configuration.md), then rerun kaji init",
        )
    # Labels go to the shared repository that the first install wrote, never to a personal
    # override in config.local.toml, so the first run and later retries use the same repository.
    repo = _tracked_repo(root)
    if options.remote is not None:
        _check_installed_remote(root, options.remote, repo)
    return _Shared(profiles=dict(config.profiles), incident=config.incident, repo=repo)


# ---------------------------------------------------------------- personal profile


def _plan_local(
    options: InitOptions,
    env: InitEnvironment,
    profiles: dict[str, Profile],
    text: str | None,
    current: str | None,
) -> _LocalPlan:
    found = profile_candidates(profiles, env.which)
    plan = _LocalPlan(
        before=current,
        after=None,
        new_text=None,
        candidates=found.candidates,
        recommended=found.recommended,
    )
    defined = ", ".join(profiles)
    if options.profile is not None:
        if options.profile not in profiles:
            raise _fail(
                EXIT_INVALID_INPUT,
                f"profile {options.profile!r} is not defined in {CONFIG_PATH} (defined: {defined})",
                f"kaji init --profile <{'|'.join(profiles)}>",
            )
        plan.after = options.profile
        missing = [b for b in profile_binaries(profiles[options.profile]) if env.which(b) is None]
        if missing:
            plan.warnings.append(
                f"profile {options.profile!r} uses {', '.join(missing)}, which is not on PATH"
            )
    elif current is not None and current in profiles:
        plan.after = current
    else:
        if current is not None:
            plan.warnings.append(
                f"{LOCAL_CONFIG_PATH} selects undefined profile {current!r}; choose another one"
            )
        if options.dry_run:
            return plan
        if not found.candidates:
            raise _fail(
                EXIT_INVALID_INPUT,
                "no profile can be chosen: none of the profiles has all of its agent CLIs on "
                f"PATH (profiles: {defined})",
                "install claude or codex, or pick a profile anyway with: "
                f"kaji init --profile <{'|'.join(profiles)}>",
            )
        if not env.interactive:
            raise _fail(
                EXIT_INVALID_INPUT,
                "no profile is selected and the terminal is not interactive",
                f"kaji init --profile {found.recommended or found.candidates[0]} "
                f"(candidates: {', '.join(found.candidates)})",
            )
        default = found.candidates.index(found.recommended) if found.recommended else None
        index = _choose(env, "Which profile do you want to use?", found.candidates, default)
        plan.after = found.candidates[index]
    if plan.after is not None and plan.after != current:
        try:
            plan.new_text = set_profile_text(text, plan.after)
        except LocalConfigError as exc:
            raise _fail(EXIT_INVALID_INPUT, str(exc)) from exc
    return plan


def _write_local(root: Path, exists: bool, text: str) -> None:
    path = root / LOCAL_CONFIG_PATH
    try:
        if exists:
            atomic_replace_existing(path, text.encode("utf-8"))
        else:
            outcome = atomic_publish_new(path, text)
            if outcome.cleanup_error is not None:
                print(
                    f"warning: could not remove a temporary file next to {LOCAL_CONFIG_PATH}: "
                    f"{outcome.cleanup_error}",
                    file=sys.stderr,
                )
    except OSError as exc:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"failed to write {LOCAL_CONFIG_PATH}: {exc}",
            "fix the problem, then rerun kaji init (shared files already written are kept)",
        ) from exc


# ---------------------------------------------------------------- labels


def _required(shared: _Shared) -> list[LabelSpec]:
    return required_labels(
        kind_label=shared.incident.kind_label,
        initial_status_label=shared.incident.initial_status_label,
        transient_label=shared.incident.transient_label,
    )


def _plan_label_check(
    root: Path, options: InitOptions, env: InitEnvironment, shared: _Shared, fresh: bool
) -> LabelPlan | None:
    if not (fresh or options.setup_labels):
        return None
    if shared.repo is None:
        reason = (
            "choose a git remote first"
            if fresh
            else "provider.github.repo is not set in .kaji/config.toml"
        )
        return LabelPlan(missing=None, error=reason)
    return plan_labels(env.label_client(shared.repo, root), _required(shared))


def _ask_labels(env: InitEnvironment, missing: tuple[LabelSpec, ...], repo: str) -> bool:
    print(f"These GitHub labels used by the kaji skills are missing in {repo}:")
    for spec in missing:
        print(f"  {spec.name}")
    try:
        answer = env.ask(f"Create these {len(missing)} labels in {repo} now? [y/N]: ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _apply_labels(
    root: Path,
    env: InitEnvironment,
    shared: _Shared,
    labels: LabelPlan | None,
    approve: bool,
) -> int:
    retry = "after fixing access (for example: gh auth login), run: kaji init --setup-labels"
    if labels is None:
        return EXIT_OK
    if labels.missing is None:
        print(f"labels: could not check the existing labels ({labels.error})")
        if approve:
            print(f"kaji init: labels were not created.\n  next: {retry}", file=sys.stderr)
            return EXIT_RUNTIME_ERROR
        print(f"  next: {retry}")
        return EXIT_OK
    if not labels.missing:
        print("labels: all required labels exist")
        return EXIT_OK
    names = ", ".join(spec.name for spec in labels.missing)
    if not approve:
        print(f"labels: missing (not created): {names}")
        print("  next: to create only the missing labels, run: kaji init --setup-labels")
        return EXIT_OK
    assert shared.repo is not None
    result = create_missing(env.label_client(shared.repo, root), labels.missing)
    if result.created:
        print(f"labels: created {', '.join(result.created)}")
    if result.already_present:
        print(f"labels: already present {', '.join(result.already_present)}")
    if result.failed:
        print("kaji init: some labels could not be created:", file=sys.stderr)
        for name, error in result.failed:
            print(f"  {name}: {error}", file=sys.stderr)
        print(f"  next: {retry}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    return EXIT_OK


# ---------------------------------------------------------------- writes and validation


def _write_shared_files(root: Path, bundle: Bundle, config_text: str) -> None:
    plan = plan_shared(bundle, config_text)
    try:
        report = write_shared(root, plan)
    except SharedWriteError as exc:
        print(f"kaji init: {exc}", file=sys.stderr)
        print(
            f"  written before the failure ({len(exc.written)}): "
            f"{', '.join(exc.written[:10])}{' ...' if len(exc.written) > 10 else ''}",
            file=sys.stderr,
        )
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"shared files were only partly written ({CONFIG_PATH} was not written)",
            "fix the cause, remove the untracked files kaji init wrote (see `git status`), "
            "then rerun kaji init",
        ) from exc
    for warning in report.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    try:
        ignored = is_ignored(root, LOCAL_CONFIG_PATH)
    except GitCommandError:
        ignored = False
    if not ignored:
        raise _fail(
            EXIT_RUNTIME_ERROR,
            f"{LOCAL_CONFIG_PATH} is not ignored by Git after writing .kaji/.gitignore "
            "(kaji init bug or an unusual Git setup); the personal profile was not written",
            "check `git check-ignore -v .kaji/config.local.toml`, then rerun kaji init",
        )


def _validate_installed(root: Path) -> list[str]:
    """Check every official workflow with every profile, like ``kaji validate``."""
    try:
        config = KajiConfig.discover(root)
    except (ConfigLoadError, ConfigNotFoundError) as exc:
        return [str(exc)]
    errors: list[str] = []
    workflows = sorted((root / OFFICIAL_WORKFLOW_DIR).glob("*.yaml"))
    print("validation:")
    if not workflows:
        print(f"  ✗ no official workflows in {OFFICIAL_WORKFLOW_DIR}")
        return [f"no official workflows found in {OFFICIAL_WORKFLOW_DIR}"]
    for path in workflows:
        rel = path.relative_to(root).as_posix()
        file_errors: list[str] = []
        try:
            workflow = load_workflow(path)
            for name in config.profiles:
                selection = ProfileSelection(name=name, source="config")
                try:
                    resolved = apply_profile(workflow, selection, config.profiles)
                except WorkflowValidationError as exc:
                    file_errors.extend(exc.errors)
                    continue
                result = preflight_workflow(
                    resolved, project_root=root, skill_dir=config.paths.skill_dir
                )
                file_errors.extend(prefix_profile_errors(result.errors, name))
        except (WorkflowValidationError, OSError) as exc:
            messages = exc.errors if isinstance(exc, WorkflowValidationError) else [str(exc)]
            file_errors.extend(messages)
        if file_errors:
            print(f"  ✗ {rel}")
            errors.extend(f"{rel}: {error}" for error in file_errors)
        else:
            print(f"  ✓ {rel} (profiles: {', '.join(config.profiles)})")
    return errors


# ---------------------------------------------------------------- output


def _print_profile(local: _LocalPlan) -> None:
    for warning in local.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if local.after is None:
        options = ", ".join(local.candidates) or "(none: no agent CLI found on PATH)"
        print(f"profile: not chosen yet (candidates: {options})")
    elif local.new_text is None:
        print(f"profile: {local.after} (kept in {LOCAL_CONFIG_PATH})")
    elif local.before is None:
        print(f"profile: {local.after} (written to {LOCAL_CONFIG_PATH})")
    else:
        print(f"profile: {local.before} -> {local.after} (changed in {LOCAL_CONFIG_PATH})")


def _print_provider(shared: _Shared) -> None:
    if shared.remote is not None and shared.branch is not None:
        print(
            f"provider.github: repo={shared.remote.repo} default_branch={shared.branch} "
            f"git_remote={shared.remote.name}"
        )


def _print_label_target(shared: _Shared, indent: str) -> None:
    if shared.repo is not None:
        print(f"{indent}labels repository: {shared.repo} (provider.github.repo of {CONFIG_PATH})")
    if shared.overlay_repo is not None and (
        shared.repo is None or shared.overlay_repo.casefold() != shared.repo.casefold()
    ):
        print(
            f"warning: {LOCAL_CONFIG_PATH} sets provider.github.repo = {shared.overlay_repo}; "
            "kaji init does not check or create labels there",
            file=sys.stderr,
        )


def _print_summary(fresh: bool, state: RepoState, shared: _Shared, local: _LocalPlan) -> None:
    if fresh:
        print(f"kaji init: installed the shared files ({len(state.reports)} paths)")
        _print_provider(shared)
    else:
        kept = sum(1 for r in state.reports if r.status in (PathStatus.SAME, PathStatus.DIFFERENT))
        print(f"kaji init: kaji is already adopted here; kept the shared files ({kept} paths)")
    _print_profile(local)


def _print_next_steps(fresh: bool) -> None:
    if fresh:
        print("next steps:")
        print(
            "  1. Commit and push the shared files before the first run "
            "(kaji never commits or pushes):"
        )
        print(f"       {_SHARED_ADD}")
        print('       git commit -m "chore: adopt kaji" && git push')
        print("  2. Teammates run `kaji init` after cloning to choose their own profile.")
    else:
        print("next: run a workflow, for example: kaji run .kaji/wf/official/dev.yaml <issue>")


def _print_dry_run(
    fresh: bool,
    state: RepoState,
    shared: _Shared,
    local: _LocalPlan,
    labels: LabelPlan | None,
    bundle: Bundle | None,
) -> None:
    print("kaji init --dry-run: nothing is written, created, or asked")
    print("local changes:")
    if fresh:
        assert bundle is not None
        files = len(bundle.files())
        print(
            f"  create {files} bundled files, {len(bundle.skills)} links under .agents/skills/, "
            f".kaji/.gitignore, .kaji-artifacts/.gitignore, {MANIFEST_PATH}, {CONFIG_PATH}"
        )
        if shared.remote is None:
            options = ", ".join(f"{c.name} -> {c.repo}" for c in shared.remote_candidates)
            print(f"  provider.github: not chosen yet (remotes: {options}; use --remote <name>)")
        else:
            print("  ", end="")
            _print_provider(shared)
    else:
        print("  shared files: kept as they are (kaji is already adopted here)")
    print("  ", end="")
    _print_profile(local)
    print("GitHub changes:")
    if labels is not None:
        _print_label_target(shared, "  ")
    if labels is None:
        print("  labels: not checked (pass --setup-labels to check and create missing labels)")
    elif labels.missing is None:
        print(f"  labels: cannot check the existing labels ({labels.error})")
    elif not labels.missing:
        print("  labels: none (all required labels exist)")
    else:
        names = ", ".join(spec.name for spec in labels.missing)
        print(f"  labels to create after approval: {names}")

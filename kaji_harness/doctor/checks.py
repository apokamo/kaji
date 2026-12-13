"""``kaji doctor`` の診断項目（Issue #671）。

すべて読み取りだけ。ファイル・GitHub・gh の資格情報を変えず、agent CLI を起動しない。
表示する文言は構造化した値（パス・クラス名・件数・プロファイル名・``owner/repo``）だけで組み立て、
例外のメッセージや子プロセスの出力を入れない。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path

from kaji_harness.agents import AGENT_CAPABILITIES
from kaji_harness.config import KajiConfig
from kaji_harness.errors import (
    ConfigLoadError,
    ConfigNotFoundError,
    SecurityError,
    SkillFrontmatterError,
    SkillNotFound,
    WorkflowValidationError,
)
from kaji_harness.models import Step, Workflow
from kaji_harness.preflight import preflight_workflow
from kaji_harness.profiles import (
    ProfileSelection,
    apply_profile,
    select_profile,
    uses_tiers,
)
from kaji_harness.providers.github import GH_VERSION_RE, MIN_GH_VERSION
from kaji_harness.repo_init.labels import missing_labels, required_labels
from kaji_harness.repo_init.manifest import MANIFEST_PATH, ManifestError, parse_manifest
from kaji_harness.repo_init.remotes import parse_github_remote_url
from kaji_harness.skill import load_skill_metadata
from kaji_harness.workflow import load_workflow

from .model import CheckResult, Status
from .redact import class_name, relative_path, summarize
from .runner import Check, DoctorContext

CONFIG_PATH = ".kaji/config.toml"
LOCAL_CONFIG_PATH = ".kaji/config.local.toml"
OFFICIAL_WORKFLOW_DIR = ".kaji/wf/official"
DEFAULT_SKILL_DIR = ".claude/skills"
GITHUB_HOST = "github.com"
ADOPTING_GUIDE = "docs/guides/adopting-kaji.md"

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
#: 表示してよい kaji の版（PEP 440 の公開版の形だけ。ローカル版 ``+...`` など任意の文字列は表示しない）。
_VERSION_RE = re.compile(r"^\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?$")
_MAX_LISTED = 5


def _version_text(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


MIN_GH_VERSION_TEXT = _version_text(MIN_GH_VERSION)


def _listed(items: Sequence[str]) -> str:
    """先頭 ``_MAX_LISTED`` 件を並べ、残りは件数で示す。"""
    shown = ", ".join(items[:_MAX_LISTED])
    rest = len(items) - _MAX_LISTED
    return f"{shown} (+{rest} more)" if rest > 0 else shown


def _ok(check_id: str, reason: str) -> CheckResult:
    return CheckResult(check_id, Status.OK, reason)


def _warn(check_id: str, reason: str, *next_steps: str) -> CheckResult:
    return CheckResult(check_id, Status.WARN, reason, next_steps)


def _ng(check_id: str, reason: str, *next_steps: str) -> CheckResult:
    return CheckResult(check_id, Status.NG, reason, next_steps)


def _same_repo(left: str | None, right: str | None) -> bool:
    return left is not None and right is not None and left.casefold() == right.casefold()


def _valid_repo(repo: str | None) -> bool:
    """``owner/repo`` の形か。形が違う値（資格情報入りの URL など）は表示も送信もしない。"""
    return repo is not None and _REPO_RE.match(repo) is not None


def _shared_repo_text(shared_repo: str | None) -> str:
    """共有 repo の表示。未設定・``owner/repo`` でない値は値そのものを出さない。"""
    if shared_repo is None:
        return "(not set)"
    return shared_repo if _valid_repo(shared_repo) else "(not owner/repo)"


# ---- git -----------------------------------------------------------------------------------


def check_git(ctx: DoctorContext) -> CheckResult:
    """``git`` が PATH にあり、カレントが repo の中か。"""
    if ctx.which("git") is None:
        return _ng("git", "git is not found on PATH", "install Git, then run kaji doctor again")
    result = ctx.git(["rev-parse", "--show-toplevel"], cwd=ctx.cwd)
    if not result.ran:
        return _ng("git", "could not run git rev-parse (timed out or failed to start)")
    if not result.ok or not result.stdout.strip():
        return _ng(
            "git",
            "the current directory is not inside a Git repository",
            "cd into the repository you use kaji in, then run kaji doctor again",
        )
    ctx.root = Path(result.stdout.strip())
    return _ok("git", f"Git repository at {ctx.root}")


# ---- config --------------------------------------------------------------------------------


def _shared_repo(config_path: Path) -> str | None:
    """``config.toml`` だけの ``provider.github.repo``（読めない・未設定なら ``None``）。"""
    try:
        with open(config_path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    provider = data.get("provider")
    github = provider.get("github") if isinstance(provider, dict) else None
    repo = github.get("repo") if isinstance(github, dict) else None
    return repo if isinstance(repo, str) and repo else None


def _overlay_problems(ctx: DoctorContext, root: Path) -> tuple[list[str], list[str], list[str]]:
    """``config.local.toml`` の WARN と NG（理由）と次の操作を返す。"""
    warnings: list[str] = []
    errors: list[str] = []
    next_steps: list[str] = []
    overlay = root / LOCAL_CONFIG_PATH
    try:
        mode = os.lstat(overlay).st_mode
    except FileNotFoundError:
        return warnings, errors, next_steps
    except OSError as exc:
        errors.append(f"{LOCAL_CONFIG_PATH}: {class_name(exc)}")
        return warnings, errors, next_steps
    if stat.S_ISLNK(mode) and not os.path.exists(overlay):
        warnings.append(
            f"{LOCAL_CONFIG_PATH} is a broken link; your local overlay (profile, repo) is ignored"
        )
        next_steps.append(
            f"point {LOCAL_CONFIG_PATH} at an existing file or remove it, "
            "then set your profile with kaji init --profile <name>"
        )
    tracked = ctx.git(["ls-files", "--error-unmatch", "--", LOCAL_CONFIG_PATH], cwd=root)
    ignored = ctx.git(["check-ignore", "-q", "--", LOCAL_CONFIG_PATH], cwd=root)
    if not tracked.ran or not ignored.ran:
        errors.append(f"could not check whether {LOCAL_CONFIG_PATH} is tracked (git timed out)")
        return warnings, errors, next_steps
    if tracked.ok:
        warnings.append(f"{LOCAL_CONFIG_PATH} is tracked by Git; personal settings may be shared")
        next_steps.append(f"git rm --cached {LOCAL_CONFIG_PATH} and commit")
    elif ignored.returncode == 1:
        warnings.append(f"{LOCAL_CONFIG_PATH} is not ignored by Git; it may be committed")
        next_steps.append(f"add {LOCAL_CONFIG_PATH} to .kaji/.gitignore")
    return warnings, errors, next_steps


def check_config(ctx: DoctorContext) -> CheckResult:
    """``.kaji/config.toml``（+ overlay）を run と同じ読み込みで読めるか。"""
    root = ctx.require_root()
    config_path = root / CONFIG_PATH
    if not config_path.is_file():
        if (root / OFFICIAL_WORKFLOW_DIR).is_dir():
            return _ng(
                "config",
                f"{CONFIG_PATH} not found",
                f"restore it from Git (git checkout -- {CONFIG_PATH}) or run kaji init",
            )
        return _ng("config", "kaji is not installed in this repository", "kaji init")
    warnings, errors, next_steps = _overlay_problems(ctx, root)
    try:
        config = KajiConfig.discover(start_dir=root)
    except ConfigLoadError as exc:
        errors.insert(0, summarize(exc, path=exc.path, root=root))
        next_steps[:0] = [
            "open the file above and fix it",
            f"kaji validate {OFFICIAL_WORKFLOW_DIR}/dev.yaml (shows the details on your terminal)",
        ]
    except ConfigNotFoundError:
        errors.insert(0, f"{CONFIG_PATH} not found")
        next_steps.insert(0, "kaji init")
    except OSError as exc:
        errors.insert(0, summarize(exc, path=exc.filename, root=root))
        next_steps.insert(0, "check the file permissions, then run kaji doctor again")
    else:
        ctx.config = config
        ctx.shared_repo = _shared_repo(config_path)
    if errors:
        return _ng("config", "; ".join(errors), *next_steps)
    if warnings:
        return _warn("config", "; ".join(warnings), *next_steps)
    return _ok("config", f"{CONFIG_PATH} is valid")


# ---- remote --------------------------------------------------------------------------------


def _effective_repo(config: KajiConfig) -> str | None:
    if config.provider is None or not config.provider.github.repo:
        return None
    return config.provider.github.repo


_SET_REPO = 'set [provider.github] repo = "<owner>/<repo>" in .kaji/config.toml'
_REPO_NOT_OWNER_REPO = "provider.github.repo is not owner/repo"


def _remote_repo(ctx: DoctorContext, root: Path, remote: str) -> str | None:
    """remote が GitHub を指していれば ``owner/repo``（読めなければ ``None``）。"""
    result = ctx.git(["remote", "get-url", remote], cwd=root)
    if not result.ok:
        return None
    return parse_github_remote_url(result.stdout.strip())


def check_remote(ctx: DoctorContext) -> CheckResult:
    """実効設定の remote が GitHub を指し、``provider.github.repo`` と一致するか。"""
    root = ctx.require_root()
    config = ctx.require_config()
    repo = _effective_repo(config)
    if repo is None or config.provider is None:
        return _ng("remote", "provider.github.repo is not set", _SET_REPO)
    remote = config.provider.github.git_remote
    if not _valid_repo(repo):
        remote_repo = _remote_repo(ctx, root, remote)
        fix = f'set [provider.github] repo = "{remote_repo}" in .kaji/config.toml'
        return _ng("remote", _REPO_NOT_OWNER_REPO, fix if remote_repo else _SET_REPO)
    result = ctx.git(["remote", "get-url", remote], cwd=root)
    if not result.ran:
        return _ng("remote", f"could not read git remote {remote} (git timed out)")
    if not result.ok:
        return _ng(
            "remote",
            f"git remote {remote} does not exist",
            f"git remote add {remote} https://github.com/{repo}.git "
            "(or set [provider.github] git_remote)",
        )
    remote_repo = parse_github_remote_url(result.stdout.strip())
    if remote_repo is None:
        return _ng(
            "remote",
            f"git remote {remote} does not point to a GitHub repository",
            f"point {remote} at the GitHub repository (git remote set-url {remote} ...)",
        )
    if not _same_repo(repo, remote_repo):
        return _ng(
            "remote",
            f"provider.github.repo ({repo}) does not match git remote {remote} ({remote_repo})",
            f'set [provider.github] repo = "{remote_repo}" in .kaji/config.toml',
        )
    if not _same_repo(repo, ctx.shared_repo):
        shared = _shared_repo_text(ctx.shared_repo)
        return _warn(
            "remote",
            f"the effective repo {repo} (from {LOCAL_CONFIG_PATH}) differs from the shared repo "
            f"{shared} in {CONFIG_PATH}",
            f"remove the repo key from [provider.github] in {LOCAL_CONFIG_PATH} "
            "to use the shared repo (kaji init --setup-labels works on the shared repo only)",
        )
    return _ok("remote", f"git remote {remote} points to {remote_repo}")


# ---- gh ------------------------------------------------------------------------------------


def parse_gh_version(stdout: str) -> tuple[int, int, int] | None:
    """``gh --version`` の 1 行目から版を取り出す。解析できなければ ``None``。"""
    lines = stdout.strip().splitlines()
    match = GH_VERSION_RE.match(lines[0]) if lines else None
    if match is None:
        return None
    major, minor, patch = (int(group) for group in match.groups())
    return (major, minor, patch)


_INSTALL_GH = f"install gh {MIN_GH_VERSION_TEXT} or newer (https://github.com/cli/cli#installation)"


def check_gh(ctx: DoctorContext) -> CheckResult:
    """``gh`` が PATH にあり、最低版以上か。"""
    if ctx.which("gh") is None:
        return _ng("gh", "gh is not found on PATH", _INSTALL_GH)
    result = ctx.gh(["--version"], cwd=ctx.root or ctx.cwd)
    if not result.ran:
        return _ng("gh", "could not run gh --version (timed out or failed to start)", _INSTALL_GH)
    if not result.ok:
        return _ng("gh", f"gh --version exited with {result.returncode}", _INSTALL_GH)
    version = parse_gh_version(result.stdout)
    if version is None:
        return _warn(
            "gh",
            f"could not read the gh version; kaji needs gh {MIN_GH_VERSION_TEXT} or newer",
            "check gh --version yourself",
        )
    if version < MIN_GH_VERSION:
        return _ng(
            "gh",
            f"gh {_version_text(version)} is older than {MIN_GH_VERSION_TEXT}",
            f"upgrade gh to {MIN_GH_VERSION_TEXT} or newer",
        )
    return _ok("gh", f"gh {_version_text(version)}")


def _checkable_repo(check_id: str, config: KajiConfig) -> tuple[str | None, CheckResult | None]:
    repo = _effective_repo(config)
    if repo is None:
        return None, _ng(check_id, "cannot check: provider.github.repo is not set", _SET_REPO)
    if not _valid_repo(repo):
        return None, _ng(check_id, f"cannot check: {_REPO_NOT_OWNER_REPO}", _SET_REPO)
    return repo, None


def check_gh_auth(ctx: DoctorContext) -> CheckResult:
    """保存済みトークンを更新なしで読み出し、そのトークンで repo を読めるか。

    ``gh auth status`` と保存済み資格情報での ``gh api`` は、更新可能なトークンを更新し得るので
    使わない。``auth token``（使えれば ``--no-refresh``）で読み出したトークンを ``GH_TOKEN`` で渡す。
    """
    root = ctx.require_root()
    repo, problem = _checkable_repo("gh-auth", ctx.require_config())
    if problem is not None or repo is None:
        return problem or _ng("gh-auth", "cannot check")
    help_result = ctx.gh(["auth", "token", "--help"], cwd=root)
    if not help_result.ran:
        return _ng("gh-auth", "could not run gh auth token --help (timed out or failed to start)")
    if not help_result.ok:
        # フラグを調べられなかっただけで「--no-refresh の無い旧版」とは断定できない。
        # 更新し得る呼び出しを避けるため、トークンの読み出しにも API にも進まない。
        return _ng(
            "gh-auth",
            f"gh auth token --help exited with {help_result.returncode}; "
            "cannot tell whether reading the token avoids a refresh",
            "check gh auth token --help yourself (kaji doctor does not read the token without it)",
        )
    token_args = ["auth", "token", "--hostname", GITHUB_HOST]
    if "--no-refresh" in help_result.stdout:
        token_args.append("--no-refresh")
    token_result = ctx.gh(token_args, cwd=root)
    token = token_result.stdout.strip()
    if not token_result.ran:
        return _ng("gh-auth", "reading the gh token timed out", "gh auth login")
    if not token_result.ok or not token:
        return _ng("gh-auth", f"gh is not logged in to {GITHUB_HOST}", "gh auth login")
    api = ctx.gh(
        ["api", "--method", "GET", "--hostname", GITHUB_HOST, f"repos/{repo}"],
        cwd=root,
        token=token,
    )
    if not api.ok:
        what = "timed out" if api.timed_out else "failed"
        return _ng(
            "gh-auth",
            f"reading {repo} with the gh token {what} "
            "(expired token, no access, or network failure)",
            "if the token expired: gh auth refresh (run it yourself; kaji doctor does not refresh)",
            "if you are not logged in: gh auth login",
            f"check your access to {repo} and the network",
        )
    ctx.gh_token = token
    return _ok("gh-auth", f"gh is authenticated and can read {repo}")


# ---- labels --------------------------------------------------------------------------------


def parse_label_pages(stdout: str) -> list[str] | None:
    """``gh api --paginate --slurp`` の出力からラベル名を返す。形が違えば ``None``。"""
    try:
        pages = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(pages, list):
        return None
    names: list[str] = []
    for page in pages:
        if not isinstance(page, list):
            return None
        for item in page:
            name = item.get("name") if isinstance(item, dict) else None
            if not isinstance(name, str) or not name:
                return None
            names.append(name)
    return names


def check_labels(ctx: DoctorContext) -> CheckResult:
    """必要ラベルがすべて実効 repo にあるか。全件を取れなければ不足を断定しない。"""
    root = ctx.require_root()
    config = ctx.require_config()
    repo, problem = _checkable_repo("labels", config)
    if problem is not None or repo is None:
        return problem or _ng("labels", "cannot check")
    result = ctx.gh(
        [
            "api",
            "--method",
            "GET",
            "--hostname",
            GITHUB_HOST,
            "--paginate",
            "--slurp",
            f"repos/{repo}/labels?per_page=100",
        ],
        cwd=root,
        token=ctx.gh_token,
    )
    names = parse_label_pages(result.stdout) if result.ok else None
    if names is None:
        what = "timed out" if result.timed_out else "failed"
        return _ng(
            "labels",
            f"listing all labels of {repo} {what}; missing labels are not determined",
            "check gh-auth and the network, then run kaji doctor again",
        )
    required = required_labels(
        kind_label=config.incident.kind_label,
        initial_status_label=config.incident.initial_status_label,
        transient_label=config.incident.transient_label,
    )
    missing = [spec.name for spec in missing_labels(required, names)]
    if not missing:
        return _ok("labels", f"all {len(required)} required labels exist in {repo}")
    reason = f"{len(missing)} required labels are missing in {repo}: {', '.join(missing)}"
    if _same_repo(repo, ctx.shared_repo):
        return _ng("labels", reason, "kaji init --setup-labels")
    shared = _shared_repo_text(ctx.shared_repo)
    return _ng(
        "labels",
        f"{reason} (effective repo {repo} from {LOCAL_CONFIG_PATH}; shared repo {shared})",
        f"remove the repo key from [provider.github] in {LOCAL_CONFIG_PATH} to use the shared "
        "repo, then run kaji init --setup-labels",
        f"to keep using {repo}, create these labels there yourself: {', '.join(missing)}",
    )


# ---- workflows -----------------------------------------------------------------------------


def official_workflow_paths(root: Path) -> list[Path]:
    """``.kaji/wf/official/*.yaml``（名前の順）。"""
    directory = root / OFFICIAL_WORKFLOW_DIR
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.glob("*.yaml") if path.is_file())


def load_official_workflows(ctx: DoctorContext) -> dict[str, Workflow]:
    """読み込めた公式 workflow（repo 相対パス → 定義）。結果は ``ctx`` に保存する。"""
    if ctx.workflows is not None:
        return ctx.workflows
    root = ctx.require_root()
    loaded: dict[str, Workflow] = {}
    for path in official_workflow_paths(root):
        try:
            loaded[relative_path(path, root)] = load_workflow(path)
        except (WorkflowValidationError, OSError, ValueError):
            continue
    ctx.workflows = loaded
    return loaded


def _selections(config: KajiConfig, workflow: Workflow) -> list[ProfileSelection]:
    """``kaji validate``（``--profile`` なし）と同じく、全プロファイルまたは選択中の 1 つ。"""
    current = select_profile(
        None, config.execution.profile, config.execution.profile_source, config.profiles
    )
    if not config.profiles or not uses_tiers(workflow):
        return [current]
    return [ProfileSelection(name=name, source="config") for name in config.profiles]


def _validate_one(workflow: Workflow, config: KajiConfig, root: Path) -> tuple[dict[str, int], int]:
    """プロファイルごとのエラー件数と警告件数を返す（文言は返さない）。"""
    errors: dict[str, int] = {}
    warnings = 0
    try:
        selections = _selections(config, workflow)
    except WorkflowValidationError as exc:
        return {config.execution.profile or "(none)": len(exc.errors)}, 0
    for selection in selections:
        name = selection.name or "(none)"
        try:
            resolved = apply_profile(workflow, selection, config.profiles)
        except WorkflowValidationError as exc:
            errors[name] = errors.get(name, 0) + len(exc.errors)
            continue
        result = preflight_workflow(resolved, project_root=root, skill_dir=config.paths.skill_dir)
        if result.errors:
            errors[name] = errors.get(name, 0) + len(result.errors)
        warnings += len(result.warnings)
    return errors, warnings


def check_workflows(ctx: DoctorContext) -> CheckResult:
    """公式 workflow が全プロファイルで ``kaji validate`` と同じ検証を通るか。"""
    root = ctx.require_root()
    config = ctx.require_config()
    paths = official_workflow_paths(root)
    if not paths:
        return _ng("workflows", f"no official workflows in {OFFICIAL_WORKFLOW_DIR}", "kaji init")
    loaded = load_official_workflows(ctx)
    failures: list[str] = []
    failed_paths: list[str] = []
    warned_paths: list[str] = []
    profiles: set[str] = set()
    for path in paths:
        rel = relative_path(path, root)
        workflow = loaded.get(rel)
        if workflow is None:
            failures.append(f"{rel} (cannot be loaded)")
            failed_paths.append(rel)
            continue
        errors, warnings = _validate_one(workflow, config, root)
        profiles.update(name for name in config.profiles if uses_tiers(workflow))
        if errors:
            counts = ", ".join(f"profile {name}: {count}" for name, count in errors.items())
            failures.append(f"{rel} ({counts} errors)")
            failed_paths.append(rel)
        elif warnings:
            warned_paths.append(f"{rel} ({warnings} warnings)")
    if failures:
        return _ng(
            "workflows",
            "validation errors in " + "; ".join(failures),
            *(f"kaji validate {rel}" for rel in failed_paths),
        )
    if warned_paths:
        return _warn(
            "workflows",
            "validation warnings in " + "; ".join(warned_paths),
            *(f"kaji validate {entry.split(' ', 1)[0]}" for entry in warned_paths),
        )
    checked = ", ".join(sorted(profiles)) or "(no tiers)"
    return _ok("workflows", f"{len(paths)} official workflows are valid (profiles: {checked})")


# ---- manifest ------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_manifest(ctx: DoctorContext) -> CheckResult:
    """``.kaji/manifest.json`` の記録と配置が一致するか。manifest が無ければ比較しない。"""
    root = ctx.require_root()
    path = root / MANIFEST_PATH
    if not os.path.lexists(path):
        return _ok("manifest", f"no {MANIFEST_PATH} (starter or manual setup; nothing to compare)")
    restore = f"restore it from Git (git checkout -- {MANIFEST_PATH})"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return _ng("manifest", f"{MANIFEST_PATH}: {class_name(exc)}", restore)
    try:
        manifest = parse_manifest(text)
    except ManifestError as exc:
        return _ng("manifest", summarize(exc, path=path, root=root), restore)
    missing: list[str] = []
    edited: list[str] = []
    for entry in manifest.files:
        target = root / entry.path
        if target.is_symlink() or not target.is_file():
            missing.append(entry.path)
        elif _sha256(target) != entry.sha256:
            edited.append(entry.path)
    for link in manifest.links:
        target = root / link.path
        if not target.is_symlink():
            missing.append(link.path)
        elif os.readlink(target) != link.target:
            edited.append(link.path)
    if missing:
        return _ng(
            "manifest",
            f"{len(missing)} recorded paths are missing or of another kind: {_listed(missing)}",
            "restore them from Git (git checkout -- <path>)",
        )
    notes: list[str] = []
    next_steps: list[str] = []
    if edited:
        notes.append(f"{len(edited)} files differ from the record: {_listed(edited)}")
        next_steps.append("keep intended edits; otherwise git checkout -- <path>")
    if manifest.kaji_version != ctx.running_version:
        recorded = manifest.kaji_version
        recorded_text = (
            f"kaji {recorded}" if _VERSION_RE.match(recorded) else "another kaji version"
        )
        notes.append(
            f"the manifest records {recorded_text} but kaji {ctx.running_version} is running"
        )
        next_steps.append(f"see {ADOPTING_GUIDE} for distributed files from another version")
    if notes:
        return _warn("manifest", "; ".join(notes), *next_steps)
    return _ok(
        "manifest",
        f"{len(manifest.files)} files and {len(manifest.links)} links match {MANIFEST_PATH}",
    )


# ---- agents --------------------------------------------------------------------------------


def _binary(agent: str) -> str:
    capability = AGENT_CAPABILITIES.get(agent)
    return capability.binary if capability is not None else agent


def _usable_profiles(ctx: DoctorContext, config: KajiConfig) -> list[str]:
    usable = []
    for name, profile in config.profiles.items():
        binaries = {_binary(binding.agent) for binding in profile.tiers.values()}
        if all(ctx.which(binary) is not None for binary in binaries):
            usable.append(name)
    return usable


def _profile_hint(ctx: DoctorContext, config: KajiConfig) -> str:
    usable = _usable_profiles(ctx, config)
    if usable:
        return f"or choose a profile whose CLIs are installed: kaji init --profile {usable[0]}"
    return "or choose another profile: kaji init --profile <name>"


def _runs_agent(step: Step, root: Path, skill_dir: str) -> bool:
    """step が agent CLI を起動するか（``runner._dispatch_kind`` が ``agent`` を選ぶか）。

    ``exec`` の step と ``exec_script`` を宣言した skill の step は、``agent`` や tier の
    束縛が残っていても Python 側で実行され agent を起動しない。skill を読めない場合は
    ``workflows`` の検査が報告するので、ここでは agent を要求する側に倒す。
    """
    if not step.agent or step.exec is not None:
        return False
    if step.skill is None:
        return True
    try:
        metadata = load_skill_metadata(step.skill, root, skill_dir)
    except (SkillNotFound, SecurityError, SkillFrontmatterError, OSError, UnicodeDecodeError):
        return True
    return metadata.exec_script is None


def selected_agents(
    workflows: Iterable[Workflow],
    selection: ProfileSelection,
    config: KajiConfig,
    root: Path,
) -> set[str]:
    """選択中のプロファイルで解決した各 step のうち、agent CLI を起動するものの ``agent``。

    tier を使わない明示の ``agent`` も含む。``exec`` / ``exec_script`` で実行される step は
    ``agent`` が残っていても起動されないので含めない。

    Raises:
        WorkflowValidationError: 選択中のプロファイルで解決できない workflow がある。
    """
    agents: set[str] = set()
    for workflow in workflows:
        resolved = apply_profile(workflow, selection, config.profiles)
        agents.update(
            step.agent
            for step in resolved.steps
            if step.agent and _runs_agent(step, root, config.paths.skill_dir)
        )
    return agents


def check_agents(ctx: DoctorContext) -> CheckResult:
    """選択中のプロファイルが使う agent CLI が PATH にあるか（未選択のものは要求しない）。"""
    config = ctx.require_config()
    try:
        selection = select_profile(
            None, config.execution.profile, config.execution.profile_source, config.profiles
        )
    except WorkflowValidationError:
        candidates = ", ".join(config.profiles) or "<name>"
        return _ng(
            "agents",
            f"the selected profile {config.execution.profile} is not defined",
            f"kaji init --profile <{candidates}>",
        )
    workflows = load_official_workflows(ctx)
    if not workflows:
        return _ng("agents", "cannot check: no official workflow could be loaded", "fix workflows")
    profile = selection.name or "(none)"
    try:
        agents = selected_agents(workflows.values(), selection, config, ctx.require_root())
    except WorkflowValidationError:
        return _ng(
            "agents",
            f"cannot resolve the official workflows with profile {profile}",
            *(f"kaji validate {rel}" for rel in workflows),
        )
    binaries = sorted({_binary(agent) for agent in agents})
    missing = [binary for binary in binaries if ctx.which(binary) is None]
    if missing:
        return _ng(
            "agents",
            f"profile {profile} needs {', '.join(missing)}, which is not on PATH",
            f"install {', '.join(missing)}",
            _profile_hint(ctx, config),
        )
    found = ", ".join(binaries) or "no agent CLI"
    return _ok("agents", f"profile {profile}: {found} found on PATH")


# ---- uncommitted ---------------------------------------------------------------------------


def shared_paths(ctx: DoctorContext) -> list[str]:
    """共有ファイル（Git で共有すべき kaji の資材）のパス指定。"""
    skill_dir = ctx.config.paths.skill_dir if ctx.config is not None else DEFAULT_SKILL_DIR
    return [
        CONFIG_PATH,
        MANIFEST_PATH,
        ".kaji/.gitignore",
        ".kaji-artifacts/.gitignore",
        ".kaji/wf/",
        skill_dir.rstrip("/") + "/",
        ".claude/agents/",
        ".agents/skills/",
    ]


def _porcelain_paths(stdout: str) -> list[str]:
    """``status --porcelain=v1 -z`` の出力からパスを取り出す。"""
    entries = stdout.split("\0")
    paths: list[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":
            index += 1
    return paths


def check_uncommitted(ctx: DoctorContext) -> CheckResult:
    """共有ファイルに未追跡・未 commit の変更が無いか。"""
    root = ctx.require_root()
    paths = shared_paths(ctx)
    # 利用者の ``status.showUntrackedFiles`` に左右されず、未追跡のファイルを 1 件ずつ列挙させる。
    result = ctx.git(
        [
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
            "-z",
            "--",
            *paths,
        ],
        cwd=root,
    )
    if not result.ok:
        return _ng("uncommitted", "could not run git status (failed or timed out)")
    changed = _porcelain_paths(result.stdout)
    if not changed:
        return _ok("uncommitted", "the shared kaji files are committed")
    return _warn(
        "uncommitted",
        f"{len(changed)} shared kaji files are not committed: {_listed(changed)}",
        "git add " + " ".join(path for path in paths if os.path.lexists(root / path)),
        'git commit -m "chore: adopt kaji" (and push before the first run)',
    )


# ---- agents-md -----------------------------------------------------------------------------


def check_agents_md(ctx: DoctorContext) -> CheckResult:
    """repo の root に ``AGENTS.md`` があるか。"""
    root = ctx.require_root()
    if (root / "AGENTS.md").is_file():
        return _ok("agents-md", "AGENTS.md found")
    fallback = " (skills use CLAUDE.md until then)" if (root / "CLAUDE.md").is_file() else ""
    return _warn(
        "agents-md",
        f"AGENTS.md not found{fallback}",
        "run the kaji-onboard skill (/kaji-onboard) to propose develop / test / commit / worktree "
        f"procedures from your existing files (see {ADOPTING_GUIDE})",
    )


#: 固定の実行順と依存関係（設計書の項目表）。
CHECKS: tuple[Check, ...] = (
    Check("git", (), check_git),
    Check("config", ("git",), check_config),
    Check("remote", ("git", "config"), check_remote),
    Check("gh", (), check_gh),
    Check("gh-auth", ("gh", "config"), check_gh_auth),
    Check("labels", ("config", "gh-auth"), check_labels),
    Check("workflows", ("config",), check_workflows),
    Check("manifest", ("git",), check_manifest),
    Check("agents", ("config",), check_agents),
    Check("uncommitted", ("git",), check_uncommitted),
    Check("agents-md", ("git",), check_agents_md),
)

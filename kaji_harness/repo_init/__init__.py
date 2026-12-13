"""``kaji init``: 既存 GitHub repo への公式資材・設定・ラベルの導入（Issue #584）。

純粋なロジックとファイル操作だけを持つ。引数処理・対話・表示・終了コードは
``kaji_harness.commands.init`` が持つ。同梱資材（``kaji_harness.distribution``）を import してよいのは
この package だけで、この package を import してよいのは ``kaji_harness.commands.init`` と
``kaji_harness.doctor``（Issue #671。外部呼び出しも同梱資材も持たない ``labels`` / ``manifest`` /
``remotes`` だけを使い、``shared`` と ``git`` は使わない）だけ（``tests/test_layer_imports.py`` で固定）。
"""

from __future__ import annotations

from .git import GitCommandError, default_branch, is_ignored, list_remotes, toplevel
from .labels import (
    LabelClient,
    LabelCreation,
    LabelPlan,
    LabelSpec,
    create_missing,
    missing_labels,
    plan_labels,
    required_labels,
)
from .local_profile import (
    LOCAL_CONFIG_PATH,
    LocalConfig,
    LocalConfigError,
    ProfileCandidates,
    check_local_config_path,
    profile_binaries,
    profile_candidates,
    read_local_config,
    set_profile_text,
)
from .manifest import MANIFEST_PATH, ManifestError, RepoManifest, read_manifest, render_manifest
from .remotes import (
    RemoteCandidate,
    RemoteChoice,
    RemoteResolutionError,
    parse_github_remote_url,
    resolve_remote,
)
from .shared import (
    ARTIFACTS_GITIGNORE_PATH,
    KAJI_GITIGNORE_PATH,
    OFFICIAL_WORKFLOW_DIR,
    Bundle,
    SharedPlan,
    SharedWriteError,
    WriteReport,
    bundle_manifest,
    classification_inputs,
    load_installed_bundle,
    plan_shared,
    render_config,
    write_shared,
)
from .state import CONFIG_PATH, PathReport, PathStatus, RepoState, RepoStateKind, classify_repo

__all__ = [
    "ARTIFACTS_GITIGNORE_PATH",
    "Bundle",
    "CONFIG_PATH",
    "GitCommandError",
    "KAJI_GITIGNORE_PATH",
    "LOCAL_CONFIG_PATH",
    "LabelClient",
    "LabelCreation",
    "LabelPlan",
    "LabelSpec",
    "LocalConfig",
    "LocalConfigError",
    "MANIFEST_PATH",
    "ManifestError",
    "OFFICIAL_WORKFLOW_DIR",
    "PathReport",
    "PathStatus",
    "ProfileCandidates",
    "RemoteCandidate",
    "RemoteChoice",
    "RemoteResolutionError",
    "RepoManifest",
    "RepoState",
    "RepoStateKind",
    "SharedPlan",
    "SharedWriteError",
    "WriteReport",
    "bundle_manifest",
    "check_local_config_path",
    "classification_inputs",
    "classify_repo",
    "create_missing",
    "default_branch",
    "is_ignored",
    "list_remotes",
    "load_installed_bundle",
    "missing_labels",
    "parse_github_remote_url",
    "plan_labels",
    "plan_shared",
    "profile_binaries",
    "profile_candidates",
    "read_local_config",
    "read_manifest",
    "render_config",
    "render_manifest",
    "required_labels",
    "resolve_remote",
    "set_profile_text",
    "toplevel",
    "write_shared",
]

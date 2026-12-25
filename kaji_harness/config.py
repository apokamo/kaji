"""Configuration discovery and loading for kaji_harness.

Discovers .kaji/config.toml by walking up from a start directory.
The directory containing .kaji/ is the repo root.
"""

from __future__ import annotations

import logging
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from .design_dir import validate_design_dir
from .errors import ConfigLoadError, ConfigNotFoundError, ProviderTypeRemovedError
from .profiles import Profile, parse_profiles

_console = logging.getLogger("kaji.config")


class _DesignDirInput(BaseModel):
    """``[paths].design_dir`` の入力境界モデル（strict）。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    design_dir: str = ""

    @field_validator("design_dir")
    @classmethod
    def _validate_design_dir(cls, value: str) -> str:
        if value:
            validate_design_dir(value)
        return value


@dataclass(frozen=True)
class PathsConfig:
    """Path-related configuration."""

    artifacts_dir: str = ""  # Required. Empty string = not set.
    skill_dir: str = ""  # Required. Empty string = not set.
    worktree_prefix: str = ""  # Optional. Empty string = not set (→ "kaji" fallback).
    design_dir: str = ""  # Optional. Empty string = not set (→ LEGACY_DESIGN_DIR fallback).


@dataclass(frozen=True)
class ExecutionConfig:
    """Execution-related configuration.

    Issue #288: ``failure_triage`` は default 有効。triage は Issue コメントという
    可視証跡を残すだけで destructive 操作を含まないため。``auto_recover`` は child run
    起動という強い副作用を持つため default 無効（opt-in）。
    """

    default_timeout: int  # Required. No default.
    agent_runner: Literal["headless", "interactive_terminal"] = "headless"
    interactive_terminal_backend: Literal["herdr"] = "herdr"
    interactive_terminal_close_on_verdict: bool = True
    failure_triage: bool = True
    auto_recover: bool = False
    profile: str | None = None
    profile_source: Literal["config", "config.local"] | None = None
    # Issue #705: series・watch の起動先（Herdr の workspace の表示名）。起動時だけ必須。
    herdr_workspace: str | None = None
    herdr_workspace_source: Literal["config", "config.local"] | None = None


# Issue #515: config エラーと CLI usage error で共有する tmux backend 削除の案内。
TMUX_BACKEND_REMOVED = "the tmux backend was removed (deprecated in 0.23.0)"
TMUX_BACKEND_MIGRATION_DOCS = "docs/cli-guides/interactive-terminal-runner.md#migrating-from-tmux"


@dataclass(frozen=True)
class GitHubProviderConfig:
    """``[provider.github]`` セクション。"""

    repo: str = ""
    default_branch: str = "main"
    git_remote: str = "origin"


@dataclass(frozen=True)
class ProviderConfig:
    """``[provider]`` 設定（Phase 3-c で導入、optional）。

    Phase 3-c では未設定でも動作する（``get_provider`` 側で WARN + github
    fallback）。Phase 3-e で必須化される（fail-fast）。
    """

    type: Literal["github"]
    github: GitHubProviderConfig


@dataclass(frozen=True)
class IncidentConfig:
    """``[incident]`` セクション（Issue #434）。

    failure triage 第1層が incident の起票・重複検索・transient 遷移に使うラベル名と、
    incident 本文に埋め込む運用ガイドのパス。既定値の単一の正本はこの class。
    """

    kind_label: str = "kaji:incident"
    initial_status_label: str = "kaji:incident:investigating"
    transient_label: str = "kaji:incident:cause:transient"
    labels_guide_path: str = "docs/dev/incident-labels.md"


_INCIDENT_LABEL_KEYS = ("kind_label", "initial_status_label", "transient_label")


class _IncidentSection(BaseModel):
    """``[incident]`` の入力境界モデル。検証後は ``IncidentConfig`` へ詰め替える。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    kind_label: str = IncidentConfig.kind_label
    initial_status_label: str = IncidentConfig.initial_status_label
    transient_label: str = IncidentConfig.transient_label
    labels_guide_path: str = IncidentConfig.labels_guide_path

    @field_validator("kind_label", "initial_status_label", "transient_label")
    @classmethod
    def _validate_label(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty or whitespace-only")
        if value != value.strip():
            raise ValueError("must not have leading or trailing whitespace")
        if "," in value:
            raise ValueError("must not contain ','")
        if '"' in value:
            raise ValueError("must not contain '\"'")
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
            raise ValueError("must not contain control characters")
        return value

    @field_validator("labels_guide_path")
    @classmethod
    def _validate_guide_path(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty or whitespace-only")
        if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
            raise ValueError("must not contain whitespace or control characters")
        if any(ch in value for ch in "`()"):
            raise ValueError("must not contain '`', '(' or ')'")
        return value

    @model_validator(mode="after")
    def _validate_labels_distinct(self) -> _IncidentSection:
        seen: dict[str, str] = {}
        for key in _INCIDENT_LABEL_KEYS:
            folded = getattr(self, key).casefold()
            if folded in seen:
                raise ValueError(
                    f"labels must be distinct (case-insensitive): {seen[folded]} and {key} "
                    f"are both {getattr(self, key)!r}"
                )
            seen[folded] = key
        return self


@dataclass(frozen=True)
class WatchConfig:
    """``[watch]`` セクション（Issue #543 D1）。table があること自体が opt-in の宣言。

    Attributes:
        notify_command: 通知を送る argv。``None`` なら通知しない。
    """

    notify_command: tuple[str, ...] | None = None


class _WatchSection(BaseModel):
    """``[watch]`` の入力境界モデル。検証後は ``WatchConfig`` へ詰め替える。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    notify_command: list[str] | None = None

    @field_validator("notify_command")
    @classmethod
    def _validate_notify_command(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("must have at least one element")
        if any(not item.strip() for item in value):
            raise ValueError("elements must not be empty or whitespace-only")
        return value


_LANGUAGE_TAG_RE = re.compile(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*")


@dataclass(frozen=True)
class OutputConfig:
    """``[output]`` セクション（Issue #582）。

    Attributes:
        language: agent が書く成果物の言語（BCP 47 形の言語タグ）。既定は ``"en"``。
    """

    language: str = "en"


class _OutputSection(BaseModel):
    """``[output]`` の入力境界モデル。検証後は ``OutputConfig`` へ詰め替える。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    language: str = OutputConfig.language

    @field_validator("language")
    @classmethod
    def _validate_language(cls, value: str) -> str:
        if _LANGUAGE_TAG_RE.fullmatch(value) is None:
            raise ValueError(
                f"must be a BCP 47 style language tag such as 'en', 'ja' or 'pt-BR' (got {value!r})"
            )
        return value


@dataclass(frozen=True)
class KajiConfig:
    """Top-level kaji configuration.

    Attributes:
        provider_overlay_present: ``True`` if the current worktree's
            ``.kaji/config.local.toml`` overlay file exists. ``git worktree add``
            does not copy the gitignored overlay into a new worktree, so a
            feature worktree typically has this ``False``. Used by
            ``provider_overlay_divergence_warning`` to detect a silent
            provider-resolution divergence.
    """

    repo_root: Path
    paths: PathsConfig
    execution: ExecutionConfig
    provider: ProviderConfig | None = None
    provider_overlay_present: bool = False
    incident: IncidentConfig = field(default_factory=IncidentConfig)
    watch: WatchConfig | None = None
    output: OutputConfig = field(default_factory=OutputConfig)
    profiles: dict[str, Profile] = field(default_factory=dict)

    @property
    def artifacts_dir(self) -> Path:
        """Absolute path to artifacts directory."""
        expanded = Path(self.paths.artifacts_dir).expanduser()
        if expanded.is_absolute():
            return expanded
        return self.repo_root / self.paths.artifacts_dir

    @classmethod
    def discover(cls, start_dir: Path | None = None) -> KajiConfig:
        """Walk up from start_dir (or CWD) to find .kaji/config.toml."""
        current = (start_dir or Path.cwd()).resolve()
        while True:
            candidate = current / ".kaji" / "config.toml"
            if candidate.is_file():
                return cls._load(candidate)
            parent = current.parent
            if parent == current:
                raise ConfigNotFoundError(start_dir or Path.cwd())
            current = parent

    @classmethod
    def _load(cls, path: Path) -> KajiConfig:
        """Parse a .kaji/config.toml file and build KajiConfig."""
        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ConfigLoadError(path, f"invalid TOML: {e}") from e
        except UnicodeDecodeError as e:
            raise ConfigLoadError(path, f"not UTF-8 text: {e}") from e
        paths_data = data.get("paths", {})
        if not isinstance(paths_data, dict):
            raise ConfigLoadError(path, "[paths] must be a table")
        artifacts_raw = paths_data.get("artifacts_dir")
        if artifacts_raw is None or (isinstance(artifacts_raw, str) and not artifacts_raw.strip()):
            raise ConfigLoadError(path, "paths.artifacts_dir is required")
        if not isinstance(artifacts_raw, str):
            raise ConfigLoadError(
                path, f"paths.artifacts_dir must be a string, got {type(artifacts_raw).__name__}"
            )
        cls._validate_artifacts_dir(path, artifacts_raw)
        skill_dir_raw = paths_data.get("skill_dir")
        if skill_dir_raw is None:
            raise ConfigLoadError(path, "paths.skill_dir is required")
        if not isinstance(skill_dir_raw, str):
            raise ConfigLoadError(
                path, f"paths.skill_dir must be a string, got {type(skill_dir_raw).__name__}"
            )
        cls._validate_skill_dir(path, skill_dir_raw)
        wt_prefix_raw = paths_data.get("worktree_prefix", "")
        if not isinstance(wt_prefix_raw, str):
            raise ConfigLoadError(
                path,
                f"paths.worktree_prefix must be a string, got {type(wt_prefix_raw).__name__}",
            )
        cls._validate_worktree_prefix(path, wt_prefix_raw)
        repo_root = path.parent.parent
        design_dir = cls._parse_design_dir(path, paths_data, repo_root)
        paths = PathsConfig(
            **{
                **{k: v for k, v in paths_data.items() if k in PathsConfig.__dataclass_fields__},
                "design_dir": design_dir,
            }
        )

        # Read the gitignored ``config.local.toml`` overlay once and share it
        # between [execution] and [provider] parsing (both overlay top-level
        # section keys with the same merge granularity).
        local_overlay_path = path.parent / "config.local.toml"
        overlay_data, overlay_present = cls._read_overlay(local_overlay_path)

        execution = cls._parse_execution(path, data, overlay_data, local_overlay_path)

        provider = cls._parse_provider(path, data, overlay_data, local_overlay_path, repo_root)

        incident = cls._parse_incident(path, data)

        watch = cls._parse_watch(path, data, overlay_data, local_overlay_path)

        output = cls._parse_output(path, data)

        profiles = cls._parse_profiles(path, data, overlay_data, local_overlay_path)

        return cls(
            repo_root=repo_root,
            paths=paths,
            execution=execution,
            provider=provider,
            provider_overlay_present=overlay_present,
            incident=incident,
            watch=watch,
            output=output,
            profiles=profiles,
        )

    @staticmethod
    def _parse_profiles(
        path: Path,
        data: dict[str, object],
        overlay_data: dict[str, object] | None,
        local_overlay_path: Path,
    ) -> dict[str, Profile]:
        """Parse ``[profiles]`` from the tracked config only (Issue #612).

        Returns:
            Profiles keyed by name in definition order. Empty when undeclared.

        Raises:
            ConfigLoadError: If ``config.local.toml`` defines ``[profiles]`` or a
                profile is invalid (the message names the profile).
        """
        if overlay_data is not None and "profiles" in overlay_data:
            raise ConfigLoadError(
                local_overlay_path,
                "[profiles] cannot be defined in config.local.toml: define profiles in "
                '.kaji/config.toml and select one with [execution] profile = "<name>"',
            )
        try:
            return parse_profiles(data.get("profiles"))
        except ValueError as e:
            raise ConfigLoadError(path, str(e)) from e

    @staticmethod
    def _parse_design_dir(path: Path, paths_data: dict[str, object], repo_root: Path) -> str:
        """Parse the optional ``[paths].design_dir`` (tracked config only).

        キー無し / 空文字は未設定（``""``、実効値は ``LEGACY_DESIGN_DIR``）。非空値は
        strict Pydantic モデルで検証し（V1〜V6）、``ValidationError`` は
        ``ConfigLoadError`` に変換する。続いて symlink 経由の repository 外 escape と
        解決不能 path（V7）を検査する。
        """
        if "design_dir" not in paths_data:
            return ""
        try:
            model = _DesignDirInput.model_validate({"design_dir": paths_data["design_dir"]})
        except ValidationError as exc:
            details = "; ".join(f"paths.design_dir: {err['msg']}" for err in exc.errors())
            raise ConfigLoadError(path, details) from exc
        design_dir = model.design_dir
        if not design_dir:
            return ""

        # V7: 存在する最長 prefix を strict 解決する。3.13 未満は loop が RuntimeError、
        # 3.13 以降は OSError(ELOOP) になるため両方を ConfigLoadError に収束させる。
        prefix = repo_root
        for segment in design_dir.split("/"):
            candidate = prefix / segment
            if not os.path.lexists(candidate):
                break
            prefix = candidate
        if prefix == repo_root:
            return design_dir
        try:
            resolved = prefix.resolve(strict=True)
            root_resolved = repo_root.resolve(strict=True)
        except (RuntimeError, OSError) as exc:
            raise ConfigLoadError(
                path, f"paths.design_dir: cannot resolve '{prefix}': {exc}"
            ) from exc
        if not resolved.is_relative_to(root_resolved):
            raise ConfigLoadError(
                path,
                f"paths.design_dir must stay inside the repository (resolves to {resolved})",
            )
        return design_dir

    @staticmethod
    def _parse_incident(path: Path, data: dict[str, object]) -> IncidentConfig:
        """Parse the optional ``[incident]`` section (tracked config only).

        ``config.local.toml`` overlay は対象外（``[paths]`` と同じ扱い）。ラベル名は
        リポジトリ単位の規約であり、利用者ごとに変わってはならない。検証は Pydantic
        model（入力境界）で行い、``ValidationError`` は ``ConfigLoadError`` に変換する。
        """
        section = data.get("incident")
        if section is None:
            return IncidentConfig()
        if not isinstance(section, dict):
            raise ConfigLoadError(path, "[incident] must be a table")
        try:
            model = _IncidentSection.model_validate(section)
        except ValidationError as exc:
            details = "; ".join(
                f"incident.{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
                if err["loc"]
                else f"incident: {err['msg']}"
                for err in exc.errors()
            )
            raise ConfigLoadError(path, details) from exc
        return IncidentConfig(**model.model_dump())

    @staticmethod
    def _parse_output(path: Path, data: dict[str, object]) -> OutputConfig:
        """Parse the optional ``[output]`` section (tracked config only, Issue #582).

        ``config.local.toml`` の ``[output]`` は読まない（出力言語は repo のチームで決める値）。

        Raises:
            ConfigLoadError: ``output`` が table でない、または値の検証に失敗した場合。
        """
        section = data.get("output")
        if section is None:
            return OutputConfig()
        if not isinstance(section, dict):
            raise ConfigLoadError(path, "[output] must be a table")
        try:
            model = _OutputSection.model_validate(section)
        except ValidationError as e:
            details = "; ".join(
                f"output.{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
                if err["loc"]
                else f"output: {err['msg']}"
                for err in e.errors()
            )
            raise ConfigLoadError(path, details) from e
        return OutputConfig(language=model.language)

    @staticmethod
    def _parse_watch(
        path: Path,
        data: dict[str, object],
        overlay_data: dict[str, object] | None,
        local_overlay_path: Path,
    ) -> WatchConfig | None:
        """Parse the optional ``[watch]`` section (tracked config only, Issue #543 D1).

        ``config.local.toml`` の ``[watch]`` は有効にも無効にもしない（警告して無視する）。

        Returns:
            宣言されていれば ``WatchConfig``、未宣言なら ``None``。

        Raises:
            ConfigLoadError: ``watch`` が table でない、または値の検証に失敗した場合。
        """
        if overlay_data is not None and "watch" in overlay_data:
            _console.warning(
                "%s: [watch] in config.local.toml is ignored (declare it in the tracked "
                "config.toml)",
                local_overlay_path,
            )
        section = data.get("watch")
        if section is None:
            return None
        if not isinstance(section, dict):
            raise ConfigLoadError(path, "[watch] must be a table")
        try:
            model = _WatchSection.model_validate(section)
        except ValidationError as e:
            details = "; ".join(
                f"watch.{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
                if err["loc"]
                else f"watch: {err['msg']}"
                for err in e.errors()
            )
            raise ConfigLoadError(path, details) from e
        command = model.notify_command
        return WatchConfig(notify_command=tuple(command) if command is not None else None)

    @staticmethod
    def _read_overlay(local_overlay_path: Path) -> tuple[dict[str, object] | None, bool]:
        """Read ``config.local.toml`` if present.

        Returns:
            ``(overlay_data, overlay_present)``. ``overlay_data`` is the parsed
            TOML table (``None`` when the file does not exist); ``overlay_present``
            mirrors the file's existence regardless of which sections it defines.
        """
        if not local_overlay_path.is_file():
            return None, False
        try:
            with open(local_overlay_path, "rb") as f:
                overlay = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ConfigLoadError(local_overlay_path, f"invalid TOML: {e}") from e
        except UnicodeDecodeError as e:
            raise ConfigLoadError(local_overlay_path, f"not UTF-8 text: {e}") from e
        return overlay, True

    @classmethod
    def _parse_execution(
        cls,
        path: Path,
        data: dict[str, object],
        overlay_data: dict[str, object] | None,
        local_overlay_path: Path,
    ) -> ExecutionConfig:
        """Parse ``[execution]`` (tracked) overlaid with ``config.local.toml``.

        Merge granularity is per-key inside the ``[execution]`` table: a key set
        in the overlay's ``[execution]`` overrides the same key in the tracked
        ``[execution]`` (same precedence as the ``[provider]`` overlay). The
        merged result is then validated.
        """
        execution_data = data.get("execution")
        if execution_data is None or not isinstance(execution_data, dict):
            raise ConfigLoadError(path, "[execution] section is required")

        overlay_execution: dict[str, object] | None = None
        if overlay_data is not None:
            oe = overlay_data.get("execution")
            if oe is not None:
                if not isinstance(oe, dict):
                    raise ConfigLoadError(local_overlay_path, "[execution] must be a table")
                overlay_execution = oe

        merged: dict[str, object] = dict(execution_data)
        if overlay_execution is not None:
            merged.update(overlay_execution)

        def source(key: str) -> Path:
            # Point validation errors at the file that actually defined the key.
            if overlay_execution is not None and key in overlay_execution:
                return local_overlay_path
            return path

        raw_timeout = merged.get("default_timeout")
        if raw_timeout is None:
            raise ConfigLoadError(path, "execution.default_timeout is required")
        if not isinstance(raw_timeout, int) or isinstance(raw_timeout, bool):
            raise ConfigLoadError(
                source("default_timeout"),
                f"execution.default_timeout must be an integer, got {type(raw_timeout).__name__}",
            )
        if raw_timeout <= 0:
            raise ConfigLoadError(
                source("default_timeout"),
                f"execution.default_timeout must be a positive integer, got {raw_timeout}",
            )

        raw_agent_runner = merged.get("agent_runner", "headless")
        if not isinstance(raw_agent_runner, str):
            raise ConfigLoadError(
                source("agent_runner"),
                f"execution.agent_runner must be a string, got {type(raw_agent_runner).__name__}",
            )
        if raw_agent_runner not in {"headless", "interactive_terminal"}:
            raise ConfigLoadError(
                source("agent_runner"),
                "execution.agent_runner must be 'headless' or 'interactive_terminal', "
                f"got {raw_agent_runner!r}",
            )

        raw_interactive_terminal_backend = merged.get("interactive_terminal_backend", "herdr")
        if not isinstance(raw_interactive_terminal_backend, str):
            raise ConfigLoadError(
                source("interactive_terminal_backend"),
                "execution.interactive_terminal_backend must be a string, "
                f"got {type(raw_interactive_terminal_backend).__name__}",
            )
        if raw_interactive_terminal_backend == "tmux":
            # Issue #515: runner に関係なく読み込み時に拒否し、旧設定を黙って無視しない
            raise ConfigLoadError(
                source("interactive_terminal_backend"),
                "execution.interactive_terminal_backend = 'tmux' is no longer supported: "
                f"{TMUX_BACKEND_REMOVED}. "
                'Set it to "herdr" and run kaji inside a Herdr pane, '
                'or remove the key and use agent_runner = "headless". '
                'Remove or change "tmux" in both .kaji/config.toml and .kaji/config.local.toml; '
                "--agent-runner / --interactive-terminal-backend cannot override it. "
                f"See {TMUX_BACKEND_MIGRATION_DOCS}",
            )
        if raw_interactive_terminal_backend != "herdr":
            raise ConfigLoadError(
                source("interactive_terminal_backend"),
                "execution.interactive_terminal_backend must be 'herdr', "
                f"got {raw_interactive_terminal_backend!r}",
            )

        raw_close = merged.get("interactive_terminal_close_on_verdict", True)
        if not isinstance(raw_close, bool):
            raise ConfigLoadError(
                source("interactive_terminal_close_on_verdict"),
                "execution.interactive_terminal_close_on_verdict must be a boolean, "
                f"got {type(raw_close).__name__}",
            )

        def parse_bool(key: str, default: bool) -> bool:
            raw = merged.get(key, default)
            if not isinstance(raw, bool):
                raise ConfigLoadError(
                    source(key),
                    f"execution.{key} must be a boolean, got {type(raw).__name__}",
                )
            return raw

        raw_profile = merged.get("profile")
        profile_source: Literal["config", "config.local"] | None = None
        if raw_profile is not None:
            if not isinstance(raw_profile, str) or not raw_profile.strip():
                raise ConfigLoadError(
                    source("profile"),
                    f"execution.profile must be a non-empty string, got {raw_profile!r}",
                )
            profile_source = "config.local" if source("profile") != path else "config"

        raw_workspace = merged.get("herdr_workspace")
        workspace_source: Literal["config", "config.local"] | None = None
        if raw_workspace is not None:
            if not isinstance(raw_workspace, str) or not raw_workspace.strip():
                raise ConfigLoadError(
                    source("herdr_workspace"),
                    f"execution.herdr_workspace must be a non-empty string, got {raw_workspace!r}. "
                    "Run `herdr workspace list` and set the label of the workspace",
                )
            workspace_source = "config.local" if source("herdr_workspace") != path else "config"

        return ExecutionConfig(
            default_timeout=raw_timeout,
            agent_runner=raw_agent_runner,  # type: ignore[arg-type]
            interactive_terminal_backend="herdr",
            interactive_terminal_close_on_verdict=raw_close,
            failure_triage=parse_bool("failure_triage", True),
            auto_recover=parse_bool("auto_recover", False),
            profile=raw_profile,
            profile_source=profile_source,
            herdr_workspace=raw_workspace,
            herdr_workspace_source=workspace_source,
        )

    @staticmethod
    def _parse_provider(
        path: Path,
        data: dict[str, object],
        overlay_data: dict[str, object] | None,
        local_overlay_path: Path,
        repo_root: Path,
    ) -> ProviderConfig | None:
        """Parse the optional ``[provider]`` section + ``config.local.toml`` overlay.

        Phase 3-c: optional. Missing both tracked and overlay → returns ``None``;
        ``get_provider`` issues a WARN and falls back to GitHub. Phase 3-e
        tightens this to fail-fast.

        Overlay rules（phase3c review #4 で拡張）:

        - ``.kaji/config.local.toml`` の ``[provider]`` 全体をマージできる
        - ``type`` / ``[provider.github]`` のいずれも上書き可能
        - ``type = "local"``（overlay 由来を含む）は local provider 削除済みとして
          ``ProviderTypeRemovedError`` で停止する。``[provider.local]`` テーブルは
          他の未知キーと同じく読み捨てる
        - tracked と overlay の双方が無いときのみ ``None`` を返す

        ``overlay_data`` は ``_read_overlay`` が事前に読んだ ``config.local.toml``
        の全 table（不在なら ``None``）。``[execution]`` overlay と同じ file を
        二重読みしないよう呼び出し側で読み込んで渡す。

        Returns:
            解決した ``ProviderConfig``、または tracked / overlay の双方に
            ``[provider]`` が無い場合は ``None``。
        """
        provider_data = data.get("provider")
        if provider_data is not None and not isinstance(provider_data, dict):
            raise ConfigLoadError(path, "[provider] must be a table")

        # ---- overlay 抽出 ----
        overlay_provider: dict[str, object] | None = None
        if overlay_data is not None:
            op = overlay_data.get("provider")
            if op is not None:
                if not isinstance(op, dict):
                    raise ConfigLoadError(local_overlay_path, "[provider] must be a table")
                overlay_provider = op

        if provider_data is None and overlay_provider is None:
            return None

        # ---- tracked + overlay の deep-1 merge ----
        merged: dict[str, object] = {}
        if isinstance(provider_data, dict):
            merged = dict(provider_data)
        if overlay_provider is not None:
            for k, v in overlay_provider.items():
                if k == "github" and isinstance(v, dict):
                    base_sub = merged.get(k) or {}
                    if not isinstance(base_sub, dict):
                        base_sub = {}
                    merged[k] = {**base_sub, **v}
                else:
                    merged[k] = v

        # ---- 検証 ----
        ptype_raw = merged.get("type")
        if ptype_raw is None or not isinstance(ptype_raw, str):
            raise ConfigLoadError(path, "provider.type is required (string)")
        ptype = ptype_raw.strip()
        if ptype == "local":
            # 修正先 path は type の出所を優先: overlay が定義していれば overlay path。
            source_path = (
                local_overlay_path
                if overlay_provider is not None and "type" in overlay_provider
                else path
            )
            raise ProviderTypeRemovedError(source_path)
        if ptype != "github":
            raise ConfigLoadError(
                path,
                f"provider.type must be 'github', got {ptype!r}",
            )

        github_raw = merged.get("github") or {}
        if not isinstance(github_raw, dict):
            raise ConfigLoadError(path, "[provider.github] must be a table")
        repo_raw = github_raw.get("repo")
        if repo_raw is not None and not isinstance(repo_raw, str):
            raise ConfigLoadError(path, "provider.github.repo must be a string")
        gh_default_branch_raw = github_raw.get("default_branch", "main") or "main"
        if not isinstance(gh_default_branch_raw, str):
            raise ConfigLoadError(path, "provider.github.default_branch must be a string")
        gh_git_remote_raw = github_raw.get("git_remote", "origin") or "origin"
        if not isinstance(gh_git_remote_raw, str):
            raise ConfigLoadError(path, "provider.github.git_remote must be a string")
        github_cfg = GitHubProviderConfig(
            repo=str(repo_raw or ""),
            default_branch=gh_default_branch_raw,
            git_remote=gh_git_remote_raw,
        )

        del repo_root  # reserved for future cross-checks
        return ProviderConfig(
            type="github",
            github=github_cfg,
        )

    @staticmethod
    def _validate_artifacts_dir(config_path: Path, artifacts_dir: str) -> None:
        """Validate artifacts_dir path."""
        from pathlib import PurePosixPath

        try:
            expanded = Path(artifacts_dir).expanduser()
        except RuntimeError as e:
            raise ConfigLoadError(
                config_path,
                f"paths.artifacts_dir: failed to expand '~': {e}",
            ) from e
        if expanded.is_absolute():
            return  # absolute paths (including ~ expanded) are allowed
        # relative paths: disallow '..' to prevent repo root escape
        p = PurePosixPath(artifacts_dir)
        if ".." in p.parts:
            raise ConfigLoadError(
                config_path,
                f"paths.artifacts_dir must not escape repo root (contains '..'): {artifacts_dir}",
            )

    @staticmethod
    def _validate_skill_dir(config_path: Path, skill_dir: str) -> None:
        """Validate skill_dir path (relative only, no '..' or absolute)."""
        from pathlib import PurePosixPath

        if Path(skill_dir).is_absolute():
            raise ConfigLoadError(
                config_path,
                f"paths.skill_dir must be a relative path, got absolute: {skill_dir}",
            )
        p = PurePosixPath(skill_dir)
        if ".." in p.parts:
            raise ConfigLoadError(
                config_path,
                f"paths.skill_dir must not contain '..': {skill_dir}",
            )

    @staticmethod
    def _validate_worktree_prefix(config_path: Path, worktree_prefix: str) -> None:
        """Validate worktree_prefix: empty = unset; non-empty must be a single safe segment.

        ``worktree_prefix`` は worktree dir 名の先頭 path segment として
        ``f"{prefix}-{branch_prefix}-{issue_id}"`` に展開される（Issue #215）。
        separator / whitespace / ``..`` / absolute を含むと worktree 算出規約を壊す
        ため、単一の安全な segment（``[A-Za-z0-9._-]+``）のみ許可する。
        """
        if not worktree_prefix:
            return  # 未設定（"kaji" fallback）
        if not re.fullmatch(r"[A-Za-z0-9._-]+", worktree_prefix) or worktree_prefix in {".", ".."}:
            raise ConfigLoadError(
                config_path,
                f"paths.worktree_prefix must be a single safe path segment "
                f"([A-Za-z0-9._-], no separators/whitespace/'..'): {worktree_prefix!r}",
            )

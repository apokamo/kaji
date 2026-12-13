"""個人プロファイルの候補と ``.kaji/config.local.toml`` の最小編集（Issue #584）。

``config.local.toml`` は Git 管理外の個人設定。``kaji init`` は ``[execution] profile`` の 1 行だけを
書き、他の行・コメント・キーは変えない。書く前に ``tomllib`` で読み直して確かめる。
"""

from __future__ import annotations

import json
import os
import re
import stat
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from kaji_harness.agents import AGENT_CAPABILITIES
from kaji_harness.profiles import DEFAULT_PROFILE_NAME, Profile

from . import git

LOCAL_CONFIG_PATH = ".kaji/config.local.toml"

_HEADER_RE = re.compile(r"^\s*\[")
_EXECUTION_HEADER_RE = re.compile(r"^\s*\[\s*execution\s*\]\s*(?:#.*)?$")
_PROFILE_KEY_RE = re.compile(r"^\s*(?:profile|\"profile\"|'profile')\s*=")
#: ``profile = <1 行の文字列>`` の値だけを取り出す。値の後ろは空白と行末コメントだけを許す。
_PROFILE_LINE_RE = re.compile(
    r"^(?P<prefix>[ \t]*(?:profile|\"profile\"|'profile')[ \t]*=[ \t]*)"
    r"(?P<value>\"(?:[^\"\\\r\n]|\\.)*\"|'[^'\r\n]*')"
    r"(?P<rest>[ \t]*(?:#[^\r\n]*)?)"
    r"(?P<ending>\r?\n)?$"
)


class LocalConfigError(ValueError):
    """``config.local.toml`` を安全に読めない・編集できない。"""


@dataclass(frozen=True)
class LocalConfig:
    """``config.local.toml`` の現在の内容。``text`` が ``None`` ならファイルが無い。"""

    text: str | None
    profile: str | None


def check_local_config_path(root: Path, *, installed: bool) -> str | None:
    """書き込み前の検査。問題があればその説明、無ければ ``None``。

    Git に追跡されている、シンボリックリンクである（worktree の overlay リンク越しに他の checkout を
    書き換えないため）、導入済みなのに ignore されていない、のいずれかなら書かない。未導入では
    作る予定の ``.kaji/.gitignore`` が無視させる見込みとして扱い、書いた後に事後確認する。
    """
    if git.is_tracked(root, LOCAL_CONFIG_PATH):
        return f"{LOCAL_CONFIG_PATH} is tracked by Git; personal settings must stay untracked"
    try:
        st = os.lstat(root / LOCAL_CONFIG_PATH)
    except FileNotFoundError:
        st = None
    if st is not None and stat.S_ISLNK(st.st_mode):
        return f"{LOCAL_CONFIG_PATH} is a symbolic link; kaji init does not write through links"
    if st is not None and not stat.S_ISREG(st.st_mode):
        return f"{LOCAL_CONFIG_PATH} is not a regular file"
    if installed and not git.is_ignored(root, LOCAL_CONFIG_PATH):
        return f"{LOCAL_CONFIG_PATH} is not ignored by Git; add 'config.local.toml' to .kaji/.gitignore"
    return None


def _profile_of(data: dict[str, object]) -> str | None:
    execution = data.get("execution")
    if execution is None:
        return None
    if not isinstance(execution, dict):
        raise LocalConfigError(f"{LOCAL_CONFIG_PATH}: [execution] must be a table")
    value = execution.get("profile")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise LocalConfigError(
            f"{LOCAL_CONFIG_PATH}: execution.profile must be a non-empty string, got {value!r}"
        )
    return value


def parse_local_config(text: str | None) -> LocalConfig:
    """``config.local.toml`` の本文を解析する。

    Raises:
        LocalConfigError: TOML として壊れている、``[profiles]`` を持つ、``profile`` の型が違う。
    """
    if text is None:
        return LocalConfig(text=None, profile=None)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise LocalConfigError(f"{LOCAL_CONFIG_PATH}: invalid TOML: {exc}") from exc
    if "profiles" in data:
        raise LocalConfigError(
            f"{LOCAL_CONFIG_PATH}: [profiles] cannot be defined here; profiles live in "
            ".kaji/config.toml"
        )
    return LocalConfig(text=text, profile=_profile_of(data))


def read_local_config(path: Path) -> LocalConfig:
    """``path`` を読んで解析する（無ければ空）。

    改行を変換せずに読む（CRLF のファイルを書き戻しても LF に変えないため）。

    Raises:
        LocalConfigError: 読めない、または ``parse_local_config`` の条件に当たる。
    """
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return LocalConfig(text=None, profile=None)
    except (OSError, UnicodeDecodeError) as exc:
        raise LocalConfigError(f"cannot read {LOCAL_CONFIG_PATH}: {exc}") from exc
    return parse_local_config(text)


def _without_profile(data: dict[str, object]) -> dict[str, object]:
    copied = dict(data)
    execution = copied.get("execution")
    if isinstance(execution, dict):
        rest = {k: v for k, v in execution.items() if k != "profile"}
        if rest:
            copied["execution"] = rest
        else:
            copied.pop("execution")
    return copied


def _split_lines(text: str) -> list[str]:
    """``\\n`` だけで行に分ける（行末を残す）。TOML の改行は LF と CRLF だけなので、
    ``str.splitlines`` のように文字列中の U+2028 などで分けない。"""
    parts = text.split("\n")
    lines = [f"{part}\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _newline_of(text: str) -> str:
    """本文の最初の改行の形（CRLF か LF）。改行が無ければ LF。"""
    index = text.find("\n")
    return "\r\n" if index > 0 and text[index - 1] == "\r" else "\n"


def _cannot_edit(name: str) -> LocalConfigError:
    return LocalConfigError(
        f'cannot edit {LOCAL_CONFIG_PATH} automatically; set [execution] profile = "{name}" by hand'
    )


def set_profile_text(text: str | None, name: str) -> str:
    """``[execution] profile = "<name>"`` だけを変えた本文を返す。

    ``[execution]`` 表に ``profile`` 行があれば値の文字列だけを差し替え、行の字下げ・キーの書き方・
    行末コメント・改行はそのまま残す。``profile`` 行が無ければ見出しの直後に、表が無ければ末尾に
    足す（足す行の改行は本文の改行の形に合わせる）。結果を読み直し、``profile`` が ``name`` で
    他のキーが変わっていないことを確かめる。

    Raises:
        LocalConfigError: 最小編集で意図した結果にならない（ドット付きキー、inline table、
            複数行の文字列など）。
    """
    value = json.dumps(name)
    if not text:
        new_text = f"[execution]\nprofile = {value}\n"
    else:
        nl = _newline_of(text)
        line = f"profile = {value}{nl}"
        lines = _split_lines(text)
        header = next((i for i, raw in enumerate(lines) if _EXECUTION_HEADER_RE.match(raw)), None)
        if header is None:
            sep = "" if text.endswith("\n") else nl
            new_text = f"{text}{sep}{nl}[execution]{nl}{line}"
        else:
            end = next(
                (i for i in range(header + 1, len(lines)) if _HEADER_RE.match(lines[i])),
                len(lines),
            )
            key = next((i for i in range(header + 1, end) if _PROFILE_KEY_RE.match(lines[i])), None)
            if key is None:
                newline = "" if lines[header].endswith("\n") else nl
                lines[header] = f"{lines[header]}{newline}{line}"
            else:
                match = _PROFILE_LINE_RE.match(lines[key])
                if match is None:
                    raise _cannot_edit(name)
                lines[key] = f"{match['prefix']}{value}{match['rest']}{match['ending'] or ''}"
            new_text = "".join(lines)
    _verify_edit(text, new_text, name)
    return new_text


def _verify_edit(old_text: str | None, new_text: str, name: str) -> None:
    try:
        new_data = tomllib.loads(new_text)
        old_data = tomllib.loads(old_text) if old_text else {}
    except tomllib.TOMLDecodeError as exc:
        raise LocalConfigError(
            f"cannot edit {LOCAL_CONFIG_PATH} automatically ({exc}); set "
            f'[execution] profile = "{name}" by hand'
        ) from exc
    execution = new_data.get("execution")
    if not isinstance(execution, dict) or execution.get("profile") != name:
        raise _cannot_edit(name)
    if _without_profile(new_data) != _without_profile(old_data):
        raise LocalConfigError(
            f"editing {LOCAL_CONFIG_PATH} would change other keys; set "
            f'[execution] profile = "{name}" by hand'
        )


def profile_binaries(profile: Profile) -> list[str]:
    """プロファイルが使う agent の CLI 名（重複なし、名前の順）。"""
    return sorted({AGENT_CAPABILITIES[binding.agent].binary for binding in profile.tiers.values()})


@dataclass(frozen=True)
class ProfileCandidates:
    """選べるプロファイル（定義順）と推奨。"""

    candidates: tuple[str, ...]
    recommended: str | None
    detected: tuple[str, ...]
    missing: tuple[str, ...]


def profile_candidates(
    profiles: Mapping[str, Profile], which: Callable[[str], str | None]
) -> ProfileCandidates:
    """使う CLI がすべて PATH 上にあるプロファイルを候補にする。``default`` があれば推奨。"""
    binaries = sorted({b for profile in profiles.values() for b in profile_binaries(profile)})
    found = {b for b in binaries if which(b) is not None}
    candidates = tuple(
        name
        for name, profile in profiles.items()
        if all(b in found for b in profile_binaries(profile))
    )
    if DEFAULT_PROFILE_NAME in candidates:
        recommended: str | None = DEFAULT_PROFILE_NAME
    else:
        recommended = candidates[0] if candidates else None
    return ProfileCandidates(
        candidates=candidates,
        recommended=recommended,
        detected=tuple(b for b in binaries if b in found),
        missing=tuple(b for b in binaries if b not in found),
    )

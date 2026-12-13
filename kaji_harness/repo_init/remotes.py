"""git remote の URL から ``provider.github.repo`` を推定する（Issue #584）。

GitHub（ホスト ``github.com``）の SSH（scp 形式・``ssh://``）と HTTPS の URL だけを候補にする。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_OWNER_REPO = r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/(?P<repo>[A-Za-z0-9_.-]+?)"
_SUFFIX = r"(?:\.git)?/*"
_PATTERNS = (
    re.compile(rf"^(?:[A-Za-z0-9._-]+@)?github\.com:/?{_OWNER_REPO}{_SUFFIX}$", re.IGNORECASE),
    re.compile(
        rf"^ssh://(?:[A-Za-z0-9._-]+@)?github\.com(?::\d+)?/{_OWNER_REPO}{_SUFFIX}$",
        re.IGNORECASE,
    ),
    re.compile(
        rf"^https://(?:[^@/\s]+@)?github\.com(?::443)?/{_OWNER_REPO}{_SUFFIX}$",
        re.IGNORECASE,
    ),
)


def parse_github_remote_url(url: str) -> str | None:
    """GitHub の remote URL から ``owner/repo`` を返す。GitHub でない・壊れた URL は ``None``。"""
    text = url.strip()
    for pattern in _PATTERNS:
        match = pattern.match(text)
        if match is None:
            continue
        repo = match.group("repo")
        if repo in (".", "..") or repo.endswith("."):
            return None
        return f"{match.group('owner')}/{repo}"
    return None


@dataclass(frozen=True)
class RemoteCandidate:
    """GitHub repo を指す git remote。"""

    name: str
    repo: str


@dataclass(frozen=True)
class RemoteChoice:
    """remote の解決結果。``chosen`` が ``None`` なら ``candidates`` から選ぶ必要がある。"""

    chosen: RemoteCandidate | None
    candidates: tuple[RemoteCandidate, ...]


class RemoteResolutionError(ValueError):
    """GitHub remote が無い、または ``--remote`` が無効。"""


def github_candidates(remotes: list[tuple[str, str]]) -> list[RemoteCandidate]:
    """``(名前, URL)`` のうち GitHub を指すものを候補にする（名前の順）。"""
    out: list[RemoteCandidate] = []
    for name, url in sorted(remotes):
        repo = parse_github_remote_url(url)
        if repo is not None:
            out.append(RemoteCandidate(name=name, repo=repo))
    return out


def resolve_remote(remotes: list[tuple[str, str]], requested: str | None) -> RemoteChoice:
    """``--remote`` と remote の一覧から、使う remote を決める。

    すべての GitHub remote が同じ repo を指すなら曖昧ではない（``origin`` があればそれ、
    無ければ名前の順で最初）。別の repo を指す remote が複数あれば ``chosen=None`` を返す。

    Raises:
        RemoteResolutionError: GitHub remote が無い、``--remote`` の名前が無い・GitHub でない。
    """
    candidates = github_candidates(remotes)
    if requested is not None:
        names = {name for name, _ in remotes}
        if requested not in names:
            raise RemoteResolutionError(
                f"git remote {requested!r} does not exist "
                f"(remotes: {', '.join(sorted(names)) or '(none)'})"
            )
        for candidate in candidates:
            if candidate.name == requested:
                return RemoteChoice(chosen=candidate, candidates=tuple(candidates))
        raise RemoteResolutionError(
            f"git remote {requested!r} does not point to a GitHub repository"
        )
    if not candidates:
        raise RemoteResolutionError(
            "no git remote points to a GitHub repository (SSH or HTTPS URL on github.com)"
        )
    repos = {candidate.repo.casefold() for candidate in candidates}
    if len(repos) > 1:
        return RemoteChoice(chosen=None, candidates=tuple(candidates))
    preferred = next((c for c in candidates if c.name == "origin"), candidates[0])
    return RemoteChoice(chosen=preferred, candidates=tuple(candidates))

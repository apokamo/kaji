"""GET-only GitHub access of a maintainer sweep (Issue #546).

Writes go through the existing ``IssueProvider``. This layer exists because the shared
``Issue`` model has no ``updated_at`` (design: "読み取りの層").
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from kaji_harness.gh import GhCall, GhTimeoutError, run_gh

#: Runs ``gh`` with the given arguments (without the leading ``gh``).
GhRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


class SweepGitHubError(RuntimeError):
    """A GitHub GET failed (the result is not complete)."""


class SweepNotFoundError(SweepGitHubError):
    """The GitHub resource returned HTTP 404."""


@dataclass(frozen=True)
class IssueSnapshot:
    """The fields of an Issue that a sweep compares."""

    number: int
    title: str
    state: str
    created_at: str
    updated_at: str
    body: str
    labels: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CommentSnapshot:
    """One Issue comment."""

    body: str
    created_at: str
    url: str


@dataclass(frozen=True)
class TimelineItem:
    """One item of the Issue timeline.

    Attributes:
        event: The event name (``commented``, ``labeled``, ...).
        at: When it last changed (``updated_at`` of an edited comment, else ``created_at``).
        url: ``html_url`` (comments only, else empty).
    """

    event: str
    at: str
    url: str


class SweepReader(Protocol):
    """GET operations ``apply`` needs (injected in tests)."""

    def get_issue(self, number: int) -> IssueSnapshot: ...

    def list_comments(self, number: int) -> list[CommentSnapshot]: ...

    def list_timeline(self, number: int) -> list[TimelineItem]: ...


def _default_runner(args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return run_gh(args, call=GhCall.READ, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise SweepGitHubError(f"failed to invoke 'gh': {exc}") from exc
    except GhTimeoutError as exc:
        raise SweepGitHubError(str(exc)) from exc


def _str(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    return value if isinstance(value, str) else ""


def _label_names(payload: dict[str, object]) -> list[str]:
    raw = payload.get("labels")
    names: list[str] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                names.append(str(entry["name"]))
            elif isinstance(entry, str):
                names.append(entry)
    return names


def to_snapshot(payload: dict[str, object]) -> IssueSnapshot:
    """Convert a REST Issue payload to a snapshot.

    Raises:
        SweepGitHubError: If the payload has no Issue number.
    """
    number = payload.get("number")
    if not isinstance(number, int):
        raise SweepGitHubError("GitHub returned an Issue without a number")
    return IssueSnapshot(
        number=number,
        title=_str(payload, "title"),
        state=_str(payload, "state").lower(),
        created_at=_str(payload, "created_at"),
        updated_at=_str(payload, "updated_at"),
        body=_str(payload, "body"),
        labels=_label_names(payload),
    )


class SweepGitHub:
    """GET-only client on top of ``gh api``.

    Attributes:
        repo: ``owner/name``.
    """

    def __init__(self, repo: str, runner: GhRunner | None = None) -> None:
        self.repo = repo
        self._runner: GhRunner = runner if runner is not None else _default_runner

    def _run(self, args: list[str]) -> object:
        proc = self._runner(args)
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout or "").strip()
            if "HTTP 404" in message:
                raise SweepNotFoundError(f"gh {' '.join(args[:3])}: {message}")
            raise SweepGitHubError(f"gh {' '.join(args[:3])} failed: {message}")
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise SweepGitHubError(f"gh returned invalid JSON: {exc}") from exc

    def _get(self, path: str) -> dict[str, object]:
        payload = self._run(["api", path])
        if not isinstance(payload, dict):
            raise SweepGitHubError(f"gh api {path} did not return an object")
        return payload

    def _get_all(self, path: str) -> list[dict[str, object]]:
        pages = self._run(["api", "--paginate", "--slurp", path])
        if not isinstance(pages, list):
            raise SweepGitHubError("gh api --slurp did not return an outer array")
        items: list[dict[str, object]] = []
        for page in pages:
            entries = page if isinstance(page, list) else [page]
            for entry in entries:
                if not isinstance(entry, dict):
                    raise SweepGitHubError(f"gh api {path} returned a non-object item")
                items.append(entry)
        return items

    def list_open_issues(self) -> list[dict[str, object]]:
        """Return every open Issue (pull requests excluded)."""
        items = self._get_all(f"repos/{self.repo}/issues?state=open&per_page=100")
        return [item for item in items if "pull_request" not in item]

    def list_labels(self) -> list[str]:
        """Return every label name of the repo."""
        items = self._get_all(f"repos/{self.repo}/labels?per_page=100")
        return [_str(item, "name") for item in items]

    def get_issue(self, number: int) -> IssueSnapshot:
        """Return the current state of Issue ``number``."""
        return to_snapshot(self._get(f"repos/{self.repo}/issues/{number}"))

    def issue_closed(self, number: int) -> bool | None:
        """Return whether Issue ``number`` is closed (``None`` on 404)."""
        try:
            return self.get_issue(number).state == "closed"
        except SweepNotFoundError:
            return None

    def release_published(self, tag: str) -> bool:
        """Return whether the Release of ``tag`` is published (404 = not published)."""
        try:
            payload = self._get(f"repos/{self.repo}/releases/tags/{tag}")
        except SweepNotFoundError:
            return False
        return payload.get("draft") is not True

    def list_comments(self, number: int) -> list[CommentSnapshot]:
        """Return every comment of Issue ``number``."""
        items = self._get_all(f"repos/{self.repo}/issues/{number}/comments?per_page=100")
        return [
            CommentSnapshot(
                body=_str(item, "body"),
                created_at=_str(item, "created_at"),
                url=_str(item, "html_url"),
            )
            for item in items
        ]

    def list_timeline(self, number: int) -> list[TimelineItem]:
        """Return every timeline item of Issue ``number``.

        Raises:
            SweepGitHubError: If a GET fails or an item has no time (it cannot be ordered).
        """
        timeline: list[TimelineItem] = []
        for item in self._get_all(f"repos/{self.repo}/issues/{number}/timeline?per_page=100"):
            event = _str(item, "event")
            at = _str(item, "updated_at") or _str(item, "created_at")
            if not at:
                raise SweepGitHubError(f"timeline item {event!r} of #{number} has no time")
            timeline.append(TimelineItem(event=event, at=at, url=_str(item, "html_url")))
        return timeline

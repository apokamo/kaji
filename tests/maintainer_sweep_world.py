"""In-memory GitHub used by the maintainer sweep Medium tests (Issue #546).

``World.runner`` answers the ``gh api`` GETs of ``SweepGitHub``; ``World.provider()`` is the
write side (``IssueProvider`` subset). Hooks let a test crash the process (``Crash`` is a
``BaseException`` so ``apply`` cannot swallow it) or change an Issue "by someone else".
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from kaji_harness.providers import Comment, Issue, Label
from kaji_harness.watch.constants import CONTRACT_LABELS
from tests.maintainer_sweep_helpers import REPO, REPO_LABELS

Hook = Callable[[str, int], None]


class Crash(BaseException):  # noqa: N818 — simulates the process dying
    """The process stopped (not an Exception, so nothing catches it)."""


@dataclass
class World:
    """Fake GitHub state."""

    issues: dict[int, dict[str, object]] = field(default_factory=dict)
    releases: dict[str, bool] = field(default_factory=dict)
    labels: list[str] = field(
        default_factory=lambda: sorted(set(REPO_LABELS) | set(CONTRACT_LABELS))
    )
    page_size: int = 2
    fail_paths: set[str] = field(default_factory=set)
    hooks: list[Hook] = field(default_factory=list)
    writes: list[tuple[str, int, str]] = field(default_factory=list)
    gets: list[str] = field(default_factory=list)
    clock: datetime = datetime(2026, 12, 13, 0, 0, 0, tzinfo=UTC)
    pull_requests: list[int] = field(default_factory=list)

    def tick(self) -> str:
        self.clock += timedelta(seconds=10)
        return self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")

    def add_issue(
        self,
        number: int,
        body: str,
        labels: list[str] | None = None,
        *,
        state: str = "open",
        comments: list[str] | None = None,
    ) -> None:
        now = self.tick()
        self.issues[number] = {
            "number": number,
            "title": f"issue {number}",
            "state": state,
            "created_at": "2026-11-01T00:00:00Z",
            "updated_at": now,
            "body": body,
            "labels": list(labels or []),
            "comments": [
                {"body": text, "created_at": now, "html_url": f"https://x/{number}#c{i}"}
                for i, text in enumerate(comments or [])
            ],
            "events": [],
        }

    def add_event(self, number: int, event: str, at: str) -> None:
        """Add a timeline event (comments are added to the timeline by ``_timeline``)."""
        self.issues[number]["events"].append({"event": event, "created_at": at})  # type: ignore[attr-defined]

    def touch(self, number: int, **changes: object) -> None:
        """Change an Issue as someone else (bumps ``updated_at``).

        Adds the timeline events GitHub adds. A body edit has none.
        """
        issue = self.issues[number]
        now = self.tick()
        if "title" in changes:
            self.add_event(number, "renamed", now)
        if "labels" in changes:
            old, new = set(issue["labels"]), set(changes["labels"])  # type: ignore[call-overload]
            for event, names in (("unlabeled", old - new), ("labeled", new - old)):
                for _ in names:
                    self.add_event(number, event, now)
        if "state" in changes:
            self.add_event(number, "closed" if changes["state"] == "closed" else "reopened", now)
        issue.update(changes)
        issue["updated_at"] = now

    def _fire(self, event: str, number: int) -> None:
        for hook in list(self.hooks):
            hook(event, number)

    # -------- gh api (GET) --------

    def _payload(self, number: int) -> dict[str, object]:
        issue = self.issues[number]
        return {
            **{k: v for k, v in issue.items() if k not in ("labels", "comments", "events")},
            "labels": [{"name": name} for name in issue["labels"]],  # type: ignore[attr-defined]
        }

    def _timeline(self, number: int) -> list[dict[str, object]]:
        issue = self.issues[number]
        items = [
            {"event": "commented", "updated_at": comment["created_at"], **comment}
            for comment in issue["comments"]  # type: ignore[attr-defined]
        ]
        items += issue["events"]  # type: ignore[operator]
        return sorted(items, key=lambda item: str(item["created_at"]))

    def runner(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        path = args[-1]
        self.gets.append(path)
        if path in self.fail_paths or any(path.startswith(p) for p in self.fail_paths):
            return subprocess.CompletedProcess(args, 1, "", "gh: Server Error (HTTP 502)")
        route = path.split("?")[0].removeprefix(f"repos/{REPO}/")
        if route == "issues":
            items: list[dict[str, object]] = [
                self._payload(n) for n in sorted(self.issues) if self.issues[n]["state"] == "open"
            ]
            items += [{"number": n, "pull_request": {}, "labels": []} for n in self.pull_requests]
            return self._pages(args, items)
        if route == "labels":
            return self._pages(args, [{"name": name} for name in self.labels])
        parts = route.split("/")
        if parts[0] == "releases":
            draft = self.releases.get(parts[2])
            if draft is None:
                return subprocess.CompletedProcess(args, 1, "", "gh: Not Found (HTTP 404)")
            return self._ok(args, {"tag_name": parts[2], "draft": draft})
        number = int(parts[1])
        if number not in self.issues:
            return subprocess.CompletedProcess(args, 1, "", "gh: Not Found (HTTP 404)")
        if parts[2:] == ["timeline"]:
            self._fire("list_timeline", number)
            return self._pages(args, self._timeline(number))
        if len(parts) == 3:
            self._fire("list_comments", number)
            return self._pages(args, list(self.issues[number]["comments"]))  # type: ignore[call-overload]
        self._fire("get_issue", number)
        return self._ok(args, self._payload(number))

    def _ok(self, args: list[str], payload: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")

    def _pages(
        self, args: list[str], items: list[dict[str, object]]
    ) -> subprocess.CompletedProcess[str]:
        pages = [items[i : i + self.page_size] for i in range(0, len(items), self.page_size)]
        return self._ok(args, pages or [[]])

    def provider(self) -> FakeProvider:
        return FakeProvider(self)


@dataclass
class FakeProvider:
    """Write side (subset of ``IssueProvider``)."""

    world: World

    def list_labels(self) -> list[Label]:
        return [Label(name=name) for name in self.world.labels]

    def _issue(self, number: int) -> Issue:
        data = self.world.issues[number]
        return Issue(
            id=str(number),
            title=str(data["title"]),
            body=str(data["body"]),
            state=str(data["state"]),
            labels=[Label(name=n) for n in data["labels"]],  # type: ignore[attr-defined]
        )

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        number = int(issue_id)
        self.world._fire("before_comment", number)
        now = self.world.tick()
        comments = self.world.issues[number]["comments"]
        url = f"https://x/{number}#c{len(comments)}"  # type: ignore[arg-type]
        comments.append({"body": body, "created_at": now, "html_url": url})  # type: ignore[attr-defined]
        self.world.issues[number]["updated_at"] = now
        self.world.writes.append(("comment", number, body))
        self.world._fire("comment_posted", number)
        return Comment(author="", body=body, created_at="", ref=url)

    def edit_issue(
        self,
        issue_id: str,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> Issue:
        number = int(issue_id)
        self.world._fire("before_edit", number)
        data = self.world.issues[number]
        if body is not None:
            data["body"] = body
            self.world.writes.append(("body", number, body))
        if add_labels or remove_labels:
            labels = [n for n in data["labels"] if n not in (remove_labels or [])]  # type: ignore[attr-defined]
            labels += [n for n in add_labels or [] if n not in labels]
            data["labels"] = labels
            self.world.writes.append(
                ("labels", number, f"+{sorted(add_labels or [])} -{sorted(remove_labels or [])}")
            )
        data["updated_at"] = self.world.tick()
        return self._issue(number)

    def close_issue(self, issue_id: str, reason: str | None = None) -> Issue:
        number = int(issue_id)
        self.world._fire("before_close", number)
        self.world.issues[number]["state"] = "closed"
        self.world.issues[number]["updated_at"] = self.world.tick()
        self.world.writes.append(("close", number, str(reason)))
        return self._issue(number)


def write_config(root: Path, *, watch: bool = True, provider: bool = True) -> Path:
    """Write a tracked config whose artifacts dir is absolute (no main worktree lookup)."""
    kaji = root / ".kaji"
    kaji.mkdir(parents=True, exist_ok=True)
    text = (
        f'[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = "{root / "artifacts"}"\n\n'
        "[execution]\ndefault_timeout = 1800\n"
    )
    if provider:
        text += f'\n[provider]\ntype = "github"\n\n[provider.github]\nrepo = "{REPO}"\n'
    if watch:
        text += "\n[watch]\n"
    (kaji / "config.toml").write_text(text, encoding="utf-8")
    return root

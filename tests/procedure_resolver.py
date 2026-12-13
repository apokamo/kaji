"""Test helper: resolve project procedures with the rules of ``_shared/project-procedures.md``.

The skills follow ``.claude/skills/_shared/project-procedures.md`` in prose. This helper encodes
the same rules so that the fixtures (and kaji's own AGENTS.md) can be checked mechanically:
AGENTS.md, then CLAUDE.md; collect the direct statement and the linked sections of a category;
apply one content check to every candidate; report a missing required category with a reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Category = Literal["develop", "test", "commit", "worktree"]
MissingReason = Literal["no_entry", "empty_section", "broken_link", "no_command"]

REQUIRED_CATEGORIES: frozenset[str] = frozenset({"test", "commit"})
CATEGORY_LABELS: dict[str, tuple[str, ...]] = {
    "develop": ("develop", "convention", "style"),
    "test": ("test",),
    "commit": ("commit", "quality gate", "pre-commit"),
    "worktree": ("worktree",),
}

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_LINK_RE = re.compile(r"\[[^\]]*\]\((?P<path>[^)#\s]*)(?:#(?P<anchor>[^)\s]+))?\)")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_FENCE_RE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)


@dataclass
class Resolution:
    """Outcome of resolving one category."""

    category: str
    found: bool
    commands: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    reason: MissingReason | None = None
    searched: list[str] = field(default_factory=list)


def _slug(heading: str) -> str:
    text = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return text.replace(" ", "-")


def _section(lines: list[str], index: int) -> list[str]:
    """Return the body of the heading at ``index`` up to the next heading of the same level."""
    level = len(_HEADING_RE.match(lines[index]).group(1))  # type: ignore[union-attr]
    body: list[str] = []
    for line in lines[index + 1 :]:
        match = _HEADING_RE.match(line)
        if match and len(match.group(1)) <= level:
            break
        body.append(line)
    return body


def _labels_match(category: str, text: str) -> bool:
    lowered = text.lower()
    return any(label in lowered for label in CATEGORY_LABELS[category])


def _direct_statements(category: str, lines: list[str]) -> list[str]:
    """Return the entry lines / sections whose label names the category."""
    statements: list[str] = []
    for index, line in enumerate(lines):
        heading = _HEADING_RE.match(line)
        if heading:
            if _labels_match(category, heading.group(2)):
                statements.append("\n".join(_section(lines, index)))
            continue
        item = re.match(r"^\s*(?:[-*]\s+)?([A-Za-z][A-Za-z -]*):", line)
        if item and _labels_match(category, item.group(1)):
            # A list item continues on the following indented lines.
            continuation = []
            for following in lines[index + 1 :]:
                if not re.match(r"^\s{2,}\S", following) or re.match(r"^\s*[-*]\s", following):
                    break
                continuation.append(following)
            statements.append("\n".join([line, *continuation]))
    return statements


def _commands(text: str) -> list[str]:
    commands: list[str] = []
    for block in _FENCE_RE.findall(text):
        commands.extend(line.strip() for line in block.splitlines() if line.strip())
    without_blocks = _FENCE_RE.sub("", text)
    for code in _INLINE_CODE_RE.findall(without_blocks):
        if " " in code.strip() and not code.startswith("-"):
            commands.append(code.strip())
    return commands


def _strip_links(text: str) -> str:
    return _LINK_RE.sub("", text)


def resolve(category: Category, worktree: Path) -> Resolution:
    """Resolve one category of the repository at ``worktree``.

    Args:
        category: The procedure category.
        worktree: The repository root.

    Returns:
        The resolution with commands and sources, or the missing reason.
    """
    entry = next(
        (worktree / name for name in ("AGENTS.md", "CLAUDE.md") if (worktree / name).is_file()),
        None,
    )
    if entry is None:
        return Resolution(category, False, reason="no_entry", searched=["AGENTS.md", "CLAUDE.md"])
    searched = [entry.name]
    lines = entry.read_text(encoding="utf-8").splitlines()
    candidates: list[tuple[str, str]] = []
    problems: list[MissingReason] = []
    for statement in _direct_statements(category, lines):
        if _strip_links(statement).split(":", 1)[-1].strip():
            candidates.append((entry.name, statement))
        for link in _LINK_RE.finditer(statement):
            target = (entry.parent / link.group("path")).resolve()
            anchor = link.group("anchor")
            label = link.group("path") + (f"#{anchor}" if anchor else "")
            searched.append(label)
            if not target.is_file():
                problems.append("broken_link")
                continue
            target_lines = target.read_text(encoding="utf-8").splitlines()
            if anchor is None:
                body = target_lines
            else:
                index = next(
                    (
                        i
                        for i, line in enumerate(target_lines)
                        if (m := _HEADING_RE.match(line)) and _slug(m.group(2)) == anchor
                    ),
                    None,
                )
                if index is None:
                    problems.append("broken_link")
                    continue
                body = _section(target_lines, index)
            if not "\n".join(body).strip():
                problems.append("empty_section")
                continue
            candidates.append((label, "\n".join(body)))
    if not candidates and not problems:
        return Resolution(category, False, reason="no_entry", searched=searched)
    if category in REQUIRED_CATEGORIES:
        commands: list[str] = []
        sources: list[str] = []
        for source, text in candidates:
            found = _commands(_strip_links(text) if source == entry.name else text)
            if found:
                commands.extend(found)
                sources.append(source)
        if commands:
            return Resolution(category, True, commands=commands, sources=sources, searched=searched)
        reason: MissingReason = problems[0] if not candidates else "no_command"
        return Resolution(category, False, reason=reason, searched=searched)
    if candidates:
        return Resolution(
            category, True, sources=[source for source, _ in candidates], searched=searched
        )
    return Resolution(category, False, reason=problems[0], searched=searched)

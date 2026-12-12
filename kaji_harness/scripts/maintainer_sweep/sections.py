"""Markdown section lookup shared by ``timing`` and ``checklist`` (Issue #546)."""

from __future__ import annotations

import re

#: English and Japanese headings are the same heading (``_shared/output-language.md``).
TIMING_HEADINGS = ("## When it can be checked", "## 確認できる時期")
CHECKLIST_HEADINGS = ("## Unchecked items", "## 未完了の確認項目")

_SECTION_END_RE = re.compile(r"^#{1,2} ")


def find_sections(lines: list[str], headings: tuple[str, ...]) -> list[tuple[int, int]]:
    """Return ``(first, end)`` content line ranges of every section with one of ``headings``.

    Args:
        lines: Body lines without line endings.
        headings: Equivalent level-2 headings.

    Returns:
        One range per matching heading (``lines[first:end]`` is the section content).
    """
    ranges: list[tuple[int, int]] = []
    for index, line in enumerate(lines):
        if line.rstrip() not in headings:
            continue
        end = index + 1
        while end < len(lines) and not _SECTION_END_RE.match(lines[end]):
            end += 1
        ranges.append((index + 1, end))
    return ranges


def split_lines(body: str) -> list[str]:
    """Split ``body`` into lines, removing only a trailing CR of each line."""
    return [line[:-1] if line.endswith("\r") else line for line in body.split("\n")]

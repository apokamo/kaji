"""Checkboxes of the unchecked-items section of a follow-up (Issue #546)."""

from __future__ import annotations

import re

from kaji_harness.scripts.maintainer_sweep.models import Checklist, ChecklistItem
from kaji_harness.scripts.maintainer_sweep.sections import (
    CHECKLIST_HEADINGS,
    find_sections,
    split_lines,
)

_CHECKBOX_RE = re.compile(r"^(\s*[-*] )\[( |x|X)\](.*)$")


class ChecklistError(ValueError):
    """The requested check cannot be applied to the body."""


def _checkbox_line_indexes(lines: list[str]) -> tuple[list[int], str | None]:
    sections = find_sections(lines, CHECKLIST_HEADINGS)
    if not sections:
        return [], "unchecked-items section not found"
    if len(sections) > 1:
        return [], "duplicated unchecked-items section"
    first, end = sections[0]
    indexes = [i for i in range(first, end) if _CHECKBOX_RE.match(lines[i])]
    if not indexes:
        return [], "no checkbox in the unchecked-items section"
    return indexes, None


def parse_checklist(body: str) -> Checklist:
    """Number the checkboxes of the unchecked-items section from 1.

    Args:
        body: The Issue body.

    Returns:
        The items, or ``error`` when the section is missing, duplicated, or has no checkbox.
    """
    lines = split_lines(body)
    indexes, error = _checkbox_line_indexes(lines)
    if error is not None:
        return Checklist(error=error)
    items: list[ChecklistItem] = []
    for number, index in enumerate(indexes, start=1):
        match = _CHECKBOX_RE.match(lines[index])
        assert match is not None
        items.append(
            ChecklistItem(number=number, checked=match.group(2) != " ", text=match.group(3).strip())
        )
    return Checklist(items=items)


def check_items(body: str, items: list[int]) -> str:
    """Return ``body`` with only the lines of ``items`` changed from ``[ ]`` to ``[x]``.

    Line endings (LF / CRLF) are kept as they are.

    Args:
        body: The current Issue body.
        items: 1-based item numbers to check.

    Returns:
        The new body.

    Raises:
        ChecklistError: If the section cannot be read, an item does not exist, or an item is
            already checked.
    """
    lines = split_lines(body)
    indexes, error = _checkbox_line_indexes(lines)
    if error is not None:
        raise ChecklistError(error)
    raw_lines = body.split("\n")
    for number in items:
        if not 1 <= number <= len(indexes):
            raise ChecklistError(f"item {number} does not exist")
        index = indexes[number - 1]
        match = _CHECKBOX_RE.match(lines[index])
        assert match is not None
        if match.group(2) != " ":
            raise ChecklistError(f"item {number} is already checked")
        raw = raw_lines[index]
        prefix = match.group(1)
        raw_lines[index] = prefix + "[x]" + raw[len(prefix) + 3 :]
    new_body = "\n".join(raw_lines)
    verify_only_items_changed(body, new_body, items)
    return new_body


def verify_only_items_changed(old: str, new: str, items: list[int]) -> None:
    """Confirm that ``new`` differs from ``old`` only by checking the lines of ``items``.

    Raises:
        ChecklistError: If any other line differs.
    """
    old_lines = old.split("\n")
    new_lines = new.split("\n")
    if len(old_lines) != len(new_lines):
        raise ChecklistError("line count changed")
    indexes, error = _checkbox_line_indexes(split_lines(old))
    if error is not None:
        raise ChecklistError(error)
    allowed = {indexes[number - 1] for number in items if 1 <= number <= len(indexes)}
    for index, (before, after) in enumerate(zip(old_lines, new_lines, strict=True)):
        if before == after:
            continue
        expected = before.replace("[ ]", "[x]", 1)
        if index not in allowed or after != expected:
            raise ChecklistError(f"unexpected change on line {index + 1}")
    changed = {i for i, (a, b) in enumerate(zip(old_lines, new_lines, strict=True)) if a != b}
    if changed != allowed:
        raise ChecklistError("not every requested item was checked")

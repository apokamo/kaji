"""Decision of ``## When it can be checked`` (Issue #546).

The format source of truth is ``docs/dev/workflow_completion_criteria.md`` § Check timing
formats. The state of referenced Issues and Releases is passed in as callables, so this module
stays pure.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

from kaji_harness.scripts.maintainer_sweep.models import (
    LineStatus,
    Timing,
    TimingLine,
    TimingStatus,
)
from kaji_harness.scripts.maintainer_sweep.sections import (
    TIMING_HEADINGS,
    find_sections,
    split_lines,
)

#: Returns ``True`` if the Issue is closed, ``False`` if open, ``None`` if it does not exist.
IssueClosedResolver = Callable[[int], bool | None]
#: Returns ``True`` if the Release of the tag is published (not a draft).
ReleaseResolver = Callable[[str], bool]

_ANNOTATION_RE = re.compile(r"（[^（）]*）$")
_IMMEDIATE_RE = re.compile(r"^- 即時$")
_DATE_RE = re.compile(r"^- 日付: (\d{4}-\d{2}-\d{2}) 以降$")
_CLOSE_RE = re.compile(r"^- close: #(\d+) の close の後$")
_RELEASE_RE = re.compile(r"^- release: (v\d+\.\d+\.\d+) の後$")
_OTHER_RE = re.compile(r"^- その他: (.+)$")


def judge_line(
    text: str,
    today: date,
    issue_closed: IssueClosedResolver,
    release_published: ReleaseResolver,
) -> TimingLine:
    """Decide one condition line.

    Args:
        text: The bullet line (``- ...``).
        today: The date used for ``日付:``.
        issue_closed: Resolver for ``close: #<n>``.
        release_published: Resolver for ``release: vX.Y.Z``.

    Returns:
        The decided line. ``その他:`` and unreadable lines are ``unknown``.
    """
    stripped = _ANNOTATION_RE.sub("", text.rstrip()).rstrip()
    if _IMMEDIATE_RE.match(stripped):
        return TimingLine(text=text, form="immediate", status="due")
    if match := _DATE_RE.match(stripped):
        try:
            threshold = date.fromisoformat(match.group(1))
        except ValueError:
            return TimingLine(text=text, form="unreadable", status="unknown", detail="bad date")
        status: LineStatus = "due" if today >= threshold else "not_yet"
        return TimingLine(text=text, form="date", status=status, detail=f"today={today}")
    if match := _CLOSE_RE.match(stripped):
        number = int(match.group(1))
        closed = issue_closed(number)
        if closed is None:
            return TimingLine(
                text=text, form="close", status="unknown", detail=f"#{number} not found"
            )
        state = "closed" if closed else "open"
        return TimingLine(
            text=text,
            form="close",
            status="due" if closed else "not_yet",
            detail=f"#{number} is {state}",
        )
    if match := _RELEASE_RE.match(stripped):
        tag = match.group(1)
        published = release_published(tag)
        return TimingLine(
            text=text,
            form="release",
            status="due" if published else "not_yet",
            detail=f"{tag} {'published' if published else 'not published'}",
        )
    if _OTHER_RE.match(stripped):
        return TimingLine(text=text, form="other", status="unknown", detail="decided by LLM")
    return TimingLine(text=text, form="unreadable", status="unknown", detail="unreadable line")


def is_standard_line(text: str) -> bool:
    """Return whether ``text`` matches one of the formats of the source of truth.

    ``kaji close finish`` writes follow-ups with the same decision as this reader.
    """
    return judge_line(text, date.min, lambda _: None, lambda _: False).form != "unreadable"


def judge_timing(
    body: str,
    today: date,
    issue_closed: IssueClosedResolver,
    release_published: ReleaseResolver,
) -> Timing:
    """Decide the timing section of a follow-up body.

    Args:
        body: The Issue body.
        today: The date used for ``日付:``.
        issue_closed: Resolver for ``close: #<n>``.
        release_published: Resolver for ``release: vX.Y.Z``.

    Returns:
        ``unspecified`` without a section or condition lines, ``unknown`` for a duplicated
        section, otherwise the AND of the lines (any ``not_yet`` → ``not_yet``, all ``due`` →
        ``due``, else ``unknown``).
    """
    lines = split_lines(body)
    sections = find_sections(lines, TIMING_HEADINGS)
    if not sections:
        return Timing(status="unspecified", detail="no timing section")
    if len(sections) > 1:
        return Timing(status="unknown", detail="duplicated timing section")
    first, end = sections[0]
    bullets = [line for line in lines[first:end] if line.startswith("- ")]
    if not bullets:
        return Timing(status="unspecified", detail="no condition line")
    judged = [judge_line(line, today, issue_closed, release_published) for line in bullets]
    statuses = {line.status for line in judged}
    if "not_yet" in statuses:
        overall: TimingStatus = "not_yet"
    elif statuses == {"due"}:
        overall = "due"
    else:
        overall = "unknown"
    return Timing(status=overall, lines=judged)

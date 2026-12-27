"""Update an Issue body and tell what state it is in afterwards (Issue #713, #800)."""

from __future__ import annotations

from typing import Literal

from kaji_harness.providers import IssueProvider
from kaji_harness.providers.context import set_pr_note_line
from kaji_harness.providers.github import GitHubProviderError

BodyState = Literal["updated", "not_updated", "unconfirmed"]


def update_issue_body(
    provider: IssueProvider, issue_id: str, *, before: str, after: str
) -> tuple[BodyState, str | None]:
    """Replace the Issue body and decide the result from the body that GitHub has afterwards.

    ``edit_issue`` also raises when only its read-back fails after a successful update, so an
    exception alone never means "not updated".

    Args:
        provider: Active provider implementation.
        issue_id: Normalized Issue ID.
        before: The body that the change was made from.
        after: The new body.

    Returns:
        The state of the body, and the error message (``None`` when it is updated).
    """
    error = "the Issue body is not the expected one after the update"
    current: str | None = None
    try:
        current = provider.edit_issue(issue_id, body=after).body
    except GitHubProviderError as exc:
        error = str(exc)
    if current != after:
        try:
            current = provider.view_issue(issue_id).body
        except GitHubProviderError as exc:
            return "unconfirmed", f"{error}; reading the Issue body again failed: {exc}"
    if current == after:
        return "updated", None
    return ("not_updated" if current == before else "unconfirmed"), error


def set_pr_note(provider: IssueProvider, issue_id: str, pr_number: str) -> tuple[str, str | None]:
    """Set the PR line of the NOTE at the top of the Issue body.

    Args:
        provider: Active provider implementation.
        issue_id: Normalized Issue ID.
        pr_number: PR number from ``parse_pr_number``.

    Returns:
        ``added`` / ``updated`` / ``unchanged`` / ``not_updated`` / ``unconfirmed``, and the error
        message (``None`` on success).
    """
    try:
        before = provider.view_issue(issue_id).body
        update = set_pr_note_line(before, pr_number)
    except (GitHubProviderError, ValueError) as exc:
        return "not_updated", str(exc)
    if update.result == "unchanged":
        return update.result, None
    state, error = update_issue_body(provider, issue_id, before=before, after=update.body)
    return (update.result if state == "updated" else state), error

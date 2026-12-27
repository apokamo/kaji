"""Update an Issue body and tell what state it is in afterwards (Issue #713, #800)."""

from __future__ import annotations

from typing import Literal

from kaji_harness.providers import IssueProvider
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

"""Small tests: contract of the bundled ``/kaji-onboard`` skill (Issue #672)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kaji_harness.distribution._builder import check_sources, load_allowlist

pytestmark = pytest.mark.small

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude" / "skills" / "kaji-onboard" / "SKILL.md"
_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _flat() -> str:
    """The skill text with line breaks folded, so that phrases may wrap."""
    return " ".join(_text().split())


def test_frontmatter_names_the_skill() -> None:
    match = re.match(r"---\nname: (\S+)\ndescription: (.+?)\n---\n", _text(), re.S)
    assert match is not None
    assert match.group(1) == "kaji-onboard"
    assert "approve" in match.group(2)


@pytest.mark.parametrize(
    "target", ["../_shared/project-procedures.md", "../_shared/output-language.md"]
)
def test_links_the_shared_rules(target: str) -> None:
    assert target in _LINK_RE.findall(_text())


@pytest.mark.parametrize(
    "phrase",
    [
        # preconditions
        "If `.kaji/config.toml` does not exist, write nothing",
        # approval and declines
        "Before approval, write nothing.",
        "Write only the changes the user approved.",
        "If the user declines everything, change nothing.",
        "Never commit or push.",
        # no change when already resolved
        "If `test` and `commit` are `resolved` and there is no `conflict`, report `No changes.`",
        # unknown and conflict
        "For an `unknown` category, ask the user.",
        "For a `conflict`, show both sources and let the user choose.",
        "Never invent a procedure.",
        "Do not choose for the user.",
        # things never written
        "Never change build or quality gate settings",
        "Never change custom skills",
        "Never create a new document that duplicates an existing one",
        # changed target after the proposal
        "survey again",
        # end report handed to INSTALL.md
        "Final state of the required procedures",
        "Changed files",
        "do not commit, create an Issue, or start the first `kaji run`",
        "is reported as `not defined` and is never a reason to stop",
    ],
)
def test_rules_are_written(phrase: str) -> None:
    assert phrase in _flat()


@pytest.mark.parametrize("category", ["develop", "test", "commit", "worktree"])
def test_names_the_four_categories(category: str) -> None:
    assert f"`{category}`" in _text()


@pytest.mark.parametrize("state", ["resolved", "proposable", "unknown", "conflict"])
def test_names_the_four_states(state: str) -> None:
    assert f"`{state}`" in _text()


def test_install_md_is_not_linked_relatively() -> None:
    for link in _LINK_RE.findall(_text()):
        assert "INSTALL.md" not in link or link.startswith("https://"), link


def test_is_bundled() -> None:
    assert "kaji-onboard" in load_allowlist(ROOT).skills.include
    assert check_sources(ROOT) == []

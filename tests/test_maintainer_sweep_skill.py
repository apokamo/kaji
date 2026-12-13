"""Small tests: contract of the ``/kaji-maintainer-sweep`` skill with its script (Issue #546)."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from kaji_harness.scripts.maintainer_sweep.cli import create_parser

pytestmark = pytest.mark.small

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude" / "skills" / "kaji-maintainer-sweep" / "SKILL.md"
_PLACEHOLDER_RE = re.compile(r"<[^>]+>")


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _script_calls() -> list[list[str]]:
    calls: list[list[str]] = []
    for line in _text().splitlines():
        if line.startswith("$MS "):
            command = _PLACEHOLDER_RE.sub("x", line.removeprefix("$MS ")).split(" #")[0]
            calls.append(shlex.split(command))
    return calls


def test_frontmatter_names_the_skill() -> None:
    match = re.match(r"---\nname: (\S+)\ndescription: (.+?)\n---\n", _text(), re.S)
    assert match is not None
    assert match.group(1) == "kaji-maintainer-sweep"
    assert "approval" in match.group(2)


def test_entry_point_is_the_script_module() -> None:
    assert 'MS="python -m kaji_harness.scripts.maintainer_sweep"' in _text()


def test_every_documented_call_parses() -> None:
    calls = _script_calls()
    assert {call[0] for call in calls} == {"collect", "table", "apply"}
    for call in calls:
        create_parser().parse_args(call)


def test_apply_requires_approved_plan_sha() -> None:
    with pytest.raises(SystemExit):
        create_parser().parse_args(["apply", "--sweep", "s-1"])
    apply = [call for call in _script_calls() if call[0] == "apply"]
    assert apply and all("--approved-plan-sha" in call for call in apply)


@pytest.mark.parametrize(
    "phrase",
    [
        "Before approval, write nothing to GitHub and nothing to tracked files.",
        "Never print secret values",
        "Never run an operation that writes to an external service or costs money.",
        "Do not investigate incidents and do not start `/kaji-incident-cycle`.",
        "Do not read Issues whose time has not come",
        "Never create or use a way to write without approval.",
        "No verdict marker in the comments.",
        "do not ask the maintainer during the sweep",
        "always write it in `alternative`",
        "Never resume with `collect`",
    ],
)
def test_absolute_rules_are_written(phrase: str) -> None:
    assert phrase in _text()


def test_codex_discovery_link_points_to_canonical() -> None:
    link = ROOT / ".agents" / "skills" / "kaji-maintainer-sweep"
    assert link.is_symlink()
    assert link.resolve() == SKILL.parent.resolve()

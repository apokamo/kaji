"""PR を扱う skill が、PR の決め方を持たず ``kaji issue resolve-pr`` に任せること（Issue #816）。

以前は skill の bash が ``kaji pr list … .[0]`` で PR を選び、別の branch の PR を扱いえた。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"


@pytest.mark.parametrize("name", ["kaji-review", "kaji-pr-fix", "kaji-pr-verify"])
def test_the_pr_comes_from_the_context_or_the_command(name: str) -> None:
    text = (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    (rule,) = re.findall(r"^.*\*\*Identify the PR\*\*.*?(?=\n\n|\n\d+\. |\n#)", text, re.M | re.S)
    flat = " ".join(rule.split())
    assert "`[pr_id]` and `[pr_ref]` from the context variables" in flat
    assert "`kaji issue resolve-pr [issue_id]`" in flat
    assert "`ABORT`" in flat
    assert not re.search(r"\b(kaji|gh) pr list\b", text)


@pytest.mark.parametrize(
    ("name", "placeholder"),
    [
        ("kaji-pr-fix", "[pr_id]"),
        ("kaji-pr-verify", "[pr_id]"),
        ("kaji-pr-verify", "[pr_ref]"),
        # kaji-i-pr は、作った PR の番号と URL を ``kaji issue create-pr`` の JSON から
        # そのまま報告するため、placeholder を使わない（Issue #815）。
    ],
)
def test_the_skill_uses_the_underscore_placeholder(name: str, placeholder: str) -> None:
    text = (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    assert placeholder in text, f"{name}: missing placeholder {placeholder!r}"

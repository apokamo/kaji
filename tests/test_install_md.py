"""Small tests: contract of the root ``INSTALL.md`` that an AI agent follows before kaji is installed (Issue #672)."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from kaji_harness.commands.parser import create_parser

pytestmark = pytest.mark.small

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "INSTALL.md"
_KANA_RE = re.compile(r"[぀-ヿ]")
_FENCE_RE = re.compile(r"^```[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
_PLACEHOLDER_RE = re.compile(r"<[^>]+>")
_SHARED_STAGING = "git add .kaji .claude .agents .kaji-artifacts/.gitignore"


def _text() -> str:
    return INSTALL.read_text(encoding="utf-8")


def _code_lines() -> list[str]:
    lines: list[str] = []
    for block in _FENCE_RE.findall(_text()):
        lines.extend(line.strip() for line in block.splitlines())
    return lines


def _section(heading_fragment: str) -> str:
    """The body of the ``##`` section whose heading contains ``heading_fragment``."""
    text = _text()
    start = next(
        m.end()
        for m in re.finditer(r"^## .*$", text, re.MULTILINE)
        if heading_fragment in m.group(0)
    )
    following = re.search(r"^## ", text[start:], re.MULTILINE)
    return text[start : start + following.start()] if following else text[start:]


def test_exists_in_english() -> None:
    assert INSTALL.is_file()
    assert _KANA_RE.search(_text()) is None


def test_every_kaji_command_in_code_blocks_parses() -> None:
    calls = [line for line in _code_lines() if line.startswith("kaji ")]
    assert calls
    for line in calls:
        command = _PLACEHOLDER_RE.sub("x", line).split(" #")[0]
        args = shlex.split(command)[1:]
        if args == ["--version"]:
            continue
        create_parser().parse_args(args)


@pytest.mark.parametrize(
    "command",
    [
        "uv tool install kaji",
        "kaji init --dry-run",
        "kaji init --profile",
        "kaji doctor",
        "kaji run .kaji/wf/official/dev.yaml",
        "kaji-onboard",
        "uv tool upgrade kaji",
        _SHARED_STAGING,
    ],
)
def test_guides_the_whole_path(command: str) -> None:
    assert command in _text()


@pytest.mark.parametrize("action", ["labels", "commit", "push", "Issue", "`kaji run`"])
def test_approval_points_list_every_external_change(action: str) -> None:
    assert action in _section("Approval points")


def test_does_not_install_a_plugin() -> None:
    lowered = _text().lower()
    assert "plugin install" not in lowered
    assert "/plugin" not in lowered
    assert "marketplace" not in lowered


def test_links_are_absolute() -> None:
    links = _LINK_RE.findall(_text())
    assert links
    assert all(link.startswith("https://") for link in links), links


def test_procedure_gate_stops_before_commit_issue_and_run() -> None:
    text = _text()
    gate = " ".join(_section("procedure gate").split())
    assert text.index("procedure gate") < text.index(_SHARED_STAGING)
    assert "`test` and `commit`" in gate
    assert "do not commit, push, create an Issue, or start `kaji run`" in gate, (
        "an unresolved required procedure must stop before every later external change"
    )
    assert "To resume" in gate
    assert "a `WARN` on `agents-md` alone does not stop you" in gate
    assert "CLAUDE.md" in gate


def test_staging_is_limited_to_shared_files_and_reported_documents() -> None:
    adds = [line for line in _code_lines() if "git add" in line]
    assert _SHARED_STAGING in adds
    for line in adds:
        assert "AGENTS.md" not in line and "CLAUDE.md" not in line, line
        assert " -A" not in line, line
        assert not re.search(r"git add(\s+--)?\s+\.(\s|$)", line), line
    assert 'git status --porcelain -- "$f"' in _text()
    assert "git diff --cached --stat" in _text()


_SURVEY_CHECK = (
    "git diff --cached --name-only",
    "git status --porcelain -- .kaji .claude .agents .kaji-artifacts AGENTS.md CLAUDE.md",
)
_STAGING_GUARD = (
    "git diff --cached --quiet",
    "git diff --quiet -- .kaji .claude .agents .kaji-artifacts",
)


def _commands(section: str) -> list[str]:
    """Commands (comments removed) in the code blocks of one ``##`` section."""
    lines: list[str] = []
    for block in _FENCE_RE.findall(section):
        lines.extend(line.split(" #")[0].strip() for line in block.splitlines())
    return lines


def test_survey_stops_on_uncommitted_changes_before_anything_is_written() -> None:
    text = _text()
    survey = _section("Survey")
    for command in _SURVEY_CHECK:
        assert command in _commands(survey)
        assert command in _commands(_section("Non-interactive example"))
    prose = " ".join(survey.split())
    assert "If either command prints anything" in prose
    assert "stop" in prose and "do not do it yourself" in prose
    assert text.index("**Uncommitted changes?**") < text.index("## 3. Install kaji")


@pytest.mark.parametrize("heading", ["Review and commit", "Non-interactive example"])
def test_staging_guard_runs_before_every_shared_git_add(heading: str) -> None:
    commands = [c for c in _commands(_section(heading)) if c]
    add = commands.index(_SHARED_STAGING)
    for guard in _STAGING_GUARD:
        assert guard in commands[:add], (heading, guard)


_COMMIT_GATE = "<commit gate>"
_ADOPT_COMMIT = 'git commit -m "chore: adopt kaji"'


@pytest.mark.parametrize("heading", ["Review and commit", "Non-interactive example"])
def test_commit_gate_runs_after_staging_and_before_the_adoption_commit(heading: str) -> None:
    """The resolved ``commit`` gate runs before the adoption commit (PR #681 review Finding 1)."""
    commands = [c for c in _commands(_section(heading)) if c]
    gate = commands.index(_COMMIT_GATE)
    assert commands.index(_SHARED_STAGING) < gate < commands.index(_ADOPT_COMMIT), heading


def test_commit_gate_stops_on_failure_and_is_skipped_only_by_an_explicit_exemption() -> None:
    prose = " ".join(_section("Review and commit").split())
    assert "run the `commit` gate" in prose
    assert "exits non-zero or changes any file, stop" in prose
    assert "do not commit" in prose
    assert "explicitly exempt" in prose
    gate = " ".join(_section("procedure gate").split())
    assert "section 8 runs it before the commit" in gate


def test_every_issue_create_example_sets_one_type_label() -> None:
    creates = [line for line in _code_lines() if line.startswith("kaji issue create")]
    assert len(creates) == 2
    for line in creates:
        args = shlex.split(_PLACEHOLDER_RE.sub("x", line).split(" #")[0])
        labels = [args[i + 1] for i, arg in enumerate(args) if arg == "--label"]
        assert len(labels) == 1 and labels[0].startswith("type:"), line
    prose = " ".join(_section("Create the first Issue").split())
    assert "exactly one `type:` label" in prose
    assert "`review-ready`" in prose


def test_adopted_repository_skips_the_empty_commit() -> None:
    text = " ".join(_text().split())
    assert "skip section 8 unless you changed documents with approval" in text
    assert "If nothing is staged" in text
    assert "skip the commit and the push and go on to section 9" in text

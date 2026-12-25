"""Tests for the ``kaji-`` skill prefix migration (Issue #669).

Small: the harness contracts that name skills (``NON_RESUMABLE_SKILLS``, the watch-triage
launch command, CLI guidance strings) and the impact-detection regexes published in the
CHANGELOG BREAKING entry.

Medium: static checks over the repository files (skill directories, frontmatter, Codex
links, workflow YAML ``skill:`` resolution, leftover old names in skills / docs, and old
slash commands in ``kaji_harness/`` string literals).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import yaml

from kaji_harness.issue_start import ReportFacts, ReportIdentity, render_report
from kaji_harness.models import Verdict
from kaji_harness.recovery.models import NON_RESUMABLE_SKILLS
from kaji_harness.skill import validate_skill_exists
from kaji_harness.watch.herdr import triage_command
from kaji_harness.watch.service import SERIES_RETRY_NOTE

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = PROJECT_ROOT / ".claude" / "skills"
AGENTS_SKILLS_DIR = PROJECT_ROOT / ".agents" / "skills"
WORKFLOW_PATHS = sorted((PROJECT_ROOT / ".kaji" / "wf").rglob("*.yaml"))

#: vendored skill (kept identical to upstream, not renamed) and internal material.
UNPREFIXED_SKILL_DIRS = frozenset({"show-and-grill", "_shared"})

#: Old official skill names that are not common English words (design 方針 1 ``OLD_NAMES``).
OLD_SKILL_NAMES: tuple[str, ...] = (
    "baseline-precheck",
    "grill-me",
    "herdr-kaji-launch",
    "i-dev-final-check",
    "i-doc-final-check",
    "i-doc-fix",
    "i-doc-review",
    "i-doc-update",
    "i-doc-verify",
    "i-pr",
    "incident-cycle",
    "incident-fix",
    "incident-investigate",
    "incident-report",
    "incident-review",
    "incident-verify",
    "issue-close",
    "issue-create",
    "issue-design",
    "issue-fix-code",
    "issue-fix-design",
    "issue-fix-ready",
    "issue-implement",
    "issue-review-code",
    "issue-review-design",
    "issue-review-ready",
    "issue-small-change-execute",
    "issue-small-change-review",
    "issue-start",
    "issue-verify-code",
    "issue-verify-design",
    "maintainer-sweep",
    "pr-fix",
    "pr-verify",
    "release-starter",
    "review-cycle",
    "review-poll",
    "review-starter-update",
    "run-watched",
    "series-create",
    "update-starter",
    "watch-triage",
)
#: Old official skill names that are also common English words.
GENERIC_OLD_SKILL_NAMES: tuple[str, ...] = ("review", "release")

#: Old names that are also workflow step IDs, CLI subcommands, or persisted identifiers.
#: Only their skill-name positions (``skill:``, frontmatter ``name:``, slash command,
#: ``skills/`` path) are checked mechanically; backtick mentions are triaged by hand.
AMBIGUOUS_OLD_SKILL_NAMES = frozenset(
    {
        "pr-fix",
        "pr-verify",
        "review-poll",
        "update-starter",
        "review-starter-update",
        "release-starter",
        "baseline-precheck",
        "watch-triage",
        "incident-cycle",
        "run-watched",
    }
)

_OLD_ALTERNATION = "|".join(OLD_SKILL_NAMES)
#: Impact detection (2): specific old names in any form (same expression as the CHANGELOG).
SPECIFIC_OLD_NAME_PATTERN = rf"(^|[^A-Za-z0-9_-])({_OLD_ALTERNATION})([^A-Za-z0-9_-]|$)"
#: Impact detection (3): generic old names at every position where a name is written.
GENERIC_OLD_NAME_PATTERN = (
    r"(skill|name): *[\"']?(review|release)[\"']? *(#.*)?$"
    r"|(^|[^A-Za-z0-9_./-])/(review|release)([^A-Za-z0-9_-]|$)"
    r"|skills/(review|release)([^A-Za-z0-9_-]|$)"
    r"|`(review|release)`"
)
SPECIFIC_OLD_NAME_RE = re.compile(SPECIFIC_OLD_NAME_PATTERN)
GENERIC_OLD_NAME_RE = re.compile(GENERIC_OLD_NAME_PATTERN)

_STEP_ID_POSITION_RES = (
    re.compile(r"^\s*-?\s*id:\s*[\"']?(?P<name>[a-z0-9-]+)"),
    re.compile(r"^\s*[A-Z][A-Z0-9_]*:\s*[\"']?(?P<name>[a-z0-9-]+)[\"']?\s*(#.*)?$"),
    re.compile(r"--(?:from|before)[ =](?P<name>[a-z0-9-]+)"),
    re.compile(r"step=(?P<name>[a-z0-9-]+)"),
)


def is_step_id_position(line: str, name: str) -> bool:
    """Return whether ``name`` appears in ``line`` at a workflow step-ID position.

    Step-ID positions are kept by the migration (step IDs do not change): the YAML ``id:``
    value, an ``on:`` transition target, ``--from`` / ``--before`` arguments and the
    ``step=<id>`` verdict marker.

    Args:
        line: One line of a candidate hit.
        name: The old name found in the line.

    Returns:
        True when the line names ``name`` as a step ID.
    """
    return any(
        match.group("name") == name for rx in _STEP_ID_POSITION_RES for match in rx.finditer(line)
    )


def _new_name(old: str) -> str:
    return old if old.startswith("kaji-") else f"kaji-{old}"


# ---------------------------------------------------------------------------
# Small
# ---------------------------------------------------------------------------


@pytest.mark.small
class TestHarnessContracts:
    """Harness constants and guidance strings use the new skill names."""

    def test_non_resumable_skills_use_new_names(self) -> None:
        assert NON_RESUMABLE_SKILLS == frozenset(
            {"kaji-issue-start", "kaji-i-pr", "kaji-issue-close"}
        )

    def test_triage_command_launches_kaji_watch_triage(self) -> None:
        command = triage_command(Path("/tmp/event.json"))
        assert "/kaji-watch-triage /tmp/event.json" in command
        assert "'/watch-triage" not in command

    def test_series_retry_note_names_kaji_run_watched(self) -> None:
        assert "/kaji-run-watched" in SERIES_RETRY_NOTE
        assert " /run-watched" not in SERIES_RETRY_NOTE

    def test_issue_start_report_names_kaji_issue_close(self) -> None:
        facts = ReportFacts(
            issue_id="669",
            issue_ref="#669",
            identity=ReportIdentity(branch="feat/669", directory="../kaji-feat-669"),
            remote="origin",
            base="main",
            base_sha="0123456",
            reused=False,
            venv="created",
            overlay="created",
            note_added=True,
            local_ahead=0,
        )
        verdict = Verdict(status="PASS", reason="r", evidence="e", suggestion="")
        report = render_report(facts, verdict)
        assert "`/kaji-issue-close 669`" in report
        assert "`/issue-close" not in report


@pytest.mark.small
class TestImpactDetectionPatterns:
    """The impact-detection expressions (design 方針 1 (2)(3)) find every written form."""

    @pytest.mark.parametrize(
        "line",
        [
            "/issue-start 123",
            "skill: issue-start",
            'skill: "issue-start"',
            "name: issue-start",
            "Run `issue-start` first.",
            ".claude/skills/issue-start/SKILL.md",
            ".agents/skills/i-pr",
        ],
    )
    def test_specific_old_name_detected(self, line: str) -> None:
        assert SPECIFIC_OLD_NAME_RE.search(line)

    @pytest.mark.parametrize(
        "line",
        [
            "skill: 'review'",
            'skill: "review" # comment',
            "name: release",
            ".claude/skills/review/SKILL.md",
            ".agents/skills/release",
            "Use `review` or `release`.",
            "| `release` |",
            "/review",
        ],
    )
    def test_generic_old_name_detected(self, line: str) -> None:
        assert GENERIC_OLD_NAME_RE.search(line)

    @pytest.mark.parametrize(
        "line",
        [
            "/kaji-issue-start 123",
            "skill: kaji-issue-start",
            "skill: kaji-review",
            "`kaji-review`",
            "reviews",
            "see /releases",
            "id: review-design",
            "PASS: review-design",
        ],
    )
    def test_new_names_and_other_words_not_detected(self, line: str) -> None:
        assert not SPECIFIC_OLD_NAME_RE.search(line)
        assert not GENERIC_OLD_NAME_RE.search(line)

    @pytest.mark.parametrize(
        "line",
        [
            "  - id: review-poll",
            "      PASS: review-poll",
            "kaji run .kaji/wf/official/dev.yaml 12 --from review-poll --before close",
            "<!-- kaji-verdict: step=review-poll status=PASS -->",
        ],
    )
    def test_step_id_candidates_are_classified_as_kept(self, line: str) -> None:
        assert SPECIFIC_OLD_NAME_RE.search(line)
        assert is_step_id_position(line, "review-poll")

    def test_skill_position_is_not_a_step_id(self) -> None:
        assert not is_step_id_position("    skill: review-poll", "review-poll")
        assert not is_step_id_position("Run /review-poll now.", "review-poll")


# ---------------------------------------------------------------------------
# Medium
# ---------------------------------------------------------------------------


def _skill_dirs() -> list[Path]:
    return sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())


def _frontmatter_name(skill_md: Path) -> str | None:
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    end = text.index("\n---", 4)
    data = yaml.safe_load(text[4:end])
    name = data.get("name") if isinstance(data, dict) else None
    return name if isinstance(name, str) else None


def _workflow_skill_steps() -> list[tuple[Path, str, str, str]]:
    """Return ``(path, step_id, skill, agent)`` for every skill step of every workflow YAML."""
    steps: list[tuple[Path, str, str, str]] = []
    for path in WORKFLOW_PATHS:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for step in data.get("steps", []):
            if isinstance(step, dict) and isinstance(step.get("skill"), str):
                steps.append((path, str(step["id"]), step["skill"], str(step.get("agent", ""))))
    return steps


#: Files that describe the current product (history such as CHANGELOG, past designs, ADRs
#: and RFCs is excluded, as are tests, which quote old names on purpose).
def _current_text_files() -> list[Path]:
    roots = [
        PROJECT_ROOT / ".claude",
        PROJECT_ROOT / ".kaji" / "wf",
        PROJECT_ROOT / "docs",
    ]
    files = [
        PROJECT_ROOT / "AGENTS.md",
        PROJECT_ROOT / "README.md",
        PROJECT_ROOT / "README.ja.md",
        PROJECT_ROOT / "llms.txt",
    ]
    for root in roots:
        for path in root.rglob("*"):
            rel = path.relative_to(PROJECT_ROOT).parts
            if not path.is_file() or path.suffix not in {".md", ".yaml", ".yml", ".toml"}:
                continue
            if rel[:2] in {("docs", "adr"), ("docs", "rfc")}:
                continue
            if len(rel) > 2 and rel[:3] == (".claude", "skills", "show-and-grill"):
                continue
            files.append(path)
    return sorted(files)


#: Persisted identifiers and non-skill names that legitimately keep an old spelling.
#: Each entry: (regex on the line, reason).
KEPT_IDENTIFIER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"kaji\.review-poll\.approval"), "persisted evidence kind"),
    (re.compile(r"kaji pr review-poll|\[kaji, pr, review-poll\]"), "CLI subcommand"),
    (re.compile(r"_watch/run-watched"), "persisted artifact directory"),
    (re.compile(r"\bissue-close(\.ja)?\.md\b"), "guide of the `kaji close` command (Issue #721)"),
    (re.compile(r"prog=\"baseline-precheck\""), "argparse prog name"),
    (
        re.compile(r"_watch/maintainer-sweep"),
        "persisted artifact directory, not a skill name (kept unchanged by review Finding 6)",
    ),
    (
        re.compile(r"^  incident-review:\s*(#.*)?$|cycle `incident-review`"),
        "workflow cycle name (cycle_counts key), not a skill name (kept unchanged by review"
        " Finding 6)",
    ),
)


def _is_kept(line: str, name: str) -> bool:
    if is_step_id_position(line, name):
        return True
    return any(rx.search(line) for rx, _reason in KEPT_IDENTIFIER_PATTERNS)


_SKILL_POSITION_TEMPLATES = (
    r"(skill|name): *[\"']?({names})[\"']? *(#.*)?$",
    r"(^|[^A-Za-z0-9_./-])/({names})([^A-Za-z0-9_-]|$)",
    r"skills/({names})([^A-Za-z0-9_-]|$)",
)


@pytest.mark.medium
class TestRenameConsistency:
    """Repository files are migrated to the ``kaji-`` names (Issue #669)."""

    def test_every_executable_skill_is_prefixed(self) -> None:
        bad = [
            p.name
            for p in _skill_dirs()
            if p.name not in UNPREFIXED_SKILL_DIRS and not p.name.startswith("kaji-")
        ]
        assert bad == []

    def test_frontmatter_name_matches_directory(self) -> None:
        mismatched = []
        for skill_dir in _skill_dirs():
            skill_md = skill_dir / "SKILL.md"
            if skill_dir.name == "_shared" or not skill_md.is_file():
                continue
            if _frontmatter_name(skill_md) != skill_dir.name:
                mismatched.append(skill_dir.name)
        assert mismatched == []

    def test_old_skill_directories_are_gone(self) -> None:
        left = [
            name
            for name in (*OLD_SKILL_NAMES, *GENERIC_OLD_SKILL_NAMES)
            if (SKILLS_DIR / name).exists() or (AGENTS_SKILLS_DIR / name).is_symlink()
        ]
        assert left == []

    def test_codex_links_resolve_to_same_name(self) -> None:
        broken = []
        for link in sorted(AGENTS_SKILLS_DIR.iterdir()):
            target = (SKILLS_DIR / link.name).resolve()
            if not link.is_symlink() or link.resolve() != target or not target.is_dir():
                broken.append(link.name)
        assert broken == []

    def test_codex_link_set_is_unchanged_one_to_one(self) -> None:
        """Only the links that existed before are re-pointed (none added or removed)."""
        expected_old = {
            "_shared",
            "grill-me",
            "herdr-kaji-launch",
            "i-dev-final-check",
            "i-doc-final-check",
            "i-doc-fix",
            "i-doc-review",
            "i-doc-update",
            "i-doc-verify",
            "i-pr",
            "incident-fix",
            "incident-investigate",
            "incident-report",
            "incident-review",
            "incident-verify",
            "issue-close",
            "issue-create",
            "issue-design",
            "issue-fix-code",
            "issue-fix-design",
            "issue-fix-ready",
            "issue-implement",
            "issue-review-code",
            "issue-review-design",
            "issue-review-ready",
            "issue-small-change-execute",
            "issue-small-change-review",
            "issue-start",
            "issue-verify-code",
            "issue-verify-design",
            "kaji-run-verify",
            "maintainer-sweep",
            "pr-fix",
            "pr-verify",
            "release",
            "release-starter",
            "review",
            "review-starter-update",
            "run-watched",
            "show-and-grill",
            "update-starter",
            "watch-triage",
        }
        expected = {
            name if name in UNPREFIXED_SKILL_DIRS else _new_name(name) for name in expected_old
        }
        # The one new skill of #669 (review Finding 2: dev-small's prepare step, tier routine,
        # which resolves to codex) gets its own link; no old link is added or removed.
        expected.add("kaji-worktree-prepare")
        # Skills added after the rename.
        expected.add("kaji-issue-policy-check")
        assert {p.name for p in AGENTS_SKILLS_DIR.iterdir()} == expected

    def test_workflow_skills_resolve(self) -> None:
        steps = _workflow_skill_steps()
        assert steps
        for path, step_id, skill, agent in steps:
            assert skill.startswith("kaji-"), f"{path.name}:{step_id} uses {skill}"
            validate_skill_exists(skill, PROJECT_ROOT, ".claude/skills")
            if agent == "codex":
                validate_skill_exists(skill, PROJECT_ROOT, ".agents/skills")

    def test_no_specific_old_names_in_current_files(self) -> None:
        unambiguous = [n for n in OLD_SKILL_NAMES if n not in AMBIGUOUS_OLD_SKILL_NAMES]
        rx = re.compile(rf"(^|[^A-Za-z0-9_-])({'|'.join(unambiguous)})([^A-Za-z0-9_-]|$)")
        hits = []
        for path in _current_text_files():
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for match in rx.finditer(line):
                    if not _is_kept(line, match.group(2)):
                        hits.append(f"{path.relative_to(PROJECT_ROOT)}:{i}: {line.strip()}")
                        break
        assert hits == [], "old skill names remain:\n" + "\n".join(hits)

    def test_no_ambiguous_or_generic_old_names_at_skill_positions(self) -> None:
        names = "|".join([*sorted(AMBIGUOUS_OLD_SKILL_NAMES), *GENERIC_OLD_SKILL_NAMES])
        rxs = [re.compile(t.format(names=names)) for t in _SKILL_POSITION_TEMPLATES]
        hits = []
        for path in _current_text_files():
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if any(rx.search(line) for rx in rxs) and not any(
                    rx.search(line) for rx, _reason in KEPT_IDENTIFIER_PATTERNS
                ):
                    hits.append(f"{path.relative_to(PROJECT_ROOT)}:{i}: {line.strip()}")
        assert hits == [], "old skill names remain at skill positions:\n" + "\n".join(hits)


def _string_literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


@pytest.mark.medium
def test_no_old_slash_commands_in_harness_literals() -> None:
    names = "|".join([*OLD_SKILL_NAMES, *GENERIC_OLD_SKILL_NAMES])
    rx = re.compile(rf"(^|[^A-Za-z0-9_./-])/({names})([^A-Za-z0-9_-]|$)")
    hits = []
    for path in sorted((PROJECT_ROOT / "kaji_harness").rglob("*.py")):
        for lineno, value in _string_literals(path):
            if rx.search(value):
                hits.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno}: {value[:80]!r}")
    assert hits == [], "old slash commands remain in kaji_harness:\n" + "\n".join(hits)


def _find_breaking_669_section(text: str) -> str:
    """Return the CHANGELOG version section that holds the #669 BREAKING entry.

    The entry moves from the unreleased section to a version section at release time, so
    the section is found by its content, not by its heading. ``(#669)`` counts only inside
    the section's ``### BREAKING CHANGE`` subsection, so a mention under ``### Changed`` of a
    newer version does not match.
    """
    for body in text.split("\n## [")[1:]:
        subsections = body.split("\n### ")[1:]
        breaking = [s for s in subsections if s.startswith("BREAKING CHANGE\n")]
        if any("(#669)" in s for s in breaking):
            return "## [" + body
    pytest.fail("CHANGELOG.md has no BREAKING CHANGE entry for #669 in any version section")


def _breaking_669_section() -> str:
    return _find_breaking_669_section((PROJECT_ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


#: A newer version holds another Issue's BREAKING entry and mentions #669 only under Changed;
#: the #669 BREAKING entry is in the older version (review of #688, finding 1).
_CHANGELOG_WITH_LATER_MENTION = """# Changelog

## [0.40.0] - 2027-01-01

### BREAKING CHANGE

- **Something else breaks** (#999).

### Changed

- Follow-up wording for the renamed skills (#669).

## [0.31.0] - 2026-12-14

### BREAKING CHANGE

- **Every official skill is renamed** (#669).

### Added

- Something new (#673).
"""


@pytest.mark.small
class TestFindBreaking669Section:
    """The #669 entry is looked up inside ``### BREAKING CHANGE`` only (Issue #688)."""

    def test_mention_outside_breaking_in_a_newer_version_is_skipped(self) -> None:
        section = _find_breaking_669_section(_CHANGELOG_WITH_LATER_MENTION)
        assert section.startswith("## [0.31.0] - 2026-12-14")
        assert "**Every official skill is renamed** (#669)." in section

    def test_missing_entry_fails_with_the_cause(self) -> None:
        text = _CHANGELOG_WITH_LATER_MENTION.replace("renamed** (#669)", "renamed**")
        with pytest.raises(pytest.fail.Exception, match="no BREAKING CHANGE entry for #669"):
            _find_breaking_669_section(text)


@pytest.mark.medium
class TestChangelogBreaking:
    """The BREAKING entry carries the three elements of ADR 008 decision 2 (Issue #669)."""

    def test_breaking_entry_exists(self) -> None:
        section = _breaking_669_section()
        assert "### BREAKING CHANGE" in section
        assert "(#669)" in section

    def test_contract_impact_and_application_are_written(self) -> None:
        section = _breaking_669_section()
        for needle in (
            "What breaks",
            "How to tell if you are affected",
            "What to do",
            "Customised official skills",
            "Runs started with the old names",
            "not_applicable",
            "no_command",
        ):
            assert needle in section, needle

    def test_impact_commands_match_the_tested_expressions(self) -> None:
        """The published commands are the same expressions that the Small tests pin."""
        section = _breaking_669_section()
        assert f'git grep -nE "{SPECIFIC_OLD_NAME_PATTERN}"' in section
        assert "for n in " + " ".join(OLD_SKILL_NAMES) + " review release; do" in section
        # The Python pattern already escapes the double quote for the shell; escape the backticks.
        shell_generic = GENERIC_OLD_NAME_PATTERN.replace("`", "\\`")
        assert f'git grep -nE "{shell_generic}"' in section

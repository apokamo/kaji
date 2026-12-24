"""Small tests for ``kaji update`` (Issue #673): classification, manifest checks, and the plan."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath

import pytest
from pydantic import ValidationError

from kaji_harness.commands.parser import create_parser
from kaji_harness.distribution import Bundle, BundledFile
from kaji_harness.repo_init import (
    ConflictReason,
    Observation,
    ObservedKind,
    PathPlan,
    UpdateAction,
    UpdatePlan,
    bundle_manifest,
    check_bundle_manifest,
    check_bundle_paths,
    check_manifest_entries,
    classify_entry,
    is_managed_file,
    is_managed_link,
    new_manifest_text,
    render_manifest,
)
from kaji_harness.repo_init.manifest import ManifestFile, ManifestLink, RepoManifest

pytestmark = pytest.mark.small

OLD = "a" * 64
NEW = "b" * 64
OTHER = "c" * 64
WF = ".kaji/wf/official/dev.yaml"
LINK = ".agents/skills/kaji-x"
LINK_TARGET = "../../.claude/skills/kaji-x"

ABSENT = Observation(ObservedKind.ABSENT)
BAD_PARENT = Observation(ObservedKind.BAD_PARENT, detail=".claude/skills is not a directory")
DIRECTORY = Observation(ObservedKind.OTHER_KIND, detail="is a directory")


def _file(sha: str) -> Observation:
    return Observation(ObservedKind.MATCHING_KIND, value=sha)


Expected = tuple[UpdateAction, ConflictReason | None]


class TestClassifyFile:
    @pytest.mark.parametrize(
        ("old", "new", "current", "expected"),
        [
            # recorded and still bundled
            (OLD, NEW, _file(NEW), (UpdateAction.UNCHANGED, None)),
            (OLD, OLD, _file(OLD), (UpdateAction.UNCHANGED, None)),
            (OLD, NEW, _file(OLD), (UpdateAction.UPDATE, None)),
            (OLD, NEW, ABSENT, (UpdateAction.CONFLICT, ConflictReason.DELETED)),
            (OLD, NEW, _file(OTHER), (UpdateAction.CONFLICT, ConflictReason.EDITED)),
            (OLD, OLD, _file(OTHER), (UpdateAction.CONFLICT, ConflictReason.EDITED)),
            # recorded, no longer bundled
            (OLD, None, _file(OLD), (UpdateAction.REMOVE, None)),
            (OLD, None, ABSENT, (UpdateAction.UNCHANGED, None)),
            (OLD, None, _file(OTHER), (UpdateAction.CONFLICT, ConflictReason.EDITED)),
            # new in the bundle
            (None, NEW, ABSENT, (UpdateAction.ADD, None)),
            (None, NEW, _file(NEW), (UpdateAction.UNCHANGED, None)),
            (None, NEW, _file(OTHER), (UpdateAction.CONFLICT, ConflictReason.OCCUPIED)),
            (None, NEW, DIRECTORY, (UpdateAction.CONFLICT, ConflictReason.OCCUPIED)),
            # not a regular file, or a parent that is not a directory
            (OLD, NEW, DIRECTORY, (UpdateAction.CONFLICT, ConflictReason.WRONG_KIND)),
            (OLD, None, DIRECTORY, (UpdateAction.CONFLICT, ConflictReason.WRONG_KIND)),
            (OLD, NEW, BAD_PARENT, (UpdateAction.CONFLICT, ConflictReason.INVALID_PARENT)),
            (OLD, None, BAD_PARENT, (UpdateAction.CONFLICT, ConflictReason.INVALID_PARENT)),
            (None, NEW, BAD_PARENT, (UpdateAction.CONFLICT, ConflictReason.INVALID_PARENT)),
        ],
    )
    def test_rows(
        self, old: str | None, new: str | None, current: Observation, expected: Expected
    ) -> None:
        assert classify_entry(old, new, current) == expected


class TestClassifyLink:
    """Links use the same table: "same content" means "a link to the expected target"."""

    @pytest.mark.parametrize(
        ("old", "new", "current", "expected"),
        [
            (LINK_TARGET, LINK_TARGET, _file(LINK_TARGET), (UpdateAction.UNCHANGED, None)),
            (LINK_TARGET, LINK_TARGET, ABSENT, (UpdateAction.CONFLICT, ConflictReason.DELETED)),
            (
                LINK_TARGET,
                LINK_TARGET,
                _file("../elsewhere"),
                (UpdateAction.CONFLICT, ConflictReason.EDITED),
            ),
            (
                LINK_TARGET,
                LINK_TARGET,
                Observation(ObservedKind.OTHER_KIND, detail="is a regular file"),
                (UpdateAction.CONFLICT, ConflictReason.WRONG_KIND),
            ),
            (LINK_TARGET, None, _file(LINK_TARGET), (UpdateAction.REMOVE, None)),
            (LINK_TARGET, None, ABSENT, (UpdateAction.UNCHANGED, None)),
            (
                LINK_TARGET,
                None,
                _file("../elsewhere"),
                (UpdateAction.CONFLICT, ConflictReason.EDITED),
            ),
            (None, LINK_TARGET, ABSENT, (UpdateAction.ADD, None)),
            (None, LINK_TARGET, _file(LINK_TARGET), (UpdateAction.UNCHANGED, None)),
            (
                None,
                LINK_TARGET,
                _file("../elsewhere"),
                (UpdateAction.CONFLICT, ConflictReason.OCCUPIED),
            ),
            (None, LINK_TARGET, DIRECTORY, (UpdateAction.CONFLICT, ConflictReason.OCCUPIED)),
        ],
    )
    def test_rows(
        self, old: str | None, new: str | None, current: Observation, expected: Expected
    ) -> None:
        assert classify_entry(old, new, current) == expected


class TestManagedArea:
    @pytest.mark.parametrize(
        "path",
        [
            WF,
            ".claude/skills/kaji-x/SKILL.md",
            ".claude/skills/kaji-x/references/a.md",
            ".claude/agents/kaji-incident-reviewer.md",
            # 廃止した定義（Issue #711）。導入済みの manifest が記録しているので管理領域に残す
            ".claude/agents/kaji-code-reviewer.md",
            ".kaji/docs/guide.md",
        ],
    )
    def test_accepts_the_four_areas(self, path: str) -> None:
        assert is_managed_file(path)

    @pytest.mark.parametrize(
        "path",
        [
            ".kaji/config.toml",
            ".kaji/config.local.toml",
            ".kaji/manifest.json",
            ".kaji/.gitignore",
            ".gitignore",
            "README.md",
            "AGENTS.md",
            "docs/notes.md",
            ".kaji/wf/custom/x.yaml",
            ".kaji/wf/official",
            ".claude/skills",
            ".claude/settings.json",
            ".agents/skills/kaji-x",
        ],
    )
    def test_rejects_other_files(self, path: str) -> None:
        assert not is_managed_file(path)

    def test_accepts_the_expected_skill_link(self) -> None:
        assert is_managed_link(LINK, LINK_TARGET)

    @pytest.mark.parametrize(
        ("path", "target"),
        [
            (LINK, "../../.claude/skills/other"),
            (LINK, "/abs/.claude/skills/kaji-x"),
            (".agents/skills/kaji-x/nested", "../../../.claude/skills/kaji-x"),
            (".agents/other/kaji-x", "../../.claude/skills/kaji-x"),
            (".claude/skills/kaji-x", "../../.claude/skills/kaji-x"),
        ],
    )
    def test_rejects_other_links(self, path: str, target: str) -> None:
        assert not is_managed_link(path, target)


def _manifest(
    files: list[tuple[str, str]], links: list[tuple[str, str]] | None = None
) -> RepoManifest:
    return RepoManifest(
        kaji_version="0.1.0",
        files=tuple(ManifestFile(path=p, sha256=s) for p, s in files),
        links=tuple(ManifestLink(path=p, target=t) for p, t in (links or [(LINK, LINK_TARGET)])),
    )


class TestCheckManifestEntries:
    def test_clean_manifest_has_no_problems(self) -> None:
        assert check_manifest_entries(_manifest([(WF, OLD)])) == []

    def test_duplicate_file_with_same_sha(self) -> None:
        problems = check_manifest_entries(_manifest([(WF, OLD), (WF, OLD)]))
        assert len(problems) == 1
        assert WF in problems[0] and "more than once" in problems[0]

    def test_duplicate_file_with_different_sha_lists_both(self) -> None:
        problems = check_manifest_entries(_manifest([(WF, OLD), (WF, NEW)]))
        assert len(problems) == 1
        assert OLD in problems[0] and NEW in problems[0]

    def test_duplicate_link(self) -> None:
        manifest = _manifest([(WF, OLD)], [(LINK, LINK_TARGET), (LINK, LINK_TARGET)])
        problems = check_manifest_entries(manifest)
        assert len(problems) == 1 and LINK in problems[0]

    def test_file_and_link_with_the_same_path(self) -> None:
        manifest = _manifest([(WF, OLD), (LINK, OLD)])
        problems = check_manifest_entries(manifest)
        assert any(LINK in p and "both" in p for p in problems)

    def test_paths_outside_the_managed_areas(self) -> None:
        manifest = _manifest(
            [(WF, OLD), (".kaji/config.toml", OLD), ("README.md", OLD)],
            [(LINK, LINK_TARGET), (".agents/skills/y", "../../elsewhere")],
        )
        problems = check_manifest_entries(manifest)
        assert any(".kaji/config.toml" in p for p in problems)
        assert any("README.md" in p for p in problems)
        assert any(".agents/skills/y" in p for p in problems)
        assert len(problems) == 3


def _bundle(version: str, files: dict[str, bytes], skills: tuple[str, ...]) -> Bundle:
    bundled = tuple(
        BundledFile(PurePosixPath(path), hashlib.sha256(data).hexdigest(), Path("/nonexistent"))
        for path, data in sorted(files.items())
    )
    return Bundle(kaji_version=version, skills=skills, _files=bundled, _data=Path("/nonexistent"))


class TestCheckBundlePaths:
    def test_real_shaped_bundle_is_inside(self) -> None:
        bundle = _bundle("0.2.0", {WF: b"x", ".claude/skills/kaji-x/SKILL.md": b"y"}, ("kaji-x",))
        assert check_bundle_paths(bundle) == []

    def test_outside_paths_are_reported(self) -> None:
        bundle = _bundle("0.2.0", {WF: b"x", ".github/workflows/ci.yml": b"y"}, ())
        problems = check_bundle_paths(bundle)
        assert problems and ".github/workflows/ci.yml" in problems[0]


class TestCheckBundleManifest:
    """The manifest built from the bundle is checked before anything is written (review Finding 2)."""

    FILES = {WF: b"x", ".claude/skills/kaji-x/SKILL.md": b"y"}

    def test_valid_bundle_has_no_problems(self) -> None:
        assert check_bundle_manifest(_bundle("0.2.0", self.FILES, ("kaji-x",))) == []

    def test_a_file_listed_twice_is_reported(self) -> None:
        bundle = _bundle("0.2.0", self.FILES, ("kaji-x",))
        twice = Bundle(
            kaji_version=bundle.kaji_version,
            skills=bundle.skills,
            _files=(*bundle.files(), bundle.files()[0]),
            _data=Path("/nonexistent"),
        )
        problems = check_bundle_manifest(twice)
        assert len(problems) == 1
        assert ".claude/skills/kaji-x/SKILL.md" in problems[0] and "more than once" in problems[0]

    def test_a_skill_listed_twice_is_reported(self) -> None:
        problems = check_bundle_manifest(_bundle("0.2.0", self.FILES, ("kaji-x", "kaji-x")))
        assert len(problems) == 1 and "skill kaji-x" in problems[0]

    def test_no_skills_does_not_make_a_valid_manifest(self) -> None:
        problems = check_bundle_manifest(_bundle("0.2.0", self.FILES, ()))
        assert len(problems) == 1 and "manifest built from the bundle is invalid" in problems[0]

    def test_no_official_workflow_does_not_make_a_valid_manifest(self) -> None:
        files = {".claude/skills/kaji-x/SKILL.md": b"y"}
        problems = check_bundle_manifest(_bundle("0.2.0", files, ("kaji-x",)))
        assert len(problems) == 1 and "official workflow" in problems[0]


class TestManifestRejectsNul:
    """A NUL character in a recorded path or link target is a broken manifest (review Finding 6)."""

    @pytest.mark.parametrize("path", [f"{WF}\0", ".claude/skills/kaji-x/\0SKILL.md"])
    def test_file_path(self, path: str) -> None:
        with pytest.raises(ValidationError, match="not a repository-relative path"):
            ManifestFile(path=path, sha256=OLD)

    def test_link_path_and_target(self) -> None:
        with pytest.raises(ValidationError, match="not a repository-relative path"):
            ManifestLink(path=f"{LINK}\0", target=LINK_TARGET)
        with pytest.raises(ValidationError, match="not a relative link target"):
            ManifestLink(path=LINK, target=f"{LINK_TARGET}\0")


def _plan(entries: tuple[PathPlan, ...], *, manifest_text: str, current: str) -> UpdatePlan:
    return UpdatePlan(
        old_version="0.1.0",
        new_version="0.2.0",
        entries=entries,
        manifest_text=manifest_text,
        current_manifest_text=current,
    )


class TestPlan:
    def test_noop_needs_unchanged_paths_and_identical_manifest(self) -> None:
        unchanged = (PathPlan(WF, "file", UpdateAction.UNCHANGED, None, OLD, OLD),)
        assert _plan(unchanged, manifest_text="m", current="m").is_noop
        assert not _plan(unchanged, manifest_text="m2", current="m").is_noop

    def test_changes_or_conflicts_are_not_noop(self) -> None:
        update = (PathPlan(WF, "file", UpdateAction.UPDATE, None, OLD, NEW),)
        assert not _plan(update, manifest_text="m", current="m").is_noop
        conflict = (PathPlan(WF, "file", UpdateAction.CONFLICT, ConflictReason.EDITED, OLD, NEW),)
        plan = _plan(conflict, manifest_text="m", current="m")
        assert not plan.is_noop
        assert [e.path for e in plan.conflicts] == [WF]

    def test_new_manifest_text_round_trips(self) -> None:
        bundle = _bundle(
            "0.2.0",
            {WF: b"x", ".claude/skills/kaji-x/SKILL.md": b"y", ".kaji/docs/a.md": b"z"},
            ("kaji-x",),
        )
        text = new_manifest_text(bundle)
        assert text == render_manifest(bundle_manifest(bundle))
        assert '"kaji_version": "0.2.0"' in text
        assert LINK_TARGET in text


class TestParser:
    def test_defaults(self) -> None:
        args = create_parser().parse_args(["update"])
        assert args.command == "update"
        assert (args.dry_run, args.yes) == (False, False)

    @pytest.mark.parametrize(
        ("argv", "expected"),
        [
            (["update", "--dry-run"], (True, False)),
            (["update", "--yes"], (False, True)),
            (["update", "--dry-run", "--yes"], (True, True)),
        ],
    )
    def test_flags(self, argv: list[str], expected: tuple[bool, bool]) -> None:
        args = create_parser().parse_args(argv)
        assert (args.dry_run, args.yes) == expected

    @pytest.mark.parametrize("flag", ["--y", "--ye", "--dry", "--dry-r"])
    def test_abbreviated_flags_are_rejected(
        self, flag: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # 承認は完全な --yes だけ（Issue 重要判断 2）。argparse の省略形で承認されないこと
        with pytest.raises(SystemExit) as exc_info:
            create_parser().parse_args(["update", flag])
        assert exc_info.value.code == 2
        assert f"unrecognized arguments: {flag}" in capsys.readouterr().err

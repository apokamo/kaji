"""Medium tests for the bundled official assets against the real sources and tmp repos (Issue #670)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from kaji_harness import distribution
from kaji_harness.commands.main import main
from kaji_harness.config import KajiConfig
from kaji_harness.distribution import load_bundle, load_bundle_from
from kaji_harness.distribution._builder import (
    BundlePlan,
    check_sources,
    extract_workflow_skills,
    is_relative_link,
    load_allowlist,
    plan_bundle,
    resolve_link,
    split_anchor,
    write_bundle,
)
from kaji_harness.errors import BundleUnavailableError, WorkflowValidationError
from kaji_harness.profiles import apply_profile, select_profile
from kaji_harness.workflow import load_workflow

REPO_ROOT = Path(__file__).resolve().parents[1]
_OFFICIAL = [
    ".kaji/wf/official/dev.yaml",
    ".kaji/wf/official/docs.yaml",
    ".kaji/wf/official/incident.yaml",
]
_LINK_RE = re.compile(r"\]\((?P<target>[^)\s]+)\)")
_CODE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$|`[^`\n]*`", re.DOTALL | re.MULTILINE)
_KAJI_DOCS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])\.kaji/docs/[A-Za-z0-9_./-]*?[A-Za-z0-9_-]\.md"
)
_DOC_PATH_RE = re.compile(r"(?<![A-Za-z0-9_./-])docs/[A-Za-z0-9_./-]*?[A-Za-z0-9_-]\.md")
_URL_RE = re.compile(r"https://github\.com/apokamo/kaji/blob/(?P<ref>[^/]+)/")


@pytest.fixture(scope="module")
def plan() -> BundlePlan:
    return plan_bundle(REPO_ROOT)


def _install(plan: BundlePlan, root: Path) -> None:
    for f in plan.files:
        target = root / f.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(f.content)


def _links_outside_code(text: str) -> list[str]:
    return [m.group("target") for m in _LINK_RE.finditer(_CODE_RE.sub("", text))]


@pytest.mark.medium
class TestRealSources:
    def test_check_sources_is_clean(self) -> None:
        assert [str(p) for p in check_sources(REPO_ROOT)] == []

    def test_workflow_skill_extraction_matches_loader(self) -> None:
        for rel in _OFFICIAL:
            path = REPO_ROOT / rel
            loaded = {step.skill for step in load_workflow(path).steps if step.skill}
            assert set(extract_workflow_skills(path.read_text(encoding="utf-8"))) == loaded

    def test_excluded_skills_are_not_shipped(self, plan: BundlePlan) -> None:
        allow = load_allowlist(REPO_ROOT)
        excluded = {n for names in allow.skills.exclude.values() for n in names}
        shipped = {f.path.split("/")[2] for f in plan.files if f.path.startswith(".claude/skills/")}
        assert shipped == set(allow.skills.include)
        assert not shipped & excluded
        assert not shipped & set(allow.forbidden.skills)

    def test_unchanged_files_are_byte_identical(self, plan: BundlePlan) -> None:
        for f in plan.files:
            source = (REPO_ROOT / f.source).read_bytes()
            if not f.source.endswith(".md"):
                assert f.content == source, f.path


@pytest.mark.medium
class TestResolutionWithoutKajiDocs:
    """The installed assets resolve inside a repository that has no kaji docs/."""

    def test_every_link_and_kaji_docs_path_resolves(self, plan: BundlePlan, tmp_path: Path) -> None:
        _install(plan, tmp_path)
        assert not (tmp_path / "docs").exists()
        allow = load_allowlist(REPO_ROOT)
        destination = set(allow.docs.destination) | set(allow.docs.placeholder)
        unresolved: list[str] = []
        for f in plan.files:
            if not f.path.endswith(".md"):
                continue
            text = f.content.decode("utf-8")
            for target in _links_outside_code(text):
                if not is_relative_link(target):
                    continue
                path, _ = split_anchor(target)
                if not path:
                    continue
                resolved = resolve_link(f.path, path)
                if resolved in destination:
                    continue
                if resolved is None or not (tmp_path / resolved).exists():
                    unresolved.append(f"{f.path}: {target}")
            for match in _KAJI_DOCS_PATH_RE.finditer(text):
                if not (tmp_path / match.group(0)).is_file():
                    unresolved.append(f"{f.path}: {match.group(0)}")
            for match in _DOC_PATH_RE.finditer(text):
                assert match.group(0) not in allow.docs.bundle, f"{f.path}: {match.group(0)}"
            for match in _URL_RE.finditer(text):
                assert match.group("ref") == f"v{plan.kaji_version}", f.path
        assert unresolved == []

    def test_moved_docs_link_back_to_bundled_skills(self, plan: BundlePlan, tmp_path: Path) -> None:
        _install(plan, tmp_path)
        rules = (tmp_path / ".kaji/docs/dev/shared_skill_rules.md").read_text(encoding="utf-8")
        assert "](../../../.claude/skills/_shared/rebuttal.md)" in rules
        criteria = (tmp_path / ".kaji/docs/dev/workflow_completion_criteria.md").read_text(
            encoding="utf-8"
        )
        assert "](../../../.claude/skills/" in criteria

    def test_implement_quickref_chain(self, plan: BundlePlan, tmp_path: Path) -> None:
        _install(plan, tmp_path)
        skill = (tmp_path / ".claude/skills/kaji-issue-implement/SKILL.md").read_text(
            encoding="utf-8"
        )
        assert "](../../../.kaji/docs/dev/implement-quickref.md)" in skill
        quickref = tmp_path / ".kaji/docs/dev/implement-quickref.md"
        by_path = {f.path: f for f in plan.files}
        assert quickref.read_bytes() == by_path[".kaji/docs/dev/implement-quickref.md"].content
        for doc in ("baseline-check.md", "documentation_update_criteria.md"):
            assert (tmp_path / ".kaji/docs/dev" / doc).is_file()


@pytest.mark.medium
class TestWriteAndLoad:
    def test_round_trip(
        self, plan: BundlePlan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = tmp_path / "data"
        write_bundle(plan, data)
        monkeypatch.setattr(distribution, "_default_data_dir", lambda: data)
        bundle = load_bundle()
        assert bundle.kaji_version == plan.kaji_version
        assert bundle.skills == plan.skills
        loaded = {f.path.as_posix(): (f.sha256, f.read_bytes()) for f in bundle.files()}
        assert loaded == {f.path: (f.sha256, f.content) for f in plan.files}
        assert bundle.profiles_template() == plan.profiles_template

    def test_missing_data_is_unavailable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(distribution, "_default_data_dir", lambda: tmp_path / "absent")
        with pytest.raises(BundleUnavailableError):
            load_bundle()


# --------------------------------------------------------------------------------------------
# Each problem kind against a small tmp source tree
# --------------------------------------------------------------------------------------------
_MINI_ALLOWLIST = """\
schema = 1
[workflows]
include = [".kaji/wf/official/dev.yaml"]
[skills]
include = ["_shared", "a-skill"]
[skills.exclude]
release = ["kaji-release"]
[agents]
include = [".claude/agents/reviewer.md"]
[docs]
bundle = ["docs/dev/rules.md"]
reference = ["docs/ARCHITECTURE.md"]
destination = []
placeholder = []
[profiles]
source = ".kaji/config.toml"
include = ["default"]
[forbidden]
skills = ["kaji-release"]
paths = [".kaji/series/"]
"""


def _mini_repo(root: Path, allowlist: str = _MINI_ALLOWLIST) -> Path:
    files = {
        "pyproject.toml": '[project]\nname = "kaji"\nversion = "9.9.9"\n',
        "kaji_harness/distribution/allowlist.toml": allowlist,
        ".kaji/wf/official/dev.yaml": "steps:\n  - id: a\n    skill: a-skill\n",
        ".claude/skills/_shared/note.md": "shared\n",
        ".claude/skills/a-skill/SKILL.md": "Read [r](../../../docs/dev/rules.md).\n",
        ".claude/skills/kaji-release/SKILL.md": "release\n",
        ".claude/agents/reviewer.md": "See [n](../skills/_shared/note.md).\n",
        "docs/dev/rules.md": "Arch: [a](../ARCHITECTURE.md).\n",
        "docs/ARCHITECTURE.md": "arch\n",
        ".kaji/config.toml": (
            '[provider]\ntype = "github"\n'
            '[profiles.default.tiers]\nroutine = { agent = "claude", model = "m", effort = "low" }\n'
        ),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _kinds(root: Path) -> set[tuple[str, str]]:
    return {(p.kind, p.subject) for p in check_sources(root)}


@pytest.mark.medium
class TestProblemDetection:
    def test_mini_repo_is_clean(self, tmp_path: Path) -> None:
        assert _kinds(_mini_repo(tmp_path)) == set()

    def test_missing_source(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path, _MINI_ALLOWLIST.replace('"a-skill"]', '"a-skill", "ghost"]'))
        assert _kinds(root) == {("missing_source", "ghost")}

    def test_unclassified_skill(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / ".claude/skills/new-skill").mkdir()
        assert _kinds(root) == {("unclassified", "new-skill")}

    def test_unclassified_workflow(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / ".kaji/wf/official/extra.yaml").write_text("steps: []\n", encoding="utf-8")
        assert _kinds(root) == {("unclassified", ".kaji/wf/official/extra.yaml")}

    def test_ambiguous(self, tmp_path: Path) -> None:
        root = _mini_repo(
            tmp_path,
            _MINI_ALLOWLIST.replace(
                '["kaji-release"]\n[agents]', '["kaji-release", "a-skill"]\n[agents]'
            ),
        )
        assert _kinds(root) == {("ambiguous", "a-skill")}

    def test_unclassified_doc(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / ".claude/skills/a-skill/SKILL.md").write_text(
            "Read `docs/new.md`.\n", encoding="utf-8"
        )
        assert {k for k, _ in _kinds(root)} == {"unclassified_doc"}

    def test_transitive_doc_reference(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / "docs/dev/rules.md").write_text("Then read [o](other.md).\n", encoding="utf-8")
        assert _kinds(root) == {("unclassified_doc", "docs/dev/rules.md")}

    def test_broken_reference_to_excluded_skill(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / "docs/dev/rules.md").write_text(
            "[x](../../.claude/skills/kaji-release/SKILL.md)\n", encoding="utf-8"
        )
        assert _kinds(root) == {("broken_reference", "docs/dev/rules.md")}

    def test_broken_workflow_skill(self, tmp_path: Path) -> None:
        root = _mini_repo(tmp_path)
        (root / ".kaji/wf/official/dev.yaml").write_text(
            "steps:\n  - id: a\n    skill: kaji-release\n", encoding="utf-8"
        )
        assert _kinds(root) == {("broken_reference", ".kaji/wf/official/dev.yaml")}

    def test_forbidden(self, tmp_path: Path) -> None:
        allowlist = _MINI_ALLOWLIST.replace(
            'include = ["_shared", "a-skill"]', 'include = ["_shared", "a-skill", "kaji-release"]'
        ).replace('release = ["kaji-release"]', "")
        assert _kinds(_mini_repo(tmp_path, allowlist)) == {("forbidden", "kaji-release")}

    def test_template_contamination(self, tmp_path: Path) -> None:
        allowlist = _MINI_ALLOWLIST.replace('include = ["default"]', 'include = ["default", "x"]')
        assert _kinds(_mini_repo(tmp_path, allowlist)) == {("template_contamination", "x")}


# --------------------------------------------------------------------------------------------
# Installed assets validate with every profile; without profiles they still fail (ADR 014)
# --------------------------------------------------------------------------------------------
_DEST_CONFIG = """\
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
[execution]
default_timeout = 600
[provider]
type = "github"
[provider.github]
repo = "example/example"
"""


def _destination_repo(plan: BundlePlan, root: Path, *, with_profiles: bool) -> list[str]:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _install(plan, root)
    agents = root / ".agents" / "skills"
    agents.mkdir(parents=True)
    for name in plan.skills:
        (agents / name).symlink_to(Path("..") / ".." / ".claude" / "skills" / name)
    config = _DEST_CONFIG + ("\n" + plan.profiles_template if with_profiles else "")
    (root / ".kaji" / "config.toml").write_text(config, encoding="utf-8")
    return [str(root / rel) for rel in _OFFICIAL]


@pytest.mark.medium
class TestDestinationValidate:
    def test_every_official_workflow_validates_with_every_profile(
        self, plan: BundlePlan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        workflows = _destination_repo(plan, tmp_path, with_profiles=True)
        monkeypatch.chdir(tmp_path)
        assert set(KajiConfig.discover(tmp_path).profiles) == {
            "default",
            "claude-only",
            "codex-only",
        }
        assert main(["validate", *workflows]) == 0

    def test_without_profiles_validate_run_and_resume_still_fail(
        self,
        plan: BundlePlan,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        repo = tmp_path / "repo"
        workflows = _destination_repo(plan, repo, with_profiles=False)
        # The installed bundle (with its profile template) is present in this environment.
        data = tmp_path / "data"
        write_bundle(plan, data)
        monkeypatch.setattr(distribution, "_default_data_dir", lambda: data)
        assert "[profiles.default.tiers]" in load_bundle().profiles_template()
        monkeypatch.chdir(repo)

        assert main(["validate", *workflows]) == 1
        assert "tier" in capsys.readouterr().err

        config = KajiConfig.discover(repo)
        assert config.profiles == {}
        # run start: the same resolution as kaji_harness/commands/run.py
        selection = select_profile(
            None, config.execution.profile, config.execution.profile_source, config.profiles
        )
        with pytest.raises(WorkflowValidationError):
            apply_profile(load_workflow(Path(workflows[0])), selection, config.profiles)
        # resume: the recorded profile name is looked up in the configuration again
        with pytest.raises(WorkflowValidationError):
            select_profile(
                "default",
                config.execution.profile,
                config.execution.profile_source,
                config.profiles,
            )

    def test_bundle_data_does_not_supply_profiles(
        self, plan: BundlePlan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = tmp_path / "data"
        write_bundle(plan, data)
        repo = tmp_path / "repo"
        _destination_repo(plan, repo, with_profiles=False)
        monkeypatch.setattr(distribution, "_default_data_dir", lambda: data)
        assert load_bundle_from(data).kaji_version == plan.kaji_version
        assert KajiConfig.discover(repo).profiles == {}

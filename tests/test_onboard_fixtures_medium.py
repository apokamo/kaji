"""Medium tests: ``kaji init`` ships ``/kaji-onboard`` into four kinds of existing repositories (Issue #672).

Each fixture is a real git repository outside the project. ``kaji init`` runs with this repository's
bundle (``plan_bundle`` + ``write_bundle``) and a label stub, as in ``test_repo_init_medium.py``.
The ``agents-md`` check of ``kaji doctor`` runs on the result. The AI part of onboarding cannot be
reproduced; the staging rule of INSTALL.md is checked against real git instead. No external service.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest

from kaji_harness.commands.init import InitEnvironment, InitOptions, run_init
from kaji_harness.distribution import load_bundle_from
from kaji_harness.distribution._builder import (
    is_relative_link,
    plan_bundle,
    read_kaji_version,
    resolve_link,
    split_anchor,
    write_bundle,
)
from kaji_harness.doctor import CheckResult, DoctorContext, Status
from kaji_harness.doctor import checks as doctor_checks
from kaji_harness.providers.models import Label
from kaji_harness.repo_init.manifest import parse_manifest

pytestmark = pytest.mark.medium

REPO_ROOT = Path(__file__).resolve().parents[1]
_SKILL = ".claude/skills/kaji-onboard/SKILL.md"
_CODEX_LINK = ".agents/skills/kaji-onboard"
_LINK_RE = re.compile(r"\]\((?P<target>[^)\s]+)\)")
_CODE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$|`[^`\n]*`", re.DOTALL | re.MULTILINE)
_URL_RE = re.compile(r"https://github\.com/apokamo/kaji/blob/(?P<ref>[^/]+)/")

_CLAUDE_MD = "# Rules\n\n## Testing\n\nRun `make test` before every commit.\n"
_AGENTS_MD = (
    "# Agents\n\n## Development\n\n"
    "- develop: read docs/style.md\n"
    "- test: `make test`\n"
    "- commit: before every commit run `make check`\n"
    "- worktree: run `make setup` after creating a worktree\n"
)
_MAKEFILE = "test:\n\tpytest\n\ncheck: test\n\nsetup:\n\tpip install -e .\n"
_MY_SKILL = "---\nname: my-skill\ndescription: team skill\n---\n\n# my skill\n"


#: fixture name -> (user files, expected agents-md status, expected reason fragment)
_FIXTURES: dict[str, tuple[dict[str, str], Status, str]] = {
    "no-docs": ({}, Status.WARN, "AGENTS.md not found"),
    "claude-md-only": ({"CLAUDE.md": _CLAUDE_MD}, Status.WARN, "skills use CLAUDE.md until then"),
    "documented": ({"AGENTS.md": _AGENTS_MD, "Makefile": _MAKEFILE}, Status.OK, "AGENTS.md found"),
    "custom-skill": (
        {"AGENTS.md": _AGENTS_MD, ".claude/skills/my-skill/SKILL.md": _MY_SKILL},
        Status.OK,
        "AGENTS.md found",
    ),
}


class _ExistingLabels:
    def list_labels_all(self) -> list[Label]:
        return []

    def create_label(self, name: str, color: str, description: str) -> bool:
        raise AssertionError("labels must not be created without --setup-labels")


@pytest.fixture(scope="module")
def bundle_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = tmp_path_factory.mktemp("onboard-bundle") / "data"
    write_bundle(plan_bundle(REPO_ROOT), data)
    return data


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _make_repo(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "remote", "add", "origin", "git@github.com:acme/widget.git")
    (root / "README.md").write_text("# widget\n", encoding="utf-8")
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _init(repo: Path, bundle_data: Path) -> int:
    env = InitEnvironment(
        cwd=repo,
        interactive=False,
        which=lambda b: f"/usr/bin/{b}" if b in ("claude", "codex") else None,
        ask=lambda prompt: "",
        load_bundle=lambda: load_bundle_from(bundle_data),
        label_client=lambda _repo, _root: _ExistingLabels(),
    )
    return run_init(InitOptions(profile="claude-only"), env)


def _snapshot(root: Path) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        if Path(dirpath) == root and ".git" in dirnames:
            dirnames.remove(".git")
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                out[rel] = ("link", os.readlink(path))
            elif path.is_dir():
                out[rel] = ("dir", "")
            else:
                out[rel] = ("file", hashlib.sha256(path.read_bytes()).hexdigest())
    return out


def _agents_md(repo: Path) -> CheckResult:
    return doctor_checks.check_agents_md(DoctorContext(cwd=repo, root=repo))


@pytest.mark.parametrize("name", sorted(_FIXTURES))
def test_onboard_skill_is_installed_and_user_files_are_kept(
    name: str, outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    files, expected_status, reason = _FIXTURES[name]
    repo = _make_repo(outside_project_tmp_path / name, files)

    assert _init(repo, bundle_data) == 0

    assert (repo / _SKILL).is_file()
    assert os.readlink(repo / _CODEX_LINK) == "../../.claude/skills/kaji-onboard"
    manifest = parse_manifest((repo / ".kaji" / "manifest.json").read_text(encoding="utf-8"))
    assert _SKILL in {f.path for f in manifest.files}
    assert _CODEX_LINK in {link.path for link in manifest.links}
    assert not any("my-skill" in f.path for f in manifest.files)
    for rel, body in files.items():
        assert (repo / rel).read_text(encoding="utf-8") == body, rel
    assert not (repo / "AGENTS.md").exists() or "AGENTS.md" in files

    result = _agents_md(repo)
    assert result.status is expected_status
    assert reason in result.reason
    if expected_status is Status.WARN:
        assert "/kaji-onboard" in result.next_steps[0]

    before = _snapshot(repo)
    assert _init(repo, bundle_data) == 0
    assert _snapshot(repo) == before


def test_installed_onboard_skill_links_resolve_in_the_destination(
    outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    repo = _make_repo(outside_project_tmp_path / "links", {})
    assert _init(repo, bundle_data) == 0
    text = (repo / _SKILL).read_text(encoding="utf-8")
    targets = [m.group("target") for m in _LINK_RE.finditer(_CODE_RE.sub("", text))]
    assert targets
    for target in targets:
        if not is_relative_link(target):
            continue
        path, _ = split_anchor(target)
        resolved = resolve_link(_SKILL, path)
        assert resolved is not None and (repo / resolved).exists(), target
    refs = {m.group("ref") for m in _URL_RE.finditer(text)}
    assert refs == {f"v{read_kaji_version(REPO_ROOT)}"}
    assert not (repo / "INSTALL.md").exists()


def _install_lines() -> list[str]:
    return (REPO_ROOT / "INSTALL.md").read_text(encoding="utf-8").splitlines()


def _staging_script() -> str:
    """The staging block of INSTALL.md section 8: the guard, shared files, reported documents.

    It ends with the ``git diff --cached --stat`` line shown to the developer, before the commit.
    """
    lines = _install_lines()
    start = next(i for i, line in enumerate(lines) if line.startswith("git diff --cached --quiet"))
    end = next(
        i for i in range(start, len(lines)) if lines[i].startswith("git diff --cached --stat")
    )
    assert "git add .kaji .claude .agents .kaji-artifacts/.gitignore" in lines[start:end]
    return "\n".join(lines[start : end + 1]) + "\n"


def _survey_check() -> str:
    """The uncommitted-changes check of INSTALL.md section 2 (both commands must print nothing)."""
    lines = _install_lines()
    start = next(i for i, line in enumerate(lines) if line.startswith("**Uncommitted changes?**"))
    first = next(i for i in range(start, len(lines)) if lines[i].startswith("```bash")) + 1
    end = lines.index("```", first)
    return "\n".join(lines[first:end]) + "\n"


def _stage(repo: Path, changed_docs: str) -> tuple[int, list[str]]:
    """Run the staging block as ``bash -e``: a failing guard line stops it like the stop in INSTALL.md."""
    done = subprocess.run(
        ["bash", "-e", "-c", _staging_script()],
        cwd=repo,
        check=False,
        capture_output=True,
        env={**os.environ, "CHANGED_USER_DOCS": changed_docs},
    )
    return done.returncode, _git(repo, "diff", "--cached", "--name-only").splitlines()


def _survey(repo: Path) -> str:
    done = subprocess.run(
        ["bash", "-e", "-c", _survey_check()], cwd=repo, check=True, capture_output=True, text=True
    )
    return done.stdout


def test_staging_without_onboarding_changes_adds_only_shared_files(
    outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    repo = _make_repo(outside_project_tmp_path / "stage-none", {"CLAUDE.md": _CLAUDE_MD})
    assert _init(repo, bundle_data) == 0
    (repo / "notes.txt").write_text("unrelated work\n", encoding="utf-8")

    code, staged = _stage(repo, "")

    assert code == 0
    assert _SKILL in staged
    assert ".kaji-artifacts/.gitignore" in staged
    assert "CLAUDE.md" not in staged
    assert "AGENTS.md" not in staged
    assert "notes.txt" not in staged
    assert not any(path.endswith("config.local.toml") for path in staged)


def test_staging_adds_reported_documents_that_changed(
    outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    repo = _make_repo(outside_project_tmp_path / "stage-docs", {"CLAUDE.md": _CLAUDE_MD})
    assert _init(repo, bundle_data) == 0
    claude_md = repo / "CLAUDE.md"
    claude_md.write_text(_CLAUDE_MD + "\nSee AGENTS.md for the kaji procedures.\n", "utf-8")
    (repo / "notes.txt").write_text("unrelated work\n", encoding="utf-8")

    code, staged = _stage(repo, "CLAUDE.md AGENTS.md")

    assert code == 0
    assert "CLAUDE.md" in staged
    assert "AGENTS.md" not in staged
    assert "notes.txt" not in staged
    assert _SKILL in staged


def test_survey_stops_on_changes_that_predate_the_install(
    outside_project_tmp_path: Path,
) -> None:
    files = _FIXTURES["custom-skill"][0]
    repo = _make_repo(outside_project_tmp_path / "survey", files)
    assert _survey(repo) == ""

    (repo / ".claude/skills/my-skill/SKILL.md").write_text(
        _MY_SKILL + "\nwork in progress\n", "utf-8"
    )
    assert ".claude/skills/my-skill/SKILL.md" in _survey(repo)
    _git(repo, "checkout", "--", ".claude/skills/my-skill/SKILL.md")

    (repo / ".claude/skills/draft-skill").mkdir()
    (repo / ".claude/skills/draft-skill/SKILL.md").write_text(_MY_SKILL, "utf-8")
    assert ".claude/skills/draft-skill/" in _survey(repo)
    (repo / ".claude/skills/draft-skill/SKILL.md").unlink()

    (repo / "AGENTS.md").write_text(_AGENTS_MD + "\n- extra\n", "utf-8")
    assert "AGENTS.md" in _survey(repo)
    _git(repo, "checkout", "--", "AGENTS.md")

    (repo / "notes.txt").write_text("unrelated work\n", encoding="utf-8")
    _git(repo, "add", "notes.txt")
    assert "notes.txt" in _survey(repo)


def test_staging_stops_when_a_custom_skill_has_uncommitted_edits(
    outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    files = _FIXTURES["custom-skill"][0]
    repo = _make_repo(outside_project_tmp_path / "stage-custom", files)
    my_skill = ".claude/skills/my-skill/SKILL.md"
    (repo / my_skill).write_text(_MY_SKILL + "\nwork in progress\n", encoding="utf-8")
    assert _init(repo, bundle_data) == 0

    code, staged = _stage(repo, "")

    assert code != 0
    assert my_skill not in staged
    assert staged == []


def test_staging_stops_when_the_index_already_has_changes(
    outside_project_tmp_path: Path, bundle_data: Path
) -> None:
    repo = _make_repo(outside_project_tmp_path / "stage-index", {"CLAUDE.md": _CLAUDE_MD})
    assert _init(repo, bundle_data) == 0
    (repo / "notes.txt").write_text("unrelated work\n", encoding="utf-8")
    _git(repo, "add", "notes.txt")

    code, staged = _stage(repo, "")

    assert code != 0
    assert staged == ["notes.txt"]

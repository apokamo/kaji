"""Medium tests for ``kaji update`` with two bundle versions in real git repositories (Issue #673).

v2 is the bundle built from this repository's sources (``plan_bundle`` + ``write_bundle``); v1 is the
same bundle with an older version, one changed file, one skill missing (new in v2), and an obsolete
skill, file, and agent definition (removed in v2). v1 is installed with ``kaji init``, then ``run_update`` runs with v2.
"""

from __future__ import annotations

import dataclasses
import errno
import hashlib
import json
import os
import shutil
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from kaji_harness import fsio
from kaji_harness.commands import install_validation
from kaji_harness.commands import update as update_command
from kaji_harness.commands.init import InitEnvironment, InitOptions, run_init
from kaji_harness.commands.main import main
from kaji_harness.commands.update import UpdateEnvironment, UpdateOptions, run_update
from kaji_harness.distribution import Bundle, load_bundle_from, storage_path_for
from kaji_harness.distribution._builder import PlannedFile, plan_bundle, write_bundle
from kaji_harness.doctor.checks import check_manifest
from kaji_harness.doctor.model import Status
from kaji_harness.doctor.runner import DoctorContext
from kaji_harness.errors import BundleIntegrityError, BundleUnavailableError
from kaji_harness.providers.models import Label
from kaji_harness.repo_init.manifest import render_manifest
from kaji_harness.repo_init.shared import bundle_manifest

pytestmark = pytest.mark.medium

REPO_ROOT = Path(__file__).resolve().parents[1]
V1_VERSION = "0.0.1"
CHANGED = ".claude/skills/kaji-issue-close/SKILL.md"
OBSOLETE_FILE = ".claude/skills/kaji-issue-close/old-notes.md"
NEW_SKILL = "show-and-grill"
NEW_FILE = f".claude/skills/{NEW_SKILL}/SKILL.md"
NEW_LINK = f".agents/skills/{NEW_SKILL}"
OLD_SKILL = "kaji-retired"
OLD_FILE = f".claude/skills/{OLD_SKILL}/SKILL.md"
OLD_NESTED = f".claude/skills/{OLD_SKILL}/references/notes.md"
OLD_LINK = f".agents/skills/{OLD_SKILL}"
RETIRED_AGENT = ".claude/agents/kaji-code-reviewer.md"
MANIFEST = ".kaji/manifest.json"
WORKFLOW_DIR = ".kaji/wf/official"
WORKFLOW = f"{WORKFLOW_DIR}/dev.yaml"
EXTRA_WORKFLOW = f"{WORKFLOW_DIR}/extra.yaml"
V1_CHANGED_SUFFIX = b"\n<!-- v1 wording -->\n"


@pytest.fixture(scope="module")
def v2_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = tmp_path_factory.mktemp("bundle-v2") / "data"
    write_bundle(plan_bundle(REPO_ROOT), data)
    return data


@pytest.fixture(scope="module")
def v1_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    plan = plan_bundle(REPO_ROOT)
    files = [
        dataclasses.replace(f, content=f.content + V1_CHANGED_SUFFIX) if f.path == CHANGED else f
        for f in plan.files
        if not f.path.startswith(f".claude/skills/{NEW_SKILL}/")
    ]
    assert any(f.path == CHANGED for f in files)
    files += [
        PlannedFile(OBSOLETE_FILE, OBSOLETE_FILE, b"old notes\n"),
        PlannedFile(OLD_FILE, OLD_FILE, b"---\nname: kaji-retired\n---\nretired\n"),
        PlannedFile(OLD_NESTED, OLD_NESTED, b"nested\n"),
        PlannedFile(RETIRED_AGENT, RETIRED_AGENT, b"---\nname: kaji-code-reviewer\n---\nold\n"),
    ]
    skills = tuple(sorted({*plan.skills, OLD_SKILL} - {NEW_SKILL}))
    v1 = dataclasses.replace(
        plan,
        kaji_version=V1_VERSION,
        skills=skills,
        files=tuple(sorted(files, key=lambda f: f.path)),
    )
    data = tmp_path_factory.mktemp("bundle-v1") / "data"
    write_bundle(v1, data)
    return data


@pytest.fixture
def v2(v2_data: Path) -> Bundle:
    return load_bundle_from(v2_data)


class _Labels:
    def list_labels_all(self) -> list[Label]:
        return []

    def create_label(self, name: str, color: str, description: str) -> bool:
        raise AssertionError("labels must not be created")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(outside_project_tmp_path: Path, v1_data: Path) -> Path:
    root = outside_project_tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "remote", "add", "origin", "git@github.com:acme/widget.git")
    (root / "README.md").write_text("# widget\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "notes.md").write_text("unrelated\n", encoding="utf-8")
    env = InitEnvironment(
        cwd=root,
        interactive=False,
        which=lambda b: f"/usr/bin/{b}",
        ask=lambda prompt: "",
        load_bundle=lambda: load_bundle_from(v1_data),
        label_client=lambda _repo, _root: _Labels(),
    )
    assert run_init(InitOptions(profile="default"), env) == 0
    own = root / ".claude" / "skills" / "my-own"
    own.mkdir()
    (own / "SKILL.md").write_text("mine\n", encoding="utf-8")
    os.symlink("../../.claude/skills/my-own", root / ".agents" / "skills" / "my-own")
    return root


def _env(
    repo: Path,
    v2_data: Path,
    *,
    interactive: bool = False,
    answers: list[str] | None = None,
    load_bundle: Callable[[], Bundle] | None = None,
) -> UpdateEnvironment:
    pending = list(answers or [])

    def ask(prompt: str) -> str:
        if not pending:
            raise EOFError(prompt)
        return pending.pop(0)

    return UpdateEnvironment(
        cwd=repo,
        interactive=interactive,
        ask=ask,
        load_bundle=load_bundle or (lambda: load_bundle_from(v2_data)),
    )


def _never_ask(prompt: str) -> str:
    raise AssertionError(f"must not ask: {prompt}")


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


def _tmp_files(root: Path) -> list[str]:
    return [
        p.relative_to(root).as_posix()
        for p in root.rglob("*.tmp")
        if ".git" not in p.relative_to(root).parts
    ]


_USER_FILES = (
    ".kaji/config.toml",
    ".kaji/config.local.toml",
    ".kaji/.gitignore",
    ".kaji-artifacts/.gitignore",
    "README.md",
    "AGENTS.md",
    "docs/notes.md",
    ".claude/skills/my-own/SKILL.md",
)


def _user_state(repo: Path) -> dict[str, bytes | str]:
    state: dict[str, bytes | str] = {p: (repo / p).read_bytes() for p in _USER_FILES}
    state[".agents/skills/my-own"] = os.readlink(repo / ".agents" / "skills" / "my-own")
    return state


def _assert_v2(repo: Path, v2: Bundle) -> None:
    for f in v2.files():
        assert (repo / f.path.as_posix()).read_bytes() == f.read_bytes(), f.path
    for name in v2.skills:
        assert os.readlink(repo / ".agents" / "skills" / name) == f"../../.claude/skills/{name}"
    for gone in (OBSOLETE_FILE, OLD_FILE, OLD_NESTED, OLD_LINK, RETIRED_AGENT):
        assert not os.path.lexists(repo / gone), gone
    assert (repo / MANIFEST).read_text(encoding="utf-8") == render_manifest(bundle_manifest(v2))
    assert _tmp_files(repo) == []


class TestApply:
    def test_confirmed_update_applies_and_keeps_user_files(
        self, repo: Path, v2_data: Path, v2: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _user_state(repo)
        code = run_update(UpdateOptions(), _env(repo, v2_data, interactive=True, answers=["y"]))
        assert code == 0
        out = capsys.readouterr().out
        assert f"kaji {V1_VERSION} → kaji {v2.kaji_version}" in out
        for path in (
            NEW_FILE,
            NEW_LINK,
            CHANGED,
            OBSOLETE_FILE,
            OLD_FILE,
            OLD_LINK,
            RETIRED_AGENT,
        ):
            assert path in out
        assert "manifest: rewrite" in out and "manifest: wrote" in out
        assert "kaji init --setup-labels" in out
        _assert_v2(repo, v2)
        assert not (repo / ".claude" / "skills" / OLD_SKILL).exists()
        assert (repo / ".claude" / "skills" / "kaji-issue-close").is_dir()
        assert _user_state(repo) == before

    @pytest.mark.parametrize("answers", [["n"], [""], []])
    def test_declined_or_eof_changes_nothing(
        self, repo: Path, v2_data: Path, answers: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _snapshot(repo)
        env = _env(repo, v2_data, interactive=True, answers=answers)
        assert run_update(UpdateOptions(), env) == 0
        assert "nothing was changed" in capsys.readouterr().out
        assert _snapshot(repo) == before

    def test_non_interactive_needs_yes(
        self, repo: Path, v2_data: Path, v2: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _snapshot(repo)
        env = _env(repo, v2_data)
        env.ask = _never_ask
        assert run_update(UpdateOptions(), env) == 2
        captured = capsys.readouterr()
        assert NEW_FILE in captured.out
        assert "kaji update --yes" in captured.err
        assert _snapshot(repo) == before
        assert run_update(UpdateOptions(yes=True), env) == 0
        _assert_v2(repo, v2)

    def test_only_the_full_yes_flag_approves(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # 非対話の承認は明示の --yes だけ（Issue 重要判断 2、final-check Finding 1）。
        # コマンドラインの解析から cmd_update まで通し、省略形では何も書かないことを確かめる
        env = _env(repo, v2_data)
        env.ask = _never_ask
        monkeypatch.setattr(update_command, "UpdateEnvironment", lambda: env)
        before = _snapshot(repo)
        for flag in ("--y", "--ye"):
            with pytest.raises(SystemExit) as exc_info:
                main(["update", flag])
            assert exc_info.value.code == 2
            assert f"unrecognized arguments: {flag}" in capsys.readouterr().err
            assert _snapshot(repo) == before
        assert main(["update", "--yes"]) == 0
        _assert_v2(repo, v2)

    @pytest.mark.parametrize("yes", [False, True])
    def test_dry_run_only_shows_the_plan(
        self, repo: Path, v2_data: Path, yes: bool, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _snapshot(repo)
        env = _env(repo, v2_data, interactive=True)
        env.ask = _never_ask
        assert run_update(UpdateOptions(dry_run=True, yes=yes), env) == 0
        out = capsys.readouterr().out
        assert "add (" in out and "update (" in out and "remove (" in out
        assert NEW_FILE in out and CHANGED in out and OLD_FILE in out
        assert "dry run: nothing was changed" in out
        assert _snapshot(repo) == before

    def test_rerun_is_a_noop(
        self, repo: Path, v2_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        before = _snapshot(repo)
        capsys.readouterr()
        env = _env(repo, v2_data)
        env.ask = _never_ask
        assert run_update(UpdateOptions(), env) == 0
        assert "already up to date" in capsys.readouterr().out
        assert _snapshot(repo) == before

    def test_empty_directories_are_removed_but_user_files_kept(
        self, repo: Path, v2_data: Path
    ) -> None:
        mine = repo / ".claude" / "skills" / OLD_SKILL / "mine.md"
        mine.write_text("mine\n", encoding="utf-8")
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        assert mine.read_text(encoding="utf-8") == "mine\n"
        assert sorted(p.name for p in mine.parent.iterdir()) == ["mine.md"]

    def test_doctor_shows_the_version_before_and_not_after(
        self, repo: Path, v2_data: Path, v2: Bundle
    ) -> None:
        ctx = DoctorContext(cwd=repo, root=repo, running_version=v2.kaji_version)
        before = check_manifest(ctx)
        assert before.status is Status.WARN
        assert V1_VERSION in before.reason
        assert any("kaji update --dry-run" in step for step in before.next_steps)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        after = check_manifest(ctx)
        assert after.status is Status.OK
        assert V1_VERSION not in after.reason


def _make_conflict(repo: Path, outside: Path, kind: str) -> str:
    if kind == "edited":
        (repo / CHANGED).write_text("my edit\n", encoding="utf-8")
        return CHANGED
    if kind == "deleted":
        (repo / CHANGED).unlink()
        return CHANGED
    if kind == "occupied":
        target = repo / NEW_FILE
        target.parent.mkdir(parents=True)
        target.write_text("my own grill\n", encoding="utf-8")
        return NEW_FILE
    if kind == "wrong kind":
        (repo / OLD_FILE).unlink()
        (repo / OLD_FILE).mkdir()
        return OLD_FILE
    assert kind == "invalid parent"
    skills = repo / ".claude" / "skills"
    elsewhere = outside / "elsewhere-skills"
    skills.rename(elsewhere)
    os.symlink(elsewhere, skills)
    return ".claude/skills"


class TestConflicts:
    @pytest.mark.parametrize(
        "kind", ["edited", "deleted", "occupied", "wrong kind", "invalid parent"]
    )
    def test_any_conflict_writes_nothing(
        self,
        repo: Path,
        v2_data: Path,
        outside_project_tmp_path: Path,
        kind: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = _make_conflict(repo, outside_project_tmp_path, kind)
        before = _snapshot(repo)
        outside_before = _snapshot(outside_project_tmp_path)
        for options in (UpdateOptions(yes=True), UpdateOptions(dry_run=True)):
            env = _env(repo, v2_data)
            env.ask = _never_ask
            assert run_update(options, env) == 1
            err = capsys.readouterr().err
            assert f"{kind}: " in err and path in err
            assert "nothing was changed" in err
            assert f"next: {kind}:" in err
            assert "resolving-update-conflicts" in err
        assert _snapshot(repo) == before
        assert _snapshot(outside_project_tmp_path) == outside_before

    def test_edited_retired_agent_is_kept(
        self, repo: Path, v2_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # 廃止した agent 定義を利用者が編集していれば、消さずに止まる（Issue #711）
        (repo / RETIRED_AGENT).write_text("my edit\n", encoding="utf-8")
        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        err = capsys.readouterr().err
        assert f"edited: {RETIRED_AGENT}" in err
        assert "nothing was changed" in err
        assert _snapshot(repo) == before

    def test_edited_conflict_shows_the_recorded_sha256(
        self, repo: Path, v2_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        recorded = hashlib.sha256((repo / CHANGED).read_bytes()).hexdigest()
        (repo / CHANGED).write_text("my edit\n", encoding="utf-8")
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        assert f"recorded sha256 {recorded}" in capsys.readouterr().err

    @pytest.mark.parametrize("link", [OLD_LINK, ".agents/skills/kaji-issue-close"])
    def test_edited_link_shows_both_targets_and_how_to_put_it_back(
        self, repo: Path, v2_data: Path, v2: Bundle, link: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        installed = os.readlink(repo / link)
        mine = "../../.claude/skills/my-own"
        (repo / link).unlink()
        os.symlink(mine, repo / link)
        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        err = capsys.readouterr().err
        assert f"edited: {link} (links to {mine}; kaji installed a link to {installed})" in err
        assert "next: edited (link):" in err and "ln -s <installed target> <path>" in err
        assert "sha256" not in err
        assert _snapshot(repo) == before
        # the steps the CLI prints: put back the installed link, then rerun
        (repo / link).unlink()
        os.symlink(installed, repo / link)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)


def _rewrite_manifest(repo: Path, edit: Callable[[str], str]) -> None:
    path = repo / MANIFEST
    path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")


class TestManifestProblems:
    @pytest.mark.parametrize(
        "case",
        [
            "missing",
            "broken json",
            "schema",
            "outside path",
            "kaji is a link",
            "nul in a path",
            "nul in a link target",
        ],
    )
    def test_unusable_manifest_writes_nothing(
        self,
        repo: Path,
        v2_data: Path,
        outside_project_tmp_path: Path,
        case: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        if case == "missing":
            (repo / MANIFEST).unlink()
        elif case == "broken json":
            _rewrite_manifest(repo, lambda text: text[:-5])
        elif case == "schema":
            _rewrite_manifest(repo, lambda text: text.replace('"schema": 1', '"schema": 2'))
        elif case == "outside path":
            _rewrite_manifest(
                repo,
                lambda text: text.replace('"path": "README.md"', "").replace(
                    f'"path": "{CHANGED}"', '"path": "README.md"'
                ),
            )
        elif case == "nul in a path":
            _rewrite_manifest(
                repo,
                lambda text: text.replace(f'"path": "{CHANGED}"', f'"path": "{CHANGED}\\u0000"'),
            )
        elif case == "nul in a link target":
            target = f"../../.claude/skills/{OLD_SKILL}"
            _rewrite_manifest(
                repo,
                lambda text: text.replace(f'"target": "{target}"', f'"target": "{target}\\u0000"'),
            )
        else:
            moved = outside_project_tmp_path / "kaji-dir"
            (repo / ".kaji").rename(moved)
            os.symlink(moved, repo / ".kaji")
        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        err = capsys.readouterr().err
        assert "kaji update:" in err and "next:" in err
        if case == "outside path":
            assert "README.md is outside" in err
            assert "git log -- .kaji/manifest.json" in err
        elif case in ("broken json", "schema"):
            assert "git checkout -- .kaji/manifest.json" in err
        elif case == "nul in a path":
            assert "files." in err and "not a repository-relative path" in err
            assert "git checkout -- .kaji/manifest.json" in err
        elif case == "nul in a link target":
            assert "links." in err and "not a relative link target" in err
            assert "git checkout -- .kaji/manifest.json" in err
        assert _snapshot(repo) == before

    @pytest.mark.parametrize("where", ["files", "links", "files and links"])
    def test_duplicate_paths_are_a_broken_manifest(
        self, repo: Path, v2_data: Path, where: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old_bytes = (repo / OLD_FILE).read_bytes()
        other = "f" * 64
        current = hashlib.sha256(b"current B\n").hexdigest()
        (repo / OLD_FILE).write_bytes(b"current B\n")
        recorded = hashlib.sha256(old_bytes).hexdigest()

        def edit(text: str) -> str:
            if where == "files":
                entry = f'{{"path": "{OLD_FILE}", "sha256": "{current}"}}, '
                return text.replace('"files": [', f'"files": [{entry}', 1)
            if where == "links":
                entry = f'{{"path": "{OLD_LINK}", "target": "../../.claude/skills/{OLD_SKILL}"}}, '
                return text.replace('"links": [', f'"links": [{entry}', 1)
            entry = f'{{"path": "{OLD_LINK}", "sha256": "{other}"}}, '
            return text.replace('"files": [', f'"files": [{entry}', 1)

        _rewrite_manifest(repo, edit)
        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        err = capsys.readouterr().err
        if where == "files":
            assert OLD_FILE in err and recorded in err and current in err
        elif where == "links":
            assert OLD_LINK in err and "more than once in links" in err
        else:
            assert OLD_LINK in err and "both files and links" in err
        assert "git log -- .kaji/manifest.json" in err
        assert _snapshot(repo) == before


class TestBundleProblems:
    @pytest.mark.parametrize("error", [BundleUnavailableError("x"), BundleIntegrityError("bad")])
    def test_missing_or_broken_bundle(
        self, repo: Path, v2_data: Path, error: Exception, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def load() -> Bundle:
            raise error

        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data, load_bundle=load)) == 3
        assert "uv tool install" in capsys.readouterr().err
        assert _snapshot(repo) == before

    @pytest.mark.parametrize("damage", ["file listed twice", "skill listed twice", "no skills"])
    def test_index_that_does_not_make_a_valid_manifest_writes_nothing(
        self,
        repo: Path,
        v2_data: Path,
        tmp_path: Path,
        damage: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        data = tmp_path / "data"
        shutil.copytree(v2_data, data)
        index_path = data / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        if damage == "file listed twice":
            index["files"].append(index["files"][0])
        elif damage == "skill listed twice":
            index["skills"].append(index["skills"][0])
        else:
            index["skills"] = []
        index_path.write_text(json.dumps(index), encoding="utf-8")
        before = _snapshot(repo)
        env = _env(repo, v2_data, load_bundle=lambda: load_bundle_from(data))
        env.ask = _never_ask
        assert run_update(UpdateOptions(yes=True), env) == 3
        err = capsys.readouterr().err
        assert "do not make a valid .kaji/manifest.json" in err and "nothing was changed" in err
        assert "uv tool install --reinstall kaji" in err
        assert _snapshot(repo) == before


class _Fault:
    """Fails one filesystem operation on one path."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, target: Path, op: str) -> None:
        self.current: Path | None = None
        real_create = fsio._create_unique_temp
        real_write = fsio._write_all
        real_fsync = os.fsync
        real_link = os.link
        real_replace = os.replace
        real_unlink = os.unlink
        real_symlink = os.symlink

        def create(path: Path, mode: int = 0o644) -> tuple[int, str]:
            self.current = Path(path)
            return real_create(path, mode)

        def write_all(fd: int, data: bytes) -> None:
            if op == "write" and self.current == target:
                real_write(fd, data[: len(data) // 2])
                raise OSError(errno.ENOSPC, "No space left on device")
            real_write(fd, data)

        def fsync(fd: int) -> None:
            if op == "fsync" and self.current == target:
                raise OSError(errno.EIO, "fsync failed")
            real_fsync(fd)

        def link(src: str, dst: str | Path) -> None:
            if op == "link" and Path(dst) == target:
                raise OSError(errno.EPERM, "hard links not supported")
            real_link(src, dst)

        def replace(src: str, dst: str | Path) -> None:
            if op == "replace" and Path(dst) == target:
                raise OSError(errno.EIO, "replace failed")
            real_replace(src, dst)

        def unlink(path: str | Path, *args: object, **kwargs: object) -> None:
            if op == "unlink" and Path(path) == target:
                raise OSError(errno.EACCES, "Permission denied")
            real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

        def symlink(src: str, dst: str | Path, *args: object, **kwargs: object) -> None:
            if op == "symlink" and Path(dst) == target:
                raise OSError(errno.EACCES, "Permission denied")
            real_symlink(src, dst, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(fsio, "_create_unique_temp", create)
        monkeypatch.setattr(fsio, "_write_all", write_all)
        monkeypatch.setattr(os, "fsync", fsync)
        monkeypatch.setattr(os, "link", link)
        monkeypatch.setattr(os, "replace", replace)
        monkeypatch.setattr(os, "unlink", unlink)
        monkeypatch.setattr(os, "symlink", symlink)


def _state(path: Path) -> tuple[str, str, int] | None:
    if not os.path.lexists(path):
        return None
    if path.is_symlink():
        return ("link", os.readlink(path), 0)
    return (
        "file",
        hashlib.sha256(path.read_bytes()).hexdigest(),
        stat.S_IMODE(path.stat().st_mode),
    )


class TestFailurePartway:
    @pytest.mark.parametrize(
        ("rel", "op"),
        [
            (NEW_FILE, "write"),
            (NEW_FILE, "fsync"),
            (NEW_FILE, "link"),
            (CHANGED, "write"),
            (CHANGED, "fsync"),
            (CHANGED, "replace"),
            (OLD_FILE, "unlink"),
            (NEW_LINK, "symlink"),
            (OLD_LINK, "unlink"),
        ],
    )
    def test_io_failure_stops_and_rerun_converges(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        rel: str,
        op: str,
    ) -> None:
        (repo / CHANGED).chmod(0o640)
        target = repo / rel
        before = _state(target)
        manifest_before = (repo / MANIFEST).read_bytes()
        with monkeypatch.context() as patch:
            _Fault(patch, target, op)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert f"failed to update {rel}" in err
        assert "applied before the failure" in err
        assert "when-kaji-update-stops-partway" in err
        assert "git restore -- <paths>" in err
        assert _state(target) == before
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert _tmp_files(repo) == []
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)
        assert stat.S_IMODE((repo / CHANGED).stat().st_mode) == 0o640

    @pytest.mark.parametrize("op", ["write", "fsync", "replace"])
    def test_manifest_failure_keeps_the_old_manifest(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        op: str,
    ) -> None:
        manifest_before = (repo / MANIFEST).read_bytes()
        with monkeypatch.context() as patch:
            _Fault(patch, repo / MANIFEST, op)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert "failed to update .kaji/manifest.json" in err
        assert "only the manifest is left" in err
        applied = err.split("applied before the failure (", 1)[1]
        for path in (NEW_FILE, CHANGED, OLD_FILE, NEW_LINK, OLD_LINK):
            assert f"    {path}\n" in applied, path
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert _tmp_files(repo) == []
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        out = capsys.readouterr().out
        assert "applied: 0 paths" in out and "manifest: wrote" in out
        _assert_v2(repo, v2)

    @pytest.mark.parametrize("change", ["edited", "deleted", "created"])
    def test_change_after_planning_is_not_overwritten(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        change: str,
    ) -> None:
        installed = (repo / CHANGED).read_bytes()
        real_plan = update_command.plan_update
        rel = NEW_FILE if change == "created" else CHANGED

        def plan_then_change(*args: object, **kwargs: object) -> object:
            plan = real_plan(*args, **kwargs)  # type: ignore[arg-type]
            if change == "edited":
                (repo / CHANGED).write_text("edited meanwhile\n", encoding="utf-8")
            elif change == "deleted":
                (repo / CHANGED).unlink()
            else:
                (repo / NEW_FILE).parent.mkdir(parents=True, exist_ok=True)
                (repo / NEW_FILE).write_text("created meanwhile\n", encoding="utf-8")
            return plan

        with monkeypatch.context() as patch:
            patch.setattr(update_command, "plan_update", plan_then_change)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert f"failed to update {rel}" in err and "changed after the plan" in err
        if change == "edited":
            assert (repo / CHANGED).read_text(encoding="utf-8") == "edited meanwhile\n"
        elif change == "deleted":
            assert not (repo / CHANGED).exists()
        else:
            assert (repo / NEW_FILE).read_text(encoding="utf-8") == "created meanwhile\n"
        before = _snapshot(repo)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 1
        expected = {"edited": "edited", "deleted": "deleted", "created": "occupied"}[change]
        assert f"{expected}: {rel}" in capsys.readouterr().err
        assert _snapshot(repo) == before
        if change == "created":
            (repo / NEW_FILE).unlink()
        else:
            (repo / CHANGED).write_bytes(installed)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)

    def test_temporary_file_cleanup_failure_only_warns(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        real_unlink = os.unlink

        def unlink(path: str | Path, *args: object, **kwargs: object) -> None:
            if Path(path).name.startswith(".SKILL.md.") and f"/{NEW_SKILL}/" in str(path):
                raise OSError(errno.EBUSY, "Device or resource busy", str(path))
            real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

        with monkeypatch.context() as patch:
            patch.setattr(os, "unlink", unlink)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        err = capsys.readouterr().err
        leftovers = _tmp_files(repo)
        assert len(leftovers) == 1
        assert f"warning: published {NEW_FILE} but could not remove its temporary file" in err
        assert f"rm {leftovers[0]}" in err
        assert (repo / NEW_FILE).read_bytes() == (
            v2_data / "files/claude/skills" / NEW_SKILL / "SKILL.md"
        ).read_bytes()
        assert (repo / MANIFEST).read_text(encoding="utf-8") == render_manifest(bundle_manifest(v2))
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        assert "already up to date" in capsys.readouterr().out

    def test_cleanup_warning_is_shown_with_a_later_failure(
        self,
        repo: Path,
        v2_data: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        real_unlink = os.unlink

        def unlink(path: str | Path, *args: object, **kwargs: object) -> None:
            if Path(path).name.startswith(".SKILL.md.") and f"/{NEW_SKILL}/" in str(path):
                raise OSError(errno.EBUSY, "Device or resource busy", str(path))
            real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

        with monkeypatch.context() as patch:
            _Fault(patch, repo / CHANGED, "replace")
            patch.setattr(os, "unlink", unlink)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert f"warning: published {NEW_FILE}" in err
        assert "applied before the failure" in err and NEW_FILE in err
        assert f"failed to update {CHANGED}" in err

    def test_inspection_failure_after_applying_shows_how_to_recover(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # final-check Regression 1: 適用後の .kaji の再確認が OSError で失敗しても、
        # 適用済み一覧・再実行・Git による復旧の案内を出し、manifest は旧のままにする
        real = update_command.check_kaji_dir
        calls: list[int] = []

        def fail_after_applying(root: Path) -> str | None:
            calls.append(1)
            if len(calls) == 1:  # 適用前の再確認は通す
                return real(root)
            raise OSError("lstat failed")

        manifest_before = (repo / MANIFEST).read_bytes()
        with monkeypatch.context() as patch:
            patch.setattr(update_command, "check_kaji_dir", fail_after_applying)
            assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        assert len(calls) == 2
        captured = capsys.readouterr()
        err = captured.err
        assert "cannot inspect the repository: lstat failed" in err
        applied = err.split("applied before the failure (", 1)[1]
        for path in (NEW_FILE, CHANGED, OLD_FILE, NEW_LINK, OLD_LINK):
            assert f"    {path}\n" in applied, path
        assert "the update stopped partway" in err
        assert "rerun kaji update" in err
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert "validation:" not in captured.out
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        out = capsys.readouterr().out
        assert "applied: 0 paths" in out and "manifest: wrote" in out
        _assert_v2(repo, v2)


class TestValidation:
    def test_failed_validation_keeps_the_manifest_until_fixed(
        self, repo: Path, v2_data: Path, v2: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = repo / ".kaji" / "config.toml"
        original = config.read_text(encoding="utf-8")
        config.write_text(
            original.replace('skill_dir = ".claude/skills"', 'skill_dir = ".claude/missing"'),
            encoding="utf-8",
        )
        manifest_before = (repo / MANIFEST).read_bytes()
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert "validation: FAILED" in err and "does not migrate settings" in err
        assert (repo / MANIFEST).read_bytes() == manifest_before
        config.write_text(original, encoding="utf-8")
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        out = capsys.readouterr().out
        assert "applied: 0 paths" in out and "manifest: wrote" in out
        _assert_v2(repo, v2)

    def test_unreadable_config_is_a_failed_validation(
        self, repo: Path, v2_data: Path, v2: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = repo / ".kaji" / "config.toml"
        original = config.read_bytes()
        config.write_bytes(b"\xff")
        manifest_before = (repo / MANIFEST).read_bytes()
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert "validation: FAILED" in err
        assert f"Error loading {config}: not UTF-8 text: " in err
        assert "does not migrate settings" in err and "applied before the failure" in err
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert config.read_bytes() == b"\xff"
        config.write_bytes(original)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        out = capsys.readouterr().out
        assert "applied: 0 paths" in out and "manifest: wrote" in out
        _assert_v2(repo, v2)

    def test_workflow_that_is_not_utf8_is_a_failed_validation(
        self, repo: Path, v2_data: Path, v2: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # review-code Finding 2: 不正な UTF-8 の workflow は例外を漏らさず検証失敗（3）として案内する
        extra = repo / EXTRA_WORKFLOW
        extra.write_bytes(b"\xff")
        manifest_before = (repo / MANIFEST).read_bytes()
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 3
        err = capsys.readouterr().err
        assert "validation: FAILED" in err
        assert f"  - {EXTRA_WORKFLOW}: not UTF-8 text" in err
        assert "fix the paths named in the errors above" in err
        assert "does not migrate settings" in err
        applied = err.split("applied before the failure (", 1)[1]
        for path in (NEW_FILE, CHANGED, OLD_FILE, NEW_LINK, OLD_LINK):
            assert f"    {path}\n" in applied, path
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert (repo / MANIFEST).read_bytes() == manifest_before
        extra.unlink()
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        out = capsys.readouterr().out
        assert "applied: 0 paths" in out and "manifest: wrote" in out
        _assert_v2(repo, v2)


class TestKajiDirChangedAfterThePlan:
    """``.kaji`` is replaced by a link to a directory outside the repository after the plan.

    The content behind the link is the same, so only a kind check notices it (review Finding 1).
    Nothing outside the repository may be read for the validation or written.
    """

    @pytest.mark.parametrize("stage", ["at the prompt", "after applying", "after validating"])
    def test_nothing_outside_is_written(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        outside_project_tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        stage: str,
    ) -> None:
        moved = outside_project_tmp_path / "kaji-moved"
        outside: dict[str, dict[str, tuple[str, str]]] = {}

        def swap() -> None:
            (repo / ".kaji").rename(moved)
            os.symlink(moved, repo / ".kaji")
            outside["at swap"] = _snapshot(moved)

        if stage == "at the prompt":

            def ask(prompt: str) -> str:
                swap()
                return "y"

            env = UpdateEnvironment(
                cwd=repo, interactive=True, ask=ask, load_bundle=lambda: load_bundle_from(v2_data)
            )
            options = UpdateOptions()
        else:
            env = _env(repo, v2_data)
            options = UpdateOptions(yes=True)
            name = "apply_update" if stage == "after applying" else "validate_installed"
            real = getattr(update_command, name)

            def then_swap(*args: object, **kwargs: object) -> object:
                result = real(*args, **kwargs)
                swap()
                return result

            monkeypatch.setattr(update_command, name, then_swap)
        changed_before = (repo / CHANGED).read_bytes()
        assert run_update(options, env) == 3
        captured = capsys.readouterr()
        assert ".kaji is now a symbolic link" in captured.err
        assert "after the plan was made" in captured.err
        assert _snapshot(moved) == outside["at swap"]
        if stage == "at the prompt":
            assert "nothing was changed" in captured.err
            assert (repo / CHANGED).read_bytes() == changed_before
        else:
            assert "applied before the failure" in captured.err
            assert f"    {CHANGED}\n" in captured.err
            assert "git restore -- <paths>" in captured.err
        if stage == "after applying":
            assert "validation:" not in captured.out
        monkeypatch.undo()
        (repo / ".kaji").unlink()
        moved.rename(repo / ".kaji")
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)


class TestWorkflowLinks:
    """review-code Finding 1: the validation never reads a workflow through a link."""

    @pytest.mark.parametrize("dry_run", [True, False])
    def test_link_present_at_plan_time_writes_nothing(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        outside_project_tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        dry_run: bool,
    ) -> None:
        external = outside_project_tmp_path / "external.yaml"
        external.write_bytes((repo / WORKFLOW).read_bytes())
        os.symlink(external, repo / EXTRA_WORKFLOW)
        before = _snapshot(repo)
        options = UpdateOptions(dry_run=dry_run, yes=not dry_run)
        assert run_update(options, _env(repo, v2_data)) == 1
        captured = capsys.readouterr()
        assert f"  {EXTRA_WORKFLOW} (is a symbolic link, not a regular file)" in captured.err
        assert "cannot be validated without following a link; nothing was changed" in captured.err
        assert "replace each path above with a regular file inside the repository" in captured.err
        assert "validation:" not in captured.out
        assert _snapshot(repo) == before
        (repo / EXTRA_WORKFLOW).unlink()
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)

    @pytest.mark.parametrize("swap", ["workflow", "workflow directory"])
    def test_link_made_at_the_prompt_is_not_read(
        self,
        repo: Path,
        v2_data: Path,
        v2: Bundle,
        outside_project_tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        swap: str,
    ) -> None:
        outside = outside_project_tmp_path / "outside"
        outside.mkdir()
        workflow = repo / WORKFLOW
        official = repo / WORKFLOW_DIR
        installed = workflow.read_bytes()
        at_swap: dict[str, dict[str, tuple[str, str]]] = {}

        def ask(prompt: str) -> str:
            # 承認待ちの間に、同じ内容の repo 外ファイル・ディレクトリへのリンクに差し替える
            if swap == "workflow":
                (outside / "dev.yaml").write_bytes(installed)
                workflow.unlink()
                os.symlink(outside / "dev.yaml", workflow)
            else:
                official.rename(outside / "official")
                os.symlink(outside / "official", official)
            at_swap["outside"] = _snapshot(outside)
            return "y"

        read: list[str] = []
        real_read = install_validation._read_workflow_text

        def spy(path: Path) -> str:
            read.append(os.path.realpath(path))
            return real_read(path)

        monkeypatch.setattr(install_validation, "_read_workflow_text", spy)
        env = UpdateEnvironment(
            cwd=repo, interactive=True, ask=ask, load_bundle=lambda: load_bundle_from(v2_data)
        )
        manifest_before = (repo / MANIFEST).read_bytes()
        assert run_update(UpdateOptions(), env) == 3
        err = capsys.readouterr().err
        linked = WORKFLOW if swap == "workflow" else WORKFLOW_DIR
        assert f"  - {linked}" in err and "is a symbolic link" in err
        assert "kaji does not read workflows through links" in err
        assert "applied before the failure" in err and f"    {CHANGED}\n" in err
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert not any(path.startswith(str(outside.resolve())) for path in read), read
        assert _snapshot(outside) == at_swap["outside"]
        if swap == "workflow":
            workflow.unlink()
            workflow.write_bytes(installed)
        else:
            official.unlink()
            (outside / "official").rename(official)
        assert run_update(UpdateOptions(yes=True), _env(repo, v2_data)) == 0
        _assert_v2(repo, v2)


class TestBundleChangedAfterThePlan:
    """review-code Finding 3: only bytes that match the planned sha256 are written."""

    @pytest.mark.parametrize("rel", [NEW_FILE, CHANGED])
    def test_bundle_changed_at_the_prompt_is_not_written(
        self,
        repo: Path,
        v2_data: Path,
        outside_project_tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        rel: str,
    ) -> None:
        # module scope の v2_data は変えず、写しの配布データを承認待ちの間に書き換える
        data = outside_project_tmp_path / "bundle-copy" / "data"
        shutil.copytree(v2_data, data)
        stored = data / storage_path_for(rel)
        original = stored.read_bytes()
        before = _state(repo / rel)
        manifest_before = (repo / MANIFEST).read_bytes()

        def ask(prompt: str) -> str:
            stored.write_bytes(original + b"\nchanged at the prompt\n")
            return "y"

        env = UpdateEnvironment(
            cwd=repo, interactive=True, ask=ask, load_bundle=lambda: load_bundle_from(data)
        )
        assert run_update(UpdateOptions(), env) == 3
        err = capsys.readouterr().err
        assert f"failed to update {rel}" in err
        assert "the bundled file changed after the plan was made" in err
        assert "applied before the failure" in err
        assert "git restore -- <paths>" in err and "when-kaji-update-stops-partway" in err
        assert _state(repo / rel) == before
        if rel == NEW_FILE:
            assert not (repo / NEW_FILE).parent.exists()
        assert (repo / MANIFEST).read_bytes() == manifest_before
        assert _tmp_files(repo) == []
        stored.write_bytes(original)
        restored = load_bundle_from(data)
        assert (
            run_update(UpdateOptions(yes=True), _env(repo, v2_data, load_bundle=lambda: restored))
            == 0
        )
        _assert_v2(repo, restored)

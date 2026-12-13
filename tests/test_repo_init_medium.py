"""Medium tests for ``kaji init`` against real git repositories and real bundle data (Issue #584).

The bundle is built from this repository's sources (``plan_bundle`` + ``write_bundle``) and read
with ``load_bundle_from``. GitHub is replaced by a stub that records every call.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from kaji_harness import fsio
from kaji_harness.commands.init import InitEnvironment, InitOptions, run_init
from kaji_harness.commands.main import main
from kaji_harness.distribution import Bundle, load_bundle_from
from kaji_harness.distribution._builder import plan_bundle, write_bundle
from kaji_harness.errors import BundleUnavailableError
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.providers.models import Label
from kaji_harness.repo_init import RepoStateKind, classify_repo
from kaji_harness.repo_init.manifest import parse_manifest
from kaji_harness.repo_init.shared import bundle_manifest, classification_inputs

pytestmark = pytest.mark.medium

REPO_ROOT = Path(__file__).resolve().parents[1]
_ORIGIN = "git@github.com:acme/widget.git"
_REQUIRED = [
    "type:feature",
    "type:bug",
    "type:refactor",
    "type:docs",
    "type:test",
    "type:chore",
    "type:perf",
    "type:security",
    "kaji:incident",
    "kaji:incident:investigating",
    "kaji:incident:cause:transient",
]


@pytest.fixture(scope="module")
def bundle_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = tmp_path_factory.mktemp("bundle") / "data"
    write_bundle(plan_bundle(REPO_ROOT), data)
    return data


@pytest.fixture
def bundle(bundle_data: Path) -> Bundle:
    return load_bundle_from(bundle_data)


class StubLabels:
    """Records the label calls of ``kaji init``."""

    def __init__(
        self,
        existing: list[str] | None = None,
        *,
        list_error: str | None = None,
        create_error: str | None = None,
        appears: tuple[str, ...] = (),
    ) -> None:
        self.existing = list(existing or [])
        self.list_error = list_error
        self.create_error = create_error
        self.appears = appears
        self.list_calls = 0
        self.created: list[tuple[str, str, str]] = []

    def list_labels_all(self) -> list[Label]:
        self.list_calls += 1
        if self.list_error is not None:
            raise GitHubProviderError(self.list_error)
        return [Label(name=name, description="", color="ffffff") for name in self.existing]

    def create_label(self, name: str, color: str, description: str) -> bool:
        self.created.append((name, color, description))
        if self.create_error is not None:
            raise GitHubProviderError(self.create_error)
        return name not in self.appears


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def _make_repo(root: Path, remotes: dict[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    for name, url in (remotes or {"origin": _ORIGIN}).items():
        _git(root, "remote", "add", name, url)
    (root / "README.md").write_text("# widget\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "notes.md").write_text("unrelated\n", encoding="utf-8")
    return root


@pytest.fixture
def repo(outside_project_tmp_path: Path) -> Path:
    return _make_repo(outside_project_tmp_path / "repo")


def _env(
    repo: Path,
    bundle_data: Path,
    stub: StubLabels | None = None,
    *,
    interactive: bool = False,
    answers: list[str] | None = None,
    clis: tuple[str, ...] = ("claude", "codex"),
    load_bundle: Callable[[], Bundle] | None = None,
) -> InitEnvironment:
    pending = list(answers or [])
    labels = stub or StubLabels()

    def ask(prompt: str) -> str:
        if not pending:
            raise EOFError(prompt)
        return pending.pop(0)

    return InitEnvironment(
        cwd=repo,
        interactive=interactive,
        which=lambda b: f"/usr/bin/{b}" if b in clis else None,
        ask=ask,
        load_bundle=load_bundle or (lambda: load_bundle_from(bundle_data)),
        label_client=lambda _repo, _root: labels,
    )


def _recording(env: InitEnvironment, stub: StubLabels) -> list[str]:
    """Make ``env`` record the repository of every label client it creates."""
    repos: list[str] = []

    def client(repo: str, _root: Path) -> StubLabels:
        repos.append(repo)
        return stub

    env.label_client = client
    return repos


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


def _install(repo: Path, bundle_data: Path, profile: str = "default") -> None:
    assert run_init(InitOptions(profile=profile), _env(repo, bundle_data)) == 0


def _tmp_files(root: Path) -> list[str]:
    return [
        p.relative_to(root).as_posix()
        for p in root.rglob("*.tmp")
        if ".git" not in p.relative_to(root).parts
    ]


class TestFirstInstall:
    def test_installs_everything_and_validates(
        self,
        repo: Path,
        bundle_data: Path,
        bundle: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        stub = StubLabels(existing=["type:Feature"])
        code = run_init(
            InitOptions(profile="default", setup_labels=True), _env(repo, bundle_data, stub)
        )
        out = capsys.readouterr().out
        assert code == 0
        for f in bundle.files():
            assert (repo / f.path).read_bytes() == f.read_bytes()
        for name in bundle.skills:
            assert os.readlink(repo / ".agents" / "skills" / name) == f"../../.claude/skills/{name}"
            assert (repo / ".agents" / "skills" / name).resolve().is_dir()
        manifest = parse_manifest((repo / ".kaji" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest == bundle_manifest(bundle)
        for entry in manifest.files:
            digest = hashlib.sha256((repo / entry.path).read_bytes()).hexdigest()
            assert digest == entry.sha256
        assert not any(".gitignore" in f.path or "config" in f.path for f in manifest.files)
        local = (repo / ".kaji" / "config.local.toml").read_text(encoding="utf-8")
        assert local == '[execution]\nprofile = "default"\n'
        for rel in (".kaji/config.local.toml", ".kaji-artifacts/baseline/baseline.json"):
            assert subprocess.run(["git", "check-ignore", "-q", rel], cwd=repo).returncode == 0
        assert "repo=acme/widget default_branch=main git_remote=origin" in out
        assert [name for name, _, _ in stub.created] == _REQUIRED[1:]
        assert (repo / "docs" / "notes.md").read_text(encoding="utf-8") == "unrelated\n"
        assert "git add .kaji .claude .agents .kaji-artifacts/.gitignore" in out
        monkeypatch.chdir(repo)
        workflows = sorted(str(p) for p in (repo / ".kaji" / "wf" / "official").glob("*.yaml"))
        assert len(workflows) == 3
        assert main(["validate", *workflows]) == 0

    def test_interactive_choices_and_label_approval(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubLabels()
        env = _env(repo, bundle_data, stub, interactive=True, answers=["", "y"])
        assert run_init(InitOptions(), env) == 0
        assert 'profile = "default"' in (repo / ".kaji/config.local.toml").read_text()
        assert [name for name, _, _ in stub.created] == _REQUIRED
        assert "(recommended)" in capsys.readouterr().out

    def test_declined_labels_keep_local_install(self, repo: Path, bundle_data: Path) -> None:
        stub = StubLabels()
        env = _env(repo, bundle_data, stub, interactive=True, answers=["2", "n"])
        assert run_init(InitOptions(), env) == 0
        assert stub.created == []
        assert 'profile = "claude-only"' in (repo / ".kaji/config.local.toml").read_text()
        assert (repo / ".kaji" / "config.toml").is_file()

    def test_non_interactive_without_setup_labels_only_reports(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubLabels()
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data, stub)) == 0
        assert stub.created == []
        assert "kaji init --setup-labels" in capsys.readouterr().out


class TestInstalled:
    def test_rerun_changes_only_the_personal_profile(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _install(repo, bundle_data)
        before = _snapshot(repo)
        stub = StubLabels()
        assert run_init(InitOptions(profile="codex-only"), _env(repo, bundle_data, stub)) == 0
        after = _snapshot(repo)
        changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
        assert changed == {".kaji/config.local.toml"}
        assert stub.list_calls == 0
        assert "default -> codex-only" in capsys.readouterr().out

    def test_starter_shaped_repo_without_manifest(self, repo: Path, bundle_data: Path) -> None:
        _install(repo, bundle_data)
        (repo / ".kaji" / "manifest.json").unlink()
        (repo / ".kaji" / "config.local.toml").unlink()
        before = _snapshot(repo)
        assert run_init(InitOptions(profile="claude-only"), _env(repo, bundle_data)) == 0
        after = _snapshot(repo)
        assert {k for k in after if before.get(k) != after.get(k)} == {".kaji/config.local.toml"}

    def test_existing_profile_is_kept_and_other_keys_preserved(
        self, repo: Path, bundle_data: Path
    ) -> None:
        _install(repo, bundle_data)
        local = repo / ".kaji" / "config.local.toml"
        local.write_text(
            '# mine\n[execution]\nprofile = "codex-only"\n\n[provider.github]\nrepo = "me/fork"\n',
            encoding="utf-8",
        )
        text = local.read_text(encoding="utf-8")
        assert run_init(InitOptions(), _env(repo, bundle_data)) == 0
        assert local.read_text(encoding="utf-8") == text
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 0
        assert local.read_text(encoding="utf-8") == text.replace("codex-only", "default")

    def test_edited_managed_file_does_not_rebase_manifest(
        self, repo: Path, bundle_data: Path
    ) -> None:
        _install(repo, bundle_data)
        manifest = (repo / ".kaji" / "manifest.json").read_bytes()
        skill = repo / ".claude" / "skills" / "kaji-issue-design" / "SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nlocal edit\n", encoding="utf-8")
        assert run_init(InitOptions(profile="claude-only"), _env(repo, bundle_data)) == 0
        assert (repo / ".kaji" / "manifest.json").read_bytes() == manifest

    def test_manifest_repo_does_not_need_the_bundle(self, repo: Path, bundle_data: Path) -> None:
        _install(repo, bundle_data)

        def unavailable() -> Bundle:
            raise BundleUnavailableError("editable install")

        env = _env(repo, bundle_data, load_bundle=unavailable)
        assert run_init(InitOptions(profile="codex-only"), env) == 0
        assert 'profile = "codex-only"' in (repo / ".kaji/config.local.toml").read_text()

    @pytest.mark.parametrize("starter_shaped", [False, True])
    def test_without_manifest_and_bundle_nothing_is_written(
        self, repo: Path, bundle_data: Path, starter_shaped: bool
    ) -> None:
        if starter_shaped:
            _install(repo, bundle_data)
            (repo / ".kaji" / "manifest.json").unlink()
        before = _snapshot(repo)

        def unavailable() -> Bundle:
            raise BundleUnavailableError("editable install")

        env = _env(repo, bundle_data, load_bundle=unavailable)
        assert run_init(InitOptions(profile="codex-only"), env) == 3
        assert _snapshot(repo) == before

    def test_setup_labels_on_installed_repo_creates_only_missing(
        self, repo: Path, bundle_data: Path
    ) -> None:
        _install(repo, bundle_data)
        stub = StubLabels(existing=_REQUIRED[:5])
        assert run_init(InitOptions(setup_labels=True), _env(repo, bundle_data, stub)) == 0
        assert [name for name, _, _ in stub.created] == _REQUIRED[5:]

    @pytest.mark.parametrize("kind", ["file", "link"])
    def test_profile_change_keeps_mode_and_unrelated_tmp(
        self, repo: Path, bundle_data: Path, outside_project_tmp_path: Path, kind: str
    ) -> None:
        _install(repo, bundle_data)
        local = repo / ".kaji" / "config.local.toml"
        local.chmod(0o600)
        fixed_tmp = repo / ".kaji" / "config.local.toml.tmp"
        outside = outside_project_tmp_path / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        if kind == "file":
            fixed_tmp.write_text("unrelated\n", encoding="utf-8")
        else:
            fixed_tmp.symlink_to(outside)
        assert run_init(InitOptions(profile="codex-only"), _env(repo, bundle_data)) == 0
        assert local.read_text(encoding="utf-8") == '[execution]\nprofile = "codex-only"\n'
        assert stat.S_IMODE(os.lstat(local).st_mode) == 0o600
        if kind == "file":
            assert fixed_tmp.read_text(encoding="utf-8") == "unrelated\n"
        else:
            assert os.readlink(fixed_tmp) == str(outside)
        assert outside.read_text(encoding="utf-8") == "outside\n"
        assert _tmp_files(repo) == [".kaji/config.local.toml.tmp"]

    def test_profile_change_keeps_comment_and_crlf_bytes(
        self, repo: Path, bundle_data: Path
    ) -> None:
        _install(repo, bundle_data)
        local = repo / ".kaji" / "config.local.toml"
        original = b'# mine\r\n[execution]\r\nprofile = "default" # preserve me\r\n'
        local.write_bytes(original)
        assert run_init(InitOptions(profile="claude-only"), _env(repo, bundle_data)) == 0
        assert local.read_bytes() == original.replace(b'"default"', b'"claude-only"')

    def test_empty_manifest_with_removed_assets_stops(self, repo: Path, bundle_data: Path) -> None:
        _install(repo, bundle_data)
        manifest = repo / ".kaji" / "manifest.json"
        document = json.loads(manifest.read_text(encoding="utf-8"))
        document.update(files=[], links=[])
        manifest.write_text(json.dumps(document), encoding="utf-8")
        shutil.rmtree(repo / ".kaji" / "wf")
        shutil.rmtree(repo / ".claude" / "skills")
        shutil.rmtree(repo / ".agents")
        before = _snapshot(repo)
        stub = StubLabels()
        env = _env(repo, bundle_data, stub)
        assert run_init(InitOptions(profile="codex-only", setup_labels=True), env) == 1
        assert _snapshot(repo) == before
        assert stub.list_calls == 0 and stub.created == []


class TestInstalledRemote:
    """In an adopted repository ``--remote`` is checked, and labels go to the shared repository."""

    _OVERLAY = '[execution]\nprofile = "default"\n\n[provider.github]\nrepo = "other/fork"\n'

    @pytest.fixture
    def adopted(self, outside_project_tmp_path: Path, bundle_data: Path) -> Path:
        repo = _make_repo(outside_project_tmp_path / "repo")
        _install(repo, bundle_data)
        _git(repo, "remote", "add", "fork", "git@github.com:other/fork.git")
        (repo / ".kaji" / "config.local.toml").write_text(self._OVERLAY, encoding="utf-8")
        return repo

    @pytest.mark.parametrize("remote", ["nope", "fork"])
    def test_invalid_or_other_repo_stops_before_writing(
        self, adopted: Path, bundle_data: Path, remote: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _snapshot(adopted)
        stub = StubLabels()
        env = _env(adopted, bundle_data, stub)
        repos = _recording(env, stub)
        options = InitOptions(profile="codex-only", remote=remote, setup_labels=True)
        assert run_init(options, env) == 2
        assert _snapshot(adopted) == before
        assert repos == [] and stub.list_calls == 0 and stub.created == []
        assert f"{remote!r}" in capsys.readouterr().err

    def test_retry_targets_the_repo_of_the_first_install(
        self, outside_project_tmp_path: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _make_repo(outside_project_tmp_path / "repo")
        (repo / ".kaji").mkdir()
        (repo / ".kaji" / "config.local.toml").write_text(self._OVERLAY, encoding="utf-8")
        first = StubLabels()
        env = _env(repo, bundle_data, first, interactive=True, answers=["n"])
        first_repos = _recording(env, first)
        assert run_init(InitOptions(), env) == 0
        out = capsys.readouterr()
        assert first.created == []
        assert "missing in acme/widget" in out.out
        assert "other/fork" in out.err
        retry = StubLabels()
        env = _env(repo, bundle_data, retry)
        retry_repos = _recording(env, retry)
        assert run_init(InitOptions(remote="origin", setup_labels=True), env) == 0
        assert set(first_repos) == set(retry_repos) == {"acme/widget"}
        assert [name for name, _, _ in retry.created] == _REQUIRED
        out = capsys.readouterr()
        assert "labels repository: acme/widget" in out.out
        assert "does not check or create labels there" in out.err


class TestBlocked:
    def _assert_stops(
        self,
        repo: Path,
        bundle_data: Path,
        capsys: pytest.CaptureFixture[str],
        expected: str,
        *,
        options: InitOptions | None = None,
    ) -> StubLabels:
        before = _snapshot(repo)
        stub = StubLabels()
        env = _env(repo, bundle_data, stub)
        assert run_init(options or InitOptions(profile="default", setup_labels=True), env) == 1
        assert _snapshot(repo) == before
        assert stub.list_calls == 0 and stub.created == []
        err = capsys.readouterr().err
        assert expected in err
        assert "never deletes or overwrites" in err
        return stub

    def test_partial_install(
        self, repo: Path, bundle_data: Path, bundle: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        f = bundle.files()[0]
        (repo / f.path).parent.mkdir(parents=True)
        (repo / f.path).write_bytes(f.read_bytes())
        self._assert_stops(repo, bundle_data, capsys, f"same as bundled (1):\n    {f.path}")

    def test_name_conflict_with_different_content(
        self, repo: Path, bundle_data: Path, bundle: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        f = bundle.files()[0]
        (repo / f.path).parent.mkdir(parents=True)
        (repo / f.path).write_text("mine\n", encoding="utf-8")
        self._assert_stops(repo, bundle_data, capsys, f"different content (1):\n    {f.path}")

    def test_directory_where_a_file_belongs(
        self, repo: Path, bundle_data: Path, bundle: Bundle, capsys: pytest.CaptureFixture[str]
    ) -> None:
        f = bundle.files()[0]
        (repo / f.path).mkdir(parents=True)
        self._assert_stops(repo, bundle_data, capsys, "wrong kind (1)")

    @pytest.mark.parametrize("rel", [".kaji/.gitignore", ".kaji-artifacts/.gitignore"])
    def test_existing_gitignore(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str], rel: str
    ) -> None:
        (repo / rel).parent.mkdir(parents=True)
        (repo / rel).write_text("other\n", encoding="utf-8")
        self._assert_stops(repo, bundle_data, capsys, rel)

    def test_everything_but_config_is_a_partial_install(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _install(repo, bundle_data)
        (repo / ".kaji" / "config.toml").unlink()
        self._assert_stops(repo, bundle_data, capsys, "absent (1):\n    .kaji/config.toml")

    @pytest.mark.parametrize("starter_shaped", [False, True])
    @pytest.mark.parametrize("damage", ["missing", "retarget"])
    def test_broken_skill_link(
        self,
        repo: Path,
        bundle_data: Path,
        capsys: pytest.CaptureFixture[str],
        starter_shaped: bool,
        damage: str,
    ) -> None:
        _install(repo, bundle_data)
        if starter_shaped:
            (repo / ".kaji" / "manifest.json").unlink()
        link = repo / ".agents" / "skills" / "kaji-issue-design"
        link.unlink()
        if damage == "retarget":
            link.symlink_to("../../.claude/skills/kaji-issue-implement")
        expected = "    .agents/skills/kaji-issue-design\n" if damage == "missing" else "links to"
        stub = self._assert_stops(
            repo, bundle_data, capsys, expected, options=InitOptions(profile="codex-only")
        )
        assert stub.created == []
        assert 'profile = "default"' in (repo / ".kaji/config.local.toml").read_text()

    def test_parent_is_a_regular_file(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / ".claude").mkdir()
        (repo / ".claude" / "skills").write_text("not a dir\n", encoding="utf-8")
        self._assert_stops(repo, bundle_data, capsys, ".claude/skills is not a directory")

    def test_parent_links_outside_the_repository(
        self,
        repo: Path,
        bundle_data: Path,
        outside_project_tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        outside = outside_project_tmp_path / "elsewhere"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep\n", encoding="utf-8")
        (repo / ".kaji").symlink_to(outside)
        before_outside = _snapshot(outside)
        self._assert_stops(repo, bundle_data, capsys, "invalid parent")
        assert _snapshot(outside) == before_outside

    def test_kaji_is_a_regular_file(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / ".kaji").write_text("not a dir\n", encoding="utf-8")
        self._assert_stops(repo, bundle_data, capsys, ".kaji is not a directory")

    def test_kaji_link_manifest_is_not_read(
        self,
        repo: Path,
        bundle_data: Path,
        outside_project_tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        outside = outside_project_tmp_path / "elsewhere"
        outside.mkdir()
        (outside / "manifest.json").write_text("{}", encoding="utf-8")
        (repo / ".kaji").symlink_to(outside)
        self._assert_stops(repo, bundle_data, capsys, ".kaji is not a directory")
        assert (outside / "manifest.json").read_text(encoding="utf-8") == "{}"

    @pytest.mark.parametrize("kind", ["file", "link"])
    def test_kaji_not_a_directory_without_bundle(
        self,
        repo: Path,
        bundle_data: Path,
        outside_project_tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        kind: str,
    ) -> None:
        if kind == "file":
            (repo / ".kaji").write_text("not a dir\n", encoding="utf-8")
        else:
            outside = outside_project_tmp_path / "elsewhere"
            outside.mkdir()
            (outside / "manifest.json").write_text("{}", encoding="utf-8")
            (repo / ".kaji").symlink_to(outside)
        before = _snapshot(repo)

        def unavailable() -> Bundle:
            raise BundleUnavailableError("editable install")

        env = _env(repo, bundle_data, load_bundle=unavailable)
        assert run_init(InitOptions(profile="default"), env) == 1
        assert _snapshot(repo) == before
        err = capsys.readouterr().err
        assert ".kaji  (.kaji is not a directory)" in err
        assert "invalid .kaji/manifest.json" not in err


class TestClassification:
    def test_states(self, repo: Path, bundle_data: Path, bundle: Bundle) -> None:
        files, links, extras = classification_inputs(
            bundle_manifest(bundle), manifest_is_planned=True
        )

        def kind() -> RepoStateKind:
            return classify_repo(
                repo, managed_files=files, managed_links=links, extra_files=extras
            ).kind

        assert kind() is RepoStateKind.FRESH
        _install(repo, bundle_data)
        assert kind() is RepoStateKind.INSTALLED
        (repo / ".kaji" / "config.toml").unlink()
        assert kind() is RepoStateKind.BLOCKED


class _Faults:
    """Fails the publish of one target at one stage (write / fsync / link)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, target: str, stage: str) -> None:
        self.target = target
        self.stage = stage
        self.current: Path | None = None
        real_create = fsio._create_unique_temp
        real_write = fsio._write_all
        real_fsync = os.fsync
        real_link = os.link

        def create(path: Path) -> tuple[int, str]:
            self.current = path
            return real_create(path)

        def write_all(fd: int, data: bytes) -> None:
            if self._hit("write"):
                real_write(fd, data[: len(data) // 2])
                raise OSError(errno.ENOSPC, "No space left on device")
            real_write(fd, data)

        def fsync(fd: int) -> None:
            if self._hit("fsync"):
                raise OSError(errno.EIO, "fsync failed")
            real_fsync(fd)

        def link(src: str, dst: str | Path) -> None:
            if self._hit("link"):
                raise OSError(errno.EPERM, "hard links not supported")
            real_link(src, dst)

        monkeypatch.setattr(fsio, "_create_unique_temp", create)
        monkeypatch.setattr(fsio, "_write_all", write_all)
        monkeypatch.setattr(os, "fsync", fsync)
        monkeypatch.setattr(os, "link", link)

    def _hit(self, stage: str) -> bool:
        return (
            stage == self.stage
            and self.current is not None
            and self.current.as_posix().endswith(self.target)
        )


class TestFailureRecovery:
    @pytest.mark.parametrize("stage", ["write", "fsync", "link"])
    @pytest.mark.parametrize("target", ["bundled", ".kaji/manifest.json", ".kaji/config.toml"])
    def test_failed_publish_leaves_no_final_path_and_rerun_stops(
        self,
        repo: Path,
        bundle_data: Path,
        bundle: Bundle,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        stage: str,
        target: str,
    ) -> None:
        rel = bundle.files()[5].path.as_posix() if target == "bundled" else target
        with monkeypatch.context() as patch:
            _Faults(patch, rel, stage)
            assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 3
        err = capsys.readouterr().err
        assert f"failed to write {rel}" in err
        assert not (repo / rel).exists()
        assert not (repo / ".kaji" / "config.toml").exists()
        assert not (repo / ".kaji" / "config.local.toml").exists()
        assert _tmp_files(repo) == []
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 1
        err = capsys.readouterr().err
        assert "absent" in err and "same as bundled" in err
        assert "git status" in err

    def test_temporary_file_cleanup_failure_only_warns(
        self,
        repo: Path,
        bundle_data: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        real_unlink = os.unlink

        def unlink(path: str | Path, *args: object, **kwargs: object) -> None:
            if Path(path).name.startswith(".manifest.json."):
                raise OSError(errno.EBUSY, "busy")
            real_unlink(path)

        with monkeypatch.context() as patch:
            patch.setattr(os, "unlink", unlink)
            assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 0
        assert "could not remove its temporary file" in capsys.readouterr().err
        assert len(_tmp_files(repo)) == 1
        assert run_init(InitOptions(profile="claude-only"), _env(repo, bundle_data)) == 0


class TestRemoteAndProfile:
    def test_ambiguous_remotes(self, outside_project_tmp_path: Path, bundle_data: Path) -> None:
        repo = _make_repo(
            outside_project_tmp_path / "repo",
            {"origin": "git@github.com:me/widget.git", "upstream": _ORIGIN},
        )
        before = _snapshot(repo)
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 2
        assert _snapshot(repo) == before
        assert (
            run_init(InitOptions(profile="default", remote="upstream"), _env(repo, bundle_data))
            == 0
        )
        config = (repo / ".kaji" / "config.toml").read_text(encoding="utf-8")
        assert 'repo = "acme/widget"' in config and 'git_remote = "upstream"' in config

    def test_trailing_space_in_repository_path(
        self, outside_project_tmp_path: Path, bundle_data: Path
    ) -> None:
        spaced = _make_repo(outside_project_tmp_path / "project ")
        sibling = _make_repo(
            outside_project_tmp_path / "project", {"origin": "git@github.com:other/sibling.git"}
        )
        before = _snapshot(sibling)
        assert run_init(InitOptions(profile="default"), _env(spaced, bundle_data)) == 0
        assert _snapshot(sibling) == before
        assert (spaced / ".kaji" / "config.toml").is_file()
        assert 'repo = "acme/widget"' in (spaced / ".kaji" / "config.toml").read_text()

    def test_non_bmp_default_branch_writes_readable_config(
        self, repo: Path, bundle_data: Path
    ) -> None:
        _git(repo, "symbolic-ref", "HEAD", "refs/heads/main🚀")
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 0
        data = tomllib.loads((repo / ".kaji" / "config.toml").read_text(encoding="utf-8"))
        assert data["provider"]["github"]["default_branch"] == "main🚀"
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 0

    def test_no_github_remote(self, outside_project_tmp_path: Path, bundle_data: Path) -> None:
        repo = _make_repo(
            outside_project_tmp_path / "repo", {"origin": "git@gitlab.com:acme/widget.git"}
        )
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 2

    def test_outside_a_git_repository(
        self, outside_project_tmp_path: Path, bundle_data: Path
    ) -> None:
        plain = outside_project_tmp_path / "plain"
        plain.mkdir()
        assert run_init(InitOptions(profile="default"), _env(plain, bundle_data)) == 2

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            (InitOptions(), "kaji init --profile default"),
            (InitOptions(profile="nope"), "is not defined"),
        ],
    )
    def test_profile_must_be_chosen(
        self,
        repo: Path,
        bundle_data: Path,
        capsys: pytest.CaptureFixture[str],
        options: InitOptions,
        message: str,
    ) -> None:
        before = _snapshot(repo)
        assert run_init(options, _env(repo, bundle_data)) == 2
        assert _snapshot(repo) == before
        assert message in capsys.readouterr().err

    def test_no_cli_detected(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env = _env(repo, bundle_data, interactive=True, clis=())
        assert run_init(InitOptions(), env) == 2
        assert "install claude or codex" in capsys.readouterr().err

    def test_profile_with_undetected_cli_warns(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env = _env(repo, bundle_data, clis=("claude",))
        assert run_init(InitOptions(profile="codex-only"), env) == 0
        assert "codex, which is not on PATH" in capsys.readouterr().err

    def test_tracked_local_config_in_fresh_repo(self, repo: Path, bundle_data: Path) -> None:
        (repo / ".kaji").mkdir()
        (repo / ".kaji" / "config.local.toml").write_text("[execution]\n", encoding="utf-8")
        _git(repo, "add", ".kaji/config.local.toml")
        before = _snapshot(repo)
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data)) == 2
        assert _snapshot(repo) == before

    def test_symlinked_local_config(
        self, repo: Path, bundle_data: Path, outside_project_tmp_path: Path
    ) -> None:
        _install(repo, bundle_data)
        target = outside_project_tmp_path / "shared.toml"
        target.write_text('[execution]\nprofile = "default"\n', encoding="utf-8")
        local = repo / ".kaji" / "config.local.toml"
        local.unlink()
        local.symlink_to(target)
        assert run_init(InitOptions(profile="codex-only"), _env(repo, bundle_data)) == 2
        assert target.read_text(encoding="utf-8") == '[execution]\nprofile = "default"\n'

    def test_installed_local_config_must_be_ignored(self, repo: Path, bundle_data: Path) -> None:
        _install(repo, bundle_data)
        (repo / ".kaji" / ".gitignore").unlink()
        before = _snapshot(repo)
        assert run_init(InitOptions(profile="codex-only"), _env(repo, bundle_data)) == 2
        assert _snapshot(repo) == before

    def test_broken_local_config(self, repo: Path, bundle_data: Path) -> None:
        _install(repo, bundle_data)
        (repo / ".kaji" / "config.local.toml").write_text("[execution\n", encoding="utf-8")
        assert run_init(InitOptions(profile="codex-only"), _env(repo, bundle_data)) == 2


class TestDryRun:
    def test_fresh_dry_run_changes_nothing(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _snapshot(repo)
        stub = StubLabels(existing=["type:bug"])
        assert (
            run_init(InitOptions(dry_run=True, setup_labels=True), _env(repo, bundle_data, stub))
            == 0
        )
        assert _snapshot(repo) == before
        assert stub.created == []
        out = capsys.readouterr().out
        assert "local changes:" in out and "GitHub changes:" in out
        assert "provider.github: repo=acme/widget" in out
        assert "candidates: default, claude-only, codex-only" in out
        assert "labels to create after approval: type:feature, type:refactor" in out

    def test_dry_run_shows_unresolved_remote(
        self, outside_project_tmp_path: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _make_repo(
            outside_project_tmp_path / "repo",
            {"origin": "git@github.com:me/widget.git", "upstream": _ORIGIN},
        )
        assert run_init(InitOptions(dry_run=True), _env(repo, bundle_data)) == 0
        out = capsys.readouterr().out
        assert "origin -> me/widget" in out and "upstream -> acme/widget" in out

    def test_installed_dry_run(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _install(repo, bundle_data)
        capsys.readouterr()
        before = _snapshot(repo)
        assert (
            run_init(InitOptions(dry_run=True, profile="codex-only"), _env(repo, bundle_data)) == 0
        )
        assert _snapshot(repo) == before
        out = capsys.readouterr().out
        assert "default -> codex-only" in out
        assert "labels: not checked" in out


class TestLabelEdgeCases:
    def _many(self) -> list[str]:
        names = [f"area:{i:03d}" for i in range(239)] + _REQUIRED
        assert len(names) == 250 and names.index(_REQUIRED[0]) >= 200
        return names

    def test_labels_beyond_200_are_seen(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubLabels(existing=self._many())
        assert run_init(InitOptions(dry_run=True), _env(repo, bundle_data, stub)) == 0
        assert "labels: none (all required labels exist)" in capsys.readouterr().out
        env = _env(repo, bundle_data, stub, interactive=True, answers=[""])
        assert run_init(InitOptions(), env) == 0
        assert stub.created == []
        assert "Create these" not in capsys.readouterr().out

    def test_listing_failure_does_not_create(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubLabels(list_error="HTTP 502 while paginating")
        assert run_init(InitOptions(profile="default"), _env(repo, bundle_data, stub)) == 0
        assert stub.created == []
        assert "could not check the existing labels" in capsys.readouterr().out
        assert run_init(InitOptions(setup_labels=True), _env(repo, bundle_data, stub)) == 3
        assert stub.created == []

    def test_permission_failure_keeps_local_install(
        self, repo: Path, bundle_data: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubLabels(create_error="HTTP 403: Resource not accessible")
        env = _env(repo, bundle_data, stub)
        assert run_init(InitOptions(profile="default", setup_labels=True), env) == 3
        assert (repo / ".kaji" / "config.toml").is_file()
        assert (repo / ".kaji" / "config.local.toml").is_file()
        assert "kaji init --setup-labels" in capsys.readouterr().err

    def test_label_created_concurrently_counts_as_created(
        self, repo: Path, bundle_data: Path
    ) -> None:
        stub = StubLabels(appears=("type:bug",))
        env = _env(repo, bundle_data, stub)
        assert run_init(InitOptions(profile="default", setup_labels=True), env) == 0
        assert len(stub.created) == len(_REQUIRED)


def test_manifest_json_is_stable(repo: Path, bundle_data: Path, bundle: Bundle) -> None:
    _install(repo, bundle_data)
    document = json.loads((repo / ".kaji" / "manifest.json").read_text(encoding="utf-8"))
    assert document["kaji_version"] == bundle.kaji_version
    assert [f["path"] for f in document["files"]] == sorted(f["path"] for f in document["files"])


@pytest.fixture(autouse=True)
def _no_real_gh(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("GH_TOKEN", "invalid-token-for-tests")
    yield

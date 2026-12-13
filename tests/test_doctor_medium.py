"""Medium tests for ``kaji doctor`` (Issue #671).

Real git repositories outside the project (``outside_project_tmp_path``), installed with the real
``kaji init`` logic from this repository's bundle. ``gh`` is a stub script on ``PATH`` that answers
the version, token, and API calls and records every call (arguments and whether ``GH_TOKEN`` was
set). ``claude`` / ``codex`` are switched by their presence on ``PATH``. No external service.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from kaji_harness import distribution
from kaji_harness.commands.doctor import run_doctor
from kaji_harness.commands.init import InitEnvironment, InitOptions, run_init
from kaji_harness.commands.main import main
from kaji_harness.config import (
    ExecutionConfig,
    GitHubProviderConfig,
    KajiConfig,
    PathsConfig,
    ProviderConfig,
)
from kaji_harness.distribution import load_bundle_from
from kaji_harness.distribution._builder import plan_bundle, read_kaji_version, write_bundle
from kaji_harness.doctor import CheckResult, DoctorContext, Status
from kaji_harness.doctor import checks as doctor_checks
from kaji_harness.doctor import proc as doctor_proc
from kaji_harness.models import Step, Workflow
from kaji_harness.profiles import ProfileSelection
from kaji_harness.providers.models import Label
from kaji_harness.repo_init.manifest import MANIFEST_PATH, parse_manifest

pytestmark = pytest.mark.medium

REPO_ROOT = Path(__file__).resolve().parents[1]
SECRET = "SECRET-xyz"
_REPO_A = "acme/widget"
_REPO_B = "acme/fork"
_ALL_LABELS = [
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

_GH_STUB = r"""#!/bin/sh
tok=no
[ -n "$GH_TOKEN" ] && tok=yes
printf '%s|token=%s|nu=%s|pd=%s\n' "$*" "$tok" "$GH_NO_UPDATE_NOTIFIER" "$GH_PROMPT_DISABLED" >> "$GH_STUB_LOG"
fail() { echo "SECRET-xyz stderr" >&2; echo "SECRET-xyz stdout"; exit 1; }
case "$1 $2" in
  "auth status"|"auth refresh"|"auth login") echo "FORBIDDEN $1 $2" >> "$GH_STUB_LOG"; fail ;;
esac
if [ "$1" = "--version" ]; then
  echo "gh version ${GH_STUB_VERSION:-2.60.0} (2024-10-01)"; exit 0
fi
if [ "$1 $2" = "auth token" ]; then
  for a in "$@"; do
    if [ "$a" = "--help" ]; then
      echo "Flags:"; echo "  -h, --hostname string"
      [ "${GH_STUB_NO_REFRESH:-1}" = 1 ] && echo "      --no-refresh   Do not refresh"
      exit 0
    fi
    if [ "$a" = "--no-refresh" ] && [ "${GH_STUB_NO_REFRESH:-1}" != 1 ]; then
      echo "unknown flag: --no-refresh" >&2; exit 1
    fi
  done
  [ "${GH_STUB_AUTH:-ok}" = ok ] || fail
  echo "SECRET-xyz-token"; exit 0
fi
if [ "$1" = api ]; then
  [ -n "$GH_TOKEN" ] || { echo "FORBIDDEN api without GH_TOKEN" >> "$GH_STUB_LOG"; fail; }
  [ "$2 $3" = "--method GET" ] || { echo "FORBIDDEN non-GET api" >> "$GH_STUB_LOG"; fail; }
  [ "$4 $5" = "--hostname github.com" ] || { echo "FORBIDDEN api without --hostname" >> "$GH_STUB_LOG"; fail; }
  case "$*" in
    *labels*) mode="${GH_STUB_LABELS:-all}" ;;
    *) mode="${GH_STUB_API:-ok}" ;;
  esac
  case "$mode" in
    sleep) exec sleep 5 ;;
    fail) fail ;;
    ok) echo '{}'; exit 0 ;;
    all) echo "$GH_STUB_ALL_LABELS"; exit 0 ;;
    missing) echo '[[{"name": "type:feature"}]]'; exit 0 ;;
  esac
fi
echo "FORBIDDEN unknown: $*" >> "$GH_STUB_LOG"
fail
"""

_AGENT_STUB = """#!/bin/sh
echo "stub agent must not be started" >> "$GH_STUB_LOG"
exit 99
"""


@pytest.fixture(scope="module")
def bundle_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = tmp_path_factory.mktemp("doctor-bundle") / "data"
    write_bundle(plan_bundle(REPO_ROOT), data)
    return data


class Env:
    """The stub ``PATH`` and the ``gh`` call log of one test."""

    def __init__(self, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.stubs = base / "stubs"
        self.stubs.mkdir()
        self.log = base / "gh.log"
        self.log.touch()
        self.gh_config = base / "gh-config"
        self.gh_config.mkdir()
        (self.gh_config / "hosts.yml").write_text("github.com:\n  user: me\n", encoding="utf-8")
        self.monkeypatch = monkeypatch
        self._write("gh", _GH_STUB)
        for name in ("claude", "codex"):
            self._write(name, _AGENT_STUB)
        git_dir = str(Path(shutil.which("git") or "/usr/bin/git").parent)
        path = os.pathsep.join(dict.fromkeys([str(self.stubs), git_dir, "/usr/bin", "/bin"]))
        monkeypatch.setenv("PATH", path)
        monkeypatch.setenv("GH_STUB_LOG", str(self.log))
        monkeypatch.setenv("GH_CONFIG_DIR", str(self.gh_config))
        monkeypatch.setenv("GH_STUB_ALL_LABELS", json.dumps([[{"name": n} for n in _ALL_LABELS]]))
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_HOST", "GH_ENTERPRISE_TOKEN"):
            monkeypatch.delenv(name, raising=False)

    def _write(self, name: str, body: str) -> None:
        (self.stubs / name).write_text(body, encoding="utf-8")
        (self.stubs / name).chmod(0o755)

    def remove(self, name: str) -> None:
        (self.stubs / name).unlink()

    def set(self, **values: str) -> None:
        for key, value in values.items():
            self.monkeypatch.setenv(f"GH_STUB_{key.upper()}", value)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines()


@pytest.fixture
def env(outside_project_tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return Env(outside_project_tmp_path, monkeypatch)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class _AllLabels:
    """Label client for the installing ``kaji init``: every required label exists."""

    def list_labels_all(self) -> list[Label]:
        return [Label(name=name, description="", color="ffffff") for name in _ALL_LABELS]

    def create_label(self, name: str, color: str, description: str) -> bool:
        raise AssertionError("labels must not be created")


def _install(
    root: Path, bundle_data: Path, *, profile: str = "default", origin: str = _REPO_A
) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "remote", "add", "origin", f"https://github.com/{origin}.git")
    (root / "README.md").write_text("# widget\n", encoding="utf-8")
    environment = InitEnvironment(
        cwd=root,
        interactive=False,
        which=lambda b: f"/usr/bin/{b}",
        ask=lambda prompt: "",
        load_bundle=lambda: load_bundle_from(bundle_data),
        label_client=lambda _repo, _root: _AllLabels(),
    )
    assert run_init(InitOptions(profile=profile), environment) == 0
    (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "chore: adopt kaji")
    return root


@pytest.fixture
def repo(outside_project_tmp_path: Path, bundle_data: Path, env: Env) -> Path:
    return _install(outside_project_tmp_path / "repo", bundle_data)


def _version(repo: Path) -> str:
    """The kaji version ``kaji init`` records from this repository's bundle."""
    del repo
    return read_kaji_version(REPO_ROOT)


def _doctor(
    repo: Path, capsys: pytest.CaptureFixture[str], *, cwd: Path | None = None
) -> tuple[int, dict[str, str], str]:
    code = run_doctor(DoctorContext(cwd=cwd or repo, running_version=_version(repo)))
    captured = capsys.readouterr()
    assert SECRET not in captured.out
    assert SECRET not in captured.err
    return code, _statuses(captured.out), captured.out


def _statuses(out: str) -> dict[str, str]:
    statuses: dict[str, str] = {}
    for line in out.splitlines():
        match = re.match(r"^\[(OK|WARN|NG)\]\s+(\S+)", line)
        if match:
            statuses[match.group(2)] = match.group(1)
    return statuses


def _block(out: str, check_id: str) -> str:
    """The lines of one item (status line and its ``next:`` lines)."""
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if re.match(rf"^\[\w+\]\s+{check_id}\s", line))
    end = start + 1
    while end < len(lines) and lines[end].startswith(" "):
        end += 1
    return "\n".join(lines[start:end])


def _forbidden(env: Env) -> list[str]:
    return [line for line in env.calls() if line.startswith("FORBIDDEN") or "stub agent" in line]


_ALL_IDS = [
    "git",
    "config",
    "remote",
    "gh",
    "gh-auth",
    "labels",
    "workflows",
    "manifest",
    "agents",
    "uncommitted",
    "agents-md",
]


class TestScenarios:
    def test_healthy_repository_is_all_ok(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, statuses, out = _doctor(repo, capsys)
        assert statuses == dict.fromkeys(_ALL_IDS, "OK"), out
        assert code == 0
        assert out.splitlines()[-1] == "Summary: 11 OK, 0 WARN, 0 NG"
        assert _forbidden(env) == []

    def test_warnings_only_exit_zero(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _git(repo, "rm", "-q", "AGENTS.md")
        _git(repo, "commit", "-q", "-m", "drop agents")
        skill = next((repo / ".claude" / "skills").rglob("SKILL.md"))
        skill.write_text(skill.read_text(encoding="utf-8") + "\nlocal edit\n", encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["agents-md"] == "WARN"
        assert statuses["uncommitted"] == "WARN"
        assert statuses["manifest"] == "WARN"
        assert "NG" not in statuses.values(), out
        assert code == 0
        assert "develop / test / commit / worktree" in _block(out, "agents-md")
        assert "git add" in _block(out, "uncommitted")

    def test_untracked_shared_files_warn_when_git_hides_untracked(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _git(repo, "config", "status.showUntrackedFiles", "no")
        new_skill = repo / ".claude" / "skills" / "new-skill" / "SKILL.md"
        new_skill.parent.mkdir()
        new_skill.write_text("---\nname: new-skill\n---\n", encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["uncommitted"] == "WARN", out
        assert ".claude/skills/new-skill/SKILL.md" in _block(out, "uncommitted")
        assert code == 0

    def test_manifest_version_drift_is_warn(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = run_doctor(DoctorContext(cwd=repo, running_version="0.0.1"))
        statuses = _statuses(capsys.readouterr().out)
        assert statuses["manifest"] == "WARN"
        assert code == 0

    def test_multiple_ng_keep_independent_checks(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(auth="none")
        (repo / ".kaji" / "config.toml").write_text(f"[paths\n{SECRET}\n", encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert list(statuses) == _ALL_IDS
        assert statuses["config"] == "NG"
        assert "line 1" in _block(out, "config")
        for dependent in ("remote", "gh-auth", "labels", "workflows", "agents"):
            assert statuses[dependent] == "NG"
            assert "prerequisite config is NG" in _block(out, dependent)
        assert statuses["git"] == "OK"
        assert statuses["gh"] == "OK"
        assert statuses["agents-md"] == "OK"
        assert statuses["uncommitted"] == "WARN"

    def test_unauthenticated_gh_is_ng_with_login(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(auth="none")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["gh-auth"] == "NG"
        assert "next: gh auth login" in _block(out, "gh-auth")
        assert statuses["labels"] == "NG"
        assert "prerequisite gh-auth is NG" in _block(out, "labels")

    def test_label_network_failure_is_ng_not_missing(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(labels="fail")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["labels"] == "NG"
        assert "not determined" in _block(out, "labels")
        assert "kaji init --setup-labels" not in _block(out, "labels")

    def test_missing_labels_suggest_init(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(labels="missing")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert "next: kaji init --setup-labels" in _block(out, "labels")

    def test_starter_without_manifest_does_not_read_the_bundle(
        self,
        repo: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def no_bundle(*_args: object, **_kwargs: object) -> object:
            raise AssertionError("kaji doctor must not read the bundled data")

        monkeypatch.setattr(distribution, "load_bundle", no_bundle)
        monkeypatch.setattr(distribution, "load_bundle_from", no_bundle)
        _git(repo, "rm", "-q", MANIFEST_PATH)
        _git(repo, "commit", "-q", "-m", "starter has no manifest")
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["manifest"] == "OK"
        assert statuses == dict.fromkeys(_ALL_IDS, "OK"), out
        assert code == 0

    def test_starter_placeholder_repo_is_ng(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = repo / ".kaji" / "config.toml"
        text = config.read_text(encoding="utf-8")
        config.write_text(text.replace(f'"{_REPO_A}"', '"<owner>/<repo>"'), encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "placeholder")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["remote"] == "NG"
        assert f'repo = "{_REPO_A}"' in _block(out, "remote")
        assert not any("<owner>" in line for line in env.calls())

    def test_only_selected_cli_is_required(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.remove("codex")
        (repo / ".kaji" / "config.local.toml").write_text(
            '[execution]\nprofile = "claude-only"\n', encoding="utf-8"
        )
        code, statuses, _out = _doctor(repo, capsys)
        assert statuses["agents"] == "OK"
        assert code == 0
        (repo / ".kaji" / "config.local.toml").write_text(
            '[execution]\nprofile = "default"\n', encoding="utf-8"
        )
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["agents"] == "NG"
        assert "codex" in _block(out, "agents")
        assert "kaji init --profile claude-only" in _block(out, "agents")
        assert code == 1


class TestStartsAnywhere:
    def test_outside_a_repository(
        self,
        outside_project_tmp_path: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        empty = outside_project_tmp_path / "empty"
        empty.mkdir()
        monkeypatch.chdir(empty)
        code = main(["doctor"])
        out = capsys.readouterr().out
        statuses = _statuses(out)
        assert code == 1
        assert list(statuses) == _ALL_IDS
        assert statuses["git"] == "NG"
        assert statuses["gh"] == "OK"
        assert out.splitlines()[-1].startswith("Summary:")

    def test_broken_settings_through_the_cli(
        self,
        repo: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        (repo / ".kaji" / "config.local.toml").write_text(f"x = = {SECRET}\n", encoding="utf-8")
        monkeypatch.chdir(repo)
        code = main(["doctor"])
        captured = capsys.readouterr()
        assert code == 1
        assert _statuses(captured.out)["config"] == "NG"
        assert ".kaji/config.local.toml: ConfigLoadError" in captured.out
        assert SECRET not in captured.out + captured.err


def _tree_snapshot(root: Path) -> dict[str, tuple[str, int]]:
    out: dict[str, tuple[str, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            info = path.lstat()
            if path.is_symlink():
                out[rel] = ("link:" + os.readlink(path), info.st_mtime_ns)
            elif path.is_file():
                out[rel] = (hashlib.sha256(path.read_bytes()).hexdigest(), info.st_mtime_ns)
            else:
                out[rel] = ("dir", info.st_mtime_ns)
    return out


class TestNoSideEffects:
    def test_tree_and_gh_config_unchanged_and_only_read_calls(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "dirty.txt").write_text("untracked\n", encoding="utf-8")
        before = _tree_snapshot(repo)
        gh_before = _tree_snapshot(env.gh_config)
        _doctor(repo, capsys)
        assert _tree_snapshot(repo) == before
        assert _tree_snapshot(env.gh_config) == gh_before
        calls = env.calls()
        assert _forbidden(env) == []
        commands = [line.split("|")[0] for line in calls]
        assert commands == [
            "--version",
            "auth token --help",
            "auth token --hostname github.com --no-refresh",
            f"api --method GET --hostname github.com repos/{_REPO_A}",
            "api --method GET --hostname github.com --paginate --slurp "
            f"repos/{_REPO_A}/labels?per_page=100",
        ]
        for line in calls:
            if line.startswith("api "):
                assert "|token=yes|nu=1|pd=1" in line
            else:
                assert "|token=no|" in line

    def test_api_host_ignores_another_gh_host(
        self,
        repo: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("GH_HOST", "enterprise.example.test")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 0, out
        assert statuses["gh-auth"] == "OK"
        assert statuses["labels"] == "OK"
        api_calls = [line for line in env.calls() if line.startswith("api ")]
        assert len(api_calls) == 2
        assert all(line.startswith("api --method GET --hostname github.com ") for line in api_calls)
        assert _forbidden(env) == []

    def test_gh_250_without_no_refresh(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(version="2.50.0", no_refresh="0")
        code, statuses, _out = _doctor(repo, capsys)
        assert statuses["gh"] == "OK"
        assert statuses["gh-auth"] == "OK"
        assert statuses["labels"] == "OK"
        assert code == 0
        assert not any(
            "--no-refresh" in line.split("|")[0]
            for line in env.calls()
            if not line.startswith("auth token --help")
        )
        assert _forbidden(env) == []


class TestTimeouts:
    @pytest.fixture(autouse=True)
    def short_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(doctor_proc, "GH_TIMEOUT_SECONDS", 1.0)

    def test_api_timeout_continues(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(api="sleep")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["gh-auth"] == "NG"
        for later in ("manifest", "agents", "uncommitted", "agents-md"):
            assert statuses[later] == "OK"
        assert out.splitlines()[-1].startswith("Summary:")

    def test_label_timeout_does_not_determine_missing(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env.set(labels="sleep")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["labels"] == "NG"
        assert "timed out" in _block(out, "labels")
        assert "missing in" not in _block(out, "labels")
        assert statuses["agents-md"] == "OK"


class TestSharedAndEffectiveRepo:
    def test_overlay_repo_is_diagnosed_and_init_is_not_offered_alone(
        self,
        outside_project_tmp_path: Path,
        bundle_data: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        repo = _install(outside_project_tmp_path / "repo", bundle_data, origin=_REPO_B)
        config = repo / ".kaji" / "config.toml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(f'"{_REPO_B}"', f'"{_REPO_A}"'),
            encoding="utf-8",
        )
        _git(repo, "commit", "-q", "-am", "shared repo A")
        overlay = repo / ".kaji" / "config.local.toml"
        base_overlay = overlay.read_text(encoding="utf-8")
        overlay.write_text(
            base_overlay + f'\n[provider.github]\nrepo = "{_REPO_B}"\n', encoding="utf-8"
        )
        env.set(labels="missing")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["remote"] == "WARN"
        labels = _block(out, "labels")
        assert "next: kaji init --setup-labels" not in labels
        assert "[provider.github]" in labels
        assert "type:bug" in labels
        label_calls = [line for line in env.calls() if "labels?" in line]
        assert label_calls and all(f"repos/{_REPO_B}/labels" in line for line in label_calls)

        overlay.write_text(base_overlay, encoding="utf-8")
        env.log.write_text("", encoding="utf-8")
        _code, statuses, out = _doctor(repo, capsys)
        assert statuses["remote"] != "WARN"
        assert "next: kaji init --setup-labels" in _block(out, "labels")
        label_calls = [line for line in env.calls() if "labels?" in line]
        assert label_calls and all(f"repos/{_REPO_A}/labels" in line for line in label_calls)


class TestWorkflowValidation:
    def test_missing_tier_names_the_profile(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = repo / ".kaji" / "config.toml"
        lines = config.read_text(encoding="utf-8").splitlines(keepends=True)
        start = lines.index("[profiles.codex-only.tiers]\n")
        routine = next(
            i for i in range(start, len(lines)) if lines[i].lstrip('"').startswith("routine")
        )
        del lines[routine]
        config.write_text("".join(lines), encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["workflows"] == "NG"
        block = _block(out, "workflows")
        assert "profile codex-only" in block
        assert "next: kaji validate .kaji/wf/official/" in block

    @pytest.mark.parametrize(
        "frontmatter",
        [
            f"---\nname: x\nexec_script: '{SECRET}-not.valid!'\n---\n",
            f"---\nname: x\n  bad: [ {SECRET}\n---\n",
        ],
    )
    def test_skill_frontmatter_error_hides_values(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str], frontmatter: str
    ) -> None:
        skill = repo / ".claude" / "skills" / "kaji-issue-design" / "SKILL.md"
        body = skill.read_text(encoding="utf-8").split("---", 2)[2]
        skill.write_text(frontmatter + body, encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["workflows"] == "NG"
        assert "kaji validate .kaji/wf/official/" in _block(out, "workflows")


class TestSecretsInSettings:
    @pytest.mark.parametrize(
        ("file", "text"),
        [
            ("config.toml", f'\n[execution]\nagent_runner = "{SECRET}"\n'),
            ("config.toml", f'\n[execution]\ninteractive_terminal_backend = "{SECRET}"\n'),
            ("config.toml", f'\n[watch]\nnotify_command = "{SECRET}"\n'),
            ("config.local.toml", f'[provider]\ntype = "{SECRET}"\n'),
            ("config.local.toml", f"[execution]\nprofile = = {SECRET}\n"),
        ],
    )
    def test_config_errors_show_no_values(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str], file: str, text: str
    ) -> None:
        path = repo / ".kaji" / file
        if file == "config.toml":
            original = path.read_text(encoding="utf-8")
            text = _merge_section(original, text)
        path.write_text(text, encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["config"] == "NG", out
        assert ".kaji/config" in _block(out, "config")
        assert "ConfigLoadError" in _block(out, "config")

    def test_broken_manifest_shows_no_values(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        manifest = repo / MANIFEST_PATH
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"][0]["sha256"] = SECRET
        manifest.write_text(json.dumps(data), encoding="utf-8")
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["manifest"] == "NG"
        assert "ManifestError" in _block(out, "manifest")

    def test_manifest_version_that_is_not_a_version_is_not_shown(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        manifest = repo / MANIFEST_PATH
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["kaji_version"] = SECRET
        manifest.write_text(json.dumps(data), encoding="utf-8")
        _code, statuses, out = _doctor(repo, capsys)
        assert statuses["manifest"] == "WARN"
        assert "another kaji version" in _block(out, "manifest")

    @pytest.mark.parametrize(
        ("file", "shared"),
        [
            ("config.local.toml", False),
            ("config.toml", True),
        ],
    )
    def test_credential_url_in_repo_setting_is_not_shown(
        self,
        repo: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        file: str,
        shared: bool,
    ) -> None:
        credential = f"https://x-access-token:{SECRET}@github.com/{_REPO_A}.git"
        config = repo / ".kaji" / "config.toml"
        overlay = repo / ".kaji" / "config.local.toml"
        if shared:
            config.write_text(
                config.read_text(encoding="utf-8").replace(f'"{_REPO_A}"', f'"{credential}"'),
                encoding="utf-8",
            )
            overlay.write_text(
                overlay.read_text(encoding="utf-8") + f'\n[provider.github]\nrepo = "{_REPO_A}"\n',
                encoding="utf-8",
            )
        else:
            overlay.write_text(
                overlay.read_text(encoding="utf-8")
                + f'\n[provider.github]\nrepo = "{credential}"\n',
                encoding="utf-8",
            )
        code, statuses, out = _doctor(repo, capsys)
        if shared:
            assert statuses["remote"] == "WARN", out
            assert "(not owner/repo)" in _block(out, "remote")
        else:
            assert code == 1
            assert statuses["remote"] == "NG", out
            assert statuses["gh-auth"] == "NG"
            assert "is not owner/repo" in _block(out, "remote")

    def test_missing_manifest_file_is_ng(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        recorded = parse_manifest((repo / MANIFEST_PATH).read_text(encoding="utf-8"))
        (repo / recorded.files[0].path).unlink()
        (repo / recorded.links[0].path).unlink()
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["manifest"] == "NG"
        assert recorded.files[0].path in _block(out, "manifest")


def _merge_section(original: str, addition: str) -> str:
    """Put ``addition``'s keys into the existing section of the same name (TOML forbids twice)."""
    header, key_line = addition.strip().splitlines()
    if header in original:
        return original.replace(header + "\n", f"{header}\n{key_line}\n", 1)
    return original + addition


class TestLocalOverlay:
    @pytest.fixture
    def main_overlay(self, outside_project_tmp_path: Path) -> Iterator[Path]:
        target = outside_project_tmp_path / "main-overlay.toml"
        target.write_text('[execution]\nprofile = "default"\n', encoding="utf-8")
        yield target
        if target.exists():
            target.chmod(0o644)

    def _link(self, repo: Path, target: Path) -> Path:
        overlay = repo / ".kaji" / "config.local.toml"
        overlay.unlink()
        overlay.symlink_to(target)
        return overlay

    def test_worktree_link_is_ok_and_broken_link_is_warn(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str], main_overlay: Path
    ) -> None:
        self._link(repo, main_overlay)
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["config"] == "OK"
        assert statuses == dict.fromkeys(_ALL_IDS, "OK"), out
        assert code == 0
        main_overlay.unlink()
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["config"] == "WARN"
        assert "broken link" in _block(out, "config")
        for dependent in ("remote", "labels", "workflows", "agents"):
            assert statuses[dependent] == "OK"
        assert code == 0

    def test_unreadable_link_target_is_ng(
        self,
        repo: Path,
        env: Env,
        capsys: pytest.CaptureFixture[str],
        main_overlay: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._link(repo, main_overlay)
        main_overlay.chmod(0o000)
        if os.access(main_overlay, os.R_OK):  # root ignores permissions: fail the read instead
            real_open = open

            def failing_open(file: object, *args: object, **kwargs: object) -> object:
                if Path(str(file)).name == "config.local.toml":
                    raise PermissionError(errno.EACCES, "denied", str(file))
                return real_open(file, *args, **kwargs)  # type: ignore[call-overload]

            monkeypatch.setattr("builtins.open", failing_open)
        code, statuses, out = _doctor(repo, capsys)
        assert code == 1
        assert statuses["config"] == "NG"
        assert "PermissionError" in _block(out, "config")
        for dependent in ("remote", "labels", "workflows", "agents"):
            assert statuses[dependent] == "NG"
        for independent in ("git", "gh", "manifest", "uncommitted", "agents-md"):
            assert statuses[independent] == "OK"

    def test_absent_overlay_is_ok(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / ".kaji" / "config.local.toml").unlink()
        code, statuses, out = _doctor(repo, capsys)
        assert statuses == dict.fromkeys(_ALL_IDS, "OK"), out
        assert "profile default" in _block(out, "agents")
        assert code == 0

    def test_tracked_overlay_is_warn(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _git(repo, "add", "-f", ".kaji/config.local.toml")
        _git(repo, "commit", "-q", "-m", "oops")
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["config"] == "WARN"
        assert "tracked" in _block(out, "config")
        assert code == 0

    def test_not_ignored_overlay_is_warn(
        self, repo: Path, env: Env, capsys: pytest.CaptureFixture[str]
    ) -> None:
        gitignore = repo / ".kaji" / ".gitignore"
        gitignore.write_text("", encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "unignore")
        code, statuses, out = _doctor(repo, capsys)
        assert statuses["config"] == "WARN"
        assert "not ignored" in _block(out, "config")
        assert code == 0


class TestScriptDispatchedAgents:
    """``agents`` は runner が agent を起動する step だけを数える（exec_script の step を除く）。"""

    @staticmethod
    def _config(root: Path) -> KajiConfig:
        return KajiConfig(
            repo_root=root,
            paths=PathsConfig(artifacts_dir=".kaji-artifacts", skill_dir=".claude/skills"),
            execution=ExecutionConfig(default_timeout=60),
            provider=ProviderConfig(type="github", github=GitHubProviderConfig(repo=_REPO_A)),
        )

    @staticmethod
    def _skill(root: Path, name: str, frontmatter: str) -> None:
        skill = root / ".claude" / "skills" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\n{frontmatter}---\n# {name}\n", encoding="utf-8")

    @staticmethod
    def _workflow(*steps: Step) -> Workflow:
        return Workflow(name="w", description="", execution_policy="auto", steps=list(steps))

    def test_script_dispatched_step_does_not_require_its_agent(self, tmp_path: Path) -> None:
        # runner._dispatch_kind は exec_script skill を Python で実行し agent を起動しない
        self._skill(tmp_path, "poll", "name: poll\nexec_script: pkg.poll\n")
        self._skill(tmp_path, "design", "name: design\n")
        workflow = self._workflow(
            Step(id="design", skill="design", agent="claude", model="m"),
            Step(id="poll", skill="poll", agent="codex", model="m"),
        )
        agents = doctor_checks.selected_agents(
            [workflow], ProfileSelection(name=None, source="none"), self._config(tmp_path), tmp_path
        )
        assert agents == {"claude"}

    def test_check_passes_without_the_cli_of_a_script_dispatched_step(self, tmp_path: Path) -> None:
        self._skill(tmp_path, "poll", "name: poll\nexec_script: pkg.poll\n")
        self._skill(tmp_path, "design", "name: design\n")
        ctx = DoctorContext(
            cwd=tmp_path,
            which=lambda name: "/usr/bin/claude" if name == "claude" else None,
            root=tmp_path,
            config=self._config(tmp_path),
        )
        ctx.workflows = {
            ".kaji/wf/official/dev.yaml": self._workflow(
                Step(id="design", skill="design", agent="claude", model="m"),
                Step(id="poll", skill="poll", agent="codex", model="m"),
            )
        }
        result = doctor_checks.check_agents(ctx)
        assert result.status is Status.OK
        assert "codex" not in result.reason

    def test_unreadable_skill_still_requires_its_agent(self, tmp_path: Path) -> None:
        # skill が無い・壊れている場合は workflows 項目が報告し、ここでは要求する側に倒す
        self._skill(tmp_path, "broken", "exec_script: [\n")
        workflow = self._workflow(
            Step(id="missing", skill="missing", agent="claude", model="m"),
            Step(id="broken", skill="broken", agent="codex", model="m"),
        )
        agents = doctor_checks.selected_agents(
            [workflow], ProfileSelection(name=None, source="none"), self._config(tmp_path), tmp_path
        )
        assert agents == {"claude", "codex"}


class TestAgentsMdGuidance:
    """``agents-md`` points at ``/kaji-onboard`` only through its ``next:`` line (Issue #672)."""

    def _check(self, root: Path) -> CheckResult:
        return doctor_checks.check_agents_md(DoctorContext(cwd=root, root=root))

    def test_missing_agents_md_recommends_kaji_onboard(self, tmp_path: Path) -> None:
        result = self._check(tmp_path)
        assert result.status is Status.WARN
        assert result.reason == "AGENTS.md not found"
        (step,) = result.next_steps
        assert "/kaji-onboard" in step
        assert "develop / test / commit / worktree" in step
        assert "docs/guides/adopting-kaji.md" in step

    def test_claude_md_only_keeps_the_fallback_reason(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
        result = self._check(tmp_path)
        assert result.status is Status.WARN
        assert result.reason == "AGENTS.md not found (skills use CLAUDE.md until then)"
        assert "/kaji-onboard" in result.next_steps[0]

    def test_agents_md_is_ok(self, tmp_path: Path) -> None:
        (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
        result = self._check(tmp_path)
        assert result.status is Status.OK
        assert result.next_steps == ()

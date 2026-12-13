"""Large test: ``kaji init`` from an installed wheel, with stub ``gh`` / ``claude`` / ``codex`` (Issue #584).

Builds a wheel without network access (``uv build --no-build-isolation``), installs it into its own
``uv venv`` with ``--offline``, and runs the installed ``kaji`` as a subprocess in a new git repository
outside the project. ``gh``, ``claude``, and ``codex`` are stub scripts on ``PATH``; the ``gh`` stub records
its arguments and answers only the label listing and label creation. No external service is called.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

REPO_ROOT = Path(__file__).resolve().parents[1]

_GH_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$GH_STUB_LOG"
case "$1" in
  --version) echo "gh version 2.60.0 (2024-10-01)"; exit 0 ;;
  api) echo '[[{"name": "type:feature", "color": "a6e3a1", "description": ""}]]'; exit 0 ;;
  label) exit 0 ;;
esac
exit 1
"""

_AGENT_STUB = """#!/bin/sh
echo "stub agent must not be started" >&2
exit 99
"""


def _copy_tracked_tree(target: Path) -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    for rel in filter(None, (p.decode() for p in tracked)):
        source = REPO_ROOT / rel
        if source.is_file() and not source.is_symlink():
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)


def _run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=600, **kwargs)  # type: ignore[call-overload,no-any-return]


def _shared_snapshot(repo: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for top in (".kaji", ".claude", ".agents", ".kaji-artifacts"):
        for path in sorted((repo / top).rglob("*")):
            rel = path.relative_to(repo).as_posix()
            if rel == ".kaji/config.local.toml":
                continue
            if path.is_symlink():
                out[rel] = "link:" + os.readlink(path)
            elif path.is_file():
                out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def test_installed_kaji_init_first_run_rerun_and_help(
    tmp_path: Path, outside_project_tmp_path: Path
) -> None:
    assert shutil.which("uv"), "uv is required to build and install the wheel"
    tree = tmp_path / "tree"
    _copy_tracked_tree(tree)
    dist = tmp_path / "dist"
    build = _run(
        [
            "uv",
            "build",
            "--wheel",
            "-o",
            str(dist),
            "--no-build-isolation",
            "--python",
            sys.executable,
            str(tree),
        ]
    )
    assert build.returncode == 0, build.stderr[-4000:]
    wheel = next(dist.glob("*.whl"))
    venv = tmp_path / "venv"
    created = _run(["uv", "venv", "--quiet", "--offline", str(venv)])
    assert created.returncode == 0, created.stderr[-4000:]
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--quiet",
            "--offline",
            "--python",
            str(venv / "bin" / "python"),
            str(wheel),
        ]
    )
    assert installed.returncode == 0, installed.stderr[-4000:]

    stubs = outside_project_tmp_path / "stubs"
    stubs.mkdir()
    for name, body in (("gh", _GH_STUB), ("claude", _AGENT_STUB), ("codex", _AGENT_STUB)):
        (stubs / name).write_text(body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    gh_log = outside_project_tmp_path / "gh.log"
    git_dir = Path(shutil.which("git") or "/usr/bin/git").parent
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith(("KAJI_", "VIRTUAL_ENV"))},
        "PATH": os.pathsep.join([str(stubs), str(venv / "bin"), str(git_dir), "/usr/bin", "/bin"]),
        "GH_STUB_LOG": str(gh_log),
    }
    repo = outside_project_tmp_path / "repo"
    repo.mkdir()
    assert _run(["git", "init", "-q", "-b", "main"], cwd=repo, env=env).returncode == 0
    remote = ["git", "remote", "add", "origin", "https://github.com/acme/widget.git"]
    assert _run(remote, cwd=repo, env=env).returncode == 0
    (repo / "README.md").write_text("# widget\n", encoding="utf-8")
    kaji = str(venv / "bin" / "kaji")

    first = _run(
        [kaji, "init", "--profile", "default", "--setup-labels"],
        cwd=repo,
        env=env,
        stdin=subprocess.DEVNULL,
    )
    assert first.returncode == 0, first.stdout[-3000:] + first.stderr[-3000:]
    assert "repo=acme/widget" in first.stdout
    manifest = json.loads((repo / ".kaji" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] and manifest["links"]
    calls = gh_log.read_text(encoding="utf-8").splitlines()
    assert "api --paginate --slurp repos/acme/widget/labels?per_page=100" in calls
    created = [c.split()[2] for c in calls if c.startswith("label create")]
    assert "type:feature" not in created and "type:bug" in created and len(created) == 10
    assert not any("--force" in c for c in calls)

    workflows = sorted(str(p) for p in (repo / ".kaji" / "wf" / "official").glob("*.yaml"))
    validated = _run([kaji, "validate", *workflows], cwd=repo, env=env)
    assert validated.returncode == 0, validated.stderr[-3000:]
    assert validated.stdout.count("(profiles: default, claude-only, codex-only)") == 3

    before = _shared_snapshot(repo)
    gh_log.unlink()
    again = _run(
        [kaji, "init", "--profile", "claude-only"], cwd=repo, env=env, stdin=subprocess.DEVNULL
    )
    assert again.returncode == 0, again.stdout[-3000:] + again.stderr[-3000:]
    assert _shared_snapshot(repo) == before
    local = (repo / ".kaji" / "config.local.toml").read_text(encoding="utf-8")
    assert local == '[execution]\nprofile = "claude-only"\n'
    assert not gh_log.exists()

    shown = _run([kaji, "init", "--help"], cwd=repo, env=env)
    assert shown.returncode == 0
    help_text = " ".join(shown.stdout.split())
    for phrase in (
        "First time in a repository",
        "Joining a team",
        "non-interactive use",
        "kaji init --setup-labels",
        "before the first run, commit and push the shared files",
    ):
        assert phrase in help_text

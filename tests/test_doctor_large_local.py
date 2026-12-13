"""Large test: ``kaji doctor`` from an installed wheel, with stub ``gh`` / ``claude`` / ``codex`` (Issue #671).

Builds a wheel without network access (``uv build --no-build-isolation``), installs it into its own
``uv venv`` with ``--offline``, adopts kaji in a new git repository with the installed ``kaji init``, and
runs the installed ``kaji doctor`` as a subprocess. ``gh``, ``claude``, and ``codex`` are stub scripts on
``PATH``; no external service is called and no agent is started.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

REPO_ROOT = Path(__file__).resolve().parents[1]
_LABEL_NAMES = [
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
_LABELS = json.dumps(
    [[{"name": name, "color": "ffffff", "description": ""} for name in _LABEL_NAMES]]
)

_GH_STUB = r"""#!/bin/sh
printf '%s\n' "$*" >> "$GH_STUB_LOG"
case "$1" in
  --version) echo "gh version 2.60.0 (2024-10-01)"; exit 0 ;;
  label) exit 0 ;;
  auth)
    case "$*" in
      *--help*) echo "      --no-refresh   Do not refresh"; exit 0 ;;
    esac
    [ "$GH_STUB_AUTH" = none ] && exit 1
    echo "stub-token"; exit 0 ;;
  api)
    case "$*" in
      *labels*) echo "$GH_STUB_LABELS"; exit 0 ;;
    esac
    echo '{}'; exit 0 ;;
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


def test_installed_kaji_doctor(tmp_path: Path, outside_project_tmp_path: Path) -> None:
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
        **{
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("KAJI_", "VIRTUAL_ENV", "GH_", "GITHUB_TOKEN"))
        },
        "PATH": os.pathsep.join([str(stubs), str(venv / "bin"), str(git_dir), "/usr/bin", "/bin"]),
        "GH_STUB_LOG": str(gh_log),
        "GH_STUB_LABELS": _LABELS,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    repo = outside_project_tmp_path / "repo"
    repo.mkdir()
    assert _run(["git", "init", "-q", "-b", "main"], cwd=repo, env=env).returncode == 0
    remote = ["git", "remote", "add", "origin", "https://github.com/acme/widget.git"]
    assert _run(remote, cwd=repo, env=env).returncode == 0
    (repo / "README.md").write_text("# widget\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    kaji = str(venv / "bin" / "kaji")

    adopted = _run(
        [kaji, "init", "--profile", "default", "--setup-labels"],
        cwd=repo,
        env=env,
        stdin=subprocess.DEVNULL,
    )
    assert adopted.returncode == 0, gh_log.read_text(encoding="utf-8") + adopted.stderr[-3000:]
    assert _run(["git", "add", "-A"], cwd=repo, env=env).returncode == 0
    commit = _run(["git", "commit", "-q", "-m", "chore: adopt kaji"], cwd=repo, env=env)
    assert commit.returncode == 0, commit.stderr

    healthy = _run([kaji, "doctor"], cwd=repo, env=env, stdin=subprocess.DEVNULL)
    assert healthy.returncode == 0, healthy.stdout + healthy.stderr
    status_lines = [line for line in healthy.stdout.splitlines() if line.startswith("[")]
    assert len(status_lines) == 11
    assert all(line.startswith("[OK]") for line in status_lines), healthy.stdout
    assert healthy.stdout.splitlines()[-1] == "Summary: 11 OK, 0 WARN, 0 NG"
    assert "stub-token" not in healthy.stdout + healthy.stderr

    unauthenticated = _run(
        [kaji, "doctor"], cwd=repo, env={**env, "GH_STUB_AUTH": "none"}, stdin=subprocess.DEVNULL
    )
    assert unauthenticated.returncode == 1, unauthenticated.stdout
    lines = unauthenticated.stdout.splitlines()
    assert any(line.startswith("[NG]") and " gh-auth " in line for line in lines)
    assert any(line.startswith("[NG]") and " labels " in line for line in lines)

    calls = gh_log.read_text(encoding="utf-8").splitlines()
    assert not any(c.startswith(("auth status", "auth refresh", "auth login")) for c in calls)
    doctor_api = [c for c in calls if c.startswith("api --method")]
    assert doctor_api and all(c.startswith("api --method GET ") for c in doctor_api)

    helped = _run([kaji, "doctor", "--help"], cwd=repo, env=env)
    assert helped.returncode == 0
    assert "Diagnosis only" in helped.stdout
    assert "exit status" in helped.stdout
    assert "no NG (warnings are allowed)" in helped.stdout

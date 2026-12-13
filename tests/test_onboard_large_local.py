"""Large test: first install into four kinds of existing repositories from an installed wheel (Issue #672).

Builds a wheel without network access (``uv build --no-build-isolation``), installs it into its own
``uv venv`` with ``--offline`` (once), and in each fixture repository runs the installed
``kaji init --profile claude-only``, stages and commits the shared files as INSTALL.md says, and runs
``kaji doctor``. ``gh``, ``claude``, and ``codex`` are stub scripts on ``PATH``; the agent stubs fail
when started. No external service is called and nothing costs money.
"""

from __future__ import annotations

import json
import os
import re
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
  auth)
    case "$*" in
      *--help*) echo "      --no-refresh   Do not refresh"; exit 0 ;;
    esac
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

_CLAUDE_MD = "# Rules\n\n## Testing\n\nRun `make test` before every commit.\n"
_AGENTS_MD = (
    "# Agents\n\n## Development\n\n"
    "- test: `make test`\n"
    "- commit: before every commit run `make check`\n"
)
_MAKEFILE = "test:\n\tpytest\n\ncheck: test\n"
_MY_SKILL = "---\nname: my-skill\ndescription: team skill\n---\n\n# my skill\n"

#: fixture name -> (user files, expected status of agents-md)
_FIXTURES: dict[str, tuple[dict[str, str], str]] = {
    "no-docs": ({}, "WARN"),
    "claude-md-only": ({"CLAUDE.md": _CLAUDE_MD}, "WARN"),
    "documented": ({"AGENTS.md": _AGENTS_MD, "Makefile": _MAKEFILE}, "OK"),
    "custom-skill": (
        {"AGENTS.md": _AGENTS_MD, ".claude/skills/my-skill/SKILL.md": _MY_SKILL},
        "OK",
    ),
}
_SHARED_STAGING = ["git", "add", ".kaji", ".claude", ".agents", ".kaji-artifacts/.gitignore"]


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


def _install_wheel(tmp_path: Path) -> Path:
    """Build the wheel offline, install it into a new venv, and return the ``kaji`` command."""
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
    return venv / "bin" / "kaji"


def _statuses(out: str) -> dict[str, str]:
    statuses: dict[str, str] = {}
    for line in out.splitlines():
        match = re.match(r"^\[(OK|WARN|NG)\]\s+(\S+)", line)
        if match:
            statuses[match.group(2)] = match.group(1)
    return statuses


def _block(out: str, check_id: str) -> str:
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if re.match(rf"^\[\w+\]\s+{check_id}\s", line))
    end = start + 1
    while end < len(lines) and lines[end].startswith(" "):
        end += 1
    return "\n".join(lines[start:end])


def test_first_install_and_doctor_in_four_existing_repositories(
    tmp_path: Path, outside_project_tmp_path: Path
) -> None:
    assert shutil.which("uv"), "uv is required to build and install the wheel"
    kaji = str(_install_wheel(tmp_path))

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
        "PATH": os.pathsep.join(
            [str(stubs), str(Path(kaji).parent), str(git_dir), "/usr/bin", "/bin"]
        ),
        "GH_STUB_LOG": str(gh_log),
        "GH_STUB_LABELS": _LABELS,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }

    for name, (files, agents_md) in _FIXTURES.items():
        repo = outside_project_tmp_path / name
        repo.mkdir()
        assert _run(["git", "init", "-q", "-b", "main"], cwd=repo, env=env).returncode == 0
        remote = ["git", "remote", "add", "origin", "https://github.com/acme/widget.git"]
        assert _run(remote, cwd=repo, env=env).returncode == 0
        (repo / "README.md").write_text("# widget\n", encoding="utf-8")
        for rel, body in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(body, encoding="utf-8")
        assert _run(["git", "add", "-A"], cwd=repo, env=env).returncode == 0
        assert _run(["git", "commit", "-q", "-m", "initial"], cwd=repo, env=env).returncode == 0

        adopted = _run(
            [kaji, "init", "--profile", "claude-only"], cwd=repo, env=env, stdin=subprocess.DEVNULL
        )
        assert adopted.returncode == 0, name + adopted.stdout[-3000:] + adopted.stderr[-3000:]
        skill = repo / ".claude" / "skills" / "kaji-onboard" / "SKILL.md"
        assert skill.is_file(), name
        assert (repo / ".agents" / "skills" / "kaji-onboard" / "SKILL.md").is_file(), name
        for rel, body in files.items():
            assert (repo / rel).read_text(encoding="utf-8") == body, f"{name}: {rel}"

        assert _run(_SHARED_STAGING, cwd=repo, env=env).returncode == 0
        staged = _run(["git", "diff", "--cached", "--name-only"], cwd=repo, env=env).stdout
        assert "AGENTS.md" not in staged and "CLAUDE.md" not in staged, name
        commit = _run(["git", "commit", "-q", "-m", "chore: adopt kaji"], cwd=repo, env=env)
        assert commit.returncode == 0, commit.stderr

        doctor = _run([kaji, "doctor"], cwd=repo, env=env, stdin=subprocess.DEVNULL)
        assert doctor.returncode == 0, name + doctor.stdout + doctor.stderr
        statuses = _statuses(doctor.stdout)
        assert "NG" not in statuses.values(), name + doctor.stdout
        assert statuses["agents-md"] == agents_md, name + doctor.stdout
        if agents_md == "WARN":
            assert "/kaji-onboard" in _block(doctor.stdout, "agents-md"), doctor.stdout
        assert statuses["uncommitted"] == "OK", name + doctor.stdout

    calls = gh_log.read_text(encoding="utf-8").splitlines()
    assert not any(line.startswith("label create") for line in calls)

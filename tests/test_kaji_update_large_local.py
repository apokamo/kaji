"""Large test: ``kaji update`` from an installed wheel (Issue #673).

Builds a wheel without network access (``uv build --no-build-isolation``), installs it into its own
``uv venv`` with ``--offline``, and runs the installed ``kaji`` as a subprocess in a git repository
outside the project. The repository is adopted with ``kaji init``, then made to look like an older
distribution (one changed file, one obsolete skill, one skill not yet distributed, an older
version in the manifest). ``gh``, ``claude``, and ``codex`` are stub scripts on ``PATH``; no external
service is called and no label is touched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

REPO_ROOT = Path(__file__).resolve().parents[1]
CHANGED = ".claude/skills/kaji-issue-close/SKILL.md"
NEW_SKILL = "show-and-grill"
OLD_SKILL = "kaji-retired"
MANIFEST = ".kaji/manifest.json"

_GH_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$GH_STUB_LOG"
case "$1" in
  --version) echo "gh version 2.60.0 (2024-10-01)"; exit 0 ;;
esac
exit 1
"""

_AGENT_STUB = """#!/bin/sh
echo "stub agent must not be started" >&2
exit 99
"""


def _run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=600, **kwargs)  # type: ignore[call-overload,no-any-return]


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


@dataclass(frozen=True)
class Installed:
    kaji: str
    python: str
    env: dict[str, str]
    gh_log: Path


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Installed]:
    assert shutil.which("uv"), "uv is required to build and install the wheel"
    work = tmp_path_factory.mktemp("kaji-update-large")
    tree = work / "tree"
    _copy_tracked_tree(tree)
    dist = work / "dist"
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
    venv = work / "venv"
    created = _run(["uv", "venv", "--quiet", "--offline", str(venv)])
    assert created.returncode == 0, created.stderr[-4000:]
    python = str(venv / "bin" / "python")
    done = _run(["uv", "pip", "install", "--quiet", "--offline", "--python", python, str(wheel)])
    assert done.returncode == 0, done.stderr[-4000:]
    stubs = work / "stubs"
    stubs.mkdir()
    for name, body in (("gh", _GH_STUB), ("claude", _AGENT_STUB), ("codex", _AGENT_STUB)):
        (stubs / name).write_text(body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    gh_log = work / "gh.log"
    git_dir = Path(shutil.which("git") or "/usr/bin/git").parent
    env = {
        **{
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("KAJI_", "VIRTUAL_ENV", "GIT_"))
        },
        "PATH": os.pathsep.join([str(stubs), str(venv / "bin"), str(git_dir), "/usr/bin", "/bin"]),
        "GH_STUB_LOG": str(gh_log),
        "GIT_AUTHOR_NAME": "kaji test",
        "GIT_AUTHOR_EMAIL": "kaji-test@example.invalid",
        "GIT_COMMITTER_NAME": "kaji test",
        "GIT_COMMITTER_EMAIL": "kaji-test@example.invalid",
    }
    yield Installed(kaji=str(venv / "bin" / "kaji"), python=python, env=env, gh_log=gh_log)


def _git(repo: Path, installed: Installed, *args: str) -> str:
    result = _run(["git", "-c", "commit.gpgsign=false", *args], cwd=repo, env=installed.env)
    assert result.returncode == 0, result.stderr[-3000:]
    return result.stdout


def _kaji(repo: Path, installed: Installed, *args: str) -> subprocess.CompletedProcess[str]:
    return _run([installed.kaji, *args], cwd=repo, env=installed.env, stdin=subprocess.DEVNULL)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tree(repo: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for top in (".kaji", ".claude", ".agents"):
        for path in sorted((repo / top).rglob("*")):
            rel = path.relative_to(repo).as_posix()
            if path.is_symlink():
                out[rel] = "link:" + os.readlink(path)
            elif path.is_file():
                out[rel] = _sha(path.read_bytes())
    return out


def _adopt_older_distribution(repo: Path, installed: Installed) -> dict[str, str]:
    """``kaji init``, then rewrite the repository as if an older kaji had distributed it."""
    _git(repo, installed, "init", "-q", "-b", "main")
    _git(repo, installed, "remote", "add", "origin", "https://github.com/acme/widget.git")
    (repo / "README.md").write_text("# widget\n", encoding="utf-8")
    first = _kaji(repo, installed, "init", "--profile", "claude-only")
    assert first.returncode == 0, first.stdout[-3000:] + first.stderr[-3000:]
    installed.gh_log.unlink(missing_ok=True)
    current = _tree(repo)

    manifest_path = repo / MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["kaji_version"] = "0.0.1"
    old_changed = (repo / CHANGED).read_bytes() + b"\n<!-- older wording -->\n"
    (repo / CHANGED).write_bytes(old_changed)
    old_skill = repo / ".claude" / "skills" / OLD_SKILL / "SKILL.md"
    old_skill.parent.mkdir()
    old_skill.write_text("---\nname: kaji-retired\n---\nretired\n", encoding="utf-8")
    os.symlink(f"../../.claude/skills/{OLD_SKILL}", repo / ".agents" / "skills" / OLD_SKILL)
    shutil.rmtree(repo / ".claude" / "skills" / NEW_SKILL)
    (repo / ".agents" / "skills" / NEW_SKILL).unlink()
    new_prefix = f".claude/skills/{NEW_SKILL}/"
    files = [f for f in manifest["files"] if not f["path"].startswith(new_prefix)]
    for f in files:
        if f["path"] == CHANGED:
            f["sha256"] = _sha(old_changed)
    files.append(
        {"path": old_skill.relative_to(repo).as_posix(), "sha256": _sha(old_skill.read_bytes())}
    )
    links = [link for link in manifest["links"] if link["path"] != f".agents/skills/{NEW_SKILL}"]
    links.append(
        {"path": f".agents/skills/{OLD_SKILL}", "target": f"../../.claude/skills/{OLD_SKILL}"}
    )
    manifest["files"] = sorted(files, key=lambda f: f["path"])
    manifest["links"] = sorted(links, key=lambda link: link["path"])
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _git(repo, installed, "add", "-A")
    _git(repo, installed, "commit", "-q", "-m", "older kaji distribution")
    return current


def test_installed_kaji_update_end_to_end(
    installed: Installed, outside_project_tmp_path: Path
) -> None:
    repo = outside_project_tmp_path / "repo"
    repo.mkdir()
    expected = _adopt_older_distribution(repo, installed)

    dry = _kaji(repo, installed, "update", "--dry-run")
    assert dry.returncode == 0, dry.stdout[-3000:] + dry.stderr[-3000:]
    for phrase in ("kaji 0.0.1 →", f".claude/skills/{NEW_SKILL}/SKILL.md", CHANGED, OLD_SKILL):
        assert phrase in dry.stdout
    assert _git(repo, installed, "status", "--porcelain") == ""

    no_tty = _kaji(repo, installed, "update")
    assert no_tty.returncode == 2, no_tty.stdout[-3000:] + no_tty.stderr[-3000:]
    assert "kaji update --yes" in no_tty.stderr
    assert _git(repo, installed, "status", "--porcelain") == ""

    applied = _kaji(repo, installed, "update", "--yes")
    assert applied.returncode == 0, applied.stdout[-3000:] + applied.stderr[-3000:]
    assert _tree(repo) == expected
    _git(repo, installed, "add", "-A")
    _git(repo, installed, "commit", "-q", "-m", "chore: update kaji assets")

    again = _kaji(repo, installed, "update", "--yes")
    assert again.returncode == 0, again.stdout[-3000:] + again.stderr[-3000:]
    assert "already up to date" in again.stdout
    assert _git(repo, installed, "status", "--porcelain") == ""

    assert not installed.gh_log.exists(), "kaji update must not call gh"

    doctor = _kaji(repo, installed, "doctor")
    manifest_lines = [line for line in doctor.stdout.splitlines() if "manifest" in line]
    assert manifest_lines, doctor.stdout[-3000:]
    assert not any("records" in line for line in manifest_lines), manifest_lines

    (repo / CHANGED).write_text("my edit\n", encoding="utf-8")
    before = _tree(repo)
    conflict = _kaji(repo, installed, "update", "--yes")
    assert conflict.returncode == 1, conflict.stdout[-3000:] + conflict.stderr[-3000:]
    assert f"edited: {CHANGED}" in conflict.stderr
    assert _tree(repo) == before


def test_bundled_paths_are_all_managed(installed: Installed) -> None:
    code = (
        "from kaji_harness.distribution import load_bundle\n"
        "from kaji_harness.repo_init import check_bundle_paths\n"
        "bundle = load_bundle()\n"
        "assert bundle.files()\n"
        "print(check_bundle_paths(bundle))\n"
    )
    result = _run([installed.python, "-I", "-c", code], env=installed.env)
    assert result.returncode == 0, result.stderr[-3000:]
    assert result.stdout.strip() == "[]"

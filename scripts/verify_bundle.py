#!/usr/bin/env python3
"""Verify that kaji's wheel and sdist ship the same bundled assets (Issue #670).

Builds (optionally) an sdist, a wheel from the source tree, and a wheel from the sdist, installs each
into its own temporary venv, calls ``kaji_harness.distribution.load_bundle()`` with ``python -I`` from
a directory outside the repository, and checks that:

- every install returns the same version, skills, files (path + sha256 + bytes) and profile template,
- the result matches ``plan_bundle(<repo root>)`` (the sources of truth + the deterministic transform),
- ``kaji_version`` equals the installed package version, and ``kaji_harness`` was imported from the venv,
- no forbidden skill (starter maintenance, Herdr, release) is shipped.

Used by ``make verify-packaging``, ``.github/workflows/publish-pypi.yml`` and the large_local test.
Procedure: docs/dev/distribution.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

DUMP_CODE = r"""
import hashlib, importlib.metadata, json, sys
import kaji_harness
from kaji_harness.distribution import load_bundle
b = load_bundle()
print(json.dumps({
    "module": kaji_harness.__file__,
    "package_version": importlib.metadata.version("kaji"),
    "kaji_version": b.kaji_version,
    "skills": list(b.skills),
    "files": {f.path.as_posix(): [f.sha256, hashlib.sha256(f.read_bytes()).hexdigest()]
              for f in b.files()},
    "profiles": b.profiles_template(),
}))
"""


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    print(f"==> {' '.join(cmd)[:160]}", file=sys.stderr)
    result = subprocess.run(cmd, cwd=cwd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(
            f"command failed ({result.returncode}): {' '.join(cmd)}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout


def build_artifacts(repo_root: Path, work: Path, *, no_isolation: bool) -> list[Path]:
    """Build an sdist, a wheel from the source tree, and a wheel from the sdist."""
    extra = ["--no-build-isolation", "--python", sys.executable] if no_isolation else []
    sdist_dir, tree_dir, from_sdist_dir = work / "sdist", work / "wheel-tree", work / "wheel-sdist"
    _run(["uv", "build", "--sdist", "-o", str(sdist_dir), *extra, str(repo_root)])
    _run(["uv", "build", "--wheel", "-o", str(tree_dir), *extra, str(repo_root)])
    sdist = next(sdist_dir.glob("*.tar.gz"))
    _run(["uv", "build", "--wheel", "-o", str(from_sdist_dir), *extra, str(sdist)])
    return [sdist, next(tree_dir.glob("*.whl")), next(from_sdist_dir.glob("*.whl"))]


def install_and_dump(
    artifact: Path, venv: Path, outside: Path, *, offline: bool
) -> dict[str, object]:
    """Install ``artifact`` into a fresh venv and dump its bundle from outside the repository."""
    flags = ["--offline"] if offline else []
    _run(["uv", "venv", "--quiet", *flags, str(venv)])
    python = venv / "bin" / "python"
    _run(["uv", "pip", "install", "--quiet", *flags, "--python", str(python), str(artifact)])
    dump: dict[str, object] = json.loads(_run([str(python), "-I", "-c", DUMP_CODE], cwd=outside))
    dump["venv"] = str(venv.resolve())
    return dump


def expected_from_sources(repo_root: Path) -> dict[str, object]:
    """``plan_bundle(repo_root)`` in the same shape as the dump."""
    sys.path.insert(0, str(repo_root))
    from kaji_harness.distribution._builder import load_allowlist, plan_bundle

    plan = plan_bundle(repo_root)
    if plan.problems:
        raise SystemExit("sources have problems:\n" + "\n".join(map(str, plan.problems)))
    files = {f.path: [f.sha256, hashlib.sha256(f.content).hexdigest()] for f in plan.files}
    return {
        "kaji_version": plan.kaji_version,
        "skills": list(plan.skills),
        "files": files,
        "profiles": plan.profiles_template,
        "forbidden": list(load_allowlist(repo_root).forbidden.skills),
    }


def compare(dumps: dict[str, dict[str, object]], expected: dict[str, object]) -> list[str]:
    """Return every mismatch between the installs and the sources."""
    errors: list[str] = []
    forbidden = expected["forbidden"]
    assert isinstance(forbidden, list)
    for name, dump in dumps.items():
        module = str(dump["module"])
        if not Path(module).resolve().is_relative_to(Path(str(dump["venv"]))):
            errors.append(f"{name}: kaji_harness imported from {module}, not from its venv")
        if dump["kaji_version"] != dump["package_version"]:
            errors.append(f"{name}: kaji_version {dump['kaji_version']} != package version")
        for key in ("kaji_version", "skills", "files", "profiles"):
            if dump[key] != expected[key]:
                errors.append(f"{name}: {key} differs from plan_bundle(<repo root>)")
        files = dump["files"]
        assert isinstance(files, dict)
        for path, (listed, actual) in files.items():
            if listed != actual:
                errors.append(f"{name}: {path} sha256 differs from its bytes")
        for skill in forbidden:
            if any(p.startswith(f".claude/skills/{skill}/") for p in files):
                errors.append(f"{name}: forbidden skill {skill} is shipped")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--artifact", type=Path, action="append", default=[])
    parser.add_argument("--build", action="store_true", help="build sdist and both wheels first")
    parser.add_argument("--no-build-isolation", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--work-dir", type=Path, help="default: a new temporary directory")
    parser.add_argument("--outside-dir", type=Path, help="cwd for the dump (outside the repo)")
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()
    with tempfile.TemporaryDirectory(prefix="kaji-verify-bundle-") as tmp:
        work = (args.work_dir or Path(tmp)).resolve()
        outside = (args.outside_dir or work / "outside").resolve()
        outside.mkdir(parents=True, exist_ok=True)
        artifacts = [a.resolve() for a in args.artifact]
        if args.build:
            artifacts += build_artifacts(repo_root, work, no_isolation=args.no_build_isolation)
        if not artifacts:
            parser.error("give --artifact or --build")
        dumps = {
            f"{i}:{a.name}": install_and_dump(a, work / f"venv-{i}", outside, offline=args.offline)
            for i, a in enumerate(artifacts)
        }
        errors = compare(dumps, expected_from_sources(repo_root))
    if errors:
        print("verify-bundle: FAILED", *errors, sep="\n  ", file=sys.stderr)
        return 1
    print(f"verify-bundle: OK ({len(dumps)} installs, identical bundled assets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

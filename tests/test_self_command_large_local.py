"""Large (local) tests: child kaji launches without ``kaji`` on PATH (Issue #590).

PATH は空にせず、``git`` / ``gh`` への symlink だけを置いた一時ディレクトリにする（``kaji`` は置かない）。
GitHub API にアクセスする経路は使わない。
"""

from __future__ import annotations

import shutil
import subprocess
from importlib.metadata import version
from pathlib import Path

import pytest

from kaji_harness import self_command
from kaji_harness.scripts.run_watched import (
    Draft,
    DraftMember,
    ExecuteDeps,
    _Executor,
    _run_command,
)
from kaji_harness.self_command import kaji_argv, kaji_command_prefix
from kaji_harness.series.runner import _default_member_launcher

pytestmark = [pytest.mark.large, pytest.mark.large_local]

CHECKOUT = Path(__file__).resolve().parents[1]
FIXTURE_WORKFLOW = ".kaji/wf/official/fixture-590.yaml"
FIXTURE_ISSUE = 590


def _source_from_matches_line(body: str) -> str | None:
    """``<pyc> matches <source>`` から source を取り出す。

    パス自体に `` matches `` が含まれても誤分割しないよう、すべての分割位置を試し、
    ``<dir>/__pycache__/<name>.<tag>.pyc`` と ``<dir>/<name>.py`` の構造が成り立つ位置だけを採用する。
    """
    separator = " matches "
    start = body.find(separator)
    while start != -1:
        pyc, source = Path(body[:start]), Path(body[start + len(separator) :])
        if (
            pyc.suffix == ".pyc"
            and pyc.parent.name == "__pycache__"
            and source.suffix == ".py"
            and pyc.parent.parent == source.parent
            and pyc.name.split(".", 1)[0] == source.stem
        ):
            return str(source)
        start = body.find(separator, start + 1)
    return None


def _loaded_kaji_init_paths(verbose_stderr: str) -> set[Path]:
    """``python -v`` の stderr から読み込まれた ``kaji_harness/__init__.py`` のパスを集める。

    パスに空白や `` matches `` が含まれても壊れないよう、行単位で次の形式だけを解析する
    （CPython ``importlib._bootstrap_external`` の出力形式）。
    - ``# <pyc> matches <source>``（キャッシュ利用時。構造で分割位置を決める）
    - ``# code object from <source>``（キャッシュ未使用時。引用符なしで行末まで）
    - ``# code object from '<pyc>'``（キャッシュから読んだ code object。repr 形式で pyc を指すため対象外）
    """
    found: set[Path] = set()
    for line in verbose_stderr.splitlines():
        if not line.startswith("# "):
            continue
        body = line.removeprefix("# ")
        candidate: str | None
        if body.startswith("code object from "):
            rest = body.removeprefix("code object from ")
            # repr 形式（引用符で始まる）は bytecode のパス。source は引用符なしで出る。
            candidate = None if rest[:1] in {"'", '"'} else rest
        else:
            candidate = _source_from_matches_line(body)
        if candidate is None:
            continue
        path = Path(candidate)
        if path.parts[-2:] == ("kaji_harness", "__init__.py"):
            found.add(path)
    return found


@pytest.fixture
def no_kaji_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """``git`` / ``gh`` の symlink だけを置いたディレクトリを PATH にする。"""
    bin_dir = tmp_path / "bin-without-kaji"
    bin_dir.mkdir()
    for name in ("git", "gh"):
        found = shutil.which(name)
        if found is not None:
            (bin_dir / name).symlink_to(found)
    monkeypatch.setenv("PATH", str(bin_dir))
    assert shutil.which("kaji", path=str(bin_dir)) is None
    return bin_dir


@pytest.fixture
def series_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Create a minimal GitHub-configured repo with a fixture-specific workflow."""
    repo = tmp_path / "repo"
    kaji_dir = repo / ".kaji"
    (kaji_dir / "wf" / "official").mkdir(parents=True)
    (kaji_dir / "series").mkdir()
    (kaji_dir / "config.toml").write_text(
        "[paths]\n"
        'artifacts_dir = "artifacts"\n'
        'skill_dir = ".claude/skills"\n'
        "[execution]\n"
        "default_timeout = 60\n"
        "[provider]\n"
        'type = "github"\n'
        "[provider.github]\n"
        'repo = "owner/name"\n',
        encoding="utf-8",
    )
    (repo / FIXTURE_WORKFLOW).write_text(
        "name: fixture-590\n"
        "description: test\n"
        "requires_provider: github\n"
        "execution_policy: auto\n"
        "steps:\n"
        "  - id: done\n"
        '    exec: ["true"]\n'
        "    on:\n"
        "      PASS: end\n",
        encoding="utf-8",
    )
    series = kaji_dir / "series" / "fixture-590.yaml"
    series.write_text(
        "id: fixture-590\n"
        "strategy: sequential\n"
        "members:\n"
        f"  - issue: {FIXTURE_ISSUE}\n"
        f"    workflow: {FIXTURE_WORKFLOW}\n"
        "on_failure: stop\n",
        encoding="utf-8",
    )
    return repo, series


def _executor(repo: Path, series: Path) -> _Executor:
    deps = ExecuteDeps(
        preflight=lambda: None,
        provider=None,  # type: ignore[arg-type]
        herdr=None,  # type: ignore[arg-type]
        artifacts_dir=repo / "artifacts",
        repo_root=repo,
        git_remote="origin",
        default_branch="main",
        run_command=_run_command,
        watch_start=lambda: "",
        kaji_prefix=kaji_command_prefix(),
    )
    draft = Draft(
        draft_id="d-590",
        created_at="2026-11-28T00:00:00+00:00",
        series_id="fixture-590",
        yaml_path=str(series.relative_to(repo)),
        members=[DraftMember(issue=FIXTURE_ISSUE, workflow=FIXTURE_WORKFLOW)],
        excluded=[],
        approval_required=False,
        snapshot={},
    )
    return _Executor(deps, draft)


def test_validate_runs_without_kaji_on_path(
    no_kaji_path: Path,
    series_repo: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    repo, series = series_repo
    monkeypatch.chdir(repo)
    executor = _executor(repo, series)
    executor.validate(series)
    assert executor.done == ["validate"]
    out = capfd.readouterr().out
    assert f"✓ {series} (1 members)" in out
    # fixture の series と workflow を検証した証跡（dry-run の plan 行）
    assert f"1. issue #{FIXTURE_ISSUE}: {FIXTURE_WORKFLOW}" in out


def test_member_launch_runs_kaji_cli_without_kaji_on_path(
    no_kaji_path: Path,
    series_repo: tuple[Path, Path],
    capfd: pytest.CaptureFixture[str],
) -> None:
    repo, _ = series_repo
    argv = kaji_argv(kaji_command_prefix(), "run", str(repo / "missing-590.yaml"), "1")
    process = _default_member_launcher(argv, repo)
    assert process.wait() == 2
    assert "Workflow file not found:" in capfd.readouterr().err


def test_child_reports_same_version_without_kaji_on_path(
    no_kaji_path: Path, series_repo: tuple[Path, Path]
) -> None:
    repo, _ = series_repo
    result = subprocess.run(
        kaji_argv(kaji_command_prefix(), "--version"),
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"kaji {version('kaji')}"


def test_child_loads_the_checkout_under_test_not_cwd_shadow(
    no_kaji_path: Path, tmp_path: Path
) -> None:
    shadow = tmp_path / "shadow"
    (shadow / "kaji_harness").mkdir(parents=True)
    (shadow / "kaji_harness" / "__init__.py").write_text(
        'raise SystemExit("shadow kaji_harness was imported")\n', encoding="utf-8"
    )
    prefix = kaji_command_prefix()
    result = subprocess.run(
        [prefix[0], "-v", *prefix[1:], "--version"],
        cwd=shadow,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == f"kaji {version('kaji')}"
    assert _loaded_kaji_init_paths(result.stderr) == {CHECKOUT / "kaji_harness" / "__init__.py"}
    assert str(shadow / "kaji_harness") not in result.stderr


def test_child_imports_from_the_import_root_given_by_parent(
    no_kaji_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "fake-root"
    package = root / "kaji_harness"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "cli_main.py").write_text(
        "def main() -> int:\n    print(__file__)\n    return 0\n", encoding="utf-8"
    )
    monkeypatch.setattr(self_command, "kaji_import_root", lambda: root)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = subprocess.run(
        kaji_argv(kaji_command_prefix(), "--version"),
        cwd=elsewhere,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()) == package / "cli_main.py"


def test_loaded_kaji_init_paths_handles_spaces_in_both_verbose_formats() -> None:
    source = "/tmp/checkout with spaces/kaji_harness/__init__.py"
    pyc = "/tmp/checkout with spaces/kaji_harness/__pycache__/__init__.cpython-312.pyc"
    stderr = "\n".join(
        [
            f"# {pyc} matches {source}",
            f"# code object from {pyc!r}",
            f"# code object from {source}",
            "# /tmp/x/other/__pycache__/m.pyc matches /tmp/x/other/m.py",
            "import 'kaji_harness' # <SourceFileLoader object at 0x0>",
        ]
    )
    assert _loaded_kaji_init_paths(stderr) == {Path(source)}


@pytest.mark.parametrize(
    "checkout",
    [
        "/tmp/checkout matches source",
        "/tmp/a matches b matches c",
        "/tmp/x.pyc matches y",
    ],
)
def test_loaded_kaji_init_paths_handles_matches_in_checkout_path(checkout: str) -> None:
    source = f"{checkout}/kaji_harness/__init__.py"
    pyc = f"{checkout}/kaji_harness/__pycache__/__init__.cpython-312.pyc"
    cached = f"# {pyc} matches {source}\n# code object from {pyc!r}"
    uncached = f"# code object from {source}"
    assert _loaded_kaji_init_paths(cached) == {Path(source)}
    assert _loaded_kaji_init_paths(uncached) == {Path(source)}

"""Issue #728: 検査は、共有 .venv の参照先ではなく、実行した checkout のコードで動く。

worktree の ``.venv`` は main の環境への symlink で、``kaji`` は editable install の参照先
（main）のコードを読む。checkout の使い捨ての写しで ``make validate-workflows`` を実行し、
写しのコードが使われることを確かめる。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SENTINEL = "SENTINEL-728"
_WORKFLOW_DIR = ".kaji/wf"
_COPIED = (
    "Makefile",
    "kaji_harness",
    ".kaji/config.toml",
    _WORKFLOW_DIR,
    ".claude/skills",
    ".agents/skills",
)
#: 外側の ``make check`` や agent の環境から引き継ぐと、条件が変わる変数。
_AMBIENT = ("MAKEFLAGS", "MAKELEVEL", "MFLAGS", "PYTHONPATH", "PYTHONSAFEPATH")

safe_path = pytest.mark.parametrize("safe_path", [None, "1"], ids=["safepath-unset", "safepath-1"])


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """``make validate-workflows`` に必要なファイルだけを持つ checkout の写しを返す。"""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *_COPIED],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    root = tmp_path / "checkout"
    for name in filter(None, listed.split("\0")):
        source = _REPO_ROOT / name
        if source.exists():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target, follow_symlinks=False)
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(root)], check=True)
    _track(root)
    return root


def _track(root: Path) -> None:
    subprocess.run(["git", "add", "-A", "--", _WORKFLOW_DIR], cwd=root, check=True)


def _add_sentinel(root: Path) -> None:
    """操作 B: 写しの検証コードを、読み込むと必ず失敗するように変える。"""
    with (root / "kaji_harness" / "workflow.py").open("a", encoding="utf-8") as f:
        f.write(f'\nraise RuntimeError("{_SENTINEL}")\n')


def _make_validate(
    root: Path, *, safe_path: str | None = None, pythonpath: Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT}
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env['PATH']}"
    if safe_path is not None:
        env["PYTHONSAFEPATH"] = safe_path
    if pythonpath is not None:
        env["PYTHONPATH"] = str(pythonpath)
    return subprocess.run(
        ["make", "validate-workflows"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@safe_path
@pytest.mark.parametrize("pythonpath", [None, _REPO_ROOT], ids=["path-unset", "path-other"])
def test_validate_workflows_runs_the_code_of_this_checkout(
    checkout: Path, safe_path: str | None, pythonpath: Path | None
) -> None:
    """操作 B の再現テスト: 修正前は別の checkout のコードが動き、成功していた。"""
    _add_sentinel(checkout)

    result = _make_validate(checkout, safe_path=safe_path, pythonpath=pythonpath)

    assert result.returncode != 0, result.stdout
    assert f"RuntimeError: {_SENTINEL}" in result.stderr


@safe_path
def test_validate_workflows_passes_on_an_unchanged_checkout(
    checkout: Path, safe_path: str | None
) -> None:
    result = _make_validate(checkout, safe_path=safe_path)

    assert result.returncode == 0, result.stderr


def test_validate_workflows_reports_an_invalid_workflow(checkout: Path) -> None:
    (checkout / _WORKFLOW_DIR / "broken-728.yaml").write_text("name: broken\n", encoding="utf-8")
    _track(checkout)

    result = _make_validate(checkout)

    assert result.returncode != 0
    assert "broken-728.yaml" in result.stderr


def test_validate_workflows_fails_without_tracked_workflows(checkout: Path) -> None:
    shutil.rmtree(checkout / _WORKFLOW_DIR)
    _track(checkout)

    result = _make_validate(checkout)

    assert result.returncode != 0
    assert "no tracked workflow YAML under .kaji/wf/" in result.stderr


@safe_path
def test_checkout_env_makes_children_import_this_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, safe_path: str | None
) -> None:
    """cwd が checkout の外でも、親の ``PYTHONPATH`` より先にこの checkout が見つかる。"""
    decoy = tmp_path / "decoy"
    (decoy / "kaji_harness").mkdir(parents=True)
    (decoy / "kaji_harness" / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(decoy))
    if safe_path is None:
        monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    else:
        monkeypatch.setenv("PYTHONSAFEPATH", safe_path)

    result = subprocess.run(
        [sys.executable, "-c", "import kaji_harness; print(kaji_harness.__file__)"],
        cwd=tmp_path,
        env=checkout_env(),
        capture_output=True,
        text=True,
        check=True,
    )

    assert Path(result.stdout.strip()) == _REPO_ROOT / "kaji_harness" / "__init__.py"

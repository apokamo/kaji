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

from tests import conftest
from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SENTINEL = "SENTINEL-728"
_WORKFLOW_DIR = ".kaji/wf"
_COPIED = (
    "Makefile",
    "kaji_harness",
    ".kaji/config.toml",
    ".claude/skills",
    ".agents/skills",
)
#: 外側の ``make check`` や agent の環境から引き継ぐと、条件が変わる変数。
_AMBIENT = ("MAKEFLAGS", "MAKELEVEL", "MFLAGS", "PYTHONPATH", "PYTHONSAFEPATH")

safe_path = pytest.mark.parametrize("safe_path", [None, "1"], ids=["safepath-unset", "safepath-1"])


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    return _copy_checkout(_REPO_ROOT, tmp_path / "checkout")


def _copy_checkout(source: Path, root: Path) -> Path:
    """``make validate-workflows`` に必要なファイルだけを持つ、``source`` の写しを作る。"""
    for name in _files_to_copy(source):
        if (source / name).exists():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, target, follow_symlinks=False)
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(root)], check=True)
    _track(root)
    return root


def _files_to_copy(source: Path) -> list[str]:
    """コードは commit 前の新しいファイルも含め、workflow YAML は検査対象の追跡済みに限る。"""
    names: list[str] = []
    for args in (
        ["--cached", "--others", "--exclude-standard", "--", *_COPIED],
        ["--cached", "--", _WORKFLOW_DIR],
    ):
        listed = subprocess.run(
            ["git", "ls-files", "-z", *args],
            cwd=source,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        names += [name for name in listed.split("\0") if name]
    return names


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


@pytest.mark.parametrize("name", ["checkout $v2", "checkout:v2"])
def test_validate_workflows_runs_this_checkout_whatever_its_path(tmp_path: Path, name: str) -> None:
    """シェルの展開や ``PYTHONPATH`` の区切りに当たる文字がパスにあっても、main に戻らない。"""
    root = _copy_checkout(_REPO_ROOT, tmp_path / name)
    _add_sentinel(root)

    result = _make_validate(root)

    assert result.returncode != 0, result.stdout
    assert f"RuntimeError: {_SENTINEL}" in result.stderr


@safe_path
def test_validate_workflows_passes_on_an_unchanged_checkout(
    checkout: Path, safe_path: str | None
) -> None:
    result = _make_validate(checkout, safe_path=safe_path)

    assert result.returncode == 0, result.stderr


def test_copy_leaves_out_untracked_workflows(checkout: Path, tmp_path: Path) -> None:
    """元の checkout にある未追跡の下書きは、元の検査と同じく対象にならない。"""
    draft = Path(_WORKFLOW_DIR) / "local-draft.yaml"
    (checkout / draft).write_text("name: unfinished\n", encoding="utf-8")

    copy = _copy_checkout(checkout, tmp_path / "copy")

    assert not (copy / draft).exists()
    result = _make_validate(copy)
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


def test_checkout_env_rejects_a_path_that_pythonpath_cannot_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conftest, "_CHECKOUT_ROOT", tmp_path / f"checkout{os.pathsep}v2")

    with pytest.raises(RuntimeError, match="PYTHONPATH"):
        checkout_env()

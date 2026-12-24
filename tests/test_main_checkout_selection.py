"""``select_main_checkout()`` が、曖昧なときに必ず失敗することを確かめる（Issue #593・#602・#721）。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from kaji_harness.errors import MainCheckoutSelectionError
from kaji_harness.providers import select_main_checkout
from kaji_harness.providers._worktree import WorktreeRecord, parse_worktree_records
from tests.issue_close_helpers import Checkouts, git, make_checkouts


@pytest.fixture(autouse=True)
def _no_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


@pytest.fixture()
def repo(outside_project_tmp_path: Path) -> Checkouts:
    return make_checkouts(outside_project_tmp_path)


# ============================================================
# Small: 一覧の解釈
# ============================================================


@pytest.mark.small
def test_records_keep_control_characters_and_attributes_after_the_branch() -> None:
    output = (
        b"worktree /r/.bare\0bare\0\0"
        b"worktree /r/a\nbranch refs/heads/main\0HEAD 1\0branch refs/heads/main\0prunable gone\0\0"
        b"worktree /r/b\0HEAD 2\0detached\0\0"
    )
    assert parse_worktree_records(output) == [
        WorktreeRecord("/r/.bare", None, False),
        WorktreeRecord("/r/a\nbranch refs/heads/main", "refs/heads/main", True),
        WorktreeRecord("/r/b", None, False),
    ]


@pytest.mark.small
def test_records_of_empty_output() -> None:
    assert parse_worktree_records(b"") == []


# ============================================================
# Medium: 実際の Git repository
# ============================================================


@pytest.mark.medium
@pytest.mark.parametrize("bare", [True, False], ids=["bare", "clone"])
@pytest.mark.parametrize("start", ["main", "feature", "subdirectory"])
def test_selects_the_checkout_from_anywhere_in_the_repository(
    outside_project_tmp_path: Path, bare: bool, start: str
) -> None:
    repo = make_checkouts(outside_project_tmp_path, bare=bare)
    (repo.main / "sub").mkdir()
    starts = {"main": repo.main, "feature": repo.feature, "subdirectory": repo.main / "sub"}
    assert select_main_checkout(starts[start], "main") == repo.main


@pytest.mark.medium
@pytest.mark.parametrize("branch", ["it's", "release/1.0", "$(id)", 'a"b', "é"])
def test_accepts_every_valid_branch_name(outside_project_tmp_path: Path, branch: str) -> None:
    repo = make_checkouts(outside_project_tmp_path, default_branch=branch)
    assert select_main_checkout(repo.feature, branch) == repo.main


@pytest.mark.medium
@pytest.mark.parametrize(
    "branch",
    [
        "",
        "[default_branch]",
        "main\n",
        "\nmain",
        "ma\0in",
        "ma\x01in",
        "ma\x7fin",
        "a:b",
        "a..b",
        "main ",
    ],
)
def test_rejects_invalid_branch_names_without_normalizing(repo: Checkouts, branch: str) -> None:
    with pytest.raises(MainCheckoutSelectionError, match="invalid default branch name"):
        select_main_checkout(repo.main, branch)


@pytest.mark.medium
def test_rejects_no_checkout(repo: Checkouts) -> None:
    git(repo.main, "checkout", "-q", "--detach")
    with pytest.raises(MainCheckoutSelectionError, match="exactly one checkout of main, found 0"):
        select_main_checkout(repo.main, "main")


@pytest.mark.medium
def test_rejects_two_checkouts(repo: Checkouts) -> None:
    git(repo.main, "worktree", "add", "-q", "-f", str(repo.root / "second"), "main")
    with pytest.raises(MainCheckoutSelectionError, match="exactly one checkout of main, found 2"):
        select_main_checkout(repo.main, "main")


@pytest.mark.medium
def test_rejects_a_stale_registration(repo: Checkouts) -> None:
    shutil.rmtree(repo.main)
    with pytest.raises(MainCheckoutSelectionError, match="prunable"):
        select_main_checkout(repo.feature, "main")


@pytest.mark.medium
def test_rejects_a_directory_outside_git(outside_project_tmp_path: Path) -> None:
    with pytest.raises(MainCheckoutSelectionError, match="worktree list"):
        select_main_checkout(outside_project_tmp_path, "main")


@pytest.mark.medium
@pytest.mark.parametrize("name", ["ma\nin", "main\n", "ma'in"])
def test_rejects_unsafe_paths(outside_project_tmp_path: Path, name: str) -> None:
    repo = make_checkouts(outside_project_tmp_path, main_name=name)
    (outside_project_tmp_path / "ma").mkdir(exist_ok=True)  # 改行で切った path を選ばないこと
    with pytest.raises(MainCheckoutSelectionError, match="newline or a single quote"):
        select_main_checkout(repo.feature, "main")


@pytest.mark.medium
@pytest.mark.parametrize("name", ["with space", 'a"$(b)`c`', "a\x01b", "é"])
def test_accepts_paths_that_are_safe_as_one_quoted_line(
    outside_project_tmp_path: Path, name: str
) -> None:
    repo = make_checkouts(outside_project_tmp_path, main_name=name)
    assert select_main_checkout(repo.feature, "main") == outside_project_tmp_path / name


@pytest.mark.medium
@pytest.mark.parametrize("target", ["real", "re\nal", "re'al"])
def test_resolves_symlinks_before_judging_the_path(repo: Checkouts, target: str) -> None:
    moved = repo.root / target
    repo.main.rename(moved)
    repo.main.symlink_to(moved)
    if target == "real":
        assert select_main_checkout(repo.feature, "main") == moved
    else:
        with pytest.raises(MainCheckoutSelectionError, match="resolved main checkout path"):
            select_main_checkout(repo.feature, "main")


@pytest.mark.medium
def test_rejects_another_repository_at_the_registered_path(repo: Checkouts) -> None:
    shutil.rmtree(repo.main)
    git(repo.root, "clone", "-q", "remote.git", str(repo.main))
    with pytest.raises(MainCheckoutSelectionError):
        select_main_checkout(repo.feature, "main")


@pytest.mark.medium
def test_rejects_a_plain_directory_inside_another_repository(
    outside_project_tmp_path: Path,
) -> None:
    # 登録の path が残っていても、worktree の最上位でなければ選ばない
    repo = make_checkouts(outside_project_tmp_path)
    (repo.main / ".git").unlink()
    git(repo.root, "init", "-q")
    with pytest.raises(MainCheckoutSelectionError):
        select_main_checkout(repo.feature, "main")

"""Issue の一時作業ディレクトリの解決と削除を検証する（Issue #509・#548・#602・#721）。"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from kaji_harness.errors import IssueTmpDirError, MainCheckoutSelectionError
from kaji_harness.issue_tmp import delete_issue_tmp_dir, resolve_issue_tmp_dir
from tests.issue_close_helpers import ISSUE, Checkouts, World, git, make_checkouts, make_world

pytestmark = pytest.mark.medium


@pytest.fixture(autouse=True)
def _no_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


@pytest.fixture()
def repo(outside_project_tmp_path: Path) -> Checkouts:
    return make_checkouts(outside_project_tmp_path)


def _write(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _target(repo: Checkouts) -> Path:
    return repo.main / "tmp" / "kaji" / ISSUE


# ============================================================
# 解決
# ============================================================


def _resolve(
    repo: Checkouts, *, start: Path | None = None, branch: str = "main", **env: str
) -> Path:
    return resolve_issue_tmp_dir(
        ISSUE, start_dir=start or repo.main, default_branch=branch, environ=env
    )


def test_harness_returns_the_physical_path_without_selecting_a_checkout(repo: Checkouts) -> None:
    attempt = repo.root / "attempt 1"
    attempt.mkdir()
    link = repo.root / "link"
    link.symlink_to(attempt)
    found = _resolve(repo, start=repo.root, branch="no:such", KAJI_TMP_DIR=str(link))
    assert found == attempt
    assert not (repo.main / "tmp").exists()


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_harness_does_not_fall_back_when_the_dir_is_unusable(repo: Checkouts, kind: str) -> None:
    path = repo.root / "attempt"
    if kind == "file":
        _write(path)
    with pytest.raises(IssueTmpDirError, match="cannot resolve KAJI_TMP_DIR"):
        _resolve(repo, KAJI_TMP_DIR=str(path))
    assert not (repo.main / "tmp").exists()


@pytest.mark.parametrize("start", ["main", "feature"])
def test_manual_creates_a_new_dir_under_the_main_checkout(repo: Checkouts, start: str) -> None:
    first = _resolve(repo, start=getattr(repo, start))
    second = _resolve(repo, start=getattr(repo, start), KAJI_TMP_DIR="")
    assert first != second
    for path in (first, second):
        assert path.is_dir()
        assert path.parent == _target(repo)
        assert path.name.startswith("manual-")
    assert (repo.main / "tmp/kaji/.gitignore").read_text(encoding="utf-8") == "*\n"
    assert not (repo.feature / "tmp").exists()


def test_manual_keeps_an_existing_gitignore(repo: Checkouts) -> None:
    _write(repo.main / "tmp/kaji/.gitignore", "mine\n")
    _resolve(repo)
    assert (repo.main / "tmp/kaji/.gitignore").read_text(encoding="utf-8") == "mine\n"


def test_manual_creates_nothing_when_the_checkout_is_ambiguous(repo: Checkouts) -> None:
    git(repo.main, "worktree", "add", "-q", "-f", str(repo.root / "second"), "main")
    with pytest.raises(MainCheckoutSelectionError):
        _resolve(repo)
    assert not (repo.main / "tmp").exists()


class TestTmpDirCommand:
    @pytest.fixture()
    def world(self, outside_project_tmp_path: Path) -> World:
        return make_world(outside_project_tmp_path)

    def test_prints_one_absolute_path(self, world: World) -> None:
        result = world.call("issue", "tmp-dir", f"gh:{ISSUE}")
        assert result.code == 0
        path = Path(result.stdout.removesuffix("\n"))
        assert path.parent == world.tmp
        assert world.gh_calls() == []

    @pytest.mark.parametrize(
        ("issue_id", "env", "code"),
        [("../x", {}, 2), ("", {}, 2), (ISSUE, {"KAJI_TMP_DIR": "/no/such/dir"}, 3)],
    )
    def test_failure_leaves_stdout_empty(
        self, world: World, issue_id: str, env: dict[str, str], code: int
    ) -> None:
        result = world.call("issue", "tmp-dir", issue_id, env=env)
        assert (result.code, result.stdout) == (code, "")
        assert result.stderr
        assert not (world.main / "tmp").exists()

    def test_unselectable_checkout_leaves_stdout_empty(self, world: World) -> None:
        git(world.main, "checkout", "-q", "--detach")
        result = world.call("issue", "tmp-dir", ISSUE)
        assert (result.code, result.stdout) == (3, "")
        assert "found 0" in result.stderr


# ============================================================
# 削除
# ============================================================


def _delete(repo: Checkouts, *, via_harness: bool = False, branch: str = "main", **env: str) -> str:
    return delete_issue_tmp_dir(
        ISSUE, start_dir=repo.main, default_branch=branch, via_harness=via_harness, environ=env
    )


def test_deletes_only_the_dir_of_the_issue(repo: Checkouts) -> None:
    _write(_target(repo) / "0001" / "a.txt")
    _write(_target(repo) / ".hidden" / "b.txt")
    _write(_target(repo) / "..odd")
    others = [
        _write(repo.main / "tmp/kaji/.gitignore", "*\n"),
        _write(repo.main / "tmp/kaji/7210/keep.txt"),
        _write(repo.feature / "tmp/kaji" / ISSUE / "keep.txt"),
        _write(repo.git_dir / "tmp/kaji" / ISSUE / "keep.txt"),
    ]
    assert _delete(repo) == "deleted"
    assert not _target(repo).exists()
    assert all(path.exists() for path in others)


def test_reports_nothing_to_delete(repo: Checkouts) -> None:
    assert _delete(repo) == "nothing to delete"


@pytest.mark.parametrize("attempt", ["0012", "261225000000/steps/close/attempt-001"])
def test_keeps_the_running_attempt_and_its_parents(repo: Checkouts, attempt: str) -> None:
    keep = _target(repo) / attempt
    kept_file = _write(keep / "in-use.txt")
    first = attempt.split("/")[0]
    siblings = [_write(_target(repo) / "0001/a.txt"), _write(_target(repo) / "manual-x/a.txt")]
    if "/" in attempt:
        siblings += [
            _write(_target(repo) / first / "steps/implement/a.txt"),
            _write(keep.parent / "attempt-002/a.txt"),
        ]
    result = _delete(repo, via_harness=True, KAJI_TMP_DIR=str(keep))
    assert result == f"deleted (kept the running attempt dir: {keep})"
    assert kept_file.exists()
    assert not any(path.parent.exists() for path in siblings)
    assert [child.name for child in _target(repo).iterdir()] == [first]


def test_deletes_everything_when_the_attempt_dir_is_elsewhere(repo: Checkouts) -> None:
    _write(_target(repo) / "0001/a.txt")
    elsewhere = repo.main / "tmp/kaji/7210/0001"
    elsewhere.mkdir(parents=True)
    assert _delete(repo, via_harness=True, KAJI_TMP_DIR=str(elsewhere)) == "deleted"
    assert elsewhere.is_dir()


@pytest.mark.parametrize("kind", ["empty", "missing", "issue-dir", "ancestor", "filesystem-root"])
def test_skips_when_the_attempt_dir_cannot_be_protected(repo: Checkouts, kind: str) -> None:
    file = _write(_target(repo) / "0001/a.txt")
    value = {
        "empty": "",
        "missing": str(repo.root / "missing"),
        "issue-dir": str(_target(repo)),
        "ancestor": str(repo.main / "tmp"),
        "filesystem-root": "/",
    }[kind]
    assert _delete(repo, KAJI_TMP_DIR=value).startswith("skipped (")
    assert file.exists()


def test_skips_when_the_harness_did_not_tell_the_attempt_dir(repo: Checkouts) -> None:
    file = _write(_target(repo) / "0001/a.txt")
    assert "KAJI_TMP_DIR is not set" in _delete(repo, via_harness=True)
    assert file.exists()


@pytest.mark.parametrize("linked", ["tmp", "tmp/kaji", f"tmp/kaji/{ISSUE}"])
def test_skips_when_a_level_is_a_symlink(repo: Checkouts, linked: str) -> None:
    outside = repo.root / "outside"
    rest = Path(f"tmp/kaji/{ISSUE}").relative_to(linked)
    file = _write(outside / rest / "0001/a.txt")
    link = repo.main / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    assert _delete(repo) == f"skipped (symlink or not a dir: {link})"
    assert file.exists()


def test_skips_when_the_issue_dir_is_a_file(repo: Checkouts) -> None:
    _write(_target(repo))
    assert _delete(repo).startswith("skipped (symlink or not a dir")
    assert _target(repo).exists()


def test_does_not_follow_symlinks_inside_the_issue_dir(repo: Checkouts) -> None:
    outside = _write(repo.root / "outside/a.txt")
    (_target(repo) / "0001").mkdir(parents=True)
    (_target(repo) / "link").symlink_to(outside.parent)
    (_target(repo) / "0001/link").symlink_to(outside.parent)
    (_target(repo) / "dangling").symlink_to(repo.root / "missing")
    assert _delete(repo) == "deleted"
    assert outside.exists()


@pytest.mark.parametrize("layout", ["two", "none", "invalid-name"])
def test_skips_when_the_main_checkout_is_not_decided(repo: Checkouts, layout: str) -> None:
    file = _write(_target(repo) / "0001/a.txt")
    if layout == "two":
        git(repo.main, "worktree", "add", "-q", "-f", str(repo.root / "second"), "main")
    elif layout == "none":
        git(repo.main, "checkout", "-q", "--detach")
    assert _delete(repo, branch="ma\0in" if layout == "invalid-name" else "main").startswith(
        "skipped ("
    )
    assert file.exists()


@pytest.fixture()
def locked() -> Iterator[list[Path]]:
    """テストが読み取り不能にしたディレクトリを、終了時に戻す。"""
    if os.geteuid() == 0:
        pytest.skip("root ignores directory permissions")
    paths: list[Path] = []
    yield paths
    for path in paths:
        if path.exists():
            path.chmod(stat.S_IRWXU)


def test_reports_what_could_not_be_deleted_and_deletes_the_rest(
    repo: Checkouts, locked: list[Path]
) -> None:
    stuck = _target(repo) / "0001"
    _write(stuck / "a.txt")
    _write(_target(repo) / "0002/b.txt")
    stuck.chmod(stat.S_IRUSR | stat.S_IXUSR)
    locked.append(stuck)
    assert _delete(repo) == f"partially failed (manual action needed: {stuck})"
    assert not (_target(repo) / "0002").exists()


def test_skips_when_the_first_dir_cannot_be_listed(repo: Checkouts, locked: list[Path]) -> None:
    file = _write(_target(repo) / "0001/a.txt")
    _target(repo).chmod(stat.S_IXUSR | stat.S_IWUSR)
    locked.append(_target(repo))
    assert _delete(repo) == f"skipped (cannot list: {_target(repo)})"
    assert file.exists()


def test_reports_a_dir_that_cannot_be_listed_after_a_deletion(
    repo: Checkouts, locked: list[Path]
) -> None:
    keep = _target(repo) / "run/steps/close"
    keep.mkdir(parents=True)
    _write(_target(repo) / "0001/a.txt")
    unreadable = _target(repo) / "run"
    unreadable.chmod(stat.S_IXUSR | stat.S_IWUSR)
    locked.append(unreadable)
    result = _delete(repo, KAJI_TMP_DIR=str(keep))
    assert result == f"partially failed (manual action needed: {unreadable})"
    assert keep.is_dir()
    assert not (_target(repo) / "0001").exists()

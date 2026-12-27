"""``kaji issue read-verdicts`` を別プロセスで起動し、偽の ``gh`` で端から端まで確かめる（Issue #720）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_REPO_ROOT = Path(__file__).resolve().parent.parent

_FAKE_GH = """#!/bin/sh
here=$(dirname "$0")
[ "$1" = "--version" ] && { echo "gh version 2.83.0 (2025-01-01)"; exit 0; }
[ "$*" = "api --paginate --slurp repos/owner/name/issues/12/comments?per_page=100" ] \\
  || { echo "unexpected: $*" >&2; exit 9; }
cat "$here/response"
exit "$(cat "$here/exit-code")"
"""

_CONFIG = """[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"

[execution]
default_timeout = 1800

[provider]
type = "github"

[provider.github]
repo = "owner/name"
"""


def _run(
    tmp_path: Path, response: str, *args: str, exit_code: int = 0
) -> subprocess.CompletedProcess[str]:
    repo, fake_bin = tmp_path / "repo", tmp_path / "bin"
    (repo / ".kaji").mkdir(parents=True)
    (repo / ".kaji" / "config.toml").write_text(_CONFIG, encoding="utf-8")
    fake_bin.mkdir()
    (fake_bin / "gh").write_text(_FAKE_GH, encoding="utf-8")
    (fake_bin / "gh").chmod(0o755)
    (fake_bin / "response").write_text(response, encoding="utf-8")
    (fake_bin / "exit-code").write_text(str(exit_code), encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(_REPO_ROOT),
    }
    return subprocess.run(
        [sys.executable, "-m", "kaji_harness.cli_main", "issue", "read-verdicts", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


_BACK = {
    "body": "<!-- kaji-verdict: step=final-check status=BACK_IMPLEMENT -->\r\n残件 A",
    "created_at": "2026-12-25T00:00:00Z",
    "user": {"login": "kamo"},
}
_PASS = {
    "body": "<!-- kaji-verdict: step=implement status=PASS -->\n完了",
    "created_at": "2026-12-25T00:00:01Z",
    "user": {"login": "kamo"},
}
_HISTORY = json.dumps([[_BACK]])
# 判定に使わない項目だけが壊れた応答。読めてしまうと「差し戻しなし」になる。
_UNUSED_FIELD = '[[{"body": "x", "created_at": "2026-12-25T00:00:00Z", "id": %s}]]'


def test_success(tmp_path: Path) -> None:
    response = json.dumps([[_BACK, _PASS], [_BACK]])
    proc = _run(tmp_path, response, "12", "--for", "implement")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "for": "implement",
        "state": "open",
        "open_count": 1,
        "latest_open": {
            "step": "final-check",
            "status": "BACK_IMPLEMENT",
            "created_at": "2026-12-25T00:00:00Z",
            "body": _BACK["body"],
        },
        "latest_open_after_pass": True,
    }


def test_no_comments_counts_zero(tmp_path: Path) -> None:
    proc = _run(tmp_path, "[[]]", "12", "--for", "final-check")
    assert (proc.returncode, json.loads(proc.stdout)) == (
        0,
        {"for": "final-check", "back_count": 0},
    )


_REVIEW_CODE_PASS = {
    "body": f"<!-- kaji-verdict: step=review-code status=PASS criteria=c1 head={'a' * 40} -->\n合格",
    "created_at": "2026-12-25T00:00:02Z",
    "user": {"login": "kamo"},
}
_REVIEW_CODE_RETRY = {
    "body": "<!-- kaji-verdict: step=review-code status=RETRY criteria=c1 -->\n残件",
    "created_at": "2026-12-25T00:00:03Z",
    "user": {"login": "kamo"},
}


def test_review_reads_the_passed_version(tmp_path: Path) -> None:
    response = json.dumps([[_PASS, _REVIEW_CODE_PASS]])
    proc = _run(tmp_path, response, "12", "--for", "review")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "for": "review",
        "passed": {
            "step": "review-code",
            "status": "PASS",
            "created_at": "2026-12-25T00:00:02Z",
            "body": _REVIEW_CODE_PASS["body"],
            "head": "a" * 40,
        },
        "reason": None,
    }


def test_review_without_a_passed_version_exits_zero(tmp_path: Path) -> None:
    response = json.dumps([[_REVIEW_CODE_PASS], [_REVIEW_CODE_RETRY]])
    proc = _run(tmp_path, response, "12", "--for", "review")
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["passed"] is None
    assert "RETRY" in result["reason"]


@pytest.mark.parametrize("for_step", ["final-check", "implement", "review"])
@pytest.mark.parametrize(
    ("response", "exit_code"),
    [
        (_HISTORY, 1),
        ("", 0),
        (f"{_HISTORY}\n{_HISTORY}", 0),
        (f"{_HISTORY}\nBROKEN", 0),
        ("[[null]]", 0),
        ("[[{}]]", 0),
        (json.dumps([[_BACK, None]]), 0),
        (_UNUSED_FIELD % "NaN", 0),
        (_UNUSED_FIELD % ("9" * 4500), 0),
    ],
    ids=[
        "exit-1",
        "empty",
        "two-documents",
        "trailing-garbage",
        "null",
        "no-body",
        "partly-null",
        "non-json-constant",
        "undecodable-integer",
    ],
)
def test_broken_fetch_exits_three_without_output(
    for_step: str, response: str, exit_code: int, tmp_path: Path
) -> None:
    proc = _run(tmp_path, response, "12", "--for", for_step, exit_code=exit_code)
    assert (proc.returncode, proc.stdout) == (3, ""), proc.stderr
    assert proc.stderr.startswith("Error: ")
    assert "Traceback" not in proc.stderr


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (("12", "--for", "fix-code"), 4),
        (("12", "--for", "nope"), 2),
        (("x/y", "--for", "design"), 2),
    ],
)
def test_other_failures(args: tuple[str, ...], code: int, tmp_path: Path) -> None:
    proc = _run(tmp_path, "[[]]", *args)
    assert (proc.returncode, proc.stdout) == (code, ""), proc.stderr

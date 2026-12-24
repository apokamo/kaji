"""Large-local: ``kaji issue set-pr-note`` as a real process with a stub ``gh`` (Issue #713).

The stub keeps the Issue body in a file. The body has an attached design document and is larger
than one command-line argument may be on Linux (131,072 bytes with 4 KiB pages), so it only
arrives intact when it goes through stdin. No network access.

large_forge is not added: every run would rewrite the body of a real Issue.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAX_ARG_BYTES = 131_072

_STUB_GH = r"""#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
body_path = os.environ["STUB_GH_BODY"]
if args[:1] == ["--version"]:
    print("gh version 2.80.0 (2025-09-01)")
elif args[:2] == ["issue", "view"]:
    with open(body_path, "rb") as f:
        body = f.read().decode("utf-8")
    print(json.dumps({"number": int(args[2]), "title": "t", "state": "OPEN", "body": body}))
elif args[:2] == ["issue", "edit"]:
    if os.environ.get("STUB_GH_FAIL_EDIT"):
        sys.stderr.write("HTTP 502\n")
        sys.exit(1)
    if args[-2:] != ["--body-file", "-"]:
        sys.exit("unexpected gh call: %r" % (args,))
    data = sys.stdin.buffer.read()
    with open(body_path, "wb") as f:
        f.write(data)
else:
    sys.exit("unexpected gh call: %r" % (args,))
"""

_NOTE = "> [!NOTE]\n> **Worktree**: `../kaji-fix-713`\n> **Branch**: `fix/713`\n"
_REST = (
    "\n<details>\n<summary>設計書</summary>\n\n"
    + _NOTE
    + "> **PR**: #456\n\n"
    + "日本語の設計書の行 👩‍💻\u2028区切り\r\n" * 3000
    + "\n</details>\n\n## 完了条件\n\n- [ ] 残る\n\n### ワークフロー完了後の確認項目\n\n- [ ] 残る\n\n"
)


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(_STUB_GH, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    config = tmp_path / "repo" / ".kaji" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "o/r"\n'
    )
    (tmp_path / "body").write_bytes((_NOTE + _REST).encode())
    return {
        **os.environ,
        "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(_REPO_ROOT),
        "STUB_GH_BODY": str(tmp_path / "body"),
    }


def _set_pr_note(env: dict[str, str], pr: str) -> subprocess.CompletedProcess[str]:
    code = "import sys; from kaji_harness.commands.main import main; sys.exit(main())"
    return subprocess.run(
        [sys.executable, "-c", code, "issue", "set-pr-note", "713", "--commit", "--pr", pr],
        cwd=Path(env["STUB_GH_BODY"]).parent / "repo",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _body(env: dict[str, str]) -> bytes:
    return Path(env["STUB_GH_BODY"]).read_bytes()


def test_only_the_pr_line_changes_in_a_large_body(env: dict[str, str]) -> None:
    assert len(_body(env)) > _MAX_ARG_BYTES
    for pr, result in (("gh:715", "added"), ("gh:715", "unchanged"), ("gh:716", "updated")):
        proc = _set_pr_note(env, pr)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {"issue": "713", "pr": pr, "result": result}
        assert _body(env) == f"{_NOTE}> **PR**: {pr}\n{_REST}".encode()


def test_failed_edit_keeps_the_body(env: dict[str, str]) -> None:
    before = _body(env)
    proc = _set_pr_note({**env, "STUB_GH_FAIL_EDIT": "1"}, "gh:715")
    assert proc.returncode == 3
    assert json.loads(proc.stdout)["result"] == "not_updated"
    assert "HTTP 502" in proc.stderr
    assert _body(env) == before

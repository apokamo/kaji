"""Executable fake of the ``herdr`` CLI for the watch workspace tests (Issue #627・#705).

受け取った argv を ``FAKE_HERDR_LOG`` に JSON Lines で記録する。``workspace list`` の応答は
``FAKE_HERDR_WORKSPACES``（標準出力そのもの）と ``FAKE_HERDR_WORKSPACES_RC`` で差し替えられる。
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path
from typing import Any

FAKE_HERDR = r"""
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_HERDR_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["workspace", "list"]:
    rc = int(os.environ.get("FAKE_HERDR_WORKSPACES_RC", "0"))
    if rc:
        print("injected: herdr server is not running", file=sys.stderr)
        sys.exit(rc)
    default = json.dumps({"id": "cli:workspace:list", "result": {
        "type": "workspace_list", "workspaces": [
            {"label": "kaji", "workspace_id": "w1", "number": 1, "focused": False},
            {"label": "charcuterie", "workspace_id": "wGV", "number": 10, "focused": True}]}})
    print(os.environ.get("FAKE_HERDR_WORKSPACES", default))
elif args[:2] == ["tab", "list"]:
    print(json.dumps({"id": "cli:tab:list", "result": {"type": "tab_list", "tabs": []}}))
elif args[:2] == ["pane", "list"]:
    print(json.dumps({"id": "cli:pane:list", "result": {"type": "pane_list", "panes": []}}))
elif args[:2] == ["tab", "create"]:
    ws = args[args.index("--workspace") + 1] if "--workspace" in args else "wFOCUSED"
    if ws == "wGONE":
        print(json.dumps({"error": {"code": "workspace_not_found",
                                    "message": "workspace wGONE not found"},
                          "id": "cli:tab:create"}))
        sys.exit(1)
    print(json.dumps({"id": "cli:tab:create", "result": {
        "type": "tab_created",
        "tab": {"tab_id": ws + ":t1", "workspace_id": ws},
        "root_pane": {"pane_id": ws + ":p1", "workspace_id": ws}}}))
elif args[:2] == ["pane", "run"]:
    print(json.dumps({"id": "cli:pane:run", "result": {"type": "ok"}}))
else:
    print("unexpected herdr call: " + " ".join(args), file=sys.stderr)
    sys.exit(1)
"""


def write_executable(path: Path, body: str) -> Path:
    """動いている Python で実行する script を書き、実行権限を付ける。"""
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def workspace_list_json(*workspaces: Any) -> str:
    """``herdr workspace list`` の応答（要素は検証せずそのまま入れる）。"""
    return json.dumps({"id": "x", "result": {"type": "workspace_list", "workspaces": workspaces}})


def read_calls(log: Path) -> list[list[str]]:
    """fake ``herdr`` が受け取った argv。"""
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


def created_workspaces(log: Path) -> list[tuple[str, str]]:
    """``tab create`` の ``(label, workspace)``。"""
    return [
        (args[args.index("--label") + 1], args[args.index("--workspace") + 1])
        for args in read_calls(log)
        if args[:2] == ["tab", "create"]
    ]


def set_herdr_workspace(root: Path, value: str, *, local: bool = True) -> None:
    """``[execution] herdr_workspace`` を書く（``value`` は TOML の値の表記）。"""
    if local:
        (root / ".kaji" / "config.local.toml").write_text(
            f"[execution]\nherdr_workspace = {value}\n", encoding="utf-8"
        )
        return
    path = root / ".kaji" / "config.toml"
    text = path.read_text(encoding="utf-8")
    assert "[execution]\n" in text
    path.write_text(
        text.replace("[execution]\n", f"[execution]\nherdr_workspace = {value}\n", 1),
        encoding="utf-8",
    )

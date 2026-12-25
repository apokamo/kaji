"""Codex の中断で終わる transcript と rollout の見本（Issue #770）.

実ログ（run ``261223180033`` / ``261128124134`` / ``260822045554`` / ``260731015744``）の末尾の形から
作り、ANSI 制御文字を含める。会話の本文と利用者の情報は含めない。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

SESSION_ID = "01a2a221-86a8-7323-a676-b231698ba212"
OTHER_SESSION_ID = "01a2203e-8227-74f3-9bb5-8a16655bc684"

NOTICE = "■ Conversation interrupted - use /feedback if something went wrong"
OLD_NOTICE = (
    "■ Conversation interrupted - tell the model what to do differently. "
    "Something went wrong? Hit `/\nfeedback` to report the issue."
)
_FRAME = (
    "╭──────────────────────────────╮\n"
    "│ >_ OpenAI Codex (v0.149.0)   │\n"
    "│ directory:   ~/dev/project   │\n"
    "╰──────────────────────────────╯\n\n"
)
_STATUS = "GPT-6.1 Terra low · ~/dev/project · main · Context 99% left"

#: 障害語を含む文 / ``■`` の項目 / 障害語の無い文。中断の後に出たら、どれも障害とみなす。
FAILURES = {
    "error-word": "error: connection reset by peer",
    "error-item": "■ stream disconnected before completion",
    "plain-sentence": "stream disconnected before completion",
}


def _at(column: int, text: str) -> str:
    """差分描画の 1 断片。改行の代わりにカーソル移動で位置を決める。"""
    return f"\x1b[40;{column}H\x1b[38;5;245m{text}\x1b[39m\x1b[K"


def codex_0180(
    *, before_shutdown: str = "", before_hint: str = "", session_id: str = SESSION_ID
) -> str:
    """0.180.0 の形。Issue #770 の不一致 1〜4 をすべて含む。

    Args:
        before_shutdown: 中断の後、``Shutting down...`` の前に挟む文字列。
        before_hint: 使用量の後、再開案内の前に挟む文字列。
        session_id: 再開案内の UUID。
    """
    return (
        _at(1, "• Reading the skill instructions")
        + "\r\n\r\n"
        + _at(1, "■ Conversation interrupted - use /feedback")
        + _at(44, "if something went wrong ")
        + _at(3, " 1 background terminal running · /ps to vi ")
        + _at(3, "▸ Explored files · ran 2 commands ")
        + _at(1, "•")
        + _at(3, "Waiting for the background terminal. ")
        + _at(1, "■ Convrsation interupted-use/feedback")
        + _at(38, "if something went wrong ")
        + _at(3, "⚠ weekly 18% left ")
        + before_shutdown
        + _at(1, "›")
        + _at(3, "Shutting down... ")
        + _at(3, f"{_STATUS} · Standard")
        + "\x1b[?25h\x1b[0mToken usage: total=8,317 input=7,883 (+ 80,634 cached) output=434 "
        "(reasoning 14)\r\n"
        + before_hint
        + "To continue this session, run:\r\n"
        + f"  \x1b[36mcodex resume {session_id}\x1b[39m\r\n"
        "Or run \x1b[36mcodex resume --all\x1b[39m and select Wait for the smoke test.\r\n"
    )


def codex_0172(
    *, before_shutdown: str = "", before_hint: str = "", session_id: str = SESSION_ID
) -> str:
    """0.172.0 の形。使用量の行が無く、最後の行に ``--all`` が無い。"""
    return (
        _at(1, NOTICE + "  ")
        + before_shutdown
        + _at(1, "›")
        + _at(3, "Shutting down... ")
        + _at(3, f"{_STATUS} ·Standard")
        + before_hint
        + "\x1b[?25hTo continue this session, run:\r\n"
        + f"  codex resume {session_id}\r\n"
        "Or run codex resume and select Run the readiness review.\r\n"
    )


def history_redraw(quoted: str = "Reading the skill instructions") -> str:
    """起動時の枠から次の中断の通知の直前までの、履歴全体の再描画。"""
    return (
        _FRAME + "  Tip: Use /rename to rename your threads.\n\n\n"
        "› Read the full task prompt from: /work/\n  prompt.txt\n\n"
        "⚠ MCP startup incomplete (failed: example)\n\n"
        f"• {quoted}\n  and continuing on an indented line.\n\n"
        "▸ Explored files\n"
        "─────────────────────────────\n\n"
    )


def codex_old_redraw(
    *, before_shutdown: str = "", before_hint: str = "", session_id: str = SESSION_ID
) -> str:
    """0.149.0 の形。折り返した通知の後に、枠から始まる履歴の再描画がある。"""
    prompt = "  › Ask Codex to do anything   gpt-5.6-sol medium · ~/dev/project · main ·…"
    return (
        f"\x1b[31m{OLD_NOTICE}\x1b[0m\n\n\n{prompt}"
        + history_redraw()
        + f"{OLD_NOTICE}\n\n\n"
        + before_shutdown
        + f"{prompt}  \x1b[1G› Shutting down... "
        + before_hint
        + f"To continue this session, run codex resume {session_id}\n"
    )


def codex_old_usage(
    *, before_shutdown: str = "", before_hint: str = "", session_id: str = SESSION_ID
) -> str:
    """0.145.0 の形。再描画を繰り返し、使用量の次の行に再開案内がある。"""
    footer = " › Implement {feature} gpt-5.6-sol high · ~/dev/project   esc again to edit"
    return (
        f"{OLD_NOTICE}{footer}\n"
        + (history_redraw() + f"{OLD_NOTICE}{footer}\n") * 3
        + before_shutdown
        + "› Shutting down... Token usage: total=401 input=300 (+ 403 cached) output=101 "
        "(reasoning 45)\n"
        + before_hint
        + f"To continue this session, run codex resume {session_id}\n"
    )


def notice_redrawn_after(failure: str, *, before: str = "", session_id: str = SESSION_ID) -> str:
    """通知 → ``failure`` → 通知の再描画 → 旧形式の終了案内（verify-design の例の形）。"""
    return (
        f"{before}{NOTICE}\n\n{failure}\n{NOTICE}\n› Shutting down...\nToken usage: total=10\n"
        f"To continue this session, run: codex resume {session_id}\n"
    )


def failure_after_blank(failure: str, *, before: str = "", session_id: str = SESSION_ID) -> str:
    """通知 → 空行 → ``failure`` → 旧形式の終了案内。通知の再描画は無い。"""
    return (
        f"{before}{NOTICE}\n\n{failure}\n› Shutting down...\nToken usage: total=10\n"
        f"To continue this session, run: codex resume {session_id}\n"
    )


#: 中断の前に agent が障害の文を引用した行。
QUOTED_FAILURE = f"• The log says {FAILURES['plain-sentence']}\n\n"

SHAPES = {
    "0.180.0": codex_0180,
    "0.172.0": codex_0172,
    "old-redraw": codex_old_redraw,
    "old-usage": codex_old_usage,
}


def event(event_type: str, **payload: object) -> dict[str, object]:
    """rollout の ``event_msg`` 1 行。"""
    return {
        "timestamp": "2026-12-23T09:00:57.151Z",
        "type": "event_msg",
        "payload": {"type": event_type, **payload},
    }


TASK_STARTED = event("task_started", turn_id="t1")
TURN_ABORTED = event("turn_aborted", turn_id="t1", reason="interrupted", duration_ms=21184)
TASK_COMPLETE = event("task_complete", turn_id="t1", last_agent_message="done")
ITEM_COMPLETED = event("item_completed", turn_id="t1", item={"type": "CommandExecution"})
RESPONSE_ITEM = {
    "timestamp": "2026-12-23T09:00:57.149Z",
    "type": "response_item",
    "payload": {"type": "message", "role": "developer", "content": []},
}


def rollout_text(*records: dict[str, object], marker: str = "") -> str:
    """先頭に会話の行（``marker`` を含む）を置いた rollout の本文。"""
    user = {
        "type": "response_item",
        "payload": {"type": "message", "role": "user", "content": [{"text": f"Read {marker}"}]},
    }
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in (user, *records))


def write_rollout(
    codex_home: Path,
    text: str,
    *,
    session_id: str = SESSION_ID,
    day: str = "2026/12/23",
    mtime: float | None = None,
) -> Path:
    """``CODEX_HOME`` に rollout を置く。"""
    directory = codex_home / "sessions" / day
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"rollout-{day.replace('/', '-')}T18-00-35-{session_id}.jsonl"
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path

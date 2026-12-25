"""Small tests: skill contracts for #543 (watch-triage forbidden list, kaji-issue-close labels)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.small

ROOT = Path(__file__).resolve().parent.parent
TRIAGE = ROOT / ".claude" / "skills" / "kaji-watch-triage" / "SKILL.md"
ISSUE_CLOSE = ROOT / ".claude" / "skills" / "kaji-issue-close" / "SKILL.md"
DESIGN = ROOT / "draft" / "design" / "issue-543-feat-series-issue-cli-skill.md"
_SECTION = re.compile(
    r"<!-- watch-triage-forbidden:start -->(.*?)<!-- watch-triage-forbidden:end -->", re.S
)


def _forbidden_ids(path: Path) -> set[str]:
    match = _SECTION.search(path.read_text(encoding="utf-8"))
    assert match is not None, f"{path}: forbidden section not found"
    ids: set[str] = set()
    for line in match.group(1).splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] not in ("ID", "") and not cells[0].startswith("-"):
            ids.add(cells[0])
    return ids


def test_triage_forbidden_list_matches_design() -> None:
    expected_543 = {
        "merge",
        "force-push",
        "rebase",
        "close",
        "labels",
        "issue-body",
        "kaji-state",
        "series-yaml",
        "code",
        "model-switch",
    }
    # Issue #656 で危険操作・permission の確認画面の承認を足した（#543 の設計書は #543 時点の集合のまま）
    assert _forbidden_ids(TRIAGE) == expected_543 | {"approve-confirmation"}
    if DESIGN.is_file():  # 設計書は merge 前の draft にだけある
        assert _forbidden_ids(DESIGN) == expected_543


def test_triage_hands_off_confirmation_screens() -> None:
    """#656: 危険操作・permission の確認画面は承認せず、maintainer に引き継ぐ。"""
    text = TRIAGE.read_text(encoding="utf-8")
    # 禁止事項の一覧は、maintainer がこの pane で明示的に許した場合だけ実行できる
    assert (
        "Carry out an operation in the forbidden list below only when the maintainer explicitly"
        " approves it in this pane" in text
    )
    assert "approve-confirmation" in _forbidden_ids(TRIAGE)
    # 除外条件: trust / import ダイアログ、agent の質問と取り違えない
    assert (
        "- dialog-answered: dialogs for a CLI update, model switch, a path outside the repo,"
        " authentication, or login, and\n  confirmation screens for a dangerous operation or a"
        " permission (they are not trust / import dialogs)" in text
    )
    assert (
        "- question-answered: category 3, anything whose category is unclear, and confirmation"
        " screens for a dangerous\n  operation or a permission (they are not questions from the"
        " agent)" in text
    )
    assert (
        "**A confirmation screen for a dangerous operation or a permission matches none of the"
        " 5 kinds.**" in text
    )
    assert "do not reject it with `No` / Esc as a recovery either" in text
    assert "Do not stop the run" in text


def test_triage_confirms_pane_ownership_before_using_the_pane() -> None:
    """#709: 所有を確認できない pane を読まず、入力せず、判断の根拠にもしない。"""
    text = " ".join(TRIAGE.read_text(encoding="utf-8").split())
    assert (
        "**Before you read the step's pane, and again before each input to it, confirm its ownership**"
        in text
    )
    # 読む手順は、所有の確認の後だけ
    read = "`herdr pane read <pane.pane_id> --source recent --lines 200`"
    assert text.count(read) == 1
    assert f"only after confirming the pane ownership (below): {read}" in text
    assert "`tokens.kaji_origin` equals `pane.origin_pane`" in text
    assert "`tokens.kaji_run` equals `pane.kaji_run`" in text
    # 確認できない場合の列挙と、してはいけないこと
    assert (
        "not confirmed** when the event's `pane` is null, `pane.kaji_run` is missing (an event"
        " written before Issue #709), the query fails, or a token differs" in text
    )
    assert "do not read the pane, do not send input to it, and do not use it as evidence" in text
    assert "Do not substitute the `pane` of `status_document` or of a fresh `kaji status`" in text
    assert "record `not-stalled` only when the logs alone show progress" in text


def test_triage_answers_only_class_1_and_2_questions() -> None:
    """#545 A4: 絶対規則 1 は分類 1・2 だけ答え、分類 3 と迷ったものは保守者に回す。"""
    text = TRIAGE.read_text(encoding="utf-8")
    assert "agent の質問には答えない" not in text
    assert "only for categories 1 and 2" in text
    assert (
        "Do not answer category 3 or anything whose category is unclear; report it and hand it to the"
        " maintainer" in text
    )
    assert "<!-- kaji-watch-triage: answer key=<event key> -->" in text
    assert "--retry-failed-step" in text
    assert "kaji watch record" in text
    assert "kaji watch retry" in text
    assert "retry-gate:" in text
    assert "kaji watch recoveries --issue <issue>" in text


AUTO_SECTION = re.compile(
    r"<!-- watch-triage-auto-recovery:start -->(.*?)<!-- watch-triage-auto-recovery:end -->", re.S
)
DESIGN_545 = ROOT / "draft" / "design" / "issue-545-feat-skills-skill.md"
_UNIT_NAMES = {"issue": "issue", "run": "run_id", "step": "step", "attempt": "attempt"}
_UNIT_NAMES["anchor"] = "anchor"


def _auto_rows(path: Path) -> dict[str, list[str]]:
    """自動復旧の表を ID → [停止, 操作, 上限の単位, 上限] の dict で返す（行の順序を保つ）。"""
    match = AUTO_SECTION.search(path.read_text(encoding="utf-8"))
    assert match is not None, f"{path}: auto-recovery section not found"
    rows: dict[str, list[str]] = {}
    for line in match.group(1).strip().splitlines()[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        assert len(cells) == 5, line
        rows[cells[0]] = cells[1:]
    return rows


def _auto_table(path: Path) -> dict[str, tuple[tuple[str, ...], int]]:
    # 単位の区切りは skill（英語）が ", "、#545 の設計書（日本語）が "・"
    return {
        key: (
            tuple(_UNIT_NAMES[part.strip()] for part in re.split(r"[・,]", cells[2])),
            int(cells[3]),
        )
        for key, cells in _auto_rows(path).items()
    }


# #545 D1 の発動条件（停止）と操作の、設計書（日本語）と skill（英語。Issue #582 で英訳）の対応。
# skill は英語、設計書は日本語のためバイト一致では比べられない。どちらかの文面を変えたらこの対応も直す
# （対応が崩れたまま片方だけ変わることを防ぐ）。
_AUTO_RECOVERY_TRANSLATION: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "continue-sent": (
        (
            "一時エラー（`at capacity`・rate limit・`overloaded`・5xx・接続の一時的な失敗）で止まった `pane_idle`",
            "`continue` を送り、`working` に戻るかを待つ",
        ),
        (
            "`pane_idle` stopped by a transient error (`at capacity`, rate limit, `overloaded`, 5xx,"
            " a temporary connection failure)",
            "Send `continue` and wait to see whether it returns to `working`",
        ),
    ),
    "wait": (
        (
            "usage limit（画面に再開の予定時刻がある。なければ continue-sent として扱う）",
            "予定時刻まで待つ（記録して自分のタブを閉じる）",
        ),
        (
            "usage limit (the screen shows the scheduled resume time; if it does not, treat it as"
            " continue-sent)",
            "Wait until the scheduled time (record it and close your own tab)",
        ),
    ),
    "dialog-answered": (
        (
            "repo の main checkout・worktree の中のパスへの信頼・取り込みのダイアログ",
            "許可で答える",
        ),
        (
            "A dialog asking to trust or import a path inside the repo's main checkout or a worktree",
            "Answer with allow",
        ),
    ),
    "question-answered": (
        (
            "step の agent の質問のうち `critical-decision-checklist.md` の分類 1・2",
            "答える（分類 2 は仮定・根拠・後段の検査先を Issue にコメント）",
        ),
        (
            "A question from the step's agent in category 1 or 2 of `critical-decision-checklist.md`",
            "Answer it (for category 2, comment the assumption, the basis, and the later check point"
            " on the Issue)",
        ),
    ),
    "retry-sent": (
        (
            "環境が原因の member の失敗（`aborted`）",
            "失敗した step から 1 回やり直す（`kaji recover <workflow> <issue> --retry-failed-step`）",
        ),
        (
            "A member failure caused by the environment (`aborted`)",
            "Retry once from the failed step (`kaji recover <workflow> <issue> --retry-failed-step`)",
        ),
    ),
}
_CODE_SPAN = re.compile(r"`[^`]+`")


def test_triage_auto_recovery_table_matches_code_and_design() -> None:
    from kaji_harness.watch.constants import AUTO_RECOVERY_LIMITS

    assert _auto_table(TRIAGE) == AUTO_RECOVERY_LIMITS
    skill = _auto_rows(TRIAGE)
    assert list(skill) == list(_AUTO_RECOVERY_TRANSLATION)
    for key, (_, english) in _AUTO_RECOVERY_TRANSLATION.items():
        assert tuple(skill[key][:2]) == english, key
    if DESIGN_545.is_file():  # 設計書は merge 前の draft にだけある
        assert _auto_table(DESIGN_545) == AUTO_RECOVERY_LIMITS
        design = _auto_rows(DESIGN_545)
        assert list(design) == list(skill)
        for key, (japanese, _) in _AUTO_RECOVERY_TRANSLATION.items():
            assert tuple(design[key][:2]) == japanese, key
            # 訳さないコード（停止の種別・コマンド・ファイル名）は両方で同じ（語順は言語で変わる）
            for column in (0, 1):
                assert sorted(_CODE_SPAN.findall(design[key][column])) == sorted(
                    _CODE_SPAN.findall(skill[key][column])
                ), (key, column)


def _table_after(text: str, heading: str) -> list[str]:
    body = text.split(heading, 1)[1]
    rows: list[str] = []
    started = False
    for line in body.splitlines():
        if line.startswith("|"):
            started = True
            rows.append(line)
        elif started:
            break
    return rows[2:]


def test_triage_retry_child_table_matches_classifier() -> None:
    from kaji_harness.watch.recovery import RETRY_CHILD_STATES

    text = TRIAGE.read_text(encoding="utf-8")
    rows = _table_after(text, "#### Retry and start confirmation")
    assert len(rows) == 5
    found = [re.search(r"\(`([a-z_]+)`", row) for row in rows]
    assert tuple(m.group(1) for m in found if m is not None) == RETRY_CHILD_STATES
    assert "latest_run.recovery.parent_run_id" in text


def test_triage_usage_limit_table() -> None:
    text = TRIAGE.read_text(encoding="utf-8")
    rows = _table_after(text, "#### Before and after the scheduled usage-limit reset time")
    assert len(rows) == 9
    assert "**Do not pass an old scheduled time to `wait`**" in text
    assert "**Before `retry`**, `record --outcome wait --until <scheduled time>`" in text


def test_issue_close_calls_watch_labels() -> None:
    text = ISSUE_CLOSE.read_text(encoding="utf-8")
    assert '"$KAJI" close finish' in text  # state:done は finish の中で付く
    assert '"$KAJI" close mark-follow-up' in text
    assert "kaji_harness.scripts.watch_labels" not in text


RUN_WATCHED = ROOT / ".claude" / "skills" / "kaji-run-watched" / "SKILL.md"


def test_run_watched_forbids_hand_written_yaml_and_direct_launch() -> None:
    text = RUN_WATCHED.read_text(encoding="utf-8")
    assert "Do not write the series YAML or the draft by hand" in text
    assert "Do not start `kaji run` / `kaji run-series` directly" in text
    assert "python -m kaji_harness.scripts.run_watched plan" in text
    assert "python -m kaji_harness.scripts.run_watched execute --draft" in text
    link = ROOT / ".agents" / "skills" / "kaji-run-watched"
    assert link.is_symlink() and link.resolve() == RUN_WATCHED.parent.resolve()

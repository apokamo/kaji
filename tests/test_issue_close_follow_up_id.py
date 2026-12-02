"""issue-close の follow-up ID が Bash 呼び出しをまたいでも失われないことを確認する（Issue #551）。

agent の Bash tool は呼び出しごとに別の shell プロセスで実行するため、§ 2 / § 3 で設定した
シェル変数 ``FOLLOW_UP_ID`` は § 4 のブロックへ引き継がれない。SKILL.md の各ブロックは
文脈変数 ``[follow_up_issue_id]`` の実値をブロック冒頭で受け取り、空・非数値・placeholder
未置換なら親本文の更新前に停止しなければならない。

各ブロックを SKILL.md から抜き出し、``FOLLOW_UP_ID`` を持たない新しい bash プロセスで、
``kaji`` を stub に差し替えて実行する（実 Issue の作成・編集・close はしない）。
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

_SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/issue-close/SKILL.md"
_SECTION_2 = "### 2. Check the parent marker and existing Issues"
_SECTION_3 = "### 3. Create the follow-up Issue"
_SECTION_4 = "### 4. Append the marker to the parent body"
_SECTION_END = "> **Record the result**: `follow_up_result`"
_PLACEHOLDER = "[follow_up_issue_id]"
_PARENT_ID = "551"
_MARKER_PREFIX = "<!-- kaji-follow-up-issue:"
_BASH_BLOCK_RE = re.compile(r"```bash\n(?P<body>.*?)\n```", re.DOTALL)

_STUB_KAJI = r"""#!/usr/bin/env bash
set -eu
printf '%s\n' "$*" >> "$STUB_DIR/calls.log"
case "$1 $2" in
  "issue view")
    case " $* " in
      *" body "*)
        [ ! -e "$STUB_DIR/view_body_fails" ] || exit 1
        if [ "$3" = "$STUB_PARENT_ID" ]; then
          cat "$STUB_DIR/body"
        else
          cat "$STUB_DIR/body_$3"
        fi
        ;;
      *" state "*) cat "$STUB_DIR/state" ;;
      *" title "*) cat "$STUB_DIR/title" ;;
      *) exit 2 ;;
    esac
    ;;
  "issue edit")
    id=$3
    shift 3
    body_file=
    while [ $# -gt 0 ]; do
      case $1 in
        --body-file) body_file=$2; shift 2 ;;
        *) shift ;;
      esac
    done
    printf '%s\n' "$id" >> "$STUB_DIR/edited_ids"
    if [ "$id" = "$STUB_PARENT_ID" ] && [ ! -e "$STUB_DIR/no_persist" ]; then
      if [ -e "$STUB_DIR/persist_crlf" ]; then
        # web UI 経由の編集で本文が CRLF になった場合を模す
        awk '{ sub(/\r$/, ""); printf "%s\r\n", $0 }' "$body_file" > "$STUB_DIR/body"
      else
        cp "$body_file" "$STUB_DIR/body"
      fi
    fi
    ;;
  "issue create")
    cat "$STUB_DIR/create_output"
    ;;
  *)
    exit 2
    ;;
esac
"""

_PARENT_BODY = "## 概要\n\n親 Issue の本文\n\n### ワークフロー完了後の確認項目\n\n- [ ] 事後確認\n"


@dataclass
class _Result:
    returncode: int
    stdout: str
    edited_ids: list[str]
    parent_body: str
    calls: list[str]


def _skill_text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _section(start: str, end: str) -> str:
    text = _skill_text()
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


def _bash_block(start: str, end: str, needle: str) -> str:
    blocks = [m["body"] for m in _BASH_BLOCK_RE.finditer(_section(start, end))]
    matched = [block for block in blocks if needle in block]
    assert len(matched) == 1, f"{start} に {needle!r} を含む bash ブロックが 1 件ではない"
    return matched[0]


def _run_block(
    block: str,
    tmp_path: Path,
    *,
    follow_up_id: str | None,
    state: str = "OPEN",
    create_output: str = "",
    persist: bool = True,
    parent_body: str = _PARENT_BODY,
    follow_up_bodies: dict[str, str] | None = None,
    body_fetch_fails: bool = False,
    persist_crlf: bool = False,
) -> _Result:
    stub_dir = tmp_path / "stub"
    bin_dir = tmp_path / "bin"
    skill_tmp = tmp_path / "skill-tmp"
    for d in (stub_dir, bin_dir, skill_tmp):
        d.mkdir(exist_ok=True)
    kaji = bin_dir / "kaji"
    kaji.write_text(_STUB_KAJI, encoding="utf-8")
    kaji.chmod(kaji.stat().st_mode | stat.S_IXUSR)
    # CR をそのまま渡すため bytes で書く
    (stub_dir / "body").write_bytes(parent_body.encode("utf-8"))
    for issue_id, body in (follow_up_bodies or {}).items():
        (stub_dir / f"body_{issue_id}").write_bytes(body.encode("utf-8"))
    if body_fetch_fails:
        (stub_dir / "view_body_fails").touch()
    if persist_crlf:
        (stub_dir / "persist_crlf").touch()
    (stub_dir / "state").write_text(f"{state}\n", encoding="utf-8")
    (stub_dir / "title").write_text("親 Issue のタイトル\n", encoding="utf-8")
    (stub_dir / "create_output").write_text(create_output, encoding="utf-8")
    if not persist:
        (stub_dir / "no_persist").touch()
    (skill_tmp / "kaji-follow-up-body.md").write_text("follow-up body\n", encoding="utf-8")

    script = (
        block.replace("'[main_repo]'", shlex.quote(str(tmp_path)))
        .replace("[skill_tmp_dir]", str(skill_tmp))
        .replace("[issue_id]", _PARENT_ID)
        .replace("[issue_ref]", f"#{_PARENT_ID}")
    )
    if follow_up_id is not None:
        script = script.replace(_PLACEHOLDER, follow_up_id)

    # 前の Bash 呼び出しのシェル変数は残らない: FOLLOW_UP_ID を持たない新しいプロセスで実行する
    env = {k: v for k, v in os.environ.items() if not k.startswith("FOLLOW_UP_")}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        STUB_DIR=str(stub_dir),
        STUB_PARENT_ID=_PARENT_ID,
    )
    proc = subprocess.run(
        ["bash", "-c", script],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    edited = stub_dir / "edited_ids"
    calls_log = stub_dir / "calls.log"
    return _Result(
        returncode=proc.returncode,
        stdout=proc.stdout,
        edited_ids=edited.read_text(encoding="utf-8").split() if edited.exists() else [],
        parent_body=(stub_dir / "body").read_bytes().decode("utf-8"),
        calls=calls_log.read_text(encoding="utf-8").splitlines() if calls_log.exists() else [],
    )


def _marker_lines(body: str) -> list[str]:
    return [line for line in body.splitlines() if line.startswith(_MARKER_PREFIX)]


def _parent_marker_block() -> str:
    return _bash_block(_SECTION_4, _SECTION_END, "kaji-parent-body-with-follow-up.md")


def _state_check_block() -> str:
    return _bash_block(_SECTION_2, _SECTION_3, "FOLLOW_UP_STATE=")


def _create_block() -> str:
    return _bash_block(_SECTION_3, _SECTION_4, "kaji issue create")


_INVALID_IDS = [
    pytest.param("", id="empty"),
    pytest.param("abc", id="non_numeric"),
    pytest.param("12a", id="mixed"),
    pytest.param(" 12", id="leading_space"),
    pytest.param(None, id="placeholder_unsubstituted"),
]


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestParentMarkerBlock:
    @pytest.mark.parametrize("follow_up_id", _INVALID_IDS)
    def test_invalid_id_aborts_before_parent_update(
        self, follow_up_id: str | None, tmp_path: Path
    ) -> None:
        result = _run_block(_parent_marker_block(), tmp_path, follow_up_id=follow_up_id)

        assert result.returncode != 0
        assert "ABORT" in result.stdout
        assert result.edited_ids == []
        assert _marker_lines(result.parent_body) == []

    def test_valid_id_is_used_without_shell_variable(self, tmp_path: Path) -> None:
        result = _run_block(_parent_marker_block(), tmp_path, follow_up_id="999")

        assert result.returncode == 0, result.stdout
        assert result.edited_ids == [_PARENT_ID]
        assert _marker_lines(result.parent_body) == ["<!-- kaji-follow-up-issue: 999 -->"]
        assert result.parent_body.startswith(_PARENT_BODY.rstrip("\n"))

    def test_marker_missing_after_update_aborts(self, tmp_path: Path) -> None:
        result = _run_block(_parent_marker_block(), tmp_path, follow_up_id="999", persist=False)

        assert result.returncode != 0
        assert "ABORT" in result.stdout


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestExistingMarkerStateBlock:
    def test_open_follow_up_is_reused(self, tmp_path: Path) -> None:
        result = _run_block(_state_check_block(), tmp_path, follow_up_id="999", state="OPEN")

        assert result.returncode == 0, result.stdout
        assert result.edited_ids == []

    def test_closed_follow_up_aborts(self, tmp_path: Path) -> None:
        result = _run_block(_state_check_block(), tmp_path, follow_up_id="999", state="CLOSED")

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    @pytest.mark.parametrize("follow_up_id", _INVALID_IDS)
    def test_invalid_id_aborts(self, follow_up_id: str | None, tmp_path: Path) -> None:
        result = _run_block(_state_check_block(), tmp_path, follow_up_id=follow_up_id)

        assert result.returncode != 0
        assert "ABORT" in result.stdout


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestCreateBlock:
    def test_created_id_is_reported_for_next_call(self, tmp_path: Path) -> None:
        result = _run_block(
            _create_block(),
            tmp_path,
            follow_up_id=None,
            create_output="https://github.com/owner/repo/issues/1234\n",
        )

        assert result.returncode == 0, result.stdout
        assert result.edited_ids == ["1234"]
        assert "follow_up_issue_id=1234" in result.stdout.splitlines()

    def test_unparsable_create_output_aborts_before_persist(self, tmp_path: Path) -> None:
        result = _run_block(
            _create_block(),
            tmp_path,
            follow_up_id=None,
            create_output="https://github.com/owner/repo/issues/\n",
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout
        assert result.edited_ids == []


@pytest.mark.small
@pytest.mark.parametrize(
    ("start", "end"),
    [(_SECTION_2, _SECTION_3), (_SECTION_3, _SECTION_4)],
    ids=["section_2", "section_3"],
)
def test_sections_record_follow_up_issue_id(start: str, end: str) -> None:
    assert "context variable `follow_up_issue_id`" in _section(start, end)


@pytest.mark.small
def test_section_4_keeps_skip_for_existing_valid_marker() -> None:
    assert "keep the existing one" in _section(_SECTION_4, _SECTION_END)


# ---------------------------------------------------------------------------
# Issue #618: マーカーは「行全体がマーカーだけの行」に限る
#
# 親本文にマーカーの説明文の行（表・インラインコード）があっても、§ 2 の検出・§ 4 の件数確認・
# § 2 再利用条件 3 の parent マーカー確認はその行を数えない。比較前に除くのは行末の CR だけで、
# 行中の CR を含む行はマーカーとして扱わない。
# ---------------------------------------------------------------------------

_COMPLETION_CRITERIA = (
    Path(__file__).resolve().parent.parent / "docs/dev/workflow_completion_criteria.md"
)
# skill は英語（#582）、正本の docs は #583 の英訳まで日本語のため、照合する文言を分ける
_LINE_RULE_SKILL = "only a line that is the marker and nothing else"
_LINE_RULE_CRITERIA = "行全体がマーカーだけの行"
_FULL_LINE_MARKER_RE = re.compile(r"^<!-- kaji-follow-up-issue: [0-9]+ -->$")
_FOLLOW_UP_ID = "777"
_PARENT_REF_MARKER = f"<!-- kaji-follow-up-parent: #{_PARENT_ID} -->"
# (A) #582 本文 201 行目と同形の説明行（ID が数字でない）
_DESCRIPTION_NON_NUMERIC = (
    "| `<!-- kaji-follow-up-issue: N -->` / `<!-- kaji-follow-up-parent: #N -->` | `issue-close` |"
)
# (B) ID が数字の説明行。数字 ID に限定した部分一致では誤検出する
_DESCRIPTION_NUMERIC = (
    "| `<!-- kaji-follow-up-issue: 123 -->` | 説明 |\n"
    f"例: `<!-- kaji-follow-up-parent: #{_PARENT_ID} -->` を書く"
)
_DESCRIPTIONS = [
    pytest.param(_DESCRIPTION_NON_NUMERIC, id="description_non_numeric_id"),
    pytest.param(_DESCRIPTION_NUMERIC, id="description_numeric_id"),
]
_INNER_CR_MARKER = "<!-- kaji-follow-up-issue: 9\r99 -->"


def _parent_body_with(extra: str) -> str:
    """確認項目つきの親本文に ``extra`` の行を加えた本文を返す。"""
    return f"## 設計\n\n| マーカー | 担当 |\n|---|---|\n{extra}\n\n{_PARENT_BODY}"


def _to_crlf(text: str) -> str:
    return text.replace("\n", "\r\n")


def _full_line_markers(body: str) -> list[str]:
    """行末の CR だけを除いたうえで、行全体がマーカーの行を返す。"""
    lines = (line.removesuffix("\r") for line in body.split("\n"))
    return [line for line in lines if _FULL_LINE_MARKER_RE.fullmatch(line)]


def _detect_block() -> str:
    return _bash_block(_SECTION_2, _SECTION_3, "follow_up_marker=none")


def _parent_ref_block() -> str:
    return _bash_block(_SECTION_2, _SECTION_3, "kaji-follow-up-parent")


def _follow_up_body(extra: str = "") -> str:
    return f"{_PARENT_REF_MARKER}\n\n## 概要\n\n{extra}\n\n- [ ] 事後確認\n"


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestParentMarkerCountIgnoresDescriptionLines:
    """§ 4 の追記後確認が説明文の行をマーカーとして数えない（#582 の再現）。"""

    @pytest.mark.parametrize("description", _DESCRIPTIONS)
    def test_description_line_is_not_counted(self, description: str, tmp_path: Path) -> None:
        result = _run_block(
            _parent_marker_block(),
            tmp_path,
            follow_up_id="999",
            parent_body=_parent_body_with(description),
        )

        assert result.returncode == 0, result.stdout
        assert result.edited_ids == [_PARENT_ID]
        assert _full_line_markers(result.parent_body) == ["<!-- kaji-follow-up-issue: 999 -->"]
        assert description in result.parent_body

    def test_crlf_body_is_accepted(self, tmp_path: Path) -> None:
        result = _run_block(
            _parent_marker_block(),
            tmp_path,
            follow_up_id="999",
            parent_body=_to_crlf(_parent_body_with(_DESCRIPTION_NUMERIC)),
            persist_crlf=True,
        )

        assert result.returncode == 0, result.stdout
        assert "\r\n<!-- kaji-follow-up-issue: 999 -->\r\n" in result.parent_body

    def test_inner_cr_line_is_not_counted(self, tmp_path: Path) -> None:
        result = _run_block(
            _parent_marker_block(),
            tmp_path,
            follow_up_id="999",
            parent_body=_parent_body_with(_INNER_CR_MARKER),
        )

        assert result.returncode == 0, result.stdout
        assert "ABORT" not in result.stdout

    def test_existing_full_line_marker_still_counts(self, tmp_path: Path) -> None:
        result = _run_block(
            _parent_marker_block(),
            tmp_path,
            follow_up_id="999",
            parent_body=_parent_body_with("<!-- kaji-follow-up-issue: 5 -->"),
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout
        assert "markers=2" in result.stdout


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestParentMarkerDetectBlock:
    """§ 2 の親マーカー検出が行全体のマーカー行だけを対象にする。"""

    @pytest.mark.parametrize("description", _DESCRIPTIONS)
    def test_description_only_reports_none(self, description: str, tmp_path: Path) -> None:
        result = _run_block(
            _detect_block(), tmp_path, follow_up_id=None, parent_body=_parent_body_with(description)
        )

        assert result.returncode == 0, result.stdout
        assert result.stdout.splitlines() == ["follow_up_marker=none"]
        assert result.edited_ids == []

    def test_single_marker_reports_id(self, tmp_path: Path) -> None:
        result = _run_block(
            _detect_block(),
            tmp_path,
            follow_up_id=None,
            parent_body=_parent_body_with(f"<!-- kaji-follow-up-issue: {_FOLLOW_UP_ID} -->"),
        )

        assert result.returncode == 0, result.stdout
        assert result.stdout.splitlines() == [f"follow_up_issue_id={_FOLLOW_UP_ID}"]

    @pytest.mark.parametrize("description", _DESCRIPTIONS)
    def test_description_and_marker_reports_marker_id(
        self, description: str, tmp_path: Path
    ) -> None:
        body = (
            _parent_body_with(description) + f"\n<!-- kaji-follow-up-issue: {_FOLLOW_UP_ID} -->\n"
        )
        result = _run_block(_detect_block(), tmp_path, follow_up_id=None, parent_body=body)

        assert result.returncode == 0, result.stdout
        assert result.stdout.splitlines() == [f"follow_up_issue_id={_FOLLOW_UP_ID}"]

    def test_multiple_markers_abort(self, tmp_path: Path) -> None:
        body = _parent_body_with(
            "<!-- kaji-follow-up-issue: 5 -->\n<!-- kaji-follow-up-issue: 6 -->"
        )
        result = _run_block(_detect_block(), tmp_path, follow_up_id=None, parent_body=body)

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    def test_body_fetch_failure_aborts(self, tmp_path: Path) -> None:
        result = _run_block(_detect_block(), tmp_path, follow_up_id=None, body_fetch_fails=True)

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    def test_crlf_marker_is_accepted(self, tmp_path: Path) -> None:
        body = _to_crlf(
            _parent_body_with(
                f"{_DESCRIPTION_NUMERIC}\n<!-- kaji-follow-up-issue: {_FOLLOW_UP_ID} -->"
            )
        )
        result = _run_block(_detect_block(), tmp_path, follow_up_id=None, parent_body=body)

        assert result.returncode == 0, result.stdout
        assert result.stdout.splitlines() == [f"follow_up_issue_id={_FOLLOW_UP_ID}"]

    def test_inner_cr_line_is_not_a_marker(self, tmp_path: Path) -> None:
        result = _run_block(
            _detect_block(),
            tmp_path,
            follow_up_id=None,
            parent_body=_parent_body_with(_INNER_CR_MARKER),
        )

        assert result.returncode == 0, result.stdout
        assert result.stdout.splitlines() == ["follow_up_marker=none"]


@pytest.mark.medium
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
class TestFollowUpParentMarkerBlock:
    """§ 2 再利用条件 3: follow-up 本文の parent マーカー行が行全体の一致で 1 件ある。"""

    @pytest.mark.parametrize("description", _DESCRIPTIONS)
    def test_marker_line_with_description_passes(self, description: str, tmp_path: Path) -> None:
        result = _run_block(
            _parent_ref_block(),
            tmp_path,
            follow_up_id=_FOLLOW_UP_ID,
            follow_up_bodies={_FOLLOW_UP_ID: _follow_up_body(description)},
        )

        assert result.returncode == 0, result.stdout
        assert result.edited_ids == []

    def test_description_only_aborts(self, tmp_path: Path) -> None:
        body = f"## 概要\n\n{_DESCRIPTION_NUMERIC}\n"
        result = _run_block(
            _parent_ref_block(),
            tmp_path,
            follow_up_id=_FOLLOW_UP_ID,
            follow_up_bodies={_FOLLOW_UP_ID: body},
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    def test_other_parent_aborts(self, tmp_path: Path) -> None:
        body = _follow_up_body().replace(f"#{_PARENT_ID}", "#552")
        result = _run_block(
            _parent_ref_block(),
            tmp_path,
            follow_up_id=_FOLLOW_UP_ID,
            follow_up_bodies={_FOLLOW_UP_ID: body},
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    def test_crlf_body_is_accepted(self, tmp_path: Path) -> None:
        result = _run_block(
            _parent_ref_block(),
            tmp_path,
            follow_up_id=_FOLLOW_UP_ID,
            follow_up_bodies={_FOLLOW_UP_ID: _to_crlf(_follow_up_body(_DESCRIPTION_NUMERIC))},
        )

        assert result.returncode == 0, result.stdout

    def test_inner_cr_marker_aborts(self, tmp_path: Path) -> None:
        inner_cr_ref = f"#{_PARENT_ID[:1]}\r{_PARENT_ID[1:]}"
        body = _follow_up_body().replace(f"#{_PARENT_ID}", inner_cr_ref)
        result = _run_block(
            _parent_ref_block(),
            tmp_path,
            follow_up_id=_FOLLOW_UP_ID,
            follow_up_bodies={_FOLLOW_UP_ID: body},
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    def test_body_fetch_failure_aborts(self, tmp_path: Path) -> None:
        result = _run_block(
            _parent_ref_block(), tmp_path, follow_up_id=_FOLLOW_UP_ID, body_fetch_fails=True
        )

        assert result.returncode != 0
        assert "ABORT" in result.stdout

    @pytest.mark.parametrize("follow_up_id", _INVALID_IDS)
    def test_invalid_id_aborts_before_fetch(self, follow_up_id: str | None, tmp_path: Path) -> None:
        result = _run_block(_parent_ref_block(), tmp_path, follow_up_id=follow_up_id)

        assert result.returncode != 0
        assert "ABORT" in result.stdout
        assert result.calls == []


@pytest.mark.small
@pytest.mark.parametrize(
    ("start", "end"),
    [(_SECTION_2, _SECTION_3), (_SECTION_4, _SECTION_END)],
    ids=["section_2", "section_4"],
)
def test_partial_match_marker_count_is_removed(start: str, end: str) -> None:
    assert "grep -cF '<!-- kaji-follow-up-issue:'" not in _section(start, end)


@pytest.mark.small
def test_line_rule_is_documented_in_skill_and_criteria() -> None:
    criteria = _COMPLETION_CRITERIA.read_text(encoding="utf-8")
    begin = criteria.index("## follow-up Issue への移管")
    transfer_section = criteria[begin : criteria.index("\n## ", begin + 1)]

    assert _LINE_RULE_SKILL in _section(_SECTION_2, _SECTION_3)
    assert _LINE_RULE_CRITERIA in transfer_section

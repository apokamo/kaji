"""完了後の確認項目を follow-up Issue に引き継ぐための、本文の読み取りと作成（Issue #767）。

GitHub には触れない。再利用・起票・ラベル・印付けの順序は ``issue_close`` の ``finish`` が持つ。
``finish`` は main の更新前の写しから動くため、skill のファイルは読まず、定型文もここに持つ。
引き継ぎの条件の正本は ``docs/cli-guides/issue-close.md``。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from .errors import HarnessError
from .scripts.maintainer_sweep.checklist import parse_checklist
from .scripts.maintainer_sweep.collect import find_followup_parent
from .scripts.maintainer_sweep.sections import (
    CHECKLIST_HEADINGS,
    TIMING_HEADINGS,
    find_sections,
    split_lines,
)
from .scripts.maintainer_sweep.timing import is_standard_line

# output-language.md § 5 の英語と日本語の見出し
_CRITERIA_HEADINGS = ("Completion criteria", "完了条件")
_CHECKS_HEADINGS = ("Post-workflow checks", "ワークフロー完了後の確認項目")
_TIMING_HEADINGS = ("When it can be checked", "確認できる時期")

_FOLLOW_UP_MARKER_RE = re.compile(r"<!-- kaji-follow-up-issue: ([0-9]+) -->")
_HEADING_RE = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*")
_FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_CHECKBOX_RE = re.compile(r"\s*[-*+][ \t]+\[([ xX])\](?:\s(.*))?")
# 段落の続き（折り返し）にならず、前の項目を終わらせる行
_NOT_LAZY_RE = re.compile(
    r"[-*+](?:[ \t]|$)|[0-9]{1,9}[.)][ \t]|>|<!--|([-*_])(?:[ \t]*\1){2,}[ \t]*$"
)
_DOC_RE = re.compile(r"(?<![\w./-])docs/[\w./-]*\.md(?![\w-])", re.ASCII)

_DEFAULT_DOC = "docs/dev/workflow_completion_criteria.md"


class FollowUpError(HarnessError):
    """親の本文を読み取れない、または follow-up の本文を作れない。

    Attributes:
        fix: 親の本文の直し方。
    """

    def __init__(self, reason: str, *, fix: str) -> None:
        self.fix = fix
        super().__init__(reason)


# ============================================================
# 印
# ============================================================


def follow_up_marker(follow_up_id: str) -> str:
    """親の本文に加える印の行を返す。"""
    return f"<!-- kaji-follow-up-issue: {follow_up_id} -->"


def follow_up_ids(body: str) -> list[str]:
    """親の本文の印が指す ID を、出てくる順に返す。

    行全体が印だけの行を数える。行末の CR は 1 つだけ除き、途中に CR がある行は数えない。
    """
    matches = (_FOLLOW_UP_MARKER_RE.fullmatch(line) for line in split_lines(body))
    return [match.group(1) for match in matches if match is not None]


def count_parent_markers(body: str, parent_id: str) -> int:
    """follow-up の本文で、``parent_id`` を指す印だけの行を数える。"""
    return split_lines(body).count(_parent_marker(parent_id))


def _parent_marker(parent_id: str) -> str:
    return f"<!-- kaji-follow-up-parent: #{parent_id} -->"


# ============================================================
# 親の本文の読み取り
# ============================================================


@dataclass(frozen=True)
class Checks:
    """親の本文から読み取った、引き継ぐ内容。

    Attributes:
        items: チェックのない項目の塊。``- [ ] `` で始まり、続きの行と、下にある項目を含む。
        texts: ``items`` に含まれる項目を 1 つずつ、``- [ ] `` の後ろの文字列で並べたもの。
        timing: 「確認できる時期」の ``- `` で始まる行。
        other_headings: 項目があった小見出しのうち、対応表にないもの。
        doc_refs: 完了条件の節に出てくる ``docs/`` 以下の Markdown。
    """

    items: tuple[str, ...] = ()
    texts: tuple[str, ...] = ()
    timing: tuple[str, ...] = ()
    other_headings: tuple[str, ...] = ()
    doc_refs: tuple[str, ...] = ()


@dataclass
class _Item:
    """読み取り中の項目。

    ``lines`` は、``depth`` だけ字下げした出力の行。写す項目の下にある項目は、同じ列に加える。
    """

    indent: int
    unchecked: bool
    depth: int
    lines: list[str] = field(default_factory=list)

    def add(self, line: str) -> None:
        """続きの行を、項目を動かした分だけ字下げを詰めて加える。"""
        self.lines.append(line[min(self.indent - self.depth, _indent(line)) :].rstrip())


def read_checks(body: str) -> Checks:
    """親の本文から、引き継ぐ項目と時期を読む。

    「## 完了条件」の小見出しの下に残る ``- [ ]`` は、小見出しの名前によらず引き継ぐ。
    ``final-check`` が通常の完了条件をすべて ``[x]`` にした後に残るものだからである。

    Args:
        body: 親 Issue の本文。

    Returns:
        引き継ぐ内容。項目がなければ ``items`` が空になる。

    Raises:
        FollowUpError: 項目か時期かを決められない、または見出しを認識できないのに項目が残っている。
    """
    reader = _Reader()
    for line, kind in _classify(split_lines(body)):
        reader.read(line, kind)
    return reader.finish()


_LineKind = Literal["fence", "code", "heading", "text"]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _expand(line: str) -> str:
    """行頭のタブを空白にそろえる。"""
    text = line.lstrip(" \t")
    return line[: len(line) - len(text)].expandtabs(4) + text


def _classify(lines: Sequence[str]) -> Iterator[tuple[str, _LineKind]]:
    """各行に、開きフェンス・コード・見出し・本文の区別を付ける。

    項目の中のフェンスは、その項目の中身の位置から数える。閉じていなくても、項目が終われば終わる。
    """
    fence = ""
    owner: int | None = None  # フェンスを含む項目の字下げ
    items: list[int] = []  # 開いている項目の字下げ
    for raw in lines:
        line = _expand(raw)
        indent = _indent(line)
        if fence:
            closing = _FENCE_RE.fullmatch(line.lstrip(" "))
            if closing and closing.group(1).startswith(fence) and not closing.group(2).strip():
                fence = ""
                if owner is not None and indent <= owner:  # 項目の中で閉じる位置にそろえる
                    raw = " " * (owner + 2) + line.lstrip(" ")
                yield raw, "code"
                continue
            if owner is None or not line.strip() or indent > owner:
                yield raw, "code"
                continue
            fence = ""
        while items and line.strip() and indent <= items[-1]:
            items.pop()
        opening = _FENCE_RE.fullmatch(line[min(items[-1] + 2 if items else 0, indent) :])
        # バッククォートの後ろにもバッククォートがある行は、開きフェンスではなく inline code
        if opening and not (opening.group(1)[0] == "`" and "`" in opening.group(2)):
            fence = opening.group(1)
            owner = items[-1] if items else None
            yield line, "fence"
        elif _HEADING_RE.fullmatch(line):
            items.clear()
            yield line, "heading"
        else:
            if _CHECKBOX_RE.fullmatch(line):
                items.append(indent)
            yield line, "text"


class _Reader:
    """本文を 1 行ずつ読み、完了条件の小見出しの下の項目と時期を集める。"""

    def __init__(self) -> None:
        self.found_criteria = False
        self.in_criteria = False
        self.in_timing = False
        self.section: str | None = None  # 項目を集めている小見出し
        self.checks_headings = 0
        self.timing_headings = 0
        self.unchecked_anywhere: list[str] = []
        self.unchecked_in_timing: list[str] = []
        self.timing: list[str] = []
        self.other_headings: list[str] = []
        self.doc_refs: list[str] = []
        self.items: list[list[str]] = []
        self.texts: list[str] = []
        self.open: list[_Item] = []
        self.in_paragraph = False

    def read(self, line: str, kind: _LineKind) -> None:
        """1 行を読む。"""
        if kind == "heading":
            self._heading(line)
            return
        if self.in_criteria:
            self.doc_refs.extend(_DOC_RE.findall(line))
        box = _CHECKBOX_RE.fullmatch(line) if kind == "text" else None
        unchecked = box is not None and box.group(1) == " "
        if unchecked:
            self.unchecked_anywhere.append(line.strip())
        if self.in_timing:
            if unchecked:
                self.unchecked_in_timing.append(line.strip())
            elif kind == "text" and line.startswith("- "):
                self.timing.append(line.rstrip())
        elif self.section is not None:
            if box is not None:
                self._item(line, unchecked=unchecked, text=(box.group(2) or "").strip())
            else:
                self._continuation(line, kind)

    def _heading(self, line: str) -> None:
        match = _HEADING_RE.fullmatch(line)
        assert match is not None
        level, title = len(match.group(1)), match.group(2)
        self.open.clear()
        self.in_timing = False
        if level <= 2:
            self.in_criteria = level == 2 and title in _CRITERIA_HEADINGS
            self.found_criteria = self.found_criteria or self.in_criteria
            self.section = None
            return
        if not self.in_criteria:
            return
        if title in _TIMING_HEADINGS:
            self.timing_headings += 1
            self.in_timing = True
            return
        if title in _CHECKS_HEADINGS:
            self.checks_headings += 1
        if level == 3 or self.section is None or title in _CHECKS_HEADINGS:
            self.section = title

    def _item(self, line: str, *, unchecked: bool, text: str) -> None:
        indent = _indent(line)
        self._close_items(indent)
        parent = self.open[-1] if self.open else None
        outer = next((item for item in reversed(self.open) if item.unchecked), None)
        if outer is None:
            depth = 0
        elif outer is parent:
            depth = outer.depth + indent - outer.indent
        else:  # 写さない項目の下にある項目は、字下げを詰める
            depth = outer.depth + 2
        item = _Item(indent, unchecked, depth)
        self.open.append(item)
        self.in_paragraph = True
        if not unchecked:
            return
        if outer is None:
            self.items.append(item.lines)
        else:
            item.lines = outer.lines
        item.lines.append(f"{' ' * depth}- [ ] {text}".rstrip())
        self.texts.append(text)
        assert self.section is not None
        if self.section not in (*_CHECKS_HEADINGS, *self.other_headings):
            self.other_headings.append(self.section)

    def _continuation(self, line: str, kind: _LineKind) -> None:
        if kind != "code" and line.strip():
            lazy = kind == "text" and self.in_paragraph and not _NOT_LAZY_RE.match(line.lstrip())
            if not lazy:
                self._close_items(_indent(line))
        self.in_paragraph = kind == "text" and bool(line.strip())
        if self.open:
            self.open[-1].add(line)

    def _close_items(self, indent: int) -> None:
        while self.open and self.open[-1].indent >= indent:
            self.open.pop()

    def finish(self) -> Checks:
        """読み取った内容を、正本の表の順に判定する。"""
        if not self.found_criteria:
            if self.unchecked_anywhere:
                raise FollowUpError(
                    f"the parent Issue body has no {_names(_CRITERIA_HEADINGS, '## ')} heading, but "
                    f"unchecked items are left: {'; '.join(self.unchecked_anywhere)}",
                    fix=(
                        f"Rename the heading of the completion criteria to one of these names, and "
                        f"put the checks to transfer below {_names(_CHECKS_HEADINGS, '### ')} in it "
                        "(or check the items that are done)"
                    ),
                )
            return Checks()
        for names, count in (
            (_CHECKS_HEADINGS, self.checks_headings),
            (_TIMING_HEADINGS, self.timing_headings),
        ):
            if count > 1:
                raise FollowUpError(
                    f"the completion criteria of the parent Issue have {count} headings that mean "
                    f"{_names(names)}",
                    fix="Merge them into one heading in the parent Issue body",
                )
        if self.unchecked_in_timing:
            raise FollowUpError(
                f"unchecked items are left below the heading {_names(_TIMING_HEADINGS)}: "
                + "; ".join(self.unchecked_in_timing),
                fix=(
                    "In the parent Issue body, move the checks above that heading, and write the "
                    "timing as `- ` lines without a checkbox"
                ),
            )
        return Checks(
            items=tuple("\n".join(lines).rstrip() for lines in self.items),
            texts=tuple(self.texts),
            timing=tuple(self.timing),
            other_headings=tuple(self.other_headings),
            doc_refs=tuple(dict.fromkeys(self.doc_refs)),
        )


def _names(names: Sequence[str], prefix: str = "") -> str:
    return " / ".join(f"`{prefix}{name}`" for name in names)


# ============================================================
# follow-up の題名と本文
# ============================================================


@dataclass(frozen=True)
class _Texts:
    """1 つの言語の見出しと定型文。見出しは output-language.md § 5 の表のとおり。"""

    parent: str
    items: str
    timing: str
    docs: str
    evidence: str
    close: str
    no_timing_note: str


_EN = _Texts(
    parent="Parent Issue",
    items="Unchecked items",
    timing="When it can be checked",
    docs="Reference docs",
    evidence="""\
## Where to record evidence

- Record the date and time, target environment, operation or command, and observed result of each check as a comment on this Issue
- When a comment on the parent Issue or a PR is used as evidence, name the reference in the comment
- Change an item to `[x]` only when all of its evidence is in place""",
    close="""\
## Completion and close policy

- The workflow does not close this Issue automatically
- The maintainer reviews the evidence for every item and closes the Issue after all items are `[x]`
  (including a close by `/kaji-maintainer-sweep` after the maintainer approves its plan)
- Keep the Issue open while even one item is unchecked, failed, or undecidable""",
    no_timing_note="Decide from the unchecked items",
)

_JA = _Texts(
    parent="親 Issue",
    items="未完了の確認項目",
    timing="確認できる時期",
    docs="参照 docs",
    evidence="""\
## 証跡の記録先

- 各確認の日時、対象環境、操作またはコマンド、観測結果をこの Issue のコメントに記録する
- 親 Issue や PR のコメントを証跡に使う場合は、その参照先をコメントに明記する
- 証跡がすべてそろった項目だけを `[x]` にする""",
    close="""\
## 完了と close 方針

- workflow はこの Issue を自動で close しない
- 保守者がすべての項目の証跡を確認し、全項目が `[x]` になった後に Issue を close する
  （保守者が計画を承認した後の `/kaji-maintainer-sweep` による close を含む）
- 未確認、失敗、または判断できない項目が 1 つでもある間は、Issue を open のままにする""",
    no_timing_note="未完了の確認項目から判断する",
)


def follow_up_title(parent_id: str, parent_title: str) -> str:
    """follow-up の題名を返す。検索と再利用の条件にも使う。"""
    return f"[follow-up] {parent_title} (#{parent_id})"


def build_follow_up_body(
    checks: Checks,
    *,
    parent_id: str,
    parent_title: str,
    language: str,
    doc_exists: Callable[[str], bool],
) -> str:
    """follow-up の本文を作り、読み手が同じ内容を読めることを確かめる。

    Args:
        checks: 親から読み取った内容。``items`` は空でない。
        parent_id: 親 Issue の ID。
        parent_title: 親 Issue の題名。
        language: ``[output] language``。``ja`` 以外は英語で書く。
        doc_exists: repository 相対の path のファイルがあるか。

    Returns:
        本文。

    Raises:
        FollowUpError: ``/kaji-maintainer-sweep`` の読み取りが、元の項目か時期と一致しない。
    """
    texts = _JA if language.split("-")[0].lower() == "ja" else _EN
    timing = _timing_lines(checks.timing, parent_id, texts)
    sections = [
        _parent_marker(parent_id),
        f"## {texts.parent}\n\n- #{parent_id} {parent_title}",
        f"## {texts.items}\n\n" + "\n".join(checks.items),
        f"## {texts.timing}\n\n" + "\n".join(timing),
        f"## {texts.docs}\n\n" + "\n".join(_doc_lines(checks.doc_refs, doc_exists)),
        texts.evidence,
        texts.close,
    ]
    body = "\n\n".join(sections) + "\n"
    _require_readable(body, checks, timing, parent_id)
    return body


def _timing_lines(lines: Sequence[str], parent_id: str, texts: _Texts) -> list[str]:
    """時期の行を写す。待つ条件が分からない親を、機械が「時期が来た」と判定する形にはしない。"""
    if not lines:
        return [
            f"- その他: 親 Issue #{parent_id} に確認できる時期の記載がない。{texts.no_timing_note}"
        ]
    return [
        line
        if is_standard_line(line)
        else f"- その他: 親の記載「{line.removeprefix('- ').strip()}」は標準の書き方ではない"
        for line in lines
    ]


def _doc_lines(refs: Sequence[str], doc_exists: Callable[[str], bool]) -> list[str]:
    found = [ref for ref in refs if ".." not in PurePosixPath(ref).parts and doc_exists(ref)]
    return [f"- `{ref}`" for ref in found or [_DEFAULT_DOC]]


def _require_readable(body: str, checks: Checks, timing: list[str], parent_id: str) -> None:
    checklist = parse_checklist(body)
    if (
        find_followup_parent(body) == int(parent_id)
        and count_parent_markers(body, parent_id) == 1
        and [(item.checked, item.text) for item in checklist.items]
        == [(False, text) for text in checks.texts]
        and _section_texts(body, CHECKLIST_HEADINGS) == ["\n".join(checks.items)]
        and _section_texts(body, TIMING_HEADINGS) == ["\n".join(timing)]
        and all(is_standard_line(line) for line in timing)
    ):
        return
    raise FollowUpError(
        "the follow-up body made from the parent Issue cannot be read back by "
        "/kaji-maintainer-sweep (the parent, the items, or the timing would differ)",
        fix=(
            "In the parent Issue body, remove headings and checkboxes from the code blocks and "
            "the continuation lines of the unchecked items"
        ),
    )


def _section_texts(body: str, headings: tuple[str, ...]) -> list[str]:
    lines = split_lines(body)
    return ["\n".join(lines[first:end]).strip() for first, end in find_sections(lines, headings)]

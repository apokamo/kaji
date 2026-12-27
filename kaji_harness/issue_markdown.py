"""Issue 本文の Markdown の行の区別と、完了条件の節の範囲。

完了後の確認項目の引き継ぎ（``close_follow_up``）と、完了条件の照合・更新（``completion_criteria``）が、
同じ範囲を読むために共有する（Issue #800）。片方だけが条件とみなす項目があると、満たした条件が
follow-up に引き継がれる。
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Literal

# output-language.md § 5 の英語と日本語の見出し
CRITERIA_TITLES = ("Completion criteria", "完了条件")
CHECKS_TITLES = ("Post-workflow checks", "ワークフロー完了後の確認項目")
TIMING_TITLES = ("When it can be checked", "確認できる時期")

CHECKBOX_RE = re.compile(r"\s*[-*+][ \t]+\[([ xX])\](?:\s(.*))?")
# Markdown の空白。引数のない strip() は全角空白なども除くので、行の区別には使わない
BLANKS = " \t"

_HEADING_RE = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*")
_FENCE_RE = re.compile(r"(`{3,}(?!.*`)|~{3,})(.*)")  # 後ろに ` がある ``` は inline code
_THEMATIC_RE = re.compile(r"([-*_])(?:[ \t]*\1){2,}[ \t]*")
_UNDERLINE_RE = re.compile(r"-+|=+")
_LIST_RE = re.compile(r"(?:[-*+]|([0-9]{1,9})[.)])(?: +|$)")
_LINE_END_RE = re.compile(r"(\r\n?|\n)")

# block は、開きフェンスと、リスト項目の中の見出し。code は、コード（字下げを含む）と HTML コメントの中。
# doubtful は、コードかどうかが疑わしい項目
LineKind = Literal["block", "code", "doubtful", "heading", "text"]


def split_body(body: str) -> list[tuple[str, str]]:
    """本文を、行と、その行を終える改行（最後の行では空文字）の組に分ける。つなげると元に戻る。"""
    parts = [*_LINE_END_RE.split(body), ""]
    return list(zip(parts[::2], parts[1::2], strict=True))


def indent_of(line: str) -> int:
    """行頭の空白の数を返す。"""
    return len(line) - len(line.lstrip(" "))


def _expand(line: str) -> str:
    """行頭のタブを空白にそろえる。"""
    text = line.lstrip(BLANKS)
    return line[: len(line) - len(text)].expandtabs(4) + text


def _closes(line: str, fence: str) -> bool:
    text = line.strip(BLANKS)
    return text.startswith(fence) and not text.strip(fence[0])


def classify(lines: Sequence[str]) -> Iterator[tuple[str, LineKind]]:
    """各行に、見出し・コード・本文などの区別を付ける。

    節の境界になる見出しと、コードの終わりを取り違えると、後の項目を落とす。このため、リスト項目の範囲を
    CommonMark の規則で追う。リスト項目の中のフェンスは、閉じていなくても、項目が終われば終わる。
    """
    items: list[int] = []  # 開いているリスト項目の、中身が始まる列
    fence = ""
    doubtful = False  # 項目の外にずれた閉じフェンスが、新しいコードの始まりになっている
    in_comment = False
    in_paragraph = False
    in_quote = False  # 段落が引用の中にある
    empty_item = False  # 直前の行が、中身のないリスト項目
    for raw in lines:
        line = _expand(raw)
        text = raw.expandtabs(4)
        indent = indent_of(text)
        blank = not text.strip(BLANKS)
        inside = blank or indent >= (items[-1] if items else 0)
        if fence and inside:
            unchecked = is_unchecked(line)
            yield line, "doubtful" if doubtful and unchecked else "code"
            if indent - (items[-1] if items else 0) < 4 and _closes(text, fence):
                fence = ""
            continue
        if in_comment and inside:
            in_comment = "-->" not in text
            yield line, "code"
            continue
        ended, fence, in_comment = fence, "", False
        if blank:
            if empty_item:
                items.pop()
            in_paragraph = empty_item = False
            yield line, "text"
            continue

        kept = [column for column in items if column <= indent]
        if indent - (kept[-1] if kept else 0) >= 4:  # 段落の続きか、字下げのコード
            items = items if in_paragraph else kept
            empty_item = False
            yield line, "text" if in_paragraph else "code"
            continue
        # 段落に割り込めるのは、中身があり、番号なら 1 から始まるリスト項目だけ
        interrupting = in_paragraph and not in_quote and len(kept) == len(items)
        underline = interrupting and _UNDERLINE_RE.fullmatch(text.strip(BLANKS)) is not None
        rest, column, opened = text[indent:].rstrip(BLANKS), indent, list(kept)
        while (marker := _LIST_RE.match(rest)) and not _THEMATIC_RE.fullmatch(rest):
            if interrupting and (marker.end() == len(rest) or marker.group(1) not in (None, "1")):
                break
            interrupting = False
            width = marker.end()
            bullet = len(marker.group().rstrip())
            if width == len(rest) or width - bullet > 4:  # 中身がないか、字下げのコードで始まる
                width = bullet + 1
            column += width
            opened.append(column)
            rest = rest[width:]
        empty_item = not rest
        opening = _FENCE_RE.fullmatch(rest)
        lazy = in_paragraph and opened == kept
        in_paragraph = False
        kind: LineKind = "text"
        if opening:
            fence, kind = opening.group(1), "block"
            doubtful = bool(ended) and _closes(rest, ended)
        elif _HEADING_RE.fullmatch(rest):
            kind = "block" if opened else "heading"
        elif rest.startswith("<!--"):
            in_comment = "-->" not in rest
        elif rest.startswith(">"):
            in_paragraph = in_quote = True
        elif rest[:1].strip(BLANKS) and not underline and not _THEMATIC_RE.fullmatch(rest):
            in_paragraph = True
            in_quote = in_quote and lazy
            if lazy:
                opened = items
        items = opened
        yield line, kind


def is_unchecked(line: str) -> bool:
    """チェックのない項目の行か。"""
    box = CHECKBOX_RE.fullmatch(line)
    return box is not None and box.group(1) == " "


class CriteriaSections:
    """「## 完了条件」の節の中の位置を、見出しの行から追う。

    Attributes:
        found: 完了条件の見出しがあったか。
        in_criteria: 完了条件の節の中か。
        in_timing: 「確認できる時期」の下か。
        subheading: 今いる小見出し。完了条件の直下では ``None``。
        checks_headings: 完了後の確認項目の見出しの数。
        timing_headings: 「確認できる時期」の見出しの数。
    """

    def __init__(self) -> None:
        self.found = False
        self.in_criteria = False
        self.in_timing = False
        self.subheading: str | None = None
        self.checks_headings = 0
        self.timing_headings = 0

    @property
    def in_checks(self) -> bool:
        """完了後の確認項目の節（その下の「確認できる時期」を含む）の中か。"""
        return self.in_criteria and self.subheading in CHECKS_TITLES

    def enter(self, line: str) -> None:
        """``classify`` が ``heading`` とした行を読み、位置を進める。"""
        match = _HEADING_RE.fullmatch(line)
        assert match is not None
        level, title = len(match.group(1)), match.group(2)
        self.in_timing = False
        if level <= 2:
            self.in_criteria = level == 2 and title in CRITERIA_TITLES
            self.found = self.found or self.in_criteria
            self.subheading = None
            return
        if not self.in_criteria:
            return
        if title in TIMING_TITLES:
            self.timing_headings += 1
            self.in_timing = True
            return
        if title in CHECKS_TITLES:
            self.checks_headings += 1
        if level == 3 or self.subheading is None or title in CHECKS_TITLES:
            self.subheading = title

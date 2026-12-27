"""完了条件の照合と更新のための、Issue 本文の読み取り（Issue #800）。

``review-code`` が照合した条件と、PR を作る前に ``[x]`` にする条件を、同じ範囲にする。どの行が条件かは
``close_follow_up.read_checks`` と同じ規則（``issue_markdown``）で決め、GitHub には触れない。
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass

from kaji_harness.close_follow_up import read_checks
from kaji_harness.issue_markdown import CHECKBOX_RE, CriteriaSections, classify, split_body
from kaji_harness.providers.context import strip_leading_note


@dataclass(frozen=True)
class Criteria:
    """完了後の確認項目を除く完了条件。

    Attributes:
        text: 条件の本文。Issue に書かれたまま。
        digest: ``text`` の SHA-256。チェック欄の状態と改行コードの違いは含めない。
    """

    text: str
    digest: str


@dataclass(frozen=True)
class _Line:
    """本文の 1 行。

    Attributes:
        text: 改行を除いた行。
        end: 行を終える改行。
        is_criterion: 条件の節にあるか。
        box: 更新するチェック欄の、印の位置。
    """

    text: str
    end: str
    is_criterion: bool
    box: int | None

    def marked(self, mark: str) -> str:
        """チェック欄の印を置き換えた行を返す。"""
        if self.box is None:
            return self.text
        return f"{self.text[: self.box]}{mark}{self.text[self.box + 1 :]}"


def read_criteria(body: str) -> Criteria:
    """照合する条件と、後の変更を見つけるための digest を返す。

    完了条件の見出しがなければ、先頭の NOTE を除く本文全体を条件とみなす。

    Args:
        body: Issue の本文。

    Returns:
        条件の本文と digest。

    Raises:
        FollowUpError: close が引き継ぐ項目を読み取れない本文。条件と完了後の項目を区別できない。
    """
    read_checks(body)
    sections = CriteriaSections()
    lines = [line for line in _lines(body, sections) if line.is_criterion]
    if not sections.found:
        lines = [_Line(text, end, True, None) for text, end in split_body(strip_leading_note(body))]
    normalized = "".join(line.marked(" ") + ("\n" if line.end else "") for line in lines)
    return Criteria(
        text="".join(line.text + line.end for line in lines),
        digest=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
    )


def check_criteria(body: str) -> str:
    """条件のチェック欄を ``[x]`` にした本文を返す。ほかの文字は変えない。"""
    return "".join(
        (line.marked("x") if line.box is not None and line.text[line.box] == " " else line.text)
        + line.end
        for line in _lines(body, CriteriaSections())
    )


def _lines(body: str, sections: CriteriaSections) -> Iterator[_Line]:
    """本文の行に、条件かどうかの区別を付ける。``sections`` は読んだ所まで進む。"""
    pairs = split_body(body)
    kinds = classify([text for text, _ in pairs])
    for (text, end), (line, kind) in zip(pairs, kinds, strict=True):
        if kind == "heading":
            sections.enter(line)
        is_criterion = sections.in_criteria and not sections.in_checks
        # 「## 完了条件」の行そのものは、言語で変わるので条件に含めない
        if kind == "heading" and sections.subheading is None and not sections.in_timing:
            is_criterion = False
        box = None
        if is_criterion and not sections.in_timing and kind == "text":
            match = CHECKBOX_RE.fullmatch(text)
            box = match.start(1) if match else None
        yield _Line(text, end, is_criterion, box)

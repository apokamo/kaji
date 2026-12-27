"""IssueContext 構築ヘルパ。

provider 共通の純粋関数群。Phase 3 では `branch_name` / `worktree_dir` /
`design_path` の生成規約を本 module に集約する（`design_path` の directory は
``[paths].design_dir`` で設定可能、Issue #397）（phase3-design.md § slug
の供給ルール, L348-364）。worktree / branch は既存規約に準拠し、Phase 3
時点で slug は同梱しない（オープン論点として持ち越し）。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..design_dir import LEGACY_DESIGN_DIR, validate_design_dir
from ._mappings import LABEL_TO_PREFIX

# slug の文字制約（phase3-design.md L356）
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")

# Phase 3-d preflight: branch_prefix は kaji の type label / branch 命名規約の
# 一部であり、自由入力にすると path / branch policy を provider 外へ漏らす。
# 既知 prefix 値（_mappings.LABEL_TO_PREFIX の values）に限定する。
_ALLOWED_BRANCH_PREFIXES: frozenset[str] = frozenset(LABEL_TO_PREFIX.values())

# Accepted PR notations (Issue #713) and the metadata lines of the kaji NOTE.
_PR_NUMBER_RE = re.compile(r"(?:gh:|#|https://github\.com/[^/\s]+/[^/\s]+/pull/)?([1-9][0-9]*)")
_NOTE_HEADER = "> [!NOTE]"
_NOTE_FIELD_RE = re.compile(r">[ \t]*\*\*(Worktree|Branch|Design|PR)\*\*:")


def validate_slug(slug: str) -> None:
    """slug 文法を検証する。違反は ``ValueError``。

    文字列全体の一致（``fullmatch``）を要求し、末尾改行・制御文字・空白を拒否する。
    """
    if not _SLUG_RE.fullmatch(slug):
        raise ValueError(
            f"invalid slug {slug!r}: must match ^[a-z0-9][a-z0-9-]{{0,39}}$ "
            f"(lowercase alphanumeric, hyphen-separated, leading char alnum, "
            f"max 40 chars)"
        )


def validate_branch_prefix(prefix: str) -> None:
    """``branch_prefix`` が既知の type prefix のいずれかであることを検証する。

    違反は ``ValueError``。Phase 3-d preflight で導入（phase3d-preflight-design
    § 3 legacy frontmatter / validation 方針）。
    """
    if prefix not in _ALLOWED_BRANCH_PREFIXES:
        allowed = ", ".join(sorted(_ALLOWED_BRANCH_PREFIXES))
        raise ValueError(f"invalid branch_prefix {prefix!r}: must be one of {{{allowed}}}")


def derive_slug_from_title(title: str) -> str:
    """GitHub Issue title から slug を導出する。

    手順（phase3-design.md L362）:
    1. lowercase 化
    2. 英数字以外を ``-`` に置換
    3. 連続 hyphen を圧縮
    4. 先頭末尾 hyphen 除去
    5. 40 文字に切り詰め

    空 title 等で結果が空になる場合は ``"untitled"`` を返す。
    """
    s = title.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s)
    s = s.strip("-")
    s = s[:40]
    s = s.rstrip("-")
    return s or "untitled"


def build_branch_name(branch_prefix: str, issue_id: str) -> str:
    """``<prefix>/<issue_id>`` 形式の branch 名を返す。

    `.claude/skills/kaji-issue-start/SKILL.md:48` の規約に準拠。
    """
    return f"{branch_prefix}/{issue_id}"


def build_worktree_dir(
    branch_prefix: str,
    issue_id: str,
    repo_root: Path,
    worktree_prefix: str = "",
) -> str:
    """worktree 絶対パス文字列を返す。

    規約: ``<repo_parent>/<worktree_prefix>-<prefix>-<issue_id>``
    （`.claude/skills/kaji-issue-start/SKILL.md:33`）。Phase 3 では slug 同梱しない。

    Args:
        branch_prefix: type label 由来の branch prefix（``feat`` / ``fix`` 等）。
        issue_id: 正規化済み Issue ID。
        repo_root: repo のルート。worktree は ``repo_root.parent`` 直下に作る。
        worktree_prefix: worktree dir 名の先頭 segment。空文字（無設定）の場合は
            後方互換で ``"kaji"`` にフォールバックする。consumer ごとに
            ``[paths].worktree_prefix`` で上書きできる（Issue #215）。
    """
    return str(repo_root.parent / f"{worktree_prefix or 'kaji'}-{branch_prefix}-{issue_id}")


def build_design_path(issue_id: str, slug: str, design_dir: str = "") -> str:
    """設計書の relative path を返す。

    規約: ``<design_dir>/issue-<issue_id>-<slug>.md``。

    Args:
        issue_id: 正規化済み Issue ID。
        slug: sanitized slug。``validate_slug`` で検証する。
        design_dir: ``[paths].design_dir`` config 由来。空文字（無設定）の場合は
            legacy default（``LEGACY_DESIGN_DIR``）にフォールバックする。非空なら
            ``validate_design_dir`` で再検証する（Issue #397）。

    Raises:
        ValueError: slug または design_dir が不正。
    """
    validate_slug(slug)
    if design_dir:
        validate_design_dir(design_dir)
    return f"{design_dir or LEGACY_DESIGN_DIR}/issue-{issue_id}-{slug}.md"


def format_issue_ref(issue_id: str) -> str:
    """``#153`` 形式の人間可読参照を返す。

    数値のみ（GitHub Issue 番号）→ ``#153``。
    それ以外 → そのまま返す。

    Issue #285 で ``kaji_harness.state._format_issue_ref`` を統合し、本実装を正本に
    した（重複していた 2 実装のロジックは一致していた）。`state` / `commands` は
    本関数を呼ぶ。
    """
    return f"#{issue_id}" if issue_id.isdigit() else issue_id


def build_worktree_note_body(current_body: str, *, worktree: str, branch: str) -> str:
    """Compose a deterministic worktree metadata note above an Issue body.

    Args:
        current_body: The current Issue body.
        worktree: Worktree directory basename, such as ``kaji-fix-200``.
        branch: Branch name, such as ``fix/200``.

    Returns:
        A NOTE block separated from the normalized body by exactly one blank
        line. An empty body produces only the NOTE block with one trailing
        newline.
    """
    note = f"> [!NOTE]\n> **Worktree**: `../{worktree}`\n> **Branch**: `{branch}`"
    body = current_body.lstrip("\n")
    if not body:
        return note + "\n"
    return f"{note}\n\n{body}"


@dataclass(frozen=True)
class NoteUpdate:
    """Issue body with one NOTE line set, and what changed.

    Attributes:
        body: The new Issue body.
        result: ``added``, ``updated`` or ``unchanged``.
    """

    body: str
    result: Literal["added", "updated", "unchanged"]


def parse_pr_number(raw: str) -> str:
    """Return the PR number of a PR reference.

    Args:
        raw: ``715``, ``gh:715``, ``#715`` or a GitHub pull request URL.

    Returns:
        The number as ASCII digits, such as ``715``.

    Raises:
        ValueError: ``raw`` is not one of the accepted notations.
    """
    match = _PR_NUMBER_RE.fullmatch(raw)
    if match is None:
        raise ValueError(
            f"invalid PR {raw!r}: expected '<number>', 'gh:<number>', '#<number>' "
            "or 'https://github.com/<owner>/<repo>/pull/<number>'"
        )
    return match.group(1)


def set_pr_note_line(current_body: str, pr_number: str) -> NoteUpdate:
    """Set the PR line of the kaji NOTE at the top of an Issue body.

    Only the PR line changes; every other character stays, including blank lines and line
    endings. Lines are separated by ``\\n`` only (``str.splitlines`` also splits at U+2028 and
    others), and a ``\\r`` before it is part of the line ending. The rest of the body is not
    searched, because an attached design document can contain the same lines.

    Args:
        current_body: The current Issue body.
        pr_number: PR number from ``parse_pr_number``.

    Returns:
        The new body and what changed. Without a kaji NOTE, a NOTE with only the PR line is
        put above the body.

    Raises:
        ValueError: The NOTE has more than one PR line, so the right one is unknown.
    """
    return _set_note_line(
        current_body,
        "PR",
        f"> **PR**: gh:{pr_number}",
        is_current=lambda line: _pr_number_of_note_line(line) == pr_number,
    )


def set_design_note_line(current_body: str, paths: Sequence[str]) -> str:
    """Set the design document line of the kaji NOTE at the top of an Issue body (Issue #800).

    Like :func:`set_pr_note_line`, only this line changes.

    Args:
        current_body: The current Issue body.
        paths: Repository-relative paths of the design documents, in the order to write.

    Returns:
        The new body, equal to ``current_body`` when the line is already the same.

    Raises:
        ValueError: The NOTE has more than one Design line.
    """
    design_line = "> **Design**: " + ", ".join(f"`{path}`" for path in paths)
    return _set_note_line(
        current_body,
        "Design",
        design_line,
        is_current=lambda line: line.removesuffix("\r") == design_line,
    ).body


def strip_leading_note(body: str) -> str:
    """Return the body without the NOTE at its top (unchanged without a NOTE)."""
    lines = body.split("\n")
    start, end = _leading_note_range(lines)
    return "\n".join(lines[end:]) if end > start else body


def _set_note_line(
    current_body: str, name: str, new_line: str, *, is_current: Callable[[str], bool]
) -> NoteUpdate:
    """Set one metadata line of the kaji NOTE, below the Branch line when it is new."""
    lines = current_body.split("\n")
    start, end = _leading_note_range(lines)
    fields = _note_fields(lines, start, end)

    if not any(fields.values()):
        first_line, separator, _ = current_body.partition("\n")
        newline = "\r\n" if separator and first_line.endswith("\r") else "\n"
        note = f"{_NOTE_HEADER}{newline}{new_line}{newline}"
        body = f"{note}{newline}{current_body}" if current_body else note
        return NoteUpdate(body, "added")

    if len(fields[name]) > 1:
        raise ValueError(f"the NOTE of the Issue body has {len(fields[name])} {name} lines")

    if fields[name]:
        index = fields[name][0]
        if is_current(lines[index]):
            return NoteUpdate(current_body, "unchanged")
        lines[index] = new_line + ("\r" if lines[index].endswith("\r") else "")
        return NoteUpdate("\n".join(lines), "updated")

    previous = fields["Branch"][0] if fields["Branch"] else end - 1
    if previous < len(lines) - 1:
        lines.insert(previous + 1, new_line + ("\r" if lines[previous].endswith("\r") else ""))
    else:
        # The body ends without a line break: end the last line like the one before it.
        if lines[previous - 1].endswith("\r"):
            lines[previous] += "\r"
        lines.append(new_line)
    return NoteUpdate("\n".join(lines), "added")


def _note_fields(lines: list[str], start: int, end: int) -> dict[str, list[int]]:
    """Return the line numbers of each metadata line in the NOTE range."""
    fields: dict[str, list[int]] = {"Worktree": [], "Branch": [], "Design": [], "PR": []}
    for index in range(start, end):
        match = _NOTE_FIELD_RE.match(lines[index])
        if match is not None:
            fields[match.group(1)].append(index)
    return fields


@dataclass(frozen=True)
class WorktreeNote:
    """The kaji NOTE of an Issue body, as ``kaji issue start`` writes it (Issue #721).

    Attributes:
        worktree: Worktree directory name, such as ``kaji-fix-200``.
        branch: Branch name, such as ``fix/200``.
        pr_number: PR number of the PR line, or ``None`` without a PR line.
    """

    worktree: str
    branch: str
    pr_number: int | None


def read_worktree_note(body: str, issue_id: str) -> WorktreeNote:
    """Read the worktree, the branch and the PR from the NOTE at the top of an Issue body.

    The values decide what is merged and deleted, so anything other than the standard form is
    rejected: another form can point to the worktree or the branch of another Issue.

    Args:
        body: The Issue body.
        issue_id: Normalized ID of the Issue that the NOTE must belong to.

    Returns:
        The values of the NOTE.

    Raises:
        ValueError: A line is missing, repeated, unreadable, or not in the standard form.
    """
    lines = body.split("\n")
    fields = _note_fields(lines, *_leading_note_range(lines))
    found = {name: [lines[index] for index in indexes] for name, indexes in fields.items()}
    for name in ("Worktree", "Branch"):
        if len(found[name]) != 1:
            raise ValueError(
                f"the NOTE of the Issue body has {len(found[name])} {name} lines, expected 1"
            )
    worktree, branch = _note_value(found["Worktree"][0]), _note_value(found["Branch"][0])
    prefix, _, branch_issue = branch.partition("/")
    validate_branch_prefix(prefix)
    if branch_issue != issue_id:
        raise ValueError(f"the NOTE branch {branch!r} is not '<prefix>/{issue_id}'")
    name = worktree.removeprefix("../")
    if name == worktree or "/" in name or not name.endswith(f"-{prefix}-{issue_id}"):
        raise ValueError(
            f"the NOTE worktree {worktree!r} is not '../<worktree_prefix>-{prefix}-{issue_id}'"
        )
    return WorktreeNote(worktree=name, branch=branch, pr_number=_note_pr_number(found["PR"]))


def _note_value(line: str) -> str:
    """Return the value of a NOTE line that is written as one inline code span."""
    value = line.split("**:", 1)[1].strip(" \t\r")
    if len(value) < 3 or not (value.startswith("`") and value.endswith("`")) or "`" in value[1:-1]:
        raise ValueError(f"unreadable NOTE line in the Issue body: {line!r}")
    return value[1:-1]


def _note_pr_number(lines: list[str]) -> int | None:
    if not lines:
        return None
    if len(lines) > 1:
        raise ValueError(f"the NOTE of the Issue body has {len(lines)} PR lines")
    number = _pr_number_of_note_line(lines[0])
    if number is None:
        raise ValueError(f"unreadable PR line in the NOTE of the Issue body: {lines[0]!r}")
    return int(number)


def _leading_note_range(lines: list[str]) -> tuple[int, int]:
    """Return the line range of the NOTE at the top of the body (empty without a NOTE)."""
    start = 0
    while start < len(lines) and not lines[start].strip(" \t\r"):
        start += 1
    if start == len(lines) or lines[start].rstrip(" \t\r") != _NOTE_HEADER:
        return start, start
    end = start + 1
    while end < len(lines) and lines[end].startswith(">"):
        end += 1
    return start, end


def _pr_number_of_note_line(line: str) -> str | None:
    """Return the PR number written in a PR line, or ``None`` when it is unreadable."""
    value = line.split(":", 1)[1].strip(" \t\r")
    if len(value) > 1 and value.startswith("`") and value.endswith("`"):
        value = value[1:-1]
    try:
        return parse_pr_number(value)
    except ValueError:
        return None

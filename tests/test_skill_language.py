"""skill と subagent 定義が英語で書かれていることを検査する（Issue #582）。

- `.claude/skills/` と `.claude/agents/` で仮名を含む行が allowlist の範囲だけであること
- 人が読む成果物を書く skill が `_shared/output-language.md` を参照していること
- `_shared/output-language.md` の見出し対応表が、skill の書く英語の見出しと既存の日本語の見出しを網羅すること
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILLS_DIR = _REPO_ROOT / ".claude" / "skills"
_AGENTS_DIR = _REPO_ROOT / ".claude" / "agents"
_RULES_PATH = _SKILLS_DIR / "_shared" / "output-language.md"
_KANA_RE = re.compile(r"[぀-ヿ]")
_LINK_TARGET_RE = re.compile(r"\]\([^)]*\)")
_CODE_SPAN_RE = re.compile(r"`[^`]*`")

# 訳さない機械照合トークン（`_shared/output-language.md` § 4）と、書き直さない既存の日本語を読む照合。
# 行からこれらを取り除いた後に仮名が残らなければよい。
_ALLOWED_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    # 確認できる時期の 5 書式（docs/dev/workflow_completion_criteria.md § 確認できる時期の書き方）
    re.compile(r"- 日付: [^\s`]+ 以降"),
    re.compile(r"- close: #[^\s`]+ の close の後"),
    re.compile(r"- release: [^\s`]+ の後"),
    re.compile(r"その他:"),
    # kaji-issue-close § 3 の置換文の固定部分
    re.compile(r"親の記載「[^」]*」は標準の書き方ではない"),
    re.compile(r"親 Issue [^\s`]+ に確認できる時期の記載がない"),
    re.compile(r"に確認できる時期の記載がない"),
)

# 仮名を含んでよいファイル（repo root 相対）。
# vendored の show-and-grill が持つ、出力言語の例示（日本語の例ページと UI 文言の表）。
_ALLOWED_FILES: frozenset[str] = frozenset(
    {
        ".claude/skills/show-and-grill/example-ja.html",
        ".claude/skills/show-and-grill/assets/grill.js",
    }
)

# 仮名を含んでよい行（repo root 相対パス, 行の strip 後の部分文字列）。
_ALLOWED_LINES: frozenset[tuple[str, str]] = frozenset(
    {
        # vendored show-and-grill: 利用者の言語の例示
        (".claude/skills/show-and-grill/SKILL.md", "Also accept"),
    }
)

# 成果物（Issue コメント・本文、PR、設計書）を書くことを示す語
_WRITES_ARTIFACT_RE = re.compile(
    r"kaji issue comment|kaji issue create|kaji issue edit|kaji pr create|kaji pr comment"
    r"|gh issue comment|gh issue create|gh issue edit|gh pr create|gh pr comment|gh pr review"
)
# 独自の言語規則を持つ vendored skill と、規則文書そのもの
_REFERENCE_EXEMPT: frozenset[str] = frozenset({"show-and-grill", "_shared"})


def _skill_files() -> list[Path]:
    files = [p for p in _SKILLS_DIR.rglob("*") if p.is_file()]
    files += [p for p in _AGENTS_DIR.rglob("*") if p.is_file()]
    return sorted(files)


def _rel(path: Path) -> str:
    return path.relative_to(_REPO_ROOT).as_posix()


def _strip_allowed(line: str) -> str:
    stripped = _LINK_TARGET_RE.sub("]()", line)
    for pattern in _ALLOWED_TOKEN_PATTERNS:
        stripped = pattern.sub("", stripped)
    return stripped


def _strip_rules_table(line: str) -> str:
    """規則文書では、表の行とコードスパンに日本語（`ja` 列・既存の見出し・トークン）を書いてよい。"""
    if line.lstrip().startswith("|"):
        return ""
    return _CODE_SPAN_RE.sub("", line)


def _unexpected_kana_lines() -> list[str]:
    found: list[str] = []
    for path in _skill_files():
        rel = _rel(path)
        if rel in _ALLOWED_FILES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if not _KANA_RE.search(line):
                continue
            if any(rel == p and s in line for p, s in _ALLOWED_LINES):
                continue
            candidate = _strip_allowed(line)
            if path == _RULES_PATH:
                candidate = _strip_rules_table(candidate)
            if _KANA_RE.search(candidate):
                found.append(f"{rel}:{number}: {line.strip()}")
    return found


@pytest.mark.small
def test_skills_and_agents_have_no_japanese_outside_allowlist() -> None:
    assert _unexpected_kana_lines() == []


@pytest.mark.small
def test_allowlisted_lines_and_files_still_exist() -> None:
    """allowlist は実在する行・ファイルだけを持つ（不要になった例外を残さない）。"""
    for rel in _ALLOWED_FILES:
        assert _KANA_RE.search((_REPO_ROOT / rel).read_text(encoding="utf-8")), rel
    for rel, fragment in _ALLOWED_LINES:
        lines = (_REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        assert any(fragment in line and _KANA_RE.search(line) for line in lines), (rel, fragment)


def _skills_writing_artifacts() -> list[str]:
    names: list[str] = []
    for skill_dir in sorted(p for p in _SKILLS_DIR.iterdir() if p.is_dir()):
        if skill_dir.name in _REFERENCE_EXEMPT:
            continue
        text = "\n".join(
            p.read_text(encoding="utf-8") for p in sorted(skill_dir.rglob("*.md")) if p.is_file()
        )
        if _WRITES_ARTIFACT_RE.search(text) or "draft/design/" in text:
            names.append(skill_dir.name)
    return names


@pytest.mark.small
def test_skills_writing_artifacts_exist() -> None:
    # 検出条件が壊れて空集合で素通りしないことの確認
    assert {"kaji-issue-implement", "kaji-issue-design", "kaji-i-pr", "kaji-issue-close"} <= set(
        _skills_writing_artifacts()
    )


@pytest.mark.small
@pytest.mark.parametrize("skill_name", _skills_writing_artifacts())
def test_skill_writing_artifacts_references_output_language_rules(skill_name: str) -> None:
    skill_md = (_SKILLS_DIR / skill_name / "SKILL.md").read_text(encoding="utf-8")
    assert "_shared/output-language.md" in skill_md


def _heading_table() -> dict[str, set[str]]:
    """§ 5 の対応表を、英語名 → `ja` 列の集合として読む。"""
    text = _RULES_PATH.read_text(encoding="utf-8")
    section = text.split("## 5. Heading table", 1)[1]
    table: dict[str, set[str]] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 2 or not line.lstrip().startswith("|"):
            continue
        english, ja = cells
        if english in {"English", ""} or set(english) <= {"-"}:
            continue
        table.setdefault(english, set()).add(ja)
    return table


@pytest.mark.small
def test_heading_table_rows_are_complete() -> None:
    table = _heading_table()
    assert table
    for english, ja_values in table.items():
        assert not _KANA_RE.search(english), english
        assert all(ja_values), english


@pytest.mark.small
def test_completion_heading_names_match_existing_japanese_headings() -> None:
    """`ja` 列は、書き直さない既存 Issue の見出し（docs の Issue 本文の形式の例）と一致する。"""
    table = _heading_table()
    docs = (_REPO_ROOT / "docs" / "dev" / "workflow_completion_criteria.md").read_text(
        encoding="utf-8"
    )
    pairs = {
        ("Completion criteria", "## "),
        ("Post-workflow checks", "### "),
        ("When it can be checked", "#### "),
    }
    for english, prefix in pairs:
        assert english in table
        assert any(f"\n{prefix}{ja}\n" in docs for ja in table[english]), english


def _template_headings(path: Path) -> set[str]:
    headings: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^#{2,4} (.+?)\s*$", line)
        if match:
            headings.add(match.group(1))
    return headings


@pytest.mark.small
@pytest.mark.parametrize(
    "template",
    [
        "kaji-issue-create/templates/issue-feat.md",
        "kaji-issue-create/templates/issue-bug.md",
        "kaji-issue-create/templates/issue-refactor.md",
        "kaji-issue-create/templates/issue-docs.md",
        "kaji-issue-close/templates/follow-up-issue.md",
    ],
)
def test_template_headings_are_in_heading_table(template: str) -> None:
    """テンプレートが書く見出しは対応表の英語名に載っている（`ja` 列で既存の見出しへ引ける）。"""
    table = _heading_table()
    missing = sorted(
        h
        for h in _template_headings(_SKILLS_DIR / template)
        if not h.startswith("[") and "{" not in h and h not in table
    )
    assert missing == []


@pytest.mark.small
def test_pre_handoff_review_passes_output_language_to_subagent() -> None:
    """Pre-Handoff Review のサブエージェント経路にも設定言語が届く（入力契約の正本は agent 側）。"""
    agent = (_AGENTS_DIR / "kaji-code-reviewer.md").read_text(encoding="utf-8")
    reference = (
        _SKILLS_DIR / "kaji-issue-implement" / "references" / "pre-handoff-review.md"
    ).read_text(encoding="utf-8")
    input_section = agent.split("## Input (received through the prompt)", 1)[1].split("\n## ", 1)[0]
    output_section = agent.split("## Output format", 1)[1].split("\n## ", 1)[0]
    assert "**Output language**" in input_section
    assert "`- Output language: <tag>`" in input_section
    assert "_shared/output-language.md" in output_section
    for kept in ("`## Pre-Handoff Review`", "`- **Route**:`", "`Yes` / `No` / `With fixes`"):
        assert kept in output_section, kept
    # Route A のプロンプトひな形が出力言語を渡し、投稿前に設定言語へ揃える
    assert "   - Output language: <output_language>\n" in reference
    assert "kaji config output-language" in reference
    assert "rewrites the headings, labels, and evidence text into the output" in reference

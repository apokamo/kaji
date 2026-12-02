"""i-dev-final-check Step 7.5-1 の設計書の二重添付チェックを実 ``bash`` / ``grep`` で検証する（Issue #582 M1）。

添付は言語非依存の marker 行 ``<!-- kaji-design-attachment -->`` を見出しの直前に書く。照合は marker と、
翻訳前に添付した既存 Issue の見出し ``## 設計書`` の両方を読み、コードフェンス内の例は数えない
（PR #614 指摘 1）。行頭のインラインコードはフェンスの開始にしない（退行 1）。skill のブロックの本文取得
``kaji issue view [issue_id] --json body -q '.body'`` を fixture の ``cat`` に差し替えて実行する
（subprocess のため large_local）。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks

_SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/i-dev-final-check/SKILL.md"
_FETCH = "kaji issue view [issue_id] --json body -q '.body'"
_MARKER = "<!-- kaji-design-attachment -->"
_NOTE = "> [!NOTE]\n> **Worktree**: `/tmp/wt`\n> **Branch**: `feat/582`\n\n"

pytestmark = [pytest.mark.large, pytest.mark.large_local]


def _check_block() -> str:
    """Step 7.5-1 の二重添付チェックのブロックを 1 つだけ返す。"""
    text = _SKILL.read_text(encoding="utf-8")
    blocks = [b for b in extract_shell_blocks(text) if _MARKER in b and "awk" in b]
    assert len(blocks) == 1, len(blocks)
    assert _FETCH in blocks[0]
    return blocks[0]


def _attached(body: str, tmp_path: Path) -> bool:
    """fixture の本文に対してチェックを実行し、添付済み（skip）なら True を返す。"""
    fixture = tmp_path / "body.md"
    fixture.write_text(body, encoding="utf-8")
    script = _check_block().replace(_FETCH, f"cat '{fixture}'")
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False
    )
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode == 0


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(_NOTE + "## 設計書\n\n<details>\n本文\n</details>\n", id="existing-ja"),
        pytest.param(_NOTE + f"{_MARKER}\n## Design document\n\n本文\n", id="marker-en"),
        pytest.param(_NOTE + f"{_MARKER}\n## 設計書\n\n本文\n", id="marker-ja"),
        pytest.param(
            _NOTE + f"{_MARKER}\r\n## Design document\r\n\r\n本文\r\n", id="marker-en-crlf"
        ),
        pytest.param(
            _NOTE + f"```bash\necho {_MARKER}\n```\n\n{_MARKER}\n## Design document\n",
            id="marker-after-closed-fence",
        ),
        pytest.param(
            _NOTE + f"````markdown\n```\n{_MARKER}\n```\n````\n\n{_MARKER}\n## Design document\n",
            id="marker-after-nested-fence",
        ),
        pytest.param(
            _NOTE + "~~~\n## Summary\n~~~\n\n## 設計書\n\n本文\n",
            id="existing-ja-after-tilde-fence",
        ),
        pytest.param(
            _NOTE + f"```example```\n\n{_MARKER}\n## Design document\n\nAttached design.\n",
            id="marker-after-inline-code-at-line-start",
        ),
        pytest.param(
            _NOTE + "```example``` text\n\n## 設計書\n\n本文\n",
            id="existing-ja-after-inline-code-at-line-start",
        ),
    ],
)
def test_existing_attachment_is_found(body: str, tmp_path: Path) -> None:
    assert _attached(body, tmp_path)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(_NOTE + "## Summary\n\n本文\n", id="no-attachment"),
        pytest.param(_NOTE + "## 設計\n\n本文\n", id="design-prefix-only"),
        pytest.param(_NOTE + "## Design document\n\n本文\n", id="english-heading-without-marker"),
        pytest.param(
            _NOTE + f"## Summary\n\n{_MARKER} is an example\n## Design document\n",
            id="marker-quoted-in-prose",
        ),
        pytest.param(
            _NOTE + f"## Summary\n\n```markdown\n{_MARKER}\n## Design document\n```\n",
            id="marker-in-backtick-fence",
        ),
        pytest.param(
            _NOTE + f"## Summary\n\n  ~~~~\n{_MARKER}\n~~~\n## 設計書\n  ~~~~\n",
            id="marker-and-ja-heading-in-tilde-fence",
        ),
        pytest.param(
            _NOTE + f"## Summary\n\n````\n```\n{_MARKER}\n```\n````\n",
            id="marker-in-nested-fence",
        ),
        pytest.param(
            _NOTE + f"## Summary\n\n```markdown\n{_MARKER}\n## Design document\n",
            id="marker-in-unclosed-fence",
        ),
        pytest.param(
            _NOTE
            + f"## Summary\n\n```example```\n\n```markdown\n{_MARKER}\n## Design document\n```\n",
            id="marker-in-fence-after-inline-code",
        ),
    ],
)
def test_missing_attachment_is_not_found(body: str, tmp_path: Path) -> None:
    assert not _attached(body, tmp_path)

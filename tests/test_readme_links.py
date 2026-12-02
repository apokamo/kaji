"""Regression tests for README.md links rendered on PyPI (Issue #615).

``pyproject.toml`` publishes ``README.md`` as the PyPI long description.
PyPI resolves relative URLs against https://pypi.org/project/kaji/ and does
not serve repository files, so every link in ``README.md`` must be an
absolute URL. Links into this repository use
``https://github.com/apokamo/kaji/blob/main/<path>`` (file),
``https://github.com/apokamo/kaji/tree/main/<path>`` (directory) or
``https://github.com/apokamo/kaji#<anchor>`` (README heading).
"""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

import pytest
from markdown_it import MarkdownIt
from markdown_it.token import Token

REPO_ROOT = Path(__file__).resolve().parent.parent
README_PATH = REPO_ROOT / "README.md"
GITHUB_BASE = "https://github.com/apokamo/kaji/"
GITHUB_BLOB_PREFIX = GITHUB_BASE + "blob/main/"
GITHUB_TREE_PREFIX = GITHUB_BASE + "tree/main/"
ALLOWED_SCHEMES = ("https://", "http://", "mailto:")
LINK_ATTRS = frozenset({"href", "src"})

RepoPathKind = Literal["file", "dir"]


class _HtmlLinkCollector(HTMLParser):
    """HTML 断片から ``href`` / ``src`` 属性の値を集める。

    属性名は HTMLParser が小文字化するため大文字の ``HREF`` も拾う。値の引用符
    （二重・単・なし）は HTMLParser が除去する。コメントは ``handle_comment`` に
    渡るため集めず、``data-href`` は名前が一致しないため集めない。

    Attributes:
        targets: 出現順に集めた属性値。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """開始タグの ``href`` / ``src`` 属性値を記録する。"""
        for name, value in attrs:
            if name in LINK_ATTRS and value is not None:
                self.targets.append(value)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """自己終了タグ（``<img ... />``）も開始タグと同じく扱う。"""
        self.handle_starttag(tag, attrs)


def _extract_html_targets(html: str) -> list[str]:
    """HTML 断片に含まれる ``href`` / ``src`` 属性値を返す。"""
    collector = _HtmlLinkCollector()
    collector.feed(html)
    collector.close()
    return collector.targets


def _token_line(token: Token, fallback: int) -> int:
    """token の開始行（1-based）を返す。map が無ければ fallback を返す。"""
    if token.map is None:
        return fallback
    return token.map[0] + 1


def extract_link_targets(markdown: str) -> list[tuple[int, str]]:
    """Markdown からリンク先を抽出する。

    Markdown の link href、画像の src、HTML 要素の ``href`` / ``src`` 属性を
    対象とし、fenced code block と inline code 内の記述は対象外とする。

    Args:
        markdown: Markdown 文書の本文。

    Returns:
        ``(リンクを含むブロックの開始行 1-based, リンク先)`` の一覧（出現順）。
        markdown-it がリンク先を正規化するため、非 ASCII 文字は
        percent-encode された形で返る。
    """
    parser = MarkdownIt("commonmark")
    targets: list[tuple[int, str]] = []
    for block in parser.parse(markdown):
        line = _token_line(block, 1)
        if block.type == "html_block":
            targets.extend((line, target) for target in _extract_html_targets(block.content))
            continue
        if block.type != "inline" or block.children is None:
            continue
        for child in block.children:
            if child.type == "link_open":
                targets.append((line, str(child.attrs["href"])))
            elif child.type == "image":
                targets.append((line, str(child.attrs["src"])))
            elif child.type == "html_inline":
                targets.extend((line, target) for target in _extract_html_targets(child.content))
    return targets


def is_allowed_target(target: str) -> bool:
    """リンク先が PyPI でも同じ行き先になる絶対 URL（許可スキーム）かを返す。"""
    return target.startswith(ALLOWED_SCHEMES)


def github_repo_path(target: str) -> tuple[RepoPathKind, str] | None:
    """kaji repo の ``blob/main`` / ``tree/main`` URL から repo 内パスを取り出す。

    Args:
        target: リンク先 URL。

    Returns:
        ``blob/main`` なら ``("file", path)``、``tree/main`` なら ``("dir", path)``。
        ``#`` 以降と ``?`` 以降を除き、percent-encoding を復号したパスを返す。
        それ以外の URL（repo トップの ``#anchor``、他 repo、他 ref）は None。
    """
    kind: RepoPathKind
    if target.startswith(GITHUB_BLOB_PREFIX):
        kind, rest = "file", target[len(GITHUB_BLOB_PREFIX) :]
    elif target.startswith(GITHUB_TREE_PREFIX):
        kind, rest = "dir", target[len(GITHUB_TREE_PREFIX) :]
    else:
        return None
    path = rest.split("#", 1)[0].split("?", 1)[0]
    return kind, unquote(path)


def _format_violations(violations: list[tuple[int, str]]) -> str:
    return "\n".join(f"README.md:{line}: {target}" for line, target in violations)


# --- Small: extract_link_targets ---------------------------------------------


@pytest.mark.small
class TestExtractLinkTargets:
    """extract_link_targets の抽出範囲（見逃し・誤検出の両方）を検証する。"""

    def test_nested_badge_yields_outer_link_and_inner_image(self) -> None:
        markdown = "[![Python](https://img.example/badge.svg)](pyproject.toml)\n"
        assert [t for _, t in extract_link_targets(markdown)] == [
            "pyproject.toml",
            "https://img.example/badge.svg",
        ]

    def test_html_block_href_and_src(self) -> None:
        markdown = (
            '<p align="center">\n'
            '  <a href="docs/x.mp4">demo</a>\n'
            '  <img src="docs/y.png" alt="y">\n'
            "</p>\n"
        )
        assert [t for _, t in extract_link_targets(markdown)] == ["docs/x.mp4", "docs/y.png"]

    def test_html_unquoted_single_quoted_and_uppercase_attributes(self) -> None:
        markdown = (
            "<div>\n"
            "<a href=README.ja.md>ja</a>\n"
            "<img src=docs/assets/demo.mp4>\n"
            "<a href='a.md'>a</a>\n"
            "<a HREF=b.md>b</a>\n"
            "</div>\n"
        )
        assert [t for _, t in extract_link_targets(markdown)] == [
            "README.ja.md",
            "docs/assets/demo.mp4",
            "a.md",
            "b.md",
        ]

    def test_inline_html_in_paragraph(self) -> None:
        markdown = "Text with <a href=inl.md>inline</a> link.\n"
        assert [t for _, t in extract_link_targets(markdown)] == ["inl.md"]

    def test_ignores_data_href_and_html_comment(self) -> None:
        markdown = (
            "<div>\n"
            '<span data-href="docs/x.md">x</span>\n'
            "</div>\n"
            "\n"
            '<!-- <a href="c.md">c</a> -->\n'
            "\n"
            'Para <!-- <a href="d.md"> --> end.\n'
        )
        assert extract_link_targets(markdown) == []

    def test_ignores_fenced_code_and_inline_code(self) -> None:
        markdown = "```markdown\n[x](y.md)\n```\n\nUse `[x](z.md)` here.\n"
        assert extract_link_targets(markdown) == []

    def test_reference_style_link(self) -> None:
        markdown = "See [docs][ref].\n\n[ref]: docs/a.md\n"
        assert [t for _, t in extract_link_targets(markdown)] == ["docs/a.md"]

    def test_line_number_is_block_start_line(self) -> None:
        markdown = "# Title\n\nFirst line\nsecond [x](a.md) line\n\n| A | B |\n|---|---|\n| c | [y](b.md) |\n"
        # 段落は段落の開始行、表のセルは表の開始行（ブロック単位の粒度）
        assert extract_link_targets(markdown) == [(3, "a.md"), (6, "b.md")]

    def test_missed_patterns_are_reported_as_violations(self) -> None:
        fixed_readme = (
            "Language: English | [Japanese](https://github.com/apokamo/kaji/blob/main/README.ja.md)\n"
            "\n"
            "See [Quick start](https://github.com/apokamo/kaji#quick-start).\n"
        )
        regressions = (
            "\n"
            "<div>\n"
            "<a href=README.ja.md>ja</a>\n"
            "<img src=docs/assets/demo.mp4>\n"
            "<a href='a.md'>a</a>\n"
            "<a HREF=b.md>b</a>\n"
            "</div>\n"
            "\n"
            "Text with <a href=inl.md>inline</a> link.\n"
        )
        assert [t for _, t in extract_link_targets(fixed_readme) if not is_allowed_target(t)] == []
        violations = [
            t
            for _, t in extract_link_targets(fixed_readme + regressions)
            if not is_allowed_target(t)
        ]
        assert violations == ["README.ja.md", "docs/assets/demo.mp4", "a.md", "b.md", "inl.md"]


# --- Small: is_allowed_target / github_repo_path -----------------------------


@pytest.mark.small
class TestIsAllowedTarget:
    """is_allowed_target の許可・拒否を検証する。"""

    @pytest.mark.parametrize("target", ["README.ja.md", "#quick-start", "/docs/a.md", "./a.md"])
    def test_rejects_relative_and_fragment_only(self, target: str) -> None:
        assert not is_allowed_target(target)

    @pytest.mark.parametrize(
        "target",
        ["https://github.com/apokamo/kaji", "http://example.com/", "mailto:someone@example.com"],
    )
    def test_allows_absolute_schemes(self, target: str) -> None:
        assert is_allowed_target(target)


@pytest.mark.small
class TestGithubRepoPath:
    """github_repo_path の URL → repo 内パス変換を検証する。"""

    def test_blob_strips_fragment_and_query(self) -> None:
        target = "https://github.com/apokamo/kaji/blob/main/docs/a.md#x?y"
        assert github_repo_path(target) == ("file", "docs/a.md")

    def test_blob_strips_query(self) -> None:
        target = "https://github.com/apokamo/kaji/blob/main/docs/a.md?plain=1"
        assert github_repo_path(target) == ("file", "docs/a.md")

    def test_tree_directory(self) -> None:
        target = "https://github.com/apokamo/kaji/tree/main/docs/cli-guides/"
        assert github_repo_path(target) == ("dir", "docs/cli-guides/")

    def test_decodes_percent_encoding(self) -> None:
        target = "https://github.com/apokamo/kaji/blob/main/docs/%E3%83%95.md#%E3%83%95"
        assert github_repo_path(target) == ("file", "docs/フ.md")

    @pytest.mark.parametrize(
        "target",
        [
            "https://github.com/apokamo/kaji#quick-start",
            "https://github.com/apokamo/kaji",
            "https://github.com/other/kaji/blob/main/README.md",
            "https://github.com/apokamo/kaji/blob/v0.27.0/README.md",
            "https://pypi.org/project/kaji/",
        ],
    )
    def test_other_urls_return_none(self, target: str) -> None:
        assert github_repo_path(target) is None


# --- Medium: the real README.md ----------------------------------------------


@pytest.fixture(scope="module")
def readme_targets() -> list[tuple[int, str]]:
    return extract_link_targets(README_PATH.read_text(encoding="utf-8"))


@pytest.mark.medium
class TestReadmeLinks:
    """実 README.md のリンクが PyPI でも GitHub でも同じ行き先になることを検証する。"""

    def test_all_links_are_absolute(self, readme_targets: list[tuple[int, str]]) -> None:
        violations = [(line, t) for line, t in readme_targets if not is_allowed_target(t)]
        assert violations == [], (
            "README.md is the PyPI long description; relative and fragment-only links "
            "break there. Use https://github.com/apokamo/kaji/blob/main/<path> (file), "
            ".../tree/main/<path> (directory) or https://github.com/apokamo/kaji#<anchor>:\n"
            + _format_violations(violations)
        )

    def test_repo_links_point_to_existing_paths(
        self, readme_targets: list[tuple[int, str]]
    ) -> None:
        repo_root = REPO_ROOT.resolve()
        violations: list[tuple[int, str]] = []
        for line, target in readme_targets:
            repo_path = github_repo_path(target)
            if repo_path is None:
                continue
            kind, path = repo_path
            resolved = (repo_root / path).resolve()
            inside_repo = resolved.is_relative_to(repo_root)
            exists = resolved.is_file() if kind == "file" else resolved.is_dir()
            if not inside_repo or not exists:
                violations.append((line, target))
        assert violations == [], (
            "README.md links to repository paths that do not exist "
            "(blob/main must be a file, tree/main a directory):\n" + _format_violations(violations)
        )

    def test_has_blob_links(self, readme_targets: list[tuple[int, str]]) -> None:
        blob_links = [t for _, t in readme_targets if t.startswith(GITHUB_BLOB_PREFIX)]
        assert blob_links, "no blob/main links extracted from README.md; the extractor is broken"

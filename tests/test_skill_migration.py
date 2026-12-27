"""Medium tests: Phase 2-B Skill migration static checks.

Verifies that Skill markdown files are fully migrated off `gh` direct calls and
legacy `[issue-number]` placeholders, and that `kaji pr review-comments` is
reachable through the CLI dispatcher.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# `.claude/skills/**/*.md` を再帰走査する。`*/SKILL.md` + `_shared/*.md` の限定列挙だと
# `_shared/design-by-type/` / `_shared/implement-by-type/` / `kaji-issue-create/templates/`
# などのサブディレクトリを取りこぼす（PR review 指摘で `<number>` 残存が見逃された事案の
# 再発防止）。
SKILLS_DIR = PROJECT_ROOT / ".claude" / "skills"
# 外部 repo から install.sh 等で取り込み、upstream と同一内容のまま保つ vendored skill。
# kaji 独自の規約（`gh` 非言及・`<issue_id>` 表記）は kaji が持つ skill にだけ適用し、
# vendored skill は書き換えない（書き換えると upstream 追随のたびに差分の再適用が要る）。
VENDORED_SKILLS = frozenset({"show-and-grill"})
ALL_SKILL_DOCS = sorted(
    path
    for path in SKILLS_DIR.rglob("*.md")
    if path.relative_to(SKILLS_DIR).parts[0] not in VENDORED_SKILLS
)

# ``gh`` に触れてよい行（skill の path, 行の全文）。``kaji`` に同じ読み取りがないものだけを完全一致で許す。
# PR の差分の起点（merge base）は、手元の追跡 ref ではなく GitHub から取る（Issue #812）。
GH_LINES_ALLOWED = frozenset(
    {
        (
            "kaji-review/SKILL.md",
            'gh api "repos/<owner>/<repo>/compare/<base>...<P>" --jq .merge_base_commit.sha',
        )
    }
)


def _scan(pattern: str) -> list[str]:
    """Return matching `path:line` entries across Skill markdown."""
    rx = re.compile(pattern)
    hits: list[str] = []
    for f in ALL_SKILL_DOCS:
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if rx.search(line):
                hits.append(f"{f.relative_to(PROJECT_ROOT)}:{i}: {line}")
    return hits


@pytest.mark.medium
def test_vendored_skills_exist() -> None:
    """除外対象の vendored skill が実在する（削除後に除外だけが残らない）。"""
    missing = sorted(
        name for name in VENDORED_SKILLS if not (SKILLS_DIR / name / "SKILL.md").is_file()
    )
    assert missing == [], f"VENDORED_SKILLS has entries without SKILL.md: {missing}"


@pytest.mark.medium
class TestSkillNoGhMentions:
    """Skill markdown must not mention `gh issue`/`gh pr`/`gh api` anywhere.

    検査範囲はコマンド呼び出しだけでなく prose（説明文・失敗条件・description
    frontmatter 等）も含む。Phase 2-B の本旨は「Skill が `gh` を意識しない」
    状態にすることなので、command-context だけ見ていると `gh issue edit` で
    失敗した場合 のような prose 残存を見逃す（PR review 指摘）。
    """

    def test_no_gh_mentions_anywhere(self) -> None:
        pattern = r"\bgh (issue|pr|api)\b"
        rx = re.compile(pattern)
        found = [
            (path.relative_to(SKILLS_DIR).as_posix(), line)
            for path in ALL_SKILL_DOCS
            for line in path.read_text(encoding="utf-8").splitlines()
            if rx.search(line)
        ]
        # 使わなくなった例外を残さない
        assert GH_LINES_ALLOWED <= set(found)
        hits = [f"{path}: {line}" for path, line in found if (path, line) not in GH_LINES_ALLOWED]
        assert hits == [], "gh mentions remain (command or prose):\n" + "\n".join(hits)


@pytest.mark.medium
class TestSkillNoLegacyPlaceholders:
    """Skill markdown must not contain legacy `[issue-number]` placeholders."""

    def test_no_legacy_placeholders(self) -> None:
        patterns = [
            r"\[issue-number\]",
            r"#\[issue-number\]",
            r"issue-\[number\]",
            r"\[prefix\]/\[number\]",
            r"kaji-\[prefix\]-\[number\]",
            r"\[number\]",
            r"^\s*issue_number:",
            # `<issue-number>` メタ変数（$ARGUMENTS = <issue-number> 等）も
            # 旧表記。`<issue_id>` に統一する。
            r"<issue-number>",
            # `<number>` も同様に旧表記の山括弧形式（`issue-<number>-<slug>` 等の
            # template 内 path 表現）。`<issue_id>` に統一する。本パターンが
            # 無いと `kaji-issue-create/templates/issue-feat.md` などサブディレクトリ
            # 配下の `<number>` が検出されない（PR review 指摘）。
            r"<number>",
            # backtick `issue-number` や bare prose `issue-number` も検出。
            # 角括弧形式 `[issue-number]` だけ見ていると `- \`issue-number\` (必須)`
            # のような説明文を見逃す（PR review 指摘）。`pr-number` は
            # provider-neutral PR 識別子の議論が Phase 3 で別途行われるため
            # 本 Phase の検査対象外（語境界に `pr-` を含めない正規表現）。
            r"(?<![\w-])issue-number(?![\w])",
        ]
        hits: list[str] = []
        for pat in patterns:
            hits.extend(_scan(pat))
        assert hits == [], "legacy placeholders remain:\n" + "\n".join(hits)


@pytest.mark.medium
class TestSkillNoHashIssueIdHardcode:
    """`#[issue_id]` は禁止（issue ref の整形契約を Skill 側で重複させない）。

    `#` の hard-code は `[issue_ref]` に集約する。`prompt.py` 側で provider に応じて
    `#153` 形式にフォーマットされるため、Skill 側は `[issue_ref]`
    を使うのが正解。skill の `git commit` 例で `#[issue_id]` が
    残っていた事案（PR review 指摘）の回帰防止。
    """

    def test_no_hash_issue_id_hardcode(self) -> None:
        hits = _scan(r"#\[issue_id\]")
        assert hits == [], "#[issue_id] hard-codes remain (use [issue_ref]):\n" + "\n".join(hits)


@pytest.mark.medium
class TestSkillNoIssueHashHardcode:
    """`Issue #[issue` / `Closes #[issue` hard-codes must be removed."""

    def test_no_issue_hash_hardcode(self) -> None:
        hits = _scan(r"Issue #\[issue|Closes #\[issue")
        assert hits == [], "`Issue #[issue` / `Closes #[issue` hard-codes remain:\n" + "\n".join(
            hits
        )


@pytest.mark.medium
class TestSkillNoMergeFlag:
    """`kaji pr merge X --merge` must not appear (wrapper supplies --merge)."""

    def test_no_merge_flag(self) -> None:
        hits = _scan(r"kaji pr merge .* --merge\b")
        assert hits == [], "`--merge` flag still present:\n" + "\n".join(hits)


@pytest.mark.medium
class TestPrReviewCommentsCliRunnerIntegration:
    """Verify the `kaji pr review-comments` builtin composes argv via CLI dispatch."""

    @pytest.fixture(autouse=True)
    def _isolate_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from kaji_harness.config import (
            ExecutionConfig,
            GitHubProviderConfig,
            KajiConfig,
            PathsConfig,
            ProviderConfig,
        )

        def _stub() -> KajiConfig:
            return KajiConfig(
                repo_root=Path("/tmp/stub"),
                paths=PathsConfig(skill_dir=".claude/skills", artifacts_dir=".kaji/artifacts"),
                execution=ExecutionConfig(default_timeout=1800),
                provider=ProviderConfig(
                    type="github",
                    github=GitHubProviderConfig(repo="acme/widgets"),
                ),
            )

        monkeypatch.setattr("kaji_harness.commands.pr._load_config_for_dispatch", _stub)

    def test_review_comments_fetches_all_pages_then_applies_jq(self) -> None:
        from kaji_harness.commands.main import main

        def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[0] == "gh":
                return subprocess.CompletedProcess(
                    args=argv, returncode=0, stdout='[[{"id": 1, "body": "x", "user": {}}]]'
                )
            return subprocess.CompletedProcess(args=argv, returncode=0, stdout='{"id":1}\n')

        with (
            patch("shutil.which", return_value="/usr/bin/gh"),
            patch("kaji_harness.commands.pr._detect_repo", return_value="acme/widgets"),
            patch("subprocess.run", side_effect=fake_run) as m,
        ):
            rc = main(["pr", "review-comments", "153", "--json", "id,body", "--jq", ".[]"])

        assert rc == 0
        assert m.call_count == 2
        gh_argv = m.call_args_list[0].args[0]
        assert gh_argv == [
            "gh",
            "api",
            "--paginate",
            "--slurp",
            "repos/acme/widgets/pulls/153/comments",
        ]
        jq_call = m.call_args_list[1]
        assert jq_call.args[0][:2] == ["jq", "-c"]
        assert jq_call.args[0][2].strip() == ".[]"
        assert json.loads(jq_call.kwargs["input"]) == [{"id": 1, "body": "x"}]

# Output Language

The single definition of how skills choose the output language, write headings, and read headings.
Skills are written in English. The artifacts they produce for people follow the repository's output language.

## 1. Decide the output language

1. If the prompt has the context variable `output_language`, use it.
2. Otherwise (a skill started by hand, such as `/kaji-pr-fix`), run:

   ```bash
   kaji config output-language 2>/dev/null || echo en
   ```

   The command prints the `[output] language` value of `.kaji/config.toml` (default `en`).
   If the command fails, use `en`.

The value is a BCP 47 style language tag (`en`, `ja`, `pt-BR`, ...). To look up the heading table below,
use the lowercased primary subtag (`ja-JP` → `ja`).

## 2. Writing rules

- Write the human-readable artifacts in the output language: Issue comments, Issue and PR titles and bodies,
  design documents, and the verdict `reason` / `evidence` / `suggestion`.
- Write headings in the output language. When a skill names a heading in English:
  - if the table in section 5 has a column for the output language, use that column's text exactly;
  - otherwise, translate the English name into the output language with the same meaning. Exception: write
    `Completion criteria`, `Post-workflow checks`, and `When it can be checked` in English. `kaji issue criteria`,
    `kaji issue prepare-pr`, and `kaji close finish` recognize only the names in that table.
- Never translate the machine-matched tokens in section 4, code, identifiers, commands, file paths,
  verdict status values, or HTML markers. Write them exactly as listed.

## 3. Reading rules

When a skill refers to a heading by its English name, treat all of the following as the same heading:

- the English name;
- the text in any language column of the table in section 5;
- a heading with the same meaning in any language, regardless of the configured output language.

Regardless of the output language, also read the existing Japanese headings of Issues, comments, and design
documents that were written before skills were translated (for example `## 完了条件` and `## 設計書`).
They are not rewritten. The `ja` column of section 5 lists them.

If a body has both the English heading and its Japanese counterpart for the same section, treat it as a
duplicated heading (the skill's rule for duplicates applies).

## 4. Machine-matched tokens (never translated)

These strings are matched by `grep` / `jq` / code or shared between skills. Write and read them exactly as shown,
whatever the output language is.

| Token | Where it is matched |
|-------|---------------------|
| `<!-- kaji-verdict: step=<step> status=<STATUS> ... -->` (first line of a comment) | harness, `kaji issue comment --verdict-*`, re-entry checks in skills |
| `---VERDICT---` / `---END_VERDICT---` and the status values (`PASS`, `RETRY`, `BACK`, `BACK_*`, `ABORT`) | harness verdict parser |
| `<!-- kaji-follow-up-issue: N -->` / `<!-- kaji-follow-up-parent: #N -->` | `kaji close finish`, `/kaji-maintainer-sweep` |
| `## Pre-Handoff Review` | `kaji-issue-review-code` Step 1.4 (written by `kaji-issue-implement` Step 8.5) |
| `- **Route**:` (existing comments may have `- **経路**:`; read both) | `kaji-issue-review-code` Step 1.4 |
| The five check-timing formats `- 即時` / `- 日付: YYYY-MM-DD 以降` / `- close: #<n> の close の後` / `- release: vX.Y.Z の後` / `- その他: <free text>` | `kaji close finish`, `/kaji-maintainer-sweep`. Source of truth: [workflow_completion_criteria.md § Check timing formats](../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). Only the `<free text>` after `その他:` and the reason note in `（…）` at the end of a line follow the output language |
| The fixed parts of the lines that replace a missing or non-standard timing: `- その他: 親の記載「` … `」は標準の書き方ではない` and `- その他: 親 Issue ` … `に確認できる時期の記載がない` | Written by `kaji close finish` |
| `> **Worktree**:` / `> **Branch**:` / `> **Design**:` / `> **PR**:` (the NOTE that kaji commands write) | `_shared/worktree-resolve.md`, `kaji issue prepare-pr`, `kaji issue set-pr-note`, `kaji close` |
| Labels such as `type:feature` / `type:bug` / `type:refactor` / `type:docs` | `startswith("type:")` in skills |
| `## [Unreleased]` / `### BREAKING CHANGE` (CHANGELOG) | `kaji-release` |

## 5. Heading table

The `ja` column is the exact text of the Japanese headings used before skills were translated. Writing in `ja`
produces the same strings, so new and existing Issues share one set of headings.

### Issue body (kaji-issue-create templates)

| English | ja |
|---------|----|
| Summary | 概要 |
| Purpose | 目的 |
| Current problem | 現状の問題 |
| Target state | 到達したい状態 |
| Scope boundary | スコープ境界 |
| Observed Behavior (OB) | Observed Behavior（OB） |
| Expected Behavior (EB) | Expected Behavior（EB） |
| Steps to Reproduce | 再現手順（Steps to Reproduce） |
| Impact (initial assessment) | 影響範囲（初期評価） |
| Current problem (measurable) | 現状の問題（測定可能な形で） |
| Improvement metrics (measurable targets) | 改善指標（測定可能な目標） |
| Explicit target scope | 対象スコープの明示 |
| Change approach | 変更方針 |
| Out of scope | スコープ外 |
| Completion criteria | 完了条件 |
| Post-workflow checks | ワークフロー完了後の確認項目 |
| When it can be checked | 確認できる時期 |
| References | 参考 |
| Decisions | 決定事項 |
| Key decisions | 重要判断 |

### Follow-up Issue body (kaji-issue-close template)

| English | ja |
|---------|----|
| Parent Issue | 親 Issue |
| Unchecked items | 未完了の確認項目 |
| When it can be checked | 確認できる時期 |
| Where to record evidence | 証跡の記録先 |
| Completion and close policy | 完了と close 方針 |
| Reference docs | 参照 docs |

### Design document (kaji-issue-design)

| English | ja |
|---------|----|
| Summary | 概要 |
| Background and purpose | 背景・目的 |
| Interface | インターフェース |
| Input | 入力 |
| Output | 出力 |
| Usage examples | 使用例 |
| Constraints and assumptions | 制約・前提条件 |
| Approach | 方針 |
| Key decision provenance | 重要判断 provenance |
| Test strategy | テスト戦略 |
| Change type | 変更タイプ |
| Placement of long-running acceptance | 長時間 acceptance の配置 |
| Affected documents | 影響ドキュメント |
| References (primary sources) | 参照情報（Primary Sources） |

### Comments

| English | ja |
|---------|----|
| Design document | 設計書 |
| Pre-deadline checkpoint (implement) | 期限前 checkpoint（implement） |
| Disposition table | 処置表 |
| Remaining items | 残件表 |
| Improvement suggestions | 改善の提案 |
| Final check result | 最終チェック結果 |

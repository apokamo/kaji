# Workflow Overview

[English](workflow_overview.md)（英語正本）

Issue の種類に応じて使う workflow を選ぶための入口ドキュメント。

## workflow 開始前の有人 interview

`/kaji-issue-create` 後、one-way door を含みうる重要な Issue では、人間が次のどちらか 1 つを
明示起動できる。どちらも未決の decision tree を 1 問ずつ推奨案付きで確認し、結果を
Issue 本文の `## 決定事項` と provenance コメントへ固定する。
typo やリンク修正など、one-way door がない軽微な Issue はスキップしてよい。

| skill | 表示 | 向いている場面 |
|-------|------|----------------|
| [`/kaji-grill-me <issue_id>`](../../.claude/skills/kaji-grill-me/SKILL.md) | ターミナルのみ | 選択肢の違いを文章で比べられる判断。ブラウザを使えない環境 |
| [`/show-and-grill <issue_id>`](../../.claude/skills/show-and-grill/SKILL.md) | 問いごとに図表のページをブラウザで開き、答えはターミナルで返す（`cui` でターミナルのみ） | 画面構成・データの流れ・処理の順序など、図や表で比べたい判断 |

```text
/kaji-issue-create → (/kaji-grill-me または /show-and-grill: 任意・明示起動・有人) → /kaji-issue-review-ready → /kaji-issue-start → …
```

どちらも workflow YAML の step ではなく、headless / auto 実行へ同期対話を持ち込まない。
また、`/kaji-issue-review-ready` の独立した readiness 判定を代替しない。質問の判断軸と停止条件は
[critical-decision-checklist.md](../../.claude/skills/_shared/critical-decision-checklist.md)
を正本とする。

`show-and-grill` は外部 repo（apokamo/show-and-grill）から `install.sh` で取り込んだ
vendored skill であり、SKILL.md を書き換えない。リポジトリの判断基準と記録先に従う
作りのため、上記 checklist と `## 決定事項` への記録はそのまま適用される。provenance
コメントの見出しは `## show-and-grill provenance` になる。更新は `install.sh` を再実行する。

## どの workflow を使うか

| 条件 | 使用する workflow | 主なスキル |
|------|------------------|------------|
| コード変更を含む | dev workflow | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `/kaji-issue-design` → `/kaji-issue-review-design` → `/kaji-issue-implement` → `/kaji-issue-review-code` → `/kaji-i-pr` → `/kaji-issue-close` |
| docs のみ変更する | docs-only workflow | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `/kaji-i-doc-update` → `/kaji-i-doc-review` → `/kaji-i-doc-final-check` → `/kaji-i-pr` → `/kaji-issue-close` |
| コード変更を含むが、期待動作と修正範囲が Issue で確定し大きな設計判断が残らない小修正（起動者が明示選択） | dev-small（custom・試験導入） | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `kaji-worktree-prepare` → `kaji-issue-small-change-execute` → `kaji-issue-small-change-review` → `/kaji-i-pr` → `/kaji-issue-close` |

dev workflow と dev-small の選択は差分の行数ではなく、残っている設計判断の大きさで行う。迷う場合は dev workflow を使う。
dev-small の適用条件・具体例・停止と再開・適用外時のやり直しは [workflow_guide.md § dev-small](workflow_guide.md) を参照。

## type 別のフロー分岐（dev workflow 内）

dev workflow は単一のフロー図で表現されるが、Issue の `type:` ラベルに応じて各スキルの**中身**が分岐する。workflow 全体の形（どのスキルを呼ぶか）は type に依存しない — 分岐するのは各スキルが適用するチェック観点・テンプレート・実装手順である。

| type | 対象 Issue | 主な分岐の性格 |
|------|-----------|----------------|
| `type:feature` | 新機能追加 | ユースケース / IF 設計中心。標準 TDD |
| `type:bug` | バグ修正 | OB / EB / 再現手順が必須。再現テスト先行の TDD |
| `type:refactor` | リファクタ | 測定可能な改善指標が必須。振る舞い非変更の保証が絶対要件 |
| `type:docs` | docs-only 変更 | dev workflow ではなく docs-only workflow へルーティング |

**分岐対象スキル**: `kaji-issue-review-ready` / `kaji-issue-create` / `kaji-issue-design` / `kaji-issue-implement` / `kaji-issue-review-design` / `kaji-issue-review-code`

**分岐対象外スキル**: `kaji-issue-fix-ready` / `kaji-issue-fix-design` / `kaji-issue-fix-code` / `kaji-issue-verify-design` / `kaji-issue-verify-code` / `kaji-pr-fix` / `kaji-pr-verify` — レビューサイクルの収束保証（[`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) の修正による退行の扱い）を損なうため、type 分岐を**入れない**。

**canonical 外 type のフォールバック**: `type:test` / `type:chore` / `type:perf` / `type:security` を受け取った場合、上記の分岐対象スキルは `type:feature` と同等の経路を適用する。

## 共通原則

- 詳細ルールは skill 本文ではなく `docs/dev/` を正本とする
- 各スキルは必要な docs だけを読む
- workflow 内完了条件は各フェーズで段階的に確認し、dev は `review-code`、docs-only は final-check が事後確認を除く全体を確定する
- `.claude/skills/` を実体とし、`.agents/skills/` は symlink で追随する（codex step で使う skill では必須。preflight が検証する）

## 共有スキル

- `/kaji-i-pr`: workflow 固有判定を持たず、PR 作成に専念する
- `/kaji-issue-close`: merge 後の後始末に加え、未完了の事後確認を follow-up Issue へ移管してから親 Issue を close する

共有スキルの境界は [shared_skill_rules.md](./shared_skill_rules.md) を参照。

## 個別 workflow

- [development_workflow.md](./development_workflow.md)
- [docs_maintenance_workflow.md](./docs_maintenance_workflow.md)

## 関連ドキュメント

- [workflow_completion_criteria.md](./workflow_completion_criteria.md)
- [documentation_update_criteria.md](./documentation_update_criteria.md)
- [testing-convention.md](./testing-convention.md)
- [../../AGENTS.md](../../AGENTS.md) — 常時適用ルール（pre-commit 契約等）。コマンド一覧は Makefile（`make help`）/ README § Development

# Development Workflow

[English](development_workflow.md)（英語正本）

実装を伴う Issue 向けの開発ワークフロー。
入口と共通原則は [workflow_overview.md](./workflow_overview.md) を参照し、本書では dev workflow に限定して扱う。

## 対象

- コード変更を含む Issue
- テスト追加や品質ゲート実行が必要な Issue
- 長く残す文書の新設または既存 docs の更新が必要な Issue

docs-only の Issue は [docs_maintenance_workflow.md](./docs_maintenance_workflow.md) を使用する。

本書の規定（設計フェーズ、Pre-Handoff Review、設計書の扱い）は標準 dev（`official/dev.yaml`。
`thorough` などどのプロファイルで回しても同じ）に適用する。設計判断済み小修正向けの custom
`dev-small`（試験導入）は設計書・Pre-Handoff Review の独立工程を持たず、
[workflow_guide.md § dev-small](./workflow_guide.md) に従う。

## フロー

```mermaid
flowchart TB
    start([start]) --> cr["/kaji-issue-create"]
    cr --> rr["/kaji-issue-review-ready"]
    rr -->|PASS| s1["/kaji-issue-start"]
    rr -->|RETRY| rf["/kaji-issue-fix-ready"]
    rf --> rr
    rr -->|ABORT| abort([abort])
    s1 --> d1["/kaji-issue-design"]
    d1 --> d2["/kaji-issue-review-design"]
    d2 --> d2a{Approve?}
    d2a -->|No| d3["/kaji-issue-fix-design"]
    d3 --> d4["/kaji-issue-verify-design"]
    d4 -->|未解消| d3
    d4 -->|解消| d2a
    d2a -->|Yes| b["kaji-baseline-precheck (deterministic)"]
    b -->|PASS| d5["/kaji-issue-implement"]
    b -->|ABORT| abort
    d5 --> d6["/kaji-issue-review-code"]
    d6 --> d6a{Approve?}
    d6a -->|No| d7["/kaji-issue-fix-code"]
    d7 --> d8["/kaji-issue-verify-code"]
    d8 -->|未解消| d7
    d8 -->|解消| pr
    d6 -->|BACK_IMPLEMENT| d5
    d6 -->|BACK| d1
    d6a -->|Yes| pr["/kaji-i-pr"]
    pr --> close["/kaji-issue-close"]
    close --> done([end])
```

## フェーズ概要

| フェーズ | コマンド | 主な責務 |
|----------|----------|-----------|
| 起票 | `/kaji-issue-create` | Issue 作成、ラベル付与 |
| レディネスレビュー | `/kaji-issue-review-ready` → `/kaji-issue-fix-ready` ループ | Issue 本文の記述品質ゲート |
| 着手 | `/kaji-issue-start` | worktree 作成、Issue 本文 NOTE ブロックに Worktree / Branch を追記 |
| 設計 | `/kaji-issue-design` | 設計書作成（`draft/design/issue-XXX-*.md`）、影響ドキュメント整理、テスト方針整理 |
| 設計レビュー | `/kaji-issue-review-design` | 一次情報・設計整合性・影響評価の確認 |
| Baseline | `kaji-baseline-precheck` | agent を起動せず変更前 pytest を構造化し、clean / known_failures / not_applicable / blocked / invalid を判定 |
| 実装 | `/kaji-issue-implement` | 実装、docs 更新、品質ゲート（`make check`）実行、ハンドオフ前 **pre-handoff review**（設計書の項目と実装・テストの照合） |
| コードレビュー | `/kaji-issue-review-code` | テストと品質ゲート（`make check`）の実行、設計整合・すべての完了条件・文書の照合。合格した版と条件の記録 |
| PR 作成 | `/kaji-i-pr` | `kaji issue create-pr`（合格した版の確認、Issue 本文の更新、その版の push、PR の作成。`--no-ff` merge 前提） |
| 完了 | `/kaji-issue-close` | PR merge、worktree cleanup、Issue close、完了報告コメント（※手動実行） |

## type 別の差分

dev workflow のフローそのものは type に依存しないが、各スキル内での処理は Issue の `type:` ラベルにより分岐する。

| フェーズ | feat | bug | refactor |
|----------|------|-----|----------|
| review-ready | 5 つの [Readiness criteria](../../.claude/skills/kaji-issue-review-ready/SKILL.md#readiness-criteria) は種類によらず同じ。誰が、どの場面で、何のために使うかを見る | OB / EB の根拠と再現手順を見る | 問題の観測値と、改善の目標を判定できるかを見る |
| create | feat 用テンプレートを適用 | bug 用テンプレートを適用 | refactor 用テンプレートを適用 |
| design | `_shared/design-by-type/feat.md` を適用（IF 設計・使用例中心） | `_shared/design-by-type/bug.md` を適用（OB/EB + 根本原因） | `_shared/design-by-type/refactor.md` を適用（ベースライン計測・改善指標） |
| review-design | IF / 使用例に重み | OB/EB 整合・再現可能性に重み | 測定指標の定量性・振る舞い非変更に重み |
| implement | `_shared/implement-by-type/feat.md` を適用（標準 TDD） | `_shared/implement-by-type/bug.md` を適用（再現テスト先行） | `_shared/implement-by-type/refactor.md` を適用（計測 → safety net → 改修 → 再計測） |
| review-code | IF 契約の忠実性 | 再現テストの Red→Green 証跡・同根欠陥の波及修正 | 振る舞い非変更の保証・改善指標の達成 |

**fix/verify 系スキル（`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify`）には type 分岐を入れない**。レビューサイクルの収束保証（[`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) の修正による退行の扱い）を損なうため。

**type:docs は dev workflow の対象外**。docs-only workflow（`/kaji-i-doc-update` 起点）を使用する。

**canonical 外 type（`type:test` / `type:chore` / `type:perf` / `type:security`）**は、上記分岐対象スキルでは `type:feature` と同等に扱う（フォールバック規則）。

## type → ラベル マッピング

> **参照**: [docs/rfc/github-labels-standardization.md](../rfc/github-labels-standardization.md)（GitHub Labels 標準化）

| type | ラベル | 用途 |
|------|--------|------|
| `feat` | `type:feature` | 新機能追加 |
| `fix` | `type:bug` | バグ修正 |
| `refactor` | `type:refactor` | リファクタリング |
| `docs` | `type:docs` | ドキュメント |
| `test` | `type:test` | テスト追加・改善 |
| `chore` | `type:chore` | 雑務・依存の掃除 |
| `perf` | `type:perf` | パフォーマンス改善 |
| `security` | `type:security` | セキュリティ対応 |

## 完了条件の考え方

- 各フェーズは、その段階で確認可能な workflow 内完了条件を終盤で確認し、Issue コメントに証跡を残す
- `kaji-issue-review-code` が、事後確認を除くすべての完了条件を証跡と照合する。その PASS、または修正後の `kaji-issue-verify-code` の PASS で PR に進む
- docs 更新判断は design / implement / review-code の各段で確認する
- `kaji-i-pr` の `kaji issue create-pr` が、版と条件が合格したものと同じことを確かめ、事後確認を除く完了条件のチェック欄を更新し、設計書の path を NOTE に書く
- `kaji-issue-close` は未完了の `### ワークフロー完了後の確認項目` を follow-up Issue へ移管してから親 Issue を close する

### 守る工程

守ることごとの担当の工程を次に示す。工程を変えるときは、どの行にも担当を残す。

| 守ること | 工程 |
|---------|------------------|
| 破壊的操作の制限 | `start`（作業を worktree に分ける）、`pr`（合格した版だけを出す）、`close`（`kaji close` が確認してから merge と削除を行う） |
| 人の承認 | `review-ready`・`design`・`review-design`（未決の、後から変えにくい判断があれば止まる）、`fix-code`・`verify-code`（人の判断が要る指摘で止まる） |
| 完了条件の照合 | `review-code`（すべて）、`verify-code`（分かった未達）、`pr` の `kaji issue create-pr`（照合した後の変更の検出と本文の更新）、`close`（完了後の項目の引き継ぎ） |
| 独立したレビュー | `review-design`・`verify-design`、`review-code`・`verify-code`、PR の `review-poll`・`review`・`pr-verify` |

## Pre-Handoff Review

`implement → review-code` の hand-off の直前に、作業した session が自分の結果を確かめる。この確認は必須とする。

| フェーズ | スキル内ステップ | 確認すること |
|---------|------------------|------------------------|
| implement hand-off | `/kaji-issue-implement` Step 8.5 (Pre-Handoff Review) | 設計書のインターフェース・エラー処理・テスト戦略の全項目を、commit の後に 1 回、実装・テストと照合する |

implement 側は、見つけた不足を直す。不足を残せるのは、`_shared/rebuttal.md` § 2 の反論の 4 条件のどれかに当たるときだけで、条件・証跡・残るリスクを記録する。結果は Issue コメント 1 件に残す。

implement 側は、この時点でほかの確認をしない。各確認の場所は次のとおり。

| 確認すること | 場所 |
|---------|------------------|
| 設計書の項目と実装・テストの照合 | `/kaji-issue-implement` Step 8.5。残した不足の理由は `/kaji-issue-review-code` Step 2 |
| 範囲の混在 | `/kaji-issue-review-code` Step 2 の観点 F |
| テストの証跡と品質検査 | `/kaji-issue-implement` Step 7（commit 前の gate）、`/kaji-issue-review-code` Step 1.5 と共通観点 4、修正後は `/kaji-issue-verify-code` |
| 自動 close の表現 | [shared_skill_rules.md § auto close keyword 回避](./shared_skill_rules.ja.md#auto-close-keyword-回避) の規約と push 前の検証。各 skill は、コメントや commit を書くときに規約に従う |

`/kaji-issue-implement` は、各 Step が指す正本の規約を使う。Baseline Check は [baseline-check.md](./baseline-check.md) と構造化 artifact、Pre-Handoff Review の詳細手順と実装完了報告 template は skill 配下を正本とする。

dev-small は Pre-Handoff Review の独立工程・報告を持たない。実装者の差分確認は `kaji-issue-small-change-execute` が行い、
要件の充足・範囲の混在・自動 close の規約は `kaji-issue-small-change-review` の独立レビューが確かめる。本節の必須化は標準 dev に適用する。

この確認は、kaji workflow の正式 verdict（`PASS` / `RETRY` / `BACK` / `ABORT`）を独自には発行しない。後段の `/kaji-issue-review-code` が、結果を独立にレビューする。

詳細は以下を参照:

- [workflow_completion_criteria.md](./workflow_completion_criteria.md) — フェーズ別確認項目、証跡責務、Issue 本文更新プロトコル
- [documentation_update_criteria.md](./documentation_update_criteria.md)
- [shared_skill_rules.md](./shared_skill_rules.md)

### 設計書を確かめる場所

設計の session は自分の設計書を採点しない。書き始める前に基準を読み、判定は独立レビューが行う。

| 確認すること | 場所 |
|---------|------------------|
| 一次情報と、重要判断の出典の有無 | `/kaji-issue-review-design` Step 1.5（Gate Check） |
| type ごとの重み付け | `/kaji-issue-review-design` Step 2「Get the type and weight the viewpoints」 |
| 重要判断（人の決定、AI の仮定、正本の扱い） | `/kaji-issue-review-design` Step 1.5（Gate Check） |
| 未決の one-way door | `/kaji-issue-review-ready`、`/kaji-issue-design` Step 1.55、`/kaji-issue-review-design` Step 1.5 と Step 2 |
| レビュー基準 1〜5（責務の分離、インターフェース、信頼性、テスト、影響文書） | `/kaji-issue-review-design` Step 2「Review criteria」 |
| 指摘を `Must Fix` にするかどうか（コードレビューも同じ定義） | [`_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md) § 2 |
| 必要な節 | `/kaji-issue-design` Step 2 の雛形、`/kaji-issue-review-design` Step 1.5 と Step 2 |
| 設計で確かめられる完了条件 | `/kaji-issue-design` Step 2.5、`/kaji-issue-review-design` Step 2.5 |

出典の不足や、元に戻せる範囲での人の決定からの逸脱があっても、設計のレビューは途中で終わらない。Step 2 と Step 2.5 まで行い、ほかの指摘と一緒に 1 つの報告で `RETRY` を返す。修正の後に `/kaji-issue-review-design` がもう一度動くことはないためである。Gate Check がレビューの前に止めるのは `ABORT` のとき、つまり one-way door が未決か、正本どうしの矛盾が解けないときだけである。足された資料は `/kaji-issue-verify-design` が開き、指摘が挙げた設計上の主張を裏付けているかを確かめる。

## 重要判断と one-way door

`review-ready → design → review-design` では、人間が決めた重要方針と source of truth を
弱化せずに伝播する。`kaji-issue-design` は意思決定フェーズではなく、決定済み方針を
実装可能な粒度へ詳細化し、人間決定の出典と AI の仮定を provenance に分けて記録する。

判定軸は「重要そうか」ではなく「誤ったとき後段で安く直せるか」。安く直せる
two-way door は仮定と検査先を明記して進める。one-way door の代表軸と停止条件は
[`critical-decision-checklist.md`](../../.claude/skills/_shared/critical-decision-checklist.md)
を正本とし、人間未決なら `ABORT` して決めるべき項目を返す。決定済みだが記述や
provenance が不足しているだけなら `RETRY` で補完する。

## workflow 起動時の provider 整合 fail-fast（Phase 4 以降）

`kaji run <workflow.yaml> <issue>` は workflow load 直後に
`workflow.requires_provider` と `config.provider.type` を突合する。
不整合は **exit 2** + 切替手順を stderr に出して dispatcher 起動前に止まる。

- official workflow（`.kaji/wf/official/**/*.yaml`）はすべて `requires_provider` を明示済
  （[workflow_guide.md](workflow_guide.md) § provider × workflow の対応表）
- `requires_provider: any` の workflow は provider を問わず通る（`design-only.yaml`）

`[provider]` がないときや不正なときは、`kaji run` が workflow を読む前に exit 2 で止まる。

skill を手で実行したときは、`kaji issue` と `kaji pr` が同じ検証を行う。GitHub に触れずに exit 2 で止まり、
直し方を stderr に出す。PR の工程の 4 つの skill（`kaji-i-pr` / `kaji-review` / `kaji-pr-fix` / `kaji-pr-verify`）は、
最初の書き込みや push の前にこれらのコマンドで読み取り、失敗したら `ABORT` にする。skill の中では provider を確かめない。

## GitHub CLI の最低 version 管理（Issue #372）

`GitHubProvider`（`kaji_harness/providers/github.py`）は `MIN_GH_VERSION` 定数で
kaji が要求する `gh` の最低 version を単一情報源として保持する。`_run_gh()` が
最初の業務 `gh` 実行より前に `gh --version` を検査し、未満なら検出 version・
必要 version・理由・公式インストール手順 URL を含む `GitHubProviderError` で
mutation 前に停止する（`gh --version` の出力が解析できない場合は fail-open）。

新しい `gh --json` field や flag を採用する場合は、以下を同時に行う。

1. cli/cli の release note / compare（`https://github.com/cli/cli/compare/vX...vY`）で、
   その機能が追加された version を確認する
2. 既存の下限より新しければ `MIN_GH_VERSION` を更新する
3. `README.md` / `README.ja.md` の prerequisites と
   [github-mode.md](../cli-guides/github-mode.md#11-required-tools) /
   [github-mode.ja.md](../cli-guides/github-mode.ja.md#11-必須ツール) の
   必須ツール表を同時に更新する

## テストと品質ゲート

kaji は Python 単一スタックであり、通常の品質ゲートは `make check` に統一されている。

- 日常開発・コミット前の統合ゲート: `make check`（`ruff check` → `ruff format --check` → `mypy` → `pytest`。非破壊。整形は `make fmt`）
- docs-only 変更時のリンク整合性ゲート: `make verify-docs`
- packaging-only 変更時の独立検証: `make verify-packaging`
- マーカー別個別実行: `make test-small` / `make test-medium` / `make test-large` / `make test-large-local`
- 既知 baseline failure がある場合: 非 pytest gate + `baseline_precheck --compare` の等価分離 gate

詳細は以下を参照:

- [testing-convention.md](./testing-convention.md) — テスト規約 + 恒久テスト追加不要の 4 条件（docs-only / metadata-only / packaging-only）
- [../reference/testing-size-guide.md](../reference/testing-size-guide.md)
- [../../AGENTS.md](../../AGENTS.md) — 常時適用ルール（pre-commit 契約等）。コマンド一覧の正本は Makefile（`make help`）

## コミットメッセージ規約（Conventional Commits）

kaji は Conventional Commits を採用する。Squash merge は禁止し、`--no-ff` merge を必須とする。詳細は [../guides/git-commit-flow.md](../guides/git-commit-flow.md) を参照。

| prefix | 用途 |
|--------|------|
| `feat:` | 新機能 |
| `fix:` | バグ修正 |
| `refactor:` | リファクタリング |
| `docs:` | ドキュメント変更 |
| `test:` | テスト追加・改善 |
| `chore:` | 雑務・依存の掃除 |
| `perf:` | パフォーマンス改善 |
| `build:` / `ci:` | ビルド / CI |

PR title も Conventional Commits に揃える。`--no-ff` merge により merge commit が残るため、PR title が直接の commit message にはならないが、履歴可読性のために統一する。

## 設計書の扱い

- 作業中の設計書は `draft/design/issue-XXX-*.md`（worktree 内、コミット対象）
- 変更と一緒に merge する。`kaji issue create-pr` が Issue 本文の NOTE に path を書くので、worktree の削除後も Issue から辿れる
- 長く残す文書（`docs/adr/` の ADR、`docs/dev/` の開発の決まり）が要るかは設計で決め、implement が独立した文書として書く
- dev-small は設計書を作成・要求しない（要件の正本は Issue 本文と人間の決定事項）

```mermaid
flowchart LR
    A["draft/design/<br/>issue-XXX-*.md"] -->|commit| B["worktree 内に存在"]
    B -->|kaji issue create-pr| C["Issue 本文の NOTE に<br/>path を書く"]
    B -->|merge| D["既定 branch に存在"]
```

## Issue 本文の構造

`/kaji-issue-start` 実行後、Issue 本文の先頭に NOTE ブロックが追記される:

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`

(元の Issue 本文)
```

PR 作成後（`/kaji-i-pr` が、PR の作成前に設計書の path を、作成後に PR 番号を追記）:

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`
> **Design**: `draft/design/issue-123-xxx.md`
> **PR**: gh:456
```

詳細は [workflow_completion_criteria.md](./workflow_completion_criteria.ja.md) の「Issue 本文更新プロトコル」を参照。

## コマンド一覧

### ライフサイクル管理

| コマンド | 説明 |
|----------|------|
| `/kaji-issue-create` | Issue 作成 + ラベル付与 |
| `/kaji-issue-review-ready` | Issue 本文レディネスレビュー（全 workflow 共通ゲート） |
| `/kaji-issue-fix-ready` | レディネス RETRY 指摘への対応 |
| `/kaji-issue-start` | worktree 構築 + Issue 本文 NOTE ブロックに Worktree/Branch 追記 |
| `/kaji-i-pr` | 合格した版の確認 + Issue 本文更新 + push + PR 作成 |
| `/kaji-issue-close` | PR merge + worktree 削除 + ブランチ安全削除 + Issue クローズ + Issue の一時作業ディレクトリ（`tmp/kaji/<issue_id>/`）削除（※手動実行） |

### 設計フェーズ

| コマンド | 説明 |
|----------|------|
| `/kaji-issue-design` | `draft/design/` に設計書作成 |
| `/kaji-issue-review-design` | 設計レビュー（新規指摘可） |
| `/kaji-issue-fix-design` | 設計修正 |
| `/kaji-issue-verify-design` | 設計再確認（新規指摘は修正による退行のみ判定に含める。`_shared/rebuttal.md`） |

### 実装フェーズ

| コマンド | 説明 |
|----------|------|
| `/kaji-issue-implement` | TDD で実装 + `make check` |
| `/kaji-issue-review-code` | コードレビュー（新規指摘可） |
| `/kaji-issue-fix-code` | コード修正 |
| `/kaji-issue-verify-code` | コード再確認（新規指摘は修正による退行と、テスト・gate の失敗だけで、どちらも判定に含める。`_shared/rebuttal.md`） |

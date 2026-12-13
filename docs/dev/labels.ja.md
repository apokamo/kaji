# GitHub ラベル運用ガイド

[English](labels.md)（英語正本）

kaji の GitHub Issue / PR ラベルは [`.github/labels.yml`](../../.github/labels.yml) で宣言的に管理し、[`.github/workflows/labels-sync.yml`](../../.github/workflows/labels-sync.yml) で repo に同期する。本ガイドは日常運用とトラブル対応の手順をまとめる。

設計根拠: [RFC: GitHub ラベル標準化](../rfc/github-labels-standardization.md)

## ラベル一覧

### type:* (11) — Conventional Commits 準拠

Issue / PR の主分類。**1 Issue / PR に 1 ラベルのみ（single-select）**。dev workflow / `kaji-issue-create` / `kaji-issue-review-ready` / `kaji-issue-review-code` の各スキルが single-select を前提に分岐するため、複数付与は禁止する。

**`type:release` / `type:build` / `type:ci` の運用上の扱い**: ラベルとしては定義するが、`/kaji-issue-create` の type 引数や [development_workflow.md](./development_workflow.md) のスキル分岐表には現時点で含まれていない。これらの type に該当する Issue を起票する場合は、`kaji-issue-create` では canonical 外（feat 相当のフォールバック）として `type:chore` 等で起票し、起票後に手動で `type:release` / `type:build` / `type:ci` へ付け替える。スキル側への正式組み込みは別 Issue で扱う。

| ラベル | Conventional Commits | 用途 |
|--------|----------------------|------|
| `type:feature` | `feat` | 新機能追加 |
| `type:bug` | `fix` | 不具合・回帰の修正 |
| `type:refactor` | `refactor` | 内部実装の改善（仕様変更なし） |
| `type:docs` | `docs` | ドキュメント |
| `type:test` | `test` | テストの追加・改善 |
| `type:chore` | `chore` | 雑務・依存の掃除 |
| `type:perf` | `perf` | パフォーマンス改善 |
| `type:security` | — | セキュリティ修正（公開済 CVE のみ） |
| `type:release` | — | リリース作業（人間起票） |
| `type:build` | `build` | ビルドシステム・パッケージング |
| `type:ci` | `ci` | CI/CD |

### meta (11) — type:* と直交

| ラベル | 用途 |
|--------|------|
| `epic` | 複数 Issue を束ねる親 Issue / sub-issues の管理単位 |
| `breaking-change` | 破壊的変更（SemVer major bump 対象） |
| `dependencies` | 依存関係更新（Dependabot 互換） |
| `good first issue` | 初学者向け |
| `help wanted` | 外部コントリビューション歓迎 |
| `question` | 質問・サポート依頼 |
| `duplicate` | 重複 |
| `invalid` | 無効 |
| `wontfix` | 対応しない |
| `starter-sync` | managed starter の未完了追随 tracking Issue の発見キー（Issue #423） |
| `starter-fix` | managed starter 固有修正を要求する kaji Issue。`kaji-update-starter` の調査対象（Issue #490） |

### incident (8) — 障害検知・集約層（第1層）の 2 軸

failure triage の第1層（Issue #304）が扱うインシデントイシューのラベル群。status 軸と
classification 軸の 2 軸からなり、`kaji:incident:cause:transient` のみ第1層が自動付与する（他は人間）。
各ラベルの意味と遷移意図は [incident-labels.md](./incident-labels.md) を正本とする。

| ラベル | 軸 | 付与者 |
|--------|-----|--------|
| `kaji:incident` | 種別（検索キー） | 第1層（起票時に必ず） |
| `kaji:incident:investigating` | status | 第1層（起票時の初期値） |
| `kaji:incident:mitigated` | status | 人間 |
| `kaji:incident:resolved` | status | 人間 |
| `kaji:incident:cause:internal` | classification | 人間 |
| `kaji:incident:cause:upstream` | classification | 人間 |
| `kaji:incident:cause:environment` | classification | 人間 |
| `kaji:incident:cause:transient` | classification | 第1層（auto-resume 自己回復時） |

### state:* (6) — 実行段階（`[watch]` 宣言 repo で `kaji watch` が同期。#543）

series に投入した Issue の実行段階。`[watch]` を宣言した repo でだけ `kaji watch` / `/kaji-run-watched` /
`kaji-issue-close` が付け外しする。契約（意味・付ける主体と外す主体・排他・人が付けてよいもの）の正本は
[`docs/cli-guides/watch.md` § Label contract](../cli-guides/watch.md#label-contract) と
[RFC](../rfc/github-labels-standardization.md)。

| ラベル | 付与者 |
|--------|--------|
| `state:planned` | `/kaji-run-watched`（投入時）・`kaji watch` |
| `state:running` | `kaji watch` |
| `state:aborted` | `kaji watch` |
| `state:done` | `kaji-issue-close`・`kaji watch` |
| `state:hold` | 人間 |
| `state:needs-maintainer` | 人間・`kaji-issue-close`（follow-up 起票時） |

1 Issue に付く `state:*` は高々 1 個。`state:hold` / `state:needs-maintainer` が付いた Issue に
`kaji watch` は触れない。`state:ready` / `state:needs-verify` / `state:needs-grill` / `prio:*` は定義しない。

### wf:* (3) — `/kaji-run-watched` の既定 workflow（人間が起票時に任意で付与）

`wf:<name>` の `<name>` は workflow YAML の `name:`。`.kaji/wf/**/*.yaml` のうち `name:` が一致するものが
ちょうど 1 個のときだけ解決する。kaji の repo では `wf:dev` / `wf:dev-small` / `wf:docs`
を定義する（Issue から指定する運用のない `incident` / `starter-sync` は定義しない。担当の agent・model・effort は
workflow ではなくプロファイルで選ぶ）。kaji は書かない。

管理対象ラベル数: type:* (11) + meta (11) + incident (8) + state:* (6) + wf:* (3) = 39。

## Epic 親 Issue の運用

`epic` は GitHub sub-issues を束ねる親 Issue 専用の meta ラベルとして使う。sub-issue 側には原則付与しない。sub-issue は通常の作業単位として `type:*` を 1 つだけ持ち、dev / docs-only workflow の対象にする。

Epic 親 Issue は workflow で直接実行しない管理 Issue として扱う。原則として `/kaji-issue-start` せず、実装 worktree も切らない。設計・実装・レビュー・検証は配下の通常 Issue / sub-issue 側で進め、Epic 親 Issue はスコープ、依存関係、進捗、完了条件の集約場所に限定する。

Epic 親 Issue には原則 `type:*` を付けない。Epic は複数 type の sub-issue を束ねることが自然であり、親 Issue に `type:*` を 1 つだけ選ばせると実態を歪める。親 Issue に配下の `type:*` をすべて付ける運用も、single-select 前提の skill 判定を壊すため採用しない。Epic 親 Issue は `epic` のみ、または `epic` + 非 `type:*` の meta ラベルで表現する。

Epic 親 Issue を close する前に、配下の sub-issue がすべて完了していること、Epic 親 Issue 本文の完了条件が満たされていること、残タスクが別 Issue として切り出されていることを確認する。

## 追加・変更手順

1. `.github/labels.yml` を編集（追加 / `name` 以外の更新）
2. ローカルで機械的妥当性を確認:

   ```bash
   pytest tests/test_labels_yml.py
   ```

3. PR を作成し main にマージ
4. `push` トリガーで `labels-sync.yml` が自動実行され、追加・更新が repo に反映される

> **`name` の変更は破壊的**: GitHub のラベル ID は `name` で同定される。`name` を変えると新規作成 + 古い名前は孤児化する。リネームは旧ラベル削除と既存 Issue/PR の付け替えを伴うため、別 Issue で計画的に実施する。

## 削除手順（手作業）

`labels-sync.yml` は **追加と更新のみ**。削除は誤削除リスクのため自動化していない。`labels.yml` から削除した上で:

```bash
gh label list --json name,color,description > labels-backup-$(date +%Y%m%d).json
gh label delete <name>
```

実行前に backup を取得し、PR 等で証跡を残すこと。

## 緊急時の手動 sync

```bash
# dry-run（差分確認のみ）
gh workflow run labels-sync.yml -f dry_run=true

# 本番実行
gh workflow run labels-sync.yml -f dry_run=false
```

## 配色: Catppuccin Mocha パレット

[Catppuccin Mocha](https://catppuccin.com/palette)（MIT License、hex 利用に attribution 不要）を採用。配色衝突を避けるためのポリシー:

- `type:feature` = Green / `type:bug` = Red は意味どおり。colorblind 配慮はテキストの `type:` プレフィックスで補完
- 警告系は `type:security` (Maroon) と `breaking-change` (Flamingo) で差別化
- `epic` は親 Issue の識別性を優先し、meta ラベル内で目立つ Mauve を使う
- meta 系のグレーは `duplicate` (Overlay0) → `invalid` (Surface2) → `wontfix` (Surface1) と段階的に暗くする

## bot 所有ラベルとの境界

[release-please](https://github.com/googleapis/release-please) は以下のラベルを **bot 自身が自動生成・管理** する。`labels.yml` の管理対象外（生成・削除に介入しない）:

- `autorelease: pending`
- `autorelease: tagged`
- `autorelease: snapshot`
- `autorelease: published`
- `release-please: force-run`

これらは bot のステートマシンであり、人間が `labels.yml` で管理しようとすると bot との競合状態が発生する。

`type:release` は **人間が起票するリリース関連 Issue / PR 専用**。release-please が作成する PR 自体には `type:release` を付けない。

## Dependabot 導入時の設定

将来 `.github/dependabot.yml` を導入する際は、`dependencies` ラベルが既に `labels.yml` で管理されているため、Dependabot のデフォルト自動生成と衝突しない。`dependabot.yml` 側で:

```yaml
updates:
  - package-ecosystem: "pip"
    directory: "/"
    labels:
      - "dependencies"
      - "type:chore"
```

の併用を推奨する（Dependabot 自体の導入は別 Issue）。

## 複数 `type:*` 付与ポリシー

**禁止**（single-select）。1 Issue / PR には 1 つの `type:*` のみを付与する。dev workflow と各スキル（`kaji-issue-create` / `kaji-issue-review-ready` / `kaji-issue-review-code`）は single-select 前提で分岐するため、複数付与はスキル動作の前提を崩す。

このルールは workflow で直接実行する通常 Issue / sub-issue に対して維持する。Epic 親 Issue は workflow 対象外の管理 Issue として扱うため、`type:*` を付けずに `epic` meta ラベルで識別する。

迷う場合の判断指針:

- `docs+test` 同時更新 → 主目的で 1 つ選ぶ。docs 中心なら `type:docs`、テストの整備が主目的なら `type:test`
- `feature` で破壊的変更を伴う場合 → `type:feature` を選び、直交 meta の `breaking-change` を併用する（`type:*` 同士の併用ではない）

## `type:security` の embargo 運用

- **公開済 CVE のみ** に付与する
- **embargo 中の脆弱性** は public Issue / PR に `type:security` を付けない（情報漏洩防止）
- 内部対応は private security advisory または別の private repo で進め、公開時に `type:security` を付与する

## drift 検知（週次 cron）

`labels-sync.yml` は毎週月曜 09:00 JST（UTC 0:00）に自動再同期する。手動で GitHub UI からラベルを編集した場合、次の cron 実行で `labels.yml` の定義に巻き戻る。手動編集は drift とみなして避けること。

## 参照

- 設計 RFC: [github-labels-standardization](../rfc/github-labels-standardization.md)
- 移植元 (kamo2): フル 66 ラベル体系 + automation/metrics 拡張
- Conventional Commits: <https://www.conventionalcommits.org/en/v1.0.0/>

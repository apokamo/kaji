---
description: 設計修正が適切に行われたかを確認する。新規指摘は修正による退行に限る（レビュー収束のため）。
name: issue-verify-design
---

# Issue Verify Design

> **重要**: このスキルは設計/修正を行ったセッションとは **別のセッション** で実行することを推奨します。
> 同一セッションで実行すると、設計時のバイアスが確認判断に影響する可能性があります。

設計修正後の確認を行います。

**重要**: このコマンドは「指摘事項が適切に修正されたか」と、その修正が持ち込んだ **修正による退行** だけを確認します。
修正とも前回の指摘とも関係のない新規指摘は判定に含めません。これはレビューサイクルの収束を保証するためです。

反論の判定・結果区分・退行の扱いの正本は [_shared/rebuttal.md](../_shared/rebuttal.md)。本 skill では
**修正による退行を判定に含める**（`RETRY`）。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/issue-fix-design` 後の修正確認 | ✅ 必須 |
| 新規レビューが必要な場合 | ❌ `/issue-review-design` を使用 |

**ワークフロー内の位置**: design → review-design → (fix → **verify**) → implement

## 入力

### ハーネス経由（コンテキスト変数）

**常に注入される変数:**

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照（GitHub では `#<issue_id>`） |
| `step_id` | str | 現在のステップ ID |

**条件付きで注入される変数:**

| 変数 | 型 | 条件 | 説明 |
|------|-----|------|------|
| `cycle_count` | int | サイクル内ステップのみ | 現在のイテレーション番号 |
| `max_iterations` | int | サイクル内ステップのみ | サイクルの上限回数 |

### 手動実行（スラッシュコマンド）

```
$ARGUMENTS = <issue_id>
```

### 解決ルール

コンテキスト変数 `issue_id` が存在すればそちらを使用。
なければ `$ARGUMENTS` の第1引数を `issue_id` として使用。

`issue_ref` はハーネス経由ではプロンプトに自動注入される（`prompt.py` 側で provider 別に整形）。手動実行時は `issue_id` から `#<issue_id>` を導出する。

## 前提知識の読み込み

以下のドキュメントを Read ツールで読み込んでから作業を開始すること。

1. **テスト規約**: `docs/dev/testing-convention.md`
2. **コーディング規約**: `docs/reference/python/python-style.md`
   - 必要に応じて `docs/reference/python/naming-conventions.md` /
     `type-hints.md` / `docstring-style.md` / `error-handling.md` /
     `logging.md` を追加読込
3. **開発ワークフロー**: `docs/dev/development_workflow.md`

## verify と review の違い

| 項目 | review | verify |
|------|--------|--------|
| 目的 | フルレビュー | 修正確認のみ |
| 新規指摘 | する | **修正による退行のみ**（判定に含める） |
| 確認範囲 | 設計全体 | 処置表の行と、修正差分 |
| 使用タイミング | 設計完了後 | fix 後 |

## 共通ルール

- [_shared/rebuttal.md](../_shared/rebuttal.md) — 処置表・反論の判定・結果区分・修正による退行の扱い（正本）
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール（§ 確認側での使い方）

## 実行手順

### Step 1: コンテキスト取得

1. [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) の手順に従い、Worktree の絶対パスを取得。

2. **前回の指摘内容を取得**:
   ```bash
   kaji issue view [issue_id] --comments
   ```
   最新の `step=fix-design` の修正報告（「設計修正報告」）の **処置表** と、その見出しにある入力コメント
   （最新の `step=review-design` または `step=verify-design` の `RETRY` コメントの残件表）を確認する
   （[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。処置表・版が欠けている場合は § 1.4 に従い
   該当行を `未解消 / 残存` とする。

   修正差分は処置表の版の行から `git -C [worktree_dir] diff <修正前 SHA>..<修正後 SHA> -- draft/design/` で見る
   （`HEAD~1` を基点にしない）。修正後 SHA が HEAD と異なる場合は「報告と実物の不一致」とする。

3. **現在の設計書を確認**:
   ```bash
   cat [worktree_dir]/draft/design/issue-[issue_id]-*.md
   ```

### Step 2: 修正確認

#### 2.1 処置表の行ごとの判定

残件表の行（ID）ごとに、処置表の行を [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 の 3 観点
（論理・技術・トレードオフ）で判定し、結果区分（`修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` /
`反論不採用 / 残存` / `一部採用`）で記録する。子 ID（`指摘 N.1` 等）は子ごとに判定する。

- `同意` の行: 修正が指摘意図を満たしているか。一次情報の追記を求められた場合は「参照情報（Primary Sources）」に
  検証可能な URL/パスがあるか（一次情報の内容自体の妥当性は次の `/issue-review-design` で行う）
- `反論` の行: 主張した条件と証跡・代わりの案・残るリスクを確かめる。反論を無視してはならない

#### 2.2 修正による退行の確認（判定に含める）

修正差分が新しく持ち込んだ `Must Fix` 相当の欠陥は **修正による退行** として、元の指摘と区別して `退行 N` の
番号で記録し、**判定に含める**（`RETRY`）。修正で変えた箇所の `Should Fix` 相当は報告に残すが差し戻しの理由にしない。

#### 2.3 無関係な新しい発見

前回の指摘とも修正とも関係のない発見は **判定に含めず**、
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § 確認側での使い方 に従って報告だけする。

### Step 3: 確認結果のコメント

**verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step verify-design --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `RETRY` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=verify-design status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step verify-design` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# 設計修正確認結果

## 処置表の判定

- 入力: <修正報告の URL>（入力の残件表: <URL>）
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` | (修正内容が指摘意図を満たしている根拠) |
| 指摘 2 | `反論採用 / 指摘撤回` | (論理・技術・トレードオフの判定) |
| 指摘 3 | `反論不採用 / 残存` | (満たさない観点と理由) |
| 退行 1 | （判定に含める） | (どの処置表の行の修正が持ち込んだか) |

## 残件表（Changes Requested の場合）

| ID | 要旨 | 根拠 | 由来 |
|----|------|------|------|
| 指摘 3 | (求める最小の修正) | (path と版) | `反論不採用 / 残存` |
| 退行 1 | (欠陥の内容) | (処置表の行・path と版) | `退行` |

## 判定外の観察（参考情報）

> **注意**: 以下は前回の指摘とも修正とも関係のない発見で、今回の判定には影響しません。

| 発見事項 | 重要度 | 推奨対応 |
|----------|--------|----------|
| (問題の概要) | 高/中/低 | 別Issue起票 / 次フェーズで対応 / 将来検討 |

## 判定

[ ] Approve (実装着手可)
[ ] Changes Requested (再修正が必要)

## 次のステップ

(Approve の場合)
\`/issue-implement [issue_id]\` で実装を開始してください。

(Changes Requested の場合)
\`/issue-fix-design [issue_id]\` で再度修正してください。
EOF
```

### Step 4: 完了報告

以下の形式で報告してください:

```
## 設計修正確認完了

| 項目 | 値 |
|------|-----|
| Issue | [issue_ref] |
| 判定 | Approve / Changes Requested |

### 次のステップ

- Approve: `/issue-implement [issue_id]` で実装開始
- Changes Requested: `/issue-fix-design [issue_id]` で再修正
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること:

```
---VERDICT---
status: PASS
reason: |
  修正が適切に行われている
evidence: |
  全 Must Fix 項目の修正を確認
suggestion: |
---END_VERDICT---
```

**重要**: verdict は **stdout にそのまま出力** すること。Issue コメントや Issue 本文更新とは別に、最終的な verdict ブロックは stdout に残す。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | Approve（全行が `修正済み` または `反論採用 / 指摘撤回` で、修正による退行が無い） |
| RETRY | `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の残りが 1 件以上、または修正による退行が 1 件以上 |
| ABORT | 重大な問題 |

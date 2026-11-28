---
description: コード修正が適切に行われたかを確認する。新規指摘は行わない（修正による退行は記録・報告だけ。レビュー収束のため）。
name: issue-verify-code
---

# Issue Verify Code

> **重要**: このスキルは実装/修正を行ったセッションとは **別のセッション** で実行することを推奨します。
> 同一セッションで実行すると、実装時のバイアスが確認判断に影響する可能性があります。

コード修正後の確認を行います。

**重要**: このコマンドは「指摘事項が適切に修正されたか」のみを判定します。
**新規の指摘は判定に含めません**。これはレビューサイクルの収束を保証するためです。

反論の判定・結果区分・退行の扱いの正本は [_shared/rebuttal.md](../_shared/rebuttal.md)。本 skill では
**修正による退行は記録・報告だけ**とし、verdict に含めない（報告の「判定外の観察」に残し、後段の
`/i-dev-final-check` が前段証跡の走査で読む）。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/issue-fix-code` 後の修正確認 | ✅ 必須 |
| 新規レビューが必要な場合 | ❌ `/issue-review-code` を使用 |

**ワークフロー内の位置**: implement → review-code → (fix → **verify**) → i-dev-final-check → i-pr → close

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

1. **開発ワークフロー**: `docs/dev/development_workflow.md`
2. **テスト規約**: `docs/dev/testing-convention.md`
3. **Python スタイル**: `docs/reference/python/python-style.md`（必要に応じて他の `docs/reference/python/*.md` も追加読込）

## verify と review の違い

| 項目 | review | verify |
|------|--------|--------|
| 目的 | フルレビュー | 修正確認のみ |
| 新規指摘 | する | **しない**（修正による退行は記録・報告だけ） |
| 確認範囲 | コード全体 | 処置表の行と、修正差分 |
| 使用タイミング | 実装完了後 | fix 後 |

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
   最新の `step=fix-code` の修正報告（「レビュー指摘への対応報告」）の **処置表** と、その見出しにある入力コメント
   （最新の `step=review-code` または `step=verify-code` の `RETRY` コメントの残件表）を確認する
   （[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。処置表・版が欠けている場合は § 1.4 に従い
   該当行を `未解消 / 残存` とする。

3. **Baseline artifact の確認**:
   [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md) に従い固定 path の artifact を確認する。
   regression 判定は `python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare` を使い、
   `verdict: ok`、regression 0 件を必須とする。Issue コメントは正本として検索しない。

4. **修正差分を確認**: 処置表の版の行（修正前 SHA → 修正後 SHA）を基点にする（直前 1 commit を基点にしない）。
   ```bash
   cd [worktree_dir] && git diff <修正前 SHA>..<修正後 SHA>
   ```
   同じ SHA（全件反論で commit なし）なら差分なし。修正後 SHA が HEAD と異なる場合は「報告と実物の不一致」とし、
   該当行を `未解消 / 残存` とする。

### Step 2: 修正確認

#### 2.1 処置表の行ごとの判定

残件表の行（ID）ごとに、処置表の行を [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 の 3 観点
（論理・技術・トレードオフ）で判定し、結果区分（`修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` /
`反論不採用 / 残存` / `一部採用`）で記録する。子 ID（`指摘 N.1` 等）は子ごとに判定する。

- `同意` の行: 修正が指摘意図を満たしているか
- `反論` の行: 主張した条件と証跡・代わりの案・残るリスクを確かめる。反論を無視してはならない

#### 2.2 修正による退行（記録・報告だけ）

修正差分が新しく持ち込んだ `Must Fix` 相当の欠陥は **修正による退行** として `退行 N` の番号で記録するが、
**記録・報告だけ**にして verdict に含めない（残件表にも載せない）。報告の「判定外の観察」に、どの処置表の行の
修正が持ち込んだかと path・版を書く。`/i-dev-final-check` がそれを読み、完了条件・品質ゲートに触れるかを判定する。

#### 2.3 無関係な新しい発見

前回の指摘とも修正とも関係のない発見は **判定に含めず**、
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § 確認側での使い方 に従って報告だけする。

### Step 3: 確認結果のコメント

**verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step verify-code --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `RETRY` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=verify-code status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step verify-code` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify-code --verdict-status <STATUS> \
  --body-file - <<'EOF'
# コード修正確認結果

## 処置表の判定

- 入力: <修正報告の URL>（入力の残件表: <URL>）
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` | (修正内容が指摘意図を満たしている根拠) |
| 指摘 2 | `反論採用 / 指摘撤回` | (論理・技術・トレードオフの判定) |
| 指摘 3 | `未解消 / 残存` | (修正が不十分な具体的理由) |

## 残件表（Changes Requested の場合）

| ID | 要旨 | 根拠 | 由来 |
|----|------|------|------|
| 指摘 3 | (求める最小の修正) | (path と版) | `未解消 / 残存` |

## 判定外の観察（参考情報）

> **注意**: 以下は今回の判定には影響しません。修正による退行（`退行 N`）と、前回の指摘とも修正とも関係のない発見を記録します。

| ID / 発見事項 | 種別 | 根拠 | 推奨対応 |
|---------------|------|------|----------|
| 退行 1: (欠陥の内容) | 修正による退行 | (処置表の行・path と版) | i-dev-final-check で判定 |
| (問題の概要) | 無関係な発見 | (path) | 別 Issue 起票 / 将来検討 |

## 判定

[ ] Approve (i-dev-final-check へ進む)
[ ] Changes Requested (再修正が必要)

## 次のステップ

(Approve の場合)
`/i-dev-final-check [issue_id]` で最終チェックを実施してください。

(Changes Requested の場合)
`/issue-fix-code [issue_id]` で再度修正してください。
EOF
```

### Step 4: 完了報告

```
## コード修正確認完了

| 項目 | 値 |
|------|-----|
| Issue | [issue_ref] |
| 判定 | Approve / Changes Requested |

### 次のステップ

- Approve: `/i-dev-final-check [issue_id]` で最終チェック
- Changes Requested: `/issue-fix-code [issue_id]` で再修正
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること:

---VERDICT---
status: PASS
reason: |
  修正が適切に行われている
evidence: |
  全 Must Fix 項目の修正を確認
suggestion: |
---END_VERDICT---

**重要**: verdict は **stdout にそのまま出力** すること。Issue コメントや Issue 本文更新とは別に、最終的な verdict ブロックは stdout に残す。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | Approve（全行が `修正済み` または `反論採用 / 指摘撤回`。修正による退行は判定に含めない） |
| RETRY | `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の残りが 1 件以上 |
| ABORT | 重大な問題 |

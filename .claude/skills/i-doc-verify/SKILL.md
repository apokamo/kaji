---
description: docs review の指摘が適切に修正されたかを確認する。新規指摘は修正による退行に限る。
name: i-doc-verify
---

# I Doc Verify

> **重要**: このスキルは更新/修正を行ったセッションとは別のセッションで実行することを推奨します。

docs 修正後の確認を行う。
**前回の指摘（残件表）と、修正による退行だけを判定する。** 前回の指摘とも修正とも関係のない発見は判定に含めない。

反論の判定・結果区分・退行の扱いの正本は [_shared/rebuttal.md](../_shared/rebuttal.md)。本 skill では
**修正による退行を判定に含める**（`RETRY`）。無関係な発見は
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § 確認側での使い方 に従って報告だけする。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `i-doc-fix` 後の確認 | ✅ 必須 |

**ワークフロー内の位置**: review-doc → fix-doc → **verify-doc** → i-doc-final-check → i-pr

## 入力

### ハーネス経由（コンテキスト変数）

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照（GitHub では `#<issue_id>`） |
| `step_id` | str | 現在のステップ ID |
| `cycle_count` | int | 現在のイテレーション |
| `max_iterations` | int | 上限回数 |
| `previous_verdict` | str | 前ステップの verdict |

### 手動実行（スラッシュコマンド）

```
$ARGUMENTS = <issue_id>
```

### 解決ルール

コンテキスト変数 `issue_id` が存在すればそちらを使用。
なければ `$ARGUMENTS` の第1引数を `issue_id` として使用。

`issue_ref` はハーネス経由ではプロンプトに自動注入される（`prompt.py` 側で provider 別に整形）。手動実行時は `issue_id` から `#<issue_id>` を導出する。

## 前提知識の読み込み

1. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
2. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
3. [_shared/rebuttal.md](../_shared/rebuttal.md)

## 実行手順

1. 最新の `step=doc-fix` の修正報告の **処置表** と、その見出しにある入力コメント（最新の `step=doc-review` または
   `step=doc-verify` の `RETRY` コメントの残件表）を確認する（[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。
   修正差分は処置表の版の行から `git -C [worktree_dir] diff <修正前 SHA>..<修正後 SHA>` で見る。修正後 SHA が HEAD と
   異なる場合は「報告と実物の不一致」とする。処置表・版が欠けている場合は § 1.4 に従い該当行を `未解消 / 残存` とする
2. 処置表の行ごとに [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 の 3 観点（論理・技術・トレードオフ）で判定し、
   結果区分（`修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` / `反論不採用 / 残存` / `一部採用`）で記録する。
   `反論` の行（従来の「見送り」）も無視せず判定する。子 ID（`指摘 N.1` 等）は子ごとに判定する
3. 必要最小限で根拠となる実装 / docs / workflow / AGENTS.md / CLAUDE.md を再確認し、修正差分が新しく持ち込んだ
   `Must Fix` 相当の欠陥を **修正による退行**（`退行 N`）として記録する。退行は **判定に含める**
4. 変更ファイルに絞ったリンクチェック結果を確認:
   ```bash
   cd [worktree_dir] && python3 scripts/check_doc_links.py [changed-markdown-files...]
   ```
5. 前回の指摘とも修正とも関係のない発見は今回の判定には含めず、「判定外の観察」に報告だけする
6. 結果を Issue にコメント

   **verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step doc-verify --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `RETRY` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=doc-verify status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step doc-verify` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。末尾の `---VERDICT---` ブロックの status も `<STATUS>` と同じ値にする。

   ```bash
   kaji issue comment [issue_id] --commit \
     --verdict-step doc-verify --verdict-status <STATUS> \
     --body-file - <<'EOF'
   # docs 修正確認結果

   ## 処置表の判定

   - 入力: <修正報告の URL>（入力の残件表: <URL>）
   - 版: 修正前 <SHA> → 修正後 <SHA>

   | 指摘 | 結果 | 理由 |
   |------|------|------|
   | 指摘 1 | `修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` / `反論不採用 / 残存` / `一部採用` | (確認した根拠) |
   | 退行 1 | （判定に含める） | (どの処置表の行の修正が持ち込んだか) |

   ## 残件表（RETRY の場合）

   | ID | 要旨 | 根拠 | 由来 |
   |----|------|------|------|
   | 指摘 N / 退行 N | (求める最小の修正) | (path と版) | (結果区分 / `退行`) |

   ## リンクチェック結果

   (手順 4 の `check_doc_links.py` の出力)

   ## 判定外の観察（参考情報。判定には含めない）

   - (なければ「なし」)

   ---VERDICT---
   status: <STATUS>
   reason: |
     (判定理由)
   evidence: |
     (具体的根拠)
   suggestion: |
     (次のアクション)
   ---END_VERDICT---
   EOF
   ```

## Verdict 出力

```text
---VERDICT---
status: PASS
reason: |
  前回の docs review 指摘は適切に修正されている
evidence: |
  処置表の全行が 修正済み または 反論採用 / 指摘撤回 で、修正による退行は無い
suggestion: |
---END_VERDICT---
```

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 全行が `修正済み` または `反論採用 / 指摘撤回` で、修正による退行が無い |
| RETRY | `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の残りが 1 件以上、または修正による退行が 1 件以上 |
| ABORT | 継続が危険 |

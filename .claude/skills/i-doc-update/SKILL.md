---
description: docs-only の更新を行う。コードやテストは変更せず、現行実装・CLI・運用方針との整合を確認しながら docs を修正する。
name: i-doc-update
---

# I Doc Update

ドキュメント修正専用のスキル。
このスキルの目的は **ドキュメントのみを更新すること** である。コード、設定、テストは変更しない。
ただし、docs の記述が現行実装や運用方針と矛盾していないかは厳格に確認する。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| docs-only Issue の主作業 | ✅ 必須 |
| コード変更を伴う Issue | ❌ `issue-implement` / `i-dev-final-check` を使用 |

**ワークフロー内の位置**: review-ready → start → **update-doc** → review-doc → (fix-doc → verify-doc) → i-doc-final-check → i-pr → close

## 入力

### ハーネス経由（コンテキスト変数）

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照（GitHub では `#<issue_id>`） |
| `step_id` | str | 現在のステップ ID |

### 手動実行（スラッシュコマンド）

```
$ARGUMENTS = <issue_id>
```

### 解決ルール

コンテキスト変数 `issue_id` が存在すればそちらを使用。
なければ `$ARGUMENTS` の第1引数を `issue_id` として使用。

`issue_ref` はハーネス経由ではプロンプトに自動注入される（`prompt.py` 側で provider 別に整形）。手動実行時は `issue_id` から `#<issue_id>` を導出する。

## 前提知識の読み込み

1. [docs/dev/development_workflow.md](../../../docs/dev/development_workflow.md)
2. [docs/dev/docs_maintenance_workflow.md](../../../docs/dev/docs_maintenance_workflow.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`
6. `README.md`
7. 変更対象 docs と関連する実装、workflow、設計書、運用ドキュメント

## ガードレール

- コード、設定、テストは変更しない
- 事実確認のための read / search / 最小限のコマンド確認は許可
- `make verify-docs` による全体確認は許可
- docs だけでは解決できない不整合を見つけた場合は `ABORT`

## 実行手順

### Step 1: Worktree 情報の取得

[_shared/worktree-resolve.md](../_shared/worktree-resolve.md) の手順に従い、
Worktree の絶対パスを取得すること。以降のステップではこのパスを使用する。

### Step 2: 設計書と Issue の確認

1. Issue 本文とコメントを確認
2. 設計書を確認（docs-only 運用では設計書は任意。存在する場合のみ参照する）:
   ```bash
   # 設計書が存在する場合のみ表示。マッチが無くても失敗しない
   shopt -s nullglob
   files=([worktree_dir]/draft/design/issue-[issue_id]-*.md)
   if (( ${#files[@]} > 0 )); then
     cat "${files[@]}"
   else
     echo "[i-doc-update] no draft design file for issue [issue_id] (skipping)"
   fi
   ```
3. 変更対象 docs と expected outcome を整理

4. final-check の差し戻しから再入したかを判定する（正本: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1・§ 6）。
   最新の `step=final-check status=BACK` marker の後に `step=doc-update status=PASS` marker が無ければ、差し戻しは開いている。

```bash
# rebuttal: doc-update-reentry
# body 1 行目全体を CLI の marker 文法（kaji_harness/providers/markers.py）で照合する（後ろに文字が続く行は marker でない）。
# metadata のキーが重複する行も、CLI の parse_kaji_verdict_marker と同じく marker でない。
# 取得（kaji issue view）と jq は別々に終了状態を見る。どちらかが失敗したら REENTRY は空のまま（下で ABORT）
REENTRY=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    REENTRY=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body | marker]
      | to_entries
      | (map(select(.value.step == "final-check" and .value.status == "BACK")) | last | .key // -1) as $back
      | (map(select(.value.step == "doc-update" and .value.status == "PASS")) | last | .key // -1) as $done
      | if $back < 0 then "none" elif $back > $done then "open" else "closed" end
') || REENTRY=""
fi
if [ -z "$REENTRY" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  final-check の差し戻しからの再入を判定できない（kaji issue view / jq の失敗）。
evidence: |
  kaji issue view [issue_id] --json comments | jq ... の評価に失敗し REENTRY が空文字になった。
  差し戻しが開いているか不明のまま通常フローへ進むと、処置表（_shared/rebuttal.md § 1）を作らずに進んでしまう。
suggestion: |
  kaji CLI と GitHub API の接続を確認し、/i-doc-update を再実行する。
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# open → final-check の差し戻しが開いている（処置表を作る）。none / closed → 通常の docs 更新
```

   - **`open`**: 最新の `step=final-check status=BACK` コメントの残件表を入力に処置表を作る。`反論` の行は直さない。
     処置表は Step 7 のコメントに載せる。
   - **`none` / `closed`**: 通常の docs 更新として進める（処置表は不要）。

### Step 3: 整合性監査

[docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
の 3 観点（事実整合性・実装整合性・運用整合性）に沿って、最低限以下を確認する。

- `docs/` の記述が現行コードと矛盾していないか
- `AGENTS.md` / `CLAUDE.md` のコマンド、禁止事項、運用ルールと矛盾しないか
- `docs/dev/development_workflow.md` と workflow/skill 構成が一致しているか
- links、参照パス、コマンド例が壊れていないか

### Step 4: docs 更新

必要なドキュメントだけを更新する。

### Step 5: 全体リンクチェック

初回に以下を実行し、既存 docs 全体の状態を確認する。

```bash
cd [worktree_dir] && source .venv/bin/activate && make verify-docs
```

- 今回の変更と無関係な既存エラーは、この Issue で無理に解消しない
- 無関係な既存エラーは別 Issue を作成して追跡する
- 全体チェック結果が大量エラーでレビュー可能性を損なう場合は、結果把握後に変更ファイル中心の確認へ切り替える

### Step 6: コミット

```bash
cd [worktree_dir] && git add docs/ README.md .kaji/wf/ .claude/skills/ .agents/skills/ && git commit -m "docs: update for [issue_ref]"
```

必要に応じて変更対象パスを絞ってよい。

### Step 7: Issue コメント

**verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step doc-update --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=doc-update status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step doc-update` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step doc-update --verdict-status <STATUS> \
  --body-file - <<'EOF'
## docs-only 更新完了

### 更新内容

- (更新したドキュメント)
- (関連 workflow / skill)

### 整合確認

- 実装 / workflow / 既存 docs / AGENTS.md / CLAUDE.md との整合を確認
- `make verify-docs` による初回全体リンクチェックを実施

### 処置表（final-check の差し戻しから再入した場合のみ）

(Step 2 で `open` の場合。書式は `_shared/rebuttal.md` § 1.1。該当しなければこの節を削除する)

- 入力: <final-check BACK コメントの URL>
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 処置 | 理由 | 証跡 |
|------|------|------|------|
| 指摘 1: (要旨) | 同意 / 反論 | (理由) | (変えた場所と版 / 証跡・代わりの案・残るリスク) |

### 次のステップ

`/i-doc-review [issue_id]` でレビューを実施してください。
EOF
```

## Verdict 出力

```text
---VERDICT---
status: PASS
reason: |
  docs-only の更新を完了した
evidence: |
  対象ドキュメントと関連 workflow/skills を更新し、現行実装・CLI・運用方針との整合を確認した
suggestion: |
---END_VERDICT---
```

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | docs 更新完了 |
| ABORT | docs だけでは安全に対処できない |

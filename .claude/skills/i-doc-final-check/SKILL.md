---
description: docs-only workflow 向けの最終チェック。docs 整合と Issue 状態を確認し、PR に進めるか判定する。
name: i-doc-final-check
---

# I Doc Final Check

docs-only workflow の PR 前最終ゲート。
現行実装、CLI、運用方針、workflow 定義との整合を確認し、docs-only として PR に進めるかを判定する。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/i-doc-review` または `/i-doc-verify` で Approve 後 | ✅ 必須 |

**ワークフロー内の位置**: i-doc-update → i-doc-review → **i-doc-final-check** → i-pr → close

## 入力

### ハーネス経由（コンテキスト変数）

**常に注入される変数:**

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

1. [docs/dev/docs_maintenance_workflow.md](../../../docs/dev/docs_maintenance_workflow.md)
2. [docs/dev/workflow_completion_criteria.md](../../../docs/dev/workflow_completion_criteria.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`

## 実施内容

1. worktree と branch を解決する
1.5. 前回の差し戻しを確認し、これから返す `BACK` が何回目かを数える（後述 Step 1.5 詳細）
2. docs / workflow / skill 参照の整合を確認する
3. links、コマンド例、導線の整合を確認する（`make verify-docs`）
4. Issue 本文の完了条件を照合し、`### ワークフロー完了後の確認項目` を除く充足状態を更新する
5. Issue に最終チェック結果をコメントする（verdict marker 付き。下記 Step 5 詳細）

## Step 1.5 詳細: 前回の差し戻しの確認

final-check の差し戻しの決まりは [_shared/rebuttal.md](../_shared/rebuttal.md) § 6 を正本とする。
確認・判定（Step 2 以降）に入る前に、この Issue で final-check がすでに返した `BACK` 系の回数を数える。
数えるのは body 1 行目が `step=final-check` の `BACK` 系 marker のコメントだけで、`RETRY` による再実行は回数に数えない。

```bash
# rebuttal: final-check-back-count
# body 1 行目全体を CLI の marker 文法（kaji_harness/providers/markers.py）で照合する（後ろに文字が続く行は marker でない）。
# metadata のキーが重複する行も、CLI の parse_kaji_verdict_marker と同じく marker でない。
# 取得（kaji issue view）と jq は別々に終了状態を見る。どちらかが失敗したら PRIOR は空のまま（下で ABORT）
PRIOR=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    PRIOR=$(printf '%s\n' "$COMMENTS_JSON" | jq '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | .step == "final-check" and (.status | IN("BACK", "BACK_DESIGN", "BACK_IMPLEMENT")))]
      | length
') || PRIOR=""
fi
if [ -z "$PRIOR" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  final-check の BACK 回数を数えられない（kaji issue view / jq の失敗）。
evidence: |
  kaji issue view [issue_id] --json comments | jq ... の評価に失敗し PRIOR が空文字になった。
  回数不明のまま 1 回目として扱うと、2 回目以降の理由の制限（_shared/rebuttal.md § 6）を外してしまう。
suggestion: |
  kaji CLI と GitHub API の接続を確認し、final-check を再実行する。
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# PRIOR == 0 → これから返す BACK 系は 1 回目（理由を制限しない）
# PRIOR >= 1 → これから返す BACK 系は 2 回目以降（理由を 3 つに限る）
```

- **`PRIOR == 0`**: これから返す `BACK` は 1 回目であり、理由を制限しない（初回実行か `RETRY` による再実行かを問わない）。
- **`PRIOR >= 1`**: 次を行う。
  1. 直近の自分の `BACK` コメント（前回の差し戻し）の残件表と、その後の `step=doc-update status=PASS` marker
     コメント（差し戻しを消費した対応報告）の処置表を読む。
  2. 処置表の各行を `_shared/rebuttal.md` § 4 の 3 観点で判定し、結果区分を報告の「前回の差し戻しへの判定」に記録する。
     処置表が無い場合は、差分で判定せず前回の指摘をすべて閉じていないものとして扱う（`_shared/rebuttal.md` § 1.4）。
     版の照合は `_shared/rebuttal.md` § 1.3 の final-check の規則に従う。差し戻し先 step の後の review・実装・修正の
     commit で HEAD は進むため、修正後 SHA が HEAD の ancestor であればよく、HEAD との一致は求めない。
     `git diff <修正後 SHA>..HEAD` で同じ箇所が元に戻っていないことも確かめる。
  3. これから返す `BACK` は 2 回目以降であり、理由を次の 3 つに限る。
     1. まだ満たしていない完了条件
     2. 前回の指摘のうち閉じていないもの（`未解消 / 残存`、`反論不採用 / 残存`、`一部採用` の残り）
     3. 直前の修正による退行
  4. それ以外の発見は `Should Fix` または判定外の観察として報告に残し、`BACK` の理由にしない。
- **`RETRY` の扱い**: final-check 内で閉じる修正のための `RETRY` は、回数に数えず、理由も制限しない。
- `BACK` を返す報告は、次の修正側（`i-doc-update`）が読む残件表（`_shared/rebuttal.md` § 1.2）を必ず持つ。

## Step 3 詳細: リンク整合性

```bash
cd [worktree_dir] && source .venv/bin/activate && make verify-docs
```

exit 0 必須。`verify-docs` の検査対象には root `AGENTS.md` も含まれる。

## Step 4 詳細: Issue 本文の完了条件更新

Issue 本文に `## 完了条件` セクション（チェックボックス形式）がある場合:

`### ワークフロー完了後の確認項目` は PASS 判定と本文更新の対象外とする。

### PASS の場合

同サブセクションより前にある workflow 内完了条件のチェックボックスだけを `[x]` に更新する。
事後確認のチェックボックスは `[ ]` のまま維持する。

一時ファイルの置き場 `[skill_tmp_dir]` は、本文を取得する前に
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) で 1 回だけ解決する。
解決に失敗した場合（終了コードが非 0、または出力が空）は本文を編集せず `ABORT` とする。

```bash
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"
# 確認済み条件を [x] に変更
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

### BACK の場合

チェックボックスは `[ ]` のまま残す。コメントで未充足条件と戻し先を明示し、残件表（`_shared/rebuttal.md` § 1.2）を載せる。

### RETRY の場合

本文更新は行わない（軽微修正後に再実行するため）。

## Step 5 詳細: 最終チェック結果のコメント

status に関わらず（PASS / RETRY / BACK / ABORT のいずれでも）1 コメントにまとめて投稿する。
`--verdict-step final-check --verdict-status <STATUS>` は常に付ける（`<STATUS>` は下記 Verdict 出力で返す
status と一致させる）。1 行目の verdict marker は `kaji issue comment` が付与する
（[shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § verdict マーカー契約）。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step final-check --verdict-status <STATUS> \
  --body-file - <<'EOF'
## docs 最終チェック結果

### 確認結果

- docs / workflow / skill 参照の整合: (結果)
- `make verify-docs`: (終了状態)
- 完了条件: (充足状況。`### ワークフロー完了後の確認項目` は対象外)
- Issue 本文更新: (PASS: 更新済み / それ以外: 未更新)

### 前回の差し戻しへの判定

(Step 1.5 で `PRIOR >= 1` の場合のみ。`PRIOR == 0` なら「なし（1 回目）」と書く)

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` / `反論不採用 / 残存` / `一部採用` | (3 観点の判定) |

### 未充足条件・戻し先

(BACK / RETRY / ABORT の場合のみ。未充足条件と戻し先・再実行条件を明示する。BACK の場合は 1 回目 / 2 回目以降を書く)

### 残件表

(BACK と RETRY の場合。`_shared/rebuttal.md` § 1.2。RETRY は BACK の回数に数えない)

| ID | 要旨 | 根拠 | 由来 |
|----|------|------|------|
| 指摘 1 | (求める最小の修正) | (path と版) | 初回 / (結果区分) / 退行 |

### 判定外の観察

(2 回目以降の BACK 理由にしない発見、Should Fix。無ければ「なし」)

(末尾に、下記「Verdict 出力」で返す内容と同じ verdict block を `---VERDICT---` / `---END_VERDICT---` で囲んで付ける)
EOF
```

## Verdict 出力

```text
---VERDICT---
status: PASS
reason: |
  docs-only workflow の最終チェックを完了し、PR に進める状態を確認した
evidence: |
  make verify-docs 通過、事後確認を除く workflow 内完了条件充足、Issue 本文更新済み
suggestion: |
---END_VERDICT---
```

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | PR に進める（事後確認を除く workflow 内完了条件がすべて充足、本文更新済み） |
| RETRY | final-check 文脈で閉じる軽微修正後に再実行する |
| BACK | docs 更新フェーズに戻す（未充足条件と戻し先を明示）。2 回目以降（Step 1.5 で `PRIOR >= 1`）は理由を `_shared/rebuttal.md` § 6 の 3 つに限る |
| ABORT | docs だけでは解決できない、または Step 1.5 の回数の取得失敗 |

> `RETRY` による再実行は `BACK` の回数に数えず、`RETRY` の理由は制限しない。

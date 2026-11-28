---
description: レビュー指摘事項に対し、技術的妥当性を検討した上で修正対応（または反論）を行う
name: issue-fix-code
---

# Issue Fix Code

実装に対するレビュー指摘事項に基づき、修正対応を行います。
指摘を盲目的に受け入れるのではなく、技術的な妥当性を検討し、必要な修正と反論を使い分けます。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/issue-review-code` で Changes Requested 後 | ✅ 必須 |
| 人間からのレビューコメントへの対応 | ✅ 使用可 |

**ワークフロー内の位置**: implement → review-code → (**fix** → verify) → i-dev-final-check → i-pr → close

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
| `previous_verdict` | str | `resume` 指定ステップ | 前ステップの verdict |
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

## 共通ルール

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール
- [_shared/rebuttal.md](../_shared/rebuttal.md) — 処置表・反論の条件・残件表の受け渡し（反論の扱いの正本）

## 実行手順

### Step 1: コンテキスト取得

1. [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) の手順に従い、Worktree の絶対パスを取得。

2. **入力（残件表）の取得**: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2 に従い、body 1 行目が
   `step=review-code` または `step=verify-code` の marker 付き `RETRY` コメントのうち **最新の 1 件** の
   残件表だけを入力にする（それより前の報告は読まない。verify-code の退行は判定外のため残件表に載らない）。
   `previous_verdict`（ハーネス経由）は参考にとどめ、入力の正本はこのコメントとする。

```bash
# rebuttal: fix-input
# body 1 行目全体を CLI の marker 文法（kaji_harness/providers/markers.py）で照合する（後ろに文字が続く行は marker でない）。
# metadata のキーが重複する行も、CLI の parse_kaji_verdict_marker と同じく marker でない。
# 取得（kaji issue view）と jq は別々に終了状態を見る。どちらかが失敗したら INPUT は空のまま（下で ABORT）
INPUT=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    INPUT=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | (.step == "review-code" or .step == "verify-code") and .status == "RETRY")]
      | if length == 0 then "NONE" else (last | .body) end
') || INPUT=""
fi
if [ -z "$INPUT" ] || [ "$INPUT" = "NONE" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  修正の入力（review-code / verify-code の RETRY コメント）を特定できない。
evidence: |
  kaji issue view [issue_id] --json comments | jq ... が失敗した、または該当する marker 付き RETRY コメントが無い。
suggestion: |
  kaji CLI と GitHub API の接続、および review-code / verify-code の RETRY コメントの有無を確認し、再実行する。
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
```

   修正開始時の HEAD を修正前 SHA として控える（処置表の版。§ 1.1）。

3. **現状把握**:

   指摘されている該当コード周辺を確認。

### Step 2: 対応方針の検討

残件表の行ごとに**1つずつ** `同意` か `反論` を決め、[_shared/rebuttal.md](../_shared/rebuttal.md) に従い処置表を作る。

- 処置表の書式・版・子 ID の分割: § 1.1 / § 1.2
- 反論してよい条件: § 2（条件に当たらない反論はしない）
- `反論` の行に書くこと: § 3
- 人の判断が要る指摘（未決の one-way door を含む）は反論にせず `ABORT` で返す

### Step 3: 修正の実行

1. **コード修正**:
   `同意` の行だけコードを修正する。`反論` の行は修正しない

2. **品質チェック（コミット前必須）**:

   以下を実行し、**すべての基準をクリアするまでコミットしてはならない**。失敗した場合は原因を修正して再実行すること。
   AGENTS.md の pre-commit 契約（`make check`）と等価。artifact が `known_failures` の場合は
   pytest を deterministic `--compare` に置換して分離する。

   #### 3.1 Lint / Format / 型チェック（exit 0 必須）

   ```bash
   cd [worktree_dir] && source .venv/bin/activate && ruff check kaji_harness/ tests/ experiments/ && ruff format --check kaji_harness/ tests/ experiments/ && mypy kaji_harness/
   ```

   > `ruff format --check` は非破壊 gate（`make check` と等価）。整形差分で FAIL
   > した場合は `make fmt`（または `ruff format kaji_harness/ tests/`）で整形し、
   > 生じた差分をコミット対象に含めてから再チェックすること。

   #### 3.2 テスト実行

   ```bash
   cd [worktree_dir] && source .venv/bin/activate && python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare
   ```

   合否判定は `issue-implement` Step 7b と同一とし、`verdict: ok`、regression 0 件を必須とする。
   artifact / stale 判定の正本は [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md)。

### Step 4: コミット

```bash
cd [worktree_dir] && git add . && git commit -m "fix: address review feedback for [issue_ref]"
```

すべての行が `反論` で差分が無い場合は commit を作らない（処置表の版は修正前と修正後に同じ SHA を書く）。

### Step 5: 結果報告

Issueにコメントします:

**verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step fix-code --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=fix-code status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step fix-code` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-code --verdict-status <STATUS> \
  --body "$(cat <<'EOF'
# レビュー指摘への対応報告

レビューありがとうございます。以下の通り検討・対応を行いました。

### 処置表

- 入力: <入力にした残件表のコメント URL>
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 処置 | 理由 | 証跡 |
|------|------|------|------|
| 指摘 1: (要旨) | 同意 | (なぜ直すか) | (path:line、commit SHA) |
| 指摘 2: (要旨) | 反論 | 条件 N | 証跡: … 代わりの案: … 残るリスク: … |

## 品質チェック結果

```
(ruff check + ruff format --check + mypy + pytest の出力をそのまま貼り付け)
```

## 次のステップ

`/issue-verify-code [issue_id]` で修正確認をお願いします。
EOF
)"
```

### Step 6: 完了報告

```
## コード修正完了

| 項目 | 値 |
|------|-----|
| Issue | [issue_ref] |
| 同意 | N 件 |
| 反論 | M 件 |

### 次のステップ

`/issue-verify-code [issue_id]` で修正確認を実施してください。
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること:

---VERDICT---
status: PASS
reason: |
  修正完了
evidence: |
  残件表の全行を処置表に載せた（同意は修正、反論は _shared/rebuttal.md に従う）
suggestion: |
---END_VERDICT---

**重要**: verdict は **stdout にそのまま出力** すること。Issue コメントや Issue 本文更新とは別に、最終的な verdict ブロックは stdout に残す。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 修正完了 |
| ABORT | 修正不可能 |

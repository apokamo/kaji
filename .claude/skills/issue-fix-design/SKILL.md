---
description: 設計レビューの指摘事項に基づき、設計ドキュメントを修正または議論する。
name: issue-fix-design
---

# Issue Fix Design

設計レビューで指摘された内容に対し、論理的な妥当性を検討した上で、設計ドキュメントを更新します。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/issue-review-design` で Changes Requested 後 | ✅ 必須 |
| 一次情報の記載を求められた後 | ✅ 必須 |

**ワークフロー内の位置**: design → review-design → (**fix** → verify) → implement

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

1. **テスト規約**: `docs/dev/testing-convention.md`
2. **コーディング規約**: `docs/reference/python/python-style.md`
   - 必要に応じて `docs/reference/python/naming-conventions.md` /
     `type-hints.md` / `docstring-style.md` / `error-handling.md` /
     `logging.md` を追加読込
3. **開発ワークフロー**: `docs/dev/development_workflow.md`

## 共通ルール

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール
- [_shared/rebuttal.md](../_shared/rebuttal.md) — 処置表・反論の条件・残件表の受け渡し（反論の扱いの正本）

## 実行手順

### Step 1: コンテキスト取得

1. [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) の手順に従い、Worktree の絶対パスを取得。

2. **入力（残件表）の取得**: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2 に従い、body 1 行目が
   `step=review-design` または `step=verify-design` の marker 付き `RETRY` コメントのうち **最新の 1 件** の
   残件表だけを入力にする（それより前の報告は読まない）。`previous_verdict`（ハーネス経由）は参考にとどめ、
   入力の正本はこのコメントとする。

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
      [.comments[] | select(.body | marker | (.step == "review-design" or .step == "verify-design") and .status == "RETRY")]
      | if length == 0 then "NONE" else (last | .body) end
') || INPUT=""
fi
if [ -z "$INPUT" ] || [ "$INPUT" = "NONE" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  修正の入力（review-design / verify-design の RETRY コメント）を特定できない。
evidence: |
  kaji issue view [issue_id] --json comments | jq ... が失敗した、または該当する marker 付き RETRY コメントが無い。
suggestion: |
  kaji CLI と GitHub API の接続、および review-design / verify-design の RETRY コメントの有無を確認し、再実行する。
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
```

   修正開始時の HEAD を修正前 SHA として控える（処置表の版。§ 1.1）。

3. **設計書の現状確認**:
   ```bash
   cat [worktree_dir]/draft/design/issue-[issue_id]-*.md
   ```

### Step 2: 対応方針の検討

各指摘事項について検討します。

#### 一次情報の追記を求められた場合

設計書に「参照情報（Primary Sources）」セクションを追加：

```markdown
## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| (公式ドキュメント名) | (URL) | (設計判断の裏付けとなる引用または要約) |
```

**一次情報の例:**
- 公式ドキュメント（Python、Pydantic、typer 等）
- RFC、仕様書
- ライブラリのソースコード（GitHub URL）
- API仕様書（OpenAPI等）

**根拠の書き方:**
- 引用: 「〜である」（原文ママ）
- 要約: 〜が推奨されている（要約）

**アクセス可能性ルール:**

> レビュワー（agent）がアクセスできない一次情報は使用できません。

| 情報の種類 | 対応方法 |
|------------|----------|
| 公開URL | そのまま記載（推奨） |
| ログイン必須/有償 | ローカルにダウンロードしてリポジトリに配置、または該当箇所を引用 |
| 社内限定/NDA | 使用不可。公開版ドキュメントを探すか、該当箇所のスクリーンショット・引用で代替 |

#### 処置表を作る

残件表の行ごとに `同意` か `反論` を決め、[_shared/rebuttal.md](../_shared/rebuttal.md) に従い処置表を作る。

- 処置表の書式・版・子 ID の分割: § 1.1 / § 1.2
- 反論してよい条件: § 2（条件に当たらない反論はしない）
- `反論` の行に書くこと: § 3
- 人の判断が要る指摘（未決の one-way door を含む）は反論にせず `ABORT` で返す

### Step 3: 設計書の更新

`同意` の行だけ設計書を修正する。`反論` の行は修正しない。

### Step 4: コミット

```bash
cd [worktree_dir] && git add draft/design/ && git commit -m "docs: update design for [issue_ref]"
```

すべての行が `反論` で差分が無い場合は commit を作らない（処置表の版は修正前と修正後に同じ SHA を書く）。

### Step 5: 結果報告

Issueにコメントします:

**verdict マーカーの無条件付与（必須）**: 判定コメントには **常に** `--verdict-step fix-design --verdict-status <STATUS>` を付ける。`<STATUS>` は本 skill が「Verdict 出力」で返す status（`PASS` / `ABORT`）に置き換える。CLI が body 1 行目に `<!-- kaji-verdict: step=fix-design status=<STATUS> -->` を付け、`kaji issue resolve-verdict --step fix-design` と runner の comment fallback はこの marker で発行元 step を特定する。PASS でも省略しない（条件付きの付与は禁止。[docs/dev/shared_skill_rules.md § verdict マーカー契約](../../../docs/dev/shared_skill_rules.md#verdict-マーカー契約producer-consumer)）。投稿前に判定を確定してから status を決める。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# 設計修正報告

### 処置表

- 入力: <入力にした残件表のコメント URL>
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 処置 | 理由 | 証跡 |
|------|------|------|------|
| 指摘 1: (要旨) | 同意 | (なぜ直すか) | (設計書の変えた節、commit SHA) |
| 指摘 2: (要旨) | 反論 | 条件 N | 証跡: … 代わりの案: … 残るリスク: … |

## 次のステップ

`/issue-verify-design [issue_id]` で修正確認をお願いします。
EOF
```

### Step 6: 完了報告

以下の形式で報告してください:

```
## 設計修正完了

| 項目 | 値 |
|------|-----|
| Issue | [issue_ref] |
| 同意 | N 件 |
| 反論 | M 件 |

### 次のステップ

`/issue-verify-design [issue_id]` で修正確認を実施してください。
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること:

```
---VERDICT---
status: PASS
reason: |
  修正完了
evidence: |
  残件表の全行を処置表に載せた（同意は修正、反論は _shared/rebuttal.md に従う）
suggestion: |
---END_VERDICT---
```

**重要**: verdict は **stdout にそのまま出力** すること。Issue コメントや Issue 本文更新とは別に、最終的な verdict ブロックは stdout に残す。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 修正完了 |
| ABORT | 修正不可能 |

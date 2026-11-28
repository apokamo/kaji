---
description: dev workflow 向けの最終チェック。PR 前に品質ゲート、docs 整合、設計書昇格、Issue 更新をまとめて確認する。
name: i-dev-final-check
---

# I Dev Final Check

dev workflow の PR 前最終ゲート。
前段で作られた証跡を集約し、必要なら docs 更新や設計書昇格を行ったうえで、PR に進めるか判定する。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/issue-review-code` または `/issue-verify-code` で Approve 後 | ✅ 必須 |
| dev workflow の PR 作成前 | ✅ 必須 |

**ワークフロー内の位置**: implement → review-code → **i-dev-final-check** → i-pr → close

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

1. [docs/dev/development_workflow.md](../../../docs/dev/development_workflow.md)
2. [docs/dev/workflow_completion_criteria.md](../../../docs/dev/workflow_completion_criteria.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`
6. [_shared/promote-design.md](../_shared/promote-design.md)

## 共通ルール

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール

## 実施内容

1. worktree と branch を解決する
1.5. 前回の差し戻しを確認し、これから返す `BACK` 系が何回目かを数える（後述 Step 1.5 詳細）
2. 前段の証跡を集約し、事後確認を除く Issue 完了条件との照合を行う
3. 設計書の「影響ドキュメント」と実差分を確認する
4. 品質ゲートを実行する（後述 Step 4 詳細）
5. docs 更新の最終確認を行い、必要なら修正する
6. 設計書昇格判定 → 必要なら昇格、または既存 docs 更新の有無を確認する
7. Issue 本文の完了条件を照合し、`### ワークフロー完了後の確認項目` を除く充足状態を更新する
7.5. 設計書を Issue 本文の NOTE ブロック直下に添付する
8. Issue に最終チェック結果をコメントする

## Step 1.5 詳細: 前回の差し戻しの確認

final-check の差し戻しの決まりは [_shared/rebuttal.md](../_shared/rebuttal.md) § 6 を正本とする。
判定（後続の Step）に入る前に、この Issue で final-check がすでに返した `BACK` 系の回数を数える。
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

- **`PRIOR == 0`**: これから返す `BACK` 系は 1 回目であり、理由を制限しない（初回実行か `RETRY` による再実行かを問わない）。
- **`PRIOR >= 1`**: 次を行う。
  1. 直近の自分の `BACK` 系コメント（前回の差し戻し）の残件表と、その後の差し戻し先 step（`BACK_DESIGN` なら `design`、`BACK_IMPLEMENT` なら `implement`）の
     `PASS` marker コメント（差し戻しを消費した対応報告）の処置表を読む。
  2. 処置表の各行を `_shared/rebuttal.md` § 4 の 3 観点で判定し、結果区分を報告の「前回の差し戻しへの判定」に記録する。
     処置表が無い場合は、差分で判定せず前回の指摘をすべて閉じていないものとして扱う（`_shared/rebuttal.md` § 1.4）。
     版の照合は `_shared/rebuttal.md` § 1.3 の final-check の規則に従う。差し戻し先 step の後の review・実装・修正の
     commit で HEAD は進むため、修正後 SHA が HEAD の ancestor であればよく、HEAD との一致は求めない。
     `git diff <修正後 SHA>..HEAD` で同じ箇所が元に戻っていないことも確かめる。
  3. これから返す `BACK` 系は 2 回目以降であり、理由を次の 3 つに限る。
     1. まだ満たしていない完了条件
     2. 前回の指摘のうち閉じていないもの（`未解消 / 残存`、`反論不採用 / 残存`、`一部採用` の残り）
     3. 直前の修正による退行
  4. それ以外の発見は `Should Fix` または判定外の観察として報告に残し、`BACK` 系の理由にしない。
- **`RETRY` の扱い**: final-check 内で閉じる修正のための `RETRY` は、回数に数えず、理由も制限しない。
- `BACK` 系を返す報告は、次の修正側が読む残件表（`_shared/rebuttal.md` § 1.2）を必ず持つ。

## Step 2 詳細: 前段証跡の集約と完了条件照合

### 2-1. 前段コメントの走査

```bash
kaji issue view [issue_id] --comments
```

以下の完了報告コメントが存在するか確認する:

| ステップ | 期待するコメント | 必須の内容 |
|----------|----------------|-----------|
| `issue-design` | 「設計書作成完了」 | 設計書パス、テスト戦略、影響ドキュメント |
| `issue-review-design` | 「設計レビュー結果」 | Approve / Changes Requested 判定 |
| `issue-fix-design` → `issue-verify-design` | （経由した場合のみ）「修正確認結果」 | Approve 判定 |
| `issue-implement` | 「実装完了報告」 | pytest 出力（S/M/L 結果）、品質チェック結果 |
| `issue-review-code` | 「コードレビュー結果」 | Approve / Changes Requested 判定、独立テスト実行結果 |
| `issue-fix-code` → `issue-verify-code` | （経由した場合のみ）「修正確認結果」 | Approve 判定 |

> **fix/verify サイクルの扱い**: 実 workflow では `issue-review-*` が Changes Requested を返した場合、
> `issue-fix-*` → `issue-verify-*` を経由して再度 Approve を得てから final-check に到達する。
> コメント履歴に過去の Changes Requested が残るのは正常な状態であり、**最新の判定結果**（verify の Approve）を
> 権威ある判定として採用する。過去の Changes Requested は「解決済みの指摘」として無視してよい。

> **verify-code の判定外の観察**: `issue-verify-code` は修正による退行を verdict に含めず、報告の
> 「判定外の観察」に記録する（`_shared/rebuttal.md` § 5）。最新の verify-code 報告にこの欄があれば読み、
> 記録された退行が完了条件・品質ゲート（Step 4）に触れるかを既存の基準で判定する。触れる場合は差し戻しの理由になる
> （2 回目以降なら理由 1 または 3 に当たる場合に限る）。

### 2-2. 完了条件との照合

Issue 本文の `## 完了条件` セクション（チェックボックス形式）を取得し、
末尾サブセクション `### ワークフロー完了後の確認項目` を判定対象から除外する。
残った各条件について:

1. **どの前段で確認されたか** を特定する
2. **確認の根拠** を前段コメントから抽出する（最新のコメントを優先）
3. **未確認の条件** があれば、この final-check で確認するか、前段への差し戻しが必要かを判断する

### 2-3. 前段証跡が不足している場合

差し戻しが必要な場合は **root-cause** に応じて以下を使い分ける。実際にどの status を返せるかは
workflow YAML の `final-check.on` で決まり、prompt 経由で valid status 一覧が注入される
（詳細は § Verdict 出力 § workflow YAML 互換ルール）。

| root-cause | 例 | 推奨 status（新 YAML） | 互換 status（旧 YAML） |
|------------|-----|------------------------|------------------------|
| **設計起因** | 設計書の影響ドキュメント評価漏れ / テスト戦略未定義 / 要件解釈の食い違い | `BACK_DESIGN` | `BACK`（YAML が `BACK` のみ valid な場合） |
| **実装起因** | 前段コメント欠落 / 最新判定が Changes Requested のまま / 品質ゲート未通過 / docs 更新漏れ | `BACK_IMPLEMENT` | `BACK`（YAML が `BACK` のみ valid な場合） |
| **完了条件未充足** | 最新の判定結果は Approve だが Issue 完了条件が未充足 | この final-check で対応可能なら `RETRY`、不可能なら root-cause に応じ `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` | 同左 |

> **root-cause 不明の場合**: 自動で `BACK_DESIGN` 等を default にせず、`ABORT` を返して運用に escalation する。

## Step 4 詳細: 品質ゲートの実行

kaji は Python 単一スタックである。baseline artifact が `clean` の場合は以下の 1 本を実行する。

```bash
cd [worktree_dir] && source .venv/bin/activate && make check
```

`make check` は ruff / format / mypy / pytest を一括で実行する（AGENTS.md の pre-commit 契約と同一）。

artifact が `known_failures` の場合だけ、同じ対象を次の 2 コマンドへ分離する。

```bash
cd [worktree_dir] && source .venv/bin/activate && ruff check kaji_harness/ tests/ experiments/ && ruff format --check kaji_harness/ tests/ experiments/ && mypy kaji_harness/
cd [worktree_dir] && source .venv/bin/activate && python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare
```

特定マーカーや変更タイプ固有の検証が必要な場合は、設計書「テスト戦略」に従い追加実行する:

| 変更タイプ | 追加検証 |
|-----------|----------|
| docs-only | `make verify-docs` |
| metadata-only / packaging-only | `make verify-packaging` |
| 通常 | 追加なし（`make check` で十分） |

> **baseline failure の扱い**: `[worktree]/.kaji-artifacts/baseline/baseline.json` が
> `known_failures` の場合、上記の分離 gate を使う。
> `verdict: ok`、regression 0 件だけを許可する。詳細は
> [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md) を正本とする。

## Step 6 詳細: 設計書昇格判定

[_shared/promote-design.md](../_shared/promote-design.md) の手順に従い、
`draft/design/issue-[issue_id]-*.md` を恒久ドキュメントへ昇格するか、既存 docs に統合するかを判定する。

判定軸:

- 新規機能・新規 ADR 相当の決定 → 恒久 docs（`docs/adr/` ほか）へ昇格
- 既存 docs の更新で吸収可能 → 既存 docs を更新（昇格しない）
- 設計の決定が draft 段階のまま留めるべき軽微な変更 → 昇格不要

## Step 7 詳細: Issue 本文の完了条件更新

### PASS の場合

Issue 本文の workflow 内完了条件のチェックボックスを `[x]` に更新する。
`### ワークフロー完了後の確認項目` 内のチェックボックスは更新せず、`[ ]` のまま維持する。

一時ファイルの置き場 `[skill_tmp_dir]` は、本文を取得する前に
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) で 1 回だけ解決し、Step 7.5 でも使い回す。
解決に失敗した場合（終了コードが非 0、または出力が空）は本文を編集せず `ABORT` とする。

```bash
# 本文を取得
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"

# チェックボックスを更新（事後確認より前にある確認済み条件だけを [x] に変更）
# 例: sed -i 's/- \[ \] 条件A/- [x] 条件A/' "[skill_tmp_dir]/issue-body.md"

# 更新を反映
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

### BACK の場合

チェックボックスは `[ ]` のまま残す。コメントで未充足条件と戻し先を明示し、残件表（`_shared/rebuttal.md` § 1.2）を載せる。

### RETRY の場合

本文更新は行わない（軽微修正後に再実行するため）。

## Step 7.5 詳細: 設計書の Issue 本文添付

Step 7（完了条件更新）の後、Step 8（最終チェックコメント）の前に、設計書を Issue 本文の NOTE ブロック直下に添付する。

### 7.5-1. 冪等性チェック

```bash
kaji issue view [issue_id] --json body -q '.body' | grep -q '^## 設計書'
```

既に `## 設計書` セクションが存在する場合はスキップする（位置の移動はしない）。

### 7.5-2. 添付対象の決定

| 条件 | 添付対象 |
|------|----------|
| Step 6 で恒久 docs へ昇格を実施した | 昇格後の確定版（`docs/...` 配下） |
| 昇格対象外 | `draft/design/` 版 |

### 7.5-3. 添付位置の判定（NOTE 直下挿入ルール）

Issue 本文を行単位で走査し、以下のルールで挿入位置を決定する:

| ケース | 挿入位置 |
|--------|----------|
| NOTE ブロックが1つ存在する（標準） | NOTE ブロック終端の次の空行の後 |
| NOTE ブロックが複数存在する | **最初の** NOTE ブロック終端の次の空行の後 |
| NOTE ブロックが存在しない（古い Issue） | 本文先頭 |
| 既に `## 設計書` が別位置に存在する | **スキップ**（7.5-1 で検出済み） |

> NOTE ブロックの終端判定: `> [!NOTE]` から始まり、`> ` プレフィックスの連続行が途切れた最初の空行。

### 7.5-4. 添付フォーマット

**昇格済みの場合:**
```markdown
## 設計書

恒久ドキュメントとして昇格済み: [`docs/...`](https://github.com/apokamo/kaji/tree/main/docs/...)
```

**未昇格の場合:**
```markdown
## 設計書

<details>
<summary>クリックして展開</summary>

(設計書全文)

</details>
```

### 7.5-5. Issue 本文への挿入

```bash
# 本文を取得
BODY=$(kaji issue view [issue_id] --json body -q '.body')

# NOTE ブロック終端位置を検出し、その次の空行の後に挿入
# new_body = body[:insert_at] + 設計書セクション + body[insert_at:]
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body-updated.md"
```

### 7.5-6. フォールバック

本文サイズ上限超過等で `kaji issue edit` に失敗した場合:

1. Issue **コメント**に設計書全文を投稿する
2. 本文には `## 設計書` セクションとコメントへのリンクのみを追記する
3. フォールバック発生時も **PASS 扱い**（設計書自体は参照可能であり、添付位置の問題に過ぎないため）

## Step 8 詳細: 最終チェックコメントのテンプレート

**verdict マーカーの無条件付与（必須）**: 最終チェック結果コメントには **常に** `--verdict-step final-check --verdict-status <STATUS>` を付与する。`<STATUS>` は本 skill が返す status（`PASS` / `RETRY` / `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK`。旧 YAML 互換で `BACK` に丸める場合は `BACK`）に置換する。CLI が body 1 行目に `<!-- kaji-verdict: step=final-check status=<STATUS> -->` を決定的に付与し、`issue-design` Step 1.6 の BACK 再入検出は `BACK` / `BACK_DESIGN` マーカーのみを design 再入として数える（契約の正本は CLI コード。ADR 008 決定 3）。「BACK のときだけ付ける」条件付き出力は禁止（決定 3。`PASS` / `RETRY` でも常に付ける）。`--body-file -` は stdin から body を読むため、フラグは以下の順で付与する。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step final-check --verdict-status <STATUS> \
  --body-file - <<'EOF'
## 最終チェック結果

### 前段証跡の確認

| ステップ | コメント有無 | 最新判定 |
|----------|------------|---------|
| issue-design | ✅ | 設計書作成済み |
| issue-review-design | ✅ | Approve |
| (fix-design → verify-design) | (経由した場合) | (Approve) |
| issue-implement | ✅ | テスト全件 PASSED（または baseline 一致） |
| issue-review-code | ✅ | Approve |
| (fix-code → verify-code) | (経由した場合) | (Approve) |

### 前回の差し戻しへの判定

（Step 1.5 で `PRIOR >= 1` の場合のみ。`PRIOR == 0` なら「なし（1 回目）」と書く）

- 前回の差し戻し: <直近の final-check BACK 系コメントの URL>
- 対応報告: <差し戻し先 step の PASS コメントの URL>

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` / `反論不採用 / 残存` / `一部採用` | (3 観点の判定) |

### workflow 内完了条件の充足状態

| 条件 | 充足 | 確認元 |
|------|------|--------|
| (条件1) | ✅ / ❌ | (どのステップ/コメントで確認) |
| (条件2) | ✅ / ❌ | (どのステップ/コメントで確認) |

### 品質ゲート

| ゲート | 結果 | 備考 |
|--------|------|------|
| `make check` | PASS / FAIL | ruff / format / mypy / pytest 一括 |
| 変更タイプ固有検証 | PASS / FAIL / N/A | 例: `make verify-docs` / `make verify-packaging` |

### docs 整合

- 設計書昇格: 実施 (`docs/...`) / 不要
- docs 更新: 実施 / 不要

### Issue 本文更新

- チェックボックス更新: 実施 / 不要
- 設計書添付: 実施 / スキップ（既存） / フォールバック（コメント投稿）

### 判定

PASS / RETRY / BACK_DESIGN / BACK_IMPLEMENT / BACK

（BACK 系の場合のみ）この BACK 系は 1 回目 / 2 回目以降（理由: 未充足の完了条件 / 閉じていない前回の指摘 / 直前の修正による退行）

### 残件表

（BACK 系と RETRY の場合。`_shared/rebuttal.md` § 1.2。RETRY は BACK 系の回数に数えない）

| ID | 要旨 | 根拠 | 由来 |
|----|------|------|------|
| 指摘 1 | (求める最小の修正) | (path と版) | 初回 / (結果区分) / 退行 |

### 判定外の観察

（2 回目以降の BACK 理由にしない発見、Should Fix。無ければ「なし」）
EOF
```

> 後方互換: 旧 workflow YAML が `BACK` のみを valid とする場合は `BACK` を返す。詳細は § Verdict 出力 § workflow YAML 互換ルール。

## Verdict 出力

```text
---VERDICT---
status: PASS
reason: |
  dev workflow の最終チェックを完了し、PR に進める状態を確認した
evidence: |
  前段証跡を集約し、事後確認を除く workflow 内完了条件の充足を確認した。Issue 本文の対象チェックボックスを更新済み
suggestion: |
---END_VERDICT---
```

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 事後確認を除く workflow 内完了条件がすべて充足し、Issue 本文更新済み |
| RETRY | final-check 文脈で閉じる軽微修正が必要 |
| BACK_DESIGN | 設計起因の不足（影響ドキュメント評価漏れ / テスト戦略未定義 / 要件解釈の食い違い 等）。`design` に戻す。**`final-check.on` に `BACK_DESIGN` が定義されている YAML でのみ使用** |
| BACK_IMPLEMENT | 実装起因の不足（前段コメント欠落 / 品質ゲート未通過 / docs 更新漏れ 等）。`implement` に戻す。**`final-check.on` に `BACK_IMPLEMENT` が定義されている YAML でのみ使用** |
| BACK | 旧 YAML（`BACK` のみ valid）における差し戻し。**後方互換のため残置**。未充足条件と戻し先を `suggestion` に明示 |
| ABORT | 重大な前提不整合、または Step 1.5 の回数の取得失敗 |

> **2 回目以降の BACK 系**: Step 1.5 で `PRIOR >= 1` の場合、`BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` の理由は
> `_shared/rebuttal.md` § 6 の 3 つに限る。`RETRY` による再実行は回数に数えず、`RETRY` の理由は制限しない。

> `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` / `ABORT` はいずれも `suggestion` フィールド必須。harness 側の `verdict.py` が空 suggestion を `VerdictParseError` で弾く。

### workflow YAML 互換ルール

`i-dev-final-check` は複数 workflow から呼ばれるため、skill 側は **prompt 経由で注入される
valid status 一覧（`prompt.py:75, 92-97` の `valid_statuses = list(step.on.keys())`）を
権威ある情報源として扱う**。prompt が「使ってよい」と言った status のみ返すことで多 workflow
互換性が成立する。

| 呼び出された workflow の `final-check.on` キー | skill が返すべき status |
|------------------------------------------------|-------------------------|
| `BACK_DESIGN` と `BACK_IMPLEMENT` の両方が定義（例: `dev.yaml`） | root-cause を判定して `BACK_DESIGN` / `BACK_IMPLEMENT` を使い分け。無印 `BACK` は使わない |
| `BACK` のみが定義（例: `implement-to-pr.yaml`） | 従来通り `BACK` を返す（root-cause 判定結果に関わらず YAML 制約に従う） |
| BACK 系が一切未定義（例: BACK 系 transition を持たない custom workflow） | BACK 系を返さない。`RETRY`（軽微修正）または `ABORT`（重大な前提不整合）で表現 |
| `BACK_DESIGN` のみ / `BACK_IMPLEMENT` のみ定義 | **想定外構成**。`ABORT` を返し、運用に workflow YAML の見直しを促す |

prompt と skill 出力に不整合が生じた場合（valid status に無い status を返した場合）、harness
の `InvalidVerdictValue` で弾かれる。skill 側はあくまで prompt 内 valid status のみ返す。

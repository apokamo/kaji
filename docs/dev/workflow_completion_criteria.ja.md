# Workflow Completion Criteria

[English](workflow_completion_criteria.md)（英語正本）

各フェーズで何を確認し、どこで全体確定するかの対応表。

## フェーズ別の確認項目

| 項目 | review-ready | design | review-design | implement | review-code | kaji-i-dev-final-check | kaji-i-doc-final-check |
|------|-------------|--------|---------------|-----------|-------------|-------------------|-------------------|
| Issue 本文の記述品質 | ✅ | - | - | - | - | - | - |
| テスト分類・実行面の記載 | - | ✅ | ✅ | - | - | ✅ | - |
| docs 影響評価 | - | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 実装・差分反映 | - | - | - | ✅ | ✅ | ✅ | - |
| 最終品質ゲート（`make check`） | - | - | - | 参考実施可 | 参考確認可 | ✅ | - |
| docs-only 最終整合確認（`make verify-docs`） | - | - | - | - | - | - | ✅ |
| workflow 内完了条件の段階確認 | - | ✅ | ✅ | ✅ | ✅ | ✅（集約） | ✅（集約） |
| Issue 本文更新 | - | - | - | - | - | ✅ | ✅ |
| PR へ進める最終判定 | - | - | - | - | - | ✅ | ✅ |

## 判定原則

- 前段で確認できる項目を final-check に先送りしない
- final-check は前段の証跡を集約し、未充足なら `RETRY` または `BACK` を返す
- `RETRY` は final-check 文脈で閉じる軽微修正に限定する（自己ループ）
- `BACK` は原因に応じて design / implement / docs の前段に戻す
  - 戻し先で skill が即 `ABORT` を返してはならない。`design` に戻された場合の skill 側挙動は [`.claude/skills/kaji-issue-design/SKILL.md`](../../.claude/skills/kaji-issue-design/SKILL.md) Step 1.6 / 1.7（BACK 経由再起動の検出と分岐 / 設計再確認フロー）で `PASS` 復帰させる規約に従う

## Issue 本文・Workflow・Skill・AGENTS.md の役割

4 つの要素は、それぞれ決めることが違う。他の要素が決めることを Issue 本文に転記しない。

| 要素 | 役割 |
|------|------|
| Issue 本文 | 目的、期待する成果、案件固有の制約や追加要求を示す |
| Workflow | 工程、順序、承認経路を定める |
| Skill | 各工程で何を実施し、どう判定するかを定める |
| `AGENTS.md` | プロジェクト固有の開発・検証手順を示す |

### 完了条件に書くこと

次の問いで決める。

> 実行するワークフローが変わっても、その成果を要求するか。

- **Yes**: 完了条件に書く。読者や利用者が何を判断・実行できるか、または何を観測できるかを示す。
  例: 「初回設定と再設定のどちらに進むか手順書から判断できる」、
  「壊れたリンクを与えると検査が失敗する」（検査ツール自体を変更する Issue の場合）
- **No**: 書かない。レビュー工程の PASS、コミット前ゲート、通常のリンクチェックは、Issue に記載がなくても
  Workflow・Skill・`AGENTS.md` が要求する

問うのは成果であって、語ではない。コマンド名や `PASS` という語を含むだけで不適切とはしない。

- **追加要求**: 共通の工程に加えて依頼者が明示的に求めた確認は、案件固有の要求である。完了条件に残し、記載のとおり確認する
- **着手前の確認と修正**: 何が満たされれば完了か分からない場合は、成果の具体化を求める。共通の工程や検証項目の記載が
  ないことだけを理由に、差し戻したり項目を補ったりしない
- **最終確認**: Issue に書かれた成果と、Workflow が必要とする共通の検証を、それぞれ確認する。Issue にチェック欄が
  なくても共通の検証は省略しない

### docs workflow のレビュー承認

`kaji-i-doc-final-check` は、Issue 本文にチェック欄があるかどうかにかかわらず、対象の変更に対する承認を必要とする。
承認経路は `.kaji/wf/official/docs.yaml` が定める。初回レビュー（`doc-review`）の PASS でも、修正後の再確認
（`doc-verify`）の PASS でも最終確認に進む。

| 最新のレビュー結果 | レビュー要件 |
|--------------------|--------------|
| `doc-review` PASS | 充足 |
| `doc-review` RETRY → `doc-fix` → `doc-verify` PASS | 充足。初回の RETRY は履歴として残す。PASS に書き換えず、初回レビューのやり直しも求めない |
| 修正済みだが、再確認が未実施 | 未充足 |
| 最新の `doc-review` / `doc-verify` が PASS でない | 未充足 |
| 現在の変更に対応する承認を確認できない（承認の記録やレビューが読んだ版の記録がない、またはその版より後に文書が変わった。PASS の投稿前の変更も含む） | 未充足 |

以前のテンプレートで起票した Issue には、初回レビューだけを名指しする定型のチェック欄が残っていることがある。

- `The review in the docs-only workflow (...) gives PASS`
- `docs-only workflow 内のレビュー（...）で PASS を得ている`

`...` は `/kaji-i-doc-review`、または `kaji-` 接頭辞のない旧名。この欄は上のレビュー要件として読み、対象の変更が実際に得た承認で
チェックする。この読み方は、この定型欄に限る。最終版に対する初回レビューの再実施など、依頼者がそれ以上のことを
明示的に求めている場合は、追加要求として扱う。

## workflow 内完了条件と事後確認の分離

### 判定基準

`## 完了条件` の各項目は、次の問いで分類する。

> workflow を RETRY して同じ入力から再実行したとき、環境に依存せず同じ結果を得られるか。

- **Yes**: workflow 内で再現可能な完了条件として扱い、final-check の PASS 判定と
  チェックボックス更新の対象にする
- **No**: `## 完了条件` の末尾に置く
  `### ワークフロー完了後の確認項目` へ分離し、final-check の PASS 判定と
  チェックボックス更新の対象外にする

後者には、PR merge 後の状態、実機 host への適用やサービス再起動後の状態、
production / staging 固有環境、外部サービスの非同期応答、admin 権限や未登録 secret を
必要とする確認が含まれる。単に実行時間が長い、検証が難しい、agent が未実施という理由だけで
事後確認へ移してはならない。workflow 内で再現可能なら通常の完了条件として残す。

### Issue 本文の形式

事後確認がある場合は、`## 完了条件` 内の**末尾サブセクション**を次の名前に統一する。

```markdown
## 完了条件

- [ ] workflow 内で確認する条件

### ワークフロー完了後の確認項目

- [ ] merge 後に確認する具体的な状態

#### 確認できる時期

- release: v0.25.0 の後
```

事後確認がない場合は、同サブセクションを省略するか、チェックボックスではない
`- なし` を置く。通常完了条件と事後確認を同じ箇条書きへ混在させない。

事後確認を書く場合は、確認項目の後に小見出し `#### 確認できる時期` を置き、
その確認がいつできるかを [§ 確認できる時期の書き方](#確認できる時期の書き方) の書式で書く。
`kaji-issue-close` はこれを follow-up Issue の `## 確認できる時期` へ転記する。

### ライフサイクル

1. `kaji-issue-create` が type 別 template に分離欄を用意する
2. `kaji-issue-review-ready` が通常完了条件の workflow 内判定可能性と分離欄の配置を確認する
3. `kaji-issue-fix-ready` / `kaji-issue-design` が誤分類を見つけた場合は項目を適切な側へ移す
4. `kaji-i-dev-final-check` / `kaji-i-doc-final-check` は通常完了条件だけを照合・更新する
5. `kaji-issue-close` が未チェックの事後確認を follow-up Issue へ移管してから親 Issue を close する

既存 open Issue の一括移行は行わない。新規作成時または各 workflow で当該 Issue を扱う際に
適用する。

## admin 権限を要する検証の扱い

### 原則

**AI 単独で達成不能な検証は通常の完了条件に含めない。** 手順を docs に残し、
`### ワークフロー完了後の確認項目` の user 側運用タスクとして位置付ける。

具体的には以下のいずれかに該当する検証は、Issue の完了条件（PR merge を阻害する条件）に含めず、merge 後 / 初回リリース前 / 初回利用前までに user が実施する運用タスクとして整理する:

- **admin 権限が必要な検証**: GitHub Repository Settings 変更、organization 設定変更、Branch Protection 変更などを伴う動作確認
- **外部 secret / credential が必要な検証**: GitHub App secret、外部 SaaS の API token、本番相当の認証情報が事前登録されていなければ動作しない検証
- **物理デバイス / 専用環境が必要な検証**: 特定の OS / GPU / モバイル端末 / 本番ネットワーク等を伴う検証

### AI フェーズで担保する代替検証

上記理由で動作検証を後回しにする場合、AI フェーズでは以下の **静的検証** で品質を担保する:

- 設定ファイルの schema validation（公式 JSON schema 等）
- workflow / 設定ファイルの lint（`actionlint`、`yamllint` など）
- 移植元 / 既存実装との diff レビュー
- 構文 / 値の妥当性確認（`python -c "import json; ..."` 等）

### docs への反映義務

- 動作検証を user に委ねる場合、**手順を docs に残すことを必須とする**（admin 向け setup 手順 + 初回利用前のチェックリスト等）
- Issue 本文の `### ワークフロー完了後の確認項目` に対応タスクを明記し、merge 阻害条件ではないことを明示する

### 適用例

- Issue #153（release-please 導入）: dry-run は GitHub App secret 登録（admin 権限要）が前提。AI フェーズでは JSON schema validation + actionlint + kamo2 移植元との diff レビューで代替し、dry-run は `docs/operations/release/admin-setup.md` および `docs/operations/release/runbook.md` の「初回リリース前チェックリスト」に従い user が post-merge / 初回リリース前に実施する。

## 各ステップの証跡責務

各ステップは、自分の段階で確認可能な Issue 完了条件を確認し、後段が追跡可能な形で証跡を残す。

### 証跡の定義

**証跡（evidence）** とは、あるステップが Issue の完了条件を確認した事実を示す記録である。以下のいずれかの形式で残す。

| 証跡の形式 | 説明 | 例 |
|-----------|------|-----|
| Issue コメント | ステップ完了時に投稿する構造化コメント | 設計レビュー結果、実装完了報告、コードレビュー結果 |
| コミット内容 | Git に記録された成果物 | 設計書、テストコード、docs 更新 |
| コマンド出力 / artifact | 実行結果と機械可読な正本 | pytest 出力、`make check`、`baseline.json` / `--compare` JSON |

### ステップ別の確認責務と証跡

| ステップ | Issue 完了条件のうち確認する範囲 | 確認の根拠 | 証跡の残し方 |
|----------|-------------------------------|-----------|-------------|
| `kaji-issue-review-ready` | Issue 本文の記述品質（構造・具体性・根拠・検証可能性・整合性・スコープ推定・workflow 内判定可能性・重要判断の着手可能性） | 共通観点 1〜7・14・15 と type 別追加観点の充足 | Issue コメント（レディネスレビュー結果 + PASS/RETRY/ABORT 判定） |
| `kaji-issue-design` | 設計書で対応可能な条件（テスト方針、docs 影響評価、技術制約、重要判断 provenance） | 設計書の各セクションが条件に対応し、人間決定と AI 仮定が分離されている | 設計書コミット + Issue コメント（設計完了報告 + Step 2.6 Self-Check 結果） |
| `kaji-issue-review-design` | 設計書が完了条件を充足できる構造か | 設計書の S/M/L 網羅性、一次情報・重要判断 provenance の整合、source of truth の保持、影響評価 | Issue コメント（レビュー結果 + Approve/CR/ABORT 判定） |
| `kaji-issue-implement` | 実装・テストで対応可能な条件（実装完了、テスト通過、品質ゲート、docs 更新） | baseline artifact、pytest / `--compare` 出力、`make check` または等価分離 gate | Issue コメント（実装完了報告 + テスト結果 + 品質チェック結果）+ Step 8.5 Pre-Handoff Review（設計書の項目と実装・テストの照合）の専用 Issue コメント |
| `kaji-issue-review-code` | 実装が設計と整合し、テスト・docs が揃っているか | 独立テスト実行、差分レビュー、Pre-Handoff Review が残した不足の理由 | Issue コメント（レビュー結果 + Approve/CR 判定） |
| `kaji-i-dev-final-check` | **workflow 内の全条件**（事後確認を除く前段証跡の集約 + 未確認条件の最終確認） | 前段コメント、baseline artifact + `--compare`、最終品質ゲート | Issue コメント（最終チェック結果）+ **Issue 本文更新** |
| `kaji-i-doc-final-check` | **docs-only workflow 内の全条件**（事後確認を除く docs 整合 + Issue 状態） | docs 差分 + リンクチェック + 対象の変更に対するレビュー承認 | Issue コメント + **Issue 本文更新** |
| `kaji-issue-small-change-execute`（dev-small） | 実装・テスト・docs で対応可能な条件（方針、実装完了、テスト通過、品質ゲート、docs 更新） | baseline `--evaluate`、`make check` または等価分離 gate（`--compare`） | Issue コメント（方針または指摘対応表 + 対象 commit + 検証結果） |
| `kaji-issue-small-change-review`（dev-small） | **dev-small workflow 内の全条件**（事後確認を除く。実 diff と受け入れ条件の照合 + 自身の品質検証 + PR 前提） | 実 diff、自身で実行した baseline `--evaluate` と `make check` または等価分離 gate | Issue コメント（レビュー結果）+ PASS 時の **Issue 本文更新** |

### type 別に追加で確認する項目

Issue の `type:` ラベルに応じて、前段スキルが確認する完了条件の追加項目が変わる。final-check はこれらの type 別項目も集約して確認する。

| ステップ | feat 追加確認 | bug 追加確認 | refactor 追加確認 |
|----------|---------------|--------------|-------------------|
| `kaji-issue-design` | 使用例・エラー挙動が設計書に含まれている | OB / EB / 再現手順 / 根本原因が設計書に含まれている | ベースライン計測コマンド・改善指標が設計書に含まれている |
| `kaji-issue-implement` | 設計書のユースケースが受け入れテストでカバーされている | 再現テストが Red → Green に遷移したログが Issue コメントに含まれている（実ログ代替時は後述の escape clause を参照） | ベースライン値 / 改修後値が Issue コメントに含まれ、改善指標を達成 |
| `kaji-issue-review-code` | IF 契約（型・命名・戻り値・エラー）が設計書と一致 | 同根欠陥の波及修正が行われている / 再現テストの Red→Green 証跡が確認できる（実ログ代替時は後述の escape clause を参照） | 既存テスト全件 PASS（振る舞い非変更） / safety net テストの追加 |
| `kaji-i-dev-final-check` | 上記 3 段の type 別証跡を横断集約 | 同上 | 同上 |

**bug の Red→Green 証跡の escape clause（実ログによる実装前 Red 代替）**: bug Issue 本文またはリンク先に OB を直接示す実世界障害ログ（失敗コマンド・エラー文言・exit code・API 応答・関連 Issue/PR の実行ログ等）が存在し、恒久回帰テストがその OB に対応する EB を検証している場合、その実ログを **実装前 Red 証跡の代替**として扱ってよい。この場合、`kaji-issue-review-ready` は ABORT せず admissible とし、`kaji-issue-review-code` は合成再現の実装前 FAIL ログが無いことのみを理由に差し戻してはならない。ただしこの例外は実装前 Red ログの代替に限る。修正後の回帰テスト Green・影響範囲の品質ゲート・同根欠陥確認は免除しない。実ログが OB と対応しない場合、単なる省力化・実行時間短縮・後付け都合を理由とする場合は代替不可。

**canonical 外 type（`type:test` / `type:chore` / `type:perf` / `type:security`）**: 上記 feat 列の追加確認を適用する（フォールバック規則）。

**type:docs の扱い**: dev workflow ではなく docs-only workflow（`/kaji-i-doc-*`）が担当する。dev workflow の各スキルでは対象外として処理を停止し、`/kaji-i-doc-update` に誘導する。

**fix/verify 系スキル（`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-i-doc-fix` / `kaji-i-doc-verify`）では type 別追加確認を行わない**。レビューサイクルの収束保証のため、確認側の新規指摘は修正による退行に限るという [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) の決まりに従う。

### docs-only / metadata-only / packaging-only の追加確認

`docs/dev/testing-convention.md` の 4 条件に基づき、恒久テストの追加が不要と判断できるケース（docs-only / metadata-only / packaging-only）では、final-check は以下を追加で確認する:

- 4 条件の充足が設計書または Issue コメントで明示されている
- 代替検証（`make verify-docs` / `make verify-packaging` / grep 検証等）の実行ログが残っている

### 前段証跡の確認方法

`kaji-i-dev-final-check` は以下の手順で前段の証跡を集約する。

1. `gh issue view [number] --comments` で Issue コメントを取得
2. 各ステップの完了報告コメントが存在するか確認
3. 各コメントの判定結果（Approve / CR）を確認
4. Issue 本文の完了条件リストから `### ワークフロー完了後の確認項目` を除外して照合し、充足 / 未充足を判定

## Issue 本文更新プロトコル

### コメントと本文の役割分担

| 役割 | 格納先 | 説明 |
|------|--------|------|
| 各ステップの詳細報告 | Issue **コメント** | テスト結果、レビュー指摘、品質チェック出力など。ステップごとに投稿 |
| workflow 内完了条件の充足状態 | Issue **本文** | 事後確認を除くチェックボックスの更新で「どの条件が確認済みか」を表現 |
| workflow 完了後の確認項目 | follow-up Issue | 親 Issue close 前に未完了項目を移管し、人間が証跡を記録し、保守者が証跡を確かめて close（承認の後の `/kaji-maintainer-sweep` の close を含む） |
| 設計書アーカイブ | Issue **本文** | NOTE ブロック直下に `<details>` で添付（`/kaji-i-dev-final-check` Step 7.5） |

### 本文更新のタイミングと実行者

| タイミング | 実行者 | 更新内容 |
|-----------|--------|---------|
| `/kaji-issue-start` 時 | `kaji-issue-start` | 本文先頭の NOTE ブロックに Worktree / Branch を追記 |
| final-check PASS 時 | `kaji-i-dev-final-check` / `kaji-i-doc-final-check` | 事後確認を除く完了条件のチェックボックスを `[x]` に更新、設計書を NOTE 直下に添付（dev のみ） |
| dev-small の review-change / verify-change PASS 時 | `kaji-issue-small-change-review` | 事後確認を除く確認済み完了条件のチェックボックスを `[x]` に更新（設計書添付なし） |
| Issue close 前 | `kaji-issue-close` | 未完了の事後確認を follow-up Issue へ移管し、親本文へ冪等マーカーを追記 |
| final-check BACK 時 | `kaji-i-dev-final-check` / `kaji-i-doc-final-check` | 本文更新なし（コメントで未充足条件と戻し先を明示） |
| final-check RETRY 時 | `kaji-i-dev-final-check` / `kaji-i-doc-final-check` | 本文更新なし（軽微修正後に再実行するため） |
| PR 作成時 | `kaji-i-pr` | NOTE ブロックに `PR: #NNN` を追記 |

### チェックボックス更新の方法

Issue 本文に `## 完了条件` セクションがあり、チェックボックス形式（`- [ ]`）で条件が列挙されている場合、
`### ワークフロー完了後の確認項目` より前にある確認済み条件だけを更新する。同サブセクション内の
チェックボックスは `[ ]` のまま維持する。

一時ファイルは共有の固定パスではなく、`mktemp` で毎回一意に作る（同時に流れる別 Issue の作業と衝突しないため）。
skill 内では [`_shared/skill-tmp-resolve.md`](../../.claude/skills/_shared/skill-tmp-resolve.md) で解決した
`[skill_tmp_dir]` を使う。

```bash
# 現在の本文を取得
BODY_FILE=$(mktemp "${TMPDIR:-/tmp}/issue-body.XXXXXX")
gh issue view [number] --json body -q '.body' > "$BODY_FILE"

# チェックボックスを更新（手動または sed）
# - [ ] 条件A → - [x] 条件A

# 更新を反映
gh issue edit [number] --body-file "$BODY_FILE"
rm -f -- "$BODY_FILE"
```

### 設計書の NOTE 直下添付

`/kaji-i-dev-final-check` の PASS 時に、設計書（`draft/design/issue-XXX-*.md`）を Issue 本文の NOTE ブロック直下に `<details>` タグで添付する。worktree 削除後も Issue から設計書を辿れるようにするため。

PR の行は、後で `/kaji-i-pr` が `kaji issue set-pr-note` で書く。本文のほかの部分は変えない。

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`
> **PR**: gh:456

<details>
<summary>設計書: issue-123-xxx.md</summary>

(設計書本文)

</details>

(元の Issue 本文)
```

### 本文にチェックボックスがない場合

完了条件が自由記述の場合は、final-check コメントに充足状態を一覧し、本文末尾に注記を追加する。

```markdown
> **Final Check**: YYYY-MM-DD に workflow 内完了条件の充足を確認。事後確認は判定対象外。詳細は最終チェックコメント参照。
```

### BACK 時の本文更新

未充足条件がある場合、Issue 本文のチェックボックスは `[ ]` のまま残し、コメントで未充足理由と戻し先を明示する。

```markdown
## final-check 結果: BACK

### 未充足条件

- `- [ ] 条件X` — 理由: ○○が不足。戻し先: `kaji-issue-implement`
- `- [ ] 条件Y` — 理由: △△の整合が取れていない。戻し先: `kaji-issue-design`
```

## follow-up Issue への移管

`kaji-issue-close` は親 Issue を close する前に、`### ワークフロー完了後の確認項目` を確認する。

- セクションなし、`- なし`、全項目 `[x]` の場合は follow-up を作成しない
- 未チェック項目がある場合だけ、`.claude/skills/kaji-issue-close/templates/follow-up-issue.md`
  を使って follow-up Issue を作成する。テンプレートはファイル全体が本文そのもの
  （1 行目が `<!-- kaji-follow-up-parent: ... -->` マーカー）で、placeholder だけを実値へ置換する
- follow-up 本文には親 Issue、未完了項目、確認できる時期、参照 docs、証跡記録先、
  close 方針（保守者が証跡を確かめて close する。承認の後の `/kaji-maintainer-sweep` の close を含む）を含める。確認できる時期は親の `#### 確認できる時期` から
  [§ 確認できる時期の書き方](#確認できる時期の書き方) の書式で転記する
- 既存 open Issue の完全一致タイトルを検索して再利用し、親本文の
  `<!-- kaji-follow-up-issue: <issue-id> -->` マーカーで再実行時の重複を防ぐ
- マーカーは**行全体がマーカーだけの行**に限る。親本文は行全体が
  `<!-- kaji-follow-up-issue: <数字> -->` の行、follow-up 本文は行全体が
  `<!-- kaji-follow-up-parent: <親の issue_ref> -->` の行だけをマーカーとし、行の一部に同じ文字列を含む行
  （表・インラインコード・説明文）、ID が数字でない行、行中に CR を含む行は数えない。比較の前に各行の
  行末の CR だけを除く（CRLF の本文を受理する）
- マーカーの参照先を再利用できるのは、その Issue が **open** かつタイトル・親マーカーが
  一致する場合だけとする。close 済みの Issue は再利用しない
- follow-up 作成後に親マーカー追記が失敗した場合、再実行時は既存 open Issue を再利用する
- 同一タイトルが複数ある、follow-up 作成に失敗する、親マーカー追記に失敗する、または
  マーカーの参照先が close 済みの場合は `ABORT` とし、親 Issue を close しない
  （close 済み参照先は、親に未完了項目が残るのに追跡先が閉じている不整合であり、
  人間が親本文の更新・follow-up の reopen・マーカー行の削除のいずれかで解消する）

`kaji close finish` は、移管の申告と親本文が一致するときだけ、親 Issue を close する。`--follow-up <id>` なら、その ID の
マーカーがちょうど 1 つあること、`--follow-up none` なら、`### ワークフロー完了後の確認項目` に未チェックの項目がないことを
確かめる（[`kaji close`](../cli-guides/issue-close.ja.md)）。移管が必要かどうかの判断は、これまでどおり skill が行う。

移管は確認の完了を意味しない。follow-up Issue の各項目は、実施者が具体的証跡をコメントへ
記録して `[x]` に更新する。全項目完了後に、保守者が証跡を確かめて close する。
`/kaji-maintainer-sweep` は時期の来た follow-up を読み、保守者が示された計画を承認した後にだけ、証跡のコメント・
確認項目のチェック・close を書き込む（この close は保守者の close として扱う）。

## 確認できる時期の書き方

follow-up Issue の `## 確認できる時期`、または親 Issue の `### ワークフロー完了後の確認項目` 内に置く
`#### 確認できる時期` の書式の正本。見回りの skill（`/kaji-maintainer-sweep`）はこの書式を機械で読み、時期の来た follow-up だけを
確認対象にする。kaji-issue-close・kaji-issue-create は表を複製せず、本節を参照する。

見出しの直下に、箇条書きで 1 行 1 条件を書く。複数行はすべてを満たしたとき（AND）に時期が来たとする。
行末の全角括弧 `（…）` は理由の注記で、判定には使わない。待つ条件がなければ `- 即時` を書く。

| 書き方 | 時期が来た条件 |
|---|---|
| `- 即時` | 常に来た |
| `- 日付: YYYY-MM-DD 以降` | 今日 ≥ 日付 |
| `- close: #<n> の close の後` | Issue #n が closed |
| `- release: vX.Y.Z の後` | GitHub Release vX.Y.Z が公開済み（draft ではない）。tag があるだけでは来ていない |
| `- その他: <自由記述>` | 機械では判定しない（人か LLM が本文で判定する） |

- **パラメータ**: `YYYY-MM-DD` は日付、`#<n>` は Issue 番号、`vX.Y.Z` は release の版、
  `<自由記述>` は空でない任意の文に置き換える。これ以外の部分は表のとおりに書く
- **`release:` の判定手段（参考）**: `gh release view vX.Y.Z --json isDraft --jq .isDraft` が成功し
  `false` を返すこと。Release が存在しない（tag だけ、または未作成）ときは同コマンドが失敗し、
  「来ていない」とする。prerelease は draft ではないため公開済みに含める
- **AND と `その他:`**: `その他:` を含む場合、機械判定だけでは「来た」と確定しない。
  他の行がすべて来た場合に、人か LLM が本文で判定する
- **標準外の書き方**: 表にない書き方（例: 利用側 repo の `営業日:` / `deploy:`）は kaji の標準では使わない。
  書く場合は `その他:` の自由記述にする
- **親に記載がない場合**: `kaji-issue-close` は `- 即時` を既定にせず、`- その他:` で根拠を書く
  （手順の正本は [`kaji-issue-close/SKILL.md`](../../.claude/skills/kaji-issue-close/SKILL.md)
  「共通: ワークフロー完了後の確認項目の移管」）

例:

```markdown
## 確認できる時期

- release: v0.25.0 の後
- close: #546 の close の後（見回りの skill の導入後に確かめる）
```

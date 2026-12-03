# [設計] kaji 本体の文書（README がリンクする 4 文書を含む。ADR・RFC を除く）を英語正にする

Issue: #583

## 概要

`docs/` 配下の文書（`docs/adr/`・`docs/rfc/` と既存の `.ja.md` を除く）を、#264 の方式（base 名 = 英語正本、既存の日本語本文 = `.ja.md`）で英語にする。あわせて、英語化で変わる見出しを指すリンク・anchor と、文書の日本語の文を読むテストの期待値を英語に追随させる。

## 背景・目的

- `README.md` の Documentation 表（現行 485〜488 行目）が案内する 4 文書（`docs/ARCHITECTURE.md`・`docs/dev/workflow_overview.md`・`docs/dev/workflow-authoring.md`・`docs/dev/skill-authoring.md`）が日本語で、README 本文（現行 175 行目）は `workflow-authoring.md#ファイル配置` へ直接リンクしている。英語の README から日本語の節へ飛ぶ。
- #264 は `docs/dev/` などを「内部文書」として日本語のまま残すと決めたが、#582 の決定（2026-11-29）で、判断の記録（`docs/adr/`・`docs/rfc/`）を除く kaji 本体の文書をすべて英語正にする方針に変わった。skill 本体の英語化は #582 で完了済み（`028f14a`）。
- 利用者ストーリー（Issue 本文「到達したい状態」より）:
  - 英語話者の利用者として、workflow YAML を自分の repo 用に書き換えるとき、`workflow-authoring.md` で `official/` と `custom/` の区別、cycles、verdict の遷移を理解したい。
  - 英語話者の利用者として、skill を直す・足すとき、`skill-authoring.md` で入出力の契約を確認したい。
  - 導入を検討する人として、`ARCHITECTURE.md` で harness が何を決定的に行い、何を agent に任せるかを確認したい。
- 代替案と不採用理由:
  - 4 文書だけ先に英語化し残りを別 Issue にする → #582 の決定事項（2026-11-30 の作者の指摘「大きいので分割したはず」）で、文書の英訳は本 Issue に一本化済み。設計で再分割しない。
  - docs workflow で実行する → docs workflow はテストを変えず pytest も実行しないため、文書の日本語を読むテストが壊れたまま merge されうる（2026-12-04 の本文変更コメント）。保守者が `dev` 実行を選択済み。

## インターフェース

本 Issue は文書の変更で、コードの公開インターフェースは変えない。利用者から見える「契約」は、文書のパス・見出し（anchor）・言語の切り替えリンク・機械照合トークンである。

### 入力

- 対象文書の集合（2026-12-04 時点、worktree `88fd130` で棚卸し）。判定式: `find docs -name '*.md' -not -path 'docs/adr/*' -not -path 'docs/rfc/*' -not -name '*.ja.md'`

  | バッチ | 文書（行数 / かなを含む行数） |
  |---|---|
  | B1（README がリンクする 4 文書） | `docs/ARCHITECTURE.md`（768 / 473）、`docs/dev/workflow_overview.md`（83 / 44）、`docs/dev/workflow-authoring.md`（673 / 325）、`docs/dev/skill-authoring.md`（472 / 266） |
  | B2（残りの `docs/dev/`） | `workflow_completion_criteria.md`（329 / 188）、`workflow_guide.md`（558 / 354）、`development_workflow.md`（280 / 146）、`shared_skill_rules.md`（299 / 197）、`testing-convention.md`（242 / 143）、`labels.md`（196 / 87）、`incident-labels.md`（262 / 167）、`baseline-check.md`（113 / 60）、`docs_maintenance_workflow.md`（95 / 39）、`documentation_update_criteria.md`（63 / 43）、`implement-quickref.md`（38 / 24） |
  | B3（guides・operations） | `docs/guides/git-commit-flow.md`（275 / 118）、`docs/guides/git-worktree.md`（462 / 205）、`docs/operations/release/admin-setup.md`（210 / 90）、`runbook.md`（216 / 106）、`starter-sync-runbook.md`（214 / 130） |
  | B4（reference） | `docs/reference/python/` の 6 文書（`python-style.md` 197 / 77、`naming-conventions.md` 210 / 78、`type-hints.md` 334 / 84、`docstring-style.md` 246 / 92、`error-handling.md` 262 / 87、`logging.md` 364 / 142）、`docs/reference/testing-size-guide.md`（76 / 37） |
  | B5（索引・英語済み文書の残り・参照元） | `docs/README.md`（92 / 61）、既に英語で数行だけかなが残る `docs/cli-guides/failure-recovery.md`（1）・`docs/cli-guides/interactive-terminal-runner.md`（1）・`docs/reference/configuration.md`（2） |

  かなを含む行が 0 の base 文書（`cli-guides/` の残り、`concepts/`、`guides/*-starter.md`、`reference/stability.md`）は既に英語正で、変更しない。
- 参照元（リンク・anchor・節名の更新だけを行い、本文は訳さない）: `README.md`、`README.ja.md`、`llms.txt`、`docs/README.md`、`.claude/skills/**`、`.claude/agents/*.md`
- 文書の日本語を読むテスト: `tests/test_check_timing_format.py`、`tests/test_issue_close_follow_up_id.py`、`tests/test_skill_language.py`（下の「テスト戦略」で個別に扱う）

### 出力

- 区分 N（新規に英語正へ切り替える文書 = B1〜B4 と `docs/README.md`。作業開始時に `X.ja.md` が存在しない）ごとに:
  - `X.ja.md`: 刈り込み後の日本語本文。冒頭（H1 の直後）に `[English](X.md)（英語正本）` を置く（既存の `docs/cli-guides/watch.ja.md` と同じ形）。以後の追随は保証しない
  - `X.md`: 英語の本文。冒頭（H1 の直後）に `[日本語版](X.ja.md)` を置く（既存の `docs/cli-guides/watch.md` と同じ形。「日本語版」は漢字だけでかなを含まないため、検査の例外にならない）
- 区分 E（既に英語正で既存の日本語版を持つ文書 = `docs/cli-guides/failure-recovery.md`・`docs/cli-guides/interactive-terminal-runner.md`・`docs/reference/configuration.md`）: base の該当行だけを直す。既存の `X.ja.md`（256・416・320 行）の本文は上書きせず、変更は文書間リンクの付け替え（方針 § 4「日本語版からのリンク」）だけにする
- 英語見出しの anchor に追随したリンク（参照元の一覧は「方針」§ 4）
- 追随したテストの期待値（見出し・説明文だけ。機械照合の書式契約は不変）
- `docs/README.md` の翻訳ポリシー節を #582 の決定に合わせた英語の記述

### 使用例

利用者がたどる経路（変更後）:

```text
README.md「Documentation」表 → docs/dev/workflow-authoring.md（英語）
README.md 本文「workflow の置き場所」 → docs/dev/workflow-authoring.md#file-layout（英語の節）
docs/dev/workflow-authoring.md 冒頭の [日本語版] → docs/dev/workflow-authoring.ja.md（刈り込み後の日本語）
skill: [`workflow_completion_criteria.md` § Check timing formats](.../workflow_completion_criteria.md#check-timing-formats)
```

検査（実装・レビューで使う）:

```bash
# 対象 base 文書のかなを含む行を出す。出力が「例外の行」だけであること
find docs -name '*.md' -not -path 'docs/adr/*' -not -path 'docs/rfc/*' -not -name '*.ja.md' -print0 \
  | xargs -0 grep -nP '[\p{Hiragana}\p{Katakana}]'
```

### エラー（想定される失敗と扱い）

- 英語見出しの anchor と参照元のリンクがずれる → `make verify-docs`（`docs/`・`README.md`・`README.ja.md`・`.claude/skills/`・`AGENTS.md` の相対リンクと anchor を検査）で検出する。対象外の `.claude/agents/` は `python3 scripts/check_doc_links.py .claude/agents/` を追加で実行する。README の絶対 URL（`https://github.com/apokamo/kaji/blob/main/docs/...#anchor`）は checker の対象外なので、「テスト戦略」の手順で確認する
- 例外にできない日本語が残る → 言い換えて消す（例外を増やさない。下の「例外の行」）

## 制約・前提条件

- スコープ境界（Issue 本文）: 文書の英語化（刈り込みを含む）と、英訳に伴う文書を読むテストの期待値の追随に閉じる。`kaji_harness/` などのコード変更、機能追加、不具合修正を混ぜない
- 機械照合トークンの書式・skill と harness の照合ロジックは変えない（`.claude/skills/_shared/output-language.md` § 4）。`tests/test_check_timing_format.py` の `_EXPECTED_FORMS`（5 書式）、`issue-close` § 3 の置換行、follow-up マーカー行の形式は変えない
- 確認時期の 5 書式の正本は `docs/dev/workflow_completion_criteria.md` のまま。英訳後の見出しの下に、表の「書き方」列の文字列を日本語のまま置く
- 内容の判断（刈り込み・事実の修正）と翻訳を同じ commit に混ぜない。翻訳 commit のレビュー観点は意味が等しいかだけ
- `docs/adr/`・`docs/rfc/`・`AGENTS.md`・`CLAUDE.md`・skill 本体の英語化はスコープ外。skill へは「リンクの anchor と節名の表記」だけを変更する（完了条件 3 が skill からの参照を対象にしているため）
- コード・テストのコメントや docstring に残る日本語の節名（例: `kaji_harness/providers/markers.py:27` の「`BACK_*` プレフィックス拡張」、`kaji_harness/review_poll_evidence.py:17`、`tests/test_recovery_report.py:25`）はリンクではなく、変えるとコード変更になるため本 Issue では変えない（下の「影響ドキュメント」の残置事項）
- `make verify-docs` は `llms.txt` と `.claude/agents/` を検査しない（`Makefile:43`）
- 実装 step（`implement`）の timeout は 3600 秒、`implementation` cycle は最大 3 回（`.kaji/wf/official/dev.yaml:119-129`、`:26-30`）。翻訳量（約 7,600 行、うちかなを含む行約 4,300）は 1 attempt に収まらない可能性があるため、バッチ単位で commit し、`issue-implement` Step 1.5 の期限前 checkpoint（RETRY）で次の attempt が続きから再開できる構成にする（下の「方針」§ 2）

## 方針

### 1. 文書ごとの手順

手順は文書の区分で分ける。区分は作業開始時（`88fd130` 時点）の `X.ja.md` の有無で決まり、B5 の 3 文書（`failure-recovery.md`・`interactive-terminal-runner.md`・`configuration.md`）だけが区分 E、それ以外の対象（B1〜B4 と `docs/README.md`）は区分 N。

**区分 N（新規に英語正へ切り替える）**: 下の 1〜4 を行う。

1. **刈り込み・事実整合（日本語のまま）**: 対象文書を現行の実装・CLI・設定ファイル・skill と照合し、次の 3 種だけを直す。直した箇所は commit message に文書ごとに列挙する
   - 実装と食い違う記述の修正（一次資料のコード・設定のパスを commit message に書く）
   - 存在しない機能・廃止済みの運用（例: 削除済みの backend、旧ラベル名の現行運用としての説明）の削除
   - #264 の「内部文書は日本語」を前提にした記述の削除・修正
   判断に迷う記述は削らずに訳す（刈り込みは任意の最適化で、完了条件ではない）。「内部文書へ移す」先は ADR・RFC 以外に存在しないため、移動は行わない
2. **日本語版の保存**: `X.ja.md` が存在しないことを確かめてから（`test ! -e X.ja.md`。存在すれば区分 E として扱い、コピーしない。期限前 checkpoint 後の再開時も同じ確認で、作成済みの `.ja.md` を上書きしない）、刈り込み後の `X.md` を `X.ja.md` にコピーし、H1 直後に `[English](X.md)（英語正本）` を入れる。同一文書内の anchor（`(#…)`）は日本語の見出しのまま有効。別文書への anchor は方針 § 4「日本語版からのリンク」に従う
3. **英訳**: `X.md` を英語に置き換え、H1 直後に `[日本語版](X.ja.md)` を入れる。見出しは下の § 3 の固定名に合わせる。同一文書内の anchor リンク（`(#…)`）は英語の slug に直す。コードブロック内のコメントも英訳する（`tests/workflows/test_incident_labels_migration_large_local.py` が実行する `incident-labels.md` の `labeled()` は、コメントだけを訳しコードは変えない）
4. **参照元の追随**: その文書の見出しを指す参照元（§ 4）を、同じ commit で英語の anchor・節名に直す（commit ごとにリンク切れを残さない）

**区分 E（既に英語正・既存の日本語版あり）**: `X.ja.md` を作らない・コピーしない。base の `X.md` は方針 § 4・§ 5 の該当行（日本語の anchor・節名、事実の食い違い）だけを直す。既存の `X.ja.md` は方針 § 4「日本語版からのリンク」の付け替えだけを行い、本文は変えない（`interactive-terminal-runner.ja.md` の invocation 行のような日本語版側の古い記述も、#264 の方式どおり追随を保証しないため変えない）。

**既存の日本語版の保全の確認**: 作業開始時から存在する `.ja.md`（12 件: `docs/cli-guides/` の 7 件、`docs/concepts/` の 2 件、`docs/guides/*-starter.ja.md` の 2 件、`docs/reference/configuration.ja.md`）について、`git diff --unified=0 88fd130 -- <その 12 件>` の変更行（`+`/`-` の行）がすべてリンクの付け替え（行内の `](…)` の差だけ）であること。英語本文の混入やファイルの置き換えがないことを review-code が同じコマンドで照合する

### 2. commit とバッチの構成

- バッチ順: B1 → B2 → B3 → B4 → B5。B1 は README が案内する 4 文書で、利用者への効果が最も大きい
- 各バッチで `docs: prune <batch> before translation (#583)`（刈り込みがあれば）→ `docs: translate <batch> to English (#583)` の順に commit する。後者は `.ja.md` の作成・英訳・参照元の anchor 追随を含む
- テストの期待値の追随は、`docs/dev/workflow_completion_criteria.md` を英訳する B2 の翻訳 commit に含め、その commit の前に `make check` を通す（AGENTS.md: コード変更を含む commit の前は `make check` 必須）
- 翻訳は文書単位で独立しているため、実装者は subagent に文書ごとの英訳を並行して任せてよい（commit は main session が順に行う）。どの文書が終わったかは `X.ja.md` の有無と base のかな検査で repo から判定できるので、期限前 checkpoint 後の attempt はそこから再開する

### 3. 英語見出しの固定名（skill・参照元が既に使っている節名に合わせる）

#582 で英語化した skill は、リンクの表示名に英語の節名を既に書いている（例: `§ Check timing formats`）。英訳後の見出しをその名前に合わせ、表示名と anchor を一致させる。anchor は `scripts/check_doc_links.py` の `_slugify` が生成する値を正とする。

| 文書 | 現行見出し | 英語見出し |
|---|---|---|
| `workflow_completion_criteria.md` | `## 確認できる時期の書き方` | `## Check timing formats` |
| 同 | `## workflow 内完了条件と事後確認の分離` | `## Separating in-workflow completion criteria from post-workflow checks` |
| 同 | `### Issue 本文の形式` | `### Issue body format` |
| 同 | `## 各ステップの証跡責務` | `## Evidence duties of each step` |
| 同 | `### type 別に追加で確認する項目` | `### Items to check additionally per type` |
| 同 | `### 本文にチェックボックスがない場合` | `### When the body has no checkboxes` |
| 同 | `## follow-up Issue への移管` | `## Transfer to a follow-up Issue` |
| `shared_skill_rules.md` | verdict マーカー契約（producer / consumer） | `Verdict marker contract (producer / consumer)` |
| 同 | auto close keyword 回避規約 | `Auto-close keyword avoidance` |
| 同 | 後方互換（共通） | `Backward compatibility (shared)` |
| `workflow-authoring.md` | `ファイル配置` | `File layout` |
| 同 | `timeout と attempt deadline` | `Timeout and attempt deadline` |
| 同 | `終了コード` | `Exit codes` |
| 同 | `BACK_*` プレフィックス拡張 | `` `BACK_*` prefix extension `` |
| `skill-authoring.md` | verdict の選択基準 | `Choosing a verdict` |
| 同 | 手動実行（スラッシュコマンド） | `Manual execution (slash command)` |
| `testing-convention.md` | テストサイズ定義 | `Test size definitions` |
| 同 | テスト戦略の原則 | `Test strategy principles` |
| `baseline-check.md` | implement 開始時 | `At the start of implement` |
| `workflow_guide.md` | failure triage と自動再開 | `Failure triage and auto recovery` |
| 同 | dev-small 適用条件 | `dev-small applicability conditions` |
| `incident-labels.md` | 旧名からの移行手順 | `Migrating from the old names` |
| `git-worktree.md` | config overlay（`.kaji/config.local.toml`）は新規 worktree に引き継がれない | `Config overlay (.kaji/config.local.toml) is not carried over to a new worktree` |
| `ARCHITECTURE.md` | review-poll の承認証跡 | `review-poll approval evidence` |

表にない見出しは、意味の等しい自然な英語にする（固定名は参照元があるものだけ）。

### 4. 参照元の更新（棚卸し結果。実装時に grep で再確認する）

日本語の anchor（`grep -rnoP '\.md#[^)\s]*[\p{Hiragana}\p{Katakana}\p{Han}]'`）を持つ参照元:

- `.claude/skills/`: `_shared/output-language.md:59`、`issue-close/SKILL.md:87,268`、`issue-create/SKILL.md:112,113`、`issue-create/templates/issue-{feat,bug,refactor,docs}.md`、`issue-design/SKILL.md:642`、`issue-fix-ready/SKILL.md:144,159`、`issue-review-ready/SKILL.md:76,280`、`issue-implement/SKILL.md:71,140,172,291`、`issue-implement/references/pre-handoff-review.md:155`、`issue-small-change-execute/SKILL.md:60,63`、`issue-small-change-review/SKILL.md:64,65`、`i-doc-{fix,review,update,verify}/SKILL.md`、`issue-fix-code/SKILL.md:167`、`issue-fix-design/SKILL.md:180`、`issue-verify-code/SKILL.md:136`、`issue-verify-design/SKILL.md:134`、`release/SKILL.md:153`、`review-cycle/SKILL.md:37,174,194`
- `.claude/agents/kaji-code-reviewer.md:88`、`.claude/agents/kaji-incident-reviewer.md:129`
- `README.md:175`、`README.ja.md:164`（`workflow-authoring.md#ファイル配置`）
- `docs/reference/configuration.md:33,261`、`docs/cli-guides/failure-recovery.md:9`（日本語の節名 `§ failure triage と自動再開`）

英字だけの anchor でも、見出しの英訳で slug が変わるものは `make verify-docs` が検出するので、その結果に従って直す。skill の本文中の日本語の節名（例: `§ 確認できる時期の書き方`）は、参照先の英語見出しに合わせて英語の節名にする。

日本語版からのリンク（`.ja.md` から別文書の見出しへの anchor）:

- 方針: 日本語の読者を日本語にとどめるため、翻訳対象 base の日本語 anchor を指すリンクは、対応する `.ja.md` の同じ日本語 anchor へ付け替える（例: `../dev/shared_skill_rules.md#auto-close-keyword-回避` → `../dev/shared_skill_rules.ja.md#auto-close-keyword-回避`）。`.ja.md` は刈り込み後の日本語見出しを持つので anchor はそのまま有効。刈り込みで見出しが消えた場合は英語 base の新 anchor を指す
- 既存の `.ja.md`（区分 E の文書を含む、棚卸し結果）: `docs/cli-guides/github-mode.ja.md:31,196`（`shared_skill_rules.md#auto-close-keyword-回避`）、`docs/reference/configuration.ja.md:4`（`../README.md#翻訳ファイルのポリシーjamd`）・`:34`（`git-worktree.md#config-overlay-…`）・`:221`（`incident-labels.md#旧名からの移行手順`）。`docs/cli-guides/interactive-terminal-runner.ja.md:104,119,144` は英語のままの `configuration.md` の英字 anchor を指すので変えない
- 新規に作る `.ja.md`: コピー元の日本語本文が持つ別文書への日本語 anchor を、同じ方針で相手の `.ja.md` に付け替える（コピーと同じ commit。相手がまだ英訳前なら、相手の英訳 commit で付け替える）
- 確認: `make verify-docs` は `docs/` 配下の `.ja.md` と `README.ja.md` も走査するので、付け替え漏れは missing anchor として検出される。加えて `grep -rnoP '\]\((\.\./)*[\w./-]+(?<!\.ja)\.md#[^)]*[\p{Hiragana}\p{Katakana}\p{Han}][^)]*\)' docs README.ja.md --include='*.md'` の出力が `docs/adr/`・`docs/rfc/` を指すものだけであること（英語 base を日本語 anchor で指すリンクが残っていない）

README 系の扱い:

- `README.md`: 175 行目の anchor を `#file-layout` にする。Documentation 表の 4 文書の行に、既存の Interactive terminal runner の行と同じ形で `([Japanese](….ja.md))` を足す
- `README.ja.md`: 164 行目は base（英語）の `#file-layout` を指す。Documentation 表の 4 文書の行に、153 行目と同じ形の `（英語正本、[日本語版](….ja.md)）` 相当を足す
- `llms.txt`: 4 文書の項目に、既存項目と同じ形で `([Japanese](….ja.md))` を足す。日本語 anchor は持たないので他は変えない
- `docs/README.md`: 本文を英訳し、翻訳ポリシー節の「内部文書（`dev/` / `reference/python/` / `adr/` / `rfc/` 等）は日本語のまま維持し、英語化の対象外」「base 名でも本文が日本語のままの文書が残っている」を、#582 の決定（`docs/adr/`・`docs/rfc/` は判断の記録として書いた言語のまま残し、それ以外は base 名 = 英語正、日本語版は `.ja.md` として残してよい）に置き換える。各行の概要に日本語版へのリンクを足す

### 5. 事実整合の既知事項（刈り込みの段階で直す）

- `docs/cli-guides/interactive-terminal-runner.md:163` は Codex の skill invocation 行を `$<skill> を実行してください。` と書くが、現行の `kaji_harness/prompt.py:115` は `f"${step.skill} — run this skill."`（Codex 以外は `:116` の ``f"Run the skill `{step.skill}`."``）を返す。実装に合わせて `` `$<skill> — run this skill.` `` に直す（例外にしない）
- `docs/cli-guides/failure-recovery.md:9`・`docs/reference/configuration.md:33,261` は、参照先の英語見出し（§ 3）に合わせる
- `docs/dev/skill-authoring.md` の allowlist 箇条（現行 112〜113 行目）は「リンク先（`docs/` の日本語の anchor など）」を例に挙げる。英語化後は `docs/` の base 文書の anchor が英語になるため、例を `.ja.md`・`docs/adr/`・`docs/rfc/` の日本語 anchor に直す
- README の行番号は Issue 本文（223・385〜388 行目）から現行 175・485〜488 行目に移動している。内容は同じ

### 6. 例外の行（完了条件 1。文書ごとの列挙）

日本語のまま残してよいのは次の 2 種の文字列を、その文字列として示す行だけ。それ以外のかなは言い換えて消す。

- (a) `.claude/skills/_shared/output-language.md` § 4 の機械照合トークン（確認時期の 5 書式、`issue-close` § 3 の置換行の固定部分、旧形式の `- **経路**:` など）
- (b) 同 § 3・§ 5 が既存の Issue・コメントを読むために残す日本語見出し（`ja` 列の文字列）

| 文書 | 例外の行（内容で特定する。行番号は英訳で変わる） |
|---|---|
| `docs/dev/workflow_completion_criteria.md` | (1) `## Check timing formats` の表の 5 行（「書き方」列の `` `- 即時` `` / `` `- 日付: YYYY-MM-DD 以降` `` / `` `- close: #<n> の close の後` `` / `` `- release: vX.Y.Z の後` `` / `` `- その他: <自由記述>` ``。2 列目の条件は英訳する）。(2) 同節のパラメータ説明・`AND と その他:`・標準外の書き方・親に記載がない場合の各箇条で、`` `- 即時` `` / `` `その他:` `` / `` `- その他:` `` をトークンとして示す行。(3) 同節と `### Issue body format` の例のコードブロック内の時期の行（例: `- release: v0.25.0 の後`、`- close: #546 の close の後（…）`。行末の全角括弧の注記の中身は英語にする）。(4) `issue-close` § 3 の置換行の固定部分（`- その他: 親の記載「…」は標準の書き方ではない`・`- その他: 親 Issue … に確認できる時期の記載がない`）を示す行があればその行。(5) 既存の Issue の日本語見出しを示す行: 新設する「日本語の見出しで書かれた既存の Issue」の例（`## 完了条件` / `### ワークフロー完了後の確認項目` / `#### 確認できる時期` を含むコードブロック）と、follow-up Issue の旧見出し `## 確認できる時期` を文字列で示す行 |
| `docs/dev/skill-authoring.md` | skill に日本語を残してよい箇所（allowlist）の箇条（現行 111〜112 行目付近）のうち、旧形式の `` `- **経路**:` `` を文字列で示す行。現行 108 行目の「確認できる時期の 5 書式」は書式の文字列を示していないので英訳する |
| 上記以外の対象文書 | 例外なし（かなを含む行は 0） |

`docs/dev/workflow_completion_criteria.md` の (5) を残す理由: `tests/test_skill_language.py::test_completion_heading_names_match_existing_japanese_headings` は、`output-language.md` § 5 の `ja` 列が「書き直さない既存 Issue の見出し」と一致することを、この文書に `\n## 完了条件\n`・`\n### ワークフロー完了後の確認項目\n`・`\n#### 確認できる時期\n` があることで確かめている。英語版の `### Issue body format` の例は English 名の見出し（`## Completion criteria` / `### Post-workflow checks` / `#### When it can be checked`）にし、既存の日本語見出しの例は別の `###` 節（例: `### Existing Issues with Japanese headings`）に置く。こうすると `tests/test_check_timing_format.py::test_issue_body_format_example_matches_canonical_forms` が `### Issue body format` 節で数える時期ブロックは 1 つのままで、`test_skill_language.py` の当該テストは変更不要になる。

実装中に上の表にない行を残す必要が出た場合は、(a)・(b) のどちらに当たるかを示して Issue の作業報告コメントに追記し、review-code で照合する。(a)・(b) に当たらない行は言い換える。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 英語正の範囲 | `docs/`（`docs/adr/`・`docs/rfc/`・既存 `.ja.md` を除く）を英語正にする | #582 の決定事項（2026-11-29 の show-and-grill Q3、2026-11-30 の作者の指摘）、本 Issue の重要判断 | 判定式 `find docs … -not -path 'docs/adr/*' -not -path 'docs/rfc/*' -not -name '*.ja.md'` で対象を固定し、バッチ B1〜B5 に分けた |
| 方式 | base 名 = 英語、既存の日本語 = `.ja.md`、以後の追随は保証しない | #264、本 Issue「変更方針」 | 切り替えリンクの形を既存の `watch.md` / `watch.ja.md` に揃えた |
| 実行する workflow | `dev` で実行し、文書を読むテストの期待値を追随させる | 保守者が 2026-12-04 の相談で選択（案 A）、本文変更コメント | テストの追随を B2 の翻訳 commit に含め、`make check` を通す |
| `type:` ラベル | `type:chore`（feat 相当の経路） | 本 Issue の重要判断（ラベル選択は AI の仮定、two-way door） | `.claude/skills/_shared/design-by-type/feat.md` の構成で設計した |
| 機械照合トークンの扱い | 訳さない。テストは見出し・説明文の期待値だけ追随する | `.claude/skills/_shared/output-language.md` § 4、本 Issue の完了条件 1・7 とスコープ境界 | 例外の行を文書ごとに列挙（方針 § 6）。`_EXPECTED_FORMS` と置換行の照合は変えない |
| 刈り込み → 翻訳、commit を分ける | 内容の判断と翻訳を混ぜない | 本 Issue「変更方針」、#268 / #272 の前例 | 文書ごとに 刈り込み commit → 翻訳 commit。刈り込みは実装との食い違い・廃止済み記述・#264 前提の記述の 3 種に限る |
| `skill-authoring.md` の内容 | 現行の内容を訳すだけ | 本 Issue の重要判断（AI の仮定）。#582 は `028f14a` で merge 済み | #582 で入った記述（機械照合トークンの列挙など）を含む現行の内容を訳す。新しい規約は足さない |
| 英語見出しの名前 | skill が既に使っている英語の節名に合わせる | AI の仮定。根拠: #582 で英語化した skill のリンク表示名（例: `§ Check timing formats`、`§ verdict marker contract`）。確認先: review-design・`make verify-docs` | 方針 § 3 の表で固定 |
| 日本語見出しの例の置き場所 | 英語版の `### Issue body format` の例は English 名、既存の日本語見出しの例は別節に置く | AI の仮定。根拠: `output-language.md` § 2（既定 `en` の出力は English 名）・§ 3（既存の日本語見出しも読む）と、2 つのテストの検査範囲。確認先: review-design・`make check` | `test_skill_language.py` を変えずに済む配置にした（方針 § 6） |
| `README.ja.md` のリンク先 | base（英語）を指し、日本語版へのリンクを併記する | AI の仮定。根拠: `README.ja.md:153` の既存の書き方（英語正本 + 日本語版）。two-way door。確認先: review-code | 方針 § 4 |
| 翻訳量と timeout | バッチ単位で commit し、期限前 checkpoint で再開する。翻訳は subagent に並行で任せてよい | AI の仮定。根拠: `dev.yaml` の implement timeout 3600 秒・cycle 3 回、`issue-implement` Step 1.5。確認先: implement の進捗 | 方針 § 2。Issue の分割は行わない（#582 の決定で一本化済み。分割はスコープ変更で人間が決める） |

未決の one-way door はない。

## テスト戦略

### 変更タイプ

- docs-only の変更 + 文書を読む既存テストの期待値の追随（runtime code は変えない）

### docs-only / metadata-only / packaging-only の場合

#### 変更固有の検証

1. **かな検査（完了条件 1）**: 「インターフェース」の使用例のコマンドの出力が、方針 § 6 の例外の行だけであること。文書ごとに出力を例外表と照合する
2. **切り替えリンク・日本語版の保全（完了条件 2）**: 区分 N の文書ごとに `X.ja.md` が存在し、`X.md` の H1 直後に `[日本語版](X.ja.md)`、`X.ja.md` の H1 直後に `[English](X.md)` があること（`for f in …; do test -f "${f%.md}.ja.md" && grep -q '\[日本語版\]' "$f"; done` 相当）。区分 E と作業開始時から存在する `.ja.md` 12 件は、方針 § 1「既存の日本語版の保全の確認」の `git diff` 照合で、本文が上書きされていないことを確かめる
3. **リンクと anchor（完了条件 3・6）**:
   - `make verify-docs` が通る
   - `python3 scripts/check_doc_links.py .claude/agents/` が通る（`verify-docs` の対象外）
   - 日本語 anchor が残っていない: `grep -rnP '\.md#[^)\s]*[\p{Hiragana}\p{Katakana}\p{Han}]' README.md README.ja.md llms.txt .claude docs --include='*.md' --include='*.txt'` の出力が `.ja.md` 内のリンクと `docs/adr/`・`docs/rfc/` だけ
   - README の絶対 URL の anchor: `README.md` の `https://github.com/apokamo/kaji/blob/main/docs/…#…` を相対パスに読み替え、`scripts/check_doc_links.py` の見出し slug と照合する（一時スクリプトで確認し、結果を作業報告に書く）
4. **事実整合（完了条件 5）**: 刈り込み commit ごとに、直した記述と一次資料（コード・設定のパス）を commit message に列挙する。review-code が照合する
5. **翻訳の意味の等価（完了条件 9 の review-code）**: 翻訳 commit は刈り込み後の日本語（`X.ja.md`）と英語（`X.md`）が同じ commit に並ぶので、節ごとに対照できる
6. **`docs/README.md` のポリシー（完了条件 4）**: 翻訳ポリシー節が #582 の決定と一致することをレビューで確認する

#### 既存テストの期待値の追随（完了条件 7）

追随するのは見出し・説明文を読む期待値だけ。`_EXPECTED_FORMS`・`_PARAMETER_PATTERNS`（`<自由記述>` を含む）・置換行・follow-up マーカー行の形式・照合ロジックは変えない。

| テスト | 変える期待値 | 変えないもの |
|---|---|---|
| `tests/test_check_timing_format.py` | `_CANONICAL_HEADING`（→ `## Check timing formats`）、`_CANONICAL_NAME`（→ `Check timing formats`。skill のリンク表示名 `§ Check timing formats` に含まれる）、`_TABLE_HEADER`（→ 英訳後の表ヘッダー。例 `` | Form | When the time has come | ``）、`test_issue_body_format_example_matches_canonical_forms` の節名（→ `### Issue body format`）、`test_canonical_release_condition_requires_published_release` の `draft ではない`・`tag があるだけでは来ていない`（→ 英訳後の release 行の文言） | `_EXPECTED_FORMS`、`format_to_pattern`、`_timing_heading_re`（English 名と日本語名の両方を受ける）、`_ORIGINAL_BODY`、置換行の照合 |
| `tests/test_issue_close_follow_up_id.py` | `_LINE_RULE_CRITERIA`（`行全体がマーカーだけの行` → 英訳後の文言。skill 側の `_LINE_RULE_SKILL` と同じ `only a line that is the marker and nothing else` を文書でも使い、コメントの「#583 の英訳まで」の注記を外す） | `_FULL_LINE_MARKER_RE`、マーカー行の形式、検出の判定 |
| `tests/test_issue_close_follow_up_id.py`（続き） | `criteria.index("## follow-up Issue への移管")`（現行 588 行）の見出し名（→ `## Transfer to a follow-up Issue`。方針 § 3 の固定名） | 移管節の中で照合する規則の内容 |
| `tests/test_skill_language.py` | なし（方針 § 6 の配置で既存の日本語見出しの例が残るため） | すべて |

`test_format_table_exists_only_in_canonical_file` は `docs/**/*.md`（`.ja.md` を含む）を走査する。英訳後の `_TABLE_HEADER` は英語のヘッダーなので、日本語のヘッダーを持つ `workflow_completion_criteria.ja.md` は一致せず、正本は base の 1 か所のまま判定される。

その他、対象文書を読むテスト（`tests/test_skill_rebuttal.py` の `rebuttal.md` を含むこと・旧文言を含まないこと、`tests/test_starter_skills.py` の `starter-fix`・`starter_repo:`、`tests/test_skill_baseline_precheck_worktree.py` のコマンド例、`tests/workflows/test_incident_labels_migration_large_local.py` の `labeled()`）は、パス・識別子・コードを照合するので訳しても変わらない。`make check` で確認し、FAIL したものは同じ基準（見出し・説明文の期待値だけ追随）で扱う。

#### 恒久テストを追加しない理由

`docs/dev/testing-convention.md` の 4 条件に沿う:

1. **独自ロジックがない**: 変更は文書の本文と、既存テストの期待値の文字列だけで、新しい分岐・変換を持たない
2. **既存の検査で担保される**: リンク・anchor は `make verify-docs`（`scripts/check_doc_links.py`、`tests/test_check_doc_links.py` の実 docs E2E）、機械照合の書式は既存の `tests/test_check_timing_format.py`・`tests/test_issue_close_follow_up_id.py`・`tests/test_skill_language.py` が引き続き検査する
3. **壊れ方が検出できる**: 英訳で見出し・anchor・書式を壊すと、上の既存テストと `verify-docs` が FAIL する
4. **一度きりの検査**: 「base 文書にかなが残らない」は英語化の完了時点の検査で、恒久テストにすると例外の行の維持コストが本 Issue の範囲を超える（新しい恒久テストの追加は Issue のスコープ外「テスト追加」に当たる）

### 長時間 acceptance の配置

該当なし。根拠:

- acceptance は、かな検査（grep、数秒）、`make verify-docs`（link checker、数秒）、`python3 scripts/check_doc_links.py .claude/agents/`（数秒）、README の絶対 URL の anchor 照合（一時スクリプト、数秒）、`make check`（lint・format・typecheck・workflow 検証・pytest。dev workflow の各 Issue が implement で毎回実行している検証）で、nested `kaji run`・外部 agent を含む dogfooding・fix ごとの新環境での反復はない
- 置き場所の step は `implement`（T = 3600 秒）。25% は 900 秒。必要な検証 1 回の所要時間の根拠は実測: 2026-12-04 に本 worktree（`8517552`、変更前）で `make check`（lint・format・typecheck・validate-workflows・pytest の全体）を 1 回実行し、`/usr/bin/time` で 199.8 秒（pytest は 5840 passed / 7 skipped、196.4 秒）。文書の英訳は pytest の対象数を変えず、追随するテストの期待値は文字列だけなので、所要時間は変わらない。他の検証（かな検査・`make verify-docs`・`check_doc_links.py .claude/agents/`・README 絶対 URL の照合）は合計数十秒。検証 1 回の見積もりは約 4 分で 900 秒以下のため、長時間 acceptance には該当しない
- 参考（同じ attempt に複数回置く場合の上限）: `make check` を B2 の commit 前と最終確認の 2 回、失敗時の再実行を 2 回まで、計 4 回 × 200 秒 = 800 秒 + その他の検証 60 秒 + R 360 秒 = 1,220 秒で、検証だけでは T の 3600 秒の 34% に収まる。翻訳作業の時間は検証とは別に方針 § 2 のバッチ commit で attempt をまたぐ
- 翻訳そのものは acceptance ではなく作業量で、方針 § 2 のバッチ commit と期限前 checkpoint で attempt をまたぐ

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 判断の記録で書いた言語のまま残す（#582 の決定）。新しい技術選定もない |
| docs/ARCHITECTURE.md | あり | 英語化の対象（B1） |
| docs/dev/ | あり | 全文書が英語化の対象（B1・B2） |
| docs/reference/ | あり | `python/` の 6 文書と `testing-size-guide.md` を英語化（B4）、`configuration.md` の anchor を追随（B5、区分 E）。既存の `configuration.ja.md` は文書間リンクの付け替えだけ |
| docs/cli-guides/ | あり | `failure-recovery.md` の節名、`interactive-terminal-runner.md` の事実整合（B5、区分 E）。既存の `github-mode.ja.md` の文書間リンクの付け替え（本文は変えない） |
| docs/guides/・docs/operations/ | あり | 英語化の対象（B3） |
| docs/README.md | あり | 英訳と翻訳ポリシー節の更新（B5） |
| README.md / README.ja.md / llms.txt | あり | anchor の追随と日本語版リンクの追加 |
| .claude/skills/・.claude/agents/ | あり（リンクのみ） | 英語見出しへの anchor・節名の追随。skill 本文の翻訳はしない |
| AGENTS.md | なし | スコープ外（#582）。docs への参照は anchor を持たない |
| tests/ | あり（期待値のみ） | テスト戦略の表の 2 本 |

残置事項（本 Issue では変えない）: `kaji_harness/` と `tests/` のコメント・docstring にある日本語の節名（例: `kaji_harness/providers/markers.py:27`、`kaji_harness/review_poll_evidence.py:17`、`kaji_harness/script_exec.py:48`、`tests/test_recovery_report.py:25`、`tests/test_runner_pr_context.py:9`）。リンクではなく動作に影響しないが、英訳後の節名と食い違う。コード変更を混ぜないスコープ境界のため、別 Issue の候補として作業報告に記録する。

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #583 本文・重要判断 | https://github.com/apokamo/kaji/issues/583 | 対象範囲、完了条件 1〜9、例外の行の定義、スコープ境界、`dev` 実行・`type:chore` の決定 |
| Issue #582 決定事項 | https://github.com/apokamo/kaji/issues/582 | `docs/adr/`・`docs/rfc/` を除いて英語正、日本語版は `.ja.md` として残してよい。文書の英訳は #583 に一本化 |
| Issue #264 | https://github.com/apokamo/kaji/issues/264 | base 名 = 英語正本、`.ja.md` = 任意の日本語訳の方式 |
| 出力言語の規則 | `.claude/skills/_shared/output-language.md` § 3・§ 4・§ 5 | 機械照合トークンは訳さない。既存の日本語見出し（`ja` 列）も読む。確認時期の 5 書式の正本は `workflow_completion_criteria.md` |
| 確認時期の書式の正本 | `docs/dev/workflow_completion_criteria.md` §「確認できる時期の書き方」 | 5 書式の表と例。英訳後もこの文書が正本 |
| 既存の英語正本と日本語版の形 | `docs/cli-guides/watch.md`・`docs/cli-guides/watch.ja.md` の 1〜3 行目 | `[日本語版](watch.ja.md)` / `[English](watch.md)（英語正本）` |
| 文書の翻訳ポリシー（現行） | `docs/README.md`「翻訳ファイルのポリシー（.ja.md）」 | 「内部文書は日本語のまま維持」— #582 で変わった記述 |
| link checker | `scripts/check_doc_links.py`、`Makefile:42-43` | 相対リンクと anchor（`_slugify`）を検査。対象は `docs/ README.md README.ja.md .claude/skills/ AGENTS.md` |
| 文書を読むテスト | `tests/test_check_timing_format.py`、`tests/test_issue_close_follow_up_id.py:311-316,587-592`、`tests/test_skill_language.py:178-193` | 見出し `## 確認できる時期の書き方`・表ヘッダー・release 行の文言・`行全体がマーカーだけの行`・既存の日本語見出しを読む |
| Codex の skill invocation 行 | `kaji_harness/prompt.py:99-116` | Codex は `f"${step.skill} — run this skill."`、他は ``f"Run the skill `{step.skill}`."``。`interactive-terminal-runner.md:163` の日本語の記述は古い |
| implement の timeout と cycle | `.kaji/wf/official/dev.yaml:26-30,119-129` | implement timeout 3600 秒、`implementation` cycle 最大 3 回 |
| 期限前 checkpoint | `.claude/skills/issue-implement/SKILL.md` Step 1.5 | 進捗があれば RETRY で次の attempt が続きから再開する |
| テストの 4 条件 | `docs/dev/testing-convention.md` | 恒久テストを追加しない場合の判断基準 |

# [設計] 配布する skill を英語正にし、成果物の出力言語を利用側が選べるようにする

Issue: #582

## 概要

`.claude/skills/` と `.claude/agents/` を英語正にし、agent が作る成果物（Issue コメント・設計書・PR 本文など）の言語を
`.kaji/config.toml` の `[output] language` で選べるようにする。harness が agent に渡す指示文と harness 自身が書く報告を英語にし、
`AGENTS.md` を英語の唯一の agent 向け指示にして `CLAUDE.md` を廃止する。

## 背景・目的

Issue #582「目的」のとおり。skill は利用側 repo が読み書き換える配布物だが、45 個中 42 個が日本語で英語話者は直せない。
一方で出力言語の設定がないため、skill を英語にすると日本語運用の repo（kaji 自身を含む）が日本語の成果物を受け取れなくなる。

### ユースケース

1. **英語話者の利用者**として、starter から作った repo の skill を自分の規約に合わせて書き換えるために、英語の skill を読みたい。
2. **英語話者の利用者**として、設定を書かずに `kaji run` して、英語の成果物と英語の harness 報告を受け取りたい。
3. **日本語運用の保守者**として、`.kaji/config.toml` に `[output] language = "ja"` を 1 行足し、Issue コメント・設計書・PR 本文を日本語で受け取り続けたい。
   既存の日本語見出しの Issue（例: `## 完了条件`）も、そのまま skill に読ませたい。
4. **手動起動の skill を使う保守者**として（例: `/pr-fix`）、harness を経由しなくても同じ出力言語で成果物を得たい。
5. **kaji の保守者**として、skill の正本を英語 1 言語で持ち、言語指定を 1 か所（config）で検査して agent の種類に関係なく届けたい。

### 代替案と不採用理由

| 案 | 不採用理由 |
|----|-----------|
| 英語版と日本語版の skill を並べて持つ | Q1 で不採用（二重管理で動く文書と読む文書がずれる） |
| 出力言語を `AGENTS.md` に書く | Q4 で不採用（agent 種類依存・値を検査できない） |
| 機械照合する見出しも出力言語にそのまま翻訳し、照合側を全言語分の alternation にする | 任意言語を受け付ける（Q5）ため列挙が閉じない。下記「機械照合の方針」で言語非依存の marker / 固定トークンに寄せる |
| harness 報告を出力言語に従わせる | Q5 で不採用（言語ごとの文面をコードに持たない） |

## インターフェース

### 入力

#### 1. 設定 `[output] language`（新規）

```toml
# .kaji/config.toml
[output]
language = "ja"   # 省略時は "en"
```

| 項目 | 内容 |
|------|------|
| 型 | `str`（Pydantic で検証） |
| 書式 | BCP 47 の言語タグの形 `^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$`（例: `en` / `ja` / `pt-BR` / `zh-Hant`）。前後空白は不可。大文字小文字は保持し、見出し対応表の引き当てには小文字化した primary subtag（`ja-JP` → `ja`）を使う |
| 既定 | `[output]` 表または `language` key が無いとき `"en"` |
| 受け付ける値の範囲 | 書式に合えば任意の言語（Q5: harness は言語ごとの文面を持たないため値を限定しない）。言語名の辞書照合はしない |
| overlay | `.kaji/config.local.toml` では上書きしない（repo のチームで決める値のため。overlay に `[output]` があっても読まない。`docs/reference/configuration.md` に明記） |
| エラー | 型が文字列でない / 書式違反 / `[output]` が table でない → `ConfigLoadError`（既存の他 key と同じ扱い。`kaji run` は起動前に失敗し、`kaji config output-language` は exit 2） |

kaji の repo 自身の `.kaji/config.toml` には `[output] language = "ja"` を書く（Issue 完了条件・Q6）。

#### 2. CLI `kaji config output-language`（新規・read-only）

```
kaji config output-language [--workdir DIR]
```

`cmd_config_default_branch`（`kaji_harness/commands/config.py:80`）と同じ形。`KajiConfig.discover()` で実効値を解決して stdout に
`<tag>\n` を出す。exit 0: 成功、exit 2: config 不在・不正（stderr に診断）。provider の解決は不要なので `get_provider()` は呼ばない。

#### 3. `build_prompt` の引数（変更）

`kaji_harness/prompt.py` の `build_prompt(...)` に keyword-only 引数 `output_language: str` と `language_rules_path: str` を足す。
runner（`kaji_harness/runner.py:644` の agent 経路）は `self.config.output.language` と
`<paths.skill_dir>/_shared/output-language.md`（repo root 相対）を必ず渡す。直接呼び出し用に既定値 `"en"` / `".claude/skills/_shared/output-language.md"` を持つ。

### 出力

#### 1. agent に渡す指示文（`prompt.txt`）

- 全文を英語にする（skill invocation 行、`## Session start protocol`、`## Context variables`、`## Execution deadline`、`## Output requirements`、verdict の YAML 例と publish コマンドの placeholder）。
  `interactive_terminal_common.py:395` が使う `skill_invocation_line` も英語になる（codex の `$<skill>` 形式は維持）。
- コンテキスト変数に `output_language` を足す。
- 新しい節 `## Output language` を常に入れる（設定の有無に関係なく。未設定なら `en` と書かれる）。内容（方針・文言は実装で確定）:
  - 人が読む成果物（Issue コメント、Issue / PR の本文と title、設計書、verdict の reason / evidence / suggestion）を `<output_language>` で書く
  - コード・識別子・コマンド・verdict の status 値・HTML marker・機械照合トークンは訳さない
  - 見出しの書き方・読み方は `<language_rules_path>` に従う
- 対象は `runner.py` で `build_prompt` を呼ぶ agent 経路だけ。`exec`（例: `review-poll`）と `exec_script`（例: `start`）の step は
  `_dispatch` が `build_prompt` の前に戻るため対象外（`runner.py:604-628`）。
- verdict の形式・status 候補・publish の契約は変えない（文面の英訳のみ）。

#### 2. 見出しの規則の文書 `.claude/skills/_shared/output-language.md`（新規・唯一の定義）

skill 配下に置き、starter が配る `_shared/` に含まれる。指示文（パスで参照）と手動起動の skill（相対リンクで参照）の両方から読む。定めること:

1. **出力言語の決め方**: 指示文の `output_language`。無い（手動起動）なら `kaji config output-language` を実行して得る。コマンドが失敗したら `en`。
2. **書く規則**: 見出し・本文は出力言語で書く。skill に書かれた英語の見出し名を、下の対応表に出力言語の列があればその文字列そのままで、無ければ同じ意味に訳して書く。
   機械照合トークン（下の 4.）は訳さない。
3. **読む規則**: skill が英語名で指す見出しは、英語名・対応表のどの言語列の文字列・または出力言語で同じ意味の見出しのいずれでも同じ見出しとして読む。
   出力言語に関係なく、書き直さない既存の日本語見出し（例: `## 完了条件`・`## 設計書`）も読む（AI の仮定 4・完了条件 68）。
4. **機械照合トークンの一覧**（訳さない・grep / jq で照合される語）と、各照合箇所の正本へのリンク。
5. **見出し対応表**: 英語名 | `ja` の見出し。kaji の skill が名指しする決まった見出し（Issue テンプレート `issue-create/templates/*.md` の見出し、
   `## Completion criteria` ↔ `## 完了条件`、`### Post-workflow checks` ↔ `### ワークフロー完了後の確認項目`、`#### When it can be checked` ↔ `#### 確認できる時期`、
   `## Design document` ↔ `## 設計書` ほか）。`ja` 列は現行の日本語見出しの文字列と同一にする（既存 Issue と新しい日本語出力が同じ文字列になる）。

#### 3. harness が agent を通さずに書く報告（英語に固定）

対象（AST で docstring を除いた文字列定数に仮名・漢字を含むもの。`6521fe4` で計測、行数は概算）:

| ファイル | 行数 | 内容 |
|---------|-----:|------|
| `kaji_harness/issue_start.py` | 93 | 着手報告コメント、NOTE 以外の本文 |
| `kaji_harness/prompt.py` | 71 | 指示文（上記 1.） |
| `kaji_harness/verdict.py` | 40 | verdict formatter への指示文（`verdict.py:52`）と fallback parser の正規表現（`理由:` `根拠:` `ステータス:`） |
| `kaji_harness/recovery/report.py` | 38 | 復旧報告 |
| `kaji_harness/recovery/incident.py` | 22 | incident Issue 本文 |
| `kaji_harness/scripts/baseline_precheck.py` | 13 | `## Baseline Check 結果` の表、verdict suggestion |
| `kaji_harness/scripts/codex_review_poll.py` | 8 | verdict reason / suggestion |
| `kaji_harness/recovery/handler.py` | 6 | triage コメントの見出し |
| `kaji_harness/scripts/review_poll_entry.py` | 5 | verdict suggestion |
| `kaji_harness/state.py` / `starter_tracking.py` / `scripts/issue_start.py` | 各 2 | 進捗表示・snapshot の説明・verdict |
| `kaji_harness/runner.py` / `scripts/run_watched.py` / `watch/loop.py` | 各 1 | stderr 表示・help・watch の通知見出し |

- これらを英語にする。出力言語の設定は参照しない（Q5）。
- **例外（日本語を残す）**: `verdict.py:98,105,214` の fallback parser の正規表現 `理由:` / `根拠:` / `ステータス:`。agent 出力を読む側で、
  verdict の契約（受け付ける形式）を変えない（完了条件 75）。英語の対応語の追加もしない（契約変更になるため）。
- docstring とコメントは変えない（決定事項「`kaji_harness/` のコメントと docstring の言語」）。

#### 4. `AGENTS.md`（英語化・統合）と `CLAUDE.md`（削除）

- `AGENTS.md` を英語にし、`CLAUDE.md` の 3 節（Claude Code Memory、Code Intelligence、Development Skills の表）を統合する。
- ルートの `CLAUDE.md` を削除し、参照を直す（下記「方針 5」）。

### 使用例

```bash
# 日本語運用の repo
cat >> .kaji/config.toml <<'EOF'
[output]
language = "ja"
EOF
kaji config output-language          # => ja
kaji run .kaji/wf/official/dev.yaml 123   # prompt.txt に output_language: ja と ## Output language 節が入る

# 手動起動の skill（例: /pr-fix）の手順の中
LANG_TAG=$(kaji config output-language 2>/dev/null || echo en)
```

```python
# tests（Small）
prompt = build_prompt(step, "1", state, wf, issue_context=ctx, output_language="ja",
                      language_rules_path=".claude/skills/_shared/output-language.md")
assert "- output_language: ja" in prompt and "## Output language" in prompt
```

## 制約・前提条件

- **契約不変**: verdict の形式・status・step の遷移・`kaji-verdict` marker・skill 間の契約（`kaji issue comment --verdict-*` など）を変えない。
  skill の手順・判定基準を変えない。翻訳中に見つけた手順の誤りは別 Issue に切り出す（Issue「スコープ境界」）。
- **docstring / コメント不変**: `kaji_harness/` の docstring とコメントは日本語のまま。
- **ADR / RFC は日本語のまま**: skill が参照する `docs/adr/008-no-backward-compat-layer.md` と `docs/rfc/github-labels-standardization.md` は訳さない（AI の仮定 2）。
- **`docs/` の英訳は #583**: 本 Issue で触る `docs/` は、契約・規約・設定の内容が変わる箇所（影響ドキュメント）に限る。文章全体の英訳はしない。
- **release 停止**: 本 Issue の merge から #583 の merge まで release しない（決定事項）。本 Issue の作業はこれに依存しない。
- **ADR 008 との関係**: ADR 008 決定 1 は旧フォーマットの読み取りを禁じる。一方で本 Issue の決定（Q7「既存の日本語見出しの Issue・設計書は書き直さない」）と
  完了条件 68・76（既定の英語の repo でも既存の日本語見出しを読み、英訳後も判定が変わらない）は、書き直さない既存 Issue のデータを読むことを要求している。
  本設計の旧日本語の読み取りは、この要求の範囲（Issue 本文・コメントに残る見出しと照合トークン）に限り、コードの旧形式・旧版への分岐は作らない。
  照合の読み取り側の語は `_shared/output-language.md` の対応表と機械照合トークン一覧の 1 か所で列挙する（review-design で確認を求める）。
- **Claude Code の前提**: `CLAUDE.md` 廃止後は Claude Code が `AGENTS.md` を読むことに依存する（2.1.277 以降、一部セッションは 2.1.281 以降）。

## 方針

### 1. 出力言語の仕組み（実装の最初の commit 群）

1. `kaji_harness/config.py`: `OutputConfig(language: str = "en")` dataclass と Pydantic の `_OutputSection` を足し、`KajiConfig.output` に持つ。
   `_parse_output(path, data)` は overlay を読まない。
2. `kaji_harness/commands/config.py` / `parser.py` / `main.py`: `kaji config output-language` を足す。
3. `kaji_harness/prompt.py`: 指示文を英訳し、`output_language` 変数と `## Output language` 節を足す。`runner.py` は config 値と規則文書のパスを渡す。
4. `.kaji/config.toml` に `[output] language = "ja"` を足す。

### 2. harness 報告の英訳

上表のファイルの文字列を英訳し、文言を照合するテストを直す（`tests/test_baseline.py:394` の `## Baseline Check 結果` など）。

### 3. 機械照合の方針（完了条件 76）

skill の手順が grep / jq で文字列を照合する箇所を、`6521fe4` の `.claude/skills/` と `.claude/agents/` 全体から列挙した
（`grep` / `sed` / `awk` / `jq` の `test()` / `capture()` / `startswith()` で、仮名・漢字・`^#`・`\*\*` を含むものを抽出し目視で分類）。

#### 3a. 言語非依存で変えない照合（翻訳の影響なし）

| 照合 | 箇所 |
|------|------|
| `<!-- kaji-verdict: step=... status=... -->` の 1 行目照合 | `issue-design` / `issue-fix-design` / `issue-fix-code` / `issue-fix-ready` / `issue-review-ready` / `issue-implement` / `i-doc-update` / `i-dev-final-check` / `i-doc-final-check` / `issue-small-change-execute` / `issue-small-change-review` |
| `type:` ラベルの `startswith("type:")` | `issue-design` / `issue-review-design` / `issue-review-ready` / `issue-implement` / `issue-review-code` |
| `<!-- kaji-follow-up-issue: N -->` / `<!-- kaji-follow-up-parent: #N -->` | `issue-close` |
| `^Workflow aborted:`（harness の stderr。既に英語） | `incident-cycle` / `review-cycle` |
| `## [Unreleased]`（CHANGELOG。既に英語） | `release` |
| `> **Worktree**:` / `> **Branch**:`（harness が書く NOTE。既に英語） | `_shared/worktree-resolve.md` / `issue-close` |
| auto-close hazard の正規表現・PR URL・SHA・時刻の正規表現・review evidence の jq | `issue-small-change-review` / `i-pr` / `issue-close` / `pr-fix` / `pr-verify` / `review` |

#### 3b. 翻訳で影響を受ける照合と新しい照合方法

| ID | 照合（現行） | 箇所 | 新しい方法 |
|----|-------------|------|-----------|
| M1 | `grep -q '^## 設計書'`（設計書の二重添付防止） | `i-dev-final-check` Step 7.5-1 | 添付するとき見出しの直前の行に言語非依存の marker `<!-- kaji-design-attachment -->` を書く（見出しは出力言語。`ja` は対応表で `## 設計書`）。照合は `tr -d '\r'` の後、`awk` でコードフェンス（3 文字以上の `` ` `` / `~`。同じ文字で同じ長さ以上の行で閉じる。バッククォートの開始候補は、続く文字列にバッククォートを含む場合は開始にしない（GFM と同じ。行頭のインラインコードをフェンスと誤認しない。PR #614 退行 1））の外の行だけを `^(<!-- kaji-design-attachment -->$\|## 設計書)` で照合する（marker は行全体の一致。文中に引用した marker の行と、コードフェンス内の例は数えない。PR #614 指摘 1、#618 と同じ規則）。`## 設計書` は書き直さない既存 Issue の読み取り |
| M2 | `grep -c '^## Pre-Handoff Review$'` | `issue-review-code` Step 1.4、`issue-implement/references/pre-handoff-review.md:93` | 変えない。`## Pre-Handoff Review` は既に英語の機械照合トークンとし、出力言語に関係なく訳さない（`_shared/output-language.md` の一覧に載せる） |
| M3 | `grep -cE '^- \*\*経路\*\*:'`（無ければ `BACK_IMPLEMENT`） | 同上 | 書く側（`issue-implement` の Pre-Handoff Review 出力書式）を機械照合トークン `- **Route**:` に固定（訳さない）。照合は `grep -cE '^- \*\*(Route\|経路)\*\*:'`。`経路` は既存コメントの読み取り |
| M4 | `## 完了条件` 内の `### ワークフロー完了後の確認項目` の抽出、その中の `#### 確認できる時期` ブロックの抽出・見出し重複の検出 | `issue-close` § 共通（agent が手順に従って抽出。grep ではない） | skill は英語名（`## Completion criteria` / `### Post-workflow checks` / `#### When it can be checked`）で書き、読む規則（方針 3 の文書 3.）と対応表で日本語見出しも同じ見出しとして読む。`issue-create` のテンプレートと `i-dev-final-check` / `i-doc-final-check` / `issue-design` Step 2.5 の同見出しの記述も同様 |
| M5 | 確認できる時期の書式の語（`- 即時` / `- 日付: YYYY-MM-DD 以降` / `- close: #<n> の close の後` / `- release: vX.Y.Z の後` / `- その他: <自由記述>`）の判定と、標準外の行の `その他:` への置換 | `issue-close` § 3、`issue-close/templates/follow-up-issue.md`、`issue-create` と templates、正本 `docs/dev/workflow_completion_criteria.md` § 確認できる時期の書き方 | **#538 で確定した 5 書式と転記規則をそのまま維持する**。5 書式は出力言語に関係なく訳さない機械照合トークンとし（既定 `en` の repo でも `ja` の repo でも同じ文字列を書き、同じ文字列を読む）、`_shared/output-language.md` の機械照合トークン一覧に正本へのリンクとともに載せる。出力言語を適用するのは、`- その他: <自由記述>` の自由記述部分と、行末の理由注記 `（…）` の中身だけ（どちらも判定に使わない）。`issue-close` § 3 の転記規則も変えない: 正本に一致する行は注記ごと原文のまま転記、一部が合わない行は `- その他: 親の記載「<元の行の本文>」は標準の書き方ではない` に置換、時期の記載が無い親は `- その他: 親 Issue [issue_ref] に確認できる時期の記載がない。…`、`- 即時` を既定にしない。英訳した skill ではこれらの書式と置換文の固定部分を原文の文字列で引用する（allowlist）。正本の表は変更しない。`tests/test_check_timing_format.py` は書式の検証を維持し、翻訳に依存する見出し・説明文の照合だけを追随させる（下記） |

M5 の正本は `docs/dev/workflow_completion_criteria.md` § 確認できる時期の書き方 のまま変えない（#538 の決定。本 Issue では表も文章も触らない。文章の英訳は #583 で、書式の語は #583 でも訳さない機械照合トークンとして扱う前提）。
`tests/test_check_timing_format.py` は、書式の契約の検証と、翻訳に依存する照合を分けて扱う（`6521fe4` の行番号）:

- **維持する（変えない）**: 正本からの書式パターンの導出（`_canonical_patterns`、`_PARAMETER_PATTERNS`、`_EXPECTED_FORMS`、`_ANNOTATION_PATTERN`）、
  正本の表が人間決定どおり・1 か所だけであること（`_TABLE_HEADER` による走査、:213-231・:262-270）、標準・標準外の判定（:165-190）、
  正本 `docs/dev/workflow_completion_criteria.md` 側の照合（`_CANONICAL_HEADING`・`### Issue 本文の形式`・docs 内の `#### 確認できる時期` の例。docs は本 Issue で訳さないため日本語のまま一致する。:231-247）、
  `issue-close` が `[check_timing]` を定義し、置換文の固定部分（`- その他: 親 Issue [issue_ref] に確認できる時期の記載がない`）を含むこと、
  skill が正本の節へリンクすること（`workflow_completion_criteria.md` と節名 `確認できる時期の書き方` を含むリンク先 anchor。docs の節名は変わらないため維持）。
- **翻訳に追随させる**: skill・テンプレート側の見出しと説明文の日本語完全一致。
  - `_template_timing_examples`（:139-146）の `#### 確認できる時期` を英語名 `#### When it can be checked` に直す（issue-create テンプレートの時期ヒント行。:249-255 の検査が例を抽出できるように）
  - `_TIMING_HEADING_RE`（:30。:118-136 で使用）を、英語名と日本語名（docs の例）の両方に一致させる
  - follow-up テンプレートの節の検査（:194-206）の `## 確認できる時期` / `## 未完了の確認項目` を英語名（`## When it can be checked` / `## Unchecked items`。最終の名前は `_shared/output-language.md` の対応表で決め、テストは対応表の英語名を参照する）に直す
  - `issue-close` の節の検査（:288-293）の節名 `## 共通: ワークフロー完了後の確認項目の移管` と見出し `#### 確認できる時期` を英語名に直し、説明文 ``"`- 即時` を既定値にしない"`` は同じ規則を表す英語文（`- 即時` のトークンを含む）の照合に直す
- 英語名は `_shared/output-language.md` の対応表から引き、テスト内に重複して書かない（対応表の英語名と `ja` 列の対応も Small テストで確認する）。
M5 は旧書式専用の読み取りを追加しない（書式自体が変わらないため。ADR 008 決定 1 との緊張も生じない）。

### 4. skill / subagent 定義の英訳（commit の順序）

仕組み（方針 1〜3）の commit の後、まとまりごとに commit する。各 commit は skill の文面を照合するテスト（`tests/` で `.claude/skills` / `SKILL.md` を読む 97 ファイルのうち該当するもの）の照合を英語に直し、`make check` を通す。

1. `_shared/`（`output-language.md` 新規、`critical-decision-checklist.md`、`design-by-type/`、`implement-by-type/`、`rebuttal.md`、`promote-design.md`、`worktree-resolve.md`、`skill-tmp-resolve.md`、`report-unrelated-issues.md`）
2. Issue lifecycle: `issue-create`（templates 含む）/ `issue-review-ready` / `issue-fix-ready` / `issue-start` / `issue-close`（templates 含む）/ `grill-me`
3. 設計・実装サイクル: `issue-design` / `issue-review-design` / `issue-fix-design` / `issue-verify-design` / `issue-implement`（references・templates 含む）/ `issue-review-code` / `issue-fix-code` / `issue-verify-code` / `i-dev-final-check` / `baseline-precheck`
4. docs サイクル: `i-doc-update` / `i-doc-review` / `i-doc-fix` / `i-doc-verify` / `i-doc-final-check`
5. PR・review: `i-pr` / `pr-fix` / `pr-verify` / `review` / `review-poll` / `review-cycle`
6. dev-small: `issue-small-change-execute` / `issue-small-change-review`
7. kaji repo 専用: incident 系（`incident-cycle` / `incident-investigate` / `incident-review` / `incident-fix` / `incident-verify` / `incident-report`）/ release 系（`release` / `release-starter`）/ starter 追随（`update-starter` / `review-starter-update`）/ watch 系（`run-watched` / `watch-triage`）/ `kaji-run-verify` / `series-create`（既に英語。日本語行 0 の確認のみ）/ `herdr-kaji-launch`（同）
8. `.claude/agents/kaji-code-reviewer.md` / `kaji-incident-reviewer.md`

訳すときの規則（`docs/dev/skill-authoring.md` にも書く）:

- 手順・判定基準・verdict の status・遷移・コマンドは変えない。訳語の都合で条件を緩めたり強めたりしない。
- 人が読む成果物の見出し・本文は英語名で書き、冒頭（または `_shared/` 参照の節）で「`_shared/output-language.md` に従い出力言語で書く」と示す。
  成果物を書く skill は全て、この参照を持つ（テストで確認）。
- 日本語を残してよい箇所（allowlist）: M1・M3 の既存日本語の読み取り、M5 の 5 書式と `issue-close` § 3 の置換文の固定部分（訳さない機械照合トークン）、`_shared/output-language.md` の対応表の `ja` 列、
  vendored の `show-and-grill` の利用者の言語の例示 1 行。allowlist は `tests/` の 1 か所に置き、ファイルと行の文字列で指定する。
- `docs/` への相対リンクは維持する（`make verify-docs`）。リンク先の docs は日本語のまま（#583 で英訳）。

### 5. `AGENTS.md` / `CLAUDE.md`

1. `AGENTS.md` を英訳し、`CLAUDE.md` の Claude 向けの記述（auto-memory を使わない、Serena を使わない、skill の一覧表）を統合する。
2. ルートの `CLAUDE.md` を削除する。
3. 参照を直す（`6521fe4` の `grep -rn 'CLAUDE\.md'` で特定）:
   - `Makefile:43` の `verify-docs` の引数から `CLAUDE.md` を除く
   - `tests/test_check_doc_links.py:820`（`test_repo_verify_docs_args_have_no_broken_links` の引数リスト）から `CLAUDE.md` を除き、`AGENTS.md` を足して `make verify-docs` と同じ引数にする
   - skill 8 ファイル: `i-doc-update` / `i-doc-review` / `i-doc-fix` / `i-doc-verify` / `issue-design` / `issue-review-ready` / `_shared/design-by-type/feat.md` / `_shared/implement-by-type/feat.md`（英訳の commit の中で `AGENTS.md` に置換）
   - `docs/dev/docs_maintenance_workflow.md` / `docs/dev/documentation_update_criteria.md`（参照箇所だけ `AGENTS.md` に直す）
4. 利用者向けの前提条件（`README.md` § Prerequisites と `README.ja.md` の同節）に Claude Code が `AGENTS.md` を読む条件を書く:
   通常 2.1.277 以降、Amazon Bedrock・telemetry 無効など一部のセッションは 2.1.281 以降。既定の Project instructions（`claude-md-or-agents-md`）では
   作業フォルダか上位に `CLAUDE.md`（`CLAUDE.local.md`・`.claude/CLAUDE.md` を含む）があると `AGENTS.md` を読まない（`claude-md-and-agents-md` で両方）。
   `AGENTS.md` を読む組み込み plugin を `/plugin` で無効にすると読まない。2.1.276 以前から更新した直後の最初のセッションでは読まない場合がある。
   公式文書の 2 つの節へリンクする。
5. final-check の証跡として `git grep -n 'CLAUDE\.md' -- ':!draft/'` の出力が許容箇所（完了条件 72 の列挙）だけであることを記録する（final-check の作業。設計では手順のみ定める）。

### 6. 影響ドキュメントと CHANGELOG

- `CHANGELOG.md` の `## [Unreleased]` に BREAKING（ADR 008 の 3 要素）:
  - 壊れる契約: 出力言語の設定が無いと agent の成果物と harness の報告が英語になる。`CLAUDE.md` 廃止。Pre-Handoff Review の `- **Route**:`（確認できる時期の書式は #538 のまま変えないため BREAKING に含めない）。
  - 影響の判定方法: `grep -n '^\[output\]' .kaji/config.toml` が空なら影響あり。
  - 対処: `[output]\nlanguage = "ja"` を足す。
- `docs/reference/configuration.md`: `[output] language` の型・既定・検証・overlay 非対応・挙動。
- `docs/dev/skill-authoring.md`: 英語で書く規約、出力言語の扱い、`_shared/output-language.md` への参照、allowlist の扱い、機械照合トークンを訳さないこと。
- `docs/cli-guides/`: `kaji config` の説明がある場合は `output-language` を足す（実装時に該当ファイルを確認）。
- `docs/operations/release/starter-sync-runbook.md`: starter の `CLAUDE.md` を削除し英語の `AGENTS.md` を入れること、`[output]` の既定が英語であることを追随項目に足す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| skill の正本の言語 | 英語だけ。日本語訳を並べない | 人間決定: show-and-grill Q1（作者の回答 A）。Issue #582「決定事項」、[決定記録](https://github.com/apokamo/kaji/issues/582#issuecomment-7257207849) | 日本語を残す allowlist を 3 種（既存日本語の読み取り・対応表の `ja` 列・show-and-grill の例示）に限定し、テストで検査 |
| kaji の repo にだけある skill | 全部英語にする | 人間決定: Q2（A） | 方針 4 の commit 7 に列挙 |
| skill の外の文書 | ADR / RFC を除き英語正。prompt.py・AGENTS.md・CLAUDE.md を含む。`docs/` の英訳は #583 | 人間決定: Q3（C2）、2026-11-30 の作者の回答（2 Issue に分ける） | 本 Issue で触る `docs/` は契約・設定・規約が変わる箇所だけ |
| 作業の分け方 | #582（dev）と #583（docs）の 2 Issue。本 Issue をさらに分けない | 人間決定: 2026-11-29〜30 の作者の指示 | commit の順序を方針 1〜6 で定めた（仕組み → harness 報告 → 照合 → skill のまとまり → AGENTS.md） |
| release の停止 | #582 merge から #583 merge まで止める | 人間決定: 2026-11-30 の作者の回答 | 本 Issue の作業には影響なし（記録のみ） |
| `kaji_harness/` の docstring・コメント | 変えない | 人間決定: 2026-11-30 の作者の回答 | AST で docstring を除いた文字列定数だけを対象にした |
| `AGENTS.md` / `CLAUDE.md` | 本 Issue で扱う。`AGENTS.md` を英語の正本にし `CLAUDE.md` を廃止 | 人間決定: 2026-11-30 の作者の回答と実験（Issue 決定事項） | 参照箇所の修正対象を方針 5 に列挙。README の前提条件を置き場とした |
| 出力言語の指定の場所 | `.kaji/config.toml` だけ。harness が指示文に入れる。手動 skill は `kaji config` で読む | 人間決定: Q4（A） | `[output] language`、`kaji config output-language`、`## Output language` 節 |
| harness が自分で書く報告の言語 | 英語に固定。設定に従わない | 人間決定: Q5（A） | 対象ファイルを AST で列挙。`verdict.py` の fallback parser の日本語正規表現は agent 出力を読む側なので残す（verdict 契約不変） |
| 未設定時の既定 | 英語。CHANGELOG に BREAKING。kaji 自身は `ja` を明示 | 人間決定: Q6（A） | 既定値 `"en"`、BREAKING の 3 要素を方針 6 に記載 |
| 見出しの言語 | 見出しも出力言語。skill は英語名。意味で対応づける規則を 1 か所に。既存の日本語見出しは書き直さない | 人間決定: Q7（B） | `_shared/output-language.md` に書く規則・読む規則・対応表（`ja` 列は現行の日本語見出しと同一）・機械照合トークン一覧を置く |
| 設定の key 名と値の書式 | `[output] language`、BCP 47 形の言語タグ、既定 `en`、overlay 非対応 | AI の仮定（Issue「AI の仮定」1）。根拠: 命名は後で直せる。BCP 47 形にすると対応表の引き当てが決定的になり、任意の言語も受け付けられる（Q5 と両立）。検査先: `/issue-review-design` | — |
| ADR 008 と既存日本語の読み取り | 書き直さない既存 Issue の見出し・照合トークンだけを読む（M1・M3・M4）。M5 は書式を変えないため旧書式の読み取り自体が生じない。コードの旧版分岐は作らない | 人間決定: Q7「書き直さない」と完了条件 68・76。AI の仮定 4（読む規則は出力言語に関係なく既存の日本語見出しを読む）。検査先: `/issue-review-design` | 読み取り側の語を `_shared/output-language.md` と正本の表に列挙し、allowlist テストで散在を防ぐ |
| 機械照合する語の扱い（M1・M3） | 見出しは出力言語＋言語非依存 marker（M1）、ラベルの語は訳さない固定トークン（M3）。`## Pre-Handoff Review` は現行どおり（M2） | AI の仮定（two-way door）。根拠: 出力言語は任意の言語を取り得る（Q5）ため、出力言語の文字列への照合は列挙が閉じない。marker と固定トークンは後で語を足す・変えることができる。Q7 は Issue 本文・設計書の見出しの方針で、M3 は見出しではなくラベルの語。検査先: `/issue-review-design`、本 Issue のテスト（4 組み合わせ）、事後確認の実走 | — |
| 確認できる時期の書式（M5） | #538 の 5 書式・単一の正本・`issue-close` の転記規則を維持し、訳さない機械照合トークンとして扱う。出力言語は `その他:` の自由記述と理由注記の中身だけに適用 | 人間決定: #538 の完了条件と保守者の決定記録（https://github.com/apokamo/kaji/issues/538#issuecomment-6728244845 。`release:` の成立条件を含む）。#582 完了条件 75（skill 間契約を変えない）。review-design 指摘 1 で設計 `ca34dcf` の書式置換案を撤回 | 書式の語・置換文の固定部分を skill の allowlist に載せ、正本と契約テストの書式検証を変えないことを方針に明記。テストの見出し・説明文の照合は翻訳に追随させる（verify-design 退行 1） |
| ADR・RFC を日本語のまま参照 | 支障なし | AI の仮定（Issue「AI の仮定」2）。検査先: `/issue-review-code`、事後確認の実走 | — |
| 英語 skill による日本語見出しの取り違え | 実用上問題ない頻度 | AI の仮定（Issue「AI の仮定」3）。検査先: 事後確認の実走。取り違えが起きても Q7 は変えず規則（対応表）を補う | grep 照合（M1〜M3・M5）はこの仮定に含めずテストで確認 |
| 翻訳の進め方 | 一括（1 PR）。commit はまとまりごと | Issue「重要判断」2 件目（作者の 2 Issue 方針）。commit 順は設計で決める two-way door | 方針 4 の順序 |

one-way door の未決: なし（Q1〜Q7 と 2026-11-29〜30 の作者の回答で確定済み。本設計は範囲内の詳細化と two-way door の仮定のみ）。

## テスト戦略

### 変更タイプ

実行時コード変更（`config.py` / `commands/` / `prompt.py` / `runner.py` / harness の報告）＋ skill 文書の変更（文面照合テストの更新）。

### Small テスト

- **config**: `[output]` 無し → `language == "en"`。`language = "ja"` / `"pt-BR"` → 保持。書式違反（`""`、`" ja"`、`"ja\n"`、`"日本語"`、数値、`[output]` が table でない）→ `ConfigLoadError`。
  `config.local.toml` に `[output]` があっても値が変わらない。
- **prompt**: `output_language="ja"` で `- output_language: ja` と `## Output language` 節と規則文書のパスが入る。既定（`"en"`）でも節が入り `en` を指定する。
  指示文全体に仮名・漢字が無い（`issue_ref` などの注入値は fixture を英数字にする）。verdict の YAML 例・publish コマンド・status 候補の構造が変わらない（既存テストを英語の文面に直して維持）。
  codex の `$<skill>` 形式の invocation 行を維持。
- **harness 報告**: `issue_start` / `recovery.report` / `recovery.incident` / `recovery.handler` / `baseline_precheck` / `codex_review_poll` / `review_poll_entry` / `watch.loop` が生成する本文に仮名・漢字が無い。
  出力言語を `ja` にした config でも同じ本文（設定を参照しない）。
- **文字列定数の検査**: `kaji_harness/` の AST で docstring を除いた文字列定数に仮名・漢字が無い（allowlist: `verdict.py` の fallback parser の 3 正規表現）。
- **skill の日本語検査**: `.claude/skills/` と `.claude/agents/` の全ファイルで仮名を含む行が allowlist の行だけ（完了条件 62）。
- **成果物を書く skill の参照**: Issue コメント・本文・設計書・PR を書く skill が `_shared/output-language.md` を参照している。
- **時期の書式（M5）**: `tests/test_check_timing_format.py` の書式検証（正本からのパターン導出・標準／標準外の判定・正本 1 か所）を変えずに通し、英訳後のテンプレート・`issue-close`・`issue-create` の例が #538 の正本から導出したパターンに一致し続けることを確かめる。翻訳に依存する見出し・説明文の照合は、方針 3b の後の一覧のとおり英語名に追随させる。
  加えて、英訳後の `issue-close` § 3 が置換文の固定部分（`- その他: 親の記載「` / `」は標準の書き方ではない` / `- その他: 親 Issue ` / `に確認できる時期の記載がない`）を原文のまま含み、`- 即時` を既定にしない旨を保持していることを確認する。

#### 機械照合の 4 組み合わせ（完了条件 76）

組み合わせ: (1) 変更前の日本語の Issue 本文・コメント × 出力言語未設定（既定 `en`）、(2) 同じ入力 × `ja`、(3) `en` の新しい出力、(4) `ja` の新しい出力。
照合は出力言語の設定を参照しないため、(1) と (2) は同じ判定になることを同じ fixture で確かめる。各セルに「無い」場合の反例 fixture も置く。

| 照合 | 入力 (1)(2) | 期待 (1)(2) | 入力 (3) | 期待 (3) | 入力 (4) | 期待 (4) | 反例（全組み合わせ） |
|------|-------------|-------------|----------|----------|----------|----------|--------------------|
| M1 設計書の添付 | 本文に `## 設計書` 節 | 見つかる → 添付をスキップ | `<!-- kaji-design-attachment -->` + `## Design document` | 見つかる → スキップ | marker + `## 設計書` | 見つかる → スキップ | 添付の無い本文（`## 設計` を含む本文、marker を文中に引用した本文、コードフェンス内に marker や `## 設計書` の例を置いた本文も）→ 見つからない → 添付する |
| M2 Pre-Handoff Review 見出し | コメントに `## Pre-Handoff Review` | 見つかる | 同じ | 見つかる | 同じ（訳さない） | 見つかる | 見出しの無いコメント → 0 件 → `BACK_IMPLEMENT` |
| M3 経路の行 | `- **経路**: subagent` | 見つかる → Step 1.5 へ | `- **Route**: subagent` | 見つかる → Step 1.5 へ | `- **Route**: subagent`（訳さない） | 見つかる → Step 1.5 へ | 行の無いコメント、`- **Routes**:`、行頭以外の `**経路**:` → 0 件 → `BACK_IMPLEMENT` |
| M4 事後確認・時期ブロック | `## 完了条件` / `### ワークフロー完了後の確認項目` / `#### 確認できる時期` | 未チェック項目と時期の行を抽出 | `## Completion criteria` / `### Post-workflow checks` / `#### When it can be checked` | 同じ項目・行を抽出 | 対応表の `ja` 列＝(1) と同じ見出し | 同じ項目・行を抽出 | 節の無い本文 → follow-up なし。`#### 確認できる時期` と `#### When it can be checked` の重複 → 見出し重複で `ABORT` |
| M5 時期の書式 | `- 即時` / `- 日付: 2027-01-01 以降` / `- close: #12 の close の後` / `- release: v1.2.3 の後`（注記 `（理由）` 付きを含む）/ `- その他: 何か` | 各行が正本に一致 → 注記ごと原文のまま転記。`その他:` は機械判定せず人か LLM が判定 | 同じ 5 書式（英語の出力でも訳さない。`その他:` の自由記述と注記の中身は英語。例 `- その他: after the rollout`） | (1) と同じ判定・転記 | 同じ 5 書式（`その他:` の自由記述と注記は日本語） | (1) と同じ判定・転記 | `- 営業日: 3`、`- release: 1.2.3`、`- immediate`（訳した語）→ 標準外 → `- その他: 親の記載「…」は標準の書き方ではない` に置換。`#### 確認できる時期` が無い・`- ` 行 0 行 → `- その他: 親 Issue #N に確認できる時期の記載がない。…`（`- 即時` にしない） |

検証の手段:

- M1〜M3: skill の該当 bash ブロック（`grep` のコマンド）を SKILL.md から抽出し、`kaji issue view` を fixture の `cat` に置換して実 `bash` で実行する
  （`tests/test_skill_rebuttal_markers.py` と同じ方式。subprocess のため Large(local) に分類）。skill の文面とテストが乖離しない。
- M4・M5: agent が手順に従って読む照合なので、agent の挙動そのものは in-workflow で決定的に試験できない。テストでは
  (a) `_shared/output-language.md` の対応表を読み、英語名から `ja` 列を引くと現行の日本語見出しと一致すること（(1)(2)(4) が同じ文字列になる根拠）、
  (b) 正本の時期の表から導出したパターンで上表の入力が期待の判定になること、
  (c) `issue-close` が英語名と規則文書を参照していること、を確かめる。agent が実際に取り違えないことは事後確認の実走（日本語指定で `dev` / `docs` を通す）で確認する。

### Medium テスト

- `kaji config output-language` を `cmd_*` 関数経由で tmp の repo に対して呼ぶ: 未設定 → `en`、`ja` → `ja`、書式違反 → exit 2 と stderr、config 不在 → exit 2（`tests/test_config_default_branch.py` と同じ形）。
- runner の agent 経路: tmp の config に `[output] language = "ja"` を置き、mock の CLI で 1 step 走らせ、attempt の `prompt.txt` に `output_language: ja` と `## Output language` が入る。
  `exec` / `exec_script` の step では `prompt.txt` を作らない（既存の dispatch テストに観点を足す）。
- `scripts/check_doc_links.py` を `make verify-docs` と同じ引数（`CLAUDE.md` 無し・`AGENTS.md` あり）で実行して 0 件（`tests/test_check_doc_links.py` の E2E を更新）。

### Large テスト

- M1〜M3 の bash ブロックの実行（上記。`large_local`）。
- `kaji config output-language` を実 subprocess（`python -m kaji_harness.cli ...`）で起動し、stdout とexit code を確認（既存の `*_large_local` の CLI 起動テストと同じ形）。
- 実 agent（Claude / Codex）での出力言語の確認は in-workflow では行わない。理由: 外部 agent の起動を伴い非決定的で、workflow を RETRY しても同じ結果にならない。
  Issue の「ワークフロー完了後の確認項目」1 件目（日本語指定で `dev` / `docs` を最後まで通す）で確認する。

### 長時間 acceptance の配置

該当なし。nested full workflow・外部 agent を含む dogfood（日本語指定での `dev` / `docs` の実走、starter 追随後の実走）は
Issue 本文の「ワークフロー完了後の確認項目」に置かれており（fix-ready の処置で移動済み、`kaji_harness/workflow.py:32-33` の理由）、
本 workflow の step では実行しない。in-workflow の検証は pytest（Small / Medium / Large(local)）と `make check` / `make verify-docs` だけで、
いずれも既存の implement step の範囲（1 回の `make check` は数分）に収まる。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定なし。ADR 008 は変えない（本 Issue の読み取り範囲は「制約」に記載） |
| docs/ARCHITECTURE.md | なし | モジュール構成は変わらない（config の 1 項目と CLI の 1 サブコマンドの追加のみ） |
| docs/dev/skill-authoring.md | あり | skill を英語で書く規約、出力言語、`_shared/output-language.md`、機械照合トークン、allowlist |
| docs/dev/workflow_completion_criteria.md | なし | M5 の書式と転記規則は #538 のまま維持し、正本を変えない（文章の英訳は #583） |
| docs/dev/docs_maintenance_workflow.md / documentation_update_criteria.md | あり | `CLAUDE.md` の参照を `AGENTS.md` に |
| docs/reference/configuration.md | あり | `[output] language` |
| docs/cli-guides/ | 要確認 | `kaji config` の説明があれば `output-language` を足す |
| docs/operations/release/starter-sync-runbook.md | あり | starter の `CLAUDE.md` 削除・英語 `AGENTS.md`・出力言語の既定 |
| README.md / README.ja.md | あり | Prerequisites に Claude Code が `AGENTS.md` を読む条件 |
| CHANGELOG.md | あり | BREAKING |
| AGENTS.md / CLAUDE.md | あり | 英訳・統合 / 削除 |
| docs/guides/python-starter.md / .ja.md | なし（本 Issue） | starter が現在配る `CLAUDE.md` の説明。starter 追随（事後確認 2 件目）で直す |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #582 決定事項・完了条件 | https://github.com/apokamo/kaji/issues/582 | Q1〜Q7、release 停止、`AGENTS.md`/`CLAUDE.md`、完了条件 62〜81 |
| show-and-grill の決定記録 | https://github.com/apokamo/kaji/issues/582#issuecomment-7257207849 | Q4「指示文に入るので agent の種類に依存しない。値を検査できる」、Q5「文面を 2 組持つと二重管理」、Q7「見出しを探すのは agent だけ」 |
| Claude Code memory: instruction files | https://code.claude.com/docs/en/memory#choose-which-instruction-files-load | 既定 `claude-md-or-agents-md` は `CLAUDE.md` があれば `AGENTS.md` を読まない。`claude-md-and-agents-md` で両方（Issue の fix-ready 処置表で 2026-12-02 に確認された記述） |
| Claude Code memory: AGENTS.md unavailable | https://code.claude.com/docs/en/memory#when-agentsmd-support-is-unavailable | 「Reading `AGENTS.md` directly requires Claude Code v2.1.277 or later.」「Before v2.1.281, some sessions, such as those on Amazon Bedrock or with telemetry disabled, read `CLAUDE.md` files only.」 |
| BCP 47 | https://www.rfc-editor.org/info/bcp47 | 言語タグの構文（primary language subtag + 任意の subtag）。設定値の書式の根拠 |
| ADR 008 | docs/adr/008-no-backward-compat-layer.md | 決定 1「旧フォーマット読み取り…を実装しない」、決定 2 BREAKING の 3 要素、決定 3 cross-skill 契約は CLI/harness 層 |
| runner の dispatch | kaji_harness/runner.py:604-656 | `exec` / `exec_script` は `execute_exec` / `execute_script` で戻り、agent 経路だけが `build_prompt` を呼ぶ（:644） |
| 指示文 | kaji_harness/prompt.py | `skill_invocation_line`、`build_prompt` の日本語の文面（約 71 行） |
| 既存の read-only config CLI | kaji_harness/commands/config.py:80-111 | `cmd_config_default_branch`。`discover()` で実効値を返し exit 2 で失敗 |
| config の読み込み | kaji_harness/config.py:191-297 | `KajiConfig._load` と overlay の読み方 |
| 機械照合箇所 | .claude/skills/i-dev-final-check/SKILL.md:259、issue-review-code/SKILL.md:97-98、issue-implement/references/pre-handoff-review.md:93、issue-close/SKILL.md:87-217 | M1〜M5 の現行の照合 |
| 時期の書式の正本 | docs/dev/workflow_completion_criteria.md § 確認できる時期の書き方 | 5 つの書き方と判定条件。見回りの skill が機械で読む。本 Issue では変えない |
| #538 の決定 | https://github.com/apokamo/kaji/issues/538 、https://github.com/apokamo/kaji/issues/538#issuecomment-6728244845 | 親と follow-up が共有する 5 書式と単一の正本、`release:` の成立条件（GitHub Release が公開済み）を保守者が決定 |
| 時期の書式のテスト | tests/test_check_timing_format.py | 正本の表からパターンを導出し、二重定義しない |
| skill bash ブロックの実行テスト | tests/test_skill_rebuttal_markers.py | SKILL.md から bash を抽出し fixture で実行する方式（M1〜M3 の検証に流用） |
| `CLAUDE.md` の参照 | Makefile:43、tests/test_check_doc_links.py:808-826 | `verify-docs` と E2E テストの引数 |

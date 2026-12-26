# [設計] すべての工程に共通する大方針を 1 か所に置き、最小修正に寄せた指示を改める

Issue: #781

## 概要

大方針の文書 `.claude/skills/_shared/principles.md` を作り、kaji が agent に渡す共通の指示と、方針を決める 3 つの skill から示す。
最小修正に寄せている 7 か所の指示は、「変更の小ささ」ではなく「必要な結果を満たし、全体がシンプルになるか」で選ばせる形に改める。

## 背景・目的

kaji の保守者と利用者として、どの工程の agent にも同じ大方針で判断してほしい。そうすれば、部分的な修正の積み重ねと過剰な追加を避け、外の知見も取り入れて改善を進められる。

今は、共通の方針を置く場所がなく、個々の指示は最小修正に寄っている。不具合では、設計の案内が局所的な直し方を選ばせ、承認された設計が実装の契約になる。実装の案内だけを直しても効かないので、設計・実装・修正の 7 か所をまとめて改める。

### 検討した案

| 案 | 判断 | 理由 |
|---|---|---|
| 共通の指示の `## Skill source` 節に 1 行足す | 採用 | 節がすでに skill の絶対パスを持つ。引数もパスの解決も増えない |
| 出力言語と同じように、専用の節と `build_prompt` の引数を足す | 不採用 | 同じ場所を示すために、引数・既定値・パスを作る関数が増える |
| 方針の全文を共通の指示に埋め込む | 不採用 | 正本が 2 つになる。手で起動する 3 つの skill には届かない |
| 各 skill に参照を書く | 不採用（3 つの skill を除く） | すべての skill に同じ文が増え、書き忘れも起きる |

## インターフェース

### 入力

変更なし。設定値、CLI の引数、コンテキスト変数、`build_prompt` の引数は増やさない。

### 出力

**1. 大方針の文書** `.claude/skills/_shared/principles.md`

内容は、Issue 本文「到達したい状態」の英語の全文（コードブロックの中身）と一致させる。ほかの説明や参照は足さない。

**2. agent が動く工程の指示**（`prompt.txt`）

`## Skill source` 節の最後に、次の 1 行が加わる。`{skill_root}` は、今と同じく、step を起動した checkout の skill directory の絶対パスである。

```text
- Read `{skill_root}/_shared/principles.md` first and follow it in every decision of this step
```

**3. skill の指示**: 「方針」の 2 と 3 のとおり。

verdict の値、marker、処置表と残件表の列、workflow の遷移、レビューの判定基準は変えない。

### 使用例

skill の置き場所を `tools/skills` にした repo（`[paths] skill_dir = "tools/skills"`）では、次のようになる。

```text
## Skill source
- Follow the skill files (`SKILL.md` and `_shared/`) under `/repo/main/tools/skills`, the checkout that started this step. ...
...
- Read `/repo/main/tools/skills/_shared/principles.md` first and follow it in every decision of this step
```

### エラー

| 場合 | 動作 |
|---|---|
| `exec` / `exec_script` の step | 共通の指示がないので、影響しない |
| `skill_root` を渡さずに `build_prompt` を直接呼ぶ | 今と同じく節ごと出ない。runner は agent の step で必ず渡す |
| kaji を更新したが、repo の資材をまだ更新していない | 示した場所に文書がない。harness は検査も停止もしない。`kaji update` で文書が入る。`_shared/output-language.md` を示す今の指示と同じ扱いである |

## 変更スコープ

- 新規: `.claude/skills/_shared/principles.md`
- `kaji_harness/prompt.py`（`## Skill source` 節の 1 行と、`skill_root` の docstring）
- 7 か所: `_shared/review-proportionality.md` § 3、`_shared/design-by-type/bug.md`、`_shared/implement-by-type/feat.md`、`_shared/implement-by-type/bug.md`、`kaji-issue-fix-code/SKILL.md`（2 か所）、`kaji-issue-fix-design/SKILL.md`
- `kaji-issue-implement/SKILL.md` Step 4（1 文）
- 参照: `kaji-issue-create/SKILL.md`、`kaji-grill-me/SKILL.md`、`kaji-issue-policy-check/SKILL.md`
- docs: 「影響ドキュメント」のとおり
- テスト: `tests/test_prompt_builder.py`、`tests/test_verdict_artifact_runner.py`、`tests/test_skill_review_proportionality.py`、新規 `tests/test_skill_principles.py`

## 制約・前提条件

- 文書の文面は保守者が決めたものなので、設計でも実装でも変えない
- `AGENTS.md`、`show-and-grill`、`kaji-watch-triage`、3 つ以外の手で起動する skill は変えない（Issue「スコープ境界」）
- `fix-code` が選べる直し方は、承認された設計の範囲に限る。`review-proportionality.md` § 2 は、承認された設計を契約に含めている。設計に戻す経路は足さない
- 残件表の「minimum fix required」（`_shared/rebuttal.md` など）は変えない。満たすべき結果の下限を書く欄で、変更の小ささを求めるものではない
- skill は配布物なので英語で書く。kaji の Issue 番号や経緯は書かない

## 方針

### 1. 文書を置き、共通の指示から示す

文書を置き、`prompt.py` の `skill_source_section` に上の 1 行を足す。最後に置くのは、前の行の「This rule covers only the skill files」が、どの写しに従うかの規則を指しているためである。

配布の設定は変えない。`_shared` は `allowlist.toml` の配布対象で、その下のファイルはすべて入る。使い捨ての写しで試し、文書を置くだけで配布の一覧に載ることを確かめた。

### 2. 7 か所を改める

選び方は `review-proportionality.md` § 3 に 1 回だけ書き、`fix-code` と `fix-design` はそこを参照する。2 つの `bug.md` と `feat.md` は § 3 の対象（6 skill）ではないので、それぞれに短く書く。

| 箇所 | 変更後の指示（英語の文案） |
|---|---|
| `review-proportionality.md` § 3 の最初の 2 項目 | "Among the options that keep the contract, safety, and the required tests, choose the one that meets the required outcome and leaves the whole simplest. Do not choose by the size of the change." |
| 同 § 3 の責務の項目 | 先頭に "Before adding a responsibility, check whether deletion or reuse of existing handling is enough." を置く。足す責務の理由と、なくした後にどこで要件を満たすかを書く今の文は残す |
| 同 § 3 に足す項目 | "A structural change that the required outcome needs is part of the fix. Do not mix in refactoring unrelated to it." |
| `kaji-issue-fix-code` Step 2、`kaji-issue-fix-design` の処置表の項目 | "Choose the fix of each `Agree` row, and state in the Reason the requirement or remaining risk behind any added responsibility, as [review-proportionality.md] § 3 says" |
| `kaji-issue-fix-code` Step 3 | "choose the smallest change ..." の文を消す。直し方は Step 2 で選んでいる |
| `design-by-type/bug.md` | "Choose the fix that removes the root cause and leaves the whole simplest. Do not choose by the size of the change." / "Do not mix in refactoring unrelated to the bug. A structural change that removes the root cause is part of the fix: write it in the change scope and the test strategy." |
| `implement-by-type/feat.md` | "Mostly new code. Make the changes to existing code that the design document describes, including structural ones. Do not mix in refactoring unrelated to the feature." |
| `implement-by-type/bug.md` | "Make the fix that the design document describes, including its structural changes. Do not mix in refactoring unrelated to the bug." |

文案の言い回しは実装で整えてよい。変えてはならないのは、次の 4 点である。

- 変更の小ささを、選ぶ理由にしない
- 責務を足す前に、削除と再利用を確かめる
- 足す責務には、それがないと満たせない要件か、残るリスクを書く
- 目的と関係のないリファクタリングは混ぜない。目的に必要な構造の変更は、これに当たらない

### 3. 構造の変更をどの段階で行うか

目的に必要な構造の変更は、設計書の「変更スコープ」と「テスト戦略」に書き、テストを通す段階（`kaji-issue-implement` の Step 3 と 4）で行う。

- **Step 4**: "The structural changes in the design document are part of this step." を足す。「minimal implementation」は残す。設計とテストが求めないものを足さない、という意味で、方針と合っている
- **Step 5**: 変えない。テストが通った後の、目的外の改善を指す。不具合の修正で行わない点も今のままとする
- **`kaji-issue-review-code` の観点 F（スコープの混在）**: 変えない。観点 F が見るのは、紛れ込んだ変更である。承認された設計の「変更スコープ」にある構造の変更は、これに当たらない。レビューの判定基準は、この Issue の対象外でもある

### 4. 3 つの skill から参照する

`kaji-issue-create`、`kaji-grill-me`、`kaji-issue-policy-check` の冒頭、出力言語の行の次に、方針を決めるときは `../_shared/principles.md` に従う、という 1 文をリンク付きで足す。

`kaji-issue-policy-check` では、レビュー役への依頼（`request-1.md`）の Material に、この文書のパスも加え、方針を見るときの基準として渡す。レビュー役は同じ repo を読めるので、写しは作らない。2 回目以降は同じセッションなので、繰り返さない。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 大方針を置く場所 | `AGENTS.md` には書かず、専用の文書を作る | 保守者の決定（Issue 本文「重要判断」1） | `.claude/skills/_shared/principles.md` |
| 文書の性格と 2 つの方針の文面 | 大方針だけを、決まった文面で書く | 保守者の決定（同 2〜4） | 英語の全文をそのまま置く |
| 文書の名前 | `principles.md` | AI の仮定。Issue は仮の名前としている。中身を表し、後から変えられる。review-design で確かめる | — |
| 改める箇所 | 7 か所 | 5 か所は保守者の承認。2 つの `bug.md` は AI の仮定（同 6）。review-design で確かめる | 「方針」2 の文案 |
| 手で起動する skill の範囲 | 3 つに限る | 2 つは保守者の承認。`kaji-grill-me` は AI の仮定（同 7）。review-design で確かめる | レビュー役へは文書のパスを渡す |
| 伝え方 | 共通の指示から場所を示す | AI の仮定（同 8、方針の最終確認「設計への申し送り」1）。review-design で確かめる | `## Skill source` 節に 1 行。引数は足さない |
| 選び方を書く場所 | § 3 に 1 回だけ書き、2 つの fix の skill は参照する | AI の仮定（同「申し送り」2）。review-code で確かめる | `bug.md` と `feat.md` は § 3 の対象外なので、個別に書く |
| 必要な構造の変更を行う段階 | 設計とテストを通す段階 | AI の仮定（同「申し送り」3）。review-design で確かめる | `kaji-issue-implement` Step 4 に 1 文を足す。Step 5 と観点 F は変えない |
| 文書がない repo での動作 | 検査も停止もしない | AI の仮定。`output-language.md` と同じ扱いで、`kaji update` で直る。review-design で確かめる | 「エラー」の表 |

後から変えにくい判断で、未決のものはない。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）と、skill・docs の文章の変更。

### Small テスト

`tests/test_prompt_builder.py` の `TestSkillSource` で、`build_prompt` の出力を確かめる。

- `## Skill source` 節に、渡した skill directory の下の `_shared/principles.md` が絶対パスで示され、従うよう指示している。既定と違う置き場所でも、その場所を指す
- `skill_root` がないときは、節もこのパスも出ない

agent の種類によらず同じ節になることは、今のテストが確かめている。

### Medium テスト

- **runner から `prompt.txt` まで**（`tests/test_verdict_artifact_runner.py` の `TestRunnerSkillSource`）: `[paths] skill_dir` を変えた repo で、`prompt.txt` がその下の文書を示す
- **指示と実物の一致**（`tests/test_skill_principles.py`）: この repo の skill directory で作った指示が示すパスに、文書がある。指示の中のパスは Markdown のリンクではないので、文書の名前だけを変えたときの不一致を、今のリンク検査は見つけられない
- **3 つの skill からの参照**（同上）: 各 `SKILL.md` に文書へのリンクがある。`kaji-issue-policy-check` では、レビュー役への依頼の項目にもある
- **7 か所**（同上と `tests/test_skill_review_proportionality.py`）: 変更の小ささで選ばせる今の文言が残っていない。§ 3 に、削除と再利用の確認、足す責務の理由、関係のないリファクタリングの禁止、必要な構造の変更の扱いがある。2 つの `bug.md` と `feat.md` に、後ろの 2 つがある。`fix-code` と `fix-design` は § 3 を参照している

今の文言を固定している `test_rule_f_keeps_agreed_fix_proportionate` の「local fix」と、`test_fix_code_step3_chooses_smallest_change` は、上の内容に置き換える。文章の完全一致ではなく、要点の語で照合する。

### Large テスト

足さない。新しい外部接続も CLI もない。配布物を作って `kaji init` と `kaji update` を動かす経路は、今の `large_local` のテスト（`tests/test_repo_init_large_local.py`、`tests/test_kaji_update_large_local.py`）が通る。agent が方針どおりに判断するかは、Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を使って見る。

### 変更固有の検証

| 確かめること | 方法 | 恒久テストにしない理由 |
|---|---|---|
| 文書が Issue の全文と一致する | Issue 本文のコードブロックを取り出し、`diff` で比べる | 文面は実案件の結果で見直す予定なので、固定すると見直しのたびにテストも変わるだけになる |
| 配布物に文書が入る | `plan_bundle` の一覧に `.claude/skills/_shared/principles.md` があることを見る。`kaji init` と `kaji update` は、上の `large_local` のテストを実行して確かめる | 配布される `kaji-issue-create` などがリンクするので、欠ければ今の配布の検査が `broken_reference` で止まる（使い捨ての写しで確認済み）。`kaji update` が新しい資材を加える処理も、今のテストが確かめている |
| 小ささで選ばせる指示がほかにない | `_shared/` と全 skill を、今の 7 か所の言い回しで検索する | 1 回の確認で足りる |
| docs と skill のリンク | `make verify-docs` | 今の gate が見つける |

コミットの前に `make check` を通す。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術を選ばない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/shared_skill_rules.md / .ja.md | あり | 「共通参照ドキュメント」の表に 1 行足す |
| docs/dev/skill-authoring.md / .ja.md | あり | `## Skill source` 節の説明に、大方針の文書も示すことと、各 skill に参照を書く必要がないことを足す |
| docs/dev/ のほか | なし | 最小修正に寄せた記述はない（検索で確認）。`workflow_overview.md` の「Common principles」は文書の置き方などの運用の原則で、内容が違う |
| docs/reference/ | なし | 設定も規約も変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | Issue のスコープ境界で対象外 |
| CHANGELOG.md | あり | `[Unreleased]` の `### Added` に足す。導入先には `kaji update` で入ることも書く |

## 参照情報（Primary Sources）

外部の資料は 2026-12-26 に開いて確かめた。

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| Issue 本文と方針の最終確認コメント | #781 | 文書の全文、対象の 7 か所、残す 3 点、設計への申し送り 1〜6 |
| 共通の指示 | `kaji_harness/prompt.py` 216〜223 行 | `## Skill source` 節が `{skill_root}` を絶対パスで示す |
| runner | `kaji_harness/runner.py` 662〜674 行 | agent の step で `(settings.workdir / self.config.paths.skill_dir).resolve()` を必ず渡す。`exec` と `exec_script` はその前に戻る |
| 修正の範囲の決まり | `.claude/skills/_shared/review-proportionality.md` § 1〜3 | § 1 は対象を 6 skill に限る。§ 2 は承認された設計を契約に含める |
| 実装の手順 | `.claude/skills/kaji-issue-implement/SKILL.md` Step 4・5 | 「make the tests pass with a minimal implementation」「For a bug, make no such improvements」 |
| 配布の対象 | `kaji_harness/distribution/allowlist.toml`、`docs/dev/distribution.md` | `[skills] include` に `_shared` がある。`kaji update` は「adds new ones where nothing exists」 |
| テストの規約 | `docs/dev/testing-convention.md` | 恒久テストは、今の gate が見つけられない回帰を見つけるときに足す |
| Anthropic: Harness design for long-running apps | https://www.anthropic.com/engineering/harness-design-long-running-apps | "find the simplest solution possible, and only increase complexity when needed"。"Implementation complexity also tended to increase across rounds" は、指摘を直す工程にも方針を届ける理由になる |
| Anthropic: Unhobbling agent harnesses | https://claude.dev/blog/unhobbling-agent-harnesses/ | "Avoid prescribing steps unless their order or completeness matters." 文書に詳細なルールを書かない |
| Anthropic: Rethinking Claude Code best practices | https://claude.dev/blog/rethinking-claude-code-best-practices/ | "A never or always in your CLAUDE.md is still up to the model"。必ず守ることは文書に頼らず、テストと gate で守る |
| OpenAI: Rethinking skills and prompts for GPT-6 Astra | https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra | "overly specific guidance can now hinder results where it previously helped"。共通の指示に足すのは 1 行にとどめる |
| OpenAI: GPT-6.3 Astra guide | https://developers.openai.com/api/docs/guides/latest-model/gpt-6.3-astra | "Compare each change on the same tasks"。効果は実案件で変更前と比べる |
| Google: Antigravity skills | https://antigravity.google/docs/skills | "Remove general coding best practices or background explanations the agent already knows." 効果が見えなければ外す、という Issue の判断の根拠 |

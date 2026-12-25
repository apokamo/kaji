# [設計] 設計・コードレビューの必須の指摘を、実際に起こりうる重要な問題に絞る

Issue: #739（親: #710 段階 1）

## 概要

`Must Fix` の定義を `_shared/review-proportionality.md` § 2 の 1 か所に書く。設計レビュー、コードレビュー、反論のルールは、すべてこの定義で判定する。
定義に当たらない指摘は `Should Fix` として報告に残し、差し戻しの理由にしない。

## 背景・目的

**ユースケース**: kaji の利用者として、差し戻しは、直さなければ実際に困る問題だけで起きてほしい。細かい指摘は、見える形で残っていればよい。

現状には、次の問題がある。

- `_shared/rebuttal.md` § 2 は、`Must Fix` の定義を「各レビュー skill に従う」としているが、2 つのレビュー skill に定義がない。
- あるのは、`kaji-issue-review-design` の「High の観点に不足があれば Must Fix にする」という規則だけで、起こりやすさも害の大きさも問わない。
- Issue の集計（2026-10-01 以降の 66 Issue）では、最初の `review-design` は 54 件、最初の `review-code` は 38 件が差し戻しだった。
  処置表のある 198 件の指摘は、すべて `Agree` で、`Rebuttal` は 0 件だった。
- #720 の[コードレビュー](https://github.com/apokamo/kaji/issues/720#issuecomment-8044639253)では、使わない項目に `NaN` が入る応答が `Must Fix` になった。
  レビューの本文に「実 API での発生を確認したものではありません」とある。根拠は設計書の「応答の検証」と、完了条件の「取得・読み取り失敗時の停止」だった。
  つまり、**設計書や完了条件の文言に結び付ければ、起こる経路がなくても必須になる**。

### 代替案と不採用の理由

| 案 | 判断 |
|----|------|
| 現状のまま、修正側の反論に任せる | 不採用。定義がないので「Must Fix に当たらない」と反論する根拠がなく、実績でも反論は 0 件 |
| 指摘を確かめる別の検証役や投票を加える（RFC の案 E） | 不採用（スコープ外）。step と費用が増える |
| 「重要な問題だけを挙げる」とレビュー役に指示する | 不採用。Anthropic のガイドは、モデルがこの指示を文字どおりに受け取り、報告を減らすおそれがあるとしている。全部挙げてから分ける |
| `rebuttal.md` に反論の条件 5 を足す | 不採用。`rebuttal.md` は docs・PR・軽量経路・incident のレビューも使う。番号を足すと、対象外のレビューや「4 条件」を指す記述に影響する |
| **既存の共有ルールに定義を置き、判定の記述を置き換える** | 採用 |

## インターフェース

ここでのインターフェースは、レビュー・修正・確認の skill が読む定義と、既存の報告に書く内容である。

### 入力

`_shared/review-proportionality.md` § 2 の定義。文案は次のとおり（skill は英語で書く）。

```markdown
## 2. `Must Fix`: definition and required outcome (review side)

Report everything you find, then sort it. A finding is `Must Fix` only when at least one of these holds:

1. **Violation**: it breaks the Issue's Completion criteria, a human decision, a required convention, or a quality gate;
   it lacks a test that the design or the conventions require; or the design leaves the central behavior undecided, so
   implementation cannot start.
2. **Real harm**: on a path that occurs in supported use, it causes harm such as a wrong result, a stop, or data loss.
   Write in the Basis whose operation, or input from where, leads to it.
3. **Irreversible loss or safety**: it can lead to a loss that cannot be undone or to a safety problem, even rarely.
   Write in the Basis what is lost or exposed, and how.

Every other finding is `Should Fix`: keep it in the report, but not in the Remaining items or as a reason for a
send-back.

- Condition 1 needs neither proof of harm nor an input that the requirement names one by one: a general requirement
  covers every case in its scope. It needs a basis that the case is in that scope. Without one (for example, a value
  that no known source sends, in a response field the code does not use), judge by 2 and 3.
- Judge by 2 and 3 a deviation only from a detail of the design document.
- The weight or result of a review viewpoint shows where to look closely; it does not make a finding `Must Fix`.
- Send-backs a skill states directly (missing sources, provenance, labels, tests, evidence; failed gates) stay as is.

Write the Remaining items row of each `Must Fix` as follows.
```

条件 1 は、次のように分ける。違反が確認できれば、実害の立証も、個別の入力の列挙も求めない。

| 場合 | 扱い |
|------|------|
| 要件の対象に入ると確認できる。「すべての正常終了で」のような包括的な要件も含む | 条件 1 で Must Fix |
| 要件の文言には関わるが、その入力が対象に入る根拠がない。発生元を示せない仮説 | 条件 1 に当たらない。2 と 3 で判定する |

この後に、残件表の行の書き方（今の § 2 の箇条書きと例）が続く。節の番号 § 1〜§ 6 は変えない。
修正側と確認側の skill が § 3、§ 4、§ 5 を番号で参照しているためである。

context 変数、引数、workflow YAML は変えない。

### 出力

列、節、verdict の値は増やさない。既存の欄に書く内容だけが変わる。

| 欄 | 変更後に書くこと |
|----|------------------|
| Findings (Must Fix) | 指摘と、定義の 1〜3 のどれに当たるか |
| 残件表の Basis | 今までのパスと版。2 では「誰の何の操作や、どこから来る入力で起こるか」、3 では「何が失われる、または漏れるか、どのように」も書く |
| Should Fix | 定義に当たらない指摘のすべてと、その不確かな点 |
| 判定 | Must Fix がなければ Approve（`PASS`）。Should Fix だけなら差し戻さない |
| 処置表の Reason（反論するとき） | `Not a Must Fix` と、1〜3 のそれぞれに当たらない理由。証拠・代替・残るリスクは、今と同じ `rebuttal.md` § 3 に従う |

### 使用例

レビュー側の残件表と、修正側の処置表の例。

```markdown
| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | 取得が途中で切れたときは結果を出さずに止まること（理由: 件数を少なく数え、2 回目の差し戻しを初回と扱う） | `github.py:238` @ <SHA>。`final-check` の実行中に回線が切れると起こる | `Initial` |

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 2: 使わない項目の `NaN` を拒否する | Rebuttal | Not a Must Fix。1: `NaN` を送る相手がなく、完了条件の「取得の失敗」の対象に入る根拠がない。2: 送ってくる相手がない。3: 失うものがない | 証拠: （応答の仕様と呼び出し元）。代替: なし。残るリスク: 仕様外の応答を受理する |
```

### 判定の例

定義が意図どおりに働くかを、次の例で確かめる。実装の後、文面だけを読んで同じ結論になることも確認する（「変更固有の検証」）。

| 例 | 判定 | 当たる条件 |
|----|------|------------|
| 使わない項目の `NaN`。発生元を示せない（#720） | Should Fix | なし。発生元がなく、完了条件の対象に入る根拠がない |
| 人が「すべての正常終了で件数を表示する」と決めたのに、0 件のときだけ表示がない | Must Fix | 1。0 件は正常終了に含まれる。明記も実害の立証も要らない |
| 完了条件が「外部の応答に `NaN` があれば止まる」と明記し、止まらない | Must Fix | 1。発生元を示さなくてよい |
| 取得の失敗を「差し戻しなし」と扱う。回線の切断で起こる | Must Fix | 2。完了条件が取得の失敗を対象にしていれば 1 も |
| 確認後に別のプロセスが保存した編集を、上書きして失う。まれにしか起こらない | Must Fix | 3 |
| 完了条件が求める機能がない | Must Fix | 1 |
| 設計書のテスト戦略にあるテストがない | Must Fix | 1 |
| `make check` が失敗する | 今までどおり差し戻し | 1（既存の gate の規則） |
| 設計書と内部関数の名前が違うが、動作は同じ | Should Fix | なし |
| 設計書が決めた終了コードと違い、呼び出し元の skill が失敗を成功と読む | Must Fix | 2 |
| 設計書に使用例が足りない（feat の High の観点）。入力と出力は決まっている | Should Fix | なし |
| 設計書で主要な入力の扱いが決まっておらず、実装者が選べない | Must Fix | 1 |
| 一次情報や判断の出典がない | 今までどおり早期の差し戻し | 既存の Gate Check |

### エラーと例外的な状態

| 状態 | 扱い |
|------|------|
| 経路はありそうだが、レビュー役が確かめられない | 要件の対象に入ると確認できれば、経路や実害を示せなくても 1 で Must Fix。3 に当たるときも Must Fix。どちらでもなければ、不確かな点を書いて Should Fix |
| 未決の one-way door | 今と同じ `ABORT`。`critical-decision-checklist.md` は変えない |
| 修正が新しい欠陥を生んだ | `Regression N` は「Must Fix 相当の欠陥」なので、同じ定義で判定する。verdict に含めるかどうかは `rebuttal.md` § 5 のまま |
| `Not a Must Fix` の反論 | 4 条件に当たらなくても、これだけで反論できる。確認側が § 2 で判定し直す。1〜3 のどれにも当たらなければ `Rebuttal accepted / finding withdrawn`。1 つでも当たれば `Rebuttal rejected / remains` |
| 対象外のレビュー（readiness、docs、PR、軽量経路、incident、final-check）の指摘への `Not a Must Fix` | 認めない。今と同じ 4 条件だけで反論する |
| 導入済みの repo で対象の skill を編集している | `kaji update` の既存の `edited` の衝突として扱われる。新しい処理は加えない |

## 制約・前提条件

- 変更した skill と `_shared/` の合計行数を、変更前より増やさない。変更前は 4 ファイルで 1,158 行（基準は `be4f06b2`）。
  行を長くつなげて数を合わせることはしない。`_shared/` の地の文は、今と同じ 120 字前後で折り返す。
- 次の差し戻しは変えない: 一次情報・出典の不足、参照できない一次情報、type ラベルの不備、Pre-Handoff Review の証跡の欠落（`BACK_IMPLEMENT`）、品質ゲートの失敗、必須のテストと実行結果の欠落。
- readiness、docs、PR、軽量経路、incident のレビューは変えない。`kaji-review` は `kaji-issue-review-code` の観点を引き継ぐが、
  Must / Should の分け方は自分の文面で決めており、影響を受けない。
- `review-proportionality.md` は配布されるので、Issue 番号と、配布しない docs へのリンクを書かない（既存のテストが検査する）。
- `kaji-issue-review-design` の Step 1.5 と Step 2 の見出し、`#### Get the type and weight the viewpoints` などの小見出しは変えない。
  `kaji-issue-design` と `development_workflow` が名前で指している。
- docs は英語版と日本語版（`.ja.md`）を同時に直す。

## 変更スコープ

| パス | 変更 | 行数（変更前 → 試作） |
|------|------|------|
| `.claude/skills/_shared/review-proportionality.md` | § 1、§ 2、§ 4、§ 5 | 143 → 163 |
| `.claude/skills/_shared/rebuttal.md` | § 2 の冒頭の文と最後の段落 | 252 → 253 |
| `.claude/skills/kaji-issue-review-design/SKILL.md` | 判定の記述と雛形、重複の削除 | 415 → 400 |
| `.claude/skills/kaji-issue-review-code/SKILL.md` | 判定の記述と雛形、重複の削除 | 348 → 339 |
| 合計 | | 1,158 → 1,155 |
| `docs/dev/shared_skill_rules.md` / `.ja.md` | 6 skill の説明と、共通参照の表 | — |
| `docs/dev/development_workflow.md` / `.ja.md` | 「設計書を確かめる場所」の表に、Must Fix の定義の行を加える | — |
| `docs/rfc/review-proportionality.md` | B2 の状態 | — |
| `CHANGELOG.md` | Unreleased の `Changed` | — |
| `tests/test_skill_review_proportionality.py`、`tests/test_skill_pre_handoff_review.py` | 契約テストの更新 | — |

fix と verify の 4 つの skill は変えない。反論の可否は `rebuttal.md` § 2、反論の書き方は `review-proportionality.md` § 4、判定は § 5 を既に参照している。

## 方針

### 1. `_shared/review-proportionality.md`

- § 1: 「Must Fix の基準を変えない」という記述を外す。verdict の値、表の列、停止の規則を変えないことは残す。冒頭の説明も、定義を含む形に直す。
- § 2: 見出しと冒頭を上の文案に置き換える。早期の `RETRY` の書き方の項目は、内容を保って短くする。
- § 4: 要求を退ける根拠に、`rebuttal.md` の 4 条件と並べて「このファイルの § 2 のどれにも当たらない」（`Not a Must Fix`）を加える。
  3 つの条件のそれぞれに当たらない理由を求める。「作業時間や、過剰だという感想だけの反論は認めない」という規則は残す。
- § 5: `Not a Must Fix` の行は、確認側が § 2 で自分で判定し、どれにも当たらないときだけ受け入れる、と 1 項目加える。

### 2. `_shared/rebuttal.md`

§ 2 の 2 か所を直す。

- 冒頭の「次の 4 条件のどれかに当たる場合だけ」という限定に、設計・コードのレビューだけの例外を加える。文案は次のとおり。

  ```markdown
  A Rebuttal is allowed only when one of the following four conditions applies or, in the design and code review cycles
  only, when the finding is `Not a Must Fix` (last paragraph).
  ```

- 最後の段落（定義の所在）を、次の文案に置き換える。

  ```markdown
  In the design and code review cycles (review, fix, verify), [review-proportionality.md](review-proportionality.md) § 2
  defines `Must Fix`; `Not a Must Fix` means that a finding meets none of it. Other reviews follow their own skill.
  ```

これで、修正側の「条件に当たらなければ反論しない」と、確認側の § 4「主張する条件（§ 2）に当たるか」「条件の外なら却下」は、どちらも § 2 を見て、
`Not a Must Fix` だけの反論を認められた根拠として扱う。§ 4 の文は変えない。

4 条件の番号と本文は変えない。

### 3. `kaji-issue-review-design/SKILL.md`

| 箇所 | 変更 |
|------|------|
| Common rules | 参照の説明に「`Must Fix` の定義」を加える |
| Step 2「Applying the weighting」 | High の不足を自動で Must Fix にする規則を、「重みは重点的に見る場所を示す。Must / Should は § 2 で決める」に置き換える |
| Step 3 の雛形 | Must Fix の例（`unclear interfaces` など）を「当たる条件」に、Should Fix の例を「Must Fix でない指摘のすべてと、不確かな点」に替える。Basis に経路か損失を書く。Approve は「Must Fix なし」 |
| 重複の削除 | 参照できない一次情報の対処の再掲（`kaji-issue-design` を指すだけにする）、「Key decision audit」の判定の再掲（Step 1.5 を指す）、同じ監査と重なる観点 2 行、Step 2.5 の一般的な例 |

重複の削除で、判定の内容は変えない。削る文の正本は、それぞれ `kaji-issue-design` の「Accessibility rule for primary sources」、
Step 1.5 の「Order of the Gate Check decision」、「Key decision audit」の 5 項目に残る。

### 4. `kaji-issue-review-code/SKILL.md`

| 箇所 | 変更 |
|------|------|
| Common rules | 参照の説明に「`Must Fix` の定義」を加える |
| Common aspects の冒頭 | type 別の観点の ❌ を含め、Must / Should は § 2 で決めると書く |
| 観点 1 の Pre-Handoff Review の項目 | 残した不足の理由が成り立たないとき、一律に Must Fix にせず、不足そのものを § 2 で判定する |
| Step 3 の雛形 | 設計レビューと同じ |
| 「Choosing the status」の `BACK` | 「設計の問題」を「設計の `Must Fix`」にする。Should Fix だけで設計に戻さないため |
| 重複の削除 | type を決められない場合の再掲、Step 1.4 の目的の再掲（同じ節の冒頭にある）、Step 2.5 の一般的な例 |

観点 4 の「テストや検証がなければ Changes Requested」と、Step 1.4 の判定、Step 1.5 は変えない。

### 5. docs と CHANGELOG

- `shared_skill_rules`: 「`rebuttal.md` は変えない」という説明を外し、定義の場所と `Not a Must Fix` を書く。
- `development_workflow`: 表に「Must Fix にするかどうか」と、正本の `_shared/review-proportionality.md` § 2 の行を加える。
- RFC: B2 に「#739 で、設計・コードのレビューに採用した。事前の比較は条件にせず、merge 後の実案件 5 件で確かめる」と書く。
  B2 の「High の観点の欠落は現行の必須判定を維持する」を含む記述（冒頭の要約、選択肢の表、B2 の節、採用の範囲）を、採用した内容に合わせる。
  調査の結果と B1・F の記述は変えない。比較の手順は、当時の計画として残す。
- `CHANGELOG.md`: 基準が変わったことと、残る差し戻しを書く。CLI、設定、verdict の値、機械照合の語は変わらないので、BREAKING にしない。

### 6. 戻し方

変更は文章とテストだけで、保存データや CLI に依存しない。問題があれば、merge commit を revert すれば元の基準に戻る。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 必須の指摘を絞ること | 実際に起こりうる重要な指摘だけを必須にする。既存のレビューの中で分け、step は増やさない | 人の決定: Issue #739「重要判断」1 行目（保守者の指示、2026-12-25）。#710 のスコープ境界は B2 を除いているが、同じ Issue の後の「重要判断」が #739 を加えており、後の決定に従う | 「変更後の決め方」の 3 項目を英語の定義にした |
| 採用の決め方 | 事前の比較を条件にせず、merge 後の実案件で比べ、問題があれば戻す | 人の決定: Issue #739「重要判断」2 行目 | 戻し方を方針 6 に書いた |
| High の不足を自動で Must Fix にしない | やめる。RFC も直す | AI の仮定（Issue #739「重要判断」3 行目に明記。後から変えられる）。確認: `review-design`、実案件 5 件 | type 別の観点の ❌ も同じ扱いにした |
| 設計書の細部にだけ反する指摘 | 経路を示せなければ Should Fix | AI の仮定（同 4 行目に明記）。確認: 同上 | 定義の下の 1 項目目 |
| 要件の対象に入る根拠がない仮説の扱い | 1 に当てず、2 と 3 で判定する。対象に入ると確認できた違反は、列挙や実害の立証がなくても 1 で Must Fix | 後半は人の決定: Issue #739 の完了条件 4。前半は AI の仮定。根拠: 完了条件 2 と、#720 の指摘が完了条件にも結び付けられていたこと。確認: `verify-design`、実案件 5 件 | 0 件の表示と `NaN` を、両側の例として「判定の例」に置いた |
| 必須のテスト | 設計書か規約が求めるテストの欠落は 1 に当たる | 人の決定: Issue #739 の完了条件 4。文言は AI の具体化。確認: `review-design` | 設計書の細部への違反（Should Fix になりうる）と区別するため、定義に明記した |
| 反論の根拠の置き方 | 4 条件に番号を足さず、`Not a Must Fix` という名前で設計・コードのレビューだけに認める | AI の仮定。根拠: `rebuttal.md` は対象外のレビューも使う。確認: `review-design` / `review-code` | `rebuttal.md` § 2 と `review-proportionality.md` § 4、§ 5 |
| Pre-Handoff Review で残した不足 | 一律の Must Fix をやめ、不足そのものを § 2 で判定する | AI の仮定。根拠: Issue のスコープ「Must Fix の決め方に触れる記述を合わせる」と完了条件 2。テストや完了条件の不足は 1 に当たるので、差し戻しのまま。確認: `review-design` | 記録の書き方と、証跡がない場合の `BACK_IMPLEMENT` は変えない |
| `review-code` の `BACK` を Must Fix に限る | 限る | AI の仮定。根拠: Should Fix を差し戻しの理由にしないという Issue の決定。確認: `review-design` / `review-code` | 状態の表の 1 行 |

未決の one-way door はない。公開 CLI、verdict、永続データの形式は変えず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill と docs の文章）。`kaji_harness/` の処理、CLI、workflow YAML、配布物の構成は変えない。
ただし、定義は 1 か所にあり、ほかの 3 ファイルが参照する。この参照と、残すべき保護が今後の変更で気づかれずに失われないように、既存の契約テストを更新する。

### 恒久テスト

#### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、規約上 Medium に当たる。

#### Medium テスト

`tests/test_skill_review_proportionality.py`:

- § 2 に 3 つの条件があり、2 は経路、3 は損失を Basis に求める。3 はまれな場合も含む。
- 定義に当たらない指摘は `Should Fix` として報告に残り、残件表と差し戻しの理由に入らない。
- 完了条件、人の決定、品質ゲート、必須のテストが条件 1 に挙がっている。既存の直接の差し戻しを変えないことが書かれている。
- 条件 1 に、実害の立証と入力の列挙が要らないこと、対象に入る根拠が要ることの両方が書かれている。
- 2 つのレビュー skill の、重み・観点・雛形が § 2 を参照する。`review-design` に、High の不足を自動で Must Fix にする規則がない。
- `rebuttal.md` § 2 の冒頭の文が、4 条件に加えて `Not a Must Fix` を認め、設計・コードのレビューに限っている。最後の段落が定義を指し、4 条件の番号は変わらない。§ 4 と § 5 に、書き方と判定の仕方がある。

変更に合わせて直す既存のテスト:

| テスト | 直す内容 |
|--------|----------|
| `SECTION_HEADINGS`、`test_rule_b1_writes_required_outcome_and_reason` | § 2 の新しい見出し |
| `test_rule_is_referenced_only_by_target_skills` | 参照元に `_shared/rebuttal.md` を加える。ほかのレビュー skill が直接参照しないことは、引き続き検査する |
| `test_skill_pre_handoff_review.py` の `test_review_code_judges_recorded_reason_of_open_gaps` | 不足を § 2 で判定する文言 |

#### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。

#### Small と Large を足さない理由

テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. 想定する不具合（参照切れ、保護の記述の脱落）は、上の Medium テストと `make verify-docs` で見つかる。
3. 別のサイズのテストを足しても、回帰を検出する情報はほとんど増えない。
4. この理由を設計書に残し、レビューで確かめられるようにしている。

レビュー役が定義を正しく使えるかは、恒久テストでは確かめられない。Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を使って見る。

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、workflow の検証、全テスト |
| `make verify-docs` | 文書のリンクと anchor が切れていない |
| `git diff --numstat be4f06b2 -- .claude/skills` | 追加行が削除行を超えない |
| `git grep -nE "Must Fix" -- .claude/skills/_shared .claude/skills/kaji-issue-review-design .claude/skills/kaji-issue-review-code` | 定義と食い違う記述が残っていない |
| 「判定の例」の 13 件を、変更後の文面だけで判定する | 表の判定と一致する。結果を実装の完了報告に書く |

### 長時間 acceptance の配置

なし。nested workflow、外部 agent を使う確認、環境を作り直す確認は含まない。最も長い `make check` は、#720 の記録で pytest が約 195 秒である。
実案件 5 件での確認は、merge 後の確認項目で、workflow の step には置かない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | なし | 新しい技術の選定がない |
| docs/ARCHITECTURE.md | なし | 構成が変わらない |
| docs/dev/shared_skill_rules（英・日） | あり | 共有ルールの説明が変わる |
| docs/dev/development_workflow（英・日） | あり | 確かめる場所の表に、定義の場所を加える |
| docs/dev/workflow_guide（英・日） | なし | `Must Fix` の決め方に触れていない |
| docs/rfc/review-proportionality.md | あり | B2 の状態 |
| docs/README（英・日） | なし | RFC の説明文は、変更後も当てはまる |
| docs/reference/、docs/cli-guides/ | なし | 規約と CLI が変わらない |
| AGENTS.md | なし | skill の一覧と規約が変わらない |
| CHANGELOG.md | あり | 利用者から見えるレビューの基準が変わる |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #739 | https://github.com/apokamo/kaji/issues/739 | 「変更後の決め方」の 3 項目、スコープ境界、完了条件、重要判断 |
| 親 Issue #710 | https://github.com/apokamo/kaji/issues/710 | 「レビュー役は見つけたものをすべて挙げ、必須にするのは実際に起こりうる重要な問題に絞る（#739）」 |
| #720 のコードレビューと修正 | https://github.com/apokamo/kaji/issues/720#issuecomment-8044639253 、https://github.com/apokamo/kaji/issues/720#issuecomment-8044792953 | 「実 API での発生を確認したものではありません」とある指摘が Must Fix になり、修正で 20 万段の入れ子への対応と異常系テスト 9 件が加わった |
| 反論のルール | `.claude/skills/_shared/rebuttal.md` § 2〜§ 5 | 「The definition of `Must Fix` follows each review skill」。4 条件、判定の 3 つの観点、退行の扱い |
| 今の共有ルール | `.claude/skills/_shared/review-proportionality.md` § 1、§ 2 | 「It does not change the criteria that make a finding `Must Fix`」「After the existing criteria have judged a finding `Must Fix`」。今は定義を持たない |
| 設計レビュー | `.claude/skills/kaji-issue-review-design/SKILL.md` Step 2 | 「if a viewpoint marked "High" in the table above has a gap, decide CR with a Must Fix」 |
| コードレビュー | `.claude/skills/kaji-issue-review-code/SKILL.md` Step 2、「Choosing the status」 | 残した不足を一律に Must Fix にする記述と、`BACK` の条件 |
| RFC の B2 | `docs/rfc/review-proportionality.md` | 「具体的な経路も規則上の欠落も示せず、仮定や将来の要望だけが残る」ものは、「有用なら Should Fix として不確かな点を明示する。残件表には入れない」 |
| テスト規約 | `docs/dev/testing-convention.md` | docs-only に準じる変更で恒久テストを省く 4 条件 |
| Anthropic: How the Claude Code team does code review | https://claude.dev/blog/solving-code-review-at-anthropic/ | "Each is tagged Important, Nit, or Pre-existing"。"Our priority, written down, is catching real bugs first and cutting review rounds second." 指摘を重要度で分け、不具合を拾うことを回数の削減より優先する |
| Anthropic: Prompting Claude Opus 5 | https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5 | "report everything and filter in a separate pass"。重要なものだけを求めると、モデルが "might follow that instruction literally and report less" |
| Google: The Standard of Code Review | https://google.github.io/eng-practices/review/reviewer/standard.html | "reviewers should favor approving a CL once it is in a state where it definitely improves the overall code health"。`Nit:` の指摘は、作者が無視してもよい |

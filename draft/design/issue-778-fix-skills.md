# [設計] 出典の不足や決定からの逸脱があっても、設計のレビューを最後まで行う

Issue: #778

## 概要

`kaji-issue-review-design` の早期終了をやめる。一次情報や出典の不足と、人の決定からの逸脱は、ほかの指摘と同じ報告の残件表に入れて `RETRY` で返す。
足された一次情報が設計の根拠を裏付けているかは、`kaji-issue-verify-design` がその指摘の確認として見る。

## 背景・目的

### Observed Behavior（OB）

設計書の出典に不足があるか、設計が人の決定から外れていると、`review-design` は本来のレビュー（Step 2 と Step 2.5）をせずに `RETRY` で終わることがある。
標準の dev workflow はこの後 `review-design` に戻らないので、設計がレビューされないまま実装に進む。

| Issue | `review-design` の報告の記載 | 差し戻しの理由 |
|---|---|---|
| [#711](https://github.com/apokamo/kaji/issues/711#issuecomment-8041432258) | 「本レビューと完了条件の段階確認は未実施です」 | 出典の区別の不足 |
| [#752](https://github.com/apokamo/kaji/issues/752#issuecomment-8068946827) | 「事前確認で終了し、本レビューと完了条件の段階確認は未実施です」 | AI の仮定の確認先の不足 |
| [#760](https://github.com/apokamo/kaji/issues/760#issuecomment-8072811195) | 「事前確認で終了し、本レビューとテストは実施していません」 | 人の決定からの逸脱 |
| [#448](https://github.com/apokamo/kaji/issues/448#issuecomment-6230644142) | 「通常の設計品質レビューには進んでいません」 | 人の決定からの逸脱 |

### Expected Behavior（EB）

`review-design` が `RETRY` を返すときも、設計のレビューは終わっている。

- `docs/dev/development_workflow.md` § Where the design document is checked: 設計の担当は自分で採点せず、独立したレビューが判定する。レビュー基準 1〜5 は Step 2、完了条件は Step 2.5 で確かめる
- `_shared/review-proportionality.md` § 2: 「Report everything you find, then sort it」

`type:*` ラベルが 1 つに決まらない場合は、この EB の対象にしない（Issue 本文の決定）。

## 再現手順（Steps to Reproduce）

1. 前提: 標準の dev workflow（`.kaji/wf/official/dev.yaml`）。設計書の「重要判断 provenance」に、書き足せば済む不足がある
2. 操作: `review-design` を実行する
3. 結果（OB）: Step 1.5 で `RETRY` になり、Step 2 以降は実行されない。`fix-design` が書き足し、`verify-design` が `PASS` を返すと、`baseline` → `implement` に進む

上の 4 件の報告が、OB を直接示す実際の記録である。

## 根本原因

Step 1.5 の早期終了は、「出典がそろったら、もう一度 `review-design` を実行する」という前提で書かれている。標準の dev workflow にその再実行はない。

- **なぜ誤りか**: `verify-design` は指摘への対応と修正の差分だけを見る。省いたレビューを後で補う工程がない
- **いつから**: 早期終了の指示は `6bf52fca`（2026-02-23）からある。`d16061ad`（2026-03-11、#63）が `verify-design` の `PASS` から実装に進む workflow を加え、レビューが抜けるようになった。`3e774b73`（2026-07-15、#328）が対象を重要判断の出典と決定からの逸脱に広げた
- **同じ前提が残る箇所**: `kaji-issue-verify-design/SKILL.md` の Step 2.1 は、足された一次情報の内容を「次の `/kaji-issue-review-design`」に任せている。これも直す

同じ原因で壊れている skill がほかにないかを、レビュー系の skill と公式 workflow の遷移で確かめた。

| skill | レビューの前に止まる条件 | 判断 |
|---|---|---|
| `kaji-issue-review-code` Step 1.4 | Pre-Handoff Review の証跡がないと `BACK_IMPLEMENT` | 問題なし。`implement` の後に `review-code` がもう一度動く |
| `kaji-issue-review-ready` | なし | 問題なし。`fix-ready` の後も `review-ready` が動く |
| `kaji-i-doc-review`、`kaji-incident-review`、`kaji-review` | `RETRY` で途中終了する指示はない | 問題なし |
| `kaji-issue-review-design`、`kaji-issue-review-code` の Step 2 | ラベルが 1 つに決まらない | Issue の決定により、今の動作のまま残す |

## インターフェース

verdict の値、marker、残件表の列、報告の書式、workflow の遷移は変えない。変わるのは `review-design` が `RETRY` を返すまでに行うことと、`verify-design` が一次情報の指摘で見る内容である。

### 入力

変更なし。

### 出力

`review-design` の動作:

| 設計書の状態 | 変更前 | 変更後 |
|---|---|---|
| 人が決めていない、後から変えにくい判断がある。または正本どうしの矛盾が解けない | レビューに進まず `ABORT` | 同じ |
| 一次情報や出典の記載が足りない | レビューに進まず `RETRY` | 必須の指摘として残し、Step 2 と Step 2.5 を行ってから `RETRY` |
| 人の決定から外れているが、元に戻せる | その時点で `RETRY` を返せる | 同上 |
| 一次情報を開けない | `RETRY`。レビューを続けるかは書かれていない | 同上。確かめられた範囲でレビューを続ける |
| Step 2 の途中で、1 行目の状態だと分かった | `ABORT` | 同じ。残した指摘があっても `ABORT` を優先する |
| 上のどれにも当たらない | 通常のレビュー | 同じ |

`verify-design` が、一次情報や出典を足すよう求めた指摘を判定するとき:

| 足された資料 | 変更前 | 変更後 |
|---|---|---|
| 開けて、指摘にある設計上の主張を裏付ける | `Fixed` | 同じ |
| URL やパスはあるが、開けない | 書かれていない | `Unresolved / remains` |
| 開けるが、主張を裏付けない | `Fixed`（内容は次の `review-design` に任せる） | `Unresolved / remains` |

### 使用例

出典の不足とテストの不足が同時にある設計書への報告。2 件が 1 つの残件表に並ぶ。

```markdown
## 残件表

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | 「API は 100 件ずつ返す」という主張を、レビュー役が開ける資料で確かめられるようにする（理由: ページ分割の設計がこの主張に基づくが、出典がない） | 設計書「方針」、<SHA> | `Initial` |
| Finding 2 | 途中のページの取得に失敗したときの動作を、テストで確かめる（理由: テスト規約が、条件分岐の追加にテストを求めている） | 設計書「テスト戦略」、<SHA> | `Initial` |
```

## 変更スコープ

- `.claude/skills/kaji-issue-review-design/SKILL.md`（Step 1.5、Step 2 の冒頭・一次情報を開けない場合・Key decision audit の末尾）
- `.claude/skills/kaji-issue-verify-design/SKILL.md`（Step 2.1 の `Agree` の項目）
- `.claude/skills/_shared/rebuttal.md`（§ 1.2）、`.claude/skills/_shared/review-proportionality.md`（§ 2）
- `docs/dev/development_workflow.md` と `.ja.md`
- `tests/test_skill_design_contract.py`、`tests/test_skill_review_proportionality.py`、`tests/test_skill_rebuttal.py`
- `CHANGELOG.md`

## 制約・前提条件

- `.kaji/wf/` と `kaji_harness/` は変えない
- `verify-design` が見る範囲（指摘への対応と修正の差分）は変えない
- Step の番号と「Gate Check」の名前を残す。`docs/dev/development_workflow.md` と `kaji-issue-design` が番号で参照している
- `type:*` ラベルの数による差し戻しは、文面も動作も変えない
- 何を必須の指摘にするかは変えない。出典の不足は `_shared/review-proportionality.md` § 2 の「skill が直接定める差し戻し」、決定からの逸脱は条件 1 に当たる
- `kaji-issue-review-design` のほかの部分の整理は #779 で行う。ここでは混ぜない
- skill は配布物なので英語で書く。kaji の Issue 番号や経緯は書かない

## 方針

### 1. `kaji-issue-review-design`

Step 1.5 は「`ABORT` で止まるか、続けるか」だけを決める場所にする。

```text
Step 1.5
  provenance と一次情報を、Issue 本文・人のコメント・正本と突き合わせる
  未決の one-way door、または解けない正本の矛盾がある → ABORT（今と同じ）
  それ以外の不足と逸脱 → Must Fix として控え、Step 2 に進む
Step 2 / 2.5
  全部の観点を確かめる。ここで ABORT の条件が見つかれば ABORT
Step 3
  控えた指摘とほかの指摘を、1 つの報告と 1 つの残件表にまとめる
```

- 判定順の 3 番目は、`RETRY` を返す指示から、指摘として控えて続ける指示に変える
- 「early return」の節を、専用のコメントの雛形ごと削る。報告は Step 3 の雛形だけを使う
- Step 2 の冒頭の「出典がそろっているときだけ進む」という条件を、「Step 1.5 で `ABORT` にならなければ進む」に変える
- 一次情報がない、または開けない場合は、Issue、正本、コードなど確かめられる資料でレビューを続ける。確かめられなかった設計上の主張と、必要な裏付けを、主張ごとに分かるように残件表に書く。残件表にない指摘は、解決済みとして扱われるためである（`_shared/rebuttal.md` § 1.2）
- Key decision audit の末尾は、`ABORT` の条件があれば止まり、それ以外は指摘として控えて続ける、と書く

### 2. `kaji-issue-verify-design`

Step 2.1 の `Agree` の項目から、「次の `/kaji-issue-review-design`」に任せる括弧書きを外す。代わりに次を書く。

- 足された資料を開き、指摘が挙げた設計上の主張を裏付けているかを確かめる
- 開けない、または裏付けていないときは、元の指摘を `Unresolved / remains` とする。新しい指摘にはしない
- 確かめるのは指摘が挙げた主張だけで、ほかの主張には広げない

### 3. 共有の決まりと文書

| 場所 | 変更 |
|---|---|
| `_shared/rebuttal.md` § 1.2 | 「(including the early `RETRY` for missing primary sources)」を消す |
| `_shared/review-proportionality.md` § 2 | 「early `RETRY`」の項目を、一次情報や出典が足りないときの指摘の書き方に直す。確かめられない主張と理由を書く、という中身は残す |
| `docs/dev/development_workflow.md` / `.ja.md` § Where the design document is checked | 表の後に 1 段落足す。出典の不足や決定からの逸脱ではレビューを止めず、ほかの指摘と一緒に `RETRY` で返すこと。レビューに進まないのは `ABORT` のときであること。足された資料の内容は `verify-design` が確かめること |
| `CHANGELOG.md` | `[Unreleased]` の `### Fixed` に足す |

`_shared/critical-decision-checklist.md` は、`RETRY` と `ABORT` の選び方だけを定めていて、途中で終わるとは書いていないので変えない。
`kaji-issue-fix-design` も変えない。残件表の行を直す手順は、行が増えてもそのまま使える。

### 検討した案

| 案 | 判断 | 理由 |
|---|---|---|
| 早期終了をやめる | 採用 | 工程も遷移も増えない |
| `verify-design` の `PASS` の後に `review-design` へ戻す | 不採用 | どの差し戻しでもレビューが 1 回増える |
| 早期終了したときだけ、`verify-design` が全体をレビューする | 不採用 | 修正だけを見るという役割が崩れる |

本来のレビューで新しい必須の指摘が見つかれば、修正の回数は今より増えることがある。見落としていた指摘が表に出るだけなので、受け入れる。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 早期終了をやめるか、後の工程で補うか | やめる | AI の仮定（Issue 本文「重要判断」1。後から変えられる）。根拠は「検討した案」の比較。review-design で確かめる | Step 1.5 は `ABORT` かどうかだけを決め、ほかは指摘として控える |
| ラベルが 1 つに決まらない場合 | 今の動作のまま残す | AI の仮定（Issue 本文「重要判断」2）。実例がなく、正しい扱いも違うため。review-design で確かめる | 該当する文面を変えない |
| `kaji-issue-review-design` の整理 | 別の Issue（#779）で行う | AI の仮定（Issue 本文「重要判断」3）。#763 と #766 を分けた前例に合わせる。review-code で差分を見て確かめる | 早期終了に関わる箇所だけを変える |
| 一次情報を開けないとき | 確かめられた範囲でレビューを続ける | AI の仮定（Issue の方針の最終確認コメント「設計への申し送り」1）。review-design で確かめる | 確かめられない主張と必要な裏付けを残件表に書く |
| 足された資料が主張を裏付けないとき | 元の指摘を未解決とする | AI の仮定（同「設計への申し送り」2）。見る範囲を広げずに済むため。review-design で確かめる | 開けない資料も同じ扱いにする |
| 指摘と `ABORT` の条件が両方あるとき | `ABORT` を優先する | 既存の契約（`_shared/critical-decision-checklist.md`「Do not use `RETRY` to make the AI's fix step fill in a one-way door」） | 控えた指摘は残件表にしない。人が決めた後は `design` から再開し、レビューも最初から行うため、失われない |

後から変えにくい判断で、未決のものはない。

## テスト戦略

### 変更タイプ

skill と文書の文章の変更。`kaji_harness/` の処理は変えない。ただし、レビューが抜ける不具合の再発は既存の検査では見つからないので、恒久の回帰テストを足す。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、規約上 Medium に当たる。

### Medium テスト

`tests/test_skill_design_contract.py` に足す。文章の完全一致ではなく、節の中の要点の語で照合する。「再現」は修正前に失敗するもの、「維持」は修正の前後とも通るものである。

| 種類 | 確かめること |
|---|---|
| 再現 | `kaji-issue-review-design` に、`RETRY` でレビューの前に終わる指示がない。結果を投稿するコマンドの雛形は 1 つだけである |
| 再現 | Step 1.5 が、出典の不足と決定からの逸脱の両方を、指摘として控えて Step 2 に進むよう書いている |
| 再現 | Step 2 に進む条件に、出典がそろっていることを含まない |
| 再現 | 一次情報を開けないときもレビューを続け、確かめられない主張と必要な裏付けを残件表に書く |
| 再現 | Key decision audit の末尾が、逸脱を見つけた時点で `RETRY` を返せる書き方になっていない |
| 維持 | 未決の one-way door と、解けない正本の矛盾では、レビューに進まず `ABORT` にする |
| 再現 | `kaji-issue-verify-design` が、足された資料が主張を裏付けるかを確かめ、裏付けないか開けなければ `Unresolved / remains` とする。次の `review-design` には任せない |
| 維持 | `kaji-issue-verify-design` が見る範囲は、指摘への対応と修正の差分のままである |

早期終了の文面を固定している既存のテストは、次のように扱う。

| テスト | 扱い |
|---|---|
| `tests/test_skill_rebuttal.py` の `test_review_design_early_return_has_remaining_table` | 消す。残る雛形の残件表は `test_initial_review_skill_outputs_remaining_table` が守る |
| `tests/test_skill_review_proportionality.py` の `test_review_design_early_return_names_unverifiable_claim` | 上の「一次情報を開けないとき」のテストに置き換える |
| 同 `test_rule_b1_writes_required_outcome_and_reason` | 「early `RETRY`」の照合を外し、確かめられない主張を書くことの照合は残す |

workflow の遷移は YAML を変えないので、テストを足さない。`verify-design` の `PASS` が `baseline` に進むことは `tests/test_baseline.py` が守っている。

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。

agent が実際に指示どおり動くかを確かめる恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の机上の確認を行う。

### 変更固有の検証

- `make check`（commit の前）
- `make verify-docs`（文書のリンク）
- `git grep -nE 'early return|early .RETRY.|not enter the main review' -- .claude/skills docs/dev` で、`review-design` の早期終了に触れた記述が残っていないことを見る
- `git diff origin/main...HEAD -- .kaji/wf kaji_harness` が空であることを見る
- 変更後の文面に実際の事例を当てはめ、次の結果になることを確かめて、実装の報告に書く

| 事例 | 期待する結果 |
|---|---|
| #711、#752（出典の不足） | 不足を指摘として控え、Step 2 と Step 2.5 を行い、1 つの報告で `RETRY` |
| #448、#760（決定からの逸脱） | 同上 |
| 出典の不足と、ほかの必須の指摘が両方ある | 1 つの残件表に両方の行がある |
| 出典の不足と、未決の one-way door が両方ある | レビューに進まず `ABORT` |
| 足された資料が開けるが、主張を裏付けない（`verify-design`） | 元の指摘が `Unresolved / remains` になり、`RETRY` |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | `development_workflow.md` / `.ja.md` に 1 段落足す。`workflow_completion_criteria.md`、`shared_skill_rules.md`、`workflow_guide.md` は早期終了に触れておらず、変更後の動作とも合うので変えない |
| docs/reference/ | なし | 規約の変更はない |
| docs/cli-guides/ | なし | CLI は変わらない |
| docs/rfc/review-proportionality.md | なし | 早期終了に触れていない。過去の検討の記録である |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に足す。verdict と報告の書式は変わらないので、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 早期終了の指示 | `.claude/skills/kaji-issue-review-design/SKILL.md` 118〜176 行（`f6c23db9`） | 「**do not enter the main review**; post the following comment and end」「**The review ends here. Do not run Step 2 or later.**」 |
| 逸脱で `RETRY` を返せる書き方 | 同 110〜112、248〜249 行 | 「can be restored to the original decision, `RETRY` (Changes Requested)」「Decide by "Order of the Gate Check decision" in Step 1.5」 |
| 次のレビューに任せる記述 | `.claude/skills/kaji-issue-verify-design/SKILL.md` 119〜120 行 | 「whether the content of the primary sources is valid is checked by the next `/kaji-issue-review-design`」 |
| `verify-design` が見る範囲 | 同 15〜16、79 行 | 「The rows of the Disposition table and the fix diff」 |
| 標準の workflow | `.kaji/wf/official/dev.yaml` 77〜99 行 | `review-design` の `RETRY` は `fix-design`、`verify-design` の `PASS` は `baseline` に進む |
| 残件表の引き継ぎ | `.claude/skills/_shared/rebuttal.md` § 1.2、§ 4 | 「An item not listed in Remaining items is closed」。`Unresolved / remains` は「`Agree` but not resolved」 |
| 必須の指摘の定義 | `.claude/skills/_shared/review-proportionality.md` § 2 | 「Report everything you find, then sort it」「Send-backs a skill states directly (missing sources, provenance, …) stay as is」 |
| `RETRY` と `ABORT` の選び方 | `.claude/skills/_shared/critical-decision-checklist.md` § Choosing the verdict | 決定はあるが記載が足りない、または元に戻せるなら `RETRY`。未決の one-way door と正本の矛盾は `ABORT` |
| 設計書を確かめる場所 | `docs/dev/development_workflow.md` § Where the design document is checked | 「the independent review makes the judgment」 |
| 早期終了を固定しているテスト | `tests/test_skill_rebuttal.py`、`tests/test_skill_review_proportionality.py` | 「#### Primary sources or provenance not listed properly」の節を `text.index()` で探すので、節を消すと失敗する |
| 不具合が入った変更 | `6bf52fca`、`d16061ad`、`3e774b73` | `d16061ad` の `workflows/feature-development.yaml` に `verify-design` の `PASS: implement` がある |
| 実際の報告 | #711、#752、#760、#448（リンクは OB の表） | 本来のレビューをしていないと、4 件とも報告に書いている |
| 方針の最終確認 | [#778 のコメント](https://github.com/apokamo/kaji/issues/778#issuecomment-8082934213)「方針の最終確認（workflow を流す前）」 | 「設計への申し送り」1〜4 |
| テストの規約 | `docs/dev/testing-convention.md` | ファイルを読む検査は Medium。同じ不具合が再発しうるときは恒久テストを足す |

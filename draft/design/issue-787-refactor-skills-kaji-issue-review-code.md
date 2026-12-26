# [設計] kaji-issue-review-code から、先に直した規約との食い違いと重複をなくす

Issue: #787

## 概要

`kaji-issue-review-code` の観点を、設計・実装の担当が従う規約に合わせ、重複した確認と不要な説明をなくす。
①〜④ のほかは、確かめる内容と判定の条件を変えない。

以下、「レビュー skill」は `.claude/skills/kaji-issue-review-code/SKILL.md`、「完了条件の文書」は `docs/dev/workflow_completion_criteria.md` と `.ja.md` を指す。
行番号は `124e3bcd` のもの。Issue が示す `6cdf5d1b` の行番号と同じである。

## 背景・目的

### 現状の問題

設計と実装の案内は #760・#766・#781 で直したが、レビュー skill は前のままである。設計書どおりに実装しても、レビュー役が古い書き方に沿って指摘しうる。
また、同じ観点や条件が 2 か所以上にあり、どれに従うかを読み比べることになる。①〜⑨ の内容は Issue の表のとおりで、`124e3bcd` にもすべて残っている。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: 種類だけで混在と読める例 | 1 | 0 |
| M2（②）: 既存のテストがすべて通ることを、いつも求める行（skill と完了条件の文書） | 3 | 0 |
| M3（③）: 返す値がはっきりしない差し戻しの行 | 3 | 0 |
| M4（④）: Python の決まりの行 | 2 | 0 |
| M5（⑤）: 手順と合わない説明 | 1 | 0 |
| M6（⑥）: 観点 A〜F の行 | 12 | 6（一覧が 1 つになる） |
| M7（⑦）: 失敗ログの条件の写し | 1 | 0 |
| M8（⑧）: 重なるチェック欄 | 4 | 0 |
| M9（⑨）: 不要な説明 | 5 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `124e3bcd` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-issue-review-code/SKILL.md
C=docs/dev/workflow_completion_criteria
grep -c 'fix/refactor in feat' $F                                                   # M1: 1
cat $F $C.md $C.ja.md | grep -ciE 'all existing tests PASS|既存テスト全件 PASS'       # M2: 3
grep -cE 'as a Must Fix \(the duty|send-back to ./kaji-i-doc-review' $F             # M3: 3
grep -cE '`Any`|generic Exception' $F                                               # M4: 2
grep -c 'lightweight gate' $F                                                       # M5: 1
grep -cE '^\| [A-F]\. ' $F                                                          # M6: 12
grep -c 'Escape clause of aspect B' $F                                              # M7: 1
grep -cE '^     - \[ \]' $F                                                         # M8: 4
grep -cE '^## When to use|cycle_count|max_iterations|ADR 008|^### Step 4: Completion report' $F  # M9: 5
wc -lc $F                                                                           # 参考: 343 行、20,038 バイト
# 関連するテスト: 398 passed、7 skipped
source .venv/bin/activate && pytest -q tests/test_skill_design_contract.py tests/test_skill_review_proportionality.py \
  tests/test_skill_rebuttal.py tests/test_skill_harness_adaptation.py tests/test_skill_pre_handoff_review.py \
  tests/test_skill_route_markers.py tests/test_skill_language.py tests/test_skill_issue_start_base.py \
  tests/test_skill_kaji_prefix.py tests/test_project_procedures.py tests/workflows/test_review_code_routing.py
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値、verdict marker、`kaji` の CLI、workflow YAML）。残件表の列と、必須の指摘の定義も変えない。

### 入力

今と同じ。使っていない `cycle_count` と `max_iterations` の説明だけを消す。

### 出力

- Issue コメントの「Type-specific additional aspects」の表は、当てはまる観点の行だけになる。この表を機械的に読む処理はない
- stdout の「Code review complete」の表がなくなる。内容は Issue コメントと verdict で分かり、読む処理はない
- `type:*` ラベルが 1 つに決まらないときと `type:docs` のときは、必ず `ABORT` を返す（③）

### 使用例

`/kaji-issue-review-code 787`、または `dev.yaml` の `review-code`。起動方法は変わらない。

### 決まりの置き場所

| 決まり | 変更後の置き場所 |
|---|---|
| テストの合否（baseline の扱いを含む） | レビュー skill Step 1.5 |
| 種類ごとの観点 | レビュー skill Step 2 の 1 つの表 |
| 失敗ログを Red の記録の代わりにできる条件 | 完了条件の文書「Items to check additionally per type」 |
| 言語ごとの書き方の決まり | 導入先の `develop` 手順の規約 |
| 設計した検証が行われたか、実装の担当の証跡があるか | レビュー skill Step 2 の共通観点 4 |

## 制約・前提条件

- 次の名前と番号は、文書・ほかの skill・テストが指しているので残す: Step 1.4、1.5、2、2.5、3、観点の記号 A〜F と名前、共通観点の番号 1〜4、「Choosing the status」
- Step 1.4、Step 1.5、ラベルの確認という順序を変えない
- 次は変えない: Step 1〜1.5 の手順（74〜144）、共通観点の前文と 1（184〜197）、Step 2.5、報告の雛形の「Findings (Must Fix)」以降（262〜296）、`PASS`・`RETRY`・`BACK`・`BACK_IMPLEMENT` の条件（337〜340）、valid_statuses の説明（343）
- skill は配布物なので英語で書き、kaji 固有のコマンドや経緯を足さない
- ①〜⑨ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-issue-review-code/SKILL.md` | ①〜⑨ |
| `docs/dev/workflow_completion_criteria.md`、`.ja.md` | 種類別の表の、review-code × refactor のセル（②） |
| `tests/test_skill_review_code_contract.py`（新規）、`tests/test_project_procedures.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

### 1. 構成の前後

```text
変更前                                    変更後
冒頭の注意、When to use                   別の session を勧める 1 文（⑨）
Input（条件付きの変数の表を含む）         Input（条件付きの変数の表なし。⑨）
Step 1 / 1.4 / 1.5                        同じ。末尾の説明だけ消す（⑤）
Step 2                                    Step 2
  種類の取得、優先順の説明                  種類の取得、ラベルごとの動作の表（③）
  観点の表（種類の列が 4 つ）               観点の表（当てはまる種類の列が 1 つ。①②⑥）
  失敗ログの条件の写し、docs の扱い         失敗ログの 1 段落（⑦）
  共通観点 1〜4                             共通観点 1〜4（2・3 は④、4 は⑧）
Step 2.5 / Step 3                         同じ。marker の説明（⑨）と種類別の表（⑥）だけ短くする
Step 4 Completion report                  なし（⑨）
Verdict output                            同じ。ABORT の行に type:docs を足す（③）
```

### 2. ①② 観点 F と D

文案は次のとおり。意味が同じなら、実装で語を整えてよい。

- **F**: "Have no changes beyond the scope of the Issue slipped in (another feature, a fix for another bug, refactoring unrelated to the Issue, etc.)? A structural change that the approved design document needs is not scope mixing, whatever the type."
- **D**: "Is the test result of Step 1.5 a pass? Has a safety-net test been added where the existing tests were not enough? Where they were enough, does the implementation completion report give the evidence? Has no feature addition or behavior change slipped into `git diff`?"

D は、`clean` なら全件の成功、`known_failures` なら比較で退行 0 件を求めることになる。Step 1.5 の判定をそのまま使うので、許す失敗の範囲を観点の側に書かない。

テストを足さないときの根拠は、実装完了報告で確かめる。実装の担当は Step R2 で、その根拠を実装完了報告に書くよう求められているためである。設計書にある根拠は、変更前の見積もりなので、それだけでは足りない。実装完了報告が設計書の該当する箇所を挙げ、実装の時点でも足りると書いていれば、根拠として認める。

完了条件の文書の review-code × refactor のセルも、同じ内容にする。

- 英語: "The tests pass by the decision of Step 1.5 (no behavior change) / safety net tests added, or evidence in the implementation completion report that the existing tests are enough"
- 日本語: 「Step 1.5 の判定でテストが合格（振る舞い非変更） / safety net テストの追加、または既存テストで足りる根拠が実装完了報告にある」

### 3. ③ ラベルごとの動作

優先順の説明（159〜165）と docs の扱い（182）を、`kaji-issue-implement` Step 2.6 と同じ形の表にまとめる。

| `type:*` ラベル | 動作 |
|---|---|
| 0 個、または 2 個以上 | レビューを始めず `ABORT`。`suggestion` で `/kaji-issue-review-ready` を案内する |
| `type:docs` | レビューを始めず `ABORT`。`suggestion` で `/kaji-i-doc-update` を案内する |
| `type:feature` / `type:bug` / `type:refactor` | その種類の観点を当てはめる |
| そのほかの `type:*` | `type:feature` と同じに扱う |

`ABORT` のときは、ラベル、案内先、Step 1.5 の結果を書いたコメントを、`--verdict-status ABORT` を付けて投稿して終わる。Step 1.5 が不合格でも `ABORT` を返す。`RETRY` にすると、コードのレビューが行われないまま先へ進みうるためである。

### 4. ④⑤ 規約と説明

- 共通観点 2: エラーの扱いが適切か（握りつぶしていないか）、境界値と null の扱いを残し、「no generic Exception」を消す
- 共通観点 3: 型ヒントの行（204）を消す。名前の適切さと、`develop` 手順の規約に従うことを残す
- kaji では、`Any` は `docs/reference/python/type-hints.md`、例外は `error-handling.md` が決めている。`AGENTS.md` の `develop` からたどれるので、確かめる内容は減らない
- 146〜147 の説明は消す。前半（final-check の役割）はレビューの手順に要らず、後半（実装の担当の証跡との照合）は共通観点 4 にある

### 5. ⑥⑦ 種類ごとの観点と失敗ログ

- 本文の表の列は「Aspect」「Applies to」の 2 つにする。A は feat、B・C は bug、D・E は refactor、F は 3 種類すべて。A・B・C・E の文面は変えない
- 報告の表の列は「Aspect」「Result」「Basis」にし、雛形には「その種類に当てはまる観点を 1 行ずつ、記号と名前で書く」という行を 1 つだけ置く。「Target type」は残す
- 失敗ログの段落（180）は、次の 3 点だけにする
  - 完了条件の文書「Items to check additionally per type」の条件に合う実際の失敗ログは、修正前の FAIL のログの代わりになる（節へのリンクを付ける。`_shared/implement-by-type/bug.md` と同じ節）
  - そのときは、修正前の FAIL のログがないことだけでは差し戻さない
  - 使ったことと、ログの場所を、報告の観点 B の根拠に書く（今の 256 行）

修正後の成功、品質検査、同じ原因の箇所の確認を免除しないことは、指した先の節に書かれている。

### 6. ⑧ 共通観点 4

| 今の記述 | 変更後 |
|---|---|
| 209: 足した機能のテストが十分か | 残す |
| 210、212、213: テスト戦略との対応、S/M/L の実装と合格、変更固有の検証 | 「設計書の『Test strategy』が決めたテストと、変更固有の検証が、すべて行われているか」の 1 項目にまとめる。テストの合否は Step 1.5 で決まる |
| 214: 恒久テストを足さない理由が、`test` 手順の規約に反しないか | 残す |
| 216: 行っていなければ Changes Requested。設計のレビューで認めたものを除く | 上の 1 項目に付けて残す |
| 215、217: 実装の担当が実行した `test`・`commit` の出力（`known_failures` のときは比較の結果も）が Issue コメントにあるか。なければ Changes Requested | 1 項目にまとめて残す。どのテストの実行ツールの出力でもよいことも残す |

### 7. ⑨ 不要な説明

| 今の行 | 変更後 |
|---|---|
| 8〜9 | 手で実行するときは、実装した session と別の session を勧める 1 文にする |
| 15〜22 使う場面の表と工程の位置 | 消す。工程の並びは `docs/dev/development_workflow` と workflow YAML にある |
| 38〜43 条件付きの変数の表 | 消す。この skill では使っていない |
| 227 verdict marker | どの判定でも必ず付けることと、`<STATUS>` に入れる値を残す。過去の不具合と ADR の説明を消す |
| 300〜316 完了報告 | Step 4 を消す。stdout の verdict の節は変えない |

### 8. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| Step 1.4 | Issue が対象外としている |
| Input の `step_id`（34） | 使っていないが、Issue の表にない |
| 文書の更新漏れを確かめる観点がないこと | 表にない食い違い。`docs/dev/documentation_update_criteria.md` 14 行と `development_workflow.md` 67 行は、review-code が文書の更新漏れも確かめるとしているが、レビュー skill には明示の観点がない（設計書に挙げた文書は、共通観点 1 で確かめられる）。合わせるには観点の追加か文書の修正が要るので、Issue の「対象スコープ」に従ってここに記録し、直すなら別の Issue で扱う |

### 9. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. レビュー skill、完了条件の文書、CHANGELOG を直す
4. M1〜M9 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 段階 4 の次の skill を整理する | 起票し、方針を確認してから進める | 人の決定: 保守者の指示（2026-12-26。Issue 本文「重要判断」1） | なし |
| この skill を選ぶ | #779 で次に行うとした順 | AI の仮定（同 2）。review-design で確かめる | なし |
| 食い違いをどちらに合わせるか | 設計・実装の担当が従う規約 | AI の仮定（同 3。#760・#766 と同じ方針）。review-design で確かめる | ①〜④ の文案と、「決まりの置き場所」 |
| 実案件での確認を待つか | 待たない。記述の単位で戻す | AI の仮定（同 4）。完了後の実案件 5 件で確かめる | 項目ごとに独立した差分にする |
| Step 1.5 が不合格で、ラベルも決まらないとき | `ABORT` | AI の仮定。根拠: `RETRY` ではコードのレビューが抜けうる。Step 1.5 の結果はコメントに残る。review-design で確かめる | 「方針」3 |
| ⑤ の説明を直すか消すか | 消す | AI の仮定。根拠: 残す内容がほかの場所にある。review-design で確かめる | 「方針」4 |
| 観点の表の形 | 記号と名前を残し、種類を 1 列にする | AI の仮定。根拠: `development_workflow` が「観点 F」「共通観点 4」を指している。review-code で確かめる | 「方針」5 |
| 完了報告を消すか | 消す | AI の仮定（Issue の ⑨。#779 と同じ）。review-design で確かめる | Issue コメントの雛形の「Decision」は残す |
| 文書の更新漏れの観点 | 足さない。記録だけする | Issue 本文「対象スコープ」の、表にない食い違いの扱い | 「方針」8 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）と、文書の文章の変更。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- 残した不足の理由の判断（`test_skill_pre_handoff_review.py`）、Step 1.4 の検査（`test_skill_route_markers.py`）
- 必須の指摘の定義への参照、`BACK` の条件、残件表（`test_skill_review_proportionality.py`、`test_skill_rebuttal.py`）
- `commit` の gate に入らないテストも実行すること（`test_project_procedures.py`）、workflow の遷移（`tests/workflows/test_review_code_routing.py`）

守られていないのは、Step 1.5 の不合格の条件、テストと証跡の不足による差し戻し、種類ごとの観点、文書からの参照である。これを先に足す。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

`tests/test_skill_review_code_contract.py` に置く。文章の完全一致ではなく、節の中の要点の語で照合する。「維持」は変更の前後とも通る（bridging test に当たる）。「整理」は変更前に失敗する。

| 種類 | 確かめること |
|---|---|
| 維持 | Step 1.5 は、gate の失敗、退行、古いか欠けた baseline を Changes Requested とする |
| 維持 | 共通観点 4 は、設計した検証をしていないとき（設計のレビューで認めたものを除く）と、実装の担当の出力がないときを Changes Requested とし、`known_failures` のときは比較の結果も求める |
| 維持 | `development_workflow` の日英の表が指す Step、観点 F（範囲の混在）、共通観点 4（テスト）が、レビュー skill にある |
| 整理 | ラベルが 0 個・2 個以上のときと `type:docs` のときは `ABORT` で、案内先がそれぞれ `/kaji-issue-review-ready` と `/kaji-i-doc-update` である |
| 整理 | 観点 A〜F が 1 回ずつあり、当てはまる種類が「方針」5 のとおりである。報告の雛形に同じ一覧がない |
| 整理 | 観点 D は Step 1.5 の判定を使い、テストを足さないときは、既存のテストで足りる根拠を実装完了報告で確かめる。根拠の置き場所として設計書を挙げていない。完了条件の文書の日英のセルも同じ |
| 整理 | 観点 F は、承認された設計に必要な構造の変更を混在に数えず、別の機能と別の不具合の修正は確かめる |
| 整理 | 共通観点 2・3 に Python の決まりがなく、握りつぶし、境界値、null、`develop` 手順の規約が残っている |
| 整理 | 失敗ログの段落が完了条件の文書の実在する節を指し、修正前の FAIL のログがないことだけでは差し戻さないとしている |

`test_project_procedures.py` の `test_review_code_runs_test_commands_outside_the_gate` は、共通観点 4 の文面を固定している後半の照合を消す。同じ内容は、上の「維持」の 2 つ目が守る。前半は残す。

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。
agent が指示どおり動くかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 5 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M9 の再計測
- `git diff origin/main...HEAD --name-only` が「変更スコープ」の表と設計書だけである
- レビュー skill の差分で、「制約・前提条件」に挙げた変えない範囲に変更行がない
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 次の事例を変更の前後の文面に当てはめ、結果を実装の報告に書く

| 事例 | 変更前 | 変更後 |
|---|---|---|
| bug の修正で、承認された設計にある構造の変更を行った | 混在と読める | 指摘しない |
| bug の修正に、別の機能の追加が混ざっている | 観点 F ❌ | 同じ |
| refactor で、baseline が `known_failures`、比較の退行は 0 件 | 観点 D ❌ と読める | 観点 D ✅ |
| refactor で、比較に退行がある | `RETRY` | 同じ |
| refactor でテストを足さず、既存のテストで足りる根拠が実装完了報告にある | 観点 D ❌ と読める | 観点 D ✅ |
| refactor でテストを足さず、根拠が設計書にだけある | 観点 D ❌ | 同じ |
| refactor でテストを足さず、根拠がどこにもない | 観点 D ❌ | 同じ |
| ラベルが 0 個、または 2 個 | `ABORT` か `RETRY` かはっきりしない | `ABORT` |
| `type:docs` | 返す値がない | `ABORT` |
| Pre-Handoff Review の記録がなく、ラベルも 0 個 | `BACK_IMPLEMENT` | 同じ |
| bug で修正前の FAIL のログがなく、条件に合う失敗ログがある | それだけでは差し戻さない | 同じ |
| bug で修正前の FAIL のログも、条件に合う失敗ログもない | 観点 B ❌ | 同じ |
| 設計した Medium テストがなく、設計のレビューでも認めていない | `RETRY` | 同じ |
| 実装の担当のテストの出力が、Issue コメントにない | `RETRY` | 同じ |
| エラーを握りつぶしている | 指摘する | 同じ |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない。ADR 008 の内容も変わらない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | 完了条件の文書の 1 セル（日英）。`development_workflow` の 82〜83 行と 128〜130 行は、変更後も正しいので変えない |
| docs/reference/ | なし | `Any` と例外の決まりはすでにある |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | 配布する skill の変更なので `### Changed` に書く。③ は、ABORT とする今の判定表に本文を合わせるもので、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 整理する skill | `.claude/skills/kaji-issue-review-code/SKILL.md`（`124e3bcd`） | 「方針」に挙げた行 |
| ①: 観点 F の範囲 | `draft/design/issue-781-feat-skills-1.md` 122 行 | 「観点 F が見るのは、紛れ込んだ変更である。承認された設計の「変更スコープ」にある構造の変更は、これに当たらない」 |
| ①: 実装側の決まり | `.claude/skills/_shared/implement-by-type/bug.md` Step B2、`kaji-issue-implement/SKILL.md` Step 4 | 「Make the fix that the design document describes, including its structural changes」「The structural changes in the design document are part of this step」 |
| ②: 実装側の決まり | `.claude/skills/_shared/implement-by-type/refactor.md` Step R2、R4 | 「If the existing tests are enough, add none and write the evidence in the implementation completion report」「If the baseline is `known_failures`, judge by the comparison」 |
| ②: 設計側の決まり | `.claude/skills/_shared/design-by-type/refactor.md`「Test strategy」 | 「If existing tests are enough, none is needed (write the evidence)」 |
| ③: 合わせる先 | `.claude/skills/kaji-issue-design/SKILL.md` Step 1.5、`kaji-issue-implement/SKILL.md` Step 2.6 | 0 個か複数なら `/kaji-issue-review-ready` を案内して `ABORT`、`type:docs` なら `/kaji-i-doc-update` を案内して `ABORT` |
| ③: 遷移 | `.kaji/wf/official/dev.yaml` の `review-code` と `fix-code` | `RETRY` は `fix-code` へ進み、`verify-code` の `PASS` で `final-check` に進む。`ABORT` は `end` |
| ④: kaji の規約 | `docs/reference/python/type-hints.md` 10 行、`error-handling.md` 10 行 | 「Avoid the `Any` type」「No swallowing — do not write `except Exception: pass`」 |
| ④: 規約の探し方 | `.claude/skills/_shared/project-procedures.md` 冒頭 | 「A skill never hardcodes the development procedures of one repository: … or coding conventions」 |
| ②⑦: 完了条件の文書 | `docs/dev/workflow_completion_criteria.md` 217、220 行（日本語版 205、208 行） | review-code × refactor のセルと、失敗ログの条件。「this exception only substitutes for the pre-implementation Red log」 |
| ⑧: 証跡を読む側 | `.claude/skills/kaji-i-dev-final-check/SKILL.md` Step 2-1 | レビュー結果のコメントから読むのは、判定と独立したテスト実行の結果である |
| 観点を名前で指す文書 | `docs/dev/development_workflow.md` / `.ja.md` 128〜130 行 | 「Step 2, aspect F」「Step 1.5 and common aspect 4」 |
| 必須の指摘の定義 | `.claude/skills/_shared/review-proportionality.md` § 2 | 「Send-backs a skill states directly (… labels, tests, evidence; failed gates) stay as is」 |
| skill の書き方 | `docs/dev/skill-authoring.md` § Progressive disclosure and lazy loading | 「Do not copy rule text under a skill」「Externalization must not remove responsibilities such as gates, evidence, verdicts, and stop criteria」 |
| 方針の確認 | [#787 のコメント](https://github.com/apokamo/kaji/issues/787#issuecomment-8085921922)（`/kaji-issue-policy-check` の結果） | 「設計への申し送り」4 点 |
| 整理の進め方とテスト | [#710](https://github.com/apokamo/kaji/issues/710)「段階 4」「進める条件」 | 「動作を決める条件と証跡は残す」「文章を固定しているテストは、同じ子 Issue で、コマンドか契約のテストに置き換える」 |
| 設計のレビュー側の整理 | `draft/design/issue-779-refactor-skills-kaji-issue-review-design.md` | 使う場面の表、変数の表、marker の説明、完了報告を同じ形で整理した |

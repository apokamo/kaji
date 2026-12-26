# [設計] kaji-issue-review-design から重複した確認と不要な説明をなくす

Issue: #779

## 概要

`kaji-issue-review-design` の `SKILL.md` で、同じ決まりを 1 か所にまとめ、実在しない節への参照を直す。
レビューで確かめる内容、判定、報告の書式は変えない。

以下、「レビュー skill」は `.claude/skills/kaji-issue-review-design/SKILL.md`、「設計 skill」は `.claude/skills/kaji-issue-design/SKILL.md`、「テスト規約」は `docs/dev/testing-convention.md` を指す。
行番号は `fbfbf0fe`（#778 が入った後）のもの。

## 背景・目的

### 現状の問題

レビュー skill の Step 1.5 と Step 2 は、レビュー役と設計の担当の両方が読む。同じ決まりが何か所にもあると、どれに従うかを両方が読み比べることになる。
Issue の ①〜⑥ は、`fbfbf0fe` でもすべて残っていた。#778 で行がずれたので、対応を示す。

| | Issue の行（`25694787`） | 今の行（`fbfbf0fe`） | 問題 |
|---|---|---|---|
| ① | 281〜282 | 227〜228 | テスト規約にない節の名前を指している |
| ② | 97〜116、236〜249 | 97〜120、182〜195 | 重要判断の確認が 2 か所にあり、基準が `_shared/critical-decision-checklist.md` の写しになっている |
| ③ | 270〜277、283〜285 | 216〜223、229〜231 | テスト戦略の説明がテスト規約と重なる |
| ④ | 278〜280 | 224〜226 | 長い受け入れ確認の条件と計算が、設計 skill の Step 2 と重なる |
| ⑤ | 217〜234 | 163〜180 | 重み付けの表と種類別の観点が重なる。任意の項目と条件付きの項目が区別されていない |
| ⑥ | 8〜9、17〜24、42〜43、62、185、299、359〜375 | 8〜9、17〜24、38〜43、62、129、245、305〜321 | 使う場面の表、使わない変数、読むツールの指定、強調だけの前置き、過去の不具合の説明、重なる完了報告 |

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: 実在しない節の名前を含む行 | 2 | 0 |
| M2a（②）: Step 2 にある、重要判断の確認の節 | 1 | 0 |
| M2b（②）: チェックリストから写した、記録の書式の行 | 2 | 0 |
| M3（③）: 省く理由にならない例に付けた説明の行 | 3 | 0 |
| M4（④）: 予備時間を含む計算の内訳の行 | 1 | 0 |
| M5（⑤）: 重み付けの表と、種類別の観点の見出し | 2 | 0（1 つの一覧になる） |
| M6（⑥）: 不要な説明の行 | 7 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。変更前の値は `fbfbf0fe` で測った。

```bash
F=.claude/skills/kaji-issue-review-design/SKILL.md
# M1: 2
grep -cE 'Changes that alter runtime behavior|Reasons that must not be used for omission' $F
# M2a: 1
grep -c '^#### Key decision audit' $F
# M2b: 2
grep -cE '4 elements|Even for "None"' $F
# M3: 3
grep -cE 'shortened with a sample|fixable problems, not reasons|differs by test size' $F
# M4: 1
grep -c 'reserve time R' $F
# M5: 2
grep -cE '^\*\*(Weighting per type|Type-specific additional viewpoints)' $F
# M6: 7
grep -cE '^## When to use|cycle_count|max_iterations|with the Read tool|^\*\*Important\*\*: when reviewing|ADR 008|^### Step 4: Completion report' $F
# 参考値: 349 行、20,154 バイト
wc -lc $F
# 関連するテスト: 308 passed、1 skipped
source .venv/bin/activate && pytest -q tests/test_skill_design_contract.py tests/test_skill_review_proportionality.py \
  tests/test_skill_rebuttal.py tests/test_skill_harness_adaptation.py tests/test_skill_pre_handoff_review.py \
  tests/test_skill_language.py tests/test_project_procedures.py
```

`grep -c` は 0 件のとき終了コード 1 を返す。値だけを見る。
対象は手順書なので、循環的複雑度とカバレッジは測らない。文面を守っているテストの範囲は「テスト戦略」に書く。

## インターフェース

公開インターフェースは変えない。対象は、判定（`PASS`・`RETRY`・`ABORT`）とその条件、verdict marker、Issue コメントの雛形、残件表の列、`kaji` の CLI、workflow YAML である。

### 入力

今と同じ。`issue_id`、`issue_ref`、`design_path` を使う。注入される変数も変わらない。使っていない `cycle_count` と `max_iterations` の説明だけを消す。

### 出力

今と同じ。Issue コメント、stdout の verdict、`kaji verdict publish` による公開。
stdout に出していた「Design review complete」の表だけがなくなる。中身（Issue、判定、次の工程）は Issue コメントと verdict で分かり、この表を読む処理はない。

### 使用例

`/kaji-issue-review-design 779`、または `dev.yaml` の `review-design`。起動方法は変わらない。

### 決まりの置き場所

| 決まり | 変更後の置き場所 |
|---|---|
| 重要判断の分類、記録の書式、`RETRY` と `ABORT` の選び方の基準 | `_shared/critical-decision-checklist.md` |
| 重要判断を確かめることと、止まるか続けるかの順序 | レビュー skill Step 1.5 |
| 長い受け入れ確認の、(a) の計算の内訳 | 設計 skill Step 2 |
| 長い受け入れ確認に当たる条件、(b) で確かめること、差し戻しの条件 | レビュー skill Step 2（今の文面のまま。「方針」4） |
| テストの不足で差し戻す条件 | レビュー skill Step 2（導入先の規約に基準がなくても効くように残す） |
| 種類ごとに、どこをよく見るか | レビュー skill Step 2 の 1 つの一覧 |

## 制約・前提条件

- `### Step 1.5: `、`### Step 2: `、`### Step 2.5: ` の見出しと「Gate Check」の名前を残す。設計 skill と `docs/dev/development_workflow` が指している。
- #778 の動作を保つ。直せる出典の不足や決定からの逸脱があっても Step 2 と Step 2.5 を行い、1 つの残件表にまとめる。
- `type:*` ラベルが 1 つに決まらないときの 2 項目（154〜155）と、`type:docs` の文（178）は変えない。
- 「Criteria for choosing the status」の表と、Issue コメントの雛形は変えない。
- skill は配布物なので英語で書き、kaji 固有のコマンドや経緯を足さない。
- ①〜⑥ に当たらない記述は言い換えない。差分を項目ごとに確かめられるようにするためである。

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-issue-review-design/SKILL.md` | ①〜⑥ |
| `docs/dev/development_workflow.md`、`.ja.md` | 「設計書を確かめる場所」の表。重要判断の行の場所を、Step 2「Key decision audit」から Step 1.5（Gate Check）に直す |
| `tests/test_skill_design_contract.py`、`tests/test_skill_review_proportionality.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed`。配布する skill の変更なので書く |

## 方針

### 1. 構成の前後

```text
変更前                                       変更後
When to use                                  （なし）
Step 1.5 Gate Check                          Step 1.5 Gate Check
  1 設計書を読む                               1 設計書を読む
  2 一次情報の記載                             2 一次情報の記載
  3 重要判断の記録の書式                       判断の順序
  判断の順序 1〜3                                1 重要判断を確かめる（②の統合先）
                                                 2 ABORT / 3 Must Fix として続ける（文面はそのまま）
Step 2                                       Step 2
  一次情報の使い方                             一次情報の使い方
  種類の取得、重み付けの表、種類別の観点       種類の取得、種類ごとの 1 つの一覧（⑤）
  Key decision audit                           （Step 1.5 へ）
  Review criteria 1〜5                         Review criteria 1〜5（4 を短くする。①③④）
Step 2.5 / Step 3                            Step 2.5 / Step 3（marker の説明を短くする。⑥）
Step 4 Completion report                     （なし）
Verdict output                               Verdict output
```

### 2. ① 実在しない参照

| 今の名前 | 直した後 |
|---|---|
| Changes that alter runtime behavior | Changes that change runtime behavior |
| Reasons that must not be used for omission | Invalid reasons (automatically Changes Requested) |

今の 227 行にある「or its equivalent」は残し、228 行の参照にも付ける。導入先の規約に同じ名前の節があるとは限らないためである。
直した後の節には、レビュー skill が例に挙げていない「小さな変更だから不要」も載っている。これは今も規約への違反として必須の指摘になる（`_shared/review-proportionality.md` § 2 の条件 1）ので、差し戻しの条件は増えない。

### 3. ② 重要判断の確認

Step 1.5 の「Order of the Gate Check decision」の項目 1 にまとめる。`ABORT` はレビューの前に決めるので、確認もそこで終わらせる。

- 項目 1 に書くこと: 設計書と provenance を、Issue 本文、人のコメント、既存の契約、指定された正本と**自分で**突き合わせ、チェックリストに従って次を確かめる
  - 人の決定: 出典をたどれるか。設計がその範囲で詳しくしているだけで、上書き・弱化・参考資料への格下げをしていないか
  - AI の仮定: 人の決定と区別され、後から変えられるもので、根拠と、後で確かめる工程があるか
  - 後から変えにくい判断: 未決のものを、AI が自分の解釈で埋めていないか（チェックリストの「Decision axes that tend to be one-way doors」を見る）
- 項目 2（`ABORT`）と項目 3（Must Fix として控えて続ける）、その前の説明（106〜107）は、文面を変えない
- 消すもの: 97〜102 の記録の書式（チェックリストの「Provenance record format」にある）、119〜120 の「`RETRY` に回して fix に判断を埋めさせない」（同「Choosing the verdict」にある）、Step 2 の「Key decision audit」
- 残すもの: `ABORT` のコメントに書く内容と marker（118〜119）、Step 2 の冒頭にある「途中で `ABORT` の条件が見つかれば止まる」（126〜127）

### 4. ③④ テスト戦略の観点

レビュー基準 4 を次の内容にする。

| 今の記述 | 変更後 |
|---|---|
| 217: テストケースの列挙でなく、確かめる観点を書く | 残す |
| 219〜223: 変更の種類、S/M/L の観点、4 条件に沿った理由、省く根拠の証拠、隔離の方針 | 5 点とも残し、チェック欄の列挙を短い文にまとめる |
| 224〜226: 長い受け入れ確認 | 当たる条件（224）、(b) の内容、`RETRY` の条件（225）、当たらないとき（226）は、文面を変えずに残す。変えるのは (a) の括弧の中だけで、計算の内訳を消し、設計 skill Step 2「Long-running acceptance」の (a) の式を指す |
| 227: 新しいテストが原則要る 5 種類の変更で、テストを省いていれば Changes Requested | 5 種類の列挙と条件を残す。参照だけを直す（①） |
| 228〜231: 省く理由にならないもの。当たれば Changes Requested | 条件と理由の例を残す。各例の「→」の後の説明だけを消す |

219〜223 をテスト規約への参照だけにしない理由は 2 つある。導入先の規約に同じ基準があるとは限らないことと、222（省く根拠の証拠）はテスト規約の「Review checklist」にもないことである。

④で条件を設計 skill への参照に置き換えないのは、2 つの skill の文面に差があり、置き換えると判定が変わるためである。

| | レビュー skill（224〜225） | 設計 skill（247〜257） | 置き換えたときに変わること | 扱い |
|---|---|---|---|---|
| 新しい環境での反復 | 「repeated in a fresh environment」 | 「for each fix」が付く | 修正と関係なく反復する確認が、対象から外れる | 今の文面を残す |
| 入れ子の実行 | 「nested full workflow」 | 「nested `kaji run`」 | workflow の一部だけの短い実行も、対象に入る | 同上 |
| (b) | 分ける先と、証跡の置き場所 | 完了条件に書くことも求める | 完了条件に書いていない設計が、差し戻しになる | 同上 |
| (a) | 実装、検証、回数の上限 × 見積もり、報告、予備時間 R の合計が timeout 以下 | 同じ項目の合計が T 以下。失敗の修正の時間を明記し、R の式もある | なし。失敗の修正は、今の「the whole attempt of that step」にも含まれる。R の式はレビュー skill になく、今も設計 skill を見ないと計算を確かめられない | 設計 skill を指す |

外部 agent と 25% の条件は、どちらの skill でも同じである。
設計の担当が書く条件とレビューの条件に差があること自体は、合わせると判定が変わるので、この Issue では直さない。Issue 本文の「対象スコープ」に従って食い違いとしてここに記録し、直すなら別の Issue で扱う。

### 5. ⑤ 種類ごとによく見る点

見出し「Get the type and weight the viewpoints」と、ラベルの数の確認は残す。表と種類別の観点を、次の 1 つの一覧に置き換える。158〜161 の分岐は「重み付けを適用する」を「一覧のその種類の項目を使う」に直すだけで、対応は変えない。

| 種類 | 特によく見る基準 | その種類で見ること |
|---|---|---|
| feat（ほかの種類も同じ） | 1〜5 のすべて。中心は 2 | use case が具体的か。使用例、名前、慣用に合うか。新しい処理の異常系。S/M/L の観点。代案の検討は**任意**で、書かれていないことを不足としない |
| bug | 3、4 | OB と EB が一次情報で裏付けられているか。再現手順が最小か。根本原因が「なぜ」まで書かれているか。同じ原因で壊れている箇所を調べたか。再現テストがあるか（**必須**）。インターフェースは原則変わらない |
| refactor | 1、4 | ベースラインの計測コマンドがあるか。改善指標を測れるか。公開インターフェースを変えない宣言があるか。動作が変わらないことを守るテストの方針が明確か。bridging test は、**今のテストで足りないとき**に要る。足りるなら、その根拠があればよい |
| docs | 5 だけ | 今の 178 の文をそのまま置く |

- 任意と条件付きの区別は、`_shared/design-by-type/feat.md`（「optional but recommended」）と `refactor.md`（「If existing tests are enough, none is needed (write the evidence)」）に合わせる
- High・Medium・Low の段階は書かない。必須かどうかを決めず（#739）、よく見る場所は一覧で分かる
- 一覧の後の注意（180）は、「一覧はよく見る場所を示す。Must か Should かは `_shared/review-proportionality.md` § 2 で決める」という意味を保つ

### 6. ⑥ 不要な説明

| 今の行 | 変更後 |
|---|---|
| 8〜9 | 手で実行するときは、設計した session と別の session を使うよう勧める 1 文にする |
| 17〜24 使う場面の表と工程の位置 | 消す。工程の並びは `docs/dev/development_workflow` と workflow YAML にある |
| 38〜43 条件付きの変数の表 | 表ごと消す。この skill では使っていない |
| 62 「with the Read tool」 | ツールの指定だけを外す |
| 129 「Important」の前置き | 消す。直後の手順 1 を「設計書に挙がった一次情報を、それぞれ実際に開く」という意味に直し、指示を残す |
| 245 verdict marker | どの判定でも必ず付けることと、`<STATUS>` に入れる値だけを残す。過去の不具合と ADR の説明を消す |
| 305〜321 完了報告 | Step 4 を消す。stdout の verdict の節は変えない |

### 7. 整理せずに残すもの

| 記述 | 残す理由 |
|---|---|
| テストの不足で差し戻す条件と、その対象の列挙（227〜231） | 導入先の規約に基準がないと、今は差し戻す設計が通ってしまう |
| 長い受け入れ確認に当たる条件と、(b) の内容（224〜225） | 設計 skill の条件とは範囲が違い、参照に置き換えると判定が変わる（「方針」4） |
| `ABORT` で書く内容が 2 か所（118〜119 と 348〜349）にあること | 前者は Issue コメント、後者は verdict の `suggestion` の指示で、出す先が違う |
| 「Criteria for choosing the status」の、`RETRY` と `ABORT` の条件（345〜346） | 判定の条件そのもの。②の対象の行ではない |
| Input の `step_id`（36） | 使っていないが、Issue の一覧にない |
| ラベルが 0 個のときの文（155）に「Stop with Changes Requested」がないこと | 表にない食い違い。ラベルの扱いは Issue が対象外としている。動作に差が出た例はないので、別の Issue も作らない |

### 8. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. レビュー skill、`development_workflow`、CHANGELOG を直す
4. M1〜M6 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 段階 4 の「ほかの skill」を始める | 起票し、方針を確認してから進める | 人の決定: 保守者の承認（2026-12-26。Issue 本文「重要判断」1） | なし |
| 動作を変えるか | 変えない。揃っていない判定が見つかっても直さない | 人の決定: #710 段階 4「1 つの skill の、動作を変えない整理を、外す要素 1 つと数える」 | 変えない文面を「制約・前提条件」に挙げ、事例の照合で確かめる |
| 最初にこの skill を選ぶ | `kaji-issue-review-code` は次にする | AI の仮定（Issue 本文「重要判断」2）。review-design で確かめる | ほかの skill の同じ記述には触れない |
| 先に入った変更の実案件での確認を待つか | 待たない | AI の仮定（同 4）。実案件 5 件の確認項目で確かめる | 項目ごとに独立した差分にし、記述の単位で戻せるようにする |
| ②をどこにまとめるか | Step 1.5 | AI の仮定。根拠: `ABORT` をレビューの前に決める今の順序を保て、確認が 1 回で済む。review-design で確かめる | 「判断の順序」の項目 1 に置き、項目 2 と 3 の文面を変えない |
| ③をどこまで減らすか | 重なる説明だけ。5 つの観点と差し戻しの条件は残す | AI の仮定（Issue の方針の最終確認コメント、旧③・⑥の指摘への対応）。review-design で確かめる | 「方針」4 の表 |
| ④で設計 skill に任せる範囲 | (a) の計算の内訳だけ。当たる条件と (b) は今の文面を残す | 動作を変えないという人の決定（上の 2 行目）に従う。任せる範囲は AI の仮定（同コメント「設計への申し送り」2 を、判定が変わらない範囲に限った）。verify-design で確かめる | 2 つの skill の文面の差を「方針」4 の表で照合した |
| ⑤の形 | 種類ごとの 1 つの一覧。High などの段階は書かない | AI の仮定（Issue 本文の⑤）。review-code で差分を見て確かめる | 任意・必須・条件付きを一覧に書く。見出しは残し、文書からの参照を保つ |
| 完了報告を消すか | 消す。次の工程の案内を別の場所に移さない | AI の仮定（Issue 本文の⑥）。根拠: 雛形の「Verdict」が、実装に進めるか設計を直すかを示している。review-design で確かめる | Issue コメントの雛形は変えない |

後から変えにくい判断で、未決のものはない。どれも skill の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

skill と文書の文章の変更。`kaji_harness/` の処理は変えない。
レビュー役への指示が整理で抜けることと、名前による参照が切れることは、既存の検査では見つからない。①は実際に起きた例である。そのため、この 2 つは恒久テストで守る。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- #778 の動作（`tests/test_skill_design_contract.py`。控えて続ける、`ABORT` で止まる、開けない一次情報の扱い）
- 残件表と、必須の指摘の定義への参照（`tests/test_skill_rebuttal.py`、`tests/test_skill_review_proportionality.py`）
- verdict の例の書式（`tests/test_skill_harness_adaptation.py`）、設計 skill からの案内（`tests/test_skill_pre_handoff_review.py`）

守られていないのは、重要判断の 3 点、テストの不足による差し戻しの条件、種類ごとの任意と必須の区別、文書からの参照である。これを先に足す。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

文章の完全一致ではなく、節の中の要点の語で照合する。「維持」は変更の前後とも通る（bridging test に当たる）。「整理」は変更前に失敗する。

| 種類 | 確かめること | 場所 |
|---|---|---|
| 維持 | 新しいテストが要る 5 種類の変更でテストを省いたときと、省く理由にならない理由を挙げたときは、Changes Requested | `test_skill_design_contract.py` |
| 維持 | レビュー基準 1〜5 が、この順で並んでいる | 同上 |
| 維持 | `development_workflow` の日英の表で、レビュー skill の Step と節の名前として挙げたものが、実際の見出しにある | 同上 |
| 整理 | レビュー skill がテスト規約の節として挙げる名前が、`docs/dev/testing-convention.md` の見出しにある | 同上 |
| 整理 | Step 1.5 が、人の決定の出典、AI の仮定とそれを確かめる工程、未決の one-way door を、チェックリストに従って確かめるよう求める。Step 2 に同じ確認の節がない | 同上 |
| 整理 | feat の代案は任意、bug の再現テストは必須、refactor の bridging test は今のテストで足りないとき、と書いている | 同上 |

`development_workflow` の表の検査は、レビュー skill の節だけを消して表を直し忘れたときに失敗する。

今の見出しや文面に依存しているテストは、次のように変える。

| テスト | 扱い |
|---|---|
| `test_review_design_audit_stops_only_for_abort` | 節がなくなるので消す。止まる条件は `_gate_decision` を使う既存の 2 件が、確かめる内容は上の「整理」のうち Step 1.5 の検査が守る |
| `test_review_design_judges_long_running_acceptance_by_applicability` | 今の照合はすべて残し、2 つ足す。1 つは、当たる 4 つの条件（入れ子の full workflow、外部 agent、新しい環境での反復、25%）がそろっていること（維持）。もう 1 つは、(a) が設計 skill の式を指していること（整理）。式そのものは `test_design_asks_for_long_running_acceptance_only_when_it_applies` が守る |
| `tests/test_skill_review_proportionality.py` の `test_review_design_weight_does_not_decide_must_fix` | 終わりの目印を、次の見出し（Review criteria）に変える。「よく見る場所を示す」ことと、必須かどうかを § 2 で決めることの照合は残す |

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。
agent が指示どおり動くかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 5 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書のリンク）
- M1〜M6 の再計測
- `git diff origin/main...HEAD -- .kaji/wf kaji_harness .claude/skills/kaji-issue-design .claude/skills/_shared` が空である
- レビュー skill の差分で、次の範囲に変更行がない: 「判断の順序」の項目 2 と 3、154〜155、224 と 226、225 の (a) の括弧の中以外、Step 2.5、Step 3 の雛形、「Verdict output」以降
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 次の事例を変更の前後の文面に当てはめ、結果が同じになることを確かめて、実装の報告に書く

| 事例 | 前後で同じになる結果 |
|---|---|
| provenance の表に、AI の仮定を確かめる工程がない | 控えて Step 2・2.5 を行い、`RETRY` |
| 人の決定を設計が弱めているが、元に戻せる | 同上 |
| 未決の one-way door がある | レビューに進まず `ABORT` |
| Step 2 の途中で、正本どうしの解けない矛盾が見つかった | 控えた指摘があっても `ABORT` |
| 条件分岐を足すのに、テストを省いている | `RETRY` |
| 省く理由が「Small で足りている」（実行時のコード変更） | `RETRY` |
| 外部 agent を使う確認があるのに、(a) も (b) もなく、節もない | `RETRY` |
| 修正の有無と関係なく、毎回新しい環境を作って同じ確認を 3 回行う（1 回は timeout の 10%、外部 agent も入れ子の workflow もない）。(a) も (b) もなく、節もない | `RETRY` |
| 入れ子の `kaji run` で、agent を使わない 1 つの step だけを 1 回動かす（timeout の 25% 以下）。節がない | 指摘しない |
| (b) として、分ける先と証跡の置き場所を書いたが、Issue の完了条件には書いていない | 長い受け入れ確認の項目では指摘しない |
| 長い受け入れ確認がなく、節もない | 指摘しない |
| feat の設計書に代案の検討がない（ほかに不足なし） | 必須の指摘にしない |
| refactor で bridging test がなく、今のテストで足りる根拠がある | 必須の指摘にしない |
| `type:*` ラベルが 0 個、または 2 個 | レビューに進まず差し戻す |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない。ADR 008 の内容も変わらない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | `development_workflow.md` / `.ja.md` の表の 1 行。同じ表のほかの行（Step 1.5、種類の節、Review criteria、Step 2.5）と、種類別の違いの表（81 行）は、変更後も正しいので変えない。`workflow_completion_criteria.md` と `workflow-authoring.md` は節の名前を指しておらず、変えない |
| docs/reference/ | なし | 規約の変更はない |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | `### Changed` に足す。判定と報告の書式は変わらないので、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 整理する skill | `.claude/skills/kaji-issue-review-design/SKILL.md`（`fbfbf0fe`） | 「背景・目的」の表の行 |
| 重要判断の正本 | `.claude/skills/_shared/critical-decision-checklist.md` 冒頭、「Provenance record format」、「Choosing the verdict」 | 「refer to this document and do not copy its judgment criteria into individual skills」「If there is nothing to decide, do not omit the table; record "none" and the grounds for that check」「Do not use `RETRY` to make the AI's fix step fill in a one-way door」 |
| テスト規約 | `docs/dev/testing-convention.md` 65、139、228〜235 行 | 見出しは「Changes that change runtime behavior」「Invalid reasons (automatically Changes Requested)」。Review checklist は 4 項目で、省く根拠の証拠は含まない |
| 長い受け入れ確認の条件 | `.claude/skills/kaji-issue-design/SKILL.md` Step 2「Long-running acceptance」 | (a) の計算式と R の式がここにある。当たる条件と (b) は、レビュー skill の 224〜225 行と範囲が違う |
| 計算式を設計 skill に置いた決定 | #745 の Issue 本文にある設計書 | 「数値の決まりの置き場所: `kaji-issue-design` に残す」 |
| 種類別の案内 | `.claude/skills/_shared/design-by-type/feat.md`、`bug.md`、`refactor.md` | 「Alternatives and why they were rejected (optional but recommended)」「always define at least one reproduction test」「If existing tests are enough, none is needed (write the evidence)」 |
| 必須の指摘の定義 | `.claude/skills/_shared/review-proportionality.md` § 2 | 「The weight or result of a review viewpoint shows where to look closely; it does not make a finding `Must Fix`」「Send-backs a skill states directly (…) stay as is」 |
| skill の書き方 | `docs/dev/skill-authoring.md` § Progressive disclosure and lazy loading | 「Do not copy rule text under a skill」「Leave how to read to the agent」「Externalization must not remove responsibilities such as gates, evidence, verdicts, and stop criteria」 |
| この skill を指す文書 | `docs/dev/development_workflow.md` / `.ja.md` 152〜159 行 | 重要判断の行だけが「Key decision audit」を指す |
| #778 の動作を守るテスト | `tests/test_skill_design_contract.py` | 「Order of the Gate Check decision」の 3 項目を番号で読む。項目の数と順序を保てば、そのまま使える |
| 整理の数え方 | #710 の Issue 本文「段階 4」 | 「動作を決める条件と証跡は残す」 |
| 方針の最終確認 | [#779 のコメント](https://github.com/apokamo/kaji/issues/779#issuecomment-8082994971) | 「設計への申し送り」1〜4 |

# [設計] 着手前の指摘に対応する skill から、共通の規約との食い違いと写しをなくす

Issue: #804

## 概要

`kaji-issue-fix-ready` の手順を、共通の規約と先に直した skill に合わせ、規約の写しと不要な説明をなくす。
①〜③ のほかは、修正の担当が行うことと、`PASS`・`ABORT` を返す条件を変えない。

以下、`fix-ready` は `.claude/skills/kaji-issue-fix-ready/SKILL.md`、`review-ready` は `kaji-issue-review-ready/SKILL.md` を指す。`_shared/` のファイルは、ファイル名だけで書く。
行番号は `d56f09da` のもの。`fix-ready` は、Issue が基準にした `72ca3b71` と同じ内容である。

## 背景・目的

### 現状の問題

①〜⑧ は Issue の表のとおりで、`d56f09da` にもすべて残っている。#802 の後は、ラベルの不備と、人の決定の記載や出典の不足が差し戻しの理由になるのに、修正の担当の手順にはその直し方がない（②③）。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: 本文を引数で渡すコマンド | 1 | 0 |
| M2（②）: ラベルを直すコマンド | 0 | 1 以上 |
| M3（③）: 人の決定の扱いの正本への参照 | 0 | 1 以上 |
| M4（④）: `ABORT` のときに再開の条件を書く指示 | 0 | 1 以上 |
| M5（⑤）: 決まりの写し | 5 | 0 |
| M6（⑥）: 判定の印の仕組みの説明 | 1 | 0 |
| M7（⑦）: 不要な節と説明 | 5 | 0 |
| M8（⑧）: 規約の例にある `prompt.py` の説明（英語版 / 日本語版） | 1 / 1 | 0 / 0 |
| M9（⑧）: 規約にある `fix-ready` の呼び出し（英語版 / 日本語版） | 0 / 0 | 1 / 1 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `d56f09da` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-issue-fix-ready/SKILL.md
A="docs/dev/skill-authoring.md docs/dev/skill-authoring.ja.md"
grep -c -- '--body "\[' $F                                  # M1: 1
grep -c -- '--remove-label' $F                              # M2: 0
grep -c 'critical-decision-checklist' $F                    # M3: 0
grep -cE 'conditions? (to resume|for resuming)' $F          # M4: 0
grep -cE 'do not read earlier reports|Write the versions as the text|do not rebut outside those|Do not add the common steps|Read headings by the reading rules' $F  # M5: 5
grep -c 'resolve-verdict --step' $F                         # M6: 1
grep -cE '^## (When to use|Arguments)|^### (Resolution rule|Step 5: Completion report)|prompt\.py' $F  # M7: 5
grep -c 'prompt\.py' $A                                     # M8: 1 / 1
grep -c -- '--for fix-ready' $A                             # M9: 0 / 0
wc -lc $F                                                   # 参考: 180 行 8,562 バイト
# 関連するテスト: 338 passed、1 skipped
source .venv/bin/activate && pytest -q tests/test_skill_ready_contract.py tests/test_skill_fix_contract.py \
  tests/test_skill_rebuttal.py tests/test_skill_read_verdicts_contract.py tests/test_skill_verdict_marker_producers.py \
  tests/test_skill_language.py tests/test_skill_kaji_prefix.py tests/test_skill_placeholders.py \
  tests/test_skill_tmp_paths.py tests/test_skill_harness_adaptation.py
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値、verdict marker、`kaji` の CLI、workflow YAML）。処置表の列も変えない。

### 入力

kaji が渡す値（`issue_id`、`issue_ref`）と、手で実行するときの引数（`issue_id`）は今と同じ。

### 出力

- Issue の本文に加えて、同意した指摘がラベルについてのものなら `type:` ラベルを直す（②）
- Issue コメントの処置表の頭に、本文とラベルの変更前後を分けて書く
- stdout の「Readiness findings handled」の表がなくなる。内容は Issue コメントにあり、読む処理はない

### 使用例

`/kaji-issue-fix-ready 804`、または `dev.yaml`・`docs.yaml`・`dev-small.yaml` の `fix-ready`。起動方法は変わらない。

## 制約・前提条件

- 次は変えない: 入力の取り方（最新の 1 件だけを使う）と、終了コードが 0 以外のときの扱い、処置表の列、報告の見出し「Response to the readiness findings」、Step 1〜4 の番号、「Verdict output」、stdout の verdict
- `review-ready`、`rebuttal.md`、`critical-decision-checklist.md` は変えない（Issue の「対象スコープ」）
- skill は配布物なので英語で書き、kaji 固有の事例や Issue 番号を足さない。`docs/dev/labels.md` は配布されないので、skill から参照しない
- ①〜⑧ に当たらない記述は言い換えない

`fix-ready` の節を名前や anchor で指している文書・skill・テストは、`d56f09da` にはない（`grep` で確認）。`kaji-review-cycle` が指す `skill-authoring.md#input-section` は、見出しを変えないので切れない。

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-issue-fix-ready/SKILL.md` | ①〜⑦ |
| `docs/dev/skill-authoring.md`、`.ja.md` | ⑧ |
| `tests/test_skill_ready_contract.py`、`tests/test_skill_fix_contract.py`、`tests/test_skill_tmp_paths.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                    変更後
前文                                      前文（worktree が要らないことと、見出しの読み方の参照を 1 行ずつ足す）
When to use、Arguments、Resolution rule   Input（review-ready と同じ形。⑦）
Common rules                              同じ 2 行に critical-decision-checklist.md を足す（③④）
Step 1  本文と指摘の取得                  残件表がないときの扱いを足し（④）、最後の段落を 1 文にする（⑤）
Step 2  処置の決定                        出典を求められたときの節を足し（③）、一覧は案内だけにする（⑤）
Step 3  本文の修正                        本文とラベルの修正（①②⑤）
Step 4  コメントの投稿                    印の説明を短くする（⑥）。雛形の Versions の行を直す（②）
Step 5  Completion report                 なし（⑦）
Verdict output、Choosing the status       ABORT の条件と書くことをまとめる（④）
```

### 2. ① 本文の渡し方

`kaji-i-doc-final-check` の「On PASS」と同じ形にする。`[skill_tmp_dir]` を `skill-tmp-resolve.md` で 1 回だけ決め、決められなければ本文を編集せずに `ABORT` を返す。

```bash
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"
# Change only the places that match the `Agree` rows
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

本文を変える `Agree` の行がなければ、この手順は行わない。

### 3. ② ラベルの直し方

Step 3 の見出しを「Fix the Issue body and labels」とし、次を足す。

- 同意した指摘が `type:` ラベルについてのものなら、Readiness criteria の「Type fits」を満たす 1 つだけにする。ほかのラベルには触れない
- 付けるものと外すものを、本文とは別のコマンドで指定する。2 つあるうちの 1 つが合っているときは、合わないほうを外すだけでよい

```bash
kaji issue edit [issue_id] --commit --add-label "type:<fits>" --remove-label "type:<does not fit>"
```

- 合うラベルにすると、いま動いている workflow では扱えなくなる場合は、`review-ready` の「Stop conditions」（workflow の選び直し）に当たる。ラベルを変えずに `ABORT` を返す。これは、人の判断が要る指摘を `ABORT` にする今の条件の当てはめである

処置表の頭の「Versions」は、`rebuttal.md` § 1.1 のとおり、次の 2 つに分けて書く。列は変えない。

- 本文: 変えた行ごとに、変更前の文 → 変更後の文。編集していなければ「no change」
- ラベル: 変更前 → 変更後。変えていなければ「no change」

今の雛形は「本文を編集しなければ no change」なので、ラベルだけを変えたときに、変更なしと読める。

### 4. ③ 人の決定の記載や出典を求められたとき

Step 2 に、「When a finding asks for a human decision or its source」という節を足す。

| 状況 | すること |
|---|---|
| 決定の内容か出典が、本文にない | まず、本文・人のコメント・既存の契約から探す。起票時の対話の記録など、ほかに確かめられる記録があれば使ってよいが、毎回探すことは求めない。見つかれば、足りないもの（決定の内容、出典、または両方）を本文に書く。書き方は `critical-decision-checklist.md` の「Provenance record format」に従う |
| 人の決定が見つからない | 人の決定とは書かない。後から変えられる判断なら、AI の仮定として、根拠と、後の工程での確認先を書く。変えにくい判断、どちらか判断できない場合、正本どうしが矛盾し人が優先順位を決めていない場合は `ABORT` |

- 本文に人の決定と書かれていて、出典をたどれないときは、2 行目で扱う。方針は変えず、人の決定と書かれていたことと、出典が見つからなかったことを、仮定の根拠に書く
- レビュー役が開けない記録を出典にするときは、決定の確認に要る部分だけを本文に引く。秘密の情報や、関係のない発言は載せない
- 探す先を読めなかったときは、「見つからない」とは扱わない。1 回だけ実行し直し、それでも読めなければ `ABORT` を返す（`review-ready` の Step 1 と同じ）
- 人のコメントかどうかの見分け方は、`review-ready` の Step 1 に従う。AI が書いた要約を出典にしないことは `critical-decision-checklist.md` にあるので、写さない

コメントは、この節に当たる指摘があるときだけ取得する。前の報告にある、閉じた指摘を拾わないためである（`rebuttal.md` § 1.2）。取得したコメントは決定を探すためだけに使う、と書き添える。`url` を出し、本文に書く参照に使えるようにする。

```bash
kaji issue view [issue_id] --json comments \
  --jq '.comments[] | {author: (.author.login? // .author), url: .url, body: .body}'
```

### 5. ④ `ABORT` の条件と書くこと

「Choosing the status」の表に、`ABORT` を返す場合をまとめる。各 Step には、その場で止まるために要る 1 文だけを残す。

| `ABORT` の条件 | 今の場所 |
|---|---|
| 入力の残件表を取得できない。Step 1 の終了コードが 0 以外のときと、0 でも、そのコメントから残件表の行を取り出せないとき | 前者は Step 1 の表。後者は明記がない |
| 指摘が人の判断を要する（未決の、変えにくい判断を含む）。③ の `ABORT` もここに入る | Step 2 |
| Issue 自体が不適切で直せない | status の表 |
| `[skill_tmp_dir]` を決められない | なし。① で使う共通の手順が、止まることを求めている |

- 人の判断が要るときは、`critical-decision-checklist.md` の「Choosing the verdict」のとおり、`suggestion` に、決める項目・選択肢と出典・再開の条件を書く
- 終了コード 0 は、最新の判定が `RETRY` のコメントを取得できたことだけを示す。`read-verdicts` は 1 行目の印しか調べないので、残件表のないコメントでも 0 を返す。そこで、Step 1 の表の終了コード 0 の行を、次の 2 つに分ける
  - 残件表に行がある: それを入力にして Step 2 へ進む
  - 残件表がない、または行がない: `ABORT`。指摘の本文から表を作らず、前の報告も探さない。処置するものが 0 件だったとして `PASS` にもしない。コメントの `created_at` を示し、`/kaji-issue-review-ready [issue_id]` の再実行を案内する
- Step 1 の表の、終了コード 4、5、そのほかの行と案内は残す。Step 1 で止まるときに、本文の修正もコメントの投稿もしないことも残す
- `PASS` の条件「The fix is done」は変えない

### 6. ⑤ 決まりの写し

| 今の行 | 判断 | 変更後 |
|---|---|---|
| 72〜73: 入力は最新の 1 件の残件表だけ | 括弧の中は写し | 「The input is only the Remaining items of that comment（§ 1.2）」の 1 文にする |
| 77: 1 行ずつ決める | 残す | 同じ |
| 79: 表の形、版、子 ID | 後半（版の書き方）は写し | § 1.1 / § 1.2 の案内だけにする。書き方は雛形にもある |
| 80: 本文とラベルが満たすもの | 案内。残す | 同じ |
| 81: 反論の条件 | 括弧の中は写し | 「Rebut only when § 2 allows it」 |
| 82: 反論の行に書くこと | 案内。残す | § 3。根拠・代わりの案・残る危険は、雛形にもある |
| 83〜84: 足す一次情報の種類、言い換え | Readiness criteria と重なる | 消す。満たすべきものは 80 行目の参照先が決める |
| 85: 人の判断が要る指摘は `ABORT` | 残す | 同じ |
| 96: 本文の構成を保つ | 写しではない | 残す |
| 97〜98: `Agree` の行だけを直す。すべて反論なら編集しない | 残す | 対象をラベルにも広げる（「neither the body nor the labels」） |
| 99: 推測で書かない | 残す | 一次情報に限らず、本文に書く事実すべてに掛かる文にする |
| 100〜102: 完了条件に書くもの | リンクの前は写し | `workflow_completion_criteria.md` の「What to write in the completion criteria」に従う、という 1 文にする |
| 104〜108: 完了後の確認項目との分け方 | 案内。残す | 小見出しをなくして一覧の 1 項目にする。文言とチェックの状態を変えず、両方に残さないことは、参照先にないので残す |
| 110: 見出しの読み方 | `output-language.md` の写し | 前文で § 3 を指す（`review-ready` と同じ） |

### 7. ⑥⑦ 判定の印と、不要な説明

| 今の行 | 変更後 |
|---|---|
| 116 判定の印 | `kaji-issue-fix-design` の Step 5 と同じ形の文にする。どの判定でも必ず付けること、`<STATUS>` は返す判定（`PASS` / `ABORT`）と同じにすること、投稿の前に判定を決めることを残し、CLI の仕組みの説明を消す |
| 13〜22 使う場面の表と工程の位置 | 消す。工程の並びは workflow YAML と `docs/dev/development_workflow` にあり、合格した Issue で起動したときは終了コード 4 で止まる。worktree が要らないことだけ前文に残す |
| 24〜35 引数と決め方 | `## Input` にする。文は `review-ready` と同じ: "In a workflow, use the context variables `issue_id` and `issue_ref`. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`, and `issue_ref` is `#<issue_id>`." |
| 140〜156 完了報告 | Step 5 を消す。次の手順の案内は Issue コメントにある |

### 8. ⑧ 規約（skill-authoring の日英）

- **「Input section」の例**: 変数の表と 3 つの小見出しを、上の `## Input` の 2 文に置き換える。例の前後にある、「`## Arguments` の代わりに `## Input` を使い、両方の入力を書く」と「Priority」（渡された変数を優先する）は残す。日本語版の例は、同じ内容を日本語で書く
- 新しい義務（使う変数だけを書く、など）は足さない。足すと、表を持つほかの skill が規約違反になり、Issue の対象外の整理が要るためである
- **「Getting review results in fix skills」**: 3 つの skill の説明にし、コードブロックに `kaji issue read-verdicts [issue_id] --for fix-ready` を足す。終了コードが 0 以外なら `ABORT` という説明は、`fix-ready` にもそのまま当てはまる

### 9. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| 53〜55 行目の、見出しで探さないという説明と、61 行目の、古い `RETRY` に戻らないという説明 | ④〜⑧ の範囲にない。入力の取り違えを防ぐ説明でもある |
| `skill-authoring` の「Using GitHub Issues」の例が、`kaji issue edit <issue_id> --body "..."` になっている（日英） | ① と同じ危険があるが、表にない。直すなら別の Issue で扱う |
| `kaji-issue-review-design`、`kaji-issue-review-code`、`kaji-issue-implement` の入力の節にある変数の表 | Issue の対象外（ほかの skill の入力の節） |
| `kaji-i-doc-*` の 4 つの skill にある、判定の印の仕組みの説明 | Issue の対象外（docs の skill の整理） |

### 10. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. skill、文書、既存のテスト、CHANGELOG を直す
4. M1〜M9 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 着手前レビューとその修正の skill を見直す | #802 の後に、修正の skill を分けて扱う | 見直しと起票は人の決定（保守者の指示、2026-12-27。Issue 本文「重要判断」1）。分け方は AI の仮定（同）。#802 は `72ca3b71` で反映済み | なし |
| 修正の工程を残す | レビュー役が自分で直す形にしない | AI の仮定（同 2。後から変えられる）。完了後の実案件で確かめる | なし |
| 食い違いをどちらに合わせるか | 共通の規約と、先に直した skill | 方針は #760・#787・#789 と同じ。各項目の選び方は AI の仮定（同 3）。review-design で確かめる | 「方針」2〜4 |
| 規約の例を一緒に直す | 例だけを直し、義務を足さない | AI の仮定（同 4）。review-design で確かめる | 「方針」8 |
| 合うラベルが、動いている workflow で扱えないとき | ラベルを変えずに `ABORT` | 方針確認のコメントの申し送り 1（`#issuecomment-8111777968`）が、#802 の停止の条件を参照するとしている。当てはめ方は AI の仮定。review-design で確かめる | 「方針」3 |
| 一時ファイルの場所を決められないとき | `ABORT` | 既存の契約: `skill-tmp-resolve.md` の「Stop on failure」と、合わせる先の `kaji-issue-design` Step 2.5。Issue は、① に合わせるための手順を加えるとしている | 「方針」2・5 |
| コメントは取得できたが、残件表の行がないとき | `ABORT` | Issue の完了条件「入力は、最新の着手前レビューの `RETRY` の残件表だけにする。取得できなければ `ABORT` にする」。新しい条件ではなく、今の手順に書かれていない場合を明記するもの。再レビューを案内することは AI の仮定で、終了コード 5 の案内に合わせた。verify-design で確かめる | 「方針」5 |
| 出典を探す先を読めないとき | 「見つからない」とは扱わず、1 回の再実行の後に `ABORT` | 同じ申し送り 2（取得できなかったことを、書き直す理由にしない）。再実行の回数は AI の仮定で、`review-ready` の Step 1 に合わせた。review-design で確かめる | 「方針」4 |
| コメントを、出典の指摘があるときだけ取得する | Step 1 では取得しない | AI の仮定。根拠: `rebuttal.md` § 1.2 は、前の報告を読まないことを求める。review-design で確かめる | 「方針」4 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」9 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）と、文書の文章の変更。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- 処置表の列、入力にする印の step、本文の変更前後の記録（`test_skill_rebuttal.py`）
- `read-verdicts` の呼び出し（`test_skill_read_verdicts_contract.py`）と判定の印（`test_skill_verdict_marker_producers.py`）
- Readiness criteria への参照（`test_skill_ready_contract.py`）、一時ファイルの引用と固定パスの禁止（`test_skill_tmp_paths.py`）

守られていないのは、終了コードごとの `ABORT`、残件表がないときの `ABORT`、人の判断が要る指摘の `ABORT`、反論した行を変更しないこと、項目を移すときに文言を変えないことである。これを先に足す。

### Small テスト

`test_skill_tmp_paths.py` の `_TMP_USERS` に `fix-ready` を加え、共通の手順を参照し `[skill_tmp_dir]/` を使うことを確かめる。変更前に失敗する。

### Medium テスト

`test_skill_ready_contract.py` に置く。文章の完全一致ではなく、節の中の要点の語とコマンドの形で確かめる。「維持」は変更の前後とも通る（bridging test に当たる）。「整理」は変更前に失敗する。

| 種類 | 確かめること |
|---|---|
| 維持 | Step 1 の表で、Step 2 へ進む行は終了コード 0 のものだけで、4、5、そのほかは `ABORT` になる |
| 維持 | 1 行ずつ決め、反論は `rebuttal.md` § 2・§ 3 を指し、人の判断が要る指摘は `ABORT` にする |
| 維持 | `Agree` の行だけを直し、すべて反論なら編集しない。項目を移すときは、文言とチェックの状態を変えない |
| 整理 | Step 1 で、終了コード 0 でも残件表の行がなければ `ABORT` になり、前の報告を探さず、0 件として `PASS` にもしない。Step 2 へ進むのは、残件表に行があるときだけである |
| 整理 | 人の決定の節が、見つかった場合、変えられる判断、変えにくい判断を分け、`critical-decision-checklist.md` の実在する見出しを指す。探す先を読めないことを「見つからない」と扱わない |
| 整理 | ラベルを直すコマンドが `type:` ラベルだけを対象にし、本文を渡さない。すべて反論ならラベルも変えない |
| 整理 | 雛形の Versions に、本文とラベルのそれぞれの変更前後がある |
| 整理 | status の表の `ABORT` が、入力、人の判断、不適切な Issue、一時ファイルの場所の 4 つを挙げ、`suggestion` に書く 3 つ（項目、選択肢と出典、再開の条件）がある |

`test_skill_fix_contract.py` の `test_skill_authoring_shows_the_call_of_the_fix_skills` は、期待値に `fix-ready` を加える。

### Large テスト

`test_skill_tmp_paths.py` の `test_issue_body_commands_use_resolved_dir_with_spaces`（`large_local`）の対象に `fix-ready` を加える。空白を含むパスで本文の取得と編集のブロックを実行し、意図したファイルが渡ることを確かめる。

agent が指示どおり動くかを見る恒久テストは足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 2 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M9 の再計測
- `git diff origin/main...HEAD --name-only` が、「変更スコープ」の表と設計書だけである
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 完了条件の「指示が残っている」の 4 項目について、変更後の skill か、指した先の節にあることを、行を挙げて書く
- 次の事例を変更の前後の文面に当てはめ、結果を実装の報告に書く

| 事例 | 変更前 | 変更後 |
|---|---|---|
| `type:` ラベルが 2 つある、または内容と合わない（#583） | 案内がない | 合う 1 つにし、ラベルの変更前後を書く。本文を変えていなければ、本文は「no change」 |
| 合うラベルでは、動いている workflow が扱えない | 人の判断が要るので `ABORT` | 同じ。根拠にする節が示される |
| 人の決定が、人のコメントにだけある | 案内がない | 決定の内容と、コメントへの参照を本文に書く |
| 決定は本文にあり、出典は起票時の対話の記録で確かめられる（#438） | 案内がない | 確認に要る部分だけを引き、出典を本文に書く |
| 人の決定と書かれているが、出典が見つからず、後から変えられる | 案内がない | 方針を変えずに AI の仮定へ書き直し、経緯と確認先を書く |
| 同じく、変えにくい、またはどちらか分からない | `ABORT` | 同じ。人が決める項目を `suggestion` に示す |
| コメントを取得できない | 案内がない | 1 回だけ実行し直し、だめなら `ABORT` |
| 完了条件が、完了後の確認項目の側にある | 文言とチェックの状態を変えずに移す | 同じ |
| 本文にバッククォートと `$` がある | shell が展開しうる | ファイルで渡すので変わらない |
| すべての行が反論 | 本文を編集せず `PASS` | 本文もラベルも変えず `PASS` |
| 最新の着手前レビューが `RETRY` でない | `ABORT` | 同じ |
| 最新は `RETRY` だが、コメントに残件表がない、または表に行がない（終了コードは 0） | 案内がない | 本文もラベルも変えずに `ABORT`。再レビューを案内する |

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `docs/dev/skill-authoring.md`、`.ja.md` | あり | ⑧ |
| `CHANGELOG.md` | あり | 配布する skill の動作が変わる（①〜③）。壊れる契約はないので `### Changed` に書く |
| `docs/dev/workflow_completion_criteria`、`development_workflow`、`docs_maintenance_workflow`、`workflow_overview`、`workflow_guide`、`shared_skill_rules` | なし | `fix-ready` の役割・工程の並び・入力の読み方だけを書いており、そのまま正しい |
| `docs/adr/`、`docs/ARCHITECTURE`、`docs/reference/`、`docs/cli-guides/`、`AGENTS.md` | なし | 技術の選択、構成、CLI、開発の手順は変わらない |

新しい恒久文書は作らない。

## 参照情報（Primary Sources）

| 情報源 | パス / URL | 根拠 |
|---|---|---|
| Issue と方針確認 | `#804`、https://github.com/apokamo/kaji/issues/804#issuecomment-8111777968 | ①〜⑧ と「残すもの」、ラベルだけを直したときの書き方、仮定に書き直すときに残すこと |
| 対象の skill | `.claude/skills/kaji-issue-fix-ready/SKILL.md` | 92 行目が `--body "[updated-body]"`。Step 2・3 に、ラベルと人の決定の出典の手順がない |
| 差し戻しの基準 | `.claude/skills/kaji-issue-review-ready/SKILL.md` § Readiness criteria、§ Stop conditions、Step 1 | 「There is exactly one `type:` label, and the procedures of that type can meet the request」「Each human decision is in the body, and its source can be followed」「The workflow must be chosen again」、取得に失敗したら「run the command once more; if it fails again, `ABORT`」 |
| 人の決定の扱い | `.claude/skills/_shared/critical-decision-checklist.md` § Three categories、§ Handling the source of truth、§ Provenance record format、§ Choosing the verdict | 変えられる判断は、根拠と確認先を記録した AI の仮定にできる。`ABORT` の `suggestion` は「the items to decide, the competing options and sources, and the conditions for resuming」を挙げる |
| 処置表 | `.claude/skills/_shared/rebuttal.md` § 1.1〜§ 3 | Issue の版は「the text before the change and the text after the change, and the labels that were changed」。修正側は最新の `RETRY` の残件表だけを読む |
| 一時ファイル | `.claude/skills/_shared/skill-tmp-resolve.md` | 1 回だけ決めて使い回す。失敗したら、後のコマンドに進まずに止まる |
| 先に直した skill | `.claude/skills/kaji-issue-fix-design/SKILL.md` Step 2・5、`kaji-issue-design/SKILL.md` Step 2.5、`kaji-i-doc-final-check/SKILL.md`「On PASS」 | 出典の表、判定の印の文、本文の取得と編集のブロックの形 |
| #789 の設計 | `draft/design/issue-789-refactor-skills-2-skill.md` | 同じ整理の先例。1 行ずつの分け方と、事例の当てはめ |
| 入力の取得 | `kaji_harness/verdict_history.py` の `_latest_candidate`（247〜263 行）、`tests/test_verdict_history.py:411-414` | 調べるのは 1 行目の印だけ。テストは、残件表のない本文を正常な入力として返すことを確かめている |
| 完了条件の決まり | `docs/dev/workflow_completion_criteria.md` § What to write in the completion criteria、§ Separating in-workflow completion criteria from post-workflow checks | 100〜108 行目の写しの正本。項目を移すときに文言を変えないことは、ここにない |
| skill の規約 | `docs/dev/skill-authoring.md` § Input section、§ Getting review results in fix skills | 例に `step_id` と `prompt.py` の説明がある。後者は `fix-code` と `fix-design` だけを挙げている |
| ラベルのコマンド | https://cli.github.com/manual/gh_issue_edit 、`docs/cli-guides/github-mode.md` § 2 | `--add-label`、`--remove-label`、`--body-file`。「an edit without a body, work as in `gh issue edit`」 |
| 実例 | #583（fix-ready のコメント、2026-12-03）、#438（対応報告、2026-09-30） | `type:docs` → `type:chore` の付け替え。起票時の対話の記録から出典を補った例 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの分類と、恒久テストを足す条件 |

# [設計] PR の最初のレビューの skill から、同じ内容の繰り返しと不要な説明をなくす

Issue: #813

## 概要

`kaji-review` から、読むものの一覧の重複、観点ごとの採点の表、ほぼ同じ 2 つの投稿の雛形、判断に使わない説明、共通の決まりの写しをなくす。
レビューの担当が確かめることと、`PASS`・`RETRY`・`ABORT` を返す条件は変えない。

以下、「この skill」は `.claude/skills/kaji-review/SKILL.md`、`pr-verify` は `kaji-pr-verify/SKILL.md`、`review-code` は `kaji-issue-review-code/SKILL.md` を指す。`_shared/` のファイルは、ファイル名だけで書く。
行番号は、#812 の変更が入った `2637450f`（作業の開始時点）のもの。

## 背景・目的

### 現状の問題

①〜⑤ は Issue の表のとおりで、`2637450f` にもすべて残っている。#812 は判定を直しただけで、整理はしていない。#812 で次の 2 つが増えたので、これも整理の対象にする。

- ①: 「Required sources」の表に、Step 2 と Step 4 で読むものも加わった。どちらも、取得に失敗したら `ABORT` にすることが、その Step に書かれている
- ③: 「Tests and gate」の同じ雛形が、`ABORT` の投稿にも入り、3 か所になった

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: 読むものを並べた節と小見出し | 8 | 0（Step 3 の 1 か所になる） |
| M2（②）: 観点ごとの採点の行 | 10 | 0 |
| M3（③）: `kaji pr review` の投稿の雛形 | 2 | 1 |
| M4（③）: テストと gate の表の雛形 | 3 | 1 |
| M5（④）: 使う場面、変数の表、決め方、完了報告の節 | 7 | 0 |
| M6（⑤）: 避ける語の一覧の写し | 1 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `2637450f` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-review/SKILL.md
grep -cE '^## Required sources|^#### 3[a-e]\. |^### Primary sources consulted' $F                       # M1: 8
grep -cE '^\| (Design document consistency|Code quality|Test evidence|Docs updates|Scope mixing) ' $F    # M2: 10
grep -c '^kaji pr review \[pr_id\]' $F                                                                   # M3: 2
grep -cF '| Command | Exit code | Result |' $F                                                           # M4: 3
grep -cE '^## (When to use|Initial code review complete)|^### (Via the harness|Manual run|Resolution rules|Step 7)|^\*\*Position in the workflow' $F  # M5: 7
grep -cF 'Clos(e[sd]' $F                                                                                 # M6: 1
wc -lc $F                                                                                                # 参考: 467 行、20,176 バイト
# 関連するテスト: 775 passed
source .venv/bin/activate && pytest -q tests/test_skill_*.py tests/test_project_procedures.py tests/test_codex_skill_discovery.py -m "small or medium"
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値と条件、`kaji` の CLI、workflow YAML、PR のコメントの印、残件表の列）。

### 入力

kaji が渡す値と、手で実行するときの引数（`issue_id`）は今と同じ。

### 出力

- PR に付ける結果
  - 「Primary sources consulted」「Aspect evaluation」「Next step」の欄がなくなる
  - 「What was compared」（何と何を照合したか）の欄が加わる。合格のときも必ず書く
  - 判定は、チェック欄ではなく、冒頭の 1 行になる
  - 合格のときも「Suggestions (Should Fix)」を書ける。今の Approve の雛形には、この欄がない
- stdout の「Initial code review complete」の表がなくなる。内容は PR のコメントと verdict にあり、読む処理はない

後の工程が読むのは、PR のコメントの印かレビューの state と、残件表だけである（`kaji-pr-fix` Step 1 の 4）。どちらも変わらない。

### 使用例

`/kaji-review 813`、または `dev.yaml`・`docs.yaml`・`dev-small.yaml` の `review`。起動方法は変わらない。

合格のときの投稿の例（一部）:

```markdown
## 最初のコードレビューの結果

- 判定: Approve
- レビューした差分: <M>..<P>（base: main）
- 基準: draft/design/issue-900-example.md

### 照合したもの

- 設計書の「方針」1〜3 と `foo.py` の差分: 一致する。空の入力は `parse()` の冒頭で止まる
- 設計書の「テスト戦略」と `tests/test_foo.py`: Small の 4 観点がすべてある。境界値は手元でも再現した（`python -c "…"` → 終了コード 2）
- `docs/reference/configuration.md`（日英）: 新しい既定値と一致する。差分に、設計書にない変更はない
```

## 制約・前提条件

- 次の判定は #812 で決めたもので、変えない: Step 2（版と差分の起点）、Step 4（テストと gate）、Step 5 の基準の選び方と既存の指摘の扱い、Step 6 の 2 回目の比較、`ABORT` で投稿する条件、「Status selection criteria」の表、「How to resume」
- Step 0 と Step 1 も変えない（Step 0 は #817 で扱う）
- テストが指しているので、Step の番号（0〜6）と、「Common rules」「Existing findings」「Tests and gate」「Status selection criteria」「How to resume」の名前を残す
- `verify-gate.md`・`rebuttal.md`・`review-code`・`pr-verify`・`kaji-pr-fix` は変えない。`review-proportionality.md` は、設計とコードの 6 つの skill に限ると決めているので、この skill からは指さない
- skill は配布物なので英語で書き、kaji 固有の事例や Issue 番号を足さない
- ①〜⑤ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-review/SKILL.md` | ①〜⑤ |
| `tests/test_skill_pr_review.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                       変更後
説明、Important の注意                        目的と、使う範囲の 1 段落（④）
When to use、Input（変数の表、決め方）         Input（④）
Load prerequisite knowledge、Common rules     同じ
Required sources                             なし（①）
Step 0〜2                                    同じ
Step 3    3a〜3e                             読むものと取得のコマンドを 1 か所に（①）
Step 4                                       同じ
Step 5    基準 / 観点 / 既存の指摘             基準と既存の指摘は同じ。観点は短い一覧（②）
Step 6    Approve / Changes Requested / ABORT Approve と Changes Requested の雛形を 1 つにする（③）
          末尾の注記                          2 行と正本への案内（⑤）
Step 7    完了報告                            なし（④）
Verdict output 以降                           同じ。evidence の例の 1 か所だけ直す（②）
```

### 2. ① 読むもの（Step 3）

「Required sources」の節（65〜79 行）と、Step 3 の小見出し（136〜175 行）を、次の 1 つにまとめる。Step 6 の「Primary sources consulted」の表は消す。

~~~markdown
### Step 3: Read the PR, the diff, and the existing findings

Do not decide before you have read all of these and the contract of Step 5. If one of these commands fails (the diff, for example, in
a shallow clone without M), return `ABORT`; do not treat it as "none".

```bash
# The purpose and the scope of the PR
kaji pr view [pr_id]
# The whole diff under review
cd [worktree_dir] && git diff <M> <P>
# The existing findings: inline comments, reviews, conversation
（今の 3c〜3e の 3 つのコマンドを、そのまま並べる）
```

- The root comment ID of a thread is `in_reply_to_id`, or `id` when that is null.
- Follow any policy already settled in the conversation.
~~~

- 基準（設計書か Issue の本文）は、今の必須の一覧に入っていない。Issue の完了条件「差分と、基準と、既存の指摘を読まずに判定しない」に合わせ、冒頭の文に入れる
- 表にあった Step 2 と Step 4 の取得は、失敗したら `ABORT` にすることを、その Step がすでに書いている（128〜130 行、185 行）
- 152〜153 行の「差分が大きければ、主なファイルを個別に見る」は消す。読み方は担当に任せるのが規約で（`skill-authoring.md`）、差分の全体を見ることはコマンドの説明に残る
- Step 5 の「Step 3c to 3e」は「every existing finding of Step 3」に直す

### 3. ② 見る観点と、報告のしかた（Step 5）

今は「`review-code` の観点を引き継ぐ」と書いたうえで 5 項目を並べ、項目ごとに採点させる。この文をなくし、PR のレビューで見ることを、この skill だけで分かる一覧にする。

```markdown
#### What to look at

1. **Contract**: does the diff do everything the contract asks for, as the contract says?
2. **Code**: is it correct, including errors (nothing swallowed), boundary values, and null? Are the names, the separation of
   responsibilities, and the duplication acceptable, and does it follow the conventions of the `develop` procedure?
3. **Tests**: was the verification that the contract defines done, except what the design review approved leaving out? Do the tests
   cover the behavior that the diff adds or changes? When no permanent test was added, does the reason agree with the conventions of
   the `test` procedure?
4. **Documents**: search the documents of the repository for what the diff changes. Is every document that needs an update updated?
   The list in the contract is a forecast: a document that it does not list can need an update, and one that it marks as not affected
   needs none unless the change requires it. Does any document contradict the change? Do the permanent documents that the contract
   decided on exist, and do they stand on their own?
5. **Scope**: is there a change that the contract does not cover?

Report every problem you find, as `Must Fix` (it has to be fixed before the merge: one row of the Remaining items) or `Should Fix`
(it does not send the PR back). Do not grade the points above one by one.
```

引き継ぐ文をなくしても、見る内容が減らないことは、次の対応で確かめた。

| 今の観点 | 変更後 |
|---|---|
| この skill の 1〜5（210〜214 行） | 同じ番号の項目。「設計書」は「contract」と書くので、読み替えの文は要らない |
| `review-code` の共通観点 1（要件を満たすか、勝手な仕様の変更や未実装がないか） | 1 と 5 |
| `review-code` の共通観点 2・3（握りつぶし、境界値、null、規約） | 2 |
| `review-code` の共通観点 4（足した機能のテストが十分か、設計した検証をしたか（設計のレビューで認めたものを除く）、恒久テストを足さない理由が `test` 手順の規約に反しないか） | 3 |
| `review-code` の共通観点 5（更新が要る文書の漏れ、変更との矛盾、設計で決めた恒久文書があり、単独で読めること） | 4。設計書の「影響ドキュメント」は見込みなので、一覧にない文書も調べる。「影響なし」と書かれた文書は、挙がっているだけでは更新の対象にせず、変更のために更新が要るときだけ対象にする |
| `review-code` の種類別の観点 A〜F | この skill の 5 項目には、今もない。約束した動作、設計したテスト、改善指標は基準に書かれるので、1 と 3 で見る。F は 5 と同じ |
| `review-code` だけの確認（実装の担当の証跡と Pre-Handoff Review の記録、完了条件の 1 件ずつの照合） | 足さない。今の 5 項目にも、差し戻しの条件にもない |

- `Must Fix` の括弧の説明は、今の表の「It still applies and must be fixed」と、残件が 1 行でもあれば `RETRY` という条件を言い換えただけで、新しい定義ではない
- 「A missing design document alone is neither ❌ nor a reason to send the PR back」は、❌ がなくなるので「… is not a reason to send the PR back」に直す
- Step の名前は「Review the diff and sort the existing findings」にする
- verdict の evidence の例の「All aspects ✅」は「Compared the diff with the contract」に直す

### 4. ③ 投稿の雛形（Step 6）

「For Approve」と「For Changes Requested」を「#### For Approve and Changes Requested」にまとめる。前に次の 1 文を置く: "Replace `<OPTION>` with `--approve` or `--request-changes`. For Approve, leave out "Findings (Must Fix)" and "Remaining items"."

| 欄 | 内容 |
|---|---|
| 冒頭の 3 行 | `Decision: (Approve / Changes Requested)`、レビューした差分、基準。後の 2 行は今と同じ |
| What was compared | "(what was compared with what, and the result: the parts of the contract, the code, the tests, the documents, your own reproductions. Name the places and the commands, also when nothing was found)" |
| Tests and gate | 今の Changes Requested のもの（失敗したときに、どの行に入れたかも書く） |
| Findings (Must Fix) | 今と同じ。問題と直し方と根拠 |
| Remaining items | 今と同じ 4 列と説明。例の Basis は「root comment ID of an inline comment」と書き、`rebuttal.md` § 1.2 の語に合わせる |
| Suggestions (Should Fix) | 今と同じ。合格のときも書く |

- 判定の行を残すのは、自分の PR では state の代わりに見えない印を使うので、これがないと、読む人に合格か差し戻しかが分からないためである
- 指摘の一覧と残件表は、両方残す。`kaji-pr-fix` が入力にするのは残件表だけで、前者は表に収まらない説明を書く場所である。Issue の「残すもの」も両方を挙げている
- `<OPTION>` を置き換えずに実行すると、shell が `OPTION` というファイルを探して失敗する。誤った判定が投稿されることはない（`pr-verify` と同じ形）
- 「For ABORT」は分けたまま残す。使うコマンドが違い、`kaji-pr-fix` が入力に選ばない形にするためのものである（#812）。中の「Tests and gate」だけは、写しをやめて "(the form of the template above that applies. Write "not run" for a command that did not run)" にする

### 5. ④ 使う場面、入力、完了報告

| 今の記述 | 変更後 |
|---|---|
| 8〜10 行 説明、14〜15 行 Important の注意 | 次の 1 段落: "Performs the **first review** of a PR and posts a formal Approve / Changes Requested. The version it approves is merged without another check. Use it only for the first review: `/kaji-pr-verify` confirms the fixes that `/kaji-pr-fix` made." |
| 17〜26 行 使う場面の表と、工程の位置 | 消す。工程の並びは workflow YAML と `docs/dev/workflow_guide.md` にある |
| 28〜51 行 変数の表、決め方 | `## Input`: "In a workflow, use the context variables; `[design_dir]` is the directory part of `design_path`. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`, `[design_dir]` is the output of `kaji config design-dir`, and Step 1 gets the PR." PR の決め方は Step 1 に、provider の決め方は Step 0 にある。`issue_ref` と `pr_ref` の表示は、完了報告の表をなくすと使わない |
| 408〜424 行 Step 7 | 消す。PR、判定、次の工程は、結果のコメントと stdout の verdict（`suggestion` を含む）にある |

### 6. ⑤ Issue を自動で閉じる語

403〜406 行を、次に置き換える。

```markdown
In every body, refer to a finding as `Finding N`, and never write a closing keyword directly followed by `#N`: the convention of
[shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance) § Auto-close keyword avoidance also
applies to the body of a review.
```

正本は commit と PR の説明を対象にしているので、「レビューの本文にも当てはまる」という文を残す。語の一覧と書き換えの例は、正本にある。

### 7. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| Step 0 | Issue の対象外。#817 で扱う |
| frontmatter の `description` の、fallback の工程として呼ばれるという文 | ④ の節ではなく、skill を選ぶための説明である。`pr-verify` の整理（#811）でも `description` は変えていない |
| Step 1 の PR の決め方、Step 2 の worktree の場所の求め方 | `kaji-pr-fix`・`pr-verify` と同じ文。直すなら同時に扱う |
| `shared_skill_rules`（日英）の「Affected skills」の一覧に、`/kaji-review` がないこと | 表にない食い違い。この skill の側の一文で決まりは伝わるので、害はない。Issue の「対象スコープ」に従い、ここに記録する。直すなら別の Issue で扱う |

### 8. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストに書き換え、失敗することを確かめる
3. この skill を直し、テストを通す。CHANGELOG を書く
4. M1〜M6 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| この skill を整理する | #812 の後に、判定を変えずに整理する | 人の決定。保守者の委任（2026-12-27、[#710 のコメント](https://github.com/apokamo/kaji/issues/710#issuecomment-8112799497)、Issue「重要判断」1 件目） | なし |
| 採点の表をなくす | 見る観点は残し、報告は指摘と、照合したものにする | AI の仮定（Issue「重要判断」2 件目。後から変えられる）。#787 の形に合わせる。review-design と、完了後の実案件 3 件で確かめる | 「方針」3 と、雛形の「What was compared」 |
| `review-code` の観点を引き継ぐ文をなくす | この skill の中に、短い一覧を書く | AI の仮定。根拠: 方針確認の申し送り「PR のレビューで見ることを短い一覧で残す」（#812 のコメント）。review-design が、「方針」3 の対応表で確かめる | 対応表 |
| 投稿の雛形を 1 つにする | 判定で違うのは、選択肢、必須の指摘、残件表だけにする | AI の仮定。根拠: 同じ申し送り「報告の本文は 1 つにし、判定によってコマンドと残件表の有無を変える」。review-code が、消した行との照合で確かめる | 「方針」4 |
| `ABORT` の雛形の「Tests and gate」を、案内にする | 書く内容は変えず、写しだけをなくす | AI の仮定。根拠: #812 で増えた 3 つ目の写しで、項目は同じ。review-design で確かめる | 「方針」4 の最後の項目 |
| 完了報告と「Next step」を消す | verdict の `suggestion` に残す | 完了報告は Issue ④。「Next step」は AI の仮定で、根拠は #811 が `pr-verify` を同じように整理したこと。review-code で確かめる | 「方針」5 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」7 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

「方針」の文案を隔離したコピーに当てて、「ベースライン計測」のテストを実行した。落ちたのは `test_skill_pr_review.py` の 4 件で、どれも下で扱う。残りの 771 件は、そのまま通った。

- 判定の条件、2 回の版の比較、差分の起点、検査を省く条件、既存の指摘の扱い、`ABORT` の投稿、再開のしかた（`test_skill_pr_review.py` のほかのテスト）は、変えずに通る。これが、判定が変わらないことの bridging test になる
- 残件表の列（`test_skill_rebuttal.py`）、必要な手順がないときの停止（`test_project_procedures.py`）、出力言語（`test_skill_language.py`）、PR の決め方（`test_skill_pr_target.py`）も、変えずに通る
- 守られていないのは、最初のレビューだけに使うこと、見つけた問題を分けてすべて報告すること、合格の根拠を書くこと、自動で閉じる語の決まりである。これを足す

### Small テスト

足さない。変えるのは skill の文書だけで、ファイルを読まずに確かめられる処理がない（ファイルの読み取りは Medium になる）。

### Medium テスト

`tests/test_skill_pr_review.py` に置く。文章の完全一致ではなく、節の中の要点の語とコマンドで確かめる。「維持」は変更の前後とも通る。「整理」は変更前に失敗する。

| 種類 | 確かめること | 今のテスト |
|---|---|---|
| 維持 | 最初のレビューだけに使い、修正の確認は `/kaji-pr-verify` で行う（Step 0 より前に書かれている） | 新規 |
| 維持 | レビューの本文にも、`shared_skill_rules.md` の、自動で閉じる語の決まりを使う | 新規 |
| 維持 | 設計書がないことだけでは差し戻さない | `test_the_issue_body_is_the_contract_…` の語の照合を、変更の前後とも通る形に直す |
| 整理 | Step 3 だけに、PR の概要、差分、3 か所の既存の指摘を取るコマンドがある。これらと基準を読む前に判定せず、取得に失敗したら `ABORT` にする | `test_existing_findings_are_read_from_all_three_places` を直す |
| 整理 | 観点の 5 項目（基準、コード、テスト、文書、範囲）があり、問題は `Must Fix` と `Should Fix` に分けてすべて報告する。必須のものは残件表の行になる。テストの項目に、恒久テストを足さない理由と `test` 手順の規約の照合がある。文書の項目に、基準の一覧にない文書の更新漏れと、変更との矛盾があり、「影響なし」の文書は、変更のために要るときだけ更新の対象にしている。採点の表と、`review-code` の観点を引き継ぐ文がない | 新規 |
| 整理 | `kaji pr review` の雛形は 1 つで、`--approve` と `--request-changes` の両方を案内する。判定、残件表の列、根コメントの ID がある。Approve で省くのは、必須の指摘と残件表だけである | `test_the_formal_reviews_keep_their_commands` を直す |
| 整理 | 雛形に、レビューした版、照合したもの、テストと gate の根拠（記録を使ったときと、走らせたとき）がある。照合したものは、指摘がないときも書く。`ABORT` の投稿にも、版と、テストと gate の欄がある | `test_every_post_has_the_versions_and_the_basis_of_the_pass` を直す |
| 整理 | 自動で閉じる語の一覧が、この skill にない | 新規 |

### Large テスト

足さない。`kaji pr review`・`kaji pr comment`・`kaji issue read-verdicts` の処理も呼び出し方も変わらず、Large で確かめる対象がない。
agent が指示どおりレビューするかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 3 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M6 の再計測
- `git diff origin/main...HEAD --name-only` が、「変更スコープ」の表と設計書だけである
- 「制約・前提条件」に挙げた、変えない Step と節に、「方針」で挙げた語の直しのほかに変更行がない
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く。Issue の「残すもの」の列と、「指示が残っている」の 4 項目は、残っている行を挙げる
- `git grep` で、この skill の節の名前や番号を指す文書・skill・テストを調べ、指した先があることを確かめる（設計の時点で、`draft/` のほかに節を指しているのは `tests/test_skill_pr_review.py` だけだった）
- 次の例を変更後の文面に当てはめ、結果を実装の報告に書く

| 例 | 当たる手順 | 結果 |
|---|---|---|
| 問題が 1 つもない | Step 5、雛形の「What was compared」 | `PASS`。何と何を照合したかを、場所やコマンドとともに書く。観点ごとの採点は書かない |
| 任意の改善だけが見つかった | Step 5 | `PASS`。「Suggestions (Should Fix)」に書く |
| 必須の問題が 2 件と、任意の改善が 1 件 | Step 5、雛形 | `RETRY`。残件表は 2 行で、改善は表に入れない |
| 人が残したインラインの指摘が、まだ当てはまる | 「Existing findings」 | `RETRY`。残件表の 1 行に、根コメントの ID を書く |
| 会話の取得に失敗した | Step 3 | `ABORT` |
| 設計書のない PR | Step 5 の基準 | Issue の本文の決定と完了条件で見る。ないことだけでは差し戻さない |
| 設計書の「影響ドキュメント」にない文書が、変更と矛盾している | Step 5 の 4 | 指摘する |
| 新しい機能が、機能の一覧の文書に載っていない。設計書にもその文書は挙がっておらず、今の説明に誤りはない | Step 5 の 4 | 更新漏れとして指摘する |
| 設計書が `AGENTS.md` を「影響なし」と書き、差分でも変わっていない。変更との矛盾もない | Step 5 の 4 | 指摘しない |
| 設計した検証はすべて行い、新しい動作も手元で確かめたが、恒久テストを足さない理由が「実行に時間がかかる」だけである | Step 5 の 3 | `test` 手順の規約に反するので指摘する |
| 環境が原因の失敗と、必須の問題が同時にある | Step 4、「For ABORT」 | `ABORT`。指摘と、走らせたコマンドの表をコメントに残す |
| 手で実行し、`design_path` が渡されない | Input | `kaji config design-dir` の出力から設計書を探す |

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `CHANGELOG.md` | あり | 配布する skill の文面と、PR に付ける結果の形が変わる。壊れる契約はないので `### Changed` に書く |
| `docs/dev/` | なし | `workflow_guide`・`baseline-check`・`shared_skill_rules` は、この skill の役割、基準の選び方、共通の手順を使うことを書いており、そのまま正しい。節の名前は指していない |
| `docs/cli-guides/`、`docs/reference/` | なし | CLI と設定は変わらない |
| `docs/adr/`、`docs/ARCHITECTURE`、`docs/guides/`、`docs/concepts/`、`AGENTS.md` | なし | 技術の選択、構成、規約は変わらない |

新しい恒久文書は要らない。

## 参照情報（Primary Sources）

| 情報源 | パス / URL | 根拠 |
|---|---|---|
| Issue と方針確認 | `#813`、`#812` のコメント「方針の確認（workflow の開始前）」 | ①〜⑤ の「残すもの」。申し送り「PR のレビューで見ることを短い一覧で残す」「報告の本文は 1 つにし、判定によってコマンドと残件表の有無を変える。合格のときも、何を照合したかを具体的に残す」 |
| 人の決定 | [#710 のコメント](https://github.com/apokamo/kaji/issues/710#issuecomment-8112799497)、#710「段階 4」 | 整理を続けて進めること。「動作を決める条件と証跡は残す」 |
| 対象の skill | `.claude/skills/kaji-review/SKILL.md`（`2637450f`） | 「方針」に挙げた行 |
| 変えない判定 | `draft/design/issue-812-feat-skills-pr.md`「status の決め方」「コメント」 | status の条件と、`ABORT` にふつうのコメントを使う理由 |
| 観点を合わせる先 | `.claude/skills/kaji-issue-review-code/SKILL.md`「Common aspects」、`draft/design/issue-787-refactor-skills-kaji-issue-review-code.md` | 共通観点 1〜5。採点の表は、種類別の観点にだけある |
| 雛形を合わせる先 | `.claude/skills/kaji-pr-verify/SKILL.md`「Input」、Step 4、`draft/design/issue-811-refactor-skills-pr-skill.md` | 1 つの雛形と `<OPTION>`、短い `## Input` |
| 残件表とインラインの ID | `.claude/skills/_shared/rebuttal.md` § 1.2 | 4 つの列。「the Basis of a row tied to an inline comment contains that comment ID (the root comment ID of the thread)」 |
| 結果を読む側 | `.claude/skills/kaji-pr-fix/SKILL.md` Step 1 の 4、`kaji_harness/commands/pr.py` の `_github_pr_review` | 入力は、印のコメントか state と、残件表。自分の PR では、本文の前に見えない印だけが付く |
| テストと gate | `.claude/skills/_shared/verify-gate.md` | 走らせ方、合格の条件、振り分け。この skill には写さない |
| 必須の指摘の定義の範囲 | `.claude/skills/_shared/review-proportionality.md` § 1、`docs/dev/skill-authoring.md` § Writing review skills | 「It applies only to the six design and code review, fix, and verify skills」 |
| 自動で閉じる語 | `docs/dev/shared_skill_rules.md` § Auto-close keyword avoidance、[GitHub Docs](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword) | 「Required for the **commit body** and the **PR description**」。レビューの本文は、対象として挙げられていない |
| skill の規約 | `docs/dev/skill-authoring.md` § Progressive disclosure and lazy loading、§ Input section | 「Do not copy rule text under a skill」「Leave how to read to the agent」、`## Input` の例 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの分類と、恒久テストを足す条件 |

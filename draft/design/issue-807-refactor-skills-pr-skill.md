# [設計] PR の指摘に対応する skill から、実際のレビューや共通の規約との食い違いと写しをなくす

Issue: #807

## 概要

`kaji-pr-fix` の手順を、実際に届くレビューと、先に直した `kaji-issue-fix-code` に合わせ、規約の写しと不要な説明をなくす。
①〜③ のほかは、修正の担当が行うことと、`PASS`・`ABORT` を返す条件を変えない。

以下、`pr-fix` は `.claude/skills/kaji-pr-fix/SKILL.md`、`fix-code` は `kaji-issue-fix-code/SKILL.md`、`pr-verify` は `kaji-pr-verify/SKILL.md` を指す。`_shared/` のファイルは、ファイル名だけで書く。
行番号は `31e37146` のもの。`pr-fix` は、Issue が基準にした `d56f09da` と同じ内容である。

## 背景・目的

### 現状の問題

①〜⑧ は Issue の表のとおりで、`31e37146` にもすべて残っている。中心は ① で、書かれたとおりに進めると、標準の流れ（`review-poll` の差し戻し）で必ず `ABORT` になる。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: Codex のレビューを選ぶ手順 | 0 | 1 以上 |
| M2（②）: 作業ツリーの全変更を commit に入れるコマンド | 1 | 0 |
| M3（②③）: 始める前の変更・合格の条件・commit の共通の手順への参照 | 0 | 1 以上 |
| M4（②③）: その手順の文を持つファイル | 1（`fix-code`） | 1（共通のファイル） |
| M5（④）: レビューを選んで止める script | 1 | 0 |
| M6（⑥）: 返信先を説明する箇所 | 5 | 1 |
| M7（⑦）: 不要な節と説明 | 8 | 0 |
| M8（⑧）: 手順の写しにある `make check`（英語版 / 日本語版） | 2 / 2 | 0 / 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `31e37146` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-pr-fix/SKILL.md
grep -c '199175422' $F                                    # M1: 0
grep -c 'git add \.' $F                                   # M2: 1
grep -c '_shared/fix-commit.md' $F                        # M3: 0
grep -rl -- '--literal-pathspecs' .claude/skills | wc -l  # M4: 1
grep -c 'rebuttal: pr-fix-external-review' $F             # M5: 1
grep -cE 'eply targets? (in|of|are)|as the reply targets' $F  # M6: 5
grep -cE '^## (When to use|Arguments)|^### (Context variables|Resolution rules|Step 6)|prompt\.py|runner\.py|kaji_harness' $F  # M7: 8
sed -n '/^#### Addressing PR review findings/,/^#### General/p' docs/guides/git-commit-flow.md | grep -c 'make check'        # M8: 2
sed -n '/^#### PR レビュー指摘対応/,/^#### Git 一般論/p' docs/guides/git-commit-flow.ja.md | grep -c 'make check'            # M8: 2
```

## インターフェース

公開インターフェースは変えない（verdict の値、`kaji` の CLI、workflow YAML、PR のコメントの印）。処置表の列も変えない。

### 入力

- kaji が渡す値と、手で実行するときの引数（`issue_id`）は今と同じ
- 新しく読むもの: 今の実行の `run.log`。場所は、渡されている `verdict_path` から決まる（`<run_dir>/steps/<step_id>/attempt-NNN/verdict.yaml` に対して `<run_dir>/run.log`）。`run.log` は、プログラムが読む正本として `docs/ARCHITECTURE.md` に書かれている JSONL である

### 出力

- PR のスレッド返信、まとめのコメント（処置表）、修正の commit と push は今と同じ
- 処置表の頭の「Input」の行に、差し戻し元と、レビューの対象の版を書き足す。完了後の確認で、入力の取り違えを照合できるようにするため
- stdout の「PR review response complete」の表がなくなる。内容は PR のコメントにあり、読む処理はない

### 使用例

`/kaji-pr-fix 807`、または `dev.yaml`・`docs.yaml`・`dev-small.yaml` の `pr-fix`。起動方法は変わらない。

## 制約・前提条件

- 次は変えない: Step 0、Step の番号（0〜5）、Step 5.2 の見出し「Response to review findings」、「Input mapping」、処置表の列、stdout の verdict
- `fix-code` の動作と、`pr-verify`・`kaji-review` の判定の条件は変えない
- workflow YAML に `resume` を足さない（公開インターフェース）。そのため `previous_verdict` は使えない
- skill は配布物なので英語で書き、kaji 固有の事例や Issue 番号を足さない
- ①〜⑧ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-pr-fix/SKILL.md` | ①〜⑦ |
| `.claude/skills/_shared/fix-commit.md`（新規） | ②③ の手順の置き場所 |
| `.claude/skills/kaji-issue-fix-code/SKILL.md` | Step 3・4 から、移した文を参照に替える |
| `.claude/skills/_shared/rebuttal.md` § 1.2 の `kaji-pr-fix` の行 | ① |
| `.claude/skills/kaji-pr-verify/SKILL.md` Step 1 の括弧書き | ① |
| `docs/guides/git-commit-flow.md`、`.ja.md` | ⑧ |
| `docs/dev/shared_skill_rules.md`、`.ja.md` | 共通の規約の一覧に、新しいファイルの行を足す |
| `docs/cli-guides/github-mode.md`、`.ja.md` | `kaji-pr-fix` の読み方を説明する 1 文を、変更後のコマンドに合わせる |
| `tests/` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                          変更後
When to use、Arguments（変数の表、決め方）      Input（⑦）
Load prerequisite knowledge、Common rules       同じ。Common rules に fix-commit.md と critical-decision-checklist.md を足す
Step 0  provider の確認                         同じ（Issue の対象外）
Step 1  PR、worktree、レビュー全件の取得、      PR、worktree、差し戻し元（①）、入力（①④）、今のコード
        入力、対応付けの script
Step 2  処置の決定                              案内だけ（⑥）
Step 3  修正と品質の確認                        始める前の変更の確認を足し、合格の条件を共通の手順にする（②③）
Step 4  git add . と push                       直したファイルだけを commit し、push する（②）
Step 5  スレッド返信、まとめ                    返信先の説明をここ 1 か所にする（⑥）
Step 6  Completion report                       なし（⑦）
Verdict output、Status selection criteria       ABORT の条件をまとめる（⑤）
```

### 2. ① 差し戻し元の特定

`review-poll` は PR に何も書かないので、PR のコメントだけでは差し戻し元が決まらない。たとえば #582 の PR #614 には、前の版への `CHANGES_REQUESTED` の結果が残っている。その後に `review-poll` が差し戻すと、PR だけを見る決め方では、古い結果を選ぶ。

kaji が起動したときは `run.log` から決める。`pr-fix` を始める直前の `step_end` が、差し戻した工程である（kaji は、差し戻した工程の `step_end` を書いてから、次の `step_start` を書く）。

```bash
# <run_dir>/run.log, where [verdict_path] is <run_dir>/steps/<step>/attempt-NNN/verdict.yaml
jq -sc --arg step "[step_id]" '
  (map(.event == "step_start") | rindex(true)) as $i
  | if $i == null or .[$i].step_id != $step then "other"
    else .[:$i] as $before | ($before | map(select(.event == "step_end")) | last) as $end
      | if $end == null then "none"
        else {step: $end.step_id, status: $end.verdict.status, evidence: $end.verdict.evidence, ended: $end.ts,
              started: ($before | map(select(.event == "step_start" and .step_id == $end.step_id)) | last | .ts)}
        end
    end' "<run.log>"
```

記録にある `pr-fix` の開始 74 件に当てはめると、69 件で差し戻し元が 1 つに決まり（`review-poll` 57、`review` 8、`pr-verify` 3、旧名の `pr-review` 1。どれも `RETRY`）、残る 5 件は `none`（`--from pr-fix` で始めたもの）だった。

| 状況 | 差し戻し元 |
|---|---|
| 結果に `step` がある | その工程 |
| `none`: この実行は `pr-fix` から始まった（途中からの再開） | 同じ Issue の 1 つ前の実行（`<runs>/` の名前の順で直前）の `run.log` に同じコマンドを使う。`step` があれば、その工程。`none` なら、さらに前を見る。次のどれかなら、今回の差し戻しを特定できないので `ABORT`: `other`（前の実行が別の工程で終わっている）、前の実行がない、`run.log` を読めない、その `ended` の後に `review` か `pr-verify` の結果が PR にある |
| `verdict_path` がない | 手で始めた |
| `verdict_path` はあるが、`run.log` を読めない | 特定できないので `ABORT` |

手で始めたときの決め方を使うのは、`verdict_path` がないときだけである。kaji が起動した実行で差し戻し元が分からないときに、手で始めたときの決め方で代えると、前の版や別の人の指摘を選びうる。

途中からの再開の例:

- #296: `260712003340` の結果は `none` で、直前の `260711151512` は `review-poll` の差し戻し（head `fbded2d`）を返す。そのまま続けられる
- #204: `2605280846` は `none` で、直前の `2605280213` は `review-poll` の開始で終わっているので `other`。どのレビューの差し戻しか分からないので `ABORT` にし、`review-poll` からの再実行を案内する

### 3. ① 入力の選び方

| 差し戻し元 | 入力 |
|---|---|
| `review-poll` | PR の今の head（`headRefOid`）に対する Codex のレビュー 1 件。`evidence` にある `on head <短い SHA>` が、今の head の先頭と一致しなければ `ABORT` |
| `review`、`pr-verify` | その工程が `started` から `ended` の間に付けた結果 1 件の、残件表。結果は、`<!-- kaji-review: state=CHANGES_REQUESTED -->` で始まる PR のコメントか、状態が `CHANGES_REQUESTED` のレビュー |
| それ以外の名前の工程（独自の workflow） | `evidence` が `codex-review-state:` で始まれば、`review-poll` と同じ。そうでなければ、`review` と同じく、その工程の `started` から `ended` の間に付いた Changes Requested 1 件。残件表がなければ、レビュー ID での対応付け |
| 手で始めたとき | (1) 最新の Changes Requested（上の印のコメントか、状態が `CHANGES_REQUESTED` のレビュー）。`pr-verify` の結果もこれに含まれる。残件表があればその行、なければレビュー ID での対応付け。(2) 1 件もなければ、今の head に対する Codex のレビュー 1 件。ただし、その `submitted_at` より後に `review` か `pr-verify` の Approve の結果があれば、閉じているので `ABORT` |

共通の決まり:

- 選んだ 1 件だけを入力にする。前の版へのレビュー、別の人の指摘、人やほかの bot の `COMMENTED` で代えない。この skill のスレッド返信も `COMMENTED` のレビューとして並ぶが、投稿者が Codex ではないので選ばれない
- 手で始めたときの「最新」は、投稿の時刻（レビューは `submitted_at`、コメントは `createdAt`）が最も新しいもの。同じ時刻のレビューが複数あれば、`id` が最大のものにする（今の決まり）。コメントどうしも、URL の末尾の ID で同じように決める。コメントとレビューが同じ時刻なら、ID を比べられないので `ABORT`
- 候補が 0 件、または上の決まりでも 1 件に決められないとき、取得に失敗したときは `ABORT`。取得の失敗を「0 件」とは扱わない
- Codex のレビューは投稿者の id（`199175422`。`kaji-review-poll` と同じ）と `commit_id` で選び、状態では選ばない。同じ head に複数あれば、本文か根コメントに指摘があるものが 1 件のときだけ、それを使う
- Approve の結果は、`state=APPROVED` の印のコメントか、状態が `APPROVED` のレビューのうち、本文が `kaji-review` か `kaji-pr-verify` の報告であるもの。人の Approve は、Codex の指摘を閉じたとは扱わない
- `review`・`pr-verify` の結果に残件表がなければ `ABORT`。`rebuttal.md` § 1.2 は、これらの報告に必ず残件表があるとしている。残件表のない印のコメントはレビュー ID を持たず対応付けられないので、手で始めたときも `ABORT`

残件表がないレビューの対応付け（今の決まりを残す）:

1. `pull_request_review_id` がそのレビューの `id` で、`in_reply_to_id` が null の inline comment（根コメント）だけを採る。投稿者や時刻では結び付けない
2. 本文の指摘を上から、続けて根コメントを ID の順に `Finding 1`、`Finding 2` … とする。本文と根コメントが同じ指摘なら 1 行にまとめ、根拠に両方を書く
3. この対応付けを「Input mapping」として処置表の前に書く

取得の例は次の 3 つにとどめ、止める処理は含めない。全ページの取得と、途中で失敗したときの非 0 終了は `kaji pr reviews` / `kaji pr review-comments` が保証する。

```bash
kaji pr view [pr_id] --json headRefOid,comments --jq '{head: .headRefOid, results: [.comments[] | select(.body | startswith("<!-- kaji-review: state=")) | {url, createdAt, body}]}'
kaji pr reviews [pr_id] --jq '[.[] | select((.user.id == 199175422 and .commit_id == "<head>") or .state == "CHANGES_REQUESTED" or .state == "APPROVED") | {id, html_url, user: .user.login, state, commit_id, submitted_at, body}] | sort_by(.submitted_at, .id)'
kaji pr review-comments [pr_id] --jq '[.[] | select(.pull_request_review_id == <review id> and .in_reply_to_id == null) | {id, path, line, body}] | sort_by(.id)'
```

3 つ目は対応付けをするときだけ使う。114〜128 行目の「レビュー全件の取得」は、これに置き換わるので消す。修正を始めたときの HEAD を修正前の SHA とすることは残す。

`rebuttal.md` § 1.2 の行は、上の表と同じ意味の短い文にし、対応付けの詳しい手順は `pr-fix` に任せる。取得に失敗したら `ABORT` にすることと、レビュー ID・根コメント・番号の決まりは、行の中に 1 文ずつ残す。`pr-verify` の Step 1 の括弧書きは、「`kaji-pr-fix` が入力に選んだもの（Codex や人のレビュー、または `review` / `pr-verify` の結果の残件表）。最新のレビューを選び直さない」にする。

### 4. ②③ 共通の手順の置き場所

`_shared/fix-commit.md` を作り、`fix-code` の Step 3 の 1・3 と Step 4 の文を、意味を変えずに移す。2 つの skill は、節を指すだけにする。

| 節 | 内容（移す元） |
|---|---|
| 1. Check the changes that are already there | `git status` のコマンドと 3 行の表、修正の途中で別のファイルが要ると分かったときの確認（`fix-code` 72〜84 行目） |
| 2. Pass condition of the gate | すべての条件を満たすまで commit しない。失敗したら直して実行し直す。書式の差分の扱い。`project-procedures.md` の「Baseline artifact」への参照、比較は新しい失敗 0 件、baseline の欠落と古さは失敗（89〜102 行目） |
| 3. Commit only the files of the fix | `--literal-pathspecs` を付けた add と commit、`<fix-files>` の範囲、引用の決まり（106〜115 行目）。commit の文は `<message>` にし、各 skill が決める |

`project-procedures.md` に足す案は採らない。「commit の決まりの探し方」のファイルで、修正の commit に限る手順を足すと、読む必要のない多くの skill にも載るためである。

各 skill に残すもの:

- `commit` の手順を決めて `[worktree_dir]` で実行することと、`test` / `commit` の手順がないときの `ABORT`（7 つのほかの skill と同じ文。`test_project_procedures.py` が各 skill にあることを確かめている）
- `Agree` の行だけを直し、すべて反論なら commit を作らないこと
- commit の文（`fix: address review feedback for …` / `fix: address PR review feedback for …`）。`pr-fix` は続けて `git push [git_remote]` を行う。履歴を書き換えず、修正の commit を積むことを 1 文で書く

`pr-fix` では、直すファイルに無関係な変更があるときの `ABORT` と、使える baseline がないときの失敗が新しく加わる。どちらも ②③ の「合わせる先」の動作である。

### 5. ⑤ `ABORT` の条件

「Status selection criteria」の表に、`ABORT` を返す場合をまとめる。各 Step には、その場で止まるために要る 1 文だけを残す。

| `ABORT` の条件 | 今の場所 |
|---|---|
| provider が `github` でない | Step 0、status の表 |
| 入力を特定できない、または取得に失敗した | Step 1 の script |
| 指摘が人の判断を要する（未決の、変えにくい判断を含む） | Step 2 |
| 直すファイルに、この修正のものでない変更がある | なし（②） |
| `test` / `commit` の手順がない | Step 3 |
| 直せない（gate を通せない場合を含む） | status の表 |

- 人の判断が要るときは、`critical-decision-checklist.md` の「Choosing the verdict」のとおり、`suggestion` に、決める項目・選択肢と出典・再開の条件を書く
- 入力を特定できないときは、`suggestion` に、見つかった候補と、`review-poll` からの再実行（今の head のレビューを取り直す）を書く
- `PASS` の条件「Fixes complete」は変えない

### 6. ⑥ 決まりの写しと返信先

| 今の行 | 変更後 |
|---|---|
| 130〜132 入力は最新の 1 件だけ | 3 の表に置き換わる |
| 122〜124、134〜135、175〜183 返信先の説明と `REPLY_IDS` | 消す。Step 5.1 に 1 か所だけ書く |
| 188〜196 Step 2 | 1 行ずつ決めること、§ 1.1 / § 1.2・§ 2・§ 3 の案内、人の判断が要る指摘の `ABORT` を残す。§ 2 の括弧の中の「その条件の外では反論しない」は、「Rebut only when § 2 allows it」にする |
| 222〜239 Step 5.1 | 「返信先は、処置表の行に結び付いた根コメントの ID だけ。残件表なら、その行の根拠にある ID。対応付けなら、その行に当てた ID。ほかには返信しない」の 1 段落と、返信した ID を処置表に書くこと、`pr-verify` がこの ID でスレッドをまとめることを残す |
| 241〜243 `Agree`・`Rebuttal`・`Regression N` の返信の書き方 | 残す |

### 7. ⑦⑧ 不要な説明

| 今の行 | 変更後 |
|---|---|
| 13〜21 使う場面の表と工程の位置 | 消す。PR を作る前の指摘は `/kaji-issue-fix-code` で扱うことだけ、前文に残す |
| 23〜47 引数、変数の表、決め方 | `## Input` にする: "In a workflow, use the context variables. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`, `issue_ref` is `#<issue_id>`, and `git_remote` comes from the `provider.<type>` config." `pr_id` の決め方は Step 1 の 1 にある |
| 102〜109 PR の特定 | `prompt` の展開の説明を縮める。渡された `pr_id` を使い、なければ Issue の `> **Branch**:` の行から `kaji pr list --head` で決めることを残す。`pr_ref` は使わなくなるので作らない |
| 274〜291 完了報告 | 消す |
| `git-commit-flow`（日英）の 4 手順のコードブロック | 消す。「追加の fix コミットとして積む」「履歴を書き換えない」の文と、`pr-verify` の段落は残す。見出しも変えない |

### 8. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| Step 0 | Issue の対象外（3 つの skill で同時に決める） |
| 手で始めたとき、後で Approve された Changes Requested も「最新の Changes Requested」として入力になる | 表にない問題。Issue は「手で始めたとき」の (1) を「今の決まりのまま」としている。Codex のレビューにだけ Approve の条件を加える。直すなら別の Issue で扱う |
| Step 1 の 2（worktree の場所を、kaji が渡すときも Issue の本文から求める） | `fix-code` は渡された値を使うが、表にない食い違い。結果は同じなので、別の Issue で扱う |
| `pr-verify` の「When to use」や変数の表、`kaji-review` の同じ節 | Issue の対象外 |

### 9. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. `fix-commit.md` を作り、`fix-code` の文を移す。`fix-code` のテストの照合先を移し、git を実行するテストがそのまま通ることを確かめる
4. `pr-fix`、`rebuttal.md`、`pr-verify`、文書、残りのテスト、CHANGELOG を直す
5. M1〜M8 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| PR のレビューの後の skill を整理する | `kaji-pr-fix` だけを扱う | 起票は人の決定（保守者の指示、2026-12-27。Issue 本文「重要判断」1）。`pr-verify` を分けることは #710 による | なし |
| 入力の選び方 | Issue の「入力の選び方」の表。手で始めたときの同時刻の決め方は、今の決まりのまま | AI の仮定（Issue「重要判断」2。後から変えられる）。根拠: 担当が 9 件で行った扱いと同じで、方針確認の round 1〜3 で確かめた。review-code が、「変更固有の検証」の事例の当てはめと、Medium・Large の入力のテストで確かめる。merge の後は、実案件 3 件の照合（Issue「ワークフロー完了後の確認項目」） | 「方針」3 |
| 差し戻し元を何で決めるか | `run.log` の直前の `step_end` | AI の仮定。根拠: `previous_verdict` は渡されず、`review-poll` は PR に書かない。`run.log` はプログラムが読む正本で、74 件の記録で確かめた。review-design で確かめる | 「方針」2 |
| 途中からの再開 | 前の実行の `run.log` をたどる。特定できなければ `ABORT` | 特定できないときの `ABORT` は、Issue「入力の選び方」。再開を区別することは、方針確認の申し送り（`#issuecomment-8112516859`）。たどり方は AI の仮定で、根拠は #296 と #204 の記録。verify-design と、review-code が事例の当てはめで確かめる | 「方針」2 |
| 独自の workflow で、工程の名前が 3 つと違うとき | 名前ではなく、`evidence` の形と、その工程の時間内に付いた結果で決める。決まらなければ `ABORT` | AI の仮定。根拠: 名前だけで `ABORT` にすると、今動いている独自の workflow が止まる。手で始めたときの決め方で代えると、差し戻しと無関係なレビューを選びうる。verify-design と review-code で確かめる | 「方針」3 |
| head が変わった、または Codex のレビューが複数ある | 特定できなければ `ABORT` | 同じ申し送り。指摘があるものが 1 件ならそれを使うことは AI の仮定。根拠: 指摘のないレビューからは処置表の行ができない。review-code が、`pr-fix` の文面で確かめる | 「方針」3 |
| レビューを選ぶ script をなくす | 決まりと短い取得の例だけにする | AI の仮定（Issue「重要判断」3。後から変えられる）。根拠: 一度も当てはまっておらず、担当は script なしで 9 件とも正しく選んだ。review-code が、残す決まり（レビュー ID、根コメント、番号の順、統合、取得の失敗）を消した行と照合し、Large の取得の例のテストで確かめる。merge の後は、実案件 3 件で入力の取り違えを見る | 「方針」3。`run.log` を読む jq は、レビューではなく差し戻し元を調べるもので、止める処理を含まない |
| ②③ の文の置き場所 | `_shared/` の新しいファイル 1 つ | AI の仮定（Issue「重要判断」4 の第一案。後から変えられる）。根拠: 2 つの skill だけが使う手順で、`project-procedures.md` はほかの多くの skill も読む。review-code が、移した文の 1 文ずつの照合と、照合先を移した `fix-code` の git のテストで確かめる | 「方針」4 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」8 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）と、文書の文章の変更。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- 処置表の決まりへの参照（`test_skill_rebuttal.py`）、provider の確認（`test_skill_provider_guard.py`）、必要な手順がないときの `ABORT`（`test_project_procedures.py`）
- `fix-code` の、始める前の変更の確認・直したファイルだけの commit・名前の文字どおりの扱い（`test_skill_fix_contract.py` が git を実行して確かめる）。移した先を照合することで、動作が変わらないことの bridging test になる
- 全ページの取得と結合（`test_cli_main.py` の `kaji pr reviews` / `review-comments` のテスト）。途中のページで失敗したときの非 0 終了は、下の Large テストに残す

守られていないのは、`pr-fix` の、反論した行を変更しないこと、すべて反論なら commit を作らないこと、人の判断が要る指摘の `ABORT` である。これを先に足す。

### Small テスト

足さない。変えるのは skill の文書だけで、ファイルを読まずに確かめられる処理がない（ファイルの読み取りは Medium になる）。`kaji_harness/` に新しい関数はない。

### Medium テスト

文章の完全一致ではなく、節の中の要点の語とコマンドの実行結果で確かめる。「維持」は変更の前後とも通る。「整理」は変更前に失敗する。

| 種類 | 確かめること |
|---|---|
| 維持 | `test_skill_fix_contract.py` の、反論が § 2・§ 3 に従うこと、人の判断が要る指摘は `ABORT`、`Agree` の行だけを直し、すべて反論なら commit を作らないことの対象に `pr-fix` を加える |
| 維持 | スレッドの返信先が入力の行の ID だけで、返信した ID を処置表に書く（`test_pr_fix_replies_only_to_input_inline_ids` から、`REPLY_IDS` など文面を固定した照合を外す） |
| 整理 | `fix-code` と `pr-fix` の両方が `fix-commit.md` の実在する 3 つの節を指し、手順の文を持たない。`git status` の確認が修正の前にある |
| 整理 | 始める前の変更の確認と commit のテスト（git を実行する 3 件）の照合先を `fix-commit.md` に移し、2 つの skill の commit の文で通す |
| 整理 | 入力の表が、`review-poll`・`review`・`pr-verify`・手で始めたときと、それ以外の工程を分ける。Codex は今の head のものだけで、Approve の後は `ABORT`。取得の失敗と、特定できない場合は `ABORT`。`git add .` がない |
| 整理 | 途中からの再開で、`other`・前の実行がない・`run.log` を読めない・後に別の結果がある、のどれも `ABORT` になり、手で始めたときの決め方に移らない。手で始めたときの決め方は、`verdict_path` がないときだけに使う |
| 整理 | 手で始めたときの「最新」が、時刻、次に `id` の最大で決まる |
| 整理 | `rebuttal.md` の行が、同じ差し戻し元と、取得の失敗での `ABORT` を挙げる（`test_rebuttal_pr_fix_row_…` を置き換える）。`pr-verify` は、最新のレビューを選び直さない |
| 整理 | status の表の `ABORT` が、「方針」5 の 6 つを挙げる |

次を外す、または直す。

- `test_pr_fix_maps_external_review_to_finding_ids`: なくす文と script をそのまま固定しているので、上の入力のテストに置き換える
- `test_skill_provider_guard.py` の `("kaji-pr-fix", "[pr_ref]")`: 完了報告をなくすと使わない。`[pr_id]` の行と Step 0 の検査は残す

### Large テスト

`test_skill_rebuttal_markers.py`（`large_local`）は、なくす script を実行している。偽の `gh` の上で実際の `kaji` を動かす仕組みを残し、対象を、書かれている短い例に替える。

- `run.log` を読むコマンド: `review-poll`・`review`・`pr-verify` の差し戻しと 2 回目の `pr-fix` で、直前の工程を返す。`--from pr-fix` の実行は `none`、#204 の形（別の工程の開始で終わった実行）は `other` を返す
- レビューの例: 今の head に対する Codex の `COMMENTED` と人の `CHANGES_REQUESTED` を返し、前の版への Codex のレビュー、人の `COMMENTED`、この skill の返信は返さない。2 ページ目にあるものも返す。`submitted_at` が同じ 2 件の `CHANGES_REQUESTED` は、`id` が大きいほうが最後に並ぶ
- 根コメントの例: 選んだレビューの根コメントだけを ID の順に返し、返信と、ほかのレビューのものは返さない
- どちらかの取得が途中のページで失敗したら、非 0 で終わり、一部を出さない

agent が指示どおり選ぶかを見る恒久テストは足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 3 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M8 の再計測
- `git diff origin/main...HEAD --name-only` が、「変更スコープ」の表と設計書だけである
- `fix-code` から移した文を 1 文ずつ `fix-commit.md` と照合し、意味が変わっていないことを実装の報告に書く
- `pr-fix` から消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 完了条件の「指示が残っている」の 5 項目について、変更後の skill か、指した先の節にあることを、行を挙げて書く
- 次の事例を変更後の文面に当てはめ、結果を実装の報告に書く。取得の例は、実際の PR に対して読み取りだけで実行する

| 事例 | 差し戻し元 | 変更後 |
|---|---|---|
| #767（PR #773）: Codex の `COMMENTED` に根コメントが 2 件 | `review-poll`（head `41ee8be`） | レビュー 6510431098 の 5057201697 と 5057201704 を Finding 1・2 とし、両方に返信する |
| #582（PR #614）: `pr-verify` が差し戻した | `pr-verify` | その結果（`#issuecomment-7348432194`）の残件表だけ |
| `pr-verify` の差し戻しの後、別の人が `COMMENTED` で指摘した | `pr-verify` | 同じ。人の指摘は入れない |
| 今の head に対する Codex のレビューがなく、前の版へのものだけがある | `review-poll` | `ABORT` |
| `review-poll` の差し戻しの後、手で始めた | 手で始めた | Changes Requested がなければ、今の head に対する Codex のレビュー |
| #745（PR #749）: すべて反論し Approve の後、手で始めた | 手で始めた | Codex のレビュー（08:01:34Z）より後に Approve の結果（08:10:08Z）があるので `ABORT` |
| Codex のレビューの後に、この skill の返信が並ぶ（#745 の 6505766596） | どれでも | 投稿者が Codex でないので選ばれない |
| 人の `CHANGES_REQUESTED` の後、手で始めた。同じ人の後の `COMMENTED` もある | 手で始めた | `CHANGES_REQUESTED` のレビューの ID に属する指摘だけ |
| #296: 中断した修正が commit されずに残っている | 途中からの再開（前の実行の `review-poll`） | `fix-commit.md` § 1 の 1 行目。続きから進め、commit に含める |
| #204 の形: 前の実行が `review-poll` の開始で終わり、`pr-fix` から再開した。前の版への Changes Requested も残っている | 特定できない | `ABORT`。古い Changes Requested を選ばない |
| 前の実行で `pr-verify` が差し戻し、`pr-fix` が中断した。再開の前に、人が別の `CHANGES_REQUESTED` を付けた | 途中からの再開（前の実行の `pr-verify`） | `pr-verify` の残件表だけ |
| 人の `CHANGES_REQUESTED` が同じ時刻に 2 件あり、手で始めた | 手で始めた | `id` が大きいほうのレビューに属する指摘だけ |
| 指摘と関係のない変更が残っている | どれでも | 直さないファイルなら commit に入れない。直すファイルなら `ABORT` |
| #540: 着手時から失敗しているテストがある | どれでも | `known_failures` の比較で判定し、新しい失敗が 0 件なら commit する |

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `docs/guides/git-commit-flow.md`、`.ja.md` | あり | ⑧ |
| `docs/dev/shared_skill_rules.md`、`.ja.md` | あり | 共通の規約の一覧に `fix-commit.md` を足す |
| `docs/cli-guides/github-mode.md`、`.ja.md` | あり | `kaji-pr-fix` が `kaji pr view --comments` で読むという説明が古くなる |
| `CHANGELOG.md` | あり | 配布する skill の動作が変わる（①〜③）。壊れる契約はないので `### Changed` に書く |
| `docs/dev/baseline-check.md` | なし | 比較を使う skill の一覧に `pr-fix` はないが、`fix-commit.md` から `project-procedures.md` を通って届く。手順は変わらない |
| `docs/dev/` のほか、`docs/guides/git-worktree`、`docs/concepts/` | なし | `kaji-pr-fix` の役割と工程の並びだけを書いており、そのまま正しい |
| `docs/adr/`、`docs/ARCHITECTURE`、`docs/reference/`、`AGENTS.md` | なし | 技術の選択、構成、CLI、開発の手順は変わらない |

新しい恒久文書は、共通の規約 `_shared/fix-commit.md` だけである。`docs/adr/` と `docs/dev/` には作らない。

## 参照情報（Primary Sources）

| 情報源 | パス / URL | 根拠 |
|---|---|---|
| Issue と方針確認 | `#807`、https://github.com/apokamo/kaji/issues/807#issuecomment-8112516859 | 「入力の選び方」、①〜⑧ の「残すもの」、`previous_verdict` が渡されないこと、再開の区別、共通化で残す条件 |
| 対象の skill | `.claude/skills/kaji-pr-fix/SKILL.md` | 165 行目の `select(.state == "CHANGES_REQUESTED")` と `NONE` での `ABORT`、214 行目の `git add .` |
| 合わせる先 | `.claude/skills/kaji-issue-fix-code/SKILL.md` Step 3・4 | 始める前の変更の表、「A missing or stale baseline is a failed gate, not a pass」、`--literal-pathspecs` |
| Codex のレビューの選び方 | `.claude/skills/kaji-review-poll/SKILL.md`、`kaji_harness/scripts/codex_review_poll.py` の 393〜408 行 | bot は「id match (`199175422`) as the main check」。差し戻しの evidence は `… found issues on head {short}`（`short` は head の先頭 7 文字） |
| 差し戻しの経路 | `.kaji/wf/official/dev.yaml` | `review-poll`・`review`・`pr-verify` の `RETRY: pr-fix`。`pr-fix` に `resume` はない |
| `previous_verdict` | `kaji_harness/prompt.py` 213〜216 行 | `if step.resume and state.last_transition_verdict` のときだけ渡す |
| 実行の記録 | `docs/ARCHITECTURE.md` 277 行、537 行付近、628 行、`docs/dev/skill-authoring.md` の変数の表 | 「it is the source of truth that programs parse」、`runs/<run_id>/run.log` と `steps/<step_id>/attempt-001/` の配置、`verdict_path` は絶対パス |
| PR のコメントの印 | `kaji_harness/commands/pr.py` 698〜784 行、`docs/cli-guides/github-mode.md` | 自分の PR では `<!-- kaji-review: state=APPROVED\|CHANGES_REQUESTED -->` のコメントになり、`kaji pr reviews` には現れない |
| 反論の決まり | `.claude/skills/_shared/rebuttal.md` § 1.1〜§ 3 | `review`（PR）と検証の `RETRY` には必ず残件表がある。閉じた指摘は再び開かない |
| 手順の探し方 | `.claude/skills/_shared/project-procedures.md` § Baseline artifact、`docs/dev/baseline-check.md` § Before commit and in later reviews | `known_failures` では、テスト以外の gate をそのまま実行し、テストだけを比較に替える |
| 人の判断 | `.claude/skills/_shared/critical-decision-checklist.md` § Choosing the verdict | `suggestion` に「the items to decide, the competing options and sources, and the conditions for resuming」 |
| レビューの API | https://docs.github.com/en/rest/pulls/reviews 、https://docs.github.com/en/rest/pulls/comments | レビューの `state`・`commit_id`・`submitted_at`、コメントの `pull_request_review_id`・`in_reply_to_id` |
| 実例 | PR #773、#614、#749。`.kaji-artifacts/296/runs/` の `run.log` | 「変更固有の検証」の事例の ID と時刻。2026-12-27 に取得して確かめた |
| 先例の設計 | `draft/design/issue-804-refactor-skills-skill.md`、`issue-789-refactor-skills-2-skill.md` | 同じ整理の進め方と、事例の当てはめ |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの分類と、恒久テストを足す条件 |

# [設計] PR の指摘への対応を確認する skill から、共通の規約の写しと不要な手順をなくす

Issue: #811

## 概要

`kaji-pr-verify` から、スレッドの解決を包む bash、ほぼ同じ 2 つの投稿の雛形、判断に使わない説明、共通の規約の写しをなくす。
確認の担当が行うことと、`PASS`・`RETRY`・`ABORT` を返す条件は変えない。

以下、`pr-verify` は `.claude/skills/kaji-pr-verify/SKILL.md`、`verify-code` は `kaji-issue-verify-code/SKILL.md`、`pr-fix` は `kaji-pr-fix/SKILL.md` を指す。`_shared/` のファイルは、ファイル名だけで書く。
行番号は、#810 の変更が入った `07c0ec3a`（作業の開始時点）のもの。

## 背景・目的

### 現状の問題

①〜④ は Issue の表のとおりで、`07c0ec3a` にもすべて残っている。#810 は判定を加えただけで、整理はしていない。中心は ① である。1 つのコマンドを約 10 行の bash で包んでいて、#589 ではその bash の誤りのために、コマンドが一度も動かなかった。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: エラーの出力の置き場と、一時フォルダに触れる行 | 5 | 0 |
| M2（①）: 決まりを繰り返す例の表の行 | 5 | 0 |
| M3（②）: `kaji pr review` の投稿の雛形 | 2 | 1 |
| M4（③）: 不要な節と、内部の関数名 | 7 | 0 |
| M5（④）: 退行がスレッドに属さないことの、長い説明がある行 | 4 | 0 |
| M6（④）: 判断の 3 つの観点を写した行 | 2 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `07c0ec3a` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-pr-verify/SKILL.md
grep -cE 'err_file|skill_tmp_dir|skill-tmp-resolve' $F                                    # M1: 5
grep -cE '^\| (Mixed|All closed|Partially accepted /|Regression from the fix) ' $F        # M2: 5
grep -c '^kaji pr review \[pr_id\]' $F                                                    # M3: 2
grep -cE '^## (When to use|Arguments|Difference between)|^### (Context variables|Resolution rules)|prompt\.py|^## PR review fix confirmation complete' $F  # M4: 7
grep -cE 'population|does not belong to (an existing|a) thread, so' $F                    # M5: 4
grep -cE '3 aspects|\(logic, technical, trade-off\), and' $F                              # M6: 2
wc -lc $F                                                                                 # 参考: 466 行 22,973 バイト
# 関連するテスト: 420 passed
source .venv/bin/activate && pytest -q tests/test_skill_pr_verify_resolve_thread.py tests/test_skill_verify_gate.py \
  tests/test_skill_rebuttal.py tests/test_skill_tmp_paths.py tests/test_skill_pr_target.py tests/test_skill_provider_guard.py \
  tests/test_skill_fix_contract.py tests/test_skill_passed_version.py tests/test_skill_placeholders.py tests/test_skill_language.py \
  tests/test_skill_kaji_prefix.py tests/test_project_procedures.py tests/test_pr_resolve_thread.py \
  tests/test_pr_resolve_thread_large_local.py tests/test_issue_tmp_dir.py
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値と条件、`kaji` の CLI、workflow YAML、PR のコメントの印、残件表の列）。

### 入力

kaji が渡す値と、手で実行するときの引数（`issue_id`）は今と同じ。

### 出力

- PR に付ける結果: 項目は今と同じ。次の 2 点だけが変わる
  - スレッドの表の「Result」に、終了コードも書く（Issue ① の「結果と終了コードを確かめて記録する」）
  - 「Observations outside the verdict」の欄が、Changes Requested の雛形にも入る。`report-unrelated-issues.md` は、判定によらずこの欄に書くと決めている
- stdout の「PR review fix confirmation complete」の表がなくなる。内容は PR のコメントと verdict にあり、読む処理はない。スレッドの解決に失敗したときだけ、根コメントの ID と理由を書く

### 使用例

`/kaji-pr-verify 811`、または `dev.yaml`・`docs.yaml`・`dev-small.yaml` の `pr-verify`。起動方法は変わらない。

## 制約・前提条件

- スレッドの解決に失敗しても判定は変えず、根コメントの ID と理由を、結果のコメントと完了報告の両方に残す（#528 の D4）。解決する対象は、レビューした人で区別しない（D5）
- 次は変えない: Step 0、Step 1、Step 3（#810 の判定）、「For ABORT」の投稿、判定の選び方の表と再開の表、stdout の verdict
- テストとほかの節が指しているので、Step の番号（0〜5、3.5）と、「Common rules」「Status selection criteria」の名前を残す
- `rebuttal.md`・`verify-gate.md`・`report-unrelated-issues.md`・`pr-fix`・`verify-code` は変えない
- skill は配布物なので英語で書き、kaji 固有の事例や Issue 番号を足さない
- ①〜④ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-pr-verify/SKILL.md` | ①〜④ |
| `tests/test_skill_pr_verify_resolve_thread.py`、`test_skill_verify_gate.py`、`test_skill_rebuttal.py`、`test_skill_tmp_paths.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                          変更後
別の session を勧める文、範囲の説明、判定の説明   勧める文は 1 行。目的を 1 段落（③④）
When to use、Arguments（変数の表、決め方）        Input（③）
Load prerequisite knowledge                     同じ
Difference between verify and a new review      なし（③④）
Common rules                                    同じ（正本への案内）
Step 0、Step 1                                  同じ
Step 2.1  1 行ずつの判断                         場面と節の案内（④）
Step 2.2  退行 / 2.3 無関係な発見                 2.2 New findings にまとめる（④）
Step 3    テストと gate、版の比較                 同じ
Step 3.5  手順、注記、例、一時フォルダ、bash        手順 4 項目と、直接実行するコマンド（①）
Step 4    Approve / Changes Requested / ABORT   Approve と Changes Requested の雛形を 1 つにする（②）
Step 5    Completion report の表                 解決に失敗したときだけ書く（③）
Verdict output、Status selection criteria       同じ。末尾の、スレッドの解決の段落だけ 3.5 に寄せる（①）
```

### 2. ① スレッドの解決（Step 3.5）

`kaji pr resolve-thread` は、成功すると JSON を 1 行 stdout に出し、失敗すると理由を stderr に出して 0 以外で終わる（`kaji_harness/commands/pr.py` の `_forward_pr_resolve_thread`）。担当はどちらも直接読めるので、出力を受けて整形する bash も、一時フォルダも要らない。一時フォルダを準備できないときの決まりも、対象がなくなるので消える。

```markdown
### Step 3.5: Resolve confirmed threads

Use the decisions as they are after Step 3: a finding whose test failed there is no longer `Fixed`. Do this for Approve and for
Changes Requested, whoever the reviewer is. Resolving closes a **whole thread**, so decide per thread:

1. Group the findings decided in Step 2, also those that Step 1 marked `Unresolved / remains`, by the **root comment ID** of their
   thread (`in_reply_to_id` of the comment, or its `id` when that is null). Findings outside inline comments, `Regression N`, and a new
   `Finding N` of Step 3 belong to no thread: leave them out.
2. Resolve a thread only when **every** finding in it is `Fixed` or `Rebuttal accepted / finding withdrawn`. Otherwise leave it open.
3. For each thread to resolve, run this **once**, as a separate command, and read its output and exit code:
   (`kaji pr resolve-thread [pr_id] --comment [root_comment_id]` のコードブロック)
   On success it prints one line of JSON, whose `result` is `resolved` or `already_resolved`. On failure the exit code is not 0
   and stderr gives the reason.
4. Write the result and the exit code of each thread in the table of Step 4. After a failure, do not retry, and do not change the
   status: write the root comment ID and the reason both in that table and in the completion report (Step 5).
```

- まとめる対象を「処置表の行」とは書かない。処置表に行がない指摘は Step 1 で未解消になる。これを対象から落とすと、同じスレッドのほかの指摘だけを見て、スレッドを閉じてしまう
- 「as a separate command」と書くのは、複数のスレッドを 1 回の Bash で続けて実行すると、途中の終了コードが見えなくなるためである
- 「Status selection criteria」の末尾（465〜466 行）は、4 の「判定は変えない」と同じ決まりの写しなので消す

### 3. ② 投稿の雛形（Step 4）

「For Approve」と「For Changes Requested」を「#### For Approve and Changes Requested」にまとめる。前に次の 1 文を置く: "Replace `<OPTION>` with `--approve` or `--request-changes`. For Approve, leave out "Remaining items"."

| 欄 | 内容 |
|---|---|
| Disposition table decisions | 入力と版の 2 行。表の例は Changes Requested のものに `Rebuttal accepted / finding withdrawn` を足し、5 つの結果区分、`Regression 1`、Step 3 の新しい `Finding` を 1 行ずつにする |
| Remaining items | `rebuttal.md` § 1.2 の 4 列。例は今の 3 行。スレッドに結び付いた行の Basis は "carry over the root comment ID of the thread" とする（下の注） |
| Resolving review threads | 解決した例と、開いたままの例の 2 行。Result は `resolved` / `already_resolved`（exit 0）、`Failed (exit N): (reason)`、`Left unresolved: (remaining findings and decisions)` |
| Observations outside the verdict | 今の表。判定に影響しないことは、見出しの「for reference」と行の説明で示す |
| Quality check | 版の 2 行と、コマンドの表。失敗したときに、どの行に入れたかを書くことも残す |

- 注: 今の文は「the inline comment ID of the input Remaining items」だが、`review-poll` の差し戻しでは入力に残件表がなく、ID は `pr-fix` の対応付けにある。`rebuttal.md` § 1.2 の「the root comment ID of the thread」に合わせる。引き継ぐ ID は同じである
- `<OPTION>` を置き換えずに実行すると、shell が `OPTION` というファイルを探して失敗する。誤った判定が投稿されることはない
- 「For ABORT」は分けたまま残す。使うコマンド（`kaji pr comment`）も項目も違い、`pr-fix` が入力に選ばない形にするためのものである（#810）

### 4. ③ 使う場面、入力、完了報告

| 今の記述 | 変更後 |
|---|---|
| 8〜9 行 別の session を勧める文 | "For a manual run, a different session from the one that made the fixes is recommended."（`verify-code` と同じ） |
| 24〜32 行 使う場面と工程の位置 | 消す。工程の並びは workflow YAML と `docs/dev/workflow_guide.md` にある |
| 34〜56 行 引数、変数の表、決め方 | `## Input`: "In a workflow, use the context variables. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`; Step 1 gets the PR." PR の決め方は Step 1 の 1 に、provider の決め方は Step 0 にある。`issue_ref` は、完了報告の表をなくすと使わない |
| 64〜71 行 新しいレビューとの違い | 消す。範囲は 2.2 に書く |
| 399〜425 行 完了報告 | 見出しを残し、次の 2 文にする: "When a thread could not be resolved, print its root comment ID and the reason (exit code and the gist of stderr) before the verdict. Threads deliberately left open are not included." |

完了報告の「Next step」も消える。差し戻しと合格の後の工程は workflow が決め、`ABORT` の再開のしかたは「Status selection criteria」にある。

### 5. ④ 退行と、判断の観点

目的の段落（11〜22 行の代わり）:

```markdown
Checks whether the findings of the PR review were resolved, whether the fix broke anything, and whether the tests and the gate
pass on the head of the PR. The version it passes is merged without another check.
```

2.1 と 2.2:

```markdown
#### 2.1 Decision per Disposition table row

Give each row (ID) of the Disposition table one result category of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and the reason.
Child IDs: § 1.2.

- `Agree` rows: does the fix satisfy the intent of the finding?
- `Rebuttal` rows: never ignore one. Judge it from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4

#### 2.2 New findings

Follow [_shared/rebuttal.md](../_shared/rebuttal.md) § 5. Only these are included in the verdict:

- A `Must Fix`-level regression from the fix (`Regression N`): `RETRY`
- A failure of the tests or the gate, whatever its cause: Step 3 sorts it

The following are not a reason for a send-back:

- A `Should Fix`-level issue in the places the fix changed: keep it in the report
- A discovery that relates neither to the previous findings nor to the fix: only report it, following
  [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side
```

- 退行を残件表に載せることは `rebuttal.md` § 1.2 と雛形に、スレッドに属さないことは 3.5 の 1 に残る
- `verify-code` の 2.1 と違い、`review-proportionality.md` は指さない。設計とコードの 6 つの skill に限ると決めている（Issue「混在させないもの」）
- 後から変えにくい判断が未決なら `ABORT` にすることは、`rebuttal.md` § 5 と判定の選び方の表にある

### 6. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| Step 0 | Issue の対象外。#817 で扱う |
| Step 1 の 3 の、入力の説明 | `pr-fix` との入力の決まり（#807）で、Issue の「混在させないもの」 |
| Step 1 の 2（worktree の場所を、kaji が渡すときも Issue の本文から求める） | `verify-code` は渡された値を使うが、表にない食い違い。`pr-fix` も同じ文で、#807 でも残した。結果は同じなので、直すなら 2 つの skill を別の Issue で同時に扱う |
| Step 1 の 4 の「not the single previous commit」と、同じ版なら差分がないという文 | `rebuttal.md` § 1.3 と重なるが、表にない。動作への害はない |
| Common rules の 3 行、frontmatter の `description` | 案内と、skill を選ぶための説明。`verify-code` と同じ形である |
| `kaji_harness/commands/config.py` の docstring などが、`default-branch` の使い手の例に `kaji-pr-verify` を挙げていること | この skill の節や文面を指していない。#721 から使っておらず、この変更とは関係がない |

### 7. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストに書き換え、失敗することを確かめる
3. `pr-verify` を直し、テストを通す。CHANGELOG を書く
4. M1〜M6 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| この skill を整理する | #810 の後に、判定を変えずに整理する | 人の決定。保守者の委任（2026-12-27、#710 のコメント「段階 4 の残りの進め方」）。判定の変更と分けることは、#810 の方針確認コメント | なし |
| 解決に失敗したときの扱い | 判定は変えず、ID と理由を 2 か所に残す | 人の決定。#528 の D4 | 3.5 の 4、Step 4 の表、Step 5 |
| 解決する対象 | 閉じた指摘だけのスレッド。レビューした人で区別しない | 人の決定。#528 の D5。スレッドごとにまとめることは、#528 の設計での具体化 | 3.5 の 1・2 |
| bash をなくす | コマンドを直接実行し、出力と終了コードを担当が読む | AI の仮定（Issue「重要判断」3。後から変えられる）。根拠: 成功は stdout の JSON 1 行、失敗の理由は stderr で、`test_pr_resolve_thread_large_local.py` が確かめている。review-code が 3.5 の文面とテストで確かめ、merge の後は実案件 3 件で、解決の結果と報告を見る | 「方針」2。1 スレッドにつき 1 つのコマンドにする |
| 雛形を 1 つにする | 判定で違うのは、選択肢と残件表だけにする | AI の仮定。根拠: 2 つの雛形の欄を比べると、ほかの違いは例の行と、判定外の欄の有無だけで、後者は `report-unrelated-issues.md` が両方に求める。`verify-code` も 1 つの雛形である。review-code が、消した行との照合で確かめる | 「方針」3 |
| 完了報告を、解決に失敗したときだけにする | 表と「Next step」を消す | Issue ③ の「残すもの」。「Next step」を消すことは AI の仮定で、根拠は #807 が `pr-fix` の完了報告を同じように消したこと。review-code で確かめる | 「方針」4 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」6 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

「方針」の文案を隔離したコピーに当てて、`tests/test_skill_*.py` などを実行した。落ちたのは 22 件（関数では 15）で、どれも下のどこかで扱う。残りの 821 件は、そのまま通った。

- 判定の条件、版の比較、再開の案内、`ABORT` の投稿（`test_skill_verify_gate.py`）と、PR の決め方（`test_skill_pr_target.py`）は変えずに通る。これが、判定が変わらないことの bridging test になる
- コマンドの動作は `test_pr_resolve_thread.py` と `test_pr_resolve_thread_large_local.py` が守っている。実際の CLI を起動し、成功の JSON と、スレッドが見つからないときの終了コード 2 を確かめる
- 守られていないのは、処置表がない行の扱い、反論を無視しないこと、解決の失敗でやり直さないことである。これを足す

### Small テスト

足さない。変えるのは skill の文書だけで、ファイルを読まずに確かめられる処理がない（ファイルの読み取りは Medium になる）。`test_skill_tmp_paths.py` の `_TMP_USERS` から `kaji-pr-verify` を外す。

### Medium テスト

文章の完全一致ではなく、節の中の要点の語とコマンドで確かめる。「維持」は変更の前後とも通る。「整理」は変更前に失敗する。

| 種類 | 確かめること | 今のテスト |
|---|---|---|
| 維持 | 処置表か版の記録がない行は、§ 1.4 に従って `Unresolved / remains` にする。反論を無視しない | 新規 |
| 維持 | 根コメントの ID の求め方（`in_reply_to_id`、なければ `id`）。取得のコマンドが両方の ID を取る | `test_review_comments_fetch_…` は変えない |
| 整理 | 3.5 のコードブロックは 1 つで、`kaji pr resolve-thread [pr_id] --comment [root_comment_id]` だけである。`[skill_tmp_dir]` と `mktemp` がない | `test_resolve_thread_block_…` の 2 件と、`test_step_3_5_resolves_skill_tmp_dir_…` を置き換える |
| 整理 | 3.5: 1 スレッドにつき 1 回。出力と終了コードを読む。失敗してもやり直さず、判定を変えず、ID と理由を Step 4 の表と Step 5 の両方に書く | `test_failure_does_not_change_verdict` を置き換える |
| 整理 | 3.5: 解決するのは、すべての指摘が `Fixed` か `Rebuttal accepted / finding withdrawn` のときだけで、ほかは開いたままにする。Step 1 で未解消にした指摘も数える。会話や本文での指摘、`Regression N`、Step 3 の新しい `Finding N` は数えない。レビューした人と、全体の判定で区別しない | `test_pr_verify_thread_aggregation_uses_result_words` と `test_pr_verify_resolves_threads_by_the_result_after_the_gate` を直す |
| 整理 | Step 4: `kaji pr review` の雛形は 1 つで、`--approve` と `--request-changes` の両方を案内する。版、コマンドの表、残件表の列、スレッドの表の 4 つの結果がある。Approve では残件表を省く。`ABORT` は `kaji pr comment` のまま | `test_pr_verify_posts_the_versions_and_every_command`、`test_result_comment_has_thread_resolution_table` を直す |
| 整理 | Step 5 は、解決に失敗したスレッドの ID と理由を求める | `test_completion_report_lists_unresolved_threads` を直す |
| 整理 | 2.2: 退行とテスト・gate の失敗だけを判定に含める。`Should Fix` 相当と無関係な発見は差し戻しの理由にしない | `test_pr_verify_keeps_what_does_not_send_the_work_back` を直す（2.3 を指しているため） |
| 整理 | 残件表は、スレッドの根コメントの ID を引き継ぐ | `test_pr_fix_replies_only_to_input_inline_ids` の最後の照合を直す |

### Large テスト

足さない。#589 の bash を実行する 4 つのテスト（`test_resolve_block_…` の 3 件と `test_manual_path_resolves_trunk_…`）は、実行する対象がなくなるので消す。

- コマンドの起動、結果、終了コードは、上の `test_pr_resolve_thread_large_local.py` が実際の CLI で確かめている
- `test_manual_path_resolves_trunk_…` の前半は、既定の branch が `main` でない repository で、一時フォルダの共通の手順が動くことを確かめている。ほかの skill がこの手順を使い続け、同じ条件のテストはほかにない。そこで前半だけを `test_skill_tmp_paths.py` に移す（`large_local`。`make_checkouts` の `default_branch="trunk"` を使う）

agent が指示どおりスレッドを選ぶかを見る恒久テストは足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 3 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M6 の再計測
- `git diff origin/main...HEAD --name-only` が、「変更スコープ」の表と設計書だけである
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く。Issue の「残すもの」の列と、「指示が残っている」の 4 項目は、残っている行を挙げる
- `git grep` で、`kaji-pr-verify` の節の名前や番号を指す文書・skill・テストを調べ、指した先があることを確かめる（設計の時点で、`draft/` のほかに節を指しているのは、「変更スコープ」の 4 つのテストファイルだけだった）
- 次の例を変更後の文面に当てはめ、結果を実装の報告に書く

| 例 | 当たる手順 | 結果 |
|---|---|---|
| 1 つのスレッドに 2 件の指摘があり、片方だけが解消した | 3.5 の 2 | 開いたまま。表に `Left unresolved` と残った指摘を書く |
| 1 つのスレッドの指摘が、解消と、認めた反論だけ | 3.5 の 2・3 | 根コメントの ID で 1 回だけ解決する |
| 一部だけ認めた反論がある | 3.5 の 2 | 開いたまま |
| スレッドの指摘は解消し、退行が 1 件ある | 3.5 の 1・2、2.2 | スレッドは解決し、`Regression 1` を残件表に載せて `RETRY` |
| スレッドの解決に失敗した（#540） | 3.5 の 4、Step 5 | 判定は変えず、やり直さず、ID・終了コード・理由を 2 か所に書く |
| 会話や本文での指摘だけがある | 3.5 の 1 | 対象のスレッドがないので、解決は行わない |
| 解消と見えた指摘のテストが、Step 3 で落ちた | 3.5 の冒頭、`verify-gate.md` § 3 | 元の ID のまま `Unresolved / remains` に変わり、スレッドは開いたまま |
| Step 3 で、原因を確かめられない失敗が `Finding 6` として加わった | 3.5 の 1 | スレッドに属さない。ほかの指摘が閉じたスレッドは解決する |
| 同じスレッドの 2 件のうち、1 件が処置表にない | Step 1 の 3、3.5 の 1 | 未解消として数え、スレッドは開いたまま |

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `CHANGELOG.md` | あり | 配布する skill の文面と完了報告が変わる。壊れる契約はないので `### Changed` に書く |
| `docs/dev/` | なし | `kaji-pr-verify` の役割、工程の並び、判定に含めるものを書いており、そのまま正しい。節の名前は指していない |
| `docs/cli-guides/` | なし | `kaji pr resolve-thread` の仕様は変わらない |
| `docs/adr/`、`docs/ARCHITECTURE`、`docs/reference/`、`docs/guides/`、`docs/concepts/`、`AGENTS.md` | なし | 技術の選択、構成、CLI、開発の手順は変わらない |

新しい恒久文書は要らない。

## 参照情報（Primary Sources）

| 情報源 | パス / URL | 根拠 |
|---|---|---|
| Issue と方針確認 | `#811`、`#810` のコメント「方針の確認（workflow の開始前）」 | ①〜④ の「残すもの」。申し送り「gate の失敗で加わった `Finding N` は、スレッドをまとめる対象に入れない」「直接実行するコマンド、失敗したときの報告先、やり直さないことの検査を残す」 |
| 人の決定 | `#528` の決定事項 D4・D5、`draft/design/issue-528-feat-pr-kaji-pr-resolve-thread.md` 243〜244 行 | D4「verdict は変えない。…comment ID と理由を、確認結果コメント…と完了報告に書き残し」、D5「レビュアー…で区別しない」 |
| 対象の skill | `.claude/skills/kaji-pr-verify/SKILL.md`（`07c0ec3a`） | 15〜22・24〜71・160〜180・220〜277・284〜369・399〜425・465〜466 行 |
| 包みの不具合 | `draft/design/issue-589-pr-verify-err-file-resolve-thread.md` | bash の誤りで、コマンドが起動しなかった経緯 |
| コマンドの出力 | `kaji_harness/commands/pr.py` 460〜504 行、`docs/cli-guides/github-mode.md` 142〜158 行 | 成功は「one JSON line」、`already_resolved` も成功。終了コードは 0・2・3 で、失敗の理由は stderr |
| スレッド単位の解決 | https://docs.github.com/en/graphql/reference/pulls の `resolveReviewThread`、`kaji_harness/commands/pr_review_thread.py` の `_RESOLVE_MUTATION` | 必須の入力は、スレッドの ID の `threadId`。コメントの単位では解決できない |
| 反論と退行の決まり | `.claude/skills/_shared/rebuttal.md` § 1.2・§ 1.4・§ 4・§ 5 | 残件表の列、「the root comment ID of the thread」、3 つの観点と 5 つの結果区分、「regressions do not belong to an existing thread」 |
| テストと gate の失敗 | `.claude/skills/_shared/verify-gate.md` § 3 | 入力の指摘による失敗は「keep the original ID」。確かめられないものは新しい `Finding N` |
| 無関係な発見 | `.claude/skills/_shared/report-unrelated-issues.md` § Use on the verifying side | 「only record it in the "Observations outside the verdict" field of the verifying side's report」 |
| 合わせる先 | `.claude/skills/kaji-issue-verify-code/SKILL.md`、`kaji-pr-fix/SKILL.md` | 前者の前文・2.1・2.2・1 つの雛形、後者の `## Input` |
| skill の規約 | `docs/dev/skill-authoring.md` § Input section、§ Progressive disclosure and lazy loading | 「Use an `## Input` section instead of `## Arguments`」「Do not copy rule text under a skill」 |
| 先例の設計 | `draft/design/issue-795-refactor-skills-2-skill.md`、`issue-807-refactor-skills-pr-skill.md`、`issue-810-feat-skills-pr-pr.md` | 同じ整理の進め方と、#810 で加えた判定 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの分類と、恒久テストを足す条件 |

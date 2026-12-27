# [設計] PR を作る処理を 1 つのコマンドにまとめ、`kaji-i-pr` を短くする

Issue: #815

## 概要

`kaji-i-pr` の「合格した版の確認 → push → PR の作成 → 作った PR の版の確認 → Issue 本文への記入」を、新しいコマンド `kaji issue create-pr` にまとめる。
skill に残すのは、経路の決定、commit の整理、題名と本文を書くこと、コマンドの実行、結果の報告である。verdict の値と条件は変えない。

以下、「この skill」は `.claude/skills/kaji-i-pr/SKILL.md`、「正本」は `docs/dev/shared_skill_rules.md` の「Auto-close keyword avoidance」を指す。
「レビュー経路」は `pr_requires_code_review` が `true` の場合（dev）、「その他の経路」は `false` の場合（docs、dev-small）を指す。

## 背景・目的

### 現状の問題

Issue の表の ①〜⑥ は、`786b66a6`（作業の開始時点）にもすべて残っている。#814 で、作成先の branch を決める処理が Step 4 の bash に加わった。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1（①）: bash の中で、版の確認・PR の作成・URL の検査・本文の更新をしている行 | 11 | 0 |
| M2（①）: 結果から status を決める場所（Step 1.6 の表、「Handling a failure」、Step 5 の表） | 3 | 1 |
| M3（②）: 受け持つ範囲を説明する節 | 3 | 0（冒頭の 1 段落になる） |
| M4（③）: 全文を読ませる、判断に使わない資料 | 2 | 0 |
| M5（④）: この repo だけに当てはまる記述 | 1 | 0 |
| M6（⑤）: 確かめる前から確認済みの項目 | 1 | 0 |
| M7（⑥）: 完了報告の表の行 | 6 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `786b66a6` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=.claude/skills/kaji-i-pr/SKILL.md
awk '/^```bash/{f=1;next}/^```/{f=0}f' $F \
  | grep -cE 'ls-remote|kaji pr (create|view)|kaji issue (prepare-pr|set-pr-note)|https://github'      # M1: 11
grep -cE '^\| Command result|^> \*\*Handling a failure' $F                                             # M2: 3
grep -cE '^## (When to use|What this skill does not do|Out of scope)' $F                               # M3: 3
grep -cE 'workflow_overview\.md|^2\. \[docs/dev/shared_skill_rules' $F                                 # M4: 2
grep -cF 'apokamo/kaji' $F                                                                             # M5: 1
grep -cF -- '- [x] Existing tests pass' $F                                                             # M6: 1
grep -cE '^\| (Issue|PR|URL|Version|Commit tidy-up|Issue body) \|' $F                                  # M7: 6
wc -lc $F                                                                                              # 参考: 412 行、18,644 バイト
# 関連するテスト: 101 passed。coverage（branch を含む）: issue_prepare_pr.py 88%、issue_body.py 100%
source .venv/bin/activate && pytest -q tests/test_skill_passed_version.py tests/test_skill_pr_note.py \
  tests/test_skill_remote_placeholder.py tests/test_skill_pr_base_large_local.py \
  tests/test_issue_prepare_pr.py tests/test_issue_prepare_pr_large_local.py \
  tests/test_issue_set_pr_note_cli.py tests/test_issue_set_pr_note_large_local.py \
  --cov=kaji_harness.commands.issue_prepare_pr --cov=kaji_harness.commands.issue_body --cov-branch
```

変更後の coverage は、`issue_create_pr` と `issue_body` を対象に測る。lint と型の警告は、`make check` が 0 件を求める。
性能の改善は目的にしないので、実行時間は測らない。

## インターフェース

verdict の値と条件、workflow YAML、判定コメントの記録、context variables は変えない。変わる公開インターフェースは次の 2 つで、Issue が認めている範囲である。

- `kaji issue create-pr` を加える
- `kaji issue prepare-pr` をなくす。まだリリースしていない（CHANGELOG の `[Unreleased]` にある）ので、互換の層も移行の手順も要らない

`kaji issue criteria`、`kaji issue set-pr-note`、`kaji pr create`（gh への転送）、`kaji config default-branch` は残す。

### 入力

```
kaji issue create-pr <issue_id> --worktree <path> --title <text> --body-file <path|->
                     [--base <branch>] [--no-code-review]
```

| 引数 | 内容 |
|---|---|
| `--worktree` | 必須。push する worktree。`gh` もここで動かす。今いる場所から推測すると、main checkout を push しうる |
| `--title` | 必須。PR の題名 |
| `--body-file` | 必須。PR の本文。`-` は標準入力 |
| `--base` | PR の作成先。省くと、設定の `provider.github.default_branch` |
| `--no-code-review` | その他の経路で付ける。合格の記録、完了条件、remote の版、作った PR の版を確かめない |

- 付け忘れたときに確認を省かないよう、確認するほうを既定にする。コマンドは、記録が読めないことや Issue のラベルを理由に、自分で経路を切り替えない。
- repository と remote は設定の `repo` と `git_remote` を使う。skill は `[worktree_dir]` に移ってから実行するので、読む設定は今の PR の作成と同じである。

### 出力

stdout は JSON 1 行。失敗の理由（`Error:`）と次にすること（`Next:`）は stderr に出す。

```json
{"issue": "12", "result": "created", "done": ["criteria", "push", "pr", "pr_line"], "head": "<sha>", "branch": "feat/12", "pr": "gh:42", "url": "https://github.com/o/r/pull/42"}
```

`done` は、終わったことの一覧である。分からない値は `null` にする。

| `done` の値 | 意味 |
|---|---|
| `criteria` | Issue 本文の完了条件のチェックと Design の行が、書かれている（レビュー経路だけ） |
| `push` | `git push` が成功した |
| `pr` | PR ができ、URL が分かった |
| `pr_line` | Issue 本文の NOTE に PR の行がある |

`result` は 1 つの値で段階まで区別できる名前にする。PR の作成前と後の「本文が更新されなかった」は、名前が違う。

| `result` | 場面 | `done` | 終了コード | skill がすること | `Next:` |
|---|---|---|:-:|---|---|
| `created` | すべて終わった | すべて | 0 | `PASS` | なし |
| `invalid_pr_body` | PR の本文の、Issue を閉じる書き方が決まりと違う | なし | 3 | 本文を直して、同じ工程の中で実行し直す | 該当する行と、直し方 |
| `blocked` | 合格した版や完了条件が記録と違う、または読めない。何も書いていない | なし | 3 | `ABORT` | 今の `prepare-pr` と同じ（原因ごと） |
| `issue_not_updated` | PR の作成前に、Issue 本文が更新されなかった | なし | 3 | `RETRY` | 同じコマンドを実行し直す |
| `issue_unconfirmed` | PR の作成前に、Issue 本文の状態が分からない | なし | 3 | `ABORT` | Issue 本文を人が確かめる |
| `not_pushed` | push か upstream の設定の失敗、または push の後の remote が合格した版と違う・読めない。PR は作っていない | `push` は成功したときだけ | 3 | `ABORT` | 下の表 |
| `create_failed` | `gh pr create` の失敗、時間切れ、または出力の最後の行が PR の URL でない | `push` まで | 3 | `ABORT` | 認証と、`kaji pr list --head <branch> --state open` で PR の有無を確かめる（下の「PR ができたか分からないとき」）。`gh` の出力も `Error:` に出す |
| `created_version_unconfirmed` | 作った PR の版が、合格した版と違う・読めない | `pr` まで | 3 | `ABORT` | URL を示し、その PR を閉じてから `--from review-code` で再開する。両方の SHA も出す |
| `created_issue_not_updated` | PR はできたが、Issue 本文は元のまま | `pr` まで | 3 | `PASS` | 後で実行する `kaji issue set-pr-note <id> --pr gh:<n>` |
| `created_issue_unconfirmed` | PR はできたが、Issue 本文の状態が分からない | `pr` まで | 3 | `ABORT` | `kaji issue view` と編集履歴で確かめ、`--from review-poll` で再開する |

- 引数か設定の誤りは、JSON なしの終了コード 2。何も書いていない。
- それ以外の終わり方（JSON がない・読めない、`result` と終了コードが合わない）では、どこまで進んだか分からない。プロセスが途中で止められた場合も含む。以下「結果を読めない」と書く。skill は `ABORT` にし、下の「PR ができたか分からないとき」に従う。
- `create_failed` は「PR がない」とは言わない。時間切れなどでは、PR ができていることがある。これも「PR ができたか分からないとき」に従う。

`not_pushed` の `Next:` は、今の 2 か所の案内を、原因ごとに残す。

| 原因 | `Next:` |
|---|---|
| `git push` の失敗（`done` に `push` なし） | remote の branch と合格した版を比べる。ほかの commit があれば取り込んで `--from review-code`、なければ `--from pr` |
| push の後の、upstream の設定（`git config`）の失敗 | 原因を直して `--from pr` |
| remote を読めない | 原因を直して `--from pr` |
| remote が合格した版と違う | どの commit が push されたかを調べて `--from review-code` |

その他の経路で push が失敗したときは、原因を直して `--from pr` で再開する。

#### PR ができたか分からないとき

結果を読めないときと `create_failed` のとき、skill は次の読み取りだけを行い、その結果を evidence に、当てはまる行の案内を suggestion に書いて `ABORT` にする。コマンドの実行し直しや、PR と本文の変更はしない。

```bash
kaji pr list --head [branch] --state open --json number,url,baseRefName,headRefOid,isCrossRepository
```

fork の PR（`isCrossRepository` が `true`）は数えない。レビュー経路では、`headRefOid` を、`kaji issue read-verdicts [issue_id] --for review` が返す合格した版（`head`）と比べる。

| 分かったこと | suggestion に書く案内 |
|---|---|
| 開いた PR がない | `kaji issue view` で Issue 本文が壊れていないことを確かめ、stderr の原因を直して `--from pr` で再開する |
| PR が 1 つあり、合格した版と同じ（その他の経路では、版は比べない） | PR の URL と作成先。前からあった PR のこともあるので、作成先・題名・本文が正しいかを確かめ、違えば閉じて `--from pr` で再開する。正しければ、Issue 本文を `kaji issue view` と GitHub の編集履歴で確かめる。PR の行がなければ `kaji issue set-pr-note <id> --pr gh:<n>` で書く。その後 `--from review-poll` で再開する |
| PR が 1 つあり、合格した版と違う、または合格した版を読めない | PR の URL と両方の SHA。その PR を閉じて `--from review-code` で再開する（`created_version_unconfirmed` と同じ） |
| 一覧を読めない、または PR が 2 つ以上ある | 読めた PR の URL と、上のコマンド。人がどの行に当たるかを確かめてから再開する |

2 行目は、今の Step 5 の「本文の状態が分からない」ときの案内と同じである。今は PR の番号が分かった後なので要らない「PR の有無と版の確認」だけが、統合によって加わる。見つかった PR を使って自動で先へ進むことはしない（Issue の対象外）。

### 使用例

レビュー経路:

```bash
cd [worktree_dir] && kaji issue create-pr 12 --worktree [worktree_dir] --base main \
  --title "feat: 題名 (#12)" --body-file - <<'BODY'
## 概要
…

Closes #12
…
BODY
```

その他の経路では `--no-code-review` を加える。手で実行するときは `--base` を省く。

### 内部のインターフェース

| 場所 | 変更 |
|---|---|
| `kaji_harness/commands/issue_create_pr.py` | `issue_prepare_pr.py` の名前を変え、`create-pr` の全体の流れを置く。`criteria` もここに残す |
| `kaji_harness/commands/issue_body.py` | `issue.py` の `_set_pr_note` を移し、`set-pr-note` と `create-pr` が共用する。`issue.py` に置いたままでは import が循環する |
| `kaji_harness/providers/`（`base.py`、`github.py`） | `create_pull_request(...)` を加え、PR の URL を返す。失敗、時間切れ、URL でない出力は `GitHubProviderError` にする |
| PR の本文を検査する関数 | 文字列だけを受け取る純粋な関数にする |

## 変更スコープ

- 変える: この skill、上の 4 か所と `issue.py` の振り分け、そのテスト、「影響ドキュメント」の文書。`prepare-pr` の名前だけを引用する skill（`kaji-issue-design`、`kaji-issue-review-code`、`kaji-issue-verify-code`、`_shared/output-language.md`）とコードのコメントは、名前だけを直す
- 変えない: Step 0（#817 で扱う）、ほかの skill の手順、workflow YAML、`kaji close merge`

## 制約・前提条件

- 合格した版だけを PR にする（#800）。GitHub は SHA を条件に PR を作れないので、作成の直前に remote を、作成の後に PR を確かめる
- `gh` は `run_gh` で起動する（#783、`tests/test_gh.py` が検査する）。PR の作成は書き込みなので、時間切れでもやり直さない
- GitHub の設定「Auto-close issues with merged linked pull requests」が無効であることが前提になる。API では確かめられないので、コマンドも検査しない
- この Issue 自身の PR は、main の skill と `kaji` で作られる。新しいコマンドが実際の PR を作るのは、merge の後になる

## 方針

### 全体の構造

```
Before                                             After
skill: prepare-pr を実行 → 表 1 で判定             skill: 題名と本文を書く
skill: git push（その他の経路）                    skill: push の前の確認（commit の本文）
skill: 約 90 行の bash（作成先・remote・           skill: kaji issue create-pr → 表 1 つで判定
       PR の作成・URL・PR の版）→ 説明文で判定     skill: push の後の確認
skill: set-pr-note を実行 → 表 2 で判定
```

### コマンドの流れ

```
引数と設定を読む                          … 失敗: 終了コード 2
PR の本文を検査する                       … invalid_pr_body
レビュー経路:
    合格した版・完了条件・worktree を確かめる … blocked      （今の _plan のまま）
    Issue 本文を更新する                  … issue_not_updated / issue_unconfirmed
    合格した SHA を push し、ls-remote で確かめる … not_pushed （今の _push のまま）
    gh pr create --base B --head <branch>  … create_failed
    PR の head の SHA を合格した版と比べる … created_version_unconfirmed
その他の経路:
    HEAD と branch の名前を読む           … blocked
    git push -u <remote> HEAD              … not_pushed
    gh pr create --base B（--head なし）    … create_failed
PR の行を書く                             … created_issue_not_updated / created_issue_unconfirmed
created
```

- push の直後の確認と、PR の作成の直前の確認は、間に何も入らなくなるので 1 回にまとめる。`ls-remote` の失敗、別の SHA、末尾だけが一致する別の ref を区別する今の比較は保つ。
- `--head` を渡すのはレビュー経路だけ、という今の違いも保つ。渡すと、`gh` は手元の branch を push しない。
- その他の経路は、合格の記録も Issue 本文の完了条件も読まない。

### PR の本文の検査

`Closes #<issue_id>` だけの行がちょうど 1 行あり、残りの行に Issue を閉じる書き方がないことを確かめる。

- 語は、正本の「Push / post-push verification」の正規表現と同じ（`close`・`fix`・`resolve`・`implement` の活用形。大文字と小文字は区別しない。`:` があってもよい）。
- 参照の形は、正本が挙げる 3 つ（`#N`、`owner/repo#N`、Issue の URL）とする。正本の `grep` の例は `#N` だけを探すが、残りの 2 つも GitHub では Issue を閉じる。
- 何も書かないうちに検査する。正本が求める「PR を作る前」を満たし、直して実行し直しても、途中の状態が残らない。
- 決まりは今と同じで、担当が `grep` で行う検査をコマンドが行う。担当の確認に任せないので、直すまで PR はできない。

### commit の本文と、意図しない close の確認

この 2 つは skill に残し、正本の節を示して、時点だけを書く。

- **push の前**: commit の本文を正本の `grep` で確かめる。後で比べるため、開いている Issue の一覧もここで控える。
- **push の後**: 意図しない close がないかを確かめる。省いてよいのは、push を試す前に止まったと分かる場合だけとする。`invalid_pr_body`、`blocked`、`issue_not_updated`、`issue_unconfirmed` と、JSON なしの終了コード 2 である。それ以外は、PR の作成の失敗、push の失敗、結果を読めない場合も、すべて確かめる。push の前に控えた一覧と比べるので、push したかどうかが分からなくても確かめられる。

合格した版の commit に該当する行が見つかったときの、2 つの決まりの食い違いは、Issue の方針のとおり変えない。コマンドは commit の本文を判定に使わない。
正本のとおりに commit を書き換えると、HEAD が合格した版と変わるので、今と同じく `blocked` になり、`--from review-code` で再開することになる。

### skill の構成

| 変更後の節 | 内容 |
|---|---|
| 冒頭 | PR を作る skill であること。gate と完了条件の判定、merge は受け持たないこと（②） |
| Input | 今の表から `git_remote` を外す（skill では使わなくなる）。手で実行するときの引数と決め方は残す |
| Background reading | `commit` の手順（commit の題名の決まり）だけ。正本の節は、使う Step から直接示す（③） |
| Step 0、1、1.5 | 変えない。Step 1.5 の行き先だけ直す |
| Step 2、3（`false` のときだけ） | 変えない（未 commit の変更の確認、`git absorb`） |
| Step 4 | push の前の確認 → 題名と本文を書いてコマンドを実行 → 結果の表 → PR ができたか分からないときの表 → push の後の確認 |
| Verdict output | evidence に、コマンドの JSON、commit の整理の結果、push の後の確認の結果を書く（⑥） |

Step 1.6 の「合格の後に commit・`git absorb`・`git push`・本文の編集で停止を回避しない」という決まりは、Step 4 に残す。

②〜⑥ で残すものと、置き場所:

| | 残すもの | 置き場所 |
|---|---|---|
| ② | 受け持たないこと | 冒頭の 1 段落 |
| ③ | commit の題名の決まり、正本の節 | Background reading、Step 4 |
| ④ | 本文に `Closes [issue_ref]` を 1 行だけ書くこと、ほかに閉じる書き方を入れないこと、検査の時点、リポジトリの設定が前提であること | Step 4 の雛形と、正本への案内を付けた数行。理由の説明は正本に任せる |
| ⑤ | 要約、変更点、文書、テストの結果 | Step 4 の雛形。テストの欄は、確かめた記録（レビューのコメントなど）にある command と結果を書く指示にする。チェック済みの項目は置かない |
| ⑥ | 作った PR、版、本文の更新の結果 | verdict の evidence に写す JSON の `pr`・`url`・`head`・`result` |

①〜⑥ のうち、整理せずに残すものはない。

### 今と変わる細部

結果と status は変わらないが、次の点が変わる。

| 点 | 今 | 変更後 |
|---|---|---|
| 題名と本文を書く時点 | push の後 | push の前 |
| 手で実行したときの `gh pr create` の時間制限 | なし（workflow の中は 60 秒） | 常に 60 秒 |
| remote の名前（その他の経路の push） | 渡された `git_remote` | 設定の `git_remote`（渡される値の元。レビュー経路は今もこちら） |
| 設定が誤っているとき | PR の作成の直前に止まることがある | 最初に止まる |

### 手順

1. 残したい動作のテストを `create-pr` に向けて書き、失敗を確かめる
2. `_set_pr_note` を移す（動作は同じ。`set-pr-note` の今のテストで確かめる）
3. provider に PR の作成を加え、`prepare-pr` を `create-pr` に置き換える
4. この skill を書き換え、bash を実行していたテストを消す
5. 文書と、ほかの場所にある名前を直し、`git grep -nE 'prepare[-_]pr'` で残りを確かめる（過去の設計書は除く）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化したこと |
|---|---|---|---|
| この skill を整理すること | 実施する | Issue「重要判断」。保守者の委任（#710 のコメント「段階 4 の残りの進め方」、2026-12-27） | なし |
| 決まった処理をコードに移すこと | コマンドに移す | #710「到達したい状態」（段階 2 は保守者の承認）。この skill への適用は、Issue に書かれた AI の仮定 | 処理の境界を「コマンドの流れ」に書いた |
| コマンドのまとめ方 | 1 つにまとめる | Issue「方針」の第一の案 | `kaji issue create-pr`。`--no-code-review` で確認を省く |
| `prepare-pr` を残すか | なくす | 設計に任されている（Issue「方針」）。AI の仮定。根拠: 未リリースで、単独の用途がなく、残すと同じ確認の入り口が 2 つになる。review-design と review-code が確かめる | `criteria` と確認の処理は残す |
| `set-pr-note` | 残して処理を共用する | Issue「方針」、方針の確認の往復 1 | 共用する関数を `issue_body.py` に移す |
| 結果の名前と `done` | 段階を名前で区別する | 方針の確認の「設計への申し送り」。名前は AI の仮定（リリース前なら変えられる）。review-design が確かめる | 「出力」の 2 つの表 |
| 結果を読めないときの扱い | `ABORT` にし、PR の有無を調べて、今と同じ復旧の案内を出す。push の後の確認は省かない | Issue の完了条件（push の後の確認、作成後の復旧の案内）と、今の Step 5。調べ方は AI の仮定。verify-design と review-code が確かめる | 「PR ができたか分からないとき」。書き込みと自動の再利用は加えない |
| PR の本文の検査をコマンドで行うこと | 決まりは変えず、行う主体だけ変える | Issue の完了条件「直すまで PR を作らない」と正本。コマンドに置くことは AI の仮定。根拠: 文字列だけで決まる。review-code が確かめる | 3 つの参照の形を対象にした |
| commit の本文の扱い | 判定を増やさない | Issue「方針」 | 確認は skill に残し、コマンドは判定しない |
| 経路の決め方 | `pr_requires_code_review` で決め、コマンドは切り替えない | Issue「方針」、#800 | 確認するほうを既定にした |

未決の、後から変えにくい判断はない。コマンドはリリース前で、verdict、保存する記録、Issue 本文の書式は変えない。

## テスト戦略

### 変更タイプ

実行時コードの変更（動作を変えない整理）と、skill・文書の変更。

### 今のテストで動作を保証できるか

- 版と完了条件の確認、Issue 本文の更新、push: `tests/test_issue_prepare_pr.py` が、実際の git repository と偽の provider で確かめている（coverage 88%。抜けているのは `criteria` の入り口（別プロセスのテストが通る）、未チェックの項目が残る場合、`ls-remote` の失敗）。`create-pr` に向け直し、期待値は `result` の名前だけを変える
- PR の作成の前後: SKILL.md の bash を実行するテストだけが確かめている。bash がなくなるので、同じ入力と結果をコマンドのテストに移す。これが、変更の前後をつなぐ bridging test になる

| 今のテスト（bash を実行） | 移す先で確かめること |
|---|---|
| `test_pr_is_created_at_the_passed_version` | 順序（remote の確認 → 作成 → PR の確認）、`--base`、`--head`、設定した remote |
| `test_pr_is_not_created_unless_the_remote_is_confirmed`（4 例） | 別の SHA、branch がない、失敗、末尾だけが一致する ref のどれでも、PR を作らない |
| `test_a_pr_stops_unless_its_version_is_confirmed`（3 例） | URL と合格した SHA が出る。PR の行を書かない |
| `test_other_routes_create_the_pr_as_before` | 合格の記録がなくても作る。`--head` を渡さない |
| `test_pr_goes_to_the_default_branch_given_by_the_workflow` | 両方の経路で、渡した作成先を使う |
| `test_skill_pr_base_large_local.py`（3 例） | `--base` を省くと設定の値（なければ `main`）。設定が誤っていれば `gh` を呼ばずに止まる |
| `test_step5_*`（`test_skill_pr_note.py`） | 作成の後の Issue 本文の 3 つの状態と `result` |
| `test_i_pr_skill_uses_git_remote_placeholder` | 設定した remote（`origin` 以外）に push する。両方の経路 |

### Small テスト

- PR の本文の検査: 正しい本文。必要な行がない、2 行ある、番号が違う（`#12` に対する `#120`）。別の Issue を閉じる書き方が、3 つの参照の形、大文字、`:` 付きで混ざる。`#<N>` のような置き換えた書き方と、`prefix #12` のように語の一部だけが同じものは通る
- provider の PR の作成: `gh` に渡す引数と標準入力、作業ディレクトリ。最後の行から URL を取ること。0 以外の終了、URL でない出力、時間切れがエラーになり、やり直さないこと

### Medium テスト

実際の git repository（bare の remote を含む）と偽の provider で確かめる。

- 完了条件に並ぶ場合のすべてで、`result`、終了コード、`done`、`Next:` の要点、PR を作ったかどうか、Issue 本文が、「出力」の表のとおりになる
- 途中で失敗した後に同じコマンドを実行すると、最後まで進む（`create_failed` の後、`issue_not_updated` の後）
- PR の行、完了条件のチェック、Design の行のほかは、Issue 本文が 1 文字も変わらない
- `invalid_pr_body` では、Issue 本文、remote、PR のどれも変わらない
- skill が push の後の確認を省く `result` の一覧が、上のすべての場合を実行して `git push` を試さなかった `result` と、過不足なく一致する
- skill の取り決め（文章の照合は最小限にする）: コマンドが返す `result` の全部に、skill の表で動きが決まっている。`PASS` になるのは `created` と `created_issue_not_updated` だけで、`RETRY` は `issue_not_updated` だけである。結果を読めないときは `ABORT` で、案内に `kaji issue view`、編集履歴、`--from review-poll` がある（今の `test_step5_aborts_when_the_outcome_is_unknown` を引き継ぐ）。雛形に `Closes [issue_ref]` が 1 行だけあり、確認済みの項目がない

### Large テスト

- `large_local`: 今の `test_issue_prepare_pr_large_local.py` を広げ、`criteria` → 判定コメント → `create-pr` を、別プロセスの `kaji` と代わりの `gh` で通す。その他の経路と、`--base` を省いた場合、設定が誤っている場合も、ここで確かめる
- `large_local`（結果を読めない場合）: 代わりの `gh` が、親の `kaji` を強制終了する。どの場合も stdout に JSON がなく、remote は合格した版になっている（push の後の確認が要る状態）ことを確かめたうえで、skill に書いたコマンドをそのまま実行する

  | 強制終了する時点 | 確かめること |
  |---|---|
  | PR を作る前（`gh pr create` の開始時） | 一覧が空になる。`create-pr` を実行し直すと `created` になる |
  | PR を作った直後 | 一覧に PR の URL と版が出て、`read-verdicts --for review` の `head` と一致する。`set-pr-note` で PR の行だけが加わる |
  | NOTE の更新中（本文を書いた後） | 一覧に PR が出る。`set-pr-note` は `unchanged` で、本文は壊れていない |
- `large_forge`（実際の GitHub API）は加えない。PR を作るテストには使い捨てのリポジトリが要り、このプロジェクトにはない。`kaji` の本物のリポジトリでは、消せない PR が残る。使う `gh` の操作（`pr create`、`pr view`、`issue view`、`issue edit`）は今と同じで、変わるのは本文を標準入力で渡すことだけである（`gh pr create --help` で確かめた）。実際の PR は、Issue の「ワークフロー完了後の確認項目」で確かめる

### 変更に固有の検証

- `make check`、`make verify-docs`
- 「ベースライン計測」の M1〜M7 を測り直す
- 「②〜⑥ で残すものと、置き場所」の表と、書き換えた skill を 1 行ずつ照合する

## 影響ドキュメント

文書は日英の両方を直す。

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選定がない |
| docs/ARCHITECTURE.md | あり | モジュールの名前と、`prepare-pr` への言及 |
| docs/dev/shared_skill_rules.md | あり | `/kaji-i-pr` の責務、`prepare-pr` への言及。PR の本文の検査を `create-pr` が行うこと（決まりと時点は変えない） |
| docs/dev/development_workflow.md、docs/dev/workflow_completion_criteria.md、docs/dev/skill-authoring.md、docs/dev/docs_maintenance_workflow.md | あり | `prepare-pr` と、PR を作るコマンドへの言及 |
| docs/concepts/ai-docs-management.md | あり | `prepare-pr` への言及 |
| docs/reference/configuration.md | あり | 手で実行した `/kaji-i-pr` が、`kaji config default-branch` を使うという記述 |
| docs/cli-guides/github-mode.md | あり | § 2.1.2 を `create-pr` の使い方と結果の一覧（正本）に書き換える。結果を読めないときの確かめ方と再開のしかたも書く。`set-pr-note` の「使う場面」も直す |
| docs/guides/git-commit-flow.md | あり | PR を作るコマンドの例 |
| AGENTS.md | なし | skill の名前と入り口は変わらない |
| CHANGELOG.md | あり | #800 の未リリースの項目を、`create-pr` に合わせて直し、この変更を書く |

この skill の節を名前で指す文書は、`development_workflow.md` の「Step 0」だけで、Step 0 は変えない。§ 2.1.2 の見出しが変わるので、そこへのリンクは `make verify-docs` で確かめる。
新しい恒久文書は要らない。

## 参照情報（Primary Sources）

| 情報源 | URL / path | 根拠（引用・要約） |
|---|---|---|
| Issue #815 と、方針の確認のコメント | `kaji issue view 815 --comments` | 残すもの、完了条件、「`not_updated` は、PR を作る前なら `RETRY`、作った後なら `PASS`。…結果から区別できるようにする」 |
| 今の処理 | `.claude/skills/kaji-i-pr/SKILL.md` Step 1.6・4・5（`786b66a6`） | 結果ごとの status と再開のしかた |
| 今のコマンド | `kaji_harness/commands/issue_prepare_pr.py`、`issue.py` の `_set_pr_note`、`issue_body.py` | 確認の順序、`_push` の `ls-remote` の比較、本文の 3 つの状態 |
| `gh` の起動 | `kaji_harness/gh.py` | `WRITE` は「GitHub では済んでいるかもしれないので、やり直さない」。`FORWARD` は workflow の中だけ時間を制限する |
| Issue を自動で閉じる語の正本 | `docs/dev/shared_skill_rules.md`「Auto-close keyword avoidance」 | 検査の時点（Before push / After push）、正規表現、参照の 3 つの形、設定が前提であること |
| GitHub Docs: Linking a pull request to an issue | https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue | 「KEYWORD OWNER/REPOSITORY#ISSUE-NUMBER」の形も閉じる。「The keywords can be followed by colons or in uppercase」 |
| `gh pr create` | https://cli.github.com/manual/gh_pr_create （手元の 2.100.0 の `--help` で確認） | 「Use `--head` to explicitly skip any forking or pushing behavior」「`-F, --body-file` … use "-" to read from standard input」「Upon success, the URL of the created pull request will be printed」 |
| 後方互換の方針 | `docs/adr/008-no-backward-compat-layer.md` | 互換の層を書かない |
| テストの決まり | `docs/dev/testing-convention.md` | サイズの定義。「No sandbox provided」は省く理由として認められる |

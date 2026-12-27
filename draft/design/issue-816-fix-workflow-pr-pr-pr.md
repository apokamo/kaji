# [設計] PR の工程が扱う PR を、1 つの決め方で決める

Issue: #816

## 概要

どのリポジトリのどの PR を扱うかを、`kaji close merge` の決め方にそろえ、コードの 1 か所に置く。harness、`review-poll`、3 つの skill（`kaji-review`、`kaji-pr-fix`、`kaji-pr-verify`）、`kaji close merge` がこれを使い、1 つに決まらなければ止まる。

行番号と引用は `1bcfa9b1` のもの。

## 背景・目的

### Observed Behavior（OB）

同じ PR を続けて扱う工程の間で、決め方が 4 通りある（Issue の表のとおり）。`gh` を代役にし、設定の `repo` を `example/app`、git remote を `someone/fork`、Issue を 12 にして、`KAJI_PR_ID` なしで `review_poll_entry.main()` を実行した結果:

```text
gh pr list --search 12 --json number,headRefName,headRefOid --jq .[0] --repo example/app
  → {"number":901,"headRefName":"feat/900", ...}
gh pr view 901 --json commits --jq .commits[-1].committedDate --repo example/app
codex_review_poll に渡った引数: --pr 901 --owner someone --repo fork --head-sha bbbb…
```

1 回の実行で、2 つの誤りが見える。

1. Issue 番号の文字列検索で、別の branch（`feat/900`）の PR 901 を選ぶ
2. PR は設定の `repo` で探したのに、レビューは git remote のリポジトリ（`someone/fork`）で読む

### Expected Behavior（EB）

レビュー・修正・確認・merge のどの工程も、同じ PR（リポジトリと番号の組）を扱う。

- リポジトリは `[provider.github] repo`。`docs/reference/configuration.md` は「Setting it keeps the write target stable even when the worktree's git remote points at a fork」と説明している
- 番号の決め方は、`docs/cli-guides/issue-close.md` の「Which PR」と同じ。レビュー・修正・確認の工程は、開いた PR だけを受け付ける
- 決まらなければ、先頭を選ばずに止まり、候補と `kaji issue set-pr-note` を示す

## 再現手順

1. 前提: branch `feat/12` の Issue 12 と、本文で `12` に触れている別の branch の開いた PR 901。git remote は、設定の `repo` と違うリポジトリを指す
2. 操作: `KAJI_PR_ID` が渡されない状態で `kaji pr review-poll` を実行する
3. 観測: 上の OB のとおり、PR 901 を、remote のリポジトリで見張る

## 根本原因

- **なぜ**: PR を決める処理が共通の部品になっておらず、使う場所ごとに書かれている。harness が番号を渡せなかったときの代わりの探し方は、「branch が一致する」「1 つに決まる」を確かめずに `.[0]` を取る。#721 は merge する側だけに正しい決め方を入れた
- **いつから**:

| 箇所 | 入った時点 |
|---|---|
| `review-poll` の文字列検索と、remote から求める `owner/repo` | `9cb6f497`（2026-05-28）。PR の問い合わせ先は `224f6984`（#783）で設定の `repo` になり、レビューの取得先だけが remote に残った |
| `kaji-review` の文字列検索 | `review` skill を作った `44ecf48b`（2026-05-15） |
| harness の branch 名での検索 | `d8bdac0f`（2026-05-10） |

- **同じ原因のほかの箇所**: `kaji_harness/`、`.claude/skills/`、`docs/` を `pr list`、`--search`、`headRefName`、`resolve_pr_context`、`KAJI_PR_ID` で調べた

| 箇所 | 扱い |
|---|---|
| `providers/github.py` の `resolve_pr_context`（harness） | 直す。NOTE を見ず、fork の同じ名前の branch の PR も選ぶ |
| `scripts/review_poll_entry.py`、3 つの skill | 直す |
| `scripts/run_watched.py` の `_has_worktree_or_pr` | PR を選ばず、開いた PR があるかだけを見る。意味を変えない |
| `issue_close.py` の `cleanup` | 同じ branch に開いた PR が残っていないかを見る。変えない |
| `kaji-i-pr` の `kaji pr list --head <branch>` | PR の作成に失敗したとき、人が状態を見るための案内。変えない |
| `docs/operations/release/admin-setup.md` | リリースの手順で、Issue の PR ではない。変えない |

## インターフェース

### 入力

新しい読み取り専用のコマンドを 1 つ加える。

```bash
kaji issue resolve-pr <issue_id>
```

- `<issue_id>` は、ほかの `kaji issue` のコマンドと同じ形（`12`、`gh:12`）
- Issue 本文の NOTE と、設定の `repo` の PR だけを読む。branch 名、PR の番号、リポジトリは引数にしない

### 出力

| 結果 | 標準出力 | 標準エラー | 終了コード |
|---|---|---|---|
| 開いた PR が 1 つに決まった | JSON 1 行 `{"issue": "12", "pr_id": "42", "pr_ref": "gh:42", "url": "https://github.com/…/pull/42"}` | なし | 0 |
| 決まらない、開いた PR がない、NOTE の PR が別の branch か fork のもの | なし | 理由、branch の候補の番号と状態（なければ `none`）、`kaji issue set-pr-note` での指定のしかた | 3 |
| NOTE の PR を読めない（番号が存在しない、Issue の番号である、通信の失敗） | なし | 失敗した `gh` の内容と、上と同じ候補と指定のしかた | 3 |
| NOTE が読めない（branch が分からない、行が重複している、など） | なし | 読めない行。branch を信用できないので候補は出さない | 3 |
| そのほかの、GitHub からの取得の失敗 | なし | 失敗した `gh` の内容 | 3 |
| 引数か設定の誤り | なし | 理由 | 2 |

- `pr_id` と `pr_ref` は、harness が渡す context variables と同じ名前と形にする。skill は、どちらから得ても同じに扱える
- 「候補がない」と「取得に失敗した」は、標準エラーの文で区別する。呼び出す側の動作はどちらも `ABORT` なので、終了コードは分けない

既存の動作で変わるもの:

| 対象 | 変更前 | 変更後 |
|---|---|---|
| harness が渡す `pr_id` / `pr_ref` | branch の開いた PR が 1 つのときだけ | 共通の決め方で決まった開いた PR。決まらなければ、今と同じに警告を出して渡さない |
| `review-poll` の PR | `KAJI_PR_ID`、なければ文字列検索 | 常に共通の決め方。`KAJI_PR_ID` は読まない |
| `review-poll` のレビューの取得先 | `KAJI_GIT_REMOTE` の remote の `owner/repo` | 設定の `repo`。`KAJI_GIT_REMOTE` は読まない |
| `kaji close merge` | — | 決まる PR と、止まる条件は同じ。止まった理由の文は、共通の言い方になり、NOTE の PR が誤っているときに候補と指定のしかたが加わる |
| `run_watched.py` の `plan`（worktree がなく、同じ branch に開いた PR が 2 つ以上ある Issue） | `GitHubProviderError` で `plan` 全体が終了コード 3 になる | 開いた PR がある Issue として、その Issue だけを除外する。取得に失敗したときは、今と同じに `plan` 全体が終了コード 3 になる |

verdict の値、workflow YAML、承認の証跡の形、`KAJI_PR_ID` / `KAJI_PR_REF` を渡すこと（自作の step が使える）は変えない。

### 使用例

```console
$ kaji issue resolve-pr 12
{"issue": "12", "pr_id": "42", "pr_ref": "gh:42", "url": "https://github.com/example/app/pull/42"}

$ kaji issue resolve-pr 12     # 同じ branch に開いた PR が 2 つあり、NOTE に PR の行がない
Error: cannot decide which pull request to use (on the branch: #42 OPEN, #43 OPEN). If one of them
is the right one, name it with `kaji issue set-pr-note <issue_id> --pr <pr_number>`
$ kaji issue set-pr-note 12 --pr 42
$ kaji run <workflow> 12 --from review-poll     # PR 42 で進む

$ kaji issue resolve-pr 12     # NOTE が、別の branch の PR を指している
Error: PR #901 in the NOTE is not from branch feat/12 of this repository (head: feat/900; on the branch:
#42 OPEN). If one of them is the right one, name it with `kaji issue set-pr-note <issue_id> --pr <pr_number>`
```

## 制約・前提条件

- `choose_target` の判定は変えない。`tests/test_issue_close.py` の表が、今の結果を固定している
- PR を作る前の工程は止めない。NOTE がない時点（`start` の前）でも、新しい警告を出さない
- `gh` の時間制限とやり直し（#783）は、provider の読み取りを使うことで保つ
- `review-poll` は、GitHub からの取得に失敗すると今と同じに例外で終わり、harness が step の失敗にする。PR が決まらない場合は `ABORT` の verdict を出す
- git の fetch と push に使う remote の選び方は変えない
- NOTE の worktree と branch の行が読めない Issue では、レビュー・修正・確認も止まる。`kaji close merge` は今もこの条件で止まり、`_shared/worktree-resolve.md` も NOTE を前提にしているので、新しい前提ではない
- Step 0（provider の確認）と、3 つの skill のほかの手順は変えない（Issue の「スコープ境界」）
- 古い関数や環境変数の読み取りを、互換のために残さない（ADR 008）

## 変更スコープ

| パス | 変更 |
|---|---|
| `kaji_harness/pull_request_target.py`（新規） | 共通の決め方 |
| `kaji_harness/errors.py` | 決まらないことを表すエラー（`HarnessError` の派生） |
| `kaji_harness/issue_close.py` | 共通の処理を呼ぶ。`choose_target`、`_find_target`、`_require_head_branch` を移す |
| `kaji_harness/providers/base.py`、`github.py`、`models.py` | `resolve_pr_context` を `has_open_pull_request` に置き換える。`PRContext` の説明を実際の形（`gh:42`）に直す |
| `kaji_harness/runner.py` | 共通の処理で `PRContext` を作る |
| `kaji_harness/scripts/run_watched.py` | `has_open_pull_request` を呼ぶ |
| `kaji_harness/scripts/review_poll_entry.py`、`commands/pr.py`（コメント） | 共通の処理を使い、取得先を設定の `repo` にする |
| `kaji_harness/commands/issue.py` | `resolve-pr` |
| `.claude/skills/kaji-review`、`kaji-pr-fix`、`kaji-pr-verify`、`kaji-review-poll` の `SKILL.md` | PR の決め方の部分だけ |
| テスト、文書、`CHANGELOG.md` | 「テスト戦略」「影響ドキュメント」のとおり |

## 方針

### 1. 共通の処理（`pull_request_target.py`）

`issue_close.py` にある 3 つの関数を移し、その上に、開いた PR だけを受け付ける入口を 1 つ置く。

```text
find_target(provider, note):                # merge が使う。止まる条件は今の _find_target と同じ
    on_branch = list_branch_pull_requests(note.branch)      # 候補を先に読む
    noted = NOTE に PR の行があれば view_pull_request(番号)
            （読めなければ、候補と指定のしかたを足した GitHubProviderError）
            （head が NOTE の branch でない、または fork なら、候補と指定のしかたを示して止まる）
    return choose_target(noted, on_branch)

resolve_open_pull_request(provider, issue_id):   # レビューの側が使う
    note = read_worktree_note(view_issue(issue_id).body, issue_id)   # 読めなければ止まる
    target = find_target(provider, note)
    target が OPEN でなければ止まる（番号、状態、branch を示す）
    return target
```

- 決まらないことは 1 つのエラーの型で表し、取得の失敗（`GitHubProviderError`）と分ける
- 今の `_find_target` は、NOTE の PR を先に確かめるので、候補を知らないまま止まる。`kaji issue set-pr-note` は書く番号の branch を確かめないので、番号の打ち間違いで実際に起こる。候補を先に読めば、選ばずに止まることを保ったまま、正しい番号を示せる。「候補と指定のしかた」の文は `choose_target` の今の文と共通にし、3 つの停止で同じものを使う
- 番号が存在しない場合と通信の失敗は、`gh` がどちらも終了コード 1 で返す（`Could not resolve to a PullRequest with the number of 816`）。文面では見分けず、どちらも取得の失敗のまま、候補を足して示す
- `cleanup` と `finish` は、`merge` が出力した番号を受け取って branch を確かめるだけで、PR を選ばない。今の文のまま残す
- `CloseSession.run` は `HarnessError` を報告に変え、固有の `resume` がなければ段階の既定を使う。移した関数は今も固有の `resume` を持たないので、エラーの型が変わっても、`merge` と `cleanup` の `resume` は同じである
- `list_branch_pull_requests` は、設定の `repo` だけを読み、fork と、件数の上限に達した応答を除いている。ここに条件を足さない

Issue の例ごとの結果:

| 例 | `resolve_open_pull_request` | `kaji close merge` |
|---|---|---|
| 別の branch の PR が Issue の番号に触れている | 候補に入らない | 同じ |
| NOTE の PR が開いていて、ほかにも開いた PR がある | NOTE の PR | 同じ |
| NOTE になく、開いた PR が 2 つ | 止まる | 止まる |
| NOTE になく、開いた PR が 1 つだけ | その PR | 同じ |
| NOTE になく、開いた PR と merge 済みの PR が 1 つずつ | 止まる | 止まる |
| 上の 2 つの「止まる」で、NOTE に開いた PR を指定した | 指定した PR | 同じ |
| NOTE の PR が merge 済みで、開いた PR がある | 止まる | 止まる |
| fork の同じ名前の branch の PR だけがある | 止まる | 止まる |
| 開いた PR がなく、merge 済みの PR が 1 つ | 止まる（開いていない） | merge 済みとして続く（今と同じ） |
| NOTE の PR が、別の branch か fork のもの、または存在しない番号で、branch に開いた PR がある | 止まり、branch の PR を候補に示す | 止まり、同じ候補を示す |
| 上の状態から、NOTE に候補の PR を指定し直した | 指定した PR | 同じ |

### 2. harness（`runner.py`）

```text
has_open_pull_request(branch) が偽 → None（警告なし）
真 → resolve_open_pull_request(provider, issue_id) から PRContext を作る
決まらない、または取得に失敗 → 今と同じ警告を出して None
```

- 先に有無だけを見るのは、PR を作る前の工程を変えないためである。問い合わせは今と同じ 1 回で済み、NOTE がまだない時点でも警告が出ない。いつも NOTE から読むと、`start` の前の工程で毎回「NOTE が読めない」という警告が出る
- PR ができた後の step では、問い合わせが 1 回から 3〜4 回に増える。実測で合わせて 2 秒ほどで、step の時間に対して小さい
- 渡されなかった場合も、step の側が同じ決め方で調べ直す。一時的な失敗なら正しい PR に決まり、決まらない状態なら `ABORT` になる

`has_open_pull_request` は、今の `resolve_pr_context` の問い合わせ（`gh pr list --head <branch> --state open`）の結果が空でないかを返す。取得に失敗したときは、今と同じに `GitHubProviderError` を送出する。fork の PR も、今と同じに数える。harness では fork だけの場合に次の処理へ進み、警告を出して渡さない。

`run_watched.py` の `_has_worktree_or_pr` が見るのは「開いた PR があるか」で、この意味は変えない。`GitHubProviderError` は `RuntimeError` の派生で、`_has_worktree_or_pr` が捕捉する `(HarnessError, OSError, ValueError)` に入らないため、結果は次のようになる。

| worktree がない Issue の状態 | 今 | 変更後 |
|---|---|---|
| 開いた PR が 0 件 | ない（計画に入れる） | 同じ |
| 1 件 | ある（除外する） | 同じ |
| 2 件以上 | 例外が `plan` の外まで伝わり、全体が終了コード 3 | ある（その Issue だけを除外する） |
| 取得に失敗した | 例外が `plan` の外まで伝わり、全体が終了コード 3 | 同じ |

2 件以上で止まっていたのは、PR を 1 つに決めるための関数を、有無の確認に使っていたからである。有無の答えは「ある」なので、これに合わせる。取得の失敗は有無が分からない状態なので、捕捉する例外は変えず、ほかの Issue の計画を進めない今の動作を保つ。

### 3. `review-poll`

1. worktree の設定から provider を作り、`resolve_open_pull_request` を呼ぶ。決まらなければ、理由を入れた `ABORT` を出す。`suggestion` には、理由が示す方法で直してから `kaji run <workflow> <issue_id> --from review-poll` で再開することを書く
2. 決まった PR の番号と head SHA、設定の `repo` を分けた `owner` / `name` を polling に渡す。`owner/name` の形でなければ `ABORT` にする
3. head の commit の日時の取得は、今のまま残す

`KAJI_PR_ID` を読まないのは、渡されたかどうかで動作が分かれる経路をなくすためである。harness も同じ決め方なので、結果は変わらない。remote の URL を読む処理（`parse_remote_url`）は使う場所がなくなるので消す。承認の証跡の `repository` と `url` は、どちらも設定の `repo` のものになり、merge のときの照合と同じリポジトリを指す。

### 4. skill

3 つの skill の「PR を決める」部分を、次の内容にそろえる。英語は文案で、意味が同じなら実装で語を整えてよい。

> **Identify the PR**: use `[pr_id]` and `[pr_ref]` from the context variables. If they are not there, run `kaji issue resolve-pr [issue_id]` and take both from its JSON. If the command fails, return `ABORT` with its stderr in `evidence`. Do not look for a PR in any other way.

- 決め方の条件、`kaji pr list`、`.[0]` は skill に書かない
- `kaji-review` は、入力の表に `pr_id` / `pr_ref` を足し、渡された番号を使うようにする。`pr_ref` の表示は `#42` から、ほかの skill と同じ `gh:42` になる
- `kaji-pr-verify` の「Resolution rules」にある、探し方と内部の関数名の説明を消す
- `kaji-review-poll` は、環境変数の表から `KAJI_GIT_REMOTE` と `KAJI_PR_ID` を除き、`ABORT` の条件を直す

### 5. 文書

決め方の説明の正本は、`docs/cli-guides/github-mode.md`（日英）に作る節「2.1.3 Which PR a workflow uses: `kaji issue resolve-pr`」に置く。`kaji close` だけの説明ではなくなるためである。`issue-close.md` の「Which PR」は、見出し（リンク先になっている）を残し、正本への案内と、merge だけの違い（merge 済みの PR も受け付ける）だけにする。

### 試した結果

共通の処理と同じ順の処理を、今ある関数で組み、実際の GitHub で読み取りだけ試した。

| Issue | 状態 | 結果 | 時間 |
|---|---|---|---|
| #814 | NOTE の PR #822 が merge 済み | #822 に決まるが、開いていないので止まる | 1.6 秒 |
| #816 | PR を作る前 | 候補なしで止まる（`on the branch: none`） | 1.0 秒 |
| #710 | NOTE がない | NOTE が読めないことを示して止まる | 0.7 秒 |
| #816 を harness の最初の確認で見る | PR を作る前 | 「ない」。NOTE は読まない | 0.5 秒 |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 番号の決め方 | `kaji close merge` にそろえる | 今の仕様（#721、`issue-close.md` の「Which PR」）。ほかの工程に広げることは、Issue の「重要判断」が AI の仮定としている（後から変えられる） | 関数を移して共用し、レビューの側は開いた PR だけを受け付ける |
| 扱うリポジトリ | 設定の `repo` | Issue の「期待される挙動」、`configuration.md` | `review-poll` は remote の URL を読まない |
| 決め方を置く場所 | skill ではなくコード | Issue の「方針」、#710 の「到達したい状態」、ADR 008 の決定 3（skill を跨ぐ契約はコードに置く） | 1 つのモジュールと、読み取り専用のコマンド |
| コマンドの名前と出力 | `kaji issue resolve-pr`、`pr_id` / `pr_ref` を持つ JSON | AI の仮定。NOTE を扱う `set-pr-note` と同じ group に置き、context variables と名前をそろえる。まだリリースしていないので変えられる。`review-design` と `review-code` で確かめる | 引数は Issue の番号だけ |
| `review-poll` が `KAJI_PR_ID` を読まない | 常に共通の決め方を使う。番号を環境変数で指定していた人は、NOTE での指定に替える | AI の仮定。Issue の「harness が渡す番号、`review-poll`、skill のどれもがそれを使う」に合い、経路が 1 つになる。戻すのは容易。`review-code` で確かめる | 同じ番号になることを、共通の表のテストで確かめる |
| harness が先に PR の有無を見る | PR を作る前の工程の問い合わせと警告を変えない | Issue の「PR を作る前の工程は、今までどおり進む」と、#815 のコメントの申し送り。方法は AI の仮定。`review-code` で確かめる | `resolve_pr_context` を `has_open_pull_request` に置き換え、`run_watched.py` と共用する |
| `plan` で、開いた PR が 2 つ以上ある Issue の扱い | その Issue だけを除外する。取得の失敗では、今と同じに全体を止める | 意味を変えないことは #815 のコメントの申し送り。2 件以上を「ある」とすることは AI の仮定（有無の答えとして正しく、戻すのは容易）。`review-code` で確かめる | 捕捉する例外は変えない |
| NOTE の PR が誤っているときの案内 | 選ばずに止まり、branch の候補と指定のしかたを示す | Issue の「決まらないときは、先頭を選ばずに止まり、候補と決め方を示す」 | 候補を先に読む。取得の失敗とは型を分けたままにする |
| 決め方の説明の場所 | `github-mode.md` の新しい節 | Issue の完了条件（1 か所）。場所は AI の仮定。`review-code` で確かめる | `issue-close.md` は案内と違いだけにする |

未決の、後から変えにくい判断: なし。Issue の「重要判断」と #815 の「方針の確認」のコメントに照らして確かめた。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコードの変更（skill と文書の変更を含む）。

### 再現テスト（修正前に失敗すること）

1. `KAJI_PR_ID` がなく、別の branch の PR 901 が文字列検索に当たる状態で `review-poll` を動かす。Issue の branch の PR を見張る（修正前は 901）
2. 設定の `repo` と git remote が違う状態で `review-poll` を動かす。polling に、設定の `owner/repo` が渡る（修正前は remote のもの）

`tests/test_review_poll_entry.py` の `test_every_query_goes_to_the_configured_repo` は、今の誤った取得先を固定しているので、2 の期待値に直す。

### Small テスト

- `choose_target` の今の表は、import 元とエラーの型だけを変えて残す。結果が変わらないことの確認になる
- `resolve_open_pull_request`: 決まった PR が merge 済みなら止まる。NOTE の PR が、別の branch か fork のものなら止まり、文に候補の番号と状態、指定のしかたが入る（候補がなければ `none`）。NOTE の番号を読めないときは `GitHubProviderError` のままで、文に同じ案内が入る。NOTE の行の重複、壊れた PR の行、NOTE がない場合に止まる。取得の失敗は、決まらないこととは別のエラーになる
- harness: 開いた PR がなければ、NOTE を読まず、警告も出さずに `None`。取得の失敗と、決まらない場合は、警告を出して `None`。それ以外の例外は今と同じに握りつぶさない
- `has_open_pull_request`: 0 件は偽、1 件と 2 件は真、取得の失敗は `GitHubProviderError`
- `run_watched.py` の `plan`: 開いた PR が 2 件の Issue は除外され、ほかの Issue の計画は出る（修正前は終了コード 3）。取得に失敗したときは、終了コード 3 で、計画を出さない（今の動作の固定）
- `review-poll`: 決まらないときの `ABORT` に、候補と指定のしかたが入る。設定の `repo` が `owner/name` でなければ `ABORT`
- 3 つの skill が `kaji issue resolve-pr` を使い、`kaji pr list` を含まない。skill の本文は agent が実行する手順で、元の不具合もここにあったので、恒久のテストにする

### Medium テスト

- **決め方がそろっていること**: 「方針 1」の表の例を 1 つのパラメータ表にし、同じ GitHub の状態（`tests/issue_close_helpers.py` の `gh` の代役）に対して、harness、`review-poll`、`kaji issue resolve-pr`、`kaji close merge` の結果を比べる。代役には、`--state` の絞り込みと、`review-poll` が使う応答を足す
- **指定してからの再開**: 開いた PR が 2 つで止まり、`kaji issue set-pr-note` の後は、どの経路も指定した PR に決まる
- **誤った NOTE からの再開**: branch に開いた PR 42 があり、NOTE が別の branch の PR、fork の PR、存在しない番号を指す 3 つの場合。harness は番号を渡さず、`review-poll`、`kaji issue resolve-pr`、`kaji close merge` は誤った PR に進まずに止まって、`#42 OPEN` と `kaji issue set-pr-note` を示す。`kaji issue set-pr-note 12 --pr 42` の後は、どの経路も 42 に決まる
- **一時的な失敗**: harness の最初の問い合わせだけが失敗して番号が渡らなくても、`review-poll` と `kaji issue resolve-pr` が正しい PR に決まる
- `kaji issue resolve-pr` の標準出力、標準エラー、終了コード。GitHub への書き込みがないこと
- `kaji close merge` の今のテストが、期待値を変えずに通る（理由の文は、今のテストが見ている `cannot decide which pull request` と `is not from branch` を残す）

### Large テスト

- `large_local`: `tests/test_gh_timeout_large_local.py` の、入口の問い合わせが時間切れになる例を、新しい問い合わせに置き換える。1 回の時間切れはやり直して `PASS` に達し、続けば step が失敗する。`test_same_number_in_the_fork_is_not_approved` は、remote が fork を指していても設定の `repo` のレビューだけを読むことの確認に直す。`tests/test_review_poll_large_local.py` は、代役の応答を合わせ、実プロセスで verdict と証跡まで確かめる
- `large_forge`: 新しいテストは足さない。使う `gh` の問い合わせ（`issue view`、`pr view`、`pr list --head`）は今あるものだけで、`tests/test_issue_close_large_forge.py` が `list_branch_pull_requests` を実際の GitHub で確かめている

### 変更固有の検証

- 実際の GitHub で `kaji issue resolve-pr` を読み取りだけ試す（PR がない Issue、merge 済みの Issue）
- `make check`、`make verify-docs`

nested の workflow、外部の agent、長い acceptance は使わないので、長時間 acceptance の配置は要らない。

## 影響ドキュメント

英語版と `.ja.md` の両方を直す。

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選定や、設計方針の変更はない |
| docs/ARCHITECTURE.md | あり | モジュールの一覧、承認の証跡の節に、扱うリポジトリが設定の `repo` であること |
| docs/dev/skill-authoring.md | あり | `KAJI_PR_ID` は決まったときだけ渡ること、`KAJI_PR_REF` の形（今の説明は `#<n>` だが、実際は `gh:<n>`） |
| docs/reference/configuration.md | あり | `repo` が、扱う PR とレビューの取得先も決めること |
| docs/cli-guides/github-mode.md | あり | 決め方の正本（新しい節）。§ 3.3 のエラーの文と対処 |
| docs/cli-guides/issue-close.md | あり | 「Which PR」を案内と違いだけにする |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に不具合の修正を書く。`### BREAKING CHANGE` に、`kaji pr review-poll` の入力の変更（`KAJI_PR_ID` と `KAJI_GIT_REMOTE` を読まない。NOTE が要る）を、ADR 008 の 3 要素（壊れる契約、影響の判定方法、対処方法）で書く |

恒久の文書は `github-mode.md` の節で足りる。新しいファイルは作らない。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| 今の決め方の仕様 | `docs/cli-guides/issue-close.md` の「Which PR」 | 「The PR in the NOTE is used when it is open, or when it is merged and the branch has no open PR. … PRs from forks are ignored. In every other case `merge` stops」 |
| 今の決め方の実装 | `kaji_harness/issue_close.py` の `choose_target`、`_find_target`、`_require_head_branch`、`CloseSession.run` | 移す対象。`run` は `HarnessError` を報告に変え、`resume` がなければ段階の既定を使う |
| 決め方のテスト | `tests/test_issue_close.py` の `test_choose_target` | 18 例で結果を固定している |
| 設定の `repo` | `docs/reference/configuration.md` の `[provider.github]` | 「Setting it keeps the write target stable even when the worktree's git remote points at a fork」 |
| 誤った選び方 | `kaji_harness/scripts/review_poll_entry.py` の `main`、`.claude/skills/kaji-review/SKILL.md` の Step 1 | `gh pr list --search <issue_id> … --jq .[0]` |
| harness の今の動作 | `kaji_harness/runner.py` の `_resolve_pr_context_safe`、`kaji_harness/providers/github.py` の `resolve_pr_context` | 0 件は `None`、複数は `GitHubProviderError`。警告を出して渡さない |
| PR の有無だけを見る利用者 | `kaji_harness/scripts/run_watched.py` の `_has_worktree_or_pr` | `resolve_pr_context(branch) is not None`。捕捉するのは `(HarnessError, OSError, ValueError)` だけで、`GitHubProviderError`（`RuntimeError` の派生）は `main` まで伝わり、終了コード 3 になる |
| NOTE に PR を書くコマンド | `kaji_harness/commands/issue.py` の `_set_pr_note` | 番号の形だけを確かめ、PR の branch は確かめない |
| `gh pr list` の仕様 | https://cli.github.com/manual/gh_pr_list | `--search` は「Search pull requests with query」、`--head` は「Filter by head branch ("<owner>:<branch>" syntax not supported)」。owner で絞れないので、fork は `isCrossRepository` で除く（今の `list_branch_pull_requests` と同じ） |
| 方針の確認と申し送り | #815 のコメント「方針の確認（workflow の開始前）」 | 「読み取り専用のコマンドが第一の候補」「NOTE に行がない工程を止めない」「PR があるかどうかの確認の意味を変えない」「設定の `repo` と git remote が違うときの今のテストは、期待値を見直す」 |
| 互換の層を置かない方針 | `docs/adr/008-no-backward-compat-layer.md` の「決定」1、2 | 「後方互換レイヤを書かない」。壊れる契約は CHANGELOG の BREAKING に 3 要素で書く |
| テストの規約 | `docs/dev/testing-convention.md` | サイズの定義と、実行時の動作を変える変更に恒久のテストを求めること |

# [設計] gh が返らないと、無人の工程や監視が止まったままになる

Issue: #783

## 概要

`kaji_harness` が `gh` を起動する処理を 1 つの関数にまとめ、呼び出しの用途ごとに時間制限とやり直しを決める。時間切れは、各呼び出し側に今ある失敗の扱いにつなぐ。

## 背景・目的

### Observed Behavior（OB）

PR #780 の `review-poll`（#778、run `261226121548`）で `gh api` が 5 分以上返らず、判定も進捗の表示も止まった。`.kaji-artifacts/778/runs/261226121548/steps/review-poll/attempt-001/console.log` の記録:

```text
polling PR #780 head=b3f07c1 state=in_progress elapsed=133s remaining=1668s
polling PR #780 head=b3f07c1 state=api_retry:1/3 elapsed=462s remaining=1339s
```

462 秒の行は、人が `gh` を終了させた後に出たもの。工程が始まる前の準備と `kaji watch` には工程の期限もないので、同じことが起きると待ち続ける。

### Expected Behavior（EB）

`gh` が返らないときも、すでにある失敗の扱いに進む。

- `review-poll`: 取り直し、3 回続いたら `ABORT`（`tests/test_codex_review_poll.py::TestProviderFailures::test_three_consecutive_failures_abort`）
- 工程が始まる前: Issue の取得は `IssueContextResolutionError` で終了、PR の検索は警告を出して続行（`runner.py` の `_resolve_pr_context_safe`）
- `kaji watch`: 収集に失敗した周を飛ばす（`watch/loop.py` の `run_once`）

## 再現手順

1. 前提: 指定した呼び出しだけ `signal.pause()` で待つ偽の `gh` を `PATH` の先頭に置く。`default_timeout` は 3 秒
2. 工程の中: コメントの取得で待たせて、`review-poll` だけの workflow を `kaji run` で実行する。工程の期限まで止まり、`StepTimeoutError` で `ERROR`（終了コード 3）になる
3. 工程が始まる前: `gh pr list --head` で待たせて、同じ workflow を実行する。3 秒を過ぎても `run.log` は `workflow_start` だけで、終わらない

3 秒は修正前の動作を見るための値。修正後の試験では、`gh` の制限が工程の期限より先に来るようにする。

## 根本原因

- **なぜ**: `subprocess.run` は、`timeout` を渡さないと子プロセスの終了を無期限に待つ。`review-poll` の再試行も `IN_PROGRESS_TIMEOUT_SEC` も、`_gh_api` から制御が戻ってから調べるので、`gh` が返らない間は動かない
- **いつから**: それぞれのコードができたときから。`providers/github.py` は dc2cce75（2026-05-06）、`codex_review_poll.py` は 67ea5657（2026-05-25）
- **同じ原因の場所**: `kaji_harness` の全体で `gh` の起動を調べた。制限がないのは `commands/pr.py`（6 か所）、`commands/pr_review_thread.py`（1）、`providers/github.py`（2）、`scripts/codex_review_poll.py`（3）、`scripts/maintainer_sweep/github.py`（1）。`scripts/review_poll_entry.py` は `kaji pr list` / `view` を起動し、その先で `gh` を待つ。制限があるのは `doctor/proc.py` だけ

制限を書き忘れても気付けないのは、起動する場所が分かれているため。1 か所にまとめ、ほかの場所で起動していないことをテストで確かめる。

## インターフェース

`kaji issue` / `kaji pr` などの引数、設定、判定の値は変えない。制限の長さを変える設定は設けない。変わるのは、`gh` が返らないときの結果と、GitHub への書き込みに失敗した `kaji watch once` の終了コード（下の「`kaji watch once` の書き込み」）だけ。

### 入力

新しい module `kaji_harness/gh.py`（provider 層。`errors.py` と標準ライブラリだけに依存）:

```python
GH_TIMEOUT_SECONDS = 60.0

class GhCall(Enum):       # Issue の方針の表の 1 行に 1 つずつ対応する
    READ = ...            # 読み取り。時間切れなら 1 回だけやり直す
    READ_ONCE = ...       # 読み取り。呼び出し側が繰り返すので、ここではやり直さない
    WRITE = ...           # 書き込み。やり直さない
    FORWARD = ...         # 出力をそのまま流す。工程の中だけ制限を付け、やり直さない

class GhTimeoutError(HarnessError):
    operation: str        # 操作名（gh issue comment など）
    call: GhCall
    timeout: float        # 1 回あたりの時間制限（秒）
    attempts: int         # 起動した回数

def run_gh(args, *, call: GhCall, timeout: float | None = None, **options) -> CompletedProcess
```

- `call` は必須。`gh` の引数からは推測しない
- `timeout` は既定の 60 秒を置き換える値で、渡すのは `doctor`（30 秒）だけ。`None` は既定値を使う意味で、制限なしの意味ではない
- `options`（`capture_output`、`input`、`check`、`cwd`、`env` など）は `subprocess.run` にそのまま渡す

### 出力

- 時間内に終われば、`subprocess.run` の結果をそのまま返す。`OSError` と `CalledProcessError` もそのまま送出し、やり直さない
- 時間切れ（やり直した場合は 2 回目も）なら、`GhTimeoutError` を送出する。文面は次のとおり（英語。既存のエラーと同じ）

| `call` | 伝えること |
|---|---|
| `READ` / `READ_ONCE` | 操作名、制限時間、試した回数 |
| `WRITE` | 操作名、制限時間、「GitHub では済んでいるかもしれない。やり直す前に確かめること」 |
| `FORWARD` | 操作名、制限時間、「GitHub を変更するコマンドなら、済んでいるかもしれない。やり直す前に確かめること」 |

- 操作名は `gh issue comment` のように、先頭の最大 2 語（`-` で始まる引数の手前まで）で作る。引数の全体は出さない
- `GhTimeoutError` は、上の 4 つを属性に持つ（`docs/reference/python/error-handling.md`）。引数の全体は、本文を含みうるので持たない
- `GhTimeoutError` は、`TimeoutExpired` を捕まえた `except` 節の外で送出し、`__cause__` にも `__context__` にも残さない。`TimeoutExpired` の文字列は引数の全体、つまり投稿の本文を含み、`from exc` でつなぐと traceback にも出る（手元で確認した）

`kaji watch once`（`--dry-run` なし）で、ラベルの更新か停止の報告を確かめられなかったとき:

- stdout には、今と同じ周の計画（JSON）を出す
- stderr に、対象の Issue 番号、済んでいるかもしれないこと、もう一度 `kaji watch once` を実行すればよいことを出し、終了コード 3 で終わる

### 使用例

```python
# 読み取り: 失敗は呼び出し側の例外に変える
try:
    proc = run_gh(["issue", "view", "783", ...], call=GhCall.READ, capture_output=True, text=True)
except GhTimeoutError as exc:
    raise GitHubProviderError(str(exc)) from exc
```

```text
$ kaji issue comment 783 --body-file report.md     # 工程の中で gh が返らなかったとき
Error: 'gh issue comment' did not finish within 60 seconds and was stopped. If this command
changes GitHub, the change may already be done. Check GitHub before you run it again.
（終了コード 3）

$ kaji watch once                                  # ラベルの更新で gh が返らなかったとき
{ ...周の計画... }
Error: GitHub updates were not confirmed for #101. They may already be done. Run 'kaji watch once'
again: it reads GitHub first and sends only what is missing.
（終了コード 3）
```

## 制約・前提条件

- 対象は、`gh` の制限が工程の期限より先に来る場合。工程の期限が先に来たときの動作は変えない
- `gh` が起動した子孫のプロセスは終了させない（Issue の「入れないもの」）。子孫が pipe を開いたまま残っても `subprocess.run` は制限時間で戻る（Python 3.12.3 の実装は POSIX では `kill()` の後に `wait()` だけを行う。手元でも、1 秒の制限で 1.0 秒で戻った）
- 認証の更新中に `gh` を止めると再ログインが必要になりうる。60 秒はこの危険を避けるための長さなので、短くしない
- `gh` がないときの案内、`gh --version` の事前確認、`issue edit` の標準入力の扱い、`doctor` の環境変数と認証の配慮は変えない

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/gh.py` | 新規。起動、時間制限、指定されたやり直しだけを持つ |
| `providers/github.py` | 2 か所の起動を `run_gh` に替える。`retry_reads` と `without_read_retry()` を加える |
| `commands/pr.py`、`commands/pr_review_thread.py` | 起動を `run_gh` に替え、時間切れを今の失敗の扱いにつなぐ |
| `scripts/codex_review_poll.py` | 起動を `run_gh` に替え、周の `except` に `GhTimeoutError` を加える |
| `scripts/review_poll_entry.py` | `kaji pr list` / `view` の起動をやめ、`run_gh` で直接調べる |
| `scripts/maintainer_sweep/github.py`、`doctor/proc.py` | 起動を `run_gh` に替える |
| `watch/__main__.py`、`issue_close.py` | 繰り返す読み取りに、やり直さない provider を使う |
| `watch/loop.py`、`watch/service.py`、`commands/watch.py` | 周の結果に、書き込みを確かめられなかった Issue を加え、`once` だけがそれを失敗にする。警告に例外の文面を加える |
| `tests/`、docs、`CHANGELOG.md` | 「テスト戦略」と「影響ドキュメント」のとおり |

## 方針

### 呼び出しごとの指定

| 呼び出し | `call` | 時間切れのつなぎ先 |
|---|---|---|
| provider の読み取り（`gh --version` を含む） | `READ`。`retry_reads=False` の provider では `READ_ONCE` | `GitHubProviderError`。`gh --version` だけは、今の「調べられなければ続ける」に従う |
| provider の書き込み（Issue の作成・編集・コメント・close、ラベルの作成、PR の merge） | `WRITE` | `GitHubProviderError` |
| `review-poll` の周（REST と GraphQL、`PASS` を確定する前の再取得を含む） | `READ_ONCE` | 周の `except`。連続失敗として数える |
| `review-poll` の入口 | `READ` | 今と同じく例外のまま工程を失敗にする |
| `kaji issue` / `kaji pr` の転送、`reply-to-comment` | `FORWARD` | stderr にエラー、終了コード 3 |
| `kaji pr` の読み取り（`review-comments`、`reviews`、投稿者とログイン名の取得、repo の検出） | `READ` | stderr にエラー、今の失敗の終了コード |
| self-PR のレビューのコメント投稿 | `WRITE` | stderr にエラー、終了コード 3 |
| `resolve-thread` のスレッド検索 / 解決 | `READ` / `WRITE` | `GitHubGraphQLRequestError` |
| maintainer sweep の取得 | `READ` | `SweepGitHubError` |
| `doctor` | `READ_ONCE`、30 秒 | 今と同じ `ProcResult(returncode=None, timed_out=True)` |

`reply-to-comment` は書き込みだが、`gh` の標準入出力をそのまま使うので `FORWARD` にする。

### 読み取りをやり直すかどうか

`view_issue` と `view_pull_request` は、繰り返さない呼び出しと繰り返す呼び出しの両方で使う。メソッドごとに引数を足す代わりに、provider が `retry_reads: bool = True` を持ち、`without_read_retry()` でやり直さない複製を返す。`IssueProvider` の Protocol は変えない。

複製を使うのは次の 2 か所だけ。

- `watch/__main__.py`: 常駐監視の loop に渡す provider。次の周があるので、周の読み取りはやり直さない
- `issue_close.py` の `_merge`: merge 後の状態の確認。ループの前に 1 回だけ複製を作る

`kaji watch` のほかの入口（`status`、`once`、`once --dry-run`）は 1 周で終わり、失敗を取り戻す次の周がない。起動時のラベルの確認（`preflight`）も同じ。どれも元の provider のままで、時間切れなら 1 回やり直す。入口が共有する `make_deps` は変えない。

### 例外と module の層

`docs/reference/python/error-handling.md` は、新しい例外に `HarnessError` の継承を求める。一方、foundation 層の module は `kaji_harness` のほかの module を import できない（ADR 009）。`gh.py` を provider 層に置けば、両方を守れる。provider 層は foundation だけに依存する層で、`errors.py` は foundation にある。

`gh.py` は GitHub に問い合わせる CLI の起動だけを受け持つので、役割も `providers/` と同じ層に合う。使う側（`providers/`、`doctor/`、`scripts/`、`commands/`）はどれも provider 層か、その上にある。層の規則は変えず、`tests/test_layer_imports.py` の分類を `provider` にする。`providers/` package の中には入れない。`doctor` は provider を使わずに `gh` を調べるので、facade の公開範囲を広げる理由がない。

`GhTimeoutError` は、送出する `gh.py` の中で定義する。`errors.py` の外で `HarnessError` を継承する例は、`commands/pr_review_thread.py` や `close_follow_up.py` にある。基底が変わっても、呼び出し側は今ある例外への変換を明示して書く。`except HarnessError` に任せない。

### 工程の中かどうか

環境変数 `KAJI_TMP_DIR` があれば、工程の中とみなす。runner がすべての種類の工程（agent、`exec`、`exec_script`）に渡すのはこれだけで、`KAJI_STEP_ID` と `KAJI_VERDICT_PATH` は agent の工程にはない（`runner.py` の `_dispatch`）。Herdr の pane でも agent のプロセスにだけ渡るので、人のシェルには残らない。`FORWARD` のときだけ見る。

### `review-poll` の入口

工程の中の `kaji pr list` は `FORWARD` になり、やり直されない。外側で `kaji` を打ち切ってやり直すと、その先の `gh` が残る。そこで `kaji` を挟まず、`gh pr list` / `gh pr view` を `READ` で直接呼ぶ。調べる対象は変えない。`kaji pr` は、実行した場所の設定の `[provider.github] repo` を `--repo` に渡していた。入口も、同じ場所（`KAJI_WORKTREE_DIR`、なければ今のディレクトリ）から設定を読み、同じ値を渡す。git remote の `owner/repo` は使わない。設定の `repo` は、remote が fork を指していても対象を保つための項目で（`docs/reference/configuration.md`）、2 つが違う構成は正しい構成だから。

レビューの取得は、今のまま remote の `owner/repo` を使う。2 つが違い、同じ番号で head の違う PR が両方にあるときは、設定の `repo` で調べた head と、remote から取得した PR の head が一致せず、`head changed` で `ABORT` になる。入口も remote で調べると、この照合が remote の PR 同士の比較になり、別の PR のレビューを採用しうる。

設定を読めないときや `repo` が空のときは、今と同じく例外のまま工程を失敗にする。調べる項目、`--jq`、0 件や空のときの `ABORT` も変えない。

### 書き込みの結果

共通の関数は、結果を確かめない。今ある確認をそのまま使う。

- `_set_pr_note`: 失敗の後に本文を読み直して判定する
- `kaji watch` の常駐監視: ラベルは次の周に差分を計算し直し、報告は marker を探してから投稿する。1 周で終わる `once` は、下の節のとおり失敗にする
- maintainer sweep: 再実行のときに、実際の状態と照合する
- PR の merge: `merge not confirmed` として止まり、GitHub の状態を確かめる手順を示す

ほかの書き込みは、`WRITE` のエラーの文面で伝える。書き込みの呼び出し元をすべて調べ、例外の文面を捨てているのは `watch/loop.py` の 2 か所（ラベルの更新、停止の報告）だけだった。書き込みが済んだ後の読み直し（`edit_issue` など）が時間切れになったときは、今の読み直しの失敗と同じ扱いにする。操作名が `gh issue view` なので、書き込みの時間切れとは区別できる。

### `kaji watch once` の書き込み

`run_once` は、書き込みの失敗を警告にして周を終える。常駐監視では、次の周が確かめて直す。`once` には次の周がないので、今のままでは、結果が分からなくても終了コード 0 になる。

- `run_once` は、ラベルの更新か停止の報告を確かめられなかった Issue の番号を `PollResult` に入れて返す。警告には、例外の名前に加えて文面も出す
- `once` は、番号が 1 つでもあれば、計画を出した後にエラーを示し、終了コード 3 で終わる
- 常駐監視は番号を見ない。次の周の確認も、終わる条件も変えない

**同じ周の中では確かめ直さない**。もう一度 `once` を実行すれば、最初に GitHub を読む。ラベルは足りない差分だけを送り、報告は marker がなければ投稿するので、二重にならない。確かめるための処理を増やすより、この道を案内するほうが単純になる。

**時間切れ以外の失敗も分けない**。`edit_issue` は書き込んだ後に読み直すので、時間切れでなくても、例外からは書き込みが済んだかどうかを決められない。どの失敗でも、結果を確かめられず、次の周もないことは同じ。

収集（読み取り）に失敗したときの `once` は変えない。警告と空の計画を出して終わる。何も書き込んでいないので、結果が分からない変更は残らない。

複製したコードで試し、次を確かめた。

| 操作 | 結果 |
|---|---|
| ラベルの追加が時間切れになる `once` | 終了コード 3、`gh issue edit` は 1 回だけ、stderr に上の使用例の文面 |
| 続けて実行した `once` | 終了コード 0、残っていた追加と削除を 1 回ずつ送る |
| 停止の報告に失敗する周の `run_once` と、その次の周 | 1 周目は番号を返す。2 周目は返さず、コメントは 1 件 |

`gh.py` の層と `GhTimeoutError` の基底も同じ複製で変え、層の検査、関係するテスト（計 877 件）、mypy が通ることを確かめた。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 読み取りの制限とやり直し | 60 秒固定。呼び出し側に繰り返しがない読み取りだけ 1 回やり直す | Issue 本文「方針」「重要判断」（メンテナーの決定、2026-12-26） | `GhCall.READ` / `READ_ONCE`、provider の `retry_reads` |
| 書き込みの扱い | やり直さない。呼び出し側の確認に従い、確かめられなければ、済んでいるかもしれないと示す | 同上 | `GhCall.WRITE` とエラーの文面 |
| 出力を流すコマンドの扱い | 工程の中だけ 60 秒。人が直接実行するときは制限なし | 同上 | `GhCall.FORWARD`。標準入出力をそのまま使う `reply-to-comment` を含める |
| 起動の共通化 | 1 つの関数にまとめる。共通の関数は起動、制限、指定されたやり直しだけ | Issue 本文「方針」、方針確認コメントの「共通化の範囲」 | `kaji_harness/gh.py`。`doctor` も同じ関数を使い、30 秒と環境変数を渡す |
| 用途の指定 | 呼び出す側が指定する。メソッド名では決めない | Issue 本文「方針」、方針確認コメントの「再試行の指定」 | `call` を必須の引数にする |
| 工程の中の見分け方 | `KAJI_TMP_DIR` の有無 | AI の仮定。根拠: `docs/dev/skill-authoring.ja.md` が、すべての工程に入る変数と定めている。`review-code` で確認する | `gh.py` の中で `FORWARD` のときだけ見る |
| `review-poll` の入口が調べる対象 | 今と同じ、設定の `[provider.github] repo` | 既存の契約（`docs/reference/configuration.md` の `[provider.github]`、`commands/pr.py` の `_handle_pr`） | `kaji pr` を挟まずに `gh` を呼び、同じ設定の値を `--repo` に渡す |
| `once` で書き込みを確かめられないときの扱い | 計画を出した後、終了コード 3。時間切れ以外の書き込みの失敗も同じ | 確かめられない書き込みを失敗にすることは、Issue 本文「方針」。時間切れ以外を含めることは AI の仮定。根拠: 例外からは済んだかどうかを決められない。`review-code` で確認する | `PollResult` に Issue の番号を加え、`once` だけが見る |
| `gh.py` の層と例外の基底 | provider 層、`HarnessError` | 既存の契約（`docs/reference/python/error-handling.md`、ADR 009） | 層の規則も例外の規約も変えず、分類で両立する |
| 転送の時間切れの終了コード | 3 | AI の仮定。根拠: `gh` を起動できないときの今の値（`EXIT_RUNTIME_ERROR`）。`review-code` で確認する | — |

未決の一方通行の判断はない。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコードの変更。

### 変更固有の注意

偽の `gh` は無期限に待たせず、制限より十分長い時間（15 秒など）で終わるようにする。修正前のコードでも、テストが止まらずに失敗する。工程の中でテストを動かすと `KAJI_TMP_DIR` が引き継がれるので、`FORWARD` のテストでは、この変数を設定するか消すかを必ず明示する。

### Small テスト

- **再現テスト（修正前は失敗する）**: `subprocess.run` の代役が、`timeout` のない `gh` の起動を「無期限に待つ」として失敗にし、あれば `TimeoutExpired` を送出する。`review-poll` のコメントの取得で 1 回だけ時間切れにすると、取り直した結果で判定される。工程が始まる前の Issue の取得と PR の検索でも、同じ代役で、やり直しの後に値が得られる
- `run_gh`: 既定の制限が 60 秒であること。`READ` だけが 1 回やり直すこと。終了コードが 0 でない場合と `OSError` ではやり直さないこと。`FORWARD` の制限が `KAJI_TMP_DIR` の有無で決まること
- エラーの内容: `WRITE` と `FORWARD` は「済んでいるかもしれない」を含む。投稿の本文が、例外の文字列にも traceback にも出ない。`GhTimeoutError` は `HarnessError` として捕まえられる
- `review-poll`: 3 回続けて時間切れになると、理由の付いた `ABORT` になり、証跡のファイルがない。`PASS` を確定する前の再取得の時間切れも、失敗として数える
- provider: 読み取りは 2 回、`without_read_retry()` では 1 回、書き込みは 1 回だけ起動する。どれも `GitHubProviderError` になる
- `review-poll` の入口の対象: 設定の `repo` と git remote が違うとき、3 つの問い合わせ（一覧、head、コミットの日時）がすべて設定の `repo` に向く
- 呼び出し側: 上の「呼び出しごとの指定」の各行が、表のつなぎ先になる。merge 後の確認は、1 周につき 1 回だけ起動する

### Medium テスト

- `kaji issue set-pr-note`: 更新が時間切れでも、読み直した本文が意図どおりなら成功になる。元のままなら `not_updated`、読み直せなければ `unconfirmed` になる。更新は再送しない
- `kaji watch` の常駐監視: 収集で時間切れになった周を飛ばし、次の周で判定する。1 周の中で同じ読み取りをやり直さない
- `kaji watch status` / `once` / `once --dry-run`: 読み取りが 1 回時間切れになっても、やり直しが成功すれば、時間切れがないときと同じ結果になる
- `kaji watch once` の書き込み（修正前は、終了コード 0 で失敗する）: ラベルの追加、ラベルの削除、停止の報告のそれぞれが時間切れになると、計画を出したうえで終了コード 3 になり、stderr に Issue の番号と「済んでいるかもしれない」が出る。同じ書き込みは再送しない。続けて実行した `once` は、GitHub で済んでいれば送らず、済んでいなければ 1 回だけ送り、終了コード 0 になる
- `kaji watch` の常駐監視の書き込み: 時間切れの警告に「済んでいるかもしれない」が出て、次の周が確かめる。監視は終わらない
- 起動の一元化: `kaji_harness/` の構文木を調べ、先頭が `"gh"` のコマンドの列が `gh.py` の 1 か所だけにあること。`tests/test_private_imports.py` と同じ種類の検査

### Large テスト

`large_local`。実際のプロセスとして偽の `gh` を起動する。製品に設定は加えず、`PATH` の先頭のディレクトリに 2 つのスクリプトを置いて再現する。

- `gh`: 指定した呼び出しだけ、指定した回数だけ 15 秒待つ。待ち始めと、待ち終えて自分で終わったことを記録する
- `kaji`: `gh.GH_TIMEOUT_SECONDS` を 1 秒、`codex_review_poll.POLL_INTERVAL_SEC` を 0.2 秒に置き換えてから、テスト対象の `main` を呼ぶ起動スクリプト

`review-poll` は `kaji run` の子プロセスで動くので、親の定数を置き換えても効かない。workflow には公式の `dev.yaml` と同じ `exec: [kaji, pr, review-poll]` を書く。runner は `PATH` と `PYTHONPATH` を子に引き継ぐので、子もこの `kaji` を通り、`gh` を実際に待つプロセスに短い制限が入る。`PYTHONPATH` は `checkout_env()` で設定する。

時間切れを確かめるテストでは、偽の `gh` が自分で終わった記録がないことも確かめる。記録があれば、制限が効いていない。

この方法は、修正前のコードで試作して確かめた。まだない `run_gh` の代わりに、起動スクリプトの中で `gh` の起動へ 1 秒の制限を付けた。

| 返らない呼び出し | 結果 | 証跡 | `gh` が自分で終わった回数 | `kaji run` の時間 |
|---|---|---|---|---|
| なし | `PASS` | あり | 0 | 1.5 秒 |
| コメントの取得が 1 回 | `api_retry:1/3` の後に `PASS` | あり | 0 | 2.6 秒 |
| コメントの取得が 3 回 | `ABORT`（`gh api failed 3 times in a row`） | なし | 0 | 4.7 秒 |
| 入口の `pr list` が 1 回 | `PASS` | あり | 0 | 2.3 秒 |

確かめること:

- `kaji run`（`review-poll` だけの workflow）: コメントの取得が 1 回返らなくても `PASS` になり、証跡が残る。3 回返らなければ `ABORT` になり、証跡は残らない。入口の PR の取得が 1 回返らなくても判定に進む
- 入口の対象: 設定の `repo` と git remote に、同じ番号で head の違う PR があると `ABORT` になり、証跡は残らない
- `kaji run`（工程が始まる前）: Issue の取得と PR の検索が、それぞれ 1 回返らなくても工程が始まる。2 回返らなければ、Issue の取得はエラーで終了し、PR の検索は警告を出して工程が始まる
- `kaji issue` / `kaji pr` の転送: `KAJI_TMP_DIR` があると制限時間で終了コード 3 になり、`gh` の起動は 1 回だけ。なければ、制限より長くかかる `gh`（2 秒待たせる）も最後まで待ち、標準入出力と終了コードがそのまま伝わる

`large_forge`（本物の GitHub）のテストは増やさない。`gh` が返らない状態を本物の GitHub で起こす方法がない。共通の関数を通した本物の `gh` の動作は、今ある `large_forge` のテスト（`tests/test_issue_close_large_forge.py`、`tests/test_maintainer_sweep_large_forge.py`）が確かめる。

### 今あるテスト

`patch("subprocess.run")` は、どの module の名前で書いても同じ `subprocess` の属性を差し替えるので、起動が `gh.py` に移っても効く。書き換えるのは、`review-poll` の入口の `kaji pr` を代役にしているもの（`tests/test_review_poll_entry.py`、`tests/test_review_poll_large_local.py`。`gh` の代役に替え、worktree に設定を置く）、常駐監視に渡す代役の provider、`tests/test_layer_imports.py` の module の分類（`gh.py` を provider に加える）。

### 長時間 acceptance の配置

入れ子の `kaji run` を含むので、`implement`（T = 6000 秒）に収まることを示す（(a) Bounded basis）。

| 内訳 | 秒 |
|---|---|
| 実装と失敗の修正 | 2400 |
| `make check` を 3 回（直近 3 件の `baseline` は 554〜561 秒。1 回 600 秒で計算） | 1800 |
| 上の `large_local` だけを 10 回（1 回 60 秒以下） | 600 |
| 報告、コミット、判定の保存 | 300 |
| 予備 R = min(max(300, 600), 1500) | 600 |
| 合計 | 5700（≤ 6000） |

`large_local` の 1 件ごとに 30 秒の上限を付ける。最も長いのは、周で 3 回続けて時間切れになる場合で、試作では 4.7 秒だった。

## 完了条件との対応

| 完了条件 | 設計 | 確かめるテスト |
|---|---|---|
| `review-poll` の途中で 1 回返らない | 周は `READ_ONCE`、既存の取り直し | Small の再現テスト、Large |
| 3 回続けて返らない | 既存の連続失敗の上限 | Small、Large |
| 入口で 1 回返らない | 入口は `READ` | Large |
| 工程が始まる前の取得と検索 | provider の `READ`、既存の失敗の扱い | Small、Large |
| `kaji watch` の収集 | 常駐監視は `without_read_retry()` と既存の「周を飛ばす」。1 周で終わる入口は `READ` | Medium |
| 時間切れの書き込み | `WRITE`、「書き込みの結果」、「`kaji watch once` の書き込み」 | Small、Medium |
| 工程の中の転送 | `FORWARD` と `KAJI_TMP_DIR` | Small、Large |
| 人が直接実行する転送 | 同上 | Small、Large |
| `gh` の起動が 1 か所 | `gh.py` | Medium の構文木の検査 |

## 影響ドキュメント

英語版と日本語版（`.ja.md`）がある文書は、両方を直す。

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の採用も、層の規則の変更もない。`gh.py` は今の規則のまま provider 層に入る |
| docs/ARCHITECTURE.md | あり | module の一覧と provider 層に `gh.py` を加え、`gh` はここから起動すると書く |
| docs/dev/skill-authoring.md | あり | `KAJI_TMP_DIR` の説明に、`kaji issue` / `kaji pr` の制限の判定にも使うことを加える |
| docs/reference/ | なし | 設定も規約も変わらない |
| docs/cli-guides/github-mode.md | あり | 時間制限の規則と、「済んでいるかもしれない」と出たときの対処をトラブルシューティングに加える |
| docs/cli-guides/watch.md | あり | `once` の説明と終了コード 3 の行に、書き込みを確かめられなかった場合と、もう一度実行すればよいことを加える |
| .claude/skills/kaji-review-poll/SKILL.md | あり | 連続失敗に、`gh` が制限時間内に返らない場合も数えると書く。環境変数の表の `kaji pr list` を、入口の実装に合わせて直す |
| AGENTS.md | なし | 開発の手順は変わらない |
| CHANGELOG.md | あり | `Fixed` に修正を書く。60 秒の例外（`doctor` は 30 秒、人が直接実行する転送は制限なし）も添える。`once` の終了コードが 0 から 3 に変わることは `BREAKING CHANGE` に書く（ADR 008 の 3 要素）。工程の中の転送が 60 秒で終わることは `BREAKING CHANGE` に書く（ADR 008 の 3 要素）。影響するのは `kaji pr checks --watch` のように長く待つ使い方で、対処は `gh` を直接呼ぶこと。この repository の skill と workflow に、その使い方はない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #783 の本文と方針確認コメント | https://github.com/apokamo/kaji/issues/783 | 方針、重要判断、完了条件、設計への申し送り |
| 発生した run の記録 | 「背景・目的」に引用 | 経過 133 秒の次の記録が 462 秒 |
| Python: subprocess.run | https://docs.python.org/3.12/library/subprocess.html#subprocess.run | "If the timeout expires, the child process will be killed and waited for. The TimeoutExpired exception will be re-raised after the child process has terminated." |
| gh の認証の注意書き | https://github.com/cli/cli/blob/trunk/skills/gh/references/auth.md | "Do not kill `gh` after a short timeout"、"A timeout of a few seconds is not enough"、"prefer no hard kill, or a generous one" |
| gh api のマニュアル | https://cli.github.com/manual/gh_api | 全体の時間制限を指定する option がないので、起動する側で制限する |
| GitHub REST API: Timeouts | https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api#timeouts | "If GitHub takes more than 10 seconds to process an API request, GitHub will terminate the request"。60 秒は 1 回の要求の上限より十分長い |
| AWS: Timeouts, retries, and backoff with jitter | https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/ | "our best practice is to retry at a single point in the stack"、"A timeout or failure doesn't necessarily mean that side effects haven't happened." |
| RFC 9110 § 9.2.2 | https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2 | "A client SHOULD NOT automatically retry a request with a non-idempotent method unless it has some means to know that the request semantics are actually idempotent" |
| 工程に渡す環境変数 | `docs/dev/skill-authoring.ja.md`、`kaji_harness/runner.py` の `_dispatch` | `KAJI_TMP_DIR` などは「agent step を含む全 dispatch 経路」に入る。ほかの `KAJI_*` は script-like 専用（agent には `KAJI_VERDICT_CONTRACT` だけが加わる） |
| 設定の `repo` の役割 | `docs/reference/configuration.md` の `[provider.github]` | "Setting it keeps the write target stable even when the worktree's git remote points at a fork." |
| 層の規則 | `docs/adr/009-module-boundary-private-import.md`、`tests/test_layer_imports.py` | foundation は `kaji_harness` のほかの module に依存しない。provider は「foundation のみに依存」 |
| 例外の規約 | `docs/reference/python/error-handling.md` | "every custom exception inherits from `HarnessError`"、"Derive it from `HarnessError` or a suitable subclass of it" |
| `kaji watch` の終了コードと再実行 | `docs/cli-guides/watch.md` の Exit codes、`kaji_harness/watch/loop.py` の `_apply_labels` と `_report_aborted` | 3 は "Unexpected error"。ラベルは今の状態との差分だけを送り、報告は marker を探してから投稿する |
| 破壊的変更の書き方 | `docs/adr/008-no-backward-compat-layer.md` | 壊れる契約、影響の判定方法、適用指針の 3 要素を書く |

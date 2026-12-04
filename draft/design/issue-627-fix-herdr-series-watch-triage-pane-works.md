# [設計] series・watch・triage・再試行のタブを、起動したpaneのworkspaceに作る

Issue: #627

## 概要

`kaji_harness/interactive_terminal_herdr.py` の `create_tab` が `herdr tab create` に `--workspace` を渡していないため、`run_watched execute` と `kaji watch` が作るタブ（series・`kaji-watch`・triage・再試行）が、起動したpaneのworkspaceではなく、作成の瞬間にHerdrの画面で開いていたworkspaceにできる。起動元のworkspaceを記録し、すべてのタブ作成に `--workspace <起動元>` を渡すよう直す。

## 背景と目的

### Observed Behavior（OB）

Issue本文「Observed Behavior（OB）」の実ログ（2026-12-05、herdr 0.9.5、kaji main `1acdd3f`）:

- 呼び出し元: `HERDR_WORKSPACE_ID=w1`、`HERDR_PANE_ID=w1:pJ8`。実行直前に画面を `w4` へ切り替えた
- `herdr tab create --cwd /home/aki/dev/kaji/main --label repro-627-no-ws --no-focus`（kajiの `create_tab` と同じ引数）→ 応答 `.result.tab.workspace_id = "w4"`（`w4:t33`）
- `herdr tab create --workspace w1 ...` → `.result.tab.workspace_id = "w1"`（`w1:tH`）。画面は `w4` のまま

利用側repository charcuterie（2026-12-03〜04）では、`wGV` のpaneから実行した `run_watched execute` のseriesタブと `kaji-watch` タブが `w1` に、triageタブが `w4` にできた（Issue本文「背景と事実」）。

### Expected Behavior（EB）

kajiが作るタブは、起動したpaneのworkspaceにできる。画面で開いているworkspaceには左右されない。

根拠:

- 決定事項（利用側の保守者、2026-12-04、Issue本文「決定事項」）: 起動したpaneのworkspaceに作る
- `herdr tab create --help`（herdr 0.9.5）は `--workspace <WORKSPACE_ID>` を受け付ける。上の実ログで、指定すると画面に関係なくそのworkspaceにできることを確認済み
- `herdr --skill`: 「An omitted `pane split` target uses the calling pane … Other commands may use the UI-focused pane, which can belong to the user or another client.」「Do not rely on another client's focused pane.」

### 目的

起動元workspaceを確定的に記録し、series・`kaji-watch`・triage・再試行の4種のタブをすべてそこへ作る。作成後にpaneを移す手段は無い（`herdr pane move` はpane IDを変え、kajiはpane IDでrunを追う）ため、作成時点で正しい場所に作るしかない。

## 再現手順

1. 前提: Herdr 0.9.5 のpane内（`HERDR_WORKSPACE_ID=A`）。ほかにworkspace `B` がある
2. 操作: そのpaneから数秒後に `herdr tab create --cwd <repo> --label <label> --no-focus` が走るよう仕掛け、その間に画面を `B` へ切り替える
3. 観測: 応答の `.result.tab.workspace_id` が `B`。同じ状態で `--workspace A` を付けると `A`

kaji経由では、`run_watched execute` の実行中、または `kaji watch` がtriage・再試行タブを作る瞬間に画面が `B` だと、タブが `B` にできる。

## 根本原因

### なぜ壊れているか

`create_tab`（`kaji_harness/interactive_terminal_herdr.py:1949`）は次の引数だけを組み立てる。

```python
_run_herdr_json(herdr, ["tab", "create", "--cwd", str(cwd), "--label", label, "--no-focus"])
```

`herdr --skill` の通り、作り先を省いたHerdrのコマンドは「UI-focused」の対象を使う。`tab create` の作り先はこの規則に従い、画面で開いているworkspaceになる。`--cwd` はシェルの作業ディレクトリでしかなく、作り先を決めない。kaji側には「起動元のworkspace」という概念がそもそも無く、記録も伝播もしていない。

- `create_tab` を呼ぶ4か所はすべて `kaji_harness/watch/herdr.py:122` の `CliHerdrClient.create_tab(label, cwd)` を通る。Protocol `HerdrClient.create_tab` にもworkspaceの引数が無い
  - `kaji_harness/scripts/run_watched.py:808`（seriesタブ）
  - `kaji_harness/watch/service.py:87`（`kaji-watch` タブ）
  - `kaji_harness/watch/loop.py:629`（triageタブ）
  - `kaji_harness/watch/service.py:295`（再試行タブ）
- triageタブは `kaji-watch` タブの中のloopプロセスが作り、再試行タブはtriageタブの中の `kaji watch retry` が作る。どちらも作成者のプロセスは「起動したpane」ではないので、作成者のプロセスの `HERDR_WORKSPACE_ID` を使うだけでは直らない（charcuterieの例では、loopは `w1` にいたがtriageは `w4` にできた。loop自身が既に誤った場所にいた）。起動元を**記録して伝播**する必要がある

### いつから

`git log -S'"tab", "create"' -- kaji_harness/interactive_terminal_herdr.py` で、導入コミットは `714a657 feat: add herdr tab helpers and one-poll watch loop for #543`。#543の設計書（`draft/design/issue-543-feat-series-issue-cli-skill.md`）がこの作り方を決め、手本はkamo2の `scripts/ops/lane_watch/triage.py:75`。作り先workspaceの検討は無い。v0.27.0 も同じ。

### 同じ根本原因でほかに壊れている所の調査

kaji内の `herdr` 呼び出しをすべて確認した（`grep -n '_run_herdr\(\|_run_herdr_json(' kaji_harness/`）。

| 呼び方 | 場所 | 作り先・対象の指定 | 判定 |
|---|---|---|---|
| `tab create` | `interactive_terminal_herdr.py:1956` | 無し（UI-focused） | **本Issueの原因。修正する** |
| `tab list` | `interactive_terminal_herdr.py:1934` | 無し（全workspaceのタブを返す。応答の各タブは `workspace_id` を持つ） | 一覧そのものは正しい。ただし下の `find_tab` の再利用判定が作り先を見ていない |
| `find_tab`（labelだけで照合） | `watch/herdr.py:158` | — | **同根。`kaji-watch` のlabelはrepository固有でない定数で、別workspace（別repository）のシェル待ちタブを再利用しうる。series・`kaji-watch` の再利用判定に限り修正する**（下の「方針」D6） |
| `pane split` | `interactive_terminal_herdr.py:1262`（`_build_herdr_split_argv`） | 分割元paneを明示（`split_target_pane or origin_pane`） | 問題なし。stepのagent paneはseriesのpaneに付いていくので、seriesタブが正しければ正しい |
| `pane run` / `tab close` / `pane close` / `pane get` / `pane process-info` / `pane layout --pane` | 各所 | pane・タブIDを明示 | 問題なし |
| `pane list --workspace` | `interactive_terminal_herdr.py:1483`, `2097` | workspaceを明示 | 問題なし |
| `pane list`（引数なし） | `interactive_terminal_herdr.py:1288` | 全pane一覧（読み取り） | 問題なし |
| `pane current --current` | `interactive_terminal_herdr.py:1171` | 呼び出し元pane | 問題なし |

triageタブの照合（`loop.py` の `_owns_tab` と抑止1）もlabelだけで照合するが、ここは「同じIssueのtriageが既に開いているか」の抑止に使うもので、作り先を選ぶ判定ではない。再利用する場合も、シェル待ちのタブは閉じてから作り直す（`loop.py:612` 付近）ため、新しいタブは起動元に作られる。範囲を広げないため変更しない（Issue番号が別repositoryと衝突する問題は本Issueと別の原因）。

kamo2の `lane_watch`（`scripts/ops/lane_watch/triage.py:75`、同じ書き方）は別repositoryで、このworktreeから変更できない（`ls ..` に kamo2 のcheckoutは無い）。本Issueの範囲外とし、kamo2側での追随を提案として報告する（下の「重要判断の出所」）。

## インターフェース

### 入力

- 環境変数 `HERDR_WORKSPACE_ID`（Herdrが各paneに設定する。0.9.5で確認、Issue本文の実ログ）を、書き込みを行う入口の前提確認（`check_herdr`）で読む
- 内部の関数・Protocol（公開CLIの引数は増やさない）
  - before: `interactive_terminal_herdr.create_tab(herdr, *, label, cwd)`
  - after: `interactive_terminal_herdr.create_tab(herdr, *, label, cwd, workspace)`（`workspace: str` 必須。`--workspace <workspace>` を渡す）
  - before: `HerdrClient.create_tab(label, cwd)` / after: `HerdrClient.create_tab(label, cwd, workspace)`
  - `WatchContext` に `herdr_workspace_id: str | None` を追加（`herdr_pane_id` と同じ扱い）
  - `TabRef` に `workspace_id: str | None` を追加（`herdr tab list` の各タブの `workspace_id`）

### 出力

- 新しい永続ファイル（いずれも Pydantic、`extra="forbid"`、`_write_atomic` で原子的に置き換え）
  - `<artifacts>/_watch/origin.json`（`WatchOrigin`）: **動いているwatchの起動元の記録**。**監視lockを保持したプロセスだけ**が、lockを取った直後に書く（内部loop・`once`）。判断には使わず、`status` や調査のための記録（判断に使う値は、loopのメモリ上の値と event の値）
  - `<artifacts>/_watch/origins/<issue>.json`（`IssueOrigin`）: **seriesのmemberの起動元**。`run_watched execute` を実行したpaneのworkspace。Issueごとに1ファイル（別々の `execute` が同時に書いても読み書きの競合が起きない）
  - `<artifacts>/_watch/event-origins/<event file名>.json`（`EventOrigin`）: **作り先を持たない旧event（この修正より前に書かれたevent file）の作り先を、一度だけ確定した記録**。`O_CREAT | O_EXCL` で作る**一度だけ書けるファイル**で、既にあれば上書きせずその値を読む。event file自体は書き換えない（既存の不変契約を保つ）

```json
{"schema_version": 1, "herdr_workspace_id": "w1", "pane_id": "w1:pJ8", "recorded_at": "2026-12-05T...Z"}
{"schema_version": 1, "issue": 101, "herdr_workspace_id": "w1", "series_id": "s101-102", "recorded_at": "2026-12-05T...Z"}
{"schema_version": 1, "event_key": "...", "herdr_workspace_id": "w1", "source": "issue_origin|loop_origin", "recorded_at": "2026-12-05T...Z"}
```

- 内部loopのコマンド（`service.loop_command`、内部用で公開CLIではない）に `--herdr-workspace <id>` を追加: **`start` が子のloopへ、起動ごとに不変の起動元を引数で渡す**

- `WatchEventFile` と `EventState` に `herdr_workspace_id: str | None = None` を追加: **検知した時点で確定した、そのeventのタブの作り先**（event fileは検知時点の事実を固定し以後書き換えない、という既存の契約に乗せる）
- `run_watched execute` の receipt（`Receipts`）に `herdr_workspace_id: str | None = None` を追加（そのdraftの起動元。最初の `execute` で確定する）
- タブはすべて `--workspace <起動元>` 付きで作られる。公開CLIの引数と出力（`watch started (pane …)`、`watch already running (pane …)`、`execute` のJSON、`retry` のJSON）の形式は変えない。新しい前提違反（下の D5・D7）は既存のexit 2の契約に乗せる

### 使用例

```python
# kaji_harness/watch/service.py（start）: 起動元はファイルに書かず、子のloopへ引数で渡す
if store.is_locked():
    return f"watch already running (pane ...)"      # 既存の冪等契約。何も書かない
ws = context.herdr_workspace_id
_, pane_id = herdr.create_tab(WATCH_TAB_LABEL, repo_root, ws)
herdr.run_in_pane(pane_id, loop_command(repo_root, herdr_workspace=ws))

# kaji_harness/watch/__main__.py → service.run_loop（子のloop）: lockを取った後で、自分の引数の値を記録する
store.acquire_lock(pane_id)                        # 取れなければ既存どおり "watch is running" で終わる
store.save_origin(WatchOrigin(herdr_workspace_id=args.herdr_workspace, ...))
loop_origin = args.herdr_workspace                 # 以後はメモリ上のこの値だけを使う（ファイルは読み直さない）

# kaji_harness/watch/loop.py（検知）: eventを作るときに作り先を確定する
workspace = store.load_issue_origin(issue) or loop_origin
event = WatchEventFile(..., herdr_workspace_id=workspace)

# triage（loop）: event → 旧eventなら一度だけ確定（無ければ作る、あれば読む）
ws = event.herdr_workspace_id or store.claim_event_origin(event.key, resolve=lambda: issue_origin or loop_origin)
# retry（別プロセス）: event → 確定済みの記録を読むだけ。どちらも無ければ副作用の前に exit 2
ws = event.herdr_workspace_id or store.load_event_origin(event.key)
herdr.create_tab(label, repo_root, ws)
```

## 制約と前提

- Herdr 0.9.5 の `herdr tab create --workspace` と、paneの `HERDR_WORKSPACE_ID` に依存する
- 存在しないworkspaceを指定した `tab create` は、何も作らずに失敗する（2026-12-05、herdr 0.9.5で確認。`herdr tab create --workspace wZZZ999 --cwd /tmp --label probe-627-nows --no-focus` → `{"error":{"code":"workspace_not_found","message":"workspace wZZZ999 not found"},"id":"cli:tab:create"}`、exit 1）。`_run_herdr_json` はこれを `CLIExecutionError` にする
- `_watch/state.json`（`WatchState`）はloopがメモリ上の状態を周ごとに丸ごと書き戻すため、別プロセス（`kaji watch start`、`run_watched execute`）がそこへ書くと上書きの競合が起きる。また `extra="forbid"` で、壊れていれば退避して空から始めるため、古いkajiが新しい項目を読むと状態を失う。起動元は別ファイルに置く（`EventState` への追加はloop自身だけが書くので競合しない）
- watchはrepository（artifacts dir）ごとに1つ（lock）。一方、同じrepositoryのseriesを別々のworkspaceから起動することは禁止されていない。したがって「repositoryに1つの起動元」では足りず、**起動元はwatchとseriesのmemberのそれぞれに結び付ける**
- 現行の `run_watched._Executor.run` は、段5（`label`：`state:planned` を付ける）でmemberがwatchから観測可能になり、段6でseriesを起動し、その後で `watch_start()` を呼ぶ（`scripts/run_watched.py:818`〜`838`）。起動元は段5より前に確定していなければならない
- 公開CLIの引数・出力形式は変えない（`docs/cli-guides/watch.md` の契約を保つ）

## 方針

作り先の決定を「画面の状態」から「記録された起動元」へ移す。起動元は**結び付ける対象・確定する時点・変えてよい時点**を次のとおり定義する。

| 起動元 | 結び付ける対象 | 確定する時点 | 変えてよい時点 |
|---|---|---|---|
| draftの起動元（`Receipts.herdr_workspace_id`） | `run_watched execute` の1つのdraft | 最初の `execute` の、段1より前 | 変えない。別workspaceからの再実行は副作用の前に拒否する（D7） |
| memberの起動元（`_watch/origins/<issue>.json`） | seriesのmember（Issue） | draftの `execute` の段5（`label`）より前 | そのIssueを含む**別のdraft**の `execute` が段5の前に書くときだけ（新しい起動）。同じdraftの再実行では書き換えない |
| watchの起動元（子のloopの引数 `--herdr-workspace`。記録は `_watch/origin.json`） | 動いているwatch（loop）1つ | `kaji watch start` が子のloopのコマンドに引数として焼き込んだ時点（＝その呼び出し元のworkspace）。`once`（dry-runでない）は自分の呼び出し元。記録ファイルはlockを取ったプロセスだけが書く | loopが動いている間は変えない（値はloopのメモリにあり、ファイルは読み直さない）。`start` は既存どおり `watch already running` を返すだけ |
| eventの作り先（`WatchEventFile.herdr_workspace_id`） | 1つのevent（triageとそこからのretry） | loopがeventを検知して event file を書くとき。memberの起動元があればそれ、無ければloopのメモリ上の起動元 | 変えない（event fileは書き換えない既存契約） |
| 旧eventの作り先（`_watch/event-origins/<event file名>.json`） | 作り先を持たない旧event 1つ（triageとそこからのretry） | そのeventのtriageを最初に起動するloopが、タブを作る前に一度だけ作る（`O_EXCL`。既にあればその値） | 変えない（一度だけ書ける。retryは読むだけ） |

- **D1 `create_tab` がworkspaceを受け取る**: `create_tab(herdr, *, label, cwd, workspace)` が `["tab", "create", "--workspace", workspace, "--cwd", str(cwd), "--label", label, "--no-focus"]` を組み立てる。`workspace` は必須（省略して画面依存に戻る道を型で塞ぐ）。`HerdrClient` Protocol・`CliHerdrClient`・テストの偽物（`tests/test_run_watched_execute.py:112`、`tests/test_watch_loop.py:109`、`tests/test_self_command.py:103`）も同じ引数に揃える
- **D2 起動元を読む**: `check_herdr` が `HERDR_WORKSPACE_ID` も読み、`WatchContext.herdr_workspace_id` に入れる。Herdrを要求する入口（`start` / `retry` / `once`（dry-runでない）/ 内部loop / `run_watched execute`）で `HERDR_WORKSPACE_ID` が空なら、既存の `HERDR_PANE_ID` 欠落と同じく `WatchPreconditionError("herdr", ...)`（exit 2）。`probe_herdr` の読み取り入口では従来どおりエラーにしない
- **D3 起動元を記録する**:
  - `run_watched execute`: 段1より前に、`Receipts.herdr_workspace_id` が空なら呼び出し元のworkspaceを記録して保存する（D7の検査の後）。段5（`label`）の前に、まだ `labels_done` に入っていないmemberごとに `_watch/origins/<issue>.json` を書く（`series_id` 付き。同じdraftの再実行で既に同じ `series_id` の記録があれば書かない）。これで、watchが新しいmemberを観測できるようになる前に起動元が確定する
  - `kaji watch start`（`run_watched execute` の `watch_start` も同じ経路）: **ファイルには書かない**。lockが取られていなければ、呼び出し元のworkspaceにloopのタブを作り、`loop_command(repo_root, herdr_workspace=<呼び出し元>)` を実行する。lockが取られていれば何も書かず `watch already running` を返す（既存の冪等契約のまま）
  - 内部loop（`python -m kaji_harness.watch --workdir <repo> --herdr-workspace <id>`）: 監視lockを取った**後で** `origin.json` に自分の引数の値を書き、loopが終わるまでメモリ上のその値を使う。lockを取れなければ既存どおり何も書かずに終わる。これで、起動元の確定（引数）→ 記録 → 監視が、lockを保持した1つのプロセスの中で完結する
  - 競合する `start`: AとBの `start` がどちらも未lockを見て、それぞれ自分のworkspaceにタブを作り、それぞれの子loopに自分の値を渡す。lockを取れた方の子loopだけが監視し、その起動元は**そのloopのタブがあるworkspaceと必ず一致する**。負けた子loopは既存どおり `watch is running` で終わり、何も書かない（そのタブはシェル待ちで残る。既存の挙動と同じ）。他方の `start` が勝者の起動元を書き換える経路は無い
  - `kaji watch once`（dry-runでない）: lockを取った後に、自分の呼び出し元のworkspaceを `origin.json` に書き、その1周のwatchの起動元とする
- **D4 記録を使う**:
  - seriesタブ（`run_watched.py` `launch`）: `Receipts.herdr_workspace_id` へ作る
  - `kaji-watch` タブ（`service.start`）: 書いたwatchの起動元（＝呼び出し元）へ作る
  - eventの検知（`loop.py` で `WatchEventFile` を作る所）: `origins/<issue>.json` があればその値、無ければloopの起動元を `herdr_workspace_id` に入れ、`EventState` にも写す
  - triageタブ（`loop._launch_triage`）: `event.herdr_workspace_id` へ作る。旧eventで値が無ければ、`WatchStore.claim_event_origin(key)` で `event-origins/<event file名>.json` を一度だけ確定し（無ければ `origins/<issue>.json` → loopのメモリ上の起動元の順で解決して `O_EXCL` で作る、あれば読む）、`EventState.herdr_workspace_id` にも写してからタブを作る。プロセスの環境変数も、`origin.json` も読まない
  - 再試行タブ（`service.retry`）: 引数のevent fileの `herdr_workspace_id`、無ければ `event-origins/<event file名>.json` の値へ作る。retryは別プロセスなので**自分では解決しない**（その時点の `origin.json` や `origins/<issue>.json` は、triageが作られた後に変わっている可能性がある）。プロセスの環境変数は使わない
- **D5 起動元が無い・閉じられていたとき**: 止める（今の動き＝画面依存には戻さない）
  - 内部loopに `--herdr-workspace` が無い・空（古い `start` が書いたコマンドなど）: 内部loopの起動時、lockを取る前に `WatchPreconditionError("origin", "watch loop requires --herdr-workspace; run kaji watch start")`（exit 2）
  - event fileに `herdr_workspace_id` が無い（この修正より前に書かれたevent）: triageは上のD4のとおり `event-origins/` に一度だけ確定する（新しいloopは必ずメモリ上に起動元を持つので必ず確定できる）。`retry` は確定済みの記録を読むだけで、event fileにも `event-origins/` にも値が無ければ `WatchPreconditionError("origin", "event <key> has no recorded workspace; its triage has not been launched by this kaji")`（exit 2）。この検査は `retry-sent` の追記（`append_record_limited`）**より前**に行い、前提違反で自動復旧の上限枠を消費しない（既存の「タブで流すコマンドまで組み立ててから枠を消費する」#590の順序に揃える）
  - 起動元workspaceが閉じられていた: Herdrが `workspace_not_found` で失敗し、何も作らない。triageは既存の起動失敗の扱い（警告を出し `launch_attempts` を数え、`MAX_LAUNCH_ATTEMPTS=3` 回で `launch_failed`）、`retry` と `execute` は既存の予期しない失敗（exit 3）で、エラーメッセージに `workspace_not_found` が出る。`retry` のこの失敗は枠の追記の後に起きる（既存の「タブ作成の失敗」と同じ扱い）。事前の `herdr workspace get` 照会は足さない（`tab create` 自体が確定的に失敗し、作り損ねが起きないため）
  - `aborted` の報告（Issueへのコメントと通知）はtriageの起動と独立に動く（`loop._report_aborted`）ので、triageが起動できなくても停止は人に届く
- **D6 既存タブの再利用を起動元に限る**: `TabRef.workspace_id` を `herdr tab list` から読む。seriesタブ（`launch`）と `kaji-watch` タブ（`start`）で、labelの一致したタブを**シェル待ちとして再利用する**のは、そのタブが起動元workspaceにある場合だけ。起動元に無いシェル待ちのタブは無視して、起動元に新しく作る。seriesタブで前景が `run-series`（既に起動済み）の判定は、workspaceに関係なく従来どおり行う（二重起動を防ぐため）。triageの照合は変えない
- **D7 draftの起動元と違うworkspaceからの再実行は、副作用の前に拒否する**: `execute` の段1より前に、`Receipts.herdr_workspace_id` が記録済みで呼び出し元のworkspaceと違えば `RunWatchedError`（exit 2、`draft <id> was started from workspace <A>; run execute from a pane in <A>`）。YAML・commit・ラベル・タブ・receiptのどれも作らない。同じworkspaceからの再実行は従来どおり冪等に続きを行う

擬似コード（`launch`）:

```python
tabs = [t for t in herdr.list_tabs() if t.label == label]
running = next((t for t in tabs if t.pane_id and foreground_has(herdr.pane_foreground(t.pane_id)[1], "run-series")), None)
if running: record and return               # 既存どおり（workspace不問）
reusable = next((t for t in tabs if t.workspace_id == origin and shell_only(t)), None)
pane_id = reusable.pane_id if reusable else herdr.create_tab(label, repo_root, origin)[1]
```

（receiptでpaneを補う既存の分岐、`busy` の扱いは保つ。実装では既存の構造を崩さずに条件を足す）

### 起動の組み合わせごとの結果

| 状況 | 結果 |
|---|---|
| Aで `execute`（watchなし） | memberの起動元＝A（段5の前）。seriesタブ・`kaji-watch` タブはA。watchの起動元＝A。triage・retryはA |
| Aで `execute`、途中で失敗し、Aで再実行 | draftの起動元Aのまま続きを行う。memberの起動元は書き換えない |
| Aで `execute` した draft を、Bで再実行 | 段1より前にexit 2。何も作らない（D7） |
| Aでwatchが動いている間に、Bで別のdraftを `execute` | memberの起動元＝B（段5の前）。seriesタブはB。`watch_start` は `watch already running` で `origin.json` はAのまま。新memberのevent・triage・retryはB、既存のAのseriesのevent・triage・retryはA |
| Aでseriesとwatchが動いている間に、Bで `kaji watch start` | `watch already running`。何も変えない。Aのseriesのtriage・retryはAのまま |
| Aのwatchが終わった後（または落ちた後）、Bで `kaji watch start` | watchの起動元＝B。Aのseriesのmemberは `origins/<issue>.json`（A）で、検知済みeventは event file（A）で、Aのまま。series外のIssueの新しいeventだけがB |
| AとBで `kaji watch start` がほぼ同時（どちらも未lockを見た） | A・Bそれぞれにタブができ、子loopはそれぞれ自分の値を持つ。lockを取った方（例 A）だけが `origin.json` にAを書いて監視する。Bの子loopは `watch is running` で終わり何も書かない。監視中の起動元はA＝監視タブのworkspace |
| 旧event E（作り先なし、member記録なし）が残っている → Aのloopが Eのtriageを起動 → watchが終わり、Bでwatchを再起動 → triageから `retry --event E` | triage起動時に `event-origins/E` へAを一度だけ確定済み。retryはそれを読んでAに作る。Bのloopが後でEを扱っても、既存の記録を読むのでA |
| 旧event Eのtriageがこの修正のkajiで一度も起動されていないのに `retry --event E` | `event-origins/E` が無いので、枠を消費する前に exit 2。タブを作らない |

## 重要判断の出所

| 判断 | 方針 | 出所または仮定 | 設計での具体化 |
|---|---|---|---|
| タブを作るworkspace | 起動したpaneのworkspaceに作る | 人の決定（Issue本文「決定事項」、利用側の保守者、2026-12-04） | 4種すべてのタブに `--workspace` を渡す（D1・D4）。`workspace` 引数を必須にして画面依存に戻れなくする |
| triage・再試行は記録された起動元を使う | プロセスの `HERDR_WORKSPACE_ID` ではなく記録を使う | Issue本文「完了条件」（人が書いた受け入れ条件） | 検知時にevent fileへ確定した作り先を使う（D3・D4） |
| 起動元を持つ場所 | watchの起動元は子のloopの引数（記録は `_watch/origin.json`）、旧eventの作り先は一度だけ書ける `_watch/event-origins/`、memberの起動元は `_watch/origins/<issue>.json`、eventの作り先は event file と `EventState`、draftの起動元は `Receipts`（series YAMLにも `WatchState` の新しいトップレベル項目にも置かない） | AI仮定。根拠: `WatchState` はloopが丸ごと書き戻すので別プロセス（`start` / `execute`）の書き込みと競合し、`extra="forbid"` + 壊れたら空から始める挙動のため古いkajiが読むと状態を失う。series YAMLはtrackedの保存形式で、series外のIssue（baseline）には使えない。別ファイルなら古いkajiは単に無視する（ファイルを消せば元に戻せる、two-way door）。event file・`EventState` への追加は既定値付きの任意項目で、loop自身だけが書く。verify-designで確認 | `WatchOrigin` / `IssueOrigin` / `EventOrigin` モデル、`WatchStore` の保存・読み込み・`claim_event_origin`（D3・D4） |
| 起動元の寿命と変更 | 起動元をwatch・member・event・draftのそれぞれに結び付け、確定後は変えない。watchの起動元はloopが動いている間は変えず、`start` は既存の冪等契約のまま何も書かない。memberの起動元はwatchが観測できるようになる段5より前に確定する。別workspaceからの同じdraftの再実行は副作用の前に拒否する。watchの起動元は `start` から子のloopへ引数で渡し、lockを取ったプロセスだけが記録する（競合する `start` が勝者の起動元を書き換えない）。旧eventの作り先はtriageが一度だけ確定し、別プロセスのretryはそれを読むだけで、無ければ副作用の前に拒否する | Issue本文「決定事項」（起動したpaneのworkspaceに作る）を、同じrepositoryを複数のworkspaceから操作する場合にも守るための具体化。review-designの Finding 1（https://github.com/apokamo/kaji/issues/627#issuecomment-7417888810）の反例、およびverify-designの指摘（https://github.com/apokamo/kaji/issues/627#issuecomment-7418050177 の、旧eventのretry先と競合startの反例）を受けて定義した。拒否とexit 2は既存の前提違反の契約に乗せる（AI仮定。two-way door）。verify-designとimplementのMedium・large_localテストで確認 | 「方針」の表、D3・D4・D7、「起動の組み合わせごとの結果」 |
| 起動元が無い・閉じられていたとき | 止める（画面依存に戻さない） | AI仮定（Issue本文「重要判断」で「設計で決める。戻せない判断ではない」とされた two-way door）。根拠: 戻すと本Issueの不具合が黙って再発する。Herdrは存在しないworkspaceへの `tab create` を何も作らずに失敗させる（上の「制約と前提」の確認ログ）。`aborted` の報告はtriageと独立に人へ届く。review-designとimplementのテストで確認 | D5 |
| `HERDR_WORKSPACE_ID` が無い環境 | 書き込みの入口は前提違反（exit 2） | AI仮定。根拠: herdr 0.9.5 は設定する（Issue本文の実ログ）。無いときに画面依存へ戻すと不具合が再発する。review-designで確認 | D2 |
| 既存タブの再利用 | series・`kaji-watch` のシェル待ちタブは起動元にあるときだけ再利用 | AI仮定（同根の調査の結果。Issueの「範囲」の「同じworkspaceに作る」を満たすための具体化）。根拠: `kaji-watch` のlabelはrepository固有でなく、別repositoryのシェル待ちタブを再利用すると起動元の外でloopが動く。triageの照合は抑止の判定なので変えない。review-designで範囲の妥当性を確認 | D6 |
| kamo2の `lane_watch` | 本Issueでは直さない。kamo2での追随を報告する | AI仮定。根拠: 別repositoryで、このworkflowはkajiのrepositoryにだけcommitする。完了条件にkamo2は含まれない | 完了報告で追随を提案する |

## テスト戦略

### 変更の種類

- 実行時のコード変更（`kaji_harness/`）と `docs/cli-guides/watch.md` / `watch.ja.md` の更新

### 実装前のRedの扱い

Issue本文「Observed Behavior（OB）」の実ログ（`--workspace` なしで `w4` にできた `w4:t33` と、指定して `w1` にできた `w1:tH`）が、`create_tab` と同じ引数でOBを直接示す。以下の恒久回帰テストはこのOBに対応するEB（`--workspace <起動元>` が渡ること）を確かめるので、bugの逃げ道（実ログによる代替）を適用する。修正後にPASSすることは必ず確かめる。

### 実行時のコード変更

#### Smallテスト

- `create_tab` が組み立てる引数に `--workspace <id>` が入る（`_run_herdr_json` を差し替えて引数列を確かめる。`tests/test_interactive_terminal_herdr.py`）
- `parse_tabs` が `herdr tab list` のタブの `workspace_id` を `TabRef.workspace_id` に入れる（`tests/test_watch_herdr.py`）
- `check_herdr` / `check_watch_preconditions`: `HERDR_WORKSPACE_ID` を `WatchContext.herdr_workspace_id` に入れる。`require_herdr` で空なら `WatchPreconditionError("herdr")`、`probe_herdr` では `None` のまま（環境は引数の `env` で注入）
- `WatchOrigin` / `IssueOrigin` / `WatchEventFile.herdr_workspace_id` のモデル検証（`extra="forbid"`、`schema_version`、`herdr_workspace_id` の無い旧event fileも読める）。ファイルを使わない

#### Mediumテスト

Herdrを偽物に差し替え（既存の `FakeHerdr` に、`create_tab` が受け取ったworkspaceを記録させる）、artifactsは `tmp_path`。

- `WatchStore` の `save_origin` / `load_origin` / `save_issue_origin` / `load_issue_origin` の往復、無い・壊れているときの扱い（`tests/test_watch_store.py`）
- `WatchStore.claim_event_origin` / `load_event_origin`（`tests/test_watch_store.py`）: 無ければ解決関数の値で作る、既にあれば解決関数を呼ばずに既存の値を返し上書きしない（2回目に別の値を渡しても最初の値のまま）。`load_event_origin` は無ければ `None`
- `run_watched execute`（`tests/test_run_watched_execute.py`）:
  - 呼び出し元 `wA` を `Receipts.herdr_workspace_id` に記録し、seriesタブと `kaji-watch` タブをどちらも `wA` に作る
  - memberの `origins/<issue>.json` が `label` 段の `edit_issue` より**前**に書かれている（偽の provider の `edit_issue` の時点でファイルがあることを確かめる）
  - 同じworkspace `wA` からの再実行: 冪等に続きを行い、memberの起動元を書き換えない
  - 別workspace `wB` からの再実行: exit 2 相当の `RunWatchedError`。YAML・commit・ラベル・タブ・receiptの変化が無い
  - watchが既に動いている（lockを保持）ときの `execute`（`wB`）: seriesタブは `wB`、memberの起動元は `wB`、`origin.json` は元の `wA` のまま
- `kaji watch start`（`tests/test_watch_loop.py` の service 部分）: lockが無ければ `kaji-watch` タブを起動元に作り、`pane run` に渡すloopのコマンドに `--herdr-workspace <起動元>` が入る。`start` 自身は `origin.json` を書かない。lockが取られていれば何も書かず `watch already running` を返す
- 子のloop（`service.run_loop` と `__main__.main`）: lockを取った後に引数の値を `origin.json` に書く。lockを取れなければ `origin.json` を変えない
- 競合する `start`（`tests/test_watch_loop.py`）: Aの `start`（未lock）→ Bの `start`（未lock）→ Aの子loopがlockを取る → Bの子loopが起動する、の順に交互に進める。Aの子loopの起動元とtriageの作り先は `wA` のまま、`origin.json` は `wA`、Bの子loopは `watch is running` で終わり `origin.json` を書かない。逆順（Bが先にlock）でも、勝ったloopの起動元＝そのloopのタブのworkspace
- eventの作り先（`tests/test_watch_loop.py`）: memberの起動元 `wB` があるIssueのeventは `wB`、無いIssueはloopの起動元 `wA`。triageタブは、loopのプロセスの環境が `wC` でも、eventの値へ作る。周の途中で `origin.json` を書き換えても、検知済みeventの作り先は変わらない
- 再試行（`tests/test_watch_recovery_service.py`）: プロセスの環境は `wC`、event fileは `wA` のとき、再試行タブを `wA` に作る。event fileにも `event-origins/` にも値が無いときは `WatchPreconditionError("origin")` で、`records.jsonl` に `retry-sent` が追記されず、タブも作らない。`origin.json` や `origins/<issue>.json` があっても、retryはそれで補わない
- 旧eventの再起動後retry（`tests/test_watch_loop.py` と `tests/test_watch_recovery_service.py` を組み合わせる）: 作り先もmember記録も無い旧event Eを置く → loop（起動元 `wA`）の周でEのtriageを `wA` に作り、`event-origins/E` が `wA` → loopを終え、起動元 `wB` の新しいloopで周を回す（`origin.json` は `wB`）→ プロセスの環境 `wC` で `retry --event E` → 再試行タブは `wA`。新しいloopがEを再び扱っても `event-origins/E` は `wA` のまま
- 起動元が閉じられていた: 偽物の `create_tab` が `CLIExecutionError`（`workspace_not_found`）を投げるとき、triageは画面依存で作り直さず `launch_attempts` を数えて最後は `launch_failed`、`retry` は失敗を返しタブを作らない。どの経路でも workspace 無しの `create_tab` 呼び出しが起きない
- `--herdr-workspace` が無い: 内部loopの入口（`kaji_harness/watch/__main__.py` の `main`）が lockを取らずに exit 2
- 再利用（D6）: 別workspaceにある `kaji-watch` / series のシェル待ちタブは再利用せず起動元に作る。起動元にあれば再利用する。別workspaceで `run-series` が前景のseriesタブは起動済みとして扱い、新たに作らない
- 既存の `tests/test_watch_*.py`、`tests/test_run_watched_*.py`、`tests/test_self_command.py` がすべてgreen（偽物の引数を揃えたうえで回帰なし）

#### Largeテスト

実HerdrのUI確認と、実CLIのプロセス境界の検証（`large_local`）を分ける。

- **`large_local`（追加する）**: `tests/test_watch_cli_large_local.py` と同じ方式（実 `kaji` CLI を subprocess で起動、`outside_project_tmp_path` のrepository・artifacts、PATH先頭の fake `gh`、`HERDR_*` を除いた環境から必要な値だけを入れる）に、PATH先頭の fake `herdr` を足す。fake `herdr` は受け取ったargvを `tmp` のログ（JSON Lines）に追記し、`tab list` / `pane list` / `tab create` / `pane run` / `pane process-info` に固定のJSONを返す。`tab create` は `--workspace` の値をそのまま応答の `workspace_id` に入れ、未知のworkspace（例 `wGONE`）には `workspace_not_found` と exit 1 を返す。検証する経路:
  - `HERDR_ENV=1 HERDR_PANE_ID=wA:p1 HERDR_WORKSPACE_ID=wA kaji watch start` → fakeのログの `tab create` に `--workspace wA`、`pane run` のコマンドに `--herdr-workspace wA`。続けてそのコマンドの内部loopを `--herdr-workspace wA` 付きで1周だけ動かす代わりに、`kaji watch once`（`HERDR_WORKSPACE_ID=wA`）でlock取得後に `_watch/origin.json` が `wA` になることを確かめる
  - 続けて別プロセス `HERDR_WORKSPACE_ID=wC` で `kaji watch retry --event <wAを持つevent file> --reason ...` → fakeのログの `tab create` に `--workspace wA`（プロセスの `wC` ではない）
  - `herdr_workspace_id` を持たず `event-origins/` も無い旧event fileでの `kaji watch retry` → exit 2、`records.jsonl` に追記なし、fakeのログに `tab create` なし
  - 同じ旧event fileに `event-origins/<名>.json`（`wA`）を置き、`origin.json` を `wB` にした状態で `HERDR_WORKSPACE_ID=wC` の `kaji watch retry` → fakeのログの `tab create` に `--workspace wA`
  - `HERDR_WORKSPACE_ID` の無い環境での `kaji watch start` → exit 2、`origin.json` なし、fakeのログに `tab create` なし
  - `wGONE` を持つevent fileでの `kaji watch retry` → exit 3、fakeのログに `--workspace` 無しの `tab create` が無い
  - 内部loopの起動（`python -m kaji_harness.watch`）は `start` が `pane run` に渡すコマンドとしてログに残ることまでを確かめ、loop自体の周は Medium に任せる（長く動くプロセスをsubprocessで待たない）
  - `run_watched execute` は git push・GitHubへの書き込みを伴い fake の準備が大きいので `large_local` に入れない。execute の起動元の確定順序・拒否は Medium で、`execute` → `service.start` の配線は同じ `check_watch_preconditions` → `WatchContext` を使う `start` の `large_local` で代表させる
- **実HerdrのUI確認（追加しない）**: 別workspaceを画面で開いたままの起動と、runの停止を伴う確認は、CIでもworkflowの中でも確定的に再現できない。Herdr側の挙動（`--workspace` の効果と `workspace_not_found`）はIssue本文と本設計書の実ログで固定してある。Issueの「ワークフロー完了後の確認項目」に分離済み

### 長時間の受け入れの置き場所

- 該当なし。根拠: 入れ子の `kaji run`、外部agentを含むdogfooding、実Herdrでの受け入れはこのworkflowの中で行わない。実Herdrでの確認はIssue本文の `### ワークフロー完了後の確認項目` に既に分離されている。workflow内の検証は pytest（追加する `large_local` を含む。fake `gh` / `herdr` を使う数本のsubprocessで、既存の `tests/test_watch_cli_large_local.py` と同程度の数秒〜十数秒）と `make check` だけ

## 影響する文書

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択ではない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | なし | 開発手順は変わらない |
| docs/reference/ | なし | 規約は変わらない |
| docs/cli-guides/watch.md / watch.ja.md | あり | `start` の説明（`herdr tab create --label kaji-watch --no-focus`）に `--workspace` と、起動元を子のloopへ渡し、lockを取ったloopだけが記録すること（競合する `start` の結果）を足す。状態ファイルの一覧（`<artifacts>/_watch/`）に `origin.json`・`origins/<issue>.json`・`event-origins/` を足し、旧eventの作り先がtriage起動時に一度だけ確定し、retryはそれを読むだけであること、eventの `herdr_workspace_id` を説明する。起動元の寿命（「方針」の表と「起動の組み合わせごとの結果」の要約）を書く。`run_watched execute` の段の説明に、段5の前のmember起動元の記録、seriesタブの作り先、別workspaceからの再実行の拒否（exit 2）を足す。`HERDR_WORKSPACE_ID` の前提と、`retry` の起動元欠落の exit 2 を足す |
| `.claude/skills/run-watched` / `watch-triage` | 確認のみ | 公開CLIの引数・出力は変えないので、手順の変更は不要の見込み。implementで記述を確認する |
| AGENTS.md | なし | 規約は変わらない |

## 参考（一次情報）

| 情報源 | URL・パス | 根拠（引用・要約） |
|---|---|---|
| Issue #627 本文 | https://github.com/apokamo/kaji/issues/627 | OB/EBの実ログ（`w4:t33` / `w1:tH`）、決定事項「起動したpaneのworkspaceに作る」、完了条件 |
| `herdr tab create --help`（herdr 0.9.5） | ローカルで実行 | `Options: --workspace <WORKSPACE_ID> / --cwd <PATH> / --label <TEXT> / --env <KEY=VALUE> / --focus / --no-focus` |
| `herdr tab list --help`（herdr 0.9.5） | ローカルで実行 | `--workspace <WORKSPACE_ID>` を受け付ける。引数なしの応答の各タブのキーは `agent_status, focused, label, number, pane_count, tab_id, workspace_id`（2026-12-05確認） |
| `herdr --skill`（herdr 0.9.5） | ローカルで実行 | 「An omitted `pane split` target uses the calling pane … Other commands may use the UI-focused pane …」「Do not rely on another client's focused pane.」 |
| 存在しないworkspaceへの `tab create` | 2026-12-05、herdr 0.9.5でローカル実行 | `{"error":{"code":"workspace_not_found","message":"workspace wZZZ999 not found"},"id":"cli:tab:create"}`、exit 1、タブは作られない |
| `create_tab` の実装 | `kaji_harness/interactive_terminal_herdr.py:1949` | `--workspace` を渡していない |
| 呼び出し元 | `kaji_harness/scripts/run_watched.py:808`、`kaji_harness/watch/service.py:87`・`295`、`kaji_harness/watch/loop.py:629`、`kaji_harness/watch/herdr.py:122` | 4か所すべてworkspaceを渡していない |
| 状態ファイルの扱い | `kaji_harness/watch/store.py:74`（`load_state`）、`kaji_harness/watch/models.py`（`_Strict`, `WatchState`） | 壊れた状態は退避して空から始める。`extra="forbid"` |
| 前提確認 | `kaji_harness/watch/preflight.py:41`（`check_herdr`） | `HERDR_ENV=1` と `HERDR_PANE_ID` を確認している。`HERDR_WORKSPACE_ID` は読んでいない |
| 導入の経緯 | コミット `714a657`、`draft/design/issue-543-feat-series-issue-cli-skill.md` | タブの作り方を決めた。作り先workspaceの検討は無い |
| テスト規約 | `docs/dev/testing-convention.md` | テストのサイズの定義と、省略の正当な理由 |
| テストのサイズ | `docs/reference/testing-size-guide.md:26`、`:78` | 実CLIのsubprocessはLarge。`large_local` は「With subprocess / no external network (kaji's own CLI, etc.)」で `make test-large-local` |
| 既存の large_local の方式 | `tests/test_watch_cli_large_local.py` | 「実 `kaji` CLI を subprocess で起動し、PATH 先頭の fake `gh` で外部依存なしに parser → command → package の配線を通しで検証する」。`HERDR_*` を除いた環境で動かす |
| series起動の順序 | `kaji_harness/scripts/run_watched.py:818`〜`838`（`_Executor.run`） | 段5 `label` → 段6 `launch` → `watch_start()` の順。起動元は段5の前に確定させる |
| retryの枠消費の順序 | `kaji_harness/watch/service.py`（`retry`、#590のコメント） | 「上限枠を消費する記録より前に、タブで流すコマンドまで組み立てる」。起動元の検査もこの前に置く |
| design review の指摘 | https://github.com/apokamo/kaji/issues/627#issuecomment-7417888810 | Finding 1（起動元の寿命・確定順序）、Finding 2（large_local） |
| watch CLIの文書 | `docs/cli-guides/watch.md:52`、`:165` | `start` の説明と状態ファイルの一覧（更新対象） |

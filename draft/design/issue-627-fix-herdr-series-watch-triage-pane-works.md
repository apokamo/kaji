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

- 新しい永続ファイル `<artifacts>/_watch/origin.json`（Pydantic、`extra="forbid"`）

```json
{"schema_version": 1, "herdr_workspace_id": "w1", "pane_id": "w1:pJ8", "recorded_at": "2026-12-05T...Z"}
```

- `run_watched execute` の receipt（`Receipts`）に `herdr_workspace_id: str | None = None` を追加（記録の証拠。既定値付きなので既存のreceiptも読める）
- タブはすべて `--workspace <起動元>` 付きで作られる。公開CLIの出力（`watch started (pane …)`、`execute` のJSON、`retry` のJSON）の形式は変えない

### 使用例

```python
# kaji_harness/watch/service.py（start）
origin = context.herdr_workspace_id  # 呼び出したpaneのworkspace
store.save_origin(WatchOrigin(herdr_workspace_id=origin, pane_id=context.herdr_pane_id, recorded_at=now))
_, pane_id = herdr.create_tab(WATCH_TAB_LABEL, context.config.repo_root, origin)

# kaji_harness/watch/loop.py（triage）/ service.py（retry）
origin = store.load_origin()  # 無ければ WatchPreconditionError("origin", ...)
tab_id, pane_id = herdr.create_tab(label, deps.repo_root, origin.herdr_workspace_id)
```

## 制約と前提

- Herdr 0.9.5 の `herdr tab create --workspace` と、paneの `HERDR_WORKSPACE_ID` に依存する
- 存在しないworkspaceを指定した `tab create` は、何も作らずに失敗する（2026-12-05、herdr 0.9.5で確認。`herdr tab create --workspace wZZZ999 --cwd /tmp --label probe-627-nows --no-focus` → `{"error":{"code":"workspace_not_found","message":"workspace wZZZ999 not found"},"id":"cli:tab:create"}`、exit 1）。`_run_herdr_json` はこれを `CLIExecutionError` にする
- `_watch/state.json`（`WatchState`）はloopがメモリ上の状態を周ごとに丸ごと書き戻すため、別プロセス（`kaji watch start`）がそこへ書くと上書きの競合が起きる。また `extra="forbid"` で、壊れていれば退避して空から始めるため、古いkajiが新しい項目を読むと状態を失う。起動元は別ファイルに置く
- watchの単位はrepository（artifacts dir）ごとに1つ（lock）。起動元もrepositoryごとに1つ持つ
- 公開CLIの引数・出力形式は変えない（`docs/cli-guides/watch.md` の契約を保つ）

## 方針

最小の変更で、作り先の決定を「画面の状態」から「記録された起動元」へ移す。

- **D1 `create_tab` がworkspaceを受け取る**: `create_tab(herdr, *, label, cwd, workspace)` が `["tab", "create", "--workspace", workspace, "--cwd", str(cwd), "--label", label, "--no-focus"]` を組み立てる。`workspace` は必須（省略して画面依存に戻る道を型で塞ぐ）。`HerdrClient` Protocol・`CliHerdrClient`・テストの偽物（`tests/test_run_watched_execute.py:112`、`tests/test_watch_loop.py:109`、`tests/test_self_command.py:103`）も同じ引数に揃える
- **D2 起動元を読む**: `check_herdr` が `HERDR_WORKSPACE_ID` も読み、`WatchContext.herdr_workspace_id` に入れる。Herdrを要求する入口（`start` / `retry` / `once`（dry-runでない）/ 内部loop / `run_watched execute`）で `HERDR_WORKSPACE_ID` が空なら、既存の `HERDR_PANE_ID` 欠落と同じく `WatchPreconditionError("herdr", ...)`（exit 2）。`probe_herdr` の読み取り入口では従来どおりエラーにしない
- **D3 起動元を記録する場所**: `<artifacts>/_watch/origin.json`（`WatchOrigin` モデル、`WatchStore.save_origin` / `load_origin`、`_write_atomic` で原子的に置き換え）。記録するのは「監視を始める入口」= `kaji watch start`（`run_watched execute` は内部で `service.start` を呼ぶので同じ経路）と `kaji watch once`（dry-runでない。lockを取った後）。`start` は lockが既に取られている（`watch already running`）場合も記録を更新する（最後に起動した者が勝つ）
- **D4 記録を使う**:
  - seriesタブ（`run_watched.py` `launch`）: `ExecuteDeps` に `herdr_workspace: str` を足し、`context.herdr_workspace_id` を渡す。`Receipts.herdr_workspace_id` に記録してから `create_tab(..., workspace)`
  - `kaji-watch` タブ（`service.start`）: 記録した後、`context.herdr_workspace_id` へ作る
  - triageタブ（`loop._launch_triage`）: タブを作る直前に `store.load_origin()` を読み、その `herdr_workspace_id` へ作る（周ごとに読むので、`start` による更新が反映される）。プロセスの環境変数は使わない
  - 再試行タブ（`service.retry`）: `store.load_origin()` の `herdr_workspace_id` へ作る。プロセスの環境変数は使わない
- **D5 起動元が無い・閉じられていたとき**: 止める（今の動き＝画面依存には戻さない）
  - `origin.json` が無い・壊れている: loopの起動時（`__main__`）と `retry` は `WatchPreconditionError("origin", "watch origin workspace is not recorded; run kaji watch start")`（exit 2）。loopの周の中でtriageを作る直前に読めなかった場合は、既存の起動失敗の扱い（警告を出し `launch_attempts` を数え、`MAX_LAUNCH_ATTEMPTS=3` 回で `launch_failed`）に乗せる
  - 起動元workspaceが閉じられていた: Herdrが `workspace_not_found` で失敗し、何も作らない。triageは上と同じ起動失敗の扱い、`retry` と `execute` は既存の予期しない失敗（exit 3）で、エラーメッセージに `workspace_not_found` が出る。事前の `herdr workspace get` 照会は足さない（`tab create` 自体が確定的に失敗し、作り損ねが起きないため）
  - `aborted` の報告（Issueへのコメントと通知）はtriageの起動と独立に動く（`loop._report_aborted`）ので、triageが起動できなくても停止は人に届く
- **D6 既存タブの再利用を起動元に限る**: `TabRef.workspace_id` を `herdr tab list` から読む。seriesタブ（`launch`）と `kaji-watch` タブ（`start`）で、labelの一致したタブを**シェル待ちとして再利用する**のは、そのタブが起動元workspaceにある場合だけ。起動元に無いシェル待ちのタブは無視して、起動元に新しく作る。seriesタブで前景が `run-series`（既に起動済み）の判定は、workspaceに関係なく従来どおり行う（二重起動を防ぐため）。triageの照合は変えない

擬似コード（`launch`）:

```python
tabs = [t for t in herdr.list_tabs() if t.label == label]
running = next((t for t in tabs if t.pane_id and foreground_has(herdr.pane_foreground(t.pane_id)[1], "run-series")), None)
if running: record and return               # 既存どおり（workspace不問）
reusable = next((t for t in tabs if t.workspace_id == origin and shell_only(t)), None)
pane_id = reusable.pane_id if reusable else herdr.create_tab(label, repo_root, origin)[1]
```

（receiptでpaneを補う既存の分岐、`busy` の扱いは保つ。実装では既存の構造を崩さずに条件を足す）

## 重要判断の出所

| 判断 | 方針 | 出所または仮定 | 設計での具体化 |
|---|---|---|---|
| タブを作るworkspace | 起動したpaneのworkspaceに作る | 人の決定（Issue本文「決定事項」、利用側の保守者、2026-12-04） | 4種すべてのタブに `--workspace` を渡す（D1・D4）。`workspace` 引数を必須にして画面依存に戻れなくする |
| triage・再試行は記録された起動元を使う | プロセスの `HERDR_WORKSPACE_ID` ではなく記録を使う | Issue本文「完了条件」（人が書いた受け入れ条件） | `origin.json` を読む（D4） |
| 起動元を持つ場所 | `<artifacts>/_watch/origin.json`（series YAMLにも `WatchState` にも置かない） | AI仮定。根拠: `WatchState` はloopが丸ごと書き戻すので別プロセスの書き込みと競合し、`extra="forbid"` + 壊れたら空から始める挙動のため古いkajiが読むと状態を失う。series YAMLはtrackedの保存形式で、series外のIssue（baseline）のtriageには使えない。別ファイルなら古いkajiは単に無視する（ファイルを消せば元に戻せる、two-way door）。review-designで確認 | `WatchOrigin` モデル、`save_origin` / `load_origin`（D3） |
| 複数回の起動での上書き | 最後に `start` / `once` した者の起動元が勝つ（loopが動いていても更新） | AI仮定。根拠: watchはrepositoryごとに1つで、その時点で利用者が操作しているのは最後に起動したpaneのworkspace。Issueの事例はrepositoryとworkspaceが1対1。Issueごとに起動元を持つ案は、series外のIssueに起動元が無く複雑になるので採らない。review-designで確認 | D3 |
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
- `check_herdr` / `check_watch_preconditions`: `HERDR_WORKSPACE_ID` を `WatchContext.herdr_workspace_id` に入れる。`require_herdr` で空なら `WatchPreconditionError("herdr")`、`probe_herdr` では `None` のまま
- `WatchOrigin` の検証（`extra="forbid"`、`schema_version`）と `WatchStore.save_origin` / `load_origin` の往復、無い・壊れているときの扱い（`tests/test_watch_store.py`、`tmp_path`）

#### Mediumテスト

Herdrを偽物に差し替え（既存の `FakeHerdr` に、`create_tab` が受け取ったworkspaceを記録させる）、artifactsは `tmp_path`。

- `run_watched execute`: 呼び出したpaneの `HERDR_WORKSPACE_ID`（例 `wA`）を `Receipts.herdr_workspace_id` に記録し、seriesタブと `kaji-watch` タブをどちらも `wA` に作る。`origin.json` に `wA` が記録される（`tests/test_run_watched_execute.py`）
- `kaji watch start`: lockが取られていても `origin.json` を更新する。`kaji-watch` タブを起動元に作る（`tests/test_watch_cli.py` または `tests/test_watch_loop.py`）
- triage: loopのプロセスの環境は `wB`、`origin.json` は `wA` のとき、triageタブを `wA` に作る（`tests/test_watch_loop.py`）
- 再試行: プロセスの環境は `wB`、`origin.json` は `wA` のとき、再試行タブを `wA` に作る（`tests/test_watch_recovery_service.py`）
- 起動元が閉じられていた: 偽物の `create_tab` が `CLIExecutionError`（`workspace_not_found`）を投げるとき、triageは画面依存で作り直さず `launch_attempts` を数えて最後は `launch_failed`、`retry` は失敗を返しタブを作らない。どの経路でも workspace 無しの `create_tab` 呼び出しが起きない
- `origin.json` が無い: `retry` と内部loopの起動が `WatchPreconditionError("origin")`（exit 2）
- 再利用（D6）: 別workspaceにある `kaji-watch` / series のシェル待ちタブは再利用せず起動元に作る。起動元にあれば再利用する。別workspaceで `run-series` が前景のseriesタブは起動済みとして扱い、新たに作らない
- 既存の `tests/test_watch_*.py`、`tests/test_run_watched_*.py`、`tests/test_self_command.py` がすべてgreen（偽物の引数を揃えたうえで回帰なし）

#### Largeテスト

- 追加しない。理由: 実際のHerdrの画面操作（別workspaceへの切り替え）とrunの停止が必要で、CIでもworkflowの中でも確定的に再現できない。Herdr側の挙動（`--workspace` の効果と `workspace_not_found`）はIssue本文と本設計書に実ログで固定してあり、kaji側の責務は「正しい引数を渡す」ことでMediumで判定できる。実環境での確認はIssueの「ワークフロー完了後の確認項目」に分離済み

### 長時間の受け入れの置き場所

- 該当なし。根拠: 入れ子の `kaji run`、外部agentを含むdogfooding、実Herdrでの受け入れはこのworkflowの中で行わない。実Herdrでの確認はIssue本文の `### ワークフロー完了後の確認項目` に既に分離されている。workflow内の検証は pytest と `make check` だけ

## 影響する文書

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択ではない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | なし | 開発手順は変わらない |
| docs/reference/ | なし | 規約は変わらない |
| docs/cli-guides/watch.md / watch.ja.md | あり | `start` の説明（`herdr tab create --label kaji-watch --no-focus`）に `--workspace` と起動元の記録を足す。状態ファイルの一覧（`<artifacts>/_watch/`）に `origin.json` を足す。`run_watched execute` の段の説明にseriesタブの作り先を足す。`HERDR_WORKSPACE_ID` の前提を足す |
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
| watch CLIの文書 | `docs/cli-guides/watch.md:52`、`:165` | `start` の説明と状態ファイルの一覧（更新対象） |

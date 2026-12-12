# [設計] kaji が Herdr pane を閉じても recorder が terminal.log.state に終了状態を書く

Issue: #648

## 概要

PTY recorder（`kaji_harness/interactive_terminal_recorder.py`）は、`_relay()` が子の EOF で正常に戻った場合にしか
`terminal.log.state` を更新しない。kaji が pane を閉じたとき（close-on-verdict／prune／timeout）は SIGHUP の既定動作で
即死するため、状態が `recording` のまま残り、ADR 007 v5「記録の完全性」と食い違う。recorder に SIGHUP／SIGTERM の
終了処理を加え、子を止めて PTY を EOF まで吸い出してから `complete` を書くことで、実装を ADR の契約へ合わせる。

## 背景・目的

### Observed Behavior（OB）

#466 の実機スモークテスト（2026-11-07、WSL2、Herdr 0.9.5、kaji main `6210fbc`）の所見 2
（https://github.com/apokamo/kaji/issues/466#issuecomment-6703439735 ）。kaji が pane を閉じた attempt はすべて
`recording`、agent が自分で `/exit` した attempt だけ `complete` だった（実ログは Issue #648 本文の OB 節）。

```
261107150756/steps/agy-fresh/attempt-001/terminal.log.state: recording        # close-on-verdict=true
261107145230/steps/codex-resume/attempt-001/terminal.log.state: recording     # timeout
261107150910/steps/claude-hold/attempt-001/terminal.log.state: complete       # agent が自分で /exit
```

同じ挙動は既存の恒久テストがローカルで再現しており、しかも `recording` を期待値として固定している。

- `tests/test_interactive_terminal_recorder_large_local.py::TestInterruptAndClose::test_outer_close_terminates_recorder_and_child`
  （外側 PTY の master を close → `("recording", None)` を assert）
- 同 `test_sigterm_terminates_recorder_and_child`（recorder に SIGTERM → `("recording", None)` を assert）

### Expected Behavior（EB）

`docs/adr/007-interactive-terminal-runner.md` v5「記録の完全性」:

> recorder は `terminal.log.state`（固定長）に `recording` / `complete` / `incomplete <ERRNO>` を書く。……残余リスク:
> 状態の上書きと unlink の両方が失敗した場合だけ、欠落があっても `recording` が残る。

すなわち、記録を終えた recorder は終了状態（欠落がなければ `complete`、log 書き込み失敗があれば `incomplete <ERRNO>`）
を残し、`recording` が最後まで残るのは例外的な場合に限られる。kaji が pane を閉じる経路は通常経路（close-on-verdict の
既定は true）なので、ここで `recording` が残るのは契約違反である。

### 再現手順（Steps to Reproduce）

実機（Issue 本文の手順）:

1. 前提: Herdr pane 内（`HERDR_ENV=1`）、`agent_runner = "interactive_terminal"`、backend は `herdr`
2. agent が verdict を書いて終わる 1 step の workflow を close-on-verdict=true で `kaji run` する
3. kaji が pane を閉じた後の `.kaji-artifacts/<issue>/runs/<run>/steps/<step>/attempt-001/terminal.log.state` → `recording`

ローカルの最小再現（実機不要）:

1. `pty.fork` で外側 PTY（Herdr pane 相当）を作り、その中で recorder に `hang` モードの fake agent を記録させる
2. 子の出力 `BEFORE-CLOSE` を読んだ後、外側 PTY の master を close する（または recorder に SIGTERM を送る）
3. recorder の終了後に `read_recorder_state(terminal_log)` → `("recording", None)`

（上記 2 テストがこの手順そのもの。`pytest -m large_local tests/test_interactive_terminal_recorder_large_local.py -k "outer_close or sigterm"`）

### 根本原因

**why**: `run()` は `_relay()` が戻った直後にだけ `state.mark_complete()` を呼ぶ
（`interactive_terminal_recorder.py` の `run()`、`_relay(...)` の次行）。`_relay()` が戻らずにプロセスが終わる経路では、
状態ファイルは `_StateFile.create()` が書いた `recording` のまま残る。recorder は SIGHUP／SIGTERM の handler を登録して
いない（登録しているのは SIGWINCH だけ）ため、次のどの経路でも Python の `finally` すら実行されずに即死する。

| 終了経路 | recorder に届くもの | 現状の state |
|---|---|---|
| agent 自身の終了（`/exit` 等） | 内側 PTY の EOF（Linux は `EIO`） → `_relay()` が return | `complete` |
| kaji の close-on-verdict／prune／timeout（`herdr pane close`） | 外側 PTY の hangup による SIGHUP（controlling process への kernel の SIGHUP。Herdr は portable-pty を使っており、子の kill も SIGHUP から始める） | `recording` |
| 外部からの SIGTERM | SIGTERM | `recording` |
| SIGKILL | 捕捉不能 | `recording` |

つまり原因は「SIGHUP 固有」ではなく、**`_relay()` が正常 return しない終了経路のすべてで終了状態を書く処理が無い**こと。
log 書き込み失敗（`incomplete`）と上書き失敗（unlink）は考慮されていたが、プロセス終了経路の分析が ADR の残余リスクから
漏れていた。

**since when**: recorder 導入時（#515、`bac61f5 feat: add PTY recorder ...`／`8b02d07 fix: address PR review feedback for #515`）
から。導入時の large_local テストが `recording` を期待値として固定したため、ADR とテストの食い違いが検出されなかった。

**同じ根本原因による他の不具合の調査**（完了条件 3）:

| 箇所 | 影響 | 判断 |
|---|---|---|
| `interactive_terminal_herdr.py::_transcript_metadata()` の `transcript_recorder_state` | verdict 経路・timeout 経路とも `pane-metadata.json` は pane close の**後**に書かれる（`_finish_verdict_pane()` → `_write_herdr_metadata()`、`_raise_step_timeout()` 内の close → metadata）。修正前は常に `recording` を記録していた | recorder 修正で、close が recorder の終了を待つ場合は `complete` になる。close の確認（`pane list` から消えたこと）と recorder の終了処理の完了には順序保証が無いため、`recording` のスナップショットが残る可能性はある。metadata は書いた時点のスナップショットであり、正本は `terminal.log.state` であることを docs に明記する（コード変更なし） |
| 同 `transcript_truncated` | `recording` → `false`（既知の欠落なし）。修正前は、kaji が閉じた pane で吸い出されなかった byte があっても `false` だった | 修正後は close 時に EOF まで吸い出すので `complete` → `false` が正しい意味になる。マッピング自体は変更しない |
| 同 `_recorded_exit_detail()` の警告条件 | `incomplete`／`unknown` のときだけ「transcript may be incomplete」を付ける。`recording` では付かないので誤警告は出ていない（Issue の深刻度評価どおり） | 変更なし。この経路（verdict 前に shell へ戻った）は子の EOF 後なので recorder は既に `complete` を書いている |
| `_raise_agent_pane_vanished()` の付記と `_terminal_log_ends_with_agent_interrupt()` | 後者は `complete` のときだけ末尾の中断表示を判定する。修正前、verdict 前に pane が外部から閉じられた場合は `recording` で常に `False` | 修正後は外部 close でも `complete` になり、末尾判定が働く。末尾が Codex の中断表示で終わるなら `AgentPaneInterruptedError` になる。記録が確定した後の判定なので #579 の設計意図（「`complete` 以外では末尾が確定しない」）と整合する。挙動変化として記録し、既存テストで回帰を確認する |
| `run()` の `finally` の `termios.tcsetattr()` | 外側 PTY が hangup した後は `EIO`（`termios.error`）になりうる。修正前は SIGHUP で即死するため到達しなかった | handler を入れると到達するので、`termios.error` を握りつぶし、後続の close・子の回収を必ず行う（本修正のスコープ内） |

## インターフェース

### 入力

変更なし。`<python> -I interactive_terminal_recorder.py <terminal_log> -- <argv...>`（Herdr backend が pane 内で起動）。

新たに recorder が扱うシグナル: `SIGHUP`、`SIGTERM`（親プロセスで `pty.fork()` 後に handler を登録）。

### 出力

`terminal.log.state`（固定長 32 byte、値の集合は変更なし: `recording` / `complete` / `incomplete <ERRNO>`）。

| 終了経路 | 修正前 | 修正後 |
|---|---|---|
| 子の EOF | `complete`（書き込み失敗時は `incomplete <ERRNO>`） | 同じ |
| SIGHUP／SIGTERM、吸い出しが EOF に達した | `recording` | `complete`（書き込み失敗があれば `incomplete <ERRNO>` のまま） |
| SIGHUP／SIGTERM、吸い出しが期限内に EOF に達しない（子孫が PTY を開いたまま残る） | `recording` | `recording`（残余リスクとして docs に記載） |
| SIGKILL、handler 登録前のシグナル | `recording` | `recording`（残余リスクとして docs に記載） |

recorder の終了ステータス: シグナルで終了した場合は、後始末の後に既定動作へ戻して同じシグナルで自分を終了させる
（修正前と同じく「シグナルで死んだ」ステータスを親が観測する。kaji はこの値を完了判定に使わない — ADR 007 v5）。

`pane-metadata.json` の項目と値の集合は変更なし。

### 使用例

```python
# kaji 側の読み取りは変更なし
state, error = interactive_terminal_recorder.read_recorder_state(terminal_log)
# kaji が pane を閉じた attempt でも、修正後は ("complete", None) になる
```

## 制約・前提条件

- recorder は標準ライブラリのみに依存し、`kaji_harness` を import しない（`tests/test_interactive_terminal_common.py` が強制）
- Python のシグナル handler は main thread で bytecode の間に実行される。handler から例外を投げると、`_write_all()` の途中
  （chunk の一部だけ log に書いた時点）で中断しうる。その場合に `complete` と書くと欠落を隠すので、**handler から例外を
  投げない**。handler は何もしない（既定動作を無効化するためだけに置く）で、`signal.set_wakeup_fd()` の self-pipe を
  `select()` の監視対象に加え、relay ループが chunk の境界で終了要求を検知する（PEP 475 により `select()` は handler が
  例外を投げなければ自動で再試行されるため、wakeup fd が無いとブロックし続ける）
- Linux の PTY master は、slave 側の fd がすべて閉じた後、kernel のバッファに残った byte を返してから `EIO` を返す
  （`n_tty_read()` は `TTY_OTHER_CLOSED` のとき flip buffer の処理を待ってから `EIO` を返す）。既存の `_read_master()` は
  これを EOF として扱っている。したがって「子を止めて `EIO` まで読む」ことで、子が書いた byte をすべて log に残せる
- Herdr 0.9.5 は portable-pty を内蔵している（`herdr` バイナリの文字列 `portable-pty/src/unix.rs` で確認）。portable-pty の
  子の kill は SIGHUP を送り、短い猶予（数百 ms 以内）の後に SIGKILL へ進む。したがって終了処理は短い上限
  （`_TERMINATION_DRAIN_SECONDS`、目安 0.1 秒）内に終える。上限を超えると SIGKILL で `recording` が残りうる
- 子（`pty.fork()` の子）は内側 PTY の session leader で、その process group の leader でもある

## 方針

最小限の変更で、`interactive_terminal_recorder.py` に閉じる（herdr 側のコード変更なし）。

```text
run():
    ... log / state を開く、pty.fork() ...
    wakeup_r, wakeup_w = os.pipe()（両端 nonblocking）
    previous_wakeup = signal.set_wakeup_fd(wakeup_w)
    previous_hup/term = signal.signal(SIGHUP/SIGTERM, _noop_handler)
    terminated: int | None = None
    try:
        raw mode / SIGWINCH は従来どおり
        terminated = _relay(master, stdin_fd, sink, mirror, read_master, wakeup_fd=wakeup_r)
            # 子の EOF → None、wakeup fd に signum が届いた → その signum（chunk の境界でだけ返る）
        if terminated is None:
            state.mark_complete()                       # 従来どおり
        else:
            SIGHUP/SIGTERM を SIG_IGN にする（吸い出し中の再シグナルで中断しない）
            子の process group へ SIGKILL（失敗時は子 pid へ）
            if _drain_until_eof(master, sink, read_master, budget=_TERMINATION_DRAIN_SECONDS):
                state.mark_complete()                   # incomplete 済みなら no-op（既存の _StateFile の挙動）
            # EOF に達しなければ recording のまま（残余リスク）
        finished = True
    finally:
        tcsetattr は termios.error / OSError を握りつぶす
        SIGWINCH / SIGHUP / SIGTERM の handler と wakeup fd を元に戻し、pipe を閉じる
        master / log / state を閉じる
        not finished なら従来どおり子を SIGKILL
    子を waitpid で 1 回だけ回収する
    terminated があれば _Terminated(signum) を送出（run() はライブラリ関数なので自分を kill しない）
    それ以外は子の exit code を返す

main():
    try: return run(...)
    except _Terminated as exc:
        signal.signal(exc.signum, SIG_DFL); os.kill(os.getpid(), exc.signum)   # 同じシグナルで終了
```

`_drain_until_eof()`: 期限まで `select([master], timeout=残り時間)` → `read_master()`。`b""`（EIO）なら `True`、データは
`sink.write()` だけに渡す（外側 pane は閉じているので mirror は使わない）、期限切れなら `False`。`BlockingIOError` は
読めるデータが無いだけなので継続。

設計上の注意:

- `complete` の意味は「子の出力を EOF まで log に書いた（書き込み失敗なし）」のまま変えない。シグナル経路でも EOF に
  達した場合にしか `complete` を書かないので、意味の拡張は不要
- 子は従来どおり recorder の終了時に止める（修正前も pane close で子は終了していた。`test_outer_close_...` の
  `_assert_gone(agent_pid)`）。SIGKILL を使うのは portable-pty の猶予内に終えるため
- 吸い出し中に `_LogSink` が書き込みに失敗した場合は既存の処理で `incomplete <ERRNO>` になり、`mark_complete()` は no-op

ドキュメントの整合:

- ADR 007 v5「記録の完全性」: シグナル（SIGHUP／SIGTERM）で終わる場合も、子を止めて EOF まで記録してから状態を書くことを
  追記する。残余リスクに「SIGKILL など捕捉できない終了、handler 登録前のシグナル、吸い出しの期限内に EOF に達しない場合
  （PTY を開いたまま残る子孫がいる）」を加える。`pane-metadata.json` の `transcript_recorder_state` は書いた時点の
  スナップショットであることも書く。v5 の決定の趣旨は変わらないため、改訂履歴に新しい版は起こさず、当該項に
  「Issue #648 で補正」と注記する
- `docs/cli-guides/interactive-terminal-runner.md`／`.ja.md` の Recorder state 項: 同じ内容を反映する

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| recorder の挙動と ADR のどちらに合わせるか | recorder を ADR に合わせる（実装修正）。ADR は残余リスクの列挙だけを補正する | **AI の仮定**（Issue 本文「重要判断」で未決・双方向ドアと明記。#466 所見 2「ADR の記述修正か recorder の SIGHUP 処理のどちらかで揃える」）。根拠: (1) kaji が pane を閉じるのは通常経路なので、docs 修正だけでは状態ファイルが「記録を終えたか」を表せないまま残る（Issue の影響範囲の記述）、(2) 完了条件の「修正前 FAIL・修正後 PASS の再現テスト」は実装修正でしか意味を持たない、(3) Linux PTY の EOF 意味論により `complete` の意味を変えずに書ける。review-design で再検査する | handler は例外を投げず wakeup fd で chunk 境界に検知、子を止めて EOF まで吸い出した場合だけ `complete` |
| SIGHUP で終了したとき、欠落がないことを保証して `complete` と書けるか（Issue の未決事項） | EOF に達した場合に限り書ける。達しなければ `recording` を残す | **AI の仮定**（根拠: Linux `n_tty_read()` の `TTY_OTHER_CLOSED` 処理、PEP 475 のシグナル再試行、既存 `_read_master()` の EIO=EOF 扱い）。large_local テストで実 PTY 上の挙動を検証し、merge 後の Herdr 実機確認（Issue の「ワークフロー完了後の確認項目」）で最終確認する | 吸い出し期限 `_TERMINATION_DRAIN_SECONDS`（目安 0.1 秒）。期限は portable-pty の SIGKILL への猶予より短くする |
| 状態値の集合 | 変更しない（新しい状態値を足さない） | **AI の仮定**（根拠: 値を足すと `read_recorder_state()`・`transcript_truncated` の対応表・docs の値一覧に波及し、bug 修正の最小変更の原則に反する。`complete` の意味を変えずに済むため不要）。review-design で再検査する | — |
| 扱うシグナル | SIGHUP と SIGTERM | **AI の仮定**（根拠: pane close で届くのが SIGHUP、既存テストが SIGTERM の終了経路を持つ。SIGINT は raw mode で子へバイトとして渡り、recorder に届く既知の経路が無い）。review-design で再検査する | handler 登録は `pty.fork()` 後の親でだけ行う |
| herdr 側（metadata の書き込み時期） | コード変更なし。スナップショットであることを docs に書く | **AI の仮定**（根拠: 正本は状態ファイル。close 後に待ち合わせを足すと全 step の後処理が遅れ、SIGKILL 経路では待ちが無駄になる）。review-design で再検査する | — |
| ソースオブトゥルース | ADR 007 v5 と recorder 実装 | Issue 本文「重要判断」（#515） | ADR の契約（状態値・意味）は維持し、残余リスクの列挙だけ実態に合わせる。正本の格下げはしない |

未決の一方向ドア: なし（状態ファイルは内部契約で、形式・値の集合を変えない。データ移行なし。いずれの判断も後の PR で戻せる）。

## テスト戦略

### 変更タイプ

- 実行時コード変更（`kaji_harness/interactive_terminal_recorder.py`）＋ docs 更新

再現テスト（bug 必須）: `test_outer_close_terminates_recorder_and_child` と `test_sigterm_terminates_recorder_and_child` の
期待値を `("complete", None)` に変える。修正前は `recording` になって FAIL し、修正後に PASS する。**実ログによる代替**:
修正前の FAIL ログは Issue 本文の OB 実ログ（#466 所見 2）で代替する（Issue 完了条件で許可済み）。修正後の PASS 確認は省略しない。

### Small tests

- `_drain_until_eof()`: fake `read_master` で「データ → データ → `b""`」なら全データを sink に書いて `True`、
  「`BlockingIOError` が続いて期限切れ」なら `False`、sink の書き込み失敗時に `incomplete` が保たれる（その後の
  `mark_complete()` が no-op）
- `main()`: `run()` が `_Terminated(signum)` を送出したときに、handler を既定へ戻して自分へ同じシグナルを送る
  （`os.kill`／`signal.signal` を monkeypatch して呼び出しを検証）

### Medium tests

- `_relay()` に wakeup fd（`os.pipe()`）を渡し、pipe に signum の byte を書くと chunk の途中ではなくループの境界で
  その signum を返す。EOF のときは `None` を返す（従来の戻り方）
- `run()` の finally で `termios.tcsetattr()` が `termios.error` を投げても、close・子の回収・state の書き込みが
  行われる（`tcsetattr` を monkeypatch、既存の `TestOuterTerminalRestore` の構成に倣う。`run()` は自分を kill しない
  ので in-process で呼べる。シグナルを実際に送る検証は Large の subprocess 側で行う）

### Large tests

`tests/test_interactive_terminal_recorder_large_local.py`（`large`／`large_local`、実 PTY・実プロセス）:

- 外側 PTY の master を close（Herdr の pane close 相当）→ recorder が終了し、子も消え、`BEFORE-CLOSE` が log にあり、
  state が `complete`（再現テスト）
- recorder に SIGTERM → recorder は SIGTERM で終了（`-SIGTERM`、従来どおり）、子も消え、state が `complete`（再現テスト）
- close の直前に子が大量に書いた出力（吸い出しが必要な量）が log に欠けずに残る（`complete` が欠落を隠していないこと）
- 子孫が別 process group で PTY を開いたまま残る場合、期限内に EOF に達しないので state は `recording` のまま
  （ADR の残余リスクの記述と一致すること）。fake agent に該当モードを追加する
- 既存の `test_ctrl_c_key_reaches_child_as_sigint`、`TestOuterTerminalRestore`、Herdr backend の既存テスト
  （`_terminal_log_ends_with_agent_interrupt` を含む）が green のまま

Herdr 実機の確認は CI で再現できないため恒久テストにせず、Issue の「ワークフロー完了後の確認項目」で行う。

### 長時間 acceptance の配置

なし。根拠: 追加する検証は pytest（large_local は各テストに deadline を持ち秒単位）と `make check` だけで、nested
`kaji run` や外部 agent を含む dogfooding は無い。Herdr 実機確認は merge 後の確認項目として workflow 外に分離済み。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/007-interactive-terminal-runner.md | あり | v5「記録の完全性」にシグナル終了時の扱いと残余リスクの補正、metadata がスナップショットであることを追記（Issue #648 の注記） |
| docs/ARCHITECTURE.md | なし | 構成・責務の変更なし |
| docs/dev/ | なし | 開発手順の変更なし |
| docs/reference/ | なし | 規約・API の変更なし |
| docs/cli-guides/interactive-terminal-runner.md／.ja.md | あり | Recorder state（記録状態）項の「`complete` after the child's EOF」と残余リスクを修正後の挙動に合わせる。Pane metadata 表の `transcript_recorder_state` にスナップショットである旨を補足 |
| AGENTS.md | なし | 規約の変更なし |

## 参照情報（Primary Sources）

| 情報源 | URL／パス | 根拠（引用・要約） |
|---|---|---|
| ADR 007 v5「記録の完全性」 | `docs/adr/007-interactive-terminal-runner.md`（107–113 行） | 「状態の上書きと unlink の両方が失敗した場合だけ、欠落があっても `recording` が残る」— EB の正本 |
| #466 実機記録（所見 2） | https://github.com/apokamo/kaji/issues/466#issuecomment-6703439735 | kaji が閉じた pane はすべて `recording`、agent 自身の終了だけ `complete` — OB の実ログ |
| recorder 実装 | `kaji_harness/interactive_terminal_recorder.py`（`run()`、`_relay()`、`_StateFile`、`_read_master()`） | `mark_complete()` は `_relay()` の return 後にだけ呼ばれる。SIGHUP／SIGTERM の handler 無し。`_read_master()` は EIO を EOF とみなす |
| 状態の読み取り側 | `kaji_harness/interactive_terminal_herdr.py`（`_transcript_metadata()`、`_recorded_exit_detail()`、`_terminal_log_ends_with_agent_interrupt()`、`_finish_verdict_pane()` 呼び出し後の `_write_herdr_metadata()`） | metadata は close 後に書かれる。警告は `incomplete`／`unknown` のときだけ。中断判定は `complete` のときだけ |
| 既存の再現テスト | `tests/test_interactive_terminal_recorder_large_local.py`（`TestInterruptAndClose`） | 外側 PTY close と SIGTERM の後に `("recording", None)` を期待値として固定している |
| Python `signal` | https://docs.python.org/3/library/signal.html | handler は main thread で実行される。`set_wakeup_fd()` は シグナル番号を fd に書き、`select()` 等を起こすために使う（fd は nonblocking が必要） |
| PEP 475 | https://peps.python.org/pep-0475/ | EINTR で中断されたシステムコールは、handler が例外を投げなければ自動で再試行される（wakeup fd が必要な理由） |
| Linux `n_tty_read()` | https://github.com/torvalds/linux/blob/master/drivers/tty/n_tty.c | 入力が無いとき `tty_buffer_flush_work()` で保留中のバッファ処理を待ち、それでも無く `TTY_OTHER_CLOSED` なら `-EIO` を返す — EOF（EIO）まで読めば子が書いた byte を取りこぼさない根拠 |
| portable-pty（wezterm） | https://github.com/wezterm/wezterm/blob/main/pty/src/lib.rs | 子の kill は SIGHUP を送り、短い猶予の間 `try_wait` で終了を待ってから SIGKILL へ進む — 吸い出し期限を短くする根拠。Herdr 0.9.5 が portable-pty を内蔵することはバイナリの文字列（`portable-pty/src/unix.rs`）で確認。Herdr の close がこの kill を呼ぶかは未確認のため、merge 後の実機確認で検証する |
| PTY recorder の導入 | #515（`bac61f5`、`8b02d07`） | 不具合の発生時期 |

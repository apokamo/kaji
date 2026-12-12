# [設計] terminal.log.state の `recording` の意味を ADR 007 と docs に実態どおり書く

Issue: #648

## 概要

PTY recorder（`kaji_harness/interactive_terminal_recorder.py`）は、子の EOF を見届ける前に外から止められると
（kaji の close-on-verdict／max-two の prune／timeout による pane close など）、`terminal.log.state` を `recording` のまま残す。
ADR 007 v5「記録の完全性」は「`recording` が残るのは上書きと unlink の両方が失敗した場合だけ」と書いており、実態と食い違う。
maintainer の決定（Issue コメント）に従い、recorder の挙動は変えず、ADR 007・cli-guides・recorder の module docstring を
実際の挙動に合わせて書き直す。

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

### Expected Behavior（EB）

recorder の実際の挙動と ADR 007 の記述が一致すること（Issue 本文 EB）。maintainer の決定
（https://github.com/apokamo/kaji/issues/648#issuecomment-7654315668 ）により、一致させる方向は **ADR 側の修正**。
修正後の契約は次のとおり（決定コメントの内容を具体化したもの）。

| 状態 | 意味 |
|---|---|
| `complete` | 子の出力を EOF まで log に書き切った（書き込み失敗なし）。意味は変えない |
| `recording` | recorder が子の EOF を見届ける前に止まった、またはまだ動いている。その時点までは書き込みの欠落を検出していない |
| `incomplete <ERRNO>` | log の書き込み失敗（欠落）を検出した |
| 状態ファイル無し（harness は `unknown`） | 欠落を検出したが状態を上書きできず unlink した、または読めない |

残余リスク（従来どおり）: 欠落を検出したのに `recording` が残るのは、上書きと unlink の両方が失敗した場合だけ。検出されない欠落（close 時点で kernel のバッファに残っていた出力）は別に扱う（「根本原因」の調査表と方針 1）。

### 再現手順（Steps to Reproduce）

実機（Issue 本文の手順）:

1. 前提: Herdr pane 内（`HERDR_ENV=1`）、`agent_runner = "interactive_terminal"`、backend は `herdr`
2. agent が verdict を書いて終わる 1 step の workflow を close-on-verdict=true で `kaji run` する
3. kaji が pane を閉じた後の `.kaji-artifacts/<issue>/runs/<run>/steps/<step>/attempt-001/terminal.log.state` → `recording`

ローカルの最小再現（実機不要、既存テスト）:

1. `pty.fork` で外側 PTY（Herdr pane 相当）を作り、その中で recorder に `hang` モードの fake agent を記録させる
2. 子の出力 `BEFORE-CLOSE` を読んだ後、外側 PTY の master を close する（または recorder に SIGTERM を送る）
3. recorder の終了後に `read_recorder_state(terminal_log)` → `("recording", None)`

`tests/test_interactive_terminal_recorder_large_local.py::TestInterruptAndClose` の
`test_outer_close_terminates_recorder_and_child`／`test_sigterm_terminates_recorder_and_child` がこの手順そのもの。

### 根本原因

**why（recorder 側の仕組み）**: `run()` は `_relay()` が子の EOF で正常に return した直後にだけ `state.mark_complete()` を呼ぶ
（`interactive_terminal_recorder.py` の `run()`、`_relay(...)` の次行）。recorder が登録しているシグナル handler は SIGWINCH だけで、
SIGHUP／SIGTERM は既定の動作（プロセスの即時終了）になる。このため外から止められると Python の `finally` も実行されず、
状態ファイルは `_StateFile.create()` が書いた `recording` のまま残る。

| 終了経路 | recorder に届くもの | 状態 |
|---|---|---|
| agent 自身の終了（`/exit` 等） | 内側 PTY の EOF（Linux は `EIO`）→ `_relay()` が return | `complete` |
| kaji の close-on-verdict／prune／timeout（`herdr pane close`） | 外側 PTY の hangup による SIGHUP（controlling process への kernel の SIGHUP） | `recording` |
| 外部からの SIGTERM／SIGKILL | SIGTERM／SIGKILL | `recording` |

**why（食い違いの原因）**: 挙動そのものは #515 の導入時から一貫しており、導入時の large_local テストも外部から止めた後の
`recording` を期待値として固定している。読み取り側（`_transcript_metadata()`、`_recorded_exit_detail()`）もこの意味で
実装されている。ADR v5 の「残余リスク」の文は、log の書き込み失敗（`incomplete`）と状態の上書き失敗（unlink）だけを
列挙し、プロセスが外から止められる経路を書き漏らしていた。**不具合は ADR と cli-guides の文章の側にある。**

**since when**: recorder 導入時（#515、`bac61f5 feat: add PTY recorder ...`／`8b02d07 fix: address PR review feedback for #515`）から。

**同じ根本原因による他の不具合の調査**（完了条件 3）:

| 箇所 | 現在の挙動 | 判断 |
|---|---|---|
| `interactive_terminal_herdr.py::_transcript_metadata()` の `transcript_recorder_state` | `pane-metadata.json` は verdict 経路（`_finish_verdict_pane()` の後）でも timeout 経路（`_raise_step_timeout()` の close の後）でも pane close の後に書かれ、`recording` を記録する | 修正後の契約どおり。recorder は止められた後に状態を書かないので、close 直後に読んでも値は決定的で、競合しない。変更なし |
| 同 `transcript_truncated` | `recording` → `false`（既知の欠落なし） | 修正後の契約（「その時点までは欠落を検出していない」）どおり。変更なし |
| `_recorded_exit_detail()` の警告条件 | `incomplete`／`unknown` のときだけ「transcript may be incomplete」を付ける | `recording` は既知の欠落なしなので警告しないのが正しい。変更なし |
| `_raise_agent_pane_vanished()` と `_terminal_log_ends_with_agent_interrupt()` | 後者は `complete` のときだけ末尾の中断表示を判定し、`recording` では `False` | 外から止められた記録は末尾が確定しないので判定しない、という #579 の設計どおり。変更なし |
| close 時点で kernel のバッファに残っていた出力 | recorder が読む前に止められると log に入らない | 「検出されない欠落」であり、`transcript_truncated=false`（既知の欠落なし）の定義と矛盾しない。黙らずに ADR と cli-guides に明記する |

結論: 同じ根本原因でコードの不具合になっている箇所は無い。直すのは文章（ADR、cli-guides の英日、recorder の module docstring）だけ。

## インターフェース

### 入力

変更なし。

### 出力

変更なし（`terminal.log.state` の値の集合、`pane-metadata.json` の項目と値、`_recorded_exit_detail()` の文言、recorder の終了ステータス）。
変わるのは文書に書かれた意味だけ。

### 使用例

`terminal.log.state` が `recording` の attempt について、docs に書く内容（確認できる範囲と不明な範囲を分ける）:

```text
state ファイルから言えること:
  recorder は子の EOF を見届けていない（まだ動いている、または EOF の前に止まった）。
  その時点までは書き込みの欠落を検出していない（transcript_truncated = false）。
  close 時点で kernel のバッファに残っていた出力は記録されていない場合がある（検出されない欠落）。

state ファイルだけでは言えないこと:
  recorder がまだ動いているか、止まったか。
    pane と recorder は寿命が別。recorder が SIGTERM 等で止まっても pane（中の shell）は残りうるので、
    pane が存在することは記録が続いている証拠にならない。記録中と言えるのは recorder プロセス自体の生存を
    確かめた場合だけ。
  誰が・なぜ止めたか（kaji の close-on-verdict／timeout、後続 step の prune、手動 close、SIGTERM 等）。

pane-metadata.json から言えること:
  書かれた時点のスナップショットでしかない。後で起きた prune や手動 close で、元 attempt の metadata は
  書き直されない。
  例: close_on_verdict = false で PASS して pane を残した attempt では、後で後続 step が prune した場合と
  利用者が手動で閉じた場合とで、元 attempt の close_on_verdict = false・close_error 無し・step 結果 PASS・
  state recording がすべて同じになり、区別できない。
  後続 attempt の pane-metadata.json の kaji_agent_panes_pruned にその pane ID があれば prune された証跡になる。
  そうした証跡が無ければ、止めた主体・理由は不明として扱う。
```

## 制約・前提条件

- recorder の挙動は変えない（maintainer の決定）。SIGHUP の handler、`complete` や新しい状態値を書く処理は入れない
- `complete` の意味（子の出力を EOF まで書き切った）は変えない
- 状態値の名前（`recording`）は変えない。名前と「外から止められた後」の実態のずれは、読み分けの説明で補う
- recorder は標準ライブラリだけに依存する単体スクリプト。module docstring の変更は挙動に影響しない
- ADR 007 の改訂履歴: v5 の決定の趣旨（状態ファイルで完全性を報告する）は変わらず、記述の誤りを直すだけなので、新しい版の行は
  起こさない。当該項に「Issue #648 で記述を補正」と注記する

## 方針

1. **ADR 007 v5「記録の完全性」**（`docs/adr/007-interactive-terminal-runner.md` 107–113 行）を書き直す。
   - 状態の意味を上の EB の表のとおりに書く（`recording` は「子の EOF の前に止まった、またはまだ動いている。その時点まで欠落は
     検出していない」）
   - recorder は外から止められたとき（kaji の pane close、prune、timeout、SIGTERM／SIGKILL）に状態を書かないこと、
     その結果 `recording` が残ることを書く
   - close 時点で kernel のバッファに残っていた出力は記録されない場合があり、これは検出されない欠落であることを書く
   - 残余リスクの文「状態の上書きと unlink の両方が失敗した場合だけ、欠落があっても `recording` が残る」は、
     「欠落を検出したのに `recording` が残る」場合の説明として維持する
   - 「Issue #648 で記述を補正」と注記する
2. **`docs/cli-guides/interactive-terminal-runner.md`／`.ja.md`**
   - Recorder state（記録状態）項: 「`complete` after the child's EOF」に加えて、EOF の前に止められた場合は `recording` が残ることと、
     上の「使用例」の内容（state だけでは recorder の生死も止めた主体も分からない。pane の存在は記録中の証拠にならない）を書く。
     英日の内容を揃える
   - Pane metadata 表の `transcript_recorder_state` の行に、metadata を書いた時点の値であること、`recording` は記録中または
     外から止められた後のどちらもありうること、後の prune や手動 close では書き直されないことを補足する
     （`transcript_truncated` の行の「no known loss」は維持）。止めた主体は、後続 attempt の `kaji_agent_panes_pruned` 等の
     証跡がある場合だけ分かり、無ければ不明と書く
3. **recorder の module docstring**（`interactive_terminal_recorder.py` 11–13 行）に、外から止められた場合は `recording` が残る旨を
   1 文足す（挙動の変更なし）
4. **既存の契約テスト**のうち、`recording` を期待値に持つ 2 つの large_local テストに、ADR 007 の契約を固定するテストであることを
   示す docstring を付ける（将来の変更者が「不具合の期待値」と誤解して書き換えないため。assert は変えない）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| recorder の挙動と ADR のどちらに合わせるか | ADR 側を修正する。recorder に SIGHUP の処理を入れない | **人間の決定**: maintainer の Issue コメント（https://github.com/apokamo/kaji/issues/648#issuecomment-7654315668 、2026-12-13）。根拠: SIGHUP では欠落なしを保証できない、harness の読み取りと競合する、読み取り側はすでにこの意味と合っている、双方向ドア | ADR・cli-guides（英日）・module docstring の書き直し。コードの挙動は変えない |
| `recording` の意味 | 「子の EOF の前に止まった、またはまだ動いている。その時点までは欠落を検出していない」 | **人間の決定**（同コメント「決定内容」） | state・pane・metadata のそれぞれから確認できる範囲と不明な範囲を docs に書く。pane の存在は記録中の証拠にしない。metadata は書いた時点のスナップショットで、止めた主体・理由は後続 attempt の `kaji_agent_panes_pruned` 等の証跡がある場合だけ分かり、無ければ不明とする（新しい項目は足さない） |
| `complete` の意味 | 「子の出力を EOF まで書き切った」場合だけ。変えない | **人間の決定**（同コメント） | — |
| 再現テストの扱い | 修正前 FAIL・修正後 PASS の再現テストは、契約を固定する既存テストで代える | **人間の決定**（同コメント「設計への反映」） | 代わりになるテストを「テスト戦略」に列挙する |
| close 時点で kernel のバッファに残った出力の扱い | 「検出されない欠落」として docs に明記する。`transcript_truncated` の定義（既知の欠落なし）は変えない | **AI の仮定**（根拠: 決定コメントの「その時点までは、書き込みの欠落を検出していない」の具体化。書かないと `false` を「欠落なし」と読み違える余地が残る）。review-design で再検査する | ADR と cli-guides に 1 文ずつ |
| ADR の改訂の形式 | 新しい版の行を起こさず、v5 の当該項に「Issue #648 で記述を補正」と注記する | **AI の仮定**（根拠: 決定の趣旨は変わらず記述の誤りの修正であり、ADR の改訂履歴の各版は決定の変更を記録している）。review-design で再検査する | — |
| large_local テストへの docstring 追加 | assert は変えず、契約テストであることを示す docstring だけ付ける | **AI の仮定**（根拠: 既存の期待値は修正後の契約そのものなので、意図を明示して誤った「修正」を防ぐ）。review-design で再検査する | — |
| ソースオブトゥルース | ADR 007（修正後）と recorder の実装 | Issue 本文「重要判断」（#515）、決定コメント | ADR の誤った記述は人間の決定に基づいて直す。正本の格下げはしない |

未決の一方向ドア: なし（文章の修正で、状態ファイルの形式・値・挙動を変えない。決定コメントも双方向ドアと明記）。

## テスト戦略

### 変更タイプ

- docs 中心の修正。挙動を変えないコメント・docstring の変更（`kaji_harness/interactive_terminal_recorder.py` の module docstring、
  large_local テストの docstring）を含む。実行時の挙動の変更は無い

### 実行時コード変更の場合

該当しない（挙動の変更なし）。docstring の変更は `make check`（ruff／mypy／pytest）で確認する。

### docs のみ・メタデータのみ・パッケージングのみの変更の場合

#### 変更に固有の検証

- 修正後の契約を固定している既存テストが green のまま（実装後に実行する）:
  - `tests/test_interactive_terminal_recorder_large_local.py::TestInterruptAndClose::test_outer_close_terminates_recorder_and_child`
    — 外側 PTY の close（Herdr の pane close 相当）の後、recorder と子が消え、`BEFORE-CLOSE` が log にあり、state が `("recording", None)`
  - 同 `test_sigterm_terminates_recorder_and_child` — SIGTERM で止めた後も同じ
  - `tests/test_interactive_terminal_herdr.py::TestTranscriptMetadata::test_recorder_state_is_reflected` — `recording` が
    `transcript_recorder_state="recording"`、`transcript_truncated=false` になる（他の状態の対応も固定）
  - 同 `test_exit_detail_flags_incomplete_or_unknown` — `recording` では「transcript may be incomplete」を付けない
  - `tests/test_interactive_terminal_herdr.py::TestTerminalLogEndsWithAgentInterrupt::test_requires_complete_recorder_state` —
    `recording` では中断を判定しない
  - `tests/test_interactive_terminal_recorder.py::TestStateFile` — 作成時 `recording`、EOF 後 `complete`、書き込み失敗時 `incomplete`
- `make check` が通る（`make test` は marker で絞らない `pytest` なので large_local の 2 テストも含む。結果に両テストの PASS が
  出ていることを確認する）
- `make verify-docs`（`scripts/check_doc_links.py`）が通る（ADR／cli-guides のリンク）
- 英日の cli-guides で、Recorder state 項と metadata 表の内容が一致していることを差分で目視確認する

#### 恒久テストを追加しない理由

`docs/dev/testing-convention.md` の 4 条件に沿って:

1. 実行時の挙動を変えない: recorder・harness のコードの挙動は変わらず、変わるのは文章と docstring だけ
2. 既存テストで契約が固定済み: 修正後の契約（外から止められた後の `recording`、`recording` → `transcript_truncated=false`・警告なし・
   中断判定なし）は、上に挙げた既存テストがすでに assert している。同じ assert のテストを増やしても検出力は上がらない
3. 回帰の検出: 将来誰かが recorder にシグナル処理を足すなどして挙動を変えれば、large_local の 2 テストが FAIL し、ADR の改訂が
   必要なことに気づける（docstring で契約テストであることを明示する）
4. 再現テストの代替: 完了条件の「修正前 FAIL・修正後 PASS」は、maintainer の決定どおり、契約を固定する既存テストで代える。
   修正前の挙動の証拠は Issue 本文の OB 実ログ（#466 所見 2）

### 長時間 acceptance の配置

なし。根拠: 検証は既存 pytest（large_local は各テストに deadline を持ち秒単位）と `make check` だけで、nested `kaji run` や
外部 agent を含む dogfooding は無い。Herdr 実機の確認は Issue の「ワークフロー完了後の確認項目」として workflow 外に分離済み。
その確認では、決定コメントのとおり「kaji が閉じた pane の `terminal.log.state` が `recording`、metadata が
`transcript_truncated=false`（＝修正後の ADR の記述どおり）」を確かめる。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/007-interactive-terminal-runner.md | あり | v5「記録の完全性」を実際の挙動に合わせて書き直す（本 Issue の主対象） |
| docs/ARCHITECTURE.md | なし | 構成・責務の変更なし |
| docs/dev/ | なし | 開発手順の変更なし |
| docs/reference/ | なし | 規約・API の変更なし |
| docs/cli-guides/interactive-terminal-runner.md／.ja.md | あり | Recorder state（記録状態）項の状態の意味と残余リスク、Pane metadata 表の `transcript_recorder_state` の説明 |
| AGENTS.md | なし | 規約の変更なし |
| kaji_harness/interactive_terminal_recorder.py（module docstring） | あり | 状態の意味の説明を ADR に合わせる（挙動の変更なし） |

## 参照情報（Primary Sources）

| 情報源 | URL／パス | 根拠（引用・要約） |
|---|---|---|
| maintainer の決定 | https://github.com/apokamo/kaji/issues/648#issuecomment-7654315668 | 「ADR 側を修正する」「recorder に SIGHUP の handler を追加しない」「`complete` は子の出力を EOF まで書き切った場合だけ」「回帰テストは契約を固定するものでよい」 |
| ADR 007 v5「記録の完全性」 | `docs/adr/007-interactive-terminal-runner.md`（107–113 行） | 「残余リスク: 状態の上書きと unlink の両方が失敗した場合だけ、欠落があっても `recording` が残る」— 実態と食い違う記述 |
| #466 実機記録（所見 2） | https://github.com/apokamo/kaji/issues/466#issuecomment-6703439735 | kaji が閉じた pane はすべて `recording`、agent 自身の終了だけ `complete` — OB の実ログ |
| recorder 実装 | `kaji_harness/interactive_terminal_recorder.py`（`run()`、`_StateFile`、module docstring） | `mark_complete()` は `_relay()` の return 後にだけ呼ばれる。登録している handler は SIGWINCH だけ |
| 状態の読み取り側 | `kaji_harness/interactive_terminal_herdr.py`（`_transcript_metadata()`、`_recorded_exit_detail()`、`_terminal_log_ends_with_agent_interrupt()`、`_finish_verdict_pane()`／`_raise_step_timeout()` の後の `_write_herdr_metadata()`） | `recording` → `transcript_truncated=false`。警告は `incomplete`／`unknown` のときだけ。中断判定は `complete` のときだけ。metadata は close の後に書かれる |
| 既存の契約テスト | `tests/test_interactive_terminal_recorder_large_local.py`（`TestInterruptAndClose`）、`tests/test_interactive_terminal_herdr.py`（`TestTranscriptMetadata`、`TestTerminalLogEndsWithAgentInterrupt`）、`tests/test_interactive_terminal_recorder.py`（`TestStateFile`） | 修正後の契約をすでに assert している |
| cli-guides | `docs/cli-guides/interactive-terminal-runner.md`（Recorder state 項、Pane metadata 表）、`.ja.md`（記録状態項、Pane metadata 表） | 「`complete` after the child's EOF」「Residual risk: if both the overwrite and the delete fail, `recording` remains」— 書き直しの対象 |
| PTY recorder の導入 | #515（`bac61f5`、`8b02d07`） | 挙動の起点 |

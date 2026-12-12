# ADR 007: interactive_terminal runner（Herdr terminal backend）

## ステータス

承認 (2026-10-19) — Issue #515 で tmux backend を削除し、Herdr を唯一の terminal backend にした。
Herdr backend の agent 起動経路に kaji 所有の Python PTY recorder を挟み、`terminal.log` を raw PTY
byte の記録にした（§ v5 の決定）。v2〜v4 の tmux backend 固有の決定は本版で supersede する
（履歴として本文に残す）。

旧: 承認 (2026-08-21) — Issue #396でHerdr 0.8.2 backendを追加。fake lifecycle、
Claude / Codex / Antigravity fresh、Claude / Codex resume、agent起点のnested interactive kajiを
実機検証済み。Antigravity resumeはadapter capabilityとして非対応。

旧: 承認 (2026-06-07) — Issue #229 / #227 の real-agent PoC 検証（WSL2 / tmux 3.4 / claude haiku + codex gpt-5.4-mini）で
terminal backend = `tmux` 単一の実現性を確定し、本版を承認に確定した。検証詳細は
`tmp/2026-06-tmux-lifecycle-real-agent-verification/report.md`。
旧: 改訂提案 (2026-06-06) — Issue #229 の PoC 検証後に承認へ確定する。
旧: 承認 (2026-06-05) — terminal backend を `kitty` 単一とする初版決定（本 ADR で supersede）。

### 承認時の確認事項（2026-06-07）

- **close_on_verdict=true の pane 終了**: real-agent live 観測で挙動を確定。終了トリガは
  `verdict.yaml` の出現であり agent プロセスの自然終了ではない（verdict 時点で agent CLI は
  `pane_dead=0`＝生存）。`completion_barrier=verdict` 既定のため `post_verdict_timeout` の 30s grace
  は適用されない。**`kill-pane` は best-effort cleanup でありレイテンシ契約を持たない** — verdict
  検知後に pane を killする（観測上は ~1s 以内だが、次 step 開始後に killしても問題なく、速さに
  利得はない）。Codex fresh で session id 未解決時の session-id 回収 grace（≤5s）を挟むことも許容。
  検証は `#{pane_dead}` / `list-panes` の高頻度サンプリングで実施。
- **実行 pane の配置**: ユーザー視点で**右**に追加する（下記スコープ参照）。Issue #238 で、初回のみ
  origin pane の右、2枚目以降は右列内の上下分割とし、kaji が作成した agent pane は右列に最大2枚まで
  に制限する配置へ更新した（§ 改訂履歴 v3）。
- **macOS**: tmux 版が WSL で安定動作することをもって当面の確認とし、full macOS 実機検証は
  WSL 安定後に別 Issue で実施する（deferred）。

## 改訂履歴

| 版 | 日付 | 決定 | 備考 |
|----|------|------|------|
| v1 | 2026-06-05 | terminal backend = `kitty` 単一 | GUI ウィンドウを spawn して並列可視性を得る前提。`/proc` cmdline scan による cleanup、util-linux `script(1)` による transcript |
| v2 | 2026-06-06 | terminal backend = `tmux` 単一 | 「kaji を tmux 内で起動 → runner が `split-window` で pane 追加」で**並列可視性をディスプレイ無しで再現できる**と判明し、v1 の前提が崩れたため改訂 |
| v3 | 2026-06-08 | pane 配置を「初回右・以後右列内・最大2枚」に変更、最小 tmux を 3.1 に引き上げ | v2 の「毎 step で現在 pane の右に追加」は `close_on_verdict=false` で pane を残すと横幅が step ごとに狭くなる。Issue #238 で、初回のみ origin の右、2枚目以降は右列内の上下分割、右列の kaji 管理 pane を最大2枚に制限する配置へ更新。pane を kaji marker（pane user option）で識別するため最小 tmux を 3.1 に引き上げ |
| v4 | 2026-08-21 | `tmux` \| `herdr`を明示選択可能にし、既定tmuxを維持 | Issue #396。Herdr 0.8.2 / protocol 20のCLI、caller-context guard、metadata ownership token、rendered snapshotを採用 |
| v5 | 2026-10-19 | tmux backend を削除し Herdr 単一に。`terminal.log` を PTY recorder による raw 記録に | Issue #515（親 #466）。0.23.0 の非推奨告知（Issue #475）を経て削除。v2〜v4 の tmux 固有決定と v4 の rendered snapshot を supersede |
| v6 | 2026-11-07 | resume step の起動前に、resume 元 session を開いている kaji 所有 pane を閉じる | Issue #532（#466 実機記録の結果 #5）。`close_on_verdict = false` で resume 元の Codex pane が残り、`codex resume` が session lock の確認画面で timeout まで止まった。v4 の ownership 範囲は変えない |
| v7 | 2026-12-13 | provider error の再送待ちで止まった Claude の agent に限り、共有送信台帳の下で `continue` を上限付きで送り、戻らなければ早期終了する | Issue #661（incident #613）。「キー入力は送らない（#422）」の唯一の例外。承認・permission・lock 画面には引き続き送らない |

v2 / v3 は v1 の **runner 抽象・verdict 解決経路・session 継続方針を維持**し、terminal backend の実体だけを
`kitty` → `tmux` に差し替える。`agent_runner = "interactive_terminal"` という設定面・workflow 契約・
ADR 005 artifact-primary verdict 解決は不変。v3 は v2 の pane 配置契約のみを更新し、その他の決定は維持する。

### v4の決定（Issue #396）

- `[execution].interactive_terminal_backend = "tmux" | "herdr"`を追加する。既定は`tmux`で、
  environment auto-detectionと暗黙fallbackは行わない。
- Herdr backendはinstalled `herdr` CLIをargvで呼び、JSON response由来IDを使う。raw socket clientや
  pluginをcore transportにしない。最低versionは0.8.2。
- `HERDR_ENV=1`と`HERDR_PANE_ID`をcaller-context guardとし、Herdr外からfocused sessionを操作しない。
- pane ownershipはsource-scoped token `kaji_origin` / `kaji_run` / `kaji_step`で表現する。tokenは
  `--ttl-ms`を省略し、置換・明示消去・pane closeまで保持するHerdr契約を利用する。close/pruneは
  exact paneを再取得しorigin/run一致を確認した場合だけ行う。marker設定失敗時はunowned paneを閉じない。
- ownership確認後、継承PATHと長いwrapper argvをattempt-local `herdr-launcher.sh`へmode `0700`で
  atomic publishする。fresh paneへは`<launcher path>`という短いchild commandを一度だけ送る。
  Herdrが公開しないshell input modeをreadiness markerから推測せず、長文PTY input自体を除去する。
  launcherがprivateなstart markerをatomic publishするまでboundedに待ち、marker確認前のshell-onlyは
  agent終了として数えない。timeoutは最後のprocess stateを含むdispatch errorとし、launcher作成・
  pane run失敗と同じownership確認済みcleanupへ進む。
- 配置はtmuxと同じ初回右・以後右列内の下分割・最大2枚。layoutのy座標で上側を最古としてpruneする。
  past-run候補のrun token / layout欠落やclose直前のownership不一致は、そのpaneをskipしてwarningと
  `kaji_agent_panes_skipped`へ残す。一時的に2枚を超えても、不確かなpaneを閉じたりstepを中断したりしない。
- 完了authorityは引き続きfilesystem `verdict.yaml`。Herdr process/status/outputは早期終了診断にだけ使う。
  `process-info`のoptional fieldが欠落・null・型不正の場合はliveness unknownとし、shell復帰確認へ
  加算しない。fieldを完全に検証できたshell-only観測が3回連続した場合だけ早期終了とする。
- Herdrの`terminal.log`は`recent-unwrapped` rendered snapshotであり、tmux `pipe-pane`と同等のraw
  transcript保証を持たない。kind / availability / truncation / revisionをmetadataへ残す。
- timeoutと確認済みshell復帰ではtmux backendと同じ異常終了session解決規則をcleanup前に適用する。
  Herdrのshell復帰はagent process終了を意味するため、session解決上は`pane-dead`として扱う。
  verdict / pane run失敗 / timeout / shell復帰のcleanupはbest-effortとし、close失敗はwarningと
  `close_error`へ残すが、verdictや元の例外、解決済みsession情報を置換しない。
  利用者のCtrl-Cではpaneを閉じず、ownershipとrendered snapshotをmetadataへbest-effort保存して
  `KeyboardInterrupt`を再送出する。metadata保存失敗で元の中断を置換しない。
- agent→pane→kajiの追加経路はrelease-matched Herdr skill + repository `herdr-kaji-launch` skillを使う。
  Claude Code `-p`は使用しない。Herdr pluginは任意の人間向けlauncherとしてのみ後段評価する。

v4 のうち「`tmux` | `herdr` の選択・既定 tmux」と「Herdr の `terminal.log` は rendered snapshot」の 2 点は
v5 で supersede した。その他の Herdr 契約（caller-context guard、ownership token、launcher、配置、完了
authority、cleanup、Ctrl-C）は v5 でも維持する。

### v5の決定（Issue #515）

- **tmux backend を削除する**。`interactive_terminal_tmux.py` と tmux を起動・操作する production 経路
  （executable 探索、version 検査、session 解決、split、pane marker、list / prune、`pipe-pane`、存命判定、
  kill、tmux metadata 作成）を持たない。Herdr が唯一の terminal backend で、headless runner は維持する。
- **設定・CLI の契約**: `[execution].interactive_terminal_backend` と `--interactive-terminal-backend` は
  残し、受理値は `herdr` のみ、既定は `herdr` とする。`"tmux"` は tracked config / `config.local.toml` の
  どちらで定義しても、runner が headless でも、config 読み込み時に値を定義したファイル付きの
  `ConfigLoadError` にする（CLI override で救済しない）。CLI の `tmux` は移行案内付きの usage error、
  unknown 値は入力検証エラー。Herdr 外からの interactive 実行は `HerdrSessionRequiredError` で、暗黙の
  headless fallback / terminal 自動検出はしない。
- **完全な端末ログ（PTY recorder）**: launcher は `HERDR_AGENT=<manifest> <python> -I <recorder>
  <terminal.log> -- <wrapper> <10 引数>` を実行する。recorder（`kaji_harness/interactive_terminal_recorder.py`、
  stdlib のみ）は子を PTY 上で起動し、子の出力を chunk ごとに `terminal.log` へ先に追記してから pane へ
  mirror する。alternate screen と `\e[3J` 後の出力を含む raw PTY byte で、v2 の `pipe-pane` と同じ形式。
  サイズ上限・ローテーションなし、permission は umask に従う（raw PTY には画面に出たものがすべて入る）。
  Linux の `EIO` と BSD の EOF を両方 EOF として扱う。macOS 実機検証は deferred（v2 承認時の前例）。
- **`HERDR_AGENT` ヒント**: recorder のプロセスだけに付け（`antigravity` → `agy`）、recorder は子の環境から
  取り除く。Herdr の agent 検出（idle / working / blocked / done）を直接起動と同じに保ち、nested kaji へ
  漏らさない。
- **記録の完全性**（Issue #648 で記述を補正）: recorder は `terminal.log.state`（固定長）に `recording` /
  `complete` / `incomplete <ERRNO>` を書く。状態の意味は次のとおり。
  - `complete`: 子の出力を EOF まで log に書き切った（書き込み失敗なし）。
  - `recording`: recorder が子の EOF を見届ける前に止まった、またはまだ動いている。その時点までは書き込みの
    欠落を検出していない。
  - `incomplete <ERRNO>`: log の書き込み失敗（欠落）を検出した。
  - 状態ファイル無し（harness は `unknown`）: 欠落を検出したが状態を上書きできず unlink した、または読めない。

  log 書き込み失敗時は記録を止めて relay を続け（fail-open）、状態を上書きできなければ状態ファイルを unlink
  する。recorder が登録するシグナル handler は SIGWINCH だけで、外から止められたとき（kaji の
  close-on-verdict・max-two の prune・timeout による pane close で届く SIGHUP、SIGTERM／SIGKILL）は状態を
  書かずに終了する。このため kaji が pane を閉じた attempt の状態は `recording` のまま残る。`complete` は
  agent 自身の終了などで子の EOF を見届けた場合だけ。close 時点で kernel のバッファに残っていて recorder が
  まだ読んでいなかった出力は log に入らない場合があり、これは検出されない欠落である（`transcript_truncated
  = false` は「既知の欠落なし」であって欠落なしの保証ではない）。harness は `pane-metadata.json` に
  `transcript_kind = "raw_pty_recording"`、`transcript_recorder_state`、`transcript_truncated`（`false` /
  `true` / `null`）、`transcript_error`、`transcript_revision = null`、`transcript_bytes` を記録する。状態の
  保存・読み取りの失敗は verdict・元の例外を置き換えない。残余リスク: 欠落を検出したのに `recording` が
  残るのは、状態の上書きと unlink の両方が失敗した場合だけ。
- Herdr rendered snapshot（`pane read`）の取得は廃止し、別名ファイルでも残さない（正本を 1 つにする。
  alternate screen では snapshot に会話がほぼ残らない。#476 報告書）。
- **過去 artifact 互換**: `recovery/classify.py` は過去 run の `TmuxSessionRequiredError` 型名を文字列で
  照合して `user_precondition_error` に分類し続ける（例外クラス自体は削除）。`recovery/snapshot.py` は
  backend 非依存に `pane-metadata.json` の `pane_id` を読むため、旧 tmux 形式も読める。新たな互換読み取り
  処理は書かない（ADR 008）。
- 正常完了の判定は引き続き filesystem の `verdict.yaml` のみ。recorder の終了コードは完了判定に使わない。

### v6の決定（Issue #532）

- **ownership token に `kaji_session=<provider session ID>` を加える**。起動時に session ID が分かる pane
  （resume step、Claude fresh）は初回 marker で付ける。Codex fresh は verdict で session を回収した後、pane が
  残る場合（`close_on_verdict = false`、または verdict 後の close 失敗）だけ付ける。起動時に付けた token も
  ownership の変更で消えうるため、verdict 後に pane が残る場合は session が分かる全 pane で同じ再付与・確認を行う
  （PR #533 review）。`kaji_session` は resume 時の
  close 候補を選ぶ条件にだけ使い、ownership の判定には使わない（判定は v4 どおり exact pane の origin/run）。
- **再付与の前に現在の ownership を確認する**。verdict 後の token 再付与は exact pane の現在の `kaji_origin` /
  `kaji_run` が自分と一致する場合だけ、4 token をまとめて再送して確認する。一致しなければ書かず、閉じない
  （v4 の「close/prune は origin/run 一致を確認した場合だけ」を token の書き込みにも広げる）。既存 cleanup が
  ownership 不一致で拒んだ判断を再 marker で覆さない。再付与に失敗した pane は `close_on_verdict = false` でも
  ownership 確認つきで閉じる。
- **resume step（session ID あり）は pane を作る前に session holder を処理する**。全 workspace の `pane list` で
  `kaji_session` が一致する pane を探し、同じ origin・有効な run の pane は既存の ownership 確認つき close で
  閉じる。別 origin の pane、origin pane 自身、run token のない pane、閉じられなかった pane があれば、pane を
  作らずに pane ID・session ID・利用者の操作を含む `CLIExecutionError` にする。agent 非依存（Claude にも適用）。
  その後の prune・配置（右列最大 2 枚）は v3/v4 のまま。キー入力は送らない（#422）。
- **未追跡 holder 記録**: token 付与と close がどちらも成功せず、session を開いたまま識別できない pane が
  残りうる場合（ownership 変更、verdict 後の二重失敗、timeout / shell 復帰で session を解決できて close に失敗
  した場合。agent や起動時に session が分かっていたかによらない）は、issue 単位の `<artifacts_dir>/<issue>/herdr-untracked-sessions.json`（session state と
  同じディレクトリ。atomic replace、Pydantic で検証、壊れていれば fail-loud）に記録する。resume step は pane を
  作る前にこれを検査し、pane が消えていれば記録を消し、ownership を確認できれば閉じ、それ以外はエラーにする。
  記録は同じ run の後続 step にも別 run にも届く。いずれの分岐も verdict・解決済み session を置き換えない。
- 残余リスク: Herdr 操作の失敗に加えて記録ファイルの書き込みまで失敗した場合だけ、追跡できない holder が残る
  （`untracked_record_error` と warning を残す）。本修正前の kaji が残した pane は `kaji_session` を持たず検出
  しない（ADR 008。互換 fallback は書かない）。

### v7の決定（Issue #661）

- **入力を送る例外を 1 つだけ設ける**。verdict 待機中、`terminal.log` が 120 秒増えず、末尾が Claude Code の
  provider error 後の再送待ち画面（`❯ Resend your message to try again` の入力欄 + 直前の `API Error` 行 + 後ろは
  補助行だけ）で、recorder state が `recording`、所有確認つき `pane get` の `agent_status` が `idle` / `done` の
  ときだけ、`herdr pane send-text <pane> continue` → `send-keys <pane> Enter` を送る。対象は `claude` だけ。
  それ以外の状態（承認・permission・lock 画面、`blocked`・`working`・`unknown`、照会失敗）には従来どおり送らない。
- **送信は attempt の共有台帳 `continue-ledger.json` で数える**。runner と `/watch-triage`（`kaji watch
  send-continue`）は送る前に `flock` の下で 1 件を claim する。送り手を問わず attempt あたり 3 件、確定後 120 秒の
  クールダウン、lease 60 秒の `pending`、結果不明（`uncertain`）以後は送らない。
- **戻らなければ期限を待たずに終える**。送信を使い切るか結果不明で止まり、最後の確定から 120 秒後も停止と
  再送待ち画面が続けば、期限と同じ後処理の後に transient と分類される `CLIExecutionError` を送出する。
  期限（`timeout`）の値と `StepTimeoutError` の経路は変えない。verdict が唯一の完了条件であることも変えない。
- 詳細: `docs/cli-guides/interactive-terminal-runner.md`「Provider-error stall recovery (Issue 661)」。

以下の「コンテキスト」「決定」「影響」「代替案」は v2〜v3（tmux backend）時点の記録であり、v5 で
supersede された。経緯の参照用に残す。

## コンテキスト

kaji の harness は agent step を headless CLI として起動してきた（Claude Code は
`claude -p --output-format stream-json --verbose`、Codex は `codex exec --json`）。
この経路は harness が stdout / JSONL を直接読むことを前提にしており、通常の対話
サブスク枠での CLI 利用とは分離される可能性がある。サブスク範囲の通常 CLI 利用に
近い形で workflow を進めたい利用者にとって、headless 経路は最適ではない。

ADR 005（Issue #220 / PR #221）で **artifact `verdict.yaml` を primary とする verdict
解決**（`resolve_verdict()`）と **`runs/<run_id>/steps/<step_id>/attempt-NNN/` layout**
が実装され、stdout を直接読まずに step 完了を判定できる土台が既にある。この土台の上に、
別 pane で通常 CLI を起動する runner を追加できる状態になった（Issue #224）。

### v1（kitty）の前提と、その崩壊

v1 は「agent を **別 OS ウィンドウ**に出して、`kaji run` の端末と並列に見せる」ことを
terminal backend の主目的に置き、それを最も単純に満たすのは `kitty` 単独だと判断した。
この前提は次の2つの OS 依存を実装に持ち込んでいた:

1. **cleanup**: `kitty` が detached child を spawn し親子関係で追えないため、`/proc/*/cmdline`
   を marker 文字列で scan して killpg する経路（`_kill_processes_matching` 約55行）。
   **macOS に `/proc` が無い**ため Linux 専用。
2. **transcript**: util-linux `script(1)` 依存。macOS native `script` は BSD 構文で GNU long
   option 非対応のため、doc 上 macOS では transcript 無し（OS 分岐が残る）。

その後の検討で、**`kaji run` を `tmux` の中で起動していれば、runner は GUI ウィンドウを
spawn する代わりに `tmux split-window` で現在ウィンドウに pane を追加でき、`kaji` の出力と
agent の様子を同一画面で並列に見せられる**ことが分かった。これは v1 が `kitty` でしか
得られないとした「並列可視性」を**ディスプレイ無し（WSL2 / SSH / headless 可）で再現**する。

さらに backend を `tmux` にすると、上記2つの OS 依存が**両方消える**:

- cleanup → pane id をハンドルに `tmux kill-pane -t %id` 一発。`/proc` scan 不要。
- transcript → `tmux pipe-pane` で記録。`script(1)` の util-linux 判定と Linux/BSD 分岐が消える。

結果、v1 が「macOS を含む対象環境を最も単純にカバーできるのは kitty」とした根拠は**反転**し、
`tmux` の方が移植性が高く（Linux / macOS 同一実装）、cleanup / transcript のコードも短くなる。

## 決定（v2〜v3、v5 で supersede）

repository config の `[execution] agent_runner`（または `kaji run --agent-runner`）で選べる
runner backend `interactive_terminal` の既定terminal backendを **`tmux`** とする（Issue #229 / #396）。

- **tmux backend**は従来契約を維持する。`kitty`その他のterminalは追加しない。選択肢はv4で追加した
  `tmux | herdr`に限定し、広いterminal抽象は作らない（§ 代替案）。
- runner（`execute_interactive_terminal()`）は **`kaji run` が tmux session 内で起動されている
  こと（`$TMUX` が設定されていること）を前提**とする。`$TMUX` が無ければ step failure として
  **fail-fast**（「`tmux` 内で `kaji run` を実行してください」）。自動 fallback はしない。
- runner は現在ウィンドウに pane を作って wrapper を起動する:
  `tmux split-window -d <-h|-v> -P -F '#{pane_id}' -t <split target> <wrapper.sh> <args>` で **pane id を
  回収**し、それを以後のライフサイクルのハンドルにする。`-d` でフォーカスを奪わない。
  **配置（v3 / Issue #238）**: kaji が作成した agent pane が右列に0枚なら origin pane を `-h` で右に分割し
  右列を作る。1枚あれば右列の pane を `-v` で上下分割して2枚目を作る。2枚以上ある場合は、`pane_top`
  昇順で最古（上側）の管理対象 pane を `kill-pane` してから残った最新 pane を `-v` で分割し、右列を
  常に最新2枚相当に保つ。これにより `close_on_verdict=false` で pane を残しても横幅が step ごとに
  狭くならない。
- **kaji 管理 pane の識別**: 作成直後の pane に pane user option `@kaji_interactive_terminal`
  （値 `origin=<origin pane id>`）を `set-option -p` で付与する。launch 前に `list-panes` で同一 window
  の pane を列挙し、marker が origin 一致する pane だけを管理対象として prune 候補にする。marker 設定に
  失敗した場合は作成済み pane を best-effort `kill-pane` してから `CLIExecutionError` で fail-loud する
  （識別不能な pane を残さない）。`list-panes` / pane lookup が失敗した場合も `CLIExecutionError` で
  fail-loud する（壊れた tmux state で誤 cleanup するより停止を優先）。最古判定は wall-clock ではなく
  `pane_top` 昇順で行う。ユーザーが手動で agent pane を active にした後にその pane が prune 対象に
  なった場合、active pane が tmux 通常挙動で移ることは許容する（「自動作成時に origin からフォーカスを
  奪わない」ことのみを契約とし、ユーザー操作後の active 復帰は範囲外）。
- 完了判定は ADR 005 の artifact-primary 経路。runner は attempt directory の `verdict.yaml` を
  polling し、出現したら verdict を読んで次 step へ進む。stdout は読まない
  （`CLIResult.full_output=""`）。pane の存命は `#{pane_dead}` / `list-panes` で確認し、verdict
  前に pane が死んでいれば fail-loud する。
- `interactive_terminal_close_on_verdict = true`（既定）で verdict 検知後に `tmux kill-pane -t
  %id` で best-effort cleanup する。**終了トリガは `verdict.yaml` の出現**であり agent プロセスの
  自然終了は待たない（`completion_barrier=verdict` 既定。`post_verdict_timeout` の 30s grace は
  `completion_barrier=agent_exit` 専用で本経路では適用されない）。**kill のタイミングは契約では
  ない** — verdict 検知後の cleanup であって、次 step 開始後に killしても問題なく、kill を急ぐ
  利得は無い。したがって Codex fresh で session id 未解決時に session-id 回収 grace（≤5s）を挟む
  ことも許容し、「poll≤Ns で kill」のようなレイテンシ契約は設けない。`false` なら
  `set-option -p -t %id remain-on-exit on` で pane を `[dead]`（`#{pane_dead}=1`）表示のまま残す
  （デバッグ用）。timeout 経路でも best-effort cleanup してから fail-loud する。
- **pane の寿命は step 単位**。step ごとに split-window で pane を作り、verdict / timeout で
  kill する（v1 の「step ごとに1ウィンドウ」と同じ寿命）。pane の使い回しはしない。
- transcript は `tmux pipe-pane -o -t %id 'cat >> terminal.log'` で attempt directory の
  `terminal.log` に記録する。`script(1)` 依存と OS 分岐は廃止。Linux / macOS で同一挙動。
- session 継続は v1 の既存 session state を再利用する。Claude fresh は runner が UUID を生成して
  `--session-id` に渡し、同じ UUID を session state に保存する。Codex fresh は `terminal.log` の
  `codex resume <uuid>` を抽出し、取れなければ `CODEX_HOME/sessions/**/*.jsonl` →
  `~/.codex/sessions/**/*.jsonl` を marker 一致で fallback 抽出する（v1 と同一）。
- 起動時に **`tmux -V` で最低バージョン（v3 / Issue #238 以降は `tmux >= 3.1`）を検査**し、満たさなければ
  fail-fast する。`#{pane_dead}` / `split-window -P -F` は 3.0 を要求し、v3 で導入する pane user option
  marker（`set-option -p @...`）は tmux 3.1 を要求するため、最小を 3.1 へ引き上げた。`kitty` の PATH
  検査はこのバージョン検査に置換される。
- `agent_runner` 未指定時は既存の `headless` runner を使い、headless の CLI 引数 / stdout logging
  / verdict 解決挙動は変更しない（互換維持）。

## 影響（v2〜v3 時点）

- `kaji_harness/interactive_terminal.py`: terminal backend を `kitty` から `tmux` に置換。
  - `_build_kitty_argv` → `tmux split-window` argv 構築に置換。
  - `process.poll()` ベースの存命判定 → pane id + `#{pane_dead}` / `list-panes` に置換。
  - `_kill_processes_matching` / `_signal_matches` / `_pid_exists`（`/proc` scan、約70行）を
    **削除**し、`tmux kill-pane` に置換。
  - `$TMUX` 検査 + `tmux -V` バージョン検査を起動前段に追加。
  - verdict polling / Codex session id 抽出 / session 継続ロジックは**不変**。
- `kaji_harness/assets/interactive-terminal/wrapper.sh`: `script(1)` 経路を廃止し、transcript は
  runner 側 `tmux pipe-pane` に移す。wrapper は `cd <workdir>` → 通常 `claude` / `codex` 起動に
  専念する。
- `kaji_harness/config.py`: `ExecutionConfig` に`interactive_terminal_backend`を追加し、
  `agent_runner` / `interactive_terminal_close_on_verdict`は不変。
- `kaji_harness/cli_main.py`: `kaji run` の `--agent-runner` /
  `--interactive-terminal-close-on-verdict` / `--no-...` は不変。
- docs: 本 ADR、`docs/ARCHITECTURE.md` § runner backend dispatch、
  `docs/cli-guides/interactive-terminal-runner.md`（前提を `kitty`→`tmux` / `$TMUX` 必須 /
  `tmux >= 3.1`（v3）に更新、配置契約と右列最大2枚、トラブルシュート更新）、`github-mode.md` /
  `local-mode.md` の `[execution]`
  例（更新があれば）。
- workflow YAML / 遷移仕様 / verdict 解決経路（ADR 005）は不変。runner backend の選択は repository
  config の責務であり workflow step の責務にしない。

## 代替案と却下理由

| 代替案 | 却下理由 |
|--------|----------|
| terminal backend を `kitty` 単一に保つ（v1 決定の維持） | 並列可視性が `tmux split-window` でディスプレイ無しに再現でき、`kitty` 固有の優位が消えた。`kitty` は `/proc` scan（macOS 不可）と util-linux `script(1)`（macOS 分岐）の2つの OS 依存を残す。`tmux` 単一の方が移植性が高くコードも短い |
| `tmux` / `kitty` を config で選べる選択式（`interactive_terminal_backend`） | 「選べる」は本質的に機能追加で、protocol 抽象 + 2 実装 + 手動検証 2 backend 分のコストが乗る。`kitty` に残る固有ニッチは「GUI デスクトップで tmux を一切使いたくない人」のみで、対象環境（WSL2 / SSH / headless / macOS）に対し価値が薄い。将来必要になればその時 protocol を足す |
| `wt.exe` / `wezterm` / `gnome-terminal` まで含む広い terminal 抽象 | v1 同様に却下。広い抽象を先に作る価値が薄い。単一の最良 backend に収束させる |
| `$TMUX` 無し時に `tmux new-session -d` で detached session を作る | pane が即座に見えず `tmux attach` が要るため「並列可視性」の利点が失われ、detached モデルに退化する。`$TMUX` 必須 + fail-fast の方が単純で意図が明確 |
| `$TMUX` 無し時に headless へ自動 fallback する | 暗黙の backend 切替はデバッグを難しくする。明示の fail-fast（「tmux 内で実行して」）にし、headless に戻したいときは `--agent-runner headless` を使う |
| pane を step 間で使い回す | session 継続（`--resume` / `codex resume`）は新 process 起動が前提で、pane 再利用と相性が悪い。step ごとに split-window → kill-pane が単純で寿命も明確 |
| headless runner を `interactive_terminal` で置換 | 既存 workflow / CI の互換が壊れる。headless は推奨外でも互換用として残す |
| Codex `reasoning.effort = minimal` を最小値にする | PoC で現 tool 構成（`image_gen` / `web_search`）と衝突。実用最小は `low`。effort は runner で second-guess せず pass-through し、最小値選択は workflow step / 手動検証側の責務とする |

## 参照

- ADR 005: artifact-primary verdict resolution（本 runner の前提）
- Issue #220 / PR #221: attempt layout / `verdict.yaml` primary
- Issue #224: interactive_terminal runner（v1, kitty backend）の実装
- Issue #229: terminal backend を tmux に改訂（v2 の PoC 検証 + 実装）
- Issue #238: pane 配置を「初回右・以後右列内・最大2枚」に変更し最小 tmux を 3.1 に引き上げ（v3）
- Issue #396: Herdr backend の追加（v4）
- Issue #475: tmux backend の非推奨化（0.23.0）
- Issue #476: 完全な端末ログの調査（`experiments/herdr-interactive-terminal/reports/2026-10-17-full-transcript-feasibility.md`）
- Issue #515: tmux backend の削除と PTY recorder（v5）
- Issue #532: resume 元 session を開いている pane の resume 前 close と未追跡 holder 記録（v6）
- ADR 008: 後方互換レイヤを書かない（BREAKING の記載要件）
- `docs/cli-guides/interactive-terminal-runner.md`: 設定・手動検証手順

# [設計] provider error で入力待ちになった agent を runner が検知し、上限付き再送と早期終了を行う

Issue: #661

## 概要

Herdr runner の verdict 待機ループ（`kaji_harness/interactive_terminal_herdr.py` の `execute_interactive_terminal_herdr`）は、agent が provider error の後に入力待ちで止まっても step の期限まで待ち続ける。待機中に「`terminal.log` の出力が一定時間増えず、かつ画面の末尾が Claude Code の provider error 後の再送待ち画面である」状態を、ownership と記録の確かさを確認したうえで検知し、runner と `/watch-triage` が共有する送信台帳の下で `continue` を attempt 全体で上限 3 回まで再送し、それでも戻らなければ transient と分類される `CLIExecutionError` で期限前に step を終える。

## 背景・目的

### Observed Behavior（OB）

incident #613 の run `261202021853`（#582 の `implement`、`timeout=3600s`）で、Claude Code が step 開始の約 3 分後に API 接続エラーで止まり、runner は残り約 57 分を待って `StepTimeoutError` で終わった。

```
run.log: {"event": "workflow_end", "status": "ERROR", "error": "StepTimeoutError: Step 'implement' timed out after 3600s"}
  implement の開始 2026-12-01T17:54:18Z → StepTimeoutError 18:54:19Z
Claude session JSONL: 17:57:34Z に apiError=connection_failed / streamCutCause=stale_connection
steps/implement/attempt-001/pane-metadata.json:
  terminal_diagnostic.kind = provider_error, matched_pattern = "try again"
```

設計時に実ログ `.kaji-artifacts/582/runs/261202021853/steps/implement/attempt-001/terminal.log`（162,420 bytes。ANSI 除去後 21,102 文字）の末尾を確認した。ANSI 除去後の末尾は次のとおりで、provider error の行は末尾から 3 行目にある。

```
●API Error: Connection lost
mid-response. The response above may be
incomplete.
❯ Resend your message to try again
(shift+tab o cycle)
Checking for updates…
```

同じログから、次の 2 点も確かめた（検知条件の設計の根拠）。

- エラーの直前に Claude 自身の再試行（`Waiting for API response · will retry in 2m 40s` と 1 秒ごとの countdown）があり、その間は `terminal.log` が増え続けている。出力の停止を条件にすれば、agent 自身の再試行中には反応しない。
- `terminal.log` の mtime は 18:24:28Z で、エラー（17:57Z）の後も `Checking for updates…` の表示と消去が書かれている。停止中でも時々の再描画で出力は少し増えるため、末尾の判定は「最終行」ではなく「末尾数行」で行う必要がある。

### Expected Behavior（EB）

- 待機中に「出力が一定時間止まり、かつ画面の末尾が provider error の表示」を検知する。
- 検知したら pane に `continue` を上限付きで送り、agent が作業に戻るかを確かめる。戻れば step はそのまま続く。
- 上限まで送っても戻らなければ、期限を待たずに、`recovery/classify.py` で `recoverability_hint="candidate"` になる `CLIExecutionError` で step を終える。
- 出力が進んでいる間、または末尾が通常の出力で途中に過去の provider error があるだけのときは、何もしない。

根拠: Issue 本文の「期待される動作」と「重要な決定事項」（maintainer が 2026-12-13 に「runner 側で検知」「再送 → 早期終了」を選択）。

### 再現手順（Steps to Reproduce）

1. 前提: agent backend を Herdr とし、`claude` agent の step を `kaji run` で実行する（#613 の run `261202021853` と同じ構成）。
2. step 実行中に Claude Code が `API Error: Connection lost mid-response` を出し、`Resend your message to try again` の入力待ちで止まる（上流の既知障害。意図して起こせない: anthropics/claude-code Issue 87324 / 75543）。
3. 観測: verdict は書かれず、pane も agent プロセスも生きたまま、`timeout` に達して `StepTimeoutError` で終わる。

実環境では再現を制御できないため、上の実障害ログを実装前の Red の代わりにする（`.claude/skills/_shared/design-by-type/bug.md` の escape clause。実ログは OB を直接示し、回帰テストはそれに対応する EB を検証する）。回帰テストは待機ループの依存（Herdr の process-info / pane get / 入力送信、`terminal.log` の内容とサイズ、時刻）を差し替えて停止状態を合成する。

## 根本原因

- **Why**: verdict 待機ループが抜けるのは (1) verdict が書かれた (2) pane が消えた (3) pane がシェルに戻った（`confirmed_shell_only` を `_PROCESS_EXIT_CONFIRMATIONS` 回観測） (4) 期限に達した、の 4 つだけである。「agent プロセスは生きているが、入力待ちで作業していない」状態はこのどれにも当たらない。liveness 判定（`_classify_herdr_process_liveness`）は前景プロセスの有無しか見ないため、入力待ちの agent は `active` のままである。
- transcript の診断（`read_terminal_diagnostic` / `extract_terminal_diagnostic`、`kaji_harness/interactive_terminal_common.py`）は、期限の後（`_raise_step_timeout`）またはシェル復帰後に `pane-metadata.json` へ書くためだけに使われ、待機中には呼ばれない。しかも transcript 全文を走査する設計（#296: 中盤のエラーを取りこぼさないため）なので、そのまま待機中に使うと「途中に過去の provider error があるだけ」の場合に誤検知する。
- **Since when**: Herdr backend の待機ループの導入時（ADR 007、#515 系）から。期限前 checkpoint（#421）や pane 消失の扱い（#579）は追加されたが、生きた agent の入力待ちは対象外のままである。`kaji watch` の `pane_idle` → `/watch-triage` の `continue-sent`（#543 / #545）は同じ停止を扱えるが、`kaji watch` の監視下の run でしか働かない。

### 同じ根本原因の他の不具合（#342 型）への効き方

- #342（`pr` step が verdict を出さずに止まり、期限まで待った）は「生きた agent が作業していないのに待ち続ける」という同じ増幅の仕組みを持つ。
- 本設計の検知は「末尾に transient provider error がある」ことを条件にするため、**#342 型（provider error を伴わない停止、例: agent がターンを終えたが verdict を publish していない）には効かない**。
- 効かせるのに足りないもの: (a) 「agent のターンが終わった」ことの信号（Herdr の `agent_status` が `idle` / `done` のまま一定時間、など）と、(b) その後の動作の決定（verdict の publish を促す入力を送るのか、早期終了するのか）。(b) は agent に送る文言と停止の扱いを新たに決める判断であり、本 Issue の決定事項（provider error に限った「再送 → 早期終了」）の範囲外である。本設計では扱わず、`kaji watch` の `pane_idle` → `/watch-triage` の領分のままとする。必要なら別 Issue で判断する。

## インターフェース

公開インターフェース（`execute_interactive_terminal_herdr` の引数・戻り値・送出する例外の型）は変えない。変わるのは待機中の振る舞いと新しい早期終了の経路、および `/watch-triage` の `continue-sent` の送信手段である。

### 入力

- 新しい引数・設定はない。しきい値は module 定数とする（下の「方針」）。
- 待機中に新たに読むもの: `terminal.log` のサイズ（毎 poll）。停止を検知したときだけ、recorder state（`terminal.log.state`）、`terminal.log` の末尾、Herdr `pane get`（ownership tokens と `agent_status`）。
- 共有の送信台帳 `continue-ledger.json`（attempt ディレクトリ。runner と `/watch-triage` の両方が、送信の前に排他ロックの下で読み書きする。下の「方針 4」）。

### 出力

- **再送**: 送信台帳で 1 回分を確保（claim）してから、`herdr pane send-text <pane_id> continue` → `herdr pane send-keys <pane_id> Enter`（`/watch-triage` の `continue-sent` と同じ 2 呼び出し。Herdr CLI の usage は `herdr pane send-text <PANE_ID> <TEXT>` / `herdr pane send-keys <PANE_ID> <KEY>...`）。
- **早期終了**: `CLIExecutionError(step.id, 1, detail, session_resolution=resolved)`。`detail` はシェル復帰経路と同じ既存の `_recorded_exit_detail(terminal_log, prefix=...)`（内部で `_format_terminal_exit_detail` を使い、recorder state も併記する）で組み立てる。prefix は固定文 `"Agent stayed stopped at a provider error after continue resends before writing verdict.yaml"`。下の肯定条件は再送待ちの行 `Resend your message to try again` を要求するので、transcript 全文の診断は必ず `kind == "provider_error"` になり、`detail` は `transient provider error detected (pattern: '<literal>')` を含む。よって `is_transient_error_text` が真になり、`_classify_dispatch` は `recoverability_hint="candidate"` を返す。高確信 sensitive marker が同居すれば既存どおり併記され、safety gate は迂回されない。
- **後処理**: 早期終了の前に、期限切れ（`_raise_step_timeout`）と同じ後処理（`pane_alive=True` での session 解決 → 所有確認つき pane close → 未追跡 holder 記録 → `include_diagnostic=True` の `pane-metadata.json`）を行う。
- **証跡**: 再送と早期終了の証跡は attempt ディレクトリに残す。(a) `continue-ledger.json` の各送信の記録（送り手 `runner` / `watch-triage`、claim 時刻、結果 `sent` / `failed` / `uncertain`）、(b) `pane-metadata.json` の新しい項目 `provider_stall`（`{"resends": <runner が送った回数>, "outcome": "none" | "recovered_or_pending" | "gave_up" | "blocked_uncertain"}`。verdict 経路・早期終了経路・期限経路のいずれでも書く）、(c) console（`kaji.interactive_terminal` logger）の warning 1 行。JSONL の run.log（`RunLogger`）は runner.py の層にあり、Herdr backend の内部からは書かない。早期終了は既存どおり run.log の `workflow_end` / step の error に `CLIExecutionError` の文言として残る。ワークフロー後の確認ではこの 3 か所と run.log を見る。

### 使用例

```python
# 呼び出し側は変わらない（runner.py）
result = execute_interactive_terminal_herdr(step=step, prompt_path=..., verdict_path=..., ...)
# 停止 → 再送で復帰: 通常どおり CLIResult が返る
# 停止 → 台帳の上限まで送っても復帰しない: CLIExecutionError（transient → candidate）
```

```bash
# /watch-triage の continue-sent（herdr pane send-text を直接呼ぶ手順を置き換える）
kaji watch send-continue --event <event-file>
# exit 0: 送った / exit 6: 台帳が拒否（上限到達・クールダウン中・結果不明の送信あり）→ 送らない
# exit 2: 所有または agent_status（idle / done 以外）を確かめられず送らない（claim は failed で確定）
# exit 3: 送信の結果が failed / uncertain
```

## 制約・前提条件

- 期限（`timeout`）の値と期限経路（`StepTimeoutError`）は変えない（Issue の決定事項、#612）。
- 承認・permission の確認画面に入力を送らない（#422 の方針、`/watch-triage` の `approve-confirmation` 禁止）。送ってよい状態を**許可リスト**で定め、それ以外（`blocked`、`working`、`unknown`、欠落・型不正、ownership 不一致、照会失敗）はすべて送らない。
- 不確かな状態を、送信や早期終了の許可に変えない。現在の画面を確認できないとき（recorder state が `recording` 以外）は何もせず、最悪でも現状どおり期限で終わる。
- 通常の経路では入力を一切送らない（`tests/test_interactive_terminal_herdr_session.py` の `test_never_sends_input_keys` は通常経路について維持する）。
- verdict が唯一の完了条件であることは変えない。再送後に戻った agent も verdict でしか完了しない。
- `interactive_terminal_common.py` は multiplexer を触らない（import 境界テストあり）。画面判定の純関数はここに置き、Herdr 呼び出しは `interactive_terminal_herdr.py` に置く。送信台帳は Herdr にも watch にも依存しない新しい小 module（`kaji_harness/continue_ledger.py`）に置き、runner と `kaji watch send-continue` の両方から使う。
- 対象 agent は `claude` だけとする。provider error の再送待ち画面を実ログで確認できているのは Claude Code だけで（#613）、Codex / Antigravity は画面の形が未確認のため、肯定条件を定義せず従来どおり（何もしない）とする。
- 依存: Herdr >= 0.8.2（`pane send-text` / `pane send-keys` / `pane get` の `tokens` と `agent_status` は既存の `/watch-triage` と `read_pane_agent_status` で使用実績あり）。

## 方針

### 1. 再送待ち画面の識別（純関数、`interactive_terminal_common.py`）

transient な単語の部分一致ではなく、Claude Code の「直前のターンが provider error で失敗し、再送を待っている」画面を肯定条件で識別する。

```python
_RESEND_PROMPT_RE = re.compile(r"^\s*❯\s*Resend your message to try again\s*$")
_API_ERROR_LINE_RE = re.compile(r"^\W*API Error\b")
_RESEND_TRAILER_ALLOWED = (r"^\(shift\+tab\b", r"^Checking for updates", r"^\? for shortcuts")
_API_ERROR_LOOKBACK_LINES = 6

def claude_resend_prompt_error(text: str) -> str | None:
    """末尾が Claude Code の再送待ち画面なら、一致した transient pattern を返す。"""
    lines = [l.strip() for l in re.split(r"[\r\n]", _strip_ansi(text)) if l.strip()]
    # (a) 末尾から許可した補助行（入力欄の下の案内・更新確認）を件数を問わず遡り、
    #     最初の補助行でない行が入力欄の placeholder 行 `❯ Resend your message to try again`
    #     （PR #664 review: 停止中も足元の再描画が同じ補助行として積もるため、行数の上限は置かない）
    # (b) よってその行より後ろは、許可した補助行だけ
    # (c) その行の直前 _API_ERROR_LOOKBACK_LINES 行以内に `API Error` で始まる行がある
    # (a)(b)(c) がそろえば find_transient_pattern(placeholder 行) を返す（"try again"）。それ以外は None
```

- 肯定条件の根拠: #613 の実ログの末尾は `●API Error: Connection lost` / 続き 2 行 / `❯ Resend your message to try again` / `(shift+tab o cycle)` / `Checking for updates…` で、(a)(b)(c) を満たす。`❯` 付きの placeholder は入力欄そのものの表示で、agent の応答本文（`●` / `⎿` の項目）としては出ない。
- 除外の根拠: (b) により、placeholder の後に応答・spinner・tool の行が 1 行でもあれば一致しない。よって「再送の後に短い通常応答で復帰した」「通常文に `try again` を含む（`Please try again after changing the fixture.`）」「エラー画面を引用した（`❯` で始まる入力欄の行にならない、または後ろに応答行が続く）」はいずれも一致しない。
- 全文走査の `extract_terminal_diagnostic` は変えない（#296 の目的は事後診断であり、待機中の自動入力の許可とは目的が違う）。
- I/O ラッパは `terminal.log` の末尾 64 KiB だけを読む。

### 2. 送ってよい状態の確認（gate）

停止（`terminal.log` のサイズ不変が `_PROVIDER_STALL_SECONDS = 120` 秒）を検知したら、次をすべて満たすときだけ「再送待ち」と判定する。1 つでも満たさなければ何もしない（再送も早期終了もしない）。

1. `step.agent == "claude"`。
2. 前景 liveness が `active`（既存の判定）。
3. recorder state が `recording`（`interactive_terminal_recorder.read_recorder_state`）。`incomplete` / `unknown` / `complete` は、記録が止まって画面と一致しない可能性があるため不可（ADR 007 v5 の recorder 欠落契約）。
4. `claude_resend_prompt_error(tail)` が値を返す（方針 1）。
5. 新しい helper `_owned_pane_agent_status(herdr, pane_id, origin_pane, run_id) -> str | None` が、`pane get` の成功、`pane_id` の一致、`tokens.kaji_origin` / `tokens.kaji_run` の一致を確かめたうえで `agent_status` を返し、その値が**許可リスト** `{"idle", "done"}` に入る。照会失敗・欠落・型不正・ownership 不一致は `None`（不可）。既存の `read_pane_agent_status` は失敗を `unknown` にまとめるため使わない（`unknown` を許可に変えない）。

### 3. 送信の上限と、部分失敗・結果不明の扱い（runner）

```python
_PROVIDER_STALL_SECONDS = 120
_CONTINUE_MAX_SENDS = 3          # runner と watch-triage の合計（attempt 単位）
_CONTINUE_COOLDOWN_SECONDS = 120 # 送り手を問わず、直前の送信の確定（settle）からこの間は送らない
_CONTINUE_LEASE_SECONDS = 60     # claim から settle までの上限。超えた pending は送り手の異常終了とみなす
_RECOVERY_GRACE_SECONDS = 120    # 最後の送信の確定後、諦める前に復帰を待つ時間

# 時計: 台帳・出力時刻・判定の予定はすべて同じ壁時計 now = time.time() で扱う（台帳は別プロセスの
# watch-triage と共有するため monotonic を使えない）。step の期限だけは従来どおり time.monotonic()。
# 2 つの変数を分ける:
#   last_output_at … terminal.log のサイズが実際に変わったのを観測した時刻。サイズの変化でだけ更新する
#   next_check_at  … 次に停止判定をしてよい時刻。判定の間隔を制御するだけで、出力の証拠には使わない
# 毎 poll:
size = log_size(terminal_log)
if size != last_size:
    last_size, last_output_at = size, now
stalled = now - last_output_at >= _PROVIDER_STALL_SECONDS
if not (stalled and now >= next_check_at and gate_ok()):
    continue
next_check_at = now + _PROVIDER_STALL_SECONDS   # 判定の結果にかかわらず次の判定まで待つ（last_output_at は触らない）
view = continue_ledger.inspect(attempt_dir, now=now)   # 送信可否と諦めてよいかを別々に返す
if view.may_send:
    n = continue_ledger.claim(attempt_dir, sender="runner", now=now)  # 拒否されたら None
    if n is not None:           # 台帳に「送信中」を書いてから送る（claim-before-send）
        ok = send_text(pane, "continue") and send_keys(pane, "Enter")
        continue_ledger.settle(attempt_dir, n, "sent" if ok else ("uncertain" if 一部成功/timeout else "failed"))
elif view.may_give_up:
    _raise_provider_stall(...)  # 早期終了（stalled と gate はこの分岐の前提として成立済み）
# それ以外（他方の送信中・復帰待ち・クールダウン中）は何もしない
```

- **送信の拒否と、諦めて pane を閉じてよいことを分ける**。台帳が追加の送信を拒否しても、それだけでは早期終了しない。早期終了は、`may_give_up` が真（最後の確定から猶予が経過）で、かつその判定の時点で「実際の出力が `_PROVIDER_STALL_SECONDS` 以上増えていない（`last_output_at` で判定）」と「末尾が再送待ち画面（gate）」が成立しているときに限る。agent が復帰すれば出力が増えて `last_output_at` が進むので、停止判定そのものが成立しない。送信した `continue` の echo で出力が増えた場合も、その後 120 秒増えなければ再び停止と判定される（echo が確定時刻より後に届いても、早期終了が恒久的に妨げられることはない）。判定の間隔の制御（`next_check_at`）は `last_output_at` を更新しないので、猶予内の判定を何度挟んでも、猶予後の判定で早期終了できる。他方の送信が進行中（有効な lease 内の `pending`）または確定直後（`_RECOVERY_GRACE_SECONDS` 内）のときは、送らず、閉じもしない。

- **回数は claim の時点で消費する**。送信が失敗しても、結果が分からなくても、取り消さない。よって実際に pane に届いた `continue` の回数は、どんな失敗の組み合わせでも台帳の回数（≤ 3）を超えない。
- **部分成功・結果不明は以後の送信を止める**。`send-text` が成功して `send-keys Enter` が失敗した場合、または Herdr 呼び出しが timeout した場合（`_run_herdr` の timeout は「実行されなかった」ことを保証しない）、台帳にその送信を `uncertain` と記録する。`uncertain` が 1 件でもあれば、以後どちらの送り手も送らない（入力欄に `continue` が積み重なるのを防ぐ）。runner は、その記録の確定（または lease の期限）から `_RECOVERY_GRACE_SECONDS` 後も再送待ち画面が続いていれば早期終了する。
- 確実に未実行と分かる失敗（`send-text` が Herdr のエラー応答で失敗した）は `failed` と記録し、回数は消費したまま、次の判定で上限の範囲内なら再び claim できる。
- 上限 3 回を使い切っても、3 件目の確定から `_RECOVERY_GRACE_SECONDS` が経つまでは早期終了しない。その後の判定で再送待ち画面が続いていれば早期終了する。
- verdict 判定は従来どおりループの先頭で行うため、再送の後に agent が verdict を書けば通常の完了になる。
- **所要時間の見積もりと限界**: 停止中の raw ログが 120 秒以上増えない区間が続く場合、エラーから早期終了まではおよそ `120 × 4 = 480` 秒（+ poll 間隔。3 件目の確定後の猶予 120 秒は、4 回目の判定までの 120 秒と重なる）。#613 の実ログでは停止後も `Checking for updates…` の再描画が書かれており（mtime 18:24:28Z）、chunk ごとの時刻が無いため、120 秒の無更新区間がいつ得られるかは確認できない。120 秒より短い周期で再描画が続く画面では判定が遅れ、最悪の場合は現状どおり期限で終わる（悪化はしない）。この限界をテスト（時間方向の再描画）とドキュメントに明記する。

### 4. `kaji watch` / `/watch-triage` との二重送信の防止（送信前の協調）

検知の抑止ではなく、**実際の送信の直前に両者が同じ台帳を排他ロックの下で確かめる**ことで保証する。

- 台帳 `continue-ledger.json`（attempt ディレクトリ）と module `kaji_harness/continue_ledger.py`:
  - 記録: `{"sender", "claimed_at", "lease_until": claimed_at + _CONTINUE_LEASE_SECONDS, "result": "pending" | "sent" | "failed" | "uncertain", "settled_at"}`。台帳の最上位には `schema_version` と、runner が起動時に書く `owner`（下の「実装時の追記」）を置く。lease の 60 秒は、ownership 確認と Herdr 呼び出し 2 回（各 `_HERDR_COMMAND_TIMEOUT_SECONDS = 10` 秒）を十分に含む上限。
  - **記録の解釈（有界な pending の判別）**: `pending` で `now < lease_until` の記録は「生きた送信」。`pending` で `now >= lease_until` の記録は「送り手の異常終了」とみなし、`uncertain`・`settled_at = lease_until` として扱う。送り手は lease 内に settle できなかった場合も、遅れた settle を書かない（lease 切れの後の書き込みは拒否され、記録は `uncertain` のまま）。
  - `inspect(attempt_dir, now)` はロックの下で台帳を読み、次の 2 つを**別々に**返す（あわせて `last_settled_at` = 最後の記録の確定時刻を返す）。
    - `may_send`: 生きた送信がない、かつ `uncertain` がない、かつ記録の数 < `_CONTINUE_MAX_SENDS`、かつ最後の確定から `_CONTINUE_COOLDOWN_SECONDS` 以上経った。
    - `may_give_up`: 生きた送信がない、かつ（記録の数 ≥ `_CONTINUE_MAX_SENDS` または `uncertain` がある）、かつ最後の確定から `_RECOVERY_GRACE_SECONDS` 以上経った。
    - 生きた送信がある間は、どちらも偽（送らず、閉じない）。
  - `claim(attempt_dir, sender, now)` は同じロックの下で `may_send` を再評価し、真のときだけ `pending` の記録を atomic replace で書いて番号を返す（偽なら `None`）。`inspect` と `claim` の間に他方が claim しても、ここで拒否される。
  - `settle(attempt_dir, n, result, now)` は同じロックの下で、lease 内の n 件目の `result` と `settled_at` を書く。
  - 壊れた台帳（JSON / Pydantic 検証の失敗）は、`may_send` を偽、`may_give_up` を偽とする（不確かさを送信の許可にも pane を閉じる許可にも変えない）。このとき runner は送らずに待ち、最悪でも現状どおり期限で終わる。
- `/watch-triage` の `continue-sent` は、`herdr pane send-text` / `send-keys` を直接呼ぶ代わりに、新しい `kaji watch send-continue --event <event-file>` を使う。このコマンドは event の issue・run_id・step・attempt から attempt ディレクトリを解決し、同じ `claim` を通り、番号を得たときだけ pane の ownership（既存の `kaji_origin` / `kaji_run` の確認）を確かめて送り、lease 内に settle する（ownership を確認できなければ送らずに `failed` で settle する）。claim の拒否は送らずに専用の exit code（6）で終わる。triage は exit 6 のとき、送らずに `still-working`（reason: runner または先行の送信が担当中）を記録して自分のタブを閉じる。runner はその attempt を、`may_give_up` の条件（生きた送信なし・猶予経過・再送待ち画面のまま）がそろったときに早期終了するので、その後は watch の `aborted` の経路（`retry-sent` など）で扱われる。
- **実装時の追記（所有の確認の入力）**: watch の event は pane ごとの `kaji_run` token（`execute_interactive_terminal_herdr` が生成する uuid）を持たず、`pane-metadata.json` も step の終了時にしか書かれない。そのため runner は pane の marker を確認した直後に、台帳の `owner`（`pane_id` / `origin_pane` / `kaji_run`、`continue_ledger.register_owner`）を書く。`send-continue` は claim の後に `read_owner` でこれを読み、`pane get` で `kaji_origin` / `kaji_run` の一致を確かめ、さらに `agent_status` が runner と同じ許可リスト（`idle` / `done`。`continue_ledger.CONTINUE_SEND_ALLOWED_AGENT_STATUSES`）に入るときだけ送る。`owner` が無い・所有が一致しない・許可リスト外（`blocked` を含む）なら、送らずに claim を `failed` で確定して exit 2。送信の結果が `failed` / `uncertain` なら exit 3。triage はどちらでも以後送らずに報告（step 3）へ進む。
- 既存の watch 側の `continue-sent` 上限（`AUTO_RECOVERY_LIMITS`、ledger 単位）はそのまま残す。台帳はそれとは別に、attempt 全体の送信数を送り手によらず 3 に抑える。
- ケースごとの結果:
  - **watch 先行**（watch が t=180 秒で `pane_idle` を出し、triage が先に送る）: triage が claim（1 件目）。runner は 120 秒のクールダウン中は送らない。復帰しなければクールダウン後にどちらかが 2 件目を claim する。合計は 3 を超えない。
  - **runner 先行**: runner が 1 件目。triage は起動後の claim でクールダウン中なら exit 6 で送らない。
  - **同時**: flock で直列化され、後から来た側は生きた送信（`pending`）またはクールダウンで拒否される。
  - **watch の 3 件目の claim 直後に runner が判定**（台帳 `[sent, sent, pending(lease 内)]`）: 生きた送信があるので `may_send` も `may_give_up` も偽。runner は送らず、閉じない。
  - **watch の送信途中**（`send-text` 済み、Enter 前）: 同上。
  - **watch の 3 件目の settle 直後に runner が判定**: 確定から `_RECOVERY_GRACE_SECONDS` 未満なので `may_give_up` は偽。agent が復帰すれば出力が増え、停止判定自体が成立しない。猶予後も再送待ち画面のままなら早期終了する。
  - **送り手が claim 後に異常終了**: `pending` は lease の期限（claim から 60 秒）で `uncertain` とみなされ、以後は送らない。そこから猶予 120 秒後も再送待ち画面のままなら早期終了する。runner が永久に待つことはない。
  - **未復帰で triage が反復送信**: triage の 2 回目以降の送信も必ず `kaji watch send-continue` を通るので、台帳の合計 3 件・`uncertain` 停止が効く。起動済みの triage が後から書かれた記録を無視して送る経路はない。
- provider error を伴わない停止（#342 型）でも、triage の `continue` は同じ台帳を通る（attempt 単位の合計上限が共通になるだけで、従来の振る舞いは変わらない）。

### 5. 早期終了の後処理（`_raise_provider_stall`）

`_raise_step_timeout` と同じ後処理（session 解決 `pane_alive=True` → `_close_owned_herdr_pane_best_effort` → `_track_abnormal_exit_holder` → `_write_herdr_metadata(include_diagnostic=True)`）を行ってから `CLIExecutionError` を送出する。共通部分は小さな helper にまとめ、両者で使う。

### 6. ドキュメント

`docs/cli-guides/interactive-terminal-runner.md` / `.ja.md`（待機と終了条件、「Kaji never sends keys」の範囲と例外、送信台帳、`provider_stall`、所要時間の限界）、`docs/cli-guides/failure-recovery.md` / `.ja.md`（新しい早期終了が candidate）、`docs/cli-guides/watch.md` / `.ja.md`（`kaji watch send-continue` と exit 6）、`.claude/skills/watch-triage/SKILL.md`（`continue-sent` の送信手段の置き換えと exit 6 の扱い）、ADR 007（入力を送る例外）を更新する。

## 重要判断 provenance

| 判断 | 方針 | 出典または前提 | 設計での具体化 |
|------|------|----------------|----------------|
| 対策の置き場所 | runner の verdict 待機ループで検知する | 人の判断: Issue 本文「重要な決定事項」（2026-12-13 の対話で maintainer が選択） | 待機ループの liveness 判定の後に停止判定を置く |
| 検知後の動作 | 上限付き再送 → 戻らなければ transient な `CLIExecutionError` で早期終了 | 人の判断: 同上（「早期終了のみ」「再送のみ」は不採用） | `_recorded_exit_detail` の `provider_error` 分岐を再利用し、`candidate` 分類を既存契約で得る |
| 期限の値 | 変えない | 人の判断: #613 の最終提案コメント（#612 で決定済み） | `StepTimeoutError` の経路は変更しない |
| 画面の識別 | 再送待ちの placeholder 行 + 直前の `API Error` 行 + 後ろは補助行だけ、の肯定条件。対象は `claude` のみ | AI の前提（カテゴリ 2）: #613 の実ログの末尾。review-design（Finding 1）の反例を除外条件にした。verify-design と implement のテスト（実ログ形・反例の fixture）で確かめる | 正規表現と行数を定数にして 1 か所で直せるようにする |
| 送ってよい状態 | 許可リスト（ownership 確認済みの `idle` / `done`、recorder state `recording`）。それ以外は何もしない | 既存方針: #422、ADR 007 v4/v6（ownership）、v5（recorder 欠落契約）。review-design（Finding 2） | 失敗を `unknown` にまとめる既存関数を使わず、`None` を返す helper を新設 |
| 再送の上限・文言 | attempt 全体で 3 回、`continue` + Enter、クールダウン 120 秒 | AI の前提（カテゴリ 2）: `/watch-triage` の `continue-sent`（上限 3、同じ 2 呼び出し）。人が決めた「上限付き」を送り手全体で守る | 台帳で claim 時点に消費する |
| 停止判定の時刻管理 | 実際の出力の時刻（`last_output_at`）と判定の予定（`next_check_at`）を別の変数にし、台帳と同じ壁時計で比べる | AI の前提（カテゴリ 2）: verify-design の 2 回目の指摘（判定のたびに出力時刻を更新すると猶予後に終了できない反例） | 早期終了の条件から「確定後に出力なし」の比較を外し、判定時点の停止 + 画面で判断する |
| 送信の拒否と諦めの分離 | 生きた送信（lease 内の `pending`）の間と、最後の確定から 120 秒の猶予の間は早期終了しない。lease 60 秒を超えた `pending` は異常終了とみなす | AI の前提（カテゴリ 2）: verify-design Regression 1 の反例。lease は Herdr 呼び出しの timeout（10 秒 × 2）と ownership 確認を含む上限 | `inspect` が `may_send` と `may_give_up` を別々に返す |
| 部分失敗・結果不明 | 回数を取り消さず、`uncertain` 以後は送らない | AI の前提（カテゴリ 2）: 既存 `_run_herdr` の timeout 契約。review-design（Finding 4） | `pending` の残留も `uncertain` 扱い |
| `kaji watch` との二重送信 | 送信直前に共有台帳を flock の下で確かめる。triage は `kaji watch send-continue` 経由で送る | AI の前提（カテゴリ 2）: 完了条件が「扱いを決めて示す」ことを求め、方式は委ねている。review-design（Finding 3）の反例（watch 先行・起動済み triage の反復）を検証観点にした | 検知側の抑止（旧 `provider-stall.json`）はやめ、送信側の排他に一本化 |
| #342 型への適用 | 本設計では扱わない（足りないものを記録） | AI の前提（カテゴリ 2）: Issue の決定事項が provider error に限った動作を定めている | 「根本原因」節に記録 |

一方向扉の未決事項はない（すべて定数・attempt 内の内部ファイル・CLI の追加・ドキュメントの変更で、後から安く直せる）。正本の格下げや上書きはしない。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（`interactive_terminal_common.py` / `interactive_terminal_herdr.py` / 新規 `continue_ledger.py` / `kaji watch send-continue` のコマンド）と skill・docs の変更

### 実行時コードの変更

#### Small テスト

- `claude_resend_prompt_error`:
  - #613 の実ログの末尾を縮めた ANSI 付き fixture で `"try again"` を返す（`\r` だけで区切られた redraw 行も行として数える）
  - 誤検知しない（すべて `None`）: (a) 通常文 `Please try again after changing the fixture.` の後に通常出力と空の入力欄 (b) 再送待ち画面の後に、短い通常応答（`●` の 1〜2 行）で復帰した (c) 直前に `API Error` のない placeholder 行 (d) placeholder 行の後ろに許可外の行（spinner・tool の行）がある (e) エラー画面を応答本文で引用した（`●` の項目内に `API Error` と `Resend ...` の文字列がある）(f) 空文字列
- `continue_ledger`（`tmp_path`、時刻を引数で与える）: `inspect` の `may_send` / `may_give_up` を表で固定する。上限到達で `may_send` 偽、クールダウン内で `may_send` 偽、lease 内の `pending` で両方偽、lease 切れの `pending` は `uncertain` 扱い、猶予内は `may_give_up` 偽・猶予後は真、壊れた JSON で両方偽、lease 切れ後の遅れた `settle` は拒否、`inspect` と `claim` の間に他方が claim したら `claim` が `None`、claim は settle 前に記録済み（claim-before-send）、2 つの送り手の交互の claim で合計が 3 を超えない、別プロセスからの同時 claim が直列化される（`multiprocessing` で 2 プロセス）
- 早期終了の detail が `is_transient_error_text` で真になり、`_classify_dispatch`（`CLIExecutionError`）が `recoverability_hint="candidate"` を返す（detail の文字列から分類まで通す）

#### Medium テスト

既存の FakeHerdr（`tests/test_interactive_terminal_herdr_session.py`）と同じ方式で、process-info（`active`）、`pane get`（tokens と `agent_status`）、`terminal.log` の内容・サイズと `terminal.log.state`、`time.monotonic` / `time.sleep` / 壁時計を差し替えて待機ループを動かす。

- 停止 + 再送待ち画面 + `idle` → `send-text <pane> continue` と `send-keys <pane> Enter` がこの順で 1 回ずつ呼ばれ、台帳に `runner` の `sent` が 1 件
- 再送の後に `terminal.log` が増え、続いて verdict が現れる → `CLIResult` が返り、送信は 1 回のまま、`pane-metadata.json` の `provider_stall.resends == 1`
- 3 回送っても再送待ち画面のまま → 期限より前に `CLIExecutionError`（detail に `try again`）。所有確認つき close、`pane-metadata.json` の `terminal_diagnostic`、`provider_stall.outcome == "gave_up"`
- 送ってよい状態でないときは何もしない（期限で従来どおり `StepTimeoutError`）: `agent_status` が `blocked` / `working` / `unknown` / 欠落、`pane get` の失敗、ownership tokens の不一致、recorder state が `incomplete` / `unknown`、agent が `codex`、出力が増え続けている
- 部分失敗: `send-text` 成功・`send-keys` 失敗 → 台帳は `uncertain`、以後は送らず、確定から猶予後の判定で早期終了（猶予内の判定では閉じない）。Herdr 呼び出しの timeout → 同じ。`send-text` の確定的な失敗 → `failed`、回数は消費、上限内で次の claim が可能
- watch との協調: 台帳に `watch-triage` の直前の送信がある（クールダウン中）→ runner は送らない。`watch-triage` の送信が 2 件ある → runner は 1 件だけ送れ、その確定から猶予後に早期終了
- 猶予内の判定を挟んだ後の早期終了（verify-design の 2 回目の指摘）: 出力は増えないまま、(a) 正常 settle: 3 件目の claim t=360.0・settle t=361.0、判定 t=360.1（送信中のため何もしない）/ t=480.1（猶予内のため何もしない）/ t=600.1 → t=600.1 で早期終了 (b) lease 切れ: 3 件目の claim t=360.0 の直後に送り手が異常終了（lease の期限 t=420.0）、判定 t=360.1 / 480.1（猶予内）/ 600.1 → t=600.1 で早期終了。どちらも `last_output_at` は判定で変わらないことを確かめる。(c) `continue` の echo が settle の後に届き、その後 120 秒以上増えない → 猶予後の判定で早期終了する。(d) 猶予内に出力が増え続ける（復帰）→ 早期終了せず verdict で完了
- 競合（verify-design Regression 1）: 台帳 `[sent, sent, pending(lease 内)]`（watch の 3 件目の claim 直後・送信途中）で runner が判定 → 送らず、pane を閉じない。`[sent, sent, sent(確定直後)]` → 閉じない。同じ台帳で猶予経過後も再送待ち画面 → 早期終了。3 件目の確定後に出力が増えて復帰 → 早期終了せず verdict で完了。`pending` が lease 切れ（送り手の異常終了）→ `uncertain` とみなして送らず、lease の期限 + 猶予の後に早期終了
- 時間方向: 停止後に 120 秒未満の周期で再描画が続く → 判定しない（期限で従来どおり終わる）ことを固定し、ドキュメントの限界の記述と一致させる
- 既存の `test_never_sends_input_keys` が通る（通常経路は入力を送らない）
- `kaji watch send-continue`: event から attempt ディレクトリを解決し、`Claimed` のときだけ ownership を確かめて 2 呼び出しを送る。runner が直前に送っている（クールダウン）・上限到達・`uncertain` のときは送らずに exit 6

#### Large テスト

- 追加しない。上流の接続断は意図して起こせず（anthropics/claude-code Issue 87324 / 75543）、実 Herdr + 実 Claude での確認は決定論的にならない。振る舞いは Herdr CLI・`terminal.log`・時刻という外部境界の差し替えで決まり、Medium で検証できる（`docs/dev/testing-convention.md`）。実環境での確認は Issue の「ワークフロー後の確認」（次の実発生時に run.log、`pane-metadata.json`、`continue-ledger.json` で確認）に分けてある。

### skill と docs の変更

- `.claude/skills/watch-triage/SKILL.md` の `continue-sent` 手順の置き換えは、`kaji watch send-continue` の exit code の契約を Medium テストで固定し、skill 本文がその command と exit 6 の扱いを記すことをレビューで確かめる。

### 長時間 acceptance の配置

なし。追加するテストは時刻を差し替える Small / Medium で、実時間の待機（120 秒など）を含まない。プロセス間の flock のテストも短時間で終わる。nested `kaji run`、外部 agent を含む dogfooding、修正ごとの新環境での反復 acceptance はない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | あり（追記） | ADR 007 は「キー入力は送らない（#422）」を resume の文脈で記す。provider error の再送待ちに限って、共有台帳の下で入力を送る例外を 1 項目追記する。新しい技術選定ではないので新規 ADR は不要 |
| docs/ARCHITECTURE.md | なし | 層の構成は変わらない（小 module の追加のみ） |
| docs/dev/ | なし | 開発手順・workflow は変わらない |
| docs/reference/ | なし | 規約・API 仕様は変わらない |
| docs/cli-guides/ | あり | `interactive-terminal-runner.md` / `.ja.md`（待機・終了条件、入力を送る例外、送信台帳、`provider_stall`、所要時間の限界）、`failure-recovery.md` / `.ja.md`（新しい早期終了が candidate）、`watch.md` / `.ja.md`（`kaji watch send-continue` と exit 6） |
| AGENTS.md | なし | 規約は変わらない |
| .claude/skills/watch-triage/SKILL.md | あり | `continue-sent` の送信を `kaji watch send-continue` に置き換え、exit 6 のときは送らずに `still-working` を記録してタブを閉じる |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|-----------|---------------------|
| 待機ループ | `kaji_harness/interactive_terminal_herdr.py`（`execute_interactive_terminal_herdr` の `while time.monotonic() < deadline:`、`_raise_step_timeout`、`_classify_herdr_process_liveness`、`read_pane_agent_status`） | 抜ける条件は verdict / pane 消失 / シェル復帰 / 期限の 4 つ。`agent_status` は `pane get` で読める（`working` / `idle` / `done` / `blocked`） |
| transcript 診断 | `kaji_harness/interactive_terminal_common.py`（`_strip_ansi`、`extract_terminal_diagnostic`、`_terminal_exit_detail`、`_format_terminal_exit_detail`） | 全文走査（#296）。`provider_error` の detail は pattern literal と sensitive marker を載せる |
| transient pattern | `kaji_harness/cli.py`（`_TRANSIENT_PATTERNS`、`find_transient_pattern`） | `"try again"` / `"overloaded"` / `"rate limit"` / `"at capacity"` を含む |
| 失敗の分類 | `kaji_harness/recovery/classify.py`（`_classify_dispatch`） | `CLIExecutionError` で `is_transient_error_text` が真なら `recoverability_hint="candidate"` |
| watch の検知周期と上限 | `kaji_harness/watch/constants.py`、`kaji_harness/watch/detect.py` | `POLL_INTERVAL_SECONDS = 180`、`PANE_IDLE_POLLS = 2`、`continue-sent` の上限 3（単位 issue, run_id, step, attempt）。`quiet` のとき `pane_idle` を出さない |
| watch-triage の continue-sent | `.claude/skills/watch-triage/SKILL.md` | `herdr pane send-text <pane> continue && herdr pane send-keys <pane> Enter`。承認画面は承認せず handoff |
| Herdr CLI | `herdr pane send-text --help` / `herdr pane send-keys --help`（ローカルで確認） | `Usage: herdr pane send-text <PANE_ID> <TEXT>`、`Usage: herdr pane send-keys <PANE_ID> <KEY>...` |
| 実障害ログ | `.kaji-artifacts/582/runs/261202021853/steps/implement/attempt-001/terminal.log`、`.kaji-artifacts/613/investigation/report.md`、incident #613 | 末尾 3 行目に `Resend your message to try again`。エラー前の自動再試行中は出力が増え続ける |
| 入力を送らない方針 | `docs/adr/007-interactive-terminal-runner.md`、#422、`tests/test_interactive_terminal_herdr_session.py::test_never_sends_input_keys` | 承認画面・lock screen にキーを送らない |
| bug 設計の escape clause | `.claude/skills/_shared/design-by-type/bug.md` | OB を直接示す実ログは実装前 Red の代わりにできる。恒久回帰テストは必須 |
| 上流の障害 | https://github.com/anthropics/claude-code/issues/87324 、https://github.com/anthropics/claude-code/issues/75543 | 接続断の後、手動の再送が必要な停止になる報告 |
| recorder state | `kaji_harness/interactive_terminal_recorder.py`（`read_recorder_state`） | `recording` / `complete` / `incomplete <errno>` / 読めなければ `unknown`。`recording` 以外は画面との一致を保証しない |
| Herdr 呼び出しの timeout | `kaji_harness/interactive_terminal_herdr.py`（`_run_herdr`、`_HERDR_COMMAND_TIMEOUT_SECONDS = 10`） | timeout は `CLIExecutionError` になり、操作が実行されなかったことを保証しない |
| ファイルロック | https://docs.python.org/3/library/fcntl.html#fcntl.flock | `fcntl.flock(fd, LOCK_EX)` はプロセス間の排他ロックを取る（Linux / macOS） |
| 設計レビュー | Issue #661 の review-design RETRY コメント（Finding 1–4）、verify-design RETRY コメント（Regression 1） | 部分一致の誤検知、`unknown` の許可、検知抑止では止まらない triage の反復、部分失敗の上限超過の反例 |

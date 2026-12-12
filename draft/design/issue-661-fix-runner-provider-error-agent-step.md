# [設計] provider error で入力待ちになった agent を runner が検知し、上限付き再送と早期終了を行う

Issue: #661

## 概要

Herdr runner の verdict 待機ループ（`kaji_harness/interactive_terminal_herdr.py` の `execute_interactive_terminal_herdr`）は、agent が provider error の後に入力待ちで止まっても step の期限まで待ち続ける。待機中に「`terminal.log` の出力が一定時間増えず、かつ transcript の末尾数行に transient provider error がある」状態を検知し、`continue` を上限 3 回まで再送し、それでも戻らなければ transient と分類される `CLIExecutionError` で期限前に step を終える。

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

公開インターフェース（`execute_interactive_terminal_herdr` の引数・戻り値・送出する例外の型）は変えない。変わるのは待機中の振る舞いと、新しい早期終了の経路である。

### 入力

- 新しい引数・設定はない。しきい値は module 定数とする（下の「方針」）。
- 待機中に新たに読むもの: `terminal.log` のサイズ（毎 poll）と末尾（停止を検知したときだけ）、Herdr `pane get` の `agent_status`（停止かつ末尾一致のときだけ）。

### 出力

- **再送**: `herdr pane send-text <pane_id> continue` → `herdr pane send-keys <pane_id> Enter`（`/watch-triage` の `continue-sent` と同じ 2 呼び出し。Herdr CLI の usage は `herdr pane send-text <PANE_ID> <TEXT>` / `herdr pane send-keys <PANE_ID> <KEY>...`）。
- **早期終了**: `CLIExecutionError(step.id, 1, detail, session_resolution=resolved)`。`detail` はシェル復帰経路と同じ既存の `_recorded_exit_detail(terminal_log, prefix=...)`（内部で `_format_terminal_exit_detail` を使い、recorder state も併記する）で組み立てる。prefix は固定文 `"Agent stayed stopped at a provider error after 3 resends before writing verdict.yaml"`（回数は定数から埋める）。transcript に provider error があるので `kind == "provider_error"` の分岐になり、`detail` は `transient provider error detected (pattern: 'try again')` を含む。よって `is_transient_error_text` が真になり、`_classify_dispatch` は `recoverability_hint="candidate"` を返す。高確信 sensitive marker が同居すれば既存どおり併記され、safety gate は迂回されない。
- **後処理**: 早期終了の前に、期限切れ（`_raise_step_timeout`）と同じ後処理（`pane_alive=True` での session 解決 → 所有確認つき pane close → 未追跡 holder 記録 → `include_diagnostic=True` の `pane-metadata.json`）を行う。
- **`pane-metadata.json`**: 新しい項目 `provider_stall_resends`（int。送った回数）を、verdict 経路・早期終了経路・期限経路のいずれでも書く（0 回でも書く）。
- **`provider-stall.json`**（attempt ディレクトリ、新規）: runner が再送を始めたら書く。`{"state": "resending" | "gave_up", "resends": <int>, "updated_at": "<UTC ISO 8601>", "pattern": "<一致した transient pattern>"}`。atomic replace で書く。`kaji watch` との二重送信を避けるために読む（下の「方針 4」）。
- **run.log / console**: 再送ごとに warning を 1 行出す（`provider error stall detected: step=... pane=... pattern=... resend=1/3`）。

### 使用例

```python
# 呼び出し側は変わらない（runner.py）
result = execute_interactive_terminal_herdr(step=step, prompt_path=..., verdict_path=..., ...)
# 停止 → 再送で復帰: 通常どおり CLIResult が返る
# 停止 → 3 回再送しても復帰しない: CLIExecutionError（transient → candidate）
```

## 制約・前提条件

- 期限（`timeout`）の値と期限経路（`StepTimeoutError`）は変えない（Issue の決定事項、#612）。
- 承認・permission の確認画面に入力を送らない（#422 の方針、`/watch-triage` の `approve-confirmation` 禁止）。Herdr の `agent_status` が `blocked` のときは送らない。
- 通常の経路では入力を一切送らない（`tests/test_interactive_terminal_herdr_session.py` の `test_never_sends_input_keys` は通常経路について維持する）。入力を送るのは「停止 + 末尾 provider error + `agent_status` が `working` / `blocked` 以外」がそろったときだけである。
- verdict が唯一の完了条件であることは変えない。再送後に戻った agent も verdict でしか完了しない。
- `interactive_terminal_common.py` は multiplexer を触らない（import 境界テストあり）。末尾判定の純関数はここに置き、Herdr 呼び出しは `interactive_terminal_herdr.py` に置く。
- 依存: Herdr >= 0.8.2（`pane send-text` / `pane send-keys` / `pane get` の `agent_status` は既存の `/watch-triage` と `read_pane_agent_status` で使用実績あり）。

## 方針

### 1. 末尾判定の純関数（`interactive_terminal_common.py`）

```python
_PROVIDER_STALL_TAIL_LINES = 8

def transcript_tail_provider_error(text: str) -> str | None:
    """ANSI 除去後の末尾 _PROVIDER_STALL_TAIL_LINES 行（空白のみの行を除く）に
    transient pattern があれば、その literal を返す。"""
    clean = _strip_ansi(text)
    lines = [l for l in re.split(r"[\r\n]", clean) if l.strip()]
    return find_transient_pattern("\n".join(lines[-_PROVIDER_STALL_TAIL_LINES:]))
```

- 全文走査の `extract_terminal_diagnostic` は変えない（#296 の目的は事後診断であり、待機中の判定とは目的が違う）。
- 8 行の根拠: #613 の実ログでは一致行が末尾から 3 行目。Claude の入力欄の下の補助行（`(shift+tab ...)`、`Checking for updates…` など）が数行増えても入る大きさで、かつ再送後に agent が作業に戻れば spinner や応答の行ですぐに押し出される大きさ。
- I/O ラッパは `terminal.log` の末尾 64 KiB だけを読む（ANSI を含む raw で数十行以上に相当する。毎回全文を読まない）。

### 2. 停止の検知と再送（待機ループ）

```python
_PROVIDER_STALL_SECONDS = 120
_PROVIDER_STALL_MAX_RESENDS = 3
_PROVIDER_STALL_RESEND_TEXT = "continue"

# ループ前
last_size = _log_size(terminal_log); last_growth = time.monotonic(); resends = 0
# 毎 poll（liveness 判定の後、liveness == "active" のときだけ）
size = _log_size(terminal_log)
if size != last_size: last_size, last_growth = size, now
elif now - last_growth >= _PROVIDER_STALL_SECONDS:
    pattern = transcript_tail_provider_error(read_tail(terminal_log))
    if pattern is not None and _pane_agent_status(...) not in ("working", "blocked"):
        if resends >= _PROVIDER_STALL_MAX_RESENDS:
            write provider-stall.json(state="gave_up"); _raise_provider_stall(...)  # 早期終了
        send-text continue; send-keys Enter; resends += 1
        write provider-stall.json(state="resending"); warning
    last_growth = now   # 判定の結果にかかわらず次の判定まで _PROVIDER_STALL_SECONDS 待つ
```

- 再送の回数は attempt 単位で累積する（復帰しても戻さない）。`kaji watch` の `continue-sent` の上限の単位（issue, run, step, attempt）と同じにし、1 attempt で送る回数の上限を全体で 3 に保つ。
- 3 回送って 4 回目の検知で早期終了する。エラーから早期終了までの最長はおよそ `120 × 4 = 480` 秒（+ poll 間隔）で、期限 3600 秒に比べて十分短い（EB の「数分程度」）。
- `agent_status` の取得（`pane get`）に失敗したら送らず、その回は何もしない（失敗を「送ってよい」と解釈しない。最悪でも現状どおり期限で終わる）。
- 送信の Herdr 呼び出しが失敗したら（`CLIExecutionError`）、送れなかったものとして warning を出し、回数に数えない。続く判定で再び試み、上限に達しないまま期限に達すれば現状どおり `StepTimeoutError`。
- verdict 判定は従来どおりループの先頭で行うため、再送の後に agent が verdict を書けば通常の完了になる。

### 3. 早期終了の後処理（`_raise_provider_stall`）

`_raise_step_timeout` と同じ後処理（session 解決 `pane_alive=True` → `_close_owned_herdr_pane_best_effort` → `_track_abnormal_exit_holder` → `_write_herdr_metadata(include_diagnostic=True)`）を行ってから `CLIExecutionError` を送出する。共通部分は小さな helper にまとめ、両者で使う（後処理の重複を増やさない）。

### 4. `kaji watch` / `/watch-triage` との二重送信の扱い

- 方針: **provider error による停止は runner が担当し、runner が対処している間は `kaji watch` が `pane_idle` を出さない**。runner の対処は必ず「復帰（agent が `working` に戻り、watch の idle 回数がリセットされる）」か「早期終了（run が終わり、watch は `aborted` の経路で扱う）」で終わるため、watch が同じ停止に `continue` を送る場面がなくなる。
- 仕組み: runner は再送を始めたら attempt ディレクトリの `provider-stall.json` を書く。`kaji_harness/runstate/facts.py` は `pane-metadata.json` と同じく最新 attempt のこのファイルを読み、`RunFacts` に載せる。`kaji_harness/watch/detect.py` は、最新 attempt の `state == "resending"` かつ `updated_at` が `_PROVIDER_STALL_SECONDS × (_PROVIDER_STALL_MAX_RESENDS + 1)` + 余裕（計 600 秒）以内なら、その Issue を `quiet`（`pane_idle` の event を出さない）とする。古い記録（runner が異常終了した等）は無視し、watch の通常の検知に戻す。
- 順序の根拠: runner の最初の再送は停止から 120 秒後。watch の `pane_idle` は 180 秒間隔の poll で `working` 以外が 2 回続く必要があり（`POLL_INTERVAL_SECONDS = 180`、`PANE_IDLE_POLLS = 2`）、停止から最短でも 180 秒超かかる。よって runner の再送が先に起き、その時点で `provider-stall.json` があるので watch は抑止される。
- 残る重なり: Herdr の `agent_status` が出力の停止より前から `working` 以外だった場合に限り、watch が先に `pane_idle` を出しうる。このとき `/watch-triage` は先に `working` かどうかを確かめ、runner の再送で戻っていれば `still-working` を記録して送らない。送り合いが起きても送る文言は同じ `continue` で、入力待ちの画面に対するものなので害は小さい。
- provider error を伴わない停止（#342 型）では `provider-stall.json` は書かれず、watch の検知は従来どおり働く。

### 5. ドキュメント

`docs/cli-guides/interactive-terminal-runner.md` / `.ja.md` の Behavior（待機と終了条件。「Kaji never sends keys」の範囲と、新しい例外）、`docs/cli-guides/failure-recovery.md` / `.ja.md`（新しい早期終了の文言が candidate になること）、`docs/cli-guides/watch.md` / `.ja.md`（`provider-stall.json` による `pane_idle` の抑止）を更新する。

## 重要判断 provenance

| 判断 | 方針 | 出典または前提 | 設計での具体化 |
|------|------|----------------|----------------|
| 対策の置き場所 | runner の verdict 待機ループで検知する | 人の判断: Issue 本文「重要な決定事項」（2026-12-13 の対話で maintainer が選択） | 待機ループの liveness 判定の後に停止判定を置く |
| 検知後の動作 | 上限付き再送 → 戻らなければ transient な `CLIExecutionError` で早期終了 | 人の判断: 同上（「早期終了のみ」「再送のみ」は不採用） | `_terminal_exit_detail` の `provider_error` 分岐を再利用し、`candidate` 分類を既存契約で得る |
| 期限の値 | 変えない | 人の判断: #613 の最終提案コメント（#612 で決定済み） | `StepTimeoutError` の経路は変更しない |
| 停止としきい値（120 秒・末尾 8 行） | `terminal.log` のサイズ不変 120 秒 + ANSI 除去後の末尾 8 非空行に transient pattern | AI の前提（カテゴリ 2）: #613 の実ログ（一致行が末尾 3 行目、Claude 自身の再試行中は出力が増え続ける）。review-design と implement のテスト（実ログ形の fixture）で確かめる | 定数にして 1 か所で直せるようにする |
| 再送の上限・文言 | 3 回、`continue` + Enter | AI の前提（カテゴリ 2）: `/watch-triage` の `continue-sent`（上限 3、同じ 2 呼び出し）と `AUTO_RECOVERY_LIMITS` に合わせる。review-design で確かめる | attempt 単位の累積とする |
| 承認画面に送らない | `agent_status` が `working` / `blocked` なら送らない。取得失敗も送らない | 既存方針: #422、`/watch-triage` の `approve-confirmation` 禁止 | gate を末尾一致の後に置き、Herdr 呼び出しを停止時だけにする |
| `kaji watch` との二重送信 | runner の対処中は watch の `pane_idle` を抑止する（`provider-stall.json`） | AI の前提（カテゴリ 2）: 完了条件が「扱いを決めて示す」ことを求め、方式は委ねている。watch の検知周期（180 秒 × 2）の定数が根拠。review-design で確かめ、implement のテストで示す | 古い記録（600 秒超）は無視する |
| #342 型への適用 | 本設計では扱わない（足りないものを記録） | AI の前提（カテゴリ 2）: Issue の決定事項が provider error に限った動作を定めている。新しい停止種別の動作は別の判断 | 「根本原因」節に記録 |

一方向扉の未決事項はない（すべて定数・内部ファイル・ドキュメントの変更で、後から安く直せる）。正本の格下げや上書きはしない。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（`interactive_terminal_common.py` / `interactive_terminal_herdr.py` / `runstate/facts.py` / `watch/detect.py`）

### 実行時コードの変更

#### Small テスト

- `transcript_tail_provider_error`:
  - #613 の実ログの末尾を縮めた ANSI 付き fixture（`●API Error: Connection lost` … `❯ Resend your message to try again` … `Checking for updates…`）で `"try again"` を返す
  - 途中に provider error があり、その後に通常の出力が 8 行以上続く transcript では `None`（誤検知しない）
  - provider error のない transcript、空文字列では `None`
  - `\r` だけで区切られた redraw 行も行として数える
- 早期終了の detail が `is_transient_error_text` で真になり、`_classify_dispatch`（`CLIExecutionError`）が `recoverability_hint="candidate"` を返す（detail の文字列から分類まで通す）
- watch の detect: `provider-stall.json` 相当の facts が `resending` かつ新しいときは `pane_idle` を出さない。600 秒より古い・`gave_up`・無いときは従来どおり出す

#### Medium テスト

既存の FakeHerdr（`tests/test_interactive_terminal_herdr_session.py`）と同じ方式で、process-info（`active`）、`pane get` の `agent_status`、`terminal.log` の内容とサイズ、`time.monotonic` / `time.sleep` を差し替えて待機ループを動かす。

- 出力が止まり末尾が provider error → `send-text <pane> continue` と `send-keys <pane> Enter` がこの順で 1 回ずつ呼ばれ、`provider-stall.json` が `resending, resends=1` になる
- 再送の後に `terminal.log` が増え、続いて verdict が現れる → `CLIResult` が返り、再送は 1 回のまま、`pane-metadata.json` の `provider_stall_resends == 1`
- 3 回再送しても止まったまま → 期限より前に `CLIExecutionError`（detail に `try again`）。所有確認つき close が呼ばれ、`pane-metadata.json` に `terminal_diagnostic` があり、`provider-stall.json` は `gave_up`
- 誤検知しない: (a) 出力が増え続け末尾が provider error → 送らない (b) 止まっているが末尾は通常出力で途中に過去の provider error → 送らない (c) 止まって末尾 provider error だが `agent_status` が `blocked` / `working` / 取得失敗 → 送らない。いずれも期限で従来どおり `StepTimeoutError`
- 送信の Herdr 呼び出しが失敗 → 回数に数えず、例外を外に出さない
- 既存の `test_never_sends_input_keys` が通る（通常経路は入力を送らない）
- `runstate/facts.py` が最新 attempt の `provider-stall.json` を読み、壊れた JSON は既存の read error と同じ扱いにする

#### Large テスト

- 追加しない。上流の接続断は意図して起こせず（anthropics/claude-code Issue 87324 / 75543）、実 Herdr + 実 Claude での確認は決定論的にならない。`docs/dev/testing-convention.md` の条件に沿うと、振る舞いは Herdr CLI と terminal.log という外部境界の差し替えで完全に決まり、Medium で検証できる。実環境での確認は Issue の「ワークフロー後の確認」（次の実発生時に run.log と `pane-metadata.json` で確認）に分けてある。

### 長時間 acceptance の配置

なし。追加するテストは時刻を差し替える Small / Medium で、実時間の待機（120 秒など）を含まない。nested `kaji run`、外部 agent を含む dogfooding、修正ごとの新環境での反復 acceptance はない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | あり（追記） | ADR 007 は「キー入力は送らない（#422）」を resume の文脈で記す。provider error の停止に限って入力を送る例外を 1 項目追記する。新しい技術選定ではないので新規 ADR は不要 |
| docs/ARCHITECTURE.md | なし | モジュール構成は変わらない |
| docs/dev/ | なし | 開発手順・workflow は変わらない |
| docs/reference/ | なし | 規約・API 仕様は変わらない |
| docs/cli-guides/ | あり | `interactive-terminal-runner.md` / `.ja.md`（Behavior の待機・終了条件、「never sends keys」の範囲、`provider-stall.json`、`provider_stall_resends`）、`failure-recovery.md` / `.ja.md`（新しい早期終了が candidate）、`watch.md` / `.ja.md`（`pane_idle` の抑止条件） |
| AGENTS.md | なし | 規約は変わらない |
| .claude/skills/watch-triage/SKILL.md | なし（確認のみ） | 抑止は watch の検知側で行い、triage の手順は変えない。`working` を先に確かめる既存手順が残る重なりを吸収する |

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

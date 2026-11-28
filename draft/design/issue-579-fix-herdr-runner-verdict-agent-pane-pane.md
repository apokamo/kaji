# [設計] Herdr runner の verdict 待ちで agent pane が消えたときの後処理と、中断由来の消失の起票抑止

Issue: #579

## 概要

`kaji_harness/interactive_terminal_herdr.py` の verdict 待ちループで、`herdr pane process-info` が
`pane_not_found` を返したときの `CLIExecutionError` を捕まえていない。そのため step ID が
`interactive_terminal` の `dispatch_failure` として workflow が ERROR になり、session 解決も
`pane-metadata.json` も残らず、操作者の中断でもインシデントが起票される。これを、pane の消失を
`pane get` で確かめたうえで実際の step の失敗として後処理し、中断で終わった消失だけを
incident 記録の対象外の新しい cause に分ける。

## 背景・目的

### Observed Behavior (OB)

一次情報: apokamo/kamo2#2292 の調査報告（run `261115171806`。引用 1〜5）、Issue 本文「再現 A / B」。

- `run.log`: `failure_event kind=dispatch_exception ... synthetic=true` →
  `workflow_end status=ERROR error=CLIExecutionError: Step 'interactive_terminal' CLI exited with code 1: {"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:process_info"}`
- `steps/staging-deploy-plan/attempt-001/` に `pane-metadata.json` が無い（`terminal.log` と
  `terminal.log.state` = `complete` はある）
- recovery の分類は `dispatch_failure`（`decision=not_resumable`）で、`incident_recorded action=regression_created`
- `terminal.log` の末尾（ANSI 除去後）: `■ Conversation interrupted - use /feedback if something went wrong`
  → `› Shutting down...` → `Token usage: total=25,773 ...` →
  `To continue this session, run: codex resume 01a1de49-001e-7fa1-97da-f3b71c1443d9`

### Expected Behavior (EB)

一次情報: Issue 本文「期待する動き」1〜3、「完了条件」、「重要判断」。

1. 待ちループで `pane_not_found` を捕まえ、`pane get` でも pane が無いと確かめたら、shell に戻ったときと
   同じ後処理（実際の `step.id`、`_resolve_abnormal_exit_session(..., pane_alive=False)`、
   `_write_herdr_metadata(include_diagnostic=True)`）を経た例外にする
2. `process-info` が 1 回 `pane_not_found` を返しても、`pane get` で pane があれば消失として扱わない
3. 消失が確かめられ、`terminal.log` が中断（`Conversation interrupted` → `Shutting down...`、その後に
   `Token usage` / `codex resume` の案内が続く形を含む）で終わる場合は、incident 記録の対象外の
   新しい cause に分類する。手動再開（`kaji recover --retry-failed-step` / `kaji run-series --resume`）は
   cause を理由に拒否しない。自動再開の候補にもしない
4. 中断で終わっていない消失は、従来どおり `dispatch_failure` として incident 記録の対象にする

### 再現手順

Issue 本文「再現」をそのまま正本とする（設計で手順を変えない）。

1. **A（workflow の ERROR まで）**: Herdr の pane で、Herdr backend を使う workflow を `kaji run` で起動する
   → agent の pane で Codex のターンを Ctrl-C で中断し Codex を終了する → 4 秒以内にその pane の
   shell を Ctrl-D / `exit`（または `herdr pane close <pane>`）で終わらせる → OB の `run.log` になる
2. **B（単体）**: 一時 pane を split → `herdr pane run <pane> "sleep 2; exit"` →
   `_get_herdr_process_info(herdr, pane_id)` を 0.5 秒ごとに呼ぶ → 約 2 秒で OB の指紋になる

Herdr の応答形は本設計の作業中に Herdr 0.9.5 で確かめた（存在しない pane を指定。exit 1、JSON は stderr）:

```text
$ herdr pane get w9:p999
{"error":{"code":"pane_not_found","message":"pane w9:p999 not found"},"id":"cli:pane:get"}
$ herdr pane process-info --pane w9:p999
{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:process_info"}
```

`_run_herdr` は非 0 終了で `CLIExecutionError("interactive_terminal", returncode, stderr or stdout)` を
上げるので、この JSON は例外の `stderr` 属性に入る。

### 根本原因（Root Cause）

- **なぜ**: 待ちループ（main `bf97995` の 387 行目 `process_info = _get_herdr_process_info(herdr, pane_id)`）を
  囲む `try` は `except KeyboardInterrupt` だけを持つ。shell に戻った状態を
  `_PROCESS_EXIT_CONFIRMATIONS = 3` 回（間隔 `_VERDICT_POLL_INTERVAL_SECONDS = 2`）見る前に pane 自体が
  消えると、`_run_herdr` が投げる `CLIExecutionError("interactive_terminal", 1, <herdr の JSON>)` が
  そのまま runner まで上がる。runner の `_record_dispatch_failure` は `failure_event.step_id` と
  `result.json` の `step_id` には runner 側の実際の `step.id` を渡す。旧 ID `interactive_terminal` が残るのは
  例外自身（`CLIExecutionError.step_id`）と、そのメッセージ `Step 'interactive_terminal' CLI exited ...` を
  写した `result.json.error` / `workflow_end.error` である。加えて `session_resolution` が無いため
  `result.json` の `session_id` は resume 入力の fallback になり、`pane-metadata.json` は書かれない
- **いつから**: kamo2#2292 の調査（§ ③）によれば 0.20.1 から同じ形。kaji 0.24.0・v0.25.0・main でも同じ
- **同根の他の壊れ箇所**: 同じ `_get_herdr_process_info` を呼ぶ箇所を調べた
  - `inspect_agent_pane` / `pane_foreground`: `CLIExecutionError` を捕まえて `unknown` / `absent` にしている。問題なし
  - `_wait_for_herdr_launcher_start`（launcher 起動待ち）: `CLIExecutionError` は呼び出し側の
    `except CLIExecutionError` が捕まえ、pane close と `pane-metadata.json`（`include_diagnostic=True`）を
    残してから再送出する。step ID は `interactive_terminal` のままだが、起動段階の失敗であり本 Issue の
    対象（verdict 待ち）と段階が違う。本 Issue では変えない
  - `cli:pane:current`（起動前の確認）の `pane_not_found` は #575 で扱う別物

## インターフェース

公開 CLI の引数・終了コード・出力形式は変えない。変わるのは、例外の型と文言、`recovery.json` に
書かれうる cause の値（追加のみ）、triage コメントの文言。

### 入力

- 待ちループ中の Herdr CLI 応答（`pane process-info` / `pane get`）
- attempt の `terminal.log`（recorder の生 PTY 記録。ANSI 制御文字を含む）

### 出力

| 状況 | 送出する例外 | step_id | `session_resolution` | `pane-metadata.json` | triage の cause | incident |
|---|---|---|---|---|---|---|
| 消失を確認 ∧ `terminal.log` が中断で終わる | `AgentPaneInterruptedError`（新設。`CLIExecutionError` のサブクラス） | 実際の `step.id` | `_resolve_abnormal_exit_session(..., pane_alive=False)` | `include_diagnostic=True` で書く | `agent_pane_interrupted`（新設） | 記録しない |
| 消失を確認 ∧ 中断で終わらない | `CLIExecutionError` | 実際の `step.id` | 同上 | 同上 | `dispatch_failure`（従来どおり） | 記録する |
| 消失を確認 ∧ 確認後の再確認で `verdict.yaml` がある | 送出しない（正常に `CLIResult` を返す。方針 2.5） | — | verdict 経路と同じ | close なしで書く | — | — |
| `process-info` が `pane_not_found` ∧ `pane get` で pane がある | 送出しない（次の poll へ） | — | — | — | — | — |
| `process-info` / `pane get` が `pane_not_found` 以外で失敗 | 元の `process-info` の `CLIExecutionError` を再送出（現状どおり） | `interactive_terminal` | なし | 書かない | 現状どおり | 現状どおり |
| shell に戻る（`confirmed_shell_only` × 3） | 変更なし | 変更なし | 変更なし | 変更なし | 変更なし | 変更なし |

新しい cause `agent_pane_interrupted` の扱い:

| 集合・表 | 扱い |
|---|---|
| `FailureCause` / `FAILURE_CAUSES`（`recovery/models.py`） | 追加 |
| `INCIDENT_EXEMPT_CAUSES` / `INCIDENT_SUPPRESSION_REASONS`（同） | 追加 |
| `REFUSING_CAUSES`（`recovery/gates.py`） | **追加しない** |
| `_COMMENT_ONLY_CAUSES`（`recovery/handler.py`） | 追加（decision は `comment_only`、`recoverable=False`） |
| `_CAUSE_DESCRIPTIONS`（`recovery/report.py`） | 追加 |
| 分類（`recovery/classify.py` `_classify_dispatch`） | 型名 `AgentPaneInterruptedError` → `cause=agent_pane_interrupted, synthetic=True, source="external", recoverability_hint="no"` |

抑止理由の固定文（`INCIDENT_SUPPRESSION_REASONS`）:

```text
agent pane disappeared after the agent was interrupted (e.g. Codex "Conversation interrupted" then "Shutting down..."); excluded from incident recording
```

例外の文言:

- 中断: `Herdr agent pane disappeared after the agent was interrupted, before writing verdict.yaml`
  （recorder state が `incomplete` / `unknown` なら `_recorded_exit_detail` と同じく
  `; transcript may be incomplete (recorder state: ...)` を付ける）。transcript の文字列は載せない
- 中断でない: `Herdr agent pane disappeared before writing verdict.yaml (pane_not_found confirmed by pane get)`
  （recorder state の付記は中断と同じ）。transcript 由来の文字列（`_recorded_exit_detail` の transient pattern・
  sensitive marker・原因行の要約）は**載せない**。理由と、診断の出力先は方針 3 を参照

### 使用例

```python
# kaji_harness/interactive_terminal_herdr.py 待ちループ（疑似コード）
try:
    process_info = _get_herdr_process_info(herdr, pane_id)
except CLIExecutionError as error:
    if not _is_herdr_pane_not_found(error):
        raise                                   # pane_not_found 以外は現状どおり
    absent = _confirm_herdr_pane_absent(herdr, pane_id)
    if absent is None:
        raise                                   # pane get が確認不能: 推測で分類しない
    if not absent:                              # pane get で pane が存在した
        shell_only_observations = 0
        time.sleep(_VERDICT_POLL_INTERVAL_SECONDS)
        continue
    if verdict_path.is_file():                  # 消失確認の間に verdict が公開された（方針 2.5）
        return _verdict_result_without_close(...)
    _raise_agent_pane_vanished(...)            # 後処理して例外を送出（戻らない）
```

```python
# kaji_harness/interactive_terminal_common.py（純関数）
transcript_ends_with_agent_interrupt(text: str) -> bool
```

## 制約・前提条件

- shell に戻る経路（`confirmed_shell_only` × 3）の挙動と既存テストは変えない（完了条件）
- 消失の判定は、`process-info` の 1 回の失敗だけで決めず、`pane get` の `pane_not_found` で確かめる
- 分類は run.log の構造化 `failure_event.exception_type`（型名文字列）で行い、エラー文の文字列一致に
  依存しない（`docs/cli-guides/failure-recovery.ja.md` § incident 記録の対象外 の既存原則）。型名
  `AgentPaneInterruptedError` は artifact 互換の契約面になる（`HerdrSessionRequiredError` と同じ）
- 既存 cause の値と意味は変えない（Issue「重要判断」互換性）
- 中断の検出は Codex の終了表示に依存する。Claude / Antigravity の中断表示は対象外（Issue の期待する動き
  3 が Codex の形だけを示すため）。それらの消失は「中断でない消失」= `dispatch_failure` になる
- TUI の描画最適化で文字が欠けた transcript では中断を検出できないことがある。この場合は
  `dispatch_failure` 側に倒れる（起票される）。抑止の取りこぼしは安全側の失敗とする
- テストは Herdr CLI を呼ばず、既存テストと同じく `kaji_harness.interactive_terminal_herdr` の関数を
  patch する

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/errors.py` | `AgentPaneInterruptedError(CLIExecutionError)` を追加 |
| `kaji_harness/interactive_terminal_common.py` | 中断で終わる transcript の判定（純関数 + ファイル読込の薄いラッパ） |
| `kaji_harness/interactive_terminal_herdr.py` | 待ちループの `CLIExecutionError` 捕捉、`pane_not_found` 判定、`pane get` による消失確認、消失時の後処理 helper |
| `kaji_harness/recovery/models.py` | cause 追加（`FailureCause` / `FAILURE_CAUSES` / `INCIDENT_EXEMPT_CAUSES` / `INCIDENT_SUPPRESSION_REASONS`）。`INCIDENT_EXEMPT_CAUSES` のコメント「要素追加は別 Issue で判断する」に本 Issue を追記 |
| `kaji_harness/recovery/classify.py` | `_classify_dispatch` に型名の分岐を追加 |
| `kaji_harness/recovery/handler.py` | `_COMMENT_ONLY_CAUSES` に追加、`_record_incident` の除外理由コメントに追記 |
| `kaji_harness/recovery/report.py` | `_CAUSE_DESCRIPTIONS` に追加 |
| tests / docs | 下記「テスト戦略」「影響ドキュメント」 |

## 方針

### 1. 中断で終わる transcript の判定（`interactive_terminal_common.py`）

`transcript_ends_with_agent_interrupt(text: str) -> bool`（純関数）と、`terminal_log` を読んで同関数に
渡すラッパ `terminal_log_ends_with_agent_interrupt(terminal_log: Path) -> bool` を置く。

**ラッパの前提（recorder の完了状態）**: `interactive_terminal_recorder.read_recorder_state(terminal_log)` が
`complete` のときだけ純関数を呼ぶ。`recording` / `incomplete` / `unknown`、ファイルが無い・読めない場合は
`False`（中断と判定しない = `dispatch_failure` 側）。recorder は子プロセスの relay を終えた後にだけ
`complete` を書く（`interactive_terminal_recorder.py` の `state.mark_complete()`）ので、`complete` 以外では
transcript の末尾が確定せず、「末尾が中断で終わる」と言えないため。実障害 run `261115171806` は
`terminal.log.state` = `complete`（調査報告の引用 2）。

**純関数の判定**（ANSI/制御文字を既存の `_strip_ansi` で除いた全文 `clean` に対して）:

1. 中断マーカー `■ Conversation interrupted` の **最後の** 出現位置 `I` を探す。無ければ `False`
2. `I` より後で、終了表示 `Shutting down...` の最後の出現位置 `S` を探す。無ければ `False`
3. **中断と終了の間が許可した表示だけであること（許可リスト）**: 区間 `seg = clean[I + len(マーカー) : S]` を
   行に分け、次のどちらかに当たらない空でない行が 1 行でもあれば `False`
   - **中断表示の続き**: マーカーと同じ行の残りと、そこから最初の空行までに続く行（中断表示の折り返し。
     `- tell the model what to do differently. Something went wrong? Hit `/` → `feedback` to report the issue.` /
     `- use /feedback if something went wrong`）
   - **入力欄の再描画**: 先頭の空白を除くと `›` で始まる行（`› Ask Codex to do anything <model> · <cwd> · ... · Full Access ·…  ›`）
4. **区間に障害の形跡が無いこと（拒否リスト。走査対象は `seg` だけ）**: 次のどれかに当たれば `False`
   - `seg` の行に Codex のターン項目の記号 `•`（U+2022。agent のメッセージ・`• Ran ...`・`• Working (...)`）、
     エラー項目の `■`、警告項目の `⚠`（#296 の capacity 表示）がある = 別のターンや障害表示
   - `seg` の行が既存の原因行の正規表現 `_ERROR_LINE_RE`（`interactive_terminal_common.py`。
     `error:` / `fatal:` / `<Name>Error:` 等。`_transcript_cause_summary` が原因行の抽出に使うもの）に一致する
     （例: `error: connection reset by peer`）
   - `seg` に transient provider pattern（`find_transient_pattern`）または高確信の sensitive marker
     （`find_high_confidence_sensitive_pattern`）がある
   - 走査を `seg` に限り、`S` 以降は含めない。`S` 以降は手順 5 の終了案内の構文だけを許すので、そこに障害文言は
     入りえない。逆に `S` 以降を走査すると、`Token usage: total=401` / `total=403` の数値や session ID が
     sensitive marker の `\b401\b` / `\b403\b` に当たり、正常な中断を誤って起票する
5. `S` の後ろの文字列が、空白と次の終了案内だけで構成されていれば `True`、それ以外は `False`。
   各案内は**行（または次の案内の直前）まで構文全体が一致すること**を要求し、任意の文字列を許す部分を持たない
   - 使用量: `Token usage:` の後に `<key>=<数値>` の項目が 1 個以上（区切りは空白）。`<key>` は英小文字と `_`、
     `<数値>` は数字と桁区切りの `,`。各項目の後ろに任意で `(+ <数値> cached)` / `(reasoning <数値>)` の
     括弧書きを 1 個まで許す（Codex の使用量表示 `total=… input=… (+ … cached) output=… (reasoning …)` の形）。
     これ以外の文字（`⚠`・英単語・記号など）が同じ行に続けば一致しない
   - 再開案内: `To continue this session, run` の後に任意の `:`、続けて `codex resume <session-id>`
     （session ID は英数字と `-`）
   - 実装は「空白 → 使用量（任意）→ 空白 → 再開案内（任意）→ 空白」を 1 つの正規表現で `fullmatch` する。
     使用量と再開案内が同じ行に並ぶ形（run `260822045554` の `Shutting down... To continue ...`）も
     この構文で一致する
   - `S` 以降を障害語の走査に掛けない（手順 4）のは、この構文が数値・固定語・session ID 以外を許さないため。
     `Token usage: total=400 input=300 output=100` の直後に ANSI CSI と `⚠ Selected model is at capacity` が
     続き、`_strip_ansi` で同じ行に結合した形は、`⚠ ...` の部分が使用量の構文に合わず `False` になる

3 は「中断表示と入力欄の再描画しか無い」ことを許可リストで要求する。中断の後に会話を続けた・別の障害が出た
場合は、そのどちらにも当たらない行（agent の出力、`error: connection reset by peer` のような記号の無い
エラー行、capacity 表示）が区間に入るので `False` になる。4 は、許可した 2 種類の行の中に障害文言が紛れる
場合（中断表示の直後に空行なしでエラー行が続く等）への二重の防御である。run `260822045554` の実例では
区間は中断表示の折り返し 2 行・空行・入力欄 1 行（区切りは U+00B7 の `·`）で、3・4 を通る。実障害 run
`261115171806` の引用 3 も、中断表示 1 行の直後が `› Shutting down...`（入力欄）で、3・4 を通る。
未知の描画（TUI の最適化で行が結合・欠落した形）は許可リストに当たらず「中断でない」= 起票側に倒れる。

マーカーは `■` 付きで照合する。agent が Issue 本文やログを読むと `Conversation interrupted` の語が
transcript の途中に出る（本 Issue の review-ready run `261128140031` attempt-001 では 11 回出現し、
末尾は verdict 公開の出力）。末尾に固定し、`■` 付きのマーカーと終了表示の順序を要求することで、
引用による誤検出を避ける。どの条件も外れたら「中断でない」になり起票される（安全側）。

### 2. 待ちループの消失確認（`interactive_terminal_herdr.py`）

- `_is_herdr_pane_not_found(error: CLIExecutionError) -> bool`: `error.stderr` を JSON として読み、
  `error.code == "pane_not_found"` なら `True`。JSON でない・形が違うなら `False`
  （応答形は「再現手順」で確かめたもの）
- `_confirm_herdr_pane_absent(herdr, pane_id) -> bool | None`: `_get_herdr_pane` を呼び、
  成功したら `False`（pane がある）、`pane_not_found` の `CLIExecutionError` なら `True`、
  それ以外の失敗（`pane_not_found` 以外の `CLIExecutionError` / `OSError`）なら `None`（確認不能）
- ループでの扱い:
  - `process-info` が `pane_not_found` 以外で失敗 → 元の例外を再送出（現状どおり）
  - `pane_not_found` かつ確認結果 `True` → verdict の再確認（方針 2.5）→ 無ければ消失の後処理へ
  - `pane_not_found` かつ確認結果 `False` → 消失として扱わず、`shell_only_observations` を 0 に戻して
    次の poll へ（deadline 到達で既存の timeout 経路に入る）
  - `pane_not_found` かつ確認結果 `None` → 元の `process-info` の例外を再送出（判定できないものを
    推測で分類しない。現状と同じ結果）

### 2.5. 消失確定前の verdict 再確認

現行ループは各 poll の先頭で一度だけ `verdict_path.is_file()` を見てから `process-info` を呼ぶ。agent が
その間に verdict を公開して終了し、pane が消えることがある（verdict 公開 → agent 終了 → shell exit）。
消失を `pane get` で確かめた **後** に、もう一度 `verdict_path.is_file()` を確かめる（deadline 到達の
有無によらない）。

- ある → 失敗にしない。ループ先頭の verdict 経路と同じ session の決め方（`session_id or launch_session_id`、
  codex なら `_extract_codex_session_id`）で `CLIResult` を返す。pane は消失を確認済みなので
  `_finish_verdict_pane`（close・session token の再報告・未追跡 holder の記録）は呼ばない。
  `pane-metadata.json` は verdict 経路と同じ項目で、`close_error=None`・`session_marker=None`・
  `untracked=None` として書く（存在しない pane を未追跡 holder として登録しないため）
- 無い → 方針 3 の消失の後処理へ

verdict 経路の session 決定と metadata 書き込みは、ループ先頭の経路と共通の helper に切り出してよい
（close 系の処理を呼ぶかどうかだけが違う）。ループ先頭の経路の挙動は変えない。

### 3. 消失時の後処理

shell に戻る経路の後処理のうち、pane が無いと意味を持たないものを除いて同じ順で行う。新しい
helper（例: `_raise_agent_pane_vanished`）にまとめ、shell に戻る経路のインラインのコードには触れない。

1. `resolved = _resolve_abnormal_exit_session(step.agent, ..., pane_alive=False)`
2. pane close は行わない（消失を確認済み。`close_error` は `None`）。未追跡 holder の記録
   （`_track_abnormal_exit_holder`）も行わない（holder の pane が無い）
3. `_write_herdr_metadata(..., process_info=<直前に取れた process_info または None>, terminal_log=terminal_log, include_diagnostic=True, layout=launch)`
4. 中断判定が `True` → `AgentPaneInterruptedError(step.id, 1, <中断の文言>, session_resolution=resolved)`
5. 中断判定が `False` → `CLIExecutionError(step.id, 1, <中断でない文言>, session_resolution=resolved)`
   （`summary` は渡さない。`stderr[:200]` で文言全体がメッセージに入る長さにする）

**例外文言に transcript を載せない理由（中断・中断でないの両方）**: 例外のメッセージは
`result.json.error` / `workflow_end.error` に写り、再開判定の入力になる。

- `classify.py` `_classify_dispatch` は `CLIExecutionError` の `attempt_error` に transient pattern
  （`at capacity` 等）があると `recoverability_hint="candidate"`（自動再開の候補）にする
- `gates.py` の retry / series resume は `snapshot.failure_error_text` が `SENSITIVE_FAILURE_PATTERNS`
  （`\btoken\b`、`invalid token` 等）に当たると `sensitive_failure_pattern` で拒否する

現行の消失（修正前）の文言は Herdr の JSON（`pane_not_found`）なので、どちらにも当たらず
`dispatch_failure` / `recoverability_hint="no"` / sensitive gate 非該当になる。`_recorded_exit_detail` の
診断文を載せると、transcript 次第でこれが変わる（capacity の形跡で `candidate` に、認証エラーの形跡で
sensitive gate に）。中断の場合も `Token usage:` が sensitive gate に当たり、人間決定（手動再開を cause で
拒否しない）を cause 以外のゲートで崩しうる。そこで両方とも固定文 + recorder state の付記だけにし、
**再開判定の入力（例外文言）は修正前の消失と同じ判定結果を保つ**。

transcript の診断は `pane-metadata.json` の `terminal_diagnostic`（`kind` / `matched_pattern` /
`clean_excerpt` / `clean_tail`）に残す（`include_diagnostic=True`）。`pane-metadata.json` は classifier と
再開ゲートの入力ではない（`TerminalDiagnostic` の docstring と `_terminal_exit_detail` の docstring が
「classification / sensitive gate の入力には使わない」と定める）。shell に戻る経路は従来どおり
`_recorded_exit_detail` を使い、その判定は変えない（完了条件 8）。

### 4. 例外型と分類

- `AgentPaneInterruptedError(CLIExecutionError)` を `errors.py` に置く。`CLIExecutionError` のサブクラスに
  するので、runner の dispatch `except` タプル、`result.json` の `session_id` への写し、終了コードの
  扱いはそのまま保たれる（`HerdrSessionRequiredError` が `CLINotFoundError` のサブクラスである前例と同じ）
- `classify.py` に `_AGENT_PANE_INTERRUPTED_EXCEPTIONS = frozenset({"AgentPaneInterruptedError"})` を置き、
  `_classify_dispatch` の `_DISPATCH_EXCEPTIONS` 判定より前で `agent_pane_interrupted` を返す
  （`_DISPATCH_EXCEPTIONS` に入っていない型名なので、前に置かないと `unknown_external_error` になる）
- `recoverability_hint="no"` なので handler は自動再開しない。`_COMMENT_ONLY_CAUSES` に入れ、decision は
  `comment_only`（Issue #403 の `user_interrupted` と同じ理由: `not_resumable` は「副作用 skill のため手動
  resume も封じる」の意味で使う語であり、手動再開を受け付ける cause に付けると誤読される）
- `REFUSING_CAUSES` には入れない。retry / series resume の他のゲート（worktree・branch・生存中の run・
  sensitive pattern 等）は従来どおり働く

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 中断後の pane 消失 run の手動再開 | 拒否しない。起票だけ止める。自動再開の候補にはしない | 人間決定: Issue 本文「重要判断」1 つ目（保守者の決定 2026-11-28、選択肢 B） | `REFUSING_CAUSES` に入れない、`recoverability_hint="no"`、decision は `comment_only` |
| `recovery.json` の cause | 新設する。`user_interrupted` を流用しない。`INCIDENT_EXEMPT_CAUSES` に加え、`REFUSING_CAUSES` に加えない。既存値の意味は変えない | 人間決定: Issue 本文「重要判断」2 つ目（同上） | 名前を `agent_pane_interrupted`、抑止理由の固定文を「インターフェース」の文言に決めた（下の行） |
| cause の名前と抑止理由の文言 | `agent_pane_interrupted`。文言は「インターフェース」節のとおり | AI の仮定。Issue が「設計で決める可逆な判断」と委任。既存値（`user_interrupted` は kaji の pane の Ctrl-C）と区別でき、人の操作なしの中断も含む中立な語にした。検査先: review-design | 全 cause 集合・表への反映先を「インターフェース」の表で列挙 |
| 分類の信号 | `CLIExecutionError` のサブクラス `AgentPaneInterruptedError` を送出し、型名で分類する | AI の仮定。根拠: classifier の入力は `failure_event.exception_type` の型名だけで、`HerdrSessionRequiredError` → `user_precondition_error` の前例がある。文字列一致に依存しない既存原則（failure-recovery.ja.md）。検査先: review-design / review-code | 型名を artifact 契約面として docs に記載 |
| 消失確認でのエラー処理 | `pane get` が `pane_not_found` なら消失、成功なら継続、それ以外の失敗なら元の例外を再送出 | AI の仮定。根拠: Issue「期待する動き」2（`pane get` で確かめる）と完了条件 3。判定不能を推測で分類しない最小侵襲。検査先: review-design | 判定は JSON の `error.code`。応答形は Herdr 0.9.5 で確認 |
| 中断の判定規則 | recorder state が `complete` のときだけ、末尾固定: `■ Conversation interrupted` の最後の出現 → `Shutting down...` の間は中断表示の続きと入力欄（`›`）の行だけ（許可リスト）で、その区間に `•` / `■` / `⚠`・原因行（`_ERROR_LINE_RE`）・transient / sensitive pattern が無い → 構文全体が一致する終了案内（`Token usage:` の数値項目 / `codex resume`）と空白だけ。障害語の走査は `Shutting down...` より前の区間に限る | 人間決定の詳細化: Issue「期待する動き」3 と完了条件 4・5。末尾固定・`■` の要求・区間の制約・`complete` の要求は AI の仮定（根拠: run `261128140031` で語が途中に 11 回出現、#296 の capacity + 終了表示同居の fixture、記号の無いエラー行と `total=401` の誤検出（verify-design 指摘 1・退行 1）、recorder の `mark_complete` の位置）。検査先: review-design / review-code | 外れたら中断でない（起票）。Codex 以外は対象外 |
| 例外文言に transcript を載せない（中断・中断でないの両方） | 固定文 + recorder state のみ。診断は `pane-metadata.json` | AI の仮定。根拠: 例外文言が classifier の transient 判定と再開ゲートの sensitive 判定の入力になり、載せると修正前の消失と再開判定が変わる（review-design 指摘 3 の確認結果）。検査先: review-code | 再開判定は修正前の消失と同じ（`dispatch_failure` / `no` / sensitive 非該当）を保つ |
| 消失確定前の verdict 再確認 | 消失を確かめた後に `verdict.yaml` を再確認し、あれば正常終了 | AI の仮定。根拠: verdict 公開 → agent 終了 → pane 消失が poll の間に起きうる。公開済み verdict を失敗にしない。検査先: review-code | close 系は呼ばず、metadata は close なしで書く |
| 消失時の pane close / 未追跡 holder 記録 | 行わない | AI の仮定。根拠: 消失を `pane get` で確認済みで、閉じる対象も holder も無い。検査先: review-code | `close_error=None`、`untracked=None` で metadata を書く |
| 中断でない消失の分類 | `dispatch_failure` のまま（incident 記録の対象） | 人間決定: 完了条件 7 | 例外の step ID・session 解決・metadata は中断時と同じく付ける |

one-way door の未決は無い。公開 CLI の引数・終了コード・出力は変えず、cause の値は追加だけ
（Issue の互換性方針）。

## テスト戦略

### 変更タイプ

- 実行時コード変更

### Red 証跡

bug.md の escape clause を使う。Issue 本文「再現 A」と kamo2#2292 の調査報告（run `261115171806` の
`run.log`・attempt dir・`recovery.json`）が OB を直接示す実障害ログであり、下の恒久回帰テストはその OB に
対応する EB（実 step ID・session 解決・metadata・起票抑止）を検証する。加えて、待ちループの回帰テストは
修正前のコードでは `CLIExecutionError("interactive_terminal", ...)` がそのまま上がり Red になる。

### Small テスト

- **中断判定（純関数）**: `transcript_ends_with_agent_interrupt`
  - 正: 実障害 run `261115171806` の形（ANSI 制御文字を含む。`■ Conversation interrupted - use /feedback ...`
    → `› Shutting down...` → `Token usage: total=25,773 ...` → `To continue this session, run: codex resume <id>`）。
    引用 3（一次情報）から組み立てた fixture を固定する
  - 正: 別の実 run の形（`.kaji-artifacts/404/runs/260822045554/.../terminal.log` の末尾:
    `■ Conversation interrupted - tell the model what to do differently ...` → 入力欄の再描画 →
    `› Shutting down... To continue this session, run codex resume <id>`。`:` 無し・同一行）
  - 負: `Conversation interrupted` が途中に何度も出るが、末尾は別の出力で終わる（run `261128140031` の形）
  - 負: `■ Conversation interrupted` の後に `Shutting down...` が無い / `Shutting down...` の後に終了案内
    以外の出力が続く / 空文字・中断マーカー無し
  - 負（過去の中断と別の終了）: 中断 → `• <agent のメッセージ>`（新しいターン）→ `Shutting down...` →
    `Token usage:` で終わる
  - 負（過去の中断の後の障害）: 中断 → `tests/test_interactive_terminal_common.py` の
    `_ansi_noisy_capacity_line()`（#296 の実障害由来。`⚠ ... at capacity ... › Shutting down... Token usage: ...` を
    1 文字ずつ truecolor ANSI で包んだ 1 行）で終わる。`⚠` と transient pattern の両方で `False`
  - 負: 中断と終了の間に `■` の別のエラー項目が入る
  - 負（記号の無い別の障害）: 中断 → 空行 → `error: connection reset by peer` → `› Shutting down...` →
    正常な終了案内。許可リスト（手順 3）で `False`。中断表示の直後に空行なしで同じエラー行が続く形も
    `_ERROR_LINE_RE`（手順 4）で `False`
  - 正（終了案内の数値）: 実障害 run の正例の `Token usage: total=...` を `total=401` / `total=403` にし、
    session ID にも `401` を含めても `True`（sensitive marker の走査が `S` 以降に及ばないこと）
  - 負（使用量と同じ行の障害）: 正例の `Token usage: total=400 input=300 output=100` の直後に ANSI CSI
    （例: `\x1b[0m\x1b[33m`）を挟んで `⚠ Selected model is at capacity. Please try a different model.` を同じ行に
    置く → `_strip_ansi` 後に同じ行へ結合し、使用量の構文に合わないので `False`
  - 負（使用量の後の未知の語）: `Token usage: total=400 output=100 error: stream closed` → `False`
  - 正（括弧書き）: `Token usage: total=1,200 input=1,000 (+ 800 cached) output=200 (reasoning 50)` → `True`
- **ラッパ（recorder state）**: 正の transcript でも state が `recording` / `incomplete ENOSPC` / state ファイル無し
  なら `False`、`complete` なら `True`（`tmp_path` に `terminal.log` と `terminal.log.state` を置くので Medium）
- **例外文言と再開判定**: 中断でない消失の例外文言を `classify_failure` と retry plan のゲートに通したとき、
  transcript に capacity 表示があっても `recoverability_hint="no"`、`invalid token` があっても
  `sensitive_failure_pattern` に当たらない（修正前の Herdr JSON の文言と同じ判定）。中断の例外文言も
  sensitive gate に当たらない
- **分類**: `classify_failure` が `failure_event(kind=dispatch_exception, exception_type="AgentPaneInterruptedError")`
  を `agent_pane_interrupted`（`synthetic=True` / `source="external"` / `recoverability_hint="no"`）にする。
  `CLIExecutionError` は従来どおり `dispatch_failure`
- **models の不変条件**: `tests/test_recovery_models.py` の `FAILURE_CAUSES` / `INCIDENT_EXEMPT_CAUSES` の
  集合一致テストを更新し、`INCIDENT_SUPPRESSION_REASONS` に文言があることを確かめる
- **ゲート**: `agent_pane_interrupted` が `REFUSING_CAUSES` に含まれず、retry plan の `_failure_gates` が
  cause のゲートを付けない（完了条件 6）
- **`_is_herdr_pane_not_found`**: 実際の `process-info` / `pane get` の応答 JSON で `True`、他の code・
  非 JSON で `False`

### Medium テスト

`tests/test_interactive_terminal_herdr.py` の
`test_shell_return_before_verdict_fails_early_and_closes_owned_pane` と同じく Herdr の関数を patch し、
`tmp_path` に `terminal.log` を置いて `execute_interactive_terminal_herdr` を呼ぶ。

- 消失 + 中断: `_get_herdr_process_info` が `pane_not_found` の `CLIExecutionError`、`_get_herdr_pane` も
  `pane_not_found` → `AgentPaneInterruptedError` が上がり、`step_id == step.id`、
  `session_resolution` が `_resolve_abnormal_exit_session(..., pane_alive=False)` の結果、
  `pane-metadata.json` に `terminal_diagnostic` と transcript 情報がある、`_close_owned_herdr_pane` を
  呼ばない（完了条件 1・2）
- 消失 + 中断でない: 同じ応答で `terminal.log` が中断で終わらない → 型がちょうど `CLIExecutionError`
  （サブクラスでない）、`step_id == step.id`、metadata あり（完了条件 1・2・7 の runner 側）
- 一時的な `pane_not_found`: `process-info` が 1 回 `pane_not_found`、`pane get` は pane を返す、次の poll で
  verdict が現れる → 正常に `CLIResult` を返し、metadata の後処理に入らない（完了条件 3）
- `pane get` が確認不能（`pane_not_found` 以外の失敗）→ 元の `process-info` の例外が再送出される
- verdict 公開との競合: ループ先頭の verdict 確認では無く、`process-info` の `pane_not_found` を返す patch の
  side effect で `verdict.yaml` を書き、`pane get` も `pane_not_found` → 例外にならず `CLIResult` が返る。
  `_close_owned_herdr_pane` / `_report_session_token_if_owned` / 未追跡 holder 記録を呼ばず、
  `pane-metadata.json` に `close_error` が無い
- 中断でない消失 + capacity / 認証エラーの transcript: 例外文言に transcript 由来の文字列が無い。
  診断は `pane-metadata.json` の `terminal_diagnostic` に残る（capacity を含む transcript は `kind=provider_error` で
  `matched_pattern` あり。`error: invalid token` だけの transcript は既存の `extract_terminal_diagnostic` の挙動どおり
  `kind=no_pattern` で、`clean_tail` に残る）
- 既存の shell に戻る経路のテストは変更せずに通る（完了条件 8）
- **handler**: `tests/test_recovery_handler.py` の既存の起票抑止テスト（`user_interrupted` 等）と同じ形で、
  `failure_event(exception_type="AgentPaneInterruptedError")` の run が `incident_suppressed=True`・
  `decision=comment_only` になり、incident 記録（起票・`occurrences.jsonl` 追記）が行われない。
  `CLIExecutionError` の消失 run は従来どおり記録される（完了条件 4・7）
- **report**: triage コメントに `_CAUSE_DESCRIPTIONS["agent_pane_interrupted"]` が出る
- **実障害のログ形から起票抑止まで（結合）**: 例外型名を手で与えず、runner が生成した artifact を triage に
  通す。`tests/test_recovery_runner_events.py` の `_make_runner` / `_single_step_workflow` と同じ方式で
  `WorkflowRunner` を 1 step の Herdr interactive 設定で動かし、Herdr の関数（`_preflight_herdr` /
  `_launch_herdr_pane` / `_mark_herdr_pane` / `_get_herdr_process_info` / `_get_herdr_pane` 等）だけを patch する。
  `_run_herdr_pane_command` の side effect で attempt dir に実障害 run `261115171806` 相当の ANSI 付き
  `terminal.log` と `terminal.log.state` = `complete` を書く。`process-info` と `pane get` は Herdr 0.9.5 の
  実応答 JSON の `pane_not_found` を返す。run 終了後に、その run dir から `collect_snapshot` →
  `classify_failure` → `RecoveryHandler` の incident 記録経路（既存の handler テストと同じ offline provider）を
  通し、次を確かめる
  - `run.log` の `failure_event` が `kind=dispatch_exception` / `step_id=<実 step>` /
    `exception_type=AgentPaneInterruptedError`、`result.json` の `step_id` が実 step、`error` に
    `interactive_terminal` を含まない
  - cause が `agent_pane_interrupted`、`incident_suppressed=True`、`run.log` に `incident_suppressed`、
    `incidents/occurrences.jsonl` に追記が無い、decision が `comment_only`
  - 対照: 同じ構成で `terminal.log` を中断で終わらない形にすると cause が `dispatch_failure` になり、
    occurrence が記録される（完了条件 7 の結合側）

### Large テスト

追加しない。Large に固有の検証対象（実 Herdr 疎通）について、`docs/dev/testing-convention.md` の
4 条件に沿った理由:

1. **独自ロジックの有無**: 追加ロジック（消失確認・中断判定・分類）はすべて kaji 内部にあり、Herdr との
   契約（呼ぶ CLI の引数・応答形）は変えない。新しい Herdr 呼び出しは既存の `_get_herdr_pane`（`pane get`）だけ
2. **既存での捕捉**: Herdr の `pane_not_found` 応答形は本設計の作業中に Herdr 0.9.5 で確かめ（「再現手順」）、
   その形を Small / Medium の fixture に固定する。runner → triage → incident の結合は、本設計で追加する
   Medium の結合テスト（上記「実障害のログ形から起票抑止まで」）で実ログ形から検証する。既存の
   `tests/test_recovery_incident_large_local.py` が捕捉するのは stub `gh` との subprocess 疎通（incident の
   検索・起票の CLI 引数）だけで、本変更はその境界（provider 呼び出しの形）を変えない。起票抑止では
   provider が呼ばれないこと自体を Medium で確かめる
3. **追加しても情報が増えない**: 実 Herdr を使う恒久テストは agent の中断と shell の exit という人の操作を
   要し、CI で決定的に再現できない。patch した Medium テスト以上の回帰検出情報は得られない
4. **説明可能性**: 実機での確認は Issue の「ワークフロー完了後の確認項目」（close 後に再現 A を実行）として
   別に行い、本節でその理由を記録する

### 長時間 acceptance の配置

該当なし。受入は Herdr CLI を patch した pytest と `make check` だけで、nested workflow・外部 agent・
fresh 環境の反復を含まない。実 Herdr での確認は Issue 本文で「ワークフロー完了後の確認項目」に分離済み。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定はない（既存の cause 追加の枠組みの中） |
| docs/ARCHITECTURE.md | なし | アーキテクチャは変えない |
| docs/dev/incident-labels.md | あり | § 第1層が incident 記録しない cause の表に `agent_pane_interrupted` を追加 |
| docs/dev/workflow_guide.md | あり | § 第1層「記録の対象外」の cause 列挙に追加 |
| docs/cli-guides/failure-recovery.ja.md / .md | あり | § incident 記録の対象外 の表（判定入力: `failure_event.exception_type` の型名 `AgentPaneInterruptedError`）に追加。手動再開を拒否しないこと（安全ゲートの表に入らない）を明記 |
| docs/cli-guides/interactive-terminal-runner.ja.md / .md | あり | トラブルシュート表に `Herdr agent pane disappeared before writing verdict.yaml` / `... after the agent was interrupted ...` の 2 行を追加（agent の pane で shell を exit / pane を閉じた場合） |
| docs/cli-guides/github-mode.ja.md / .md | なし | series resume のゲートの記述は `user_interrupted` についてのもので、新 cause は拒否しないため追記不要 |
| docs/reference/ | なし | 規約の変更はない |
| AGENTS.md / CLAUDE.md | なし | 規約の変更はない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #579 本文 | https://github.com/apokamo/kaji/issues/579 | 「期待する動き」1〜3、「完了条件」、「重要判断」（手動再開を拒否しない・cause 新設・名前は設計で決める） |
| kamo2#2292 調査報告 | https://github.com/apokamo/kamo2/issues/2292#issuecomment-7132073466 | 引用 1（`workflow_end` の指紋）、引用 2（`pane-metadata.json` 無し・`terminal.log.state=complete`）、引用 3（`Conversation interrupted` → `Shutting down...` → `Token usage` → `codex resume`）、引用 5（shell の自己 exit `code: 130`、`pane.close` 無し）、⑤ 再現 A/B/C |
| kamo2#2292 最終提案 | https://github.com/apokamo/kamo2/issues/2292#issuecomment-7132172258 | 恒久対策 1〜3（`pane_not_found` を捕まえ後処理、`pane get` で確認、中断を `dispatch_failure` から分ける） |
| Herdr 0.9.5 の応答（実機確認） | 本設計書「再現手順」の出力 | `pane get` / `pane process-info` は存在しない pane で exit 1、stderr に `{"error":{"code":"pane_not_found",...}}` |
| 待ちループの現行実装 | `kaji_harness/interactive_terminal_herdr.py`（`execute_interactive_terminal_herdr` の verdict 待ち `while` と `except KeyboardInterrupt`） | `_get_herdr_process_info` の例外を捕まえない。shell に戻る経路の後処理（session 解決・close・holder 記録・metadata・`CLIExecutionError(step.id, ...)`） |
| Herdr CLI のエラー送出 | `kaji_harness/interactive_terminal_herdr.py` `_run_herdr` | 非 0 終了で `CLIExecutionError("interactive_terminal", returncode, stderr or stdout)` |
| 分類の入力と前例 | `kaji_harness/recovery/classify.py` `_classify_dispatch` / `_USER_PRECONDITION_EXCEPTIONS`、`kaji_harness/errors.py` `HerdrSessionRequiredError` | 型名文字列で cause を決める。サブクラス化で runner の except と exit code を保つ前例 |
| runner の失敗記録 | `kaji_harness/runner.py` `_record_dispatch_failure` | `failure_event.exception_type=type(exc).__name__`、`session_resolution` を `result.json` の `session_id` に写す、`step_id` は runner の `step.id` |
| cause 集合 | `kaji_harness/recovery/models.py` `FAILURE_CAUSES` / `INCIDENT_EXEMPT_CAUSES` / `INCIDENT_SUPPRESSION_REASONS`、`recovery/gates.py` `REFUSING_CAUSES`、`recovery/handler.py` `_COMMENT_ONLY_CAUSES`（Issue #403 のコメント） | 反映先と、`comment_only` を選ぶ理由 |
| retry ゲートの sensitive pattern | `kaji_harness/recovery/gates.py` `SENSITIVE_FAILURE_PATTERNS`（`\btoken\b` を含む） | 中断の例外文言に transcript を載せない理由 |
| recorder の完了状態 | `kaji_harness/interactive_terminal_recorder.py`（`_relay` の後の `state.mark_complete()`、`read_recorder_state`） | `complete` は子プロセスの relay 終了後にだけ書かれる。それ以外では transcript 末尾が確定しない |
| 過去の中断の後の障害の負例 | `tests/test_interactive_terminal_common.py` `_ansi_noisy_capacity_line`（#296 の実障害由来） | capacity・`Shutting down...`・`Token usage:` が ANSI で 1 行に同居する形 |
| 再開判定の入力 | `kaji_harness/recovery/classify.py` `_classify_dispatch`（`is_transient_error_text(snapshot.attempt_error)`）、`kaji_harness/recovery/gates.py` `_failure_gates`（`is_sensitive_failure_text(snapshot.failure_error_text)`）、`interactive_terminal_common.py` `TerminalDiagnostic` docstring | 例外文言は再開判定に入り、`pane-metadata.json` の診断は入らない |
| 中断表示の実例 | `.kaji-artifacts/404/runs/260822045554/steps/review-ready/attempt-001/terminal.log`（main checkout） | Codex の中断 → `Shutting down... To continue this session, run codex resume <id>` の別バージョンの形 |
| 誤検出の実例 | `.kaji-artifacts/579/runs/261128140031/steps/review-ready/attempt-001/terminal.log`（main checkout） | `Conversation interrupted` が transcript の途中に 11 回出現し、末尾は verdict 公開の出力 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ定義と、恒久テストを追加しない場合の 4 条件 |

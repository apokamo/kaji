# [設計] 保留していた event の triage を、停止が解決済みなら起動しない

Issue: #737

## 概要

`kaji watch` は、先の triage タブが開いている間に検知した event を保留し、タブが閉じた後に無条件で triage を起動する。
起動の直前に「停止が解決済みか」を判定し、解決済みなら起動せずに終端の状態 `skipped` にする。

## 背景・目的

### Observed Behavior（OB）

#721 で、復旧も close も終わった停止に対して triage が起動した（2026-12-25 JST。時系列は Issue #737 本文）。
`handoff` が 08:20、`recovered` が 09:42、close が 10:00 で、1 件目のタブが閉じた後の 10:49 に 2 件目の triage が起動した。

設計時に、`main`（`f65265cc`）の使い捨てのコピーでも再現した。保留中に次の状態へ変えてからタブを閉じ、`run_once()` を実行した。

| 保留中に起きたこと | 起動回数 | 期待 |
|---|---|---|
| 何も起きない（停止したまま） | 1 | 1 |
| 保留中の event に `handoff` を記録 | 1 | 0 |
| `handoff` の後に `recovered` を記録 | 1 | 0 |
| 新しい run が `COMPLETE`（Issue は open） | 1 | 0 |
| 新しい run が `COMPLETE` し、Issue を close | 1 | 0 |
| 同じ周に出た `pane_idle` と `log_stall` のうち後者を保留し、run が `COMPLETE`、Issue を close | 1 | 0 |
| 同じ組で、前者に `handoff` を記録（run・step は同じ） | 1 | 0 |

### Expected Behavior（EB）

起動の時点で対処が済んでいる event には、triage を起動しない。根拠は次の 2 つ。

- `docs/cli-guides/watch.md` § Events and triage: `handoff` の記録後は、Issue の進み具合が変わるまで triage タブを起動しない。
- #543 の設計書「抑止 2」: `handoff` を記録した Issue は、進み具合が変わるまで event の種類によらず起動しない。

停止したままの event は、これまでどおりタブが閉じた次の周に 1 回だけ起動する。

### 再現手順

1. `state:running` の Issue で run A を `ERROR` で終わらせ、`run_once()` を実行する。triage タブが開く。
2. タブを開いたまま run B も `ERROR` で終わらせ、`run_once()` を実行する。run B の event は `detected` のまま保留になる。
3. 上の表のどれかの状態に変える（例: run B の event に `handoff` を記録する）。
4. タブを閉じて `run_once()` を実行する。run B の event の triage が起動する（OB）。

## 原因

- **なぜ起きるか**: 抑止の判定が 2 か所に分かれ、保留した event は片方しか通らない。
  - `handoff`・run の状態・close を見るのは `detect_events()` だけで、対象は新しく作る event に限られる。
  - 保存済みの event は次の周から `_launch_triage()` に直接渡る。ここが見るのは `wait` の予定時刻、triage タブ、作り先の workspace だけである。
  - そのため、検知から起動までの間の変化を誰も見ない。検知と起動が同じ周なら差が出ないので、表に出にくかった。
- **いつからか**: `_launch_triage()` を加えた `714a6570`（2026-11-15、#543）から。
- **同じ原因の他の箇所**:
  - `wait` の予定時刻まで起動を遅らせた event と、起動に失敗して `detected` に戻った event も、同じ経路を通る。今回の判定で一緒に直る。
  - `_apply_labels()` と `_report_aborted()` は毎周の目標を見て取り消すので、該当しない。

## インターフェース

コマンド・引数・終了コードは変えない。

### 入力

変更なし。判定には、その周に集めた事実（`Facts`）、ledger（`records.jsonl`）、event ファイルの `progress` を使う。

### 出力

| 対象 | 変更前 | 変更後 |
|---|---|---|
| `launch_status` の値 | `detected` / `launching` / `launched` / `launch_failed` | `skipped`（起動を取りやめた。終端）を加える |
| `kaji watch events --json` の `schema_version` | 2 | 3 |
| `kaji watch events`（テキスト） | — | 既存の書式のまま `skipped` が出る |
| `status --json` / `recoveries --json` / 通知の payload | 1 / 1 / 2 | 変えない（`launch_status` を含まない） |
| `_watch/state.json` と event ファイルの `schema_version` | 1 | 変えない（内部形式。下の「制約」を参照） |

後方互換: `events --json` の利用側のうち、`schema_version == 2` を確かめるものは 3 も受け付ける必要がある。
`launch_status` で分岐するものは `skipped` を扱う必要がある。repo 内にそのような利用側はない。

### 使用例

```console
$ kaji watch events
721:aborted:261225051744  launched  /.../_watch/events/...json
721:aborted:261225071215  skipped  /.../_watch/events/...json
```

## 制約・前提条件

- 新しい失敗の検知・記録・報告（#543 の M5）は変えない。変えるのは起動だけである。
- 検知は純粋関数、副作用は `loop.py` という今の分担を保つ。
- 古い kaji は `skipped` を含む `state.json` を検証エラーにし、`*.broken-<時刻>` に退避して空から始める（`WatchStore.load_state()`）。
  版を戻すとこの影響が出る。#545 と #627 が `state.json` に項目を加えたときと同じ扱いで、内部形式の版は上げない。
- 動作中の監視は起動時のコードで動き続ける。修正は次に `kaji watch start` で起動した監視から効く。

## 変更範囲

| ファイル | 変更 |
|---|---|
| `kaji_harness/watch/models.py` | `LaunchStatus` に `skipped` |
| `kaji_harness/watch/detect.py` | 起動の可否を返す純粋関数を追加 |
| `kaji_harness/watch/loop.py` | ledger を 1 周に 1 回作り、検知と起動の両方に渡す。`_launch_triage()` で判定を使う |
| `kaji_harness/watch/service.py` | `EVENTS_SCHEMA_VERSION` を 3 に |
| `tests/`、`docs/cli-guides/watch.md`、`watch.ja.md`、`CHANGELOG.md` | 下の各節 |

## 方針

### 判定（純粋関数）

`detect.py` に、保留中の event 1 件について `launch` / `skip` / `hold` を返す関数を置く。
入力は event key、Issue の事実、ledger、event の進み具合である。上から順に見て、最初に決まった結果を返す。

| 順 | 条件（番号は Issue の変更方針） | 結果 |
|---|---|---|
| 1 | 同じ key の record がある（条件 1。outcome は問わない） | `skip` |
| 2 | Issue の事実がない | `hold` |
| 3 | Issue が open でない（条件 2） | `skip` |
| 4 | `latest_run` がない | `hold` |
| 5 | `latest_run.run_id` が event の run と違う（条件 3） | `skip` |
| 6 | `pane_idle` / `log_stall` で、`termination` が `ended` / `vanished`（条件 4） | `skip` |
| 7 | 同じく、`termination` が `running` 以外（`unknown` / null） | `hold` |
| 8 | 同じく、key の step・attempt が未開始の `None:None` ではないのに `last_step` が null | `hold` |
| 9 | 同じく、step か attempt が key と違う（条件 4） | `skip` |
| 10 | `handoff_progress()` が値を返し、event の進み具合を読めない | `hold` |
| 11 | `handoff_progress()` が event の進み具合と等しい（条件 5） | `skip` |
| 12 | どれでもない | `launch` |

間違えやすい点は次のとおり。

- **条件 1 に `Ledger.has()` を使わない**。`has()` は保存済みの event key でも真になるため、全 event が `skip` になる。
  record だけを見る `last_record()` を使う。
- **step と attempt は event key から得る**。`EventState` は両方を持たない。`wait` の失効判定（`_wait_applies()`）も key の要素で比べている。
  step ID は `:` を含んでも `kaji validate` を通るため、`_key_parts()` は前の 3 要素と後ろの attempt・episode・接尾辞を除いた残りを step とする
  （key の形式は変えない。PR #748 の指摘）。
- **行 8 が要る理由**: `run.log` を読めず process が生きている周は、`termination` が `running`、`last_step` が null になる。
  そのまま比べると「別の step に進んだ」と誤って `skip` になる。同じ run で、始まった step が消えることはない。
  step ID が文字列 `None` の場合もあるため、未開始かどうかは step・attempt の組で見分ける（review-code の Finding 1、修正 `42f1b510`）。
- **`read_errors` の有無だけでは `hold` にしない**。`read_errors` には pane の記録や `session-state.json` の破損も入る。
  判定に使わない破損が残っているだけで、起動が止まり続けてしまう。
- **`handoff_progress()` の判定は変えない**。`handoff` を記録した event の進み具合を読めないときは、検知側と同じく抑止なしになる。
  `handoff` の後に `recovered` があるときも、検知側と同じく抑止しない。
- **`records.jsonl` の壊れた行**は、今の読み方のまま警告して飛ばす。

GitHub の読み取りの失敗は `collect_facts()` の例外になり、その周全体を飛ばす。event は `detected` のまま残る（今の動作）。

### 起動処理への組み込み

`_launch_triage()` の中で、**triage タブの照合の後、作り先の workspace の解決の前**に判定する。

```text
for event in detected / launching:
    同じ Issue で起動を試みた・wait の予定時刻の前     → 次へ（今のまま）
    triage タブの照合                                  → 今のまま
        他の event のタブ                → 次へ（保留を続ける）
        自分のタブで claude が動作中      → launched
        自分のタブがシェルだけ            → 閉じて先へ進む
    判定  skip → launch_status = "skipped" を保存し、理由をログに出して次へ
          hold → 何も変えずに次へ
          launch → 今の起動処理
```

- 照合の後に置くのは、起動済みの triage を `skipped` と記録しないためと、自分のシェルだけのタブを残さないためである。
  そのタブが残ると、抑止 1 によって後の event が起動できなくなる。
- `skip` と `hold` では「同じ周に起動を試みた」と数えない。古い event を取りやめた周に、新しい run の event を起動できる。
- `skipped` は終端である。`has_pending` と `collect_facts()` の追加取得は `detected` / `launching` だけを見るので、条件を変えずに、
  watch は終了でき、毎周の Issue の取得も止まる。event key は残るので、同じ event を検知し直すこともない。
- 検知した周にそのまま起動する event は、検知と同じ事実と ledger で判定するので `launch` になる。

### 扱わないこと

- 先の triage タブが開いている間の判定。Issue の方針どおり起動の直前に判定するので、それまでは `detected` のままである。
- 1 周の中の競合。事実を集めてから起動するまでの数秒に復旧した場合は、これまでどおり 1 回起動しうる。
- 片方の `pane_idle` に `recovered` だけを記録し、同じ step が続いている場合の、保留中の `log_stall` の取りやめ。条件 1〜5 に含まれない。

### 試作での確認

使い捨てのコピーに上の判定を当て、19 件の一時テストを修正の前後で実行した（作業ツリーは変更していない）。

- 修正前は 16 件が失敗し、修正後は 19 件すべて成功した。条件 5、行 4・7・8・10 の `hold`、タブの照合との順序を含む。
- 既存の `tests/test_watch_*.py`（small / medium）は 308 件中 307 件が成功した。残る 1 件は
  `test_legacy_event_triage_claims_origin_once_and_retry_reads_it` で、`_launch_triage()` を直接呼ぶため引数の不足で失敗した。
  実装では、この 2 か所の呼び出しに Issue の事実と ledger を渡す。検証内容は変えない。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 終端の状態の追加 | `launch_status` に `skipped` を加える | 人の決定: Issue #737「重要判断」（保守者、2026-12-25） | `skipped` への遷移は判定が `skip` のときだけ |
| 公開 JSON の版 | `events --json` を 3 に上げる | Issue #737「重要判断」と、既存の規則（`run-status.md` § Schema compatibility） | 他の JSON と通知は `launch_status` を含まないので変えない |
| 解決済みの条件 | 条件 1〜5 | Issue #737「変更方針」 | 判定表の順序と、使う値を決めた |
| 判定できない周 | 終端にせず保留を続ける | Issue #737「変更方針」と完了条件 | 行 2・4・7・8・10 に具体化した |
| `handoff` を記録した event の進み具合を読めないとき | 抑止なしとして扱う | AI の仮定。根拠: Issue が条件 5 を「検知側と同じ `Ledger.handoff_progress()` の判定に合わせる」としている。確認: review-design | `handoff_progress()` を変えない |
| 判定の位置 | タブの照合の後 | AI の仮定。根拠: Issue の「起動の直前」と #543 のタブの照合手順。確認: review-design、review-code | 「起動処理への組み込み」のとおり |
| 内部形式の版 | `state.json` は 1 のまま | AI の仮定。根拠: `watch.md` が内部形式と定め、#545・#627 も版を上げずに項目を加えた。確認: review-design | 版を戻したときの影響を「制約」に記載した |

人が決めていない一方向の判断は見つからなかった。

## テスト戦略

### 変更タイプ

実行時コードの変更（不具合の修正）。

### Small テスト

対象は判定関数（`tests/test_watch_detect.py`）。

- 判定表の各行の結果。`aborted` では行 6〜9 を見ないことを含む。
- 保存済みの event key だけがあり record がないとき、`skip` にならない。
- `log_stall` の key の step が `None` で、`last_step` も null のとき、`skip` にも `hold` にもならない。
- step ID が `:` を含む `pane_idle` / `log_stall` の key でも、同じ step・attempt なら `launch` になる。接尾辞付きの key を含む。
- `handoff` の進み具合が違うとき、または後に `recovered` があるとき、条件 5 が成立しない。
- 判定に使わない `read_errors` だけがあるとき、`hold` にならない。

### Medium テスト

対象は `run_once()` の連続実行（`tests/test_watch_loop.py`。fake の provider / Herdr と実ファイル）。

- **再現テスト（修正前は失敗）**: OB の表で期待が 0 の 6 行。起動回数と `skipped` を確かめる。
- 停止したままの event は、タブを閉じた次の周に 1 回だけ起動し、その後の周では起動しない。
- 保留中に別の run が失敗したら、古い event は `skipped`、新しい event は同じ周に `launched` になる。
- 状態を読み取れない周（`latest_run` なし、`termination` が null、`last_step` が null、GitHub の取得の失敗）では `detected` のまま起動しない。
  次の周に読めたら、停止したままなら起動する。
- `skipped` の event だけが残り、対象の Issue が 0 件の周が 2 回続いたら、`run_once()` が終了を返す。
- 自分のシェルだけのタブは、閉じてから `skipped` にする。自分のタブで claude が動いていれば `launched` にする。
- `events()` の文書は `schema_version` が 3 で、`skipped` を返す。

既存のテストのうち `events` の版を 2 と確かめる箇所（`test_watch_cli.py`、`test_watch_recovery_service.py`）は 3 に直す。

### Large テスト

`large_local`（`tests/test_watch_cli_large_local.py`）で、`skipped` の event を持つ `state.json` を置き、実際の `kaji watch events` と
`kaji watch events --json` が `skipped` と版 3 を出すことを確かめる。既存の版の検証も 3 に直す。

実際の GitHub への通信と Herdr の操作は変えないので、`large_forge` のテストは加えない。`gh` と `herdr` の呼び出し方が
変わらず、新しい不具合を検出できないためである。

### 変更固有の検証

- `source .venv/bin/activate && make check`
- `make verify-docs`

### 長時間 acceptance の配置

なし。必要な検証は通常のテストと `make check` だけで、nested の `kaji run`、外部 agent の実行、環境を作り直す検証を含まない。
試作では、watch の small / medium 308 件が 3 秒で終わった。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選定がない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | なし | 開発の手順は変わらない |
| docs/reference/ | なし | 設定と規約は変わらない |
| docs/cli-guides/watch.md | あり | § Events and triage に取りやめの条件・判定できない周の扱い・`skipped` を書く。§ JSON の版と Schema history に v3 と移行方法を加える |
| docs/cli-guides/watch.ja.md | あり | 同じ内容。`events --json` を v2 とする記述も直す |
| CHANGELOG.md | あり | `[Unreleased]` の `BREAKING CHANGE` に、修正の内容、`events --json` の契約変更、影響の判定方法、移行方法を書く（ADR 008 に従い final-check で確定） |
| `.claude/skills/kaji-watch-triage/SKILL.md` | なし | `launch_status` を使わない |
| AGENTS.md | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | パス・URL | 根拠 |
|---|---|---|
| 起動処理 | `kaji_harness/watch/loop.py` の `_launch_triage()`・`run_once()`・`collect_facts()` | 起動側は `records.jsonl`・最新の run・Issue の状態を見ない。`has_pending` は `detected` / `launching` だけを数える |
| 検知と ledger | `kaji_harness/watch/detect.py` の `detect_events()`・`Ledger`・`_wait_applies()` | `handoff` の抑止は新しい候補だけに効く。`has()` は event key と record の両方を見る |
| 状態の保存 | `kaji_harness/watch/models.py`、`store.py` の `load_state()` | `LaunchStatus` は 4 値。検証できない `state.json` は退避して空から始める |
| run の事実 | `kaji_harness/runstate/facts.py` の `decide_termination()`・`collect_run_facts()` | `run.log` を読めず process が生きていれば `running` を返し、`last_step` は設定されない |
| 監視の仕様 | `docs/cli-guides/watch.md` § Events and triage、§ JSON | "No triage tab is launched while a `watch-triage-<issue>` tab is open, or after a `handoff` record until the Issue's progress changes." |
| JSON の版の規則 | `docs/cli-guides/run-status.md` § Schema compatibility | "kaji raises it when it ... adds or changes an enum value." |
| 監視の設計 | https://github.com/apokamo/kaji/issues/543 の設計書「検知（`detect.detect_events`。純粋関数）」 | 抑止 1・抑止 2、タブの照合手順、M5（新しい失敗の記録と報告を続ける） |
| 発生例と決定 | https://github.com/apokamo/kaji/issues/737 | OB の時系列、条件 1〜5、`skipped` の決定 |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時コードの変更では Small / Medium / Large の観点を定める |

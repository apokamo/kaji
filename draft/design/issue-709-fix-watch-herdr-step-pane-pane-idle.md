# [設計] 実行中の Herdr の step の pane を観測し、`pane_idle` を検知する

Issue: #709

## 概要

`kaji watch` は、実行中の Herdr の step の pane を観測できず、入力待ちで止まっても `pane_idle` を出さない。`kaji status` が実行中の pane を返し、`kaji watch` が正しい所有トークンで pane を照会するようにして、検知を働かせる。

## 背景・目的

### 観測された動作（OB）

2026-12-23 の smoke（kaji 0.32.0、Herdr 0.9.5）で観測した。ログの全文は Issue 本文の「観測された動作」にある。

| run | step の状態 | 観測結果 |
|---|---|---|
| `261223180231` / `dialog-claude` | 信頼ダイアログで停止 | 60 分間 `state.json` の `pane_idle` が `{}` のまま、step が 3600 秒で timeout |
| `261223192100` / `question` | 質問を出して `agent_status: done` | 7 分（2 周以上）たっても `pane_idle` は `{}`。`kaji status --json 578` は `"termination":"running","pane":null` |

### 期待される動作（EB）

根拠は Issue 本文の EB、`docs/cli-guides/watch.md`（180 秒ごと、`working` 以外が 2 周で `pane_idle`）、#543、#545。

1. step の実行中に、その step の pane が `working` 以外の周が `PANE_IDLE_POLLS`（2）回続くと `pane_idle` を出す
2. `working` の pane では出さない
3. 所有を確かめられない pane（別の run の pane など）を、自分の step の pane として扱わない

## 再現手順

1. 前提: `[watch]` を宣言した repo、Herdr の中、`agent_runner = "interactive_terminal"`、backend `herdr`
2. 入力待ちで止まる step（未信頼のディレクトリを `workdir` にした step、または質問を出して待つ step）を `/kaji-run-watched` で流す
3. 止まったまま 2 周（6 分）以上待つ
4. OB: `kaji status --json <issue>` の `latest_run.pane` が null、`_watch/state.json` の `pane_idle` が空、`kaji watch events` に `pane_idle` が出ない

Herdr なしの最小の再現も設計時に確かめた。実行中の run の artifact（`run.log`、生きている PID の `process.json`、runner の `_register_continue_owner` が書いた `continue-ledger.json`）を作り、`_get_herdr_pane` の応答だけを差し替えて、`collect_facts` と `detect_events` を 2 周回す。結果は次のとおり。

| pane の `agent_status` / 所有 | 現状（`f8e5541`） | 欠陥 1 だけを直した場合 | 本設計の試作 |
|---|---|---|---|
| `idle` / `done` / `blocked`、自分の pane | 出ない（`pane` が null） | 出る（`unknown` と見なした結果） | 出る |
| `working`、自分の pane | 出ない | **出る（誤検知）** | 出ない |
| `idle`、token が別の run | 出ない | **出る（誤検知）** | 出ない |

## 根本原因

どちらも `kaji watch` を入れた #543 の時点からある（`kaji status` の pane の項目は #540 の `9ec5b5c`、`collect_facts` の照会は `714a6570`）。

- **欠陥 1（pane が見えない）**: `_collect_pane`（`kaji_harness/runstate/facts.py:378`）は `pane-metadata.json` だけを読む。runner はこのファイルを、step の結果が決まった後の診断として書く（verdict・異常終了・timeout・中断）。#540 では失敗した step の pane を後から調べる用途だったので足りていた。#543 はこの `pane` を「実行中の pane」として使ったが、実行中はファイルがまだ無い。その結果 `detect.py:227` の `has_pane` が常に False になる
- **欠陥 2（所有を確認できない）**: `collect_facts`（`kaji_harness/watch/loop.py:220`）は `run_id` という名前の引数に、run ディレクトリの ID（`261223192100`）を渡す。照会先が比べるのは pane の token `kaji_run` で、runner が attempt ごとに作る UUID（`interactive_terminal_herdr.py:461`）である。同じ「run_id」という名前で別の値を指していたため、必ず不一致になる。UUID は `kaji status` の JSON にも出ていないので、watch には正しい値を得る手段がなかった
- **欠陥 2 が誤検知になる理由**: `read_pane_agent_status` は、照会の失敗・所有の不一致・Herdr 自身の `unknown` をすべて `unknown` にまとめる。`detect_events` は `unknown` を idle に数える
- **既存テストで見つからなかった理由**: watch のテストは `pane` 入りの status を手で組み立て、`agent_status` を固定値で返す fake を使っていた。runner が実際に書く artifact と token の形を通していなかった

### 同じ原因のほかの箇所

| 箇所 | 結果 |
|---|---|
| `commands/recover.py:192`、`series/runner.py:81` | 影響なし。`PaneRef.run_id`（`pane-metadata.json` の `kaji_run` = UUID）を渡している |
| `watch/service.py` の `send_continue` | 影響なし。`continue-ledger.json` の `owner` を使い、`owned_agent_status` で確認している（#661） |
| `runstate` の `run_id` と token を取り違える呼び出し | `watch/loop.py:220` だけ |

## インターフェース

### 入力

変更なし。`kaji status` / `kaji watch` の引数と設定は変えない。

### 出力

`kaji status --json` の `latest_run.pane` を次のように変える。`schema_version` は 1 のまま。

| 項目 | 変更前 | 変更後 |
|---|---|---|
| `backend` / `pane_id` / `origin_pane` | あり | 変更なし（名前・型・意味とも） |
| `kaji_run`（任意の項目として追加） | なし | str。pane の所有 token `kaji_run`（runner が attempt ごとに作る UUID）。`latest_run.run_id` とは別の値 |
| `pane` が null でない条件 | 最新 attempt に `pane-metadata.json` がある | 左に加え、`termination` が `running` で、runner が起動時に記録した pane の所有がある |

`kaji watch` の event ファイルは次のようになる。`schema_version` と項目の型は変わらない。

- `pane`: `kaji_run` が加わる。`pane_idle` / `log_stall` では、検知した周に所有を確認できたときだけ値を入れ、確認できなければ null にする（方針 4）
- `status_document`: 検知した時点の `kaji status` の記録なので、確認の結果にかかわらずそのまま写す

終了コード、`kaji status` の「ファイルを書かない・Herdr を呼ばない」という約束も変えない。

### 使用例

```bash
kaji status --json 578 | jq '.issues[0].latest_run | {termination, pane}'
```

```json
{
  "termination": "running",
  "pane": {
    "backend": "herdr",
    "pane_id": "w1:p16Z",
    "origin_pane": "w1:p16Q",
    "kaji_run": "29b4037f-d5d6-43a7-8ef4-bab17e84b17f"
  }
}
```

## 制約・前提条件

- 公開の契約: `pane` への任意の項目の追加だけを行う（保守者の決定）。`docs/cli-guides/run-status.md` の「Schema compatibility」は、任意の項目の追加では版を上げないと定める
- `pane` の null の意味は「最新 attempt の pane の記録が無い」のままである。実行中にも記録を見つけられるようになるだけで、既存の値の解釈は変わらない。実行中に pane が出ることは Issue の完了条件 1 が求めている
- `kaji status` は読み取り専用である。台帳の既存の `read_owner` は lock ファイルと attempt dir を作るので使えない
- `kaji watch` は kaji の内部ファイルを読まず、事実を `kaji status` と同じ経路だけから得る（`watch.md`）。台帳を読むのは `runstate` とし、watch には JSON の `kaji_run` で渡す
- 台帳への所有の記録は best effort である。書き込みに失敗した attempt は今と同じく `pane` が null になり、`pane_idle` の対象にならない（runner が警告を出す）
- 層の依存: `continue_ledger` は foundation、`runstate` は application なので、`runstate` からの import は許される（`tests/test_layer_imports.py`）

## 変更範囲

| ファイル | 変更 |
|---|---|
| `kaji_harness/continue_ledger.py` | lock を取らず何も作らない、読み取り専用の公開関数を追加 |
| `kaji_harness/runstate/facts.py` | 実行中だけ、台帳の `owner` から `PaneRef` を作る |
| `kaji_harness/runstate/schema.py` | `pane.kaji_run` を出力 |
| `kaji_harness/watch/loop.py` | `kaji_run` を渡し、所有を確認できたときだけ状態を返す照会に切り替え。確認できない pane を event の `pane` に入れない |
| `kaji_harness/watch/detect.py` | 所有を確認できない周は `pane_idle` を出さない |
| `kaji_harness/watch/herdr.py`、`kaji_harness/interactive_terminal_herdr.py` | 使われなくなる `agent_status` / `read_pane_agent_status` を削除 |
| `.claude/skills/kaji-watch-triage/SKILL.md` | pane を読む・入力する前の所有の確認と、`pane` が null のときの進め方 |
| `tests/`、docs、`CHANGELOG.md` | 「テスト戦略」「影響ドキュメント」のとおり |

runner（pane の起動・`pane-metadata.json` の書き込み）と recovery は変えない。

## 方針

### 1. 実行中の pane は台帳の `owner` から得る

runner は pane に token を付けた直後、agent を起動する前に、`continue-ledger.json` の `owner` に `pane_id` / `origin_pane` / `kaji_run` を書く（#661 の `_register_continue_owner`）。必要な 3 項目がそろい、実際の artifact でも起動時に書かれていた（`dialog-claude`: 台帳 18:02:32、`pane-metadata.json` 19:02:33）。

`_collect_pane` の決め方は次のとおり。

```text
pane-metadata.json がある          → 今と同じ（正しければ pane、壊れていれば pane_unreadable）
無い かつ termination が running 以外 → null（今と同じ）
無い かつ running:
    台帳が無い / owner が無い       → null（headless、exec step、pane の起動前）
    台帳が壊れている                → null + read_errors（blocking にも pane_unreadable にもしない）
    owner がある                    → PaneRef(owner)
```

- `running` に限るので、`kaji recover --retry-failed-step` と `run-series --resume` の再開の可否は変わらない。実行中の run は、もともと `run_alive` で拒否される。ただしゲートは拒否の後も残りをすべて評価するため、実行中の run では `_pane_gate` が Herdr を照会し、拒否理由に `agent_pane_alive` / `agent_pane_unverifiable` が加わることがある。終了した run の判定は変わらない
- `termination` は、`process.json` を書けなかった run では、`collect_issue_facts` が launch record を見て後から `running` に直す。この経路でも同じ決め方で pane を集める
- 台帳は `os.replace` で原子的に置き換わるので、lock なしで読んでも書きかけは見えない

検討した別案:

| 案 | 採らない理由 |
|---|---|
| 起動時に `pane-metadata.json` も書く | このファイルは結果の診断で、`_orphan_pane_id` と安全ゲートが存在を前提に判断する。早く書くと、強制終了した run の再開の可否まで変わる。原子的な書き込みでもないため、上書き中に読むと「壊れている」と誤認しうる。同じ情報が台帳に既にある |
| watch が台帳を直接読む | `watch.md` の「内部ファイルを読まない」に反し、`kaji status` の `pane` も null のまま残る（完了条件 1 を満たさない） |

### 2. watch は所有を確認できた pane だけを観測する

`collect_facts` は `pane` の `pane_id` / `origin_pane` / `kaji_run` を、#661 で入った `owned_agent_status` に渡す。3 項目のどれかが無ければ照会せず `None` とする。

| 観測結果 | `pane_status` | 数え方 |
|---|---|---|
| 所有を確認、`working` | `working` | 0 に戻す（episode の規則は今と同じ） |
| 所有を確認、`idle` / `done` / `blocked` | その値 | 1 増やす |
| 所有を確認、Herdr が `unknown` と返す | `unknown` | 1 増やす（`working` 以外。#543 の表のまま） |
| 照会の失敗、pane の消失、所有の不一致、`agent_status` の欠落 | `None` | 変えない |
| 同じ attempt の途中で台帳を読めず、`latest_run.pane` が null | 照会しない | 変えない（回数と episode を引き継ぐ。失うと、`working` への戻りで失効した `wait` が復活する） |

`None` は、`detect_events` の既存の引数の定義「観測できなければ `None`」に当たる。#543 の設計は所有を確認できない pane を `unknown` とし、idle に数えていた。これは本 Issue の EB 3 と両立しないので改める。

### 3. 所有を確認できない周は `pane_idle` を出さない

2 だけでは、回数が 2 に達した後に pane を確認できなくなった場合、残った回数で event が出うる（triage タブが閉じた直後、`:r<n>` の再確認、`wait` の後の `:w<n>`）。そこで `detect_events` は、その周の `agent_status` が `None` なら、新しい `pane_idle` を候補から外す。

- 回数と `wait` の記録は残るので、一時的な照会の失敗なら、次に確認できた周に出る
- `aborted` と `log_stall` の検知には影響しない

### 4. 所有を確認できない pane を triage の調査に使わない

`log_stall` は進み具合だけで検知するので、所有を確認できなくても出す。一方 `/kaji-watch-triage` は、`pane_idle` / `log_stall` の event の `pane.pane_id` の画面を読んで原因を判断する。実行中の `pane` が出るようになると、別の run の画面を読みうる。そこで 2 か所で防ぐ。

1. **event を作るとき（`build_event_file`）**: `pane_idle` / `log_stall` の `pane` は、その周の `pane_status` が `None` でないときだけ入れる。`None` なら null にする。`aborted` は今と同じ（triage は `aborted` の pane を読まない）
2. **triage が pane を使うとき（`SKILL.md`）**: 画面を読む前と入力する前に、`herdr pane get <pane.pane_id>` の `tokens` の `kaji_origin` / `kaji_run` が、event の `pane.origin_pane` / `pane.kaji_run` と一致することを確かめる

2 が要るのは、検知から triage の起動まで（起動の失敗のやり直しや、開いている triage タブの待ち）に時間が空き、その間に pane が変わりうるためである。1 だけでは古い確認の結果を使うことになる。

次のどれかなら、triage はその pane を読まず、入力もせず、判断の根拠にもしない。`pane` が null、`kaji_run` が無い（修正前の event）、照会の失敗、token の不一致。`status_document` や `kaji status` の `pane` で代用もしない。このときは attempt のログと `run.log` だけで原因を調べ、報告に「pane の所有を確認できなかった」と書く。`log_stall` で進んでいたと判断できなければ、保守者に引き継ぐ。

### 5. 使われなくなる照会を削除する

`HerdrClient.agent_status` と `read_pane_agent_status` の利用者は `collect_facts` だけである。失敗を `unknown` にまとめる動作が欠陥 2 の誤検知の原因なので、残さず削除する（ADR 008: 後方互換の層を残さない）。

### 範囲外

`kaji run` 自体が強制終了され、agent が pane に残った `vanished` の run は、`pane` が null のまま（今と同じ）で、`agent_pane_alive` のゲートも働かない。直すと再開の可否が変わり、本 Issue の範囲を超える。必要なら別の Issue で扱う。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化したこと |
|---|---|---|---|
| `kaji status --json` の公開の契約 | `pane` への任意の項目の追加だけ。`schema_version` は 1。既存の項目の意味・型、CLI の引数・終了コードは変えない | 保守者の決定（2026-12-24。Issue 本文「重要判断」1 番目） | 追加するのは `kaji_run` の 1 項目 |
| 実行中の pane の情報の出どころ | `continue-ledger.json` の `owner` を、`running` の間だけ読む | AI の仮定（分類 2。Issue 本文「重要判断」2 番目が、上の契約の範囲で設計に委ねている）。根拠は方針 1。確認する場所: review-design、review-code | `pane-metadata.json` を優先する決め方、読み取り専用の読み方、台帳が壊れたときの扱い |
| 欠陥 1・2 を同時に直す | 同じ Issue・同じ PR で直す | Issue 本文「重要判断」3 番目 | 片方だけでは誤検知することを試作で確認 |
| 所有を確認できない pane の扱い | idle に数えず、`pane_idle` も出さない | Issue 本文の EB 3 番目と完了条件 3 番目 | `None` として扱い、回数は変えない（AI の仮定。一時的な照会の失敗で検知が遅れすぎないため。確認する場所: review-design、review-code） |
| 確認できない pane の、`log_stall` の調査での扱い | 検知は続け、event の `pane` を null にし、triage も使う直前に確認する | Issue 本文の EB 3 番目と完了条件 3 番目。null にする方法と 2 か所で確認する構成は AI の仮定（event の `pane` は既に null を許す。確認する場所: verify-design、review-code） | 方針 4 の条件と、使えないときの進め方 |
| 所有を確認できた pane の `unknown` | これまでどおり idle に数える | 既存の契約（`watch.md` の「not `working` for 2 polls」、#543 の `pane_idle` の表） | なし |
| 追加する項目の名前 | `kaji_run` | AI の仮定。Herdr の token、`pane-metadata.json`、台帳と同じ名前にし、`run_id` との取り違えを防ぐ。確認する場所: review-design（リリース後は公開の契約になる） | 型は str |

未決の一方向の判断はない。Issue の本文とコメントを確かめ、残りはどれも後から直せる。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコードの変更。

### 再現テスト（修正前は Red）

runner と同じ関数で書いた artifact と、実際の token の形（run ディレクトリの ID とは別の UUID）を使い、`collect_facts` → `detect_events` を 2 周回す。Herdr は CLI の応答（`pane get`）だけを差し替える。`CliHerdrClient` は実物を通し、固定値を返す fake で取り違えを隠さない。

- 入力待ち（`idle` / `done` / `blocked`）で `pane_idle` が出る。現状のコードで FAIL することを、設計時の試作で確認済み
- `working` と、token が別の run の pane では出ない。現状でも出ないが、欠陥 1 だけを直した状態では FAIL する

### Small

- `detect_events`: `None` の周は回数が増えも戻りもしないこと。回数が 2 に達した後の `None` の周に、最初の event・`:r<n>`・`:w<n>` のどれも出ず、次に確認できた周に出ること。`None` の周でも `aborted` と `log_stall` は出ること
- 所有を確認できた `unknown` は、これまでどおり数えること
- `kaji-watch-triage/SKILL.md`: pane を読む・入力する前の所有の確認と、確認できないときに読まないという指示があること（`tests/test_watch_skills.py` の形）

### Medium

- `kaji status` の pane の決め方（方針 1 の表の各行）: `pane-metadata.json` があればそちらを使うこと、`vanished` / `ended` / `unknown` では台帳を使わないこと、headless は null のままであること、launch record で `running` になる経路でも pane が出ること
- 壊れた台帳は `read_errors` にだけ載り、`blocking_errors` と `pane_unreadable` は変わらないこと
- 読み取り専用: 状態を集める前後で、artifacts の下のファイル一覧が変わらないこと
- JSON の契約: `pane` の既存の 3 項目の値が変わらず、`kaji_run` が加わり、`schema_version` が 1 であること
- runner の待機ループの途中（verdict の前）で、`kaji status` に同じ pane と token が出ること。台帳を書く側と読む側のずれを防ぐ
- 上記の再現テスト
- `log_stall` と所有（Finding 1 の回帰テスト）: token が別の run の pane、または照会の失敗のまま 90 分進まないとき、`log_stall` の event は出て、event ファイルの `pane` は null であること。所有を確認できれば `pane` に `pane_id` と `kaji_run` が入ること。`aborted` の event の `pane` は今と同じであること
- 既存の fake（`tests/test_watch_loop.py`、`test_run_watched_execute.py`、`test_self_command.py`）は、`agent_status` の削除に合わせて直す

### Large

- `large_local`: 実際の `kaji` CLI を subprocess で起動し、PATH 上の fake `gh` / `herdr` を使う（`tests/test_watch_cli_large_local.py` の形）。実行中の run に対して、`kaji status --json` に `pane` が出ることと、idle が 1 周たまった状態からの `kaji watch once --dry-run` の計画に `pane_idle` が入ることを確かめる
- 実際の Herdr と agent を使う確認は、恒久テストにしない。信頼ダイアログや質問で止まる状態は外部の CLI に依存し、CI で同じ結果を再現できないためで、Issue の「Post-workflow checks」で行う

### 実行するコマンド

`make check`、`pytest -m large_local tests/test_watch_cli_large_local.py`、`make verify-docs`。

### 長時間 acceptance の配置

ワークフロー内には該当なし。上のテストは短時間で終わる（設計時、watch・runstate・recovery・series 関連の既存 1160 件が約 6 秒）。

実際の Herdr で止まった step を流す確認（2 周で 6 分以上、外部の agent を含む）は、Issue の「Post-workflow checks」に既に分けてある（`- close: #709 の close の後`）。設計で完了条件は動かしていない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選定はない |
| docs/ARCHITECTURE.md | なし | 層と構成は変わらない |
| docs/dev/ | なし | 開発手順は変わらない |
| docs/reference/ | なし | 設定・規約は変わらない |
| docs/cli-guides/run-status.md・run-status.ja.md | あり | `pane` の項目（`kaji_run`）と null の条件 |
| docs/cli-guides/watch.md・watch.ja.md | あり | `pane_idle` の条件に「所有を確認できた pane」と、確認できない周の扱いを足す。`log_stall` は出るが event の `pane` が null になることも書く |
| docs/cli-guides/interactive-terminal-runner.md・.ja.md | あり | 台帳の `owner` の用途に、実行中の `kaji status` の `pane` を足す |
| CHANGELOG.md | あり | `[Unreleased]` の `Fixed` |
| .claude/skills/kaji-watch-triage/SKILL.md | あり | pane を使う前の所有の確認と、確認できないときの進め方（方針 4） |
| AGENTS.md | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|---|---|---|
| Issue #709 | https://github.com/apokamo/kaji/issues/709 | OB・EB・完了条件・重要判断 |
| triage の報告 | https://github.com/apokamo/kaji/issues/578#issuecomment-7988386322 | 残っていた pane は、run ディレクトリの ID では `unknown`、token の UUID では `idle` |
| smoke の結果 | main checkout の `.kaji-artifacts/_watch/maintainer-sweep/smoke-261213/results.md`（Git の管理外。要点は Issue 本文にある） | 欠陥 2 件の観測と原因 |
| #543 の設計 | https://github.com/apokamo/kaji/issues/543 | `pane_idle` の条件は `working` 以外が 2 周。headless は `pane` が null なので対象外 |
| #661 の実装 | `kaji_harness/continue_ledger.py`、`interactive_terminal_herdr.py` の `_register_continue_owner` / `owned_pane_agent_status` | 起動時に所有を台帳に書く。所有の確認に失敗したら `unknown` にまとめず `None` を返す |
| `kaji status` の仕様 | `docs/cli-guides/run-status.md` | "kaji does not raise it when it adds an optional field" / "`kaji status` is read-only. It writes no files" |
| `kaji watch` の仕様 | `docs/cli-guides/watch.md` | "the step pane was not `working` for 2 polls" / "`kaji watch` does not read kaji's internal run files" |
| 安全ゲート | `kaji_harness/recovery/gates.py` の `_pane_gate`、`docs/cli-guides/failure-recovery.md` | `facts.pane` と `pane_unreadable` が再開の可否を決める |
| ADR 008 | `docs/adr/008-no-backward-compat-layer.md` | 後方互換の層を残さない |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義と、実行時の変更に求めるテスト |

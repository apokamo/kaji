# [設計] kaji watch の起動時に empty_polls を 0 から数え直す

Issue: #729

## 概要

`kaji watch` の loop（`kaji_harness/watch/service.py` の `run_loop()`）が、前の監視が残した `empty_polls`（対象が 0 件の周が続いた回数）の続きから数えるため、1 周目が 0 件というだけで終了することがある。loop が lock を取った後、最初の周の前に `empty_polls` を 0 に戻し、終了の条件を「起動してから 2 周続けて 0 件」にする。

## 背景・目的

### Observed Behavior（OB）

2026-12-25 04:06（JST）に `run_watched execute` で series を起動したとき、監視が約 2 秒で終了した。series は動き続け、監視がない状態になった。

| 時刻（JST） | 事実 |
|---|---|
| 04:01:36 | 前の series が終了。監視は 0 件の周が 2 回続いて終了し、`empty_polls` は 2 のまま残った |
| 04:05:57〜04:06:00 | `execute` が #720・#721 に `state:planned` を付けた |
| 04:06:03 | 監視が起動した（`origin.json` の記録） |
| 04:06:05 | 1 周目の後、`empty_polls` が 3 になり、`watch finished` と表示して終了した |

`execute` の出力は `watch started (pane w1:p17G)` だけで、監視が終わったことは `kaji watch status` を実行するまで分からない。

1 周目に 0 件に見えた理由は、付けた直後のラベルが GitHub の一覧に反映されていなかったためと**推測**する（直接の証拠はない）。この設計は、理由が何であっても 1 周目の 0 件だけでは終了しないようにするので、推測の正否に依存しない。

### Expected Behavior（EB）

新しく起動した監視は、**起動してから**対象が 0 件の周が 2 回続いたときに終了する。1 周目が 0 件でも、次の周まで待つ。根拠は次のとおり（引用は「参照情報」）。

- #543 の完了条件: 起動直後に終えないために、2 周続くことを終了の条件にしている
- #543 の設計書: 付けた直後の Issue が 1 周目で見えなくても、2 周目までに見えれば継続する
- `docs/cli-guides/watch.md` と `EMPTY_POLLS_TO_EXIT = 2`

### 再現手順（Steps to Reproduce）

1. 前提: `_watch/state.json` の `empty_polls` が 1 以上（監視が正常に終了した後は 2 以上、途中で止められた後や `kaji watch once` の後は 1 もある）
2. 操作: 1 周目は対象が 0 件、2 周目から `state:planned` の Issue が見える状態で、`run_loop()` を実行する
3. 観測（OB）: 待機せずに `watch finished` を返す

設計時に、`fix/729`（`87cd0847`、コードは未変更）で `tests/test_watch_loop.py` の代役を使って確かめた。「修正後」は、「方針」の処理をメモリ上で差し込んだ試作の結果。

| 残っていた `empty_polls` | 2 周目以降の対象 | 修正前 | 修正後（試作） |
|---|---|---|---|
| 0 | 見える | 監視を続ける | 監視を続ける |
| 1・2・5 | 見える | 待機 0 回で終了 | 監視を続ける |
| 0 | 0 件のまま | 待機 1 回で終了 | 待機 1 回で終了 |
| 1・2・5 | 0 件のまま | 待機 0 回で終了 | 待機 1 回で終了 |

`once` を 3 回実行したときの `empty_polls` は、試作でも 1、2、3 と増えた。

### 根本原因

- **なぜ誤りか**: 終了の条件は「この監視が続けて見た 0 件の周の数」だが、値は監視をまたいで残る `state.json` に保存される。`run_once()`（`loop.py`）は保存済みの値に 1 を足し、`run_loop()` は起動時に値を戻さない。このため、前の監視が見た周と今の監視の 1 周目が「続いた」と数えられる。
- **いつからか**: 監視を追加した #543 から。加算は `714a6570d`、`run_loop()` は `fdff43752`（どちらも 2026-11-15）で、その後この部分は変わっていない。
- **テストで見つからなかった理由**: `test_run_loop_exits_after_empty_polls` は、空の状態ファイルからだけ始める。

**同じ原因の箇所の調査**: `WatchState` のほかの項目を確かめた。

| 項目 | 監視をまたいで残ることの扱い | 変更 |
|---|---|---|
| `pending_labels` / `pending_reports` / `reports` / `events` | 途中で落ちた処理を次の監視が引き継ぎ、二重の報告や起動を防ぐため、残す必要がある | しない |
| `baselines` / `reopen_baselines` | run の比較の起点なので、残す必要がある | しない |
| `pane_idle` | 同じ `(run_id, step, attempt)` の間だけ引き継ぎ、別の attempt では数え直す（`detect.py`）。同じ attempt の途中で監視を起動し直すと回数は続くが、結果は検知が早まることで、監視は終わらない。この Issue の不具合とは異なる | しない |
| `stall` | 進み具合の signature が同じ間だけ、開始時刻を引き継ぐ。測るのは周の数ではなく経過時間 | しない |
| `empty_polls` | 対象を識別する値を持たず、どの監視の値かを区別できない | **する** |

## インターフェース

CLI の引数・出力・終了コード、`run_loop()` の引数と戻り値、`state.json` の schema は変えない。

### 入力

- `run_loop(deps, *, pane_id, sleep)`: 変更なし
- `_watch/state.json`: 今あるファイルをそのまま読む。移行は不要

### 出力

| 場合 | 変更前 | 変更後 |
|---|---|---|
| loop の起動時、保存済みの `empty_polls` が 1 以上 | そのまま続きを数える | 0 に戻して保存してから、1 周目を始める |
| `watch finished` を返す条件 | 残った値を含めて 2 以上、かつ未処理の記録がない | 起動してから 2 周続けて 0 件、かつ未処理の記録がない |
| 終了した後の `empty_polls` | 2、3、… と増えることがある | 起動ごとに数え直した値（未処理の記録がなければ 2） |

### 使用例

利用者の操作は変わらない。

```bash
kaji watch start     # 前の監視の終わり方に関係なく、1 周目が 0 件でも次の周まで待つ
```

## 制約・前提条件

- `state.json` への書き込みは、lock を保持したプロセスだけが行う。0 に戻す処理も lock を取った後に置き、lock を取れなかった起動は動作中の監視の値を変えない。
- `WatchState` は未知の項目を拒否する。`empty_polls` を消すと、今ある `state.json` が壊れた扱いになって退避され、`events` まで空になる。項目は残す。
- `kaji watch once` は `run_once()` を直接呼び、実行をまたいで数える。この数え方は完了条件で維持が求められている。
- 周の間隔は 180 秒のまま。1 周目に見えなかった対象は、約 180 秒後の 2 周目で見つかる。対象がない状態で起動した監視は、残った値に関係なく 2 周目まで動く。

## 方針

`run_loop()` の lock を取った後の `try` の中、`while True` の前に、1 回だけ次の処理を行う。

```text
lock を取る（取れなければ、これまでと同じ 1 行を返して終わる。状態には触れない）
try:
    起動元を記録する（既存）
    state = store.load_state()
    if state.empty_polls が 0 でない:
        state.empty_polls = 0
        store.save_state(state)
    周を繰り返す（既存）
finally:
    lock を解放する（既存）
```

- **`run_loop()` に置く理由**: 「監視の起動」を表すのは `run_loop()` だけ。`run_once()` に置くと `once` の数え方が変わり、`start()` に置くと lock を持たずに書くことになる。
- **ほかの項目は変えない**: 読んだ `WatchState` の `empty_polls` だけを変えて書き戻す。
- **0 のときは書かない**: 状態ファイルがない初回の起動で、余分な書き込みをしない。

異常系:

| 場合 | 動作 |
|---|---|
| 状態ファイルがない | `load_state()` が空の状態を返す。書かずに 1 周目へ進む |
| 状態ファイルが壊れている | `load_state()` が既存の規則で退避し、警告する。これまで 1 周目で起きていたことが、その直前に起きるだけで、退避は 1 回 |
| 読み書きで例外が起きる | `finally` で lock を解放し、例外を呼び出し元へ伝える（1 周目の保存に失敗したときと同じ） |
| 0 に戻した後、1 周目の前に止まる | 0 が残る。次の起動に影響しない |
| 未処理の記録がある | `should_exit()` は変えない。0 件が 2 周続いても、これまでと同じく終了しない |

変更する範囲は、`kaji_harness/watch/service.py`、`tests/test_watch_loop.py`、`CHANGELOG.md`。リファクタリングは含めない。

採らない案（比較の全体は「参照情報」の調査の記録）:

- 終了するときに 0 へ戻す: 途中で止められた監視や `once` が残した 1 を防げない。
- `empty_polls` を保存しない: 今ある `state.json` が退避され、`once` の数え方も変わる。
- series のローカルの状態も対象に数える: 異常終了した series が `running` のまま残ると、監視が終わらない。

## 重要判断 provenance

EB と完了条件は Issue 本文と #543 で決まっている。直し方は、Issue 本文の「重要判断」が「AI の仮定（後から変えられる）」としているので、人の決定としては扱わない。

| 判断 | 方針 | 出典または仮定 | 設計で具体化したこと |
|---|---|---|---|
| 終了の条件 | 起動してから 0 件の周が 2 回続き、未処理の記録がなければ終了する | Issue 本文「Expected Behavior」「完了条件」、既存の契約（#543 の完了条件、`watch.md`） | 数え始めを、loop が lock を取った時点とした |
| `once` の数え方 | 変えない | Issue 本文「完了条件」の 3 番目 | `run_once()` と `once()` を変更しない |
| 直し方 | `run_loop()` が lock を取った後、最初の周の前に 0 へ戻す | AI の仮定（Issue 本文「重要判断」）。根拠: 試作と案の比較。確認: review-design、回帰テスト、review-code | `try` の中・`while` の前に置き、0 のときは書かない。異常系の動作を定めた |
| `empty_polls` の項目 | 残す | AI の仮定（同上）。根拠: `WatchState` は未知の項目を拒否する。確認: review-design | schema と `schema_version` を変えない |
| 終了時に 0 へ戻す形 | それだけにはしない | AI の仮定（同上）。根拠: 残り 1 を防げない。確認: 残り 1 の回帰テスト | 起動時に戻せば十分なので、終了時の処理は足さない |
| 前の監視が終わる直前に次の series を起動した場合 | 扱わない | AI の仮定（同上）。根拠: ラベルの反映待ちの数秒に最後の周が重なったときだけ起きる。確認: review-design | 残る制限として、ここに記録する |
| 反映待ちや起動の成否の確認 | 足さない | AI の仮定（同上）。根拠: 次の周で対象を見つけられる。確認: review-design | `start()` と `run_watched` を変更しない |

取り消しにくい未決の判断はない。変更は内部の 1 か所で、保存形式と公開の契約を変えず、revert で元に戻せる。

## テスト戦略

### 変更タイプ

- 実行時の動作を変えるコードの変更

### 実行時コードを変更する場合

#### Small テスト

- 追加しない。終了を判定する純粋関数 `should_exit()` は変えず、`tests/test_watch_labels_compute.py` の `test_should_exit_requires_two_empty_polls_and_no_pending` が、しきい値と未処理の記録の条件を確かめている。今回の誤りは、保存した状態と loop の組み合わせで起きるので、純粋関数のテストでは検出できない。

#### Medium テスト

`tests/test_watch_loop.py` に、実際の `WatchStore`（一時ディレクトリ）と既存の代役を使って追加する。周の間の変化は、注入する `sleep` で起こす。

- **再現テスト（修正前は失敗する）**: `empty_polls` が 1・2・5 残った状態で起動し、1 周目が 0 件、2 周目に `state:planned` の Issue が見える → 終了せずに監視を続け、`empty_polls` が 0 になる。残り 0 も、比較のために同じテストに含める。
- **終了の条件**: 残りが 0・2 で、0 件が続く → 180 秒の待機がちょうど 1 回で `watch finished` を返す。残り 2 は修正前に失敗する。
- **ほかの状態を保つ**: `empty_polls` と一緒に `events` などの記録がある状態で起動する → 0 に戻しても、その記録が残る。
- **`once` の数え方**: 0 件のまま `service.once()` を 3 回実行する → `empty_polls` が 1、2、3 と増える。
- **lock を取れない起動**: 別の保持者がいる状態で `run_loop()` を呼ぶ → `watch already running` を返し、保存済みの `empty_polls` が変わらない。

実装では、再現テストを先に書き、修正前の失敗と修正後の成功を記録する。Issue に実際のログがあるが、修正前の失敗を簡単に確かめられるので、ログで代用しない。

既存の `test_run_loop_exits_after_empty_polls`、`test_closed_completed_becomes_done_and_exit_after_two_empty_polls`、`tests/test_watch_workspace_origin.py` の `run_loop()` のテストが、変更せずに成功することも確かめる。

#### Large テスト

- 追加しない。子プロセスの起動・CLI の引数と出力・GitHub と Herdr の呼び出しは変わらない。内部の入口 `python -m kaji_harness.watch` は `run_loop()` をそのまま呼ぶだけで、今回の誤りは Medium が同じ関数と実際の状態ファイルで検出する。
- CLI の境界は、既存の `tests/test_watch_cli_large_local.py` と `tests/test_watch_workspace_large_local.py` が確かめている。`make check` に含まれる既存のテストとして実行する。
- GitHub の一覧への反映の遅れは、外部サービスの内部の状態で、テストから起こせない。代役で「1 周目は 0 件、2 周目に見える」という観測できる結果を再現する。

### 長時間 acceptance の配置

- なし。入れ子の workflow、外部の agent を使う確認、修正ごとに環境を作り直す確認は含まない。`sleep` を注入するので、180 秒の待機も実際には行わない。追加するテストは、設計時の試作では 9 通りを 1 回のコマンドで実行でき、`implement` の timeout（6000 秒）の 25% に遠く届かない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選定がない |
| docs/ARCHITECTURE.md | なし | 構成と責務が変わらない |
| docs/dev/ | なし | workflow と開発の手順が変わらない |
| docs/reference/ | なし | 設定・API・規約が変わらない |
| docs/cli-guides/ | なし | `watch.md` / `watch.ja.md` は「0 件が 2 周続けば終了」と書いている。修正で実装がこの記述に合う。`empty_polls` の保存は利用者向けの文書に出てこない |
| AGENTS.md | なし | 規約が変わらない |
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に、起動直後に監視が終わることがあった不具合の修正を 1 項目加える |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #729 本文 | https://github.com/apokamo/kaji/issues/729 | OB の時刻と出力、EB、完了条件、重要判断 |
| 調査の記録 | https://github.com/apokamo/kaji/issues/729#issuecomment-8049813724 | 案 A〜D の比較、過去の起動の記録（新しく起動した 11 件のうち 5 件で、見込みを含めて監視が動いていない） |
| #543 の完了条件 | https://github.com/apokamo/kaji/issues/543 | 「対象が 2 周続けて 0 件になったら終了する（ラベルの一覧の反映の遅れで、起動直後に終えない）」 |
| #543 の設計書 | `draft/design/issue-543-feat-series-issue-cli-skill.md` | 「付けた直後の Issue は 1 周目で見えないことがあるが、2 周目までに見えれば継続する」。事実の収集に失敗した周は `empty_polls` を 0 に戻す |
| 監視の CLI ガイド | `docs/cli-guides/watch.md`、`docs/cli-guides/watch.ja.md` | "exit after 2 consecutive empty polls" /「対象 0 件が 2 周続けば終了」 |
| 終了のしきい値と判定 | `kaji_harness/watch/constants.py`、`kaji_harness/watch/labels.py` の `should_exit()` | `EMPTY_POLLS_TO_EXIT = 2`。`empty_polls >= EMPTY_POLLS_TO_EXIT and not has_pending` |
| 1 周の処理 | `kaji_harness/watch/loop.py` の `run_once()` | `state.empty_polls = state.empty_polls + 1 if active == 0 else 0`（保存済みの値に足す） |
| loop と `once` | `kaji_harness/watch/service.py` の `run_loop()`・`once()` | `run_loop()` は起動時に値を戻さない。`once()` は `run_once()` を直接呼ぶ |
| 状態の保存 | `kaji_harness/watch/store.py` の `load_state()`、`kaji_harness/watch/models.py` の `WatchState` | 検証に失敗したファイルを `.broken-<ts>` に退避し、空の状態から始める |
| pane の idle 回数 | `kaji_harness/watch/detect.py` の `detect_events()` | `(run_id, step, attempt)` が違えば、前の回数を使わない |
| テスト規約 | `docs/dev/testing-convention.md` | ファイル入出力や内部サービスとの結合は Medium。実行時の動作を変える変更は、回帰テストが原則必要 |

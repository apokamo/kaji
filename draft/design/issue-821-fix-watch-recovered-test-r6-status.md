# [設計] `kaji watch` の抑止を、時刻ではなく記録の順番で決める

Issue: #821

## 概要

`handoff` による抑止が有効かを、`records.jsonl` の順番だけで決める。その Issue の最後の記録が `handoff` のときだけ抑止する。時計が戻っても、`recovered` を記録すれば抑止をやめる。

行番号と引用は `287b2289` のもの。

## 背景・目的

### Observed Behavior（OB）

#814 の baseline（`303784ad`、2026-12-27）で、次のテストが 1 回失敗した。

```text
tests/test_watch_loop.py:800: in test_r6_status_reflects_recovered_and_open_tabs
    assert shown["suppressed_until_progress"] is False
E   assert True is False
```

`handoff` の後に `recovered` を記録しても、`recovered` の時刻が `handoff` より前だと抑止が続く。記録の時刻を直接与えて `Ledger.handoff_progress` を呼ぶと、逆向きの誤り（抑止すべきときに抑止しない）もある。

| 記録の順番と時刻（`handoff` を 0 ミリ秒とする） | 今の結果 | 正しい結果 |
|---|---|---|
| `handoff` → `recovered`（−5 ミリ秒） | **抑止する** | 抑止しない |
| `handoff` → `recovered`（同じ、または +5 ミリ秒） | 抑止しない | 抑止しない |
| `handoff` → `recovered`（+10）→ `handoff`（+5。`recovered` より前） | **抑止しない** | 抑止する |
| `handoff` → `recovered`（+10）→ `handoff`（+10。`recovered` と同じ） | **抑止しない** | 抑止する |
| `handoff` → `recovered`（+10）→ `handoff`（+15） | 抑止する | 抑止する |

### Expected Behavior（EB）

- `handoff` の後に `recovered` を記録したら、2 つの時刻の前後によらず抑止をやめる。既存の `test_r6_status_reflects_recovered_and_open_tabs` と `test_decide_launch_ignores_handoff_followed_by_recovered` が求める動作である
- `recovered` の後にまた `handoff` を記録したら、進み具合が変わるまで抑止する。`docs/cli-guides/watch.md` は「after a `handoff` record until the Issue's progress changes」としている

## 再現手順

1. 前提: `kaji_harness.watch.service` の `datetime.now()` が、呼ぶたびに 5 ミリ秒前の時刻を返すようにする（`monkeypatch`）
2. 操作: `pytest -n 0 tests/test_watch_loop.py -k test_r6_status`
3. 観測: 上の OB と同じ行で、同じ `AssertionError` になる

設計の時点で実行し、再現した。

## 根本原因

- **なぜ**: `Ledger.handoff_progress`（`kaji_harness/watch/detect.py:98-109`）は、記録を `recovered` とそれ以外に分け、それぞれの最後の 1 件の `recorded_at` を比べて新旧を決める。`recorded_at` は壁時計の時刻で、しかも追記の lock を取る前に読む（`service.py` の `record`）。このため、時計が戻ったときと、2 つのプロセスが同時に記録したときに、書いた順番と逆になりうる。一方で、順番はすでに `Ledger.records` にある。記録を 2 つに分けた時点で順番を捨て、時刻で復元しようとしたことが誤りである
- **いつから**: `66c026f9`（2026-11-15、#543）で関数ができたときから
- **同じ原因のほかの箇所**: `kaji_harness/watch/` で `recorded_at` を比べる箇所をすべて調べた

| 箇所 | 扱い |
|---|---|
| `Ledger.handoff_progress`（107 行） | 直す。呼び出し元は `detect_events`（293 行）と `decide_launch`（419 行）の 2 か所で、どちらも一度に直る |
| `_apply_recovered`（622〜626 行） | 同じ弱点があるが、変えない（「重要判断 provenance」を参照） |
| `_next_rerun_key`（193 行）と `log_stall` の再確認（675 行） | 直さない。記録から一定の時間が過ぎたかを見る比較で、順番の判定ではない。時計が戻った分だけ再確認が遅れるが、抑止は残り続けない |

## インターフェース

変えない。`handoff_progress(issue: int) -> Progress | None` の引数、戻り値の型、意味（最後の記録が `handoff` なら、その event の進み具合を返す）は今のまま。CLI の引数と出力、`records.jsonl` と状態ファイルの形式も変えない。

### 入力

`Ledger.records`（記録順）と Issue 番号。

### 出力

| その Issue の最後の記録 | 戻り値 |
|---|---|
| なし | `None` |
| `handoff` | その event の進み具合（event ファイルを読めなければ、今と同じく `None`） |
| `recovered`、またはほかの outcome | `None` |

### 使用例

```python
ledger = Ledger(records=(handoff, recovered))  # recovered.recorded_at < handoff.recorded_at でもよい
ledger.handoff_progress(101)  # None（抑止しない）
```

## 制約・前提条件

- `Ledger.records` は、書いた順番を保つ。`store.append_record_limited` は `flock` の下で末尾に追記し、`store.read_records` は先頭から読み、`loop._ledger` はその順に並べる。読めない行は飛ばすが、残りの順番は変わらない
- 時計が正しく進み、記録が 1 件ずつ書かれるときの結果は変わらない。変わるのは、OB の表で太字にした 3 つの場合だけである
- 連番の追加、時計の補正、保存形式の変更はしない。順番はすでにファイルにある

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/watch/detect.py` | `Ledger.handoff_progress` の中身 |
| `tests/test_watch_detect.py` | 回帰テスト |
| `docs/cli-guides/watch.md`、`docs/cli-guides/watch.ja.md` | 抑止が終わる条件 |
| `CHANGELOG.md` | `[Unreleased]` の `### Fixed` に 1 項目 |

## 方針

`Ledger.records` を末尾から見て、その Issue の最初に見つかった 1 件で決める。`recovered` とそれ以外に分ける 2 つのリストと、時刻の比較は消える。

```python
for record in reversed(self.records):
    if record.issue == issue:
        return record.progress if record.outcome == "handoff" else None
return None
```

docstring には、時刻ではなく記録の順番で決めることと、その理由（時計は戻りうる）を書く。

リポジトリを変えずにこの案を当てて試した。再現手順のテストは時計が戻っても通り、OB の表は 5 行とも正しい結果になり、`tests/test_watch*.py` の 397 件も通った。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 新旧の決め方 | 時刻を比べず、`records.jsonl` の順番で決める。最後の記録が `handoff` のときだけ抑止する | Issue 本文「重要判断」。AI の提案で、`/kaji-issue-policy-check` で確かめ、保守者が実施を承認した（2026-12-27） | 末尾から見て最初の 1 件で決める形にした |
| `_apply_recovered` | この Issue では変えない | 同上。`recovered` を 1 件につき 1 回だけ反映するという別の要件（#545）で、反映済みの記録の見分け方と、保存済みの状態との互換を検討する必要がある | なし |
| 今の docs の直し方 | 抑止が終わる条件に「後から別の記録を書いたとき」を加える | 方針の確認コメントの「設計への申し送り」。文言は AI の仮定で、`review-code` で確かめる。後から直せる | `recovered` だけでなく、`still-working` などの記録でも今の実装は抑止をやめるので、例として `recovered` を挙げる書き方にした |

未決の一方通行の判断はない。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコードの変更。

### Small テスト

`tests/test_watch_detect.py` に加える。既存の helper（`_record`、`_handoff_on`、`_detect`）で記録の時刻を直接与え、実際の時計には頼らない。どちらの観点も、`detect_events` の `suppressed` と、別の event に対する `decide_launch` の結果の両方で確かめる。

| 観点 | 与える記録 | 期待する結果 | 修正前 |
|---|---|---|---|
| 復旧で抑止が終わる（完了条件 1） | `handoff` → それより前の時刻の `recovered` | 抑止しない。`decide_launch` は `launch` | 失敗する |
| 復旧の後の `handoff` で、また抑止する（完了条件 2） | `handoff` → `recovered` → `recovered` より前の時刻の `handoff`。同じ時刻の `handoff` も試す | 抑止する。`decide_launch` は `skip` | 失敗する |

進み具合が変われば抑止が終わることは、既存の `test_handoff_suppresses_until_progress_changes` と `test_suppressed_reports_handoff_until_progress_or_recovered` が守っている。

### Medium テスト

新しく加えない。`records.jsonl` への追記から `status` の表示までの経路は、既存の `test_r6_status_reflects_recovered_and_open_tabs` が通る。記録してから次の周で抑止されるまでの経路は、`test_recovered_between_polls_then_limit_then_handoff_suppresses` が通る。どちらも変更した関数を実際のファイルの記録で動かすので、追記と読み込みの順番が崩れれば失敗する。修正後は、前者の結果が時計に左右されなくなる。

実装の後に、この変更だけの確認として、再現手順をもう一度実行し、時計が戻る状態で前者が通ることを確かめる。時計を戻す仕掛けは恒久テストにしない。同じ誤りは Small テストが必ず検出するためである。

### Large テスト

加えない。変えるのは、メモリ上の記録の列から 1 件を選ぶ処理だけである。GitHub や Herdr とのやり取り、CLI の引数と出力は変わらないので、実際のサービスにつないでも新しく分かることがない。

### 変更に固有の検証

- `make check`（コミットの前）
- `make verify-docs`（docs を変えるため）

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 技術の選定や構成の判断がない |
| docs/ARCHITECTURE.md | なし | 構成が変わらない |
| docs/dev/ | なし | 開発の手順が変わらない |
| docs/reference/ | なし | API の仕様や規約が変わらない |
| docs/cli-guides/ | あり | `watch.md` の「after a `handoff` record until the Issue's progress changes」（144〜145 行）に、`recovered` などの後の記録でも抑止が終わることと、新旧は `records.jsonl` の行の順番で決まることを補う。`watch.ja.md` には対応する文がないので、同じ段落に 1 文を加える |
| AGENTS.md | なし | 規約が変わらない |
| CHANGELOG.md | あり | 利用者に見える不具合の修正なので、`### Fixed` に書く |

恒久文書の新設はない。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| 不具合のある関数 | `kaji_harness/watch/detect.py:98-109` | `if recovered and recovered[-1].recorded_at >= last.recorded_at: return None`。時刻が逆だと抑止をやめない |
| 記録の順番の契約 | `kaji_harness/watch/detect.py:78-87` | `Ledger` の docstring「records: 記録順の record」 |
| 追記と読み込み | `kaji_harness/watch/store.py`（`append_record_limited`、`_parse_records`）、`kaji_harness/watch/loop.py`（`_ledger`） | `flock` の下で `f.seek(0, os.SEEK_END)` の後に 1 行書き、先頭の行から順に読んで `tuple` にする |
| 時刻を読む場所 | `kaji_harness/watch/service.py:257-265`（`record`） | `recorded_at=datetime.now(UTC).isoformat()` で記録を作り、その後に `store.append_record(entry)` を呼ぶ |
| 壁時計が戻りうること | https://docs.python.org/3/library/time.html#time.time | 「While this function normally returns non-decreasing values, it can return a lower value than a previous call if the system clock has been set back between the two calls.」`datetime.now()` も同じ壁時計を読む |
| 抑止の仕様 | `docs/cli-guides/watch.md:144-145,160-161` | 「after a `handoff` record until the Issue's progress changes」「a `handoff` is active for the Issue and its progress equals the progress of the event」 |
| 既存のテスト | `tests/test_watch_loop.py:787-801`、`tests/test_watch_detect.py:188-201,416-419` | `handoff` の後の `recovered` で、`suppressed_until_progress` が `False`、`decide_launch` が `launch` になることを求める |
| 原因の調査 | https://github.com/apokamo/kaji/issues/821#issuecomment-8115609426 | WSL2 で時計が戻った実測と、実運用の記録への影響 |
| 方針の確認 | Issue #821 のコメント「方針の確認の結果（`/kaji-issue-policy-check`、2026-12-27）」 | 必須の指摘なし。`_apply_recovered` を外す理由と、設計への申し送り |

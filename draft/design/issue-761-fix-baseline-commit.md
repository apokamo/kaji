# [設計] 有効な baseline があれば測り直さずに使う

Issue: #761

## 概要

`baseline` の工程（`kaji_harness/scripts/baseline_precheck.py` の measure モード）は、保存済みの有効な結果があっても、実装の commit がなければ測り直す。未 commit の変更があると、`dirty_worktree` で止まる。
保存済みの結果が使えるかを最初に調べ、使えるなら測らずに `PASS` を返すようにする。

## 背景・目的

### Observed Behavior（OB）

`0d328561` での記録（Issue 本文）と同じ結果を、`5c61b643` でも使い捨ての repo で確認した。

| 回 | 操作 | verdict | pytest の起動 | `baseline.json` |
|---|---|---|---|---|
| 1 | 変更なしで実行 | `PASS`、`reused=false` | 1 回 | 作成 |
| 2 | 設計書だけを commit して実行 | `PASS`、`reused=false` | 1 回（測り直し） | 上書き |
| 3 | 未 commit のファイルを足して実行 | `ABORT`、`dirty_worktree` | 0 回 | 残っている |

標準の `dev` では、`implement` が `BACK` を返すと、`design` → `review-design` → `baseline` と進む。commit できなかった変更が残っていると、3 回目と同じ状態になり、workflow 全体が止まる。

### Expected Behavior（EB）

保存済みの有効な結果があれば、実装の commit や未 commit の変更の有無に関係なく、テストを実行せずに `PASS` を返す（Issue 本文の EB。保守者の判断「1 回測定すれば、それが baseline」）。

有効な結果とは、次のすべてを満たすものである（Issue 本文の定義）。

- ファイルを読み込めて、形式が正しい
- 測定した commit が、今の HEAD の祖先である
- 状態が `clean`、`known_failures`、`not_applicable` のどれかである

## 再現手順（Steps to Reproduce）

前提: `origin/main` から作った branch の worktree で、pytest の設定があり、`.kaji-artifacts/` が無視されている。

1. 変更のない worktree で `baseline` を実行する。`PASS` になり、`.kaji-artifacts/baseline/baseline.json` ができる
2. 設計書だけを commit する
3. 設計書以外のファイルを追加し、commit せずに残す
4. もう一度 `baseline` を実行する。`dirty_worktree` で `ABORT` になる

## 根本原因

`_measure()` は、実装の commit があるときだけ `baseline.json` を読む。ないときは、結果の有無を見ずに未 commit の変更を調べ、測り直しに進む。

- **なぜそうなっているか**: #346 の設計書（`draft/design/issue-346-feat-workflow-baseline-check-determinist.md` の再開シナリオの表）は、「crash retry / 設計修正後の再承認」を「再測定して atomic overwrite（設計変更を反映した新鮮な baseline）」と決めていた
- **なぜ誤りか**: baseline は変更前のコードの結果なので、設計書を直しても変わらない。測り直す必要がないのに、測り直しにだけ必要な「変更が残っていないこと」まで求めてしまう。また、この表には「実装の commit はないが、未 commit の変更がある」場合がなく、`BACK` で戻る経路が漏れていた
- **いつから**: `a608a7f1`（2026-07-17、#346）で工程を追加したときから
- **同じ原因の他の箇所**: なし。`baseline.json` を読む `_evaluate()` と `_compare()` は、未 commit の変更を調べず、最初に結果を読む。測り直しもしない

## インターフェース

引数、環境変数、verdict の形式、`baseline.json` の形式、終了コードは変えない。変わるのは、次の表の太字の動作だけである。

### 入力

- 保存済みの `[worktree]/.kaji-artifacts/baseline/baseline.json`
- worktree の状態（HEAD、実装の commit の有無、未 commit の変更の有無）

### 出力

上の行から順に判定する。

| 保存済みの結果 | 実装の commit | 未 commit の変更 | 変更前 | 変更後 |
|---|---|---|---|---|
| 有効 | あり | 問わない | 使う。`PASS`、`reused=true` | 同じ |
| 有効 | なし | なし | 測り直す | **使う。`PASS`、`reused=true`** |
| 有効 | なし | あり | `ABORT`（`dirty_worktree`） | **使う。`PASS`、`reused=true`** |
| 状態が `blocked` か `invalid` | あり | 問わない | 使う。`ABORT`、`reused=true` | 同じ |
| ない、壊れている、祖先でない | あり | 問わない | `ABORT`（`baseline_unrecoverable_post_implement`） | 同じ |
| 有効でない（上の 2 行のどれか） | なし | あり | `ABORT`（`dirty_worktree`） | 同じ |
| 有効でない（同上） | なし | なし | 測る | 同じ |

- 結果を使う場合、`baseline.json` は書き換えない
- 結果を使う場合の Issue コメントは、実装の commit がある場合の今の動作に合わせる。`clean` なら投稿せず、`known_failures` と `not_applicable` なら投稿する

### 使用例

再現手順の 4 の verdict は次のようになる。

```yaml
status: PASS
reason: 'deterministic baseline classification: clean'
evidence: baseline_status=clean; measured_commit=<1 回目の commit>; pytest_exit_code=0; failures=0; reused=true
suggestion: ''
```

## 変更スコープ

- `kaji_harness/scripts/baseline_precheck.py`
- `tests/test_baseline.py`
- `docs/dev/baseline-check.md`、`docs/dev/baseline-check.ja.md`
- `CHANGELOG.md`

## 制約・前提条件

- 測ってよい条件は緩めない。`baseline.json` を書くのは、今と同じく、実装の commit も未 commit の変更もないときだけである。このため、保存済みの結果は常に、変更前のコードの結果である
- 実装の commit がある場合の `ABORT` の `reason` と `evidence` の文言は変えない
- `_evaluate()` と `_compare()` は変えない
- 未 commit の変更を片付ける処理は足さない。変更は残したまま `implement` に渡る
- branch に default branch の新しい変更を取り込んでも、測定した commit は祖先のままなので、測り直さない。取り込んだ変更で増えた失敗は、`make check` か `--compare` で新しい失敗として出るため、見逃しにはならない。実装の commit がある場合の今の動作と同じである

## 方針

`_measure()` の判定を次の順に並べ替える。

```text
artifact = 読み込めて、測定した commit が HEAD の祖先である結果（なければ None と理由）

if artifact があり、状態が PASS になるもの:
    使う（必要ならコメント → verdict、reused=true）

if 基準の ref が解決できない:        ABORT baseline_base_ref_unresolvable   # 今と同じ
if 実装の commit がある:
    if artifact がない:              ABORT baseline_unrecoverable_post_implement
    使う（blocked / invalid なので ABORT、reused=true）
if 未 commit の変更がある:           ABORT dirty_worktree                   # 今と同じ
測る                                                                         # 今と同じ
```

- 読み込みと祖先の判定を 1 つの内部関数にまとめる。「ない・壊れている」と「祖先でない」では今の `evidence` が違うので、理由も返す
- `PASS` になる状態の一覧は `_verdict_fields()` にも書かれている。定数を 1 つにして両方で使い、ずれないようにする
- 次の 2 つは「有効でない」と扱い、例外で落とさない。並べ替えるだけだと、今は測り直せる「実装の commit がない」場合まで落ちるためである
  - 測定した commit が repo に存在しない。`git merge-base --is-ancestor` は終了コード 128 を返し、今の `_is_ancestor()` は例外を出す。先に既存の `_resolves_to_commit()` で確かめる
  - `baseline.json` を開けない（`PermissionError` などの `OSError`）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 測り直すかどうか | 有効な結果があれば測り直さない。実装の commit の有無では分けない | 保守者の判断（Issue 本文「Expected Behavior」「重要判断」） | 有効な結果の判定を、ほかのすべての判定より前に置く。#346 の設計書の「設計修正後は測り直す」はこの判断で置き換わる |
| `blocked` と `invalid` の扱い | 実装の commit がなければ、今と同じく測り直す | AI の仮定（Issue 本文「重要判断」に記録済み。後から変えられる）。使い回すと、原因を直しても `ABORT` のままになる。review-design と review-code で確かめる | `PASS` になる状態だけを先に使い、ほかの状態は今の判定に進める |
| 基準の ref が解決できず、有効な結果がある場合 | 結果を使う | AI の仮定。Issue の「有効な結果」の条件に、基準の ref は含まれない。#549 がこの `ABORT` を入れたのは、初回の測定と取り違えて測り始めるのを防ぐためで、使い回しでは測らない。判定の順序だけなので後から変えられる。review-design で確かめる | 有効な結果がなければ、今と同じ `baseline_base_ref_unresolvable` で止まる |
| 測定した commit が存在しない、またはファイルを開けない場合 | 有効でない結果と扱う | AI の仮定。完了条件の「壊れている、または測定した commit が HEAD の祖先でなければ」に当たる。後から変えられる。review-code で確かめる | 実装の commit がなければ測り直す（今と同じ）。あれば、今の例外での停止が `baseline_unrecoverable_post_implement` の `ABORT` になる |
| 使い回すときの Issue コメント | 実装の commit がある場合の今の動作に合わせる | AI の仮定。Issue 本文は、実装の commit がある場合の動作を手本としている。後から変えられる。review-code で確かめる | 同じ処理を通す |

後から変えにくい判断で、未決のものはない。

## テスト戦略

### 変更タイプ

- 実行時の動作を変えるコード変更（文書の変更を含む）

### Small テスト

- 5 つの状態と verdict の対応。`clean`、`known_failures`、`not_applicable` は `PASS`、`blocked`、`invalid` は `ABORT`。定数をまとめたときに対応が変わらないことを守る

### Medium テスト

実際の git repo に `baseline.json` を置き、pytest の起動とコメントの投稿だけを差し替えて、`main([])` の verdict とファイルの内容を確かめる。「インターフェース」の表を守るのが目的である。

- **再現テスト（修正前は Red）**: 設計書だけを commit し、未 commit のファイルを残した状態で、有効な結果があれば `PASS`、`reused=true` になる。pytest は起動せず、`baseline.json` の内容は変わらない
- **未 commit の変更がない場合（修正前は Red）**: 設計書だけを commit した状態でも、同じく測り直さない
- **状態ごとの違い**: `known_failures` と `not_applicable` も使い回し、コメントを投稿する。`clean` では投稿しない
- **`blocked` と `invalid`**: 実装の commit も未 commit の変更もなければ、測定に進む。未 commit の変更があれば `dirty_worktree` で止まる。実装の commit があれば、測らずに `ABORT`、`reused=true` になる
- **有効でない結果**: 形式が壊れている、祖先でない、測定した commit が存在しない、ファイルを開けない、のそれぞれについて、実装の commit がなければ測定に進み、あれば `baseline_unrecoverable_post_implement` で止まる
- **基準の ref がない場合**: 有効な結果があれば使う。なければ止まることは、既存の `test_measure_aborts_when_remote_base_ref_is_missing` が守っている

結果がなく、未 commit の変更がある場合は、既存の `test_measure_refuses_dirty_worktree_without_writing_baseline` が守っている。

### Large テスト

- **再現手順の通し（`large_local`、修正前は Red）**: 実際に pytest を動かして 1 回目の結果を作り、設計書の commit と未 commit のファイルを足して 2 回目を実行する。測り直しが起きず、結果が変わらないことを確かめる
- 実装の commit がある場合の使い回しは、既存の `test_entrypoint_measure_compare_and_post_implementation_reuse` が守っている
- 外部の API には触れないので、`large_forge` は足さない

テスト用の repo は `__pycache__/` を無視していない。実際に pytest を動かすと `tests/__pycache__/` が未 commit のファイルとして残り、意図しない理由で `dirty_worktree` になる。通しのテストでは、Red の理由が未 commit のファイルによるものだと分かるように、これを無視する設定を repo に入れる。

### 変更固有の検証

- commit の前に `make check` を通す
- 文書の変更は `make verify-docs` で確かめる

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/dev/baseline-check.md、baseline-check.ja.md | あり | § Re-measurement and resume（§ 再測定・resume）を、変更後の判定の順に書き直す。有効な結果の条件と、わざと測り直すときは変更のない worktree で `baseline.json` を消してから実行することも書く |
| CHANGELOG.md | あり | `[Unreleased]` の Fixed に足す。利用側の workflow の動作が変わる |
| docs/adr/ | なし | 新しい技術選定はない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ のほかの文書 | なし | `workflow_guide.md` などは工程の位置だけを書き、測り直しの条件は `baseline-check.md` に任せている |
| docs/reference/、docs/cli-guides/ | なし | CLI と設定は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| `.claude/skills/` | なし | `kaji-baseline-precheck` は詳細を `baseline-check.md` に任せている。`kaji-worktree-prepare` の `dirty_worktree` の説明は、最初に測る前の準備についてのもので、確認の手順も変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|---|---|---|
| Issue #761 | https://github.com/apokamo/kaji/issues/761 | OB、EB、有効な結果の定義、完了条件、重要判断 |
| 今の実装 | `kaji_harness/scripts/baseline_precheck.py` の `_measure()`、`_is_ancestor()`、`_verdict_fields()`（`5c61b643`） | `_has_implementation_commit()` が真のときだけ `load_artifact()` を呼び、偽なら `_is_dirty()` から測定に進む。`_is_ancestor()` は終了コードが 0 と 1 以外なら例外を出す |
| 今の仕様 | `docs/dev/baseline-check.md` § Re-measurement and resume | 「measure may write the artifact only when there is no non-design implementation commit and the working tree is clean」。書き込みの条件は残し、使い回しの条件を直す |
| #346 の設計書 | `draft/design/issue-346-feat-workflow-baseline-check-determinist.md` § measure の前提条件と再測定ガード | 「再測定して atomic overwrite（設計変更を反映した新鮮な baseline）」。今の動作の元になった決定 |
| #549 の設計書 | `draft/design/issue-549-fix-issue-start-worktree-main-kaji-main.md` | 「基点 ref が解決できない場合は silent に初回扱いせず、fail-loud で `ABORT` verdict を出す」 |
| 戻りの経路 | `.kaji/wf/official/dev.yaml` | `implement` の `BACK: design`、`review-design` と `verify-design` の `PASS: baseline` |
| 停止の調査 | https://github.com/apokamo/kaji/issues/760#issuecomment-8071268094 | 手順書の側で防ごうとして、設計レビューが収束しなかった経緯 |
| git の仕様 | https://git-scm.com/docs/git-merge-base | `--is-ancestor` は、祖先なら 0、そうでなければ 1 を返し、エラーは 1 以外の 0 でない値で示す。存在しない commit では 128 になることを手元で確認した |
| 既存のテスト | `tests/test_baseline.py`、`tests/test_baseline_not_applicable.py` | 使い捨ての repo を作る関数と、守られている動作 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義。実行時の動作を変える変更には恒久テストが要る |

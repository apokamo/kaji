# [設計] 実装の commit がない差し戻しでも、設計の再確認に進む

Issue: #763

## 概要

`kaji-issue-design` の Step 1.6 は、実装の commit がないまま `BACK` で戻ると、差し戻しからの再開ではなく初回として扱う。
最後の `design` の `PASS` より後に差し戻しがあれば、実装の commit がなくても Step 1.7（差し戻しからの再開）に進むようにする。

## 背景・目的

### Observed Behavior（OB）

Step 1.6 は、3 つの観測（1: 設計書がある、2: 実装の commit がある、3: 未処理の差し戻しがある）の組み合わせで分岐する。1 と 3 が成り立っても 2 が成り立たなければ、表の最後の行に当たる。

```text
| 1 | 2 | 3 | Action |
| any | any | exit code other than 0 | `ABORT`, ... |
| ✓ | ✓ | ✓ | Restart via BACK: go to Step 1.7 |
| ✓ | ✓ | ✗ | `ABORT`: writing now would overwrite an existing design (see below) |
| any | any | any | First run: go to Step 2 |
```

Step 2 は設計書を新しく書く手順で、差し戻しの指摘を設計書と突き合わせる指示も、結果を報告する指示もない。
手元の実行記録では、`implement` が `BACK` を返した 3 件（#516 の 1 件、#391 の 2 件）がすべてこの組み合わせだった（Issue 本文の表）。

### Expected Behavior（EB）

設計書と、まだ対応していない差し戻しがあれば、実装の commit がなくても Step 1.7 に進む。

- `docs/dev/workflow_completion_criteria.md` は、`BACK` を「原因に応じて前の工程に戻す」判定とし、`design` に戻ったときの動作は Step 1.6 / 1.7 に従うと定めている
- `.kaji/wf/official/dev.yaml` の `implement` は `BACK: design` を持つ。実装を commit する前に `BACK` を返すのは、正規の経路である

## 再現手順（Steps to Reproduce）

前提: 標準の `dev` workflow で、設計書を commit 済みの worktree がある。

1. `design` と `review-design` が `PASS` する
2. `implement` が、設計どおりでは進められないと判断し、実装を commit せずに `BACK` を返す
3. `design` が始まる。Step 1.6 の観測は 1 = ✓、2 = ✗、3 = ✓ になる
4. 表の最後の行に当たり、初回として Step 2 に進む（OB）

## 根本原因

観測 2 を、差し戻しからの再開の必要条件にしているためである。

- **なぜ誤りか**: 観測 2 の役目は、差し戻しがないのに既存の設計書を上書きするのを防ぐこと（表の 3 行目）にある。差し戻しがあるかどうかは観測 3 だけで分かるので、再開の条件に観測 2 は要らない
- **いつから**: `34f26f97`（2026-05-14、gl:22）から。gl:22 は `review-code` から戻ると `ABORT` になる不具合の修正で、差し戻しのときは必ず実装の commit がある、という前提で書かれた。#745 で表の形は変わったが、条件は引き継がれた
- **観測 2 を外すだけでは直らない理由**: 観測 3 の `open_count` は、`final-check BACK_DESIGN` 以外の差し戻しを、後に `design` が `PASS` しても数え続ける（`READ_RULES` の `design`）。外すだけだと、対応済みの差し戻しでも Step 1.7 に進む
- **同じ原因の他の箇所**: なし。差し戻しを受ける他の 2 つの skill（`kaji-issue-implement`、`kaji-i-doc-update`）は `state` だけで判断し、commit の有無を条件にしていない

## インターフェース

### 入力

変更なし。`kaji issue read-verdicts <issue_id> --for design` の引数は変えない。

### 出力

**1. `kaji issue read-verdicts` の JSON**

差し戻しの種類（`--for` が `design` / `implement` / `doc-update`）に、真偽値を 1 つ足す。

| 項目 | 値 |
|---|---|
| `latest_open_after_pass` | `latest_open` が、受け手の step の最後の `PASS` より後に投稿されていれば `true`。`PASS` が 1 件もなければ、差し戻しはすべて「後」とみなす。`latest_open` が `null` なら `false` |

- `state`、`open_count`、`latest_open` の値と、終了コードは変えない
- `implement` と `doc-update` では、後の `PASS` で必ず処理済みになるため、`state` が `open` のときに必ず `true` になる
- `latest_open` は未処理の差し戻しのうち最後の 1 件で、最後の `PASS` より後の差し戻しは必ず未処理に含まれる。したがって `true` は「最後の `PASS` より後に差し戻しがある」と同じ意味になる

**2. Step 1.6 の分岐**

「後」は `latest_open_after_pass` が `true` であることを表す。

| 設計書 | 実装の commit | 差し戻し | 変更前 | 変更後 |
|:-:|:-:|---|---|---|
| 問わない | 問わない | 読み取れない | `ABORT` | 同じ |
| あり | あり | 未処理あり | Step 1.7 | 同じ |
| あり | あり | 未処理なし | `ABORT` | 同じ |
| あり | なし | 未処理あり、後 | Step 2（初回） | **Step 1.7** |
| あり | なし | 未処理あり、後ではない | Step 2 | 同じ |
| あり | なし | 未処理なし | Step 2 | 同じ |
| なし | 問わない | 読み取れる | Step 2 | 同じ |

### 使用例

再現手順の 3 での出力（`body` は省略）:

```console
$ kaji issue read-verdicts 516 --for design
{"for": "design", "state": "open", "open_count": 1, "latest_open": {"step": "implement", "status": "BACK", ...}, "latest_open_after_pass": true}
```

## 変更スコープ

- `kaji_harness/verdict_history.py`（`_send_backs()`）
- `.claude/skills/kaji-issue-design/SKILL.md`（Step 1.6 だけ）
- `tests/test_verdict_history.py`、`tests/test_read_verdicts_large_local.py`、`tests/test_skill_design_contract.py`
- `docs/cli-guides/github-mode.md`、`docs/dev/shared_skill_rules.md` と、それぞれの `.ja.md`
- `CHANGELOG.md`

## 制約・前提条件

- 差し戻しの数え方（`READ_RULES`）は変えない（Issue 本文「重要判断」）
- skill の中で、marker を独自の bash / `jq` で照合しない（`docs/dev/shared_skill_rules.md`）
- Step 1.7 と、`ABORT` の行の下にある再投稿の案内は変えない。Step 1.7 は実装の commit がなくてもそのまま使える
- Step 1.55 は Step 1.6 より前にある。人の判断が要る差し戻し（#391 の 2 件）が `ABORT` になる動作は変わらない
- 新しい skill を古い `kaji` で動かすと `latest_open_after_pass` がない。このときは最後の行に当たり、今と同じ動作になる

## 方針

`_send_backs()` は、受け手の最後の `PASS` の位置（`done`）をすでに計算している。その値と `latest_open` の位置を比べる。

```text
latest = 未処理の差し戻しの最後の 1 件（なければ None）
latest_open_after_pass = latest があり、latest の位置 > done
```

SKILL.md の Step 1.6 では、`ABORT` の行と最後の行の間に 1 行足し、項目の意味を 1 文で添える。

```text
| ✓ | ✗ | ✓, and `latest_open_after_pass` is `true` | Restart via BACK: go to Step 1.7 |
```

### 検討した案

| 案 | 判断 | 理由 |
|---|---|---|
| `read-verdicts` に項目を足す | 採用 | 位置の比較がコードに残り、テストで確かめられる。ADR 008 決定 3（スキルを跨ぐ契約は CLI / harness 層に置く）に沿う |
| skill の `jq` で最後の `design` の `PASS` を探す | 不採用 | marker の照合を skill に書かないという #720 の取り決めに反する |
| `kaji issue resolve-verdict --step design` の時刻と比べる | 不採用 | 最新の 1 件だけを返すので、`BACK` の後に `design` が `ABORT` すると最後の `PASS` が分からない。#391 は 2026-07-29T19:40:33Z の時点でこの状態だった |
| 担当がコメントを読んで前後を判断する | 不採用 | 直したい「担当の判断に頼る動作」が残り、テストでは文言しか守れない |

実際のコメントで、足す項目の値を計算した結果は次のとおり。

| 時点 | `open_count` | `latest_open_after_pass` | 最新の `design` |
|---|---|---|---|
| #516、`implement BACK` の直後 | 1 | `true` | `PASS` |
| #516、差し戻し後の `design PASS` 以降（現在まで） | 1 | `false` | `PASS` |
| #391、`implement BACK` の直後 | 1 | `true` | `PASS` |
| #391、続く `design ABORT` の直後 | 1 | `true` | `ABORT` |
| #391、その後の `design PASS` の直後 | 1 | `false` | `PASS` |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 対応済みの差し戻しの扱い | 最後の `design` の `PASS` より前の差し戻ししかなければ、今の動作のままにする。`read-verdicts` の数え方は変えない | AI の仮定（Issue 本文「重要判断」に記録済み。後から変えられる）。影響を、直す対象の場合だけに限るため。review-design で確かめる | `state` / `open_count` / `latest_open` を変えず、前後を表す項目を別に足す |
| 前後の判断を置く場所 | `read-verdicts` の JSON に `latest_open_after_pass` を足す | AI の仮定。ADR 008 決定 3 と `shared_skill_rules.md` の取り決めに基づく。項目の追加だけで、使うのは同梱の skill だけなので、後から変えられる。review-design で確かめる | 差し戻しの種類の 3 つに同じ形で足す。前後は時刻ではなくコメントの投稿順で決める（既存の規則と同じ） |
| `design` の `PASS` が 1 件もない場合 | 差し戻しは「後」とみなす | AI の仮定。対応した記録がないため。既存の `_last_position()` も、ない場合を「どの位置よりも前」としている。review-code で確かめる | 追加の分岐は要らない |

後から変えにくい判断で、未決のものはない。

## テスト戦略

### 変更タイプ

- 実行時の動作を変えるコード変更（skill と文書の変更を含む）

### Small テスト

`tests/test_verdict_history.py` で、`latest_open_after_pass` の値を確かめる。1 と 3 は再現テストで、修正前は項目がないため失敗する。

1. `design PASS` → `implement BACK` は `true`
2. `design PASS` → `implement BACK` → `design PASS` は `false`。このとき `open_count` は 1 のまま（数え方を変えていないこと）
3. `design PASS` → `implement BACK` → `design ABORT` は `true`（#391 の並び）
4. 対応済みの `BACK` の後に、新しい `BACK` があれば `true`
5. `design PASS` がなく `BACK` だけなら `true`。差し戻しがなければ `false`
6. `implement` と `doc-update` では、`open` なら `true`、`none` と `closed` なら `false`（既存の完全一致のテストを更新する）

### Medium テスト

`tests/test_skill_design_contract.py` で、Step 1.6 の表を確かめる。

- 再現テスト: 設計書あり、実装の commit なし、`latest_open_after_pass` が `true` の行があり、Step 1.7 に進む。修正前は行がないため失敗する
- その行が最後の行（初回）より前にある。後ろにあると、「最初に合った行を採る」規則で使われない
- 最後の行は今と同じく Step 2 に進む。`✓ ✓ ✓`、`✓ ✓ ✗`、読み取りの失敗の行は、既存のテストが守る

### Large テスト

- `large_local`: `tests/test_read_verdicts_large_local.py` の期待値に項目を足し、`kaji` を子プロセスで起動した出力に項目が現れることを確かめる
- `large_forge` は足さない。GitHub との通信と応答の形は変わらず、既存のテストが守っている

### 変更固有の検証

- `make check`（commit の前）
- `make verify-docs`（文書のリンク）
- 実装後に `kaji issue read-verdicts 516 --for design` を worktree のコードで実行し、`open_count` が 1、`latest_open_after_pass` が `false` になることを見る。外部の Issue の状態に頼るため、恒久テストにはしない。同じ並びは Small の 2 が守る

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない。ADR 008 の決定に沿う |
| docs/ARCHITECTURE.md | なし | 層の分け方は変わらない |
| docs/dev/ | あり | `shared_skill_rules.md` / `.ja.md` の `--for design` の行に、最後の `PASS` より後かどうかも返すことを足す。`workflow_completion_criteria.md` は Step 1.6 / 1.7 を参照するだけなので変えない |
| docs/reference/ | なし | 規約の変更はない |
| docs/cli-guides/ | あり | `github-mode.md` / `.ja.md` § 2.1.1 の JSON の表に項目を足す |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に足す。既存の項目と終了コードは変わらないので、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 直す対象の手順 | `.claude/skills/kaji-issue-design/SKILL.md` Step 1.6 / 1.7 | 表は「Take the first row that matches」で、`✓ ✗ ✓` は最後の行に当たる。冒頭に「A later step can send the work back here」とある |
| 差し戻しを読む規則 | `kaji_harness/verdict_history.py` の `READ_RULES`、`_send_backs()`、`_last_position()` | 「final-check 以外からの差し戻しは、後に design PASS があっても数え続ける」。`done` は受け手の最後の `PASS` の位置で、なければ `-1` |
| 今の数え方を守るテスト | `tests/test_verdict_history.py` の `test_design_bare_back_is_never_consumed` | `review-code BACK` は、後に `design PASS` があっても `open_count` に残る |
| skill と CLI の分担 | `docs/dev/shared_skill_rules.md` の read-verdicts consumer | 「it never matches the marker with its own bash / `jq`」 |
| 契約を置く場所 | `docs/adr/008-no-backward-compat-layer.md` 決定 3 | 「スキルを跨ぐ契約は SKILL.md の散文ではなく CLI / harness 層（コード）に置く」 |
| `BACK` の意味 | `docs/dev/workflow_completion_criteria.md` | 「`BACK` sends the work back to an earlier step (design / implement / docs) depending on the cause」 |
| 標準の workflow | `.kaji/wf/official/dev.yaml` | `implement` の `on` に `BACK: design` がある |
| 条件を入れた変更 | `34f26f97`、`draft/design/issue-22-fix-skill-issue-design-back-abort-pass.md` | gl:22。実装が終わった後の差し戻しを対象にしている |
| 実際の差し戻し | [#516 の差し戻し](https://github.com/apokamo/kaji/issues/516#issuecomment-6271044577)、[#516 の設計の報告](https://github.com/apokamo/kaji/issues/516#issuecomment-6271145992)、[#391](https://github.com/apokamo/kaji/issues/391) | 「コード変更を行わず設計フェーズへ差し戻します」。#391 は `design PASS` → `implement BACK` → `design ABORT` → `design PASS` の並びを持つ |
| テストの規約 | `docs/dev/testing-convention.md` | 実行時の動作を変える変更は、恒久の回帰テストを原則必須とする |

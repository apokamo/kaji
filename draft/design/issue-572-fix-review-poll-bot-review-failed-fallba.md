# [設計] review-poll: 現在 head の bot review `failed` を即時 BACK_FALLBACK にする

Issue: #572

## 概要

`kaji pr review-poll`（`kaji_harness/scripts/codex_review_poll.py`）は、Codex bot の summary comment の
`codex-review-state:v1` が現在 head に対して `status: "failed"` を示しても terminal と判定せず、bot の `eyes` が残ると
`IN_PROGRESS_TIMEOUT_SEC`（1800s）後に `ABORT` する。現在 head の review の `failed` を「bot がレビューを完了できなかった」
終了状態として扱い、既存の `BACK_FALLBACK` で独立した `review` step へ即時に進める。

## 背景・目的

### Observed Behavior（OB）

- #568 の run `261114152607`、PR #571（head `476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e`）の `review-poll` が停止した
  （Issue 本文 OB の run log）:

  ```text
  [2026-11-14T17:39:30] [review-poll] status: ABORT
  [2026-11-14T17:39:30] [review-poll] evidence: IN_PROGRESS_TIMEOUT_SEC (1800s) exceeded
  [2026-11-14T17:39:30] [kaji] workflow end: status=ABORT
  series 568-570-verdict-start-research: stopped: member 568 failed: exit:1
  ```

- 設計時（2026-11-28）に REST で取得した実 payload（`gh api repos/apokamo/kaji/issues/comments/6874317180`、
  trusted bot `user.id=199175422`、`updated_at=2026-11-14T08:17:57Z`）:

  ```text
  code_review:     {"commit_sha":"476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e","has_any_findings":true,"has_unresolved_findings":true,"status":"failed"}
  security_review: {"commit_sha":"476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e","has_any_findings":null,"has_unresolved_findings":null,"status":"completed"}
  summary 表: Code Review = "❌ Failed ... We couldn’t complete this review. Comment `@codex review` to try again."
  ```

  同時点で `pulls/571/reviews` は 0 件、PR の Issue comment は bot summary と人間の 1 件のみ、PR head は変わらず
  `476c7b5…`（head commit の committedDate `2026-11-14T07:55:36Z`）。reactions は取得時点で 0 件。
  事実の区別: #568 の triage が記録するのは `review-poll` の ABORT、1800s の timeout は Issue 本文のログ抜粋、
  `eyes` は readiness review と本設計の再現で合成した入力。`IN_PROGRESS_TIMEOUT_SEC` の ABORT は `in_progress`
  （= bot `eyes` 観測）を経ないと起きないので polling 中に `eyes` があったことは分かるが、reaction が消えた時点は特定できない。
- `has_any_findings: true` だが実際の指摘（bot review / inline comment）は 0 件。`failed` 時の findings フラグは実体と一致しない。
- 影響: workflow と sequential series が停止し、後続 Issue に進めない。

### Expected Behavior（EB）

Issue 本文 EB と「重要判断」（保守者の指摘 2026-11-15「この場合、手動レビューにフォールバックするはず」）を正本とする。

- 現在 head の bot summary が review の `failed` を示したら、`eyes` の有無にかかわらず待機せず `done_fallback`
  → verdict `BACK_FALLBACK` → workflow の `review` step（`.kaji/wf/official/dev.yaml` の `BACK_FALLBACK: review`）。
- `failed` を PASS（承認）にも RETRY（コード指摘）にもしない。`failed` 時の `has_any_findings` は判定に使わない。
- 現在 head の `completed`・`has_any_findings: true` に対する RETRY の優先順位、古い head の state の無視、PASS の承認証跡
  （state の full SHA + 後続 `+1` + `review-poll-evidence.json`）の要件は変えない。

### 再現手順（steps-to-reproduce）

1. worktree（基点 `8a65c43`）の `.venv` を有効にする。
2. `gh api repos/apokamo/kaji/issues/comments/6874317180` の JSON（`id` / `html_url` / `updated_at` / `user` / `body`）を
   `comments=[...]` とし、trusted bot（id `199175422`）の `eyes` reaction 1 件を `reactions` に用意する。
3. `classify(reactions, [], "476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e", "2026-11-14T07:55:36Z", comments=comments)` を呼ぶ。
4. 現状: `PollResult(state='in_progress', reason='bot eyes reaction', approval=None, signal=None)`。
   同じ入力を返す fake gh と模擬時計で `run_polling` を回すと `done_abort`（`IN_PROGRESS_TIMEOUT_SEC (1800s) exceeded`、
   模擬時刻 1810 秒）。readiness review（Issue コメント、main `8a65c43`）で両方とも再現済み。期待値は `done_fallback`。

## 根本原因（Root Cause）

### なぜ壊れるか

`_classify_state`（`kaji_harness/scripts/codex_review_poll.py:346`）は review の `status` を `completed` か否かの 2 値でしか
見ていない。

1. code_review が head で `failed`・`has_any_findings: true` → RETRY 条件（`completed` かつ findings）に当たらない。
2. `if not (code_for_head and code.completed) or code.has_any_findings: return None`（`:400`）で「未完了」として None。
3. `classify`（`:438`）は state 経路が None なら `eyes` を見て `in_progress`（`:498`）を返す。
4. `run_polling`（`:986`）は `in_progress` のまま `IN_PROGRESS_TIMEOUT_SEC` を超えて `done_abort`。`eyes` が無ければ
   `prev_state` のまま `NO_REACTION_TIMEOUT_SEC`（60s）で `done_fallback` になるが、`eyes` が残ると ABORT に至る。

`failed` は「その commit の review が終了したが結果を出せなかった」状態（bot 表示: "We couldn’t complete this review.
Comment `@codex review` to try again."）であり、再トリガーなしに `completed` へ遷移しない。待っても結論は出ない。

### いつから

state 経路を導入した Issue #473（`draft/design/issue-473-fix-review-poll-codex-review-html-codex.md`）以来、判定は
`completed` の分岐のみで、`completed` 以外は「未観測の値を含めて terminal にしない」設計だった（#478 で legacy markup 経路を
撤去、#557 で security の null を条件付き受け入れ。いずれも `failed` は扱っていない）。`failed` の実観測は PR #571 が初。

### 同根の他の箇所（調査結果）

| 箇所 | 現状 | 本 Issue の扱い |
|------|------|----------------|
| `security_review` の `failed`（sha=`H`） | `security_applies and not security.completed`（`:402`）で None → 同じく `eyes` 残存で 1800s ABORT | **同根。`done_fallback` にする**（full SHA 一致を要求） |
| `security_review` の `failed`（sha=null） | 同上（承認保留 → timeout） | 変更しない。現在 head の失敗確定の根拠にならないので既存の待機・承認保留を維持（下記「AI の仮定」） |
| 古い head の `failed` | code は `code_for_head` 不一致、security は `security_applies` 不一致で無視 | 変更しない（古い head の state を無視する既存契約） |
| code_review の `failed` で `commit_sha` が null | `code_for_head` 不一致で無視 | 変更しない（下記「AI の仮定」） |
| `failed` 以外の未観測 status（`in_progress` / `queued` / 将来値） | terminal にしない（`test_unobserved_status_is_not_terminal`） | 変更しない（意味が一次情報で確認できない） |
| state を持たない summary（表に "❌ Failed" があっても） | #478 の決定で表は読まない。`eyes` 後は 1800s ABORT | 変更しない（#478 の契約。機械可読 state のみを判定に使う） |
| `parse`（`ReviewStateEntry` / `_ReviewStatePayload`） | `completed` のときだけ `commit_sha` / code の findings を必須化。`failed` は parse を通る（readiness で確認） | 変更しない |
| PASS 証跡（`ReviewPollEvidenceV3`）・`issue-close` I6 | PASS は code の `completed` が前提。`failed` は PASS 候補にならない | 変更しない |

## インターフェース

公開 IF（`kaji pr review-poll` の引数・終了コード・verdict 4 field 契約・証跡 schema v3）は変えない。変わるのは
特定入力に対する verdict の値のみ。

### 入力

既存のまま: PR の reactions / reviews / Issue comments（`gh api`）、`head_sha`、`head_committed_at`。

### 出力

| 入力（現在 head `H`） | 変更前 | 変更後 |
|------|--------|--------|
| code `failed`（sha=`H`）、`eyes` あり | `in_progress` → 1800s 後 `ABORT` | 初回 poll で `done_fallback` → `BACK_FALLBACK` |
| code `failed`（sha=`H`）、`eyes` なし | 60s 後 `done_fallback`（`NO_REACTION_TIMEOUT_SEC`） | 初回 poll で `done_fallback`（reason が state 由来になる） |
| security `failed`（sha=`H`）、code は `H` で completed/指摘なし | 未完了扱いで待機 → timeout | 初回 poll で `done_fallback` |
| security `failed`（sha=null） | 承認保留で待機 | 不変（承認保留で待機） |

`done_fallback` の reason は `codex-review-state: code review failed on head <short>` /
`codex-review-state: security review failed on head <short>`（`signal="state"`）を目安とする（文言は two-way door）。
`_VERDICT_MAP["done_fallback"]` の既定 reason に「bot が現在 head の review を failed と報告」を追記する。
`done_fallback` では証跡を保存しない（既存挙動）。

### 使用例

```python
result = classify(
    [bot_eyes_reaction],
    [],
    "476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e",
    "2026-11-14T07:55:36Z",
    comments=load("kaji_pr571_comments.json"),
)
assert (result.state, result.signal) == ("done_fallback", "state")
assert result.approval is None
```

## 判定表（`_classify_state`、評価順）

`H` = 現在 head の full SHA。「security が head 向け」= 既存定義 `security_applies`
（`status` が null でなく `commit_sha` が `H` か null）。★3/★4 の failure 判定は code / security とも
`commit_sha == H`（full SHA 一致）を要求し、`security_applies` は使わない（null sha は「現在 head の失敗確定」の根拠に
ならないため）。新規は ★。

**`completed` の SHA 必須条件（入力検証。不変）**: `ReviewStateEntry._validate_completed`
（`kaji_harness/scripts/codex_review_poll.py:109`）は `status="completed"` かつ `commit_sha=null` の entry を parse 時に拒否する。
この state は `_classify_state` に到達せず、`classify` が `InvalidReviewState` として即時 `done_fallback`
（`BACK_FALLBACK`。`:497`）を返す（既存テスト `TestParseReviewState::test_unusable_state_is_invalid` の
`security_completed_without_sha` / `security_completed_null_without_sha`）。したがって下表で `completed` を含む条件は
すべて `commit_sha` が非 null（`H` または古い head の full SHA）であり、sha=null を取りうるのは `completed` 以外の status
（`failed`・未観測 status 等）だけである。

| # | 条件 | 結果 |
|---|------|------|
| 1 | code が sha=`H`・`completed`・findings=true | `done_retry`（不変） |
| 2 | security が head 向け・`completed`・findings=true | `done_retry`（不変。`completed` は SHA 必須なので実際には sha=`H`） |
| 3★ | code が sha=`H`・`failed`（findings は不問） | `done_fallback` |
| 4★ | security が sha=`H`・`failed`（findings は不問） | `done_fallback` |
| 5 | security が `completed`・null で sha≠`H` | `done_fallback`（不変。`completed` は SHA 必須なので sha は古い head の full SHA） |
| 6 | code が sha=`H` で completed/指摘なし でない | None（不変。未観測 status・古い head・null sha を含む） |
| 7 | security が head 向けで未完了 | None（不変。sha=`H` の `failed` は ★4 で先に終わるので、未観測 status と sha=null の `failed` が該当） |
| 8 以降 | null 経路の bot comment / head bot review / fresh `+1` / PASS 候補 | 不変 |

組合せの帰結（Issue 完了条件 1 の整理）。表の「非 terminal」は、**他方の review で先行条件（#1・#2・★3・★4・#5）が
成立しない場合** に限る。他方で先行条件が成立すればその結果が優先される（下表後半に明示）:

| code | security | 結果 | 根拠 |
|------|----------|------|------|
| `H`・failed | `H`・completed/null（#571 の実 payload） | fallback | ★3 |
| `H`・failed | `H`・completed/findings=true | RETRY | #2 が ★3 より先（実指摘を優先） |
| `H`・completed/findings=true | `H`・failed | RETRY | #1 が先 |
| `H`・completed/指摘なし | `H`・failed | fallback（PASS にしない） | ★4 |
| `H`・completed/指摘なし | null sha・failed | 非 terminal（承認保留。PASS にしない） | #7（不変） |
| `H`・failed | 未実行（status null）/ 古い head | fallback | ★3 |
| 古い head・failed | 先行条件なし（未実行 / 古い head の completed/false / null sha の未完了等） | 非 terminal（`eyes` → in_progress） | 古い head の state を無視（不変） |
| `H`・completed/指摘なし | 古い head・failed | 既存の PASS 判定へ（security は無視） | `security_applies` の既存定義 |
| null sha・failed | 先行条件なし | 非 terminal | AI の仮定（下記） |
| `H`・未観測 status（`in_progress` 等） | 先行条件なし | 非 terminal | 不変 |
| 古い head・failed / null sha・failed / `H`・未観測 status | `H`・completed/findings=true | RETRY | #2（他方が先に確定） |
| 同上 | `H`・failed | fallback | ★4 |
| 同上 | 古い head・completed/findings=null | fallback | #5（#557 の例外が引き続き適用） |
| 任意 | null sha・completed（findings は true / false / null のいずれも） | fallback（即時） | 判定表の対象外。parse 時の入力検証エラー → `InvalidReviewState` → `classify` が即時 `done_fallback`（不変。上記「`completed` の SHA 必須条件」） |

`classify` は state 経路の判定を `eyes` 判定より先に行う（`:480-498`）ので、`eyes` が残っていても ★3/★4 は初回 poll で
terminal になり、`run_polling` は `done_fallback` を即時に返す（timeout を待たない）。

## 制約・前提条件

- bot の summary 形式・status 語彙は第三者仕様で公式定義がない。判定に使う `failed` は PR #571 の実 payload で観測した値のみ。
- `failed` を PASS / RETRY に変換しない（fail-closed）。fallback 先の `review` は独立した codex agent レビューで、誤 fallback の
  コストは 1 回分のレビュー時間のみ。
- 既存の RETRY 優先順位・古い head 無視・PASS 証跡要件・`_finalize_pass` の再確認は変更しない。
- Python 規約（`docs/reference/python/python-style.md`）と `make check` に従う。

## 変更スコープ

- `kaji_harness/scripts/codex_review_poll.py`: `_classify_state` に ★3/★4 を追加、`ReviewStateEntry` に `failed` 判定の
  property（例: `failed`）を追加、`_VERDICT_MAP` の fallback 既定 reason、module / `classify` / `_classify_state` /
  `run_polling` の docstring 更新。
- `tests/test_codex_review_poll.py`、`tests/test_review_poll_large_local.py`、fixture
  `tests/fixtures/codex_review_poll/kaji_pr571_comments.json`（新規）。
- docs（「影響ドキュメント」参照）。

## 方針

最小侵襲。`_classify_state` の 2 つの RETRY 判定の直後に次を挿入する（疑似コード）:

```python
if code_for_head and code.failed:
    return PollResult("done_fallback", f"codex-review-state: code review failed on head {short}", signal="state")
if security.commit_sha == head_sha and security.failed:
    return PollResult("done_fallback", f"codex-review-state: security review failed on head {short}", signal="state")
```

`failed` の判定は `status == "failed"` の完全一致（大文字小文字・前後空白の正規化はしない。未知の表記は非 terminal に残る）。
リファクタは混ぜない。`run_polling` の状態機械は変更不要（`done_fallback` は既に即時 return）。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 現在 head の review `failed` の扱い | bot の推定 findings を承認・修正指摘とみなさず、既存の独立 `review` step へ進む（`BACK_FALLBACK`） | Issue 本文「重要判断」（保守者の指摘 2026-11-15）と既存 workflow 契約（`.kaji/wf/official/dev.yaml` / `.kaji/wf/custom/dev/dev-thorough.yaml` の `BACK_FALLBACK: review`、`docs/dev/workflow_guide.md` § review-poll の前提）。人間決定 | `_classify_state` の判定表 ★3 として固定。`failed` 時は `has_any_findings` を参照しない |
| RETRY と fallback の優先順位 | 現在 head の `completed`・findings=true の RETRY を `failed` の fallback より先に評価 | Issue 本文 EB「現在 head の completed かつ実際の findings に対する RETRY の優先順位は維持する」。人間決定 | ★3/★4 を既存 RETRY 判定 #1/#2 の直後に置く |
| security_review の `failed` | `commit_sha == H`（full SHA 一致）なら同じく `done_fallback`。sha=null の `failed` は既存の待機・承認保留を維持 | AI の仮定（同根の範囲の詳細化）。根拠: Issue 完了条件「同根の terminal failure の扱いを調べ」、`:402` で同じ timeout に至る、Issue EB は「現在 head の」失敗に限定。`security_applies` は未完了の承認保留用の条件で現在 head の失敗確定の根拠にならない（review-design 指摘 1）。検査先: verify-design / review-code | 判定表 ★4 は `security_applies` を使わず full SHA 一致で判定 |
| code_review `failed` で `commit_sha` が null | 非 terminal のまま（既存の head 束縛 `code_for_head` を変えない） | AI の仮定。根拠: Issue の対象は「現在 head の failed」、実 payload は常に full SHA を持つ、head に束縛できない state で terminal にしない既存方針。検査先: review-code | 判定表で明示し Small テストで固定 |
| `failed` 以外の未観測 status | 非 terminal のまま | AI の仮定。根拠: 意味の一次情報がない、既存テスト `test_unobserved_status_is_not_terminal` の契約。検査先: review-design | `status == "failed"` 完全一致のみ terminal |
| fallback reason 文言・property 名 | 上記「出力」の文言を目安 | AI の仮定（two-way door、公開契約は verdict status のみ）。検査先: review-code | — |

one-way door の未決: なし（fallback 方針は人間決定、公開 IF・証跡 schema は不変）。

## テスト戦略

### 変更タイプ

- 実行時コード変更（判定ロジック）

### 実装前 Red 証跡

bug.md の escape clause を適用する。Issue 本文 OB の実 run log（#568 run `261114152607` の
`IN_PROGRESS_TIMEOUT_SEC (1800s) exceeded`）と、readiness review が main `8a65c43` で同じ実 payload により再現した
`classify` の `in_progress` および模擬時計 `run_polling` の `done_abort` が OB に直接対応する。加えて実装者は、新規回帰テスト
（下記 S1・M1）を修正前に実行して Red（S1: `in_progress`、M1: `done_abort`）を確認し、修正後 Green を確認する。

### 実行時コード変更の場合

#### Small テスト（`tests/test_codex_review_poll.py`、`@pytest.mark.small`）

- **S1 回帰（PR #571 実 payload）**: fixture `kaji_pr571_comments.json`（comment 6874317180 の `id` / `html_url` /
  `updated_at` / `user` / `body`）+ trusted bot `eyes` + reviews=[] で `classify` が `("done_fallback", "state")`、
  `approval is None`、reason に `code review failed` を含む。`_parse_state_body` が `ReviewState` を返し code の
  `status == "failed"` であることも確認（parse を変えていない保証）。
- **判定表の各行**（合成 state、`_entry(status="failed")`）:
  - code `H`・failed × findings ∈ {true, false, null} × `eyes` 有無 → `done_fallback`（findings を見ない）
  - code `H`・failed + security `H`・completed/findings=true → `done_retry`（RETRY 優先）
  - code `H`・completed/findings=true + security `H`・failed → `done_retry`
  - code `H`・completed/指摘なし + security sha=`H`・failed + fresh `+1` → `done_fallback`（PASS にならない）
  - code `H`・completed/指摘なし + security sha=null・failed + fresh `+1` → 非 terminal（`prev_state`、`eyes` で `in_progress`。PASS にならない）
  - code sha=`H`・in_progress（実行中）+ security sha=null・failed → 非 terminal（即時 fallback しない）
  - code 古い head・failed → 非 terminal（`eyes` で `in_progress`、なければ `prev_state`）
  - code `H`・clean + security 古い head・failed + fresh `+1` → `done_pass`（既存の無視規則）
  - code null sha・failed（security 未実行）→ 非 terminal
  - 他方が先に確定する組合せ: code ∈ {null sha・failed, `H`・queued, 古い head・failed} × security `H`・completed/findings=true → `done_retry`、
    同 × security `H`・failed → `done_fallback`、古い head code failed × 古い head security completed/null → `done_fallback`（#557 の #5）
  - 既存 `test_unobserved_status_is_not_terminal`（`in_progress` / `queued`）が不変で通る
  - 既存 `TestParseReviewState::test_unusable_state_is_invalid` の `security_completed_without_sha` /
    `security_completed_null_without_sha`（SHA が null の `completed` は入力検証エラー → 即時 fallback）が不変で通る。
    本 Issue は入力検証を変更しないので新規テストは追加しない
- **verdict 写像**: `emit_verdict` で `done_fallback` → `BACK_FALLBACK`、既定 reason に failed の記述があること（`TestVerdictReasons`）。

#### Medium テスト（`TestRunPollingStatePath`、既存 `_FakeGh` / `_FakeClock`）

- **M1**: 全 poll で failed state + `eyes` を返す fake gh → `run_polling` が初回 poll で `done_fallback` を返し、
  `sleep` 呼び出しが **0 回**、gh の poll（pulls 取得）が 1 回、reason に `code review failed on head 476c7b5` を含み、
  証跡ファイルを作らない。修正前は `done_abort`（1800s 超過）。
- **M2**: 1 poll 目は `eyes` のみ（state なし）、2 poll 目から failed state + `eyes` → 2 poll 目で `done_fallback`。
  `sleep` は 1 poll 目と 2 poll 目の間の **1 回だけ**（`poll_interval_sec`）。`in_progress` からも即時に抜ける。

#### Large テスト（`tests/test_review_poll_large_local.py`、`large` + `large_local`）

- **L1**: stub `gh` が PR #571 fixture と `eyes` を返す構成で `review_poll_entry` を実 subprocess として起動し、
  stdout の verdict が `BACK_FALLBACK`（`parse_verdict_block` で解析可能）、`review-poll-evidence.json` が作られないこと。
  stub の PR head（`pulls` / `pr list` が返す head SHA と committedDate）を fixture の head `476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e`
  に一致させ、verdict の evidence に `codex-review-state: code review failed on head 476c7b5` が入ることまで確認する
  （state の検証失敗・head 不一致・`NO_REACTION_TIMEOUT_SEC` など既存の fallback / abort 経路では通らない）。
- 実 GitHub の bot に `failed` を意図的に出させることはできない（非決定的・外部 bot 依存）ため、実 API 疎通は恒久テストにしない。
  実 payload は fixture として固定し S1 / L1 で使う（既存 `TestKajiSecurityNullReproduction` と同じ方針）。

### 長時間 acceptance の配置

該当なし。検証は Small / Medium（模擬時計で 1800s 待機を排除）/ large_local（stub gh、秒単位）の pytest と `make check` のみで、
nested workflow・外部 agent・実 bot 待機を含まない。いずれも implement step の timeout の 25% を大きく下回る。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| `.claude/skills/review-poll/SKILL.md` | あり | state 経路の判定表に「head の code / head 向け security が `failed` → 即時 `BACK_FALLBACK`（findings 不問、RETRY 判定の後）」の行を追加。非 terminal 行の「`status` が `completed` でない」から sha=`H` の `failed` を除外（sha=null の security `failed` は承認保留のまま）。末尾「Verdict 出力」の `BACK_FALLBACK` 行にも即時 fallback 条件を追記 |
| `docs/dev/workflow_guide.md` | あり | § review-poll の前提（:135）に「現在 head の review が `failed` なら待たずに `BACK_FALLBACK`」を追記 |
| `docs/ARCHITECTURE.md` | あり | review-poll 承認証跡節（:636-665）の timeout / fallback 記述に `failed` の即時 fallback を追記（PASS 証跡の不変条件は不変） |
| `CHANGELOG.md` | あり | `[Unreleased]` の `### Fixed` に 1 行 |
| docs/adr/ | なし | 新しい技術選定なし |
| docs/reference/ | なし | API 仕様・規約の変更なし |
| docs/cli-guides/ | なし | CLI の引数・終了コードは不変 |
| AGENTS.md / CLAUDE.md | なし | 規約変更なし |
| `.claude/skills/issue-close/SKILL.md` | なし | PASS 証跡（I1〜I6）は不変。`failed` は PASS にならない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| PR #571 の bot summary（実 payload） | https://github.com/apokamo/kaji/pull/571#issuecomment-6874317180 | code_review `status:"failed"`・`has_any_findings:true`・sha `476c7b5…`、security `completed`/null。表示「We couldn’t complete this review. Comment `@codex review` to try again.」= 再トリガーなしに完了しない終了状態 |
| #568 の停止記録 | https://github.com/apokamo/kaji/issues/568#issuecomment-6874666971 | review-poll の ABORT を記録。`IN_PROGRESS_TIMEOUT_SEC (1800s) exceeded` と series 停止は Issue #572 本文 OB のログ抜粋を参照 |
| Issue #572 本文・readiness review | https://github.com/apokamo/kaji/issues/572 | 重要判断（保守者 2026-11-15「この場合、手動レビューにフォールバックするはず」）、EB、main `8a65c43` での `in_progress` / 模擬時計 1810s `done_abort` の再現 |
| 判定ロジック | `kaji_harness/scripts/codex_review_poll.py:346-436`（`_classify_state`）、`:438-502`（`classify`）、`:986-1154`（`run_polling`） | `completed` 以外は None → `eyes` で `in_progress` → 1800s で `done_abort` |
| workflow 契約 | `.kaji/wf/official/dev.yaml`、`.kaji/wf/custom/dev/dev-thorough.yaml`、`docs/dev/workflow_guide.md:135` | `review-poll` の `BACK_FALLBACK: review`。auto-review が使えないときは `review` skill へ fallback |
| review-poll skill 契約 | `.claude/skills/review-poll/SKILL.md` § state 経路 | 現行表は `completed` 以外を非 terminal とする（本 Issue で `failed` を例外化） |
| 先行設計 | `draft/design/issue-473-fix-review-poll-codex-review-html-codex.md`、`draft/design/issue-557-fix-review-poll-codex-security-review-co.md` | state 経路の導入と security null の条件付き受け入れ。実 payload を fixture 化して回帰テストにする方針（`TestKajiSecurityNullReproduction`） |
| Codex Security Review（公式） | https://learn.chatgpt.com/docs/security/security-review | bot の state の status 語彙・findings の意味は公式に定義されていない（#557 で確認済み）。そのため観測値 `failed` のみを terminal にする |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ定義（純粋ロジック=Small、内部結合=Medium、実プロセス=Large）、実行時コード変更は S/M/L 観点が必要 |

# [設計] Codex を中断して閉じた pane の消失を、rollout の記録で中断と判定する

Issue: #770

## 概要

Herdr の agent pane が verdict の前に消えたとき、Codex が中断で終わったかを、画面の文字列ではなく
Codex のセッション記録（rollout）の最後のターンイベントで判定する。画面の文字列による現在の判定は、
rollout を使えないときの予備として残す。

## 背景・目的

### Observed Behavior (OB)

run `261223180033`（codex-cli 0.180.0、Herdr 0.9.5）で、操作者が Codex を Ctrl-C で中断・終了して pane を
閉じたところ、`dispatch_failure` に分類され、#700 が起票された。

```
failure_event kind=dispatch_exception step_id=park exception_type=CLIExecutionError synthetic=true
incident_recorded incident_ref=700 action=created
```

`transcript_ends_with_agent_interrupt()` は、この run の `terminal.log` に `False` を返す。codex-cli 0.172.0 の
run `261128124134` でも `False` になる。

### Expected Behavior (EB)

pane の消失が確かめられ、agent が中断で終わっていれば `AgentPaneInterruptedError` →
`agent_pane_interrupted` に分類し、起票しない。中断で終わっていない消失は `dispatch_failure` のまま起票する
（#579「期待する動き」第 3 項、「完了条件」第 7 項）。

## 再現手順

1. 前提: main checkout に run `261223180033` の artifact がある（git 管理外）
2. main checkout で Issue 本文「再現手順」のコマンドを実行する
3. 観測結果: `False`（期待は「中断」）

実機での再現は #601 の再現 A で行う。本 Issue の作業には含めない。

## 根本原因

- **なぜ**: 判定が、TUI の差分描画から制御文字を除いた文字列の書式に依存している。差分描画では、画面上で
  離れた文字列が改行なしでつながり、変わらない文字は出力されない。そのため、表示が同じでも記録される
  文字列は変わる（run `261223180033` には `Convrsation interupted` と欠けた再描画もある）。Issue の
  不一致 1・2 はこの性質から、3・4 は Codex の終了案内の文言の変更から生じた
- **いつから**: #579 の `f8fd3d1f`（2026-11-28）で判定を追加した時点から。同じ日の codex-cli 0.172.0 の
  run がすでに一致しない
- **同じ原因の他の箇所**:
  - `_CODEX_RESUME_RE`（session ID の抽出）は `codex resume <UUID>` だけを空白の種類を問わずに照合するので、
    4 つの不一致の影響を受けない
  - `claude_resend_prompt_error()` も画面の文字列に依存するが、対象は Claude Code で、一致しなければ何も
    送らない。今回の OB とは別であり、変えない
  - shell に戻ったことを確認する経路（`confirmed_shell_only`）は、中断を判定しない。#579 で変えないと
    決めた範囲なので、本 Issue でも変えない

## インターフェース

公開 CLI、設定、例外の型と文言、`recovery.json` の cause、`pane-metadata.json` の形式は変えない。
変わるのは、`AgentPaneInterruptedError` を送出する条件だけである。

### 入力

- attempt の `terminal.log` と recorder の状態（従来どおり）
- attempt の `prompt.txt` / `verdict.yaml` の path（`_raise_agent_pane_vanished` がすでに受け取っている）
- `CODEX_HOME`（既定 `~/.codex`）の `sessions/**/rollout-*-<UUID>.jsonl`（新しく中断の判定に使う）

### 出力

判定は次の表のとおり。対象は `step.agent == "codex"` で、recorder の状態が `complete`、`terminal.log` を
読める場合に限る（従来どおり。それ以外は中断と判定しない）。

上から順に判定し、最初に当たった行で決める（番号は「方針」の段階）。

| 順 | 条件 | 結果 |
|---|---|---|
| 1 | 中断の後に障害の表示がある、または有無を確かめられない（段階 1） | `CLIExecutionError`（起票する） |
| 2 | 当該 attempt の rollout が決まり、最後のターンイベントが中断である（段階 2〜4） | `AgentPaneInterruptedError`（起票しない） |
| 3 | 当該 attempt の rollout が決まり、最後のターンイベントが中断以外である（同上） | `CLIExecutionError`（起票する） |
| 4 | rollout から判定できない | 現在の画面の判定に従う。中断なら `AgentPaneInterruptedError`、それ以外は `CLIExecutionError` |

1 を最初に置くので、障害の表示があれば、後の 2 と 4 のどちらでも中断にはならない。

### 使用例

```python
# interactive_terminal_herdr.py（疑似コード）
def _agent_was_interrupted(terminal_log, *, prompt_path, verdict_path) -> bool:
    if recorder_state(terminal_log) != "complete": return False
    text = read(terminal_log)            # OSError なら False
    if shows_failure_after_interrupt(text): return False    # 確かめられない場合も True
    by_rollout = codex_rollout_interrupt_outcome(
        text, prompt_path=prompt_path, verdict_path=verdict_path
    )                                    # True / False / None（不明）
    if by_rollout is not None: return by_rollout
    return transcript_ends_with_agent_interrupt(text)
```

## 制約・前提条件

- 判定できないものは起票する側に倒す（#579 の方針）。判定の処理は例外を外に出さない
- rollout の形式を Codex が互換性のある契約として扱うかは確認できていない。中断のイベント名が変わった
  場合は中断と判定できず、起票側に倒れる。開始・完了のイベント名だけが変わると、中断の後の新しいターンを
  見落としうる。Codex が互換のために受け付ける別名（`turn_started` / `turn_complete`）も扱い、このリスクを
  小さくする
- 外部入力なので、rollout の行は Pydantic で検証する（AGENTS.md）。知らないフィールドは無視する
- `interactive_terminal_common.py` は recorder / Herdr / dispatch を import しない（既存の境界テスト）
- `_resolve_abnormal_exit_session()` と `_unique_codex_session_id_from_store()` は変えない。
  `result.json` の session ID の決め方は従来どおりである

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/interactive_terminal_common.py` | 中断後の障害表示の検査と、rollout による判定（終了案内の抽出、rollout の特定、最後のターンイベントの判定）を追加する |
| `kaji_harness/interactive_terminal_herdr.py` | `_terminal_log_ends_with_agent_interrupt()` を上の `_agent_was_interrupted()` に置き換える |
| `kaji_harness/errors.py`、`kaji_harness/recovery/models.py` | `AgentPaneInterruptedError` の docstring と、抑止理由の固定文のうち画面表示の例の部分を、新しい判定に合わせる |
| tests / docs / `CHANGELOG.md` | 「テスト戦略」「影響ドキュメント」のとおり |

`transcript_ends_with_agent_interrupt()` と、その正規表現は変えない。

## 方針

判定は 4 段階で行う。段階 1 で「中断の後に障害で終わっていない」ことを、段階 2〜4 で「この attempt の最後の
ターンが中断で終わった」ことを確かめる。段階 1 は、rollout を使うかどうかによらず必ず行う。

1. **中断の後に障害の表示が無いこと**: 制御文字を除いた `terminal.log` の最初の `■ Conversation interrupted`
   から最後の `Shutting down...` までを「中断後の区間」、そこから再開案内の UUID まで（案内が無ければ末尾まで）を
   「終了後の区間」とする。次のどれかに当たれば、中断と判定しない

   | 条件 | 対象 | 理由 |
   |---|---|---|
   | 中断後の区間を決められない | — | 障害の有無を確かめられない |
   | 中断の通知以外の `■` がある | 両方の区間 | `■` は Codex がエラー項目に付ける印なので、文言によらず障害とみなせる |
   | transient pattern、高確信の sensitive marker、エラーの見出し（`error:`、`ERROR:`、`<Name>Error:`、`fatal:`、`panic:`、`panicked at` など）がある | 両方の区間 | 現在の画面の判定と同じ障害語を使う。差分描画では行頭が失われるので、見出しは行頭に限らず探す。Codex が致命的なエラーで終わるときは、`ERROR: <内容>` の後に正常時と同じ再開案内を出す |
   | 許した形に当たらない行がある | 両方の区間 | 障害語も `■` も無い文を見つける。許す形は下で定める |

   - **区間の始点**: 最初の中断の表示から始める。Codex は履歴を描き直すたびに中断の通知も出す（run
     `260731015744` では 22 回）。最後の通知から始めると、その前に出た障害を見落とす。現在の画面の判定は
     最後の通知から見るので、段階 1 をその前にも必ず通す
   - **中断後の区間で許す行**: 区間を `\n` で分け、次の行だけを許す。中断の前に同じ文が出ていたかどうかは
     使わない。引用と障害の再発を区別できないためである
     - 空行と、入力欄（空白を除くと `›` で始まる行）
     - 中断の通知と、その折り返し。折り返しは、通知の文の終わり（`something went wrong` または
       `report the issue`）か空行までとする。通知と同じ行の前に別の文があれば、その文も 1 行として調べる
     - 履歴の再描画の中の行のうち、空白、`•`、`⚠`、`▸`、罫線の文字のどれかで始まるもの。再描画は、Codex の
       起動時の枠の上端（`╭─`）から次の中断の通知までとする。Codex の項目はこれらの文字か字下げで始まり、
       TUI の外から書かれた文は行頭から始まるので、再描画の途中に障害の文が入っても見つかる
   - **終了後の区間で許す行**: 案内がある場合、`Shutting down...` の行を除き、空行、`Token usage:` の項目、
     `To continue this session, run` だけを許す。案内が無い場合は rollout を使わず、現在の画面の判定が末尾まで
     検査する
   - **通知かどうかの判定**: `■` に続く文字から空白を除き、先頭の 18 文字が `Conversationinterrupted` から文字を
     間引いたものなら、中断の通知とする。差分描画では文字が欠けるためである（`Convrsation interupted`）
   - **`•` と `⚠`**: 記号だけでは障害としない。描き直された会話や、`⚠ weekly 18% left` のような利用枠の案内にも
     付くためである。新しいターンは段階 4 で、capacity の警告は transient pattern で見分ける。改行で分かれた
     画面では、再描画の外にあるこれらの行も、許した形に当たらないので中断としない
   - **使用量の数値**: `Token usage:` の項目は、終了後の区間から除いて検査する。`total=401` などを sensitive
     marker と誤らないためである
2. **終了案内から session を知る**: 制御文字を除いた `terminal.log` の最後の `Shutting down...` より後ろで、
   最初に現れる `codex resume <UUID>` の UUID を採る。無ければ「不明」とする
   - 中断した後に Codex が panic や強制終了で落ちた場合は、案内が出ないので「不明」になる
3. **rollout が当該 attempt のものと一意に決まること**: ファイル名の末尾がその UUID の rollout がちょうど
   1 件あり、更新時刻が `prompt.txt` 以降で、本文に当該 attempt の `prompt.txt` か `verdict.yaml` の
   絶対 path を含む。満たさなければ「不明」とする
   - `_unique_codex_session_id_from_store()` は使わない。kaji を Codex から起動した場合や、別の Codex が
     同じ attempt を調べている場合は、複数の rollout が path を含み、一意に決まらないためである。
     attempt 自身の端末に出た UUID を使えば、この場合も 1 件に決まる
4. **最後のターンイベントが中断であること**: rollout を末尾から読み、最初に現れるターンイベントで決める

   | `event_msg` の `payload.type` | 判定 |
   |---|---|
   | `turn_aborted` で、`reason` が `interrupted`、`error` が無い | 中断 |
   | `turn_aborted` で、上記以外 | 中断でない |
   | `task_started` / `turn_started` / `task_complete` / `turn_complete` | 中断でない |
   | その他のイベント、`event_msg` 以外の行 | 読み飛ばす |

   - ターンイベントより先に、JSON として読めない行や形の違う行が現れたら「不明」とする。書きかけの行が
     新しいターンの開始かもしれないためである
   - 行は `\n` だけで分ける。`str.splitlines()` は、JSON 文字列の中の U+2028 などでも分割してしまう

段階 2〜4 で「不明」になった場合は、現在の画面の判定に従う。

中断の後に新しいターンが失敗した場合は、`task_started` 以降が rollout に残るので段階 4 で「中断でない」
になる。ターンを伴わない障害は rollout に残らないので、段階 1 で端末の表示から見つける。

Codex は `turn_aborted` を書いた直後に rollout の flush を試み、終了案内はその後の終了処理で出す。通常は、
案内が出た時点で中断の記録がファイルにある。flush に失敗して記録が無ければ、段階 4 は「中断」に
ならない。

残るリスク:

- **障害の見落とし**: `■` も障害語も無い障害の文が、改行を伴わずに TUI の表示とつながった場合と、履歴の
  再描画の途中に Codex の項目と同じ形（字下げや `•` など）で入った場合は見落とす。Codex のエラー項目には `■` が
  付き、TUI の外からの出力は通常は改行を伴って行頭から始まるので、許容する
- **余分な起票**: 中断の後も同じ attempt で作業を続け、もう一度中断した場合や、障害語を含む履歴が描き直された
  場合は、起票側に倒れることがある。#579 の方針（確かめられなければ起票する）に従い、許容する

採らなかった案:

- **正規表現を広げる**: 表示が変わるたびに壊れ、障害の表示を中断と誤る危険も増える
- **画面の判定を削除する**: 規則は減るが、rollout を読めない環境で現在できている判定が失われる
- **障害の表示を見つけたら現在の画面の判定に回す**: 障害の後に中断の通知が描き直されると、最後の通知より前の
  障害を見落とす
- **中断の前にも出ていた文を、履歴の再描画とみなして除く**: agent が引用した障害の文が、中断の後に実際に出た
  場合を見落とす
- **rollout のイベントだけで決める**: 中断の後、待機中に Codex が落ちた場合を中断と誤る

試作で確かめた結果（2026-12-26、このマシンの実ログ。最終的な判定の値）:

| 入力 | 現在 | 新しい判定 |
|---|---|---|
| run `261223180033`（0.180.0）、run `261128124134`（0.172.0） | False | True |
| run `260822045554`（0.149.0）、run `260731015744`（0.145.0） | True | True |
| run `261223180033` の rollout の後に、新しいターンの開始 / 失敗したターン / 正常な完了を追加 | False | False |
| 同じ run で、rollout が無い / 末尾の行が壊れている | False | False |
| 同じ run の `terminal.log` で、案内の前に `ERROR: ...` を挿入 / `Shutting down...` 以降を削除 | False | False |
| 同じ run の `Shutting down...` の前に、`error: connection reset by peer`（改行あり / なし）、`■ stream disconnected before completion`、`⚠ Selected model is at capacity.`、改行で区切った障害語の無い文を挿入 | False | False |
| 中断の通知 → 障害（`error: connection reset by peer` / `■ stream disconnected before completion` / capacity の警告 / 障害語の無い文 2 種）→ 中断の通知の再描画 → 旧形式の終了案内。rollout は中断で終わる / 無い | True | False |
| 上と同じ形で、障害が無い | True | True |
| 中断の前に `stream disconnected before completion` の引用があり、中断の通知と空行の後に同じ文が独立した行で出る。その後に、通知の再描画がある / 無い / 枠から始まる履歴の再描画がある。文は、字下げした形と、通知や枠と同じ行につながった形も含む。rollout は中断で終わる / 無い | 再描画があれば True、無ければ False | False |
| 引用だけがあり、中断の後は枠から始まる履歴の再描画だけがある | True | True |
| 0.180.0 / 0.172.0 / 旧形式の `Shutting down...` と再開案内の間に、障害語の無い文を改行で区切って挿入 | False | False |
| Issue には無い run `261204014128`（#583、中断で終わる rollout がある） | False | True |
| run `260822045554` と run `260731015744` の最後の再描画の前に、`error: connection reset`、`■ Connection lost`、障害語の無い文を挿入 | — | False |

さらに、画面の判定の既存テスト（`TestTranscriptEndsWithAgentInterrupt`、30 件）を、「rollout は常に中断で終わる」と
仮定した場合と「rollout が無い」と仮定した場合の両方で、新しい判定に通した。期待値はすべて変わらなかった。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 中断と障害の分け方 | 中断で終わる消失だけを起票の対象外にする | Issue「重要判断」1 行目（#579「期待する動き」第 3 項、「完了条件」第 7 項） | 方針は変えない。判定の表を「出力」に示した |
| 判定に使う情報 | rollout を主、画面の文字列を予備にする | AI の仮定。Issue が「設計で決める」とし、この案を推奨している。内部の判定方法なので後から変えられる。検査先: review-design | rollout が「中断でない」と示す場合は、画面の判定より優先する |
| 根拠が得られない場合の意味 | rollout も画面も中断を示さない場合とする。rollout が無くても、現在の画面の判定が中断を示せば中断とする | AI の仮定。完了条件 3（現在の判定を維持）と 5（根拠が無ければ起票）を両立する読み方。検査先: review-design | Issue の不一致 1〜4 を含む画面で rollout が使えなければ、`dispatch_failure` になる |
| 中断の後に障害で終わっていないことの確認 | 端末の表示を最初の中断の通知から検査し、障害の表示があるか、確かめられなければ、ほかの根拠によらず中断としない | 完了条件 4 の詳細化。検査の項目は AI の仮定で、根拠は Codex 0.180.0 / 0.172.0 のソース、実ログ、既存の負例テスト。検査先: verify-design / review-code | rollout の判定と現在の画面の判定の両方より先に行う |
| rollout の特定 | 端末に出た UUID で探し、更新時刻と attempt の path で確かめる | AI の仮定。根拠は「方針」の段階 3。検査先: review-code | 既存の session ID の解決規則は変えない |

未決の one-way door は無い。公開 CLI、保存形式、cause の値を変えないためである。

## テスト戦略

### 変更タイプ

- 実行時コード変更

### 再現テスト

Issue の不一致 1〜4 を含む `terminal.log` と、`turn_aborted` で終わる rollout を置き、`WorkflowRunner` から
triage まで通すテストを追加する。修正前は `dispatch_failure` になって失敗し、修正後は
`agent_pane_interrupted` になって起票されないことを確かめる。

fixture は実ログの末尾の形から作り、ANSI 制御文字を含める。会話の本文と利用者の情報は含めない。

### Small テスト

- 終了案内の抽出: 0.180.0 と 0.172.0 の形、案内が同じ行に続く古い形から UUID を取れる。
  `Shutting down...` が無い形、案内が無い形では取れない。案内の後のタイトルに別の `codex resume` があっても、
  最初の UUID を採る
- 最後のターンイベントの判定: 「方針」の段階 4 の表の各行。中断の後ろにターン以外のイベント（0.180.0 の
  `item_completed`）が続く形、壊れた末尾行、ターンイベントが無い記録、文字列に U+2028 を含む行
- 中断後の障害表示の検査（「方針」の段階 1）:
  - 障害とする: 表の各行を 1 つずつ加えた形。それぞれ、後ろに中断の通知が描き直された形も確かめる
  - 障害としない: 0.180.0 / 0.172.0 の形、現在判定できている 2 つの形（枠から始まる履歴の再描画、罫線、字下げされた行、
    折り返した通知を含む）、文字が欠けた通知の再描画、`⚠` の利用枠の案内、`total=401` の使用量
- `transcript_ends_with_agent_interrupt()` の既存テストは変えずに通る。そのうち障害を含む負例は、rollout が中断で
  終わる場合と無い場合の最終的な判定にも通し、中断にならないことを確かめる
- 既出の障害文（「方針」の段階 1）: 中断の前に引用された `stream disconnected before completion` が中断の後に
  独立した行で出れば、通知の再描画がある場合、無い場合、履歴全体の再描画がある場合のすべてで障害とする。
  引用を含む履歴の再描画だけなら障害としない。`Shutting down...` の後に出た場合も障害とする

### Medium テスト

- rollout の特定（一時 `CODEX_HOME`）: UUID が一致する rollout が 0 件 / 2 件、`prompt.txt` より古い、attempt の
  path を含まない、読み取りで `OSError` になる場合は「不明」になり、例外を出さない。attempt の path を含む
  別の rollout が同時にあっても、正しい 1 件に決まる
- pane 消失の後処理（`execute_interactive_terminal_herdr`、Herdr CLI は patch）:
  - 中断の通知 → 障害 → 中断の通知の再描画 → 旧形式の終了案内では、rollout が中断で終わっていても、無くても、
    `CLIExecutionError` になる。障害は、障害語を含む文、`■` の項目、障害語の無い文の 3 種で確かめる
  - rollout が「中断でない」と示せば、画面が現在の判定で中断でも `CLIExecutionError` になる
  - recorder の状態が `complete` でない場合と、Codex 以外の agent では、rollout が中断でも中断と判定しない
- runner から triage まで（`tests/test_recovery_agent_pane_interrupted.py`）:

  | 画面 | rollout | 期待 |
  |---|---|---|
  | 0.180.0 の形 / 0.172.0 の形 | `turn_aborted` で終わる | `agent_pane_interrupted`、起票なし |
  | 現在判定できている 2 つの形 | `turn_aborted` で終わる / 無い | `agent_pane_interrupted`、起票なし |
  | 0.180.0 の形 | 中断の後に新しいターン / 失敗したターン / 正常な完了 | `dispatch_failure`、起票あり |
  | 0.180.0 の形で、案内の前に `ERROR:` を挟む | `turn_aborted` で終わる | `dispatch_failure`、起票あり |
  | 0.180.0 の形で、中断と `Shutting down...` の間に `error: connection reset by peer` / `■ stream disconnected before completion` を挟む | `turn_aborted` で終わる | `dispatch_failure`、起票あり |
  | 既存の `test_plain_error_line_after_blank_is_not_interrupt` の形 | `turn_aborted` で終わる | `dispatch_failure`、起票あり |
  | 中断の通知 → `error: connection reset by peer` → 中断の通知の再描画 → 旧形式の終了案内（verify-design の例） | `turn_aborted` で終わる / 無い | `dispatch_failure`、起票あり |
  | 中断の前に引用した障害文が、空行の後に独立した行で出る。その後に通知の再描画がある | `turn_aborted` で終わる / 無い | `dispatch_failure`、起票あり |
  | 同じ形で、通知の再描画が無い | `turn_aborted` で終わる / 無い | `dispatch_failure`、起票あり |
  | 0.180.0 の形 | 無い / 読めない / attempt の path を含まない | `dispatch_failure`、起票あり |

### Large テスト

- 追加しない。実際の Codex を操作者が中断し、Herdr の pane を閉じる操作が必要で、CI では再現できない。
  Codex の出力と記録の形は実ログ由来の fixture で固定し、実機の確認は #601 の再現 A で行う（Issue の
  「ワークフロー完了後の確認項目」のとおり）

コミット前に `make check`、docs の変更に対して `make verify-docs` を実行する。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/cli-guides/failure-recovery.md / .ja.md | あり | `agent_pane_interrupted` の行と、「`terminal.log` が中断で終わっていない場合」の説明を、rollout を主とし、中断の後に障害の表示が無いことを求める条件に直す |
| docs/cli-guides/interactive-terminal-runner.md / .ja.md | あり | 2 つのエラー文言の行の判定条件を直す。異常終了時の session ID の節には、中断の判定がこれとは別に `terminal.log` の UUID を使うことを書き足す |
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に追加する |
| docs/dev/incident-labels.md / .ja.md | なし | 除外理由だけを書いており、判定条件の記載が無い |
| docs/adr/ | なし | 新しい技術の選定が無い |
| docs/ARCHITECTURE.md | なし | 構成を変えない |
| docs/reference/ | なし | API と規約を変えない |
| AGENTS.md | なし | 規約を変えない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #770 | https://github.com/apokamo/kaji/issues/770 | OB / EB、4 つの不一致、完了条件、推奨案 |
| Issue #579 | https://github.com/apokamo/kaji/issues/579 | 中断時は起票しない（「期待する動き」第 3 項）。中断でない消失は起票する（「完了条件」第 7 項） |
| #579 の設計書 | `draft/design/issue-579-fix-herdr-runner-verdict-agent-pane-pane.md` | 判定できない場合は起票側に倒す。shell に戻る経路は変えない |
| 現在の実装 | `kaji_harness/interactive_terminal_common.py`、`kaji_harness/interactive_terminal_herdr.py` | `transcript_ends_with_agent_interrupt()`、`_unique_codex_session_id_from_store()`、`_raise_agent_pane_vanished()` |
| Codex のイベント定義（0.180.0） | https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/protocol/src/protocol.rs | `TurnAbortReason` は `Interrupted` / `Replaced` / `ReviewEnded` / `BudgetLimited`。`TurnAbortedEvent.error` は "Optional error describing why the turn was interrupted."。`#[serde(rename = "task_started", alias = "turn_started")]`、`#[serde(rename = "task_complete", alias = "turn_complete")]` |
| rollout に残すイベント（0.180.0） | https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/rollout/src/policy.rs | `TurnAborted` / `TurnStarted` / `TurnComplete` は保存される。`Error` / `StreamError` / `ShutdownComplete` は保存されない（"Transient, non-durable events."）。このため、rollout だけでは待機中の異常終了を見分けられない |
| 中断の記録と flush（0.180.0） | https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/tasks/mod.rs | `handle_task_abort` は `TurnAborted` を送った直後に `flush_rollout()` を呼ぶ。失敗した場合は警告を出して続ける |
| エラー項目と中断の通知の表示（0.180.0 / 0.172.0） | https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/tui/src/history_cell/notices.rs 、https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/tui/src/history_cell/notices.rs | `new_error_event` はメッセージの前に `■ ` を付ける。`InterruptionNotice` は `■ Conversation interrupted - use /feedback if something went wrong` を出す。`new_warning_event` は `⚠ ` を付ける |
| 終了時の出力（0.180.0 / 0.172.0） | https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/cli/src/main.rs 、https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/cli/src/main.rs | `handle_app_exit` は `ExitReason::Fatal` のとき `eprintln!("ERROR: {message}")` を出し、その後に終了案内も出す。0.172.0 には `format_exit_messages_includes_resume_hint_for_fatal_exit` というテストがある |
| 実ログ（git 管理外。main checkout の `.kaji-artifacts/`） | `601/runs/261223180033/steps/park/attempt-001/terminal.log`、`572/runs/261128124134/steps/review-ready/attempt-001/terminal.log`、`404/runs/260822045554/steps/review-ready/attempt-001/terminal.log`、`391/runs/260731015744/steps/implement/attempt-001/terminal.log` | 4 件とも最後の `Shutting down...` の後に `codex resume <UUID>` があり、間に `ERROR:` は無い。中断後の区間の改行は、前の 2 件が 0、後の 2 件が 43 と 1,170。後の 2 件の改行を含む部分は、中断の通知とその折り返し、入力欄、枠（`╭─`）から次の通知までの履歴の再描画だけだった。末尾の文字列は Issue 本文に引用がある |
| 実際の rollout（git 管理外。`~/.codex/sessions/`） | `2026/12/23/rollout-2026-12-23T18-00-35-01a2a221-86a8-7323-a676-b231698ba212.jsonl`、`2026/11/28/rollout-2026-11-28T12-41-37-01a2203e-8227-74f3-9bb5-8a16655bc684.jsonl`、`2026/08/22/rollout-2026-08-22T04-55-55-01a025e4-edb2-71d3-a17c-864c51aa2c09.jsonl`、`2026/07/31/rollout-2026-07-31T01-57-45-019fb3f5-ea3b-72f3-b7ea-1310da18c980.jsonl` | 最後のターンイベントは 4 件とも `{"type":"turn_aborted","reason":"interrupted"}`。0.180.0 では、その後に `item_completed` が 1 行続く |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時コード変更では S / M / L の観点を定義する |

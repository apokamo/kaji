# Failure Triage / Recovery CLI

Language: [English](failure-recovery.md) | 日本語

failure triage / 自動再開レイヤ（Issue #288）の CLI リファレンス。triage コメントは
有効な provider（`provider.type = "github"`）経由で投稿される。

運用ルール（何が再開可能で何がそうでないか、なぜウェイトを置くのか）は
[workflow guide](../dev/workflow_guide.md) § failure triage と自動再開、config key は
[configuration reference](../reference/configuration.md) § `[execution]` を参照。

## いつ走るか

`kaji run` の workflow process が `ERROR`、または triage 対象の `ABORT` で終了したときに、原因を
分類して証跡を残す。**run directory 作成前の失敗**（config 探索 / workflow validation /
`IssueContext` 解決）は triage しない。根拠となる artifact が存在せず、根拠なしの Issue コメントは
何も投稿しないより悪いためである。

層は 2 つあり、責務は重ならない。

| 層 | 対象 | 時間スケール | 実装 |
|----|------|-------------|------|
| attempt retry | 1 step dispatch 内の transient CLI failure | 数十秒〜数分、in-process | `execute_cli()` |
| run recovery | workflow process の `ERROR` / triage 対象 `ABORT` 終端 | 固定 10 分ウェイト + 新規 `kaji run` | 本ドキュメント |

### Interactive terminal: transcript に埋もれた transient provider error（Issue #296）

`agent_runner = "interactive_terminal"` で Herdr pane の agent が `verdict.yaml` を書かずに終了した
（pane が shell に戻った）場合、kaji は `terminal.log`（kaji の recorder による raw PTY の記録。alternate
screen の出力を含む）の transcript **全文**（末尾 2000 文字に限らない）を走査し、既知の
transient pattern（`"at capacity"` / `"rate limit"` / `"overloaded"` など、`execute_cli()` と
同一の pattern list）を検出する。TUI redraw により transcript は旧来の tail window よりはるかに
大きくなり得るため、1行の provider エラーが深く埋もれる。全文走査でなければ、一時的な capacity
エラーを非復旧対象と誤分類してしまう。

`CLIExecutionError` / `result.json.error` に載せるのは一致した pattern **literal のみ**（例:
`"...transient provider error detected (pattern: 'at capacity')"`）で、transcript の部分文字列は
一切載せない。これにより、同一物理行にある無関係なテキスト（`Token usage:` テレメトリ等）が
classifier / sensitive gate の入力に混入せず、credential-leak gate を誤って発火させない。
ANSI 除去済みの人間向け抜粋・末尾は `pane-metadata.json` の `terminal_diagnostic` キー
（`kind`: `provider_error` / `no_pattern` / `no_log` / `empty`）にのみ保存され、classifier は
これを読まない。

結果として得られる `dispatch_failure` 分類と `--auto-recover` の挙動（candidate → 10 分後に
resume、または auto recovery 無効時は `comment_only`）は、他の transient dispatch failure と
同じルールに従う（以下参照）。

### Interactive terminal: provider error の再送待ち画面で止まった agent（Issue #661）

Herdr pane の Claude の agent が provider error の後に Claude Code の `❯ Resend your message to try again` で
止まったままのとき、runner は `continue` を attempt あたり最大 3 回（`/kaji-watch-triage` と共有）再送し、戻らなければ
step の期限を待たずに早期終了する。早期終了は `CLIExecutionError` で、detail は上と同じ方法で transcript から
作る（`Agent stayed stopped at a provider error after continue resends before writing verdict.yaml; …
transient provider error detected (pattern: 'try again')`）。そのため `dispatch_failure`・
`recoverability_hint = candidate` に分類される。検知の条件・所要時間・共有の `continue-ledger.json` は
[interactive-terminal-runner.ja.md](interactive-terminal-runner.ja.md) の「provider error で止まった agent の
復旧」を参照。

## `kaji run` の option

| flag | default | 意味 |
|------|---------|------|
| `--failure-triage` / `--no-failure-triage` | config（`true`） | 分類・triage コメント投稿・`recovery.json` / `run.log` 記録・stderr サマリ |
| `--auto-recover` / `--no-auto-recover` | config（`false`） | `decision: resume` のとき child run を 1 recovery chain につき 1 回起動する |
| `--recovery-root <run_id>` | — | recovery chain の root run_id（通常は handler が付与する） |
| `--recovery-parent <run_id>` | — | 直接の親 run_id。`--recovery-root` が必須で、単独指定は exit 2 |

precedence は `--agent-runner` と同じ（CLI flag > `.kaji/config.local.toml` > `.kaji/config.toml`）。
`--no-failure-triage` は `auto_recover` も強制的に無効化する（child run を起動する handler 自体が
走らないため）。

```bash
# 1. 通常運用（triage 有効・自動再開 無効が default）
kaji run .kaji/wf/official/dev.yaml 288
# → ERROR 終了時: Issue に triage コメント、recovery.json 保存、stderr にサマリ。exit 3

# 2. 自動再開を opt-in
kaji run .kaji/wf/official/dev.yaml 288 --auto-recover
# → decision: resume なら 10 分後に child run を起動。親の exit code は child のもの

# 3. handler が内部で起動する child run（運用者は通常直接叩かない）
kaji run .kaji/wf/official/dev.yaml 288 --from review-code \
  --recovery-root 260710120000 --recovery-parent 260710120000
```

## `kaji recover`

既に失敗した run の artifact に対して同じ handler を起動する。調査、provider 障害後の triage
レポート再生成、事後的な再開の opt-in に使う。

```
kaji recover <workflow.yaml> <issue> [--run-id <run_id>] [--auto-recover] [--workdir <dir>]
```

- `--run-id` 省略時は `<artifacts_dir>/<issue>/runs/` の最新 run を対象とする。
- 対象 run に `workflow_end` event が無ければ exit 2 で拒否する（実行中 run への誤介入防止）。
- 対象 run の終了 status が `ERROR` / `ABORT` 以外の場合も exit 2。
- `<workflow.yaml>` は再開点の解決と resume command の構築に使う。対象 run と同じ workflow を
  指定する責務は運用者側にある（workflow path は `recovery.json` に記録される）。
- 同じ run に対して再実行しても、既に自動再開を実行した run は `decision: exhausted` になる
  （budget は 1 recovery chain につき 1 回。`recovery.json` と child run dir が判定入力）。
- 本機能の導入**前**に生成された run（`run.log` の `workflow_start` に `schema_version` が無い）
  では、`failure_event` の不在を harness の矛盾と見なさない。bug issue は起票されない。

```bash
kaji recover .kaji/wf/official/dev.yaml 288
kaji recover .kaji/wf/official/dev.yaml 288 --run-id 260710120000
```

### 再開時のプロファイル（Issue #612）

`kaji run` は選んだプロファイルを `runs/<run_id>/profile.json` に残す（プロファイル名・選ばれ方・全 step の
当てはめた後の agent / model / effort）。自動の再開（`kaji recover`、`--retry-failed-step` / `kaji watch` の再試行、
`kaji run-series --resume`）は記録の**プロファイル名だけ**を `--profile` で引き継ぎ、tier の対応は再開の時点の
`.kaji/config.toml` から読む。`profile.json` の無い run と、記録の `profile` が `null` の run は通常の選び方で再開する。
ただし `kaji run-series --resume` の member は、series が起動のときに state へ記録した profile 名を使う（Issue #638。
#638 より前の state には記録が無く、そのときは再開の時点の通常の選び方で決めて記録する）。
存在する `profile.json` を読めない・検証できないときは、ファイルと原因を示して子の run を起動する前に止める（`kaji recover` は
exit 3、失敗時の triage は `not_resumable` を記録、`kaji run-series --resume` は preflight で exit 2、member の再開で exit 3）。
停止した series に `running` のまま残った member は、中断した member と同じく引き継ぐ。Issue が既に closed の member は
再開しない（closed/completed は完了として飛ばし、それ以外の closed は series を止める）ので、その親の記録も
state の記録名も読まず、そこにある使わないプロファイル名で止めることもない。runner は session を resume する前に、
その session を作った agent（`session-state.json` の `session_agents`）が今の対応での step の agent と同じかを確かめ、
違うか記録が無ければ agent を起動する前に `SessionAgentMismatchError` で止める（`session_agent_mismatch` ゲート）。

## `kaji recover --retry-failed-step`（Issue #540）

失敗した run を、kaji 自身が安全ゲートを判定したうえで、失敗した step から 1 回やり直す。
triage の decision は使わないため、triage が `resume` と判定しない失敗（step の timeout より長い
usage limit、OOM kill、provider の一時的なエラー等）もやり直せる。呼び出し側が `kaji run --from` を
組み立てたりゲートを確かめたりする必要はない。

```
kaji recover <workflow.yaml> <issue> --retry-failed-step [--run-id <run_id>] [--workdir <dir>]
```

- `--retry-failed-step` と `--auto-recover` は排他。
- `--run-id` を省くと最新の run を対象にする。`workflow_end` の無い run も、プロセスが生きていないと
  判定できれば（`termination: vanished`。[Run status](run-status.ja.md)）対象になる。その場合の失敗 step は
  開始して終了していない最後の step。
- recovery budget（chain ごとに自動再開 1 回）は適用しない。指定した run が最新の run であることを
  ゲートで求めるため、同じ run のやり直しは 1 回に限られる。recovery child が失敗した run も対象にできる。
- ゲートを通れば、待機なしで child run を前面で起動する:
  `kaji run <workflow> <issue> --from <step> --recovery-root <root> --recovery-parent <run_id>
  --recovery-trigger retry_failed_step`。`resume:` を持つ step は triage と同じく session 生成元の step から
  再開する（保存済み session は破棄）。
- GitHub には書き込まない（Issue コメント・bug Issue・incident なし）。記録は対象 run の `recovery.json`
  （`retries[]`）と `run.log`（`retry_requested` / `retry_refused` / `retry_child_end`）だけ。child run 自体が
  失敗したときの triage は通常の `kaji run` と同じ設定で動き、child は recovery chain の一員なので自動再開は
  `exhausted` になる。

exit code:

| 状況 | exit code |
|------|-----------|
| workflow 不在・不正、config なし、Issue を解決できない、`--run-id` の run dir 不在、flag の同時指定 | `2` |
| 起動前の記録（launch lock・launcher record・`recovery.json` / `run.log`）を書けない、または child を起動できない。何も起動していない | `3` |
| 安全ゲートで拒否。何も起動していない | `4` |
| child run を起動した | child の exit code |

拒否時は stderr に要約 1 行と、拒否したゲートごとの `retry-gate:` 行
（`^retry-gate: (?P<name>[a-z_]+)(?: (?P<detail>.*))?$`）を出す:

```
Error: retry refused by safety gate(s): run_alive, branch_mismatch
retry-gate: run_alive pid=12345 basis=pid_verified
retry-gate: branch_mismatch worktree=feat/9 state=feat/540
```

### 安全ゲート

全ゲートを評価し、拒否したゲートを次の順ですべて列挙する（`concurrent_launch` のときは他を評価せず
それだけを返す）。名前は公開の契約で、`kaji run-series --resume` も同じゲートを使う。

| 名前 | 拒否する条件 |
|------|--------------|
| `concurrent_launch` | 同じ Issue で他の retry / series resume が判定中（Issue の launch lock を取れない） |
| `no_target_run` | Issue に run が無い |
| `newer_run_detected` | 対象 run が最新の run ではない |
| `run_alive` | 対象 run のプロセス（または対象 run を指す launch record）が生きている |
| `liveness_unknown` | 対象 run（または対象 run を指す launch record）の生存を判定できない（記録なし・別ホスト・`/proc` なし） |
| `issue_run_alive` | Issue の他の run、または対象 run を指さない launch record が生きている |
| `issue_liveness_unknown` | 上のいずれも生きていないが、判定できないものがある |
| `run_not_failed` | `ERROR` / `ABORT` 以外で終了した |
| `artifact_unreadable` | 必須の artifact が欠落・破損（読めない・非 UTF-8・JSON 不正、`result.json` は必須 key 欠落・型不正、省略可能な `error` / `synthetic` の型不正も含む。run.log の `workflow_end` / `failure_event` と `session-state.json` の文字列項目の型不正も同様）（run.log、`step_end` のある attempt の `result.json`、`session-state.json`、`recovery-chain.json`、`recovery.json`） |
| `workflow_mismatch` | run の workflow 名が `<workflow.yaml>` と異なる |
| `unknown_failed_step` | 失敗 step を特定できない、または workflow に無い |
| `non_resumable_skill` | 失敗 step か実際の再開先が `kaji-issue-start` / `kaji-i-pr` / `kaji-issue-close` を実行する（`start` で止まった場合は main checkout で `kaji issue start <issue_id>` を再実行する。一致する worktree を検証して再利用し、NOTE と同一の start 報告を重複させない。その後、次の step から再開する） |
| `agent_declared_abort` / `cycle_exhausted` / `user_interrupted` / `ambiguous_worktree_abort` | triage の cause がこれら |
| `sensitive_failure_pattern` | エラー文字列が認証・権限の pattern に一致する |
| `session_agent_mismatch` | 失敗が `SessionAgentMismatchError`（今のプロファイルで、別の agent が作った session か生成元の記録が無い session を resume しようとした。Issue #612）。再試行しても同じ確認で止まるので、`kaji run <workflow> <issue> --from <resume 先の step>` でやり直す |
| `worktree_unavailable` / `branch_mismatch` | `session-state.json` の worktree が無い / branch が異なる |
| `provider_unavailable` | provider を解決できない（triage と共有。retry では通常ゲート前の exit 2 になる） |
| `agent_pane_alive` | 失敗 step の最新 attempt の Herdr pane が kaji 所有で、前景に agent プロセスが残る |
| `agent_pane_unverifiable` | その pane を確認できない（`pane-metadata.json` の破損や `pane_id` / `origin_pane` / `kaji_run` の欠落、Herdr 照会の失敗や所有 token の欠落、生存不明） |

triage の `recoverability_hint` ではやり直しを拒否しない。`kaji_bug_suspected` や `dispatch_failure`
などの cause は通過する。

## exit code

既存の map（`0 = OK` / `1 = ABORT` / `2 = 定義エラー` / `3 = ランタイムエラー`）は不変。

| 状況 | exit code |
|------|-----------|
| `kaji run` で triage のみ（child run 未起動） | 元の失敗の exit code |
| `kaji run` が child run を起動した | child の exit code（chain の最終結果） |
| `kaji recover` で triage 完了（decision 問わず） | `0` |
| `kaji recover` で対象 run 不在 / 進行中 run / flag 不整合 / `requires_provider` 不一致 | `2` |
| `kaji recover` で handler 内部エラー | `3` |
| `kaji recover --retry-failed-step` が安全ゲートで拒否 | `4` |
| `kaji recover --retry-failed-step` が child run を起動した | child の exit code |
| `kaji run` で launch record を書けない（Issue 解決前） | `3` |

## artifact

| パス | 内容 |
|------|------|
| `runs/<run_id>/recovery.json` | `RecoveryDecision`（`schema_version: 1`）。decision 更新のたびに上書き。第1層の `incident_ref` / `incident_action` / `incident_transient_closed` を含む（Issue #304）。incident 記録を抑止した場合は `incident_suppressed` / `incident_suppression_reason`（Issue #322） |
| `runs/<run_id>/recovery-chain.json` | `{root_run_id, parent_run_id}`。recovery child run が起動直後に書く |
| `runs/<run_id>/run.log` | `failure_event` / `recovery_decision` / `recovery_scheduled` / `recovery_attempt_start` / `recovery_attempt_end` / `incident_recorded` / `incident_recording_failed` / `incident_suppressed` |
| `incidents/occurrences.jsonl` | 第1層のローカル occurrence 記録（`<artifacts_dir>` 直下・append-only）。**incident 記録の対象外**（下記）を除く全失敗で必ず 1 行追記。GitHub 起票の成否と無関係（fail-open の受け皿・backfill 元） |
| Issue コメント | 機械生成 triage report（child 起動前）と、自動再開した場合の結果報告 follow-up。第1層のインシデントイシュー本文 / occurrence コメント。kaji-verdict マーカーは付けない（step verdict ではないため） |
| stderr | 既存の終端表示の直後に出る `--- failure triage ---` の数行サマリ |

第1層（インシデント検知・集約）の詳細は [workflow guide](../dev/workflow_guide.md) § 第1層 と
[incident-labels.md](../dev/incident-labels.md) を参照。`incidents/occurrences.jsonl` は triage が
有効な失敗に対して必ず生成され、GitHub provider では加えてインシデントイシューへ集約される。

### incident 記録の対象外（Issue #322 / #403 / #405 / #579）

分類が `user_precondition_error` / `user_interrupted` / `agent_pane_interrupted` /
`agent_declared_abort` / `cycle_exhausted` の失敗は、第1層の記録経路に一切入らない。新規起票も occurrence コメントも
`incidents/occurrences.jsonl` への追記も行わない。調査を要さない既知の原因による終了、
または契約上の正常終端であり、incident 一覧に載せると障害の信号が薄まるため。

| 分類 | 該当ケース | 判定入力 |
|---|---|---|
| `user_precondition_error` | interactive terminal runner を Herdr session 外から起動した（`HerdrSessionRequiredError`）。過去の tmux run の artifact に残る `TmuxSessionRequiredError` も引き続きここに分類する（tmux backend 自体は Issue #515 で削除） | `failure_event.exception_type` の型名 |
| `user_interrupted` | 利用者が `kaji run` を Ctrl-C で中断した | `failure_event.kind == "interrupted"` |
| `agent_pane_interrupted` | verdict 待ちのあいだに Herdr の agent pane が消え（`pane get` で確認）、Codex の agent が中断で終わっている（[判定の条件](#中断の判定issue-770)） | `failure_event.exception_type` の型名 `AgentPaneInterruptedError` |
| `agent_declared_abort` | agent が正規の ABORT verdict を返した（安全停止・手動確認要求） | `failure_event.kind == "agent_abort"` |
| `cycle_exhausted` | cycle が `max_iterations` に到達した（安全弁の正常作動） | `failure_event.kind == "cycle_exhausted"` |

いずれも判定は run.log の構造化 `failure_event` で行い、エラーメッセージの文字列一致には
依存しない。backend CLI 未インストール・version 不足・その他の `CLINotFoundError` は
従来どおり incident 記録の対象。

`agent_declared_abort` / `cycle_exhausted` は例外を伴わない終端のため、識別署名の
canonical input が常に空になり、fingerprint が cause ごとの定数へ退化する。`cause` 自体は
照合キーに含まれるため、この 2 cause 同士が混ざることはない。除外しない場合、同じ cause
内で対象 step や実際の停止理由が異なる安全停止が、cause ごとに 1 つの incident イシューへ
誤って集約される（Issue #405）。

利用者が `kaji run` を Ctrl-C で止めた場合（`user_interrupted`）、run は
`workflow_end status=ERROR` として終端され、`kaji recover` の triage 対象として選択できる。
decision は `comment_only` で、自動再開はしない。中断時の証跡は run レベルに残り、
進行中 attempt の `result.json` は作らない。interactive terminal runner は pane を残し、
その `pane_id` を triage コメントの根拠一覧に出す
（[interactive terminal runner ガイド](./interactive-terminal-runner.ja.md) § session 継続）。

`agent_pane_interrupted` の decision も `comment_only` で、自動再開はしない。ただし
`user_interrupted` と違い、`kaji recover --retry-failed-step` / `kaji run-series --resume` を
cause を理由に拒否しない（上の安全ゲートの表に入らない。worktree・branch・生存中の run・
sensitive pattern 等の他のゲートは従来どおり働く）。agent の pane が消えても、中断で終わったと
確かめられない場合は、従来どおり `dispatch_failure` として incident 記録の対象になる。
孤児 pane として提示するのは `result.json` を持たない進行中 attempt の `pane-metadata.json`
だけで、完了済み attempt の pane（cleanup 済み）は採用しない。新 attempt 作成前に割り込むと
最新 attempt が直前の完了済み attempt になるため、この判別がないと殺し済み pane を
孤児と誤報する。

#### 中断の判定（Issue #770）

Codex の step の pane が消えたとき、kaji は次の順に調べる。判定するのは recorder が `terminal.log` を
書き終えている場合（state が `complete`）だけで、それ以外は中断としない。

1. **中断の後に障害の表示が無いこと**: `terminal.log` の最初の `■ Conversation interrupted` から再開案内
   までに、エラー項目（`■`）、エラーの見出し（`error:`・`ERROR:` など）、既知の provider error や認証の
   marker、Codex の通常の画面に当たらない独立した行が無い。どれかがあるか、区間を決められなければ、
   以降の結果によらず中断としない。
2. **Codex のセッション記録（rollout）**: 最後の `Shutting down...` の後にある `codex resume <UUID>` の案内から
   UUID を取り、`CODEX_HOME/sessions`（既定は `~/.codex/sessions`）でその UUID の rollout を読む。rollout は、
   その UUID のものが 1 件だけで、`prompt.txt` 以降に更新され、当該 attempt の `prompt.txt` か
   `verdict.yaml` の path を含む必要がある。最後のターンイベントが `turn_aborted`（`reason: interrupted`、
   `error` なし）のときだけ中断とする。
3. **画面の末尾**: rollout が無い・読めない・判定できない場合だけ使う。`terminal.log` が
   `■ Conversation interrupted` → `Shutting down...`（その後の `Token usage:` / `codex resume` の案内を含む）で
   終わっていれば中断とする。最近の Codex（0.172.0 と 0.180.0 で確認）の終了画面はこの形に当たらないので、
   使える rollout が無ければ `dispatch_failure` として記録する。

抑止した場合も、console のエラー表示・run artifact・発生元 Issue への triage コメントは
維持される。抑止の事実と理由は `run.log` の `incident_suppressed` event（`cause` /
`exception_type` / `failed_step` / `reason`）と `recovery.json` の `incident_suppressed` /
`incident_suppression_reason` から確認できる。

stderr サマリの `comment:` 行は `Comment.ref` をそのまま表示する。GitHub provider では作成コメント
URL、取得不能時は `n/a`。

## 関連ドキュメント

- [workflow guide](../dev/workflow_guide.md) — 運用ルール、自動再開しないケース
- [configuration reference](../reference/configuration.md) — `[execution] failure_triage` / `auto_recover`
- [ARCHITECTURE](../ARCHITECTURE.md) — recovery layer と `kaji_harness/recovery/` package

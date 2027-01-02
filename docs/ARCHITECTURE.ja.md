# Architecture: kaji_harness (V7)

[English](ARCHITECTURE.md)（英語正本）

**Version**: 7.0.0
**Last Updated**: 2026-03-09
**ADR**: [ADR 003: CLI スキルハーネスへの転換](adr/003-skill-harness-architecture.md)

---

## 概要

**kaji_harness** は、Claude Code / Codex / Antigravity CLI のスキルをワークフロー YAML に従って実行する軽量ハーネス。

```
┌─────────────────────────────────────────────────┐
│  ハーネス (kaji_harness/)                         │
│  ワークフロー YAML を解釈し、CLI を順次呼び出す  │
├─────────────────────────────────────────────────┤
│  スキル (.claude/skills/, .agents/skills/)       │
│  各ステップの実作業プロンプト。CLI がロード      │
├─────────────────────────────────────────────────┤
│  CLI (Claude Code / Codex / Antigravity)         │
│  スキルをロードし、PJ コンテキストで実行         │
└─────────────────────────────────────────────────┘
```

**設計原則**: ハーネスは「何をどの順で実行するか」だけを制御する。スキルのロード・PJ ドキュメント参照・ツール呼び出しは CLI に委譲。

---

## 3層アーキテクチャ

### Layer 1: ワークフロー定義（YAML）

`.kaji/wf/official/**/*.yaml`（kaji 公式提供）と `.kaji/wf/custom/**/*.yaml`（リポジトリ固有）に宣言的に記述。ステップ・遷移条件・サイクル・execution policy を定義する。

実例: `.kaji/wf/official/dev.yaml` の step 列は次のとおり（design / code 双方が review → fix → verify の cycle を持ち、PR 作成後も review-poll → pr-fix / pr-verify cycle で収束させる。各 cycle は `max_iterations` 超過で ABORT）。

```
design → review-design → (fix-design → verify-design) → baseline → implement
       → review-code → (fix-code → verify-code) → pr
       → review-poll → (pr-fix → pr-verify) → close → end
```

PR 作成後は `review-poll` が codex auto-review を監視し、指摘があれば `pr-fix` / `pr-verify` cycle（`max_iterations: 3` / `on_exhaust: ABORT`）で収束させてから `close`（merge + cleanup）まで自動で進む。auto-review が走らない環境では `kaji-review` skill（codex agent）への fallback、または `/kaji-pr-fix` / `/kaji-pr-verify` の手動起動で収束させる。

参考: [ワークフロー定義マニュアル](dev/workflow-authoring.md)

### Layer 2: スキル入出力契約

ハーネスとスキル間のインターフェース。

- **入力**: ハーネスがプロンプトに注入するコンテキスト変数（issue_id, issue_ref, step_id, previous_verdict など）
- **出力**: verdict ブロック（`---VERDICT---` / `---END_VERDICT---` で囲まれた YAML）。strict な出力契約であり、ハーネス側のフォールバックは後述の「Verdict 判定機構」を参照

参考: [スキル作成マニュアル](dev/skill-authoring.md)

### Layer 3: スキル本体

`.kaji/config.toml` の `paths.skill_dir` で設定されたカノニカルディレクトリ配下の `<name>/SKILL.md`。`skill_dir` の基準は、step の `workdir` によらず project root（`.kaji/config.toml` のあるディレクトリ）である。preflight はそこにファイルがあることを検査し、step の prompt は同じ場所を絶対パスで agent に示す。agent の CLI が自動で読み込む skill はこれとは別で、CLI の cwd（step の `workdir`）を起点に探される。他エージェント用ディレクトリ（例: `.agents/skills/`）はカノニカルディレクトリへのシンボリックリンクとして構成する。codex step では、workdir から Git repo root まで（両端を含む。Git repo 外では workdir 直下のみ）のいずれかの階層に `.agents/skills/<skill>/SKILL.md` があることを preflight が必須検証し、欠けていれば Codex を起動する前にエラーで止める（#408 / #489）。

kaji 標準スキルセット（`.claude/skills/` 実体、計 22 種）はライフサイクル順に次の category に整理される。

| Category | スキル |
|----------|--------|
| Lifecycle | `kaji-issue-create`, `kaji-issue-start`, `kaji-issue-close` |
| Ready gate（全 workflow 共通） | `kaji-issue-review-ready`, `kaji-issue-fix-ready` |
| Design cycle | `kaji-issue-design`, `kaji-issue-review-design`, `kaji-issue-fix-design`, `kaji-issue-verify-design` |
| Implement cycle | `kaji-issue-implement`, `kaji-issue-review-code`, `kaji-issue-fix-code`, `kaji-issue-verify-code` |
| Docs cycle | `kaji-i-doc-update`, `kaji-i-doc-review`, `kaji-i-doc-fix`, `kaji-i-doc-verify` |
| Final check (docs-only) | `kaji-i-doc-final-check` |
| PR | `kaji-i-pr` |
| PR レビュー後サイクル | `kaji-pr-fix`, `kaji-pr-verify` |
| その他 | `kaji-run-verify` |

---

## パッケージ構成

```
kaji_harness/
  __init__.py
  errors.py       # エラー階層 (ConfigNotFoundError / SyncError 等) — foundation
  fsio.py         # atomic write helper (atomic_write / atomic_write_new / atomic_publish_new) — foundation
  gh.py           # `gh` を起動する唯一の場所 (run_gh)。時間制限と、呼び出し側が指定した 1 回のやり直し — provider (#783)
  design_dir.py   # [paths].design_dir の規約 (LEGACY_DESIGN_DIR) と lexical 検証 — foundation (#397)
  agents.py       # agent capability registry — foundation
  deadline.py     # attempt の hard deadline (AttemptDeadline)。prompt 表示と runner backend の単一計算元 — foundation (#421)
  baseline.py     # pytest baseline artifact schema・分類・3タプル比較・scope 評価
  pytest_baseline_plugin.py  # lossless pytest report を生成する内部 plugin
  config.py       # .kaji/config.toml 探索・パース (KajiConfig, PathsConfig, ExecutionConfig)
  models.py       # データクラス: Workflow, Step, CycleDefinition, Verdict, CLIResult
  workflow.py     # YAML パーサ & バリデータ
  distribution/   # wheel / sdist に同梱する公式資材 (Issue #670)。葉: errors.py と pydantic だけを import
    __init__.py   # load_bundle(): インストール済みの data/ (index.json + files/ + profiles.toml) を読みハッシュを照合
    _builder.py   # allowlist の検証、plan_bundle / check_sources / write_bundle (保守者と setup.py 用)
    allowlist.toml  # 配る workflow / skill / agent / docs / プロファイルを決める唯一の一覧
  verdict.py      # Verdict パーサ (3段階フォールバック) と round-trip 保証付き直列化 (dump_verdict_yaml)
  verdict_history.py  # `kaji issue read-verdicts` の規則。step が読む過去の判定を選ぶ（Issue #720）。`kaji issue create-pr` と `--for review` が使う合格した版も選ぶ（Issue #800 / #812）
  issue_markdown.py  # Issue 本文の行の分類と、完了条件の見出しの認識 — foundation（Issue #800）
  completion_criteria.py  # 完了条件の抜き出し、digest、チェック欄の更新（Issue #800）
  verdict_publish.py  # agent step の verdict 公開契約と `kaji verdict publish` 本体 (#568)
  adapters.py     # CLI イベントアダプタ (Claude/Codex/Antigravity)
  cli.py          # CLI 引数構築 & サブプロセス実行
  prompt.py       # プロンプトビルダー
  skill.py        # スキル存在確認 & パストラバーサル防御 (config.paths.skill_dir ベース)
  state.py        # セッション状態永続化 (artifacts_dir ベース)
  artifacts.py    # artifacts_dir 解決
  worktree_discovery.py  # worktree / branch 探索
  pull_request_target.py  # 工程が扱う PR の唯一の決め方。harness・review-poll・`kaji issue resolve-pr`・`kaji close merge` が使う (#816)
  logger.py       # JSONL 構造化ログ
  runner.py       # WorkflowRunner (自動遷移・サイクル管理)
  scripts/baseline_precheck.py  # agentless baseline measure / evaluate / compare entrypoint
  issue_start.py  # kaji-issue-start の worktree 構築本体（fetch / 照合 / 作成・再利用判定 / symlink / NOTE / 報告）(#569)
  scripts/issue_start.py  # kaji-issue-start の exec_script / `kaji issue start` 共通 entry (#569)
  series/         # ordered Issue series の schema / state / lock / runner / generator
  providers/      # Issue provider 抽象 (GitHub) — foundation のみに依存
    __init__.py   # facade。__all__ が package の public API を宣言する
    base.py       # IssueProvider Protocol
    models.py     # Issue / Comment / Label / IssueContext / PRContext
    github.py     # GitHubProvider (gh CLI 委譲)
    context.py    # branch / worktree / design path / issue ref / NOTE 本文の決定的合成
    markers.py    # kaji-verdict marker の文法・生成・解析 / optional flag 解決
    _mappings.py  # label → branch_prefix mapping (private。facade 経由で公開)
    _worktree.py  # main worktree 解決 (private。facade 経由で公開)
  commands/       # kaji CLI subcommand dispatcher の実体 (Issue #283/#286 で分割・分離。verdict.py は #568)
  cli_main.py     # console entry point `kaji` / `python -m` 専用 (#284 で互換 shim 撤去)
  runstate/       # run の生存・最新 run・失敗 step・必須 artifact の事実 (Issue #540)
  watch/          # series の監視 `kaji watch`（opt-in の `[watch]`。runstate は query だけを使う。Issue #543）
  recovery/       # failure triage / recovery handler (Issue #288)
    models.py     # RecoveryDecision / FailureClassification / 定数 (budget, wait, denylist)
    snapshot.py   # 失敗 run の artifact / state / git state 収集
    classify.py   # cause 軸の分類 (純関数)
    gates.py      # retry / series resume の安全ゲート・RetryPlanner・RetryRecorder (Issue #540)
    report.py     # triage コメント / stderr サマリ生成 (純関数)
    handler.py    # decision planner (純関数) + orchestrator
    target.py     # recover 対象 IssueContext / run の選択・検証
```

### 層の依存方向（Issue #285 / ADR 009）

依存は下位層から上位層へ向かってはならない。

```
[foundation]  errors.py / fsio.py / design_dir.py / deadline.py / issue_markdown.py ← kaji_harness 内部依存ゼロ
      ▲
[provider]    providers/ / gh.py             ← foundation のみに依存
      ▲
[application] state.py / artifacts.py / worktree_discovery.py / runner.py / series/ …
      ▲
[command]     commands/
      ▲
[shim]        cli_main.py                    （entrypoint のみ。#284 で re-export 撤去）
```

`gh` は `gh.run_gh` だけで起動し、呼び出しの用途（`GhCall`）を必ず指定する。ここで時間制限が付くので、`gh` が返らなくても
工程や `kaji watch` は止まらない（Issue #783）。`kaji_harness/` のほかの場所で `gh` を起動していないことは、
[`tests/test_gh.py`](../tests/test_gh.py) が検査する。

private module（`_*.py`）を package 外から読むことは禁止し、外部公開が必要なら `__init__.py`
facade の `__all__` に必要最小限のシンボルだけを載せる。private 境界は
[`tests/test_private_imports.py`](../tests/test_private_imports.py)、runtime 層方向と module 分類の
完全性は [`tests/test_layer_imports.py`](../tests/test_layer_imports.py) が `make check` で
機械的に強制する。規則の全文は [ADR 009](adr/009-module-boundary-private-import.md) を参照。

`distribution/` は application に分類するが葉である: import するのは `errors.py`・pydantic・標準ライブラリだけ
（`setup.py` のビルドフックが隔離ビルド環境で import する）。これを import するのは `repo_init/`（application）だけで、
`repo_init/` を import するのは `commands/init.py`・`commands/update.py`・`doctor/` だけ（`doctor/` は純粋な
`labels` / `manifest` / `remotes` だけを使い、`distribution/` も `repo_init.shared` も import しない）。
そのため設定・プロファイル・workflow・preflight・実行・再開・`kaji doctor` は、同梱の初期化専用プロファイル雛形を読めない
（ADR 014 の改訂）。読めるのは `kaji init` だけ（`kaji update` は同梱ファイルと skill 名だけを読み、プロファイル雛形は読まない）。両方向を `tests/test_layer_imports.py` で固定する。選び方の手順: [dev/distribution.ja.md](dev/distribution.ja.md)。

### 失敗リカバリの層構造（Issue #288）

失敗への対処は 2 層に分離され、時間スケールと責務が重ならない。

| 層 | 対象 | 時間スケール | 実装 |
|----|------|-------------|------|
| **attempt retry** | 1 step dispatch 内の transient CLI failure | 数十秒〜数分、in-process | `cli.py` `execute_cli()`（`_MAX_RETRIES` / `_TRANSIENT_PATTERNS`） |
| **run recovery** | workflow process の `ERROR` / triage 対象 `ABORT` 終端 | 固定 10 分ウェイト + 新規 `kaji run`、1 chain 1 回 | `recovery/` package（`cmd_run` 終端 / `kaji recover` から起動） |

transient 判定は `cli.is_transient_error_text()` を単一情報源として両層が共有する。
runner は失敗の構造化記録（`run.log` の `failure_event` / `result.json` の `synthetic`）だけを担い、
分類・判定・副作用は CLI 層の handler が持つ。運用ルールは
[`docs/dev/workflow_guide.md`](dev/workflow_guide.md) を参照。

---

## データフロー

```
WorkflowRunner.run()
  │
  ├─ preflight_workflow(workflow)        # 共通 L2/L3 validation + skill metadata 解決
  │
  ├─ SessionState.load_or_create()      # issue-scoped な状態をロード
  │
  └─ while current_step != "end":
       │
       ├─ load_skill_metadata(step.skill)  # skill-step のみ。exec-step は skip
       │                                   # （frontmatter `exec_script` を解決）
       │
       ├─ if step.exec:                    # ── exec 経路（決定論的 dispatch・Issue #205） ──
       │   │
       │   ├─ execute_exec(argv=step.exec) # 任意 argv を shell=False で subprocess 実行
       │   │   └─ context env 注入 (KAJI_ISSUE_ID 等)
       │   │
       │   └─ parse_verdict(stdout, ai_formatter=None)  # AI fallback を使わない
       │
       │  elif metadata.exec_script:        # ── exec_script 経路（決定論的 dispatch） ──
       │   │
       │   ├─ execute_script(module=...)  # `python -m <module>` を subprocess 実行
       │   │   └─ context env 注入 (KAJI_ISSUE_ID 等)
       │   │
       │   └─ parse_verdict(stdout, ai_formatter=None)  # AI fallback を使わない
       │
       │  else:                            # ── agent 経路（既存・LLM dispatch） ──
       │   │
       │   ├─ build_prompt(step, state)   # コンテキスト変数を注入
       │   │
       │   ├─ if config.execution.agent_runner == "interactive_terminal":
       │   │     execute_interactive_terminal(step, prompt_path, verdict_path, ...)
       │   │       # Herdr pane 上で通常 CLI を起動し verdict.yaml を polling（Issue #224 / #396 / #515）
       │   │   else:
       │   │     execute_cli(step, prompt)   # 既存 headless CLI をサブプロセスで実行
       │   │       └─ CLIEventAdapter         # stream-json → text/session_id/cost に変換
       │   │
       │   └─ parse_verdict(output)       # 3段階フォールバック（AI Formatter 含む）
       │
       ├─ logger.log_step_{start,end}(..., dispatch="exec"|"exec_script"|"agent")
       │
       ├─ state.record_step()             # 状態を永続化
       │
       └─ next_step = step.on[verdict]    # 遷移先を決定
```

決定論 dispatch は 2 経路ある。workflow.yaml の `exec:` step（任意 argv・Issue #205）と、
`exec_script` frontmatter を持つ skill（`python -m <module>`・Issue #204。例: `kaji-review-poll`、
`kaji-issue-start` → `kaji_harness.scripts.issue_start`・Issue #569）。どちらも LLM を
起動せず subprocess で実行され、AI formatter fallback を呼ばない。RunLogger は agent / exec /
exec_script の 3 経路を `dispatch` field で区別する。詳細は
[ロギング規約](./reference/python/logging.md) を参照。

#### observability 2 層（機械可読ログ ↔ 起動コンソール progress）

kaji のログは責務の異なる 2 層に分かれる（Issue #235）。**機械可読ログ** は `RunLogger`
（`logger.py`）が `run.log` へ JSONL で書く実行記録で、プログラムが解析する正本。一方
**起動コンソール progress** は `console_log.py` が設定する stdlib `logging`（`kaji.*` 名前空間）で、
`kaji run` を叩いた起動コンソールに日時付き `[kaji]` 行（workflow / step / verdict / transition、
および exec step の `[review-poll]` heartbeat）を人間向けに時系列表示する（`INFO` 以下 stdout /
`WARNING` 以上 stderr、`--log-level` で閾値制御）。後者は `RunLogger` の JSONL 契約に影響しない
別系統であり、`run.log` には混入しない。

### Runner backend dispatch（headless ↔ interactive_terminal）

agent 経路の起動 backend は repository config の `[execution] agent_runner`（または
`kaji run --agent-runner`）で選ぶ（Issue #224）。

- **`headless`（既定）**: `execute_cli()` が `claude -p --output-format stream-json` /
  `codex exec --json` / `agy -p` を起動する。prompt は argv で渡し、子 CLI の stdin は
  `/dev/null` に固定する（kaji の stdin を継承しない。Issue #494）。
  Antigravity の stdout は JSONL decode せず plain text 全行を保持する。
- **`interactive_terminal`**: `execute_interactive_terminal()` が Herdr pane 上で通常の対話 `claude` /
  `codex` / `agy -i` を起動する（`[execution].interactive_terminal_backend` は `herdr` のみ受理。tmux backend は
  Issue #515 で削除）。初回は origin の右、2枚目以降は右列内で下方向に分割し、kaji 管理 agent pane を右列に
  最大2枚まで維持し（Issue #238）、stdout を読まずに attempt directory の `verdict.yaml` を polling する。
  完了判定は artifact-primary 経路（Issue #220）に完全に乗る。`HERDR_ENV=1` / `HERDR_PANE_ID` と
  Herdr >= 0.8.2 を必須にし、CLI JSON response 由来 pane ID と source-scoped ownership token を使う。
  `interactive_terminal_close_on_verdict` は verdict 後の所有 pane cleanup を制御する。agent は kaji 所有の
  PTY recorder（`interactive_terminal_recorder.py`）経由で起動し、`terminal.log` に raw PTY byte を記録する。
  記録方式と記録状態（`transcript_kind` / `transcript_recorder_state` / `transcript_truncated` など）は
  `pane-metadata.json` へ記録する（[ADR 007](./adr/007-interactive-terminal-runner.md) v5）。

`interactive_terminal` のモジュール構成（Issue #474 / #515）: 公開入口 `execute_interactive_terminal()` は
`interactive_terminal.py` に置き、`deadline_monotonic` を含む引数をそのまま `interactive_terminal_herdr.py`
（Herdr 実装）へ渡す。wrapper の引数・環境変数組み立て、Codex session 解決、異常終了時の session 解決、
terminal 診断は `interactive_terminal_common.py` に集約する（依存方向は `interactive_terminal` → `_herdr` →
`_common`）。`interactive_terminal_recorder.py` は pane 内で `python -I <path>` として path 起動されるため
標準ライブラリだけに依存し、kaji の module を import しない。

設定方法と手動検証手順は
[Interactive Terminal Runner ガイド](./cli-guides/interactive-terminal-runner.md) を参照。
技術選定の経緯は [ADR 007](./adr/007-interactive-terminal-runner.md)。

#### pane 早期終了時の transient error 診断（Issue #296）

pane が `verdict.yaml` を書かずに終了した場合、`_terminal_exit_detail()` は
`extract_terminal_diagnostic()` で transcript **全文**（tail 2000 文字に限らない）を
ANSI/制御除去した上で `cli.find_transient_pattern()`（`_TRANSIENT_PATTERNS` 単一情報源、
attempt retry / run recovery と共有）を走査する。TUI redraw で肥大した transcript でも
中盤〜先頭にある provider エラー（例: `"at capacity"`）を取りこぼさない。

`CLIExecutionError` / `result.json.error` に載せるのは **一致した pattern literal のみ**
（例: `"...transient provider error detected (pattern: 'at capacity')"`）で、transcript の
部分文字列は一切載せない。これにより `recovery/handler.py` の sensitive gate
（`\btoken\b` 等）が同一物理行にある `Token usage:` のようなノイズへ誤発火することを
構造的に避ける。ANSI 除去済みの人間向け抜粋・末尾（`Token usage` を含みうる）は
classifier / sensitive gate が読まない `pane-metadata.json` の `terminal_diagnostic`
キーにのみ保存される。`kind` は `"provider_error"` / `"no_pattern"` / `"no_log"` /
`"empty"` の4値で、provider 側の一時障害と kaji 側の診断抽出失敗を区別する。
`recovery/classify.py` / `recovery/handler.py` はこの焦点化により無改修で
`recoverability_hint: candidate` を成立させる。

---

## Verdict 判定機構

### verdict source 解決順（artifact → comment → stdout）

Issue #220 以降、runner は各 step dispatch ごとに verdict を以下の順で解決する（`resolve_verdict()`）。

```
resolve_verdict(attempt_dir, full_output, valid_statuses, attempt_started_at, step_id, comment_loader, ai_formatter)
  │
  ├─ 1. artifact: attempt_dir/verdict.yaml が存在 → load_verdict_yaml（pure YAML）
  │       存在するが壊れている → fail-loud（comment / stdout へ落ちない）。source="artifact"
  │
  ├─ 2. comment: artifact 不在時のみ comment_loader() を遅延呼び出し
  │       created_at >= attempt_started_at かつ 1 行目 marker が別 step を指さない
  │       作業報告コメントのみを newest-first で走査し、
  │       末尾の ---VERDICT--- block を採用。source="comment"
  │       provider 取得失敗は WARN して stdout へ fallthrough
  │
  └─ 3. stdout: full_output に対する 3 段階フォールバック（後述）。source="stdout"
```

- **artifact primary**: 解決対象は常に「今 dispatch した attempt の dir」であり、`verdict.yaml` が存在すれば comment / stdout は **見ない**。stale comment が fresh artifact を上書きしない核心の不変条件。
- **comment fallback の attempt scoping**: `attempt_started_at`（dispatch 直前に harness が記録するローカル時刻）を下限に、`created_at >= attempt_started_at` のコメントのみ対象にする。retry / resume で当該 attempt が verdict を出さなかった場合に、前 attempt の作業報告コメントを誤採用しない。下限を満たすコメントが無ければ古いコメントを拾わず stdout / `VerdictNotFound` へ落とす（false verdict より解決失敗を優先する fail-safe）。
- **comment fallback の step scoping（Issue #449）**: 時刻条件を満たすコメントのうち、body 1 行目の `<!-- kaji-verdict: step=... -->` marker が別 step を指すもの、および marker 風だが文法外のものは候補から除外する（フィルタは newest-first 走査の前に適用）。marker 無しのコメントは後方互換で候補に残す。秒精度の `created_at` では同一秒の前 step コメントと自 step コメントを時刻だけでは区別できないため、この step scoping で補う。
- **exec / exec_script step は comment fallback を行わない（Issue #449）**: runner は script-like step に `comment_loader=None` を渡す。verdict の正本は stdout と `KAJI_VERDICT_PATH`（artifact）のみで、他 step の作業報告コメントが採用されることはない。
- **source != "artifact" の正規化保存**: comment / stdout で解決した場合、harness は同じ verdict を `attempt_dir/verdict.yaml` へ正規化保存する（`dump_verdict_yaml` + `fsio.atomic_write`。Issue #568）。未移行スキルが stdout しか出さなくても attempt 単位の `verdict.yaml` が必ず残る。解決経路は `run.log` の `verdict_source` イベントに記録される。
- **agent 側の書き込み順**: 上記は harness の解決順であり、agent / script の書き込み順とは別概念。interactive terminal runner では `verdict.yaml` の出現が次 step への完了トリガになるため、作業報告 Issue comment など当該 step の外部副作用を完了してから最後に `verdict.yaml` を公開する。
- **agent step の公開経路（Issue #568）**: agent は `verdict.yaml` を手書きせず、`kaji verdict publish --status= --reason= --evidence= [--suggestion=]` で公開する。runner は agent 起動前に `attempt_dir/verdict-contract.json`（`schema_version` / `issue_id` / `run_id` / `step_id` / `attempt` / `verdict_path` / `valid_statuses` = `step.on` のキー）を `fsio.atomic_write` で書き、その絶対パスを env `KAJI_VERDICT_CONTRACT` で agent プロセスへ渡す（headless は `execute_cli(env=...)`、Herdr は wrapper の `env K=V` prefix。exec / exec_script には渡さない）。`verdict_publish.publish_agent_verdict` は (1) 契約の Pydantic 検証・`verdict_path` が契約と同じ dir・`result.json` 不在・`verdict.yaml` 不在を確認し（違反は exit 2）、(2) strip と YAML 禁止制御文字の `U+FFFD` 置換で正規化し、(3) status ∈ `valid_statuses`・reason / evidence 非空・ABORT / BACK* の suggestion 非空を検証し（違反は exit 1。`verdict.yaml` は作らず同じ attempt で訂正できる）、(4) `dump_verdict_yaml` で既存 parser に読み戻して一致する pure YAML を作り（可読形式 → 不一致なら `allow_unicode=False` → それでも不一致なら exit 3）、(5) `fsio.atomic_publish_new`（同じ dir の `.verdict.yaml.<random>.tmp` に write + fsync → `os.link` → 一時ファイル削除）で上書きせず公開する。`os.link` の成功が確定点で、以降の一時ファイル削除失敗は警告（exit 0）にとどめる。`verdict.yaml` の schema・解決順・壊れた artifact の fail-loud は変えず、手書き artifact もこれまでどおり読む。

artifact / log の layout は attempt 単位（`runs/<run_id>/steps/<step_id>/attempt-NNN/`、詳細は § 実行アーティファクトの layout）。

### stdout フォールバック戦略

エージェント stdout から verdict を抽出する 3 段階フォールバック。V5/V6 の運用知見に基づく設計であり、V7 で復元（#77）。上記解決順の Step 3（stdout 経路）にあたる。

### フォールバック戦略

```
parse_verdict(output, valid_statuses, ai_formatter)
  │
  ├─ Step 1: Strict Parse
  │   └─ ---VERDICT--- / ---END_VERDICT--- 厳密一致 + YAML パース
  │
  ├─ Step 2a: Relaxed Delimiter + YAML
  │   └─ 大文字小文字・空白・アンダースコア揺れを許容した delimiter + YAML パース
  │
  ├─ Step 2b: Key-Value Pattern Extraction
  │   └─ delimiter なしの KV 形式（Result: PASS, Status: PASS, ステータス: PASS 等）
  │   └─ status は valid_statuses で動的に制約（誤検出防止）
  │   └─ reason + evidence が両方取れない場合は Step 3 へ
  │
  └─ Step 3: AI Formatter Retry（ai_formatter 提供 **かつ** delimiter 抽出済み時のみ）
      └─ 入力ゲート: Step 1 / 2a で `---VERDICT---` delimiter（strict / relaxed）が
         一切抽出できなかった場合は Step 3 を起動せず `VerdictNotFound` を raise
         （AI が自然言語進捗報告から PASS を捏造する経路を構造的に閉じる。Issue #193）
      └─ raw output を 8000 文字に head+tail 切り詰め
      └─ エージェント CLI で正規フォーマットへ再整形
      └─ 再整形結果を Step 1 → 2a → 2b で再パース
      └─ 最大 2 回リトライ（各リトライでエージェント API コスト発生）
      └─ formatter が `---NO_VERDICT_FOUND---` sentinel を返したら即 `VerdictNotFound`
         （delimiter は存在するが内部が進捗報告のみ等のケース。リトライしない）
```

runner は step ごとに `create_verdict_formatter(agent, valid_statuses, model, workdir)` で formatter を生成し、`parse_verdict()` に渡す。formatter は同じエージェント CLI を plain text モードで起動する。

通常の well-formed な出力は Step 1-2 で処理され、Step 3 が起動されるのは delimiter / KV 回復でも扱えない場合に限られる。追加の API コストと遅延は常時ではなく、この最終手段に到達したときだけ発生する。

delimiter-presence-only gate により、verdict 不在の agent セッション（Issue #184 のように `ScheduleWakeup` 待ちでメインセッションが終了したケース等）は AI 捏造で穴埋めされず、`VerdictNotFound` が `HarnessError` 経由で `EXIT_RUNTIME_ERROR (= 3)` にマップされる。

### 出力収集を含めた判定経路

Verdict 判定機構は parser 単体ではなく、`full_output` を組み立てる収集層まで含めて成立する。

- `stream_and_log()` は JSONL の decode に失敗した行も捨てず、plain text として `full_output` に保持する
- `AntigravityAdapter` は stdout を JSONL として解釈せず、JSON 風行・空行・前後空白を
  plain text のまま保持する。session ID / token / cost / terminal event は生成しない
- `CodexAdapter` は `agent_message` / `reasoning` に加えて `mcp_tool_call` の `result.content[].text` からもテキストを抽出する
- `parse_verdict()` は、この収集済み `full_output` を入力として初めて strict / relaxed / formatter retry を適用できる

この前提が必要なのは、Codex `mcp_tool_call` モードでは verdict が非 JSON テキストや `result.content` 側に現れ得るため。parser だけを強化しても、収集段階で verdict テキストを落とすと回復できない。

### parser と runner の責務分離

`parse_verdict()` の責務は、`output` から `Verdict` dataclass を抽出し妥当性を検証すること。`ABORT` も parse 可能な status の 1 つであり、parser 自体はワークフロー終了を決めない。

終了判定と遷移決定は runner 側の責務であり、`verdict.status` を `step.on` に当てて次ステップを選び、最終的に `ABORT` を workflow end status に反映する。

### Relaxed Parse の許容パターン

Step 2 で回復対象とする代表的な出力揺れの一覧。

**Delimiter 揺れ（Step 2a）:**

| パターン | 例 |
|----------|-----|
| アンダースコア → スペース | `---END VERDICT---`（#73 で発生） |
| 大文字小文字混在 | `---verdict---`, `---Verdict---` |
| 前後の余分な空白 | `--- VERDICT ---` |

**KV パターン揺れ（Step 2b）:**

| パターン | 例 |
|----------|-----|
| `Result:` / `Status:` | `- Result: PASS` |
| Markdown 太字 | `**Status**: PASS` |
| 等号区切り | `Status = PASS`, `Result = ABORT` |
| 日本語キー | `ステータス: PASS` |

### 失敗境界（フォールバック対象外）

以下はフォーマット揺れではなく意味的な誤りであり、フォールバックで回復すべきでない。

- **`InvalidVerdictValue`（未定義の status 値）**: 即失敗。全段階で共通。`valid_statuses` 以外の値は prompt 違反
- **`ABORT`/`BACK` verdict の suggestion 空欄**: 即失敗。次ステップへの情報が欠落しているため

### なぜ strict parse だけでは不十分か

以下は稀なエッジケースではなく通常運用で頻発する。strict parse のみでは workflow が不安定になる。

- `---END VERDICT---`（アンダースコア → スペース、#73 で発生）
- `Result: PASS` / `Status: PASS`（delimiter なしの KV 形式）
- verdict ブロック前後に思考トレース・ログが混入
- Codex `mcp_tool_call` モードでの非 JSON テキスト混在

V6→V7 移行時にこの仕組みを strict parse のみに単純化した結果、#73 で workflow 全体が停止した。この経緯が復元の直接的な理由。

### Troubleshooting

Verdict 解析に失敗した場合は、まず parser ではなく収集済み出力の欠落有無から確認する。

- `stdout.log`: 生の CLI 出力。verdict ブロックや `Result:` / `Status:`、非 JSON 行由来のテキストが実際に出ているかを見る
- `console.log`: adapter が decode / extract できたテキストと非 JSON 行の両方を含む人間可読出力。`full_output` と同等の内容
- `stderr.log`: CLI 自体のエラー出力。formatter subprocess や本体 CLI の失敗切り分けに使う
- `run.log`: workflow 全体の実行ログ。`VerdictNotFound` / `VerdictParseError` / `InvalidVerdictValue` のどれで落ちたかを確認する

---

## セッション管理と再開

**session-state.json** (`<artifacts_dir>/<issue>/session-state.json`):

- `artifacts_dir` は `.kaji/config.toml` の `paths.artifacts_dir`（必須設定項目）で決まる
- 相対パス指定の場合、`kaji run` は **main worktree（`provider.<type>.default_branch` を checkout している worktree）** 基準で解決する（Issue #177）。feature worktree 内で `kaji run` を実行しても artifacts は main worktree 配下に集約され、`/kaji-issue-close` で feature worktree を削除してもログが残る。絶対パス指定はそのまま。非 git / main worktree 未構成 / `provider` 未設定では legacy fallback として `repo_root` 基準に解決する
- 上記の main worktree 解決は `kaji run` 経路のみで発生する（`kaji validate` / `kaji issue` / `kaji pr` 等は従来通り `repo_root` 基準で `KajiConfig.artifacts_dir` を読む）
- issue 単位で1ファイル。クラッシュ後の再開基盤
- `session_id`: CLI resume 用のセッション ID をステップごとに保存
- `cycle_counts`: サイクルのイテレーション数
- `step_history`: ステップ実行履歴と verdict

**再開コマンド**:

```bash
kaji run .kaji/wf/official/dev.yaml 57 --from fix-code
```

`--from` で指定したステップから再開し、`session-state.json` の `session_id` を使って CLI セッションを復元する。

**cycle exhaust (`on_exhaust: ABORT`) 後の復旧**（Issue #189）:

`--from` は開始ステップを選ぶだけで `cycle_counts` には触れない。そのため cycle が
`max_iterations` に達して `on_exhaust: ABORT` で停止した後、`--from <cycle 内 step>`
だけで再実行すると同じ step で即座に合成 ABORT verdict が再発する。復旧するには
`--reset-cycle` を併用する:

```bash
kaji run .kaji/wf/official/dev.yaml 184 --from review-ready --reset-cycle
```

`--reset-cycle` は `--from` が指す step の属する cycle を `workflow.find_cycle_for_step()`
で解決し、workflow 起動前にその cycle の `cycle_counts[<cycle>]` だけを `0` に戻す
（他 cycle の counts / `step_history` / `last_transition_verdict` は変更しない）。
`--from` なしでの単独指定や、cycle に属さない linear step との併用はエラー終了する
（誤用時は state を書き換えない）。

### 実行アーティファクトの layout

run / step / attempt の成果物は attempt 単位で分離される（Issue #220）。

`kaji run-series` は Issue 単位の session state と分離した series state を main worktree
基準の `<artifacts_dir>/_series/<series-id>/` に保存する。`state.json` は series fingerprint、
member ごとの workflow / child PID / run ID / exit code / 成功ゲート / 起動時に決めた profile 名（Issue #638）を保持し、`lock` は
`fcntl.flock` による同一 series ID の非ブロック排他に使う。series 定義そのものは
`.kaji/series/<series-id>.yaml` に残り、state と混在しない。

`validate_series_members()` は state / lock の作成前に、現在の plan が参照する全 member workflow を
member の実効プロファイルで tier を解決したうえで、`load_workflow()` の L1（parse/schema）と
`preflight_workflow()` の L2（参照整合）/ L3（skill metadata）まで検証する。member のプロファイル名は、
親 run の記録（再開する member）、起動時に state へ記録した名前（`--resume`）、series YAML の member の `profile`、
設定の選択の順で決まる（Issue #638）。`validate-series` は `load_series()`（member の `profile` と現在の選択）を通り、
`kaji run-series`（dry-run と通常実行）は `parse_series()` → `inherited_member_profiles()` と
`recorded_member_profiles()`（`--resume` のときだけ。Issue が既に closed の member は再開も起動もしないので、
その親の記録も記録名も読まない）→ `validate_series_members()` の順に通り、決めた名前を `SeriesRunner` に渡す。
`SeriesRunner` はそれを `state.json` に記録し、子の `kaji run` に `--profile` で渡す。このため invalid member が 1 件でもあれば member subprocess を起動せず、通常実行も過去の dry-run 結果には依存しない。

```text
<artifacts_dir>/<issue>/
  session-state.json
  progress.md
  launches/                       # 起動中 process の launch record と .lock（Issue #540）
  runs/<run_id>/
    run.log                       # workflow 全体ログ
    recovery.json                 # failure triage の判定結果（失敗 run のみ。Issue #288）
    recovery-chain.json           # recovery child run の chain identity（自動再開・retry・series resume で作られた run のみ）
    process.json                  # run の生存記録（pid・開始 ticks・boot id・hostname。Issue #540）
    steps/<step_id>/
      attempt-001/
        prompt.txt                # agent step の build_prompt 結果（再現用）
        stdout.log / console.log / stderr.log
        terminal.log              # PTY recorder による raw PTY byte の記録（Issue #515。旧 tmux run は pipe-pane の記録）
        terminal.log.state        # recorder の記録状態（recording / complete / incomplete <ERRNO>。内部契約）
        pane-metadata.json        # interactive_terminal runner の pane 状態 snapshot（診断用。Issue #230）
        verdict.yaml              # resolve 後に harness が正規化保存
        result.json               # attempt 終了情報（Issue #222。下記参照）
      attempt-002/ ...            # cycle / retry / resume の再 dispatch ごとに採番
      latest -> attempt-002       # 最新 attempt への convenience symlink（best-effort）
```

- `run_id` は秒（second）精度（`%y%m%d%H%M%S`）を基本形とし、同一秒内に衝突した場合は `-002` / `-003` ... suffix を付けて一意化する。同一 step が同一 run 内で複数回 dispatch されても `attempt-NNN` で prompt / logs / verdict / result の対応が一意になる。
- `latest` symlink は人間 / 外部ツール向けの利便性。harness の verdict 解決は in-memory で保持した attempt path を使い `latest` に依存しない（symlink 非対応 FS でも壊れない）。
- 新規 run は新 layout を正とする。旧 `runs/<run_id>/<step_id>/`（attempt なしの flat 構造）が残っていても新 run はそれを温存したまま新 layout で完了する（migration は必須としない）。

#### attempt 固有の一時作業ディレクトリ（Issue #407 / #508）

runner は各 attempt の dispatch 前に、project root（`kaji run` では `config.repo_root`。issue worktree ではない）直下の
`tmp/` 配下へ attempt 固有の一時作業ディレクトリを作成し、その正規化済み絶対パスを 4 つの環境変数
`KAJI_TMP_DIR` / `TMPDIR` / `TMP` / `TEMP`（常に同一値）として起動プロセスへ渡す。

```text
<project_root>/tmp/kaji/
  .gitignore     # 内容 "*"。tmp/kaji 配下全体を git から隠す（初回のみ作成）
  <issue_id>/
    0001/        # = KAJI_TMP_DIR（1 回目の dispatch）
    0002/        # 2 回目の dispatch（run や step が変わっても Issue 内の通番で続く）
```

- 採番（Issue #508）: path に run_id / step_id / attempt 番号を含めず、Issue 内の通し番号（4 桁ゼロ埋め。
  9999 を超えたら桁が増える）にする。次の番号は `<issue_id>/` 直下で名前が `^[0-9]{4,6}$` に合う
  ディレクトリの最大値 + 1。並行実行で `mkdir` が `FileExistsError` になったら次の番号で再試行する。
  旧構成の run_id ディレクトリ（`<issue_id>/<run_id>/<step_id>/attempt-NNN/`）は正規表現に合わないため
  採番に影響せず、移行もしない。同じ attempt の中の headless 一時的再試行は同じディレクトリを使う。
- どの step のディレクトリかは記録から辿る: `run.log` の `step_start.tmp_dir`（dispatch 前に書く）と
  attempt の `result.json` の `tmp_dir`（下記）。

- 注入経路: `exec` / `exec_script` は context env に merge（`script_exec._run_argv` が親 env を上書き）、
  headless agent は `execute_cli(env=...)`（`Popen(env={**os.environ, **env})`）、interactive terminal は
  wrapper command に `env K=V ... <wrapper> <10 args>` を前置する（pane は kaji ではなく terminal 側の
  environment を継承するため。Herdr はこの command を recorder 経由で launcher の `exec env PATH=... <command>` に埋める）。
  親環境から継承した同名変数は attempt 固有値で上書きされる。agent 経路へ渡すのはこの 4 変数のみ。
- 作成に失敗した場合（`OSError`・不正な path component）は `TmpDirPreparationError` で
  dispatch せずに失敗する。
- 削除（Issue #509）: runner は作成した dir を削除しない。Issue 単位の `tmp/kaji/<issue_id>/` は
  `kaji-issue-close` が Issue close 後に削除する（harness 経由では close step 自身の attempt dir とそこへ至る
  親 dir を残す）。それ以外の契機や保持期間による削除はない。実装は `kaji_harness/issue_tmp.py`、
  安全条件の正本は [`kaji close`](cli-guides/issue-close.ja.md)。
- 強制力はない。標準 temp API（`tempfile` / `mktemp` / Node `os.tmpdir()` 等）を誘導するだけで、明示的な
  `/tmp` 書き込みや環境変数を参照しないツールは対象外。
- 注意: 一時ディレクトリがリポジトリ内になるため、そこを起点に親方向を探索する処理（`.kaji/config.toml` /
  `.git` の探索）は実リポジトリを見つける。
- path 長（Issue #508）: AF_UNIX socket の pathname は `sun_path` から終端 NUL を除いた Linux 107 /
  macOS 103 byte まで。Chrome（Playwright 等）は `TMPDIR` の後ろに
  `/com.google.Chrome.XXXXXX/SingletonSocket`（41 byte）を足すため、一般条件は
  `len(os.fsencode(tmp_dir)) + 41 <= limit`、すなわち `KAJI_TMP_DIR` は Linux 66 / macOS 62 byte までに
  収める必要がある。root より後ろは `/tmp/kaji/<issue_id>/<NNNN>` で step / run_id / attempt 番号に
  依存しない。issue 番号 4 桁かつ通番 4 桁（`9999` 以下）なら 19 byte のため、project root に使える長さは
  Linux 47 / macOS 43 byte となる（issue 番号の桁数や通番 `10000` 以降の桁増加分だけ予算は減る）。作成時にこの suffix を足した byte 長が上限を
  超えると `run.log` の `tmp_dir_path_warning` と console に警告を出し、dispatch は続ける（警告は Chrome
  基準の目安で、より長い suffix を足すツールは対象外）。

#### `result.json`（attempt 終了情報, Issue #222）

各 attempt の終了情報を構造化保存する pure JSON（`kaji_harness/result.py` の `AttemptResult`）。dispatch を伴う step で正常終了・異常終了の両方に書かれる。143 / SIGTERM / timeout / interruption のような異常終了でも best-effort で `status` / `exit_code` / `signal` / `error` を残す（書き出し失敗は元例外を握り潰さない）。

| フィールド | 型 | 説明 |
|-----------|-----|------|
| `step_id` | `str` | step ID |
| `attempt` | `int` | 1 始まりの attempt 番号 |
| `status` | `str` | 正常終了は解決済み verdict.status、異常終了は `"ABORT"` |
| `exit_code` | `int \| null` | subprocess の `returncode`（取得不能なら null） |
| `signal` | `str \| null` | `exit_code` から導出した signal 名（clean exit / signal 由来でなければ null） |
| `started_at` / `ended_at` | `str` | dispatch 直前 / 終了時の UTC ISO 8601 |
| `duration_ms` | `int` | `ended_at - started_at` の ms |
| `session_id` | `str \| null` | agent session id（exec / exec_script / 未取得は null） |
| `dispatch` | `str` | `"agent"` / `"exec_script"` / `"exec"`（exec-step・Issue #205） |
| `error` | `str \| null` | 異常終了時の例外クラス名 + 短いメッセージ（正常時 null） |
| `synthetic` | `bool` | 合成 ABORT record（dispatch / verdict の except 経路）なら `true`、agent が返した verdict なら `false`（Issue #288） |
| `tmp_dir` | `str \| null` | attempt 固有の一時作業ディレクトリ（`KAJI_TMP_DIR`）の絶対パス（Issue #508） |

- 読み手は `result.json` の **欠落を許容**する（旧 run / best-effort 書き出し前に死んだ attempt）。verdict 解決（`resolve_verdict`）は `result.json` に依存しないため、旧 run に無くても影響しない（migration 不要）。
- `synthetic` は末尾に default 付きで追加されたフィールド。旧 `result.json`（キーなし）は `false` として読める。
- `tmp_dir` も末尾に default 付きで追加されたフィールド（Issue #508）。旧 `result.json`（キーなし）は `null` として読める。
- `ended_at` は attempt 終了時刻であり、判定時刻・`verdict.yaml` 保存時刻ではない（正常経路では verdict 解決後に記録されるため判定の上界になる）。`verdict.yaml` 自体は時刻を持たず、artifact 由来の判定の新旧比較は `kaji issue resolve-verdict` が出力する `ended_at` で行う。時刻追加を見送る理由と再検討条件は [ADR 012](adr/012-verdict-yaml-no-timestamp.md)。
- `run.log` の `step_start` / `step_end` には `attempt` が付与され、`step_end` は `exit_code` / `signal` も持つ（異常終了経路でも合成 `ABORT` verdict で発火）。詳細は [`docs/reference/python/logging.md`](reference/python/logging.md)。

#### `recovery.json` / `recovery-chain.json`（failure triage, Issue #288）

`recovery.json` は失敗 run の triage 結果（`kaji_harness/recovery/models.py` の `RecoveryDecision`）を
`schema_version: 1` の pure JSON で保存する。decision が更新されるたびに上書きされ、`run.log` には
`failure_event` / `recovery_decision` / `recovery_scheduled` / `recovery_attempt_start` /
`recovery_attempt_end` が追記される（append-only なので decision の変遷は run.log 側に残る）。

主なフィールド: `decision`（`resume` / `not_resumable` / `exhausted` / `comment_only` /
`bug_issue_created` / `cancelled_newer_run_detected` / `cancelled_interrupted`）、
`classification`（`cause` と直交属性 `synthetic`）、`resume_command`、`resume_scheduled_at` /
`resume_started_at`、`recovery_root_run_id` / `recovery_parent_run_id` /
`recovery_child_run_id` / `recovery_child_final_status`、`triage_comment_ref`、`bug_issue`。

`recovery-chain.json` は自動再開で作られた child run が起動直後に書く `{root_run_id, parent_run_id}`。
そのファイルの存在だけで「この run は recovery child である」= budget 消費済みが決まるため、
chain をまたいだ retry storm が構造的に起きない。
Issue #540 以降は `chain_index`（chain 内の通番）と `trigger`（`auto_recover` /
`retry_failed_step` / `series_resume`）も持つ。`--retry-failed-step` / series resume の要求と結果は
`recovery.json` の `retries` と run.log の `retry_requested` / `retry_refused` / `retry_child_end` に残る。

#### run の状態の事実と安全ゲート（Issue #540）

`kaji_harness/runstate/` は「run の生存・最新の run・失敗 step・必須 artifact」の判定の唯一の実装で、
`kaji status`（読み取り専用）、`kaji recover --retry-failed-step`、`kaji run-series --resume` が共有する。

- `runstate.process`: 生存記録 `ProcessRecord`（pid・`/proc/<pid>/stat` 第 22 欄の開始 ticks・boot id・
  hostname）と `probe_liveness`（pid 再利用・zombie・reboot を判定し、判定不能は `None`）。記録で判定
  できない run は run.log の終端条件で補完する（`finished_by_log`）
- `runstate.launch`: Issue 単位の launch record（`<artifacts>/<issue>/launches/`）と `LaunchLock`（`flock`）。
  `kaji run` は provider による Issue 解決の前に、launcher（retry / series）は child 起動の前に書く
- `runstate.runlog`: run.log の解釈（未終了 step）と必須 artifact の判定。recovery の snapshot からも使う
- `runstate.facts`: `collect_issue_facts` / `collect_run_facts`（読めない項目は `read_errors`）
- `runstate.schema`: `kaji status --json` の schema v1
- `runstate.query`: 監視用の読み取り境界（`collect_status` / `list_series` / `locate_step_artifacts`）。
  既存の収集器の再利用だけで、`kaji status` の Issue 指定の経路もここを通る。`kaji_harness/watch/` は runstate から
  これだけを import する（`tests/test_watch_runstate_contract.py` が AST で検査。Issue #543）
- `recovery.gates`: triage と共有する安全ゲート（`GateHit`）、`RetryPlanner`、`prepare_retry`
  （LaunchLock の中でゲート判定 → launcher record）、`RetryRecorder`（`recovery.json` の `retries` と run.log）

triage（`kaji run` 終了時の handler と `--retry-failed-step` なしの `kaji recover`）の判定順・decision は
変えていない。

#### `kaji issue resolve-verdict` の解決規則（Issue #426）

`resolve-verdict` は provenance を返す読み取り専用 CLI で、runner の `resolve_verdict()` とは独立している。
`kaji issue read-verdicts`（Issue #720）は別のコマンドで、`verdict_history.py` の規則を複数の step の marker に当てはめる。
artifact は読まず、取得には、壊れた要素を捨てずに失敗する `list_issue_comments_strict()` を使う。

- **marker 優先**: Issue コメントの verdict marker が存在すれば従来どおり解決し、artifact は一切読まない。
  出力は `{step, status, meta, created_at}` で不変。最新 marker 不正（exit 5）・必須 meta 欠落（exit 6）も
  artifact では救済しない。コメント取得失敗も artifact で迂回しない
- **artifact fallback**: marker が無く run コンテキストがある場合だけ、その run の
  `steps/<step>/attempt-NNN/verdict.yaml` を読む。run コンテキストは `--run <run_id>`（main worktree 基準の
  artifacts dir を遅延解決）、`--current-verdict-path <verdict_path>`、環境変数 `KAJI_VERDICT_PATH` の順で
  特定する（env が不正なら「特定不能」扱いで exit 4）
- **run / attempt の選択**: 対象 step のディレクトリが無い場合だけ、`recovery-chain.json` の
  `parent_run_id` を辿る（同じ runs dir の他 run は探索しない。不正・循環・`root_run_id` に届かない chain は
  exit 4）。step のディレクトリや最新 attempt が壊れている場合も、過去 attempt に戻らず exit 4。attempt があれば
  数値最大の 1 件のみ採用し、`latest` symlink にも過去 attempt にも依存しない
- **採用不能（exit 7）**: 最新 attempt の `verdict.yaml` が欠落・parse 不能・status 語彙外、または
  `result.json` が読めない・異常終了（`synthetic: true` / `error` 非 null）・`verdict.yaml` と status 矛盾。
  `result.json` の欠落は許容（`ended_at` は `null`）
- **出力**: `{step, status, meta: {}, source: "artifact", run_id, requested_run_id, attempt, verdict_path,
  ended_at}`。`ended_at` は `result.json` の記録値（tz 付き ISO 8601）で、取得できなければ `null`
  （mtime や現在時刻で補完しない）。`--require-meta` 指定時は meta を推測せず exit 6

#### review-poll の承認証跡（`review-poll-evidence.json`, Issue #429 / #473 / #557 / #572）

`review-poll`（`exec: [kaji, pr, review-poll]` → `review_poll_entry` → `codex_review_poll`）が `PASS` を返すとき、
承認した PR・完全な head SHA・承認シグナルを schema version 付きの JSON として
`steps/review-poll/attempt-NNN/review-poll-evidence.json`（`verdict.yaml` の隣）に保存する。
PR もレビューも `[provider.github] repo` から読み、証跡の `repository` と `pull_request.url` も同じリポジトリを指す。git remote は
読まない（[PR の決め方](cli-guides/github-mode.ja.md#213-工程が扱う-pr-の決め方-kaji-issue-resolve-pr)、Issue #816）。
実装は `kaji_harness/review_poll_evidence.py`（`ReviewPollEvidenceV3` / `ReviewPollEvidenceV2`, `extra="forbid"` +
不変条件の検証）。producer は `schema_version: 3` だけを書く。`load_evidence()` と consumer は `2` と `3` を受け付ける
（`2` は Issue #557 以前に作られた attempt の証跡を close するため。v2 は security_review の null 経路を受け入れない）。

- **承認の根拠**: `+1` reaction は commit SHA を持たないため単独では承認にしない。SHA を持つ bot シグナルと
  その後の `+1` の 2 シグナルが揃った場合だけ `PASS` 候補にする。SHA を持つシグナルは、trusted bot の
  review summary comment（`<!-- codex-pull-request-review-summary -->` で始まる最新の 1 件）にある
  `<!-- codex-review-state:v1 {JSON} -->`。`code_review` が現在 head の full SHA で
  `status: "completed"`・`has_any_findings: false`、head 向けの `security_review` があればそれも完了・指摘なし、
  head 上に bot review がなく、`+1` が summary comment の `updated_at` より後の秒（かつ head commit 以降）に
  付いている場合（Issue #473）
  - **security_review の null 経路（Issue #557）**: 2026-11 以降 bot は `security_review` を `completed`・
    `has_any_findings: null` で返す。null の意味は公式に定義されていないため、保守者決定（2026-11-09 / 11-12）に従い、
    head 向けの null に限って、上記の条件に加えて (a) 未解決の head bot thread がない（確定時に GraphQL `reviewThreads` を
    全ページ取得し、`isResolved == false` で trusted bot（`Bot.databaseId == 199175422`）の comment の `commit` /
    `originalCommit` が head に当たる、または head でないと証明できない thread、および thread 内の comment を全件見られない
    thread を数える）、(b) trusted bot による summary 以外の PR Issue comment がない（文面では判定しない）、をすべて満たす
    ときだけ「security の指摘なし」として扱う。(b) は poll 時と確定時に評価する。`commit_sha` が null（#519 型）・head 以外の
    null、(a)(b) の違反は即時 `BACK_FALLBACK`。`has_any_findings: true` は従来どおり `RETRY`（code の `true` は security の
    null より先に判定する）。この受け入れは文書化されていない bot 挙動（👍 の意味、指摘時に `true` と inline review が出ること）に
    依存するので、上流が null の意味を定義・修正したら見直す
  - state があるのに解析できない（版が未知・複数・JSON 破損・検証失敗。code_review の `completed`・`has_any_findings: null`
    や、`completed` なのに `commit_sha` が null の review を含む）場合は判定せず、即時 `BACK_FALLBACK` にする
  - 現在 head（full SHA 一致）の `code_review` / `security_review` が `status: "failed"`（bot がレビューを完了できなかった）
    場合は、`completed`・指摘ありの `RETRY` 判定の後に即時 `BACK_FALLBACK` にする。`eyes` が残っていても
    `IN_PROGRESS_TIMEOUT_SEC` を待たない。`failed` は PASS 候補にも RETRY にもならず、`has_any_findings` は見ない。
    `commit_sha` が null の security の `failed` は承認保留のまま待つ（Issue #572）
  - summary に state がない場合は PASS / RETRY を判定しない（terminal シグナルなし）。`eyes` を観測しなければ
    `NO_REACTION_TIMEOUT_SEC`（60s）で `BACK_FALLBACK`、観測後は `IN_PROGRESS_TIMEOUT_SEC`（1800s）で `ABORT` になる
    （Issue #478）
- **確定確認**: PASS 候補の確定時に `pulls/{n}` を再取得して head を確認する（判定の直前・直後）。
  承認は full SHA の完全一致なので PR commits は引かない。head が動いた場合は `ABORT`（fail-closed）。
  security_review の null 経路では、この 2 回の head 確認の間で Issue comment の再取得と GraphQL `reviewThreads` の
  全ページ取得を行い、(a)(b) の件数を `checks.security_null_checks` に記録する（どちらかが 1 以上なら `BACK_FALLBACK`。
  取得失敗・形状違反（GraphQL thread は Pydantic strict model で検証）は API 失敗として連続失敗カウンタに数え、3 回連続で
  `ABORT`）。再取得した summary の state が PASS 候補と異なれば古い候補では確定せず、判定し直して `RETRY` /
  `BACK_FALLBACK` を返すか次の poll で再評価する。close はこの追加確認を再取得しない
- **書き込み順序**: 証跡の atomic write → stdout へ `PASS` verdict → runner が `verdict.yaml` を書く。
  `verdict.yaml` が PASS なら同じ attempt に証跡が必ず存在する。`PASS` 以外では証跡を書かない
- **consumer**: [`kaji close merge`](cli-guides/issue-close.ja.md)（`kaji-issue-close` が呼ぶ）が、close step の
  `verdict_path` から `review-poll` の attempt を探し、整合不変条件（I1〜I9）を `load_evidence()` で検証したうえで現在の PR
  （番号・URL・`headRefOid`・`OPEN`）と照合し、`--match-head-commit <reviewed_head.sha>` で merge する（Issue #721）。
  証跡の欠落・不一致は PR の現状から補わず停止する。Issue verdict marker の有無は判定に使わない

**整合不変条件（producer と consumer が同じ Pydantic model で検証する）**: 1 つでも欠落・型違い・不一致があれば、
producer は PASS を出さず `ABORT`（`evidence unavailable`）、consumer は merge せず停止する。

| ID | 不変条件 |
|----|----------|
| I1 | top-level と各 section のキー集合が完全一致（余分も欠落も不可）。top-level は `schema_version` / `kind` / `result` / `provider` / `repository` / `pull_request` / `reviewed_head` / `approval` / `checks` / `fetched_at` / `decided_at`、`approval` は `bot` / `reaction` / `review_state`、`review_state` は `comment_id` / `url` / `comment_updated_at` / `state_version` / `code_review` / `security_review`、各 review は `commit_sha` / `status` / `has_any_findings`、`checks` は v2 が `head_sha_at_start` / `head_sha_before_decision` / `head_sha_after_decision` / `current_head_bot_reviews`、v3 はこれに `security_null_checks` を足したもの。各 review の値は `commit_sha` が 40 桁 hex か null、`status` が空でない文字列か null、`has_any_findings` が bool か null。v3 の `security_null_checks` は null か、キー集合 `unresolved_head_bot_threads` / `bot_non_summary_issue_comments` で値が 0 以上の整数の object。`schema_version` は `2` か `3`（consumer はそれ以外なら I1 違反）、`kind == "kaji.review-poll.approval"`、`result == "PASS"`、`provider == "github"` |
| I2 | `repository.owner` / `name` は空でない文字列。`pull_request.number` は正の整数、`url` は `https://github.com/` で始まり `/pull/<number>` で終わる |
| I3 | `reviewed_head.sha` は `^[0-9a-f]{40}$`、`committed_at` は解析可能な ISO 8601 UTC |
| I4 | `approval.bot.id == 199175422`、`login` は `chatgpt-codex-connector` で始まる |
| I5 | `approval.reaction`: `id` は正の整数、`content == "+1"`、`created_at` は解析可能、`api_path == "repos/<owner>/<name>/issues/<number>/reactions"` |
| I6 | `review_state.comment_id` は正の整数、`url` は `#issuecomment-<comment_id>` で終わる、`state_version == "v1"`、`comment_updated_at` は解析可能。`code_review.commit_sha == reviewed_head.sha`・`status == "completed"`・`has_any_findings == false`。`security_review` は v2 では「`status == null`」「`commit_sha` が head と異なる 40 桁 SHA」「head の `commit_sha` で `status == "completed"`・`has_any_findings == false`」のいずれか。v3 では「`status == null`」「`commit_sha` が head と異なる 40 桁 SHA で、`status == "completed"`・`has_any_findings == null` ではない」「head の `commit_sha` で `status == "completed"`・`has_any_findings == false`」のいずれかで `checks.security_null_checks == null`、または「head の `commit_sha` で `status == "completed"`・`has_any_findings == null`」で `checks.security_null_checks` の 2 件数がともに 0（Issue #557） |
| I7 | `reaction.created_at >= floor(review_state.comment_updated_at) + 1s`、`reaction.created_at >= reviewed_head.committed_at` |
| I8 | 3 つの head SHA（`head_sha_at_start` / `head_sha_before_decision` / `head_sha_after_decision`）がすべて `reviewed_head.sha`、`current_head_bot_reviews == 0` |
| I9 | `fetched_at` / `decided_at` は解析可能で `reaction.created_at <= fetched_at <= decided_at` |

---

## CLI 対応マトリクス

| 機能 | Claude Code | Codex | Antigravity |
|------|-------------|-------|-------------|
| 非インタラクティブ実行 | `-p` | `exec --json` | `agy -p` |
| ストリーミング | `--output-format stream-json --verbose` | `--json` | plain stdout |
| セッション resume | `--resume <session_id>` | `resume <thread_id>` | 非対応（validation で拒否） |
| 承認バイパス (auto) | `--permission-mode bypassPermissions` | `--dangerously-bypass-approvals-and-sandbox` | `--dangerously-skip-permissions` |
| sandbox | agent default | 新規: `-s workspace-write` / resume: `-c sandbox_mode="workspace-write"` | `--sandbox` |
| モデル指定 | `--model` | `-m` | `--model` |
| token / cost | 対応 | token 対応 | 非対応 |

---

## エラー階層

```
HarnessError
├── WorkflowValidationError    # YAML 定義エラー
├── SeriesValidationError      # series YAML / state schema エラー
├── SeriesInputError           # lock / fingerprint / resume 起動条件エラー
├── SeriesAbortedError         # member failure / 外部状態不整合による停止
├── SeriesRuntimeError         # child 起動等の runtime error
├── MissingResumeSessionError  # resume 先セッションなし
├── InvalidTransition          # 未定義の verdict 遷移
├── VerdictNotFound            # verdict ブロックなし
├── VerdictParseError          # verdict YAML 解析エラー
├── InvalidVerdictValue        # 未定義の verdict 値
├── ConfigNotFoundError         # .kaji/config.toml が見つからない
├── CLINotFoundError           # CLI コマンドが見つからない
├── CLIExecutionError          # CLI 実行エラー
├── StepTimeoutError           # タイムアウト
├── SkillNotFoundError         # スキルファイルなし
├── PathTraversalError         # パストラバーサル防御
├── CycleLimitExhausted        # サイクル上限到達
└── DistributionError          # 同梱の公式資材 (Issue #670)
    ├── AllowlistError         # allowlist.toml が読めない・検証に通らない
    ├── BundleUnavailableError # 配布データが無い (editable install)
    └── BundleIntegrityError   # index.json が不正、またはハッシュ不一致
```

---

## 記憶構造

| 層 | 媒体 | 用途 | 寿命 |
|---|------|------|------|
| 短期 | CLI resume セッション | 同一 agent 内のコンテキスト継続 | セッション内 |
| 中期 | `session-state.json`, run ログ | 状態確認・`--from` 再実行 | ワークフロー実行中 |
| 長期 | GitHub Issue（本文・コメント） | agent 間・セッション間の知識共有 | 永続 |

---

## V6 → V7 移行

- V5/V6 ファイルは `legacy/` に移動済み（#59 で実施）

---

## 関連ドキュメント

| ドキュメント | 内容 |
|-------------|------|
| [ADR 003](adr/003-skill-harness-architecture.md) | アーキテクチャ決定記録 |
| [ワークフロー定義マニュアル](dev/workflow-authoring.md) | YAML 定義の書き方 |
| [スキル作成マニュアル](dev/skill-authoring.md) | スキルの書き方・verdict 規約 |
| [テスト規約](dev/testing-convention.md) | S/M/L テストサイズ定義 |
| [ワークフローガイド](dev/workflow_guide.md) | ワークフロー選択基準・概要 |
| [Claude Code CLI ガイド](cli-guides/claude-code-cli-guide.md) | claude コマンド仕様 |
| [Codex CLI Guide](cli-guides/codex-cli-session-guide.md) | codex コマンド仕様 |
| [Antigravity CLI ガイド](cli-guides/antigravity-cli-session-guide.md) | agy コマンド仕様と resume 非対応契約 |

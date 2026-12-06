# [設計] workflow の step に tier を宣言し、担当エージェントとモデルを開発者ごとのプロファイルで選ぶ

Issue: #612

## 概要

workflow の step が `tier:`（役割と相対の強さの区分）だけを宣言し、tier から agent・model・effort への対応を `.kaji/config.toml` の「プロファイル」で決められるようにする。開発者は `config.local.toml` の `[execution] profile` か `kaji run --profile` でプロファイルを選び、1 つの標準 YAML を Claude だけ・Codex だけなどの環境で回せる。

> 主要な設計判断は [ADR 014](../../docs/adr/014-workflow-step-tier-profiles.md) に永続化した。設定・運用の仕様は既存の reference と CLI guide に反映している。

## 背景・目的

kaji 自身の標準 workflow は「作る側 = Claude、確かめる側 = Codex」で agent・model・effort を step ごとに直接書いている。そのため次の問題がある（Issue 本文「背景」）。

- Codex を使えない開発者は、最初の Codex の step で止まる
- 値だけが違う variant（`dev-thorough`・`dev-thorough-codex`・`docs-codex`・`docs-thorough-codex`）を複製して持ち、step を変えるたびに同期が要る
- モデルの世代を上げるとき、すべての YAML を直す必要がある

### ユースケース

| 主体 | 操作 | 得るもの |
|---|---|---|
| Codex を使わない開発者 | `config.local.toml` に `[execution] profile = "claude-only"` を書いて `kaji run .kaji/wf/official/dev.yaml 123` | YAML を複製せずに標準 workflow を最後まで回せる |
| workflow の作者 | step に `tier: check-strong` だけを書く | 版ごとの同期漏れが起きない |
| repository の運用者 | `.kaji/config.toml` の `[profiles.*.tiers]` を 1 か所直す | すべての YAML を直さずにモデルの世代を上げられる |
| workflow の実行者 | `kaji validate --show-resolved .kaji/wf/official/dev.yaml` | 実行前に、当てはめた後の各 step の agent・model・effort を確かめられる |
| 自動の再開（`kaji recover`・`kaji watch retry`・series の再開） | 失敗した run を `--from` で再開 | 元の run と同じプロファイル名で続きを回せる |

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| ADR 011 の単層 overlay（base + overrides）で variant を短い差分ファイルにする | 決定事項 3 で取り下げ。差分ファイル自体が残り、開発者ごとの選択（手元で使えるエージェント）を表せない |
| YAML の anchor（`x-models`）でモデルをまとめる | anchor はファイルをまたげない（Issue 本文「背景」）。開発者ごとの選択も表せない |
| kaji 本体に既定の tier 対応表を持たせる | 決定事項 5 で禁止。モデル名は repository ごとの運用判断 |

## インターフェース

### 入力

#### 1. workflow YAML の step（決定事項 2・4）

step の書き方は次の 3 通りだけを受け付ける。

| 形 | 書くキー | 用途 |
|---|---|---|
| tier 形 | `tier:` のみ（`agent`・`model`・`effort` は書かない） | 標準。プロファイルで解決する |
| 直接形 | `agent`・`model`・`effort` の 3 つすべて（`tier` は書かない） | 担当の固定。今までどおり動く |
| agent 無し | `tier`・`agent`・`model`・`effort` のどれも書かない | `exec:` の step、`exec_script` を宣言した skill の step（`start`・`baseline`・`review-poll` など） |

- `tier` の値は `^[a-z][a-z0-9-]*$` に一致する文字列。
- 次は L1（YAML 解析）の `WorkflowValidationError`:
  - `tier` と `agent`・`model`・`effort` のどれかを同時に書いた step
  - `agent`・`model`・`effort` のうち 1 つか 2 つだけを書いた step（部分的な直接形）
  - `exec:` の step に `tier` を書いた（既存の `_EXEC_FORBIDDEN_KEYS` に `tier` を足す）
- `resume`・`timeout`・`max_budget_usd`・`workdir` などの他のキーは、どちらの形でも今までどおり書ける。

#### 2. `.kaji/config.toml` のプロファイル定義（決定事項 1・5・6）

```toml
[execution]
default_timeout = 2400
profile = "default"            # 任意。共有の既定の選択

[profiles.default.tiers]
create-strong   = { agent = "claude", model = "opus",        effort = "high" }
create-standard = { agent = "claude", model = "opus",        effort = "medium" }
check-strong    = { agent = "codex",  model = "gpt-6.1-sol", effort = "high" }
check-standard  = { agent = "codex",  model = "gpt-6.1-sol", effort = "medium" }
routine         = { agent = "codex",  model = "gpt-6-luna",  effort = "medium" }

[profiles.claude-only.tiers]
# ...
```

- `[profiles.<profile>.tiers.<tier>]` は `agent`・`model`・`effort` の 3 キーだけを持つ表（Pydantic、`extra="forbid"`）。
  - `agent`: `AGENT_CAPABILITIES`（`kaji_harness/agents.py`）にある値
  - `model`: 空でない文字列
  - `effort`: その agent の `effort_allowed` に含まれる値（`effort_allowed` が `None` の agent は検証しない。現状は 3 agent とも定義あり）
- プロファイル名・tier 名は `^[a-z][a-z0-9-]*$`。tier を 1 つも持たないプロファイルはエラー。
- tier 名は repository が自由に足せる（決定事項 5）。kaji 本体は tier 名の一覧も既定の対応も持たない。
- `[profiles]` が無い設定は「プロファイル 0 個」として正常に読み込む（直接形だけの YAML を使う repository は何も足さずに動く）。

#### 3. `.kaji/config.local.toml`（決定事項 6）

- `[execution] profile = "<name>"` だけを受け付ける（既存の `[execution]` overlay の per-key マージにそのまま乗る）。
- `[profiles]` を書いた場合は `ConfigLoadError`（読み込み失敗）にする。メッセージで「プロファイルは `.kaji/config.toml` に定義し、`config.local.toml` では `[execution] profile` で選ぶ」と案内する。

#### 4. CLI

| コマンド | 追加・変更 |
|---|---|
| `kaji run <wf> <issue> --profile <name>` | 新オプション。使うプロファイルを明示する |
| `kaji validate <files...> [--profile <name>] [--show-resolved]` | `--profile` 無しは共有の設定のすべてのプロファイルで確かめる。有りはその 1 つだけ。`--show-resolved` で当てはめた後の表を出す |
| `kaji run-series [--resume] [--dry-run]` / `kaji validate-series` | member ごとに「実効プロファイル」（下の「series の実効プロファイル」）で解決してから preflight する。dry-run の計画に member ごとのプロファイル名と出どころを足す。`--profile` は足さない |
| `kaji recover` / `kaji watch retry` / series の再開 | 子の `kaji run` の argv に、元の run の記録にあるプロファイル名を `--profile` で渡す |

### 出力

#### プロファイルの選択（決定事項 9、仮定「優先順位」）

`select_profile()` は名前と出どころ（source）を返す。

| 順位 | 出どころ | source |
|---|---|---|
| 1 | `kaji run --profile` / `kaji validate --profile`（自動の再開が渡すものを含む） | `cli` |
| 2 | `config.local.toml` の `[execution] profile` | `config.local` |
| 3 | `config.toml` の `[execution] profile` | `config` |
| 4 | `default` という名前（その名前のプロファイルがあるときだけ） | `default` |
| 5 | どれも無い | `none`（名前は `null`） |

- 1〜3 で名前が明示されたのに、共有の設定にそのプロファイルが無ければ、tier を使うかどうかにかかわらずエラー（タイプミスを黙って通さない）。
- 5（選択なし）は、workflow が tier 形の step を 1 つでも持つときだけエラー（「プロファイルが 1 つも無い／選ばれていない」ことをプロファイル名 `default` を添えて示す）。直接形だけの workflow は今までどおり動く。

#### 解決後の workflow

`apply_profile(workflow, selection, profiles)` は、tier 形の step の `agent`・`model`・`effort` をプロファイルの値で埋めた新しい `Workflow` を返す。直接形と agent 無しの step はそのまま。解決後の workflow は既存の `validate_workflow`・`preflight_workflow`・runner にそのまま渡せる（下流は tier を知らない）。

エラーは `WorkflowValidationError` で、すべて先頭にプロファイル名を付ける。

```
[profile claude-only] Step 'review-design' uses tier 'check-strong', which is not defined in profile 'claude-only' (defined: create-strong, create-standard, routine)
[profile swapped] Step 'fix-design' resumes 'design' but agents differ (codex != claude)
```

（2 つ目は解決後に既存の `validate_workflow` が出すエラーに、呼び出し側がプロファイル名を付けたもの）

#### `kaji validate` の出力（決定事項 8・10）

- 成功: ファイルごとに `✓ <path>`（`--profile` 無しのときは `✓ <path> (profiles: default, claude-only, ...)`）
- 失敗: 今までどおり `✗ <path>` の下に、プロファイル名付きのエラーを並べる。終了コードは変えない
- `--show-resolved`: プロファイルごと・ファイルごとに表を stdout に出す

```
.kaji/wf/official/dev.yaml  profile=claude-only
STEP           TIER            AGENT   MODEL   EFFORT
review-ready   check-strong    claude  opus    high
start          -               -       -       -
design         create-strong   claude  opus    high
...
```

直接形の step は TIER 列が `(direct)`。

#### `kaji run` の開始時の表示と run の記録（決定事項 10）

- 最初の step の前に、`profile=<name> (source=<source>)` の行と上と同じ表を stdout に出す（`--quiet` でも出す。1 回だけで短いため）。
- `runs/<run_id>/profile.json` を run_dir の確保の直後に書く（`run.log` と同じ階層）。

```json
{
  "schema_version": 1,
  "profile": "claude-only",
  "source": "config.local",
  "workflow": "dev",
  "steps": [
    {"id": "review-ready", "tier": "check-strong", "agent": "claude", "model": "opus", "effort": "high"},
    {"id": "start", "tier": null, "agent": null, "model": null, "effort": null},
    {"id": "fixed-step", "tier": null, "agent": "claude", "model": "opus", "effort": "high"}
  ]
}
```

- 記録するのは「当てはめた後の全 step の値」とプロファイル名。プロファイルの定義そのものは複製しない（再開時は名前だけを引き継ぎ、中身は再開時点の設定から読むため。決定事項 9）。

#### 自動の再開（決定事項 9）

- 自動の再開の子 `kaji run` の argv を組み立てる箇所（`recovery/gates.py::build_child_argv` — 呼び出し元は `commands/recover.py` と失敗時の自動 triage の `recovery/handler.py`。`kaji watch retry` は `watch/service.py` から `kaji recover` を起動するのでここを通る — と、`series/runner.py` の再開経路、`recovery/handler.py` が表示する再開コマンド）で、元の run の `runs/<parent_run_id>/profile.json` の `profile` を読み、値があれば `--profile <name>` を足す。
- 記録が無い（この機能より前の run）、または `profile` が `null` のときは `--profile` を足さない（子は通常の選択規則に従う）。
- 記録が存在するのに読めない・検証に失敗したときは、親の名前を確定できないので現在の選択へ戻さない。`ProfileRecordError`（パスと原因）で子の起動前に止める（code review Finding 2）。`kaji recover` は exit 3、失敗時の triage は decision を `not_resumable` に落として再開コマンドを提示しない、series は preflight で `SeriesValidationError`、member の再開では起動前停止。
- 引き継いだ名前が再開時点の設定に無ければ、子の `kaji run` が「1〜3 で明示された名前が無い」エラーで止まる（名前付き）。
- 人が手で `kaji run --from ...` するときは引き継がない（argv を組み立てるのは人だから）。

#### 再開時の session と agent の互換性（決定事項 9 の補完）

再開時点の定義で解決するため、同じプロファイル名でも、過去に session を作った agent と今回 resume する step の agent が違うことがある（例: Claude で `design` を完了 → `review-design` で失敗 → create 系を Codex に変えて自動再開 → RETRY で `fix-design` が古い Claude の session ID を Codex の `exec resume` に渡す）。L2 の検査は今回の workflow 内の resume 元・先の比較であり、保存済み session の生成元は見ないので、この経路を防げない。

- **記録**: `session-state.json`（`state.py` の `SessionState`）に、session ID と並べて生成した agent を `session_agents: {step_id: agent}` として保存する。`save_session_id(step_id, session_id, agent)` で同時に書く。
- **検出**: runner が resume する step を起動する直前（session ID を adapter に渡す前）に、`session_agents[resume_target]` と今回の `step.agent` を比べる。違えば agent を起動せずに `SessionAgentMismatchError`（`HarnessError` の派生）で止める。メッセージには step・resume 先・記録の agent・今回の agent・プロファイル名と、「`kaji run <wf> <issue> --from <resume 先>` で生成元の step からやり直す」案内を入れる。
- **記録が無い session**（この機能より前に保存された session）: 生成元の agent を判定できないので **互換性不明として不一致と同じく起動前に止める**（fail-closed）。旧版で保存した session も、移行後のプロファイル選択と再開時点の定義によって別 agent の step に渡り得る（例: 旧版の直接形で Claude の `design` → `review-design` で失敗 → tier の YAML と `codex-only` に移行して `--from review-design` → RETRY → `fix-design` が旧 Claude session を Codex に渡す）。今回の workflow 内の L2 は `design` と `fix-design` がともに Codex なので止めない。メッセージは `SessionAgentMismatchError` と同じ形で、記録の agent を `unknown`（記録なし）と示し、生成元 step（resume 先）から `kaji run <wf> <issue> --from <resume 先>` でやり直す案内を出す。生成元 step を再実行すれば新しい session と agent の記録が保存され、以後は通常の照合になる。
  - 過去の attempt の成果物などから生成元 agent を推定する方式は採らない。推定の誤りがそのまま不適合な session の引き渡しになるため、判定できないときは止める（ADR 008 の後方互換の層を持たない方針とも整合）。
  - 影響はこの機能の導入時点で resume 待ちの session を持つ run だけで、生成元 step を 1 回やり直せば解消する。CHANGELOG の Migration に書く。
- **自動の再開との関係**: この停止は同じ設定のまま何度再開しても同じ結果になる設定由来の失敗なので、自動の再開（`kaji recover`・`kaji watch retry`・series の再開）の安全ゲートで再試行を拒否し、人に渡す（既存の `GateHit` に `session_agent_mismatch` を足す）。
- **失敗した step 自体が `resume:` を持つ場合**の既存の巻き戻し（生成元 step からの再開）は変えない。上の検出は、巻き戻しの後の遷移で古い session に到達する経路を受け持つ。

#### series の実効プロファイル（決定事項 9 の補完）

series は `--profile` を持たないので、member ごとに次の「実効プロファイル」を決め、**事前検査（preflight）・再開の判断・子 run の argv のすべてで同じ名前を使う**。

| member の状態 | 実効プロファイル | 子 `kaji run` の argv |
|---|---|---|
| 未着手（fresh / pending）、`kaji validate-series`、`--resume` 無しの run | 現在の選択（`select_profile(cli=None)`） | `--profile` を付けない（子も同じ規則で同じ名前を選ぶ） |
| `--resume` で再開する failed / interrupted の member（停止した series に `running` のまま残り、`_reconcile_resume` が `interrupted` にする member を含む） | 既存の再開判断（`RetryPlan`）が特定する親 run の `profile.json` の名前。記録が無い・null なら現在の選択。記録が壊れていれば起動前に止める | 継承名を `--profile` で付ける |
| `--resume` 時点で Issue が既に closed の failed / interrupted / `running` の member | 再開しない（closed/completed は完了として飛ばし、それ以外の closed は series を止める）ので継承しない。親の記録は読まず、使わない名前が未定義・記録が壊れていても止めない（final-check Finding 1）。Issue の状態は provider から読み取りだけで得るので、`--dry-run --resume` も provider を参照する（`docs/cli-guides/github-mode.md`） | 起動しない |

- **順序**: 現在の `cmd_run_series` は `load_series` で全 member を preflight してから `--resume` の state を処理する。これを「series の state を読み、再開する member の親 run を特定 → member ごとの実効プロファイルを決める → その名前で解決して preflight（`load_series` に member ごとの選択を渡す）→ 実行」の順に変える。`--resume` でないときは state を読まず、全 member が現在の選択。
- **現在の選択と継承名が違う**: 再開する member は継承名で検査・実行し、未着手の member は現在の選択で検査・実行する。dry-run と開始時の表示に member ごとの名前と出どころ（`current` / `inherited`）を出す。
- **現在の選択だけが当該 workflow に合わない**（例: その workflow の tier を持たない）: 継承名で再開する member は通り、同じ workflow を現在の選択で使う未着手の member があればその member の検査で止まる（member とプロファイル名付き）。
- **継承名が再開時点の設定から削除された**: どの member も起動する前に、member・継承名付きのエラーで止める（`kaji run` の「明示名が無い」と同じ規則）。

### 使用例

```bash
# 開発者: Codex を使わない（config.local.toml）
cat >> .kaji/config.local.toml <<'EOF'
[execution]
profile = "claude-only"
EOF
kaji validate --show-resolved .kaji/wf/official/dev.yaml   # 確認（全プロファイルの表）
kaji run .kaji/wf/official/dev.yaml 123                    # claude-only で実行

# 1 回だけ別のプロファイルで回す
kaji run .kaji/wf/official/docs.yaml 124 --profile thorough
```

```python
# 実装側の流れ（擬似コード）
workflow = load_workflow(path)                       # L1: tier 形/直接形の排他を検査
selection = select_profile(cli=args.profile, config=config)
resolved = apply_profile(workflow, selection, config.profiles)  # tier → agent/model/effort
validate_workflow(resolved)                          # 既存の L2（resume の agent 一致など）
runner = WorkflowRunner(workflow=resolved, profile_selection=selection, ...)
```

### エラー

| 状況 | 種別 | いつ |
|---|---|---|
| tier と agent・model・effort の混在、部分的な直接形、exec step の tier | `WorkflowValidationError`（L1） | `load_workflow` |
| `config.local.toml` に `[profiles]` | `ConfigLoadError` | 設定の読み込み |
| プロファイルの表の型・agent・effort の不正、tier 0 個、名前の形式違反 | `ConfigLoadError`（Pydantic の検証エラーを包む。プロファイル名付き） | 設定の読み込み |
| 明示された（cli / config.local / config）プロファイル名が無い | `WorkflowValidationError`（名前付き） | `kaji validate`・`kaji run` の開始時 |
| 選択なし（source=none）で tier 形の step がある | 同上（`default` を名前として示す） | 同上 |
| step の tier がプロファイルに無い | 同上（プロファイル名・step・tier 付き） | 同上 |
| 解決後の L2 エラー（resume 先と agent が違う等） | 同上（プロファイル名を前置） | 同上 |
| resume 先の session を作った agent と今回の step の agent が違う | `SessionAgentMismatchError`（step・resume 先・両 agent・プロファイル名・`--from` の案内付き）。自動の再開はゲートで拒否 | runner が resume する step を起動する直前 |
| series の再開で継承名が設定に無い | `SeriesInputError`（member・継承名付き） | `kaji run-series --resume` の preflight 前 |
| `kaji validate` で `.kaji/config.toml` が見つからず、tier 形の step がある | 既存の config エラーの表示に「tier の解決には設定が必要」を添える | `kaji validate` |

## 制約・前提条件

- kaji 本体（`kaji_harness/`）に既定の tier 対応表・tier 名の一覧・モデル名を足さない（決定事項 5）。
- 直接形の YAML は今までどおり動く。ただし部分的な直接形（例: `agent` と `model` だけ）は今回から L1 エラーになる（決定事項 2 から導かれる。他の repository への影響はリリースノートの Migration に書く）。
- 下流（runner・adapter・interactive terminal・preflight・resume の検証）は解決後の `Step` だけを見る。`Step` に `tier` を足すが、`agent` 等が `None` の tier 形 step が下流に届いたら `validate_workflow` が「未解決の tier」として拒否する（防御）。
- 設定の外部入力は Pydantic で検証する（AGENTS.md）。
- timeout はプロファイルに入れない（仮定）。

## 方針

### 変更範囲

| 区分 | 対象 |
|---|---|
| 新規 | `kaji_harness/profiles.py`（`TierBinding`・`Profile`・`ProfileSelection`・`select_profile`・`apply_profile`・`resolved_rows`・`format_resolved_table`・`write_profile_record`・`read_profile_name`） |
| 変更 | `kaji_harness/models.py`（`Step.tier`）、`kaji_harness/workflow.py`（L1 の排他規則、`_EXEC_FORBIDDEN_KEYS`、未解決 tier の防御）、`kaji_harness/config.py`（`[profiles]` の Pydantic 解析、`[execution] profile` と出どころ、local の `[profiles]` 拒否）、`kaji_harness/commands/parser.py`（`--profile`・`--show-resolved`）、`kaji_harness/commands/validate.py`、`kaji_harness/commands/run.py`、`kaji_harness/runner.py`（表の表示と `profile.json`）、`kaji_harness/commands/recover.py`（失敗 run の記録の名前で解決してから preflight）、`kaji_harness/recovery/gates.py`・`recovery/handler.py`・`series/runner.py`（`--profile` の引き継ぎ）、`kaji_harness/series/loader.py`・`commands/series.py`（解決して preflight、dry-run に名前） |
| 設定・YAML | `.kaji/config.toml`（6 プロファイル）、official 3 本・custom 2 本の tier 移行、variant 4 本の削除、`.github/labels.yml` の `wf:dev-thorough` 削除、追跡済み series `.kaji/series/568-570-verdict-start-research.yaml` の参照の移行（下の「追跡済み series の移行」） |
| 変更（再開・series） | `kaji_harness/state.py`（`session_agents`）、`kaji_harness/runner.py`（resume 前の agent 照合）、`kaji_harness/errors.py`（`SessionAgentMismatchError`）、`kaji_harness/recovery/gates.py`（`session_agent_mismatch` ゲート）、`kaji_harness/commands/series.py`・`series/loader.py`・`series/runner.py`（member ごとの実効プロファイル） |
| docs | 下の「影響ドキュメント」 |

### 処理の流れ

1. **設定**: `KajiConfig._load` が `[profiles]` を `_ProfilesSection`（Pydantic）で検証し `config.profiles: dict[str, Profile]` に入れる。`_parse_execution` は `profile` キーを読み、値と出どころ（tracked / local overlay）を `ExecutionConfig` に持つ（既存の `source()` と同じ仕組み）。overlay に `profiles` キーがあれば `ConfigLoadError`。
2. **YAML**: `_parse_workflow` が step ごとに 3 形のどれかを判定し、違反は L1 エラー。tier 形の effort の agent 別検証は、設定の読み込み時にプロファイル側で済ませる。
3. **解決**: `apply_profile` が tier 形の step を埋めた新しい `Workflow` を返す。tier が無ければ名前付きエラー。続けて呼び出し側が `validate_workflow`（L2）と `preflight_workflow`（L3）を解決後の workflow に対して呼び、エラーにプロファイル名を前置する。
4. **validate**: `--profile` 無しなら `config.profiles` の全名前（定義順）で 3 を繰り返す。プロファイルが 0 個で tier 形の step がある workflow はエラー。プロファイルが 0 個で直接形だけなら、今までどおり 1 回だけ確かめる。加えて、選択中の名前（config.local / config）が未定義ならエラー。
5. **run**: `cmd_run` が `select_profile(cli=args.profile, ...)` → `apply_profile` → 既存の provider 整合検証 → runner。runner は run_dir を確保した直後に `profile.json` を書き、表を表示する。
6. **再開**: argv を組み立てる 3 か所が親の `profile.json` から名前を読み、`--profile` を足す。`kaji recover` 自身の preflight も、失敗 run の記録の名前で解決してから行う。runner は resume の直前に session の生成元 agent を照合する（「再開時の session と agent の互換性」）。series は member ごとの実効プロファイルを先に決めてから preflight する（「series の実効プロファイル」）。

### workflow の移行（決定事項 7）

標準の 5 tier の割り当て（現在の `dev.yaml` の値の分布から決める）。

| tier | 役割 | 現在の典型値 |
|---|---|---|
| `create-strong` | 成果物を書く主な step | claude / opus / high |
| `create-standard` | 書く側の軽い修正・報告 | claude / opus / medium |
| `check-strong` | レビュー・本格的な検証 | codex / gpt-6.1-sol / high |
| `check-standard` | 修正確認・最終確認 | codex / gpt-6.1-sol / medium |
| `routine` | PR 作成・close などの定型 | codex / gpt-6-luna / medium |

| workflow | create-strong | create-standard | check-strong | check-standard | routine |
|---|---|---|---|---|---|
| `dev` | fix-ready, design, implement, fix-code, pr-fix | fix-design | review-ready, review-design, review-code, verify-code, review | verify-design, final-check, pr-verify | pr, close |
| `docs` | fix-ready, doc-update, doc-fix, pr-fix | – | review-ready, doc-review, review | doc-verify, final-check, pr-verify | pr, close |
| `incident` | investigate, fix | report | review | verify | – |
| `dev-small` | fix-ready, change, pr-fix | fix-change | review-ready, review-change, review | verify-change, pr-verify | pr, close |
| `starter-sync` | update-starter, release-starter | – | review-starter-update | – | – |

- 移行対象の 5 workflow では、agent を使う step をすべて tier 形にする（直接形を残さない）。上の表は現行 YAML の agent step と 1 対 1 に対応する（漏れは tests で検出する。テスト戦略）。
- resume の組（`fix-design`→`design`、`doc-fix`→`doc-update`、`doc-verify`→`doc-review`、incident の `fix`→`investigate`）は、すべてのプロファイルで同じ agent になるように対応を決める。崩れれば `kaji validate` の全プロファイル検査がプロファイル名付きで落とす。
- `dev` の `implement` の `timeout` を 6000 にする（`dev-thorough` を消すため。仮定）。`fix-code` は 3600 のまま。
- 移行で値が変わる step（例: `docs` の `pr`・`close` は claude/sonnet から routine = codex/gpt-6-luna へ）は許容する（決定事項 7）。
- `description` から variant への言及を消し、「品質優先・担当の入れ替えはプロファイルで選ぶ」と書く。

`.kaji/config.toml` のプロファイル（値は実装時点の YAML にある値から取る。#622 などでモデル名が変わっていればそれに合わせる）:

| プロファイル | 置き換える variant | create-strong | create-standard | check-strong | check-standard | routine |
|---|---|---|---|---|---|---|
| `default` | （標準） | claude/opus/high | claude/opus/medium | codex/gpt-6.1-sol/high | codex/gpt-6.1-sol/medium | codex/gpt-6-luna/medium |
| `claude-only` | – | claude/opus/high | claude/opus/medium | claude/opus/high | claude/opus/medium | claude/sonnet/medium |
| `codex-only` | `docs-thorough-codex` | codex/gpt-6-astra/high | codex/gpt-6-astra/high | codex/gpt-6-astra/high | codex/gpt-6-astra/medium | codex/gpt-6-luna/medium |
| `thorough` | `dev-thorough` | claude/opus/xhigh | claude/opus/xhigh | codex/gpt-6-astra/high | codex/gpt-6-astra/medium | codex/gpt-6-luna/medium |
| `thorough-swapped` | `dev-thorough-codex` | codex/gpt-6-astra/xhigh | codex/gpt-6-astra/high | claude/opus/xhigh | claude/opus/high | codex/gpt-6-luna/medium |
| `swapped` | `docs-codex` | codex/gpt-6.1-sol/high | codex/gpt-6.1-sol/medium | claude/opus/high | claude/opus/high | claude/sonnet/medium |

`[execution] profile` は `config.toml` に書かない（`default` という名前の既定に任せる）。

### 追跡済み series の移行（決定事項 7 の補完）

- `.kaji/series/568-570-verdict-start-research.yaml` の `workflow: .kaji/wf/custom/dev/dev-thorough.yaml`（2 か所）を `.kaji/wf/official/dev.yaml` に置き換える。品質優先で回したいときは、series に `--profile` が無いため、実行する人が `config.local.toml` の `[execution] profile = "thorough"` で選ぶ（series ファイル自体には選択を書かない）。ファイルの先頭にこの選び方をコメントで残す。
- 実装時に `git ls-files .kaji/series` で追跡済みの series を列挙し直し、削除する variant を参照するものが他にもあれば同じ規則で移す。追跡されていない手元の series（`main` の checkout にある未追跡ファイル）は対象外。

### 実装の順序（implement の attempt の上限内で区切れるように）

1. `Step.tier` と L1 規則 → 2. 設定（profiles・profile 選択）→ 3. `profiles.py`（選択・解決・表・記録）→ 4. validate / run / runner → 5. 再開の引き継ぎ・series → 6. YAML 移行・variant 削除・`config.toml` → 7. docs・ADR・CHANGELOG。各段で tests を足してコミットする。

## 重要判断 provenance

| 判断 | 採用した方針 | 出どころ・仮定 | 設計での具体化 |
|---|---|---|---|
| プロファイルの中身 | tier ごとに agent・model・effort | 決定事項 1（Issue 本文、show-and-grill 2026-12-06） | `[profiles.<p>.tiers.<t>] = {agent, model, effort}` の Pydantic 表 |
| step の書き方 | tier のみ／3 つ全部の直接形 | 決定事項 2 | 「agent 無し」形（exec / exec_script）を 3 つ目として明示。部分的な直接形と exec の tier も L1 エラー |
| ADR 011 | 取り下げ、新 ADR で置き換え | 決定事項 3 | ADR 014 を新設し、ADR 011 のステータスを「置き換え済み（Superseded by ADR 014）」にする |
| 標準 tier | 5 つ（create/check × strong/standard + routine） | 決定事項 4 | 各 workflow の step への割り当て表（方針 § workflow の移行） |
| tier・対応表の所在 | repository の `.kaji/config.toml` だけ。本体に既定なし | 決定事項 5 | `[profiles]` 不在 = 0 個。tier 使用時に選択なしならエラー |
| local の扱い | 選択だけ | 決定事項 6 | `config.local.toml` の `[profiles]` は `ConfigLoadError`（下の AI 仮定） |
| 移行の範囲 | official 3 + custom 2 を tier へ、variant 4 本削除 | 決定事項 7 | 6 プロファイルで variant を置き換え。`wf:dev-thorough` ラベル定義と docs の参照も消す |
| validate の範囲 | 全プロファイル／`--profile` で 1 つ | 決定事項 8 | 0 個のときの扱い、選択中の名前の未定義検査を追加 |
| 自動の再開 | 名前だけ引き継ぎ、中身は再開時点 | 決定事項 9 | 子 argv に `--profile` を足す方式。記録が無い・null なら足さない。session の生成元 agent との不一致は起動前に止める（下の行） |
| 見せ方 3 か所 | validate のオプション、run 開始時、run の記録 | 決定事項 10 | `--show-resolved`、stdout の表、`runs/<run_id>/profile.json`（schema_version 1） |
| local の `[profiles]` | エラー | **AI 仮定**（Issue が「設計で決める」と委任）。根拠: 既存の `[watch]` は local で警告して無視する（`config.py::_parse_watch`）が、プロファイルは無視すると「選んだ名前が無い」という別の場所のエラーになり原因が分かりにくい。1 行で直せるため fail-loud を選ぶ。review-design で確認 | メッセージで定義場所と選び方を案内 |
| 選択の優先順位 | `--profile` ＞ local ＞ tracked ＞ `default` | Issue「仮定」（AI 仮定として Issue に記載済み） | 出どころ `source` を記録・表示。明示名の未定義は常にエラー |
| 表示オプション名・記録ファイル名 | `--show-resolved`、`profile.json` | **AI 仮定**（Issue「設計で決める」）。名前は後で安く変えられる two-way door。review-design で確認 | 形式は上記 JSON |
| timeout | プロファイルに入れず、dev の implement を 6000 | Issue「仮定」 | `fix-code` は 3600 のまま |
| exec 系 step | tier を持たない | Issue「仮定」 | `_EXEC_FORBIDDEN_KEYS` に `tier`。exec_script skill の step は「agent 無し」形 |
| series | `--profile` を足さない、dry-run に名前 | Issue「仮定」 | series の再開も `--recovery-parent` 経路なので名前を引き継ぐ（決定事項 9 と同じ規則）。member ごとの実効プロファイルを preflight・再開判断・子 argv で揃える（review-design Finding 4） |
| 再開時の session の互換性 | 生成元 agent を記録し、不一致なら起動前に止めて人に渡す | 決定事項 9（中身は再開時点の設定）からの補完。停止を選んだのは **AI 仮定**: 別 agent の session を渡すと失敗か誤動作になり、黙って新しい session を始めると resume の前提（前の文脈）が崩れるため。記録の無い旧 session は互換性不明として同じく止める（verify-design の Finding 3 残件への対応。推定はしない）。verify-design で確認 | `session_agents` の記録、`SessionAgentMismatchError`、`session_agent_mismatch` ゲート |
| 追跡済み series の参照 | `dev-thorough` → `official/dev.yaml`、選択は local の `[execution] profile` | 決定事項 7 と設計前の影響確認コメント（issuecomment-7459379813） | series ファイルに選択は書かない（series に `--profile` が無いという Issue「仮定」に従う） |
| 各プロファイルの具体値 | 既存 variant の値から写す | **AI 仮定**（モデルの選定は範囲外のため、新しい値を選ばず既存の値を写す）。`.kaji/config.toml` の値なので安く直せる。review-design で確認 | 方針の表 |
| 削除した variant への参照の掃除範囲 | README・skill・docs・tests・labels | 完了条件 | `CHANGELOG.md` の過去の版の記述と `experiments/` の計測記録は履歴なので書き換えない（下の AI 仮定） |
| 履歴の扱い | CHANGELOG の既存エントリ・`experiments/wf-token-usage/baseline.md` は残す | **AI 仮定**。根拠: 過去の事実の記録で、書き換えると履歴が壊れる。review-design で確認 | Unreleased に削除と移行手順を書く |

未決の one-way door は無い。名前・形式・エラーか無視か・具体値は、どれも後で安く直せる。

## テスト戦略

### 変更タイプ

- runtime のコード変更（設定の解析、workflow の解析と解決、CLI、run の記録、再開の argv）と、workflow YAML・設定・docs の変更。

### runtime のコード変更

#### Small テスト

- `_parse_workflow`: tier 形・直接形・agent 無しを受け付ける。混在（tier + model 等）、部分的な直接形（agent + model だけ、effort だけ等）、exec step の tier、tier の形式違反を L1 エラーにする。
- 設定の解析（`tmp_path` の TOML）: `[profiles]` の正常系、agent の不正・effort の不正（agent 別）・余分なキー・tier 0 個・名前の形式違反をプロファイル名付きのエラーにする。`[profiles]` 無しは 0 個。`config.local.toml` の `[profiles]` は `ConfigLoadError`。`[execution] profile` の local 上書きと出どころ。
- `select_profile`: 優先順位（cli ＞ local ＞ tracked ＞ `default` ＞ none）。明示名が未定義ならエラー。none で tier 使用ならエラー、直接形だけなら通る。
- `apply_profile`: tier 形の step に agent・model・effort が当てはまる。直接形・agent 無しはそのまま。tier が無ければプロファイル名・step・tier 付きのエラー。プロファイル 0 個で tier を使うと補わずにエラー（本体に既定が無いこと）。
- 解決後の L2: resume 先と agent が食い違うプロファイルで、プロファイル名付きのエラー。未解決の tier step が `validate_workflow` に届いたら拒否する。
- 表の整形と `profile.json` の内容（tier 形・直接形・agent 無しの行、`profile: null`）。
- 再開の argv: `build_child_argv` と series の再開が、親の記録の名前を `--profile` で渡す。記録が無い・null なら渡さない。
- session の互換性: `session_agents` の保存と読み込み（記録の無い旧 state も読める）。resume 先の記録の agent と今回の agent が違えば adapter を呼ぶ前に `SessionAgentMismatchError`（step・resume 先・両 agent・プロファイル名・`--from` の案内を含む）。一致したときだけ今までどおり session ID を渡す。記録の無い session（`session_agents` を持たない旧形式の state、または該当 step の記録が無い）は agent が同じでも違っても起動前に `SessionAgentMismatchError`（記録の agent は `unknown`）で止まる。安全ゲートが `session_agent_mismatch` で再試行を拒否する。
- series の実効プロファイルの決定: fresh / pending は現在の選択、failed / interrupted（と `running` のまま残った member）の再開は親の記録の名前、記録が無ければ現在の選択、記録が壊れていれば起動前に止める。

#### Medium テスト

- `kaji validate`（CLI を subprocess か `main()` で、実ファイルの設定と YAML）: `--profile` 無しで全プロファイルを確かめ、1 つでも欠ければプロファイル名付きで失敗。`--profile` 有りはその 1 つだけ。`--show-resolved` の表。選択中の名前が未定義なら失敗。
- `kaji run`（既存の runner の Medium テストの仕組み、agent はスタブ）: 選ばれたプロファイルの値で step が実行される（adapter に渡る agent・model・effort）。開始時の表の表示と `runs/<run_id>/profile.json`。`--profile` の優先。手で `--from` しても親の名前を引き継がない。
- `make check` の `validate-workflows`（tracked な `.kaji/wf/**/*.yaml` を `kaji validate` に渡す）が、`--profile` 無しの既定により全プロファイルでの検査になる。
- 移行後の実 YAML: `.kaji/wf/` の全 workflow を `.kaji/config.toml` の全プロファイルで解決・検証して通る（既存の workflow inventory / contract テストを tier 対応に直す）。削除した variant を参照する tests（`test_dev_workflow.py`・`test_wf_token_usage.py`・`test_issue_start*.py`・`test_labels_yml.py`・`test_series_models.py` と series の fixture）を直す。
- 直接形の既存の YAML・tests がそのまま通る（回帰）。
- 移行の網羅性: 移行対象の 5 workflow で、agent を使う step（exec / exec_script の step を除く）がすべて tier 形であること。`claude-only` / `codex-only` で解決すると、全 agent step がそれぞれ `claude` / `codex` だけになること（`docs.pr-fix` のような漏れを検出する）。
- 追跡済み series: `git ls-files .kaji/series` の全 series が、存在する workflow だけを参照し、`kaji validate-series` を通ること（`validate-workflows` は `.kaji/wf` しか見ないため別に確かめる）。
- 再開の結合（Medium、agent はスタブ）: (a) 親の run が `claude-only` → 自動再開の子が `--profile claude-only` で起動し、再開時点の設定の model / effort が adapter に渡る。(b) 人が手で `kaji run --from` すると継承せず現在の選択を使う。(c) Claude で `design` → `review-design` 失敗 → create 系を Codex に変えた設定で再開 → RETRY で `fix-design` に進むと、Codex の resume argv を組み立てる前に `SessionAgentMismatchError` で止まる。(d) 手で別プロファイルを選んで `--from review-design` した場合も (c) と同じく止まる。(e) 旧形式の state（`session_agents` 無し、`design` の旧 Claude session ID だけ）を用意し、tier の `dev.yaml` と `codex-only` で `--from review-design` → RETRY → `fix-design` に進むと、Codex の resume argv を組み立てる前に記録なし（`unknown`）として止まり、`--from design` が案内される。続けて `--from design` で再開すると `design` が新しい session と agent を記録し、その後の `fix-design` は止まらずに resume する。
- series の結合（Medium、CLI の `cmd_run_series` / `cmd_validate_series`、子 run はスタブ）: (a) 再開する member の親が `claude-only` で現在の選択が別のとき、その member は `claude-only` で preflight・起動され、dry-run に `inherited` と表示される。(b) 現在の選択だけが当該 workflow の tier を持たないとき、継承名で再開する member は通り、同じ workflow の未着手 member は member・プロファイル名付きで止まる。(c) 継承名が設定から削除されていれば、どの member も起動する前に止まる。(d) `--resume` 無しと `validate-series` は全 member が現在の選択。

#### Large テスト

- 追加しない。この変更は外部サービス（GitHub API・実エージェント CLI）との接続の仕方を変えない。解決はファイルを読む処理と argv の組み立てで閉じており、Medium（実ファイル・実 CLI のエントリポイント・subprocess の argv）で決定的に確かめられる。実エージェントでの run は、この Issue 自体を含む以後の通常の run が使う経路と同じで、別の性質を検証しない。

### 長時間 acceptance の配置

- なし。入れ子の `kaji run`、外部エージェントを含む dogfooding、環境ごとの繰り返しの受け入れを必要としない。検証は pytest と `make check` だけで、既存の implement の attempt の中で終わる。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | あり | ADR 014（tier とプロファイル）を新設。ADR 011 のステータスを Superseded にして ADR 014 を参照 |
| docs/ARCHITECTURE.md | 確認 | workflow 読み込みの流れに「プロファイルの解決」の段を足す記述があれば更新 |
| docs/dev/ | あり | `workflow-authoring(.ja).md`（step の 3 形・tier）、`workflow_guide(.ja).md`・`labels(.ja).md`（variant と `wf:dev-thorough` の削除）、`workflow_overview` に variant の言及があれば更新 |
| docs/reference/ | あり | `configuration(.ja).md`（`[profiles]`・`[execution] profile`・local の扱い）。`python/naming-conventions.md` の variant 名の例を直す |
| docs/cli-guides/ | あり | `run-status(.ja).md` か該当ガイドに `--profile`・開始時の表・`profile.json`。`failure-recovery(.ja).md`・`watch(.ja).md` に再開時の引き継ぎ |
| docs/concepts/ | あり | `ai-docs-management(.ja).md` の variant 言及 |
| README.md / README.ja.md / llms.txt / docs/README(.ja).md | あり | variant の列挙をプロファイルの説明に置き換える |
| .claude/skills/ | あり | `review`・`review-poll`・`issue-small-change-execute` の SKILL.md の `dev-thorough*` の言及 |
| .github/labels.yml | あり | `wf:dev-thorough` の定義を削除 |
| CHANGELOG.md | あり | `[Unreleased]` に追加・削除と **Migration**（直接形の部分指定はエラーになる、tier の標準 YAML を取り込むなら `.kaji/config.toml` に `[profiles]` を足す、variant は `--profile` / `[execution] profile` に置き換える、導入前に保存された session を resume する step は互換性不明で止まるので生成元 step から `--from` でやり直す） |
| AGENTS.md | なし | 規約・ルーティングは変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL・パス | 根拠（引用・要約） |
|---|---|---|
| Issue #612 本文（決定事項 1–10・仮定・完了条件） | https://github.com/apokamo/kaji/issues/612 | 「プロファイルは tier ごとに agent・model・effort の 3 つを決める」「`config.local.toml` ではプロファイルを選ぶだけ」「自動の再開は…プロファイル名を引き継ぐ。引き継ぐのは名前だけ」ほか、本設計の全決定の出どころ |
| ADR 011 | docs/adr/011-workflow-overlay-single-layer.md | 「variant 間の差分行キーは `effort` / `model` / `name` / `agent` …のみ。`steps` / `cycles` / `on` 遷移…の差はゼロ」— 値だけの variant をプロファイルで置き換えられる根拠。決定事項 3 で Superseded にする対象 |
| step の現在の解析 | kaji_harness/workflow.py（`_parse_workflow`、`_EXEC_FORBIDDEN_KEYS`、`validate_workflow` の resume の agent 一致検査） | effort の agent 別検証は agent が書かれた step でだけ行う。resume は「agents differ」を L2 で拒否する — 解決後に L2 を回す必要の根拠 |
| エージェントの能力表 | kaji_harness/agents.py（`AGENT_CAPABILITIES`） | claude: low〜max、codex: none〜xhigh、antigravity: low〜high の `effort_allowed` — プロファイルの effort 検証に使う |
| 設定の読み込みと local overlay | kaji_harness/config.py（`_parse_execution` の per-key マージ、`_parse_watch` の local 無視） | `[execution]` は local の同じキーが上書きする。`[watch]` は local で警告して無視する前例 |
| exec_script の step の扱い | kaji_harness/preflight.py（agent 無しと exec_script の検査） | agent 無しで exec_script が無ければエラー、exec_script の step の agent 等は警告して無視 — 「agent 無し」形の根拠 |
| 自動の再開の argv | kaji_harness/recovery/gates.py（`build_child_argv`。呼び出し元 commands/recover.py・recovery/handler.py）、kaji_harness/watch/service.py（`kaji recover` を起動）、kaji_harness/series/runner.py（再開経路の `extra_argv`） | 再開はどちらも `kaji run ... --from ... --recovery-root ... --recovery-parent ...` を組み立てる — `--profile` を足す一点 |
| 現在の workflow の値 | .kaji/wf/official/*.yaml、.kaji/wf/custom/**/*.yaml | 移行の割り当て表とプロファイルの具体値の出どころ |
| 変更履歴の形式 | CHANGELOG.md（`## [Unreleased]`、既存の `**Migration**:` の箇条） | リリースノートの元になる箇所 |
| TOML の仕様 | https://toml.io/en/v1.0.0#inline-table | inline table `{ agent = "...", ... }` は 1 行で書く表 — プロファイルの書き方 |
| Pydantic の extra forbid | https://docs.pydantic.dev/latest/concepts/config/ | `extra='forbid'` で未知のキーを検証エラーにできる — プロファイル表の余分なキーの拒否 |

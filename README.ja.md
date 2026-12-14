# kaji

言語: [English](README.md) | 日本語

[![PyPI](https://img.shields.io/pypi/v/kaji)](https://pypi.org/project/kaji/)
[![Downloads](https://img.shields.io/pypi/dm/kaji)](https://pypi.org/project/kaji/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue)](LICENSE)

https://github.com/user-attachments/assets/b1e3fb2e-6b92-4798-8f4c-0227b0727ce1

<p align="center">
  <a href="docs/assets/demo.mp4">ターミナルデモを見る（MP4）</a>
</p>

Claude Code、Codex、Antigravity CLIのための closed-loop agentic development。

kajiは、Issueを起点に、設計 -> 実装 -> レビュー -> 修正 -> 検証 -> PR までを
再開可能なワークフローとして実行するAIエージェントオーケストレータです。
human-in-the-loop の判断ポイントと、`verdict.yaml` などのartifact-backed verdictにより、
AIエージェントの作業をブラックボックスにせず運用できます。

**1回のrunで起きること。** `kaji run .kaji/wf/official/dev.yaml <issue-id>` は、
GitHub Issueをレディネスレビューから、設計、実装、コードレビュー、PR、PRレビューを経て
closeまで進めます。多くのstepはskillを使ってClaude Code、Codex、Antigravity CLIの
いずれかを実行し、一部のstep（PRのレビュー状態をpollingするstepなど）はコマンドを直接
実行します。どのstepも `PASS`・`RETRY`・`BACK`（または `BACK_IMPLEMENT` のような名前付きの
変種）・`ABORT` などのverdictで終わります。kajiはそのverdictを読み、workflow YAMLから
次のstepを選びます。レビューのループは決めた回数で止まります。

**runの後に手元に残るもの:**

- PRとそのcommit。最後の `close` stepがPRをmergeし、作業branchとworktreeを削除する
- Issue上: Issue本文に追記されるPR番号と設計書（`draft/design/` の版、または `docs/`
  へ昇格した版）、およびレディネスレビュー・設計レビュー・コードレビュー・最終チェック
  などのstepが投稿する報告コメント（末尾にそのstepのverdict）
- step の attempt ごとのディレクトリ
  `.kaji-artifacts/<issue>/runs/<run_id>/steps/<step>/attempt-NNN/`。`verdict.yaml`、
  `result.json`、stepの出力（`stdout.log` / `console.log`、interactive runnerでは
  `terminal.log`）が入る。agent stepには、agentに渡したpromptの `prompt.txt` も残る。
  これらで各遷移の理由を確認できる

runが止まった場合は、`--from <step>` で指定したstepから再実行できます。そのstepの前提は
そのまま必要です。前のagent sessionを引き継ぐstep（例: `design` を引き継ぐ `fix-design`）
にはそのsessionが要り、反復上限に達したレビューのループには `--reset-cycle` も要ります。
[workflowを実行する](#workflowを実行する) を参照してください。

**次に読む:** [Quick start](#quick-start) · [仕組み](#仕組み) ·
[安定性と破壊的変更（英語）](docs/reference/stability.md)

> `kaji` は日本語の「舵」です。人間が方向を決め、エージェントが作業を進めます。

## Quick start

最短の経路は、対象リポジトリのルートで AI エージェント（Claude Code、Codex など）に次のように依頼することです。

```text
Install kaji in this repository by following https://github.com/apokamo/kaji/blob/main/INSTALL.md
```

[INSTALL.md](https://github.com/apokamo/kaji/blob/main/INSTALL.md)（英語）は、読み取りだけの調査から `uv tool install kaji`、`kaji init`、`kaji doctor`、最初の Issue を経て最初の `kaji run` までを AI に案内し、外部への変更の前には必ず利用者の承認を求めます。既存の `AGENTS.md`、`CLAUDE.md`、独自 skill は保持し、開発手順が文書にない場合に限り、同梱の `/kaji-onboard` skill が手順の行を提案します。以下は同じ流れを手で行う手順です。

### 前提

- Python 3.11以上
- `uv`
- 使用したいagentのClaude Code、Codex、Antigravity CLI（`agy`）
- GitHub Issue / PR連携を使う場合は認証済みの `gh` 2.50.0以上
- interactive terminal runnerを使う場合は [Herdr](https://herdr.dev/) 0.8.2以上
- 対象リポジトリに `.claude/skills/` 配下のkaji skillがあること

Claude Codeを使う場合、kajiのagent向け指示は `AGENTS.md` にあります（ルートの `CLAUDE.md` はありません）。
Claude Codeが `AGENTS.md` を読むのは次の条件を満たすときだけです。

- Claude Code 2.1.277以上。Amazon Bedrockやtelemetry無効など一部のセッションでは2.1.281以上が必要です。
- `/config` のProject instructionsが既定（`claude-md-or-agents-md`）のときは、作業フォルダか上位のフォルダに
  `CLAUDE.md`（`CLAUDE.local.md`・`.claude/CLAUDE.md` を含む）があると `AGENTS.md` を読みません。
  両方を読むには `claude-md-and-agents-md` を選びます。
- `AGENTS.md` を読む組み込みpluginを `/plugin` で無効にすると読みません。
- 2.1.276以前から更新した直後の最初のセッションでは読まない場合があります。

詳しくは [Choose which instruction files load](https://code.claude.com/docs/en/memory#choose-which-instruction-files-load)
と [When AGENTS.md support is unavailable](https://code.claude.com/docs/en/memory#when-agentsmd-support-is-unavailable)
を参照してください。

### kajiをインストールする

PyPIからインストールします。

```bash
uv tool install kaji
kaji --help
```

未リリースの開発版を確認する場合は、Gitからインストールします。

```bash
uv tool install git+https://github.com/apokamo/kaji.git
```

### kajiを更新する

インストール済みのkajiは `uv tool upgrade` で更新し、uvが更新した `kaji` の版を確かめます。

```bash
uv tool upgrade kaji
"$(uv tool dir --bin)/kaji" --version
```

2行目は、uv toolのbin directory（既定は `~/.local/bin`）にある `kaji` を直接実行します。
単に `kaji --version` を実行すると、PATHで最初に見つかる `kaji` の版が表示されます。
これはプロジェクトの `.venv` の `kaji` など、別のインストールのことがあります。

インストール済みの状態で `uv tool install kaji` をもう一度実行しても更新されません。
exit 0で `Installed 1 executable: kaji` と表示しますが、古い版のままです。

版を固定してインストールした場合（例: `uv tool install kaji==0.23.0`）、
`uv tool upgrade kaji` は `Nothing to upgrade` と表示して更新しません。
最新版を入れ直します。

```bash
uv tool install kaji@latest
"$(uv tool dir --bin)/kaji" --version
```

workflowをプロジェクトの `.venv` など別の `kaji` で実行する場合も、globalの `kaji` を更新してください。
interactive terminal runnerでは、agent stepは `kaji verdict publish` でverdictを公開します。
このときagentがコマンドを実行するshellのPATHで最初に見つかる `kaji` が使われます。
このshellはshellのprofileを読み込み、`uv tool` が `kaji` を置く `~/.local/bin` をPATHの先頭に置くことがあります。
globalの `kaji` が古いと、`invalid choice: 'verdict'` などで失敗し、stepはverdictを公開できません。
globalの `kaji` は、workflowを実行する `kaji` と同じ版以上にそろえてください。
PATH上の `kaji` は `which -a kaji` で一覧できます。

CLIを更新しても、`kaji init` が各リポジトリにコピーしたworkflowやskillは変わりません。
リポジトリごとに作業をcommitしてから、`kaji update` で新しい版にそろえます。
編集していないファイルだけを更新し、衝突が1つでもあれば何も書きません
（[Updating kaji's assets](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#updating-kajis-assets)）。

```bash
kaji update --dry-run    # 追加・更新・削除・衝突を確認する
kaji update              # 確認してから適用する（端末が無い場合は kaji update --yes）
```

### 対象リポジトリを設定する

kajiを実行したいリポジトリに `.kaji/config.toml` を追加します。
下の例で使う `.kaji/wf/official/dev.yaml` は、PR作成、PR review polling、Issue closeまで扱う
GitHub前提のworkflowです。

```toml
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
worktree_prefix = "kaji"

[execution]
default_timeout = 1800
agent_runner = "headless"
interactive_terminal_close_on_verdict = true

[provider]
type = "github"

[provider.github]
repo = "<owner>/<name>"
default_branch = "main"
git_remote = "origin"
```

`.kaji/config.toml` の全設定項目、overlay、利用可能なkeyの詳細は
[設定リファレンス](docs/reference/configuration.md)（英語正本、[日本語版](docs/reference/configuration.ja.md)）を参照してください。

skillは `.claude/skills/` に配置します。他agent向けのskill directoryは、
同じcanonical skill fileへのsymlinkとして構成できます。

### workflowを実行する

workflow fileは各リポジトリの `.kaji/wf/` から実行します。配置は所有権で分かれ、
`.kaji/wf/official/**` はkajiが提供・更新・テストする公式workflow、`.kaji/wf/custom/**` は
リポジトリ利用者が所有するworkflowです。`official/**` を直接編集せず、`custom/**` へ
コピーして管理してください（正本:
[workflow-authoring.md](docs/dev/workflow-authoring.md#file-layout)）。このリポジトリでは
GitHub前提の公式workflowとして `.kaji/wf/official/dev.yaml`、`.kaji/wf/official/docs.yaml` を、
リポジトリ固有のworkflowとして `.kaji/wf/custom/dev/dev-small.yaml` などを置いています。
step は `tier` を宣言し、担当の agent・model・effort は `.kaji/config.toml` の `[profiles]` で決めます。
プロファイルは `kaji run --profile <name>` か `.kaji/config.local.toml` の `[execution] profile` で選びます
（[configuration.ja.md](docs/reference/configuration.ja.md)）。
設定済みの新規プロジェクトには
[kaji-starter-python](https://github.com/apokamo/kaji-starter-python) または
[kaji-starter-typescript](https://github.com/apokamo/kaji-starter-typescript)
を使い、[Python Starterガイド](docs/guides/python-starter.ja.md) または
[TypeScript Starterガイド](docs/guides/typescript-starter.ja.md)に従ってください。

`dev.yaml` の例は、GitHub Issueが存在し、必要なskillがあり、選択するagent CLIが使え、
`/kaji-issue-create` が完了していることを前提にします。`kaji-issue-start` はworkflow内で実行します。

workflowを実行:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id>
```

特定stepから再開:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --from fix-code
```

単一stepだけ実行:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --step review-code
```

明示した順序で複数の GitHub Issue を実行:

```bash
kaji validate-series .kaji/series/my-series.yaml
kaji run-series .kaji/series/my-series.yaml --dry-run
kaji run-series .kaji/series/my-series.yaml
# 停止・中断後
kaji run-series .kaji/series/my-series.yaml --resume
```

`/kaji-series-create <issue>... --id <series-id>` は、本実行を開始せず検証済み定義を生成する。
runner は前段 workflow の正常終了と Issue の `closed/completed` を確認した場合だけ次へ進む。

### kaji自体を開発する

別リポジトリでkajiを使うのではなく、kaji自体を開発する場合だけ、この手順を使います。

```bash
git clone https://github.com/apokamo/kaji.git
cd kaji
uv sync
source .venv/bin/activate
kaji --help
```

## なぜkajiか

AI coding agentは強力ですが、一発プロンプトだけでは開発プロセスを統制しにくいです。
設計するタイミング、レビューするタイミング、修正するタイミング、止めるタイミング、
そして人間が判断すべきタイミングを、agentの外側で管理する必要があります。

kajiはその層を提供します。

- 開発プロセスをworkflow YAMLとして定義する
- 各agent stepをClaude Code、Codex、Antigravity CLIへ割り当てる
- 無限チャットではなく、上限付きの review -> fix -> verify ループにする
- 判断結果を構造化されたverdict artifactとして残す
- 中断した作業を特定stepから再開する
- 重要な判断ポイントは人間に残す

Beyond vibe coding: kajiはAI支援開発に、loop、log、quality gateを与えます。

## 仕組み

```mermaid
flowchart TB
  Issue["Issue"] --> Ready{"Ready gate"}
  Ready -- "PASS" --> Start["Issue start"]
  Ready -- "RETRY" --> FixReady["Fix ready"]
  FixReady --> Ready

  Start --> Design["Design"]
  Design --> DesignReview{"Design review"}
  DesignReview -- "PASS" --> Baseline["Baseline check"]
  DesignReview -- "RETRY" --> FixDesign["Fix design"]
  FixDesign --> VerifyDesign["Verify design"]
  VerifyDesign -- "PASS" --> Baseline
  VerifyDesign -- "RETRY" --> FixDesign
  Baseline -- "PASS" --> Implement["Implement"]

  Implement -- "PASS" --> CodeReview{"Code review"}
  Implement -- "RETRY" --> Implement
  Implement -- "BACK" --> Design
  CodeReview -- "PASS" --> FinalCheck["Final check"]
  CodeReview -- "RETRY" --> FixCode["Fix code"]
  CodeReview -- "BACK" --> Design
  CodeReview -- "BACK_IMPLEMENT" --> Implement
  FixCode --> VerifyCode["Verify code"]
  VerifyCode -- "PASS" --> FinalCheck
  VerifyCode -- "RETRY" --> FixCode

  FinalCheck -- "PASS" --> PR["Pull request"]
  FinalCheck -- "RETRY" --> FinalCheck
  FinalCheck -- "BACK_DESIGN" --> Design
  FinalCheck -- "BACK_IMPLEMENT" --> Implement

  PR -- "PASS" --> ReviewPoll{"PR review poll"}
  PR -- "RETRY" --> PR
  ReviewPoll -- "PASS" --> Close["Issue close"]
  ReviewPoll -- "RETRY" --> PRFix["PR fix"]
  ReviewPoll -- "BACK_FALLBACK" --> Review["Fallback review"]
  PRFix --> PRVerify["PR verify"]
  PRVerify -- "PASS" --> Close
  PRVerify -- "RETRY" --> PRFix
  Review -- "PASS" --> Close
  Review -- "RETRY" --> PRFix
```

各agent stepはverdictを返します。

| Verdict | 意味 |
|---------|------|
| `PASS` | 次のstepへ進む |
| `RETRY` | 現在の問題を修正し、再検証する |
| `BACK` | 設計や実装など、前のフェーズへ戻る |
| `ABORT` | 理由を明示してworkflowを停止する |

harnessは `verdict.yaml` などの構造化出力を読み、attempt artifactを記録しながら、
各verdictから次のworkflow stepを決定論的に進めます。

## 主な機能

- **Multi-agent workflow orchestration**: 1つのworkflow定義からClaude Code、Codex、Antigravity CLIを呼び分ける
- **Closed review loops**: review -> fix -> verify の閉じたサイクルでレビュー指摘を収束させる
- **Interactive terminal runner**: 通常のCLI agentをHerdr paneで起動し、kajiがartifact-backed verdictを監視してraw terminal logを記録する
- **Headless runner**: CI的な非対話実行に向いた既存のheadless経路も維持する
- **Deterministic exec steps**: LLMが不要なstepはsubprocessとして直接実行する
- **Artifact-primary verdicts**: `verdict.yaml` を優先し、必要に応じてIssue commentやstdoutへfallbackする
- **Issue and PR lifecycle**: GitHub Issue、branch、PR、review、closeの流れを扱う
- **TDD and docs-as-code**: 実装、レビュー、テスト、ドキュメント更新を同じプロセスに載せる

## 他のツールとの違い

kajiは、汎用的なagent platformやswarm frameworkよりも、意図的に対象を絞っています。
既存のcoding-agent CLIを使いながら、リポジトリのIssueからPRまでの開発プロセスを
明示的で、上限があり、再開可能で、監査可能なものにすることへ集中しています。
以下は機能の有無ではなく、各ツールが第一級の抽象として何を中心に置くかの比較です。

| 比較軸 | kaji | [Ruflo](https://github.com/ruvnet/ruflo)（旧claude-flow） | [OpenHands](https://docs.openhands.dev/openhands/usage/agent-canvas/overview) | [Claude Code subagents](https://code.claude.com/docs/en/sub-agents)単体 |
|---|---|---|---|---|
| 中心となる抽象 | リポジトリが所有するIssue-to-PR開発workflow | Claude CodeとCodexのためのagent meta-harness | coding-agent runtimeとSDK、およびcontrol surfaceとしてのAgent Canvas | Claude Code session内で委譲される専門agent |
| オーケストレーションモデル | 名前付きstepと遷移を持つ明示的なworkflow YAML。各agent stepをClaude Code、Codex、Antigravity CLIへ割り当て可能 | routing、swarm topology、plugin、loop、共有memory | agent conversation、automation、SDKでプログラム可能なworkflow。Agent CanvasはACP互換agentも実行可能 | 親sessionが、別contextを持つagentへ並列またはnestedな作業を委譲 |
| レビューの収束 | review -> fix -> verify cycleに反復上限と上限到達時の挙動を明示 | autonomous loop、consensus mechanism、再利用可能なworkflow plugin | [実験的なCritic](https://docs.openhands.dev/openhands/usage/agent-canvas/critic)が作業をscore化し、上限付きiterative refinementを実行可能。SDKで独自loopも構成可能 | prompt、hook、委譲agentでレビューを構成できるが、subagentという仕組み自体はIssue-to-PRのreview lifecycleを規定しない |
| 状態と再開 | 構造化された`PASS`、`RETRY`、`BACK`、`ABORT` verdict、attemptごとのartifact、名前付きworkflow stepからの再開 | 永続memory、agent state、telemetry、cross-session restoration | 型付きconversation event、conversationの永続化と再開、critic score、automation history | 結果を親へ返し、保持中のClaude Code session内でsubagent contextとtranscriptを再開可能 |
| 制御境界 | 名前付き遷移と明示的な停止・上限到達状態により、IssueやPRの判断にhuman gateを維持 | hook、security control、audit機能、circuit breakerによりautonomous coordinationを統制 | action confirmation、pause/resume、sandbox選択、automation管理 | agentごとのtool、permission、hook、親sessionによる監督 |
| 導入時の出発点 | [`kaji-starter-python`](https://github.com/apokamo/kaji-starter-python)リポジトリ一式がworkflow、skill、`AGENTS.md`、開発規約、test、lint、type check、Make targetを接続済み | `ruflo init`がagent、plugin、MCP連携、hook、memory、関連serviceをscaffold | SDKとplatformのquickstart、plugin、automation、sandbox backend、exampleを、teamのprocessに合わせて構成 | 再利用可能なagent定義。repository workflowとquality gateはproject側で選択 |
| 適した用途 | 既存のcoding-agent CLI上に、統制された再現可能なIssue-to-PR processを置きたいteam | coordination、memory、swarm behaviorを中心とする広範または動的なmulti-agent system | coding-agent runtime、sandbox、browser UI、SDK、hosted automationが必要なteam | Claude Code内での軽量な専門化と並列委譲 |

これらのツールは排他的ではありません。Claude Code subagentはkajiのstep内で作業できます。
主な要件が広範なagent coordination、プログラム可能またはmanagedなruntime、sandbox実行で
あれば、RufloやOpenHandsを中心に据える方が適する場合があります。

kajiが中心に置くのは開発プロセスそのものです。phase、上限付きfeedback loop、永続的な
verdict、step単位の再開、人間が制御する遷移を明示します。starter repositoryはこれらを
接続済みのsystemとして提供するため、teamはすべての接続を一から設計せず、実際に動く
workflow guardとquality gateから始められます。

kajiは、[pstack](https://github.com/cursor/plugins/tree/main/pstack) のようなskill集とも
異なります。skill集はagentのsessionの中で動き、agentがskillを読んで次に何をするかを決めます。
kajiはagentの外で動きます。agent stepではskillを指定してagentを起動し、それ以外のstepでは
コマンドを直接実行します。どのstepのあとも、kajiはそのverdictを読み、workflow YAMLに書かれた
遷移に従って、毎回同じ規則で次のstepへ進めます。kajiのagent stepはそれぞれskillを実行する
ため、両者は併用できます。skill集のskillがkajiのagent stepの中で作業を担えます。

## 拡張性

kajiは現在、Claude Code、Codex、Antigravity CLIを中心に対応しています。runnerとworkflow modelは、
実際の需要があるcoding-agent CLIを追加できるように設計しています。

このループに組み込みたい別のcoding agentがあれば、ぜひIssueで教えてください。
どのようなworkflowで使いたいかも含めてリクエストしてもらえると助かります。

## Interactive terminal runner（Herdr）

headless runnerではなく、通常のClaude Code、Codex、Antigravity CLI sessionをHerdr pane内で
起動したい場合に使います。Antigravity step は単発実行のみで、workflow の `resume:` は
validation 時に拒否されます。

> [!IMPORTANT]
> tmux backend は削除されました（0.23.0 で非推奨化）。`interactive_terminal_backend = "tmux"` は
> headless 実行でも config 読み込みエラーになります。`.kaji/config.toml` と `.kaji/config.local.toml` の
> 両方で変更または削除してください。詳細は
> [Migrating from tmux](docs/cli-guides/interactive-terminal-runner.ja.md#migrating-from-tmux)。

```toml
[execution]
default_timeout = 2400
agent_runner = "interactive_terminal"
interactive_terminal_backend = "herdr"   # 任意。herdr が既定かつ唯一の backend
interactive_terminal_close_on_verdict = true
```

Herdr pane内で実行します。

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --agent-runner interactive-terminal
```

runnerは管理対象paneを開き、PTY recorderでraw terminal transcriptを記録し、`verdict.yaml` を待ってworkflowを進めます。
ライブ観察、subscription CLI利用、agent挙動のデバッグに向いています。

詳細:
[Interactive Terminal Runner](docs/cli-guides/interactive-terminal-runner.md)

## workflow例

```yaml
name: minimal-code-review
description: "Bounded implement -> review -> fix -> verify loop"
execution_policy: auto

cycles:
  code-review:
    entry: review-code
    loop: [fix-code, verify-code]
    max_iterations: 3
    on_exhaust: ABORT

steps:
  - id: implement
    skill: kaji-issue-implement
    agent: claude
    on:
      PASS: review-code
      ABORT: end

  - id: review-code
    skill: kaji-issue-review-code
    agent: codex
    on:
      PASS: end
      RETRY: fix-code
      BACK_IMPLEMENT: implement
      ABORT: end

  - id: fix-code
    skill: kaji-issue-fix-code
    agent: claude
    on:
      PASS: verify-code
      ABORT: end

  - id: verify-code
    skill: kaji-issue-verify-code
    agent: codex
    resume: review-code
    on:
      PASS: end
      RETRY: fix-code
      ABORT: end
```

review loopの上限は `cycles.code-review.max_iterations` で指定します。上のskill名はkaji標準skill setの
実名に合わせています。対象リポジトリ側に対応するskill fileが必要です。
`model` と `effort` はYAML schema上は任意なので、この短い例では省略しています。
実運用workflowではpinすることが多いです。

`resume` は、runnerが対応している場合に、同じagentの前回sessionから続行するための指定です。

## ドキュメント

| Topic | Link |
|-------|------|
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（英語正本、[日本語版](docs/ARCHITECTURE.ja.md)） |
| Workflow overview | [docs/dev/workflow_overview.md](docs/dev/workflow_overview.md)（英語正本、[日本語版](docs/dev/workflow_overview.ja.md)） |
| Workflow authoring | [docs/dev/workflow-authoring.md](docs/dev/workflow-authoring.md)（英語正本、[日本語版](docs/dev/workflow-authoring.ja.md)） |
| Skill authoring | [docs/dev/skill-authoring.md](docs/dev/skill-authoring.md)（英語正本、[日本語版](docs/dev/skill-authoring.ja.md)） |
| Interactive terminal runner | [docs/cli-guides/interactive-terminal-runner.md](docs/cli-guides/interactive-terminal-runner.md) |
| Antigravity CLI | [docs/cli-guides/antigravity-cli-session-guide.md](docs/cli-guides/antigravity-cli-session-guide.md) |
| AI-driven development strategy | [docs/concepts/ai-driven-strategy.md](docs/concepts/ai-driven-strategy.md) |
| CLI guides | [docs/cli-guides/](docs/cli-guides/) |
| Stability and breaking changes | [docs/reference/stability.md](docs/reference/stability.md) |

## AIが読みやすいドキュメント

AI assistantやクローラ向けに、[llms.txt](llms.txt) に重要docs、主要コマンド、
workflow概念への短い索引を置いています。

## ステータス

kajiはactive development中であり、ユーザー向けのサポート対象エントリポイントは
`kaji` CLIです。最新の公開版はページ上部のPyPIバッジで、インストール済みの版は
`kaji --version` で確認できます。どの面が変わりうるか、破壊的変更をどう知らせるかは
[Stability and breaking changes](docs/reference/stability.md)（英語）に書いています。

`legacy/` directoryは過去実装の参照用であり、現在のサポート対象runtimeには含めません。

## 開発

```bash
source .venv/bin/activate
make check
```

個別target:

```bash
make lint
make format
make typecheck
make test
make verify-docs
make verify-packaging
```

## License

Apache-2.0

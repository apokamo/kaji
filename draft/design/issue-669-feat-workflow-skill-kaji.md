# [設計] 既存プロジェクトで公式 workflow を使えるよう skill を汎用化し、kaji- に統一する

Issue: #669

## 概要

kaji の実行可能な自前 skill すべてに `kaji-` 接頭辞を一度だけ付け、`.claude/skills/`・`.agents/skills/`・`.kaji/wf/`・`kaji_harness/` の実行契約を新名へ一括移行する。あわせて、skill の中に直書きされた kaji 本体専用の開発手順（`.venv`、`make check`、`ruff`、`docs/reference/python/` など）を、利用先 repo の AGENTS.md とそこから辿れる文書に委ねる。

## 背景・目的

### ユースケース

- 既存の TypeScript / Python repo の開発者として、自分の独自 skill（例: `issue-create`）を残したまま公式 workflow を導入し、自分の repo のテスト・品質ゲートで開発を回したい。
- kaji の保守者として、kaji 本体も同じ skill を使い、本体の `make check`・baseline・レビューの要件を保ったまま開発を続けたい。

### 現状の問題

- `issue-fix-code`（`.claude/skills/issue-fix-code/SKILL.md:139`）と `i-dev-final-check`（`.claude/skills/i-dev-final-check/SKILL.md:187-199`）などが `source .venv/bin/activate && ruff ... kaji_harness/ && mypy kaji_harness/`、`make check` を直接指定している。TypeScript repo ではこの手順を実行できない。
- `issue-create`・`review`・`release` などの汎用名は、利用先 repo の独自 skill と名前が衝突する。

### 検討した代替案

| 代替案 | 採らない理由 |
|---|---|
| 配布時だけ名前を変換する | Issue の重要判断「配布時の名前変換なし」に反する。本体と配布物で名前が分かれ、案内・テストが二重になる |
| 旧名 alias を残す | Issue の重要判断「旧名 alias なし」と ADR 008 決定 1 に反する |
| 品質ゲートを `.kaji/config.toml` の新しい key（例: `quality_gate = "make check"`）で指定する | 重要判断の共通原則「設定の重複や選択式の追加構成を増やさない」に反する。AGENTS.md に書かれた手順と config が二重管理になる |

## インターフェース

### 入力

1. **skill 名（利用者・workflow YAML・harness から見た名前）**: 下の改名表のとおり。
2. **利用先の開発手順**: 作業 worktree の root にある `AGENTS.md`（無ければ `CLAUDE.md`）と、そこからリンクで辿れる文書。新しい config key は追加しない。
3. **手順の区分**（`_shared/project-procedures.md` で定義する内部契約。Issue の完了条件にある「開発・テスト・コミット・worktree」に対応）:

| 区分 ID | 答える問い | 必須か | 充足の判定（内容で判定する） |
|---|---|---|---|
| `develop` | コードを書く前に読む規約、開発環境の有効化方法 | 任意（無ければ報告に不足を書いて続行） | 記述か到達可能なリンク先があれば充足 |
| `test` | テストの実行方法と、テストの粒度の規約 | **必須**（テストを走らせる step） | 実行できるコマンドが 1 つ以上ある（インラインコードかコードブロック） |
| `commit` | コミット前に必須の品質ゲート、コミットメッセージとマージの規約 | **必須**（コミットする step） | コミット前に実行するゲートのコマンドが 1 つ以上ある。コミットメッセージやマージの規約だけでは充足しない |
| `worktree` | worktree 作成後に必要な準備（依存の導入など） | 任意（無ければ追加準備は無いものとして扱い、報告に記録） | 記述か到達可能なリンク先があれば充足 |

必須区分の不足理由は次の 4 種類で報告する: `no_entry`（AGENTS.md も CLAUDE.md も無い、または区分の記述もリンクも無い）、`empty_section`（区分の見出しやリンク先の節が空）、`broken_link`（リンク先のファイルや見出しが無い）、`no_command`（記述はあるが実行するコマンドが特定できない。例: `commit: Conventional Commits` だけ）。

### 改名表

規則: 名前が `kaji-` で始まる skill はそのまま。それ以外の実行可能な自前 skill は先頭に `kaji-` を付ける。名前の途中にある語は変えない。step ID・subagent 名（`.claude/agents/kaji-*`）・`_shared/` は変えない。

| 現在 | 新名 |
|---|---|
| `issue-create` / `issue-start` / `issue-design` / `issue-implement` / `issue-close` | `kaji-issue-create` / `kaji-issue-start` / `kaji-issue-design` / `kaji-issue-implement` / `kaji-issue-close` |
| `issue-review-ready` / `issue-fix-ready` / `issue-review-design` / `issue-fix-design` / `issue-verify-design` | `kaji-` を前置 |
| `issue-review-code` / `issue-fix-code` / `issue-verify-code` / `issue-small-change-execute` / `issue-small-change-review` | `kaji-` を前置 |
| `i-dev-final-check` / `i-doc-final-check` / `i-doc-update` / `i-doc-review` / `i-doc-fix` / `i-doc-verify` / `i-pr` | `kaji-` を前置（例: `kaji-i-pr`） |
| `pr-fix` / `pr-verify` / `review` / `review-cycle` / `review-poll` / `baseline-precheck` | `kaji-` を前置 |
| `incident-cycle` / `incident-investigate` / `incident-review` / `incident-fix` / `incident-verify` / `incident-report` | `kaji-` を前置 |
| `run-watched` / `watch-triage` / `series-create` / `maintainer-sweep` / `grill-me` | `kaji-` を前置 |
| `release` / `release-starter` / `update-starter` / `review-starter-update` | `kaji-` を前置 |
| `herdr-kaji-launch` | `kaji-herdr-kaji-launch` |
| `kaji-run-verify` | 変更なし（既に `kaji-` で始まる） |
| `show-and-grill` | 変更なし（外部 repo から取り込んだ vendored skill で自前ではない） |
| `_shared` | 変更なし（実行可能な skill ではない内部資料） |

### 出力

- **ファイル配置**: `.claude/skills/<新名>/`（`git mv`）、`.agents/skills/<新名>` の symlink（現在ある symlink だけを 1 対 1 で付け替える。新たに追加・削除はしない）。各 SKILL.md の frontmatter `name:` は新名。
- **workflow YAML**: `.kaji/wf/official/*.yaml` と `.kaji/wf/custom/**/*.yaml` の `skill:` を新名へ。step ID と遷移先は変えない。
- **harness の契約**:
  - `kaji_harness/recovery/models.py:33` `NON_RESUMABLE_SKILLS = {"kaji-issue-start", "kaji-i-pr", "kaji-issue-close"}`
  - `kaji_harness/watch/herdr.py:197` の起動コマンド `/watch-triage` → `/kaji-watch-triage`
  - CLI・スクリプトが出す案内文中の slash command（例: `kaji_harness/issue_start.py:492` の `/issue-close`、`commands/issue.py` の `/issue-start`、`watch/service.py:358` の `/run-watched`、`scripts/maintainer_sweep/table.py:414` の `/incident-cycle`、`scripts/codex_review_poll.py:1269-1270` の `/pr-fix`・`/review`）を新名へ。コメント・docstring 中の skill パスも同様。
- **変えない識別子**（skill の呼び出しではなく、永続化済みのデータ値・成果物パス）: `continue_ledger.ContinueSender` の `"watch-triage"`、`maintainer_sweep.models.IncidentProposal` の `"incident-cycle"`、`_watch/run-watched/` の成果物ディレクトリ、argparse の `prog` 名。
- **不足時の出力**: 必須区分（`test` / `commit`）が充足しない step は、テストの実行やコミットの**前に**停止し、成功扱いせず `ABORT` を返す。`suggestion` に「不足している区分と不足理由（上の 4 種類）」「探した場所（AGENTS.md とたどったリンク）」「対処（AGENTS.md に実行コマンドを 1 行追記する例）」を書く。
- **baseline の結果**（`kaji-baseline-precheck`。詳細は方針 2a）: 既存の `clean` / `known_failures` / `blocked` / `invalid` に `not_applicable` を加える。`not_applicable` は PASS で、baseline の比較による既知失敗の許容が無いこと（後続のゲートは利用先のコマンドを素のまま全件通す必要があること）を成果物と証跡コメントに記録する。
- **CHANGELOG**: `## [Unreleased]` に `### BREAKING CHANGE` を追加し、ADR 008 決定 2 の 3 要素を書く（方針の節に記載）。

### 使用例

利用先（TypeScript repo）の AGENTS.md:

```markdown
## Development procedures
- develop: conventions in docs/CONTRIBUTING.md#style
- test: `pnpm test` (unit), `pnpm test:e2e` (e2e). Details: docs/CONTRIBUTING.md#testing
- commit: before every commit run `pnpm lint && pnpm typecheck && pnpm test`. Conventional Commits.
- worktree: after creating a worktree run `pnpm install --frozen-lockfile`
```

skill 側の指示（`kaji-issue-fix-code` の品質ゲート節の書き方のイメージ）:

```text
Resolve the `commit` procedure with _shared/project-procedures.md and run it in [worktree_dir].
If it is not defined, do not commit; return ABORT with the missing-procedure report.
```

利用者の操作:

```text
/kaji-issue-create ...
kaji run .kaji/wf/official/dev.yaml 123
```

## 制約・前提条件

- **破壊的変更（ADR 008）**: 旧名 alias・名前変換・互換フォールバックを書かない。旧名で始めた run は旧 checkout で完了させ、更新した main からは新規 run で始める（Issue 重要判断「連続実装の前提」）。
- **resume の振る舞い**: 再開禁止判定（`kaji_harness/recovery/gates.py:177-197`）は再開時点の checkout から workflow を読み込み、その step の `skill:` を `NON_RESUMABLE_SKILLS` と照合する。step ID を維持するため `--from <step>` の指定は変わらず、新 checkout では新名同士で照合される。旧 run を新 checkout で再開した場合の追加の互換処理は作らない（旧 checkout で完了させる運用を BREAKING に書く）。
- **baseline の計測は pytest のまま、適用は限定する**: `kaji_harness/scripts/baseline_precheck.py` は harness 自身の interpreter（`sys.executable -m pytest`）で pytest を実行する。pytest は kaji の dev 依存（`pyproject.toml` の `[dependency-groups] dev`）で実行時依存ではないため、`uv tool install` した kaji では pytest が import できない。現状のままでは TypeScript repo でも Python repo でも、公式 `dev` workflow の baseline step（`.kaji/wf/official/dev.yaml:101-106`）が実装前に `invalid` → ABORT で止まる。本 Issue では方針 2a のとおり、計測できない repo では `not_applicable` を返す。baseline は既知失敗の許容を作るだけの仕組みなので、計測しないことで失敗が成功扱いになることはない（後続のゲートは許容なしの全件実行になる）。kaji 本体は pytest の設定があり pytest も import できるので、従来どおり計測・比較する。
- **kaji の helper 呼び出し**: `python -m kaji_harness.scripts.*`（`maintainer_sweep`、`run_watched`、`series` など）は利用先の開発手順ではなく kaji 製品の helper 呼び出しである。配布環境での呼び出し形式（`kaji` サブコマンド化など）は本 Issue では変えない。ただし baseline の比較（`baseline_precheck --compare`）は品質ゲートの一部なので、skill から外して kaji 本体の文書（`docs/dev/baseline-check.md`）に置き、AGENTS.md から辿れるようにする。
- **kaji の workflow 規約文書へのリンク**: skill から `docs/dev/shared_skill_rules.md`・`docs/dev/workflow_completion_criteria.md` などへのリンクは、利用先の開発手順ではなく kaji workflow の規約である。これらを配布物にどう含めるか（参照切れの検出を含む）は #670 の完了条件「正本との差分、参照切れ、対象外の混入を CI または make check で検出」で扱う。本 Issue では、開発手順の文書（`docs/dev/development_workflow.md`、`docs/dev/testing-convention.md`、`docs/reference/python/*`、`docs/guides/git-*.md`）への直接指示だけを配布対象から外す。
- **`kaji issue start` の `.venv` symlink**（`kaji_harness/issue_start.py`）は、main に `.venv` がある場合だけ作る。`.venv` の無い repo（TypeScript など）でリンク先の無い symlink を作ると、未追跡の `.venv` が残り、後続の baseline が `dirty_worktree` で止まる（code review Finding 1 で再現）。その場合は作らず、報告に `not linked (absent in main)` と書く。baseline の通常の dirty 検出は変えない。
- **文書の日英対訳**: `docs/` は `*.md` と `*.ja.md` の対訳になっている。名前の同期は両方に行う。
- **依存**: 前提 #612 は main に取り込み済み（review-ready で `f15559c` が HEAD の祖先と確認済み）。

## 方針

### 1. 改名（機械的な一括変更）

1. `git mv .claude/skills/<旧名> .claude/skills/<新名>` を改名表のとおり実行し、frontmatter `name:` を更新する。
2. `.agents/skills/` の既存 symlink を削除して新名で作り直す（リンク先は `../../.claude/skills/<新名>`）。
3. `.kaji/wf/**/*.yaml` の `skill:` を置換する。step ID・`on:` の遷移先は触らない。
4. skill 本文・`_shared/`・`.claude/agents/`・AGENTS.md・README・llms.txt・現行ガイド（`docs/` の `*.md` と `*.ja.md`）中の旧名の参照（`/issue-create`、`` `i-pr` ``、`.claude/skills/issue-start/` など）を新名へ置換する。
5. 置換対象は次の影響判定で洗い出し、置換後に同じ判定で残りが 0 件（意図して残す識別子を除く）であることを確かめる。CHANGELOG の影響判定にも同じ内容を載せる。

```bash
# (1) 旧公式名の skill ディレクトリと Codex 用リンクが残っていないか
for n in $OLD_NAMES review release; do ls -d ".claude/skills/$n" ".agents/skills/$n" 2>/dev/null; done
# (2) 固有の旧名: 前後が英数字・_・- でない位置なら形を問わず検出する
#     （/issue-start、skill: issue-start、skill: "issue-start"、name: issue-start、`issue-start`、skills/issue-start/ など）
#     kaji-issue-start は直前が - なので検出しない
git grep -nE "(^|[^A-Za-z0-9_-])($OLD)([^A-Za-z0-9_-]|$)" -- . $EXCLUDES
# (3) 一般語の旧名（review / release）は、名前として書かれる位置を全て候補に挙げる
#     YAML・frontmatter の値（引用符・行末コメントの有無を問わない）、slash command、skills/ パス、
#     バッククォートで囲まれた単独の語（表のセルや文中の `review` を含む）
git grep -nE "(skill|name): *[\"']?(review|release)[\"']? *(#.*)?$|(^|[^A-Za-z0-9_./-])/(review|release)([^A-Za-z0-9_-]|$)|skills/(review|release)([^A-Za-z0-9_-]|$)|\`(review|release)\`" -- . $EXCLUDES
```

(2)(3) のヒットは「候補」であり、次の規則で 1 件ずつ判別する（判別の結果を移行の作業記録に残す）:

| 候補の位置 | 判別 | 扱い |
|---|---|---|
| workflow YAML の `id:` の値、`on:` の遷移先、`kaji run --from` / `--before` の引数、`step=<id>` の verdict マーカー | step ID（例: `review-poll`、`pr`、`review`） | 維持する（step ID は変えない） |
| `skill:` の値、SKILL.md の frontmatter `name:`、slash command、`.claude/skills/` / `.agents/skills/` のパス、skill を指す文中・表中の名前 | 管理対象の旧公式 skill 名 | 新名へ置換する |
| 利用者独自 skill のディレクトリ（適用指針 1 で独自と判定したもの）の中、またはそれを指す参照 | 利用者独自 skill | 触らない |
| `## [Unreleased]` などの見出しや一般語としての用法（例: 「release ノート」） | skill 名ではない | 触らない |

一般語の候補が多い場合も、(3) の式で全件を挙げてから表の規則で除外する。式の段階で除外しない（見逃しを防ぐため）。

- `OLD_NAMES` は改名表の旧名（一般語 2 件を除く）の空白区切り、`OLD` は同じものを `|` でつないだもの。`EXCLUDES` は `':!CHANGELOG.md' ':!draft/' ':!docs/adr/' ':!docs/rfc/'`。CHANGELOG と docs には変数を展開した完全なコマンドを書く。
- 検出例をテストで固定する（テスト戦略 Medium）。検出すべき例: `/issue-start`、`skill: issue-start`、`skill: "issue-start"`、`skill: 'review'`、`skill: "review" # comment`、`name: release`、`` `issue-start` ``、`.claude/skills/review/SKILL.md`、`.agents/skills/release`、文中の「Use `review` or `release`.」、表のセル `| `release` |`、`/review`。検出しない例: `kaji-issue-start`、`kaji-review`、`reviews`、`/releases`、`review-design`（step ID の一部としての語）。さらに、検出された候補のうち `id: review-poll`・`PASS: review-poll`・`--from review-poll` が判別表で step ID として維持に分類されることもテストする。

過去の記録（`CHANGELOG.md` の既存項目、`draft/design/` の過去設計書、ADR・RFC の本文）は履歴なので書き換えない。

### 2. 開発手順の委譲（`_shared/project-procedures.md`）

新しい内部資料 `_shared/project-procedures.md` に、skill が利用先の開発手順を見つける手順を 1 か所にまとめる。各 skill は必要な区分だけをこの資料経由で解決し、kaji 本体専用のコマンドやパスを直書きしない。

```text
resolve(category, worktree):
  entry = worktree/AGENTS.md if exists else worktree/CLAUDE.md if exists else None
  if entry is None:
      return Missing(category, reason=no_entry, searched=[AGENTS.md, CLAUDE.md])

  # 1. collect candidate texts: the direct statement AND the linked sections (both, never return early)
  candidates = []
  if entry states `category` directly: candidates += [direct text]
  for each link whose text/heading matches `category` (testing, quality gate, commit, worktree, style ...):
      target file or heading does not exist -> problems += [broken_link]; continue
      section has no body                   -> problems += [empty_section]; continue
      candidates += [linked section text]
  if candidates is empty and problems is empty:
      return Missing(category, reason=no_entry, searched=[entry])

  # 2. one content check applied to every candidate, wherever it came from
  if category is required (test / commit):
      commands = executable commands (inline code or code block) for the category found in candidates
      if commands: return Found(candidates, commands)
      reason = first of problems if candidates is empty else no_command
               # e.g. "commit: Conventional Commits" only -> no_command
      return Missing(category, reason, searched=[entry, followed links])
  else (optional):
      return Found(candidates) if candidates else Missing(category, reason=first of problems, searched=...)

on Missing:
  required category (test / commit) -> stop BEFORE running tests / committing; ABORT,
      suggestion = category + reason (no_entry / empty_section / broken_link / no_command)
                   + searched + one-line AGENTS.md example with a command
  optional category (develop / worktree) -> continue, write "not defined" in the step report
on command failure: the gate failed (not success); follow the skill's existing failure handling
```

code review（Finding 2・3・4・5）を受けて、`_shared/project-procedures.md` に次の 3 節を加える。

- **Worktree preparation**: workflow の `start` step は agent を起動しないため、`worktree` 区分を実行する担当はいない。`test` / `commit` のコマンドを実行する step とコミットする step（design・fix-design・implement・fix-code・review-code・verify-code・final-check・doc-update・doc-fix・small-change など）は、その step の最初のテスト・コミットの前に `worktree` 区分を解決して実行する。準備は繰り返し実行できる前提とし、各 step で毎回実行する。失敗したらテスト・コミットの前に ABORT、未定義なら `worktree: not defined` と記録して続ける。dev では最初の agent step の design、docs では doc-update が、依存を使う処理より前に実行する。dev-small は start の直後が agent を起動しない baseline（依存を使ってテストを実行する）なので、code review の verify（Finding 2 の再指摘）を受けて start と baseline の間に `prepare` step（新 skill `kaji-worktree-prepare`、tier `routine`）を置く。prepare は `worktree` 区分だけを解決して実行し、未定義なら `worktree: not defined` と記録して PASS、コマンドの失敗は ABORT、準備後に `git status --porcelain` が空でなければ（baseline が `dirty_worktree` で止まるため）ABORT する。テスト・コミットはしない。新 skill は Codex でも実行するため `.agents/skills/kaji-worktree-prepare` のリンクを追加する（既存リンクの 1 対 1 の付け替えに、この 1 件だけを加える）。
- **Before every commit**: コミットする step は、コミットの前に `commit` 区分を解決してゲートを実行する。利用先の文書がその種類のコミットを明示的に免除している場合だけ省略し、免除の記述と出典を報告に書く（kaji 本体の AGENTS.md の「markdown / 設計書のみのコミットは省略可」がこれに当たる）。`commit` が無ければコミットの前に ABORT する。
- **Checks for a kind of change**: docs・packaging・workflow 定義の追加検査は、`test` 区分か設計書のテスト戦略から取る。skill に `make verify-docs` などの固定コマンドを書かない。定義が無ければ `<kind> check: not defined` と記録し、skill に書いた手作業の確認をする（成功したコマンドとしては報告しない）。kaji 本体は AGENTS.md の `test` 区分に `make verify-docs`・`make verify-packaging`・`make validate-workflows`・`scripts/check_doc_links.py` を置く。

review-code と final-check の独立検証は、`commit` ゲートに加えて、ゲートが実行しない `test` 区分のコマンド（例: `pnpm test:e2e`）も実行する。証跡と判定は利用先のテスト出力で行い、pytest の出力を要求しない。baseline 比較は成果物が `known_failures` のときだけ要求する。

### 2a. baseline の適用判定（`kaji-baseline-precheck`）

```text
precheck(worktree):
  if worktree declares no pytest config
       (pyproject.toml [tool.pytest.ini_options] / pytest.ini / setup.cfg [tool:pytest] / tox.ini [pytest]):
      -> not_applicable(reason=no_pytest_config), PASS
  if the probe proves that pytest / the baseline plugin is not installed, or the interpreter is absent:
       proof = exit code 3 AND the last stdout line is
               "kaji-baseline-probe: module-not-installed <nonce> <module>"
               (<nonce>: random per run, passed in env KAJI_BASELINE_PROBE_NONCE;
                <module>: pytest / kaji_harness / kaji_harness.pytest_baseline_plugin,
                printed only from the probe's ModuleNotFoundError handler)
      -> not_applicable(reason=pytest_unavailable), PASS
  any other probe result (exit 3 without the marker, e.g. SystemExit(3) raised while importing;
       another non-zero exit, 127, a signal, a launch error)
      -> measure; the measurement fails closed as invalid -> ABORT (code review Finding 7)
  otherwise: measure as today (clean / known_failures -> PASS, blocked / invalid -> ABORT; exit code 5 stays invalid)
```

- `not_applicable` も成果物 `baseline.json` と証跡コメントを残し、「既知失敗の許容なし。`commit` 区分のゲートを全件通すこと」と書く。
- 後続 skill（implement・fix-code・verify-code・review-code・final-check・small-change など）は、成果物が `known_failures` のときだけ利用先の文書が定める比較手順に従い、それ以外（`clean` / `not_applicable`）は `commit` 区分のゲートを素のまま全件通す。`known_failures` なのに比較手順が見つからない場合は `no_entry` 等として ABORT する。
- 計測の可否は repo の宣言（pytest の設定）と harness の環境だけで決め、新しい config key は足さない。

- 段階的読み込み（重要判断「必要な情報だけを段階的に読み込む」）: 該当区分のリンクだけをたどり、文書全体を一括で読まない。
- baseline: `[worktree]/.kaji-artifacts/baseline/baseline.json` が `known_failures` のときは、テストの素の実行ではなく利用先の文書が定める比較手順に従う。手順が無ければ ABORT（必須区分の不足として扱う）。kaji 本体では `docs/dev/baseline-check.md` に現在の比較コマンドを書き、AGENTS.md から辿れるようにする。
- 置き換える skill の主な箇所（洗い出しは `.venv|make check|ruff|mypy|pytest|kaji_harness/|docs/reference/python|pyproject` の grep で行う）: `kaji-issue-implement`・`kaji-issue-fix-code`・`kaji-issue-review-code`・`kaji-issue-verify-code`・`kaji-i-dev-final-check`・`kaji-issue-small-change-execute`・`kaji-issue-small-change-review`・`kaji-pr-fix`・`kaji-pr-verify`・`kaji-review`・`kaji-issue-design`・`kaji-issue-review-design`・`kaji-issue-create`・`kaji-i-doc-*`・`kaji-issue-start`・`_shared/` の該当文書。
- 開発手順の文書への直接指示（「`docs/dev/testing-convention.md` を読む」「`docs/reference/python/python-style.md` を読む」など）は「`develop` / `test` 区分を解決して読む」に置き換える。S/M/L のテスト粒度という workflow の語彙は残し、具体的なマーカーやコマンドは利用先の規約から取る。

### 3. kaji 本体側の受け皿（AGENTS.md と参照文書）

- AGENTS.md を短い案内にし、`Development procedures` の節で 4 区分それぞれの手順か文書へのリンクを 1 行ずつ示す:
  - `develop`: `docs/reference/python/`（規約の正本）と Serena の注意事項
  - `test`: `docs/dev/testing-convention.md`
  - `commit`: `source .venv/bin/activate && make check`（`known_failures` のときは `docs/dev/baseline-check.md` の比較手順）、Conventional Commits、`--no-ff` マージ、`docs/guides/git-commit-flow.md`
  - `worktree`: `docs/guides/git-worktree.md`
- Development Skills の表は新名に置き換える。説明は `docs/dev/workflow_guide.md` へのリンクに寄せ、AGENTS.md で重複させない。
- 本体の要件（`make check`、baseline、Pre-Handoff Review などのレビュー要件）は文書側に残り、本体での実行結果は従来と同じになる。

### 4. harness・CLI の同期

- `NON_RESUMABLE_SKILLS` と `watch/herdr.py` の起動コマンド、案内文の slash command を新名に変える（出力の節を参照）。
- `kaji_harness/` の旧名の残りは、テストで「旧 slash command 形式（`/` + 旧名）が文字列リテラルに残っていない」ことを検査して防ぐ（変えない識別子は許可リストに理由付きで置く）。

### 5. CHANGELOG の BREAKING

`## [Unreleased]` に `### BREAKING CHANGE` を追加し、次を書く:

- **壊れる契約**: 公式 skill 名（slash command、`.claude/skills/` と `.agents/skills/` のディレクトリ名、workflow YAML の `skill:`）がすべて `kaji-` 付きになる。旧名の alias は無い。skill は開発手順を AGENTS.md から解決し、必須の `test` / `commit` 手順が無い step は ABORT する。
- **影響の判定方法**: 方針 1 の影響判定 (1)〜(3)（変数を展開した完全なコマンドを載せる。利用先 repo で実行し、ヒットがあれば影響あり）。あわせて `AGENTS.md` の `test` / `commit` 区分に実行コマンドがあるかを確認する。baseline が pytest の設定の無い repo では `not_applicable` になることも書く。
- **適用指針**（利用者独自の skill を守り、旧公式のディレクトリとリンクを残さない）:
  1. 管理対象の特定: 影響判定 (1) で見つかった旧名のディレクトリごとに、前版の公式 skill（v0.30.0 の `.claude/skills/<旧名>/`）と `diff -r` で比べる。一致すれば「未カスタマイズの公式 skill」、差分があれば「カスタマイズ済みの公式 skill か、同名の利用者独自 skill」。後者は利用者が判断し、独自 skill なら触らない（新名は `kaji-` 付きなのでもう衝突しない）。
  2. 未カスタマイズ: 旧ディレクトリを削除し、新版の `kaji-*` ディレクトリと workflow YAML をコピーする。上書きコピーだけでは旧ディレクトリが残るため、削除を手順に含める。
  3. カスタマイズ済み: `git mv` で新名へ改名し、frontmatter `name:`・YAML の `skill:`・skill 間参照を置換規則（`kaji-` を前置、`kaji-run-verify` と `show-and-grill` は除外）で直す。直書きした品質ゲートは AGENTS.md の `test` / `commit` 区分へ移す。差分の参照先として本 PR を示す。
  4. Codex 用リンク: `.agents/skills/<旧名>` のうち、手順 2・3 で移した旧公式ディレクトリを指すものだけを削除し、新名で作り直す。他を指すリンクは触らない。
  5. 影響判定 (1)〜(3) を再実行し、残りが利用者独自の skill だけであることを確かめる。
- **旧 run の扱い**: 旧名で始めた run は旧 checkout で完了させる。新 checkout では新規 run で始める。

### 6. 変更範囲

`.claude/skills/`、`.agents/skills/`、`.kaji/wf/`、`kaji_harness/`（recovery・watch・案内文、`baseline.py` と `scripts/baseline_precheck.py` の `not_applicable`）、`tests/`（参照の更新と新規テスト・fixture）、AGENTS.md、README.md / README.ja.md、llms.txt、`docs/`（現行ガイド・リファレンスの `*.md` と `*.ja.md`）、CHANGELOG.md。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 改名の範囲と規則 | 全ての実行可能な自前 skill に `kaji-` を一度だけ付ける。配布時の名前変換なし | Issue 本文「重要判断: 採用方針」（2026-12-13 の #584 要件検討での利用者決定） | 「先頭が `kaji-` ならそのまま、他は前置。名前の途中は変えない」という機械規則にし、全 skill の改名表を作成 |
| `herdr-kaji-launch` の新名 | `kaji-herdr-kaji-launch` | AI 仮定。根拠: 上の機械規則をそのまま当てはめると BREAKING の置換規則が 1 行で済み、利用者が自分の版へ移植しやすい。`kaji-herdr-launch` のように途中を削る名前も可能だが、規則に例外が増える。検証箇所: review-design | 改名表に明記 |
| `show-and-grill` を改名しない | vendored skill は自前ではないので対象外 | Issue 本文「自前 skill」の範囲の読み取り（決定済み方針の具体化）。根拠: `tests/test_skill_migration.py` の `VENDORED_SKILLS = frozenset({"show-and-grill"})` と、upstream と同じ内容を保つ方針のコメント。検証箇所: review-design | 改名表と BREAKING の除外に明記 |
| `_shared` と subagent 名 | 変更しない | Issue 完了条件「_shared は内部資料として維持」。subagent は既に `kaji-` で始まる | 改名表に明記 |
| 旧名 alias と旧 run | alias なし。step ID は維持し skill 参照だけ変える。旧 run は旧 checkout で完了、新 checkout は新規 run | Issue 本文「重要判断: 連続実装の前提」、ADR 008 決定 1・2 | 再開禁止判定が再開時の checkout の YAML を読む既存動作（`recovery/gates.py`）に乗せ、互換処理を足さない。BREAKING に運用を書く |
| 未定義の必須ゲート | 成功扱いしない | Issue 本文「重要判断: 連続実装の前提」 | 必須区分を `test` / `commit` と定め、不足時は ABORT と `suggestion` の書式を `_shared/project-procedures.md` に定める |
| 手順の置き場所 | AGENTS.md を短い案内にし、必要時に既存文書を読む。設定の重複を増やさない | Issue 本文「重要判断: 採用方針」「共通原則」 | 4 区分と探索手順を内部資料 1 か所に定義。config key は追加しない |
| 区分の数と必須・任意の別 | `develop` / `test` / `commit` / `worktree`、必須は `test` と `commit` | 区分は完了条件の「開発・テスト・コミット・worktree」から。必須・任意の別は AI 仮定（テストとコミット前ゲートを飛ばすと品質ゲートを成功扱いしたのと同じになるため）。検証箇所: review-design、implement の fixture テスト | 区分表と不足時の扱いに明記 |
| 配布対象の範囲（静的検査の対象） | kaji 専用手順の残りを検査する対象は、`kaji-release`・`kaji-release-starter`・`kaji-update-starter`・`kaji-review-starter-update`・`kaji-herdr-kaji-launch` を除く改名後の skill と `_shared` | AI 仮定。根拠: #670 の完了条件「starter 保守、Herdr、リリース用 skill を含めない」。正式な配布物の選定は #670。検証箇所: review-design、#670 | テストの対象集合として定義 |
| 検査する「kaji 専用パス・コマンド」 | 開発手順（環境の有効化・テスト・品質ゲート・コミット・worktree・コーディング規約）の直書き | 完了条件 3「開発・テスト・コミット・worktree の手順」の範囲の読み取り。kaji workflow 規約文書へのリンクと `python -m kaji_harness.scripts.*` の helper 呼び出しは対象外（AI 仮定。根拠: 前者の参照切れ検出は #670 の完了条件、後者は利用先の手順ではなく製品の helper で、呼び出し形式の変更は公開 CLI の追加になる。検証箇所: review-design） | 検査トークンと許可リストを方針・テスト戦略に明記 |
| baseline の扱い | 計測は pytest のまま。pytest の設定が無い repo や pytest を import できない環境では `not_applicable`（PASS、既知失敗の許容なし）とし、利用先にゲートを生成しない | 人の決定: Issue 目的「自分のテスト・品質ゲートで公式 workflow を使いたい」、完了条件「kaji 本体の make check、baseline、レビューの要件は維持する」、重要判断「未定義の必須ゲートは成功扱いしない」、スコープ境界「利用先の品質ゲートは生成しない」。適用判定の方法（設定ファイルの宣言と import 可否で決め、config key を足さない）は AI 仮定。根拠: baseline は許容を作るだけなので計測しなくても失敗は成功にならない。検証箇所: review-design、Medium の baseline テスト | 方針 2a と出力の節に明記。kaji 本体の計測・比較は変えない |
| 必須区分の充足判定 | 実行コマンドが特定できるときだけ充足。規約だけ・空の節・リンク切れは不足として実行前に ABORT | 人の決定: 重要判断「未定義の必須ゲートは成功扱いしない」。判定の具体（4 種類の不足理由）は AI 仮定。検証箇所: review-design、Medium の部分欠落 fixture | 区分表・不足理由・方針 2 の擬似コードに明記 |
| 永続化済みの識別子 | `ContinueSender` の `"watch-triage"` などは変えない | AI 仮定。根拠: skill の呼び出しではなくデータ値・成果物パスで、変えると既存の ledger・成果物と食い違う。検証箇所: review-code | 出力の節に「変えない識別子」として列挙し、テストの許可リストに理由を付ける |

## テスト戦略

### 変更タイプ

- 実行時コードの変更（`NON_RESUMABLE_SKILLS`、watch-triage の起動コマンド、CLI の案内文、workflow YAML の skill 解決、baseline の `not_applicable`、`kaji issue start` の `.venv` リンク条件）と、skill・文書の変更の組み合わせ。skill 名以外の識別子（maintainer-sweep の保存先 `_watch/maintainer-sweep`、incident の cycle 名 `incident-review`）は変えない（code review Finding 6）。

### 実行時コードの変更の場合

#### Small テスト

- `NON_RESUMABLE_SKILLS` が新名 3 件と一致し、旧名を含まない。
- `non_resumable_skill_hits` が新名の step を再開禁止として検出し、無関係な step を検出しない。
- watch の起動コマンド生成（`watch/herdr.py`）が `/kaji-watch-triage <event_file>` を返す。
- CLI の案内文（`issue_start` の完了報告、`kaji issue` の案内、maintainer-sweep の表、codex review-poll の案内）が新名の slash command を出す。
- baseline の適用判定（純粋な判定部分）: pytest 設定の宣言の検出（4 種類の設定ファイル、宣言なし、`[tool.pytest.ini_options]` の無い `pyproject.toml`）と、import 可否の組み合わせから `not_applicable` と理由を返す。`not_applicable` の成果物モデルが検証を通り、`stop_reason` などの既存の整合規則と矛盾しない。
- 影響判定の正規表現: 方針 1 の (2)(3) と同じ式で、6 形（slash、`skill:`、引用符付き `skill:`、frontmatter `name:`、バッククォート、`skills/` パス）を検出し、新名と別語を検出しない。

#### Medium テスト

- **改名の整合**（リポジトリのファイルを読む静的検査）:
  - `.claude/skills/` の実行可能な skill は、許可された 2 件（`kaji-run-verify` は既に前置済み、`show-and-grill` は vendored）を除き全て `kaji-` で始まり、ディレクトリ名と frontmatter `name:` が一致する。
  - `.agents/skills/` の各 symlink は同名の `.claude/skills/<新名>` に解決し、旧名の symlink が残っていない。
  - official と custom の全 workflow YAML の `skill:` が、`validate_skill_exists` で `.claude/skills` から解決でき、codex step は `.agents/skills` からも解決できる。
  - skill 本文・AGENTS.md・現行ガイドに方針 1 の旧名パターンが残っていない（過去記録と変えない識別子は理由付きの許可リスト）。
  - `kaji_harness/` の文字列リテラルに旧名の slash command が残っていない。
- **開発手順の委譲**:
  - 配布対象の skill と `_shared`（`project-procedures.md` 自身の例示部分を除く）に、開発手順の直書きトークン（`.venv`、`source .venv/bin/activate`、`make check`、`make fmt`、`ruff`、`mypy`、`kaji_harness/`、`tests/`・`pyproject.toml` の直接指定、`docs/reference/python/`、`docs/dev/testing-convention.md`、`docs/dev/development_workflow.md`、`docs/guides/git-commit-flow.md`、`docs/guides/git-worktree.md`）が残っていない。
  - 品質ゲートを走らせる skill（implement・fix-code・verify-code・review-code・final-check・small-change・pr-fix・pr-verify・review）が `_shared/project-procedures.md` を参照し、不足時に ABORT する記述を持つ。
  - fixture（`tests/fixtures/consumer-repos/python/` と `typescript/`）: テスト用の判定 helper が `project-procedures.md` と同じ規則（AGENTS.md → CLAUDE.md、区分に合うリンクだけをたどる、必須区分は実行コマンドで充足を判定）で探索し、両 fixture で 4 区分が充足し、`test` / `commit` のコマンド（例: `pnpm test`、`pnpm lint && pnpm typecheck && pnpm test`）を取り出せる。
  - 部分欠落 fixture（直接記述とリンク先に同じ内容判定を通すことを確かめる）: (a) AGENTS.md も CLAUDE.md も無い → `no_entry`、(b) AGENTS.md はあるが `commit` の記述もリンクも無い → `no_entry`、(c) AGENTS.md に直接 `commit: Conventional Commits` だけ → `no_command`（直接記述でも即座に充足としない）、(d) `test` の見出しだけで本文が空のリンク先 → `empty_section`、(e) `commit` のリンク先ファイルか見出しが無い → `broken_link`、(f) 直接記述は規約だけでリンク先にゲートのコマンドがある → 充足し、リンク先のコマンドを返す。(a)〜(e) はそれぞれ期待どおりの区分と理由で不足と判定される。
  - 品質ゲートを走らせる skill の本文が、不足時に「テスト・コミットの前に」停止して ABORT し、不足理由・探索先・追記例を示す指示を持つ（静的検査。AI の実行時の振る舞いそのものは Large で一部を確認する）。
- **baseline の適用判定**（`baseline_precheck` を tmp の repo に対して実行。provider はテスト用の偽物に差し替える既存の方式を使う）:
  - TypeScript fixture（pytest の設定なし）→ `not_applicable`（`no_pytest_config`）、verdict PASS、`baseline.json` と証跡コメントに「既知失敗の許容なし」が残る。pytest は起動しない。
  - pytest の設定はあるが pytest を import できない環境（import 判定を差し替える）→ `not_applicable`（`pytest_unavailable`）、PASS。
  - pytest の設定があり計測できる repo → 従来どおり `clean` / `known_failures` / `blocked` / `invalid`。設定があるのにテスト未収集（exit code 5）は従来どおり `invalid` → ABORT（異常時に成功扱いしない）。
  - kaji 本体の構成（pytest 設定あり・import 可）では `not_applicable` にならない（本体の要件の維持）。
  - import probe の区別（Finding 7）: pytest・kaji_harness の欠如は `pytest_unavailable`。exit 127・シグナル・import 中の異常終了は `not_applicable` にせず、計測に進んで `invalid` → ABORT。
    verify の再指摘を受けて、終了コード 3 だけでは判定しない。site-packages の無い実 interpreter（`-I -S`）で pytest が本当に無い場合は `pytest_unavailable`。marker の無い exit 3（`exit 3` だけの interpreter、worktree の `pytest.py` が import 中に `SystemExit(3)`）、別の nonce・許可外の module 名の marker は `not_applicable` にせず、`main` は `invalid` → ABORT。
- **dev-small の worktree 準備**（Finding 2 の再指摘）: dev-small の step 順が `start` → `prepare` → `baseline` であること（`prepare` の skill は `kaji-worktree-prepare`、PASS → baseline、ABORT → end、start と baseline は agent を起動しない）。`kaji-worktree-prepare` の本文が `worktree` 区分を解決して実行し、未定義時に `worktree: not defined` を記録して PASS、コマンド失敗時と準備後の dirty で ABORT し、テスト・コミットをしないこと。`project-procedures.md` の Worktree preparation 節が、agent の無い依存利用 step の前に prepare を置く規則と dev-small の順序を述べること。
- **review 対応の静的検査**（Finding 2〜5）: `project-procedures.md` の Worktree preparation・Before every commit・Checks for a kind of change の各節、コミットする skill（design・fix-design・doc-update・doc-fix）のコミット前ゲート、review-code・dev final-check が pytest を要求しないことと `test` 区分の追加コマンドを実行すること、配布対象の固定コマンド（`make verify-docs`・`make verify-packaging`・`make validate-workflows`・`scripts/check_doc_links.py`）が残っていないこと。
  - kaji 本体の AGENTS.md も同じ探索で 4 区分に到達し、`commit` 区分に `make check` と baseline 比較手順への到達経路がある（本体の要件の維持）。
- **CHANGELOG**: `## [Unreleased]` の `### BREAKING CHANGE` に、壊れる契約・影響判定コマンド・適用指針（カスタマイズ済み向けを含む）・旧 run の扱いがある。
- **既存テストの更新**: 旧名を参照する既存テスト（`tests/test_recovery_workflow_inventory.py`、`tests/test_starter_skills.py`、`tests/test_skill_migration.py` など。洗い出しは方針 1 の grep を `tests/` に当てて行う）を新名に更新し、意味を変えずに通す。

#### Large テスト

`large_local`。ネットワーク・GitHub・実 agent・課金は使わない。

- **新 checkout の作り方**: リポジトリの HEAD の clone ではなく、作業ツリーの追跡対象ファイル（`git ls-files` と未コミットの変更・新規ファイルを含む `git ls-files --cached --others --exclude-standard`）を `tmp_path` にコピーし、そこで `git init` とコミットをする。改名がまだコミットされていない implement 中でも、改名後の状態を検証できる。
- **validate**: 新 checkout で subprocess として `kaji validate` を official と custom の全 workflow YAML に対して実行する。`--profile` を付けず `.kaji/config.toml` の全プロファイル（現在は `default` / `claude-only` / `codex-only` / `thorough` / `thorough-swapped` / `swapped` の 6 件）で成功すること。
- **新名での開始・終了の実行**: PATH の先頭に偽の `claude` / `codex` / `gh` を置く（既存の `tests/test_verdict_artifact_e2e_large_local.py` と同じ方式）。偽 agent は受け取ったプロンプトの先頭行（`kaji_harness/prompt.py:113-116` が作る ``Run the skill `<skill>`.`` か `$<skill> — run this skill.`）を記録し、プロンプト中の `verdict_path` に PASS を書く。偽 `gh` は呼び出しを記録し、決まった JSON を返す。
  - `kaji run .kaji/wf/official/dev.yaml <id> --from start --before design` で、`start` step に `kaji-issue-start` が渡り、PASS で `design` の手前で止まる。
  - `--from close` で `close` step に `kaji-issue-close` が渡り、workflow が `end` に遷移して終了する。
  - 記録したプロンプトに旧名（`issue-start` など）が現れない。
- **alias が無いこと**: 新 checkout で YAML の `skill:` を 1 件だけ旧名に戻すと、`kaji validate` と `kaji run` の preflight が非 0 で終わる。
- **TypeScript repo の start → baseline**（Finding 1）: TypeScript fixture（`.venv` を ignore しない）・ローカル bare remote・偽 provider で新名の start entry を実行し、worktree に `.venv` が無く `git status --porcelain` が空であること、続く baseline が `not_applicable`（`no_pytest_config`）で PASS することを確認する。start 後の未追跡ファイルは従来どおり `dirty_worktree` で止まる。
- 再開禁止判定は、新 checkout と同じ YAML を読む Medium の inventory テスト（`tests/test_recovery_workflow_inventory.py` の更新）と Small のテストで確認する。`kaji-issue-start`・`kaji-issue-close`・`kaji-i-pr` が official workflow に 1 件以上あり、それぞれが再開禁止になること。

### 長時間 acceptance の配置

- 該当なし。根拠: 入れ子の実 agent による `kaji run` や外部 agent を含む dogfooding、修正ごとの新環境での繰り返し受け入れを含まない。Large の `kaji run` は偽 agent で 2 step だけを動かすもので、ファイルのコピー・`kaji validate`（5 ファイル × 6 プロファイル）・`kaji run` 2 回を合わせても数十秒と見積もる（既存の偽 agent による `large_local` テストと同程度）。置き場所の implement step の timeout は `.kaji/wf/official/dev.yaml:111` で 6000 秒、その 25%（1500 秒）を大きく下回る。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術選定はない。ADR 008 をそのまま適用する（ADR 本文は履歴として書き換えない） |
| docs/ARCHITECTURE.md / .ja.md | あり | skill 名を参照している箇所の同期 |
| docs/dev/ | あり | `workflow_guide`・`development_workflow`・`skill-authoring`・`workflow-authoring`・`shared_skill_rules`・`baseline-check`（比較手順を本体の手順として明記）などの skill 名の同期。`*.ja.md` も同期 |
| docs/reference/ | あり | 設定・CLI リファレンス中の skill 名の同期 |
| docs/cli-guides/ | あり | `watch.md`・`failure-recovery.md` などの slash command 名の同期 |
| docs/guides/ | あり | `python-starter`・`typescript-starter`・`git-worktree`・`git-commit-flow` の skill 名の同期と、AGENTS.md の 4 区分への案内 |
| AGENTS.md | あり | 短い案内への整理、4 区分の手順、skill 表の新名化 |
| README.md / README.ja.md / llms.txt | あり | skill 名の同期 |
| CHANGELOG.md | あり | `[Unreleased]` に BREAKING CHANGE を追加 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| Issue #669 本文 | https://github.com/apokamo/kaji/issues/669 | 重要判断「全ての実行可能な自前 skill に kaji- を一度だけ付ける。配布時の名前変換なし。AGENTS.md を短い案内にし、必要時に既存文書を読む」「旧名 alias なし。step ID は維持し skill 参照を変更。旧版の実行は旧 checkout で完了させ…未定義の必須ゲートは成功扱いしない」 |
| Issue #670 本文 | https://github.com/apokamo/kaji/issues/670 | 完了条件「正本との差分、参照切れ、対象外の混入を CI または make check で検出。starter 保守、Herdr、リリース用 skill を含めない」— 配布対象の選定と参照切れ検出は #670 の担当 |
| Issue #584 本文 | https://github.com/apokamo/kaji/issues/584 | 「分割後の担当: #669 → #670 → 本 Issue → …」。共通原則「設定の重複や選択式の追加構成を増やさない」 |
| ADR 008 | docs/adr/008-no-backward-compat-layer.md | 決定 1「後方互換レイヤを書かない」、決定 2「BREAKING に壊れる契約・影響の判定方法・適用指針の 3 要素を必ず記載」、カスタマイズ済み repo 向けの説明が必要 |
| 再開禁止 skill | kaji_harness/recovery/models.py:33 | `NON_RESUMABLE_SKILLS = frozenset({"issue-start", "i-pr", "issue-close"})` — 旧名で再開禁止を判定している |
| 再開禁止判定 | kaji_harness/recovery/gates.py:170-197 | `_step_skill` で workflow から step の skill を取り、`NON_RESUMABLE_SKILLS` と照合する |
| skill 解決 | kaji_harness/skill.py | `validate_skill_exists` は `workdir / skill_dir / skill_name / "SKILL.md"` を解決。`CODEX_SKILL_DIR = ".agents/skills"` |
| skill_dir 設定 | .kaji/config.toml | `[paths] skill_dir = ".claude/skills"` |
| Python 固有手順 | .claude/skills/issue-fix-code/SKILL.md:139、.claude/skills/i-dev-final-check/SKILL.md:187-199 | `source .venv/bin/activate && ruff check kaji_harness/ ... && mypy kaji_harness/`、`make check` を直接指定 |
| vendored skill | tests/test_skill_migration.py | `VENDORED_SKILLS = frozenset({"show-and-grill"})`。upstream と同一内容を保つため書き換えない |
| baseline の実行 | kaji_harness/scripts/baseline_precheck.py:106-129、kaji_harness/baseline.py:120-121 | harness の interpreter で pytest を実行し、exit code が 0・1 以外（未収集の 5 を含む）は `invalid` になる |
| pytest の依存区分 | pyproject.toml `[dependency-groups] dev` | pytest は dev 依存で、`[project] dependencies` には無い（インストールした kaji では import できない） |
| 公式 dev の baseline step | .kaji/wf/official/dev.yaml:101-106、:111 | `baseline` は `PASS: implement` / `ABORT: end`。implement の timeout は 6000 秒 |
| skill の呼び出し文 | kaji_harness/prompt.py:113-116 | codex は `$<skill> — run this skill.`、それ以外は ``Run the skill `<skill>`.`` |
| 偽 agent の E2E | tests/test_verdict_artifact_e2e_large_local.py | PATH 上の偽 `claude` で実 `kaji run` を起動する既存の方式 |
| watch-triage の起動 | kaji_harness/watch/herdr.py:197 | `claude --dangerously-skip-permissions /watch-triage <event_file>` を組み立てる |
| テスト規約 | docs/dev/testing-convention.md | S/M/L の定義と `large_local` マーカー、省略してよい理由・いけない理由 |
| 重要判断の分類 | .claude/skills/_shared/critical-decision-checklist.md | 決定済み方針の具体化・可逆な未決事項・不可逆な未決事項の 3 分類と provenance の書式 |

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

| 区分 ID | 答える問い | 必須か |
|---|---|---|
| `develop` | コードを書く前に読む規約、開発環境の有効化方法 | 任意（無ければ報告に不足を書いて続行） |
| `test` | テストの実行方法と、テストの粒度の規約 | **必須**（テストを走らせる step） |
| `commit` | コミット前に必須の品質ゲート、コミットメッセージとマージの規約 | **必須**（コミットする step） |
| `worktree` | worktree 作成後に必要な準備（依存の導入など） | 任意（無ければ追加準備は無いものとして扱い、報告に記録） |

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
- **不足時の出力**: 必須区分（`test` / `commit`）の手順が見つからない step は、成功扱いせず `ABORT` を返す。`suggestion` に「不足している区分」「探した場所（AGENTS.md とたどったリンク）」「対処（AGENTS.md に手順か手順文書へのリンクを 1 行追記する例）」を書く。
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
- **baseline は pytest 前提のまま**: `kaji_harness/scripts/baseline_precheck.py` は `sys.executable -m pytest` を実行し、pytest の exit code 5（テスト未収集）などは `invalid`（ABORT）になる。本 Issue は baseline の汎用化をしない（完了条件は「kaji 本体の baseline の要件は維持する」）。pytest が無い repo で `dev` workflow の baseline step が ABORT になる点は「成功扱いしない」に反しないが、利用先向けの解消は本 Issue の範囲外とし、完了報告で親 #580 に引き継ぐ。
- **kaji の helper 呼び出し**: `python -m kaji_harness.scripts.*`（`maintainer_sweep`、`run_watched`、`series` など）は利用先の開発手順ではなく kaji 製品の helper 呼び出しである。配布環境での呼び出し形式（`kaji` サブコマンド化など）は本 Issue では変えない。ただし baseline の比較（`baseline_precheck --compare`）は品質ゲートの一部なので、skill から外して kaji 本体の文書（`docs/dev/baseline-check.md`）に置き、AGENTS.md から辿れるようにする。
- **kaji の workflow 規約文書へのリンク**: skill から `docs/dev/shared_skill_rules.md`・`docs/dev/workflow_completion_criteria.md` などへのリンクは、利用先の開発手順ではなく kaji workflow の規約である。これらを配布物にどう含めるか（参照切れの検出を含む）は #670 の完了条件「正本との差分、参照切れ、対象外の混入を CI または make check で検出」で扱う。本 Issue では、開発手順の文書（`docs/dev/development_workflow.md`、`docs/dev/testing-convention.md`、`docs/reference/python/*`、`docs/guides/git-*.md`）への直接指示だけを配布対象から外す。
- **`kaji issue start` の `.venv` symlink**（`kaji_harness/issue_start.py:699`）は harness の既存動作で、`.venv` の無い repo ではリンク先の無い symlink を作るだけで失敗しない。本 Issue では変えない。
- **文書の日英対訳**: `docs/` は `*.md` と `*.ja.md` の対訳になっている。名前の同期は両方に行う。
- **依存**: 前提 #612 は main に取り込み済み（review-ready で `f15559c` が HEAD の祖先と確認済み）。

## 方針

### 1. 改名（機械的な一括変更）

1. `git mv .claude/skills/<旧名> .claude/skills/<新名>` を改名表のとおり実行し、frontmatter `name:` を更新する。
2. `.agents/skills/` の既存 symlink を削除して新名で作り直す（リンク先は `../../.claude/skills/<新名>`）。
3. `.kaji/wf/**/*.yaml` の `skill:` を置換する。step ID・`on:` の遷移先は触らない。
4. skill 本文・`_shared/`・`.claude/agents/`・AGENTS.md・README・llms.txt・現行ガイド（`docs/` の `*.md` と `*.ja.md`）中の旧名の参照（`/issue-create`、`` `i-pr` ``、`.claude/skills/issue-start/` など）を新名へ置換する。
5. 置換対象は次の検出コマンドで洗い出し、置換後に同じコマンドで残りが 0 件（意図して残す識別子を除く）であることを確かめる。CHANGELOG の影響判定コマンドにも同じ形を使う。

```bash
OLD='issue-(create|start|design|implement|close|review-ready|fix-ready|review-design|fix-design|verify-design|review-code|fix-code|verify-code|small-change-execute|small-change-review)|i-dev-final-check|i-doc-(final-check|update|review|fix|verify)|i-pr|pr-fix|pr-verify|review-cycle|review-poll|baseline-precheck|incident-(cycle|investigate|review|fix|verify|report)|run-watched|watch-triage|series-create|maintainer-sweep|grill-me|release-starter|update-starter|review-starter-update|herdr-kaji-launch'
git grep -nE "(^|[^a-z-])(/|skill: *|skills/)($OLD|review|release)([^a-z-]|$)" -- . ':!CHANGELOG.md' ':!draft/' ':!docs/adr/' ':!docs/rfc/'
```

過去の記録（`CHANGELOG.md` の既存項目、`draft/design/` の過去設計書、ADR・RFC の本文）は履歴なので書き換えない。

### 2. 開発手順の委譲（`_shared/project-procedures.md`）

新しい内部資料 `_shared/project-procedures.md` に、skill が利用先の開発手順を見つける手順を 1 か所にまとめる。各 skill は必要な区分だけをこの資料経由で解決し、kaji 本体専用のコマンドやパスを直書きしない。

```text
resolve(category, worktree):
  entry = worktree/AGENTS.md if exists else worktree/CLAUDE.md if exists else None
  if entry is None: return Missing(category, searched=[AGENTS.md, CLAUDE.md])
  read entry; if it states `category` directly: return it
  follow only the links whose text/heading matches `category` (testing, quality gate, commit, worktree, style ...)
  read the linked section; return it if found
  return Missing(category, searched=[entry, followed links])

on Missing:
  required category (test / commit) -> ABORT, suggestion = missing category + searched + one-line AGENTS.md example
  optional category (develop / worktree) -> continue, write "not defined" in the step report
```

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
- **影響の判定方法**: 方針 1 の `git grep` 1 コマンド（利用先 repo で実行し、ヒットがあれば影響あり）。あわせて `AGENTS.md` に 4 区分の手順があるかを確認する。
- **適用指針**: 未カスタマイズなら新版の skill と workflow YAML を再コピーし、AGENTS.md に手順を追記する。カスタマイズ済みなら、ディレクトリ改名・frontmatter `name:`・YAML の `skill:`・skill 間参照の置換規則（`kaji-` を前置、`kaji-run-verify` と `show-and-grill` は除外）と、直書きした品質ゲートを AGENTS.md へ移す点を、本 PR への参照とともに示す。
- **旧 run の扱い**: 旧名で始めた run は旧 checkout で完了させる。新 checkout では新規 run で始める。

### 6. 変更範囲

`.claude/skills/`、`.agents/skills/`、`.kaji/wf/`、`kaji_harness/`（recovery・watch・案内文）、`tests/`（参照の更新と新規テスト・fixture）、AGENTS.md、README.md / README.ja.md、llms.txt、`docs/`（現行ガイド・リファレンスの `*.md` と `*.ja.md`）、CHANGELOG.md。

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
| baseline の汎用化 | 行わない（pytest 前提のまま） | Issue 完了条件「kaji 本体の make check、baseline、レビューの要件は維持する」、スコープ境界「利用先の品質ゲートは生成しない」 | 制約に明記し、非 pytest repo での ABORT は完了報告で親 #580 に引き継ぐ |
| 永続化済みの識別子 | `ContinueSender` の `"watch-triage"` などは変えない | AI 仮定。根拠: skill の呼び出しではなくデータ値・成果物パスで、変えると既存の ledger・成果物と食い違う。検証箇所: review-code | 出力の節に「変えない識別子」として列挙し、テストの許可リストに理由を付ける |

## テスト戦略

### 変更タイプ

- 実行時コードの変更（`NON_RESUMABLE_SKILLS`、watch-triage の起動コマンド、CLI の案内文、workflow YAML の skill 解決）と、skill・文書の変更の組み合わせ。

### 実行時コードの変更の場合

#### Small テスト

- `NON_RESUMABLE_SKILLS` が新名 3 件と一致し、旧名を含まない。
- `non_resumable_skill_hits` が新名の step を再開禁止として検出し、無関係な step を検出しない。
- watch の起動コマンド生成（`watch/herdr.py`）が `/kaji-watch-triage <event_file>` を返す。
- CLI の案内文（`issue_start` の完了報告、`kaji issue` の案内、maintainer-sweep の表、codex review-poll の案内）が新名の slash command を出す。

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
  - fixture（`tests/fixtures/consumer-repos/python/` と `typescript/`）: 各 fixture の AGENTS.md から Markdown リンクをたどって、4 区分の見出しまたは記述に到達できる。不足 fixture（`test` / `commit` を欠く）では到達できない区分が検出される。リンク探索は `project-procedures.md` に書いた探索規則（AGENTS.md → CLAUDE.md、区分に合うリンクだけをたどる）と同じ規則で行う。
  - kaji 本体の AGENTS.md も同じ探索で 4 区分に到達し、`commit` 区分に `make check` と baseline 比較手順への到達経路がある（本体の要件の維持）。
- **CHANGELOG**: `## [Unreleased]` の `### BREAKING CHANGE` に、壊れる契約・影響判定コマンド・適用指針（カスタマイズ済み向けを含む）・旧 run の扱いがある。
- **既存テストの更新**: 旧名を参照する既存テスト（`tests/test_recovery_workflow_inventory.py`、`tests/test_starter_skills.py`、`tests/test_skill_migration.py` など。洗い出しは方針 1 の grep を `tests/` に当てて行う）を新名に更新し、意味を変えずに通す。

#### Large テスト

- `large_local`: リポジトリの HEAD を `tmp_path` に `git clone` した新しい checkout で、subprocess として `kaji validate` を official と custom の全 workflow YAML に対して実行し、全プロファイル（`default` / `claude-only` / `codex-only`）で成功する（新 checkout での参照解決と validate）。
- `large_local`: 同じ新 checkout に旧名の skill ディレクトリを 1 つだけ戻した（または YAML の `skill:` を旧名に戻した）状態では `kaji validate` が非 0 で終わり、旧名が解決されないことを確認する（alias が無いことの確認）。
- 再開禁止判定は、新 checkout と同じ YAML を読む Medium の inventory テスト（`tests/test_recovery_workflow_inventory.py` の更新）と Small のテストで確認する。開始 step（`kaji-issue-start`）・終了 step（`kaji-issue-close`）・PR 作成 step（`kaji-i-pr`）が official workflow に 1 件以上あり、それぞれが再開禁止になることを検査する。
- いずれもネットワーク・GitHub・実 agent は使わない。
- 実 GitHub への接続（`large_forge`）や実 agent の起動は行わない。完了条件「外部サービスや実際の課金を必要とせずに再現できるテスト」に従い、新 checkout からの開始確認は上の validate・skill 解決・再開判定で代える。

### 長時間 acceptance の配置

- 該当なし。根拠: 入れ子の `kaji run`、外部 agent を含む dogfooding、修正ごとの新環境での繰り返し受け入れを設計に含めない。新 checkout の確認は `git clone`（ローカル）と `kaji validate` の subprocess 起動で、1 回あたり数秒〜数十秒であり、implement step の timeout（2400 秒）の 25%（600 秒）を大きく下回る。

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
| baseline の実行 | kaji_harness/scripts/baseline_precheck.py、kaji_harness/baseline.py | pytest を実行し、想定外の exit code は `invalid` になる |
| watch-triage の起動 | kaji_harness/watch/herdr.py:197 | `claude --dangerously-skip-permissions /watch-triage <event_file>` を組み立てる |
| テスト規約 | docs/dev/testing-convention.md | S/M/L の定義と `large_local` マーカー、省略してよい理由・いけない理由 |
| 重要判断の分類 | .claude/skills/_shared/critical-decision-checklist.md | 決定済み方針の具体化・可逆な未決事項・不可逆な未決事項の 3 分類と provenance の書式 |

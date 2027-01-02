# スキル作成マニュアル

[English](skill-authoring.md)（英語正本）

kaji_harness から呼び出されるスキルの書き方。

## スキルの役割

スキルは「1ステップの実作業」を担うプロンプト資産。ハーネスは何をどの順で実行するかを制御し、スキル本体は agent（Claude Code / Codex / Antigravity）がネイティブにロードして実行する。

**ハーネスはスキルの中身を読まない**。スキルのロードは CLI に完全に委譲する。ただし、実行結果として出る `VERDICT` の出力契約には依存する。

## ファイル配置

スキルの実体は `.kaji/config.toml` の `paths.skill_dir` で指定されたカノニカルディレクトリに置く。他エージェント用ディレクトリ（例: `.agents/skills/`）はカノニカルディレクトリへのシンボリックリンクとして構成する。ハーネスは `skill_dir` と `skill` フィールドからパスを解決する（`agent` フィールドはパス解決に使用しない）。`skill_dir` の基準は project root（`.kaji/config.toml` のあるディレクトリ）で、step の `workdir` ではない。

```toml
# .kaji/config.toml
[paths]
skill_dir = ".claude/skills"   # 必須。カノニカルディレクトリ
```

```
.claude/skills/           # カノニカルディレクトリ（skill_dir で指定）
  kaji-issue-design
  kaji-issue-implement
  kaji-issue-review-code

.agents/skills/           # 他エージェント用 symlink
  kaji-issue-review-code -> ../../.claude/skills/kaji-issue-review-code
```

各スキルはディレクトリで、`SKILL.md` を含む。

### codex step の skill 解決（`$<skill>` と `.agents/skills`）

`agent: codex` の step では、harness は prompt の先頭行を `$<skill> を実行してください。` にして
skill を明示的に呼び出す（claude / antigravity は従来の ``スキル `<skill>` を実行してください。``）。
新規実行と resume の両方で同じ形式になる。interactive terminal で codex を起動する場合も、
agent に渡す初期メッセージの先頭に同じ行が付く。

Codex は `$<skill>` を、起動 cwd から Git repo root まで（両端を含む）の各階層の
`.agents/skills/<skill>/SKILL.md` から解決する。repo root より上の `.agents/skills` は使わない。
解決できない `$<skill>` はエラーにならず普通の文字列として扱われ、Codex が自力でファイルを探しに行く
（fail-open）。これを防ぐため、preflight（`kaji run` / `kaji validate` / `kaji recover` / series loader 共通）は
codex step ごとに次を検証し、欠けていれば Codex を起動する前にエラーで止める。

- 起点は step の実効 workdir（`step.workdir` > workflow の `workdir` > project root）。symlink を
  解決した実パスから、`.git`（ディレクトリまたは worktree / submodule の `gitdir:` ファイル）を持つ
  最も近い祖先までの各階層の `.agents/skills/<skill>/SKILL.md` を候補にし、どれか 1 つあれば合格
- workdir が kaji の project root の外の別 Git repo にある場合は、その repo の root が境界になる。
  project root の `.agents/skills` は数えない。入れ子の repo では内側の root で止まる
- Git repo が見つからない workdir では、workdir 直下の `.agents/skills/<skill>/SKILL.md` 1 箇所だけを見る
- user / admin スコープの skill は合格扱いにしない
- `..` を含む skill 名は拒否する。候補の symlink は Git repo 内の別ディレクトリを指すものは許可し、
  resolve 後に repo の外（Git repo 外の workdir では workdir の外）へ出るものは拒否する。範囲内の同名候補が
  1 つでも外へ出れば、他に正しい候補があっても不合格にする
- `exec_script` を宣言した skill は agent を起動しないため対象外
- 存在とパスの安全性だけを保証する。SKILL.md の frontmatter `name` とディレクトリ名の一致は検査しない
  （`$<ディレクトリ名>` で解決させるため、`name` はディレクトリ名と揃える）

codex step で使う skill は、workdir から Git repo root までのどこか（通常は repo root）に
`.agents/skills/<skill>` を canonical への symlink として必ず用意する
（例: `.agents/skills/kaji-review -> ../../.claude/skills/kaji-review`）。サブディレクトリを workdir にする場合も、
repo root にあればサブディレクトリへの複製は不要。

確認済みの Codex version は codex-cli 0.159.2（`codex exec` / `codex exec resume` で `$<skill>` が
skill として注入されることを実機で確認）と codex-cli 0.163.0（repo root・中間ディレクトリ・
`git worktree add` した worktree の root にある skill がサブディレクトリの cwd から注入され、repo root より上の
skill は注入されないことを実機で確認。#489）。最低 version は強制しない。

## 命名と開発手順の解決

- kaji の実行可能な skill は全て `kaji-<name>` という名前にする（Issue #669）。接頭辞は一度だけ付け
  （`kaji-run-verify` はそのまま）、vendored の `show-and-grill` と内部資料 `_shared` は改名しない。
  旧名の alias は無い。workflow の step ID には接頭辞を付けない。
- skill に特定 repo の開発手順（環境の有効化、テストのコマンド、コミット前のゲート（品質チェック）、
  変更をどうコミットに分けるかを含むコミット規約、worktree の準備、コーディング規約）を直書きしない。
  利用先 repo の `AGENTS.md`（無ければ `CLAUDE.md`）から
  [`.claude/skills/_shared/project-procedures.md`](../../.claude/skills/_shared/project-procedures.md)
  の規則で `develop` / `test` / `commit` / `worktree` の手順を解決し、テストやコミットを行う step は
  必須の手順が無ければ `ABORT` で止める。配布対象の skill に kaji 専用の手順が残っていないことは
  `tests/test_project_procedures.py` が検査する。kaji 本体の手順は `AGENTS.md` の Development procedures 節にある。

## skill を kaji の配布物に入れる

`.claude/skills/` の skill は、kaji の wheel と sdist に同梱する公式資材の正本である（Issue #670）。skill の
ディレクトリを足す・改名する・消すときは、`kaji_harness/distribution/allowlist.toml` で分類する: `[skills] include`（配る）か、
`[skills.exclude]` のどれか 1 つの区分（starter、herdr、release、maintainer、custom）。配る skill が `docs/….md` の
パスに触れる・リンクするときは、そのパスを `[docs]` で分類する（skill が読み込みを指示するなら `bundle`、それ以外は
`reference`・`destination`・`placeholder`）。未分類の skill や文書、参照切れ、禁止 skill の混入は `make check` で止まる。
手順: [distribution.ja.md](distribution.ja.md)。

## 段階的開示と遅延読込

`SKILL.md` は、その step の責務、必須不変条件、実行順、どの資料をいつ読むかに絞る。常時不要な長い手順・出力雛形は skill 配下へ分離し、使う Step で読む。

```text
.claude/skills/kaji-issue-implement/
  SKILL.md
  references/             # 状況依存の詳細手順・rubric mirror
  templates/              # 終盤だけ使う報告雛形
```

- `references/`: 責務を維持したまま遅延読込する詳細手順。`SKILL.md` に読込 Step を明記する
- `templates/`: コメントや報告を生成する直前に読む雛形。開始時の前提知識へ含めない
- repo 横断で参照される正本規約は `docs/` に置く。skill 配下へ規則本文を複製しない
- quickref を設ける場合は最小規律と正本 pointer だけを置き、同期責務を `documentation_update_criteria.md` に定義する
- 参照する範囲（節、版、差分）は、範囲によって判定が変わるときだけ示す。読み方は agent に任せ、一部だけ読むか全文を読むか、いつ読み直すか、初めて読むことは書かない
- 外部化によって gate、証跡、verdict、停止基準などの責務を削除してはならない

参照ファイルの存在だけでは agent が読む保証にならないため、`SKILL.md` の該当 Step に、どの資料を何のために使うかを明記する。

## スキルの言語と出力言語

Issue #582 以降、skill は英語で書き、agent が人に向けて書く成果物は repository ごとの出力言語で書く。

- **skill は英語で書く**: `.claude/skills/` の skill と `.claude/agents/` の subagent 定義は英語で書く。
  英語の文面が唯一の正本で、日本語の写しは持たない。訳す・書き直すときも手順・判定基準・verdict の status・
  遷移・コマンドは変えず、訳語の都合で条件を緩めたり強めたりしない。
- **出力言語**: Issue コメント、Issue / PR のタイトルと本文、設計書、verdict の `reason` / `evidence` /
  `suggestion` は `.kaji/config.toml` の `[output] language`（BCP 47 形式の言語タグ。既定 `en`）で書く。
  ハーネス経由の agent step ではコンテキスト変数 `output_language` と prompt の `## Output language` 節で渡る。
  手動で起動した skill（`/kaji-pr-fix` など）は `kaji config output-language` で実効値を得る。
  設定の詳細は [configuration.md](../reference/configuration.md) を参照。
- **規則文書への参照**: 成果物を書く skill は全て
  [`.claude/skills/_shared/output-language.md`](../../.claude/skills/_shared/output-language.md) を参照する
  （出力言語の決め方、見出しの書き方と読み方、機械照合トークンの一覧、見出しの英語名と既存の日本語見出しの対応表）。
  skill の中では見出しを英語名で書き、冒頭で「`_shared/output-language.md` に従い出力言語で書く」と示す。
- **機械照合トークンは訳さない**: `grep` / `jq` / コードで照合する文字列や skill 間で共有する文字列
  （`<!-- kaji-verdict: ... -->`、`---VERDICT---` と status 値、`<!-- kaji-follow-up-* -->`、
  `## Pre-Handoff Review`、`- **Route**:`、確認できる時期の 5 書式、`> **Worktree**:` / `> **Branch**:`、
  `type:*` ラベル、CHANGELOG の見出しなど）は出力言語に関係なく原文のまま書き、原文のまま読む。
  一覧の正本は `_shared/output-language.md` § 4。
- **日本語を残してよい箇所（allowlist）**: skill に日本語を残してよいのは、訳さない機械照合トークン、
  書き直さない既存の日本語（旧見出しや `- **経路**:` など）を読む照合、リンク先（`](...)` の中。
  `docs/` の日本語の anchor など）、`_shared/output-language.md` の対応表の `ja` 列、
  vendored の `show-and-grill` の利用者の言語の例示だけ。allowlist は `tests/test_skill_language.py` の
  1 か所に置き、ファイルと行の文字列で指定する。同テストは、成果物を書く skill が
  `_shared/output-language.md` を参照していることも検査する。
- **`docs/` へのリンク**: skill から `docs/` への相対リンクは維持する（`make verify-docs` で検査）。

## SKILL.md フォーマット

```markdown
---
name: kaji-issue-review-code
description: "コードレビューを実施し、verdict を返す"
---

# Issue Review Code

(スキルの説明とプロンプト本文)

## 出力フォーマット

必ず以下の形式で verdict を出力すること:

---VERDICT---
status: PASS
reason: |
  レビュー対象のコードは設計書との整合性・品質基準を満たしている。
evidence: |
  - テストカバレッジ: 87%（目標80%以上）
  - ruff / mypy: エラーなし
  - 設計書の全要件が実装されている
suggestion: |
---END_VERDICT---
```

### exec_script: LLM 中継なしの deterministic skill

LLM の判断を必要としない決定論的 skill（GitHub API polling、固定アルゴリズム計算など）は、
frontmatter に `exec_script` フィールドを追加することで agent spawn を skip し、harness が
直接 `python -m <module>` として subprocess 実行する経路を選択できる。

> **inline 用途には workflow.yaml の `exec:` を検討**: SKILL.md を介さず、その workflow に
> 閉じた ad-hoc な決定論 step（metrics 収集 / artifact dump / 外部 CLI 呼び出し）を宣言したい
> 場合は、skill ファイルを増やさず workflow.yaml の step に `exec:` を書ける（Issue #205）。
> named・再利用・ドキュメント価値がある決定論処理は `exec_script` skill、その場限りの inline
> 処理は `exec:` step、という使い分けが目安。両者の比較は
> [`workflow-authoring.md` § exec-step（script step）](workflow-authoring.md) を参照。

```markdown
---
name: kaji-review-poll
description: codex auto-review polling
exec_script: kaji_harness.scripts.review_poll_entry
---
```

| フィールド | 型 | 必須 | 説明 |
|-----------|-----|------|------|
| `exec_script` | str | 任意 | Python module dotted path。`python -m <value>` で実行される |

現行の exec_script skill: `kaji-review-poll`（`kaji_harness.scripts.review_poll_entry`）、`kaji-issue-start`
（`kaji_harness.scripts.issue_start`。Issue #569）。どちらも手動用の CLI（`kaji pr review-poll` /
`kaji issue start <issue_id>`）が同じ entry `main` に合流する。

**制約**:
- 値は Python identifier の `.` 区切り表記（`[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*`）のみ。
  違反は skill load 時に `SkillFrontmatterError` で fail-fast（path traversal / shell metachar を
  構文段階で遮断）。
- 設定された skill を呼ぶ step では workflow YAML の `agent` / `model` / `effort` が無視される
  （harness が WARN を出す）。step 側で `agent` を省略してよい。

**入力（harness が env として注入）**:

| env 変数 | 説明 |
|----------|------|
| `KAJI_ISSUE_ID` | canonical issue id |
| `KAJI_ISSUE_REF` | 人間可読の Issue 参照 |
| `KAJI_STEP_ID` | 実行中の step id |
| `KAJI_WORKTREE_DIR` | Issue worktree の絶対パス |
| `KAJI_BRANCH_NAME` | Issue branch 名 |
| `KAJI_PROVIDER_TYPE` | `github` |
| `KAJI_GIT_REMOTE` | git remote 名（既定 `origin`） |
| `KAJI_DEFAULT_BRANCH` | default branch 名 |
| `KAJI_PR_ID` | 開いた PR の番号（数値文字列）。決まったときだけ注入する（[PR の決め方](../cli-guides/github-mode.ja.md#213-工程が扱う-pr-の決め方-kaji-issue-resolve-pr)） |
| `KAJI_PR_REF` | `gh:<n>` 形式の PR 参照。`KAJI_PR_ID` と一緒に注入する |
| `KAJI_TMP_DIR` | attempt 固有の一時作業ディレクトリ（正規化済み絶対パス。Issue #407）。設定されていると、`kaji issue` / `kaji pr` は工程の中の呼び出しとみなし、60 秒で終わらない `gh` を打ち切る（[詳細](../cli-guides/github-mode.ja.md#36-gh--did-not-finish-within-60-seconds-and-was-stopped)） |
| `TMPDIR` / `TMP` / `TEMP` | `KAJI_TMP_DIR` と同値。標準的な一時ファイル API を同ディレクトリへ誘導する |

`KAJI_TMP_DIR` / `TMPDIR` / `TMP` / `TEMP` は `exec_script` に限らず **agent step を含む全 dispatch 経路**
（headless / interactive terminal / `exec` / `exec_script`）のプロセス環境に入る（agent 経路へはこの 4 変数と、
verdict 公開契約を指す `KAJI_VERDICT_CONTRACT`（Issue #568。後述 § verdict 出力規約）のみ。他の `KAJI_*` は script-like 専用）。実体は project root 直下の `tmp/kaji/<issue_id>/<NNNN>/`（Issue 内の通し番号。Issue #508）
で、親環境の同名変数は上書きされる。kaji 固有の処理は `$KAJI_TMP_DIR` を明示参照してよい
（例: `git diff > "$KAJI_TMP_DIR/diff.txt"`）。runner 自体は環境変数を設定するだけで、プロセスの明示的な
`/tmp` 書き込みを禁止・強制しない。ただし本 repo の skill 手順（`.claude/skills/`）では、Issue 番号を含まない
絶対パスの `/tmp` 配下のファイルを書かない（同時に流れる別 Issue の workflow と衝突するため。Issue #548）。
skill の一時ファイルは [`_shared/skill-tmp-resolve.md`](../../.claude/skills/_shared/skill-tmp-resolve.md)
（[`kaji issue tmp-dir`](../cli-guides/issue-close.ja.md#kaji-issue-tmp-dir) を実行する）で
1 回だけ解決した置き場（harness 経由は `KAJI_TMP_DIR`、手動起動は main checkout の
`tmp/kaji/<issue_id>/manual-XXXXXX/`）に置く。解決は Bash 呼び出しをまたいで残らないため、各コマンドで
`$KAJI_TMP_DIR` を直接参照せず、解決した絶対パスを使い回す。解決したパスは空白を含みうるため、コマンドでは
`"[skill_tmp_dir]/<ファイル名>"` のようにパス全体を二重引用符で囲む。例外は Issue 番号を含むパス
（`kaji-incident-review` の `git worktree add` 先。main checkout の `tmp/` 配下に置くと nested worktree になり、
`kaji-issue-close` の削除で stale な worktree 登録が残るため）で、`tests/test_skill_tmp_paths.py` が
`.claude/skills/` 全体を検査する。runner は作成した dir を削除しない。Issue 単位の `tmp/kaji/<issue_id>/` は `kaji-issue-close` が Issue close 後に
削除する（harness 経由では close step 自身の attempt dir とその親 dir を残す）。詳細は
[ARCHITECTURE.md](../ARCHITECTURE.md) § 実行アーティファクトの layout。

**出力契約**:
- verdict ブロックを stdout に出力する責務は script 側にある（既存 `kaji_harness.scripts.codex_review_poll.emit_verdict()` 同型）。
- exec_script 経路では **comment fallback も行われない**（Issue #449）。verdict の正本は stdout と
  `KAJI_VERDICT_PATH` のみで、Issue コメントにだけ verdict を残しても採用されない。
- exec_script 経路では **AI formatter fallback は呼ばれない**（fabrication 防止 + 決定論性維持）。
  delimiter 不在は `VerdictNotFound` で fail-loud。
- script は verdict を emit したら **必ず `return 0`** で終了する。ABORT / RETRY 等の業務失敗は
  verdict status で表現し、`sys.exit(1)` で表現してはならない。
- catastrophic 失敗（依存 CLI 不在、import エラー等）は raise させてよい。harness が
  `ScriptExecutionError` として ERROR 扱いする（non-zero exit は stdout の verdict 有無を
  問わず常に fail-loud）。

## verdict 出力規約

すべてのスキルは作業完了時に、以下の verdict を **3 経路** で残さなければならない（Issue #220）。

```
---VERDICT---
status: <PASS | RETRY | BACK | ABORT>
reason: |
  (1-2文で判断理由を要約)
evidence: |
  (判断の根拠となる具体的情報。テスト結果、レビュー指摘、差分など)
suggestion: |
  (ABORT/BACK 時は必須: 次のアクションの提案)
---END_VERDICT---
```

スキルが各経路へ書き込む順序は次のとおり。これは後述の harness verdict 解決順とは別概念である。

1. **作業報告 Issue comment 末尾（fallback）**: 作業報告コメントの末尾に、上記 `---VERDICT---` block をそのまま追記する。verdict 専用コメントを新設せず、既存の作業報告コメントの末尾に足すだけでよい。
2. **stdout（互換 fallback）**: 同じ `---VERDICT---` block を stdout にも出力する。
3. **artifact `verdict.yaml`（primary / 公開は最後）**: agent step は prompt の出力要件に示される `kaji verdict publish --status=<S> --reason=<R> --evidence=<E> [--suggestion=<G>]` で公開する（Issue #568）。`verdict_path` を agent が直接書いてはならない。各値は `--field=value` 形式で、区切り語を引用符で囲んだ heredoc（`<<'KAJI_VERDICT_EOF'`）に本文をそのまま書く。コマンドは runner が attempt ごとに書く契約 `verdict-contract.json`（env `KAJI_VERDICT_CONTRACT` が指す）から公開先と許容 status（`step.on` のキー）を決め、正規化（前後の空白除去・YAML 禁止制御文字の `U+FFFD` 置換）と検証（status・reason / evidence 非空・ABORT / BACK* の suggestion 非空）を通し、既存 parser で同じ値に読み戻せる pure YAML（`---VERDICT---` delimiter なし）を、上書きせず原子的に公開する（同じディレクトリの一時ファイル + `os.link`）。exec_script は従来どおり env `KAJI_VERDICT_PATH` へ自分で書く。

   | exit | 意味 | agent の対応 |
   |:---:|------|------|
   | 0 | 公開完了（stdout 1 行 `verdict published: step=... attempt=NNN status=... path=...`） | 終了する |
   | 1 | 入力が無効（status が `on:` 外、reason / evidence が空、ABORT / BACK* で suggestion が空）。`verdict.yaml` は作られない | stderr を読んで値を直し、同じ attempt 内で再実行する |
   | 2 | 状況エラー（`KAJI_VERDICT_CONTRACT` 未設定、契約の欠落・破損・不整合、`result.json` のある終了済み attempt、`verdict.yaml` が既にある＝公開済み） | 再実行しない。`verdict_path` を手書きせず報告する |
   | 3 | I/O エラー（hard link を作れないファイルシステムを含む）または直列化の不変条件違反。`verdict.yaml` は作られていない | 同上 |

ハーネスはこの 3 経路を **artifact → comment → stdout** の順で解決する（詳細は [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md) § Verdict 判定機構）。agent step の comment 経路では、body 1 行目の `kaji-verdict` marker が別 step を指すコメントは候補から除外される（Issue #449。marker 無しコメントは従来どおり候補）。exec / exec_script step は comment 経路を持たない。`verdict_path` への公開が primary 経路であり、`kaji issue comment --body` の引数や別コマンドの入力にだけ verdict を埋めても、artifact / 作業報告コメント末尾 / stdout のいずれにも残っていなければ判定されない。判定コメントの投稿は best-effort である。`kaji issue comment` は投稿を 1 回試み、失敗すれば非 0（exit 3）で終わるだけで、配送成功の保証（CLI 内 retry・永続 outbox）も冪等性も持たない。投稿後・`verdict.yaml` 公開前の停止から再実行すると同じ報告が再投稿されうる。有効な `verdict.yaml` が公開済みなら判定はそれで決まるが、artifact 不在で comment fallback に落ちる場合は、同一秒の前 attempt コメントの採用や最新コメントの block 破損による `VerdictParseError` が起こりうる。投稿の統合・重複抑止は行わない（start 報告のみ #569 で照合後 dedupe。採否の根拠と再検討条件は [ADR 013](../adr/013-verdict-comment-publication.md)）。
interactive terminal runner では `verdict.yaml` の出現が次 step への完了トリガになるため、agent は Issue comment 投稿などの外部副作用を完了してから、最後に `kaji verdict publish` で `verdict.yaml` を公開する。`os.link` の成功が公開の確定点であり、書き込み途中の内容が完了トリガとして見えることはない。runner は既存の手書き `verdict.yaml`（exec_script の出力や移行前の artifact）もこれまでどおり読む。

公開される `verdict.yaml` の例（pure YAML）:

```yaml
status: PASS
reason: |
  設計書と整合し品質基準を満たす
evidence: |
  ruff / mypy / pytest すべて pass
suggestion: |
```

**verdict 不在は fail-loud** (Issue #193 / #220): artifact `verdict.yaml` も、現在 attempt 以降の作業報告コメント末尾 block も、stdout の `---VERDICT---` delimiter も一切無いままセッションが終了した場合、ハーネスは AI formatter で穴埋めせず `VerdictNotFound` を `HarnessError` として raise する（`EXIT_RUNTIME_ERROR (= 3)` にマップ）。逆に `verdict.yaml` が「存在するが壊れている / 必須欠落 / invalid status」場合も fail-loud（comment / stdout へは fallthrough しない）。`ScheduleWakeup` 等で再起動を期待する場合でも、メインセッション終了時点で verdict を上記 3 経路に残す責務はスキル側にある。

> **stdout 経路の段階廃止方針**: stdout への verdict 出力は、未移行スキル・stdout ベースの既存テストとの互換のための fallback として当面残す。全スキルが `verdict.yaml` を書く運用に移行した後、stdout 経路の段階廃止を別 Issue で検討する。

### verdict の選択基準

| verdict | 使用条件 |
|---------|---------|
| `PASS` | 目標を達成し、次ステップへ進んでよい |
| `RETRY` | 同一ステップを再実行することで解決できる問題がある |
| `BACK` | 前段のステップを修正しなければ解決できない問題がある |
| `ABORT` | ワークフロー全体を停止すべき重大な問題がある |

**制約**:
- `ABORT` / `BACK` の場合、`suggestion` は必須（空文字不可）
- `evidence` は必須（空文字不可）
- `reason` は必須（空文字不可）
- `status` は上記4値のみ有効

### YAML block scalar の利用

`reason` / `evidence` / `suggestion` は、1 行で済む場合も含めて常に YAML literal block scalar（`|`）で書く
（Issue #536）。`|` の後で改行し、各行を同じ 2 スペースで字下げする。block scalar では `: `・`#`・引用符・`\`・改行が
エスケープなしで内容として保持される。plain scalar（引用符なし）は `: ` で `ScannerError`、` #` 以降はコメント扱いで
黙って切り詰められ、double-quoted（`"..."`）は値中の `"` / `\` で壊れ、改行は空白に畳まれる。
「ABORT / BACK 時は必須」等の注記は YAML の値に混ぜず、block の外に書く。不要な `suggestion` は `suggestion: |` の後を空にする。

```
---VERDICT---
status: RETRY
reason: |
  テストが3件失敗している
evidence: |
  FAILED tests/test_workflow_parser.py::TestValidationErrors::test_empty_steps
  FAILED tests/test_cli_args.py::TestBuildClaudeArgs::test_basic_args
  FAILED tests/test_state_persistence.py::TestSessionState::test_load_or_create
suggestion: |
  失敗しているテストを修正してから再試行すること。
  特に workflow_parser のエラーは型チェックの問題と思われる。
---END_VERDICT---
```

## ハーネスが注入するコンテキスト変数

スキルのプロンプトには以下の変数が自動注入される。

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub Issue 番号。例: `"153"`） |
| `issue_ref` | str | 人間可読の Issue 参照（`#<issue_id>`。例: `"#153"`） |
| `step_id` | str | 現在のステップ ID |
| `design_path` | str | 設計書の repository 相対パス。`[paths].design_dir`（未設定時は legacy default `draft/design`）配下の `issue-<id>-<slug>.md`（Issue #397） |
| `verdict_path` | str | 当該 attempt の `verdict.yaml` 絶対パス（Issue #220）。agent step は直接書かず、`kaji verdict publish` で公開する（Issue #568）。exec_script 経路では env `KAJI_VERDICT_PATH` として注入され、script が自分で書く |
| `step_timeout_seconds` | int | この attempt に適用される step timeout（秒）。解決済みの値（step → workflow → config）（Issue #421。agent step のみ） |
| `attempt_started_at_utc` | str | attempt 開始時刻。ISO 8601 UTC（`2026-10-03T04:27:28Z`）、秒未満切り捨て（Issue #421） |
| `attempt_deadline_utc` | str | この attempt の hard deadline。同形式・秒未満切り捨て（実 deadline 以前の保守側）。延長されない（Issue #421） |
| `previous_verdict` | str | 前ステップの verdict 要約（resume ステップ等） |
| `cycle_count` | int | 現在のサイクルイテレーション（サイクル内ステップのみ） |
| `max_iterations` | int | サイクルの上限回数（サイクル内ステップのみ） |
| `pr_requires_code_review` | str | 実行中の workflow に skill `kaji-issue-review-code` の step があれば `true`、なければ `false`。定義だけで決まるので、`--from` で始めても変わらない。`false` のとき、`kaji-i-pr` は `kaji issue create-pr` に `--no-code-review` を付ける（Issue #800） |
| `output_language` | str | 出力言語。`[output] language` の実効値（既定 `en`）。成果物はこの言語で書く（Issue #582。agent step のみ。§ スキルの言語と出力言語） |

スキルは設計書の置き場所を固定 path として直書きせず、注入された `[design_path]` を参照する（`kaji config design-dir` で directory のみ取得することもできる）。

agent step の prompt には、変数の直後に `## Skill source` 節も入る（Issue #728）。step を起動した checkout の skill directory を絶対パスで示し、`worktree_dir` に移った後もその写しに従うよう agent に伝える。この場所は preflight が検査した場所と同じで、step の `workdir` にサブディレクトリや別の repo を指定しても変わらない。`## Output language` 節の `_shared/output-language.md` も、同じ場所の下の絶対パスで示す。このため、どちらの `_shared/` を読むかを各スキルに書く必要はない。同じ節で、すべての工程に共通する大方針 `_shared/principles.md` に従うことも伝えるので、workflow の skill に参照を書く必要もない。この 2 つのファイルは、あるときだけ案内する。自作の skill だけの repo に `_shared/` は要らない（Issue #842）。原則と理由は [どの版の kaji と手順が動くか](../guides/git-worktree.ja.md#どの版の-kaji-と手順が動くか) を参照。

`previous_verdict` は `resume` 指定ステップに注入される。`review-code` のように独立評価が必要なステップには注入されない。修正系スキルでは、詳細なレビュー内容は Issue コメントを正とし、`previous_verdict` は補助的な要約として扱う。

## 実行期限と期限前 checkpoint

agent step の prompt には `## 実行期限` 節と上記 3 変数が入る（Issue #421）。hard deadline は延長されず、
到達時点で `verdict_path` が未公開なら harness が session を終了する（[workflow-authoring.md](workflow-authoring.md)
§ timeout と attempt deadline）。長時間処理を行う skill は次を守る。

- 長時間処理の開始前と主要フェーズの境界で `date -u +%Y-%m-%dT%H:%M:%SZ` により残時間を確認し、
  commit・コメント・verdict 公開に充てる予備時間 R を残して切り上げる。変数がない（手動実行）場合は適用しない
- 期限前 checkpoint でも verdict-last を守る: 外部副作用（commit・Issue コメント）を完了してから最後に
  `kaji verdict publish` で `verdict_path` へ公開する。status は prompt の status 候補（`step.on` のキー）に含まれるものだけを使い、
  候補にない status を出力しない。checkpoint 手順の中で RETRY の意味づけをするのは skill 側で、共通 prompt は
  RETRY の意味づけをしない（RETRY の遷移先は step ごとに異なる）
- self-RETRY で次 attempt に引き継ぐ場合、cycle 上限（`max_iterations`）を迂回しない。上限回避のために
  status を偽らない。進捗のない checkpoint の繰り返しや、どの attempt でも収まらない処理は RETRY にせず
  人間判断（ABORT / 設計起因なら BACK）に回す
- 具体例: `.claude/skills/kaji-issue-implement/SKILL.md` Step 1.5

## GitHub Issue の活用

スキルは GitHub Issue を長期記憶として使う。

```bash
# 作業結果を Issue にコメント
kaji issue comment <issue_id> --body "..."

# Issue 本文を更新（状態の記録）
kaji issue edit <issue_id> --body "..."
```

**ルール**: レビュー系スキル（review-\*, verify-\*）は Issue にコメントで結果を記録する。実装系スキルは完了報告をコメントする。

### cross-skill 契約は CLI / harness 層に置く（ADR 008 決定 3）

あるスキルの出力を別のスキルが機械的に消費する契約（producer / consumer 契約）は、
**SKILL.md の散文ではなく CLI / harness 層（コード）に置く**。散文契約は producer と
consumer が別々に管理され、突き合わせる機構がないため silent に壊れる（不一致でも
エラーにならず、検出ゼロがそのまま「該当なし」として振る舞う）。

- 悪い例: consumer が「producer はコメントに `[x] Changes Requested / BACK` と書くはず」と
  regex で期待するが、producer テンプレートにその表現が存在せず検出が一度も機能しない
  （Issue #261 の根本原因）。
- 良い例: producer は `kaji issue comment --verdict-step/--verdict-status` を無条件付与し、
  CLI が決定的にマーカー行を埋め込む。consumer はそのマーカーのみを参照する。契約の
  正本は CLI コード（語彙検証つき）にあり、下流 repo のスキルカスタマイズでも壊れにくい。
  BREAKING の適用指針も「呼び出し 1 行の追加・差し替え」で説明が完結する。

詳細な運用は [`shared_skill_rules.md`](shared_skill_rules.md) § verdict マーカー契約 を参照。

## レビュースキルの書き方

確認する内容と、判定の基準を書く。`CRITICAL` で始まる文のように、批判的な姿勢を強調するだけの前置きは入れない。

設計・コードのレビューで何を `Must Fix` にするかの正本は、
[`.claude/skills/_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md) § 2 である。
この正本は、その § 1 に挙げた、設計・コードのレビュー・修正・確認の 6 つの skill だけに適用される。

## 手動・ハーネス両立スキルの書き方

ワークフロー対象スキルは、ハーネス駆動と手動スラッシュコマンドの**両方で動作**するよう設計する。

### 入力セクション

`## 引数` の代わりに `## 入力` セクションを使い、両方の入力ソースを記載する。

```markdown
## 入力

ワークフローでは、コンテキスト変数の `issue_id` と `issue_ref` を使う。手動実行では、`issue_id` は `$ARGUMENTS` の
第1引数、`issue_ref` は `#<issue_id>` とする。
```

**優先順位**: コンテキスト変数 > `$ARGUMENTS`。ハーネスが変数を注入している場合はそちらを使い、手動実行時は従来通り `$ARGUMENTS` から取得する。

**`$<数字>` 禁止**: Claude Code は skill を引数付きで手動起動すると、SKILL.md 本文中の `$0`、`$1` などを引数の値に置換する（code block 内も対象）。awk の `$1` / `$0` や shell の positional parameter を本文に書くと、手動実行時にコマンドが壊れる。`.claude/skills/**/*.md` には `$` の直後に数字が続く並びを書かず、`cut`、`grep -m 1`、`while IFS= read -r` などの同等の記述に置き換える。説明文でも同様。`tests/test_skill_placeholders.py` が混入を検出する。

### 手動専用スキル

`kaji-issue-create` のようにワークフロー開始前のフェーズを担うスキルは、ハーネス駆動の対象外。verdict 出力は追加するが、入力は既存の `$ARGUMENTS` を維持する。
`kaji-issue-start` は workflow の `start` step として exec_script で実行され（`KAJI_ISSUE_ID` を使う）、手動時は
`$ARGUMENTS` の `issue_id` を `kaji issue start` に渡す（Issue #569）。

### fix スキルのレビュー結果取得

`kaji-issue-fix-ready`、`kaji-issue-fix-design`、`kaji-issue-fix-code` は、ハーネス経由でも手動実行でも、入力にする判定を `kaji issue read-verdicts` で取得する。Issue コメントを自分で探さない。終了コードが 0 でなければ、skill は `ABORT` を返す。`previous_verdict` は補助情報で、workflow の step に `resume` があるときだけ渡される。

```bash
# kaji-issue-fix-ready
kaji issue read-verdicts [issue_id] --for fix-ready

# kaji-issue-fix-code
kaji issue read-verdicts [issue_id] --for fix-code

# kaji-issue-fix-design
kaji issue read-verdicts [issue_id] --for fix-design
```

どの判定が選ばれるかと、終了コードの意味は、[`shared_skill_rules.ja.md`](shared_skill_rules.ja.md) § verdict マーカー契約 を参照。

## 関連ドキュメント

- [ワークフロー定義マニュアル](workflow-authoring.md)
- [テスト規約](testing-convention.md)
- [Architecture](../ARCHITECTURE.md)

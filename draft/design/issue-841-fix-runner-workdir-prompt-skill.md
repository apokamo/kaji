# [設計] prompt が案内する skill の場所を、実行前の検査と同じ `project_root` に揃える

Issue: #841

## 概要

agent の工程の prompt が案内する skill files（`SKILL.md`、`_shared/principles.md`、`_shared/output-language.md`）の場所を、実行前の検査と同じ `<project_root>/<paths.skill_dir>` の絶対パスにする。
`workdir` にサブディレクトリや別の repo を指定した workflow が、検査を通ったのに最初の工程で止まることがなくなる。

## 背景・目的

### Observed Behavior（OB）

v0.33.0 で、`workdir` を `<repo>/web` にした workflow を実行すると、検査は通るが、最初の agent の工程が `ABORT` する（記録は Issue 本文「現象（OB）」）。

> 指定されたスキルの正本と必須の共通原則を読み込めないため、着手を中断しました。

`e30a8183` で、実際の repo を 2 つ作って確かめた。どちらの workflow も `kaji validate` は `✓`（終了コード 0）、`preflight_workflow()` の `errors` は空だった。

| `workdir` | 基準 | `hello/SKILL.md` | `_shared/principles.md` | `_shared/output-language.md` |
|---|---|:---:|:---:|:---:|
| `<repo>/web` | 工程の `workdir`（今の runner） | ない | ない | ない |
| `<repo>/web` | `project_root`（採用案） | ある | ある | ある |
| skill のない別の repo | 工程の `workdir`（今の runner） | ない | ない | ない |
| skill のない別の repo | `project_root`（採用案） | ある | ある | ある |

`output-language.md` は今、`.claude/skills/_shared/output-language.md` という相対パスで案内される。agent の cwd は `workdir` なので、上の表の「工程の `workdir`」の行と同じ結果になる。

### Expected Behavior（EB）

- prompt が案内する skill の場所は、実行前の検査で存在を確かめた場所と同じである
- `workdir` にサブディレクトリや別の repo を指定しても、検査を通った workflow では、案内した場所に `SKILL.md` がある

根拠は、Issue 本文「期待する動作（EB）」と、`docs/guides/git-worktree.md` § Which version of kaji and the skills runs の原則（agent が従う skill files は、step を起動した checkout の版）。

## 再現手順

1. 空の git repo に次を置く: `.claude/skills/hello/SKILL.md`、`.claude/skills/_shared/` の `principles.md` と `output-language.md`、空の `web/`、`skill_dir = ".claude/skills"` を持つ `.kaji/config.toml`
2. `workdir: <repo>/web` と、`skill: hello`・`agent: claude` の 1 工程を持つ workflow を `.kaji/wf/web.yaml` に置く（全文は Issue 本文「再現手順」）
3. `kaji validate .kaji/wf/web.yaml` を実行する。`✓`、終了コード 0
4. `(resolve_step_workdir(step, wf, root) / ".claude/skills").resolve()` を求める。このディレクトリは存在しない（OB）

agent を起動せずに確かめられる。

## 根本原因

検査と案内で、skill の場所の基準が違う。

| 処理 | 場所 | 基準 |
|---|---|---|
| 存在の検査と metadata の読み込み | `preflight.py` の `validate_exists(step.skill, project_root, skill_dir)` と `load_metadata(...)` | `project_root` |
| `skill_root` の案内 | `runner.py:675` の `settings.workdir / self.config.paths.skill_dir` | 工程の `workdir` |
| `output-language.md` の案内 | `runner.py:674` の `language_rules_path(...)`（相対パス） | agent の cwd |

- **なぜ誤ったか**: #728 の設計は、`skill_root` を `workdir` から作る理由を「skill の存在確認（`validate_skill_exists`）と agent の起動 cwd がどちらも `workdir` を基準にしており」と書いている。関数の引数名は `workdir` だが、実行前の検査が渡すのは `project_root` なので、この前提は成り立たない
- **なぜ検出できなかったか**: `test_step_workdir_takes_precedence` が、存在の検査を mock したうえで、skill のないディレクトリを案内する動作を正しいものとして固定していた
- **いつからか**: `skill_root` は `5a23cd17`（#728、v0.33.0 から）。`output-language.md` の相対パスは `c340e042`（#582、v0.28.0 から）
- **同じ原因のほかの箇所**: `kaji_harness/` で `paths.skill_dir` を使う箇所をすべて調べた。`preflight`・`validate`・`recover`・series loader・`install_validation`・`doctor` はどれも project root を基準にしており、`workdir` を基準にするのは上の表の 2 行だけである。Codex の `.agents/skills` の検査（`_codex_discovery_error`）は、Codex 自身が cwd から探す動作に合わせたもので、`workdir` を基準にするのが正しい

## インターフェース

CLI の引数・終了コード、workflow YAML、config は変えない。変わるのは、prompt の案内先と、内部の関数の引数である。

### 入力

| 対象 | 変更前 | 変更後 |
|---|---|---|
| `build_prompt()` の `skill_root` | `str \| None = None` | `str`（必須の keyword 引数） |
| `build_prompt()` の `language_rules_path` | `str = DEFAULT_LANGUAGE_RULES_PATH` | 廃止 |
| `prompt.py` の `language_rules_path()` と `DEFAULT_LANGUAGE_RULES_PATH` | ある | 廃止 |
| `validate_skill_exists()` / `load_skill_metadata()` の第 2 引数の名前 | `workdir` | `base_dir`（位置と型は同じ） |

本体の呼び出し元は `runner` の 1 か所で、常に `skill_root` を渡している。`validate_skill_exists()` と `load_skill_metadata()` は、本体でもテストでも位置引数で呼ばれている。したがって、互換の層は置かない。

### 出力

- `prompt.txt` の `## Skill source` 節: `<skill_root>` が `<project_root>/<skill_dir>` の絶対パスになる。文面は変えない
- `prompt.txt` の `## Output language` 節: 最後の行が、同じ場所の絶対パスになる

  ```diff
  - Follow `.claude/skills/_shared/output-language.md` for how to write and read headings
  + Follow `<skill_root>/_shared/output-language.md` for how to write and read headings
  ```

- `validate_skill_exists()` の `SecurityError` の文言: `Skill path escapes workdir: <path>` を `Skill path escapes <base_dir の絶対パス>: <path>` にする

動作が変わるのは次の 2 つで、どちらも Issue 本文「動作が変わる点」で決まっている。

- `workdir` が、自分の skill を持つ別の checkout の場合、案内先が `workdir` 側から `project_root` 側に変わる
- `workdir` を指定しない workflow でも、`output-language.md` の行が絶対パスになる

### 使用例

```python
prompt = build_prompt(
    step, issue, state, workflow, issue_context,
    skill_root=str((self.project_root / self.config.paths.skill_dir).resolve()),
)
```

## 制約・前提条件

- agent の起動 cwd は、これまでどおり工程の実効 `workdir` とする
- `workdir` を指定しない workflow の prompt は、`output-language.md` のパス以外を変えない（完了条件 4）。このため `## Skill source` の文面も変えない
- agent の CLI が自動で読み込む skill は、`workdir` 側のままになりうる。内容が違う場合は、prompt が絶対パスで示す側に従う。今の文面（`Follow the skill files ... under <skill_root>`、別の checkout の写しは手順として従わない）がこれを伝えているので、文の追加は要らない
- prompt の固定文は英語にする（`test_prompt_has_no_japanese_text`）

## 変更スコープ

| 対象 | 変更 |
|---|---|
| `kaji_harness/runner.py` | `skill_root` を `self.project_root` から作る。`language_rules_path` を渡さない |
| `kaji_harness/prompt.py` | `skill_root` を必須にし、`None` の分岐をなくす。`output-language.md` を `skill_root` から作る。`language_rules_path` の関数・引数・定数をなくす |
| `kaji_harness/skill.py` | 引数名 `base_dir`、docstring、`SecurityError` の文言 |
| テスト、docs、`CHANGELOG.md` | 後述 |

対象外:

- `_shared/` を持たない repo の扱い（Issue 本文「スコープ外」）
- `kaji validate --project-root` に、config のある root より下を渡したときの基準のずれ（方針の確認のコメント「残る点」）
- #728 の設計書の記述。当時の記録として残し、前提が誤っていたことはこの設計書に書く

## 方針

1. **基準を 1 つにする。** runner が `skill_root` を `self.project_root` から作る。検査に渡している `project_root` と同じ属性なので、実行時の基準が一致する。検査と共有する関数は作らない（Issue 本文「変更方針」1）
2. **skill files のパスをすべて `skill_root` から作る。** `principles.md` と同じ書き方で `output-language.md` も作る。別に渡す引数がなくなり、2 つの案内先が食い違う余地がなくなる
3. **`skill_root` を必須にする。** `None` を残すと、`output-language.md` の案内のために、相対パスの既定値か、行を省く分岐が要る。どちらも本体では使われない。必須にすると、この分岐と、今ある `## Skill source` 節を省く分岐の両方がなくなる。直すのはテストの呼び出しだけで、漏れは `TypeError` で必ず分かる
4. **名前と文言を基準に合わせる。** `validate_skill_exists()` は、`project_root` のほかに、Codex の検査から `workdir` や Git repo の root も受け取る。そこで引数名は中立な `base_dir` にする。エラー文は種類の名前ではなく実際のパスを示す。どの基準で呼ばれても正しく、利用者が見る場所も分かる

### 使い捨ての写しでの確認

`e30a8183` の写しに 1〜4 を当てて（使われなくなる `None` の分岐の削除と docstring の更新は除く）、「テスト戦略」の Medium の 4 つの場合を試した。

- 変更前は 4 件とも失敗し、変更後は 4 件とも成功した
- 本体の差分は 3 ファイルで、10 行の追加と 26 行の削除。`ruff check` と `mypy` は成功した
- `workdir` を指定しない場合の prompt の差分は、`output-language.md` の 1 行だけだった
- Small と Medium の全体を実行した。変更のために失敗したのは、「直すテスト」の表のファイルだけだった。ほかに `test_baseline*.py` の 12 件が失敗したが、これは写しの環境によるもので、変更前の写しでも失敗する（worktree では全 95 件が成功）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| skill の場所の基準 | `project_root / skill_dir` に揃える | Issue 本文「変更方針」1 と「理由」。方針の確認のコメントの結論 | `runner.py` で `self.project_root` から作る |
| `output-language.md` の案内 | 同じ場所から作った絶対パス | Issue 本文「変更方針」2 | `skill_root` から作り、専用の関数・引数・定数をなくす |
| 検査と共有する関数 | 作らない。食い違いは、実ファイルを使うテストで検出する | Issue 本文「変更方針」1。方針の確認の指摘 4 | Medium の回帰テストで、案内先と検査の戻り値を比べる |
| `workdir` 側に別の skill がある場合 | `project_root` 側を優先する | Issue 本文「動作が変わる点」。方針の確認の指摘 1 | 文面は変えず、Codex の工程のテスト 1 件で固定する |
| agent の起動 cwd | 変えない | Issue 本文「変更方針」 | 回帰テストで、起動に渡す `workdir` も確かめる |
| 引数名 | `base_dir` | 改名は Issue 本文「変更方針」1。名前は方針の確認の「設計への申し送り」の例 | `validate_skill_exists()` と `load_skill_metadata()` の両方に使う |
| `skill_root=None` の扱い | 必須の引数にして、なくす | AI の仮定。申し送りが設計に任せている。本体の呼び出し元は 1 か所で、常に渡している。戻すのは容易。`review-design` と `review-code` で確かめる | 呼び出しを直すテストは「直すテスト」のとおり |
| `SecurityError` の文言 | 基準のパスを示す文に変える | AI の仮定。申し送りが設計に任せている。docs にこの文言はなく、本体に文言で判定する箇所もない。戻すのは容易。`review-design` と `review-code` で確かめる | `test_codex_skill_discovery.py` の 3 か所を直す |

未決の one-way door はない。

## テスト戦略

### 変更タイプ

- 実行時の動作を変えるコード変更

### Small テスト

- `build_prompt()` は、渡した `skill_root` の下の `_shared/output-language.md` を案内する。`skill_dir` を変えた場合（`/repo/main/tools/skills`）も同じで、`principles.md` の既存のテストと同じ 2 つの値で確かめる
- 出力言語の既定値、節の順序、英語だけであることの既存の検証は残す

### Medium テスト

再現テスト（必須）。`tests/test_verdict_artifact_runner.py` の `TestRunnerSkillSource` に置き、実ファイルと実際の検査を使って runner を動かし、`prompt.txt` を読む。起動する CLI（`execute_cli`）だけを mock する。

| 場合 | agent | 変更前 |
|---|---|:---:|
| `workdir` の指定なし | claude | 失敗（`output-language.md` が相対パス） |
| project のサブディレクトリ | claude | 失敗 |
| skill のない別の git repo | claude | 失敗 |
| 自分の skill（`.claude/skills` と `.agents/skills`）を持つ別の git repo | codex | 失敗 |

各場合で、次を確かめる。

- 案内した場所の `<skill>/SKILL.md` が、検査の関数 `validate_skill_exists()` に `project_root` を渡したときの戻り値と同じで、実在する
- `principles.md` と `output-language.md` の案内が絶対パスで、ファイルが実在し、中身が project 側のものである（別の repo の同名ファイルと中身を変えておく）
- CLI に渡す `workdir` が、工程の実効 `workdir` のままである

`tests/conftest.py` の autouse の fixture が `runner.load_skill_metadata` を偽物に置き換えるので、このテストでは本物に戻す（`tests/test_issue_start_dispatch.py` と同じ方法）。`validate_skill_exists` は patch しない。

基準の外を指す symlink を拒むエラーは、`tests/test_codex_skill_discovery.py` の 3 件で、文言が基準のパスを示すことを確かめる。

### 直すテスト

| ファイル | 内容 |
|---|---|
| `tests/test_verdict_artifact_runner.py` | `test_step_workdir_takes_precedence` は誤った動作を固定しているので、上の回帰テストに置き換える。`test_default_workdir_is_the_project_root` も、回帰テストの「指定なし」に含まれるので統合する。`TestRunnerOutputLanguage` の相対パスの検証は絶対パスにする。クラスの docstring も直す |
| `tests/test_prompt_builder.py` | 相対パスの検証を直し、`test_language_rules_path_follows_skill_dir` と `test_none_omits_the_section` を消す。`build_prompt()` の呼び出しに `skill_root` を渡す |
| `tests/test_design_dir.py`、`tests/test_git_remote_propagation.py`、`tests/test_runner.py`、`tests/test_verdict_integration.py` | `build_prompt()` の呼び出しに `skill_root` を渡す |
| `tests/test_codex_skill_discovery.py` | エラー文の 3 か所 |

### Large テスト

新しくは足さない。変わるのは、CLI を起動する前に作る prompt の中のパスだけで、外部 API とのやり取りも、子プロセスの起動方法も変わらない。この不具合を検出する境界（config、実際の検査、runner、ファイルシステム）は、Medium が mock なしで通る。prompt の生成を含む `kaji run` の全体は、既存の `tests/test_verdict_e2e.py` の `TestKajiRunWorkflowExecution` が偽の agent CLI で実行しており、`make check` に含まれる。

### この変更だけの確認

- `workdir` を指定しない工程の prompt を、変更前と変更後のコードで同じ入力から作り、差分が `output-language.md` の 1 行だけであることを確かめる（完了条件 4）。変更前のコードと比べる確認なので、恒久テストにはしない。結果は実装の報告に残す
- docs の変更は `make verify-docs`

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|----------|----------|--------|
| docs/adr/ | なし | 新しい技術選択はない。ADR 003 の「スキルが `cwd=workdir` で実行される」は、変わらない起動 cwd の説明である |
| docs/ARCHITECTURE.md / .ja.md | あり | Layer 3 の説明が、skill は `cwd=workdir` の CLI が読み込む、とだけ書いている。検査と prompt の案内は project root が基準で、CLI の自動の読み込みは cwd が基準、と分けて書く |
| docs/reference/configuration.md / .ja.md | あり | `[output] language` の説明が `output-language.md` を相対の形で示している。project root の下の絶対パスで案内すると書く |
| docs/dev/skill-authoring.md / .ja.md | あり | 「File layout」に `skill_dir` の基準（project root。`workdir` ではない）を書く。`## Skill source` の段落に、`workdir` を指定しても同じ場所を示すことと、`output-language.md` も同じ場所で示すことを書く |
| docs/guides/git-worktree.md / .ja.md | 確認のみ | 「step を起動した checkout」という説明が、変更後の動作と合う |
| docs/cli-guides/ | なし | CLI の仕様は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | `[Unreleased]` に `### Fixed` を作り、直した内容と「動作が変わる点」を書く |

新しい恒久文書は要らない。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|--------|----------|-----------------------|
| Issue #841 本文 | https://github.com/apokamo/kaji/issues/841 | 「skill の場所を `project_root / skill_dir` の 1 か所に決め、実行前の検査と prompt の案内の基準を揃える」 |
| 方針の確認の結果 | 同 Issue のコメント（2027-01-02T16:07:58Z） | 指摘 5 件の対応と「設計への申し送り」。`base_dir` のような中立な名前、エラー文と `skill_root=None` を設計で決めること |
| 実行前の検査 | `kaji_harness/preflight.py` の `preflight_workflow` | `validate_exists(step.skill, project_root, skill_dir)` |
| prompt の案内 | `kaji_harness/runner.py` の `_dispatch`（674〜675 行） | `skill_root=str((settings.workdir / self.config.paths.skill_dir).resolve())` |
| prompt の本文 | `kaji_harness/prompt.py` の `build_prompt` | `skill_root` が `None` のとき節を出さない。`language_rules_path` の既定値は相対パス |
| skill の存在確認 | `kaji_harness/skill.py` の `validate_skill_exists` | 引数名は `workdir`、docstring は「プロジェクトルートディレクトリ」 |
| #728 の設計書 | `draft/design/issue-728-fix-worktree-main-worktree-kaji-final-ch.md` § 方針 1 | 「skill の存在確認（`validate_skill_exists`）と agent の起動 cwd がどちらも `workdir` を基準にしており」。この前提が誤り |
| 版の原則 | `docs/guides/git-worktree.md` § Which version of kaji and the skills runs | skill files の版は「The checkout that started the step」 |
| Codex の skill の探索 | `docs/dev/skill-authoring.md` § Skill resolution for codex steps | 「Codex resolves `$<skill>` from `.agents/skills/<skill>/SKILL.md` at each level from the startup cwd up to the Git repo root」 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義、変更タイプごとの要求、省略の理由 |

# [設計] worktree での作業に使う kaji・手順の版を決め、agent と make check に反映する

Issue: #728

## 概要

作業を進める `kaji` と手順は step を起動した checkout（main）の版、検査の対象は worktree の版、という原則を、harness が各 step に渡す prompt と `make check` に反映する。原則と理由は docs に書く。

## 背景・目的

### Observed Behavior（OB）

worktree の `.venv` は main の環境への symlink で、editable install の参照先は main である。このため `kaji` は、どこで実行しても main のコードで動く。

**OB 1: agent が worktree 側の手順を実行して止まる。** #721 の `final-check` が 2 回続けて `ABORT` になった（run `261225051744`、`261225071215`）。

```text
$ kaji issue tmp-dir 721        # worktree で実行、exit 1
unknown command "tmp-dir" for "gh issue"
```

同じ `KAJI_TMP_DIR` での組み合わせの結果は次のとおり（[triage の記録](https://github.com/apokamo/kaji/issues/721#issuecomment-8047814545)）。

| `skill-tmp-resolve.md` の版 | 動くコード | 結果 |
|---|---|---|
| main | main | exit 0 |
| worktree | main | exit 1（今回の停止） |
| worktree | worktree（`PYTHONPATH` で指定） | exit 0 |

**OB 2: `make validate-workflows` が main のコードで動く。** `fix/728` の worktree（`55f8abf1`）で、読み込まれた `workflow.py` を確かめた。

| 起動方法 | 読み込まれたコード |
|---|---|
| `kaji validate`（現在の recipe） | `/home/aki/dev/kaji/main/kaji_harness/workflow.py` |
| `python -m kaji_harness.cli_main validate` | `/home/aki/dev/kaji/kaji-fix-728/kaji_harness/workflow.py` |

**OB 3: `pytest` の一部のテストも、子プロセスで main のコードを動かす。** Issue には「`pytest` は worktree のコードで動くので、この問題はない」とあるが、設計時の測定では例外があった。テスト本体は worktree のコードで動く。しかし次の 9 テストは、子プロセスとして起動した `kaji` が main のコードを読み込んだ（全 7504 件の実行で、起動は計 10 回）。

| ファイル | テスト数 | 起動方法 |
|---|---|---|
| `tests/test_series_cli_large_local.py` | 4 | PATH の `kaji`（`_kaji` helper を使わないテスト） |
| `tests/test_verdict_e2e.py` | 3 | `python -m kaji_harness.cli_main`。cwd は検査対象の checkout の外 |
| `tests/test_cli_main.py` | 1（`test_kaji_entrypoint_help`） | PATH の `kaji` |
| `tests/test_antigravity_large_local.py` | 1 | `python -m kaji_harness.cli_main`。cwd は `tmp_path` |

測定方法: 終了時に `kaji_harness.__file__` を記録する `sitecustomize.py` を `PYTHONPATH` に置き、main を読んだプロセスだけをログに残した。環境変数を引き継がない子プロセスは、この方法では数えられない。

### Expected Behavior（EB）

- agent は、step を起動した checkout の skill と `_shared/` に従う。worktree 側の写しは、レビューと確認の対象である成果物として読む。根拠: Issue 本文の EB。main の手順と main の `kaji` の組み合わせは、上の表のとおり成功する。
- worktree で実行した `make check` は、すべての検査を worktree のコードに対して行う。根拠: Issue 本文の EB と、`AGENTS.md` § Development procedures（`make check` は commit 前の gate）。

作業を進める側を main の版にする理由は、worktree の版にすると、レビュー前のコードが自分自身の承認の確認や merge を行うことになるため（Issue 本文「目的」）。

## 再現手順

前提: `.venv` が main の環境への symlink である worktree（`kaji issue start` が作る形）。

1. 操作 A: main にないコマンド（例: `kaji issue tmp-dir <issue>`）を呼ぶ手順を、worktree で実行する。`unknown command` で失敗する。
2. 操作 B: worktree の `kaji_harness/workflow.py` の末尾に `raise RuntimeError("SENTINEL-728")` を足し、`make validate-workflows` を実行する。成功のままになる。

操作 B は、リポジトリの使い捨ての写しで実測した。

| recipe | 写しの状態 | make の終了コード |
|---|---|---|
| 現在（`kaji validate`） | sentinel あり | 0（OB） |
| 採用案（方針 2。`PYTHONPATH` の先頭に checkout の root を足す） | sentinel あり | 2（`RuntimeError: SENTINEL-728`） |
| 採用案 | 変更なし | 0 |

どの行も、`PYTHONSAFEPATH` が未設定の場合と `1` の場合、親の `PYTHONPATH` が未設定の場合と main を指す場合の計 4 条件で同じ結果になった。

## 根本原因

1. **手順の版が決まっていない。** harness は `worktree_dir` を prompt に入れるが、skill と `_shared/` をどちらの checkout から読むかは書いていない。skill は `_shared/...` や `.claude/skills/...` を相対パスで参照するので、agent が cwd を worktree に移すと worktree 側の写しに当たる。#721 の再実行でも、`_shared/` をまとめて読んだ出力が切られ、cwd を worktree にして読み直したときに worktree 側を使った（[経緯](https://github.com/apokamo/kaji/issues/721#issuecomment-8047915527)）。
   - いつから: `worktree_dir` を prompt に入れた `cc0ee86c`（2026-05-06）から、版の指定はない。以前は両方の手順が main の `kaji` で動いたので、表に出なかった。
2. **`kaji` の console script が cwd のコードを使わない。** script の `sys.path[0]` は `.venv/bin` なので、editable install の finder が main のコードを返す。`PYTHONPATH` の項目は editable install の finder より先に探されるので、ここに checkout の root を入れると、その checkout のコードが先に見つかる。
   - いつから: `validate-workflows` が `kaji validate` を呼ぶようになった `6152e701`（2026-07-17、#338）から。`.venv` の共有は `3d86b67d`（2026-01-09）からある。
3. **同じ原因のほかの箇所。** `make check` の検査を 1 つずつ確かめた。

| 検査 | 動くコード | 対応 |
|---|---|---|
| `ruff check` / `ruff format --check` | cwd のファイルを読む（`kaji_harness` を import しない） | 不要 |
| `mypy kaji_harness/` | 相対パスで渡した cwd のコード。`mypy -v` の出力に main の `kaji_harness` は 0 件 | 不要 |
| `validate-workflows` | main | 直す |
| `pytest` のテスト本体 | worktree（`tests/__init__.py` があるので、pytest が repo root を `sys.path` の先頭に入れる） | 不要 |
| `pytest` の子プロセス（OB 3 の 9 テスト） | main | 直す |

## インターフェース

CLI の引数・出力・終了コード、workflow YAML、config は変えない。変わるのは次の 2 つ。

### 入力

`build_prompt()` に keyword 引数 `skill_root: str | None = None` を足す。値は、step を起動した checkout の skill directory の絶対パス。runner は agent step で常に渡す。`None`（直接の呼び出し）では節を出さない。`attempt_deadline` と同じ扱いである。

### 出力

`prompt.txt` の `## Context variables` の直後に、次の節が入る。

```text
## Skill source
- Follow the skill files (`SKILL.md` and `_shared/`) under `<skill_root>`, the checkout that started this step. Read them by this absolute path, even after you move to `worktree_dir`
- A copy of these files in another checkout, such as `worktree_dir`, is a deliverable: read it to review, check, or edit it, but do not follow it as the procedure of this step. It may call commands that the running `kaji` does not have yet
- This rule covers only the skill files. Read the repository's own procedures (`AGENTS.md` and the documents it links) and run the quality gate where the skill tells you to
```

文面は実装で整えてよい。次の 4 点は残す。

- 従う写しを絶対パスで示す
- cwd を移しても変わらない
- ほかの checkout の写しは成果物で、手順としては実行しない
- `AGENTS.md` と品質ゲートの場所は、従来どおり skill の指示に従う

### 使用例

```python
prompt = build_prompt(
    step, issue, state, workflow, issue_context,
    skill_root=str((settings.workdir / config.paths.skill_dir).resolve()),
)
```

```bash
# worktree で実行すると、worktree の kaji_harness で検証する
cd ../kaji-fix-728 && source .venv/bin/activate && make validate-workflows
```

## 制約・前提条件

- `.venv` は worktree ごとに分けない（保守者の決定）。共有環境の editable install の参照先も変えない。
- prompt の固定文は英語にする（`tests/test_prompt_builder.py` の `test_prompt_has_no_japanese_text`）。kaji を導入したほかのリポジトリでも使われるので、`main` などの固有名は入れない。
- `worktree_dir` と起動した checkout が同じ場合も矛盾しない文面にする（「another checkout」に限る）。
- `make validate-workflows` と `make check` の YAML の検証は、`PYTHONSAFEPATH` や親の `PYTHONPATH` の値に関係なく、Makefile を実行した checkout のコードで動かす。黙って main のコードに切り替わる条件を残さない。
- `git ls-files -- '.kaji/wf'` は cwd が基準なので、`make` を checkout の root で実行する前提は今と同じである。
- #721 の branch は `docs/guides/git-worktree.md` の 160〜180 行付近、`docs/dev/skill-authoring.md` の `KAJI_TMP_DIR` の節、`CHANGELOG.md` の `### Added` / `### Changed` を変えている。同じ行は変えない。`prompt.py`・`Makefile`・今回変えるテストは、#721 の変更ファイルに含まれない。

## 変更スコープ

| 対象 | 変更 |
|---|---|
| `kaji_harness/prompt.py` | `skill_root` 引数と `## Skill source` 節 |
| `kaji_harness/runner.py` | `build_prompt()` に `skill_root` を渡す |
| `Makefile` | `validate-workflows` の呼び出し 1 行 |
| OB 3 の 4 テストファイル、`tests/conftest.py` | 子プロセスに、テスト対象の checkout を指す環境を渡す |
| 回帰テスト、docs、CHANGELOG | 後述 |

対象外: 各 `SKILL.md` と `_shared/` の変更、`.venv` の分離、既に `PYTHONPATH` を渡しているテストの整理。`kaji watch` が起動する triage は workflow の step ではなく、完了条件の対象に入らないので含めない。

## 方針

### 1. 手順の版を prompt で伝える

prompt は、どの agent・どの起動方式（headless / interactive terminal）でも、step の開始時に渡される。生成する場所は `runner._dispatch` の 1 か所だけである。Issue の第一候補をそのまま採る。

`skill_root` は `project_root` ではなく、step の実効 `workdir` から作る。skill の存在確認（`validate_skill_exists`）と agent の起動 cwd がどちらも `workdir` を基準にしており、agent が実際に読み込む skill と一致するため。

採らなかった案:

- 各 `SKILL.md` に書く: 30 個以上に同じ文が増え、書き漏れが起きる（Issue 本文）。
- `AGENTS.md` に書く: kaji を導入したほかのリポジトリに届かない。絶対パスも示せない。
- Issue コメントで伝える: #721 で、出力が切られて届かなかった。

### 2. `validate-workflows` を実行した checkout のコードで動かす

recipe の中の `kaji validate` にだけ、checkout の root を先頭に足した `PYTHONPATH` を渡す。

```make
PYTHONPATH=".$${PYTHONPATH:+:$$PYTHONPATH}" kaji validate $$files
```

recipe は checkout の root で動くので、root は `.` で指定する。絶対パス（`$(CURDIR)`）は使わない。パスに `$` があるとシェルが展開し、`:` があると `PYTHONPATH` の区切りになって、main のコードに戻るためである（review-code の Finding 1）。

`PYTHONSAFEPATH` が止めるのは、cwd や script の directory の自動追加だけで、明示した `PYTHONPATH` は止めない。このため、設定の有無で結果が変わらない。`make check` は `validate-workflows` を呼ぶので、同じ動きになる。環境を変えるのはこの 1 コマンドだけで、`pytest` や作業用の `kaji` には影響しない。

main checkout で、同じ引数に対する `kaji validate` の結果を、`PYTHONPATH` に main の root を渡した場合と渡さない場合で比べた。正常な YAML 一式（exit 0）、不正な YAML（exit 1）、存在しないファイル（exit 1）のすべてで、stdout・stderr・終了コードが一致した。tracked な YAML が 0 件のときに `exit 1` とする部分は変えない。

採らなかった案:

- `python -m kaji_harness.cli_main validate`: cwd の自動追加に頼るので、`PYTHONSAFEPATH=1` の環境では main のコードに戻る。実測で、sentinel があっても make の終了コードは 0 だった。
- `PYTHONPATH` を `make check` 全体、または `tests/conftest.py` で全テストに設定する: 実測で 4 テストが新たに失敗した。`test_kaji_update_large_local.py`、`test_repo_init_large_local.py`、`test_onboard_large_local.py`、`test_doctor_large_local.py` の各 1 件である。どれも隔離した環境に入れた配布物を検査するテストで、配布物の代わりに worktree のコードを読んでしまう。Issue にある回避策 `PYTHONPATH=$PWD make check` も、同じ理由で今は使えない。
- `self_command.py` の起動方法を使う: これは「動いている `kaji` と同じ版」を起動するためのもので、目的が逆である。

### 3. main のコードを読む 9 テストを直す

repo root を `PYTHONPATH` の先頭に足した環境を返す helper を `tests/conftest.py` に 1 つ置き、該当する子プロセスの起動に渡す。十数個の既存テストが使っている方法と同じである。子プロセスの cwd は checkout の外にもなるので、`.` ではなく絶対パスを使う。root が `PYTHONPATH` の区切り文字を含む場合は指定できないので、main のコードで成功させず、例外にする。`test_kaji_entrypoint_help` は console script の起動を確かめるテストなので、`kaji` の呼び出しは残し、環境だけを渡す。配布物を検査するテストには渡さない。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 版の使い分け | 作業を進める側は main、検査の対象は worktree。#721 より先に実施する | Issue 本文「重要判断」（保守者の承認、2026-12-25） | 「main」を「step を起動した checkout（実効 `workdir`）」として実装する |
| worktree ごとの `.venv` | 分けない | Issue 本文「重要判断」（保守者の承認、2026-12-25） | `Makefile` とテストの起動方法だけを変える |
| agent に伝える場所 | harness が各 step に渡す prompt の 1 か所 | AI の仮定。Issue が設計に委ねている。根拠は方針 1。review-design で確かめる | `## Skill source` 節と `skill_root` 引数 |
| 規則の範囲 | skill files だけ。`AGENTS.md` と品質ゲートは従来どおり | AI の仮定。根拠は、`_shared/project-procedures.md` が `[worktree_dir]/AGENTS.md` を入口と定めていること。review-design で確かめる | 節の 3 項目め |
| `pytest` の子プロセスも直す | 該当する 9 テストをこの Issue で直す | 目標は Issue 本文の EB「すべての検査を worktree のコードに対して行う」。この Issue に含めることは AI の仮定で、`pytest` に問題はないという Issue の記載が OB 3 と食い違うため。後から分離できる。review-design で確かめる | `tests/conftest.py` の helper と 4 ファイルの修正 |

未決の one-way door はない。どの変更も通常の revert で戻せ、公開 CLI と保存データの契約は変わらない。

## テスト戦略

### 変更タイプ

実行時コードの変更（`prompt.py`、`runner.py`）と、品質ゲートの変更（`Makefile`、テスト）。

### Small テスト

- `skill_root` を渡すと節が入り、絶対パス、`worktree_dir` へ移っても従う写しが変わらないこと、ほかの checkout の写しは成果物であること、`AGENTS.md` と品質ゲートは対象外であることが読み取れる
- 節は `## Output requirements` より前にあり、agent の種類によらず同じ内容である
- `skill_root` が `None` なら節が出ない
- 節を含む prompt に日本語が入らない（既存の検査の対象にする）

### Medium テスト

- runner が書き出す `prompt.txt` に、step の実効 `workdir` と `paths.skill_dir` から作った絶対パスが入る。`workdir` を指定しない場合と、step で指定した場合の両方を見る。runner が引数を渡し忘れると失敗する

### Large テスト（`large_local`。subprocess あり、外部通信なし）

- **操作 B の再現テスト**: tracked な必要ファイルを `tmp_path` に写して `git init` し、写しの `kaji_harness/workflow.py` に sentinel の例外を足して `make validate-workflows` を実行する。終了コードが 0 以外で、stderr に sentinel が出る。`PYTHONSAFEPATH` が未設定の場合と `1` の場合の両方で確かめる。親の `PYTHONPATH` に別の checkout がある場合も、実行した checkout が優先されることを確かめる。修正前は、editable install 先のコードが動いて成功するので Red になる。写しのパスが `$` や `:` を含む場合も確かめる
- 写しに入れる workflow YAML は、元の checkout で追跡しているものに限る。未追跡の下書きは入らない
- helper は、root が `PYTHONPATH` の区切り文字を含むとき例外を出す
- 変更していない写しでは、`PYTHONSAFEPATH` の両方の条件で成功する
- 不正な workflow YAML を足した写しでは失敗し、対象のファイル名が出る。tracked な YAML がない写しでは、従来のメッセージで失敗する
- 親の `make check` や agent の環境に左右されないよう、`MAKEFLAGS`・`MAKELEVEL`・`PYTHONPATH`・`PYTHONSAFEPATH` をいったん除き、上の条件ごとに明示して設定する
- OB 3 の 9 テスト: helper の環境で cwd を `tmp_path` にした子プロセスが、テスト対象の checkout の `kaji_harness` を読み込む

`large_forge` は不要。GitHub API との通信に変更がない。

### 恒久テストにしない確認

- `make check` 全体で main のコードを読む子プロセスが 0 件になること。OB 3 と同じ `sitecustomize.py` の方法で、実装時に 1 回確かめて結果を Issue に残す。共有 `.venv` の worktree でしか意味を持たないので、恒久テストにはしない
- main checkout での `make validate-workflows` の結果が変わらないこと。方針 2 の比較を、実装後にもう一度行う
- docs は `make verify-docs` で確かめる

agent が指示どおりに動くかは、決定的なテストでは確かめられない。Issue のとおり、#721 を `final-check` から再開したときに #721 で確かめる。この Issue の完了条件は「開始時に必ず読む場所で伝わる」ことで、上の Small と Medium で判定できる。

### 長時間 acceptance の配置

該当なし。入れ子の workflow や外部 agent を使う確認はない。最も長い確認は `make check` で、`pytest` 全体は実測 198 秒だった（7504 passed, 7 skipped）。`make check` を実行する step の timeout は 2400 秒以上（`implement` は 6000 秒）で、その 25%（600 秒）に収まる。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `docs/guides/git-worktree.md` / `.ja.md` | あり | 原則・理由と、`kaji`・`make check` の各検査・`pytest`・手順がどちらの版で動くかの表を、「Sharing .venv」の注意書きの後に新しい小節として足す。worktree のコードで `kaji validate` を手で動かす方法（`make validate-workflows` と同じ `PYTHONPATH` の指定）も書く。160〜180 行付近は変えない |
| `docs/dev/skill-authoring.md` / `.ja.md` | あり | prompt に `## Skill source` 節が入ることを、「Context variables injected by the harness」の節に足し、上の小節へリンクする |
| `docs/dev/testing-convention.md` / `.ja.md` | あり | `kaji` を子プロセスで起動するテストは helper の環境を渡すこと、配布物を検査するテストは例外であることを足す |
| `CHANGELOG.md` | あり | `### Fixed` に 1 項目。#721 が変える `### Added` / `### Changed` は変えない |
| `docs/ARCHITECTURE.md` | なし | 構成・依存・データの流れは変わらない |
| `docs/adr/` | なし | 新しい技術の選定はない。原則は運用ガイドに書く |
| `docs/cli-guides/`、`docs/reference/` | なし | CLI・config の仕様は変わらない |
| `AGENTS.md` | なし | コマンド名は変わらない。worktree の項目は既に `git-worktree.md` を指している |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #728 | https://github.com/apokamo/kaji/issues/728 | 原則、EB、完了条件、保守者の承認 |
| #721 の停止の調査 | https://github.com/apokamo/kaji/issues/721#issuecomment-8047814545 | 「worktree 側の新しい手順を main 側の `kaji` で実行したため止まりました」。組み合わせごとの終了コード |
| #721 の再実行の結果 | https://github.com/apokamo/kaji/issues/721#issuecomment-8047915527 | コメントの注意は出力が切られて届かず、cwd を worktree にして読み直したときに worktree 側の手順を使った |
| #612 の記録 | https://github.com/apokamo/kaji/issues/612#issuecomment-7460328423 | 「`PYTHONPATH=$PWD` を付けないと `make check` の `validate-workflows` が main 側のコード（tier 未対応）で動いて失敗する」 |
| Python: `-m` オプション | https://docs.python.org/3/using/cmdline.html#cmdoption-m | `-m` では、現在の directory が `sys.path` の先頭に加わる。OB 2 の比較と、採らなかった案の根拠 |
| Python: `PYTHONSAFEPATH` | https://docs.python.org/3/using/cmdline.html#envvar-PYTHONSAFEPATH | 空でない値を設定すると、安全でない可能性のあるパスを `sys.path` の先頭に加えない。`-m` だけの案を採らない根拠 |
| Python: `PYTHONPATH` | https://docs.python.org/3/using/cmdline.html#envvar-PYTHONPATH | module の検索パスに加える directory を指定する。採用案の仕組み |
| pytest: import modes | https://docs.pytest.org/en/stable/explanation/pythonpath.html | 既定の `prepend` は、テストの package の親 directory を `sys.path` の先頭に入れる |
| prompt の生成と呼び出し | `kaji_harness/prompt.py`（`build_prompt`）、`kaji_harness/runner.py`（`_dispatch`） | 呼び出しは 1 か所で、結果を両方の起動方式に渡す |
| 実効 workdir と skill の確認 | `kaji_harness/workflow.py`（`resolve_step_workdir`）、`kaji_harness/skill.py`（`validate_skill_exists`） | `step.workdir` > `workflow.workdir` > `project_root`。skill は `workdir / skill_dir` で確かめる |
| 手順の入口 | `.claude/skills/_shared/project-procedures.md` § Where to look | 「Entry document: `[worktree_dir]/AGENTS.md`」 |
| テスト規約 | `docs/dev/testing-convention.md`、`docs/reference/testing-size-guide.md` | subprocess で実際の CLI を動かすテストは Large。`large_local` を併用する |

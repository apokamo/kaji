# Deterministic Baseline Check

[English](baseline-check.md)（英語正本）

dev workflow の実装前 pytest baseline、既知 failure の停止基準、最終 regression 比較の正本。
判定ロジックの正本は `kaji_harness/baseline.py`、実行 entrypoint は
`kaji_harness.scripts.baseline_precheck` とする。

## workflow 上の位置

4 つの dev workflow は `review-design` または `verify-design` の PASS 後に agentless な
`baseline` step を実行し、PASS の場合だけ `implement` へ進む。

```text
review-design / verify-design --PASS--> baseline --PASS--> implement
                                      `--ABORT--> end
```

設計工程のない custom の `dev-small` では、`start` の後に `prepare` が利用先の worktree 準備手順（任意）を実行する。
コマンドが失敗した場合や作業ツリーに変更がある場合は、`prepare` が ABORT を返し、baseline を実行せずに終了する。

```text
start --PASS--> prepare --PASS--> baseline --PASS--> change
  |               |                 |
  +--ABORT--> end +--ABORT--> end   +--ABORT--> end
```

baseline step は計測対象の場合に全 pytest を一度実行し、判定結果を固定 path
`[worktree]/.kaji-artifacts/baseline/baseline.json` へ atomic write する。
「未実行」は artifact 不在、「実行済み clean」は `status: clean` であり、コメント有無では
判定しない。

## artifact schema

artifact は Pydantic v2 で読み書きの両方を検証する。`schema_version: 1`、Issue / branch、
`measured_commit`（省略しない commit ID）、UTC の `measured_at`、pytest exit code、summary、status、stop_reason、
failure 一覧を持つ。failure の regression 比較キーは
`(nodeid, kind, error_type)`。`kind` は call failure が `FAILED`、setup / teardown / collection
error が `ERROR` となる。

status は次の 5 値だけを取る。

| 条件 | status | verdict |
|------|--------|---------|
| exit 0、failure 0 | `clean` | PASS |
| exit 1、failure 1〜10 | `known_failures` | PASS |
| exit 1、failure 11 以上 | `blocked` (`mass_failures`) | ABORT |
| report 不整合・欠損、または exit 0/1 以外 | `invalid` | ABORT |
| 計測しない: pytest の設定の宣言が無い、または pytest を import できない（下記） | `not_applicable` | PASS |

exit code は fail-closed とし、2〜6、未知値、signal 由来の負値をすべて
`unexpected_exit_code:<code>` の `invalid` にする。

### `not_applicable`（計測しない repo、Issue #669）

baseline を計測するのは、repo が pytest の設定（`pyproject.toml` の `[tool.pytest.ini_options]`、
`pytest.ini`、`setup.cfg` の `[tool:pytest]`、`tox.ini` の `[pytest]`）を宣言し、計測に使う
interpreter（`[worktree]/.venv/bin/python`）が pytest と baseline plugin を import できる場合だけ。
それ以外では pytest を起動せず、`stop_reason` が `no_pytest_config` か `pytest_unavailable`、
`pytest_exit_code: null`、failure なし、既知失敗の許容が無いことを示す `note` を持つ
`not_applicable` の artifact を書く。verdict は PASS で、証跡コメントにも同じ note を残す。
`pytest_unavailable` には証拠が要る。interpreter が無いか、import probe が終了コード 3 **かつ** 実行ごとの nonce と
欠けた module（`pytest`・`kaji_harness`・plugin）を含む marker 行を出力した場合だけ。marker の無い exit 3
（import 中の `SystemExit(3)` など）を含むそれ以外の probe 結果は計測に進み、`invalid`（ABORT）で止まる。

`not_applicable` で失敗が成功扱いになることはない。baseline は既知失敗の許容を作るだけの仕組みで、
許容が無ければ後続の step は repo の `commit` 手順のゲートを素のまま全件通す。設定を宣言しているのに
テストを収集しない場合（exit 5）は従来どおり `invalid` → ABORT。読めない設定ファイルは宣言ありとして
扱い、計測して fail-closed にする。判定は repo の宣言と interpreter だけで決め、config key は無い。
kaji 本体は pytest を宣言し import できるので、常に計測する。

## pytest report の取得

JUnit XML や pytest text はパースしない。内部 plugin
`kaji_harness/pytest_baseline_plugin.py` が runtest / collection hook の
`ExceptionInfo` から raw nodeid、phase、例外型を収集し、JSON report を atomic write する。
entrypoint は worktree の `.venv/bin/python` を使い、shell を介さず pytest を起動する。

## implement 開始時

`kaji-issue-implement` は artifact を検証し、`measured_commit` が HEAD の ancestor であることを
確認する。`known_failures` の場合、設計書の変更 scope を次の評価関数へ渡す。
`--evaluate` / `--compare` の呼び出しでは `--worktree [worktree_dir]` を必ず渡す
（agent step には `KAJI_WORKTREE_DIR` が注入されない）。
これらの呼び出しは、インストール済みの `kaji` コマンドの Python interpreter（launcher の 1 行目にある
interpreter）で実行する。agent を起動しない baseline step が使った interpreter と同じである。kaji を隔離環境
（例: `uv tool install`）に入れている場合、shell の `python` は `kaji_harness` を import できない。interpreter を
解決できない、または `kaji_harness` を import できない場合、agent は呼び出しを省略せず ABORT を返す。

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
  --evaluate --scope kaji_harness/example.py --scope tests/test_example.py
```

dev-small では設計書を持たないため、scope の入力は次のとおりとする。

- `kaji-issue-small-change-execute`: 編集前に方針として確定した変更対象 path
- `kaji-issue-small-change-review`: `git diff --name-only [git_remote]/[default_branch]...HEAD` の実 diff の path

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
  --evaluate --scope kaji_harness/example.py --scope tests/test_example.py
```

failure nodeid の file path が scope と完全一致、または scope directory の配下なら
`stop: true`。`stop: false` でも間接依存など意味的に同一機能へ影響する場合は agent が停止する。
件数・path overlap は deterministic entrypoint、意味的関連性は agent の責務とする。

## コミット前と後段 review

これは kaji 本体の比較手順で、AGENTS.md の Development procedures の `commit` 区分から辿れ、
skill は `.claude/skills/_shared/project-procedures.md` 経由で見つける（Issue #669）。
artifact が `clean`（または `not_applicable`）の場合は通常どおり `make check` を使う。`known_failures` の場合は
非 pytest gate を全対象へ実行した上で、pytest を次の比較へ置換する。

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare
```

コミットを許可するのは、ruff / format / mypy が全 PASS し、`--compare` が
`verdict: ok`、`regressions: []` を返す場合だけ。`kaji-issue-implement` / `kaji-issue-review-code` /
`kaji-issue-fix-code` / `kaji-issue-verify-code` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-review`、dev-small の
`kaji-issue-small-change-execute` / `kaji-issue-small-change-review` は同じ artifact と比較関数を使い、
Issue コメントの検索、pytest text の再パース、手動 3 タプル比較を行わない。

## 再測定・resume

1 回測定した結果が、その branch の baseline になる。この step は最初に有効な artifact を探し、あれば
実装 commit や未 commit の変更の有無に関係なく、pytest を起動せずに reuse する（#761）。
有効な artifact とは、次のすべてを満たすものをいう。

- ファイルを読み込めて、schema の検証に通る
- `measured_commit` が HEAD の ancestor である
- status が `clean`、`known_failures`、`not_applicable` のどれかである

verdict は PASS で、evidence に `reused=true` が出る。artifact は書き換えない。

有効な artifact がなければ、次の順に判定する。

1. 基点 ref（`<git_remote>/<default_branch>`）が解決できない: `baseline_base_ref_unresolvable` で ABORT
   （初回扱いで計測に進まない）
2. 実装 commit がある: 測定しない
   - artifact が不在・不正、または `measured_commit` が HEAD の ancestor でない:
     `baseline_unrecoverable_post_implement` で ABORT
   - status が `blocked` か `invalid`: `reused=true` で ABORT
3. 未 commit の変更がある: `dirty_worktree` で ABORT
4. どれでもない: 測定して artifact を書く。`blocked` と `invalid` の baseline は、原因を直した後にここで測り直す

実装 commit とは、`<KAJI_GIT_REMOTE>/<KAJI_DEFAULT_BRANCH>..HEAD`（remote 側の default branch 基準。
既定 `origin/main`）にあり、設計書のディレクトリの外を変更する commit をいう。ローカルの default branch は
remote より古いことがあり、kaji の外で入った commit を実装 commit と誤判定するため使わない（#549）。

これにより、artifact は常に「実装 commit を含まない clean tree で測定された変更前 baseline」
となる。コメントは `status != clean` の人間向け証跡であり、consumer は読まない。

わざと測り直すときは、先に、branch に**実装 commit がない**ことと、`git status --porcelain` の出力が空である
ことの両方を確認する。そのうえで `.kaji-artifacts/baseline/baseline.json` を削除し、この step を再実行する。
どちらかを満たさなければ、ファイルを削除しない。測定できず、ABORT で止まるためである。実装を commit した後も
working tree は clean になるので、clean であることだけでは足りない。

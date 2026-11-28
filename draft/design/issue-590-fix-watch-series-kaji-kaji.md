# [設計] 監視と series が起動する子コマンドを、動いている kaji と同じ環境の kaji にする

Issue: #590

## 概要

`kaji watch retry`・`/run-watched`（`run_watched`）・series の runner は、子プロセスや新しい Herdr タブで kaji を起動するとき argv の先頭に裸の `kaji` を置いており、PATH 上で最初に見つかった別の kaji で動く。argv の先頭を `sys.executable` 基準の 1 つの解決関数に置き換え、いま動いている kaji と同じ Python 環境の kaji で子コマンドを起動する。

## 背景・目的

### Observed Behavior（OB）

v0.26.0（このリポジトリ `50e1f77`）で、次の 4 箇所が裸の `kaji` を argv の先頭に固定している（コードで確認済み）。

| 箇所 | 起動するもの | 起動の場所 |
|---|---|---|
| `kaji_harness/scripts/run_watched.py:696-697`（`_Executor.validate`） | `kaji validate-series <yaml>` / `kaji run-series <yaml> --dry-run` | 子プロセス（`_run_command` = `subprocess.run`） |
| `kaji_harness/scripts/run_watched.py:783`（`_Executor.launch`） | `kaji run-series <yaml>` | 新しい Herdr タブ `kaji-series-<id>` |
| `kaji_harness/series/runner.py:337`（`SeriesRunner._execute_member`） | `kaji run <workflow> <issue> [extra...] [--quiet]` | 子プロセス（`_default_member_launcher` = `subprocess.Popen`） |
| `kaji_harness/watch/service.py:323-335`（`retry_command`） | `kaji recover <yaml> <issue> --retry-failed-step --run-id <id>` | 新しい Herdr タブ `kaji-retry-<issue>` |

新しい Herdr タブは呼び出し元の PATH や venv を受け継がない（charcuterie#47 の実測。`command -v kaji` が `/home/aki/.local/bin/kaji` を返し、`VIRTUAL_ENV` / `KAJI_PROBE` は空）。そのため、タブで流すコマンドは project が固定した kaji ではなく PATH 上の別の kaji で動き、PATH に kaji が無ければ起動に失敗する。子プロセスの 2 箇所は呼び出し元の環境を継承するが、kaji を絶対パス（例: `.venv/bin/kaji`）で起動し PATH に venv が無い場合は同じく別の kaji になるか `FileNotFoundError` になる。

一方、同じ #543 で入った `kaji_harness/watch/service.py:64-66`（`loop_command`）は `sys.executable -m kaji_harness.watch` で起動しており、動いている kaji と同じ環境で動く。

### Expected Behavior（EB）

Issue 本文 § Expected Behavior のとおり（人間決定）。

- 4 箇所の子コマンドは、いま動いている kaji と同じ Python 環境の kaji で起動する。`sys.executable` を基準に解決する
- 新しい Herdr タブで流す 1 行のコマンドも、同じ解決結果を絶対パスで含み、PATH や venv の有効化に依存しない
- PATH に kaji が無い、または PATH の kaji が別の版でも、起動した kaji と同じ版で子コマンドが動く
- argv のうち kaji のサブコマンド（`validate-series` / `run-series` / `run` / `recover`）以降の要素と順番は変えない。変わるのは先頭の `kaji` 1 要素を置き換える部分だけ

### 再現手順

Issue 本文 § 再現手順（A: charcuterie#47 での Herdr タブ実測、B: このリポジトリでの `retry_command` / `loop_command` の出力比較）を正本とする。最小再現（B）:

1. このリポジトリの venv を有効にする（`source .venv/bin/activate`）
2. 次を実行する
   ```bash
   python -c "
   from pathlib import Path
   from kaji_harness.watch.service import retry_command, loop_command
   print(retry_command(Path('.kaji/wf/official/dev.yaml'), 590, '261128000000'))
   print(loop_command(Path('/repo')))
   "
   ```
3. 観測: 1 行目は `kaji recover ...`（裸の kaji）、2 行目は `/home/aki/dev/kaji/main/.venv/bin/python -m kaji_harness.watch ...`（絶対パス）で始まる

子プロセス側の再現: `kaji` を含まないディレクトリだけを PATH にして `run_watched` の `validate()` を既定の `_run_command` で呼ぶと、`subprocess.run(["kaji", ...])` が `FileNotFoundError` を出す（完了条件 2 の large_local テストがこの状態を修正前 Red として再現する）。

### 根本原因（Root Cause）

- **なぜ間違っているか**: 4 箇所は「kaji 自身を起動する」argv を、利用者がシェルで打つ表記（`kaji ...`）のまま組み立てている。シェルの表記は PATH 解決を前提にしているが、kaji が自分自身を子として起動する場面では「どの kaji か」は PATH ではなく現在のプロセスで決まるべきである。特に Herdr タブは環境を継承しないため、PATH 前提は必ず崩れる。kaji 自身を起動する argv の組み立てに共通の関数が無く、各所が個別に `"kaji"` を書いていたことが原因
- **いつから**: `run_watched.py` の 2 箇所は 896ac66（#543 で run_watched を導入）から、`retry_command` は d0fdf58（#545 で watch retry を導入）から、`series/runner.py:337` の現行行は b610326（#540）で、series の member 起動は導入時から裸の `kaji` を使っている。同じ #543 の fdff437 で入った `loop_command` だけが `sys.executable` 基準だった
- **同根の他箇所の調査**（`grep -rn '"kaji"' kaji_harness` と `f"kaji ` の文字列組み立てを確認）:

  | 箇所 | 内容 | 扱い | 理由 |
  |---|---|---|---|
  | `kaji_harness/scripts/review_poll_entry.py:146,178,199` | `subprocess.run(["kaji", "pr", ...])` | 範囲外 | Issue の範囲は 4 箇所と同じ組み立てを共有する箇所に限定されている。workflow runner 配下の exec step から呼ばれ、親の環境を継承する子プロセスである。後述の `exec: [kaji, ...]` と同じ前提で動いており、単独で直すと不整合になる |
  | `.kaji/wf/official/dev.yaml:186` 等の `exec: [kaji, pr, review-poll]` | workflow YAML の exec argv | 範囲外 | argv は workflow 作者の設定であり、kaji が書き換える契約ではない（公開データ契約の変更になる） |
  | `kaji_harness/recovery/handler.py:136-139`（`_build_resume_command`） | 人間に案内する `kaji run ... --from ...` の表示文字列 | 範囲外 | 実行されない案内文。利用者の環境の表記（例: `uv run kaji`）に依存し、Issue § 範囲外の「agent / 人が手で打つ表記」と同じ扱い |
  | `kaji_harness/watch/herdr.py:165` の triage タブの `claude` 起動 | kaji ではない | 範囲外 | Issue § 範囲外に明記 |
  | `kaji_harness/watch/service.py:64-66`（`loop_command`） | 既に `sys.executable` 基準 | 変更しない | 正しく動いている。解決関数への寄せ替えはリファクタ混在になるため行わない |

  review_poll_entry / exec step の PATH 依存は、Issue 完了後に必要なら別 Issue として扱う（本 Issue の完了条件には含めない）。

## インターフェース

### 入力

新しい内部関数（公開 CLI ではない）:

```python
# kaji_harness/self_command.py
KAJI_CLI_MODULE: Final = "kaji_harness.cli_main"

def kaji_argv(*args: str) -> list[str]:
    """いま動いている kaji と同じ Python 環境で kaji の CLI を起動する argv を返す。"""
```

- `args`: kaji のサブコマンドとそれ以降の引数（例: `"run", ".kaji/wf/official/dev.yaml", "101"`）

### 出力

- 戻り値: `[sys.executable, "-P", "-m", "kaji_harness.cli_main", *args]`
- `sys.executable` が空文字または `None`（Python が自身の実行体を特定できない環境）のときは `RuntimeError` を送出する。PATH 上の `kaji` へ黙ってフォールバックしない

### 変更前 / 変更後

| 箇所 | 変更前 | 変更後 |
|---|---|---|
| `run_watched._Executor.validate` | `["kaji", "validate-series", str(path)]` / `["kaji", "run-series", str(path), "--dry-run"]` | `kaji_argv("validate-series", str(path))` / `kaji_argv("run-series", str(path), "--dry-run")` |
| `run_watched._Executor.launch` | `shlex.join(["kaji", "run-series", yaml_path])` | `shlex.join(kaji_argv("run-series", yaml_path))` |
| `SeriesRunner._execute_member` | `["kaji", "run", workflow, issue_id, *extra]` | `kaji_argv("run", workflow, issue_id, *extra)`（`--quiet` の追加は従来どおり末尾） |
| `watch.service.retry_command` | `shlex.join(["kaji", "recover", ...])` | `shlex.join(kaji_argv("recover", ...))` |

後方互換性: 公開 CLI の引数・終了コード・サブコマンド以降の argv は不変。`kaji watch retry` の出力 JSON の `command` 値と、Herdr タブに流れる 1 行のコマンド文字列は先頭部分が変わる（`kaji` → `<python 絶対パス> -P -m kaji_harness.cli_main`）。この値を機械的に解釈する consumer は kaji 内に無い（`grep` で確認。run_watched の冪等性判定は `run-series` の部分一致のみ）。

### 使用例

```python
from kaji_harness.self_command import kaji_argv

argv = kaji_argv("run", ".kaji/wf/official/dev.yaml", "101", "--quiet")
# ['/home/u/proj/.venv/bin/python', '-P', '-m', 'kaji_harness.cli_main',
#  'run', '.kaji/wf/official/dev.yaml', '101', '--quiet']
command = shlex.join(kaji_argv("run-series", ".kaji/series/s1.yaml"))  # Herdr タブへ渡す 1 行
```

## 制約・前提条件

- `requires-python = ">=3.11"`（`pyproject.toml:6`）。`-P`（安全でない `sys.path` 先頭追加の抑止）は Python 3.11 で追加されたオプションであり利用できる
- `python -m kaji_harness.cli_main` は既存の CLI 入口（`kaji_harness/cli_main.py` の docstring と `if __name__ == "__main__": sys.exit(main())`）。`[project.scripts] kaji = "kaji_harness.cli_main:main"` と同じ `main` を呼ぶため、console script と挙動は同じ。`--version` は `prog="kaji"` 固定（`commands/parser.py:37,40`）のため出力も `kaji <version>` で一致する
- `run_watched.py:795` の冪等性判定 `foreground_has(commands, "run-series")` は前景 argv の部分一致で判定するため、置換後も 1 行コマンドに `run-series` が残り、既存の判定は壊れない
- Herdr タブへ渡す 1 行は従来どおり `shlex.join` で組み立てる。`sys.executable` に空白等が含まれても quote される
- 子プロセスの cwd・環境変数・stream の扱い（`_run_command` / `_default_member_launcher` / `herdr.run_in_pane`）は変更しない
- 範囲外（Issue § 範囲外）: skill の本文の `kaji ...` 表記、triage タブの `claude` 起動

## 方針

1. `kaji_harness/self_command.py` を新設し、`KAJI_CLI_MODULE` と `kaji_argv()` を置く。依存は `sys` のみの葉モジュールとし、`scripts/` / `series/` / `watch/` のどこから import しても循環しない
2. 4 箇所の argv の先頭を `kaji_argv(...)` に置き換える。サブコマンド以降の要素は 1 文字も変えない
3. `kaji_harness/__main__.py` は追加しない（既存の `kaji_harness.cli_main` が `python -m` の入口として機能するため）
4. 既存テストのうち裸の `kaji` を期待値にしている箇所を、`kaji_argv` の prefix とサブコマンド以降の tail に分けて検証する形へ更新する
5. `docs/cli-guides/watch.md` / `watch.ja.md` のタブで流すコマンドの記述と CHANGELOG を更新する

`-P` を付ける理由: `python -m` は cwd を `sys.path` の先頭に入れる。series の member や run_watched の子は対象 repo の root を cwd にするため、その repo に `kaji_harness/` ディレクトリがあると（kaji 自身の repo で dogfood する場合など）、動いている kaji ではなく cwd のソースを import してしまい、「同じ環境の kaji」という EB を満たせない。`-P` は cwd の追加だけを抑止し、venv の site-packages と editable install（`.pth`）はそのまま使えるため副作用が小さい。

設計時の確認（2026-11-28、このリポジトリの venv）: import すると `SystemExit("shadow")` を出す偽の `kaji_harness/__init__.py` を置いた一時ディレクトリを cwd にして実行したところ、`python -m kaji_harness.cli_main --version` は `shadow` を出して rc=1（cwd のソースを import した）、`python -P -m kaji_harness.cli_main --version` は `kaji <version>` を出して rc=0 だった。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 子コマンドの kaji の解決方法 | `sys.executable` 基準で kaji の CLI module を `-m` 起動する | Issue 本文 § Expected Behavior（人間決定）。上流（kaji 側）で直す方針は保守者決定（[charcuterie#47 コメント](https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233842647)） | 解決を `kaji_harness/self_command.py` の `kaji_argv()` 1 関数に集約 |
| 対象範囲 | 4 箇所のみ。review_poll_entry・exec step・案内文字列・skill 本文・triage の claude は変えない | Issue 本文 § 範囲 / § 範囲外（人間決定） | grep で同根箇所を列挙し、範囲外とする理由を根本原因節に記録 |
| サブコマンド以降の argv | 要素と順番を変えない | Issue 本文 § EB 最終項・完了条件 3（人間決定） | 先頭置換部分 = `sys.executable`・`-P`・`-m`・module 名 |
| CLI module と `__main__.py` の要否 | `-m kaji_harness.cli_main` を使い、`kaji_harness/__main__.py` は追加しない | Issue 本文 § 範囲は「入口が無ければ追加する」（条件付き）。AI の仮定: `cli_main.py` が既に `python -m` 入口（docstring と `__main__` ガード）を持つため条件不成立と判断。review-ready でも同 module 起動で validate-series 等の exit 0 を確認済み。検査先: review-design | 新規入口を作らず既存入口を再利用 |
| `-P` の付与 | 付ける | AI の仮定: cwd の `kaji_harness/` が動いている kaji を shadow するのを防ぎ EB「同じ環境の kaji」を保証するため。Python >=3.11 で利用可。完了条件 3 は先頭置換部分を比較対象外としており両立する。検査先: review-design（不要と判断されれば `-P` を外すだけで済む two-way door） | large_local テストで cwd に偽の `kaji_harness` を置いても実際の kaji が動くことを検証 |
| `sys.executable` 不明時の扱い | `RuntimeError` を送出し PATH の `kaji` へフォールバックしない | AI の仮定: フォールバックは本 Issue が直す誤動作（別の kaji で動く）を黙って再発させるため。発生は埋め込み Python 等の稀なケース。検査先: review-design / review-code | Small テストで検証 |
| 解決関数の配置・命名 | `kaji_harness/self_command.py` / `kaji_argv` | AI の仮定: 内部関数であり命名・配置は後段で安く直せる two-way door。検査先: review-code | 依存を `sys` のみに限定 |
| `loop_command` の扱い | 変更しない | AI の仮定: 既に正しく動いており、寄せ替えはリファクタ混在（bug 設計ガイド「リファクタ混在は避ける」）。検査先: review-design | — |

one-way door の未決は無い（公開 CLI 引数・終了コード・永続化形式を変えず、範囲と EB は Issue 本文で人間が確定済み）。

## テスト戦略

### 変更タイプ

- 実行時コード変更

### 実行時コード変更の場合

#### Small テスト

- `kaji_argv()`: 戻り値の先頭が `[sys.executable, "-P", "-m", "kaji_harness.cli_main"]` で、引数がその後ろに順番どおり続く。`"kaji"` という要素を argv[0] に含まない。`sys.executable` を空文字 / `None` に monkeypatch すると `RuntimeError`
- 4 箇所それぞれの argv / 1 行コマンド（完了条件 1・3。fake を注入して argv を捕捉する）:
  - `run_watched` validate: fake `run_command` が受けた 2 つの argv が `kaji_argv` の prefix を持ち、tail が修正前の `["validate-series", str(path)]` / `["run-series", str(path), "--dry-run"]` と一致
  - `run_watched` launch: fake Herdr に流れた 1 行を `shlex.split` し、prefix が `sys.executable` 絶対パス始まりで、tail が `["run-series", yaml_path]` と一致（既存 `tests/test_run_watched_execute.py:227` を更新）
  - series runner: fake `member_launcher` が受けた argv の tail が `["run", workflow, issue]`、`--quiet` 指定時は末尾に `--quiet`、resume 経路では `--from ... --recovery-root ... --recovery-parent ... --recovery-trigger series_resume` を含む修正前と同じ列（既存 `tests/test_series_runner.py:420,453` / `tests/test_series_resume.py:195,209` を更新）
  - `retry_command`: `shlex.split` した tail が修正前と一致し、tail を `create_parser().parse_args()` に渡すと `recover` の入力契約（`retry_failed_step` / `run_id` / workflow の解決）に届く（既存 `tests/test_watch_recovery_service.py:179,250` を更新）
- tail の比較は「prefix 4 要素を検査して切り落とし、残りを修正前の argv[1:] と同じリテラルと比較する」テスト helper で行う
- 修正前 Red: 上記は修正前の実装で `argv[0] == "kaji"` のため FAIL する

#### Medium テスト

- 本変更固有の Medium は置かない。理由: 変更はプロセス起動の argv の組み立てのみで、ファイル I/O・内部サービス結合のロジックは変わらない。実プロセス起動を伴う検証は subprocess を使うため、既存規約（`tests/test_series_cli_large_local.py` の前例）に合わせ Large（large_local）に置く。既存の Medium（run_watched / series runner の fake 結合テスト）は Small 項目の更新で引き続き通ることを `make check` で確認する

#### Large テスト（large_local: subprocess あり / ネットワーク無し）

新規 `tests/test_self_command_large_local.py`。fixture は `tests/test_series_cli_large_local.py` の最小 repo（github provider 設定・`exec: ["true"]` の workflow・member 1 件の series YAML）を踏襲する。PATH は空にせず、一時ディレクトリに `git`・`gh`（`shutil.which` で見つかったものだけ）への symlink を置き、そのディレクトリだけを `monkeypatch.setenv("PATH", ...)` で設定する。前提として `shutil.which("kaji", path=<dir>) is None` を assert する。GitHub API にアクセスする経路は使わない（完了条件 2）。

- validate: 既定の `run_watched._run_command` を `run_command` に注入した実行器で `validate(<fixture series YAML>)` を呼び、`validate-series` と `run-series --dry-run` の子がどちらも exit 0 で終わり、例外なく完了する。修正前は `FileNotFoundError` で FAIL する（再現テスト）
- member 起動: 既定の `series.runner._default_member_launcher` で `kaji_argv("run", "<存在しない workflow パス>", "1")` を起動し、`OSError` が出ず、子の exit code が `2`、stderr（`capfd` で捕捉）に `Workflow file not found:` が出る
- 同じ版: 同じ PATH で `kaji_argv("--version")` を実行した出力が、テストプロセス内で得た `kaji <importlib.metadata.version("kaji")>`（`commands/parser.py` の `--version` と同じ組み立て）と一致する
- `-P` の効果: cwd に import すると例外を出す偽の `kaji_harness/__init__.py` を置いた一時ディレクトリで `kaji_argv("--version")` を実行し、exit 0 かつ上と同じ版が出る

実装前 Red 証跡: Small と validate の large_local テストは修正前の実装で FAIL する。加えて、charcuterie#47 の change step の ABORT 報告（Herdr タブで `command -v kaji` が global tool に解決された実ログ）が OB の実世界証跡であり、恒久回帰テストはその EB（子コマンドが PATH に依存せず同じ環境の kaji で動く）を検証する。

### 長時間 acceptance の配置

該当なし。検証はローカルの pytest（Small と network 無しの large_local。子プロセスは `validate-series` / `run-series --dry-run` / 即失敗する `run` / `--version` のみで各数秒）で完結し、nested full workflow・外部 agent を含む dogfood・fresh 環境の繰り返し acceptance を含まない。`make check` を含めても implement step の timeout の 25% を大きく下回る。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定はない（既存の `loop_command` と同じ `sys.executable` 方式） |
| docs/ARCHITECTURE.md | なし | モジュール構成・責務の変更はない（葉モジュール 1 つの追加のみ） |
| docs/dev/ | なし | ワークフロー・開発手順は変わらない |
| docs/reference/ | なし | API 仕様・規約の変更はない |
| docs/cli-guides/watch.md / watch.ja.md | あり | `retry` 行がタブで流すコマンドを `kaji recover <workflow.yaml> ...` と記載している（watch.md:56、watch.ja.md:55）。動いている kaji と同じ Python 環境で起動する旨と実際の先頭部分を追記する。run-watched の説明（watch.md:255 付近）の `kaji run-series <yaml>` も同様に確認する |
| docs/cli-guides/（github-mode / failure-recovery / run-status） | なし（implement で確認） | `kaji run ...` / `kaji recover ...` はサブコマンドの説明・利用者が打つ表記であり、サブコマンド以降は不変。子の起動方法を述べる箇所があれば implement で合わせる |
| AGENTS.md / CLAUDE.md | なし | 規約変更はない |
| `.claude/skills/`（watch-triage / run-watched） | なし | Issue § 範囲外（agent が手で打つ表記） |
| CHANGELOG.md | あり | 完了条件 4。`[Unreleased]` の Fixed に記載 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #590 本文 | https://github.com/apokamo/kaji/issues/590 | OB の 4 箇所、EB（`sys.executable` 基準・サブコマンド以降不変）、範囲 / 範囲外、完了条件 1〜4 |
| charcuterie#47 change step の ABORT 報告 | https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233617221 | 新しい Herdr タブで `command -v kaji` が `/home/aki/.local/bin/kaji`、`probe=` / `venv=` が空。タブは呼び出し元の環境を継承しない実ログ |
| charcuterie#47 保守者の決定 | https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233842647 | kaji 側（上流）で直す方針 |
| Python docs: Command line `-m` / `-P` | https://docs.python.org/3/using/cmdline.html#cmdoption-m / https://docs.python.org/3/using/cmdline.html#cmdoption-P | `-m` は cwd を `sys.path` 先頭に追加する。`-P` は「Don't prepend a potentially unsafe path to sys.path」で、`python -m module` では cwd の追加を抑止する（3.11 で追加） |
| Python docs: `sys.executable` | https://docs.python.org/3/library/sys.html#sys.executable | 実行中の Python の実行体の絶対パス。特定できない場合は空文字列または `None` |
| `loop_command`（既存の正しい実装） | `kaji_harness/watch/service.py:64-66` | `shlex.join([sys.executable, "-m", "kaji_harness.watch", ...])` で同じ環境を使う前例 |
| CLI 入口 | `kaji_harness/cli_main.py`、`pyproject.toml:42-43` | `python -m kaji_harness.cli_main` を docstring で入口と明記し `__main__` ガードを持つ。console script `kaji` も同じ `main` |
| `--version` の組み立て | `kaji_harness/commands/parser.py:12-17,37-40` | `prog="kaji"`、`version("kaji")` による `kaji <version>` |
| 冪等性判定 | `kaji_harness/scripts/run_watched.py:794-795`、`kaji_harness/watch/herdr.py:168-170` | `foreground_has` は前景 argv への部分一致 |
| 既存 large_local の前例 | `tests/test_series_cli_large_local.py` | network 無しの最小 repo fixture で実 CLI の `validate-series` / `run-series --dry-run` を起動 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ判定、`large_local` マーカー |

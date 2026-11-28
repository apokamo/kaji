# [設計] 監視と series が起動する子コマンドを、動いている kaji と同じ環境の kaji にする

Issue: #590

## 概要

`kaji watch retry`・`/run-watched`（`run_watched`）・series の runner は、子プロセスや新しい Herdr タブで kaji を起動するとき argv の先頭に裸の `kaji` を置いており、PATH 上で最初に見つかった別の kaji で動く。argv の先頭を「`sys.executable` と、親が実際に読み込んだ `kaji_harness` の import root」から作る 1 つの解決関数に置き換え、親と同じ Python 環境・同じ kaji のソースで子コマンドを起動する。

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

一方、同じ #543 で入った `kaji_harness/watch/service.py:64-66`（`loop_command`）は `sys.executable -m kaji_harness.watch` で起動しており、PATH には依存しない。

### Expected Behavior（EB）

Issue 本文 § Expected Behavior のとおり（人間決定）。

- 4 箇所の子コマンドは、いま動いている kaji と同じ Python 環境の kaji で起動する。`sys.executable` を基準に解決する
- 新しい Herdr タブで流す 1 行のコマンドも、同じ解決結果を絶対パスで含み、PATH や venv の有効化に依存しない
- PATH に kaji が無い、または PATH の kaji が別の版でも、起動した kaji と同じ版で子コマンドが動く
- argv のうち kaji のサブコマンド（`validate-series` / `run-series` / `run` / `recover`）以降の要素と順番は変えない。変わるのは先頭の `kaji` 1 要素を置き換える部分だけ

「同じ kaji」は配布メタデータの版の一致だけでは足りない。同じ Python・同じ版でも、`sys.path` の解決次第で子が別の checkout の `kaji_harness` を読み込みうる（下記「同じ Python でも別の checkout を読み込む経路」）。本設計では「子が親と同じ import root から `kaji_harness` を読み込む」ことを EB の詳細化として扱う。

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

### 同じ Python でも別の checkout を読み込む経路

review-design（cycle 1）の指摘を受けて設計時に実測した（2026-11-28。worktree `kaji-fix-590` は `main` の `.venv` を symlink で共有し、その editable install は `main/kaji_harness` を指す）。

| 起動方法（同じ `main/.venv/bin/python`） | cwd | 読み込んだ `kaji_harness/__init__.py` |
|---|---|---|
| `python -m kaji_harness.cli_main`（`/run-watched` の案内どおりの親の起動） | `kaji-fix-590` | `kaji-fix-590/kaji_harness`（cwd が `sys.path` 先頭） |
| `python -P -m kaji_harness.cli_main`（初版設計の子） | 任意 | `main/kaji_harness`（editable install 先） |
| `python -m kaji_harness.cli_main` | import すると `SystemExit("shadow")` を出す偽の `kaji_harness/` を置いたディレクトリ | 偽の package（`shadow`、rc=1） |
| `python -P -c <bootstrap> <kaji-fix-590> ...`（本設計の子） | 偽の package を置いたディレクトリ、PATH は `git` の symlink だけ | `kaji-fix-590/kaji_harness`（`python -v` の `matches .../kaji-fix-590/kaji_harness/__init__.py` で確認）。`--version` は rc=0、存在しない workflow の `run` は `Error: Workflow file not found:` で rc=2 |

配布メタデータの版は、どの行も `kaji 0.22.0` で一致した。版の比較だけでは読み込み元の違いを検出できない。

### 根本原因（Root Cause）

- **なぜ間違っているか**: 4 箇所は「kaji 自身を起動する」argv を、利用者がシェルで打つ表記（`kaji ...`）のまま組み立てている。シェルの表記は PATH 解決を前提にしているが、kaji が自分自身を子として起動する場面では「どの kaji か」は PATH ではなく現在のプロセスで決まるべきである。特に Herdr タブは環境を継承しないため、PATH 前提は必ず崩れる。kaji 自身を起動する argv の組み立てに共通の関数が無く、各所が個別に `"kaji"` を書いていたことが原因
- **いつから**: `run_watched.py` の 2 箇所は 896ac66（#543 で run_watched を導入）から、`retry_command` は d0fdf58（#545 で watch retry を導入）から、`series/runner.py:337` の現行行は b610326（#540）で、series の member 起動は導入時から裸の `kaji` を使っている。同じ #543 の fdff437 で入った `loop_command` だけが `sys.executable` 基準だった
- **同根の他箇所の調査**（`grep -rn '"kaji"' kaji_harness`、`f"kaji ` の文字列組み立て、`sys.executable` を使う子起動を確認）:

  | 箇所 | 内容 | 扱い | 理由 |
  |---|---|---|---|
  | `kaji_harness/recovery/gates.py:190-217`（`build_child_argv`）。呼び出し元は `commands/recover.py:225` と `recovery/handler.py:676` | `recover` が再開 run を起動する argv。`[sys.executable, "-m", "kaji_harness.cli_main", "run", ...]` | 範囲外（follow-up 候補） | 既に `sys.executable` を基準にしており、Issue が直す PATH 依存は無い（OB の 4 箇所に含まれない）。一方で、上表の「別の checkout を読み込む経路」は残る。これを本設計の解決関数へ寄せると、`recover` の起動記録（`record_launched` → `build_child_argv` → `default_child_popen`）と自動復旧 handler の失敗処理にも、解決失敗の扱いを足すことになる。それは Issue の範囲（4 箇所と同じ組み立てを共有する箇所）の外の挙動変更になる。影響は kaji 自身の repo を複数の worktree で dogfood する場合に限られる（導入先の repo には `kaji_harness/` が無く、`-m` は site-packages を読む）。必要なら別 Issue で扱う |
  | `kaji_harness/watch/service.py:64-66`（`loop_command`） | `[sys.executable, "-m", "kaji_harness.watch", ...]` | 変更しない | Issue OB で正しい前例とされている。起動するのは kaji の CLI ではなく watch の module で、Issue の完了条件の対象でもない。読み込み元の残存リスクは `build_child_argv` と同じで、同じ follow-up で扱う |
  | `kaji_harness/scripts/review_poll_entry.py:146,178,199` | `subprocess.run(["kaji", "pr", ...])` | 範囲外 | workflow runner 配下の exec step から呼ばれ、親の環境を継承する子プロセスである。後述の `exec: [kaji, ...]` と同じ前提で動いており、単独で直すと不整合になる |
  | `.kaji/wf/official/dev.yaml:186` 等の `exec: [kaji, pr, review-poll]` | workflow YAML の exec argv | 範囲外 | argv は workflow 作者の設定であり、kaji が書き換える契約ではない（公開データ契約の変更になる） |
  | `kaji_harness/recovery/handler.py:136-139`（`_build_resume_command`） | 人間に案内する `kaji run ... --from ...` の表示文字列 | 範囲外 | 実行されない案内文。Issue § 範囲外の「agent / 人が手で打つ表記」と同じ扱い |
  | `kaji_harness/watch/herdr.py:165` の triage タブの `claude` 起動 | kaji ではない | 範囲外 | Issue § 範囲外に明記 |

## インターフェース

### 入力

新しい内部モジュール（公開 CLI ではない）:

```python
# kaji_harness/self_command.py
KAJI_CLI_BOOTSTRAP: Final = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); "
    "from kaji_harness.cli_main import main; sys.exit(main())"
)

class SelfCommandError(HarnessError):
    """いま動いている kaji を子として起動する argv を作れない。"""

def kaji_import_root() -> Path:
    """親が読み込んだ kaji_harness package の親ディレクトリ（sys.path の要素に相当）。"""

def kaji_command_prefix() -> list[str]:
    """子として kaji の CLI を起動する argv の先頭部分。解決できなければ SelfCommandError。"""

def kaji_argv(prefix: Sequence[str], *args: str) -> list[str]:
    """prefix にサブコマンド以降を足す（純粋関数。例外を出さない）。"""
```

- `kaji_argv` の `args`: kaji のサブコマンドとそれ以降の引数（例: `"run", ".kaji/wf/official/dev.yaml", "101"`）

### 出力

- `kaji_import_root()`: `Path(kaji_harness.__file__).resolve().parent.parent`
- `kaji_command_prefix()`: `[sys.executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, str(kaji_import_root())]`
  - 子では `sys.argv == ["-c", <import root>, <サブコマンド>, ...]` になる。bootstrap が import root を `sys.argv` から取り出して `sys.path` の先頭に入れ、`kaji_harness.cli_main.main()` を呼ぶ。`main()` は従来どおり `sys.argv[1:]`（= サブコマンド以降）を解析する
  - `-P` で cwd の `sys.path` への自動追加を止め、親が読んだ import root だけを先頭に置く。子は cwd・site-packages の editable install 先・PATH に関係なく、親と同じ `kaji_harness` を読み込む
- `sys.executable` が空文字または `None` のとき、`kaji_command_prefix()` は `SelfCommandError` を送出する（PATH にある `kaji` へは黙ってフォールバックしない）
- `kaji_argv(prefix, *args)`: `[*prefix, *args]`

### 解決のタイミングと失敗時の扱い（呼び出し元ごと）

`kaji_command_prefix()` は、各経路で状態・記録・外部への副作用を変える前に 1 回だけ呼ぶ。以降の argv の組み立ては純粋関数 `kaji_argv` で行い、記録の途中で例外にならないようにする。

| 経路 | 解決する場所 | 失敗時の扱い | 状態・記録への影響 | 終了コード |
|---|---|---|---|---|
| `kaji watch retry`（`watch/service.py::retry`） | workflow の解決（`resolve_workflow_name`）の直後、`WatchRecord` の作成と `append_record_limited` より前。ここで `command` まで組み立てる | `SelfCommandError` を `WatchPreconditionError("python", ...)` に変換する（既存 docstring の「記録しない。上限を消費しない」の分類） | `retry-sent` を記録しない（上限枠を消費しない）。タブを作らず、通知も送らない | `commands/watch.py` の既存の変換で `EXIT_INVALID_INPUT`（2） |
| `run-series`（`SeriesRunner`） | `SeriesRunner.__init__`。引数 `kaji_prefix: Sequence[str] \| None = None` を足し、`None` なら `kaji_command_prefix()` で解決して `self.kaji_prefix` に保持する。`_execute_member`（通常経路）と再開経路（`record_launched()` 後に `_execute_member` を呼ぶ）は `self.kaji_prefix` を使い、例外を出さない | `cmd_run_series` の try 内で runner を作る時点で送出される。`SelfCommandError` は `HarnessError` なので、既存の `except HarnessError` で処理される | `runner.run()` の前なので、series の state・launcher record・retry 記録はどれも作らない | `EXIT_RUNTIME_ERROR`（3）。stderr に `Error: <message>` |
| `run_watched execute`（`scripts/run_watched.py::main`） | `ExecuteDeps` を作る前に解決する。`ExecuteDeps.kaji_prefix: Sequence[str]` を足し、validate と launch はこれを使う | `main()` の except に `SelfCommandError` を足し、前提違反として扱う | 段 1（preflight）より前なので、YAML・commit・push・label・タブ・receipt はどれも作らない | 2（`main()` docstring の「2 = 前提違反」）。stderr に `Error: <message>` |

`run_watched plan`（子を起動しない）と `run-series --dry-run`（runner を作らない）は解決しない。

### 変更前 / 変更後

| 箇所 | 変更前 | 変更後 |
|---|---|---|
| `run_watched._Executor.validate` | `["kaji", "validate-series", str(path)]` / `["kaji", "run-series", str(path), "--dry-run"]` | `kaji_argv(deps.kaji_prefix, "validate-series", str(path))` / `kaji_argv(deps.kaji_prefix, "run-series", str(path), "--dry-run")` |
| `run_watched._Executor.launch` | `shlex.join(["kaji", "run-series", yaml_path])` | `shlex.join(kaji_argv(deps.kaji_prefix, "run-series", yaml_path))` |
| `SeriesRunner._execute_member` | `["kaji", "run", workflow, issue_id, *extra]` | `kaji_argv(self.kaji_prefix, "run", workflow, issue_id, *extra)`（`--quiet` の追加は従来どおり末尾） |
| `watch.service.retry_command` | `retry_command(workflow_path, issue, run_id)` → `shlex.join(["kaji", "recover", ...])` | `retry_command(workflow_path, issue, run_id, prefix)` → `shlex.join(kaji_argv(prefix, "recover", ...))` |

後方互換性: 公開 CLI の引数・終了コード・サブコマンド以降の argv は不変。`kaji watch retry` の出力 JSON の `command` 値と、Herdr タブに流れる 1 行のコマンド文字列は先頭部分が変わる（`kaji` → `<python 絶対パス> -P -c '<bootstrap>' <import root>`）。この値を機械的に解釈する consumer は kaji 内に無い（`grep` で確認。run_watched の冪等性判定は `run-series` の部分一致のみ）。`retry_command` と `SeriesRunner` / `ExecuteDeps` の引数追加は内部 API の変更で、kaji 内の呼び出し元とテストを合わせて更新する。

### 使用例

```python
from kaji_harness.self_command import kaji_argv, kaji_command_prefix

prefix = kaji_command_prefix()  # 副作用の前に 1 回。失敗は SelfCommandError
argv = kaji_argv(prefix, "run", ".kaji/wf/official/dev.yaml", "101", "--quiet")
# ['/home/u/proj/.venv/bin/python', '-P', '-c', 'import sys; ...; sys.exit(main())',
#  '/home/u/proj/.venv/lib/python3.12/site-packages',
#  'run', '.kaji/wf/official/dev.yaml', '101', '--quiet']
command = shlex.join(kaji_argv(prefix, "run-series", ".kaji/series/s1.yaml"))  # Herdr タブへ渡す 1 行
```

## 制約・前提条件

- `requires-python = ">=3.11"`（`pyproject.toml:6`）。`-P` は Python 3.11 で追加されたオプションであり利用できる
- `kaji_harness.cli_main.main` は console script `kaji`（`pyproject.toml:42-43`）と同じ `main` で、`argv=None` のとき `sys.argv[1:]` を解析する（`commands/main.py:25-28`）。`--version` は `prog="kaji"` 固定（`commands/parser.py:37,40`）なので、出力は `kaji <version>` で一致する
- bootstrap は定数文字列で、値の埋め込み（f-string 等）をしない。import root は argv の別要素として渡すので、`shlex.join` で 1 行にしても quote が崩れない
- import root を `sys.path` の先頭に入れると、その下の他の top-level package も import 対象になる。通常の install では site-packages（既に `sys.path` にある）なので影響はない。editable install の checkout では親が `python -m` で起動されたときと同じ条件（cwd = checkout root）になり、親より広くはならない
- `run_watched.py:795` の冪等性判定 `foreground_has(commands, "run-series")` は前景 argv の部分一致で判定するため、置換後も 1 行コマンドに `run-series` が残り、既存の判定は壊れない
- 子プロセスの cwd・環境変数・stream の扱い（`_run_command` / `_default_member_launcher` / `herdr.run_in_pane`）は変更しない
- 範囲外（Issue § 範囲外）: skill の本文の `kaji ...` 表記、triage タブの `claude` 起動。`build_child_argv` / `loop_command` は根本原因の節の理由により変更しない

## 方針

1. `kaji_harness/self_command.py` を新設し、`KAJI_CLI_BOOTSTRAP` / `SelfCommandError` / `kaji_import_root` / `kaji_command_prefix` / `kaji_argv` を置く。依存は標準ライブラリと `kaji_harness.errors` だけにし、どこから import しても循環しない
2. 解決は、上表の「解決する場所」で副作用より前に 1 回だけ行う。4 箇所の argv は `kaji_argv(prefix, ...)` で組み立て、サブコマンド以降の要素は 1 文字も変えない
3. `kaji_harness/__main__.py` は追加しない（`kaji_harness.cli_main.main` を bootstrap から直接呼ぶため、`python -m` の入口は不要）
4. 既存テストのうち裸の `kaji` を期待値にしている箇所を、prefix とサブコマンド以降の tail に分けて検証する形へ更新する
5. `docs/cli-guides/watch.md` / `watch.ja.md` のタブで流すコマンドの記述と CHANGELOG を更新する

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 子コマンドの kaji の解決方法 | `sys.executable` を基準に、kaji の CLI をその Python で起動する | Issue 本文 § Expected Behavior（人間決定）。上流（kaji 側）で直す方針は保守者決定（[charcuterie#47 コメント](https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233842647)） | 解決を `kaji_harness/self_command.py` に集約し、`kaji_command_prefix()`（解決。失敗しうる）と `kaji_argv()`（純粋な組み立て）に分ける |
| 対象範囲 | 4 箇所のみ。`build_child_argv`・`loop_command`・review_poll_entry・exec step・案内文字列・skill 本文・triage の claude は変えない | Issue 本文 § 範囲 / § 範囲外（人間決定） | grep と `sys.executable` 利用箇所の調査で同根箇所を列挙し、範囲外とする理由を根本原因の節に記録 |
| サブコマンド以降の argv | 要素と順番を変えない | Issue 本文 § EB 最終項・完了条件 3（人間決定） | 先頭の置換部分 = `sys.executable`・`-P`・`-c`・bootstrap・import root（完了条件 3 が比較対象外とする「先頭の `kaji` 1 要素を置き換えた部分」） |
| 「同じ kaji」の判定基準 | 版の一致に加え、子が親と同じ import root から `kaji_harness` を読み込むこと | EB「いま動いている kaji と同じ Python 環境の kaji」「同じ版で」（人間決定）の詳細化。review-design cycle 1 の指摘 1 と、設計時の実測（同じ Python・同じ版で別の checkout を読み込む） | 読み込み元を large_local テストで検証項目に加える |
| 読み込み元を揃える方法 | `-P -c <bootstrap> <import root>` で、親の `kaji_harness` の親ディレクトリを子の `sys.path` 先頭に置く | AI の仮定。根拠: `-m` は cwd、`-P -m` は site-packages に依存し、どちらも親と一致する保証が無い（実測表）。環境変数 `PYTHONPATH` は Herdr タブに渡らず、`env` コマンドの前置は PATH 上の `env` と既存の `PYTHONPATH` の上書きに依存する。bootstrap はタブの 1 行と子プロセスの両方で同じ argv だけで完結する。検査先: review-design / review-code（two-way door。argv の先頭部分は内部実装で、後から差し替えられる） | bootstrap を定数にし、import root を argv の別要素で渡す |
| CLI 入口と `__main__.py` の要否 | `kaji_harness.cli_main.main` を bootstrap から呼び、`__main__.py` は追加しない | Issue 本文 § 範囲は「`python -m` で起動できる入口が無ければ追加する」（条件付き）。AI の仮定: 本設計は `python -m` を使わないので入口の追加は不要。`cli_main.main` は console script と同じ関数。検査先: review-design | — |
| 解決失敗の扱い | 副作用より前に解決し、既存の失敗分類（watch: 前提違反 2、series: runtime error 3、run_watched: 前提違反 2）に載せる | AI の仮定。根拠: review-design cycle 1 の指摘 2（`retry-sent` の上限枠の消費、series 再開経路の記録の後始末漏れ、終了コード変換の不通過）。PATH の `kaji` へのフォールバックは本 Issue が直す誤動作を黙って再発させる。検査先: review-design / review-code | 呼び出し元ごとの解決位置・状態への影響・終了コードを表で定義し、呼び出し元のテストに含める |
| 解決関数の配置・命名 | `kaji_harness/self_command.py` / `kaji_command_prefix` / `kaji_argv` / `SelfCommandError` | AI の仮定: 内部 API であり命名・配置は後段で安く直せる two-way door。検査先: review-code | `SelfCommandError` は `HarnessError` の派生にする（series の既存の except にそのまま載る） |

one-way door の未決は無い。公開 CLI の引数・終了コード・永続化形式は変えない。範囲と EB は Issue 本文で人間が確定済みである。

## テスト戦略

### 変更タイプ

- 実行時コード変更

### 実行時コード変更の場合

#### Small テスト

- `self_command`:
  - `kaji_command_prefix()` が `[sys.executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, str(kaji_import_root())]` を返す
  - `kaji_import_root()` が、テスト中に import されている `kaji_harness` の親ディレクトリ（= テスト対象の checkout。`Path(tests/__file__).parents[1]` と一致）を返す
  - `kaji_argv(prefix, *args)` が順番どおりに連結し、`"kaji"` を argv[0] に含まない
  - `sys.executable` を空文字 / `None` に monkeypatch すると `SelfCommandError`
- 4 箇所それぞれの argv / 1 行コマンド（完了条件 1・3。fake を注入して argv を捕捉する）:
  - `run_watched` validate: fake `run_command` が受けた 2 つの argv の prefix が `deps.kaji_prefix` と一致し、tail が修正前の `["validate-series", str(path)]` / `["run-series", str(path), "--dry-run"]` と一致
  - `run_watched` launch: fake Herdr に流れた 1 行を `shlex.split` し、prefix が一致し（先頭は `sys.executable` の絶対パス）、tail が `["run-series", yaml_path]` と一致（既存 `tests/test_run_watched_execute.py:227` を更新）
  - series runner: fake `member_launcher` が受けた argv の tail が `["run", workflow, issue]`、`--quiet` 指定時は末尾に `--quiet`、再開経路では `--from ... --recovery-root ... --recovery-parent ... --recovery-trigger series_resume` を含む修正前と同じ列（既存 `tests/test_series_runner.py:420,453` / `tests/test_series_resume.py:195,209` を更新）
  - `retry_command`: `shlex.split` した tail が修正前と一致し、tail を `create_parser().parse_args()` に渡すと `recover` の入力契約（`retry_failed_step` / `run_id` / workflow の解決）に届く（既存 `tests/test_watch_recovery_service.py:179,250` を更新）
- tail の比較は「prefix の 5 要素を検査して切り落とし、残りを修正前の argv[1:] と同じリテラルと比較する」テスト helper で行う
- 解決失敗（`sys.executable` を空にする、または `kaji_command_prefix` を `SelfCommandError` を出す関数に差し替える）を、呼び出し元の既存の結合テストの形で確認する:
  - watch retry: `service.retry()` が `WatchPreconditionError` を出す。`store.read_records() == []`（`retry-sent` の枠を消費しない）、fake Herdr の `tabs` / `runs` は空、通知 script は呼ばれない。`commands/watch.py` 経由で exit 2
  - series 通常経路: `cmd_run_series`（dry-run なし）が exit 3 を返し、stderr に `Error:` が出る。artifacts 配下に series の state・launcher record は作られず、`member_launcher` は呼ばれない
  - series 再開経路（`--resume`。再開可能な member の fixture は既存 `tests/test_series_resume.py` を流用）: 同じく exit 3 で、`record_launched` による retry 記録・launcher record・series state の変更が無い（解決が runner の作成時に行われ、再開処理に入らないことの確認）
  - run_watched execute: `main()` が exit 2 を返し、YAML・commit・label・タブ・receipt が作られない
- 修正前 Red: 4 箇所の argv のテストは、修正前の実装では `argv[0] == "kaji"` なので FAIL する

#### Medium テスト

- 本変更固有の Medium は置かない。理由: 変更はプロセス起動の argv の組み立てと解決位置で、ファイル I/O・内部サービス結合のロジックは変わらない。状態・記録の整合は上の Small の項目で、fake を使う既存の結合テストの形で確認する。実プロセスを起動する検証は subprocess を使うので、既存規約（`tests/test_series_cli_large_local.py` の前例）に合わせて Large（large_local）に置く。既存の Medium（run_watched / series runner の fake 結合テスト）が引き続き通ることは `make check` で確認する

#### Large テスト（large_local: subprocess あり / ネットワーク無し）

新規 `tests/test_self_command_large_local.py`。fixture は `tests/test_series_cli_large_local.py` の最小 repo（github provider 設定・`exec: ["true"]` の workflow・member 1 件の series YAML）を踏襲し、member の workflow は fixture 固有の名前（例: `.kaji/wf/official/fixture-590.yaml`）にする。PATH は空にしない。一時ディレクトリに `git`・`gh`（`shutil.which` で見つかったものだけ）への symlink を置き、そのディレクトリだけを `monkeypatch.setenv("PATH", ...)` で設定する。前提として `shutil.which("kaji", path=<dir>) is None` を assert する。GitHub API にアクセスする経路は使わない（完了条件 2）。

- validate: `monkeypatch.chdir(<fixture repo>)` で cwd を fixture repo にする。既定の `run_watched._run_command` と `kaji_command_prefix()` を注入した実行器で `validate(<fixture series YAML>)` を呼ぶ。次を確認する
  - `validate-series` と `run-series --dry-run` の子がどちらも exit 0 で終わり、例外なく完了する
  - `capfd` で捕捉した子の stdout に、dry-run の plan 行 `1. issue #<fixture の issue>: .kaji/wf/official/fixture-590.yaml` が出る（fixture の series と workflow を検証した証跡）
  - 修正前は `FileNotFoundError` で FAIL する（再現テスト）
- member 起動: 既定の `series.runner._default_member_launcher` で `kaji_argv(kaji_command_prefix(), "run", "<存在しない workflow パス>", "1")` を起動し、`OSError` が出ないこと、子の exit code が `2` であること、stderr（`capfd`）に `Workflow file not found:` が出ることを確認する
- 同じ版: 同じ PATH で `kaji_argv(prefix, "--version")` を実行した出力が、テストプロセス内で得た `kaji <importlib.metadata.version("kaji")>`（`commands/parser.py` の `--version` と同じ組み立て）と一致する
- 同じ読み込み元（指摘 1）:
  - (a) 実際の kaji: import すると例外を出す偽の `kaji_harness/__init__.py` を置いた一時ディレクトリを cwd にし、`[prefix[0], "-v", *prefix[1:], "--version"]` を実行する。exit 0 で、stderr に `<テスト対象の checkout>/kaji_harness/__init__.py` が出て、他のパスの `kaji_harness/__init__.py` が出ないことを確認する。テスト対象の checkout は `Path(__file__).resolve().parents[1]`。共有 `.venv` の editable install 先が別の checkout でも、テスト対象の worktree を読み込んだことが確認できる
  - (b) 仕組みの確認: 一時ディレクトリに、自分の `__file__` を出力する `main()` を持つ偽の `kaji_harness/cli_main.py` を置く。`kaji_import_root` をそのディレクトリを返すように差し替えて組み立てた argv を実行し、子の出力がその偽の `cli_main.py` のパスになることを確認する（子は cwd でも site-packages でもなく、親が渡した import root から読み込む）

実装前 Red 証跡: 4 箇所の argv の Small と validate の large_local は、修正前の実装で FAIL する。加えて、charcuterie#47 の change step の ABORT 報告（Herdr タブで `command -v kaji` が global tool に解決された実ログ）が OB の実世界証跡であり、恒久回帰テストはその EB（子コマンドが PATH に依存せず、同じ環境・同じ kaji で動く）を検証する。

### 長時間 acceptance の配置

該当なし。検証はローカルの pytest で完結する（Small と、network 無しの large_local）。large_local の子プロセスは `validate-series` / `run-series --dry-run` / 即失敗する `run` / `--version` だけで、各数秒で終わる。nested full workflow・外部 agent を含む dogfood・fresh 環境での反復 acceptance を含まない。`make check` を含めても implement step の timeout の 25% を大きく下回る。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定はない（`sys.executable` で自分を起動する既存方式の詳細化） |
| docs/ARCHITECTURE.md | なし | モジュール構成・責務の変更はない（葉モジュール 1 つの追加のみ） |
| docs/dev/ | なし | ワークフロー・開発手順は変わらない |
| docs/reference/ | なし | API 仕様・規約の変更はない |
| docs/cli-guides/watch.md / watch.ja.md | あり | `retry` 行がタブで流すコマンドを `kaji recover <workflow.yaml> ...` と記載している（watch.md:56、watch.ja.md:55）。動いている kaji と同じ Python・同じ kaji で起動する旨と、実際の先頭部分を追記する。`kaji watch retry` が前提違反（exit 2）になる条件に「実行中の Python を特定できない」を足す。run-watched の説明（watch.md:255 付近）の `kaji run-series <yaml>` も同様に確認する |
| docs/cli-guides/（github-mode / failure-recovery / run-status） | なし（implement で確認） | `kaji run ...` / `kaji recover ...` はサブコマンドの説明と利用者が打つ表記で、サブコマンド以降は変わらない。子の起動方法を述べる箇所があれば implement で合わせる |
| AGENTS.md / CLAUDE.md | なし | 規約変更はない |
| `.claude/skills/`（watch-triage / run-watched） | なし | Issue § 範囲外（agent が手で打つ表記） |
| CHANGELOG.md | あり | 完了条件 4。`[Unreleased]` の Fixed に記載 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #590 本文 | https://github.com/apokamo/kaji/issues/590 | OB の 4 箇所、EB（`sys.executable` 基準・サブコマンド以降不変）、範囲 / 範囲外、完了条件 1〜4 |
| review-design cycle 1 の結果 | Issue #590 のコメント（`kaji-verdict: step=review-design status=RETRY`） | 指摘 1: 同じ Python でも子が別の checkout を読み込み、版の比較では検出できない。指摘 2: 解決失敗時の `retry-sent` 枠・series 再開の記録・終了コード。改善提案: `build_child_argv` の扱い |
| charcuterie#47 change step の ABORT 報告 | https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233617221 | 新しい Herdr タブで `command -v kaji` が `/home/aki/.local/bin/kaji` になり、`probe=` / `venv=` が空。タブが呼び出し元の環境を継承しないことの実ログ |
| charcuterie#47 保守者の決定 | https://github.com/apokamo/charcuterie/issues/47#issuecomment-7233842647 | kaji 側（上流）で直す方針 |
| Python docs: Command line `-c` / `-m` / `-P` | https://docs.python.org/3/using/cmdline.html#cmdoption-c / https://docs.python.org/3/using/cmdline.html#cmdoption-m / https://docs.python.org/3/using/cmdline.html#cmdoption-P | `-c`: `sys.argv[0]` は `'-c'` で、後続の引数は `sys.argv[1:]`。`-m`: cwd を `sys.path` の先頭に追加する。`-P`: 「Don't prepend a potentially unsafe path to sys.path」（3.11 で追加）。`-c` と `-m` では cwd の追加を抑止する |
| Python docs: `sys.executable` | https://docs.python.org/3/library/sys.html#sys.executable | 実行中の Python の実行体の絶対パス。特定できない場合は空文字列または `None` |
| 設計時の実測 | 本設計書「同じ Python でも別の checkout を読み込む経路」 | `-m` / `-P -m` / `-P -c <bootstrap>` の読み込み元と、PATH に `kaji` が無い状態での rc |
| `loop_command` / `build_child_argv`（既存の `sys.executable` 方式） | `kaji_harness/watch/service.py:64-66`、`kaji_harness/recovery/gates.py:190-217` | PATH 非依存の前例。どちらも `-m` を使うので、読み込み元は cwd / site-packages に依存する |
| watch retry の記録順 | `kaji_harness/watch/service.py:255-300` | workflow を解決した後に `append_record_limited` で `retry-sent` を記録し、その後で `retry_command` を組み立てる。`WatchPreconditionError` は「記録しない。上限を消費しない」の分類 |
| series の終了コード変換 | `kaji_harness/commands/series.py:60-97` | runner の作成と `run()` は try 内にある。`HarnessError` は `EXIT_RUNTIME_ERROR`、dry-run は runner を作らない |
| series 再開経路の記録 | `kaji_harness/series/runner.py:294-357` | 再開経路は launched を記録した後に `_execute_member` を呼び、そこで argv を組み立てる |
| run_watched の終了コード | `kaji_harness/scripts/run_watched.py:898-956` | 0 = 成功、2 = 前提違反・相違、3 = 予期しない例外。`ExecuteDeps` を作った後に `run_execute` で段 1 から実行する |
| watch CLI の終了コード | `kaji_harness/commands/watch.py:109-117` | `WatchPreconditionError` → `EXIT_INVALID_INPUT`、`AutoRecoveryLimitReached` → 専用コード |
| CLI 入口 | `kaji_harness/cli_main.py`、`kaji_harness/commands/main.py:25-28`、`pyproject.toml:42-43` | console script `kaji` と同じ `main`。`argv=None` なら `sys.argv[1:]` を解析する |
| `--version` の組み立て | `kaji_harness/commands/parser.py:12-17,37-40` | `prog="kaji"`、`version("kaji")` で `kaji <version>` |
| 冪等性判定 | `kaji_harness/scripts/run_watched.py:794-795`、`kaji_harness/watch/herdr.py:168-170` | `foreground_has` は前景 argv への部分一致 |
| 既存 large_local の前例 | `tests/test_series_cli_large_local.py`、`tests/test_exec_step_e2e_large_local.py:142-150` | network 無しの最小 repo で実 CLI を起動する。後者は、テスト対象の checkout を子に明示する（別 worktree の古い `kaji_harness` を読まないようにする）前例 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ判定、`large_local` マーカー |

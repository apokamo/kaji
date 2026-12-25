# [設計] UTF-8 として読めない config.toml / SKILL.md を、ファイルと理由の分かるエラーにする

Issue: #725

## 概要

`.kaji/config.toml`、`.kaji/config.local.toml`、workflow が参照する `SKILL.md` が UTF-8 として読めないと、`kaji validate` は traceback で終わる。ファイルを読む関数で `UnicodeDecodeError` を既存のエラー型に変換し、構文が壊れたファイルと同じ扱いにする。

## 背景・目的

### Observed Behavior（OB）

`55df801c` で、正しい config・workflow・skill を置いた一時 repo を使って再現した。

| 壊したファイル | 操作 | 結果 |
|---|---|---|
| `config.toml` / `config.local.toml` | `kaji validate w.yaml` | traceback、exit 1。末尾は `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position ...` |
| `SKILL.md`（frontmatter、本文のどちらでも） | `kaji validate w.yaml` | 同上 |
| `config.toml` | `kaji run` / `kaji config provider-type` | traceback、exit 1 |
| `config.toml` | `kaji doctor` | `config` が NG。`unexpected error while checking (UnicodeDecodeError)` と出て、ファイル名が無い |
| `SKILL.md` | `kaji run` | `Unexpected error: 'utf-8' codec ...`、exit 1。skill 名が無い |

### Expected Behavior（EB）

構文が壊れたファイルと同じ経路でエラーになり、ファイルと理由が分かる。

- 根拠 1: 構文が壊れた TOML は `ConfigLoadError` になり、`kaji validate` は `✗ <workflow>` と `Error loading <path>: invalid TOML: ...` を出して exit 1 で終わる（実測）。
- 根拠 2: frontmatter の YAML が壊れた `SKILL.md` は `SkillFrontmatterError` になり、`kaji validate` は skill 名と理由を出して exit 1 で終わる（実測）。
- 根拠 3: TOML の仕様は「A TOML file must be a valid UTF-8 encoded Unicode document.」と定めている。UTF-8 でない `config.toml` は、不正な TOML である。

## 再現手順

1. 前提: `.kaji/config.toml` と、skill を 1 つ参照する正しい `w.yaml` がある repo を用意する
2. 操作 A: `printf '# \xff\n' >> .kaji/config.toml` の後に `kaji validate w.yaml` を実行する
3. 操作 B: config を戻し、`printf '# \xff\n' > .kaji/config.local.toml` の後に同じコマンドを実行する
4. 操作 C: overlay を消し、`SKILL.md` を `printf -- '---\nname: \xff\n---\n'` の内容にして、同じコマンドを実行する
5. 観測: どれも traceback と exit 1 になる

## 根本原因

`UnicodeDecodeError` は `ValueError` の子で、`TOMLDecodeError` でも `OSError` でもない。`tomllib.load()` は、バイト列を構文解析の前にデコードするので、不正な UTF-8 では `TOMLDecodeError` ではなく `UnicodeDecodeError` が出る。次の 3 か所は、このデコードの失敗を考えていない。

| 場所 | 今の変換 | いつから |
|---|---|---|
| `kaji_harness/config.py` の `KajiConfig._load()` | `TOMLDecodeError` だけを `ConfigLoadError` に変換 | `d792991a`（#70、2026-03-13）で変換を足したとき |
| `kaji_harness/config.py` の `KajiConfig._read_overlay()` | 同上 | `9c31e6a4`（#224、2026-06-05） |
| `kaji_harness/skill.py` の `load_skill_metadata()` | `read_text()` は変換せず、後の `yaml.YAMLError` だけを `SkillFrontmatterError` に変換 | `9cb6f497`（#204、2026-05-28）の最初の実装から |

`cmd_validate()` は `ConfigNotFoundError` / `ConfigLoadError` / `WorkflowValidationError` / `OSError` を、`preflight_workflow()` は `SkillNotFound` / `SecurityError` / `SkillFrontmatterError` を受ける。どちらも `UnicodeDecodeError` は受けないので、traceback になる。

### 同じ原因の他の箇所

`KajiConfig.discover()`、`load_skill_metadata()`、`tomllib` の利用箇所を調べた。

| 箇所 | 今の挙動 | この修正の後 |
|---|---|---|
| `KajiConfig.discover()` を呼び、`ConfigLoadError` だけを受けるコマンド（`run`、`recover`、`validate-series`、`status`、`watch`、`config`、`issue`、`pr`、`init` など） | `UnicodeDecodeError` が抜ける | 構文が壊れた TOML と同じエラー表示と終了コード |
| `ValueError` も受ける呼び出し元（`run-series`、`close`、`issue_start`、`watch_labels`、`maintainer_sweep`、`run_watched`） | ファイル名の無いエラー | 終了コードは同じで、ファイル名が出る |
| `commands/install_validation.py`（`kaji init` / `kaji update` の検証） | `cannot read the configuration: <codec のメッセージ>` | `ConfigLoadError` の分岐に入る。「インターフェース」を参照 |
| `doctor/checks.py` の `check_config()` | `unexpected error while checking (UnicodeDecodeError)` | `.kaji/config.toml: ConfigLoadError` と、直し方の案内 |
| `doctor/checks.py` の `_shared_repo()` | `UnicodeDecodeError` を受けない | 変わらない。`KajiConfig.discover()` が成功した後だけ同じファイルを読むので、不正な UTF-8 には届かない |
| `doctor/checks.py` の `_runs_agent()`、`commands/init.py` の config の読み込み、`scripts/watch_labels.py` の直接の読み込み | 対処済み | 変わらない |
| `providers/__init__.py` の `_read_overlay_provider_type()` | main worktree の overlay が読めないと、feature worktree の `kaji run` などが traceback（実測） | **対象外**。完了条件は `kaji validate` に限られ、`kaji validate` はこの関数を通らない。#753 に分けて記録した |

## インターフェース

コマンドの引数、関数の引数と戻り値は変えない。UTF-8 として読めないファイルを渡したときの例外と表示だけが変わる。

### 入力

変更なし。

### 出力

| 関数 | 変更前 | 変更後 |
|---|---|---|
| `KajiConfig._load()` / `KajiConfig._read_overlay()` | `UnicodeDecodeError` | `ConfigLoadError(<読んだファイル>, "not UTF-8 text: <codec のメッセージ>")` |
| `load_skill_metadata()` | `UnicodeDecodeError` | `SkillFrontmatterError(<skill 名>, "could not read <SKILL.md のパス>: not UTF-8 text: <codec のメッセージ>")` |

| コマンド | 変更後の表示 | 終了コード |
|---|---|---|
| `kaji validate` | stderr に `✗ <workflow>` と理由。残りのファイルも検証する | 1（変更なし） |
| `kaji run`（config） | `Error: Error loading <path>: not UTF-8 text: ...` | 1（traceback）→ 2 |
| `kaji run`（`SKILL.md`） | `Error: 1 validation error(s): Skill '<名前>' frontmatter invalid: could not read ...` | 1（`Unexpected error`）→ 2 |
| `kaji config provider-type` など、config を読む他のコマンド | 構文が壊れた TOML と同じ | 構文が壊れた TOML と同じ |
| `kaji update` / `kaji init` の検証 | `cannot read the configuration: ...` → `Error loading <path>: not UTF-8 text: ...` | 変更なし（`kaji update` は 3） |
| `kaji doctor` | `config` の NG に、ファイル名と直し方の案内が出る | 1（変更なし） |

終了コードが変わる `kaji run` などは、構文が壊れたファイルでの終了コードにそろう。

### 使用例

```text
$ kaji validate w.yaml
✗ w.yaml
  - Error loading /repo/.kaji/config.toml: not UTF-8 text: 'utf-8' codec can't decode byte 0xff in position 164: invalid start byte

$ kaji validate w.yaml
✗ w.yaml
  - Skill 's1' frontmatter invalid: could not read /repo/.claude/skills/s1/SKILL.md: not UTF-8 text: 'utf-8' codec can't decode byte 0xff in position 10: invalid start byte
```

## 制約・前提条件

- 正しいファイル、構文が壊れたファイル、存在しないファイルでの表示と終了コードは変えない。
- `OSError` は変換しない。`cmd_validate()` と `preflight_workflow()` は、`OSError` がそのまま抜ける契約に頼っている。
- 他の文字コードの推定や、置換文字での読み込みはしない。
- 依存ライブラリは増えない。

## 変更スコープ

- `kaji_harness/config.py`: `_load()`、`_read_overlay()`
- `kaji_harness/skill.py`: `load_skill_metadata()` と docstring の `Raises`
- `kaji_harness/commands/install_validation.py`: `validate_installed()` の config 読み込み。`UnicodeDecodeError` はもう届かないので、`except` から外して `OSError` だけにし、事実と合わなくなるコメントを直す
- `tests/`: 下のテスト戦略。既存の `tests/test_kaji_update_medium.py` の `test_unreadable_config_is_a_failed_validation` は、期待する文言を `cannot read the configuration` から新しい表示に変える
- `CHANGELOG.md`: `[Unreleased]` の `### Fixed`

`cmd_validate()`、`preflight_workflow()`、`errors.py`、doctor は変えない。

## 方針

ファイルを読む関数で、デコードの失敗をその関数の既存のエラー型に変換する。

```python
# _load() / _read_overlay(): 既存の except tomllib.TOMLDecodeError に並べる
except UnicodeDecodeError as e:
    raise ConfigLoadError(path, f"not UTF-8 text: {e}") from e

# load_skill_metadata()
try:
    content = skill_path.read_text(encoding="utf-8")
except UnicodeDecodeError as exc:
    raise SkillFrontmatterError(
        skill_name, f"could not read {skill_path}: not UTF-8 text: {exc}"
    ) from exc
```

`config.py` と `skill.py` だけを変えた試作（コミットしていない）で、次を確かめた。

- `kaji validate`、`kaji run`、`kaji config provider-type`、`kaji doctor` が「出力」の表のとおりになる。
- 正しいファイルと、構文が壊れたファイルの表示と終了コードは、変更前と同じである。
- 既存の Small / Medium テストのうち、試作によって失敗するのは `test_unreadable_config_is_a_failed_validation` の文言だけである。

採らなかった案:

- **各コマンドで `UnicodeDecodeError` を捕捉する**: 呼び出し元が多く、漏れると同じ不具合が残る。
- **`except ValueError` で広く捕捉する**: 別の不具合まで「UTF-8 として読めない」と表示してしまう。
- **`SKILL.md` 用に新しい例外を作る**: 本文だけが壊れていても `frontmatter invalid` と出る点は正確でなくなるが、`preflight_workflow()` や `kaji run` など、`SkillFrontmatterError` を受ける全箇所に手を入れることになる。理由の文に `could not read <path>: not UTF-8 text` と出るので、直す場所は分かる。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化した内容 |
|---|---|---|---|
| エラーの種類と終了コード | 既存の構文エラーの扱いに合わせる | Issue 本文「重要判断」（人の判断） | 新しい例外を作らず、`ConfigLoadError` / `SkillFrontmatterError` を使う。同じ関数を使う `kaji run` なども、構文が壊れたファイルと同じ終了コードになる |
| 変換する場所 | 読み込む関数の中 | AI の仮定。根拠は、Issue が原因として挙げる関数であることと、#714 の `load_workflow()` の前例。review-design と review-code で確認する | 上の「方針」 |
| メッセージの文言 | config は `not UTF-8 text: ...`、skill は `could not read <path>: not UTF-8 text: ...` | AI の仮定。根拠は #714 の文言。`ConfigLoadError` はパスを自分で付けるが、`SkillFrontmatterError` は skill 名しか付けないので、skill だけパスを足す。後から安く直せる。review-code で確認する | 「出力」の表 |
| `kaji update` / `kaji init` の文言の変化 | 構文が壊れた TOML と同じ表示にそろえる | AI の仮定。根拠は、終了コードと復旧の案内が変わらず、ファイル名が出るようになること。review-code で確認する | `validate_installed()` の `except` とコメント、既存テスト 1 件を直す |
| `_read_overlay_provider_type()` の同種の不具合 | 対象に含めない | Issue 本文「完了条件」の範囲（`kaji validate`）。分けて記録する扱いは #714 から #725 を分けた前例に合わせる | #753 に記録した |

未決の one-way door は無い。

## テスト戦略

### 変更タイプ

実行時の挙動を変えるコード変更。

### Small テスト

追加しない。変更は、実ファイルを読んだときの例外の変換だけで、切り出せる純粋なロジックが無い。`read_text()` や `tomllib.load()` を mock しても、実際のファイルでデコードが失敗することは確かめられず、Medium に対して回帰を検出する情報が増えない。

### Medium テスト

実ファイルを使う。1〜4 は再現テストで、修正前に FAIL、修正後に PASS になることを実装時に確かめる。

1. `kaji validate` と config: `config.toml` と `config.local.toml` のそれぞれに不正な byte を入れる。exit 1 で、stderr に `✗ <workflow>`、壊したファイルのパス、`not UTF-8 text` が出る。overlay のときに `config.toml` を指さないことも確かめる。
2. `kaji validate` と `SKILL.md`: 不正な byte が frontmatter にある場合と、本文だけにある場合。exit 1 で、stderr に skill 名、`SKILL.md` のパス、`not UTF-8 text` が出る。壊れた skill を使う workflow を先、正しい skill を使う workflow を後に渡し、後ろの `✓` も出ることを確かめる。
3. `kaji run`: 壊れた `config.toml` で exit 2、stderr にファイル名と理由が出る（`ConfigLoadError` だけを受ける経路の代表）。壊れた `SKILL.md` でも exit 2 で、skill 名と理由が出る。
4. `kaji update`: 既存の `test_unreadable_config_is_a_failed_validation` の期待値を、`Error loading`、config のパス、`not UTF-8 text` に変える。exit 3、復旧の案内、manifest を書かないことの確認はそのまま残す。

次の 5 は、変わらないことを確かめるテストである。`kaji validate` を通して構文エラーを確かめる既存のテストが無いので足す。修正前のコードでも PASS になることを、実装時に確かめる。

5. UTF-8 として正しく、構文が壊れた `config.toml` / `config.local.toml` / `SKILL.md` の frontmatter で `kaji validate` を実行する。exit 1 で、それぞれ `invalid TOML: `、`YAML parse error: ` が出る。`not UTF-8 text` は出ない。

正しいファイルの表示と終了コード、関数単位の構文エラーは、既存のテスト（`test_cli_validate.py`、`test_config.py`、`test_skill_metadata.py`、`test_workflow_preflight.py`、`test_doctor.py`）が変更なしで通ることで確かめる。

### Large テスト

`large_local`（subprocess、ネットワークなし）で、実際の `kaji validate` に、壊れた `config.toml` と壊れた `SKILL.md` をそれぞれ渡す。exit 1、stderr に `Traceback` が無いこと、ファイルと理由が出ることを確かめる。OB が process の終わり方の不具合なので、handler を直接呼ぶ Medium に加えて置く。子プロセスには `env=checkout_env()` を渡す（`docs/dev/testing-convention.md`）。

実 API を使うテストは、変更が外部 API に触れないので足さない。

### 長時間 acceptance の配置

該当なし。検証は pytest と `make check` だけである。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に、利用者から見える変化（`kaji run` などの終了コードを含む）を足す |
| docs/adr/ | なし | 新しい技術選定が無い |
| docs/ARCHITECTURE.md | なし | 層の分け方と呼び出しの流れは変わらない |
| docs/dev/ | なし | `skill-authoring.md` の `SkillFrontmatterError` の説明は `exec_script` の形式についてで、そのまま正しい |
| docs/reference/ | なし | `configuration.md` は値の検証と overlay を説明しており、文字コードのエラーには触れていない |
| docs/cli-guides/ | なし | コマンドの仕様は変わらない。`cannot read the configuration` を引用する文書も無い |
| AGENTS.md | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| TOML v1.0.0 | https://toml.io/en/v1.0.0 | 「A TOML file must be a valid UTF-8 encoded Unicode document.」 |
| Python 公式: tomllib | https://docs.python.org/3/library/tomllib.html | `load()` の引数は「a readable and binary file object」。`TOMLDecodeError` は「Subclass of ValueError」。`UnicodeDecodeError` の親ではない |
| CPython 3.12 の `tomllib` | https://github.com/python/cpython/blob/3.12/Lib/tomllib/_parser.py | `load()` は `s = b.decode()` の後に構文解析をする。実測の traceback もこの行を指す |
| Python 公式: 組み込み例外 | https://docs.python.org/3/library/exceptions.html#UnicodeError | `UnicodeError` は `ValueError` の subclass、`UnicodeDecodeError` は `UnicodeError` の subclass |
| `KajiConfig` | `kaji_harness/config.py` | `_load()` と `_read_overlay()` は `TOMLDecodeError` だけを変換している |
| `load_skill_metadata()` | `kaji_harness/skill.py` | `read_text(encoding="utf-8")` は `try` の外にある |
| エラー型 | `kaji_harness/errors.py` | `ConfigLoadError` は `Error loading {path}: {reason}`、`SkillFrontmatterError` は `Skill '{skill_name}' frontmatter invalid: {reason}` |
| `cmd_validate()` / `preflight_workflow()` | `kaji_harness/commands/validate.py`、`kaji_harness/preflight.py` | 2 つのエラー型を受けて、ファイルごとに表示する経路が既にある |
| `validate_installed()` | `kaji_harness/commands/install_validation.py` | `except (OSError, UnicodeDecodeError)` の分岐が、今の `cannot read the configuration` を出している |
| 前例: #714 の設計書 | `draft/design/issue-714-fix-series-utf-8-yaml-validate-traceback.md` | YAML で同じ不具合を、読み込む関数での変換で直した。`config.toml` と `SKILL.md` は #725 に分けた |
| テスト規約 | `docs/dev/testing-convention.md` | ファイル I/O を伴う結合は Medium、subprocess・ネットワークなしは `large_local`。子プロセスには `checkout_env()` を渡す |
| 対象外の同種の不具合 | https://github.com/apokamo/kaji/issues/753 | `_read_overlay_provider_type()` の再現結果 |

# [設計] UTF-8 として読めない YAML を、ファイルと理由の分かる検証エラーにする

Issue: #714

## 概要

UTF-8 として読めない series / workflow の YAML を渡すと、`kaji validate-series` と `kaji validate` は traceback で終わり、`kaji run-series` と `run_watched plan` は原因のファイルを示さない。`parse_series()` と `load_workflow()` で `UnicodeDecodeError` を既存の検証エラーに変換し、構文が壊れた YAML と同じ扱いにする。

## 背景・目的

### Observed Behavior（OB）

`699aa66` で、`printf 'id: \xff\xfe\n' > bad.yaml` のファイルを使って再現した。

| 操作 | 結果 |
|---|---|
| `kaji validate-series bad.yaml broken.yaml` | traceback、exit 1。後ろの `broken.yaml` の結果は出ない |
| `kaji validate bad.yaml broken.yaml` | traceback、exit 1。後ろの `broken.yaml` の結果は出ない |
| `kaji run-series bad.yaml --dry-run` | `Error: 'utf-8' codec can't decode byte 0xff in position 4: invalid start byte`、exit 2。ファイル名が無い |
| `kaji run bad.yaml 714` | traceback、exit 1 |
| member の workflow が UTF-8 として読めない series の `kaji validate-series` | traceback |
| 同じ series の `kaji run-series --dry-run` | codec のエラーだけ。member もファイル名も無い |

`run_watched plan` は、コードから次のとおり（Issue 本文の OB と同じ）。`previous_series_profiles()` は `SeriesValidationError` だけを `ContinuationProfileError` に変換するので、`UnicodeDecodeError` は `run_plan()` を抜ける。`main()` の `except ValueError` が受け、stderr に `Error: 'utf-8' codec ...` を出して exit 2 で終わる。stdout の JSON、対象の Issue と series、`--member` の案内は出ない。

### Expected Behavior（EB）

UTF-8 として読めない YAML は、構文が壊れた YAML と同じ経路でエラーになり、ファイルと「UTF-8 として読めない」という理由が分かる。

- 根拠 1: `parse_series()` の docstring は、`SeriesValidationError` を「The file cannot be read, parsed or validated.」のときの例外と定めている。
- 根拠 2: 構文が壊れた YAML では、`validate-series` と `validate` は `✗ <path>` と理由を出して exit 1、`run-series` は `Error: ...` を出して exit 2 で終わる（`699aa66` で実測）。
- 根拠 3: #639 の設計書のエラー表は、前の series の YAML が「無い・読めない・schema に合わない・fingerprint が state と合わない」とき、exit 2 で draft を作らず、`error` に Issue・series・理由を出し、`--member <issue>=<workflow>:<profile>` での明示を促すと定めている。

## 再現手順

1. 前提: `kaji` が使える repo で、`printf 'id: \xff\xfe\n' > bad.yaml` を実行する
2. 操作: `kaji validate-series bad.yaml`、`kaji validate bad.yaml`、`kaji run-series bad.yaml --dry-run` を順に実行する
3. 観測: 前の 2 つは traceback と exit 1、最後の 1 つはファイル名の無いエラーと exit 2 になる

## 根本原因

`Path.read_text(encoding="utf-8")` は、読み込み（`OSError`）とデコード（`UnicodeDecodeError`）の 2 種類の失敗を起こす。`UnicodeDecodeError` は `ValueError` の子で、`OSError` でも `yaml.YAMLError` でもない。次の 2 か所は、このデコードの失敗を考えていない。

| 場所 | 今の変換 | いつから |
|---|---|---|
| `kaji_harness/series/loader.py` の `parse_series()` | `OSError` → `SeriesValidationError`。デコードは素通し | `49c9a28`（#313、2026-07-14）で series の読み込みを足したとき |
| `kaji_harness/workflow.py` の `load_workflow()` | `yaml.YAMLError` → `WorkflowValidationError`。`OSError` は呼び出し側に任せる契約。デコードは素通し | `465b380`（#57、2026-03-10）の最初の実装から |

そのため、呼び出し側が `ValueError` を捕捉しなければ traceback に、捕捉していればファイル名の無いエラーになる。

### 同じ原因の他の箇所

`load_workflow()` と `parse_series()` の全呼び出し元と、`yaml.safe_load()` の全利用箇所を調べた。

| 箇所 | 今の挙動 | この修正の後 |
|---|---|---|
| `commands/validate.py`（`kaji validate`） | traceback | `WorkflowValidationError` として表示し、次のファイルに進む |
| `commands/run.py`（`kaji run`）、`commands/recover.py`（`kaji recover`） | traceback、exit 1（どちらも実測） | 構文が壊れた YAML と同じ `Error: ...`、exit 2 |
| `series/loader.py` の `validate_series_members()` | traceback（`validate-series`）、名前の無いエラー（`run-series`） | `members.<n>.workflow is invalid (<workflow>): ...` |
| `series/runner.py` の `_load_member_workflow()` | member の分からないエラー | `member <issue> workflow is invalid: ...` |
| `preflight.py` の `preflight_workflow_path()` | 例外が抜ける | `errors` に入る。`OSError` を送出する契約は変わらない |
| `doctor/checks.py` の `load_official_workflows()` | `ValueError` として捕捉済み。`(cannot be loaded)` と表示 | 変わらない |
| `watch/workflows.py`、`commands/install_validation.py`、`series/state.py` の `SeriesState.load()` | 対処済み | 変わらない |
| `config.py`（`config.toml`）、`skill.py`（`SKILL.md`） | `kaji validate` が traceback（実測） | **対象外**。完了条件は series と workflow の YAML に限られるので、#725 に分けて記録した |

## インターフェース

コマンドの引数、関数の引数と戻り値は変えない。UTF-8 として読めないファイルを渡したときの例外と表示だけが変わる。

### 入力

- `parse_series(path)`、`load_workflow(path)`: 変更なし

### 出力

| 関数 | 変更前 | 変更後 |
|---|---|---|
| `parse_series()` | `UnicodeDecodeError` | `SeriesValidationError` |
| `load_workflow()` | `UnicodeDecodeError` | `WorkflowValidationError` |

メッセージは両方とも `could not read <path>: not UTF-8 text: <codec のメッセージ>` とする。

| コマンド | 変更後の表示 | 終了コード |
|---|---|---|
| `kaji validate-series` / `kaji validate` | stderr に `✗ <path>` と理由。残りのファイルも検証する | 1（変更なし） |
| `kaji run-series`（`--dry-run` を含む） | stderr に `Error: 1 series validation error(s): could not read <path>: ...` | 2（変更なし） |
| `kaji run` / `kaji recover` | stderr に `Error: could not read <path>: ...` | 1（traceback）→ 2 |
| `run_watched plan`（前の series の YAML が読めない） | stdout の JSON の `error` に Issue・series・理由・`--member` の案内。`draft_id` は null | 2（変更なし） |

後方互換: `ValueError` としてこの失敗を受けていたのは `load_official_workflows()`、`cmd_run_series()`、`run_watched` の `main()` の 3 つである。どれも変換後の例外を既存の経路で受け、終了コードは変わらない。

### 使用例

```text
$ kaji validate-series bad.yaml good.yaml
✗ bad.yaml
  - could not read /repo/bad.yaml: not UTF-8 text: 'utf-8' codec can't decode byte 0xff in position 4: invalid start byte
✓ good.yaml (1 members)
  1. issue #10: .kaji/wf/official/dev.yaml profile=default (current: config)
$ echo $?
1
```

## 制約・前提条件

- 構文が壊れた YAML、正しい YAML、存在しないファイル、ディレクトリを渡したときの表示と終了コードは変えない。
- `load_workflow()` の `OSError` は変換しない。`cmd_validate()`、`validate_series_members()`、`preflight_workflow_path()` が `OSError` を受ける契約に頼っている。
- 他の文字コードの推定や、置換文字での読み込みはしない。YAML は今と同じく UTF-8 だけを受け付ける。
- 依存ライブラリは増えない。

## 変更スコープ

- `kaji_harness/series/loader.py`: `parse_series()`
- `kaji_harness/workflow.py`: `load_workflow()` と docstring の `Raises`
- `tests/`: 下のテスト戦略
- `CHANGELOG.md`: `[Unreleased]` の `### Fixed`

`previous_series_profiles()`、`run_plan()`、各コマンドは変えない。既存の `SeriesValidationError` / `WorkflowValidationError` の経路がそのまま働く。

## 方針

ファイルを読む関数で、デコードの失敗をその関数の検証エラーに変換する。

```python
# parse_series(): 既存の except OSError に並べる
except UnicodeDecodeError as exc:
    raise SeriesValidationError(f"could not read {path}: not UTF-8 text: {exc}") from exc

# load_workflow(): 既存の except yaml.YAMLError に並べる
except UnicodeDecodeError as e:
    raise WorkflowValidationError(f"could not read {path}: not UTF-8 text: {e}") from e
```

この 2 か所だけを変えた試作で、`validate-series`、`validate`、`run-series --dry-run`、`kaji run`、`run_plan()` が「出力」の表のとおりになることを確かめた（試作はコミットしていない）。

採らなかった案:

- **各コマンドで `UnicodeDecodeError` を捕捉する**: 呼び出し元が多く、漏れると同じ不具合が残る。`parse_series()` の docstring の契約も満たせない。
- **`except ValueError` で広く捕捉する**: 別の不具合まで「UTF-8 として読めない」と表示してしまう。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化した内容 |
|---|---|---|---|
| エラーの種類と終了コード | 既存の壊れた YAML の扱いに合わせる | Issue 本文「重要判断」（人の判断） | 新しい例外を作らず、`SeriesValidationError` / `WorkflowValidationError` を使う。`load_workflow()` を共有する `kaji run` / `kaji recover` も壊れた YAML と同じ exit 2 になる |
| `run_watched plan` の表示 | draft を作らず exit 2。Issue・series・理由・`--member` の案内を出す | Issue 本文「完了条件」、#639 の設計書のエラー表 | `run_watched` 側は変えず、`parse_series()` の変換だけで既存の経路に乗せる |
| 変換する場所 | 読み込む関数の中 | AI の仮定。根拠は `parse_series()` の docstring と、原因が Issue の挙げる 2 関数にあること。review-design と review-code で確認する | 上の「方針」 |
| メッセージの文言 | `could not read <path>: not UTF-8 text: <codec のメッセージ>` | AI の仮定。根拠は `parse_series()` の `could not read {path}` と、`install_validation.py` の `not UTF-8 text: {exc}`。後から安く直せる。review-code で確認する | 2 関数で同じ形にする。`validate` ではパスが 2 回出るが、`kaji run` のように呼び出し側がパスを出さない経路でもファイルが分かることを優先する |
| `config.toml` / `SKILL.md` の同種の不具合 | 対象に含めない | Issue 本文「完了条件」の範囲（series と workflow の YAML） | #725 に記録した |

未決の one-way door は無い。

## テスト戦略

### 変更タイプ

実行時の挙動を変えるコード変更。

### Small テスト

追加しない。変更は、実ファイルを読んだときの例外の変換だけで、切り出せる純粋なロジックが無い。`read_text()` を mock して例外を送出させても、実際のファイルでデコードが失敗することは確かめられず、Medium に対して回帰を検出する情報が増えない。

### Medium テスト

実ファイルを使う。次の 1〜6 は UTF-8 として正しくない byte 列を渡す再現テストで、修正前に FAIL、修正後に PASS になることを実装時に確かめる。

1. `validate-series`: 読めないファイルを**先**、正しいファイルを後に渡す。exit 1、stderr に読めないファイルの名前と `not UTF-8 text`、stdout に正しいファイルの `✓` が出る。
2. `validate`: 1 と同じ観点。加えて、件数の要約（`Validation failed: 1 of 2 ...`）が出る。
3. `run-series --dry-run`: exit 2、stderr にファイル名と `not UTF-8 text` が出る。
4. member の workflow が読めない series: エラーに member の位置と workflow のパスが出て、他の member のエラーと一緒に集約される。
5. `run_watched plan`: 前の series の YAML が読めないとき、exit 2、`error` に `#<issue>`・series の ID・`not UTF-8 text`・`--member <issue>=` があり、`draft_id` が null で draft のファイルも無い。既存の `test_unverifiable_previous_yaml_is_an_error_without_a_draft` の parametrize に足す。`previous_series_profiles()` 単体も、既存の `test_previous_series_profiles_errors` に足す。
6. `kaji run`: exit 2 で、stderr にファイル名と理由が出る（`load_workflow()` を共有する経路の代表。修正前は例外が抜ける）。

次の 7 は、変わらないことを確かめるテストである。既存のテストは series の YAML 自体の構文エラーを通らないので足す。修正前のコードでも修正後のコードでも PASS になることを、実装時に確かめる。

7. 構文が壊れた series の YAML（UTF-8 としては正しい `members: [`）。期待値は `699aa66` での実測による。
   - `validate-series`: exit 1、stderr に `✗ <path>` と `  - YAML parse error: ` で始まる理由が出る。`not UTF-8 text` は出ない。
   - `run-series --dry-run`: exit 2、stderr が `Error: 1 series validation error(s): YAML parse error: ` で始まる。`not UTF-8 text` は出ない。

構文が壊れた workflow の YAML、正しい YAML、`OSError` の表示と終了コードは、既存のテスト（`test_cli_validate.py`、`test_series_io.py`、`test_series_cli.py`、`test_workflow_preflight.py`）が変更なしで通ることで確かめる。

### Large テスト

`large_local`（subprocess、ネットワークなし）で、実際の `kaji validate-series` と `kaji validate` に読めないファイルと正しいファイルを渡し、exit 1、stderr に `Traceback` が無いこと、残りのファイルの結果が出ることを確かめる。OB が process の終わり方の不具合なので、handler を直接呼ぶ Medium に加えて 1 件ずつ置く。

`run_watched plan` の Large は足さない。CLI から JSON 出力までの配線は `test_run_watched_continuation_large_local.py` が確かめており、この変更は配線を変えない。実 API を使うテストも、変更が外部 API に触れないので足さない。

### 長時間 acceptance の配置

該当なし。検証は pytest と `make check` だけで、nested の `kaji run`、外部 agent を使う dogfooding、fresh 環境での繰り返しは無い。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| CHANGELOG.md | あり | `[Unreleased]` の `### Fixed` に、利用者から見える変化（`kaji run` / `kaji recover` の終了コードを含む）を足す |
| docs/adr/ | なし | 新しい技術選定が無い |
| docs/ARCHITECTURE.md | なし | 層の分け方と呼び出しの流れは変わらない |
| docs/dev/ | なし | `workflow-authoring.md` の L1 の説明（YAML の parse / schema）は、そのまま正しい |
| docs/reference/ | なし | API の規約は変わらない |
| docs/cli-guides/ | なし | `watch.md` は、前の series の YAML が「missing, invalid or different」のとき exit 2 で draft を作らず `--member` で明示すると既に書いている。実装がこの記述に合う |
| AGENTS.md | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Python 公式: 組み込み例外 | https://docs.python.org/3/library/exceptions.html#UnicodeError | `UnicodeError` は `ValueError` の subclass、`UnicodeDecodeError` は `UnicodeError` の subclass。`except OSError` でも `except yaml.YAMLError` でも捕捉できない |
| Python 公式: codecs の error handler | https://docs.python.org/3/library/codecs.html#error-handlers | 既定の `strict` は `UnicodeError`（またはその subclass）を送出する。`read_text(encoding="utf-8")` は `errors` を指定していないので `strict` になる |
| `parse_series()` | `kaji_harness/series/loader.py` | docstring「The file cannot be read, parsed or validated.」。`except OSError` は `could not read {path}: {exc}` に変換している |
| `load_workflow()` | `kaji_harness/workflow.py` | `except yaml.YAMLError` だけを `WorkflowValidationError` に変換している |
| `cmd_validate()` / `cmd_validate_series()` / `cmd_run_series()` | `kaji_harness/commands/validate.py`、`kaji_harness/commands/series.py` | 検証エラーをファイルごとに表示して続ける。`run-series` は `SeriesValidationError` を exit 2 にする |
| `previous_series_profiles()` / `run_plan()` | `kaji_harness/scripts/run_watched_continuation.py`、`kaji_harness/scripts/run_watched.py` | `SeriesValidationError` → `ContinuationProfileError` → `error` と `--member` の案内、の経路が既にある |
| #639 の設計書 | `draft/design/issue-639-feat-run-watched-series-member-profile.md`「エラー」 | 前の series の YAML が「読めない」とき、exit 2、draft なし、`--member` での明示を促す |
| 文言の前例 | `kaji_harness/commands/install_validation.py` | `file_errors.append(f"not UTF-8 text: {exc}")` |
| テスト規約 | `docs/dev/testing-convention.md` | ファイル I/O を伴う結合は Medium、subprocess・ネットワークなしは `large_local` |
| 対象外の同種の不具合 | https://github.com/apokamo/kaji/issues/725 | `config.toml` と `SKILL.md` の再現結果 |

# [設計] kaji doctor で導入状態と直し方を副作用なく表示する

Issue: #671

## 概要

`kaji doctor` を追加する。Git・GitHub remote・`gh`（版と認証）・必要ラベル・公式 workflow と skill の配置と参照・設定の妥当性・全プロファイルの tier 網羅・選択中の agent CLI を、書き込みも agent 起動もせずに一度に診断し、項目ごとに OK / WARN / NG・理由・次の操作を表示する。NG が 1 件でもあれば非0、警告だけなら 0 で終わる。

## 背景・目的

### 現状の問題

- ラベル不足（#501）、未 commit の共有設定、未導入の agent CLI、`provider.github.repo` の書き忘れ（starter のプレースホルダー）は、最初の `kaji run` の途中で初めて分かる
- `kaji validate` は workflow 定義と設定の検証だけで、`gh` の版・認証、ラベル、agent CLI の有無を見ない
- `kaji init`（#584）は導入時の検証はするが、導入後・clone 後・starter 由来の repo を後から診断する入口が無い

### ユースケース

1. **初回 run 前の確認**: 既存 repo に `kaji init` した開発者として、`kaji doctor` で初回 run の前に不足と直し方を一覧で知りたい。共有ファイルを commit し忘れていれば警告で気づきたい
2. **starter 由来の repo**: kaji-starter-python から作った repo の開発者として、`uv run kaji doctor` でプレースホルダーの `repo`・ラベル未作成・`gh` 未認証を run 前に知りたい（manifest が無いことは失敗にしない）
3. **AI・CI からの確認**: AI エージェントや CI として、変更を起こさずに `kaji doctor` を呼び、終了値（NG で非0）で前提が満たされたかを判定し、出力の「次の操作」をそのまま実行したい
4. **片方の CLI だけを使う開発者**: `claude-only` を選んだ開発者として、`codex` が無いことで失敗扱いされたくない

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| `kaji validate` に環境検査を足す | validate は CI でも使う定義検証で、ネットワーク（`gh auth`・ラベル取得）に依存させると既存の利用（オフラインの CI）を壊す。責務も別 |
| `kaji init --dry-run` を診断として使う | init は導入・個人設定の計画を示すもので、導入済み repo ではラベルを確認しない（#584 設計）。gh の版・認証・CLI・未 commit を網羅しない |
| 不足を自動で直す（`--fix`） | Issue の重要判断「診断専用」「ラベル修復は `kaji init --setup-labels` に委ねる」とスコープ境界「自動修復は含めない」に反する |
| 機械向けの `--json` 出力を今回足す | Issue の決定は表示と終了値まで。AI・CI の判定は終了値と行頭の状態で足りる。後から足しても既存の利用を壊さない（今回は足さない） |

## インターフェース

### 入力

```
kaji doctor
```

| 入力 | 内容 |
|---|---|
| 引数 | なし（`--help` のみ） |
| 対象 repo | カレントディレクトリの `git rev-parse --show-toplevel`（`kaji init` と同じ。`KajiConfig.discover` の上方探索は使わない） |
| 読むファイル | `.kaji/config.toml`、`.kaji/config.local.toml`（`KajiConfig` の overlay として）、`.kaji/manifest.json`（あれば）、`.kaji/wf/official/*.yaml`、`[paths] skill_dir` 配下の skill、`.agents/skills/` のリンク、`AGENTS.md` の有無 |
| 外部コマンド（読み取りだけ） | `git`（`rev-parse` / `remote` / `remote get-url` / `ls-files` / `check-ignore` / `--no-optional-locks status --porcelain`）、`gh`（`--version`、`auth status --hostname github.com`、`api --paginate repos/<owner>/<repo>/labels`）。agent CLI は `shutil.which` で PATH を調べるだけで起動しない |

### 出力

**診断項目**（上から順に実行する。ある項目が NG でも、それに依存しない項目は続けて実行する）

| ID | 項目 | OK | WARN | NG | 依存 |
|---|---|---|---|---|---|
| `git` | Git | `git` が PATH にあり、カレントが repo の中 | — | `git` が無い / repo の外 | — |
| `config` | 設定の妥当性 | `KajiConfig` で `.kaji/config.toml`（+ overlay）を読める。`config.local.toml` が Git に追跡されておらず、無視されている | — | `config.toml` が無い / 読めない（`ConfigLoadError`）/ `config.local.toml` が追跡されている・無視されていない・シンボリックリンク | `git` |
| `remote` | GitHub remote | `provider.github.git_remote` の remote が GitHub を指し、その `owner/repo` が `provider.github.repo` と一致（大文字小文字を区別しない） | — | remote が無い・GitHub でない・`repo` と不一致（starter のプレースホルダーを含む） | `git`、`config` |
| `gh` | gh の版 | PATH にあり、`gh --version` が 2.50.0 以上 | 版を解析できない（独自ビルド等。provider の fail-open と同じ扱い） | 無い / 2.50.0 未満 / 起動失敗 | — |
| `gh-auth` | gh の認証 | `gh auth status --hostname github.com` が 0 | — | 非0（未認証・通信失敗・時間切れ。区別できないので「確認できない」を含めて NG） | `gh` |
| `labels` | 必要ラベル | 必要ラベル（`type:*` 8 個 + `[incident]` の 3 個）がすべて repo にある | — | 不足あり / 全件を取得できない（通信失敗を成功扱いしない） | `config`、`gh-auth` |
| `workflows` | 公式 workflow と skill の配置・参照、全プロファイルの tier 網羅 | `.kaji/wf/official/*.yaml` が 1 つ以上あり、各 workflow が全プロファイルで `kaji validate` と同じ検証（`apply_profile` + `preflight_workflow`）を通る | preflight の警告だけ | workflow が 0 件 / いずれかの検証エラー（skill の欠落、Codex 用 `.agents/skills` リンクの欠落、tier の未定義など） | `config` |
| `manifest` | 配布資材の記録との一致 | manifest があり、記録された全ファイルが SHA-256 一致・全リンクが記録どおり、`kaji_version` が実行中の kaji と同じ。または manifest が無い（starter 由来として扱い、比較しない） | 記録と内容が違うファイル（編集済み）、`kaji_version` と実行中の kaji の版が違う（配布版のずれ） | manifest が壊れている（`ManifestError`）、記録されたファイル・リンクが無い・種類が違う | `git` |
| `agents` | 選択中の agent CLI | 選択中のプロファイル（`select_profile` と同じ優先順位）で解決した公式 workflow の各 step の `agent` について、`AGENT_CAPABILITIES[agent].binary` が PATH にある | — | いずれかが無い / プロファイルを選べない（未定義の `profile`） | `config`、`workflows` の読み込み |
| `uncommitted` | 共有設定の commit | 共有ファイル（`.kaji/config.toml`、`.kaji/manifest.json`、`.kaji/.gitignore`、`.kaji-artifacts/.gitignore`、`.kaji/wf/`、`[paths] skill_dir`、`.claude/agents/`、`.agents/skills/`）に未追跡・未 commit の変更が無い | 未追跡・未 commit の変更がある | — | `git` |
| `agents-md` | 文書の入口 | repo の root に `AGENTS.md` がある | 無い（`CLAUDE.md` があれば skill はそれを使うことも示し、`develop` / `test` / `commit` / `worktree` の手順を書くよう案内する） | — | `git` |

- 依存先が NG の項目は、実行せずに NG とし、理由を「前提の `<ID>` が NG のため確認できない」にする（OK / WARN / NG 以外の状態は作らない）
- 各項目の中で想定外の例外が起きても、その項目を NG（理由に例外の種類と要約）にして次の項目へ進む
- 外部コマンドには時間制限を付ける（`gh` は 1 回 30 秒）。時間切れは NG（確認できない）

**標準出力の形**（1 項目 1〜3 行。行頭は固定の状態語）

```
kaji doctor: /path/to/repo
[OK]   git        Git repository at /path/to/repo
[NG]   gh-auth    gh is not authenticated for github.com (or the check could not reach GitHub)
       next: gh auth login
[NG]   labels     cannot check labels: prerequisite gh-auth is NG
       next: fix gh-auth, then run kaji doctor again
[WARN] agents-md  AGENTS.md not found
       next: add AGENTS.md with develop / test / commit / worktree procedures (see docs/guides/adopting-kaji.md)
...
Summary: 7 OK, 1 WARN, 2 NG
```

- 各項目の「次の操作」は実行できるコマンドか、直す場所を示す。ラベル不足は `kaji init --setup-labels`、`profile` 未設定・未定義は `kaji init --profile <候補>`、CLI 不足はインストールか `kaji init --profile <使える候補>`、未 commit は `git add` と commit、未導入（`config.toml` も公式 workflow も無い）は `kaji init`
- 最終行に件数の要約
- 出力は表示用で、行の文言は機械向けの契約にしない（契約は終了値と行頭の状態語）

**秘密値を出さない**

- `gh` の標準出力・標準エラーをそのまま表示しない（`gh auth status` はトークンの一部やアカウント名を出すため）。終了値と、解析した版番号だけを使う
- 環境変数の値（`GH_TOKEN` / `GITHUB_TOKEN` など）は読まず、表示しない
- 設定の値で表示するのは `provider.github.repo` / `git_remote`・プロファイル名・agent 名・パスだけ。設定エラーは `ConfigLoadError` の文言を使う（`config.py` はキーの位置とメッセージから組み立て、入力値を含めない。`[watch] notify_command` などの値は出ない）

**副作用**

- ファイルの作成・変更・削除をしない（`git status` は index の更新を避けるため `--no-optional-locks` で呼ぶ）
- GitHub への書き込みをしない（ラベル作成・Issue 操作なし）。agent CLI を起動しない
- 同梱資材（`kaji_harness.distribution`）を読まない（下記「制約」）

### エラーと終了コード

| 状況 | 終了コード |
|---|---|
| NG が 0 件（WARN は何件でもよい） | `EXIT_OK`（0） |
| NG が 1 件以上（repo の外・設定破損・ネットワーク失敗を含む） | `EXIT_ABORT`（1） |
| 引数の誤り（argparse） | 2（argparse の既定） |

設定が壊れていても、repo の外でも起動し、すべての項目を表示してから終了値を返す。

### 使用例

```bash
# 導入直後（kaji init の後）、初回 run の前に
kaji doctor && kaji run .kaji/wf/official/dev.yaml 123

# starter 由来の repo（kaji は dev 依存）
uv run kaji doctor

# AI / CI: 変更なしで前提を判定する
if ! kaji doctor; then echo "fix the NG items above"; fi
```

## 制約・前提条件

- **診断専用**: 書き込み・GitHub への変更・agent 実行をしない（Issue 完了条件 2、重要判断 1）
- **同梱資材を読まない**: ADR 014 の #670 改訂で、同梱データを使うのは導入の処理に限る。doctor は `kaji_harness.distribution` を import せず、`load_bundle()` を呼ばない。starter（manifest なし）の配置は、公式 workflow の検証（参照される skill とリンクの存在）で確かめ、同梱との内容比較はしない
- **`repo_init` の読み取り部品を再利用する**: 必要ラベルの定義（`repo_init/labels.py`）、manifest のモデル（`repo_init/manifest.py`）、git の読み取り（`repo_init/git.py`）、remote URL の解析（`repo_init/remotes.py`）は init と同じものを使い、二重に持たない。`repo_init/shared.py`（同梱資材を読む）は import しない。現在 `tests/test_layer_imports.py::TestDistributionIsALeaf` は「`repo_init` を import するのは `commands.init` だけ」を固定しているので、これを「`commands.init` と `kaji_harness.doctor` だけ」に改め、加えて「`kaji_harness.doctor` は `kaji_harness.distribution` と `kaji_harness.repo_init.shared` を import しない」を足す。「distribution を import するのは `repo_init` だけ」は変えない
- **検証の再利用**: workflow の検証は `kaji validate` と同じ関数（`apply_profile` + `preflight_workflow`、全プロファイル）を使い、別の検証を作らない。プロファイルの選択は `select_profile` を使う。gh の最低版は `providers/github.py` の `_MIN_GH_VERSION` / `_GH_VERSION_RE` を公開名にして共有する（二重定義しない）
- **独立性**: 項目は依存関係を明示した固定の順で実行し、1 件の NG や例外で全体を打ち切らない
- **ネットワーク**: `gh auth status` とラベル取得だけがネットワークを使う。失敗・時間切れは NG（成功扱いしない）
- **依存**: `git`（無ければ `git` が NG）、`gh`（無ければ `gh` 系が NG）、`claude` / `codex`（存在確認だけ）
- **対応環境**: Linux / macOS / WSL2（kaji 全体と同じ）

## 方針

### 処理の流れ

```
cmd_doctor(args)
  ctx = DoctorContext(cwd)                   # 各項目の結果をキャッシュ（root, config, workflows, provider）
  results = []
  for check in CHECKS:                       # 固定順。各 check は (id, depends_on, run)
      if any(results[d].status is NG for d in check.depends_on):
          results.append(NG(check.id, f"prerequisite {d} is NG", next=...)); continue
      try: results.append(check.run(ctx))
      except Exception as exc: results.append(NG(check.id, summarize(exc)))
  print_report(results)
  return EXIT_ABORT if any NG else EXIT_OK
```

- `ctx` は git root、`KajiConfig`、読み込んだ公式 workflow、`GitHubProvider` を一度だけ作って項目間で共有する（失敗したら作った項目が NG を返し、依存する項目は上の規則で NG）
- `gh` の版・認証は `GitHubProvider` の `_run_gh` を通さずに直接 `subprocess.run`（時間制限つき）で呼ぶ（`_run_gh` は `gh` 不在で例外を出し、版の不足で止まるため、項目ごとに結果を分けられない）。ラベルの全件取得は `GitHubProvider.list_labels_all()` を使う
- ラベルの対象 repo は `provider.github.repo`（overlay を含めた `KajiConfig` の値。init と違い書き込まないので、実行時に使われる値を診断する）
- 選択中の agent: `select_profile(None, config.execution.profile, ...)` で選び、各公式 workflow に `apply_profile` した結果の step の `agent` を集める（tier を使わない step の明示 `agent` も含む）。未選択のプロファイルの agent は要求しない

### 追加・変更するモジュール（名前と責務のみ）

| モジュール | 責務 |
|---|---|
| `kaji_harness/doctor/`（新規パッケージ） | 診断項目の定義と実行。結果のモデル（`CheckResult`: id・status・reason・next_steps）。読み取りだけ |
| `doctor/checks.py` | 各項目の判定（git / config / remote / gh / gh-auth / labels / workflows / manifest / agents / uncommitted / agents-md） |
| `doctor/runner.py` | 依存関係つきの順次実行、例外の NG 化、`DoctorContext` |
| `kaji_harness/commands/doctor.py`（新規） | `kaji doctor` の表示と終了コード |
| `kaji_harness/commands/parser.py`（変更） | `doctor` サブコマンドと `--help`（診断専用・終了値・初回 run 前の利用） |
| `kaji_harness/commands/main.py`（変更） | `doctor` を `cmd_doctor` へ渡す（設定を事前に読まない） |
| `kaji_harness/providers/github.py`（変更） | `_MIN_GH_VERSION` / `_GH_VERSION_RE` を doctor から使える公開名にする（挙動は変えない） |
| `kaji_harness/repo_init/git.py`（変更の可能性） | 未 commit の判定に使う `status --porcelain`（`--no-optional-locks`）の読み取り関数を足す |
| `tests/test_layer_imports.py`（変更） | `kaji_harness.doctor` の層分類（application）、`repo_init` の import 元を `commands.init` と `doctor` に、`doctor` が distribution と `repo_init.shared` を import しないことを固定 |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 診断専用・表示・終了値 | OK / WARN / NG と対処方法を表示。NG があれば非0、警告だけなら 0。ラベル修復は `kaji init --setup-labels` に委ねる | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | 状態語を行頭に固定し、NG → `EXIT_ABORT`（1）、それ以外 → 0。ラベル不足の次の操作を `kaji init --setup-labels` にした |
| NG と WARN の割り当て | 必須条件の不足は NG。AGENTS.md 不在・配布版のずれ・未 commit の共有設定は WARN。starter に manifest が無いだけでは失敗させない。未選択の agent は要求しない | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | 項目表のとおり。「配布版のずれ」は manifest の `kaji_version` と実行中の版の不一致・記録と内容の違いとし、manifest なしは OK（比較しない） |
| 検査対象 | Git、GitHub remote、gh の最低版 2.50.0 と認証、必要ラベル、公式 YAML と skill の配置・参照、設定の妥当性、全プロファイルの tier 網羅、選択中の agent CLI。ネットワーク失敗を成功扱いしない | Issue 完了条件 1、README.md の前提（gh 2.50.0） | 11 項目に分け、依存関係を明示した |
| 副作用・秘密値 | 外部書き込み・ファイル変更・agent 実行なし。秘密値を出さない。設定破損でも起動 | Issue 完了条件 2 | `git --no-optional-locks`、gh の出力を表示しない、`ConfigLoadError` 文言だけを表示、CLI 入口で設定を読まない |
| 依存先が NG の項目も NG と表示する | 第 4 の状態（SKIP）を作らない | AI 仮定（種別 2）。根拠: 人の決定は 3 状態。確認できないものを OK にすると「ネットワーク失敗を成功扱いしない」に反する。review-design で確認 | 理由に「前提の `<ID>` が NG」を書き、次の操作は前提の修正 |
| `gh` の版を解析できないときは WARN | 独自ビルドなどを NG にしない | AI 仮定（種別 2）。根拠: 既存の `GitHubProvider._ensure_gh_version` は解析不能を fail-open にしている。doctor だけ NG にすると run は通るのに doctor が失敗する。review-design で確認 | 「版を確認できない」と表示 |
| 必要ラベルの集合 | `kaji init` と同じ（`type:*` 8 個 + `[incident]` の 3 個）。不足は NG | AI 仮定（種別 2）。根拠: #584 設計で「必要ラベル」として定義済みの集合を共有し、doctor と init で判定がずれないようにする。不足は skill の Issue 作成・incident 起票を失敗させる必須条件なので NG。review-design で確認 | `repo_init.labels.required_labels` を再利用 |
| `repo_init` の import 境界を doctor に広げる | `repo_init` の読み取り部品（labels・manifest・git・remotes）を doctor から使う。distribution と `repo_init.shared` は使わない | AI 仮定（種別 2）。根拠: ADR 014（#670 改訂）が禁じるのは validate・run・再開による同梱雛形の暗黙参照で、`commands.init` だけが `repo_init` を import する規則は #584 設計で distribution を守るために置いた内部境界。doctor は同梱データを読まないので ADR の範囲は変えない。内部のテストと文書だけの変更で安く戻せる。review-design で確認 | `test_layer_imports.py` の規則を「import 元は `commands.init` と `doctor`」「doctor は distribution と `repo_init.shared` を import しない」に改める |
| starter の配置検査に同梱データを使わない | 公式 workflow の検証（skill とリンクの存在）で配置を確かめ、同梱との内容比較はしない | AI 仮定（種別 2）。根拠: ADR 014 の境界を広げずに済み、「starter に manifest がないだけでは失敗させない」と両立する。内容のずれの検査は manifest がある repo だけ。review-design で確認 | `manifest` 項目は manifest なしで OK |
| 対象 repo とラベルの対象 | 対象 repo は `git rev-parse --show-toplevel`。ラベルの対象は overlay を含めた `provider.github.repo` | AI 仮定（種別 2）。根拠: init と同じ root の決め方で入れ子 repo の誤検出を避ける。ラベルは実行時に使われる repo を診断するのが目的。review-design で確認 | `remote` 項目で `repo` と remote の一致も確かめる |
| 引数なし | `--json` などは足さない | AI 仮定（種別 2）。根拠: Issue の決定は表示と終了値まで。後から追加しても互換を壊さない。review-design で確認 | 代替案の表に記録 |

未決の一方向ドアは無い: 公開 CLI の振る舞いのうち、診断専用であること・状態の語彙・終了値の規則・NG と WARN の割り当て・ラベル修復の委任は Issue の重要判断で人が決めている。追加した細部（項目の分割、依存の扱い、終了値の番号、import 境界の拡張）は未リリースの新コマンドと内部テストの範囲で、安く直せる。

## テスト戦略

### 変更タイプ

- 実行時コード変更（新しい CLI サブコマンド、新パッケージ、provider の定数の公開、層テストの変更）

### 実行時コード変更の場合

#### Small テスト

- 依存関係つきの実行: 依存先が NG の項目が実行されずに NG になり理由に前提の ID が入ること、独立した項目は前の NG・例外のあとも実行されること、項目内の例外が NG になること
- 終了値の算出: NG 0 件（WARN あり・なし）で 0、NG 1 件以上で 1
- gh の版判定: 2.50.0 ちょうど・未満・以上、解析できない出力（WARN）、非0 終了（NG）
- remote と `provider.github.repo` の一致: 大文字小文字の違い、プレースホルダー `<owner>/<repo>`、GitHub でない URL
- 必要ラベルの不足判定: 全件ある・一部不足・全件取得失敗（NG、不足を断定しない）
- manifest 比較: 一致、内容違い（WARN）、ファイル・リンクの欠落（NG）、`kaji_version` 違い（WARN）、manifest なし（OK）、壊れた manifest（NG）
- 選択中の agent の算出: `claude-only` で `codex` を要求しない、`default` で両方、未定義の `profile` で NG
- 秘密値: `gh auth status` の出力（トークン片を含むスタブ）が表示に現れないこと
- import 境界（`tests/test_layer_imports.py`）: `repo_init` の import 元が `commands.init` と `doctor` だけ、`doctor` が distribution と `repo_init.shared` を import しない、distribution の import 元は `repo_init` だけのまま

#### Medium テスト

`outside_project_tmp_path` に実 git の repo を作り、PATH にスタブの `gh`（版・認証・ラベル取得に応答し、呼び出しを記録する）を置いて `cmd_doctor` を呼ぶ。`claude` / `codex` は PATH 上のスタブの有無で切り替える。

- **正常**: init 相当の導入を commit 済み、ラベル全件あり、認証済み、選択 CLI あり → すべて OK、終了値 0
- **警告のみ**: AGENTS.md なし・共有ファイル未 commit・manifest の記録と内容違い → WARN だけ、終了値 0、AGENTS.md の案内が出ること
- **複数 NG**: `gh` 未認証（スタブが非0）・ラベル取得失敗（通信失敗の模擬）・`config.toml` 破損を同時に起こし、各項目が NG と次の操作を示し、独立した項目（`git`・`agents-md`・`uncommitted`・`gh`）は実行されて表示されること、終了値 1
- **starter**: manifest なし・同梱資材を読まない（`load_bundle` を呼ぶと失敗するよう差し替えても結果が変わらない）・公式 workflow と skill とリンクあり → `manifest` は OK、全体の判定は他の項目どおり。プレースホルダーの `repo` では `remote` が NG
- **片方の CLI だけ**: `claude-only` を選び `claude` だけを PATH に置く → `agents` OK。`default` を選ぶと `codex` 不足で NG
- 設定破損・repo の外でも起動し、全項目を表示して 1 を返すこと
- 副作用なし: 実行前後でツリー全体（`.git/index` を含む）のバイト列・mtime のスナップショットが一致し、スタブ `gh` の呼び出しに書き込み系（`label create`、`issue`、`api -X POST` など）が無いこと
- 全プロファイルの tier 網羅: あるプロファイルから tier を消すと `workflows` が NG になり、プロファイル名が理由に出ること

#### Large テスト

`large_local`（ネットワークなし）。`tests/test_distribution_large_local.py` と同じ手順（wheel を build して `uv venv` に `--offline` インストール）の kaji をサブプロセスで実行する。

- 新しい git repo（`origin` は GitHub の HTTPS URL）で、PATH にスタブの `gh`・`claude`・`codex` を置き、`kaji init --profile default --setup-labels` → commit → `kaji doctor` が終了値 0 で全項目 OK
- 同じ repo でスタブの `gh` を未認証にすると `kaji doctor` が終了値 1 で `gh-auth` と `labels` が NG
- `kaji doctor --help` に診断専用であることと終了値の規則が書かれていること
- 外部サービスや課金は使わない（`gh` / `claude` / `codex` はスタブ。agent は起動しない）

### 長時間 acceptance の配置

なし。根拠: 入れ子の `kaji run`、外部エージェントを含む dogfooding、修正ごとの新環境での受け入れ繰り返しを含まない。最も重い Large テストは wheel の build とインストールで、既存の `test_distribution_large_local.py`（`timeout=600` のサブプロセス）と同じ規模であり、配置先の implement step のタイムアウト（公式 `dev.yaml` の 6000 秒）の 25%（1500 秒）を超える単一の検証にはならない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/guides/adopting-kaji.md（英語） | あり | 完了条件 4。初回 run 前に `kaji doctor` を実行する手順、状態と終了値、主な NG の直し方 |
| docs/guides/python-starter.md（英語） | あり | 完了条件 4。§ 1 の初回 run の前に `uv run kaji doctor` を足し、§ 7 Troubleshooting から参照する |
| docs/guides/python-starter.ja.md | あり | 英語版と対になる既存の日本語版。手順の番号と内容がずれないよう同じ変更を入れる |
| docs/README.md | あり | Adopting kaji の説明に doctor を追記する |
| docs/ARCHITECTURE.md | あり | モジュール一覧に `kaji_harness/doctor/` と `commands/doctor.py` を足し、`repo_init/` の「imported only by commands/init.py」を改める |
| docs/dev/distribution.md（と .ja.md） | あり | 「only `kaji_harness/commands/init.py` imports `repo_init/`」の記述を改める（doctor は同梱データを読まないことも書く） |
| docs/cli-guides/ | なし | 利用手順は docs/guides/ に置き、`--help` と相互に参照する |
| docs/reference/configuration.md | なし | 設定の仕様は変わらない |
| docs/adr/ | なし | 新しい技術選定は無い。同梱データを読まないので ADR 014 の範囲は変わらない |
| docs/dev/ のワークフロー・テスト規約 | なし | 開発ワークフローとテスト規約は変わらない |
| README.md | なし | Quick start の書き換えは #672 の範囲（#584「分割後の担当」） |
| AGENTS.md | なし | kaji 自身の開発規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #671 本文 | https://github.com/apokamo/kaji/issues/671 | 完了条件 1〜6、重要判断 1〜3（診断専用、OK / WARN / NG、NG で非0・警告だけなら 0、ラベル修復は `kaji init --setup-labels`、AGENTS.md 不在・配布版のずれ・未 commit は WARN、starter の manifest なしは失敗させない、未選択 agent は要求しない） |
| Issue #584 設計（init） | draft/design/issue-584-feat-repo-kaji-init-github.md | 必要ラベルの集合、manifest のスキーマ、root の決め方、`config.local.toml` の追跡・ignore の前提、「分割後の担当」で starter ガイドの更新は #671 |
| README.md | README.md:66 | 「`gh` 2.50.0 or newer, authenticated」 |
| GitHub mode guide | docs/cli-guides/github-mode.md § 1.1 | `gh` は PATH にあり version >= 2.50.0 |
| gh の最低版の実装 | kaji_harness/providers/github.py（`_MIN_GH_VERSION`、`_detect_gh_version`、`_ensure_gh_version`） | 最低版 (2, 50, 0)、`gh version X.Y.Z` の解析、解析不能は fail-open |
| ラベルの全件取得 | kaji_harness/providers/github.py（`list_labels_all`）、kaji_harness/repo_init/labels.py | 全件取得の失敗は「確認できない」で不足を断定しない |
| ADR 014 | docs/adr/014-workflow-step-tier-profiles.md § 改訂（Issue #670） | 雛形を使うのは導入の処理に限り、validate・run・再開は暗黙に参照しない。境界は `tests/test_layer_imports.py` で固定 |
| 層テスト | tests/test_layer_imports.py（`TestDistributionIsALeaf`） | 現状「distribution の import 元は `repo_init` だけ」「`repo_init` の import 元は `commands.init` だけ」 |
| validate の検証 | kaji_harness/commands/validate.py（`_profile_selections`、`apply_profile` + `preflight_workflow`） | `--profile` なしでは全プロファイルを検証する |
| preflight | kaji_harness/preflight.py | skill の存在・frontmatter、Codex 用 `.agents/skills` の解決を検証 |
| プロファイル選択 | kaji_harness/profiles.py（`select_profile`） | 優先順位 cli > config.local > config > `default`、未定義は `WorkflowValidationError` |
| agent の実行ファイル名 | kaji_harness/agents.py（`AGENT_CAPABILITIES`） | `claude` / `codex` の `binary` |
| 設定の読み込みとエラー | kaji_harness/config.py（`KajiConfig._load`、`_parse_incident` / `_parse_watch`）、kaji_harness/errors.py（`ConfigLoadError`） | pydantic のエラーはキーの位置とメッセージだけで組み立て、入力値を含めない |
| manifest | kaji_harness/repo_init/manifest.py | `schema` / `kaji_version` / `files`（path・sha256）/ `links` |
| 終了コード | kaji_harness/commands/exit_codes.py | `EXIT_OK` = 0、`EXIT_ABORT` = 1 |
| starter ガイド | docs/guides/python-starter.md § 1・§ 2.3・§ 7 | 初回 run 前の commit、`gh auth status`、ラベルはテンプレートで複製されない、プレースホルダーの `repo` |
| 文書の入口の規則 | .claude/skills/_shared/project-procedures.md § Where to look | 入口は `AGENTS.md`、無ければ `CLAUDE.md` |
| gh auth status | https://cli.github.com/manual/gh_auth_status | 認証状態を確認し、問題があれば非0で終わる |
| git の optional locks | https://git-scm.com/docs/git#Documentation/git.txt---no-optional-locks | `--no-optional-locks` は `git status` の index 更新などの任意のロックを取らない |
| テスト規約 | docs/dev/testing-convention.md | S/M/L の定義、`large_local`、`outside_project_tmp_path` |
| 既存の Large 手順 | tests/test_distribution_large_local.py | ネットワークなしの wheel build とインストール |

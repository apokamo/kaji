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
| 外部コマンド（読み取りだけ） | `git`（`rev-parse` / `remote` / `remote get-url` / `ls-files` / `check-ignore` / `--no-optional-locks status --porcelain --untracked-files=all`。利用者の `status.showUntrackedFiles` に左右されない）、`gh`（`--version`、`auth token --help`（`--no-refresh` の有無を調べるだけ）、`auth token --hostname github.com [--no-refresh]`（保存済みトークンの読み出し。表示しない）、以後は読み出したトークンを環境変数 `GH_TOKEN` で渡して `api --method GET --hostname github.com repos/<owner>/<repo>`（認証と repo への到達の確認）と `api --method GET --hostname github.com --paginate --slurp repos/<owner>/<repo>/labels?per_page=100`。API のホストはトークンを読み出したホストに固定し、利用者の `GH_HOST` を使わない）。`gh auth status` は使わない（下記「認証確認で資格情報を変えない」）。すべて doctor 自身の時間制限つき呼び出し口から起動する（下記「時間制限」）。agent CLI は `shutil.which` で PATH を調べるだけで起動しない |

### 出力

**診断項目**（上から順に実行する。ある項目が NG でも、それに依存しない項目は続けて実行する）

| ID | 項目 | OK | WARN | NG | 依存 |
|---|---|---|---|---|---|
| `git` | Git | `git` が PATH にあり、カレントが repo の中 | — | `git` が無い / repo の外 | — |
| `config` | 設定の妥当性 | `KajiConfig` で `.kaji/config.toml`（+ overlay）を読める。`config.local.toml` は無い、通常ファイル、または読める通常ファイルを指すシンボリックリンク（`kaji issue start` が worktree に作る overlay リンク）で、Git に追跡されておらず無視されている | `config.local.toml` が壊れたリンク（リンク先が存在しない。実行時は `is_file()` が偽で overlay が黙って無視され、個人のプロファイルが効かない）/ Git に追跡されている・無視されていない（個人設定が共有される恐れ。run は動く） | `config.toml` が無い / 読めない（`ConfigLoadError`。overlay の TOML 破損を含む）/ `config.toml` または `config.local.toml`（通常ファイル、またはリンク先が存在するリンク）を開けない（権限エラーなどの `OSError`。`_read_overlay` は `TOMLDecodeError` しか捕まえないので run の設定読み込みも失敗する） | `git` |
| `remote` | GitHub remote | 実効設定（overlay 後）の `git_remote` の remote が GitHub を指し、その `owner/repo` が実効設定の `provider.github.repo` と一致（大文字小文字を区別しない） | 実効設定の `repo` が共有設定（`config.toml` だけ）の `repo` と違う（両方を表示。`kaji init --setup-labels` は共有設定の repo だけを扱うため） | remote が無い・GitHub でない・`repo` と不一致（starter のプレースホルダーを含む） | `git`、`config` |
| `gh` | gh の版 | PATH にあり、`gh --version` が 2.50.0 以上 | 版を解析できない（独自ビルド等。provider の fail-open と同じ扱い） | 無い / 2.50.0 未満 / 起動失敗・時間切れ | — |
| `gh-auth` | gh の認証と repo への到達 | 保存済みトークンを更新なしで読み出せ（`auth token`）、そのトークンを `GH_TOKEN` で渡した `gh api --method GET repos/<実効 repo>` が 0 | — | トークンを読み出せない（未ログイン）/ API が非0（期限切れ・権限なし・通信失敗。終了値だけで判定し、確認できないものを含めて NG）/ 時間切れ | `gh`、`config` |
| `labels` | 必要ラベル（実効 repo） | 必要ラベル（`type:*` 8 個 + `[incident]` の 3 個）がすべて実効 repo にある | — | 不足あり / 全件を取得できない（非0・JSON 不正・時間切れ。一部ページだけの結果で判定しない） | `config`、`gh-auth` |
| `workflows` | 公式 workflow と skill の配置・参照、全プロファイルの tier 網羅 | `.kaji/wf/official/*.yaml` が 1 つ以上あり、各 workflow が全プロファイルで `kaji validate` と同じ検証（`apply_profile` + `preflight_workflow`）を通る | preflight の警告だけ | workflow が 0 件 / いずれかの検証エラー（skill の欠落、Codex 用 `.agents/skills` リンクの欠落、tier の未定義など） | `config` |
| `manifest` | 配布資材の記録との一致 | manifest があり、記録された全ファイルが SHA-256 一致・全リンクが記録どおり、`kaji_version` が実行中の kaji と同じ。または manifest が無い（starter 由来として扱い、比較しない） | 記録と内容が違うファイル（編集済み）、`kaji_version` と実行中の kaji の版が違う（配布版のずれ） | manifest が壊れている（`ManifestError`）、記録されたファイル・リンクが無い・種類が違う | `git` |
| `agents` | 選択中の agent CLI | 選択中のプロファイル（`select_profile` と同じ優先順位）で解決した公式 workflow の各 step のうち agent を起動するもの（`runner._dispatch_kind` と同じく、`exec` の step と `exec_script` を宣言した skill の step は `agent` や tier の束縛が残っていても除く。skill を読めない step は除かず、その報告は `workflows` に任せる）の `agent` について、`AGENT_CAPABILITIES[agent].binary` が PATH にある | — | いずれかが無い / プロファイルを選べない（未定義の `profile`） | `config`、`workflows` の読み込み |
| `uncommitted` | 共有設定の commit | 共有ファイル（`.kaji/config.toml`、`.kaji/manifest.json`、`.kaji/.gitignore`、`.kaji-artifacts/.gitignore`、`.kaji/wf/`、`[paths] skill_dir`、`.claude/agents/`、`.agents/skills/`）に未追跡・未 commit の変更が無い | 未追跡・未 commit の変更がある | — | `git` |
| `agents-md` | 文書の入口 | repo の root に `AGENTS.md` がある | 無い（`CLAUDE.md` があれば skill はそれを使うことも示し、`develop` / `test` / `commit` / `worktree` の手順を書くよう案内する） | — | `git` |

- 依存先が NG の項目は、実行せずに NG とし、理由を「前提の `<ID>` が NG のため確認できない」にする（OK / WARN / NG 以外の状態は作らない）
- 各項目の中で想定外の例外が起きても、その項目を NG（理由は例外のクラス名だけ。メッセージは表示しない）にして次の項目へ進む

**時間制限**

- doctor が起動する外部コマンドは、すべて doctor の呼び出し口（`doctor/proc.py`: 引数の列、時間制限、`capture_output`、`check=False`）を通す。制限は `gh` が 1 回 30 秒、`git` が 1 回 10 秒。時間切れ（`subprocess.TimeoutExpired`）と起動失敗（`OSError`）は「確認できない」として NG にし、後続の項目へ進む
- 時間制限の無い既存の呼び出し口は doctor から使わない: `GitHubProvider`（`_run_gh` と `_detect_gh_version` に timeout が無い）と `repo_init/git.py` の `_git`。ラベルの全件取得は `list_labels_all()` と同じ引数（`api --paginate --slurp repos/<repo>/labels?per_page=100`）を doctor の呼び出し口で実行し、非0・JSON 不正・名前の無い要素・時間切れのどれでも全体を NG とする（一部ページの結果で不足を判定しない）
- 再利用するのは副作用も外部呼び出しも無い純粋な部品だけ: `repo_init.labels.required_labels` / `missing_labels`、`repo_init.remotes.parse_github_remote_url`、`repo_init.manifest.parse_manifest` / `MANIFEST_PATH`、`providers.github` の最低版の定数。既存モジュールの呼び出し口に timeout を足す改修はしない（doctor の中で閉じる）
- 全体の最長時間は外部呼び出しの回数 × 制限で上限が決まる（`gh` 5 回（`--version`、`auth token --help`、`auth token`、`api` 2 回）+ `git` 十数回）

**次の操作と対象 repo**

- 診断対象は実効設定（overlay 後）の `provider.github.repo`（実行時に kaji が使う repo）。共有設定（`config.toml` だけを `tomllib` で読んだ値）と違うときは、`remote` 項目の WARN と `labels` 項目の理由に両方の repo を表示する
- ラベル不足の次の操作:
  - 実効 repo = 共有 repo: `kaji init --setup-labels`（人の決定どおり init に委ねる）
  - 実効 repo ≠ 共有 repo: `kaji init --setup-labels` は共有 repo を対象にし、診断した repo の不足を解消しないので、修復として案内しない。代わりに「`.kaji/config.local.toml` の `[provider.github]` 表の `repo` キー（`config.py` が `[provider]` の下の `github` 表を共有設定へ重ね、その `repo` を実効値にする）を外して共有設定にそろえてから `kaji init --setup-labels` を実行する」ことを示し、overlay の repo を意図して使う場合は不足ラベル名を列挙して、その repo に手で作る必要があることを示す（doctor は作らない）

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

- 各項目の「次の操作」は実行できるコマンドか、直す場所を示す。ラベル不足は上記「次の操作と対象 repo」のとおり、`profile` 未設定・未定義は `kaji init --profile <候補>`、CLI 不足はインストールか `kaji init --profile <使える候補>`、未 commit は `git add` と commit、未導入（`config.toml` も公式 workflow も無い）は `kaji init`
- 最終行に件数の要約
- 出力は表示用で、行の文言は機械向けの契約にしない（契約は終了値と行頭の状態語）

**秘密値を出さない**

doctor の表示（標準出力・標準エラーとも）は、次の「表示してよい構造化情報」だけから組み立てる。例外のメッセージ（`str(exc)`）、子プロセスの標準出力・標準エラー、設定やファイルの入力値は、どの経路でも表示しない。

| 経路 | 表示してよいもの | 表示しないもの |
|---|---|---|
| 設定（`ConfigLoadError`） | 失敗したファイルの repo 相対パス（`config.toml` / `config.local.toml`）、例外のクラス名、原因が `tomllib.TOMLDecodeError` なら行・列、原因が pydantic の `ValidationError` ならエラー位置（`loc`）だけ。次の操作は「ファイルを開いて直す」と `kaji validate .kaji/wf/official/dev.yaml`（詳細は利用者が自分で見る） | `ConfigLoadError.reason`（`config.py:583,609,727` などは不正な入力値をそのまま含む）、pydantic の `msg` / `input` |
| `gh` | 起動できたか、終了値、時間切れ、`gh --version` から解析した版番号、ラベル一覧の JSON から取り出したラベル名 | `gh` の標準出力・標準エラー（`GitHubProviderError` が埋め込む内容を含む）、トークン |
| `git` | 終了値、時間切れ、doctor が解析した remote 名・`owner/repo`・パス | `git` の標準エラー、remote URL そのもの（認証情報を含む HTTPS URL があり得るため `owner/repo` だけを表示） |
| manifest（`ManifestError`） | `.kaji/manifest.json` のパス、例外のクラス名、原因が pydantic なら `loc` | 例外メッセージ、pydantic の `input` |
| workflow の検証（`apply_profile` / `preflight_workflow` のエラー・警告） | workflow ファイルの repo 相対パス、プロファイル名（`config.toml` の表の名前）、エラー件数・警告件数。次の操作は `kaji validate <workflow のパス>`（詳細は利用者が自分の端末で見る） | エラー文・警告文そのもの（`preflight.py:83-87` は `SkillFrontmatterError` を文字列化して入れ、`skill.py:97-120` は不正な `exec_script` の値や YAML パーサーの生メッセージを含むため） |
| 想定外の例外 | 例外のクラス名 | メッセージ・traceback |
| 環境変数 | 読まない（`GH_TOKEN` / `GITHUB_TOKEN` など） | 値 |

- 設定の値で表示するのは `provider.github.repo` / `git_remote`・プロファイル名・agent 名・パスだけ
- 表示の組み立ては `CheckResult` の構造化フィールド（id・status・reason・next_steps）だけで行い、各 check は例外を文字列化して `reason` に入れない

**認証確認で資格情報を変えない**

- `gh auth status` は使わない。公式マニュアルのとおり、更新可能なトークンが期限切れ・期限間近だと既定で更新するため（資格情報の変更 = 書き込み）
- 保存済みの資格情報のまま `gh api` を呼ぶ方式も取らない。現行の gh（v2.107.0、trunk）の `api` は `RefreshingConfig` を HTTP クライアントに渡し、認証ヘッダーの付与で `ActiveTokenWithRefresh` を呼ぶので、GET でも期限間近の更新可能な資格情報を更新・永続化し得る
- 方式（2 段階）:
  1. **更新なしでトークンを読み出す**: `gh auth token --help` の出力に `--no-refresh` があれば `gh auth token --hostname github.com --no-refresh`、無ければ `gh auth token --hostname github.com`。`--no-refresh` が無い gh（最低版 2.50.0 を含む）は、`auth token` にも `api` にも更新処理を持たない（v2.50.0 の `pkg/cmd/auth/token/token.go` と `pkg/cmd/api/api.go` に refresh の処理が無い。現行版では更新処理と `--no-refresh` が同じ変更で `auth token` に入っている）。版番号ではなくフラグの有無で判定するので、最低版でも現行版でも同じ呼び出し口で動く。`auth token --help` が非0で終わったときはフラグの有無を判定できないので `gh-auth` を NG とし、`auth token` にも `api` にも進まない
  2. **環境変数のトークンで API を呼ぶ**: 読み出したトークンを子プロセスの環境変数 `GH_TOKEN` にだけ渡し（doctor の環境・ファイルには書かない）、`GH_NO_UPDATE_NOTIFIER=1` と `GH_PROMPT_DISABLED=1` を付けて `gh api --method GET ...` を呼ぶ。gh は環境変数のトークンを最優先で使い（`ActiveToken` は `TokenFromEnvOrConfig` を先に見る）、環境変数のトークンは更新用の情報を持たないので `ActiveTokenWithRefresh` は更新を行わない（`RefreshStatusInapplicable`）。版の更新確認の状態ファイルも書かせない
- 利用者が自分で `GH_TOKEN` / `GITHUB_TOKEN` を設定している場合も、`auth token` がその値を返すので同じ経路になる（doctor は環境変数を直接読まない）
- トークンはメモリ上と子プロセスの環境変数にだけ置き、表示・ログ・例外の文言に入れない
- 失敗時の次の操作: トークンを読み出せなければ `gh auth login`。API が失敗すれば「トークンの期限切れなら `gh auth refresh`（利用者が自分で実行する。doctor は更新しない）、未ログインなら `gh auth login`、権限・通信を確認」
- 失敗時の次の操作は `gh auth login`（未認証・トークン切れ・更新が必要な場合を含む。doctor は更新しない）と、権限・通信の確認

**副作用**

- ファイルの作成・変更・削除をしない（`git status` は index の更新を避けるため `--no-optional-locks` で呼ぶ）
- GitHub への書き込みをしない（ラベル作成・Issue 操作なし。`gh api` は常に `--method GET`）。gh の資格情報・設定を変えない（`gh auth status` / `gh auth refresh` を呼ばず、`auth token` は `--no-refresh` が使えれば付け、API 呼び出しは更新できない環境変数のトークンで行う）。agent CLI を起動しない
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
- **`repo_init` の純粋な部品だけを再利用する**: 必要ラベルの定義（`repo_init/labels.py`）、manifest のモデルと解析（`repo_init/manifest.py`）、remote URL の解析（`repo_init/remotes.py`）は init と同じものを使い、二重に持たない。外部呼び出しを伴う `repo_init/git.py` と、`repo_init/shared.py`（同梱資材を読む）は使わない。現在 `tests/test_layer_imports.py::TestDistributionIsALeaf` は「`repo_init` を import するのは `commands.init` だけ」を固定しているので、これを「`commands.init` と `kaji_harness.doctor` だけ」に改め、加えて「`kaji_harness.doctor` は `kaji_harness.distribution` と `kaji_harness.repo_init.shared` を直接 import しない」を足す。「distribution を import するのは `repo_init` だけ」は変えない
- **直接 import と配布データの不使用は別の検査**: `repo_init/__init__.py` は `shared` を再公開しており、その先で distribution の module を import する。層テストが固定するのは直接の import 辺だけなので、「doctor が配布データを読まない」ことは別に Medium テスト（`load_bundle` を失敗させても結果が変わらない）で固定する。`repo_init/__init__.py` の docstring の「import してよいのは `commands.init` だけ」も doctor を含めて改める
- **検証の再利用**: workflow の検証は `kaji validate` と同じ関数（`apply_profile` + `preflight_workflow`、全プロファイル）を使い、別の検証を作らない。プロファイルの選択は `select_profile` を使う。gh の最低版は `providers/github.py` の `_MIN_GH_VERSION` / `_GH_VERSION_RE` を公開名にして共有する（二重定義しない）
- **独立性**: 項目は依存関係を明示した固定の順で実行し、1 件の NG や例外で全体を打ち切らない
- **ネットワーク**: `gh api --method GET` の 2 回（repo とラベル）だけがネットワークを使う（`auth token` は保存済みの値を読むだけ。`--no-refresh` が無い版には更新処理が無い）。失敗・時間切れは NG（成功扱いしない）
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

- `ctx` は git root、`KajiConfig`（実効設定）、共有設定の `provider.github.repo`、読み込んだ公式 workflow を一度だけ作って項目間で共有する（失敗したら作った項目が NG を返し、依存する項目は上の規則で NG）
- `gh` と `git` はすべて `doctor/proc.py` の時間制限つき呼び出し口で起動する。`GitHubProvider` と `repo_init/git.py` は使わない（時間制限が無く、`GitHubProviderError` が gh の生出力を含むため）
- ラベルの対象 repo は実効設定の `provider.github.repo`（init と違い書き込まないので、実行時に使われる値を診断する）。共有設定と違う場合の案内は「次の操作と対象 repo」のとおり
- `config.local.toml` は `lstat` で種類を見て、リンクなら `os.path.exists`（リンク先の存在）で壊れたリンク（WARN。run と同じく overlay なしで続ける）を分ける。リンク先が存在する場合と通常ファイルの場合は `KajiConfig` の読み込みに任せ、`ConfigLoadError`（TOML 破損など）と `OSError`（権限エラーなど。run の `_read_overlay` も失敗する）はどちらも NG。読めるリンクは OK
- 選択中の agent: `select_profile(None, config.execution.profile, ...)` で選び、各公式 workflow に `apply_profile` した結果の step の `agent` を集める（tier を使わない step の明示 `agent` も含む）。未選択のプロファイルの agent は要求しない

### 追加・変更するモジュール（名前と責務のみ）

| モジュール | 責務 |
|---|---|
| `kaji_harness/doctor/`（新規パッケージ） | 診断項目の定義と実行。結果のモデル（`CheckResult`: id・status・reason・next_steps）。読み取りだけ |
| `doctor/checks.py` | 各項目の判定（git / config / remote / gh / gh-auth / labels / workflows / manifest / agents / uncommitted / agents-md） |
| `doctor/runner.py` | 依存関係つきの順次実行、例外の NG 化（クラス名だけ）、`DoctorContext` |
| `doctor/proc.py` | `gh` / `git` の時間制限つき読み取り呼び出し（結果は終了値・時間切れ・標準出力。標準エラーは表示用に返さない） |
| `doctor/redact.py` | 例外から表示してよい構造化情報（パス・クラス名・行列・`loc`）だけを取り出す |
| `kaji_harness/commands/doctor.py`（新規） | `kaji doctor` の表示と終了コード |
| `kaji_harness/commands/parser.py`（変更） | `doctor` サブコマンドと `--help`（診断専用・終了値・初回 run 前の利用） |
| `kaji_harness/commands/main.py`（変更） | `doctor` を `cmd_doctor` へ渡す（設定を事前に読まない） |
| `kaji_harness/providers/github.py`（変更） | `_MIN_GH_VERSION` / `_GH_VERSION_RE` を doctor から使える公開名にする（挙動は変えない） |
| `kaji_harness/repo_init/__init__.py`（docstring だけ変更） | import してよい相手に doctor を加える |
| `tests/test_layer_imports.py`（変更） | `kaji_harness.doctor` の層分類（application）、`repo_init` の import 元を `commands.init` と `doctor` に、`doctor` が distribution と `repo_init.shared` を直接 import しないことを固定 |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 診断専用・表示・終了値 | OK / WARN / NG と対処方法を表示。NG があれば非0、警告だけなら 0。ラベル修復は `kaji init --setup-labels` に委ねる | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | 状態語を行頭に固定し、NG → `EXIT_ABORT`（1）、それ以外 → 0。ラベル不足の次の操作を `kaji init --setup-labels` にした |
| NG と WARN の割り当て | 必須条件の不足は NG。AGENTS.md 不在・配布版のずれ・未 commit の共有設定は WARN。starter に manifest が無いだけでは失敗させない。未選択の agent は要求しない | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | 項目表のとおり。「配布版のずれ」は manifest の `kaji_version` と実行中の版の不一致・記録と内容の違いとし、manifest なしは OK（比較しない） |
| 検査対象 | Git、GitHub remote、gh の最低版 2.50.0 と認証、必要ラベル、公式 YAML と skill の配置・参照、設定の妥当性、全プロファイルの tier 網羅、選択中の agent CLI。ネットワーク失敗を成功扱いしない | Issue 完了条件 1、README.md の前提（gh 2.50.0） | 11 項目に分け、依存関係を明示した |
| 副作用・秘密値 | 外部書き込み・ファイル変更・agent 実行なし。秘密値を出さない。設定破損でも起動 | Issue 完了条件 2 | `git --no-optional-locks`、`gh api --method GET` だけ、表示してよい構造化情報の表（例外メッセージ・子プロセス出力・入力値・workflow 検証のエラー文は全経路で表示しない）、CLI 入口で設定を読まない |
| 認証確認で資格情報を更新しない | `auth status` も保存済み資格情報での `gh api` も使わず、`auth token`（使えれば `--no-refresh`）で読み出したトークンを `GH_TOKEN` で渡して `gh api --method GET` を呼ぶ | AI 仮定（種別 2）。根拠: gh 公式マニュアル（`auth status` は既定で更新）、現行 gh の `api.go`（`RefreshingConfig`）と `config.go`（`ActiveToken` は環境変数を最優先し更新しない、`ActiveTokenWithRefresh` は更新できる資格情報だけを更新）、現行 `auth token` の `--no-refresh`、v2.50.0 の `auth token` / `api` に更新処理が無いこと。フラグの有無で切り替えるので最低版でも動く。verify-design で確認 | NG の次の操作を「読み出せない → `gh auth login`」「API 失敗 → 利用者が `gh auth refresh` / `gh auth login`」に分けた。テストで呼び出しの引数・環境変数と gh の設定領域の非変更を確かめる |
| 時間制限の適用範囲 | doctor の外部呼び出しはすべて doctor の時間制限つき呼び出し口を通す。既存の `GitHubProvider` / `repo_init/git.py` は使わない | AI 仮定（種別 2）。根拠: 完了条件 2「打ち切らない」を満たすには待ち続けないことが要る。既存の呼び出し口には timeout が無く、改修すると run 側の挙動に影響する。doctor の中で閉じれば安く直せる。review-design / verify-design で確認 | gh 30 秒、git 10 秒。時間切れは NG で後続へ進む |
| ラベルの診断先と修復の案内 | 実効 repo を診断し、共有 repo と違うときは `kaji init --setup-labels` を修復として案内しない | Issue 重要判断 1（修復は init に委ねる）、#584 設計（init のラベル対象は共有設定の repo） | 同じなら init を案内。違えば overlay の `repo` をそろえてから init、または意図した repo なら手で作るラベル名を示す |
| worktree の overlay リンク | 読めるリンクは OK、壊れたリンクと追跡・未 ignore は WARN、TOML 破損は NG | Issue 重要判断 2（必須条件の不足だけを NG）、`kaji issue start` の overlay リンク（`issue_start.py`）、`KajiConfig._read_overlay` はリンクを読む。#584 のリンク拒否は init の書き込み前条件で、読み取りだけの doctor には当てはまらない | 「run が失敗する」もの（TOML 破損、存在するリンク先・通常ファイルの権限エラー）を NG、「run は動くが意図とずれる」もの（リンク先が存在しない壊れたリンク、追跡・未 ignore）を WARN にした。根拠は `config.py:513-519`（`is_file()` が偽なら無視、真なら open し `TOMLDecodeError` だけを捕まえる） |
| 依存先が NG の項目も NG と表示する | 第 4 の状態（SKIP）を作らない | AI 仮定（種別 2）。根拠: 人の決定は 3 状態。確認できないものを OK にすると「ネットワーク失敗を成功扱いしない」に反する。review-design で確認 | 理由に「前提の `<ID>` が NG」を書き、次の操作は前提の修正 |
| `gh` の版を解析できないときは WARN | 独自ビルドなどを NG にしない | AI 仮定（種別 2）。根拠: 既存の `GitHubProvider._ensure_gh_version` は解析不能を fail-open にしている。doctor だけ NG にすると run は通るのに doctor が失敗する。review-design で確認 | 「版を確認できない」と表示 |
| 必要ラベルの集合 | `kaji init` と同じ（`type:*` 8 個 + `[incident]` の 3 個）。不足は NG | AI 仮定（種別 2）。根拠: #584 設計で「必要ラベル」として定義済みの集合を共有し、doctor と init で判定がずれないようにする。不足は skill の Issue 作成・incident 起票を失敗させる必須条件なので NG。review-design で確認 | `repo_init.labels.required_labels` を再利用 |
| `repo_init` の import 境界を doctor に広げる | `repo_init` の純粋な部品（labels・manifest・remotes）を doctor から使う。`git.py`、distribution、`repo_init.shared` は使わない | AI 仮定（種別 2）。根拠: ADR 014（#670 改訂）が禁じるのは validate・run・再開による同梱雛形の暗黙参照で、`commands.init` だけが `repo_init` を import する規則は #584 設計で distribution を守るために置いた内部境界。doctor は同梱データを読まないので ADR の範囲は変えない。内部のテストと文書だけの変更で安く戻せる。review-design で確認 | `test_layer_imports.py` の規則を「import 元は `commands.init` と `doctor`」「doctor は distribution と `repo_init.shared` を直接 import しない」に改める。配布データを読まないことは Medium テストで別に固定する |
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
- 秘密値（偽の秘密値 `SECRET-xyz` を各経路に入れ、標準出力・標準エラーの両方に現れないこと）: `config.toml` の `agent_runner` / `interactive_terminal_backend` / `provider.type` の不正値、`[watch] notify_command`、overlay の TOML 破損行、壊れた manifest の値、スタブ `gh` の標準エラー・標準出力（失敗時）、資格情報入りの remote URL、資格情報入りの URL を書いた `provider.github.repo`（実効設定と `config.toml` の共有 repo の両方）、manifest の `kaji_version`（版の形でない任意の文字列）、メッセージに秘密値を持つ想定外の例外、skill frontmatter の不正な `exec_script: SECRET-xyz`、YAML として壊れた frontmatter に含めた秘密値（preflight のエラー文）、スタブ `gh auth token` が返すトークン。表示されるのはパス・クラス名・`loc`・行列・プロファイル名・件数だけであること
- 時間制限: 呼び出し口が時間切れ・起動失敗を「確認できない」に変換すること。`GitHubProvider` と `repo_init.git` が doctor から呼ばれないこと（import しないことを含む）
- 対象 repo: 共有 = 実効のとき init を案内、共有 A ≠ 実効 B のとき `remote` が WARN、`labels` の次の操作に `kaji init --setup-labels` を単独の修復として出さず、overlay の整合と B の不足ラベル名を示すこと
- `config.local.toml` の分類: 無い / 通常ファイル / 読めるリンク（OK）、リンク先が存在しない壊れたリンク（WARN）、追跡・未 ignore（WARN）、TOML 破損（NG）、リンク先は存在するが開けない（権限エラーの模擬。NG）
- 認証の呼び出し口: `auth token --help` に `--no-refresh` があれば付け、無ければ付けないこと。API 呼び出しの環境変数に `GH_TOKEN`（読み出した値）・`GH_NO_UPDATE_NOTIFIER=1`・`GH_PROMPT_DISABLED=1` があり、親プロセスの環境変数は変えないこと。`auth token --help` が非0なら `gh-auth` が NG で `auth token` / `api` を呼ばないこと。`api` の引数に `--hostname github.com` があり、利用者の `GH_HOST` が別ホストでも変わらないこと。`auth token` が非0なら `gh-auth` が NG で次の操作が `gh auth login`、API が非0なら次の操作に `gh auth refresh` / `gh auth login` を示すこと
- import 境界（`tests/test_layer_imports.py`）: `repo_init` の import 元が `commands.init` と `doctor` だけ、`doctor` が distribution と `repo_init.shared` を import しない、distribution の import 元は `repo_init` だけのまま

#### Medium テスト

`outside_project_tmp_path` に実 git の repo を作り、PATH にスタブの `gh`（版・認証・ラベル取得に応答し、呼び出しを記録する）を置いて `cmd_doctor` を呼ぶ。`claude` / `codex` は PATH 上のスタブの有無で切り替える。

- **正常**: init 相当の導入を commit 済み、ラベル全件あり、認証済み、選択 CLI あり → すべて OK、終了値 0
- **警告のみ**: AGENTS.md なし・共有ファイル未 commit・manifest の記録と内容違い → WARN だけ、終了値 0、AGENTS.md の案内が出ること
- 未追跡の共有ファイル: `git config status.showUntrackedFiles no` を設定した実 repo でも、新しい共有ファイル（`.kaji/config.toml`、skill ディレクトリ配下）が `uncommitted` の WARN になること
- **複数 NG**: `gh` 未認証（スタブが非0）・ラベル取得失敗（通信失敗の模擬）・`config.toml` 破損を同時に起こし、各項目が NG と次の操作を示し、独立した項目（`git`・`agents-md`・`uncommitted`・`gh`）は実行されて表示されること、終了値 1
- **starter**: manifest なし・同梱資材を読まない（`load_bundle` を呼ぶと失敗するよう差し替えても結果が変わらない）・公式 workflow と skill とリンクあり → `manifest` は OK、全体の判定は他の項目どおり。プレースホルダーの `repo` では `remote` が NG
- **片方の CLI だけ**: `claude-only` を選び `claude` だけを PATH に置く → `agents` OK。`default` を選ぶと `codex` 不足で NG
- 設定破損・repo の外でも起動し、全項目を表示して 1 を返すこと
- 副作用なし: 実行前後でツリー全体（`.git/index` を含む）のバイト列・mtime のスナップショットが一致し、スタブ `gh` の呼び出しに書き込み系（`label create`、`issue`、`api -X POST` など）が無いこと
- 全プロファイルの tier 網羅: あるプロファイルから tier を消すと `workflows` が NG になり、プロファイル名が理由に出ること
- 認証確認の副作用なし: `GH_CONFIG_DIR` を一時ディレクトリにし、スタブ `gh` は呼び出しごとに引数と環境変数を記録する。`auth status` / `auth refresh` と、`GH_TOKEN` なしの `api` を受けたら失敗を記録する（保存済み資格情報での API 呼び出し = 更新し得る経路を検出する）。呼び出しが `--version`、`auth token --help`、`auth token`（現行版を模したスタブでは `--no-refresh` 付き）、`GH_TOKEN` 付きの `api --method GET` だけであること、`GH_CONFIG_DIR` の中身（バイト列・mtime）が前後で一致すること。2.50.0 を模したスタブ（`--version` が 2.50.0、`auth token --help` に `--no-refresh` が無く、そのフラグを渡すと失敗する）でも `gh-auth` / `labels` が動くこと
- 時間切れ後の継続: スタブ `gh` の `api` を眠らせ（呼び出し口の制限をテスト用に短くする）、`gh-auth` が NG になった後も `manifest`・`agents`・`uncommitted`・`agents-md` が表示され、要約行と終了値 1 まで到達すること。ラベル取得だけを眠らせた場合も同じで、ラベル不足を断定しないこと
- 共有 A ≠ 実効 B: overlay の `[provider.github] repo` に B を書き、remote を B にした repo で B のラベルが不足するとき、`labels` の次の操作が init を修復として示さず、`[provider.github]` の `repo` を外す案内を示し、スタブ `gh` のラベル取得が B に対してだけ行われること。案内どおり overlay から `[provider.github] repo` を外して再実行すると、`remote` の WARN が消え、ラベルの対象が A になり、次の操作が `kaji init --setup-labels` になること
- workflow 検証のエラー: skill の frontmatter に不正な `exec_script: SECRET-xyz` を入れた repo で、`workflows` が NG、理由が workflow のパス・プロファイル名・件数で、次の操作が `kaji validate <パス>` であり、`SECRET-xyz` が標準出力・標準エラーに出ないこと
- 読めない overlay: `config.local.toml` を権限 `000` の通常ファイルへのリンクにした worktree（root では権限が効かないので、その場合は skip せず読み込みを差し替えて `PermissionError` を起こす）で、`config` が NG、依存する `remote`・`labels`・`workflows`・`agents` が前提 NG、独立した `git`・`gh`・`manifest`・`uncommitted`・`agents-md` が表示され、終了値 1 に到達すること
- 標準の worktree: `kaji issue start` と同じく `.kaji/config.local.toml` を main の overlay へのリンクにした worktree で、`config` が OK、依存する `remote`・`labels`・`workflows`・`agents` が連鎖して NG にならないこと。リンク先を消すと `config` が WARN（他は実効設定どおり）になること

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
| ラベルの全件取得 | kaji_harness/providers/github.py（`list_labels_all`）、kaji_harness/repo_init/labels.py | `api --paginate --slurp repos/<repo>/labels?per_page=100` で全件を取り、失敗したら「確認できない」で不足を断定しない。doctor は同じ引数を自分の時間制限つき呼び出し口で実行する |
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
| gh auth status | https://cli.github.com/manual/gh_auth_status | 認証の問題で非0になるが、更新可能なトークンが期限切れ・期限間近だと既定で更新する。だから doctor では使わない |
| gh v2.50.0 の auth status 実装 | https://github.com/cli/cli/blob/v2.50.0/pkg/cmd/auth/status/status.go | 最低版には `--no-refresh` が無い。版ごとにフラグを切り替える方式を取らない理由 |
| gh api | https://cli.github.com/manual/gh_api | `--method` で HTTP メソッドを指定し、`--paginate` / `--slurp` で全ページを 1 つの配列で受け取る |
| worktree の overlay リンク | kaji_harness/issue_start.py:713-717、.claude/skills/kaji-issue-start/SKILL.md Step 4、kaji_harness/config.py（`_read_overlay`） | start は `config.local.toml` を main の overlay へのリンクにする。設定の読み込みはリンク越しに読み、壊れたリンクは「無い」として黙って無視する |
| 例外への入力値・生出力の埋め込み | kaji_harness/config.py:583,609,727、kaji_harness/providers/github.py:207-213（`_gh_json_slurp`）、kaji_harness/preflight.py:83-87、kaji_harness/skill.py:97-120 | 設定エラーの一部は不正な入力値を含み、`GitHubProviderError` は gh の標準エラー・標準出力を含み、preflight のエラー文は skill frontmatter の値や YAML パーサーの生メッセージを含む。doctor はどれも表示しない |
| 設定の階層 | kaji_harness/config.py:513-519（`_read_overlay`）、697-707・730-735（`_parse_provider`） | overlay は `is_file()` が偽なら無視し、真なら open する（`TOMLDecodeError` だけを捕まえる）。`[provider]` の下の `github` 表を重ね、その `repo` を実効値にする |
| gh の資格情報の更新（現行） | https://github.com/cli/cli/blob/402901daf95f1035868ff9b3ca73ed4e5a9c9e5c/pkg/cmd/api/api.go 、https://github.com/cli/cli/blob/402901daf95f1035868ff9b3ca73ed4e5a9c9e5c/api/http_client.go 、https://github.com/cli/cli/blob/402901daf95f1035868ff9b3ca73ed4e5a9c9e5c/internal/config/config.go | `api` は `RefreshingConfig` を渡し、認証ヘッダーで `ActiveTokenWithRefresh` を呼ぶ。`ActiveToken` は環境変数・設定のトークンを先に返し更新しない。`ActiveTokenWithRefresh` は更新できない資格情報をそのまま返す |
| gh auth token | https://github.com/cli/cli/blob/402901daf95f1035868ff9b3ca73ed4e5a9c9e5c/pkg/cmd/auth/token/token.go 、https://github.com/cli/cli/blob/v2.50.0/pkg/cmd/auth/token/token.go 、https://github.com/cli/cli/blob/v2.50.0/pkg/cmd/api/api.go | 現行は既定で更新し `--no-refresh` で止められる。v2.50.0 の `auth token` と `api` には更新処理も `--no-refresh` も無い |
| 既存の呼び出し口の時間制限 | kaji_harness/providers/github.py（`_run_gh`、`_detect_gh_version`）、kaji_harness/repo_init/git.py（`_git`） | どれも `subprocess.run` に timeout を渡していない。doctor はこれらを使わない |
| git の optional locks | https://git-scm.com/docs/git#Documentation/git.txt---no-optional-locks | `--no-optional-locks` は `git status` の index 更新などの任意のロックを取らない |
| テスト規約 | docs/dev/testing-convention.md | S/M/L の定義、`large_local`、`outside_project_tmp_path` |
| 既存の Large 手順 | tests/test_distribution_large_local.py | ネットワークなしの wheel build とインストール |

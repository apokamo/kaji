# [設計] 既存 GitHub repo に kaji init で公式資材・設定・GitHub ラベルを導入する

Issue: #584

## 概要

`kaji init` を追加する。インストール済み kaji の同梱資材（#670）から、既存 GitHub repo に共有設定・公式 workflow・skill 一式・manifest を置き、利用者の個人プロファイルを `.kaji/config.local.toml` に保存し、承認を得た場合だけ不足 GitHub ラベルを作る。初回導入とチーム参加（導入済み repo の clone 後）は repo の状態から自動で判別し、人も AI も同じコマンドで導入できる。

## 背景・目的

### 現状の問題

- README.md の Quick start は skill が配置済みと仮定している。starter の手動コピーでは設定とラベルが抜ける（#501）
- `kaji starter` は保守者向けで、既存 repo への導入には使えない
- #612 以後、公式 workflow は tier を使うため、プロファイル（`[profiles.<name>.tiers]`）が `.kaji/config.toml` に無いと `kaji validate` も run も失敗する。プロファイル雛形は #670 で同梱済みだが、使う側（init）がまだ無い（`docs/dev/distribution.md` の表「not installed by itself (`kaji init` writes it, #584)」）

### ユースケース

1. **初回導入**: 既存 GitHub repo の利用者として、`uv tool install kaji` の後に `kaji init` を一度実行して、公式資材と共有設定と自分のプロファイルをそろえたい。共有ファイルを commit すればチームで使い始められる
2. **チーム参加**: 導入済み repo（init 済み、または starter 由来）を clone した利用者として、`kaji init` で共有ファイルに触れずに自分のプロファイルだけを設定したい
3. **AI による導入**: AI エージェントとして、対話できない環境で `kaji init --profile <name> [--setup-labels]` を実行し、選択できないときは非0と次の操作の案内を受け取りたい
4. **ラベルの再試行**: ラベル作成を辞退した、または権限が無かった利用者として、後から `kaji init --setup-labels` で不足分だけを作りたい

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| starter を「Use this template」で使う | 既存 repo には使えない。ラベルが複製されない（#501、`docs/guides/python-starter.md` § 1 手順 5） |
| `kaji starter` を流用 | 保守者向けで、starter repo の同期が責務。既存 repo への導入・個人設定・ラベルの責務を持たない |
| 共有と個人を別コマンドに分ける（例: `kaji init` と `kaji local init`） | Issue の重要判断「一括導入…再実行は個人設定のみ」「選択式の追加構成を増やさない」に反する。状態で自動判別する 1 コマンドにする |
| 既存ファイルがあれば上書き / マージ | 重要判断「衝突時は停止し、既存の共有資材を強制置換しない」に反する |

## インターフェース

### 入力

```
kaji init [--profile NAME] [--remote NAME] [--setup-labels] [--dry-run]
```

| 引数 | 型 | 必須 | 意味 |
|---|---|---|---|
| `--profile NAME` | str | 非対話で個人設定が未設定のときは必須 | 個人プロファイル名。`.kaji/config.toml`（初回は書き込む予定の内容）に定義された名前だけを受け付ける |
| `--remote NAME` | str | 任意（GitHub remote が複数の repo を指し、非対話のときは必須） | 初回導入で `provider.github.repo` と `git_remote` を決める git remote 名。導入済みでは共有設定を変えず検査だけを行い、remote が無い・GitHub でない・`.kaji/config.toml` の `provider.github.repo` と別の repo を指す場合は書き込み前に `EXIT_INVALID_INPUT`（2） |
| `--setup-labels` | flag | 任意 | 不足ラベルの作成を承認する。非対話でラベルを作る唯一の方法。導入後の再試行にも使う |
| `--dry-run` | flag | 任意 | ローカルと GitHub の変更予定だけを表示し、何も書かない・何も作らない・何も尋ねない |

その他の入力:

- 対象 repo: カレントディレクトリの `git rev-parse --show-toplevel`。`.kaji/config.toml` の上方探索（`KajiConfig.discover`）は使わない（入れ子 repo で外側の設定を誤って拾わないため）
- 対話の可否: 標準入力と標準出力がともに端末なら対話、それ以外は非対話
- 同梱資材: `kaji_harness.distribution.load_bundle()`（#670）。`.kaji/manifest.json` が無いとき（未導入・starter 由来・部分導入の判別と初回導入）に読む。manifest がある導入済み repo では読まない
- CLI 検出: プロファイルの各 tier の `agent` について、`AGENT_CAPABILITIES[agent].binary`（`claude` / `codex`）が PATH 上にあるか
- GitHub: `gh`（`GitHubProvider` 経由）。ラベルの全件取得（`gh api --paginate`）と作成にだけ使う

### 出力

**repo の状態の判別**（書き込み前に決める）

共有集合 S = `.kaji/config.toml`、`.kaji/manifest.json`、`.kaji/.gitignore`、`.kaji-artifacts/.gitignore`、同梱資材の全ファイル（index の `files`）、`.agents/skills/<name>` リンク（index の `skills`）。導入済みの判別に使う管理対象は、`.kaji/manifest.json` があればその `files` と `links`、無ければ（starter 由来）同梱資材の `files` と `skills` のリンク。

各パスは次の検査で分類する（`lstat` で調べ、リンクをたどらない）。

| 分類 | 意味 |
|---|---|
| 無い | パスも、repo 内の祖先にも衝突が無い |
| 同梱と同じ内容 | 通常ファイルで、SHA-256 が同梱（または manifest）と一致 |
| 内容が違う | 通常ファイルだが SHA-256 が違う |
| 種類が違う | 通常ファイルであるべき所がディレクトリ・リンクなど、またはリンクであるべき所がリンクでない・リンク先が違う |
| 親が不正 | repo 内のいずれかの祖先（例: `.claude/skills`、`.kaji`、`.agents`）が通常ディレクトリではない（通常ファイル、シンボリックリンク。repo 外を指すリンクを含む） |

| 状態 | 条件 | 動作 |
|---|---|---|
| 未導入 | S の全パスが「無い」（祖先の衝突も無い） | 共有ファイルを導入し、個人設定を行う（初回） |
| 導入済み | `.kaji/config.toml` が通常ファイルで、管理対象のファイルがすべて「同梱と同じ内容」か「内容が違う」（編集は許す）、管理対象のリンクがすべて期待どおり、どの祖先も「親が不正」でない | 共有ファイルに一切書かず、個人設定だけを行う |
| 停止（部分導入・名前衝突） | 上のどちらでもない（manifest が無く `config.toml` だけが無い状態、リンクの欠落・リンク先違いを含む） | 書き込み前に止まり、対象一覧を示して非0 |

- 停止時の一覧は上の 5 分類で示す（部分導入と名前衝突を区別できる形）。導入済みでのリンクの欠落・リンク先違いも停止にする（Codex から skill が見えず、後の preflight で失敗するため）
- 停止からの復旧: init は削除しない。初回導入の途中失敗で残ったファイルは未追跡なので、一覧の「同梱と同じ内容」と init が作るファイルを利用者が削除（例: `git status` で確認して取り除く）してから再実行する。この手順を標準エラーに示す
- manifest に触れる前に `.kaji` 自体を `lstat` する。`.kaji` が通常ファイル・シンボリックリンクなら manifest を読まず（repo 外の manifest を読まないため）、同梱資材で分類して「親が不正」の一覧を示し停止（1）。同梱資材も読めなければ `.kaji` だけを「親が不正」として示し停止（1）
- manifest が無く同梱資材も読めない（editable install の `BundleUnavailableError`）場合は、未導入か starter かを判別できないため、書き込まずに `EXIT_RUNTIME_ERROR`（3）とし、リリース版の kaji を入れて再実行するよう案内する。manifest がある導入済み repo では同梱資材を読まないので、editable install でも個人設定はできる

**未導入のときに作るファイル**（すべて新規作成。既存なら失敗し、上書きしない。書く順序は表の上から下で、`.kaji/config.toml` を最後に書く）

| パス | 内容 | manifest で追跡 |
|---|---|---|
| 同梱資材の全ファイル（`.kaji/wf/official/*.yaml`、`.claude/skills/**`、`.claude/agents/*.md`、`.kaji/docs/**`） | 同梱データをバイト単位でそのまま | する |
| `.agents/skills/<name>` | `../../.claude/skills/<name>` への相対シンボリックリンク（Codex から skill を参照するため） | する（リンク先を記録） |
| `.kaji/.gitignore` | `config.local.toml` | しない（設定） |
| `.kaji-artifacts/.gitignore` | `*` と `!.gitignore`（run の成果物と、worktree 内に作られる `.kaji-artifacts/baseline/` を Git から隠す） | しない（設定） |
| `.kaji/manifest.json` | 下記 | —（manifest 自身） |
| `.kaji/config.toml` | `[paths]`（`artifacts_dir = ".kaji-artifacts"`、`skill_dir = ".claude/skills"`）、`[execution]`（`default_timeout = 2400`。`KajiConfig` が必須とするため。kaji 自身の設定と同じ値）、`[provider]` / `[provider.github]`（`repo`・`default_branch`・`git_remote`）、同梱のプロファイル雛形 | しない（設定） |

- 全ファイル（同梱資材、2 つの `.gitignore`、`.kaji/manifest.json`、`.kaji/config.toml`）を `fsio.atomic_publish_new` と同じ手順で公開する: 同じディレクトリの一意名の一時ファイル（`.<name>.<random>.tmp`）に完成した内容を書いて fsync し、`os.link(tmp, path)` で公開し、一時ファイルを消す。`os.link` は宛先が既にあれば失敗するので上書きせず、link が成功するまで最終パスは存在しない。link 前の失敗では一時ファイルを消して最終パスを作らない。同梱資材はバイト列なので、同じ手順のバイト列版を `fsio` に足す（既存の `atomic_publish_new` は文字列版のまま）
- 末端の新規作成に `fsio.atomic_write_new` は使わない（最終パスを先に作ってから書くため、書き込み途中の失敗で未完成の最終パスが残る）
- `.kaji/config.toml` を最後に公開する。どこで失敗しても（書き込み途中・fsync・link の失敗、容量不足を含む）未完成の `manifest.json` や空の `config.toml` は最終パスに現れず、`config.toml` が無いので、再実行は「導入済み」（starter 条件）にならず「停止（部分導入）」と判別される。manifest まで公開済みで `config.toml` の公開だけが失敗した場合も同じ
- 一時ファイルの削除だけが失敗した場合（公開は成功）は、そのパスを警告として表示する。一時ファイルは S に含まれず判別に影響しない。プロセスが強制終了された場合に残り得るのも一時ファイルだけで、最終パスは未完成にならない
- hard link を作れないファイルシステムでは link 前に `OSError` となり、何も公開せず `EXIT_RUNTIME_ERROR`（3）

**`.kaji/manifest.json`**（Git 管理する共有ファイル。Pydantic で検証する永続スキーマ）

```json
{
  "schema": 1,
  "kaji_version": "<同梱データの kaji_version>",
  "files": [{"path": ".kaji/wf/official/dev.yaml", "sha256": "<64 桁 hex>"}],
  "links": [{"path": ".agents/skills/kaji-issue-design", "target": "../../.claude/skills/kaji-issue-design"}]
}
```

- `files` は同梱 index の `path` と `sha256` をそのまま記録する（書いた内容のハッシュと一致する）。設定（`config.toml`・`config.local.toml`・2 つの `.gitignore`）と利用者の文書（README、AGENTS.md、`docs/` など）は記録しない
- 初回導入のときだけ書く。導入済みの再実行では読み取るだけで、書き換えない（編集済みファイルを基準に取り直さない）
- `files`・`links` は空を許さず、`files` は公式 workflow（`.kaji/wf/official/*.yaml`）を 1 つ以上含む。満たさない manifest は検証エラー（停止 1、Git から復元する案内）。検査対象が 0 件のまま導入済みと判定しないため。導入後の検証でも公式 workflow が 0 件なら失敗にする

**個人設定**（両方の状態で共通）

- `.kaji/config.local.toml` の `[execution] profile` だけを書く。ファイルの他の行・コメント・他のキーは変えない。既存の `profile` 行は引用された値だけを差し替え、字下げ・キーの書き方・行末コメント・改行（LF / CRLF）を残す。追加する行は本文の改行の形に合わせる。改行を変換せずに読み書きする。1 行の文字列でない値は自動で編集せず、手で直すよう案内する（2）
- 既存の `config.local.toml` の置き換えは、同じディレクトリの一意名の一時ファイル（`O_EXCL`、作成時 `0600`）に書いて fsync し、元のファイルの権限ビットに合わせてから `os.replace` する（`fsio.atomic_replace_existing`）。固定名の `config.local.toml.tmp` は使わず、隣の既存ファイルやリンクに触れない。権限は元のまま（`0600` は `0600`）
- 事前検査（共有ファイルを含む最初の書き込みより前、両方の状態で）: `git ls-files` で `.kaji/config.local.toml` が追跡されていない、`.kaji/config.local.toml` がシンボリックリンクではない（worktree の overlay リンク越しに他の checkout のファイルを書き換えないため）。導入済みでは加えて `git check-ignore` で無視されていることを確かめる。未導入では、作る予定の `.kaji/.gitignore`（`config.local.toml`）がより深い階層の規則として優先されるので、追跡されていなければ無視される見込みとして扱う。満たさなければ何も書かずに `EXIT_INVALID_INPUT`（2）
- 事後確認（未導入で共有ファイルを書いた後、`config.local.toml` を書く前）: `git check-ignore` で実際に無視されることを確かめる。失敗は init の不具合なので `config.local.toml` を書かずに `EXIT_RUNTIME_ERROR`（3）。`.kaji` 配下以外の S は対象にしない
- 既に `profile` があり、`--profile` が無い場合は変えない（報告だけ）。`--profile` が既存と違う場合は変更し、変更前後を表示する
- 既存の `profile` がプロファイルとして未定義の場合は「未設定」と同じに扱う（選択が要る）

**プロファイルの候補**

- 候補 = `.kaji/config.toml`（初回は書き込む内容）のプロファイルのうち、使う agent の CLI がすべて検出できたもの。定義順に並べ、`default` が候補にあればそれを推奨にする
- 例（同梱雛形 `default` / `claude-only` / `codex-only` の場合）: 両方検出 → 3 つとも候補・推奨 `default`、Claude だけ → `claude-only`、Codex だけ → `codex-only`、未検出 → 候補なし
- `--profile` は CLI の検出状況に関係なく、定義済みの名前なら受け付ける（使う CLI が未検出なら警告する）

**GitHub ラベル**

- 必要なラベル: 同梱 skill が自動で付けるラベル。`type:*` 8 個（`kaji-issue-create` の対応表: `type:feature` / `type:bug` / `type:refactor` / `type:docs` / `type:test` / `type:chore` / `type:perf` / `type:security`）と、incident の layer 1 が自動で付ける 3 個（`[incident]` の `kind_label` / `initial_status_label` / `transient_label`、既定 `kaji:incident` / `kaji:incident:investigating` / `kaji:incident:cause:transient`）
- 不足 = 必要なラベルのうち、repo に同名（大文字小文字を区別しない）が無いもの。既存ラベルは件数の上限なく全件を取得して比べる（`gh api --paginate repos/<owner>/<repo>/labels`。既存の `list_labels()` の 200 件上限は使わない）。全件を取れなければ不足を断定せず「確認できない」と表示し、作成もしない。作成は `gh label create`（`--force` なし）で、既存ラベルの名前・色・説明は変えない。作成時に「既に存在する」と返ったものは作成済みと同じに扱う
- 尋ねる・作るのは次の場合だけ:

| 状況 | 動作 |
|---|---|
| 初回導入・対話・`--setup-labels` なし | 不足一覧を示し、作成してよいか尋ねる（既定は No） |
| `--setup-labels` あり（対話・非対話、初回・導入済みとも） | 承認済みとして不足分だけ作る |
| 初回導入・非対話・`--setup-labels` なし | 不足一覧と再試行コマンド（`kaji init --setup-labels`）を示すだけ |
| 導入済み・`--setup-labels` なし | ラベルを確認しない |

- ラベルの対象 repo は常に共有の `.kaji/config.toml` の `provider.github.repo`（初回は選んだ remote の repo、導入済みでは個人の overlay を含めずに読んだ値）。初回と再試行で同じ repo になる。`config.local.toml` の `provider.github.repo` はラベルには使わず、異なる場合は警告する。出力・確認の質問・`--dry-run` に対象 repo を表示する
- ラベルの一覧取得や作成が失敗しても（`gh` 未導入・未認証・権限不足・通信失敗）、ローカルの導入は取り消さない

**標準出力**

- 判別した状態、作成・維持したファイル数、`config.toml` に書いた `repo` / `default_branch` / `git_remote`、選んだプロファイル、ラベルの結果
- 導入後の検証: 公式 workflow それぞれを全プロファイルで `kaji validate` と同じ検証にかけた結果
- 次の操作: 共有ファイルを初回 run の前に commit・push すること（kaji は自動で commit / push しない）。チームメンバーは clone 後に `kaji init` を実行すること

**`--dry-run` の出力**

- 「ローカルの変更予定」（作るファイル・リンク、`config.toml` の主要値、`config.local.toml` の変更前後）と「GitHub の変更予定」（作るラベル。一覧が取れなければ取れない理由）
- 未決の選択（remote やプロファイル）は、書き込まずに候補として表示する

### エラーと終了コード

既存の `kaji_harness/commands/exit_codes.py` の定数を使う。

| 状況 | 終了コード | 書き込み |
|---|---|---|
| 成功（ラベルを辞退・未承認でスキップした場合を含む） | `EXIT_OK`（0） | 予定どおり |
| 部分導入・名前衝突（親が不正・リンクの欠落を含む。`.kaji` が通常ファイル・リンクの場合を含む）で停止、manifest が不正（空の `files` / `links`、公式 workflow なしを含む） | `EXIT_ABORT`（1） | なし |
| git repo の外、GitHub remote が無い、`--remote` / `--profile` が無効（導入済みで `--remote` が共有設定と別の repo を指す場合を含む）、非対話で remote またはプロファイルを選べない、`config.local.toml` が TOML として壊れている・`[profiles]` を持つ、`config.local.toml` が Git に追跡されている・シンボリックリンクである・（導入済みで）無視されていない | `EXIT_INVALID_INPUT`（2） | なし（共有ファイルの書き込みより前に検査する） |
| manifest が無いのに同梱資材が無い（editable install の `BundleUnavailableError`）・壊れている（`BundleIntegrityError`）、ファイル書き込みの I/O 失敗、共有ファイル書き込み後の ignore の事後確認の失敗、導入後の検証の失敗 | `EXIT_RUNTIME_ERROR`（3） | 同梱資材の問題は書き込み前に検出するのでなし。I/O 失敗は書けた分の一覧と復旧手順を示す（`config.toml` は最後なので残らない） |
| ローカル導入後、承認されたラベル作成が失敗 | `EXIT_RUNTIME_ERROR`（3） | ローカル導入は維持。再試行コマンドを示す |

いずれの非0でも、標準エラーに「何が足りないか」と「次に打つコマンド」（例: `kaji init --profile <候補>`、`kaji init --remote <候補>`、`gh auth login` の後に `kaji init --setup-labels`）を示す。manifest がある導入済みの repo は同梱資材を読まないので、editable install でも個人設定はできる。

### 使用例

```bash
# 初回導入（対話）。remote・プロファイル・ラベル作成を対話で決める
uv tool install kaji
cd my-repo
kaji init --dry-run          # 変更予定だけを見る
kaji init
git add .kaji .claude .agents .kaji-artifacts/.gitignore
git commit -m "chore: adopt kaji" && git push   # 初回 run の前に共有ファイルを commit する

# AI による初回導入（非対話）
kaji init --profile claude-only --setup-labels

# チーム参加（導入済み repo の clone 後）。共有ファイルは変えない
kaji init --profile codex-only

# ラベルだけ再試行（辞退・権限不足の後）
gh auth login
kaji init --setup-labels
```

## 制約・前提条件

- **GitHub 前提**: remote URL のホストが `github.com` のものだけを候補にする（SSH の `git@github.com:o/r(.git)`・`ssh://git@github.com/o/r(.git)`、HTTPS の `https://github.com/o/r(.git)`）。local provider・starter 廃止・品質ゲート生成・文書の自動編集（README / AGENTS.md）は扱わない（Issue スコープ境界）
- **同梱資材の唯一の読み手**: プロファイル雛形を含む同梱データを読むのは `kaji init` だけ。`kaji validate` / `kaji run` / 再開の層は `kaji_harness.distribution` を import しない（ADR 014 改訂、`kaji_harness/distribution/__init__.py` docstring）。現在は `tests/test_layer_imports.py::TestDistributionIsALeaf` が「distribution を import するモジュールは無い」を固定している。これを「distribution を import してよいのは `kaji_harness.repo_init` だけ」「`kaji_harness.repo_init` を import してよいのは `kaji_harness.commands.init` だけ」の 2 本に置き換え、設定・プロファイル・workflow・preflight・実行・再開の層から雛形に届かない境界を保つ（ADR 014 の「使うのは導入の処理に限る」と同じ範囲）。distribution 自身は葉のまま（import 先は errors・pydantic・標準ライブラリだけ）
- **既存資産の尊重**: S に含まれないファイルは読み書きしない（無関係なファイルを保持する）。書き込みは上書きしない公開（`fsio.atomic_publish_new` と同じ一時ファイル + `os.link` の手順、既存なら失敗）で、削除はしない。末端の新規作成だけでは親の衝突（通常ファイルの `.claude/skills`、repo 外を指すリンクの `.kaji` など）を防げないため、全出力先の repo 内の祖先を書き込み前に `lstat` で検査し、ディレクトリの作成時もリンクをたどらない
- **書き込み前にすべて決める**: repo の判別（祖先とリンクを含む）、remote / プロファイルの解決、`config.local.toml` の解析と追跡・リンクの検査、同梱資材の検証、ラベルの全件取得は、最初の書き込みより前に終える
- **自動 commit / push はしない**
- **依存**: `git`（必須）、`gh`（ラベルの確認と作成だけ。無くてもローカル導入はできる）、`claude` / `codex`（検出だけ。起動しない）
- **ラベル一覧の上限**: 既存の `GitHubProvider.list_labels()` は最大 200 件で打ち切るため、不足の判定には使わない。全件取得の新メソッドを使い、201 件以上ある repo でも予定・承認画面・作成対象から既存ラベルを除く。作成時の「既に存在する」（取得と作成の間に他者が作った場合）は作成済みとして扱う
- **`.kaji-artifacts` の固定パス**: `kaji_harness/scripts/baseline_precheck.py:39` は worktree 内の `.kaji-artifacts/baseline/` に固定で書く。worktree を汚さないため、`artifacts_dir` を `.kaji-artifacts` にそろえ、追跡される `.kaji-artifacts/.gitignore` で中身を隠す
- **対応環境**: Linux / macOS / WSL2（シンボリックリンクを作るため。`docs/guides/python-starter.md` § 2.1 と同じ）

## 方針

### 処理の流れ

```
cmd_init(args)
  root   = git rev-parse --show-toplevel            # 失敗 → 2
  bundle = manifest が無ければ load_bundle()        # 無い・壊れ → 3（書き込みなし）
  state  = classify(root, manifest or bundle)       # 祖先・リンクを含む。未導入 / 導入済み / 停止
  if 停止: 5 分類の一覧と復旧手順を出して 1
  precheck_local(config.local.toml)                 # 追跡・リンク・（導入済みで）未 ignore → 2
  if 未導入:
      remote  = resolve_remote(remotes, --remote, 対話可否)   # 曖昧・無効 → 2
      config  = render_config(bundle.profiles_template(), remote, default_branch)
      profiles = parse(config)
  else:
      profiles = KajiConfig._load(root/.kaji/config.toml).profiles 相当
  local  = plan_local_profile(config.local.toml, profiles, --profile, 検出 CLI, 対話可否)  # 選べない・無効 → 2
  labels = 初回 or --setup-labels のとき missing_labels(gh の全件)  # 取れなければ「確認できない」
  if --dry-run: 予定を表示して終了（0 / 停止系の非0）
  if 未導入: 共有ファイル → リンク → .gitignore 2 つ → manifest → config.toml（最後）
            → check-ignore の事後確認（失敗 → 3）
  config.local.toml を書く
  ラベル: 承認（--setup-labels / 対話の Yes）があれば不足分を作る
  導入後の検証（公式 workflow × 全プロファイル）→ 結果と次の操作を表示
```

- `default_branch` は `git symbolic-ref refs/remotes/<remote>/HEAD` から取り、無ければ現在のブランチ、それも無ければ `main`
- `config.toml` を最後に書くことで、途中の I/O 失敗では `config.toml` が残らず、再実行は（manifest の有無にかかわらず）「停止（部分導入）」と判別して一覧と復旧手順を示す
- `config.local.toml` の編集はテキストの最小変更（`[execution]` 表があれば `profile` 行を差し替え・追加、無ければ表を末尾に追加）とし、書く前に `tomllib` で読み直して意図した値になることと、他のキーが変わっていないことを確かめる
- 導入後の検証は `kaji validate` と同じ関数（`apply_profile` + `preflight_workflow`）を使い、別の検証を作らない

### 追加・変更するモジュール（名前と責務のみ）

| モジュール | 責務 |
|---|---|
| `kaji_harness/commands/init.py`（新規） | `kaji init` の引数処理、対話、表示、終了コード |
| `kaji_harness/commands/parser.py`（変更） | `init` サブコマンドと `--help` の登録（初回・チーム参加・非対話・再試行・初回 run 前の commit を help に書く） |
| `kaji_harness/commands/main.py`（変更） | `init` を `cmd_init` へ渡すディスパッチ |
| `kaji_harness/repo_init/`（新規パッケージ） | init の純粋ロジックとファイル操作 |
| `repo_init/remotes.py` | remote URL の解析、GitHub 候補の列挙、`--remote` の解決 |
| `repo_init/state.py` | repo の状態の判別と停止時の一覧 |
| `repo_init/manifest.py` | manifest の Pydantic モデルと読み書き |
| `repo_init/shared.py` | `config.toml` の生成、共有ファイルとリンクの新規作成 |
| `repo_init/local_profile.py` | プロファイル候補の算出、`config.local.toml` の最小編集と検証 |
| `repo_init/labels.py` | 必要ラベルの定義（名前・色・説明）と不足の算出 |
| `kaji_harness/providers/github.py`（変更） | `create_label(name, color, description)`（`gh label create`、`--force` なし）と、ラベルを件数上限なく全件取得するメソッド（`gh api --paginate`）の追加。既存の `list_labels()` は変えない |
| `kaji_harness/fsio.py`（変更） | `atomic_publish_new` と同じ手順のバイト列版を追加（同梱資材の公開用）。既存関数は変えない |
| `tests/test_layer_imports.py`（変更） | `kaji_harness.repo_init` の層分類（application）を足し、distribution の import 元を `repo_init` だけ、`repo_init` の import 元を `commands.init` だけに固定する |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 導入の形 | 1 コマンドの一括導入。共有定義と個人の選択を分離し、再実行は個人設定のみ | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | repo の状態（未導入 / 導入済み / 停止）で分岐する 1 コマンド `kaji init` にした |
| 非対話の選択 | 非対話では `--profile` で明示。ラベル作成は `--setup-labels` 指定時のみ | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | 非対話で未設定かつ `--profile` なし → 2。`--setup-labels` は対話でも承認として扱う |
| 衝突時の扱い | 停止し、既存の共有資材を強制置換しない | Issue 本文「重要判断」2、完了条件 3 | 停止を「書き込み前」に限定し、新規作成専用の書き込みにした。祖先・リンクも事前に検査し、一覧を 5 分類で示す。`config.toml` を最後に書き、途中失敗を starter と誤認しない |
| manifest | Git 管理し、配布した資材だけを追跡。設定・利用者文書は追跡しない。再実行で取り直さない | Issue 本文「重要判断」2、完了条件 5 | 初回だけ書く。スキーマを `schema` / `kaji_version` / `files` / `links` にした |
| manifest の追跡範囲に agent 定義と `.kaji/docs/` を含める | 同梱 index の全ファイル（workflow・skill・agent 定義・skill が読む kaji 文書）とリンクを追跡 | AI 仮定（種別 2）。根拠: 重要判断の「配布した workflow・skill だけ」は「設定・利用者文書は追跡しない」（完了条件 5）との対比で、#670 の index は agent 定義と `.kaji/docs/` を skill の付属物として同じ配布物に含む（`docs/dev/distribution.md` § What ships）。追跡しないと更新（#673）で扱えない。review-design で確認 | `files` は index をそのまま写す |
| プロファイル雛形の利用 | init だけが同梱雛形を読み、`.kaji/config.toml` に書く | ADR 014 の #670 改訂（初期化専用の雛形）、#612 決定事項 5・8、Issue コメント（#612 による前提の変化） | 初回の `config.toml` に雛形をそのまま入れ、導入後に全プロファイルで検証する |
| 同梱データの import 境界 | 設定・プロファイル・workflow・実行・再開の層は distribution を import しない。使うのは導入の処理だけ | ADR 014 の #670 改訂（「使うのは導入の処理（#584 の `kaji init`）に限る」「境界は `tests/test_layer_imports.py` で固定する」） | 現行テストの「import 元は空集合」を「`repo_init` だけ」「`repo_init` の import 元は `commands.init` だけ」に置き換え、ADR の範囲を超えて広げない |
| 個人設定の保存先 | Git 管理外の `.kaji/config.local.toml` だけ。既存の個人設定を無断変更しない | 完了条件 2、`docs/reference/configuration.md`（overlay の仕様） | `[execution] profile` だけを最小編集。既存値は `--profile` 明示時だけ変える。check-ignore / ls-files を確認 |
| `--profile` の明示を「承諾」とみなす | 既存の `profile` と違う `--profile` が渡されたら変更する | AI 仮定（種別 2）。根拠: 重要判断 2 で非対話の選択手段は `--profile` と決まっており、明示の引数は利用者の指示。変更前後を必ず表示する。review-design で確認 | 対話で既存値がある場合も尋ねずに維持する |
| `--remote` オプションの追加 | 非対話で remote が曖昧なときの選択手段として `--remote NAME` を足す | AI 仮定（種別 2）。根拠: 完了条件 1「曖昧なら書き込み前に選択を求める」を非対話でも満たす手段が要る。remote 名は repo と `git_remote` を同時に決める。新しいコマンドの引数でまだ利用者がいないため安く直せる。review-design で確認 | 対話では番号で選ばせ、非対話では候補を示して 2 |
| 必要ラベルの集合 | `type:*` 8 個 + incident の自動付与 3 個 | AI 仮定（種別 2）。根拠: 「必要な不足ラベル」= 同梱 skill / workflow が自動で付けるラベル。`kaji-issue-create` の type 対応表、`docs/dev/incident-labels.md` の「Added by layer 1」。RFC の meta 9 個・`type:release` など 3 個、人が付ける incident ラベル、`[watch]` 宣言 repo だけの `state:*` は除外。review-design で確認 | 色と説明は RFC（type:*）と incident-labels.md の用途を写して固定値で持つ |
| artifacts の置き場所と ignore | `artifacts_dir = ".kaji-artifacts"`、追跡される `.kaji-artifacts/.gitignore` と `.kaji/.gitignore` を新規作成し、利用者の root `.gitignore` は編集しない | AI 仮定（種別 2）。根拠: `baseline_precheck.py:39` の固定パス、Issue「無関係なファイルを保持する」「文書の自動編集は含めない」、runner の `tmp/kaji/.gitignore` と同じ自己 ignore の手法。review-design で確認 | 2 つの `.gitignore` を S に含め、未導入で既存なら停止 |
| 導入済みの判別に starter を含める | 共有設定と公式資材が揃えば導入済み | 完了条件 3「導入済み（starter を含め共有設定と公式資材が揃う）」 | manifest が無い starter は同梱の全ファイルの存在で判別する。starter 同期は同じリリースの `load_bundle()` と照合するので、同じ版の kaji なら揃う（`docs/dev/distribution.md` § Release and starter sync） |
| 終了コード | 既存定数 0 / 1 / 2 / 3 を状況ごとに割り当て | AI 仮定（種別 2）。根拠: 完了条件 2 は「非0」を求めるだけで番号は未指定。既存 CLI と同じ意味の定数を使う。新しいコマンドで利用者がいないため安く直せる。review-design で確認 | 上の表のとおり |

未決の一方向ドアは無い: 公開 CLI の形（`kaji init` と `--profile` / `--setup-labels` / `--dry-run`）、永続ファイル（manifest を Git 管理）、衝突時の方針、ラベルの承認条件は Issue の重要判断で人が決めている。追加した `--remote`・終了コード・ラベル集合・manifest の範囲は、未リリースの新コマンドの中の詳細で、後続（#671〜#673）より前に安く直せる。

## テスト戦略

### 変更タイプ

- 実行時コード変更（新しい CLI サブコマンド、新パッケージ、provider へのメソッド追加）

### 実行時コード変更の場合

#### Small テスト

- remote URL の解析: SSH（scp 形式・`ssh://`）と HTTPS、`.git` の有無、末尾スラッシュ、`github.com` 以外のホスト、壊れた URL
- GitHub 候補の算出: 同じ repo を指す複数 remote の扱い、別の repo を指す複数 remote（曖昧）、`--remote` の一致・不一致
- プロファイル候補: Claude/Codex の両方・片方・未検出での候補と推奨、未定義の `--profile`、未検出 CLI を使う `--profile` の警告
- `config.local.toml` の最小編集: ファイルなし、`[execution]` なし、`profile` なし・同値・別値、`[execution] ` の末尾空白、コメントと他キーの保持、編集後の読み直しによる検証
- repo の状態の判別（偽の同梱データで）: 未導入、導入済み（manifest あり / なしの starter 形）、部分導入、内容違いの衝突、ディレクトリやリンク先違いの衝突、2 つの `.gitignore` の既存、`config.toml` 以外がすべて揃った状態（途中失敗の形）が停止になること、リンクの欠落・リンク先違い（manifest あり / starter 形）が停止になること、祖先が通常ファイル・repo 外を指すリンクのときの「親が不正」
- 不足ラベル: 大文字小文字を区別しない比較、`[incident]` の設定値からの集合、全件取得できなかったときに不足を断定しないこと
- manifest モデル: 往復、未知キーの拒否、パスの正規化検証（`..` など）
- import の境界（`tests/test_layer_imports.py`）: distribution を import するのは `repo_init` だけ、`repo_init` を import するのは `commands.init` だけ。既存の「`[profiles]` の無い repo の validate・run・再開はエラー」（`tests/test_distribution_medium.py`）が変わらず通ること
- `config.toml` の生成結果が `KajiConfig` で読め、雛形のプロファイルをすべて持つ

#### Medium テスト

`outside_project_tmp_path` に実 git の repo を作り、`load_bundle_from()` で読める同梱データと、`GitHubProvider` の差し替え（呼び出しを記録するスタブ）で行う。

- 初回導入: 全ファイル・リンク・manifest のハッシュ、`.kaji/config.local.toml` と `.kaji-artifacts/` が `git check-ignore` で無視されること、公式 workflow が全プロファイルで `kaji validate` を通ること
- 導入済み（manifest あり、starter 形の manifest なし）: 共有ファイルが前後でバイト一致し、`config.local.toml` だけが変わること
- 部分導入・衝突: 非0、ツリー全体のスナップショットが前後で一致（無関係なファイルも保持）、一覧の内容
- 途中失敗からの復旧（公開手順の一時ファイル書き込み・fsync・`os.link` の各段階に失敗を注入する。書き込みは途中まで書いてから `OSError`（容量不足の模擬）を出す形にする）: 同梱資材の途中、`manifest.json` の書き込み途中、`config.toml` の書き込み途中のそれぞれで、終了コード 3、失敗したファイルの最終パスが存在しないこと（未完成の `manifest.json` や空の `config.toml` が残らない）、一時ファイルが残らないこと、再実行が停止（終了コード 1）と 5 分類の一覧・復旧手順を示すこと。manifest まで公開できて `config.toml` だけが失敗した形でも同じ
- 一時ファイルの削除だけの失敗: 公開は成功し、警告が出て、再実行の判別（導入済み）に影響しないこと
- manifest なし・同梱資材なし（`load_bundle` が `BundleUnavailableError`）: `config.toml` と公式資材がある repo でも終了コード 3・変更なし。manifest ありなら個人設定ができること
- リンク: manifest ありと starter 形それぞれで、リンクの欠落・リンク先違いが停止（1）になり、`config.local.toml` もラベルも変わらないこと（provider スタブの作成呼び出しが 0 回）
- 親の衝突: `.claude/skills` が通常ファイル、`.kaji` が repo 外のディレクトリを指すリンクの各場合に、停止（1）・一覧に「親が不正」・repo 内とリンク先の repo 外ディレクトリの両方が無変更
- remote の曖昧さ: 非対話で非0・書き込みなし、`--remote` で解決
- 個人設定: 非対話で `--profile` なしは非0、無効な `--profile` は非0、既存 `profile` は `--profile` なしで維持、他のキーの保持、`config.local.toml` が追跡されている / シンボリックリンク / （導入済みで）無視されていない場合の非0。追跡済みの `config.local.toml` だけがある未導入の repo で終了コード 2・共有ファイルを含めツリーが無変更
- `--dry-run`: ファイルとラベルに変化が無く、ローカルと GitHub の予定が表示されること
- ラベル: スタブの既存ラベルを 250 件にして必要ラベルを 201 件目以降に置いたとき、dry-run の予定・承認画面・作成対象のいずれにも含まれないこと、全件取得が途中で失敗したとき不足を断定せず作成もしないこと、対話で辞退してもローカル導入が残る、権限不足（スタブが失敗を返す）でローカル導入が残り終了コード 3 と再試行案内、`--setup-labels` で不足分だけを作り既存ラベルを変えない、導入済みで `--setup-labels` なしならラベルに触れない
- 再実行: 管理対象ファイルを編集した後の再実行で manifest が変わらないこと
- 同梱資材が無い（editable install 相当）: 初回は終了コード 3、導入済みでは個人設定ができること

#### Large テスト

`large_local`（ネットワークなし）。`tests/test_distribution_large_local.py` と同じ手順（`uv build --no-build-isolation` と `uv venv` への `--offline` インストール）で wheel を入れた kaji を、サブプロセスとして実行する。

- `outside_project_tmp_path` の新しい git repo（`origin` を GitHub の HTTPS URL にする）で、PATH にスタブの `gh`（呼び出しを記録し、`gh api --paginate` のラベル全件取得と `gh label create` に応答）・`claude`・`codex` を置き、`kaji init --profile default --setup-labels` が終了コード 0 で終わること、続けて `kaji validate .kaji/wf/official/*.yaml` が全プロファイルで通ること
- 同じ repo で `kaji init --profile claude-only` を再実行し、共有ファイルが変わらず `config.local.toml` だけが変わること
- `kaji init --help` に初回・チーム参加・非対話・再試行・初回 run 前の commit が書かれていること
- 外部サービスや課金は使わない（`gh` / `claude` / `codex` はすべてスタブ。起動もしない）

### 長時間 acceptance の配置

なし。根拠: 入れ子の `kaji run`、外部エージェントを含む dogfooding、修正ごとの新環境での受け入れ繰り返しを含まない。最も重い Large テストは wheel の build とインストールで、既存の `test_distribution_large_local.py`（`timeout=600` のサブプロセス）と同じ規模であり、配置先の implement step のタイムアウト（公式 `dev.yaml` の 6000 秒）の 25%（1500 秒）を超える単一の検証にはならない。リリース後の実環境での初回 run 確認は #672 に分離済み（Issue「分割後の担当」）。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/guides/adopting-kaji.md（新規・英語） | あり | 完了条件 6 の英語の導入ガイド。初回・チーム参加・非対話・ラベル再試行・初回 run 前の共有ファイル commit。`.ja.md` は `docs/README.md` の方針で任意のため作らない |
| docs/README.md | あり | 新しいガイドを索引に追加する |
| docs/reference/configuration.md | あり | `kaji init` が書く `config.toml` / `config.local.toml` の内容、`.kaji/manifest.json` と 2 つの `.gitignore` の説明。`[incident]` 節と `[watch]` 節の「kaji does not create labels」を、実行時（run・watch）は作らず `kaji init` が承認時に不足分だけ作る、と区別して書き直す |
| docs/dev/distribution.md | あり | プロファイル雛形の行（「`kaji init` writes it, #584」）を実際の挙動に合わせ、同梱データの読み手として init と manifest を記載する |
| docs/ARCHITECTURE.md | あり | モジュール一覧に `kaji_harness/repo_init/` を足す。`distribution/` の段落の「no other module imports it」を「`repo_init/` だけが import し、`repo_init/` は `commands/init.py` だけが import する」に改める |
| docs/adr/ | なし | 新しい技術選定は無い。同梱雛形を init だけが読むことは ADR 014 の #670 改訂で決定済み |
| docs/dev/ のワークフロー・テスト規約 | なし | 開発ワークフローとテスト規約は変わらない |
| docs/cli-guides/ | なし | 導入手順は docs/guides/ の新ガイドに置き、`--help` と相互に参照する |
| README.md | なし | Quick start の書き換えは #672（AI 導入、Quick start）の範囲（Issue「分割後の担当」） |
| docs/guides/python-starter.md | なし | starter ガイドの更新は #671 の範囲 |
| AGENTS.md | なし | kaji 自身の開発規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #584 本文 | https://github.com/apokamo/kaji/issues/584 | 完了条件 1〜8、重要判断 1〜3（一括導入、非対話は `--profile`、ラベルは `--setup-labels`、衝突で停止、manifest は Git 管理）、スコープ境界 |
| Issue #584 コメント（#612 による前提の変化） | https://github.com/apokamo/kaji/issues/584 | 「`kaji init` は、配る workflow の tier をすべて定義したプロファイルを `.kaji/config.toml` に書く必要があります」 |
| ADR 014 | docs/adr/014-workflow-step-tier-profiles.md | プロファイル雛形は初期化専用で、使うのは #584 の `kaji init` に限る。validate・run・再開は使わない。境界は `tests/test_layer_imports.py` で固定する |
| モジュール境界 | docs/ARCHITECTURE.md § distribution の段落、tests/test_layer_imports.py（`TestDistributionIsALeaf`） | 現状は distribution の import 元が空集合であることを固定している |
| 配布の仕組み | docs/dev/distribution.md | 同梱資材の表と導入先パス、`index.json` の `skills` は `.agents/skills/<name>` リンク用、`load_bundle()` は editable install で `BundleUnavailableError`、starter 同期は `load_bundle()` と照合 |
| 同梱データの読み出し | kaji_harness/distribution/__init__.py | `Bundle.files()` / `profiles_template()`、`load_bundle_from()`、他の層はこの module を import しない |
| 配布 allowlist | kaji_harness/distribution/allowlist.toml | 同梱する workflow・skill・agent・`.kaji/docs/` の範囲、`config.local.toml` は配布禁止 |
| 設定の仕様 | docs/reference/configuration.md、kaji_harness/config.py | `paths.artifacts_dir` / `paths.skill_dir` は必須、overlay は `[execution]` / `[provider]` だけ、`config.local.toml` で `[profiles]` は定義できない |
| プロファイルの選択と検証 | kaji_harness/profiles.py（`select_profile`）、kaji_harness/commands/validate.py（`_profile_selections`） | 優先順位 cli > config.local > config > default、`--profile` なしの validate は全プロファイルを検証 |
| agent の実行ファイル名 | kaji_harness/agents.py（`AGENT_CAPABILITIES`） | `claude` / `codex` の `binary` |
| ラベルの標準 | docs/rfc/github-labels-standardization.md | `type:*` の名前と配色 |
| issue-create の type 対応表 | .claude/skills/kaji-issue-create/SKILL.md § type → label mapping | 自動で付ける `type:*` 8 個 |
| incident ラベル | docs/dev/incident-labels.md | layer 1 が自動で付けるのは kind・initial status・transient の 3 個、その他は人が付ける |
| starter のラベル手順 | docs/guides/python-starter.md § 1 手順 5、§ 2.3 | 「Use this template」ではラベルが複製されない。`setup_labels.sh` は `--force` で作る（init は既存を変えないため `--force` を使わない） |
| baseline の固定パス | kaji_harness/scripts/baseline_precheck.py:39-40 | `.kaji-artifacts/baseline/` に固定で書く |
| tmp の自己 ignore | kaji_harness/runner.py:188 | `tmp/kaji/.gitignore`（内容 `*`）で配下を Git から隠す手法 |
| 上書きしない公開 | kaji_harness/fsio.py（`atomic_publish_new` L109–150、`atomic_write_new` L57–82） | `atomic_publish_new` は一時ファイルに書いて fsync した後 `os.link` で公開し、link 前の失敗では最終パスを作らない。`atomic_write_new` は最終パスを `O_CREAT | O_EXCL` で先に作るため、書き込み途中の失敗で未完成のファイルが残る（init では使わない） |
| link(2) | https://man7.org/linux/man-pages/man2/link.2.html | 宛先が既にあれば `EEXIST` で失敗する |
| テスト規約 | docs/dev/testing-convention.md | S/M/L の定義、`large_local`、`outside_project_tmp_path` の利用 |
| 既存の Large 手順 | tests/test_distribution_large_local.py | ネットワークなしの wheel build とインストール |
| gh label create | https://cli.github.com/manual/gh_label_create | `--force` は既存ラベルを更新する。付けなければ既存は変わらない |
| git check-ignore | https://git-scm.com/docs/git-check-ignore | パスが ignore 規則で無視されるかを終了コードで返す |

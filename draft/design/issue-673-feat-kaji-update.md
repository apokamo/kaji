# [設計] kaji update で利用者の編集を保護しながら配布資材を更新する

Issue: #673

## 概要

`kaji update` サブコマンドを追加する。`.kaji/manifest.json`（旧配布時の記録）・作業ツリーの現状・インストール済み kaji の同梱資材（新配布物）を 3 者比較し、未編集の管理対象だけを更新・廃止時に削除し、新規資材を未占有の場所に追加する。衝突が 1 件でもあれば何も書かずに全体を保留し、成功時だけ manifest を書き換える。

## 背景・目的

`uv tool upgrade kaji` は CLI だけを更新し、repo にコピーされた公式 workflow・skill・agent 定義・`.kaji/docs/` は古いまま残る。`kaji init` は導入済み repo では共有資材に触れない（`docs/guides/adopting-kaji.md` § What `kaji init` creates、manifest は初回だけ書く）ため、配布物の差分を安全に反映する手段がない。ADR 008 が述べるとおり skill は下流で編集される前提なので、「新版ファイルの再コピー」では利用者の編集を失う。

**ユースケース**

- 既存利用者として、`uv tool upgrade kaji` の後に `kaji update` を実行し、自分が編集したファイルを失わずに公式資材を新しい版に揃えたい
- AI エージェントとして、`kaji update --dry-run` で予定を確認し、利用者の承認を得てから `kaji update --yes` を非対話で実行したい
- 編集済みの skill がある利用者として、衝突の一覧と対処（Git で編集を退避して戻す手順）を見て、手動で解消してから再実行したい

**代替案と不採用理由**

| 代替案 | 不採用理由 |
|---|---|
| `kaji init` に更新モードを足す | Issue 重要判断「init と更新を分離」に反する。init は「導入済みなら共有資材に触れない」契約を持つ |
| 衝突しないパスだけ部分適用する | Issue 重要判断「衝突時は全体を保留し手動解消後に再試行」に反する。部分適用は版の混在を生む |
| 編集済みファイルを 3-way マージ / 強制上書き（`--force`） | Issue スコープ境界で自動マージ・強制上書きは対象外。manifest は旧内容を持たずハッシュだけなので 3-way マージの材料もない |
| ネットワークから旧版・新版の資材を取得する | スコープ境界で対象外。新配布物はインストール済み kaji の同梱資材（#670）だけを使う |

## インターフェース

### 入力

```
kaji update [--dry-run] [--yes]
```

| 引数 | 型 | 必須 | 説明 |
|---|---|---|---|
| `--dry-run` | flag | 任意 | 予定（追加・更新・削除・衝突・manifest の変化）だけを表示し、何も書かず何も尋ねない。`--yes` より優先 |
| `--yes` | flag | 任意 | 確認なしで適用する。非対話（標準入力か標準出力が端末でない）で適用する唯一の方法 |

読み取る入力:

- 作業ディレクトリが属する git repo の root（`git rev-parse --show-toplevel`、`repo_init.git.toplevel`）
- `.kaji/manifest.json`（旧配布時の版・ファイルの path と sha256・リンク）。`.kaji` が通常ディレクトリのときだけ読む
- インストール済み kaji の同梱資材（`kaji_harness.distribution.load_bundle()`。`kaji_version`・各ファイルの path / sha256 / 内容・`skills`）
- 管理対象パスの現状（`lstat`。リンクはたどらない。通常ファイルなら sha256）
- `.kaji/config.toml`（存在確認と適用後の検証のみ。内容は書き換えない）

### 出力

**パスごとの分類**（S = manifest の `files`/`links` ∪ 新配布物の `files`/skill リンク。旧 = manifest の記録、新 = 同梱資材、現 = 作業ツリー）

ファイル:

| 旧 | 新 | 現 | 分類 | 動作 |
|---|---|---|---|---|
| あり | あり | 新と同じ | 変更なし | 書かない（旧と違っても新配布物と一致すれば再書き込み不要） |
| あり | あり | 旧と同じ（旧≠新） | 更新 | 置き換える |
| あり | あり | 無い | 衝突: 手動削除（deleted） | 保留 |
| あり | あり | 旧とも新とも違う | 衝突: 編集（edited） | 保留 |
| あり | 無い | 旧と同じ | 削除（廃止） | 削除する |
| あり | 無い | 無い | 変更なし | 書かない（廃止後の状態と一致） |
| あり | 無い | 旧と違う | 衝突: 編集（edited） | 保留（編集を消さない） |
| 無い | あり | 無い | 追加 | 新規作成する |
| 無い | あり | 新と同じ | 変更なし | 書かない |
| 無い | あり | 新と違う・別種 | 衝突: 既存（occupied） | 保留 |
| 任意 | 任意 | 通常ファイルでない（ディレクトリ・リンク等） | 衝突: 種別違い（wrong kind） | 保留 |
| 任意 | 任意 | repo 内の祖先が通常ディレクトリでない | 衝突: 親が不正（invalid parent） | 保留 |

リンク（`.agents/skills/<name>` → `../../.claude/skills/<name>`）も同じ表を、「内容の一致」を「期待するリンク先を指すシンボリックリンクであること」に置き換えて適用する（記録済みで新配布物にも残るリンクが無ければ手動削除の衝突、廃止 skill のリンクは記録どおりのリンク先なら削除）。

**標準出力**: 版の遷移（`kaji <manifest の版> → kaji <同梱の版>`）、分類ごとの件数と一覧（追加・更新・削除。変更なしは件数のみ）、manifest を書き換えるか。適用後は検証結果と次の手順（`git diff` で確認して commit、新 skill が使うラベルは `kaji init --setup-labels`）。

**標準エラー**: 衝突の一覧（分類・パス・理由）と対処、停止・失敗の理由と次に打つコマンド（`kaji init` の `_fail` と同じ `kaji update: <problem>` / `  next: <step>` 形式）。

**副作用**（`--dry-run` でなく、衝突がなく、承認された場合だけ）:

1. 追加: 同梱資材から読んだバイト列の sha256 が計画時の値（同梱 index の値で、manifest に記録する値）と一致することを確かめてから（不一致なら計画後に同梱資材が変わったとして適用途中の失敗。親ディレクトリも作らない）、`fsio.atomic_publish_new_bytes`（一時ファイル → fsync → `os.link` → 一時ファイルの unlink。既存なら失敗し上書きしない）。ディレクトリはリンクをたどらずに作る（`repo_init.shared._ensure_dirs` と同じ）。結果は 2 つに分けて扱う:
   - **公開前の失敗**（一時ファイルの作成・書き込み・fsync・`os.link` の `OSError`。最終パスは作られず、一時ファイルは fsio が消す）: 適用途中の失敗（exit 3、下記）
   - **公開後の後処理失敗**（`os.link` は成功し、一時ファイルの unlink だけが失敗。`PublishOutcome.cleanup_error` に入り例外にならない）: そのパスは**適用済み**として扱い、適用を続ける。`cleanup_error.filename`（残った一時ファイル `.<name>.<random>.tmp` のパス）を警告として集め、終了時に標準エラーへ「`warning: published <path> but could not remove its temporary file <tmp>: <error>`」と「`  next: remove it before committing: rm <tmp>`」を出す。終了コードと manifest の扱いは警告が無い場合と同じ（他に失敗が無ければ manifest を書いて 0）。一時ファイルは S に含まれないので、再実行の分類（変更なし）に影響しない。適用途中の失敗（exit 3）で止まった場合も、それまでの警告を同じ形で出す
2. 更新: 追加と同じく計画時の sha256 と一致するバイト列だけを `fsio.atomic_replace_existing`（一意名の一時ファイル → fsync → 権限を合わせて `os.replace`）
3. 削除: `os.unlink`。削除で空になった親ディレクトリは、管理領域の root（下記）の手前まで `os.rmdir` する（空でなければ残す）
4. リンクの追加・削除: `os.symlink` / `os.unlink`
5. 全プロファイルで公式 workflow を検証（`kaji init` の導入後検証と同じ。`kaji validate` 相当）。検証対象は `.kaji/wf/official/*.yaml` のすべて（manifest・同梱資材に無いものを含む）で、通常ファイルとしてだけ読む: 直前に `lstat` で通常ファイルかを確かめ、`O_NOFOLLOW` で開く。対象がリンク・通常ファイル以外、または `.kaji/wf/official` やその親がリンク・ディレクトリ以外なら読まずに検証エラーとする。UTF-8 でない workflow も検証エラー（対象パスを示す）
6. 検証が通ったときだけ `.kaji/manifest.json` を `render_manifest(bundle_manifest(新配布物))` で置き換える（`atomic_replace_existing`）

各書き込みの直前に、そのパスが計画時の状態（更新・削除は旧の sha256 / リンク先、追加は不在）のままかを再確認し、違えば適用失敗として扱う。承認後の適用前・検証前・manifest 置換前には、`.kaji` が通常ディレクトリで manifest が通常ファイルのままかを `lstat` で再確認する（`check_kaji_dir`）。内容の比較だけでは、`.kaji` が同じ内容の repo 外ディレクトリへのリンクに替わったことを検出できないため。違えば 3 で止め、repo 外を読まず書かない。

計画の直後（衝突の判定と同時）に、検証対象のうち管理対象でないパス（`.kaji/wf/official/*.yaml` で manifest にも同梱資材にも無いもの）と `.kaji/wf/official` の祖先を `lstat` で検査する（`find_unreadable_workflows`）。リンク・通常ファイル以外があれば、検証で repo 外を読むことになるため、`--dry-run` を含めて 1 で止め、何も書かない。管理対象のパスのリンクは分類表の種別違いの衝突になる。

新配布物の manifest は、ツリーに触れる前に組み立てて検査する（`check_bundle_manifest`: 同梱 index のファイル・skill の重複、スキーマ違反、`check_manifest_entries` の問題）。壊れていれば kaji の再インストールを案内して 3、ツリーは無変更。

書かないもの: `.kaji/config.toml`・`.kaji/config.local.toml`・2 つの `.gitignore`・利用者の文書（README・AGENTS.md・`docs/`）・manifest に無い独自 skill やリンク・GitHub ラベル。

### 終了コード

| コード | 条件 | 書き込み |
|---|---|---|
| 0 | 適用成功 / 既に最新（全パスが変更なしで manifest もバイト一致）/ 対話で辞退 / 衝突のない `--dry-run` | 適用成功時のみ |
| 1 | 衝突が 1 件以上（`--dry-run` を含む）。`.kaji` が通常ディレクトリでない、manifest が無い・通常ファイルでない・壊れている（NUL を含むパス・リンク先を含む）・管理領域外のパスを含む、`.kaji/config.toml` が通常ファイルでない、検証対象の `.kaji/wf/official/*.yaml`（管理対象外）や `.kaji/wf/official` の祖先がリンク・通常のファイル/ディレクトリでない | なし |
| 2 | git repo の外、非対話で `--yes` なし（予定は表示する） | なし |
| 3 | 同梱資材が無い（editable install）・壊れている（同梱 index から作る manifest が壊れている場合を含む）、repo を検査できない、承認後に `.kaji`・manifest の種別が変わった、適用途中の I/O 失敗・再確認の不一致（計画後に同梱資材の内容が変わり計画時の sha256 と一致しない場合を含む）、適用後の検証失敗（設定・workflow を読めない・UTF-8 でない、承認後に検証対象がリンクに替わった場合を含む）、manifest の置換失敗 | 同梱資材の問題と適用前の種別変化はなし。適用後の失敗は書けた分が残り、manifest は旧のまま。適用済みの一覧と Git による復旧手順を表示する |

### 使用例

```bash
uv tool upgrade kaji          # CLI を新しい版に
cd my-repo
git status                    # 管理対象を commit 済みにしておく（Git で戻せるように）
kaji update --dry-run         # 追加・更新・削除・衝突を確認（書かない）
kaji update                   # 端末では予定を表示して確認 [y/N]
kaji update --yes             # AI エージェント・スクリプト（非対話）
git diff && git add .kaji .claude .agents && git commit -m "chore: update kaji assets"
kaji doctor                   # manifest の版が実行中の kaji と一致することを確認
```

#### 編集済みファイルの手動解消（英語ガイドに記載）

`edited` の表示には manifest の旧 SHA256 を含める。人や AI が次の順で確認する。

1. 編集を Git にコミットし、編集を含むコミットの ID を控える。対象に未保存の変更があれば進めない。
2. `kaji update --dry-run` で衝突を確認する。各 `edited` パスについて `git log -- <path>` で履歴を調べ、`git show <rev>:<path>` の内容が旧 SHA256 と一致する配布時の版を特定する。全件を特定できるまで書き戻さない。
3. 対象が通常ファイルで、リポジトリ内の親がすべて通常ディレクトリであることを確認する。不明な場合やリンクがあれば触れず中断する。対象ごとに `git restore --source=<rev> --worktree -- <path>` で配布時の版に戻す。
4. 再度 `kaji update --dry-run` で衝突がないことを確認し、`kaji update` で更新を承認する。辞退・失敗時はそこで止め、作業ツリーの差分と下記の復旧手順を確認する。編集は手順 1 のコミットに残る。
5. 更新完了後、配布時の版と手順 1 のコミットの差分を `git diff <rev> <saved-commit> -- <path>` で確認し、新版に必要な変更だけ手で反映する。廃止されたファイルは自動で戻さない。

### エラー

| 状況 | 動作 |
|---|---|
| manifest が無い | 1。「`kaji init` で導入した repo だけが対象。消した場合は `git checkout -- .kaji/manifest.json`。starter 由来など manifest の無い repo は `kaji update` の対象外」を案内 |
| manifest が壊れている（JSON・スキーマ・空の `files` など既存の `parse_manifest` 検証） | 1。Git から復元する案内（`kaji init` と同じ文言） |
| manifest が管理領域外のパス・期待形でないリンクを含む | 1。対象パスと Git から復元する案内 |
| manifest のパスが重複している（`files` 内・`links` 内・`files` と `links` の間。同じパスに異なる旧 sha256 が記録された場合を含む） | 1。集約や後勝ちで旧の値を選ばず、分類の前に manifest の破損として止める。重複したパスと記録された値を一覧にし、Git から復元する案内（`git log -- .kaji/manifest.json` で壊れる前の版を探し `git checkout <rev> -- .kaji/manifest.json`）。ツリーは無変更 |
| 同梱資材に管理領域外のパス | 3（kaji 側の不具合。再インストールを案内） |
| 衝突 | 1。分類ごとの一覧と対処。ガイドの節へのリンク |
| 適用途中の失敗 | 3。失敗したパスと原因、適用済みのパス一覧、復旧手順（下記） |
| 追加の公開後に一時ファイルだけを消せない | 失敗にしない（公開済みとして続行）。警告と `rm <tmp>` の案内を出し、終了コード・manifest は他の結果で決まる（副作用 1） |
| 検証失敗 | 3。エラー一覧（対象パス付き）。manifest は旧のまま。「エラーに示したパスを直す（設定移行はしない。プロファイルのエラーは `.kaji/config.toml` を直す。リンクの workflow は通常ファイルに戻し、kaji が配布しない workflow は `.kaji/wf/official` の外へ移す）。その後 `kaji update` を再実行、または Git で戻す」 |
| 検証対象の workflow（管理対象外）がリンク・通常ファイル以外 | 1（`--dry-run` を含む）。対象パスと種別、「通常ファイルに置き換えるか `.kaji/wf/official` の外へ移して再実行」を案内。何も読まず書かない |

途中失敗の復旧手順（標準エラーと英語ガイド）:

1. 原因を直して `kaji update` を再実行する。適用済みのパスは「新と同じ」「廃止済みで無い」として変更なしに分類されるので、残りだけが適用され、最後に manifest が書かれる
2. Git で取り消す場合は、適用済み一覧と `git status`、差分を照合する。親にリンクがある場合や別の編集と区別できない場合は触れず中断する。更新・削除した追跡済みパスだけを `git restore -- <paths>` で戻し、今回追加したと確認できる未追跡ファイルだけを削除する。手動解消で配布時の版に戻したパスも、取り消す場合は保全したコミットとの差分を確認して個別に戻す。

## 制約・前提条件

- **依存**: `kaji_harness.distribution.load_bundle()`（#670）、`repo_init.manifest`（Pydantic モデル・`parse_manifest`・`render_manifest`）、`repo_init.shared`（`bundle_manifest`・`skill_link`・`_ensure_dirs` 相当）、`repo_init.state`（`lstat` による分類・祖先検査）、`fsio.atomic_publish_new_bytes` / `atomic_replace_existing`、`repo_init.git.toplevel`
- **層の制約**: `kaji_harness.distribution` を import してよいのは `repo_init` だけ、`repo_init` を import してよいのは `commands.init` と `doctor` だけ（`tests/test_layer_imports.py`）。`commands.update` を許可集合に加える。`doctor` は引き続き同梱資材を読まない
- **管理領域**: 更新・削除・追加してよいのは、ファイルは `.kaji/wf/official/`・`.claude/skills/`・`.claude/agents/`・`.kaji/docs/` 配下、リンクは `.agents/skills/<name>`（リンク先 `../../.claude/skills/<name>`）だけ。これは `docs/dev/distribution.md` § What ships の配布先と一致し、`allowlist.toml` の `[forbidden] paths`（`config.local.toml`・`wf/custom/`・`series/`・`.env`）と設定ファイルを含まない。manifest は Git 管理で手編集できるため、記録されたパスでも管理領域外なら扱わない
- **パスの安全**: manifest の `RepoPath`（`..`・絶対パス・空要素を拒否）と同梱 index の `InstallPath` の検証に加え、全パスの repo 内の祖先を `lstat` で検査し、通常ディレクトリでなければ（repo 外を指すリンクを含む）衝突として扱う。`.kaji` 自体が通常ディレクトリでなければ manifest を読まない（`kaji init` の `_kaji_dir_is_usable` と同じ）
- **manifest スキーマ**: `schema: 1` のまま変えない。書き換えるのは `kaji_version`・`files`・`links` の値だけ（ADR 008 の互換レイヤ不要の前提を保つ）
- **非対話**: `kaji init` と同じく標準入力と標準出力がともに端末のときだけ対話とみなす
- **時間**: 管理対象は数百ファイル規模（同梱 index の件数）で、全件の sha256 計算は秒以下。性能上の制約は設けない
- **プラットフォーム**: Linux / macOS / WSL2（シンボリックリンクを使う。`kaji init` と同じ前提）

### 変更範囲

| モジュール・ファイル | 変更 |
|---|---|
| `kaji_harness/repo_init/update.py`（新規） | 3 者比較の計画（純粋な読み取り）と適用（書き込み） |
| `kaji_harness/repo_init/__init__.py` | 公開名の追加 |
| `kaji_harness/commands/update.py`（新規） | 引数・対話・表示・終了コード |
| `kaji_harness/commands/install_validation.py`（新規）、`commands/init.py` | init の導入後検証（`_validate_installed`）を共通化して両方から使う |
| `kaji_harness/commands/parser.py`・`commands/main.py` | `update` サブコマンドの登録と振り分け |
| `kaji_harness/doctor/checks.py` | 版不一致の WARN の next を `kaji update --dry-run` を案内する文言にする |
| `tests/test_layer_imports.py` | `repo_init` を import してよい集合に `commands.update` を追加 |

## 方針

```
run_update(options, env):
  root     = toplevel(env.cwd)                         # 外 → 2
  manifest = read_manifest_strict(root)                # .kaji 非ディレクトリ・不在・破損・重複・領域外 → 1
  require .kaji/config.toml が通常ファイル              # 違えば 1
  bundle   = env.load_bundle()                         # 無い・壊れ → 3
  plan     = plan_update(root, manifest, bundle)       # 読み取りのみ。パスごとの分類と manifest の新旧
  print(plan)
  if plan.conflicts: print 衝突と対処 → 1
  if plan.is_noop: print "already up to date" → 0   # 再実行は差分なし
  if --dry-run: → 0
  if not --yes:
      if not env.interactive: print "rerun with --yes" → 2
      if not env.ask("Apply? [y/N]") : print "nothing was changed" → 0
  try report = apply_update(root, plan, bundle)        # 追加 → 更新 → 削除 → リンク。各書き込み前に再確認
  except UpdateApplyError: print 警告・適用済み一覧と復旧手順 → 3
  print report.warnings                                # 公開後に消せなかった一時ファイル（失敗にしない）
  errors = validate_installed(root)                    # init と共通
  if errors: print → 3（manifest は旧のまま）
  replace manifest                                     # 最後。失敗 → 3
  print 次の手順 → 0
```

新設する名前と責務（実装詳細は書かない）:

- `repo_init.update.UpdateAction`（追加・更新・削除・変更なし・衝突）と衝突理由（edited / deleted / occupied / wrong kind / invalid parent）
- `repo_init.update.plan_update(root, manifest, bundle) -> UpdatePlan`: S の各パスを上の表で分類する。`UpdatePlan` は分類結果、旧版・新版、新しい manifest のテキスト、それが現 manifest とバイト一致するか（`is_noop` の判定に使う）を持つ
- `repo_init.update.check_manifest_entries(manifest)`: 分類の前に、パスの重複（`files` 内・`links` 内・両者の間）、管理領域外のパス、期待形でないリンクを列挙する。1 件でもあれば manifest の破損として exit 1（`plan_update` はパスごとに旧の値が 1 つに決まる manifest だけを受け取る）
- `repo_init.update.apply_update(root, plan, bundle) -> ApplyReport`: 書き込みと再確認。`ApplyReport` は適用済みのパスと、公開後に消せなかった一時ファイルの警告を持つ。公開前の失敗では `UpdateApplyError(path, cause, applied, warnings)`
- `commands.update.run_update(options, env) -> int` と `UpdateEnvironment`（`cwd`・`interactive`・`ask`・`load_bundle` を差し替え可能。`InitEnvironment` と同じ形）

途中失敗に強い順序の根拠: manifest を最後に書くので、途中で止まっても manifest は旧のまま。再実行では適用済みのパスが「新と同じ」（更新・追加済み）・「廃止済みで無い」（削除済み）として変更なしになるため、追加の復旧コマンドなしで続きから収束する。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| init と更新の分離 | 別サブコマンド `kaji update` | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | `commands/update.py` を新設し、`kaji init` の挙動は変えない |
| 利用者の変更の保護 | 配布版とファイルハッシュで判定 | 同上 | manifest の sha256 を旧、同梱 index の sha256 を新とする 3 者比較の表（出力 § パスごとの分類） |
| 予定の一覧と承認 | `--dry-run` で追加・変更・削除・衝突を一覧化、適用は確認後、非対話は明示の `--yes` のみ | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | 非対話で `--yes` なしは予定を表示して 2、`--dry-run` は `--yes` より優先 |
| 衝突時の扱い | 全体を保留し、手動解消後に再試行 | 同上、完了条件 2 | 衝突が 1 件でもあれば書き込み前に 1。衝突の 5 分類と対処を表示 |
| 対象外 | CLI 自体の更新・ネットワーク取得・設定移行・強制上書き・自動マージをしない | Issue 本文「スコープ境界」 | 新配布物は同梱資材だけ。`config.toml` は書かず、検証失敗時は利用者が直す |
| 変更しないもの | 独自 skill・設定・文書・GitHub ラベル | 完了条件 2、#584 の manifest 方針（設定・利用者文書は追跡しない） | 管理領域の限定と manifest の領域外パスの拒否 |
| manifest の更新時期 | 成功時だけ更新 | 完了条件 3 | 全書き込みと検証の後に最後に置き換える |
| 共通原則 | 既存資産の尊重、設定の重複・選択式の構成を増やさない | Issue 本文「重要判断」3 | 新しい設定キーを足さない。オプションは `--dry-run` / `--yes` の 2 つだけ |
| 「新配布物と一致すれば変更なし」「廃止済みで既に無ければ変更なし」 | 衝突にしない | 完了条件 1「新配布物と一致するものは再書き込み不要。再実行は差分なし」の具体化。廃止パスの不在は AI 仮定（種別 2）: 望む最終状態と一致し、途中失敗からの再実行の収束に必要。review-design で確認 | 分類表の 2 行 |
| 終了コードの割り当て | 0 / 1 / 2 / 3 を `kaji init` と同じ意味で使う | AI 仮定（種別 2）。根拠: 未リリースの新コマンドの詳細で、#584 の設計書も同じ扱い（Issue #584 本文の設計書「未決の一方向ドアは無い」節）。完了条件 2 の「非0」を満たす。review-design で確認 | 終了コード表 |
| 対話での辞退 | 何も書かず 0 | AI 仮定（種別 2）。根拠: `kaji init` のラベル確認の辞退（既定 No）が 0（`commands/init.py` `_apply_labels`）。利用者の意図した中止で異常ではない。review-design で確認 | 確認の既定は No。EOF も辞退 |
| 適用後の検証と manifest の関係 | 検証が通ってから manifest を書く。失敗は 3 で manifest は旧のまま | AI 仮定（種別 2）。根拠: 完了条件 3「途中失敗で完了扱いせず」。設定移行は対象外なので、新しい workflow が既存の設定で通らない場合は利用者が直して再実行する。review-design で確認 | 方針の擬似コード |
| 管理領域の限定 | 4 つのディレクトリと `.agents/skills/<name>` だけ | AI 仮定（種別 2）。根拠: `docs/dev/distribution.md` § What ships の配布先。Git 管理の manifest が手編集されても利用者のファイルを消さないため。review-design で確認 | `check_manifest_entries` と同梱側の検査 |
| manifest のパス重複 | 分類の前に破損として exit 1、全件無変更 | 完了条件 2「manifest 不在や破損…では変更せず非0」の具体化。同じパスに異なる旧 sha256 があると「未編集」を一意に判定できず、記録順で編集か削除かが決まるため | `check_manifest_entries`、Small・Medium の重複検証 |
| 公開後の一時ファイル削除失敗 | 適用済みとして続行し、警告と `rm` の案内を出す | AI 仮定（種別 2）。根拠: `kaji init` の `write_shared` と同じ扱いで、公開自体は有効（`fsio.PublishOutcome`）。verify-design・review-code で確認 | 副作用 1、Medium の後処理失敗の検証 |
| 衝突解消の Git 手順 | 編集を Git に保全して手動解消し、更新後に差分を見て必要な変更だけ戻す | Issue の重要判断・完了条件 4 と利用者の簡素化方針。ガイドに自動復旧・自動マージ処理を持たせない | 使用例の手動手順、Large で本体の衝突時の無変更を確認 |
| 空になったディレクトリの削除 | 管理領域の root の手前まで空なら消す | AI 仮定（種別 2）。根拠: 廃止 skill のディレクトリを残さない。空でなければ（利用者のファイルがあれば）残す。review-design で確認 | 副作用 3 |
| manifest スキーマ | `schema: 1` のまま | 既存契約（`repo_init/manifest.py`、`docs/reference/configuration.md`）。永続スキーマの変更は一方向ドアになり得るため変えない | 値だけを書き換える |
| 導入後検証の共通化 | init の `_validate_installed` を共通モジュールへ移す | AI 仮定（種別 2）。内部の関数配置で公開契約は変えない。review-code で確認 | 変更範囲の表 |

未決の一方向ドアは無い: 公開 CLI の形（別コマンド・`--dry-run`・`--yes`）、衝突時の方針、manifest の扱いは Issue の重要判断と完了条件で人が決めている。終了コード・辞退・検証の順序・管理領域は未リリースの新コマンドの中の詳細で、review-design 以降で安く直せる。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（新サブコマンド、`repo_init` への新モジュール、doctor の文言）

### 実行時コードの変更の場合

#### Small テスト

- 分類表の全行: 旧・新・現（無い・新と同じ・旧と同じ・どちらとも違う・別種・親が不正）の組み合わせごとに期待する分類になること。リンクの同じ組み合わせ（期待リンク先・別リンク先・通常ファイル・無い）
- manifest の重複検出: `files` 内の同じパス（同じ sha256・異なる sha256）、`links` 内の同じパス、`files` と `links` の同じパスをそれぞれ検出し、重複の無い manifest では何も返さないこと
- 管理領域の判定: 4 つの領域と `.agents/skills/<name>` を受け入れ、`.kaji/config.toml`・`.kaji/config.local.toml`・`.kaji/manifest.json`・`.gitignore`・`README.md`・`.kaji/wf/custom/x.yaml`・期待形でないリンク先を拒むこと
- `is_noop`: 全パスが変更なしでも manifest のテキストが違えば（版だけ違う）no-op でないこと、一致すれば no-op であること
- 新しい manifest のテキストが `render_manifest(bundle_manifest(新配布物))` と一致すること（往復）
- 引数の解析: `--dry-run`・`--yes` の既定値と組み合わせ

#### Medium テスト

`load_bundle_from` で読める偽の配布データを 2 版（v1・v2）作る fixture を用意し、`tmp_path` の git repo に v1 を導入（`kaji init` の書き込みと同じ manifest）してから、`UpdateEnvironment` に v2 を差し替えて `run_update` を呼ぶ。v2 は「内容が変わったファイル」「廃止したファイルと skill（リンクを含む）」「新規の skill（リンクを含む）」「変わらないファイル」を含む。

- 確認: 対話で `y` → 0、更新・削除・追加・リンクの増減がツリーに反映され、manifest が v2 の内容とバイト一致、独自 skill・設定・`.gitignore`・利用者の文書がバイト一致
- 辞退: 対話で `n`・EOF → 0、ツリー全体のスナップショットが前後で一致
- 非対話: `--yes` なし → 2、予定を表示しツリー不変。`--yes` → 0 で適用
- `--dry-run`: 予定（追加・更新・削除・衝突の一覧）を表示し、ツリー不変、`ask` が呼ばれない
- 衝突: 編集・手動削除・新規パスの占有・種別違い・親が不正（`.claude/skills` が repo 外を指すリンク）のそれぞれで 1、ツリーと repo 外のリンク先がスナップショット一致、一覧に分類と対処。衝突と通常の更新が混在しても何も書かないこと
- manifest: 不在・JSON 破損・スキーマ違反・管理領域外のパス・`.kaji` がリンクのそれぞれで 1、ツリー不変
- manifest の重複: 同じファイルに旧 sha256 A と B を記録し（現状は B、v2 で廃止）、ほかのパスに通常の更新・追加・削除がある状態で 1。重複したパスと 2 つの値が一覧に出て、ツリー全体（重複したパスを含む）がスナップショット一致。`links` 内の重複、`files` と `links` の重複でも同じ
- 同梱資材が無い・壊れている: 3、ツリー不変
- 途中失敗（公開前、操作ごとに期待を分ける）。いずれも 3、manifest は旧のまま、適用済みの一覧と復旧手順を表示すること。I/O 失敗（下の 5 つ）は、注入を外して再実行すると 0 で v2 に収束すること:
  - 追加（一時ファイルの書き込み・fsync・`os.link` の各段階で `OSError`）: 失敗したパスの最終パスが存在せず、一時ファイルも残らない
  - 既存ファイルの置換（`atomic_replace_existing` の書き込み・fsync・`os.replace` で `OSError`）: 失敗したパスは旧の内容と権限のまま、一時ファイルが残らない
  - 削除（`os.unlink` で `OSError`）: 失敗したパスは旧の内容のまま残る
  - リンクの追加・削除（`os.symlink` / `os.unlink` で `OSError`）: 失敗したリンクは操作前の状態（無い / 旧のリンク先）のまま
  - manifest の置換（`atomic_replace_existing` で `OSError`）: `.kaji/manifest.json` は旧の内容のままバイト一致し、一時ファイルが残らない。ほかの資材は v2 に適用済みで、再実行は manifest だけを書いて 0
  - `.kaji` の種別変化（承認待ちの間・適用後・検証後に、`.kaji` を repo 外へ移して元の位置をそのディレクトリへのリンクにする）: 3、repo 外の内容はスナップショット一致（manifest を書かない）。リンクを戻して再実行すると 0 で v2 に収束する
  - 設定を読めない（`.kaji/config.toml` が不正な UTF-8）: 検証失敗として 3、適用済み一覧と復旧手順を表示し manifest は旧のまま。設定を直して再実行すると 0
- 同梱 index の破損（ファイルの重複・skill の重複・skill が 0 件）: 3、再インストールの案内、ツリー無変更
- manifest の NUL（パス・リンク先に `\u0000`）: 1、破損箇所と Git の復元手順を表示し、ツリー無変更
- 編集されたリンク（廃止予定と継続の skill リンクを別の skill に向ける）: 1、現在と導入時のリンク先、リンクを戻す手順を表示。手順どおりに戻して再実行すると 0
  - 書き込み直前の再確認の不一致（計画後に利用者が対象ファイルを編集・削除・作成した。I/O 失敗ではないので「再実行で 0」の対象外）: 検出したパスに触れず、利用者の変更（編集後の内容・削除・作成したファイル）がそのまま残る。直後の再実行は、旧とも新とも違う編集は `edited`、記録済みパスの削除は `deleted`、新規パスに作ったファイルは `occupied` の衝突として 1 を返し、ツリーは無変更（スナップショット一致）。その変更を手で解消（配布時の内容へ戻す・ファイルを移す）してから再実行すると 0 で v2 に収束する
- 公開後の後処理失敗: 追加の 1 ファイルで一時ファイルの unlink だけを失敗させる → 0、そのパスは v2 の内容で公開済み、ほかの適用も完了し manifest は v2、標準エラーに公開済みのパス・残った一時ファイルのパス・`rm` の案内が出ること。再実行は "already up to date"（一時ファイルは分類に影響しない）。同じ警告の後に別のパスで公開前の失敗を起こした場合は 3 で、警告と適用済み一覧の両方が出ること
- 検証失敗: v2 の公式 workflow が既存の設定で通らない形 → 3、manifest は旧のまま。設定を直して再実行すると manifest だけが書かれて 0
- 再実行: 成功後の再実行で 0、"already up to date"、ツリーと manifest がバイト一致（書き込みなし）
- doctor の版表示: 更新前は `check_manifest` が WARN（記録された版と実行中の版の不一致、next に `kaji update --dry-run`）、更新後は OK（版の注記なし）
- 空ディレクトリ: 廃止 skill のディレクトリが消え、利用者のファイルを置いたディレクトリは残る

#### Large テスト

`tests/test_repo_init_large_local.py` と同じ方法（`uv build --no-build-isolation` でオフラインに wheel を作り、専用の `uv venv` に `--offline` で入れ、`gh`・`claude`・`codex` はスタブ）で、インストールした `kaji` を subprocess として実行する（`large`・`large_local`）。

- 外部の git repo で `kaji init --profile claude-only` → commit。旧版の配布を模して、管理対象の 1 ファイルを別内容にして manifest の sha256 と `kaji_version` を書き換え、廃止扱いの skill（ファイル・リンク・manifest の記録）を足し、同梱の 1 skill をファイル・リンク・記録ごと除いて（新規扱い）commit する
- `kaji update --dry-run` が一覧を表示して 0・ツリー不変、`--yes` なしの非対話が 2・ツリー不変、`kaji update --yes` が 0 で同梱資材に一致し manifest が更新されること、再実行で差分なし（`git status --porcelain` が commit 後に空のまま）、`kaji doctor` の manifest 行に版の不一致が出ないこと
- 管理対象を 1 つ編集した状態で `kaji update --yes` が 1 で、ツリーが不変であること
- 実際の同梱資材の全パスが管理領域に収まること（管理領域外の検出が起きないこと）
- 外部サービスへの接続・課金は無い（GitHub API は使わず、ラベルにも触れない）

### 長時間 acceptance の配置

- 該当なし。根拠: nested `kaji run`、外部 agent を含む dogfooding、修正ごとの新環境での再受け入れはない。Large は既存の `tests/test_repo_init_large_local.py` / `test_doctor_large_local.py` と同じ型の pytest で、wheel のビルドとインストールを 1 回（module scope の fixture）にまとめ、1 回の実行は implement ステップの timeout（`.kaji/wf/official/dev.yaml` で 6000 秒）の 25%（1500 秒）を、より厳しい既定の 2400 秒の 25%（600 秒）でも十分に下回る見込み（既存の large_local と同程度）

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|---|---|---|
| docs/guides/adopting-kaji.md | あり | 完了条件 4。英語の導入ガイドに「Updating kaji's assets」節（`uv tool upgrade` → `kaji update --dry-run` → `kaji update`、分類と衝突の一覧、衝突解消の Git 手順、途中失敗の復旧、終了コード）を追加。「manifest は初回だけ書く」の記述を更新 |
| docs/reference/configuration.md | あり | `.kaji/manifest.json` の「written only on the first install / never rewrite」を「`kaji init` は初回だけ書き、`kaji update` が成功時に書き換える」に更新 |
| docs/dev/distribution.md | あり | 同梱データの読み手に `kaji update` を加え、import 境界（`commands.update`）を更新 |
| docs/dev/distribution.ja.md | あり | 英語版と同じ |
| README.md / README.ja.md | あり | 「Update kaji」節に `uv tool upgrade` の後の `kaji update` を追加 |
| llms.txt | あり | コマンド一覧に `kaji update` を追加 |
| INSTALL.md | なし | 初回導入の手順で、更新は adopting-kaji.md の節へ誘導済みの README を参照する。必要なら implement で 1 行のリンク追加を判断 |
| CHANGELOG.md | あり | Unreleased に `kaji update` を追加 |
| docs/adr/ | なし | 新しい技術選定はない（同梱資材・manifest・fsio の既存の仕組みを使う） |
| docs/ARCHITECTURE.md | あり | `repo_init/` の行（99 行付近「imported only by commands/init.py and doctor/」）と層の説明（175〜180 行付近「only `commands/init.py` and `doctor/` import `repo_init/`」「only `kaji init` can」）を、`commands/update.py` も `repo_init/` を import し同梱資材を読むことに合わせる。モジュール一覧に `repo_init/update.py`・`commands/update.py`・`commands/install_validation.py` を加える |
| docs/ARCHITECTURE.ja.md | あり | 158〜161 行付近の `distribution/` の境界の説明（「ほかの module からは import されない」）を、英語版と同じ実際の許可境界（`repo_init/` だけが import し、`repo_init/` を import するのは `commands/init.py`・`commands/update.py`・`doctor/`）に合わせる |
| docs/dev/（workflow・テスト規約） | なし | 開発ワークフローは変わらない |
| docs/cli-guides/ | なし | `kaji init` / `kaji doctor` と同じく利用者向けの説明は docs/guides/adopting-kaji.md に置く |
| AGENTS.md | なし | 規約の変更はない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| Issue #673 本文 | https://github.com/apokamo/kaji/issues/673 | 完了条件 1〜6、重要判断（init と更新の分離・ハッシュで保護・`--dry-run`・確認後の適用・非対話は `--yes` のみ・衝突時は全体保留）、スコープ境界 |
| Issue #584（`kaji init` の要件と設計書） | https://github.com/apokamo/kaji/issues/584 | manifest は Git 管理で配布資材だけを追跡し、設定・利用者文書は追跡しない。manifest の範囲に agent 定義と `.kaji/docs/` を含めたのは「更新（#673）で扱えるように」 |
| manifest モデル | `kaji_harness/repo_init/manifest.py` | `RepoManifest`（`schema: 1`・`kaji_version`・`files`・`links`）、`RepoPath` の正規化検証、`parse_manifest` / `render_manifest` |
| 共有ファイルの生成 | `kaji_harness/repo_init/shared.py` | `bundle_manifest`（同梱 index の path・sha256 を写す）、`skill_link`、リンクをたどらない `_ensure_dirs` |
| 状態判別 | `kaji_harness/repo_init/state.py` | `lstat` による 5 分類（absent / same / different / wrong kind / invalid parent）と祖先検査 |
| 同梱資材 | `kaji_harness/distribution/__init__.py` | `load_bundle()` はインストール済みデータを読みハッシュを照合する。editable install では `BundleUnavailableError`、正本へのフォールバックなし |
| 配布の仕組み | `docs/dev/distribution.md` § What ships | 配布先は `.kaji/wf/official/`・`.claude/skills/`・`.claude/agents/`・`.kaji/docs/`。同梱データの読み手と import 境界 |
| `kaji init` の CLI | `kaji_harness/commands/init.py` | 対話判定（stdin と stdout が端末）、`_fail` の表示形式、ラベル確認の辞退が 0、導入後検証 `_validate_installed`、終了コード 0/1/2/3 |
| 書き込み手順 | `kaji_harness/fsio.py` | `atomic_publish_new_bytes`（一時ファイル + `os.link`、既存なら失敗。公開後の一時ファイルの unlink 失敗は例外にせず `PublishOutcome.cleanup_error` に入れて返す、L110–153）、`atomic_replace_existing`（一意名の一時ファイル + 権限を保つ `os.replace`） |
| doctor の manifest 検査 | `kaji_harness/doctor/checks.py` `check_manifest` | manifest の `kaji_version` が実行中の版と違うと WARN。現状の next は導入ガイドを参照するだけ |
| import 境界 | `tests/test_layer_imports.py` | `repo_init` を import してよいのは `commands.init` と `doctor` だけ |
| 利用者向けガイド | `docs/guides/adopting-kaji.md` | 「manifest は初回だけ書き、再実行では書き換えない」、終了コード表、停止時の復旧手順の書き方 |
| ADR 008 | `docs/adr/008-no-backward-compat-layer.md` | skill は下流で編集される前提で、新版ファイルの再コピーは普遍的な対処にならない。互換レイヤを書かない |
| テスト規約 | `docs/dev/testing-convention.md` | S/M/L の定義、`large_local` の印、省略理由の制限 |
| Python `os.replace` / `os.link` / `os.unlink` / `os.rmdir` | https://docs.python.org/3/library/os.html#os.replace | `os.replace`: 宛先が存在すれば置き換え、成功すれば原子的（POSIX）。`os.rmdir` は空でないディレクトリで `OSError` |
| git restore | https://git-scm.com/docs/git-restore | 作業ツリーのパスを指定した版（既定はインデックス）の内容に戻す。配布時の版への復元と途中失敗の取り消し手順の根拠 |
| git show / git log | https://git-scm.com/docs/git-show 、https://git-scm.com/docs/git-log | `git show <rev>:<path>` で過去の commit の内容を取り出し、`git log -- <path>` でそのパスを変えた commit を列挙する。記録された sha256 と一致する配布時の版を探す手順の根拠 |
| `init` の一時ファイル警告 | `kaji_harness/repo_init/shared.py` `write_shared`（L239–244） | `cleanup_error` を失敗にせず `WriteReport.warnings` に集めて表示する既存の扱い。update も同じ扱いにする |

# [設計] 公式 workflow・skill・プロファイル雛形を PyPI 配布物に同梱する

Issue: #670

## 概要

`.kaji/wf/official/` と `.claude/skills/` を正本とし、明示的な allowlist で選んだ公式資材とプロファイル雛形を、
ビルド時に kaji の wheel / sdist へ同梱する。インストール済みの kaji から、repo の clone や starter の追加取得なしに、
CLI と同じ版の資材を Python API で取り出せるようにする。

## 背景・目的

### 現状の問題

- 公式 workflow と skill は repo の `.kaji/wf/official/`・`.claude/skills/` にしかない。`pyproject.toml` は
  `kaji_harness*` と `assets/interactive-terminal/wrapper.sh` しか配らない（`[tool.setuptools.packages.find]`・
  `[tool.setuptools.package-data]`）。
- 利用者は starter を手でコピーするため、CLI と資材の版がずれる。
- #612（ADR 014）以降、tier を使う公式 workflow は `.kaji/config.toml` の `[profiles]` が無いと `kaji validate` も
  `kaji run` も失敗する。導入時に、配る workflow の tier をすべて定義したプロファイルが必要になる。

### ユースケース

- 既存 GitHub repo の利用者として、`uv tool install kaji` だけで、CLI と同じ版の公式 workflow・skill・プロファイル雛形を
  得たい。そうすれば後続の `kaji init`（#584）が starter の clone なしに導入できる。
- kaji の保守者として、新しい skill を足したときに「配るか・配らないか」を 1 か所で決めたい。決め忘れ、参照切れ、
  配ってはいけないもの（starter 保守、Herdr、リリース用など）の混入は `make check` で止まってほしい。
- リリース担当として、wheel と sdist のどちらから入れても同じ資材が入ることを、公開前に確かめたい。

### 代替案と採らなかった理由

| 代替案 | 採らなかった理由 |
|---|---|
| 資材のコピーを `kaji_harness/` の下に commit する | 正本と二重管理になる。Issue の完了条件「二重編集を要しない」に反する |
| `kaji_harness/` 内から正本へ symlink を張る | setuptools の sdist / wheel での symlink の扱いが環境依存で、Windows でも壊れる |
| 実行時に GitHub から取得する | 「追加取得なし」に反する。ネットワークが要り、版の一致も保証できない |
| starter を同梱する | starter は言語ごとの品質ゲートを含む別物で、Issue のスコープ外（starter 公開の変更は含めない） |
| 取り出し用の公開 CLI（例: `kaji bundle export`）を足す | 公開 CLI の契約は one-way door になりやすい。利用者向けの入口は #584 の `kaji init` が担う。本 Issue は内部 Python API に留める |

## インターフェース

### 入力

1. **配布 allowlist**（新規・commit 対象）: `kaji_harness/distribution/allowlist.toml`
   - 配布資材を選ぶ唯一の一覧。保守者が編集する。
   - 形（概略）:

     ```toml
     schema = 1

     [workflows]           # 公式 workflow。.kaji/wf/official/*.yaml はすべてここに載せる
     include = [".kaji/wf/official/dev.yaml", ".kaji/wf/official/docs.yaml", ".kaji/wf/official/incident.yaml"]

     [skills]              # .claude/skills/ 直下のディレクトリは include か exclude のどちらか一方に必ず載せる
     include = ["_shared", "kaji-issue-design", ...]
     [skills.exclude]      # 除外理由の区分 → 名前の一覧
     starter = ["kaji-update-starter", "kaji-review-starter-update", "kaji-release-starter"]
     herdr = ["kaji-herdr-kaji-launch"]
     release = ["kaji-release"]
     maintainer = ["kaji-maintainer-sweep", "kaji-run-verify", "kaji-run-watched", "kaji-watch-triage", "kaji-series-create", "kaji-review-poll"]
     custom = ["kaji-issue-small-change-execute", "kaji-issue-small-change-review", "kaji-worktree-prepare"]

     [agents]              # .claude/agents/*.md も include か exclude のどちらかに載せる
     include = [".claude/agents/kaji-code-reviewer.md", ".claude/agents/kaji-incident-reviewer.md"]

     [docs]                # 同梱資材が参照する docs/… パスは、次のどれか 1 つに必ず分類する
     bundle = ["docs/dev/implement-quickref.md", "docs/dev/baseline-check.md", ...]   # 配布物に入れる kaji 文書（必須の読み込み先）
     reference = ["docs/ARCHITECTURE.md", ...]   # 説明のための参照。版を固定した URL に置き換える
     destination = ["docs/README.md", ...]       # 導入先 repo 自身の文書を指す（そのまま残す）
     placeholder = ["docs/xxx/yyy.md", "docs/adr/NNNN-title.md", ...]   # 書式例（実在を求めない）

     [profiles]            # 初期化専用のプロファイル雛形
     source = ".kaji/config.toml"
     include = ["default", "claude-only", "codex-only"]

     [forbidden]           # 決して同梱しないもの（混入検出用。名前の完全一致とパスの前方一致で判定）
     skills = ["kaji-update-starter", "kaji-review-starter-update", "kaji-release-starter", "kaji-herdr-kaji-launch", "kaji-release"]
     paths = [".kaji/config.local.toml", ".kaji/wf/custom/", ".kaji/series/", ".env"]
     ```

   - 初期の `[skills] include`（根拠は「方針」§ 同梱対象の決め方）:
     - 公式 dev: `kaji-issue-review-ready`, `kaji-issue-fix-ready`, `kaji-issue-start`, `kaji-baseline-precheck`,
       `kaji-issue-design`, `kaji-issue-review-design`, `kaji-issue-fix-design`, `kaji-issue-verify-design`,
       `kaji-issue-implement`, `kaji-issue-review-code`, `kaji-issue-fix-code`, `kaji-issue-verify-code`,
       `kaji-i-dev-final-check`, `kaji-i-pr`, `kaji-review`, `kaji-pr-fix`, `kaji-pr-verify`, `kaji-issue-close`
     - 公式 docs: `kaji-i-doc-update`, `kaji-i-doc-review`, `kaji-i-doc-fix`, `kaji-i-doc-verify`, `kaji-i-doc-final-check`
     - 公式 incident: `kaji-incident-investigate`, `kaji-incident-review`, `kaji-incident-fix`, `kaji-incident-verify`,
       `kaji-incident-report`, `kaji-incident-cycle`
     - 起票・要件整理・PR レビュー: `kaji-issue-create`, `kaji-grill-me`, `show-and-grill`, `kaji-review-cycle`
     - 共有資料: `_shared`
2. **正本**: `.kaji/wf/official/*.yaml`、`.claude/skills/<name>/**`、`.claude/agents/<name>.md`、
   プロファイル雛形の元になる `.kaji/config.toml` の `[profiles.<name>.tiers]`。
3. **ビルド**: `uv build` / `python -m build` など PEP 517 のビルド。sdist からの wheel ビルドも含む。

### 出力

1. **wheel と sdist に入る配布データ**（生成物・git 管理外）: `kaji_harness/distribution/data/`
   - `files/<導入先の相対パス>`: 各資材のバイト列。導入先パスは正本の repo 相対パスと同じ
     （`.kaji/wf/official/dev.yaml`、`.claude/skills/kaji-issue-design/SKILL.md` など）。ただし先頭のドットディレクトリは
     パッケージデータでの扱いを避けるため、格納時だけ別名にする（例: `files/kaji/wf/official/dev.yaml`）。
     対応は `index.json` が持ち、利用者は導入先パスだけを見る。
   - `files/kaji/docs/<docs 以下のパス>`（導入先 `.kaji/docs/<docs 以下のパス>`）: `[docs] bundle` の kaji 文書。
     導入先の `docs/` には置かない（既存資産を上書きしない）。
   - `profiles.toml`: プロファイル雛形。`[profiles.<name>.tiers]` の表だけを含み、`[provider]`・`[execution]`・
     `[paths]`・`[watch]` などは含まない。冒頭に「初期化専用・kaji の実行時は読まない」旨のコメントを置く。
   - `index.json`: `{"schema": 1, "kaji_version": "...", "skills": [...], "files": [{"path": "<導入先パス>", "sha256": "..."}]}`。
     `skills` は Codex 用の `.agents/skills/<name>` を張る対象の一覧（張るのは #584 の init）。
2. **内部 Python API**（新規）: `kaji_harness.distribution`
   - `load_bundle() -> Bundle`: インストール済みの配布データを読む。`index.json` は Pydantic モデル `BundleIndex`
     （`extra="forbid"`、`schema: Literal[1]`）で `model_validate_json()` により検証する。
   - `Bundle.kaji_version: str`、`Bundle.skills: tuple[str, ...]`
   - `Bundle.files() -> tuple[BundledFile, ...]`（`path: PurePosixPath`、`sha256: str`、`read_bytes() -> bytes`）
   - `Bundle.profiles_template() -> str`
   - 読み込み時に `index.json` の sha256 とデータの実体を照合する。
3. **保守用の検査関数**（新規）: `kaji_harness.distribution._builder`。allowlist は Pydantic モデル `DistributionAllowlist`
   （`extra="forbid"`、`schema: Literal[1]`、名前とパスの形式の検証）で、`tomllib.loads()` の結果を `model_validate()` に渡して検証する
   - `plan_bundle(repo_root: Path) -> BundlePlan`: allowlist と正本から、配る全ファイルとハッシュ、プロファイル雛形を決める。
   - `check_sources(repo_root: Path) -> list[BundleProblem]`: 下記「エラー」の検査をすべて行い、問題の一覧を返す。
   - `write_bundle(plan: BundlePlan, out_dir: Path) -> None`: ビルド出力先に配布データを書く。
   - `BundlePlan` / `BundleProblem` は検証済みデータを受ける内部構造なので `@dataclass(frozen=True)`。
4. **ビルドフック**（新規）: `setup.py` の `cmdclass` で `build_py` と `sdist` を拡張する。`[build-system] requires` に
   `pydantic>=2` を足し、`setup.py` はソースツリーを `sys.path` の先頭に置いて `kaji_harness.distribution._builder` を import する
   （`kaji_harness/__init__.py` は docstring だけで、`_builder` が辿る `kaji_harness.errors` も標準ライブラリだけを import する）。
   - repo の正本がある場所からのビルドでは `plan_bundle` → `check_sources` → `write_bundle` をビルド出力
     （`build_lib` と sdist の release tree）にだけ書く。ソースツリーの `kaji_harness/distribution/data/` には書かない。
   - 正本が無い場所（sdist を展開した場所）からの wheel ビルドでは、sdist に入っている配布データをそのまま使い、
     `index.json` のハッシュを照合する。
   - `check_sources` が問題を返したらビルドを失敗させる。
5. **副作用**: なし（実行時にファイルを書かない。導入先への書き込みは #584 の責務）。

### 使用例

```python
# #584 の kaji init や、repo 外での確認スクリプトからの利用
from kaji_harness.distribution import load_bundle

bundle = load_bundle()
assert bundle.kaji_version == importlib.metadata.version("kaji")
for f in bundle.files():
    target = repo_root / f.path          # 例: .claude/skills/kaji-issue-design/SKILL.md
    ...                                  # 衝突判定と書き込みは init の責務
profiles = bundle.profiles_template()   # init が .kaji/config.toml へ書く元
```

```bash
# 保守者・make check（pytest 経由）での検査
python -c "from pathlib import Path; from kaji_harness.distribution._builder import check_sources; print(check_sources(Path('.')))"
```

### エラー

例外はすべて `kaji_harness/errors.py` の `HarnessError` 階層に置く: `DistributionError(HarnessError)` を基底とし、
`AllowlistError`（allowlist の読み込み・検証の失敗。Pydantic の `ValidationError` を包む）、`BundleUnavailableError`、
`BundleIntegrityError`（`index.json` の検証失敗も包む）をその下に置く。`check_sources` の検査結果は例外ではなく
`BundleProblem` の一覧で返し、ビルドフックはそれが空でなければ `DistributionError` を送出する。

| 状況 | 振る舞い |
|---|---|
| editable install など、配布データが無い環境で `load_bundle()` | `BundleUnavailableError`（配布データが無いこと、wheel / sdist からの導入が要ることを示す）。正本へ暗黙にフォールバックしない |
| `index.json` とデータの sha256 が不一致、`schema` が未知、`path` が正規化済みの repo 相対パスでない（`..`・`.`・空の要素） | `BundleIntegrityError` |
| allowlist が TOML として読めない、未知のキー、`schema` 不一致、名前の形式違反 | `AllowlistError`（ビルドも失敗） |
| allowlist の項目が正本に無い | `check_sources` が `missing_source` を返す（ビルドも失敗） |
| `.claude/skills/` 直下・`.claude/agents/` のファイルが include / exclude のどちらにも無い、または両方にある | `unclassified` / `ambiguous` |
| `.kaji/wf/official/*.yaml` が `[workflows] include` に無い | `unclassified` |
| include した workflow の `skill:` が include に無い | `broken_reference` |
| include したファイルの Markdown 相対リンク、または `.claude/skills/<name>`・`.claude/agents/<name>.md` のパス参照が、配布物の外を指す・存在しない | `broken_reference` |
| 同梱資材に現れる `docs/….md` パスが `[docs]` のどの区分にも無い、`bundle`・`reference` の文書が正本に実在しない（`destination`・`placeholder` は導入先で用意される文書なので実在を要求しない）、`bundle` の文書がさらに参照する `docs/` パスが未分類（推移的な依存） | `unclassified_doc` / `broken_reference` |
| `[forbidden]` の skill・パスが include に入る | `forbidden` |
| プロファイル雛形が `[profiles]` 以外の表を持つ、指定外のプロファイルを持つ、指定したプロファイルが元に無い | `template_contamination` |

## 制約・前提条件

- **正本と allowlist**（人間決定）: 正本は `.kaji/wf/official/` と `.claude/skills/`。配布対象は明示的な allowlist で管理し、
  starter・plugin も同じ正本から必要分を選ぶ。資材のコピーは commit しない。
- **ADR 014 決定 2 との関係**（人間決定）: モデル名入りの雛形は初期化専用。`kaji validate`・`kaji run`・再開
  （`kaji recover`・`kaji watch retry`・series の再開）は雛形を暗黙に参照せず、tier の対応が無ければ今までどおりエラー。
- **依存方向**: `kaji_harness.distribution` が import してよい kaji モジュールは `kaji_harness.errors` だけ。外部依存は
  pydantic（kaji の既存の実行時依存）と標準ライブラリ。逆に、設定・プロファイル・
  workflow・実行・再開の層（`config`, `profiles`, `workflow`, `preflight`, `runner`, `recovery`, `cli_main` の validate / run）
  は `kaji_harness.distribution` を import しない。
- **ビルド環境**: 隔離ビルド環境に入るのは `[build-system] requires`（setuptools, wheel, 追加する pydantic）だけ。
  `_builder` は pyyaml を使わない（workflow YAML の `skill:` 参照は検査用で、ビルド時の検査では行単位で抽出し、
  実 repo に対する Medium テストでは既存の workflow ローダーで読んだ結果と突き合わせる）。
- **信頼境界**: allowlist（保守者が書く TOML）と `index.json`（ビルドで書き、実行時に読み戻す成果物）は Pydantic で検証する
  外部入力・永続成果物。検証後の `BundlePlan` などは dataclass。正本のファイル内容（skill の Markdown など）は配るバイト列で、
  検証対象は参照の解決だけ。
- **Python**: `requires-python >= 3.11`（`tomllib` を使える）。
- **Codex 用ディレクトリ**: `.agents/skills/` の symlink は配らない（symlink を配布物に入れない）。`index.json` の `skills` を
  元に導入側が張る。Codex の preflight は `.agents/skills/<skill>/SKILL.md` を探す（`kaji_harness/preflight.py`）。
- **スコープ外**: `kaji init`、導入先の `.kaji/manifest.json`、ラベル作成、plugin 実装、starter の公開・同期方式の変更（#584 以降）。
  配布元の一覧（本 Issue の allowlist / `index.json`）と導入先のハッシュ記録（#584 の manifest）は別の用途として分ける。

## 方針

### 1. 同梱対象の決め方

1. 公式 workflow: `.kaji/wf/official/` の 3 本すべて。`.kaji/wf/custom/` は除外。
2. 公式 workflow の `skill:` が指す skill（実測: dev 18、docs 13、incident 5。`review-poll` は `exec: [kaji, pr, review-poll]` で
   skill ではない）と、その skill が辿る `_shared` と `.claude/agents/` のレビュー用 agent 定義。
3. 人間決定の「起票・要件整理・PR レビュー用 skill」: `kaji-issue-create`、`kaji-grill-me`・`show-and-grill`、`kaji-review-cycle`。
   incident の手動入口 `kaji-incident-cycle` は「公式 incident の依存一式」に含める。
4. 除外: starter 保守、Herdr、リリース用、保守専用（watch / series / sweep / run-verify、使われていない `kaji-review-poll`）、
   custom（dev-small 用）。onboarding の skill は追加時に allowlist へ登録する。

### 2. 検査（`make check` で止める）

`check_sources(repo_root)` を pytest の small / medium テストから実 repo に対して呼ぶ。`make check` は pytest を含むので、
正本との差分（未分類・正本の欠落）、参照切れ、対象外の混入はここで止まる。

参照の検査対象は構造的な参照だけにする。

- workflow YAML の `skill:`
- Markdown の相対リンク（`[..](相対パス)`。アンカーは除いてファイルの存在を見る）
- 本文中の `.claude/skills/<name>`・`.claude/agents/<name>.md` のパス

本文で除外 skill の名前に触れているだけの箇所（例: `kaji-issue-close/templates/follow-up-issue.md` が `kaji-maintainer-sweep` に言及する。
実測で `kaji-release`・`kaji-maintainer-sweep`・dev-small 系の 3 skill への言及が数ファイルにある）は参照切れにしない。任意機能の案内であり、無くても公式 workflow は動くため。

### 3. 同梱資材が参照する kaji 文書（`docs/`）の扱い

同梱候補の skill・agent 定義には `docs/…` への参照が多い（実測: Markdown リンクと本文のパスを合わせて `shared_skill_rules.md` 52、
`workflow_completion_criteria.md` 26、`documentation_update_criteria.md` 17、`baseline-check.md` 13、`workflow-authoring.md` 9 など）。
このうち `kaji-issue-implement/SKILL.md:44` の「At the start, Read only implement-quickref.md」や 140–141 行の baseline 規約のように、
skill が読み込みを指示する文書は手順の一部で、導入先で解決できなければ公式 workflow が成り立たない。また `implement-quickref.md`
自身も別の docs を指す。導入先には kaji の `docs/` が無く、`main` の URL では CLI と版がずれる。そこで次のようにする。

1. **区分**: 同梱資材に現れる `docs/….md` パス（Markdown リンクと本文のパスの両方）を allowlist の `[docs]` で 1 つに分類する。
   - `bundle`: skill・agent が読み込みを指示する kaji 文書と、その文書がさらに読み込みを指示する文書（推移的に閉じる）。
     配布物に入れ、導入先では `.kaji/docs/<docs 以下のパス>` に置く。
   - `reference`: 説明のためだけの参照（ADR、ARCHITECTURE など）。版を固定した URL
     `https://github.com/apokamo/kaji/blob/v<kaji の版>/docs/…` に置き換える。リリースのタグ名（`v0.9.1` など）と同じ形。
   - `destination`: 導入先 repo 自身の文書を指すもの（docs 系 skill が更新する `docs/README.md` など）。書き換えない。
   - `placeholder`: 書式例（`docs/xxx/yyy.md`、`docs/adr/NNNN-title.md` など）。書き換えない。
   区分は保守者の判断で、`bundle` に入れるかの基準は「skill が Read・読み込み・source of truth として参照を指示しているか」。
   初期の `bundle` は `implement-quickref.md`・`baseline-check.md`・`shared_skill_rules.md`・`workflow_completion_criteria.md`・
   `documentation_update_criteria.md`・`workflow-authoring.md` と、それらから推移的に指示される文書。最終的な一覧は実装時に
   上記の基準で全参照を分類して決め、未分類が残ればビルドと `make check` が止まる。
2. **書き換え**: 正本は書き換えない（kaji repo では従来どおり `docs/` を辿る）。ビルド時に `plan_bundle` が、同梱する Markdown の
   `bundle` 文書への参照（相対リンクと本文のパス）を導入先の `.kaji/docs/…` への参照に、`reference` 文書への参照を版固定 URL に
   決定的に変換する。本文のパス文字列の変換は `docs/` で始まるものだけを対象にする。
   相対リンクは、同梱する全 Markdown について一律に**再計算**する: (1) リンク元の正本パスからリンク先を正本の repo 相対パスに解決し
   （`..` の正規化、アンカーは分離して保持）、(2) その正本パスを導入先パスに写す（正本→導入先の対応は `plan_bundle` が全ファイルについて持つ。
   `docs/<x>` → `.kaji/docs/<x>`、`.claude/skills/<x>`・`.claude/agents/<x>`・`.kaji/wf/official/<x>` は同じパス）、
   (3) リンク元の導入先パスからの相対パスを作り直し、アンカーを付け直す。写像先が無いもの（同梱しない資材）は `reference` なら版固定 URL、
   それ以外は `broken_reference`。この規則により、移設される文書から `docs/` 外の同梱資材へのリンク（例: `docs/dev/shared_skill_rules.md:32` の
   `../../.claude/skills/_shared/rebuttal.md` は、導入先 `.kaji/docs/dev/shared_skill_rules.md` から `../../../.claude/skills/_shared/rebuttal.md`）も
   導入先で正しく解決する。導入先パスが正本と同じで相対関係も変わらないリンクは結果的に元の文字列のまま（バイト一致を保つ）。
   同梱する `bundle` 文書自身にも同じ変換をかける。
3. **正本との差分の意味**: 変換を受けないファイルは正本とバイト一致、変換を受けるファイルは「正本 + 決定的な変換」の結果と一致する
   ことを検査する（`plan_bundle` が唯一の生成元）。

この方式で二重編集は生じない（文書の正本は `docs/` のまま）。導入先の既存 `docs/` は上書きしない。

### 4. プロファイル雛形

ビルド時に `.kaji/config.toml` から allowlist の `[profiles] include` の表だけを取り出して `profiles.toml` を作る。
モデル名を変えるときは `.kaji/config.toml` を 1 か所直せばよい（二重編集なし）。`[provider]`（repo 名）・`[watch]`・
`config.local.toml` は元から読まない。

### 5. wheel と sdist の同一性

- sdist には正本ではなく生成済みの配布データを入れる（sdist の release tree に `write_bundle`）。sdist から作る wheel は
  それをそのまま使う。
- `scripts/verify-packaging.sh`（`make verify-packaging`）を拡張する: 一時ディレクトリで sdist と、ソースツリーから直接の wheel、
  sdist から作った wheel をビルドし、別々の一時 venv に依存込みで入れる（`make verify-packaging` は通常の取得、Large テストは `--offline`）。repo 外の cwd から `python -I` で
  `load_bundle()` を呼び、`index.json` とファイルの実体が互いに一致し、`plan_bundle(repo_root)` の結果とも一致することを確かめる。
- `.github/workflows/publish-pypi.yml` の `uv build --no-sources` の後に、同じ確認スクリプトを dist に対して実行する（CI での検出）。

### 6. ADR 014 と回帰テスト

- ADR 014 に改訂の節を足す: 決定 2 の「kaji 本体はモデル名を持たない」の例外として、初期化専用の雛形を配布データとして持つ。
  実行・再開・検証は雛形を参照せず、プロファイルが無ければエラーのまま。
- 回帰テストで、(a) 依存方向（実行系が `kaji_harness.distribution` を import しない）、(b) 配布データがある環境でも
  `[profiles]` の無い repo の validate と run の開始と再開のプロファイル解決がエラーになること、を固定する。

### 7. 影響するファイル（予定）

- 新規: `kaji_harness/distribution/__init__.py`, `_builder.py`, `allowlist.toml`, `setup.py`, `docs/dev/distribution.md`（と `.ja.md`）
- 変更: `pyproject.toml`（package-data）, `.gitignore`（`kaji_harness/distribution/data/`）, `scripts/verify-packaging.sh`,
  `.github/workflows/publish-pypi.yml`, `[build-system] requires`, `kaji_harness/errors.py`（`DistributionError` 系）, ADR 014, 下記「影響ドキュメント」
- テスト: `tests/test_distribution_*.py`, `tests/test_layer_imports.py`（拡張）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 正本と配布対象の選び方 | `.kaji/wf/official/` と `.claude/skills/` が正本。明示的な allowlist で選ぶ。starter・plugin も同じ正本から選ぶ | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | allowlist を `kaji_harness/distribution/allowlist.toml` に置き、未分類を検査で止める。コピーは commit せずビルド時に生成 |
| 同梱する範囲 | 公式 dev/docs/incident の依存一式、起票・要件整理・PR レビュー用 skill と共有資料。保守専用・custom・内部設定は除く。onboarding は追加時に登録 | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | 方針 § 1 の名前の一覧に落とした。workflow の `skill:` と `.claude/agents/` の参照は実測から |
| モデル名入り雛形の扱い | 初期化専用で同梱。実行・再開・検証は暗黙に参照しない。tier 不足はエラーのまま。ADR 014 決定 2 を改訂 | Issue 本文「重要判断」1 と完了条件 3。#584 の 2026-12-06 コメントで未決だった点を 2026-12-13 に決定 | 雛形を `.kaji/config.toml` から生成。依存方向と挙動の回帰テストで固定 |
| 共通原則 | AI に自然言語で導入を依頼できることを優先。設定の重複や選択式の追加構成を増やさない | Issue 本文「重要判断」3 | 公開 CLI やオプションを足さず、内部 API に留める |
| 取り出し口を内部 Python API にする | 公開 CLI を足さない | AI の仮定。根拠: 公開 CLI の契約は one-way door になりやすく（critical-decision-checklist）、利用者の入口は #584 の `kaji init`。後で CLI を足すのは容易 | `load_bundle()` を #584 が使う。review-design で確認 |
| `.claude/agents/` のレビュー用 agent 定義を含める | `kaji-code-reviewer.md`・`kaji-incident-reviewer.md` を同梱 | AI の仮定。根拠: `kaji-issue-implement/references/pre-handoff-review.md` と `kaji-incident-review/SKILL.md` が参照する「依存一式」。正本は `.claude/agents/` で、コピーは持たない | review-design で正本の範囲の解釈として確認 |
| watch / series / maintainer-sweep 系を除外 | 初期の include に入れない | AI の仮定。根拠: 重要判断 2 の同梱列挙に無く、`[watch]` を宣言した repo 向けの任意機能。allowlist に足すだけで後から入れられる | review-design で確認 |
| `kaji-review-poll` を除外 | 除外 | AI の仮定。根拠: dev.yaml の review-poll は `exec: [kaji, pr, review-poll]` で skill を使わず、同梱候補からの参照も 0 | review-design で確認 |
| 同梱資材が参照する kaji 文書の解決 | 読み込みを指示される文書は推移的に同梱して `.kaji/docs/` に置き、説明用の参照は版固定 URL、導入先の文書と書式例はそのまま。変換はビルド時のみで正本は変えない | 「公式 dev/docs/incident の依存一式」を同梱するという人間決定（Issue 本文「重要判断」2）の具体化。置き場所 `.kaji/docs/`・4 区分・ビルド時変換は AI の仮定。根拠: `kaji-issue-implement/SKILL.md:44,140–141` が docs の読み込みを指示する。導入先の `docs/` に置くと既存資産を上書きしうる（重要判断 3）。`main` の URL では版がずれる。置き場所は導入先に書かれるが、#584 の init と #673 の更新で移せる | review-design 2 回目（Finding 1 への対応）と review-code、Medium の「kaji の docs が無い導入先での解決」テストで確認 |
| 検証手段と例外の階層 | allowlist・`index.json` は Pydantic（`extra="forbid"`）、内部構造は dataclass、例外は `HarnessError` 配下の `DistributionError` 系。ビルド依存に pydantic を足す | 既存規約: `AGENTS.md`「Validate external input with Pydantic」、`docs/reference/python/type-hints.md`（外部入力と永続成果物は Pydantic）、`docs/reference/python/error-handling.md`（独自例外は `HarnessError` を継承）。build-system に pydantic を足すのは AI の仮定（根拠: 隔離ビルド環境で検証を同じモデルで行うため。sdist からのビルドでも pypi から取得可能） | review-code と `make verify-packaging` で確認 |
| プロファイル雛形を `.kaji/config.toml` から生成 | `default`・`claude-only`・`codex-only` の 3 つ | 3 つを含めることは完了条件 2（人間決定）。元を kaji 自身の設定にし、ほかの 3 つ（thorough 系・swapped）を入れないのは AI の仮定。根拠: 二重編集を避ける。thorough 系は kaji 自身の運用判断 | allowlist の `[profiles] include` に足すだけで増やせる。review-design で確認 |
| 配布データのパッケージ内の配置と生成方法 | `setup.py` の `build_py` / `sdist` 拡張で生成。ソースツリーには書かない | AI の仮定（two-way door。内部構造で利用者から見えない）。根拠: setuptools は package-data をパッケージ内からしか取れない。ソースツリーに書くと editable install が古いデータを読む | review-code と `make verify-packaging` で確認 |

一方向の扉で未決のものはない。公開 CLI・永続スキーマ（導入先の manifest）は本 Issue で決めない。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（新モジュール `kaji_harness.distribution`、ビルドフック）と packaging の変更。

### 実行時コードの変更

#### Small テスト

- allowlist の読み込みと検証（`DistributionAllowlist`）: 未知のキー、`schema` 不一致、名前の形式違反で `AllowlistError`
  （`DistributionError` と `HarnessError` のサブクラスであること、元の `ValidationError` を保持すること）。include と exclude の重複、
  `[forbidden]` との重なり、`[docs]` 区分の重複の判定。
- 相対リンクの再計算: 正本パス→導入先パスの写像を与えたとき、`docs/dev/shared_skill_rules.md` の `../../.claude/skills/_shared/rebuttal.md#x` が `../../../.claude/skills/_shared/rebuttal.md#x` になる、skill から `docs/` へのリンクが `.kaji/docs/` 向きになる、写像で相対関係が変わらないリンクは不変、写像先の無い非 `reference` のリンクは `broken_reference`。
- `docs/` 参照の抽出（Markdown リンクと本文のパス）と変換: `bundle` → `.kaji/docs/…` の相対リンク・パス、`reference` → `blob/v<版>/` の URL、
  `destination`・`placeholder` は不変。変換が決定的で、変換対象外の文字列を変えないこと。
- Markdown 相対リンクとパス参照の抽出と、導入先パスでの解決（`..` の正規化、アンカーの除去、絶対 URL の無視）。
- プロファイル雛形の生成: 指定した表だけを出す、`[provider]` などを出さない、指定したプロファイルが無ければ問題を返す。
- 格納パスと導入先パスの対応（先頭ドットの別名化と復元）。
- `index.json` の読み込み（`BundleIndex`）: 未知のキー・未知の schema、sha256 の不一致で `BundleIntegrityError`。
- 依存方向の回帰: `config`, `profiles`, `workflow`, `preflight`, `runner`, `recovery`, `cli_main` などの実行系モジュールが
  `kaji_harness.distribution` を import しない（`tests/test_layer_imports.py` の AST 走査を拡張）。`kaji_harness.distribution`
  が import する kaji モジュールは `kaji_harness.errors` だけで、外部依存は pydantic と標準ライブラリだけ（pyyaml を使わない）。
  あわせて `kaji_harness.errors` が標準ライブラリだけを import すること（ビルドフックの前提）。

#### Medium テスト

- 実 repo に対する `check_sources(repo_root)` が空を返す（`make check` での正本との差分・参照切れ・混入の検出の本体）。
- `tmp_path` に作った小さな正本で、各問題（`missing_source`, `unclassified`, `ambiguous`, `unclassified_doc`, `broken_reference`
  （推移的な docs 参照を含む）, `forbidden`, `template_contamination`）が 1 件ずつ検出される。
- 実 repo の allowlist で `[docs]` 区分が全参照を覆い、ビルド時に workflow から抽出した `skill:` 参照が既存の workflow ローダーで
  読んだ結果と一致する。
- kaji の docs が無い導入先での必須文書の解決: `tmp_path` の空の git repo に配布データの全ファイルを導入先パスで置く（kaji の `docs/` は置かない）。
  同梱する全 Markdown について、相対リンク（アンカー付きを含む）と本文の `.kaji/docs/…` パスがすべて導入先で実在するファイルに解決し（`.kaji/docs/dev/shared_skill_rules.md` → `.claude/skills/_shared/rebuttal.md`、`.kaji/docs/dev/workflow_completion_criteria.md` → `.claude/skills/` 下の資材のような、移設文書から `docs/` 外へのリンクを含む）、`bundle` 区分の文書を
  指す `docs/…` の参照が 1 つも残らないことを確かめる。`kaji-issue-implement/SKILL.md` が最初に読む quickref と、quickref が指す文書が
  `.kaji/docs/` に存在し、その中身が同じ版の正本（＋変換）と一致することも確かめる。`reference` の URL がすべて `blob/v<kaji の版>/` であること。
  agent は起動しない。
- `write_bundle` → `load_bundle`（配布データの場所を引数で差し替えられる内部関数経由）で、全ファイルのバイト列とハッシュが正本と一致する。
  データが無いと `BundleUnavailableError`。
- 全公式 workflow × 全プロファイルの validate: `tmp_path` に git repo を作り、配布データの全ファイルを導入先パスに置き、
  `.agents/skills/<name>` の symlink を `index.json` の `skills` から張り、最小の `[provider]` と雛形の `[profiles]` を持つ
  `.kaji/config.toml` を書く。`kaji validate`（`--profile` 無し = 全プロファイル）が 3 本の workflow で通る。
- ADR 014 の回帰: 同じ tmp repo から `[profiles]` を除いたとき、配布データがあっても validate と run の開始時の
  プロファイル解決がエラーになり、再開時のプロファイル解決（記録済みのプロファイル名を設定から引く経路）もエラーになる。

#### Large テスト

- `large_local`: 一時ディレクトリで sdist、ソースツリーからの wheel、sdist からの wheel をビルドする
  （`uv build --no-build-isolation`。ネットワーク不要）。それぞれを別の `uv venv` に `--offline` で入れる（依存の pydantic などは uv のキャッシュから解決する。
  キャッシュに無ければテストは原因を示して失敗する）。
  `outside_project_tmp_path`（`tests/conftest.py`）の下の cwd から `python -I` で `load_bundle()` を呼び、`kaji_harness.__file__` が
  その venv の中にあることも確かめる（workflow の TMPDIR が repo 内でも repo 外での取得を保証するため）。3 つの取得結果が互いに一致し、`plan_bundle(repo_root)` と一致し、
  `kaji_version` がパッケージの版と一致することを確かめる。starter 保守・Herdr・リリース用の skill が入っていないことも確かめる。
- 同じ確認を `make verify-packaging` と `publish-pypi.yml` からも実行する（共通の確認スクリプトを使う）。
- 外部サービスと課金は使わない（GitHub API・agent CLI を呼ばない）。

### 長時間 acceptance の配置

なし。根拠: 入れ子の `kaji run` や外部 agent を含む dogfooding は行わない。最も長い検証は Large の
「3 回のビルドと 3 つの一時 venv への導入」で、過去の `make verify-packaging`（venv 作成と editable install）が数十秒で終わることから、
1 回あたり 2 分程度と見積もる。implement step の timeout（`.kaji/wf/official/dev.yaml` で 6000 秒）の 25%（1500 秒）を下回る。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | あり | `014-workflow-step-tier-profiles.md` に、決定 2 の初期化専用の例外を改訂として追記 |
| docs/ARCHITECTURE.md | あり | `ARCHITECTURE.md`（と `.ja.md`）に新モジュール `kaji_harness.distribution` と依存方向（実行系から参照しない葉）を追記 |
| docs/dev/ | あり | 新規 `distribution.md`（と `.ja.md`）: 配布資材を選ぶ手順（allowlist の編集、検査、確認コマンド）。`skill-authoring.md`（と `.ja.md`）: skill を足したら allowlist に分類する旨と、skill から `docs/` を参照したら `[docs]` の区分を決める旨。`workflow-authoring.md`（と `.ja.md`）: 公式 workflow を足したら allowlist に載せる旨 |
| docs/operations/release/ | あり | `runbook.md`（と `.ja.md`）: リリース前に `make verify-packaging` で配布資材を確認する。`starter-sync-runbook.md`（と `.ja.md`）: starter 同期時に、starter の公式資材を対象版の配布データ（`load_bundle()`）と照合する確認方法 |
| docs/reference/ | あり | `configuration.md` § `[profiles]`: 初期化専用の雛形が配布物にあり、実行時は読まないこと |
| docs/cli-guides/ | なし | 公開 CLI を追加・変更しない |
| AGENTS.md | なし | 開発手順とルーティングは変わらない（手順は docs/dev/distribution.md から辿る） |
| CHANGELOG.md | あり | 配布物に公式資材とプロファイル雛形が入ることを Unreleased に追記 |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| ADR 014 | `docs/adr/014-workflow-step-tier-profiles.md` | 決定 2「kaji 本体は tier 名の一覧・既定の対応表・モデル名を持たない。tier を使う workflow でプロファイルが選ばれていなければエラーにする」。本 Issue はこの例外を初期化専用に限って足す |
| Issue #584 のコメント（2026-12-06） | https://github.com/apokamo/kaji/issues/584 | 「init が書くプロファイルの雛形はモデル名を含む。これを kaji の package に持つことが、決定事項 5 と両立するかどうか」が未決として挙がり、本 Issue の重要判断で初期化専用として決定済み |
| Issue #670 本文 | https://github.com/apokamo/kaji/issues/670 | 完了条件（wheel / sdist の同一性、検査、全プロファイルの validate、ADR 改訂、二重編集なし）と重要判断 1–3 |
| starter 同期 runbook | `docs/operations/release/starter-sync-runbook.md` | starter はリリース後に kaji に追随する配布 repo。同期時の確認方法を本 Issue で追記する |
| 現行の packaging 設定 | `pyproject.toml` | `[tool.setuptools.packages.find] include = ["kaji_harness*"]`、`package-data` は `wrapper.sh` のみ。資材は配布されていない |
| 公式 workflow | `.kaji/wf/official/dev.yaml` ほか | `skill:` の一覧と、review-poll が `exec: [kaji, pr, review-poll]` であること |
| Codex の skill 探索 | `kaji_harness/preflight.py`、`kaji_harness/skill.py`（`CODEX_SKILL_DIR = ".agents/skills"`） | Codex の step は `.agents/skills/<skill>/SKILL.md` を要する。validate のテストで symlink を張る根拠 |
| implement skill の読み込み契約 | `.claude/skills/kaji-issue-implement/SKILL.md:44,140–141` | 「At the start, Read only implement-quickref.md」「Read docs/dev/baseline-check.md § At the start of implement」。kaji 文書が必須の読み込み先である根拠 |
| Python 規約 | `AGENTS.md`、`docs/reference/python/type-hints.md`「Choosing between Pydantic and dataclass」、`docs/reference/python/error-handling.md` | 「Validate external input with Pydantic」「Structured artifacts … persisted and read back later → Pydantic」「every custom exception inherits from HarnessError」 |
| テスト規約 | `docs/dev/testing-convention.md` | 「`uv pip install -e .` を共有 `.venv` 前提の常設テストにしない」「一時ディレクトリの専用 venv で行う」。Large を一時 venv で行う根拠 |
| setuptools: package data | https://setuptools.pypa.io/en/latest/userguide/datafiles.html | package data はパッケージのディレクトリ内のファイルとして扱われる。正本（repo 直下の dot ディレクトリ）を直接は含められないため、ビルド時に生成する |
| setuptools: build_py / sdist の拡張 | https://setuptools.pypa.io/en/latest/userguide/extension.html | `cmdclass` でビルドコマンドを拡張できる。生成をビルド出力にだけ行う根拠 |
| Python `importlib.resources` | https://docs.python.org/3/library/importlib.resources.html | `files()` でインストール済みパッケージ内のデータを読む。`load_bundle()` の実装手段 |
| uv build | https://docs.astral.sh/uv/concepts/projects/build/ | 既定では sdist を作ってから sdist から wheel を作る。sdist 由来の wheel の同一性を確かめる根拠 |

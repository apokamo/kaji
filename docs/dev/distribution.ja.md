# 公式資材の配布

[English](distribution.md)

kaji の wheel と sdist に同梱する公式 workflow・skill・agent 定義・文書・プロファイル雛形の選び方と、その検査（Issue #670）。

## 何を、どこから配るか

正本は今の場所のままで、repository にコピーは置かない。

| 資材 | 正本 | 導入先 repository でのパス |
|---|---|---|
| 公式 workflow | `.kaji/wf/official/*.yaml` | 同じパス |
| skill | `.claude/skills/<name>/**` | 同じパス |
| agent 定義 | `.claude/agents/<name>.md` | 同じパス |
| skill が読み込みを指示する kaji 文書 | `docs/<path>.md` | `.kaji/docs/<path>.md` |
| プロファイル雛形（初期化専用） | `.kaji/config.toml` の `[profiles.<name>.tiers]` | 単体では置かない（`kaji init` が書く。#584） |

配るものを決める一覧は `kaji_harness/distribution/allowlist.toml` の 1 つだけ。ビルドは `kaji_harness/distribution/data/`
（git 管理外）をビルド出力にだけ生成する: `files/`（資材。先頭のドットディレクトリはドットを外して格納）、`profiles.toml`、
`index.json`（`schema`、`kaji_version`、`.agents/skills/<name>` を張る対象の `skills`、全ファイルの導入先パスと sha256）。

実行時は `kaji_harness.distribution.load_bundle()` がインストール済みのデータを読み、全ハッシュを照合する。editable install には
データが無い（`BundleUnavailableError`）。repository の正本へのフォールバックはしない。`kaji validate`・`kaji run`・再開は
`kaji_harness.distribution` を import しないので、プロファイル雛形が暗黙に使われることはない
（[ADR 014](../adr/014-workflow-step-tier-profiles.md) の改訂）。`kaji_harness/repo_init/` を import するのは
`kaji_harness/commands/init.py`・`kaji_harness/commands/update.py`・`kaji_harness/doctor/` だけで、`kaji doctor`（#671）は純粋な部品（必要ラベル・manifest の
モデル・remote URL の解析）だけを使い、`kaji_harness.distribution` も `repo_init.shared` も import せず、同梱データを読まない
（repository の `.kaji/manifest.json` とだけ比べる。`tests/test_layer_imports.py` で固定）。同梱データを読むのは
`kaji init` と `kaji update`（#673）だけ。`kaji update` は `.kaji/manifest.json`・作業ツリー・同梱データを比べ、未編集の
管理対象だけを更新・削除し、新規資材を空いている場所に追加して、最後に manifest を書き換える
（[Updating kaji's assets](../guides/adopting-kaji.md#updating-kajis-assets)）。同梱データが必要なので、editable install
では exit 3 で止まる。

## 資材を選ぶ（allowlist の編集）

| 節 | 規則 |
|---|---|
| `[workflows] include` | `.kaji/wf/official/*.yaml` のすべて。使う `skill:` はすべて配る |
| `[skills] include` / `[skills.exclude]` | `.claude/skills/` 直下のディレクトリはすべて、`include` か除外区分（`starter`・`herdr`・`release`・`maintainer`・`custom`）のどれか 1 つに載せる |
| `[agents] include` / `exclude` | `.claude/agents/*.md` のすべて |
| `[docs]` | 配る Markdown がリンクする・触れる `docs/….md` のパスを、下の区分のどれか 1 つに載せる |
| `[profiles]` | 雛形の元のファイルと、雛形に含めるプロファイル名 |
| `[forbidden]` | 決して配らない skill 名とパスの前方一致（starter 保守、Herdr、リリース。ローカル設定、custom workflow、series） |

`[docs]` の区分:

- `bundle`: 配る skill や文書が読み込みを指示する文書（Read する、読み込む、source of truth として使う）。`.kaji/docs/` に入り、
  その文書自身の参照も同じ規則で分類する（推移的に閉じる）。
- `reference`: 説明のための参照、kaji 自身の開発ガイド、日本語版。版を固定した URL
  `https://github.com/apokamo/kaji/blob/v<版>/<path>` に書き換える。
- `destination`: 導入先 repository 自身の文書（`docs/README.md`、`AGENTS.md` など）。書き換えない。
- `placeholder`: 書式例（`docs/adr/NNNN-title.md`）。書き換えず、実在も求めない。

ビルドは配る Markdown をコピーするときに、リンクと `docs/` のパスを決定的に書き換える: 相対リンクは正本パスから解決して導入先パスに写し、
相対パスに作り直す（アンカーは保持。同じ文字列で同じファイルに届くリンクはバイト単位でそのまま）。`bundle` のパスは `.kaji/docs/…` に、
`reference` のパスは版固定 URL にする。ほかのファイルはバイト単位でコピーする。正本は書き換えない。

よくある変更:

- skill を足した: `[skills] include` か除外区分の 1 つに足す。公式 workflow が使うなら include。
- skill が kaji 文書に触れるようになった: そのパスを `[docs]` に足す。
- onboarding の skill を足した: 足したときに `[skills] include` に載せる。

## 検査

| いつ | コマンド | 止まるもの |
|---|---|---|
| 毎 commit | `make check`（`tests/test_distribution_*.py` が `check_sources(<repo root>)` を呼ぶ） | 未分類の skill・workflow・agent・文書、存在しない掲載項目、参照切れ、禁止 skill・パスの混入、プロファイル雛形の汚染 |
| リリース前 | `make verify-packaging` | sdist、ソースツリーからの wheel、sdist からの wheel が `plan_bundle(<repo root>)` と同じ資材を配らない |
| PyPI publish | `.github/workflows/publish-pypi.yml` が `dist/` に対して `scripts/verify_bundle.py` を実行 | 公開するファイルについて上と同じ |

問題の一覧を直接出すには:

```bash
source .venv/bin/activate
python -c "from pathlib import Path; from kaji_harness.distribution._builder import check_sources; print(*check_sources(Path('.')), sep='\n')"
```

ビルドを手で確かめるには `python scripts/verify_bundle.py --build`（ネットワークを使わないなら `--no-build-isolation --offline` を足す）。

## リリースと starter 同期

- リリース: リリースの commit の前に `make verify-packaging` を実行する
  （[runbook](../operations/release/runbook.ja.md#リリース前の同梱資材の確認)）。
- starter 同期: starter の公式資材を、対象 release の `load_bundle()` と照合する
  （[starter 同期 runbook](../operations/release/starter-sync-runbook.ja.md#starter-の公式資材を対象-release-と照合する)）。
  starter と plugin も同じ正本から選ぶ。2 つ目の一覧は持たない。

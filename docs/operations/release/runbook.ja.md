# Release Runbook (`/kaji-release` skill)

[English](runbook.md)（英語正本）

kaji のリリース運用 runbook。`/kaji-release` skill を使った maintainer 手元実行と、
GitHub Actions + PyPI Trusted Publisher による PyPI publish のフロー。

- **対象**: リリース担当者（maintainer）
- **前提**: kaji 開発環境セットアップ済み（`uv sync` / `.venv` 有効化可）。`gh` CLI が認証済み（`gh auth status`）
- **方針**: maintainer が手元で `/kaji-release` skill を起動して version / tag / GitHub Release を作成し、PyPI publish は `publish-pypi.yml` に引き継ぐ

## リリースフロー全体像

```
[日常]
releasable な PR を main に merge
  ※ Conventional Commits 厳守（feat: → minor、fix: → patch、BREAKING CHANGE → major）

[リリース時]
maintainer が main worktree で `/kaji-release` を起動
    ↓
skill が pre-flight check → version 提案 → CHANGELOG → version bump → make check
    ↓ user 承認
skill が commit + tag → push（main / tag）→ gh release create
    ↓
GitHub Actions `publish-pypi.yml` が release published event で起動
    ↓
GitHub environment `pypi` approval
    ↓
Trusted Publisher + uv publish で PyPI に公開
    ↓
GitHub Release の managed starter 各行を PENDING で追跡
    ↓
tracking-plan で tracking Issue へ追随タスクを反映（新規 or 未完了期間ごとに 1 件へ APPEND）
    ↓
update → 別 session review → starter snapshot release / N/A → task-plan で状態表更新・close 判定
    ↓
consumer (kamo2 等) が `uv lock --upgrade-package kaji` で新版取得
```

## リリース担当者の操作

```bash
# main worktree で skill を起動
cd /path/to/kaji  # main worktree（feature branch ではない）
# GitHub を指す remote 名は skill が Step 1 で `git remote -v` の URL から動的解決する
# （通常は `origin`。`.kaji/config.toml` の `provider.github.git_remote` 値と
#  整合する remote 名であることが前提）
git checkout main && git pull --ff-only "$GITHUB_REMOTE" main

# 通常実行
/kaji-release

# dry-run（push と Release ページ作成手前まで確認）
/kaji-release --dry-run
```

skill 側で以下を guide する:

1. pre-flight check（GitHub remote 解決 / main / clean / sync / gh 認証）
2. 直近 tag からの commit を Conventional Commits で解釈 → 次 version 提案（**user 承認**）
3. CHANGELOG.md の `[Unreleased]` を新 version section に整える（**user 承認**）
4. `pyproject.toml` の version を書き換え → `uv lock` → `make check`
5. `chore(release): vX.Y.Z` で commit + annotated tag
6. `git push --atomic "$GITHUB_REMOTE" main vX.Y.Z`（main と tag を 1 トランザクションで push）
7. `gh release create vX.Y.Z --notes "<CHANGELOG 抜粋>"`
8. GitHub Actions `publish-pypi.yml` の起動と `pypi` environment approval を確認
9. PyPI 公開後、公開した版を指定して `uvx kaji@X.Y.Z --version` を実行し、出力が `kaji X.Y.Z` で
   あることを確認する（既存の kaji のインストールに左右されない。公開直後に index のキャッシュで版が
   見つからない場合は `uvx --refresh kaji@X.Y.Z --version` で再確認する）。`uv tool install kaji` は
   インストール済みの環境では古い版のまま成功するため、確認に使わない
10. managed starter ごとに `kaji starter tracking-plan` を実行し、未完了の open tracking Issue が
    なければ新規作成（`CREATE`）、あれば同じ Issue に追随タスクを追加（`APPEND`）して Release
    状態表へリンクし、`/kaji-update-starter <tracking_issue_id>` へ handoff（複数の未完了 Issue が
    見つかった場合は `ABORT` し、人間が明示指定してから再実行する）

詳細は [`.claude/skills/kaji-release/SKILL.md`](../../../.claude/skills/kaji-release/SKILL.md) を参照。
starter 追随・独立 review・snapshot 公開の正本は
[Managed Starter Sync Runbook](starter-sync-runbook.md) を参照。

## バージョン管理対象

| ファイル | 用途 | 更新主体 |
|---------|------|----------|
| `pyproject.toml` | Python パッケージバージョン（**source of truth**） | `/kaji-release` skill が user 承認後に書き換え |
| `CHANGELOG.md` | リリースノート | `/kaji-release` skill が user 承認後に追記 |
| `uv.lock` | Python 依存 lockfile | `/kaji-release` skill が `uv lock` で同期 |
| git tag `vX.Y.Z` | release marker | `/kaji-release` skill が annotated tag を作成 |
| GitHub Release ページ | consumer 向け配布点 | `/kaji-release` skill が `gh release create` で公開 |
| `.github/workflows/publish-pypi.yml` | PyPI publish workflow | GitHub Release published event で起動 |
| PyPI project `kaji` | PyPI 配布点 | Trusted Publisher 経由の `uv publish` で公開 |

> **Note**: `kaji_harness/__init__.py` の `__version__` は存在しない。`kaji --version` は `importlib.metadata.version("kaji")` 経由で `pyproject.toml` の値を読む。手動編集は非推奨。

## Conventional Commits とバージョン判定

skill が直近 tag (`git describe --tags --abbrev=0`) 〜 HEAD の commit を解釈する。

| 検出条件 | bump |
|---------|------|
| commit body に `BREAKING CHANGE:` または `<type>!:` 形式 | major |
| `feat:` / `feat(...)` を 1 件以上含む | minor |
| `fix:` / `docs:` / `chore:` / `refactor:` / `test:` 等のみ | patch |
| commit 0 件 | ABORT（release 対象なし） |

判定根拠（どの commit が決定打か）は skill が user に提示し、最終判断は user 承認で決定する。Conventional Commits 違反の commit は判定対象から外れるため、commit message 規約を main merge 時に徹底すること。

> **release 必要性の確認**: 候補 commit が `docs:` / `test:` / `chore:` のみ（`feat:` / `fix:` / BREAKING CHANGE を含まない）の場合、patch bump は SemVer 的には冗長で consumer 側 lockfile を無用に更新させる。skill は Step 2 の user 承認時に「本当に release するか」を明示的に問いかける。release を見送る場合は ABORT を選択し、次の `feat:` / `fix:` を待つ運用が望ましい。

## Dry-run 手順

本番 push 前にローカルで動作確認したい場合:

```bash
/kaji-release --dry-run
```

skill が Step 1-5 までを実行し、Step 6 (push)、Step 7 (Release ページ)、PyPI publish workflow 確認を **スキップ**。
dry-run では tag push / GitHub Release 作成を行わないため、PyPI publish workflow も起動しない。
終了時に skill が以下を提示する:

- 作成された commit と tag の確認方法（`git show vX.Y.Z --stat`）
- rollback 手順（dry-run のみ。本番経路では使わない）
- 本番実行への進み方（dry-run 結果に問題がなければ手で push、または rollback してから `/kaji-release` 再実行）

## リリース前の同梱資材の確認

wheel と sdist には、`kaji_harness/distribution/allowlist.toml` で選んだ公式 workflow・skill・agent 定義・kaji 文書と、
初期化専用のプロファイル雛形が入る（Issue #670）。リリースの commit の前に次を実行する。

```bash
make verify-packaging
```

一時ディレクトリで sdist、ソースツリーからの wheel、sdist からの wheel をビルドし、それぞれを別の一時 venv に入れて、
3 つとも `plan_bundle(<repo root>)` と同じ資材を返すことを `scripts/verify_bundle.py` で確かめる。PyPI の publish
workflow も `uv build --no-sources` の後に同じスクリプトを `dist/` に対して実行するので、不一致なら publish が止まる。
詳細: [distribution.ja.md](../../dev/distribution.ja.md)。

## 緊急時の手動フォールバック

`/kaji-release` skill が使えない（claude harness が起動しない等）場合の手動手順。**通常運用では使わない**。

事前に GitHub を指す remote 名を `git remote -v` で確認しておく（通常は `origin`）。以下は `$GITHUB_REMOTE` に解決済み remote 名を入れた前提。

```bash
# 0. GitHub remote を特定（通常 GITHUB_REMOTE=origin）
GITHUB_REMOTE=$(git remote -v | awk '/github\.com.*\(push\)/{print $1; exit}')

# 1. main を最新化
git checkout main && git pull --ff-only "$GITHUB_REMOTE" main

# 2. CHANGELOG.md と pyproject.toml の version を手で編集
#    [Unreleased] → [X.Y.Z] - YYYY-MM-DD に整える

# 3. lockfile 同期 + 品質チェック
uv lock
source .venv/bin/activate && make check

# 4. commit + tag
git add pyproject.toml uv.lock CHANGELOG.md
git commit -m "chore(release): vX.Y.Z"
git tag -a vX.Y.Z -m "Release vX.Y.Z"

# 5. push（force push 禁止 / main と tag を atomic に push）
git push --atomic "$GITHUB_REMOTE" main vX.Y.Z

# 6. GitHub Release ページ
gh release create vX.Y.Z --title "vX.Y.Z" --notes "<CHANGELOG 抜粋>"

# 7. PyPI publish workflow の確認
gh run list --workflow publish-pypi.yml --limit 3
```

> **絶対禁止**: `git push --force "$GITHUB_REMOTE" main` / tag の force push。tag を上書きすると consumer 側 lockfile が壊れる。

## PyPI publish setup

初回 PyPI 公開前に maintainer が以下を設定する。

### PyPI account

- PyPI account `apokamo` の email verification を完了する
- 2FA を有効化する
- recovery codes を生成し、安全な場所に保存する
- account profile の表示名を `apokamo` に統一する

### GitHub environment

GitHub repository settings で environment `pypi` を作成し、approval rule を設定する。
これにより GitHub Release 作成直後に publish されず、maintainer の承認を挟める。

### PyPI Trusted Publisher

PyPI project `kaji` が存在しない初回公開では、PyPI account settings から Pending Trusted Publisher を作成する。
設定値は workflow と厳密に一致させる。

| 項目 | 値 |
|------|-----|
| project name | `kaji` |
| owner | `apokamo` |
| repository | `kaji` |
| workflow filename | `publish-pypi.yml` |
| environment | `pypi` |

Pending Trusted Publisher は project name を予約しないため、設定後は初回 release / publish まで速やかに進める。
初回 publish 後は project `kaji` の Trusted Publisher 設定として管理される。

通常運用では PyPI API token を使わない。API token による `uv publish` は emergency fallback のみとし、
token を `.pypirc`、shell history、Issue コメント、docs、repo 内ファイルに残さない。

## トラブルシューティング

| 症状 | 対処 |
|------|------|
| `/kaji-release` が Step 1 で stop（main 以外） | `git checkout main && git pull --ff-only "$GITHUB_REMOTE" main` してから再実行（`GITHUB_REMOTE` は Step 1 で skill が動的解決する remote 名） |
| `/kaji-release` が Step 1 で stop（GitHub remote 未発見） | `.kaji/config.toml` の `provider.github.git_remote`（仕様は [設定リファレンス](../../reference/configuration.md#providergithub) 参照）と `git remote -v` 出力を確認し、必要なら `git remote add origin <github-url>` で remote を追加 |
| Step 1 で working tree dirty | 別 branch / stash で退避してから再実行（skill は破壊操作を一切しない） |
| Step 2 で commit 0 件 ABORT | 前回 tag 以降に release 対象の変更が無い。merge を待つ |
| Step 4 で `make check` 失敗 | release を中断し、修正 commit を main に入れてから再実行 |
| Step 6 で `non-fast-forward` 拒否 | 他者 push で main が進んでいる。`--atomic` のため tag も remote には残らない。`/kaji-release` を一度中断 → tag/commit を rollback → `git pull --ff-only` → `/kaji-release` 再実行（force push は禁止） |
| Step 6 で 同名 tag 衝突 / 権限拒否で reject | `--atomic` のため main も remote 反映されていない。`git tag -d vX.Y.Z` で local tag を消し、原因確認後に再試行 |
| Step 7 で `gh release create` 失敗 | tag は push 済みなので rollback しない。`gh release create` を再試行、または GitHub UI から Release ページを手動作成 |
| `publish-pypi.yml` が起動しない | GitHub Release が `published` 状態か、workflow filename が `.github/workflows/publish-pypi.yml` か確認 |
| PyPI publish が OIDC / Trusted Publisher エラーで失敗 | PyPI 側の owner / repository / workflow filename / environment が workflow と一致しているか確認。特に workflow filename は `publish-pypi.yml` |
| `twine check --strict dist/*` が失敗 | README render / metadata を修正し、次の patch release で再 publish |
| consumer 側で新版が取れない | PyPI 公開後に consumer に `uv lock --upgrade-package kaji` を案内 |

## 関連

- skill 本体: [`.claude/skills/kaji-release/SKILL.md`](../../../.claude/skills/kaji-release/SKILL.md)
- starter 追随運用: [Managed Starter Sync Runbook](starter-sync-runbook.md)

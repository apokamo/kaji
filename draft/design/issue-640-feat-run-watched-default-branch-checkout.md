# [設計] run_watched execute を default branch を checkout した linked worktree から実行できるようにする

Issue: #640

## 概要

`run_watched execute` の段 0（`_Executor.check_git()`）から「git-dir と common-dir が一致すること（= main checkout であること）」の判定を外し、「現在の branch が default branch であること」の判定だけで checkout を受け付ける。これで、bare repo 構成の `main/` のような、default branch を checkout した linked worktree から `/run-watched` で series を起動できる。

## 背景・目的

### 背景

`check_git()`（`kaji_harness/scripts/run_watched.py:752-762`）は、段 0 で次の 2 つを順に確かめる。

1. `git rev-parse --absolute-git-dir` と `--git-common-dir` が一致すること（一致しなければ exit 2、`run_watched execute must run in the main checkout (not a worktree)`）
2. `git symbolic-ref --short HEAD` が `default_branch` と一致すること（一致しなければ exit 2、`current branch must be main, got '...'`）

bare repo 構成（`.bare/` と、その linked worktree の `main/`）では、`main/` の git-dir は `.bare/worktrees/main`、common-dir は `.bare` で一致しないため、1 で必ず止まる。scratchpad での再現（git 2.43.0）:

```
$ git -C .bare worktree add ../main main && cd main
$ git rev-parse --absolute-git-dir --git-common-dir
<lay>/.bare/worktrees/main
<lay>/.bare
$ git symbolic-ref --short HEAD
main
```

1 の判定は #543（`896ac66`）で入った。#543 の設計で、この前提は「series YAML だけを main に commit / push する」（D7）ための前提として置かれている（#543 本文「段 0」「`execute` の段 4 の前提（main checkout・clean な index）」）。守りたいのは「default branch 上で commit し、push する」ことで、checkout が main checkout か linked worktree かは、その前提に関係しない。

### ユースケース

- 保守者として、推奨構成ではない bare repo 構成の repo の `main/`（default branch を checkout した linked worktree）から `/run-watched 638,639 dev` で series を起動したい。`state:planned` が付き、`kaji watch` の監視に乗った状態で series を動かすためである。今は `/series-create` の YAML を `kaji run-series` に直接渡す回避策しかなく、`kaji watch` の監視に乗らない。

### 代替案と不採用の理由

| 案 | 内容 | 判断 |
|---|---|---|
| A（採用） | git-dir / common-dir の比較を削除し、branch の判定だけで受け付ける | 保守者の判断「default branch を checkout した linked worktree（bare repo 構成の `main/` など）からも `execute` できるようにする」をそのまま満たす。判定が 1 つになり、エラーメッセージも 1 つで済む |
| B | common-dir が bare repo（`core.bare=true`）のときだけ linked worktree を受け付ける | bare repo 構成だけに絞る案。保守者の判断は「bare repo 構成の `main/` **など**」で bare に限っていない。また bare repo 構成の正式サポートは宣言しない方針なので、bare を特別扱いする分岐をコードに持つ理由が弱い |
| C | 手元の構成を推奨構成（通常の clone + worktree）へ移す | 保守者の判断で不採用（[判断コメント](https://github.com/apokamo/kaji/issues/640#issuecomment-7642767214) 2） |
| D | 比較を残し、不一致でも branch が一致すれば通す | A と挙動が同じで、判定が 2 段になるだけ。A を採る |
| E | A に加え、default branch を checkout している worktree が 1 つだけであることも確かめる（`git worktree list --porcelain`） | `--force` で同じ branch を 2 つの worktree に checkout した場合の保護。今の main checkout でも同じ危険があり、本 Issue の範囲外。通常の clone での動きを変える（「守ること」に反する）ため採らない |

## インターフェース

### 入力

変更なし。`python -m kaji_harness.scripts.run_watched execute --draft <draft-id>`（`ExecuteDeps.repo_root` は今と同じく `KajiConfig.discover(start_dir=cwd).repo_root`、つまり `.kaji/config.toml` を持つ checkout の root）。

### 出力

段 0 の git の前提（`check_git()`）の受け付け条件を次のとおりにする。

| checkout | 現在の branch | 変更前 | 変更後 |
|---|---|---|---|
| 通常の clone の main checkout | default branch | 通る | 通る（変更なし） |
| 通常の clone の main checkout | default branch 以外 / detached HEAD | exit 2（branch） | exit 2（branch。変更なし） |
| linked worktree（bare repo 構成の `main/` など） | default branch | exit 2（main checkout） | **通る** |
| linked worktree（feature worktree など） | default branch 以外 | exit 2（main checkout） | exit 2（branch） |
| linked worktree | detached HEAD | exit 2（main checkout） | exit 2（branch） |

- 段 0 のほかの前提（series YAML 以外の staged change が無い、fetch 後の `HEAD` が `<remote>/<default>` と一致する、自分の series commit の照合）は変えない
- exit code は変えない（前提違反は 2）。何も書かないことも変えない

### エラー

- `must run in the main checkout (not a worktree)` のメッセージは、判定ごと削除する
- branch のメッセージを、変更後の判定を説明する文言に変える。例:
  - `run_watched execute must run in a checkout of the default branch main (the main checkout or a linked worktree), got branch 'feat/1'`
  - detached HEAD のときは `got a detached HEAD`
- 完全な文言は実装で決めてよい。ただし (1) default branch 名、(2) main checkout と linked worktree のどちらも受け付けること、(3) 実際の branch（または detached HEAD）を含めること

### 使用例

```bash
# bare repo 構成: <repo>/.bare と <repo>/main（main を checkout した linked worktree）
cd <repo>/main
python -m kaji_harness.scripts.run_watched plan --issues 638,639 --workflow dev
python -m kaji_harness.scripts.run_watched execute --draft d-261211-161249   # 段 0 を通る

# feature worktree からは今と同じく止まる
cd <repo>/kaji-feat-640
python -m kaji_harness.scripts.run_watched execute --draft d-...
# Error: run_watched execute must run in a checkout of the default branch main (...), got branch 'feat/640' (completed stages: none)
# exit=2
```

## 制約・前提条件

- **feature worktree から実行しない意図の根拠**: 段 0 は `git symbolic-ref --short HEAD` が `default_branch` と完全一致することを確かめる。feature branch を checkout した worktree は branch 名が一致しないため exit 2、detached HEAD は `symbolic-ref` が失敗して空文字になるため exit 2。この明示の判定が保証であり、checkout の種類には依存しない
- **補足（保証ではなく文脈）**: git は、ある branch を checkout している worktree があると、同じ branch を別の worktree に checkout することを既定で拒む（`git worktree add` の既定動作。上の scratchpad で `fatal: 'main' is already used by worktree at ...` を確認）。このため default branch を checkout した worktree は通常 1 つで、`execute` が commit する場所は一意になる。`--force` で 2 つに checkout した場合は、もう一方の worktree の下で branch が進む。これは今の main checkout からの実行でも同じで、本変更で新しく生まれる危険ではない（案 E を参照）
- **repo_root**: `config.repo_root` は `.kaji/config.toml` のある checkout の root（`KajiConfig.discover`）。bare repo 構成では `main/` になり、`Git(repo_root)` の git 実行、段 2 の YAML の書き先（`repo_root / yaml_path`）、段 6 のタブの cwd はすべて `main/` を指す。linked worktree でも refs（`refs/heads/<default>`・`refs/remotes/<remote>/<default>`）は common-dir で共有されるので、段 0 の fetch と比較、段 4 の commit と `git push <remote> <sha>:refs/heads/<default>` はそのまま動く
- **fetch の refspec**: 段 0 は `git fetch <remote> <default>` の後で `refs/remotes/<remote>/<default>` を読む。`git clone --bare` は fetch の refspec を設定しないので、bare repo 構成では `remote.<remote>.fetch` の設定が要る。`docs/guides/git-worktree.md` の手順（「Add the fetch setting」）はこれを設定する。設定が無ければ今と同じく段 0 の `git rev-parse --verify` が失敗して exit 2 になる（何も書かない）。この前提はコードでは補わない（bare repo 構成の正式サポートはしない）
- **artifacts の場所**: draft・series の state・`kaji watch` の状態は、実行した checkout の config から決まる artifacts の root に置かれる。`plan`・`execute`・`kaji watch` を同じ checkout から実行する前提は今と同じで、変えない
- 推奨構成（`docs/guides/git-worktree.md` の「Usage in the kaji project」）は変えない。bare repo 構成の正式サポートも宣言しない

### 「main checkout」の前提を持つほかの判定の調査

| 場所 | 内容 | 判断 |
|---|---|---|
| `kaji_harness/scripts/run_watched.py` `check_git()`（段 0） | git-dir / common-dir の比較 | 本 Issue で変更する。repo 内で git-dir / common-dir を比べているのはここだけ（`grep -rn "git-common-dir\|absolute-git-dir" kaji_harness/`） |
| `run_watched.py` 段 1〜6 | 再検査・YAML・検証・commit/push・ラベル・タブ | git は `HEAD`・`refs/remotes/...`・`refs/heads/<default>` と `repo_root` 相対の path だけを使い、main checkout を求める判定は無い |
| `run_watched.py` `Git` / `ExecuteDeps.repo_root` の docstring | 「main checkout に対する git」「main checkout の root」 | 判定ではない。変更後の前提に合わせて docstring を直す |
| `kaji_harness/scripts/run_watched_continuation.py:148` | docstring「main checkout の root」 | 判定ではない（continuation の解決は git を使わない）。同様に docstring を直す |
| `kaji_harness/watch/service.py` `list_checkouts()` | `repo_root` と `git worktree list --porcelain` の worktree を返す | 判定ではなく、linked worktree も含む。bare repo 構成でも `main/` と feature worktree を含む（bare 自体の行も含まれるが害はない） |
| `kaji_harness/watch/recovery.py` `check_paths()` | `--path` が checkout（main checkout か worktree）の内側か | linked worktree を受け付ける。変更不要 |
| `kaji_harness/watch/preflight.py` `check_watch_preconditions()` | `[watch]`・provider・Herdr・ラベル | git の checkout を見ない。変更不要 |
| `kaji_harness/issue_start.py`（`rev-parse --show-toplevel`） | cwd の checkout の root を「main checkout」として扱う | linked worktree でも `main/` を返す。本 run の `issue-start` は bare repo 構成の `main/` から `../kaji-feat-640` を作れている。`run_watched` 以外のコマンドなので本 Issue の範囲外で、問題も見つかっていない |

`kaji watch` を含め、`run_watched` 以外で linked worktree を拒む判定は見つからなかった。別 Issue にするものは無い。

## 方針

1. `check_git()` から git-dir / common-dir の比較（`rev-parse --absolute-git-dir`・`--git-common-dir` と `if git_dir != common.resolve()`）を削除する
2. branch の判定を残し、エラーメッセージを「出力 → エラー」の条件を満たす文言に変える（detached HEAD は `symbolic-ref` の失敗 = 空文字で判別する）
3. 段 0 のほかの判定と順序は変えない
4. docstring（`Git`・`ExecuteDeps.repo_root`・`run_watched_continuation` の `repo_root`）の「main checkout」を「default branch を checkout した checkout」に直す
5. 前提の説明（下の「影響ドキュメント」）を直す

擬似コード:

```python
def check_git(self) -> None:
    git = self.git
    branch = git.run("symbolic-ref", "--short", "HEAD", check=False).stdout.strip()
    if branch != self.deps.default_branch:
        actual = f"branch {branch!r}" if branch else "a detached HEAD"
        raise self.fail(2, f"run_watched execute must run in a checkout of the default branch "
                           f"{self.deps.default_branch} (the main checkout or a linked worktree), got {actual}")
    ...  # staged / fetch / HEAD の判定は今のまま
```

## 重要判断 provenance

| 判断 | 方針 | 出所または仮定 | 設計での具体化 |
|---|---|---|---|
| 直す対象 | 構成の移行ではなく `check_git()` を変える | 保守者の判断（[判断コメント](https://github.com/apokamo/kaji/issues/640#issuecomment-7642767214) 2）、Issue 本文「重要判断」 | 段 0 の git-dir / common-dir 比較だけを外す |
| 推奨構成・正式サポート | 変えない / 宣言しない | 保守者の判断（同コメント 1・2）、`docs/guides/git-worktree.md`「Usage in the kaji project」 | bare を特別扱いする分岐（案 B）を持たず、fetch refspec もコードで補わない。docs は「linked worktree も受け付ける」とだけ書き、bare repo 構成を推奨・サポートとは書かない |
| ドキュメント | 前提の説明が判定と合わなければ直す | 保守者の判断（同コメント 3） | SKILL.md の Prerequisites と `watch.md` の `execute` の前提を直す |
| 守る意図 | feature branch の worktree から `execute` しない | Issue 本文「守ること」、`.claude/skills/run-watched/SKILL.md`「Prerequisites」 | 既存の branch 完全一致の判定を保証とし、testで固定する |
| 受け付ける worktree の具体条件 | 「現在の branch が default branch である checkout（main checkout か linked worktree かを問わない）」（案 A） | AI の仮定（両方向の扉。Issue 本文で「設計で決め、設計レビューで確かめる」と明示）。根拠: 保守者の判断の文言「default branch を checkout した linked worktree（bare repo 構成の `main/` など）」、#543 の前提の目的が default branch への commit / push であること、branch 判定が feature worktree・detached HEAD を拒むこと。検査先: `issue-review-design`、および Medium test | 判定を 1 つにし、エラーメッセージを 1 つに統合する。`--force` の重複 checkout の保護（案 E）は今と同じく持たない |
| エラーメッセージ | 変更後の判定を説明する | Issue 本文「完了条件」 | default branch 名・両方の checkout を受け付けること・実際の branch / detached HEAD を含める |

未決の一方向の扉は無い（判定は 1 関数内で、誤っていても次の Issue で安く戻せる。データ・外部契約・公開 CLI の引数は変えない）。

## テスト戦略

### 変更タイプ

- 実行時のコード変更（`check_git()` の判定）+ 前提を説明する docs の変更

### 実行時のコード変更の場合

#### Small テスト

- 追加しない。4 条件に沿った理由:
  1. 変わるロジックは「git の出力から得た branch 名と default branch の比較」1 つで、git の出力から切り離した純粋関数を新たに作る価値が無い
  2. 想定する不具合（bare / linked worktree の拒否、feature worktree の受け付け、detached HEAD の受け付け）は、実物の git の checkout 構成に依存して起きる。Medium の実 git の test が捉える
  3. git を mock した Small test は、git-dir / common-dir の実際の値の組み合わせ（今回の不具合の原因）を再現せず、検出情報をほとんど足さない
  4. 理由をここに書き、review で確かめられる

#### Medium テスト

`tests/test_run_watched_execute.py`（`pytestmark = medium`、tmp の実 git + bare の remote、provider と Herdr は fake）に足す。

- **bare repo 構成の default branch の worktree が段 0 を通る（変更前 FAIL・変更後 PASS）**: fixture で `git clone --bare <remote> <lay>/.bare`、`remote.origin.fetch` の設定、`git -C .bare worktree add ../main main` で bare repo 構成を作り、`main/` を `repo_root` にして `plan` → `run_execute` を実行する。既存の `_assert_converged` と同じく、YAML の commit が remote に push され、ラベルとタブが作られることを確かめる。変更前は段 0 の main checkout 判定で `RunWatchedError(exit 2)` になり FAIL する
- **feature branch の worktree は今と同じく段 0 で exit 2**: 通常の clone の linked worktree（既存の `test_execute_rejects_worktree_checkout`）と、bare repo 構成の feature worktree（`git -C .bare worktree add -b feat/1 ../kaji-feat-1`）の両方で、exit 2、YAML を作らない、remote が `init` のまま、ラベルを付けない、を確かめる。エラーメッセージが実際の branch 名を含むことも確かめる
- **detached HEAD の linked worktree は exit 2**: `git worktree add --detach` の worktree で、exit 2 と副作用が無いことを確かめる
- **通常の clone の linked worktree でも、default branch を checkout していれば通る**: main checkout を別 branch に切り替え、`main` を linked worktree に checkout して実行する。受け付け条件（案 A）が「checkout の種類を問わない」ことを固定する
- **通常の clone の動きは変わらない**: 既存の段 0 の test（`test_execute_happy_path_and_idempotent_rerun`・`test_unrelated_ahead_commit_is_rejected_at_stage_0`・`test_foreign_head_commit_is_rejected_and_not_pushed` など）が変更なしで通ることを回帰の根拠にする。通常の clone の main checkout で default branch 以外を checkout したとき exit 2 になる test が無ければ足す
- 影響するモジュールの test（`tests/test_run_watched_*.py`・`tests/test_watch_*.py`）がすべて通ることを確かめる

#### Large テスト

- 追加しない。理由（testing-convention の「Existing gates can catch the defect pattern」）:
  - 本変更は `check_git()` の判定だけで、CLI の配線（parser → `KajiConfig.discover` → `ExecuteDeps` → `run_execute`、例外 → exit code の対応）は変えない。配線の回帰は既存の `test_cli_execute_*`（Medium）と `tests/test_run_watched_continuation_large_local.py`（`plan` の subprocess E2E）が捉える
  - 配線のうち構成に依存しうるのは `repo_root` の解決だけである。これは Medium で「bare repo 構成の `main/` を起点にした `KajiConfig.discover(...).repo_root` が `main/` になる」ことを確かめる（下の追加観点）
  - `execute` を subprocess で通しで動かすには、段 0 より前の `check_watch_preconditions(require_herdr=True)` を満たす fake の `gh`（契約ラベル）と fake の Herdr（`HERDR_*` と CLI）に加え、段 3 の `kaji validate-series` / `run-series --dry-run` の実行が要る。追加する情報は段 0 の判定（Medium で実 git により確かめる）と重なり、新しい検出情報がほとんど無い
  - 実環境での起動と `kaji watch` への登録は、Issue の「ワークフロー完了後の確認項目」（close の後）で確かめる
- Medium への追加観点: bare repo 構成の fixture で、`main/` を起点にした `KajiConfig.discover` の `repo_root` が `main/`（`.bare` ではない）になることを確かめる（`.kaji/config.toml` を `main/` に置く）

### docs の変更

- `make verify-docs`（`make check` に含まれる場合はそれで足りる）でリンクと参照を確かめる
- SKILL.md の文言を契約 test（`tests/test_watch_skills.py` など）が固定していないかを実装時に確かめ、固定していれば test も合わせる

### 長時間 acceptance の配置

- なし。根拠: 追加する test は tmp の実 git を使う Medium test で、既存の `tests/test_run_watched_execute.py` と同じく 1 件数秒で終わる。入れ子の `kaji run`・外部 agent を含む dogfooding・環境の作り直しを繰り返す受け入れは無い。実環境での series の起動は「ワークフロー完了後の確認項目」（close の後）に分離済み

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `.claude/skills/run-watched/SKILL.md`（`.agents/skills/run-watched` は symlink） | あり | 「Prerequisites」の「in the **main checkout** of the kaji repo (not a worktree)」を「a checkout whose current branch is the default branch (the main checkout, or a linked worktree of it such as `main/`)」の趣旨に直す。feature worktree から実行しないことは残す |
| `docs/cli-guides/watch.md`（「`/run-watched`」の節） | あり | `execute` の前提の「main checkout on the default branch」を「a checkout of the default branch (the main checkout or a linked worktree)」の趣旨に直す |
| `docs/cli-guides/watch.ja.md` | なし（確認のみ） | `execute` の前提の要約に main checkout の記述が無い（137 行目付近）。英語正本との差は生まれない |
| `docs/guides/git-worktree.md` | なし | 推奨構成は変えない（スコープ外と明示） |
| `docs/adr/` | なし | 新しい技術選定は無い |
| `docs/ARCHITECTURE.md` | なし | アーキテクチャは変わらない |
| `docs/dev/` | なし | 開発手順は変わらない |
| `docs/reference/` | なし | API 仕様・規約は変わらない |
| `AGENTS.md` | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #640 本文 | https://github.com/apokamo/kaji/issues/640 | 再現ログ（`--absolute-git-dir` が `.bare/worktrees/main`、`--git-common-dir` が `.bare`、`execute` が exit 2）、「守ること」、完了条件、重要判断表 |
| 保守者の判断コメント | https://github.com/apokamo/kaji/issues/640#issuecomment-7642767214 | 「`run_watched`の`check_git()`を変えて、default branchをcheckoutしたlinked worktree（bare repo構成の`main/`など）からも`execute`できるようにする。bare repo構成の正式サポートは宣言しない」 |
| `check_git()` | `kaji_harness/scripts/run_watched.py:752-790` | git-dir / common-dir の比較の直後に `symbolic-ref --short HEAD` と `default_branch` の完全一致を確かめ、その後 staged・fetch・HEAD を確かめる |
| #543 の設計（Issue 本文に archive） | https://github.com/apokamo/kaji/issues/543 | 段 0「cwd が main checkout で、現在の branch が `default_branch`」、判断表「series YAML の扱い: YAML だけを main に commit / push（D7）…`execute` の段 4 の前提（main checkout・clean な index）」。前提の目的は default branch への commit / push |
| 導入 commit | `896ac66`（`git show 896ac66`） | `run_watched plan/execute` の導入。main checkout の判定はここで入った |
| git-worktree（git 公式） | https://git-scm.com/docs/git-worktree | `add`: 「By default, add refuses to create a new worktree when <commit-ish> is a branch name and is already checked out by another worktree」。`--force` で上書きできる。`git rev-parse --git-common-dir` は linked worktree では main の `$GIT_DIR` を返す |
| git-rev-parse（git 公式） | https://git-scm.com/docs/git-rev-parse | `--absolute-git-dir` は `$GIT_DIR` の絶対パス、`--git-common-dir` は `$GIT_COMMON_DIR`。linked worktree では両者が異なる |
| git-symbolic-ref（git 公式） | https://git-scm.com/docs/git-symbolic-ref | `HEAD` が symbolic ref でない（detached）とき失敗する。段 0 はこの失敗を空文字として扱い、default branch と一致しない |
| 推奨構成 | `docs/guides/git-worktree.md`「Usage in the kaji project」「Migrating an existing repository」 | kaji の推奨は通常の clone + worktree。bare 構成の手順は `git config remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"` を設定する |
| `list_checkouts()` / `check_paths()` | `kaji_harness/watch/service.py:402-424`、`kaji_harness/watch/recovery.py:88-112` | `kaji watch` 側は main checkout と `git worktree list` の worktree を同列に扱い、linked worktree を拒まない |

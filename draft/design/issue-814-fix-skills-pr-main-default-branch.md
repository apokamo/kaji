# [設計] PR の作成先に、設定の default_branch を使う

Issue: #814

## 概要

`kaji-i-pr` が PR を作るとき、作成先を `main` に固定せず、設定の `default_branch` にする。設定を読めないときは、PR を作らずに止まる。

行番号と引用は `a73d8e64` のもの。

## 背景・目的

### Observed Behavior（OB）

`.claude/skills/kaji-i-pr/SKILL.md` の Step 4 は、`kaji pr create --base main` を実行する。`tests/test_skill_passed_version.py` の `_create_pr`（ブロックを取り出し、代わりの `kaji` と `git` で実行する関数）で確かめた呼び出し:

```text
# --head なし（docs、dev-small）
kaji pr create --base main --title [prefix]: Title ([issue_ref])
# --head あり（dev）
kaji pr create --base main --head feat/12
```

`default_branch = "develop"` のリポジトリでは、`main` がなければ PR を作れず、`main` があれば違う branch に向けた PR ができる。

### Expected Behavior（EB）

PR の作成先は、設定の `default_branch` になる。

- `docs/reference/configuration.md` は `default_branch` を `[provider.github]` の設定項目とし、省略時の値を `"main"` としている
- 同じ文書は、`<git_remote>/<default_branch>` を、`kaji-issue-start` の worktree とレビューの差分の基点としている。PR の作成先だけがこの値を使っていない

## 再現手順

1. 前提: `.kaji/config.toml` の `[provider.github]` に `default_branch = "develop"` を書く。`kaji config default-branch` は `develop` を返す
2. 操作: `/kaji-i-pr <issue_id>` を実行する（または workflow が `pr` の工程に進む）
3. 観測: `kaji pr create` に `--base main` が渡る

## 根本原因

- **なぜ**: Step 4 のコマンドに `main` を直接書いている。harness は `default_branch` をプロンプトに渡しているが（`kaji_harness/prompt.py` の `build_prompt`）、skill の入力の表にこの値がなく、使われていない
- **いつから**: skill を作った `3917b158`（2026-04-09、#133）から。設定の値を渡せるようになった後も、この行は変わっていない
- **同じ原因のほかの箇所**: なし。調べた結果は次のとおり

| 調べたもの | 結果 |
|---|---|
| `.claude/skills` の `--base` | `kaji-i-pr` の 1 か所だけ |
| 差分の範囲を使う skill（`kaji-issue-review-code`、`kaji-i-doc-review`、`kaji-review`、dev-small の 2 つなど） | `[git_remote]/[default_branch]` を使っている（#549） |
| `kaji_harness/` | PR の作成先を扱うコードはない。`"main"` は、設定がないときの既定値だけ |
| `kaji-release`、`kaji-release-starter` などの `main` | kaji 自身と starter のリリースの手順で、対象のリポジトリの branch が決まっている。設定を使う場面ではない |

## インターフェース

起動方法、引数、verdict の値、`kaji` の CLI は変えない。

### 入力

| 起動 | 作成先の値 |
|---|---|
| workflow | 渡された `default_branch` |
| 手で実行 | `kaji config default-branch` の出力（overlay を含む。設定になければ `main`） |

### 出力

- `kaji pr create --base <作成先>` を実行する。`default_branch` が `main` か未設定なら、呼び出しは今と同じ
- 手で実行したときに `kaji config default-branch` が失敗したら、PR を作らずに `ABORT` にする。`main` には切り替えない

### 使用例

```text
# default_branch = "develop" のリポジトリ
/kaji-i-pr 12
→ kaji pr create --base develop --head feat/12 --title ...
```

## 制約・前提条件

- PR を作る bash をコマンドに移すことは含めない（Issue の「重要判断」。#815 で行う）
- 既にある、違う作成先の PR は直さない（Issue の回避策のとおり、人が直す）
- 作成先の branch が GitHub にないときは、今と同じに `kaji pr create` が失敗し、`ABORT` になる
- skill は配布物なので英語で書き、kaji 固有の事例や Issue 番号を足さない
- skill の bash には、`$` の直後に数字が続く書き方を使わない（`tests/test_skill_placeholders.py`）

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-i-pr/SKILL.md` | 入力の表と Step 4 |
| `tests/test_skill_passed_version.py` | 「テスト戦略」のとおり |
| `docs/reference/configuration.md`、`.ja.md` | `default_branch` の用途 |
| `CHANGELOG.md` | `[Unreleased]` の `### Fixed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 入力の表

「Variables that are always injected」に `default_branch` の行を足す。Step 4 で PR の作成先に使うことを書く。

### 2. Step 4 のブロック

`passed_head`、`passed_branch` と同じに、先頭の変数へ値を入れる形にする。ブロックの前の説明に「workflow では `base_branch` に `default_branch` を入れ、手で実行したときは空のままにする」を足す。

```bash
base_branch=""
passed_head=""
passed_branch=""
abort_reason=""
if [ -z "$base_branch" ]; then
    base_branch=$(kaji config default-branch --workdir [worktree_dir])
    base_rc=$?
    if [ "$base_rc" -ne 0 ]; then
        abort_reason="kaji config default-branch exited with rc=$base_rc, so the base branch is not known. No PR was created"
    fi
fi
head_args=()
if [ -z "$abort_reason" ] && [ -n "$passed_head" ]; then
    ...（今と同じ）
```

作成の行は `kaji pr create --base "$base_branch" "${head_args[@]}" ...` にする。

- 終了コードを見るのは、失敗したときに空の `--base` を渡さないため。`gh` は `--base` の値がないと、作成先を自分で決める
- `[worktree_dir]` の設定を読む。直後の `kaji pr create` も `[worktree_dir]` で動くので、PR の作成先とリポジトリを同じ設定から決められる。overlay は `kaji issue start` が worktree にリンクする
- 値を入れ忘れても、設定から同じ値を読む。`main` に戻る経路はない
- 作成先を決めるのは remote の確認より前にする。版の確認と PR の作成の間には、何も入れない（今の決まり）

### 3. 失敗したときの説明

「Handling a failure」の条件の一覧に、作成先が分からない場合を足す。`suggestion` は「stderr が示す設定の誤りを直し、`/kaji-i-pr [issue_id]` をもう一度実行する」とする（この失敗は、手で実行したときだけ起きる）。`dev-small` を付けて実行していたら、同じ引数を付ける。

### 4. 文書

`docs/reference/configuration.md` と `.ja.md` の `default_branch` の説明を 2 か所直す。

- `<git_remote>/<default_branch>` の用途の文に続けて、`default_branch` が `kaji-i-pr` の作る PR の作成先でもあることを足す
- `kaji config default-branch` を使う skill の例を、`/kaji-pr-verify` から `/kaji-i-pr` に替える。今の `kaji-pr-verify` は `default_branch` を使っていない

`CHANGELOG.md` には、影響を受けるリポジトリ（`default_branch` が `main` でないもの）と、変わる動作を書く。

### 試した結果

上の変更を当てたブロックを、実際の `kaji` と、代わりの `gh` で実行した（`git` は `ls-remote` だけを代えた）。

| 設定 | `base_branch` | `--head` なし | `--head` あり |
|---|---|---|---|
| `develop` | 空（手で実行） | `--base develop` | `--base develop --head fix/1` |
| なし | 空（手で実行） | `--base main` | `--base main --head fix/1` |
| 誤り（`default_branch = 1`） | 空（手で実行） | rc=2 で止まり、`gh` を呼ばない | 同じ |
| `develop` | `develop`（workflow） | `--base develop` | `--base develop --head fix/1` |

## 重要判断 provenance

| 判断 | 方針 | 出典・仮定 | 設計で具体化したこと |
|---|---|---|---|
| PR の作成先 | 設定の `default_branch` | Issue「重要判断」。`docs/reference/configuration.md` の今の仕様 | Step 4 の `--base` に渡す |
| 値の取り方 | workflow では渡された値、手で実行したときは `kaji config default-branch` | #815 の「方針の確認」コメントの「設計への申し送り」#814 | `base_branch` が空なら、ブロックの中でコマンドを実行する |
| 設定を読めないとき | `main` に切り替えず、止まる | 同じ申し送り | PR を作らずに `ABORT`。今の `abort_reason` の流れに乗せる |
| コマンドに移すことと分ける | この Issue では bash を直すだけにする | Issue「重要判断」（AI の仮定。後から変えられる） | 変更スコープに CLI を入れない。review-design で確かめる |
| 手で実行したときに読む設定の場所 | `[worktree_dir]` | AI の仮定。`kaji pr create` が同じ場所で動くため。後から変えられる。review-code で確かめる | `--workdir [worktree_dir]` を付ける |

後から変えにくい、未決の判断はない。

## テスト戦略

### 変更タイプ

実行時の動作の変更。変えるのは skill の markdown だが、agent が実行する bash の動作が変わるので、恒久テストを加える。

### 変更固有の検証

- `make check`
- `make verify-docs`（文書の変更）

### Small テスト

加えない。変えるのは、`kaji` と `git` を呼ぶブロックだけで、単体で確かめる関数がない。`main` の書き戻しは、下の Medium が動作で見つける。

### Medium テスト

`tests/test_skill_passed_version.py` の `_create_pr` に、作成先の値を渡せるようにする。

- **再現テスト**: workflow から `develop` を渡したとき、`--head` があってもなくても `--base develop` で作る。修正前は `--base main` になり、失敗する
- workflow から渡したときは、`kaji config` を呼ばない。`main` を渡せば、今と同じ呼び出しになる
- 今ある版の確認のテストが、そのまま通る

dev は `--head` あり、docs と dev-small は `--head` なしの経路である。3 つの workflow の `pr` の工程はどれも `kaji-i-pr` なので、この 2 通りで全部の経路を確かめられる。`default_branch` がプロンプトに渡ることは、`tests/test_runner.py` に今あるテストが確かめている。

### Large テスト

`large_local`（別プロセス、network なし）で、手での実行を確かめる。実際の `kaji`（`tests/skill_blocks.py` の `install_kaji`）と代わりの `gh` を使い、`gh` に届いた引数を見る。代わりの `kaji` では、コマンドの名前やオプションの誤りを見つけられないためである。

- 設定が `develop` なら `--base develop`、設定になければ `--base main`
- 設定が誤っていれば、`gh pr create` を呼ばず、`pr_ref` を決めず、理由に `kaji config default-branch` の失敗が出る

実際の GitHub に PR を作るテストは加えない。`--base` の扱いは `gh` の仕様で、kaji は引数をそのまま渡す（`tests/test_cli_main.py` の `pr create --base` のテスト）。

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術や方針の選択がない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | なし | `kaji-i-pr` の責務と workflow の流れは変わらない |
| docs/reference/ | あり | `configuration.md`、`.ja.md` の `default_branch` の用途 |
| docs/cli-guides/ | なし | CLI は変わらない。作成先の記載もない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | 利用者に見える不具合の修正 |

恒久文書を新しく作る必要はない。

## 参照情報（Primary Sources）

| 情報源 | URL・パス | 根拠 |
|---|---|---|
| 設定の仕様 | `docs/reference/configuration.md` の `[provider.github]` | "`kaji config default-branch` prints the effective `default_branch` (overlay applied; `main` when unset)"。手で実行する skill が使うとも書いている |
| 今の skill | `.claude/skills/kaji-i-pr/SKILL.md` Step 4 | `kaji pr create --base main` の固定と、`abort_reason` の流れ |
| プロンプトに渡す値 | `kaji_harness/prompt.py` `build_prompt` | `"default_branch": issue_context.default_branch` |
| 設定を読むコマンド | `kaji_harness/commands/config.py` `cmd_config_default_branch` | 成功は 0、設定がないか誤りなら 2。`--workdir` を受け付ける |
| 方針の確認 | https://github.com/apokamo/kaji/issues/815 の「方針の確認」コメント | "設定の読み取りに失敗したとき、黙って `main` に切り替えない" |
| `gh pr create` | https://cli.github.com/manual/gh_pr_create | `--base` は作成先の branch。"If not provided, the value of `gh-merge-base` git branch config will be used. If not configured, the repository's default branch will be used."（`gh pr create --help` 2.100.0 と同じ） |
| テストの規約 | `docs/dev/testing-convention.md` | 実行時の動作の変更には、恒久テストを加える |
| 今のテスト | `tests/test_skill_passed_version.py`、`tests/skill_blocks.py` | ブロックを取り出して実行する方法と、`install_kaji` |

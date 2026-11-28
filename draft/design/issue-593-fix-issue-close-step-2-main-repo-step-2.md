# [設計] issue-close: Step 2 / Step 4 の main checkout をブロックごとに正しく得る

Issue: #593

## 概要

`issue-close` skill の Step 2 は、`git worktree list | head -1` でシェル変数 `$MAIN_REPO` に代入し、別のコードブロック（= 別の Bash 呼び出し）の `cd "$MAIN_REPO"` と Step 4 の `git worktree remove "$MAIN_REPO/../kaji-…"` がそれを参照している。
これを、Step 5.6 と同じ方法（`git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ checkout がちょうど 1 件）で main checkout を求めて `cd` までを 1 ブロックで済ませる形に改める。値は文脈変数 `[main_repo]` として記録し、Step 4 はそれを埋め込んで自分のブロック内で検証する。特定できないときは推測で進まず ABORT する。

## 背景・目的

### Observed Behavior（OB）

基点 `a88dc93`（worktree `fix/593` の HEAD）の `.claude/skills/issue-close/SKILL.md`:

- `:334`（Step 2 の 1 つ目のブロック）: `MAIN_REPO=$(git worktree list | head -1 | cut -d' ' -f1)`
- `:343`（Step 2 の 2 つ目のブロック）: `cd "$MAIN_REPO"`
- `:626`（Step 4 のブロック）: `git worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"`。`:629` に「`$MAIN_REPO` は Step 2 で取得済み」
- `:329-331` の説明は「`git worktree list` の最初の行が常に main worktree（bare repository のルート）を示す」と書く
- `:729-730`（Step 5.6）は「Step 2 の `$MAIN_REPO` は使わない（bare 構成では `.bare` になるため）」として、porcelain の `branch refs/heads/[default_branch]` を基点にしている

Issue 本文の実測（2026-11-28、bare 構成 `/home/aki/dev/kaji/.bare` + worktree、各ブロックを独立した Bash プロセスで実行）:

1. `git worktree list | head -1 | cut -d' ' -f1` → `/home/aki/dev/kaji/.bare`（main checkout ではない）。porcelain で `branch refs/heads/main` を持つ checkout は `/home/aki/dev/kaji/main` の 1 件
2. `MAIN_REPO` を持たない別の Bash で `cd "$MAIN_REPO"` → `rc=0`、作業ディレクトリは `/home/aki/dev/kaji/kaji-feat-135` のまま（エラーにならず main repo へ移動しない）
3. `MAIN_REPO` を持たない別の Bash で Step 4 を git スタブで評価 → `<worktree> <remove> </../kaji-fix-593>`（削除対象が `/kaji-fix-593`）

本 design step でも、既存ヘルパー `tests/test_issue_close_reviewed_sha.py::find_cross_block_references` を `a88dc93` の Step 2 節（`### Step 2:` 〜 `### Step 2.5`）と Step 4 節（`### Step 4:` 〜 `### Step 4.5`）に適用し、`MAIN_REPO` のブロックまたぎ参照をそれぞれ 1 件（Step 2 節の 2 つ目のブロック、Step 4 節の唯一のブロック）検出した。

### Expected Behavior（EB）

- 各ブロックは、そのブロック単体で必要な値を得る（ブロック内で求める、または文脈変数を埋め込んでブロック内で検証する）
- main checkout は Step 5.6 と同じ方法で求め、bare 構成でも `.bare` を指さない
- 該当する checkout が 0 件または複数件のときは、Step 2 の `cd` と Step 4 の `git worktree remove` を実行せず ABORT する

EB の根拠: Issue #593 本文の EB・完了条件・重要判断（保守者の決定、2026-11-28）。Step 5.6 の選択方法は同 SKILL `:729-730` と `.claude/skills/_shared/skill-tmp-resolve.md`（「issue-close Step 5.6 と同じ方式。bare 構成対応」）で既に使われている。

### 再現手順（Issue 本文で固定済み）

前提: SKILL の各コードフェンスを独立した Bash プロセスで実行する（Claude Code / Codex の Bash tool と同じ）。

1. `SKILL.md:334 / :343 / :626` が別々のフェンスにあり、`:343` / `:626` のブロックに `MAIN_REPO=` の代入がないことを確認する
2. bare 構成で `git worktree list | head -1 | cut -d' ' -f1` を実行する → `.bare` を返す
3. `env -u MAIN_REPO bash -c 'cd <linked worktree>; cd "$MAIN_REPO"; echo "rc=$? after=$PWD"'` → `rc=0` で移動しない
4. `env -u MAIN_REPO bash -c 'git(){ printf "<%s> " "$@"; echo; }; git worktree remove "$MAIN_REPO/../kaji-fix-593"'` → `</../kaji-fix-593>`

### 根本原因（Root Cause）

- **なぜ壊れるか**: (a) skill 本文が、別々の bash ブロックの間で同じシェルの状態が続くことを前提に `$MAIN_REPO` を受け渡している。Bash tool は呼び出しごとに新しいシェルを起動するため、2 つ目以降のブロックでは空になる。(b) main checkout の求め方が「`git worktree list` の先頭行 = main worktree」という前提に立っている。git の main worktree は bare 構成では bare repository（`.bare`）自身で、checkout ではない。同じ SKILL の Step 5.6 はこの前提を避けて別の方法をとっており、SKILL 内に求め方が 2 つある。
- **いつから**: `6bf52fc`（2026-02-23, refactor: kamo2スキルをdaoに移植、commands廃止 (#51)）で Step 2 の代入が入ったときから（`git log -S'MAIN_REPO=$(git worktree list | head -1'` で確認）。
- **#537 の分類との関係**: #537 の設計書（`draft/design/issue-537-fix-issue-close-reviewed-sha-bash-head.md` § 同根箇所の調査）はこの箇所を「`cd ""` は何もしない。`git worktree remove "/../kaji-…"` は失敗」として fail-closed・変えないと分類した。危険な誤動作はしないが、手順どおりには動かず agent が手で補う必要がある。本 Issue は「手順どおりに動く」ことを目的に保守者が修正を決めた（Issue 本文「目的」「重要判断」）。

### 同根箇所の調査

**方法**: `a88dc93` の `issue-close/SKILL.md` 全体のフェンスを行単位の状態機械で抽出し（既存の `extract_shell_blocks` はファイル全体に掛けると言語指定なしの閉じフェンスを開きフェンスと取り違えるため、全体走査には使わなかった）、各大文字変数に `find_cross_block_references` を適用した。スクリプトは設計作業の一時スクリプトで、恒久化しない。

| 箇所 | 変数 | 扱い |
|------|------|------|
| Step 2 → Step 2 / Step 4（`:334` → `:343` / `:626`） | `MAIN_REPO` | **本 Issue で修正** |
| Step 2.5.1〜2.5.4（`:373` → `:395` / `:412`、`:412` → `:433` / `:562` ほか） | `RESOLVED` / `RESOLVE_EXIT` / `MODE` / `REVIEW_POLL_VERDICT_PATH` / `EVIDENCE` | #537 の設計書で値が空なら ABORT する fail-closed と分類済み（同表の各行）。本 Issue の完了条件の外のため変えない。既知の分類のため新規 Issue は起こさない |
| `$ARGUMENTS`（`:56`）、`$KAJI_TMP_DIR`（Step 5.6）、jq の `$e` / `$title` 等、`for` / `read` で代入するループ変数 | — | 誤検出（placeholder・環境変数・jq 変数・ブロック内代入） |

他の skill では、`.claude/skills/_shared/worktree-resolve.md:15-16` が `MAIN_REPO` を同じブロック内で代入・参照しており、ブロックまたぎはない。

## インターフェース

skill の手順（agent が従う契約）だけを変える。公開 CLI、harness が注入する文脈変数、`kaji` のコードは変えない。

### 入力（変更後に agent が記録・参照する文脈変数）

| 文脈変数 | 値 | 記録する場所 | 使う場所 |
|---------|----|-------------|---------|
| `[main_repo]` | main checkout（`refs/heads/[default_branch]` を持つ唯一の checkout）の物理絶対パス | Step 2 のブロックが `MAIN_REPO=<path>` として stdout に出した値 | Step 4 のブロック |

既存の `[review_poll_mode]` / `[reviewed_sha]` / `[follow_up_issue_id]` と同じく、harness ではなく agent が記録して後の Step で実値に置き換える placeholder である。`[default_branch]` は harness が注入する既存の文脈変数（手動起動では agent が `main` 等に置き換える。Step 5.6 と同じ扱い）。

### 出力（変更前 / 変更後）

| 箇所 | 変更前 | 変更後 |
|------|--------|--------|
| Step 2 の説明 | 「`git worktree list` の最初の行が常に main worktree を示す」 | 「main checkout は `git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ checkout（ちょうど 1 件）。先頭行は bare 構成では `.bare` になるため使わない。Step 5.6 と同じ方法」 |
| Step 2 のブロック | 代入ブロックと `cd` ブロックの 2 つ | 求める・検証する・`MAIN_REPO=<path>` を出す・`cd` する、を 1 ブロックで行う（下記使用例）。非 0 で終わったら ABORT し、Step 2.5 以降へ進まない |
| Step 2 の記録 | なし | 「出力された `MAIN_REPO=` の値を `[main_repo]` として記録する。後のブロックからシェル変数 `$MAIN_REPO` を参照しない」 |
| Step 4 のブロック | `git worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"` | `[main_repo]` を埋め込んで同じブロック内で検証してから `git -C` で削除する（下記使用例） |
| Step 4 の注記 | 「`$MAIN_REPO` は Step 2 で取得済み」 | 「`[main_repo]` は Step 2 で記録した値。未記録・未置換・不正なら削除せず ABORT」 |
| Step 5.6 の注記 | 「Step 2 の `$MAIN_REPO` は使わない（bare 構成では `.bare` になるため）」 | 「Step 2 と同じ方法で、このブロック内で独立に求める（POSIX sh で自己完結させるため `[main_repo]` は使わない）」。ブロック本体は変えない |
| status の選択基準（ABORT 行） | main checkout の特定失敗なし | 「main checkout の特定失敗（`[default_branch]` の checkout が 0 件・複数件、`git worktree list` の失敗、`[main_repo]` の未記録・不正）」を追記 |

### 使用例

Step 2（1 回の Bash 呼び出しで実行する。`[default_branch]` は実値に置き換える）:

```bash
# kaji-close-main-repo
DEFAULT_BRANCH='[default_branch]'
PORCELAIN=$(git worktree list --porcelain) \
  || { echo "ABORT: git worktree list failed"; exit 1; }
MAINS=$(printf '%s\n' "$PORCELAIN" | while IFS= read -r line || [ -n "$line" ]; do
  case $line in
    'worktree '*) wt=${line#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") printf '%s\n' "$wt" ;;
  esac
done)
NL='
'
case $MAINS in
  '') echo "ABORT: no checkout of $DEFAULT_BRANCH"; exit 1 ;;
  *"$NL"*) echo "ABORT: multiple checkouts of $DEFAULT_BRANCH"; exit 1 ;;
esac
MAIN_REPO=$(CDPATH= cd -P -- "$MAINS" && pwd -P) \
  || { echo "ABORT: cannot resolve main checkout: $MAINS"; exit 1; }
case $MAIN_REPO in
  /*) ;;
  *) echo "ABORT: main checkout is not an absolute path: $MAIN_REPO"; exit 1 ;;
esac
case $MAIN_REPO in
  *"'"*) echo "ABORT: main checkout path contains a single quote: $MAIN_REPO"; exit 1 ;;
esac
echo "MAIN_REPO=$MAIN_REPO"
cd -- "$MAIN_REPO"
```

Step 4（`[main_repo]` を Step 2 で記録した値に、`[default_branch]` / `[prefix]` / `[issue_id]` を実値に置き換え、1 回の Bash 呼び出しで実行する）:

```bash
MAIN_REPO='[main_repo]'
case $MAIN_REPO in
  /*) ;;
  *) echo "ABORT: main checkout is not recorded or not absolute: '$MAIN_REPO'"; exit 1 ;;
esac
[ "$(git -C "$MAIN_REPO" symbolic-ref -q HEAD)" = 'refs/heads/[default_branch]' ] \
  || { echo "ABORT: $MAIN_REPO is not the [default_branch] checkout"; exit 1; }
git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```

（上記は方針を示す疑似コード。文言・細部は実装で調整してよいが、下の「方針」の不変条件は守る。）

## 制約・前提条件

- Claude Code / Codex の Bash tool は呼び出しごとに新しいシェルを起動する（シェル変数は次の呼び出しに残らない）。Claude Code では `cd` だけは、成功して作業ディレクトリ内で終わった場合に次の呼び出しへ引き継がれうる。Step 2 の `cd` は後続 Step（3 / 4.5 / 5）の作業ディレクトリを main checkout にする既存の意図を保つために残すが、Step 4 はそれに依存しないよう `git -C` を使う
- Step 2 のブロックは agent のシェルで直接実行する（`sh -s` の子プロセスにすると `cd` が親に効かない）。そのため bash のフェンスに置くが、構文は POSIX の範囲（`case` / `cd -P` / `pwd -P` / `read`）に限り、`realpath` / `readlink -f` を使わない（Step 5.6 と同じ GNU / BSD 両対応方針）
- `[main_repo]` はシングルクォートで埋め込むため、パスに `'` を含む場合は Step 2 で ABORT する（埋め込み時の引用崩れを防ぐ）。改行を含むパスは porcelain 上で複数行に見え、複数件として ABORT する
- worktree のパス規約 `<main checkout>/../kaji-[prefix]-[issue_id]` は変えない。bare 構成（`/home/aki/dev/kaji/main` と `/home/aki/dev/kaji/kaji-fix-593` が兄弟）と非 bare 構成（main repo と worktree が兄弟）のどちらでも、main checkout を基点にすると現行の Issue NOTE `../kaji-[prefix]-[issue_id]` と同じ場所を指す（`issue-start` の規約 `<repo_root>/../<worktree_prefix>-<branch_prefix>-<issue_id>` と一致）
- Step 2.5〜Step 3・Step 4.5 以降の手順、Step 5.6 のブロック本体は変えない（スコープ外）

## 方針

1. **Step 2 を 1 ブロックに統合**: main checkout の決定・検証・stdout への記録・`cd` を 1 回の Bash 呼び出しで終える。`git worktree list --porcelain` の失敗は空の結果と区別して ABORT する（Step 5.6 は削除をスキップするだけなので `2>/dev/null` で握りつぶすが、Step 2 は以降の merge / 削除の前提なので fail-loud にする）。
2. **値の受け渡しは文脈変数**: Step 2 が出した `MAIN_REPO=<path>` を `[main_repo]` として記録し、Step 4 はシェル変数を引き継がずに埋め込む。これは同 SKILL の `[reviewed_sha]`（#537）・`[follow_up_issue_id]` と同じ慣習で、Issue EB が挙げる選択肢の一つ。
3. **Step 4 は自己完結で検証**: 埋め込んだ値が絶対パスであること（未置換の `[main_repo]`・空値は `/` で始まらないので弾ける）と、そのパスが `refs/heads/[default_branch]` の checkout であることを確かめてから、`git -C "$MAIN_REPO" worktree remove` で削除する。検証に失敗したら削除せず ABORT する。
4. **不変条件**:
   - Step 2 / Step 4 の各ブロックは、別ブロックで代入したシェル変数を参照しない
   - SKILL 内に `git worktree list | head -1` を残さない。main checkout の求め方は Step 2 / Step 5.6（と Step 4 の再確認）で `refs/heads/[default_branch]` を持つ checkout に揃える
   - 0 件・複数件・`git worktree list` 失敗では `cd` も `git worktree remove` も実行しない
5. **ABORT の扱い**: Step 2 の ABORT は merge 前なので副作用なし。Step 4 の ABORT は Step 3 の merge 後に起こりうる（`[main_repo]` の記録・置換の誤りのときだけ）。この場合の verdict の suggestion は「`[main_repo]` を Step 2 の出力で置き換えて Step 4 から再実行する」とし、status の選択基準の ABORT 行に追記する。

### 検討した代替案

| 案 | 内容 | 採否 |
|----|------|------|
| A. 各ブロックで `git worktree list \| head -1` を再代入 | ブロックまたぎは解消 | 不採用。bare 構成で `.bare` を指したままになる（Issue 重要判断「理由」） |
| B. Step 4 でも porcelain の選択ループを丸ごと再実行 | 文脈変数の記録誤りに依存しない | 不採用。同じループを SKILL 内に 3 か所持つことになる。代わりに Step 4 では埋め込んだ値が default branch の checkout であることを `symbolic-ref` で確かめ、記録誤りを検出する |
| C. Step 4 で harness 注入の `[worktree_dir]` を使う | main checkout を経由しない | 不採用。手動起動では注入されず、Step 1 が Issue 本文から得る相対パス規約と二重化する。Issue の完了条件（Step 4 の main checkout の求め方を揃える）の外に出る |
| D.（採用）Step 2 で決定して `[main_repo]` を記録、Step 4 は埋め込み + 検証 | — | 採用 |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| Step 2 / Step 4 で使う main checkout の求め方 | Step 5.6 と同じ（porcelain で `branch refs/heads/[default_branch]` を持つ checkout がちょうど 1 件）。特定できなければ ABORT | Issue #593 本文「重要判断」（保守者の決定、2026-11-28）と「完了条件」3・4 項目目 | `git worktree list` の失敗も ABORT に含める。物理パス化（`cd -P && pwd -P`）、絶対パスと `'` を含まないことの検証を追加 |
| 値をブロック内で求めるか文脈変数で埋め込むか | Step 2 は 1 ブロックで決定して `cd`、Step 4 は文脈変数 `[main_repo]` を埋め込みブロック内で検証 | AI の仮定。Issue 本文「重要判断 / 未決事項」が「設計で決める可逆な判断」と明記。根拠: 同 SKILL の `[reviewed_sha]`（#537）・`[follow_up_issue_id]` の慣習。検査先: review-design / review-code | Step 4 で `symbolic-ref` による default branch checkout の再確認を加える（代替案 B の利点を少ないコードで得る） |
| Step 4 を cwd に依存させない | `git -C "$MAIN_REPO" worktree remove` | AI の仮定。根拠: Step 2 の `cd` の引き継ぎは Claude Code では作業ディレクトリ内の場合に限られ、Codex では保証されない（制約・前提条件）。削除対象のパスは変えないため挙動の範囲は広がらない。検査先: review-design | — |
| Step 5.6 の扱い | ブロック本体は変えず、注記の理由だけを現状に合わせる | AI の仮定。根拠: 修正後は Step 2 が `.bare` を返さないため現行注記の理由が誤りになる。本体は POSIX sh で自己完結させる既存設計（#509）でテスト済み。検査先: review-design | — |
| Step 2.5 の他のブロックまたぎ変数 | 変えない | 既存契約: #537 設計書 § 同根箇所の調査（fail-closed・変えない）。Issue #593 の完了条件は Step 2 / Step 4 に限る | — |

## テスト戦略

### 変更タイプ

- 実行時コード変更に準ずる（agent が実行する skill の shell 手順と停止条件を変える）。Python コードは変えないが、bug 修正のため再現テストを必須とする。

テストファイルは新規 `tests/test_issue_close_main_repo.py`（`testing-convention.md` のドメイン命名。既存の `test_issue_close_*.py` と並べる）。ブロック抽出とブロックまたぎ検出は `tests/test_issue_close_reviewed_sha.py` の `extract_shell_blocks` / `find_cross_block_references` を import して再利用する（#589 の `tests/test_skill_pr_verify_resolve_thread.py` と同じ方法）。

### Small テスト

- `find_cross_block_references` を `MAIN_REPO` に適用したときの判定: 修正前の形（代入ブロックと参照ブロックが別）を表すインライン markdown で参照ブロックを検出し、修正後の形（Step 2 は同一ブロック内代入、Step 4 は `MAIN_REPO='[main_repo]'` で代入）では検出しないこと。SKILL.md に依存しない純粋ロジックの検査

### Medium テスト（SKILL.md の読み込み。既存 `test_issue_close_reviewed_sha.py` と同じく file I/O を伴う静的検査を medium とする）

- **ブロックまたぎの回帰（完了条件 1・2）**: `### Step 2:` 〜 `### Step 2.5`、`### Step 4:` 〜 `### Step 4.5` の各節で、`MAIN_REPO` を含むブロックがあり、`find_cross_block_references(..., "MAIN_REPO") == []`。修正前の `a88dc93` ではそれぞれ `[1]` / `[0]` を返して FAIL する（Red 証跡は本設計書 OB の実測）。全体走査ではなく節単位にするのは、`extract_shell_blocks` がファイル全体では言語指定なしの閉じフェンスを取り違えるため
- **求め方の統一（完了条件 3）**: SKILL 全体に `git worktree list | head -1` が無い。Step 2 のブロックが `git worktree list --porcelain` と `branch refs/heads/$DEFAULT_BRANCH`（または `[default_branch]`）を含み、`MAIN_REPO=` を echo し、`cd` を同じブロックで行う。Step 4 のブロックが `MAIN_REPO='[main_repo]'` を代入し `git -C "$MAIN_REPO" worktree remove` を使う
- **ABORT の明記（完了条件 4）**: Step 2 節に「0 件または複数件なら ABORT し Step 2.5 以降へ進まない」旨、Step 4 節に `[main_repo]` が未記録・不正なら削除しない旨が書かれている。status の選択基準の ABORT 行（1 行だけであることは既存テストが検査）に main checkout の特定失敗が含まれる
- Step 5.6 の注記から「bare 構成では `.bare` になるため」という Step 2 前提の記述が消えている

### Large テスト（`large` + `large_local`。subprocess で実 `bash` / 実 `git` を使い、ネットワークなし）

fixture は `test_issue_close_tmp_cleanup.py` と同じく `outside_project_tmp_path` 配下に、bare repo（`.bare`）+ main の linked worktree + feature の linked worktree（`kaji-fix-593` 相当、main の兄弟）を実 `git` で作る（kaji repo 内の `tmp_path` を使うと fixture 構築失敗時に実 repo の `git worktree list` を拾いうるため）。SKILL から抽出したブロックの placeholder を置換して `bash -c` で実行する。

- **Step 2 正常系**: feature worktree を cwd にして実行 → exit 0、stdout に `MAIN_REPO=<main の物理パス>`（`.bare` ではない）。ブロックの後に `pwd -P` を連結して、作業ディレクトリが main checkout になったことを確認する
- **Step 2 の 0 件**: main worktree を detach して `refs/heads/main` の checkout を無くす → exit 非 0、stdout に `ABORT`、`MAIN_REPO=` を出さず、作業ディレクトリは変わらない
- **Step 2 の複数件**: `git worktree add --force` で main をもう 1 か所に checkout → 同上
- **Step 2 の `git worktree list` 失敗**: git repo 外（`outside_project_tmp_path` 直下）を cwd にする → exit 非 0、`ABORT`、作業ディレクトリ不変
- **Step 4 正常系**: `[main_repo]` を main の物理パスに置換し、cwd を main 以外（例: fixture のルート）にして実行 → exit 0、feature worktree が削除され `git worktree list --porcelain` から消える
- **Step 4 の不正値**: `[main_repo]` が未置換・空文字・相対パス・feature worktree のパス（default branch でない）の各場合 → exit 非 0、`ABORT`、feature worktree は残る

修正前の SKILL では、Step 2 のブロックが `MAIN_REPO=` を出さず `.bare` を代入するだけ、Step 4 のブロックは `$MAIN_REPO` 空で `/../kaji-…` を指すため、これらの Large テストは FAIL する。

### 長時間 acceptance の配置

- 該当なし。追加する検証は pytest の Small / Medium / Large（`large_local`、ローカルの git fixture。1 ケース数百 ms〜数秒）で、nested workflow・外部 agent・fresh 環境の反復を含まない。implement step の timeout に対して所要は無視できる。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定はない |
| docs/ARCHITECTURE.md | なし | issue-close の main checkout の求め方は記載されていない（Step 5.6 の tmp 削除の記述は変更なし） |
| docs/dev/ | なし | `docs/dev/skill-authoring.md:180` 付近は `KAJI_TMP_DIR` の解決が Bash 呼び出しをまたいで残らないことを書くのみで、本変更と矛盾しない。workflow_guide の issue-close の役割記述も変わらない |
| docs/reference/ | なし | API 仕様・規約の変更なし |
| docs/cli-guides/ | なし | CLI 仕様の変更なし |
| AGENTS.md / CLAUDE.md | なし | 規約の変更なし |
| `.claude/skills/issue-close/SKILL.md` | あり | 本変更の対象（Step 2・Step 4・Step 5.6 の注記・status の選択基準） |
| managed starter（kaji-starter-*） | なし（本 Issue では） | starter 追随は Release 後の `/update-starter` が扱う既存運用 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #593 本文 | https://github.com/apokamo/kaji/issues/593 | OB（`:334` / `:343` / `:626` と Step 5.6 の対比）、再現手順と実測出力（`.bare`、`rc=0` で移動しない、`</../kaji-fix-593>`）、EB、完了条件、重要判断（保守者の決定、2026-11-28）、未決事項「値をブロック内で代入するか文脈変数で埋め込むかは設計で決める可逆な判断」 |
| issue-close SKILL（修正対象） | `.claude/skills/issue-close/SKILL.md:329-344`, `:623-629`, `:722-730`, `:948-953`（`a88dc93`） | Step 2 の代入と `cd`、Step 4 の削除と「Step 2 で取得済み」の注記、Step 5.6 の「`git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ checkout（ちょうど 1 件）。Step 2 の `$MAIN_REPO` は使わない（bare 構成では `.bare` になるため）」、status の選択基準 |
| skill 用一時ディレクトリの解決 | `.claude/skills/_shared/skill-tmp-resolve.md` | 「default branch の checkout をちょうど 1 件特定する（issue-close Step 5.6 と同じ方式。bare 構成対応）」の POSIX sh 実装（porcelain ループ、0 件・複数件の判定、`cd -P && pwd -P`）。本設計の Step 2 ブロックの型 |
| #537 設計書 | `draft/design/issue-537-fix-issue-close-reviewed-sha-bash-head.md` § インターフェース・§ 同根箇所の調査 | 文脈変数 `[reviewed_sha]` を記録して後の Step で埋め込みブロック内で検証する慣習。同表で `MAIN_REPO` を fail-closed・変えないと分類し、`RESOLVED` / `RESOLVE_EXIT` / `MODE` / `REVIEW_POLL_VERDICT_PATH` / `EVIDENCE` も fail-closed とした |
| #589 設計書 | `draft/design/issue-589-pr-verify-err-file-resolve-thread.md:60` | 本件を同クラス（ブロックをまたぐシェル変数参照）の別件として切り出した経緯 |
| 既存テストヘルパー | `tests/test_issue_close_reviewed_sha.py`（`extract_shell_blocks` / `find_cross_block_references`） | 「`variable` を参照するのに同じブロック内で代入していないブロックの添字を返す」。本設計の回帰テストで再利用する |
| tmp 削除テストの fixture | `tests/test_issue_close_tmp_cleanup.py`（`repo` fixture、`outside_project_tmp_path`） | 実 `git` で bare + main / feature の linked worktree を作り、抽出ブロックを実 shell で実行する既存パターン。fixture を repo 外に置く理由も記載 |
| issue-start の worktree 配置規約 | `.claude/skills/issue-start/SKILL.md:56` | 「ディレクトリ: `<repo_root>/../<worktree_prefix>-<branch_prefix>-<issue_id>`」。main checkout 基点の `../kaji-[prefix]-[issue_id]` が現行と同じ場所を指す根拠 |
| git-worktree 公式ドキュメント | https://git-scm.com/docs/git-worktree#_porcelain_format | porcelain 形式は各 worktree を `worktree <path>` 行から始め、checkout 中の branch を `branch refs/heads/<name>` 行で示し、bare の場合は `bare` 行を持つ（branch 行なし）。先頭のエントリは main worktree（bare 構成では bare repository）であることも同ページの `list` の説明にある |
| git-symbolic-ref 公式ドキュメント | https://git-scm.com/docs/git-symbolic-ref | `-q` は HEAD が symbolic ref でない（detached）ときにエラーメッセージを出さず非 0 で終わる。Step 4 の default branch checkout 確認に使う |
| テスト規約 | `docs/dev/testing-convention.md` | S/M/L の判定基準（ファイル I/O は Medium、subprocess は Large の `large_local`）とドメイン命名 |

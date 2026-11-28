# [設計] issue-close: Step 2 / Step 4 の main checkout をブロックごとに正しく得る

Issue: #593

## 概要

`issue-close` skill の Step 2 は、`git worktree list | head -1` でシェル変数 `$MAIN_REPO` に代入し、別のコードブロック（= 別の Bash 呼び出し）の `cd "$MAIN_REPO"` と Step 4 の `git worktree remove "$MAIN_REPO/../kaji-…"` がそれを参照している。
これを、Step 5.6 と同じ方法（`git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ checkout がちょうど 1 件）で main checkout を求めて `cd` までを 1 ブロックで済ませる形に改める。porcelain は `-z`（NUL 区切り）で読み、改行を含むパスを途中で切らない。値は文脈変数 `[main_repo]` として記録し、Step 4 はそれを埋め込んだうえで、削除の直前に同じ方法で checkout を数え直し、ちょうど 1 件かつ記録値と物理パスが一致するときだけ削除する。Step 4 より後の各ブロックは、先頭で `[main_repo]` に `cd` してから実行する（削除済みの worktree を作業ディレクトリにしない）。特定できないときは推測で進まず ABORT する。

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
| `[main_repo]` | main checkout（`refs/heads/[default_branch]` を持つ唯一の checkout）の物理絶対パス | Step 2 のブロックが `MAIN_REPO=<path>` として stdout に出した値 | Step 4 のブロック、Step 4 より後の各ブロックの先頭の `cd` |

既存の `[review_poll_mode]` / `[reviewed_sha]` / `[follow_up_issue_id]` と同じく、harness ではなく agent が記録して後の Step で実値に置き換える placeholder である。`[default_branch]` は harness が注入する既存の文脈変数（手動起動では agent が `main` 等に置き換える。Step 5.6 と同じ扱い）。

### 出力（変更前 / 変更後）

| 箇所 | 変更前 | 変更後 |
|------|--------|--------|
| Step 2 の説明 | 「`git worktree list` の最初の行が常に main worktree を示す」 | 「main checkout は `git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ checkout（ちょうど 1 件）。先頭行は bare 構成では `.bare` になるため使わない。Step 5.6 と同じ方法」 |
| Step 2 のブロック | 代入ブロックと `cd` ブロックの 2 つ | `git worktree list --porcelain -z` を NUL 区切りで読んで求める・検証する（改行または `'` を含むパスは ABORT）・`MAIN_REPO=<path>` を出す・`cd` する、を 1 ブロックで行う（下記使用例）。非 0 で終わったら ABORT し、Step 2.5 以降へ進まない |
| Step 2 の記録 | なし | 「出力された `MAIN_REPO=` の値を `[main_repo]` として記録する。後のブロックからシェル変数 `$MAIN_REPO` を参照しない」 |
| Step 4 のブロック | `git worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"` | `[main_repo]` を埋め込み、同じブロック内で `git -C "$MAIN_REPO" worktree list --porcelain -z` から default branch の checkout を数え直す。ちょうど 1 件で、その物理パスが記録値と一致するときだけ `git -C` で削除する（下記使用例） |
| Step 4 の注記 | 「`$MAIN_REPO` は Step 2 で取得済み」 | 「`[main_repo]` は Step 2 で記録した値。未記録・未置換・相対パス、一覧の取得失敗、checkout が 0 件・複数件、記録値と現在の checkout の不一致のいずれかなら削除せず ABORT。merge 済みのため、停止時は Step 2 を再実行して得た値で Step 4 から再開する」 |
| Step 4.5 / 5 / 5.4（共通節）/ 5.5 / 5.5.1 / 5.6 / 6a の各ブロック | 作業ディレクトリは呼び出し側任せ（Step 2 の `cd` の引き継ぎに依存） | 各ブロックの先頭に `MAIN_REPO='[main_repo]'` と `cd -- "$MAIN_REPO" \|\| { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }` を置く（下記使用例。パスはシングルクォートの中に 1 回だけ埋め込む）。`_shared/skill-tmp-resolve.md` のブロックは、Step 5.4 で `MAIN_REPO='[main_repo]'; cd -- "$MAIN_REPO" &&` を前に付けて 1 回の呼び出しで実行すると書く |
| Step 2.1（新設） | なし | Step 2 とは別の Bash 呼び出しで `pwd -P` が `[main_repo]` と一致することを確かめる（起動元の確認。下記使用例）。一致しなければ作業ディレクトリを指定して再実行し、それでも一致しなければ merge 前に ABORT |
| Step 4 の起動元の確認 | なし | 削除前に、そのブロックの `pwd -P` が `[main_repo]` と一致することを確かめ、一致しなければ削除せず ABORT |
| Step 5.6 の注記 | 「Step 2 の `$MAIN_REPO` は使わない（bare 構成では `.bare` になるため）」 | 「ブロックの先頭（マーカー行の直後）で `MAIN_REPO='[main_repo]'` に `cd` して起動時の cwd を揃える。削除の基点は、内側の掃除処理が Step 2 と同じ方法で独立に求める（POSIX sh で自己完結させるため `[main_repo]` は基点に使わない）」。掃除処理の本体は変えない |
| status の選択基準（ABORT 行） | main checkout の特定失敗なし | 「main checkout の特定失敗（`[default_branch]` の checkout が 0 件・複数件、`git worktree list` の失敗、改行または `'` を含むパス、`[main_repo]` の未記録・不正・現在の checkout との不一致、Step 4 より後のブロックで `[main_repo]` に `cd` できない、Step 2.1 / Step 4 で起動元が `[main_repo]` でない、一覧取得が非 0 で終わる）」を追記 |

### 使用例

Step 2（1 回の Bash 呼び出しで実行する。`[default_branch]` は here-document の中の行で実値に置き換え、`'` などをエスケープしない。終端 `KAJI:DEFAULT_BRANCH:EOF` は Git の ref 名に使えない `:` を含むため、有効なブランチ名と一致しない）:

> 以下の使用例は設計時点の骨子である。コードレビュー以降に加えた検証（物理パスの文字を失わない取得、prunable・別リポジトリの拒否、`git check-ref-format` による default branch 名の検証など）を含む最終形の正本は `.claude/skills/issue-close/SKILL.md` とする。

```bash
# kaji-close-main-repo
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF'
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
NL='
'
# 一覧の取得は 1 回だけ。git の終了状態を NUL 区切りの末尾レコードとして同じストリームで受け取る
MAINS=()
LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) wt=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") MAINS+=("$wt") ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { echo "ABORT: git worktree list failed (exit ${LIST_EXIT:-unknown})"; exit 1; }
[ "${#MAINS[@]}" -eq 1 ] \
  || { echo "ABORT: expected exactly one checkout of $DEFAULT_BRANCH, found ${#MAINS[@]}"; exit 1; }
case ${MAINS[0]} in
  *"$NL"* | *"'"*) echo "ABORT: main checkout path contains a newline or single quote"; exit 1 ;;
esac
MAIN_REPO=$(CDPATH= cd -P -- "${MAINS[0]}" && pwd -P) \
  || { echo "ABORT: cannot resolve main checkout"; exit 1; }
case $MAIN_REPO in
  /*) ;;
  *) echo "ABORT: not absolute: $MAIN_REPO"; exit 1 ;;
esac
echo "MAIN_REPO=$MAIN_REPO"
cd -- "$MAIN_REPO"
```

Step 2.1（起動元の確認。Step 2 とは別の Bash 呼び出しで実行する。`[main_repo]` は Step 2 の出力で置き換える）:

```bash
# kaji-close-start-dir
MAIN_REPO='[main_repo]'
START_DIR=$(pwd -P) || { echo "ABORT: cannot determine the working directory"; exit 1; }
[ "$START_DIR" = "$MAIN_REPO" ] \
  || { echo "ABORT: Bash calls do not start in the main checkout: $START_DIR (expected $MAIN_REPO)"; exit 1; }
echo "START_DIR=$START_DIR"
```

このブロックが ABORT したら、実行環境の作業ディレクトリ指定（tool の cwd 引数など）で `[main_repo]` を指定して、もう一度このブロックを実行する。それでも ABORT するなら、merge（Step 3）の前に issue-close 全体を ABORT し、suggestion に「main checkout を作業ディレクトリにして issue-close を起動し直す」と書く。以降のすべての Bash 呼び出しは、同じ起動元（`[main_repo]`）から実行する。

Step 4（`[main_repo]` を Step 2 で記録した値に、`[default_branch]`（Step 2 と同じ here-document）/ `[prefix]` / `[issue_id]` を実値に置き換え、1 回の Bash 呼び出しで実行する）:

```bash
MAIN_REPO='[main_repo]'
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF'
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
case $MAIN_REPO in
  /*) ;;
  *) echo "ABORT: main checkout is not recorded or not absolute: $MAIN_REPO"; exit 1 ;;
esac
# 削除後に次の呼び出しを起動できるよう、起動元が main checkout であることを削除前に確かめる
START_DIR=$(pwd -P) || { echo "ABORT: cannot determine the working directory"; exit 1; }
[ "$START_DIR" = "$MAIN_REPO" ] \
  || { echo "ABORT: this call did not start in the main checkout: $START_DIR"; exit 1; }
MAINS=()
LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) wt=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") MAINS+=("$wt") ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git -C "$MAIN_REPO" worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { echo "ABORT: git worktree list failed (exit ${LIST_EXIT:-unknown})"; exit 1; }
[ "${#MAINS[@]}" -eq 1 ] \
  || { echo "ABORT: expected exactly one checkout of $DEFAULT_BRANCH, found ${#MAINS[@]}"; exit 1; }
CURRENT=$(CDPATH= cd -P -- "${MAINS[0]}" && pwd -P) \
  || { echo "ABORT: cannot resolve main checkout"; exit 1; }
[ "$CURRENT" = "$MAIN_REPO" ] \
  || { echo "ABORT: recorded main checkout does not match the current one: $MAIN_REPO != $CURRENT"; exit 1; }
git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```

Step 4 より後の各ブロックの先頭（例: Step 5）。`[main_repo]` は 1 行目のシングルクォートの中に 1 回だけ埋め込み、以降（診断メッセージを含む）はシェル変数 `$MAIN_REPO` として参照する。Step 2 が `'` と改行を含むパスを拒否するため、シングルクォートの中では `"` `$` `` ` `` `\` や空白を含んでもデータのまま渡る:

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
git pull [git_remote] [default_branch]
```

Step 5.6 のブロックでは、`tests/test_issue_close_tmp_cleanup.py` の抽出マーカー（ブロック 1 行目の `# kaji-issue-tmp-cleanup`）を保つため、上の 2 行はマーカー行の直後に置く。

（上記は方針を示す疑似コード。文言・細部は実装で調整してよいが、下の「方針」の不変条件は守る。）

## 制約・前提条件

- Claude Code / Codex の Bash tool は呼び出しごとに新しいシェルを起動する（シェル変数は次の呼び出しに残らない）。Claude Code では `cd` だけは、成功して作業ディレクトリ内で終わった場合に次の呼び出しへ引き継がれうるが、保証はない（各呼び出しが起動時の cwd に戻る実行環境もある）。起動時の cwd が削除対象の feature worktree だと、Step 4 の削除後の呼び出しは `ENOENT` で起動できないか、存在しない cwd で git / kaji が失敗する（review-design の再現）。そのため Step 2 の `cd` は既存の意図として残すが、Step 4 は `git -C` を使い、Step 4 より後のブロックは自分で `[main_repo]` に `cd` する。Step 2.5〜Step 3 は削除前で、起動時の cwd（feature worktree または main checkout。どちらも同じリポジトリ）が存在するため変えない
- Step 2 のブロックは agent のシェルで直接実行する（`sh -s` の子プロセスにすると `cd` が親に効かない）。そのため bash のフェンスに置き、NUL 区切りの読み取りに bash の `read -r -d ''`・配列・プロセス置換を使う（macOS 標準の bash 3.2 でも使える構文に限り、`mapfile -d` は使わない）。`realpath` / `readlink -f` は使わない（Step 5.6 と同じ GNU / BSD 両対応方針）
- `git worktree list --porcelain -z` は Git 2.36 以降（開発環境は Git 2.43.0）。プロセス置換では git の終了状態を `$?` で取れない。終了状態を確かめる呼び出しと解析する呼び出しを分けると、後者だけが失敗した場合（出力の途中で非 0 になる場合を含む）に解析結果を使ってしまう（verify-design の再現: 有効なレコードを出してから exit 42 で終わるスタブで、Step 2 は `MAIN_REPO=` を出し、Step 4 は削除に進んだ）。そこで一覧を 1 回だけ取得し、同じプロセス置換の中で git の直後に `printf 'kaji-list-exit %s\0' "$?"` を末尾レコードとして流す。この末尾レコードが無い、または 0 でなければ、それまでに読んだ checkout は使わず ABORT する。porcelain の属性名（`worktree` / `HEAD` / `branch` / `bare` / `detached` / `locked` / `prunable`）と衝突しない名前にする
- `[main_repo]` はシングルクォートで埋め込むため、パスに `'` を含む場合は Step 2 で ABORT する（埋め込み時の引用崩れを防ぐ）。改行を含むパスは、行単位で読むと最初の行で切れ、同名の兄弟ディレクトリがあると別パスとして成功してしまう（review-design の再現）。`-z` で完全なパスを読み、改行を含むパスは `[main_repo]` に埋め込めないため ABORT する
- worktree のパス規約 `<main checkout>/../kaji-[prefix]-[issue_id]` は変えない。bare 構成（`/home/aki/dev/kaji/main` と `/home/aki/dev/kaji/kaji-fix-593` が兄弟）と非 bare 構成（main repo と worktree が兄弟）のどちらでも、main checkout を基点にすると現行の Issue NOTE `../kaji-[prefix]-[issue_id]` と同じ場所を指す（`issue-start` の規約 `<repo_root>/../<worktree_prefix>-<branch_prefix>-<issue_id>` と一致）
- Step 2.5〜Step 3 の手順、Step 4.5 以降のブロックの先頭の `cd` 以外、Step 5.6 のブロック本体は変えない（スコープ外）
- Step 5.6 と `_shared/skill-tmp-resolve.md` の選択ループも行単位で読むため、改行を含む main checkout では同じ短縮が起こりうる。本 Issue の完了条件（Step 2 / Step 4）の外のため、別 Issue として報告する

## 方針

1. **Step 2 を 1 ブロックに統合**: main checkout の決定・検証・stdout への記録・`cd` を 1 回の Bash 呼び出しで終える。`git worktree list --porcelain -z` を NUL 区切りで読み、改行を含むパスを切らずに扱う（含む場合は ABORT）。一覧の失敗は空の結果と区別して ABORT する（Step 5.6 は削除をスキップするだけなので `2>/dev/null` で握りつぶすが、Step 2 は以降の merge / 削除の前提なので fail-loud にする）。
2. **値の受け渡しは文脈変数**: Step 2 が出した `MAIN_REPO=<path>` を `[main_repo]` として記録し、Step 4 はシェル変数を引き継がずに埋め込む。これは同 SKILL の `[reviewed_sha]`（#537）・`[follow_up_issue_id]` と同じ慣習で、Issue EB が挙げる選択肢の一つ。
3. **Step 4 は削除直前に再検証**: 埋め込んだ値が絶対パスであること（未置換の `[main_repo]`・空値は `/` で始まらないので弾ける）を確かめ、`git -C "$MAIN_REPO" worktree list --porcelain -z` から Step 2 と同じ方法で default branch の checkout を数え直す。ちょうど 1 件で、その物理パスが記録値と一致するときだけ `git -C "$MAIN_REPO" worktree remove` で削除する。Step 2 の後に checkout が 0 件・複数件になった場合、記録値に `.bare` など別のパスを渡した場合（bare の HEAD が `refs/heads/main` を指していても、一覧上の checkout と一致しない）は削除せず ABORT する。
4. **Step 4 より後の呼び出しの起動元を保証**: 削除後の呼び出しが削除済みの cwd で起動されると、ブロックの中身に関係なく `ENOENT` で起動できない（verify-design の再現）。ブロック内の `cd` では救えないため、起動元そのものを main checkout にする。(a) Step 2.1 で、独立した呼び出しの起動元が `[main_repo]` であることを merge 前に確かめる。Claude Code では Step 2 の `cd` が引き継がれれば一致する。引き継がれない環境では tool の cwd 指定で `[main_repo]` を指定して再確認し、指定できない・一致しない環境では merge 前に ABORT する（副作用なし）。(b) Step 4 も削除前に自分の起動元が `[main_repo]` であることを確かめる（Step 2.1 の後に起動元が変わった場合の防御）。(c) Step 4.5 / 5 / 5.4（共通節）/ 5.5 / 5.5.1 / 5.6 / 6a の各ブロックは先頭で `MAIN_REPO='[main_repo]'` を代入して `cd -- "$MAIN_REPO"` し、失敗したら ABORT する（起動元の指定を誤った場合の検出）。harness 経由の close step は main checkout を作業ディレクトリとして起動するため、(a) は通常そのまま通る。
5. **不変条件**:
   - Step 2 / Step 4 の各ブロックは、別ブロックで代入したシェル変数を参照しない
   - SKILL 内に `git worktree list | head -1` を残さない。main checkout の求め方は Step 2 / Step 5.6（と Step 4 の再確認）で `refs/heads/[default_branch]` を持つ checkout に揃える
   - 0 件・複数件・`git worktree list` 失敗・改行を含むパス・記録値と現在の checkout の不一致では `cd`（Step 2）も `git worktree remove`（Step 4）も実行しない
   - Step 4 より後の呼び出しは、merge 前（Step 2.1）と削除前（Step 4）に確かめた起動元 `[main_repo]` から起動する。各ブロックは先頭でも `[main_repo]` に移動する
   - 一覧は 1 回だけ取得し、その取得の終了状態が 0 のときだけ解析結果を使う
   - `[main_repo]` は各ブロックでシングルクォートの中に 1 回だけ現れる
6. **ABORT の扱い**: Step 2 の ABORT は merge 前なので副作用なし。Step 4 の ABORT は Step 3 の merge 後に起こりうる（記録・置換の誤り、または Step 2 の後に worktree 構成が変わった場合）。このときの verdict には、PR は merge 済み・worktree は未削除であることと停止理由を evidence に書き、suggestion は「`git worktree list --porcelain` で default branch の checkout を 1 件に戻したうえで Step 2 のブロックを再実行し、得た値を `[main_repo]` として Step 4 から再開する（Step 3 の merge は再実行しない）」とする。Step 4 より後のブロックで `cd` に失敗した場合も、同じく完了済みの Step を evidence に書いて ABORT する。status の選択基準の ABORT 行に追記する。

### 検討した代替案

| 案 | 内容 | 採否 |
|----|------|------|
| A. 各ブロックで `git worktree list \| head -1` を再代入 | ブロックまたぎは解消 | 不採用。bare 構成で `.bare` を指したままになる（Issue 重要判断「理由」） |
| B. Step 4 でも porcelain の選択ループを丸ごと再実行 | 文脈変数の記録誤りに依存しない | **採用（D と併用）**。初版では重複を避けて `symbolic-ref` による HEAD の確認にとどめたが、review-design で、Step 2 の後に checkout が複数になった場合と `.bare` を渡した場合に削除が進むことが再現された。削除直前の一意性と記録値との一致は、数え直さないと保証できない。ループの重複（Step 2 / Step 4 / Step 5.6）は受け入れる |
| C. Step 4 で harness 注入の `[worktree_dir]` を使う | main checkout を経由しない | 不採用。手動起動では注入されず、Step 1 が Issue 本文から得る相対パス規約と二重化する。Issue の完了条件（Step 4 の main checkout の求め方を揃える）の外に出る |
| D.（採用）Step 2 で決定して `[main_repo]` を記録、Step 4 は埋め込み + 再検証（B） | — | 採用 |
| E. 改行を含むパスを行単位のまま「曖昧」と判定して ABORT | `-z` を使わない | 不採用。行単位の出力からは、改行を含む 1 件と、`worktree` 行に続く無関係な行を区別できない。`-z` なら完全なパスを得たうえで改行の有無を判定できる |
| F. 後続 Step の作業ディレクトリを tool の cwd 指定に任せるだけにする | ブロックを変えない | 不採用。cwd 指定の可否は実行環境で異なり、指定を誤っても気付けない。採用案は Step 2.1 / Step 4 で起動元を検査し、合わなければ merge・削除の前に止める |
| G. 各ブロック先頭の `cd` だけで対応する | 2dee501 の案 | 不採用。削除済みの cwd ではプロセス自体が起動できず、`cd` の行に到達しない（verify-design 指摘 3） |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| Step 2 / Step 4 で使う main checkout の求め方 | Step 5.6 と同じ（porcelain で `branch refs/heads/[default_branch]` を持つ checkout がちょうど 1 件）。特定できなければ ABORT | Issue #593 本文「重要判断」（保守者の決定、2026-11-28）と「完了条件」3・4 項目目 | `git worktree list` の失敗も ABORT に含める。物理パス化（`cd -P && pwd -P`）、絶対パスと `'` を含まないことの検証を追加 |
| 値をブロック内で求めるか文脈変数で埋め込むか | Step 2 は 1 ブロックで決定して `cd`、Step 4 は文脈変数 `[main_repo]` を埋め込みブロック内で検証 | AI の仮定。Issue 本文「重要判断 / 未決事項」が「設計で決める可逆な判断」と明記。根拠: 同 SKILL の `[reviewed_sha]`（#537）・`[follow_up_issue_id]` の慣習。検査先: review-design / review-code | Step 4 で削除直前に checkout を数え直し、1 件かつ記録値と物理パスが一致することを確かめる（代替案 B を併用。review-design 指摘 1） |
| Step 4 の作業ディレクトリ | git は `git -C "$MAIN_REPO"` で実行し、そのうえで削除前に起動元（`pwd -P`）が `[main_repo]` と一致することを確かめる | AI の仮定。根拠: Step 2 の `cd` の引き継ぎは Claude Code では作業ディレクトリ内の場合に限られ、Codex では保証されない（制約・前提条件）。`git -C` で git の対象を固定し、起動元の確認で削除後の呼び出しを起動できることを保証する（方針 4）。削除対象のパスは変えないため挙動の範囲は広がらない。検査先: review-design / review-code | Large テストは正常系を main checkout から起動し、main 以外からの起動は ABORT と削除なしを確かめる |
| Step 4 より後のブロックの作業ディレクトリ | Step 2.1 と Step 4 で起動元が `[main_repo]` であることを確かめ（合わなければ merge・削除の前に ABORT）、各ブロックの先頭でも `MAIN_REPO='[main_repo]'` から `cd`、失敗なら ABORT | AI の仮定。根拠: review-design 指摘 3 の再現（削除済み feature worktree を cwd にした次の呼び出しが `ENOENT`）。Issue 目的「手順どおりに実行したとき…意図した main checkout / worktree を指す」の範囲内で、Step 4 の削除が後続を壊さないための最小の追加。検査先: verify-design / review-code | 先頭の `cd` は Step 4.5 / 5 / 5.4（共通節）/ 5.5 / 5.5.1 / 5.6 / 6a に限定し、削除前の Step 2.5〜3 は変えない。起動元の確認は Step 2.1（merge 前）と Step 4（削除前）の 2 か所 |
| パスの埋め込み | `[main_repo]` は各ブロック 1 行目の `MAIN_REPO='…'` に 1 回だけ埋め込み、以降は `$MAIN_REPO` で参照 | AI の仮定。根拠: verify-design 退行 1（二重引用符の中に埋め込むと `"` を含むパスで構文エラー）。Step 2 が `'` と改行を拒否するので、シングルクォート内は常にデータになる。検査先: verify-design / review-code | — |
| porcelain の読み方 | `--porcelain -z` を NUL 区切りで読み、改行・`'` を含むパスは ABORT | AI の仮定。根拠: review-design 指摘 2 の再現と Git 公式の `-z` の説明。Issue の決定（ちょうど 1 件の checkout）の判定を正確にする詳細化。検査先: verify-design / review-code | Git 2.36 以降を前提とする |
| Step 5.6 の扱い | 掃除処理の本体は変えず、先頭で `[main_repo]` に `cd` する前置きを加え、注記を「起動時の cwd は `[main_repo]`、削除基点は内側で独立に求める」に揃える | AI の仮定。根拠: 修正後は Step 2 が `.bare` を返さないため現行注記の理由が誤りになる。本体は POSIX sh で自己完結させる既存設計（#509）でテスト済み。検査先: review-design | — |
| Step 2.5 の他のブロックまたぎ変数 | 変えない | 既存契約: #537 設計書 § 同根箇所の調査（fail-closed・変えない）。Issue #593 の完了条件は Step 2 / Step 4 に限る | — |

## テスト戦略

### 変更タイプ

- 実行時コード変更に準ずる（agent が実行する skill の shell 手順と停止条件を変える）。Python コードは変えないが、bug 修正のため再現テストを必須とする。

テストファイルは新規 `tests/test_issue_close_main_repo.py`（`testing-convention.md` のドメイン命名。既存の `test_issue_close_*.py` と並べる）。ブロック抽出とブロックまたぎ検出は `tests/test_issue_close_reviewed_sha.py` の `extract_shell_blocks` / `find_cross_block_references` を import して再利用する（#589 の `tests/test_skill_pr_verify_resolve_thread.py` と同じ方法）。

### Small テスト

- `find_cross_block_references` を `MAIN_REPO` に適用したときの判定: 修正前の形（代入ブロックと参照ブロックが別）を表すインライン markdown で参照ブロックを検出し、修正後の形（Step 2 は同一ブロック内代入、Step 4 は `MAIN_REPO='[main_repo]'` で代入）では検出しないこと。SKILL.md に依存しない純粋ロジックの検査

### Medium テスト（SKILL.md の読み込み。既存 `test_issue_close_reviewed_sha.py` と同じく file I/O を伴う静的検査を medium とする）

- **ブロックまたぎの回帰（完了条件 1・2）**: `### Step 2:` 〜 `### Step 2.5`、`### Step 4:` 〜 `### Step 4.5` の各節で、`MAIN_REPO` を含むブロックがあり、`find_cross_block_references(..., "MAIN_REPO") == []`。修正前の `a88dc93` ではそれぞれ `[1]` / `[0]` を返して FAIL する（Red 証跡は本設計書 OB の実測）。全体走査ではなく節単位にするのは、`extract_shell_blocks` がファイル全体では言語指定なしの閉じフェンスを取り違えるため
- **求め方の統一（完了条件 3）**: SKILL 全体に `git worktree list | head -1` が無い。Step 2 のブロックが `git worktree list --porcelain -z`・`read -r -d ''` と `branch refs/heads/$DEFAULT_BRANCH`（または `[default_branch]`）を含み、`MAIN_REPO=` を echo し、`cd` を同じブロックで行う。Step 4 のブロックが `MAIN_REPO='[main_repo]'` を代入し、`git -C "$MAIN_REPO" worktree list --porcelain -z` で数え直してから `git -C "$MAIN_REPO" worktree remove` を使う（数え直しが削除より前にある）
- **ABORT の明記（完了条件 4）**: Step 2 節に「0 件または複数件なら ABORT し Step 2.5 以降へ進まない」旨、Step 4 節に `[main_repo]` が未記録・不正なら削除しない旨が書かれている。status の選択基準の ABORT 行（1 行だけであることは既存テストが検査）に main checkout の特定失敗が含まれる
- Step 5.6 の注記から「bare 構成では `.bare` になるため」という Step 2 前提の記述が消えている
- **Step 4 より後の作業ディレクトリ（指摘 3）**: `### Step 4.5` 〜 `## Verdict 出力` と「共通: ワークフロー完了後の確認項目の移管」節の bash / sh ブロックのうち、git / kaji / python / sh を実行するものすべてが、最初の実行行（Step 5.6 はマーカー行の次）で `MAIN_REPO='[main_repo]'` を代入し、次の行で `cd -- "$MAIN_REPO"` して失敗時に ABORT する。各ブロックで `[main_repo]` の出現は 1 回だけで、二重引用符の中に現れない。Step 5.4 に skill-tmp-resolve を同じ前置き付きで実行する旨がある。Step 2.1 節があり、起動元が一致しない場合に merge 前に ABORT する旨がある。Step 4 のブロックで起動元の確認と数え直しが `worktree remove` より前にある。修正前の SKILL では FAIL する
- **一覧取得は 1 回（指摘 1）**: Step 2 / Step 4 のブロックで `worktree list --porcelain -z` の呼び出しがそれぞれ 1 回だけで、`kaji-list-exit` の末尾レコードを検査している
- **Step 5.6 の既存テストとの整合**: `tests/test_issue_close_tmp_cleanup.py` の抽出（ブロック 1 行目の `# kaji-issue-tmp-cleanup`）が引き続き 1 件にマッチし、同ファイルの `_run` のプレースホルダー置換に `[main_repo]` を加えて既存の Large テストが通る。Step 5.6 の内側の削除基点（default branch の checkout を独立に求める）は変えず、cwd の説明を「先頭で `[main_repo]` に移動する」に揃える

### Large テスト（`large` + `large_local`。subprocess で実 `bash` / 実 `git` を使い、ネットワークなし）

fixture は `test_issue_close_tmp_cleanup.py` と同じく `outside_project_tmp_path` 配下に、bare repo（`.bare`）+ main の linked worktree + feature の linked worktree（`kaji-fix-593` 相当、main の兄弟）を実 `git` で作る（kaji repo 内の `tmp_path` を使うと fixture 構築失敗時に実 repo の `git worktree list` を拾いうるため）。SKILL から抽出したブロックの placeholder を置換して `bash -c` で実行する。

- **Step 2 正常系**: feature worktree を cwd にして実行 → exit 0、stdout に `MAIN_REPO=<main の物理パス>`（`.bare` ではない）。ブロックの後に `pwd -P` を連結して、作業ディレクトリが main checkout になったことを確認する
- **Step 2 の 0 件**: main worktree を detach して `refs/heads/main` の checkout を無くす → exit 非 0、stdout に `ABORT`、`MAIN_REPO=` を出さず、作業ディレクトリは変わらない
- **Step 2 の複数件**: `git worktree add --force` で main をもう 1 か所に checkout → 同上
- **Step 2 の `git worktree list` 失敗**: git repo 外（`outside_project_tmp_path` 直下）を cwd にする → exit 非 0、`ABORT`、作業ディレクトリ不変
- **Step 4 正常系**: `[main_repo]` を main の物理パスに置換し、起動時の cwd を記録済みの main checkout にして実行 → exit 0、feature worktree が削除され `git worktree list --porcelain` から消える
- **Step 4 の起動元が main 以外**: 同じ置換で、起動時の cwd を main 以外（fixture のルートと feature worktree の各場合）にして実行 → exit 非 0、`ABORT`、`worktree remove` に進まず feature worktree は残る
- **Step 4 の不正値**: `[main_repo]` が未置換・空文字・相対パス・feature worktree のパス（default branch でない）・`.bare` のパス（bare の HEAD は `refs/heads/main` を指す）の各場合 → exit 非 0、`ABORT`、feature worktree は残る
- **Step 2 の後に構成が変わった場合（指摘 1）**: Step 2 で `[main_repo]` を得た後、`git worktree add --force` で main の checkout を 2 件にする、または main を detach して 0 件にする → Step 4 は exit 非 0、`ABORT`、feature worktree は残る
- **改行を含むパス（指摘 2）**: main checkout を `main<改行>checkout` の名前で作り、兄弟に通常のディレクトリ `main` を置く → Step 2 は exit 非 0、`ABORT`、`MAIN_REPO=` を出さず、`main` へ移動しない。初版の行単位の読み方では exit 0 で `main` を出力していた（review-design の再現）
- **一覧取得の失敗（指摘 1）**: PATH の先頭に置いた git スタブが、有効な NUL レコード（default branch の checkout 1 件）を出してから exit 42 で終わる → Step 2 は exit 非 0・`ABORT`・`MAIN_REPO=` を出さず移動しない。Step 4 は exit 非 0・`ABORT`・`worktree remove` を呼ばない（スタブが引数を記録し、`remove` の記録が無いことを確認）
- **起動元の確認（指摘 3）**: Step 2.1 を feature worktree を cwd にした独立プロセスで実行 → exit 非 0・`ABORT`。main checkout を cwd にすると exit 0。Step 4 を feature worktree を cwd にして実行 → exit 非 0・`ABORT`・feature worktree は残る
- **削除後の独立した後続呼び出し（指摘 3）**: fixture に local の bare を `origin` として用意する。main checkout を cwd にした別々の `subprocess.run` で Step 2 → Step 2.1 → Step 4 を順に実行して feature worktree を削除し、その後に **新しい** `subprocess.run`（cwd は main checkout）で Step 5 のブロックを実行する → exit 0 で `git pull` が成功する。対照として、削除済みの feature worktree を cwd に指定した起動は `FileNotFoundError`（`ENOENT`）になることを確かめ、起動元の確認がこれを merge・削除の前に防ぐ根拠とする
- **埋め込みの安全性（退行 1）**: 空白・`"`・`$`・`` ` ``・`\` を含む名前の main checkout で Step 2 → Step 5 のブロック（`[main_repo]` を置換）を実行 → `bash -n` が exit 0、実行も exit 0 で、そのディレクトリに移動している。`'` を含む名前では Step 2 が ABORT する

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
| git-worktree 公式ドキュメント（`-z`） | https://git-scm.com/docs/git-worktree#_options | `-z`: `--porcelain` と併用すると各行を改行ではなく NUL で終える。改行を含むパスでも porcelain を解析できる。Step 2 / Step 4 の読み方の根拠 |
| GNU Bash マニュアル（`read`） | https://www.gnu.org/software/bash/manual/bash.html#index-read | `-d delim`: 改行ではなく delim の最初の文字で入力行を終える。delim が空文字列なら NUL で終える。NUL 区切りの読み取りの根拠 |
| review-design の指摘 | https://github.com/apokamo/kaji/issues/593#issuecomment-7241184133 | 指摘 1〜3 の再現（Step 2 後の複数 checkout と `.bare` で Step 4 が削除、改行パスで短い別パスへ移動、削除済み cwd で `ENOENT`） |
| テスト規約 | `docs/dev/testing-convention.md` | S/M/L の判定基準（ファイル I/O は Medium、subprocess は Large の `large_local`）とドメイン命名 |

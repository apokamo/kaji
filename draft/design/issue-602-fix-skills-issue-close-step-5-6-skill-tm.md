# [設計] issue-close Step 5.6 と skill-tmp-resolve の main checkout 選択と default branch 名の受け取りを Step 2 にそろえる

Issue: #602

## 概要

`.claude/skills/issue-close/SKILL.md` Step 5.6（`# kaji-issue-tmp-cleanup`）と
`.claude/skills/_shared/skill-tmp-resolve.md`（`# kaji-skill-tmp-resolve`）は、改行を含む main checkout の
パスを最初の行で切り、同じ接頭辞の無関係な兄弟ディレクトリを基点にする。また `DEFAULT_BRANCH='[default_branch]'`
の埋め込みが `'` を含む有効なブランチ名で Bash/sh の構文エラーになる。両ブロックを #593 後の Step 2 / Step 4 と
同じ読み方（`git worktree list --porcelain -z`、改行・`'` を含むパスは選ばない）と同じ受け取り方
（引用符付き here-document + `git check-ref-format`）にそろえる。

## 背景・目的

基点を誤ると、Step 5.6 は無関係な `<dir>/tmp/kaji/<issue_id>` を `rm -rf` し、skill-tmp-resolve はそこに
`tmp/kaji/.gitignore` と `manual-XXXXXX` を作る。#593 で Step 2 / Step 4 だけを直したため、同じ SKILL 内で
main checkout の選び方が 2 通りある（Step 2 の本文は「Step 5.6 と同じ方法」と書いているが、現状は一致しない）。

### Observed Behavior（OB）

Issue 本文 § OB の再現手順 A / B（fix-ready で main `62a7d5b`・Git 2.43.0 の隔離 Git リポジトリで実測）:

- **A（改行を含む main checkout）**: main checkout が `<base>/main<改行>checkout`、兄弟に通常の dir
  `<base>/main/tmp/kaji/602/keep-me`、`KAJI_TMP_DIR` 未設定、cwd は feature worktree `<base>/feat`
  - skill-tmp-resolve: exit 0、標準出力 `<base>/main/tmp/kaji/602/manual-XXXXXX`。`<base>/main` 配下に
    `tmp/kaji/.gitignore` と `manual-XXXXXX` が作られた
  - Step 5.6（`[close_via_harness]`=`0`）: exit 0、`TMP_CLEANUP_RESULT=削除済み`。`<base>/main/tmp/kaji/602`
    （`keep-me` を含む）が削除された
- **B（`'` を含む default branch 名）**: 両ブロックの `[default_branch]` を `release'o` に置き換えて `bash -n` →
  両方 exit 2（`対応する ''' を探索中に予期しないファイル終了 (EOF) です`）

### Expected Behavior（EB）

Issue 本文 § EB をそのまま採用する（根拠: #593 の最終版 `dff431a` の Step 2 / Step 4、
`docs/dev/skill-authoring.md` § `KAJI_TMP_DIR` の既存契約、各ブロックの既存の失敗時規則）。

- A の手動経路で、skill-tmp-resolve は何も作らずに非 0 で終了し、Step 5.6 は何も削除せずスキップを記録する（exit 0）
- B の `release'o` で両ブロックとも構文エラーにならない（skill-tmp-resolve は harness 経由・手動経路の両方）
- Step 5.6 は `CLOSE_VIA_HARNESS` によらず default branch 名を `git check-ref-format "refs/heads/$DEFAULT_BRANCH"`
  で検証し、その branch の checkout を基点にする。検証を通らない値では何も削除せずスキップする
- skill-tmp-resolve の手動経路は同じ選択と検証をし、検証・選択に失敗したら一時 dir を作らずに非 0 で終了する。
  harness 経由（`KAJI_TMP_DIR` 設定済み）は main checkout の選択と default branch 名の検証をせず、有効な
  `KAJI_TMP_DIR` の物理パスを従来どおり返す

### 再現手順（steps-to-reproduce）

Issue 本文 § OB の手順 A / B を正本とし、回帰テストの fixture として固定する。

1. `git init -b main "<base>/main<改行>checkout"`、空 commit を 1 つ作る
2. `git worktree add "<base>/feat" -b fix/602`
3. `<base>/main/tmp/kaji/602/keep-me` を作る（main checkout ではない兄弟 dir）
4. `KAJI_TMP_DIR` 未設定、cwd `<base>/feat` で各ブロックをプレースホルダー置換して実行する
5. 観測: 上記 OB A
6. （B）`[default_branch]` を `release'o` に置換して `bash -n` / `sh -n` → exit 2

### 根本原因（Root Cause）

1. **行単位の読み取り**: 両ブロックは `git worktree list --porcelain | while IFS= read -r line` で一覧を読む。
   porcelain の非 `-z` 形式では、パスに含まれる改行がレコード区切りと区別できない。`worktree <base>/main<改行>checkout`
   は `worktree <base>/main` と `checkout` の 2 行になり、`wt=<base>/main` が記録されたまま次の
   `branch refs/heads/main` 行に一致して、兄弟 dir が「main checkout がちょうど 1 件」と判定される。
   `cd -P` は実在する兄弟 dir に成功するため、どの後続ガードも止めない
2. **シングルクォート埋め込み**: `DEFAULT_BRANCH='[default_branch]'` は実値をシングルクォートの中に置く。
   `git check-ref-format --branch` を通る `release'o` は `'` で引用を閉じ、残りの `'` が対にならず構文エラーになる
3. **いつから**: Step 5.6 のブロックは #509（Issue の一時作業ディレクトリ削除の導入）から、skill-tmp-resolve は
   #548（`0732b65`「resolve skill temp files per Issue/attempt…」。Step 5.6 と同じ方式をコピー）から
4. **同根の他箇所**: `git worktree list --porcelain` を行単位で読む / `'[default_branch]'` を埋め込む箇所のうち、
   issue-close Step 2 / Step 4 は #593（`dff431a`）で修正済み。残りは本 Issue の 2 ブロックだけ
   （保守者の追記 issuecomment-7241903937 が列挙。設計時に `.claude/skills/` を
   `git worktree list --porcelain` と `DEFAULT_BRANCH='` で検索して確認する手順を実装工程の最初に置く）

## インターフェース

bug 修正のため、各ブロックの外部契約（プレースホルダー、出力形式、終了コード）は維持し、受け取り方と失敗理由だけを変える。

### 入力

| ブロック | プレースホルダー | 変更前 | 変更後 |
|----------|------------------|--------|--------|
| skill-tmp-resolve | `[issue_id]` | `ISSUE_ID='[issue_id]'`（数字検証） | 変更なし |
| skill-tmp-resolve | `[default_branch]` | `DEFAULT_BRANCH='[default_branch]'` | 外側シェルで引用符付き here-document（終端 `KAJI:DEFAULT_BRANCH:EOF`）から番兵付きで受け取り、環境変数で内側へ渡す |
| Step 5.6 | `[main_repo]` / `[issue_id]` / `[close_via_harness]` | 現行どおり | 変更なし |
| Step 5.6 | `[default_branch]` | `DEFAULT_BRANCH='[default_branch]' \` | 同上（here-document で受け取り、環境変数で内側へ渡す） |

いずれのブロックも `[default_branch]` の出現は 1 回（here-document の値の行）に保つ。

### 出力

- **skill-tmp-resolve**: 成功時は標準出力 1 行（絶対パス）・exit 0。失敗時は標準エラーに理由・非 0・一時 dir を作らない（従来どおり）。
  新たな失敗理由: default branch 名が不正、`git worktree list` の失敗、候補が prunable、候補パス（解決の前後）が
  改行・`'` を含む・絶対パスでない、候補が cwd と別リポジトリ・worktree の最上位でない・default branch を checkout していない
- **Step 5.6**: 常に exit 0、`TMP_CLEANUP_RESULT=<値>` 1 行（従来どおり）。上と同じ理由は `スキップ（<理由>）` として記録し何も削除しない。
  `cd -- "$MAIN_REPO"` 失敗時の ABORT（既存の例外）は変えない

### 使用例

```sh
# skill-tmp-resolve（手動経路、default branch が release'o の repo）
# [default_branch] の行に release'o をそのまま書く（エスケープしない）
# → 標準出力: <release'o の checkout>/tmp/kaji/602/manual-XXXXXX
```

```sh
# Step 5.6（改行を含む main checkout）
# → TMP_CLEANUP_RESULT=スキップ（main checkout のパスが改行または ' を含む、または絶対パスでない）
```

## 制約・前提条件

- **POSIX sh 本体を維持する**: 両ブロックは「本体は POSIX sh で実行する（GNU / BSD 両対応。`realpath` /
  `readlink -f` を使わない）」と明記し、`tests/test_skill_tmp_paths.py` は resolver を `sh -c`（Ubuntu では dash）で
  実行する。Step 2 / Step 4 の Bash 専用構文（`read -d ''`・配列・プロセス置換）は使えない
- 外側シェル部分（here-document の受け取り）も POSIX sh で動く構文に限る（`$(cat <<'X' && printf . ... )`、`${V%.}`、
  `${V%"$NL"}`、代入前置の環境変数渡し）。置換規則に従った値なら、外側シェルで `errexit` が有効でも受け取りの段階では終了せず、
  外側シェルでコマンド解決の試行も起きないこと
- **値はスクリプトに 1 行としてだけ埋め込む**: 引用符付き here-document は、終端と同じ行が現れるとそこで終わり、後続の行を
  シェルとして解釈する。どの終端を選んでも、任意の値に対してこれを防ぐことはできない（値が終端と同じ 1 行でも、
  後続の本来の終端行がコマンドとして実行され、その標準出力が値になりうる。複数行なら構文エラーや任意コマンドの実行になる）。
  そこで `[default_branch]` の置換規則を「値が ASCII 制御文字（0x00–0x1F と 0x7F。NUL・LF・CR を含む）または `:` を 1 つでも含む場合は、
  値全体の代わりに `:` 1 文字を置く」とする（方針 § 1）。有効な ref 名は制御文字も `:` も含めないため（git-check-ref-format(1) の規則 4）、
  この写しで有効な値が不正になることも、不正な値が有効になることも無い。終端 `KAJI:DEFAULT_BRANCH:EOF` は `:` を含むため、写した後の本文（1 行・`:` を含まないか `:` 1 文字）は
  終端と一致し得ない。設定読み込み（`kaji_harness/config.py`）は default branch を任意の文字列として受理し、`kaji config default-branch` も
  NUL を含む値をそのまま出力するため、規則はブロック側に置く
- **規則は値がシェルに入る前のバイト列に適用する**: シェルは NUL を保持できず、コマンド置換・here-document・変数のどれを通っても NUL は
  失われる（または警告付きで捨てられる）。NUL を失った残りが有効な ref 名になりうるため（例: `ma`+NUL+`in` → `main`）、シェル内の
  `git check-ref-format` では検出できない。したがって判定は、設定・CLI・context variable から得た値をスクリプトへ書き込む前に行う（方針 § 1）
- **Git 2.36 以上**（`git worktree list -z`）。古い Git では一覧取得が失敗し、resolver は非 0・Step 5.6 はスキップに
  倒れる（fail-closed）。Step 2 は既に同じ前提を持つ
- harness 経由の `KAJI_TMP_DIR` 契約（`docs/dev/skill-authoring.md` § `KAJI_TMP_DIR`、resolver の起動経路表）を変えない
- 失敗時規則を変えない: resolver は非 0 で停止し呼び出し元は後続の一時ファイル操作に進まない（§ 利用規則
  「失敗したら停止する」。`/tmp` へ fallback しない）。Step 5.6 は削除をスキップし close を ABORT にしない
- `.claude/skills/` は managed starter へ追随する対象だが、starter 側の反映は Release 後の `/update-starter` の責務で本 Issue の範囲外

## 方針

### 1. default branch 名の受け取り（両ブロック共通・外側シェル）

Step 2 / Step 4 と同じ受け取り方（引用符付き here-document、終端 `KAJI:DEFAULT_BRANCH:EOF`、`cat ... && printf .` の番兵、
末尾の改行 1 つだけを外す）を、Step 2 と同じ字面で外側シェルに置き、内側 `sh -s` には環境変数で渡す:

```sh
NL='
'
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
DEFAULT_BRANCH=$DEFAULT_BRANCH ISSUE_ID='[issue_id]' sh -s <<'KAJI_SKILL_TMP_EOF'
...
KAJI_SKILL_TMP_EOF
```

- **置換規則**（両ブロックの手順本文と、値の行の直前のコメントに明記する）: `[default_branch]` の行に値をエスケープせずそのまま
  1 行として置く。値が ASCII 制御文字（0x00–0x1F・0x7F。NUL・LF・CR を含む）または `:` を 1 つでも含む場合（末尾の LF だけの場合も含む）は、
  値全体の代わりに `:` を置く。`:` は `git check-ref-format` を通らないため、通常の不正値と同じ経路別結果になる
- **判定の時点と手段**（手順本文に明記する）: 判定は値がシェル変数やコマンド置換に入る前のバイト列に対して行う。手動で
  `kaji config default-branch` から値を得る場合は、出力をパイプのまま次で調べ、どちらかが成り立てば `:` を置く（`$(...)` で受けてから
  調べると NUL が既に失われているため不可）:
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` が 0 でない（LF 以外の制御文字または `:`）
  - `kaji config default-branch | wc -l` が 1 でない（CLI が足す末尾の LF 以外に LF がある）

  harness が context variable で渡す値や他の取得元の値も、同じ基準（バイト列に制御文字または `:` があるか）で判定する。テストの置換ヘルパーは
  値を `bytes` のまま受け取り、この基準をそのまま実装する
- **終端と衝突しない理由**: 置換後の本文は常にちょうど 1 行で、`:` を含まない値か `:` 1 文字のどちらかになる。終端
  `KAJI:DEFAULT_BRANCH:EOF` は `:` を含むため、本文の行が終端と一致することは無い。したがって here-document は常に本来の
  終端行で閉じ、外側シェルでコマンドとして解釈される行（コマンド解決の試行）は値によらず生じない。有効な値はもともと `:` を含まないため、
  この写しは有効な値を変えない（Step 2 と同じ理由の延長）
- **終端と一致する不正値**（`KAJI:DEFAULT_BRANCH:EOF`）、**`:` を含む不正値**（`feat:x`）、**改行を含む値**（`main`+LF、`ma`+LF+`in`、
  `KAJI:DEFAULT_BRANCH:EOF`+LF+`echo (` のように終端行の後に行が続く値）、**NUL などの制御文字を含む値**（`ma`+NUL+`in`、`main`+NUL、
  `ma`+CR+`in`）: いずれも置換規則により `:` の 1 行になる。番兵と
  「末尾の改行 1 つだけを外す」処理は、`:` の行に here-document が足す改行だけを外す（値が `main` に変わることは無い）。値 `:` は
  検証を通らないため、経路別結果は通常の不正値と同じ（Step 5.6 はスキップ、手動 resolver は非 0・作成なし、harness resolver は
  検証せず `KAJI_TMP_DIR` を返す）
- 置換規則が守られていれば `cat` は失敗しないため、前版の `{ cat ...; } 2>/dev/null || :; printf .` による失敗の吸収は不要で、
  採らない（コマンド解決の試行と終了状態 127 を前提にした設計を除く。review-code 指摘 1）。規則に反して終端と同じ行が置かれた場合は
  吸収せずに失敗が表に出る（外側 `errexit` で停止する）側に倒す
- 設計時の確認（2026-11-29、dash / bash / `bash --posix`、外側 `set -e` + `-x`、PATH の先頭に `KAJI:DEFAULT_BRANCH:EOF` という名前の
  実行ファイル（呼ばれたら印のファイルを作り `injected` を出力）を置く）: `main` / `release'o` はそのまま受け取り検証を通過。
  `KAJI:DEFAULT_BRANCH:EOF`・`main`+LF・`KAJI:DEFAULT_BRANCH:EOF`+LF+`echo (`・`ma`+LF+`in`・`feat:x` は `:` を受け取り検証で不正、
  `bad..name`・未置換の `[default_branch]` はそのまま受け取り検証で不正。すべて `-n` が exit 0、実行は exit 0、印のファイルは作られず、
  `-x` のトレースに `KAJI:DEFAULT_BRANCH:EOF` は現れなかった。対照として前版（LF だけを写す規則 + `|| :` の包み）に終端一致の値を
  置くと、dash / bash とも置いたコマンドが実行され、値が `injected` になった
- 設計時の確認（NUL、2026-11-29）: 上の判定パイプラインは `main`+LF・`release'o`+LF で 0 件・1 行、`ma`+NUL+`in`+LF・`main`+NUL+LF・
  `ma`+CR+`in`+LF・`a:b`+LF・`ma`+DEL+LF で 1 件、`ma`+LF+`in`+LF で 2 行になり、NUL を含む値を検出した（GNU coreutils の `tr` / `wc`）。
  review-design 指摘 1 の独立確認では、規則を適用せずに NUL 含有値を受け取り部分へ渡すと、dash / bash / `bash --posix` とも NUL が落ちた値が
  `git check-ref-format` を通過している
- Step 2 / Step 4 は本 Issue では変えない（受け取りの字面は同じで、置換規則の `:` 追加は本 Issue の 2 ブロックの手順本文に書く）
- 検証（`git check-ref-format "refs/heads/$DEFAULT_BRANCH"`）は内側で行う。resolver は `KAJI_TMP_DIR` 分岐の **後**
  （手動経路だけ）、Step 5.6 は `CLOSE_VIA_HARNESS` によらず選択の前。未置換の `[default_branch]` は `[` を含むため検証で落ちる

### 2. main checkout の選択（POSIX sh の NUL 区切り読み）

両ブロックの内側に、**同一テキスト**の関数 `kaji_select_main` を置く（Step 2 と同じ選択条件を POSIX sh で表現する）。
関数は成功時に基点の物理パスを変数に設定して 0 を返し、失敗時は理由を変数に設定して非 0 を返す。呼び出し側だけが
ブロックごとに異なる（resolver: 理由を標準エラーへ出して `exit 1`、Step 5.6: `RESULT="スキップ（理由）"` で return）。

読み方（疑似コード）:

```sh
kaji_list_pass() { # $1 = パス中の LF の写し先（\001 または \002）
  { git worktree list --porcelain -z; printf 'kaji-list-exit %s\000' "$?"; } \
    | LC_ALL=C tr '\000\n' "\\n$1" \
    | { 1 レコード 1 行として読み、worktree ごとに path / branch 一致 / prunable を集計し、
        末尾の kaji-list-exit を受け取って、結果（list exit・件数・prunable・候補パス）を番兵付きで出力 }
}
A=$(kaji_list_pass '\001' && printf .)   # LF → 0x01
B=$(kaji_list_pass '\002' && printf .)   # LF → 0x02
# 両方の list exit が 0 で、A と B の結果が 1 バイトも違わない場合だけ候補を採用する
```

- **LF とリテラルの 0x01 を区別する（2 パス比較）**: `tr` は 1 バイトを 1 バイトに写すため、1 回の写しではパス中の LF と元から
  あるバイトを区別できない。そこで一覧を 2 回読み、LF の写し先だけを変える（1 回目 `\001`、2 回目 `\002`）。
  パスに LF が無ければ 2 回の結果はバイト単位で一致し、候補はそのまま元のパス（リテラルの `\001` / `\002` を含んでも元のバイト）
  になる。LF があればその位置が `\001` と `\002` で食い違うため一致しない → 「改行を含むパス」として選ばない
- 2 回の読み取りの間に worktree の登録が変わった場合も結果が食い違い、選ばない側（resolver 非 0 / Step 5.6 スキップ）に倒れる
- これにより Step 2 の `safe_path`（改行と `'` だけを拒否）と受け入れ条件が一致する。リテラルの `\001` を含む checkout は、
  Step 2 と同じく選ぶ
- 設計時の確認（2026-11-29、Git 2.43.0、`sh` = dash）: main checkout `<d>/a<改行>b` + linked worktree の一覧を上記
  パイプラインに通すと、`worktree <d>/a\001b` の 1 行と `HEAD ...` 以降の行に分かれた（`od -c` で確認）
- `tr` は `LC_ALL=C` で実行する（BSD `tr` が UTF-8 ロケールで不正なバイト列に失敗するのを避ける）
- git の終了状態は Step 2 と同じく同じストリームの末尾レコード `kaji-list-exit` で受け取る（パイプで消えないように）
- 選択条件（Step 2 の `# kaji-close-main-repo` と同じ）:
  1. `git worktree list` が exit 0
  2. `branch refs/heads/$DEFAULT_BRANCH` を持つ worktree がちょうど 1 件
  3. その登録が prunable でない
  4. 候補パスが絶対パスで、改行（2 パスの結果が一致しないこと）と `'` を含まない（それ以外のバイトは Step 2 と同じく許す）
  5. `cd -P` で解決した物理パスも 4 を満たし、候補と同じ dir を指す
  6. 候補の `git rev-parse --path-format=absolute --git-common-dir` が cwd のそれと同じ dir（同じリポジトリ）
  7. 候補の `--show-toplevel` が候補自身（worktree の最上位）
  8. 候補の `git symbolic-ref -q HEAD` が `refs/heads/$DEFAULT_BRANCH`
- 「同じ dir」の比較は、Step 2 の `-ef` の代わりに両者を `cd -P ... && pwd -P`（番兵付き）で物理パス化して文字列比較する
  （`test -ef` は POSIX 外のため）。`$(...)` の末尾改行落ちは Step 2 と同じく番兵 `.` で防ぐ

### 3. ブロックごとの後段

- **skill-tmp-resolve**: `KAJI_TMP_DIR` 分岐（従来どおり、先頭で return）→ `ISSUE_ID` 検証 → default branch 名検証 →
  `kaji_select_main` → `mkdir -p` / `.gitignore` / `mktemp -d`（従来どおり）。選択に失敗したら何も作らず非 0
- **Step 5.6**: `ISSUE_ID` / `CLOSE_VIA_HARNESS` 検証 → default branch 名検証 → `kaji_select_main` → 以降（`tmp` 各段の
  symlink / dir 検査、`KAJI_TMP_DIR` の KEEP 計算、削除）は従来どおり。`2>/dev/null` で一覧の失敗を
  「checkout が見つからない」に丸めていた挙動は「スキップ（git worktree list が失敗）」に変わる

### 4. 文書の整合

- skill-tmp-resolve.md: ブロック内コメント「issue-close Step 5.6 と同じ方式」を「issue-close Step 2 / Step 5.6 と同じ
  選択条件」に改め、前提（Git 2.36 以上、`tr`）と `[default_branch]` 行の置換規則（エスケープしない、1 行として置く、制御文字（NUL・LF を含む）または `:` を含む値は `:` に置き換える、判定は値がシェルに入る前のバイト列で行う）を手順本文に追記する
- issue-close Step 5.6: 基点の説明（`--porcelain -z`、Step 2 と同じ選択条件）、安全条件の列挙（default branch 名の不正、
  一覧取得の失敗、prunable、パスの改行・`'`、別リポジトリ・最上位でない・HEAD 不一致）、`[default_branch]` 置換規則を更新する。
  Step 2 本文の「Step 5.6 と同じ方法」は本修正で事実に戻る（文言は維持）

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| main checkout の読み方 | `--porcelain -z`、改行・`'` を含むパスは選ばない。SKILL 内と共有ファイルで 1 つにそろえる | 保守者の決定（2026-11-29、Issue 本文 § 重要判断）。#593 の重要判断「main checkout の求め方を SKILL 内で 1 つにそろえる」の延長 | Step 2 の選択条件 1〜8（prunable・同一リポジトリ・最上位・HEAD 照合を含む）を両ブロックに適用し、同一テキストの関数にする |
| POSIX sh での NUL 区切り読みの実現方法 | 本体は POSIX sh のまま、`LC_ALL=C tr` で NUL→改行に写して読む。パス中の LF の写し先を `\001` / `\002` に変えた 2 パスの結果を比べ、一致しなければ改行を含むパスとして選ばない（Step 2 と同じ受け入れ条件。リテラルの `\001` は選ぶ） | **AI の仮定**。根拠: 両ブロックが「本体は POSIX sh」と明記し、`tests/test_skill_tmp_paths.py` が `sh -c` で実行する既存契約。代替案（内側を `bash -s` にして Step 2 のコードをそのまま使う）は 7 skill が参照する共有手順の実行シェル契約を変えるため採らない。`od` で 16 進化して読む案は 1 回の読み取りで済むが、sh でのバイト復元が複雑になるため採らない。review-design 指摘 1 で 1 パス案（`\001` を拒否）が Step 2 と食い違うことを受けて変更。検査先: `/issue-verify-design`、large_local テスト（dash 上で LF パスの拒否とリテラル `\001` パスの選択） | `kaji-list-exit` 末尾レコードで git の終了状態を受け取る、`-ef` を物理パスの文字列比較に置き換える |
| default branch 名の受け取り方 | 引用符付き here-document で変換せずに受け取り `git check-ref-format "refs/heads/$DEFAULT_BRANCH"` で検証。resolver の検証は手動経路だけ、harness 経由は `KAJI_TMP_DIR` 契約を変えない | 保守者の追記 issuecomment-7241903937、Issue 本文 § 重要判断、#593 最終版 `dff431a` | 受け取りは外側シェル、検証は内側。Step 5.6 は `CLOSE_VIA_HARNESS` によらず検証。受け取りの字面は Step 2 と同じ `$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .` 形。制御文字（NUL・LF を含む）または `:` を含む値は、シェルに入る前のバイト列で判定して置換時に `:` に写し、here-document の本文を常に終端と一致しない 1 行にする（AI の詳細化。review-design 指摘 2、verify-design の残存指摘、review-code 指摘 1、review-design 指摘 1（NUL）を受けて。根拠: 有効な ref 名は制御文字も `:` も含まず、終端は `:` を含む。シェルは NUL を保持できない。検査先: `/issue-verify-design`、large_local テスト（PATH に置いた終端名のコマンドが呼ばれないこと）） |
| 基点を特定できない場合の扱い | resolver は非 0 で一時 dir を作らない（呼び出し元は停止）。Step 5.6 は削除せずスキップを記録、close は ABORT にしない | Issue 本文 § 重要判断、Step 5.6 の既存の安全条件、`skill-tmp-resolve.md` § 利用規則「失敗したら停止する」 | 新たな失敗理由（一覧失敗・prunable・パス文字・リポジトリ不一致等）を同じ規則に載せる |
| Git の最低版 | 両ブロックも Git 2.36 以上を前提にする | **AI の仮定**。根拠: Issue が `-z` 読みを要求し、`-z` は Git 2.36 で追加、Step 2 は既に同じ前提。古い Git では一覧失敗として fail-closed になり誤選択はしない。検査先: `/issue-review-design` | 前提を両ブロックの本文に明記する |

## テスト戦略

### 変更タイプ

- 実行時コード変更（skill 手順の shell ブロック。agent が実行する手順の振る舞いを変える）

### 実行時コード変更の場合

#### Small テスト

既存 `tests/test_issue_close_tmp_cleanup.py` / `tests/test_skill_tmp_paths.py` の静的検査に追加・更新する:

- 各ブロックで `[default_branch]` がちょうど 1 回、`KAJI:DEFAULT_BRANCH:EOF` 終端の here-document の値の行にあり、
  `DEFAULT_BRANCH='` 形の埋め込みが無いこと
- 各ブロックが `git worktree list --porcelain -z` を使い、非 `-z` の `git worktree list --porcelain |` を使わないこと
- 両ブロックの `kaji_select_main` 関数の本文が文字単位で一致すること（「1 つにそろえる」の退行防止）
- 受け取り部分が Step 2 と同じ `DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .` の形で、`2>/dev/null || :` による
  失敗の吸収を含まないこと（コマンド解決の失敗を前提にした形の退行防止）
- 両ブロックの手順本文に置換規則（エスケープしない、制御文字または `:` を含む値は `:` に置き換える、判定はシェルに入る前のバイト列で行う）が書かれていること
- 判定パイプライン（`tr -cd '\000-\011\013-\037\177:'` と `wc -l`）が両ブロックの手順本文に書かれていること
- BSD 互換の既存検査（`realpath` / `readlink` 不使用）を維持

#### Medium テスト

- 不要。対象は skill 手順の shell ブロックで、DB・内部サービス結合が無い。実プロセス（sh / git）を使う検証は本 repo の
  慣例どおり `large_local` に置く（既存の 2 ファイルが同じ配置）

#### Large テスト（`large_local`。実 `sh` / `bash` / `git`、fixture は `outside_project_tmp_path`）

再現テスト（修正前 Red）:

- **A / resolver**: 改行を含む main checkout + 同接頭辞の兄弟 dir `<base>/main`、cwd は feature worktree、`sh -c` 実行 →
  非 0、兄弟 dir の木構造が実行前と同じ（`tmp/kaji/.gitignore` も `manual-*` も無い）。修正前は exit 0 で兄弟に作成（OB A）
- **A / Step 5.6**: 同 fixture + `<base>/main/tmp/kaji/<id>/keep-me`、`[close_via_harness]`=`0` →
  `TMP_CLEANUP_RESULT=スキップ（…）`・exit 0、`keep-me` が残る。修正前は `削除済み`
- **B / 構文**: 両ブロックを `release'o` で置換し、resolver は `sh -n`、Step 5.6 は `bash -n` → exit 0（修正前 exit 2）

EB の確認:

- `release'o` を default branch とする fixture（main checkout がその branch）で、resolver の手動経路は
  `<その checkout>/tmp/kaji/<id>/manual-*` を返す
- 同 fixture の Step 5.6:
  - `CLOSE_VIA_HARNESS`=`0`・`KAJI_TMP_DIR` 未設定: その checkout の `tmp/kaji/<id>` を丸ごと削除し `削除済み`
  - `CLOSE_VIA_HARNESS`=`1`・`KAJI_TMP_DIR`=`<その checkout>/tmp/kaji/<id>/0002`（中に `keep.txt`）、隣に `0001/a.txt` と
    `<id>/note.txt`: `0002` とその内容は残り、`0001` と `note.txt` だけが消え、結果は
    `削除済み（実行中 attempt dir を保持: <0002 の物理パス>）`（既存の `test_protects_running_attempt_dir_in_numbered_layout` と同じ期待）
- 検証を通らない default branch 名（`bad..name`、未置換の `[default_branch]`、**終端と一致する `KAJI:DEFAULT_BRANCH:EOF`**、
  **末尾に LF を持つ `main`+LF**、**終端行の後に未完の構文を含む行が続く `KAJI:DEFAULT_BRANCH:EOF`+LF+`echo (`**、
  **途中に LF を含む `ma`+LF+`in`**、**`:` を含む `feat:x`**、**NUL を含む `ma`+NUL+`in` と `main`+NUL**、**CR を含む `ma`+CR+`in`**）で、
  外側を `set -e` 付きで実行しても次の経路別結果になる。テストのプレースホルダー置換は置換規則（制御文字または `:` を含む値は `:` に写す）を
  `bytes` のまま実装したヘルパーで行い、置換後のスクリプトが dash / bash / `bash --posix` の `-n` で exit 0 になることも確認する。
  NUL を含む 2 件は、隔離した `.kaji/config.toml`（`default_branch = "ma\u0000in"` など）から `kaji config default-branch` を subprocess で
  実行して得た `bytes` を使う（設定から取得した値で確認する）。**CLI は値の後に LF を 1 つ付けて出力する**（`kaji_harness/commands/config.py`
  の `f"{...default_branch}\n"`）ため、テストは stdout が LF で終わることを確かめてから、**末尾の LF をちょうど 1 バイトだけ除いた残りの
  bytes** をヘルパーに渡す（`rstrip` で複数の LF を除かない）。生の stdout を渡すと、CLI が付けた LF だけで値が `:` になり、NUL の判定が
  欠けていても期待結果を満たしてしまうため。同じ CLI 取得経路について次も固定する:
  - 有効値 `main` / `release'o` を設定した場合、1 バイト除いた値はそのまま（`:` にならず）埋め込まれ、`git check-ref-format` を通る
    （この経路で有効値が誤って拒否されないこと）
  - 設定値自体が末尾に LF を持つ `main\n` は stdout が `main\n\n` になり、1 バイト除いた `main\n` が LF の判定で `:` になる
  - NUL を含む 2 件は、1 バイト除いた値（`ma\x00in` / `main\x00`）が LF も `:` も他の制御文字も含まず、NUL の判定だけで `:` になる。
    実装時に、ヘルパーの判定対象から NUL（`\x00`）を外した版でこの 2 件のテストが FAIL することを一度確かめ、Red の証跡として実装報告に
    記録する（NUL 検出を欠く退行をこのテストが識別できることの確認）
  - 設計時の確認（2026-11-29、隔離した設定の CLI 出力）: `main` → `b'main\n'`、`release'o` → `b"release'o\n"`、`ma\u0000in` →
    `b'ma\x00in\n'`、`main\u0000` → `b'main\x00\n'`、`main\n` → `b'main\n\n'`。1 バイト除いて判定すると有効値 2 件はそのまま、他の 3 件は
    `:`。NUL を判定対象から外すと NUL の 2 件だけがそのまま残り（生 stdout のままなら 5 件とも `:`）、上のテストが識別できることを確かめた

  上の不正値すべてについて、次の経路別結果になる:
  - resolver の手動経路: 非 0・木構造が実行前と同じ（何も作らない）
  - resolver の harness 経由: 有効な `KAJI_TMP_DIR` の物理パスを返し exit 0（検証しない）
  - Step 5.6: `CLOSE_VIA_HARNESS`=`0` / `1` の両方で `スキップ（…）`・exit 0・何も削除しない
  - **外側シェルでコマンド解決が発生しない**: 上の全ケースを、PATH の先頭に `KAJI:DEFAULT_BRANCH:EOF` という名前の実行ファイル
    （呼ばれたら印のファイルを作り、ブランチ名として有効な文字列を標準出力に出す）を置いて実行し、印のファイルが作られないこと。
    あわせて Step 5.6 / 手動 resolver では、その出力が基点の選択に使われていない（スキップ / 非 0・作成なしのまま）ことを確認する。
    前版の受け取り方（LF だけを写す + `|| :` の包み）ではこのテストが FAIL する（設計時に確認済み）
  - **NUL を落とした値で選ばない**: NUL を含む値の fixture は、NUL を除くと有効な ref 名（`main`）になり、その branch の checkout が実在する
    構成にする（規則が無ければ基点に選ばれてしまう構成）。Step 5.6 は `CLOSE_VIA_HARNESS`=`0` / `1` とも `スキップ（…）` で `main` の
    checkout の `tmp/kaji/<id>` が残ること、手動 resolver は非 0 で `main` の checkout に何も作らないこと、harness resolver は有効な
    `KAJI_TMP_DIR` の物理パスを返すことを確認する
- resolver の harness 経由: 有効な `KAJI_TMP_DIR` を設定し `release'o` で、その物理パスを返す
- パスにリテラルの `0x01` を含む main checkout（改行は含まない）: Step 2 と同じく両ブロックとも基点に選ぶ
  （resolver はその下に `manual-*` を作る、Step 5.6 はその `tmp/kaji/<id>` を削除する）。同じ fixture を Step 2 のブロックにも
  通し、3 ブロックの選択結果が一致することを確認する
- 改行を含むパスは、パス中に `0x01` / `0x02` が同居していても選ばない（2 パス比較の確認）
- main checkout のパスが `'` を含む場合、両ブロックとも基点に選ばない（resolver 非 0 / Step 5.6 スキップ）
- main checkout の登録が prunable（dir を消した）場合、両ブロックとも基点に選ばない
- 既存の large テスト（空白を含むパス、bare 構成、複数 checkout、repo 外など）がすべて通ること

#### 修正前 Red の証跡

- 上記「再現テスト」3 件を実装前に追加して FAIL を確認する。加えて Issue 本文 § OB の実測（fix-ready、main `62a7d5b`）が
  同じ OB の実ログとして存在する

### 長時間 acceptance の配置

- 該当なし。検証はすべてローカルの pytest（`large_local`、各テスト数秒以内の git fixture）と `make check` で、nested
  workflow・外部 agent・fresh 環境の反復を含まない

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| `.claude/skills/issue-close/SKILL.md` Step 5.6 | あり | ブロックと本文（基点の説明・安全条件・置換規則）を更新 |
| `.claude/skills/_shared/skill-tmp-resolve.md` | あり | ブロックと手順本文（前提・置換規則）を更新。起動経路表と利用規則は変えない |
| docs/adr/ | なし | 新しい技術選定なし（#593 の方式の適用） |
| docs/ARCHITECTURE.md | なし | `tmp/kaji/<issue_id>/` の layout は不変 |
| docs/dev/skill-authoring.md | なし | § `KAJI_TMP_DIR` の契約を変えない |
| docs/reference/ | なし | API・規約の変更なし |
| docs/cli-guides/ | なし | CLI 仕様の変更なし |
| AGENTS.md / CLAUDE.md | なし | 規約の変更なし |
| managed starter | 本 Issue ではなし | Release 後の `/update-starter` で追随する |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #602 本文 | https://github.com/apokamo/kaji/issues/602 | OB（再現手順 A / B の実測）、EB、完了条件、重要判断（読み方・受け取り方・失敗時の扱い） |
| 保守者の追記 | https://github.com/apokamo/kaji/issues/602#issuecomment-7241903937 | `'` を含む default branch 名の件が Step 5.6 と skill-tmp-resolve に残ること、#593 と同じ方法を適用できること |
| #593 の最終確認 | https://github.com/apokamo/kaji/issues/593#issuecomment-7242489733 | Step 2 / Step 4 が `release'o` を扱えることを確認済み |
| #593 の設計レビュー指摘 2 | https://github.com/apokamo/kaji/issues/593#issuecomment-7241184133 | 行単位の読み方で改行を含む main checkout が兄弟 dir に切り詰められ exit 0 になる実測 |
| issue-close Step 2 / Step 4 | `.claude/skills/issue-close/SKILL.md`（`# kaji-close-main-repo`、Step 4 のブロック） | 揃える先の読み方（`-z`、`kaji-list-exit`、prunable、`safe_path`、同一リポジトリ・最上位・HEAD 照合）と受け取り方（`KAJI:DEFAULT_BRANCH:EOF`、番兵、`check-ref-format`） |
| issue-close Step 5.6 | `.claude/skills/issue-close/SKILL.md`（`# kaji-issue-tmp-cleanup`） | 現行の行単位読み・`'[default_branch]'` 埋め込み・安全条件・「ABORT にしない」規則 |
| skill-tmp-resolve | `.claude/skills/_shared/skill-tmp-resolve.md` | 起動経路表、POSIX sh 本体の制約、§ 利用規則「失敗したら停止する」 |
| `KAJI_TMP_DIR` 契約 | `docs/dev/skill-authoring.md` § `KAJI_TMP_DIR` | harness 経由は runner が作る attempt dir、手動は main checkout の `tmp/kaji/<issue_id>/manual-XXXXXX/` |
| git-worktree(1) | https://git-scm.com/docs/git-worktree#_porcelain_format | porcelain 形式は既定で改行区切り、`-z` で NUL 区切りになり、パス中の改行を区別できる。prunable 等の属性行 |
| git-check-ref-format(1) | https://git-scm.com/docs/git-check-ref-format | ref 名に制御文字（NUL・LF を含む 0x00–0x1F と 0x7F）・`:` `[` `..` 等は使えない（規則 4 ほか。制御文字または `:` を含む値を `:` に写しても有効・不正の判定が変わらない根拠、終端 `KAJI:DEFAULT_BRANCH:EOF` が置換後の本文と衝突しない根拠、未置換値が検証で落ちる根拠） |
| Git 2.36 リリースノート | https://raw.githubusercontent.com/git/git/v2.36.0/Documentation/RelNotes/2.36.0.txt | `git worktree list` が `-z` を受け付けるようになった版 |
| POSIX Shell Command Language / tr | https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html , https://pubs.opengroup.org/onlinepubs/9699919799/utilities/tr.html | here-document（引用符付きの終端は行全体の一致で判定）・パラメータ展開・代入前置の環境変数・`||` の左辺では `errexit` が働かないことが POSIX sh の規定であること、`tr` の 8 進エスケープ（`\000` 等）と 1 バイト対 1 バイトの写し |
| 既存テスト | `tests/test_issue_close_tmp_cleanup.py`（`bash -c`）、`tests/test_skill_tmp_paths.py`（`sh -c`）、`tests/test_issue_close_main_repo.py` | 追加する回帰テストの配置先と実行シェル、here-document 置換の既存ヘルパー |

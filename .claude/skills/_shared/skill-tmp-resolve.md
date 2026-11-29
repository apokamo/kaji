# skill 用一時ディレクトリの解決（共通手順）

skill の手順で一時ファイル（Issue 本文の編集用ファイル、follow-up 本文、計測結果など）を使うときの置き場を
解決する。ホスト共有の `/tmp` 直下の固定名は、同時に流れる別 Issue の workflow と衝突するため使わない（Issue #548）。

| 起動経路 | 解決先 |
|----------|--------|
| harness 経由（`KAJI_TMP_DIR` が設定済み） | runner が attempt ごとに作る `KAJI_TMP_DIR` の物理パス |
| 手動起動（`KAJI_TMP_DIR` 未設定） | default branch の checkout の `tmp/kaji/[issue_id]/manual-XXXXXX/`（`mktemp -d` で毎回新規作成） |

正本: [`docs/dev/skill-authoring.md`](../../../docs/dev/skill-authoring.md) § `KAJI_TMP_DIR`

## 手順

一時ファイルを使う最初の手順の直前に、ブロック冒頭のプレースホルダーを実値に置き換えて **1 回だけ** 実行する。
cwd は repo 内の既存 dir（worktree または main checkout）にする。本体は POSIX sh で実行する
（GNU / BSD 両対応。`realpath` / `readlink -f` / `mktemp --tmpdir` を使わない）。

- `[issue_id]` はシングルクォートの中に置き換える。`[default_branch]` は、引用符で囲まれた here-document の中の
  行に実値を 1 行としてそのまま置く（`'` などを **エスケープしない**）。値が ASCII 制御文字（0x00–0x1F・0x7F。
  NUL・LF・CR を含む）または `:` を 1 つでも含む場合（末尾の LF だけの場合も含む）は、値全体の代わりに `:` 1 文字を置く。
  有効な ref 名は制御文字も `:` も含めず（git-check-ref-format(1)）、`:` は `git check-ref-format` を通らないため、
  この値は手動経路では不正な名前として扱われる。here-document の終端 `KAJI:DEFAULT_BRANCH:EOF` は `:` を含むため、
  置き換えた後の値の行（`:` を含まない値か `:` 1 文字）と一致しない
- この判定は、値がシェルに入る前のバイト列に対して行う（シェルは NUL を保持できず、NUL を落とした残りが有効な名前に
  なりうるため。例: `ma`+NUL+`in` → `main`）。手動で `kaji config default-branch` から値を得る場合は、出力をパイプのまま
  次で調べ、どちらかが成り立てば `:` を置く（`$(...)` で受けてから調べると NUL が既に失われているため不可）。
  harness が渡す値など他の取得元の値も、同じ基準（バイト列に制御文字または `:` があるか）で判定する
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` が 0 でない（LF 以外の制御文字または `:`）
  - `kaji config default-branch | wc -l` が 1 でない（CLI が足す末尾の LF 以外に LF がある）
- 手動経路は、issue-close Step 2 / Step 5.6 と同じ選択条件で default branch の checkout を選ぶ:
  `git check-ref-format "refs/heads/<名前>"` を通る名前で、`git worktree list --porcelain -z` のうち
  `branch refs/heads/<名前>` を持つ checkout がちょうど 1 件、登録が prunable でない、パス（解決の前後）が絶対パスで
  改行・`'` を含まない、cwd と同じリポジトリの worktree の最上位で、その branch を checkout している。
  満たさない場合は一時 dir を作らずに非 0 で終了する。前提: Git 2.36 以上（`git worktree list -z`）と `tr`
- harness 経由（`KAJI_TMP_DIR` 設定済み）は、main checkout の選択と default branch 名の検証をしない

```sh
# kaji-skill-tmp-resolve
NL='
'
# 次の here-document の値の行に default branch 名を 1 行としてそのまま置く（エスケープしない。値が制御文字（NUL・LF・CR を含む）
# または : を含む場合は値全体の代わりに : を置く。判定は値がシェルに入る前のバイト列で行う）。
# here-document の終端 KAJI:DEFAULT_BRANCH:EOF は : を含むため、置き換えた後の値の行と一致しない
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
DEFAULT_BRANCH=$DEFAULT_BRANCH ISSUE_ID='[issue_id]' sh -s <<'KAJI_SKILL_TMP_EOF'
set -eu
# >>> kaji-select-main（issue-close Step 5.6 と _shared/skill-tmp-resolve.md で同一テキスト）
# default branch の checkout をちょうど 1 件選ぶ。選択条件は issue-close Step 2 と同じ。
# 成功時は KAJI_MAIN に物理パスを入れて 0、失敗時は KAJI_REASON に理由を入れて 1 を返す
km_nl='
'
kaji_list_pass() { # KM_LF = パス中の LF の写し先（'\001' または '\002'）
  # NUL 区切りの一覧を 1 レコード 1 行に写す。git の終了状態は末尾レコード kaji-list-exit で受け取る
  { git worktree list --porcelain -z 2>/dev/null; printf 'kaji-list-exit %s\000' "$?"; } \
    | LC_ALL=C tr '\000\n' "\\n$KM_LF" \
    | {
      kl_exit=''; kl_count=0; kl_pruned=0; kl_cand=''; kl_wt=''; kl_seen=0; kl_main=0; kl_prune=0
      while IFS= read -r kl_rec || [ -n "$kl_rec" ]; do
        case $kl_rec in
          'worktree '* | 'kaji-list-exit '*)
            # 直前の worktree を集計する（prunable は branch より後に来る）
            if [ "$kl_main" = 1 ]; then
              kl_count=$((kl_count + 1)); kl_cand=$kl_wt
              if [ "$kl_prune" = 1 ]; then kl_pruned=1; fi
            fi
            kl_main=0; kl_prune=0
            case $kl_rec in
              'worktree '*) kl_seen=1; kl_wt=${kl_rec#worktree } ;;
              *) kl_exit=${kl_rec#kaji-list-exit } ;;
            esac ;;
          "branch refs/heads/$DEFAULT_BRANCH") if [ "$kl_seen" = 1 ]; then kl_main=1; fi ;;
          prunable | 'prunable '*) kl_prune=1 ;;
        esac
      done
      printf '%s\n%s\n%s\n%s.' "$kl_exit" "$kl_count" "$kl_pruned" "$kl_cand"
    }
}
kaji_phys() { # km_in の物理パスを KAJI_PHYS に得る（$(...) の末尾改行落ちを番兵で防ぐ）
  KAJI_PHYS=$(CDPATH= cd -P -- "$km_in" 2>/dev/null && pwd -P && printf .) || return 1
  KAJI_PHYS=${KAJI_PHYS%.}; KAJI_PHYS=${KAJI_PHYS%"$km_nl"}
}
kaji_git_dir() { # git -C "$km_in" rev-parse --path-format=absolute "$km_opt" の物理パスを KAJI_PHYS に得る
  km_gp=$(git -C "$km_in" rev-parse --path-format=absolute "$km_opt" 2>/dev/null && printf .) || return 1
  km_gp=${km_gp%.}; km_gp=${km_gp%"$km_nl"}
  km_in=$km_gp; kaji_phys
}
kaji_select_main() {
  KAJI_MAIN=''; KAJI_REASON=''
  if ! git check-ref-format "refs/heads/$DEFAULT_BRANCH" >/dev/null 2>&1; then
    KAJI_REASON="default branch 名が不正: $DEFAULT_BRANCH"; return 1
  fi
  # 一覧を 2 回読み、パス中の LF の写し先だけを変える（1 回目 \001、2 回目 \002）。元からあるバイトは
  # 両方で同じになるため、結果が 1 バイトでも違えば候補のパスは改行を含む（または一覧が途中で変わった）
  km_a=$(KM_LF='\001'; kaji_list_pass) || km_a=''
  km_b=$(KM_LF='\002'; kaji_list_pass) || km_b=''
  case $km_a in
    *.) ;;
    *) KAJI_REASON='git worktree list の結果を読めない'; return 1 ;;
  esac
  km_r=${km_a%.}
  km_exit=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_count=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_pruned=${km_r%%"$km_nl"*}; km_cand=${km_r#*"$km_nl"}
  if [ "$km_exit" != 0 ]; then
    KAJI_REASON="git worktree list が失敗（exit ${km_exit:-不明}）"; return 1
  fi
  case $km_count in
    1) ;;
    0) KAJI_REASON="$DEFAULT_BRANCH の checkout が見つからない"; return 1 ;;
    *) KAJI_REASON="$DEFAULT_BRANCH の checkout が複数ある"; return 1 ;;
  esac
  if [ "$km_pruned" != 0 ]; then
    KAJI_REASON='main checkout の登録が prunable（実体がない）'; return 1
  fi
  if [ "$km_a" != "$km_b" ]; then
    KAJI_REASON='main checkout のパスが改行を含む（または一覧が読み取り中に変わった）'; return 1
  fi
  case $km_cand in
    *"'"* | *"$km_nl"*) KAJI_REASON="main checkout のパスが ' を含む"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='main checkout のパスが絶対パスでない'; return 1 ;;
  esac
  # cd -P は候補そのものを解決するため、解決後のパスは候補と同じ dir を指す
  km_in=$km_cand; kaji_phys || { KAJI_REASON='main checkout を解決できない'; return 1; }
  km_main=$KAJI_PHYS
  case $km_main in
    *"'"* | *"$km_nl"*) KAJI_REASON="解決した main checkout のパスが改行または ' を含む"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='解決した main checkout のパスが絶対パスでない'; return 1 ;;
  esac
  # 選択先が作業 dir と同じリポジトリの、default branch を checkout した worktree の最上位であること
  km_in=.; km_opt=--git-common-dir; kaji_git_dir || { KAJI_REASON='作業 dir のリポジトリを特定できない'; return 1; }
  km_start=$KAJI_PHYS
  km_in=$km_main; km_opt=--git-common-dir
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_start" ]; then
    KAJI_REASON='main checkout が作業 dir と別のリポジトリ'; return 1
  fi
  km_in=$km_main; km_opt=--show-toplevel
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_main" ]; then
    KAJI_REASON='main checkout が worktree の最上位でない'; return 1
  fi
  if [ "$(git -C "$km_main" symbolic-ref -q HEAD 2>/dev/null)" != "refs/heads/$DEFAULT_BRANCH" ]; then
    KAJI_REASON='main checkout が default branch を checkout していない'; return 1
  fi
  KAJI_MAIN=$km_main
}
# <<< kaji-select-main
if [ -n "${KAJI_TMP_DIR:-}" ]; then
  # `cd ... && pwd` 単独の形は AND リストの左辺の失敗を set -e が拾わないため、明示的に exit 1 する
  RESOLVED=$(CDPATH= cd -P -- "$KAJI_TMP_DIR" && pwd -P) || {
    echo "skill-tmp-resolve: KAJI_TMP_DIR を解決できない: $KAJI_TMP_DIR" >&2; exit 1
  }
  [ -n "$RESOLVED" ] || { echo "skill-tmp-resolve: KAJI_TMP_DIR の解決結果が空" >&2; exit 1; }
  printf '%s\n' "$RESOLVED"
  exit 0   # 手動経路へは fallback しない（main checkout の選択と default branch 名の検証もしない）
fi
case $ISSUE_ID in
  '' | *[!0123456789]*) echo "skill-tmp-resolve: issue_id が数字でない: $ISSUE_ID" >&2; exit 1 ;;
esac
# default branch 名を検証し、その checkout をちょうど 1 件特定する（issue-close Step 2 / Step 5.6 と同じ選択条件。bare 構成対応）
kaji_select_main || { echo "skill-tmp-resolve: $KAJI_REASON" >&2; exit 1; }
MAIN=$KAJI_MAIN
mkdir -p "$MAIN/tmp/kaji/$ISSUE_ID"
[ -e "$MAIN/tmp/kaji/.gitignore" ] || printf '*\n' > "$MAIN/tmp/kaji/.gitignore"
mktemp -d "$MAIN/tmp/kaji/$ISSUE_ID/manual-XXXXXX"
KAJI_SKILL_TMP_EOF
```

標準出力の 1 行（絶対パス）を `[skill_tmp_dir]` として記録し、以降のコマンドでは
`"[skill_tmp_dir]/<ファイル名>"` の形で、パス全体を二重引用符で囲んで実値を埋め込む。

## 利用規則

- **1 回だけ解決して使い回す**: Claude Code の Bash は呼び出しごとにシェル状態が消える。手動起動の経路は
  実行のたびに新しい dir を作るため、ブロックを再実行したり `$KAJI_TMP_DIR` を各コマンドで直接参照したりしない
- **パス全体を引用する**: 解決したパスは checkout の絶対パスを含むため、空白を含みうる。コマンドの引数・
  リダイレクト先では `"[skill_tmp_dir]/issue-body.md"` のように二重引用符で囲み、1 つの語として渡す。
  引用しないと shell が空白で分割し、意図しないファイルを作成・切り詰める。解決したパスが `"` `$` `` ` `` `\`
  を含む場合は二重引用符の中でも展開されるため、後続コマンドに進まず停止する
- **失敗したら停止する**: 終了コードが非 0、または標準出力が空のときは、一時ファイルを使う後続コマンド
  （Issue 本文の取得・編集、follow-up の作成など）に進まず、その skill の失敗時規則で停止する。
  `/tmp` などの共有の場所へ fallback しない（衝突が再発する）
- **自分で削除しなくてよい**: どちらの経路の dir も `<main checkout>/tmp/kaji/[issue_id]/` 配下にあり、
  `/issue-close` の Step 5.6 が Issue close 後に回収する。`tmp/kaji/` は `.gitignore`（内容 `*`）で git から隠れる
- 手動起動の `manual-XXXXXX` は runner の採番規則 `^[0-9]{4,6}$` に一致しないため、runner の通し番号と干渉しない
- skill の手順に、Issue 番号を含まない絶対パスの `/tmp` 配下のファイルを書かない。
  `tests/test_skill_tmp_paths.py` が `.claude/skills/` 全体を検査する

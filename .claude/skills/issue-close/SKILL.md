---
description: イシュー完了時に使用。PRマージ・worktree削除・ブランチ安全削除・Issue の一時作業ディレクトリ削除を一括実行
name: issue-close
---

# Issue Close

イシュー対応完了後のクリーンアップを実行します。
PR マージ、worktree 削除、ブランチ削除、Issue クローズ、Issue の一時作業ディレクトリ削除を一括実行します。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| PRが承認済みでマージ可能（承認の正本は下表） | ✅ 使用 |
| PRレビュー待ち | ❌ 待機 |
| 作業途中 | ❌ 不要 |

承認の正本は起動経路で決まる。

| 起動経路 | 承認の正本 | close 側の確認 |
|---------|-----------|---------------|
| ハーネス経由・review-poll が PASS | review-poll の PASS と構造化証跡 `review-poll-evidence.json` | Step 2.5 で照合する（`MODE=verify`） |
| ハーネス経由・review-poll が PASS 以外 / attempt なし | workflow の遷移（`review` / `pr-verify` の PASS）。attempt なしでは close から再開した人間の判断 | 再判定しない（Step 2.5.1 の `MODE=skip`） |
| 手動起動（`[verdict_path]` なし） | 起動した人間 | 再判定しない |

self-PR では GitHub が自分の PR への承認レビューを受け付けないため、`reviewDecision` が空・`reviews` が 0 件に
なるのは正常であり、未承認を意味しない。

**ワークフロー内の位置**: implement → review-code → i-dev-final-check → i-pr → **close**

## 入力

### ハーネス経由（コンテキスト変数）

**常に注入される変数:**

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照（GitHub では `#<issue_id>`） |
| `step_id` | str | 現在のステップ ID |

**provider 解決時に追加で注入される変数:**

| 変数 | 型 | 説明 |
|------|-----|------|
| `provider_type` | str | `github`（現行唯一の provider） |
| `default_branch` | str | ベースブランチ名（`main` 等）。branch 削除判定と `git pull` の引数に使用 |
| `branch_name` | str | フィーチャーブランチ名（`feat/<id>` 等） |
| `worktree_dir` | str | worktree 絶対パス |
| `verdict_path` | str | harness 経由でのみ注入される、この step の `verdict.yaml` 絶対パス。Step 2.5（review-poll 承認証跡の照合）の適用判定に使う |

### 手動実行（スラッシュコマンド）

```
$ARGUMENTS = <issue_id>
```

### 解決ルール

コンテキスト変数 `issue_id` が存在すればそちらを使用。
なければ `$ARGUMENTS` の第1引数を `issue_id` として使用。

`issue_ref` はハーネス経由ではプロンプトに自動注入される（`prompt.py` 側で provider 別に整形）。手動実行時は `issue_id` から `#<issue_id>` を導出する。

## 前提条件

- `/i-pr` でPRが作成済みであること
- Merge commit方式を使用（ブランチ履歴を保持）

## 実行手順

Step 1〜6 を順に実行する（`kaji pr merge` / worktree 削除 / branch 削除 /
`git pull` / `kaji issue close` / `tmp/kaji/[issue_id]/` 削除 / 報告）。

## 共通: ワークフロー完了後の確認項目の移管

親 Issue を close する直前に、provider に関係なく本手順を実行する。
本手順は Step 4 の worktree 削除より後（Step 5.4）に実行するため、各 bash ブロックは先頭の
`MAIN_REPO='[main_repo]'`（Step 2 で記録した値に置き換える）で main checkout に `cd` してから実行する。
正本は
[`docs/dev/workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md)
§ follow-up Issue への移管、確認できる時期の書式の正本は同ファイル § 確認できる時期の書き方、
本文 template は [`templates/follow-up-issue.md`](templates/follow-up-issue.md) とする。

### 1. 未完了項目の抽出

親本文の `## 完了条件` 内にある末尾サブセクション
`### ワークフロー完了後の確認項目` だけを対象にし、次の `## ` 見出しまたは本文末尾までから
`- [ ]` の項目を抽出する。

同サブセクション内の小見出し `#### 確認できる時期` から次の見出し（または本文末尾）までの行は
確認項目の抽出対象から除く。同ブロックの `- ` で始まる行を `TIMING_LINES` として取り出し、
§ 3 の `[check_timing]` に使う。

| 状態 | 処理 |
|------|------|
| セクションなし | follow-up なしで close 手順を続行 |
| `- なし`、または未チェック項目 0 件 | follow-up なしで close 手順を続行 |
| 未チェック項目 1 件以上 | 以降の検索・作成・マーカー追記を実行 |
| 見出し重複（`#### 確認できる時期` の重複を含む）、チェックリストとして解釈不能 | 項目喪失を避けるため `ABORT` |

`i-dev-final-check` / `i-doc-final-check` が同サブセクションを更新対象外としているため、
ここに残る `[ ]` は未完了のまま follow-up へ移す。`[x]` は移さない。

未チェック項目が 1 件以上ある場合は、§ 2 の検索より前に
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) で一時ファイルの置き場
`[skill_tmp_dir]` を 1 回だけ解決し（同ファイルのブロックの前に
`MAIN_REPO='[main_repo]'; cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO" >&2; exit 1; }` の 1 行を置き、
改行して同ファイルのブロックを続けた全体を 1 回の Bash 呼び出しで実行する。Step 5.4 参照）、§ 2〜§ 4 の一時ファイルはすべてその配下に置く。
解決に失敗した場合（終了コードが非 0、または出力が空）は `ABORT` とし、親 Issue の close を実行しない。

### 2. 親マーカーと既存 Issue の確認

follow-up のタイトルは次の完全一致形式に固定する。

```text
[follow-up] [parent_title] ([issue_ref])
```

まず親本文に次のマーカーがあるか確認する。

```text
<!-- kaji-follow-up-issue: [follow_up_issue_id] -->
```

マーカーは**行全体がマーカーだけの行**に限る（親本文の `<!-- kaji-follow-up-issue: <数字> -->`、
follow-up 本文の `<!-- kaji-follow-up-parent: [issue_ref] -->` のどちらも同じ）。行の一部に同じ文字列を含む行
（表・インラインコード・説明文。ID が数字の例も含む）、ID が数字でない行、行中に CR を含む行はマーカーとして数えない。
比較の前に各行の行末の CR を 1 つだけ除く（CRLF の本文を受理する）。正本:
[`workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md) § follow-up Issue への移管。

親本文のマーカーは次のブロックで検出する。出力が `follow_up_issue_id=<ID>` ならマーカーが 1 件、
`follow_up_marker=none` ならマーカーなし、`ABORT` ならマーカーが複数または本文の取得失敗である。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body fetch failed; parent Issue remains open"
  exit 1
}
# 行末の CR だけを除く（行中の CR は残し、その行はマーカーにしない）
CR=$(printf '\r')
MARKER_IDS=$(printf '%s\n' "$PARENT_BODY" | sed "s/${CR}\$//" \
  | sed -n -E 's/^<!-- kaji-follow-up-issue: ([0-9]+) -->$/\1/p')
MARKER_ID_COUNT=$(printf '%s' "$MARKER_IDS" | grep -c . || true)
case $MARKER_ID_COUNT in
  0) echo "follow_up_marker=none" ;;
  1) echo "follow_up_issue_id=$MARKER_IDS" ;;
  *)
    echo "ABORT: multiple follow-up markers in parent body (markers=$MARKER_ID_COUNT); parent Issue remains open"
    exit 1
    ;;
esac
```

follow-up の Issue ID は Bash 呼び出しをまたいで使う。Bash tool は呼び出しごとに別の shell
プロセスで実行するため、前の呼び出しで設定したシェル変数（`FOLLOW_UP_ID` 等）は次の呼び出しに残らない。
ID を得たら文脈変数 `follow_up_issue_id` に記録し、後続ブロック冒頭の `[follow_up_issue_id]` を
その実値に置き換えて実行する。各ブロックは ID が空・非数値（placeholder 未置換を含む）なら
副作用の前に `ABORT` する。

- マーカーが 1 件ある場合: 値を文脈変数 `follow_up_issue_id` に記録して `kaji issue view` で確認し、
  次の 3 点をすべて満たすときだけ再利用する
  1. `state` が `open` である
  2. title が完全一致形式である
  3. 本文に `<!-- kaji-follow-up-parent: [issue_ref] -->` だけの行が 1 件ある（下の 2 つ目のブロックで確認し、
     満たさなければ `ABORT`）
- マーカーが複数、参照先が存在しない場合: `ABORT`
- マーカーの参照先が close 済みの場合: `ABORT`。未チェック項目が親に残っているのに
  追跡先が閉じている状態であり、close 済み follow-up を再利用すると追跡が失われる。
  同名タイトルの open Issue 検索へフォールバックしてもマーカーとの不整合が残るため、
  自動復旧はしない。人間が (a) 完了済みの項目を親本文で `[x]` に更新する、
  (b) follow-up Issue を reopen する、(c) 親のマーカー行を削除して再作成させる、
  のいずれかを選んだうえで再実行する
- マーカーがない場合: open Issue を完全一致タイトルで検索する

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_STATE=$(kaji issue view "$FOLLOW_UP_ID" --json state -q '.state')
# 大文字小文字の揺れに依存しないよう小文字化して比較する
case "$(printf '%s' "$FOLLOW_UP_STATE" | tr '[:upper:]' '[:lower:]')" in
  open) : ;;
  *)
    echo "ABORT: marked follow-up Issue $FOLLOW_UP_ID is not open (state=$FOLLOW_UP_STATE)"
    exit 1
    ;;
esac
```

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_BODY=$(kaji issue view "$FOLLOW_UP_ID" --json body -q '.body') || {
  echo "ABORT: follow-up Issue body fetch failed: $FOLLOW_UP_ID"
  exit 1
}
PARENT_REF_MARKER='<!-- kaji-follow-up-parent: [issue_ref] -->'
# 行末の CR だけを除き、行全体がマーカーの行だけを数える
CR=$(printf '\r')
PARENT_REF_COUNT=$(printf '%s\n' "$FOLLOW_UP_BODY" | sed "s/${CR}\$//" \
  | grep -cxF "$PARENT_REF_MARKER" || true)
if [ "$PARENT_REF_COUNT" != 1 ]; then
  echo "ABORT: follow-up Issue $FOLLOW_UP_ID does not have exactly one parent marker line (count=$PARENT_REF_COUNT)"
  exit 1
fi
```

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_TITLE=$(kaji issue view [issue_id] --json title -q '.title')
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
kaji issue list --state open --limit 1000 --json number,title > "[skill_tmp_dir]/kaji-open-issues.json"
jq -r --arg title "$FOLLOW_UP_TITLE" \
  '.[] | select(.title == $title) | .number' \
  "[skill_tmp_dir]/kaji-open-issues.json" > "[skill_tmp_dir]/kaji-follow-up-candidates.txt"
```

| 完全一致件数 | 処理 |
|-------------|------|
| 0 | 新規作成 |
| 1 | 候補の `.number` を文脈変数 `follow_up_issue_id` に記録し、既存 open Issue を再利用 |
| 2 以上 | 対象を一意に決められないため `ABORT` |

作成後にマーカー追記だけが失敗した場合も、再実行時は完全一致検索で作成済み Issue を
再利用する。これにより重複起票を防ぐ。

### 3. follow-up Issue の作成

完全一致候補がない場合だけ、`templates/follow-up-issue.md` を読み、以下を実値へ置換して
`[skill_tmp_dir]/kaji-follow-up-body.md` を作る。テンプレートはファイル全体がそのまま follow-up 本文であり
（1 行目は `<!-- kaji-follow-up-parent: [parent_issue_ref] -->`）、placeholder 以外の置換・追記・削除をしない。
見出しや説明文、コードフェンスを本文に加えない。

- `[parent_issue_ref]` / `[parent_issue_title]`
- `[unchecked_items]`: 抽出した未チェック項目だけ
- `[check_timing]`: § 1 の `TIMING_LINES` から次の表で決める
- `[reference_docs]`: 親本文の `docs/...` 参照。なければ正本
  `docs/dev/workflow_completion_criteria.md`

`[check_timing]` の決め方（書式は
[`workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md)
§ 確認できる時期の書き方 の表を正本とし、ここに表を複製しない）:

| `TIMING_LINES` の状態 | `[check_timing]` |
|-----------------------|------------------|
| 全行が正本の書き方に合う | 各行をそのまま（行末の注記ごと）転記 |
| 一部の行が正本の書き方に合わない | 合う行はそのまま、合わない行は `- その他: 親の記載「<元の行の本文>」は標準の書き方ではない` に置き換えて転記 |
| `#### 確認できる時期` がない、または `- ` 行が 0 行 | `- その他: 親 Issue [issue_ref] に確認できる時期の記載がない。未完了の確認項目から判断する` |

- 「正本の書き方に合う」とは、正本表の書き方のパラメータ部分（`YYYY-MM-DD` / `#<n>` / `vX.Y.Z` /
  `<自由記述>`）を値に置き換えた形と一致することをいう。行末の全角括弧注記はあってもなくてもよい
- `- 即時` を既定値にしない。親に記載がないことは待つ条件がないことを意味せず、`即時` にすると
  release 待ちの項目が見回りで時期が来たと誤判定される。`その他:` なら人の判断に倒れる
- 親の記載から AI が時期を推測して `release:` / `close:` / `日付:` などの機械判定できる行を新たに作らない。
  推測を書く場合は `その他:` の自由記述にする
- 既存 follow-up を再利用する場合（§ 2）は本文を変更せず、時期の追記もしない

§ 2 のシェル変数はこのブロックに残らないため、タイトルはブロック内で組み立て直す。
作成後に出力される `follow_up_issue_id=<ID>` の値を文脈変数 `follow_up_issue_id` に記録し、§ 4 で使う。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_TITLE=$(kaji issue view [issue_id] --json title -q '.title')
[ -n "$PARENT_TITLE" ] || {
  echo "ABORT: parent Issue title is empty"
  exit 1
}
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
CREATE_OUTPUT=$(kaji issue create \
  --title "$FOLLOW_UP_TITLE" \
  --body-file "[skill_tmp_dir]/kaji-follow-up-body.md") || {
    echo "ABORT: follow-up Issue creation failed"
    exit 1
  }
CREATE_OUTPUT=$(printf '%s' "$CREATE_OUTPUT" | tr -d '[:space:]')
FOLLOW_UP_ID=${CREATE_OUTPUT##*/}
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    # 作成済みの Issue は再実行時に § 2 の完全一致検索で再利用される
    echo "ABORT: cannot parse follow-up Issue ID from create output: [$CREATE_OUTPUT]"
    exit 1
    ;;
esac
echo "follow_up_issue_id=$FOLLOW_UP_ID"

# github provider では --commit は無視される（CLI 互換のため付与を維持）。
kaji issue edit "$FOLLOW_UP_ID" --commit \
  --body-file "[skill_tmp_dir]/kaji-follow-up-body.md" || {
    echo "ABORT: follow-up Issue persistence failed"
    exit 1
  }
```

### 3.5. follow-up Issue の `state:needs-maintainer`（`[watch]` 宣言 repo のみ）

§ 2 / § 3 で follow-up Issue ID を得た直後（作成・再利用のどちらでも）に、決定的な script で
ラベルを付ける。`[watch]` を宣言していない repo では script が `watch labels: skipped (no [watch])`
を出して exit 0 で何もしない（skill は TOML を読まない。正本: `docs/cli-guides/watch.md`）。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
python -m kaji_harness.scripts.watch_labels mark-follow-up '[follow_up_issue_id]' || {
  echo "ABORT: watch_labels mark-follow-up failed; parent Issue remains open"
  exit 1
}
```

exit 2（契約ラベルの不足）/ 3（GitHub の書き込み失敗）のときは `ABORT` とし、親 Issue の close を実行しない。

### 4. 親本文へのマーカー追記

親本文に有効なマーカーがなかった場合だけ、新規作成・既存検索で得た Issue ID の
マーカーを親本文末尾へ 1 件追記する。Step 2 で有効なマーカーを確認済みの場合は追記を
スキップし、既存の 1 件を維持する。

ブロック冒頭の `[follow_up_issue_id]` は § 2 / § 3 で記録した文脈変数の実値に置き換える
（前の Bash 呼び出しの `FOLLOW_UP_ID` は残っていない）。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]; parent Issue remains open"
    exit 1
    ;;
esac
FOLLOW_UP_MARKER="<!-- kaji-follow-up-issue: $FOLLOW_UP_ID -->"

CURRENT_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body fetch failed; parent Issue remains open"
  exit 1
}
{
  printf '%s\n\n' "$CURRENT_BODY"
  printf '%s\n' "$FOLLOW_UP_MARKER"
} > "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md"

kaji issue edit [issue_id] --commit \
  --body-file "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md" || {
    echo "ABORT: parent follow-up marker update failed; parent Issue remains open"
    exit 1
  }

# 追記後確認: マーカーは全体で 1 件、かつ有効な ID を持つ同じマーカーであること
UPDATED_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body re-fetch failed; parent Issue remains open"
  exit 1
}
# 行末の CR だけを除き、行全体がマーカーの行だけを数える（説明文の行・行中に CR を含む行は数えない）
CR=$(printf '\r')
NORMALIZED_BODY=$(printf '%s\n' "$UPDATED_BODY" | sed "s/${CR}\$//")
MARKER_COUNT=$(printf '%s\n' "$NORMALIZED_BODY" | grep -cxE '<!-- kaji-follow-up-issue: [0-9]+ -->' || true)
MATCH_COUNT=$(printf '%s\n' "$NORMALIZED_BODY" | grep -cxF "$FOLLOW_UP_MARKER" || true)
if [ "$MARKER_COUNT" != 1 ] || [ "$MATCH_COUNT" != 1 ]; then
  echo "ABORT: parent follow-up marker check failed (markers=$MARKER_COUNT, matched=$MATCH_COUNT); parent Issue remains open"
  exit 1
fi
```

ID の検証、作成・再利用、マーカー追記、追記後確認（有効な ID を持つ同じマーカーが 1 件だけ
存在すること）のいずれかが失敗した場合は `ABORT` とし、親 Issue の close を実行しない。

> **結果を記録**: `follow_up_result` = 「対象なし」/「作成: [follow_up_issue_id]」/
> 「既存再利用: [follow_up_issue_id]」。完了報告に含める。

### provider=github の場合

### Step 1: Worktree情報の取得

Issue本文からWorktree情報を取得します:

```bash
kaji issue view [issue_id] --json body -q '.body'
```

以下の情報を抽出:
- `> **Worktree**: \`../kaji-[prefix]-[issue_id]\`` → worktree パス
- `> **Branch**: \`[prefix]/[issue_id]\`` → ブランチ名

### Step 2: メインリポジトリのパスを特定

main checkout は `git worktree list --porcelain` のうち `branch refs/heads/[default_branch]` を持つ
checkout（ちょうど 1 件）とする（Step 5.6 と同じ方法）。`git worktree list` の先頭行は bare 構成では
`.bare`（checkout ではない）になるため使わない。

> **注意**: `git rev-parse --show-toplevel` は現在の worktree のルートを返すため、
> worktree 内から実行すると main repo を取得できない。

Bash tool は呼び出しごとに新しいシェルを起動するため、main checkout の決定・検証・記録・`cd` を
次の 1 ブロックで行う。前提: Git 2.36 以上（`git worktree list -z`）と Bash（`read -d ''`・配列・プロセス置換）。
`[default_branch]` を、引用符で囲まれた here-document の中の行に実値のまま置き換え（`'` などを
エスケープしない）、1 回の Bash 呼び出しで実行する。here-document の終端 `KAJI:DEFAULT_BRANCH:EOF` は
Git の ref 名に使えない `:` を含むため、有効なブランチ名がどれであっても終端と一致しない（終端を変えるときも
ref 名に使えない文字を含める）。値は変換せずに検証する。`$(...)` は末尾の改行をすべて落とすため、番兵を付けて受け取り、here-document が足した改行 1 つだけを外す（末尾に改行を持つ値は `main` などに変わらず、`git check-ref-format` で ABORT する）。一覧は `-z`（NUL 区切り）で 1 回だけ取得し、git の
終了状態を同じストリームの末尾レコード（`kaji-list-exit`）で受け取る。

```bash
# kaji-close-main-repo
NL='
'
# here-document は値の行の後に改行 1 つを足し、$(...) は末尾の改行をすべて落とす。番兵の "." を付けて
# 受け取り、番兵と here-document が足した改行 1 つだけを外す（値は変換せずに検証する）
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
git check-ref-format "refs/heads/$DEFAULT_BRANCH" \
  || { printf 'ABORT: invalid default branch name: %s\n' "$DEFAULT_BRANCH"; exit 1; }
# $(...) は末尾の改行を落とすため、番兵の "." を付けて取得し、番兵と出力末尾の改行 1 つだけを外す
phys() { # $IN の物理パスを PHYS に得る
  PHYS=$(CDPATH= cd -P -- "$IN" && pwd -P && printf .) || return 1
  PHYS=${PHYS%.}; PHYS=${PHYS%"$NL"}
}
git_path() { # git -C "$IN" rev-parse --path-format=absolute "$OPT" の値を GP に得る
  GP=$(git -C "$IN" rev-parse --path-format=absolute "$OPT" && printf .) || return 1
  GP=${GP%.}; GP=${GP%"$NL"}
}
safe_path() { # $IN が絶対パスで、改行と ' を含まない
  case $IN in *"$NL"* | *"'"*) return 1 ;; /*) return 0 ;; *) return 1 ;; esac
}
# 一覧の取得は 1 回だけ。git の終了状態を NUL 区切りの末尾レコードとして同じストリームで受け取る。
# prunable は branch より後に来るため、worktree ごとに番号を振って記録する
WTS=(); PRUNE=(); MAIN_IDX=(); N=-1; LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) N=$((N + 1)); WTS[N]=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") [ "$N" -ge 0 ] && MAIN_IDX+=("$N") ;;
    prunable | 'prunable '*) [ "$N" -ge 0 ] && PRUNE[N]=1 ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { printf 'ABORT: git worktree list failed (exit %s)\n' "${LIST_EXIT:-unknown}"; exit 1; }
[ "${#MAIN_IDX[@]}" -eq 1 ] \
  || { printf 'ABORT: expected exactly one checkout of %s, found %s\n' "$DEFAULT_BRANCH" "${#MAIN_IDX[@]}"; exit 1; }
I=${MAIN_IDX[0]}
[ -z "${PRUNE[I]}" ] \
  || { echo "ABORT: the main checkout registration is prunable (stale)"; exit 1; }
CANDIDATE=${WTS[I]}
IN=$CANDIDATE; safe_path \
  || { echo "ABORT: main checkout path contains a newline or single quote, or is not absolute"; exit 1; }
phys || { echo "ABORT: cannot resolve main checkout"; exit 1; }
MAIN_REPO=$PHYS
IN=$MAIN_REPO; safe_path && [ "$MAIN_REPO" -ef "$CANDIDATE" ] \
  || { echo "ABORT: resolved main checkout path contains a newline or single quote, or does not match"; exit 1; }
# 選択先が起動元と同じリポジトリの、default branch を checkout した worktree の最上位であること
IN=.; OPT=--git-common-dir; git_path && START_COMMON=$GP \
  || { echo "ABORT: cannot determine the repository of the working directory"; exit 1; }
IN=$MAIN_REPO; git_path && [ "$GP" -ef "$START_COMMON" ] \
  || { echo "ABORT: main checkout does not belong to the repository of the working directory"; exit 1; }
OPT=--show-toplevel; git_path && [ "$GP" -ef "$MAIN_REPO" ] \
  || { echo "ABORT: main checkout is not the top of a working tree"; exit 1; }
[ "$(git -C "$MAIN_REPO" symbolic-ref -q HEAD)" = "refs/heads/$DEFAULT_BRANCH" ] \
  || { echo "ABORT: main checkout does not have the default branch checked out"; exit 1; }
printf 'MAIN_REPO=%s\n' "$MAIN_REPO"
cd -- "$MAIN_REPO"
```

このブロックが非 0 で終わった場合（default branch 名が不正・未置換、`[default_branch]` の checkout が 0 件・
複数件、`git worktree list` の失敗、登録が prunable、解決の前または後のパスが改行・`'` を含む、選択先が
起動元と別のリポジトリ・worktree の最上位でない・default branch を checkout していない）は **ABORT** し、
Step 2.5 以降へ進まない（merge 前なので副作用はない）。

> **結果を記録**: 出力された `MAIN_REPO=` の値を `[main_repo]` として記録する。後のブロックから
> シェル変数 `$MAIN_REPO` を参照しない。`[main_repo]` を使うブロックでは、1 行目の `MAIN_REPO='[main_repo]'`
> のシングルクォートの中に 1 回だけ実値を埋め込む（上のブロックが `'` と改行を含むパスを拒否するため、
> 空白や `"` `$` などを含んでもデータのまま渡る）。

### Step 2.1: 起動元の確認

Step 4 で feature worktree を削除した後も後続の Bash 呼び出しを起動できるよう、merge の前に、
独立した Bash 呼び出しの起動元（作業ディレクトリ）が `[main_repo]` であることを確かめる。
Step 2 とは別の Bash 呼び出しで、`[main_repo]` を Step 2 の出力で置き換えて実行する:

```bash
# kaji-close-start-dir
MAIN_REPO='[main_repo]'
# $(...) は末尾の改行を落とすため、番兵の "." を付けて取得する
START_DIR=$(pwd -P && printf .) || { echo "ABORT: cannot determine the working directory"; exit 1; }
START_DIR=${START_DIR%.}; START_DIR=${START_DIR%'
'}
[ "$START_DIR" = "$MAIN_REPO" ] \
  || { printf 'ABORT: Bash calls do not start in the main checkout: %s (expected %s)\n' "$START_DIR" "$MAIN_REPO"; exit 1; }
printf 'START_DIR=%s\n' "$START_DIR"
```

このブロックが ABORT したら、実行環境の作業ディレクトリ指定（tool の cwd 引数など）で `[main_repo]` を
指定して、もう一度このブロックを実行する。それでも ABORT するなら、merge（Step 3）の前に issue-close 全体を
**ABORT** し、suggestion に「main checkout を作業ディレクトリにして issue-close を起動し直す」と書く。
以降のすべての Bash 呼び出しは、同じ起動元（`[main_repo]`）から実行する。

### Step 2.5: review-poll 承認証跡の照合

review-poll が PASS を返した run では、merge の前に「どの PR のどの full SHA が承認されたか」を
構造化証跡と照合する。**Issue の verdict marker の有無は、この Step のどの段階でも判定に使わない**
（review-poll は Issue コメントを投稿しない）。

#### 2.5.1 適用判定

プロンプトに `[verdict_path]` がある場合に限り、次を実行する。`[verdict_path]` がない手動起動は
照合対象外（人間が承認者）で、`[review_poll_mode]` = `manual` と記録して Step 3 へ進む。

```bash
RESOLVED=$(kaji issue resolve-verdict [issue_id] --step review-poll --current-verdict-path [verdict_path])
RESOLVE_EXIT=$?
```

| 結果 | 扱い |
|------|------|
| exit 0 かつ `.source == "artifact"` かつ `.status == "PASS"` | **照合対象**。2.5.2 へ |
| exit 0 で `.source == "artifact"` かつ `.status` が PASS 以外 | 照合対象外（`MODE=skip`）。承認は workflow の `review` / `pr-verify` の PASS で、close は再判定しない。Step 3 へ |
| exit 4（現在の run と recovery 復旧元に review-poll の attempt がない） | 照合対象外（`MODE=skip`）。close は承認を再判定しない。Step 3 へ |
| exit 0 で `source` key がない（marker で解決された） | 矛盾。**ABORT** |
| 上記以外の非 0（5 / 7 など） | **ABORT**（fail-closed） |

exit code で分岐し、exit 0 の出力だけを `jq` で分類する（`marker` は review-poll が marker を投稿しない前提と
矛盾するので ABORT、`skip` は Step 3 へ、`verify` だけが照合対象）。

```bash
REVIEW_POLL_VERDICT_PATH=""
case "$RESOLVE_EXIT" in
  0)
    MODE=$(printf '%s' "$RESOLVED" | jq -r '
      if has("source") | not then "marker"
      elif .source == "artifact" and .status == "PASS" then "verify"
      else "skip" end') || { echo "ABORT: cannot classify resolve-verdict output"; exit 1; }
    REVIEW_POLL_VERDICT_PATH=$(printf '%s' "$RESOLVED" | jq -r '.verdict_path // empty')
    ;;
  4) MODE=skip ;;   # review-poll の attempt なし（人間の再開判断などは既存運用の範囲）
  *) echo "ABORT: kaji issue resolve-verdict failed (exit $RESOLVE_EXIT)"; exit 1 ;;
esac
echo "MODE=$MODE"
```

> **結果を記録**: 出力された `MODE=` の値（`verify` / `skip` / `marker`）を `[review_poll_mode]` として記録する。
> Bash tool は呼び出しごとに新しいシェルを起動するため、Step 3 の経路選択はシェル変数 `$MODE` ではなく
> この記録値で行う。`marker` は次のブロックで ABORT する。

`MODE` に応じた分岐（bash の `case` で明示する）:

```bash
case "$MODE" in
  marker) echo "ABORT: review-poll verdict resolved from an Issue marker (unexpected)"; exit 1 ;;
  skip)   : ;;   # 照合対象外。2.5.2〜2.5.5 を実行せず Step 3 へ進む
  verify) : ;;   # 2.5.2 以降を実行する
  *)      echo "ABORT: unexpected resolve-verdict classification: $MODE"; exit 1 ;;
esac
```

以降の 2.5.2〜2.5.5 は **`MODE=verify` のときだけ** 実行する。`skip` のときは何もせず Step 3 へ進む。

**`MODE=skip` で close は承認を再判定しない**。workflow がこの step に到達したこと（`review` / `pr-verify` の
PASS による遷移。exit 4 では close から再開した人間の判断）が承認の正本である。GitHub の `reviewDecision` / `reviews`、`kaji-review` マーカーは
取得せず、merge 可否の根拠にも ABORT 理由にもしない。self-PR でこれらが空・0 件なのは正常である。

#### 2.5.2 証跡の所在（`MODE=verify` のみ）

```bash
EVIDENCE="$(dirname "$REVIEW_POLL_VERDICT_PATH")/review-poll-evidence.json"
test -f "$EVIDENCE" || { echo "ABORT: review-poll evidence not found: $EVIDENCE"; exit 1; }
```

ファイルがなければ旧形式の artifact とみなして **ABORT** する。PR の現状から証跡を組み立てない（捏造しない）。
suggestion は「`kaji run <workflow> [issue_id] --from review-poll` で再確認する」。

#### 2.5.3 証跡の完全検証（`MODE=verify` のみ）

不変条件 I1〜I9（正本: `docs/ARCHITECTURE.md` の「review-poll の承認証跡」節、
producer は `kaji_harness/review_poll_evidence.py`）を 1 本の jq プログラムで検証する。
受け付ける版は `schema_version: 2` と `3`（`codex-review-state:v1` で承認した証跡、Issue #473 / #557）だけで、
それ以外は I1 違反（Issue #478）。producer が書くのは v3 だけで、v2 は upgrade 前に作られた attempt の証跡を
close するために受け付ける。v3 は `checks.security_null_checks` を持ち、security_review が head の
`completed`・`has_any_findings: null` のときだけ、review-poll が確定時に数えた追加確認（未解決の head bot thread・
trusted bot の summary 以外の Issue comment）がともに 0 件であることを I6 で要求する。v2 は従来どおりこの null を拒否する。
close は追加確認を再取得しない（証跡の記録だけを照合する）。
出力は、すべて満たせば `OK` の 1 語、違反があれば違反した不変条件 ID のカンマ区切りになる。
`OK` 以外（jq エラーや JSON 破損を含む）はすべて **ABORT** とし、違反した ID を報告する。

```bash
VERIFIED=$(jq -r '
  def whole: sub("\\.[0-9]+Z$"; "Z");
  def ists: type == "string"
    and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?Z$")
    and (whole as $w | ($w | fromdateiso8601 | todateiso8601) == $w);
  def ts: (whole | fromdateiso8601) * 1000000
    + ((capture("\\.(?<f>[0-9]+)Z$") // {f: "0"}) | .f + "000000" | .[0:6] | tonumber);
  def sec: (. / 1000000 | floor) * 1000000;
  def keys_eq($k): type == "object" and ((keys | sort) == ($k | sort));
  def posint: type == "number" and . == floor and . > 0;
  def str1: type == "string" and length > 0;
  def sha40: type == "string" and test("^[0-9a-f]{40}$");
  def chk($id; f): if (try f catch false) == true then empty else $id end;
  . as $e
  | def top_keys: keys_eq(["schema_version","kind","result","provider","repository","pull_request","reviewed_head","approval","checks","fetched_at","decided_at"])
      and .kind == "kaji.review-poll.approval" and .result == "PASS" and .provider == "github";
    def common_sections:
      (.repository | keys_eq(["owner","name"]))
      and (.pull_request | keys_eq(["number","url"]))
      and (.reviewed_head | keys_eq(["sha","committed_at"]))
      and (.approval.bot | keys_eq(["id","login"]))
      and (.approval.reaction | keys_eq(["id","content","created_at","api_path"]));
    def common_checks: [
      chk("I2";
        (.repository.owner | str1) and (.repository.name | str1)
        and (.pull_request.number | posint)
        and (.pull_request.url | type == "string"
             and startswith("https://github.com/")
             and endswith("/pull/\($e.pull_request.number)"))),
      chk("I3";
        (.reviewed_head.sha | sha40)
        and (.reviewed_head.committed_at | ists) and (.reviewed_head.committed_at | ts | . > 0)),
      chk("I4";
        .approval.bot.id == 199175422
        and (.approval.bot.login | type == "string" and startswith("chatgpt-codex-connector"))),
      chk("I5";
        (.approval.reaction.id | posint) and .approval.reaction.content == "+1"
        and (.approval.reaction.created_at | ists) and (.approval.reaction.created_at | ts | . > 0)
        and .approval.reaction.api_path
            == "repos/\($e.repository.owner)/\($e.repository.name)/issues/\($e.pull_request.number)/reactions"),
      chk("I9";
        (.fetched_at | ists) and (.decided_at | ists)
        and (.approval.reaction.created_at | ts) <= (.fetched_at | ts)
        and (.fetched_at | ts) <= (.decided_at | ts))
    ];
    def head_checks:
      [.checks.head_sha_at_start, .checks.head_sha_before_decision, .checks.head_sha_after_decision]
        | all(. == $e.reviewed_head.sha);
    def entry_ok: keys_eq(["commit_sha","status","has_any_findings"])
      and (.commit_sha == null or (.commit_sha | sha40))
      and (.status == null or (.status | str1))
      and (.has_any_findings == null or (.has_any_findings | type == "boolean"));
    def nonneg_int: type == "number" and . == floor and . >= 0;
    def state_sections:
      (.approval | keys_eq(["bot","reaction","review_state"]))
      and (.approval.review_state | keys_eq(["comment_id","url","comment_updated_at","state_version","code_review","security_review"]))
      and (.approval.review_state.code_review | entry_ok)
      and (.approval.review_state.security_review | entry_ok);
    def checks_keys_v2: ["head_sha_at_start","head_sha_before_decision","head_sha_after_decision","current_head_bot_reviews"];
    def null_checks_ok: . == null
      or (keys_eq(["unresolved_head_bot_threads","bot_non_summary_issue_comments"])
          and (.unresolved_head_bot_threads | nonneg_int)
          and (.bot_non_summary_issue_comments | nonneg_int));
    def state_base:
      (.approval.review_state.comment_id | posint)
      and (.approval.review_state.url | type == "string"
           and endswith("#issuecomment-\($e.approval.review_state.comment_id)"))
      and .approval.review_state.state_version == "v1"
      and (.approval.review_state.comment_updated_at | ists) and (.approval.review_state.comment_updated_at | ts | . > 0)
      and (.approval.review_state.code_review
           | .commit_sha == $e.reviewed_head.sha and .status == "completed" and .has_any_findings == false);
    def security_v2:
      .approval.review_state.security_review
      | .status == null
        or (.commit_sha != null and .commit_sha != $e.reviewed_head.sha)
        or (.status == "completed" and .has_any_findings == false
            and .commit_sha == $e.reviewed_head.sha);
    def security_v3:
      .checks.security_null_checks as $n
      | .approval.review_state.security_review
      | if .commit_sha == $e.reviewed_head.sha and .status == "completed" and .has_any_findings == null
        then $n == {"unresolved_head_bot_threads": 0, "bot_non_summary_issue_comments": 0}
        else $n == null
          and (.status == null
               or (.commit_sha != null and .commit_sha != $e.reviewed_head.sha
                   and ((.status == "completed" and .has_any_findings == null) | not))
               or (.status == "completed" and .has_any_findings == false
                   and .commit_sha == $e.reviewed_head.sha))
        end;
    def state_checks: [
      chk("I7";
        (.approval.reaction.created_at | ts) >= ((.approval.review_state.comment_updated_at | ts | sec) + 1000000)
        and (.approval.reaction.created_at | ts) >= (.reviewed_head.committed_at | ts)),
      chk("I8"; head_checks and .checks.current_head_bot_reviews == 0)
    ];
    (try .schema_version catch null) as $v
  | if $v == 2 then [
      chk("I1"; top_keys and .schema_version == 2),
      chk("I1.sections";
        common_sections and state_sections and (.checks | keys_eq(checks_keys_v2))),
      common_checks[],
      chk("I6"; state_base and security_v2),
      state_checks[]
    ]
    elif $v == 3 then [
      chk("I1"; top_keys and .schema_version == 3),
      chk("I1.sections";
        common_sections and state_sections
        and (.checks | keys_eq(checks_keys_v2 + ["security_null_checks"]))
        and (.checks.security_null_checks | null_checks_ok)),
      common_checks[],
      chk("I6"; state_base and security_v3),
      state_checks[]
    ]
    else ["I1"] end
  | if length == 0 then "OK" else join(",") end
' "$EVIDENCE") || { echo "ABORT: review-poll evidence is unreadable or not valid JSON"; exit 1; }
[ "$VERIFIED" = "OK" ] || { echo "ABORT: review-poll evidence violates invariant(s): $VERIFIED"; exit 1; }
```

`ts` は小数秒を保持した epoch マイクロ秒を返す（`fromdateiso8601` は小数秒を受け付けないため、整数秒と小数部を別々に変換して合成する）。
`sec` は `floor(秒)` で、producer の `next_second_after` に対応する。floor を使うのは
`review_state.comment_updated_at` に対する比較（I7 の reaction）だけで、他の時刻比較（I7 の `committed_at`、I9）は小数秒まで比較する。
I7 は「reaction の秒が state を含む summary comment の更新秒より厳密に後」を要求する。
`ists` は形式に加えて暦日・時分秒の実在を検証する（`fromdateiso8601 | todateiso8601` が元の秒部分に往復一致しなければ不正。`2026-02-30` 等を拒否する）。

#### 2.5.4 現在の PR との照合（`MODE=verify` のみ）

```bash
PR_NOW=$(kaji pr view [branch_name] --json number,headRefOid,url,state) \
  || { echo "ABORT: kaji pr view failed"; exit 1; }
jq -e -n --argjson pr "$PR_NOW" --slurpfile ev "$EVIDENCE" '
  $ev[0] as $e
  | $pr.number == $e.pull_request.number
    and $pr.url == $e.pull_request.url
    and $pr.headRefOid == $e.reviewed_head.sha
    and $pr.state == "OPEN"' >/dev/null \
  || { echo "ABORT: current PR does not match the approved evidence (number/url/head/state)"; exit 1; }
REVIEWED_SHA=$(jq -r '.reviewed_head.sha' "$EVIDENCE")
[[ "$REVIEWED_SHA" =~ ^[0-9a-f]{40}$ ]] \
  || { echo "ABORT: reviewed SHA is missing or invalid: '$REVIEWED_SHA'"; exit 1; }
echo "REVIEWED_SHA=$REVIEWED_SHA"
```

`url` の一致で owner / repo / 番号の照合を兼ねる。食い違えば **ABORT**。

> **結果を記録**: 出力された `REVIEWED_SHA=` の 40 桁を `[reviewed_sha]` として記録する。Step 3 はこの記録値を使い、
> このブロックのシェル変数 `$REVIEWED_SHA` を後のブロックから参照しない（別の Bash 呼び出しでは値が消える）。

#### 2.5.5 停止条件

2.5.1〜2.5.4 のいずれかで停止した場合、承認証跡を推測で補ったり、PR の現状から作り直したりしない。
`[review_poll_mode]` が `verify` なら、Step 3 は必ず `--match-head-commit [reviewed_sha]` 付きで merge する。
`[reviewed_sha]` は Step 3 で文脈変数として使い、シェル変数を Step をまたいで参照しない。
照合した SHA が空・40 桁の 16 進数でない（placeholder の置換漏れを含む）場合は、照合なしの merge に進まず **ABORT** する。

### Step 3: PRのマージ

経路は Step 2.5 で記録した `[review_poll_mode]` で選ぶ（シェル変数の有無では選ばない）:

| `[review_poll_mode]` | 実行するコマンド |
|----------------------|------------------|
| `verify` | 照合付き merge（下記。`[reviewed_sha]` を使う） |
| `skip`（`review` / `pr-verify` 経路）/ `manual`（`[verdict_path]` なしの手動起動） | 照合なし merge |
| 未記録・その他の値 | merge せず **ABORT** |

`verify` の場合は、`[reviewed_sha]` を 2.5.4 で記録した 40 桁に置き換え、次のブロックを 1 回の Bash 呼び出しで実行する:

```bash
REVIEWED_SHA='[reviewed_sha]'
[[ "$REVIEWED_SHA" =~ ^[0-9a-f]{40}$ ]] \
  || { echo "ABORT: reviewed SHA is missing or invalid: '$REVIEWED_SHA'"; exit 1; }
kaji pr merge [branch_name] --match-head-commit "$REVIEWED_SHA"
```

SHA が空・40 桁の 16 進数でない・`[reviewed_sha]` が未置換の場合、このブロックは merge せずに非 0 で終わる。
その場合は **ABORT**（照合なしの merge に切り替えない）。
照合の後に head が動いても GitHub が merge を拒否する。拒否された場合は **ABORT**（merge を再試行しない）。

`skip` / `manual` の場合:

```bash
kaji pr merge [branch_name]
```

マージコミットを作成してブランチ履歴を保持する。ブランチ削除は worktree 削除後に Step 4.5 で行う。

> **結果を記録**: `pr_merge_result` = 「マージ済み」。この値は Step 6 で使用する。

### Step 4: worktree削除

`[main_repo]` を Step 2 で記録した値に、`[default_branch]`（here-document の中の行。Step 2 と同じく
エスケープせず、終端と変換せずに検証する受け取り方も Step 2 と同じ）/ `[prefix]` / `[issue_id]` を実値に置き換え、1 回の Bash 呼び出しで実行する。削除の直前に、
起動元が main checkout であること、default branch の checkout がちょうど 1 件で prunable でなく、その物理パスが
記録値と文字を失わずに一致すること、main checkout と削除する feature worktree が同じリポジトリに属することを
確かめ直し、`git -C` で削除する:

```bash
MAIN_REPO='[main_repo]'
NL='
'
# here-document は値の行の後に改行 1 つを足し、$(...) は末尾の改行をすべて落とす。番兵の "." を付けて
# 受け取り、番兵と here-document が足した改行 1 つだけを外す（値は変換せずに検証する）
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
FEAT="$MAIN_REPO/../kaji-[prefix]-[issue_id]"
# $(...) は末尾の改行を落とすため、番兵の "." を付けて取得し、番兵と出力末尾の改行 1 つだけを外す
phys() { # $IN の物理パスを PHYS に得る
  PHYS=$(CDPATH= cd -P -- "$IN" && pwd -P && printf .) || return 1
  PHYS=${PHYS%.}; PHYS=${PHYS%"$NL"}
}
git_path() { # git -C "$IN" rev-parse --path-format=absolute "$OPT" の値を GP に得る
  GP=$(git -C "$IN" rev-parse --path-format=absolute "$OPT" && printf .) || return 1
  GP=${GP%.}; GP=${GP%"$NL"}
}
safe_path() { # $IN が絶対パスで、改行と ' を含まない
  case $IN in *"$NL"* | *"'"*) return 1 ;; /*) return 0 ;; *) return 1 ;; esac
}
IN=$MAIN_REPO; safe_path \
  || { printf 'ABORT: main checkout is not recorded, not absolute, or contains a newline: %s\n' "$MAIN_REPO"; exit 1; }
git check-ref-format "refs/heads/$DEFAULT_BRANCH" \
  || { printf 'ABORT: invalid default branch name: %s\n' "$DEFAULT_BRANCH"; exit 1; }
# 削除後に次の呼び出しを起動できるよう、起動元が main checkout であることを削除前に確かめる
IN=.; phys || { echo "ABORT: cannot determine the working directory"; exit 1; }
[ "$PHYS" = "$MAIN_REPO" ] \
  || { printf 'ABORT: this call did not start in the main checkout: %s\n' "$PHYS"; exit 1; }
WTS=(); PRUNE=(); MAIN_IDX=(); N=-1; LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) N=$((N + 1)); WTS[N]=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") [ "$N" -ge 0 ] && MAIN_IDX+=("$N") ;;
    prunable | 'prunable '*) [ "$N" -ge 0 ] && PRUNE[N]=1 ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git -C "$MAIN_REPO" worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { printf 'ABORT: git worktree list failed (exit %s)\n' "${LIST_EXIT:-unknown}"; exit 1; }
[ "${#MAIN_IDX[@]}" -eq 1 ] \
  || { printf 'ABORT: expected exactly one checkout of %s, found %s\n' "$DEFAULT_BRANCH" "${#MAIN_IDX[@]}"; exit 1; }
I=${MAIN_IDX[0]}
[ -z "${PRUNE[I]}" ] \
  || { echo "ABORT: the main checkout registration is prunable (stale)"; exit 1; }
IN=${WTS[I]}; safe_path \
  || { echo "ABORT: current main checkout path contains a newline or single quote, or is not absolute"; exit 1; }
phys || { echo "ABORT: cannot resolve main checkout"; exit 1; }
IN=$PHYS; safe_path && [ "$PHYS" = "$MAIN_REPO" ] \
  || { printf 'ABORT: recorded main checkout does not match the current one: %s != %s\n' "$MAIN_REPO" "$PHYS"; exit 1; }
[ "$(git -C "$MAIN_REPO" symbolic-ref -q HEAD)" = "refs/heads/$DEFAULT_BRANCH" ] \
  || { echo "ABORT: main checkout does not have the default branch checked out"; exit 1; }
# main checkout と削除対象が同じリポジトリの worktree であること（古い登録先を別の repo が使う場合を拒否）
IN=$MAIN_REPO; OPT=--git-common-dir; git_path && MAIN_COMMON=$GP \
  || { echo "ABORT: cannot determine the repository of the main checkout"; exit 1; }
IN=$FEAT; OPT=--show-toplevel; git_path && [ "$GP" -ef "$FEAT" ] \
  && OPT=--git-common-dir && git_path && [ "$GP" -ef "$MAIN_COMMON" ] \
  || { echo "ABORT: feature worktree is not a working tree of the main checkout's repository"; exit 1; }
git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```

> `[main_repo]` は Step 2 で記録した値。未記録・未置換・相対パス・改行を含む、default branch 名が不正、起動元が
> `[main_repo]` でない、一覧の取得失敗、checkout が 0 件・複数件・prunable、記録値と現在の checkout の不一致
> （改行や `'` を含むパスを含む）、default branch を checkout していない、feature worktree が main checkout と
> 別のリポジトリのいずれかなら、このブロックは削除せず非 0 で終わる。
> その場合は **ABORT** し、evidence に「PR は merge 済み・worktree は未削除」と停止理由を書く。suggestion は
> 「`git worktree list --porcelain` で default branch の checkout を 1 件に戻したうえで Step 2 のブロックを
> 再実行し、得た値を `[main_repo]` として Step 4 から再開する（Step 3 の merge は再実行しない）」とする。

> **結果を記録**: `worktree_result` = 「削除済み」。この値は Step 6 で使用する。

### Step 4.5: ブランチ削除

worktree 削除後にローカル・リモートブランチを削除する。
`git fetch [git_remote]` で `[git_remote]/[default_branch]` を最新化してから、`merge-base --is-ancestor` でマージ済み判定を行い、安全に削除する。
ローカル削除とリモート削除は独立して実行し、片方の失敗がもう片方をブロックしない。
ブランチが既に存在しない場合はスキップする。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
# 1. fetch して [git_remote]/[default_branch] を更新
git fetch [git_remote]

# 2. ローカルブランチ削除: 存在確認 → マージ済み判定 → 安全な -D
if git show-ref --verify --quiet refs/heads/[branch_name]; then
    if git merge-base --is-ancestor [branch_name] [git_remote]/[default_branch]; then
        git branch -D [branch_name]
    else
        echo "WARNING: branch not merged into [git_remote]/[default_branch], skipping local delete"
    fi
fi

# 3. リモートブランチ削除（ローカル削除の成否に依存しない）
git ls-remote --exit-code --heads [git_remote] [branch_name] >/dev/null 2>&1
LS_EXIT=$?
if [ "$LS_EXIT" -eq 0 ]; then
    if ! git push [git_remote] --delete [branch_name]; then
        echo "ERROR: git push [git_remote] --delete failed"
        exit 1
    fi
elif [ "$LS_EXIT" -eq 2 ]; then
    echo "INFO: remote branch already deleted"
else
    echo "ERROR: git ls-remote failed (exit $LS_EXIT)"
    exit 1
fi

# 4. stale remote-tracking ref を掃除
git fetch --prune [git_remote]
```

> **結果を記録**:
> - `local_branch_result` = 「削除済み」/「未存在を確認」/「未マージのためスキップ」
> - `remote_branch_result` = 「削除済み」/「未存在を確認」/「削除失敗（要手動対応）」
>
> これらの値は Step 6 で使用する。

### Step 5: mainを最新化

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
git pull [git_remote] [default_branch]
```

> **結果を記録**: `pull_result` = 「最新化済み」。この値は Step 6 で使用する。

### Step 5.4: ワークフロー完了後の確認項目を移管

「共通: ワークフロー完了後の確認項目の移管」を実行する。各ブロックは先頭で `[main_repo]` に `cd` する。
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) のブロックは、前に
`MAIN_REPO='[main_repo]'; cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO" >&2; exit 1; }` の 1 行を置き、
改行して同ファイルのブロックを続けた全体を 1 回の Bash 呼び出しで実行する
（Step 4 で削除した worktree を作業ディレクトリにしない）。`cd` の失敗は `&&` ではなくこの `|| { …; exit 1; }` で
終了させる（同ファイルのブロックは複数の文から成るため、`&&` では先頭の文しか条件付けられず、`cd` に失敗しても
解決が進んで成功を返す）。`ABORT` の文言は標準エラーに出し、標準出力は空のままにする（標準出力は解決したパスの受け取りに使う）。
失敗時（終了コードが非 0、または出力が空）は `ABORT` とし、Step 5.5 へ進まない。

### Step 5.5: Issue クローズ

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
kaji issue close [issue_id] --reason completed
```

> **結果を記録**: `close_result` = 「クローズ済み」/「クローズ失敗（要手動対応）」。この値は Step 6 で使用する。
>
> **重要**: `kaji issue close` が失敗した場合は verdict を **ABORT** にすること。Issue が未クローズのまま残ることは許容しない。

### Step 5.5.1: `state:done` の付与（`[watch]` 宣言 repo のみ）

Step 5.5 で Issue をクローズできた場合だけ、決定的な script で `state:done` を付け、ほかの
`state:*`（`planned` / `running` / `aborted` / `hold` / `needs-maintainer`）をすべて外す。
`[watch]` を宣言していない repo では `watch labels: skipped (no [watch])` を出して exit 0 で何もしない。

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
python -m kaji_harness.scripts.watch_labels mark-done [issue_id]
```

exit 2 / 3 のときは `ABORT` とする。Step 6a の契約どおり Issue コメントは投稿せず、stdout に出す ABORT の
verdict block（下記「Verdict 出力」の ABORT 例）に次を書く。close は済んでいるので、`mark-done` だけを
やり直せば足りる。

- `evidence`: `watch_labels_result: 失敗（要再実行）` と `mark-done exit code: <2 または 3>`
- `suggestion`: `python -m kaji_harness.scripts.watch_labels mark-done [issue_id]` の再実行で `mark-done` だけをやり直せること

> **結果を記録**: `watch_labels_result` = 「skipped」/「mark-done 済み」/「失敗（要再実行）」。失敗時は `mark-done` の
> exit code も記録する。PASS 経路（skipped / mark-done 済み）では Step 6a / 6b の表の「watch ラベル」行に、
> ABORT 経路（失敗（要再実行））では ABORT の verdict block に使用する。

### Step 5.6: Issue の一時作業ディレクトリ削除

Step 5.5 で Issue をクローズできた場合だけ、その Issue の一時作業ディレクトリ
`<main checkout>/tmp/kaji/[issue_id]/`（runner が attempt ごとに作る `KAJI_TMP_DIR` の親。
正本: [`docs/ARCHITECTURE.md`](../../../docs/ARCHITECTURE.md) § attempt 固有の一時作業ディレクトリ）を削除する。
Step 5.5 までに ABORT した場合は実行しない（調査用に残す）。

- 基点は `git worktree list --porcelain -z` のうち `branch refs/heads/[default_branch]` を持つ checkout
  （ちょうど 1 件）。ブロックの先頭（マーカー行の直後）で `MAIN_REPO='[main_repo]'` に `cd` して起動時の cwd を
  揃えるが、削除の基点は内側の掃除処理が Step 2 と同じ選択条件で独立に求める（POSIX sh で自己完結させるため
  `[main_repo]` は基点に使わない）。選択処理（`kaji-select-main` の範囲）は
  [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) と同一テキストで、`CLOSE_VIA_HARNESS` によらず
  default branch 名を `git check-ref-format "refs/heads/[default_branch]"` で検証してから選ぶ。
  前提: Git 2.36 以上（`git worktree list -z`）と `tr`
- harness 経由では、実行中の close step 自身の `$KAJI_TMP_DIR` と、Issue dir からそこへ至る親 dir を残し、
  それ以外を削除する。手動起動（`KAJI_TMP_DIR` 未設定）では Issue dir ごと削除する
- 安全条件を満たさない場合は何も削除しない: `issue_id` が数字以外、default branch 名が不正・未置換、
  `git worktree list` の失敗、default branch の checkout を 1 件に特定できない、その登録が prunable、
  checkout のパス（解決の前または後）が改行・`'` を含む・絶対パスでない、checkout が cwd と別のリポジトリ・
  worktree の最上位でない・default branch を checkout していない、
  `tmp` / `tmp/kaji` / `tmp/kaji/[issue_id]` のいずれかが symlink または dir でない、
  `KAJI_TMP_DIR` が設定済みなのに解決できない・Issue dir 自身またはその祖先を指す、harness 経由なのに
  `KAJI_TMP_DIR` が未設定、削除を始める前に辿る dir を列挙できない（読取権限がない等）
- 一部を削除した後で辿る dir を列挙できなくなった場合は、その dir を一部削除失敗として報告する
- 削除の失敗・スキップで close 全体を **ABORT にしない**。結果を記録して Step 6 へ進む

ブロック冒頭の `[main_repo]`（Step 2 で記録した値）と、`[default_branch]` / `[issue_id]` / `[close_via_harness]` を実値に置き換えて実行する。`[close_via_harness]` は、プロンプトに
`[verdict_path]` がある（Step 2.5.1 と同じ判定）なら `1`、ない手動起動なら `0` にする。
`[default_branch]` は、引用符で囲まれた here-document の中の行に実値を 1 行としてそのまま置く（`'` などを
**エスケープしない**。Step 2 と同じ）。値が ASCII 制御文字（0x00–0x1F・0x7F。NUL・LF・CR を含む）または `:` を
1 つでも含む場合（末尾の LF だけの場合も含む）は、値全体の代わりに `:` 1 文字を置く（有効な ref 名は制御文字も `:` も含めず、
`:` は `git check-ref-format` を通らないため、スキップになる。終端 `KAJI:DEFAULT_BRANCH:EOF` は `:` を含むため、
置き換えた後の値の行と一致しない）。

- この判定は、値がシェルに入る前のバイト列に対して行う（シェルは NUL を保持できず、NUL を落とした残りが有効な名前に
  なりうるため。例: `ma`+NUL+`in` → `main`）。手動で `kaji config default-branch` から値を得る場合は、出力をパイプのまま
  次で調べ、どちらかが成り立てば `:` を置く（`$(...)` で受けてから調べると NUL が既に失われているため不可）。
  harness が渡す値など他の取得元の値も、同じ基準（バイト列に制御文字または `:` があるか）で判定する
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` が 0 でない（LF 以外の制御文字または `:`）
  - `kaji config default-branch | wc -l` が 1 でない（CLI が足す末尾の LF 以外に LF がある）

ブロックは先頭で `[main_repo]` に移動してから掃除処理を実行する（Step 4 で削除した worktree を cwd にしない。
移動できない場合だけは、下記の「ABORT にしない」の例外として **ABORT** する）。本体は POSIX sh で実行する（GNU / BSD 両対応。`realpath` / `readlink -f` を使わない）。

```sh
# kaji-issue-tmp-cleanup
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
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
ISSUE_ID='[issue_id]' \
DEFAULT_BRANCH=$DEFAULT_BRANCH \
CLOSE_VIA_HARNESS='[close_via_harness]' \
sh -s <<'KAJI_TMP_CLEANUP_EOF'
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
cleanup() {
  case $ISSUE_ID in
    '' | *[!0123456789]*) RESULT="スキップ（issue_id が数字でない: $ISSUE_ID）"; return ;;
  esac
  case $CLOSE_VIA_HARNESS in
    0 | 1) ;;
    *) RESULT="スキップ（CLOSE_VIA_HARNESS が 0 / 1 でない）"; return ;;
  esac
  # default branch 名を検証し、その checkout をちょうど 1 件特定する（Step 2 と同じ選択条件）。
  # 基点は default branch checkout の物理パスだけを信頼し、下の各段は実 dir であることを要求する
  if ! kaji_select_main; then RESULT="スキップ（$KAJI_REASON）"; return; fi
  BASE=$KAJI_MAIN
  TARGET=$BASE/tmp/kaji/$ISSUE_ID
  if [ ! -e "$TARGET" ] && [ ! -L "$TARGET" ]; then RESULT="対象なし"; return; fi
  for p in "$BASE/tmp" "$BASE/tmp/kaji" "$TARGET"; do
    if [ -L "$p" ] || [ ! -d "$p" ]; then
      RESULT="スキップ（symlink または dir でない: $p）"; return
    fi
  done
  TARGET_REAL=$(CDPATH= cd -P -- "$TARGET" 2>/dev/null && pwd -P)
  if [ "$TARGET_REAL" != "$TARGET" ]; then
    RESULT="スキップ（物理パスが一致しない: $TARGET）"; return
  fi
  KEEP=""
  if [ -n "${KAJI_TMP_DIR+set}" ]; then
    KEEP=$( [ -n "$KAJI_TMP_DIR" ] && CDPATH= cd -P -- "$KAJI_TMP_DIR" 2>/dev/null && pwd -P) || {
      RESULT="スキップ（KAJI_TMP_DIR を解決できない: $KAJI_TMP_DIR）"; return
    }
    case $TARGET/ in
      "${KEEP%/}"/*) RESULT="スキップ（KAJI_TMP_DIR が Issue dir 自身または祖先: $KEEP）"; return ;;
    esac
    case $KEEP in
      "$TARGET"/*) ;;
      *) KEEP="" ;;   # Issue dir の外なので影響しない
    esac
  elif [ "$CLOSE_VIA_HARNESS" = 1 ]; then
    RESULT="スキップ（harness 経由なのに KAJI_TMP_DIR が未設定）"; return
  fi
  # KEEP の祖先を Issue dir から 1 段ずつ辿り、各段で次の祖先以外の子を消す
  FAILED=""
  REMOVED=""
  DIR=$TARGET
  while :; do
    NEXT=""
    if [ -n "$KEEP" ]; then
      REST=${KEEP#"$DIR"/}
      NEXT=$DIR/${REST%%/*}
    fi
    # 読めない dir では glob が展開されず子が見えないため、列挙できることを先に確かめる
    if ! ls -A -- "$DIR" >/dev/null 2>&1; then
      if [ -z "$REMOVED" ]; then RESULT="スキップ（列挙できない: $DIR）"; return; fi
      FAILED="$FAILED${FAILED:+, }$DIR"
      break
    fi
    for child in "$DIR"/* "$DIR"/.[!.]* "$DIR"/..?*; do
      if [ ! -e "$child" ] && [ ! -L "$child" ]; then continue; fi
      [ "$child" = "$NEXT" ] && continue
      REMOVED=1
      rm -rf -- "$child" || FAILED="$FAILED${FAILED:+, }$child"
    done
    if [ -z "$NEXT" ] || [ "$NEXT" = "$KEEP" ]; then break; fi
    DIR=$NEXT
  done
  if [ -z "$KEEP" ] && [ -z "$FAILED" ]; then
    rmdir -- "$TARGET" || FAILED=$TARGET
  fi
  if [ -n "$FAILED" ]; then
    RESULT="一部削除失敗（要手動対応: $FAILED）"
  elif [ -n "$KEEP" ]; then
    RESULT="削除済み（実行中 attempt dir を保持: $KEEP）"
  else
    RESULT="削除済み"
  fi
}
NL='
'
RESULT=""
cleanup
printf 'TMP_CLEANUP_RESULT=%s\n' "$RESULT"
exit 0
KAJI_TMP_CLEANUP_EOF
```

> **結果を記録**: `tmp_cleanup_result` = 出力された `TMP_CLEANUP_RESULT=` の値。この値は Step 6 で使用する。
>
> | 値 | 意味 |
> |----|------|
> | `削除済み` | Issue dir を丸ごと削除した（手動起動、または `KAJI_TMP_DIR` が Issue dir の外） |
> | `削除済み（実行中 attempt dir を保持: <path>）` | 実行中 attempt dir とその親 dir 以外を削除した |
> | `対象なし` | `tmp/kaji/[issue_id]` が存在しない |
> | `スキップ（<理由>）` | 安全条件を満たさず何も削除していない |
> | `一部削除失敗（要手動対応: <path>）` | 一部の削除に失敗した、または一部を削除した後に列挙できない dir があった。記載の path を手動で確認する |
>
> どの値でも verdict は変えない（ブロックは常に exit 0）。

### Step 6: 完了報告

Step 3〜5.6 の結果を使って、**stdout への報告**と **Issue タイムラインへのコメント投稿**の両方を行う。

#### 6a. Issue コメント投稿

各ステップで記録した結果変数を使い、コメント内容を動的に組み立てて投稿する。
このコメントは PASS（クローズ完了）のときだけ投稿するため、`--verdict-step close --verdict-status PASS` を
常に付ける（1 行目の verdict marker は `kaji issue comment` が付与する。
[shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § verdict マーカー契約）。
ABORT のときはコメントを投稿せず、verdict を stdout に出力して終了する:

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
kaji issue comment [issue_id] --commit \
  --verdict-step close --verdict-status PASS \
  --body-file - <<'COMMENT_EOF'
## Issue クローズ完了

| 項目 | 状態 |
|------|------|
| PR | [pr_merge_result] |
| worktree | [worktree_result] |
| ローカルブランチ | [local_branch_result] |
| リモートブランチ | [remote_branch_result] |
| main | [pull_result] |
| follow-up Issue | [follow_up_result] |
| Issue | [close_result] |
| watch ラベル | [watch_labels_result] |
| 一時ディレクトリ | [tmp_cleanup_result] |

(末尾に、下記「Verdict 出力」で返す内容と同じ verdict block を `---VERDICT---` / `---END_VERDICT---` で囲んで付ける)
COMMENT_EOF

```

> `[pr_merge_result]` 等のプレースホルダーは、実際の実行結果に置き換えること。ハードコードしない。

#### 6b. stdout 報告

以下の形式で報告してください:

```
## Issue クローズ完了

| 項目 | 状態 |
|------|------|
| Issue | [issue_ref] |
| PR | [pr_merge_result] |
| worktree | [worktree_result] |
| ローカルブランチ | [local_branch_result] |
| リモートブランチ | [remote_branch_result] |
| main | [pull_result] |
| follow-up Issue | [follow_up_result] |
| Issue 状態 | [close_result] |
| watch ラベル | [watch_labels_result] |
| 一時ディレクトリ | [tmp_cleanup_result] |
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること:

```
---VERDICT---
status: PASS
reason: |
  クローズ完了
evidence: |
  事後確認の移管要否を確認し、必要な follow-up Issue の作成または再利用と親マーカー追記を完了した。PR マージ・worktree 削除・main 最新化・Issue クローズ済み。watch ラベル: [watch_labels_result]。一時ディレクトリ: [tmp_cleanup_result]
suggestion: |
---END_VERDICT---
```

`watch_labels` の `mark-done` が exit 2 / 3 で失敗した場合（Step 5.5.1）は、Issue コメントを投稿せず、
次の形の ABORT verdict を stdout に出力する（`[mark_done_exit_code]` は実際の exit code に置き換える）:

```
---VERDICT---
status: ABORT
reason: |
  state:done の付与（watch_labels mark-done）に失敗した。Issue のクローズは済んでいる
evidence: |
  watch_labels_result: 失敗（要再実行）
  mark-done exit code: [mark_done_exit_code]
  PR マージ・worktree 削除・main 最新化・Issue クローズ済み
suggestion: |
  python -m kaji_harness.scripts.watch_labels mark-done [issue_id] を再実行して mark-done だけをやり直す
---END_VERDICT---
```

**重要**: verdict は **stdout にそのまま出力** すること。Issue コメントや Issue 本文更新とは別に、最終的な verdict ブロックは stdout に残す。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | クローズ完了 |
| ABORT | review-poll 承認証跡の欠落・不変条件違反・現在の PR との不一致・照合した SHA の欠落・不正・`[review_poll_mode]` の未記録・`--match-head-commit` による merge 拒否、follow-up 作成・再利用・親マーカー追記の失敗（マーカー参照先が close 済みの場合を含む）、クローズ失敗（`kaji issue close` 失敗を含む）、`watch_labels`（`mark-follow-up` / `mark-done`）の exit 2 / 3、または main checkout の特定失敗（`[default_branch]` の checkout が 0 件・複数件、`git worktree list` の失敗（一覧取得が非 0 で終わる場合を含む）、改行または `'` を含むパス、`[main_repo]` の未記録・不正・現在の checkout との不一致、Step 2.1 / Step 4 で起動元が `[main_repo]` でない、Step 4 より後のブロックで `[main_repo]` に `cd` できない） |

Step 5.6 の一時ディレクトリ削除の結果（スキップ・一部削除失敗を含む）は status に影響しない。

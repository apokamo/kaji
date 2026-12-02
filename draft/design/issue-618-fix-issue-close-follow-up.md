# [設計] issue-close: follow-up マーカーを「行全体がマーカーだけの行」に限って検出・計数する

Issue: #618

## 概要

`issue-close` の follow-up 移管（`.claude/skills/issue-close/SKILL.md` § 2・§ 4）が、親 Issue 本文中で
マーカー文字列を含む説明文の行（表・コード片）もマーカーとして数えるため、未完了の確認項目がある Issue を
close できずに `ABORT` する。マーカーを「行全体が `<!-- kaji-follow-up-issue: <数字> -->` だけの行」と定義し、
§ 2 の検出・§ 4 の件数確認・§ 2 再利用条件 3 の `kaji-follow-up-parent` 確認をこの規則にそろえる。

## 背景・目的

### Observed Behavior（OB）

- #582 の `dev` workflow の close step（run `261202092959`）が `ABORT` した。verdict
  （`.kaji-artifacts/582/runs/261202092959/steps/close/attempt-001/verdict.yaml`）:
  `reason: 親 Issue 本文の follow-up マーカー検証に進めないため、PR を merge せず停止した`、
  `evidence: Issue #582 の本文には設計書の例として <!-- kaji-follow-up-issue: N --> が既に 1 件含まれている ... 有効な follow-up ID を追記すると同検証は必ず 2 件となる`
- #582 本文 201 行目（昇格した設計書の表の 1 行）:
  `` | `<!-- kaji-follow-up-issue: N -->` / `<!-- kaji-follow-up-parent: #N -->` | `issue-close` | ``
- § 4 の追記後確認（`SKILL.md:315`）は
  `grep -cF '<!-- kaji-follow-up-issue:'`（固定文字列の**部分一致**で行数を数える）。#582 の本文末尾に
  `<!-- kaji-follow-up-issue: 999 -->` を足して同じ式で数えると `markers=2 matched=1`（Issue #618 本文「OB」の再計算結果）
- § 2 の「親本文にマーカーがあるか」（`SKILL.md:121-126`）と再利用条件 3「本文に
  `<!-- kaji-follow-up-parent: [issue_ref] -->` が 1 件ある」（`SKILL.md:138`）は散文のみで、
  判定の書き方が「その文字列があるか」であり、説明文の行を既存マーカーと取り違える余地がある

### Expected Behavior（EB）

- マーカーは「行全体が `<!-- kaji-follow-up-issue: <数字> -->` だけの行」。§ 2 の検出と § 4 の件数確認は
  この形の行だけを対象にし、行の一部に同じ文字列を含む説明文・表・コード片は数えない（Issue #618「EB」）
- follow-up 側の `<!-- kaji-follow-up-parent: #N -->`（§ 2 再利用条件 3、`templates/follow-up-issue.md` 1 行目）も同じ規則
- マーカーの形（HTML コメント）と重複起票防止の仕組み（`docs/dev/workflow_completion_criteria.md:274-282`）は変えない
- 根拠: § 4 自身が追記するマーカーは本文末尾の独立した 1 行（`SKILL.md:293-302`）であり、
  `MATCH_COUNT` は既に行全体一致（`grep -cxF`、`SKILL.md:316`）で数えている。テンプレートの parent マーカーも
  ファイル 1 行目の独立行（`templates/follow-up-issue.md:1`、`tests/test_issue_close_follow_up_template.py::test_template_first_line_is_parent_marker`）

## 再現手順（steps-to-reproduce）

最小再現（stub `kaji` による。実 Issue は不要）:

1. 親本文に `### ワークフロー完了後の確認項目` と未チェック項目、および
   `` | `<!-- kaji-follow-up-issue: N -->` | 説明 | `` の表行を持つ本文を用意する
2. SKILL.md § 4 の bash ブロックを `[follow_up_issue_id]=999` で実行する（`tests/test_issue_close_follow_up_id.py` の `_run_block` と同じ方式）
3. `ABORT: parent follow-up marker check failed (markers=2, matched=1)` で非 0 終了する（OB）

実運用での停止時点ごとの副作用は Issue #618「再現手順」3a（#582 実測: Step 3 の merge より前に agent が停止）/
3b（§ 4 で停止: merge・follow-up 作成・マーカー追記済み、Step 5.5 の close なし）のとおり。

## 根本原因（Root Cause）

- **なぜ**: § 4 の追記後確認は「マーカーが全体で 1 件」を `grep -cF '<!-- kaji-follow-up-issue:'` で数える。
  `-F` は固定文字列の部分一致、`-c` は一致した**行**の数なので、マーカー文字列を行の途中に含む説明文の行
  （表・インラインコード）もマーカーとして数える。一方で同じブロックの `MATCH_COUNT` は `-x`（行全体一致）で
  数えており、「マーカーとは何か」の定義が 1 つのブロック内で非対称になっている。§ 2 の検出と再利用条件 3 は
  そもそも「マーカーとは行全体か部分一致か」を定義しておらず、agent の解釈に委ねている
- **いつから**: `MARKER_COUNT` の `grep -cF` は follow-up マーカー導入時（#327、`4561f32`）からの形で、
  #551（`7a6af8f`）で ID の受け渡しを修正した際も件数確認の式は変わっていない
  （`git log -S"kaji-follow-up-issue:" -- .claude/skills/issue-close/SKILL.md`）
- **顕在化の条件**: マーカー機構を説明した設計書が親 Issue 本文へ昇格（`i-dev-final-check`）された Issue で、
  かつ未チェックの事後確認項目がある場合。#582 がその最初の例

### 同根の他の壊れ箇所の調査

調査対象: skill / harness が Issue 本文・コメントの HTML コメントマーカーを数える・探す箇所
（`grep -rn '<!--' .claude/skills kaji_harness`、2026-12-02 時点の `origin/main` = `8f4777b`）。

| 箇所 | 照合方式 | 判定 |
|------|----------|------|
| `issue-close/SKILL.md` § 4 `MARKER_COUNT` | `grep -cF` 部分一致 | **壊れている（本件）** |
| `issue-close/SKILL.md` § 4 `MATCH_COUNT` | `grep -cxF` 行全体一致 | 正しい（CR 付き行は不一致。後述） |
| `issue-close/SKILL.md` § 2 親マーカー検出 | 散文のみ（定義なし） | **壊れうる（本件）** |
| `issue-close/SKILL.md` § 2 再利用条件 3（`kaji-follow-up-parent`） | 散文のみ（定義なし） | **壊れうる（本件）** |
| `issue-design` / `issue-implement` / `issue-fix-code` / `issue-fix-design` / `i-doc-update` / `i-doc-final-check` / `i-dev-final-check` / `issue-review-ready` の verdict marker | jq で body 1 行目を `capture("^...-->$")` | 対象外（1 行目・全体一致） |
| `issue-fix-ready` | 1 行目 `startswith` の後に `test("^...-->$")` | 対象外（1 行目・全体一致） |
| `issue-small-change-execute` / `issue-small-change-review` | jq `test("^<!-- kaji-verdict: ... -->")`（body 全体に対し `^` アンカー、末尾アンカーなし） | **行頭の部分一致（記録のみ・本 Issue では直さない）**。jq の `^` は文字列先頭にのみ一致するため、本文 2 行目以降にある例の行は除外できる（`jq -n '"a\n<!-- x -->" \| test("^<!-- x")'` → `false`、jq 1.7）。一方、末尾に `$` が無いため、1 行目が `<!-- kaji-verdict: step=change status=PASS --> は例です` のようにマーカーの後ろに同じ行で文が続くコメントも選ばれる（設計レビューで実測）。他の verdict consumer（`capture("^...-->$")`）と同じ全体一致に揃える余地があるが、follow-up マーカーとは別の verdict marker 契約で、本 Issue の要求は調査結果の記載まで |
| `watch-triage` / `incident-investigate` / `update-starter` | マーカーの書式記述のみ（skill 側に検出コードなし） | 対象外 |
| `kaji_harness/commands/issue.py:92`（verdict marker） | 1 行目 `startswith` → `parse_kaji_verdict_marker` | 対象外 |
| `kaji_harness/recovery/incident.py:80,117` | `fullmatch(line.strip())` | 対象外（行全体一致） |
| `kaji_harness/watch/loop.py:663` | `body.splitlines()[:1] == [marker]` | 対象外（1 行目一致） |
| `kaji_harness/starter_tracking.py:212` | `lines[0].strip() != _SCHEMA_MARKER` | 対象外（1 行目一致） |
| `issue-review-code/SKILL.md:97-98` | `grep -c '^## Pre-Handoff Review$'` | HTML マーカーではない。行アンカー付きで対象外 |

結論: 本文中の説明文の行をマーカーとして数える・探す箇所は `issue-close` § 2・§ 4 だけで、本 Issue の修正範囲に収まる。これとは別に、small-change 系の verdict marker 照合は 1 行目の行頭一致で、同じ行にマーカーの後ろへ文が続く場合を受理する（上表）。#582 型の障害（本文中の説明行）には該当しないため記録にとどめる。

## インターフェース

bug 修正のため外部 IF（`kaji` CLI・workflow YAML・テンプレートの形）は変えない。変わるのは `issue-close`
skill の内部手順（§ 2・§ 4 の bash ブロック）と、マーカー規則の文書上の定義。

### マーカー規則（変更後の定義）

| マーカー | 置き場所 | 規則（行を比較する前に各行の**行末の** `\r` を 1 つだけ除く。行中の `\r` は残す） |
|----------|----------|------|
| follow-up 参照（親本文） | 親 Issue 本文の独立した 1 行 | 行全体が正規表現 `^<!-- kaji-follow-up-issue: [0-9]+ -->$` に一致する行だけ |
| 親参照（follow-up 本文） | follow-up Issue 本文の独立した 1 行（テンプレート 1 行目） | 行全体が `<!-- kaji-follow-up-parent: [issue_ref] -->`（`[issue_ref]` は実値）と完全一致する行だけ |

行の一部に同じ文字列を含む行（表・インラインコード・説明文。ID が数字の例 `` `<!-- kaji-follow-up-issue: 123 -->` `` を含む行も同じ）、ID が数字でない行（`N` 等）、行中に `\r` を含む行（例: `<!-- kaji-follow-up-issue: 9<CR>99 -->`）はマーカーではない。正しい CRLF の行（行末だけ `\r`）はマーカーとして扱う。

### 入力 / 出力（skill 手順の変更前 / 変更後）

| 箇所 | 変更前 | 変更後 |
|------|--------|--------|
| § 2 親マーカー検出 | 散文「親本文に次のマーカーがあるか確認する」 | bash ブロック化。入力: 親本文（`kaji issue view [issue_id] --json body`）。出力: マーカー 0 件 → `follow_up_marker=none` を出力して exit 0、1 件 → `follow_up_issue_id=<ID>` を出力して exit 0、2 件以上 → `ABORT` で非 0。本文取得失敗 → `ABORT` |
| § 2 再利用条件 3 | 散文「本文に parent マーカーが 1 件ある」 | bash ブロック化。入力: 文脈変数 `[follow_up_issue_id]` と follow-up 本文（`kaji issue view "$FOLLOW_UP_ID" --json body -q '.body'`）。parent マーカー行が 1 件 → exit 0、それ以外 → `ABORT`。ID 空・非数値・本文取得失敗 → `ABORT` |
| § 4 `MARKER_COUNT` | `grep -cF '<!-- kaji-follow-up-issue:'` | 行末 `\r` を除いた本文に対し、上記正規表現の行全体一致（`grep -cxE`）で数える |
| § 4 `MATCH_COUNT` | `grep -cxF "$FOLLOW_UP_MARKER"` | 同じ式を行末 `\r` を除いた本文に適用する |

§ 2 の「値が空」の `ABORT` 分岐は、新規則では値が空の行はマーカーでないため成立しない。散文から削除し、
「マーカーが複数」「参照先が存在しない」「close 済み」の `ABORT` は維持する。

### 使用例

```bash
# § 2 親マーカー検出（イメージ。実際の文言・変数名は実装で確定）
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_BODY=$(kaji issue view [issue_id] --json body -q '.body') || { echo "ABORT: ..."; exit 1; }
CR=$(printf '\r')
MARKER_IDS=$(printf '%s\n' "$PARENT_BODY" | sed "s/${CR}\$//" \
  | sed -n -E 's/^<!-- kaji-follow-up-issue: ([0-9]+) -->$/\1/p')
case $(printf '%s' "$MARKER_IDS" | grep -c .) in
  0) echo "follow_up_marker=none" ;;
  1) echo "follow_up_issue_id=$MARKER_IDS" ;;
  *) echo "ABORT: multiple follow-up markers in parent body"; exit 1 ;;
esac
```

#582 の本文（201 行目に説明文の表行）に対しては、変更後の § 2 は `follow_up_marker=none`、§ 4 の追記後確認は
`markers=1 matched=1` となり close 手順が続行する。

## 変更スコープ

- `.claude/skills/issue-close/SKILL.md` § 2（検出ブロックと再利用条件 3 ブロックの追加、散文の更新）・§ 4（`MARKER_COUNT` / `MATCH_COUNT` の式）
- `docs/dev/workflow_completion_criteria.md` § follow-up Issue への移管（マーカー規則の明記）
- `tests/test_issue_close_follow_up_id.py`（再現テストの追加。stub の拡張を含む）
- 変更しない: `.claude/skills/issue-close/templates/follow-up-issue.md`（1 行目が既に独立行のマーカー）、
  `kaji_harness/`（同根調査で対象外と確認）、`.agents/skills/issue-close`（`.claude/skills/issue-close` への symlink）

## 制約・前提条件

- 各 bash ブロックは既存の規約に従う: 先頭で `MAIN_REPO='[main_repo]'` と `cd -- "$MAIN_REPO" || { ...; exit 1; }`
  （`tests/test_issue_close_main_repo.py`）、Bash 呼び出しをまたぐ値は文脈変数 `[follow_up_issue_id]` で受け渡す
  （#551、`tests/test_issue_close_follow_up_id.py`）、一時ファイルは `[skill_tmp_dir]` 配下（`tests/test_skill_tmp_paths.py`）
- ブロックは GNU / BSD 双方で動く POSIX ツール（`grep -E` / `sed -n -E` / `tr`）だけを使う（既存ブロックと同じ前提）
- 既存の `ABORT` 条件（複数マーカー・参照先なし・close 済み・作成失敗・追記失敗）と、重複起票防止の順序
  （マーカー → 完全一致タイトル検索 → 新規作成 → マーカー追記）は変えない
- テストは実 Issue を作成・編集しない（stub の `kaji` で実行）

## 方針

1. **§ 4 の件数確認を行全体規則にする（最小修正）**: `UPDATED_BODY` の各行から行末の `\r` だけを除いてから（`sed "s/${CR}\$//"`、`CR=$(printf '\r')`）、
   `MARKER_COUNT` は `grep -cxE '<!-- kaji-follow-up-issue: [0-9]+ -->'`、`MATCH_COUNT` は従来の `grep -cxF` で数える
2. **§ 2 の親マーカー検出を bash ブロック化する**: 上記「使用例」の形。出力行
   （`follow_up_issue_id=<ID>` / `follow_up_marker=none`）は § 3 の `follow_up_issue_id=<ID>` 出力と同じ書式にし、
   agent はそれを文脈変数に記録する。散文の判定（マーカー 1 件 / 複数 / なし）はこのブロックの出力に対応づける
3. **§ 2 再利用条件 3 を bash ブロック化する**: follow-up 本文を `kaji issue view "$FOLLOW_UP_ID" --json body -q '.body'` で取得し、
   行末の `\r` だけを除いた後に `grep -cxF '<!-- kaji-follow-up-parent: [issue_ref] -->'` が 1 であることを確認する。
   既存の state 確認ブロック（`FOLLOW_UP_STATE=`）は変更せず、別ブロックとして並べる（既存テストへの影響を避ける）。
   条件 2（タイトル完全一致）は本 Issue の不具合と無関係のため散文のまま維持する
4. **文書の規則を明記する**: SKILL.md § 2 冒頭と `workflow_completion_criteria.md` § follow-up Issue への移管に
   「マーカーは行全体がマーカーだけの行。行の一部に同じ文字列を含む行は数えない」を 1 か所ずつ書く
5. リファクタは混ぜない（§ 2 の他の散文、§ 3、§ 3.5 は変更しない）

### 既知の限界（スコープ外）

決定済みの規則（行全体がマーカーだけの行）を基準に、規則の外にある 2 つの形で § 2 の既存分岐がどう動くかを記す。

- **フェンス付きコードブロック内の行全体マーカー**（例: 説明用に `<!-- kaji-follow-up-issue: 123 -->` だけを書いた行）は
  マーカーとして数える。Markdown のフェンス解析は Issue の決定の範囲外で、bash に持ち込むコストに見合わないため扱わない。
  § 2 の分岐は次のとおり:
  - フェンス内の行と本物のマーカー行が合わせて 2 件以上 → 「マーカーが複数」の `ABORT`
  - フェンス内の行だけが 1 件 → その ID（例: `123`）を `follow_up_issue_id` として再利用の検証へ渡す。
    再利用は 3 条件（open・タイトル完全一致・その Issue 本文に親を指す parent マーカー行が 1 件）をすべて満たす場合だけで、
    説明用の ID を指す Issue は通常タイトルと parent マーカーが一致しないため再利用されない。ただし条件を満たさないときの
    扱いは現行 § 2 でも散文に定義がなく（参照先が存在しない・close 済みは `ABORT`）、本 Issue では変えない。
    #123 が存在しない場合は「参照先が存在しない」の `ABORT`、close 済みなら `ABORT`。いずれも close 手順は止まり、誤って
    親を close したり別 Issue に未完了項目を移したりはしない（3 条件を満たす偶然の一致を除く）
- **行頭・行末に空白を足したマーカー行**（人間の手編集）はマーカーとして数えない（「マーカーなし」）。§ 2 は open Issue の
  完全一致タイトル検索に進み、既存の表の分岐に従う: 候補 0 件 → § 3 で新規作成（既存 follow-up が close 済みや改題済みなら
  重複起票になりうる）、1 件 → その Issue を再利用し § 4 が正規のマーカー行を 1 件追記、2 件以上 → `ABORT`。
  空白付きの行は § 4 の件数にも入らないため、追記後確認は `markers=1` で通る

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| マーカーの形を変えるか、検出規則だけ直すか | 形（HTML コメント）は変えず、行全体がマーカーだけの行だけを対象にする | 人間決定: Issue #618 本文「重要判断」— 保守者が 2026-12-02 の相談で選択肢「1」（形はそのまま、数え方を直す）を選択 | 「行全体」の具体形を正規表現 `^<!-- kaji-follow-up-issue: [0-9]+ -->$` と parent マーカーの完全一致に落とした |
| `kaji-follow-up-parent` も同規則にするか | 同規則にする | 人間決定: Issue #618 本文「EB」2 点目・完了条件 3 点目 | § 2 再利用条件 3 を bash ブロック化し、完全一致の行が 1 件であることを確認する |
| § 2 の散文を bash ブロックにするか | ブロック化する | AI の仮定（two-way door）。根拠: 完了条件 2 点目が「§ 2 が説明文の行を既存マーカーとして扱わないこと」を SKILL.md の bash ブロックを stub で実行する方式で検証するよう求めており、散文のままでは検証できない。検査先: review-design / review-code | 出力書式を § 3 の `follow_up_issue_id=<ID>` にそろえ、マーカーなしは `follow_up_marker=none` |
| `\r` の扱い | 比較前に各行の行末の `\r` を 1 つだけ除く（`sed "s/${CR}\$//"`、`CR=$(printf '\r')`）。行中の `\r` は残し、その行はマーカーとして扱わない | AI の仮定（two-way door）。根拠: 行全体一致にすると、web UI で編集された本文が CRLF の場合に既存マーカーを見落とす退行が生じうる。一方で本文全体から `\r` を消す（`tr -d '\r'`）と、比較対象のマーカー行自体を書き換え、`9<CR>99` を `999` と、`#6<CR>18` を `#618` と認識してしまう（設計レビュー指摘 1 の実測）。GNU / BSD の `sed` は `\r` エスケープの解釈が異なるため、`printf '\r'` で作った実際の CR 文字を正規表現に埋め込む。repo 内の先例として `issue-design` Step 1.6 の marker 照合も `rtrimstr("\r")` を行う（`.claude/skills/issue-design/SKILL.md` 観測 3 の jq）。検査先: review-design / review-code（CRLF 本文の Medium テスト） | § 2 検出・再利用条件 3・§ 4 の 3 か所すべてで同じ前処理 |
| 「値が空」の `ABORT` 分岐 | 散文から削除 | 詳細化（人間決定「行全体・数字 ID の行だけがマーカー」からの帰結） | 値が空・非数値の行はマーカーでないため分岐が成立しない |
| 条件 2（タイトル完全一致）のブロック化 | 行わない（散文のまま） | AI の仮定（two-way door）。根拠: 不具合と無関係で、ブロック化はスコープ拡大。検査先: review-design | — |
| フェンス内の行全体マーカーの除外 | 行わない（既知の限界として記録） | AI の仮定（two-way door）。根拠: Issue の決定は「行全体」の規則であり、フェンス解析は要求外。§ 2 の既存分岐で `ABORT` または再利用 3 条件の検証に入る（「既知の限界」節）。検査先: review-design | — |

one-way door の未決はない: マーカーの形・重複防止の仕組み・公開 CLI はいずれも変えず、残る判断はすべて
skill 内部手順で、review / PR review で安く直せる。

## テスト戦略

### 変更タイプ

- 実行時の振る舞いを変える変更（`issue-close` skill の bash ブロックの判定ロジック変更・過去障害の再発防止）。
  `docs/dev/testing-convention.md` § 実行時の振る舞いを変える変更 に該当するため恒久回帰テストを追加する

### 実行時コード変更の場合

#### Small テスト

- SKILL.md § 2 / § 4 の bash ブロックに部分一致の計数（`grep -cF '<!-- kaji-follow-up-issue:'`）が残っていないこと
- `docs/dev/workflow_completion_criteria.md` § follow-up Issue への移管 と SKILL.md § 2 に、
  「行全体がマーカーだけの行」という規則の記述があること（文書間の整合の退行防止）
- 既存の Small（`test_sections_record_follow_up_issue_id` / `test_section_4_keeps_skip_for_existing_valid_marker`、
  `tests/test_issue_close_follow_up_template.py` の全件）が green のまま

#### Medium テスト

`tests/test_issue_close_follow_up_id.py` と同じく、SKILL.md から bash ブロックを抽出し、stub の `kaji` を PATH に置いた
新しい bash プロセスで実行する（ファイル I/O・subprocess のため Medium）。stub は issue ID ごとに本文を返せるよう拡張する
（親本文と follow-up 本文を区別するため）。検証観点:

- 説明行は 2 種類を使う: (A) #582 の 201 行目と同形の `` | `<!-- kaji-follow-up-issue: N -->` / `<!-- kaji-follow-up-parent: #N -->` | `issue-close` | ``、
  (B) ID が数字の `` | `<!-- kaji-follow-up-issue: 123 -->` | 説明 | `` と `` 例: `<!-- kaji-follow-up-parent: #<親> -->` を書く ``。
  (B) は「数字 ID に限定した部分一致」（`grep -cE '<!-- kaji-follow-up-issue: [0-9]+ -->'` 等）を誤った修正として
  検出するために必須（(A) だけでは数字限定の部分一致でも通ってしまう。設計レビュー指摘 2 の実測）
- **再現テスト（§ 4）**: 親本文に説明行 (A) または (B) がある状態（parametrize）で § 4 を `999` で実行すると、exit 0・親本文の更新は 1 回・
  行全体のマーカー行は `<!-- kaji-follow-up-issue: 999 -->` の 1 件だけ。**修正前は `markers=2 matched=1` で ABORT（Red）**、修正後 Green
- **再現テスト（§ 2 検出）**: 説明行 (A) または (B) だけを含む親本文で検出ブロックを実行すると `follow_up_marker=none`（説明文の `N` や `123` を ID と取り違えない・ABORT しない）。
  修正前はブロックが存在せず抽出に失敗する（Red）
- § 2 検出の正常・異常系: 行全体のマーカー 1 件 → `follow_up_issue_id=<ID>`、行全体のマーカー 2 件 → `ABORT`、
  説明文の行 + 行全体のマーカー 1 件 → その ID を返す、本文取得失敗 → `ABORT`
- **再利用条件 3（parent）**: follow-up 本文が 1 行目に `<!-- kaji-follow-up-parent: #<親> -->` を持ち、本文中に
  同じ文字列を含む説明文の行（`#<親>` の数字を含む (B) 形）もある → exit 0（1 件と数える）。parent マーカー行がない（説明文の行だけ）→ `ABORT`。
  別の親を指す parent マーカー → `ABORT`。ID 空・非数値・placeholder 未置換 → 本文取得前に `ABORT`
- **CRLF**: 本文が CRLF の場合でも § 2 検出・再利用条件 3・§ 4 の件数確認が LF と同じ結果になる（正しい CRLF は受理）
- **行中 CR**: `<!-- kaji-follow-up-issue: 9<CR>99 -->` の行は § 2 検出・§ 4 の件数でマーカーとして扱わない（§ 2 は
  `follow_up_marker=none`、`999` を返さない）。follow-up 本文の `<!-- kaji-follow-up-parent: #6<CR>18 -->`（親 #618 の場合）は
  再利用条件 3 で一致と数えず `ABORT`。`tr -d '\r'` による本文全体の CR 除去を誤った実装として検出する
- 既存の Medium（`TestParentMarkerBlock` / `TestExistingMarkerStateBlock` / `TestCreateBlock`）が green のまま
  （§ 4 の既存ケース: 不正 ID で更新前 ABORT、正常 ID で 1 件追記、永続化失敗で ABORT）

bug 固有ルールの Red 証跡: § 4 は上記再現テストで修正前 Red を実行確認する。加えて #582 の close verdict
（run `261202092959`）が同じ OB の実ログであり、escape clause の代替証跡にもなる。

#### Large テスト

追加しない。理由（`docs/dev/testing-convention.md` § 省略してよい理由「既存ゲートで不具合パターンを捕捉できる」）:

- 不具合は本文文字列の行の数え方（bash のテキスト処理）にあり、Medium の stub 実行で本番と同じブロックを
  そのまま実行して捕捉できる
- `kaji issue view` / `kaji issue edit` の provider I/O は本修正で変わらず、既存の provider テストの範囲
- 実 GitHub で検証すると follow-up Issue の作成・親本文の編集という外部副作用が CI で発生する。同種の
  既存テスト（`tests/test_issue_close_follow_up_id.py`）も同じ理由で stub 方式を採っている

### 長時間 acceptance の配置

該当なし。nested workflow・外部 agent を含む dogfood・fresh 環境での反復 acceptance はない。追加する検証は
数秒で終わる Medium / Small の pytest だけで、implement step の timeout の 25% を超えない。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定なし |
| docs/ARCHITECTURE.md | なし | アーキテクチャ変更なし |
| docs/dev/workflow_completion_criteria.md | **あり** | § follow-up Issue への移管（274-282 行付近）にマーカー規則（行全体がマーカーだけの行、ID は数字、行の一部に含む行は数えない。parent マーカーも同じ）を明記する（完了条件 5 点目） |
| docs/dev/（その他） | なし | `grep -rn 'kaji-follow-up' docs` の該当は上記ファイルのみ |
| docs/reference/ | なし | API・規約の変更なし |
| docs/cli-guides/ | なし | CLI 仕様の変更なし |
| AGENTS.md / CLAUDE.md | なし | 規約変更なし |
| .claude/skills/issue-close/SKILL.md | **あり** | 本修正の対象（§ 2・§ 4） |
| .claude/skills/issue-close/templates/follow-up-issue.md | なし | 1 行目が既に独立行のマーカーで、規則に適合 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #618 | https://github.com/apokamo/kaji/issues/618 | OB / EB / 再現手順 / 完了条件 / 重要判断（保守者の選択「1」） |
| #582 close verdict | `.kaji-artifacts/582/runs/261202092959/steps/close/attempt-001/verdict.yaml` | 「有効な follow-up ID を追記すると同検証は必ず 2 件となる」— OB の実ログ |
| issue-close SKILL.md | `.claude/skills/issue-close/SKILL.md` § 2（114-187 行）・§ 4（274-322 行） | § 4: `MARKER_COUNT=... grep -cF '<!-- kaji-follow-up-issue:'`（部分一致）、`MATCH_COUNT=... grep -cxF`（行全体）。§ 2: 検出・条件 3 は散文のみ |
| follow-up テンプレート | `.claude/skills/issue-close/templates/follow-up-issue.md:1` | 1 行目が `<!-- kaji-follow-up-parent: [parent_issue_ref] -->` の独立行 |
| 移管の正本 | `docs/dev/workflow_completion_criteria.md:262-282` | 「親本文の `<!-- kaji-follow-up-issue: <issue-id> -->` マーカーで再実行時の重複を防ぐ」— マーカーの行規則は未定義 |
| 既存テスト | `tests/test_issue_close_follow_up_id.py` / `tests/test_issue_close_follow_up_template.py` / `tests/test_issue_close_main_repo.py` | bash ブロック抽出 + stub `kaji` 実行方式、ブロック先頭の `MAIN_REPO` 規約 |
| 導入・変更履歴 | `git show 4561f32`（#327）/ `git show 7a6af8f`（#551） | `grep -cF` の件数確認は #327 から存在し #551 でも不変 |
| CR 除去の先例 | `.claude/skills/issue-design/SKILL.md` Step 1.6 観測 3 の jq | `split("\n")[0] \| rtrimstr("\r")` で行末 CR を除いてから全体一致で照合 |
| GNU grep manual | https://www.gnu.org/software/grep/manual/grep.html | `-F`: パターンを固定文字列として扱う、`-x`: 行全体に一致する場合だけ選ぶ、`-c`: 一致した行数を出力する — 部分一致で行を数える原因の裏付け |
| jq 1.7 manual | https://jqlang.org/manual/v1.7/ | `test` は Oniguruma 正規表現。同根調査で `^` が文字列先頭にのみ一致することを `jq -n` で実測確認 |
| テスト規約 | `docs/dev/testing-convention.md` § テストサイズ定義 / § 省略してよい理由 | stub subprocess 実行は Medium。Large 省略は「既存ゲートで不具合パターンを捕捉できる」 |

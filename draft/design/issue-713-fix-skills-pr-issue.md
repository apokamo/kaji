# [設計] PR 番号の追記で Issue 本文を失わないようにする

Issue: #713

## 概要

`kaji-i-pr` の Step 5 は、Issue 本文に PR の行を 1 行足すだけの処理を agent の即興に任せており、失敗すると本文が消える。
この処理を CLI の `kaji issue set-pr-note` に移し、PR の行以外を 1 文字も変えないことをコードで保証する。

## 背景・目的

### Observed Behavior（OB）

PR 作成の step の間に、設計書より後ろにあった元の本文が消えた。GitHub の編集履歴で 2 件を確認した。

| 時刻（UTC） | Issue | 本文の文字数 | 設計書より後ろ |
|---|---|---|---|
| 2026-11-15 04:42:02 | #543 | 62,254 | 14,108 文字 |
| 2026-11-15 04:44:13 | #543 | **0** | — |
| 2026-11-15 04:45:37 | #543 | 48,295（PR の行あり） | 改行 1 文字だけ |
| 2026-12-12 19:27:45 | #661 | 34,759 | 6,337 文字 |
| 2026-12-12 19:29:12 | #661 | **0** | — |
| 2026-12-12 19:29:20 | #661 | **0** | — |
| 2026-12-12 19:29:59 | #661 | 28,443（PR の行あり） | 改行 1 文字だけ |

文字数は GraphQL の `userContentEdits` の `diff`（その版の本文全体）を数えたもの。「後ろ」は最後の `</details>` の次の文字からで、
改行を含むため、Issue 本文の数え方（14,106 文字）とわずかに違う。

`kaji-issue-close` は消えた後の本文を読むので、`### ワークフロー完了後の確認項目` を見つけられず、follow-up を作らなかった。

### Expected Behavior（EB）

本文に加わるのは、NOTE の PR の行だけである。

- `kaji-i-pr` Step 5 の説明は「add the PR number to the metadata (NOTE block) of the Issue body」で、ほかの変更を求めていない
- `docs/dev/workflow_completion_criteria.md` は、`kaji-issue-close` が本文の未確認項目を follow-up に引き継ぐと定めており、
  本文が残っていることが前提である

## 再現手順

1. 前提: 先頭に worktree の NOTE がある Issue があり、PR は作成済み
2. 操作: 本文を加工するコマンドが失敗する形で、取得・加工・更新をパイプでつなぐ

   ```bash
   kaji issue view <id> --json body -q .body | <存在しないコマンド> | kaji issue edit <id> --commit --body-file -
   ```

3. 観測: 最後の `kaji issue edit` は空の標準入力を本文として受け取り、exit 0 で本文を 0 文字にする

agent が選ぶコマンドによるため、毎回は起きない。#661 で実際に起きた経過を次の節に示す。

## 根本原因

Issue 本文は「数万文字を agent が書き直す途中で欠ける」と推定していた。#661 の PR step の session 記録
（run `261213031419`、session `01a26bba-4219-7a80-825a-580d4d8709c9`）を調べた結果、実際の経過は次のとおりだった。

1. **19:29:12 本文が 0 文字になる。** agent は次の形のコマンドを組み立てた。この環境に `python` はなく、加工の段が失敗した。

   ```text
   kaji issue view 661 --json body -q .body | python -c '…PR の行を足す…' | kaji issue edit 661 --commit --body-file - && …

   /bin/bash: line 1: python: command not found
   https://github.com/apokamo/kaji/issues/661
   ```

2. **19:29:20 もう一度 0 文字で上書きされる。** `set -o pipefail` と `python3` で再実行したが、本文はすでに空で、
   加工の段が `AssertionError` で止まった。`pipefail` は終了コードを変えるだけで、後段の `kaji issue edit` は止めない。
3. **19:29:59 元に戻らない「復元」が入る。** agent は本文が空になったことに気づき、NOTE と手元の設計書ファイルから本文を作り直した。
   元の本文（概要・完了条件など）は手元になく、含まれなかった。
4. **PASS で終わる。** verdict の evidence は「NOTE と設計書添付を復元し」と書くだけで、元の本文が欠けたことは伝えていない。

#543 は session 記録が残っておらず、最初に 0 文字になった理由は確認できない。「0 文字になった後、NOTE と設計書だけの本文が入る」
という経過は編集履歴で一致するので、同じ種類の失敗とみる（推定）。

### なぜ誤っているか

- Step 5 は「本文を組み立てて更新する」とコメントで書くだけで、1 行を足す方法も、途中で失敗したときの扱いも決めていない。
  方法は agent が毎回その場で作る
- 本文の更新は全体の置き換えなので、加工の失敗がそのまま本文の全損になる
- 更新後の本文を元の本文と照合する手順がなく、失われても step は PASS になる

### いつからか

`i-pr` が追加された 3917b15（2026-04-09、#133）の時点で、同じ `CURRENT_BODY=$(…)` と `--body "..."` の手順になっている。

### 同じ原因の箇所

| 箇所 | 状態 | 扱い |
|---|---|---|
| `kaji-i-pr` Step 5 | 取得・加工・更新のすべてが agent 任せ | 本 Issue で直す |
| `kaji-issue-start`（`kaji issue start` / `prepend-note`） | コードで処理する（#200、#569） | 問題なし |
| `kaji-issue-close` § 4 | 取得の失敗で止まり、更新後に marker を数える | 問題なし |
| `kaji-issue-fix-ready` Step 3 | `--body "[updated-body]"` に本文全体を agent が渡す | 対象外。#719 で報告した |
| `kaji-i-dev-final-check` Step 7・7.5、`kaji-i-doc-final-check`、`kaji-issue-small-change-review`、`kaji-issue-design` Step 2.5 | ファイル経由だが、取得や加工の失敗を確かめずに更新へ進める | 対象外。#719 で報告した |

対象外の箇所は、本文の意味を変える編集（完了条件の更新、設計書の添付など）で、1 行の追加とは必要な処理が違う。
これらで本文が消えた実例は確認していない。

## インターフェース

既存のコマンドの引数・出力・終了コードは変えない。サブコマンドを 1 つ追加する。

### 入力

```text
kaji issue set-pr-note <issue_id> --pr <pr> [--commit]
```

| 引数 | 内容 |
|---|---|
| `<issue_id>` | `713` / `gh:713`。既存の `normalize_id` に従う |
| `--pr` | 必須。`715` / `gh:715` / `#715` / `https://github.com/<owner>/<repo>/pull/715`。番号は 1 以上の ASCII 数字 |
| `--commit` | 何もしない。`prepend-note` と同じく、skill の呼び出し形をそろえるために受け取る |

### 出力

書く行は `> **PR**: gh:<番号>` とする。`kaji-i-pr` の `[pr_ref]` と同じ表記である。

結果は標準出力に JSON 1 行で返す。失敗の詳細は標準エラーに `Error: …` で出す。

```json
{"issue": "713", "pr": "gh:715", "result": "added"}
```

| `result` | 意味 | exit |
|---|---|---|
| `added` | PR の行を加え、更新後の本文が意図どおりであることを確認した | 0 |
| `updated` | 番号が違う PR の行を置き換え、同じく確認した | 0 |
| `unchanged` | 同じ番号の行がすでにある。更新の API は呼ばない | 0 |
| `not_updated` | 更新できなかった。本文は元のままである | 3 |
| `unconfirmed` | 更新を試みたが、本文が意図どおりか確認できない | 3 |

引数と設定の誤りは exit 2 で、JSON を出さず、本文も更新しない。

`not_updated` は、本文が元のままだと確定できたときだけ返す。JSON がない終わり方からは、本文を更新したかどうかを判断できない。

### 使用例

```bash
kaji issue set-pr-note 713 --commit --pr "gh:715"
```

本文の変化:

```diff
 > [!NOTE]
 > **Worktree**: `../kaji-fix-713`
 > **Branch**: `fix/713`
+> **PR**: gh:715
```

## 制約・前提条件

- **PR の行以外は変えない。** 前後の空行、末尾の改行、CRLF、U+2028 などの文字もそのまま残す。
  `build_worktree_note_body` は先頭の改行を落とすので、この処理には使わない
- **本文の大きさ。** Linux は引数 1 つの長さを 32 ページに制限する。ページが 4 KiB の環境では 131,072 bytes 未満になる（実測: 131,071 は成功、131,072 は `Argument list too long`）。
  現在の `GitHubProvider.edit_issue` は本文を `--body` の引数で渡す。#543 の本文は 62,439 文字で 101,431 bytes あり、
  日本語の割合が高い同じ長さの本文なら上限を超える
- **同時編集。** 取得と更新の間に別の人が本文を編集すると、その編集を上書きしうる。取得の直後に更新して間隔を短くするが、
  なくすことはできない。`prepend-note` と `kaji issue start` にも同じ制約がある
- `kaji-i-pr` は `kaji pr create` が成功したときだけ Step 5 に進む。この前提は変えない
- PR の行を機械的に読む skill やコードはない（`.claude/skills`・`kaji_harness`・`tests` を `**PR**` で検索して確認）

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/providers/context.py` | PR の行を加える純粋関数を追加 |
| `kaji_harness/commands/issue.py` | `set-pr-note` の受付と処理を追加 |
| `kaji_harness/providers/github.py` | `edit_issue` の本文を標準入力で渡す。`view_issue` で `body` が文字列であることを確かめる |
| `.claude/skills/kaji-i-pr/SKILL.md` | Step 5・Step 6・status の基準を更新 |
| `tests/` | 後述のテストを追加。`tests/test_maintainer_sweep_large_local.py` の `gh` の stub を標準入力に対応させる |
| docs・CHANGELOG | 「影響ドキュメント」を参照 |

## 方針

### 1. 本文を組み立てる純粋関数

本文と PR 番号を受け取り、新しい本文と結果（`added` / `updated` / `unchanged`）を返す。行の区切りは `\n` だけとし、
行末の `\r` は改行の一部として保つ。`str.splitlines()` は U+2028 なども区切るので使わない。

**対象の NOTE**: 先頭の空行を除いた最初の行が `> [!NOTE]` で、そこから `>` で始まる行が続く範囲。その中に
`**Worktree**:`・`**Branch**:`・`**PR**:` のどれかの行があるときだけ、kaji の NOTE とみなす。
本文の途中は探さない。添付した設計書やコード例にも同じ形の行が現れるためである。

| 状態 | 処理 |
|---|---|
| PR の行がない | Branch の行の直後に加える。Branch の行がなければ NOTE の末尾に加える |
| PR の行の番号が同じ | 本文を変えない。`gh:715`・`` `gh:715` ``・`#715`・PR の URL を同じ番号とみなす |
| PR の行の番号が違う、または番号を読めない | その行だけを置き換える。行末の改行は保つ |
| PR の行が 2 つ以上ある | 更新しない。どれが正しいか決められないため、exit 3・`not_updated` とする |
| kaji の NOTE がない | `> [!NOTE]` と PR の行だけの NOTE と空行を先頭に加え、元の本文をそのまま続ける |
| 本文が空 | PR の行だけの NOTE と改行を書く |

加える行の改行は、直前の行（NOTE を新しく作るときは本文の最初の改行）に合わせる。

### 2. 更新と確認

```text
before = view_issue(id).body            # 失敗、または本文を取得できない → not_updated（まだ何も書いていない）
new, result = 純粋関数(before, pr)
result が unchanged → 終了
after = edit_issue(id, body=new).body   # edit_issue は更新後の本文を取得して返す
edit_issue が失敗、または after != new → view_issue で 1 回だけ読み直す
after == new    → added / updated
after == before → not_updated
それ以外、または読み直しも失敗（本文を取得できない場合を含む） → unconfirmed
```

`edit_issue` は、更新に成功した後の取得だけが失敗しても例外を送出する。例外だけで「未更新」と報告しないように、
結果は常に読み直した本文で決める。

**取得できなかった本文を空本文として扱わない。** 現在の `view_issue` は、応答に `body` がない場合や型が違う場合も、本文を `""` にする。
そのまま使うと、NOTE だけの本文を書き込み、読み直しも一致して `added` になる。そこで `view_issue` は、応答の `body` が
文字列でなければ `GitHubProviderError` を送出する。空文字列は正当な空本文として受け取る。

- `edit_issue` は更新後の取得に `view_issue` を使うので、更新前・更新後・読み直しのすべてに同じ検査が効く
- `view_issue` は常に `body` を要求しており、`gh` は本文が空でも文字列を返す。正常な応答の扱いは変わらない
- 同じ取得を使う `prepend-note` と `kaji issue start` でも、取得の不備による上書きを防げる
- `list_issues` などほかの取得は、本文の書き戻しに使わないので変えない

`set-pr-note` は `gh issue` にないので、`prepend-note` と同じく `gh` へ渡す前に処理する。

### 3. 本文を標準入力で渡す

`edit_issue` は本文があるとき `--body-file -` を使い、本文を標準入力で渡す。引数の長さの上限を受けなくなる。
関数の引数・戻り値・例外は変えない。`prepend-note`・`kaji issue start`・`maintainer_sweep` も同じ経路になる。
`create_issue` と `comment_issue` は変えない。

### 4. `kaji-i-pr` の手順

Step 5 は、取得と組み立ての手順をなくし、次の 1 コマンドにする。

```bash
kaji issue set-pr-note [issue_id] --commit --pr "[pr_ref]"
```

コマンドが失敗しても、agent は本文を自分で組み立てたり、復元したりしない。
判定には標準出力の JSON の `result` と終了コードを使い、終了コードだけで「未更新」と判断しない。

| 結果 | step の status | 報告 |
|---|---|---|
| `added` / `updated` / `unchanged` と exit 0 | `PASS` | Issue 本文の行に結果を書く |
| `not_updated` と exit 3 | `PASS` | 「PR は作成済み。Issue 本文は未更新（元のまま）」と、エラー、後で実行するコマンドを書く |
| それ以外のすべて（`unconfirmed`、JSON がない・読めない、`result` と終了コードが合わない） | `ABORT` | 「PR は作成済み。Issue 本文の状態を確認できない」と、終了コードと標準エラー、本文と編集履歴の確認方法、確認後に `review-poll` から再開することを書く |

- `not_updated` を `RETRY` にしない。step をやり直すと、PR がすでにあるため `kaji pr create` で止まる。
  PR の行は後の step が使わないので、そこで workflow を止める必要もない
- `unconfirmed` は `ABORT` にする。本文が欠けたまま `kaji-issue-close` に進むと、確認項目の引き継ぎ漏れが再発する
- exit 1 は更新の後にも起こる。結果の出力などで未処理の例外が出ると、Python は exit 1 で終わるためである
- `set-pr-note` を知らない古い kaji では、`gh` が未知のサブコマンドとして拒否し、JSON なしの exit 1 になる（gh 2.100.0 で確認）。
  本文は変わらないが、上の異常終了と終了コードでは区別できないので、同じく `ABORT` にする。標準エラーの内容を報告に残すので、
  人は kaji の更新が必要だと分かる。skill と kaji は一緒に配布されるため、通常は起きない

Step 6 の報告表に `Issue body` の行を加え、verdict の evidence にも同じ結果を書く。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 本文を書き換える手段 | 本文を agent に書き直させず、決まった処理で 1 行だけを加える | Issue 本文「重要判断」。AI の仮定（後から変えられる）と記載。`review-ready` が PASS で、可逆な判断と確認済み | NOTE の範囲、挿入位置、改行、照合の規則を決めた |
| 処理の置き場所 | CLI の `kaji issue set-pr-note` | AI の仮定。Issue は置き場所を設計に任せている。根拠: 同じ種類の問題を CLI で直した #200 の `prepend-note`。skill の手順に置くと、今回と同じく shell の失敗の扱いが agent に残る。review-design で確認する | 引数、JSON の結果、終了コードを決めた。既存コマンドは変えない |
| NOTE がない Issue の扱い | PR の行だけの NOTE を先頭に加える | AI の仮定。完了条件は既存の本文が残ることだけを求める。PR 番号を残す目的に合い、間違っていても 1 行で戻せる。review-design で確認する | 元の本文は空白も含めてそのまま続ける |
| 本文を更新できないときの status | `not_updated` は `PASS`、`unconfirmed` と結果が分からない終わり方は `ABORT` | AI の仮定。完了条件 4 は報告から判断できることを求め、status は定めていない。skill の表で変えられる。review-design で確認する | 報告に書く内容を結果ごとに決めた |
| PR の行の表記 | `gh:<番号>` をバッククォートなしで書く | AI の仮定。現在の Step 5 の `[pr_ref]` と、直近の Issue（#709・#708・#705 など）の表記に合わせる。review-code で確認する | 既存の表記の違いは同じ番号として扱い、書き直さない |
| `edit_issue` の本文の渡し方 | 標準入力に変える | AI の仮定。上限を超える本文では PR の行を加えられず、完了条件 1 を満たせない。review-code で確認する | `edit_issue` の本文だけを変える |
| 本文を取得できない応答の扱い | `view_issue` が `body` の欠落と型の違いを失敗にする | AI の仮定。完了条件 1・3 の本文の保持に必要で、正常な応答には影響しない。review-code で確認する | 空文字列は正当な空本文とし、欠落・`null`・文字列以外を失敗とした |

一方通行の未決事項はない。永続データの形式の変更、既存コマンドの互換性を損なう変更、データの移行を含まないことを確認した。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコード変更と、それを使う skill の手順の変更。

### 再現テスト

修正前の Red の代わりに、OB を直接示す実際の記録（#543・#661 の編集履歴と、「根本原因」に引用した #661 の失敗ログ）を使う。
対応する EB は、下の恒久テストで確認する。`kaji-i-pr` の Step 5 のブロックを実行するテストは、修正前の skill では
`--body "..."` がそのまま本文になるため失敗する。これも修正前に実行して Red を記録する。

### Small テスト

- PR の行がない・番号が同じ・番号が違う・番号を読めない・2 つ以上ある、の各状態で、結果と本文が方針の表のとおりになる
- 加えた行を取り除くと、元の本文と完全に一致する。先頭の空行、末尾の改行の有無、CRLF、U+2028、絵文字を含む本文で確かめる
- 設計書やコード例の中にある `> [!NOTE]`・`**Branch**`・`**PR**` の行を対象にしない
- kaji のものではない NOTE が先頭にあるとき、その NOTE を変えない
- 同じ番号で 2 回適用しても、2 回目は本文が変わらない
- `--pr` の各表記を受け付け、`0`・全角数字・空文字・Issue の URL を拒否する
- 更新後の確認が、例外と読み直した本文の組み合わせから正しい `result` を返す。特に、更新は成功して取得だけが失敗した場合を
  `not_updated` と報告しない
- `view_issue` は、`body` の欠落・`null`・文字列以外を `GitHubProviderError` にし、空文字列は空本文として返す

### Medium テスト

- `kaji issue set-pr-note` が `gh` へ転送されず、provider の取得と更新を通る。`unchanged` では更新を呼ばない
- 引数の誤りは exit 2 で、取得も更新も呼ばない。provider の失敗は exit 3 と `not_updated` / `unconfirmed` になる
- `kaji-i-pr` の SKILL.md から Step 5 の bash ブロックを取り出し、`kaji` の stub で実行する。呼ばれるのは `set-pr-note` だけで、
  `issue edit` は呼ばれない
- 最初の取得の応答に `body` がないとき、`gh issue edit` を呼ばずに `not_updated` を返す
- 元の本文が空で、更新後の取得と読み直しの応答にも `body` がないとき、`not_updated` ではなく `unconfirmed` を返す
- 更新の後、結果を出力する前に想定外の例外が出たとき、JSON の `result` を出さない（未更新と誤って伝えない）
- `kaji-i-pr` の SKILL.md が、`PASS` にする未更新を `not_updated` と exit 3 の組だけに限り、JSON のない exit 1 を `ABORT` に
  していることを、文書のテストで確かめる

### Large テスト

- `large_local`: 本物の `kaji` を subprocess で起動し、本文をファイルに保持する `gh` の stub とつなぐ。設計書を添付した形で、
  UTF-8 で 131,072 bytes を超える本文を使い、PR の行の追加・再実行・番号の変更で、ほかの部分が byte 単位で変わらないことを確かめる
- `large_local`: `gh issue edit` が失敗したとき、stub が持つ本文が元のままで、`not_updated` が返ることを確かめる
- `large_local`: `maintainer_sweep` の既存テストが、標準入力で本文を渡す経路でも成功する
- `large_forge`: 追加しない。実行のたびに実際の Issue の本文を書き換える必要がある。`gh` が標準入力の本文を受け取ることは
  公式の仕様にあり、#661 の記録でも `gh issue edit --body-file -` は標準入力の内容（空）をそのまま本文にしている。
  kaji 側に残る危険（引数の長さ、本文の組み立て、結果の判定）は `large_local` で検出できる

### 長時間 acceptance の配置

該当なし。入れ子の `kaji run` や外部 agent を使う検証はなく、追加するテストは stub を使う短いものだけである。

### 変更固有の検証

- docs の変更: `make verify-docs`
- commit 前: `make check`

## 影響ドキュメント

| ドキュメント | 影響 | 内容 |
|---|---|---|
| `docs/adr/` | なし | 新しい技術の選定はない |
| `docs/ARCHITECTURE.md` | なし | 構成は変わらない |
| `docs/dev/workflow_completion_criteria.md`・`.ja.md` | あり | PR の行の例を `#456` から `gh:456` にし、`kaji issue set-pr-note` が書くと加える |
| `docs/dev/development_workflow.md`・`.ja.md` | あり | 同じ例を直す |
| `docs/reference/` | なし | 規約は変わらない |
| `docs/cli-guides/github-mode.md`・`.ja.md` | あり | § 2 に `set-pr-note` の引数、結果、終了コードを加える |
| `CHANGELOG.md` | あり | `[Unreleased]` の `### Fixed` に加える |
| `AGENTS.md` | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠 |
|---|---|---|
| #543・#661 の編集履歴 | https://github.com/apokamo/kaji/issues/543 、https://github.com/apokamo/kaji/issues/661 （本文の「edited」、または GraphQL の `Issue.userContentEdits`） | 0 文字の版と、その後に入った短い本文。「OB」の表 |
| #661 の PR step の記録 | main checkout の `.kaji-artifacts/661/runs/261213031419/steps/pr/attempt-001/`（`result.json`・`verdict.yaml`） | session ID と、evidence の「NOTE と設計書添付を復元し」。session 記録の該当部分は「根本原因」に引用した |
| `kaji-i-pr` | `.claude/skills/kaji-i-pr/SKILL.md` Step 4・5 | 現在の手順。`pr_ref="gh:${pr_id}"` |
| 確認項目の引き継ぎ | `docs/dev/workflow_completion_criteria.md` | `kaji-issue-close` が本文から未確認項目を読む |
| 既存の NOTE の処理 | `kaji_harness/providers/context.py` `build_worktree_note_body`、`kaji_harness/commands/issue.py` `_handle_issue_prepend_note` | 取得・組み立て・更新をコードで行う先例（#200） |
| 本文の取得と更新 | `kaji_harness/providers/github.py` `edit_issue`・`_run_gh`・`view_issue`・`_parse_issue_payload` | `--body` の引数で渡し、更新後に `view_issue` を返す。`str(payload.get("body", "") or "")` は欠落を空文字にする |
| CLI の終了コード | `kaji_harness/commands/main.py` `main` | `_handle_issue` を直接呼び、未処理の例外を捕まえない |
| 契約を CLI に置く方針 | `docs/dev/skill-authoring.md`「Put cross-skill contracts in the CLI / harness layer (ADR 008 decision 3)」 | 文章だけの契約は、ずれてもエラーにならない |
| `gh issue edit` | https://cli.github.com/manual/gh_issue_edit | `--body-file`: 「Read body text from file (use "-" to read from standard input)」 |
| `execve(2)` | https://man7.org/linux/man-pages/man2/execve.2.html | 引数 1 つの長さの上限 `MAX_ARG_STRLEN`（32 ページ） |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時の動作を変える変更には Small / Medium / Large の観点を定める |

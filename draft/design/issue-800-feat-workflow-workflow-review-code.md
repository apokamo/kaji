# [設計] 標準の開発 workflow から最終確認の工程をなくす

Issue: #800

## 概要

`dev.yaml` の `final-check` と `kaji-i-dev-final-check` を削除する。完了条件と文書の最終的な照合は `review-code` が行い、
合格した版と照合した完了条件を、判定コメントの marker に残す。PR を作る直前に、`kaji-i-pr` が新しいコマンド
`kaji issue prepare-pr` を呼ぶ。このコマンドが記録と現在の状態を比べ、一致したときだけ Issue 本文を更新し、合格した版を push する。

以下、「合格した版」は `review-code` か `verify-code` が `PASS` にしたときの HEAD、「条件」は完了後の確認項目を除く完了条件を指す。

## 背景・目的

- kaji の保守者として、レビューが合格にした版をそのまま PR に進めたい。合格の後に、同じ検査の繰り返しや、レビューを通らない変更が入らないようにするため。
- kaji の保守者として、「完了条件をすべて満たしたか」を、差分を最も詳しく見たレビュー役に決めさせたい。最後の確認があることを前提に、途中の確認を軽くしないため。

現状の問題と差し戻しの実績は、Issue の「現状の問題」のとおり。既存のコマンドでは代わりにならない。`kaji issue edit` は本文全体を
置き換えるので、書き換える範囲を agent の手順に頼る。`kaji issue set-pr-note` は PR の行だけを扱う。

### 採らなかった案

| 案 | 採らない理由 |
|----|--------------|
| `dev.yaml` に、`pr` の前の `exec` 工程を加える | `kaji run --from pr` で再開すると通らない。補うには `kaji-i-pr` でも同じ確認が要り、同じ処理が 2 か所になる。`kaji-i-pr` だけで呼べば、通常・再開・再実行・手動が同じ経路になる |
| 標準の開発 workflow かどうかを、最新の marker で見分ける | 版が変わっても marker が残らないことがある（`implement` の時間切れなど）。別の経路の古い合格が最新に見え、確認を省いてしまう |
| `dev` の PR の作成を、すべて agent なしのコマンドにする | PR の題名と本文の書き方が変わり、`kaji-i-pr` を編集した利用者の変更も使われなくなる。Issue の範囲を超える |
| 版と条件の記録を、コメントの文章に書く（軽量経路の「fully reviewed SHA」の形） | 文章はコマンドが確実に読めない。marker の metadata は、既に文法と検証がある |
| `verify-code` にも条件の全面の照合を求める | Issue が求めていない。照合した後に条件が変わったことは、コマンドが検出する |
| 本文に、設計書への commit SHA 付きの URL を書く | push の前は開けない。path なら、branch でも merge 後の main でも同じ書き方で見つかる |

## インターフェース

### 入力

#### 判定コメントの metadata（新しい契約）

| marker | key | 値 | 付ける条件 |
|--------|-----|----|------------|
| `review-code` / `verify-code` | `head` | 確かめた HEAD の完全な SHA | `PASS` では必須。ほかの status では任意 |
| `review-code` | `criteria` | `kaji issue criteria` が返す `digest` | 条件をすべて照合したとき（`PASS` と `RETRY` では必須）。Step 1.4 などで照合の前に終わるときは付けない |

`kaji issue comment` の既存の `--verdict-meta key=value` を使う。marker の文法は変えない。

#### `kaji issue criteria <issue_id>`（新設、読み取りだけ）

レビュー役が照合する条件と、その digest を返す。

#### `kaji issue prepare-pr <issue_id> --worktree <path> [--commit]`（新設）

合格した版と条件を確かめ、Issue 本文を更新し、合格した版を push する。標準の開発 workflow だけで使う。`--worktree` は必須。push 先の
remote は設定の `git_remote`、branch は Issue 本文の NOTE の branch である。`--commit` は、ほかの `kaji issue` と同じく受け付けるだけである。

#### context variable `pr_requires_code_review`（新設）

| 値 | 条件 | `kaji-i-pr` の動き |
|----|------|--------------------|
| `true` | 実行中の workflow に、skill が `kaji-issue-review-code` の step がある | `kaji issue prepare-pr` を必ず呼ぶ |
| `false` | ない（`docs`、`dev-small` など） | 今までの手順のまま進む |

harness が、実行中の workflow の定義から求めて prompt に入れる。履歴や再開した位置には左右されない。手動の実行では変数がないので、
次の順に決める: `type:docs` の Issue なら `false`、引数で `dev-small` と指定されていれば `false`（`/kaji-i-pr 800 dev-small`）、
それ以外は `true`。`type:docs` は、標準の開発 workflow の `design` と `review-code` が受け付けない。

### 出力

#### `kaji issue criteria`

```json
{"issue": "800", "digest": "<sha256 の 16 進 64 文字>", "text": "<条件の本文>"}
```

- 終了コードは、0 = 成功、2 = 引数の誤り、3 = 本文を取得できない、または条件を安全に読み取れない（stderr に理由と直し方）
- `text` は、`## 完了条件`（`## Completion criteria`）の下から、完了後の確認項目の節を除いたもの
- `digest` は、`text` の SHA-256。計算の前にそろえるのは次の 2 つだけで、行末の空白、空行、字下げ、コードブロックの中を含め、ほかの違いはすべて別の値になる
  - `prepare-pr` が書き換えるチェック欄を `[ ]` に戻す。コードブロックや HTML コメントの中の `[x]` は戻さない
  - 改行コードを LF にする。画面からの編集では、内容を変えなくても本文全体の改行が CRLF になりうるので、改行コードの違いは編集の内容を表さない
- 認識できる見出しがないときは、先頭の NOTE を除く本文全体を `text` とする。条件が後で変わったことを見落とさないためである

#### `kaji issue prepare-pr`

stdout に JSON を 1 行出す。例: `{"issue": "800", "result": "updated", "head": "<合格した SHA>", "branch": "feat/800"}`

| `result` | 終了コード | 意味 | 本文 |
|----------|:---:|------|------|
| `updated` | 0 | 確認が済み、本文を更新し、`head` を push した | 更新済み |
| `unchanged` | 0 | 確認が済み、本文は既に更新後の内容だった。`head` は push した | 変わらない |
| `blocked` | 3 | 版・条件・worktree・本文のどれかを確かめられない | 変わらない |
| `not_updated` | 3 | 更新に失敗し、本文は前のままと確かめた | 変わらない |
| `unconfirmed` | 3 | 更新できたか分からない | 不明 |
| `not_pushed` | 3 | push に失敗した、または push の後の remote の branch が `head` と違う | 更新済み |

`updated` と `unchanged` は、remote の branch が `head` を指すことまで確かめた結果である。

引数の誤りは、JSON を出さずに 2 で終わる。0 以外のときは、stderr に理由と次にすることを出す。

本文の更新は次の 2 つだけで、ほかの文字・空行・改行コードは変えない。

1. 条件のチェック欄を `[x]` にする。完了後の確認項目は `[ ]` のまま残す
2. 先頭の NOTE に、設計書の行を加える: ``> **Design**: `draft/design/issue-800-….md` ``

### 使用例

`review-code`（照合の前に条件を読み、判定と一緒に残す）:

```bash
kaji issue criteria 800          # text を照合し、digest を控える
kaji issue comment 800 --commit --verdict-step review-code --verdict-status PASS \
  --verdict-meta head=<確かめた HEAD> --verdict-meta criteria=<digest> --body-file - <<'BODY'
...
BODY
```

`kaji-i-pr`（`pr_requires_code_review` が `true` のとき）:

```bash
kaji issue prepare-pr 800 --commit --worktree /path/to/kaji-feat-800   # head と branch が返る
# 次の 3 つを 1 回の実行で続ける
git ls-remote origin refs/heads/feat/800                               # head と同じことを確かめる
kaji pr create --base main --head feat/800 --title ... --body ...
kaji pr view <PR> --json headRefOid                                    # head と同じことを確かめる
```

| 結果 | `kaji-i-pr` の動き |
|------|--------------------|
| `updated` / `unchanged`（0） | commit、`git absorb`、`git push` をせず、PR の作成に進む |
| `not_updated`（3） | `RETRY`。PR はまだないので、同じ step をやり直せる |
| それ以外（`blocked`、`unconfirmed`、`not_pushed`、JSON がない、結果と終了コードが合わない） | `ABORT`。stderr を証拠に、次にすることを `suggestion` に書く |
| 作成の前の `ls-remote` が `head` と違う、または読めない | `ABORT`。PR を作らない |
| 作成した PR の `headRefOid` が `head` と違う、または読めない | `ABORT`。`review-poll` に進まない。PR の URL と両方の SHA を書き、PR を閉じて `--from review-code` で再開することを案内する |

### エラー

`blocked` になる条件と、案内する直し方は次のとおり。どれも本文を更新せず、push もしない。

| 条件 | 案内 |
|------|------|
| `review-code` / `verify-code` の marker が 1 つもない | `kaji run <workflow> <id> --from review-code`。手動の `dev-small` なら、引数で指定する |
| 最新の `review-code` / `verify-code` が `PASS` でない、marker が不正、または `head` がない | 同上 |
| 最新の `review-code` の marker に `criteria` がない | 同上 |
| HEAD が合格した版と違う | 同上（合格の後に加わった commit をレビューに通す） |
| worktree に commit していない変更がある（追跡していないファイルを含む） | 不要なら片付ける。必要なら commit して `--from review-code` |
| 条件の digest が、照合したときと違う | `--from review-code`（足した条件を照合に通す） |
| 見出しを認識できないのに `[ ]` が残っているなど、`read_checks` が読み取れない本文 | `FollowUpError` の直し方をそのまま出し、直した後に `--from review-code` |
| `design_dir` に、commit された `issue-<id>-*.md` がない、NOTE から branch を読めない、または NOTE に設計書の行が 2 つ以上ある | 設計書か NOTE を直す |
| Issue のコメントか本文を取得できない、`git` が失敗した | もう一度実行する |

## 変更スコープ

| 種類 | ファイル |
|------|----------|
| workflow | `.kaji/wf/official/dev.yaml` |
| コード | `kaji_harness/issue_markdown.py`（新設。`close_follow_up.py` から行の区別と見出しの表を移す）、`kaji_harness/completion_criteria.py`（新設）、`kaji_harness/close_follow_up.py`、`kaji_harness/verdict_history.py`、`kaji_harness/providers/context.py`、`kaji_harness/prompt.py`、`kaji_harness/commands/issue.py`、`kaji_harness/commands/issue_prepare_pr.py`（新設）、`kaji_harness/distribution/allowlist.toml` |
| 削除 | `.claude/skills/kaji-i-dev-final-check/`、`.agents/skills/kaji-i-dev-final-check`、`.claude/skills/_shared/promote-design.md` |
| skill | `kaji-issue-review-code`、`kaji-issue-verify-code`、`kaji-i-pr`、`kaji-issue-design`、`kaji-issue-implement`（`templates/implement-report.md` を含む）、`kaji-issue-close`（工程の並びの記述だけ）、`kaji-i-doc-update`（案内先だけ） |
| 共通の規約 | `_shared/rebuttal.md`、`_shared/output-language.md` |
| 文書 | 「影響ドキュメント」のとおり |
| テスト | 「テスト戦略」のとおり |

`docs.yaml`、`dev-small.yaml`、`kaji-i-doc-final-check`、`kaji-issue-small-change-review`、`kaji close finish` の動作は変えない。

## 制約・前提条件

- 後方互換のための分岐は書かない（ADR 008 決定 1）。skill をまたぐ契約はコードに置く（同 決定 3）
- close は、完了条件の小見出しの下に残る `[ ]` を、小見出しの名前によらず引き継ぐ（`read_checks`）。更新の範囲は、この読み方と同じでなければならない
- GitHub の Issue 本文には、条件付きの更新がない。取得から更新までの間に人が編集すると、その編集は失われうる。`set-pr-note` と同じ制限で、この Issue では解かない
- PR の作成には、head の SHA を条件にする指定がない。作成の直前の確認と作成の間に remote が動く余地は残るので、作成した PR の版も確かめ、違えば先へ進まない
- `kaji-i-pr` は 3 つの経路が共有する。docs と軽量経路は、合格の後に `git absorb` を使える今の動作を保つ
- この Issue 自身の実行は、main の skill（変更前）で進む。新しい手順は merge 後の実行から使われる

## 方針

### 1. 工程の遷移

`review-code` と `verify-code` の `PASS` を `pr` に向け、`final-check` の step と cycle を消す。ほかの遷移は変えない。

### 2. `review-code`

- **テスト（Step 1.5）**: PR の前の最後の実行になる。`commit` と `test` の手順に加え、変更の種類ごとの検査（`project-procedures.md`
  § Checks for a kind of change）のうち、差分に当てはまるものも実行する。実行の前後で worktree に未 commit の変更がなく、
  HEAD が同じことを確かめる。違えば必須の指摘にする
- **文書の観点（共通の観点 5）**: 設計書の「Affected documents」と実際の差分を比べる。更新が必要なのに変わっていない文書、変更と食い違う
  記述、設計で決めた長く残す文書の不足を指摘する。設計書の表は予測なので、表にない文書も差分から探す
- **完了条件（Step 2.5）**: `kaji issue criteria` の `text` にある条件を、すべて照合する。「後の工程で確かめる」は使わない
  - 満たさない条件は 1 件につき残件表の 1 行にし、`RETRY` にする（設計が原因なら、今の規則どおり `BACK`）。同じ問題の指摘が既にあれば、その行に条件を書く
  - 条件がテストの種類や手段を指定していれば、別の種類や手段で代えて「満たす」としない（#590 の例）
  - merge 後にしか確かめられない条件が混ざっていれば `ABORT` とし、どの項目を完了後の確認項目に移すかを `suggestion` に書く。レビュー役は本文を編集しない
  - `kaji issue criteria` が失敗したら `ABORT` とし、stderr の直し方を書く。PR の直前ではなく、ここで見つける
- **判定**: `PASS` は、必須の指摘がなく、条件をすべて満たすときだけ返す

### 3. `verify-code`

- 2.2 に、判定に含めるものを 1 つ加える。修正の確認中に条件の未達が分かったら、元の指摘や修正と関係がなくても、新しい `Finding N`（出自 `Initial`）にして `RETRY` にする
- すべての条件の照合をやり直すことは求めない。閉じた指摘は開き直さない。完了後の確認項目は対象にしない
- テストと worktree の扱いは `review-code` と同じにし、`PASS` に `head` を付ける
- `rebuttal.md` § 5 の「関係のない指摘は報告だけ」の対象外の一覧に、この場合を加える

### 4. `prepare-pr` の処理

```text
latest = review-code / verify-code の marker の候補のうち最新のもの   # コメントに欠落があれば失敗にする
latest がない、PASS でない、不正、または head がない      -> blocked
最新の review-code の marker に criteria がない          -> blocked
HEAD != head、または git status --porcelain が空でない   -> blocked
before = view_issue(id).body
digest(before) != criteria                              -> blocked
after  = design の行を設定(条件を [x] にする(before), head にある設計書)
read_checks(after) が失敗、または完了後の節の外に項目が残る -> blocked
after != before なら更新して読み直す                     -> not_updated / unconfirmed なら終わる
git push <remote> <head>:refs/heads/<branch>            -> 失敗なら not_pushed（force は使わない）
branch の upstream を設定し、ls-remote が head か確かめる  -> 違えば not_pushed
                                                        -> updated / unchanged
```

- **経路の見分け方**: このコマンドは、経路を判定しない。呼ぶかどうかは `pr_requires_code_review` が workflow の定義から決める。
  軽量経路から標準に切り替えて `--from pr` で始めた場合も、変更前の `final-check` が合格にした後の再開も、`review-code` か `verify-code` の
  合格と記録がそろわない限り `blocked` になる
- **版の固定**: push は `HEAD` ではなく、合格した SHA を指定する。確認の後に worktree の HEAD が進んでも、その commit は送られない。
  remote の branch が先に進んでいれば、fast-forward にならず push が失敗する。PR の作成には `--head` を付け、`gh` が手元の branch を push しないようにする
- **upstream**: SHA を指定した push は `-u` を付けても upstream を設定しない（`git` 2.43 で確かめた）。`kaji-pr-fix` の `git push` が upstream を使うので、push の後に設定する
- **`criteria` の起点**: 合格が `verify-code` でも、条件を照合したのは直前の `review-code` なので、そこから読む。修正中に足された条件も検出できる
- **不正な marker**: 最新の候補が不正なら、古い合格に戻らず `blocked` にする（`resolve_latest_verdict` と同じ考え方）
- **未 commit の変更**: `baseline` の工程と同じく、`git status --porcelain` が空かどうかで決める。`dev` では `baseline` がこの状態を既に
  求めているので、`kaji issue start` が作る link のために新しく止まる repository は増えない
- **設計書**: 設定の `design_dir` の下で、合格した版に commit されている `issue-<id>-*.md` を `git ls-tree` で調べる。2 つ以上あれば、名前の順に並べて書く
- **NOTE の行**: `set_pr_note_line` の行の追加と置換を、項目名を受け取る内部の関数にして共有する。`Design` の行は `Branch` の次に置く。
  `read_worktree_note`（close が使う）は、`Design` の行があっても今までどおり読める
- **更新の確認**: `_set_pr_note` の「更新して、読み直して決める」部分を関数にして共有する。`set-pr-note` の動作は変えない

### 5. 条件の範囲

`close_follow_up.py` の行の区別（`_classify`）と見出しの表を `issue_markdown.py` に移し、両方から使う。節の扱いは `_Reader` に合わせる。

| 本文の要素 | 扱い |
|------------|------|
| `## 完了条件` の直下、ほかの `###` 小見出しの下（完了後の節の前後を問わない） | 条件。`[x]` にする |
| `### ワークフロー完了後の確認項目` と、その下の「確認できる時期」 | 対象外。変えない |
| 入れ子のチェック欄 | 条件の節にあれば `[x]` にする |
| コードブロック、HTML コメントの中 | チェック欄とみなさない。変えない |
| 自由記述、番号付きや引用のチェック欄 | `text` と digest に含め、本文は変えない（`read_checks` も項目とみなさない） |
| 見出しを認識できず、`[ ]` が残る | 更新せずに `blocked`。通常の条件と完了後の項目を区別できないため |
| 見出しも `[ ]` もない | 止めない。設計書の行だけを加える |

対応表は英語と日本語だけである。`output-language.md` に、表に列がない言語では「Completion criteria」「Post-workflow checks」
「When it can be checked」の 3 つを英語で書くことを加える。close も同じ対応表を使うので、表にない見出しの下の項目は、今も引き継げずに止まる。

### 6. 長く残す文書

- `kaji-issue-design` の「Affected documents」に、ADR か開発の案内が要るかをここで決めることを書く。基準は `promote-design.md` の表から移す
  （アーキテクチャの技術選択と方針は `docs/adr/`、開発の一般的な決まりは `docs/dev/`、それ以外は不要）
- `kaji-issue-implement` Step 6 は、必要と決めた文書を、Issue の経緯を除いた独立した文書として書く
- `promote-design.md` は消す

### 7. 差し戻しの手順と、残す契約

| 対象 | 扱い | 理由 |
|------|------|------|
| `kaji-issue-design` Step 1.7 の `final-check` の段落、`kaji-issue-implement` Step 2.8 と報告の処置表 | 消す | 発行元がなくなる。`implement` と `review-code` からの `BACK` の処理（Step 1.6・1.7）は残す |
| `rebuttal.md` § 1.3 と § 6 | docs の workflow だけの規則に書き直す | `kaji-i-doc-final-check` と `kaji-i-doc-update` が使う |
| `kaji issue read-verdicts --for design` / `implement` / `final-check` | 変えない | 公開のコマンドの契約である。CLI だけを先に更新した利用者の `implement` が、すべて止まることを避ける。`implement` は、kaji の skill では使わないことを文書に書く |
| `<!-- kaji-design-attachment -->` | 規約の表から消す | 書く側も読む側もなくなる。既存の Issue の本文は直さない |

### 8. 移行

- 変更前に始めて `final-check` に達していない実行は、新しい版に更新した後、`kaji run dev <id> --from review-code` で再開する。
  `BACK_DESIGN` か `BACK_IMPLEMENT` への対応の途中の案件は、対応を commit した後に同じ方法で再開する
- `--from final-check` は使えなくなる（存在しない step として失敗する）
- 変更前の `final-check` が `PASS` にした後の `--from pr` も、合格した版の記録がないので `blocked` になる。同じく `--from review-code` で再開する
- CHANGELOG の `### BREAKING CHANGE` に、ADR 008 の 3 要素を書く
  - 壊れる契約: skill と `_shared/promote-design.md` の削除。`kaji-i-pr` が、`head` と `criteria` のない合格では PR を作らないこと
  - 判定方法: `rg -n 'kaji-i-dev-final-check|promote-design' .kaji .claude .agents` と、`review-code` / `verify-code` / `kaji-i-pr` を編集しているか
  - 直し方: 編集していなければ `kaji update`。自作の workflow は、`final-check` の step を消し、合格を `pr` に向ける。編集した
    `review-code` / `verify-code` には metadata を加える。3 つの skill と CLI は一緒に更新する。`dev-small` の後に `/kaji-i-pr` を手動で使う場合は、引数に `dev-small` を付ける。`review-code` の後に自分の最終確認の step を残す場合は、そこで commit しないこと

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 段階 3 に着手する | 起票し、方針を確認してから進める | 保守者の指示（2026-12-27、Issue「重要判断」） | なし |
| `final-check` を廃止する | 役割を移し、同じ Issue で工程と skill をなくす | 段階 3 は保守者の承認（2026-12-24、#710）。1 つの Issue にまとめるのは AI の仮定（Issue に記載） | 役割ごとの移し先を「方針」2〜7 に書いた |
| 全テストと gate の最後の実行 | `review-code` と `verify-code` の実行を最後とする | 保守者の承認（2026-12-27、Issue「重要判断」と方針確認のコメント） | 変更の種類ごとの検査も、この 2 つで実行する |
| `verify-code` が、修正と関係のない未達も差し戻す | 分かった未達だけを対象にする | AI の仮定（Issue に記載）。`review-code` と、merge 後の 5 件で確かめる | `Finding N`、出自 `Initial` |
| 設計書は場所だけを示す | 全文を貼らない | AI の仮定（Issue に記載）。同上 | NOTE の `Design` の行に path を書く |
| 昇格の手順をなくす | 設計で決め、`implement` が書く | AI の仮定（Issue に記載）。同上 | 基準を `kaji-issue-design` に移す |
| 本文を更新する時機 | 合格の後、PR の作成の前 | AI の仮定（Issue に記載）。同上 | `kaji-i-pr` の最初の処理にする |
| コマンドを呼ぶ場所 | `kaji-i-pr` の 1 か所。`exec` 工程は作らない | AI の仮定。根拠は「採らなかった案」。`review-design` で確かめる。後から工程を足せる | 結果ごとの動きを表で決めた |
| 経路の見分け方 | workflow の定義から求めた `pr_requires_code_review` | AI の仮定。根拠は、工程の並びと承認の経路は workflow が決めるという `workflow_completion_criteria.md` の役割の表。`verify-design` で確かめる。変数は後から変えられる | 手動の実行での決め方 |
| 合格した版の push | `prepare-pr` が SHA を指定して行う | AI の仮定。根拠は完了条件「PR に出す版は、合格した版と同じ」。`verify-design` で確かめる。後から変えられる | 作成の前後の確認と、違ったときの停止 |
| 版と条件の記録 | marker の `head` と `criteria` | AI の仮定。根拠は ADR 008 決定 3 と、既存の `--verdict-meta`。`review-design` で確かめる。key は後から変えられる | 付ける条件と、欠けたときの `blocked` |
| `read-verdicts` の規則を残す | 変えない | AI の仮定。根拠は「方針」7。`review-code` で確かめる。後から消せる | 使わなくなった規則を文書に書く |

未決の、後から変えにくい判断はない。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（CLI、workflow）と、skill・文書の変更

### 変更固有の検証

- `make check`、`make verify-docs`、`make validate-workflows`、`make verify-packaging`（allowlist と配布物が変わるため）
- `git grep -nE 'kaji-i-dev-final-check|promote-design'` の残りが、CHANGELOG・過去の設計書・`experiments/`・過去の記録の fixture だけであること

### Small テスト

- **条件の更新**: 「条件の範囲」の表の各行。日英の見出し、CRLF、入れ子、コードブロック、HTML コメント、完了後の節の後にある小見出しを含む。
  変わるのがチェック欄の 1 文字だけであることと、2 回目の結果が同じであることを確かめる
- **close との整合**: 更新後の本文を `read_checks` に渡し、完了後の項目だけが残ること。`tests/fixtures/close_follow_up/` の実例を、
  チェックを `[ ]` に戻した本文としても使う
- **digest**: チェック欄の状態、改行コード、条件の節の外（NOTE、完了後の項目）の変更では変わらない。条件の追加・変更・削除・節の移動、
  行末の空白 1 つ（コードブロックの出力例を含む）、空行、コードブロックの中の `[x]` の変更では変わる。`prepare-pr` の更新の前後で同じ値になる
- **NOTE の設計書の行**: 追加・置換・変更なし・重複。`set_pr_note_line` と `read_worktree_note` が、この行と共存する
- **合格の選択**: 合格の後の `RETRY`、別の経路の合格（`review-change`、`final-check`）だけがある、またはそれが後にある履歴、`verify-code` の合格で `criteria` を直前の `review-code` から読むこと、metadata の欠落、不正な marker、marker がない場合
- **`pr_requires_code_review`**: `dev.yaml` では `true`、`docs.yaml` と `dev-small.yaml` では `false`。`pr` から始めた実行でも同じ
- **workflow**: `dev.yaml` に `final-check` がなく、2 つの合格が `pr` に進む。`docs.yaml` の `final-check` は変わらない
- **skill の契約**: 2 つの skill が metadata を付けること、残件表の規則、`kaji-i-pr` の結果の表と、作成の前後で版を確かめる手順、削除した skill への案内が残らないこと。
  以前の手順の文を固定しているテスト（`test_skill_design_attachment_marker.py`、`test_dev_workflow.py` の #158 の部分、
  `test_skill_rebuttal.py` などの一覧）は、上のテストに置き換えるか、一覧から外す

### Medium テスト

- 実際の git repository と偽の provider で `prepare-pr` を実行する。`updated`、再実行の `unchanged`、`blocked` の各条件
  （HEAD の違い、未 commit の変更、追跡していないファイル、設計書なし、条件の変更）を確かめる。`blocked` では `edit_issue` を呼ばず、remote も変わらない
- 更新の失敗を 3 つに分ける: 前のまま（`not_updated`）、更新済みで応答だけ失敗（`updated`）、読み直しも失敗（`unconfirmed`）
- **経路が混在する履歴**: `review-change` の合格の後に版が変わった履歴、同じ版のまま標準に切り替えた履歴、変更前の `final-check` の合格で終わる履歴。どれも
  `blocked` になり、本文も remote も変わらない
- **版の移動**: 実際の bare repository を remote にする。確認の後（本文の更新中）に HEAD が進んでも、push されるのは合格した SHA だけであること。
  remote が先に進んでいる、または push の直後に動いたときは `not_pushed` になること。成功の後に upstream が設定されていること
- `design_dir` を設定した repository で、その場所の設計書を見つける

### Large テスト

- `tests/test_issue_set_pr_note_large_local.py` と同じ形で、代わりの `gh` と実際のプロセスを使う。`criteria` → metadata 付きの `comment` →
  `prepare-pr` を続けて実行し、本文・JSON・終了コード・remote の版を確かめる
- 実際の GitHub API を使うテストは加えない。使う通信（コメントの一覧、本文の取得と更新）は `read-verdicts` と `set-pr-note` が既に使っており、新しい API の契約がない

レビュー役の判断の質は、テストでは確かめられない。Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を比べる。

## 影響ドキュメント

長く残す文書の新設は不要である。技術の選択は変わらず、既存の案内の更新で足りる。`docs/` は日英の両方を更新する。

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | なし | 新しい技術選択がない。ADR 005・008 に従う |
| docs/ARCHITECTURE.md | あり | 工程の図と skill の一覧 |
| docs/dev/development_workflow.md | あり | 工程の並び、設計書の扱い。下の「守る工程」の表を加える |
| docs/dev/workflow_completion_criteria.md | あり | 工程ごとの確認の表、証跡の担当、本文の更新の手順 |
| docs/dev/documentation_update_criteria.md | あり | 確定する工程が `review-code` になる |
| docs/dev/shared_skill_rules.md | あり | marker の metadata、`read-verdicts` の利用元、昇格の手順の削除 |
| docs/dev/workflow-authoring.md、workflow_guide.md、workflow_overview.md | あり | YAML の例、tier の表、工程の並び |
| docs/dev/baseline-check.md、testing-convention.md | あり | 参照している skill の名前 |
| docs/concepts/ai-docs-management.md、ai-driven-strategy.md | あり | 設計書の保管と昇格の説明 |
| docs/cli-guides/github-mode.md | あり | 新しい 2 つのコマンド、`read-verdicts` の説明 |
| docs/reference/ | なし | 設定と Python の規約は変わらない |
| docs/dev/skill-authoring.md | あり | context variable の表 |
| AGENTS.md | あり | skill の表 |
| CHANGELOG.md | あり | `### BREAKING CHANGE` と、新しいコマンド |

`docs/dev/development_workflow.md` に加える「守る工程」の内容:

| 守ること | 工程 |
|----------|------|
| 破壊的操作の制限 | `start`（作業を worktree に分ける）、`pr`（合格した版だけを出す）、`close`（`kaji close` が確認してから merge と削除を行う） |
| 人の承認 | `review-ready`・`design`・`review-design`（未決の、後から変えにくい判断があれば止まる）、`fix-code`・`verify-code`（人の判断が要る指摘で止まる） |
| 完了条件の照合 | `review-code`（すべて）、`verify-code`（分かった未達）、`pr` の `kaji issue prepare-pr`（照合した後の変更の検出と本文の更新）、`close`（完了後の項目の引き継ぎ） |
| 独立したレビュー | `review-design`・`verify-design`、`review-code`・`verify-code`、PR の `review-poll`・`review`・`pr-verify` |

## 参照情報（Primary Sources）

| 情報源 | URL/path | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #800 と方針確認のコメント | https://github.com/apokamo/kaji/issues/800 | 完了条件、重要判断、設計への申し送り 8 項目 |
| 親 Issue #710 | https://github.com/apokamo/kaji/issues/710 | 段階 3 の承認と、差し戻し 5 件の分析 |
| 標準の開発 workflow | `.kaji/wf/official/dev.yaml` | `review-code` と `verify-code` の `PASS` がどちらも `final-check` に進む |
| 今の最終確認 | `.claude/skills/kaji-i-dev-final-check/SKILL.md` | 移す役割の一覧（Step 1.5〜8） |
| 今の PR の作成 | `.claude/skills/kaji-i-pr/SKILL.md` Step 2・3・5 | "If there are uncommitted changes, commit them first." と `git absorb --and-rebase` が、合格の後に版を変えうる |
| 引き継ぎの読み取り | `kaji_harness/close_follow_up.py` の `read_checks`、`_classify`、`_Reader` | 「小見出しの下に残る `- [ ]` は、小見出しの名前によらず引き継ぐ」。見出しを認識できず項目が残れば `FollowUpError` |
| 本文の 1 行だけの更新 | `kaji_harness/commands/issue.py` の `_set_pr_note`、`kaji_harness/providers/context.py` の `set_pr_note_line` | "an exception alone never means \"not updated\""。更新後の本文を読み直して結果を決める |
| marker の文法 | `kaji_harness/providers/markers.py` | metadata の値は `[A-Za-z0-9][A-Za-z0-9._/-]*`。40 文字の SHA と 64 文字の digest を書ける |
| 判定の読み取り規則 | `kaji_harness/verdict_history.py` の `READ_RULES`、`resolve_latest_verdict` | 最新の候補が不正なら、古いものに戻らず失敗にする |
| 版の確認の例 | `.claude/skills/kaji-issue-small-change-review/SKILL.md` Step 5 | "the working tree is clean, HEAD == the verified SHA" を PR の前提にしている |
| 必須の指摘の定義 | `.claude/skills/_shared/review-proportionality.md` § 2 | 完了条件か人の決定に反することは `Must Fix` |
| 検証側の新しい指摘 | `.claude/skills/_shared/rebuttal.md` § 5・§ 6 | 対象外の一覧と、最終確認の差し戻しの規則 |
| 互換と契約の置き場所 | `docs/adr/008-no-backward-compat-layer.md` | 決定 1（互換の層を書かない）、2（CHANGELOG の 3 要素）、3（契約はコードに置く） |
| 未 commit の変更の判定 | `kaji_harness/scripts/baseline_precheck.py` の `_is_dirty` | `git status --porcelain` に出力があれば `dirty_worktree` で止まる |
| context variable | `kaji_harness/prompt.py` の `build_prompt`、`docs/dev/skill-authoring.md` § Context variables injected by the harness | `workflow` を受け取り、`cycle_count` などを定義から求めて prompt に入れている。`--from` で始めても定義は同じ |
| PR の作成と push | `gh pr create --help`（https://cli.github.com/manual/gh_pr_create） | "Use `--head` to explicitly skip any forking or pushing behavior." |
| SHA を指定した push | https://git-scm.com/docs/git-push | `<src>:<dst>` の `<src>` には任意の commit を指定できる。force なしでは fast-forward だけを受け付ける |
| 編集画面の改行コード | https://html.spec.whatwg.org/multipage/form-control-infrastructure.html#multipart-form-data | フォームの送信では、値の CR と LF が CRLF に置き換えられる。CRLF を含む本文の実例: `tests/fixtures/close_follow_up/661-718.json` |
| `exec` 工程 | `docs/dev/workflow-authoring.md` § exec-step | 採らなかった案の前提。workflow の中だけの工程で、`--from` で後の step から始めると実行されない |

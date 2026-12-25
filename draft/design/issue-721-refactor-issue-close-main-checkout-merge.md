# [設計] main checkout の選択・承認証跡の検証・merge と削除を kaji のコマンドに移す

Issue: #721

## 概要

`kaji-issue-close` の決まった処理（bash 534 行）を、新しいコマンド `kaji close merge` / `kaji close cleanup` / `kaji close finish` に移す。
`_shared/skill-tmp-resolve.md` の bash（134 行）は `kaji issue tmp-dir` に移し、main checkout を選ぶ処理をコードの 1 か所にまとめる。

## 背景・目的

### 現状の問題

元に戻せない操作（merge、worktree・branch・一時ディレクトリの削除）と、その安全確認が、agent が値を埋めて実行する bash の中にある。

- main checkout を選ぶ処理が 4 か所にある（`kaji-issue-close` の Step 2・4・5.6 と `skill-tmp-resolve.md`）。
- 承認証跡の条件 I1〜I9 を検証する処理が 2 か所にある（`load_evidence()` と Step 2.5.3 の jq 118 行）。
- 承認済みの SHA、main checkout の場所、branch 名を、agent が前の出力から写して次のブロックに埋める。この形が原因の不具合が 5 件続いた（#524、#537、#593、#602、#608）。
- テストは、skill の文章から bash を抜き出して実行している。

ADR 008 決定 3 は、この種の契約を CLI / harness 層に置くと定めている。

### 改善指標

| 指標 | 変更前 | 目標 |
|---|---|---|
| `kaji-issue-close` の対象の bash | 534 行 | `kaji close` の `merge`・`cleanup`・`finish` の呼び出しだけ |
| main checkout を選ぶ処理（上の 4 か所） | 4 か所 | 1 か所（`select_main_checkout()`） |
| 承認証跡の条件を検証する処理 | 2 か所 | 1 か所（`review_poll_evidence.py`） |
| 承認済みの SHA と main checkout の場所を、agent が写す箇所 | あり | 0 |

## ベースライン計測

基準は `d8376952`。worktree の直下で実行し、実装後にもう一度実行して比べる。

**1. bash のブロックと行数**

```bash
python3 - <<'EOF'
import pathlib, re
for p in (".claude/skills/kaji-issue-close/SKILL.md", ".claude/skills/_shared/skill-tmp-resolve.md"):
    blocks, cur = [], None
    for no, line in enumerate(pathlib.Path(p).read_text(encoding="utf-8").split("\n"), 1):
        m = re.match(r"^\s*```(\w*)", line)
        if m and cur is None:
            cur = [m.group(1), no, 0]
        elif m and m.group(1) == "":
            blocks.append(cur)
            cur = None
        elif cur:
            cur[2] += 1
    sh = [b for b in blocks if b[0] in ("bash", "sh")]
    print(p, len(sh), sum(b[2] for b in sh), sh)
EOF
```

| ファイル | ブロック | 行 | うち対象 |
|---|---|---|---|
| `kaji-issue-close/SKILL.md`（全 1,370 行） | 25 | 701 | 534（Step 2・2.1: 72、2.5: 154、3: 5、4: 64、4.5〜5.5.1: 40、5.6: 199） |
| `_shared/skill-tmp-resolve.md`（全 206 行） | 1 | 134 | 134 |

残りの 167 行は、follow-up への引き継ぎ 144 行、Step 1 の 1 行、完了コメント 22 行である。

**2. main checkout を選ぶ処理**

```bash
grep -rnE 'worktree list --porcelain -z' .claude/skills
```

コードの行は 4 行（`SKILL.md:481`・`:874`・`:1080`、`skill-tmp-resolve.md:70`）。目標は 0 行。

**3. 既存のテストとカバレッジ**

```bash
pytest -q tests/test_issue_close*.py tests/test_skill_tmp_paths.py tests/test_review_poll_evidence.py \
  tests/test_resolve_main_worktree.py tests/test_watch_labels_compute.py tests/test_resolve_verdict*.py \
  --cov=kaji_harness.review_poll_evidence --cov=kaji_harness.providers._worktree \
  --cov=kaji_harness.artifact_verdict
```

935 件すべて成功。カバレッジは `review_poll_evidence.py` 99%、`artifact_verdict.py` 99%、`providers/_worktree.py` 97%。

## インターフェース

既存のコマンドの引数・出力・終了コードと、`close` の verdict（`PASS`・`ABORT`）は原則変えない。例外は `kaji issue resolve-verdict` の破損した記録の扱いだけで、下の「現行と異なる点」に示す。次のコマンドを追加する。

### 全体の流れ

```text
kaji close merge    開始場所の確認 → main checkout の選択 → 対象の PR の特定 → 承認の照合 → merge
kaji close cleanup  worktree の削除 → branch の削除 → 続きの実行環境の固定 → main の更新
（agent）           follow-up への引き継ぎ
kaji close finish   引き継ぎの確認 → Issue の close → state:done → 一時ディレクトリの削除
（agent）           完了コメントと verdict
```

操作の順序は現行と同じである。main の更新より後のコマンドは、`cleanup` が用意する起動スクリプトから実行する（「方針」4）。

### 入力

```text
kaji close merge   <issue_id> (--current-verdict-path PATH | --manual)
kaji close cleanup <issue_id> --pr <pr_number>
kaji close mark-follow-up <follow_up_issue_id>
kaji close mark-done <issue_id>        # state:done の付与に失敗したときの再実行だけに使う
kaji close finish  <issue_id> --pr <pr_number> (--current-verdict-path PATH | --manual) --follow-up (none | <follow_up_issue_id>)

kaji issue tmp-dir <issue_id>
```

- `--current-verdict-path`: harness が渡す `[verdict_path]`。`--manual`: 手動の起動。どちらか一方が必須で、省略時の既定はない。指定を忘れたときに、照合なしの merge へ進ませないためである。
- 環境変数 `KAJI_VERDICT_CONTRACT`（runner が agent の step にだけ渡す）とも突き合わせる。設定されているのに `--manual` を指定した場合と、契約の `verdict_path` と指定した path が違う場合は、入力の誤りとして止める。
- `--pr`: `merge` が出力した PR の番号。`cleanup` と `finish` は、branch 名で PR を探し直さない。
- `--follow-up`: 引き継ぎの結果。agent が必ず申告する。
- `finish`・`mark-follow-up`・`mark-done` は、`cleanup` が用意した起動スクリプトから呼ばれなければ、終了コード 2 で止まる。
- branch 名と worktree の場所は、引数で受け取らない。Issue 本文の先頭の NOTE（現行の Step 1 と同じ情報源）から読む。
- default branch と remote の名前は、`kaji` の設定から読む。

### 出力

`kaji close *` は、標準出力に JSON を 1 行出す。標準エラーには、副作用が 1 つ終わるたびに 1 行出す。途中で強制終了しても、どこまで進んだかが残る。

```json
{"issue": "721", "pr": 730, "phase": "cleanup", "outcome": "stopped",
 "results": {"pr_merge_result": "merged"},
 "reason": "expected exactly one checkout of main, found 2",
 "resume": "Fix the cause, then resume from: kaji close cleanup 721 --pr 730 (do not run kaji close merge again)"}
```

| フィールド | 内容 |
|---|---|
| `pr` | 対象の PR の番号。後の段階の `--pr` に渡す |
| `next_kaji` | `cleanup` が終わったときだけ。起動スクリプトの絶対パス |
| `outcome` | `done` または `stopped` |
| `results` | 終わった項目と、失敗した項目を入れる。まだ始めていない項目は入れない。キーと値は、現行の skill が記録する変数（`worktree_result`、`tmp_cleanup_result` など）と同じにし、完了コメントの表へそのまま写せるようにする |
| `mark_done_exit_code` | `state:done` の付与に失敗したときだけ。`watch_labels` と同じ 2 か 3 |
| `reason` | 止まった理由。`done` では `null` |
| `resume` | 止まったときの続け方。`done` では `null` |

| 終了コード | 意味 | skill の扱い |
|---|---|---|
| 0 | その段階が終わった。削除を見送った場合も 0 で、`results` に理由が入る | 次へ進む |
| 1 | 安全確認か操作の失敗で止まった（`outcome: stopped`） | `ABORT`。それより後の操作をしない |
| 2 | 引数か設定の誤り。副作用も JSON もない | `ABORT` |

想定外の例外も 0 以外で終わる。skill は「0 以外は `ABORT`」だけで判断できる。

`kaji close mark-follow-up` と `mark-done` の出力と終了コードは、`watch_labels` の同名の操作と同じにする（0・2・3）。
`kaji issue tmp-dir` は、絶対パスを 1 行出す。決められないときは、標準出力を空にし、理由を標準エラーに出して 0 以外で終わる。

### 止まる条件と、見送る条件

この表がコマンドの契約になる。

| 段階 | 条件 | 動作 |
|---|---|---|
| merge | main checkout を 1 つに決められない、または実行場所が main checkout ではない | 止まる。merge しない |
| merge | 承認証跡がない・壊れている・I1〜I9 に反する。`review-poll` の判定が marker から見つかる、または `verdict.yaml` を使えない。復旧元が読めない、復旧履歴が記録された最初の run に届かない、または step・attempt が壊れていて、`review-poll` を実行したかどうかを判断できない | 止まる。merge しない |
| merge | 照合が必要な経路で、現在の PR の番号・URL・head・状態（`OPEN`）が証跡と一致しない | 止まる。merge しない |
| merge | 対象の PR を 1 つに決められない（「方針」3） | 止まる。merge しない |
| merge | GitHub が merge を拒否した、または merge 後の状態が `MERGED` にならない | 止まる。merge をやり直さない |
| cleanup | `--pr` の PR が `MERGED` でない、head の branch が NOTE と違う、または同じ branch に `OPEN` の PR がある | 止まる。何も削除しない |
| cleanup | main checkout を 1 つに決められない、または実行場所が main checkout ではない | 止まる。何も削除しない |
| cleanup | 対象の worktree が別の repository のもの、worktree の最上位でない、または NOTE の branch を checkout していない | 止まる。何も削除しない |
| cleanup | local の branch が remote の default branch に取り込まれていない、または確認できない | **見送る**。remote の branch の確認・削除は続ける |
| cleanup | remote の branch を削除できない | 結果に `delete failed (manual action needed)` を記録して続ける |
| cleanup | 起動スクリプトを用意できない（置き場所が `tmp/kaji/<issue_id>/` の中になる場合を含む）、または main の更新に失敗した | 止まる。引き継ぎに進まない |
| finish | `--pr` の PR が `MERGED` でない、または引き継ぎが終わっていない（下の「引き継ぎの確認」） | 止まる。Issue を close しない |
| finish | Issue の close に失敗した | 止まる。`state:done` を付けず、一時ディレクトリも削除しない |
| finish | `state:done` の付与に失敗した | 止まる。一時ディレクトリを削除しない。完了コメントも投稿しない |
| finish | 一時ディレクトリの安全条件が成り立たない（途中の階層が symlink、main checkout を 1 つに決められないなど） | **見送る**。何も削除せず、終了コード 0 で終わる |
| finish | 実行中の attempt のディレクトリと、対象の Issue の外 | 削除しない。対象の Issue の残りは削除する |

### 使用例

harness から起動したとき:

```bash
kaji close merge 721 --current-verdict-path /abs/…/steps/close/attempt-001/verdict.yaml   # "pr": 730
kaji close cleanup 721 --pr 730                                                          # "next_kaji": "/abs/…/kaji"
# ここから先は、next_kaji の値を使う
# follow-up への引き継ぎ（agent。引き継いだ先が #731 だった場合）
"/abs/…/kaji" close mark-follow-up 731
"/abs/…/kaji" close finish 721 --pr 730 --current-verdict-path /abs/…/verdict.yaml --follow-up 731
"/abs/…/kaji" issue comment 721 --verdict-step close --verdict-status PASS --body-file - <<'EOF'
…
EOF
"/abs/…/kaji" verdict publish --status=PASS …
```

手動で起動したときは、`--current-verdict-path` の代わりに `--manual` を指定し、最後の `verdict publish` を行わない。

## 制約・前提条件

- 止まる条件を緩めない（#710 の完了条件）。
- 承認証跡の書式と、条件 I1〜I9 は変えない。
- follow-up への引き継ぎ（抜き出し、起票、marker）は agent に残す。変えるのは、main checkout の場所の受け取り方と、呼び出す `kaji` だけにする。
- `.venv` は main の環境への symlink で、`kaji` は main checkout のコードで動く。main の更新の前後で、動くコードが変わる。
- Git 2.36 以降が必要（`git worktree list -z`）。現行の skill と同じ。
- 新しいコマンドの処理は application 層に、引数の解釈は command 層に置く（`tests/test_layer_imports.py`、ADR 009）。
- 互換の層は作らない（ADR 008）。

## 変更スコープ

| 種別 | 対象 |
|---|---|
| 追加 | `kaji_harness/issue_close.py`（3 段階の処理）、`kaji_harness/issue_tmp.py`（一時ディレクトリの解決と削除）、`kaji_harness/commands/close.py` |
| 変更 | `kaji_harness/providers/_worktree.py`、`providers/github.py`、`providers/context.py`（NOTE の読み取り）、`errors.py`、`verdict_history.py`、`scripts/watch_labels.py`、`commands/`（`parser.py`・`main.py`・`issue.py`） |
| skill | `kaji-issue-close/SKILL.md`、`_shared/skill-tmp-resolve.md` |
| テスト・文書 | 「テスト戦略」「影響ドキュメント」のとおり |

含めない: 引き継ぎのコード化、証跡の書式の変更、`close` を agent なしの step にすること、marker を読む処理（#720）。

## 方針

### 1. main checkout の選択

`providers/_worktree.py` に `select_main_checkout(start_dir, default_branch)` を置く。現行の Step 2 の条件をすべて持つ。

1. `git check-ref-format "refs/heads/<name>"` を通る名前である
2. `git worktree list --porcelain -z` が成功する
3. その branch を checkout した worktree が、ちょうど 1 つある
4. その登録が prunable でない
5. path が、解決の前後とも絶対パスで、改行と `'` を含まない
6. 実行場所と同じ repository の worktree の最上位で、その branch を checkout している

git の出力はバイト列で受け取り、改行などを含む path を取り違えない。

同じファイルに既にある `resolve_main_worktree()` は使わない。複数あるときに警告して先頭を選び、4〜6 を確かめないため、置き換えると止まる条件が緩む。こちらは artifacts の置き場所などを探す用途で、動作を変えない。改善指標の 4 か所にも含まれない。2 つの違いは docstring に書く。

`merge` と `cleanup` は、実行のたびに自分で選び直す。`cleanup` は、選んだ場所を起動スクリプトに書き込む。後のコマンドはそこから受け取るので、agent は場所を運ばない。引き継ぎの bash は、先頭の `MAIN_REPO='[main_repo]'` と `cd` の 2 行をやめ、`kaji` を起動スクリプトに置き換える。
現行の Step 2.1 の確認（後の Bash が main checkout から始まるか）は、`merge` と `cleanup` が自分の実行場所を確かめて行う。skill には、コマンドの前に `cd` を付けないと書く。付けると、この確認の意味がなくなる。

### 2. 承認の照合と merge

`merge` は、経路を次のように決める。現行の Step 2.5.1 と同じ分類である。

| 条件 | 経路 |
|---|---|
| `--manual` | 照合しない（起動した人が承認者） |
| harness、`review-poll` の最新の attempt が `PASS` | 照合する |
| harness、`PASS` 以外、または attempt がない | 照合しない（`review`・`pr-verify` の経路） |
| marker から見つかる、または artifact を使えない | 止まる |

- `resolve_latest_verdict()` は、今は command 層にある。application 層から使えるように `verdict_history.py` へ移す。正常な記録での `kaji issue resolve-verdict` の動作は変えない。破損した記録の終了コードの例外は「現行と異なる点」のとおり。
- 証跡は `load_evidence()` だけで検証する。
- 照合する経路では、必ず `--match-head-commit <証跡の SHA>` を付けて merge する。照合なしに切り替える分岐を作らない。
- merge は、branch 名ではなく PR の番号で行う。
- PR の状態は、merge の前と後の両方で GitHub から読む。`gh pr merge` は、merge queue に入れただけでも成功として終わるため、`MERGED` を確かめてから先へ進む。反映の遅れに備え、後の読み取りは最大 5 回、1 秒おきに行う。
- 応答は Pydantic の strict な model で検証する。

### 3. 対象の PR の特定と、続きからの実行

**対象の PR**: `merge` は、branch 名に一致する同じ repository の PR を、状態を問わず一覧で取得する。`gh pr view <branch>` は `OPEN` を優先するため使わない。branch が再利用されていると、merge 済みの PR の代わりに、別の PR を選ぶからである。

NOTE の PR の行（`kaji issue set-pr-note` が書く）が指す PR が `OPEN` か `MERGED` なら、それを対象にする。指す PR がないか、`CLOSED` なら、一覧から次のように決める。

| 一覧の状態 | 動作 |
|---|---|
| `OPEN` が 1 つ、`MERGED` なし | それを対象にする |
| `MERGED` が 1 つ、`OPEN` なし | 対象は merge 済み |
| それ以外（`OPEN` と `MERGED` の両方、複数、なし） | 止まる |

NOTE の PR が `MERGED` で、ほかに `OPEN` の PR がある場合も止まる。新しい PR が正しい対象なら、人が `kaji issue set-pr-note` で指定し直す。

対象が merge 済みなら、どの経路でも merge を呼ばない。照合しない経路では `already merged` を記録して 0 で終わる。照合する経路では、今と同じく状態の不一致で止まる。

**続きからの実行**: 状態ファイルは作らない。merge の後の続きは、`merge` を通らずに `cleanup --pr <番号>` から始める。現行の「Step 4 から再開し、Step 3 を実行しない」と同じである。

| 止まった時点 | `resume` |
|---|---|
| merge の前 | 理由ごとの直し方。harness の経路では、どの理由でも `kaji run <workflow> <id> --from review-poll`。`--from close` と手動での実行は案内しない（承認の照合を避ける道になるため。新しい run からは、止まった run の承認が見えない） |
| merge を呼んだが、結果を確かめられない | PR の番号と、GitHub で状態を確かめる手順。`MERGED` なら `cleanup` から始める |
| `cleanup` の途中 | `kaji close cleanup <id> --pr <番号>` から始める |
| 引き継ぎか `finish` の途中（`state:done` の失敗を除く） | 同じ起動スクリプトで、引き継ぎの確認と `finish` を続ける。スクリプトが残っていなければ `cleanup --pr <番号>` から始める。人が続けるときは `--manual` を指定する |
| `state:done` の付与の失敗 | `"<起動スクリプトの絶対パス>" close mark-done <id>` だけを再実行する。Issue は close 済みなので、ほかの操作をやり直さない。更新後の `kaji_harness` が import できなくても動く |

`cleanup` と `finish` の操作は、どれも繰り返せる。

- worktree の path がなく、その path も branch も worktree の一覧になければ、`already removed` とする。一覧に残っていれば止まる。
- branch がなければ `confirmed absent` とする。
- 引き継ぎは、既存の marker で再利用する。
- close 済みの Issue は、close 済みとして扱う。

skill には、`resume` を示されて続ける場合の入口として、「`merge` を呼ばず、`resume` の示す段階から始める」と書く。その案内を使わずに最初から起動しても、NOTE の PR を人が指定し直さない限り、上の規則により、merge をやり直すことも、別の PR を merge することもない。

`state:done` の失敗では、`results` に `issue_close_result` と `watch_labels_result: failed (rerun needed)` を、`mark_done_exit_code` に元の終了コードを入れる。`finish` 自身の終了コードは 1 である。skill は現行と同じく、完了コメントを投稿せず、この 2 つの値と再実行のコマンドを `ABORT` の verdict に書く。

### 4. main の更新で kaji のコードが変わる場合

順序は現行のまま、「main の更新 → 引き継ぎ → Issue の close」とする。更新に失敗したら、follow-up の起票も marker の書き込みも始まらない。

更新の後も、更新前の `kaji` を最後まで使う。`cleanup` は、main を更新する直前に、次のものを、新しいディレクトリに置く（場所は下の「置き場所」）。

- 実行中の `kaji_harness` の写し（約 2 MB）
- 更新前の `.kaji/config.toml` と `config.local.toml` の写し
- 起動スクリプト `kaji`。写しの場所を作業ディレクトリにし、写しを import root として CLI を起動する（`self_command.py` の bootstrap を使う）。main checkout の場所も渡す。作業ディレクトリが変わるため、file の引数は絶対パスで渡す（skill は既に `[skill_tmp_dir]` の絶対パスを使っている）

用意できたら、更新の前に、起動スクリプトから `kaji --version` を実行して動くことを確かめる。

後のコマンドは、引き継ぎで使う `kaji issue …`、`mark-follow-up`、`finish`、`mark-done` の再実行、完了コメント、`kaji verdict publish` まで、すべてこのスクリプトから呼ぶ。skill の文章とコードの版がそろい、更新後のコードが import できなくても、設定の書式が変わっても、完了コメントと verdict の公開まで進む。外部の package は main の更新では変わらない。

`self_command.py` の仕組みだけでは足りない。import する場所を固定するもので、その場所のファイルが書き換わるためである。

**更新後の設定に従うもの**: ラベルの処理だけは、main checkout の更新後の `.kaji/config.toml` を見る。`[watch]` の表があるかだけを TOML として読むので、ほかの設定の書式が変わっても影響を受けない。親の `state:done` と、follow-up の `state:needs-maintainer` の両方に使う。

| 更新後の `[watch]` | 動作 |
|---|---|
| ある（更新で追加された場合を含む） | ラベルの前提を確かめて付ける |
| ない（更新で削除された場合を含む） | 前提も確かめず、`skipped (no [watch])` とする |
| 表でない、または TOML として読めない | 終了コード 2 の失敗 |

ラベルの処理は `scripts/watch_labels.py` から関数として切り出して共用する。`python -m kaji_harness.scripts.watch_labels` の動作は変えない。

**置き場所**: main checkout から見た `artifacts_dir` の下の `<issue_id>/close-kaji/<ランダムな名前>/` に置く。`tmp/kaji/<issue_id>/` には置かない。harness で始めて手動で続けると、`KAJI_TMP_DIR` がないため、`finish` は前の attempt のものも含めて Issue の一時ディレクトリをすべて削除する。その後も、完了コメントの投稿と `mark-done` の再実行に起動スクリプトが必要だからである。

- どの段階も、この写しを削除しない。時間をおいた再実行にも使える。1 回の `close` で約 2 MB 残り、不要になれば run の記録と一緒に人が消す。
- 設定の写しを含むため、所有者だけが読める権限で作る。
- `artifacts_dir` の設定により、置き場所の物理パスが `tmp/kaji/<issue_id>/` の中になる場合は、main を更新する前に止まる。

runner は `close` を始める前に起動した process で、verdict を読む処理も読み込み済みである。この設計では変えず、完了を受け取れることをテストで確かめる。

この Issue 自身の `close` は、変更前の skill の手順で進み、途中でコードと `skill-tmp-resolve.md` が新しくなる。そこで、旧手順が使う `watch_labels` と既存のコマンドを残す。`skill-tmp-resolve.md` も「sh のブロックが 1 つ」の形を保ち、旧手順どおりに前へ `cd` の行を足しても動くようにする。

### 5. worktree と branch の削除

- worktree の場所は、main checkout の親と NOTE の名前から決める。NOTE の値は、`kaji issue start` が書く形（`<prefix>/<issue_id>` と `…-<prefix>-<issue_id>`）と一致しなければ、merge の前に止まる。別の Issue の worktree を消さないためである。
- 削除は `git worktree remove` で行い、`--force` は付けない。
- 削除の前に、その worktree が NOTE の branch を checkout していることを、worktree の一覧で確かめる。
- branch は、remote の default branch の現在の head（`git ls-remote`）を取得し、`merge-base --is-ancestor` で取り込みを確かめる。追跡参照は、refspec によって古いままのことがあるため使わない。local と remote を別々に扱い、確かめられなければ local の削除を見送る。

### 6. 引き継ぎの確認

`finish` は、Issue を close する前に親の本文を読み直す。

- `--follow-up <id>`: 本文に marker だけの行がちょうど 1 つあり、その ID が一致する。
- `--follow-up none`: `Post-workflow checks` / `ワークフロー完了後の確認項目` の節に、`- [ ]` の項目がない。

引き継ぎの判断は、今と同じく agent が行う。この確認は、申告と本文の食い違いを見つける歯止めである。確かめるのは、output-language.md § 5 の英語と日本語の見出しだけで、ほかの言語の見出しは agent の判断だけで守る。

### 7. 一時ディレクトリ

`issue_tmp.py` に、`skill-tmp-resolve.md` の解決処理と Step 5.6 の削除処理を移す。

- 解決: `KAJI_TMP_DIR` があれば、その物理パスを返す（main checkout は選ばない）。なければ `select_main_checkout()` の下に `manual-XXXXXX` を作る。
- 削除: 直前に `select_main_checkout()` で選び直す。`tmp`・`tmp/kaji`・`tmp/kaji/<id>` が実ディレクトリかを確かめ、symlink の先はたどらない。harness 経由で `KAJI_TMP_DIR` がなければ見送る。結果の文字列は現行の `TMP_CLEANUP_RESULT` と同じにする。

`finish` が main checkout を選び直すのは、一時ディレクトリを削除するときだけである。`cleanup` の後に checkout が増えた場合は、現行と同じく Issue の close を続け、一時ディレクトリの削除だけを見送る。

### 現行と異なる点

| 違い | 理由 |
|---|---|
| `kaji issue resolve-verdict` は、step が空、最新 attempt が壊れている、復旧履歴が記録された root に届かない・root が食い違う場合、過去の判定を返す終了コード 0 から 4 に変わる | 実行の有無が不明なときに古い承認を使わないため。Issue 本文「重要判断」で許容した例外。空の step は保守者の承認（2026-12-25）、ほかは同じ安全上の理由による変更可能な AI の仮定。正常な記録の結果は変わらない |
| main の更新の後も、更新前の `kaji` を使う | 「4.」のとおり。操作の順序と、`[watch]` を更新後の設定で判断する点は現行と同じ |
| 対象の PR を 1 つに決められないと止まる。merge の後に同じ branch の `OPEN` の PR があると、`cleanup` が止まる | 別の PR を merge しないため。remote の branch の削除で、その PR を閉じないため |
| `state:done` の失敗で案内する再実行のコマンドが、`python -m …` から `"<起動スクリプト>" close mark-done <id>` に変わる | 更新後のコードが import できないと、`python -m …` は起動できないため。付けるラベルと終了コードは同じ。`python -m …` も残す |
| `artifacts_dir` に、`kaji` の写しが残る | 「4.」の「置き場所」のとおり |
| worktree が既にないとき、止まらずに進む | 続きから実行できるようにするため。path か branch の登録が残っていれば止まる |
| merge の後に `MERGED` を確かめ、`cleanup` と `finish` も確かめる | コマンドを分けると、順序を飛ばして呼べるようになるため。通常の経路の結果は変わらない |
| NOTE が標準の形でないと止まる | 現行の手順も、この形を前提に path を組み立てている |
| 引き継ぎの申告と本文の食い違いで止まる | 完了条件「引き継ぎが終わっていない → close しない」を、コードでも守るため |
| 証跡の JSON の先頭に BOM がある、または整数が `1.0` と書かれていると拒否する | jq は BOM を受理する。producer はどちらも書かない。厳しくなる向きの差だけである |

### 移行の手順

1. 比較用の正解データを固定する（「テスト戦略」の bridging test）。
2. `select_main_checkout()` と `issue_tmp.py` を作り、`kaji issue tmp-dir` を足す。
3. `kaji close merge`、`cleanup`、`finish` の順に作る。
4. skill をコマンドの呼び出しに置き換え、bash を実行していたテストを、コマンドのテストに置き換える。
5. 文書と CHANGELOG を更新し、ベースラインを測り直す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 安全確認の扱い | 止まる条件を緩めない | #710 の完了条件、Issue 本文「重要判断」 | 「止まる条件と、見送る条件」の表。緩い `resolve_main_worktree()` を使わない |
| 動作と公開の interface | 既存のコマンドと `close` の verdict を原則変えない。破損した記録の `resolve-verdict` の終了コードだけを例外とする | Issue 本文「対象スコープの明示」「重要判断」 | 例外の範囲と判断の出典は「現行と異なる点」に挙げた |
| 引き継ぎの扱い | agent に残し、main checkout の場所の受け取り方だけを変える | Issue 本文「含めない」 | 起動スクリプトが場所を持つ |
| コマンドの形 | `merge`・`cleanup`・`finish` の 3 つに分ける | AI の仮定。Issue 本文が設計に委ね、「後から変えられる」としている。元に戻せない操作の区切りと、続きを始める位置が一致する。`review-design` で確かめる | 名前は `kaji close <段階>`。`kaji issue close` は `gh` への転送で既に使っている |
| main の更新の順序と `[watch]` の判断 | 現行の順序を保ち、更新後の `[watch]` に従う | Issue 本文「動作の変更: しない」、現行の Step 5 → 5.4 → 5.5.1 | `cleanup` の最後で更新する。`[watch]` の有無だけを更新後のファイルから読む |
| 更新後に使うコード | 更新前の `kaji` の写しを使う | AI の仮定。完了条件「コードが変わっても最後まで進む」を満たすため。写しがないと、更新後のコードが壊れたときに完了コメントも verdict も出せない。置き場所は、`finish` が削除しない `artifacts_dir` にする。後から変えられる。`verify-design` と、更新でコードが壊れるテストで確かめる | 「4.」のとおり |
| 対象の PR | 番号で固定し、決められなければ止める | AI の仮定。完了条件「続きから実行しても、merge をやり直さない」を満たすため。後から変えられる。`verify-design` と branch の再利用のテストで確かめる | 「3.」のとおり |
| 続きからの実行 | 状態ファイルを作らず、現在の状態から判断する | AI の仮定。記録と実際の食い違いが起きない。`review-code` と中断のテストで確かめる | 「3.」のとおり |
| 経路の指定 | `--current-verdict-path` か `--manual` を必須にし、環境変数と突き合わせる | AI の仮定。現行の「`[verdict_path]` の有無で決める」規則を、忘れたときに止まる形にした。`review-code` で確かめる | 既定値を置かない |
| `finish` での引き継ぎの確認 | 申告と本文を照合する | AI の仮定。完了条件を守る場所をコードに持たせるため。引き継ぎの処理は移していない。`review-design` で確かめる | 見出しは英語と日本語だけ |

未決の one-way door はない。Issue 本文の未決は「コマンドの形」だけで、設計で決めるよう委ねられている。

## テスト戦略

### 変更タイプ

実行時コードの変更。既存の bash のテストは、置き換える前の動作の safety net として使う。

### bridging test（動作が変わらないことの保証）

- **承認証跡**: `d8376952` の `tests/test_issue_close_evidence_jq.py` にある例（v2・v3 の受理と拒否、撤去した v1、未知の版）を、同じ commit の Step 2.5.3 の jq で判定し、合否を正解データとして `tests/fixtures/` に固定する。新しい処理の合否が、全件でこれと一致することを確かめる。例の数が減ったら失敗させる。
- **場合分けの引き継ぎ**: 以前のテストが確かめていた場合分けを、下の表のとおり残す。実装の報告に、旧テストごとの移し先を書く。

| 以前のテスト | 残す場合分け | 移し先 |
|---|---|---|
| `test_issue_close_main_repo.py` | checkout が 0・複数、一覧の失敗、prunable、改行・`'`・制御文字を含む path、symlink、別 repository、特殊な branch 名、開始場所 | `select_main_checkout()` と `merge`・`cleanup` |
| `test_issue_close_evidence_jq.py` | 上の bridging test | 証跡の検証 |
| `test_issue_close_reviewed_sha.py`、`test_issue_close_approval_route.py` | SHA を必ず渡す、照合なしに切り替えない、経路の分類、`reviewDecision` を使わない | `merge` |
| `test_issue_close_tmp_cleanup.py`、`test_skill_tmp_paths.py` の解決処理 | 見送りの全条件、実行中の attempt の保護、一部だけの失敗 | `issue_tmp.py` |
| `test_issue_close_watch_labels_result.py`、`test_watch_skills.py`、`test_skill_remote_placeholder.py` | ラベルの結果の記録、失敗時の終了コード 2・3 と再実行の案内、失敗時に完了コメントを投稿しない、remote 名を固定しない | `finish` の結果、skill の `ABORT` の手順、設定した remote 名での実行 |

here-document の終端や NUL の置き換えなど、値を bash に埋め込むための規則だけを確かめるテストは、規則ごとなくなる。そこで守っていた「不正な branch 名を拒否する」動作は、`select_main_checkout()` のテストに残す。`test_issue_close_follow_up_id.py` は残し、main checkout の受け取り方だけを合わせる。

#### Small テスト

- 対象の PR の決定（NOTE の有無と状態、一覧の `OPEN`・`MERGED`・`CLOSED` の組み合わせ、fork の同名 branch）
- `[watch]` の有無の読み取り（ほかの設定が古いコードでは読めない場合、表でない場合を含む）
- 経路の判定（引数、環境変数、`review-poll` の判定の組み合わせ）
- PR と証跡の照合（番号・URL・head・状態を 1 つずつ変える）
- NOTE の読み取り（標準の形、別の Issue、重複、CRLF）
- 引き継ぎの確認（marker の数と ID、未完了の項目、CR、コードブロックの中の見出し）
- 出力の JSON と終了コード、`resume` の文（merge の前に止まったとき、手動の実行を案内しない）

#### Medium テスト

実際の Git repository（bare の layout を含む）と、`gh` の代役を使う。

- 上の表の、選択・削除・一時ディレクトリの場合分け
- 止まる条件ごとに、それより後の操作が 1 つも呼ばれないこと（`gh` と `git` の呼び出しの記録で確かめる）
- 見送る条件ごとに、残りの処理が続き、終了コードが 0 であること
- 各操作の直後で失敗させ、`resume` のとおりに続けると最後まで進むこと。merge の呼び出しは通算 1 回であること
- merge の後に、同じ branch 名で新しい `OPEN` の PR を作り、`cleanup` からの再開と、最初からの起動（harness・手動）を行う。どれも新しい PR を merge せず、remote の branch も削除しないこと。NOTE に PR の行がない場合も確かめる
- main の更新に失敗したとき、follow-up の起票、marker、ラベルの書き込みが 1 つもないこと
- 更新で `[watch]` を追加した場合と削除した場合に、親と follow-up のラベルが更新後の宣言に従うこと
- `state:done` の付与が 2 と 3 で失敗したとき、結果・元の終了コード・再実行のコマンドが出て、一時ディレクトリが残ること。そのコマンドだけでラベルが付くこと
- 写しの置き場所が `tmp/kaji/<issue_id>/` の中になる設定（symlink を含む）では、main を更新せずに止まること
- merge が成功を返しても、状態が `OPEN` のままなら止まること（merge queue）
- `cleanup` の後に main checkout を 2 つにした `finish`（close は進み、一時ディレクトリだけを見送る）

#### Large テスト

- **large_local**: `kaji` を別 process で起動し、harness の経路と手動の経路を、`merge` から `finish` まで通す。remote はローカルの bare repository、`gh` は代役にする。
- **large_local**: main の更新で、`kaji_harness` が import できなくなり、設定も更新前のコードで読めなくなる repository を作る。引き継ぎ、`finish`、完了コメント、`verdict publish` まで、起動スクリプトで進むこと。手動の経路では、一時ディレクトリを削除した後に完了コメントを投稿できること。
- **large_local**: harness で始めて手動で続ける。`KAJI_TMP_DIR` を設定して `cleanup` まで進め、引き継ぎの途中で止める。`KAJI_*` の環境変数がない状態で、同じ起動スクリプトから引き継ぎ、`finish --manual`、完了コメントを実行する。前の attempt を含む `tmp/kaji/<issue_id>/` が削除され、その後に完了コメントを投稿できること。
- **large_local**: main の更新で `kaji_harness` が import できなくなった状態で、ラベルの付与を 2 と 3 で失敗させる。原因を直した後、`resume` のコマンドをそのまま実行すると、ラベルだけが付くこと。close・削除・コメントは呼ばれないこと。harness と手動の両方で確かめる。
- **large_local**: import できなくなる更新を、agent の代役を使った `kaji run` の `close` step の中で行い、runner が verdict を受け取って `PASS` で終わること。
- **large_forge**: merge 済みの PR を読み取り、応答の model が実際の GitHub の応答を受理すること（読み取りだけ）。

実際の PR の merge はテストに含めない。元に戻せない操作であり、Issue の「ワークフロー完了後の確認項目」に実案件 3 件の確認がある。

### 変更固有の検証

- `make check`、`make verify-docs`
- ベースラインの 3 つの計測を、もう一度実行して比べる

### 長時間 acceptance の配置

該当なし。acceptance は pytest だけで、外部の agent を含む dogfooding はない。`kaji run` を使うテストは、代役の agent による `close` step 1 つだけで、数秒で終わる見込みである。関連する既存の 935 件は約 5 秒で終わり、`implement` の timeout（6000 秒）の 25% を大きく下回る。実案件での確認は、Issue で既にワークフロー完了後へ分けられている。

## 影響ドキュメント

英語版と日本語版があるものは、両方を更新する。

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/cli-guides/issue-close.md（新規、`.ja.md` も） | あり | コマンドの契約と、止まる条件・見送る条件がどこで守られるかの正本。`docs/README.md` からリンクする |
| docs/ARCHITECTURE.md | あり | 承認証跡の consumer（jq → `load_evidence()`）と、一時ディレクトリの削除の正本の場所 |
| docs/dev/skill-authoring.md | あり | 一時ディレクトリの解決を `kaji issue tmp-dir` に変える |
| docs/dev/workflow_completion_criteria.md | あり | `finish` が引き継ぎの申告と本文を照合することを足す |
| docs/guides/git-worktree.md | あり | `close` の処理の順序 |
| docs/cli-guides/watch.md | あり | `mark-done` の呼び出し元と、失敗したときの再実行のコマンド |
| docs/reference/configuration.md | あり | `[watch]` の節の、`close` のラベル処理の説明 |
| CHANGELOG.md | あり | 新しい skill には、新しいコマンドを持つ `kaji` が必要なことを書く |
| docs/adr/ | なし | ADR 008 決定 3 の適用で、新しい技術の選択はない |
| AGENTS.md | なし | 規約と skill の名前は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #721、親 Issue #710 | https://github.com/apokamo/kaji/issues/721 、https://github.com/apokamo/kaji/issues/710 | 完了条件と範囲。#710「破壊的操作の制限…が、変更後もそれぞれどこで守られるかを `docs/` から確認できる」 |
| ADR 008 | `docs/adr/008-no-backward-compat-layer.md` | 決定 3「スキルを跨ぐ契約は SKILL.md の散文ではなく CLI / harness 層（コード）に置く」 |
| 現行の手順 | `.claude/skills/kaji-issue-close/SKILL.md`（`d8376952`）Step 2〜5.6 | 止まる条件、見送る条件、結果の文字列の正本。Step 4.5「Local and remote deletion run independently」、Step 5.6「A failed or skipped deletion does **not ABORT** the whole close」 |
| 一時ディレクトリの解決 | `.claude/skills/_shared/skill-tmp-resolve.md` | 「Through the harness (`KAJI_TMP_DIR` is set), the main checkout is not selected」 |
| 承認証跡 | `kaji_harness/review_poll_evidence.py`、`docs/ARCHITECTURE.md` § review-poll approval evidence | `load_evidence()` は v2 と v3 だけを受理し、I1〜I9 を検証する。文書は「Missing or mismatched evidence is not filled in from the current state of the PR; it stops」と定める |
| 既存の選択処理 | `kaji_harness/providers/_worktree.py:39` | 複数あるとき `warning: multiple worktrees checking out …; using …` を出して先頭を返す。安全確認には使えない |
| 起動の仕組み | `kaji_harness/self_command.py` | import root を固定して子を起動する。ファイルの書き換えからは守らない。設計時に、写しから `kaji issue view`・`read-verdicts`・`verdict publish --help` が動くことを確かめた |
| ラベルの処理 | `kaji_harness/scripts/watch_labels.py`、`tests/test_issue_close_watch_labels_result.py` | `[watch]` がなければ何もせず 0、ラベルの不足は 2、書き込みの失敗は 3。失敗時は完了コメントを投稿せず、`mark-done` だけの再実行を案内する |
| 契約の環境変数 | `kaji_harness/verdict_publish.py` | `KAJI_VERDICT_CONTRACT` は、`issue_id`・`step_id`・`verdict_path` を持つ契約ファイルを指す |
| gh v2.100.0 の merge | https://github.com/cli/cli/blob/v2.100.0/pkg/cmd/pr/merge/merge.go | `merge()` は merge 済みなら `return nil`。merge queue では「will be added to the merge queue … when ready」と出して `return nil`。`MatchHeadCommit` は `expectedHeadOid` に渡る |
| gh v2.100.0 の PR の検索 | https://github.com/cli/cli/blob/v2.100.0/pkg/cmd/pr/shared/finder.go | branch 名での検索は `OPEN` の PR を先に並べる。branch が再利用されると別の PR を選ぶため、対象の特定に使わない |
| git-worktree | https://git-scm.com/docs/git-worktree | `list --porcelain -z` は各行を NUL で終える。改行を含む path を解釈できる。`remove` は clean な worktree だけを削除する |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時コードの変更は Small / Medium / Large の観点を定める |

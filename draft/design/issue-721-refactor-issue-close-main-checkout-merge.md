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
| `kaji-issue-close` の対象の bash | 534 行 | コマンドの呼び出しだけ（3 個） |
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

既存のコマンドの引数・出力・終了コードと、`close` の verdict（`PASS`・`ABORT`）は変えない。次のコマンドを追加する。

### 全体の流れ

```text
kaji close merge    開始場所の確認 → main checkout の選択 → 承認の照合 → merge
kaji close cleanup  worktree の削除 → branch の削除
（agent）           follow-up への引き継ぎ
kaji close finish   引き継ぎの確認 → main の更新 → Issue の close → state:done → 一時ディレクトリの削除
（agent）           完了コメントと verdict
```

### 入力

```text
kaji close merge   <issue_id> (--current-verdict-path PATH | --manual)
kaji close cleanup <issue_id>
kaji close finish  <issue_id> (--current-verdict-path PATH | --manual) --follow-up (none | <follow_up_issue_id>)

kaji issue tmp-dir <issue_id>
kaji config main-checkout
```

- `--current-verdict-path`: harness が渡す `[verdict_path]`。`--manual`: 手動の起動。どちらか一方が必須で、省略時の既定はない。指定を忘れたときに、照合なしの merge へ進ませないためである。
- 環境変数 `KAJI_VERDICT_CONTRACT`（runner が agent の step にだけ渡す）とも突き合わせる。設定されているのに `--manual` を指定した場合と、契約の `verdict_path` と指定した path が違う場合は、入力の誤りとして止める。
- `--follow-up`: 引き継ぎの結果。agent が必ず申告する。
- branch 名と worktree の場所は、引数で受け取らない。Issue 本文の先頭の NOTE（現行の Step 1 と同じ情報源）から読む。
- default branch と remote の名前は、`kaji` の設定から読む。

### 出力

`kaji close *` は、標準出力に JSON を 1 行出す。標準エラーには、副作用が 1 つ終わるたびに 1 行出す。途中で強制終了しても、どこまで進んだかが残る。

```json
{"issue": "721", "phase": "cleanup", "outcome": "stopped",
 "results": {"pr_merge_result": "merged"},
 "reason": "expected exactly one checkout of main, found 2",
 "resume": "Run /kaji-issue-close 721 by hand in the main checkout. The PR is already merged and is not merged again."}
```

| フィールド | 内容 |
|---|---|
| `outcome` | `done` または `stopped` |
| `results` | 終わった項目だけを入れる。キーと値は、現行の skill が記録する変数（`worktree_result`、`tmp_cleanup_result` など）と同じにし、完了コメントの表へそのまま写せるようにする |
| `reason` | 止まった理由。`done` では `null` |
| `resume` | 止まったときの続け方。`done` では `null` |

| 終了コード | 意味 | skill の扱い |
|---|---|---|
| 0 | その段階が終わった。削除を見送った場合も 0 で、`results` に理由が入る | 次へ進む |
| 1 | 安全確認か操作の失敗で止まった（`outcome: stopped`） | `ABORT`。それより後の操作をしない |
| 2 | 引数か設定の誤り。副作用も JSON もない | `ABORT` |

想定外の例外も 0 以外で終わる。skill は「0 以外は `ABORT`」だけで判断できる。

`kaji issue tmp-dir` と `kaji config main-checkout` は、絶対パスを 1 行出す。決められないときは、標準出力を空にし、理由を標準エラーに出して 0 以外で終わる。

### 止まる条件と、見送る条件

この表がコマンドの契約になる。

| 段階 | 条件 | 動作 |
|---|---|---|
| merge | main checkout を 1 つに決められない、または実行場所が main checkout ではない | 止まる。merge しない |
| merge | 承認証跡がない・壊れている・I1〜I9 に反する。`review-poll` の判定が marker から見つかる、または `verdict.yaml` を使えない | 止まる。merge しない |
| merge | 照合が必要な経路で、現在の PR の番号・URL・head・状態（`OPEN`）が証跡と一致しない | 止まる。merge しない |
| merge | GitHub が merge を拒否した、または merge 後の状態が `MERGED` にならない | 止まる。merge をやり直さない |
| cleanup | PR が `MERGED` でない | 止まる。何も削除しない |
| cleanup | main checkout を 1 つに決められない、または実行場所が main checkout ではない | 止まる。何も削除しない |
| cleanup | 対象の worktree が別の repository のもの、または worktree の最上位でない | 止まる。何も削除しない |
| cleanup | local の branch が remote の default branch に取り込まれていない、または確認できない | **見送る**。remote の branch の確認・削除は続ける |
| cleanup | remote の branch を削除できない | 結果に `delete failed (manual action needed)` を記録して続ける |
| finish | PR が `MERGED` でない、または引き継ぎが終わっていない（下の「引き継ぎの確認」） | 止まる。Issue を close しない |
| finish | main の更新に失敗した | 止まる。Issue を close しない |
| finish | Issue の close に失敗した、または `state:done` の付与に失敗した | 止まる。一時ディレクトリを削除しない |
| finish | 一時ディレクトリの安全条件が成り立たない（途中の階層が symlink、main checkout を 1 つに決められないなど） | **見送る**。何も削除せず、終了コード 0 で終わる |
| finish | 実行中の attempt のディレクトリと、対象の Issue の外 | 削除しない。対象の Issue の残りは削除する |

### 使用例

harness から起動したとき:

```bash
kaji close merge 721 --current-verdict-path /abs/.kaji-artifacts/721/runs/261225051744/steps/close/attempt-001/verdict.yaml
kaji close cleanup 721
# follow-up への引き継ぎ（agent。引き継いだ先が #730 だった場合）
kaji close finish 721 --current-verdict-path /abs/…/verdict.yaml --follow-up 730
```

手動で起動したとき:

```bash
kaji close merge 721 --manual
kaji close cleanup 721
kaji close finish 721 --manual --follow-up none
```

## 制約・前提条件

- 止まる条件を緩めない（#710 の完了条件）。
- 承認証跡の書式と、条件 I1〜I9 は変えない。
- follow-up への引き継ぎ（抜き出し、起票、marker）は agent に残す。変えるのは main checkout の場所の受け取り方だけにする。
- `.venv` は main の環境への symlink で、`kaji` は main checkout のコードで動く。main の更新の前後で、動くコードが変わる。
- Git 2.36 以降が必要（`git worktree list -z`）。現行の skill と同じ。
- 新しいコマンドの処理は application 層に、引数の解釈は command 層に置く（`tests/test_layer_imports.py`、ADR 009）。
- 互換の層は作らない（ADR 008）。

## 変更スコープ

| 種別 | 対象 |
|---|---|
| 追加 | `kaji_harness/issue_close.py`（3 段階の処理）、`kaji_harness/issue_tmp.py`（一時ディレクトリの解決と削除）、`kaji_harness/commands/close.py` |
| 変更 | `kaji_harness/providers/_worktree.py`、`providers/github.py`、`providers/context.py`（NOTE の読み取り）、`errors.py`、`verdict_history.py`、`scripts/watch_labels.py`、`commands/`（`parser.py`・`main.py`・`issue.py`・`config.py`） |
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

各コマンドは、実行のたびに自分で選び直す。agent は場所を運ばない。引き継ぎの bash は、`MAIN_REPO='[main_repo]'` を `MAIN_REPO=$(kaji config main-checkout) || { …; exit 1; }` に変える。
現行の Step 2.1 の確認（後の Bash が main checkout から始まるか）は、`merge` と `cleanup` が自分の実行場所を確かめて行う。skill には、コマンドの前に `cd` を付けないと書く。付けると、この確認の意味がなくなる。

### 2. 承認の照合と merge

`merge` は、経路を次のように決める。現行の Step 2.5.1 と同じ分類である。

| 条件 | 経路 |
|---|---|
| `--manual` | 照合しない（起動した人が承認者） |
| harness、`review-poll` の最新の attempt が `PASS` | 照合する |
| harness、`PASS` 以外、または attempt がない | 照合しない（`review`・`pr-verify` の経路） |
| marker から見つかる、または artifact を使えない | 止まる |

- `resolve_latest_verdict()` は、今は command 層にある。application 層から使えるように `verdict_history.py` へ移す。`kaji issue resolve-verdict` の動作は変えない。
- 証跡は `load_evidence()` だけで検証する。
- 照合する経路では、必ず `--match-head-commit <証跡の SHA>` を付けて merge する。照合なしに切り替える分岐を作らない。
- PR の状態は、merge の前と後の両方で GitHub から読む。`gh pr merge` は、merge queue に入れただけでも成功として終わるため、`MERGED` を確かめてから先へ進む。反映の遅れに備え、後の読み取りは最大 5 回、1 秒おきに行う。
- 応答は Pydantic の strict な model で検証する。

### 3. 続きからの実行

状態ファイルは作らない。各段階が、GitHub と Git の現在の状態を見て、終わった操作を飛ばす。

- **merge**: PR が既に `MERGED` なら、merge を呼ばない。照合しない経路では `already merged` を記録して 0 で終わる。照合する経路では、今と同じく状態の不一致で止まり、`resume` に続け方を出す。
- **cleanup**: worktree の path がなく、その path も branch も worktree の一覧になければ、`already removed` とする。一覧に残っていれば止まる。branch がなければ `confirmed absent` とする。
- **finish**: main の更新、Issue の close、ラベル、削除は、どれも繰り返せる。

続け方は 2 種類だけにする。

| 止まった時点 | `resume` |
|---|---|
| merge の前 | 理由ごとの直し方。証跡の問題なら `kaji run <workflow> <id> --from review-poll`。手動での実行は案内しない（承認の照合を避ける道になるため） |
| merge の後 | main checkout で `/kaji-issue-close <id>` を手動で実行する。merge 済みなので、終わった操作を飛ばして続きから進む |

止まった harness の session の中で続ける場合は、`--manual` が拒否されるため、`kaji close cleanup` から始める。`cleanup` は経路の指定を必要とせず、PR が `MERGED` であることを自分で確かめる。

### 4. main の更新で kaji のコードが変わる場合

今は「main の更新 → 引き継ぎ → Issue の close」の順で、更新の後に新しい process をいくつも起動する。skill の文章は古いまま、`kaji` だけが新しくなるため、コマンドの形が変わると途中で止まる。

`finish` では、main の更新を引き継ぎの後に移し、更新から一時ディレクトリの削除までを 1 つの process で行う。

- 必要な module と設定は、更新の前にすべて読み込む。更新の後は、`kaji_harness` を新しく import せず、`kaji` の子 process も起動しない。`git` と `gh` だけを呼ぶ。
- `state:done` の付与は、`scripts/watch_labels.py` の処理を関数として切り出し、同じ process で呼ぶ。`python -m kaji_harness.scripts.watch_labels` の動作は変えない。
- 更新の後に agent が使うのは、既存の `kaji issue comment` と `kaji verdict publish` だけになる。

`self_command.py` の仕組みは使わない。import する場所を固定するもので、その場所のファイルが書き換わる場合には効かないためである。

この Issue 自身の `close` は、変更前の skill の手順で進み、途中でコードと `skill-tmp-resolve.md` が新しくなる。そこで、旧手順が使う `watch_labels` と既存のコマンドを残す。`skill-tmp-resolve.md` も「sh のブロックが 1 つ」の形を保ち、旧手順どおりに前へ `cd` の行を足しても動くようにする。

### 5. worktree と branch の削除

- worktree の場所は、main checkout の親と NOTE の名前から決める。NOTE の値は、`kaji issue start` が書く形（`<prefix>/<issue_id>` と `…-<prefix>-<issue_id>`）と一致しなければ、merge の前に止まる。別の Issue の worktree を消さないためである。
- 削除は `git worktree remove` で行い、`--force` は付けない。
- branch は、`git fetch` の後に `merge-base --is-ancestor` で取り込みを確かめ、local と remote を別々に扱う。`git fetch` に失敗したら、local の削除を見送る。

### 6. 引き継ぎの確認

`finish` は、Issue を close する前に親の本文を読み直す。

- `--follow-up <id>`: 本文に marker だけの行がちょうど 1 つあり、その ID が一致する。
- `--follow-up none`: `Post-workflow checks` / `ワークフロー完了後の確認項目` の節に、`- [ ]` の項目がない。

引き継ぎの判断は、今と同じく agent が行う。この確認は、申告と本文の食い違いを見つける歯止めである。確かめるのは、output-language.md § 5 の英語と日本語の見出しだけで、ほかの言語の見出しは agent の判断だけで守る。

### 7. 一時ディレクトリ

`issue_tmp.py` に、`skill-tmp-resolve.md` の解決処理と Step 5.6 の削除処理を移す。

- 解決: `KAJI_TMP_DIR` があれば、その物理パスを返す（main checkout は選ばない）。なければ `select_main_checkout()` の下に `manual-XXXXXX` を作る。
- 削除: 直前に `select_main_checkout()` で選び直す。`tmp`・`tmp/kaji`・`tmp/kaji/<id>` が実ディレクトリかを確かめ、symlink の先はたどらない。harness 経由で `KAJI_TMP_DIR` がなければ見送る。結果の文字列は現行の `TMP_CLEANUP_RESULT` と同じにする。

`finish` の main の更新は、実行場所が default branch を checkout した worktree の最上位であることだけを確かめ、checkout が 1 つであることは求めない。現行も、merge の後に checkout が増えた場合は、更新と close を続け、一時ディレクトリの削除だけを見送るためである。

### 現行と異なる点

| 違い | 理由 |
|---|---|
| main の更新が、引き継ぎの前から後に移る | 「4.」のとおり。更新に失敗したら Issue を close しない点は同じ。引き継ぎは marker で再利用されるので、続きから実行しても重複しない |
| worktree が既にないとき、止まらずに進む | 続きから実行できるようにするため。path か branch の登録が残っていれば止まる |
| merge の後に `MERGED` を確かめ、`cleanup` と `finish` も確かめる | コマンドを分けると、順序を飛ばして呼べるようになるため。通常の経路の結果は変わらない |
| NOTE が標準の形でないと止まる | 現行の手順も、この形を前提に path を組み立てている |
| 引き継ぎの申告と本文の食い違いで止まる | 完了条件「引き継ぎが終わっていない → close しない」を、コードでも守るため |
| 引き継ぎの途中で main checkout を 1 つに決められないと止まる | agent が場所を運ばず、そのつど選び直すため。merge の後に checkout が増えた場合だけに起きる。親 Issue は close されない |
| 証跡の JSON の先頭に BOM がある、または整数が `1.0` と書かれていると拒否する | jq は BOM を受理する。producer はどちらも書かない。厳しくなる向きの差だけである |
| `[watch]` の宣言を、main の更新の前に読む | その PR 自身が `[watch]` を足した場合だけ、`state:done` を付けない |

### 移行の手順

1. 比較用の正解データを固定する（「テスト戦略」の bridging test）。
2. `select_main_checkout()` と `issue_tmp.py` を作り、`kaji issue tmp-dir` と `kaji config main-checkout` を足す。
3. `kaji close merge`、`cleanup`、`finish` の順に作る。
4. skill をコマンドの呼び出しに置き換え、bash を実行していたテストを、コマンドのテストに置き換える。
5. 文書と CHANGELOG を更新し、ベースラインを測り直す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 安全確認の扱い | 止まる条件を緩めない | #710 の完了条件、Issue 本文「重要判断」 | 「止まる条件と、見送る条件」の表。緩い `resolve_main_worktree()` を使わない |
| 動作と公開の interface | 既存のコマンドと `close` の verdict を変えない | Issue 本文「対象スコープの明示」 | 追加だけにした。順序などの違いは「現行と異なる点」に挙げた |
| 引き継ぎの扱い | agent に残し、main checkout の場所の受け取り方だけを変える | Issue 本文「含めない」 | `kaji config main-checkout` で受け取る |
| コマンドの形 | `merge`・`cleanup`・`finish` の 3 つに分ける | AI の仮定。Issue 本文が設計に委ね、「後から変えられる」としている。元に戻せない操作の区切りと、続きを始める位置が一致する。`review-design` で確かめる | 名前は `kaji close <段階>`。`kaji issue close` は `gh` への転送で既に使っている |
| main の更新の位置 | 引き継ぎの後に移し、close と同じ process で行う | AI の仮定。完了条件「コードが変わっても最後まで進む」を満たすため。順序は後から変えられる。`review-design` と、更新でコードが壊れるテストで確かめる | 「4.」のとおり |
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
| `test_issue_close_watch_labels_result.py`、`test_watch_skills.py`、`test_skill_remote_placeholder.py` | ラベルの結果の記録、remote 名を固定しない | `finish` の結果と、設定した remote 名での実行 |

here-document の終端や NUL の置き換えなど、値を bash に埋め込むための規則だけを確かめるテストは、規則ごとなくなる。そこで守っていた「不正な branch 名を拒否する」動作は、`select_main_checkout()` のテストに残す。`test_issue_close_follow_up_id.py` は残し、main checkout の受け取り方だけを合わせる。

#### Small テスト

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
- 各操作の直後で失敗させ、もう一度実行すると最後まで進むこと。merge の呼び出しは通算 1 回であること
- merge が成功を返しても、状態が `OPEN` のままなら止まること（merge queue）
- main checkout を 2 つにした状態の `finish`（更新と close は進み、一時ディレクトリだけを見送る）

#### Large テスト

- **large_local**: `kaji` を別 process で起動し、harness の経路と手動の経路を、`merge` から `finish` まで通す。remote はローカルの bare repository、`gh` は代役にする。
- **large_local**: main の更新で `kaji_harness` が import できない状態になる repository を作り、`finish` が最後まで進むこと。
- **large_forge**: merge 済みの PR を読み取り、応答の model が実際の GitHub の応答を受理すること（読み取りだけ）。

実際の PR の merge はテストに含めない。元に戻せない操作であり、Issue の「ワークフロー完了後の確認項目」に実案件 3 件の確認がある。

### 変更固有の検証

- `make check`、`make verify-docs`
- ベースラインの 3 つの計測を、もう一度実行して比べる

### 長時間 acceptance の配置

該当なし。acceptance は pytest だけで、入れ子の `kaji run` も、外部の agent を含む dogfooding もない。関連する既存の 935 件は約 5 秒で終わり、`implement` の timeout（6000 秒）の 25% を大きく下回る。実案件での確認は、Issue で既にワークフロー完了後へ分けられている。

## 影響ドキュメント

英語版と日本語版があるものは、両方を更新する。

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/cli-guides/issue-close.md（新規、`.ja.md` も） | あり | コマンドの契約と、止まる条件・見送る条件がどこで守られるかの正本。`docs/README.md` からリンクする |
| docs/ARCHITECTURE.md | あり | 承認証跡の consumer（jq → `load_evidence()`）と、一時ディレクトリの削除の正本の場所 |
| docs/dev/skill-authoring.md | あり | 一時ディレクトリの解決を `kaji issue tmp-dir` に変える |
| docs/dev/workflow_completion_criteria.md | あり | `finish` が引き継ぎの申告と本文を照合することを足す |
| docs/guides/git-worktree.md | あり | `close` の処理の順序 |
| docs/cli-guides/watch.md | あり | `mark-done` の呼び出し元 |
| docs/reference/configuration.md | あり | `kaji config main-checkout` を足す |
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
| 起動の仕組み | `kaji_harness/self_command.py` | import root を固定して子を起動する。ファイルの書き換えからは守らない |
| 契約の環境変数 | `kaji_harness/verdict_publish.py` | `KAJI_VERDICT_CONTRACT` は、`issue_id`・`step_id`・`verdict_path` を持つ契約ファイルを指す |
| gh v2.100.0 の merge | https://github.com/cli/cli/blob/v2.100.0/pkg/cmd/pr/merge/merge.go | `merge()` は merge 済みなら `return nil`。merge queue では「will be added to the merge queue … when ready」と出して `return nil`。`MatchHeadCommit` は `expectedHeadOid` に渡る |
| gh v2.100.0 の PR の検索 | https://github.com/cli/cli/blob/v2.100.0/pkg/cmd/pr/shared/finder.go | branch 名での検索は `OPEN` の PR を先に並べ、`MERGED` の PR も返す。branch を削除した後も状態を読める |
| git-worktree | https://git-scm.com/docs/git-worktree | `list --porcelain -z` は各行を NUL で終える。改行を含む path を解釈できる。`remove` は clean な worktree だけを削除する |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時コードの変更は Small / Medium / Large の観点を定める |

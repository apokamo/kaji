# [設計] `kaji issue edit` で空の本文による上書きを拒否する

Issue: #719

## 概要

`kaji issue edit` は、空の本文を渡されてもそのまま `gh` に転送し、Issue 本文を 0 文字にする。
`gh` を呼ぶ前に本文を検査し、空または空白と改行だけなら、更新せずに失敗させる。

## 背景・目的

### Observed Behavior（OB）

空の本文を渡すと exit 0 で終わり、本文が 0 文字になる。2026 年 7 月以降、10 件の Issue で本文が 0 文字になった（一覧は Issue #719）。
#661 の編集履歴では、34,759 文字の本文が 2026-12-12T19:29:12Z に 0 文字になっている。

本文を受け取った長さを表示するだけの `gh` の stub を使い、修正前のコード（9df7ac47）で確かめた。

| 渡し方 | `gh` が受け取った本文 | 終了コード |
|---|---|---|
| `--commit --body-file <空のファイル>` | 0 文字 | 0 |
| `--commit --body-file -`（標準入力が空） | 0 文字 | 0 |
| `--commit --body ""` | 0 文字 | 0 |

### Expected Behavior（EB）

渡された本文が空なら、`kaji issue edit` は更新せずに失敗し、元の本文が残る。

- Issue #719 の「期待される挙動」と完了条件で、保守者が求めている
- `docs/dev/workflow_completion_criteria.md` は、`kaji-issue-close` が本文の未確認項目を follow-up に引き継ぐと定めている。
  本文が残っていることが前提である

## 再現手順

1. 前提: 本文がある検証用の Issue、または受け取った引数と本文を記録する `gh` の stub を用意する。実際の Issue では試さない
2. 操作: `: > body.md` で空のファイルを作り、`kaji issue edit <id> --commit --body-file body.md` を実行する
3. 観測: exit 0 で終わり、本文が 0 文字になる

## 根本原因

`_handle_issue()`（`kaji_harness/commands/issue.py`）は、`edit` の引数から `--commit` を除くだけで `_forward_to_gh()` に渡す。
`gh issue edit` は、空の値でも本文の指定があれば「本文を空にする」という正しい指示として扱う。
v2.100.0 の `edit.go` にも、添付の処理のコメントに「A body the caller supplied replaces the issue's, including an empty one」とある。

本文を作る側は、取得や加工に失敗すると空のファイルや空の出力を残す。パイプでは、前段が失敗しても後段の更新は実行される（#713 の調査）。
「失敗の結果としての空」と「意図した空」を区別する場所が、どこにもない。

- **いつから**: `kaji issue` の転送を作った 2a446d09 から。a942f8c6（#283）の分割では動作は変わっていない
- **同じ原因のほかの箇所**
  - Issue の表にある 5 つの skill の手順は、すべて `kaji issue edit` を通るので、この修正で防げる
  - `kaji issue prepend-note` と `set-pr-note` は `edit_issue()` を使う。取得した本文に NOTE を加えて更新するので、空にはならない
  - `kaji pr edit` と `gh` の直接の実行にも同じ性質がある。Issue で対象外と決まっている

## インターフェース

### 入力

引数は変えない。本文の指定は `--body` / `-b` と `--body-file` / `-F`（`-` は標準入力）で、`gh` が受け付ける次の書き方をすべて対象にする。

- `--body X`、`--body=X`、`-b X`、`-bX`、`-b=X`
- `--body-file X`、`--body-file=X`、`-F X`、`-FX`、`-F=X`

### 出力

| 状態 | 本文の更新 | 終了コード | 出力 |
|---|---|---|---|
| 本文が空、または空白と改行だけ | しない（`gh` を呼ばない） | 2 | stderr に理由と次の行動 |
| `--body-file` のファイルを読めない | しない（`gh` を呼ばない） | 2（今は `gh` の 1） | stderr に理由 |
| 名前付きパイプと `--attach` の併用で、OS の一時領域に書き込めない | しない（`gh` を呼ばない） | 3 | stderr に理由 |
| 本文が空でない | 渡された内容のまま更新する | `gh` の値 | `gh` の出力のまま |
| 本文の指定がない | 今と同じ | `gh` の値 | `gh` の出力のまま |

空の本文と一緒に `--title` や `--add-label` などを渡した場合も、コマンド全体を拒否し、どの項目も更新しない。

### 使用例

```console
$ kaji issue edit 719 --commit --body-file empty.md
Error: 'kaji issue edit' refused an empty body (empty or whitespace only). The Issue was not updated.
Fetch the current Issue body again and redo the edit. To clear the body on purpose, use 'gh issue edit' directly.
$ echo $?
2
```

文言は実装で調整してよい。「更新していない」「取得からやり直す」「意図して空にするなら `gh issue edit`」の 3 点は必ず含める。

## 制約・前提条件

- 意図して空にするための option は `kaji issue edit` に加えない
- 途中で切れた本文や誤った内容の本文は検知しない。`kaji-i-dev-final-check` Step 7.5-5 で取得に失敗し、
  設計書だけの本文を組み立てた場合も空ではないため、この修正では防げない
- 本文は引数に移さない。引数 1 つの長さには OS の上限があり、長い本文を渡せない（#713）
- 対応する `gh` は 2.50.0 以上（`docs/cli-guides/github-mode.md`）。どの版でも、空でない本文の更新結果を変えない
- 新しい依存は加えない

## 変更スコープ

| 対象 | 変更 |
|---|---|
| `kaji_harness/commands/issue.py` | `edit` のときだけ、`gh` に実際に渡す引数を基準に本文を検査する |
| `kaji_harness/commands/pr.py` の `_forward_to_gh()` | 引数を整える処理と `gh` の実行を分け、検査と転送が同じ引数を使えるようにする。標準入力に渡す内容を任意で受け取る。ほかの呼び出しの動作は変えない |
| `.claude/skills/kaji-i-dev-final-check/SKILL.md` Step 7.5-6 | 拒否を代わりの手順の対象から外す |
| docs と `CHANGELOG.md` | 「影響ドキュメント」のとおり |

## 方針

### 本文の検査

引数の解釈は、`gh` を呼ばない関数に分ける。本文の指定に応じて次のように扱う。

| `--body` | `--body-file` | 動作 |
|---|---|---|
| なし | なし、または値が `""` | 引数も標準入力も変えずに転送する |
| あり | なし、または値が `""` | 値を検査する。空なら拒否し、空でなければそのまま転送する |
| なし | あり | kaji が読んで検査する。空なら拒否し、空でなければ「空でない本文の渡し方」に従って渡す |
| あり | あり | 何も読まずに転送する。`gh` が両方の指定を誤りとして拒否する |

- `--body-file ""` を「指定なし」とするのは、`gh` がそう扱うためである。kaji が拒否すると、本文を更新しない編集の動作が変わる
- 同じ指定が 2 回以上あれば、`gh` と同じく最後の値を使う
- 値が足りないなど、引数そのものの誤りはそのまま転送し、`gh` のエラーに任せる
- 空の判定は、前後の空白を除いた結果が空かどうかで行う。`kaji pr review --request-changes` の既存の検査と同じ基準で、全角の空白も含む。
  UTF-8 として読めないバイトは空白とみなさない

### 空でない本文の渡し方

`--body-file` の値を、次の表の上から順に判定する。通常のファイルかどうかは、パスの場所ではなくファイルの種類で決める。

| 値 | `gh` への渡し方 |
|---|---|
| 1. `-`、または入力の番号を指す名前（`/dev/stdin`、`/dev/fd/<n>`、`/proc/self/fd/<n>`） | 検査で読んだ bytes を標準入力で渡し、値を `-` にする |
| 2. 通常のファイル（symlink の先が通常のファイルの場合と、`/dev/shm` などにある場合を含む） | 引数を変えず、同じパスを渡す |
| 3. それ以外（名前付きパイプなど）で、`--attach` がない | 1 と同じ |
| 4. それ以外で、`--attach` がある | 検査で読んだ bytes を kaji の一時ディレクトリに書き、添付の基準を元のディレクトリに保つパスで渡す（次の節）。`gh` が終わったら消す |

- **添付参照の基準**: `gh` v2.108.0 は、本文中の添付の相対パスを、まず本文ファイルのディレクトリで、次に作業ディレクトリで探す。
  ディレクトリは `--body-file` の値だけから決まり、標準入力にはない。`--body-file notes/body.md --attach notes/shot.png` で
  本文に `![画面](./shot.png)` があるとき、標準入力に変えると、参照がアップロード先に書き換わらない。2 と 4 はこの基準を保つ
- **一度しか読めない入力**: `/dev/stdin` にパイプをつないだ場合、検査の後に子プロセスが同じパスを読むと 0 バイトになることを実際に確かめた。
  パスをそのまま渡すと、修正が本文を消す原因になる。1・3・4 は、検査で読んだ内容を渡すのでこの問題がない
- **1 を先に判定する理由**: `/dev/stdin` に通常のファイルをつないだ場合、読んだ位置を子プロセスと共有する環境がある。
  1 の名前は完全に一致したときだけ対象にする。これらは入力を指す名前で、添付を並べて置く場所ではないので、標準入力に変えてよい
- **4 を分ける理由**: 標準入力では基準が失われ、同じパスは二度読めない。拒否すると、今は成功する更新が失敗する

残る危険は次の 3 つである。

- 通常のファイルは `gh` がもう一度読む。検査から `gh` の読み込みまでの短い間に別の処理がファイルを空にした場合は、検知できない
- 4 で、OS の一時領域に書き込めない場合は、`gh` を呼ばずに終了コード 3 で止まる。本文は変わらない
- kaji が強制終了された場合は、OS の一時領域に 4 の一時ディレクトリが残ることがある

#### 添付の基準を保つパス（表の 4）

元のディレクトリに書き込む権限がなくても、参照の解決先を変えない。`gh` が 1 つのパスを 2 通りに扱うことを使う。

- **ファイルを開くとき**: パスをそのまま OS に渡す。OS は symlink をたどってから `..` を処理する
- **添付の基準を求めるとき**: `filepath.Dir` が、symlink を見ずに文字列だけで `..` を打ち消す

元の値が `/shared/notes/in.pipe` のとき、一時ディレクトリ `T` に次のものを作る。

```text
T/link  → T/root/d/d/…（link のパスの要素と同じ数だけ d を重ねる）
T/root/shared/notes/body.md（検査で読んだ bytes）

渡すパス:   T/link/../../…/shared/notes/body.md（.. は同じ数）
OS が開く:  T/root/shared/notes/body.md
添付の基準: /shared/notes
```

- 元のディレクトリには何も書かない。必要な権限は、今と同じ「パイプを読めること」だけである
- 元の値が相対パスなら、作業ディレクトリにつないで絶対パスにする。`gh`（Go の `os.Getwd`）と同じく、
  `PWD` が作業ディレクトリを正しく指していればその表記を使い、添付のパスと表記をそろえる
- 作業ディレクトリは変えないので、2 番目に作業ディレクトリで探す動作も今と同じになる
- 一時ディレクトリは所有者だけが使える権限で作り、`gh` の失敗や中断のときも消す

書き込めないディレクトリの名前付きパイプで試し、絶対パスと相対パスのどちらでも、開かれる内容は読んだ本文、
文字列だけで求めたディレクトリは元のディレクトリになった。`gh` v2.100.0 も、このパスの本文を開いて通信まで進んだ。

### 引数の読み方

**検査の対象は、`gh` に実際に渡す引数とする。** kaji は転送の前に、`--commit` の除去、先頭の `--` の除去、`--repo` の追加を行う。
これらをすべて終えた引数を検査し、その後に変えるのは `--body-file` の値だけで、「空でない本文の渡し方」に従って `-` か表の 4 のパスにする。同じ除去を検査の後に繰り返さない。

| 入力 | `gh` に渡る引数 | 結果 |
|---|---|---|
| `kaji issue -- edit 1 --body ""` | `edit 1 --body "" --repo …` | 先頭の `--` は kaji が除くので、検査して拒否する |
| `kaji issue --commit -- edit 1 --body ""` | 同上 | 同上 |
| `kaji issue edit 1 --title x -- --body ""` | `edit 1 --title x -- --body "" --repo …` | 途中の `--` は `gh` に届く。その後は option ではないので、`gh` に任せる |

`gh` に渡る引数は、`gh` の option を読む pflag の規則に合わせ、先頭から順に読む。

- 値を取る option の次の引数は、`-` で始まっていても値として読む。`--title --body` の `--body` は本文の指定ではなくタイトルである
- `--` より後は option として読まない
- サブコマンドは最初の位置引数で決める。`kaji issue -R o/r edit 1 --body ""` も検査の対象になる

このため、`gh issue edit` の「値を取る option」の一覧を持つ。一覧は v2.100.0 と v2.108.0 のソースにあるものとし、
この範囲の option では空の本文を見落とさない。

一覧にない option は、値を取らないものとして扱う。`--new x --body ""` のような普通の使い方では、本文の指定を見つけられる。
ただし、将来増えた「値を取る option」の値が、一覧にある option と同じ文字列だと見落とす。
例えば `--new --title --body ""` では、kaji は `--body` をタイトルの値と読む。この場合は保証しない。
一覧にない option を拒否すると、新しい `gh` で本文を指定しない編集まで失敗するため、拒否はしない。

`argparse` は使わない。`-` で始まる値を option とみなすことがあり、`--body "-x"` のような今は通る指定が失敗する。

### skill の手順

拒否の後に既存の記述が誤った方向へ導くのは、`kaji-i-dev-final-check` Step 7.5-6 だけだった。
今の記述では、更新の失敗を本文の大きさの問題とみなして設計書をコメントに載せ、`PASS` にする。これを次の結果になるように直す。

- `kaji issue edit` が本文を送る前に拒否した場合（終了コード 2）は、代わりの手順に進まない
- 本文の取得からやり直す。それでも拒否されたら `ABORT` にする
- 本文が大きすぎる場合などの、ほかの失敗の扱いは変えない

ほかの箇所は変えない。`kaji-issue-small-change-review` と `kaji-issue-close` は、失敗を `ABORT` にすると書いてある。
`kaji-i-doc-final-check`・`kaji-issue-design`・`kaji-issue-fix-ready`・`kaji-grill-me` には、失敗後の誤った案内がない。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 直す場所と範囲 | `kaji issue edit` の 1 か所で拒否する。途中で切れた本文は対象外 | Issue 本文「重要判断」（保守者の承認、2026-12-25） | 転送の前に検査する。skill は Step 7.5-6 だけを直す（Issue 本文「対象範囲」の条件による） |
| 空白と改行だけの本文 | 空として拒否する | AI の仮定（Issue 本文「重要判断」）。空白だけの本文に意味はない。review-design で確認 | 前後の空白を除いて判定する |
| 意図して空にする方法 | `gh issue edit` を直接使うよう案内する | AI の仮定（Issue 本文「重要判断」）。review-design で確認 | エラーと docs の両方に書く |
| 拒否の終了コード | 2 | AI の仮定。`--request-changes` の本文の検査が、同じ状況で `EXIT_INVALID_INPUT` を返す。review-design で確認 | ファイルを読めない場合も 2 にする |
| ファイルの内容の渡し方 | 通常のファイルは同じパスで渡す。一度しか読めない入力は、検査で読んだ内容を標準入力で渡す。`--attach` があれば、添付の基準を保つパスで一時ファイルを渡す | AI の仮定。空でない本文の更新を変えない完了条件を、添付参照と一度しか読めない入力の両方で守るため（review-design の Finding 2、verify-design の Regression 1）。verify-design と review-code で確認 | 判定の順序と、元のディレクトリに書き込まずに基準を保つパスの形 |
| 一覧にない option の扱い | 値を取らないものとして読み、拒否しない。見落とす場合があることを明記する | AI の仮定。本文を指定しない編集を変えない完了条件を優先する（review-design の Finding 1）。verify-design と review-code で確認 | 一覧は確認した `gh` の版のソースに合わせる |
| `CHANGELOG.md` の分類 | `### BREAKING CHANGE` | AI の仮定。`docs/reference/stability.md` は終了コードを変わりうる契約に含める。review-code で確認 | 壊れる契約・確認方法・対応の 3 点を書く |

どの仮定も、問題があれば後の変更で安く直せる。未決の one-way door はない。

## テスト戦略

### 変更タイプ

実行時の動作を変えるコードの変更。あわせて docs と skill の文章を直す。

### 再現テスト

空のファイル・空の標準入力・`--body ""` のそれぞれで、`gh` が呼ばれず exit 2 になることを確かめる。
修正前は `gh` が呼ばれて exit 0 になるので失敗する。実装の前に実行し、Red を記録する。

### Small テスト

- 「入力」に挙げた書き方のすべてで、本文の指定と値を正しく読む
- 本文の指定ではないものを誤って検出しない: ほかの option の値、`--` より後の引数、`--body-file ""`
- 同じ指定の繰り返し、両方の指定、値の不足、`edit` の前にある option を、方針のとおりに扱う
- 一覧にない option の後にある本文の指定を見つける（`--new x --body ""`）
- 値の種類ごとに、「空でない本文の渡し方」の表のとおりの渡し方を選ぶ
- 空の判定: 0 文字、改行、CRLF、タブ、全角の空白は空とする。前後に空白がある本文と、UTF-8 ではない bytes は空としない

### Medium テスト

実際のファイルと標準入力を使い、`kaji issue` の入口から `gh` の呼び出しまでを確かめる。

- 空または空白だけの本文では、3 つの渡し方のどれでも `gh` を呼ばず、exit 2 になり、stderr に 3 点の案内が出る
- `--add-label` などと一緒でも、空の本文なら `gh` を呼ばない
- 「引数の読み方」の表の 3 つの入力を `kaji issue` の入口から渡す。先頭の `--` の 2 つは、`gh` を呼ばずに exit 2 になる。
  先頭の `--` が 2 つある場合も、検査した引数と `gh` に渡る引数が一致する
- 通常のファイルでは、`--attach` の有無によらず `gh` への引数が今と同じになる。symlink でも同じ
- `-` と `/dev/stdin` では、`gh` への値が `-` になり、読んだ bytes が標準入力に渡る
- `/dev/shm` のような `/dev/` の下でも、通常のファイルなら `gh` への引数が変わらない。判定がパスの接頭辞に頼っていないことを確かめる
- 空でない名前付きパイプの本文は、`--attach` の有無によらず更新に成功し、同じ bytes が `gh` に届く
  - `--attach` があり、本文に添付の参照がない場合も成功する
  - `--attach` がある場合、`gh` に渡るパスを開くと読んだ bytes が得られ、文字列だけで求めたディレクトリは元のディレクトリになる。
    絶対パス、相対パス、symlink を通る作業ディレクトリで確かめる
  - 名前付きパイプのディレクトリに書き込めない場合も同じ結果になり、そのディレクトリの中身は変わらない
  - `gh` の成功・失敗・起動の失敗のどの後も、一時ディレクトリが残らない
  - OS の一時領域に書き込めない場合は、`gh` を呼ばずに exit 3 になる
- 空の名前付きパイプは、`--attach` があっても `gh` を呼ばずに exit 2 になる。一時ディレクトリも作らない
- 空でない本文は、渡した bytes と同じ内容が `gh` に届く。前後の空白、CRLF、絵文字を保つ
- 本文を指定しない編集では、`gh` への引数が今と同じで、標準入力を読まない
- 読めないファイルでは `gh` を呼ばず、exit 2 になる
- `edit` 以外のサブコマンドと `kaji pr` の転送は、今と同じ引数で `gh` を呼ぶ

### Large テスト

- `large_local`: 本物の `kaji` を subprocess で起動し、本文をファイルに保持する `gh` の stub とつなぐ
  - 空の本文を拒否した後、stub が持つ元の本文が byte 単位で変わらない
  - 131,072 bytes を超える本文が、ファイルと標準入力のどちらからも byte 単位で同じ内容になる
  - `--body-file /dev/stdin` に渡した空でない本文が失われない
  - 本文を指定しない編集で、stub の stdout・stderr・終了コードがそのまま返る
  - `kaji issue -- edit … --body ""` でも、stub が持つ元の本文が変わらない
  - 添付参照: stub に、`--body-file` の値からディレクトリを求め、本文の相対参照を `--attach` のファイルと照合する処理を持たせる。
    別の作業ディレクトリから `--body-file <dir>/body.md --attach <dir>/shot.png` を渡し、本文の `./shot.png` が `<dir>/shot.png` に解決される。
    `<dir>` は、通常のディレクトリ、`/dev/shm` の下（ない環境では省く）、本文が名前付きパイプの場合、
    本文が名前付きパイプで `<dir>` に書き込めない場合の 4 通りで確かめる。stub は `gh` と同じく、パスをそのまま開き、
    ディレクトリは文字列だけで求める。
    本文の bytes の一致だけでは、この違いを検出できない
- 子プロセスには `checkout_env()` を渡す（`docs/dev/testing-convention.md`）
- `large_forge`: 追加しない。実行のたびに実際の Issue の本文を書き換える必要がある。`gh` が標準入力から本文を受け取ることは
  公式の仕様にあり、`edit_issue()` も同じ渡し方をしている。kaji 側に残る危険は `large_local` で検出できる

### 変更固有の検証

- docs: `make verify-docs`
- commit の前: `make check`
- skill の Step 7.5-6 には恒久テストを加えない。変わるのは文章だけで、独自のロジックがない。本文が消えないことは CLI のテストで守られ、
  文言を固定するテストを加えても、新しく検出できる不具合はほとんどない。リンク切れは既存の検査で検出できる

### 長時間 acceptance の配置

該当なし。入れ子の `kaji run` や外部 agent を使う検証はなく、追加するテストは stub を使う短いものだけである。

## 影響ドキュメント

| ドキュメント | 影響 | 内容 |
|---|---|---|
| `docs/adr/` | なし | 新しい技術の選定はない |
| `docs/ARCHITECTURE.md` | なし | 構成は変わらない |
| `docs/dev/` | なし | `skill-authoring.md` の `kaji issue edit` の例は、そのまま使える |
| `docs/reference/` | なし | 規約は変わらない |
| `docs/cli-guides/github-mode.md`・`.ja.md` | あり | § 2 に、空の本文の拒否、終了コード、意図して空にする方法を加える |
| `CHANGELOG.md` | あり | `[Unreleased]` の `### BREAKING CHANGE` に加える |
| `AGENTS.md` | なし | 規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠 |
|---|---|---|
| Issue #719 | https://github.com/apokamo/kaji/issues/719 | OB の 10 件、完了条件、重要判断 |
| #661 の編集履歴 | https://github.com/apokamo/kaji/issues/661 （GraphQL の `Issue.userContentEdits`） | 19:27:45Z に 34,759 文字、19:29:12Z と 19:29:20Z に 0 文字 |
| #713 の設計書 | `draft/design/issue-713-fix-skills-pr-issue.md` | パイプの前段が失敗しても更新が実行された経過。長い本文を標準入力で渡す理由 |
| `gh issue edit` の仕様 | https://cli.github.com/manual/gh_issue_edit | `--body-file`: 「Read body text from file (use "-" to read from standard input)」 |
| `gh` v2.100.0 の実装 | https://github.com/cli/cli/blob/v2.100.0/pkg/cmd/issue/edit/edit.go | `bodyProvided := flags.Changed("body")`、`bodyFileProvided := bodyFile != ""`。空の `--body` は指定あり、空の `--body-file` は指定なし。両方の指定は誤り |
| `gh` v2.108.0 の実装 | https://github.com/cli/cli/blob/v2.108.0/pkg/cmd/issue/edit/edit.go 、https://github.com/cli/cli/blob/v2.108.0/pkg/cmdutil/file_input.go 、https://github.com/cli/cli/blob/v2.108.0/internal/attachments/references.go | `ReadMarkdownBodyFile` は `path != "-"` のときだけ `filepath.Dir(path)` を返す。「Standard input has no base directory」。help は「Paths in a `--body-file` are relative to its directory, falling back to the working directory」。ディレクトリは添付参照の解決だけに使う |
| Go `path/filepath` | https://pkg.go.dev/path/filepath#Dir 、https://pkg.go.dev/path/filepath#Clean | `Dir` は最後の要素を除いた後に `Clean` を呼ぶ。`Clean` は「by purely lexical processing」で `..` と直前の要素を打ち消す |
| Go `os.Getwd` | https://pkg.go.dev/os#Getwd | 作業ディレクトリに複数の表記があるとき、`PWD` が正しければその値を返す |
| pflag v1.0.10 | https://github.com/spf13/pflag/blob/v1.0.10/flag.go | `parseLongArg`・`parseSingleShortArg`・`parseArgs`。`-b=X`・`-bX` の読み方、次の引数を無条件に値とすること、`--` の扱い |
| cobra v1.10.2 | https://github.com/spf13/cobra/blob/v1.10.2/command.go | `stripFlags`・`argsMinusFirstX`。サブコマンドの前に option を置ける |
| 現在の転送 | `kaji_harness/commands/issue.py` `_handle_issue`、`kaji_harness/commands/pr.py` `_forward_to_gh` | 本文を検査せずに `subprocess.run` へ渡す。`--commit`・先頭の `--` の除去と、`--repo` の追加を行う |
| 本文の検査の先例 | `kaji_harness/commands/pr.py`、`docs/cli-guides/github-mode.md` § 2 | `--request-changes` は、本文がないか空白だけなら `gh` を呼ばずに exit 2 |
| 標準入力で渡す先例 | `kaji_harness/providers/github.py` `edit_issue` | `--body-file -` と標準入力で更新する |
| 破壊的変更の扱い | `docs/reference/stability.md`、`docs/adr/008-no-backward-compat-layer.md` | 終了コードは変わりうる契約に含まれる。CHANGELOG に 3 点を書く |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時の動作を変える変更には Small / Medium / Large の観点を定める |

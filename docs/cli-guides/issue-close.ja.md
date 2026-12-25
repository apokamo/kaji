# Issue の close（`kaji close`）

[English](issue-close.md)（英語正本）

`kaji close` は、Issue の close のうち、決まった処理を行う。PR の merge、worktree と branch の削除、main の更新、
未完了の事後確認の follow-up Issue への移管、Issue の close、一時ディレクトリの削除である。`/kaji-issue-close` の
skill が呼び出し、結果を報告する。

何が close を止め、何が見送られるかの正本は、このページである。

## 順序

```bash
kaji close merge <issue_id> (--current-verdict-path <path> | --manual)
kaji close cleanup <issue_id> --pr <n>
<next_kaji> close finish <issue_id> --pr <n> (--current-verdict-path <path> | --manual)
```

| コマンド | 処理 |
|---------|------|
| `merge` | PR を決め、承認を確かめ、merge commit で merge し、GitHub で merge 済みになったことを確かめる |
| `cleanup` | worktree と、local・remote の branch を削除し、`<next_kaji>` を用意してから main を更新する |
| `finish` | [事後確認を移管](#事後確認の移管)し、Issue を close し、`state:done` を付け、`tmp/kaji/<issue_id>/` を削除する |
| `mark-done` | `finish` で `state:done` の付与に失敗した後、それだけをやり直す |

`merge` と `cleanup` は、default branch の checkout で起動する。

`<next_kaji>` は、`cleanup` が出力する絶対パスである。main を更新する前に作った、`kaji` と設定の写しを動かす
スクリプトを指す。checkout のコードで `kaji` が動く repository では、更新で動作中のコードが入れ替わり、壊れることも
ある。写しを使えば、close は最後まで進む。置き場所は `<artifacts_dir>/<issue_id>/close-kaji/` で、所有者だけが読め、
削除はしない。`finish` と `mark-done` は、このスクリプトからだけ動く。

### 起動のしかた

| 引数 | 使うとき | 承認 |
|------|---------|------|
| `--current-verdict-path <path>` | `kaji run` からの起動。値は step の `verdict_path` | その run（または回復元の run）で `review-poll` が PASS なら、`merge` は[承認証跡](../ARCHITECTURE.ja.md)を検証し、承認された commit だけを merge する。それ以外は、workflow の review が承認になる |
| `--manual` | 人が起動したとき | 起動した人が承認者になる。照合はしない |

どちらかを必ず指定する。`kaji run` の step の中では、`--manual` と、別の step の path は終了コード 2 で拒否する。

## 出力と終了コード

`merge`・`cleanup`・`finish` は、標準出力に JSON を 1 行出す。結果は 1 つ決まるごとに、標準エラーにも出す。

```json
{"issue": "721", "pr": 730, "phase": "merge", "outcome": "done", "results": {"pr_merge_result": "merged"}, "reason": null, "resume": null}
```

| キー | 内容 |
|------|------|
| `outcome` | `done` か `stopped` |
| `results` | 終わったこと、見送ったこと、失敗したこと。そこまで進まなかった項目のキーはない |
| `results.follow_up_result` | `finish` だけ。`none`、`created: <id>`、`reused: <id>` のどれか。決まった後で `finish` が止まっても残る |
| `reason` / `resume` | 止まった理由と、続け方。終わったときは `null` |
| `next_kaji` | `cleanup` が終わったときだけ |
| `mark_done_exit_code` | `state:done` の付与に失敗したときだけ。下の 2 か 3 |

| 終了コード | 意味 |
|-----------|------|
| 0 | 終わった。見送った項目がある場合も含む |
| 1 | 止まった。`reason` と `resume` を読む |
| 2 | 引数・環境・設定の誤り。何も変更しておらず、JSON も出さない |

`mark-done` は、テキストを 1 行出す。終了コードは、0（完了。`[watch]` がなくて見送った場合も含む）、
2（契約のラベルがない、または設定を読めない）、3（GitHub の読み書きに失敗した）である。

## close が止まる条件

| 場所 | 条件 |
|------|------|
| `merge`・`cleanup` | 使える [default branch の checkout](#default-branch-の-checkout) が 1 つに決まらない。または、そこで起動していない |
| 3 つすべて | Issue 本文の先頭の NOTE に、この Issue の標準の形の worktree と branch が 1 つずつない |
| `merge` | PR を決められない（[対象の PR](#対象の-pr)） |
| `merge`（`review-poll` が PASS の場合） | 証跡がない、または不正である。PR の番号・URL・head のどれかが証跡と違う。PR が open でない。判定を読めない。`review-poll` の判定が Issue コメントにある |
| `merge`（harness からの起動） | `review-poll` を実行したかどうかを判断できない。run のディレクトリか回復元の run がない、`recovery-chain.json` が壊れているか、記録された最初の run までたどれない、または `review-poll` のディレクトリか最新の attempt が壊れている |
| `merge` | GitHub が merge を拒否した。または、5 回確かめても merge 済みにならない（merge queue など） |
| `cleanup`・`finish` | PR が merge されていない。または、NOTE の branch の PR でない |
| `cleanup` | 同じ branch を使う、open の PR がほかにある |
| `cleanup` | worktree に変更がある。別の repository のものである。NOTE の branch を checkout していない。登録が残っているのに、ディレクトリがない |
| `cleanup` | `kaji` の写しを作れない、または起動できない。写しの場所が `tmp/kaji/<issue_id>/` の中になる |
| `cleanup` | `git pull` に失敗した |
| `finish` | 事後確認を移管できない（[事後確認の移管](#事後確認の移管)）。Issue は open のままになる |
| `finish` | Issue の close、または `state:done` の付与に失敗した。一時ディレクトリは残す |

止まった後の処理は、何も実行しない。

### 止めずに、見送るか報告する条件

| 結果 | 条件 |
|------|------|
| `local_branch_result: skipped (…)` | branch が、remote の現在の default branch に merge されていない。または、それを確かめられない。追跡参照は古いことがあるため使わない |
| `remote_branch_result: delete failed (manual action needed)` | remote が削除を拒否した。または、remote に接続できない |
| `watch_labels_result: skipped` | 更新後の `.kaji/config.toml` が `[watch]` を宣言していない |
| `tmp_cleanup_result: skipped (…)` | default branch の checkout が 1 つに決まらない。`tmp/kaji/<issue_id>` までのどこかが symlink か、ディレクトリでない。`KAJI_TMP_DIR` を解決できない、Issue のディレクトリ自身かその上を指す、または harness からの起動なのに設定されていない。一覧を取得できない |
| `tmp_cleanup_result: partially failed (manual action needed: …)` | 削除できない path があった |

実行中の attempt のディレクトリ（`KAJI_TMP_DIR`）と、その上のディレクトリは、必ず残す。

## 事後確認の移管

`finish` は、`## 完了条件` の小見出し（`###` 以下）の下に残る未完了の項目（`- [ ]`）を、親 Issue を close する前に
follow-up Issue へ移す。follow-up と marker の定義は、
[follow-up Issue への移管](../dev/workflow_completion_criteria.ja.md#follow-up-issue-への移管)にある。

親 Issue の状態を、上から順に判定する。コードブロック（字下げのコードを含む）と HTML コメントの中は読まない。
見出しは、英語名（`## Completion criteria`、`### Post-workflow checks`、`#### When it can be checked`）と日本語名を同じものとして扱う。

| 親 Issue の状態 | `finish` の動作 |
|-----------------|-----------------|
| `## 完了条件` の見出しがない | 本文全体に `- [ ]` がなければ close する。あれば止まる |
| 完了条件の中に、`### ワークフロー完了後の確認項目` か `#### 確認できる時期` が 2 つ以上ある | 止まる |
| `#### 確認できる時期` の下に `- [ ]` がある | 止まる。確認項目か時期かを決められないため |
| 完了条件の小見出しの下に `- [ ]` がない | follow-up を作らずに close する。marker は調べない |
| marker の行が 1 つある | 使える Issue なら使う。そうでなければ止まる |
| marker の行が 2 つ以上ある | 止まる |
| marker がなく、題名が完全に一致する open な Issue が 1 件ある | 使える Issue なら使う。そうでなければ止まる |
| marker がなく、題名が完全に一致する open な Issue が 2 件以上ある | 止まる |
| marker がなく、題名が一致する open な Issue もない | 起票する |

- **使える Issue** とは、open で、題名が `[follow-up] <親の題名> (#<親>)` で、本文に
  `<!-- kaji-follow-up-parent: #<親> -->` だけの行がちょうど 1 つあるものを指す。その本文は書き換えない
- 小見出しの名前が違っていても、その下の項目は移管する。このとき `follow_up_result` の末尾に
  `(includes items under "<小見出し>")` が付く。`## 完了条件` の直下で、小見出しより前にある項目は、通常の完了条件なので
  調べない
- follow-up は、`[output] language` が `ja` なら日本語、それ以外は英語で書く
- 続けて、follow-up に `state:needs-maintainer` を付け（`[watch]` があるときだけ）、親の本文の末尾に marker を 1 行
  加える。親の本文のほかの部分は変えない

次の場合も、親 Issue を open のままにして止まる。

- 検索・起票・ラベルの付与・marker の追加のどれかに失敗した
- 作った本文を `/kaji-maintainer-sweep` が同じ内容として読めない（起票はしない）
- リスト項目の中のコードブロックを、その項目の外で閉じているため、`- [ ]` がコードとして表示されている（起票はしない）。
  閉じフェンスの字下げを、項目の中身にそろえる
- 最初に読んでから marker を加えるまでの間に、親の本文が編集された。上書きはしない。起票済みの follow-up には編集前の
  内容が残るので、確認項目か時期が変わっていれば、手で直す

原因を直してから、同じ `finish` をもう一度実行する。起票済みの follow-up は、marker か題名から見つけて使うので、
二重には作らない。

## 止まった後の続け方

状態ファイルはない。どのコマンドも、GitHub と Git の状態を確かめ直すので、繰り返し実行できる。`resume` のとおりに続ける。

- merge の前に止まった（harness からの起動）: 原因を直し、`kaji run <workflow> <issue_id> --from review-poll` で承認を
  取り直す。`--from close` は使わない。新しい run からは止まった run の承認が見えず、照合が行われないためである。
  照合を避けるために `--manual` へ切り替えることもしない
- merge の前に止まった（手動の起動）: 原因を直し、同じコマンドをもう一度実行する
- merge の後に止まった: `cleanup` か `finish` から続ける。`merge` はやり直さない
- `finish` の移管の途中で止まった: `resume` が示す Issue を直し、同じ `finish` をもう一度実行する。スクリプトが
  残っていなければ、`cleanup` が新しいものを出力する
- `state:done` だけが失敗した: Issue は close 済みである。出力された `<next_kaji> close mark-done <issue_id>` を実行する

harness から始めた close は、同じ `<next_kaji>` と `--manual` を使って、手動で続けられる。

## 対象の PR

NOTE の PR が open なら、それを使う。merge 済みでも、その branch に open の PR がなければ、それを使う。NOTE に PR が
ない場合と、merge されずに close された場合は、branch の PR が「open が 1 つで、merge 済みがない」か「merge 済みが
1 つで、open がない」のどちらかでなければならない。fork からの PR は数えない。それ以外では `merge` は止まる。
正しい PR を `kaji issue set-pr-note <issue_id> --pr <n>` で指定する。

## default branch の checkout

`merge`・`cleanup`・`kaji issue tmp-dir` は、同じ規則で選ぶ。Git 2.36 以降が必要である。

- `provider.github.default_branch` が、有効な branch 名である
- `git worktree list` に、その branch の checkout が 1 つだけあり、登録が古くない（`prunable` でない）
- path は、symlink の解決の前も後も、絶対パスで、改行と単一引用符を含まない
- 同じ repository の working tree の最上位で、その branch を checkout している

## `kaji issue tmp-dir`

```bash
kaji issue tmp-dir <issue_id>
```

skill の一時ファイルを置くディレクトリを出力する。`KAJI_TMP_DIR` があれば、その物理パスを出力する。なければ、
default branch の checkout に `tmp/kaji/<issue_id>/manual-XXXXXX/` を新しく作る。失敗したときは 0 以外で終わり、
標準出力には何も出さず、別の場所で代用もしない。

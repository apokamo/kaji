# [設計] 完了後の確認項目の引き継ぎを `kaji close finish` に移す

Issue: #767

## 概要

`kaji-issue-close` が skill の bash で行っている follow-up Issue への引き継ぎを、`kaji close finish` の中で行う。
agent の手順は `merge` → `cleanup` → `finish` → 完了報告の 4 つになり、follow-up の ID を書き写す箇所はなくなる。

以下、「親」は close する Issue、「項目」はチェックのない確認項目、「印」は親の本文に加える `kaji-follow-up-issue` の行、
「親を指す印」は follow-up の本文にある `kaji-follow-up-parent` の行を指す。

## 背景・目的

### 現状の問題

- 引き継ぎの節は 318 行で、bash が 8 ブロック、139 行ある。最も軽い tier の agent が、5 つの値を埋めながら書き写して実行する。
- #760 の close は、印を付けるブロックの書き写しの誤り（`$KAAJI`、exit 127）で止まった。PR の merge と worktree の削除の後だった。
- 処理が Bash の呼び出しに分かれているため、ID が次の呼び出しに残らない（#551）、説明文の行を印として数える（#582）という不具合があった。
- `finish` の確認は、対応表にない見出し（「ワークフロー後の確認」。#645、#659、#661）の下の項目を見つけられない。

### 改善指標

| 指標 | 変更前 | 変更後 |
|------|:------:|:------:|
| M1: 引き継ぎの bash の行数（ブロック数） | 139（8） | 0（0） |
| M2: agent が follow-up の ID を書き写す箇所（`[follow_up_issue_id]` か `[follow_up]` を含む bash の行） | 5 | 0 |
| M3: 引き継ぐ項目がある実例のうち、項目と時期が follow-up と一致する件数（比べられる 14 件） | 測る処理がない | 14 |

行数の削減そのものは目標にしない。

## ベースライン計測

変更前の値は `309b3161` で測った。`[worktree_dir]` で、`.venv` を有効にして実行する。

```bash
# M1・M2（変更後は、引き継ぎの節がないので 0 になる）
python3 - <<'PY'
import re
text = open(".claude/skills/kaji-issue-close/SKILL.md", encoding="utf-8").read()
start = text.find("## Common: transfer of")
part = text[start : text.index("\n## Steps", start)] if start >= 0 else ""
fence = re.compile(r"(?ms)^```bash\n(.*?)^```")
blocks = fence.findall(part)
print("M1", sum(b.count("\n") for b in blocks), len(blocks))
lines = "".join(fence.findall(text)).splitlines()
print("M2", sum("[follow_up_issue_id]" in x or "[follow_up]" in x for x in lines))
PY
# 参考: SKILL.md 574 行、issue_close.py 803 行
wc -l .claude/skills/kaji-issue-close/SKILL.md kaji_harness/issue_close.py
# 参考: branch を含む coverage。issue_close.py 98%、commands/close.py 97%、watch_labels.py 93%
pytest -q tests/test_issue_close.py tests/test_issue_close_medium.py tests/test_issue_close_follow_up_id.py \
  tests/test_issue_close_follow_up_template.py tests/test_issue_close_skill.py tests/test_check_timing_format.py \
  tests/test_watch_preflight_labels.py tests/test_watch_skills.py tests/test_skill_language.py \
  tests/test_harness_english_strings.py \
  --cov=kaji_harness.issue_close --cov=kaji_harness.commands.close \
  --cov=kaji_harness.scripts.watch_labels --cov-branch --cov-report=term
# 静的解析の警告: 0
ruff check kaji_harness tests && mypy kaji_harness
```

M3 は、「テスト戦略」の実例の比較で測る。設計の段階では、同じ規則の試作を 2026-12-26 の本文に当て、14 件とも一致した。

## インターフェース

### 入力

```text
<next_kaji> close finish <issue_id> --pr <n> (--current-verdict-path <path> | --manual)
```

| 変更 | 内容 |
|------|------|
| `finish` の `--follow-up` | なくす。渡すと、引数の誤りとして exit 2 で終わり、何も変更しない |
| `kaji close mark-follow-up` | なくす。同じく exit 2 |

`merge`・`cleanup`・`mark-done`、close の verdict、`python -m kaji_harness.scripts.watch_labels` は変えない。
移行期間は設けない（ADR 008）。使っているのは、同じ変更で直す `kaji-issue-close` だけである。

### 出力

標準出力の JSON の形と終了コードは変えない。`results` に `follow_up_result` を加える。

| 値 | 意味 |
|----|------|
| `none` | 引き継ぐ項目がなかった |
| `created: <id>` | 起票した |
| `reused: <id>` | 既存の follow-up を使った |

- 起票か再利用が決まった時点で記録する。後のラベルや印付けで止まっても、どの Issue まで進んだかが JSON に残る。
- 対応表にない小見出しの項目を引き継いだときは、値の後ろに `(includes items under "<小見出し>")` を付ける。保守者が、
  完了コメントから見出しの表記ゆれに気づけるようにする。
- 止まったときの `reason` は、残っている項目か、合わない条件を示す。`resume` は、親の直し方と、同じ `finish` のコマンドを示す。

副作用は、follow-up の起票、`state:needs-maintainer` の付与（`[watch]` がある repo だけ）、親への印付けである。
その後の close・`state:done`・一時ディレクトリの削除は変えない。

### 使用例

```bash
KAJI='[next_kaji]'
"$KAJI" close finish 767 --pr 780 --manual
```

```json
{"issue": "767", "pr": 780, "phase": "finish", "outcome": "done", "results": {"pr_merge_result": "merged", "follow_up_result": "created: 781", "close_result": "closed", "watch_labels_result": "mark-done done", "tmp_cleanup_result": "deleted"}, "reason": null, "resume": null}
```

### 内部の役割分担

| モジュール | 責務 |
|------------|------|
| `kaji_harness/close_follow_up.py`（新設） | 親の本文から項目と時期を読む。follow-up の題名と本文を作る。印を読む。GitHub には触れない |
| `kaji_harness/issue_close.py` の `finish` | 判定表の順に、provider を使って再利用・起票・ラベル・印付けを行う。止まる理由と続け方を決める |
| `kaji_harness/scripts/maintainer_sweep/timing.py` | 時期の書式の判定。書き手も使えるように、1 行が正本の書式に合うかを返す関数を足す。判定の規則は変えない |

`issue_close.py` の `check_follow_up()`・`_unchecked_post_workflow_items()` と関係する定数は、新しいモジュールに置き換えて消す。

## 変更スコープ

- コード: 上の 3 モジュール、`commands/close.py`、`commands/parser.py`、説明だけ直す `scripts/watch_labels.py`・`close_launcher.py`
- skill: `kaji-issue-close/SKILL.md`、`_shared/output-language.md`（§ 4・§ 5 の「照合する場所」の列と表の説明だけ）
- テストと文書: 「テスト戦略」と「影響ドキュメント」のとおり
- 変えない: `merge`、`cleanup`、印・題名・時期の書式、`kaji-issue-create` の見出し、`maintainer_sweep` の判定

## 制約・前提条件

- `finish` は、main の更新前の `kaji_harness` の写しから動く。更新後の main から読むのは、`.kaji/config.toml` の `[watch]` の有無と、
  参照 docs のファイルの有無だけにする。skill のファイルは読まない。
- 状態のファイルは持たない。毎回、GitHub の現在の状態から判断する。
- 使う follow-up の本文は書き換えない。親の本文は、末尾に印を加えるほかは変えない。
- **#767 自身の close** は、merge の前に読み込んだ今の skill で動き、main の更新後に `templates/follow-up-issue.md` を読む。
  このため、この変更ではテンプレートを消さず、内容も変えない（「方針」7）。
- `.py` の日本語の文字列は `tests/test_harness_english_strings.py` の許可リストで管理している。日本語の定型文と、移した見出しを登録する。

## 方針

### 1. 処理の順序

```text
Before（agent が bash を 8 回呼ぶ）             After（finish の中）
  抜き出し → 一時ディレクトリの解決              親を読む・PR が merge 済みか確かめる
  → 印の検出 → 状態の確認 → 親を指す印の確認     → 本文を読み取る
  → 題名の検索 → 起票 → 本文の再送              → follow-up を決める（印 → 題名 → 起票）
  → mark-follow-up → 印付けと確認               → ラベル → 印付け
  → finish（申告と本文を照合して close）         → close → state:done → 一時ディレクトリの削除
```

```text
finish:
  parent = view_issue(id); PR が merge 済みか確かめる
  checks = read_checks(parent.body)            # 読めなければ止まる
  if checks に項目がある:
      markers = 親の印
      if markers が 2 つ以上: 止まる
      if markers が 1 つ: follow_up = view_issue(markers[0])             # reused
      else:
          found = open な Issue の全件から題名が完全に一致するもの
          if found が 2 件以上: 止まる
          follow_up = found[0] があればそれ、なければ create_issue(題名, 本文)
      follow_up が使える条件を満たすか確かめる    # 起票した直後も同じ関数で確かめる
      state:needs-maintainer を付ける
      if markers が 0: 親に印を付けて確かめる
  以降は今と同じ（close → state:done → 一時ディレクトリの削除）
```

使える条件は、open である、題名が合う、親を指す印がちょうど 1 行ある、の 3 つである。印の数え方（行全体が印だけの行、
行末の CR を 1 つだけ除く、途中に CR がある行は数えない）は今と変えない。

### 2. 親の本文の読み取り

コードブロック（字下げのコードを含む）と HTML コメントの中は、項目・見出し・時期のどれとしても読まない。見出し、フェンス、`- [ ]` の判定は、今の
`issue_close.py` の正規表現を引き継ぐ（`*` と `+` を含む）。

| # | 親の状態（上から順に判定する） | 動作 |
|---|------------------------------|------|
| 1 | `## Completion criteria` / `## 完了条件` がない | 本文全体に `- [ ]` がなければ `none`。あれば止まり、認識できる見出しの名前と、項目を置く場所を示す |
| 2 | 完了条件の中に、確認項目の小見出しか、時期の見出しが 2 つ以上ある（英語と日本語が 1 つずつの場合を含む） | 止まる |
| 3 | 時期の見出しの下に `- [ ]` がある | 止まる。項目か時期かを決められないため |
| 4 | 完了条件の小見出し（`###`）の下に `- [ ]` がない | `none`。親の印は調べない |
| 5 | それ以外 | **小見出しの名前によらず**、`###` の下の項目をすべて引き継ぐ |

- **対応表にない小見出しは、止めずに引き継ぐ（5）**。`final-check` は通常の完了条件をすべて `[x]` にしてから PASS を返すので、close の
  時点で `###` の下に残る項目は、完了後の確認項目とみなせる。実例の 3 件（#645、#659、#661）はどれもこの形で、今の agent も引き継いでいた。
  満たされていない通常の条件が混じった場合も、follow-up に載って保守者の目に触れるので、失われない。merge の後に止めるより影響が小さい。
- `###` より前にある通常の完了条件は、今と同じく見ない。
- リスト項目の範囲は CommonMark の規則で追う。項目の中の見出しは節の境界とせず、フェンスは、項目の中身から 3 列までの字下げの
  行だけで閉じる。項目の中のコードブロックを項目の外で閉じ、後の `- [ ]` がコードとして表示されているときは、判定表より先に止まる。
- `## 完了条件` が複数あるときは、すべての範囲を合わせて読む。今の `finish` と同じで、項目は失われない。
- 時期の見出しは、`###` 以下のどの段でも時期として読む。段を誤っただけで「記載がない」と書かれるのを防ぐ。

**項目の範囲**: 項目の行と、それに属する続きの行（深い字下げの行、項目内のコードブロック、空行をはさまない折り返し）を 1 つの塊として
写す。#752 と #760 の項目には、字下げした補足がある。`[x]` の項目とその続きは写さない。`[x]` の下にある `[ ]` は、字下げを
詰めて写す。項目の先頭は `- [ ] ` にそろえる。`+` や、記号の後に空白が 2 つある形は、`maintainer_sweep/checklist.py` が読めないためである。

**時期の行**: 今と同じく、時期の見出しの下で `- ` から始まる行を読む。

### 3. follow-up の本文

節の順序は、今のテンプレートのとおりにする。言語は、`[output] language` の先頭の部分（`ja-JP` なら `ja`）が `ja` なら日本語、
それ以外は英語にする。見出しは `_shared/output-language.md` § 5 の表のとおり。英語の定型文は、今のテンプレートと同じにする。
日本語は次のとおり。

```markdown
<!-- kaji-follow-up-parent: [親の issue_ref] -->

## 親 Issue

- [親の issue_ref] [親の題名]

## 未完了の確認項目

[項目]

## 確認できる時期

[時期]

## 参照 docs

[参照 docs]

## 証跡の記録先

- 各確認の日時、対象環境、操作またはコマンド、観測結果をこの Issue のコメントに記録する
- 親 Issue や PR のコメントを証跡に使う場合は、その参照先をコメントに明記する
- 証跡がすべてそろった項目だけを `[x]` にする

## 完了と close 方針

- workflow はこの Issue を自動で close しない
- 保守者がすべての項目の証跡を確認し、全項目が `[x]` になった後に Issue を close する
  （保守者が計画を承認した後の `/kaji-maintainer-sweep` による close を含む）
- 未確認、失敗、または判断できない項目が 1 つでもある間は、Issue を open のままにする
```

**時期**: 決まりは今と同じ。書式は `timing.py` で判定し、読み手と書き手の判定を 1 つにする。

| 親の時期 | follow-up の時期 |
|----------|------------------|
| 正本の書式に合う行 | そのまま写す（行末の注記も） |
| 合わない行 | `- その他: 親の記載「<元の行の本文>」は標準の書き方ではない` |
| 1 行もない | `- その他: 親 Issue #<n> に確認できる時期の記載がない。` の後に、日本語は `未完了の確認項目から判断する`、英語は `Decide from the unchecked items` |

**参照 docs**: 親の完了条件の節に出てくる `docs/` 以下の Markdown のうち、更新後の main checkout に存在するものだけを、重複を除いて載せる。
1 つもなければ、今と同じく `docs/dev/workflow_completion_criteria.md` を載せる。

- 今は、本文に添付された設計書の「影響ドキュメント」なども拾っている（#759 は 15 件で、削除済みの 2 件を含む）。確認する人に要るのは、
  完了条件が名指しした文書である。ほかの文書へは、親へのリンクからたどれる。
- 実例の 14 件で試すと、3 件に 1〜3 個の文書が載り、残りは既定の文書になる。存在しない文書は 0 になる。
- `..` を含むパスは採らない。

**読み手での確認**: 起票の前に、作った本文を `maintainer_sweep` の `find_followup_parent()`・`parse_checklist()`・時期の判定で読み直す。
親の番号、チェックのない項目の数、時期の行が一致しなければ、起票せずに止まる。

### 4. 起票と再利用

- 題名の検索は `GitHubProvider.search_issues_all(labels=[], state="open")` を使う。全ページを読み、PR を除き、取得の失敗は例外になる。
  `gh issue list --limit` のように、件数の上限で途切れた結果を「候補なし」とすることがない。
- 題名は `[follow-up] <親の題名> (#<n>)`。完全に一致するものだけを候補にする。
- 起票の応答が失われた場合や、起票後の取得に失敗した場合は止まる。やり直すと、題名の検索で見つけて使う。
- 今の bash が起票の直後に行う本文の再送はしない。GitHub では、起票した時点で本文が保存されている。
- 一時ファイルは使わない。`kaji-issue-close` は `_shared/skill-tmp-resolve.md` を参照しなくなる。

### 5. ラベル

`mark_for_checkout()` を、起票でも再利用でも呼ぶ。`[watch]` の有無は、更新後の main から読む。終了コードが 0 でなければ、
その番号と理由を `reason` に入れて止まる。`finish` をやり直すと、同じ follow-up を見つけてラベルから続ける。
親の `state:done` の失敗は、今と同じく `mark-done` だけで直す。

### 6. 親への印付け

1. 直前に親を読み直す。`finish` の最初に読んだ本文と違えば、書かずに止まる。やり直すと、新しい本文から判断する
2. 元の本文をそのまま残し、末尾に空行と印の 1 行を加えて更新する
3. 更新後の本文に、印がちょうど 1 つあり、その ID であることを確かめる

読み直しから更新までの間の同時編集は防がない。申し送りの 3 で、そこまでは求めないと決まっている。

### 7. skill とテンプレート

- `SKILL.md`: 「Common: transfer of Post-workflow checks」の節と、引き継ぎの Step を消す。手順は Step 1〜4 になる。`resume` を agent が
  組み立てる文章も消え、すべての停止が「JSON の `reason` と `resume` をそのまま写す」に統一される。完了報告の表の
  `[follow_up_result]` は、JSON の値になる。
- `templates/follow-up-issue.md`: 残す。#767 自身の close と、この変更が main に入る時点で動いているほかの close が読む。
  内容がずれないように、英語の本文がテンプレートと一致することをテストで確かめる（変更の前後の同等性の確認を兼ねる）。
  #767 の close の後は誰も読まないので、消すかどうかは #710 の次の子 Issue で扱う。完了報告にもこのことを書く。

### 8. 移行の手順

1. 実例の本文を保存し、項目と時期の比較のテストを書く
2. `close_follow_up.py` と、`timing.py` の関数を作る
3. `finish` に組み込み、`--follow-up` と `mark-follow-up` を外す
4. `SKILL.md`・`output-language.md`・文書・`CHANGELOG.md` を直し、bash に固有のテストを消す

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化した内容 |
|------|------|----------------|----------------------|
| 引き継ぎをコードに移す | 移す | Issue「重要判断」（保守者の指示、2026-12-26） | `finish` の中の処理と、`close_follow_up.py` への分離 |
| コマンドの形 | `finish` に含め、`--follow-up` と `mark-follow-up` をなくす | Issue「方針」「重要判断」（AI の仮定と明記。ADR 008） | 旧引数は exit 2。確認は `review-code` |
| 判定表と使える条件 | Issue の表のとおり | Issue「完了条件」。着手前の独立レビューで合意 | 「方針」1・2 |
| 英語と日本語以外の言語 | follow-up は英語。見出しを認識できず `- [ ]` が残れば止まる | Issue「重要判断」（AI の仮定と明記） | 言語タグの先頭の部分で選ぶ |
| 対応表にない小見出しの項目 | 止めずに引き継ぎ、結果に小見出しの名前を出す | Issue が設計に委ねた。AI の仮定: 根拠は「方針」2 の実例 3 件と、`final-check` の契約。後から変えられる。`review-design` とテストで確かめる | 判定表の 5 |
| 時期の見出しの下の `- [ ]` | 止まる | AI の仮定。今のテストはこの形を「引き継ぐ項目なし」とするが、Issue の完了条件は `###` の下の `- [ ]` を黙って落とさないことを求めるので、完了条件を優先する。全 Issue 475 件に実例はない。`review-design` で確かめる | 判定表の 3。今のテストの該当する 1 例は期待値を変える |
| 時期の見出しの段 | `###` 以下のどの段でも読む | AI の仮定。書式は変えず、読み落としだけを防ぐ。`review-code` で確かめる | 判定表の下の説明 |
| 参照 docs の選び方 | 完了条件の節に出てくる、存在するファイルだけ | Issue が設計に委ねた。AI の仮定: 根拠は「方針」3 の試行。後から変えられる。`review-design` で確かめる | 既定の文書は今と同じ |
| テンプレートの扱い | この変更では残す | 設計への申し送り 1（#767 自身の close が読む） | 英語の本文との一致をテストで確かめる |
| 未決の、後から変えにくい判断 | なし | Issue「重要判断」、着手前レビュー（PASS）。設計で新しく見つかったものもない | — |

## テスト戦略

### 変更タイプ

実行時のコードの変更（refactor。公開 CLI の引数の廃止と、Issue が挙げた動作の変更を含む）。

### 今のテストで守れる範囲

対象のモジュールの coverage は 93〜98% で、`finish` の close・ラベル・一時ディレクトリの部分は、今のテストがそのまま安全網になる。
引き継ぎの部分は、今のテストが skill の bash を実行しているため、移した先を守れない。先に、次の 2 つの同等性のテストを書く。

- 実例の比較（下の Medium の最初の項目）。入力は親の本文、期待値は agent が実際に作った follow-up である
- 英語の本文と、今のテンプレートに値を入れたものとの一致

### Small テスト

- 判定表の各行: 認識できない見出し（`- [ ]` の有無、コードブロックの中だけの場合）、見出しの重複（英語と日本語の組を含む）、
  時期の見出しの下の `- [ ]`、項目なし、対応表にない小見出し、小見出しの前の通常の条件だけの場合
- 項目の範囲: 字下げした続き、項目内のコードブロック、折り返し、`[x]` との入れ子、`*` と `+`、CRLF。作った本文を `maintainer_sweep` が同じ数の項目として読むこと
- 時期: 書式に合う行・合わない行・混在・記載なし。`- 即時` を既定値にしないこと。正本の表から作ったパターンと、`timing.py` の判定が一致すること
- 印: 説明文、数字でない ID、途中の CR を数えない。行末の CR は受け入れる
- 言語: `ja`・`ja-JP`・`en`・それ以外。見出しが `output-language.md` の表と一致すること
- CLI: `--follow-up` と `mark-follow-up` が exit 2 になること。`SKILL.md` の close の呼び出しが `merge`・`cleanup`・`finish` の順で、
  parser に受理されること。`SKILL.md` に引き継ぎの bash が残っていないこと

### Medium テスト

- **実例の比較**: 「どちらも一致」の 11 件と、#561、対応表にない小見出しの #718・#663 について、親と follow-up の番号・題名・本文を保存し、
  項目と時期、題名を比べる。チェックの有無と空白の差は無視する。#561 は固定文になることも確かめる。
  保存する時点で follow-up の項目か時期が書き直されていたら、GitHub の編集履歴から起票時の本文を採り、そのことをデータに書く
- `finish` を、実際の Git repository と `gh` の代役（`tests/issue_close_helpers.py`）で動かす
  - 判定表と使える条件の組み合わせ: 印の有無と数、同じ題名の件数、closed、題名の違い、親を指す印がない・2 つある・別の親を指す
  - 失敗する箇所ごと（検索、起票、起票後の取得、ラベルの exit 2 と 3、親の読み直し、更新、更新後の確認）に、親が open のままで、
    後の操作を呼ばないこと。原因を直して `resume` のコマンドを実行すると、起票が合計 1 回のまま最後まで進むこと
  - 親の本文が途中で変わったら書かないこと。親の本文の変化が末尾の印だけであること。再利用した follow-up の本文を変えないこと
  - 一覧が 2 ページ以上のとき、後のページの候補を見つけること。PR を候補にしないこと
  - `[watch]` の有無を更新後の main から読むこと。参照 docs の有無を更新後の main で確かめること

### Large テスト

- `large_local`: 今の end-to-end のテスト（main の更新で `kaji` が壊れる場合を含む）から、引き継ぎの bash の実行を除き、`finish` だけで
  起票から close まで進むことを確かめる。写しの `kaji_harness` だけで動き、更新後の skill のファイルがなくても進むことも確かめる
- `large_forge`: 実際の GitHub で、open な Issue の全件取得が PR を含まずに読めることを確かめる（読み取りだけ）。
  起票と親の更新は、実際の repo に残る変更なので、テストでは行わない。`gh` への引数は Medium で、実際の結果は Issue の完了後の確認項目（実案件 3 件）で確かめる

### 消すテストと、引き継ぐ先

| 今のテスト | 扱い |
|------------|------|
| `test_issue_close_follow_up_id.py` | 消す。印の数え方・closed・別の親・複数の印・取得の失敗・本文の規則の記載は、上の Small と Medium に移す。ID の空や未置換、shell 変数、bash のブロックの形は、なくなる処理に固有なので移さない |
| `test_issue_close.py` の `check_follow_up` の例 | 新しい読み取りの例に移す。「引き継ぐ項目なし」から「止まる」に期待値が変わるのは 2 例だけ。時期の見出しの下に `- [ ]` がある例（判定表の 3）と、完了条件の見出しがなく `- [ ]` がある例（判定表の 1） |
| `test_check_timing_format.py` の観点 5・7 | 参照実装と skill の表ではなく、コードの結果を確かめる形にする。正本の表、テンプレート、`kaji-issue-create` の確認は残す |
| `test_issue_close_medium.py` の `--follow-up` と `mark-follow-up` の例、`transfer_resume_commands()` | 新しい `finish` の例に置き換える |

`test_issue_close_skill.py`・`test_watch_skills.py`・`test_skill_tmp_paths.py`・`test_harness_english_strings.py` は、契約の変更に合わせて直す。

長い時間がかかる受け入れ確認はない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|:----:|------|
| docs/adr/ | なし | 新しい技術選定はない |
| docs/ARCHITECTURE.md | なし | close に触れているのは、merge の証跡と一時ディレクトリだけ |
| docs/dev/ | あり | `workflow_completion_criteria.md`・`.ja.md` の「引き継ぎ」と「書式」の節。手順の正本がテンプレートと `SKILL.md` を指している箇所を直す |
| docs/reference/ | あり | `configuration.md` の `mark-follow-up` の記述（日本語版には該当する記述がない） |
| docs/cli-guides/ | あり | `issue-close.md`・`.ja.md`: 順序、`finish` の説明、判定表と使える条件、止まる条件、続け方、`follow_up_result`。`watch.md`・`.ja.md`: ラベルを付けるコマンド |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | `### BREAKING CHANGE` に、壊れる契約・判定方法（`rg -n 'close finish\|mark-follow-up' .claude/skills scripts`）・適用指針の 3 つを書く。動作の変更は `### Changed` に書く |

確認は `make verify-docs`。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|--------|----------|--------------------|
| Issue #767 の本文 | https://github.com/apokamo/kaji/issues/767 | 判定表、使える条件、動作の変更 4 点、対象外 |
| 設計への申し送り | https://github.com/apokamo/kaji/issues/767#issuecomment-8073967379 | テンプレートの読み取り、写しだけで動くこと、書き戻し、検索の失敗と 0 件の区別、読み取りの範囲、ラベルと再開、告知 |
| 今の手順 | `.claude/skills/kaji-issue-close/SKILL.md`（`309b3161`）§ Common: transfer of Post-workflow checks | 移す処理の全体。「If only the marker append fails after the Issue is created, a rerun reuses the created Issue through the exact-title search」 |
| 今の `finish` | `kaji_harness/issue_close.py` `run_finish()`・`check_follow_up()`・`_unchecked_post_workflow_items()` | 見出しとフェンスの読み方、`resume` の形 |
| 写しの範囲 | `kaji_harness/close_launcher.py` `prepare_launcher()` | 写すのは `kaji_harness` と `.kaji` の設定 2 ファイルだけ |
| 引き継ぎと書式の正本 | `docs/dev/workflow_completion_criteria.md` § Transfer to a follow-up Issue・§ Check timing formats | 印の定義、再利用の条件、5 つの書式。final-check が「update only normal completion criteria」であること（§ Lifecycle 4） |
| 見出しの対応表 | `.claude/skills/_shared/output-language.md` § 3〜5 | 「If a body has both the English heading and its Japanese counterpart for the same section, treat it as a duplicated heading」 |
| 読み手 | `kaji_harness/scripts/maintainer_sweep/`（`collect.py`・`checklist.py`・`timing.py`） | 項目は `^(\s*[-*] )\[( \|x\|X)\]` で読む。`+` と、記号の後の空白 2 つは読めない |
| 一覧の取得 | `kaji_harness/providers/github.py` `search_issues_all()` | `gh api --paginate --slurp` で全件を取り、`pull_request` を持つ要素を除き、失敗は `GitHubProviderError` になる |
| GitHub REST API | https://docs.github.com/en/rest/issues/issues#list-repository-issues | 一覧は PR も返し、`pull_request` キーで見分ける |
| GitHub CLI | https://cli.github.com/manual/gh_api | `--paginate` は全ページを取得し、`--slurp` は各ページを外側の配列に包む |
| 互換の方針 | `docs/adr/008-*.md` 決定 1〜3 | 互換レイヤを書かない。BREAKING の 3 要素。skill をまたぐ契約はコードに置く |
| テストの規約 | `docs/dev/testing-convention.md` | 大きさの定義、CHANGELOG のテストの書き方 |
| 止まった例 | https://github.com/apokamo/kaji/issues/760#issuecomment-8073471090 | 印付けの exit 127 |
| 実例の調査（2026-12-26） | `gh api "repos/apokamo/kaji/issues?state=all"`（Issue 475 件）と、Issue の表の follow-up 16 件 | 比べられる 14 件はすべて一致。対応表にない小見出しに項目が残り、引き継がれていたのは #645・#659・#661 で、どれも「ワークフロー後の確認」。時期の見出しの下の `- [ ]` は 0 件 |

# [設計] kaji-issue-implement から不要な説明と重複を整理する

Issue: #752

## 概要

`kaji-issue-implement/SKILL.md` から、正本と重なる決まりと、不要な読み方の指示を削り、`implement-quickref` を廃止する。
実装の step の動作（止まる条件、判定、checkpoint、baseline の扱い）は変えない。

## 背景・目的

### 現状の問題

Issue の候補 ①〜⑨ を、`39e0a375` と、#751・#754 を取り込んだ `3d78d5a3` で確かめた。
#751 の変更は 4 行の追加と 2 行の削除だけで、候補はすべて残っている。
同じ決まりが 2 か所にあると、片方だけが直される。読み方の指示は、#754 で改めた規約（`docs/dev/skill-authoring.md`
§ Progressive disclosure and lazy loading）が「書かない」と決めた内容である。

### 改善指標

「ベースライン計測」の値を変更後にも測る。行数とバイト数は参考値で、目標にしない。

| 指標 | 変更前 | 変更後 |
|------|--------|--------|
| M1: `SKILL.md` にある、読み方の指示の行 | 18 | 0 |
| M2: 必須の手順がないときの決まりを書いた場所 | 2 | 1 |
| M3: 予備時間の計算例 | 5 | 0 |
| M4: 時計のずれの説明の行 | 2 | 0 |
| M5: `implement-quickref` を指すファイル | 11 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。変更前の値は `3d78d5a3` のもの。

```bash
F=.claude/skills/kaji-issue-implement/SKILL.md
# M1: 18
grep -cEi 're-read|only once|at this point|partially|do not `cat`|shell `cat`|Read \*\*only|only the (target|linked) sections?|read only the' $F
# M2: 2
grep -c 'missing-procedure report' $F
# M3: 5
grep -oE 'T=[0-9]+ → R=' $F | wc -l
# M4: 2
grep -cE 'monotonic|clock corrections' $F
# M5: 11（quickref 自身の 2 ファイルを含む）
git grep -l implement-quickref -- .claude docs kaji_harness tests README.md README.ja.md AGENTS.md | wc -l
# 参考値: SKILL.md は 310 行・21,621 バイト、quickref は英語版と日本語版が 42 行ずつ
wc -lc $F docs/dev/implement-quickref.md docs/dev/implement-quickref.ja.md
```

`grep -c` と、一致がない `git grep` は、0 件のとき終了コード 1 を返す。値だけを見る。

## インターフェース

公開インターフェースは変えない。対象は、判定（`PASS` / `RETRY` / `BACK` / `ABORT`）、verdict marker、`kaji` の CLI、
workflow YAML、Issue に投稿するコメントの形式である。

### 入力

- workflow から: 今の context 変数。Step 1 で `worktree_dir` を使うので、入力の表に 1 行加える（harness は今も渡している）。
- 手での起動: 今と同じ `$ARGUMENTS = <issue_id>`。作業場所は、今と同じく Issue 本文から求める。

### 出力

今と同じ。commit、Pre-Handoff Review のコメント、実装完了報告、checkpoint のコメント、判定。

### 使用例

`/kaji-issue-implement 752`、または `dev.yaml` の `implement`。どちらも起動方法は変わらない。

## 制約・前提条件

- Step の番号（1、1.5、2、2.5、2.6、2.7、2.8、3〜7、7.5、8、8.5、9、10）を変えない。`docs/dev/`、`_shared/`、`kaji-issue-review-code` が番号で指している。
  Step 7 の中の「7a」「7b」は、`SKILL.md` の中からしか参照されていないので、なくしてよい。
- skill は英語で書き、kaji 固有のコマンドや規約を書かない（`tests/test_project_procedures.py`）。
- 既存の契約テストが固定する文面を残す。
  - `missing-procedure report` と `before running the tests or committing`（それぞれ途中で改行しない）
  - Step 8.5 の見出し、`After the commit`、`references/pre-handoff-review.md` へのリンク、`once`
  - `kaji verdict publish`、`$ARGUMENTS`、`Disposition table`、`design_dir` の求め方、verdict の例
- 次は変えない（Issue の「混在させないもの」）: Step 10、Step 8.5 で行う内容と `references/pre-handoff-review.md`、`_shared/implement-by-type/`、Step 5、ほかの skill。
- ①〜⑨ に当たらない記述は、言い換えない。差分を候補ごとに確かめられるようにするためである。
- Issue のコメントにある試作は使わない。残り時間を確かめる時点や、Green の時点の比較が消えている。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/kaji-issue-implement/SKILL.md` | ①〜⑨ の整理 |
| `docs/dev/implement-quickref.md`、`docs/dev/implement-quickref.ja.md` | 削除 |
| `docs/README.md`、`docs/README.ja.md` | quickref の行を削る |
| `docs/dev/development_workflow.md`、`docs/dev/development_workflow.ja.md` | 「At start, … reads implement-quickref」の文を直す |
| `docs/dev/documentation_update_criteria.md`、`docs/dev/documentation_update_criteria.ja.md` | 「現行の実装用 quickref は…」の段落だけを削る |
| `kaji_harness/distribution/allowlist.toml` | `bundle` と `reference` から 1 行ずつ削る |
| `tests/test_distribution_medium.py` | `test_implement_quickref_chain` を置き換える |
| `tests/test_skill_implement_contract.py` | 新規。変更の前後で同じ契約を確かめる |
| `CHANGELOG.md` | Unreleased の `Changed` |

`experiments/wf-token-usage/baseline.md` と過去の `draft/design/` は、当時の記録なので直さない。

## 方針

### 1. 候補ごとの扱い

①〜⑨ はすべて整理する。整理せずに残す候補はない。候補の中に混ざっている条件は、次のとおり残す。

| 候補 | 削るもの | 残すものと、その場所 |
|------|----------|----------------------|
| ① 既知の失敗があるときの gate | Step 7 の 7a・7b のうち、`project-procedures.md` § Baseline artifact と同じ説明 | Step 7: 正本へのリンクと、下の「Step 7」の境界条件。Step 4: Green の時点の比較 |
| ② 手順がないときの扱い | Step 3 と Step 7 の同じ文 | Step 2.7 の 1 か所。テストの実行と commit の前に止まる |
| ③ 時計のずれ | Step 1.5 の 4 の説明 | なし。正本は `workflow-authoring.md` § Timeout and attempt deadline |
| ④ quickref | 2 ファイルと、`SKILL.md` の「Loading policy」 | 下の「2. quickref の廃止」 |
| ⑤ 締切と残り時間の計算 | Step 1.5 の冒頭の説明と、`date -u` での計算方法 | Step 1.5 の 4: 確かめる時点（長い作業の前、Steps 3–8.5 の境界）と、足りないときの扱い |
| ⑥ 予備時間の計算例 | 例 5 つと、25% の補足 | Step 1.5 の 3: R の式。4: 見積もり + R と残り時間の比較 |
| ⑦ 作業場所 | workflow からの起動でも Issue 本文から求めること | Step 1: `worktree_dir` を使う。ない場合は手での起動として `worktree-resolve.md` に従う。その場所がなければ止まる |
| ⑧ 読み方の指示 | 一度だけ、読み直さない、一部だけ、この時点で初めて、`cat` しない | 各 Step の「どの資料を何に使うか」。判定に影響する範囲は節の名前で示す |
| ⑨ 工程の一覧 | 1 行 | なし |

⑧ と同じ言い回しは、候補の行番号にない場所にもある。Step 2.6 の表の「at this point」3 か所と、Step 2.7 の `test` の行の「read only the linked sections」である。
残すと同じ skill の中で書き方がそろわないので、一緒に直す。どの資料を使うかは変わらない。

### 2. quickref の廃止

廃止する。案内する先は各 Step にあり、正本ではないと自分で書いている。残すと、`SKILL.md` と英語版・日本語版をそろえる作業が続く。
quickref か「Loading policy」にしかない決まりは、次の場所へ移す。

| 決まり | 移す先 |
|--------|--------|
| `worktree` の手順の実行 | Step 2.7。最初の `test` / `commit` のコマンドより前に行う。失敗したときの扱いは `project-procedures.md` § Worktree preparation に従う |
| Issue の範囲外の変更を混ぜない | Common rules。今は Step 8 に「無関係な変更を stage しない」だけがある |
| 決まりの文面は正本の文書が優先する | Common rules |
| docs の更新の要否を判断する節の名前 | Step 6。§ Cases that often require an update と § Cases where docs-only should stop |
| 外部入力を Pydantic で検証する | 移さない。kaji の規約で、`AGENTS.md` の Always-Apply Rules にある |
| kaji のテスト規約とコード規約の場所 | 移さない。`test` / `develop` の手順から届く |
| そのほかの規律と「状況 → 正本」の行 | 移さない。冒頭の文と、Step 1、2.5〜2.7、7、7.5、8.5、9、Common rules に同じ内容がある |

`workflow_guide.md` を見る条件（全体の流れか戻り先が分からないとき）は、Step 2.7 に今のまま残す。

### 3. 書き換える箇所の形

意味が変わりやすい 4 か所は、次の形にする。同じ条件を保てば、語句は実装で調整してよい。

**Step 1**

```text
Use [worktree_dir] from the context variables. In a manual run, resolve it with _shared/worktree-resolve.md.
If the directory does not exist, stop with ABORT and point to /kaji-issue-start [issue_id].
```

**Step 1.5**（冒頭と 3、4。項目 1、2、5〜8 は変えない）

```text
So that progress is not lost to the deadline given in the prompt, manage the remaining time with the following rules.

3. Reserve time R (commit, Issue comment, verdict): R = min(max(300 seconds, 0.1 × T), 0.25 × T) (T = step_timeout_seconds).
4. Check points: (i) before a long-running task such as (今の 4 つの例), (ii) each boundary of Steps 3–8.5.
   If "estimated duration + R > remaining time", do not start a new long-running task; move to the checkpoint of item 7.
   (見積もり方の文は今のまま)
   If the remaining time is already < R at a boundary, do no new commit or verification and move immediately to a minimal checkpoint.
```

**Step 2.7**（正本の一覧。`test`・`develop` の規約、完了条件、`workflow_guide.md` を使う場面も残す）

```text
- Resolve develop / test / commit / worktree with _shared/project-procedures.md.
- If test or commit is missing, stop before running the tests or committing and return ABORT with the missing-procedure report of that document.
- If develop is missing, write "develop: not defined" in the report and continue.
- Before the first test / commit command, run the worktree procedure (§ Worktree preparation).
```

**Step 7**

```text
Run every command of the resolved commit gate in [worktree_dir]. A failing command is a failed gate: do not commit.
If a command only checks, fix with the command the repository documents and run it again.
Keep the commands, their sources, exit codes and full output of this one run for Step 9; do not run them again to get evidence.

How the baseline artifact changes the gate: _shared/project-procedures.md § Baseline artifact.
With known_failures, also:
- Do not omit any other command or target of the gate.
- The comparison must report no regressions. An empty result or the exit code alone is not success.
- If the comparison is impossible (for example a missing or stale baseline), stop.
```

Step 4 の「Green の時点でも、比較で regression がなくなるまで直す」は残し、参照先を「Step 7b」から「Step 7」に変える。

### 4. 動作が変わらないことの対応表

変更後の `SKILL.md` を、この表で 1 件ずつ確かめる。

| 条件 | 今の扱い | 変更後の場所 |
|------|----------|--------------|
| type ラベルがない、または複数ある | `ABORT`、`/kaji-issue-review-ready` へ | Step 2.6（変更なし） |
| `type:docs` | `ABORT`、`/kaji-i-doc-update` へ | Step 2.6（変更なし） |
| 設計書が 0 件、または 1 つに決められない | 実装せず、設計へ戻す | Step 2 の 3（変更なし） |
| `test` か `commit` の手順がない | テストの実行と commit の前に `ABORT` | Step 2.7（Step 3 と 7 から移す） |
| 比較の手順が文書にない | `ABORT`（`no_entry`） | Step 7 から正本へのリンク。正本に同じ決まりがある |
| 既知の失敗との比較ができない | 止まる | Step 7 |
| 差し戻しの記録を読めない | `ABORT`。終了コードと stderr を証跡に書く | Step 2.8（変更なし） |
| gate のコマンドが失敗した | commit しない | Step 7 |
| 作業場所がない | 止まり、`/kaji-issue-start` を案内する | Step 1。判定を `ABORT` と明記する |
| baseline がない、検証に失敗する、HEAD の祖先でない | 止まり、baseline の再実行を勧める | Step 2.5 |
| `clean` / `not_applicable` | 続ける。gate を全部実行し、既知の失敗を認めない | Step 2.5 と Step 7 |
| `known_failures` | `--evaluate` で止まるか判断する。Green と commit 前に比較する | Step 2.5、4、7 |
| `blocked` / `invalid` | 止まる | Step 2.5 |
| checkpoint の引き継ぎ、判定の選び方、手順、cycle の上限 | Step 1.5 の 2、5〜8 | 同じ場所（変更なし） |
| 予備時間、確かめる時点、始めてよい作業 | Step 1.5 の 3、4 | 同じ場所（説明だけを削る） |
| 差し戻しの処置表。checkpoint を挟む場合も含む | Step 2.8 と Step 9 | 同じ場所（変更なし） |

`test` / `commit` がないときに止まる位置は、Step 3 の「テストを書いた後、実行する前」から Step 2.7 に早まる。
判定と報告の内容は同じで、テストの実行と commit の前という条件も満たす。

### 5. 導入先の repo への影響

配布では、`bundle` の文書は `.kaji/docs/` に置かれ、リンクもそこへ書き換わる。`SKILL.md` が指す
`baseline-check.md`、`documentation_update_criteria.md`、`workflow_completion_criteria.md` は `bundle` のまま残す。

廃止した `.kaji/docs/dev/implement-quickref.md` は、`kaji update` が削除する。導入先で編集していた場合は `edited` の
競合として止まる。#711 で subagent の定義を廃止したときと同じ扱いなので、`CHANGELOG.md` に同じ形で書く。
CLI、設定、判定の契約は変わらないので、BREAKING にはしない。

### 6. docs の直し方

- `development_workflow`: 「開始時に quickref を読み、部分 Read する」を、「各 Step が指す正本を使う」に直す。後半の、baseline と Pre-Handoff Review と報告の正本の説明は残す。
- `documentation_update_criteria` § Syncing quickrefs with the source of truth: 一般の決まりは残す。`skill-authoring.md` の「If a quickref is provided, …」が、この文書に同期の責任を書くよう求めているためである。

### 7. 進め方と戻し方

1. `tests/test_skill_implement_contract.py` を書き、変更前の `SKILL.md` で通ることを確かめる。
2. `SKILL.md` を直し、同じテストが通ることを確かめる。
3. quickref、allowlist、docs、配布のテスト、`CHANGELOG.md` を直す。
4. M1〜M5 を測り直し、4 の表を確かめる。

quickref の削除と、それを指す記述の修正は、同じ commit に入れる。別にすると、リンク切れの状態が残る。
実案件で問題が出たら、1 と 4 の表で該当する記述を特定し、その記述だけを戻す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 何を基準に整理するか | skill の規約に照らして候補を選び、動作は変えない | 人の決定: Issue #752「重要判断」1 行目（保守者の承認、2026-12-25） | 候補ごとの削るもの・残すものと、条件の対応表 |
| ①〜⑨ を、#710 の「外す要素 1 つ」と数えること | 1 つと数え、比較の結果と採否も ①〜⑨ をまとめて 1 件で記録する | AI の仮定（同 1 行目）。根拠: #710「段階 4」の「1 つの skill の、動作を変えない整理を、外す要素 1 つと数える」。確認: `review-code` が、この前提（対象が 1 つの skill で、動作が変わらない）を差分で確かめる | 対象が 1 つの skill であることは「変更スコープ」、動作が変わらないことは「方針」4 の対応表と照合する。前提に合わない変更は、本 Issue から外す |
| 行数の扱い | 目標にも完了条件にもしない | 人の決定: 同 2 行目（保守者の指摘、2026-12-25） | 行数とバイト数は参考値だけにする |
| quickref の存廃 | 廃止する | AI の仮定（同 3 行目「廃止を第一候補とし、設計で決める」）。根拠: 固有の決まりが少なく、すべて移せる。確認: `review-design`、`review-code`。revert で戻せる | 決まりの移し先の表、`kaji update` での扱い |
| 実案件 5 件を待たないこと | 待たない。問題が出たら記述の単位で戻す | 進めることは人の決定（同 4 行目、保守者の指示、2026-12-25）。戻し方は AI の仮定 | 「方針」7 |
| 候補の行番号にない、⑧ と同じ言い回し | 一緒に直す | AI の仮定。根拠: Issue の改善指標「不要な読み方の指示がなくなる」。確認: `review-code` | Step 2.6 の 3 か所と、Step 2.7 の `test` の行 |
| 作業場所がないときの判定 | `ABORT` と明記する | AI の仮定。根拠: 今は「止まる」とだけ書かれ、verdict の表で当てはまるのは前提条件の違反の `ABORT` だけである。`kaji-issue-design` Step 1 も同じ。確認: `review-code` | Step 1 |
| 契約テストの範囲 | ほかの場所と食い違うと壊れる 3 点だけを恒久テストにする | AI の仮定。根拠: テスト規約の、恒久テストを足す条件。確認: `review-design` | 「テスト戦略」 |

未決の one-way door はない。公開インターフェースと永続データは変わらず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill と docs の文章）と、packaging-only（配布する文書の一覧）。`kaji_harness/` の処理は変えない。

### 既存のテストで確かめられること

- `test_project_procedures.py`: 手順がないときの `ABORT` の記述と、kaji 固有の手順がないこと
- `test_skill_pre_handoff_review.py`、`test_skill_rebuttal.py`、`test_skill_read_verdicts_contract.py`: Step 8.5、処置表、差し戻しの読み方
- `test_skill_harness_adaptation.py`、`test_skill_verdict_publish.py`、`test_skill_design_contract.py`: verdict の例、入力、`design_dir`
- `test_distribution_medium.py`: 導入先でリンクが切れないこと、allowlist と実物の一致

Step の番号、baseline の結果の種類、予備時間の式を確かめるテストはない。どれも別のファイルと食い違うと壊れ、リンク検査では見つからない。

### 恒久テスト

#### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、規約上 Medium に当たる。

#### Medium テスト

`tests/test_skill_implement_contract.py`（新規）。変更前の `SKILL.md` でも通る形で書き、変更の前後をつなぐテスト（bridging test）にする。

- Step の番号が「制約・前提条件」の一覧と一致し、この順に並んでいる。
- Step 2.5 が、`kaji_harness.baseline.BaselineStatus` のすべての値を扱っている。値はコードから取る。
- Step 1.5 の予備時間の式が、`kaji-issue-design` の式と同じである。設計が示す「timeout に収まる根拠」は、同じ R を前提にしている。

`tests/test_distribution_medium.py` の `test_implement_quickref_chain` は、次の内容に置き換える。

- 導入先に置いた `kaji-issue-implement/SKILL.md` が `.kaji/docs/dev/` の `baseline-check.md`、`documentation_update_criteria.md`、`workflow_completion_criteria.md` を指し、3 つとも実在する。
  既存のリンク検査だけでは、これらが `bundle` から `reference`（GitHub の URL）に移っても気づけない。

#### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。

#### ほかの恒久テストを足さない理由

止まる条件の文面と、削った記述の不在は、恒久テストにしない。テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. 参照切れは `make verify-docs` と配布のテストで、手順がないときの `ABORT` や差し戻しの読み方は既存の契約テストで見つかる。
3. 残りの条件は `SKILL.md` の中だけで完結する。文面を固定しても語句の変更で落ちるだけで、agent が止まるかどうかは分からない。
4. 代わりに、「方針」4 の対応表を 1 件ずつ確かめ、結果を実装完了報告に残す。`review-code` が同じ表で確かめられる。

実装の質が落ちないかは、テストでは確かめられない。Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を使って見る。

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| 新しい契約テストを、変更前の `SKILL.md` と変更後の `SKILL.md` で実行 | 両方で通る |
| `make check` | lint、format、型、workflow の検証、全テスト |
| `make verify-docs` | 文書のリンクと anchor が切れていない |
| `make verify-packaging` | 配布物に quickref がなく、内容が allowlist と一致する。使い捨ての venv を使うので、共有の `.venv` には影響しない |
| M1〜M5 の再計測 | 「改善指標」の変更後の値になる |
| `git diff` を「方針」1〜4 の表と突き合わせる | 消えた決まりがなく、候補に当たらない記述が変わっていない |
| 英語版と日本語版の突き合わせ | 3 組の docs で、同じ内容が両方に反映されている |

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `docs/README`、`docs/dev/development_workflow`、`docs/dev/documentation_update_criteria` | あり | quickref を指している |
| `CHANGELOG.md` | あり | 配布している skill と文書の変更 |
| `docs/dev/skill-authoring` | なし | Step 1.5 を例に挙げた箇所は、そのまま正しい。quickref の決まりは一般のもの |
| `docs/dev/baseline-check`、`docs/dev/workflow-authoring`、`docs/dev/workflow_completion_criteria` | なし | 正本として使う側で、内容は変わらない |
| `docs/adr/`、`docs/ARCHITECTURE.md` | なし | 技術選定と構成は変わらない |
| `docs/reference/`、`docs/cli-guides/` | なし | 規約、設定、CLI は変わらない |
| `AGENTS.md`、`README.md` | なし | quickref を指していない。skill の名前と役割も変わらない |

`templates/implement-report.md` の冒頭にも「Read this template only just before … Step 9」とある。Issue の対象に入っていないので直さない。

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #752 の本文 | https://github.com/apokamo/kaji/issues/752 | 候補 ①〜⑨、完了条件、対象スコープ、重要判断の正本。試作は「そのまま採用しない」 |
| 親 Issue #710「段階 4」「進める条件」「完了条件」 | https://github.com/apokamo/kaji/issues/710 | 「1 つの skill の、動作を変えない整理を、外す要素 1 つと数える」「1 つの子 Issue で外す要素は 1 つにする」「外した要素ごとに、比較の対象・結果・採否の記録がある」 |
| 現在の手順 | `.claude/skills/kaji-issue-implement/SKILL.md`（`3d78d5a3`） | 変更前の条件。対応表の「今の扱い」の出典 |
| 廃止する文書 | `docs/dev/implement-quickref.md` | 「Do not duplicate the details, exceptions, or thresholds of rules here」。正本ではなく案内である |
| skill の規約 | `docs/dev/skill-authoring.md` § Progressive disclosure and lazy loading | 「Leave how to read to the agent: do not write whether to read a file in part or in full, when to re-read it, or that it is read for the first time」「Name the range to refer to … only when the range changes the judgment」 |
| 同上 | 同 § Writing skills that work both manually and via the harness | 「**Priority**: context variables > `$ARGUMENTS`」。`worktree_dir` を優先する根拠 |
| 開発手順の正本 | `.claude/skills/_shared/project-procedures.md` § When a required procedure is missing、§ Worktree preparation、§ Baseline artifact | 「Resolve each category once per step and reuse the result」「If no comparison procedure is documented, stop with `ABORT` as a missing required procedure (`no_entry`)」。① と ② を移せる根拠 |
| 締切の prompt | `kaji_harness/prompt.py` の `deadline_section` | 「It will not be extended.」「Run `date -u …` before any long-running work and at each major phase boundary」。⑤ が毎回渡されている |
| 締切の正本 | `docs/dev/workflow-authoring.md` § Timeout and attempt deadline | 「Limits of wall-clock estimation」に、時計のずれと R の関係がある。③ の正本 |
| 予備時間を使う側 | `.claude/skills/kaji-issue-design/SKILL.md` Step 2「Long-running acceptance」 | 同じ式 `R = min(max(300 seconds, 0.1 × T), 0.25 × T)` |
| baseline の結果の種類 | `kaji_harness/baseline.py` の `BaselineStatus` | `clean` / `known_failures` / `blocked` / `invalid` / `not_applicable` |
| 配布の決まり | `docs/dev/distribution.md` § Selecting assets、`kaji_harness/distribution/_builder.py` | `bundle` は `.kaji/docs/` に置き、`reference` は版を固定した URL にする。一覧にある文書がなければ `broken_reference` になる |
| 導入先での更新 | `docs/guides/adopting-kaji.md` の `kaji update` の表 | 「remove (the asset was retired)」。編集済みなら「conflict: edited」 |
| テスト規約 | `docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only changes、§ Permanent regression tests | 恒久テストを足さない 4 条件と、足す条件（「add a new regression signal that existing gates cannot detect」） |

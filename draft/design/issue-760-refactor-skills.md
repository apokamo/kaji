# [設計] 種類別の実装の案内から、共通の手順との食い違いと重複をなくす

Issue: #760

## 概要

`kaji-issue-implement` が読む種類別の案内（`feat.md`・`bug.md`・`refactor.md`）を、共通の手順（`SKILL.md`）と食い違わず、重ならない内容にする。
合わせる先は `kaji-issue-review-code` と規約がすでに求めている動作に限り、公開インターフェースは変えない。

以下、「案内」は `.claude/skills/_shared/implement-by-type/` の 3 ファイル、`SKILL.md` は `kaji-issue-implement` のもの、行番号は `834eb6b8` のものを指す（着手時の `0d328561` でも同じ内容）。

## 背景・目的

### 現状の問題

担当は、案内と `SKILL.md` の両方を読む。Issue の ①〜⑥ では 2 つの指示が両立せず、どちらに従うかも書かれていない。
⑦〜⑪ は、`SKILL.md` や repo の手順と重なる説明か、一般的な作法の説明である。
どちらも、`834eb6b8` のファイルで行を 1 つずつ確かめ、Issue の記載どおりに残っていた。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」の表と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|------|:------:|:------:|
| M1（①）: OB を確かめるように書いた行 | 3 | 0 |
| M2（②）: `SKILL.md` Step 5 にある、bug の扱い | 0 | 1 以上 |
| M3（③・⑨）: `SKILL.md` Step 3 にある、安全網と実際の障害ログの扱い | 0 | 1 以上 |
| M4（④）: 案内が commit の分け方を決めている行 | 1 | 0 |
| M5（⑤）: 設計書に戻って方針を直すとする行 | 1 | 0 |
| M6（⑥）: 既知の失敗を考えずに、失敗をすべて動作の変化とする行 | 2 | 0 |
| M7（⑦）: 文書の更新と gate の Step | 6 | 1（bug の文書） |
| M8（⑧）: 案内にある、テストの大きさの印 | 6 | 0 |
| M9（⑨）: 案内に写した、代える条件の本文 | 1 | 0 |
| M10（⑩）: Pre-commit checklist | 3 | 0 |
| M11（⑪）: 一般的な作法の説明 | 3 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。変更前の値は `0d328561` で測った。

```bash
I=.claude/skills/_shared/implement-by-type
D=.claude/skills/_shared/design-by-type/bug.md
S=.claude/skills/kaji-issue-implement/SKILL.md
# M1: 3（implement 側 2、design 側 1）
cat $I/bug.md $D | grep -cE 'asserts? "?the OB'
# M2: 0
sed -n '/^### Step 5: /,/^### Step 6: /p' $S | grep -c 'bug'
# M3: 0
sed -n '/^### Step 3: /,/^### Step 4: /p' $S | grep -ciE 'safety net|real (failure )?log'
# M4: 1
grep -c 'commit in small pieces' $I/refactor.md
# M5: 1
grep -c 'revise the approach' $I/refactor.md
# M6: 2
grep -cE 'Even one FAIL|FAIL = a behavior' $I/refactor.md
# M7: 6
cat $I/*.md | grep -cE '^### Step .*(Update docs|Quality gate)'
# M8: 6
cat $I/*.md | grep -oE '`(small|medium|large)`' | wc -l
# M9: 1
grep -c 'after-the-fact convenience' $I/bug.md
# M10: 3
cat $I/*.md | grep -c 'Pre-commit checklist'
# M11: 3
cat $I/*.md | grep -cE 'YAGNI|excessive abstraction|Boundary values'
# 参考値: feat 78 行、bug 80 行、refactor 91 行、合計 12,492 バイト
wc -lc $I/*.md
```

`grep -c` は 0 件のとき終了コード 1 を返す。値だけを見る。

## インターフェース

公開インターフェースは変えない。対象は、判定、verdict marker、`kaji` の CLI、workflow YAML、種類と案内の対応（`SKILL.md` Step 2.6）、Issue に投稿するコメントの形式である。

### 入力

今と同じ。`SKILL.md` が、`type:` ラベルに応じて案内を 1 つ読む。

### 出力

今と同じ。commit、Pre-Handoff Review のコメント、実装完了報告、判定。種類ごとの証跡の中身も変わらない。

### 使用例

`/kaji-issue-implement 760`、または `dev.yaml` の `implement`。起動方法は変わらない。

### 内部の役割分担

| ファイル | 決めること |
|----------|------------|
| `SKILL.md` | 種類によらない進め方。種類で扱いが分かれる箇所（Step 3 と 5）は、分かれることをその場に書く |
| 案内 | その種類に固有の進め方と証跡だけ |
| repo の `develop` / `test` / `commit` 手順 | コード規約、テストの大きさ、gate、commit の分け方 |

## 制約・前提条件

- skill は英語で書き、kaji 固有のコマンドや規約を書かない（`tests/test_project_procedures.py`）。
- `refactor.md` は、`skill-tmp-resolve.md` へのリンクと、引用符で囲んだ `"[skill_tmp_dir]/…"` を残す（`tests/test_skill_tmp_paths.py`）。
- `SKILL.md` の Step の番号と見出しは変えない（`tests/test_skill_implement_contract.py`）。
- ①〜⑪ に当たらない記述は言い換えない。差分を項目ごとに確かめられるようにするためである。
- 新しい決まり、停止条件、差し戻しの動作は足さない。refactor の目標未達以外の `BACK` は扱わない（Issue のコメント「着手前の独立レビュー」の 1）。
- `kaji-issue-review-code` の観点と `docs/dev/workflow_completion_criteria.md` は変えない。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/_shared/implement-by-type/feat.md` | ⑦・⑧・⑩・⑪ |
| `.claude/skills/_shared/implement-by-type/bug.md` | ①・⑦〜⑪ |
| `.claude/skills/_shared/implement-by-type/refactor.md` | ③〜⑦・⑩ |
| `.claude/skills/kaji-issue-implement/SKILL.md` | Step 3 の 199 行（③・⑨）、Step 5 の 217 行（②） |
| `.claude/skills/_shared/design-by-type/bug.md` | 91〜92 行だけ（①） |
| `CHANGELOG.md` | Unreleased の `Changed`。配布する skill の変更なので書く |

案内の Step の番号を指す記述は、案内の中にしかない（`git grep -nE 'Step (F|B|R)[0-9]'` で確かめた）。削った後は番号を詰める。

## 方針

### 1. 食い違い ①〜⑥

変更後に、担当がすることを 1 つに決める。

| | 変更後にすること | 書く場所 |
|---|---|---|
| ① | 再現テストは EB を確かめる形で書く。修正前に OB が原因で失敗し、修正後に合格する。修正前に合格したら、再現条件を見直す。OB を確かめてから書き換える方法は削る | `bug.md` B1、`design-by-type/bug.md` 91〜92 |
| ② | bug では、Step 5 の改善をしない。テストが通ることの確認だけをする | `SKILL.md` Step 5、`bug.md` B2（変更は最小） |
| ③ | テストを変更の前に書くことは共通。変更前に確かめる結果は、feat と bug が「失敗する」、refactor の安全網が「合格する」。既存のテストで足りるときは足さず、根拠を報告に書く | `SKILL.md` Step 3、`refactor.md` R2 |
| ④ | 段階ごとにテストを通す。commit の分け方は repo の `commit` 手順に従う | `refactor.md` R3 |
| ⑤ | 下の「目標に届かないとき」 | `refactor.md` R5 |
| ⑥ | baseline が `known_failures` なら、`SKILL.md` Step 7 の比較で判定する。安全網の失敗と新しい失敗は認めず、原因を見つけて直す。それ以外の baseline では、今と同じく全件の合格を求める | `refactor.md` R4 |

**目標に届かないとき（⑤）**: 次の 3 つのどれかに決まる。どの場合も、設計書は書き換えず、範囲外の変更は足さない。

| | 場合 | すること | 報告 |
|---|---|---|---|
| a | 設計の範囲で直せる | 実装を直して測り直す | 通常の完了報告 |
| b | 設計を変える必要があり、今の変更は gate を通る | 共通の手順の Step 7〜9 を省かずに行い、判定だけを `BACK` にする | Step 9 の完了報告。commit があるので Step 8.5 も普段どおり行え、必須の照合結果とリンクがそろう。変更前後の測定値と、設計を変える理由を加える |
| c | 設計を変える必要があり、変えない限り gate も通せない | 自分の変更だけを退避してから `BACK` を返す（下記） | 作業報告のコメント（`SKILL.md`「Verdict output」） |

gate の失敗が実装で直せるものなら、c ではない。Step 7 のとおり直してやり直し、通れば b になる。直しきれずに試行を終えるときの判定も、今の表の `RETRY`（「Test failures and the like」）のままである。
c は、例えば承認済みの分割方針では複雑さの上限を守れないと分かったときである。

R4 でテストは通っているので、普通は b になる。b では commit が残るので、次の `baseline` は有効な記録を再利用して合格し、`design` は Step 1.7（差し戻しからの再開）に進む。
担当外の変更は、同じファイルの中にあっても commit に含めない（Step 8 の「do not stage unrelated changes」）。作業ツリーに残っていても、実装の commit があるので `baseline` は止まらない。

**c の退避**:

1. Step 8 と同じ基準で、自分の変更だけを stage する。新規と削除も含める。同じファイルに担当外の変更があれば、変更のまとまり（hunk）ごとに分ける。
2. `git stash push --staged -m "<issue_id>: <内容>"` を実行する。stage したものだけが保存され、作業ツリーから外れる。担当外の変更は、同じファイルの中のものも含めて動かない。
3. stash はほかの worktree と共有なので、付けたメッセージで `git stash list --format='%H %gs'` から自分の SHA を引く。
4. `BACK` を返す。報告に書くのは、測定値、設計を変える理由、通らなかった gate の出力、退避した SHA、作業ツリーに残した変更である。commit がないので、Step 8.5 と 9 には当たらない。

自分の変更は作業ツリーに残らないので、実装の commit がなくても、次の `baseline` は自分の変更が原因の `dirty_worktree` では止まらない。

退避できなかったとき（担当外の変更と行が重なる、git が `--staged` に対応しない、など）も、変更を消さず、`BACK` のまま、その状態を報告に書く。
このときと、担当外の変更が残っているときは、実装の commit がなければ `baseline` が `dirty_worktree` で止まる。これは持ち主の分からない変更を守る今の動作で、⑤ では変えない。消して進めるより、止まって報告が残るほうを選ぶ。
`baseline` は変更のない作業ツリーでしか測らないので、担当外の変更が残るのは、この試行の途中でほかの人が編集したときだけである。

### 2. 重複と不要な説明 ⑦〜⑪

すべて整理する。整理せずに残す候補はない。残すものは、Issue の「残すもの」の列に従う。

| | 削るもの | 残すものと、その場所 |
|---|---|---|
| ⑦ | `feat.md` F7・F8、`bug.md` B6、`refactor.md` R6・R7 の全体。`bug.md` B5 の CHANGELOG の行 | `bug.md`: OB を正しい動作として書いている文書を EB に直すこと（61〜62） |
| ⑧ | `feat.md` F2・F4・F5、`bug.md` 21〜25 | なし。大きさと印は `SKILL.md` Step 3 と repo の `test` 手順が決める |
| ⑨ | `bug.md` 31〜37 の条件の本文 | `bug.md` B1: 代えられること、回帰テストと修正後の合格は要ること、条件の正本へのリンク。`SKILL.md` Step 3: この場合は修正前の失敗の確認を求めないこと |
| ⑩ | 3 つの Pre-commit checklist | 下の「3.」の表 |
| ⑪ | `feat.md` F3・F6、`bug.md` B4 | なし |

⑨ のリンク先は `docs/dev/workflow_completion_criteria.md` § Items to check additionally per type とする。
配布の一覧で `bundle` に入っており、導入先では `.kaji/docs/dev/` に置かれ、リンクも書き換わる。

### 3. 案内にだけ書かれていた決まり

⑦〜⑪ の対象のうち、案内の外に同じ文がないものを、1 件ずつ決めた。

| 元の記述 | 扱い | 理由 |
|----------|------|------|
| `feat.md` 40: mock を使うなら Large に上げる | 削る | テストの大きさは repo の `test` 手順が決める。kaji の規約（`testing-size-guide.md`）は、mock した外部 API を Small、mock とファイル出力を Medium としていて、合わない |
| `feat.md` 49: skip しない | 削る | `SKILL.md` 202 が、環境の都合での skip を禁じている |
| `feat.md` 60〜64、`refactor.md` 71〜74: 文書の種類ごとの更新条件 | 削る | どの文書を直すかは設計書の「影響ドキュメント」が決め（Step 6）、迷うときの正本は `documentation_update_criteria.md` である |
| `feat.md` 74: 使用例のとおりに呼ぶテスト | 残す（F1） | feat に固有の進め方 |
| `feat.md` 75: use case の受け入れテスト | 残す（独立した Step にする） | feat の証跡。「Large が要る場合」の限定は削る。正本の `workflow_completion_criteria.md` に限定がなく、大きさは設計書のテスト戦略が決める |
| `feat.md` 76〜78: 依存の登録、`Any` の理由、ログの書き方 | 削る | repo の `develop` 手順が決める。kaji では `type-hints.md` と `python-style.md` にある。`Any` は `kaji-issue-review-code` の共通の観点 3 も見る |
| `bug.md` 54〜57: 境界値などのテストを足すとよい | 削る | 任意の勧めで、必要なテストは設計書が決める。設計が不要としたテストを独断で足すことは `SKILL.md` 202 が禁じている |
| `bug.md` 63: CHANGELOG | 削る | `design-by-type/bug.md` 98 が設計の「影響ドキュメント」に入れるよう求め、Step 6 で直す |
| `bug.md` 73〜75: 修正前の失敗と修正後の合格のログ | 残す（B1 と B3 に、報告に載せる証跡として書く） | bug の証跡 |
| `bug.md` 76: 再現手順とテストの一致 | 残す（B1 に含める） | bug に固有の進め方 |
| `bug.md` 77・78 | 削る | 同じ内容が B3（影響するモジュール全体）と B2（変更は最小）にある |
| `bug.md` 79: 設計書に挙げた、同じ原因の箇所も直す | 残す（B2 に移す） | `kaji-issue-review-code` の観点 C |
| `refactor.md` 84: 変更前後の値を報告に載せる | 残す（R1 と R5） | refactor の証跡 |
| `refactor.md` 86・87 | R4 にまとめる | R4 と同じ内容。86 は ⑥ で直す |
| `refactor.md` 88: 公開インターフェースを変えない | 削る | 冒頭の「外から見える動作を変えない」と、契約とした設計書の「インターフェース」（`SKILL.md` Step 2）に含まれる |
| `refactor.md` 90・91: ついでの変更を混ぜない、差分が範囲に合う | 削る | `SKILL.md` 52 と Step 8 にあり、観点 F も見る |

⑦〜⑪ の対象ではない記述（`feat.md` 7〜9、`bug.md` 16〜17、`refactor.md` 14〜31、46、48 など）は、そのまま残す。

### 4. 変更後の形

意味が変わりやすい箇所は次の形にする。同じ条件を保てば、語句は実装で調整してよい。

**`SKILL.md` Step 3 の 199 行**

```text
- For runtime code changes, write the designed tests before changing the code, and confirm the expected result first:
  feat and bug tests fail; refactor safety-net tests pass, because they pin down the current behavior.
  For a bug, a real failure log can replace the failure before the fix (conditions: the bug guide).
```

**`SKILL.md` Step 5**

```text
Improve readability and structure, and confirm that the tests still pass. For a bug, make no such improvements;
only confirm that the tests still pass. Keep the additional measurements and safety-net contract of the type-specific guide.
```

**案内の構成**

```text
feat.md      Nature
             F1 使用例のとおりに呼ぶテストを最初に書く / F2 use case を受け入れテストで確かめる
bug.md       Nature
             B1 再現テスト（EB を確かめる。修正前の失敗のログ、または実際の障害ログの場所を残す）
             B2 根本原因を最小の変更で直し、同じ原因の箇所も直す
             B3 再現テストの合格のログを残し、影響するモジュール全体を実行する
             B4 OB を正しい動作として書いている文書を直す
refactor.md  Nature
             R1 変更前の計測 / R2 安全網 / R3 変更 / R4 動作が変わらないことの確認
             R5 同じコマンドで計測し、変更前後の値を報告に載せる。届かないときの扱い
```

**`refactor.md` R5 の「届かないとき」**

```text
If a target is not reached, never edit the design document:
- The implementation can be fixed within the design: fix it and measure again.
- The design has to change: complete Steps 7 to 9 of SKILL.md as usual with the status BACK, and add the measured
  values and the reason to the report.
- The design has to change, and the gate cannot pass without that change: nothing can be committed. Stage only your own
  changes (new and deleted files included; by hunk when a file also has changes that are not yours), set them aside with
  `git stash push --staged -m "[issue_id]: <what>"`, and return BACK. In the work report, give the measured values, the
  reason, the gate output, the stash SHA (find it by the message in `git stash list --format='%H %gs'`) and what is still
  in the worktree. If this fails, delete nothing, return BACK all the same, and report the state.
A gate failure that you can fix within the design is not a reason for BACK: handle it as in Step 7.
```

**`design-by-type/bug.md` 91〜92**

```text
Write the reproduction test so that it asserts the EB; the design is verified when it changes from FAIL before the fix
to PASS after the fix.
```

すぐ上の 76〜82 行（実際の障害ログで代える場合）は変えない。

### 5. 進め方と戻し方

1. M1〜M11 を測り、値を残す。
2. 既存のテストが変更前に合格することを確かめる（「テスト戦略」の一覧）。
3. 案内、`SKILL.md`、`design-by-type/bug.md`、`CHANGELOG.md` を直す。
4. 同じテストと計測を実行し、`git diff` を「方針」1〜3 の表と 1 行ずつ突き合わせる。

実案件で証跡の抜けが見つかったら、1〜3 の表で該当する記述を特定し、その記述だけを戻す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 食い違いをどちらに合わせるか | `kaji-issue-review-code` と今の規約が求めている側 | AI の仮定（Issue「重要判断」1 行目。後から変えられる）。根拠: 正本が求める動作への統一に限る。確認: `review-design`、`review-code` | 「方針」1 の表 |
| 実際の障害ログで代える決まり | 内容を変えない | #211（Issue「重要判断」2 行目） | 条件の本文は正本だけに置き、案内はリンクにする |
| #759 の実案件 5 件を待たないこと | 待たない。問題が出たら記述の単位で戻す | 進めることは人の決定（同 3 行目、保守者の起票の指示、2026-12-26）。戻し方は AI の仮定 | 「方針」5 |
| ⑤ で、gate を通せるとき | commit してから `BACK` にする | AI の仮定。根拠: `SKILL.md` Step 1.5 の 7 が、gate を通る変更を commit してから止める進め方を使っている。確認: `review-design` | 「方針」1「目標に届かないとき」の b |
| ⑤ で、設計を変えない限り gate を通せないとき | 自分の変更だけを `git stash push --staged` で退避し、`BACK` にする | AI の仮定。根拠: 設計の問題は `BACK`（`SKILL.md` の判定の表）、gate を通らない変更は commit しない（Step 7）、自分の変更を残して戻さない（Issue の ⑤）の 3 つを同時に満たす。退避した内容は SHA で戻せる。確認: `verify-design` | 「方針」1 の c |
| 退避できない、または担当外の変更が残るとき | 何も消さずに `BACK` にし、状態を報告する。停止条件は足さない | AI の仮定。根拠: `dirty_worktree` は、持ち主の分からない変更を守る今の動作である。確認: `verify-design` | 同上 |
| ⑤ の `BACK` の報告 | b は Step 8.5 と 9 を普段どおり行う。c は作業報告のコメントだけにする | AI の仮定。根拠: Step 8.5 と 9 は commit を前提にしている。共通の手順に例外を作らずに済む。確認: `review-design` | 「方針」1 の b と c |
| `feat.md` 75 の「Large が要る場合」 | 限定を外し、正本の表現に合わせる | AI の仮定。根拠: Issue の完了条件「use case を受け入れテストで確かめる」と `workflow_completion_criteria.md` に限定がない。確認: `review-code` | 「方針」3 |
| 恒久テストを足さないこと | 足さない | AI の仮定。根拠: テスト規約の 4 条件。確認: `review-design` | 「テスト戦略」 |

未決の one-way door はない。公開インターフェースと永続データは変わらず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill の文章だけ）。`kaji_harness/` の処理もテストも変えない。

### 既存のテストで確かめられること（安全網）

変更の前後で同じテストを実行し、どちらも合格することを確かめる。

- `test_skill_tmp_paths.py`: `refactor.md` の一時ファイルの置き場所と、パスの引用
- `test_skill_migration.py`、`test_skill_placeholders.py`、`test_skill_language.py`: 案内を含む skill 全体の書き方
- `test_project_procedures.py`: kaji 固有の手順が入っていないこと
- `test_skill_implement_contract.py`、`test_skill_pre_handoff_review.py`、`test_skill_rebuttal.py`、`test_skill_read_verdicts_contract.py`: `SKILL.md` の Step の番号とほかの契約
- `test_distribution_medium.py`: 導入先でリンクが切れないこと。`workflow_completion_criteria.md` が `.kaji/docs/dev/` に置かれること

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、全テスト |
| `make verify-docs` | 新しいリンクと anchor が切れていない |
| M1〜M11 の再計測 | 「改善指標」の変更後の値になる |
| `git diff` と「方針」1〜3 の表の突き合わせ | 消えた決まりに理由があり、対象でない記述が変わっていない |
| ⑤ の退避の試行 | 使い捨ての repo で `refactor.md` に書いたコマンドを実行し、参照情報「変更の退避」の (1)〜(4) と同じ結果になる |
| ①〜⑥ の読み合わせ | `SKILL.md` の Step 3・4・5・7・8.5・9 と案内を続けて読み、することが 1 つに決まる |
| 種類ごとの証跡の読み合わせ | `workflow_completion_criteria.md` の種類別の表と `kaji-issue-review-code` の観点 A〜F の証跡が、案内か `SKILL.md` から分かる |

### 恒久テストを追加しない理由

テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. リンク切れ、配布の漏れ、一時ファイルの置き場所、kaji 固有の手順の混入は、既存のテストと `make verify-docs` で見つかる。
3. 残るのは文章の意味である。語句を固定するテストは言い換えで落ちるだけで、担当がどう動くかは分からない。
4. 代わりに、上の突き合わせの結果を実装完了報告に残し、`review-code` が同じ表で確かめる。

Small、Medium、Large のどれも足さない。実際の動きは、Issue の「ワークフロー完了後の確認項目」で実案件 5 件を使って見る。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `CHANGELOG.md` | あり | 配布している skill の変更 |
| `docs/dev/development_workflow` | なし | 種類と案内の対応と、各案内の一言の説明（standard TDD / reproduction test first / measure → safety net → change → measure again）は、変更後も正しい |
| `docs/dev/workflow_completion_criteria` | なし | 正本として指す側で、内容は変わらない |
| `docs/dev/skill-authoring`、`docs/dev/shared_skill_rules` | なし | 規約に合わせる側の変更 |
| `docs/reference/`、`docs/cli-guides/`、`docs/adr/`、`docs/ARCHITECTURE.md` | なし | 規約、CLI、技術選定、構成は変わらない |
| `AGENTS.md`、`README.md` | なし | skill の名前と役割は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #760 の本文とコメント | https://github.com/apokamo/kaji/issues/760 | ①〜⑪、合わせる先、残すもの、完了条件、対象範囲の正本。コメントに、`BACK` と `baseline` の関係を確かめた記録がある |
| 親 Issue #710「段階 4」 | https://github.com/apokamo/kaji/issues/710 | 「動作を決める条件と証跡は残す」「行数を条件にしない」 |
| 変更前の案内 | `.claude/skills/_shared/implement-by-type/` の 3 ファイル（`834eb6b8`） | 各表の「元の記述」 |
| 共通の手順 | `.claude/skills/kaji-issue-implement/SKILL.md`（`834eb6b8`） | 8:「treating the approved design document as the contract」。199:「write the designed tests first and confirm that they fail as expected」。202: 必要なテストの省略と、環境の都合での skip の禁止。234〜236: 既知の失敗があるときの比較。285:「BACK \| Problem in the design」。Step 1.5 の 7:「Commit changes that pass the `commit` gate … Do not commit WIP that does not pass」 |
| コードレビューの観点 | `.claude/skills/kaji-issue-review-code/SKILL.md` § Type-specific additional aspects | B:「FAIL before and PASS after the implementation」。D:「Do all existing tests PASS and has a safety-net test been added?」。F:「feat/refactor in bug」を混ぜない。既知の失敗は Step 1.5 の 3・4 で比較する |
| 種類別の証跡と、実際の障害ログで代える条件 | `docs/dev/workflow_completion_criteria.md` § Items to check additionally per type | 「The use cases of the design document are covered by acceptance tests」。「this exception only substitutes for the pre-implementation Red log」 |
| #211 | https://github.com/apokamo/kaji/issues/211 | 代える決まりの経緯。「回帰テストの存在と Green は緩めない」 |
| 設計の案内 | `.claude/skills/_shared/design-by-type/refactor.md` § 7、`design-by-type/bug.md` 73〜92、98 | 「If existing tests are enough, none is needed (write the evidence)」。bug は「Red before the fix」と「asserts the OB」が同居している |
| commit の分け方 | `docs/dev/skill-authoring.md` § Naming and project procedures | 「commit rules including how to split changes into commits」を skill に固定しない |
| 開発手順の正本 | `.claude/skills/_shared/project-procedures.md` § Categories、§ Baseline artifact | テストの大きさは `test`、コード規約は `develop` が決める。`known_failures` ではテストを比較に置き換える |
| baseline の停止条件 | `kaji_harness/scripts/baseline_precheck.py` の `_measure`、`docs/dev/baseline-check.md` § Re-measurement and resume | 実装の commit があれば有効な記録を再利用し、なければ、未追跡のファイルも含む未 commit の変更で `dirty_worktree` になる |
| 報告の前提 | `.claude/skills/kaji-issue-implement/SKILL.md` Step 8.5・9・「Verdict output」、`templates/implement-report.md` | 「After the commit, follow …」「After the Pre-Handoff Review is complete, use …」。テンプレートは対象の commit と照合のコメントへのリンクを求める。「Leave the same content at the end of the work report Issue comment」 |
| gate の失敗と判定 | `.claude/skills/kaji-issue-implement/SKILL.md` Step 7・8・判定の表、`.kaji/wf/official/dev.yaml` の `implement` | 「A failing command is a failed gate: do not commit」「do not stage unrelated changes」「RETRY \| Test failures and the like」「BACK \| Problem in the design」。`RETRY` は `implement`、`BACK` は `design` に進む |
| 変更の退避 | https://git-scm.com/docs/git-stash | `--staged`: 「Stash only the changes that are currently staged.」（git 2.35 で追加）。使い捨ての repo（git 2.43.0）で確かめた結果: (1) 同じファイルの別の行にある担当外の変更、ほかのファイルの変更、未追跡のファイルは残り、stage した変更・新規・削除だけが保存された。(2) ほかに変更がなければ `git status --porcelain` は空になった。(3) 変更のない作業ツリーで `git stash apply <SHA>` を実行すると戻った。(4) 行が重なると終了コード 1 になり、作業ツリーの内容は変わらなかった |
| 差し戻しからの再開 | `.claude/skills/kaji-issue-design/SKILL.md` Step 1.6・1.7 | 設計書、実装の commit、未処理の差し戻しがそろうと Step 1.7 に進む |
| テストの大きさの規約 | `docs/reference/testing-size-guide.md` § Mocks / patches | 「Mocking an external API and testing the calling logic \| Small」「Mocks + verifying file output \| Medium」 |
| コード規約 | `docs/reference/python/type-hints.md`、`docs/reference/python/python-style.md` | 「Avoid the `Any` type (when it is truly unavoidable, state the reason in a comment)」。ログは `RunLogger` だけを使う |
| 配布の決まり | `kaji_harness/distribution/allowlist.toml` の `[docs]`、`tests/test_distribution_medium.py` | `workflow_completion_criteria.md` は `bundle`。`.kaji/docs/` に置かれる |
| テスト規約 | `docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only changes | 恒久テストを足さない 4 条件 |

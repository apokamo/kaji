# [設計] 指摘への対応を確認する 2 つの skill から、共通の規約との食い違いと写しをなくす

Issue: #795

## 概要

`kaji-issue-verify-design` と `kaji-issue-verify-code` の手順を、共通の規約と先に直した skill に合わせ、規約の写しと不要な説明をなくす。
①・② のほかは、確認の担当が行うことと、`PASS`・`RETRY`・`ABORT` を返す条件を変えない。

以下、`verify-design` と `verify-code` は、それぞれの `SKILL.md` を指す。`_shared/` のファイルは、ファイル名だけで書く。
行番号は `f09fc247` のもの。作業の開始時点（`2a23f899`）でも、対象の 2 つの skill は同じ内容である。

## 背景・目的

### 現状の問題

①〜⑦ は Issue の表のとおりで、`2a23f899` にもすべて残っている。#794 でなくなった項目はない。
確認の担当は `rebuttal.md` を読んだうえで、その写しをもう一度読む。写しには、正本にある場合分けが欠けているものもある。たとえば、`Not a Must Fix` を理由にした反論の判断（`review-proportionality.md` § 5）は、写しの並びに出てこない。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前（verify-design / verify-code） | 変更後 |
|---|:---:|:---:|
| M1（①）: 人の決定が見つからないときの正本への参照 | 0 / — | 1 以上 / — |
| M2（②）: worktree の場所をいつも求め直させる行 | 1 / 1 | 0 / 0 |
| M3（③）: 新しい指摘の範囲を、2.2 と 2.3 の外で説明する行 | 5 / 4 | 0 / 0 |
| M4（④）: 規約の写しがある行 | 6 / 6 | 0 / 0 |
| M5（⑤）: baseline の記録の状態ごとの、gate の扱いの写し | — / 2 | — / 0 |
| M6（⑥）: 判定の印の仕組みの説明 | 1 / 1 | 0 / 0 |
| M7（⑦）: 不要な説明 | 9 / 6 | 0 / 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `2a23f899` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
D=.claude/skills/kaji-issue-verify-design/SKILL.md
C=.claude/skills/kaji-issue-verify-code/SKILL.md
grep -c 'When a finding asks for a source' $D                                            # M1: 0
grep -c 'Get the absolute path of the worktree' $D $C                                    # M2: 1 / 1
grep -cE '^\*\*Important\*\*: this command|New findings unrelated|^\| New findings|\*\*regressions caused by the fix are included|^#### 2\.[34] Suggestions|^The only new findings' $D $C  # M3: 5 / 4
grep -cE 'HEAD~1|single preceding commit|\(logic, tech|whose means differs|added responsibility|Judge child IDs|three-item comparison' $D $C  # M4: 6 / 6
grep -cE '`clean`|`not_applicable`' $C                                                   # M5: 2
grep -c 'resolve-verdict --step' $D $C                                                   # M6: 1 / 1
grep -cE '^## When to use|^## Difference between|`step_id`|`cycle_count`|`max_iterations`|^### Step 4: Completion report|with the Read tool|\\`' $D $C  # M7: 9 / 6
wc -lc $D $C                                                                             # 参考: 238 行 11,981 バイト / 262 行 14,827 バイト
# 関連するテスト: 410 passed、1 skipped
source .venv/bin/activate && pytest -q tests/test_skill_design_contract.py tests/test_skill_fix_contract.py \
  tests/test_skill_review_proportionality.py tests/test_skill_rebuttal.py tests/test_skill_harness_adaptation.py \
  tests/test_skill_verdict_marker_producers.py tests/test_skill_language.py tests/test_skill_kaji_prefix.py \
  tests/test_skill_placeholders.py tests/test_project_procedures.py
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値、verdict marker、`kaji` の CLI、workflow YAML）。残件表の列も変えない。

### 入力

kaji が渡す値と、手で実行するときの引数（`issue_id`）は今と同じ。`worktree_dir` を使うようになる（②）。

### 出力

- Issue コメントの雛形は今と同じ。`verify-design` の「Next step」にある余分な `\` だけがなくなる
- stdout の「Design fix verification complete」「Code fix confirmation complete」の表がなくなる。内容は Issue コメントにあり、読む処理はない

### 使用例

`/kaji-issue-verify-design 795`、`/kaji-issue-verify-code 795`、または `dev.yaml` の同名の step。起動方法は変わらない。

## 制約・前提条件

- ほかの skill・文書・テストが指しているので、次の名前を残す: 「Common rules」、Step 1〜3 の番号、`verify-code` の「2.3」（`rebuttal.md` § 5 が「its Step 2.3」と指す）、「Verdict output」
- 次は変えない: 確認の対象にする報告の読み方（Step 1 の 2 の選び方。Issue の「混在させないもの」）、`verify-code` の 2.3 の表、報告の雛形にある表の列、stdout の verdict、判定の選び方の表
- `rebuttal.md`、`review-proportionality.md`、`kaji-issue-fix-design` は変えない
- skill は配布物なので英語で書き、kaji 固有のコマンドや経緯を足さない
- ①〜⑦ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-issue-verify-design/SKILL.md` | ①②③④⑥⑦ |
| `.claude/skills/kaji-issue-verify-code/SKILL.md` | ②③④⑤⑥⑦ |
| `tests/test_skill_verify_contract.py`（新規）、`tests/test_skill_design_contract.py`、`tests/test_skill_rebuttal.py`、`tests/test_skill_review_proportionality.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                    変更後
別の session を勧める文 / 冒頭の範囲の説明  勧める文は 1 行（⑦）。目的を 1 文で書く（③）
When to use（表と工程の位置）             なし（⑦）
Input（変数の表 2 つ、手での実行、決め方）  Input（使う変数の名前と、手で実行するときの決め方。②⑦）
背景の読み込み                            同じ（「Read tool で」だけ消す。⑦）
Difference between verify and review      なし（③⑦）
Common rules                              同じ
Step 1 の 1  worktree を求め直す          渡された worktree_dir を使う（②）
Step 1 の 2  確認の対象にする報告         同じ
Step 1  （verify-code）3 baseline         合格の条件。コマンドの選び方は正本を指す（⑤）
        差分と版                          場面と節の案内（④）
Step 2.1 1 行ずつの判断                   場面と節の案内（④）。出典の確かめ方（①。verify-design）
Step 2.2 退行                             New findings: 判定に含めるものと含めないもの（③）
Step 2.3 （verify-code）テストと gate     同じ（見出しの括弧だけ消す）
Step 2.3 / 2.4 提案と無関係な発見         2.2 に移す（③）
Step 3   判定の印                         短くする（⑥）
Step 4   Completion report                なし（⑦）
Verdict output                            同じ
```

### 2. ① 出典を求めた指摘（verify-design）

118〜122 行の「Agree の行」から出典の扱いを分け、次の表にする。どの行でも、調べるのは指摘が挙げた主張だけである（今と同じ）。

| 修正の担当がしたこと | `Fixed` とする条件 |
|---|---|
| 一次情報か、人の決定の出典を足した | 足された出典を開き、指摘された主張を支えていることを確かめた。開けない出典は、`kaji-issue-design` の「Accessibility rule for primary sources」が認める写しか引用で確かめる。開けないか、支えていなければ、新しい指摘ではなく `Unresolved / remains`（今と同じ） |
| 人の決定が見つからず、AI の仮定に書き直した | 書き直しが `kaji-issue-fix-design` の「When a finding asks for a source」に従っている。次の 3 つを、どの行でも確かめる。(1) その節が挙げる場所（Issue 本文、人のコメント、既存の契約）を自分でも見て、人の決定が見つからない。(2) 方針が元のままである。(3) 根拠と、後の工程での確認先が書かれている。設計書がその方針を人の決定として示していたなら、そのことと、出典が見つからなかったことも根拠にある。一次情報の不足には使わない |

- 人の決定として示していたかは、出典の欄が空かどうかではなく、修正前の設計書の記載全体で判断する。出典の欄が空でも、方針の欄などに「保守者が指定」とあれば、人の決定として示していたことになる
- どこにもそう書かれていなかった行に求めないのは、「人の決定と記録されていた」という記述だけである。(1)〜(3) は省かない
- 書き直しがこの節に従っていなければ `Unresolved / remains`。たとえば、方針を変えた、実在する人の決定を見落とした、一次情報の不足を仮定で済ませた、という場合である
- 後から変えにくい判断を AI の仮定にしていたら、今と同じく `ABORT` になる。`rebuttal.md` § 5 の「An undecided one-way door is `ABORT` whenever it is found」に当たる。2.2 が § 5 を指すので、skill には写さない

文案:

```markdown
- When the finding asked for a source, check only the claims that the finding names:

  | What the fix did | `Fixed` when |
  |------------------|--------------|
  | Added a primary source, or the source of a human decision | You opened it (or the copy or quote that "Accessibility rule for primary sources" in `kaji-issue-design` allows), and it supports the claim. If it cannot be opened or does not support the claim, the row is `Unresolved / remains`, not a new finding |
  | Found no human decision, and rewrote the row as an AI assumption | The rewrite follows "When a finding asks for a source" in `kaji-issue-fix-design`: you find no human decision in the places it names either, the policy itself is unchanged, and the grounds and where later steps check it are written. When the pre-fix design document presented the policy as a human decision, in any column, the grounds also say so and that no source was found. This does not replace a missing primary source |
```

### 3. ② worktree の場所（両方）

`kaji-issue-fix-design` と `kaji-issue-fix-code` の Step 1 の 1 と同じ文にする。渡された `worktree_dir` を使い、手で実行したときだけ `worktree-resolve.md` で求める。ディレクトリがなければ `ABORT` とし、`/kaji-issue-start [issue_id]` を案内する。

### 4. ③ 判定に含めるものと含めないもの（両方）

Step 2.2 を「New findings」とし、ここだけで示す。

| 見つけたもの | 扱い |
|---|---|
| 修正で生じた `Must Fix` 相当の不具合 | `Regression N`。判定に含める（`RETRY`） |
| テストと gate の失敗（verify-code だけ） | 2.3 で分ける。判定に含める |
| 修正した箇所の `Should Fix` 相当の問題 | 報告に残す。差し戻しの理由にしない |
| 修正への任意の提案、無関係な発見 | 「Observations outside the verdict」に書く。差し戻しの理由にしない。無関係な発見は `report-unrelated-issues.md` の「Use on the verifying side」に従って報告する |

文案（verify-design。verify-code は 1 文目を、`Regression N` と 2.3 の 2 項目の箇条書きにする）:

```markdown
#### 2.2 New findings

Follow [_shared/rebuttal.md](../_shared/rebuttal.md) § 5. A new finding is included in the verdict (`RETRY`) only when it is a
regression caused by the fix (`Regression N`).

The following are not a reason for a send-back:

- A `Should Fix`-level issue in the places the fix changed: keep it in the report
- A `Suggestion on the fix` or an `Unrelated discovery` ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5): write it under
  "Observations outside the verdict". Report an `Unrelated discovery` following
  [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side
```

冒頭（15〜19 / 13〜17 行）は、「指摘が解消したかと、修正が何かを壊していないかを確かめる」という目的の 1 文にする。違いの表（73〜80 / 68〜75 行）は消す。

### 5. ④ 1 行ずつの判断と、版の扱い（両方）

左の番号は verify-design / verify-code の行。

| 今の行 | 判断 | 変更後 |
|---|---|---|
| 115 / 126: 残件表の 1 行ずつ、処置表の行を判断する | 残す | 結果の区分を 1 つと、理由を付ける |
| 116〜117 / 127〜128: 3 つの観点の名前、結果の区分の一覧 | 写し | `rebuttal.md` § 4 を指す。区分の名前は、報告の雛形と判定の選び方の表に残る |
| 117 / 128: 子 ID を 1 つずつ判断する | 写し | 「Child IDs: § 1.2」と案内する |
| 119 / 130: `Agree` の行は、求めた結果を満たすか | 残す | `review-proportionality.md` § 5 で判断する |
| 123 / 131: 反論を無視しない | 残す | 完了条件にある指示。`rebuttal.md` § 4 の 3 つの観点で判断する |
| 123 / 131: 反論の行で確かめる項目 | 写し | 同じ参照に含まれる |
| 124 / 132: 条件 4 の 3 項目 | 写し | 条件 4 と `Not a Must Fix` の反論は、`review-proportionality.md` § 5 にも従う（§ 5 が § 2 と § 4 を指す） |
| 125〜126 / 133〜134: 例と違う直し方、同じ原因の別の経路 | 結果の部分が写し | どちらの場面も § 5 で判断すると、場面の名前を残して案内する |
| 126〜128 / 134〜136: 足した責務、より簡単な案 | 写し | § 5 に任せる。提案の書き場所は 2.2 にある |
| 128 / 136: 累積の比較 | 条件が § 5 にあることは残す。後半（今の差分で判断する）は写し | 「only under the condition in … § 5」 |
| 103〜104 / 115〜117: 差分の起点は処置表の版。直前の commit を使わない | 前半は残す。後半は写し | 処置表の版で差分を見る。比べ方は `rebuttal.md` § 1.3 |
| 104 / 119: 修正後の版が HEAD と違う | verify-design は § 1.3 への案内にする。verify-code は残す | verify-code は「該当する行を `Unresolved / remains` にする」という結果まで書いてある。§ 1.3 には結果がなく、§ 1.4 では「参照できない」の行の中にだけ書かれているので、消すと条件がぼやける |
| 119 / verify-code だけ: 同じ版なら差分がない | 写し | § 1.3 にある |
| 100〜101 / 95〜96: 処置表か版がなければ未解消 | 残す（変えない） | 完了条件にある指示で、§ 1.4 への案内も付いている |

版の記録がない場合（未解消）と、記録はあるが参照できない場合（今の版で指摘を判定し、比較による退行の判断を省く）の区別は、`rebuttal.md` § 1.4 にある。今の文は前者しか案内しないので、差分の手順に「When a recorded version cannot be referenced, follow § 1.4」を足す。正本への案内なので、判定の条件は増えない。

文案（2.1。両方に共通。verify-design では、① の表を 1 つ目と 2 つ目の間に置く）:

```markdown
Give each row (ID) of the Remaining items one result category of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and the
reason. Child IDs: § 1.2.

- `Agree` rows: decide by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5 whether the fix meets the
  required outcome, also when its means differs from the example or another path with the same cause remains.
- `Rebuttal` rows: never ignore one. Judge it from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4.
  For condition 4 and `Not a Must Fix`, also follow [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5
- Cumulative comparison: only under the condition in [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5
```

### 6. ⑤ テストと gate の合格の条件（verify-code）

106〜111 行の表は、「どのコマンドを実行するか」と「何を合格とするか」を混ぜている。前者は `project-procedures.md`「Baseline artifact」にあるので参照に変え、後者だけを残す。

文案:

```markdown
   Which commands to run depends on the artifact:
   [_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact).
   A missing artifact means a workflow without a baseline step only when you can confirm that.

   **Pass condition**: every command to run exits 0. When the comparison procedure replaces the plain test run
   (`known_failures`), it must also return `verdict: ok` and `regressions: []`; the known failures that remain do not fail
   it. Read the `verdict` too: a missing or stale baseline also gives exit code 0 and `regressions: []`.

   When the condition is not met, sort the failure by 2.3. When the artifact is missing otherwise, unreadable, or stale,
   the required comparison is impossible (2.3).
```

- `clean`・`not_applicable`・工程がないときの「そのまま実行する」と、「既知の失敗を認めない」は、正本にあるので写さない
- 記録を探す場所と形の案内（99 行）、`test` と `commit` の手順を求めて実行すること（100〜101 行）、必要な手順がなければ `ABORT`（102 行）は残す。どれも確認の担当がテストを自分で実行するための指示か、判定の条件である
- 「Issue コメントを正本として探さない」（113 行）も残す。`docs/dev/baseline-check.md` にもあるが、この skill は直前の手順で全コメントを読み、その中に baseline の報告もあるためである

### 7. ⑥⑦ 判定の印と、不要な説明

| 今の行（verify-design / verify-code） | 変更後 |
|---|---|
| 144 / 168 判定の印 | `kaji-issue-review-code` の Step 3 と同じ形の文にする。必ず付けること、`<STATUS>` は返す判定と同じにすること、投稿の前に判定を決めることを残す。CLI の仕組みの説明を消す |
| 8〜9 / 8〜9 別の session | `kaji-issue-review-code` と同じ形の 1 行にする。kaji から起動するときは、`dev.yaml` のこの 2 つの step に `resume` がなく、いつも別の session になるので、「手で実行するとき」と書く |
| 21〜28 / 21〜28 使う場面の表と工程の位置 | 消す。工程の並びは `docs/dev/development_workflow` と workflow YAML にある |
| 30〜62 / 30〜60 入力 | 使う変数（`issue_id`、`worktree_dir`、verify-design は `design_path` も）と、手で実行するときの決め方だけにする。`issue_ref` は完了報告でしか使っていないので、一緒になくなる。`[design_dir]` の決め方（62 行）は残す |
| 66（verify-design）読み方の指定 | 「with the Read tool」を消す |
| 190・193（verify-design）余分な `\` | 消す。引用符付きの heredoc の中では、`\` がそのまま投稿される |
| 197〜213 / 223〜237 完了報告 | Step 4 を消す。次の手順の案内は Issue コメントにある |

### 8. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| frontmatter の `description`（2 / 2 行）にある、新しい指摘の範囲 | skill を選ぶときに読まれる説明で、本文を読む前に範囲が分かる必要がある。③ の範囲にもない |
| 報告の雛形の「Observations outside the verdict」の注記（173〜175 / 199〜201 行） | Issue コメントを読む人への説明である。退行をここに書かないという、欄の使い分けも示す。③ の範囲にもない |
| 判定の選び方の表（236〜238 / 256〜262 行） | 判定を決める条件そのものである |
| Common rules の 3 行 | どの場面でどの文書を使うかの案内である |

表にない食い違いは、次の 2 件が見つかった。今の記述のまま残し、直すなら別の Issue で扱う。

| 記述 | 内容 |
|---|---|
| `verify-code` に worktree の準備の案内がない | `project-procedures.md` の「Worktree preparation」は、`test` か `commit` のコマンドを実行する工程すべてに準備を求める。`kaji-issue-review-code` は案内している。#789 で記録した `kaji-issue-fix-code` と同じ食い違いなので、一緒に扱うのがよい |
| `kaji-i-dev-final-check` 123・126 行が、確認の報告を「Fix verification result」という見出しで挙げている | 実際の見出しは「Design fix verification result」と「Code fix confirmation result」である。対象は別の skill で、報告を探せなくなるほどの違いではない |

### 9. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. 2 つの skill、既存のテスト、CHANGELOG を直す
4. M1〜M7 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 段階 4 の次の skill を整理する | 起票し、方針を確認してから進める | 人の決定: 保守者の指示（2026-12-27。Issue 本文「重要判断」1） | なし |
| 2 つの skill をまとめて扱う | 外す要素 1 つと数える | AI の仮定（同 2。#710「段階 4」の数え方）。完了後の実案件で確かめる | skill ごとに独立した差分にし、片方だけ戻せるようにする |
| 報告の読み方をコマンドに移すこと | この整理に含めない | AI の仮定（同 3）。review-design で確かめる | Step 1 の 2 の選び方を変えない |
| 食い違いをどちらに合わせるか | 共通の規約と、先に直した skill | AI の仮定（同 4。#760・#766・#787・#789 と同じ方針）。review-design で確かめる | 「方針」2、3 |
| #794 の後に行う | 並行させない | 人の決定: 保守者の指示（2026-12-27。同 5） | `f09fc247` で反映済み。①〜⑦ が残っていることを確かめた |
| #794 の実案件での確認を待たない | #794 が main に入った時点で進める | AI の仮定（同 5。後から変えられる）。根拠: 方針確認の結論が「#794 が main に入った後に、起動してよい」であること。#794 が決めた失敗の分け方（2.3 の表）と判定の選び方の表は、この整理で変えないので、#794 に問題が見つかっても、そこだけを直せること。確認先: 変えていないことは review-code が差分で確かめる。実案件への影響は、Issue の「ワークフロー完了後の確認項目」で、`verify-code` を通った 3 件を変更前と比べ、#794 の影響と分けて書く | なし |
| 人の決定として示していなかった行の書き直し | 「人の決定と記録されていた」という記述だけを求めない。人の決定がないことと、方針が元のままであることは、どの行でも確かめる | AI の仮定。根拠: `kaji-issue-fix-design` は、設計書が人の決定として示していた場合にだけ、この記述を求める。verify-design で確かめる | 「方針」2 |
| ⑤ の表 | 実行するコマンドの選び方を参照に変え、合格の条件だけを残す | Issue の ⑤。文章の形は AI の仮定で、review-design と review-code で確かめる | 「方針」6 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」8 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- 結果の区分、退行と失敗の判定、比較の `verdict` まで見ること、`ABORT` の優先（`test_skill_rebuttal.py`）
- 残件表と観察事項の列と種別（`test_skill_review_proportionality.py`）、修正の報告の見出し（`test_skill_fix_contract.py`）
- 設計書の場所で実際に差分を取ること（`test_skill_design_contract.py`。申し送り 4 のとおり守る）
- 判定の印（`test_skill_verdict_marker_producers.py`）、必要な手順がないときの `ABORT`（`test_project_procedures.py`）

守られていないのは、処置表か版がないときの未解消、反論を無視しないこと、判定に含めないものの扱い（2 つとも）である。これを先に足す。

方針の文案を一時的な写しに当て、`tests/test_skill_*.py`、`test_project_procedures.py`、配布のテストを実行した。文面を固定していて失敗したのは、次の表の 1〜3 行目のテスト（4 件）だけだった。ほかに、写しが git のリポジトリでないために、checkout や配布物を作る large_local のテスト 4 件が動かなかった。これは実装後の `make check` で確かめる。

| 既存のテスト | 変更後 |
|---|---|
| `test_skill_design_contract.py::test_verify_design_scope_stays_on_findings_and_fix`: 冒頭の文に「checks only」などがある | Step 2.2 が、退行だけを判定に含め、含めないものを挙げていることの照合に置き換える |
| `test_skill_design_contract.py::test_verify_design_checks_that_added_sources_support_the_claim`: `Agree` の行の文面 | ① の表の 1 行目（開いて確かめる。開けないか支えていなければ `Unresolved / remains`）の照合に置き換える |
| `test_skill_review_proportionality.py::test_verify_skill_step2_applies_rule`（2 つ）: 写しの文 | `Agree` の行、反論の行、累積の比較が、それぞれの場面で § 5 を指すことの照合に置き換える。決まりそのものは、同じファイルの § 5 のテストが守っている |
| `test_skill_rebuttal.py` の `_failure_rows`: 2.3 の終わりを次の `####` で探す | 2.4 がなくなり、2.3 が Step 2 の最後になる。次の `###` で終わるように直す。今のままでもテストは通るが、雛形の表まで読んでしまう |

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

`tests/test_skill_verify_contract.py` に置く。文章の完全一致ではなく、節の中の要点の語か、指した先の実在で確かめる。「維持」は変更の前後とも通る（bridging test に当たる）。「整理」は変更前に失敗する。

| 種類 | 確かめること |
|---|---|
| 維持 | 両方: 処置表か版がない行は `Unresolved / remains` で、`rebuttal.md` § 1.4 を指す |
| 維持 | 両方: 差分のコマンドが、処置表の修正前後の版を使う |
| 維持 | 両方: 反論の行を無視せず、`rebuttal.md` § 4 で判断する |
| 維持 | 両方: `Should Fix` 相当の問題、修正への提案、無関係な発見が、差し戻しの理由にならない |
| 維持 | verify-code: 修正後の版が HEAD と違えば、該当する行を `Unresolved / remains` にする |
| 整理 | verify-design: 人の決定が見つからないときの行が、`kaji-issue-fix-design` の実在する見出しを指し、人の決定がないことを自分でも確かめること、方針が元のままであること、一次情報の不足には使わないことを示す |
| 整理 | 両方: Step 1 が渡された `worktree_dir` を使い、手で実行したときだけ `worktree-resolve.md` を使う |
| 整理 | 両方: 参照できない版の扱いとして § 1.4 を指す |
| 整理 | 両方: 判定に含めるものと含めないものが、どちらも Step 2.2 にある。verify-code の 2.2 は 2.3 を指し、`rebuttal.md` § 5 が挙げる「Step 2.3」が実在する |
| 整理 | verify-code: 実行するコマンドの選び方は「Baseline artifact」の節を指し、`clean` と `not_applicable` の扱いを写していない |

「渡された `worktree_dir` を使う」検査は、`test_skill_fix_contract.py` に同じものがある。対象の skill を足して 1 つにできるなら、そちらに足す。

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。
agent が指示どおり動くかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件（工程ごとに 3 件）で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（skill のリンク）
- M1〜M7 の再計測
- `git diff origin/main...HEAD --name-only` が「変更スコープ」の表と設計書だけである
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 完了条件の「指示が残っている」の 7 項目について、変更後の skill か、指した先の節にあることを、行を挙げて書く
- 次の事例を変更の前後の文面に当てはめ、結果を実装の報告に書く

| 事例 | 変更前 | 変更後 |
|---|---|---|
| verify-design: 足された一次情報を開くと、主張を支えていない | 未解消 | 同じ |
| verify-design: 人の決定が見つからず、`fix-design` の節どおり AI の仮定に書き直した | 未解消とも読める | `Fixed` |
| verify-design: 同じ書き直しで、方針も変えた（出典の欄が空だった行も含む） | 未解消 | 同じ |
| verify-design: AI の仮定に書き直したが、Issue のコメントに人の決定がある（出典の欄が空だった行も含む） | 未解消 | 同じ |
| verify-design: 出典の欄は空で、方針の欄に「保守者が指定」とあった行を書き直したが、そのことが根拠にない | 未解消 | 同じ |
| verify-design: 人の決定とはどこにも書かれていなかった行を、方針を変えずに AI の仮定に書き直し、根拠と確認先を書いた | 未解消とも読める | `Fixed` |
| verify-design: 一次情報の不足を、AI の仮定への書き直しで済ませた | 未解消 | 同じ |
| verify-design: 後から変えにくい判断を、AI の仮定に書き直した | `ABORT`（`rebuttal.md` § 5） | 同じ |
| 両方: 例と違う手段で直し、求めた結果を満たす | `Fixed` | 同じ |
| 両方: 同じ原因の別の経路が残る（#770 の 1 回目の確認） | 未解消 | 同じ |
| 両方: 残った指摘に加え、修正で退行も生じた（#770 の 2 回目の確認） | 指摘は元の ID、退行は `Regression 1` で `RETRY` | 同じ |
| 両方: 前の退行の修正が、同じ箇所に次の退行を生んだ | § 5 の条件で累積の比較を行う | 同じ |
| 両方: 処置表に版の記録がない | 未解消 | 同じ |
| 両方: 版の記録はあるが、参照できない | § 1.4 に決まりがあるが、skill は案内しない | § 1.4 に従い、今の版で判定する |
| 両方: 修正と関係のない不具合を見つけた | 判定に含めず報告する | 同じ |
| verify-code: 記録が `clean` で、テストが失敗する | `PASS` にせず、2.3 で分ける | 同じ |
| verify-code: 記録が `known_failures` で、比較は `verdict: ok`、退行 0 件 | 合格 | 同じ |
| verify-code: 記録が `known_failures` で、比較に退行がある | `PASS` にせず、2.3 で分ける | 同じ |
| verify-code: 記録が古く、比較は終了コード 0 で退行 0 件 | `ABORT` | 同じ |
| verify-code: baseline の工程がない workflow で、記録もない | gate をそのまま実行する | 同じ |
| verify-code: 工程があるのに記録がない、または工程があるか分からない | `ABORT` | 同じ |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない。ADR 001 は `rebuttal.md` § 5 を指しており、そこは変わらない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | なし | `development_workflow`、`shared_skill_rules`、`workflow_completion_criteria`、`baseline-check` は skill の名前と `rebuttal.md` の節を指すだけで、消す節を指していない |
| docs/reference/ | なし | API と規約は変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| docs/rfc/review-proportionality.md | なし | ファイルへのリンクだけで、節は指していない |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | 配布する skill の変更なので `### Changed` に書く。導入先の対応が要る変更はなく、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 整理する skill | `.claude/skills/kaji-issue-verify-design/SKILL.md`、`kaji-issue-verify-code/SKILL.md`（`f09fc247`） | 「方針」に挙げた行 |
| ①: 合わせる先 | `.claude/skills/kaji-issue-fix-design/SKILL.md`「When a finding asks for a source」 | 「Do not write it as a human decision. If it can be changed later, write it as an AI assumption, with its grounds and where later steps check it」「Keep the policy itself, and write in the grounds of the assumption that it was recorded as a human decision and no source was found」 |
| ①: 後から変えにくい判断 | `.claude/skills/_shared/rebuttal.md` § 5 | 「An undecided one-way door is `ABORT` whenever it is found」 |
| ②: 合わせる先 | `.claude/skills/kaji-issue-fix-design/SKILL.md`、`kaji-issue-fix-code/SKILL.md` の Step 1 の 1 | 「Use `[worktree_dir]` from the context variables. In a manual run, resolve it with …」 |
| ②: 渡される値 | `kaji_harness/prompt.py` 177 行 | `worktree_dir` を context variables に入れている |
| ③: 正本 | `.claude/skills/_shared/rebuttal.md` § 5 | 退行は判定に含め、無関係な発見は報告だけ、`Should Fix` 相当は差し戻しの理由にしない。`verify-code` のテストと gate は「its Step 2.3 sorts the failures」 |
| ③: 無関係な発見 | `.claude/skills/_shared/report-unrelated-issues.md`「Use on the verifying side」 | ブランチの差分の外は Issue で報告し、中は報告の欄に書く |
| ④: 正本 | `.claude/skills/_shared/rebuttal.md` 冒頭、§ 1.2〜1.4、§ 4。`review-proportionality.md` § 5 | 「Skills do not copy the definitions in this file; they point to it. The **terms** such as the result categories are used in each skill's report templates and judgment conditions」 |
| ⑤: 正本 | `.claude/skills/_shared/project-procedures.md`「Baseline artifact」 | 「`clean`, `not_applicable`, or no artifact (workflows without a baseline step): run every resolved gate command as is」 |
| ⑤: 合格の条件 | `docs/dev/baseline-check.md`「Before commit and in later reviews」、`draft/design/issue-794-feat-skills-verify-code.md` | 「A commit is allowed only when … `--compare` returns `verdict: ok` and `regressions: []`」 |
| ⑥⑦: 先に直した形 | `.claude/skills/kaji-issue-review-code/SKILL.md` 8 行、205 行 | 「For a manual run, a different session from the one that did the implementation is recommended」「**Always** add `--verdict-step review-code --verdict-status <STATUS>` to the decision comment, whatever the decision」 |
| ⑦: 起動の形 | `.kaji/wf/official/dev.yaml` | `verify-design` と `verify-code` の step に `resume` がない |
| skill の書き方 | `docs/dev/skill-authoring.md`「Progressive disclosure and lazy loading」 | 規約の文を skill に写さない。gate、証跡、判定、止める条件は残す。読み方の指定は書かない |
| テストの規約 | `docs/dev/testing-convention.md`「Changes that change runtime behavior」「Permanent regression tests」 | サイズごとの観点と、足さない理由を書く |
| 方針の確認 | #795 のコメント「方針確認の結果」（`/kaji-issue-policy-check`） | 「設計への申し送り」4 点。1 は「現状の問題」、2 と 3 は「方針」5、4 は「テスト戦略」で扱った |
| 複数回の確認の例 | [#770](https://github.com/apokamo/kaji/issues/770) の `step=verify-design` のコメント | 1 回目は同じ原因の別の経路が残って `RETRY`。2 回目は `Finding 1` と `Regression 1` で `RETRY` |
| 整理の進め方 | [#710](https://github.com/apokamo/kaji/issues/710)「段階 4」 | まとめ方と、実案件での確かめ方 |
| 先に整理した skill の設計 | `draft/design/issue-789-refactor-skills-2-skill.md` | 入力、印の説明、完了報告を同じ形で整理した。「表にない食い違い」の書き方も合わせた |

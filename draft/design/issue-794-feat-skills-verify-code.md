# [設計] verify-code が、修正で生じた不具合とテストの失敗を判定に含め、その場で差し戻すようにする

Issue: #794

## 概要

`kaji-issue-verify-code` は、修正で生じた不具合と、修正後のテスト・gate の失敗があるとき、`PASS` を返さないようにする。
`fix-code` で直せるものは残件表に載せて `RETRY`、直せないものは `ABORT` とする。共通の規約にある、この skill だけの例外をなくす。

以下、skill は `verify-code` のように `kaji-issue-` を省いて書く。`rebuttal.md` と `review-proportionality.md` は `.claude/skills/_shared/` にある。
行番号は `38d67809` のものである。

## 背景・目的

### ユーザーストーリー

kaji の利用者として、修正で壊れたところは、見つけた工程ですぐ直してほしい。壊れたコードが先の工程に進まず、実装からやり直すことも減るからである。

### 現状の問題

1. 修正を確認する 7 つの工程のうち、`verify-code` だけが、修正で生じた不具合を記録するだけで `PASS` にする（`rebuttal.md` § 5 の表）。#593 と #612 では、`final-check` が同じ不具合を再現し、実装まで差し戻した。
2. `verify-code` は全テストの合格を求めるが（Step 1 の 3）、失敗したときに返す status を書いていない（「Choosing the status」）。
3. この例外は、`final-check` が後で拾うことを前提にしている。#710 の段階 3 で `final-check` を廃止すると、拾う工程がなくなる。

### 採らなかった案

| 案 | 採らない理由 |
|---|---|
| 今のまま `final-check` に任せる | 差し戻しが遠回りになり、段階 3 で受け手がなくなる |
| 修正のたびに `review-code` をやり直す | 確認の範囲がコード全体に広がり、収束しにくい |
| 失敗したテストを、原因にかかわらず `Regression N` にする | 修正が原因ではない失敗まで、修正のせいとして記録する。`Regression N` の定義（修正の差分が新しく持ち込んだもの）が崩れる |
| 修正が原因と確かめられない失敗を、すべて `ABORT` にする | ブランチを直せば済む失敗でも workflow が止まり、人の対応が要る |

## インターフェース

### 入力

変えない。最新の `fix-code` の報告（処置表と版）、その入力の残件表、修正前後の差分、baseline の記録、repo の `test`・`commit` の手順を使う。

### 出力

判定のコメントと verdict を出す。status の種類、残件表と処置表の列、workflow の遷移は変えない。

#### status の決め方

上から順に見て、最初に当たったものを返す。

| status | 条件 |
|---|---|
| `ABORT` | 必要な比較ができない。テスト・gate の失敗が、このブランチを変えても直らない。今ある `ABORT` の条件（必要な手順がない、未決の one-way door など）に当たる |
| `RETRY` | 残件表に 1 行以上ある（下の表） |
| `PASS` | すべての行が閉じ、`Regression N` がなく、テストと gate が合格の条件を満たす |

`ABORT` を先に見るのは、残件があっても、`fix-code` に戻すだけでは進めないからである。
たとえば比較できないとき、`fix-code` は gate の失敗として commit できず、結局止まる（`fix-code` Step 3）。

#### 残件表に載せるもの

| 見つけたもの | ID | Origin |
|---|---|---|
| 閉じていない指摘 | 元の ID | 結果区分（今までどおり） |
| 修正の差分が新しく持ち込んだ、`Must Fix` 相当の不具合 | `Regression N` | `Regression` |
| テスト・gate の失敗 | 下の「失敗の振り分け」による | 同左 |

#### 失敗の振り分け

合格の条件は変えない。baseline の記録が `known_failures` なら、テスト以外の gate がすべて終了コード 0 で、比較が `verdict: ok` かつ `regressions: []` であること。
既知の失敗だけが残っている場合は、これで合格になる。`clean` と `not_applicable` なら、すべてのコマンドが終了コード 0 であること。

満たさないときは、原因ごとに次のどれかにする。

| 原因 | 扱い |
|---|---|
| 入力の指摘に起因する | 失敗を、その行の判定の証拠にする。結果区分は `rebuttal.md` § 4 のとおり、処置と反論の検証で決める（下の表）。ID は元のまま（子 ID を含む）で、新しい行は作らない |
| 修正の差分が持ち込んだ | `Regression N` |
| 上の 2 つと確かめられないが、このブランチを変えれば直せる | 新しい `Finding N`（その cycle で未使用の次の番号）。Origin は `Initial` |
| このブランチを変えても直らない（実行環境の故障、外部サービスの停止など） | 行を作らず `ABORT` |
| 必要な比較ができない（baseline の記録がない、読めない、古い） | 行を作らず `ABORT` |

入力の指摘に起因する失敗の結果区分は次のとおり。これは § 4 を当てはめた結果で、skill には写さず § 4 を指す。

| 処置と検証の結果 | 結果区分 | 残件の Summary |
|---|---|---|
| `Agree` で、修正が求めた結果を満たしていない | `Unresolved / remains` | まだ満たしていない結果 |
| `Rebuttal` の主張を、失敗が否定する | `Rebuttal rejected / remains` | 同上 |
| `Rebuttal` の一部だけが成り立ち、残りを失敗が否定する | `Partially accepted` | 成り立たない部分だけ |

- 残件の行には、失敗したコマンドと結果（Basis）、直った後に成り立つべき状態と理由（Summary）を書く。書き方は `review-proportionality.md` § 2 に従う。
- 比較のコマンドは、記録がない・古い場合も終了コード 0 と `regressions: []` を返す。そのため `verdict` の値まで見る。
- 記録がなくても、baseline の工程がない workflow だと確かめられれば、すべての gate をそのまま実行して判定する。`fix-code` Step 3 と同じ読み方である。

#### 差し戻しの理由にしないもの

今までどおり「Observations outside the verdict」に書くだけにする。

- 前からある、修正と関係のない問題（`Unrelated discovery`）
- `Should Fix` 相当の問題
- 求めた結果を満たした修正への、任意の提案（`Suggestion on the fix`）

ただし、テスト・gate の失敗は、この欄に書いて `PASS` にすることはできない。
修正と関係のない「発見」は判定に入れないが、「合格の条件を満たさないこと」は原因にかかわらず判定に入れる、という区別である。`verify-change` の「HEAD での検証の失敗」と同じ位置づけになる。

### 使用例

すべての指摘が直り、修正が不具合を 1 件持ち込んだとき（#612 の例）:

```markdown
| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` | （根拠） |
| Regression 1 | （判定に含める） | Finding 1 の修正が持ち込んだ |

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Regression 1 | 完了済みの member の、再開に使わないプロファイルで series が止まらないこと（理由: 再開の契約） | Finding 1 の修正、`series/loader.py:175–189`、`5749ea8` | `Regression` |
```

status は `RETRY`。`fix-code` は `Regression 1` に、同意か反論を 1 件として決める。次の `verify-code` は、`Regression 1` をほかの行と同じく結果区分で判定する。

境界の例:

| 状況 | status | 残件の行 |
|---|---|---|
| 同意した指摘と同じ原因の別の経路が、修正前から残っていた | `RETRY` | 元の `Finding N`（`Unresolved / remains`） |
| 同じ原因の別の経路が、修正で新しく壊れた（#767） | `RETRY` | `Regression N`（`Regression`） |
| 修正が、変えないと決めた終了コードを変えた（#721） | `RETRY`。契約を変えるかを人が決める必要があれば `ABORT` | `RETRY` なら `Regression N`（`Regression`） |
| 「既に契約を満たす」という反論を、テストの失敗が否定した | `RETRY` | 元の `Finding N`（`Rebuttal rejected / remains`） |
| 元の指摘はすべて閉じた。修正が原因と確かめられないが、ブランチで直せるテストの失敗が 1 件ある | `RETRY` | 新しい `Finding N`（`Initial`）の 1 行だけ |
| 指摘はすべて閉じ、比較で新しい失敗が 0 件で、既知の失敗だけが残る | `PASS` | なし |
| 比較の `verdict` が `stale_baseline` か `missing_baseline` | `ABORT` | なし |

### エラー

| 失敗 | 扱い |
|---|---|
| 処置表や版がない | 変えない（`rebuttal.md` § 1.4） |
| 修正前の版を参照できない | 差分による不具合の判定をしない（同 § 1.4）。テストと gate の判定は現在の版で行う |
| `test`・`commit` の手順がない | 変えない（`ABORT`） |

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `.claude/skills/kaji-issue-verify-code/SKILL.md` | 下の「方針」1 |
| `.claude/skills/kaji-issue-fix-code/SKILL.md` | 40 行の括弧書きを外す。Step 2 の「each row」に `Regression N` を含むと書く |
| `.claude/skills/_shared/rebuttal.md` | § 1.2 の ID の列、「Verifying side output」（86〜87 行）、入力元の表。§ 5 |
| `.claude/skills/_shared/review-proportionality.md` | § 5（128〜142 行、155 行）と § 6 の最後の例（166 行） |
| `.claude/skills/kaji-i-dev-final-check/SKILL.md` | 133〜136 行の「Observations outside the verdict from verify-code」を消す |
| `docs/dev/shared_skill_rules.md`、`.ja.md` | 28 行と 34〜35 行 |
| `docs/dev/development_workflow.md`、`.ja.md` | `verify-code` の説明（306 行、307 行） |
| `docs/dev/workflow_completion_criteria.md`、`.ja.md` | 確認側の新規指摘の説明（226 行、214 行） |
| `docs/adr/001-review-cycle-pattern.md` | Status の注記（8 行） |
| `tests/test_skill_rebuttal.py`、`tests/test_skill_review_proportionality.py` | 「テスト戦略」 |
| `CHANGELOG.md` | `### Changed` |

`kaji_harness/` と workflow YAML は変えない。`verify-code` の `RETRY` は、`dev.yaml` ですでに `fix-code` に進む。

## 制約・前提条件

- ほかの 6 つの工程の扱い、`Must Fix` の定義、反論できる条件、上限の 3 回、`final-check` が 2 回目以降の差し戻しに使える 3 つの理由は変えない。
- `verify-code` の説明の整理は、判定が変わる箇所に限る。動作を変えない整理は、#710 段階 4 の別の Issue で行う。
- `RETRY` が増え、上限で止まる案件が出るかもしれない。`Regression N` を `Must Fix` 相当に限ることで抑え、完了後の実案件 5 件で確かめる（Issue の「ワークフロー完了後の確認項目」）。
- 変更の前に `verify-code` を終えた進行中の案件では、記録だけされた不具合を `final-check` が名指しで読まなくなる。完了条件と gate の確認は `final-check` に残るので、移行のための記述は足さない。

## 方針

1. **`verify-code`**
   - 冒頭、frontmatter の `description`、「Difference between verify and review」の表: 新しい指摘は、修正で生じた不具合と、テスト・gate の失敗に限り、どちらも判定に含めると書く。
   - Step 1 の 3: 合格の条件に、`verdict` の値を見ることと、比較できないときの扱いを足す。
   - 2.2: 題を「included in the verdict」とし、`verify-design` の 2.2 と同じ書き方にする。
   - 「失敗の振り分け」の節を 2.2 の後に足す。提案と無関係な発見の節は、その後ろへ送る。
   - 報告の雛形: 判定の表と残件表に、`Regression 1` の行と、テスト・gate の失敗による新しい `Finding N` の行を足し、「Observations outside the verdict」から不具合の行と注記を外す。列は変えない。
   - 「Choosing the status」: 上の「status の決め方」に合わせる。
2. **`rebuttal.md`**
   - § 5: skill ごとの表をやめ、「確認する側は、修正で生じた不具合を判定に含め、`RETRY` とする」という 1 つの規則にする。`kaji-pr-verify` の、不具合はスレッドの数え方の対象にしないという注記は残す。
   - § 5 の「unrelated findings are only reported」の制限を受けない確認の一覧に、`verify-code` のテスト・gate の失敗を足す。
   - § 5 の冒頭: 確認中の新しい発見を 2 つに分ける説明に、合格の条件を満たさないことは「発見」ではなく、下の一覧に従うと足す。
   - § 1.2 の「Verifying side output」: `RETRY` の残件表は、閉じていない行、修正で生じた不具合、§ 5 の一覧の確認で見つけた直すべきものの 3 つから作る、とする。これで、元の指摘がすべて閉じていても、失敗の行が `fix-code` に渡る。
   - § 1.2 の ID の列: 確認する工程が新しい `Finding N` を付けるのは、§ 5 の一覧の確認で見つけたものだけだと足す。
   - この 2 つは、`verify-change` が今もしていること（「new findings included in the verdict」を残件表に載せる）を正本に書くもので、ほかの 6 つの工程の扱いは変わらない。
3. **`review-proportionality.md`**: 判定外に書くものを、提案と無関係な発見の 2 種類にする。`Regression N` は、設計でもコードでも判定に含める。累積の比較の「コードではほとんど当たらない」という注記を外す。
4. **文書**: 例外と「扱いは skill ごと」という記述を外し、日英をそろえる。
   「確認側の新規指摘は修正による退行に限る」と書いている `shared_skill_rules`、`workflow_completion_criteria`、ADR 001 の注記には、`rebuttal.md` § 5 の一覧の確認（`verify-code` のテスト・gate の失敗を含む）は別だと足す。`development_workflow` の `verify-code` の説明にも、判定に含めるものとして両方を書く。
   `docs/rfc/review-proportionality.md` は、基準の版（`0aea134`）を明記した当時の調査の記録なので変えない。

振り分けの規則の正本は `verify-code` に置く。使うのがこの skill だけだからである。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 修正で生じた不具合を判定に含める | `Regression N` として残件表に載せ、`RETRY` | 人の決定: Issue「方針」「重要判断」（保守者の指示、2026-12-27） | 書き方を `verify-design` の 2.2 と報告の雛形にそろえる |
| `rebuttal.md` § 5 を 1 つの規則にする | 表をやめ、`kaji-pr-verify` の注記を残す | 人の決定: Issue「方針」 | 制限を受けない確認の一覧は残し、1 項目を足す |
| テスト・gate の失敗をこの Issue で扱う | `PASS` にしない | AI の仮定: Issue「重要判断」に記録済み。`review-design` で確かめる | 「失敗の振り分け」 |
| 必要な比較ができないとき | `ABORT` | AI の仮定。実装の後は baseline を測り直せず（`baseline-check.md`「Re-measurement and resume」）、`fix-code` に戻しても直らない。方針確認のコメントも `ABORT` を推奨。後から変えられる。`review-design` で確かめる | 残件があっても `ABORT` を優先する |
| 修正が原因と確かめられない失敗 | 直せるなら新しい `Finding N` で `RETRY`、直せないなら `ABORT` | AI の仮定。`fix-code` の入力は残件表だけなので、行がないと直す対象が伝わらない（方針確認の申し送り 1）。`review-code` も gate の失敗を差し戻す。後から変えられる。`review-design` と実案件 5 件で確かめる | Origin は既存の `Initial` を使い、値を増やさない |

未決の one-way door はない。`review-code` は、記録がない・古い場合を差し戻しとしていて、`verify-code` とは異なる。`review-code` の扱いは Issue の範囲外なので変えない。

## テスト戦略

### 変更タイプ

runtime のコード変更として扱う（agent に渡す指示が変わる）。あわせて文書を直す。`kaji_harness/` の処理は変わらない。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

文章の完全一致ではなく、節・表の行・要点の語で確かめる。今の扱いを固定している検査は、次に置き換える。どれも変更前に失敗する。

| 対象 | 確かめること |
|---|---|
| `rebuttal.md` § 1.2 | 「Verifying side output」が、残件表を作る元として、閉じていない行、修正で生じた不具合、§ 5 の一覧の確認で見つけたものの 3 つを挙げる |
| `rebuttal.md` § 5 | 判定に含める規則が全体に 1 つだけあり、skill ごとの表がない。`kaji-pr-verify` の注記が残る。`verify-code` のテスト・gate の失敗が、制限を受けない確認にある |
| 確認の 7 つの skill | 例外なしで、修正で生じた不具合を判定に含めると書いている |
| `review-proportionality.md` § 5・§ 6 | 判定外の種類が 2 つで、不具合の例の結果が `RETRY` |
| `verify-code` の雛形 | 残件表に、Origin が `Regression` の行がある。判定外の欄に不具合の行がない。両方の表の列は変わらない |
| `verify-code` の失敗の振り分け | 入力の指摘に起因する失敗は、`rebuttal.md` § 4 の結果区分と元の ID を使い、1 つの区分に固定していない。修正が原因と確かめられない、直せる失敗は、新しい `Finding N` として残件表に載る |
| `shared_skill_rules` と `workflow_completion_criteria` の日英 | 確認側の新規指摘の説明が、テスト・gate の失敗を除外していない |
| `verify-code` の status の表 | `PASS` は、不具合がなく、テストと gate が合格していることを求める。`RETRY` に `Regression N` と直せる失敗がある。`ABORT` に比較できない場合があり、`RETRY` より優先する |
| `verify-code` の合格の条件 | `known_failures` では、`verdict: ok` と新しい失敗 0 件で合格になる |
| `fix-code` Step 2 | 残件表の `Regression N` にも、1 件ずつ対応を決める |
| `final-check` | `verify-code` の判定外の欄を読む手順がない。2 回目以降の 3 つの理由は残る |

次は既存のテストが守っているので、足さない。

- `fix-code` が `verify-code` の最新の `RETRY` を入力にすること（`tests/test_verdict_history.py`）
- 比較のコマンドが、古い記録で `stale_baseline` を返すこと（`tests/test_baseline.py`）
- `verify-code` が 3 つの status を持つこと（`tests/test_skill_harness_adaptation.py`）

### Large テスト

足さない。外部 API や subprocess の処理は変わらず、Large で確かめる対象がない。
agent が指示どおり判定するかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。完了後の実案件 5 件で確かめる。

### 変更固有の検証

- `make check` と `make verify-docs`
- 例外の記述が残っていないことを、次の検索で確かめる。変更前は `verify-code` に関する行が当たる。変更後は 0 件になる（`grep` の終了コードは 1）

  ```bash
  grep -rnE 'only recorded|[Oo]nly record(s)? and report|[Oo]nly recorded and reported|record and report only|are outside the verdict|Observations outside the verdict from verify-code|do not enter the Remaining items|recorded outside the verdict|limits itself to recording|handling differs per skill|記録・報告にとどめる|記録のみ|扱いは skill ごと|スキルごとの規則' \
    .claude/skills docs --include='*.md' --exclude-dir=rfc
  ```

- 「境界の例」の 7 件を、書き換えた `verify-code` と `rebuttal.md` の文章に当てはめ、status と残件の行が同じになることを実装の報告に書く

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | あり | ADR 001 の注記が「判定に含めるかはスキルごと」と書いている。決定は変えない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | `shared_skill_rules`、`development_workflow`、`workflow_completion_criteria` の日英。`baseline-check` は比較の手順だけを書いていて、status は skill が決めるので変えない |
| docs/reference/ | なし | API と規約は変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| docs/rfc/review-proportionality.md | なし | 版を明記した当時の調査の記録である |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | 配布する skill の判定が変わる。`RETRY` の遷移は既存の workflow にあり、導入先の対応は要らないので `BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 要件 | <https://github.com/apokamo/kaji/issues/794>（本文と、方針確認のコメント） | 「方針」「完了条件」「重要判断」、設計への申し送り 1〜5 |
| 今の例外 | `.claude/skills/_shared/rebuttal.md` § 5（192〜202 行） | 「`kaji-issue-verify-code` … Only recorded and reported (not included in the verdict …)」。ほかの 6 つは「Included in the verdict (`RETRY`)」 |
| 残件表の契約 | 同 § 1.2 | 「make Remaining items from the rows that are not closed and the regressions included in the verdict」（確認側の出力。変更する）、「An item not listed in Remaining items is closed」「Do not drop IDs and do not add new IDs」（修正側） |
| 結果区分 | 同 § 4 | 「`Unresolved / remains` … `Agree` but not resolved」「`Rebuttal rejected / remains`」「`Partially accepted`」。1 行に 1 つ |
| 制限を受けない確認の前例 | 同 § 5 の一覧、`.claude/skills/kaji-issue-small-change-review/SKILL.md` 201〜207 行、233 行 | `verify-change` は「verification failure on HEAD」で `RETRY` にし、残件表に「regressions and new findings included in the verdict」を載せる |
| 判定が書かれていない箇所 | `.claude/skills/kaji-issue-verify-code/SKILL.md` Step 1 の 3、「Choosing the status」 | 「0 regressions are required」「all of them must pass」とあるが、status の表にテストの失敗がない |
| 書き方の手本 | `.claude/skills/kaji-issue-verify-design/SKILL.md` 2.2 と報告の雛形 | 「**include it in the judgment** (`RETRY`)」 |
| `review-code` の扱い | `.claude/skills/kaji-issue-review-code/SKILL.md` Step 1.5 の 4 | 「A failing gate command, a regression, or a stale / missing baseline: **Changes Requested**」 |
| `fix-code` の扱い | `.claude/skills/kaji-issue-fix-code/SKILL.md` Step 1 の 2、Step 3 | 入力は最新の `RETRY` の残件表だけ。「A missing or stale baseline is a failed gate, not a pass」 |
| 比較と測り直し | `docs/dev/baseline-check.md`「Before commit and in later reviews」「Re-measurement and resume」 | 「`verdict: ok` and `regressions: []`」。実装の commit の後は測らず、`ABORT` にする |
| 比較のコマンドの出力 | `kaji_harness/scripts/baseline_precheck.py` 581〜591 行 | `missing_baseline` と `stale_baseline` は、`regressions: []` と終了コード 0 で返る |
| 確認側の新規指摘の説明 | `docs/dev/workflow_completion_criteria.md` 226 行、`.ja.md` 214 行、`docs/dev/shared_skill_rules.md` 34 行 | 「new findings on the checking side are limited to regressions caused by the fix」 |
| 遷移 | `.kaji/wf/official/dev.yaml` 136〜142 行 | `verify-code` の `RETRY: fix-code`、`ABORT: end` |
| `Must Fix` の定義 | `.claude/skills/_shared/review-proportionality.md` § 2 | 違反（quality gate を含む）、実害、元に戻せない損失か安全上の問題 |
| 例外を決めた設計 | `draft/design/issue-591-feat-skills-skill.md`「確認側の退行の扱い」 | 記録した不具合は `final-check` が読む、という前提 |
| 実例 | [#593](https://github.com/apokamo/kaji/issues/593#issuecomment-7242042407)、[#612](https://github.com/apokamo/kaji/issues/612#issuecomment-7460973249)、[#721](https://github.com/apokamo/kaji/issues/721#issuecomment-8047682668)、[#767](https://github.com/apokamo/kaji/issues/767#issuecomment-8076404726) | 記録だけで通った不具合の、その後 |
| テストの規約 | `docs/dev/testing-convention.md` | サイズの分類と、足さない理由の書き方 |

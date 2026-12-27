# [設計] PR の指摘への対応の確認で、テストの失敗と PR の版との違いを判定に含める

Issue: #810

## 概要

`kaji-pr-verify` は、テストと gate が合格の条件を満たし、かつテストした版が PR の head と同じときだけ `PASS` を返すようにする。
テストと gate の走らせ方、合格の条件、失敗の振り分けは、`kaji-issue-verify-code` から新しい共通の文書 `_shared/verify-gate.md` に移し、2 つの skill が同じものを使う。

以下、`verify-code` は `kaji-issue-verify-code`、`pr-verify` は `kaji-pr-verify`、`pr-fix` は `kaji-pr-fix` を指す。`_shared/` は `.claude/skills/_shared/` である。
行番号は `ba201edf` のものである。

## 背景・目的

### ユーザーストーリー

kaji の利用者として、PR の指摘を直した後の確認では、テストと gate に合格し、PR の head と一致する版だけを承認してほしい。人が見ていなくても、壊れた版や、確かめていない版が承認されないからである。

### 現状の問題

`pr-verify` の `PASS` の後は `close` だけで、ほかの確認はない。それなのに、次の 3 つが判定に入っていない（詳しくは Issue の「現状の問題」①〜③）。

1. gate が失敗したときの判定が書かれていない。「関係のない発見は判定に含めない」に従うと、報告だけで `PASS` にできる。
2. 着手時から失敗しているテスト、gate に入っていないテスト、変更の種類ごとの確認の扱いが書かれていない。
3. 確認した版を手元の HEAD とだけ比べ、PR の head と比べない。

### 採らなかった案

Issue の「検討した案」のほかに、設計で次を比べた。

| 案 | 採らない理由 |
|---|---|
| `pr-verify` から `verify-code` の Step 1 と 2.3 を直接指す | 別の skill の手順の途中を読ませることになる。`verify-code` だけの事情（完了条件の未達、`review-proportionality.md`）も混ざる |
| `project-procedures.md` に足す | この文書は「repo の手順の探し方」を決めるもので、実装や commit の工程も読む。確認する側だけの振り分けを置くと役割が広がる |
| `rebuttal.md` § 5 に足す | 反論と指摘の扱いの文書で、コマンドの走らせ方を置く場所ではない。確認する 7 つの工程すべての決まりにも見える |
| `fix-commit.md` § 2 と合わせる | こちらは「合格するまで commit しない」という修正する側の条件で、失敗を status に振り分けない |

## インターフェース

### 入力

コンテキスト変数、最新の対応報告（処置表と版）、その入力の残件表は変えない。加えて次を読む。

| 入力 | 取り方 | 必須 |
|---|---|---|
| baseline の記録 | `[worktree_dir]/.kaji-artifacts/baseline/baseline.json`（`project-procedures.md`「Baseline artifact」） | 任意（ないときの扱いは「baseline の記録がないとき」） |
| PR の head（full SHA） | `kaji pr view [pr_id] --json headRefOid --jq .headRefOid` | 必須。取れなければ `ABORT` |

### 出力

verdict の status の種類、残件表と処置表の列、workflow の遷移は変えない。変わるのは status の条件と、結果のコメントの中身である。

#### 3 つの版

| 記号 | 版 |
|---|---|
| T | 処置表の修正後の版 |
| H | テストと gate を走らせた HEAD（走らせる前に記録した full SHA） |
| P | PR の head。すべてのコマンドが終わった後、スレッドの解決と投稿より前に取る |

| 比較 | 判定 |
|---|---|
| H ≠ P（T はどれでもよい） | `ABORT` |
| H = P、T ≠ H | 今と同じ「報告と実際の食い違い」。当たる行を `Unresolved / remains` にして `RETRY` |
| T = H = P | 版の条件を満たす |

#### status の決め方

`ABORT` は `RETRY` より優先する。残件があっても、`pr-fix` に戻すだけでは進めないからである。

| status | 条件 |
|---|---|
| `PASS` | すべての行が `Fixed` か `Rebuttal accepted / finding withdrawn`。修正による退行がない。テストと gate が合格の条件を満たす。H = P |
| `RETRY` | 残件表に 1 行以上ある: 閉じていない行、`Regression N`、テストと gate の失敗による新しい `Finding N` |
| `ABORT` | 次のどれか: H ≠ P／必要な手順（`test`・`commit`）がない／必要な比較ができない／このブランチを変えても直らない失敗／人の判断が要る指摘（後から変えにくい未決の判断を含む）／PR か worktree が見つからない／レビューか PR の head の取得に失敗した／Step 0 の provider の不一致／そのほかの重大な問題 |

スレッドの解決に失敗しても status は変わらない（今のまま）。

#### 合格の条件と失敗の振り分け（`_shared/verify-gate.md`）

`verify-code` の Step 1 の 3（49〜69 行）と 2.3（111〜124 行）の内容を、意味を変えずに移す。節は 3 つとする。

| 節 | 内容 |
|---|---|
| § 1 走らせるもの | baseline の記録の確認。`test`・`commit` の手順と、ないときの `ABORT`。gate に入っていない `test` のコマンド。ブランチの差分の種類ごとの確認。走らせる前に HEAD と `git status` を記録すること |
| § 2 合格の条件 | すべて終了コード 0。終了後も HEAD が同じ。前後とも作業ツリーが空。比較で置き換えたときは `verdict: ok` かつ `regressions: []`。既知の失敗が残ることは不合格にしない |
| § 3 失敗の振り分け | 満たさなければ、原因にかかわらず `PASS` にしない。原因ごとの扱いは下の表 |

| 原因 | 扱い |
|---|---|
| 入力の指摘によるもの | その行の証拠にする。結果区分は `rebuttal.md` § 4 で選び、元の ID（子 ID を含む）を保つ。行を足さない |
| 修正の差分が持ち込んだもの | `Regression N` |
| 上の 2 つと確かめられないが、このブランチを変えれば直るもの | 新しい `Finding N`、Origin は `Initial` |
| このブランチを変えても直らないもの | 行を作らず `ABORT` |
| 必要な比較ができない | 行を作らず `ABORT` |

残件の行には、失敗したコマンドと結果（Basis）、成り立つべき状態と理由（Summary）を書く。`review-proportionality.md` は設計とコードの 6 つの skill だけの決まりなので、共通の文書からは指さず、`verify-code` の 2.3 に残す。

#### baseline の記録がないとき

`verify-code` と同じく、baseline の工程がない workflow だと確かめられたときだけ、gate をそのまま走らせる。確かめられなければ「必要な比較ができない」として `ABORT` にする。
`pr-verify` は `docs` でも使うので、確かめ方を `pr-verify` に書く。次のどちらかなら、工程がないとみなす。

- Issue が `type:docs` である
- PR を作った workflow の定義に、skill `kaji-baseline-precheck` の工程がない

今の実行の workflow の名前だけでは決めない。`/kaji-review-cycle` は、`docs` で作った PR にも `dev.yaml` を使うからである。

#### 結果のコメント

| 判定 | 投稿 | スレッドの解決 |
|---|---|---|
| `PASS`・`RETRY` | 今と同じ `kaji pr review`（`--approve`・`--request-changes`） | 今と同じ |
| Step 3 まで進んだ後の `ABORT` | `kaji pr comment`。承認にも差し戻しにもしない | しない |
| それより前の `ABORT` | しない。verdict に理由を書く | しない |

- どのコメントにも、確認した版（H と P）、走らせたコマンドごとの終了コードと結果を書く。`RETRY` の残件表には、新しい `Finding N` の例を足す。
- `ABORT` に `kaji pr review` を使わないのは、`pr-fix` が `CHANGES_REQUESTED` と `APPROVED` の結果を入力の選択に使うからである。ふつうのコメントは選ばれない。

### 使用例

H ≠ P のときの verdict:

```yaml
status: ABORT
reason: |
  テストした版が PR の head と違う
evidence: |
  テストした HEAD: <H>。PR の head: <P>。処置表の修正後の版: <T>
suggestion: |
  PR の head は HEAD の祖先で、手元の commit が push されていない。
  worktree で push してから、pr-verify からやり直す（kaji run <workflow> 810 --from pr-verify）
```

`suggestion` は、次のどちらかを書く。

| 状態 | 再開のしかた |
|---|---|
| P が H の祖先（push されていない） | worktree で push し、`pr-verify` からやり直す |
| それ以外（worktree にない commit が PR にある。両方に別の commit がある場合を含む） | 人がその commit を確かめ、残すものを worktree に取り込んで HEAD と PR の head をそろえ、`review-poll` からやり直す。まだレビューを受けていない commit だからである |

skill は push も取り込みもしない。

#### 判定の例

A・B・C は互いに違う commit である。書いていない条件は満たすものとする。

| # | 状況 | T / H / P | status | 残件の行 |
|---|---|---|---|---|
| 1 | 指摘はすべて解消。修正の差分が別のテストを壊した | A / A / A | `RETRY` | `Regression N` |
| 2 | 指摘はすべて解消。修正が原因と確かめられない失敗があり、ブランチを直せば通る | A / A / A | `RETRY` | 新しい `Finding N`（`Initial`） |
| 3 | 解消したはずの指摘に当たるテストが失敗した | A / A / A | `RETRY` | 元の ID（`Unresolved / remains`） |
| 4 | 外部サービスの停止で、テストが動かない | A / A / A | `ABORT` | なし |
| 5 | 着手時から失敗しているテストだけが残り、比較は `verdict: ok`、`regressions: []` | A / A / A | `PASS` | なし |
| 6 | 比較が `missing_baseline` か `stale_baseline`（終了コードは 0） | A / A / A | `ABORT` | なし |
| 7 | `docs` の PR で baseline の記録がない。gate は合格 | A / A / A | `PASS` | なし |
| 8 | 修正が文書だけを変え、リンクが切れている | A / A / A | `RETRY` | `Regression N` |
| 9 | 修正が commit されているが、push されていない | B / B / A | `ABORT` | なし |
| 10 | テストした後の PR に、処置表にない commit が積まれている | A / A / B | `ABORT` | なし |
| 11 | 処置表にない commit が PR と worktree の両方にある | A / B / B | `RETRY` | 当たる行（`Unresolved / remains`） |
| 12 | 3 つとも違う | A / B / C | `ABORT` | なし |
| 13 | 作業ツリーに commit していない変更が残っている | A / A / A | `PASS` にしない。§ 3 で振り分ける（ふつうは `RETRY`） | 新しい `Finding N` など |
| 14 | すべて反論し、commit がない（#745）。反論を認め、gate は合格 | A / A / A | `PASS` | なし |

### エラー

| 失敗 | 扱い |
|---|---|
| 処置表や版の記録がない | 変えない（`rebuttal.md` § 1.4。当たる行を `Unresolved / remains`） |
| 修正前の版の記録はあるが、参照できない | 同 § 1.4 のまま。差分による退行の判定をせず、現在の版で判定する。テストと gate の失敗は § 3 で振り分ける |
| レビューの取得に失敗した | `ABORT`。「指摘がない」とは扱わない |
| PR の head が取れない、空である | `ABORT`。一致したとは扱わない |
| `ABORT` のコメントの投稿に失敗した | status は `ABORT` のまま。verdict に同じ内容があるので、投稿できなかったことを添える |

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `.claude/skills/_shared/verify-gate.md` | 新しく作る。上の § 1〜§ 3 |
| `.claude/skills/kaji-issue-verify-code/SKILL.md` | Step 1 の 3 と 2.3 の本文を、共通の文書への参照に置き換える。動作は変えない |
| `.claude/skills/kaji-pr-verify/SKILL.md` | 「方針」2 |
| `.claude/skills/_shared/rebuttal.md` | § 5 の一覧の、テストと gate の項目（204〜205 行）に `pr-verify` を加え、振り分けの参照先を `verify-gate.md` § 3 にする |
| `docs/dev/shared_skill_rules.md`、`.ja.md` | 35 行の一覧に `pr-verify` を加える。共通の文書の表に `verify-gate.md` の行を足す |
| `docs/dev/workflow_completion_criteria.md`、`.ja.md` | 227 行（日本語版は 215 行）の例に `pr-verify` を加える |
| `docs/dev/baseline-check.md`、`.ja.md` | 比較の手順を使う skill の一覧（129 行、日本語版は 125 行）に `pr-verify` を加える。#807 から使っている `pr-fix` も抜けているので、同じ文で加える |
| `docs/adr/001-review-cycle-pattern.md` | 9 行の注記の例に `pr-verify` を加える。決定は変えない |
| `CHANGELOG.md` | `### Changed` |
| `tests/` の skill のテスト | 「テスト戦略」 |

`kaji_harness/`、workflow の YAML、`pr-fix`、`kaji-review`、`kaji-issue-review-code` は変えない。
`pr-verify` の `RETRY` と `ABORT` の遷移は、3 つの workflow にすでにある。配布の一覧は `_shared` をディレクトリごと含むので、新しい文書も配布される。

## 制約・前提条件

- `verify-code` と `kaji-issue-review-code` の動作を変えない。`review-code` は、baseline がないときや古いときを差し戻しにするので、共通の文書を使わない。
- 判定を付けてから merge するまでの間に PR が変わることは、防がない（Issue の「スコープ境界」）。
- `pr-verify` の入力の決まり（#807）、Step 0、スレッドを解決する bash、Step の番号は変えない。整理は #811 で行う。
- 差し戻しの理由にしないものは変えない: 修正と関係のない前からの問題、`Should Fix` 相当の問題、スレッドの解決の失敗。
- 走らせるコマンドが増える。直近の 9 件の所要時間は中央値 5.1 分で、増えるのは主に文書のリンクの確認である。`pr-verify` の時間の上限 2400 秒に余裕がある。

## 方針

1. **`verify-gate.md` を作り、`verify-code` を参照に置き換える**
   - 文は `verify-code` から移し、skill に固有の部分だけを外す。「PR の前の最後の全体の実行である」という理由は `verify-code` に、「merge の前の最後の実行である」は `pr-verify` に書く。
   - `verify-code` の 2.3 の見出しは残す。status の表と報告の雛形が「2.3」を指しているからである。
   - `verify-code` の Step 1 で記録した HEAD を marker の `head` に使うことは変えない。
2. **`pr-verify`**
   - 冒頭と `description`、「Difference between verify and a new review」、2.3: テストと gate の失敗は「関係のない発見」ではなく、判定に含めると書く。
   - Step 1: レビューの取得の失敗と、worktree がないときを `ABORT` とする。記録はあるが参照できない版は `rebuttal.md` § 1.4 に従うと書く。
   - Step 3: 次の順にする。

     ```text
     1. verify-gate.md § 1 のとおりに走らせ、§ 2 で合否を決める（H を記録）
     2. 満たさなければ § 3 で振り分け、Step 2 の結果に反映する
     3. PR の head（P）を取り、H と比べる
     4. status を決める。ABORT ならスレッドを解決せず、Step 4 の ABORT の投稿へ進む
     ```
   - Step 3.5: 使う判定を「Step 3 を反映した後の判定」とする。`Fixed` とした指摘がテストの失敗で未解消に変わったとき、そのスレッドを閉じないためである。gate の失敗による新しい `Finding N` はスレッドに属さないので、まとめる対象に入れない。
   - Step 4: 雛形に確認した版とコマンドごとの結果を足し、`ABORT` の投稿を足す。
   - Step 5 と「Status selection criteria」: 上の「status の決め方」に合わせ、`ABORT` の再開のしかたを書く。
3. **文書**: 「変更スコープ」のとおり、日英をそろえる。

`pr-fix` は変えなくてよい。`pr-verify` の残件表を入力にし、返信先を「行の Basis にある根コメントの ID」に限っているので、ID のない新しい `Finding N` には、処置表だけで答えることになる。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| `pr-verify` の判定を直す | `verify-code` と同じ合格の条件と振り分けにする | 人の決定: Issue「重要判断」1 件目（保守者の委任、2026-12-27、#710 のコメント） | status の表と、判定の例 14 件 |
| 判定の変更と整理を分ける | 整理は #811 | Issue「重要判断」2 件目（出典は #710 の段階 4） | Step の番号と、スレッドを解決する bash を変えない |
| H ≠ P のとき | `ABORT` | AI の仮定（Issue「重要判断」3 件目に記録済み）。後から変えられる。`review-design` と完了後の実案件 3 件で確かめる | 3 つの版の比較表と、再開のしかた 2 通り |
| 共通の文の置き場所 | 新しい `_shared/verify-gate.md` | AI の仮定（Issue「重要判断」4 件目で、`_shared/` の 1 か所を第一とし、設計で決めるとしている）。先例は `fix-commit.md`。後から変えられる。`review-design` と `review-code` で確かめる | 3 つの節に分け、`review-proportionality.md` への参照は `verify-code` に残す |
| Step 3 より後の `ABORT` の記録 | PR のふつうのコメントに残す | AI の仮定。完了条件「結果のコメントに版とコマンドが残る」を満たし、`pr-fix` の入力の選択に影響しない。後から変えられる。`review-design` で確かめる | 早い段階の `ABORT` は verdict だけにする |
| baseline の工程がないことの確かめ方 | Issue の `type:docs` か、PR を作った workflow の定義 | AI の仮定。`docs.yaml` に baseline の工程がなく、`type:docs` の Issue は `dev` の `design` が `ABORT` にする。間違えて「工程がない」とみなしても、gate をそのまま走らせるので、失敗を見逃すことはない。後から変えられる。`review-design` で確かめる | `pr-verify` だけに書く |

後から変えにくい未決の判断はない。

## テスト戦略

### 変更タイプ

runtime のコード変更として扱う（agent に渡す指示が変わる）。あわせて文書を直す。`kaji_harness/` の処理は変わらない。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

文章の完全一致ではなく、節・表の行・要点の語で確かめる。

足す検査（どれも変更前に失敗する）:

| 対象 | 確かめること |
|---|---|
| 写しがないこと | `verify-code` と `pr-verify` がどちらも `verify-gate.md` の 3 つの節を指し、合格の条件と振り分けの表は `verify-gate.md` だけにある |
| `pr-verify` の status の表 | `PASS` に、テストと gate の合格と、PR の head との一致がある。`RETRY` に、退行と新しい `Finding N` がある。`ABORT` に「status の決め方」の条件がそろい、`RETRY` より優先する |
| `pr-verify` の版の比較 | PR の head を `headRefOid` で取り、テストした HEAD と比べる。違えば `ABORT` で、両方の版と 2 通りの再開のしかたを書く。処置表の版だけが違うときは `Unresolved / remains` のまま。比較は Step 3.5 と Step 4 より前にある |
| `pr-verify` の Step 3.5 | Step 3 を反映した後の判定を使う |
| `pr-verify` の投稿 | 3 つの判定の雛形に、確認した版とコマンドの結果の欄がある。`ABORT` は `kaji pr review` を使わない。残件表の例に Origin が `Initial` の行がある |
| `pr-verify` の baseline | 工程がないことの確かめ方がある |
| `rebuttal.md` § 5 と `shared_skill_rules`（日英） | 制限を受けない確認の一覧に、`pr-verify` のテストと gate がある |

直す検査（守る内容は変えず、読む場所を `verify-gate.md` に移す）:

| ファイル | 検査 |
|---|---|
| `tests/test_skill_rebuttal.py` | 合格の条件が `verdict: ok` まで見ること（baseline がない・古いときも、比較は終了コード 0 と空の `regressions` を返すため）。失敗の振り分けの表。§ 5 の一覧で `verify-code` に当たる項目 |
| `tests/test_skill_verify_contract.py` | § 5 が振り分けの場所を指すこと。baseline の規則を写さずに指すこと |
| `tests/test_skill_passed_version.py` | 実行の前後とも作業ツリーが空であること。`review-code` の検査はそのまま |
| `tests/test_project_procedures.py` | 必要な手順がないときの `ABORT` と、変更の種類ごとの確認。共通の文書を指す skill では、指した先も合わせて読む。後者の対象に `pr-verify` を加える |

### Large テスト

足さない。外部 API や subprocess の処理は変わらない。スレッドを解決する bash は、今の `large_local` のテストが守る。
agent が指示どおり判定するかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないからである。完了後の実案件 3 件で確かめる。

### 変更固有の検証

- `make check` と `make verify-docs`
- 「判定の例」の 14 件を、書き換えた `pr-verify`・`verify-gate.md`・`rebuttal.md` の文章に当てはめ、status と残件の行が同じになることを実装の報告に書く
- `verify-code` の動作が変わらないこと: 移す前の Step 1 の 3 と 2.3 の決まりを 1 つずつ挙げ、移した後のどこにあるかを実装の報告に対応表で書く
- `kaji pr view <PR> --json headRefOid --jq .headRefOid` が full SHA を 1 行で返すことを、既存の PR で確かめる

時間のかかる acceptance はない。入れ子の `kaji run` や外部の agent を使う検証をせず、`make check` の実測は約 200 秒（#737 と #745 の記録）で、どの工程の上限の 25% にも届かない。

## 完了条件との対応

| 完了条件 | 対応する箇所 |
|---|---|
| 例の判定が決まる | 「判定の例」1〜5、7〜10、13、14 |
| `ABORT` の条件が status の表から読める | 「status の決め方」 |
| 結果のコメントに版とコマンドの結果が残る | 「結果のコメント」 |
| 差し戻しの理由にならないものが変わらない | 「制約・前提条件」 |
| 制限を受けない確認の一覧に載る | 「変更スコープ」の `rebuttal.md`、`shared_skill_rules` |
| 写しがなく、`verify-code` と `review-code` の動作が変わらない | 「方針」1、「変更固有の検証」の対応表 |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | あり | ADR 001 の注記の例に加える。新しい ADR は要らない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | `shared_skill_rules`、`workflow_completion_criteria`、`baseline-check` の日英 |
| docs/guides/ | なし | `git-commit-flow` の `pr-verify` の説明は要約で、判定の詳細は `shared_skill_rules` を指している |
| docs/reference/ | なし | API と規約は変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | 配布する skill の判定が変わる。導入先の対応は要らないので `BREAKING CHANGE` ではない |

新しい恒久文書は、skill の共通の文書 `_shared/verify-gate.md` だけである。

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 要件 | <https://github.com/apokamo/kaji/issues/810>（本文と、「方針の確認」のコメント） | 「方針」「完了条件」「重要判断」と、設計への申し送り。3 つの版の区別、`ABORT` の優先、共通にする範囲を決めている |
| 今の `pr-verify` | `.claude/skills/kaji-pr-verify/SKILL.md` Step 1 の 4、Step 3（175 行）、「Status selection criteria」（363 行） | 「If the post-fix SHA differs from HEAD, treat it as "report does not match reality"」。Step 3 に失敗したときの判定がない。`ABORT` は「A serious problem / provider mismatch in Step 0」だけ |
| 合わせる先 | `.claude/skills/kaji-issue-verify-code/SKILL.md` Step 1 の 3（49〜69 行）、2.3（111〜124 行）、「Choosing the status」（200 行） | 「When the pass condition of Step 1 is not met, never return `PASS`, whatever the cause」「`ABORT` takes priority over `RETRY`」 |
| 制限を受けない確認 | `.claude/skills/_shared/rebuttal.md` § 5（204〜205 行）、版の扱いは § 1.3・§ 1.4 | 「The tests and the gate that `kaji-issue-verify-code` runs: when they do not meet the pass condition, the verdict is never `PASS`」 |
| repo の手順 | `.claude/skills/_shared/project-procedures.md`「Baseline artifact」「Checks for a kind of change」 | 「no artifact (workflows without a baseline step): run every resolved gate command as is」 |
| 比例性の規約の範囲 | `.claude/skills/_shared/review-proportionality.md` § 1 | 「This file applies only to these six skills」。`pr-verify` は含まれない |
| 共通の文書の先例 | `.claude/skills/_shared/fix-commit.md` | 「Used by `kaji-issue-fix-code` and `kaji-pr-fix`. The skills point to the sections here and do not copy them」 |
| `pr-fix` の入力と返信先 | `.claude/skills/kaji-pr-fix/SKILL.md` Step 1 の 4、5.1 | 入力は `<!-- kaji-review: state=… -->` のコメントか、state が付いたレビュー。「The reply targets are only the root comment IDs tied to the rows」 |
| `review-code` の違い | `.claude/skills/kaji-issue-review-code/SKILL.md` Step 1.5 の 4 | 「a stale / missing baseline: **Changes Requested**」 |
| 比較のコマンドの出力 | `kaji_harness/scripts/baseline_precheck.py` 587〜590 行、`docs/dev/baseline-check.md`「Before commit and in later reviews」 | `missing_baseline` と `stale_baseline` でも `regressions: []` を返す。合格は「`verdict: ok` and `regressions: []`」 |
| 遷移と baseline の有無 | `.kaji/wf/official/dev.yaml`、`docs.yaml`、`.kaji/wf/custom/dev/dev-small.yaml` | `pr-verify` は `PASS: close`、`RETRY: pr-fix`、`ABORT: end`。`docs.yaml` に baseline の工程がない |
| `/kaji-review-cycle` の workflow | `.claude/skills/kaji-review-cycle/SKILL.md` | `kaji run .kaji/wf/official/dev.yaml <issue_id> --from review-poll --before close` を固定で使う |
| 版を固定しない経路 | `kaji_harness/issue_close.py` 298〜334 行（`_approved_evidence`） | 「照合しないのは … `review-poll` が PASS でない経路（`review` / `pr-verify` の PASS が承認）」 |
| 投稿の形 | `kaji_harness/commands/pr.py` 692 行（`_github_pr_review`） | 自分の PR では、marker を付けたコメントとして投稿する。`kaji pr comment` は marker を付けない |
| 実例 | [#737 の確認](https://github.com/apokamo/kaji/pull/748)、[#745 の確認](https://github.com/apokamo/kaji/pull/749) | 手順にない確認として、PR の head との一致と文書のリンクの確認を記録している。#745 は、すべて反論で修正前後の版が同じ |
| テストの規約 | `docs/dev/testing-convention.md` | サイズの分類と、足さない理由の書き方 |

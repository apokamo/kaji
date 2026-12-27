# [設計] 着手前レビューの差し戻しを、着手すると困る問題に絞る

Issue: #802

## 概要

`kaji-issue-review-ready` に「Readiness criteria」の節を 1 つ作り、着手できる本文の基準と、`RETRY`・`ABORT` にする条件をそこだけに書く。
基準に当たらない指摘は「改善の提案」として報告に残し、`PASS` を返す。観点の表・一覧と番号はなくし、`kaji-issue-fix-ready`、`kaji-issue-create`、テンプレート、`docs/dev/` はこの節を参照する。

## 背景・目的

- kaji の利用者として、本文の形式が少し足りないだけなら、そのまま着手してほしい。1 回の修正と再レビューを、意味のある問題だけに使うため。
- kaji の利用者として、目的を外す、完了を判定できない、人の判断が抜けている、といった問題は着手の前に止めてほしい。後の工程の手戻りを避けるため。

実績と重なりの一覧は、Issue の「現状の問題」のとおり。

### 基準の置き場所

| 案 | 採否 | 理由 |
|----|------|------|
| `kaji-issue-review-ready/SKILL.md` の中の節 | 採用 | レビューは毎回この基準を使うので、分けても読む量は減らない。修正と起票は節だけを参照できる。`kaji-issue-design` が `kaji-issue-review-design` の節を基準として参照しているのと同じ形で、`rebuttal.md` § 2 の「Other reviews follow their own skill」とも合う |
| `_shared/` に新しいファイルを作る | 不採用 | 参照が 1 段増えるだけで、判定する skill は 1 つしかない |
| `docs/dev/workflow_completion_criteria.md` に書く | 不採用 | 完了条件の書き方と工程ごとの証跡の文書で、着手の可否は一部にすぎない |
| `_shared/review-proportionality.md` § 2 を使う | 不採用 | 「必須の規約に反する」を条件に含むので、書式だけの指摘が残る（Issue の重要判断） |

## インターフェース

### 入力

変わらない。`issue_id`（context variable。手で実行したときは `$ARGUMENTS` の最初の引数）と `issue_ref`（手で実行したときは `#<issue_id>`）。
判断に使うのは、Issue の本文、ラベル、人のコメント、本文が正本とするものである。

### 出力

verdict の値、verdict marker、残件表・処置表の列は変えない。変わるのは、`RETRY` にする条件と、報告に「改善の提案」が加わることである。

| status | 条件（上から順に当てはめる） |
|--------|------|
| `ABORT` | 停止の条件に当たる（今と同じ） |
| `RETRY` | 5 つの基準のどれかを満たさない。再レビューでは、閉じていない処置表の行か、修正で生じた退行がある場合も含む |
| `PASS` | どちらにも当たらない。改善の提案があってもよい |

#### Readiness criteria の内容

次が基準の全文にあたる。文面は実装で整えてよいが、条件は変えない。各基準は名前で呼び、番号は付けない（番号の写しを作らないため）。

| 名前 | 満たすこと | 満たさない例（`RETRY`） |
|------|------------|--------------------------|
| **Target decided** | 何のために、何を、どの範囲で変えるかが本文から読み取れ、作るものが 1 つに決まる | 目的・対象・範囲が読み取れない。記載どうし、または現在の動作・正本との矛盾があり、読み方で違うものができる |
| **Completion judgeable** | 通常の完了条件を満たしたかを客観的に決められ、後の工程が、通常の完了条件と完了後の確認項目をそれぞれ漏れなく読み取れる | 成功の境界が分からない。merge の後や実環境でしか確かめられない条件が通常側にある。workflow の中で満たすべき条件が完了後の側にある。完了後の確認項目がチェック欄でなく、引き継がれない。見出しの名前のために、`kaji issue criteria` が条件を読み取れない |
| **Premises grounded** | 方針を左右する事実に根拠があり、事実と合っている | 根拠がない、または確かめると事実と違う |
| **Human decisions traceable** | 人の決定が本文に書かれ、出典をたどれる（`critical-decision-checklist.md`） | 人の決定はあるのに、本文に記載か出典がない。別の記録を探さないと、参照を補えない |
| **Type fits** | `type:` ラベルが 1 つで、その種類の手順で要求を満たせる | ない、2 つ以上ある、内容と合わない |

種類ごとの読み方は、基準に加える条件ではなく、どの基準で何を見るかの説明として同じ節に置く。

| 種類 | 見ること |
|------|----------|
| bug | Premises grounded: 壊れた動作（OB）のログか出力、期待する動作（EB）の根拠となる一次情報、再現の手順（前提・操作・観測した結果）。OB の証拠がまったくなければ `ABORT` |
| refactor | Premises grounded: 現状の問題が観測した値で示されている。Completion judgeable: 改善の目標を観測で判定できる（定性的でもよい） |
| docs | Target decided: 対象の文書か領域を特定できる |
| feature とその他 | Target decided: 誰が、どの場面で、何のために使うかを読み取れる |

- **改善の提案**: どれにも当たらない指摘。節や宣言がないだけで内容は読み取れる場合、「確認できる時期」の書式か記載漏れ、完了後の確認の値の選び方、本文にある参照から同じ決定と適用範囲を 1 つに特定できる参照の誤り、など。何が足りないかと、残したときの影響を 1 件ずつ書く。「確認できる時期」では、close のときに `その他:` の行になり、時期を機械で判定できなくなることを書く
- **停止の条件（`ABORT`）**: 後から変えにくい判断が未決。正本どうしが矛盾し、優先順位が決まっていない（この 2 つの正本は `critical-decision-checklist.md`）。不具合の OB の証拠がまったくない、または OB を回帰テストで確かめられない。Issue 自体が不適切（重複、直しようがない目的）。workflow の選び直しや、人による範囲の決定が要る。判定の材料を取得できない

#### 判定で迷う所の決まり

1. **矛盾**: 正本が 1 つに決まり、本文を合わせれば直るなら `RETRY`。正本どうしの矛盾で、人が優先順位を決めていないなら `ABORT`。
2. **通常の完了条件が読み取れるか**: `kaji issue criteria <issue_id>` の `text` を、本文を読んで分かる通常の完了条件と比べる。通常の条件が欠ける、完了後の確認が混ざる、本文が原因で読み取れない、のどれかなら `RETRY`。見出しの有無や終了コードだけでは決めない。取得の失敗（stderr が同じコマンドの再実行を案内する）は、もう一度試し、それでも失敗すれば `ABORT` とする。
3. **種類と workflow**: `type:docs` なのにコードの変更が要る場合、`pr_requires_code_review` が `true`（標準の dev）か、手で実行していて workflow が動いていなければ、ラベルを直せば続けられるので `RETRY`。`false` のときは、動いている workflow がコードの変更を扱えると確かめられれば `RETRY`、確かめられなければ `ABORT` とし、workflow とラベルの選び直しを案内する。

2 は、次の本文を変更前の `read_criteria()` と `read_checks()` にかけて確かめた（2026-12-27、`4a23d001`）。

| 本文 | 結果 | 判定 |
|------|------|------|
| `## 受け入れ基準` の下に未チェックの項目 | 読み取りのエラー（見出しの名前を直すよう案内） | `RETRY` |
| `## 受け入れ基準` の下に、チェック欄でない箇条書き | 本文の全体を返す | 条件の文を読み取れるので `RETRY` にしない |
| `## 完了条件` の下の `### マージ後の確認` に項目 | 完了後の確認が、通常の条件の `text` にも入る | `RETRY` |
| `### ワークフロー完了後の確認項目` が、チェック欄でない箇条書き | 引き継ぐ項目が 0 件 | `RETRY` |
| 「確認できる時期」がない、または標準でない | 項目は引き継がれる | 改善の提案 |

### 使用例

`PASS` の報告（標準でない「確認できる時期」がある場合）:

```markdown
## 着手前レビュー

着手できます。

### 改善の提案

- 「確認できる時期」が標準の書き方でない。close のときに `その他:` の行になり、時期を機械で判定できない
```

`RETRY` の報告は、指摘（`Finding N`、満たさない基準の名前と理由）、再レビューなら処置表の判定、残件表の順に書く。改善の提案は残件表の外の節に書く。
`kaji-issue-fix-ready` が入力にするのは残件表だけなので、改善の提案は修正の対象にならない。`PASS` では修正の工程も起動しない。

### エラー

- `kaji issue read-verdicts` が 0 以外で終わったときは `ABORT` とし、終了コードと stderr を証拠に書く（今と同じ）
- Issue の本文・コメントを取得できないときも `ABORT` とする

## 変更スコープ

| ファイル | 変更 |
|----------|------|
| `.claude/skills/kaji-issue-review-ready/SKILL.md` | 基準の節を作り、手順と報告を整理する |
| `.claude/skills/kaji-issue-fix-ready/SKILL.md` | 観点を指す記述だけ（「方針」3） |
| `.claude/skills/kaji-issue-create/SKILL.md`、`templates/issue-{feat,bug,refactor,docs}.md` | 観点と基準を指す記述だけ（「方針」4） |
| `.claude/skills/_shared/output-language.md` | 見出しの対応表の 2 行（「方針」5） |
| `docs/dev/workflow_completion_criteria`、`docs/dev/development_workflow`（英語版と日本語版） | 観点の番号と種類別の条件を、基準への参照に直す |
| `CHANGELOG.md` | 配布する skill の動作の変更を 1 項目書く |
| `tests/test_skill_ready_contract.py`（新規） | 契約テスト |

`kaji_harness/`、workflow YAML、`_shared/critical-decision-checklist.md`、`_shared/rebuttal.md` は変えない。

## 制約・前提条件

- `#800` は `e4ff66e5` で反映済みで、`kaji issue criteria` を使える。
- 重要判断、反論、完了条件の分け方は今の正本を参照し、写さない。
- 着手前レビューは dev・docs・dev-small で共用する。どの workflow で動いているかは skill に直接渡されず、分かるのは `pr_requires_code_review` だけである。
- skill は英語で書く。`kaji-issue-fix-ready` と `kaji-issue-create` の、基準と関係のない整理はしない。

## 方針

### 1. `kaji-issue-review-ready` の構成

```text
役割（1〜2 文。着手の前に全 workflow で使う。worktree は不要）
Input（context variable。手で実行したときは引数）
Readiness criteria
  5 つの基準 / By type / Improvement suggestions / Stop conditions
Steps
  1    本文・ラベル・人のコメントを取得する
  1.5  再レビューかどうかを決める（read-verdicts）
  2    見つけたことをすべて挙げ、基準で分ける
  3    status を決める
  4    コメントを投稿する（PASS / RETRY / ABORT の雛形）
Verdict output
```

- Step 2 では、本文を、人のコメント、本文が正本とするもの、本文が述べる現在の動作と照らす。全部挙げてから分ける順序は、`review-proportionality.md` § 2 と同じである。
- 設計で決めることは挙げない。
- 再レビューでは本文の全体を見直し、処置表の行ごとの判定（`rebuttal.md` § 4）と、修正で生じた退行を判定に含める。修正で生じた矛盾は今と同じく `Regression N` とする。不足は、5 つの基準のどれかに当たるときだけ `Regression N` とし、それ以外は改善の提案とする（`rebuttal.md` § 5 の「`Must Fix` に相当する欠陥」を、このレビューの基準に当てはめた）。
- 雛形の `--verdict-step` / `--verdict-status` は残し、「決めた status の雛形を、フラグを変えずに使う」とだけ書く。

### 2. 今の観点の行き先

| 今の観点・記述 | 変更後 |
|----------------|--------|
| 1 構造がそろう | 節がないだけなら改善の提案。内容が読み取れなければ Target decided か Completion judgeable |
| 2 概要、3 目的、6 矛盾、7 範囲 | Target decided（矛盾で完了を判定できないときは Completion judgeable） |
| 4 完了条件、14 workflow の中で判定できる | Completion judgeable。共通の手順や検査が書かれていないことを指摘しない決まりは、`workflow_completion_criteria.md` を参照する |
| 5 一次情報 | Premises grounded。方針を左右しない記述の根拠の不足は、改善の提案 |
| 15 重要判断 | Human decisions traceable と停止の条件 |
| 8 ユースケース | Target decided の種類ごとの読み方。書式は問わない |
| 9 範囲の宣言、13 コードを混ぜない宣言 | 宣言の有無は見ない。実際に別の変更が混ざり、範囲が決まらなければ Target decided、種類と合わなければ Type fits |
| 10 OB・EB・再現手順 | Premises grounded の bug の読み方と、停止の条件 |
| 11 改善指標、12 対象文書 | refactor と docs の読み方 |
| `type:` ラベルの数の判定（2 か所） | Type fits の 1 か所。正準でない種類（`type:chore` など）は「feature とその他」で読む |
| status の条件（2 か所） | Step 3 の 1 か所 |
| 受け入れられる根拠の例、範囲を判断する材料の例 | 外す。「根拠があるか」「対象を特定できるか」は基準に書いてあり、例を並べなくても判断できる |
| 使う場面の表、入力の変数の表、marker の仕組みの説明、完了報告（Step 5） | 外す。使う場面と入力の決め方は 1〜2 文で残す。marker の契約は `docs/dev/shared_skill_rules.md` にある。完了報告は Issue コメントと同じ内容で、次の手順は雛形と verdict の `suggestion` に書く |

実環境のログを、実装前の再現テストの失敗の代わりに認める条件は、`docs/dev/workflow_completion_criteria.md` の「Items to check additionally per type」にある escape clause が正本になっている。
`implement-by-type/bug.md` と同じくそこを参照し、着手前レビューに固有の分け方だけを残す。すなわち、条件を満たす実ログがあれば合成の再現テストの失敗ログは求めず、実ログがあっても OB を回帰テストで確かめられなければ `ABORT` とする。条件は変えない。

### 3. `kaji-issue-fix-ready`

- Step 2 に、本文が満たすべきことの正本として Readiness criteria への参照を加える。反論の条件（`rebuttal.md` § 2）は増やさない。
- 「観点 14 の直し方」は、正本の節を参照し、「項目を正しい側に移す。文言とチェックの状態は変えず、両方に置かない」だけを残す。番号付きの 5 手順は正本の写しなので外す。見出しから番号をなくす。
- 処置表の雛形の `[Aspect name]` を、基準の名前に変える。

### 4. `kaji-issue-create` とテンプレート

- 説明文、目標の段落、`ABORT` の条件にある「review-ready の観点」を、Readiness criteria への参照に直す。
- Step 2 の表は、集める情報の一覧として残す（見直しは対象外）。番号の列をなくし、表と見出しから「観点」の語をなくす。
- テンプレートの「(common aspect 4)」などの番号と、「観点 9 を満たすために必要なので消さない」「観点 8 を満たすために必須」「review-ready を通るには次が必須」という説明を外す。書く内容の勧めは残す。
- `issue-bug.md` の「再現できない不具合」の項は、実ログの条件の写しをやめ、Readiness criteria を参照する。

### 5. 見出しの対応表

- `issue-feat.md` の見出し「Scope boundary (feat only, required)」は、必須でなくなるので「Scope boundary」（`スコープ境界`）に変え、対応表の行も同時に直す。以前の見出しは、`output-language.md` § 3 の「同じ意味の見出し」として今後も読める。
- Comments の表に「Improvement suggestions」（`改善の提案`）を加える。

### 6. 進め方

1. 残す働きのテスト（下の「維持」）を書き、変更前に通ることを確かめる
2. 整理のテストを書き、変更前に失敗することを確かめる
3. `kaji-issue-review-ready`、参照する skill とテンプレート、docs の順に直す
4. 「変更固有の検証」を行い、結果を実装の報告に書く

## 実例の判定

| Issue | 指摘 | 当てはまる記述 | 結果 |
|-------|------|----------------|------|
| #640、#645、#546、#672、#709 | 「確認できる時期」の書式・記載漏れ | 改善の提案の例 | `PASS` |
| #734 | 「目的」の節と、混在させない宣言がない | 改善の提案の例。概要と根拠から、対象のテストと、サイズ別の実行から漏れる問題を読み取れる | `PASS` |
| #745 | 完了後の確認で比べる値の単位が不明 | 改善の提案の例。通常の完了の判定に影響しない | `PASS` |
| #770 | #579 の項の番号の誤り | 改善の提案の例。本文が挙げる #579 と `failure-recovery.ja.md` から、同じ決定と適用範囲を 1 つに特定できる | `PASS` |
| #650 | 実行する対象と成功の境界が不明 | Completion judgeable | `RETRY` |
| #720 | 例外の記載が現在の動作と違う。差し戻しを除く集計の範囲が不明 | Target decided、Completion judgeable | `RETRY` |
| #721 | 手元の証跡の件数に依存する条件。現在の手順との矛盾 | Completion judgeable、Target decided | `RETRY` |
| #638 | 不具合の OB の実行証拠がまったくない | 停止の条件 | `ABORT` |
| #639 | 続きの workflow の選び方が未決で、後から変えにくい | 停止の条件。決定の出典をたどれない指摘もあるが、`ABORT` を先に当てはめる | `ABORT` |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 着手前レビューと修正の skill を見直すこと | 起票と方針確認の後、#800 の反映後に起動する | 人の決定: 保守者の指示（2026-12-27。Issue「重要判断」1） | なし |
| 差し戻す基準を 5 つにすること | Issue「差し戻す基準」のとおり | AI の仮定（同 3。#739 の決定の具体化）。確認: `review-design`、完了後の実案件 5 件 | 名前を付け、種類ごとの読み方を加えた |
| `review-proportionality.md` § 2 を使わないこと | 使わない | AI の仮定（同 4）。確認: `review-design` | 全部挙げてから分ける順序だけをそろえる |
| 基準の変更と整理を 1 つにまとめ、修正の skill の独立した整理を分けること | Issue「スコープ境界」のとおり | AI の仮定（同 2 と 5）。確認: `review-code` | 「変更スコープ」の表 |
| 基準の置き場所 | `kaji-issue-review-ready` の節 | AI の仮定。Issue は「場所は設計で決める」としている。根拠: 上の「基準の置き場所」。確認: `review-design` | 名前で参照し、番号を付けない |
| `kaji issue criteria` を手順に加えること | 読み取れるかを実物で確かめる | AI の仮定。根拠: 上の 5 例のとおり、見出しだけでは結果を予想できない。確認: `review-design` | `text` を比べる。終了コードだけでは決めない |
| 種類と workflow が合わないときの分け方 | 「判定で迷う所の決まり」3 | AI の仮定。Issue の基準 5「同じ workflow で続けられる場合に限る」の具体化。根拠: dev の `design` と dev-small は `type:docs` を受け付けず、docs はコードを変えない。確認: `review-design` | 確かめられないときは止める |
| 再レビューで生じた形式の不足 | 判定に含めない | AI の仮定。根拠: `rebuttal.md` § 5。矛盾は今の規則のまま含める。確認: `review-design` | 「方針」1 |
| 見出し「Scope boundary」の改名 | 必須の語を外す | AI の仮定。根拠: 完了条件の「テンプレートの説明は、変更後の基準と合っている」。確認: `review-code` | 対応表も同時に直す |

未決の、後から変えにくい判断はない。公開 CLI、verdict、永続データは変わらず、変更は記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更に準じる（agent に渡す指示と、差し戻しの条件が変わる）。`kaji_harness/` の処理は変えない。

### 既存のテスト

次は守るべき働きを確かめているので残す。変更する文だけを固定しているテストは、検索した範囲では見つからなかった。実装で失敗したものがあれば、働きを確かめる照合に置き換える。

- `test_skill_rebuttal.py`: 結果の区分、残件表の列、退行を判定に含めること
- `test_skill_verdict_marker_producers.py`: 3 つの雛形の marker と status
- `test_skill_read_verdicts_contract.py`: `read-verdicts` を使う skill
- `test_check_timing_format.py`: 起票の skill とテンプレートが、時期の書式の正本を参照すること
- `test_skill_language.py`: テンプレートの見出しが対応表にあること（見出しの改名の片方だけを直すと失敗する）

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、規約の分類で Medium に当たる。

### Medium テスト

`tests/test_skill_ready_contract.py` に置く。文章の完全一致ではなく、節の中の要点の語と、参照先の実在で確かめる。

| 種類 | 確かめること |
|------|--------------|
| 維持 | AI の出力か人の決定か分からないコメントを、人の決定の根拠にしない |
| 維持 | 再レビューで、本文の全体と処置表の行の両方を見る。`read-verdicts` の失敗は `ABORT` |
| 維持 | OB の証拠がまったくない不具合と、未決の後から変えにくい判断は `ABORT` |
| 整理 | 5 つの基準の名前が、基準の節に 1 回ずつある。`RETRY` の条件がその節を指し、「指摘があれば `RETRY`」という条件がない |
| 整理 | `PASS` と `RETRY` の雛形に改善の提案の節があり、`RETRY` では残件表の外にある |
| 整理 | 「確認できる時期」の不足が、改善の提案の側にある |
| 整理 | 実ログの条件は、escape clause の節を参照する |
| 整理 | `kaji-issue-fix-ready`、`kaji-issue-create`、4 つのテンプレート、`docs/dev/` の 2 組が、基準の節の実在する anchor を指し、観点の番号（`aspect 14`、`観点 14` など）を含まない |

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。
agent の判定そのものを見る恒久テストも足さない。結果が実行ごとに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件 5 件で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（リンクと anchor）
- 「実例の判定」の 13 件を、実装後の文面に当てはめ、決め手になった記述を引用した表を実装の報告に書く
- 「判定で迷う所の決まり」の 2 の 5 例と、3 の場合分け（dev・docs・dev-small・手動）を、実装後の文面で判定する
- 完了条件の「次の働きが残っている」の 5 項目と、「今の観点の行き先」の各行について、変更後の場所を行で示す
- `git grep -nE '[Aa]spects? [0-9]+|観点 ?[0-9]+'` を、対象の skill・テンプレート・docs に対して実行し、`review-ready` の観点を指すものが 0 件であることを確かめる
- 手で実行したときの入力の決め方と、verdict の出力の決まりが残っていることを確かめる
- 英語版と日本語版の docs が同じ内容であることを確かめる

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `docs/dev/workflow_completion_criteria`（英・日） | あり | 工程ごとの表の `kaji-issue-review-ready` の行が「Common aspects 1-7, 14, 15」を指す |
| `docs/dev/development_workflow`（英・日） | あり | 種類ごとの違いの表が、ユーザーストーリーや範囲の宣言の確認を挙げている |
| `CHANGELOG.md` | あり | 配布する skill の動作の変更 |
| `docs/dev/shared_skill_rules`、`workflow_guide`、`workflow_overview`、`docs_maintenance_workflow`、`docs/concepts/ai-driven-strategy`、`INSTALL.md` | なし | 役割、再レビューの判定、ラベルがないと差し戻すことの説明は、変更後も正しい |
| `docs/adr/`、`docs/ARCHITECTURE.md` | なし | 技術選定と構成は変わらない |
| `docs/reference/`、`docs/cli-guides/` | なし | 規約と CLI は変わらない |
| `AGENTS.md` | なし | skill の名前と役割は変わらない |

恒久の文書は新しく作らない。基準の正本は skill の中に置く。

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #802 本文と方針の最終確認 | https://github.com/apokamo/kaji/issues/802 | 差し戻す基準、完了条件、対象スコープの正本。確認のコメントの申し送り: 「見出しの有無や終了コードだけで、本文の不備と決めない」「反論の条件は増やさなくてよい」 |
| 今の着手前レビュー | `.claude/skills/kaji-issue-review-ready/SKILL.md` | 「RETRY \| There are findings」。観点の表、Step 2a・2b、2 つの status の表 |
| 修正と起票の skill | `.claude/skills/kaji-issue-fix-ready/SKILL.md`、`.claude/skills/kaji-issue-create/` | 「Fixing judgeability within the workflow (aspect 14)」「needed to meet aspect 9」 |
| 重要判断の正本 | `.claude/skills/_shared/critical-decision-checklist.md` § Choosing the verdict | 決定があり記載だけがない場合は `RETRY`、決定がない場合と正本どうしの矛盾は `ABORT` |
| 反論と再レビューの正本 | `.claude/skills/_shared/rebuttal.md` § 1.2、§ 2、§ 5 | 修正側は残件表だけを読む。「Other reviews follow their own skill」。退行は「a defect equivalent to `Must Fix`」 |
| 差し戻す指摘を絞った前例 | `.claude/skills/_shared/review-proportionality.md` § 2、https://github.com/apokamo/kaji/issues/739 | 「Report everything you find, then sort it.」 |
| 完了条件の分け方 | `docs/dev/workflow_completion_criteria.md` | 「When the workflow is RETRYed and re-run from the same input, does it get the same result regardless of the environment?」。実ログの escape clause、時期の書式 |
| 完了条件の読み取り | `kaji_harness/completion_criteria.py` の `read_criteria()`、`kaji_harness/commands/issue_prepare_pr.py` の `handle_issue_criteria()` | 見出しがなければ本文の全体を条件とみなす。取得の失敗と本文の読み取りの失敗は、どちらも終了コード 3 で、stderr の案内が違う |
| 種類と workflow | `.claude/skills/kaji-issue-design/SKILL.md` Step 1.5、`.claude/skills/kaji-issue-small-change-execute/SKILL.md` | どちらも `type:docs` を `ABORT` にする |
| context variable | `docs/dev/skill-authoring.md` § Context variables injected by the harness | `pr_requires_code_review` は、動いている workflow に `kaji-issue-review-code` の工程があれば `true`。workflow の名前は渡されない |
| 実例の着手前レビュー | #640、#645、#546、#672、#709、#734、#745、#770、#650、#720、#721、#638、#639 の `step=review-ready` のコメント（URL は Issue 本文の表。#638 と #639 は各 Issue のコメント） | 「実例の判定」の指摘の列 |
| skill の書き方 | `docs/dev/skill-authoring.md` § Progressive disclosure and lazy loading | 常には使わない手順だけを分ける。「Do not copy rule text under a skill」 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの分類と、恒久テストを足す条件 |

# [設計] 設計・コードのレビューで必須の結果と手段を分け、過剰な修正を防ぐ

Issue: #696

## 概要

設計・コードの review / fix / verify の 6 skill が参照する共有規則 `.claude/skills/_shared/review-proportionality.md` を新設し、
review は残件に「守るべき結果と理由」を書き、fix は同意した指摘への対応範囲を確かめ、verify は別解と追加した責務を独立に照合できるようにする。
既存の判定値・残件表の列・反論手順（`_shared/rebuttal.md`）は変えない。

## 背景と目的

#673 では、妥当な指摘に同意した修正が自動書き戻しと判別処理を次々に追加し、手順へ戻せば小さく済んだ責務を増やした
（`docs/rfc/review-proportionality.md` § F）。現行の残件表は「何をもって欠落としたか、要求した手段が必須か」を伝えず、
fix は例示された手段をそのまま実装しやすい。反論条件 4 は存在するが、別解で解消する場合（同意）と要求自体を退ける場合（反論）の区別、
増えた責務の検証観点が具体化されていない。

ユースケース（Issue「到達したい状態」より）:

- 保守者として、必要な保護を維持しながら小さい修正で解決できるよう、レビューで守るべき条件を把握し、
  提示例と異なる解決策や根拠のある反論を正しく評価したい。

具体的な利用場面:

1. review-design / review-code が Must Fix を残件にするとき、Summary に「どの経路でも利用者の編集を保全し、リポジトリ外に書き込まない」のような結果と理由を書き、
   「親リンク経由のコピー」は違反の証拠の一例として扱う。
2. fix-design / fix-code が同意した行で、自動復旧を足す代わりに削除・再利用・局所修正で足りるかを先に検討し、責務を増やすなら理由欄に一言残す。
3. verify-design / verify-code が、例示と異なる修正でも結果を満たせば `Fixed`、同じ原因の別経路が残れば `Unresolved / remains`、
   単純な案があるだけなら判定外の提案、今回の差分が Must Fix 相当の故障を生んだら `Regression N` と区別する。

### 代替案と不採用の理由

| 案 | 内容 | 判断 |
|----|------|------|
| A. `_shared/rebuttal.md` に節を追加 | 正本に B1・F・条件 4 の例を書き足す | 不採用。`rebuttal.md` は 6 skill 以外に doc / incident / PR / ready / small-change / final-check / 再入側など 18 の skill が参照しており（`git grep -l 'rebuttal\.md' -- '.claude/skills/*/SKILL.md'` の 24 件から対象 6 件を除いた数。後述の影響調査）、追記は Issue のスコープ外の利用先の振る舞いを変える。§1.2 の「minimum fix required」や §2〜§5 の意味を変えずに範囲を限定する書き方は可能だが、読み手ごとに「自分に適用されるか」を判断させることになり、完了条件「共有規則の他の利用先に影響がない」を検証しにくい |
| B. 6 skill の本文へ個別に記載 | 各 SKILL.md に同じ規則を書く | 不採用。6 箇所に同じ定義が重複し、`rebuttal.md` の「skill は定義を複製せず参照する」慣行に反する。将来 RFC の評価結果で変更するときに食い違いやすい |
| **C. 新しい共有規則を作り 6 skill だけが参照（採用）** | `_shared/review-proportionality.md` に定義と例を置き、6 skill の該当手順から参照する | 採用。参照元を 6 skill に限定でき、テストで集合を固定できる。`_shared` は配布 allowlist で丸ごと同梱されるため配布先でも参照できる。`rebuttal.md` は無変更 |

## インターフェース

skill はエージェント向け手順書であり、ここでの「インターフェース」は skill 間で受け渡す報告の内容と判定の契約である。
報告の書式（列・判定値・marker）は変えない。

### 入力

| 利用者 | 読むもの | 変化 |
|--------|----------|------|
| review-design / review-code | 既存の判定基準（High 観点、共通観点）で Must Fix と判断した指摘 | 判定基準は変えない（B2 は対象外）。判断後の書き方だけを変える |
| fix-design / fix-code | 最新の `RETRY` の残件表（`rebuttal.md` §1.2 どおり） | 入力規則は変えない |
| verify-design / verify-code | 最新の fix 報告の処置表と、その入力の残件表、処置表の修正前後 SHA | 入力規則は変えない。累積比較のときだけ、条件付きで初回レビュー対象版を参考に読む（後述） |

### 出力

| 利用者 | 出力 | 変化 |
|--------|------|------|
| review-* | 残件表 `| ID | Summary | Basis | Origin |` | 列は同じ。Summary に「必要な結果」と「理由」を書く。契約が手段を指定するときだけその手段を必須に含める。反例は証拠の一例として Summary か Basis に添え、合格条件を反例の解消に限定しない。任意の実装例は残件表ではなく本文（Findings / Should Fix）に書く |
| fix-* | 処置表 `| Finding | Disposition | Reason | Evidence |` | 列は同じ。`Agree` の Reason に、書き込み先・永続状態・依存先・再試行などの責務を追加したときだけ「省くと満たせない要件」または「残るリスク」を短く添える。不要な機構を削除したときは「削除後に要件をどこで満たすか」を添える。全件の代替案一覧や新しい欄は作らない |
| verify-* | 処置表の判定、残件表、判定外の観察 | 判定値と回帰の扱い（設計検証は `RETRY`、コード検証は判定外に記録して最終確認へ）は同じ。判定の根拠の書き方と、同じ原因の別経路・追加責務の確認を加える。`Unresolved / remains` の行の Summary は「未達の結果」として書く。結果を満たした修正への任意の簡素化提案は、既存の「Observations outside the verdict」に種別 `Suggestion on the fix` として記し、回帰・無関係な発見と区別する（欄・判定値は増やさない） |

### 使用例

review が残件を書く例（B1）:

```markdown
| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | 更新・復旧のどの経路でも利用者の編集を保全し、リポジトリ外に書き込まない（理由: 更新機能の契約）。親ディレクトリが外部へのリンクのとき復旧コピーが外部に書ける経路は違反の一例 | draft/design/issue-N-x.md § 方針（<SHA>） | `Initial` |
```

（任意の実装案「自動復旧を残すなら祖先検査と異常系テスト、省くなら保全箇所と中断条件を示す」は本文の Findings に書く）

fix が処置表を書く例（F）:

```markdown
| Finding 1: 外部への書き込み経路 | Agree | 自動復旧を削除し、Git で編集を保全して中断する手順に置換。削除後は § 復旧手順で保全を満たす | draft/design/issue-N-x.md § 復旧手順（<SHA>） |
| Finding 2: 読み取り失敗の報告 | Agree | 既存の報告処理を再利用。追加した再試行は一時的な読み取り失敗で報告を欠かないため（省くと契約 § 3 の報告要件を満たせない） | src/x.py:40（<SHA>） |
```

verify が判定する例:

```markdown
| Finding 1 | `Fixed` | 外部書き込みの経路が消え、編集の回収手段が残る。例示と異なる手段だが必要な結果を満たす。廃止した機構専用のテストは求めない |
| Finding 3 | `Unresolved / remains` | 直上の親だけを検査しており、上位の祖先リンク経由で外部へ書ける。Finding 3 の必要な結果は未達 |
```

### エラー・停止条件

- 人の判断が必要な指摘・未決の一方向ドアは、従来どおり反論にせず各 skill の `ABORT` 条件（`_shared/critical-decision-checklist.md`）に従う。新規則はこの停止規則を変えない
- 処置表や版がない場合は従来どおり `rebuttal.md` §1.4 に従う
- 累積比較の初回版を特定できない場合は比較を省き、「初回版を特定できないため累積比較は省略」と報告に記す（判定は今回の差分で行う）

## 制約と前提

- **スコープ**: 対象は `kaji-issue-{review,fix,verify}-{design,code}` の 6 skill と、そのための共有規則・契約テスト・関連文書。B2（必須判定基準の変更）、他のレビュー（doc / PR / incident / ready / small-change / final-check）への展開、CLI・設定・モデル・ステップ・周回上限・出力形式・品質ゲートの変更は行わない（Issue「スコープ境界」）
- **既存契約の維持**: `_shared/rebuttal.md` は変更しない。処置表の 2 値、反論の 4 条件、§3 の 3 要素、§4 の結果区分、§5 の回帰の扱い、§1.2 の ID・Basis・引き継ぎ規則、§1.3 の版の扱いはそのまま
- **言語**: `.claude/skills/` 配下は英語で書く（`tests/test_skill_language.py` が `_shared` を含む全ファイルの仮名を検査する）。見出しの扱いは `_shared/output-language.md` に従い、skill 内では英語名で書く
- **配布**: `kaji_harness/distribution/allowlist.toml` の `[skills] include` は `_shared` と 6 skill をすべて含むため、新ファイルは追加設定なしで同梱される。同梱ファイルが本文で触れる `docs/*.md` はすべて `[docs]` のいずれかの群に属する必要があるため、新ファイルは `docs/rfc/review-proportionality.md`（未登録）を参照しない。参照する文書は既に `bundle` 群にある `docs/dev/shared_skill_rules.md` に限る
- **配布先で意味が変わる表現を避ける**: 配布先では Issue 番号が別の Issue を指すため、新ファイルの例に `#673` などの番号や kaji 固有のパスを書かず、抽象化した例にする
- **自動 close の回避**: skill のテンプレート・例に `Fixes #N` 型の記法を書かない（`docs/dev/shared_skill_rules.md` § auto-close keyword avoidance）
- **依存**: 既存の marker 契約（`kaji_harness.providers.markers`）、`rebuttal.md` の各節に依存するが、それらは変更しない

## 方針

### 1. 新しい共有規則 `.claude/skills/_shared/review-proportionality.md`（英語）

冒頭で適用範囲を 6 skill に限定し、`rebuttal.md` を置き換えず補うことを明記する。節（英語見出し）と内容:

1. **Scope** — 対象は 6 skill のみ。`rebuttal.md` の定義（処置表・反論条件・結果区分・回帰）はそのまま有効で、本ファイルはその適用の仕方を具体化する。他のレビュー・修正・検証は本ファイルを適用しない
2. **Writing a required outcome (review side)** — B1
   - 既存の基準で Must Fix と判断した後、残件表の Summary に「必要な結果」と「理由」（違反する契約・条件、または誰にどんな不利益があるか）を書く
   - 契約（Issue の決定と完了条件、承認済み設計、正本文書）が手段を指定するときだけ、その手段を必須として Summary に含める
   - 反例・再現手順は違反の証拠の一例とし、合格条件をその一例の解消に限定しない
   - 任意の実装例は本文（Findings の説明、Should Fix）に分ける
   - Basis のパスと版、ID、Origin、引き継ぎ規則は `rebuttal.md` §1.2 のまま
   - verify が `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted` の行に書く「求める最小限の修正」は、未達の結果として書く（同じ書き方を verify 側にも適用）
   - review-design Step 1.5 の早期 return（一次資料・出典の不足による `RETRY`）の残件表にも同じ書き方を適用する。手段（一次資料・出典の追記）は契約で決まっているが、fix は残件表だけを読むため、Summary に「どの判断・設計上の主張の根拠を検証できないか」（必要な結果: その根拠をレビュアーが検証できること）と理由（どの判断が出典なしで決められているか）を書く。不足項目の一般的な列挙だけにしない
3. **Scope of an agreed fix (fix side)** — F
   - `Agree` した行ごとに、着手前に削除・既存処理の再利用・局所修正で足りるかを検討する
   - 書き込み先、永続状態、依存先、再試行など責務を追加するときは、既存の Reason 欄に「省くと満たせない要件」または「残るリスク」を短く示す。不要な機構を削除するときは、削除後に要件をどこで満たすかを示す
   - 契約・安全性・必要なテストを保てる案から選ぶ。全件の代替案一覧や新たな報告欄は求めない
   - 実在する問題を例示と異なる手段で解消する場合は `Agree`（`Rebuttal` ではない）
4. **Rejecting the request itself** — 要求自体を退けるときだけ `rebuttal.md` §2〜§3 の手順を使う。条件 4 の比較項目を具体化する:
   - 追加で何を防げるか（便益）
   - そのために新たに何を保守し、どの故障を増やすか（保守負担・新たな故障）
   - 採らなくても残るリスクと、それを許容できる範囲（契約上の根拠）
   - 認めない反論: 複雑さ・作業時間・「過剰だ」という感想だけを根拠にするもの、必須の保護や必要なテストを落とすもの
   - 人の判断が必要なら反論にせず停止する（既存規則）
5. **Verifying the fix (verify side)**
   - 比較の基準は従来どおり処置表の修正前後 SHA（`git diff <pre>..<post>`）
   - `Agree` 行: 必要な結果を満たすかで判定する。例示と異なる手段でも満たせば `Fixed`
   - 対象の指摘と差分の範囲で、同じ原因の別経路が残っていないかを確かめる。残れば元の指摘の結果が未達なので `Unresolved / remains`（新たな `Regression` ではない）
   - 差分が追加した責務に処置表の根拠があるかを確かめる。根拠がない・より単純な案があるだけなら判定は変えず（結果を満たせば `Fixed`）、有用な場合だけ判定外の観察に記す
   - 判定外の観察は既存の「Observations outside the verdict」欄に書き、種別を 3 つに分ける: `Regression caused by the fix`（`Regression N`、Must Fix 相当）、`Suggestion on the fix`（今回の修正に関係するが結果を満たしており、差し戻し理由にならない任意の提案）、`Unrelated discovery`（前回の指摘とも修正とも無関係）。`Suggestion on the fix` は回帰として扱わず、`kaji-i-dev-final-check` に回帰として引き継がない。欄の構成と判定値は変えない（verify-code は既存の Kind 列の値、verify-design は既存の Discovery 列の先頭に種別を書く）
   - 今回の差分が Must Fix 相当の契約違反や故障経路を新たに生んだら `Regression N`（`rebuttal.md` §5 どおり: 設計検証は判定に含め `RETRY`、コード検証は判定外に記録し `kaji-i-dev-final-check` へ渡す）
   - 行数・周回数・説明の短さだけで差し戻さない
   - `Rebuttal` 行の条件 4 は、上記 3 項目の比較が成り立つか、証拠・代替案・残存リスクを独立に照合する（`rebuttal.md` §4 の 3 観点の具体化）
   - **累積比較（条件付き）**: 入力の残件表の `Regression N` 行の Basis から、その回帰を直す修正が同じ箇所に次の回帰を生んだと追える場合だけ、初回レビュー対象版（その系列の起点となった `Finding N` の初回レビューの Basis の版）を特定できれば参考に現在の該当箇所と見比べ、何を守るために処理が増えたかを確認する。特定できなければ省略して報告に記す。判定の基準は今回の差分のまま。閉じた残件は再開しない。
     コード検証では回帰が残件表に入らないため、この条件に当たる場面は限られるが、規則は共通とする
6. **Examples** — 短い例の表（入力 → 処置 → 期待判定）。完了条件の 4 区別を網羅する:

   | 例 | 処置 | 期待判定 |
   |----|------|----------|
   | 別解の受理: 失敗時の自動コピーが外部に書ける。修正は自動コピーを廃止し、編集を版管理で保全して中断する手順に置換 | `Agree` | `Fixed`（外部書き込みの経路がなく、編集の回収手段が残る。廃止した機構専用のテストは求めない） |
   | 反論の受理: 入力が無効なら最初のエラーの位置と理由を表示して停止する仕様の CLI に、全エラーの一括報告を必須とする指摘。対象は対話的に与える小さな入力 | `Rebuttal` 条件 4。**証拠**: 最初の構文エラーで停止する仕様の該当箇所と、閉じ引用符がないと次のレコード境界を判別できない入力例。**代替**: 表示された先頭の位置と理由を直して再実行する既存手順。**残存リスク**: 独立した誤りの数だけ再実行が必要になること | `Rebuttal accepted / finding withdrawn`。**便益**は再実行回数の削減だけ。**保守負担・新たな故障**は、境界の推測が誤ったときの誤った後続診断と、そこから復帰する処理の追加。**許容根拠**は、入力が小さく、再実行が副作用なしで結果を変えないこと。一括診断が契約に含まれる、または再実行に副作用がある場合はこの判断を使えない |
   | 反論の却下: 確認後に内容が変わったファイルも上書きする。契約は再確認して変更を保護すること | `Rebuttal` 条件 4。**証拠**: 再読込で I/O が一回増えること。**代替**: 実行中の編集を避けるよう警告する。**残存リスク**: 確認後に別のプロセスが保存した編集を失うこと | `Rebuttal rejected / remains`。残るリスクは契約が保護を求める損失そのもので許容できず、警告では保護要件を満たせない。I/O 一回の削減は損失を正当化しない。残件は「再確認で変更を検出したら書き込まない」 |
   | 同じ原因の未解消: 直上の親だけを検査し、上位の祖先リンクから外部へ書ける | `Agree` | `Unresolved / remains`（元の結果が未達。新たな回帰ではない） |
   | 簡素化提案: 一種類の失敗理由を表示する要件に、将来用の選択設定と形式ごとの登録処理を追加。契約違反・誤動作なし | `Agree` | `Fixed`。二重管理の保守負担は判定外の観察に種別 `Suggestion on the fix` で記す（回帰・無関係な発見とせず、差し戻し理由にしない） |
   | 回帰: 読み取り失敗の報告に未要求のローカル永続保存を追加し、保存禁止の入力まで記録する | `Agree` | 元の指摘は `Fixed` の可否を別に判定し、保存禁止違反は `Regression N`（設計検証は `RETRY`、コード検証は判定外に記録して最終確認へ） |

### 2. 6 skill の変更（各 1〜数行の参照と、テンプレートの文言）

| skill | 変更箇所 | 内容 |
|-------|----------|------|
| `kaji-issue-review-design` | Common rules、Step 3 の結果テンプレート（`## Findings (Must Fix)` と `## Remaining items`）、Step 1.5 の早期 return の残件表 | Common rules に新ファイルへの参照を追加。残件表のコメントと Summary の placeholder を「必要な結果と理由（契約が指定する手段のみ必須）」に変え、任意の実装例は Findings 本文か Should Fix に書くと明記。早期 return の残件表の Summary placeholder も「根拠を検証できない判断・主張と、その理由」を書く形に変える（手段の指定はそのまま） |
| `kaji-issue-review-code` | Common rules、Step 3 の結果テンプレート | 同上 |
| `kaji-issue-fix-design` | Common rules、Step 2「Build the Disposition table」 | `Agree` 行の対応範囲の検討（§3）と、要求自体を退けるときの条件 4 の比較（§4）を参照する箇条書きを追加 |
| `kaji-issue-fix-code` | Common rules、Step 2「Decide how to respond」、Step 3 の「Fix the code」 | 同上。Step 3 で「`Agree` 行は必要な結果を満たす最小の変更を選ぶ」を明記 |
| `kaji-issue-verify-design` | Common rules、Step 2.1、Step 2.2、Step 2.3、Step 3 テンプレートの残件表 placeholder と「Observations outside the verdict」 | §5 の確認（別解・同じ原因の別経路・追加責務・累積比較）を参照。回帰の扱い（判定に含める）は変えない。残件表 Summary を「未達の結果」に。判定外欄の注記を「無関係な発見のみ」から 3 種別（回帰は判定に含めるため表には書かず、`Suggestion on the fix` と `Unrelated discovery`）に改め、Discovery 列の先頭に種別を書く例を加える。列は変えない |
| `kaji-issue-verify-code` | Common rules、Step 2.1、Step 2.2、Step 2.3、Step 3 テンプレートの残件表 placeholder と「Observations outside the verdict」 | 同上。回帰の扱い（記録のみ・最終確認へ）は変えない。既存の Kind 列に `Suggestion on the fix` の行の例を加え、注記で「最終確認が判断するのは `Regression caused by the fix` の行」と明記する。列は変えない |

### 3. 関連文書

- `docs/dev/shared_skill_rules.md` / `.ja.md` の「Shared reference documents」表に新ファイルの行を追加し、fix/verify の段落に「設計・コードの 6 skill は加えて `review-proportionality.md` を参照する」旨を 1 文追加
- `CHANGELOG.md` の `[Unreleased]` に `### Changed` で 1 項目
- `docs/rfc/review-proportionality.md` の「採用する場合の範囲」に、B1・F の先行試行の配置（新しい共有規則、`rebuttal.md` は不変）を 1 文追記

## 重要判断の出典

| 判断 | 方針 | 出典または仮定 | 設計で具体化したこと |
|------|------|----------------|----------------------|
| 対象範囲 | B1・F・条件 4 の例に絞り、B2 と他レビューへの展開は行わない | Issue #696「スコープ境界」「重要判断」（2026-12-15 の保守者との合意） | 6 skill と共有規則・契約テスト・関連文書に限定。参照元集合をテストで固定 |
| 既存の判定と反論手順の維持 | 判定値・列・反論条件・回帰の扱いを変えない | Issue #696「重要判断 — 判断」、`_shared/rebuttal.md` §§1–5 | `rebuttal.md` を無変更とし、新規則は適用の仕方の具体化に限る |
| 共有規則の配置 | 新ファイル `_shared/review-proportionality.md` を作り 6 skill だけが参照 | Issue #696「未決事項 — 配置や例の選択は他の利用先への影響を確認して設計で決める」（設計への委任）。影響調査: `grep -rl rebuttal.md .claude/skills` で 6 skill 以外に `kaji-i-doc-*`、`kaji-incident-*`、`kaji-pr-*`、`kaji-review`、`kaji-issue-fix-ready`、`kaji-issue-review-ready`、`kaji-issue-small-change-*`、`kaji-i-dev-final-check`、`kaji-i-doc-final-check`、`kaji-issue-design`、`kaji-issue-implement`、`kaji-i-doc-update` などが参照 | 代替案 A/B/C の比較（「背景と目的」）。可逆な判断（ファイルを移すだけで戻せる）のため分類 2 相当だが、Issue が設計に委任しているため分類 1 として記録 |
| 例の選択 | RFC の #673 事例と仮想例を抽象化して使う | Issue #696 完了条件 6、`docs/rfc/review-proportionality.md` の事例表と動作確認例 | 配布先で番号が別の Issue を指すため、Issue 番号を書かず抽象化。4 区別（別解受理・反論の受理/却下・同じ原因の未解消・簡素化提案と回帰）を網羅 |
| 累積比較の発動条件 | 回帰修正が同じ箇所で次の回帰を生んだと Basis から追える場合のみ、初回版を特定できれば参考 | Issue #696 完了条件 4、RFC § F「既存の修正・検証に組み込む問い」2 | 初回版の特定手順（Regression 行の Basis → 処置行 → 起点の Finding の初回 Basis 版）と、特定できない場合の省略と記録を定義 |
| 追加責務の根拠がない場合の扱い | 判定を変えず判定外の観察に記す。Must Fix 相当の故障を生んだ場合だけ回帰 | Issue #696 完了条件 5、`rebuttal.md` §5「Should Fix 相当は報告に残し差し戻し理由にしない」 | AI の仮定ではなく既存契約の適用。review-design / verify で確認可能 |
| 配布先での参照 | 追加設定なしで同梱 | `kaji_harness/distribution/allowlist.toml` `[skills] include` が `_shared` と 6 skill を含む | 新ファイルが未登録の `docs/*.md` を参照しない制約を追加。`make verify-packaging` で確認 |

一方向ドアの未決事項: なし（Issue に「不可逆な判断なし」と明記。新ファイルの配置・文言は後続の review / verify / PR レビューで安価に修正できる）。

## テスト戦略

### 変更の種類

- skill 手順書（エージェント向け Markdown）の変更。kaji のランタイムコード（`kaji_harness/`）は変えない
- ただし skill 間の契約（参照・テンプレート・判定の書き方）を変えるため、既存の `tests/test_skill_rebuttal.py` と同じ方式の **恒久的な契約テストを追加する**（文言のキー文字列検査）。テストの規約: `docs/dev/testing-convention.md`

### ランタイムコード変更として扱う観点

#### Small テスト

- 追加しない。契約テストは `.claude/skills/` のファイルを読むため Medium に分類される（`docs/dev/testing-convention.md` § Classification criteria「files → Medium」、既存の `tests/test_skill_rebuttal.py` の docstring「ファイル I/O のため medium」に揃える）。純粋ロジックの追加はない

#### Medium テスト（新規 `tests/test_skill_review_proportionality.py`、すべて `@pytest.mark.medium`）

検証する観点:

- **共有規則の構造**: 新ファイルに 6 つの節（Scope / Writing a required outcome / Scope of an agreed fix / Rejecting the request itself / Verifying the fix / Examples）があり、適用範囲を 6 skill に限定する記述がある
- **B1**: 「required outcome」「reason」、契約が指定する手段だけを必須にする記述、反例を一例とする記述、任意の実装例を本文に分ける記述、Basis・ID・引き継ぎ規則を `rebuttal.md` §1.2 のまま保つ記述がある
- **F**: 削除・再利用・局所修正の検討、責務追加時に既存の Reason 欄へ書くこと、全件の代替案一覧と新しい欄を求めないことの記述がある
- **条件 4**: 便益・保守負担と新たな故障・残存リスクの許容範囲の 3 項目、複雑さや時間だけの反論と必須の保護・テストを落とす反論を認めない記述、人の判断が必要な場合に停止する記述がある
- **verify**: 修正前後 SHA を基準にすること、同じ原因の別経路は `Unresolved / remains`、単純な案があるだけなら `Fixed` と判定外、今回の差分の Must Fix 相当は `Regression`、累積比較の発動条件と省略、閉じた残件を再開しないことの記述がある
- **条件 4 の例の具体性**: 受理例・却下例の行がそれぞれ Evidence・Alternative・Remaining risk の具体的な内容を持ち、受理例は便益・保守負担と新たな故障・許容根拠（小さな入力、副作用のない再実行）と、その判断を使えない条件を、却下例はリスクを許容できない理由を持つ
- **例の網羅**: Examples 表に `Fixed`（別解）、`Rebuttal accepted / finding withdrawn`、`Rebuttal rejected / remains`、`Unresolved / remains`（同じ原因）、判定外の提案、`Regression` の 6 行の期待判定がある
- **参照元の限定（他の利用先に影響がないこと）**: `.claude/skills/*/SKILL.md` と `_shared/*.md` のうち新ファイルを参照するものの集合が、6 skill とちょうど一致する
- **6 skill の配線**: review 2 skill の残件表テンプレートが required outcome を求め、任意の実装例を本文に分ける記述を持つ。fix 2 skill の Step 2 が新ファイルを参照し、処置表の見出しが `| Finding | Disposition | Reason | Evidence |` のまま（新しい列がない）。verify 2 skill の Step 2 が新ファイルを参照する。review-design Step 1.5 の早期 return の残件表 placeholder が、根拠を検証できない判断・主張と理由を求める。verify 2 skill の「Observations outside the verdict」が `Suggestion on the fix` を `Regression caused by the fix` と `Unrelated discovery` から区別し、verify-code の表の列が `| ID / discovery | Kind | Basis | Recommended action |`、verify-design の表の列が `| Discovery | Severity | Recommended action |` のまま
- **既存契約の維持**: 既存の `tests/test_skill_rebuttal.py`（6 節・用語・回帰表・verify の回帰規則）と `tests/test_skill_rebuttal_markers.py` が無変更で通る。`rebuttal.md` を差分に含めない
- **配布先に不適切な表現がない**: 新ファイルが `#<数字>` の Issue 番号と未登録の `docs/rfc/` パスを含まない
- 既存の `tests/test_skill_language.py`（仮名の不在）、`tests/test_skill_migration.py`（旧語の不在）が新ファイルを含めて通る

#### Large テスト

- 追加しない。外部 API・実エージェントでの E2E は、本変更の契約（文言と参照）を決定的に確かめる手段にならない。実運用での効果は Issue の「ワークフロー完了後の確認項目」（複数環境の比較）で扱い、ワークフロー内の完了条件に含めない
- テスト規約の省略理由「既存のゲートで欠陥パターンを捕捉できる」「Large の対象となる外部接続がない」に該当する

### 変更固有の検証（implement で実施）

- `source .venv/bin/activate && make check`（lint・型・workflow 検証・全テスト）
- `make verify-docs`（新ファイルと更新文書のリンク検査。`.claude/skills/` も対象）
- `make verify-packaging`（隔離環境で wheel を作り、同梱物に `_shared/review-proportionality.md` が入り、同梱ファイルが参照する `docs/*.md` が allowlist の群に属すること）

### 長時間の受け入れの配置

- なし。根拠: 受け入れは `pytest`（Medium の文言テストは秒単位）と `make check` / `make verify-docs` / `make verify-packaging` で、入れ子の `kaji run`、外部エージェントを含む dogfooding、修正ごとの新環境での反復はない。いずれも implement ステップのタイムアウトの 25% を大きく下回る（過去の `make check` は数分以内）。実運用での比較は「ワークフロー完了後の確認項目」に分離済み

## 影響する文書

| 文書 | 影響 | 理由 |
|------|------|------|
| `.claude/skills/_shared/review-proportionality.md` | あり（新規） | 本変更の正本 |
| 6 skill の `SKILL.md` | あり | 参照とテンプレートの文言 |
| `.claude/skills/_shared/rebuttal.md` | なし | 他の利用先への影響を避けるため無変更 |
| `docs/dev/shared_skill_rules.md` / `.ja.md` | あり | 共有規則の一覧表に行を追加、fix/verify の段落に 1 文 |
| `docs/dev/workflow_guide.md` / `.ja.md` | なし | fix/verify の判定規則を記述しておらず（プロファイル表のみ）、共有規則の索引は `shared_skill_rules.md` が担う |
| `docs/rfc/review-proportionality.md` | あり（1 文） | RFC が「別途判断」とした配置の決定を記録 |
| `CHANGELOG.md` | あり | 配布される skill の振る舞いが変わるため `[Unreleased]` に記載 |
| `kaji_harness/distribution/allowlist.toml` | なし | `_shared` と 6 skill は既に同梱対象。新ファイルは未登録の docs を参照しない |
| `docs/adr/` | なし | 新しい技術選定はない |
| `docs/ARCHITECTURE.md` | なし | 構造の変更はない |
| `docs/reference/` | なし | API・規約の変更はない |
| `docs/cli-guides/` | なし | CLI の変更はない |
| `AGENTS.md` | なし | skill 一覧と規約は変わらない |

## 参考資料（一次資料）

| 資料 | URL / パス | 根拠（引用・要約） |
|------|-----------|--------------------|
| Issue #696 | https://github.com/apokamo/kaji/issues/696 | 完了条件 B1・F・別解と条件 4・verify の SHA 範囲と累積比較・Fixed と提案の区別。「共有規則への配置や例の選択は他の利用先への影響を確認して設計で決める」 |
| RFC #683 | `docs/rfc/review-proportionality.md` | 「必須の指摘に『守るべき結果』を書き、解決方法の選択を修正側に残す」。§ F の 3 つの問い、条件 4 の比較項目、事例表と動作確認例。「共通部分を `rebuttal.md` に置くかは、既存の他の利用先に影響するため別途判断する」 |
| 反論の共有規則 | `.claude/skills/_shared/rebuttal.md` | §1.2 残件表の列と引き継ぎ、§2 反論の 4 条件、§3 の 3 要素、§4 結果区分、§5 回帰の扱い（verify-design は判定に含め、verify-code は記録のみ）、「Should Fix 相当は差し戻し理由にしない」 |
| 共有 skill 規則 | `docs/dev/shared_skill_rules.md` | fix/verify は `rebuttal.md` に揃える。共有参照文書の一覧表 |
| 重要判断のチェックリスト | `.claude/skills/_shared/critical-decision-checklist.md` | 可逆性による 3 分類、人の判断が必要な場合の停止 |
| 配布 allowlist | `kaji_harness/distribution/allowlist.toml` | `[skills] include` に `_shared` と 6 skill。`[docs]`「同梱ファイルが触れる docs/*.md はちょうど 1 つの群に属する」 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ定義（ファイル I/O は Medium）、省略理由の正当・不当の区別 |
| 既存の契約テスト | `tests/test_skill_rebuttal.py`、`tests/test_skill_rebuttal_markers.py`、`tests/test_skill_language.py` | 文言のキー文字列で契約を検査する方式、skill の英語化の検査 |
| 事例 #673 | https://github.com/apokamo/kaji/issues/673 | 自動書き戻しの追加と、手順への置換で `Fixed` になった経緯（RFC からの参照） |
| Google Engineering Practices | https://google.github.io/eng-practices/review/reviewer/standard.html | 同等な案があれば作者の選択を尊重する（RFC が引用。B1 の根拠） |

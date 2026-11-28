# [設計] レビュー指摘への反論の扱いを共有の決まりで全 skill に揃える

Issue: #591

## 概要

レビュー・確認・最終確認の指摘への反論の条件、反論に書くこと、採否の判定区分を
`.claude/skills/_shared/rebuttal.md` を正本として定め、修正側 7 skill・確認側 7 skill・最終確認 2 skill・
差し戻しを受ける 3 skill がそこを参照する形に揃える。あわせて、確認側の「修正による退行」の扱いを skill ごとに
明記し、最終確認の 2 回目以降の `BACK` 系の理由を 3 つに限る。

## 背景・目的

反論の扱いが skill ごとに別の文言で書かれ、判定語も揃っていない（Issue #591「現状の問題」）。

| 現状 | 該当箇所（`origin/main` 09eb45e） |
|------|------------------------------|
| 反論の条件・書式が個別 | `issue-fix-ready/SKILL.md` Step 2 B、`issue-fix-design/SKILL.md` Step 2 B、`issue-fix-code/SKILL.md` Step 2 B、`pr-fix/SKILL.md` Step 2 B、`incident-fix/SKILL.md` Step 2、`issue-small-change-execute/SKILL.md`（fix-change）|
| 判定語が不揃い | `issue-verify-code` / `issue-verify-design` / `pr-verify` § 2.2 は「受け入れる / 再反論する / 一部受け入れ」、`incident-verify` は「解消 / 未解消 / 反論受理」|
| docs の見送りに条件・判定が無い | `i-doc-fix` の報告雛形「議論/見送り」、`i-doc-verify` に反論判定の手順なし |
| 退行を判定に含められるか未定 | `docs/dev/shared_skill_rules.md` § レビューサイクルの責務境界「新規指摘を行わない原則」|
| 最終確認が前回の差し戻しを読まない | `i-dev-final-check` / `i-doc-final-check` に前回 BACK の読込・理由制限なし |

### ユースケース

- **修正担当 agent** として、妥当でない指摘に従って手順や文を足し続けないために、どの skill でも同じ条件と
  処置表で反論したい。
- **確認担当 agent** として、反論を無視せず同じ区分で採否を決めるために、論理・技術・トレードオフの 3 観点と
  共通の結果区分で判定したい。
- **保守者** として、最終確認の差し戻しが繰り返されて workflow が収束しない事態を避けるために、2 回目以降の
  `BACK` 系を決まった理由だけに限りたい。

### 代替案と不採用理由

| 代替案 | 不採用理由 |
|--------|-----------|
| 各 skill の本文に同じ規則を書き写す | 現状の不揃いの原因そのもの。正本 1 か所＋参照にする（#548 の `skill-tmp-resolve.md` 追加と同じ形）|
| 確認側の新規指摘を全面解禁する | レビューサイクルの収束保証（`shared_skill_rules.md`）を壊す。導入元も退行だけに限っている |
| `pr-verify` は旧語を残し対応表を置く | 同じ概念に 2 組の語が並び、スレッド集約規則の判定がぶれる。語を揃えテストを合わせる（後述 provenance）|
| 最終確認の BACK 回数を Issue 本文やファイルに保存する | 新しい状態を増やす。既存の verdict marker コメント（`kaji_harness/providers/markers.py` の契約）で数えられる |

## インターフェース

本 Issue の「IF」は skill 間の文書契約である。実行時コード・CLI・workflow YAML・verdict status は変えない。

### 入力

| 読み手 | 読むもの |
|--------|---------|
| 修正側 7 skill | 直前のレビュー / 確認の指摘（既存どおり）、`_shared/rebuttal.md` |
| 確認側 7 skill | 修正側の報告にある処置表、修正 commit の差分、`_shared/rebuttal.md`、`_shared/report-unrelated-issues.md` |
| 最終確認 2 skill | その Issue の `<!-- kaji-verdict: step=final-check status=BACK... -->` marker 付きコメント（前回の自分の差し戻し）、差し戻しを受けた phase の処置表 |
| 差し戻しを受ける 3 skill | 直近の final-check `BACK` 系コメントの指摘 |

### 出力

1. **新設 `_shared/rebuttal.md`**（変更方針 1 の 6 項目。PR #40 の `rebuttal.md` の構成を kaji 用に移す）
   1. 修正する側の処置表: 列 `指摘` / `処置`（`同意` または `反論`）/ `理由` / `証跡`。見出しに入力の残件表と修正前後の版（方針 2b）。確認側・final-check の `RETRY` / `BACK` 系の報告は残件表（方針 2a）を持つ。`同意` の証跡は変えた場所と版
      （追跡対象ファイルは path と commit SHA、Issue は本文・ラベルの変えた項目、incident は artifact の path、
      PR は返信したスレッドのコメント ID）
   2. 反論してよい 4 条件（事実誤認 / 正規の契約をすでに満たす / 指摘どおりに直すと正規の契約と衝突する /
      修正のコストや副作用が利益を上回る）。正規の契約 = Issue の決定事項と完了条件、承認済みの設計
      （`draft/design/`）、正本の文書。好みや時間不足は反論にならない
   3. 反論に書くこと: 証跡（再現できる path / command / 結果 / 契約の該当箇所）、代わりの案、残るリスク
      （無ければ「なし」）
   4. 確かめる側の 3 観点（論理・技術・トレードオフ）と結果区分 5 種
      `修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` / `反論不採用 / 残存` / `一部採用`。閉じた指摘を再び開かない
   5. 修正による退行と無関係な新しい発見の区別（下記「確認側の退行の扱い」の表を正本として置く）
   6. 最終確認の差し戻しの決まり（数える遷移、制限がかかる場面、`RETRY` の扱い、理由 3 つ）
   - 加えて kaji 固有の注記: 処置表に載せられない指摘（人の判断、別 phase の変更、one-way door）は反論にせず
     その skill の `ABORT` で返す。`Must Fix` の定義は各レビュー skill（`issue-review-design` /
     `issue-review-code` / `i-doc-review` の「指摘事項 (Must Fix)」）に従う（kaji には PR #40 の
     `review-rubric.md` に当たる共有ファイルが無いため、新設せず各 skill の既存定義を指す）
2. **修正側 7 skill**: Step 2 の「B: 反論する」節を「`_shared/rebuttal.md` に従い処置表を作る」に置き換え、
   報告雛形の「対応済み / 見送り・反論 / 議論/見送り」を処置表（4 列）に置き換える。すべて反論で差分が無い場合は
   commit を作らない（`issue-small-change-execute` は既存どおり。`issue-fix-design` / `issue-fix-code` /
   `i-doc-fix` / `pr-fix` / `incident-fix` に明記。`issue-fix-ready` は Issue 本文の編集で commit を持たないため
   「本文を編集しない」と書く）
3. **確認側 7 skill**: 反論判定節（`§ 2.2 反論（見送り項目）の検討` 等）を「処置表の行ごとに
   `_shared/rebuttal.md` の 3 観点で判定し、結果区分で記録する」に置き換え、報告雛形を共通の結果区分の表に、
   PASS / RETRY 条件を下表の扱いに揃える。退行は元の指摘と別番号（`退行 N`）で記録する
4. **最終確認 2 skill**: 前回の自分の `BACK` 系と処置表を読む手順、回数の数え方、2 回目以降の理由制限を追加
5. **差し戻しを受ける 3 skill**: final-check 発の `BACK` 系から再入したとき処置表を作る手順を追加
6. **`_shared/report-unrelated-issues.md`**: 「確認側での使い方」節を追加（下記方針 4）
7. **docs**: `shared_skill_rules.md` / `workflow_overview.md` / `workflow_guide.md` を新しい決まりに合わせる

### 使用例

修正側（`issue-fix-code` の報告の一部）:

```markdown
### 処置表

- 入力: <verify-code RETRY コメントの URL>
- 版: 修正前 1a2b3c4 → 修正後 abc1234

| 指摘 | 処置 | 理由 | 証跡 |
|------|------|------|------|
| 指摘 1: 例外を握りつぶしている | 同意 | 失敗が見えない | kaji_harness/foo.py:42、commit abc1234 |
| 指摘 2: 関数を 3 つに分割せよ | 反論 | 条件 4（コストが利益を上回る） | 証跡: 呼び出し元 1 か所、関数 18 行。代わりの案: なし。残るリスク: なし |
```

確認側（`issue-verify-design` の報告の一部）:

```markdown
| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` | §方針 3 に追記を確認 |
| 指摘 2 | `反論採用 / 指摘撤回` | 論理: 条件 2 に該当。技術: Issue 完了条件 3 で既に充足を確認 |
| 退行 1 | （判定に含める） | 指摘 1 の修正で §テスト戦略 の Medium 観点が削除された |
```

### エラー / 例外的な状況

| 状況 | 扱い |
|------|------|
| 現行の修正報告に処置表が無い、または残件表の行が処置表から欠けている | 旧形式への fallback を持たない（ADR 008 決定 1）。差分から処置を推測せず、欠けた行の指摘を `未解消 / 残存`（理由「処置表に行が無い」）とする。処置表そのものが無ければ全行がこれに当たり `RETRY`。final-check でも、差し戻し先の報告に処置表が無ければ前回の指摘をすべて「閉じていないもの」（2 回目以降の理由 2）として扱う |
| **未記録**: 処置表に修正前・修正後の版、または方針 2b で求める比較元（Issue 本文の変更前の文、incident artifact の修正前 sha256 と修正前本文の写しの path）が書かれていない | 上と同じく、その行を `未解消 / 残存`（理由「版の記録が無い」）とする。差分の基点を `HEAD~1` で補わない |
| **参照不能**: 版は記録されているが、記録した修正前の版を今は参照できない（修正前 SHA が rebase・force-push・GC で repo に無い、入力コメントの URL が削除された、incident の修正前本文の写しが無い・sha256 が食い違う）| 比較による退行の判定をしない。指摘は現在版だけで判定し、報告に「修正前の版を参照できない: 退行の確認対象外」と記録する。修正後の版（修正後 SHA が HEAD、Issue 本文の変更後の文、artifact の修正後 sha256）が現在版と食い違う場合は、これとは別に「報告と実物の不一致」として `未解消 / 残存` |
| 反論が 4 条件のどれにも当たらない | `反論不採用 / 残存`（理由に「条件外」）|
| 人の判断が要る指摘 | 修正側は反論にせず `ABORT`（既存の各 skill の ABORT 条件）|
| final-check の marker 取得が失敗した（`kaji issue view` / `jq` エラー） | 回数不明のまま 1 回目扱いにせず `ABORT`（`issue-design` Step 1.6 の fail-loud と同じ考え方）|

## 制約・前提条件

- 変更は `.claude/skills/` と `docs/dev/` の文言、`tests/test_skill_*.py` に限る。`kaji_harness/`、
  `.kaji/wf/`、verdict status は変えない（Issue「スコープ境界」）
- 回数の数え方は既存の verdict marker（body 1 行目の `<!-- kaji-verdict: step=<step> status=<STATUS> -->`、
  正本 `kaji_harness/providers/markers.py`）に依存する。`i-dev-final-check` / `i-doc-final-check` はどちらも
  `--verdict-step final-check` を付けている（`i-dev-final-check/SKILL.md` Step 8、`i-doc-final-check/SKILL.md` Step 5）
- 差し戻し先: dev は `BACK_DESIGN: design` / `BACK_IMPLEMENT: implement`、docs は `BACK: doc-update`
  （`.kaji/wf/official/dev.yaml` / `docs.yaml` の `final-check`）。`RETRY: final-check` は自己再実行
- 「共通ルールで狭めないもの」（Issue 変更方針 3）は範囲を変えない:
  verify-change の全体レビュー（SHA 無し / 非 ancestor の場合）、HEAD 時点の検査による `RETRY` と
  「軽量経路で満たせない完了条件」による `ABORT`、fix-ready 後の `issue-review-ready` の本文全体の再レビュー
- skill 本文は既存の auto-close keyword 回避規約（`docs/dev/shared_skill_rules.md`）に従う
- starter への追随は本 Issue に含めない（Release 後に `/update-starter`）

## 方針

### 1. 正本 `_shared/rebuttal.md`

PR #40 の `rebuttal.md` の節構成（処置表 / 反論してよい場合 / 反論に書くこと / 反論の判定 / 修正による退行と
新しい発見 / 最終確認の差し戻し）をそのまま採り、skill 名・verdict・リンク先を kaji に置き換える。
PR #40 の `issue-implementation-verify` 固有の注記は、kaji では下表の行として表現する。

### 2. 確認側の退行の扱い（skill ごとの表。`rebuttal.md` と各 skill 本文に同じ扱いを明記）

| skill | 修正による退行 | 根拠 |
|-------|---------------|------|
| `issue-review-ready`（fix-ready の後の再レビュー） | 判定に含める（`RETRY`） | 本文全体を改めて判定する既存手順の中で、通常の指摘として扱う。PR #40 `issue-readiness-review` も判定に含める |
| `issue-verify-design` | 判定に含める（`RETRY`） | 設計の退行は implement 以降に持ち越すほど直すコストが上がる。PR #40 `issue-design-verify` |
| `issue-verify-code` | **記録・報告だけ**（verdict に含めない） | PR #40 `issue-implementation-verify` が既存の指摘集合だけを判定する範囲を保っている。kaji でも後段の `i-dev-final-check` が品質ゲート（`make check`）と完了条件で `BACK_IMPLEMENT` を返せ、PR review もある。現行の「新規指摘しない」範囲を変えない |
| `i-doc-verify` | 判定に含める（`RETRY`） | PR #40 `documentation-verify` |
| `pr-verify` | 判定に含める（`RETRY`） | PR #40 `pull-request-verify`（修正が持ち込んだ回帰を含めて確認）。退行は既出スレッドに属さないため、スレッド集約の母集団（既出指摘）には入れない |
| `incident-verify` | 判定に含める（`RETRY`） | PR #40 `incident-verify` |
| `issue-small-change-review`（verify-change） | 判定に含める（`RETRY`） | 既存の「修正差分起因の問題」による `RETRY` を「修正による退行」の語に揃えるだけ（範囲は不変）|

共通: 前回の指摘とも修正とも関係のない発見は判定に含めず報告だけにする（ただし上の「狭めないもの」の確認には
適用しない）。修正で変えた箇所の `Should Fix` 相当は報告に残し、差し戻しの理由にしない。未決の one-way door は
いつ見つけても `critical-decision-checklist.md` に従い `ABORT`。

`issue-review-ready` が「fix-ready の後の再レビュー」かどうかは方針 6 の表で判定する（処理済みの
`RETRY → fix-ready PASS → review-ready PASS` を再レビュー扱いにしない）。再レビューでは、本文全体の
再レビュー（既存手順のまま。新規指摘可）に加えて、残件表の行ごとに fix-ready の処置表の行を判定し、
結果区分を報告に記録する。

`issue-verify-code` で記録した退行は報告の「判定外の観察」欄に残し、`i-dev-final-check` の前段証跡走査
（Step 2-1）で読まれる。final-check はそれが完了条件・品質ゲートに触れるかを既存の基準で判定する。

### 2a. 残件表と、修正側・確認側の受け渡し（`rebuttal.md` に置く）

`RETRY` / `BACK` 系を返す報告（初回レビュー、確認、final-check）は、次の修正側が読む項目の一覧として
**残件表** を必ず持つ。残件表に載らない項目は閉じている。閉じた項目は以後の残件表に載せない。

| 列 | 書くこと |
|----|---------|
| ID | 初回レビューでは `指摘 N`。確認で残った元の指摘は元の ID のまま。修正による退行は `退行 N`（その cycle で通し番号。前回の確認で付いた番号は引き継ぐ）|
| 要旨 | 指摘の内容。`未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の行は、求める最小の修正 |
| 根拠 | path と版、または比較元と現在版。退行はどの処置表の行（修正）が持ち込んだか |
| 由来 | `初回` / 結果区分（`未解消 / 残存` 等）/ `退行` |

受け渡しの規則:

- **修正側の入力**: その cycle の review 系 step または verify 系 step の marker 付き `RETRY` コメントのうち
  **最新の 1 件** の残件表だけを読む。初回レビューの後は初回レビュー、確認の `RETRY` の後はその確認の報告になる。
  それより前の報告は読まない（閉じた項目が入り込まない）
- **修正側の出力**: 処置表の行 = 入力の残件表の行（ID を保つ）。ID を落とさず、新しい ID を足さない。
  1 件の一部に同意し一部に反論する場合だけ、その行を子 ID（`指摘 N.1`、`指摘 N.2` … / `退行 N.1` …）に分け、
  子ごとに `同意` か `反論` の 1 行を書く（全 skill 共通。`incident-fix` の「一部対応」もこれで表す）
- **子 ID の引き継ぎ**: 確認側は子 ID ごとに結果区分を付ける。閉じていない子 ID は、次の残件表に子 ID のまま載る
  （親 ID に戻さない）。親 ID は、子 ID がすべて閉じたときに閉じる。子 ID をさらに分ける場合は `指摘 N.1.1` とする
- **確認側の入力**: 最新の修正報告の処置表と、その修正が入力にした残件表（処置表の見出しに入力コメントの URL を書く）
- **確認側の出力**: 行ごとの結果区分。`RETRY` なら閉じていない行と、判定に含める退行を残件表にする

skill ごとの入力元（現行の「最新の『設計レビュー結果』を取得」等の文言を、この規則に置き換える）:

| 修正側 | 入力にする marker 付き `RETRY` コメント（最新の 1 件） |
|--------|------------------------------------------------|
| `issue-fix-ready` | `step=review-ready` |
| `issue-fix-design` | `step=review-design` または `step=verify-design` |
| `issue-fix-code` | `step=review-code` または `step=verify-code`（verify-code の退行は判定外のため残件表に載らない）|
| `i-doc-fix` | `step=doc-review` または `step=doc-verify` |
| `pr-fix` | PR 上の最新の Changes Requested。`pr-verify` の結果コメントが最新なら、その残件表。スレッドに属さない退行は残件表の行として本文に載り、`pr-fix` は全体サマリーの処置表で答える（スレッド返信はしない）。残件表を持たない外部レビュー（人・外部 bot）は、レビュー ID で本文と inline comment（スレッドの根コメント）を結び付けて `指摘 N` を振る。`kaji pr reviews` / `review-comments` は最初の 1 ページ（既定 30 件）だけを返すため、どちらかが 30 件以上なら一部だけで選ばず `ABORT` する（CLI の全ページ取得は実行時コードの変更になるため本 Issue の範囲外。別 Issue で扱う）|
| `incident-fix` | `step=review` または `step=verify`（現行どおり）。抽出対象を `指摘 N` だけでなく残件表の全 ID（`退行 N` を含む）にする |
| `issue-small-change-execute`（fix-change） | 直近の review 系 `RETRY` 報告 1 件（現行どおり。`review-change` / `verify-change`）|

step id は公式 YAML（`.kaji/wf/official/dev.yaml` / `docs.yaml` / `incident.yaml`）の id を使う。実装時に
各 skill の実際の marker の step id を照合する。

### 2b. 処置表と確認対象の版

処置表の見出しに次を必ず書く。

- 入力にした残件表のコメント URL
- 修正前の版と修正後の版:
  - git で追跡するもの（設計書・コード・docs・PR）: 修正前 SHA = 修正開始時の HEAD、修正後 SHA = 報告時の HEAD。
    commit を作らなかった（全件反論など）場合は同じ SHA を書く
  - Issue 本文・ラベル（fix-ready）: 変えた行ごとに変更前の文と変更後の文、変えたラベル
  - incident artifact（incident-fix）: artifact の path と、修正前・修正後の `sha256sum`、修正前本文の写しの path
    （`versions/report.<修正前 sha256>.md`。ハッシュだけでは新旧を比べられないため。レビュー指摘 4 で追加）

確認側は差分の基点に `HEAD~1` を使わず、`git diff <修正前 SHA>..<修正後 SHA>` を見る（同じ SHA なら差分なし）。
修正の直後の確認（verify 系・再レビュー）では、修正後 SHA が HEAD と異なる場合は「報告と実物の不一致」とする。
final-check が前回の差し戻しへの対応を判定する場合は、差し戻し先 step の後に review・実装・修正の commit が
入るのが正規の流れのため HEAD との一致は求めず、修正後 SHA が HEAD の ancestor であることと、
`git diff <修正後 SHA>..HEAD` で同じ箇所が元に戻っていないことを確かめる（PR #598 の Codex 指摘で追加）。
現行の `issue-verify-code` Step 1-4 と `pr-verify` Step 1-4 の `git diff HEAD~1` はこの規則に置き換える。Issue 本文は現在の本文に変更後の文があり、
変更前の文が消えていることを確かめる。incident artifact は現在の `sha256sum` を修正後の値と照合し、修正前本文の写しの `sha256sum` を修正前の値と照合したうえで、写しと現在の本文を比べる。
版・比較元を書いていない場合（未記録）と、書いた修正前の版を今は参照できない場合（参照不能）は区別し、
エラー表のそれぞれの行に従う。

`issue-small-change-review`（verify-change）の差分の基点は現行どおり「全体レビュー済み SHA」とする（狭めないもの）。
fix-change の処置表の版は報告と実物の照合に使う。

### 3. 修正側の処置表と commit

- 7 skill すべてで報告に処置表を必須にし、反論の条件・書くことは `rebuttal.md` を参照するだけにする
- `pr-fix` のスレッド返信は、`反論` 行の理由と証跡の要約を返信する（既存の返信手順の文言を置き換え）
- `pr-fix` のスレッド返信の宛先は、入力（残件表の根拠にある inline comment ID、または外部レビューの対応付けで選んだ根コメント）
  に結び付いた ID だけとする。PR から取得したほかのコメント（古いレビュー・別のレビュー・返信・閉じた指摘）には返信しない。
  `pr-verify` は閉じていない行の根拠に同じ ID を引き継ぎ、次の `pr-fix` の返信先にする
- `incident-fix` の対応表（対応 / 反論 / 一部対応）は処置表に置き換える。「一部対応」は、方針 2a の子 ID
  （`指摘 N.1` = `同意`、`指摘 N.2` = `反論`）で表す。未解消の子 ID は次の残件表に子 ID のまま戻る

### 4. 無関係な発見の報告（`report-unrelated-issues.md` に追加する節）

確認側で「前回の指摘とも修正とも関係のない発見」が出たとき:

- branch の差分（既存の判定基準 `git diff [git_remote]/[default_branch]...HEAD`）の外 → 既存の報告フロー（Issue 検索・起票）
- branch の差分の内 → 確認側の報告の「判定外の観察」欄に記録だけする（verdict に含めない。後段のレビューや PR review の材料にする）

### 5. 最終確認の差し戻し（`i-dev-final-check` / `i-doc-final-check`）

```text
PRIOR = その Issue のコメントのうち、body 1 行目全体が CLI の marker 文法に一致し
        step=final-check かつ status が BACK / BACK_DESIGN / BACK_IMPLEMENT のものの件数
        （1 行目の後ろに説明文が続く行と、metadata のキーが重複する行は marker でない。
         取得・jq のどちらかが失敗 → ABORT）
if PRIOR >= 1:
    直近の該当コメント（前回の自分の差し戻し）と、その後の差し戻し先 phase の報告の処置表を読む
    各反論を rebuttal.md の 3 観点で判定し、指摘ごとの結果区分を報告「前回の差し戻しへの判定」に記録
    これから返す BACK 系は「2 回目以降」→ 理由は次の 3 つに限る
        1. まだ満たしていない完了条件
        2. 前回の指摘のうち閉じていないもの（未解消 / 残存、反論不採用 / 残存、一部採用の残り）
        3. 直前の修正による退行
    それ以外の発見は Should Fix または判定外の観察として報告に残す（BACK 理由にしない）
else:
    これから返す BACK 系は 1 回目 → 理由を制限しない（初回実行か RETRY 再実行かを問わない）
RETRY（final-check 内で閉じる修正）は数えず、理由も制限しない
```

- 数える status は `BACK` / `BACK_DESIGN` / `BACK_IMPLEMENT`。`RETRY` / `PASS` / `ABORT` の marker は数えない
- jq は `issue-design` Step 1.6 と同じ「`.comments[]` 単位・1 行目厳密照合・stderr を捨てない」形にする。
  1 行目厳密照合 = body を改行で切った 1 行目全体を、CLI の `parse_kaji_verdict_marker`
  （`kaji_harness/providers/markers.py` の `_VERDICT_MARKER_RE`、metadata token を含む）と同じ文法で
  `^...-->$` 照合し、metadata のキーが重複する行も `parse_kaji_verdict_marker` と同じく拒否すること
  （jq の `def marker` が受理する行と CLI が受理する行の一致をテストで確かめる）。
  取得（`kaji issue view`）と jq の終了状態は別々に確かめる（取得が JSON を
  出力してから非 0 で終了した場合も失敗）
- 同じ Issue に過去の workflow run の final-check `BACK` が残っている場合も数える（理由の制限が強まる方向で、
  完了条件の未充足は常に理由にできるため、正しい差し戻しを妨げない）
- 差し戻し先の報告は、方針 6 の「消費」に当たるコメント（直近の final-check `BACK` 系より後の、差し戻し先 step の `PASS` marker コメント）を読む。処置表が無い場合はエラー表の 1 行目に従う
- final-check の `BACK` 系報告は残件表（方針 2a）を持つ。番号は `指摘 N`（2 回目以降の差し戻しでは、前回から引き継いだ行は前回の番号のまま）

### 6. 再入の開始・消費（差し戻しを受ける 3 skill と readiness）

どの経路も「元の差し戻し」と「それを消費した対応報告」を verdict marker の順序で結び付ける。開いている
差し戻しは「最新の差し戻し marker の後に、消費 marker が無い」ものとする。

| 経路 | 元の差し戻し | 消費（処理済み）の条件 | 開いているときの手順 |
|------|-------------|---------------------|-------------------|
| readiness の再レビュー | 最新の `step=review-ready status=RETRY` | その後の `step=review-ready` marker（どの status でも）| 最新の `review-ready RETRY` の後に `fix-ready PASS` があり、その後に `review-ready` marker が無ければ再レビュー。Issue #591 の実履歴（RETRY → fix-ready PASS → review-ready PASS）は消費済みで通常レビュー |
| `issue-design` | 最新の `step=final-check status=BACK_DESIGN` | その後の `step=design status=PASS` | 既存 Step 1.6 / 1.7 の再入の中で、直近 BACK の発行元が `final-check` なら処置表を作り、設計再確認コメントに載せる（このコメントが消費 marker）。発行元が `review-code` / `implement` なら既存のまま |
| `issue-implement` | 最新の `step=final-check status=BACK_IMPLEMENT` | その後の `step=implement status=PASS` | 処置表を作り、Step 9 の完了報告に載せる。`反論` 行は実装しない |
| `i-doc-update` | 最新の `step=final-check status=BACK` | その後の `step=doc-update status=PASS` | Step 2 で処置表を作り、Step 7 のコメントに載せる |

checkpoint を挟む場合（`issue-implement`）:

- 元の差し戻しの後に `step=implement status=RETRY|ABORT` の期限前 checkpoint があっても、`implement PASS` が無い限り
  差し戻しは開いたままである（checkpoint は消費 marker ではない）
- checkpoint コメントには、その時点の処置表（未着手の行を含む）を載せる。次の attempt は既存の checkpoint 引継ぎ
  （Step 1.5 手順 2）と同時に、最新の checkpoint の処置表を引き継いで続ける。処置表を作り直さない
- 完了報告（`implement PASS`）には、最終的な処置表の全行を載せる。final-check はこの報告を読む

各判定は `issue-design` Step 1.6 と同じ jq の形（`.comments[]` 単位、1 行目の marker の厳密照合（方針 5 の定義）、
stderr を捨てない、取得と jq の終了状態を別々に確かめ、失敗時 `ABORT`）で skill に書く。marker の順序はコメント配列の順（作成順）で決める。

### 7. 重複の排除

反論の条件・書くこと・判定の観点と結果区分の定義は `rebuttal.md` にだけ置く。各 skill は結果区分の**語**を
報告雛形と PASS / RETRY 条件で使う（語の使用は重複に当たらない）が、定義・説明文は写さない。旧語
（`再反論する` / `一部受け入れ` / `反論受理` / `要再修正` / `反論の論理的妥当性`）は skill から消す。

### 8. docs

- `shared_skill_rules.md` § レビューサイクルの責務境界: 表の「修正確認のみ（新規指摘不可）」を
  「修正確認（新規指摘は修正による退行に限る。扱いは skill ごと）」に改め、原則の段落を
  「新規指摘は修正による退行に限り、判定に含めるかは `rebuttal.md` の表に従う。関係のない発見は報告だけ」に書き換える。
  § 共通参照ドキュメントの表に `rebuttal.md` の行を加える
- `workflow_overview.md` L46: 分岐対象外の理由を「`issue-verify-code` の『新規指摘は行わない』原則」から
  「レビューサイクルの収束保証（`rebuttal.md` の退行の扱い）」へ
- `workflow_guide.md`: verify-change の範囲（L456-457 付近）と、final-check の 2 回目以降の制限を 1 文ずつ追記

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 反論の決まりの出どころ | charcuterie PR #40 の `rebuttal.md` を kaji に移す | 人間決定: Issue #591 重要判断表「保守者の起票時の指示（2026-11-28）」 | 節構成を保ち、skill 名・verdict・リンク先を置換。`review-rubric.md` は新設せず各レビュー skill の Must Fix 定義を指す |
| 共通ルールを確認側 7 skill に適用し「狭めないもの」は維持 | Issue 変更方針 3 のとおり | 人間決定: Issue #591 変更方針 3、完了条件 4・5 | 無関係な発見を「branch 差分外 → Issue 報告 / 差分内 → 判定外の観察」に分ける（方針 4）|
| 修正による退行を判定に含めるかの skill ごとの扱い | 方針 2 の表（`issue-verify-code` だけ記録・報告、他 6 skill は `RETRY` に含める） | **AI の仮定**（Issue が設計に委ねた two-way door）。根拠: PR #40 の各 verify skill の扱いと一致させ、`issue-verify-code` は後段 final-check の品質ゲートで捕捉できる。検査先: `/issue-review-design` | 表を `rebuttal.md` に置き、各 skill 本文の PASS / RETRY 条件に同じ扱いを書く |
| 最終確認の差し戻し回数の数え方 | `step=final-check` の `BACK` 系 marker だけを数え、`RETRY` は数えない | 人間決定: Issue #591 変更方針 4、重要判断表（出典 PR #40 `issue-final-check` / `documentation-final-check`） | 取得失敗時は `ABORT`、過去 run の BACK も数える。差し戻し先の報告に処置表が無ければ、差分で判定せず前回の指摘をすべて「閉じていないもの」（理由 2）とする（エラー表 1 行目・方針 5）|
| `pr-verify` の判定語 | 共通の結果区分に揃え、`test_thread_aggregation_rules` を新しい語に合わせる | **AI の仮定**（Issue 重要判断表で two-way door と明記）。検査先: `/issue-review-design` | 開いたままにする条件 = `未解消 / 残存`・`反論不採用 / 残存`・`一部採用` のいずれかが残るスレッド |
| `incident-fix` の「一部対応」 | 子 ID（`指摘 N.1` / `指摘 N.2`）に分け、子ごとに `同意` / `反論` | **AI の仮定**。処置は 2 値（PR #40）のため。検査先: `/issue-review-design` | 子 ID の分割は全 skill 共通の規則として方針 2a に置く。未解消の子 ID は次の残件表に子 ID のまま戻り、親 ID は子がすべて閉じたら閉じる |
| 再入の開始・消費 | 最新の差し戻し marker の後に消費 marker が無いものを「開いている」とする（方針 6 の表）| **AI の仮定**。既存 marker 契約の範囲内で新しい状態を持たない。検査先: `/issue-review-design` | checkpoint は消費 marker にせず処置表を引き継ぐ。readiness は後続の review-ready marker で消費 |
| 残件表と受け渡し | 修正側は最新の `RETRY` 1 件の残件表だけを読み、ID を保って処置表にする（方針 2a）| **AI の仮定**（PR #40 は「閉じた指摘を再び開かない」「残る最小の修正だけを引き継ぐ」まで。kaji の入力契約への写し方は設計の詳細化）。検査先: `/issue-review-design` | 退行は `退行 N`、pr の退行は本文の残件表とサマリーの処置表で扱う |
| 版の記録と欠落時の扱い | 処置表に修正前後の版を書き、`HEAD~1` を使わない。処置表・版の欠落は fallback せず `未解消 / 残存` | ADR 008 決定 1（既存の人間決定）に従う詳細化 | Issue 本文は変更前後の文、incident artifact は sha256 と修正前本文の写し。**未記録**（版・比較元を書いていない）は `未解消 / 残存`。**参照不能**（記録した修正前の版が今は無い）は現在版だけで判定し、退行の確認対象外と記録 |
| verdict と workflow 遷移 | 追加・変更しない | Issue #591 スコープ境界・重要判断表（AI の仮定として記載済み、PR #40 も status 追加なし） | — |

one-way door の未決は無い（Issue 重要判断表の結論を確認。変更は skill / docs の文言とテストで、公開 CLI・
データ形式・遷移を変えない）。source of truth（Issue 本文、PR #40）を格下げしていない。

## テスト戦略

### 変更タイプ

- skill（agent 向け手順書）と docs の文言変更＋その文言を検査するテスト。`kaji_harness/` の実行時コード変更は無い。
  ただし docs-only ではなく（Issue スコープ境界）、テストを追加・変更するため、Small / Medium / Large の観点で整理する

### 実行時コード変更の場合

サイズは `docs/dev/testing-convention.md` § テストサイズ定義に従う。repo 内の SKILL.md を読む検査はファイル I/O の
ため Medium、skill に書いた jq を実 `jq` で実行する検査は subprocess のため `large_local` とする。

#### Small テスト

- 追加しない。追加する検査はすべて SKILL.md / 共有ファイルの読み取り（ファイル I/O）か `jq` の実行（subprocess）を
  伴い、外部依存なしの純粋ロジックに当たる対象が無い（kaji のコードを追加しない）

#### Medium テスト

新規 `tests/test_skill_rebuttal.py`（`@pytest.mark.medium`）:

- `_shared/rebuttal.md` が存在し、6 項目の節（処置表 / 反論してよい場合 / 反論に書くこと / 反論の判定 /
  修正による退行 / 最終確認の差し戻し）と、結果区分 5 語、4 条件、3 観点、残件表の 4 列、処置表の版の見出し項目を含む
- `rebuttal.md` に子 ID（`指摘 N.1`）の分割と引き継ぎの規則、エラー表の「未記録」と「参照不能」の 2 行があり、
  `incident-fix` の処置表の説明が子 ID を使っている（「一部対応」の語が残っていない）
- 退行の扱いの表に確認側 7 skill がすべて行として現れ、`issue-verify-code` の行が「記録・報告」、他が判定に含める扱い
- 修正側 7・確認側 7・最終確認 2・差し戻しを受ける 3 の各 `SKILL.md` が `_shared/rebuttal.md` を参照する（parametrize）
- 修正側 7 skill の報告雛形に処置表の 4 列見出しと版の項目があり、入力元が方針 2a の表の step id（最新の `RETRY` 1 件）である
- 確認側 7 skill が結果区分の語を判定条件に含み、自分の退行の扱いを本文に持ち、`issue-verify-code` / `pr-verify` に
  `git diff HEAD~1` が残っていない
- 重複の排除: `.claude/skills/**/*.md` を走査し、`_shared/rebuttal.md` 以外に旧語（`再反論する` / `一部受け入れ` /
  `反論受理` / `要再修正` / `反論の論理的妥当性`）と定義見出し（`反論してよい場合` / `反論に書くこと`）が無い
- 「狭めないもの」の維持（`issue-small-change-review` の verify-change 節を見出しで切り出して検査）:
  全体レビューへの分岐（SHA の記録なし / ancestor でない → 新規指摘可）、全体レビュー済み SHA がある場合の
  HEAD に対する `RETRY` 4 条件（HEAD での検証失敗 / HEAD で未充足の完了条件 / 報告と実物の不一致 /
  working tree の dirty）、「軽量経路で満たせない完了条件」の検査に確認範囲の限定を適用しない文
- `pr-verify` のスレッド集約（既存 `test_thread_aggregation_rules` を置き換え）: Step 3.5 の節を見出しで切り出し、
  その節の中だけで (a) 既出スレッドの全件が `修正済み` / `反論採用 / 指摘撤回` なら resolve、(b) `未解消 / 残存` /
  `反論不採用 / 残存` / `一部採用` が 1 件でも残れば開いたまま、(c) 退行はスレッドに属さず集約の母集団に入れない、
  の 3 つの規則と例の表の行があることを確かめる。節の外の語では通らない
- `development_workflow.md` / `shared_skill_rules.md` に「新規指摘不可」の旧表現が残っていない

#### Large テスト

新規 `tests/test_skill_rebuttal_markers.py`（`@pytest.mark.large` + `large_local`。前例
`tests/test_skill_pr_verify_resolve_thread.py` の large_local と同じく、SKILL.md から該当の jq ブロックを抽出して実行する）。
fixture は `kaji issue view --json comments` と同じ形の JSON（`.comments[].body`）を `tmp_path` に書く:

- final-check の回数（`i-dev-final-check` / `i-doc-final-check`）:
  - 「初回 BACK の前に RETRY」: `final-check RETRY` だけ → 0（次の BACK は 1 回目）
  - `final-check BACK_IMPLEMENT` → `implement PASS` → `final-check RETRY` → 1（次の BACK は 2 回目）
  - 2 行目以降に marker を引用したコメント、`BACK_FALLBACK` の marker は数えない
- 実装再入（`issue-implement`）:
  - 「BACK 後の checkpoint」: `final-check BACK_IMPLEMENT` → `implement RETRY`（checkpoint）→ 開いている
  - その後に `implement PASS` → 消費済み
- readiness（`issue-review-ready`）:
  - 「処理済みの readiness RETRY」: `review-ready RETRY` → `fix-ready PASS` → `review-ready PASS` → 再レビューではない
  - `review-ready RETRY` → `fix-ready PASS` → 再レビュー
- 修正側の入力（`issue-fix-design` を代表に）: `review-design RETRY` → `fix-design PASS` → `verify-design RETRY` →
  最新の `verify-design RETRY` だけが選ばれる
- `jq` が失敗する入力（壊れた JSON）で空出力になり、skill の fail-loud 分岐（`ABORT`）の条件に当たる

実 agent が手順をどう解釈するかは恒久テストにしない（LLM の解釈が非決定的）。実 workflow での確認は Issue の
「ワークフロー完了後の確認項目」1 項目め（merge 後に人が確認）に分離済み。既存の large（Step 3.5 の
resolve-thread ブロック実行）は shell を変えないため、そのまま通ることを `make check` で確認する。

### 長時間 acceptance の配置

- 該当なし。追加する検証は medium のファイル読取テスト、large_local の `jq` 実行（fixture JSON、秒単位）、
  `make check` / `make verify-docs` だけで、nested workflow・外部 agent・fresh 環境の反復を含まない。実 workflow での確認は事後確認（merge 後）に分離済み

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/001-review-cycle-pattern.md | あり | 当初の決定を残し、現行の退行の扱いを定めるスキル横断ルールへ案内する |
| docs/ARCHITECTURE.md | なし | 実行時構成は不変 |
| docs/dev/shared_skill_rules.md | あり | 責務境界の原則と共通参照ドキュメント表（方針 8）|
| docs/dev/workflow_overview.md | あり | 分岐対象外 skill の理由の文言（L46）|
| docs/dev/development_workflow.md | あり | コマンド一覧（設計・実装フェーズ）の `issue-verify-design` / `issue-verify-code` の「新規指摘不可」を、`rebuttal.md` の退行の扱いへの参照に揃える（verify-design は「修正による退行のみ判定に含める」、verify-code は「新規指摘なし。退行は記録のみ」）|
| docs/dev/workflow_guide.md | あり | verify-change の範囲、final-check の 2 回目以降の制限 |
| docs/dev/docs_maintenance_workflow.md | あり | `i-doc-verify` の「新規指摘不可」の旧表現を、`rebuttal.md` の退行の扱いに揃える |
| docs/dev/workflow_completion_criteria.md | あり | fix/verify 系で type 別追加確認を行わない理由（「新規指摘を行わない」原則）を、`rebuttal.md` の退行の扱いに揃える |
| docs/README.md | あり | スキル横断ルールの索引を反論と修正による退行の扱いに揃える |
| docs/guides/git-commit-flow.md / docs/guides/git-worktree.md | あり | PR の修正確認で既出指摘への対応と修正による退行を確認することを明記する |
| docs/concepts/ai-driven-strategy.md / docs/concepts/ai-driven-strategy.ja.md | あり | `pr-verify` の責務を英日両方で現行の扱いに揃える |
| .claude/skills/review/SKILL.md | あり | `pr-fix` の入力契約（方針 2a）のため、PR レビューの `Changes Requested` に残件表を持たせる |
| docs/dev/skill-authoring.md | なし | skill の書き方の規約自体は変えない（共有ファイル参照は既存の慣行）|
| docs/reference/ | なし | Python 規約・API 不変 |
| docs/cli-guides/ | なし | CLI 不変 |
| AGENTS.md / CLAUDE.md | なし | skill 一覧・ライフサイクルは不変 |
| README.md / llms.txt | なし | 外部読者向けの説明範囲外 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| 導入元 PR #40 | https://github.com/apokamo/charcuterie/pull/40 | 「docs(skills): unify rebuttal handling across review and fix skills」。正本 `rebuttal.md` を新設し、修正側・確認側・最終確認の skill が参照する |
| 導入元 `rebuttal.md` | https://github.com/apokamo/charcuterie/blob/bbe97ff0f6383b6966d5a2ba7e324b8937541d35/.claude/skills/_shared/rebuttal.md | 処置表 4 列、反論してよい 4 条件、反論に書くこと 3 点、3 観点と結果区分 5 種、退行と無関係な発見の区別、最終確認の 2 回目以降の理由 3 つ |
| 導入元 `issue-implementation-verify` | https://github.com/apokamo/charcuterie/blob/bbe97ff0f6383b6966d5a2ba7e324b8937541d35/.claude/skills/issue-implementation-verify/SKILL.md | PASS は「元の指摘がすべて修正された、または反論採用により撤回された」。退行を verdict に含めない（方針 2 の `issue-verify-code` 行の根拠）|
| 導入元 `issue-design-verify` / `documentation-verify` / `incident-verify` | https://github.com/apokamo/charcuterie/tree/bbe97ff0f6383b6966d5a2ba7e324b8937541d35/.claude/skills | 「判定するのは、元の指摘と、修正による退行だけ」。RETRY 条件に「修正による退行が少なくとも1つ残っている」|
| 導入元 `issue-final-check` | https://github.com/apokamo/charcuterie/blob/bbe97ff0f6383b6966d5a2ba7e324b8937541d35/.claude/skills/issue-final-check/SKILL.md | 前回の報告と差し戻し先の処置表を読み反論を判定。2 回目以降の BACK 系は理由 3 つに限る |
| kaji 現行の責務境界 | `docs/dev/shared_skill_rules.md` § レビューサイクルの責務境界 | 「`fix/verify` 系 … 新規指摘を行わない原則を共有する」（方針 8 で改める対象）|
| kaji 現行の verify-change | `.claude/skills/issue-small-change-review/SKILL.md` § 実行手順（verify-change） | 全体レビュー（新規指摘可）、「修正差分起因の問題」等による RETRY、「軽量経路で満たせない完了条件」の ABORT（狭めない対象）|
| kaji 現行の pr-verify 集約 | `.claude/skills/pr-verify/SKILL.md` Step 3.5、`tests/test_skill_pr_verify_resolve_thread.py::test_thread_aggregation_rules` | 「要再修正」「再反論」「一部受け入れ」が残るスレッドは開いたまま（語を差し替える対象）|
| workflow 遷移 | `.kaji/wf/official/dev.yaml`（`final-check`: `RETRY: final-check` / `BACK_DESIGN: design` / `BACK_IMPLEMENT: implement`）、`.kaji/wf/official/docs.yaml`（`BACK: doc-update`）| 数える遷移と差し戻し先の根拠 |
| verdict marker 契約 | `kaji_harness/providers/markers.py`、`.claude/skills/issue-design/SKILL.md` Step 1.6 | body 1 行目の `<!-- kaji-verdict: step=<step> status=<STATUS> -->` を comment 単位で厳密照合する |
| テストサイズ規約 | `docs/dev/testing-convention.md` | small / medium / large の定義と省略 4 条件 |
| 前例 | `draft/design/issue-548-fix-skills-skill-tmp-workflow.md` § テスト戦略、`tests/test_skill_tmp_paths.py` | 共有ファイル `skill-tmp-resolve.md` の追加と、その参照・ブロックを静的検査と実 shell 実行で確かめる形 |
| 後方互換レイヤを書かない | `docs/adr/008-no-backward-compat-layer.md` 決定 1 | 「後方互換レイヤを書かない。旧フォーマット読み取り・フォールバック・バージョン分岐を」持たない（処置表欠落時に差分で救済しない根拠）|
| 現行の修正差分の基点 | `.claude/skills/issue-verify-code/SKILL.md` Step 1-4、`.claude/skills/pr-verify/SKILL.md` Step 1-4 | `git diff HEAD~1`。全件反論で commit が無いと以前の commit を拾う（方針 2b で置き換える対象）|
| 現行の修正側・確認側の入力 | `issue-fix-design` Step 1-3、`issue-verify-design` Step 1-2、`incident-fix` Step 1 | 「最新の『設計レビュー結果』」「『設計レビュー結果』と『設計修正報告』」「`指摘 N` を抽出」（方針 2a で置き換える対象）|
| implement の checkpoint 契約 | `.claude/skills/issue-implement/SKILL.md` Step 1.5 | checkpoint は `step=implement status=RETRY|ABORT` で、後に `PASS` / `BACK` が無いものを引き継ぐ（方針 6 の引継ぎの前提）|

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
| 各 skill の本文に同じ規則を書き写す | 現状の不揃いの原因そのもの。正本 1 か所＋参照にする（#545 の共有ファイル追加と同じ形）|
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
   1. 修正する側の処置表: 列 `指摘` / `処置`（`同意` または `反論`）/ `理由` / `証跡`。`同意` の証跡は変えた場所と版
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
| 処置表が報告に無い（旧形式の報告、または修正側が書き漏らした） | 確認側は指摘ごとに修正の有無を差分で判定し、反論の主張が見当たらない指摘は `同意` として扱う。報告の欠落そのものは RETRY 理由にしない（判定は結果区分で行う）|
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

`issue-review-ready` が「fix-ready の後の再レビュー」であることは、直近の `step=review-ready status=RETRY`
marker コメントより後に `step=fix-ready status=PASS` marker コメントがあることで判定する。その場合は、
本文全体の再レビュー（既存手順のまま。新規指摘可）に加えて、前回の指摘ごとに fix-ready の処置表の行を
判定し、結果区分を報告に記録する。

`issue-verify-code` で記録した退行は報告の「判定外の観察」欄に残し、`i-dev-final-check` の前段証跡走査
（Step 2-1）で読まれる。final-check はそれが完了条件・品質ゲートに触れるかを既存の基準で判定する。

### 3. 修正側の処置表と commit

- 7 skill すべてで報告に処置表を必須にし、反論の条件・書くことは `rebuttal.md` を参照するだけにする
- `pr-fix` のスレッド返信は、`反論` 行の理由と証跡の要約を返信する（既存の返信手順の文言を置き換え）
- `incident-fix` の対応表（対応 / 反論 / 一部対応）は処置表に置き換える。「一部対応」は、指摘を分けて
  `同意` 行と `反論` 行の 2 行で表す

### 4. 無関係な発見の報告（`report-unrelated-issues.md` に追加する節）

確認側で「前回の指摘とも修正とも関係のない発見」が出たとき:

- branch の差分（既存の判定基準 `git diff [git_remote]/[default_branch]...HEAD`）の外 → 既存の報告フロー（Issue 検索・起票）
- branch の差分の内 → 確認側の報告の「判定外の観察」欄に記録だけする（verdict に含めない。後段のレビューや PR review の材料にする）

### 5. 最終確認の差し戻し（`i-dev-final-check` / `i-doc-final-check`）

```text
PRIOR = その Issue のコメントのうち、body 1 行目が
        ^<!-- kaji-verdict: step=final-check status=(BACK|BACK_DESIGN|BACK_IMPLEMENT) -->
        のものの件数（取得失敗 → ABORT）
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
- jq は `issue-design` Step 1.6 と同じ「`.comments[]` 単位・1 行目厳密照合・stderr を捨てない」形にする
- 同じ Issue に過去の workflow run の final-check `BACK` が残っている場合も数える（理由の制限が強まる方向で、
  完了条件の未充足は常に理由にできるため、正しい差し戻しを妨げない）
- 前回の差し戻しの「処置表」が見当たらない場合は、エラー表の 1 行目と同じく差分で判定する

### 6. 差し戻しを受ける 3 skill

| skill | 再入の判定 | 追加する手順 |
|-------|-----------|-------------|
| `issue-design` | 既存 Step 1.6 / 1.7（`BACK` / `BACK_DESIGN` marker）| Step 1.7 で直近 BACK の発行元が `final-check` のとき、既存の「設計起因 / 実装起因」分類表に加えて処置表（`同意` / `反論`）を作り、コメントに載せる。発行元が `review-code` / `implement` の場合は既存のまま |
| `issue-implement` | 直近の verdict marker コメントが `step=final-check status=BACK_IMPLEMENT` | 実装前に処置表を作り、Step 9 の実装完了報告に載せる。`反論` 行の指摘は実装しない |
| `i-doc-update` | 直近の verdict marker コメントが `step=final-check status=BACK` | Step 2 で処置表を作り、Step 7 のコメントに載せる |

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
| 最終確認の差し戻し回数の数え方 | `step=final-check` の `BACK` 系 marker だけを数え、`RETRY` は数えない | 人間決定: Issue #591 変更方針 4、重要判断表（出典 PR #40 `issue-final-check` / `documentation-final-check`） | 取得失敗時は `ABORT`、過去 run の BACK も数える、処置表欠落時は差分で判定 |
| `pr-verify` の判定語 | 共通の結果区分に揃え、`test_thread_aggregation_rules` を新しい語に合わせる | **AI の仮定**（Issue 重要判断表で two-way door と明記）。検査先: `/issue-review-design` | 開いたままにする条件 = `未解消 / 残存`・`反論不採用 / 残存`・`一部採用` のいずれかが残るスレッド |
| `incident-fix` の「一部対応」 | 指摘を `同意` 行と `反論` 行に分ける | **AI の仮定**。処置は 2 値（PR #40）のため。検査先: `/issue-review-design` | — |
| 差し戻しを受ける skill の再入判定 | 直近の verdict marker が final-check の該当 BACK | **AI の仮定**。既存 marker 契約の範囲内で新しい状態を持たない。検査先: `/issue-review-design` | `issue-design` は既存 Step 1.6 を流用し、発行元 `final-check` のときだけ処置表を追加 |
| verdict と workflow 遷移 | 追加・変更しない | Issue #591 スコープ境界・重要判断表（AI の仮定として記載済み、PR #40 も status 追加なし） | — |

one-way door の未決は無い（Issue 重要判断表の結論を確認。変更は skill / docs の文言とテストで、公開 CLI・
データ形式・遷移を変えない）。source of truth（Issue 本文、PR #40）を格下げしていない。

## テスト戦略

### 変更タイプ

- skill（agent 向け手順書）と docs の文言変更＋その文言を検査するテスト。`kaji_harness/` の実行時コード変更は無い。
  ただし docs-only ではなく（Issue スコープ境界）、テストを追加・変更するため、Small / Medium / Large の観点で整理する

### 実行時コード変更の場合

#### Small テスト

新規 `tests/test_skill_rebuttal.py`（`@pytest.mark.small`、ファイル読み取りのみ。前例 `tests/test_skill_tmp_paths.py` の small と同じ形）:

- `_shared/rebuttal.md` が存在し、6 項目に対応する節（処置表 / 反論してよい場合 / 反論に書くこと / 反論の判定 /
  修正による退行 / 最終確認の差し戻し）と、結果区分 5 語、4 条件、3 観点を含む
- 退行の扱いの表に確認側 7 skill がすべて行として現れ、`issue-verify-code` の行が「記録・報告」、他が判定に含める扱いである
- 修正側 7・確認側 7・最終確認 2・差し戻しを受ける 3 の各 `SKILL.md` が `_shared/rebuttal.md` を参照する（parametrize）
- 修正側 7 skill の報告雛形に処置表の 4 列見出し（`指摘` / `処置` / `理由` / `証跡`）がある
- 確認側 7 skill が結果区分の語を報告または判定条件に含み、各 skill の本文に自分の退行の扱いが書かれている
- 重複の排除: `_shared/rebuttal.md` 以外の `.claude/skills/**/*.md` に、旧語（`再反論する` / `一部受け入れ` /
  `反論受理` / `要再修正` / `反論の論理的妥当性`）と、`rebuttal.md` の定義見出し（`反論してよい場合` /
  `反論に書くこと`）が現れない
- 最終確認 2 skill が `step=final-check` と `BACK_DESIGN` / `BACK_IMPLEMENT`（dev）または `BACK`（docs）の
  数え方、`RETRY` を数えない旨、理由 3 つを含む
- 「狭めないもの」の維持: `issue-small-change-review` に全体レビュー（新規指摘可）の条件文と
  「軽量経路で満たせない完了条件」の確認範囲限定除外の文が残っている

#### Medium テスト

- 既存 `tests/test_skill_pr_verify_resolve_thread.py::test_thread_aggregation_rules`（medium）を新しい語
  （`未解消 / 残存` / `反論不採用 / 残存` / `一部採用`）に差し替える。集約は agent が SKILL.md に従う手順のため、
  既存どおりキー文字列で欠落を検出する
- 新規の medium は追加しない。理由: 追加分は静的な文書の構造検査で、ファイル I/O は repo 内の読み取りだけ、
  外部プロセス・DB・ネットワークを伴わない（`docs/dev/testing-convention.md` のサイズ定義で small に収まる）

#### Large テスト

- 追加しない。`docs/dev/testing-convention.md` § 省略してよい理由の「実行時ロジック変更がなく、変更固有検証で
  十分」「既存ゲートで不具合パターンを捕捉できる」に当たり、§ 既存テストの棚卸し基準の 4 条件に沿う根拠は次のとおり:
  1. docs の一時確認の恒久化ではない: 恒久化するのは skill 間の文書契約（参照・語・表）の欠落検出だけで、
     これは small で行う。実 agent が手順をどう解釈するかは恒久テストにしない
  2. 既存ゲートで検出できる: 契約の欠落は small、shell ブロック（Step 3.5）は既存 large、リンク切れは
     `make verify-docs` が検出する。`kaji_harness/` 無変更のため実行経路の回帰は既存テストで足りる
  3. shared 環境を汚染しない: 追加テストは repo 内ファイルの読み取りだけ
  4. 保守コストと回帰価値: 実 workflow を回す large は LLM の解釈が非決定的で安定せず、1 回の所要も大きい。
     実 workflow での確認は Issue の「ワークフロー完了後の確認項目」1 項目め（merge 後に人が確認）に分離済み
- 既存の large（`test_skill_pr_verify_resolve_thread.py` の resolve-thread ブロック実行）は Step 3.5 の shell を
  変えないため、そのまま通ることを `make check` で確認する

### 長時間 acceptance の配置

- 該当なし。追加する検証は small のファイル読取テストと `make check` / `make verify-docs` だけで、nested
  workflow・外部 agent・fresh 環境の反復を含まない。実 workflow での確認は事後確認（merge 後）に分離済み

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 技術選定・アーキテクチャの決定を伴わない |
| docs/ARCHITECTURE.md | なし | 実行時構成は不変 |
| docs/dev/shared_skill_rules.md | あり | 責務境界の原則と共通参照ドキュメント表（方針 8）|
| docs/dev/workflow_overview.md | あり | 分岐対象外 skill の理由の文言（L46）|
| docs/dev/workflow_guide.md | あり | verify-change の範囲、final-check の 2 回目以降の制限 |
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
| 前例 | `draft/design/issue-545-feat-skills-skill.md`、`tests/test_skill_tmp_paths.py` | 共有ファイル追加と、その参照を small の静的検査で確かめる形 |

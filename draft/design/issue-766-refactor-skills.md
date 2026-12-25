# [設計] 種類別の設計の案内から、共通の手順との食い違いと重複をなくす

Issue: #766

## 概要

`kaji-issue-design` が読む種類別の案内（`feat.md`・`bug.md`・`refactor.md`）を、`SKILL.md` のひな形に「その種類で足すこと」だけを書いたものにする。
食い違いは、正本がすでに求めている動作に合わせる。公開インターフェースは変えない。

以下、「案内」は `.claude/skills/_shared/design-by-type/` の 3 ファイル、`SKILL.md` は `kaji-issue-design` のものを指す。
行番号は `4ecfe1d0` のもの。案内は、Issue が調べた `da05f5e6` から変わっていない。`SKILL.md` は #763 で行がずれている。

## 背景・目的

### 現状の問題

設計の担当は、案内と `SKILL.md` の両方を読む。Issue の ①〜⑤ では 2 つの指示が両立せず、どちらに従うかが書かれていない。
⑥〜⑩ は、`SKILL.md`、repo の手順、レビューの観点と重なる説明か、一般的な説明である。
どちらも `4ecfe1d0` で該当する行を確かめ、Issue の記載どおりに残っていた。例外は ⑨ の `bug.md` 98 で、ひな形の表と重なっていない（「方針」2）。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」の表と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前 | 変更後 |
|------|:------:|:------:|
| M1（①）: 再現できない bug は設計しないとする行 | 1 | 0 |
| M2a（②）: 設計書の節は案内が決めるとする、`SKILL.md` の行 | 1 | 0 |
| M2b（②）: ひな形がどの種類でも土台だとする、`SKILL.md` の行 | 0 | 1 |
| M2c（②）: 案内が「必須の節」の一覧を名乗る見出し | 3 | 0 |
| M3（③）: refactoring の混在を「避ける」とする行 | 1 | 0 |
| M4（④）: PR の分割を検討するとする行 | 1 | 0 |
| M5（⑤）: 市販の書籍や社内の RFC を根拠に挙げる行 | 1 | 0 |
| M6（⑥）: Common findings | 3 | 0 |
| M7（⑦）: テストの大きさを決めている行 | 9 | 0 |
| M8（⑧）: 案内に写した、代える条件の本文 | 1 | 0 |
| M9（⑨）: 影響する文書の節 | 3 | 1（bug） |
| M10a（⑩）: 概要、制約・前提条件、参照情報の節 | 7 | 0 |
| M10b（⑩）: Issue が挙げた不要な説明 | 5 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。変更前の値は `4ecfe1d0` で測った。

```bash
D=.claude/skills/_shared/design-by-type
S=.claude/skills/kaji-issue-design/SKILL.md
# M1: 1
grep -c 'cannot be reproduced must not' $D/bug.md
# M2a: 1
grep -c 'The guide sets the sections' $S
# M2b: 0
grep -c 'base for every type' $S
# M2c: 3
cat $D/*.md | grep -c '^## Required sections'
# M3: 1
grep -c 'Avoid mixing in refactoring' $D/bug.md
# M4: 1
grep -c 'consider splitting into stages' $D/refactor.md
# M5: 1
grep -cE 'Fowler|internal RFC' $D/refactor.md
# M6: 3
cat $D/*.md | grep -c '^## Common findings'
# M7: 9
cat $D/*.md | grep -cE '(Small|Medium|Large)\b'
# M8: 1
grep -c 'after-the-fact convenience' $D/bug.md
# M9: 3
cat $D/*.md | grep -cE '^#+ .*Affected documents'
# M10a: 7
cat $D/*.md | grep -cE '^#+ .*(Summary|Constraints and assumptions|References)'
# M10b: 5
cat $D/*.md | grep -cE 'easier to pass|3–10 lines|Bettenburg|kaji-i-doc-update|is dispatched from'
# 参考値: bug 110 行、feat 96 行、refactor 96 行、合計 13,746 バイト
wc -lc $D/*.md
```

`grep -c` は 0 件のとき終了コード 1 を返す。値だけを見る。

## インターフェース

公開インターフェースは変えない。対象は、判定、verdict marker、`kaji` の CLI、workflow YAML、種類と案内の対応（`SKILL.md` Step 1.5 の表）である。

### 入力

今と同じ。`SKILL.md` が、`type:` ラベルに応じて案内を 1 つ読む。

### 出力

今と同じ。設計書、Issue のコメント、判定。設計書に書く内容は「方針」4 のとおり保つ。

### 使用例

`/kaji-issue-design 766`、または `dev.yaml` の `design`。起動方法は変わらない。

### 内部の役割分担

| ファイル | 決めること |
|----------|------------|
| `SKILL.md` | どの種類にも共通の節（ひな形）、書き方の決まり、停止条件 |
| 案内 | その種類で足す節と、ひな形の節に書く内容の違い |
| repo の `test` 手順 | テストの大きさと、省いてよい条件 |

## 制約・前提条件

- skill は英語で書き、kaji 固有のコマンドや規約を足さない（`tests/test_project_procedures.py`）。
- `SKILL.md` で変えるのは、ひな形と案内の関係を示す記述だけ（②）。Step の番号、見出し、ひな形の中身は変えない。
- ①〜⑩ に当たらない記述は言い換えない。差分を項目ごとに確かめられるようにするためである。
- 新しい決まり、停止条件、差し戻しの動作は足さない。`kaji-issue-review-design` と `kaji-issue-review-ready` の観点、`docs/dev/workflow_completion_criteria.md` は変えない。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/_shared/design-by-type/feat.md` | ②・⑥・⑦・⑨・⑩ |
| `.claude/skills/_shared/design-by-type/bug.md` | ①〜③・⑥〜⑩ |
| `.claude/skills/_shared/design-by-type/refactor.md` | ②・④〜⑦・⑨・⑩ |
| `.claude/skills/kaji-issue-design/SKILL.md` | Step 1.5 の 78 行と、Step 2 の 152〜153 行の直後（②） |
| `CHANGELOG.md` | Unreleased の `Changed`。配布する skill の変更なので書く |

案内を指す記述は、`SKILL.md` 75〜76、`docs/dev/development_workflow`（日英）80、`tests/test_skill_migration.py` 20 のコメントだけである（`git grep design-by-type` で確かめた）。どれも変更後も正しいので、直さない。
案内の節の番号を指す記述はない。

## 方針

### 1. 食い違い ①〜⑤

| | 変更後に、担当がすること | 書く場所 |
|---|---|---|
| ① | 設計に進めるのは、再現できた bug か、実際の障害ログが OB を示し、EB を確かめる回帰テストを書ける bug。どちらでも番号付きの再現手順を書く。どちらでもなければ、今と同じく設計せず、Issue の本文に証拠を集めてからやり直す | `bug.md` Steps to reproduce |
| ② | どの種類でも `SKILL.md` のひな形を土台にする。制約・前提条件と重要判断 provenance も、種類によらず書く。案内からは、その種類で足す節と内容を取る | `SKILL.md` Step 1.5 と 2、3 つの案内の冒頭 |
| ③ | refactoring を混ぜない | `bug.md` Approach |
| ④ | Issue の範囲で設計する。目的や完了条件が変わる分割は、`SKILL.md` Step 1.55 に従う。範囲の中で変更する順序は、今と同じく「方針」に書く | `refactor.md` Change scope |
| ⑤ | 根拠の挙げ方は、`SKILL.md` の「Accessibility rule for primary sources」だけに従う | `refactor.md` の References を削る |

### 2. 重複と不要な説明 ⑥〜⑩

そのままの形で残すのは、`bug.md` 98 の 1 件だけである。

| | 削るもの | 残すものと、その場所 |
|---|---|---|
| ⑥ | 3 つの Common findings（`feat.md` 86〜92、`bug.md` 105〜110、`refactor.md` 91〜96） | feat: 出力の型と単位。`feat.md` 88 だけが求めていたので、Interface の Output に書く。ほかはなし |
| ⑦ | `feat.md` 60〜69、`bug.md` 84〜89、`refactor.md` 68〜69 と、77 の「Large」の指定 | feat: インターフェースと use case の両方を確かめる。bug: 再現テストが 1 つ以上要る（73〜74、91〜92）。refactor: 67 の 1 文目と 71〜76 をそのまま残す（カバレッジの測定、足りないときに先に足すテスト、同じ入力と同じ出力の確認、足りるときの根拠）。性能の改善では変更前後の測定を比べる |
| ⑧ | `bug.md` 76〜82 の条件の本文 | 代えられること、回帰テストは省けないこと、正本へのリンク |
| ⑨ | `feat.md` 71〜79、`refactor.md` 79〜84 | `bug.md` 96〜97（OB を正しい動作として書いている文書を直す）と **98（CHANGELOG）** |
| ⑩ | 「3.」の表 | 「4.」の表 |

**`bug.md` 98 を残す理由**: ひな形の「影響ドキュメント」の表に CHANGELOG の行はない。skill と `docs/dev/` で、bug の修正を CHANGELOG に書くよう求めるのもこの行だけである。
#760 は、この行があることを理由に、実装の案内から同じ内容を削った。ここで削ると決まりそのものが消える。

⑧ のリンク先は `docs/dev/workflow_completion_criteria.md` § Items to check additionally per type とする。`implement-by-type/bug.md` と同じリンクで、導入先でも書き換えられて届く。

### 3. ⑩ で削る記述と理由

| 元の記述 | 理由 |
|----------|------|
| `feat.md` 4、94〜96: 呼び出し元、docs の扱い | `SKILL.md` Step 1.5 の表にある |
| `feat.md` 9〜14: feat の性質 | 11 は一般的な説明。13 は、案内が足す節だけを書くようになれば要らない。14 は use case の節（27〜28）にある |
| `feat.md` 20〜23、`bug.md` 18〜22、`refactor.md` 16〜20: 概要 | ひな形の「概要」。bug の「何が期待と違うか」は OB と EB に書く |
| `feat.md` 30: 「レビューに通りやすくなる」 | 書く理由にならない。代案と選ばなかった理由を書くことは、任意のまま残す |
| `feat.md` 38: 「3〜10 行」 | 行数で縛らない。使用例を書くことは残す |
| `feat.md` 42〜46: 制約 | ひな形の「制約・前提条件」（技術と業務の制約、依存）に含まれる |
| `feat.md` 52〜55: 方針 | ひな形の「方針」と、`SKILL.md` 43 の Minimal How |
| `feat.md` 81〜84: 参照情報 | ひな形の表と、`SKILL.md` 44 の Primary Sources |
| `bug.md` 8〜14: bug の性質 | 10〜11 は 24〜31、12 は 57、13〜14 は「再現手順」の節と同じ内容 |
| `bug.md` 33〜34: Bettenburg ほか | 分けて書く理由の一般的な説明。OB・EB・再現手順を分けることは残る |
| `bug.md` 100〜103: 参照情報 | 103 はひな形の表。102（似た過去の Issue）は、必要なものが「根本原因」の「いつからか」（関係する PR）と「同じ原因の他の箇所」に入る。後の工程は使わない |
| `refactor.md` 11〜12: 性質 | 24〜30 の改善指標と、テスト戦略の節にある。10（外から見える動作を変えない）は残す |
| `refactor.md` 86〜89: 参照情報 | 88 は ⑤。89（既存コードの場所）はひな形の表にある |

⑨ で削る `refactor.md` 81（内部構造の判断があれば ADR を書く）は、ひな形の表の `docs/adr/` と `docs/ARCHITECTURE.md` の行で判断する。kaji での正本は `documentation_update_criteria.md`（ADR は「Important technology choices and policy decisions」、構成の変更は `ARCHITECTURE.md`）である。

⑥〜⑩ の対象ではない記述は、そのまま残す。主なものは次のとおり。

- 3 つの案内の 5〜7 行（feat は 6〜7 行）: 節の名前を英語で書いていることの断り。案内を読むときに要る
- `refactor.md` 24〜34、38〜46: 問題と改善指標の例、測定の項目。その種類でだけ求める内容である
- `refactor.md` 71〜76: 動作が変わらないことの確かめ方。⑦ の対象はテストの大きさの決め方で、これらの行は当たらない
- 「Change scope」: 3 つの案内にあるが、ひな形にはない。ひな形に移すと ② の範囲を超えるので、案内に残す

### 4. 設計書へ書く内容の対応

完了条件の一覧が、変更後にどこから分かるかを示す。太字は、後の工程が名前で参照する節である。

| 種類 | 内容 | 変更後の場所 |
|------|------|--------------|
| feat | use case | `feat.md` Background and purpose |
| feat | 入出力の型と単位、エラー時の動作 | `feat.md` **Interface** |
| feat | 使用例 | `feat.md` Interface の **Usage examples** と、ひな形 |
| bug | OB と EB とその根拠 | `bug.md` Background and purpose |
| bug | 再現手順 | `bug.md` **Steps to reproduce** |
| bug | 根本原因（なぜ誤りか、いつからか、同じ原因の他の箇所） | `bug.md` **Root cause** |
| bug | 再現テスト | `bug.md` Test strategy |
| refactor | 観察できる形の問題、改善指標 | `refactor.md` Background and purpose の Current problem、**Improvement metrics** |
| refactor | 変更前の測定のコマンド | `refactor.md` **Baseline measurement** |
| refactor | 公開インターフェースを変えない宣言、変えるときの移行の方法 | `refactor.md` Interface |
| refactor | 変更前後の構造と移行の順序 | `refactor.md` Approach |
| refactor | 動作が変わらないことの確かめ方 | `refactor.md` Test strategy |
| 共通 | 変更スコープ | 3 つの案内の **Change scope** |

### 5. 変更後の形

意味が変わりやすい箇所は次の形にする。同じ条件を保てば、語句は実装で調整してよい。

**`SKILL.md` Step 1.5 の 78 行**

```text
The guide says what the type adds to the template in Step 2: extra sections, and what to write in the sections of the
template.
```

**`SKILL.md` Step 2 の 153 行の直後**

```text
The template is the base for every type, including "Constraints and assumptions" and "Key decision provenance". Add the
sections and the contents that the guide of Step 1.5 gives.
```

**案内の構成**（見出しの番号は外す。順序はひな形が決め、番号を参照する記述はない）

```text
共通の冒頭   何の案内か（ひな形に足すことだけを書く）/ 出力言語と節の名前の断り
feat.md      Background and purpose / Interface / Change scope（足す節）/ Test strategy
bug.md       Background and purpose（OB・EB）/ Steps to reproduce（足す節）/ Root cause（足す節）/ Interface
             / Change scope（足す節）/ Approach / Test strategy / Affected documents
refactor.md  外から見える動作を変えないこと / Background and purpose / Baseline measurement（足す節）/ Interface
             / Change scope（足す節）/ Approach / Test strategy
```

足す節には、ひな形にない節だと分かる印（例: 見出しの `(added section)`）を付ける。

**`bug.md` Steps to reproduce の 44〜45 行**

```text
Write these steps in every case. Design a bug only when it has been reproduced, or when a real-world failure log shows
the OB and a permanent regression test can verify the EB. Otherwise, gather the evidence in the Issue body, then start
again.
```

**`bug.md` Approach**

```text
- Prefer the least invasive fix (keep the impact local)
- Do not mix in refactoring
```

**`bug.md` Test strategy**（73〜74 と 91〜92 はそのまま残し、間を次にする）

```text
A real-world failure log that directly shows the OB can replace the evidence of the failure before the fix. The
conditions are in [workflow_completion_criteria.md § Items to check additionally per type](...). The regression test
itself still cannot be omitted.
```

**`refactor.md` Change scope**

```text
- State the affected files explicitly
- Design within the scope of the Issue. For a split that changes its purpose or Completion criteria, follow Step 1.55 of
  `kaji-issue-design`
```

**`refactor.md` Test strategy**

67 行の 1 文目と 71〜76 行は、一字も変えずに残す。カバレッジの測定、カバレッジが低い箇所に先にテストを足すこと、同じ入力に対する出力が変更前後で一致することを保証するテストを 1 つ以上置くことは、どれも今と同じく求める。今のテストで足りるときに、根拠を書いて足さずに済ませられることも変わらない。
変えるのは次の 2 か所だけである。

- 68〜69 行（`test` 規約への案内）を削る。`SKILL.md` の「Background knowledge to load」1 が、同じ `test` 手順を読むよう求めている
- 77 行から、テストの大きさの指定を外す

```text
- **For performance refactoring**: include a baseline vs. after benchmark
```

### 6. 進め方と戻し方

1. M1〜M10b を測り、値を残す。既存のテストが変更前に合格することを確かめる。
2. 案内、`SKILL.md`、`CHANGELOG.md` を直す。
3. 同じ計測とテストを実行し、`git diff` を「方針」1〜4 の表と 1 行ずつ突き合わせる。

実案件で設計書の抜けが見つかったら、表で該当する記述を特定し、その記述だけを戻す。

### 7. 表にない食い違い

新しい手順が要るもの、または Issue の表にない食い違いで、この Issue で直すべきものは見つからなかった。次の 1 件は、今の記述のまま残す。

- 代案の検討: `feat.md` 29 は書くことを任意とし、`kaji-issue-review-design` の feat の観点は「alternatives were considered」を見る。観点は検討したかを問うもので、書くことを必須とはしていないため、両立する。Issue の ⑩ も任意のまま残すと決めている

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 次に設計の案内を整理すること | #710 の段階 4 の順に進める | 人の決定: Issue「重要判断」1 つ目（保守者の指示、2026-12-26） | 対象を Issue の「対象スコープ」に限る |
| 食い違いをどちらに合わせるか | 正本がすでに求めている側 | AI の仮定（Issue「重要判断」2 つ目。後から変えられる）。根拠: 動作の統一に限る。確認: `review-design`、`review-code` | 「方針」1 の表 |
| 実際の障害ログで代える決まり | 内容を変えない | #211（Issue「重要判断」3 つ目） | 条件の本文は正本だけに置き、案内はリンクにする |
| 実案件 5 件の確認を待たないこと | 待たない。問題が出たら記述の単位で戻す | 待たないことは人の決定（同 4 つ目、2026-12-26）。戻し方は AI の仮定 | 「方針」6 |
| ① の、設計に進める条件の書き方 | 「再現できた」か「障害ログがあり、回帰テストを書ける」のどちらか | Issue の ① と、`kaji-issue-review-ready` の観点 10 の (a)・(b) | 進めないときにすることは変えない |
| `bug.md` 98 を残すこと | 残す | AI の仮定。根拠: ひな形と重なっておらず、ほかに同じ決まりがない。Issue の完了条件は、理由を書いて残すことを認めている。確認: `review-design` | 「方針」2 |
| 「Change scope」の置き場所 | 3 つの案内に残す | AI の仮定。根拠: `SKILL.md` で変える範囲は、ひな形と案内の関係の記述に限られる。確認: `review-design` | 「方針」3 |
| 恒久テストを足さないこと | 足さない | AI の仮定。根拠: テスト規約の 4 条件。確認: `review-design` | 「テスト戦略」 |

未決の one-way door はない。公開インターフェースと永続データは変わらず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill の文章だけ）。`kaji_harness/` の処理もテストも変えない。

### 既存のテストで確かめられること（安全網）

変更の前後で同じテストを実行し、どちらも合格することを確かめる。

- `test_skill_migration.py`、`test_skill_placeholders.py`、`test_skill_language.py`、`test_skill_tmp_paths.py`: 案内を含む skill 全体の書き方
- `test_project_procedures.py`: kaji 固有の手順が入っていないこと
- `test_skill_design_contract.py`、`test_skill_implement_contract.py`、`test_skill_pre_handoff_review.py`、`test_skill_rebuttal.py`、`test_skill_read_verdicts_contract.py`: `SKILL.md` のほかの契約
- `test_distribution_medium.py`: 導入先でリンクが切れないこと

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、全テスト |
| `make verify-docs` | 案内に足したものを含め、リンクと anchor が切れていない（対象に `.claude/skills/` を含む） |
| M1〜M10b の再計測 | 「改善指標」の変更後の値になる |
| `git diff` と「方針」1〜3 の表の突き合わせ | 消えた決まりに理由があり、対象でない記述が変わっていない |
| ①〜⑤ の読み合わせ | `SKILL.md` と案内を続けて読み、することが 1 つに決まる |
| 「方針」4 の表と変更後の案内の突き合わせ | 種類ごとに書く内容と、名前で参照される節がすべて残っている。`workflow_completion_criteria.md` の種類別の表の `kaji-issue-design` の行も満たす |

### 恒久テストを追加しない理由

テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. リンク切れ、配布の漏れ、kaji 固有の手順の混入は、既存のテストと上の検証で見つかる。
3. 残るのは文章の意味である。語句を固定するテストは言い換えで落ちるだけで、担当がどう動くかは分からない。
4. 代わりに、上の突き合わせの結果を実装完了報告に残し、`review-code` が同じ表で確かめる。

Small、Medium、Large のどれも足さない。実際の動きは、Issue の「ワークフロー完了後の確認項目」で実案件 5 件を使って見る。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `CHANGELOG.md` | あり | 配布している skill の変更 |
| `docs/dev/development_workflow` | なし | 種類と案内の対応と、各案内の一言の説明（使用例、OB/EB と根本原因、計測と改善指標）は、変更後も正しい |
| `docs/dev/workflow_completion_criteria` | なし | 正本として指す側で、内容は変わらない |
| `docs/dev/skill-authoring` | なし | 規約に合わせる側の変更 |
| `docs/reference/`、`docs/cli-guides/`、`docs/adr/`、`docs/ARCHITECTURE.md` | なし | 規約、CLI、技術選定、構成は変わらない |
| `AGENTS.md` | なし | skill の名前と役割は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #766 | https://github.com/apokamo/kaji/issues/766 | ①〜⑩、合わせる先、残すもの、完了条件、対象範囲の正本 |
| 親 Issue #710「段階 4」 | https://github.com/apokamo/kaji/issues/710 | 「動作を決める条件と証跡は残す」「行数を条件にしない」 |
| 変更前の案内 | `.claude/skills/_shared/design-by-type/` の 3 ファイル（`4ecfe1d0`） | 各表の「元の記述」 |
| 設計の共通の手順 | `.claude/skills/kaji-issue-design/SKILL.md`（`4ecfe1d0`） | 43:「Implementation details as approach only」。49〜57: 有料の資料は「quote the relevant part」、社内限定は「Not allowed」。78:「The guide sets the sections, required items, and test strategy」。182 と 190: 制約と provenance の節。200〜201: 省く理由は「along the 4 conditions of the repository's `test` conventions」 |
| 着手前レビューの観点 10 | `.claude/skills/kaji-issue-review-ready/SKILL.md` 134〜142 | (b)「admissible even without a Red→Green log」。「Do not loosen the downstream requirements of design (numbered reproduction steps)」 |
| 設計レビューの観点 | `.claude/skills/kaji-issue-review-design/SKILL.md` Step 1.5・Step 2 | provenance の 4 要素がなければ `RETRY`。種類別の追加の観点（usage examples、OB/EB、baseline measurement command など）が、削る Common findings と重なる |
| 混在の禁止 | `.claude/skills/kaji-issue-review-code/SKILL.md` 観点 F、`.claude/skills/_shared/implement-by-type/bug.md` Step B2 | F:「feat/refactor in bug」を混ぜない。B2:「no refactoring mixed in」 |
| 範囲の変更の扱い | `.claude/skills/_shared/critical-decision-checklist.md` 75 | 後から変えにくい判断の例:「Scope changes that change the Issue's purpose or Completion criteria」 |
| 実装の案内が参照する節 | `.claude/skills/_shared/implement-by-type/` の 3 ファイル、`.claude/skills/kaji-issue-implement/SKILL.md` 132 | 「Steps to reproduce」「Root cause」「Baseline measurement」「Improvement metrics」「Interface」「Usage examples」「Change scope」を名前で読む |
| 種類別の証跡と、実際の障害ログで代える条件 | `docs/dev/workflow_completion_criteria.md` § Items to check additionally per type | 「OB / EB / steps to reproduce / root cause are included in the design document」。「this exception only substitutes for the pre-implementation Red log」 |
| 実装の案内の整理（#760）の設計 | `draft/design/issue-760-refactor-skills.md`「方針」3 | `bug.md` の CHANGELOG の行を削る理由:「`design-by-type/bug.md` 98 が設計の『影響ドキュメント』に入れるよう求め」 |
| #211 | https://github.com/apokamo/kaji/issues/211 | 「この例外は実装前 Red ログの代替に限る」 |
| テスト規約 | `docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only changes | 恒久テストを足さない 4 条件 |
| 文書の更新の基準 | `docs/dev/documentation_update_criteria.md` § Guide to documents to update | ADR と `ARCHITECTURE.md` の更新のきっかけ |

# [設計] Pre-Handoff Review を設計書との照合だけに絞る

Issue: #711（親: #710 段階 1）

## 概要

`kaji-issue-implement` Step 8.5 の Pre-Handoff Review を、設計書の項目と実装・テストの照合 1 回だけにする。
subagent `kaji-code-reviewer` を廃止し、照合が残した不足の理由は `kaji-issue-review-code` が確かめる。

## 背景・目的

**ユースケース**: kaji の利用者として、実装の引き渡し前に、設計書に書いた項目の抜けだけを 1 回確かめてほしい。
後のレビューと同じ確認を重ねたり、確認の進め方の細則を読ませたりしなくて済むようにしたいからである。

現状の Pre-Handoff Review は、4 観点（設計との整合、テストの証跡、範囲の混在、自動 close）、subagent と自己確認の切り替え、
最大 3 回の繰り返しを持つ。Issue の集計（55 Issue、81 回）では、次のことが分かっている。

- 不足が見つかった 15 件の観点は、設計との整合 10 件とテストの証跡 6 件（1 件は両方）だった。残る 2 観点だけを理由にした差し戻しはない。
- subagent は 81 回のうち 22 回で判定を返せなかった。
- 直した後の再確認 17 回はすべて `Yes` で、繰り返しの上限は一度も働いていない。

3 回目の比較で、絞った文面が、実行前に固定した採用の条件を満たした（[結果](https://github.com/apokamo/kaji/issues/711#issuecomment-8039356611)）。

### 代替案と不採用の理由

| 案 | 判断 |
|----|------|
| 現状のまま残す | 不採用。働いていない観点・切り替え・繰り返しの指示が残る |
| Pre-Handoff Review を外し、独立レビューだけにする | 不採用（保守者の承認）。2 回の比較で、中の不備 7 件のうち 5 件を、独立レビューのどちらのモデルも Must Fix にしなかった。5 件とも Pre-Handoff Review が見つけたものである |
| 外して、照合の文を `kaji-issue-review-code` に加える | 不採用。2 回目の比較で試し、加えた文が原因と読める過剰な Must Fix が 1 件出て、保留になった |
| subagent を残して照合だけをさせる | 不採用。判定を返せない問題と、入力契約・切り替えの手順が残る。第三者の視点は `kaji-issue-review-code` が担う |
| **絞って、実装した session が照合する** | 採用 |

## インターフェース

ここでのインターフェースは、skill の間で受け渡すコメントの書式と、それを読む側の判定である。

### 入力

| 利用者 | 読むもの |
|--------|----------|
| `kaji-issue-implement` Step 8.5 | 承認済み設計書のインターフェース・エラー処理・テスト戦略、`git diff [git_remote]/[default_branch]...HEAD`、差分が触れるコード。Step 7 の出力や baseline は入力にしない |
| `kaji-issue-review-code` Step 1.4（無変更） | 見出し `## Pre-Handoff Review` と `- **Route**:` 行（既存コメントの `- **経路**:` も読む） |
| `kaji-issue-review-code` Step 2（追加分） | 最新の Pre-Handoff Review コメントのうち、直さずに残した不足の行 |

### 出力

Step 8.5 は、verdict marker を付けないコメントを 1 件投稿する。

| 部分 | 内容 |
|------|------|
| 見出しと `- **Route**: self-check` | 機械照合トークン。値は `self-check` だけになる |
| `- **Target commit**:` | 不足を直した場合は、`--amend` した後の SHA |
| Gaps の表 | 設計書の項目、不足、結果（直した場所、または残した理由の条件・証跡・残るリスク）。不足がなければ「なし」 |
| Items met | 満たした項目と、その根拠（`file:line` かテスト名） |

`Yes` / `No` / `With fixes` の自己評価、`PHR_COUNT` による回数の管理、`Agent` 行は廃止する。
workflow の verdict、`BACK_IMPLEMENT` の遷移、workflow YAML、CLI は変えない。

### 使用例

`kaji-issue-implement` が投稿するコメント（出力言語が `ja` の場合）:

```markdown
## Pre-Handoff Review

- **Route**: self-check
- **対象 commit**: 0123abc

### 不足

| 設計書の項目 | 不足 | 結果 |
|---|---|---|
| 設定ファイルがない場合のテスト（テスト戦略 / Medium） | 対応するテストがない | 直した: `tests/test_x.py::test_missing_config` |
| 旧書式の警告文（エラー処理） | 設計書の文言を出していない | 残した: 条件 3。証跡: Issue の決定事項 2 と矛盾する。残るリスク: 設計書の記述が古いまま残る |

### 満たした項目

- exit 2 を返す（エラー処理）: `kaji_harness/x.py:42`、`tests/test_x.py::test_exit_code`
```

`kaji-issue-review-code` は、2 行目の理由を `_shared/rebuttal.md` § 4 の観点で判断し、妥当なら閉じ、妥当でなければ Must Fix にする。

### エラーと例外的な状態

| 状態 | 扱い |
|------|------|
| 不足を直した後、Step 7 の品質検査に失敗した | 引き渡さない。既存の Step 7 の規則どおり、通るまで直す |
| 不足を直せず、残す 4 条件にも当たらない | `PASS` で引き渡さない。`kaji-issue-implement` の既存の verdict 表に従う（設計の問題なら `BACK`） |
| 期限が近い | 既存の Step 1.5 の checkpoint に従う。Step 8.5 の境界の確認は残る |
| コメントがない、または経路の行がない | Step 1.4 が `BACK_IMPLEMENT` を返す（無変更） |
| 残した理由が妥当でない、または条件・証跡・残るリスクのどれかが欠けている | `kaji-issue-review-code` が Must Fix にし、残件表に載せる（`RETRY`） |
| 残した不足がない、または以前の書式のコメント | `kaji-issue-review-code` は、追加の文によって何も求めない |
| 導入済みの repo に古い subagent 定義がある | `kaji update` が、未編集なら削除し、編集済みなら `edited` の衝突として何も書かずに exit 1 で止まる（既存の動作） |

## 制約・前提条件

- 照合の文面は Issue「絞った後の文面」を正本とし、`references/pre-handoff-review.md` にそのまま置く。比較した内容と意味が変わる変更をしない。
- `kaji-issue-review-code` は、Issue「残した不足を確かめる文」の追加だけを行う。Step 1.4、Step 1.5、ほかの判定基準、報告のひな形は変えない。
  Step 1.4 の説明文に残る `subagent / self-check` の語も、スコープ境界に従って残す。
- `_shared/rebuttal.md`、`_shared/review-proportionality.md`、`kaji-issue-design` Step 2.6、`kaji-issue-implement` Step 7 の gate の中身は変えない。
- 以前の書式のコメントを読み分ける処理は加えない（ADR 008 決定 1）。残した不足の行がないので、何も求めないという結果になるだけである。
- skill は英語で書く。機械照合トークンは訳さない（`_shared/output-language.md` § 4）。
- 配布物の参照検査がある。削除する agent のパスを、同梱する文書に残さない。
- MIT ライセンスの出典表示は、`kaji-code-reviewer.md` の削除とともに消える。新しい照合の文面はその派生ではない。
  派生である `kaji-incident-reviewer.md` の出典表示は残す。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/kaji-issue-implement/references/pre-handoff-review.md` | 全文を Issue の文面に置き換える |
| `.claude/skills/kaji-issue-implement/SKILL.md` | Step 7 の言及、Step 8.5、Step 9 |
| `.claude/skills/kaji-issue-implement/templates/implement-report.md` | 「Pre-Handoff Review result」の項目 |
| `.claude/skills/kaji-issue-review-code/SKILL.md` | Step 2 に文を追加 |
| `.claude/agents/kaji-code-reviewer.md` | 削除 |
| `kaji_harness/distribution/allowlist.toml` | `[agents] include` から 1 行を削除 |
| `.claude/skills/kaji-incident-review/SKILL.md` | Step 3 の切り替えの説明を、この文書だけで読めるようにする |
| `.claude/agents/kaji-incident-reviewer.md` | 由来のコメント |
| `.claude/skills/kaji-issue-small-change-review/SKILL.md` | 「標準 dev の Pre-Handoff Review の観点をまとめた」という 1 文（事実と合わなくなる） |
| `.claude/skills/_shared/output-language.md` | § 4 の `## Pre-Handoff Review` の行。照合する場所は Step 1.4 だけになり、`pre-handoff-review.md` は書く側だと分かるようにする。トークンは変えない |
| `docs/`、`CHANGELOG.md` | 「影響ドキュメント」を参照 |
| `tests/` | 「テスト戦略」を参照 |

Issue「変更対象」の一覧にない `kaji-issue-small-change-review` の 1 文と `CHANGELOG.md` は、スコープ境界の「これらを参照する skill・docs」と、
利用者に見える変更の記録に当たるため含める。dev-small の判定は変えない。

## 方針

### 1. 照合の手順（`kaji-issue-implement`）

`references/pre-handoff-review.md` は、Issue の `<details>` 内のコードブロックの中身（51 行）と一致させる。実装時に差分がないことを確かめる。

`SKILL.md` は、次のように変える。

- **Step 7**: 出力を残す目的を Step 9 の証跡だけにする。gate の手順と条件は変えない。
- **Step 8.5**: 見出しと `MANDATORY` は残す。「commit の後に reference を初めて読み、照合を 1 回行い、不足を閉じ、コメントを 1 件投稿してから Step 9 に進む」とだけ書く。
  切り替え、rubric、繰り返し、自己評価の語は消す。手順の詳細は複製しない。
- **Step 9**: 不足を直した場合は、最後に実行した Step 7 の出力を貼ると明記する。直す前の出力が証跡になるのを防ぐ。

`templates/implement-report.md` の「Pre-Handoff Review result」は、`PHR_COUNT` と自己評価の代わりに、対象 commit、直した不足の件数、残した不足の件数、コメントへのリンクを書く。

処理の流れ:

1. Step 7 の gate を通し、Step 8 で commit する。
2. Step 8.5 で、設計書の項目を 1 つずつ照合する。
3. 不足があれば直す。直したら gate をもう一度通し、`--amend` して、その不足が閉じたことだけを確かめる。
   4 条件のどれかに当たる不足だけは、理由を記録して残せる。
4. コメントを 1 件投稿し、Step 9 の報告に進む。

### 2. 残した不足の判断（`kaji-issue-review-code` Step 2）

共通観点 1「Consistency with the design」の末尾に、Issue の文を加える。続けて次の趣旨の 1 文を足し、完了条件の「何も求めない」を明示する。

```markdown
A comment that leaves no gap uncorrected, including one in the earlier format, asks for nothing here.
```

- 判断の対象は最新のコメントだけにする。`implement` に戻るたびに全項目を照合し直すので、最新のコメントが現在の状態を表す。
- 結果の区分は `_shared/rebuttal.md` § 4 の語を使う。妥当な反論は `Rebuttal accepted / finding withdrawn` で、同じ点を Must Fix にしない。
- 報告のひな形は変えない。判断の結果は Summary に、妥当でないものは Findings と残件表にも書く。

### 3. subagent の廃止と、残る参照

- 定義ファイルと配布の許可リストの行を同時に消す。`kaji update` のコードは変えない。古い定義は「記録あり・新しい配布物になし」に分類され、
  既存の表（未編集は削除、編集済みは衝突）で扱われる。
- `kaji-incident-review` Step 3 には、廃止する文書が持っていた切り替えの条件を書き写す。動作は変えない。
  - 条件は Agent tool での起動を試した結果だけで、環境変数や agent の種類では分けない。
  - 応答を得られたら Route A。tool がない、起動に失敗する、定義が読み込まれないときは Route B。
  - 時間切れなどで成否を決められないときも、安全側として Route B。
- `kaji-incident-reviewer.md` のコメントは、廃止した定義の名前を現存するもののように書かず、superpowers の code-reviewer から実行型に組み直したと書く。

### 4. 確認する場所の一覧（docs）

`docs/dev/development_workflow.md` の「Pre-Handoff Review」節（日本語版とも）に、次の対応を書く。見出しの anchor は変えない。

| 確認すること | 場所 |
|--------------|------|
| 設計書の項目と実装・テストの照合 | `kaji-issue-implement` Step 8.5。残した不足の理由は `kaji-issue-review-code` Step 2 |
| 範囲の混在 | `kaji-issue-review-code` の観点 F |
| テストの証跡と品質検査 | `kaji-issue-implement` Step 7（commit 前の gate）、`kaji-issue-review-code` Step 1.5 と共通観点 4、`kaji-i-dev-final-check` |
| 自動 close の表現 | `shared_skill_rules.md` の回避規約と、同文書「push / push 後の検証」。各 skill はコメントを書くときに規約に従う |

自動 close の検査は、いまも `shared_skill_rules.md` に push 前の手順として定められている。新しい検査は加えない。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| Pre-Handoff Review を外すか | 外さず、設計書との照合だけに絞る | 人の決定: Issue「重要判断」1 行目（保守者の承認、2026-12-25） | 変更スコープと docs の対応表 |
| 採用の条件: 比較の方針 | 過去の Issue 3〜5 件で新旧を比べ、重大な見落としが 0 件の場合だけ採用する | 人の決定: [#710](https://github.com/apokamo/kaji/issues/710)「重要判断」の「採用の条件」（保守者の承認、2026-12-24）。#711「重要判断」2 行目も同じ承認を引く | 確認結果: 5 件を比べ、重大 3/3 を挙げた（[3 回目の比較](https://github.com/apokamo/kaji/issues/711#issuecomment-8039356611)）。条件を満たしたので採用する |
| 採用の条件: 事例、中の件数、過剰の扱い | 対象の 5 事例と不足の重さ。中 5 件のうち 3 件以上を挙げる。E4〜E8 を不足に数えない。過剰は 1 事例平均 1 件以下 | AI の仮定（#711「重要判断」2 行目に明記）。根拠: #711「採用前の比較」。比較の実行前に固定した | 確認結果: 中 3/5、E4〜E8 は 0 件、過剰は最も厳しく数えて平均 0.8 件（[3 回目の比較](https://github.com/apokamo/kaji/issues/711#issuecomment-8039356611)）。過剰を 3 者で判定する方法は、`opus` の結果を読んだ後に AI が決めた。最も厳しい数え方でも条件を満たすので、採否には影響しない |
| 採否を決めるモデル | `implement` を実際に担当している `opus` の結果だけで決める | 保守者の指摘を AI が条件の形にした（#710「重要判断」の「比較の対象にするモデルと、過剰な指摘の扱い」、2026-12-25）。経緯: [モデルの訂正](https://github.com/apokamo/kaji/issues/711#issuecomment-8038702481) | 確認結果: 出力を読む前に訂正した。`gpt-6.1-sol` の結果は参考として記録されている |
| 採用した文面の扱い | Issue の文面を一字一句そのまま置く | #711「絞った後の文面」。比較した内容と意味が変わる変更をしないと定めている | 実装時に差分がないことを確かめる |
| 不足を残せる条件 | `_shared/rebuttal.md` § 2 の 4 条件だけ。条件・証跡・残るリスクを記録する | 人の決定: [範囲の変更](https://github.com/apokamo/kaji/issues/711#issuecomment-8039573676)（2026-12-25）。効果は比較で未確認 | エラー表に、どちらにも当たらない場合の扱いを書いた |
| `kaji-issue-review-code` を変えるか | 残した不足の理由を確かめる文だけを加える | 人の決定: 同上 | 置く場所を共通観点 1 の末尾にした。以前の書式では何も求めないと明示した |
| subagent を残すか | 廃止する | Issue に記載された AI の仮定（見直しは保守者の承認）。根拠は 81 回中 22 回の打ち切り。Git から戻せる。確認: 完了後の実案件 5 件 | 許可リストと参照の整理。`kaji update` は既存の分類を使う |
| 判断の結果を報告のどこに書くか | Summary | AI の仮定。ひな形を変えない範囲で、完了後の集計で探しやすい場所にした。確認: `review-design` / `review-code` | 追加する文の `in the report` を、この場所と読めるようにする |
| `python-starter` の案内から subagent を消す時期 | この変更で消す | AI の仮定。Issue の変更対象に含まれる。#669 でも、starter の同期より先に案内を更新した。確認: `review-code` | starter の実物は次の starter 同期で追随する |
| `kaji-issue-small-change-review` の 1 文と CHANGELOG を含めるか | 含める | AI の仮定。スコープ境界の「これらを参照する skill・docs」の具体化。確認: `review-design` | 判定に影響しない文だけを直す |

未決の一方向の判断はない。公開 CLI、verdict、永続データの形式は変えない。

## テスト戦略

### 変更タイプ

skill・agent 定義・docs の文章の変更と、配布物の構成（許可リスト）の変更。`kaji_harness/` の Python の処理は変えない。
ただし、skill 間の機械照合と配布物の構成は、壊れると利用者に影響し、再発しうる。この 2 つは恒久テストで守る。

### 恒久テスト

#### Small テスト

- `tests/test_skill_language.py`: subagent への言語の受け渡しのテストを、`pre-handoff-review.md` が出力言語の規則を参照し、
  2 つの機械照合トークンを原文のまま残すよう書いていることの検査に置き換える。
- `tests/test_skill_issue_start_base.py`: 削除する agent の差分範囲のテストを外す。`pre-handoff-review.md` が
  `[git_remote]/[default_branch]` を基点にすることの検査は残る。
- `tests/test_kaji_update.py`: `.claude/agents/kaji-code-reviewer.md` を管理領域とみなす行を残し、廃止した定義の例だと分かるようにする。
  導入済みの manifest がこのパスを記録しているため、管理領域から外れると `kaji update` が manifest の異常で止まる。現在の配布物の例も加える。
- `classify_entry` の「記録あり・新しい配布物になし」の 3 行（未編集は削除、なしは変更なし、編集済みは衝突）は、既存のテストが守る。

#### Medium テスト

- **新しい skill 契約テスト**（ファイルを読む）:
  - `kaji-issue-review-code` Step 2 が、残した不足の理由を `_shared/rebuttal.md` § 4 で判断し、妥当でないか記録が欠けていれば Must Fix にし、
    残した不足がないコメントと以前の書式では何も求めない、と書いている。
  - `pre-handoff-review.md` が、残す条件に `_shared/rebuttal.md` § 2 を参照し、結果で判断すること・設計書が求めないものを足さないことを書いている。
  - `kaji-issue-implement` と `pre-handoff-review.md` に、廃止した仕組み（`kaji-code-reviewer`、`PHR_COUNT`、`With fixes`）が残っていない。
  - `kaji-incident-review` Step 3 が、`kaji-issue-implement` の文書を参照せず、Route B に切り替える条件をすべて書いている。
- **配布物**: 実 repo から作る配布計画に、`kaji-code-reviewer.md` が含まれず、`kaji-incident-reviewer.md` が含まれる。
- **`kaji update`**（`tests/test_kaji_update_medium.py` の旧配布物に、廃止した agent 定義を加える）:
  - 未編集なら、適用後にファイルが消え、利用者のファイルは変わらない。
  - 編集済みなら、`edited` の衝突として exit 1 になり、ツリー全体が変わらない。

#### Large テスト（`large_local`。subprocess で実際の bash を動かす）

- `tests/test_skill_route_markers.py`:
  - `pre-handoff-review.md` の記録の書式をそのまま投稿した場合に、変更していない Step 1.4 の bash で、見出しと経路の行がどちらも 1 件になる（既存のテストが新しい書式を読む）。
  - 以前の書式（`- **経路**: subagent`、`- **Route**: subagent`）でも通る。既存の fixture を残す。新しい値 `self-check` を加える。
  - `PHR_COUNT` を両方の文書で数えるテストは、`kaji-issue-review-code` だけを対象にする。`pre-handoff-review.md` から集計がなくなるためである。
- 実際の GitHub API を使う新しいテストは足さない。API の呼び出しは変わらず、照合の入力は上のテストが `kaji issue view --comments` の出力の形で再現する。

LLM が照合を正しく行うかは、恒久テストでは確かめられない。根拠は採用前の比較で、実案件での効果は完了後の確認項目で見る。

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、workflow の検証、全テスト |
| `make verify-docs` | 削除した文書や anchor へのリンクが残っていない |
| `make verify-packaging` | sdist と wheel の中身が許可リストと一致する。一時的な venv を使い、共有の `.venv` を汚さない |
| Issue の文面と `pre-handoff-review.md` の差分 | 差分がない。一度きりの確認なので恒久テストにしない |
| `git grep -n 'kaji-code-reviewer'`（`draft/`・`CHANGELOG.md`・`tests/` を除く） | 0 件 |
| `git diff` で `kaji-issue-review-code/SKILL.md` を確認 | 追加した文以外の変更がない |

### 長時間 acceptance の配置

該当なし。入れ子の workflow や、外部の agent を使う受け入れは、この workflow の完了条件にない。
比較は実装前に終わっており、実案件での確認は「ワークフロー完了後の確認項目」にある。
最も長い検証は全テストで、直近の実測は 394 秒である。`implement` の timeout 6000 秒の 25%（1500 秒）を下回る。

## 影響ドキュメント

英語版と日本語版（`.ja.md`）がある文書は、両方を更新する。

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `docs/dev/development_workflow` | あり | フェーズの表と「Pre-Handoff Review」節。subagent、自己評価、`rubric の単一情報源` の説明を実装側から外し、「確認する場所の一覧」を加える。設計側の Self-Check の説明は残す。dev-small の観点の説明も直す |
| `docs/dev/workflow_guide` | あり | hand-off の説明から subagent の切り替えを外す。dev-small の「標準 dev の Pre-Handoff Review が見る Scope 混在・auto-close」を直す |
| `docs/dev/workflow_completion_criteria` | あり | `kaji-issue-implement` と `kaji-issue-review-code` の証跡の行 |
| `docs/dev/implement-quickref` | あり | 状況の表の「handoff 前 review」を照合の説明に合わせる。省略しないという規律は残す |
| `docs/dev/shared_skill_rules` | あり | subagent の出力についての段落を消す。回避規約と push 前の検証は残す |
| `docs/dev/skill-authoring` | 確認のみ | 機械照合トークンの一覧は、書式を変えないのでそのまま正しい |
| `docs/guides/python-starter` | あり | subagent 定義の 2 か所を消す |
| `CHANGELOG.md` | あり | Unreleased の `Changed` に、確認の範囲、subagent の廃止、編集済みの定義で `kaji update` が止まる場合の対処（`docs/guides/adopting-kaji.md`）を書く。CLI・設定・verdict の契約は変わらないので、BREAKING にはしない |
| `docs/guides/adopting-kaji.md` | なし | 廃止した資材の扱いと衝突の直し方は、すでに一般の規則として書かれている |
| `docs/adr/`、`docs/ARCHITECTURE.md`、`docs/reference/`、`docs/cli-guides/` | なし | 技術選定、モジュール構成、コーディング規約、CLI は変わらない |
| `AGENTS.md`、`README.md` | なし | subagent や Pre-Handoff Review の説明がない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| 親 Issue #710 本文 | https://github.com/apokamo/kaji/issues/710 | 「重要判断」: 「過去の Issue 3〜5 件の比較で重大な見落とし 0 件」を保守者が承認（2026-12-24） |
| Issue #711 本文 | https://github.com/apokamo/kaji/issues/711 | 絞った文面、残した不足を確かめる文、スコープ境界、完了条件の正本 |
| 3 回目の比較 | https://github.com/apokamo/kaji/issues/711#issuecomment-8039356611 | 重大 3/3、中 3/5、数えてはいけない違い 0 件。「絞った文面は、実行前に固定した条件をすべて満たした」 |
| 範囲の変更の承認 | https://github.com/apokamo/kaji/issues/711#issuecomment-8039573676 | 残せる条件と `kaji-issue-review-code` の文を加える決定。「今回加えた 2 点の効果は未確認」 |
| Prompting Claude Opus 5 | https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5 | 「If your prompt contains explicit verification instructions (…“use a subagent to verify”), remove them」。subagent と重複した確認を外す方向の根拠。一般的な推奨なので、採否は上の比較で決めた |
| 反論の規則 | `.claude/skills/_shared/rebuttal.md` § 2・§ 4 | 反論できる 4 条件と、論理・技術・トレードオフの 3 観点。「Preference or lack of time is not a rebuttal.」 |
| 条件 4 の比較 | `.claude/skills/_shared/review-proportionality.md` § 4 | 利益、保守の費用と新しい故障、残るリスクの 3 項目を比べる |
| 現在の照合 | `.claude/skills/kaji-issue-review-code/SKILL.md` Step 1.4 | `grep -c '^## Pre-Handoff Review$'` と `grep -cE '^- \*\*(Route\|経路)\*\*:'` が 1 件以上なら次に進む |
| 現在の手順 | `.claude/skills/kaji-issue-implement/references/pre-handoff-review.md` Step 8.5.1・8.5.2 | incident 側へ書き写す切り替えの条件。成否を決められないときは「fall to the safe side and run Route B」 |
| `kaji update` の分類 | `kaji_harness/repo_init/update.py` `classify_entry`、`docs/guides/adopting-kaji.md` § Resolving update conflicts | 記録あり・配布なし: 未編集は `REMOVE`、編集済みは `CONFLICT / EDITED`。衝突が 1 件でもあれば「writes nothing and exits 1」 |
| 配布の許可リスト | `kaji_harness/distribution/allowlist.toml` `[agents]` | 「Every .claude/agents/*.md must be in include or exclude.」ファイルと行を同時に消す必要がある |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義。恒久テストは「continuously protect behavior that affects users」場合に加える |
| 破壊的変更の規則 | `docs/adr/008-no-backward-compat-layer.md` | 破壊的変更は CHANGELOG の BREAKING で示す。今回は契約を変えないので該当しない |

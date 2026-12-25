# [設計] 設計の Self-Check を外し、設計の確認を独立レビューにまとめる

Issue: #736（親: #710 段階 1）

## 概要

`kaji-issue-design` Step 2.6 の Self-Check と、その結果を Issue コメントに貼る節を削除する。
設計書の良し悪しは `kaji-issue-review-design` だけが判定する。設計の step には、判定の基準がどこにあるかを示す 1 行を残す。

## 背景・目的

**ユースケース**: kaji の利用者として、設計の step には設計書を書くことに集中させ、設計の判定は独立レビューの 1 か所で受けたい。
同じ基準での採点が 2 回続き、1 回目の結果が次の判定の参考にならないからである。

Issue の集計（2026-10-01 以降の 66 Issue）では、次のことが分かっている。

- Self-Check の記録 64 件はすべて `Yes`（引き渡せる）で、⚠️ と ❌ は 1 件もない。そのうち 52 件が、直後の `review-design` で `RETRY` になった。
- Self-Check は `kaji-issue-review-design` の基準をそのまま読んで採点する。直後に、独立レビューが同じ基準を使う。

事前の比較では、独立レビューが重大な抜け 3 件のうち 1 件（K3）を落とした（[結果](https://github.com/apokamo/kaji/issues/736#issuecomment-8052968823)）。
保守者はこの結果を受けて採用の決め方を変え、削除を決めた。効果は merge 後の実案件 5 件で確かめ、問題があれば戻す。

### 代替案と不採用の理由

| 案 | 判断 |
|----|------|
| 現状のまま残す | 不採用（保守者の決定）。記録が判定を予告せず、同じ基準の採点が重なる |
| 「書き終えたら基準で一度読み直す」という短い指示に替える | 不採用（保守者の決定）。公式の推奨は、再確認の指示も避けるよう勧めている |
| 実物との照合だけに絞って残す | 不採用。比較で落とした中 4 件のうち、この種類は 2 件（K4・K7）で偏りがなく、Issue が定めた「絞る案」の条件に当たらない |
| 基準への案内も含めてすべて消す | 不採用。実行記録 33 件のうち 25 件が、書き始める前にこの基準を読んでいた。基準を読まずに書いてよいかは確かめていない |
| **採点と報告を消し、基準への案内を 1 行残す** | 採用 |

## インターフェース

ここでのインターフェースは、`kaji-issue-design` が読むものと、投稿するコメントの構成である。

### 入力

| 項目 | 変更前 | 変更後 |
|------|--------|--------|
| 設計を始める前に読むもの（「Background knowledge to load」） | 開発手順、重要判断のチェックリスト | 左の 2 つに加え、`kaji-issue-review-design/SKILL.md` の Step 1.5 と Step 2（設計書を判定する基準） |
| 設計書を書いた後に読むもの | 同じ基準を採点のために読む（Step 2.6） | なし |

context 変数、引数、workflow YAML は変えない。

### 出力

| 項目 | 変更 |
|------|------|
| 設計書（`draft/design/issue-*.md`）の雛形 | なし |
| 設計完了コメントの `### Self-Check result (design pre-handoff)` の節 | 削除 |
| 同コメントのほかの節（成果物、要点、重要判断、テスト戦略、完了条件の段階確認、次の step） | なし |
| 1 行目の `<!-- kaji-verdict: step=design status=PASS -->` と、verdict（`PASS` / `ABORT`） | なし |

### 使用例

設計の完了コメントは、出力言語が `ja` の場合、次の構成になる。

```markdown
<!-- kaji-verdict: step=design status=PASS -->
## 設計書を作成しました

### 成果物
### 設計の要点
### 重要判断 provenance
### テスト戦略
### 完了条件の段階確認
### 次の step
```

### エラーと例外的な状態

| 状態 | 扱い |
|------|------|
| 設計の途中で、未決の one-way door に気づいた | `ABORT`。Step 1.55、Step 2.5 の 2（one-way door を自分で解釈していないか）、「Criteria for choosing the status」の (a) が残るので、止まる条件は変わらない |
| 必要な節や、完了条件が求める項目が足りない | Step 2.5 が残るので、今と同じように commit の前に補う |
| 設計書に抜けが残ったまま引き渡された | `review-design` が `RETRY` を返し、`fix-design` で直す（既存の遷移） |
| `BACK` で設計に戻った | Step 1.6 / 1.7 は変えない。Step 1.7 は今も Self-Check を通らない |
| 過去の設計完了コメントに Self-Check の節がある | 何もしない。この記録を読む skill とコードはない |
| 導入済みの repo で、`kaji-issue-design/SKILL.md` を編集している | `kaji update` の既存の `edited` の衝突として扱われる。新しい処理は加えない |

## 制約・前提条件

- `kaji-issue-review-design` の基準、判定、報告の書式は変えない（スコープ境界）。
- `kaji-issue-design` の Step 1.55、Step 1.6、Step 1.7、Step 2（雛形）、Step 2.5、Step 3 は変えない。Step 番号も振り直さない（Step 2.5 の次は Step 3 になる）。
- 実装側の Pre-Handoff Review は変えない。機械照合トークンの `## Pre-Handoff Review` と `- **Route**: self-check` は実装側のもので、そのまま残す。
- `docs/dev/development_workflow` の見出し `## Pre-Handoff Review` は変えない。`workflow_guide` と `CHANGELOG.md` がこの節を指している。
- 案内の行は「判定に使う基準の場所」だけを述べる。採点、読み直し、報告を求める語を加えない。
- `kaji-issue-design` を使う workflow は `.kaji/wf/official/dev.yaml` だけで、`design` の後に必ず `review-design` を通る。独立レビューを通らずに実装へ進む経路は生まれない。
- 次に進む #739 が `kaji-issue-review-design` を変える。案内は Step 番号で指すので、#739 が Step 1.5 と Step 2 の見出しを保つ限り影響しない（崩れた場合は、下の恒久テストが検出する）。
- skill は英語で書く。docs は英語版と日本語版（`.ja.md`）を同時に直す。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/kaji-issue-design/SKILL.md` | 案内の 1 行を追加。Step 2.6 と、Step 4 の Self-Check の節を削除 |
| `docs/dev/development_workflow.md` / `.ja.md` | フェーズの表、「Pre-Handoff Review」の節 |
| `docs/dev/workflow_guide.md` / `.ja.md` | hand-off の説明 |
| `docs/dev/shared_skill_rules.md` / `.ja.md` | 「Affected skills」の補足 |
| `docs/dev/workflow_completion_criteria.md` / `.ja.md` | `kaji-issue-design` の証跡の欄 |
| `CHANGELOG.md` | Unreleased の `Changed` |
| `tests/test_skill_pre_handoff_review.py` | 案内の行の契約テストを追加 |

`workflow_completion_criteria` は Issue「変更対象」の一覧にないが、「Step 2.6 Self-Check 結果」を証跡に挙げている。
完了条件 4（記録を前提にする記述が残っていない）を満たすために含める。

次の記述は「self-check」や「rubric」の語を含むが、設計の Self-Check ではないので変えない。

- `kaji-issue-review-code` Step 1.4、`kaji-issue-implement` の `pre-handoff-review.md`、`tests/test_skill_language.py`、`tests/test_skill_route_markers.py`: 実装側の経路の値
- `kaji-issue-implement` の Step 2.6: 番号が同じだけの別の手順（type の判定）
- incident と starter のレビューの rubric
- `draft/` の過去の設計書と記録

## 方針

### 1. `kaji-issue-design/SKILL.md`

1. 「Background knowledge to load」の「Common (always load)」に、Issue の文面を 3 番目の項目として加える。

   ```markdown
   3. **Review criteria**: `.claude/skills/kaji-issue-review-design/SKILL.md` Step 1.5 and Step 2. The independent review judges the design document by these criteria
   ```

2. `### Step 2.6: Self-Check (before handoff / MANDATORY)` から、`### Step 3: Commit` の直前までを削除する。
3. Step 4 のコメントの雛形から、`### Self-Check result (design pre-handoff)` の節を削除する。

Step 2.6 の末尾にある自動 close の表現の注意書きも、節と一緒に消える。この注意書きは Self-Check の結果の書き方についてのもので、
規約の正本は `docs/dev/shared_skill_rules.md` にあり、対象の skill の一覧に `/kaji-issue-design` が残る。Step 4 には書き写さない。

### 2. 確認する場所の一覧（`docs/dev/development_workflow`）

「Pre-Handoff Review」の節を次のように直す。

- 対象を `implement → review-code` の hand-off だけにする。表から design の行を外し、「どちらも必須」「どちらの確認も」という書き方を、実装側だけの説明に直す。
- 節の中に小見出し（英語版 `### Where the design document is checked`、日本語版 `### 設計書を確かめる場所`）を加え、次の対応表を置く。

| 確認すること | 場所 |
|--------------|------|
| 一次情報と、重要判断の出典の有無 | `kaji-issue-review-design` Step 1.5（Gate Check） |
| type ごとの重み付け | `kaji-issue-review-design` Step 2「Get the type and weight the viewpoints」 |
| 重要判断（人の決定、AI の仮定、正本の扱い） | `kaji-issue-review-design` Step 2「Key decision audit」 |
| 未決の one-way door | `kaji-issue-review-ready`、`kaji-issue-design` Step 1.55、`kaji-issue-review-design` Step 1.5 と Step 2 |
| レビュー基準 1〜5（責務の分離、インターフェース、信頼性、テスト、影響文書） | `kaji-issue-review-design` Step 2「Review criteria」 |
| 必要な節と、設計で確かめられる完了条件 | `kaji-issue-design` Step 2.5、`kaji-issue-review-design` Step 2.5 |

表の前に、「設計の session は自分の設計書を採点しない。書き始める前に基準を読み、判定は独立レビューが行う」と書く。
フェーズの表の「設計」の行からは、`design self-check` の記述を外す。

### 3. ほかの docs と CHANGELOG

- `workflow_guide`: pre-handoff review の説明を `implement → review-code` だけにし、設計書は `review-design` が判定すると書く。リンク先は変えない。
- `shared_skill_rules`: `/kaji-issue-design` は一覧に残し、「Step 2.6 design self-check 出力」の補足だけを消す。
- `workflow_completion_criteria`: 証跡を「設計書コミット + Issue コメント（設計完了報告）」にする。
- `CHANGELOG.md`: Self-Check と、コメントの節がなくなったこと、確認する場所の一覧への案内を書く。
  CLI、設定、verdict、機械照合トークンの契約は変わらないので、BREAKING にはしない。

### 4. 戻し方

変更は文章とテスト 1 件だけで、保存データや CLI に依存しない。問題があれば、merge commit を revert すれば元の手順に戻る。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| Self-Check を外すか | Step 2.6 と報告の節を削除する | 人の決定: Issue #736「重要判断」2 行目（保守者の指示、2026-12-25） | 削除する範囲を見出しで特定した |
| 採用の決め方 | 事前の比較を条件にせず、実案件で見落とし・費用・合格までの回数を比べ、問題があれば戻す | 人の決定: 同上。親 Issue #710「重要判断」の「採用の条件」（保守者の承認、2026-12-25）が、2026-12-24 の条件を置き換えた | 比較の「採用は保留」という結論は、この決定より前のものとして扱う。戻し方を方針 4 に書いた |
| 読み直しの短い指示を代わりに置くか | 置かない | 人の決定: Issue #736「重要判断」3 行目 | 案内の行に、読み直しや採点を求める語を入れない |
| 基準への 1 行の案内 | 残す | AI の仮定（Issue #736「重要判断」4 行目に明記。後から変えられる）。根拠: 33 件中 25 件が、書き始める前に基準を読んでいた。確認: `review-design`、完了後の実案件 5 件 | Issue の文面をそのまま、必ず読む一覧の 3 番目に置く |
| 観点の対応表の置き場所 | `development_workflow` の「Pre-Handoff Review」の節の中 | AI の仮定。根拠: #711 で実装側の対応表を同じ節に置いた。見出しを保てるので既存のリンクが切れない。確認: `review-design` / `review-code` | 小見出しと 6 行の表 |
| `workflow_completion_criteria` と CHANGELOG を含めるか | 含める | AI の仮定。スコープ境界の「これらを参照する docs」と完了条件 4 の具体化。CHANGELOG は #711 の前例に合わせる。確認: `review-design` | 証跡の欄だけを直す |
| 自動 close の注意書きを Step 4 に移すか | 移さない | AI の仮定。根拠: 正本は `shared_skill_rules` にあり、Issue は代わりの指示を増やさない方針である。確認: `review-design` | 対象の skill の一覧に `/kaji-issue-design` を残す |
| 恒久テストを足すか | 案内の行の契約だけを足す | AI の仮定。根拠は「テスト戦略」。確認: `review-design` / `review-code` | Medium テスト 1 件 |

未決の one-way door はない。公開 CLI、verdict、永続データの形式は変えず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill と docs の文章）。`kaji_harness/` の処理、CLI、workflow YAML、配布物の構成は変えない。
ただし、案内の行は別の skill の見出しを名前で指す。この参照だけは、今後の変更で気づかれずに切れうるので、恒久テストで守る。

### 恒久テスト

#### Small テスト

足さない。追加する処理がなく、対象はファイルの文章である。ファイルを読む検査は、規約上 Medium に当たる。

#### Medium テスト

`tests/test_skill_pre_handoff_review.py` に加える。

- `kaji-issue-design` の「Background knowledge to load」の節が `kaji-issue-review-design/SKILL.md` の Step 1.5 と Step 2 を指し、
  その 2 つの見出しが実際に `kaji-issue-review-design/SKILL.md` にある。

どちらかの見出しが変わると、設計の session は判定の基準にたどり着けなくなる。リンク検査はコード表記のパスと Step 番号を見ないので、既存の gate では検出できない。

#### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。

#### ほかの恒久テストを足さない理由

対象は、Small と Large のテスト、および「削除した手順が残っていないこと」の検査である。テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. 想定する不具合は記述の消し残しで、下の `git grep` と `make verify-docs` で見つかる。
3. 一度消した手順が偶然に戻ることは考えにくく、不在を検査し続けても、回帰を検出する情報はほとんど増えない。
   手順を戻すのは保守者の判断であり、その場合はテストが妨げになる。
4. この理由を設計書に残し、レビューで確かめられるようにしている。

設計書の質が落ちないかは、恒久テストでは確かめられない。Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を使って見る。

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、workflow の検証、全テスト |
| `make verify-docs` | 文書のリンクと anchor が切れていない |
| `git grep -niE 'self[- ]?check\|Step 2\.6' -- .claude docs` | 残る行が、「変更スコープ」に挙げた実装側の記述と、無関係な一致（`docs/cli-guides/failure-recovery.md` の「kaji itself checks」）だけである |
| `git diff` で `kaji-issue-design/SKILL.md` を確認 | 変更が、案内の 1 行の追加と 2 か所の削除だけである。Step 1.55、Step 2 の雛形、Step 2.5 に差分がない（完了条件 2） |
| `git diff --stat` で `kaji-issue-review-design` を確認 | 差分がない |
| 英語版と日本語版の突き合わせ | 4 組の docs で、同じ内容が両方に反映されている |

### 長時間 acceptance の配置

該当なし。入れ子の workflow や、外部の agent を使う受け入れは、この workflow の完了条件にない。
実案件での確認は「ワークフロー完了後の確認項目」にある。
最も長い検証は全テストで、#711 の設計書に記録された実測は 394 秒である。`implement` の timeout 6000 秒の 25%（1500 秒）を下回る。

## 影響ドキュメント

英語版と日本語版がある文書は、両方を更新する。

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `docs/dev/development_workflow` | あり | フェーズの表と「Pre-Handoff Review」の節が、設計の Self-Check を必須としている。観点の対応表も置く |
| `docs/dev/workflow_guide` | あり | hand-off の説明に design の self-check がある |
| `docs/dev/shared_skill_rules` | あり | 対象の skill の補足に「Step 2.6 design self-check 出力」がある |
| `docs/dev/workflow_completion_criteria` | あり | `kaji-issue-design` の証跡に「Step 2.6 Self-Check 結果」がある |
| `CHANGELOG.md` | あり | 利用者に見えるコメントと手順の変更 |
| `docs/dev/skill-authoring`、`docs/dev/implement-quickref` | なし | Pre-Handoff Review の記述は実装側だけを指し、そのまま正しい |
| `docs/adr/`、`docs/ARCHITECTURE.md`、`docs/reference/`、`docs/cli-guides/` | なし | 技術選定、構成、規約、CLI は変わらない |
| `AGENTS.md`、`README.md` | なし | Self-Check の説明がない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #736 本文 | https://github.com/apokamo/kaji/issues/736 | スコープ境界、案内の文面、完了条件、「重要判断」の正本。「採用は決まっている（保守者の承認、2026-12-25）」 |
| 親 Issue #710 本文 | https://github.com/apokamo/kaji/issues/710 | 「重要判断」の「採用の条件」: 「見落とし・費用・合格までの回数を、実案件で変更前と比べる。問題があれば戻す」 |
| 採用前の比較の結果 | https://github.com/apokamo/kaji/issues/736#issuecomment-8052968823 | 重大 3 件中 2 件。落とした中 4 件のうち、実物と照らして見つかる種類は 2 件で「偏りはない」。64 件の Self-Check の表はすべて「引き渡せる」 |
| 現在の設計の手順 | `.claude/skills/kaji-issue-design/SKILL.md` Step 2.6 | 「Refer to the review-design SKILL.md as the **single source of the rubric**」。独立レビューと同じ基準を使っている |
| 独立レビューの基準 | `.claude/skills/kaji-issue-review-design/SKILL.md` Step 1.5、Step 2、Step 2.5 | Self-Check が参照する 4 つの節は、すべてここにあり、独立レビューがそのまま使う |
| 重要判断のチェックリスト | `.claude/skills/_shared/critical-decision-checklist.md` § Defense per step | `kaji-issue-design`: 「Stops if a one-way door surfaces during the design」。止まる責務は Self-Check に依存しない |
| workflow の遷移 | `.kaji/wf/official/dev.yaml` | `kaji-issue-design` を使う唯一の workflow。`design` の `PASS` は `review-design` に進む |
| Prompting Claude Opus 5 | https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5 | 「If your prompt contains explicit verification instructions (…), remove them」「Avoid instructing re-checks it already performs」。一般的な推奨なので、kaji での効果は実案件で確かめる |
| 実装側の前例 | `draft/design/issue-711-feat-skills-pre-handoff-review.md` | 確認する場所の一覧を `development_workflow` の同じ節に置いた。全テストの実測 394 秒 |
| 自動 close の回避規約 | `docs/dev/shared_skill_rules.md` § Auto-close keyword avoidance | 規約の正本。Issue コメントの `#N` 表記の回避も含む |
| テスト規約 | `docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only changes、§ Permanent regression tests | 恒久テストを足さない 4 条件と、足す条件（「add a new regression signal that existing gates cannot detect」） |

# [設計] kaji-issue-design から古い記述と手順を縛る説明を削り、設計で守ることだけを残す

Issue: #745（親: #710 段階 4）

## 概要

`kaji-issue-design/SKILL.md`（629 行）を 350 行以下に書き直す。設計書に書く内容、止まる条件、判定は変えない。
あわせて、「長時間 acceptance の配置」の節を該当するときだけ求めるように `kaji-issue-review-design` を直し、種類別の案内にある事実と違う 5 行を直す。

## 背景・目的

**ユースケース**: kaji の利用者として、設計の step には、設計書で守ることと止まる条件だけを渡し、進め方はモデルに任せたい。
古い記述や互いに矛盾する説明に従って、誤った分岐を選ばないようにするためである。

点検の結果（行ごとの場所と扱い）と試作の全文は、[Issue の点検コメント](https://github.com/apokamo/kaji/issues/745#issuecomment-8056329926)（「点検の結果と試作（2026-12-25）」）にある。
主な問題は次の 3 つである。

- **実物と合わない**: 存在しない step（`doc-check`）、無関係な行を指す行番号 4 か所、Step 1.6 の表と「初回」の説明の矛盾、「kaji は Python だけ」「CHANGELOG は使っていない」という記述。
- **ほとんど使わない手順が毎回読まれる**: BACK からの再開（182 行）は 66 Issue 中 5 件。「長時間 acceptance の配置」は 63 件中 62 件が「該当なし」。
- **同じ内容の繰り返し**: 未決の one-way door、一次情報、verdict marker の説明が、それぞれ 3 か所以上にある。

### 代替案と不採用の理由

| 案 | 判断 |
|----|------|
| 事実と違う記述だけを直す | 不採用。使わない手順と繰り返しが残り、Issue の「到達したい状態」に届かない |
| BACK からの再開を `references/` の別ファイルに移す | 不採用。分岐の表は、設計書を上書きしないために毎回要る。残る手順は 20 行ほどで、分けると読み落としの危険だけが増える |
| 試作をそのまま採用する | 不採用。止まる条件や雛形の一部が、Issue のスコープ境界より多く削られている（「方針」1 の表） |
| **試作を土台に、削りすぎた箇所を戻す** | 採用 |

## インターフェース

ここでのインターフェースは、design の session が読むもの、設計書と Issue コメントの構成、review-design が求めるものである。

### 入力

| 項目 | 変更前 | 変更後 |
|------|--------|--------|
| 作業場所 | Issue 本文の NOTE から絶対パスを求める | context 変数 `worktree_dir`。手で起動したときだけ `_shared/worktree-resolve.md` を使う |
| 設計書のパス | `draft/design/issue-<id>-<short-name>.md` を自分で決める | context 変数 `design_path`。手で起動したときは `kaji config design-dir` のディレクトリに、同じ規則の名前で作る |
| 過去の差し戻し | `kaji issue read-verdicts [issue_id] --for design` | 変更なし |

### 出力

| 項目 | 変更 |
|------|------|
| 設計書の雛形 | `長時間 acceptance の配置` を、該当するときだけ書く。ほかの節と見出し、影響ドキュメントの表の行は変えない |
| 設計完了コメント | 設計書の内容を写す部分を短くする。重要判断の要約と完了条件の段階確認は残す |
| BACK からの再開のコメント | 似た雛形 2 つを、書く項目の列挙 1 つにまとめる。見出し `Design recheck result (restart via BACK)` と、`final-check` からの差し戻しに付ける処置表は残す |
| Step 5 の完了報告（同じ内容の表） | 削除 |
| verdict（`PASS` / `ABORT`）、verdict marker | 変更なし |

### 使用例

長時間の検証がない設計書のテスト戦略は、次の構成で足りる。

```markdown
## テスト戦略
### 変更タイプ
### 恒久テスト
### 変更固有の検証
## 影響ドキュメント
```

長時間の検証がある設計書には、今と同じ内容の節を加える。

```markdown
### 長時間 acceptance の配置
- 該当: 外部 agent を使う確認（1 回の見積もり 180 秒、上限 2 回）
- (a) 実装 1500 秒 + ほかの検証 1110 秒 + 受け入れ 360 秒 + 報告 180 秒 + 予備 R 360 秒 = 3510 秒 ≤ 3600 秒
```

### エラーと止まる条件

判定は今と同じである。変更後の文面での置き場所を示す。実装とレビューは、この表で抜けを確かめる。

| 状態 | 結果 | 変更後の場所 |
|------|------|--------------|
| worktree がない | 止まり、`/kaji-issue-start` を案内する | Step 1 |
| type ラベルがない、または複数ある | `ABORT`。`/kaji-issue-review-ready` に戻す | Step 1.5 の表 |
| `type:docs` | `ABORT`。`/kaji-i-doc-update` を案内する | Step 1.5 の表 |
| 未決の one-way door、または優先順位の決まっていない正本の矛盾 | `ABORT`。決める項目、選択肢と出典、再開の条件を書く | Step 1.55 |
| 人の決定はあるが、参照や書式だけが足りない | 設計書で補って続ける | Step 1.55 |
| `read-verdicts` が 0 以外で終わる | `ABORT`。終了コードと stderr を書く。「差し戻しなし」とは扱わない | Step 1.6 の表 |
| 設計書と後の commit があり、未処理の差し戻しがない | `ABORT`。処理済みの差し戻しは投稿し直さない | Step 1.6 の表と、続く説明 |
| 再開と判断したのに `latest_open` が `null` | `ABORT` | Step 1.7 |
| 差し戻しの原因を設計で直せない（一次情報がなくなった、要件の前提が崩れた） | `ABORT` | Step 1.7 |
| 完了条件の区分を直すときに一時ファイルの場所を決められない | 本文を編集せずに `ABORT` | Step 2.5 |
| gate のコマンドが失敗した | commit しない | Step 3 |
| `commit` の手順がない | commit の前に `ABORT` | Step 3 |
| 要件が矛盾していて設計にできない | `ABORT` | Verdict output の表 |

再開したこと、実装の commit があること自体は、`ABORT` の理由にしない。Step 1.7 は `PASS` を原則とする。

## 制約・前提条件

- Step の番号（1、1.5、1.55、1.6、1.7、2、2.5、3、4）を変えない。`docs/dev/` の 3 組の文書が番号で参照している。
- 判定の条件、verdict marker、差し戻しの数え方（`READ_RULES`）、CLI、workflow YAML を変えない。
- skill は配布物である。英語で書き、kaji 固有のコマンドや前提を書かない。
- 既存の契約テストが固定する文面は残す。主なものは次のとおり。
  - 「Background knowledge to load」の、`kaji-issue-review-design/SKILL.md` Step 1.5 と Step 2 への案内
  - bash ブロックの `kaji issue read-verdicts [issue_id] --for design` と、`[git_remote]/[default_branch]..HEAD`
  - `_shared/` の `rebuttal.md`、`project-procedures.md`、`skill-tmp-resolve.md`、`output-language.md` への参照、`Disposition table`、`$ARGUMENTS`、verdict の例
- **`design_dir` を変えている repo**: `kaji-issue-review-design` などほかの skill は `draft/design/` を直接書いている。#397 が範囲外と決めた既知の制限で、`design_dir` が未設定なら影響しない。
  本 Issue のスコープ境界（ほかの skill の同じような記述は含めない）に従い、直さない。`implement` は既に `design_path` を優先して読むので、design が同じパスに書く向きに揃う。

## 変更スコープ

| パス | 変更 |
|------|------|
| `.claude/skills/kaji-issue-design/SKILL.md` | 書き直し（350 行以下） |
| `.claude/skills/kaji-issue-review-design/SKILL.md` | Step 2「Review criteria」4 の、長時間 acceptance の 1 項目 |
| `.claude/skills/_shared/design-by-type/feat.md`、`bug.md`、`refactor.md`、`_shared/implement-by-type/bug.md` | 事実と違う 5 行 |
| `docs/dev/development_workflow.md` / `.ja.md` | 「設計書を確かめる場所」の表の 1 行 |
| `docs/dev/workflow-authoring.md` / `.ja.md` | 「長時間 acceptance の配置」に 1 文 |
| `CHANGELOG.md` | Unreleased の `Changed` |
| `tests/test_skill_rebuttal.py`、`tests/test_skill_design_contract.py`（新規） | 「テスト戦略」のとおり |

ほかの skill にある行番号の参照（`kaji-review-cycle`、`kaji-i-dev-final-check`）は、スコープ外なので変えない。

## 方針

### 1. `kaji-issue-design/SKILL.md`

[試作](https://github.com/apokamo/kaji/issues/745#issuecomment-8056329926)（282 行）を土台にし、次の点を変える。試作のままでは、Issue のスコープ境界か完了条件に合わない箇所である。

| 箇所 | 試作 | 採用する形 |
|------|------|------------|
| 設計書のディレクトリ | 書く先は `design_path`、Step 1.6 の観測と Step 3 の `git add` は `draft/design/` | すべて `design_path` と、その親ディレクトリを使う。書く先と観測先がずれると、`design_dir` を変えた repo で既存の設計書を見つけられず、初回と誤って上書きする |
| worktree がない場合 | 記述なし | `ABORT` し、`/kaji-issue-start` を案内する |
| 参照だけが足りない人の決定 | 記述なし | 設計書で補って続ける、の 1 文を戻す。ないと、止まる場面が増える |
| 雛形の見出しと、影響ドキュメントの行 | テスト戦略の見出しと、文書の行をまとめている | 今の見出しと 6 行を残す。説明の文だけを短くする（スコープ境界「ほかの節と見出し」） |
| 完了条件の区分の修正 | 通常の条件から完了後の確認へ、一方向だけ | どちらの向きにも、正しい側へ移す。確認項目が残らなければ、小節を消すか `- None` とする（`workflow_completion_criteria.md` の Lifecycle 3 と同じ） |
| 長時間 acceptance | 「数値で収まることを示す」だけ | 該当する条件と、(a) の項目と予備時間 R の式、(b) の条件を残す（下の 2） |

削るものは、点検コメントの表のとおりである。節の有無と内容を見直す一覧（Step 2.5 の 1 と 2）、「Effect on the first run」、以前の実装の経緯、強調の記号、行番号の参照、Step 5 を含む。

Step 1.6 の分岐は、次の順に判断する 1 つの表だけにする。表と違う説明を、ほかの場所に書かない。

```text
read-verdicts が失敗                          -> ABORT
設計書あり・後の commit あり・差し戻しあり    -> Step 1.7
設計書あり・後の commit あり・差し戻しなし    -> ABORT（上書きを防ぐ）
それ以外                                      -> Step 2（初回）
```

3 番目の `ABORT` の `suggestion` は、2 つの場合に分ける。

- 最後の design の `PASS` より後に差し戻しのコメントがない: 処理済みなので投稿し直さない。design の次の step から再開するか、差し戻しを出す step を実行し直す。
- marker のない差し戻しのコメントがある: そのコメントだけを、元の step と status の marker を付けて投稿し直す。

### 2. 長時間 acceptance の配置

`kaji-issue-design` では、雛形から節を外し、雛形の後に「該当するときだけ `### Placement of long-running acceptance` をテスト戦略に加える」と書く。次の内容は変えずに残す。

- 該当する条件: 入れ子の `kaji run`、外部 agent を使う確認、修正のたびに環境を作り直す確認、1 回の見積もりが配置先の step の timeout の 25% を超える検証
- (a) attempt 全体が timeout に収まる数値: 実装と修正、ほかの検証、受け入れの上限回数 × 1 回の見積もり、報告と保存、予備時間 R = `min(max(300, 0.1 × T), 0.25 × T)`
- (b) 独立した step か別の workflow への分離: 分離先と、証跡を残す場所
- 必要な受け入れを省くこと、別の Issue に移すこと、スコープ外の workflow の変更が要ることは、設計では決めずに `ABORT`

数値の決まりは `workflow-authoring.md` に書かれていないので、この skill に残す。原則はその文書へのリンクで示す。

`kaji-issue-review-design` の項目は、「節があるか」ではなく「該当する検証があるか」から始める。

- 該当する検証があり、(a) も (b) もない: `RETRY`（今と同じ）。節がない場合も含む。該当するかどうかは、レビュー役が設計書の検証の内容から判断する。
- 該当する検証がない: 節は要らない。節や「なし」の根拠がないことを指摘にしない。

今ある設計書の「該当なし」の節は、そのままで問題ない。

### 3. 種類別の案内の 5 行

| 場所 | 直し方 |
|------|--------|
| `design-by-type/feat.md`・`bug.md`・`refactor.md` の「kaji is a single Python stack. …」 | 行を削る |
| `design-by-type/bug.md` の CHANGELOG の行 | 「影響する文書」の候補としては正しいので行を残し、括弧の中を「リポジトリが使っている場合」に直す |
| `implement-by-type/bug.md` の CHANGELOG の行 | 同上 |

### 4. docs と CHANGELOG

- `development_workflow`: 最後の行を 2 つに分ける。「設計で確かめられる完了条件」は今と同じ場所（design Step 2.5、review-design Step 2.5）、「必要な節」は design Step 2 の雛形と、review-design Step 1.5・Step 2 とする。design Step 2.5 が節の有無を見なくなるためである。
- `workflow-authoring`: 該当する検証があるときだけ、設計書に節を書くことを 1 文で加える。
- `CHANGELOG.md`: 短くしたこと、節が任意になったこと、止まる条件が変わらないことを書く。CLI、設定、verdict の契約は変わらないので、BREAKING にはしない。

### 5. 戻し方

変更は文章とテストだけである。問題が出たら、`CHANGELOG` と本設計書の表で該当する記述を特定し、その記述だけを戻す。全体を戻す場合は merge commit を revert する。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| 対象と、候補を 1 つにまとめること | `kaji-issue-design` の候補をまとめて削る | 人の決定: Issue #745「重要判断」1 行目（保守者の承認、2026-12-25）。判定と停止条件を変えない条件は、同じ行に書かれた AI の仮定 | 止まる条件と、関連する状態の計 13 件について、変更後の場所を表にした |
| #742 と #744 を待たないこと | 待たずに進める | 人の決定: 同 2 行目。記述の単位で戻すことは AI の仮定 | 「方針」5 |
| 長時間 acceptance の節 | 該当するときだけ書く | AI の仮定（同 3 行目。節がある 63 件中 62 件が「該当なし」）。確認: `review-design`、完了後の実案件 5 件 | review-design は、該当する検証の有無から判断する。(a) と (b) の内容は変えない |
| 自分で見直す一覧を外すこと | 外す | AI の仮定（同 4 行目）。確認: 同上 | Step 2.5 の 3 と 4 は残す |
| 行数の目標 | 350 行以下 | AI の仮定（同 5 行目） | 試作の 282 行に、戻す記述を加えても収まる見込み |
| 設計書のディレクトリの扱い | 観測・書き込み・commit を `design_path` に揃える | AI の仮定。Issue「変更後の姿」の「`design_path` をそのまま使う」の具体化。`design_dir` が未設定なら動作は同じ。確認: `review-design` / `review-code` | 手で起動したときは `kaji config design-dir` を使う |
| 数値の決まりの置き場所 | `kaji-issue-design` に残す | AI の仮定。根拠: `workflow-authoring.md` に 25% と R の式がなく、Issue は必要な根拠を変えないと決めている。後から移せる。確認: `review-design` | `workflow-authoring.md` は原則だけを持つ |
| CHANGELOG の 2 行 | 削らずに条件を直す | AI の仮定。根拠: 事実と違うのは「使っていない」の部分だけである。確認: `review-code` | 「方針」3 |

未決の one-way door はない。公開 CLI、verdict、永続データは変わらず、変更は revert で戻せる。

## テスト戦略

### 変更タイプ

docs-only に準じる変更（skill と docs の文章）。`kaji_harness/` の処理は変えない。
ただし、設計書の上書きを防ぐ分岐と、2 つの skill にまたがる「節は該当するときだけ」という取り決めは、
今後の編集で気づかれずに崩れうる。リンク検査では見つからないので、契約テストで守る。

### 恒久テスト

#### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、規約上 Medium に当たる。

#### Medium テスト

- `tests/test_skill_rebuttal.py` の `test_design_fail_safe_does_not_suggest_reposting_consumed_back`: 削った見出しではなく、Step 1.6 の節（次の見出しまで）を対象にする。
  確かめる内容は同じである。処理済みの差し戻しを投稿し直さないこと、投稿し直すのは marker のないコメントだけであること。
- `tests/test_skill_design_contract.py`（新規）:
  - Step 1.6 の表に、`read-verdicts` の失敗と「設計書・後の commit あり、差し戻しなし」の `ABORT`、差し戻しありの Step 1.7 がある。
  - `kaji-issue-design` の bash ブロックに `draft/design` の直書きがない（書く先と観測先がずれない）。
  - `kaji-issue-review-design` が、該当する検証がない設計書の節の欠落を指摘にしないこと、該当するのに (a) も (b) もない設計書を `RETRY` にすることの両方を書いている。`kaji-issue-design` に R の式がある。

文章の完全一致ではなく、節の中の要点の語で照合する。

#### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。

#### ほかの恒久テストを足さない理由

対象は Small と Large のテスト、350 行以下の検査、削った記述が残っていないことの検査である。テスト規約の 4 条件に沿って判断した。

1. 独自の処理の追加や変更がない。
2. 消し残しは下の `git grep` で、参照切れは既存の契約テストと `make verify-docs` で見つかる。
3. 行数や、消した記述の不在を検査し続けても、回帰を検出する情報はほとんど増えない。
4. この理由を設計書に残し、レビューで確かめられるようにしている。

設計書の質が落ちないかは、テストでは確かめられない。Issue の「ワークフロー完了後の確認項目」で、実案件 5 件を使って見る。

### 変更固有の検証

| 検証 | 確かめること |
|------|--------------|
| `make check` | lint、format、型、workflow の検証、全テスト（既存の skill の契約テストを含む） |
| `make verify-docs` | 文書のリンクと anchor が切れていない |
| `wc -l .claude/skills/kaji-issue-design/SKILL.md` | 350 行以下（完了条件 1） |
| 「エラーと止まる条件」の 13 件と、`review-code` からの再開（設計が原因・実装が原因）、`final-check` からの再開を、変更前と変更後の文面で 1 件ずつ判定する | 結果が一致する。表にして実装の完了報告に書く（完了条件 2・3） |
| 長時間の検証がない設計書（節なし）と、ある設計書（節なし、節あり）の 3 例を、変更後の review-design の項目で判定する | 順に、指摘なし、`RETRY`、指摘なし（完了条件 4） |
| `git grep -nE 'doc-check\|\.(yaml\|md\|py):[0-9]+\|first-run behavior' -- .claude/skills/kaji-issue-design` と `git grep -nE 'single Python stack\|not currently used in kaji' -- .claude/skills` | 0 件（完了条件 5） |
| `git diff` で雛形を確認 | 見出しの差分が、長時間 acceptance の節だけである |
| 英語版と日本語版の突き合わせ | 2 組の docs で、同じ内容が両方に反映されている |

### 長時間 acceptance の配置

なし。入れ子の workflow、外部 agent を使う確認、環境を作り直す確認は含まない。
最も長い `make check` は、#720 の記録で pytest が約 195 秒である。`implement` の timeout 6000 秒の 25%（1500 秒）を下回る。
実案件 5 件での確認は merge 後の確認項目で、workflow の step には置かない。
（この節を任意にする変更はまだ反映されていないので、本設計書は今の決まりに従って書く。）

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| `docs/dev/development_workflow` | あり | 「必要な節」を design Step 2.5 で確かめると書いている |
| `docs/dev/workflow-authoring` | あり | 長時間 acceptance の節を書く条件を加える |
| `CHANGELOG.md` | あり | 配布している skill の動作の変更 |
| `docs/dev/workflow_completion_criteria`、`docs/dev/shared_skill_rules`、`docs/dev/skill-authoring` | なし | Step 1.6 / 1.7、完了条件の区分、marker の説明は、変更後もそのまま正しい |
| `.claude/skills/_shared/output-language.md` | なし | 見出しの対応表の「長時間 acceptance の配置」は、該当するときに使うので残す |
| `docs/adr/`、`docs/ARCHITECTURE.md` | なし | 技術選定と構成は変わらない |
| `docs/reference/`、`docs/cli-guides/` | なし | 設定、規約、CLI は変わらない |
| `AGENTS.md`、`README.md` | なし | skill の名前と役割は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|--------|------------|--------------------|
| Issue #745 本文とコメント | https://github.com/apokamo/kaji/issues/745 | スコープ境界、完了条件、重要判断の正本。点検の表と試作の全文は、[最初のコメント](https://github.com/apokamo/kaji/issues/745#issuecomment-8056329926)にある。「文面は設計で決めてよい」 |
| 親 Issue #710 | https://github.com/apokamo/kaji/issues/710 | 「越えてはいけない境界」「リポジトリから推測できない規約」だけを skill に書く。問題があれば戻す |
| 現在の設計の手順 | `.claude/skills/kaji-issue-design/SKILL.md` | 変更前の止まる条件。Step 1.6 の表は `ABORT`、「Effect on the first run」は「at least one of the 3 observations … is missing」なら通常の手順とし、矛盾している |
| 独立レビューの基準 | `.claude/skills/kaji-issue-review-design/SKILL.md` Step 2「Review criteria」4 | 「Is there a "Placement of long-running acceptance" subsection?」。節を必ず求めている項目 |
| 差し戻しの数え方 | `kaji_harness/verdict_history.py` の `READ_RULES["design"]` | 処理済みになるのは `final-check` の `BACK_DESIGN` だけ。skill 側に規則を書き写さなくてよい |
| `design_path` の契約 | `docs/dev/skill-authoring.md` § Context variables injected by the harness、`docs/reference/configuration.md` § `design_dir` | 「A skill does not hardcode the location of the design document as a fixed path; it references the injected `[design_path]`」「`kaji config design-dir` prints the effective directory」 |
| `design_dir` の既知の制限 | `draft/design/issue-397-*.md` | kaji の skill 本文にある `draft/design/` の置き換えを、範囲外としている |
| 長時間 acceptance の原則 | `docs/dev/workflow-authoring.md` § Placement of long-running acceptance | 「either show numeric grounds (bounded grounds) … or split it into an independent acceptance step or a separate workflow」。25% と R の式はない |
| 該当した唯一の例 | `draft/design/issue-515-interactive-terminal-tmux-backend-herdr.md` § 長時間 acceptance の配置 | R を含む合計「3510 秒 ≤ 3600 秒」。(a) の項目が実際に使われた形 |
| 重要判断のチェックリスト | `.claude/skills/_shared/critical-decision-checklist.md` | 分類、正本の扱い、止まる条件の正本。design の skill に書き写さなくてよい |
| skill の作成指針 | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices | 「Keep the `SKILL.md` body under 500 lines for optimal performance」「Only add context Claude doesn't already have」 |
| Prompting Claude Opus 5 | https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5 | 「Avoid instructing re-checks it already performs」。一般的な推奨なので、kaji での効果は実案件で確かめる |
| テスト規約 | `docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only changes、§ Permanent regression tests | 恒久テストを足さない 4 条件と、足す条件（「add a new regression signal that existing gates cannot detect」） |

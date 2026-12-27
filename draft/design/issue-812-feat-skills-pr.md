# [設計] PR の最初のレビューで、確かめ済みの検査を繰り返さず、合格にする版と基準をはっきりさせる

Issue: #812

## 概要

`kaji-review` は、コードレビューが合格にした版と PR の head が同じときだけ、テストと gate を走らせ直さず、その記録を根拠にする。あわせて、レビューする版、基準、前からある指摘、失敗したときの扱いを決め、PR の head を実際に見て、合格を確かめたものだけを承認する。

合格した版は、`kaji issue read-verdicts` に足す `--for review` で読む。走らせ方と合格の条件は、#810 の `_shared/verify-gate.md` を使う。

以下、`_shared/` は `.claude/skills/_shared/`、`pr-fix`・`pr-verify` は `kaji-pr-fix`・`kaji-pr-verify` を指す。引用と節の名前は `e042e8b0` のものである。

## 背景・目的

### ユーザーストーリー

Codex の自動レビューがない環境の利用者として、PR のレビューには、済んだ検査の繰り返しではなく、残っている不具合を見つけることに力を使ってほしい。そして、テストと gate の合格が確かめられ、直っていない指摘がない PR の head だけを承認してほしい。合格すると、そのまま merge されるからである。

### 現状の問題

Issue の「現状の問題」①〜⑥のとおり。全テストを必ず繰り返す、失敗の原因を分けない、PR の head を確かめない、docs の PR に基準がない、直っていない指摘の扱いがない、`ABORT` の条件が 2 つしかない、の 6 つである。

### 採らなかった案

工程の廃止や範囲の縮小などは、Issue の「検討した案」で決まっている。設計では、合格した版の読み方と、共通の決まりの置き方を比べた。

| 案 | 採らない理由 |
|---|---|
| skill が `resolve-verdict` を `review-code` と `verify-code` に 1 回ずつ使い、新しい方を選ぶ | 投稿の順の比較と、不正な marker の処理が skill に戻る。規則はコードの 1 か所に置く（ADR 008 決定 3） |
| 新しいコマンドを作る | 「step が始めるときに読む過去の判定」は `read-verdicts` の役割そのもの。取得、失敗の扱い、文書をもう 1 組持つことになる |
| `kaji issue prepare-pr` を使う | 本文の更新と push をする |
| `kaji-review` に走らせ方と振り分けを書く | `verify-gate.md` の写しになる |

## インターフェース

### 入力

コンテキスト変数、手動起動の引数、PR の決め方（Step 1、#816）は変えない。次を必ず読む。どれかの取得に失敗したら `ABORT` にし、「ない」とは扱わない。

| 入力 | 取り方 |
|---|---|
| PR の head（P）、base の名前、PR のリポジトリ | `kaji pr view [pr_id] --json headRefOid,baseRefName,url` |
| 差分の起点（M） | P と、PR の base の今の先端との merge base。`gh api "repos/<owner>/<repo>/compare/$base...<P>" --jq .merge_base_commit.sha`。`<owner>/<repo>` は `url` から取る。`$base` は `kaji pr view [pr_id] --json baseRefName --jq '.baseRefName \| @uri'` の出力を入れた変数で、base の名前をコマンドに書き写さない（branch 名は `$(...)` を含められ、書き写すと shell が実行する） |
| 手元の HEAD（H）と作業ツリー | `git rev-parse HEAD`、`git status --porcelain --untracked-files=normal` |
| 差分 | `git diff <M> <P>` |
| 前からある指摘 | インライン（`kaji pr review-comments`）、レビューの本文（`kaji pr reviews`）、会話（`kaji pr view --comments`）。後の 2 つは任意から必須に変わる |
| 合格した版の記録 | `kaji issue read-verdicts [issue_id] --for review`（下） |

PR の差分は M と P で決まる。M と P が同じなら、差分も同じである。M を GitHub から取るのは、次の理由による。

- 手元の追跡 ref が古い、または git remote が PR と別のリポジトリを指していても、PR の実際の base と比べられる。M は P の祖先なので、P が手元にあれば M も手元にある
- PR の `baseRefOid` は、base が進んでも更新されないことがあり、今の先端とは限らない

### `kaji issue read-verdicts --for review`（追加）

読み取り専用。`kaji issue prepare-pr` と同じ関数 `resolve_passed_review` で選ぶので、「合格した版」の条件は 2 つのコマンドで同じになる。

- 条件: `review-code` と `verify-code` を通じて最新の判定が正しい marker の `PASS` で、`head` の記録がある。`review-code` の `criteria` の記録もある
- stdout: JSON 1 行

```json
{"for": "review", "passed": {"step": "verify-code", "status": "PASS", "created_at": "2026-12-27T01:23:45Z", "body": "<!-- kaji-verdict: ... -->\n...", "head": "<40 桁の SHA>"}, "reason": null}
{"for": "review", "passed": null, "reason": "latest verdict for step 'review-code' is RETRY, not PASS"}
```

| 状態 | 結果 |
|---|---|
| 条件を満たす | `passed` にその判定、`reason` は `null`、終了コード 0 |
| 判定がない、最新が `PASS` でない、最新の marker が不正、`head` か `criteria` がない | `passed` は `null`、`reason` に理由、終了コード 0。古い合格には戻らない |
| コメントを取得できない、応答が壊れている | stdout は空、終了コード 3（ほかの `--for` と同じ） |
| 引数か設定の誤り | stdout は空、終了コード 2（同上） |

合格した版がないことは、docs や dev-small ではふつうの結果なので、失敗にしない。「0 以外なら `ABORT`」という `read-verdicts` を使う skill の決まりも、そのまま当てはまる。`body` を含めるのは、`review-code` が残したコマンドと結果を根拠として読むためである。

### 出力

verdict の status の種類、残件表の列、`PASS` と `RETRY` の投稿のコマンド、PR のコメントの印、workflow の遷移は変えない。変わるのは status の条件とコメントの中身で、`ABORT` のときのふつうのコメントが増える。

#### テストと gate

| 状態 | 扱い |
|---|---|
| `passed` があり、`passed.head` が P と同じ | 走らせ直さない。使った判定（step、投稿の時刻、`head`）と、そこに書かれたコマンドと結果を根拠にする |
| それ以外 | `verify-gate.md` § 1 のとおりに走らせ、§ 2 で合否を決め、満たさなければ § 3 で振り分ける |

指摘を確かめるためのテストや再現は、どちらの場合も自由に行う。それで見つけた不具合は、ふつうの指摘である。

最初のレビューには、入力の指摘も修正の差分もない。§ 3 の表のうち当てはまるのは次の 3 行になる。

| 原因 | 扱い |
|---|---|
| このブランチを変えれば直る | 残件表に `Finding N`（Origin は `Initial`）を 1 行 |
| このブランチを変えても直らない | 行を作らず `ABORT` |
| 必要な比較ができない | 行を作らず `ABORT` |

baseline の記録がないときに「baseline の工程がない workflow だ」と確かめる条件は、今は `pr-verify` にある 2 つ（Issue が `type:docs`、PR を作った workflow の定義に `kaji-baseline-precheck` がない）を `verify-gate.md` § 1 に移し、両方から使う。`kaji-review` は、これに「PR を workflow が作っていない（手で作った PR）」を加える。取り違えて「工程がない」とみなしても、gate をそのまま走らせるだけなので、失敗を見逃すことはない。

#### 版

1 回目は差分を読む前に、2 回目はすべての確認が終わって投稿する直前に比べる。検査を省いたときも同じである。

| 時点 | 条件 | 満たさないとき |
|---|---|---|
| 1 回目（Step 2） | H = P、作業ツリーが空、M が取れる | `ABORT`。レビューを始めない |
| 2 回目（Step 6） | HEAD が H のまま。PR の head と base の名前を取り直し、head が P のまま、取り直した base から求めた起点も M のまま | `ABORT`。見つけた指摘はコメントに残す |

2 回目に起点も比べるのは、head が同じでも、PR の base を別の branch に変えると、確認していない差分が増えうるからである。base が進んだだけ、または base の名前が変わっただけで起点が M のままなら、差分は変わらないので止めない。起点が取れなければ、一致したとは扱わず `ABORT` にする。

再開のしかたは、次から選んで verdict の `suggestion` に書く。skill は push も取り込みもしない。

| 状態 | 再開のしかた |
|---|---|
| P が H の祖先（push されていない） | worktree で push し、`kaji run <workflow> <issue> --from review` |
| H が P の祖先（worktree が古い） | worktree を P まで早送りし、同上。加わった commit は、このレビューが差分として見る |
| どちらでもない | 人が残す commit を決めて H と P をそろえ、同上 |
| 作業ツリーに変更がある | commit して push するか、取り除き、同上 |
| 起点だけが違う（PR の base が変わった） | 人が PR の base が正しいことを確かめ、同上。新しい差分の全体をレビューし直す |

元の実行が `close` の前で止める指定（`--before close`）なら、同じ指定を付ける。

#### 基準

レビューする版に `[design_dir]/issue-[issue_id]-*.md` があれば設計書、なければ Issue の本文の決定と完了条件（完了後の確認項目を除く）を基準にする。今の観点 1・3・4・5 の「設計書」を、この基準に読み替える。workflow の種類や marker では分けず、設計書がないことだけを理由に ❌ や差し戻しにしない。

| 流れ | 基準 |
|---|---|
| dev | 設計書。ないことは、PR の前に `kaji issue prepare-pr` が止める |
| docs、dev-small | ふつうは Issue の本文 |
| 手で作った PR | 設計書があれば設計書、なければ Issue の本文 |

#### 前からある指摘

3 か所のどこに、誰が書いたものでも、次で分ける。

| 状態 | 扱い |
|---|---|
| P に今も当てはまり、直す必要がある | 残件表に 1 行。Origin は `Initial`、Basis はインラインなら根コメントの ID、ほかはレビューかコメントの URL。同じことを新しいコメントとして書かない |
| 直し終えた、取り下げられた、反論が認められて閉じた | 載せない（`rebuttal.md` § 1.2・§ 4） |
| 任意の提案や質問 | 残件にしない |

自分が見つけた指摘と同じなら、1 行にまとめて両方の根拠を書く。`pr-fix` は Basis の根コメントの ID を返信先にするので、変更は要らない。

#### status の決め方

`ABORT` は `RETRY` より優先する。残件があっても、`pr-fix` に戻すだけでは進めないからである。

| status | 条件 |
|---|---|
| `PASS` | 残件がない。テストと gate の合格が、記録か実行で確かめられた。2 回の版の条件を満たす。Approve を投稿した |
| `RETRY` | 残件表に 1 行以上ある（自分の指摘、前からある指摘、テストと gate の失敗）。Changes Requested を投稿した |
| `ABORT` | 次のどれか: 版の条件を満たさない／必要な手順（`test`・`commit`）がない／必要な比較ができない／このブランチを変えても直らない失敗／後から変えにくい判断が未決（人の判断が要る指摘を含む）／PR か worktree が見つからない／PR が 1 つに決まらない／レビュー、PR の head、差分の起点、判定の記録のどれかの取得に失敗した／provider の不一致／そのほかの重大な問題 |

必要な手順がないことを `ABORT` にするのは、走らせるときだけである。省くときは、その手順を使わない。

#### コメント

| 判定 | 投稿 |
|---|---|
| `PASS`・`RETRY` | 今と同じ `kaji pr review`（`--approve`・`--request-changes`） |
| Step 4 以降で決まった `ABORT` | Step 5 の評価を終えてから、`kaji pr comment` で投稿する。理由、再開のしかた、版、テストと gate の結果、見つけた指摘を書く |
| それより前の `ABORT` | 投稿しない。verdict に理由、両方の版、再開のしかたを書く |

- どのコメントにも、レビューした版（P）と差分の起点（M）の full SHA、base の名前、テストと gate の合格の根拠を書く。根拠は、使った判定か、走らせたコマンドごとの終了コードと結果である。
- `ABORT` に `kaji pr review` を使わないのは、`pr-fix` が Approve と Changes Requested を入力の選択に使うからである。指摘は残件表ではなく、ふつうの一覧で書く。次に `kaji-review` をやり直すと、「前からある指摘」としてもう一度判定される。
- `ABORT` の投稿に失敗しても status は `ABORT` のままにし、投稿できなかったことを verdict に添える。

### 使用例

検査を省いて承認したときの、コメントの一部:

```markdown
- レビューした差分: <M>..<P>（base: main）
- テストと gate: 走らせ直していない。`verify-code` の PASS（2026-12-27T01:23:45Z、head <P>）の記録を使った
  - 記録されたコマンド: `source .venv/bin/activate && make check` → 終了コード 0
```

### 判定の例

A・B は違う commit である。書いていない条件は満たすものとする。

| # | 状況 | 合格の記録 / H / P | テストと gate | status |
|---|---|---|---|---|
| 1 | `review-code` が合格にした版のまま。指摘なし | A / A / A | 省く | `PASS` |
| 2 | 1 と同じで、独自の再現により不具合を見つけた（#532） | A / A / A | 省く | `RETRY` |
| 3 | PR の後に、競合の解消の commit が加わった（#751） | A / B / B | 走らせる | 結果による |
| 4 | 合格の後、もう一度の `review-code` が `RETRY`。PR は合格した版のまま | なし / A / A | 走らせる | 結果による |
| 5 | docs、dev-small、手で作った PR。前の版の skill による記録で `head` がないもの | なし / A / A | 走らせる | 結果による |
| 6 | 走らせたテストが、この変更のために失敗した | なし / A / A | 不合格 | `RETRY`（1 行） |
| 7 | 環境が原因の失敗と、実害のある指摘が同時にある（#457） | A / B / B | 不合格 | `ABORT`。指摘はコメントに残る |
| 8 | worktree に、push していない commit がある | A / B / A | 走らせない | `ABORT`（1 回目） |
| 9 | レビューの間に、PR に commit が加わった | A / A / A→B | 省いた | `ABORT`（2 回目） |
| 10 | docs の PR で設計書がない（#314） | なし / A / A | 走らせる | Issue の本文で判定する |
| 11 | 人が残した必須の指摘が、まだ当てはまる | A / A / A | 省く | `RETRY`（1 行、根コメントの ID） |
| 12 | 直し終えた指摘と、反論が認められた指摘だけがある（#421） | A / A / A | 省く | `PASS` |
| 13 | 判定の記録の取得に失敗した | 不明 / A / A | 走らせない | `ABORT` |
| 14 | レビューの間に、PR の base が main から古い release に変わり、差分が増えた（起点が M でなくなった） | A / A / A | 省いた | `ABORT`（2 回目） |
| 15 | レビューの間に main が進んだが、起点は M のまま | A / A / A | 省く | `PASS` |

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/verdict_history.py` | `READ_RULES` に `review` を足す。`PassedReview` に、合格の判定の step、投稿の時刻、本文を足す。選ぶ条件は変えない |
| `.claude/skills/kaji-review/SKILL.md` | 「方針」2 |
| `.claude/skills/_shared/verify-gate.md` | 冒頭と題に、PR の最初のレビューでも使うことを加える。§ 1 に、baseline の工程がないことを確かめる 2 つの条件を移す。§ 3 に、最初のレビューで当てはまる行を 1 文で書く |
| `.claude/skills/kaji-pr-verify/SKILL.md` | Step 3 の 1 の、移した条件を参照に置き換える。判定は変えない |
| `docs/cli-guides/github-mode.md`、`.ja.md` § 2.1.1 | `--for review` と JSON の形 |
| `docs/dev/shared_skill_rules.md`、`.ja.md` | `read-verdicts` の表に `review` の行。marker の `head` を読む側に加える。`verify-gate.md` の行に `kaji-review` |
| `docs/dev/workflow_guide.md`、`.ja.md` | dev-small の節の「dev-small の合格の marker があるときだけ Issue の本文を基準にする」を、新しい基準に直す |
| `docs/dev/baseline-check.md`、`.ja.md` | 比較を使う skill の一覧に `kaji-review` |
| `docs/ARCHITECTURE.md`、`.ja.md` | `verdict_history.py` の 1 行の説明 |
| `CHANGELOG.md` | `### Changed` |
| `tests/` | 「テスト戦略」 |

`kaji issue prepare-pr`、workflow の YAML、`pr-fix`、`kaji-issue-review-code`、`kaji-issue-verify-code`、`rebuttal.md` は変えない。

## 制約・前提条件

- 次は範囲外である（Issue の「スコープ境界」）: 動作を変えない整理（#813）、`Must Fix` の定義、Step 0 と Step 1 の PR の決め方、`kaji close merge` で版を固定すること、`pr-verify` と `kaji-issue-review-code` の判定。したがって、投稿してから merge するまでに PR が変わることは防がない。
- Step の番号と、5 つの観点は変えない。#813 の差分を分けて見られるようにするためである。
- コードレビューが結果を誤って記録していると、省いたときに気付けない（Issue の「悪くなりうる点」で受け入れている）。
- `kaji pr review-comments` は、スレッドが解決済みかを返さない。閉じた指摘かどうかは、やり取りと今のコードから判断する。人が何も書かずに解決したスレッドを残件に載せることはありうるが、`pr-fix` が反論できる。
- 手で作った PR に baseline の記録がないとき、`pr-verify` の扱いは今のままである。`pr-verify` の判定は範囲外なので、加える条件は `kaji-review` だけに書く。
- 新しい skill は、新しい CLI を必要とする。両方とも `kaji update` で一緒に更新される。古い CLI では `read-verdicts` が 2 で終わり、`ABORT` になる。誤って省くことはない。

## 方針

1. **`read-verdicts --for review`**
   - `resolve_passed_review` の選び方を残し、選んだ判定そのものも返すようにする。`prepare-pr` は今と同じ `head` と `criteria` を使う。
   - `read_verdicts` は、合格した版がないことを表す 3 つの例外（見つからない、不正、記録がない）を `passed: null` と `reason` に変える。取得の失敗は、今のとおり呼び出し側が終了コード 3 にする。
2. **`kaji-review`**

   ```text
   Step 2  worktree を決め、H・P・base・M・作業ツリーを読む。1 回目の比較。違えば ABORT
   Step 3  差分と、前からある指摘を 3 か所から読む。取れなければ ABORT
   Step 4  read-verdicts --for review。passed.head = P なら記録を使う。違えば verify-gate.md § 1〜§ 3
   Step 5  基準を決め、5 つの観点で評価し、前からある指摘を分ける（Step 4 が ABORT でも行う）
   Step 6  2 回目の比較。status を決めて投稿する
   ```

   - 「Required / optional sources」の表、投稿の雛形、「Status selection criteria」を合わせて直す。
   - dev-small の marker を読む段落（`resolve-verdict`）は消す。
3. **`verify-gate.md` と `pr-verify`**: 条件は、意味を変えずに移す。
4. **文書**: 「変更スコープ」のとおり、日英をそろえる。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| この skill の判定を直す | 標準の dev workflow の skill の整理として実施する | 人の決定: Issue「重要判断」1 件目（保守者の委任、2026-12-27、[#710 のコメント](https://github.com/apokamo/kaji/issues/710#issuecomment-8112799497)） | status の表と、判定の例 15 件 |
| Codex を契約していない利用者のためのものとして考える | 使用回数で価値を決めない | 人の決定: Issue「重要判断」2 件目（保守者の指摘、2026-12-27） | 工程と 5 つの観点を残す |
| 同じ版の全テストを繰り返さない | 最新の判定が有効な `PASS` で、版が同じときだけ省く | 最後の全テストの場所は人の決定（#800）。PR のレビューに当てはめることは AI の仮定で、Issue「重要判断」3 件目に記録済み。後から変えられる。`review-design` と、完了後の実案件 3 件で確かめる | 条件を `prepare-pr` と同じ関数で決める |
| 工程の廃止や範囲の縮小をしない | Issue の「検討した案」 | 独立レビューを残すことは #710 のスコープ境界。ほかは AI の仮定で、Issue「重要判断」4 件目に記録済み | 指摘のための再現は自由とする |
| 版が違うとき | `ABORT` | AI の仮定（Issue「重要判断」5 件目に記録済み）。後から変えられる。`review-design` と実案件で確かめる | 2 回の比較と、再開のしかた 5 通り |
| 合格した版の読み方 | `read-verdicts` に `--for review` を足す | AI の仮定。Issue の「方針の確認」のコメントの申し送り（`resolve_passed_review` を読み取りだけで使えるようにする）に沿う。値を足すだけで、今の値の出力は変わらないので、後から変えられる。`review-design` と `review-code` で確かめる | 合格がないことは、終了コード 0 の結果にする |
| commit していない変更があるとき | `ABORT` | AI の仮定。PR に入らない、出所の分からない変更で、`pr-fix` は関係のないファイルに触れない（`fix-commit.md` § 1）ため、差し戻しても進まない。後から変えられる。`review-design` で確かめる | 1 回目の比較に含める。走らせた後に残った変更は、`verify-gate.md` § 3 で振り分ける |
| 比較元 | PR の base の今の先端との merge base（M）を GitHub から取り、投稿の直前にもう一度比べる | AI の仮定。申し送り「比較元が PR の base と一致することも確かめる」と、設計レビューの Finding 1 に沿う。後から変えられる。`verify-design` で確かめる | 差分は M と P で決まるので、base の名前や先端ではなく M を比べる |
| `ABORT` の記録 | Step 4 以降は評価を終えてから、ふつうのコメントに残す | 指摘を残すことは Issue の完了条件。投稿の形は AI の仮定で、`pr-verify`（#810）に合わせた。後から変えられる。`review-design` で確かめる | 指摘は残件表にせず、一覧で書く |

後から変えにくい未決の判断はない。

## テスト戦略

### 変更タイプ

runtime のコード変更（`kaji_harness/` の処理と、agent に渡す指示が変わる）。あわせて文書を直す。

### Small テスト

`tests/test_verdict_history.py` に、`--for review` の規則を足す。

- 合格の判定が選ばれ、step、時刻、本文、`head` がそろうこと（`review-code` の合格、`verify-code` の合格、もう一度のレビュー）
- 合格の後の `RETRY`・`ABORT`、不正な marker、`head` や `criteria` の欠落、判定なし、ほかの流れの marker だけのとき、`passed` が `null` で理由があること。古い合格に戻らないこと
- `resolve_passed_review` の今のテストは、そのまま通ること（`prepare-pr` の条件が変わらないこと）

### Medium テスト

コマンド（偽の provider を使う）:

- 合格がないときも終了コード 0 で JSON が 1 行出ること。取得の失敗は 3 で、stdout が空のこと。`verdict.yaml` を読まないこと

skill の文章。完全一致ではなく、節・表の行・要点の語で確かめる。

| 対象 | 確かめること |
|---|---|
| 呼び出し | `kaji-review` が `--for review` を使い、引数解析に通る（`tests/test_skill_read_verdicts_contract.py` の対応表に足す） |
| 省く条件 | `passed.head` と PR の head が同じときだけ省き、それ以外は走らせる |
| 写しがないこと | `kaji-review` が `verify-gate.md` の 3 つの節を指し、合格の条件と振り分けの表を持たない。baseline の 2 つの条件は `verify-gate.md` だけにある |
| 版 | `headRefOid` と `baseRefName` を取る。比較が差分を読む前と、投稿の前の 2 か所にある。違えば `ABORT` で、両方の版と再開のしかたを書く |
| 差分の起点 | PR の base から GitHub で起点を求め、差分をその起点から取る（手元の追跡 ref を使わない）。投稿の前に base の名前から取り直して比べ、違うときと取れないときは `ABORT`。base が進んだだけでは止めない |
| 基準 | 設計書がないときに Issue の本文を使う条件が、workflow や marker によらない |
| 前からある指摘 | 3 か所とも必須で、取得の失敗は `ABORT`。当てはまるものは残件表に載せ、根コメントの ID を書く。閉じたものは載せない |
| status の表 | 「status の決め方」の条件がそろい、`ABORT` が `RETRY` より優先する |
| 投稿 | 3 つの雛形に、レビューした版と、テストと gate の根拠の欄がある。`ABORT` は `kaji pr review` を使わない |
| 文書（日英） | `shared_skill_rules` の 2 つの表に `kaji-review` がある |

`tests/test_skill_verify_gate.py` の、baseline の工程がないことの検査は、守る内容を変えずに、読む場所を `verify-gate.md` に移す。残件表、必要な手順がないときの停止、出力言語、PR の決め方を確かめている今のテストは残す。

### Large テスト

`tests/test_read_verdicts_large_local.py` に、`--for review` を別プロセスと偽の `gh` で端から端まで確かめる例を足す（合格あり、合格なし）。

実際の GitHub API を使うテストは足さない。コメントの取得は今の `read-verdicts` と同じ処理で、呼び出しは変わらない。agent が指示どおり判定するかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないからである。完了後の実案件 3 件で確かめる。

### 変更固有の検証

- `make check` と `make verify-docs`
- 「判定の例」の 15 件を、書き換えた skill と共通の文書に当てはめ、扱いが同じになることを実装の報告に書く
- `pr-verify` の判定が変わらないこと: 移した条件の、前と後の場所を実装の報告に書く
- 差分の起点: 実際の PR の head に対して、base を変えると起点が変わること、存在しない base では失敗することを、読み取り専用の `gh api` で確かめる。求めた起点を `git merge-base` の結果とも比べる
- 実際の Issue で `--for review` を読み取り専用で実行する。`head` の記録がある最近の Issue では、出力の `head` を merge された PR の head と比べる。記録がない前の Issue（#751 など）では `passed` が `null` になることを確かめる

時間のかかる acceptance はない。入れ子の `kaji run` や外部の agent を使う検証をせず、`make check` は約 200 秒（#810 の設計書に記録）で、どの工程の上限の 25% にも届かない。

## 完了条件との対応

| 完了条件 | 対応する箇所 |
|---|---|
| 例の扱いが決まる（10 例） | 「判定の例」1・3・4・5・6・7・8・10・11・12（条件の順） |
| `ABORT` の条件が status の表から読める | 「status の決め方」 |
| 結果のコメントに、版と合格の根拠が残る | 「コメント」 |
| 走らせ方と合格の条件が写しになっていない | 「テストと gate」、「方針」3 |
| 残件表の列、コマンド、印が変わらず、`pr-fix` がそのまま読める | 「出力」、「前からある指摘」 |
| どの流れでも基準が決まる | 「基準」 |

「ワークフロー完了後の確認項目」は merge の後の実案件が要るので、今の置き場所でよい。

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術や構造の選択がない。ADR 008 決定 3（規則をコードに置く）に従う |
| docs/ARCHITECTURE.md | あり | `verdict_history.py` の説明の 1 行（日英） |
| docs/dev/ | あり | `shared_skill_rules`、`workflow_guide`、`baseline-check`（日英） |
| docs/reference/ | なし | 設定と規約は変わらない |
| docs/cli-guides/ | あり | `github-mode` § 2.1.1（日英） |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | 配布する skill の判定と CLI が変わる。導入先の対応は要らないので `BREAKING CHANGE` ではない |

新しい恒久文書は要らない。

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 要件 | <https://github.com/apokamo/kaji/issues/812>（本文と、「方針の確認」「方針の変更の記録」のコメント） | 「方針」「完了条件」「重要判断」と、設計への申し送り（`resolve_passed_review` を読み取りだけで使う、`prepare-pr` は使わない、commit していない変更、PR の base、指摘を残した `ABORT`、`workflow_guide` に残る前の条件） |
| 今の `kaji-review` | `.claude/skills/kaji-review/SKILL.md` Step 3〜6、「Status selection criteria」 | 「A review decision without Step 3a / 3b / 3c / 4 is not allowed」「If the gate fails, the result is, as a rule, **Changes Requested**」「dev-small path without a design document: only when …」 |
| 合格した版の選び方 | `kaji_harness/verdict_history.py` の `resolve_passed_review`、`READ_RULES` | 「最新の候補の marker が不正。古い合格には戻らない」。今の戻り値は `head` と `criteria` だけ |
| 使っている場所 | `kaji_harness/commands/issue_prepare_pr.py` の `_plan`、`_push` | 3 つの例外を「no usable PASS of review-code / verify-code」として止める。本文の更新と push をする |
| `read-verdicts` の契約 | `docs/cli-guides/github-mode.md` § 2.1.1、`docs/dev/shared_skill_rules.md`「Verdict marker contract」 | 「On any exit code other than 0 the skill returns `ABORT`. "Zero send-backs" and "first run" appear only as results with exit code 0」 |
| 記録の中身 | `.claude/skills/kaji-issue-review-code/SKILL.md` Step 1.5、Step 3 | 「This is the last full run before the PR」。gate、gate にない `test`、変更の種類ごとの確認を走らせ、`head` を marker に書く |
| 走らせ方と振り分け | `.claude/skills/_shared/verify-gate.md` § 1〜§ 3 | 「Then never return `PASS`, whatever the cause」「Changing this branch does not fix it … No row. `ABORT`」 |
| baseline の工程がないことの条件 | `.claude/skills/kaji-pr-verify/SKILL.md` Step 3 の 1 | 「Do not decide it from the workflow that runs now: `/kaji-review-cycle` uses `dev.yaml` also for a PR that `docs` created」 |
| 残件表と、閉じた指摘 | `.claude/skills/_shared/rebuttal.md` § 1.2・§ 4 | 「An item not listed in Remaining items is closed」「the Basis of a row tied to an inline comment contains that comment ID」「Closed findings are not reopened」 |
| `pr-fix` の入力 | `.claude/skills/kaji-pr-fix/SKILL.md` Step 1 の 4、5.1 | `review` からの差し戻しは「The Remaining items of the one Changes Requested that the step posted」。印のないコメントは選ばれない |
| 関係のない変更の扱い | `.claude/skills/_shared/fix-commit.md` § 1 | 「Leave the file and its staged state as they are, and keep it out of the commit」 |
| 前の設計 | `draft/design/issue-810-feat-skills-pr-pr.md`、`draft/design/issue-816-fix-workflow-pr-pr-pr.md` | 3 つの版の比較、`ABORT` のふつうのコメント、`make check` の実測。PR の決め方 |
| 実例 | [PR #460](https://github.com/apokamo/kaji/pull/460)（#457）、[PR #533](https://github.com/apokamo/kaji/pull/533)（#532）、[PR #756](https://github.com/apokamo/kaji/pull/756)（#751）、[PR #317](https://github.com/apokamo/kaji/pull/317)（#314） | #460 は「❌ Herdr の既存テスト失敗」と実害のある指摘が同時にある。#533 は `make check` の合格後に不具合を指摘。#317 は「draft 設計書はなく、Issue 314 本文の…要件を満たす」 |
| 実際の記録 | 6 件の Issue のコメントに、今の `resolve_passed_review` を当てた結果（2026-12-27） | #810・#811・#821 は、選ばれた `head` が merge された PR（#825・#827・#829）の head と一致する。#582・#751・#800 は「missing metadata: head」で、走らせる側になる |
| 差分の起点の取り方 | [Compare two commits](https://docs.github.com/en/rest/commits/commits#compare-two-commits)、[About comparing branches in pull requests](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/about-comparing-branches-in-pull-requests)、2026-12-27 の実測 | PR の差分は、base と head の merge base から head まで（three-dot）である。実測: PR #829 の head に対し、base を `287b2289` にすると起点は `287b2289`、`287b2289~5` にすると `a73d8e64` に変わり、どちらも `git merge-base` と一致した。`/` を含む branch 名でも取れ、存在しない base は 404 で終了コード 1 |
| `baseRefOid` を使わない理由 | `gh pr list -R cli/cli --json baseRefName,baseRefOid` の実測（2026-12-27） | 開いている PR 9847 の `baseRefOid` は `14d339d9` で、base の `trunk` の今の先端より 4687 commit 古い |
| テストの規約 | `docs/dev/testing-convention.md` | サイズの分類と、足さない理由の書き方 |

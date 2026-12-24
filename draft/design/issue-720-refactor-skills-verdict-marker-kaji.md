# [設計] コメントの verdict marker を読む処理を kaji のコマンドに移す

Issue: #720

## 概要

Issue コメントの verdict marker を読む 12 個の bash / jq ブロック（11 個の skill、計 337 行）を、新しい読み取り専用コマンド `kaji issue read-verdicts <issue_id> --for <step_id>` に移す。
skill には、コマンドの呼び出しと結果の扱いだけを残す。

## 背景・目的

### 現状の問題

- marker の文法を jq で書き直した写しが、9 個の skill に 10 か所ある。正本の `kaji_harness/providers/markers.py` と合わせて 11 か所を同期する必要がある。
- `dev-small` の 2 個の skill だけ照合方法が違い、メタデータの付いた marker を読めない。
- テストが SKILL.md から bash を取り出して実行している（`tests/test_skill_rebuttal_markers.py` 668 行、`tests/test_skill_verdict_marker_producers.py` の一部）。
- 差し戻しの数え方は skill をまたぐ契約なのに、skill の中の jq が実体になっている。ADR 008 決定 3 は、この種の契約を CLI / harness 層に置くと定めている。

### 改善指標

| 指標 | 変更前 | 目標 |
|---|---|---|
| marker を読む bash / jq ブロック（skill） | 12 個、337 行 | 0 |
| marker の文法を書いた場所（Issue の数え方。skill と `markers.py`） | 11 か所 | 1 か所（`markers.py`） |
| `markers.py` の外で marker の書式を直接書いた harness のコード（下の「ベースライン計測」） | 3 か所 | 0 |

## ベースライン計測

基準は `76cdcc4b`。Issue の数字（`eae39e3` の時点）から変わっていないことを確かめた。
どのコマンドも worktree の直下で実行し、実装後にもう一度実行して比べる。

**1. marker を読むブロックの数と行数**（目印 `# rebuttal:` のない 3 個も数える）

```bash
python3 - <<'EOF'
import re
from pathlib import Path
blocks = lines = 0
for p in sorted(Path(".claude/skills").glob("*/SKILL.md")):
    for m in re.finditer(r"^[ \t]*```bash\n(.*?)^[ \t]*```", p.read_text(), re.S | re.M):
        body = m.group(1)
        if "jq" in body and re.search(r"\^<!-- kaji-verdict: step=", body):
            blocks += 1
            lines += body.count("\n")
print(blocks, lines)
EOF
```

結果: `12 337`。目標: `0 0`。

**2. skill にある文法の写し**

```bash
grep -rnF 'BACK_[A-Z0-9_]+' .claude/skills | wc -l
```

結果: `10`。目標: `0`。

**3. harness で marker の書式を直接書いた場所**（docstring を除く）

```bash
grep -rnE '<!-- kaji-verdict: ' kaji_harness --include=*.py
```

`markers.py` の外で該当するコードは次の 3 か所。目標: 0。

| 場所 | 用途 |
|---|---|
| `kaji_harness/commands/issue.py:92` | `resolve_latest_verdict()` の候補選び（step までの前方一致） |
| `kaji_harness/verdict.py:884` | comment fallback の step の絞り込み（先頭の前方一致） |
| `kaji_harness/scripts/maintainer_sweep/collect.py:23` | incident の報告コメントの有無（ゆるい正規表現） |

**4. カバレッジ**

`tests/test_resolve_verdict.py`、`test_verdict_marker.py`、`test_verdict_marker_meta.py`、`test_resolve_verdict_artifact.py` を `--cov=kaji_harness.providers.markers --cov=kaji_harness.commands.issue` で実行した結果、`markers.py` は 98%、`commands/issue.py` は 49%（この 4 ファイルだけでの値）。117 件すべて成功。

## インターフェース

既存のコマンドの引数・出力・終了コードは変えない。`kaji issue read-verdicts` を追加する。

### 入力

```text
kaji issue read-verdicts <issue_id> --for <step_id>
```

- `<issue_id>`: 既存の `resolve-verdict` と同じ正規化（`normalize_id`）を通す。
- `--for`: **判定を読む側**の workflow step id（必須）。「この step が始めるときに読む過去の判定」を選ぶ。

`--for` に指定できる値と、読み取りの規則は次のとおり。この表がコマンドの契約になる。

| `--for` | 使う skill | 移す元のブロック | 種類 | 読み取りの規則 |
|---|---|---|---|---|
| `review-ready` | `kaji-issue-review-ready` | `review-ready-rereview` | 再レビュー | 最新の `review-ready RETRY` より後に `fix-ready PASS` があり、かつ `review-ready` の marker がなければ `rereview`。それ以外は `normal` |
| `design` | `kaji-issue-design` | `design-back-count`、`design-back-select` | 差し戻し | 全 step の `BACK` / `BACK_DESIGN` が対象。`final-check BACK_DESIGN` だけは、後に `design PASS` があれば処理済みとして除く |
| `implement` | `kaji-issue-implement` | `implement-reentry` | 差し戻し | `final-check BACK_IMPLEMENT` が対象。後に `implement PASS` があれば処理済み |
| `doc-update` | `kaji-i-doc-update` | `doc-update-reentry` | 差し戻し | `final-check BACK` が対象。後に `doc-update PASS` があれば処理済み |
| `final-check` | `kaji-i-dev-final-check`、`kaji-i-doc-final-check` | `final-check-back-count`（2 個） | 通算 | `final-check` の `BACK` / `BACK_DESIGN` / `BACK_IMPLEMENT` をすべて数える。過去の run の分も、処理済みの分も含む |
| `fix-ready` | `kaji-issue-fix-ready` | （目印なし） | 入力 | 最新の `review-ready` 候補 1 件だけを見る。不正な marker や `RETRY` 以外なら失敗とし、古い `RETRY` に戻らない |
| `fix-design` | `kaji-issue-fix-design` | `fix-input` | 入力 | 最新の `review-design` / `verify-design` の `RETRY` |
| `fix-code` | `kaji-issue-fix-code` | `fix-input` | 入力 | 最新の `review-code` / `verify-code` の `RETRY` |
| `change` | `kaji-issue-small-change-execute` | （目印なし） | 入力（なくてもよい） | 最新の `change RETRY`。初回は存在しないため、0 件も正常な結果とする |
| `fix-change` | `kaji-issue-small-change-execute` | （目印なし） | 入力 | 最新の `review-change` / `verify-change` の `RETRY` |
| `review-change` | `kaji-issue-small-change-review` | （目印なし） | 入力 | 最新の `change PASS` |
| `verify-change` | `kaji-issue-small-change-review` | （目印なし） | 入力（2 件） | 最新の `fix-change PASS` と、最新の `review-change` / `verify-change` の `RETRY` |

共通の規則:

- marker は `parse_kaji_verdict_marker()` が受理する 1 行目だけとする。2 行目以降の引用、後ろに文字が続く行、メタデータのキーが重複する行は marker ではない。
- 1 行目は `\n` で区切って取り出し、末尾の CR を 1 個だけ除く（現行の jq と同じ）。`str.splitlines()` は使わない。
- 順序はコメントの投稿順で決める。
- `BACK_FALLBACK` など、表にない status は対象にしない。
- `verdict.yaml`（artifact）は読まない。環境変数 `KAJI_VERDICT_PATH` があっても結果は変わらない。

`fix-ready` には、現行の停止条件を保つための例外が 2 つある。

- **候補の選び方**: 1 行目が `<!-- kaji-verdict: step=review-ready ` で始まるコメントは、文法に合わなくても候補に残す。これにより、不正な最新の marker を無視して古い `RETRY` を拾うことがない。
- **CR の扱い**: 1 行目の末尾の CR を除かずに検証する。現行の jq は CR の付いた marker を `malformed` として扱うため、それに合わせる。

### 出力

成功すると、JSON を 1 行だけ stdout に出し、0 で終わる。形は種類ごとに決まる。

| 種類 | JSON |
|---|---|
| 再レビュー | `{"for": "review-ready", "state": "rereview"}`。`state` は `rereview` / `normal` |
| 差し戻し | `{"for": "implement", "state": "open", "open_count": 1, "latest_open": <コメント>}`。`state` は `none`（対象が 1 件もない）/ `open`（未処理がある）/ `closed`（すべて処理済み）。`open` 以外では `open_count` は `0`、`latest_open` は `null` |
| 通算 | `{"for": "final-check", "back_count": 1}` |
| 入力 | `{"for": "fix-code", "inputs": [<コメント>, ...]}`。順序は上の表の順。`change` だけは空の配列もありうる |

`<コメント>` は `{"step", "status", "created_at", "body"}`。`body` は 1 行目の marker を含む全文。

失敗したときは stdout に何も出さず、理由を stderr に出して 0 以外で終わる。終了コードは `resolve-verdict` にそろえる。

| 終了コード | 意味 |
|---|---|
| 2 | 引数または設定の誤り（知らない `--for` を含む） |
| 3 | コメントを取得できない、または応答を解釈できない（下の「応答の検証」） |
| 4 | 必要な入力がない。`fix-ready` で最新が `RETRY` でない場合も含み、その status を stderr に書く |
| 5 | `fix-ready` で、最新の `review-ready` の marker が不正。その 1 行目を stderr に書く |

「差し戻し 0 件」「初回」は終了コード 0 の結果としてだけ現れる。取得や読み取りの失敗とは区別できる。

### 応答の検証

既存の `list_issue_comments_all()` は、辞書でない要素を捨て、欠けた本文を空文字にする。規則の関数に渡った後では欠落に気づけないため、`read-verdicts` は、正規化の前に検証する専用の取得メソッド `list_issue_comments_strict()` を使う。

次のどれかに当たれば `GitHubProviderError` とし、終了コード 3 で終わる。正常な要素が一部にあっても、その結果は使わない。

| 応答 | 例 |
|---|---|
| `gh` が 0 以外で終わった（有効な JSON を出した後も含む） | ― |
| 全体が 1 つの JSON 文書ではない | 空の出力、複数の文書、正常な JSON の後に壊れた文字列 |
| 外側が配列ではない、またはページが 1 つもない | `{}`、`[]` |
| ページが配列ではない | `[{"message": "..."}]` |
| コメントがオブジェクトではない | `[[null]]` |
| `body` が文字列ではない、または欠けている | `[[{}]]`、`[[{"body": null, ...}]]` |
| `created_at` が空でない文字列ではない、または欠けている | `[[{"body": "x"}]]` |

- コメントが 0 件の Issue では、`gh` は `[[]]` を返す（#725 で確認）。これは正常な 0 件として扱う。
- 本文が空文字のコメントは正常とし、marker ではないコメントとして扱う。
- 本文の中の不正な marker は応答の異常ではない。読み取りの規則に従う。
- 投稿者（`user`）は結果に使わないため、検証しない。

### 使用例

`kaji-issue-implement` の再入判定（33 行のブロックの置き換え）:

````markdown
```bash
kaji issue read-verdicts [issue_id] --for implement
```

| Result | Handling |
|---|---|
| `state` is `open` | A final-check send-back is open. Build a Disposition table from the Remaining items in `latest_open.body` |
| `state` is `none` / `closed` | Normal implementation |
| Exit code other than 0 | Do not go on. Return `ABORT` with the exit code and stderr as the evidence |
````

`kaji-issue-fix-code` の入力:

```console
$ kaji issue read-verdicts 612 --for fix-code
{"for": "fix-code", "inputs": [{"step": "verify-code", "status": "RETRY", "created_at": "...", "body": "<!-- kaji-verdict: ... -->\n..."}]}
```

## 制約・前提条件

- 動作は変えない。例外は Issue の「対象スコープの明示」にある `dev-small` の 2 点だけとする。
  - メタデータの付いた marker が選ばれるようになる。
  - 1 行目の marker の後に文字が続くコメントは選ばれなくなる。
- 差し戻しと反論の規則（`_shared/rebuttal.md`）は変えない。
- 取得の経路は `gh issue view --json comments` から、REST（全ページ）に変わる。`resolve-verdict` と同じ endpoint を使うが、応答の検証を加えた `list_issue_comments_strict()` を通す。既存の `list_issue_comments_all()` とその呼び出し元（`resolve-verdict`、comment fallback、watch など）の動作は変えない。差し戻しのあった 8 件を含む 24 件の Issue で、両者の本文と順序が一致することを確かめた。
- 更新後の skill は、このコマンドを持つ版の kaji を必要とする。古い kaji では `gh issue` に渡されて 0 以外で終わるため、`ABORT` になる。
- skill の中で文字列として残る marker の例示（producer の説明など）は文法の定義ではないため、残してよい。

## 変更スコープ

| 対象 | 変更 |
|---|---|
| `kaji_harness/verdict_history.py`（新規） | 読み取り規則。コメントの列を受け取る純粋な関数と、`--for` の対応表 |
| `kaji_harness/commands/issue.py` | `read-verdicts` の受け付け、引数の解析、取得、終了コードへの変換。`resolve_latest_verdict()` の前方一致の文字列を `markers.py` の関数に置き換える |
| `kaji_harness/providers/base.py`、`github.py` | `list_issue_comments_strict()` を追加。ページの取得と JSON の解析は `_gh_json_slurp()` と共通の内部関数にし、要素は Pydantic のモデルで検証する |
| `kaji_harness/providers/markers.py` | 「marker の候補か」を判定する前方一致の関数と、`collect.py` から移すゆるい判定の関数を追加 |
| `kaji_harness/verdict.py`、`kaji_harness/scripts/maintainer_sweep/collect.py` | 直接書いた書式を `markers.py` の関数の呼び出しに置き換える。判定結果は変えない |
| 上の表の 11 個の SKILL.md | ブロックをコマンドの呼び出しと結果の表に置き換える |
| テスト、文書 | 「テスト戦略」「影響ドキュメント」のとおり |

対象外（Issue で決定済み）: `kaji-issue-review-code` の Pre-Handoff Review の検査、follow-up の marker、`kaji-issue-close`（#721）、差し戻しと反論の規則。`dev-small` の手動実行で phase を決める `resolve-verdict` の呼び出しも、すでにコマンドなので変えない。

## 方針

### 変更前と変更後

```text
変更前:  skill ごとに  kaji issue view → jq（文法の写し + 規則）→ bash（失敗の判定 + ABORT の出力）
変更後:  skill         kaji issue read-verdicts --for <step> → 結果の表
         CLI           commands/issue.py    引数・取得・終了コード
         規則          verdict_history.py   種類ごとの純粋な関数
         文法          providers/markers.py parse_kaji_verdict_marker()
```

### 規則の持ち方

種類は 4 つ（再レビュー、差し戻し、通算、入力）で、`--for` の値から種類と条件を引く表を 1 つ置く。

```text
history = [(位置, marker, コメント)]          # 正規の marker だけ

差し戻し: 対象 = 条件に合う marker
          done = 受け手の step の最後の PASS の位置（なければ -1）
          未処理 = 対象のうち、「処理済みになりうる」ものは 位置 > done だけ残す
          state = 対象なし → none / 未処理あり → open / それ以外 → closed
入力:     条件ごとに最後の 1 件。必要なのになければ「入力がない」エラー
```

「処理済みになりうる」のは `final-check` からの差し戻しだけとする。`design` で `review-code` / `implement` からの `BACK` を除かずに数える今の動作は、この条件で表す。

### 検討した案

| 案 | 判断 | 理由 |
|---|---|---|
| `read-verdicts --for <step_id>`（採用） | 採用 | 規則がコードに 1 つの表として残る。skill の呼び出しが 1 行で済み、12 か所と読み取りの対応も `--for` の値で分かる |
| `resolve-verdict` に選択肢を足す | 不採用 | 今の契約は「1 つの step の最新 1 件」と artifact からの補完。件数や処理済みの判定は形が合わず、artifact が混ざると今と結果が変わる |
| `--step` / `--status` を組み合わせる汎用の検索コマンド | 不採用 | 処理済みの判定が再び skill 側の引数に散らばり、ADR 008 決定 3 の目的を満たせない |

### 移行の手順

1. `verdict_history.py` と `read-verdicts` を、テストを先に書いて追加する。
2. 以前の bash との一致を確かめる（「変更固有の検証」）。以前の jq は `git show 76cdcc4b:.claude/skills/<skill>/SKILL.md` から取り出す。
3. 11 個の skill を置き換える。`design` は 1 回の呼び出しで件数と本文がそろうので、Step 1.7 は Step 1.6 の結果を使う。4 分岐の表と fail-safe の `ABORT` は残す。
4. harness の 3 か所の書式を `markers.py` の関数に置き換える。
5. 以前のテストを置き換え、文書を更新する。

各 skill では、終了コードが 0 以外なら `ABORT` を返すことを結果の表に書く。`dev-small` の 2 個にも同じ行を置く。
`change` は `RETRY` からの再入かどうかを `inputs` が空かどうかで判断できる（今の `null` に当たる）。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化した内容 |
|---|---|---|---|
| 決まった処理の置き場所 | skill ではなくコードに置く | Issue 本文「目的」、ADR 008 決定 3 | 規則を `verdict_history.py`、文法を `markers.py` に置く |
| 動作の維持 | `dev-small` の 2 点を除いて変えない | Issue 本文「対象スコープの明示」 | 1 行目の取り出し方、`fix-ready` の CR と不正な marker の扱いまで今と同じにする |
| 差し戻しの数え方 | 通算と未処理の 2 つの用途を保つ | Issue 本文「完了条件」第 5 項、`_shared/rebuttal.md` § 6 | 「通算」と「差し戻し」を別の種類に分ける |
| 実施の時期 | series `rw-713-714-2612241635` の後 | Issue 本文「重要判断」（保守者の指示、2026-12-25） | #711・#713・#714 の取り込み後の `76cdcc4b` でベースラインを測り直した |
| 一致の確かめ方 | 過去のコメントで、以前の bash と結果を比べる | Issue 本文「重要判断」（AI の仮定と明記）、「完了条件」第 3 項 | 30 件の Issue で以前の bash と実際のコマンドを比べる（A）。補助として、規則の関数を全時点で比べる（B） |
| コマンドの形 | 新しい `kaji issue read-verdicts --for <step_id>` | AI の仮定。Issue 本文が設計に委ねている。根拠は「検討した案」。読み取り専用で保存する形式もなく、ADR 008 により互換の維持も不要なので、後から変えられる。確認先: review-design、review-code | 引数、4 種類の出力、終了コード |
| 壊れた応答の扱い | 終了コード 3。一部だけの結果も使わない | Issue 本文「完了条件」第 4 項 | 検証付きの取得メソッドを新設し、既存の取得の動作は変えない |
| 完了条件第 2 項の範囲 | harness の 3 か所の書式も `markers.py` に集める | AI の仮定。第 2 項は「書いた場所が `markers.py` だけ」と定めるが、Issue の 11 か所にこの 3 か所は入っていない。文言どおりに満たすため含める。確認先: review-design | 判定を変えずに関数として移す。`collect.py` のゆるい判定も厳しくしない |
| `verify-change` で片方の入力がない場合 | 終了コード 4 | AI の仮定。今は `null` を表示するだけで扱いの定めがない。`fix-change` は入力の `RETRY` がなければ `ABORT` するため、`fix-change PASS` だけがある状態は通常起きない。確認先: review-design | 2 件とも必須とする |

未決の one-way door はない。公開 CLI は追加だけで、既存のコマンドの契約、保存データ、差し戻しの規則には触れない。

## テスト戦略

### 変更タイプ

実行時コードの変更（refactor）。skill と文書の変更を含む。

### 今のテストで足りるか

以前のブロックの場合分けは `test_skill_rebuttal_markers.py` と `test_skill_verdict_marker_producers.py` が確かめている。`dev-small` の 5 つの読み取りにはテストがない。
そのため、先に新しいコマンドのテストを書き、過去のコメントでの一致を確かめてから、以前のブロックとテストを消す。

### 実行時コードの変更

#### Small テスト

コメントの列を直接渡し、規則と CLI の処理を確かめる（provider は偽物）。

- **以前のテストの場合分け**: 次の対応で引き継ぐ。

| 以前のテストが確かめていたこと | 新しいテスト |
|---|---|
| `RETRY` だけなら 0 回、差し戻しの後の `RETRY` は 1 回、引用・`BACK_FALLBACK`・他 step の `BACK` は数えない | `--for final-check` |
| 未処理・処理済み・差し戻しなし、途中の `RETRY` は処理済みにしない | `--for implement`、`--for doc-update` |
| 処理済みの `BACK_DESIGN` を除く、2 回目を選ぶ、`review-code` の `BACK` は除かない、marker なしのコメントの再投稿を拾う | `--for design` |
| 初回・修正後・処理済みの区別 | `--for review-ready` |
| 最新の `RETRY` を選ぶ | `--for fix-design`、`--for fix-code` |
| 最新が不正・`PASS`・なしなら止まり、古い `RETRY` に戻らない | `--for fix-ready` |
| 後ろに文字が続く行、キーの重複を marker とみなさない | 全種類の共通の場合分け |

- **`dev-small`（新規）**: 5 つの読み取り。変わる 2 点（メタデータ付きは選ぶ、後ろに文字が続く行は選ばない）。`change` の 0 件は成功、ほかの 0 件は終了コード 4。
- **1 行目の境界**: 空の本文、CR 付き、2 行目の引用、`splitlines()` だけが区切る文字（U+2028 など）。`fix-ready` では CR 付きが終了コード 5。
- **応答の検証**: 「応答の検証」の表の各行がエラーになる。正常な履歴の後ろに `null` や `{}` が 1 つ混ざった場合と、2 ページ目だけが壊れた場合も含む。`[[]]` と空文字の本文は正常。
- **既存の取得の維持**: `list_issue_comments_all()` は、同じ壊れた応答に対して今と同じ結果を返す。
- **失敗の扱い**: 取得の失敗は 3、知らない `--for` は 2。どの失敗でも stdout は空。
- **artifact を読まない**: `KAJI_VERDICT_PATH` があり marker がないとき、終了コード 4 のまま。
- **harness の 3 か所**: 置き換え前と同じ入力で同じ結果になる。`collect.py` は、後ろに文字が続く報告や文法外の status を今と同じく受け入れることを含む。

#### Medium テスト

- **skill と CLI のつながり**: 全 SKILL.md から `kaji issue read-verdicts` の呼び出しを取り出し、実際の引数解析に通す。skill と `--for` の組み合わせが、契約の表と過不足なく一致することを確かめる。文章は照合しない。

#### Large テスト

- **`large_local`**: `kaji` を別プロセスで起動し、偽の `gh` を使って端から端まで確かめる（`tests/test_starter_cli_large_local.py` の `resolve-verdict` と同じ形）。
  - 成功時の JSON と終了コード。
  - 次の応答で、stdout が空、終了コードが 3 になる。正常な履歴として読めてしまうと誤判定になる `final-check`（通算）と `implement`（差し戻し）で確かめる。
    - 有効な JSON を出してから 0 以外で終わる。
    - 空の出力、複数の JSON 文書、正常な JSON の後に壊れた文字列（以前の `TestFixReadyShellFailure` の引き継ぎ）。
    - 終了コード 0 で `[[null]]`、`[[{}]]`、正常な差し戻しの後に `null`。
- **`large_forge`**: 常設しない。取得の引数は既存の `list_issue_comments_all()` と同じで、実 API との結合は下の検証で確かめる。

#### 置き換えるテスト

- `test_skill_rebuttal_markers.py`: marker のブロックを実行する部分を消す。`kaji-pr-fix` の外部レビューの部分は対象外なので残す。
- `test_skill_verdict_marker_producers.py`: `fix-ready` の jq / bash を実行する 2 つのクラスと、その補助関数を消す。marker を付ける側のテストは残す。

### 変更固有の検証

**過去のコメントでの一致（完了条件第 3 項）**

検証は 2 つに分ける。完了条件の判定には A を使い、B は規則をより広い状態で確かめるために使う。

どちらも、`gh api --paginate --slurp "repos/apokamo/kaji/issues/comments?per_page=100"` で一度だけ取得した全コメントを、Issue ごとに投稿順で並べて使う。PR のコメントは `html_url` で除く。

**A. 以前の bash と実際のコマンドの比較（完了条件の判定）**

- **対象**: 30 件の Issue（PR は含まない）。
  - 最終確認からの差し戻しがあった 8 件: #270、#448、#581、#590、#591、#593、#612、#673。
  - marker のある Issue を番号の新しい順に 22 件（上の 8 件と #720 を除く）。
- **時点**: 各 Issue の最終状態。加えて、最後の最終確認からの差し戻しの直後と、最後の `fix-ready PASS` の直後（あるものだけ）。完了した Issue の最終状態には残らない `open` と `rereview` を含めるためである。
- **以前の側**: `76cdcc4b` の SKILL.md から取り出した bash ブロックを、そのまま実行する。`kaji issue view` だけを、同じ履歴を `{"comments": [...]}` で返す偽の `kaji` に差し替える。
- **新しい側**: 実装後の `kaji issue read-verdicts <番号> --for <step>` を別プロセスで実行する。同じ履歴を `[[...]]` で返す偽の `gh` を使うので、引数の解析、取得と検証、規則、出力、終了コードのすべてを通る。
- **比べ方**: 12 ブロックと 12 個の `--for` のすべてについて、次の対応で比べる。

| 以前の bash | 新しいコマンド |
|---|---|
| `REREVIEW`、`REENTRY` の値 | `state` |
| `BACK_COUNT`、`PRIOR` の値 | `open_count`、`back_count` |
| `LAST_BACK`、`INPUT` の本文、`dev-small` の本文 | `latest_open.body`、`inputs[].body` |
| `LAST_BACK` が `NONE`（`ABORT`） | 終了コード 0、`latest_open` が `null` |
| `INPUT` が `NONE`（`ABORT`） | 終了コード 4 |
| `fix-ready` の `ok` + `RETRY` / `ok` + それ以外 / `not_found` / `malformed` | `inputs` / 4 / 4 / 5 |
| `dev-small` の `null` | `change` は `inputs` が空、ほかは 4 |

- **実 API との結合**: 差し戻しのあった 8 件では、偽の `gh` を使わない `read-verdicts` も実行し、最終状態の結果と一致することを確かめる。
- **記録**: implement の報告コメントに、次を残す。
  - 対象の Issue 番号の一覧、比べた時点の数、`--for` ごとの一致と不一致の件数。
  - 不一致ごとに、Issue 番号・時点・`--for`・両方の結果・理由・どちらが正しいか。0 件なら「0 件」と書く。
  - 比較のスクリプトの全文。一度きりのものなので、リポジトリには常設しない。

**B. 規則の全時点の比較（補助）**

marker のある Issue すべてで、先頭から k 件（k = 0 から全件まで）のコメント列を作り、以前の 15 個の jq と、実装した規則の関数の結果を比べる。結果は A と同じ場所に記録する。

設計時に、規則の試作で B に当たる比較を実施した（2026-12-24 UTC）。範囲には PR も含む。A の代わりにはしない。

| 比べた範囲 | 件数 | 不一致 |
|---|---|---|
| 最終状態、本文の全文 | 589 件（Issue 415、PR 174。コメント 4,699 個。marker があるのは Issue 178 件だけ） | 0 |
| 全時点、本文は 1 行目と通し番号に短縮 | 5,288 時点 | 0 |

- 全時点の中には、`rereview` 34、`implement` の `open` 13、`doc-update` の `open` 2、`design` の未処理 117、`final-check` の通算 2 回が 5 時点ある。
- 最終確認からの差し戻しがあったのは 8 件（#270、#448、#581、#590、#591、#593、#612、#673）。
- `change RETRY` は過去に 1 件もない。この読み取りは Small テストだけで確かめる。
- CR 付きの marker と不正な marker は 0 個だった。`collect.py` の判定も、対象の報告 3 個で正本の判定と差がない。

**そのほか**

- 「ベースライン計測」の 1〜3 をもう一度実行し、目標と比べる。
- `make verify-docs`、`make check`。

### 長時間 acceptance の配置

該当なし。最も長い検証は過去のコメントでの一致で、実測は取得が約 21 秒、比較が最終状態で約 2 秒、全時点で約 1.3 秒だった。
実際のコマンドとの比較（検証 A）は最大 90 時点 × 12 = 1,080 回の実行になる。1 回は偽の `gh` の起動を含めて 0.5 秒程度と見積もり（`kaji` の起動の実測は約 0.2 秒）、6 並列で約 90 秒、以前の bash を合わせても 5 分以内に収まる。
配置先の `implement`（timeout 6000 秒）の 25%（1500 秒）を大きく下回る。nested の `kaji run` や外部 agent を使う dogfooding は行わない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `docs/dev/shared_skill_rules.md` / `.ja.md` | あり | verdict marker の節に、`--for` の値・使う skill・読み取りの規則の表を置く（完了条件第 7 項）。`kaji-issue-fix-ready` と `kaji-issue-design` の consumer の説明を、コマンドの説明に置き換える |
| `docs/cli-guides/github-mode.md` / `.ja.md` | あり | 新しいコマンドの引数、出力、終了コード |
| `docs/ARCHITECTURE.md` / `.ja.md` | あり | モジュール一覧に `verdict_history.py` を追加。`resolve-verdict` の規則の近くに、artifact を読まない別のコマンドであることを書く |
| `CHANGELOG.md` | あり | コマンドの追加、`dev-small` の 2 点の変化、更新後の skill がこの版の kaji を必要とすること |
| `.claude/skills/_shared/rebuttal.md` | なし | § 6 の規則は変わらない |
| `docs/adr/` | なし | ADR 008 決定 3 の適用で、新しい技術選定はない。ADR 013 の consumer の表は 2026-11 時点の調査の記録なので書き換えない |
| `docs/reference/`、`AGENTS.md` | なし | コーディング規約と開発手順は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| marker の正本 | `kaji_harness/providers/markers.py`（`_VERDICT_MARKER_RE`、`parse_kaji_verdict_marker()`） | 1 行全体を `fullmatch` で照合し、メタデータのキーが重複すれば `None` を返す |
| 既存の読み取りコマンド | `kaji_harness/commands/issue.py`（`resolve_latest_verdict()`、`_handle_issue_resolve_verdict()`） | 1 つの step の最新 1 件を返し、marker がなければ artifact を読む。終了コード 4〜7 の定義 |
| コメントの取得 | `kaji_harness/providers/github.py`（`list_issue_comments_all()`、`_gh_json_slurp()`） | 全ページを取得する。`gh` の失敗と不正な JSON は `GitHubProviderError`。辞書でない要素は捨て、欠けた本文は空文字にする（`_parse_rest_comment()`）ため、`read-verdicts` には使わない |
| 以前のブロック | `76cdcc4b` の `.claude/skills/*/SKILL.md`（対象は「入力」の表） | 移す規則の原本 |
| 差し戻しの規則 | `.claude/skills/_shared/rebuttal.md` § 6 | 「Count those from past workflow runs too」「If fetching fails, do not treat it as the first time with an unknown count; `ABORT`」。受け手ごとの処理済みの条件の表 |
| ADR 008 | `docs/adr/008-no-backward-compat-layer.md` 決定 3 | 「スキルを跨ぐ契約は SKILL.md の散文ではなく CLI / harness 層（コード）に置く」 |
| ADR 013 | `docs/adr/013-verdict-comment-publication.md` の consumer の表 | `dev-small` の照合はメタデータの追加に「耐えない」 |
| verdict marker の契約 | `docs/dev/shared_skill_rules.md` § Verdict marker contract | 正本は CLI のコードで、この節は案内という位置づけ |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義、常設テストと変更固有の検証の区別 |
| GitHub REST API | https://docs.github.com/en/rest/issues/comments | Issue コメントの一覧は ID の昇順で返る。投稿順の根拠 |
| jq 1.7 マニュアル | https://jqlang.org/manual/v1.7/ | `capture`、`test`、`rtrimstr`。以前のブロックの動作の確認に使った |

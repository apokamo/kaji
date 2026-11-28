---
description: 第2層。査読で挙がった既出指摘が解消されたかと、修正による退行だけを確認する。それ以外の新規指摘は行わない（レビュー収束のため）。全指摘が閉じ退行が無ければ PASS（report へ）、残りがあれば RETRY（fix へ）。
name: incident-verify
---

# Incident Verify（確認）

修正後の調査 artifact について、**既出指摘（残件表）が閉じたかと、修正による退行**だけを確認する。

> **重要**: 前回の指摘とも修正とも関係のない新規指摘は判定に含めない。これはレビューサイクルの収束を保証するため。
> 反論の判定・結果区分・退行の扱いの正本は [_shared/rebuttal.md](../_shared/rebuttal.md)。本 skill では
> **修正による退行を判定に含める**（`RETRY`）。

**ワークフロー内の位置**: fix → **verify** →（PASS: report / RETRY: fix）

## 入力

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 対象インシデントイシュー ID |
| `issue_ref` | str | 人間可読の Issue 参照 |
| `step_id` | str | 現在のステップ ID |
| `cycle_count` / `max_iterations` | int | サイクル内ステップのため注入される |

手動実行時は `$ARGUMENTS` 第 1 トークンを `issue_id` とする。

## 共通ルール

`.claude/skills/incident-investigate/SKILL.md` § 全 incident-* skill 共通ルールに従う。

## verify と review の違い

| 項目 | review | verify |
|------|--------|--------|
| 目的 | 反証・独立検証を伴うフル査読 | 既出指摘の確認と修正による退行の確認 |
| 新規指摘 | する | **修正による退行のみ**（判定に含める） |
| 確認範囲 | 調査 artifact 全体 | 処置表の行と、修正で変わった箇所 |

## 実行手順

### Step 1: 指摘と対応の取得

artifact root を解決する（共通ルール参照。以降のパスはこの絶対 root 基準）:

```bash
ART="$(kaji config artifacts-dir)"
kaji issue view [issue_id] --comments
```

直近の `step=fix` の修正報告の **処置表** と、その見出しにある入力コメント（最新の `step=review` または
`step=verify` の `RETRY` コメントの残件表。`指摘 N` / `退行 N` / 子 ID を含む全 ID）を突き合わせる
（[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。処置表の版の行にある artifact の修正後 `sha256sum` を、
現在の `sha256sum "$ART/[issue_id]/investigation/report.md"` と照合し、食い違えば「報告と実物の不一致」とする。
続けて、処置表の「修正前本文の写し」（`$ART/[issue_id]/investigation/versions/report.<修正前 sha256>.md`）の
`sha256sum` を修正前の値と照合し、一致すれば写しと現在の本文を比べる（修正で変わった箇所の特定と、
修正による退行の判定に使う）:

```bash
diff -u "$ART/[issue_id]/investigation/versions/report.<修正前 sha256>.md" "$ART/[issue_id]/investigation/report.md"
```

写しの記録が処置表に無い場合は § 1.4 の **未記録** として該当行を `未解消 / 残存` とする。記録はあるが写しが無い、
または写しの sha256 が修正前の値と食い違う場合は § 1.4 の **参照不能** として扱う（比較による退行の判定をせず、
報告に「修正前の版を参照できない: 退行の確認対象外」と記録する）。
処置表・版が欠けている場合は § 1.4 に従い該当行を `未解消 / 残存` とする。

**さらに、調査 artifact 本体（`$ART/[issue_id]/investigation/report.md`）を必ず再読込する**。
fix コメントの主張だけで解消判定してはならない。fix が「citation を追加した / conclusion を
見直した」と報告していても、artifact 本体に実際に反映されているかを本文で確認する
（未反映のまま report へ進むと stale な報告が最終提案として publish される）。

### Step 2: 処置表の行ごとの判定

処置表の行（ID。子 ID は子ごと）ごとに [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 の 3 観点
（論理・技術・トレードオフ）で判定し、結果区分（`修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` /
`反論不採用 / 残存` / `一部採用`）で記録する。

- `同意` の行を `修正済み` にするのは、修正内容が指摘意図を満たし（追加 citation・再現結果が受理基準を満たす等）、
  **かつ** artifact 本体（`report.md`）に該当修正が実在する場合だけ。fix コメントの主張と artifact 本文が
  食い違う場合は `未解消 / 残存` とする。
- `反論` の行は、主張した条件と証跡・代わりの案・残るリスクを確かめる。

修正で変わった箇所が新しく持ち込んだ `Must Fix` 相当の欠陥は **修正による退行**（`退行 N`）として元の指摘と
区別して記録し、**判定に含める**。前回の指摘とも修正とも関係のない発見は判定に含めず、
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § 確認側での使い方 に従って報告だけする。

### Step 3: 確認結果のコメント投稿

処置表の行ごとの結果区分の表と、`RETRY` の場合は残件表（`| ID | 要旨 | 根拠 | 由来 |`。閉じていない行と
修正による退行）を載せてコメント投稿する。verdict マーカーを無条件付与する。

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify --verdict-status <STATUS> \
  --body-file <確認結果 markdown>
```

## Verdict 出力

---VERDICT---
status: PASS
reason: |
  全指摘が 修正済み または 反論採用 / 指摘撤回 で、修正による退行は無い
evidence: |
  指摘 1..N を処置表の行ごとに判定。残存 0 件、退行 0 件
suggestion: |
---END_VERDICT---

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 全行が `修正済み` または `反論採用 / 指摘撤回` で、修正による退行が無い（report へ） |
| RETRY | `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の残りが 1 件以上、または修正による退行が 1 件以上（fix へ戻す） |
| ABORT | 前提崩壊（対象が非インシデント等） |

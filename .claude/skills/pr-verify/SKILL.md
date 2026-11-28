---
description: PR レビュー修正が適切に行われたかを確認する。新規指摘は修正による退行に限る（レビュー収束のため）。
name: pr-verify
---

# PR Verify

> **重要**: このスキルは修正を行ったセッションとは **別のセッション** で実行することを推奨します。
> 同一セッションで実行すると、修正時のバイアスが確認判断に影響する可能性があります。

PR レビュー修正後の確認を行う。

**重要**: このスキルは「指摘事項が適切に修正されたか」と、その修正が持ち込んだ **修正による退行** だけを確認する。
前回の指摘とも修正とも関係のない新規指摘は判定に含めない。これはレビューサイクルの収束を保証するためである。

反論の判定・結果区分・退行の扱いの正本は [_shared/rebuttal.md](../_shared/rebuttal.md)。本 skill では
**修正による退行を判定に含める**（`RETRY`）。退行は既出スレッドに属さないため、Step 3.5 のスレッド集約の母集団に入れない。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| `/pr-fix` 後の修正確認 | ✅ 必須 |
| 新規レビューが必要な場合 | ❌ PR 上で直接レビューを実施 |
| `provider.type='github'` 配下 | ✅ 受理（gh CLI 経由） |

**ワークフロー内の位置**: i-pr → [PR review] → (pr-fix → **pr-verify**) → close

## 引数

```
$ARGUMENTS = <issue_id>
```

- Issue 番号を受け付ける（関連 PR を自動解決する）

### コンテキスト変数

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照 |
| `provider_type` | str | `github`（現行唯一の provider）。Step 0 のガード判定に使用 |
| `default_branch` | str | default branch 名（`main` 等）。Step 3.5 の一時ディレクトリ解決（`_shared/skill-tmp-resolve.md`）に使用。手動起動では注入されないため、Step 3.5 で `kaji config default-branch` から取得する |

### 解決ルール

コンテキスト変数 `issue_id` が存在すればそちらを使用。
なければ `$ARGUMENTS` の第1引数を `issue_id` として使用。

`issue_ref` はハーネス経由ではプロンプトに自動注入される（`prompt.py` 側で provider 別に整形）。手動実行時は `issue_id` から `#<issue_id>` を導出する。

`pr_id` / `pr_ref` はハーネス経由ではプロンプトに自動注入される（`runner.py` の `_resolve_pr_context_safe` が `GitHubProvider.resolve_pr_context()` 経由でブランチから PR を逆引きして展開する）。手動実行時、および auto-resolve が失敗した（branch 未 push / PR 未作成）場合は Step 1 で fallback として `kaji pr list --head` から取得する。`pr_ref` は `gh:<pr_id>` 形式で組み立てる（`kaji_harness/providers/models.py` `PRContext` 準拠）。

## 前提知識の読み込み

変更対象に応じて、以下のドキュメントを Read ツールで読み込んでから作業を開始すること。

1. **テスト規約**: `docs/dev/testing-convention.md`
2. **コーディング規約**: `docs/reference/python/python-style.md`（型ヒント、docstring 等）
3. **エラーハンドリング**: `docs/reference/python/error-handling.md`

## verify と新規レビューの違い

| 項目 | 新規レビュー | verify |
|------|-------------|--------|
| 目的 | フルレビュー | 修正確認のみ |
| 新規指摘 | する | **修正による退行のみ**（判定に含める） |
| 確認範囲 | コード全体 | 処置表の行と、修正差分 |
| 使用タイミング | 初回レビュー | pr-fix 後 |

## 共通ルール

- [_shared/rebuttal.md](../_shared/rebuttal.md) — 処置表・反論の判定・結果区分・修正による退行の扱い（正本）
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール（§ 確認側での使い方）

## 実行手順

### Step 0: provider check

本 Skill は forge provider 専用。最初に `provider_type` を解決し、
`github` 以外なら **以降のステップに進まず ABORT verdict を出力して終了** する。

**手順**:

1. **`provider_type` の解決**（ハーネス注入 → 手動 fallback の優先順）:

   ```bash
   PROVIDER_TYPE="${provider_type:-$(kaji config provider-type 2>/dev/null || true)}"
   ```

   `|| true` は手動実行で `[provider]` 不在時に `kaji config provider-type` が
   exit 2 を返しても shell 全体を落とさないため。空文字に縮退する。

2. **判定と verdict 出力**:

   - `PROVIDER_TYPE` が `github` → Step 1 に進む
   - `PROVIDER_TYPE` がそれ以外（空文字 / 不明値）→ 以下の ABORT verdict を
     出力して終了:

     ```text
     ---VERDICT---
     status: ABORT
     reason: |
       pr-verify could not resolve provider_type.
     evidence: |
       provider_type was not injected and `kaji config provider-type` failed
       (likely missing `[provider]` section in .kaji/config.toml).
     suggestion: |
       Add `[provider]` to .kaji/config.toml. See docs/cli-guides/github-mode.md.
     ---END_VERDICT---
     ```

> **重要**: ABORT verdict は **shell の `exit` に任せず agent 自身が stdout に
> 出力する**こと。workflow runner はその verdict を読み取って `on: ABORT: end`
> で workflow を終わらせる。

### Step 1: コンテキスト取得

1. **PR の特定**:
   `pr_id` / `pr_ref` はハーネス注入時にプロンプトへ展開済み（`{{pr_id}}` / `{{pr_ref}}`）。手動実行、または auto-resolve が失敗した場合のみ fallback として Issue 本文の `> **Branch**:` 行からブランチ名を取得し:

   ```bash
   PR_JSON=$(kaji pr list --head "[branch_name]" --json number,title --jq '.[0]')
   pr_id=$(echo "$PR_JSON" | jq -r '.number')
   pr_ref="gh:${pr_id}"
   ```

2. **Worktree パスの解決**:
   [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) の手順に従い、Worktree の絶対パスを取得。

3. **前回の指摘と対応報告の取得**:

   ```bash
   kaji pr view [pr_id] --comments
   kaji pr reviews [pr_id] --jq '.[] | {user: .user.login, state: .state, body: .body}'
   kaji pr review-comments [pr_id] --jq '.[] | {id: .id, in_reply_to_id: .in_reply_to_id, path: .path, line: .line, body: .body, user: .user.login}'
   ```

   最新の「レビュー指摘への対応報告」コメント（全体サマリー）の **処置表** と、その見出しにある入力（PR 上の最新の
   Changes Requested、または最新の pr-verify 結果の残件表）を確認する（[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。
   処置表・版が欠けている場合は § 1.4 に従い該当行を `未解消 / 残存` とする。インラインの指摘は `id` と
   `in_reply_to_id` を控えておく（Step 3.5 でどの指摘がどのスレッドに属するかを対応付けるため）。

4. **修正差分の確認**:

   処置表の版の行（修正前 SHA → 修正後 SHA）を基点にする（直前 1 commit を基点にしない）。

   ```bash
   cd [worktree_dir] && git log --oneline -5
   cd [worktree_dir] && git diff <修正前 SHA>..<修正後 SHA>
   ```

   同じ SHA（全件反論で commit なし）なら差分なし。修正後 SHA が HEAD と異なる場合は「報告と実物の不一致」とし、
   該当行を `未解消 / 残存` とする。

### Step 2: 修正確認

#### 2.1 処置表の行ごとの判定

処置表の行（ID。子 ID は子ごと）ごとに [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 の 3 観点
（論理・技術・トレードオフ）で判定し、結果区分（`修正済み` / `未解消 / 残存` / `反論採用 / 指摘撤回` /
`反論不採用 / 残存` / `一部採用`）で記録する。

- `同意` の行: 修正が指摘意図を満たしているか
- `反論` の行: 主張した条件と証跡・代わりの案・残るリスクを確かめる。反論を無視してはならない

#### 2.2 修正による退行の確認（判定に含める）

修正差分が新しく持ち込んだ `Must Fix` 相当の欠陥は **修正による退行** として、元の指摘と区別して `退行 N` の
番号で記録し、**判定に含める**（`RETRY`）。退行は既出スレッドに属さないため残件表の行として本文に載せ、
スレッド集約（Step 3.5）の母集団には入れない。修正で変えた箇所の `Should Fix` 相当は報告に残すが差し戻しの理由にしない。

#### 2.3 無関係な新しい発見

前回の指摘とも修正とも関係のない発見は **判定に含めず**、
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § 確認側での使い方 に従って報告だけする。

### Step 3: 品質チェック

```bash
cd [worktree_dir] && source .venv/bin/activate && make check
```

### Step 3.5: 確認済みスレッドの解決

Step 2 の判定に従い、確認済みのインライン指摘のレビュースレッドを
`kaji pr resolve-thread` で解決する。`resolveReviewThread` はコメント単体ではなく
**スレッド全体**を解決するため、判定単位は指摘、副作用の単位はスレッドとし、
指摘ごとの判定をスレッドごとに集約してから実行する。

**集約手順**:

1. 今回の verify 対象の既出指摘のうち、インラインレビューコメントに対応するものを列挙する。
   インラインでない指摘（PR 会話欄のコメント・review 本文）はスレッドが存在しないため対象外。
2. 各指摘を、そのコメントが属するスレッドの **根コメント ID** でグループ化する
   （Step 1-3 で控えた `in_reply_to_id` が null ならその `id`、そうでなければ `in_reply_to_id`）。
3. グループ内の **すべての** 指摘が `修正済み` または `反論採用 / 指摘撤回`（Step 2.1）なら、
   そのスレッドを解決対象とする。
4. グループ内に 1 件でも `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` が残るなら、そのスレッドは
   resolve を実行せず **開いたまま** にする（閉じていない指摘まで閉じないため）。

- `修正による退行`（`退行 N`）はスレッドに属さないため、集約の母集団に入れない。集約の母集団は既出指摘だけである。
- レビュアー（Codex bot / `/review` / 人間）で区別しない。
- 判定全体が Approve でも Changes Requested でも、解決対象のスレッドは解決する（集約はスレッドごと）。

**判定例**:

| ケース | 既出指摘と判定 | resolve の実行 |
|-------|---------------|----------------|
| 同一スレッドで混在 | スレッド T の根の指摘 A = `修正済み`、T の返信の指摘 B = `未解消 / 残存` | なし（T は開いたまま。表に「未解決のまま: B `未解消 / 残存`」） |
| 同一スレッドで全件閉じた | T の A = `修正済み`、B = `反論採用 / 指摘撤回` | T の根コメント ID で 1 回 |
| 別スレッドで混在 | スレッド T1 の A = `修正済み`、スレッド T2 の B = `未解消 / 残存` | T1 の根コメント ID で 1 回だけ。T2 は開いたまま |
| 一部採用・反論不採用 | T の A = `一部採用`（または `反論不採用 / 残存`） | なし（T は開いたまま） |
| 修正による退行 | T の A = `修正済み`、修正による退行 1 件（スレッドに属さない） | T の根コメント ID で 1 回（退行は母集団に入れない。本文の残件表に載せる） |

**一時ディレクトリの解決**: 解決対象のスレッドが 1 件以上あるときだけ、実行の前に
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) の手順で stderr の保存先
`[skill_tmp_dir]` を **1 回だけ** 解決し、各スレッドのブロックで使い回す（0 件なら解決しない）。
解決に失敗した（非 0 終了・stdout 空）場合は resolve-thread を実行せず、解決対象の各スレッドを
「失敗: 一時ディレクトリを解決できない」として Step 4 の表と Step 5 の完了報告に転記する（verdict は変えない）。

解決手順に渡す `[default_branch]` は次のとおり決める。

- コンテキスト変数 `default_branch` が注入されている（harness 経由）: その値を使う。
- 注入されていない（手動の `/pr-verify <issue_id>`）: 解決手順の前に次のコマンドを worktree で 1 回実行し、
  標準出力の 1 行（`.kaji/config.toml` と overlay から決まる `provider.github.default_branch`。未設定なら `main`）を
  `[default_branch]` として使う。`main` を仮定して代入しない（既定ブランチが `main` 以外の repo では
  default branch の checkout を特定できず、解決に失敗する）。

```bash
cd [worktree_dir] && kaji config default-branch
```

このコマンドが非 0 終了、または標準出力が空のときは、一時ディレクトリの解決に失敗した場合と同じく扱う
（resolve-thread を実行せず「失敗: 一時ディレクトリを解決できない」と転記し、verdict は変えない）。

**実行**: 解決対象のスレッドごとに **1 回だけ**、根コメント ID で実行する。
Bash の呼び出しごとにシェル状態は消えるため、stderr の保存先はこのブロック内で作る（ブロックをまたいで変数を渡さない）。

```bash
err_file=$(mktemp "[skill_tmp_dir]/resolve-thread-stderr.XXXXXX") \
  || { echo "[root_comment_id]: 失敗 (stderr の保存先を作成できない)"; exit 1; }
if out=$(kaji pr resolve-thread [pr_id] --comment [root_comment_id] 2>"$err_file"); then
  echo "[root_comment_id]: $(printf '%s\n' "$out" | jq -r .result) (rc=0)"   # resolved / already_resolved
else
  rc=$?
  echo "[root_comment_id]: 失敗 (rc=$rc): $(head -n 3 "$err_file" | tr '\n' ' ')"
fi
rm -f "$err_file"
```

- 成功時（rc=0）は CLI の JSON 1 行の `result` を出す（`resolved` = 今回解決 / `already_resolved` = 解決済みで書き込みなし）。
- 失敗時（rc≠0。2 = コメントが PR のスレッドに無い、3 = 権限不足・API 失敗等）は CLI の終了コードと
  stderr の先頭 3 行（空白で連結した 1 行）を出す: verdict は変えない。
  根コメント ID と stderr の要旨を控え、Step 4 の表と Step 5 の完了報告に転記する。再試行やループはしない。
- `失敗 (stderr の保存先を作成できない)` のときは CLI を起動していない。失敗時と同様に転記し、verdict は変えない。

### Step 4: 確認結果の投稿と PR レビュー状態の更新

判定結果に応じて、GitHub の正式なレビュー状態を更新する。

#### Approve の場合

```bash
kaji pr review [pr_id] --approve --body-file - <<'EOF'
## PR レビュー修正確認結果

### 処置表の判定

- 入力: <対応報告の URL>（入力の残件表: <URL>）
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` | (なぜ解消と判断したか) |
| 指摘 2 | `反論採用 / 指摘撤回` | (論理・技術・トレードオフの判定) |

### レビュースレッドの解決

| 根 comment ID | 含まれる指摘と判定 | 結果 |
|---------------|--------------------|------|
| (ID) | (指摘 1: `修正済み`) | resolved / already_resolved / 失敗: (理由) / 未解決のまま: (残っている指摘と判定) |

### 判定外の観察（参考情報）

> **注意**: 以下は前回の指摘とも修正とも関係のない発見で、今回の判定には影響しません。

| 発見事項 | 重要度 | 推奨対応 |
|----------|--------|----------|
| (問題の概要) | 高/中/低 | 別 Issue 起票 / 次フェーズ / 将来検討 |

### 品質チェック

- `make check`: PASS
EOF
```

#### Changes Requested の場合

```bash
kaji pr review [pr_id] --request-changes --body-file - <<'EOF'
## PR レビュー修正確認結果

### 処置表の判定

- 入力: <対応報告の URL>（入力の残件表: <URL>）
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 結果 | 理由 |
|------|------|------|
| 指摘 1 | `修正済み` | (なぜ解消と判断したか) |
| 指摘 2 | `未解消 / 残存` | (なぜ解消していないか) |
| 指摘 3 | `反論不採用 / 残存` | (満たさない観点と理由) |
| 指摘 4 | `一部採用` | (採用した部分と残る最小の修正) |
| 退行 1 | （判定に含める） | (どの処置表の行の修正が持ち込んだか) |

### 残件表

| ID | 要旨 | 根拠 | 由来 |
|----|------|------|------|
| 指摘 2 | (求める最小の修正) | (path と版。inline の指摘は入力の残件表の inline comment ID を引き継ぐ) | `未解消 / 残存` |
| 退行 1 | (欠陥の内容。スレッドに属さない) | (処置表の行・path と版) | `退行` |

### レビュースレッドの解決

| 根 comment ID | 含まれる指摘と判定 | 結果 |
|---------------|--------------------|------|
| (ID) | (指摘 1: `修正済み`) | resolved / already_resolved / 失敗: (理由) |
| (ID) | (指摘 2: `未解消 / 残存`) | 未解決のまま: (残っている指摘と判定) |

### 品質チェック

- `make check`: PASS / FAIL
EOF
```

### Step 5: 完了報告

以下の形式で報告すること。

```
## PR レビュー修正確認完了

| 項目 | 値 |
|------|-----|
| PR | [pr_ref] |
| Issue | [issue_ref] |
| 判定 | Approve / Changes Requested |

### 解決できなかったスレッド

| 根 comment ID | 理由 |
|---------------|------|
| (ID) | (resolve-thread の失敗理由。stderr の要旨) |

（失敗が無ければ「なし」と書く。開いたままにしたスレッドはここに含めない）

### 次のステップ

- Approve: `/issue-close [issue_id]` で PR マージ & クリーンアップ
- Changes Requested: `/pr-fix [issue_id]` で再修正
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること。

```
---VERDICT---
status: PASS
reason: |
  修正が適切に行われている
evidence: |
  全指摘事項の修正を確認、make check 通過
suggestion: |
---END_VERDICT---
```

**重要**: verdict は **stdout にそのまま出力** すること。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | Approve（全行が `修正済み` または `反論採用 / 指摘撤回` で、修正による退行が無い） |
| RETRY | `未解消 / 残存` / `反論不採用 / 残存` / `一部採用` の残りが 1 件以上、または修正による退行が 1 件以上 |
| ABORT | 重大な問題 / Step 0 で provider mismatch |

スレッド解決の成否は status に影響しない。status は修正確認の結果だけで決める
（解決できなかったスレッドは Step 4 の確認結果コメントと Step 5 の完了報告に残し、workflow は進める）。

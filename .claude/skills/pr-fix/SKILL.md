---
description: PR 上のレビューコメントに基づきコード修正・コミット・レビュー返信を行う。
name: pr-fix
---

# PR Fix

PR 上のコードレビューコメントに基づき、修正対応を行う。
指摘を盲目的に受け入れるのではなく、技術的な妥当性を検討し、修正と反論を使い分ける。

## いつ使うか

| タイミング | このスキルを使用 |
|-----------|-----------------|
| PR にレビューコメント（Changes Requested 等）が付いた後 | ✅ 必須 |
| PR 作成前（Issue ワークフロー内のレビュー） | ❌ `/issue-fix-code` を使用 |
| `provider.type='github'` 配下 | ✅ 受理（gh CLI 経由） |

**ワークフロー内の位置**: i-pr → [PR review] → (**pr-fix** → pr-verify) → close

## 引数

```
$ARGUMENTS = <issue_id>
```

- Issue 番号を受け付ける（関連 PR を自動解決する）

### コンテキスト変数

| 変数 | 型 | 説明 |
|------|-----|------|
| `issue_id` | str | 正規化済み Issue ID（GitHub 数値） |
| `issue_ref` | str | 人間可読の Issue 参照（GitHub では `#<issue_id>`） |
| `provider_type` | str | `github`（現行唯一の provider）。Step 0 のガード判定に使用 |
| `git_remote` | str | git remote 名（`provider.<type>.git_remote` config から解決。未指定時のフォールバックは `kaji_harness/config.py` 定義）。Step 4 の `git push` 引数に使用 |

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

## 共通ルール

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — 作業中に発見した無関係な問題の報告ルール
- [_shared/rebuttal.md](../_shared/rebuttal.md) — 処置表・反論の条件・残件表の受け渡し（反論の扱いの正本）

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
       pr-fix could not resolve provider_type.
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

3. **レビューコメントの取得**:

   ```bash
   kaji pr view [pr_id] --comments
   kaji pr reviews [pr_id] --jq '.[] | {id: .id, user: .user.login, state: .state, submitted_at: .submitted_at, body: .body}'
   kaji pr review-comments [pr_id] --jq '.[] | {id: .id, pull_request_review_id: .pull_request_review_id, in_reply_to_id: .in_reply_to_id, path: .path, line: .line, body: .body, user: .user.login}'
   ```

   **注意**: この取得は PR の状況を確かめるためのもので、返信先の一覧ではない（古いレビュー・別のレビュー・
   返信・閉じた指摘のコメントも含む）。Step 5.1 の返信先は、下の入力（残件表、または外部レビューの対応付け）の
   行に結び付いた inline comment ID だけとする。

   `kaji pr reviews` / `kaji pr review-comments` は GitHub API の最初の 1 ページ（既定 30 件）だけを返す
   （古い順。2 ページ目以降は取得しない）。下の外部レビューの対応付けでは、1 ページ目が埋まった場合を扱う。

   **入力（残件表）**: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2 に従い、PR 上の最新の Changes Requested
   1 件を入力にする。`pr-verify` の結果コメントが最新なら、その残件表だけを入力にする（それより前の報告は読まない）。
   スレッドに属さない `退行 N` は残件表の行として本文に載る。修正開始時の HEAD を修正前 SHA として控える。
   残件表の行の根拠にある inline comment ID（`/review` が書いた ID と、`pr-verify` が閉じていない行に引き継いだ ID）を、
   その行の返信先として控える。

   **残件表を持たない外部レビューの対応付け**: 最新の Changes Requested が `/review` 以外（人や外部 bot）で残件表を
   持たない場合は、レビュー ID で対象のレビューと inline comment を結び付けてから番号を振る。レビュアー名や
   投稿時刻では結び付けない（同じレビュアーが複数回 Changes Requested を出すと、どのレビューの指摘か判別できないため）。

   1. `kaji pr reviews` / `kaji pr review-comments` で PR のレビューと inline comment を取得する。
      取得が失敗した場合、またはどちらかが 30 件以上（1 ページ目が埋まり、2 ページ目以降の有無を確かめられない）
      の場合は、一部だけで選ばないよう ABORT する。30 件以上の PR は人が最新の Changes Requested と所属する
      inline comment を確認して対応付ける
   2. `state == "CHANGES_REQUESTED"` のうち `submitted_at`（同時刻なら `id`）が最新のレビューの `id` を `REVIEW_ID` とする
   3. inline comment のうち `pull_request_review_id == REVIEW_ID` かつ `in_reply_to_id == null`
      （スレッドの根コメント）のものだけを、そのレビューの inline 指摘とする。別のレビューに属するコメントと
      返信は番号を振る対象に入れない
   4. そのレビューの本文の指摘を上から順に、続けて 3. の inline comment を `id` の昇順に、
      `指摘 1`、`指摘 2` … と番号を振って入力の残件表とする（1 つの指摘が本文と inline の両方にある場合は
      1 行にまとめ、根拠に両方を書く）

   ```bash
   # rebuttal: pr-fix-external-review
   # kaji pr reviews / review-comments は最初の 1 ページ（既定 30 件、古い順）だけを返す。
   # 30 件以上なら 2 ページ目以降に最新のレビューや根コメントがありうるため、一部だけで選ばず ABORT する
   MAPPING_EVIDENCE='kaji pr reviews / review-comments が失敗した、または state が CHANGES_REQUESTED のレビューが無かった'
   MAPPING_SUGGESTION='PR のレビュー状態と kaji の接続を確認してから /pr-fix [issue_id] を再実行する'
   abort_mapping() {
     printf '%s\n' '---VERDICT---' 'status: ABORT' 'reason: |' \
       '  対応付ける Changes Requested のレビューと inline comment を特定できない。' \
       'evidence: |' "  ${MAPPING_EVIDENCE}" \
       'suggestion: |' "  ${MAPPING_SUGGESTION}" \
       '---END_VERDICT---'
     exit 1
   }
   abort_full_page() {
     MAPPING_EVIDENCE='kaji pr reviews / review-comments が 30 件以上を返した（1 ページ目が埋まり、2 ページ目以降の有無を確かめられない）'
     MAPPING_SUGGESTION='人が PR 上で最新の Changes Requested と所属する inline comment を確認し、入力の対応付けを作ってから /pr-fix [issue_id] を再実行する'
     abort_mapping
   }
   REVIEW_ID=$(kaji pr reviews [pr_id] --jq 'if length >= 30 then "FULL_PAGE" else ([.[] | select(.state == "CHANGES_REQUESTED")] | if length == 0 then "NONE" else (sort_by(.submitted_at, .id) | last | .id | tostring) end) end') || REVIEW_ID=""
   # FULL_PAGE（1 ページ目が埋まった）・空文字（取得失敗）・NONE（Changes Requested が無い）・数字以外なら、
   # 別のレビューの指摘を拾わないよう ABORT
   case "$REVIEW_ID" in
     FULL_PAGE) abort_full_page ;;
     ''|NONE|*[!0-9]*) abort_mapping ;;
   esac
   REVIEW_BODY=$(kaji pr reviews [pr_id] --jq ".[] | select(.id == ${REVIEW_ID}) | {id: .id, user: .user.login, submitted_at: .submitted_at, body: .body}") || abort_mapping
   ROOT_COMMENTS=$(kaji pr review-comments [pr_id] --jq "if length >= 30 then \"FULL_PAGE\" else ([.[] | select(.pull_request_review_id == ${REVIEW_ID} and .in_reply_to_id == null)] | sort_by(.id) | .[] | {id: .id, path: .path, line: .line, body: .body}) end") || abort_mapping
   [ "$ROOT_COMMENTS" != "FULL_PAGE" ] || abort_full_page
   # 返信先（Step 5.1）は、このレビューに属する根コメントの ID だけ
   REPLY_IDS=$(printf '%s\n' "$ROOT_COMMENTS" | jq -s -r 'map(.id | tostring) | join(" ")') || abort_mapping
   printf '%s\n' "$REVIEW_BODY"
   [ -z "$ROOT_COMMENTS" ] || printf '%s\n' "$ROOT_COMMENTS"
   printf 'REPLY_IDS=%s\n' "$REPLY_IDS"
   ```

   この対応表（`REVIEW_ID`、`指摘 N` ↔ 本文の項目 / inline comment ID）を処置表の前に「入力の対応付け」として載せ、
   以後の確認はこの ID で行う。`REPLY_IDS` が Step 5.1 の返信先になる。

4. **現状把握**:
   指摘されている該当コード周辺を確認する。

### Step 2: 対応方針の検討

残件表の行ごとに **1つずつ** `同意` か `反論` を決め、[_shared/rebuttal.md](../_shared/rebuttal.md) に従い処置表を作る。

- 処置表の書式・版・子 ID の分割: § 1.1 / § 1.2
- 反論してよい条件: § 2（条件に当たらない反論はしない）
- `反論` の行に書くこと: § 3
- 人の判断が要る指摘（未決の one-way door を含む）は反論にせず `ABORT` で返す

### Step 3: 修正の実行

1. **コード修正**:
   `同意` の行だけコードを修正する。`反論` の行は修正しない。

2. **品質チェック（コミット前必須）**:

   ```bash
   cd [worktree_dir] && source .venv/bin/activate && make check
   ```

   **すべてパスするまでコミットしてはならない**。

### Step 4: コミット & プッシュ

```bash
cd [worktree_dir] && git add . && git commit -m "fix: address PR review feedback for [issue_ref]"
cd [worktree_dir] && git push [git_remote]
```

すべての行が `反論` で差分が無い場合は commit を作らない（処置表の版は修正前と修正後に同じ SHA を書く）。

### Step 5: PR にレビュー返信

#### 5.1 インラインコメントへの thread 返信

返信先は、処置表の行のうち入力に inline comment ID が結び付いているものの、その ID だけとする
（[_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2）。

- 入力が残件表（`/review` の Changes Requested、または `pr-verify` の結果）: その行の根拠にある inline comment ID
- 入力が外部レビューの対応付け: Step 1.3 の `REPLY_IDS`（最新の Changes Requested に属する根コメント）のうち、
  その行に対応付けた ID

Step 1.3 の一般取得（`kaji pr review-comments`）で見えるだけのコメント（古いレビュー・別のレビュー・返信・
閉じた指摘）には返信しない。処置表に行が無い ID にも返信しない。

```bash
kaji pr reply-to-comment [pr_id] --to [comment_id] --body "(処置表の行の要約)"
```

返信した comment ID は処置表の証跡に書く。`pr-verify` はこの ID でスレッドを集約し、`RETRY` の場合は閉じていない行の
根拠に同じ ID を引き継ぐ（次の `pr-fix` の返信先になる）。

- **`同意` の行**: 修正内容を簡潔に説明し、コミットハッシュを添える
- **`反論` の行**: 処置表の理由と証跡の要約を返信する
- **スレッドに属さない `退行 N`**: スレッド返信はせず、5.2 の全体サマリーの処置表で答える

#### 5.2 全体サマリーの投稿

top-level PR コメントとして全体サマリーを投稿する:

```bash
kaji pr comment [pr_id] --body-file - <<'EOF'
## レビュー指摘への対応報告

### 処置表

- 入力: <入力にした残件表のコメント URL（Changes Requested または pr-verify の結果コメント）>
- 入力の対応付け（残件表を持たない外部レビューの場合だけ）: `指摘 1` = 本文の項目 1 / `指摘 2` = inline comment <ID> …
- 版: 修正前 <SHA> → 修正後 <SHA>

| 指摘 | 処置 | 理由 | 証跡 |
|------|------|------|------|
| 指摘 1: (要旨) | 同意 | (なぜ直すか) | (path:line、commit SHA、返信したスレッドのコメント ID) |
| 指摘 2: (要旨) | 反論 | 条件 N | 証跡: … 代わりの案: … 残るリスク: … |

### 品質チェック

- `make check`: PASS

### 次のステップ

`/pr-verify [issue_id]` で修正確認をお願いします。
EOF
```

### Step 6: 完了報告

以下の形式で報告すること。

```
## PR レビュー対応完了

| 項目 | 値 |
|------|-----|
| PR | [pr_ref] |
| Issue | [issue_ref] |
| 同意 | N 件 |
| 反論 | M 件 |

### 次のステップ

`/pr-verify [issue_id]` で修正確認を実施してください。
```

## Verdict 出力

実行完了後、以下の形式で verdict を出力すること。

```
---VERDICT---
status: PASS
reason: |
  修正完了
evidence: |
  残件表の全行を処置表に載せた、make check 通過
suggestion: |
---END_VERDICT---
```

**重要**: verdict は **stdout にそのまま出力** すること。

### status の選択基準

| status | 条件 |
|--------|------|
| PASS | 修正完了 |
| ABORT | 修正不可能 / Step 0 で provider mismatch |

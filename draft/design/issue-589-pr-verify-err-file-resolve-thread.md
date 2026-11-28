# [設計] pr-verify Step 3.5 の未設定 `$err_file` 修正と issue-close の `watch_labels_result` 記録欄追加

Issue: #589

## 概要

`pr-verify` Step 3.5 のスレッド解決ブロックが未設定の `$err_file` へ stderr をリダイレクトするため、`kaji pr resolve-thread` が一度も起動されない。これをブロック単体で完結する形に直し、あわせて `issue-close` Step 5.5.1 で記録する `watch_labels_result` を Step 6 の報告（PASS 経路）と ABORT の verdict（失敗経路）に記録する規定を追加する。

## 背景・目的

### Observed Behavior（OB）

1. **pr-verify Step 3.5**（`.claude/skills/pr-verify/SKILL.md` 223〜229 行、main `d48c6e9`）:

   ```bash
   if out=$(kaji pr resolve-thread [pr_id] --comment [root_comment_id] 2>"$err_file"); then
     echo "[root_comment_id]: $(echo "$out" | jq -r .result)"   # resolved / already_resolved
   else
     echo "[root_comment_id]: 失敗 (rc=$?): $(head -n 3 "$err_file")"
   fi
   ```

   `err_file` はこのブロックでも前のブロックでも代入されない。Claude Code の Bash tool は呼び出しごとに新しいシェルを起動するため、仮に別ブロックで代入しても届かない。空パスへのリダイレクトが失敗し、`kaji pr resolve-thread` は起動されず `失敗 (rc=1):` が出る。スレッドは開いたまま残る（失敗時に verdict は変えない規定なので workflow は止まらず、気づかれない）。
   - 観測証跡: #589 の review-ready コメント（CLI スタブ付きで実行し、スタブ呼び出し 0 回・stdout `456: 失敗 (rc=1):`）と [#504 の独立レビュー](https://github.com/apokamo/kaji/issues/504#issuecomment-7233554205)。
2. **issue-close Step 5.5.1 / Step 6**（`.claude/skills/issue-close/SKILL.md`）: Step 5.5.1（714 行）は `watch_labels_result` = 「skipped」/「mark-done 済み」/「失敗（要再実行）」を記録して「Step 6 で使用する」と定めるが、Step 6a の Issue コメント表（862〜882 行）、Step 6b の stdout 表（890〜904 行）、「Verdict 出力」節のいずれにも対応する欄がない。`grep -n 'watch_labels_result'` のヒットは 714 行の 1 件だけ。ABORT 経路（`mark-done` の exit 2 / 3）で値をどこに書くかの規定もない。

### Expected Behavior（EB）

Issue #589 本文「Expected Behavior（EB）」を正本とする（人間決定）。

- pr-verify: 同じ Bash ブロック内で stderr の保存先を確保し、成功・失敗の両経路で CLI を実際に起動して結果と CLI の終了コードを報告する。
- issue-close: 既存の「PASS 時だけ Issue コメントを投稿し、ABORT 時はコメントを投稿せず verdict を stdout に出して終了する」契約（Step 6a）を変えずに、値ごとに次へ記録する。

  | `watch_labels_result` | verdict | 記録先 |
  |---|---|---|
  | `skipped` / `mark-done 済み` | PASS | Step 6a の Issue コメント表と Step 6b の stdout 表の両方に「watch ラベル」行 |
  | `失敗（要再実行）` | ABORT | Issue コメントは投稿しない。ABORT verdict block の `evidence` に `watch_labels_result: 失敗（要再実行）` と `mark-done` の exit code、`suggestion` に `python -m kaji_harness.scripts.watch_labels mark-done [issue_id]` |

### 再現手順（Steps to Reproduce）

#### A. pr-verify Step 3.5

1. 一時ディレクトリに、呼び出しを記録して `{"result":"resolved"}` を出力する `kaji` スタブを置き、`PATH` の先頭に加える。環境変数 `err_file` は未設定にする。
2. Step 3.5 のブロックの `[pr_id]` / `[root_comment_id]` を `123` / `456` に置換し、`bash -c` で実行する。
3. スタブの呼び出し記録が 0 件、stdout が `456: 失敗 (rc=1):` になる（OB）。

#### B. issue-close の `watch_labels_result` 欄の欠落

1. `grep -n 'watch_labels_result' .claude/skills/issue-close/SKILL.md` を実行する。
2. ヒットが Step 5.5.1 の 1 行だけで、Step 6a / 6b の表・Verdict 出力節に対応する行がない（OB）。

### 根本原因（Root Cause）

- **A（なぜ）**: bash はリダイレクトをコマンド実行前に処理する。`2>"$err_file"` で `err_file` が空のとき、リダイレクト先が空文字列になり `No such file or directory` でリダイレクトが失敗し（`bash -c 'err_file=; out=$(echo hi 2>"$err_file"); echo rc=$?'` → `rc=1`、`echo` は実行されない）、そのコマンド（ここではコマンド置換内の `kaji`）は実行されない（GNU Bash Reference Manual § Redirections）。さらに `else` 節の `$?` は、リダイレクト失敗時は CLI の終了コードではなくリダイレクト失敗の 1 を表す。加えて `$?` を `echo` の引数の中で展開しているため、同じ行に別のコマンド置換を足すと順序依存で値が壊れやすい。
- **A（いつから）**: `git log -S'err_file' -- .claude/skills/pr-verify/SKILL.md` → `948c07a feat(pr): add kaji pr resolve-thread for #528`（2026-11-01）で Step 3.5 を追加したときから。#528 の既存テスト `tests/test_skill_pr_verify_resolve_thread.py` は文字列の存在確認だけで、ブロックを実行していなかったため検出できなかった。
- **B（なぜ）**: `fdff437`（#543、2026-11-15）で Step 5.5.1 に `watch_labels_result` の記録規定を追加した際、記録先の Step 6a / 6b テンプレートと ABORT 時の記録規定を更新し忘れた（記録規定と報告テンプレートの片側更新）。
- **同根の調査**:
  - 未代入変数へのリダイレクト: `.claude/skills/**/*.md` の shell 系フェンス（字下げ含む）全件について、`2>"$VAR"` の `VAR` が同一ブロック内で代入されていないものを走査した（`tests/test_issue_close_reviewed_sha.py` の `_SHELL_BLOCK_RE` と同じ抽出規則）。ヒットは `pr-verify/SKILL.md` の `err_file` の 1 件のみ。
  - 「結果を記録」規定と Step 6 の欠落: `issue-close/SKILL.md` の「結果を記録」規定 10 件（`grep -n '結果を記録'` の 11 ヒットから Step 5.6 の散文 1 件を除く）を確認した。Step 6 で使うと定めた変数のうち報告表に欄がないのは `watch_labels_result` のみ（`pr_merge_result` / `worktree_result` / `local_branch_result` / `remote_branch_result` / `pull_result` / `follow_up_result` / `close_result` / `tmp_cleanup_result` は欄あり。`[review_poll_mode]` / `[reviewed_sha]` は Step 3 で使う文脈変数で Step 6 の対象外）。
  - 同クラス（ブロックをまたぐシェル変数参照）の別件: `issue-close` Step 2 で代入した `$MAIN_REPO` を Step 2 の `cd "$MAIN_REPO"` と Step 4 の `git worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"` が別ブロックで参照している。これはリダイレクトではなく #589 の完了条件の外のため、本 Issue では修正せず、別 Issue #593 として起票した（`_shared/report-unrelated-issues.md`）。

## インターフェース

公開 CLI / Python API の変更はない。変更するのは skill 文書（agent が実行する手順）だけ。

### 入力

- pr-verify Step 3.5: 置換前のプレースホルダー `[pr_id]` / `[root_comment_id]`（変更なし）と、新たに `[skill_tmp_dir]`（`_shared/skill-tmp-resolve.md` で Step 3.5 の実行前に 1 回だけ解決した一時ディレクトリの絶対パス）。
- issue-close Step 6: 記録済みの文脈値 `watch_labels_result` と `mark-done` の exit code（Step 5.5.1 で得る）。

### 出力

- pr-verify Step 3.5 のブロックの stdout（1 行。stderr の改行は空白に置き換える）:
  - 成功（rc=0）: `[root_comment_id]: <resolved|already_resolved> (rc=0)`
  - 失敗（rc≠0）: `[root_comment_id]: 失敗 (rc=<CLI の終了コード>): <stderr 先頭 3 行を空白で連結>`
  - stderr の保存先を作れない: `[root_comment_id]: 失敗 (stderr の保存先を作成できない)`、ブロックは非 0 で終了
- issue-close:
  - Step 6a / 6b の表に `| watch ラベル | [watch_labels_result] |` 行
  - ABORT（`mark-done` exit 2 / 3）の verdict block の `evidence` / `suggestion` に記録

### 使用例

修正後の pr-verify Step 3.5 ブロック（方針。最終的な文面は implement で確定）:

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

- CLI 呼び出しを `if` の条件に置くため、`set -e`（errexit）が有効なシェルでも CLI の非 0 終了でブロックが中断せず、報告と `rm -f` まで実行される（GNU Bash Manual § The Set Builtin: `-e` は `if` の条件部のコマンドの失敗では終了しない）。
- `rc=$?` は `else` に入った直後の最初のコマンドで捕捉する。`if` の条件が代入のみのコマンドなので、`$?` はコマンド置換（CLI）の終了状態になる。
- 設計時に上記ブロックを `kaji` スタブ（exit 0 / 2 / 3）で、通常の `bash` と `bash -e` の両方、空白を含む一時ディレクトリで試行した。6 通りすべてで CLI 呼び出し 1 回、ブロック終了 0、期待どおりの 1 行出力（`rc=2` / `rc=3` と stderr 要旨）、一時ファイルの残存 0 個だった。

issue-close ABORT 時の verdict block（例）:

```
---VERDICT---
status: ABORT
reason: |
  state:done の付与（watch_labels mark-done）に失敗した。Issue のクローズは済んでいる
evidence: |
  watch_labels_result: 失敗（要再実行）
  mark-done exit code: 3
  ...
suggestion: |
  python -m kaji_harness.scripts.watch_labels mark-done [issue_id] を再実行して mark-done だけをやり直す
---END_VERDICT---
```

## 制約・前提条件

- Claude Code の Bash tool は呼び出しごとに新しいシェルを起動する。ブロックをまたいでシェル変数を受け渡さない（#537 / #569 と同じ制約）。
- pr-verify Step 3.5 の既存契約を維持する: 解決対象スレッドごとに 1 回だけ実行、失敗時は verdict を変えない、再試行・ループしない、結果を Step 4 の表と Step 5 の完了報告に転記する。
- 既存テスト `tests/test_skill_pr_verify_resolve_thread.py::test_calls_resolve_thread_with_root_comment_id` が検査する文字列 `kaji pr resolve-thread [pr_id] --comment [root_comment_id]` を維持する。
- issue-close の Step 6a 契約（PASS 時だけコメント投稿、ABORT 時はコメントを投稿せず stdout に verdict）を変えない。`tests/test_issue_close_tmp_cleanup.py` が検査する `| 一時ディレクトリ | [tmp_cleanup_result] |` 行は残す（行追加は既存検査に影響しない）。
- `.claude/skills/` に `[issue_id]` を含まない絶対 `/tmp/` パスを書かない（`tests/test_skill_tmp_paths.py`）。
- GNU / BSD 両対応のコマンドだけを使う（`mktemp <dir>/<prefix>.XXXXXX` のテンプレート指定は両対応。`--tmpdir` は使わない）。
- skill の一時ファイルは `_shared/skill-tmp-resolve.md` で解決した `[skill_tmp_dir]` に置く（`docs/dev/skill-authoring.md` § `KAJI_TMP_DIR`。手動起動は main checkout の `tmp/kaji/<issue_id>/manual-XXXXXX/`）。コマンド中の `[skill_tmp_dir]` は必ず二重引用符の中に書く（`tests/test_skill_tmp_paths.py::test_tmp_dir_is_quoted_in_skill_commands`）。
- skill の手順を `set -e` 下で実行しても報告と後始末を省略しない形にする。

## 方針

### A. pr-verify Step 3.5

1. Step 3.5 の「実行」の前に、`_shared/skill-tmp-resolve.md` の手順で `[skill_tmp_dir]` を 1 回だけ解決する記述を追加する（解決対象スレッドが 0 件なら解決しない）。解決に失敗した（非 0 終了・stdout 空）場合は resolve-thread を実行せず、解決対象の各スレッドを「失敗: 一時ディレクトリを解決できない」として Step 4 の表と Step 5 の完了報告に転記する。verdict は変えない（Step 3.5 の既存契約「失敗時は verdict を変えない・再試行しない」の範囲内）。
2. 上記「使用例」の形にブロックを置き換える。要点:
   - stderr の保存先は同じブロック内で `mktemp "[skill_tmp_dir]/resolve-thread-stderr.XXXXXX"` により確保する。作成に失敗したら CLI を起動せず失敗行を出して非 0 終了する（空パスへのリダイレクトを再発させない）。
   - CLI 呼び出しは `if` の条件に置き、失敗側の最初のコマンドで `rc=$?` を捕捉する。成功・失敗の両経路で終了コードを出力する。
   - stderr 要旨は先頭 3 行を空白で連結し、出力を 1 行に保つ。
   - 使い終わった `err_file` を `rm -f` で削除する。
3. 直後の説明箇条書き（成功時 stdout / 失敗時 rc の意味）を、出力に `(rc=…)` が付くことに合わせて最小限更新する。Step 4 / Step 5 への転記規定は変えない。
4. `[default_branch]` の取得元を定める（review-code cycle 1 の Must Fix を受けて追加）。harness 経由では注入値を使う。手動の `/pr-verify <issue_id>` では注入されないため、解決手順の前に worktree で `kaji config default-branch` を 1 回実行し、その 1 行を使う。非 0 終了・stdout 空なら一時ディレクトリの解決失敗と同じ扱い（resolve-thread を実行せず転記、verdict は変えない）。`main` を仮定して代入しない。
   - `kaji config default-branch` は新設の read-only サブコマンド。`kaji config provider-type` と同じく `KajiConfig.discover()`（overlay 込み）と `get_provider()` の検証を経由し、`provider.github.default_branch`（未設定なら `main`）を標準出力に 1 行で出す。config 不在・不正・`--workdir` 不正は exit 2。
5. `tests/test_skill_tmp_paths.py` の `_TMP_USERS` に `pr-verify/SKILL.md` を追加する（`skill-tmp-resolve.md` の参照と `"[skill_tmp_dir]/` の使用を検査する既存テストの対象に入れる）。

### B. issue-close

1. Step 6a の Issue コメント表と Step 6b の stdout 表の両方に `| watch ラベル | [watch_labels_result] |` 行を追加する（位置は `| Issue |` / `| Issue 状態 |` 行の直後。Step 5.5 → 5.5.1 の実行順に合わせる）。
2. Step 5.5.1 の exit 2 / 3 の説明に、ABORT 時は Issue コメントを投稿せず、ABORT の verdict block の `evidence` に `watch_labels_result: 失敗（要再実行）` と `mark-done` の exit code を、`suggestion` に `python -m kaji_harness.scripts.watch_labels mark-done [issue_id]` を書くことを明記する。
3. 「Verdict 出力」節に ABORT（`mark-done` 失敗）時の verdict block 例を追加し、上記 2 の記録先を本文で読み取れるようにする。PASS 時の verdict 例の `evidence` に `watch ラベル: [watch_labels_result]` を加える。
4. 修正後に `grep -n 'watch_labels_result'` が Step 5.5.1 以外（Step 6a / 6b / ABORT 時の記録規定・verdict 例）にヒットすることを確認する。

### C. 範囲外

- `issue-close` の `$MAIN_REPO` のブロックまたぎ参照（上記「同根の調査」）は別 Issue #593 で扱い、本 Issue では変更しない。
- starter（kaji-starter-python / kaji-starter-typescript）への反映は Issue 完了条件の「ワークフロー完了後の確認項目」で扱う。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| pr-verify の EB | 同じブロック内で stderr の保存先を確保し、成功・失敗の両経路で CLI を起動して結果と終了コードを報告する | Issue #589 本文「Expected Behavior（EB）」1 項目目と完了条件 1 項目目（人間決定。review-ready PASS で確認済み） | 出力行の書式（`(rc=0)` / `失敗 (rc=<n>)`）を定めた |
| stderr の保存先の確保方式 | `[skill_tmp_dir]` を Step 3.5 の前に 1 回解決し、各ブロック内で `mktemp "[skill_tmp_dir]/resolve-thread-stderr.XXXXXX"` | Issue EB は「例: `[skill_tmp_dir]` 配下、または `mktemp`」。既存規約 `docs/dev/skill-authoring.md` § `KAJI_TMP_DIR`（skill の一時ファイルは `_shared/skill-tmp-resolve.md` で解決した置き場に置く）に従う。初版の引数なし `mktemp` は手動起動時に `/tmp/tmp.*` を作り規約に反すると review-design（cycle 1）で指摘され、それを受け入れた | 解決失敗時は resolve-thread を実行せず失敗として転記。作成後に `rm -f` で削除。作成失敗時は CLI を起動せず非 0 終了。`_TMP_USERS` に追加 |
| `mktemp` 失敗時の扱い | CLI を起動せず失敗行を出して非 0 終了。verdict は変えない | AI の仮定。根拠: 保存先なしで CLI を起動すると stderr 要旨を報告できず、空パスへのリダイレクトを避ける目的とも合う。Step 3.5 既存の「失敗時は verdict を変えない」契約の範囲内。検査先: review-code | 失敗行の文言を定めた |
| 終了コードの捕捉 | CLI 呼び出しを `if` の条件に置き、`else` の最初のコマンドで `rc=$?` | AI の仮定（two-way door）。根拠: GNU Bash Manual の「代入のみのコマンドの終了状態は最後のコマンド置換の終了状態」と「`-e` は `if` の条件部の失敗では終了しない」。初版の裸の代入は `bash -e` で CLI 失敗時に報告・後始末なしで終了すると review-design（cycle 1）で指摘され、それを受け入れた。検査先: 回帰テスト（通常の bash と `bash -e` の両方で rc を assert） | `echo` 引数内での `$?` 展開を避ける |
| issue-close の記録先 | PASS 経路は Step 6a / 6b の表に「watch ラベル」行、ABORT 経路はコメントを投稿せず verdict の evidence / suggestion に記録 | Issue #589 本文 EB の表と完了条件 3〜5 項目目（人間決定） | 行の挿入位置（Issue 行の直後）、記述箇所（Step 5.5.1 の exit 2 / 3 説明 + Verdict 出力節の ABORT 例）を定めた |
| 手動起動での `[default_branch]` の取得元 | 新設の `kaji config default-branch` で overlay 込みの `provider.github.default_branch` を取得する | review-code（cycle 1）の Must Fix（既定ブランチが `trunk` の隔離 repo で、プレースホルダーのまま／`main` 代入では共通 resolver が exit 1）を受け入れた。`grep` による config.toml 直読みは overlay と既定値を取りこぼし、`gh repo view` は provider 設定ではなく remote 側の値を返すため採らない。既存の `kaji config provider-type` / `design-dir` と同じ read-only エントリの形に揃える（`release/SKILL.md` も同種 CLI の追加余地に言及） | exit code 契約（0 / 2）と、取得失敗時は一時ディレクトリの解決失敗と同じ扱いにすることを定めた |
| `$MAIN_REPO` のブロックまたぎ参照 | 本 Issue では修正せず別 Issue #593 で扱う | AI の判断。根拠: Issue #589 の完了条件に含まれず、取り込むとスコープ変更になる（`_shared/critical-decision-checklist.md` § 運用・互換性「スコープ変更」）。検査先: review-design | — |

## テスト戦略

### 変更タイプ

- 実行時コード変更（agent が実行する skill の shell 手順の修正）と、手動起動用の read-only CLI `kaji config default-branch` の追加（review-code cycle 1 で追加）。bug Issue のため再現テストを必須とする。

#### Small テスト

- 不要。対象は skill 文書から抽出した shell ブロックと文書構造で、純粋関数として切り出すロジックがない（抽出ヘルパー自体は既存 `tests/test_issue_close_reviewed_sha.py` で Small テスト済み）。

#### Medium テスト（文書ファイルの静的検査）

既存 `tests/test_skill_pr_verify_resolve_thread.py`（medium）に追加する。

- pr-verify Step 3.5 の shell ブロックのうち `kaji pr resolve-thread` を含むものが 1 つで、`err_file` を参照するならそのブロック内で代入している（ブロックをまたぐ参照がない）。修正前は FAIL。
- 同ブロックで `kaji pr resolve-thread` の呼び出しが `if` の条件にあり、`err_file` を `"[skill_tmp_dir]/` 配下に作成している。修正前は FAIL。
- Step 3.5 が `skill-tmp-resolve.md` を参照している（`tests/test_skill_tmp_paths.py` の `_TMP_USERS` に `pr-verify/SKILL.md` を追加することで既存テストが検査する）。修正前は FAIL。
- Step 3.5 に `cd [worktree_dir] && kaji config default-branch` のブロックが resolver 参照の後・resolve-thread ブロックの前にあり、取得失敗時に「一時ディレクトリを解決できない」として扱う記述がある。入力表の `default_branch` 行に取得元が書かれている。修正前は FAIL。
- `kaji config default-branch`（新規 `tests/test_config_default_branch.py`）: 未設定で `main`、設定値 `trunk`、overlay の値が優先、config 不在・provider 不在・`--workdir` 不正で exit 2。修正前は FAIL（サブコマンドが存在しない）。
- 既存の `kaji pr resolve-thread [pr_id] --comment [root_comment_id]` 文字列検査と、`test_no_fixed_tmp_paths_in_skills` / `test_tmp_dir_is_quoted_in_skill_commands` が引き続き通る。

issue-close 用（既存の `tests/test_watch_skills.py` または `tests/test_issue_close_*.py` の流儀で追加）:

- Step 6a と Step 6b の両区間に `| watch ラベル | [watch_labels_result] |` 行がある。修正前は FAIL。
- `watch_labels_result` が Step 5.5.1 以外の区間（Step 6 / Verdict 出力節）にも出現する。修正前は FAIL。
- ABORT 時の記録規定: 「Verdict 出力」節のコードブロックのうち `status: ABORT` を含むブロックを抽出し、その同じブロック内で `evidence: |` の後に `watch_labels_result: 失敗（要再実行）` と exit code、`suggestion: |` の後に `python -m kaji_harness.scripts.watch_labels mark-done [issue_id]` がある。広い区間での語の存在確認にしない（PASS verdict のフィールドや Step 5.5.1 の既存コマンドを拾わないため）。修正前は FAIL。
- Step 5.5.1 の exit 2 / 3 の説明に、Issue コメントを投稿しないことと ABORT verdict の `evidence` / `suggestion` への記録が書かれている。修正前は FAIL。
- 既存の `| 一時ディレクトリ | [tmp_cleanup_result] |` 行が残る（既存テストで担保）。

#### Large テスト（`large_local`。実 bash サブプロセス + `kaji` スタブ）— 再現テスト

`tests/test_issue_close_reviewed_sha.py` の `_run_merge_block` と同じ方式（SKILL.md からブロックを抽出 → プレースホルダー置換 → `PATH` 先頭にスタブ → 実行、環境変数 `err_file` は `env.pop`）で、pr-verify Step 3.5 のブロックを実行する。`[pr_id]` / `[root_comment_id]` は `123` / `456`、`[skill_tmp_dir]` はテスト用の空白を含む dir（`tmp_path / "skill tmp"`）に置換する。すべての経路を **通常の `bash -c` と `bash -e -c` の両方**でパラメータ化して実行する。

- 成功経路: スタブが `{"result":"resolved"}` を出力して exit 0 → ブロック終了 0、スタブ呼び出しが 1 回、引数が `pr resolve-thread 123 --comment 456`、stdout に `456: resolved (rc=0)`。**修正前は呼び出し 0 回で FAIL**（OB の再現）。
- `already_resolved` 経路: stdout に `456: already_resolved (rc=0)`。
- 失敗経路: スタブが stderr に 2 行のメッセージを出して exit 2 / exit 3 → ブロック終了 0、スタブ呼び出しが 1 回、stdout がちょうど 1 行で、それぞれ `456: 失敗 (rc=2):` / `456: 失敗 (rc=3):` で始まりスタブの stderr メッセージ（2 行分）を含む。修正前は `rc=1` かつ呼び出し 0 回で FAIL。`bash -e` で初版設計のように裸の代入にすると stdout 空・終了 2 / 3 で FAIL する（errexit 回帰の検出）。
- 一時ファイルの後始末: 各経路の実行後、`[skill_tmp_dir]` に置換した dir 内のファイルが 0 個。
- 保存先を作れない経路: `[skill_tmp_dir]` を存在しない dir に置換 → スタブ呼び出し 0 回、ブロックは非 0 終了、stdout に `失敗 (stderr の保存先を作成できない)`。

手動起動の経路（review-code cycle 1 の再現）: `default_branch = "trunk"` を commit した `trunk` checkout と feature worktree を作り、`KAJI_TMP_DIR` 未設定で次を実行する。

- `_shared/skill-tmp-resolve.md` のブロックに `[default_branch]` のまま、または `main` を入れると exit 1・stdout 空（指摘の再現。修正前後とも同じで、仮定の代入が誤りであることを固定する）。
- 実 subprocess の `kaji config default-branch` が `trunk` を出し、その値で resolver が `trunk` checkout の `tmp/kaji/589/manual-*` を返し、続く resolve-thread ブロック（`bash -e` + スタブ）が CLI を 1 回起動して `456: resolved (rc=0)` を出す。修正前は FAIL（サブコマンドが存在しない）。

実 GitHub への疎通（`large_forge`）は追加しない。`kaji pr resolve-thread` 自体は #528 の `tests/test_pr_resolve_thread_large_local.py` で検証済みで、本 Issue の不具合はスキル側のシェル手順に閉じているため。

### 長時間 acceptance の配置

- 該当なし。追加する検証はすべてローカルの pytest（静的検査と、スタブ相手の `bash -c` 実行。1 ケース 1 秒未満）と `make check` で、nested workflow・外部 agent・fresh 環境の反復はない。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| `.claude/skills/pr-verify/SKILL.md` | あり | 修正対象（Step 3.5） |
| `.claude/skills/issue-close/SKILL.md` | あり | 修正対象（Step 5.5.1 / Step 6a / 6b / Verdict 出力） |
| docs/adr/ | なし | 技術選定の変更なし |
| docs/ARCHITECTURE.md | なし | アーキテクチャ変更なし |
| docs/dev/ | なし | `skill-authoring.md` 等に該当ブロックや `watch_labels_result` の記述なし（`grep -rn 'err_file\|watch_labels_result' docs` ヒットなし） |
| docs/reference/configuration.md / .ja.md | あり | `[provider.github]` の `default_branch` の説明に `kaji config default-branch` で実効値を取得できることを追記 |
| docs/cli-guides/ | なし | `kaji pr resolve-thread` の CLI 契約は変えない（`github-mode.md` / `.ja.md` の記述はそのまま正しい） |
| AGENTS.md / CLAUDE.md | なし | 規約変更なし |
| starter（kaji-starter-python / -typescript） | あり（事後） | Release 後の starter 追随で反映。Issue の「ワークフロー完了後の確認項目」 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #589 本文 | https://github.com/apokamo/kaji/issues/589 | OB / EB（記録先の表）/ 再現手順 A・B / 完了条件。EB と完了条件は人間決定の正本 |
| #504 の独立レビュー | https://github.com/apokamo/kaji/issues/504#issuecomment-7233554205 | starter 追随レビューで CLI スタブにより pr-verify Step 3.5 の呼び出し 0 回を観測 |
| GNU Bash Reference Manual § Redirections | https://www.gnu.org/software/bash/manual/html_node/Redirections.html | リダイレクトはコマンド実行前に処理され、失敗するとそのコマンドは実行されない（空の展開結果は ambiguous / 存在しないパスとして失敗） |
| GNU Bash Reference Manual § Simple Command Expansion | https://www.gnu.org/software/bash/manual/html_node/Simple-Command-Expansion.html | 「コマンド名が残らない場合（代入のみ）で、展開の一つにコマンド置換が含まれていれば、終了状態は最後に行ったコマンド置換の終了状態」→ `if out=$(cmd); then … else rc=$?` の `rc` は CLI の終了コードになる |
| GNU Bash Reference Manual § The Set Builtin | https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html | `-e`: 「失敗したコマンドが … `if` の直後のテスト（条件部）… の一部である場合、シェルは終了しない」（要約）→ CLI 呼び出しを `if` の条件に置けば errexit 下でも報告と後始末に到達する |
| pr-verify Step 3.5 | `.claude/skills/pr-verify/SKILL.md`（223〜234 行） | 修正対象ブロックと、失敗時に verdict を変えない・再試行しない契約 |
| issue-close Step 5.5.1 / Step 6 | `.claude/skills/issue-close/SKILL.md`（701〜714 行、850〜930 行） | 記録規定、Step 6a の PASS 時のみコメント投稿契約、6a / 6b の表、status 選択基準（`mark-done` exit 2 / 3 → ABORT） |
| 導入コミット | `git log -S'err_file' -- .claude/skills/pr-verify/SKILL.md` → `948c07a` | 不具合が #528 の Step 3.5 追加時から存在 |
| ブロック抽出・スタブ実行の既存パターン | `tests/test_issue_close_reviewed_sha.py` | `_SHELL_BLOCK_RE` / `extract_shell_blocks` / `find_cross_block_references` / `_run_merge_block`（#537）。回帰テストの方式として踏襲 |
| 既存テスト | `tests/test_skill_pr_verify_resolve_thread.py`, `tests/test_issue_close_tmp_cleanup.py`, `tests/test_skill_tmp_paths.py` | 維持すべき文字列・表の行・`/tmp` 絶対パス禁止 |
| skill 一時ファイル規約 | `docs/dev/skill-authoring.md`（§ `KAJI_TMP_DIR`、168〜185 行） | 「skill の一時ファイルは `_shared/skill-tmp-resolve.md` で 1 回だけ解決した置き場（harness 経由は `KAJI_TMP_DIR`、手動起動は main checkout の `tmp/kaji/<issue_id>/manual-XXXXXX/`）に置く」。stderr 保存先をここに置く根拠 |
| skill 一時ディレクトリの共通解決手順 | `.claude/skills/_shared/skill-tmp-resolve.md` | Step 3.5 の前に 1 回だけ実行して `[skill_tmp_dir]` を得る。失敗時は一時ファイルを使う後続コマンドに進まない。パスは二重引用符で囲む |

# [設計] 設計書を読む skill を `[paths] design_dir` の設定に従わせる

Issue: #751

## 概要

設計レビュー以降の skill 文書は、設計書の場所を `draft/design/` と直書きしている。このため `design_dir` を変えた repo では、設計書を見つけられないか、残っていた古い設計書を読む。
該当する記述を、`kaji-issue-design` と同じ `[design_dir]` に置き換える。

## 背景・目的

### Observed Behavior（OB）

`design_dir = "designs/issues"` とした使い捨ての git repo で、skill に書かれたコマンドを実行した（2026-12-25、base `5d98ae25`。Issue 本文の `39e0a375` での結果と同じ）。

| skill の操作 | コマンド | 結果 |
|---|---|---|
| 設計書を読む（`kaji-issue-review-design` など） | `cat draft/design/issue-42-*.md` | exit 1。設計書は `designs/issues/` にある |
| 同上。`draft/design/` に古い設計書がある場合 | 同上 | exit 0 で古い設計書を表示する |
| 直した設計書をコミットする（`kaji-issue-fix-design`） | `git add draft/design/` | exit 128（`pathspec 'draft/design/' did not match any files`） |
| 修正の差分を見る（`kaji-issue-verify-design`） | `git diff HEAD~1..HEAD -- draft/design/` | 0 行。`designs/issues/` を指定すると 7 行 |

### Expected Behavior（EB）

設計書を扱う skill は、すべて設定したディレクトリを見る。

- `docs/dev/skill-authoring.md`: 「A skill does not hardcode the location of the design document as a fixed path; it references the injected `[design_path]` (you can also get only the directory with `kaji config design-dir`).」
- `docs/reference/configuration.md` の `design_dir` の節、移行手順 5: 「Skills should reference `[design_path]` (or `kaji config design-dir`) instead of hard-coding `draft/design`.」

## 再現手順

1. 前提: `.kaji/config.toml` の `[paths]` に `design_dir = "designs/issues"` を書いた git repo を作り、`designs/issues/issue-42-sample.md` をコミットする
2. `cat draft/design/issue-42-*.md` と `git add draft/design/` を実行する。それぞれ exit 1、exit 128 になる
3. `designs/issues/issue-42-sample.md` を直してコミットし、`git diff HEAD~1..HEAD -- draft/design/` を実行する。差分は出ない
4. `draft/design/issue-42-sample.md` に別の内容を置き、2 の `cat` を実行する。設定先ではなく、この内容が表示される

## 根本原因

- **なぜ誤りか**: 設計書の場所は、`kaji_harness` が設定から求めて `design_path` として渡す。skill 文書はこの値を使わず、既定値と同じ文字列を持っている。設定が既定値のときだけ両者が一致するので、kaji 自身の運用では表れない
- **いつからか**: 直書きは `design_dir` ができる前からある（履歴で確認できる範囲では `4d401a83`、2026-05-05）。`design_dir` を設定できるようにした #397（`f99c7d9a`、2026-10-03）は skill 本文の書き換えを範囲外としたため、この時点で不具合になった。#745 は `kaji-issue-design` だけを直した
- **同じ原因のほかの箇所**: `.claude/skills/` を `draft/design` で検索し、次の「変更範囲」の表と、範囲外の `kaji-issue-small-change-execute` 1 か所だけであることを確かめた。`kaji_harness/` 側（`build_design_path`、`baseline_precheck.py`）は設定に従っている

## インターフェース

CLI、設定、注入される変数は変えない。変わるのは、skill の指示が指すディレクトリだけである。

### 入力

| 起動のしかた | `[design_dir]` の値 |
|---|---|
| workflow から（`design_path` が渡される） | `design_path` のディレクトリ部分 |
| 手で起動（渡されない） | `kaji config design-dir` の出力 |

どちらも、git で管理する `.kaji/config.toml` の `[paths] design_dir` から決まる。未設定なら `draft/design` になる。

### 出力

- 設計書を読む、探す: `[worktree_dir]/[design_dir]/issue-[issue_id]-*.md`
- コミット、差分の対象: `[design_dir]/`

### 使用例

`design_dir = "designs/issues"` の repo で Issue 42 の設計をレビューするとき、`kaji-issue-review-design` の指示は次のコマンドになる。

```bash
cat <worktree>/designs/issues/issue-42-*.md
```

## 制約・前提条件

- 場所の書き換えにとどめ、新しい説明、確認、手順を足さない（Issue のスコープ境界、#710 の方針）。`[design_dir]` の決め方だけは、書かないと値が定まらないので 1 文で書く
- ファイル名は、いまと同じく `issue-[issue_id]-*.md` で探す。`design_path` の後半は Issue のタイトルから毎回作られるので、設計の後にタイトルが変わると、実在するファイル名と一致しなくなる
- `design_dir` には空白、shell の特殊文字、`.`、`..` が入らない（`validate_design_dir`）。`[design_dir]` は引用符なしでコマンドに書ける
- #710 の次の子 Issue と編集箇所が重なりうるので、同時には進めない

## 変更範囲

| ファイル | 変更 |
|---|---|
| `kaji-issue-review-design/SKILL.md` | 設計書を読むコマンド |
| `kaji-issue-fix-design/SKILL.md` | 読むコマンド、`git add` の対象 |
| `kaji-issue-verify-design/SKILL.md` | `git diff` の対象、読むコマンド |
| `kaji-issue-review-code/SKILL.md` | 読むコマンド |
| `kaji-issue-implement/SKILL.md` | `design_path` がないときに探す場所。frontmatter の説明からは固定のパスを除く |
| `kaji-i-dev-final-check/SKILL.md` | 恒久文書にするかの判断の対象、Issue 本文への添付の対象 |
| `kaji-i-doc-update/SKILL.md` | 設計書があるかを調べる場所 |
| `kaji-i-doc-review/SKILL.md` | 読むコマンド |
| `kaji-review/SKILL.md` | 差分と照合する設計書、設計書がない経路の判定 |
| `_shared/promote-design.md` | 設計書の場所を指す 7 か所 |
| `_shared/rebuttal.md` | 「承認済みの設計」に添えた場所の例 |
| `kaji-issue-create/SKILL.md` | References に書いてよい場所の例 |
| `tests/test_skill_design_contract.py`、`tests/test_skill_language.py` | テスト戦略を参照 |
| `CHANGELOG.md` | `[Unreleased]` に修正の項目を足す |

変えないもの:

- `kaji-issue-small-change-execute` の `draft/design/**`: 設計書を使わない `dev-small` の skill で、Issue の範囲外
- `docs/` で既定の場所を説明している文: Issue の範囲外
- `kaji-issue-implement` Step 2 の 1（`design_path` があればそのファイルを読む）: すでに設定に従っている。Issue の完了条件が求めるのは、いま `issue-<id>-*.md` で探している箇所の動作の維持である

## 方針

1. 表の 9 つの skill（`kaji-issue-review-design` から `kaji-review` まで）の「Resolution rule」の節に、`[design_dir]` の決め方を 1 文で書く。内容は `kaji-issue-design` の Input の節と同じにする

   ```text
   `[design_dir]` is the directory part of `design_path`; in a manual run, it is the output of `kaji config design-dir`.
   ```

2. 本文とコマンドの `draft/design` を `[design_dir]` に置き換える。前後の処理は変えない。`kaji-i-doc-update` の「設計書がなければ飛ばす」処理も、設計書がないと `cat` が失敗するだけで先へ進む `kaji-i-doc-review` の手順も、そのまま残す
3. `_shared/promote-design.md` も `[design_dir]` を使う。この手順は `kaji-i-dev-final-check` からだけ参照されるので、決め方は呼び出し元の 1 文で足りる
4. 例としての 2 か所は、パスが必要かどうかで分ける
   - `_shared/rebuttal.md`: 多くの skill から参照され、ここではパスを使わない。括弧書きの場所を消し、「the approved design document」とする
   - `kaji-issue-create`: Issue に場所を書くための例なので、ディレクトリを `kaji config design-dir` の出力とする形に直す。起票の時点では `design_path` がないので、`[design_dir]` は使わない

### 決め方を共通の文書に置かない理由

`_shared/worktree-resolve.md` に 1 度だけ書く案もある。採らない理由は 2 つある。

- 対象の `kaji-i-dev-final-check` は、この文書を参照していない
- workflow からの起動では `worktree_dir` が渡されるので、agent がこの文書を読まずに進むことがある。その場合、`[design_dir]` の意味が分からないままになる

各 skill に書くと同じ 1 文が 9 か所に増える。書き忘れはテストで見つける。

## 重要判断 provenance

| 決定事項 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| この食い違いを直すか | #745 とは別の Issue で直す | Issue 本文「重要判断」（保守者の起票の指示、2026-12-25） | なし |
| 何を基準に場所を決めるか | 注入された `design_path`。手で起動したときは `kaji config design-dir` | Issue 本文「重要判断」、`docs/dev/skill-authoring.md` | `design_path` からはディレクトリ部分だけを使い、ファイルは `issue-[issue_id]-*.md` で探す |
| 場所の決め方をどこに書くか | 使う skill ごとに 1 文で書く | AI の仮定。Issue 本文が設計に委ねている。根拠は「決め方を共通の文書に置かない理由」。後から共通化できる。review-design と review-code で確認する | 「Resolution rule」の節に置く |
| どこまで直すか | Issue の「該当箇所」の表と、例としての 2 か所 | Issue 本文「スコープ境界」 | `rebuttal.md` は場所を消し、`kaji-issue-create` は設定から得る形にする |
| CHANGELOG に書くか | `[Unreleased]` に書く | AI の仮定。利用側の動作が変わる修正であり、skill だけを変えた #745 にも項目がある。review-code で確認する | 影響を受けるのは `design_dir` を変えた repo だけであることを書く |

後から変えにくい未決の判断はない。

## テスト戦略

### 変更タイプ

skill 文書の変更である。Python の実行コードは変えないが、skill 文書は agent が実行する手順なので、利用側の動作が変わる。同じ直書きは今後の編集でも戻りうるため、恒久的な回帰テストを足す。

### Small テスト

`tests/test_skill_language.py` は、「`draft/design/` を含む」ことを、出力言語の規則を確かめる skill の条件の 1 つにしている。`kaji-review` はこの条件だけで対象に入っている（検出条件を現在の skill に当てて確認した）。

- 条件を `[design_dir]` を含むことに変え、`kaji-review` が対象に残ることを確かめる
- 対象が黙って減らないように、対象の存在を確かめる既存のテストに `kaji-review` を加える

### Medium テスト

ファイルを読み、`git` を子プロセスで動かすので Medium とする。`tests/test_skill_design_contract.py` に足す。

- **再現テスト（修正前は失敗する）**: `designs/issues/` に設計書、`draft/design/` に同じ Issue の古い設計書を置いた一時 repo で、skill 文書から取り出したコマンドを、プレースホルダーを値に置き換えて実行する
  - 読むコマンドが、設定先の設計書だけを出力する。対象は `kaji-issue-review-design`、`kaji-issue-fix-design`、`kaji-issue-verify-design`、`kaji-issue-review-code`、`kaji-i-doc-review`、`kaji-i-doc-update`
  - `kaji-issue-fix-design` の `git add` で、直した設計書がステージされる
  - `kaji-issue-verify-design` の `git diff` に、設計書の修正が出る
- **ファイル名の後半**: 上の設計書の名前を `design_path` の後半と違うものにしておき、それでも見つかることを同じテストで確かめる
- **既定値**: `[design_dir]` を `draft/design` にすると、`draft/design/` の設計書を読む
- **設計書がない docs-only**: `kaji-i-doc-update` のコマンドが、設計書がなくても exit 0 で終わる
- **直書きが戻らないこと**: 範囲外とした `kaji-issue-small-change-execute` を除き、`.claude/skills/` の文書に `draft/design` がない。コマンドではない記述（`kaji-review`、`kaji-i-dev-final-check`、`promote-design.md` など）はこの検査で守る
- **決め方の書き忘れ**: `[design_dir]` を使う `SKILL.md` は、`design_path` と `kaji config design-dir` の両方に触れている

### Large テスト

足さない。

- 手で起動したときに使う `kaji config design-dir` と、注入される `design_path` は、`tests/test_design_dir.py` が実際の `kaji` の子プロセスで確かめている（`test_config_design_dir_prints_configured_value`、`test_issue_context_json_uses_design_dir`）。両者が同じ設定から決まることは、これで守られている
- この変更は外部の API や通信に触れないので、Large で新しく見つかる不具合がない

### 変更固有の検証

- コードのテストを変えるので、コミット前に `make check` を通す
- `CHANGELOG.md` と skill 文書のリンクは `make verify-docs` で確かめる

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術選定はない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | なし | `skill-authoring.md` はすでに正しい規則を書いている。既定の場所を説明している文は範囲外 |
| docs/reference/ | なし | `configuration.md` の記述に skill が合う |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | `design_dir` を変えた利用側の動作が変わる |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|---|---|---|
| Issue #751 | https://github.com/apokamo/kaji/issues/751 | 該当箇所、スコープ境界、完了条件、重要判断 |
| skill の書き方の規約 | `docs/dev/skill-authoring.md`（注入される変数の表の直後） | 「A skill does not hardcode the location of the design document as a fixed path」 |
| 設定リファレンス | `docs/reference/configuration.md` の `design_dir` の節 | 未設定なら `draft/design`。ディレクトリだけを設定でき、使える文字を制限している。移行手順 5 で skill の直書きを禁じている |
| 採用済みの形 | `.claude/skills/kaji-issue-design/SKILL.md` の Input の節 | 「`[design_dir]` below is the directory part of `design_path`.」、手動では「the output of `kaji config design-dir`」 |
| パスの生成 | `kaji_harness/providers/context.py` の `build_design_path`、`kaji_harness/providers/github.py` の `resolve_issue_context` | `<design_dir>/issue-<id>-<slug>.md`。slug は、provider が値を持たなければ現在のタイトルから作る |
| ディレクトリの取得 | `kaji_harness/commands/config.py` の `cmd_config_design_dir` | `config.paths.design_dir or LEGACY_DESIGN_DIR` を出力する |
| 既存のテスト | `tests/test_skill_design_contract.py`、`tests/test_skill_language.py`、`tests/test_design_dir.py` | `kaji-issue-design` の直書きの検査、言語規則の検出条件、設定と CLI の検証 |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義、恒久テストを足す条件 |
| 関連する変更 | #397（`f99c7d9a`）、#745 / PR #749（`ba6e633d`） | 設定の追加と、`kaji-issue-design` の対応 |

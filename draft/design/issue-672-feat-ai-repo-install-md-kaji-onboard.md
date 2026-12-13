# [設計] INSTALL.md と /kaji-onboard による AI 主導の既存 repo 導入

Issue: #672

## 概要

kaji リポジトリのルートに、導入前の AI が単体で読める英語の `INSTALL.md` を置き、調査 → `uv tool install kaji` → プロファイル選択 → `kaji init` → 必要時の開発手順の整備 → `kaji doctor` → 共有変更の確認・commit → Issue 作成 → `kaji run` を辿れるようにする。開発手順が読み取れない repo に限り、同梱の新 skill `/kaji-onboard` が既存の資産を調べて AGENTS.md への最小限の追記を根拠と差分付きで提案し、承認された変更だけを反映する。

## 背景・目的

### 現状の問題

- 導入前の repo には kaji の skill がない。README.md の Quick start は「`.claude/skills/` に kaji の skill がある repo」を前提にし（README.md「Prerequisites」）、設定は手書きの TOML 例のままで、#584 の `kaji init` と #671 の `kaji doctor` に接続していない
- `kaji doctor` の `agents-md` は AGENTS.md の有無だけを見る静的な診断で、WARN の案内は「AGENTS.md を追加せよ」に留まる（`kaji_harness/doctor/checks.py` の `check_agents_md`）。既存の Makefile・CI・文書の意味を読み、skill が使う 4 区分（develop / test / commit / worktree、`.claude/skills/_shared/project-procedures.md`）に対応づける手段がない
- llms.txt の「CLI and Setup」は Git からのインストールと「初回設定は #242 で追跡」の記述のままで、PyPI 版・`kaji init`・`kaji doctor` を案内していない

### ユースケース

1. 既存 repo の開発者として、AI エージェントに「INSTALL.md に従ってこの repo に kaji を導入して」と依頼し、自分の規約を維持したまま最初の `kaji run` に進みたい
2. AGENTS.md に test / commit の手順が既に書かれた repo の開発者として、導入時に文書を書き換えられたくない（整備済みなら変更なし）
3. CLAUDE.md だけを持つ repo の開発者として、内容を複製・移動されずに、Codex と kaji の skill からも手順が読める状態にしたい
4. 独自 skill を `.claude/skills/` に置いている開発者として、それらを保持したまま導入したい
5. 一度導入を中断した開発者として、もう一度 AI に同じ依頼をしても、重複した節やファイルが増えないでほしい

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| `kaji init` が AGENTS.md を自動生成・追記する | #584 のスコープ境界は「品質ゲート生成、文書の自動編集は含めない」。本 Issue の重要判断も「根拠と差分を提示し、承認された変更だけを反映」で、CLI の一括書き込みは承認の粒度を失う |
| `kaji doctor` に手順の内容判定（test / commit コマンドの有無）を追加する | Issue の対象は doctor の「WARN 案内」の同期に限られる。内容判定は `project-procedures.md` の規則を CLI に二重実装することになり、正本が分かれる |
| 導入手順を `docs/guides/adopting-kaji.md` にだけ書き、INSTALL.md を作らない | 完了条件 1 は「INSTALL.md 単体から」辿れることを求める。adopting-kaji.md は `kaji init` / `kaji doctor` の参照文書で、AI 向けの承認箇所や順序を持たない。INSTALL.md は短い入口にし、詳細は adopting-kaji.md を参照する（重要判断「入口は短くし、詳細は既存の参照先を優先」） |
| Claude Code の plugin として配る | #585 で独立して扱う。完了条件 1 は「plugin なしで」を求める |
| INSTALL.md を同梱資材に含め、導入先にも置く | INSTALL.md は導入前に読む文書で、導入後の repo に置く用途がない。同梱すると導入先の名前空間（利用者自身の INSTALL.md）と衝突し得る |

## インターフェース

### 入力

| 入口 | 形 | 説明 |
|---|---|---|
| INSTALL.md | 利用者から AI への自然言語の依頼と URL `https://github.com/apokamo/kaji/blob/main/INSTALL.md` | AI は導入先 repo のルートで作業する。kaji は未インストールでもよい |
| `/kaji-onboard` | 引数なしの skill 起動（Claude Code は `/kaji-onboard`、Codex は `.agents/skills/kaji-onboard` から同名の skill を起動） | `kaji init` 済みの repo のルートで起動する。対話中の利用者の承認・辞退・選択が入力になる |
| `kaji doctor` | 既存のまま（引数なし） | 入力の変更なし |

### 出力

#### INSTALL.md（新規・英語・kaji repo のルート）

導入前の AI が単体で読める手順書。節の構成（見出し名は実装時に調整してよい）:

1. **How to use this file (for AI agents)**: 利用者の依頼で開始すること、各段階で止まる条件、「外部変更の前に利用者の承認を得る」規則、外部サービスの課金が生じる箇所（`kaji run`）
2. **Survey (read-only)**: `git remote -v`、既存の `AGENTS.md` / `CLAUDE.md` / README / CONTRIBUTING / `docs/`、Makefile、`package.json`、`pyproject.toml`、CI（`.github/workflows/`）、`.claude/skills/`、`.kaji/` の有無を読む。ここでは何も書かない。既に導入済み（`.kaji/manifest.json` あり、または starter）ならチーム参加の手順へ分岐する
3. **Install kaji**: `uv tool install kaji` と `kaji --version`。更新は `uv tool upgrade kaji`（README.md「Update kaji」へリンク）
4. **Choose a profile**: `claude` / `codex` の検出結果と `default` / `claude-only` / `codex-only` の対応（adopting-kaji.md の規則を要約しリンク）。利用者に確認する
5. **Preview and initialize**: `kaji init --dry-run` の結果を利用者に示し、`kaji init --profile <name>` を実行する。ラベル作成は承認後に `--setup-labels` を付ける
6. **Development procedures (only when needed)**: `kaji doctor` の `agents-md` が WARN、または調査で test / commit の手順を AGENTS.md（なければ CLAUDE.md）から辿れない場合に限り `/kaji-onboard` を推奨する。整備済みなら飛ばす
7. **Check with `kaji doctor`, then the procedure gate**: NG があれば `next:` の案内に従い、直してから次へ進む。doctor の成功（WARN だけなら終了コード 0、`agents-md` は AGENTS.md の有無しか見ない）は必須手順の解決を意味しないため、続けて「手順ゲート」（下記）を判定する
8. **Review and commit the changes**: `git status` と差分を示し、staging 後に段階 7 で解決した `commit` ゲートを実行してから、承認後に commit、さらに承認後に push する。staging は「共有資材」と「承認された利用者文書の変更」を分けて行う（下記「staging の規則」。adopting-kaji.md「Commit and push the shared files before the first run」へリンク）
9. **Create the first Issue**: `/kaji-issue-create`（または `kaji issue create`）。作成前に本文を示して承認を得る。作成された Issue 番号を記録し、段階 10 に渡す
10. **Run the first workflow**: 承認後に `kaji run .kaji/wf/official/dev.yaml <issue-id>`（`<issue-id>` は段階 9 で作成した番号）
11. **Approval points**: 外部変更の一覧表（GitHub ラベル作成、AGENTS.md 等の文書変更、commit、push、Issue 作成、`kaji run` の開始）
12. **Non-interactive example**: AI が端末なしで実行する一続きのコマンド例（`kaji init --profile claude-only --setup-labels` など、承認箇所をコメントで示す）
13. **If something fails**: 非 0 終了では出力の次のコマンドに従い、手順を創作しない。詳細は adopting-kaji.md の「When `kaji init` stops」「Exit codes」へリンク

**手順ゲート（段階 7 の後、段階 8 の前）**: 判定の正本は `project-procedures.md` の規則で、`/kaji-onboard` を使った場合はその終了報告の「必須手順の最終状態」（下記）を、使わなかった場合は段階 2 の調査結果をそのまま使う。

| test / commit の最終状態 | develop / worktree | 進行 |
|---|---|---|
| 両方 `resolved`（AGENTS.md から、または AGENTS.md がなく CLAUDE.md から辿れる） | 未定義でもよい | 段階 8 へ進む。CLAUDE.md から解決済みの repo で `agents-md` が WARN でも止まらない（WARN の意味を利用者に伝えるだけ） |
| どちらかが未解決（`unknown` に回答なし、`conflict` が未選択、提案を辞退、または onboarding 自体を辞退） | 問わない | 段階 8〜10（commit・push・Issue 作成・`kaji run`）に進まず停止する。未解決の区分、調べた出典、再開条件（AGENTS.md に区分の行を足すか `/kaji-onboard` を再実行し、手順ゲートを満たすこと）を利用者に示す。kaji の後続 skill は必須手順が未解決なら `project-procedures.md` の契約で止まるため、ここで先に止める |

`kaji init` が書いた共有資材は作業ツリーに残る（未 commit のまま。再開時に段階 8 から続ける）。新しい CLI の判定ロジックは追加しない。

**staging の規則（段階 8）**:

- 導入前の変更を混ぜない: 段階 2 の調査で `git diff --cached --name-only` と `git status --porcelain -- .kaji .claude .agents .kaji-artifacts AGENTS.md CLAUDE.md` が何か出力したら（編集中の独自 skill、staging 済みのファイルなど）、何も書く前に停止し、利用者に commit・stash・削除を依頼する（AI 自身は行わない）。段階 8 では `git add` の直前に `git diff --cached --quiet`（index が空）と `git diff --quiet -- .kaji .claude .agents .kaji-artifacts`（追跡済みファイルが不変。`kaji init` は新規ファイルだけを足す）を確かめ、どちらかが失敗したら staging せず停止する（code-review Finding 1）
- 共有資材: `git add .kaji .claude .agents .kaji-artifacts/.gitignore`（`kaji init` が必ず作る経路。adopting-kaji.md と同じ）
- 承認された利用者文書の変更: `/kaji-onboard` が報告した「変更したファイル」の一覧（例: 新規の `AGENTS.md`、参照行を足した `CLAUDE.md`）のうち、存在し `git status --porcelain` に現れるものだけを個別に追加する。一覧が空（変更なし・全辞退・onboarding 不要）なら何も追加しない
- `git add -A` や `git add .` で無関係な変更を一括 staging しない。存在しないパスを固定で並べない
- commit 前に `git diff --cached --stat` を示し、承認を得る
- commit 前の品質ゲート: staging の後、commit の直前に、手順ゲートで解決した `commit` コマンドを repo のルートで実行する。非 0 終了またはファイルが変わったら停止し、出力と `git status` を利用者に示して commit しない。repo の文書がこの種の commit を明示的に免除している場合だけ省略し、免除の文言と出典を利用者に示す（`_shared/project-procedures.md`「Before every commit」と同じ規則。PR #681 review Finding 1）。手順ゲートの表には「`commit` コマンドを記録し、段階 8 で実行する」を書く

リンクはすべて `https://github.com/apokamo/kaji/blob/main/...` の絶対 URL にする（AI が raw テキストとして読んでも辿れる。README.md と同じ書き方）。

#### `.claude/skills/kaji-onboard/SKILL.md`（新規・英語・同梱）

frontmatter `name: kaji-onboard`。skill の契約:

- **前提確認**: git repo のルートで、`.kaji/config.toml` があること（なければ INSTALL.md の `kaji init` へ案内して終了し、何も書かない）
- **調査（読み取りのみ）**: entry 文書（AGENTS.md、なければ CLAUDE.md）、README / CONTRIBUTING / `docs/`、Makefile のターゲット、`package.json` の `scripts`、`pyproject.toml` のツール設定、CI の実行コマンド、`.claude/skills/` のうち `.kaji/manifest.json` に記録されていない skill（独自 skill）
- **4 区分の判定**: `_shared/project-procedures.md` の「Where to look」と同じ規則で develop / test / commit / worktree を判定し、区分ごとに次のいずれかに分類する
  - `resolved`: 既に辿れる → 変更しない
  - `proposable`: 未解決だが、既存のコマンドに根拠がある（例: CI と Makefile が同じ `make test` を実行）→ 提案の対象
  - `unknown`: 根拠となるコマンドが見つからない → 利用者に尋ねる。手順を創作しない
  - `conflict`: 根拠同士が食い違う（例: CI は `npm test`、CONTRIBUTING は `yarn test`）→ 両方の出典を示し、利用者に選んでもらう。AI は選ばない
- **変更なしの終了**: 必須区分（test / commit）が `resolved` で `conflict` がなければ「変更なし」と報告して終了する。再実行時もこの判定が先に立つため、反映済みの提案を重ねて出さない
- **提案**: 区分ごとに、追記する最小限の行と出典（`ファイル:行`）と unified diff を示す。内容は既存文書への相対リンクを優先し、手順本文を複製しない。書き込み先:
  - AGENTS.md がある → 既存の手順の節に不足する行だけを加える（同名の節を新設しない）
  - AGENTS.md がなく CLAUDE.md がある → 手順の行と CLAUDE.md の該当節へのリンクだけを持つ短い AGENTS.md を新規作成する。CLAUDE.md の内容は移動・複製しない。CLAUDE.md から AGENTS.md への参照行の追加は任意の別提案とする
  - どちらもない → 手順の行だけの短い AGENTS.md を新規作成する
- **承認と反映**: 提案ごとに承認を得て、承認された変更だけを書く。辞退された区分は書かない（全辞退なら何も変更しない）。commit / push はしない（INSTALL.md の段階 8 で利用者が確認する）
- **書かないもの**: Makefile・CI・`package.json`・`pyproject.toml` などのビルドや品質ゲートの設定、独自 skill、既存文書の重複となる新規文書（新しい CONTRIBUTING やテスト方針の文書など）、`.kaji/` 配下の共有設定
- **反映後の確認**: 4 区分を再判定し、`kaji doctor` を実行して結果を報告する
- **終了報告（INSTALL.md の手順ゲートへの引き渡し）**: 次の 3 点を必ず含める。(1) 必須手順の最終状態: test / commit それぞれ `resolved` / `unresolved` と出典。(2) 変更したファイルの一覧（承認されて書いたものだけ。なければ空と明記）。(3) 未解決があれば「commit・Issue 作成・初回 `kaji run` に進まない」旨と再開条件。任意区分（develop / worktree）の未定義は `not defined` と記すだけで、停止の理由にしない
- **報告**: 区分ごとの判定・出典・提案と承認結果の表。言語は `_shared/output-language.md` に従う。AGENTS.md に書く行は既存の entry 文書の言語に合わせ、新規作成時は英語とする

#### `kaji doctor` の `agents-md` 案内（変更）

状態（OK / WARN）、判定条件、終了コード、表示順は変えない。WARN の `next:` 行だけを、`/kaji-onboard` を案内する文に変える。例:

```text
[WARN] agents-md    AGENTS.md not found (skills use CLAUDE.md until then)
       next: run the kaji-onboard skill (/kaji-onboard) to propose develop / test / commit / worktree procedures from your existing files (see docs/guides/adopting-kaji.md)
```

adopting-kaji.md が「行の文言は人向けで、スクリプトは終了コードと先頭の状態語に依存する」と定めており、文言の変更は公開契約の変更にあたらない。

#### 配布 allowlist（変更）

`kaji_harness/distribution/allowlist.toml` の `[skills] include` に `kaji-onboard` を加える（distribution.md「A new onboarding skill: add it to `[skills] include` when it is added」）。`index.json` の `skills` に入るため、`kaji init` は `.claude/skills/kaji-onboard/` と `.agents/skills/kaji-onboard` のリンクを作り、manifest に記録する（既存の仕組みのまま）。skill が `docs/….md` に言及する場合は `[docs]` のいずれかの群に分類する（`check_sources` が強制する）。INSTALL.md は同梱しない。skill から INSTALL.md を参照するときは版固定の絶対 URL（`https://github.com/apokamo/kaji/blob/v<version>/INSTALL.md`）にする（相対パスは導入先で切れる。`tests/test_distribution_medium.py::TestResolutionWithoutKajiDocs::test_every_link_and_kaji_docs_path_resolves` は同梱 Markdown 内の `github.com/apokamo/kaji/blob/<ref>/` を `v<version>` と照合し、builder は root の INSTALL.md の URL を書き換えないため、`main` の URL を同梱 skill に書くと既存 gate に抵触する）。参照が不要なら書かない。

#### 文書の同期（変更）

- README.md「Quick start」: 冒頭に「AI エージェントに INSTALL.md を渡す」最短経路を置く。Prerequisites の「`.claude/skills/` に kaji の skill がある repo」を `kaji init` が配置する旨に改め、「Configure your repository」を `kaji init` と adopting-kaji.md への案内に置き換える（手書きの TOML 例は #612 以後のプロファイル必須に追随していないため、configuration reference へのリンクに替える）
- llms.txt: 「Start Here」に INSTALL.md、「CLI and Setup」を `uv tool install kaji` → `kaji init` → `kaji doctor` と INSTALL.md への案内に改め、#242 の記述を除く
- docs/guides/adopting-kaji.md: 「Adopting kaji with an AI agent」節（INSTALL.md と `/kaji-onboard` の役割、承認箇所）を加え、`agents-md` の行の「Typical fix」を同期する

### 使用例

利用者から AI への依頼:

```text
Install kaji in this repository by following https://github.com/apokamo/kaji/blob/main/INSTALL.md
```

INSTALL.md に従う AI の非対話の流れ（`#` は承認箇所）:

```bash
git diff --cached --name-only                     # survey: must print nothing, or stop (section 2)
git status --porcelain -- .kaji .claude .agents .kaji-artifacts AGENTS.md CLAUDE.md   # same
uv tool install kaji
kaji init --dry-run                               # show the plan to the user
kaji init --profile claude-only --setup-labels    # approval: labels are created on GitHub
kaji doctor                                       # agents-md WARN -> recommend /kaji-onboard
# /kaji-onboard: proposals with sources and diffs; approved lines only
# procedure gate: stop here unless test / commit are resolved (report of /kaji-onboard or the survey)
git diff --cached --quiet                                 # exit 1: the index is not empty; stop
git diff --quiet -- .kaji .claude .agents .kaji-artifacts # exit 1: changes kaji did not make; stop
git add .kaji .claude .agents .kaji-artifacts/.gitignore   # shared files written by kaji init
for f in $CHANGED_USER_DOCS; do                    # files /kaji-onboard reported as written (may be empty)
  [ -n "$(git status --porcelain -- "$f")" ] && git add -- "$f"
done
git diff --cached --stat                          # show to the user
git commit -m "chore: adopt kaji"                 # approval: commit
git push                                          # approval: push
kaji issue create --title "..." --body-file issue.md --label "type:feature"   # approval: creates an Issue; note its number
kaji run .kaji/wf/official/dev.yaml <issue-id>    # approval: starts agents (may incur cost)
```

`kaji issue create` の引数は実装時に `create_parser()` で確認し、INSTALL.md の Small テストが解析可能性を検査する。`kaji issue create` は `gh issue create` への passthrough で type ラベルを補わないため、段階 9 と非対話例はどちらも内容に合う `type:` ラベルを1件 `--label` で付ける（公式 `dev.yaml` の最初の `review-ready` は type ラベルが1件でない Issue を差し戻す。code-review Finding 2）。`/kaji-issue-create` はラベルを自分で付ける。

`/kaji-onboard` の報告例（整備済みの repo の再実行）:

```text
| Category | Status   | Source                          | Proposal |
| develop  | resolved | AGENTS.md#development           | none     |
| test     | resolved | AGENTS.md#development -> Makefile:12 | none |
| commit   | resolved | AGENTS.md#development           | none     |
| worktree | resolved | AGENTS.md#development           | none     |
No changes.
```

### エラー

| 状況 | 動作 |
|---|---|
| INSTALL.md の途中で `kaji init` / `kaji doctor` が非 0 | 出力の `next:` や次のコマンドを利用者に示して止まる。手順を創作しない（INSTALL.md「If something fails」） |
| `kaji init` 未実行の repo で `/kaji-onboard` | 何も書かず、INSTALL.md の init 段階へ案内して終了 |
| 根拠のない区分（`unknown`） | 利用者に尋ねる。回答がなければその区分は書かない。必須区分なら終了報告で `unresolved` とし、INSTALL.md は手順ゲートで止まる |
| 根拠の食い違い（`conflict`） | 両方の出典を示して利用者が選ぶ。選ばれなければ書かない。必須区分なら同上 |
| 提案の提示後に対象ファイルが変わった | 反映せず、調査からやり直す |
| 利用者がすべて辞退 | 何も変更せず、`kaji doctor` の WARN が残ることを伝えて終了。必須区分が未解決なら終了報告で `unresolved` とし、INSTALL.md は手順ゲートで止まる（AGENTS.md があり `agents-md` が OK でも同じ） |
| CLAUDE.md だけから test / commit が解決済み | 変更なしで終了（`agents-md` の WARN は残る）。手順ゲートは通過し、staging する利用者文書はない |
| 独自 skill が `kaji-onboard` と同名 | 既存の `kaji init` の名前衝突として書き込み前に停止する（#584 の挙動のまま）。INSTALL.md は出力の案内に従うよう指示する |
| 本変更より前の版で導入済みで `kaji-onboard` がない repo | INSTALL.md は skill を前提にせず、adopting-kaji.md の手順の節（4 区分）を案内する。配布資材の更新は #673 の範囲 |

## 制約・前提条件

- 前提: #584 の `kaji init`、#671 の `kaji doctor` が main（`2cec20c`）に反映済み
- plugin、品質ゲートの新設、既存 CI・ビルド設定の変更、追加の設定形式は含めない（Issue「スコープ境界」）。`kaji init` / `kaji doctor` の判定ロジックと CLI 引数は変えない
- skill の本文は英語（`tests/test_skill_language.py` が日本語の混入を検査する）。人が読む報告は `_shared/output-language.md` に従う
- 同梱 skill の相対リンクは導入先で解決できる必要がある。`check_sources` と `tests/test_distribution_medium.py::TestResolutionWithoutKajiDocs` が検査する
- Claude Code は CLAUDE.md がある作業フォルダでは既定設定で AGENTS.md を読まない（README.md「Prerequisites」）。kaji の skill は `project-procedures.md` に従い AGENTS.md を明示的に読むため、手順の解決には影響しない。CLAUDE.md からの参照行は任意の提案に留める
- `project-procedures.md` は AGENTS.md があると CLAUDE.md を entry にしない。CLAUDE.md のみの repo に AGENTS.md を作るときは、CLAUDE.md 側の手順へのリンクを AGENTS.md の区分の行に置かないと、手順が辿れなくなる（提案はこれを満たす）
- 自動 commit / push はしない（#584 の方針と同じ）

## 方針

### 処理の流れ

```text
user ──"follow INSTALL.md"──▶ AI
  AI: survey (read-only) ─▶ adopted? ── yes ─▶ kaji init --profile (team join) ─▶ doctor ─▶ issue ─▶ run
                              │ no
                              ▼
      uv tool install kaji ─▶ choose profile ─▶ kaji init --dry-run ─▶ [approve] kaji init (--setup-labels)
        ─▶ procedures resolvable? ── no ─▶ /kaji-onboard: resolve 4 categories ─▶ proposals ─▶ [approve] write
        ─▶ kaji doctor ─▶ [approve] commit ─▶ [approve] push ─▶ [approve] issue ─▶ [approve] kaji run
```

### 追加・変更するもの（名前と責務のみ）

| 対象 | 責務 |
|---|---|
| `INSTALL.md`（新規） | 導入前の AI 向けの入口。順序・承認箇所・分岐を短く示し、詳細は既存文書へリンクする |
| `.claude/skills/kaji-onboard/SKILL.md`（新規） | 既存資産の調査、4 区分の判定、根拠付きの提案、承認された変更だけの反映 |
| `kaji_harness/distribution/allowlist.toml` | `[skills] include` に `kaji-onboard` を追加 |
| `kaji_harness/doctor/checks.py` の `check_agents_md` | WARN の `next:` を `/kaji-onboard` の案内に変更 |
| README.md / README.ja.md / llms.txt / docs/guides/adopting-kaji.md ほか | 「影響ドキュメント」の表のとおり同期 |
| `tests/` | 「テスト戦略」のとおり追加・更新 |

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 必須手順が未解決のときの進行 | test / commit が未解決なら commit・Issue 作成・初回 run に進まない | 既存契約 `.claude/skills/_shared/project-procedures.md`「When a required procedure is missing」（必須手順が未解決なら止まる）。review-design Finding 1 | INSTALL.md の手順ゲート（段階 7 と 8 の間）と `/kaji-onboard` の終了報告の 3 点。doctor の成功を代用にしない。CLI の判定は追加しない |
| commit 時の staging | 共有資材と承認された利用者文書の変更を分け、存在し変更されたものだけ追加 | adopting-kaji.md の共有資材の `git add` 例、Issue 本文「重要判断」2（承認された変更だけ反映）。review-design Finding 2 | 「変更したファイル」の一覧を終了報告で渡し、`git status --porcelain` で絞る。`-A` / `.` を使わない |
| onboarding の起動条件 | 情報不足時のみ `/kaji-onboard` を推奨 | Issue 本文「重要判断」1（2026-12-13 の #584 要件検討での利用者決定） | INSTALL.md 段階 6 の条件を「doctor の agents-md WARN、または test / commit が entry 文書から辿れない」と定め、skill 側も必須区分が resolved なら変更なしで終える |
| 既存資産の尊重 | 既存の AGENTS.md・CLAUDE.md・README・開発文書を尊重。入口は短く、詳細は既存の参照先 | Issue 本文「重要判断」1・3 | 書き込み先の 3 分岐（AGENTS.md あり / CLAUDE.md のみ / なし）、手順本文を複製せずリンクする、INSTALL.md の詳細は adopting-kaji.md へ委ねる |
| 変更の反映条件 | 根拠と差分を提示し、承認された変更だけ反映。判断できない手順は創作しない。整備済みなら変更なし | Issue 本文「重要判断」2（同日の利用者指示「推奨案で決定」） | `resolved` / `proposable` / `unknown` / `conflict` の 4 分類、提案ごとの承認、辞退時の無変更、提示後の変更検知でのやり直し |
| 自然言語での依頼 | AI に自然言語で導入を依頼できることを優先。設定の重複や選択式の追加構成を増やさない | Issue 本文「重要判断」3 | 依頼文は 1 行の URL 付き依頼。新しい設定キーや CLI 引数を足さない |
| README Quick start と llms.txt の書き換え | 本 Issue で行う | #584 設計書「影響ドキュメント」の README.md 行（「Quick start の書き換えは #672 の範囲」）、#671 設計書の同行、#584 本文「分割後の担当」 | Quick start の冒頭に INSTALL.md、Configure を `kaji init` 案内に置換、llms.txt の Setup を同期 |
| plugin を使わない | plugin なしで辿れる | Issue 完了条件 1、スコープ境界。#585 は独立（#580 段階 2） | INSTALL.md は `uv tool install kaji` だけを前提にし、plugin のインストールを指示しない |
| INSTALL.md の置き場と同梱の有無 | kaji repo のルートに置き、同梱しない。参照は絶対 URL | Issue 概要「ルートの INSTALL.md」（置き場は人の決定）。同梱しないことは AI 仮定: 導入前に読む文書で導入先に置く用途がなく、利用者の INSTALL.md と衝突し得る。review-design で確認 | allowlist に加えない。skill から参照するときは絶対 URL |
| INSTALL.md の節構成と承認箇所の一覧 | 「出力」に記した 13 節。承認箇所はラベル作成・文書変更・commit・push・Issue 作成・`kaji run` | AI 仮定（二方向ドア）: 完了条件 1 の列挙順と adopting-kaji.md の既存手順に合わせた。文書なので後から安く直せる。review-design と implement の Small テストで確認 | 節の順序をテストで固定せず、コマンドの妥当性と承認箇所の存在をテストする |
| `/kaji-onboard` の書き込み先 | AGENTS.md に最小限の行。CLAUDE.md のみの repo では短い AGENTS.md を新規作成し CLAUDE.md へリンク | AI 仮定（二方向ドア）: `project-procedures.md` が AGENTS.md を第一の entry とし、`kaji doctor` が AGENTS.md の有無を見る既存契約に合わせた。提案は利用者の承認を経るため誤りは導入時に止まる。review-design で確認 | CLAUDE.md の内容は移動・複製しない。CLAUDE.md への参照行は任意の別提案 |
| doctor の変更範囲 | WARN の `next:` の文言だけを変える | Issue 完了条件 3「doctor の WARN 案内…を同期」。adopting-kaji.md「The wording of the lines is for people」 | 状態・条件・終了コードは不変。内容判定の追加は代替案で不採用 |
| fixture の 4 種と検証範囲 | 文書なし / CLAUDE.md のみ / 整備済み / 独自 skill あり | Issue 完了条件 4 | 各 fixture で配布物の参照、doctor の案内、`kaji init` 再実行の無変更を Medium・Large で検証。AI の対話そのものは自動テストできないため、skill の契約を Small で固定し、実地確認はワークフロー完了後の確認項目に委ねる（AI 仮定、review-design で確認） |
| 「実サービス不要の初回導入手順を記録」の形 | スタブの `gh` と fixture repo での初回導入（init → doctor）のコマンドと出力を、implement の Issue コメントに記録する | AI 仮定（二方向ドア）: 完了条件 4 は記録先を定めていない。Large テストと同じ手順で再現できる形にする。review-design / review-code で確認 | 記録は Large テストの手順と一致させる |
| AGENTS.md に書く行の言語 | 既存の entry 文書の言語に合わせ、新規作成時は英語 | AI 仮定（二方向ドア）: 利用者文書の言語を変えない（既存資産の尊重）。提案時に利用者が確認できる | skill の契約に記す |

未決の一方向ドア: なし。根拠: 公開 CLI の引数・終了コード・永続ファイル形式は変えない（doctor は文言のみ、init は不変）。利用者 repo への書き込みはすべて提案ごとの承認を経る。正本間の優先順位の矛盾は見つからない（review-ready でも同じ確認）。

## テスト戦略

### 変更タイプ

実行時コード変更（`check_agents_md` の案内文）と配布資材の変更（新 skill、allowlist）と文書の変更が混在する。実行時コードと配布物に S / M / L を定義する。

### 実行時コード変更の場合

#### Small テスト

- `check_agents_md`: AGENTS.md なしで WARN、`next:` が `kaji-onboard` を案内し、4 区分の名前と adopting-kaji.md を含む。CLAUDE.md のみのときは理由に CLAUDE.md の扱いが残る。AGENTS.md ありで OK（`tests/test_doctor.py` を更新）
- `/kaji-onboard` の契約（新規 `tests/test_onboard_skill.py`、`tests/test_maintainer_sweep_skill.py` と同じ型）: frontmatter の `name` が `kaji-onboard`。`_shared/project-procedures.md` と `_shared/output-language.md` を参照する。承認前に書かない・辞退時は変更なし・commit / push をしない・必須区分が resolved なら変更なしで終える・`conflict` と `unknown` で利用者に尋ねる・ビルド / CI 設定と独自 skill を変更しない、の各規則が記されている。終了報告に「必須手順の最終状態（test / commit の resolved / unresolved）」「変更したファイルの一覧」「未解決時に commit・Issue 作成・初回 run に進まない旨」を含め、任意区分の未定義を停止理由にしない規則が記されている。INSTALL.md を相対パスで参照しない
- INSTALL.md の手順ゲートと staging（同 `tests/test_install_md.py`）: 段階 8 より前に test / commit の解決を確かめる手順ゲートがあり、未解決時に commit・push・Issue 作成・`kaji run` に進まず再開条件を示すこと、CLAUDE.md から解決済みなら WARN だけでは止まらないことが記されている。非対話例の `git add` が `AGENTS.md` / `CLAUDE.md` を固定で並べず、`-A` / `.` を使わない。共有資材の staging が `.kaji .claude .agents .kaji-artifacts/.gitignore` に限られる。段階 8 と非対話例で `commit` ゲート（`<commit gate>`）が staging の後・`git commit` の前にあり、失敗またはファイル変更で停止し、明示的な免除がある場合だけ省略すると記されている
- INSTALL.md の契約（新規 `tests/test_install_md.py`）: ルートに存在し英語である。コードブロック中の `kaji ...` 行がすべて `create_parser()` で解析できる（存在しない引数を案内しない）。`uv tool install kaji`、`kaji init --dry-run`、`kaji init --profile`、`kaji doctor`、`kaji run .kaji/wf/official/dev.yaml` と `kaji-onboard` を含む。承認箇所の節にラベル・commit・push・Issue・`kaji run` がある。plugin のインストールを指示しない。リンクは絶対 URL
- allowlist: `kaji-onboard` が `[skills] include` にあり、`check_sources(REPO_ROOT)` が空（既存の `test_check_sources_is_clean` が分類漏れ・壊れた参照を検出する。明示の assert を追加）

#### Medium テスト

新規 `tests/test_onboard_fixtures_medium.py`。`outside_project_tmp_path` の実 git repo に 4 種の fixture を作り、`plan_bundle(REPO_ROOT)` から作った同梱データとラベルのスタブ（`tests/test_repo_init_medium.py` と同じ方式）で `kaji init` と doctor の判定を実行する。外部サービスは呼ばない。

| fixture | 内容 | 主な検証 |
|---|---|---|
| 文書なし | README だけ | 導入後に `.claude/skills/kaji-onboard/SKILL.md` と `.agents/skills/kaji-onboard` があり manifest に記録。`agents-md` が WARN で `kaji-onboard` を案内 |
| CLAUDE.md のみ | 手順を書いた CLAUDE.md | CLAUDE.md がバイト単位で不変。`agents-md` が WARN（CLAUDE.md の扱いと `kaji-onboard` を案内） |
| 整備済み | 4 区分を書いた AGENTS.md と Makefile | AGENTS.md・Makefile が不変、`agents-md` が OK |
| 独自 skill あり | `.claude/skills/my-skill/SKILL.md` と AGENTS.md | 独自 skill が不変で manifest に入らない。`agents-md` が OK |

staging の正常経路: CLAUDE.md のみの fixture（`/kaji-onboard` が変更なしで終える経路を表す）で、INSTALL.md の共有資材の `git add` コマンドが AGENTS.md なしで成功し、`git diff --cached` に利用者文書が含まれないこと。同 fixture で承認された CLAUDE.md の参照行追加を模した変更を加えたとき、「変更したファイル」の規則（存在し `git status --porcelain` に現れるものだけ追加）で CLAUDE.md が staging され、差分確認の対象になること。AI の判断部分は模擬し、git の挙動だけを実 repo で確かめる。導入前の変更: コミット済みの独自 skill を導入前に編集した fixture では段階 8 のガードが失敗して何も staging されないこと、index に既存の変更がある場合も同様に止まること、段階 2 の確認が編集・未追跡の独自 skill、AGENTS.md の未コミット変更、staging 済みファイルを出力すること。

共通: 導入先に置かれた `kaji-onboard` の相対リンクがすべて導入先で解決する（`TestResolutionWithoutKajiDocs` と同じ検査）。`kaji init` の再実行で共有ファイル・manifest・利用者文書が不変で、ファイルや節が増えない。

#### Large テスト

新規 `tests/test_onboard_large_local.py`（`large_local`）。`tests/test_repo_init_large_local.py` と同じ手順で wheel をネットワークなしで build・隔離した `uv venv` に install し、スタブの `gh` / `claude` / `codex` を PATH に置く。上記 4 種の fixture で、インストールした `kaji init --profile claude-only` → `kaji doctor` を subprocess で実行し、wheel から `kaji-onboard` が導入されること、doctor の `agents-md` の状態と案内、終了コードが期待どおりであることを確かめる。スタブの agent は起動されたら失敗する。外部サービス・課金なし。このテストと同じ手順の実行記録を implement の Issue コメントに残す（完了条件 4 の「初回導入手順を記録」）。

AI の対話（`/kaji-onboard` が実際に提案・承認・反映を行うこと）は実エージェントを要し、決定的に再現できないため自動テストに含めない。skill の規則は Small で固定し、実 repo での確認はワークフロー完了後の確認項目で行う。

### docs-only / metadata-only / packaging-only の場合

#### 変更に応じた検証

- 文書: `make verify-docs`（変更ファイルは `python3 scripts/check_doc_links.py <files>`）
- 配布: allowlist を変えるため `make verify-packaging`
- 全体: `make check`

#### 恒久テストを追加しない理由

README.md / README.ja.md / llms.txt / adopting-kaji.md / docs/README.md / distribution.md / workflow_guide.md の文書同期には恒久テストを追加しない。`docs/dev/testing-convention.md`「docs-only / metadata-only / packaging-only changes」の 4 条件に沿った理由:

1. 独自のロジックの追加・変更を含まない（文章とリンクの同期だけ）
2. 想定される欠陥（リンク切れ）は既存の `make verify-docs` が検出する。案内するコマンドの正しさは、新規の INSTALL.md の Small テストと doctor のテストが別途担保する
3. 文言を固定するテストを足しても、回帰の検出情報はほとんど増えない
4. 上記の理由と、各文書の同期箇所（本設計書「影響ドキュメント」）をレビューで確認できる

### 長時間 acceptance の配置

なし。根拠: 入れ子の `kaji run`、外部エージェントを含む dogfooding、修正ごとの新環境での受け入れ繰り返しを含まない。最も重い Large テストは wheel の build とインストールで、既存の `test_repo_init_large_local.py` と同じ規模（fixture 4 種でも build と install は 1 回）であり、配置先の implement step のタイムアウト（公式 `dev.yaml` の 6000 秒）の 25%（1500 秒）を超える単一の検証にはならない。PyPI 版を使った実 repo での導入確認は Issue の「ワークフロー完了後の確認項目」に分離済み。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| INSTALL.md（新規・英語） | あり | 完了条件 1 の入口 |
| README.md | あり | Quick start に INSTALL.md の最短経路、Prerequisites と Configure を `kaji init` に同期（#584・#671 設計書で本 Issue に委ねられた範囲） |
| README.ja.md | あり | `.ja.md` は任意だが README は対で管理されている（docs/README.md「Translation file policy」）。Quick start の入口だけを同期する |
| llms.txt | あり | Start Here と CLI and Setup を同期（完了条件 3） |
| docs/guides/adopting-kaji.md | あり | 既存 repo 向け英語ガイド。AI 経由の導入節と `agents-md` の行（完了条件 3） |
| docs/README.md | あり | Tutorials の adopting-kaji.md の説明に AI 経由の導入を足し、INSTALL.md への導線を置く |
| docs/dev/distribution.md | あり | 「A new onboarding skill…」の行を、`kaji-onboard` を含めた現状に改める |
| docs/dev/workflow_guide.md | あり | 手動で起動する skill の一覧に `/kaji-onboard`（導入先 repo 向け）を加える |
| docs/reference/configuration.md | なし | 設定キー・ファイル形式は変えない |
| docs/ARCHITECTURE.md | なし | モジュール構成と import 境界は変えない |
| docs/adr/ | なし | 新しい技術選定はない |
| docs/cli-guides/ | なし | CLI の仕様は変えない（doctor の文言のみ。表は adopting-kaji.md にある） |
| docs/guides/python-starter.md / typescript-starter.md | なし | starter から作った repo は整備済みで、案内の対象外（`kaji doctor` の案内は adopting-kaji.md を参照） |
| AGENTS.md | なし | kaji 自身の開発規約は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #672 本文 | https://github.com/apokamo/kaji/issues/672 | 完了条件 1〜6、スコープ境界（plugin・品質ゲート新設・CI 変更・追加の設定形式を含めない）、重要判断 1〜3 |
| Issue #580 | https://github.com/apokamo/kaji/issues/580 | 段階 2「INSTALL.md に従って kaji を導入して」と AI に依頼し、既存の開発手順を尊重したまま最初の run まで進める。#585 は独立 |
| Issue #584 本文と設計書 | https://github.com/apokamo/kaji/issues/584 、draft/design/issue-584-feat-repo-kaji-init-github.md | 「分割後の担当」で #672 は AI 導入・Quick start・リリース後の初回 run 確認。スコープ境界は「文書の自動編集は含めない」。影響ドキュメントの README.md 行は「Quick start の書き換えは #672 の範囲」 |
| #671 設計書 | draft/design/issue-671-feat-kaji-doctor.md | 影響ドキュメントで README.md の Quick start は #672 の範囲 |
| 手順の解決規則 | .claude/skills/_shared/project-procedures.md | 4 区分、entry は AGENTS.md・なければ CLAUDE.md、区分の行の相対リンクだけを辿る、test / commit は実行可能なコマンドが必要 |
| doctor の agents-md | kaji_harness/doctor/checks.py `check_agents_md` | AGENTS.md の有無で OK / WARN。CLAUDE.md のみなら「skills use CLAUDE.md until then」、`next:` は adopting-kaji.md を参照 |
| 導入ガイド | docs/guides/adopting-kaji.md | `kaji init` の非対話の引数（`--profile`、`--setup-labels`、`--dry-run`）、共有ファイルの commit と push、doctor の表、「The wording of the lines is for people; scripts rely on the exit status and the leading status word」 |
| 配布の仕組み | docs/dev/distribution.md、kaji_harness/distribution/allowlist.toml | `[skills] include` と exclude 群、「A new onboarding skill: add it to `[skills] include` when it is added」、`[docs]` の分類と `check_sources`、`index.json` の `skills` による `.agents/skills/<name>` リンク |
| README Quick start | README.md「Quick start」 | Prerequisites が `.claude/skills/` の skill を前提にしている。Claude Code が CLAUDE.md の存在時に AGENTS.md を読まない条件 |
| Claude Code の指示ファイル | https://code.claude.com/docs/en/memory#choose-which-instruction-files-load | README が引用する公式文書。CLAUDE.md と AGENTS.md の読み込み条件 |
| llms.txt | llms.txt「CLI and Setup」 | Git からのインストールと「#242 で追跡」の記述が残っている |
| 翻訳ファイルの方針 | docs/README.md「Translation file policy (.ja.md)」 | 英語が正本、`.ja.md` はベストエフォート。README.md と README.ja.md は対 |
| テスト規約 | docs/dev/testing-convention.md | S / M / L の定義と省略の 4 条件 |
| 既存テストの型 | tests/test_repo_init_medium.py、tests/test_repo_init_large_local.py、tests/test_maintainer_sweep_skill.py、tests/test_skill_language.py | 実 git repo と `plan_bundle` の同梱データとスタブ、wheel のオフライン build とスタブの `gh`、skill 契約の Small テスト、skill 本文の英語検査 |
| uv tool | https://docs.astral.sh/uv/guides/tools/ | `uv tool install` / `uv tool upgrade` によるツールの導入と更新 |

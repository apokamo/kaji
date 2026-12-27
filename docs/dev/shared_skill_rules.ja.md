# Shared Skill Rules

[English](shared_skill_rules.md)（英語正本）

workflow 横断で使うスキルの責務境界を定義する。

## `/kaji-i-pr` の責務

- worktree / branch 解決
- 未コミット変更の確認
- PR の題名と本文を書くこと
- `kaji issue create-pr`: push と PR の作成（`gh pr create` の直接呼び出しは禁止。Skill markdown 内 placeholder は `[issue_id]` / `[issue_ref]` を使用）

## `/kaji-i-pr` が持たない責務

- workflow 固有の完了条件判定
- dev / docs-only の個別ルール判定
- docs の新設や docs 同梱の妥当性判定
- レビューのやり直しの代行判断。dev workflow では、`kaji issue create-pr` が、合格した版と条件が変わっていないことを確かめるだけとする

workflow 固有の最終判定は `kaji-issue-review-code`（修正後は `kaji-issue-verify-code`）または `kaji-i-doc-final-check`（custom `dev-small` では `kaji-issue-small-change-review`）が持つ。

## レビューサイクルの責務境界

| 責務 | 担当スキル |
|------|-----------|
| 新規指摘 | `kaji-issue-review-design`, `kaji-issue-review-code`, `kaji-i-doc-review` |
| 修正確認（新規指摘は修正による退行に限り、判定に含める） | `kaji-issue-verify-design`, `kaji-issue-verify-code`, `kaji-i-doc-verify`, `kaji-pr-verify`, `kaji-incident-verify` |
| dev-small の独立レビュー・最終確認 | `kaji-issue-small-change-review`（`review-change` は新規指摘、`verify-change` は修正確認。ただし全体レビューが未完了の範囲には新規指摘可） |

`fix/verify` 系（`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-i-doc-fix` / `kaji-i-doc-verify` / `kaji-incident-fix` / `kaji-incident-verify`）は
レビューサイクルの収束保証のため、反論の扱いを [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) に揃える。
修正側は処置表（`同意` / `反論`）で答え、確認側は処置表の行ごとに共通の結果区分で採否を決める。
確認側の新規指摘は修正による退行に限り、必ず判定に含める（`rebuttal.md` § 5）。前回の指摘とも修正とも関係のない発見は判定に含めず報告だけにする。
ただし `rebuttal.md` § 5 に挙げた検査は範囲を狭めない。`verify-change` の全体レビュー・HEAD 時点の検査、`kaji-issue-verify-code` と `kaji-pr-verify` が実行するテストと gate（失敗したら `PASS` にしない）、fix-ready の後の `kaji-issue-review-ready` の再レビューである。
docs workflow の最終確認（`kaji-i-doc-final-check`）の 2 回目以降の `BACK` は、理由を `rebuttal.md` § 6 の 3 つに限る。
設計・コードの 6 skill（設計・コードの `kaji-issue-review-*` / `kaji-issue-fix-*` / `kaji-issue-verify-*`）は加えて [`_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md) に従う。この 6 skill の `Must Fix` の定義は、その § 2 だけに置く。違反、対応している使い方で起こる実害、元に戻せない損失か安全上の問題のどれかに当たるものを指す。review は、当たらない指摘をすべて `Should Fix` として報告に残し、差し戻しの理由にしない。Must Fix には、必要な結果と理由を書く。fix は同意した修正の範囲を指摘に見合うよう保ち、定義のどれにも当たらない指摘には `Not a Must Fix` として反論できる。verify はその反論を同じ定義で判定し、結果を満たす別解を受け入れる。他の skill はこのファイルを使わず、そのレビューで反論できるのは `rebuttal.md` § 2 の 4 条件だけである。

## 共通参照ドキュメント

| 共通ルール | パス | 用途 |
|-----------|------|------|
| すべての工程に共通する大方針 | `.claude/skills/_shared/principles.md` | すべての agent step が prompt を通して読む。workflow の外で方針を決める skill（`kaji-issue-create` / `kaji-grill-me` / `kaji-issue-policy-check`）も読む。詳細なルールは書かない |
| worktree パス解決 | `.claude/skills/_shared/worktree-resolve.md` | Issue 本文 NOTE ブロックから worktree パスを取得 |
| 無関係な問題の報告 | `.claude/skills/_shared/report-unrelated-issues.md` | 作業中に発見した無関係な問題の報告手順 |
| レビュー指摘への反論 | `.claude/skills/_shared/rebuttal.md` | 処置表・反論してよい条件・結果区分・修正による退行・docs workflow の最終確認の差し戻しの決まり |
| 修正の commit | `.claude/skills/_shared/fix-commit.md` | `kaji-issue-fix-code` と `kaji-pr-fix` が使う。始める前からある変更の確認、gate の合格の条件、修正したファイルだけの commit |
| 修正の確認と PR のレビューでのテストと gate | `.claude/skills/_shared/verify-gate.md` | `kaji-issue-verify-code`、`kaji-pr-verify`、`kaji-review`（コードレビューが PR の head を合格にしていないとき）が使う。走らせるもの、合格の条件、失敗の振り分け |
| `Must Fix` の定義、必要な結果、見合った修正 | `.claude/skills/_shared/review-proportionality.md` | 設計・コードの review / fix / verify の 6 skill だけが使う。Must Fix の定義、必要な結果と理由、同意した修正の範囲、反論条件 4 の 3 項目の比較、`Not a Must Fix` の反論、別解・同じ原因の別経路・追加した責務の検証 |
| 重要判断と provenance | `.claude/skills/_shared/critical-decision-checklist.md` | 人間決定・AI 仮定・one-way door の分類と停止条件 |

## 重要判断の伝播（共通）

`kaji-grill-me` / `show-and-grill` / `kaji-issue-review-ready` / `kaji-issue-design` / `kaji-issue-review-design` は
[`critical-decision-checklist.md`](../../.claude/skills/_shared/critical-decision-checklist.md)
を単一情報源として使う。人間が指定した source of truth と重要方針を後段へ伝播し、
AI の仮定は provenance で区別する。記述を補えば直る不備は `RETRY`、人間の決定が
存在しない one-way door は `ABORT` とし、AI の fix step へ判断を委ねない。

`kaji-grill-me` / `show-and-grill`（どちらか 1 つを人間が選ぶ）だけは workflow 外の有人
front-load であり、未決を質問して Issue 本文へ固定する。後続 3 skill は無人 workflow 内でその決定を検査・伝播し、新たな人間判断を
代行しない。

## 実行期限と checkpoint（共通）

agent step の hard deadline は延長されず、prompt のコンテキスト変数 `attempt_deadline_utc` /
`step_timeout_seconds` で確認できる（Issue #421）。長時間処理を行う skill は残時間を確認し、期限内に
完了できない場合は外部副作用を完了してから最後に verdict を保存する。status は prompt の status 候補内に限る。
規則の書き方は [skill-authoring.md](skill-authoring.md) § 実行期限と期限前 checkpoint を参照する。
設計段階の長時間 acceptance の配置規則は `kaji-issue-design` / `kaji-issue-review-design` が持つ。

## verdict 永続化（共通）

すべての workflow スキルは作業完了時に verdict を **artifact `verdict.yaml`（primary）+ 作業報告 Issue comment 末尾の `---VERDICT---` block（fallback）+ stdout（互換）** の 3 経路で残す（Issue #220）。harness は `verdict_path`（exec_script では env `KAJI_VERDICT_PATH`）で保存先 attempt の絶対パスを注入し（agent step は `verdict_path` を直接書かず、prompt の `kaji verdict publish` で検証済みの内容を原子的に公開する。Issue #568）、解決順は artifact → comment → stdout（exec / exec_script step は comment を見ず artifact → stdout のみ。Issue #449）。verdict 専用コメントは新設せず、既存の作業報告コメント末尾に block を追記するだけでよい。詳細・YAML 例・stdout 段階廃止方針は [skill-authoring.md](skill-authoring.md) § verdict 出力規約 を参照。

## 後方互換（共通）

ADR 008（[`docs/adr/008-no-backward-compat-layer.md`](../adr/008-no-backward-compat-layer.md)）に従い、
kaji は**後方互換レイヤを書かない**。

- 旧フォーマット読み取り・フォールバック・バージョン分岐を skill / harness に実装しない。
  レビュー（人間・agent とも）は互換フォールバックの追加を指摘・要求しない。
- 破壊的変更は CHANGELOG / GitHub Release notes の BREAKING セクションで
  **3 要素**（壊れる契約 / 影響の判定方法 / 適用指針）を明示する。`/kaji-release` skill
  Step 3 がこの 3 要素の充足を確認する。
- 曖昧状態で破壊的操作を行わない fail-safe（例: 検出不能時は上書きせず ABORT）は
  後方互換ではなく恒久的な安全設計であり、本ルールの対象外（引き続き推奨）。

## verdict マーカー契約（producer / consumer）

cross-skill 契約（BACK 再入検出など）は SKILL.md の散文ではなく **CLI / harness 層**
に置く（ADR 008 決定 3）。判定コメントの合意点として `kaji issue comment` の verdict
マーカーを用いる。**契約の正本は CLI コード**（`kaji_harness/providers/markers.py` の
`build_kaji_verdict_marker` + 語彙検証）であり、本節はその案内。

- **producer（判定を発行する skill）**: 判定コメント投稿時に
  `--verdict-step <step> --verdict-status <STATUS>` を **無条件付与**する。CLI が
  body 1 行目に `<!-- kaji-verdict: step=<step> status=<STATUS> -->` を決定的に
  埋め込む。`<STATUS>` は当該 skill が `---VERDICT---` で返す status と一致させる。
  「BACK のときだけ付ける」条件付き出力は**禁止**（付け忘れが silent に契約を壊すため。
  本マーカー導入の契機となったバグの発生機序そのもの）。
  - 現行 producer: `kaji-issue-review-code` / `kaji-issue-implement` /
    `kaji-issue-review-design` / `kaji-issue-design` / `kaji-update-starter` /
    `kaji-review-starter-update` / `kaji-release-starter` / `kaji-issue-small-change-execute` /
    `kaji-issue-small-change-review` / `kaji-issue-review-ready` / `kaji-issue-fix-ready` /
    `kaji-issue-fix-design` / `kaji-issue-verify-design` / `kaji-issue-fix-code` /
    `kaji-issue-verify-code` / `kaji-i-doc-update` / `kaji-i-doc-review` / `kaji-i-doc-fix` /
    `kaji-i-doc-verify` / `kaji-i-doc-final-check` / `kaji-worktree-prepare` / `kaji-issue-close`
  - `kaji-issue-close` は PASS のときだけ報告コメントを投稿するため、
    `--verdict-status PASS` を固定で付ける（ABORT 時はコメントを投稿せず stdout に verdict を出す）
  - `kaji-issue-start` は SKILL.md からではなく exec_script の entry（`kaji_harness.issue_start`）が
    同じ marker `<!-- kaji-verdict: step=start status=PASS -->` を付けて PASS のときだけ報告を投稿する
    （Issue #569。metadata は付けない。ABORT 時はコメントを投稿しない）
  - `kaji-update-starter` / `kaji-review-starter-update` は `--verdict-meta key=value` を繰り返し指定し、
    target / base / candidate を marker へ埋め込む。`kaji-release-starter` は resolver の consumer であり、
    自身の verdict marker へ meta を付けない。`kaji-issue-review-code` は `head`（レビューした 40 文字の SHA）と
    `criteria`（`kaji issue criteria` の `digest`）、`kaji-issue-verify-code` は `head` を、status によらず付ける。
    読むのは `kaji issue create-pr` と `kaji issue read-verdicts --for review`。key は `^[a-z][a-z0-9_]*$`、value は
    `^[A-Za-z0-9][A-Za-z0-9._/-]*$`。meta 無し marker は従来どおり有効
- **read-verdicts consumer（始めるときに過去の判定を読む step）**: `kaji issue read-verdicts <issue_id>
  --for <step_id>` が、step `<step_id>` の読む過去の判定を選ぶ（Issue #720）。skill に書くのは呼び出しと
  結果の扱いだけで、marker を独自の bash / `jq` で照合しない。規則の正本は `kaji_harness/verdict_history.py` の
  `READ_RULES` で、次の表はその案内。

  | `--for` | skill | 読み取ること |
  |---|---|---|
  | `review-ready` | `kaji-issue-review-ready` | 再レビューかどうか。最新の `review-ready` の `RETRY` の後に `fix-ready` の `PASS` があり、`review-ready` の marker がない（`state`: `rereview` / `normal`） |
  | `design` | `kaji-issue-design` | 未処理の差し戻し。全 step の `BACK` / `BACK_DESIGN`。後の `design` の `PASS` で処理済みになるのは `final-check` の `BACK_DESIGN` だけ。それ以外は、最新の 1 件が最後の `design` の `PASS` より後かどうかを `latest_open_after_pass` で見分ける |
  | `implement` | -（独自の workflow 用） | 未処理の差し戻し。後に `implement` の `PASS` がない `final-check` の `BACK_IMPLEMENT`。kaji の dev workflow に `final-check` はないため、kaji の skill は使わない |
  | `doc-update` | `kaji-i-doc-update` | 未処理の差し戻し。後に `doc-update` の `PASS` がない `final-check` の `BACK` |
  | `final-check` | `kaji-i-doc-final-check` | 自分が返した `BACK` / `BACK_DESIGN` / `BACK_IMPLEMENT` の通算。過去の run の分も処理済みの分も含む |
  | `fix-ready` | `kaji-issue-fix-ready` | 最新の `review-ready` のコメント。`RETRY` でなければならない。最新の marker が不正なら exit 5 で止まり、古い `RETRY` には遡らない |
  | `fix-design` | `kaji-issue-fix-design` | `review-design` / `verify-design` の最新の `RETRY` |
  | `fix-code` | `kaji-issue-fix-code` | `review-code` / `verify-code` の最新の `RETRY` |
  | `change` | `kaji-issue-small-change-execute` | 最新の `change` の `RETRY`。初回は存在せず、それも正常な結果 |
  | `fix-change` | `kaji-issue-small-change-execute` | `review-change` / `verify-change` の最新の `RETRY` |
  | `review-change` | `kaji-issue-small-change-review` | 最新の `change` の `PASS` |
  | `verify-change` | `kaji-issue-small-change-review` | 最新の `fix-change` の `PASS` と、`review-change` / `verify-change` の最新の `RETRY` |
  | `review` | `kaji-review` | コードレビューが合格にした版。`review-code` / `verify-code` を通じて最新の判定が、`head` を持つ有効な `PASS` のとき。選び方は `kaji issue create-pr` と同じ。ないこと（docs、dev-small、後の `RETRY`）も正常な結果で、理由が付く |

  - 出力と終了コードは [github-mode.ja.md](../cli-guides/github-mode.ja.md) § 2.1.1。0 以外で終わったら、skill は
    `ABORT` を返す。「差し戻し 0 件」と「初回」は、終了コード 0 の結果としてだけ現れる
  - 差し戻しの 2 つの数え方（`design` / `implement` / `doc-update` と `final-check`）は
    `.claude/skills/_shared/rebuttal.md` § 6 に従う
  - artifact は読まない。1 つの step の最新の判定を artifact からの補完も含めて読むときは、下の `resolve-verdict` を使う
- **resolve-verdict consumer**: `kaji issue resolve-verdict <issue_id> --step <step>
  [--require-meta <key>]... [--run <run_id> | --current-verdict-path <path>]` が対象 step の
  最新コメント一件を選び、`step / status / meta / created_at` JSON を返す。未検出、最新 marker
  不正、必須 meta 欠落は区別された非 0 で fail-closed。後続 RETRY / ABORT は過去 PASS を構造的に
  失効させる。marker が**存在する限り** artifact は一切読まない（marker 不正・必須 meta 欠落も
  救済しない）
  - **artifact fallback**: marker が存在せず run コンテキストがある場合に限り、その run（対象 step が
    一度も実行されていなければ `recovery-chain.json` の復旧元 run）の**最新 attempt** の
    `verdict.yaml` から解決する。過去 attempt には遡らない。run コンテキストは明示 option
    （harness step は注入された `[verdict_path]` を `--current-verdict-path` へ渡す。人間は
    `--run`）> 環境変数 `KAJI_VERDICT_PATH`（exec / exec_script step に runner が注入）の順。
    特定できなければ従来どおり exit 4
  - **出力の判別**: artifact 解決時のみ `source: "artifact"`、`run_id` / `requested_run_id` /
    `attempt` / `verdict_path` / `ended_at`（`meta` は常に `{}`、`created_at` は無い）を返す。
    `source` key が無ければ marker 解決。最新 attempt が採用不能（`verdict.yaml` 欠落・破損、
    `result.json` の異常終了・status 矛盾）なら exit 7。artifact 解決時に `--require-meta` が
    あれば exit 6
  - **時刻比較**: 新旧比較は marker なら `created_at`、artifact なら `ended_at` を **ISO 8601 の
    時刻として**比較する（`Z` と `+00:00` の表記差があるため文字列比較しない）。`ended_at` が
    `null`（時刻不明）で新旧比較が必要な consumer は、推測せず停止する
- **語彙**: `--verdict-step` は `^[a-z][a-z0-9_-]*$`、`--verdict-status` は
  `PASS` / `RETRY` / `ABORT` / `BACK` / `BACK_<UPPER>`（`BACK_[A-Z0-9_]+`、
  [`workflow-authoring.md`](workflow-authoring.md) § `BACK_*` 文法と整合）。不正語彙・
  片方のみのフラグ指定は fail-loud（exit 2）。
- **BREAKING 適用指針**: 下流 repo で判定コメントを投稿する skill をカスタマイズして
  いる場合、producer 側は投稿コマンドへ `--verdict-step/--verdict-status` を付与
  （呼び出し 1 行の差し替え）、consumer 側は `kaji-issue-design` Step 1.6 と同じく `kaji issue read-verdicts` を呼び出す。

## スキル実体

- 実体: `.claude/skills/`
- 互換導線: `.agents/skills/` の symlink

新規スキル追加や改名時は `.claude/skills/` を先に更新し、`.agents/skills/` に symlink を追加する。codex step で使う skill では、step の workdir から Git repo root までのどこか（通常は repo root の `.agents/skills/`）に symlink が必須で、欠けていると preflight がエラーにする（[skill-authoring.md](./skill-authoring.md)）。

## auto close keyword 回避

### GitHub 仕様（公式）

`provider.type='github'` 配下では、**PR description**（および default branch に
merge された commit message）内の以下パターン（大小区別なし、word boundary 単位
で検出）が auto-close keyword として解釈され、PR が default branch に merge され
た時点で issue が自動 close される（仕様:
[Linking a pull request to an issue using a keyword](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)）。

- `Closes #N` / `Closing #N` / `Close #N` / `Closed #N`
- `Fixes #N` / `Fix #N` / `Fixed #N`
- `Resolves #N` / `Resolve #N` / `Resolved #N`

issue reference の form は `#N` / `owner/repo#N` / issue URL。GitHub の closing
pattern には `Implements` 系は **含まれない** が、kaji workflow では起点で抑止
する追加ルールとして本規約に含める（保守的防御）。

さらに GitHub 仕様上、**PR と issue の「リンク」と merge 時 auto-close は不可分**
である。リンクされた PR が default branch に merge されると linked issue は自動
close される。これはリンクの作成方法（closing keyword / sidebar の手動リンク /
`createLinkedBranch`）に依存しない、リンクそのものの性質である（仕様:
[Linking a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)）。
したがって「Issue 側に linked PR を表示しつつ auto-close は避ける」は、
keyword 表記の工夫では達成できず、後述のリポジトリ設定でのみ達成できる。

### 前提条件: リポジトリ設定で auto-close を無効化していること

本規約は、以下のリポジトリ設定が **無効化されている** ことを前提とする。

| 項目 | 内容 |
|------|------|
| 設定名 | **Auto-close issues with merged linked pull requests** |
| 場所 | Settings → General → Features → Issues |
| 本リポジトリ（apokamo/kaji）の状態 | **無効化済み**（linked PR を merge しても issue は自動 close されない） |
| API からの検証 | **不可**。REST（`gh api repos/<owner>/<repo>`）にも GraphQL にも当該フィールドは公開されておらず、機械的に検証できない |

- この設定を再び有効化すると、`/kaji-i-pr` が生成する PR の merge 時に issue が
  意図せず close される。kaji は `/kaji-issue-close` による明示 close を前提とする
  運用のため、**設定を変更しないこと**。
- skill 群を **他リポジトリで流用する場合**、同設定の無効化が前提となる。
  無効化できない環境では PR description の live closing keyword を使わない運用
  （linked PR アイコンを諦める）に切り替える必要がある。

### PR description の closing keyword（`/kaji-i-pr` のみ許可 / 必須）

- **`/kaji-i-pr` が生成する PR description には live closing keyword（`Closes` +
  `#` + issue 番号）を 1 行含める**（テンプレート上の表記は `Closes [issue_ref]`）。
  これは PR↔Issue の紐付け（Issue 側 sidebar / 一覧での linked PR 表示）を
  自動化できる唯一の手段であるため（既存 PR を issue に手動リンクする public API
  は存在しない）。
- 上記 1 行を **例外**とし、PR description のそれ以外の箇所（Summary / Changes /
  Test Plan 本文など）では、後述の共通規約どおり close keyword + `#N` 表記を
  書かない。
- **commit body 側（merge commit message を含む）の回避規約は維持する**（次節）。
  GitHub の auto-close には linked PR 経由と commit message 経由の 2 経路があり、
  当該リポジトリ設定が抑止するのは前者のみ。commit message 経由（commit が default
  branch に到達した時点で close される経路）をカバーする保証はないため、回避規約を
  残す。

### 共通規約（仕様準拠 / 必須）

skill が生成する **commit body**、および **PR description**（`/kaji-i-pr` の
`Closes [issue_ref]` 行を除く）に対して必須:

- close keyword（`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` /
  `Implement(s|ing|ed)?`）の直後に `#` + 数字が連続するテキストを書かない。例文
  を書く必要があるときは:
  - 数字部分を `<N>` placeholder にする（例: `Fix #<N>` / `Closes #<N>`）
  - もしくは keyword と `#` を文字列リテラルとして分離する
    （例: `` `Clos``es #1` ``）
- review item index の参照は `Must Fix item N` / `Must Fix 指摘 N` / `point N` 等
  を使い、`Must Fix #N` / `(Fix #N)` のような close keyword と隣接する `#` 表記を
  避ける
- issue 参照は `gh:N` 形式や `Issue N` 表記で明示する（`#N` 単独表記を
  避ける）

#### placeholder convention 使い分け

| 用途 | 推奨表記 | 例 | 備考 |
|------|---------|-----|------|
| spec / API の literal 例文 | `#<N>` placeholder | `Fix #<N>` / `Closes #<N>` | `<N>` を明示することで close keyword pattern と grep の両方で生 hazard と区別できる |
| review item / 指摘の参照 | `item N` 形式 | `Must Fix item 3` / `指摘 5` | `#` を伴わないので auto-close 対象外 |
| forge 上の issue 参照 | `gh:N` 形式 / `Issue N` 表記 | `gh:7 を close する` | `#N` 単独は避ける |
| 句読点で隣接する場合 | 1 char 以上の空白を keyword と `#` の間に挟まない placeholder 化 | `(Closes #<N>)` ではなく `(closes-pattern: item N)` | 句読点内でも word boundary で match するため隣接配置自体を避ける

### kaji の追加運用ルール（仕様外 / 保守的防御）

GitHub 仕様の対象では **ない** が、kaji workflow では起点で抑止する追加ルール:

- **`Must Fix [N]` / `Fix [N]` 等の角括弧表記も使わない**。GitHub closing pattern
  対象ではないが、review workflow の出力が後で commit / PR description へ転記
  される導線で `[` `]` が `#` に書き換わる事故を避けるため、index 自体を
  `item N` / `指摘 N` 形式で統一する
- **`Implements #N` 系も使わない**。GitHub closing pattern 対象外だが、誤検出 /
  外部ツールの追従に備えて placeholder 化する
- **`kaji issue comment` 本文での `#N` 表記も避ける**。Issue comment 単体では
  issue を close しないが、comment 内容を後で commit / PR description へ転記
  する際の hazard 持ち込みを起点で防ぐ
- **`draft/design/` 配下の設計書は対象外**（GitHub は PR description のみ scan）。
  ただしその内容を commit body / PR description に引用・要約しない（path だけ書く）

### 影響を受ける skill

`/kaji-issue-design`, `/kaji-issue-implement`（Step 8.5
pre-handoff review 出力）, `/kaji-issue-review-design`, `/kaji-issue-review-code`,
`/kaji-issue-fix-design`, `/kaji-issue-fix-code`, `/kaji-i-doc-review`, `/kaji-i-doc-fix`, `/kaji-pr-fix`,
`/kaji-pr-verify`, `/kaji-i-pr`, `/kaji-i-doc-final-check`,
`kaji-issue-small-change-execute`, `kaji-issue-small-change-review`（dev-small）

### push / push 後の検証

- **push 前**: 該当範囲の commit body を grep し hazard pattern が無いことを
  確認する:
  ```bash
  git log <range> --format='%B' | \
    grep -iE '\b(clos(e[sd]?|ing)|fix(e[sd]|ing)?|resolv(e[sd]?|ing)|implement(s|ing|ed)?)\s*:?\s*#[0-9]'
  ```
  1 件でも match したら commit を amend して placeholder 化してから push する。
  PR description では、match が **`/kaji-i-pr` テンプレートの `Closes <issue_ref>` 行 1 件のみ**で
  なければならない（それ以外の match は placeholder 化する）。`kaji issue create-pr` が、何も書き込まないうちに、
  `owner/repo#N` と Issue の URL の形も含めて検査し、直すまで PR を作らない。`gh pr edit` で渡す本文は、
  自分で grep する。
- **push 後**（PR を作れなかったときも）: 意図しない close が発生していないか確認する:
  ```bash
  # 開いている issue を一覧（push 前との差分で消えた N を特定）
  gh issue list --repo <owner>/<repo> --state open

  # 該当 N の close 経緯を確認
  gh issue view <N> --repo <owner>/<repo> --comments

  # reopen
  gh issue reopen <N> --repo <owner>/<repo>
  ```
  原因 commit を amend / 追加 commit で hazard 表記を placeholder 化し、
  workflow が再生成しないよう生成元（skill markdown / prompt）にも反映する

skill SKILL.md / docs 配下の例文を追加・変更する際も同規約を適用し、placeholder
形式（`Fix #<N>` / `Closes #<N>` / `Must Fix item N`）に揃える。

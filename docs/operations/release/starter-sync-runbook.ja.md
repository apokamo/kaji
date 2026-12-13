# Managed Starter Sync Runbook

[English](starter-sync-runbook.md)（英語正本）

kaji Release 後に managed starter を追随、独立 review、snapshot 公開する運用の正本。
starter repository は kaji が所有する配布 repository とし、作業・不具合は kaji Issue で管理する。

## Managed starters

| repository | default local path | quality gate source |
|---|---|---|
| `apokamo/kaji-starter-python` | kaji main worktree の sibling `../kaji-starter-python` | starter repository の実体 |
| `apokamo/kaji-starter-typescript` | kaji main worktree の sibling `../kaji-starter-typescript` | starter repository の実体 |

新しい言語の starter はこの表へ追加する。skill は tracking Issue の `starter_repo` を入力とし、
manifest / lockfile / quality gate を repository から解決する。

## Tracking Issue

同じ starter の未完了な追随作業は、**未完了期間ごとに 1 件**の open tracking Issue へ集約する
（kaji Release ごとには作らない）。starter 側 Issue は使わない。発見キーは `starter-sync` label
（title の owner/repo 文字列検索はしない。title 編集による under-collect と重複 Issue 作成を
防ぐため）。

GitHub の Issue title: `[starter-sync]: owner/repo の kaji 追随`（version を含めない）。
本文（**1 行目が schema marker** — `parse_tracking_issue_body` は marker が本文の先頭行にあることを
要求するため、title の H1 をここに重ねてはならない）:

```markdown
<!-- kaji-starter-sync: v1 -->
starter_repo: owner/repo
starter_path: /optional/non-standard/path

## Sync tasks

| target_kaji_release | status | batch | result |
|---|---|---|---|
| vX.Y.Z | open | - | - |
```

`## Sync tasks` 表が状態の正本。行ごとの語彙:

| 列 | 語彙 | 意味 |
|---|---|---|
| `target_kaji_release` | `vX.Y.Z` | この行が追随する kaji Release。重複禁止・版順序で管理する |
| `status` | `open` / `syncing` / `done` | 未着手 / 進行中の batch に属する / 完了（公開または統合済み） |
| `batch` | `-` または `bN` | 1 回の追随タスクが束ねる Release 集合の永続表現。`open` 行は常に `-`、`syncing` / `done` 行は必須。既存最大値 + 1 で採番し再利用しない |
| `result` | `-` / `N/A` / starter tag | `open` / `syncing` 行は常に `-`。`done` 行は公開した starter tag、または束ねた他行へ統合された場合は理由付きで `N/A` |

進行中かどうかは本文の `status`（`syncing` 行の有無）だけで判定する。verdict marker
（`target=` / `base=` / `candidate=` の SHA レベル証跡）は完了後も Issue コメントに恒久的に残る
ため、進行判定には使わない（target/base/candidate の SHA 証跡としては引き続き正本）。

旧 schema（`target_kaji_release:` 単一 key 形式、schema marker なし）は互換読み取りをせず、
CLI が fail-loud で拒否する（BREAKING、ADR 008）。既存の旧 schema tracking Issue の書き換えは
運用者が個別に行う。

kaji GitHub Release 本文の repository 別状態表を状態正本とする。

| repository | status | tracking Issue | starter Release / N/A 理由 |
|---|---|---|---|
| owner/repo | PENDING | #123 | - |

単一の集約 status は置かない。各行が独立に `PENDING -> PASS` または `N/A` へ遷移する。公開成功前は
対象行を `PENDING` のまま維持し、公開成功後にだけ `PASS`（+ starter Release）または理由付き
`N/A` へ更新する。

### 判定 CLI

判定は skill の散文ではなく決定的 CLI に置く（ADR 008 決定 3）。skill は判定結果を適用するだけ。

- `kaji starter tracking-plan`（release 時、`/kaji-release` Step 8）: 同じ starter の open tracking
  Issue が 0 件なら新規作成（`CREATE`）、1 件なら既存行を壊さず末尾に `open` 行を追加
  （`APPEND`）、追加済みなら無変更（`IDEMPOTENT`）、2 件以上見つかったら自動選択・自動統合せず
  停止する（`ABORT`。人間が `selected_issue_id` を明示指定してから再実行する）。
- `kaji starter task-plan`（sync 時、`/kaji-update-starter` 冒頭・`/kaji-release-starter` の完了
  bookkeeping）: 進行中 batch の継続（`SYNC`、本文不変）、未着手 `open` 全件を束ねた新 batch の
  開始（`SYNC`、`covered_targets` = 全 `open`）、全 task 完了の報告（`CLOSABLE`）、公開成功後の
  bookkeeping 適用（`COMPLETED`）を判定する。`completion`（`batch` + `completed_targets` +
  `published_tag`）は固定済み batch の target 集合と完全一致するときだけ受理し、部分集合・
  上位集合・batch 外 target・batch id 不一致は `ABORT` にする。

### 束ね規則

未着手の `open` Release が複数あるとき、次の batch は**全 `open` を 1 回の追随対象として束ねる**
（latest 公開済み snapshot から最新 target までの全差分を明示する）。束ねた集合は `batch` 列へ
永続化するため、candidate 固定・独立 review・後続 Release の追加を経ても縮退しない。公開後、
束ねた Release のうち実際に公開した最新版だけが `PASS`、それ以外は理由付き `N/A`（例:
「`kaji-v0.20.1` の snapshot に統合。個別 snapshot なし」）になる。

### close 条件

tracking Issue は `open` も `syncing` も残っていないとき（全行 `done`）に限り close する
（`task-plan` の `close_allowed`）。close 後に新しい kaji Release が来たら新規 tracking Issue を
作る。close 前に新しい Release が来た場合は、同じ Issue に `open` 行として追加する
（`tracking-plan` の `APPEND`）。

### 複数候補の fail-closed

同じ starter に未完了の open tracking Issue が 2 件以上見つかった場合、`tracking-plan` は
自動選択・自動統合せず `ABORT` する。人間がどちらを使うか `selected_issue_id` で明示指定して
から再実行する。

### starter の公式資材を対象 release と照合する

対象 release の kaji の wheel と sdist には公式資材が入っている（Issue #670）。starter の写しは、repository の checkout ではなく
公開されたパッケージと照合できる。一時 venv に対象の版を入れ、同梱ファイルとハッシュの一覧を出す。

```bash
uv venv /tmp/kaji-target && uv pip install --python /tmp/kaji-target/bin/python "kaji==X.Y.Z"
/tmp/kaji-target/bin/python -I -c "
from kaji_harness.distribution import load_bundle
for f in load_bundle().files(): print(f.sha256, f.path)"
```

starter の `.kaji/wf/official/`・`.claude/skills/`・`.claude/agents/` をその一覧と照合する（`sha256sum`）。kaji 文書は
`.kaji/docs/` に入る。starter が意図して持つ差分（starter 自身の品質ゲートなど）は starter 側のもので、同梱物の問題ではない。
kaji が配るものの正本は allowlist だけで、starter に 2 つ目の一覧を持たない。手順: [distribution.ja.md](../../dev/distribution.ja.md)。

## Starter-fix Issue

kaji 側に元の変更がない starter 固有の修正（例: starter repository だけにある CI 設定の修正）は、
`starter-fix` label を付けた kaji Issue（starter-fix Issue）で要求する。starter 側 Issue は使わない。
本文には対象 starter を示す行を 1 行置く（tracking Issue v1 schema とは別物で、schema marker は不要）:

```markdown
starter_repo: owner/repo
```

- 発見: `kaji-update-starter` と `kaji-review-starter-update` がそれぞれ独立に、`starter-fix` label を持つ
  open Issue のうち本文の `starter_repo:` 行が tracking Issue の `starter_repo` と完全一致する
  ものを調査集合へ加える。title の文字列検索はしない（`starter-sync` label を発見キーにしたのと
  同じ理由）。
- 対象になる時点: Issue 作成後の次回の `kaji-update-starter`。区分 (1) に分類し、Release 間差分と同じ
  candidate → 独立 review → 承認後 atomic push の経路で公開する。開始点に既に含まれていれば
  理由付きで区分 (3)（反映済み）とする。
- close の責任: 公開と事後確認（公開 snapshot 上で Issue の完了条件を確認）の後に人間が close する。
  `kaji-update-starter` / `kaji-review-starter-update` / `kaji-release-starter` は close しない。
- kaji Release を伴わない starter 単独の修正: 単独の `-rN` を手作業で公開せず、次の kaji Release
  （patch release を含む。必要なら version を上げる）の追随 batch に載せる。

### CLI 判定にしない理由

starter-fix Issue の発見・分類は `kaji starter` CLI ではなく skill 側で行う。§ 判定 CLI の
「判定は skill の散文ではなく決定的 CLI に置く」（ADR 008 決定 3）は、あるスキルの出力を別の
スキルが機械的に消費する producer / consumer 契約（verdict marker、tracking Issue v1 schema、
`task-plan` の状態判定）を対象とし、それらは引き続き CLI が正本である。starter-fix Issue の発見条件は
これに当たらない。

- reviewer は updater の分類表を読まず、GitHub の Issue 一覧という一次情報から独立に再構成する。
  両 skill が共有するのは一次情報を読む条件であり、相手の出力形式ではない。
- Release 間の CHANGELOG / commit / changed path という既存の調査集合も、同じく skill の
  reference の散文で定義されている。starter-fix Issue はその集合に要素を 1 種類加えるだけである。
- 片側だけのずれは reviewer の Completeness / Excess 照合で検出される。両側が同じようにずれる
  場合に備え、`tests/test_starter_skills.py` が両 skill の SKILL.md / reference と本 runbook に
  `starter-fix` と `starter_repo:` が含まれることを静的に検査する。

## Workflow

1. `/kaji-release` が PyPI publish 確認後、starter ごとに `kaji starter tracking-plan` を実行し、
   `CREATE`（新規 tracking Issue 作成）または `APPEND`（既存の open tracking Issue へ追随タスクを
   追加）を適用して kaji Release 状態表へリンクする。
2. `/kaji-update-starter <id>` が `kaji starter task-plan` の `active_target`（batch 内 target の
   最大値） / `covered_targets` を対象に、全変更を 3 区分し、remote main と同期した local main へ
   直接 commit する。feature branch / worktree / PR / merge は使わず、review 前には push しない。
3. 別 session の `/kaji-review-starter-update <id>` が target（= `active_target`） / base / candidate に
   固定した独立 review を行う。
4. `/kaji-release-starter <id>` が最新 PASS と SHA、quality gate、release-plan を確認し、ref push が
   ある場合は workflow 外の人間承認後に annotated tag と main を atomic push する。公開後は
   `kaji starter task-plan` の `completion` で状態表更新と（`close_allowed` が真のときだけ）
   tracking Issue close を行う。

初回 tag は `kaji-vX.Y.Z`。同じ kaji version の公開済み snapshot から candidate が変わる修正版だけ
`kaji-vX.Y.Z-rN`（最大 N + 1）を使う。force push / tag 上書きは禁止。Release 作成の再試行では同じ
tag を使う。N/A は独立 review PASS かつ remote main == 検証済み base/candidate を確認した後だけ
完了 bookkeeping（状態表更新、`close_allowed` が真なら Issue close）を行い、remote main が
前進していれば stale review evidence として ABORT する。starter Release は作らない。

未完了の open tracking Issue があっても新しい kaji Release 自体は止めず、`tracking-plan` の
`APPEND` で同じ Issue に追随タスクを積む（release 順に Issue を増やさない）。starter failure から
kaji tag / Release / PyPI を rollback しない。

### Workflow による起動

上記 3 skill は `.kaji/wf/custom/operations/starter-sync.yaml` で接続されている。
`update-starter` → `review-starter-update` の正常系遷移、RETRY による `update-starter` への
差し戻し（`max_iterations: 3` で `on_exhaust: ABORT`）、`release-starter` までの遷移を宣言する。

publish は workflow 外の人間承認を要求するため、通常は 2 回に分けて起動する。

```bash
# Phase 1: candidate 作成 → 独立 review（release-starter の手前で停止）
kaji run .kaji/wf/custom/operations/starter-sync.yaml <tracking_issue_id> --before release-starter

# --- workflow 外で人間が candidate SHA と tag を確認し、明示承認する ---

# Phase 2: 承認後の publish
kaji run .kaji/wf/custom/operations/starter-sync.yaml <tracking_issue_id> --from release-starter
```

`--before release-starter` は `release-starter` を dispatch する直前の exclusive barrier で停止する。
承認後は `--from release-starter` で同じ tracking Issue に対して再開し、`release-starter` から実行する。

> **警告**: `--before release-starter` を省略して起動した場合、`execution_policy: auto` の下で
> review PASS 直後に `release-starter` へ自動遷移する。publish 前の人間承認は `release-starter`
> skill 内の instruction（Publish 節）にのみ依存しており、workflow 自体に機械可読な承認 gate は
> ない。tracking Issue に対する起動は必ず 2 phase（`--before` → 人間承認 → `--from`）で行うこと。

## Release 固有の追随項目

Release 間の差分を調べるときに見落とさないよう、starter への追随で必ず確認する項目。

- **Issue #582（skill の英訳と出力言語）**:
  - Claude Code 専用のルート指示ファイル（`CLAUDE.md`）を各 starter から削除し（python starter は `kaji-v0.29.0` で対応済み。
    [Python Starter の配布物一覧](../../guides/python-starter.ja.md#6-同梱ドキュメント)を参照）、英語の `AGENTS.md` に指示を統合する。Claude Code が `AGENTS.md` を読む条件は
    [README の Prerequisites](../../../README.md#prerequisites) を参照。
  - `.kaji/config.toml` の `[output] language` の既定は英語（`en`）。`[output]` が無い starter では、agent の
    成果物と harness の報告が英語になることを前提に追随する。

## One-time bootstrap after Issue 341

Issue 341 の merge / close 後、別の kaji tracking Issue と有人手順で現在の starter main を
`kaji-v0.12.1` annotated tag + GitHub Release として固定する。remote identity、dependency pin、quality
gate、人間承認を確認して atomic push する。通常 skill に初回 fallback を追加せず、bootstrap 完了前の
`kaji-update-starter` は Release 不在として ABORT する。managed starter の GitHub Issues は無効化し、報告先を
kaji Issue tracker にする。

## Verification boundary and follow-up Issue

Issue 341 では skill / docs / CLI の静的・決定的テストだけを行い、実 starter を変更しない。
bootstrap 後に別の follow-up Issue を作り、`v0.12.1 -> v0.15.0` の実追随で 3 skill の forward test を
行う。実 repository の branch / push / tag / Release はその Issue の明示スコープなしに実行しない。

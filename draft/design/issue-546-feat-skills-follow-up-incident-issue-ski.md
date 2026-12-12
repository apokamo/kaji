# [設計] follow-up と incident の Issue を見回り、承認の後に証跡を残して閉じる skill（`/maintainer-sweep`）

Issue: #546

## 概要

保守者が 1 回起動し 1 回承認するだけで、open の follow-up Issue（ワークフロー完了後の確認）と `kaji:incident` の Issue を見回る skill `/maintainer-sweep` を追加する。収集・時期の判定・判定表の検証と出力・承認後の書き込みと再開は決定的なスクリプト `python -m kaji_harness.scripts.maintainer_sweep` が行い、skill（LLM）は時期の来た Issue の読み取りでの確認と判定だけを行う。

## 背景と目的

### 現状の問題

- `issue-close` は未完了の確認項目を follow-up Issue に移す（#327）が、回収する仕組みがない。テンプレートは「人が証跡を確かめ、全項目が `[x]` になった後に手で close する」と書くだけで、2026-12-13 時点で open の follow-up は 12 件（#511・#534・#561・#578・#601・#617・#620・#629・#644・#647・#658・#663）溜まっている。
- `kaji:incident` の Issue（open は #575・#613）は、未調査のまま放置されても気づく仕組みがない。
- 時期（`## 確認できる時期`）の書式は #538 で正本が定まったが（`docs/dev/workflow_completion_criteria.md` § Check timing formats）、それを読む見回りがまだない。

### ユースケース

- 保守者として、`/maintainer-sweep` を 1 回起動し、時期の来た follow-up の確認結果と放置されたインシデントの処遇案を 1 つの表で見て、まとめて承認したい。それによって、follow-up とインシデントを 1 件ずつ読む手間をなくしたい。
- 保守者として、時期の来ていない follow-up は読ませたくない（手間の削減）。確認の手段が確認項目の文言と違う場合（例: 対話の UI の代わりに CLI で確かめた）は、書き込みの前にそれと分かるようにしてほしい。
- 保守者として、AI が読むだけでは確かめられない項目（実際の Herdr・Codex・利用側の repo での実行）は「誰が何を動かせばよいか」として表で知り、自分が証跡のコメントを書いた後の見回りで、チェックと close まで進めてほしい（D4）。

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| skill の本文だけで実装する（LLM が `gh` を直接呼ぶ） | 漏れ・余分・時期の来ていない Issue への操作・チェックと close の不一致を機械で拒否できない。重要判断「判断は skill、決定的な処理は CLI かスクリプト」（2026-11-08）に反する |
| `kaji` の公開 CLI（`kaji sweep` など）にする | 保守者の決定 D5 で不採用。使い始めは表の形が変わりやすく、公開 CLI だと互換の告知が要る |
| 利用側（apokamo/kamo2）の `scripts/ops/maintainer_sweep/` をそのまま移植する | kamo2 固有の種類（確認 Issue・staging deploy のフォローアップ・人の作業）と時期の書式（`営業日:`・`deploy:`）を含む。kaji の正本は `営業日:`・`deploy:` を標準外とする（§ Check timing formats「Non-standard forms」）。滞留の検知（`stall.py`）は AI の仮定で作らない。必要な部分だけを kaji の provider・config・artifacts の型に合わせて作り直す |
| 承認後の書き込みを LLM が 1 操作ずつ `gh` で行い、`applied.jsonl` を手で追記する（kamo2 の方式） | 照合（`updated_at`・本文の SHA-256）と記録の追記を LLM が手で行うと、漏れても機械で気づけない。kaji では `apply` サブコマンドが照合・実行・記録・再開を決定的に行う（設計での具体化。下記「重要判断の出典」） |

## インターフェース

### 入力

**skill**: `/maintainer-sweep`（引数なし。渡された引数は無視し、その旨を報告する）。kaji workflow の外で保守者が明示的に起動する。

**スクリプト**: `python -m kaji_harness.scripts.maintainer_sweep <subcommand>`

| サブコマンド | 引数 | 役割 | GitHub への書き込み |
|---|---|---|---|
| `collect` | `[--workdir .] [--today YYYY-MM-DD]` | 新しい sweep を作り、open の Issue を全件集めて分類し、時期を判定して `collected.json` を書く。sweep-id と作業フォルダの絶対パスを stdout に出す | しない（GET のみ） |
| `table` | `--sweep <sweep-id> [--ops-output] [--workdir .]` | `judgements.json` を `collected.json` と照らして検証し、承認の対象（判定表・操作の一覧・コメントの本文の全文）を stdout に出す。末尾に計画の SHA-256（`plan-sha256`）を出す。`--ops-output` のときだけ `ops.json` を書く | しない |
| `apply` | `--sweep <sweep-id> --approved-plan-sha <sha> [--workdir .]` | 計画を作り直して承認した SHA と照合し、`ops.json` の操作を seq 順に実行する。照合・実行の記録・再開を行う | する（承認の後だけ） |

- `--today` はテスト用（省略時は実行するマシンのローカル日付）。
- `--workdir` は `KajiConfig.discover` の起点（`watch_labels` と同じ）。

**judgements.json**（LLM が書く。`<sweep-dir>/judgements.json`）: Issue 番号をキーとする辞書。

| kind | 必須 | 任意 |
|---|---|---|
| `followup` | `check`（確認の結果の要約）、`action`（`close` / `check-only` / `progress-comment` / `none`） | `alternative`（代わりの手段・範囲の判断）、`items`（チェックする確認項目の番号。1 始まり）、`timing_override`（`{"status": "due" \| "not_yet", "reason": "<根拠>"}`）、`human_tasks`（`[{"items": [2], "who": "保守者", "what": "<何を動かすか>"}]`）、`excluded` |
| `incident` | `check`、`proposal`（`incident-cycle` / `close-with-basis` / `merge`）、`action`（`close` / `none`） | `labels`（`{"add": [...], "remove": [...]}`）、`merge_into`（Issue 番号）、`excluded` |

**コメントの本文**: LLM が `<sweep-dir>/comments/<n>.md` に書く（`ops.json` の comment 操作が参照する）。

### 出力

**作業フォルダ**（git の管理外）: `<artifacts_dir>/_watch/maintainer-sweep/<sweep-id>/`。`<artifacts_dir>` は `resolve_artifacts_dir(config)`（main worktree 基準）。sweep-id は `s-YYMMDD-HHMMSS`（同じ秒の衝突は `-2` などを付ける。`run_watched` の draft-id と同じ型）。

| ファイル | 書くもの | 内容 |
|---|---|---|
| `collected.json` | `collect` | schema v1。`sweep_id`・`repo`・`collected_at`・`today`・`labels`（repo のラベル名の一覧）・`watch_declared`・`issues[]` |
| `judgements.json` | LLM | 上記 |
| `comments/<n>.md` | LLM | 証跡・根拠のコメントの本文（末尾に作成者（モデル ID）と操作を書く） |
| `ops.json` | `table --ops-output` | `plan_sha256` と、seq の付いた操作の一覧（各 comment 操作はコメントの本文の SHA-256 を持つ） |
| `applied.jsonl` | `apply` | 1 操作ごとに `intent`（実行の直前）と `result`（直後）を 1 行ずつ追記 |

`collected.json` の `issues[]` の 1 要素:

- 共通: `number`・`title`・`kind`（`followup` / `incident`）・`created_at`・`updated_at`・`body_sha256`・`labels`
- `followup`: `parent`（marker の親 Issue）、`timing`（`status`: `due` / `not_yet` / `unknown` / `unspecified`、`lines[]`: 各行の書式・判定・詳細）、`checklist`（`items[]`: 番号・`checked`・文言、または `error`: 見出しの重複・節がないなど）
- `incident`: `age_days`（起票からの日数）、`occurrences`（再発の marker の数）、`last_occurrence_at`、`has_report`（`incident-report` の verdict marker のあるコメントの有無）

**判定表**（`table` の stdout）: 列は「種類」「Issue / タイトル」「時期」「確認の結果」「代わりの手段・範囲の判断」「処遇の案」「承認後の操作」。`alternative` のある行には ⚠ を付ける。表の後に「人の作業（誰が何を動かすか）」「`/incident-cycle` を回す案（保守者が起動するコマンド）」「時期がまだの Issue」の枠を出す。続けて「承認後に書き込む内容」の節に、seq の付いた操作の一覧（対象の repo・Issue・操作・引数。ラベルは「現在 → 承認後」の組、close の reason、チェックする項目の文言）と、各コメントの本文の全文（`apply` が付ける hidden marker の行を含む）を出し、最後に `plan-sha256: <hex>` を 1 行出す。

**計画（承認の対象）**: 判定表・操作の一覧・コメントの本文の全文をまとめたものを「計画」と呼ぶ。`plan-sha256` は、計画の正規形（`repo`・`sweep_id`・seq 順の操作の正規の JSON（キーを並べ替えた UTF-8）・各コメントの本文の UTF-8 の SHA-256・判定表の本文）の SHA-256 である。保守者は計画の全体を見て承認し、`apply` はこの SHA で承認と実行内容を結び付ける（D3。下記「apply」）。

**操作の順序**（`ops.json`。`table` が書き出し、`apply` はこの順にだけ実行する）:

| 行 | 操作の順序 |
|---|---|
| follow-up・`close` | 証跡のコメント → 確認項目のチェック → close（completed）→ `state:done`（`[watch]` 宣言の repo だけ。`watch_labels` の `mark-done` と同じ処理） |
| follow-up・`check-only` | 証跡のコメント → 確認項目のチェック |
| follow-up・`progress-comment` | 途中経過のコメント |
| incident・`close-with-basis` + `close` | 根拠のコメント → ラベルの付け替え（1 回の edit で add と remove。付け替えがなければ省く。下記「incident のラベルの遷移」）→ close（completed） |
| incident・`merge` + `close` | 統合先と根拠のコメント → close（not planned） |
| `none`・`excluded`・incident・`incident-cycle` | 操作なし（`incident-cycle` は起動のコマンド `/incident-cycle <n>` を表に出すだけ） |

**exit code**（`kaji_harness.commands.exit_codes` と同じ値を scripts 側で定義する。`watch_labels` の前例）:

| code | 意味 |
|---|---|
| 0 | 完了 |
| 2 | 入力・前提の違反（provider が github でない、config がない、judgements の検証違反、承認した計画の SHA の不一致、コメントのファイルがない、sweep がない） |
| 3 | GitHub の失敗（一覧の取得の失敗＝全件を確認できない、書き込みの失敗） |
| 4 | 外部の変更の検知（`updated_at` か本文の SHA-256 の食い違い）。上書きせずに止まる |

### 使用例

```bash
MS="python -m kaji_harness.scripts.maintainer_sweep"
$MS collect                       # → sweep: s-261213-093000 / dir: <artifacts>/_watch/maintainer-sweep/s-261213-093000
# LLM: 時期の来た Issue だけ `kaji issue view <n> --comments` で読み、judgements.json と comments/<n>.md を書く
$MS table --sweep s-261213-093000                      # 判定表・操作の一覧・コメントの全文と plan-sha256 を保守者に示す
# 保守者の明示の承認（最後に示した表に対して）
$MS table --sweep s-261213-093000 --ops-output         # 同じ表と SHA を再出力し ops.json を書く
$MS apply --sweep s-261213-093000 --approved-plan-sha <示した plan-sha256>
# 途中で止まったら、原因を除いた後に同じ apply を再実行する（記録のない操作だけを行う）
```

### エラー

| 状況 | 振る舞い |
|---|---|
| provider が `github` でない | `collect` が exit 2。何も書かない |
| 一覧のいずれかのページの取得に失敗 | `collect` が exit 3。`collected.json` を書かない（部分的な一覧で判定しない） |
| `close:` の参照先・`release:` の Release の取得が 404 以外で失敗 | `collect` が exit 3（時期を誤判定しない） |
| judgements の違反（漏れ・余分、時期の来ていない Issue への操作、`unknown` / `unspecified` で `timing_override` がない、`items` と `close` / `check-only` の不一致、`human_tasks` の項目を `items` に含める、incident のラベルの組の不足・過剰、`merge_into` の不正など） | `table` が違反をすべて stderr に列挙して exit 2。`ops.json` を書かない |
| `--approved-plan-sha` が、現在の `collected.json`・`judgements.json`・`comments/<n>.md` から作り直した計画の SHA と違う、`ops.json` の `plan_sha256` と違う、または `ops.json` の操作が作り直した操作と一致しない | `apply` が exit 2。何も書かない（承認後に判定・操作・コメントの本文が変わった。`table` で計画を示し直し、再承認を得る） |
| comment 操作が参照する `comments/<n>.md` がない・空、または投稿の直前に読んだ本文の SHA-256 が計画の値と違う | 前者は最初の書き込みの前に、後者はその投稿の前に `apply` が exit 2 |
| 最初の書き込みの直前の `updated_at` が `collected.json` と違う（再開で、最初の操作が未実行と判定された場合を含む） | その Issue の操作を行わず exit 4 |
| 再開で、intent だけの操作が済んだか未実行かを判別できない（照合の GET の失敗など） | 書き込まず exit 3 |
| 再開で、最初の操作（自分のコメント）が済んでいたが、その後に他者が Issue を変えていた | conflict を記録し、残りの操作を行わず exit 4。初回の実行で最初の投稿の直後に検知した場合も同じ。同じ sweep の再実行も exit 4（新しい sweep で計画を見直す） |
| チェックの直前の本文の SHA-256 が `collected.json` と違う | 本文を書き換えず exit 4 |
| 書き込みの失敗 | その操作で止まり exit 3。済んだ操作と残りの操作を stderr に出す |

## 制約と前提

- **provider**: `github` だけ（AI の仮定）。収集・書き込みが GitHub の REST API と `gh` を使う。
- **承認の前は書かない**: `collect` / `table` は GitHub に書かない。書き込むのは作業フォルダ（git の管理外）だけ。tracked file と git の状態は変えない（commit しない）。
- **全件の取得**: open の Issue の一覧は `gh api --paginate --slurp`（`GitHubProvider._gh_json_slurp` と同じ方式）で取り、PR（`pull_request` キー）を除く。いずれかのページが失敗したら止まる。`gh issue list --limit` は上限に依存するため使わない（#303 決定 F と同じ）。
- **follow-up の識別**: 本文に、行全体が `<!-- kaji-follow-up-parent: #<digits> -->` の行がある open の Issue（行末の CR だけを除いて比べる。表・インラインコード・説明文中の同じ文字列は数えない。§ Transfer の marker の規則）。
- **incident の識別**: `[incident].kind_label`（既定 `kaji:incident`）の付いた open の Issue。日数で絞らない（AI の仮定）。
- **見出し**: follow-up の節は英語と日本語の両方を読む（`## When it can be checked` ≡ `## 確認できる時期`、`## Unchecked items` ≡ `## 未完了の確認項目`。`_shared/output-language.md` の見出しの対応表）。テンプレートは英語だが、実際の follow-up（#647・#534）は日本語の見出しを持つ。同じ節の見出しが 2 つ以上あれば重複として扱う（判定は `unknown`、確認項目は `error`）。英語・日本語以外の見出しは機械で読まず、`unspecified` として LLM に回す。
- **時期の書式**: 正本は `docs/dev/workflow_completion_criteria.md` § Check timing formats（`- 即時` / `- 日付: YYYY-MM-DD 以降` / `- close: #<n> の close の後` / `- release: vX.Y.Z の後` / `- その他: <自由記述>`）。行末の全角括弧 `（…）` は注記として判定に使わない。複数行は AND。
- **`state:done`**: `[watch]` 宣言の repo だけ。既存の `watch_labels.apply_action(provider, "mark-done", n)` を再利用する（契約の 6 ラベルの前提の検証も同じ `check_watch_preconditions(require_herdr=False)`）。
- **incident のラベル名**: `kind_label` / `initial_status_label` / `transient_label` は `[incident]` の設定値。人が付けるラベル（`cause:internal` など）は config のキーがないため、`kind_label` を接頭辞とする推奨名（`<kind_label>:cause:internal` など）とし、`collected.json` の `labels`（repo に実在するラベル）にあることも検証する（AI の仮定）。
- **依存**: `KajiConfig`・`resolve_artifacts_dir`・`IssueProvider`（書き込み）・`watch_labels`・`watch.preflight`。新しいライブラリは使わない。
- **規模**: open の Issue は数百件以内を想定（ページあたり 100 件）。性能の制約は置かない。

## 変更範囲

| 種別 | パス |
|---|---|
| 新規（スクリプト） | `kaji_harness/scripts/maintainer_sweep/`（`__init__.py`・`__main__.py`・`cli.py`・`models.py`・`github.py`・`timing.py`・`checklist.py`・`table.py`・`apply.py`） |
| 新規（skill） | `.claude/skills/maintainer-sweep/SKILL.md`（英語正。必要なら `references/incident.md`） |
| 新規（テスト） | `tests/test_maintainer_sweep_*.py`（S / M / Large-local）、skill の契約テスト |
| 変更（docs） | `docs/dev/incident-labels.md`（+ `.ja.md`）、`docs/dev/workflow_completion_criteria.md`（+ `.ja.md`）、`.claude/skills/issue-close/templates/follow-up-issue.md`、`docs/dev/workflow_guide.md`（+ `.ja.md`）、`AGENTS.md` の skill の表 |

## 方針（Minimal How）

### モジュールの責務

| モジュール | 責務 |
|---|---|
| `models.py` | `SweepIssue`・`Timing`・`Checklist`・`Judgement`・`Op` などの dataclass と、JSON との相互変換。Pydantic で judgements を検証する（外部入力の検証は Pydantic。AGENTS.md） |
| `github.py` | `SweepGitHub`: GET だけの薄い層（`gh` の runner を注入可能）。open の Issue の全件、1 件の Issue（state・`updated_at`・body）、Release の公開状態（`GET /repos/{repo}/releases/tags/{tag}`。404 は未公開）、コメントの全件、repo のラベル |
| `timing.py` | `## 確認できる時期` の節の抽出と各行の判定（純粋関数。参照先の状態は引数で受ける） |
| `checklist.py` | 確認項目の節のチェックボックスの抽出、`items` の行だけ `- [ ]` → `- [x]` にした本文の生成と、差分がその行だけであることの検証（純粋関数） |
| `table.py` | judgements の検証（違反の列挙）、判定表と計画の描画、計画の SHA-256、操作の一覧の生成、ラベルの遷移の検証（純粋関数） |
| `apply.py` | 操作の実行・照合・記録・再開（書き込みは `IssueProvider` 経由） |
| `cli.py` | argparse・config の読み込み・provider の検査・作業フォルダの解決・exit code |

### collect

1. config を読み、provider が `github` であることを確かめる（違えば exit 2）。sweep-id を発行し作業フォルダを作る。
2. open の Issue を全件取得する（失敗は exit 3）。repo のラベルの一覧も取得する。
3. 各 Issue を分類する: follow-up の marker の行があれば `followup`、`kind_label` があれば `incident`、どちらでもなければ対象外（`collected.json` に入れない）。
4. follow-up: 時期の節を読み、各行を判定する。

   ```text
   即時 → due / 日付 → today >= date ? due : not_yet
   close: #n → n が closed ? due : not_yet（n の取得は 404 なら unknown、他の失敗は exit 3）
   release: vX.Y.Z → 公開済み（draft でない） ? due : not_yet（404 は not_yet）
   その他 / 読めない行 → unknown
   節全体: いずれかが not_yet → not_yet / すべて due → due / それ以外 → unknown
   節がない・行がない → unspecified、見出しの重複 → unknown（詳細に理由）
   ```

   確認項目の節のチェックボックスを上から 1 始まりで番号を付けて記録する。
5. incident: 起票からの日数、コメントの全件を読み、`kaji-incident-occurrence` の marker の数と最新の日時、`incident-report` の verdict marker（`step=report`）の有無を記録する。
6. `updated_at` と本文の SHA-256（`body or ""` の UTF-8）を記録して `collected.json` を書く。

### table

1. `collected.json` と `judgements.json` を読み、検証する（違反をすべて集めてから exit 2）。
   - キーの集合が一致する（漏れ・余分の拒否）。
   - 実効の時期（`timing_override` があればその値）が `not_yet` なら `action` は `none` だけ。`timing_override` は `unknown` / `unspecified` のときだけ書け、`reason` は空でない。`unknown` / `unspecified` で `timing_override` がなければ違反。
   - follow-up の `close`: `items` が未チェックの全項目と一致する（チェックの後に全項目が `[x]` になる）。`check-only`: `items` が空でなく、未チェックの項目の部分集合。`progress-comment` / `none`: `items` を書けない。`checklist.error` のある Issue は `close` / `check-only` にできない。`human_tasks` の項目は `items` に入れられない。
   - incident: `incident-cycle` は `action: none` だけ。`merge` + `close` は `merge_into` が自分以外の Issue 番号で、`labels` を書けない。`close-with-basis` + `close` は、下の「incident のラベルの遷移」を満たす。
   - `excluded: true` の行は操作を作らない（表に「外した（提案: …）」と出す）。
2. 計画（判定表・操作の一覧・コメントの本文の全文）を描画して stdout に出し、`plan-sha256:` の行を出す。操作があるのに `comments/<n>.md` がない・空なら違反として exit 2（承認の対象にコメントの本文が欠けないように）。
3. `--ops-output` のときだけ、上の順序で seq を付けた操作の一覧と `plan_sha256` を `ops.json` に書く。comment 操作にはコメントの本文の SHA-256 を持たせる。`check-items` の操作には `body_sha256`（collect 時）と `items` を、最初の操作には `updated_at` を持たせる。

#### incident のラベルの遷移

ラベルは「現在のラベル（`collected.json` の `labels`）に `labels.remove` を除き `labels.add` を加えた、承認後のラベルの集合」で検証する（`add` の組だけでは検証しない）。軸の定義（`K` は `kind_label`）:

| 軸 | ラベル |
|---|---|
| status | `initial_status_label`（既定 `K:investigating`）、`K:mitigated`、`K:resolved` |
| cause | `K:cause:internal`、`K:cause:upstream`、`K:cause:environment`、`transient_label`（既定 `K:cause:transient`） |
| 保持 | `kind_label` と、上の 2 軸に入らないすべてのラベル（`type:*`・`state:*` など） |

- 承認後の集合の status 軸は `K:mitigated` か `K:resolved` のちょうど 1 つ（`initial_status_label` は残せない）。cause 軸は `internal` / `upstream` / `environment` のちょうど 1 つ（`transient_label` は第1層の自己回復専用なので、付いていれば外す必要があり、新たに付けられない）。
- `add` は 2 軸のラベルだけで、現在付いていないもの。`remove` は 2 軸のラベルだけで、現在付いているもの。同じラベルを両方に書けない。承認後の 2 軸の組が上の条件を満たすように、対象の軸の旧ラベルを必ず `remove` に書く（例: 現在 `K:mitigated` + `K:cause:upstream` → 永久解消は `add: [K:resolved]`、`remove: [K:mitigated]`。原因の見直しは `add: [K:cause:internal]`、`remove: [K:cause:upstream]`）。
- `kind_label` と保持の軸のラベルは `add` にも `remove` にも書けない（そのまま残る）。
- `add` のラベルは repo に実在すること（`collected.json` の repo のラベル）。
- 承認後の集合が現在と同じなら（付け替えがない）、`labels` 操作を作らない（コメント → close だけ）。
- 判定表と計画には「現在の 2 軸 → 承認後の 2 軸」を出す。

### apply

```text
collected・judgements・comments/<n>.md から計画を作り直す
計画の SHA != --approved-plan-sha、!= ops.json の plan_sha256、または ops.json の操作 != 作り直した操作 → exit 2（何も書かない）
すべての comment 操作の comments/<n>.md が存在し空でないことを確かめる（なければ exit 2）
applied.jsonl を読み、result のある seq を「済み」とする

for issue in ops の Issue（seq 順）:
    # 1. その Issue の最初の操作（必ず comment）の状態を決める
    if 最初の操作に result がある:                 first = 済み
    elif 最初の操作に intent だけがある:          first = 照合（下表）→ 済み / 未実行 / 判別不能
    else:                                       first = 未実行
    判別不能 → exit 3（書かない）
    # 2. 競合の照合は 2 段。pre（最初の投稿の前）と post（最初の投稿の後）。残りの操作に進めるのは post=pass のときだけ
    if その Issue に conflict の記録がある:
        exit 4（競合で止まった Issue は、同じ sweep では二度と書かない。新しい sweep で計画を見直す）
    if first == 未実行:                            # 最初の投稿の直前。過去の pre=pass は使わず毎回照合する
        GET の updated_at != collected の updated_at → conflict を記録して exit 4（その Issue に触らない）
        pre=pass を記録する（最初の comment の投稿だけを許す。post の代わりにはならない）
        comments/<n>.md を読み、SHA-256 が計画の値と違えば exit 2
        intent を追記 → 最初の comment を投稿 → result（コメントの URL と created_at）を追記
    elif 照合で済みと分かった（result がまだない）:
        result に照合の証拠（コメントの URL と created_at）を記録する
    if post=pass の記録がない:                    # 初回の投稿の直後も、再開も、必ずここを通る
        GET の updated_at > 自分のコメントの created_at → conflict を記録して exit 4（自分のコメントの後に他者が変えた）
        post=pass を記録する
    照合の GET が失敗 → pre / post を記録せず exit 3（次の再開で照合をやり直す）
    # 3. 残りの操作（post=pass の Issue だけ。最初の comment は済んでいる）
    for op in その Issue の 2 番目以降の操作（seq 順、済みは飛ばす）:
        if intent だけ: 照合 → 済みなら result を記録して次へ／判別不能なら exit 3／未実行なら下へ
        # 書き込みの直前の再照合（初回も再開も毎回。post の記録は恒久の許可ではない）
        期待の状態 = collected の状態に、この Issue の result のある操作（自分の書き込み）を当てたもの
            （本文の SHA-256 = 済んだ check-items の new_body_sha256、なければ collected の値／
             2 軸 = 済んだ labels の labels_after、なければ collected の組／closed = close が済んだか）
        GET の本文・2 軸・state が期待と違う、または自分のコメントの後に他者のコメントがある
            → conflict を記録して exit 4（承認した計画の前提が崩れた。新しい sweep で見直す）
        if op == check-items: 新しい本文を作り、差分が items の行だけであることを確かめる
        intent を追記 → 実行 → result を追記（失敗なら残りを出して exit 3）
```

- 「済み」の判定に使うのは、`applied.jsonl` の result か、外部の状態との照合で得た自分の副作用の証拠だけで、intent の有無は使わない。intent だけの最初の操作が照合で未実行と分かったときは、初回と同じく `updated_at` を照合してから書き込む。
- 照合の GET が失敗したとき、照合の結果が「判別不能」になる。判別不能では書き込まない（二重の投稿も、他者の変更の上書きもしない）。
- **result と guard を分ける**: result は「自分の副作用が届いた」証拠で、二重の投稿を防ぐためだけに使う。残りの操作に進めるかは、その Issue の guard の記録（`applied.jsonl` の `{"issue": n, "guard": "pre" | "post" | "conflict", "at": ..., "observed_updated_at": ...}`）の `post` だけで決める。
- **pre と post を分ける**: `pre` は「最初の投稿の直前に、collect の後の他者の変更がなかった」ことだけを表し、最初の comment の投稿だけを許す。`post` は「自分の最初のコメントの後に他者の変更がなかった」ことを表し、2 番目以降の操作を許す。pre は post の代わりにならないので、投稿の直後・result の保存の前に止まった場合も、result の保存の後・post の前に止まった場合も、再開は必ず post の照合を行う。初回の実行でも、最初の投稿の直後に同じ post の照合を通る（初回と再開で経路を分けない）。
- **post は恒久の許可ではない**: post=pass の後に止まり、停止中に他者が本文（新しい確認項目）・ラベル・state を変えたり、コメントを足したりしても、記録の post だけで残りの操作（特に close）を行うと、確かめていない状態の Issue を閉じる。そこで 2 番目以降の各操作の直前に、上の「書き込みの直前の再照合」を毎回行う。`updated_at` は自分の書き込みでも進むため使わず、collected の状態と済んだ操作から期待の状態を決める（`applied.jsonl` の形は変えない）。照合しないのはタイトルなど期待の状態に含まない項目だけで、それらは close の判断の前提ではない（PR #665 の codex review の指摘への対応）。
- **pre は再利用しない**: 最初の comment が未実行と判定された再開では、過去の pre を使わず `updated_at` を照合し直す（止まっている間の他者の変更を検知する）。
- **conflict は解けない**: pre でも post でも、競合で止まった Issue は同じ sweep の `apply` を何度再実行しても exit 4 で止まる（その Issue より後の seq にも進まない）。保守者は新しい sweep（`collect` から）で、自分のコメントを含む現在の状態を見て計画を作り直し、承認し直す。

| 操作 | 済んだかの照合（intent だけのとき） | 判別不能 |
|---|---|---|
| comment | コメントの全件に、この sweep-id と seq の hidden marker `<!-- kaji-maintainer-sweep: sweep=<id> seq=<n> -->` を含むものがある（`apply` が本文の末尾にこの行を付けて投稿する） | コメントの全件を取得できない |
| check-items | 本文の SHA-256 が、生成した新しい本文の SHA-256 と一致する（collect 時の SHA なら未実行、どちらでもなければ exit 4） | 本文を取得できない |
| labels | 2 軸が承認後の組と一致する（collected の組なら未実行、どちらでもなければ exit 4） | Issue を取得できない |
| close | Issue が closed（open なら未実行） | Issue を取得できない |
| mark-done | `state:done` が付き、ほかの `state:*` がない | Issue を取得できない |

再開は collect からやり直さず、同じ sweep の `ops.json` と `applied.jsonl` だけを使う（close した Issue は open の一覧に出ないため、やり直すと close の後の操作を取りこぼす）。

### skill（`.claude/skills/maintainer-sweep/SKILL.md`）

- **絶対規則**: (1) 承認の前は GitHub と tracked file に書き込まない（書いてよいのは作業フォルダだけ） (2) 読み取りの確認の範囲: 秘密の値を表示しない（存在は終了コードだけで見る）、外部への書き込み・課金を伴う操作をしない、`sudo` をしない (3) インシデントは調査しない・`/incident-cycle` を起動しない (4) 時期の来ていない Issue は読まない (5) 判定表と操作の一覧を手で組まない。書き込みは `apply` だけで行い、手で操作を足さない (6) 承認を求めない書き込みの起動の仕方を作らない・使わない（D3） (7) 証跡のコメントに verdict marker を付けない。末尾に作成者（モデル ID）と行った操作を書く。
- **手順**: 前提確認（provider） → `collect` → 時期の判定（`unknown` / `unspecified` だけ本文とコメントを読み、`timing_override` に根拠を書く） → 時期の来た Issue の読み取りでの確認（`kaji issue view <n> --comments`、リポジトリのファイル、読み取りのコマンド） → judgements とコメントの本文を書く → `table` → 保守者に計画（判定表・操作の一覧・コメントの本文の全文）を示す → 修正・行の除外の指示なら judgements やコメントを直して `table` をやり直す → 明示の承認（最後に示した計画と `plan-sha256` に対して。承認の後に judgements やコメントを変えたら、示し直して再承認を得る） → `table --ops-output` → `apply` → 報告。
- **読むだけでは確かめられない項目**（D4）: 保守者に問わず、`human_tasks` に「誰が何を動かせばよいか」を書く。保守者が follow-up に書いた証跡のコメントを、次の見回りで読み、承認の後にチェックと close を行う。
- **代わりの手段**: 確認項目の文言と違う手段・範囲で確かめた点は必ず `alternative` に書く（表で ⚠ が付く）。
- **インシデントの処遇の案**: `incident-cycle`（原因が分からない・再発が続く）/ `close-with-basis`（修正の後に再発がない、上流の一時的な障害だった など）/ `merge`（同じ原因の別のインシデントがある）。ラベルの組は `docs/dev/incident-labels.md` の処遇表に従う。
- **報告**: 操作した Issue とコメントの URL、止まった場所と残りの操作、時期がまだの Issue の数、`/incident-cycle <n>` を回す案、人の作業。

## 重要判断の出典

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 置き場所と分担 | 判断は skill、決定的な処理は skill から呼ぶスクリプト | 保守者の決定（2026-11-08、EPIC #535 起票時の対話）。Issue 本文「重要判断」 | 収集・時期・検証・表・操作の一覧に加え、承認後の実行・照合・記録・再開も `apply` に入れた（下の行） |
| インシデントを対象に含めるか | 含め、follow-up と 1 つの判定表に出す | 保守者の決定 D1（Issue 本文「決定事項」、[show-and-grill provenance](https://github.com/apokamo/kaji/issues/546#issuecomment-7655544936) Q1） | `kind: incident` の行。同じ表の列に処遇の案を出す |
| インシデントの行を承認したときの書き込み | 見回りが書き込む。close-with-basis は根拠のコメント → ラベル → close、merge は統合先のコメント → close（not planned）、`/incident-cycle` は書かずコマンドを示す。`incident-labels.md` の「人が付ける」を直す | 保守者の決定 D2（同 Q2） | 操作の順序の表、ラベルの組の検証、`incident-labels.md` の「Scope of automatic labeling」と処遇表の注記の改定 |
| 承認なしで書き込む起動 | 作らない。常に承認を求める | 保守者の決定 D3（同 Q3） | `apply` に `--approved-plan-sha` を必須とする。承認を省くフラグを作らない |
| 読むだけでは確かめられない確認項目 | 見回りで問わない。人の作業として表に出し、保守者の証跡のコメントを次の回で読む | 保守者の決定 D4（同 Q4） | judgements の `human_tasks` と表の「人の作業」の枠。`human_tasks` の項目はチェックできない |
| 決定的な処理の入口 | `python -m kaji_harness.scripts.maintainer_sweep`。公開 CLI にしない | 保守者の決定 D5（同 Q5） | サブコマンド `collect` / `table` / `apply` |
| 承認後の書き込みをスクリプトで行う | `apply` が照合・実行・記録・再開を行う | AI の仮定（two-way door）。根拠: 完了条件「決まった順序」「照合し、食い違えば止まる」「記録のない操作だけを再開」を機械で守るため。`run_watched execute` の receipt（intent / result）の前例。確認先: design review | `applied.jsonl` に intent と result。intent だけの操作は外部の状態と照合する |
| 承認と書き込む内容の結び付け | 判定表・操作の一覧（repo・Issue・操作・引数）・コメントの本文の全文を「計画」として示し、その SHA-256 を `apply` に渡す | AI の仮定（two-way door）。根拠: D3「常に承認を求める」と完了後の確認「承認したものだけが書き込まれる」。表だけの SHA では承認後のコメントの本文・操作の改変を拒めない（design review の Finding 1）。確認先: verify-design | `apply` が計画を作り直して SHA と操作を照合し、投稿の直前にコメントの本文の SHA を照合する。食い違えば書かずに exit 2、`table` で示し直して再承認 |
| 再開時の最初の書き込みの照合 | 「済み」は result か外部照合の証拠だけで決め、未実行の最初の操作は再開でも `updated_at` を照合する | Issue の完了条件「最初の書き込みの直前に `updated_at` を照合し、食い違えば止まる」の具体化（design review の Finding 2） | 未実行・済み・判別不能の 3 状態。済みと分かった場合は自分のコメントの後の他者の変更を `updated_at` で検知する |
| incident のラベルの付け替え | 承認後のラベルの集合で 2 軸の組を検証し、対象の軸の旧ラベルを外し、kind key と無関係のラベルを残す | D2「ラベルの付け替え」と正本 `incident-labels.md` の status / classification の 2 軸（`mitigated` → `resolved`）の具体化（design review の Finding 3）。open の #575・#613 は既に `mitigated` + `cause:upstream` を持つ | 「incident のラベルの遷移」の節 |
| コメントの冪等性 | コメントの末尾に hidden marker `<!-- kaji-maintainer-sweep: sweep=<id> seq=<n> -->` を付ける | AI の仮定。根拠: 投稿の直後に落ちたときの二重投稿を防ぐ。verdict marker ではない（`kaji-verdict:` を使わない）ので、Issue 本文の仮定「verdict marker を付けない」に反しない。確認先: design review | 再開時の照合に使う |
| 滞留の検知 | 作らない | AI の仮定（Issue 本文）。根拠: kaji では見回りの実績がない。確認先: design review | `stall_candidate` / `disposal` を持たない |
| インシデントの範囲 | open の全件。日数で絞らない。日数・再発の回数・調査の報告の有無を出す | AI の仮定（Issue 本文）。根拠: open は 2 件と少ない。確認先: design review | `incident` の collected の項目 |
| 時期の節がない旧来の follow-up | LLM が本文から判定し根拠を記録する（`その他:` と同じ扱い） | AI の仮定（Issue 本文）。確認先: design review | `unspecified` は `timing_override` を必須にする |
| follow-up の close 方針の文言 | 「保守者が証跡を確かめて close する（見回りの承認の後の close を含む）」に直す | AI の仮定（Issue 本文）。確認先: design review・docs の整合 | テンプレートと `workflow_completion_criteria.md` § Transfer の末尾の段落 |
| 作業フォルダ | `<artifacts_dir>/_watch/maintainer-sweep/<sweep-id>/` | AI の仮定（Issue 本文）。根拠: `run_watched` の draft と同じ型。`tmp/kaji/<issue>/` は issue-close で消える | sweep-id は `s-YYMMDD-HHMMSS` |
| provider | `github` だけ | AI の仮定（Issue 本文）。確認先: 設計 | `collect` が exit 2 |
| skill の名前と配布 | `/maintainer-sweep`。スターターへの配布は範囲外 | AI の仮定（Issue 本文）。確認先: design review | スターターの同期の対象に加えない |
| 証跡のコメント | verdict marker を付けない。末尾に作成者と操作 | AI の仮定（Issue 本文） | skill の絶対規則 |
| 「今日」の基準 | 実行するマシンのローカル日付 | AI の仮定。根拠: 正本は時刻帯を定めない。保守者は同じマシンで起動する。確認先: design review | `--today` でテストから固定できる |
| 人が付けるインシデントのラベル名 | `kind_label` を接頭辞とする推奨名（`<kind_label>:cause:internal` など）で、repo に実在するもの | AI の仮定。根拠: `incident-labels.md` は人が付けるラベルに config のキーを持たず、推奨名は既定名・旧名とも `kind_label` を接頭辞とする。確認先: design review | `table` の検証 |
| 読み取りの層 | sweep 専用の GET の層（`gh` の runner を注入）。書き込みは既存の `IssueProvider` | AI の仮定。根拠: 共有の `Issue` モデルに `updated_at` がなく、モデルを変えると影響が広い。書き込みは既存の検証済みの経路を使う。確認先: design review | `github.py` の `SweepGitHub` |

本設計で、未決の one-way door は見つからなかった。公開の CLI・API の契約は D5 で公開しないと決まっており、新しい永続の schema は git の管理外の作業フォルダだけ（schema v1、使い捨て）である。

## テスト戦略

### 変更の種別

- ランタイムのコードの変更（新しいスクリプトのパッケージ）と、skill・docs の変更。

### Small テスト

- **時期の判定**: 5 つの書式それぞれの due / not_yet、行末の全角括弧の注記を無視すること、AND（1 行でも not_yet なら not_yet、`その他:` を含みほかが due なら unknown）、読めない行は unknown、節がない・行がないは unspecified、英語と日本語の見出しの両方、見出しの重複は unknown、`close:` の参照先が 404 なら unknown。
- **marker の識別**: 行全体が marker の行だけを follow-up とし、表・インラインコード・説明文中の同じ文字列、CR を含む行、数字でない ID を数えないこと。CRLF の本文を受けること。
- **確認項目**: チェックボックスの番号付け、`items` の行だけを `[x]` にすること、差分がその行だけであることの検証、既にチェック済みの項目を指したときの拒否、節の重複は error。
- **judgements の検証**: 漏れ・余分、時期の来ていない Issue への操作、`timing_override` の有無と書ける条件、`close` と `items` の不一致（全未チェック項目でない）、`check-only` の空・範囲外、`human_tasks` と `items` の重なり、incident のラベルの遷移（承認後の集合で status と cause がちょうど 1 つずつ、現在 `mitigated` + `cause:upstream` からの `resolved` への付け替え、既存の cause の変更、旧ラベルを外さず 2 つ残る組の拒否、`initial_status_label` や `transient_label` が残る組の拒否、付いていないラベルの remove・付いているラベルの add の拒否、`kind_label`・`type:*` などを add / remove に書くことの拒否と保持、repo にないラベル、付け替えがないときに labels 操作を作らないこと）、`incident-cycle` の操作の拒否、`merge_into` の自己参照、`excluded` の行が操作を作らないこと。違反をすべて列挙すること。
- **操作の一覧**: 種類ごとの順序、seq の連番、`[watch]` 未宣言のとき `mark-done` を作らないこと、`check-items` が `body_sha256` を持つこと。
- **計画**: 列と ⚠、人の作業・`/incident-cycle` の枠、操作の一覧とコメントの本文の全文が出ること、同じ入力から同じ `plan-sha256` が出ること（決定性）、judgements・コメントの本文・操作の引数（ラベル・items・close の reason）のどれを 1 文字変えても SHA が変わること、コメントのファイルがないと違反になること。

### Medium テスト

- **collect**（注入した fake の runner と `tmp_path` の config）: 2 ページ以上の一覧を全件取り PR を除くこと、途中のページの失敗で exit 3 になり `collected.json` を書かないこと、provider が github でないと exit 2、作業フォルダが `<artifacts_dir>/_watch/maintainer-sweep/<sweep-id>/` にできること、sweep-id の衝突回避。
- **apply**（fake の `IssueProvider` と fake の GET 層）: 種類ごとの書き込みの順序、最初の書き込みの直前の `updated_at` の不一致で何も書かず exit 4、チェックの直前の本文の SHA の不一致で本文を書かず exit 4、承認の後にコメントの本文を変えると何も書かず exit 2、承認の後に judgements（操作・ラベル・items）を変えると何も書かず exit 2、`ops.json` の操作を手で変えると exit 2、承認した計画の SHA の不一致で exit 2、コメントのファイルがないと最初の書き込みの前に exit 2、`labels` の直前に 2 軸が collected と違えば exit 4、途中の失敗で止まり残りを出して exit 3、`applied.jsonl` の result のある操作を飛ばして再開すること、intent だけの操作を外部の状態との照合で済みと判定し二重に投稿しないこと。再開の 3 状態: (a) 最初の comment が intent だけで未実行（marker のコメントがない）なら、再開でも `updated_at` を照合し、停止中に他者が Issue を変えていれば何も書かず exit 4、変えていなければ投稿する (b) 済み（marker のコメントがある）なら result を記録し、自分のコメントの後に他者が変えていれば exit 4、変えていなければ残りを続ける（自分のコメントによる `updated_at` の進みでは止まらない） (c) 照合の GET が失敗したら判別不能として書かず exit 3。 (d) 初回から通しの経路: 初回は pre=pass を記録して最初の comment を投稿し、result の保存の前に止まる（記録は pre と intent だけ）。停止中に他者がタイトルだけを変える。再開 A は marker で comment を済みと判定して result を記録し、pre=pass があっても post の照合を行って conflict を記録し exit 4、同じ承認 SHA での再開 B も conflict により exit 4 で、残りのチェック・ラベル・close を行わない (e) 同じ停止で他者の変更がなければ、再開は二重に投稿せず、post の照合を通って残りを実行する (f) result の保存の後・post の記録の前に止まった場合も、再開は post の照合をやり直す（変更があれば exit 4、なければ残りへ） (g) post の照合の GET が失敗したら post を記録せず exit 3、次の再開で照合をやり直す (h) pre=pass の後、最初の comment が届く前に止まった場合、再開は pre を再利用せず `updated_at` を照合し直す (i) 初回の実行で、最初の投稿と post の照合のあいだに他者が変えた場合も exit 4 になる。 (j) post=pass の後・close の前に止まり、停止中に他者が本文に未チェックの項目を足す・コメントを足す・2 軸を変えると、再開は書き込まず conflict を記録して exit 4（同じ sweep の再実行も exit 4） (k) 同じ停止で他者の変更がなければ、自分のコメント・チェック・ラベルの付け替えでは止まらず残りを実行する (l) 自分の close の後・mark-done の前に止まり、停止中に他者が reopen すると、再開は mark-done を行わず exit 4。
- **mark-done の再利用**: `[watch]` 宣言の config で `watch_labels.apply_action` と同じラベル操作になること。
- **skill の契約**: `SKILL.md` が参照するサブコマンドと引数が parser に存在すること、絶対規則（承認の前に書かない、秘密の値を表示しない、外部への書き込み・課金をしない、インシデントを調査しない、verdict marker を付けない）が書かれていること、skill のメタデータが既存の skill の規約（`test_skill_metadata` など）を満たすこと。

### Large テスト

- **Large-local**（`tests/test_maintainer_sweep_large_local.py`、`pytest.mark.large` + `large_local`）: PATH 上に stub の `gh` を置き、実際のプロセスとして `python -m kaji_harness.scripts.maintainer_sweep collect` → `table` → `table --ops-output` → `apply` を通し、stub が受けた `gh` の argv の順序（コメント → 本文の edit → close → ラベル）と、`applied.jsonl` からの再開で二重に書かないことを確かめる。前例: `tests/test_recovery_incident_large_local.py`（stub の `gh` で `gh api --paginate --slurp` の契約を実プロセスで固定）。
- **large_forge（実際の GitHub）**: `apply` は実際の Issue へのコメント・close という破壊的な副作用を持ち、隔離した repo がないため追加しない（`test_recovery_incident_large_local.py` と同じ判断）。`collect` は GET だけなので、実際の apokamo/kaji に対して `collect` を実行し、`collected.json` の follow-up と incident の件数が `gh api` で別に数えた件数と一致することと、GitHub に何も書かないことを確かめる large_forge のテスト（`tests/test_maintainer_sweep_large_forge.py`、`pytest.mark.large` + `large_forge`）を 1 件加える。実行の前提（`gh` の認証）と Make の target は `docs/reference/testing-size-guide.md` § Large subdivision markers に従う。
- 実際の follow-up で承認したものだけが書き込まれることは、Issue の「ワークフロー完了後の確認項目」（`close: #546 の close の後`）で確かめる。

### 長時間の受け入れの置き場所

なし。ワークフローの中の受け入れは pytest（S / M / Large-local、数十秒）と `make check` だけで、入れ子の `kaji run`・外部の agent を含む dogfooding・環境ごとの繰り返しはない。実際の repo での見回りは、Issue 本文で既に「ワークフロー完了後の確認項目」（`close: #546 の close の後`）に分けられている。

## 影響するドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない（既存の provider・config・artifacts・`gh` を使う） |
| docs/ARCHITECTURE.md | なし | scripts 配下の skill の補助の追加で、層の構成は変わらない（`run_watched` と同じ位置） |
| docs/dev/incident-labels.md（+ `.ja.md`） | あり | D2: 「Scope of automatic labeling」と処遇表の「All execution is done by humans」を、保守者の承認の後の `/maintainer-sweep` の書き込みを含むように直す |
| docs/dev/workflow_completion_criteria.md（+ `.ja.md`） | あり | § Transfer 末尾「after all items are complete a human closes it manually」を、保守者が証跡を確かめて close する（見回りの承認の後の close を含む）に直す。§ Check timing formats の「The watching skill」に `/maintainer-sweep` を明記する |
| .claude/skills/issue-close/templates/follow-up-issue.md | あり | 「Completion and close policy」の文言を同じく直す |
| docs/dev/workflow_guide.md（+ `.ja.md`） | あり | `/maintainer-sweep` の役割と起動の仕方を追加 |
| docs/reference/ | なし | 公開 API・設定のキーは増えない（D5） |
| docs/cli-guides/ | なし | 公開 CLI ではない（D5） |
| AGENTS.md | あり | Development Skills の表に `/maintainer-sweep` の行を追加 |
| docs/README.md | 要確認 | skill の一覧を持つなら追記する（実装時に確認） |

## 参考（一次情報）

| 情報源 | URL / パス | 根拠（引用 / 要約） |
|---|---|---|
| Issue #546 本文・決定事項 | https://github.com/apokamo/kaji/issues/546 | 完了条件、D1〜D5、AI の仮定 8 件 |
| show-and-grill provenance | https://github.com/apokamo/kaji/issues/546#issuecomment-7655544936 | Q1〜Q5 の選択肢・推奨・回答 |
| 時期の書式の正本 | `docs/dev/workflow_completion_criteria.md` § Check timing formats | 「The watching skill reads this format by machine and checks only the follow-ups whose time has come」。5 書式、AND、全角括弧の注記、`release:` は draft でない Release |
| follow-up の marker の規則 | `docs/dev/workflow_completion_criteria.md` § Transfer（L285〜302） | 「only a line that is entirely `<!-- kaji-follow-up-parent: <parent issue_ref> -->` … is a marker」。CR の扱い |
| follow-up のテンプレート | `.claude/skills/issue-close/templates/follow-up-issue.md` | 「A person reviews the evidence for every item and closes the Issue by hand」— 文言の改定対象 |
| 見出しの読み方 | `.claude/skills/_shared/output-language.md`（L33〜44、L100） | 英語名と日本語の見出しを同じ見出しとして読む。両方あれば重複。`Unchecked items` ≡ `未完了の確認項目` |
| インシデントのラベル | `docs/dev/incident-labels.md` | 「Layer 1 operates labels automatically in only the following 2 places. All other transitions are done by humans」— D2 の改定対象。処遇表（conclusion → 推奨ラベル） |
| incident の config | `kaji_harness/config.py`（`IncidentConfig`） | `kind_label` / `initial_status_label` / `transient_label` の既定値 |
| 全件の取得の前例 | `kaji_harness/providers/github.py`（`search_issues_all`・`_gh_json_slurp`） | `gh api --paginate --slurp`、PR の除外、`gh issue list --limit` を使わない（#303 決定 F） |
| state ラベルの操作 | `kaji_harness/scripts/watch_labels.py` | `mark-done`: `state:done` を付けほかの `state:*` を外す。`[watch]` 未宣言なら skip |
| 作業フォルダ・receipt の前例 | `kaji_harness/scripts/run_watched.py`（`draft_dir`・`_new_draft_id`、モジュールの docstring） | `<artifacts>/_watch/run-watched/`、「receipt を副作用の直前（intent）と直後（result）に draft へ保存する」 |
| incident の marker | `kaji_harness/recovery/incident.py`（`_OCCURRENCE_MARKER_RE`） | 再発の数を数える `kaji-incident-occurrence` の marker |
| Large-local の前例 | `tests/test_recovery_incident_large_local.py` | stub の `gh` で実プロセスの契約を固定。「large_forge は破壊的副作用を持ち隔離 repo が無いため追加しない」 |
| テストの規約 | `docs/dev/testing-convention.md` | S / M / L の定義と省略の可否 |
| GitHub REST: Issues | https://docs.github.com/en/rest/issues/issues | `GET /repos/{owner}/{repo}/issues` は PR も返し `pull_request` キーで区別する。`updated_at` を持つ。state_reason の `not_planned` |
| GitHub REST: Releases | https://docs.github.com/en/rest/releases/releases#get-a-release-by-tag-name | 「Get a published release with the specified tag」— draft・未作成は 404 |
| gh issue close | https://cli.github.com/manual/gh_issue_close | `--reason {completed\|not planned}` |
| 利用側の実装（apokamo/kamo2、private のため要点を引用） | apokamo/kamo2 `.claude/skills/maintainer-sweep/SKILL.md`、`references/incident.md`、`scripts/ops/maintainer_sweep/github.py`（#2069） | 引用: 「決定的な部分（open の Issue の収集・種類の分類・`## 確認できる時期` の判定・判定表の検証と出力・承認後の操作の一覧）はスクリプト…が行う」「最初の書き込み（seq 1）の直前: … `updated_at` が collected の `updated_at` と同じであることを確かめる」「本文のチェック（check-items）の直前: 本文を取り直し、その SHA-256 が操作の一覧の `body_sha256` と同じ」「途中で失敗したら、その Issue のその操作で止め、残りの Issue にも進まない」「collect からやり直さない（閉じた Issue は open の一覧に出ないので…取りこぼす）」。インシデント: 「`labels.add` に … classification … status … をちょうど 1 つずつ」「`kaji:incident:cause:transient` は第1層の自己回復専用なので使わない」。一覧は「ページングで全件を取得し、途中のページの失敗は … SweepError で止める（取得の完全性）」 |

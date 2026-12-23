# [設計] series・watch の起動先を `[execution] herdr_workspace` で必須指定する

Issue: #705

## 概要

`[execution] herdr_workspace`（Herdr の workspace の表示名）を追加する。`run_watched execute`・`kaji watch start`・`kaji watch once`（通常実行）は、この名前を `herdr workspace list` で workspace ID に解決し、起動先に使う。未設定や一意に決まらない場合は、副作用の前に exit 2 で止める。

## 背景・目的

### ユースケース

複数のリポジトリを Herdr で運用するメンテナーとして、プロジェクトごとに一度だけ名前を設定し、どのエージェント・どの画面から依頼しても、そのプロジェクトの workspace でシリーズと監視を始めたい。設定が足りなければ、エラーを読んで人または AI が直せるようにしたい。

### 現状の問題

#627 は起動先を記録・継承するようにしたが、最初の起動先は呼び出し元の `HERDR_WORKSPACE_ID` で決まる（`kaji_harness/watch/preflight.py` の `check_herdr`）。共有デーモン経由のコマンドは、依頼した画面とは別の workspace の値を継承することがある。

2026-12-24 JST の `rw-702-703-2612231515` では、画面は `kaji`（`w1`）だったが、draft・`origins/702.json`・`origins/703.json`・`origin.json` はすべて `wGV` になった（設計時にローカルの記録で確認済み）。`wGV` は実在する別プロジェクトの workspace なので、存在確認では防げない。

### 代替案

| 案 | 結果 |
|---|---|
| A: 設定は任意、未設定なら環境変数を使う | 不採用。未設定時に同じ問題が残る |
| **B: 設定を必須にする** | **採用**。メンテナーの決定（Issue「重要判断」） |
| C: 設定または CLI 引数 | 不採用（同上） |
| 画面のフォーカスに従う | 不採用。#627 の誤起動が再発する |

## インターフェース

### 入力

| 項目 | 内容 |
|---|---|
| キー | `[execution] herdr_workspace` |
| 型 | 文字列（任意キー。対象操作の実行時だけ必須） |
| 値 | `herdr workspace list` の `label`。前後の空白は削らず、そのまま比較する |
| 置き場所 | 通常は `.kaji/config.local.toml`。`.kaji/config.toml` にも書ける。キー単位でローカルが優先 |

検証は 2 段階に分ける。

| 段階 | 検査 | 失敗時 |
|---|---|---|
| 設定の読み込み | 文字列か、空・空白だけでないか | `ConfigLoadError`（値を定義したファイルを示す）。ローカルが不正でも追跡設定の値には戻さない |
| 対象操作の開始時 | 設定があるか、`label` が完全一致（大文字小文字を区別）する workspace がちょうど 1 件か、一覧の `workspace_id` がすべて有効（空・空白だけでない文字列）か | `WatchPreconditionError` → exit 2 |

ID・番号としての解釈、部分一致、推測はしない。CLI 引数は追加しない。

読み込み時の検証は、既存の `[execution]` の全キーと同じ扱いにする。そのため**不正値**（型違い・空・空白だけ）は、`kaji run` など設定を読むすべてのコマンドでエラーになる。**未設定**は対象操作以外に影響しない。

### 出力

- 起動先の workspace ID。既存の記録にそのまま入る（スキーマ変更なし）。

  | 記録 | フィールド |
  |---|---|
  | draft `_watch/run-watched/<draft-id>.json` | `receipts.herdr_workspace_id` |
  | 各 Issue `_watch/origins/<issue>.json` | `herdr_workspace_id` |
  | 監視 `_watch/origin.json`（loop または `once` が lock 取得後に書く） | `herdr_workspace_id` |

- 成功時の標準出力と終了コードは変えない。

### 操作ごとの扱い

| 操作 | 設定 | `HERDR_WORKSPACE_ID` | 起動先 |
|---|---|---|---|
| `run_watched execute` | 必須 | 使わない | 解決した ID。シリーズと新規監視で同じ値 |
| `kaji watch start` | 必須 | 使わない | 解決した ID。監視が動作中なら従来どおり exit 0 で何も変えない |
| `kaji watch once` | 必須 | 使わない | 解決した ID を `origin.json` に記録する |
| 内部監視ループ・triage | 不要 | 変更なし | 引数で受けた値と記録済みの値（#627） |
| `watch retry` / `watch send-continue` | 不要 | 変更なし | event の記録（#627）／起動先なし |
| `run_watched plan`、`watch status`、`watch once --dry-run`、その他 | 不要 | 変更なし | 名前解決をしない |

`watch start` は、監視が動作中でも設定を必須とする。`[watch]`・ラベル・Herdr の検証も lock の確認より前にあるので、それと同じ順序である。

### 使用例

```toml
# .kaji/config.local.toml（既存の [execution] に追記する）
[execution]
herdr_workspace = "kaji"
```

```bash
herdr workspace list      # label を確認する
kaji watch start          # label "kaji" の workspace に kaji-watch タブを作る
python -m kaji_harness.scripts.run_watched execute --draft <draft-id>
```

未設定時の出力例（文言は実装で調整してよい。含む情報は次節の表で固定する）:

```text
Error: [execution] herdr_workspace is not set. Run `herdr workspace list`, then add
herdr_workspace = "<label>" under [execution] in .kaji/config.local.toml
```

### エラー

対象操作のエラーは、すべて exit 2 で標準エラーに出す。どれも「設定ファイル・キー・原因・`herdr workspace list` での確認方法」を含む。

| 原因 | 追加で示す情報 |
|---|---|
| 未設定 | 設定例と、追記先 `.kaji/config.local.toml` |
| 型違い・空・空白だけ | 値を定義したファイル |
| 一致する `label` がない | 設定値と、一覧にある `label` |
| 同じ `label` が 2 件以上 | 一致した workspace ID。どちらかの改名を案内する |
| 一覧の取得失敗（非ゼロ終了・タイムアウト・起動できない） | Herdr のエラー内容 |
| 不正な応答（JSON でない・型違い・`label` か `workspace_id` を持たない要素がある・`workspace_id` が空か空白だけの要素がある） | 応答のどこが不正か |
| draft に記録した ID と解決した ID が違う | 両方の ID、draft ID、続行する方法（下記） |

- 不正な要素は読み飛ばさず、一覧全体をエラーにする。読み飛ばすと同名の重複を見落とし、「1 件」と誤判定しうるため。
- 名前が 1 件に一致しても、`workspace_id` が空・空白だけなら解決成功としない。Herdr の schema は空文字を禁じておらず、そのまま渡すと、通常の `once` が lock を取って起動元を記録せずに監視を実行したり、`execute` が空白だけの ID を draft に保存したりするため。`label` が空の要素は設定値と一致しえないので、エラーにしない。
- draft の不一致では、記録済みの workspace の `label` に設定を戻して同じ draft を再実行するよう案内する。現在の「その workspace の pane から実行する」という案内は、呼び出し元を使わなくなるので置き換える。
- 解決後に workspace が閉じた場合は、既存の起動失敗処理（`execute`・`start` は exit 3）に任せる。別の場所では再試行しない。

## 制約・前提条件

- #627 の記録・継承・重複防止・タブ再利用の規則は変えない。変えるのは最初の起動先の決め方だけ。
- Herdr 内での実行（`HERDR_ENV=1`・`HERDR_PANE_ID`・`herdr` の解決）は引き続き必須。
- 内部監視ループは起動時に `HERDR_WORKSPACE_ID` を検査するが、起動先には使わない。ループは Herdr が作った pane で動き、値は Herdr が設定するので、この検査は変更しない。
- 名前の解決は 1 回の操作につき 1 回だけ行う。`execute` は同じ結果をシリーズと監視の両方に渡し、途中で解決し直さない。
- `herdr workspace list` には既存の Herdr CLI 共通のタイムアウトを適用する。
- `config.local.toml` は Git 管理外なので、別の checkout や worktree には自動で入らない（`kaji issue start` はリンクを作る）。`execute` を実行する checkout に設定が必要である。
- 互換フォールバックは設けない（ADR 008）。特定の workspace 名を配布設定や kaji の追跡設定に書かない。

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/config.py` | キーの追加と検証 |
| `kaji_harness/interactive_terminal_herdr.py` | workspace 一覧の読み取り |
| `kaji_harness/watch/preflight.py` | 名前の解決と、起動先の決め方の切り替え |
| `kaji_harness/commands/watch.py` | `start`・通常の `once` で設定を使う |
| `kaji_harness/scripts/run_watched.py` | `execute` で設定を使う。不一致時の案内を更新 |
| `kaji_harness/watch/service.py` | 「呼び出し元」を前提にした文言の更新（動作は同じ） |
| `kaji_harness/errors.py` | `WatchPreconditionError.reason` の説明に種類を追加 |

`kaji init`・`kaji doctor`・`watch/loop.py`・記録のモデルは変更しない。

## 方針

1. **設定**: `ExecutionConfig` に `herdr_workspace` と `herdr_workspace_source`（`config` / `config.local`）を足す。`profile` / `profile_source` と同じ形で、エラーに設定ファイルを示すために使う。
2. **一覧の取得**: `interactive_terminal_herdr.list_workspaces` を追加する。`herdr workspace list` を実行し、応答を Pydantic で検証して `label` と `workspace_id` を返す。`workspace_id` が空・空白だけの要素もここで拒否するので、後段の 3 操作に個別の検査は足さない。既存の `HerdrClient` Protocol には足さない（使うのは前提の検証だけで、解決した `herdr` のパスで足りる）。
3. **解決**: `preflight.py` に、設定と一覧から ID を 1 つ返す関数を置く。Herdr のエラーは `WatchPreconditionError("workspace", ...)` に変換する。
4. **切り替え**: `check_watch_preconditions` に、起動先を「呼び出し元」（既定・現行どおり）と「設定」のどちらで決めるかの引数を足す。「設定」では `HERDR_WORKSPACE_ID` を要求も参照もしない。結果は既存の `WatchContext.herdr_workspace_id` に入るので、`service.start`・`service.once`・`_Executor` はそのまま使える。

検証の順序は次のとおり。解決までは Git・GitHub・`_watch/`（lock ファイルを含む）・タブに書き込まない。

```text
設定の読み込み（不正値はここで停止）
→ [watch] の宣言 → provider → Herdr 内か
→ herdr_workspace の有無 → herdr workspace list → 応答の検証（空の ID を含む）→ 完全一致 1 件
→ GitHub のラベル（読み取り）
→ [execute] draft の記録と照合（不一致なら変更前に停止）→ 起動先を記録 → 段 0 以降
→ [start]   lock の確認 → タブの再利用または作成
→ [once]    lock の取得 → origin.json に記録 → 1 周
```

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|---|---|---|---|
| 起動先の指定と互換性 | 新規に起動先を決めるときは設定必須。環境変数へのフォールバックも CLI での上書きも設けない | 人の決定: Issue「重要判断」1 件目（2026-12-24、B 案の指定） | 対象の 3 操作で `HERDR_WORKSPACE_ID` を参照しない |
| 適用範囲と #627 との境界 | 最初の起動先の決め方だけを変え、記録・継承・重複防止は維持する | 人の決定: Issue「重要判断」2 件目と「適用範囲」 | 前提の検証の引数で切り替え、既定は現行どおりにする |
| 上書き順・完全一致・exit 2 | Issue「仕様」のとおり | Issue の記載（起票時の具体化）。既存契約と照合済み: `_parse_execution` のキー単位の上書き、`docs/cli-guides/watch.md` の exit 2（前提の違反） | 矛盾なし |
| 不正値を検出する時点 | 設定の読み込み時に、全コマンドで拒否する | AI の仮定。根拠: `[execution]` の既存キーはすべて読み込み時に検証し、`profile` も同じ。Issue が影響なしと定めるのは「未設定」の場合。確認先: review-design、review-code | エラーに `herdr workspace list` の案内を含める |
| 監視が動作中の `watch start` で設定がない場合 | exit 2 | AI の仮定。根拠: 適用範囲の表が `watch start` を「設定必須」とし、既存の前提検証も lock の確認より前にある。確認先: review-design、review-code | 設定があれば従来どおり exit 0 |
| 不正な要素を含む一覧 | 全体をエラーにする | AI の仮定。根拠: Issue「不正応答で一意な ID を確定できない場合は止める」と、Herdr の schema で両フィールドが必須であること。空・空白だけの `workspace_id` も、起動先を確定できないので不正に含める。確認先: review-code | 読み飛ばさない |
| エラーの種類名（`workspace`）と文言 | 新しい `reason` を 1 つ足す | AI の仮定（内部の名前で、後から安く直せる）。確認先: review-code | 終了コードは増やさない |

未決定の one-way door はない。公開契約の非互換は、1 件目の人の決定に含まれる。

## テスト戦略

### 変更タイプ

実行時コードの変更。恒久テストを Small / Medium / Large で追加する。Herdr と GitHub の応答はテスト側で用意し、実際のデーモンは使わない。

### Small テスト

- 設定値の検証: 未設定は `None`。型違い・空・空白だけは拒否。前後に空白がある値はそのまま保持する。
- 名前の解決: 1 件一致、0 件、同名複数、大文字小文字の違い、部分一致、ID や番号と同じ文字列。最後の 4 つは一致として扱わない。
- 各エラーの文言に、設定ファイル・キー・原因・`herdr workspace list` が含まれる。
- 一覧の応答の検証: 正常、`workspaces` がない、型違い、`label` または `workspace_id` を欠く要素、`workspace_id` が空・空白だけの要素（一致する要素と、それ以外の要素の両方）。

### Medium テスト

- 設定ファイルの重ね合わせ: ローカルが追跡設定より優先される。ローカルが不正なら追跡設定に戻さず、ローカルのパスを示す。
- 前提の検証: 設定が `kaji`、一覧が `kaji → w1`、環境変数とフォーカスが `wGV` でも `w1` になる。環境変数がなくても同じ。「呼び出し元」のモードは現行どおり。
- `run_watched execute` を CLI の入口から実行する。
  - 成功: シリーズと監視のタブが `w1` に作られ、draft・各 Issue・ループへの引数が `w1` になる。
  - 解決失敗（未設定・0 件・複数・取得失敗・不正応答・一致した要素の ID が空または空白だけ）: exit 2。YAML・commit・push・ラベル・draft の記録・`origins/`・タブがどれも変わらない。
  - 記録済み draft の不一致: exit 2 で、変更は一切ない。同じ ID なら再開できる。
- `watch start` / `once`: 動作中の監視の `origin.json` を変えない。未設定の場合と、一致した要素の ID が空・空白だけの場合は、設定ファイル・キー・原因・確認方法を示して exit 2 で止まり、lock ファイル・記録・タブを作らず、監視の 1 周も実行しない。
- 対象外の操作（`plan`・`status`・`events`・`record`・`once --dry-run`・`retry`・`send-continue`・内部ループ）: 未設定で従来どおり動き、`herdr workspace list` を呼ばない。
- 既存の `tests/test_watch_workspace_origin.py` の triage・retry のテストは、期待値を変えずに通す。

### Large テスト

`tests/test_watch_workspace_large_local.py`（実際の `kaji` CLI と、fake の `gh`・`herdr`）を拡張する。

- `watch start` と `watch once`: `HERDR_WORKSPACE_ID` が `wGV` の場合と、ない場合の両方で、`tab create --workspace w1` と `origin.json` の `w1` を確認する。
- 未設定・一覧の取得失敗: exit 2 で `tab create` が呼ばれない。
- `watch retry`: 設定がなくても event の workspace にタブを作る。

実際の GitHub への接続（`large_forge`）は追加しない。GitHub API の使い方は変わらず、物理的な確認は #629 で別に扱う。

### 期待値を変える既存テスト

- `test_start_without_workspace_exits_2`（Large）: 「環境変数がなければ失敗」から「設定がなければ失敗」に変える。
- `tests/test_watch_cli.py` など `start`・`once` を使うテスト: 設定と、fake の `workspace list` を追加する。
- `test_rerun_from_other_workspace_is_rejected_before_side_effects`: 案内の文言だけを変え、副作用がないことの検証は残す。

### 変更固有の検証

- `make verify-docs`（ドキュメントのリンク）
- `make check`（コミット前のゲート）

### 長時間 acceptance の配置

なし。`kaji run` の入れ子、外部エージェントを使う確認、新しい環境での反復確認を含まない。検証は fake を使う pytest と既存のゲートだけである。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| `docs/reference/configuration.md` / `.ja.md` | あり | `[execution]` の表・説明・設定例にキーを追加 |
| `docs/cli-guides/watch.md` / `.ja.md` | あり | 前提、サブコマンド表、exit 2、「Tab workspace」、`execute` の手順。移行手順と、起動先 ID を確認する記録の場所も書く |
| `.claude/skills/kaji-run-watched/SKILL.md` | あり | 前提に設定を追加。exit 2 のときに名前を推測して設定しないことと、draft 不一致の対処を書く |
| `.claude/skills/kaji-watch-triage/SKILL.md` | あり | 復旧後に `kaji watch start` を実行する。設定不足の exit 2 は、復旧の失敗とせず報告するよう 1 文足す |
| `README.md` | あり | `kaji watch start` の説明に、設定が必要なことを 1 句足す（`README.ja.md` に watch の記載はない） |
| `CHANGELOG.md` | あり | `[Unreleased]` の `### BREAKING CHANGE` に、ADR 008 の 3 要素（壊れる契約・影響の判定方法・適用指針）を書く |
| `docs/adr/` | なし | 新しい技術選定がない。互換の扱いは ADR 008 に従う |
| `docs/ARCHITECTURE.md` | なし | 構成は変わらない |
| `docs/dev/` | なし | 開発手順は変わらない。詳細は watch ガイドにある |
| `AGENTS.md` | なし | 規約は変わらない |

移行の案内は「`herdr workspace list` で `label` を確認し、`.kaji/config.local.toml` の `[execution]` に 1 行足す」とする。kaji のメンテナー自身も、マージ後の次の起動前にこの設定が必要である。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|---|---|---|
| Issue #705 | https://github.com/apokamo/kaji/issues/705 | 「新規に起動先を決めるときは設定必須。環境変数へのフォールバックも公開CLIによる上書きも設けない」 |
| Herdr 0.9.5 の実出力 | `herdr workspace list`（2026-12-24 に実行） | `{"result":{"type":"workspace_list","workspaces":[{"focused":true,"label":"kaji","number":1,"workspace_id":"w1",...},{"focused":false,"label":"charcuterie","workspace_id":"wGV",...}]}}`。名前から ID を引ける |
| Herdr 0.9.5 の API schema | `herdr api schema --json` の `WorkspaceInfo` | `required` に `workspace_id` と `label` を含み、型はどちらも `string`。`label` の一意性は定めていないので、重複の検査が必要。`workspace_id` に最小長の指定がないので、空の検査も必要 |
| Herdr 同梱の説明 | `herdr --skill` | "Other commands may use the UI-focused pane, which can belong to the user or another client." フォーカスに依存しない根拠 |
| 現行の前提検証 | `kaji_harness/watch/preflight.py`（`check_herdr`、`check_watch_preconditions`） | 起動先を `environ.get("HERDR_WORKSPACE_ID")` から決めている |
| 現行の起動先の記録 | `kaji_harness/scripts/run_watched.py`（`check_origin`、`record_member_origins`）、`kaji_harness/watch/service.py`（`start`、`once`） | draft の照合は副作用の前にあり、`WatchContext` の ID を使う |
| 設定の上書き規則 | `kaji_harness/config.py`（`_parse_execution`）、`docs/reference/configuration.md` § Overlay merge rule | "a key in the overlay overrides the same key in tracked"。エラーは値を定義したファイルを示す |
| #627 の設計 | `draft/design/issue-627-fix-herdr-series-watch-triage-pane-works.md` | 起動先を記録して triage・retry に引き継ぐ規則 |
| watch の公開契約 | `docs/cli-guides/watch.md` § Tab workspace、§ Exit codes | 前提の違反は exit 2。"kaji never falls back to the focused workspace." |
| ADR 008 | `docs/adr/008-no-backward-compat-layer.md` | 「後方互換レイヤを書かない」。BREAKING には 3 要素を書く |
| 誤起動の記録（ローカル、Git 管理外） | `.kaji-artifacts/_watch/run-watched/d-261223-151512.json`、`_watch/origin.json`、`_watch/origins/702.json`、`703.json` | 4 件とも `"herdr_workspace_id": "wGV"`。Issue 本文の表と一致 |
| テスト規約 | `docs/dev/testing-convention.md` | 実行時コードの変更では S / M / L の観点を定める |

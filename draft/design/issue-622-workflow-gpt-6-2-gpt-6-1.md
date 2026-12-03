# [設計] 公式・カスタム workflow の Sol を GPT-6.1、Astra を GPT-6 に切り替える

Issue: #622

## 概要

`.kaji/wf/official/` と `.kaji/wf/custom/` の workflow YAML にある GPT-6.2 指定を、Sol は `gpt-6.1-sol`、Astra は `gpt-6-astra` に置き換える。
`docs/dev/workflow_guide.md` の割り当て記述と `CHANGELOG.md` を同じ変更で同期し、リリース済み `[0.27.0]` の旧モデル名はモデル切り替えの固定コミットへのリンクに置き換える。

## 背景・目的

charcuterie #91 では、根拠の薄い修正要求による手戻りを減らすため、標準レビューを GPT-6.1 Sol に切り替えた。kaji 本体にも同じ方針を適用する。
Astra は保守者の追加指示「Astraは6」により、v0.27.0 より前に使っていた `gpt-6-astra` に戻す。

### ユースケース

kaji の保守者として、公式 `dev` workflow（`.kaji/wf/official/dev.yaml`）で Issue を進めるときに、`review-ready`・`review-design`・`review-code`・`verify-code` などの Codex 検査 step を `gpt-6.1-sol` で動かしたい。
推論 effort と遷移は変えずに、根拠の薄い修正要求による RETRY の手戻りを減らしたい。
カスタムの `dev-thorough` などを選んだときは、Astra の step が `gpt-6-astra` で動き、担当 agent・役割・effort は変わらない。

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| `git revert 8a65c43` で v0.27.0 の切り替えを戻す | 8a65c43 の後に追加された Sol 指定が1件あり（8a65c43 の置換は Sol 42件、現行は 43件）、`CHANGELOG.md` の Unreleased と `[0.27.0]` の扱いも revert では満たせない。現行ファイルに対する置換の方が差分の意図が明確 |
| YAML anchor（`x-models` など）を導入してモデル指定を一元化する | 完了条件の第2項は「モデル指定以外は同じ」ことを求める。構造変更は範囲外で、`kaji validate` の検査対象も変わる |
| Astra を `gpt-6.1-sol` に替える | 保守者の追加指示「Astraは6」と Issue 本文の完了条件第1項に反する |

## インターフェース

この変更の契約は workflow YAML の `model` キーの値と、それを説明するドキュメントである。Python の公開 API と CLI は変えない。

### 入力

変更前（`origin/main` = 028f14a）の値と、対象ファイルごとの件数。件数は `grep -rE '^\s*model:\s*gpt-6\.2-(sol|astra)' .kaji/wf` で数えた。
Astra の `model` 指定は `dev-thorough.yaml` 3件（87・107・136行目）、`dev-thorough-codex.yaml` 4件（79・98・125・149行目）、`docs-thorough-codex.yaml` 4件（66・75・85・95行目）の計11件。`dev-thorough-codex.yaml` 5行目の `description` は `model` 指定ではないため件数に含めず、右端の列に分けて記載する。

| ファイル | `model: gpt-6.2-sol` | `model: gpt-6.2-astra` | `model` 以外の旧名表記 |
|---|---:|---:|---|
| `.kaji/wf/official/dev.yaml` | 8 | 0 | なし |
| `.kaji/wf/official/docs.yaml` | 6 | 0 | なし |
| `.kaji/wf/official/incident.yaml` | 2 | 0 | なし（31行目の行末コメントは維持） |
| `.kaji/wf/custom/dev/dev-small.yaml` | 5 | 0 | なし |
| `.kaji/wf/custom/dev/dev-thorough.yaml` | 5 | 3 | なし |
| `.kaji/wf/custom/dev/dev-thorough-codex.yaml` | 4 | 4 | `description` の5行目 `Codex (gpt-6.2-astra)` |
| `.kaji/wf/custom/docs/docs-codex.yaml` | 6 | 0 | なし |
| `.kaji/wf/custom/docs/docs-thorough-codex.yaml` | 6 | 4 | なし |
| `.kaji/wf/custom/operations/starter-sync.yaml` | 1 | 0 | なし |
| 合計 | **43** | **11** | 1 |

ドキュメントの対象:

- `docs/dev/workflow_guide.md`: 251行目（incident の査読役）、496行目（原則3）、508〜523行目の基準表、527行目（incident の割り当て）
- `CHANGELOG.md`: `## [Unreleased]`（7行目〜）と `## [0.27.0]` の125行目

### 出力

| 変更前 | 変更後 | 適用範囲 |
|---|---|---|
| `gpt-6.2-sol` | `gpt-6.1-sol` | 上表の YAML 43件、`workflow_guide.md` の Sol 表記すべて |
| `gpt-6.2-astra` | `gpt-6-astra` | 上表の YAML 11件、`dev-thorough-codex.yaml` の `description` 1件、`workflow_guide.md` の基準表の Astra 3件 |

- `gpt-6-luna`、`claude` 系の model、`agent`・`effort`・`timeout`・`on` の遷移、コメント、`description` のモデル名以外の文言は変えない
- `CHANGELOG.md` の `## [Unreleased]` に `### Changed / Docs / Internal` を追加し、今回の切り替えを1項目で記載する。旧モデル名は書かない
- `CHANGELOG.md` の `[0.27.0]` 125行目は、モデル ID を書かずに固定コミット 8a65c43 へのリンクで参照する形にする。当時の採用モデルを 6.1 や 6 と書かない

### 使用例

変更後の YAML と CHANGELOG の形（抜粋。文言は実装時に調整してよい）:

```yaml
# .kaji/wf/official/dev.yaml
  - id: review-ready
    agent: codex
    model: gpt-6.1-sol      # 変更前: gpt-6.2-sol
    effort: high            # 変更しない

# .kaji/wf/custom/dev/dev-thorough.yaml
  - id: review-design
    agent: codex
    model: gpt-6-astra      # 変更前: gpt-6.2-astra
```

```markdown
## [Unreleased]
...
### Changed / Docs / Internal

- Workflow Codex models move to `gpt-6.1-sol` (Sol steps) and `gpt-6-astra`
  (Astra steps) in `.kaji/wf/official/` and `.kaji/wf/custom/` (#622).
  Agents, effort, transitions, and the `gpt-6-luna` steps are unchanged; the
  assignment table in `docs/dev/workflow_guide.md` is updated to match.

## [0.27.0] - 2026-11-29
...
- Workflow Codex models were upgraded in `.kaji/wf/official/` and
  `.kaji/wf/custom/` (model IDs:
  [8a65c43](https://github.com/apokamo/kaji/commit/8a65c434e82f02d2b204f85b0f17e744fa3260fa));
  the assignment table in `docs/dev/workflow_guide.md` is updated to match.
```

### エラー

| 想定される失敗 | 検出方法 | 対応 |
|---|---|---|
| model の slug が Codex に存在しない | `kaji validate` は model 名を検査しない（`docs/dev/workflow_guide.md` § 割り当てを変えるとき）。`~/.codex/models_cache.json` の `slug` と照合する | 設計時点で両 slug の存在と応答を確認済み（後述）。実装時にも照合する |
| 置換の取りこぼし・過剰置換 | 「テスト戦略」の逆置換による差分照合と残存 grep | 該当行を直して再検証する |
| YAML 構文の破損 | `make check` の `validate-workflows`（`kaji validate`） | 該当箇所を直す |

## 制約・前提条件

- `kaji validate` は model 名を検査しない。slug の正しさは `~/.codex/models_cache.json` との照合で確認する（`docs/dev/workflow_guide.md` § 割り当てを変えるとき）
- 設計時点の確認（codex-cli 0.173.0、`~/.codex/models_cache.json` の `fetched_at` 2026-12-03T14:09:07Z）:
  - slug 一覧に `gpt-6.1-sol` と `gpt-6-astra` がある
  - この設計 step で `codex exec -m gpt-6-astra` が `OK` を返した。`gpt-6.1-sol` は前回の design 実行（ABORT 時）で `OK` を返している
- `origin/main` の対象 YAML と `workflow_guide.md` には、`gpt-6.1-sol` と `gpt-6-astra` の表記がもともとない。このため、変更後のファイルに逆置換をかけると変更前と一致するはずで、これを機械的な差分照合に使える
- `docs/dev/workflow_guide.md` § 割り当てを変えるとき に従い、model を変える commit の本文に変えた理由（保守者の指示、charcuterie #91 の方針、Astra は従来値に戻すこと）を書く。official の値と同節の基準表は同じ commit で更新する
- 公開済みの v0.27.0 タグ上の `CHANGELOG.md` は変更できないため対象外（Issue 完了条件第4項）
- Python コード、テスト、`pyproject.toml` は変えない

## 方針

1. 対象9ファイルで `gpt-6.2-sol` → `gpt-6.1-sol`、`gpt-6.2-astra` → `gpt-6-astra` を置換する。`dev-thorough-codex.yaml` の `description` 5行目も同じ置換に含まれる
2. `docs/dev/workflow_guide.md` の同じ表記を同じ規則で置換する。基準表の `dev` 列は Sol、`dev-thorough（参考）` 列の review-design / verify-design / review-code は Astra、pr-verify は Sol のまま 6.1 に揃う
3. `CHANGELOG.md` の `[Unreleased]` に `### Changed / Docs / Internal` を追加して1項目を書き、`[0.27.0]` の125行目を固定コミットへのリンク表記に書き換える
4. 「テスト戦略」の検証を実行し、理由つきの commit メッセージで commit する（type は `chore`）

置換は `sed -i -e 's/gpt-6\.2-sol/gpt-6.1-sol/g' -e 's/gpt-6\.2-astra/gpt-6-astra/g'` 相当でよい。対象は上記9ファイルと `workflow_guide.md` に限り、`CHANGELOG.md` には一括置換をかけない（`[0.27.0]` に 6.1 や 6 の表記が入るのを防ぐため）。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った具体化 |
|---|---|---|---|
| 切り替え範囲 | `.kaji/wf/official/` と `.kaji/wf/custom/` の GPT-6.2 指定をすべて置き換える | Issue 本文 Key decisions「切り替え範囲」。保守者の依頼「gpt6.2をすべて6.1に置き換えて」 | 対象を `model` キー54件と `description` 1件に特定し、ファイル別の件数を固定した |
| Sol の切り替え先 | `gpt-6.1-sol` | Issue 本文 完了条件第1項、charcuterie #91 | slug の存在と応答を確認した |
| Astra の切り替え先 | `gpt-6-astra`。担当 agent・役割・effort は維持 | Issue 本文 Key decisions「Astra 指定の切り替え先」。保守者の追加指示「Astraは6」（2026-12-03T14:07:30Z の本文更新で反映） | `dev-thorough-codex.yaml` の `description` も対象に含めた。slug の存在と応答を確認した |
| 比較条件 | agent・effort・遷移・他モデルの割り当てを維持する | Issue 本文 完了条件第2項、Key decisions「比較条件」 | 逆置換して `origin/main` と一致することで機械的に確認する手順にした |
| `[0.27.0]` の表記 | モデル ID を書かず固定コミット 8a65c43 へのリンクで参照する | Issue 本文 完了条件第4項、Key decisions「リリース済み変更履歴の表記」 | 文言案を「使用例」に示した。具体的な英文は AI の仮定で、review-design と review-code で確認する |
| Unreleased の記載位置 | `### Changed / Docs / Internal` に1項目 | AI の仮定。v0.27.0 の同種の変更（125行目）が同じ見出しにあることを根拠とする。BREAKING CHANGE には当たらない（公開 CLI・設定キーの変更なし）。review-design で確認する | 文言案を「使用例」に示した |

補足（出典の食い違いの扱い）: 2026-12-03T14:08:12Z の review-ready PASS コメントは、Astra の11件にも `gpt-6.1-sol` を適用すると要約している。これは 14:06:44Z 版の本文に対応する内容で、14:07:30Z に保守者の追加指示「Astraは6」で本文が更新されている。AI の要約は人の決定の出典にならない（`_shared/critical-decision-checklist.md` § 正本の扱い）ため、最新の Issue 本文（タイトル・概要・完了条件第1項・Key decisions）を正本として `gpt-6-astra` を採用する。この設計で新たに選んだ値ではない。

## テスト戦略

### 変更タイプ

- metadata-only（workflow YAML の設定値）と docs-only（`docs/dev/workflow_guide.md`、`CHANGELOG.md`）。実行時コードの変更はない

### docs-only / metadata-only / packaging-only の場合

#### 変更固有の検証

1. **置換の完全性（完了条件第1項・第3項）**
   - `grep -rn -E 'gpt-6\.2' .kaji/wf/official .kaji/wf/custom docs/dev/workflow_guide.md` が0件
   - `CHANGELOG.md` の `## [Unreleased]` から `## [0.27.0]` の直前までと、`[0.27.0]` セクション全体に `gpt-6.2` が0件（`[0.27.0]` には `gpt-6.1-sol` や `gpt-6-astra` も追加しない）
   - `grep -rE '^\s*model:\s*gpt-6\.1-sol\s*(#.*)?$' .kaji/wf | wc -l` が 43、`grep -rE '^\s*model:\s*gpt-6-astra\s*$' .kaji/wf | wc -l` が 11
   - ファイル別にも、変更後の `model: gpt-6.1-sol` と `model: gpt-6-astra` の件数（`grep -cE`）が「インターフェース」の表の Sol 列・Astra 列と一致すること。`description` の1件は `model` の件数に含めず、`gpt-6.2` の残存0件の確認で扱う
2. **モデル以外が同じであること（完了条件第2項）**
   - 対象9ファイルと `docs/dev/workflow_guide.md` のそれぞれで、`git show origin/main:<file>` と、変更後ファイルに逆置換（`gpt-6.1-sol` → `gpt-6.2-sol`、`gpt-6-astra` → `gpt-6.2-astra`）をかけた内容を `diff` し、差分が空であること
   - 前提: `origin/main` の対象ファイルに `gpt-6.1-sol` と `gpt-6-astra` が存在しないこと（設計時点で確認済み。実装時に再確認する）
   - `git diff --stat origin/main -- .kaji/wf` の変更ファイルが上記9ファイルだけであること
3. **slug の実在**: `~/.codex/models_cache.json` の `slug` に `gpt-6.1-sol` と `gpt-6-astra` があること
4. **静的検証（完了条件第5項）**: `source .venv/bin/activate && make check`（lint / format / typecheck / `validate-workflows` / test）が成功すること。`validate-workflows` は `git ls-files` で追跡対象の全 workflow YAML に `kaji validate` をかける
5. **ドキュメントの整合**: `workflow_guide.md` の基準表と原則3・incident の記述が、変更後の `official/dev.yaml`・`custom/dev/dev-thorough.yaml`・`official/incident.yaml` の値と一致すること（目視と1の grep）。`CHANGELOG.md` の 8a65c43 リンクが v0.27.0 タグの履歴に含まれるコミットを指すこと（`git merge-base --is-ancestor 8a65c43 v0.27.0`）

#### 恒久テストを追加しない理由

`docs/dev/testing-convention.md` § docs-only / metadata-only / packaging-only 変更 の4条件に沿う。

1. 独自ロジックの追加・変更を含まない。YAML の文字列値とドキュメントの置換だけである
2. 想定される不具合のうち YAML 構文の破損は、既存ゲートの `make validate-workflows` で捕捉される。model 名の誤りは `kaji validate` の仕様で検査対象外であり、運用ルール（`workflow_guide.md` § 割り当てを変えるとき）の slug 照合で扱う
3. 特定の model 名を固定するテストを追加すると、今後の正当なモデル切り替えのたびに更新が必要になるだけで、回帰検出の情報はほとんど増えない
4. 上記の理由と変更固有の検証結果を、この設計書と実装報告に記録してレビュー可能にする

### 長時間 acceptance の配置

なし。検証は grep・diff・`make check` だけで、実 workflow の入れ子実行（`kaji run`）や外部 agent を含む dogfooding は行わない。`make check` は通常の implement step の検証と同じ規模で、step の timeout の25%を超えない。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術選定はない |
| docs/ARCHITECTURE.md | なし | アーキテクチャは変わらない |
| docs/dev/ | あり | `docs/dev/workflow_guide.md` の原則3・基準表・incident の割り当て記述をモデル変更に合わせて更新する。`workflow-authoring.md` などモデル名を含まない文書は変えない |
| docs/reference/ | なし | API 仕様・規約は変わらない |
| docs/cli-guides/ | なし | CLI 仕様は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | Unreleased への追記と `[0.27.0]` の旧モデル名のリンク置換 |

リポジトリ全体の `grep -rn -E 'gpt-6\.2'`（`.git`・`.venv`・`tmp` を除く）で、上記以外に旧モデル名を含む追跡ファイルがないことを確認した。

## 参照情報（Primary Sources）

| 出典 | URL/パス | 根拠（引用・要約） |
|---|---|---|
| Issue #622 本文 | https://github.com/apokamo/kaji/issues/622 | 「Sol は `gpt-6.1-sol`、Astra は `gpt-6-astra` に切り替える」。完了条件第1〜5項と Key decisions（保守者の追加指示「Astraは6」） |
| charcuterie #91 | https://github.com/apokamo/charcuterie/issues/91 | 根拠の薄い修正要求による手戻りを減らすため、標準レビューを GPT-6.1 Sol に切り替えた決定（Issue #622 の目的が参照） |
| v0.27.0 のモデル切り替えコミット | https://github.com/apokamo/kaji/commit/8a65c434e82f02d2b204f85b0f17e744fa3260fa | 「gpt-6.1-sol → gpt-6.2-sol、gpt-6-astra → gpt-6.2-astra に置き換えた。step ごとの役割・effort・timeout と、gpt-6-luna の定型 step は変えていない」。Astra の従来値が `gpt-6-astra` であることの根拠 |
| workflow ガイド § 割り当てを変えるとき | `docs/dev/workflow_guide.md` | 「model / effort / timeout を変える commit は、本文に変えた理由を書く」「official の値を本節と食い違う値にする場合は、同じ commit で本節も更新する」「model 名は `kaji validate` の検査対象外」「codex の model を変えたら `~/.codex/models_cache.json` の `slug` と一致することを確認する」 |
| テスト規約 | `docs/dev/testing-convention.md` | docs-only / metadata-only 変更で恒久回帰テストを不要とする4条件 |
| Makefile `validate-workflows` | `Makefile` | 追跡対象の `.kaji/wf` 配下の YAML すべてに `kaji validate` をかける |
| Codex のモデル一覧（ローカル） | `~/.codex/models_cache.json`（codex-cli 0.173.0、`fetched_at` 2026-12-03T14:09:07Z） | slug に `gpt-6.1-sol` と `gpt-6-astra` がある。ローカル環境のファイルのため、内容は本表と Issue #622 の design コメントに記録した結果で代替する |

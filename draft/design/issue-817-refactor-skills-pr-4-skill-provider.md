# [設計] PR の工程の 4 つの skill から、働かない provider の確認をなくす

Issue: #817

## 概要

`kaji-i-pr`・`kaji-review`・`kaji-pr-fix`・`kaji-pr-verify` から、provider の確認（Step 0）と、それを指す記述をなくす。
`[provider]` の不備は、各 skill が最初に実行する `kaji issue` の読み取りが終了コード 2 で止め、skill はその stderr を根拠に `ABORT` にする。

行番号と計測値は、作業の開始時点 `3b34395e` のもの。

## 背景・目的

### 現状の問題

- 4 つの skill の Step 0（17〜39 行）に、ほぼ同じ確認の手順がある。GitLab（#191）とローカル（#448）の provider があったころのもので、今は `github` しかない
- 同じ検証を、`kaji issue`・`kaji pr`・`kaji run` がコードで行っている（`get_provider` と設定の読み込み）。skill の文は、その写しになっている
- workflow から実行したときの Step 0 は、渡された `provider_type`（常に `github`）を見るだけで、止まることがない
- 記録が残る 4 工程の `verdict.yaml` 329 件に、`ABORT` は 1 件もない（`PASS` 322、`RETRY` 7）

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。行数は参考で、目標にしない。

| 指標 | 変更前 | 変更後 |
|---|:---:|:---:|
| M1: provider を確かめる Step がある skill | 4 | 0 |
| M2: `provider_type`・`provider-type`・`provider mismatch` などの記述（行） | 39 | 0 |
| M3: provider の文面を固定するテスト（ケース） | 12 | 0 |

## ベースライン計測

`[worktree_dir]` で実行する。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
F=$(printf '.claude/skills/%s/SKILL.md ' kaji-i-pr kaji-review kaji-pr-fix kaji-pr-verify)
cat $F | grep -c '^### Step 0: provider check'                                                    # M1: 4
cat $F | grep -ciE 'provider[_-]type|provider mismatch|provider check|provider is not|forge providers'  # M2: 39
source .venv/bin/activate
pytest -q --collect-only tests/test_skill_provider_guard.py | grep -cE 'step0|provider_type'      # M3: 12
wc -l $F                                                                                          # 参考: 257 / 305 / 258 / 315
```

変えるのは手順書とテストで、`kaji_harness/` は変えない。循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（`kaji` の CLI と終了コード、verdict の値、workflow YAML、起動の引数、PR のコメントの形）。

### 入力

- 4 つの skill の引数と、使うコンテキスト変数は同じ。`kaji-i-pr` の変数の表から、使わなくなる `provider_type` の行だけを消す
- harness は `provider_type` を渡し続ける。利用者が作った skill が使っている可能性があり、この Issue の範囲でもない

### 出力

- 正しく設定したリポジトリ: 何も変わらない
- `[provider]` の不備があるリポジトリで手で実行したとき: 今と同じく `ABORT`。`evidence` が、固定の文から、失敗したコマンドの stderr に変わる。`type` の値の誤りや `repo` の不足は、今より具体的に分かる

### 使用例

`[provider]` がないリポジトリで `/kaji-pr-fix 123` を実行したとき:

```text
$ kaji issue resolve-pr 123        # Step 1。終了コード 2。gh は呼ばれない
Error: [provider] section is required in .kaji/config.toml.

You must add the following to your .kaji/config.toml:
    [provider]
    type = "github"
    ...
→ status: ABORT、evidence に上の stderr、suggestion に直し方
```

## 制約・前提条件

- 混ぜないもの: 扱う PR の決め方（#816）、workflow の `requires_provider` の検査、`review-poll` の検査（`kaji-review-poll` の `provider mismatch` は、実際に動くコードの説明なので残す）、`kaji-series-create` の確認
- Step の番号は詰めない。テストと、skill の中の記述が、Step 1 以降を番号で指している
- `kaji config output-language` と `kaji config design-dir` は、`[provider]` がなくても成功する。止める役割を、これらに期待しない
- skill は配布物なので英語で書き、Issue 番号や経緯を書かない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-{i-pr,review,pr-fix,pr-verify}/SKILL.md` | 「方針」1・2 |
| `docs/dev/development_workflow.md`・`.ja.md` | 「方針」3 |
| `docs/reference/configuration.md`・`.ja.md` | 「方針」3 |
| `tests/test_skill_provider_guard.py`、`test_skill_pr_target.py`、`test_skill_pr_review.py`、`test_skill_verify_gate.py`、`test_skill_fix_contract.py`、`test_dispatcher.py` | 「テスト戦略」 |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` に 1 項目 |

## 方針

英語の文は案で、意味が同じなら実装で整えてよい。

### 1. Step 0 と、それを指す記述を消す

| skill | 消すもの |
|---|---|
| 4 つとも | `### Step 0: provider check` の節の全体 |
| `kaji-i-pr` | 変数の表の `provider_type` の行、`ABORT` の条件の「provider mismatch in Step 0」 |
| `kaji-review`・`kaji-pr-verify` | `ABORT` の条件の「provider mismatch in Step 0」 |
| `kaji-pr-fix` | `ABORT` の行「The provider is not `github` (Step 0)」 |

### 2. 消した後に、どこで止まるか

手で実行したときの、最初の `kaji issue` の読み取りと、最初の書き込みの順は次のとおり。

| skill | 最初の読み取り | 失敗したときの扱い | 最初の書き込み |
|---|---|---|---|
| `kaji-review` | Step 1 `kaji issue resolve-pr` | `ABORT`、stderr を evidence に（**今の Step 1 にある**） | Step 6 の投稿 |
| `kaji-pr-fix` | 同上 | 同上 | Step 4 の commit と push |
| `kaji-pr-verify` | 同上 | 同上 | Step 3.5 の thread の解決 |
| `kaji-i-pr` | Step 1 の `kaji issue view`（`worktree-resolve.md`） | **書かれていない** | `false` の経路では Step 2 の commit、それ以外は Step 4 の push |

`kaji-i-pr` だけは、Step 1 の失敗の扱いがない。Step 4 の `kaji issue create-pr` も push の前に終了コード 2 で止まり、`ABORT` にする行があるので、push には至らない。
ただし `false` の経路（docs・dev-small）では、その前に commit と `git absorb` がある。今は Step 0 がその前で止めているので、同じ位置で止まるように、Step 1 に 1 文を加える。

```markdown
If `kaji issue view` fails, return `ABORT` with its stderr in the evidence and how to fix it in the `suggestion`.
```

`ABORT` の条件は「The Issue body cannot be read (Step 1) / the `ABORT` rows of Step 4」にする。

- provider に限らない、読み取りの失敗の扱いで、ほかの 3 つの skill の Step 1 には既にある。Issue の「4 つの skill に同じ文を新しく書き足さない」に反しない
- `worktree-resolve.md` に書く案は採らない。19 の skill のファイルが参照していて、対象の外の動作に関わる

workflow から実行したときは、`kaji run` が workflow を読む前に同じ検証を行い、終了コード 2 で止まる。skill には届かない。

### 3. 文書

- `development_workflow`（日英）の「workflow 起動時の provider 整合 fail-fast」の末尾 2 行を、次の内容に置き換える
  - `[provider]` がないときや不正なときは、`kaji run` が workflow を読む前に exit 2 で止まる
  - skill を手で実行したときは、`kaji issue`・`kaji pr` が同じ検証を行い、GitHub に触れずに、直し方を示して exit 2 で止まる
  - PR の工程の 4 つの skill は、最初の書き込みと push の前にこれらのコマンドで読み取り、失敗したら `ABORT` にする。skill の中では provider を確かめない
- `configuration`（日英）の `kaji config provider-type` の説明から、4 つの skill が fallback に使うという記述を消す。`kaji-series-create` の記述は残す（Issue の完了条件には挙がっていないが、同じ変更で誤りになる）

### 4. 順序

1. `test_dispatcher.py` に不足しているテストを足し、変更の前に通ることを確かめる
2. 4 つの skill を直し、文面を固定しているテストを直す
3. 文書と CHANGELOG を直す

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| provider の確認をなくす | 4 つの skill の Step 0 を消す | Issue「重要判断」（保守者の委任、#710 のコメント。なくすこと自体は AI の仮定で、後から戻せる）。確かめる場所: review-design、merge 後の実案件 3 件 | 消す行を「方針」1 で特定した |
| 不備のときの扱い | 最初の `kaji issue`・`kaji pr` の読み取りの失敗で `ABORT` | Issue「方針」 | 「方針」2 の表で、skill ごとに読み取りと書き込みの順を確かめた |
| `kaji-i-pr` の Step 1 に 1 文を足す | 読み取りの失敗を `ABORT` にする | AI の仮定。根拠: この skill だけ扱いがなく、`false` の経路では commit が先に起きうる。確かめる場所: review-design、review-code | provider に限らない文にした |
| 残すテストの置き場所 | 変数名のテストを `test_skill_pr_target.py` に移し、`test_skill_provider_guard.py` を消す | AI の仮定。根拠: 残る内容がファイル名と合わない（`testing-convention.md` の命名の決まり）。移す先は、同じ変数の使い方を確かめている。確かめる場所: review-code | 3 ケースとも残す |
| `provider_type` の受け渡し | harness は変えない | AI の仮定。根拠: Issue の「公開インターフェース: 変更なし」。確かめる場所: review-code | — |

未決の、後から変えにくい判断はない。

## テスト戦略

### 変更タイプ

手順書（skill）と文書、テストの変更。実行時のコードは変えない。

### 今あるテストで足りるかの確認

「GitHub に触れずに終了コード 2 で止まる」ことの、今のテストの範囲:

| 状態 | `kaji issue` | `kaji pr` |
|---|---|---|
| `[provider]` がない | `test_dispatcher.py::test_no_provider_section_fails_fast_exit_2`（`view`、`gh` を呼ばないことも確認） | **なし** |
| `github` 以外の値 | 同 `test_invalid_provider_type_yields_exit_2_not_silent_fallback`（同上） | `local` だけ（`test_local_provider_removal.py`、`test_provider_guard_large_local.py`）。`gh` を呼ばないことは**確かめていない** |

`kaji pr` の分が足りない。また、3 つの skill が最初に使う `kaji issue resolve-pr` のテストもない。Step 0 をなくすと、この動作が唯一の守りになるので、恒久テストを足す。

### Small テスト

- 足さない。設定の値の検証（`test_dispatcher.py` の `TestProviderConfigParsing`、`TestGetProviderRouting`）は今あるもので足り、変えるロジックがない

### Medium テスト

- **追加**（`test_dispatcher.py`）: `[provider]` がない / 知らない値 × `issue resolve-pr` / `pr view` の 4 ケース。`main()` から実行し、終了コードが 2、`subprocess.run` を呼ばない、stderr に直し方がある、の 3 点を確かめる
  - 今の実装で 4 ケースとも通ることと、正しい設定なら同じ 2 つのコマンドが `subprocess.run` に届くこと（呼ばない、という確認が空振りでないこと）を、作業用の複製で確かめた
- **削除**（`test_skill_provider_guard.py`）: Step 0 の文面を固定する 4 つのテスト（12 ケース）
- **移動**: 変数名のテスト（3 ケース）
- **更新**: Step 0 を前提にしている次の箇所

  | テスト | 直すところ |
  |---|---|
  | `test_skill_pr_review.py::test_status_lists_every_condition` | 「provider mismatch」を外す |
  | `test_skill_verify_gate.py::test_pr_verify_status_covers_the_gate_and_the_versions` | 同上 |
  | `test_skill_fix_contract.py::test_pr_fix_lists_every_reason_for_abort` | 「provider」を外し、件数を 6 から 5 にする |
  | `test_skill_pr_review.py::test_the_skill_is_only_for_the_first_review` | 冒頭の範囲の終わりを `### Step 0` から `### Step 1` にする。**直さなくても落ちない**（終わりが見つからないと全文を見る）ので、見落とすと検査が緩む |

  複製で Step 0 を消し、Small と Medium の全体を前後で比べた。新しく落ちるのは、上の 12 ケースと、表の初めの 3 つだけだった。

「provider の確認が書かれていないこと」を固定するテストは足さない。戻っても動作は壊れず、M1・M2 の計測で足りる。
`kaji-i-pr` に足す 1 文も、文面を固定しない。push の前に止まることは、`create-pr` を含む `kaji issue` の入口の検証が守っている。

### Large テスト

- 足さない。実際のプロセスで動かす確認は `test_provider_guard_large_local.py` にあり、4 つの skill の変更で動きは変わらない。GitHub との通信は、起きないことが期待値である

### 変更固有の検証

- M1〜M3 の計測
- 偽の `gh` を PATH に置き、`[provider]` がない / `type = "other"` / `repo` がない の 3 通りで、4 つの skill が使う `issue view`・`issue resolve-pr`・`issue list`・`issue create-pr`・`pr view` を実行する。設計時の結果: 15 通りすべてで終了コード 2、stderr に原因、`gh` の呼び出しは 0 回
- 正しい設定で変わらないこと: 4 つの `SKILL.md` の差分が、「方針」1 と 2 の行だけであることを確かめる
- `make verify-docs` と `make check`

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | なし | 新しい技術の選択がない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない。provider の確認を skill が担うという記述はない |
| docs/dev/ | あり | `development_workflow.md`・`.ja.md`（「方針」3） |
| docs/reference/ | あり | `configuration.md`・`.ja.md`（「方針」3） |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | なし | 規約は変わらない |
| CHANGELOG.md | あり | 配布する skill が変わる |

新しい恒久文書は作らない。

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| `kaji issue` の入口 | `kaji_harness/commands/issue.py` `_handle_issue` | サブコマンドに分かれる前に、設定の読み込みと `get_provider` を行い、失敗すると `EXIT_INVALID_INPUT`（2）を返す。`view`・`resolve-pr`・`create-pr` のすべてに効く |
| `kaji pr` の入口 | `kaji_harness/commands/pr.py` `_handle_pr` | 同じ検証を、`gh` を呼ぶ前に行う |
| provider の検証 | `kaji_harness/providers/__init__.py` `get_provider`、`kaji_harness/config.py`（`provider.type must be 'github'`） | 「[provider] section is required in .kaji/config.toml. … You must add the following」。直し方が stderr に出る |
| `kaji run` の検証 | `kaji_harness/commands/run.py` `cmd_run`（Phase 3-e § 1.5 の注記） | 「provider config を runner 起動前に validate し … exit 2 で正規化する。`kaji issue` / `kaji pr` と契約を統一」 |
| 3 つの skill の Step 1 | `.claude/skills/kaji-review/SKILL.md`、`kaji-pr-fix`、`kaji-pr-verify` | "If the command fails, return `ABORT` with its stderr in `evidence`." |
| `kaji-i-pr` の Step 4 | `.claude/skills/kaji-i-pr/SKILL.md` | "No JSON, with exit code 2 … `ABORT`. An argument or the config is wrong, and nothing was written." |
| provider をなくした変更 | https://github.com/apokamo/kaji/issues/191 、 https://github.com/apokamo/kaji/issues/448 | GitLab とローカルの provider の撤去。どちらも close 済み |
| 進め方と委任 | https://github.com/apokamo/kaji/issues/710#issuecomment-8112799497 | 「複数の skill に共通する文」を対象に含め、起票から実施までを続けて進める |
| 方針の確認 | #815 のコメント「方針の確認」の #817 の行 | 「『最初に実行するコマンドが止める』は誤り。`kaji config output-language` は止まらない」。`kaji issue`・`kaji pr` の読み取りを守りにする根拠 |
| テストの規約 | `docs/dev/testing-convention.md` | 恒久テストを足す条件（利用者に影響する動作を守り続ける、今の検査で見つけられない）と、ファイルの命名 |

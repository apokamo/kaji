# [設計] workflow を流す前に方針を独立したセッションと最終確認する skill（`/kaji-issue-policy-check`）

Issue: #768

## 概要

Issue で決めた方針を、Herdr の隣の pane で起動した新しいセッションのレビュー役と最大 3 回往復して確かめ、合意した内容を Issue に残し、起動してよいかを報告する skill を追加する。人が必要なときだけ呼ぶ。

## 背景・目的

- 保守者として、方針に選択肢がある Issue や後から変えにくい Issue を流す前に、作成者の思い込みを引き継がない目で方針を確かめたい。workflow の途中で方針の問題が見つかって止まることを減らすためである。
- 1 つのモデルしか使えない環境の利用者として、同じ種類の agent の別セッションで同じ確認をしたい。

手作業で 3 件行った確認（#754 と #752、#760、#767）を手順にする。#767 では必須の指摘 3 件が起動前に見つかった。#760 では、指摘を受けて足した条件が一因で設計レビューが収束しなかった。そのため、設計で決めれば足りる指摘を完了条件に足さないことも手順に含める。

### 代替案と不採用の理由

| 代替案 | 不採用の理由 |
|---|---|
| `kaji-issue-review-ready` に観点を足す | 必須の工程で毎回方針を再検討することになる。判定の変更はスコープ外 |
| `/kaji-grill-me`・`/show-and-grill` で代える | 人に聞いて決める工程で、決めた方針を別の目で疑う役がいない |
| workflow の step にする | 作成者が文脈を持ったまま反論と修正をする形にならない（Issue の重要判断） |
| 作成者のセッションからサブエージェントを使う | 人が agent の種類を選べない。pane の間でやり取りするという保守者の指示とも違う |

## インターフェース

### 入力

```text
/kaji-issue-policy-check <issue_id> [レビュー役の指定]
```

| 引数 | 必須 | 内容 |
|---|---|---|
| `issue_id` | 必須 | 本文ができている open の Issue |
| レビュー役の指定 | 任意 | 自由な文で、agent の種類・モデル・effort を書く（例: `codex`、`claude opus effort high`）。種類の指定がなければ作成者と同じ種類。モデルと effort の指定がなければ、その CLI の既定に任せる |

前提: 作成者のセッションが Herdr の pane の中で動き、人が問いに答えられること。

### 出力

| 出力 | 内容 |
|---|---|
| 端末の報告 | 結論（「起動してよい」「直してから」「見直す」のどれか）、残った論点、往復の回数、反映した先 |
| Issue の本文 | 合意した内容。変更がなければ編集しない |
| Issue のコメント 1 件 | レビュー役の種類とモデル、結論、指摘の採否、設計への申し送り、残った論点。`kaji-verdict` マーカーは付けない |

workflow は起動しない。結論が「起動してよい」でも、起動のコマンドを案内するだけにする。

### 使用例

```text
/kaji-issue-policy-check 768
/kaji-issue-policy-check 768 codex
/kaji-issue-policy-check 768 claude opus effort high
```

### エラー

次の場合は **Issue を変更せずに止まり**、理由を表示する。結論は出さない。

| 状況 | 見つけ方 |
|---|---|
| Herdr の外、または pane ID が古い | `HERDR_ENV` が `1` でない、`HERDR_PANE_ID` が空、`herdr pane get "$HERDR_PANE_ID"` が失敗 |
| Issue を取得できない、open でない、すでに着手済み（本文に `> **Worktree**:` の NOTE がある） | `kaji issue view` |
| 指定された種類の agent を読み取り専用で起動する方法が分からない | その CLI の `--help` に該当する引数がない |
| レビュー役を起動できない、または確認画面で止まった | `herdr agent start` が 0 以外、`agent_not_ready`、状態が `blocked` |
| 返答を取れない | 待機の上限を過ぎた、またはこの回の開始と終了の目印がそろわない |

書き込みの段階の失敗（本文が他の人に変更されていた、GitHub の一時的な失敗）は、失敗した操作と、反映前の下書きのパスを示して止まる。

## 制約・前提条件

- 既存の workflow、`kaji-issue-review-ready` など既存の skill の判定、CLI は変えない。観点のチェックリスト、専用の判定マーカー、新しい CLI は作らない。
- skill の本文は英語で書く。成果物は `_shared/output-language.md` に従う。
- skill の文書は、GitHub CLI の `issue`・`pr`・`api` の呼び出しを書かない（`tests/test_skill_migration.py`）。`kaji issue` を使う。
- Herdr の操作は `herdr --skill` の説明に従う。手順がこの skill と違うときは厳しい方に合わせる。
- 一時ファイルは `_shared/skill-tmp-resolve.md` の場所に置く。

### 使い捨ての pane で確かめた事実

2026-12-26、Herdr 0.9.5、Claude Code 2.1.358、codex-cli 0.180.0。確認用の pane とブランチは片付けた。

| 確かめたこと | 結果 |
|---|---|
| Claude Code の返答を `agent read --source recent-unwrapped --lines 1500` で読む（利用者の設定は `"tui": "fullscreen"`） | **exit 0 のまま欠けることがある**。同じ会話が、高さ 36 行の pane では 2 回分すべて、17 行では画面に見える範囲だけになった。74 行の pane では、全部取れたときと、拡大表示で欠けたときがあった。境目の条件は特定していない |
| `--settings '{"tui":"default"}'` で起動した Claude Code | 高さ 17 行の pane でも、2 回分の返答（150 行と 60 行）をすべて取れた |
| Codex | 高さ 38 行の pane で、2 回分をすべて取れた |
| 目印の行 | 依頼をファイルに書き、プロンプトではそのパスだけを渡すと、目印は返答の側に出る。欠けたときは開始の目印がないことで分かった |
| Codex の `--sandbox read-only --ask-for-approval never` | ファイルの作成、`git diff --output=…`、`git branch <名前>`、編集ツールは、読み取り専用のファイルシステムとして拒否。`git log` は成功。GitHub への接続は失敗 |
| Codex の sandbox の外のツール | 上の引数だけでは、GitHub のコネクタ（`codex_apps`）と、worktree を作る組み込みのツール（`codex_tui` の `create_worktree`）が残る。§ 方針 2 の引数をすべて付けると、GitHub・worktree・ファイルを変えられるツールはなくなった |
| Claude Code で Bash を許可の一覧に絞る方法 | 採用しない。`git diff --output=<file>` のように、読み取り用のコマンドにも書き込む引数がある |
| Claude Code の `--restricted --strict-mcp-config --tools "Read,Grep,Glob"` | 使えるツールは Read・Grep・Glob と、会話を終える `EndConversation` だけになった。Bash、編集、MCP は存在しない。読み取りと検索は成功。`AGENTS.md` は自動では読み込まれない |
| Claude Code と個人の許可ルール | `dontAsk` でも `.claude/settings.local.json` の `Bash(git branch *)` が効き、**確認中に実際にブランチが作られた**。同じファイルには `Bash(git push *)` もあった。`--restricted` は、利用者・project・local の設定ファイルを読まない |
| 同じ名前での 2 回目の `agent start` | `agent_name_taken` で失敗する |
| 作成者の agent の種類 | `herdr agent get "$HERDR_PANE_ID"` の `.result.agent.agent`（`claude`） |

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `.claude/skills/kaji-issue-policy-check/SKILL.md` | 新規。手順の全体。1 ファイルに収める |
| `.claude/skills/kaji-issue-policy-check/agents/openai.yaml` | 新規。`kaji-grill-me` と同じ形で `allow_implicit_invocation: false` |
| `.agents/skills/kaji-issue-policy-check` | 新規。正本への symlink |
| `kaji_harness/distribution/allowlist.toml` | `[skills.exclude]` の `herdr` に追加。`[forbidden]` には入れない（配るかは後で決めるため） |
| `tests/test_skill_kaji_prefix.py` | `.agents/skills` のリンクの集合を固定するテストの期待値に 1 件追加 |
| `AGENTS.md` | Development Skills の表に 1 行追加 |
| `docs/dev/workflow_guide.md`・`.ja.md` | 使う場面・使わない場面の節を追加 |
| `CHANGELOG.md` | `Added` に 1 項目 |

## 方針

### 1. 前提を確かめ、材料をそろえる

1. エラーの表の前提を確かめる。ここまでで満たさなければ止まる。
2. 本文とコメントを読み、参照先を調べ、`_shared/critical-decision-checklist.md` で人の判断・AI の仮定・未決の判断を分ける。
3. `[skill_tmp_dir]` に、取得した本文（`issue-original.md`）、編集用の下書き（`issue-draft.md`）、依頼文（`request-1.md`）を置く。

依頼文に書くのは次の内容だけにする。

- 役割: この方針を初めて見る独立したレビュー役として、方針を疑う
- 確かめること: 方針で目的を果たせるか、もっと簡単な案がないか。実物に照らす。どこまで深く見るかは任せる
- 材料: 下書きのパス、作成者が確かめた事実、人の判断と出典、調べる先。GitHub の関連する Issue / PR は、必要な部分を作成者が取得してファイルで渡す（レビュー役は GitHub に接続しない）。`git log` や差分など、コマンドが要る材料も同じように渡す（Claude Code のレビュー役はコマンドを実行できない）。repo の `AGENTS.md` のパスも書く。足りない材料は、返答で名前を挙げてもらう
- 区分: **必須**（このまま流すと目的を果たせない、前提の事実が違う、または後から変えにくい判断が未決）、**推奨**、**任意**。設計で決めれば足りるものは、必須にせず**設計への申し送り**とする
- 禁止: repo、git の状態、GitHub を変更しない
- 返答の形: 最初の行 `[policy-check <issue_id> round <n>]`、結論の案、番号付きの指摘（区分と根拠）、最後の行 `[end policy-check <issue_id> round <n>]`

議論の経緯、作成者が期待する結論、過去のレビューのコメントは入れない。

### 2. レビュー役を起動する

```bash
herdr pane split "$HERDR_PANE_ID" --direction right --cwd "$PWD" --no-focus   # 応答の pane ID だけを使う
herdr agent start policy-check-<issue_id> --kind <kind> --pane <pane> --timeout 60000 -- <読み取り専用の引数>
```

毎回新しい pane で新しいセッションを起動する。既存の pane や agent は、名前が似ていても使わない。これで、作成者の会話も前の Issue の会話も引き継がない。以後の操作の宛先は、名前ではなく応答の pane ID にする。名前が使用中なら、末尾に番号を足す。

| 種類 | 読み取り専用の引数 |
|---|---|
| `codex` | `--no-daemon --sandbox read-only --ask-for-approval never --disable apps --disable plugins -c 'mcp_servers.codex_tui={command="true",enabled=false}'` に、`codex mcp list` で有効な server ごとの `-c mcp_servers.<名前>.enabled=false` を足す |
| `claude` | `--restricted --strict-mcp-config --tools "Read,Grep,Glob" --add-dir "[skill_tmp_dir]" --settings '{"tui":"default"}' --permission-mode dontAsk` |
| その他 | その CLI の `--help` で、同じ効果（ファイル・git・GitHub を変えられるツールがない）の引数を探す。なければ止まる |

変更の禁止は、許可するコマンドを選ぶのではなく、**変更できるツールをセッションに持たせない**ことで保証する。

| 変更の対象 | `claude` | `codex` |
|---|---|---|
| repo のファイル | 編集ツールも Bash もない | sandbox が書き込みを拒否する |
| git の状態 | 同上 | sandbox が `.git` への書き込みを拒否する。worktree を作るツールは無効 |
| GitHub | 同上。MCP もない | sandbox から接続できない。コネクタと MCP は無効 |

`--add-dir` は、依頼文の置き場所が作業ディレクトリの外になる場合（worktree から呼んだときなど）にも読めるようにするためである。`--restricted` では、利用者の設定にあるモデルと effort も使われない（確認時は effort が high から medium になった）。変えたいときは人が指定する。CLI の更新で組み込みのツールが増えることには備えきれないので、依頼文の禁止も残す。

### 3. 往復する

```text
for n in 1..3:
    herdr agent prompt <pane> "Read <request-n.md> and do what it says." --wait --timeout 540000
    返答を agent read で取り出す（この回の開始と終了の目印がそろったものだけを使う）
    指摘ごとに、同意して issue-draft.md を直すか、理由を付けて反論する
    必須の指摘が残っていなければ終える
    n < 3 なら、変えた箇所と、指摘ごとの対応か反論を request-<n+1>.md に書く
```

- **待機の上限**: 時間切れでも送り直さない。`herdr agent wait <pane> --timeout 540000` を 1 回だけ足し、それでも終わらなければ返答を取れなかったとして止まる。
- **目印がそろわないとき**: 1 回だけ読み直す。それでもだめなら止まる。画面の断片から結論を推測しない。
- **必須の指摘が解消するとき**: レビュー役が次の回の返答で解消を認めるか取り下げたとき、または人が判断を示したときだけである。作成者が直しただけ、反論しただけでは解消しない。このため、1 回目に必須の指摘があれば 2 回目に進み、3 回目の後の修正だけでは「起動してよい」にならない。
- **推奨と任意の指摘**: 作成者が採否を決めて終わりにし、そのためだけに往復を増やさない。
- **設計で決めれば足りる指摘**: 完了条件に足さず、申し送りに分ける。レビュー役が必須としたものを申し送りに移すときは、反論として次の回で確かめる。
- **人に聞くもの**: 人の判断を変える指摘と、後から変えにくい未決の判断。レビュー役と作成者が合意していても、下書きに反映する前に人に聞く。答えは人の判断として、出典と一緒に下書きへ書く。答えがなければ反映せず、残った論点にする。

### 4. 結論を決める

| 結論 | 条件 |
|---|---|
| 起動してよい | 未解消の必須の指摘がなく、人の答えを待つ判断もない |
| 直してから | 未解消の必須の指摘か、答えを待つ判断が残るが、方針の大枠は保てる |
| 見直す | 未解消の必須の指摘が、方針では目的を果たせないこと、またはより簡単な案に置き換えるべきことを示している |

### 5. Issue に反映する

往復の途中では GitHub に書かない。結論が決まった後に、次の順で行う。

1. 本文を取得し直し、`issue-original.md` と比べる。違っていれば上書きせずに止まり、差を人に示す。
2. 下書きに変更があれば `kaji issue edit <issue_id> --commit --body-file` で反映する。人に聞いて答えのない部分は含めない。
3. `kaji issue comment <issue_id> --commit --body-file` でコメントを 1 件投稿する。
4. 自分が作った pane を閉じ、結論を報告する。次の案内は `kaji run`（最初の step が `review-ready`）とし、起動はしない。

「直してから」「見直す」でも、合意できた部分と記録は同じ手順で残す。返答を取れずに止まったときは pane を閉じず、pane ID を報告して人が画面で確かめられるようにする。

### 6. 使う場面の説明

`AGENTS.md` の表には、`Human interview` の行の次に「方針の最終確認（任意・明示起動）」の行を足す。`workflow_guide` の節には次を書く。

- 使う: 方針に選択肢がある Issue、後から変えにくい変更を含む Issue、複数の工程や skill にまたがる Issue
- 使わない: typo やリンクの修正、方針が 1 つに決まる小さな修正、着手済みの Issue
- 位置: `kaji-issue-create` →（`/kaji-grill-me` か `/show-and-grill`）→（`/kaji-issue-policy-check`）→ workflow（`review-ready` から）
- 違い: grill は人に聞いて決める。`review-ready` は本文が着手できる内容かを見る。この skill は決めた方針の妥当性を疑う

`docs/dev/workflow_overview.md` には書かない。配布される文書なので、配らない skill を案内することになるためである。`kaji-issue-create` の案内に足さないのも同じ理由による。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で具体化したこと |
|---|---|---|---|
| 形 | skill。pane の間で短く往復する | Issue「重要判断」: 形は保守者の指示（2026-12-26）、workflow にしないのは AI の提案 | `pane split` → `agent start` → `agent prompt --wait` → `agent read` |
| 位置付け | workflow を流す前の方針の最終確認 | 同: 保守者の指示 | 着手済み（Worktree の NOTE がある）なら止まる。後半は AI の仮定（作業中の本文の変更を避けるため）。review-design で確かめる |
| 独立性 | 独立したセッションならよい | 同: 保守者の指示 | 毎回新しい pane とセッションを使う |
| レビュー役の決め方 | 人の指定か、作成者と同じ種類 | 同: AI の仮定 | 種類は `herdr agent get` で読む。モデルと effort は指定がなければ CLI の既定 |
| 任意の工程、上限 3 回、配布しない | 本文のとおり | 同: AI の仮定 | `[skills.exclude]` の `herdr` に分類する |
| 仕様の細かさ | 過剰にしない | 同: 保守者の指示。方法は AI の仮定 | 1 ファイルの `SKILL.md`。観点の一覧は持たず、確かめること 2 つと区分だけを渡す |
| 後から変えにくい判断の扱い | 人に聞く | 完了条件、Issue コメント「着手前の方針の相談」 | レビュー役と合意していても、反映の前に聞く |
| 変更させない方法 | 変更できるツールを持たせずに起動し、依頼文でも禁止する | AI の仮定。根拠は上の実測。review-code と実装時の動作確認で確かめる | 種類ごとの引数の表と、変更の対象ごとの根拠の表。引数が分からない種類では止まる |
| GitHub の材料の渡し方 | 作成者が取得してファイルで渡す | AI の仮定。どちらのレビュー役も GitHub に接続できないため。review-design で確かめる | コマンドの出力が要る材料も同じ方法で渡す |
| 必須の指摘が解消する条件 | レビュー役が認めるか、人が判断を示す | 完了条件「未解消の必須の指摘が残れば『起動してよい』とはせず」の具体化（AI の仮定）。review-design で確かめる | 作成者だけでは解消にできない |
| pane の片付け | 正常に終えたら閉じ、返答を取れなければ残す | AI の仮定（後から変えられる）。review-code で確かめる | 閉じるのは自分が作った pane だけ |

未決の、後から変えにくい判断: なし。公開 CLI、保存形式、既存の workflow は変えず、配布もしないため、直すときは skill の文書を変えれば足りる。

## テスト戦略

### 変更タイプ

skill の文書・docs・配布の分類の変更（docs-only と metadata-only に相当）。実行時のコードは変えない。

### 変更固有の検証

| 確かめること | 方法 |
|---|---|
| 配布の分類、英語で書かれていること、一時ファイルの場所、呼び出しの表記、symlink | `make check`（既存のテスト） |
| docs のリンク | `make verify-docs` |
| 配布物に含まれないこと | `make verify-packaging` |
| 実際に往復できること | 下の動作確認 |
| 使えないとき、着手済みのときに Issue を変更しないこと | #768 を対象に呼び、着手済みとして止まることを確かめる。`HERDR_ENV` を外した環境と、存在しない `HERDR_PANE_ID` で、`SKILL.md` の前提確認のコマンドが失敗することを確かめる。GitHub への書き込みが最後の節にしかないことを読んで確かめる |

動作確認は、実装した `SKILL.md` に沿って、**着手していない open の Issue** を対象に行う。#768 は本文に Worktree の NOTE があり、前提確認で止まるため、正常な経路の対象にはしない。

- **対象**: #770。同じ series で #768 の次に流す Issue なので、#768 の実装中は着手されない（`.kaji/series/rw-767-770-2612252007.yaml` は `strategy: sequential`。2026-12-26 の時点で open、NOTE なし）。実装時に前提を満たさなければ、前提を満たす別の open の Issue を選ぶ。1 件もなければ、未実施と報告する
- **範囲**: 前提の確認、レビュー役の起動、2 回の往復、目印による取り出し、下書きとコメントの文面の作成、pane の片付けまで。**手順 5 の `kaji issue edit` と `kaji issue comment` は実行しない**。対象の Issue は読むだけである
- **回数**: `claude` と `codex` で 1 回ずつ。1 回目の返答に必須の指摘がなくても、続けて取り出せるかを見るために 2 回目を送る
- **合格の条件**: 2 回とも目印のそろった返答を取り出せる。レビュー役が答えた使えるツールに、ファイル・git・GitHub を変えられるものがない。前後で repo の `git status`・ブランチ・worktree の一覧と、対象の Issue の `updatedAt` が変わらない。作った pane だけが閉じる。指摘の内容や結論は条件にしない

### 長時間 acceptance の配置

動作確認は外部の agent を使うため、`implement`（timeout T = 6000 秒）に収まることを示す（方式 (a)）。

| 項目 | 秒 |
|---|---|
| 実装と失敗の修正 | 1500 |
| 動作確認以外の検証（`make check` などの上限の見込み） | 1200 |
| 動作確認: 上限 3 回（種類ごとに 1 回と、やり直し 1 回）× 1 回 600 | 1800 |
| 報告、commit、verdict の保存 | 300 |
| 予備 R = `min(max(300, 0.1T), 0.25T)` | 600 |
| 合計 | 5400 ≤ 6000 |

1 回 600 秒は、手作業での 1 件あたりの応答時間が合計 3〜4 分だったことに余裕を足した見込みである。600 秒で打ち切る。Herdr の外で実装が動いて動作確認ができない場合は、未実施と報告し、確かめたことにしない。

### 恒久テストを追加しない理由

既存のテストの期待値を 1 件更新するだけで、新しいテストは足さない。

1. 独自のロジックの追加がない。変わるのは文書、symlink、分類の 1 行である。
2. 想定される不具合のうち機械で分かるもの（未分類の skill、壊れたリンク、日本語の混入、`/tmp` の直書き、symlink の欠落）は、既存のテストが見つける。
3. 手順の文言を固定するテストは、往復が正しく動くかを示さない。agent の応答を合格条件にするテストは結果が安定せず、Issue の申し送りでも除いている。
4. 残る危険は Herdr や agent の CLI の変更で手順が動かなくなることで、目印がそろわなければ結論を出さずに止まる。実案件 3 件の振り返りでも確かめる。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術選定がない |
| docs/ARCHITECTURE.md | なし | 構成は変わらない |
| docs/dev/ | あり | `workflow_guide.md`・`.ja.md` に節を追加。`distribution.md` は、既存の `herdr` の区分を使うので変更なし |
| docs/reference/ | なし | API と規約は変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| AGENTS.md | あり | Development Skills の表に 1 行追加 |
| CHANGELOG.md | あり | `Added` に、配布物には含まれないことと合わせて書く |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #768 の本文とコメント | https://github.com/apokamo/kaji/issues/768 | 完了条件、重要判断、設計への申し送り |
| Herdr の公式説明 | `herdr --skill`（0.9.5） | "A successful `agent start` returns only after Herdr detects the expected agent in the same pane and considers it ready"、"A timeout or stalled response does not prove the prompt was never delivered; do not blindly submit it again"、"Alternate-screen rows do not enter ordinary host scrollback" |
| Codex CLI のオプション | `codex --help`・`codex mcp list`・`codex features list`（0.180.0） | `--sandbox read-only`、`--ask-for-approval`、`--no-daemon`、`--disable <FEATURE>`、`-c <key=value>` |
| Claude Code のオプション | `claude --help`（2.1.358） | `--restricted`: "removes the built-in tools that run commands or code … and WebFetch unless --tools names them, and ignores user, project and local settings files"。`--strict-mcp-config`: "Only use built-in MCP servers and those from --mcp-config"。`--tools`・`--add-dir`・`--settings` |
| Claude Code の権限の規則 | https://code.claude.com/docs/en/permissions#notes-on-specific-tools | 末尾の `*` は任意の引数に一致する（レビューの指摘 1） |
| Git のファイル出力 | https://git-scm.com/docs/git-diff | `--output=<file>`: "Output to a specific file instead of stdout." |
| 手作業のレビューの記録 | https://github.com/apokamo/kaji/issues/760#issuecomment-8070650938 、 https://github.com/apokamo/kaji/issues/767#issuecomment-8073967379 | 指摘の区分と採否の表、申し送りを分ける書き方。どちらも 3 回で合意 |
| 設計レビューが収束しなかった記録 | https://github.com/apokamo/kaji/issues/760#issuecomment-8071268094 | 「退避の手順を足すたびに、その手順が失敗する場合が次の指摘になっています」 |
| 人の判断の区分 | `.claude/skills/_shared/critical-decision-checklist.md` | "The AI does not fill it in"（未決の後から変えにくい判断） |
| 近い skill | `.claude/skills/kaji-grill-me/SKILL.md`、`.claude/skills/kaji-herdr-kaji-launch/SKILL.md` | 明示起動の書き方、pane を使う前の確認 |
| 配布の規約 | `docs/dev/distribution.md`、`kaji_harness/distribution/allowlist.toml` | すべての skill を `include` か、1 つの除外区分に入れる。`workflow_overview.md` は `bundle`、`workflow_guide.md` は `reference` |
| リンクの集合のテスト | `tests/test_skill_kaji_prefix.py`（`test_codex_link_set_is_unchanged_one_to_one`） | `.agents/skills` の集合を完全一致で比べる |
| テスト規約 | `docs/dev/testing-convention.md` | 恒久テストを足さない場合の 4 条件 |

# GitHub Mode CLI Guide

Language: [English](github-mode.md) | 日本語

`kaji` を `provider.type = "github"` で運用するためのセットアップ / 運用 / 前提
ガイド。GitHub mode 固有の前提・設定・命名規約・トラブルシュートを 1 ファイルで
提供する。

## いつ使うか

- GitHub 上の repo（`github.com/<owner>/<name>`）を kaji の primary forge として運用する場合

> ⚠️ **auto-close keyword 注意**: GitHub は `Closes #<N>` / `Fixes #<N>` /
> `Resolves #<N>` 等を auto-close keyword として解釈する。経路は **2 つある**:
> **PR description** に書くと PR↔Issue が linked PR として紐付き merge 時に close
> され、**commit message** に書くとその commit が default branch に到達した時点で
> close される
> （公式: [Closing issues using keywords](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)）。
>
> 本リポジトリ（apokamo/kaji）はリポジトリ設定
> **Auto-close issues with merged linked pull requests**（Settings → General →
> Features → Issues）を無効化している。この設定が抑止するのは **linked PR 経由の
> 経路のみ** であり、commit message 経由の経路をカバーする保証はない。その前提で
> `/kaji-i-pr` は PR description に live closing keyword を **1 行だけ**生成する
> （PR↔Issue の紐付けを自動化できる唯一の手段のため）。commit body（merge commit
> message を含む）と、PR description のそれ以外の箇所では引き続き closing keyword
> を書かない。issue の close は `/kaji-issue-close` で明示的に行う。
>
> 当該設定を無効化していないリポジトリで kaji を運用する場合は、PR description に
> ついても従来どおり回避規約を適用すること。規約の正本は
> [docs/dev/shared_skill_rules.md § auto close keyword 回避](../dev/shared_skill_rules.ja.md#auto-close-keyword-回避)
> を参照。

## 1. 前提

### 1.1 必須ツール

| ツール | 役割 | 備考 |
|--------|------|------|
| `gh` | GitHub CLI（`kaji pr` / `kaji issue` の背後で起動） | PATH 上に必須、version >= 2.50.0 |
| `git` | 通常運用 | `git@github.com` への SSH push が前提 |

`gh` 未導入の場合、`provider.type='github'` 配下の
`kaji issue` / `kaji pr` は `'gh' CLI not found in PATH. ...` で始まるエラーで exit する
（後続の案内文は entry point ごとに異なる。例: passthrough 経路は
`Install GitHub CLI to use 'kaji issue' / 'kaji pr'.`）。

`GitHubProvider`（`provider.type='github'` 配下の `kaji issue` / `kaji run` が使用）は
これに加え `gh >= 2.50.0` を要求する。`stateReason` JSON field を読み取るためで、
`gh` はこれを v2.50.0 以降でのみサポートする。それ未満の `gh` では、業務 `gh`
コマンドを 1 つも実行する前に停止し、検出 version・必要 version・インストール URL
を含む actionable なエラーを返す（§ 3.5 参照）。`gh --version` の出力が解析できない
場合は検査を素通り（fail-open）するため、独自ビルドの `gh` を無条件に弾くことはない。

### 1.2 認証

`gh auth login` で対話的に認証する:

```bash
gh auth login
gh auth status            # → "Logged in to github.com as <user>"
```

CI / 無人スクリプトでは `GH_TOKEN` 環境変数で PAT を渡す。PAT の scope は **`repo`**
（Issue / PR の read/write を含む）が必須。

### 1.3 `.kaji/config.toml`

`provider.type = "github"` の最小設定:

```toml
# .kaji/config.toml （tracked）
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
# worktree_prefix = "kaji"          # 任意。既定値・実効挙動は設定リファレンス参照
# design_dir = "designs/issues"     # 任意。設計書 directory（未設定 = "draft/design"）。設定リファレンス参照

[execution]
default_timeout = 1800
# agent_runner = "headless"          # 任意。"headless"（既定） | "interactive_terminal"
# interactive_terminal_backend = "herdr"  # 任意。"herdr" のみ（既定）。"tmux" はエラー
# interactive_terminal_close_on_verdict = true   # 任意

[provider]
type = "github"

[provider.github]
repo = "<owner>/<name>"             # 例: "apokamo/kaji"
default_branch = "main"             # 既定 "main"
git_remote = "origin"               # 任意。既定 "origin"
```

`agent_runner = "interactive_terminal"` は Herdr pane 上で通常 `claude` / `codex` を起動する
runner backend。設定方法・CLI option・手動検証手順は
[Interactive Terminal Runner ガイド](./interactive-terminal-runner.md) を参照。

各 key の型 / 既定 / 検証規則の網羅的な仕様は
[設定リファレンス](../reference/configuration.md) を正本とする。GitHub mode で押さえる要点:

- `[provider.github].repo` は **`owner/name`** 形式。`https://` プレフィクスや `.git` サフィックスは付けない。`gh --repo <owner>/<name>` / `gh api repos/<owner>/<name>/...` に渡される
- `worktree_prefix` / `agent_runner` / `git_remote` の既定値・実効挙動は
  [設定リファレンス](../reference/configuration.md) の section / key 仕様を参照

### 1.4 `.github/labels.yml` の連動

kaji は GitHub project 直下の `.github/labels.yml` を label の正本として運用する（追加・削除手順は [GitHub ラベル運用](../dev/labels.md) 参照）。`kaji_harness/providers/_mappings.py` は `type:*` label から branch prefix への mapping を担う。`.github/labels.yml` を編集した場合は GitHub Actions の `labels-sync` workflow（`.github/workflows/labels-sync.yml`）で GitHub 側へ同期される。

## 2. `kaji issue` / `kaji pr` の挙動

`provider.type = "github"` 配下では `kaji issue` / `kaji pr` は skill 互換 contract で動作する。

- `kaji pr create` / `view` / `list` / `comment` / `review` / `merge` / `review-comments` / `reviews` / `reply-to-comment` / `resolve-thread` / `review-poll` は GitHub でも同じ呼び出し方が通る
- `kaji pr review-comments <pr>` / `kaji pr reviews <pr>` は全ページを取得し（`gh api --paginate --slurp`）、1 つの配列にまとめる。レビュー・inline comment が 30 件を超える PR でも全件を返す。途中のページで取得に失敗した場合は非 0 で終了し、何も出力しない
  - `--json <fields>` はその配列の各要素を指定したトップレベルの項目に kaji 内で絞る（`jq` は不要）。項目名は識別子（`id`）か二重引用符の文字列（`'"user.login"'`。トップレベルのキー名として扱う）
  - `--jq <expr>` はまとめた配列全体に（`--json` と併用した場合は絞った後の配列に）外部の `jq` コマンドで適用するため、`--jq` を指定する場合は `jq` が必要。`jq` が無ければ終了コード 3 で終了し、何も出力しない。出力は `gh --jq` と同じ形式（文字列は引用符なし、`null` は空行、それ以外は 1 行の JSON）
- `kaji pr resolve-thread <pr> --comment <comment_id>` は、インラインレビューコメント `<comment_id>`（`kaji pr review-comments` の REST `id`。`reply-to-comment --to` と同じ ID。スレッドの根コメントでも返信でもよい）が属するレビュースレッドを解決する。GraphQL の `reviewThreads` でスレッドを特定し（スレッドと各スレッドのコメントの全ページを辿る）、`resolveReviewThread` を呼ぶ。repo は `[provider.github] repo` を使い、`--repo` は受け付けない
  - **stdout**（成功時のみ）: `{"comment_id": "4432690863", "thread_id": "PRRT_...", "result": "resolved"}` のような JSON 1 行。`result` は `resolved`（今回解決した）か `already_resolved`
  - **冪等**: 解決済みのスレッドは mutation を送らず `already_resolved` で成功する
  - **終了コード**: 0 = 解決した / 解決済みだった。2 = `<pr>` / `--comment` が ASCII 10 進でない、またはコメントが PR のどのレビュースレッドにも無い（`Error: review comment <id> was not found in any review thread of PR #<pr> (<repo>).`）。3 = `gh` が無い、repo を特定できない、`gh api graphql` の失敗（gh の stderr に続けて `Error: GitHub GraphQL request failed (<phase>).`）、GraphQL 応答が想定外、`viewerCanResolve` が false、mutation でスレッドが解決にならなかった
  - unresolve コマンドは無い。スレッドを開き直すときは GitHub の UI か `unresolveReviewThread` mutation を使う
- `kaji pr merge` は `--squash` / `--rebase` flag を **kaji 側で silent に除去**し、常に `gh pr merge --merge` 固定で叩く（`--no-ff` only の merge 規約）
- `kaji pr review <pr> --approve` / `kaji pr review <pr> --request-changes` は self-PR (PR author == authenticated user) を検知すると `<!-- kaji-review: state=APPROVED -->` / `<!-- kaji-review: state=CHANGES_REQUESTED -->` marker 付き comment を Issue comments API に投稿することで review シグナルを表現し rc=0 を返す。`gh pr review --approve` / `--request-changes` は GitHub API が author の APPROVE / REQUEST_CHANGES event を `Can not approve your own pull request` / `Can not request changes on your own pull request` で 422 拒否するため、self-PR では skip される。非 self-PR では従来通り `gh pr review --approve` / `--request-changes` を委譲する。`--comment` / flag 無しは routing 段で `_github_pr_review` に分岐せず従来通り `gh pr review` へ passthrough
  - **`--request-changes` の body 必須契約（self / 非 self 一貫）**: GitHub REST API の `event=REQUEST_CHANGES` は body parameter を必須とするため、kaji 側で `--body` / `--body-file` 未指定または空白のみは subprocess 呼び出し前に `EXIT_INVALID_INPUT` (rc=2) で fail-fast する。`--approve` は GitHub API 側で body optional のため空 body を許容（既存挙動を維持）
  - **marker comment の観測経路の非対称性**: self-PR fallback で投稿された marker comment は Issue Comments API (`/repos/<repo>/issues/<N>/comments`) に書き込まれるため、`kaji pr view <pr> --comments` 経由では取得可能だが、`kaji pr reviews <pr>` (`/pulls/<N>/reviews`) には現れない。後続の `kaji-pr-fix` skill は `kaji pr view --json comments` で読むため、観測経路上は問題なし
- `kaji issue comment <id> --verdict-step <step> --verdict-status <STATUS>` は判定コメントに verdict マーカーを付与する（下記 § 2.1）
- `kaji issue start <id>` は決定論的な `kaji-issue-start` entry（`kaji_harness.scripts.issue_start`。workflow の `start` step が `exec_script` で起動するものと同じ）を実行する。main checkout で `<git_remote> <default_branch>` を fetch し、`FETCH_HEAD` と remote-tracking ref の一致を確認してから `--no-track` で worktree を作成（一致する既存 worktree は検証して再利用）し、`.venv` / `.kaji/config.local.toml` の symlink、Issue NOTE、`step=start status=PASS` 報告（1 回だけ）を行って verdict を出力する。想定内の失敗は `ABORT` verdict を出して exit 0、第 2 位置引数（廃止した `prefix`）は副作用なしの usage error（exit 2）。途中停止後の再実行は安全（Issue #569）
- `kaji issue edit <id>` は、空の本文を拒否する。スクリプトの途中の失敗で Issue 本文が消えるのを防ぐため（Issue #719）。`--body` / `-b` または `--body-file` / `-F`（標準入力の `-` を含む）で渡した本文が空、または空白と改行だけなら、`gh` を呼ばずに理由を stderr に出し、終了コード 2 で終わる。同じコマンドの `--title` や `--add-label` なども更新しない
  - **対処**: 今の本文を取得し直して、編集をやり直す
  - **意図して本文を空にする場合**: `gh issue edit <id> --body ""` を直接使う。`kaji issue edit` にはそのための option はない
  - **kaji が返すほかの終了コード**: 2 = `--body-file` を読めない。3 = `gh` がない、`gh` を起動できない、または OS の一時領域に書き込めない（名前付きパイプと `--attach` を併用したときだけ）。どの場合も Issue は更新しない
  - 空でない本文の編集と、本文を指定しない編集は、`gh issue edit` と同じように動く。途中で切れた本文や誤った内容の本文は検知しない
- `kaji issue set-pr-note <id> --pr <pr>` は、Issue 本文の先頭にある kaji の NOTE に `> **PR**: gh:<番号>` の行を書く。空行や改行コードも含めて、本文のほかの部分は変えない。`kaji issue create-pr` が行を書けなかったとき（§ 2.1.2）と、工程が扱う PR を指定するとき（§ 2.1.3）に使う（Issue #713）
  - **引数**: `<pr>` は `715`・`gh:715`・`#715`・PR の URL のいずれか。`--commit` は受け取るだけで何もしない
  - **行の位置**: Branch の行の直後（Branch の行がなければ NOTE の末尾）。番号が違う PR の行があれば、その行を置き換える。本文の先頭に kaji の NOTE がなければ、PR の行だけの NOTE を本文の前に加える
  - **stdout**: `{"issue": "713", "pr": "gh:715", "result": "added"}` のような JSON 1 行。失敗の理由は stderr に出す

    | `result` | 意味 | 終了コード |
    |---|---|---|
    | `added` / `updated` | 行を加えた / 置き換えた。GitHub 上の本文が意図どおりであることを確認した | 0 |
    | `unchanged` | 同じ番号の行がすでにある。更新は送っていない | 0 |
    | `not_updated` | 本文は元のまま（取得や更新の失敗、NOTE に PR の行が 2 つ以上ある場合など） | 3 |
    | `unconfirmed` | 更新を試みたが、本文を確認できない。Issue と編集履歴を確認する | 3 |

  - 引数や設定の誤りは終了コード 2 で、JSON を出さず、本文も更新しない。それ以外で JSON がない終わり方からは、本文を更新したかどうかを判断できない
  - 取得と更新の間に別の人が本文を編集すると、その編集を上書きすることがある
- `kaji issue resolve-pr <id>` は、PR を作った後の工程が扱う、開いた PR を出力する（下記 § 2.1.3）

### 2.2 複数 Issue の sequential series

複数 Issue を明示順で実行するときは tracked な `.kaji/series/<id>.yaml` を使う。本実行前に
validation と副作用のない dry-run を行う。

```bash
kaji validate-series .kaji/series/<id>.yaml
kaji run-series .kaji/series/<id>.yaml --dry-run
kaji run-series .kaji/series/<id>.yaml
```

各 member は既存の `kaji run` で実行される。child は PATH 上の `kaji` ではなく、動いている `run-series` と同じ
Python・同じ `kaji_harness` のソースで起動する（実行中の Python を特定できなければ、state を書く前に exit 3）。child の exit 0 と Issue の
`closed/completed` が揃った場合だけ次へ進む。停止・中断後は `--resume` を使う。定義 fingerprint
の変更や生存中の遺留 child は安全側に拒否する。実行 state と lock は
`<artifacts_dir>/_series/<id>/` に保存される。

`--resume` では、`failed` / `interrupted` の member を次のとおり扱う（#540）。

| member の Issue | 挙動 |
|-----------------|------|
| `completed` で closed（series の外で直した） | member を `completed`（`gate=closed_completed`）にして次へ進む |
| `not_planned` / `duplicate` で closed | series を止める（exit 1）: `member <issue> is already closed before its resumed run: mismatch:closed/<reason>` |
| open | member の最新の run に対し、`kaji recover --retry-failed-step` と同じ安全ゲート（[Failure Triage / Recovery](failure-recovery.ja.md)）を判定する。通れば、その run の失敗した step から再開する（`kaji run ... --from <step> --recovery-root ... --recovery-parent ... --recovery-trigger series_resume`）。ゲートで拒否すれば何も起動せず series を止め（exit 1）、`stop_reason` を `member <issue> resume refused by safety gate: gates=<name>[,<name>...]`（機械で読む形: `gates=(?P<gates>[a-z_]+(?:,[a-z_]+)*)$`）にする。stderr にも `retry-gate:` 行を出す |

Ctrl-C で止めた member は triage の cause が `user_interrupted` になるため、resume はそのゲートで止まる。
手でやり直すか、新しい series を作る。run が 1 件も無い failed member は `no_target_run` で止まる
（最初の step からはやり直さない）。series は各 member の起動前に launcher record を書き、child 自身の
記録ができる前でも `kaji status` が Issue を生存中と判定できるようにする。この記録・launch lock・起動直前の
`recovery.json` の記録を書けない場合は、member を起動せず status も変えずに exit 3 で止まる。
`--dry-run` と `validate-series` の出力と exit code は変えない。

`validate-series` と `--dry-run` は現在の plan の全 member workflow に対し、YAML schema、
workflow 内参照、skill metadata の完全 preflight を行う。通常実行も開始時に同じ preflight を
再実行し、過去の dry-run 結果には依存しない。invalid member が 1 件でもあれば member process、
series state、lock は作成されない。dry-run は workflow を読み取り・検証するが、Issue、artifact、
state、lock、member 実行には副作用を与えない。provider API も参照しない。ただし `--dry-run --resume` は、
Issue が既に closed の member は再開せず親 run のプロファイルも引き継がないため、再開しうる member の
Issue の状態を読み取りだけで参照する（Issue #612）。

`/kaji-series-create <issues...> --id <id>` は YAML 生成、validation、dry-run まで行って停止する。
標準外 variant は `--workflow <issue>=<path>` で member 単位に明示する。skill は Issue metadata
を read-only で参照し、Issue 更新や本実行は行わない。

### 2.1 `kaji issue comment` の verdict マーカー付与

`kaji issue comment` に `--verdict-step <step> --verdict-status <STATUS>` を渡すと、CLI が comment body の **1 行目**に決定的な HTML コメントマーカー `<!-- kaji-verdict: step=<step> status=<STATUS> -->` を付与してから投稿する（GitHub UI 上では HTML コメントとして不可視）。cross-skill 契約（BACK 再入の検出など。§ 2.1.1）を SKILL.md 散文ではなく CLI 層に置くための機構（ADR 008 決定 3）。

- **両フラグ同時必須**: 片方のみの指定は exit 2（stderr にエラー）。両方なしの従来呼び出しは一切変更しない（gh passthrough のまま）
- **語彙検証（fail-loud）**: `--verdict-step` は `^[a-z][a-z0-9_-]*$`、`--verdict-status` は `PASS` / `RETRY` / `ABORT` / `BACK` / `BACK_<UPPER>`（`BACK_[A-Z0-9_]+`）。不正値は exit 2 で gh を起動しない
- `--commit` は受理されるが github では silent に無視される
- 例: `kaji issue comment 261 --verdict-step review-code --verdict-status BACK --body-file - <<'EOF' ... EOF`

### 2.1.1 過去の判定を読む `kaji issue read-verdicts`

`kaji issue read-verdicts <issue_id> --for <step_id>` は、workflow の step が始めるときに読む過去の判定を、Issue コメントの verdict marker から選んで出力する。読み取り専用（Issue #720）。

- **`--for`** には、判定を書いた step ではなく、読む側の step を渡す。`review-ready`、`design`、`implement`、`doc-update`、`final-check`、`fix-ready`、`fix-design`、`fix-code`、`change`、`fix-change`、`review-change`、`verify-change`、`review` のどれか。それぞれが読む内容は [shared_skill_rules.ja.md](../dev/shared_skill_rules.ja.md#verdict-マーカー契約producer--consumer) を参照。
- **stdout**: 成功したときだけ、JSON を 1 行出す。

  | `--for` | JSON |
  |---|---|
  | `review-ready` | `{"for": "review-ready", "state": "rereview"}`（`rereview` / `normal`） |
  | `design` / `implement` / `doc-update` | `{"for": "implement", "state": "open", "open_count": 1, "latest_open": {...}, "latest_open_after_pass": true}`。`state` は `none`（差し戻しなし）/ `open` / `closed`（すべて処理済み）。`open` 以外では `open_count` は `0`、`latest_open` は `null`。`latest_open_after_pass` は、`latest_open` が `--for` の step の最後の `PASS` より後に投稿されたとき、またはその step の `PASS` がないときに `true`。`latest_open` が `null` なら `false` |
  | `final-check` | `{"for": "final-check", "back_count": 1}` |
  | `review` | `{"for": "review", "passed": {..., "head": "<40 文字の SHA>"}, "reason": null}`。コードレビューが合格にした判定と、その版。なければ `{"for": "review", "passed": null, "reason": "latest verdict for step 'review-code' is RETRY, not PASS"}` で、これも終了コード 0。古い `PASS` には戻らない |
  | その他 | `{"for": "fix-code", "inputs": [{...}]}`。`verify-change` は 2 件（`fix-change` の `PASS`、レビュー側の `RETRY` の順）。空の配列になりうるのは `change` だけ |

  コメントは `{"step", "status", "created_at", "body"}`。`body` は marker の行を含む全文。
- **終了コード**: 失敗したときは stdout に何も出さず、理由を stderr に出す。

  | 終了コード | 意味 |
  |---|---|
  | 0 | 成功。「差し戻しなし」「初回」「合格した版がない」はここでだけ報告する |
  | 2 | 引数または設定の誤り（知らない `--for` を含む） |
  | 3 | コメントを取得できない、または応答が壊れている（ページやコメントの形が想定と違うなど）。一部が正常でも使わない |
  | 4 | 必要な判定がない。`fix-ready` では、最新の判定が `RETRY` でない場合も含む |
  | 5 | `fix-ready` だけ: 最新の `review-ready` の marker が不正 |

- `kaji issue resolve-verdict` と違い、artifact の `verdict.yaml` は読まない。`KAJI_VERDICT_PATH` があっても結果は変わらない。
- kaji の dev workflow に `final-check` の step はないため、kaji の skill は `--for implement` を使わない。この規則は、その step を持つ独自の workflow のために残している。

### 2.1.2 合格した版から PR を作る `kaji issue criteria` / `kaji issue create-pr`

コードレビューと PR をつなぐコマンド（Issue #800 / #815）。前者は `/kaji-issue-review-code`、後者は `/kaji-i-pr` が使う。

`kaji issue criteria <issue_id>` は、完了後の確認項目を除く完了条件を JSON 1 行で出力する: `{"issue": "12", "digest": "<16 進 64 桁>", "text": "- [ ] ..."}`。digest は文面が変われば変わり、チェック欄の状態と改行コードの種類では変わらない。読み取り専用。条件を読み取れなければ stdout は空で、終了コードは 3（引数の誤りは 2）。

```
kaji issue create-pr <issue_id> --worktree <path> --title <text> --body-file <path|->
                     [--base <branch>] [--no-code-review]
```

| 引数 | 内容 |
|---|---|
| `--worktree` | push する worktree。誤って main checkout を push しないよう、必須にしている |
| `--title` / `--body-file` | PR の題名と本文。`-` は標準入力 |
| `--base` | PR の作成先。省くと `[provider.github] default_branch` |
| `--no-code-review` | `review-code` のない workflow（docs、dev-small）で付ける。2・3・6 を省き、worktree の HEAD を push する。付けないと、必ず `blocked` になる。付けるかどうかは、`/kaji-i-pr` が workflow の定義（`pr_requires_code_review`）で決める |

次の順に行い、成功しなかったところで止まる。

1. **PR の本文を検査する**: `Closes #<issue_id>` だけの行がちょうど 1 行あり、ほかに Issue を閉じる書き方がないこと（[決まり](../dev/shared_skill_rules.ja.md#auto-close-keyword-回避)）
2. **何も書き込まずに確かめる**: `review-code` / `verify-code` の最新の判定が、版（`head`）の記録がある `PASS` であること。その版が worktree の HEAD であること。未 commit の変更がないこと。Issue 本文の完了条件の digest が、`review-code` の記録（`criteria`）と同じこと。その版に設計書 `<design_dir>/issue-<id>-*.md` があること
3. **Issue 本文を更新する**: 完了後の確認項目を除く完了条件のチェック欄をチェックし、NOTE に、設計書の path を並べた `> **Design**: ...` の行を書く。本文のほかの部分は変えない
4. **その版だけを push する**: NOTE の branch に force なしで push し、`git ls-remote` で remote を確かめる
5. **PR を作る**
6. **作った PR が、合格した版にあることを確かめる**
7. **PR の行を書く**: NOTE に `> **PR**: gh:<番号>` を書く

- **stdout**: JSON 1 行。失敗の理由（`Error:`）と次にすること（`Next:`）は stderr に出す。分からない値は `null`。

  ```json
  {"issue": "12", "result": "created", "done": ["criteria", "push", "pr", "pr_line"], "head": "<sha>", "branch": "feat/12", "pr": "gh:42", "url": "https://github.com/o/r/pull/42"}
  ```

- **`done`** は、終わったことの一覧: `criteria`（3。本文がすでに最新だった場合も含む）、`push`（`git push` が成功した）、`pr`（PR ができ、URL が分かった）、`pr_line`（7）。
- **`result`**: 名前が `created` で始まるものは、PR ができている。

  | `result` | 意味 | 終了コード |
  |---|---|---|
  | `created` | すべて終わった | 0 |
  | `invalid_pr_body` | 1 に通らなかった。何も書き込んでいない。本文を直して、もう一度実行する | 3 |
  | `blocked` | 2 に通らなかった。書き込みも push もしていない。commit の追加や条件の変更の後は `kaji run <workflow> <issue_id> --from review-code` で再開する | 3 |
  | `issue_not_updated` | 3 に失敗し、本文は元のまま。同じコマンドをもう一度実行する | 3 |
  | `issue_unconfirmed` | 3 を試みたが、本文を確認できない。Issue を手で確かめる | 3 |
  | `not_pushed` | push か upstream の設定に失敗した、または remote が別の版にある・読めない。PR は作っていない。原因ごとの再開のしかたは `Next:` に出る | 3 |
  | `create_failed` | `gh pr create` が失敗した、時間切れになった、または PR の URL を出さなかった。**PR ができていることがある**（下記） | 3 |
  | `created_version_unconfirmed` | 作った PR が別の版にある、または版を読めない。PR を閉じてから `review-code` で再開する | 3 |
  | `created_issue_not_updated` | PR はできたが、PR の行を書いていない。`kaji issue set-pr-note <issue_id> --pr gh:<番号>` で書く | 3 |
  | `created_issue_unconfirmed` | PR はできたが、本文を確認できない。Issue と編集履歴を確かめてから `review-poll` で再開する | 3 |

- 引数や設定の誤りは JSON を出さずに 2 で終わる。何も書き込んでいない。
- PR ができるまでは、同じコマンドを繰り返し実行しても問題ない。

**PR ができたか分からないとき**（`create_failed` と、プロセスが強制終了された場合など、読める JSON がないほかの終わり方）は、確かめる前にもう一度実行しない。

```bash
kaji pr list --head <branch> --state open --json number,url,baseRefName,headRefOid,isCrossRepository
kaji issue read-verdicts <issue_id> --for review   # 合格した版は passed.head
```

fork の PR（`isCrossRepository`）は数えない。`--no-code-review` の場合は、版を比べない。

| 分かったこと | すること |
|---|---|
| 開いた PR がない | Issue 本文が壊れていないことを確かめ、原因を直して `kaji run <workflow> <issue_id> --from pr` で再開する |
| PR が 1 つあり、合格した版にある | 前からあった PR のこともあるので、作成先・題名・本文を確かめる。違えば閉じて `--from pr` で再開する。正しければ、Issue 本文と編集履歴を確かめ、PR の行がなければ `kaji issue set-pr-note` で書き、`--from review-poll` で再開する |
| PR が 1 つあり、別の版にある、または合格した版を読めない | PR を閉じて `--from review-code` で再開する |
| 一覧を読めない、または PR が 2 つ以上ある | どの行に当たるかを確かめてから再開する |

### 2.1.3 工程が扱う PR の決め方 `kaji issue resolve-pr`

PR を作った後の工程は、どれも同じ PR を扱う（Issue #816）。harness が step に渡す `pr_id` / `pr_ref`、`review-poll`、`/kaji-review`、`/kaji-pr-fix`、`/kaji-pr-verify`、`kaji close merge` が、次の決め方を使う。

- **リポジトリ**: `[provider.github] repo`。git remote が fork を指していても、PR とレビューはここから読む。
- **番号**: Issue 本文の先頭の NOTE と、NOTE にある branch の PR から決める。

  | NOTE の PR の行 | branch の PR | 結果 |
  |---|---|---|
  | 開いた PR | 問わない | NOTE の PR |
  | merge 済みの PR | 開いた PR がない | NOTE の PR（merge 済み） |
  | ない、または merge されずに閉じた PR | 開いた PR が 1 つで、merge 済みがない | その開いた PR |
  | ない、または merge されずに閉じた PR | merge 済みの PR が 1 つで、開いた PR がない | その merge 済みの PR |
  | 別の branch か fork の PR、または読めない番号 | 問わない | 止まる |
  | 上のどれでもない | | 止まる |

- fork からの PR は、branch の PR に数えない。Issue の番号に触れているだけの PR は選ばない。
- merge 済みの PR を受け付けるのは `kaji close merge` だけである。ほかの工程には開いた PR が必要で、なければ `ABORT` で止まる。
- PR を作る前の工程は、`pr_id` / `pr_ref` なしで進む。branch に開いた PR があるのに harness が決められないか読めないときは、警告を出して渡さない。その場合は、step が同じ決め方で決め直す。

`kaji issue resolve-pr <issue_id>` は、開いた PR が必要な工程について、この決め方の結果を示す。読み取り専用。`pr_id` が渡されなかったときに skill が使う。

- **stdout**: JSON 1 行。`{"issue": "12", "pr_id": "42", "pr_ref": "gh:42", "url": "https://github.com/owner/name/pull/42"}`。止まったときは空。
- **終了コード**: 0 = 決まった。2 = 引数か設定の誤り。3 = 決まらない、または GitHub から読めない。理由は stderr に出す。
- **止まったとき**: [3.3](#33-cannot-decide-which-pull-request-to-use-) を参照。

## 3. トラブルシューティング

### 3.1 `'gh' CLI not found in PATH`

`provider.type='github'` 配下で `kaji issue` / `kaji pr` を実行したが `gh` 未 install。OS パッケージマネージャで install する。

### 3.2 `gh auth status` が `not logged in`

`gh auth login` を実行、または `GH_TOKEN` env を export する。CI では env 経路を推奨。

### 3.3 `cannot decide which pull request to use ...`

Issue の PR がはっきりしないので、選ばずに止まった（[決め方](#213-工程が扱う-pr-の決め方-kaji-issue-resolve-pr)）。メッセージには、branch の PR の番号と状態が並ぶ。

- **その中に正しい PR がある**: `kaji issue set-pr-note <issue_id> --pr <pr_number>` で指定し、止まった step から再開する（例: `kaji run <workflow> <issue_id> --from review-poll`）。不要な PR を閉じて、開いた PR が 1 つだけ残り、merge 済みの PR がない状態にしてもよい。
- **`PR #<n> in the NOTE is not from branch ...`** / **`cannot read PR #<n> in the NOTE`**: NOTE の番号が誤っているか、GitHub に接続できない。同じ方法で番号を直すか、step をやり直す。
- **`PR #<n> of branch ... is not open`**: PR はすでに merge されている。`/kaji-issue-close` に進むか、新しい PR を作って指定する。
- **`the NOTE of the Issue body has ...`**: NOTE の Worktree・Branch・PR の行がないか、重複しているか、読めない。Issue 本文の NOTE を直す。

### 3.4 commit / PR description の `Fix #<N>` が無関係 GitHub issue を auto close

GitHub の closing keyword（`Closes` / `Fix(es|ed)` / `Resolves` 等 + `#<N>`）は当該 issue を自動 close する。経路は 2 つあり、**PR description 経由**（merge 時に close。リポジトリ設定 **Auto-close issues with merged linked pull requests** を無効化すると抑止される）と、**commit message 経由**（commit が default branch に到達した時点で close。同設定がカバーする保証はない）である（[公式](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)）。apokamo/kaji では同設定を無効化しており、kaji が生成する live closing keyword は `/kaji-i-pr` の `Closes <issue_ref>` 行 1 件のみ。それ以外の match（commit body / PR description の他の箇所）は hazard として placeholder 化する。grep 手順と placeholder 規約は [docs/dev/shared_skill_rules.md § auto close keyword 回避](../dev/shared_skill_rules.ja.md#auto-close-keyword-回避) を参照。

意図せず close された場合は `gh issue reopen <N> --repo <owner>/<repo>` で reopen し、当該リポジトリ設定が無効のままかを確認する。

### 3.5 `gh <version> is too old for provider.type='github' ...`

症状: `provider.type='github'` 配下の `kaji issue` / `kaji run` が、業務 `gh`
コマンドを実行する前に `GitHubProviderError: gh <detected> is too old for
provider.type='github' (kaji requires gh >= 2.50.0). ...` で exit する。

原因: `GitHubProvider` は `stateReason` JSON field のために `gh >= 2.50.0`
を要求する（§ 1.1）。PATH 上の `gh` がそれより古いと preflight 検査で拒否される。

対処:
[公式インストール手順](https://github.com/cli/cli#installation)に従って
GitHub CLI を更新し、`gh --version` で `>= 2.50.0` を再確認する。

### 3.6 `'gh ...' did not finish within 60 seconds and was stopped`

原因: `gh` が返らなかった。workflow の工程や `kaji watch` が待ち続けないように、kaji が 60 秒で打ち切る。
この長さは設定できない。

| 呼び出し | 制限 | 時間切れの後 |
|---|---|---|
| 読み取り | 60 秒（`kaji doctor` は 30 秒） | 1 回だけやり直す。呼び出し側が読み取りを繰り返すもの（`review-poll`、`kaji watch` の常駐監視、merge 後の確認）と `kaji doctor` ではやり直さない |
| 書き込み | 60 秒 | 再送しない |
| `gh` の出力をそのまま流す `kaji issue` / `kaji pr` のコマンド（`view`、`comment`、`checks` など） | workflow の工程の中では 60 秒。人が直接実行するときは制限なし | やり直さない。終了コードは 3 |

対処:

- 「the change may already be done」と出たときは、先に GitHub で Issue や PR を確かめ、変更が入っていないときだけ
  もう一度実行する。確かめずに実行すると、コメントなどが二重になりうる。
- それ以外のときは、もう一度実行する。繰り返し起きるなら、ネットワークと `gh auth status` を確かめる。
- 工程の中で 60 秒より長く待つ場合（`kaji pr checks --watch` など）は、`gh` を直接呼ぶ。

## 4. 参照

- 設計書: `draft/design/issue-34-github-pr-context-auto-injection-kaji-sy.md`

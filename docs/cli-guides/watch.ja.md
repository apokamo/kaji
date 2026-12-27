# series の監視（`kaji watch`）

[English](watch.md)（英語正本）

`kaji watch` は series に投入した Issue を LLM なしで見張る。毎周、事実から各 Issue の `state:*` ラベルを
計算し直し、GitHub との差分だけを直す。run の停止を検知すると、報告コメントを投稿し、外部へ通知し、
判断用の skill `/kaji-watch-triage` を Herdr の新しいタブで起動する。

**opt-in** の機能で、tracked の `.kaji/config.toml` に `[watch]` を宣言した repo でだけ動く。宣言しない repo では
`kaji-issue-close` を含む既存の挙動は変わらない。run と series の事実は [`kaji status --json`](run-status.ja.md) と
同じ経路（`kaji_harness.runstate.query`）だけから取得し、kaji の内部ファイルを直接読まない。

## 設定

```toml
[watch]                                         # table があること自体が opt-in の宣言（空でもよい）
notify_command = ["scripts/notify-discord.sh"]  # 任意の argv。未設定なら通知しない
```

- 読むのは tracked の `.kaji/config.toml` だけ。`config.local.toml` の `[watch]` は有効にも無効にもせず、警告して無視する。
- `provider.type` は `github` であること。
- 契約の 6 ラベル（`state:planned` / `state:running` / `state:aborted` / `state:done` / `state:hold` /
  `state:needs-maintainer`）が GitHub にあること。kaji はラベルを作らない（`.github/labels.yml` から同期する）。
- 周期・しきい値は定数（`kaji_harness/watch/constants.py`）: 180 秒ごと、`working` 以外が 2 周で `pane_idle`、
  進み具合が 90 分変わらなければ `log_stall`、対象 0 件が 2 周続けば終了。

`start`・`once`（`--dry-run` なし）・`run_watched execute` には、起動先の Herdr workspace の指定も必要（Issue #705）。
`label` を確認し、通常は `.kaji/config.local.toml` に 1 行足す。

```bash
herdr workspace list             # このプロジェクトの workspace の "label" を確認する
```

```toml
[execution]
herdr_workspace = "kaji"         # label と完全に一致する名前
```

既定値も CLI 引数もなく、継承した `HERDR_WORKSPACE_ID` や画面で開いている workspace は使わない。`config.local.toml` は
Git 管理外なので、コマンドを実行する checkout に設定する。**移行**: この設定ができる前から series や監視を起動していた人も、
次に起動する前に追加する。key の仕様は[設定リファレンス](../reference/configuration.ja.md#execution)を参照。

## コマンド

```bash
kaji watch start                 # `kaji-watch` タブで監視の loop を起動（冪等）
kaji watch status [--json]       # 監視対象の Issue を表示（読むだけ）
kaji watch once [--dry-run]      # 1 周分を実行。--dry-run は計算結果だけを出し何も書かない
kaji watch record --event FILE --outcome OUTCOME [--comment-url URL] [--summary TEXT]
                 [--reason TEXT] [--until ISO8601] [--path ABS ...]
kaji watch retry --event FILE --reason TEXT   # 環境が原因の失敗を 1 回だけやり直す
kaji watch send-continue --event <event-file>  # 共有の送信台帳の下で step の pane に continue を送る（#661）
kaji watch events [--json]       # event と判断の記録（読むだけ）
kaji watch recoveries [--issue N] [--json]    # 自動復旧の一覧（読むだけ）
```

すべて `--workdir DIR` を受け付ける。`stop` はない。`start` と `once`（`--dry-run` なし）と `retry` は Herdr の中
（`HERDR_ENV=1` と `HERDR_PANE_ID`。`retry` は `HERDR_WORKSPACE_ID` も）でだけ動く。`start` と `once`（`--dry-run` なし）は
`[execution] herdr_workspace` も必要で、`start` は監視が動作中でも設定を求める。`OUTCOME` は `handoff` / `still-working`（`pane_idle` 専用）/
`not-stalled`（`log_stall` 専用）/ `recovered` と、下の自動復旧の outcome（`retry-sent` は `kaji watch retry` だけが書く）。

`once` は、ラベルの更新か停止の報告を GitHub で確かめられないと、計画を出した後に、対象の Issue を stderr に示して
exit 3 で終わる。GitHub では済んでいるかもしれない。もう一度 `once` を実行すれば、先に GitHub を読み、足りない分だけを
送る。常駐の監視は次の周が同じように確かめるので、止まらない（Issue #783）。

## タブの作り先 workspace（Issue #627）

kaji が作るタブ（`kaji-series-<id>`・`kaji-watch`・`watch-triage-<issue>`・`kaji-retry-<issue>`）は、すべて
`herdr tab create --workspace <id>` で作る。Herdr の画面で開いている workspace には左右されない。

新しく起動先を決める入口（`start`・`--dry-run` なしの `once`・`run_watched execute`）は、`[execution] herdr_workspace`
だけを使う（Issue #705）。書き込み（Git・GitHub・lock ファイルを含む `_watch/`・タブ）より前に `herdr workspace list` で
名前を 1 回だけ解決し、`label` が大文字小文字を含めて完全に一致する workspace がちょうど 1 件のときだけ進む。
次の場合は、設定ファイル・キー・原因・`herdr workspace list` による確認方法を示して exit 2 で止まる。

- 設定がない、または値が不正
- 一致する `label` がない、または 2 件以上ある（Herdr でどちらかの名前を変える）
- `herdr workspace list` が失敗した、または応答が不正（`label` がない要素や、`workspace_id` がないか空・空白だけの要素を含む）

他の操作は設定を求めず、名前も解決しない。内部 loop と triage は下の表のとおり引き渡された・記録済みの workspace を、
`retry` は event の記録を使う。`run_watched plan`・`status`・`once --dry-run`・`record`・`events`・`recoveries`・
`send-continue` は新しい起動先を決めない。`retry` と `send-continue` は従来どおり `HERDR_WORKSPACE_ID` を求める。

起動元（workspace ID）は `<artifacts>/_watch/` に対象ごとに記録し、確定後は変えない。どこで起動したかは、次の記録で確認できる。

| 起動元 | 結び付ける対象 | 確定する時点 |
|---|---|---|
| draft（`_watch/run-watched/<draft-id>.json` の `receipts.herdr_workspace_id`） | `run_watched execute` の 1 つの draft | 最初の `execute` の段 1 より前。設定が別の workspace を指す状態での同じ draft の再実行は、副作用の前に exit 2。`herdr_workspace` を記録済みの workspace の `label` に戻し、同じ draft で再実行する |
| member（`_watch/origins/<issue>.json`） | series の member | `execute` で `state:planned` を付ける前（その Issue を含む別の draft が後で書き換える） |
| watch（内部 loop の `--herdr-workspace`。記録は `_watch/origin.json`） | 動いている loop | `start` が設定から決めた workspace を子の loop へ引数で渡す。lock を取った loop だけが記録する。競合する `start` や設定の変更は、動いている loop を動かさない |
| event（event ファイルと `state.json` の `herdr_workspace_id`） | 1 つの event とその triage・retry | 検知時。member の起動元があればそれ、無ければ loop の起動元。event ファイルは上書きしないので、再検知した event（event ファイルの書込み後・`state.json` 保存前の停止からの再開など）はファイルの値を使う |
| 旧 event（`_watch/event-origins/<event ファイル名>`） | #627 より前に書かれ、`herdr_workspace_id` を持たない event | 最初の triage 起動時に一度だけ書く（member の起動元、無ければ loop の起動元）。`retry` は読むだけ |

- `start` 自身は状態を書かない。シェル待ちの `kaji-watch` / `kaji-series-<id>` タブは、起動元の workspace にあるときだけ
  再利用する（draft の receipt が指すタブでも、Herdr が別 workspace と返すものは再利用しない）。前景が `run-series` の `kaji-series-<id>` タブは、どの workspace にあっても起動済みとして扱う。
- `retry` は event の作り先（無ければ `event-origins/` の記録）にタブを作る。呼び出し元の workspace は使わない。
  どちらも無ければ、記録（上限枠）を消費する前に exit 2。
- 起動元の workspace が閉じられていると、Herdr が `workspace_not_found` で `tab create` を失敗させ、何も作らない。
  triage は起動失敗として数え（3 回で `launch_failed`）、`retry` と `execute` は exit 3。画面の workspace には戻さない。
  `aborted` の報告は triage の起動と独立に Issue へ届く。
- 状態は `<artifacts>/_watch/` の `origin.json`・`origins/<issue>.json`・`event-origins/` に置く（内部形式）。

## 自動復旧（Issue #545）

`/kaji-watch-triage` は次の 5 種類だけを保守者の承認なしで戻す。各操作の前に `kaji watch record` /
`kaji watch retry` を呼び、exit 0 のときだけ操作する。上限は `records.jsonl` の `flock` の下で行から数える。

| outcome | 停止 | 操作 | 上限の単位 | 上限 |
|---|---|---|---|---|
| `continue-sent` | 一時エラーで止まった `pane_idle` | `kaji watch send-continue` で `continue` を送る（exit 6 は runner か先行の送信が担当中。`still-working` を記録する） | issue・run・step・attempt | 3 |
| `wait` | usage limit（予定時刻あり） | 予定時刻まで待つ（`--until` は時刻帯付き・未来・7 日以内） | issue・run | 3 |
| `dialog-answered` | repo の main checkout・worktree の中のパスのダイアログ | 許可で答える（`--path` は絶対パスで checkout の内側） | issue・run・step・attempt | 3 |
| `question-answered` | 分類 1・2 の質問 | 答える | issue・run・step・attempt | 3 |
| `retry-sent` | 環境が原因の `aborted` | `kaji watch retry`（`.kaji/wf/` の `name:` 完全一致 1 個に解決し、`kaji-retry-<issue>` タブで `kaji recover <yaml> <issue> --retry-failed-step --run-id <run_id>`。※） | issue・anchor | 1 |

※ タブは呼び出し元の PATH や venv を受け継がないため、タブで流すコマンドは裸の `kaji` ではなく、動いている Python の絶対パスと
kaji のソースの root で始まる（`<python> -P -c '<bootstrap>' <kaji のソースの root> recover ...`。`recover` 以降は上のとおり）。
実行中の Python を特定できない場合は、何も記録せず exit 2。再試行の run は、失敗した run が `profile.json` に記録したプロファイル名を `kaji recover` が `--profile` で引き継ぐ（[失敗からの復旧](failure-recovery.ja.md)）。

- 危険操作や permission の確認画面（危険な `rm` など）は、信頼・取り込みのダイアログでも agent の質問でもない。
  `/kaji-watch-triage` は承認を選ばず（復旧として拒否もしない）、run を止めずに報告して保守者に引き継ぐ。保守者は pane で
  答えるか、run を止めるかを選べる（Issue #656）。
- `wait` の予定時刻の前は、その Issue・run の `pane_idle` / `log_stall` を出さず、新しい `aborted` は報告して起動だけを
  遅らせる。過ぎたら `waited_until` 付きの `<key>:w<n>` を出す（`aborted` の `:w<n>` は報告・通知を出し直さない）。
- `pane_idle` の `wait` は、同じ step の pane（run・step・attempt・episode）が実行中の間だけ効く。新しい run、別の step・
  attempt への進行、予定時刻の前の `working` への戻りで破棄する。run の終了・Issue の close・pane の消失では
  `pane_idle` の `:w<n>` を出さない。run が `ERROR` で終わった場合は `aborted` を検知し、その起動だけを予定時刻まで遅らせる。
- 出し直した `pane_idle` の `<key>:w<n>` に `still-working` を記録した場合も、通常どおり snooze の後に同じ episode を
  `<key>:w<n>:r<m>` で再確認する。系列のどの key（`:r<m>` / `:w<n>:r<m>`）に記録した `wait` も、次の `<key>:w<n>` として
  1 件だけ出し直す。
- 周の間に記録された `recovered` は `working` の観測と同じに扱い（1 件につき 1 回）、同じ attempt の再停止も 2 周で再検知する。
- 1.〜4. で戻った場合は通知しない。`retry` と `handoff` は通知する。series の member（event の `anchor` が
  `member:<run_id>`）の `retry` の通知の summary には、残りの member は止まったままで、やり直しが close まで進んだ後に
  保守者が `/kaji-run-watched` で続きを起動する（`run-series --resume` は使わない）旨を足す。`/kaji-run-watched` は
  それらの member を止まった series の続きとして受け付ける（下の「`/kaji-run-watched`」）。
- event ファイルには任意の `anchor`（`member:<run_id>` / `baseline:<run_id>` / `none`）と `waited_until` が入る。
- 通知の payload は schema v2（`kind` に `retry` を追加）。`schema_version == 1` を確かめている通知スクリプトは
  2 も受け付けるように直す。`events --json` は、v2 で `records[].outcome` に 5 値と任意の項目を、v3（Issue #737）で
  `events[].launch_status` に `skipped` を加えた。`schema_version == 2` を確かめている利用側は 3 も受け付け、
  `launch_status` で分岐する利用側は `skipped` を「triage タブのない終端の状態」として扱うように直す。
  `status --json` は v1 のまま、`recoveries --json` は v1。詳細は英語正本の Schema history。

| 終了コード | 意味 |
|------|---------|
| 0 | 正常（2 周続けて対象が 0 件になって終えた場合、動作中の `start` を含む） |
| 2 | 引数の誤り・config がない・`[watch]` がない・ラベルがない・github 以外の provider・Herdr の外での `start` / `once` / `retry`（`retry` は `HERDR_WORKSPACE_ID` が無い場合を含む）・`start` / `once`（`--dry-run` なし）で `[execution] herdr_workspace` が未設定か、1 つの workspace に決まらない・`retry` の event に作り先の記録が無い・lock 保持中の `once`・不正な event ファイルや outcome・outcome と event の kind の不一致・`--reason` / `--until` / `--path` の不足や不正・`retry` の workflow を解決できない |
| 3 | 予期しないエラー（`retry` で記録の後にタブの起動に失敗した場合を含む。記録は残る。`once` がラベルの更新か停止の報告を確かめられなかった場合も含む。もう一度実行する） |
| 5 | 自動復旧の上限に達した。追記しない（`retry` はタブも起動しない）。stderr に単位と上限を 1 行出す |
| 6 | `send-continue` のみ: 共有の送信台帳が claim を拒否した（送り手を問わず attempt あたり 3 回の上限・直前の送信の確定から 120 秒のクールダウン・送信中または結果不明の送信あり・台帳を読めない）。何も送っていない（#661） |

`send-continue`（#661）は、event の `artifacts.attempt_dir` の `continue-ledger.json`（runner の provider error
再送と同じ台帳）で 1 件を確保できたときだけ、runner が台帳に記録した pane の所有（`kaji_origin` / `kaji_run`）と、
`agent_status` が `idle` / `done`（runner と同じ許可リスト。`blocked`・`working`・`unknown` には送らない）であることを
確かめて `continue` と Enter を送る。どちらかを確かめられなければ送らずに `failed` で確定し exit 2、送信の結果が `failed` / `uncertain` なら exit 3。出力は `{"number", "result", "pane_id"}`。

## `/kaji-run-watched`

保守者の明示的な依頼（「#101, #102 を dev で直列に」）から series を作って起動し、監視させる入口。
skill は判断（workflow の選択・順番）だけを行い、決定的な処理は script が行う。

```bash
python -m kaji_harness.scripts.run_watched plan --issues 101,102 [--workflow dev[:<profile>] | --member 101=dev --member 102=dev:thorough]
python -m kaji_harness.scripts.run_watched execute --draft <draft-id>
```

- `plan`: Issue・`kaji status`・worktree・open の PR を読んで分類し、draft を
  `<artifacts>/_watch/run-watched/<draft-id>.json` に保存する。GitHub には書かない。series に入る Issue が
  0 件なら exit 2。`--workflow` / `--member` の末尾の `:<profile>`（最後の `:` で分ける）は、その Issue の profile を
  選ぶ（Issue #638）。series YAML には member の `profile` として書かれ、出力の各 member には `profile`（指定した名前か
  null）・`effective_profile`（設定まで含めて今解決した名前）・`profile_origin`（`specified` / `config`）が付く。
  `wf:*` ラベルは workflow だけを決める。書式の誤りと未定義の profile は、draft を保存せずに exit 2。
- 止まった series の続き（Issue #639）: `state:planned` の Issue でも、今の series（その Issue を含む series のうち
  `(updated_at, id)` が最大のもの）が `stopped` で、その member が `pending` のまま、`running` の series のどれにも
  入っていなければ、`state_label` で除外せずに受け付ける。それ以外の `state:planned` は今と同じく除外する。series の
  state を 1 つでも読めなければ続きの判定を全件あきらめ、理由を `continuation_error` に出す。出力には
  `continuations`（`{"<issue>": "<series_id>"}`）・`continuation_error`・各 member の `continues` が付き、続きの
  member が 1 件以上あれば `approval_required` は true。workflow は引き継がない。profile は `:<profile>` の明示
  （`specified`）> 止まった series の YAML（`.kaji/series/<series_id>.yaml`。`id` と fingerprint が `state.json` と
  一致するときだけ使う）の member の `profile`（`previous_series`）> 設定（`config`）の順で決まり、引き継いだ
  profile は新しい series YAML に書く。引き継いだ profile が未定義、または明示が無いのに前の YAML を確かめられない
  ときは、draft を保存せずに exit 2（`--member <issue>=<workflow>:<profile>` で明示する）。止まった series の
  `state.json` と YAML は読むだけで、続きの Issue の `state:planned` も付いたまま。
- `execute`: 前提の検証（`[execution] herdr_workspace` の解決と、draft に記録した起動元との一致を含む）→ series YAML →
  `validate-series` / `run-series --dry-run` → YAML だけの commit と push（force なし）→ member の起動元の記録と
  `state:planned` → 解決した workspace の `kaji-series-<id>` タブでの `kaji run-series` → `kaji watch start`
  （上の「タブの作り先 workspace」）。
  検証の 2 コマンドとタブで流すコマンドは、PATH 上の `kaji` ではなく `execute` 自身と同じ Python・同じ kaji のソースで起動する
  （タブのコマンドはその Python の絶対パスで始まる。特定できなければ段 1 より前に exit 2）。
  各副作用の直前に、Issue の open/closed と `plan` 時点の `state:*`・`wf:*` ラベルを再検査し、自分の
  `state:planned` 以外の変化があれば exit 2 で止まる。続きの member は、同じ止まった series の続きのままかも
  確かめる（`--resume` された・state を読めなくなった場合は exit 2）。各段は外部の状態との照合で済んだかを判定するため、落ちた後も同じ draft で再実行すれば二重の副作用なしに
  収束する。exit 2 は前提違反・外部状態の相違、exit 3 は remote が先に進んだ等の人手の解決が要る状況。

`pane_idle` は、所有を確認できた step の pane だけで数える（Issue #709）。毎周、pane の token `kaji_origin` / `kaji_run` が
`kaji status` の `origin_pane` / `kaji_run` と一致するかを確かめる。確認できない周（同じ attempt の途中で
`pane` の記録を読めない・照会の失敗・pane の消失・別の run の pane）は、idle の回数を増やしも戻しもせず、
`pane_idle`（`:r<n>` / `:w<n>` を含む）も出さない。次に確認できた周から続ける。
所有を確認できた pane の `unknown` は、これまでどおり `working` 以外として数える。`aborted` と `log_stall` は所有に
関係なく出すが、確認できなかった `log_stall` の event ファイルの `pane` は null にする（`status_document` は
`kaji status` の記録をそのまま写す）。`/kaji-watch-triage` も、pane を読む・入力する直前に token を確かめ、一致しなければ
ログだけで調べる。

`watch-triage-<issue>` タブが開いている間は triage を新たに起動せず、`pane_idle` / `log_stall` も出さない。
ただし新しい run の失敗は `aborted` の event として記録・報告し、そのタブが閉じた後に triage を起動する。
Issue の最新の記録が `handoff` で、進み具合がその時から変わらない間も、triage を起動しない。`recovered` などの記録を
後から書けば、この抑止は終わる。最新の記録は `records.jsonl` でその Issue の最後の行とし、時計が戻ることがあるので
時刻は比べない（Issue #821）。

event は、別の triage タブが開いている間、`wait` の予定時刻の前、起動に失敗した後に、起動を待つことがある。
`kaji watch` は起動の直前に、停止がすでに解決済みかを確かめる（Issue #737）。次のどれかなら起動せず、event を終端の状態
`skipped` にする。

- その event 自身の記録が `records.jsonl` にある（outcome は問わない）。
- Issue が close 済みである。
- 最新の run が event の run と違う（新しい run が失敗した場合は、その run の event が別に出る）。
- `pane_idle` / `log_stall` で、run が終了・消失したか、別の step・attempt に進んだ。
- Issue に有効な `handoff` があり、その進み具合が event の進み具合と同じである（別の event に記録したものを含む）。

判定に要る事実を読み取れない周は、起動も `skipped` への変更もせずに待ち、次の周に確かめ直す。`skipped` の event は
検知し直さず、監視の終了も妨げない。理由は `kaji-watch` タブのログに出る。

`kaji-issue-close` のラベルの付与は [`kaji close finish`](issue-close.ja.md) が行う。follow-up には
`state:needs-maintainer`、close した Issue には `state:done` を付ける。`[watch]` の有無は、更新後の main checkout
から読む。`state:needs-maintainer` を付けられなければ、Issue は open のままなので、同じ `finish` をやり直す。`state:done` の付与だけが失敗したら、出力された `<next_kaji> close mark-done <issue>` を実行する。

ラベルの契約・event の種類・通知の JSON（schema v1）・`/kaji-run-watched` の動作の詳細は英語正本
[watch.md](watch.md) を参照する。

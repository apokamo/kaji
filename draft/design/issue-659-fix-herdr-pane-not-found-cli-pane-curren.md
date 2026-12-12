# [設計] Herdr 起動前確認の pane_not_found（cli:pane:current）に診断を出し、herdr-kaji-launch で pane の実在を確かめる

Issue: #659

## 概要

Herdr backend の起動前確認（`kaji_harness/interactive_terminal_herdr.py` の `_preflight_herdr`）が `herdr pane current --current` の `pane_not_found` で失敗したとき、Herdr の応答の JSON だけを出していたのを、渡された `HERDR_PANE_ID`・原因の候補・回避策を含むエラーに変える。あわせて、`HERDR_PANE_ID` が「存在するが kaji がその pane の配下にいない」場合を検知して警告し、`herdr-kaji-launch` skill には分割の前の `herdr pane get` による実在確認を入れる。

## 背景・目的

### Observed Behavior（OB）

Codex のセッションから `kaji run` を起動すると、Codex の共有の常駐プロセス（managed app-server daemon）が持ち続ける古い `HERDR_PANE_ID`（すでに存在しない pane）が引き継がれ、起動前確認が次で失敗する（#575、run `261213000731`、発生元 #653）。

```
CLIExecutionError: Step 'interactive_terminal' CLI exited with code 1: {"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:current"}
```

- 出典: `.kaji-artifacts/653/runs/261213000731/run.log`、`steps/review-ready/attempt-001/result.json`（`duration_ms=4`、`session_id=null`。agent の pane はまだ作られていない）。#575 の調査報告と査読（accept）。
- エラーには渡された pane ID も、原因も、回避策も無い。起動元の Codex は原因を特定しないまま `--agent-runner headless` に切り替えて迂回した。
- `herdr-kaji-launch` の手順 1 は `HERDR_PANE_ID` が空でないことだけを確かめ、手順 4 で同じ ID から `herdr pane split` する。古い ID では回避策として働かない。

### Expected Behavior（EB）

- 起動前確認の `pane_not_found` では、agent の pane を作らずに止まり、渡された `HERDR_PANE_ID` の値・「Codex の共有 daemon などの長く生きるプロセスから古い ID を引き継いだ可能性」・回避策（Herdr の pane のシェルから起動する / `codex --no-daemon` で起動した Codex を使う / `--agent-runner headless`）を含むエラーを出す。例外の型（`CLIExecutionError`）と終了コード（1）は変えない。
- `herdr-kaji-launch` は分割の前に `herdr pane get "$HERDR_PANE_ID"` で pane の実在を確かめ、失敗したら pane 操作をせずに止まり、上と同じ原因と回避策を伝える。
- 根拠: Issue 本文の EB と「重要な決定」、#575 の最終提案「恒久対応 1〜3」と skill の回避策への補足。

### 再現手順（Steps to Reproduce）

1. 前提: Herdr 0.9.5 の pane の中（`HERDR_ENV=1`）。
2. 存在しない pane ID で `env HERDR_ENV=1 HERDR_PANE_ID=w1:pZZZ herdr pane current --current` を実行する（`_preflight_herdr()` も同じ環境変数で同じ失敗になる）。
3. 観測: exit 1、stderr に `{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:current"}`。`_preflight_herdr()` は OB と同じ `CLIExecutionError` になる。

設計時（2026-12-13、Herdr 0.9.5、本セッションの pane `w1:p0T` 内）に次を実測した。

| # | コマンド | 結果 |
|---|----------|------|
| A | `env HERDR_PANE_ID=w1:pZZZ herdr pane current --current` | exit 1、`{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:current"}`（OB と同じ） |
| B | `herdr pane current --current`（自分の pane の ID） | exit 0、`pane_id: "w1:p0T"` の `pane_current` |
| C | `env HERDR_PANE_ID=w1:p0R herdr pane current --current`（実在するが自分の pane ではない ID） | exit 0、`pane_id: "w1:p0R"` を返す |
| D | `env -u HERDR_PANE_ID herdr pane current --current` | exit 0、**UI でフォーカスされた別の pane** を返す |
| E | `herdr pane process-info --pane "$HERDR_PANE_ID"` | `pane_process_info` に `shell_pid: 636273` |
| F | 自プロセスから `/proc/<pid>/stat` の ppid を親へたどる | 祖先の列に `636273`（自 pane の `shell_pid`）が含まれる |

C と D から、`pane current --current` は `HERDR_PANE_ID` をそのまま信じて解決し、呼び出し元のプロセスとの関係を確かめないと分かる。D は既存実装が `HERDR_PANE_ID` を必須にしている理由（UI フォーカスを暗黙に対象にしない）でもある。

## 根本原因

- **なぜ**: kaji と Herdr は仕様どおりに失敗している。根本原因は上流（Codex の共有 daemon が最初のクライアントの `HERDR_PANE_ID` を持ち続けてコマンドに渡す。herdrdev/herdr#4814・#4649、openai/codex#48500）。kaji 側の不具合は、その失敗を **診断できない形で** 出していること。`_preflight_herdr` は `_get_current_herdr_pane` の `CLIExecutionError` をそのまま伝え、メッセージは `stderr[:200]`（Herdr の JSON）だけになる（`kaji_harness/errors.py` の `CLIExecutionError.__init__`）。
- **いつから**: 起動前確認（`pane current --current` と `HERDR_PANE_ID` の照合）は `8ede4e9`（#396、2026-08-22）から変わっていない（#575 の査読で `git blame` 確認済み）。
- **同じ原因で壊れうる他の箇所の調査**（古い `HERDR_*` の引き継ぎ）:

| 箇所 | 使う変数 | 古い値での挙動 | 本 Issue での扱い |
|------|----------|----------------|-------------------|
| `_preflight_herdr` → `_get_current_herdr_pane` | `HERDR_PANE_ID` | 存在しない ID: `pane_not_found`（OB）。存在するが別の pane の ID: 実測 C のとおり通過する | 診断を追加（存在しない ID）、配下判定の警告を追加（別の pane の ID） |
| 起動前確認の後の `_launch_herdr_pane`（`pane get` / `pane list` / `pane layout` / `pane split`）、`_mark_herdr_pane`（`kaji_origin` token）、`read_pane_agent_status` / `inspect_agent_pane` | `_preflight_herdr` が返した `origin_pane` | 存在しない ID は起動前確認で止まるため到達しない。存在するが別の pane の ID では、無関係な pane の隣に agent の pane を開き、その pane を `kaji_origin` とする管理対象 pane の整理（prune）の対象を誤りうる | 起動前確認の警告で利用者に知らせる。停止はしない（下の「重要判断」） |
| `kaji_harness/watch/preflight.py` の `check_herdr`（`kaji watch` / run-watched の入口） | `HERDR_PANE_ID`（非空のみ確認）、`HERDR_WORKSPACE_ID` | `pane current` を呼ばない。pane ID は起動元の記録（`store.save_origin`）に使うだけで、タブは `HERDR_WORKSPACE_ID` の workspace に作る。古い pane ID では起動元の記録が誤るだけで、起動は失敗しない。workspace が消えていれば `create_tab` が Herdr のエラーで失敗する | 範囲外。今回の失敗の指紋ではなく、Issue の範囲（起動前確認と skill）に含まれない。記録のみ |
| `herdr-kaji-launch` skill（`.agents/` と `.claude/`、同一内容） | `HERDR_PANE_ID`（非空のみ確認） | 存在しない ID: `pane split` が失敗するとみられる（未実測）。存在するが別の pane の ID: 無関係な pane の隣に分割する | 分割の前に `herdr pane get` で実在を確認する手順を追加 |
| run-watched / skill が `herdr pane run` で起動した先の `kaji run` | 新しい pane のシェルの `HERDR_PANE_ID` | Herdr がその pane 用に設定するため、古い値を引き継がない | 影響なし |

## インターフェース

公開の CLI 引数・終了コード・例外の型は変えない。変わるのはエラーのメッセージと、警告ログの追加だけ。

### 入力

- 環境変数 `HERDR_ENV` / `HERDR_PANE_ID`（既存のまま）。
- Herdr CLI の応答: `pane current --current`（既存）、`pane process-info --pane <origin>`（配下判定のため新たに 1 回呼ぶ）。
- `/proc/<pid>/stat`（配下判定。読めない環境では判定しない）。

### 出力

1. **存在しない ID（`pane_not_found`）**: `CLIExecutionError("interactive_terminal", 1, stderr=<Herdr の stderr 全文>, summary=<診断文>)` を `from error` で送出する。診断文は次をこの順で含む 1 行の英文（既存のエラー文言に合わせて英語）:
   - 渡された `HERDR_PANE_ID` の値（`repr` で表示し、制御文字をそのまま出さない。長すぎる値は切り詰める）
   - 原因の候補: 古い ID を、Codex の共有 app-server daemon のような長く生きるプロセスから引き継いだ可能性
   - 回避策: Herdr の pane のシェルから起動する / `codex --no-daemon` で起動した Codex を使う / `--agent-runner headless`
   - Herdr の応答（`{"error":...,"id":"cli:pane:current"}`）
   - 他の環境変数の値は載せない。
   - `pane_not_found` 以外の `pane current` の失敗（JSON でない、別の code）は今までどおりそのまま伝える（`_is_herdr_pane_not_found` で判定）。
2. **存在するが配下にいない ID**: 起動前確認は通し、`kaji.interactive_terminal` logger に WARNING を 1 回出す（stderr に出る。`kaji_harness/console_log.py`）。内容は pane ID・原因の候補・回避策（上と同じ 3 つ）と「agent の pane はこの pane の隣に開く」こと。
3. **判定できない場合**（`process-info` の失敗、`shell_pid` が int でない、`/proc` を読めない、祖先の解析に失敗）: 警告も停止もせず通す（DEBUG ログのみ）。
4. **未設定**: 既存の `HerdrSessionRequiredError`（`_resolve_herdr_origin`）のまま。

### 使用例

```text
$ HERDR_PANE_ID=w1:pZZZ kaji run .kaji/wf/official/dev.yaml 123 --agent-runner interactive-terminal
... CLIExecutionError: Step 'interactive_terminal' CLI exited with code 1: Herdr could not find the
caller pane HERDR_PANE_ID='w1:pZZZ' (pane_not_found from `herdr pane current`). The ID may be stale,
for example inherited from a long-lived process such as Codex's shared app-server daemon. Workarounds:
run kaji from a shell in a Herdr pane, use Codex started with `codex --no-daemon`, or pass
--agent-runner headless. Herdr response: {"error":{"code":"pane_not_found",...},"id":"cli:pane:current"}
```

（実際は 1 行。文言の細部は実装で決めてよいが、上の 4 要素を含むこと）

## 制約・前提条件

- 上流（Codex / Herdr）の不具合は直さない。別の pane への自動の切り替えはしない（Issue「重要な決定」1）。
- 例外の型・終了コードを変えない（同 3）。`_preflight_herdr` の戻り値・呼び出し元（`execute_interactive_terminal_herdr`）も変えない。
- 秘密値を出さない: メッセージに載せる環境変数は `HERDR_PANE_ID` だけ。
- 起動前確認の失敗時は `pane split` を含む pane 操作に進まない（既存の順序: 起動前確認 → wrapper 確認 → … → `_launch_herdr_pane`）。
- 配下判定は Linux の `/proc` に依存する（`kaji_harness/runstate/process.py` と同じ前提）。`/proc` が無い環境では判定しない。
- `CLIExecutionError` のメッセージは `result.json.error` を経て incident の fingerprint の入力になる（`errors.py` の docstring、`recovery/signature.py`）。下の「重要判断」で扱う。

## 方針

### 1. 起動前確認の `pane_not_found` 診断（`_preflight_herdr`）

```python
try:
    pane = _get_current_herdr_pane(herdr)
except CLIExecutionError as error:
    if not _is_herdr_pane_not_found(error):
        raise
    raise CLIExecutionError(
        "interactive_terminal", error.returncode, error.stderr,
        summary=_stale_origin_pane_message(origin_pane, herdr_response=error.stderr),
    ) from error
```

- 診断文の組み立ては純関数（例: `_stale_origin_pane_message`）に分け、Small テストで内容を固定する。
- `pane_not_found` の判定は #579 で入れた `_is_herdr_pane_not_found`（Pydantic envelope 検証）を再利用する。
- `returncode` は Herdr の終了コード（実測 1）をそのまま使う。

### 2. 「存在するが配下にいない」の検知（警告）

`pane_id == origin_pane` の照合が通った後に 1 回だけ判定する。

```python
def _origin_pane_relation(herdr, origin_pane, *, read_stat=..., pid=os.getpid()) -> Literal["descendant", "not_descendant", "unknown"]:
    shell_pid = process-info(origin_pane).shell_pid      # 失敗・型違い → "unknown"
    ancestors = /proc/<pid>/stat の ppid を pid<=1 まで（上限つき）たどった列  # 読めない → "unknown"
    return "descendant" if shell_pid in ancestors else "not_descendant"
```

- 実測 E/F のとおり、Herdr の pane 内のシェルから起動したプロセス（agent の pane の中の入れ子の `kaji run` を含む）は `shell_pid` を祖先に持つ。
- `/proc` の読み出しは注入点（`runstate/process.py` の `HostProbe` と同じ考え方）で差し替え可能にし、テストで固定する。ppid の解析は `comm` 欄の括弧と空白に対応する（`parse_proc_stat` と同じく最後の `)` 以降を分割）。祖先をたどる回数に上限を設け、循環や異常値で止まらないようにする。
- 結果が `not_descendant` のときだけ WARNING を出す。`unknown` は DEBUG。どちらも起動は続ける。
- `pane process-info` の失敗（`CLIExecutionError` / `OSError`）は握って `unknown` にする（診断のための追加呼び出しで起動を壊さない）。

### 3. `herdr-kaji-launch` skill（両ファイル）

手順 1 の後（Herdr skill の読み込みの後、分割の前）に次を加える:

- `herdr pane get "$HERDR_PANE_ID"` を実行し、失敗したら（`pane_not_found` など）pane 操作をせずに止まる。
- 利用者に、渡された `HERDR_PANE_ID`、原因の候補（Codex の共有 daemon などから古い ID を引き継いだ可能性）、回避策（Herdr の pane のシェルから起動する / `codex --no-daemon` で起動した Codex を使う / `--agent-runner headless`）を伝える。
- Invariants に「実在を確かめていない pane ID から分割しない」を加える。`.agents/skills/herdr-kaji-launch/SKILL.md` と `.claude/skills/herdr-kaji-launch/SKILL.md` は同一内容を保つ。

### 4. ドキュメント

`docs/cli-guides/interactive-terminal-runner.md` と `.ja.md` のトラブルシュート表に、新しいエラー文言と回避策、配下判定の警告の行を加える。起動前確認の説明（英 105 行目付近 / 日 86 行目付近）に配下判定（警告のみ）を一文足す。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での具体化 |
|------|------|----------------|----------------|
| kaji 側の範囲 | 上流は直さず、診断の改善と skill の実在確認に限る。別の pane への自動の切り替えはしない | Issue 本文「重要な決定」1（保守者が 2026-12-13 に #575 の処置として承認） | 変更を `_preflight_herdr` の失敗時の診断・照合後の警告・skill の手順・docs に限定した。`watch/preflight.py` は調査結果の記録のみ |
| エラーの形 | 例外の型 `CLIExecutionError` と終了コードは変えず、メッセージだけ足す | Issue 本文「重要な決定」3（AI の仮定・カテゴリ 2 として明記済み） | `summary` 引数でメッセージ全体を切らずに載せ、`stderr` には Herdr の応答の全文を残す。`from error` で元の例外をつなぐ |
| 「存在するが配下にいない」の扱い | **警告**（停止しない） | AI の仮定（カテゴリ 2。Issue「重要な決定」2 が既定を警告とし、停止にするかは設計で根拠を示すとした）。根拠: (1) 検知は `/proc` の祖先と `shell_pid` の照合で、正しい利用でも外れうる（Codex の共有 daemon を起動した pane 自身から使う場合、コンテナなど PID namespace の違い、`setsid` 等で親子関係が切れた起動）。停止にすると正しい起動を塞ぐ。(2) 実害は「無関係な pane の隣に開く」「その pane を起動元とする管理対象 pane の整理（prune）の対象を誤りうる」こと。後者では、`_launch_herdr_pane` が同じ `kaji_origin` の pane を、close の前に origin と run の token は確かめるが実行中かは確かめずに閉じるため、同じ pane を起動元とする別の run の agent を中断しうる。ファイルや Issue の状態が壊れることはないが、中断された run の再開が必要になる。(3) 警告から停止への変更は後から安く戻せる。review-design と review-code で確かめる | 判定は `descendant` / `not_descendant` / `unknown` の 3 値。`unknown` は何もしない。残るリスク（整理対象の誤りによる別の run の agent の中断）は設計書に記録し、停止への変更は将来の別判断とする |
| 検知の可否 | 検知できる（`pane process-info` の `shell_pid` と自プロセスの祖先の照合） | 設計時の実測 C/E/F（本書「再現手順」） | Issue 完了条件の「検知できない場合」の分岐は使わない。`/proc` が無い環境では判定しないことをテストで固定する |
| incident fingerprint への影響 | pane ID を含むメッセージを許容する | AI の仮定（カテゴリ 2）。根拠: Issue の EB がエラーに `HERDR_PANE_ID` を含めることを求める。`normalize_error_text` は `w1:pXX` 形式を正規化しないため、古い ID ごとに fingerprint が分かれうるが、あいまい照合（`similarity`）で関連として挙がる。正規化規則の変更は既存の incident の hash を変えうるため、本 Issue では行わない。review-design で確かめる | `signature.py` は変更しない。メッセージの文言は pane ID 以外を固定文にし、同じ ID の再発は同じ fingerprint になるようにする |
| skill の実在確認 | 分割の前に `herdr pane get "$HERDR_PANE_ID"` で確かめ、失敗時は止まって原因と回避策を伝える | Issue 本文 EB と完了条件、#575 の引き継ぎコメント | 手順と Invariants の両方に入れ、2 つの SKILL.md を同一内容に保つ |

一方向ドア（公開 CLI 契約・永続スキーマ・既存利用者への非互換）に当たる未決事項はない。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（`kaji_harness/interactive_terminal_herdr.py`）＋ skill の手順と docs の変更。

### 実行時コードの変更

再現テストは修正前の Red を取らず、#575 の実障害ログ（OB の例外全文・`duration_ms=4`・`session_id=null`）で代える（bug の免除条項。Issue 完了条件で明示的に許可）。修正後の Green は必須。

#### Small テスト（`tests/test_interactive_terminal_herdr.py`、subprocess をモック）

- **再現テスト**: `HERDR_PANE_ID` が存在しない ID で、`pane current` が実測 A と同じ stderr で exit 1 を返すとき、`_preflight_herdr()` が `CLIExecutionError` を送出し、メッセージに pane ID・原因の候補（Codex の共有 daemon）・回避策 3 つ・Herdr の応答が含まれること。修正前は Herdr の JSON だけなので、この assert で FAIL する。
- **秘密値を出さない**: 番兵の値を持つ環境変数（例: 秘密に見立てた値）を設定して、メッセージにその値が含まれないこと。
- **pane を作らない**: `execute_interactive_terminal_herdr` を同じ応答で呼び、送出後に `pane split` を含む Herdr 呼び出しが 1 度も無いこと（既存の `TestExecuteHerdr` のモック構造を使う）。
- **4 ケースの比較**（1 つのクラスか parametrize で並べる）:
  - 正しい起動元: 照合が通り、祖先に `shell_pid` がある → 戻り値は今までどおり、WARNING なし。
  - 存在しない ID: 上の診断つき `CLIExecutionError`。
  - 存在するが配下にいない ID: 照合は通り（実測 C）、祖先に `shell_pid` が無い → 起動前確認は成功し、WARNING が 1 回出る（`caplog`）。期待値として「止めない」ことを固定する。
  - 未設定: 既存どおり `HerdrSessionRequiredError`、Herdr を呼ばない。
- **判定できない場合**: `process-info` の失敗 / `shell_pid` 欠落 / `/proc` 読み出し失敗のそれぞれで、起動前確認は成功し WARNING を出さない。
- **pane_not_found 以外の失敗は今までどおり**: 別の error code や JSON でない stderr では、メッセージが従来の形（Herdr の出力そのもの）のまま。
- **ppid の解析**: `comm` に空白や `)` を含む `/proc/<pid>/stat` の文字列から ppid を取り出せること、壊れた文字列で `unknown` に倒れること。

#### Medium テスト

- 実際の `/proc` を読む祖先の取得が、自プロセスの祖先に `os.getppid()` を含むこと（`/proc` が無ければ skip）。ファイル I/O を伴うため Medium。
- subprocess 経由の確認: 偽の `herdr` 実行ファイル（既存 `test_stateful_fake_herdr_executable_lifecycle` が使う `experiments/herdr-interactive-terminal/scripts/herdr`、または tmp に置く最小のスクリプト）で `pane current` が `pane_not_found` を返すとき、実際の `_run_herdr` を通して同じ診断つきエラーになること。

#### Large テスト

**Large で守る回帰の観点**と、それを受け持つ検証の対応:

| # | 観点（回帰したときに壊れるもの） | 受け持つ検証 |
|---|----------------------------------|--------------|
| L1 | 実際の `kaji run` の CLI → runner → dispatch → `_preflight_herdr` の配線を通したとき、`pane_not_found` の診断（pane ID・原因の候補・回避策）が利用者の見る出力（stderr と `result.json` の `error`）まで切られずに届くこと。終了コードが変わらないこと | **恒久テストを追加する**（`large_local`。下記） |
| L2 | 起動前確認が失敗したとき、プロセスの境界を越えても `pane split` を含む pane 操作が 1 度も起きないこと | 同上（偽の `herdr` が受け取った argv の記録で確かめる） |
| L3 | 配下判定が、別プロセスとして起動された実際の `kaji` の `/proc` の祖先に対して正しく働くこと（`shell_pid` が祖先なら警告なし、祖先でなければ WARNING が stderr に出て起動を続けること） | 同上（偽の `herdr` が返す `shell_pid` をテスト側で決める） |
| L4 | 実際の Herdr が `pane current` の失敗に同じ形の応答（`error.code == "pane_not_found"`）を返し続けること | 恒久テストにしない（下の理由）。implement の変更固有の確認で実測する |

**追加する恒久テスト（`large_local`、CI で実行できる）**: 既存の `tests/test_watch_workspace_large_local.py` と同じく、実際の `kaji` CLI を subprocess で起動し、PATH の先頭に置いた偽の `herdr`（受け取った argv を JSON Lines に記録し、`--version` / `status` / `pane current` / `pane process-info` に決めた応答を返す）で外部への依存をなくす。新しいファイル（例: `tests/test_herdr_preflight_large_local.py`）に次を置く。

- 存在しない ID: `pane current` が実測 A と同じ stderr で exit 1 を返す。`kaji run` が失敗で終わり、stderr（または `result.json` の `error`）に pane ID・原因の候補・回避策が含まれ、記録に `pane split` が無いこと（L1・L2）。
- 存在するが配下にいない ID: `pane current` は成功、`process-info` は `kaji` の祖先ではない `shell_pid`（例: テストが別に起動した `sleep` プロセスの PID）を返す。stderr に WARNING が出て、起動前確認の後の処理（偽の `herdr` の `pane split` の記録まで）へ進むこと（L3）。
- 正しい起動元: `process-info` が pytest のプロセス（`kaji` の祖先）の PID を `shell_pid` として返す。WARNING が出ないこと（L3）。

偽の `herdr` は `pane split` 以降を受けたら失敗で返してよい（観点は起動前確認とその前後の副作用だけ）。agent・ネットワーク・実際の Herdr サーバーを使わない。`kaji run` の起動に必要な最小の workflow と config はテストの tmp に置く（既存の `test_attempt_deadline_e2e_large_local.py` の組み立て方に合わせる）。`/proc` が無い環境では L3 のケースを skip する。

**L4 を恒久テストにしない理由**（環境の不足ではなく、回帰の情報を増やさないため）:

1. L4 が検出するのは Herdr 側の応答の変化で、kaji のコードの回帰ではない。kaji 側の回帰（配線・出力・副作用・祖先の判定）は L1〜L3 の恒久テストと Small/Medium がすべて受け持つ。
2. Herdr の応答の形が将来変わっても、`_is_herdr_pane_not_found` は Pydantic の envelope で検証し、合わなければ今までどおり Herdr の出力をそのまま出す（安全側に倒れる。Small の「`pane_not_found` 以外の失敗は今までどおり」で固定する）。このため、応答の変化で起きるのは「診断が付かなくなる」ことだけで、誤った停止や pane 操作は起きない。
3. 応答の形は設計時の実測（A〜F）と #575 の調査・査読の独立な再現で確かめてあり、Small/Medium/Large のモックはその応答を文字どおり使う。
4. この理由は本節でレビューできる。

**変更固有の確認（implement で行い、実装報告に残す）**: Herdr の pane の中から、存在しない ID（`env HERDR_PANE_ID=w1:pZZZ`）で `_preflight_herdr()` が新しい診断を出すこと、実在する別の pane の ID で WARNING が出て起動前確認が通ること、自分の pane の ID で WARNING が出ないこと（L4 と、実際の Herdr の `shell_pid` に対する L3 の確認）。Codex の共有 daemon が古い ID を持つ実環境での確認は、Issue の「ワークフロー後の確認」に分けてある。

### skill と docs の変更

- 変更固有の確認: `diff .agents/skills/herdr-kaji-launch/SKILL.md .claude/skills/herdr-kaji-launch/SKILL.md` が空であること、`make verify-docs`（リンクと参照）。
- 恒久テストを足さない理由（`docs/dev/testing-convention.md` の 4 条件）: (1) 手順の文章で、独自のロジックを足さない。(2) 想定される壊れ方（片方だけの更新、リンク切れ）は上の確認と既存のドキュメント検査で捕まる。(3) 手順の文言を固定するテストは回帰の情報をほとんど増やさない。(4) この理由は本節でレビューできる。

### 長時間 acceptance の配置

- 該当なし。根拠: 入れ子の `kaji run`、外部 agent を含む dogfooding、修正ごとの新環境での受け入れはどれも無い。追加する `large_local` テストは偽の `herdr` を使う数回の `kaji run` の起動で、1 回あたり数秒（既存の `large_local` と同程度）。implement での実 Herdr の確認は `herdr` コマンドと Python の関数呼び出しを数回するだけで、1 回あたり数秒（実測 A〜F はそれぞれ 1 秒未満）であり、step の timeout（2400 秒）の 25% を大きく下回る。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|--------------|------|------|
| docs/adr/ | なし | 新しい技術の選択はない。ADR 007 の起動前確認の契約（`HERDR_PANE_ID` 必須・完全一致）は変えない |
| docs/ARCHITECTURE.md | なし | 構造の変更はない |
| docs/dev/ | なし | 開発の手順は変わらない |
| docs/reference/ | なし | API 仕様・規約は変わらない |
| docs/cli-guides/ | あり | `interactive-terminal-runner.md` と `.ja.md` のトラブルシュート表と起動前確認の説明に、新しいエラーと警告、回避策を加える |
| AGENTS.md | なし | 規約は変わらない |
| `.agents/skills/herdr-kaji-launch/SKILL.md`、`.claude/skills/herdr-kaji-launch/SKILL.md` | あり | 分割の前の実在確認と失敗時の手順（本 Issue の完了条件） |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用・要約） |
|--------|----------|--------------------|
| インシデント #575 の調査報告・査読・最終提案 | https://github.com/apokamo/kaji/issues/575 | 原因は Codex の共有 daemon が古い `HERDR_PANE_ID`（`w1:pXX`）を持つこと。`env HERDR_ENV=1 HERDR_PANE_ID=w1:pXX herdr pane current --current` が OB と同じ応答（[A]）、実在 ID では成功（[B]）。恒久対応 1〜3 と skill の実在確認 |
| 実障害ログ | `.kaji-artifacts/653/runs/261213000731/run.log`、`steps/review-ready/attempt-001/result.json` | `cli:pane:current` の `pane_not_found`、`duration_ms=4`、`session_id=null`（agent の pane 作成前の失敗） |
| 対象コード | `kaji_harness/interactive_terminal_herdr.py`（`_resolve_herdr_origin` 991 行目付近、`_preflight_herdr` 1023 行目付近、`_get_current_herdr_pane` 1168 行目付近、`_is_herdr_pane_not_found` 584 行目付近、`_get_herdr_process_info` 1812 行目付近、`_list_managed_herdr_panes` 1468 行目付近） | 起動前確認は `pane current` の失敗をそのまま伝える。`process-info` は `shell_pid` を返す。管理対象 pane は `kaji_origin` token で選ぶ |
| `CLIExecutionError` | `kaji_harness/errors.py` | メッセージは `summary` が無ければ `stderr[:200]`。メッセージは `result.json.error` を経て incident fingerprint の入力になる |
| incident fingerprint の正規化 | `kaji_harness/recovery/signature.py`（`normalize_error_text`、`similarity`） | pane ID 形式（`w1:pXX`）を置き換える規則は無い。あいまい照合は助言用 |
| `/proc` の扱いの既存例 | `kaji_harness/runstate/process.py`（`HostProbe`、`parse_proc_stat`、`_proc_available`） | `/proc/<pid>/stat` の `comm` 欄を最後の `)` で区切って解析する。`/proc` の有無を確かめて差し替え可能にする |
| console logging | `kaji_harness/console_log.py` | WARNING 以上は stderr に出る |
| watch の Herdr 前提確認 | `kaji_harness/watch/preflight.py`（`check_herdr`）、`kaji_harness/watch/service.py` | `HERDR_PANE_ID` は非空の確認だけで、`pane current` は呼ばない。タブは `HERDR_WORKSPACE_ID` に作る |
| 対象 skill | `.agents/skills/herdr-kaji-launch/SKILL.md`、`.claude/skills/herdr-kaji-launch/SKILL.md` | 手順 1 は非空の確認だけ、手順 4 で `herdr pane split "$HERDR_PANE_ID"`。2 ファイルは同一内容（`diff` で確認） |
| Herdr CLI 0.9.5 | `herdr pane current --help`、`herdr pane process-info --help`（どちらも `--pane <ID>` / `--current` を受け付ける）、本書の実測 A〜F | 実測 C/D: `pane current --current` は `HERDR_PANE_ID` で解決し、未設定ではフォーカス中の pane を返す。実測 E: `process-info` は `shell_pid` と `foreground_processes` を返す |
| 上流の未解決の Issue | https://github.com/herdrdev/herdr/issues/4814 、 https://github.com/herdrdev/herdr/issues/4649 、 https://github.com/openai/codex/issues/48500 | 共有 daemon と Herdr の pane の環境の不整合（根本原因は上流） |
| Codex daemon の環境の扱い | https://github.com/openai/codex/blob/main/codex-rs/app-server-daemon/README.md （Issue 本文の参照）、https://github.com/herdrdev/herdr/issues/4649 | managed app-server daemon は複数のクライアントで共有される。herdr#4649 にはコマンドが daemon と同じ環境を受け取る説明と `--no-daemon` での対照がある（#575 の調査報告の要約）。回避策 `codex --no-daemon` は #575 の最終提案と Issue 本文 EB による |
| テスト規約 | `docs/dev/testing-convention.md` | サイズの定義、恒久テストを足さない 4 条件 |
| 既存の `large_local` の型 | `tests/test_watch_workspace_large_local.py`、`tests/test_attempt_deadline_e2e_large_local.py`、`docs/reference/testing-size-guide.md`（`large_local`: subprocess あり・外部ネットワークなし、`make test-large-local`） | 実際の `kaji` CLI を subprocess で起動し、PATH の先頭に置いた偽の `herdr` が argv を JSON Lines に記録する。CI で再現できる Large の組み立て方 |
| 同じ指紋の別リポジトリの調査 | https://github.com/apokamo/kamo2/issues/2182 | 3 回とも Codex のコマンドから起動。正しい pane ID の明示で再実行は成功 |

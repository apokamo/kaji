# [設計] kaji pr reviews / review-comments を全ページ取得にする

Issue: #597

## 概要

`kaji pr reviews <pr>` / `kaji pr review-comments <pr>` が GitHub REST 一覧 API の最初の 1 ページ（既定 30 件）しか返さない。
全ページを取得して 1 つの配列にまとめ、その配列に `--json` / `--jq` を適用するよう直す。あわせて `pr-fix` と共有ルール
§ 1.2 の「30 件以上なら ABORT」という暫定扱いを外す。

## 背景・目的

### Observed Behavior (OB)

- `kaji_harness/commands/pr.py` `_forward_pr_api_list`（`89f111e` の 196 行目）は
  `["gh", "api", f"repos/{repo}/pulls/{pr_id}/{path_suffix}"]` に `--jq` を足すだけで、`--paginate` を付けていない
- GitHub の一覧 API は既定で 1 ページ 30 件を返す（古い順）。31 件目以降は返らない
- #591 の検証で、30 件で区切った API 応答を実際の `kaji` CLI に通すと、最新の Changes Requested（ID 31、2 ページ目）の代わりに
  ID 2 が選ばれ、別ケースでは根コメント ID 31 が欠けた。どちらも終了コード 0（[#591 の再現記録](https://github.com/apokamo/kaji/issues/591#issuecomment-7237271622)）。
  #597 の review-ready の PASS 判定コメント（`step=review-ready status=PASS`）でも、同じテスト用応答で再現を確認済み

### Expected Behavior (EB)

- 31 件以上でも全件を返す（Issue #597 完了条件 1）
- `--jq` の配列全体を見る式（`length` / `sort_by` / `last`）が全件に対して評価される（完了条件 4）
- 途中のページで失敗したら非 0 で終了し、一部の結果を出さない（完了条件 2）
- `--json` / `--jq` の評価順序と `--jq` の標準出力形式は修正前と同じ（完了条件 3・5・6）

### 目的

`pr-fix` / `pr-verify` / `review` が、レビューや inline comment が 30 件を超える PR でも指摘を取りこぼさないようにする。
CLI が全件を返せば、`pr-fix` の 30 件 ABORT（人が対応付けを作る暫定扱い）を外せる。

## 再現手順（steps-to-reproduce）

Issue #597「再現手順（OB / EB）」をそのまま正本とする。要点:

1. 前提: PATH の先頭に偽の `gh` を置く。偽 `gh` は実際の `gh` の 2 つの経路を真似る
   - 修正前の経路（`--paginate` なし、`--jq <expr>` 付き）: 1 ページ目（先頭 30 件）に `jq -r -c <expr>` を適用した結果を出す
     （`gh` が 1 ページ目の応答に内蔵 jq を当てる挙動の再現。`--jq` なしなら 1 ページ目の配列をそのまま出す）
   - 修正後の経路（`--paginate --slurp`）: 全ページを `[[page1...], [page2...]]` の形で出す
   ページを返すだけで式を評価しない偽 `gh` では、修正前の CLI が未加工の 30 件を出し、OB とは別の理由で Red になるため使わない
2. ケース A: レビュー 31 件（ID 2 と ID 31 が `CHANGES_REQUESTED`）で
   `kaji pr reviews <pr> --jq '[.[] | select(.state == "CHANGES_REQUESTED")] | sort_by(.submitted_at, .id) | last | .id'`
   を実行する → OB `2` / EB `31`（終了コードはいずれも 0）
3. ケース B: 最新 CR がレビュー ID 2、inline comment 31 件で ID 31（2 ページ目）が `pull_request_review_id: 2, in_reply_to_id: null` のとき
   `kaji pr review-comments <pr> --jq '[.[] | select(.pull_request_review_id == 2 and .in_reply_to_id == null) | .id]'`
   を実行する → OB 一覧に `31` が無い / EB 含まれる（終了コードはいずれも 0）

この手順を後述の large_local 回帰テストにそのまま落とす。

## 根本原因（Root Cause）

- **なぜ**: `gh api` は `--paginate` を付けない限り、指定 URL の 1 回分の応答（= 1 ページ）しか返さない。
  `_forward_pr_api_list` は出力を `gh` にそのまま任せており、件数が 30 を超える場合を考慮していなかった。
  さらに `--jq` を `gh` に渡す設計のため、`--paginate` を付けるだけでは `--jq` がページごとに評価され、
  `length` / `last` などの集約式が壊れる（`gh` は `--slurp` と `--jq` を同時に指定できない）
- **いつから**: Phase 2-A で両サブコマンドを追加した `7bb5ac9`（2026-05-05, `feat(cli): add kaji pr review-comments / reviews / reply-to-comment`）から。
  その後 `a942f8c`（2026-07-13）で `kaji_harness/commands/pr.py` へ機械的に移動したが、取得方法は変わっていない
- **同根の他の壊れ箇所の調査結果**（`grep -rn '"api"' kaji_harness` で `gh api` 呼び出しを全件確認）:
  - `kaji_harness/providers/github.py` `_gh_json_slurp`: `--paginate --slurp` 済み（Issue #304）
  - `kaji_harness/scripts/codex_review_poll.py` `_gh_api`: `--paginate --slurp` 済み。`_gh_api_object` は単一オブジェクトの API でページ不要
  - `kaji_harness/commands/pr_review_thread.py`: GraphQL でスレッドと各スレッドのコメントの全ページを辿る（既存）
  - `kaji_harness/commands/pr.py` の `reply-to-comment`（POST）・`api user`（単一オブジェクト）はページ不要
  - → 一覧を `--paginate` なしで取っているのは `_forward_pr_api_list`（`reviews` / `review-comments`）だけ。他は対象外

## インターフェース

コマンドの引数は変えない。変えるのは取得範囲と、`--json` / `--jq` を適用する場所。

### 入力

| 引数 | 変更 |
|------|------|
| `pr_id`（ASCII 10 進） | 変更なし |
| `--json <f1,f2,...>` | 変更なし（構文・受理範囲とも）。各項目名は jq の識別子（`^[A-Za-z_][A-Za-z0-9_]*$`）か、二重引用符で囲んだ JSON 文字列リテラル（`"id"`・`"user.login"` など）だけを受け付け、それ以外（無引用符の `user.login`・`not-a-field`・`1a` など）は `gh` を呼ぶ前に 2 で終了し stdout は空（下記「`--json` 項目名の検証」） |
| `--jq <expr>` / `-q` | 変更なし（構文）。評価は外部 `jq` コマンドで行う。空文字（`--jq=`）も明示指定として外部 `jq` の存在を確認し、存在すれば式の評価を省略する（下記「空の `--jq`」） |
| config `[provider.github] repo` | 変更なし |

### 出力（変更前 → 変更後）

| 項目 | 変更前 | 変更後 |
|------|--------|--------|
| 取得範囲 | 1 ページ目（最大 30 件） | 全ページを 1 つの配列にまとめたもの |
| `gh` 呼び出し | `gh api <path> [--jq <composed>]` | `gh api --paginate --slurp <path>`（stdout を取り込む） |
| フラグなし | `gh` が 1 ページ目の応答本文を出す | まとめた配列を 1 行の JSON + 改行で出す |
| `--json` のみ | `gh` 内蔵 jq で `[.[] \| {f: .f}]` | Python で各要素を指定項目に絞った配列を 1 行の JSON + 改行で出す。外部 `jq` 不要。項目が無い要素は `null` |
| `--jq` のみ | `gh` 内蔵 jq を 1 ページ目に適用 | 外部 `jq` をまとめた配列に適用 |
| `--json` + `--jq` | `[.[] \| {f: .f}] \| <expr>` を 1 ページ目に適用 | Python で絞った配列に外部 `jq` で `<expr>` を適用（評価順序は同じ） |
| `--jq` の stdout 形式 | 文字列は引用符なし（改行保持）、`null` は空行、それ以外は 1 行 JSON、各結果の後に改行 1 つ | 同じ（下記「`--jq` の出力整形」） |

### `--json` 項目名の検証

修正前は `--json` を jq の `{f: .f}` に組み立てて `gh` 内蔵 jq に渡していたため、jq の識別子として書けない項目名は式の構文エラーになり、
終了コード 1・stdout 空だった（実測: `kaji pr reviews 603 --json user.login` / `--json not-a-field` / `--json 1a` / `--json a-b` は 1、
`--json if` / `--json and` / `--json _a` / `--json a1` / `--json __loc__` は 0）。Python で項目選択すると `item.get(f)` が任意の文字列を受け付けてしまうため、
次の境界を明示する。

- 受け付ける（1）: `^[A-Za-z_][A-Za-z0-9_]*$` に一致する名前（jq の識別子。`if` / `and` などのキーワードも修正前に 0 だったので受け付ける）。キーはその名前
- 受け付ける（2）: 二重引用符で囲んだ文字列リテラル。修正前は `{"id": ."id"}` / `{"user.login": ."user.login"}` という正しい jq になり、
  `--json '"id"'` / `--json '"user.login"'` は終了コード 0、`--json '"id","user.login"'` は要素を `{"id":1,"user.login":null}` に絞っていた（verify-design の実測）。
  Python では項目を `json.loads` で JSON 文字列として解釈できた場合に受け付け、デコードした文字列をトップレベルのキー名として使う（`"user.login"` はネストではなく
  `user.login` という名前のトップレベルキー。値が無ければ `null`）。jq 固有の文字列構文（`\(...)` の補間など）は JSON として解釈できないため拒否する
  （**AI の仮定**: 項目名に補間を使う実用例は無い。検査先: verify-design / review-code）
- 拒否する: それ以外。既存の空項目の検査（`--json ,id` など → 2）と同じ場所で検査し、`gh` を呼ばずに 2 で終了、stdout は空、stderr に不正な項目名を出す
- 受け付けた名前で要素に値が無い場合は `null`（修正前の `{f: .f}` と同じ）

拒否時の終了コードは修正前の 1 から 2 に変わる（**AI の仮定**: 既存の `--json` 検査と同じ `EXIT_INVALID_INPUT` に揃える。完了条件と skill は非 0 かどうかだけを見る）。

### 空の `--jq`

修正前の `_compose_json_and_jq` は空文字の式を「式なし」と同じに扱い（`[項目選択] | ` を付けない）、`gh` も空の `--jq` を無視していた。
そのため `--jq=` はフラグなしと、`--json id --jq=` は `--json id` だけと同じ出力で、終了コード 0 だった（実測: PR #603 で両サブコマンドとも 0）。
`jq` 1.7 に空プログラムを渡すと終了コード 3 になるため、空文字の式は外部 `jq` に渡さない。一方、`--jq` の明示指定である以上、
外部 `jq` の存在確認は空でない式と同じに行う（保守者決定「`--jq` を指定したときだけ外部 `jq`、無ければ非 0 で導入を案内」と Issue 完了条件 8 に従う）。

- `jq` がある: `gh` で全ページを取得し、式の評価を省略する。`--jq=` はフラグなしと、`--json id --jq=` は `--json id` だけと同じ出力で終了コード 0
- `jq` が無い: 空でない式と同じく 3 で終了し、stdout は空、stderr で `jq` の導入を案内する。`gh` は呼ばない

空白だけの式（`--jq ' '`）は修正前も `gh` が `missing query` で終了コード 1 にしていた（実測）。正規化せず外部 `jq` に渡し、`jq` の失敗（終了コード 3）を 1 に写すので、修正前と同じ 1 になる。

### 終了コード

| 状況 | 変更前 | 変更後 |
|------|--------|--------|
| 成功 | 0 | 0 |
| `PR_ID` 不正 / `--json` の空項目 | 2 | 2（変更なし） |
| `--json` の項目名が識別子でも JSON 文字列リテラルでもない | 1（`gh` 内蔵 jq の構文エラー） | 2（`gh` を呼ばない。stdout 空） |
| `gh` 不在 / repo 検出失敗 | 3 | 3（変更なし） |
| `gh api` 非 0（途中ページの失敗を含む） | `gh` の終了コード | `gh` の終了コード（変更なし）。stdout には何も出さない |
| `gh` の応答が想定外の形（JSON でない・外側が配列でない・ページが配列でない） | （該当経路なし） | 3。stdout には何も出さない |
| `--jq` 指定時に外部 `jq` が無い | （該当経路なし） | 3。stdout には何も出さず、stderr で `jq` の導入を案内する。`gh` は呼ばない |
| `--jq` の式エラー（構文・実行時） | 1（`gh` の内蔵 jq エラー） | 1。`jq` の stderr を流し、stdout には何も出さない |

stderr の文言は既存の `Error: ...` 形式に合わせる（実装で確定）。

### `--jq` の出力整形

外部 `jq` は `-c`（1 行 JSON、`-r` なし）で実行し、stdout を取り込んでから Python で 1 行ずつ整形する。
`jq -c` は値ごとに 1 行を出し、文字列内の改行は `\n` にエスケープされるため、行で区切っても値の境界は崩れない。

- 行が JSON 文字列 → デコードした文字列をそのまま出す（文字列内の改行も保持）
- 行が `null` → 空文字列（空行）
- それ以外（数値・真偽値・配列・オブジェクト） → `jq -c` の行をそのまま出す
- 各結果の後に改行を 1 つ付ける。結果が 0 件（`empty`）なら何も出さない

これで Issue 完了条件 6 の例（`"42"` → `42\n`、`"a\nb"` → `a\nb\n`、`null` → `\n`、`{a:1,b:"x"}` → `{"a":1,"b":"x"}\n`）を満たす
（`jq-1.7` で実測済み。下記「参照情報」）。

**互換の範囲（契約外の差）**: 互換を約束するのは Issue 完了条件 6 が固定した形式（文字列・`null`・1 行 JSON・改行）までとする。
`gh` 内蔵 jq には次の癖があるが、契約に含めず再現しない（実測: `gh 2.100.0`）。

- 小数を小数点以下 2 桁で出す（`1.5` → `1.50`、`0.1+0.2` → `0.30`）。外部 `jq -c` は `1.5` / `0.30000000000000004`
- JSON 内の `<` `>` `&` を `<` などにエスケープする。外部 `jq` はエスケープしない（JSON としては同値）

レビュー・inline comment の API に小数のフィールドは無く（ID・行番号は整数）、skill は JSON をパースして読むため、実用上の影響はない。

### 使用例

```bash
# 2 ページ目の最新 Changes Requested も選ばれる（pr-fix Step 1.3）
REVIEW_ID=$(kaji pr reviews 7 --jq '[.[] | select(.state == "CHANGES_REQUESTED")] | if length == 0 then "NONE" else (sort_by(.submitted_at, .id) | last | .id | tostring) end')
echo "$REVIEW_ID"   # → 31（引用符なし）

# --json だけなら外部 jq は不要
kaji pr review-comments 7 --json id,in_reply_to_id   # → [{"id":1,"in_reply_to_id":null}, ...] を 1 行で

# 評価順序は「絞ってから --jq」
kaji pr reviews 7 --json id,state --jq 'length'      # → 全件数
kaji pr reviews 7 --json id --jq 'map(.state)'       # → 全要素 null
```

## 制約・前提条件

- `gh api --paginate --slurp` が必要（`gh` 2.48 以降で `--slurp` を提供）。既に `providers/github.py` と `codex_review_poll.py` が同じ指定を使っており、新しい依存ではない
- `gh` は `--slurp` と `--jq` を併用できないため、`--jq` は `gh` に渡さない（[gh api マニュアル](https://cli.github.com/manual/gh_api)）
- `--jq` 指定時だけ外部 `jq` を必須にする。`--json` だけ・フラグなしでは `jq` を要求しない（保守者決定）
- 全ページを取り込んでから出力するため、件数に比例してメモリを使う。レビュー・inline comment は PR あたり高々数百件で問題にならない
- 対象は `reviews` / `review-comments` のみ。`kaji pr` の他の subcommand は変えない（Issue スコープ境界）

## 変更スコープ

| ファイル | 変更 |
|----------|------|
| `kaji_harness/commands/pr.py` | `_forward_pr_api_list` を全ページ取得 + Python 側の項目選択 + 外部 `jq` 適用 + 出力整形に変更。`--jq` の help 文言に外部 `jq` を使うことを追記 |
| `kaji_harness/commands/output.py` | `_compose_json_and_jq` の利用箇所は `pr.py:197` だけ（`grep -rn _compose_json_and_jq kaji_harness` で確認）。本修正で未使用になるため関数を削除する。直接 import するテストは 2 ファイルにあり、両方とも削除する: `tests/test_cli_main.py:696–719` の `TestComposeJsonAndJq`（4 件）と `tests/test_cli_main_characterization.py:288–305` の 4 分岐。そこで固定していた評価順序（項目選択 → 式）と空式の扱いは、呼び出し境界のテスト（下記 Small / large_local）に引き継ぐ |
| `.claude/skills/pr-fix/SKILL.md` | Step 1.3 の「最初の 1 ページだけを返す」説明、`FULL_PAGE` 判定、`abort_full_page`、30 件 ABORT の手順を削除。取得失敗（非 0）なら ABORT、成功なら件数にかかわらず対応付けを進める記述にする |
| `.claude/skills/_shared/rebuttal.md` § 1.2 | `pr-fix` 行の「1 ページ（30 件未満）に収まることを確かめたうえで（収まらなければ ABORT）」を、「レビューと inline comment を全ページ取得し（取得に失敗したら ABORT）」に置き換える |
| `docs/cli-guides/github-mode.md` / `github-mode.ja.md` | 全ページ取得と、`--jq` が外部 `jq` を使う（`--json` だけなら不要）ことを追記 |
| `tests/` | 下記「テスト戦略」 |

## 方針

`codex_review_poll._gh_api` / `providers/github.py._gh_json_slurp` と同じ「`--paginate --slurp` → 1 段平坦化」を使う。
参考実装 `8eef475`（`feat/591`）の骨格を流用するが、次の 2 点は保守者決定と完了条件に合わせて変える。

1. `8eef475` は `--json` だけでも `jq` を要求していた → `--json` の項目選択は Python で行い、`jq` は `--jq` 指定時だけ要求する
2. `8eef475` は `jq -r -c` で出力していた → `null` が `null\n` になり完了条件 6（`\n`）に反する。`jq -c` の出力を Python で整形する

```text
_forward_pr_api_list(pr_id, path_suffix, json_fields, jq_expr, repo_override):
    # 引数解析（_dispatch_pr_builtin）: --json の空項目と、識別子でも JSON 文字列リテラルでもない項目名 → 2（gh を呼ばない）
    #   --json の各項目: 識別子ならそのまま、JSON 文字列リテラルなら json.loads でデコードしたキー名
    PR_ID 検証 / gh 存在確認 / repo 検出            # 既存のまま
    if jq_expr is not None and which("jq") is None: # 空文字の --jq も明示指定として確認する
        stderr: jq が必要、導入を案内 ; return 3    # gh を呼ぶ前に止める
    proc = run(["gh", "api", "--paginate", "--slurp", path], stdout=PIPE)  # stderr は端末へ
    if proc.returncode != 0: return proc.returncode # stdout は捨てる（一部を出さない）
    items = flatten_pages(proc.stdout)               # 不正な形 → stderr ; return 3
    if json_fields: items = [{f: item.get(f) for f in json_fields} for item in items]
    if jq_expr is None or jq_expr == "":             # 空の --jq は jq 確認済みのうえで評価を省略
        stdout: json.dumps(items, 1 行, ensure_ascii=False) + "\n" ; return 0
    jq = run(["jq", "-c", <jq_expr を option と誤認させない渡し方>], input=json.dumps(items), stdout=PIPE)
    if jq.returncode != 0: return 1                  # jq の stderr は端末へ。stdout は捨てる
    stdout: format_jq_lines(jq.stdout) ; return 0
```

- `flatten_pages` と `format_jq_lines` は副作用のない関数に切り出し、Small テストの対象にする
- 項目選択はトップレベルのキーだけ（`--json` は従来もトップレベルの項目名だけを受け付けた: `{f: .f}`）。要素がオブジェクトでない場合は
  「想定外の形」として 3 を返す（従来は `gh` 内蔵 jq がエラーで 1。API の一覧要素は常にオブジェクトのため実際には起きない）
- 式が `-` で始まっても `jq` のオプションと解釈されないよう渡す（`--` は `jq` 1.7 未満で扱いが不安定なため、渡し方は実装で確認する）
- 標準出力は成功が確定してから一度に書く。これで途中ページの失敗・`jq` の失敗のどちらでも一部の結果を出さない
- `pr-fix` Step 1.3 の bash ブロック（`# rebuttal: pr-fix-external-review`）は、`REVIEW_ID` の取得から `if length >= 30 then "FULL_PAGE" else ... end` を外し、
  `ROOT_COMMENTS` の取得からも同じ分岐と `[ "$ROOT_COMMENTS" != "FULL_PAGE" ]` を外す。`|| REVIEW_ID=""` / `|| abort_mapping` による
  取得失敗時の ABORT はそのまま残す

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| 全ページをまとめた配列への `--json` / `--jq` の適用方法 | `--json` は Python 側で項目選択し外部 `jq` に依存しない。`--jq` 指定時だけ外部 `jq` を使い、無ければ非 0 で終了して導入を案内する。`gh` 内蔵 jq をページごとに当てる方式は採らない | 保守者の決定（Issue #597 本文「重要判断」、2026-11-29、選択肢「`--jq` だけ外部 jq」/「外部 jq を全体で必須」/「設計に任せる」から選択） | Python の項目選択はトップレベルキー・欠けた項目は `null`。`jq` 不在の判定は `gh` を呼ぶ前に行う |
| `--json` 項目名の受理範囲 | 修正前に受け付けた名前（jq の識別子と、二重引用符の文字列リテラル）だけを受け付け、それ以外は非 0・stdout 空 | Issue #597 完了条件 3（出力は修正前と同じ形）と review-design 指摘 2（修正前の受理範囲の実測） | 境界を `^[A-Za-z_][A-Za-z0-9_]*$` に固定（実測で `if` / `_a` / `__loc__` は 0、`user.login` / `not-a-field` / `1a` / `a-b` は 1）。引用符付きは `json.loads` でデコードしたトップレベルキー名にする（verify-design 退行 1 の実測: `'"id"'` / `'"user.login"'` は 0）。拒否時の終了コードを 2 にするのは **AI の仮定**（既存の `--json` 検査に揃える。検査先: verify-design / review-code） |
| 空の `--jq` | 明示指定として外部 `jq` の存在を確認し（無ければ 3・導入案内）、存在すれば式の評価を省略する | 保守者決定（`--jq` 指定時だけ外部 `jq`、無ければ非 0 で案内）と Issue 完了条件 8。修正前の挙動（`--jq=` / `--json id --jq=` が 0）は review-design 指摘 1 の実測 | 空文字の式は `jq` に渡さない（`jq` 1.7 は空プログラムで 3）。空白だけの式は修正前も 1 だったため特別扱いせず `jq` に渡す |
| 全ページの取得方式 | `gh api --paginate --slurp` で取得して 1 段平坦化 | Issue #597「対応の方向」（`codex_review_poll._gh_api` と同じ方式）。既存実装 `providers/github.py._gh_json_slurp` も同方式 | ページが配列でない場合は平坦化せず「想定外の形」として 3 を返す（`_gh_json_slurp` は非配列ページをそのまま追加するが、一覧 API のページは常に配列なので厳格にする） |
| `--jq` の stdout 形式 | 文字列は引用符なし・`null` は空行・それ以外は 1 行 JSON・各結果の後に改行 | Issue #597 完了条件 6（修正前の実測値を例として固定） | `jq -c` の出力を Python で行ごとに整形する方式を採用（`jq -r -c` は `null` を `null` と出すため不可）。小数の 2 桁表示と HTML エスケープは契約外として再現しない（**AI の仮定**: 完了条件が固定していない差で、対象 API に小数フィールドが無く skill は JSON をパースして読む。検査先: review-design / review-code） |
| 失敗時に一部の結果を出さない | stdout を取り込み、成功が確定してから一度に書く | Issue #597 完了条件 2・7 | `jq` の式エラー時も stdout を出さない（完了条件は取得失敗と `jq` 不在を固定。式エラーへの拡張は **AI の仮定**: 一部出力を避ける同じ理由。検査先: review-code） |
| 終了コードの値 | `jq` 不在・応答の形が想定外 → 3、`jq` の式エラー → 1、`gh` 失敗 → `gh` の終了コード | 完了条件は「非 0」のみ固定。**AI の仮定**: 3 は既存の `gh` 不在（`EXIT_RUNTIME_ERROR`）と揃える。式エラーの 1 は修正前（`gh` 内蔵 jq のエラー）の実測値を保つ。skill は非 0 かどうかだけを見る（`\|\| abort_mapping`）ため誤っても安く直せる two-way door。検査先: review-design / review-code | `jq` の終了コード（1.7 で構文エラー 3・実行時エラー 5）をそのまま返さない。5 は kaji の `EXIT_AUTO_RECOVERY_LIMIT` と衝突するため |
| フラグなしの出力 | まとめた配列を 1 行 JSON + 改行で出す | **AI の仮定**: 完了条件は形式を固定していない。修正前も非 TTY では `gh` が API の応答本文（1 行 JSON）を出していた。TTY での `gh` の色付き整形は再現しない。検査先: review-design | — |
| `pr-fix` / 共有ルール § 1.2 の扱い | 件数による ABORT と 1 ページ前提の記述を外し、取得失敗（非 0）なら ABORT・成功なら件数を問わず進める | Issue #597 完了条件 9・スコープ境界 | 削除対象: `FULL_PAGE` 分岐 2 か所、`abort_full_page`、説明文 2 か所（`SKILL.md` 127-128 行・141-143 行）、共有ルール 79 行の括弧書き |

one-way door の未決は無い。公開 CLI の stdout 契約・依存（外部 `jq`）・スコープはいずれも Issue 本文の保守者決定と完了条件で固定済み。
AI の仮定は完了条件が固定していない終了コードの具体値・契約外の出力差・フラグなし出力に限られ、いずれも後段で安く直せる。

## テスト戦略

### 変更タイプ

実行時コード変更（`kaji_harness/commands/pr.py`）+ skill instruction 変更（`pr-fix` / 共有ルール）+ docs 変更。

### 再現テスト（bug 固有）

Issue #597 のケース A / B を large_local の回帰テストにする（偽 `gh` が `--paginate` の有無でページを出し分ける）。
修正前のコードでは偽 `gh` が 1 ページ目にだけ式を適用するため Red（ケース A は `2`、ケース B は `[1]` で `31` 欠落。どちらも終了コード 0）、修正後に Green。
実装前 Red は、実装時にこのテストを先に書いて Red を確認する。加えて #591 の実ログ（[issuecomment-7237271622](https://github.com/apokamo/kaji/issues/591#issuecomment-7237271622)）が
同じ OB を直接示しており、bug.md の escape clause の条件も満たす。恒久回帰テスト自体は省略しない。

### Small テスト（`tests/test_cli_main.py` など、subprocess は mock）

- ページ平坦化: 1 ページ・複数ページ・空ページ（`[[]]`）を 1 つの配列にする。JSON でない・外側が配列でない・ページが配列でないときは例外（→ 3）
- `--jq` の出力整形: 文字列（改行入りを含む）・`null`・数値・真偽値・配列・オブジェクト・0 件を、完了条件 6 の形式に変換する
- `gh` の呼び出し引数が `["gh", "api", "--paginate", "--slurp", "repos/<repo>/pulls/<N>/<reviews|comments>"]` で、`--jq` を含まない
- `--json` だけ: `shutil.which("jq")` が `None` でも成功し、`jq` を呼ばずに各要素を指定項目に絞った配列を 1 行で出す。欠けた項目は `null`
- `--json` の項目名（両サブコマンド、`shutil.which("jq")` が `None` の状態で検証）: 無引用符の `user.login` / `not-a-field` / `1a` は 2・stdout 空で `gh` を呼ばない。
  `if` / `_a` / `a1` は受け付け、値の無い要素は `null`。引用符付きの `'"id"'` は `id` を投影し、`'"user.login"'` は値の無い要素で `{"user.login":null}`、
  `'"id","user.login"'` は `{"id":1,"user.login":null}` に絞る
- 空の `--jq`（両サブコマンド）: `jq` がある場合、`--jq=` はフラグなしと、`--json id --jq=` は `--json id` だけと同じ出力で 0、`jq` は呼ばない。
  `shutil.which("jq")` が `None` の場合、`--jq=` / `--json id --jq=` とも 3・stdout 空・stderr に `jq` の案内があり、`gh` を呼ばない
- 評価順序（削除する `TestComposeJsonAndJq` の引き継ぎ）: `--json id,body --jq '.[]'` で `jq` に渡る入力が `[{"id":..,"body":..}]` の配列、式が `.[]` だけ
- `--jq` 指定で `jq` が無い: 3 で終了し、stdout は空、stderr に `jq` の案内があり、`gh` を呼ばない
- `--json` + `--jq`: `jq` に渡る入力が絞った後の配列で、式はユーザーの式だけ（既存 `test_argv_contains_repo_path_and_composed_jq` を置き換え）
- `gh` 非 0: その終了コードを返し、stdout は空（`gh` が途中まで出力していても出さない）
- `jq` 非 0: 1 を返し、stdout は空
- 既存テストの更新: `tests/test_cli_main.py` の `reviews -q .[].state` の argv 検査（847 行付近）・合成 jq の検査、
  `tests/test_dispatcher.py` の `review-comments` argv 検査（`cmd[:3]` → `--paginate --slurp` を含む形）、
  `tests/test_skill_migration.py` の `test_review_comments_invokes_gh_with_composed_jq`（`8eef475` の差分の形が参考）

### Medium テスト

単独の Medium は追加しない。このコマンドの結合点は subprocess（`gh` / `jq`）だけで、mock で閉じる部分は Small、
実プロセスとの結合は下の large_local が担う（testing-size-guide の定義で subprocess ありは large_local）。DB・ファイル I/O の結合は無い。

### Large テスト（large_local: subprocess あり・ネットワーク無し）

- **CLI の回帰テスト（新規）**: 一時ディレクトリに、`KajiConfig` がロードできる最小の `.kaji/config.toml` を置く。
  `[paths]`（必須の `artifacts_dir` / `skill_dir`。`kaji_harness/config.py:240–258` の検証を通る値と、実在するディレクトリ）、
  必須の `[execution]`（必須キー `default_timeout`。verify-design の実測で空の `[execution]` は設定エラー、`default_timeout = 60` でロードできた）、`[provider] type = "github"` と `[provider.github] repo` を含める（具体的な最小形は既存テストの config fixture に合わせて実装で確定）。
  PATH の先頭に偽 `gh` を置き、実際の `kaji` CLI（subprocess）と実際の `jq` を通す。偽 `gh` の動作:
  - `--paginate --slurp` 付き（修正後の経路）: 全ページを `[[...],[...]]` で出す
  - `--paginate` なし（修正前の経路）: 1 ページ目（先頭 30 件）に、`--jq <expr>` があれば `jq -r -c <expr>` を適用した結果を、無ければ 1 ページ目の配列を出す
  - `FAIL_ON_PAGE` 指定時: 1 ページ目を出力してから非 0 で終了する
  - 修正前の CLI でケース A が `2`、ケース B が `[1]`（どちらも終了コード 0）になることを実装前 Red として確認する（review-design で同じ条件の実測あり）
  - ケース A / B（上記の再現テスト）を両サブコマンドで確認
  - `--jq` の配列全体を見る式: 31 件以上で `length` が全件数、`sort_by(...) | last` が 2 ページ目の要素
  - `--json id,state --jq 'length'` が全件数、`--json id --jq 'map(.state)'` が全要素 `null`
  - stdout のバイト列: `--jq '"42"'` → `42\n`、`'"a\nb"'` → `a\nb\n`、`'null'` → `\n`、`'{a:1,b:"x"}'` → `{"a":1,"b":"x"}\n`（両サブコマンド）
  - 途中ページの失敗: 非 0 で終了し、stdout が空
  - `jq` が無い PATH で `--jq` → 非 0・stdout 空・案内あり。同じ PATH で `--json` だけ → 成功
- **`pr-fix` Step 1.3 の検証例（完了条件 8）**: `tests/test_skill_rebuttal_markers.py` の `_run_pr_fix` は、今は偽 `kaji` が `.[:30]` で 1 ページ目を真似ている。
  これを「配列全体に `jq -c` を当て、上記の整形と同じ形で出す」偽 `kaji` に替えるか、実際の `kaji` CLI + 偽 `gh` に替える（どちらにするかは実装で選ぶ。
  後者なら CLI と skill の結合まで確かめられる）。そのうえで:
  - `test_pr_fix_aborts_when_reviews_fill_first_page` / `test_pr_fix_aborts_when_review_comments_fill_first_page`（30 件 ABORT 前提）を削除し、
    「最新の Changes Requested がレビュー ID 31（2 ページ目）にあり、`pull_request_review_id == 31` の根コメントが 2 ページ目にもあるとき、
    `REVIEW_ID` が引用符なしの `31` で数字の検査を通り、`REVIEW_BODY` と 2 ページ目の根コメントを含む `ROOT_COMMENTS` まで ABORT せずに進む」テストに置き換える
  - 取得失敗（`FAIL_ON` で非 0）なら ABORT する既存テストは残す
- **skill 文言テスト**: `tests/test_skill_rebuttal.py` 264-267 行の「最初の 1 ページ（既定 30 件）だけを返す」「`if length >= 30 then`」の存在検査と
  `assert "全ページ" not in text` を反転し、30 件 ABORT の記述が無いこと・全ページ取得を前提とすることを確かめる。
  `tests/test_skill_rebuttal_markers.py` 456 行の `_FAKE_KAJI` コメント（「--paginate なしで呼ぶ」）も更新する

### 実 GitHub API（large_forge）を追加しない理由

実 API で 31 件以上のレビューを持つ PR を恒久 fixture として用意するには、実リポジトリに 31 件以上のレビューを投稿する外部副作用が要る。
検証対象は「`gh` が返したページを kaji がどうまとめて整形するか」で、`gh api --paginate --slurp` 自体の挙動は既に `providers/github.py`・
`codex_review_poll.py` の本番経路で使われている。偽 `gh` を使う large_local で回帰検出に必要な情報は得られ、実 API の恒久テストは情報をほとんど増やさない。
代わりに実装時の変更固有検証として、既存の PR に対して `kaji pr reviews <pr>` / `kaji pr review-comments <pr> --jq 'length'` を読み取り専用で 1 回実行し、
実 `gh` の `--paginate --slurp` 出力を正しくまとめることを確認する（証跡は review-code 向けの報告に載せる）。

### 長時間 acceptance の配置

該当なし。検証はすべて `make check` 内の pytest（偽 `gh` を使う subprocess テストを含め 1 本あたり数秒）と、実 API への読み取り 1 回で、
nested workflow・外部 agent・fresh 環境の反復を含まない。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| docs/adr/ | なし | 新しい技術選定なし（`--paginate --slurp` は既存方式、外部 `jq` は skill で既に使用） |
| docs/ARCHITECTURE.md | なし | アーキテクチャ変更なし |
| docs/dev/ | なし | workflow・開発手順は変わらない |
| docs/reference/ | なし | API 仕様・規約の変更なし |
| docs/cli-guides/github-mode.md | あり | 全ページ取得と、`--jq` が外部 `jq` を使う（`--json` だけなら不要）ことを追記（完了条件 10） |
| docs/cli-guides/github-mode.ja.md | あり | 英語版と同じ内容を追記（`8eef475` も両方を更新していた） |
| AGENTS.md / CLAUDE.md | なし | 規約変更なし |
| .claude/skills/pr-fix/SKILL.md・.claude/skills/_shared/rebuttal.md | あり | 30 件 ABORT の削除（完了条件 9。変更スコープ参照） |
| .claude/skills/pr-verify/SKILL.md・.claude/skills/review/SKILL.md | なし | `--jq '.[] \| {...}'` などで要素を 1 件ずつ読むだけで、全件になっても手順は変わらない |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| GitHub REST: List reviews for a pull request | https://docs.github.com/en/rest/pulls/reviews#list-reviews-for-a-pull-request | `per_page` の既定は 30、`page` でページを指定する。古い順に返る |
| GitHub REST: List review comments on a pull request | https://docs.github.com/en/rest/pulls/comments#list-review-comments-on-a-pull-request | 同じく `per_page` 既定 30 のページ付き一覧 |
| gh api マニュアル | https://cli.github.com/manual/gh_api | `--paginate`: 全ページを順に取得する。`--slurp`: `--paginate` と併用し、全ページを 1 つの外側配列に包む。`--slurp` は `--jq` / `--template` と併用できない |
| jq 1.7 マニュアル | https://jqlang.org/manual/v1.7/ | `-c`（compact）は各結果を 1 行に出す。`-r` は文字列を引用符なしで出すが `null` は `null` と出す |
| 現行実装 | `kaji_harness/commands/pr.py:175-204`（`89f111e`） | `_forward_pr_api_list` が `--paginate` なしで `gh api` を呼び、`--json` / `--jq` を `gh --jq` に渡している |
| 合成関数 | `kaji_harness/commands/output.py:12-28` | `--json` → `[.[] \| {f: .f}]`、併用時 `[.[] \| {f: .f}] \| <expr>`（維持すべき評価順序の正本） |
| 既存の全ページ取得 | `kaji_harness/providers/github.py:201-226`、`kaji_harness/scripts/codex_review_poll.py:533-558` | `gh api --paginate --slurp` → `json.loads` → 1 段平坦化 |
| 参考実装 | commit `8eef475`（`feat/591`） | 全ページ取得と平坦化の骨格。`--json` だけで `jq` を要求する点と `jq -r -c` の出力は本設計で変更 |
| #591 の再現記録 | https://github.com/apokamo/kaji/issues/591#issuecomment-7237271622 | 30 件で区切った応答で、ID 31 の代わりに 2 が選ばれ、根コメント ID 31 が欠け、どちらも終了コード 0 |
| `gh` 内蔵 jq の出力実測（`gh 2.100.0`、2026-11-29、`gh api repos/apokamo/kaji/pulls/603/reviews --jq <expr> \| od -c`） | 本設計作成時の実測 | `null` → `\n`、`"a\nb"` → `a\nb\n`、`1.5` → `1.50\n`、`{a:"<x>&"}` → `{"a":"<x>&"}\n`、式エラーは終了コード 1 |
| 外部 `jq` の出力実測（`jq-1.7`） | 本設計作成時の実測 | `jq -c` + 行ごとの整形で `"42"` → `42\n`、`"a\nb"` → `a\nb\n`、`null` → `\n`、`{a:1,b:"x"}` → `{"a":1,"b":"x"}\n`。`jq` の終了コードは構文エラー 3・実行時エラー 5 |
| `pr-fix` Step 1.3 | `.claude/skills/pr-fix/SKILL.md:127-188` | `FULL_PAGE` 分岐、`abort_full_page`、`case "$REVIEW_ID" in ''\|NONE\|*[!0-9]*) abort_mapping` |
| 共有ルール § 1.2 | `.claude/skills/_shared/rebuttal.md:79` | `pr-fix` 行の「1 ページ（30 件未満）に収まることを確かめたうえで（収まらなければ ABORT）」 |
| テスト規約 | `docs/dev/testing-convention.md`、`docs/reference/testing-size-guide.md` | subprocess あり・ネットワーク無しは `large_local` |

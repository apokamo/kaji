# ADR 014: workflow の step は tier を宣言し、担当はプロファイルで選ぶ

## ステータス

提案（2026-12-06、Issue #612）— この文書を含む PR を人間が merge した時点で承認とみなす。
[ADR 011](011-workflow-overlay-single-layer.md)（単層 overlay）を置き換える（Supersedes ADR 011）。

## コンテキスト

kaji の標準 workflow は step ごとに `agent`・`model`・`effort` を直接書いていた。そのため次の問題があった。

- Codex を使わない開発者は、最初の Codex の step で止まる。
- 値だけが違う variant（`dev-thorough`・`dev-thorough-codex`・`docs-codex`・`docs-thorough-codex`）を
  複製して持ち、step を変えるたびに同期が要る。ADR 011 の実測でも、variant 間の差は
  `effort`・`model`・`agent` などの値だけで、`steps`・`cycles`・`on` 遷移の差はゼロだった。
- モデルの世代を上げるとき、すべての YAML を直す必要がある（YAML の anchor はファイルをまたげない）。

ADR 011 は variant を「base + overrides」の差分ファイルで表す案だったが、差分ファイル自体が残り、
「開発者ごとに手元で使えるエージェントを選ぶ」ことを表せない。

## 決定

1. step は `tier:`（役割と相対の強さの区分）だけを書くか、`agent`・`model`・`effort` の 3 つすべてを
   直接書く（担当の固定）か、どれも書かない（`exec:` の step と `exec_script` の skill の step）。
   `tier:` と直接のキーの混在、直接のキーの部分指定は workflow の読み込み時のエラーにする。
2. tier から `agent`・`model`・`effort` への対応は、repository の `.kaji/config.toml` の
   `[profiles.<profile>.tiers.<tier>]` に名前付きのプロファイルとして書く。kaji 本体は tier 名の一覧・
   既定の対応表・モデル名を持たない。tier を使う workflow でプロファイルが選ばれていなければエラーにする。
3. 使うプロファイルは `kaji run --profile` ＞ `config.local.toml` の `[execution] profile` ＞
   `config.toml` の `[execution] profile` ＞ `default` という名前のプロファイル、の順で選ぶ。
   `config.local.toml` はプロファイルを選ぶだけで、定義はできない（`[profiles]` を書くと読み込みエラー）。
4. `kaji validate` は `--profile` が無ければ共有の設定のすべてのプロファイルで確かめ、誤りにプロファイル名を付ける。
   `--show-resolved` で当てはめた後の表を出す。`kaji run` は開始時に同じ表を出し、
   `runs/<run_id>/profile.json` にプロファイル名と当てはめた後の全 step の値を残す。
5. 自動の再開（`kaji recover`・`kaji watch retry`・series の再開）は、元の run の記録にある
   プロファイル名だけを `--profile` で引き継ぎ、対応の中身は再開の時点の設定から読む。
6. 再開の時点の対応で、保存済みの session を作った agent と resume する step の agent が違えば、
   agent を起動する前に止める。生成元の agent を `session-state.json` の `session_agents` に記録し、
   記録の無い session は互換性不明として同じく止める。

kaji 自身の標準 tier は `create-strong`・`create-standard`・`check-strong`・`check-standard`・`routine` の 5 つで、
プロファイルは `default`・`claude-only`・`codex-only`・`thorough`・`thorough-swapped`・`swapped` の 6 つ。
値だけが違った 4 本の variant は削除し、プロファイルで置き換えた。

## 結果

- step の構成は 1 つの YAML だけで保守する。担当の入れ替えと品質優先の実行は、プロファイルの選択で行う。
- モデルの世代を上げるときは `.kaji/config.toml` の対応を 1 か所直す。
- tier を使う標準 YAML を取り込む他の repository は、`.kaji/config.toml` に `[profiles]` を足す必要がある
  （CHANGELOG の Migration）。直接形の YAML は今までどおり動くが、`agent` だけなどの部分指定はエラーになる。
- 機能の導入前に保存された session を resume する step は止まるので、生成元の step から `--from` でやり直す。

## 代替案

| 代替案 | 採らなかった理由 |
|---|---|
| ADR 011 の単層 overlay（base + overrides） | 差分ファイルが残り、開発者ごとの選択を表せない |
| YAML の anchor（`x-models`）でモデルをまとめる | anchor はファイルをまたげず、開発者ごとの選択も表せない |
| kaji 本体に既定の tier 対応表を持たせる | モデル名は repository ごとの運用判断。本体に持つと全 repository の既定が暗黙に変わる |
| `config.local.toml` の `[profiles]` を警告して無視する | 無視すると「選んだ名前が無い」という別の場所のエラーになり原因が分かりにくい |

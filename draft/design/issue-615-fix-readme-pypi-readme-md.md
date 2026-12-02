# [設計] PyPI のページで README.md のファイルへの相対リンクが動かない

Issue: #615

## 概要

PyPI のプロジェクトページ（https://pypi.org/project/kaji/ ）に表示される `README.md` で、repo 内のファイル・ディレクトリへの相対リンクが PyPI 配下の存在しない URL に解決される。`README.md` の相対リンクとページ内リンクを GitHub の絶対 URL に書き換え、相対リンクが再び入らないことを恒久回帰テストで検査する。

## 背景・目的

PyPI は kaji を初めて知る人の入口の 1 つ（README 冒頭の PyPI バッジ、`pip install` / `uv tool install` の導線）である。そこで日本語版・デモ動画（MP4）・各ドキュメントへのリンクが壊れていると、訪問者が試す判断の材料に届かない。

### Observed Behavior（OB）

Issue 本文「Observed Behavior」を正本とする（2 回の review-ready を経て確定済み）。要点:

- 保守者の報告（2026-12-02）: PyPI のページで、冒頭の `Japanese` のリンクと `Watch the terminal demo (MP4)` のリンクがエラーになる。
- 公開中の v0.27.0 では `README.md` の 3 行目 `[Japanese](README.ja.md)` と 13 行目 `<a href="docs/assets/demo.mp4">` が、`https://pypi.org/project/kaji/README.ja.md` / `https://pypi.org/project/kaji/docs/assets/demo.mp4` に解決される（review-ready で公開ページを確認済み）。
- ページ内リンク（`#quick-start` など）は main `139b5b8` で追加されたもので v0.27.0 には無い（`git show v0.27.0:README.md | grep -n -E '\]\(#'` が 0 件）。review-ready の検証では、Warehouse と同じ readme-renderer 46.0 / comrak 0.0.16 で描画すると `user-content-` 付きの見出し id が `#quick-start` 等の href と対応した。**ページ内リンクは障害として扱わず**、絶対 URL 化はリンクの形をそろえる保守者の方針として行う（「重要判断 provenance」参照）。

### Expected Behavior（EB）

- `README.md` のリンクは、PyPI でも GitHub でも同じ行き先に移動する。
  - ファイル: `https://github.com/apokamo/kaji/blob/main/<path>`
  - ディレクトリ: `https://github.com/apokamo/kaji/tree/main/<path>`
  - ページ内リンク: `https://github.com/apokamo/kaji#<anchor>`
- 根拠: PyPI は long description をプロジェクトページ `https://pypi.org/project/kaji/` の中に描画するため、相対 URL はこのページを基準に解決される。PyPI は repo のファイルを公開しないので、解決先に目的のファイルは無い。GitHub の絶対 URL なら基準のページに関係なく同じ行き先になる（`pyproject.toml` の `readme = "README.md"` と `[project.urls] Homepage = "https://github.com/apokamo/kaji"`）。

### 再現手順（Steps to Reproduce）

1. 前提: PyPI に公開済みの kaji v0.27.0
2. ブラウザで https://pypi.org/project/kaji/ を開き、Project description 冒頭の `Japanese` と `Watch the terminal demo (MP4)` を押す
3. 観測: `https://pypi.org/project/kaji/README.ja.md` / `https://pypi.org/project/kaji/docs/assets/demo.mp4` に移動し、目的のファイルが表示されない

リポジトリ内での最小再現（PyPI 公開を待たずに確認できる形）: 次のコマンドが main `6521fe4` の `README.md` で相対リンク・ページ内リンクを出力する（Issue の検出コマンド）。

```bash
grep -n -E '\]\((#|[^h)][^)]*)\)|href="[^h]' README.md
```

## 根本原因（Root Cause）

- **なぜ壊れるか**: `pyproject.toml` の `readme = "README.md"` により、`README.md` の本文がそのまま PyPI の long description になる。`README.md` は GitHub 上での閲覧を前提に repo 相対パスでリンクを書いており、GitHub では repo のファイルツリーを基準に解決されるが、PyPI ではプロジェクトページを基準に解決される。PyPI は repo のファイルを配信しないため、解決先が存在しない。
- **いつから**: `readme = "README.md"` は初期構成 `8b36431`（2025-12-27）から。PyPI で壊れる相対リンクは `f591759`（docs: refresh README for public launch。`[Japanese](README.ja.md)`、v0.12.1 以降に含まれる）と `bf3e676`（`docs/assets/demo.mp4`）で入り、`139b5b8`（#581 の README 構成変更）で `docs/...` へのリンクとページ内リンクが増えた。
- **なぜ検出されなかったか**: 既存の品質ゲート `make verify-docs`（`scripts/check_doc_links.py`）は「相対リンクが repo 内の実在ファイルに解決されること」を検査するため、GitHub 上で正しい相対リンクは合格する。`README.md` が PyPI にも載るという条件は、どのゲートにも表現されていない。
- **同じ原因で他に壊れている箇所**: PyPI に載るのは `README.md` だけである（`pyproject.toml` の `readme` は単一ファイル）。`README.ja.md` / `docs/` / `llms.txt` は PyPI に載らず GitHub 上で動くため対象外（Issue「スコープ境界」）。`README.md` 内の対象は下記「変更スコープ」の一覧で全件である。

## インターフェース

公開 CLI / API の変更は無い。変わるのは配布メタデータ（long description）に含まれるリンクの URL だけである。

### 入力

- `README.md`（main `6521fe4` 時点）

### 出力

- 書き換え後の `README.md`（リンク先 URL のみ変更。リンクテキスト・本文・構成は変えない）
- 新規の恒久回帰テスト `tests/test_readme_links.py`

### 変更前 / 変更後の例

```markdown
<!-- 変更前 -->
Language: English | [Japanese](README.ja.md)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](pyproject.toml)
<a href="docs/assets/demo.mp4">Watch the terminal demo (MP4)</a>
**Next:** [Quick start](#quick-start) · [How it works](#how-it-works) ·
| CLI guides | [docs/cli-guides/](docs/cli-guides/) |
([workflow-authoring.md](docs/dev/workflow-authoring.md#ファイル配置))

<!-- 変更後 -->
Language: English | [Japanese](https://github.com/apokamo/kaji/blob/main/README.ja.md)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://github.com/apokamo/kaji/blob/main/pyproject.toml)
<a href="https://github.com/apokamo/kaji/blob/main/docs/assets/demo.mp4">Watch the terminal demo (MP4)</a>
**Next:** [Quick start](https://github.com/apokamo/kaji#quick-start) · [How it works](https://github.com/apokamo/kaji#how-it-works) ·
| CLI guides | [docs/cli-guides/](https://github.com/apokamo/kaji/tree/main/docs/cli-guides/) |
([workflow-authoring.md](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow-authoring.md#ファイル配置))
```

- リンクテキスト（例: `[docs/cli-guides/](...)` の表示文字列）は変えない。
- 他ファイル内のアンカー（`#ファイル配置`、`#migrating-from-tmux`）は URL の末尾にそのまま残す。

### 回帰テストの検査内容（入出力）

テストは `README.md` からリンク先（Markdown の inline / reference link の href、画像の src、HTML 要素の `href` / `src` 属性）を抽出し、次を検査する。HTML は正規表現ではなく HTML パーサで属性として解釈し、属性名が `href` / `src` に一致するもの（大文字小文字を区別しない）を、値の引用符の有無（`"..."` / `'...'` / 引用符なし）にかかわらず抽出する。HTML コメント内のタグ、`data-href` などの別名の属性は抽出しない。

1. **形の規則**: すべてのリンク先が `https://` / `http://` / `mailto:` のいずれかで始まる。それ以外（`README.ja.md` のような相対パス、`#quick-start` のようなページ内だけのリンク、`/docs/...`、`./...`）は違反として行番号付きで報告する。
2. **実在の規則**: `https://github.com/apokamo/kaji/blob/main/<path>` は `<path>` が repo 内のファイル、`https://github.com/apokamo/kaji/tree/main/<path>` は `<path>` が repo 内のディレクトリとして実在する。`#` 以降と `?` 以降を除き、percent-encoding を復号してから判定する。repo ルートの外に解決されるパス（`..` を含む等）は違反とする。
3. **空振り防止**: 抽出結果に `blob/main/` を指すリンクが 1 件以上ある（抽出器が壊れて 0 件になり、規則 2 が素通りすることを防ぐ）。

## 制約・前提条件

- 対象は `README.md` のリンクの形と、それを検査するテストに限る（Issue「スコープ境界」）。`README.ja.md` / `docs/` / `llms.txt` は変えない。
- build 時にリンクを書き換える仕組み（hatch-fancy-pypi-readme 等）は導入しない（Issue「重要判断」）。build-backend は `setuptools.build_meta` のまま。
- 埋め込み動画（`https://github.com/user-attachments/...`）は変えない。
- リンク先の基準 ref は `main` に固定する（Issue の EB で決定済み）。PyPI 上の旧版ページも `main` の最新ファイルを指すことになるが、これは Issue の決定に含まれる帰結として受け入れる。
- テストはネットワークに出ない。GitHub 上で URL が実際に 200 を返すかは検査せず、repo 内のパス実在で代替する（`main` に merge された時点で同じパスが GitHub に存在する）。
- `markdown-it-py` は dev 依存（`pyproject.toml` `[dependency-groups] dev`）に既にあり、`scripts/check_doc_links.py` も使っている。新しい依存は追加しない。

### 受け入れる制約（スコープを広げない）

- ページ内リンクと他ファイルへのアンカー付きリンクが絶対 URL になると、`scripts/check_doc_links.py` はそれらを外部リンクとして扱い、アンカーの実在を検査しなくなる（`EXTERNAL_PREFIXES` で早期 return）。本 Issue の完了条件は回帰テストの検査を「相対リンク・ページ内だけのリンクが無いこと」と「パスの実在（`#` 以降は除く）」と定めているため、アンカー検査はテストに加えない。README の見出しを変えるときにアンカー切れが検出されなくなる点は、実装完了報告に残す。
- `docs/` から README の見出しへのリンク（例: `docs/reference/stability.md` の `../../README.md#update-kaji`）は相対リンクのままで、引き続き `make verify-docs` が検査する。

## 変更スコープ

| ファイル | 変更 |
|----------|------|
| `README.md` | 下表の全リンクを絶対 URL に書き換える |
| `tests/test_readme_links.py`（新規） | 回帰テスト |

`README.md`（main `6521fe4`）の書き換え対象（Issue の検出コマンドの出力と一致。行番号は同 commit 時点）:

| 行 | 現在のリンク先 | 書き換え後の形 |
|----|----------------|----------------|
| 3 | `README.ja.md` | `blob/main/README.ja.md` |
| 7 | `pyproject.toml`（バッジの外側リンク） | `blob/main/pyproject.toml` |
| 8 | `LICENSE`（バッジの外側リンク） | `blob/main/LICENSE` |
| 13 | `docs/assets/demo.mp4`（HTML `href`） | `blob/main/docs/assets/demo.mp4` |
| 51 | `#run-a-workflow` | `https://github.com/apokamo/kaji#run-a-workflow` |
| 53 | `#quick-start` / `#how-it-works` | `https://github.com/apokamo/kaji#quick-start` / `#how-it-works` |
| 54, 492 | `docs/reference/stability.md` | `blob/main/...` |
| 150 | `docs/reference/configuration.md` | `blob/main/...` |
| 161 | `docs/dev/workflow-authoring.md#ファイル配置` | `blob/main/...#ファイル配置` |
| 168, 169 | `docs/guides/python-starter.md` / `typescript-starter.md` | `blob/main/...` |
| 219 | `docs/cli-guides/watch.md` | `blob/main/...` |
| 387 | `docs/cli-guides/interactive-terminal-runner.md#migrating-from-tmux` | `blob/main/...#migrating-from-tmux` |
| 408, 409 | `docs/cli-guides/interactive-terminal-runner.md` / `.ja.md` | `blob/main/...` |
| 471〜477, 479 | `docs/...md`（Documentation 表） | `blob/main/...` |
| 478 | `docs/cli-guides/`（ディレクトリ） | `tree/main/docs/cli-guides/` |
| 483 | `llms.txt` | `blob/main/llms.txt` |

（`blob/main/` / `tree/main/` は `https://github.com/apokamo/kaji/blob/main/` / `https://github.com/apokamo/kaji/tree/main/` の略記。README には完全な URL を書く。）

## 方針

1. **テストを先に書く（Red）**: `tests/test_readme_links.py` を追加し、現行の `README.md` で形の規則（規則 1）が FAIL することを確認する。
2. **README を書き換える（Green）**: 上表のとおりリンク先だけを置換する。行番号に依存せず、検出コマンドとテストの違反一覧で残りが 0 件になるまで置換する。
3. **品質ゲート**: `make check` と `make verify-docs` を通す。

### テストの構成（疑似コード）

```python
# tests/test_readme_links.py
REPO_ROOT = Path(__file__).resolve().parent.parent
GITHUB_BASE = "https://github.com/apokamo/kaji/"
ALLOWED_SCHEMES = ("https://", "http://", "mailto:")
LINK_ATTRS = frozenset({"href", "src"})

class _HtmlLinkCollector(html.parser.HTMLParser):
    # handle_starttag / handle_startendtag で attrs（名前は小文字化済み）のうち
    # 名前が LINK_ATTRS に完全一致し値が None でないものを集める。
    # コメントは handle_comment に渡るため集めない。data-href は名前が異なるので集めない

def extract_link_targets(markdown: str) -> list[tuple[int, str]]:
    """(リンクを含むブロックの開始行 1-based, リンク先) の一覧。コードブロック・inline code は対象外。"""
    # MarkdownIt("commonmark") で parse（html 有効）
    # - inline の children: link_open.attrs["href"], image.attrs["src"]
    # - html_block / html_inline の content: token ごとに _HtmlLinkCollector に feed して href / src
    #   （markdown-it はインラインの <a ...> と </a> を別 token にするため token 単位で feed してよい）
    # 行番号は block token の map（ブロックの開始行）から取る。段落内の正確な行までは求めない
    # markdown-it は href を正規化し非 ASCII を percent-encode する（例: #ファイル配置 -> #%E3%83%95...）

def is_allowed_target(target: str) -> bool: ...          # ALLOWED_SCHEMES で始まるか

def github_repo_path(target: str) -> tuple[Literal["file", "dir"], str] | None:
    # GITHUB_BASE + "blob/main/" -> ("file", path) / "tree/main/" -> ("dir", path)
    # "#" と "?" 以降を除き、urllib.parse.unquote で復号。それ以外の URL は None
```

- 抽出に markdown-it-py を使う理由: バッジの `[![alt](画像URL)](リンク先)` のような入れ子でも外側のリンク先を正しく取り出せ、コードブロック内の例を誤検出しない。`scripts/check_doc_links.py` の `LINK_PATTERN`（正規表現）は入れ子のバッジで内側の画像 URL を拾い、外側の `(pyproject.toml)` を取りこぼす（7・8 行目のバッジが `make verify-docs` で検査されていなかったのはこのため）。
- テスト用の抽出関数はテストモジュール内に置く。製品コード（`kaji_harness/`）や `scripts/` には足さない（README 専用の検査で、他から使われないため）。

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計で行った詳細化 |
|------|------|----------------|--------------------|
| PyPI でリンクを動かす方法 | `README.md` のリンクを GitHub の絶対 URL に直し、テストで相対リンクの再混入を防ぐ。build 時の書き換えは採らない | 保守者の決定（2026-12-02、Issue #615 本文「重要判断」1 つ目） | 書き換え対象の全件表、`blob` / `tree` の対応、アンカーを URL 末尾に残す扱い |
| 対象範囲 | PyPI に載る `README.md` だけを直す | 保守者の決定（2026-12-02、Issue #615 本文「重要判断」2 つ目、「スコープ境界」） | `README.ja.md` / `docs/` / `llms.txt` / 埋め込み動画を変えないことを変更スコープに明記 |
| ページ内リンクの扱い | 障害は未確認だが、同じ絶対 URL の形（`https://github.com/apokamo/kaji#<anchor>`）にそろえる | Issue #615 本文「概要」「Observed Behavior」「Expected Behavior」（review-ready の 2 往復を経て確定。https://github.com/apokamo/kaji/issues/615#issuecomment-7343136329 ） | 51・53 行目の 3 件を対象表に列挙 |
| URL の形（`blob/main` / `tree/main` / repo トップ `#anchor`） | ファイルは blob、ディレクトリは tree、ページ内は repo トップ | Issue #615 本文「Expected Behavior」 | テストの規則 2 で blob はファイル、tree はディレクトリとして実在を検査 |
| 回帰テストの検査内容 | 相対・ページ内だけのリンクが無いこと、`blob/main` / `tree/main` のパス実在（`#` 以降は除く） | Issue #615 本文「完了条件」 | 許可するスキームを `https://` / `http://` / `mailto:` とする。percent-encoding の復号、repo 外パスの拒否、空振り防止（blob リンク 1 件以上）を追加 |
| テストのファイル名・配置 | `tests/test_readme_links.py` | AI の仮定。根拠: `docs/dev/testing-convention.md` § テストファイル命名規約（`test_<domain>.py`）。検査先: `/issue-review-design` | — |
| リンク抽出の方式 | markdown-it-py の token から抽出し、HTML token は標準ライブラリ `html.parser.HTMLParser` で属性として解釈して抽出 | AI の仮定。根拠: 既存 dev 依存で `scripts/check_doc_links.py` と同じ parser。正規表現の `LINK_PATTERN` は入れ子バッジの外側リンクを取りこぼす（本設計で確認）。HTML を正規表現で抽出すると引用符なしの属性を取りこぼし、`data-href` やコメント内のタグを誤検出する（review-design 指摘 1）。`HTMLParser` は新しい依存を要さない。検査先: `/issue-review-design`、`/issue-review-code` | 抽出対象を link href / image src / HTML 要素の `href`・`src` 属性に限定。引用符の有無を問わず、コメントと `data-*` を除外 |
| アンカー実在の検査 | 回帰テストに加えない（受け入れる制約として記録） | AI の仮定。根拠: Issue 完了条件が `#` 以降を検査対象外と定めており、加えるとスコープが広がる。検査先: `/issue-review-design` | 「制約・前提条件 › 受け入れる制約」に検出能力の低下を明記 |

one-way door の未決は無い。公開 CLI / API・データ契約・運用の変更は無く、URL の形と対象範囲は保守者が決定済みである。

## テスト戦略

### 変更タイプ

- docs（`README.md` のリンク先の書き換え）＋ 恒久回帰テストの追加。実行時コード（`kaji_harness/`）の変更は無い。
- `type:bug` の規則と Issue 完了条件により、修正前に FAIL する回帰テストを省略せず追加する。

### Small テスト

テストモジュール内の純粋関数を、文字列入力だけで検証する（ファイル I/O なし）。

- `extract_link_targets`:
  - 入れ子のバッジ `[![alt](https://img...)](pyproject.toml)` から外側の `pyproject.toml` と内側の画像 URL の両方を取り出す（`LINK_PATTERN` の取りこぼしを再現しない）
  - HTML ブロック内の `<a href="docs/x.mp4">` と `<img src="docs/y.png">` を取り出す
  - 引用符なし（`<a href=README.ja.md>`、`<img src=docs/assets/demo.mp4>`）、単引用符（`href='a.md'`）、大文字の属性名（`HREF=...`）を取り出す（見逃し防止）
  - インライン HTML（段落中の `<a href=inl.md>`）を取り出す
  - `data-href="docs/x.md"` と HTML コメント内の `<!-- <a href="c.md"> -->` を取り出さない（誤検出防止）
  - 上記の見逃しケースを設計どおり書き換えた README 相当の文字列に加えると、規則 1 の違反として検出される
  - fenced code block と inline code 内の `[x](y)` を取り出さない
  - reference-style link（`[x][ref]` + `[ref]: docs/a.md`）の href を取り出す
  - 行番号がリンクを含むブロックの開始行と一致する（失敗メッセージから該当箇所を探せる粒度。段落内の正確な行は求めない）
- `is_allowed_target`: `README.ja.md`、`#quick-start`、`/docs/a.md`、`./a.md` を拒否し、`https://...`、`http://...`、`mailto:...` を許可する
- `github_repo_path`: `blob/main/docs/a.md#x?y` → `("file", "docs/a.md")`、`tree/main/docs/cli-guides/` → `("dir", "docs/cli-guides/")`、percent-encoding（`%E3%83%95...`）の復号、`https://github.com/apokamo/kaji#quick-start` や他 repo・他 ref の URL → `None`

### Medium テスト

実 repo の `README.md` を読み、ファイルシステム上の実在を確認する（subprocess・ネットワークなし。`testing-convention.md` の判定基準「ファイル I/O → Medium」）。

- 規則 1: `README.md` の全リンク先が許可スキームで始まる。違反は `README.md:<ブロック開始行>: <リンク先>` の一覧で失敗メッセージに出す
- 規則 2: `blob/main` はファイル、`tree/main` はディレクトリとして repo 内に実在し、repo ルートの外に出ない
- 規則 3: `blob/main` のリンクが 1 件以上ある
- **Red → Green**: 実装前に main `6521fe4` の `README.md` で規則 1 が FAIL（3・7・8・13・51・53 行目ほか）、書き換え後に全件 PASS することを実装報告に記録する

### Large テスト

- 追加しない。理由: 検査対象は repo 内の静的ファイルで、外部 API・subprocess を必要としない。PyPI 上の描画とリンク先の移動は、公開後にしか確認できず CI で再現できないため、Issue の「ワークフロー完了後の確認項目」（PyPI 公開後のブラウザ確認）で扱う。既存の Large テスト `tests/test_check_doc_links.py::TestRealRepo::test_repo_readme_has_no_broken_links` は書き換え後も通る（相対リンクが無くなるため検査対象が減るだけ）。

### 変更固有検証

- `make verify-docs`: `README.md` を含む doc link checker が通ること（完了条件）
- Issue の検出コマンド `grep -n -E '\]\((#|[^h)][^)]*)\)|href="[^h]' README.md` の出力が 0 件
- 任意: `uvx twine check --strict dist/*` 相当の long description 描画確認は既存の release 手順（`.claude/skills/release/SKILL.md`）で行われるため、本 Issue では追加しない

### 長時間 acceptance の配置

該当なし。追加するテストは Small / Medium で秒単位に収まる。nested workflow・外部 agent・fresh 環境での反復を含まない。PyPI 公開後のブラウザ確認は Issue の「ワークフロー完了後の確認項目」にあり、workflow 内の step では実行しない。

## 影響ドキュメント

| ドキュメント | 影響の有無 | 理由 |
|-------------|-----------|------|
| README.md | あり | 本 Issue の変更対象（リンク先のみ） |
| README.ja.md | なし | PyPI に載らない。Issue「スコープ境界」で変更しないと決定済み |
| docs/adr/ | なし | 新しい技術選定なし（build 時書き換えを採らない判断は Issue に記録済み） |
| docs/ARCHITECTURE.md | なし | アーキテクチャ変更なし |
| docs/dev/ | なし | ワークフロー・開発手順の変更なし。README のリンク規則はテストが強制し、失敗メッセージで規則を示す |
| docs/reference/ | なし | API 仕様・規約の変更なし。`docs/reference/stability.md` の README へのリンク（`../../README.md#update-kaji`）は見出しを変えないため影響なし |
| docs/cli-guides/ | なし | CLI 仕様変更なし |
| AGENTS.md / CLAUDE.md | なし | 規約変更なし |
| llms.txt | なし | PyPI に載らない。Issue「スコープ境界」 |

## 参照情報（Primary Sources）

| 情報源 | URL/パス | 根拠（引用/要約） |
|--------|----------|-------------------|
| Issue #615 本文 | https://github.com/apokamo/kaji/issues/615 | OB / EB / 再現手順 / 完了条件 / スコープ境界 / 重要判断（保守者の決定 2026-12-02） |
| review-ready の検証コメント | https://github.com/apokamo/kaji/issues/615#issuecomment-7343136329 | readme-renderer 46.0 / comrak 0.0.16 で `139b5b8:README.md` を描画すると `user-content-` 付きの見出し id が付き、ページ内リンクの href と対応した（ページ内リンクを障害として扱わない根拠） |
| review-ready の再レビュー | https://github.com/apokamo/kaji/issues/615#issuecomment-7343222174 | 公開ページで `Japanese` と MP4 のリンク先が `/project/kaji/README.ja.md` と `/project/kaji/docs/assets/demo.mp4` に解決される |
| PyPI プロジェクトページ | https://pypi.org/project/kaji/ | long description の表示先。相対 URL の基準ページ |
| `pyproject.toml` | `pyproject.toml`（`readme = "README.md"`、`[project.urls] Homepage`、`build-backend = "setuptools.build_meta"`、dev 依存 `markdown-it-py>=3.0`） | long description の元が `README.md` 単体であること、GitHub の repo URL、新規依存が不要であること |
| 既存リンクチェッカー | `scripts/check_doc_links.py`（`EXTERNAL_PREFIXES`、`LINK_PATTERN`、`validate_link`） | 相対リンクを repo 内ファイルとして検証し、`https://` は検査しない。入れ子バッジの外側リンクを `LINK_PATTERN` が取りこぼす |
| テスト規約 | `docs/dev/testing-convention.md` | サイズ判定（ファイル I/O → Medium）、命名規約 `test_<domain>.py` |
| bug 設計ガイド | `.claude/skills/_shared/design-by-type/bug.md` | 修正前に Red になる回帰テストを 1 本以上定義する |
| markdown-it-py（4.2.0、`.venv` で確認） | https://markdown-it-py.readthedocs.io/en/latest/using.html | token stream（`link_open` の `href`、`image` の `src`、`html_block` / `html_inline`）と `map`（ブロックの行範囲）。設計時に `MarkdownIt("commonmark")` で `README.md` を parse し、`options["html"]` が True、リンク先 44 件のうち許可スキーム以外が 29 件（Issue の検出コマンドの対象と一致）、reference-style link の href が取れること、非 ASCII アンカーが percent-encode されることを確認した |
| HTML Standard § Attributes | https://html.spec.whatwg.org/multipage/syntax.html#attributes-2 | 属性値は二重引用符・単引用符・引用符なしのいずれでも書ける（要約）。抽出はこの 3 形式を扱う必要がある |
| Python `html.parser` | https://docs.python.org/3/library/html.parser.html | `handle_starttag(tag, attrs)` の attrs は小文字化された名前と値の組で、値の引用符は除かれる。コメントは `handle_comment` に渡る（要約）。設計修正時に markdown-it-py 4.2.0 の html_block / html_inline token へ適用し、引用符なし・単引用符・大文字名を抽出し、`data-href` とコメント内タグを抽出しないことを実行確認した |
| git 履歴 | `git blame -L3,3 -L13,13 README.md`、`git show v0.27.0:README.md` | 3 行目は `f591759`、13 行目は `bf3e676` で追加。v0.27.0 にページ内リンクは無い |

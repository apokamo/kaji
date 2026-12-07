# [設計] リンク検査器の見出し ID 生成と見出し抽出を GitHub の描画に合わせる

Issue: #624

## 概要

`scripts/check_doc_links.py` の見出し ID 生成（`_slugify()`）と見出し抽出（`_get_headings()`）が GitHub の Markdown 描画と一致しないため、`make verify-docs` が GitHub 上に存在しない節へのリンクを正常と判定する。見出し ID を GitHub と同じ規則で生成し、見出しを Markdown パーサーのトークンから抽出するように直す。

## 背景と目的

### Observed Behavior（OB）

Issue #624 本文の再現コードを実行すると、次の3件をいずれも正常（`validate_all()` が `[]`）と判定する。review-ready の段階でも同じ出力（`hyphen []` / `spacing []` / `fence []`）を再現済み（Issue #624 の review-ready コメント）。

| 対象の本文 | checker が受け入れる fragment | GitHub の実際の fragment |
|---|---|---|
| `# Auto-close keyword avoidance` | `autoclose-keyword-avoidance` | `auto-close-keyword-avoidance` |
| `# Verdict marker contract (producer / consumer)` | `verdict-marker-contract-producer-consumer` | `verdict-marker-contract-producer--consumer` |
| fenced code block 内の `### Manual execution (slash command)` | `manual-execution-slash-command` | なし（code block の内容で見出しではない） |

この誤りに合わせるため、#583（PR #625）は checker が生成する誤った ID と同じ値の明示 anchor を4つ入れた（`docs/dev/shared_skill_rules.md:86`, `:160`、`docs/dev/workflow_completion_criteria.md:29`、`docs/dev/development_workflow.md:114`）。

### Expected Behavior（EB）

- GitHub が見出しに付ける ID（`id="user-content-<slug>"` の `<slug>` 部分）と同じ集合を、checker が見出し ID として扱う。
- GitHub 上に存在しない見出しへの fragment は `missing anchor` として拒否し、存在する見出しへの fragment は受け入れる。
- fenced code block（および indented code block）内の `#` 行は見出しとして扱わない。
- 重複する見出しは GitHub と同じ規則で採番する。

一次資料は GitHub Markdown API（`gh api markdown`、デフォルト mode）の描画結果と [GitHub Docs の節リンクの説明](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links)。本設計の段階で API に投げて得た結果は「GitHub の見出し ID 規則（実測）」節にまとめた。

### 目的

品質ゲート（`make verify-docs`）が、文書・skill の参照先に実際に移動できないリンクを検出できる状態に戻す。あわせて、誤った checker に合わせて入れた明示 anchor 4つを撤去し、リンクを GitHub の本来の見出し ID に直す。

## 再現手順

1. 前提: worktree の repo root で `source .venv/bin/activate` を実行する（ネットワーク不要）。
2. Issue #624 本文「再現手順」の Python スニペットを実行する。3つの一時ファイル組（見出しファイルとリンク元ファイル）を作り、`validate_all([source], root)` を呼ぶ。
3. 観測: `hyphen []` / `spacing []` / `fence []`。期待はいずれも `missing anchor` を1件含むリスト。

## 根本原因

### なぜ壊れているか

1. **`_slugify()` が GitHub の規則と違う**（`scripts/check_doc_links.py:193-208`）
   - `unicodedata.category(c).startswith(("P", "S"))` で句読点を全部消すため、`-`（Pd）と `_`（Pc）まで消える。GitHub は `-` と `_` を残す（`Auto-close` → `auto-close`、`Foo_bar` → `foo_bar`）。
   - `re.sub(r"\s+", "-", ...)` と `re.sub(r"-+", "-", ...)` で空白や `-` の連続を1つにまとめ、さらに両端の `-` を削る。GitHub は空白1文字を `-` 1文字に置き換えるだけで、まとめも両端の削除もしない（`(producer / consumer)` → `producer--consumer`）。
   - 記号だけの見出しを `section` にする。GitHub は空の ID になる。
   - 重複の採番が「元の slug ごとの回数」だけで、採番結果が既存の ID と衝突した場合を扱わない。GitHub は衝突した場合にさらに採番する（後述）。
2. **`_get_headings()` が Markdown の構造を見ていない**（`scripts/check_doc_links.py:171-190`）
   - 行ごとの正規表現 `HEADING_PATTERN`（`^ {0,3}(#{1,6})\s+(.*)$`）で ATX 見出しを拾うため、fenced code block 内の `###` 行も見出しにする。
   - 一方で、GitHub が ID を付ける setext 見出し（`Title\n---`）や、block quote・リスト内の見出しは拾わない。
   - 見出しのインライン要素を解釈しないため、`` `code` `` のバッククォートやリンクの `](x.md)` 部分を ID 生成の入力に混ぜる。GitHub は描画後のテキスト（code の中身、リンクの表示文字列）から ID を作り、画像の alt や raw HTML のタグは含めない。

### いつから

`scripts/check_doc_links.py` を追加した c2d4a66（2026-03-20、#111）から、`_slugify()` と `_get_headings()` の ID 生成・抽出規則は変わっていない。以後の変更（#190 の一連のコミット）は、リンク抽出側の code block 除外だけを扱っている。#190 でリンク抽出には markdown-it-py を使うようにしたが、見出し抽出には同じ扱いを入れていない。

### 同じ根本原因でほかに壊れている所の調査

本設計の段階で、GitHub の規則（後述）と markdown-it-py のトークンによる見出し抽出に差し替えた試作を作り、`make verify-docs` と同じ引数（`docs/ README.md README.ja.md .claude/skills/ AGENTS.md`、170ファイル）に対して実行した。検出は **19件**で、すべて #583 が入れた明示 anchor 4つを指すリンクだった。現在の checker は HTML の `<a id>` を見ないため、これらは「checker の誤った slug と明示 anchor の値が一致する」ことでだけ通っていた。

| 明示 anchor（撤去対象） | 置き場所 | GitHub の見出し ID | リンク元 |
|---|---|---|---|
| `autoclose-keyword-avoidance` | `docs/dev/shared_skill_rules.md:160` | `auto-close-keyword-avoidance` | `docs/guides/git-commit-flow.md:121`、`.claude/skills/issue-implement/references/pre-handoff-review.md:155`、`.claude/skills/issue-small-change-review/SKILL.md:64`、verify-docs 対象外の `.claude/agents/kaji-code-reviewer.md:88`・`.claude/agents/kaji-incident-reviewer.md:129` |
| `verdict-marker-contract-producer-consumer` | `docs/dev/shared_skill_rules.md:86` | `verdict-marker-contract-producer--consumer` | `.claude/skills/` の `i-doc-fix`、`i-doc-review`、`i-doc-update`、`i-doc-verify`、`issue-fix-code`、`issue-fix-design`、`issue-fix-ready`（159行）、`issue-review-ready`（280行）、`issue-verify-code`、`issue-verify-design` の各 `SKILL.md`（10件） |
| `separating-inworkflow-completion-criteria-from-postworkflow-checks` | `docs/dev/workflow_completion_criteria.md:29` | `separating-in-workflow-completion-criteria-from-post-workflow-checks` | `.claude/skills/` の `issue-create`、`issue-design`、`issue-fix-ready`（144行）、`issue-review-ready`（76行）の各 `SKILL.md`（4件） |
| `prehandoff-review` | `docs/dev/development_workflow.md:114` | `pre-handoff-review` | `docs/dev/workflow_guide.md:384`、`docs/dev/workflow_guide.ja.md:376` |

19件以外に、verify-docs の対象内で新たに解決しなくなるものはなかった。

verify-docs の対象外にも、撤去する明示 anchor を指す参照がある。`git grep -nE '#(autoclose-keyword-avoidance|verdict-marker-contract-producer-consumer|separating-inworkflow-completion-criteria-from-postworkflow-checks|prehandoff-review)\b' -- ':!draft/'` で追跡ファイル全体を検索すると、明示 anchor の定義行を除いて **21件**あり、19件に加えて `.claude/agents/kaji-code-reviewer.md:88` と `.claude/agents/kaji-incident-reviewer.md:129`（どちらも `shared_skill_rules.md#autoclose-keyword-avoidance`）が見つかった。明示 anchor を撤去するとこの2件も GitHub 上で解決しなくなるため、この Issue で合わせて直す（計21件）。Issue 本文の「75リンク中22件」は、#583 の HEAD で #583 の変更対象ファイルを GitHub Markdown API の結果と照合した数で、明示 anchor を入れる前の状態と対象ファイルの集合が違う。本設計の19件は現 main（aca3396）の verify-docs 対象全体を対象にした数である。実装時に同じ方法で再集計し、差があれば実装報告に記録する。

試作で、もう1つの差を見つけた。markdown-it-py は SKILL.md 先頭の YAML front matter（`---` で囲んだ部分）の閉じ `---` を setext 見出しの下線と解釈し、front matter の中身を h2 見出しにする。GitHub はファイル表示で front matter を表として描画し、見出しにしない。トークンによる抽出へ切り替えるときに、この偽の見出しを入れないように front matter を除く必要がある。

## GitHub の見出し ID 規則（実測）

2026-12-06〜07 に `gh api markdown -f text='<見出し>'`（デフォルト mode）で得た `id="user-content-<slug>"` の `<slug>`。

| 入力（Markdown） | GitHub の `<slug>` | 確かめた規則 |
|---|---|---|
| `# a  b`（空白2つ） | `a--b` | 空白1文字ごとに `-` 1文字。連続をまとめない |
| `# Foo_bar Baz` | `foo_bar-baz` | 小文字化。`_` は残す |
| `# Auto-close keyword avoidance` | `auto-close-keyword-avoidance` | `-` は残す |
| `# テスト（例）：日本語、句読点` | `テスト例日本語句読点` | 全角の括弧・コロン・読点は消す。かな・漢字は残す |
| `` # `code` and [link](x.md) *em* `` | `code-and-link-em` | 描画後のテキストから作る |
| `# foo` / `# foo` / `# foo-1` / `# foo` | `foo` / `foo-1` / `foo-1-1` / `foo-2` | 重複の採番。採番結果が既存の ID と衝突すると、さらに採番する |
| `# Ünïcode ✨ emoji 🚀 x` | `ünïcode--emoji--x` | 絵文字は消し、前後の空白は残す |
| `# 1.2 Section²` | `12-section` | `.` と上付き数字（No）は消す |
| `# Ⅻ x` | `ⅻ-x` | ローマ数字（Nl）は残す |
| `# ＡＢ１２＿x` | `ａｂ１２＿x` | 全角英数字と全角 `＿`（Pc）は残す |
| `# a<TAB>b`、`# a<U+3000>b — c – d` | `ab`、`ab--c--d` | タブと全角空白は消す（`-` にしない）。ダッシュは消す |
| `# A <br> tag` | `a--tag` | 通常の raw HTML のタグは含めない |
| `# Hi <script>ignored</script> there`、`# a <textarea>t</textarea> <b>bold</b> <style>s</style>` | `hi-scriptignoredscript-there`、`a-textareattextarea-bold-stylesstyle` | GFM の tagfilter 対象のタグ（`script`、`textarea`、`style` など）はエスケープされて文字として表示され、タグの文字列も ID に入る。`<b>` などはタグを除き中身だけを使う |
| `<h2>HTML heading</h2>` の後に `# HTML heading` | `html-heading`、`html-heading-1` | HTML の見出し要素にも ID が付き、Markdown の見出しと文書順で同じ重複採番を共有する |
| `<div>` 内の `<h3>Nested <code>x</code> &amp; y</h3>`、複数行の `<h4 class="c">\nMulti\n</h4>`、段落中の `Text <h2>inline h2</h2> here`、`<H2>Upper</H2>` | `nested-x--y`、`multi`、`inline-h2`、`upper` | HTML 見出しはコンテナ内・段落中・大文字タグでも ID が付く。テキストはタグを除き、実体参照を展開し、前後の空白を除いたもの |
| ``Example `<h2>Ghost</h2>` ``、`Example \<h2>Ghost\</h2>`、`<!-- <h2>Ghost</h2> -->`（いずれも後に `# Ghost`） | `ghost` のみ | インライン code・エスケープ・HTML コメント内の `<h2>` は見出しにならない（verify-design の Regression 1 の実測） |
| `<h2> spaced </h2>` | `-spaced-` | HTML 見出しのテキストも前後の空白を trim しない |
| `# Hi <script>&amp;</script> there`、`# Hi <style>&amp;</style> there` | `hi-scriptscript-there`、`hi-stylestyle-there` | tagfilter 対象のタグの中の実体参照も展開してから ID を作る（verify-design の Regression 2 の実測） |
| ``# a `<script>` b``、`# <SCRIPT>x</SCRIPT>` | `a-script-b`、`scriptxscript` | インライン code 内のタグ文字列も文字として入る。tagfilter はタグ名の大文字・小文字を区別しない |
| `<h2 id="custom">Has id</h2>` | `has-id`（加えて要素に `user-content-custom`） | 自動の ID は `id` 属性があっても付く。`id` 属性の値そのものは、明示 anchor と同じく集めない（重要判断を参照） |
| `# ![img](a.png) after` | `-after` | 画像の alt は含めない |
| `# x &amp; y` | `x--y` | 実体参照は展開後の文字で判定する |
| `# !!!` ×2、`# 💡` | ``（空）、`-1`、`-2` | 記号だけなら空の ID。空も重複採番の対象 |
| setext（`Setext Heading\n---`）、`> # quoted heading`、`- # list heading`、`<details>` 内の空行を挟んだ `# in details` | `setext-heading`、`quoted-heading`、`list-heading`、`in-details` | ATX 以外・コンテナ内の見出しにも ID が付く |
| `# Trailing hashes ##` | `trailing-hashes` | ATX の閉じ `#` は含めない |
| fenced code block 内・4スペース indented code block 内の `#` 行 | （ID なし） | code の内容は見出しではない |
| `# 👩‍💻 Development`（絵文字の間に U+200D）、`# a‌b`、`# x‍y z` | `‍-development`、`a‌b`、`x‍y-z` | ZERO WIDTH JOINER（U+200D）と ZERO WIDTH NON-JOINER（U+200C）は残す（Join_Control。一般カテゴリは Cf）。review-code の Finding 1 の実測 |
| `# a​b`、`# a­b`、`# a﻿b`、`# a⁠b`、`# a‎b` | いずれも `ab` | Join_Control 以外の Cf（ゼロ幅空白・ソフトハイフン・BOM・WORD JOINER・LRM）は消す |
| `# a❤️b`、`# a👍\U0001F3FBb` | `a️b`、`ab` | 異体字セレクタ（U+FE0F、Mn）は残す。記号（So）と肌の色の修飾（U+1F3FB、Sk）は消す |
| `# Ⓐ x`、`# \U0001F130 x`（🄰）、`# \U0001F170 x`（🅰）、`# ⒜ x` | `ⓐ-x`、`\U0001f130-x`、`\U0001f170-x`、`-x` | So のうち Unicode の Alphabetic 性質を持つ文字（丸囲み・四角囲みのラテン文字）は残す。Alphabetic でない So（括弧付きの `⒜`）は消す |

表の `\uXXXX` / `\UXXXXXXXX` は、目に見えない文字や環境で表示が崩れる文字を示す Python の表記。

文字の残し方は、Unicode の UTS #18 Annex C が定める単語構成文字（`\w`）の集合「Alphabetic ∪ 一般カテゴリ Mark ∪ Decimal_Number ∪ Connector_Punctuation ∪ Join_Control」に `-` と空白を加えたものと、上の実測のすべてで一致する。GitHub の旧来の見出し ID 生成（html-pipeline の `TableOfContentsFilter`）も、正規表現 `/[^\p{Word}\- ]/u` に当たる文字を消す実装で、同じ考え方である。重複の採番（衝突しない ID になるまで採番する）は公開ライブラリ github-slugger と一致する。ただし github-slugger は一般カテゴリ Format（Cf）を一律に消すため、U+200C / U+200D の扱いが GitHub の実測と違う。文字の残し方については github-slugger を根拠にしない。

## インターフェース

### 入力

変更しない。`python3 scripts/check_doc_links.py [path...]` の引数、`make verify-docs` の対象、`validate_all(files, repo_root)` / `validate_link(...)` の引数はそのまま。

### 出力

- 終了コードと、エラーメッセージの形式（`<file>:<line>: missing anchor '<fragment>' in <target>`）は変更しない。
- 変わるのは「どの fragment を有効とみなすか」だけ。GitHub に存在する見出し ID を受け入れ、存在しない ID を拒否する。
- モジュール内部の関数（先頭が `_`）は変更してよい。`tests/test_check_doc_links.py` は `_slugify` を直接 import しているため、関数の形を変える場合はテストも合わせて直す。

### 使用例

```python
# 見出し ID の生成（内部関数。名前は実装で決めてよい）
_github_slug("Verdict marker contract (producer / consumer)")
# -> "verdict-marker-contract-producer--consumer"

occurrences: dict[str, int] = {}
[_unique_slug(_github_slug(t), occurrences) for t in ["foo", "foo", "foo-1", "foo"]]
# -> ["foo", "foo-1", "foo-1-1", "foo-2"]

# 見出し抽出: fence 内の "### Manual execution" は含まれない
_get_headings(Path("x.md"), cache)
```

```bash
# 利用者から見た使い方は変わらない
source .venv/bin/activate && make verify-docs
```

## 制約と前提

- 依存を増やさない。見出し抽出には、すでに依存している markdown-it-py（`pyproject.toml`、#190 で導入）を使う。
- GitHub の描画器そのものは手元で実行できない。規則は GitHub Markdown API の実測で裏付け（文字の集合は UTS #18、重複採番は github-slugger と照合）、Small テストに固定値として持つ。
- fragment の照合は従来どおり完全一致（大文字・小文字を区別し、パーセントエンコードを復号しない）。この Issue では扱いを変えない。
- HTML の `<a id>` / `<a name>` は従来どおり見出し ID として集めない（後述の重要判断を参照）。
- リンク抽出側（`_strip_code_segments()` などの code block 除外）は変更しない。
- `draft/design/` は verify-docs の対象外であり、変更しない。

## 方針

### 1. 見出し ID の生成（`_slugify()` の置き換え）

ID の元になる文字列（base slug）を次の手順で作る。

```text
base_slug(text):
    s = text.lower()
    s = s から次以外の文字を削除:
          Unicode 一般カテゴリが L*（文字）/ M*（結合文字）/ Nd / Nl / Pc の文字
          Join_Control の文字（U+200C ZERO WIDTH NON-JOINER、U+200D ZERO WIDTH JOINER）
          Other_Alphabetic を持つ So の文字（U+24B6..U+24E9、U+1F130..U+1F149、
                                             U+1F150..U+1F169、U+1F170..U+1F189）
          "-"、" "（U+0020）
    s = s の " " を 1 文字ずつ "-" に置換（連続をまとめない・両端を削らない）
    return s
```

残す文字の集合は、UTS #18 Annex C の `\w`（Alphabetic ∪ Mark ∪ Decimal_Number ∪ Connector_Punctuation ∪ Join_Control）を Python の `unicodedata` で表したもの。Python の標準ライブラリには Alphabetic 性質がないため、Alphabetic = L* ∪ Nl ∪ Other_Alphabetic と分けて扱う。Other_Alphabetic の文字のうち L* / M* / N* のどれにも入らないのは、Unicode 15.0 の `PropList.txt` では上の So の4範囲だけである（Python 3.12 の `unicodedata.unidata_version` は 15.0.0。その他の Other_Alphabetic は Mn / Mc で、M* に含まれる）。この4範囲と Join_Control の2文字は、名前付きの定数として実装に持つ。

Cf 全体を残してはいけない。U+200B・U+00AD・U+FEFF・U+2060・U+200E は GitHub で消える（実測）。

GitHub が使う Unicode のバージョンは公開されておらず、Python の `unicodedata` のバージョンと一致する保証もない。新しい版で追加・変更された文字の扱いは違いうるが、対象の文書にそうした見出しはないため扱わない。

重複の採番は、ファイルごとに `occurrences: dict[str, int]` を持って次のように行う。

```text
unique_slug(base, occurrences):
    slug = base
    while slug in occurrences:
        occurrences[base] += 1
        slug = f"{base}-{occurrences[base]}"
    occurrences[slug] = 0
    return slug
```

空の base slug も通常の slug として登録する（1つ目は `""`、2つ目以降は `-1`, `-2`）。空の fragment は従来どおり検査しないため、`""` が集合に入っても受け入れ判定には影響しない。従来の `section` への置き換えはやめる。

Python の `str.lower()` と、GitHub（JavaScript の `toLowerCase()` 相当）の小文字化は、トルコ語の `İ` など一部の特殊な文字で異なる可能性がある。対象の文書にそうした見出しはないため扱わない。

### 2. 見出し抽出（`_get_headings()` の置き換え）

行ごとの正規表現をやめ、「Markdown を HTML に描画し、描画後の HTML から見出し要素を文書順に取り出す」2段構えにする。生の Markdown 文字列やトークンの `content` に正規表現を当てない。

1. **描画**: ファイル先頭の YAML front matter（1行目が `---` で、次の `---` または `...` の行まで）を空行に置き換えた本文を、markdown-it-py（`commonmark` プリセット、`html: True`）の `MarkdownIt.render()` で HTML にする。fence 判定用の既存 `_MD_PARSER`（`html: False`）は変更せず、見出し用に別のパーサーを持つ。閉じ行がなければ front matter とみなさない。
   - この段階で Markdown の構造は解決済みになる。fenced / indented code block とインライン code の中身は `<pre><code>` / `<code>` の中でエスケープ（`&lt;h2&gt;`）され、バックスラッシュでエスケープした `\<h2>` も `&lt;h2&gt;` になり、HTML コメントは `<!-- -->` のまま残る。どれも HTML の要素にはならない。
   - Markdown の見出し（ATX・setext・block quote 内・リスト内）は `<h1>`〜`<h6>` に、raw HTML の見出し（`html_block` 内・段落中・`<div>` 内）はそのまま `<h1>`〜`<h6>` として出力される。
2. **見出し要素の取り出し**: 描画結果に下記の tagfilter の置き換えを施してから、標準ライブラリの `html.parser.HTMLParser`（`convert_charrefs=True`）で走査する。処理の順序は「描画 → tagfilter の置き換え → HTMLParser（ここで実体参照を1回だけ展開）」で固定する。描画時にエスケープ済みの code の中身（`&lt;script&gt;`）は置き換えの対象にならず、二重に展開されることもない。
   - `<h1>`〜`<h6>` の開始タグから対応する終了タグまでを1つの見出しとし、その間の文字データ（`handle_data`）を文書順につなげたものを見出しのテキストとする。タグ名の大文字・小文字は HTMLParser が区別しない。コメント（`handle_comment`）は使わない。
   - 実体参照は `convert_charrefs=True` で展開される（`&amp;` → `&`）。画像の alt は属性なので入らない。リンクは表示文字列だけが入る。`<b>` などのタグは捨て、中身の文字だけが残る。
   - GFM tagfilter 対象のタグ（`title`、`textarea`、`style`、`xmp`、`iframe`、`noembed`、`noframes`、`script`、`plaintext`）は、GitHub がエスケープして文字として表示する。これを再現するため、**HTMLParser に渡す前に**、描画済み HTML の中でこれらのタグの開始・終了タグの先頭の `<` を `&lt;` に置き換える（GFM の tagfilter と同じ処理。正規表現 `<(?=/?(?:title|textarea|style|xmp|iframe|noembed|noframes|script|plaintext)(?=[\s/>]|$))`、大文字・小文字を区別しない）。こうすると HTMLParser はこれらを要素ではなく文字データとして扱い、script／style の raw text モードに入らない。中身の実体参照もほかの文字データと同じく `convert_charrefs=True` で1回だけ展開される（`# Hi <script>&amp;</script> there` → テキスト `Hi <script>&</script> there` → `hi-scriptscript-there`）。
   - テキストは trim しない。前後の空白は GitHub でも `-` になり（実測: `![img](a.png) after` → `-after`、`<h2> spaced </h2>` → `-spaced-`）、改行は base slug の規則で消える（`<h4>\nMulti\n</h4>` → `multi`）。
   - HTML 見出しの `id` 属性の値と `<a id>` / `<a name>` は従来どおり集めない。
3. **採番**: 取り出した順に、Markdown 由来・HTML 由来を区別せず同じ `occurrences` で base slug を重複採番する（実測: `<h2>HTML heading</h2>` → `html-heading`、続く `# HTML heading` → `html-heading-1`）。偽の見出しを取り出さないため、後続の見出しの採番もずれない。
4. 生成した slug の集合をファイルごとに `heading_cache` に入れる点は変えない。`HEADING_PATTERN` は使われなくなるので削除する。

本設計の段階で、この手順の試作を「GitHub の見出し ID 規則（実測）」の全例と、verify-design の Regression 1 の3例（``Example `<h2>Ghost</h2>` ``、`Example \<h2>Ghost\</h2>`、`<!-- <h2>Ghost</h2> -->`、いずれも後に `# Ghost`）に当て、すべて GitHub API と同じ ID 列（Regression 1 の3例は `ghost` だけ）になることを確かめた。

### 3. 既存リンクと明示 anchor の修正

- 「同じ根本原因でほかに壊れている所の調査」の表の明示 anchor 4つ（`<a id="..."></a>` の行とその直後の空行の扱いを含む）を削除する。
- 21件のリンク（verify-docs 対象の19件と `.claude/agents/` の2件）の fragment を GitHub の見出し ID に置き換える。修正対象は上記の `git grep` で追跡ファイル全体（`draft/` を除く）から洗い出し、修正後に同じ `git grep` の結果が0件であることを確かめる。
- 実装後に `make verify-docs` を実行し、検出が0件であることを確かめる。verify-docs の対象外である `.claude/agents/` は、`python3 scripts/check_doc_links.py .claude/agents/` を別に実行して検出0件を確かめる（Makefile の対象は変えない）。新たな検出があれば、この Issue で直すか、直せない理由と追跡先（新しい Issue）を実装報告に記録する。

### 4. 変更しないもの

- リンク抽出、外部リンクの扱い、repo 外へのリンクの拒否、パス解決の規則。
- CLI の引数、出力形式、終了コード。

## 重要判断の出所

| 判断 | 方針 | 出所または前提 | 設計での具体化 |
|---|---|---|---|
| 正とする見出し ID | GitHub の描画結果に合わせる | Issue #624 本文「Expected Behavior（EB）」（人の判断）。一次資料として GitHub Markdown API と GitHub Docs の節リンクの説明を指定 | API の実測（本設計「GitHub の見出し ID 規則（実測）」）から、文字の残し方・空白の置換・重複採番・空 ID の扱いを決めた。重複採番は github-slugger と一致することも確かめた |
| 見出し ID に残す文字の集合 | UTS #18 Annex C の `\w`（Alphabetic ∪ Mark ∪ Decimal_Number ∪ Connector_Punctuation ∪ Join_Control）に `-` と空白を加えた集合。Cf のうち残すのは Join_Control の U+200C / U+200D だけ | Issue #624 本文 EB（人の判断）。review-code の Finding 1（GitHub は U+200C / U+200D を残すという API 実測）と、本設計で追加した API 実測（Join_Control 以外の Cf を消し、Alphabetic な So を残す） | 以前の設計の「L* / M* / Nd / Nl / Pc」では、結合絵文字を含む見出しで正しいリンクを拒否し、誤ったリンクを受け入れていた。Python で表すため、Alphabetic を L* ∪ Nl ∪ Other_Alphabetic に分け、L* / M* / N* の外にある Other_Alphabetic（So の4範囲）と Join_Control の2文字を定数として持つ。GitHub の Unicode のバージョンとの違いは扱わない（AI の前提。対象文書に該当がなく、後から安く直せる。review-code で確認する） |
| HTML 見出しと見出し中の HTML の扱い | GitHub の実描画に合わせ、HTML の見出し要素を ID の集合と重複採番に含め、tagfilter 対象のタグは文字として扱う | Issue #624 本文 EB「実在する見出しへのリンクを受け入れる」（人の判断）と、review-design の Finding 2・3 の API 実測 | 本設計「GitHub の見出し ID 規則（実測）」に実測を追加し、抽出方法（Markdown を描画し、tagfilter 対象のタグの `<` を `&lt;` に置き換えてから `html.parser` で見出し要素を文書順に取り出す、tagfilter のタグ一覧）を決めた。verify-design の Regression 2 を受け、tagfilter をタグ文字列の後付けではなく HTMLParser の前の置き換えにした。verify-design の Regression 1 を受け、生の文字列への正規表現をやめた。`<plaintext>` のように以降の全文を文字にするタグや、入れ子の見出しなどの壊れた HTML は GitHub と完全には一致しない可能性がある。対象文書に該当はなく、誤っても後から安く直せる（AI の前提、review-code で確認） |
| fenced code block 内の見出しの扱い | anchor を生成しない | Issue #624 本文 EB・完了条件（人の判断） | markdown-it-py で描画した HTML から見出し要素を取り出し、code block（fenced / indented）とインライン code の中身は描画時のエスケープで除外する |
| 明示 anchor 4つ | 削除し、リンクを GitHub の見出し ID に直す | Issue #624 本文「完了条件」6項目め（人の判断） | 削除対象の位置、置き換え後の ID、リンク元19件を表で特定した |
| 既存のリンク不整合 | 調査し、対応するか追跡先を記録する | Issue #624 本文「完了条件」5項目め（人の判断） | 試作で verify-docs 対象の19件、`git grep` で対象外の `.claude/agents/` の2件（計21件、すべて明示 anchor 起因）と特定し、この Issue で直す。実装時に再集計する |
| `.claude/agents/` を verify-docs の対象に加えるか | 加えない。この Issue では2参照を直し、checker の個別実行で確かめる | AI の前提。根拠: 完了条件が求めるのは参照の修正で、品質ゲートの対象拡張ではない。対象を広げると別の既存不整合が混ざりうる。後から安く足せる。verify-design / review-code で確認する | 実装報告に個別実行の結果を記録する |
| 本 Issue の範囲 | 検査器の不具合と回帰テストを扱う。#583 の英訳とは分ける | Issue #624 本文「重要判断」（人の判断） | 文書側の変更は、明示 anchor の撤去とリンクの fragment 修正に限る |
| HTML の `<a id>` / `<a name>` を anchor として扱うか | 扱わない（従来どおり） | AI の前提。根拠: Issue は対応を求めておらず、明示 anchor を撤去すると verify-docs の対象に `<a id>` / `<a name>` は残らない（`grep -rnE '<a (id\|name)='` で4件のみを確認）。扱いを足すのは後からでも安く直せる。review-design / review-code で確認する | `_get_headings()` は見出し ID だけを返す |
| YAML front matter の扱い | 見出し抽出の対象から外す | AI の前提。根拠: GitHub はファイル表示で front matter を見出しにしない。markdown-it-py にそのまま渡すと SKILL.md の front matter が偽の h2 見出しになることを試作で確認した。誤っていても偽の ID が増えるだけで、後から安く直せる。review-code で確認する | 先頭の `---` から閉じ行までを空行に置き換えてから解析する |
| fragment の照合方法 | 完全一致のまま（大文字・小文字の区別、パーセント復号なし） | AI の前提。根拠: Issue の OB/EB は ID 生成と見出し抽出だけを対象にしており、照合方法は既存の挙動。review-design で確認する | 変更しない |
| 内部関数の名前と分け方 | `_slugify()` を base slug 生成と重複採番に分ける | AI の前提。内部関数で、後から安く直せる。review-code で確認する | テストの import を合わせて直す |

一方向ドア（公開 CLI の契約、永続データ、運用手順の変更）に当たる未決事項はない。CLI の入出力と終了コードは変えない。

## テスト戦略

### 変更の種類

実行時のコード変更（`scripts/check_doc_links.py` の判定規則の変更）と、それに伴う文書のリンク修正。

### 実装前の Red の扱い

bug の再現テストは、実装前に Red を確認する。Issue #624 本文の再現スニペットと review-ready コメントの出力（`hyphen []` / `spacing []` / `fence []`）が OB を直接示す実ログだが、これで代用せず、追加する回帰テストを修正前のコードで実行して失敗することを確かめる（`_slugify` の期待値の変更と、Medium の3例）。

### 実行時のコード変更

#### Small テスト

純粋な関数として、見出し ID の生成と見出し抽出を確かめる。期待値は本設計「GitHub の見出し ID 規則（実測）」の表の値をそのまま使う。

- base slug: `-` と `_` を残すこと、空白を連続のまま `-` にすること（`producer / consumer` → `producer--consumer`、`a  b` → `a--b`）、全角の句読点・絵文字・上付き数字・タブ・全角空白を消すこと、全角英数字・`Ⅻ`・日本語を残すこと、記号だけなら空になること。
- base slug の Unicode の文字規則（review-code の Finding 1 の回帰テスト）: U+200D / U+200C を残すこと（`👩‍💻 Development` → `‍-development`、`a‌b` → `a‌b`）。Join_Control 以外の Cf（U+200B・U+00AD・U+FEFF・U+2060・U+200E）を消すこと（いずれも `ab`）。異体字セレクタ U+FE0F を残し、肌の色の修飾 U+1F3FB を消すこと。Alphabetic な So（`Ⓐ x` → `ⓐ-x`、🄰・🅰）を残し、Alphabetic でない So（`⒜ x` → `-x`）を消すこと。期待値は「GitHub の見出し ID 規則（実測）」の表の値を使う。
- 重複の採番: `foo, foo, foo-1, foo` → `foo, foo-1, foo-1-1, foo-2`。空の slug の採番（`""`, `-1`）。既存テスト `test_duplicate_headings_get_suffix` の `section, section-1, section-2` は維持する。
- 見出し抽出（文字列からの抽出関数、またはファイルを使う場合は Medium）: fenced code block 内・indented code block 内の `#` 行を含めないこと。setext 見出し、block quote 内・リスト内の見出しを含めること。インライン code の中身を含め、リンクは表示文字列だけを使うこと。通常の raw HTML のタグ（`<br>`、`<b>`）と画像の alt を含めないこと。tagfilter 対象のタグ（`<script>`、`<textarea>`、`<style>`）は文字として含めること（`# Hi <script>ignored</script> there` → `hi-scriptignoredscript-there`）。tagfilter 対象のタグの中の実体参照を展開すること（`# Hi <script>&amp;</script> there` → `hi-scriptscript-there`、`style` も同様）。インライン code 内のタグ文字列（``# a `<script>` b`` → `a-script-b`）と大文字のタグ（`# <SCRIPT>x</SCRIPT>` → `scriptxscript`）。HTML の見出し要素（`html_block` 内・`<div>` 内・段落中・大文字タグ・複数行・中のタグと実体参照）を含めること。インライン code 内（``Example `<h2>Ghost</h2>` ``）、バックスラッシュでエスケープしたタグ（`Example \<h2>Ghost\</h2>`）、HTML コメント内（`<!-- <h2>Ghost</h2> -->`）の `<h2>` を見出しにしないこと。これらの後に `# Ghost` が続くとき、ID 列が `ghost` だけになること（偽の ID を作らず、後続の採番をずらさないこと）。前後の空白を trim しないこと（`<h2> spaced </h2>` → `-spaced-`）。HTML 見出しと同名の Markdown 見出しが続くとき、文書順に `html-heading`、`html-heading-1` となること。`id` 属性の値を集めないこと。ATX の閉じ `#` を含めないこと。YAML front matter を見出しにしないこと（閉じ行がない場合は front matter とみなさないこと）。
- 既存の `TestSlugify` のうち、期待値が GitHub と違うもの（`***` → `section`）は GitHub の値（空）に直す。

#### Medium テスト

一時ディレクトリにファイルを作り、`validate_all()` または CLI（`_run()`）で、リンクの受け入れ・拒否を確かめる。

- Issue #624 の3例: 誤った fragment（`autoclose-keyword-avoidance`、`verdict-marker-contract-producer-consumer`、fence 内の `manual-execution-slash-command`）を `missing anchor` として拒否すること。これが修正前に Red になる再現テスト。
- 同じ見出しに対する正しい fragment（`auto-close-keyword-avoidance`、`verdict-marker-contract-producer--consumer`）を受け入れること。fence 内と同じ文字列の見出しがファイル内に実在する場合は受け入れること（fence 内の見出しと実際の見出しを区別できること）。
- 重複見出しへのリンク: `#foo-1` / `#foo-2` を受け入れ、存在しない番号（`#foo-3`）を拒否すること。
- tagfilter 対象のタグを含む見出し: `#hi-scriptignoredscript-there` を受け入れ、`#hi-ignored-there` を拒否すること。`# Hi <script>&amp;</script> there` / `# Hi <style>&amp;</style> there` へのリンクで `#hi-scriptscript-there` / `#hi-stylestyle-there` を受け入れ、余分な `amp` を含む `#hi-scriptampscript-there` / `#hi-styleampstyle-there` を拒否すること。
- 見出しにならない `<h2>`（インライン code 内・エスケープ・HTML コメント内）の後に `# Ghost` があるファイル: `#ghost` を受け入れ、`#ghost-1` を拒否すること。
- HTML 見出しと Markdown 見出しの混在（`<h2>HTML heading</h2>` の後に `# HTML heading`）: `#html-heading` と `#html-heading-1` を受け入れ、`#html-heading-2` を拒否すること。
- Join_Control を含む見出し（review-code の Finding 1 の再現）: `# 👩‍💻 Development` へのリンクで `#‍-development` を受け入れ、`#-development` を拒否すること。`# a‌b` へのリンクで `#a‌b` を受け入れ、`#ab` を拒否すること。修正前の実装（HEAD 47bc6f5）で Red になることを確かめる。
- 既存の `TestAnchors`（`section-one`、自ファイル内の anchor）が引き続き通ること。

#### Large テスト

- 既存の `TestRealRepo`（`@pytest.mark.large`）を使う。3件とも実リポジトリの文書に対して checker を実行し、終了コード0を確かめる。新しい規則の下でリンク19件（verify-docs 対象）を直さないとこのテストが失敗するため、リンク修正の完了をこのテストと `make verify-docs` で確かめる。
- GitHub Markdown API と突き合わせる恒久テスト（`large_forge`）は追加しない。GitHub の描画器はバージョンを固定できず、このリポジトリの外の変更で失敗しうるため。代わりに、実装時の一時的な検証として、変更後の checker が生成する ID を `gh api markdown` の結果と照合する（Small テストの期待値の表を再確認する）。結果は実装報告に記録する。

### 長時間の受け入れの置き場所

なし。入れ子の `kaji run`、外部エージェントを含む dogfooding、作り直した環境での繰り返し受け入れはない。最も長い検証は `make check` と `make verify-docs` で、どちらも通常の実装ステップ内で数分以内に終わる。

## 影響する文書

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術選択はない（markdown-it-py は既存の依存） |
| docs/ARCHITECTURE.md | なし | アーキテクチャは変わらない |
| docs/dev/ | あり | `shared_skill_rules.md`、`workflow_completion_criteria.md`、`development_workflow.md` から明示 anchor を削除する。`workflow_guide.md` / `workflow_guide.ja.md` のリンクの fragment を直す。見出し ID の生成規則を説明した記述は docs/ にない（`grep -rn "check_doc_links\|slug" docs/ README.md AGENTS.md` で確認済み。ヒットは codex の model slug と、starter の `scripts/` 一覧だけ） |
| docs/guides/ | あり | `git-commit-flow.md:121` のリンクの fragment を直す |
| docs/reference/ | なし | 公開 API や規約は変わらない |
| docs/cli-guides/ | なし | kaji CLI は変わらない |
| .claude/skills/ | あり | 「同じ根本原因でほかに壊れている所の調査」の表にある SKILL.md と `issue-implement/references/pre-handoff-review.md` のリンクの fragment を直す |
| .claude/agents/ | あり | `kaji-code-reviewer.md:88` と `kaji-incident-reviewer.md:129` のリンクの fragment を `auto-close-keyword-avoidance` に直す。Makefile の verify-docs 対象には加えず、実装時に checker を個別に実行して確かめる |
| AGENTS.md | なし | 規約は変わらない |
| starter（`docs/guides/python-starter*.md` が `check_doc_links.py` を案内） | なし | starter 側の同ファイルへの反映は、Release 後の `/update-starter` の範囲で扱う。この Issue では kaji 本体だけを直す |

## 参考（一次情報）

| 出典 | URL・パス | 根拠（引用・要約） |
|---|---|---|
| GitHub Docs: Section links | https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links | 見出しから anchor を作る基本規則。引用: "Letters are converted to lower-case." / "Spaces are replaced by hyphens (`-`). Any other whitespace or punctuation characters are removed." / "Leading and trailing whitespace are removed." / "Markup formatting is removed, leaving only the contents" / 重複時は "appending a hyphen and an auto-incrementing integer"。タブ・全角空白を消す実測結果と、描画後のテキストから作る方針の根拠 |
| GitHub Markdown API | https://docs.github.com/en/rest/markdown/markdown#render-a-markdown-document（`gh api markdown -f text=...`） | 本設計「GitHub の見出し ID 規則（実測）」の表の値。描画結果の `id="user-content-<slug>"` から `<slug>` を比べた。`mode=gfm` では見出し ID が出ないため、デフォルト mode を使う（Issue #624 本文の再現手順4） |
| github-slugger | https://github.com/Flet/github-slugger | README: "It also ensures slugs are unique in the same way GitHub does it."。既出の ID と衝突しなくなるまで元の slug の出現回数で採番する。実測の `foo-1-1` などと一致する。一方、消す文字を決める `script/generate-regex.js`（https://github.com/Flet/github-slugger/blob/master/script/generate-regex.js）は一般カテゴリ `Format` を一律に消す（Alphabetic は除く）ため、U+200C / U+200D を残す GitHub の実測と合わない。文字の残し方の根拠にはしない |
| UTS #18 Unicode Regular Expressions, Annex C | https://www.unicode.org/reports/tr18/ | Annex C の表で `word (\w)` を "\p{alpha} \p{gc=Mark} \p{digit} \p{gc=Connector_Punctuation} \p{Join_Control}" と定める。本文にも "The class of <word_character> includes all the Alphabetic values ... plus the decimals ... and the U+200C ZERO WIDTH NON-JOINER and U+200D ZERO WIDTH JOINER (Join_Control=True)" とある。本設計の残す文字の集合の根拠 |
| Unicode 15.0 PropList.txt | https://www.unicode.org/Public/15.0.0/ucd/PropList.txt | `200C..200D ; Join_Control`。Other_Alphabetic の範囲。L* / M* / N* の外にある Other_Alphabetic は So の `24B6..24E9`、`1F130..1F149`、`1F150..1F169`、`1F170..1F189` だけ（本設計の段階で `unicodedata` と照合して抽出） |
| html-pipeline の TableOfContentsFilter | https://github.com/gjtorikian/html-pipeline/blob/v2.14.3/lib/html/pipeline/toc_filter.rb | GitHub の旧来の見出し ID 生成。`PUNCTUATION_REGEXP = ... /[^\p{Word}\- ]/u` に当たる文字を消し、空白を `-` にする。単語構成文字・`-`・空白を残すという考え方の傍証。小文字化（`downcase(:ascii)` の分岐）は実測と合わないため根拠にしない |
| GFM: Disallowed Raw HTML (extension) | https://github.github.com/gfm/#disallowed-raw-html-extension- | tagfilter 拡張。`title`、`textarea`、`style`、`xmp`、`iframe`、`noembed`、`noframes`、`script`、`plaintext` のタグは、先頭の `<` を `&lt;` に置き換えて文字として描画する。`# Hi <script>ignored</script> there` の実測と一致する |
| Python `html.parser` | https://docs.python.org/3/library/html.parser.html | `HTMLParser` は開始・終了タグ、文字データ、コメントを別々のハンドラーで通知し、タグ名を小文字で渡す。`convert_charrefs=True` で文字参照を展開する。script／style の中身は raw text として扱い、`convert_charrefs` による展開の例外になる（本設計が tagfilter の置き換えを HTMLParser の前に行う理由） |
| markdown-it-py の描画 | https://markdown-it-py.readthedocs.io/en/latest/using.html | `MarkdownIt.render()` は CommonMark に従って HTML を出力する。`html: True` では raw HTML をそのまま出力し、code の中身はエスケープする |
| CommonMark 0.31.2 | https://spec.commonmark.org/0.31.2/ | ATX 見出し（§4.2）・setext 見出し（§4.3）・indented code block（§4.4）・fenced code block（§4.5）・HTML block（§4.6、`<h1>`〜`<h6>` は type 6 の HTML block になる）の定義。code block の中身は見出しにならない |
| markdown-it-py | https://markdown-it-py.readthedocs.io/en/latest/using.html | `MarkdownIt.parse()` が返すトークン列（`heading_open` → `inline` → `heading_close`）と、`inline` の子トークン（`text` / `code_inline` / `html_inline` / `image` など）の構造 |
| 現行の検査器 | `scripts/check_doc_links.py:171-208` | `_get_headings()` の行正規表現と、`_slugify()` の句読点の全削除・`-` の連続のまとめ |
| 既存テスト | `tests/test_check_doc_links.py`（`TestSlugify`、`TestAnchors`、`TestRealRepo`） | 変更・追加するテストの置き場所。`TestRealRepo` は verify-docs と同じ引数で実リポジトリを検査する |
| 発見元 | Issue #583 の review-code（https://github.com/apokamo/kaji/issues/583#issuecomment-7386723295） | 3例の誤受理と、変更対象ファイルの75リンク中22件が GitHub 上で解決しないという報告 |

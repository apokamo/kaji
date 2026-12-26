# [設計] 指摘に対応する 2 つの skill から、共通の規約との食い違いと写しをなくす

Issue: #789

## 概要

`kaji-issue-fix-design` と `kaji-issue-fix-code` の手順を、共通の規約と先に直した skill に合わせ、規約の写しと不要な説明をなくす。
①〜④ のほかは、修正の担当が行うことと、`PASS`・`ABORT` を返す条件を変えない。

以下、`fix-design` と `fix-code` は、それぞれの `SKILL.md` を指す。`rebuttal.md` などの `_shared/` のファイルは、ファイル名だけで書く。
行番号は `124e3bcd` のもの。設計の開始時点（`0aaf2fb7`）でも、対象の 2 つの skill と ⑤ の文書は同じ内容である。

## 背景・目的

### 現状の問題

①〜⑧ は Issue の表のとおりで、`0aaf2fb7` にもすべて残っている。修正の担当は、共通の規約とその写しの両方を読む。写しには、正本にある場合分けが欠けているもの（①）と、後から足した決まりが入っていないもの（②）がある。

### 改善指標

「ベースライン計測」のコマンドで、変更の前後を測る。値は目安で、合否は「方針」と差分の照合で決める。行数は目標にしない。

| 指標 | 変更前（fix-design / fix-code） | 変更後 |
|---|:---:|:---:|
| M1（①）: baseline の記録の状態ごとに gate を書き分けた行 | — / 3 | — / 1 以下（比較できないときの扱いだけ） |
| M2a（②）: 人の決定の出典の正本への参照 | 0 / — | 1 以上 / — |
| M2b（②）: 読めない出典の扱いの写し | 3 / — | 0 / — |
| M3（③）: worktree の場所をいつも求め直させる行 | 1 / 1 | 0 / 0 |
| M4（④）: `git add .` | — / 1 | — / 0 |
| M5（⑤）: 文書の `read-verdicts` の案内（英語版 / 日本語版） | 0 / 0 | 1 以上 / 1 以上 |
| M6（⑥）: 決まりの写し | 3 / 3 | 0 / 0 |
| M7（⑦）: 判定の印の仕組みの説明 | 1 / 1 | 0 / 0 |
| M8（⑧）: 不要な説明 | 6 / 6 | 0 / 0 |

## ベースライン計測

`[worktree_dir]` で実行する。コメントの値は `0aaf2fb7` で測った。`grep -c` は 0 件のとき終了コード 1 を返すので、値だけを見る。

```bash
D=.claude/skills/kaji-issue-fix-design/SKILL.md
C=.claude/skills/kaji-issue-fix-code/SKILL.md
grep -cE '`clean`|`not_applicable`|`known_failures`' $C                                   # M1: 3
grep -c 'critical-decision-checklist' $D                                                 # M2a: 0
grep -cE '^\| (Public URL|Requires login|Internal only)' $D                              # M2b: 3
grep -c 'Get the absolute path of the worktree' $D $C                                    # M3: 1 / 1
grep -c 'git add \.' $C                                                                  # M4: 1
grep -c 'read-verdicts' docs/dev/skill-authoring.md docs/dev/skill-authoring.ja.md       # M5: 0 / 0
grep -cE 'when no condition applies|state in the Reason the requirement|is `Agree`, not a `Rebuttal`' $D $C  # M6: 3 / 3
grep -c 'resolve-verdict --step' $D $C                                                   # M7: 1 / 1
grep -cE '^## When to use|`step_id`|`cycle_count`|`max_iterations`|^### Step 6: Completion report|with the Read tool|^Thank you' $D $C  # M8: 6 / 6
wc -lc $D $C                                                                             # 参考: 232 行 9,787 バイト / 214 行 9,513 バイト
# 関連するテスト: 384 passed、1 skipped
source .venv/bin/activate && pytest -q tests/test_skill_design_contract.py tests/test_skill_review_proportionality.py \
  tests/test_skill_rebuttal.py tests/test_skill_harness_adaptation.py tests/test_skill_read_verdicts_contract.py \
  tests/test_skill_verdict_marker_producers.py tests/test_skill_language.py tests/test_skill_kaji_prefix.py \
  tests/test_skill_placeholders.py tests/test_project_procedures.py
```

対象は手順書なので、循環的複雑度とカバレッジは測らない。

## インターフェース

公開インターフェースは変えない（verdict の値、verdict marker、`kaji` の CLI、workflow YAML）。処置表の列も変えない。

### 入力

kaji が渡す値と、手で実行するときの引数（`issue_id`）は今と同じ。`worktree_dir` を使うようになる（③）。

### 出力

- Issue コメントの処置表と「Quality check results」は今と同じ。お礼の文だけがなくなる
- stdout の「Design fix complete」「Code fix complete」の表がなくなる。内容は Issue コメントにあり、読む処理はない
- `fix-code` の commit に入るのは、修正のための変更だけになる。直すファイルに無関係な変更が先にあるときは、そのファイルに手を付けず `ABORT` を返す（④）

### 使用例

`/kaji-issue-fix-design 789`、`/kaji-issue-fix-code 789`、または `dev.yaml` の同名の step。起動方法は変わらない。

## 制約・前提条件

- ほかの skill・文書・テストが指しているので、次の名前を残す: 報告の見出し「Design fix report」「Response to review findings」、「Common rules」、Step 1〜5 の番号、「Verdict output」
- 次は変えない: 入力の残件表の取り方と終了コードの扱い、`Agree` の行だけを直すこと、すべて反論なら commit しないこと、処置表の雛形、stdout の verdict、判定の選び方の表
- `rebuttal.md`、`review-proportionality.md`、確認の 2 つの skill は変えない（Issue の「対象スコープ」）
- skill は配布物なので英語で書き、kaji 固有のコマンドや経緯を足さない
- ①〜⑧ に当たらない記述は言い換えない

## 変更スコープ

| パス | 変更 |
|---|---|
| `.claude/skills/kaji-issue-fix-design/SKILL.md` | ②③⑥⑦⑧ |
| `.claude/skills/kaji-issue-fix-code/SKILL.md` | ①③④⑥⑦⑧ |
| `docs/dev/skill-authoring.md`、`.ja.md` | ⑤ |
| `tests/test_skill_fix_contract.py`（新規）、`tests/test_skill_review_proportionality.py` | 「テスト戦略」のとおり |
| `CHANGELOG.md` | `[Unreleased]` の `### Changed` |

## 方針

以下の英語は文案で、意味が同じなら実装で語を整えてよい。

### 1. 構成の前後

```text
変更前                                   変更後
When to use（表と工程の位置）            なし（⑧）
Input（変数の表 2 つ、手での実行、       Input（使う変数の名前と、手で実行するときの決め方。
  決め方）                                 kaji-issue-design と同じ形。③⑧）
背景の読み込み / Common rules            同じ（「Read tool で」だけ消す。⑧）
Step 1 の 1  worktree を求め直す         渡された worktree_dir を使う（③）
Step 1 の 2、3                           同じ
Step 2  （fix-design）一次情報の案内     出典を求められたときの案内（②）
        処置表の案内                     場面と節の案内だけ（⑥）
Step 3  （fix-code）3.1、3.2             直す前に、先にある変更を調べる（④）。gate の 1 つの手順（①）
Step 4                                   fix-code の commit の対象（④）。fix-design は同じ
Step 5                                   印の説明とお礼の文を短くする（⑦⑧）
Step 6 Completion report                 なし（⑧）
Verdict output                           同じ
```

### 2. ① 品質検査と baseline（fix-code）

110〜131 行を 1 つの手順にまとめる。

- 残す: `commit` の手順を `[worktree_dir]` で実行し、すべて満たすまで commit しない。失敗したら原因を直して、もう一度実行する。必要な手順がなければ `ABORT`。整形だけの失敗は、導入先の整形の手順で直し、その差分も commit に入れる
- 参照に変える: baseline の記録に応じた gate とテストの扱いは、`project-procedures.md` の「Baseline artifact」に従う
- 残す: 比較の結果は退行 0 件でなければならない。比較できないとき（記録が欠けている、古い）は、合格ではなく失敗とする。古いかどうかの決まりは `docs/dev/baseline-check.md` にあるので、そのリンクも残す

記録がないときは、次のように分ける。

| 状況 | 扱い |
|---|---|
| workflow に baseline の工程がない | 正本のとおり、gate をそのまま実行する |
| 工程があるのに記録がない、または工程があるか分からない | 記録が欠けている。失敗とし、commit しない |

文案: "A missing artifact means a workflow without a baseline step only when you can confirm that; otherwise the baseline is missing. A missing or stale baseline is a failed gate, not a pass."

### 3. ② 出典を求められたとき（fix-design）

103〜133 行を、「When a finding asks for a source」という節に置き換える。

| 求められたもの | すること |
|---|---|
| 一次情報 | 設計書の「References」に、場所と、指摘が挙げた主張を支える引用か要約を足す。読めない出典の扱いは `kaji-issue-design` の「Accessibility rule for primary sources」に従う |
| 人の決定の出典 | まず、Issue 本文、人のコメント、既存の契約から探す。見つかれば、実在する参照を「Key decision provenance」に書く。書き方は `critical-decision-checklist.md` の「Provenance record format」に従う |
| 人の決定が見つからない | 人の決定とは書かない。後から変えられる判断なら、AI の仮定として、根拠と、後の工程での確認先を書く。変えにくい判断、どちらか判断できない場合、正本どうしが矛盾する場合は `ABORT` |

- 「決定はあるはずだが出典をたどれない」場合も、確かめられないので 3 行目で扱う。設計書の方針そのものは変えず、人の決定とされていたが出典が見つからなかったことを、仮定の根拠の欄に書く。確認の担当と人が、後で気づけるようにするためである
- AI が書いた要約や設計書を、人の決定の出典にしない。これは `critical-decision-checklist.md` の決まりなので、skill には写さず参照する
- 節の雛形と一次情報の例（105〜123 行）は消す。雛形は `kaji-issue-design` の Step 2 にある

### 4. ③ worktree の場所（両方）

`kaji-issue-implement` の Step 1 と同じにする。渡された `worktree_dir` を使い、手で実行したときだけ `worktree-resolve.md` で求める。ディレクトリがなければ `ABORT` とし、`/kaji-issue-start [issue_id]` を案内する。

### 5. ④ commit の対象（fix-code）

`git commit` に渡せる単位はファイルなので、同じファイルの中の無関係な変更は、commit のときには分けられない。そこで、直す前に調べる。

**直す前（Step 3 の最初）**

```bash
git -C [worktree_dir] status --porcelain --untracked-files=all
```

| 一覧に出たファイル | 扱い |
|---|---|
| 今回の `Agree` の行のための変更（中断した前回の修正の続きなど） | そのまま続け、commit の対象に入れる |
| それ以外の変更、または、どちらか分からない変更で、今回直すファイルではない | 触らず、commit の対象にも入れない |
| 同じく、今回直すファイルである | そのファイルを変える前に止める。commit せず `ABORT` を返し、`suggestion` に、ファイル名と、先にある変更を commit するか移してから再実行することを書く |

- 調べる対象は、stage 済み、stage していない変更、まだ git に入っていないファイルのすべてである。無関係な変更は、stage の状態も含めて、修正の担当が手を加えない
- 同じファイルの中を切り分けて commit する手順は設けない。gate は作業ツリーの内容で実行するので、切り分けた版は一度も gate を通らないまま commit されるためである。標準の workflow では、前の工程が commit を終えているので、この `ABORT` はふつう起きない
- 直している途中で、ほかのファイルも直す必要が分かったときも、変える前に、最初に取った一覧で確かめる

**commit（Step 4）**

```bash
cd [worktree_dir] && git add <fix-files> && git commit -m "fix: address review feedback for [issue_ref]" -- <fix-files>
```

- `<fix-files>` は、`Agree` の行のために変えたファイルである。整形で変わったもの、足したもの、消したもの、名前を変えたときの前後の両方を含む。上の表で対象に入れないとしたファイルは含めない。整形の手順がそのファイルまで変えたときも同じ
- `-- <fix-files>` を付けると、ほかのファイルで先に stage されていた変更は commit に入らず、stage されたまま残る。一時リポジトリで、追加・変更・削除・名前の変更を混ぜて確かめた
- `fix-design` の commit（159 行）は表にないので変えない。設計書だけの commit に対する導入先の免除（152〜156 行）も残す

### 6. ⑤ 文書（skill-authoring の日英）

節の名前は残し、中を次の内容に置き換える。

- workflow からの起動でも手での起動でも、`kaji issue read-verdicts [issue_id] --for <step>` で、入力にする判定を取る。`fix-code` は `--for fix-code`、`fix-design` は `--for fix-design`
- 終了コードが 0 でなければ `ABORT` を返す。Issue コメントを自分で探さない
- `previous_verdict` は補助の情報で、workflow の step に `resume` があるときだけ渡される
- 選び方と終了コードは、`shared_skill_rules` の「Verdict marker contract」（日本語版は「verdict マーカー契約」）を参照する

コードブロックの例も、この呼び出しに置き換える。

### 7. ⑥ 処置表の案内（両方）

1 行ずつ、次のように分ける。左の番号は fix-design / fix-code の行。

| 今の行 | 判断 | 変更後 |
|---|---|---|
| 137 / 96: 1 行ずつ `Agree` か `Rebuttal` を決める | 残す | 「1 行ずつ」を両方にそろえる |
| 139 / 98: 処置表の形、版、子 ID | 案内。残す | § 1.1 / § 1.2 |
| 140 / 99: 反論の条件 | 括弧の中だけ写し | 「§ 2 が認めるときだけ反論する」の 1 文にする |
| 141 / 100: 反論の行に書くこと | 案内。残す | § 3。根拠・代わりの案・残る危険は、報告の雛形にも書かれている |
| 142 / 101: 直し方の選び方 | 後半（責務を足す理由を書く）は写し | 「`Agree` の行の直し方は `review-proportionality.md` § 3 で選ぶ」。理由を書くことは § 3 と報告の雛形に残る |
| 143 / 102: 例と違う手段で直すとき、条件 4 の 3 項目 | 前半は § 3 と § 4 の写し | 「要求そのものを退けるときは `review-proportionality.md` § 4 に従う」 |
| 144 / 103: 人の決定が要る指摘は `ABORT` | 残す | 判定を決める条件なので、そのまま |

### 8. ⑦⑧ 判定の印と、不要な説明

| 今の行（fix-design / fix-code） | 変更後 |
|---|---|
| 168 / 145 判定の印 | `kaji-issue-review-code` の Step 3 と同じ形の文にする。どの判定でも必ず付けること、`<STATUS>` は返す判定（`PASS` / `ABORT`）と同じにすること、投稿の前に判定を決めることを残す。CLI の仕組みの説明を消す |
| 12〜19 / 13〜20 使う場面の表と工程の位置 | 消す。工程の並びは `docs/dev/development_workflow` と workflow YAML にある。「人のレビューコメントへの対応にも使える」という行は、印の付いた `RETRY` がなければ `ABORT` になる今の Step 1 と合わない |
| 21〜54 / 22〜53 入力 | 使う変数（`issue_id`、`issue_ref`、`worktree_dir`、fix-design は `design_path` も）と、手で実行するときの決め方だけにする。`[design_dir]` の決め方（54）も残す |
| 58（fix-design）読み方の指定 | 「with the Read tool」を消す |
| 153（fix-code）お礼の文 | 消す |
| 192〜208 / 178〜192 完了報告 | Step 6 を消す。次の手順の案内は Issue コメントにある |

`previous_verdict` は、入力の表からは消えるが、Step 1 の「参考にだけ使う」という記述は残す。

### 9. 整理せずに残すもの

| 記述 | 理由 |
|---|---|
| Step 1 の 2（77〜80 / 73〜76）の、最新の 1 件だけを読むという説明 | `rebuttal.md` § 1.2 と重なるが、⑥ の範囲にない。入力の取り違えを防ぐ説明でもある |
| 「すべて反論なら commit しない」の括弧の中（162 / 139） | 同じ。完了条件が残すとしている指示の一部でもある |
| Common rules の 3 行 | どの場面でどの文書を使うかの案内である |
| `fix-code` に worktree の準備の案内がない | 表にない食い違い。`project-procedures.md` の「Worktree preparation」は、gate を実行する工程すべてに準備を求める。`fix-design` と `kaji-issue-implement` は案内している。直すなら別の Issue で扱う |
| `fix-design` の commit が `[design_dir]/` 全体を対象にし、stage 済みの変更も入る | 表にない。`kaji-issue-design` の Step 3 も同じ形なので、直すなら一緒に別の Issue で扱う |
| `skill-authoring` の「入力セクション」の例にある `step_id` | 書き方の例であり、⑤ の範囲にない |

### 10. 変更の順序

1. 「維持」のテストを足し、変更前の skill で通ることを確かめる
2. 「整理」のテストを足し、失敗することを確かめる
3. 2 つの skill、文書、既存のテスト、CHANGELOG を直す
4. M1〜M8 をもう一度測り、「変更固有の検証」を行う

## 重要判断 provenance

| 判断 | 方針 | 出典または仮定 | 設計での詳細化 |
|---|---|---|---|
| 段階 4 の次の skill を整理する | 起票し、方針を確認してから進める | 人の決定: 保守者の指示（2026-12-26。Issue 本文「重要判断」1） | なし |
| 2 つの skill をまとめて扱う | 外す要素 1 つと数える | AI の仮定（同 2。#710「段階 4」に同じ数え方がある）。完了後の実案件で確かめる | skill ごとに独立した差分にし、片方だけ戻せるようにする |
| 食い違いをどちらに合わせるか | 共通の規約と、先に直した skill | AI の仮定（同 3。#760・#766・#787 と同じ方針）。review-design で確かめる | 「方針」2〜6 |
| #787 の後に行う | 並行させない。実案件での確認は待たない | AI の仮定（同 4）。#787 は `2e6230ac` で反映済み | なし |
| 記録がなく、baseline の工程があるか分からないとき | 失敗とする | AI の仮定。根拠: Issue の ① が、比較できないときを失敗とする扱いを残すとしている。review-design で確かめる | 「方針」2 |
| 人の決定とされているが、出典をたどれないとき | 決定がない場合と同じに扱い、そのことを記録する | AI の仮定。根拠: `critical-decision-checklist.md` は、確かめられる参照だけを人の決定の出典と認めている。review-design で確かめる | 「方針」3 |
| ほかのファイルにある、stage 済みの無関係な変更を commit に入れない方法 | `git commit` に対象のファイルを渡す | AI の仮定。根拠: 方針確認の申し送り 4 と、一時リポジトリでの確認。review-code で確かめる | 「方針」5 |
| 直すファイルに、無関係な変更が先にあるとき | そのファイルを変える前に `ABORT` を返す | AI の仮定。根拠: ④ は対象の変更だけを commit することを求める。切り分けた版は gate を通らない。verify-design で確かめる | 「方針」5 |
| 表にない食い違い | 直さず記録する | Issue 本文「対象スコープ」 | 「方針」9 |

後から変えにくい判断で、未決のものはない。どれも手順書の文章で、記述の単位で戻せる。

## テスト戦略

### 変更タイプ

runtime のコード変更（agent に渡す指示が変わる）と、文書の文章の変更。`kaji_harness/` の処理は変えない。

### 既存のテストで足りるか

`make check` に含まれる既存のテストが、次を守っている。

- 処置表の列、入力にする印の step、修正前後の版（`test_skill_rebuttal.py`、`test_skill_review_proportionality.py`）
- `read-verdicts` の呼び出し（`test_skill_read_verdicts_contract.py`）、判定の印（`test_skill_verdict_marker_producers.py`）、verdict の例（`test_skill_harness_adaptation.py`）
- 必要な手順がないときの `ABORT`、設計書だけの commit の免除（`test_project_procedures.py`）、設計書の場所（`test_skill_design_contract.py`）

守られていないのは、比較できないときの失敗、人の決定が要る指摘の `ABORT`、反論した行を変更しないこと、commit の対象、出典の扱いである。これを先に足す。

### Small テスト

足さない。追加する処理がない。ファイルを読む検査は、テスト規約の分類で Medium に当たる。

### Medium テスト

`tests/test_skill_fix_contract.py` に置く。文章の完全一致ではなく、節の中の要点の語か、コマンドの実行結果で確かめる。「維持」は変更の前後とも通る（bridging test に当たる）。「整理」は変更前に失敗する。

| 種類 | 確かめること |
|---|---|
| 維持 | 両方: 反論の条件と反論の行に書くことについて `rebuttal.md` § 2・§ 3 を指し、人の決定が要る指摘は `ABORT` にする |
| 維持 | 両方: `Rebuttal` の行は変更せず、すべて反論なら commit しない |
| 維持 | fix-code: 比較の退行は 0 件を求め、欠けた記録と古い記録を失敗とする |
| 維持 | 確認の 2 つの skill が名前で指す報告の見出しが、修正の skill の雛形にある |
| 整理 | fix-code: baseline の扱いは「Baseline artifact」の節を指し、`clean` と `not_applicable` の扱いを写していない |
| 整理 | fix-code: commit のコマンドを一時リポジトリで実行すると、対象のファイル（追加と削除を含む）だけが commit に入り、stage 済みの変更としていない変更のどちらも、無関係なものは入らず、内容と stage の状態も変わらない |
| 整理 | fix-code: 直す前に調べるコマンドを一時リポジトリで実行すると、直すファイルに先にある変更が、stage 済み、stage していない、git に入っていない、のどれでも一覧に出る。実行の前後で、作業ツリーと stage の状態は変わらない |
| 整理 | fix-code: 調べる手順は、修正の手順と commit のコマンドより前にある。直すファイルに無関係な変更か、どちらか分からない変更があれば、そのファイルを変える前に止め、commit せず `ABORT` を返すとしている |
| 整理 | fix-design: 出典の節が、`kaji-issue-design` の実在する見出しと `critical-decision-checklist.md` を指す。人の決定がないときを、AI の仮定と `ABORT` に分けている。出典の種類の表の写しがない |
| 整理 | 両方: Step 1 が渡された `worktree_dir` を使い、手で実行したときだけ `worktree-resolve.md` を使う |
| 整理 | `skill-authoring` の日英: 節の中の `read-verdicts` の呼び出しが、実際の引数解析を通り、`fix-design` と `fix-code` の両方がある |

`test_skill_review_proportionality.py` の `test_fix_skill_step2_applies_rule_without_new_columns` は、写しの文（「`Agree`, not a `Rebuttal`」）を固定する照合を消し、Step 2 が § 3 と § 4 を場面とともに指すことの照合に置き換える。同じ決まりが正本にあることは、同じファイルの § 3・§ 4 のテストが守っている。

### Large テスト

足さない。API の呼び出しも subprocess の処理も変わらず、Large で確かめる対象がない。
agent が指示どおり動くかを見る恒久テストも足さない。結果が実行のたびに変わり、回帰を安定して検出できないためである。代わりに次の照合と、完了後の実案件（工程ごとに 3 件）で確かめる。

### 変更固有の検証

- `make check`（commit の前）、`make verify-docs`（文書と skill のリンク）
- M1〜M8 の再計測
- `git diff origin/main...HEAD --name-only` が「変更スコープ」の表と設計書だけである
- 消した行を 1 つずつ見て、「方針」のどの項目に当たり、残す内容がどこにあるかを実装の報告に書く
- 完了条件の「指示が残っている」の 5 項目について、変更後の skill か、指した先の節にあることを、行を挙げて書く
- 次の事例を変更の前後の文面に当てはめ、結果を実装の報告に書く

| 事例 | 変更前 | 変更後 |
|---|---|---|
| fix-code: 記録が `clean` | gate をそのまま実行する | 同じ |
| fix-code: 記録が `known_failures` で、比較の退行は 0 件 | commit する | 同じ |
| fix-code: 記録が `known_failures` で、比較に退行がある、または記録が古い | commit しない | 同じ |
| fix-code: baseline の工程がない workflow で、記録もない | 案内がない | gate をそのまま実行する |
| fix-code: 工程があるのに記録がない | 失敗 | 同じ |
| fix-code: 直さないファイルに、無関係な変更がある（stage の有無を問わない） | commit に入る | 入らず、そのまま残る |
| fix-code: 直すファイルに、利用者が stage した無関係な変更がある | commit に入る | ファイルを変える前に `ABORT`。変更は stage されたまま残る |
| fix-code: 直すファイルに、stage していない無関係な変更がある | commit に入る | 同上。変更は作業ツリーに残る |
| fix-code: 直すファイルに、中断した前回の修正が残っている | commit に入る | 同じ |
| fix-design: 人の決定の出典を求められ、Issue のコメントに決定がある | 案内がない | 参照を書く |
| fix-design: 同じく、決定が見つからず、後から変えられる | 案内がない | AI の仮定として書く |
| fix-design: 同じく、決定が見つからず、変えにくい | `ABORT` | 同じ |
| fix-design: 一次情報が社内だけの文書である | 使わず、公開版か該当部分の引用で代える | 同じ |
| 指摘の例とは違う手段で直した | `Agree` | 同じ |
| 好みだけを理由に指摘を退けたい | 反論できない | 同じ |
| すべての行が反論 | commit せず、`PASS` | 同じ |
| 印の付いた `RETRY` がない | `ABORT` | 同じ |

## 影響ドキュメント

| 文書 | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択はない |
| docs/ARCHITECTURE.md | なし | 工程の並びは変わらない |
| docs/dev/ | あり | `skill-authoring` の日英（⑤）。`shared_skill_rules` と `baseline-check` は合わせる側なので変えない |
| docs/reference/ | なし | API と規約は変わらない |
| docs/cli-guides/ | なし | CLI は変わらない |
| docs/rfc/review-proportionality.md | なし | ファイルへのリンクだけで、節は指していない |
| AGENTS.md | なし | 規約の変更はない |
| CHANGELOG.md | あり | 配布する skill の変更なので `### Changed` に書く。導入先の対応が要る変更はなく、`BREAKING CHANGE` ではない |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| 整理する skill | `.claude/skills/kaji-issue-fix-design/SKILL.md`、`kaji-issue-fix-code/SKILL.md`（`124e3bcd`） | 「方針」に挙げた行 |
| ①: 正本 | `.claude/skills/_shared/project-procedures.md`「Baseline artifact」 | 「`clean`, `not_applicable`, or no artifact (workflows without a baseline step): run every resolved gate command as is」 |
| ①: 比較できないとき | `.claude/skills/kaji-issue-implement/SKILL.md` Step 7、`docs/dev/baseline-check.md`「Before commit and in later reviews」 | 「If the comparison is impossible (for example a missing or stale baseline), stop」「A commit is allowed only when … `verdict: ok` and `regressions: []`」 |
| ②: 一次情報 | `.claude/skills/kaji-issue-design/SKILL.md`「Accessibility rule for primary sources」 | 公開 URL、ログインが要るもの、社内だけのものの扱い |
| ②: 人の決定 | `.claude/skills/_shared/critical-decision-checklist.md`「Three categories of key decisions」「Handling the source of truth」「Provenance record format」 | 「When unsure about the boundary between categories 2 and 3, stop as category 3」「give a verifiable reference such as a section of the Issue body, a comment, or an existing contract」 |
| ②: 確認する側 | `.claude/skills/kaji-issue-verify-design/SKILL.md` 119〜122 行 | 「When asked to add a primary source or the source of a decision, open the added source … and check that it supports the design claim named in the finding」 |
| ③④: 合わせる先 | `.claude/skills/kaji-issue-implement/SKILL.md` Step 1、Step 8 | 「Use `[worktree_dir]` from the context variables. In a manual run, resolve it with …」「do not stage unrelated changes」 |
| ④: `git commit` に渡すファイル | <https://git-scm.com/docs/git-commit>（`--only`） | パスを渡したときの既定の動作。渡したパスの今の内容だけを commit し、ほかのパスの stage 済みの内容は無視する。渡したパスの中の変更は区別しない |
| ⑤: 正本と案内 | `kaji_harness/verdict_history.py` の `READ_RULES`、`docs/dev/shared_skill_rules.md`「Verdict marker contract」 | 「`fix-code` … The latest `RETRY` of `review-code` / `verify-code`」「On any exit code other than 0 the skill returns `ABORT`」 |
| ⑤: `previous_verdict` | `kaji_harness/prompt.py` 203〜208 行、`.kaji/wf/official/dev.yaml` | `resume` のある step にだけ渡す。`dev.yaml` では `fix-design` にだけ `resume` があり、`fix-code` にはない |
| ⑥: 正本 | `.claude/skills/_shared/rebuttal.md` 冒頭、§ 1〜3。`review-proportionality.md` § 3、§ 4 | 「Skills do not copy the definitions in this file; they point to it」 |
| ⑦: 先に直した形 | `.claude/skills/kaji-issue-review-code/SKILL.md` 205 行（`2e6230ac`） | 「**Always** add `--verdict-step review-code --verdict-status <STATUS>` to the decision comment, whatever the decision」 |
| skill の書き方 | `docs/dev/skill-authoring.md` | 規約の文を skill に写さない。gate、証跡、判定、止める条件は、外に出しても残す |
| テストの規約 | `docs/dev/testing-convention.md`「Changes that change runtime behavior」「Permanent regression tests」 | サイズごとの観点と、足さない理由を書く |
| 方針の確認 | [#789 のコメント](https://github.com/apokamo/kaji/issues/789#issuecomment-8089119632)（`/kaji-issue-policy-check` の結果） | 「設計への申し送り」5 点 |
| 整理の進め方 | [#710](https://github.com/apokamo/kaji/issues/710)「段階 4」「進める条件」 | 「動作を決める条件と証跡は残す」「文章を固定しているテストは、同じ子 Issue で、コマンドか契約のテストに置き換える」 |
| 先に整理した skill の設計 | `draft/design/issue-787-refactor-skills-kaji-issue-review-code.md` | 使う場面の表、変数の表、印の説明、完了報告を同じ形で整理した |

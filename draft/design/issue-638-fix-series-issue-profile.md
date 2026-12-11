# [設計] series の member ごとに profile を選び、起動時の選択を最後の member まで保つ

Issue: #638

## 概要

`kaji run-series` の member が profile を指定できず（`SeriesMember` が `profile` を拒否）、さらに再開以外の member の子 `kaji run` に `--profile` を渡していないため、起動前の確認で表示した profile と実際に使われる profile が食い違い得る。member に省略可能な `profile` を足し、起動時に member ごとの profile 名を決めて `state.json` に記録し、子 `kaji run` に常に `--profile` で渡す。`run_watched plan` / `series_generate` と2つの skill からも Issue ごとに指定できるようにする。

## 背景・目的

0.27.0 までは member の `workflow` に `dev-thorough.yaml` を書けば Issue ごとに丁寧版を選べた。#612（0.28.0）で変種 workflow を profile に置き換えたが、series の member から profile を選ぶ経路を用意しなかった。監視付きの起動（`/run-watched`）で Issue ごとに丁寧さを選び分ける運用（Issue 本文の kamo2 実績: thorough 系 member 約14%、混在 series 31件中8件）ができなくなった。

### Observed Behavior（OB）

Issue 本文（kaji 0.28.0 `e41c0d8`）と review-ready での独立再確認による。

1. member に `profile: thorough` を書くと `kaji validate-series` が `members.0.profile: Extra inputs are not permitted` で exit 1
2. member の `workflow` を `.kaji/wf/official/dev-thorough.yaml` にすると `members.0.workflow not found` で exit 1（変種は削除済み）
3. `kaji run-series --help` に `--profile` が無い。`run_watched.resolve_workflow_arg("dev:thorough", repo_root)` は `WorkflowResolutionError: workflow not found: dev:thorough`
4. 再開ではない member の子 argv は `['kaji', 'run', '.kaji/wf/official/dev.yaml', '638']` で、`--profile` を含まない

### Expected Behavior（EB）

- series の中で Issue（member）ごとに profile を選べる（v0.27.0 タグの `custom/dev/dev-thorough.yaml`・`wf:dev-thorough`・`workflow_guide.md` の案内で示される 0.27.0 の能力の回復。#612 の「series に `--profile` は足さない」は仮定節にあり決定事項ではない）
- 起動前の確認（`--dry-run`）で表示した profile で、最後の member まで動く（Issue 決定事項 2）
- 再開は元の run と同じ profile で続ける（ADR 014 決定 5、#612 決定事項 9、Issue 決定事項 1・3）

### 再現手順（Steps to Reproduce）

1. 前提: kaji 0.28.0 の repo（`.kaji/config.toml` に `[profiles.thorough]` がある）。open Issue を1つ用意（例 #638）
2. member に `profile: thorough` を書いた series YAML で `kaji validate-series <path>` → OB 1（exit 1）
3. member の `workflow` を `.kaji/wf/official/dev-thorough.yaml` にした YAML で `kaji validate-series <path>` → OB 2（exit 1）
4. `kaji run-series --help` → `--profile` が無い。`resolve_workflow_arg("dev:thorough", ...)` → OB 3
5. `SeriesRunner` に argv を記録して `OSError` を返す偽 launcher を渡し `run()` → OB 4（argv に `--profile` 無し）

### 根本原因

- **なぜ**: profile の選択は `kaji run` の起動ごとに `select_profile(cli, config.local, config, default)` で決まる（`kaji_harness/profiles.py:132`）。series は member の選択を持つ場所（`SeriesMember` は `issue`・`workflow` のみ、`extra="forbid"`）を持たず、子への受け渡しも `_resume_member` で親 run の記録名を渡す1か所だけ（`kaji_harness/series/runner.py` の `extra_argv += ["--profile", inherited_profile]`）。そのため (a) member ごとの選択手段が無く、(b) `cmd_run_series` が `member_profiles()` で決めて preflight・dry-run 表示に使った選択は子に渡らず、各子 `kaji run` が自分の起動時点の `config.local.toml` を読み直す。
- **いつから**: #612（v0.28.0, `e41c0d8` に含まれる）。変種 workflow（=パスで丁寧さを固定）を profile（=実行時に設定から選ぶ）に置き換えたことで、series YAML のパスが選択を運ぶ性質が失われた。series 側の受け皿は #612 で「仮定」として見送られた。
- **同じ原因で壊れている箇所の調査**（main `e41c0d8` で grep / 目視）:

| 箇所 | 状態 | 本 Issue での扱い |
|---|---|---|
| `kaji_harness/series/models.py` `SeriesMember` | profile を書けない（OB 1） | 修正 |
| `kaji_harness/series/runner.py` `_execute_member` | 子 argv に `--profile` 無し（OB 4） | 修正 |
| `kaji_harness/series/state.py` `MemberState` | 決めた profile 名を保存する場所が無い | 修正 |
| `kaji_harness/commands/series.py` | 決めた選択を runner に渡さない | 修正 |
| `kaji_harness/scripts/run_watched.py` `plan` / `DraftMember` / `_yaml_content` | Issue ごとの profile を受け付けない（OB 3） | 修正 |
| `kaji_harness/scripts/series_generate.py` | `ISSUE=WORKFLOW` のみ | 修正 |
| `.claude/skills/run-watched/SKILL.md`・`.claude/skills/series-create/SKILL.md` | profile に触れない | 修正 |
| `docs/dev/workflow_guide.md`（en / ja） | `/series-create` が「thorough / fable などの変種は `--workflow` 上書き時だけ」、§ Profiles が「series には `--profile` が無い」と説明 | 修正 |
| `.github/labels.yml` 先頭注記・`wf:*` 節見出し | `wf:* (4)`・合計 39。実数は `wf:*` 3・合計 38（`grep -c '  - name: "'` = 38、`name: "wf:` = 3） | 修正 |
| `docs/cli-guides/watch.md`（en / ja）の `run_watched plan` 書式 | `--member 101=dev` のみ | 修正 |
| `docs/cli-guides/failure-recovery.md` の series 再開の説明 | 親記録が無い / null の member は「通常の選択」で再開と説明 | 修正（記録名へのフォールバックに変わる） |
| `kaji recover` / `kaji watch retry` | 親 run の `profile.json` から名前を引き継ぐ（#612）。子が `--profile` で起動されれば記録も残る | 影響なし（変更しない） |
| `kaji status --json --series`（`runstate/schema.py` `_MEMBER_FIELDS`） | 列挙した項目だけを出すので、`MemberState.profile` を足しても出力は変わらない | 変更しない（表示追加は任意の後続） |
| 止まった series の続きの起動と profile の引き継ぎ | `run_watched` が `state:planned` 残りを除外するため経路自体が無い | 範囲外（#639） |

## インターフェース

### 入力

1. **series YAML の member**（`SeriesMember`）: 省略可能な `profile: str | None = None`。値は profile 名の文法 `^[a-z][a-z0-9-]*$`（`kaji_harness/workflow.py` の `TIER_NAME_PATTERN`、`config.toml` の profile 名検証と同じ）。定義済みかどうかは設定に依存するので schema では検査せず、`member_profiles()`（validate-series / run-series の preflight）で検査する。
2. **`run_watched plan`**: `--member <issue>=<workflow>[:<profile>]` と `--workflow <workflow>[:<profile>]`。最後の `:` で分け、`:` があるときは profile が空でなく上の文法に合うこと（違えば入力エラー）。`:` を含む workflow パスは扱わない（repo 相対の workflow パスに `:` は無い）。profile を省けば今と同じ。
3. **`series_generate`**（`/series-create` が呼ぶ）: `--member ISSUE=WORKFLOW[:PROFILE]`。`/series-create` の手入力の `--workflow <issue>=<path>[:<profile>]` も同じ書式。
4. `kaji run-series` / `kaji validate-series` の CLI 引数は増やさない（Issue 範囲外: `--resume` の上書き引数）。

### 出力

1. **`MemberState.profile: str | None = None`**（`_series/<id>/state.json`）: 起動時に決めた profile 名。選択の出所が `none`（profile が1つも定義されていない構成）なら null。
2. **子 `kaji run` の argv**: profile 名が決まっていれば常に `--profile <name>` を付ける（再開・新規とも1回だけ）。子の `runs/<run_id>/profile.json` には `kaji run` の既存処理（#612）でその名前が記録される（`source` は `cli`）。
3. **`kaji validate-series`**: `✓ <path> (N members)` に続けて、member ごとに `  <n>. issue #<issue>: <workflow> profile=<name|(none)> (<出所>)` を出す。未定義 profile は `members.<i> (issue #<n>) profile: ... is not defined ...` で exit 1。
4. **`kaji run-series --dry-run`**: 今の行の出所表示を詳しくする。出所は `member`（YAML の指定）/ `recorded`（state の記録）/ `inherited`（親 run の記録）/ `current: <config.local|config|default|none>`（設定）。 未定義の profile は今と同じく exit 2（`EXIT_INVALID_INPUT`）。`--resume` では再開も起動もされない member（completed / 今 closed の Issue）の親記録・state 記録名は読まない（「制約・前提条件」の優先順）。
5. **`kaji run-series`（実行）**: 新規起動時に、dry-run と同じ member ごとの profile 行を1回出す（実行ログで表示と実際を突き合わせられるように）。
6. **`run_watched plan` の JSON**: `members[]` に `profile`（指定した名前か null。draft と YAML に入る値）、`effective_profile`（設定まで含めて今解決した名前か null）、`profile_origin`（`specified` / `config`）を足す。指定した profile が未定義なら exit 2・`error` に Issue と profile 名を出し、draft を保存しない。
7. **series YAML の生成**（`run_watched execute` 段 2・`series_generate`）: 指定がある member だけ `profile:` を出す（既存の `exclude_none=True` のまま）。指定の無い member の YAML は今と同一。

### 使用例

```yaml
id: s101-102
strategy: sequential
members:
  - issue: 101
    workflow: .kaji/wf/official/dev.yaml
  - issue: 102
    workflow: .kaji/wf/official/dev.yaml
    profile: thorough
on_failure: stop
```

```bash
python -m kaji_harness.scripts.run_watched plan --issues 101,102 --member 101=dev --member 102=dev:thorough
kaji run-series .kaji/series/s101-102.yaml --dry-run
# 1. issue #101: .kaji/wf/official/dev.yaml profile=claude-only (current: config.local)
# 2. issue #102: .kaji/wf/official/dev.yaml profile=thorough (member)
# 子 argv: kaji run .kaji/wf/official/dev.yaml 101 --profile claude-only
#          kaji run .kaji/wf/official/dev.yaml 102 --profile thorough
```

## 制約・前提条件

- **fingerprint 互換**（決定事項 4）: `series_fingerprint()` は `model_dump(mode="json")` の後、各 member の値が None の `profile` キーだけを取り除いてからハッシュする。`exclude_none=True` は既存の `parent_issue: null` まで消して既存 fingerprint を変えるので使わない（Issue 本文で `s572-579-r2.yaml` の現在値と照合済み）。`profile` を書いた member は fingerprint が変わるので、起動後に YAML の profile を書き換えた `--resume` は既存の fingerprint 照合で拒否される（望ましい動き）。
- **state 互換**（決定事項 5）: `profile` の無い旧 `state.json` は null として読む。新 `state.json` を旧 kaji で読むと `extra="forbid"` でエラーになるのは、版を下げたときだけの問題として受け入れる。
- **優先順**（決定事項 1〜3）:
  - 起動時: member の `profile` > `config.local.toml` の `[execution] profile` > `config.toml` の `[execution] profile` > `default`（`select_profile` の `cli` 引数に member の `profile` を渡す）
  - `--resume` 時: 親 run の `profile.json`（failed / interrupted / running だった member） > state の記録名 > （記録が null のとき）起動時と同じ順
  - **記録名を使うのは、runner が実際に起動する member だけ**（review-design Finding 1）: state の status が completed の member と、今 Issue が closed の member（status が failed / interrupted / running / pending のいずれでも）は、親記録・state 記録名のどちらも読まない。closed/completed なら runner は完了として飛ばし、それ以外の closed なら起動前に止めるので、その名前は使われない。こうした member は今と同じく起動時の順（member の `profile` > 設定）で preflight され、未使用の記録名（設定から削除された名前など）で後続の member を止めない。これは既存の `inherited_member_profiles` の除外条件（`docs/cli-guides/failure-recovery.md:131–133`、`tests/test_profiles_medium.py` の closed member の回帰テスト）を state 記録名にも同じく適用するもの
  - 再開対象の open な member の記録名が設定から削除されていれば、従来の親記録と同じく preflight で止める（`run-series --resume` は exit 2）
- profile の**中身**（tier → agent/model/effort）は #612 と同じく各 member の子 `kaji run` の開始時点の設定から読む。series が固定するのは**名前**だけ。
- 子に `--profile` を常に渡すので、子の `profile.json` の `source` は `cli` になる（今は `config.local` / `config` / `default`）。名前は同じで、`kaji recover` / `kaji watch retry` の引き継ぎは名前だけを読むので影響しない。
- `SeriesRunner` は provider 実装（GitHub）を要する既存の制約のまま。新たな外部依存は無い。
- Python 規約: Pydantic で外部入力（YAML・CLI 文字列）を検証（AGENTS.md）、`docs/reference/python/` の型ヒント・docstring 規約に従う。

## 変更スコープ

| ファイル | 変更 |
|---|---|
| `kaji_harness/series/models.py` | `SeriesMember.profile`、`series_fingerprint` の None profile 除去 |
| `kaji_harness/series/state.py` | `MemberState.profile`、`SeriesState.create(config, profiles)` |
| `kaji_harness/series/loader.py` | `member_profiles(series, config, inherited, recorded)`、`MemberProfile.origin` 拡張、`recorded_member_profiles(state_path)` 追加 |
| `kaji_harness/series/runner.py` | `SeriesRunner(..., member_profiles=...)`、`_execute_member(profile=...)` で `--profile` 付与、resume のフォールバック、記録が null の未開始 member への記録 |
| `kaji_harness/commands/series.py` | 決めた名前を runner に渡す、validate-series / dry-run / 実行開始時の表示 |
| `kaji_harness/scripts/run_watched.py` | `--member` / `--workflow` の `:<profile>`、`DraftMember.profile`、plan の表示項目、`_yaml_content`、`PlanDeps` に profile 解決用の設定 |
| `kaji_harness/scripts/series_generate.py` | `ISSUE=WORKFLOW[:PROFILE]` |
| `.claude/skills/run-watched/SKILL.md`・`.claude/skills/series-create/SKILL.md` | Issue ごとの profile の扱い |
| 文書 | 「影響ドキュメント」節 |

## 方針

最小侵襲で、既存の `member_profiles()` → preflight → dry-run の流れに member の指定と state の記録を足し、その結果をそのまま子 argv まで運ぶ。

```python
# models.py
class SeriesMember(BaseModel):
    issue: int; workflow: str
    profile: str | None = None   # validator: TIER_NAME_PATTERN に合うこと

def series_fingerprint(config):
    payload = config.model_dump(mode="json")
    for m in payload["members"]:
        if m.get("profile") is None:
            m.pop("profile", None)
    ...  # 以降は今と同じ

# loader.py
MemberProfile.origin: Literal["member", "recorded", "inherited", "current"]

def member_profiles(series, config, inherited, recorded=None):
    for i, m in enumerate(series.members):
        explicit, origin = first_of(
            (inherited.get(i), "inherited"), ((recorded or {}).get(i), "recorded"),
            (m.profile, "member"), default=(None, "current"))
        selection = select_profile(explicit, config.execution.profile,
                                   config.execution.profile_source, config.profiles)
        # 未定義はエラー文言に member と出所（inherited / recorded / member）を付ける

def recorded_member_profiles(state_path, issue_closed) -> dict[int, str]:
    # state.json が無い → {}。次をすべて満たす member だけ返す:
    #   status != "completed"、profile が非 null、issue_closed(issue) が False
    # issue_closed は inherited_member_profiles と同じ provider 由来の関数（Issue ごとに1回だけ問い合わせる
    # よう CLI 側で memo 化して両関数に渡す）。closed の member は再開も起動もされないので記録名を読まない

# commands/series.py (cmd_run_series)
inherited = inherited_member_profiles(...) if resume else {}
recorded  = recorded_member_profiles(state_path, issue_closed) if resume else {}
validate_series_members(series, config, inherited, recorded)
profiles = member_profiles(series, config, inherited, recorded)
# dry-run: 表示して終了 / 実行: SeriesRunner(..., member_profiles=[p.selection.name for p in profiles])

# runner.py
SeriesState.create(config, member_profiles)            # 新規: 決めた名前を記録
_prepare_state(resume): 未完了で state.profile が null の member に member_profiles[i] を記録
  # 決定事項 5（旧 state はその時点の設定で決める）。以後の再開ではこの記録を使う
_execute_member(state, i, profile=state.members[i].profile)   # 新規・未開始
_resume_member: profile = read_profile_name(plan.run_dir) or state.members[i].profile
  # plan_recovery(profile=profile) にも同じ値。argv の --profile 付与は _execute_member に一本化
argv += ["--profile", profile] if profile is not None
```

- `SeriesRunner` の `member_profiles` を省いたとき（直接使うテスト等）は `[m.profile for m in config.members]` を使う。長さが members と違えば `ValueError`。
- `_prepare_state(resume)` の members 照合（issue, workflow の組）は変えない。YAML の profile の変更は fingerprint 照合で検出される。
- `run_watched`: `PlanDeps` に `profiles`・`configured_profile`・`configured_source` を足し（`main` で `KajiConfig` から詰める）、member ごとに `select_profile(specified, ...)` で `effective_profile` / `profile_origin` を出す。未定義の指定は `WorkflowValidationError` を捕まえて exit 2。`wf:*` ラベルは workflow だけを決め、profile は決めない（profile ラベルは範囲外）。
- `Draft` は `DraftMember.profile: str | None = None` の追加だけで `schema_version` は 1 のまま（追加項目は既定値付きなので既存 draft はそのまま読める）。
- skill: `/run-watched` は「Issue ごとに丁寧版などを頼まれたら `--member <issue>=<workflow>:<profile>`」と、承認表に profile と出所を出すことを書く。`/series-create` は `--workflow <issue>=<path>[:<profile>]` を受け、生成器に渡し、報告に member ごとの profile を含める。

## 重要判断 provenance

| 判断 | 方針 | 出所または仮定 | 設計での具体化 |
|---|---|---|---|
| member に profile を足し、子に常に `--profile` で渡す | 提案 1・2 のとおり | Issue 本文「提案」1・2（保守者が承認した本文、review-ready PASS） | `SeriesMember.profile`、`_execute_member(profile=...)` に付与を一本化 |
| 起動時の優先順 | member > config.local > config > default | Issue「提案」3 | `select_profile` の `cli` 引数に member の指定を渡す（既存関数の再利用） |
| 再開時の優先順 | 親 `profile.json` > state 記録名 | 決定事項 1・3、ADR 014 決定 5、#612 決定事項 9 | CLI の preflight（`member_profiles`）と runner の `_resume_member` の両方で同じ順。記録 null 時は起動時の順 |
| 名前を state に記録 | `MemberState.profile`、`none` は null | 決定事項 2 | `SeriesState.create(config, profiles)`、旧 state の未開始 member は再開時に決めて記録 |
| fingerprint 互換 | None の profile キーだけを除去 | 決定事項 4（Issue 本文で現行値と照合済み） | 固定 YAML の fingerprint を等値で検証するテスト |
| 旧 state の扱い・downgrade 制約 | null として読む／downgrade 時のエラーは受け入れ | 決定事項 5 | `profile: str | None = None` の既定値 |
| YAML の項目名 `profile` | `profile` | 仮定（Issue「仮定」節。設計レビューで確認） | — |
| `run_watched plan` の書式 | `--member <issue>=<workflow>[:<profile>]`、`--workflow` にも同じ接尾辞 | 仮定（Issue「仮定」節）。`--workflow` への拡張は AI 仮定: 同じ解析関数で済み、全 member 一律指定の既存用途と対称。review-design で確認 | 最後の `:` で分割、文法検査 |
| plan JSON の項目名（`effective_profile` / `profile_origin`） | 上記 | AI 仮定（両方向の扉。skill と script 内で閉じる内部契約）。review-design で確認 | 完了条件「profile とその出所（指定 / 設定）」に対応 |
| dry-run / validate-series の出所表示文言 | `member` / `recorded` / `inherited` / `current: <source>` | AI 仮定（表示のみ、安く直せる）。review-design で確認 | 既存の `(current)` / `(inherited)` を拡張 |
| 実行開始時に member の profile 行を出す | 出す | AI 仮定（ログ追加のみ）。根拠: ユースケース「表示と実際の一致」をログで確かめられる。review-code で確認 | — |
| 子 `profile.json` の `source` が `cli` になる | 受け入れる | AI 仮定。根拠: 提案 2 が「常に `--profile` で渡す」と決めており、引き継ぎは名前だけを読む（`read_profile_name`）。review-design で確認 | — |
| `kaji status --series` に profile を出すか | 出さない | AI 仮定（範囲最小。schema への任意項目追加は後からでも可能） | — |

未決の一方向の扉は無い（`state.json` の形式変更・fingerprint 互換・downgrade 制約という一方向寄りの軸は、すべて決定事項 4・5 で保守者が決めている）。

## テスト戦略

### 変更タイプ

- 実行時コードの変更（series モデル・state・runner・CLI・run_watched script）＋ skill / docs の更新

### 実行時コードの変更

#### Small テスト

- **OB 1 再現（修正前 Red）**: `SeriesConfig.model_validate` が member の `profile: "thorough"` を受け付ける。文法違反（`"Thorough"`、空文字、bool）は拒否
- **fingerprint 互換**: profile の無い固定 YAML 相当の `SeriesConfig` の fingerprint が、修正前のコードで計算した値（テストにリテラルで固定、`parent_issue` あり / なしの2件）と等しい。profile を書いた member では値が変わる。`parent_issue: null` の扱いが変わらない
- **OB 3 再現（修正前 Red）**: `run_watched` の `--member` 解析が `102=dev:thorough` を `(dev, thorough)` に、`101=dev` を `(dev, None)` に分ける。`102=dev:`・`102=dev:Bad` は入力エラー
- `member_profiles` の優先順: inherited > recorded > member > config（config.local / config / default / none）と各 origin。未定義の member 指定・記録名のエラー文言に member 番号と出所が入る
- `MemberState` / `SeriesState.load` が profile の無い旧 JSON を null として読む
- `series_generate` の `ISSUE=WORKFLOW:PROFILE` 解析と生成 YAML（指定ありだけ `profile:` を出す）

#### Medium テスト

- **OB 4 再現（修正前 Red）**: member に profile を書いた series で `SeriesRunner` に argv 記録の偽 launcher を渡し、子 argv に `--profile thorough` が1回だけ入る。指定の無い member には CLI が決めた名前（例 `claude-only`）が入り、`none` 構成では `--profile` が入らない
- **起動後の設定変更**: 1つ目の member の起動時に偽 launcher が `config.local.toml` の `[execution] profile` を書き換えても、2つ目の member の argv は起動時に決めた名前のまま。`state.json` に記録名がある
- **`--resume` で記録名を使う**: state に `profile: thorough` が記録された pending member を、`config.local.toml` を別 profile にした状態で `cmd_run_series --resume` 相当（`inherited` / `recorded` を経て runner まで）で再開し、argv に `--profile thorough`。dry-run の出所は `recorded`
- **closed member の未使用の記録名で止めない（review-design Finding 1）**: state で member 1 が failed（および interrupted / running の各ケース）・記録名 `gone`、member 2 が pending、`gone` は設定から削除済み、現在の選択は `alt`、member 1 の Issue は closed/completed。`run-series --resume --dry-run` が exit 0 で member 1 を `gone` で検査せず（出所は `current`）、実再開では runner が member 1 を完了として飛ばし、member 2 の argv が state 記録名（または記録 null なら `alt`）で起動する。既存の `test_closed_member_does_not_inherit_its_unused_parent_profile`・`test_completed_running_member_lets_the_series_continue` と同じ fixture を、親記録ではなく state 記録名で組む
- **open member の削除済み記録名は止める**: 上と同じ state で member 1 の Issue が open なら、`--resume --dry-run` も実再開も preflight で止まる（exit 2、member と出所 `recorded` をエラー文言に含む）。子プロセスは起動しない
- **再開で親記録が member 指定より強い**: failed member の親 run の `profile.json` が `claude-only`、YAML の member が `profile: thorough`（fingerprint 一致の state）→ 再開の argv は `--profile claude-only`、dry-run の出所は `inherited`。親記録が無い / null なら state 記録名
- **0.28.0 の state からの再開**: profile の無い旧形式の `state.json`（fingerprint は profile 無し YAML と一致）から `--resume` でき、未開始 member にその時点の選択が記録され `--profile` で渡る
- `kaji validate-series` と `--dry-run` の出力に member ごとの profile と出所が出る。未定義の member 指定は既存の CLI 契約どおり `validate-series` が exit 1、`run-series --dry-run` が exit 2（`commands/series.py` の `SeriesValidationError` → `EXIT_INVALID_INPUT`、既存 `test_deleted_inherited_profile_stops_before_runner` と同じ）（既存の `tests/test_profiles_medium.py` の series 系テスト、例 `test_without_resume_every_member_uses_current_selection` は出所表示の変更に合わせて更新）
- `run_watched plan`: `--member 102=dev:thorough` で `members[]` に `profile` / `effective_profile` / `profile_origin` が出て draft と生成 YAML に `profile: thorough` が入る。指定なしの member は `profile_origin: config`・YAML に `profile` 無し。未定義 profile は exit 2・draft 無し。既存 draft（profile 無し）が読める
- **`profile.json` への記録**: 子 argv の `--profile <name>` で `kaji run` が `profile.json` に名前を記録することは #612 の既存テスト（`tests/test_profiles_medium.py` 等）が担う。implement で該当テストの存在を確認し、無ければ `--profile` 付き `kaji run`（exec だけの workflow）で `profile.json` の `profile` を確かめる Medium テストを足す。series 側は「argv に名前が入る」までを検証し、2つをつないで完了条件 1 を満たす

#### Large テスト

- 既存の `tests/test_series_cli_large_local.py`（ネットワーク無しの実 CLI subprocess）に、member に `profile` を書いた YAML で `kaji validate-series` / `kaji run-series --dry-run` が exit 0 で profile 行を出すケースを1つ足す（OB 1 の実 CLI 経路）
- 実 GitHub API・実 agent を使う E2E は追加しない。理由: 変更は series の YAML/state/argv の受け渡しに閉じ、外部 API の振る舞いに依存しない。子 argv と `profile.json` の連結は Medium で決定的に検証できる（testing-convention の 4 条件: 1 既存の実行時挙動を Medium で固定、2 provider/agent 側の挙動は既存テストで検出済み、3 実 API は共有環境を汚す、4 保守コストに見合う追加価値が無い）

### 長時間 acceptance の配置

- None。根拠: acceptance はすべて pytest（Small / Medium / large_local）と `make check` で、入れ子の `kaji run`・外部 agent を含む dogfooding・環境ごとの再実行を要しない。1回の実行時間は既存の series 系テストと同程度（数十秒）で、step timeout 2400 秒の 25% を超えない

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | ADR 014 決定 5（再開は記録名を引き継ぐ）を保つ。series の member 指定は ADR 014 決定 3 の `kaji run --profile`（最優先の明示指定）を series から使う具体化で、新しい技術選択ではない |
| docs/ARCHITECTURE.md（en / ja） | あり | 構成要素は増えないが、series の state の項目（member ごとの profile 名）と、`validate_series_members()` に至る profile 名の決め方（`recorded_member_profiles()` を含む）の説明が変わる（implement の Pre-Handoff Review point 1 で追加） |
| docs/dev/workflow_guide.md（en / ja） | あり | § Profiles の「series には `--profile` が無い」、series YAML 例への `profile` 追記、`/series-create` の「thorough / fable などの変種は `--workflow` 上書き時だけ」 |
| docs/cli-guides/watch.md（en / ja） | あり | `run_watched plan` の `--member <issue>=<workflow>[:<profile>]` |
| docs/cli-guides/failure-recovery.md（en / ja） | あり | series 再開で親記録が無い / null の member は state の記録名を使う |
| docs/reference/configuration.md（en / ja） | あり | § `[profiles]` が「`kaji run-series --resume` は記録名を `--profile` で引き継ぐ」とだけ説明している（`configuration.md:261`）。series の member の `profile` が `[execution] profile` より優先し、起動時に決めた名前を state に記録して子に渡すこと、再開時の順を足す |
| docs/cli-guides/（run-status） | なし | `kaji status --json` の出力は変えない |
| .github/labels.yml | あり | 先頭注記 `wf:* (4)`・合計 39 → `wf:* (3)`・合計 38、`wf:*` 節見出しの件数 |
| docs/dev/labels.md（en / ja） | あり | `labels.yml` と同じ古い件数（`wf:* (4)`・39）。同じ訂正をする（implement の Pre-Handoff Review point 2 で追加） |
| .claude/skills/run-watched・series-create | あり | Issue ごとの profile の書式と報告 |
| AGENTS.md | なし | 規約の変更なし |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用・要約） |
|---|---|---|
| Issue #638 本文 | https://github.com/apokamo/kaji/issues/638 | OB 1〜4、提案 1〜6、決定事項 1〜5、仮定、完了条件 |
| ADR 014 | `docs/adr/014-workflow-step-tier-profiles.md` | 決定 3「`kaji run --profile` ＞ `config.local.toml` ＞ `config.toml` ＞ `default`」、決定 5「自動の再開（… series の再開）は元の run の記録にあるプロファイル名だけを `--profile` で引き継ぐ」 |
| Issue #612 | https://github.com/apokamo/kaji/issues/612 | 「`kaji series run` に `--profile` は足さない」は仮定節。決定事項 9 は再開時の名前の引き継ぎ |
| profile の選択 | `kaji_harness/profiles.py`（`select_profile`、`read_profile_name`） | `cli` 引数があれば最優先、未定義は `WorkflowValidationError`。記録が無い / `profile: null` は None |
| series 実装 | `kaji_harness/series/models.py`・`loader.py`・`runner.py`・`state.py`、`kaji_harness/commands/series.py` | `SeriesMember` は `issue`・`workflow` のみ（`extra="forbid"`）。`--profile` を付けるのは `_resume_member` だけ。`member_profiles()` の結果は表示と preflight にしか使われない |
| run_watched | `kaji_harness/scripts/run_watched.py`（`_parse_members`、`run_plan`、`DraftMember`、`_yaml_content`） | `--member <issue>=<workflow>` のみ。YAML は `exclude_none=True` で生成 |
| status schema | `kaji_harness/runstate/schema.py` `_MEMBER_FIELDS` | 列挙した項目だけを出すので `MemberState` への追加は出力に出ない |
| v0.27.0 の変種 | `git show v0.27.0:.kaji/wf/custom/dev/dev-thorough.yaml`、`git show v0.27.0:.github/labels.yml` | 0.27.0 では member の workflow パスで丁寧版を選べた（EB の根拠） |
| testing-convention | `docs/dev/testing-convention.md` | テストサイズの定義と、恒久テストを足さない場合の 4 条件 |
| Pydantic | https://docs.pydantic.dev/latest/concepts/serialization/#model_dump | `exclude_none` はモデル全体の None を除くので、`parent_issue: null` も消える（決定事項 4 で個別除去を選ぶ根拠） |

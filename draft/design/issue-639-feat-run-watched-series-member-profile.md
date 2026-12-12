# [設計] `/run-watched` で止まった series の続きを起動し、member の profile を引き継ぐ

Issue: #639

## 概要

`run_watched plan` が、止まった series に `pending` のまま残った `state:planned` の Issue を「止まった series の続き」として受け付け、新しい series として監視付きで起動できるようにする。続きの member の profile は、前の series の YAML の member の `profile` を既定として引き継ぎ、plan の表に出所を出し、Issue ごとに上書きできる。

## 背景・目的

### 現状

- `kaji_harness/scripts/run_watched.py` の `classify()` は `state:planned` を `_BLOCKING_STATE_LABELS` の 1 つとして除外する（`state_label`）。series が止まると、まだ始まっていない member には `state:planned` が残るため、`/run-watched` に渡しても対象から外れる。
- `.claude/skills/watch-triage/SKILL.md` は「残りの member は保守者が `/run-watched` で起動する（`run-series --resume` は使わない）」と案内しているが、その経路が今の kaji では通らない。
- #638 で series の member に `profile` を書けるようになったが、続きを新しい series で起動するとき、保守者が指定し直さなければ Issue ごとに選んだ profile は設定の値に戻る。

### ユースケース

- 保守者として、止まった series に残った Issue を `/run-watched` に渡し、新しい series として監視付きで起動したい。ラベルを手で戻したり、監視の無い `kaji run-series` で起動したりせずに続けられるからである。
- 保守者として、続きを起動するとき、前の series で Issue ごとに選んだ profile（`thorough` など）を指定し直さなくても保ち、必要なら Issue ごとに変えたい（kamo2 の実績: 起動し直した Issue 21 件のうち 19 件は同じ選択、2 件は変更）。

### 代替案と採らなかった理由

| 代替案 | 採らなかった理由 |
|---|---|
| `kaji run-series --resume` を使う | 失敗した member を最初の step からやり直す。watch-triage が使わないと決めている（`.claude/skills/watch-triage/SKILL.md`）。kamo2 の実績でも 0 件 |
| 保守者が `state:planned` を手で外してから `/run-watched` に渡す | 止まった series の記録と GitHub のラベルが食い違い、手作業が要る。kamo2 #2225 もラベルを変えない方針 |
| 前の series の `state.json` の `members[].profile` を引き継ぐ | `state.json` には起動時に設定まで含めて解決した名前（実効 profile）が入る（`kaji_harness/commands/series.py` の `member_profiles=[profile.selection.name ...]`）。これを引き継ぐと、設定から決まっていた profile まで明示の指定として固定してしまい、保守者の判断 2（YAML の member の `profile` を既定とする）と完了条件「YAML に `profile` が無いときは今の決め方に従う」に反する |

## インターフェース

### 入力

CLI は変えない（新しい引数は足さない）。

```
python -m kaji_harness.scripts.run_watched plan --issues <n,...> [--workflow <wf>[:<profile>]]
    [--member <issue>=<wf>[:<profile>] ...] [--chosen-by-skill] [--order-ambiguous]
```

新たに読むもの（読むだけで書かない）:

| 読むもの | 用途 |
|---|---|
| `<artifacts>/_series/*/state.json`（`runstate.query.list_series`） | 続きの判定（series の `status`・`updated_at`、member の `issue`・`status`） |
| `<repo_root>/.kaji/series/<series_id>.yaml` | 前の series の member の `profile`（続きの member があり、その Issue に profile の明示が無いときだけ読む） |

### 出力

`plan` の JSON（stdout）に次を足す。既存のキーは変えない。

| キー | 型 | 内容 |
|---|---|---|
| `members[].continues` | `str \| null` | 続きなら止まった series の ID。続きでなければ `null` |
| `members[].profile_origin` | `"specified" \| "previous_series" \| "config"` | 既存の `specified` / `config` に `previous_series`（前の series から引き継ぎ）を足す |
| `members[].profile` | `str \| null` | 引き継いだ profile も入る（新しい series YAML の member の `profile` に書かれる） |
| `continuations` | `{"<issue>": "<series_id>"}` | 続きと判定した Issue（除外・`needs_selection` に回ったものも含む） |
| `continuation_error` | `str \| null` | series の state を読めず続きの判定をあきらめた理由。読めたら `null` |
| `approval_required` | `bool` | 続きの member が 1 件以上あれば `true`（既存の条件に OR で足す） |

draft（`<artifacts>/_watch/run-watched/<draft-id>.json`）の `DraftMember` に `continues: str | None = None` を足す。既定値があるので、既存の schema v1 の draft はそのまま読める（`schema_version` は 1 のまま）。

`execute` の副作用は変えない。続きの member には `state:planned` が既に付いているので、段 5（`label()`）は既存の分岐どおり `edit_issue` を呼ばない。止まった series の `state.json` と YAML には書かない。

### 使用例

```bash
# s638-639 が #638 で止まり、#639（pending, state:planned）が残っている。
# s638-639.yaml の #639 は profile: thorough。
python -m kaji_harness.scripts.run_watched plan --issues 639 --workflow dev
# → members: [{"issue": 639, "workflow": ".kaji/wf/official/dev.yaml", "profile": "thorough",
#              "effective_profile": "thorough", "profile_origin": "previous_series",
#              "continues": "s638-639"}]
#   approval_required: true

# 続きの profile を Issue ごとに変える
python -m kaji_harness.scripts.run_watched plan --issues 639 --member 639=dev:claude-only
# → profile_origin: "specified", continues: "s638-639"
```

### エラー

| 状況 | 結果 |
|---|---|
| 引き継いだ profile が今の設定に無い | exit 2、draft を作らない。`error` に `#<issue>: profile '<name>' from series <id> is not defined (defined: ...)` |
| 続きの member に profile の明示が無く、前の series の YAML が無い・読めない・schema に合わない・fingerprint が state と合わない | exit 2、draft を作らない。`error` にその Issue と series と理由を出し、`--member <issue>=<workflow>:<profile>` での明示を促す |
| series の state を 1 つでも読めない（`read_errors` がある、`status` が kaji の値でない） | 続きの判定を全件あきらめる（fail closed）。`state:planned` の Issue は今と同じく `state_label` で除外し、`continuation_error` に理由を出す |
| 続きの判定に当たらない `state:planned`（動いている series の member、どの series にも入っていない、今の series が止まっていない、member が `pending` でない） | 今と同じく `state_label` で除外 |
| `execute` の段 1（`recheck()`）で、続きの判定が draft と変わった（止まった series が `--resume` された等） | exit 2（既存の「外部の状態の相違」と同じ扱い） |

## 制約・前提条件

- 止まった series の `state.json` と YAML は読むだけで変えない。続きの Issue の `state:planned` も付いたまま（完了条件）。
- workflow は前の series から引き継がない。今と同じく引数か `wf:*` ラベルで決め、食い違えば `workflow_mismatch` で除外する。どちらも無ければ `needs_selection`（保守者の判断 1）。
- profile の優先順: `--member` / `--workflow` の `:<profile>` で明示した profile > 前の series の YAML の member の `profile` > 設定（`config.local.toml` > `config.toml` > `default`。`select_profile`）。workflow を引数と `wf:*` ラベルのどちらで決めても同じ（保守者の判断 3）。
- profile と workflow の組み合わせの検査は今と同じく `select_profile`（plan）と `validate-series`（execute 段 3）が行う（保守者の判断 4）。
- `state:planned` 以外のブロック用ラベル（`state:running` / `state:aborted` / `state:done` / `state:hold` / `state:needs-maintainer`）と、`state:*` が 2 個以上（`state_conflict`）は、続きであっても今と同じく除外する。
- 続きの member に対しても、`run_alive_or_unknown` / `worktree_or_pr` の検査は今と同じく行う。
- 依存: `runstate.query.list_series`、`series.loader.parse_series`、`series.models.series_fingerprint`、`profiles.select_profile`（いずれも既存）。新しい外部依存は無い。
- 性能: series の state の読み込みは plan 1 回につき 1 回（`state:planned` の Issue が 1 件も無ければ読まない）。前の series の YAML は続きの series ごとに 1 回。

## 変更範囲

| ファイル | 変更 |
|---|---|
| `kaji_harness/scripts/run_watched_continuation.py`（新規） | 続きの判定と、前の series の YAML からの profile の読み出し |
| `kaji_harness/scripts/run_watched.py` | `classify()` に `continues`、`approval_required()` に続きの件数、`run_plan()` の profile の決め方と出力、`DraftMember.continues`、`_Executor.recheck()` の続きの再判定 |
| `.claude/skills/run-watched/SKILL.md` | 続きの起動、承認、profile の引き継ぎと上書きの説明 |
| `.claude/skills/watch-triage/SKILL.md` | 残りの member を `/run-watched` に渡すと続きとして承認つきで起動される旨（案内の文言の補足） |
| `docs/cli-guides/watch.md` / `docs/cli-guides/watch.ja.md` | `/run-watched` の節に続きの判定、出力キー、承認、profile の出所を足す |
| `tests/` | 下記のテスト戦略 |

## 方針

### 1. 続きの判定（`run_watched_continuation.py`）

```
SERIES_STATUSES = {"running", "stopped", "completed"}  # SeriesState.status の Literal から導く

@dataclass(frozen=True)
class Continuations:
    by_issue: Mapping[int, str]   # Issue → 止まった series の ID
    error: str | None             # 読めなかった理由

def stopped_series_of(series_list, issue) -> str | None:   # 純関数
    current = その Issue を members に含む series のうち (updated_at, id) が最大のもの
    if current is None or current.status != "stopped" or その member の status != "pending":
        return None
    if status == "running" の series のどれかの members に issue が入っている:
        return None
    return current.id

def find_continuations(artifacts_dir, issues) -> Continuations:
    if not issues: return Continuations()          # state:planned が無ければ読まない
    series_list = list_series(artifacts_dir)
    if どれかに read_errors がある or status が SERIES_STATUSES に無い or updated_at が None:
        return Continuations(error=...)            # fail closed（全件あきらめる）
    return Continuations(by_issue={i: sid for i in issues if (sid := stopped_series_of(...))})
```

- 「今の series」の選び方は kamo2 の `lane_watch.facts.current_series`（`(updated_at, series_id)` が最大）に合わせる。同じ Issue が複数の series（`s638-639` と `s638-639-r2` など）に入っていても、最後に更新された series だけで判定する。
- `updated_at` は ISO 8601（`SeriesState._now_iso()`）。比較は `datetime.fromisoformat` で行い、解釈できなければ fail closed。
- member の `status` が `failed` / `interrupted` のものは続きではない（それは `--resume` の領分で、watch-triage の判断を経る）。

### 2. 前の series の profile（`run_watched_continuation.py`）

```
def previous_series_profiles(repo_root, artifacts_dir, series_id) -> dict[int, str | None]:
    path = repo_root / ".kaji/series" / f"{series_id}.yaml"
    series = parse_series(path)                         # SeriesValidationError → ContinuationProfileError
    state = SeriesState.load(series_state_path(artifacts_dir, series_id))
    if series.id != series_id or series_fingerprint(series) != state.fingerprint:
        raise ContinuationProfileError(...)              # 起動した YAML と同じと確かめられない
    return {m.issue: m.profile for m in series.members}  # profile が無い member は None
```

- YAML の場所は `.kaji/series/<series_id>.yaml` とする。`state.json` は YAML のパスを持たないが、`/run-watched` の `execute` は `.kaji/series/{series_id}.yaml` に書き、`/series-create` も「ID 名の YAML を `.kaji/series` に置く」と定めている。
- fingerprint は member の `profile` を含む（`series_fingerprint`）。一致すれば、その YAML は止まった series を起動したときの内容と同じで、`profile` の有無も起動時のとおりと確かめられる。#638 より前の series（`profile` の無い YAML）も fingerprint は以前と同じなので一致する。
- 読むのは、続きの member のうち profile の明示が無いものがある series だけ。明示があれば YAML を読まずに済み、YAML が無くても保守者は `--member` で先へ進める。

### 3. `run_plan()` の流れ

```
facts, view = gather_facts(...)                        # 今と同じ
planned = [state:planned が付いた open の Issue]          # 1 回だけ集める（2 パス目で分類）
found = find_continuations(artifacts_dir, planned)
for issue in issues:
    continues = found.by_issue.get(issue)
    reason = classify(facts, workflow_arg=..., wf_label_path=..., continues=continues)
    ...（除外・needs_selection は今と同じ）
    explicit = specified_profile if arg_path is not None else None   # 今と同じ
    if explicit is not None:           profile, origin = explicit, "specified"
    elif continues is not None:        profile, origin = previous[continues][issue], "previous_series"
                                       if profile is None: origin = "config"
    else:                              profile, origin = None, "config"
    selection = select_profile(profile, configured..., profiles)   # 未定義 → profile_errors
    DraftMember(issue, workflow, profile=profile, continues=continues)
approval_required(..., continuations=件数(members のうち continues あり))
```

- `classify()` の変更: `state_labels == ["state:planned"]` かつ `continues is not None` のときだけ、`state_label` で除外しない。ほかの判定の順と結果は変えない。
- 引き継いだ profile は `DraftMember.profile` に入れ、新しい series YAML の member の `profile` として書く。これで子の run と新しい series の state が #638 の経路どおりその profile を使い、さらにその series が止まったときも同じ profile を引き継げる。
- `profile_origin` の値は `previous_series` とする。`series.loader.MemberProfileOrigin` の `inherited`（親 run の記録）と意味が違うため、同じ語を使わない。
- `--workflow dev:thorough` のように全 member に掛かる `:<profile>` も「明示」として扱い、前の series の profile より優先する（今の `profile_origin: "specified"` と同じ扱い。重要判断の表を参照）。

### 4. `execute` の段 1（`recheck()`）

- draft の member のうち `continues` を持つものについて、`find_continuations` を引き直し、同じ series ID であることを確かめる。違えば（続きでなくなった・別の series の続きになった・state を読めない）exit 2 で止める（kamo2 の `_continuation_change` と同じ考え方）。
- `continues` の無い member は今のラベル照合だけで足りる（snapshot に `state:planned` が無いので、誰かが付ければ既存の照合で止まる）。
- `recheck()` は series の起動前にだけ呼ばれる（`launched` のとき呼ばない）。新しい series の `state.json` は `run-series` の起動時に作られるため、段 1 の再判定が自分の series を「動いている series」として数えることは無い。
- 段 5 前の `record_member_origins()` は今と同じく新しい series ID で起動元を書く（続きの Issue の起動元の記録は新しい series に移る）。

### 5. skill と文書

- `run-watched` skill: Step 1 に「止まった series の残りもそのまま `--issues` に渡す」、Step 2 の表に `continues` と `profile_origin`（`specified` / `previous_series` / `config`）を足す。続きを含む plan は必ず承認を取る。前の YAML が無いエラーのときは、保守者に profile を確かめて `--member` で明示し直す（skill が勝手に profile を選ばない）。
- `watch-triage` skill: 案内の文言はそのまま有効になる。「`/run-watched` に渡すと止まった series の続きとして承認つきで起動され、profile は前の series から引き継ぐ」と補足する。

## 重要判断 provenance

| 判断 | 方針 | 出所または仮定 | 設計での具体化 |
|---|---|---|---|
| #638 から切り出す | 本 Issue で続きの起動と profile の引き継ぎを扱う | 保守者の承認（Issue 本文の重要判断表） | member の profile・子 run への受け渡し・state・fingerprint は #638 の実装をそのまま使い、変えない |
| 続きの workflow | 引き継がない。引数か `wf:*` ラベル、食い違えば除外 | 保守者の判断 1（https://github.com/apokamo/kaji/issues/639#issuecomment-7629188915 ） | 続きの member でも `classify()` の `workflow_mismatch` と `needs_selection` の経路を変えない |
| 続きの profile の既定 | 前の series の YAML の member の `profile` を既定にし、出所を出し、Issue ごとに上書きできる | 保守者の判断 2（同コメント） | 出所の値を `previous_series` とする。`state.json` の実効 profile ではなく YAML を読む（代替案の表）。引き継いだ profile を新しい YAML に書く |
| profile の優先順 | 明示 > 前の series の YAML > 設定。workflow の決め方に関係なく同じ | 保守者の判断 3（同コメント） | `wf:*` ラベルで workflow が決まった member にも引き継ぎを掛ける（今のコードは引数があるときだけ profile を付ける） |
| workflow との組み合わせ | 独立に選び、plan と `validate-series` が検査。引き継いだ profile が無ければ plan がエラー | 保守者の判断 4（同コメント） | 既存の `profile_errors` の経路で exit 2、`error` に series ID を足す |
| 続きの判定の条件 | 止まった series（今の series が `stopped`）、member が `pending`、`running` の series に入っていない、`state:planned` | AI 仮定（本文の重要判断表で「設計レビューで確かめる」）。根拠: kamo2 #2225 の `continuation.py`。確かめる場所: review-design | 「今の series」を `(updated_at, id)` 最大で選ぶ。state を 1 つでも読めなければ全件あきらめる（fail closed）。`state:planned` 以外の state ラベルは続きでも除外 |
| 続きに承認を要求する | 続きの member が 1 件以上なら `approval_required: true` | AI 仮定（本文の重要判断表）。根拠: kamo2 の run-watched skill の承認の要否。確かめる場所: review-design | `approval_required()` に引数 `continuations` を足す |
| 前の series の YAML の場所と同一性 | `.kaji/series/<series_id>.yaml` を読み、fingerprint が `state.json` と一致したときだけ使う | AI 仮定。根拠: `run_watched.py` の `yaml_path=f".kaji/series/{series_id}.yaml"`、`/series-create` の「ID 名の YAML」、main checkout の `.kaji/series/*.yaml` 全件で `id` とファイル名が一致（設計時に確認）。確かめる場所: review-design | — |
| 前の YAML を確かめられないとき | profile の明示が無い続きの member があれば plan をエラーにし、`--member` での明示を促す | AI 仮定（両方向の扉）。根拠: 本 Issue の目的は「profile が黙って元に戻る」ことを防ぐこと。設定の値に落とすと黙って戻る。完了条件が「引き継ぐものが無い」とするのは YAML に `profile` が無いときだけ。確かめる場所: review-design。代わりに「設定に落として表に注記する」案もある | `profile` が無い YAML（#638 より前）は「引き継ぐものが無い」として `config` |
| 全 member に掛かる `--workflow <wf>:<profile>` の扱い | 明示として前の series の profile より優先する | AI 仮定（両方向の扉）。根拠: 保守者の判断 3 は `--member` の形を挙げるが、今の plan は `--workflow` の `:<profile>` も `specified` として扱い、どちらも保守者がその plan で書いた値である。続きを含む plan は承認が要り、表に `profile_origin` が出るので取り違えに気づける。確かめる場所: review-design | — |

一方向の扉で未決のものは無い。workflow の扱いと profile の優先順は保守者が決めており、残りは plan の表と承認で見える、後から安く直せる判断である。

## テスト戦略

### 変更タイプ

- 実行時のコードの変更（`run_watched plan` / `execute` の判定と出力）と、skill・文書の更新。

### Small テスト（`tests/test_run_watched_continuation.py` 新規、`tests/test_run_watched_plan.py`）

- `stopped_series_of`: 止まった series の `pending` は続き。`failed` / `interrupted` / `completed` の member、今の series が `running` / `completed`、別の `running` series に入っている、どの series にも入っていない、は続きでない。複数の series に入っているときは `updated_at` が最新の series で判定する。
- `find_continuations`: `issues` が空なら state を読まない。`read_errors` のある series・kaji の値でない `status`・解釈できない `updated_at` が 1 つでもあれば `error` を返し `by_issue` は空。
- `classify()`: `state:planned` だけで `continues` ありなら除外しない。`continues` なしなら `state_label`。`continues` があっても `state:hold` などは `state_label`、`state:*` 2 個は `state_conflict`。
- `approval_required()`: 続きが 1 件以上で `true`。
- `previous_series_profiles`: YAML の member の `profile` を返す。`profile` の無い YAML は `None`。YAML が無い・schema 不正・`id` 不一致・fingerprint 不一致はエラー。
- `DraftMember` に `continues` の無い既存の draft JSON が読めること。

### Medium テスト（`tests/test_run_watched_plan_continuation.py` 新規。fake provider と tmp の artifacts / repo を使う。`pytest.mark.medium`）

- `run_plan`: 続きの Issue が members に入り、`continues`・`profile_origin: "previous_series"`・`effective_profile` が出て、`approval_required: true`。動いている series の member、どの series にも入っていない、state を読めない、の `state:planned` は `state_label` で除外。
- profile の優先順: `--member <issue>=<wf>:<profile>` が引き継ぎより優先（`specified`）。`wf:*` ラベルで workflow が決まっても引き継ぐ。前の YAML に `profile` が無ければ `config`。引き継いだ profile が設定に無ければ exit 2 で draft を作らない。前の YAML が無く明示も無ければ exit 2、明示があれば YAML が無くても通る。
- workflow: 続きの member でも引数と `wf:*` が食い違えば `workflow_mismatch`、どちらも無ければ `needs_selection`。前の series の workflow は使わない（前の YAML と違う workflow を引数で渡すとそれが使われる）。
- 保存した draft と、`_yaml_content` が作る新しい series YAML の member に、引き継いだ profile が入る。
- plan の前後で止まった series の `state.json` と YAML のバイト列が変わらない。

### Medium テスト（`tests/test_run_watched_execute.py` に追加）

- 続きの member を含む draft の `execute`: 段 5 で続きの Issue に `edit_issue` を呼ばず（`state:planned` は付いたまま）、止まった series の `state.json` と YAML のバイト列が変わらず、commit は新しい YAML の追加 1 件だけ。
- 段 1 の再判定: plan の後に止まった series が `running` になった（`--resume` の想定）・state が壊れた、のとき exit 2 で YAML・commit・ラベル・タブを作らない。

### Large テスト（`tests/test_run_watched_continuation_large_local.py` 新規。`pytest.mark.large`, `pytest.mark.large_local`）

- 実際に `python -m kaji_harness.scripts.run_watched plan` を subprocess で起動し、PATH 先頭の fake `gh`（`tests/test_watch_cli_large_local.py` と同じ方式）と、止まった series の `state.json` と YAML を置いた tmp の repo で、CLI の parser → `KajiConfig` → provider → `run_plan` → JSON 出力の配線を通しで確かめる。出力に `continues` と `profile_origin: "previous_series"` が出て、止まった series の `state.json` と YAML が変わらないこと。
- 実 GitHub への接続（`large_forge`）は追加しない。本 Issue は GitHub の読み書きの経路（provider の `view_issue` / `edit_issue`）を変えず、続きの判定はローカルの artifacts と YAML だけを読む。provider の接続は既存のテストが覆っており、testing-convention の正当な理由「既存のゲートが欠陥のパターンを捕まえられる」に当たる。`execute` は Herdr と push が要るため Large にはせず、続きの差分（ラベルを付けない・前の series を変えない・段 1 の再判定）は Medium の fake で決定的に確かめる。

### 長時間 acceptance の配置

- None。入れ子の `kaji run`・外部 agent を含む dogfooding・環境を作り直す acceptance は無い。追加するテストは fake と tmp のファイルで完結し、Large-local も subprocess 1 回の plan で数秒で終わる（既存の `test_watch_cli_large_local.py` と同じ規模）。

## 影響ドキュメント

| ドキュメント | 影響 | 理由 |
|---|---|---|
| docs/adr/ | なし | 新しい技術の選択は無い |
| docs/ARCHITECTURE.md | なし | 層の構成は変わらない（scripts 配下に module を 1 つ足すだけ） |
| docs/dev/ | なし | 開発ワークフローの手順は変わらない。`docs/dev/labels.md` の `state:planned` の意味も変わらない（続きの Issue のラベルを変えない） |
| docs/reference/ | なし | 規約・API 仕様の変更は無い |
| docs/cli-guides/watch.md / watch.ja.md | あり | `/run-watched` の節の正本。続きの判定、`continues` / `continuations` / `continuation_error`、`profile_origin` の `previous_series`、承認の条件を足す。watch-triage の案内の行（`/run-watched` after the retry reaches close）も続きとして起動されると補う |
| .claude/skills/run-watched/SKILL.md | あり | 完了条件。続きの起動、承認、profile の引き継ぎと上書き |
| .claude/skills/watch-triage/SKILL.md | あり | 残りの member を `/run-watched` で起動する案内が、続きとして通ることの補足 |
| AGENTS.md | なし | 規約の変更は無い |

## 参照情報（Primary Sources）

| 情報源 | URL / パス | 根拠（引用 / 要約） |
|---|---|---|
| 保守者の判断の記録 | https://github.com/apokamo/kaji/issues/639#issuecomment-7629188915 | 「続きの member の workflow は、今と同じく `run_watched plan` の引数か `wf:*` ラベルで決め、前の series からは引き継がない」「前の series の YAML の member の `profile` を既定として引き継ぐ。plan の表に profile とその出所を出し、Issue ごとに上書きできる」「`--member ...` で明示した profile > 前の series の member の `profile` > 設定」「引き継いだ profile が設定に無くなっていれば、plan がエラーにする」 |
| kaji の現状の分類 | `kaji_harness/scripts/run_watched.py`（`_BLOCKING_STATE_LABELS`、`classify()`、`run_plan()`、`_Executor.recheck()` / `label()`） | `state:planned` を除外する。profile は引数があるときだけ付く（`profile = specified_profile if arg_path is not None else None`）。段 5 は `state:planned` が既にあれば `edit_issue` を呼ばない |
| series の state | `kaji_harness/series/state.py`（`SeriesState`、`MemberState`） | `status: Literal["running", "stopped", "completed"]`、member の `status` は `pending` 等、`fingerprint` と `updated_at` を持ち、YAML のパスは持たない |
| state の実効 profile | `kaji_harness/commands/series.py`（`SeriesRunner(..., member_profiles=[profile.selection.name for profile in profiles])`）、`kaji_harness/series/loader.py`（`member_profiles`） | `state.json` の member の `profile` には設定まで含めて解決した名前が入る。YAML の `profile` とは別物 |
| fingerprint | `kaji_harness/series/models.py`（`series_fingerprint`） | 「A member without `profile` hashes exactly as before Issue #638」。`profile` を含めて正規化した内容の SHA-256 |
| series の読み取り | `kaji_harness/runstate/query.py`（`list_series`）、`kaji_harness/runstate/schema.py`（`series_to_json`） | 全 series の state をフィールド単位で検証し、壊れた所は `read_errors` に出す |
| series YAML の置き場所 | `.claude/skills/series-create/SKILL.md`、`kaji_harness/scripts/run_watched.py`（`yaml_path=f".kaji/series/{series_id}.yaml"`） | 「generate or update an ID-named YAML file under .kaji/series」 |
| watch-triage の案内 | `.claude/skills/watch-triage/SKILL.md` | 「After the retry has gone as far as close, the maintainer starts the rest with `/run-watched` (`run-series --resume` is not used ...)」 |
| 参考実装（kamo2 #2225） | `/home/aki/dev/kamo2/scripts/ops/run_watched/continuation.py`、同 `cli.py` の `_continuations()` / `_continuation_change()` / `recheck_changes()`、`/home/aki/dev/kamo2/scripts/ops/lane_watch/facts.py` の `current_series()` | 受け付ける条件は「今の series が `stopped` で member が `pending`」「`running` の series のどの members にも入っていない」「state を 1 つでも読めなければ全件あきらめる」。「series の state は読むだけで変えない」。execute の再確認で続きの series が draft と違えば止める |
| テストの規約 | `docs/dev/testing-convention.md` | Small / Medium / Large の定義と `large_local`（subprocess、ネットワーク無し） |

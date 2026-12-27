---
description: Polls the reactions, reviews, and review summary comment of the codex auto-review (chatgpt-codex-connector[bot]), decides PASS / RETRY / BACK_FALLBACK, and on PASS saves approval evidence tied to the PR head SHA. GitHub only.
name: kaji-review-poll
exec_script: kaji_harness.scripts.review_poll_entry
---

# Review Poll

A skill that polls the auto-review signals of GitHub `chatgpt-codex-connector[bot]` (id `199175422`) and
outputs a verdict. It avoids running twice alongside the `kaji-review` skill, and falls back to the existing
`kaji-review` skill (codex agent) via `BACK_FALLBACK` only when auto-review credits run out.

This skill is a deterministic skill that does not start an LLM agent; it runs the
`kaji_harness.scripts.review_poll_entry` module directly as a subprocess. The entry module decides the PR with the
same rule as the other steps ([Which PR a workflow uses](../../../docs/cli-guides/github-mode.md#213-which-pr-a-workflow-uses-kaji-issue-resolve-pr)) and delegates to the polling body `kaji_harness.scripts.codex_review_poll`.

There are two start paths, and both join at the same entry module:

- **builtin workflow (`dev` / `docs`)**:
  Each YAML starts it through the installed `kaji` CLI with `exec: [kaji, pr, review-poll]`,
  and the CLI side (`kaji pr review-poll`) delegates to the same entry module (`review_poll_entry.main`).
  The source of truth for dispatch is the `exec` step in the YAML; agent / model / effort cannot be
  specified at the schema level (`kaji validate` rejects them if specified). Because it starts through the
  installed `kaji` CLI rather than the target repo's Python environment, it is highly portable.
- **Standalone start / reuse of the skill**: the frontmatter `exec_script: kaji_harness.scripts.review_poll_entry`
  is the contract, and the harness runs the same entry module as a subprocess with ``python -m``.

On either path, the source of truth for the input (env) / verdict specification is the entry module
(`review_poll_entry`); this file mirrors that contract.

## When to use

| Timing | This skill |
|--------|-----------|
| After PR creation, in a GitHub environment where codex auto-review runs | ✅ Required |
| When `review-poll` returns `BACK_FALLBACK` | Proceed to the existing `kaji-review` skill (codex agent) |

**Position in the workflow**: kaji-i-pr → [PR creation] → **review-poll** (started as an `exec` step in builtin workflows) → (PASS=close / RETRY=pr-fix / BACK_FALLBACK=review fallback)

## Input (injected by the harness as env)

| env variable | Required | Description |
|---------|------|------|
| `KAJI_ISSUE_ID` | ✅ | The Issue whose PR is watched. The NOTE of its body must be readable |
| `KAJI_PROVIDER_TYPE` | ✅ | ABORT if not `github` |
| `KAJI_WORKTREE_DIR` | ✅ | The PR and its reviews are read from the `[provider.github] repo` of the config found from here |
| `KAJI_VERDICT_PATH` | Required for PASS | Absolute path of `verdict.yaml` injected by the runner. Used to derive the approval evidence location `<dirname>/review-poll-evidence.json`. If the PASS conditions are met while it is unset, the result is `ABORT` (`evidence unavailable`) |

The entry module (`review_poll_entry`) interprets these env variables as the source of truth. The `exec` step of
builtin workflows rejects `agent` / `model` / `effort` in the schema, so there is no room to specify them.

## Detection logic (specification)

A `+1` reaction carries no commit SHA, so **a `+1` alone is never approval** (Issue #429).
PASS only when both signals are present: a bot signal that carries a SHA, and the `+1`.

The main bot signal that carries a SHA is the machine-readable state
`<!-- codex-review-state:v1 {JSON} -->` (full `commit_sha`, `status`, and `has_any_findings` for each of
`code_review` / `security_review`) in the trusted bot's review summary comment (body starting with
`<!-- codex-pull-request-review-summary -->`, the single one with the latest `updated_at`) (Issue #473). Review body
headings and the summary table (display markup of a third-party bot) are not used for the decision (Issue #478).

### State path (the summary has `codex-review-state:v1`)

| Observation | verdict |
|------|---------|
| A state marker exists, but the version is not `v1` / there are 2 or more / the JSON is broken / validation fails (`commit_sha` is null although `completed`, `has_any_findings` is null although `code_review` is `completed`, etc.) / the latest summary cannot be chosen because there are several | **Immediate** `BACK_FALLBACK` (does not wait for the timeout) |
| `code_review.commit_sha == head_sha` (full SHA match), `status == "completed"`, `has_any_findings == true` (even if `security_review` is null) | `RETRY` |
| `security_review.commit_sha == head_sha` (full SHA match), `status == "completed"`, `has_any_findings == true` | `RETRY` |
| Neither of the two RETRY rows above applies, and `code_review` or `security_review` has `commit_sha == head_sha` (full SHA match) and `status == "failed"` (the bot could not complete the review; `has_any_findings` is not checked) | **Immediate** `BACK_FALLBACK` (does not wait even if `eyes` remains. Issue #572) |
| `security_review` is `completed` with `has_any_findings == null`, and `commit_sha` is not the head | **Immediate** `BACK_FALLBACK` |
| `security_review` is `completed` on the head with `has_any_findings == null` (null path), and there are 1 or more Issue comments by the trusted bot other than the summary | **Immediate** `BACK_FALLBACK` (does not wait for `+1`) |
| `code_review` is `completed` on the head with no findings; if there is a `security_review` for the head, it is also `completed` with no findings (`has_any_findings == false`, or the null path that does not hit the row above); there is no bot review on the head; and the bot's `+1` has `created_at >= head_committed_at` **and** `created_at >= floor(summary comment updated_at) + 1 second` | `PASS` candidate (`PASS` if it passes the "Final confirmation" below. The null path has additional checks at confirmation) |
| `commit_sha` differs from the head, `status` is not `completed` (including unobserved values; `failed` matching the head's full SHA is immediate `BACK_FALLBACK` in the row above), the `security_review` for the head is not complete (including `failed` with a null `commit_sha`; keep waiting with approval on hold), there is no `+1` / the `+1` is stale, there is a bot review on the head (same for the null path) | Not terminal (`eyes` → in_progress; otherwise keep the previous state) |

- Whether there are findings is decided by `has_any_findings`; `has_unresolved_findings` is not used (because `pr-fix` does not resolve threads)
- If the `status` of `security_review` is null (not run), or `commit_sha` is a commit other than the head, it does not affect the decision
  (however, `completed` with `has_any_findings == null` on a commit other than the head is immediate `BACK_FALLBACK`)
- **Null path of security_review (Issue #557)**: since 2026-11, the bot returns `security_review` as `completed` with `has_any_findings: null`.
  The meaning of null is not officially defined, so following the maintainer decisions (2026-11-09 / 11-12), in addition to the PASS
  conditions above, it is treated as "no security findings" only when all of the following hold:
  (a) there is no unresolved head bot thread, and (b) there is no Issue comment by the trusted bot other than the summary.
  Any other null does not PASS (fail-closed)
  - (b) counts, among the PR's Issue comments (all pages), the trusted bot's comments whose body does not start with the summary marker
    (including bodies that are not strings). Error messages have no machine-readable specification, so the decision is not based on
    their wording. If a normal acknowledgement comment is added in the future, this also falls back (narrow it once the upstream
    specification is known)
  - (a) at confirmation fetches all pages of GraphQL `reviewThreads` and counts threads with `isResolved == false` in which at least one of
    `commit.oid` / `originalCommit.oid` of a comment by the trusted bot (`Bot.databaseId == 199175422`) is the head or null, plus threads
    whose comments cannot all be seen (`comments.pageInfo.hasNextPage`). `isOutdated` alone does not exclude a thread
  - This acceptance depends on undocumented bot behavior (the meaning of 👍; that findings come with `true` and an inline review).
    Revisit it once upstream defines or fixes the meaning of null
- Review bodies and the summary table are not read (the few seconds between a review being posted and the state being updated are
  picked up by the next poll)
- Even if a re-review of the same head has no findings, the bot review remains on the head, so it does not PASS. If `eyes` has been
  observed, it ends with `ABORT` at `IN_PROGRESS_TIMEOUT_SEC`; if not, with `BACK_FALLBACK` at `NO_REACTION_TIMEOUT_SEC`

### Summary without state

If there is no summary comment, the latest summary has no state marker, or there are several latest summaries and none has a state
marker, **PASS / RETRY is not decided** (no terminal signal; review bodies and the summary table are not read).
With `eyes` it is in_progress; otherwise it keeps the previous state and waits, ending with the existing timeouts:

| Situation | verdict |
|------|---------|
| `eyes` is never observed (stays at init) | `BACK_FALLBACK` after `NO_REACTION_TIMEOUT_SEC` (60s) |
| After `eyes` is observed, the summary still has no state | `ABORT` after `IN_PROGRESS_TIMEOUT_SEC` (1800s) |
| State is added to the summary while waiting | From then on, decided by the state path (immediate `BACK_FALLBACK` / `RETRY` / `PASS` / wait) |

### Common

| Observation | verdict |
|------|---------|
| None of the above is observed after `NO_REACTION_TIMEOUT_SEC` (60s) (including only a stale `+1`, only a `+1` without a summary, only a `+1` on a summary without state, or only a `+1` in the same second as completion) | `BACK_FALLBACK` |
| No conclusion after `IN_PROGRESS_TIMEOUT_SEC` (1800s), or 3 consecutive GitHub API failures (a `gh` that does not return within 60 seconds counts as a failure) | `ABORT` |
| During polling or before/after confirmation, the PR head changed from the fixed head / the PR is not open (`head changed`) | `ABORT` |
| `--head-sha` is not 40 lowercase hex characters, evidence validation or write failed, `KAJI_VERDICT_PATH` unset (`evidence unavailable`) | `ABORT` |

- **`+1` in the same second as completion**: reactions have second precision, while completion and update times are finer, so within the
  same second the order cannot be determined. In that case it is not approval; it degrades to `BACK_FALLBACK` (`kaji-review` skill) with the
  existing timeout (the safe side).
- **The summary comment format is a third-party (bot) specification**: if the format changes, PASS stops appearing and it degrades to
  `BACK_FALLBACK`. It does not break in the direction of a wrong PASS (fail-closed).
- **If the head changes, stop without re-evaluating**: do not silently replace what is being evaluated. Rerun with
  `kaji run <workflow> <issue> --from review-poll`.
- The reviews API returns history, so a bot review on the current head posted before the workflow started can also be detected by
  `commit_id == head_sha`, which is a reason to block PASS (PR #176 scenario. The RETRY decision is made by state).
- List APIs fetch all pages (paginate + slurp) and flatten them (signals on page 2 and later are also picked up).

Bot identification uses **id match** (`199175422`) as the main check and login as a secondary check. State in comments not by the trusted bot is not read.

### Final confirmation and approval evidence

Once a `PASS` candidate is obtained, confirm it in the following order. If any step fails, the result is `ABORT`, not `PASS`.

1. Fetch `pulls/{n}` again and confirm the head is still the fixed head (just before the decision)
2. Only on the null path of security_review, fetch the PR's Issue comments (all pages) again. If the `codex-review-state` of the
   re-fetched latest summary does not match the PASS candidate (comment ID, URL, `updated_at`, code / security values), do not confirm
   with the old candidate: re-decide with the re-fetched comment and return `RETRY` (findings) / `BACK_FALLBACK` if that is the result;
   otherwise (updated / missing) re-evaluate at the next poll. If it matches, count (b), and fetch GraphQL `reviewThreads` (all pages)
   to count (a). If either is 1 or more, `BACK_FALLBACK` (no evidence is written). A fetch failure or an unexpected response shape
   (`errors`, `hasNextPage` with a cursor that does not advance, `Bot.databaseId` not an integer, `oid` not 40 hex characters, etc.;
   threads are validated with a strict Pydantic model) counts toward the consecutive failure counter as an API failure
3. Fetch `pulls/{n}` once more and check the head (just after the decision). Approval is based on an exact full SHA match,
   so PR commits are not fetched
4. Validate the evidence and atomically write it to `dirname(KAJI_VERDICT_PATH)/review-poll-evidence.json`
5. Only after that, output the `PASS` verdict to stdout (if `verdict.yaml` is PASS, the same attempt always has evidence)

No evidence is written for anything other than `PASS`. The evidence is JSON validated by the model in `kaji_harness.review_poll_evidence`,
with `schema_version` / `kind` / `result` / `provider` / `repository` / `pull_request` (number, URL) /
`reviewed_head` (40-character SHA, commit time) / `approval` / `checks` / `fetched_at` / `decided_at`.

`schema_version` is `3` (`ReviewPollEvidenceV3`; the producer writes only v3). `approval` holds the bot identity, the ID and time of the
`+1` reaction, and `review_state` (ID / URL / `updated_at` of the summary comment, `state_version: "v1"`, and the observed `commit_sha` /
`status` / `has_any_findings` of `code_review` / `security_review`). `checks` holds the results of the 3 head SHA checks,
the number of bot reviews on the current head, and `security_null_checks`. `security_null_checks` is
`{"unresolved_head_bot_threads": 0, "bot_non_summary_issue_comments": 0}` (the counts of (a)(b) taken at confirmation) only on the null
path, and null otherwise.

The consistency invariants I1 to I9 are a common contract between the producer (Pydantic) and the consumer (the jq in `kaji-issue-close`;
it rejects any `schema_version` other than `2` / `3`. `2` is evidence of an attempt created before the upgrade and does not accept the
null path). The source of truth is the review-poll approval evidence section (`review-poll-evidence.json`) of `docs/ARCHITECTURE.md`.

The gap in which the head moves after PASS is confirmed is closed by `kaji-issue-close`, which checks the evidence against the current PR
and merges with `--match-head-commit`.

## Operating parameters

Constants in `kaji_harness.scripts.codex_review_poll`:

| Name | Value | Purpose |
|------|-----|------|
| `POLL_INTERVAL_SEC` | 10 | Interval between GitHub API calls |
| `NO_REACTION_TIMEOUT_SEC` | 60 | Elapsed with no bot reaction → `BACK_FALLBACK` |
| `IN_PROGRESS_TIMEOUT_SEC` | 1800 | Overall cap after `eyes` is observed → `ABORT` |
| `EYES_GRACE_SEC` | 10 | Wait for propagation after `eyes` disappears |

## Verdict output

The entry module / polling body outputs a `---VERDICT---` block to stdout:

| status | Condition |
|--------|------|
| PASS | Observed a bot `+1` added after the completion (`completed`, no findings) of the current head shown by `codex-review-state:v1` in the summary comment, and completed the final confirmation and evidence save |
| RETRY | `codex-review-state:v1` shows `code_review` / `security_review` of the current head as `completed` with findings |
| BACK_FALLBACK | None observed until the timeout; `codex-review-state` exists but cannot be parsed (immediate); or `codex-review-state:v1` shows `code_review` / `security_review` of the current head (full SHA match) as `failed` (immediate, after the RETRY decision) → fall back to the `review` step |
| ABORT | provider mismatch / PR not resolved (`evidence` shows the candidates and how to name one) / `[provider.github] repo` is not `owner/name` / commit time of the head missing / consecutive GitHub API failures / IN_PROGRESS_TIMEOUT exceeded / `head changed` / `evidence unavailable` |

The `evidence` of PASS includes, as a human-readable aid, `pr=<owner>/<repo>#<n>` / `head_sha=<40 characters>` / `reaction_id=<id>` /
`summary_comment=<url>` / `evidence_path=<absolute path>`. The source of truth for machine matching is the JSON evidence.

Because this is a deterministic script, it **always exits with `return 0`** after outputting the verdict. Catastrophic failures
(`gh` CLI missing / no connectivity, etc.) are raised, and the harness treats them as fail-loud with `ScriptExecutionError`
(Issue #204 design document § priority of exit code and verdict).

> **Rule**: Do not write an auto-close hazard pattern (`Clos(e[sd]?|ing)` /
> `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` / `Implement(s|ing|ed)?` directly followed by `#[0-9]`) in this
> skill's output.

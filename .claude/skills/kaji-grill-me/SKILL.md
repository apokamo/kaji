---
name: kaji-grill-me
description: A requirements interview that a human starts explicitly after an Issue is created and before the workflow starts. Use it only for an important Issue that may contain a one-way door, to confirm the open decision tree one question at a time with a recommended answer and fix the decisions and their provenance in the Issue. Do not start it automatically for minor Issues or while a workflow is running.
---

# Grill Me

Settle key decisions early, in the human-attended part of the workflow. The priority is not to reduce the number of
questions but to leave no open branch until shared understanding is reached. However, do not ask the human about facts
that investigation can reveal or about details that can be fixed cheaply later.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

When you decide or recommend a policy, follow [_shared/principles.md](../_shared/principles.md).

## Position and responsibility boundary

```text
kaji-issue-create → (/kaji-grill-me: optional, started explicitly, human-attended) → kaji-issue-review-ready → kaji-issue-start → …
```

- Do not add it as a step in `.kaji/wf/**/*.yaml`. Do not bring synchronous dialogue into a headless workflow.
- It does not replace `kaji-issue-review-ready`. After the interview, the independent readiness gate still has to pass.
- Explicit start only. If the runtime reads `agents/openai.yaml`, follow
  `policy.allow_implicit_invocation: false`; otherwise also keep to this condition of use.
- The source of truth for decision axes, reversibility, stop conditions, and provenance is
  [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md).

## Input

```text
$ARGUMENTS = <issue_id>
```

Start it explicitly with `/kaji-grill-me <issue_id>` while a human can take part in the dialogue. If there is no Issue ID,
the Issue cannot be fetched, or no one is there to answer, stop without changing the Issue.

## The 5 invariants of the interview

1. Follow the open branches of every aspect until shared understanding is reached.
2. Resolve the branches of the decision tree one at a time, in the dependency order between decisions.
3. Always present exactly one question at a time, and do not present the next until the answer arrives.
4. Investigate first what code, docs, and existing Issues / PRs can answer, and do not ask the human.
5. Give each question a recommended answer and a short reason.

In addition, do not finalize decisions or write them back to the Issue without the human's confirmation.

`relentless` means not skipping questions; it does not mean grilling aggressively.
Keep the preamble short and ask collaborative questions that lower the cost of deciding.

## Steps

### Step 1: Read the Issue and the sources of truth

1. Read the Issue body and all comments.
2. Read [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md).
3. Investigate the code, docs, existing Issues / PRs, and external specifications the Issue refers to.
4. Separate facts, items a human has already decided, AI assumptions, and items that are truly open.

If sources of truth contradict each other, do not pick the convenient one; put it back among the open branches.

### Step 2: Pass the need gate

Continue the interview if the Issue may contain any of the following.

- User value, main use cases, screen or operation structure
- Public CLI / API, persistence format, migration, rollback
- The designation of, or a conflict between, sources of truth
- Impact on existing users, external integrations, operations, permissions, monitoring
- Incompatible changes, skipping a quality gate, an unclear scope boundary

Skip a minor Issue for which investigation confirmed there is no one-way door, such as a typo, a link fix, clarifying
existing wording, or formatting. Do not change the Issue, and return only the following line.

```text
This is a minor change with no one-way door, so kaji-grill-me is not needed. Go on to /kaji-issue-review-ready <issue_id>.
```

If in doubt, continue the interview.

### Step 3: Build the decision tree

Using the decision axes of the checklist, order the items still open after investigation by dependency.

- Resolve one-way doors first.
- Ask about a two-way door only if a human preference is needed. Otherwise make it a candidate to record as an AI
  assumption, with its basis and where it is checked later.
- Do not ask again about items already decided with a source. However, ask about contradictions with new information.
- Do not read out a fixed list of questions mechanically; update the following branches according to the answers.

### Step 4: Interview one question at a time

In each turn, ask about only one decision, in the following form. Showing options for one question is fine, but do not
mix another decision into the same question.

```text
Question: <one decision that only a human can make>
Recommendation: <recommended answer>
Reason: <short basis and the main trade-off>
```

- If an answer is ambiguous, ask one follow-up question that clarifies only that decision.
- After an answer, update the decision tree and ask only the next dependent question.
- If new options or impacts come up, investigate the facts that can be investigated first, then return to the question.
- Shared understanding is the state where every one-way door is settled with a source, and both sides can explain the
  assumptions of the remaining two-way doors and where they are checked.

### Step 5: Ask one confirmation question before writing back

Summarize briefly the settled human decisions, the AI assumptions that remain, the source of truth, and what is out of
scope. As the last question, confirm whether that summary may be fixed in the Issue. If a correction is requested, go
back to the relevant branch, and do not write without confirmation.

### Step 6: Fix them in the Issue body and the provenance

1. Fetch the current Issue body again.
2. Keep the existing body and add `## Decisions`. If the same heading already exists, do not add a duplicate; update it
   with the confirmed content. (Read headings by the reading rules of
   [_shared/output-language.md](../_shared/output-language.md) § 3.)
3. Write human decisions so that `Decision / Policy / Source` can be read, and two-way doors so that
   `Assumption / Basis / Where it is checked later` can be read.
4. Update the body with `kaji issue edit <issue_id> --commit --body-file <file>`.
5. In a separate `## kaji-grill-me provenance` comment, record the primary sources investigated, the reason for each
   decision per question, the options that changed, and the assumptions kept.
6. Fetch the body and the comment again, and confirm that the decisions and the provenance were persisted.

If a temporary file is needed, do not use a tracked path; create it in `$TMPDIR` or `/tmp` with a portable template such
as `mktemp "${TMPDIR:-/tmp}/kaji-grill-me.XXXXXX"`, and delete it after use. Do not use the GNU-specific
`mktemp --tmpdir`, which fails on BSD/macOS. Do not persist secrets or unnecessary verbatim transcripts.

### Step 7: Hand off

Report the key points of the updated decisions and provenance, and point to the following.

```text
/kaji-issue-review-ready <issue_id>
```

## Non-goals

- Forcing it on every Issue
- Presenting several questions at once
- Adding a step to the workflow YAML
- Making human decisions on the human's behalf after the workflow starts
- Starting the workflow automatically after the Issue is created
- Splitting out an interview engine before there is a need to reuse it

## Sources

The 5 invariants of the interview draw on the ideas of `kaji-grill-me` / `grilling` in Matt Pocock's
[skills](https://github.com/mattpocock/skills), and on how they were applied in
[kamo2 Issue 1404](https://github.com/apokamo/kamo2/issues/1404) /
[PR 1408](https://github.com/apokamo/kamo2/pull/1408), reorganized to fit kaji's key-decision source of truth and
its Issue provenance practice.

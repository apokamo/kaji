---
name: kaji-issue-policy-check
description: A final check of an Issue's policy that a human starts explicitly before the workflow starts. The author's session goes back and forth, at most 3 rounds, with a new independent reviewer session in a sibling Herdr pane, writes what was agreed into the Issue, and reports whether the Issue is ready to run. Use it for an Issue whose policy has real alternatives or is hard to change later. Do not start it automatically, for minor fixes, or for an Issue whose work has started.
---

# Issue Policy Check

Have the policy decided in an Issue questioned by a session that does not share the author's assumptions, before a
workflow runs on it.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

When you decide or recommend a policy, follow [_shared/principles.md](../_shared/principles.md).

## Position

```text
kaji-issue-create → (/kaji-grill-me or /show-and-grill) → (/kaji-issue-policy-check) → workflow (from kaji-issue-review-ready)
```

- Explicit start only, by a human who can answer questions. It is not a step of a workflow, and it does not start one.
- The interview skills ask the human in order to decide. `kaji-issue-review-ready` checks that the body is written well
  enough to start. This skill questions whether the decided policy is right. It replaces neither.

## Input

```text
$ARGUMENTS = <issue_id> [reviewer]
```

`reviewer` is free text that names the kind of agent, the model, and the effort, for example `codex` or
`claude opus effort high`. Without a kind, use the same kind as the author. Without a model or an effort, leave it to the
default of that CLI.

## Rules

- **Stop without changing the Issue** when a precondition fails or a complete reply cannot be obtained. Show the reason
  and give no conclusion. Nothing is written to GitHub before Step 5.
- **Only a new session is independent.** Never use an existing pane or agent, even one with a similar name.
- Close only the pane this run created, and only at the end of Step 5. On any earlier stop, leave it open and report its
  pane ID, so that the human can look at it.

## Step 1: Check the preconditions and gather the material

1. Check Herdr. Stop if either command fails:

   ```bash
   test "${HERDR_ENV:-}" = 1 && test -n "${HERDR_PANE_ID:-}"
   herdr pane get "$HERDR_PANE_ID"
   ```

   Then read the output of `herdr --skill`, unless it is already in context. Where it is stricter than this skill,
   follow it.
2. Resolve `[skill_tmp_dir]` with [_shared/skill-tmp-resolve.md](../_shared/skill-tmp-resolve.md) and save the body there:

   ```bash
   kaji issue view <issue_id> --json body --jq .body > "[skill_tmp_dir]/issue-original.md"
   ```

   Then fetch the rest with `kaji issue view <issue_id> --json state,comments`. Stop if a command fails, if the Issue is
   not open, or if `issue-original.md` has the `> **Worktree**:` NOTE (the work has started). Do not overwrite
   `issue-original.md` later: Step 5 finds work that starts after this check by comparing with it.
3. Settle the reviewer. The author's kind is `.result.agent.agent` of `herdr agent get "$HERDR_PANE_ID"`. Settle the
   read-only arguments of Step 2 as well. If they cannot be found for the kind, stop.
4. Investigate what the Issue refers to. With
   [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md), separate the human decisions, the
   AI assumptions, and the open decisions.
5. Copy `issue-original.md` to `issue-draft.md` in `[skill_tmp_dir]`. All edits during the rounds go to `issue-draft.md`.
6. Write `request-1.md` with only the following:
   - **Role**: an independent reviewer who sees this policy for the first time and questions it.
   - **What to check**, against the real code, documents, and records: does the policy achieve the purpose, and is there a
     simpler alternative? How deep to look is up to the reviewer.
   - **Material**: the path of `issue-draft.md`, the facts the author confirmed, the human decisions with their sources,
     where to look, the path of the repository's `AGENTS.md`, and the path of
     [_shared/principles.md](../_shared/principles.md) as the standard for judging the policy. The reviewer cannot reach
     GitHub and may be unable to run commands, so save the needed parts of related Issues and PRs, and of command output
     such as `git log` or a diff, as files in `[skill_tmp_dir]` and give their paths. Ask the reviewer to name any material
     that is missing.
   - **Severity** of each finding: *must* (run as it is, the policy misses its purpose, rests on a wrong fact, or leaves a
     hard-to-reverse decision open), *should*, or *optional*. What the design can settle is not a *must*; it is a
     *note for the design*.
   - **Prohibition**: do not change the repository, the git state, or GitHub.
   - **Reply format**: the first line is `[policy-check <issue_id> round <n>]`, then a proposed conclusion (Step 4) and
     numbered findings with their severity and grounds, and the last line is `[end policy-check <issue_id> round <n>]`.

   Leave out the course of the discussion, the conclusion the author expects, and the comments of past reviews.

## Step 2: Start the reviewer

```bash
herdr pane split "$HERDR_PANE_ID" --direction right --cwd "$PWD" --no-focus
herdr agent start policy-check-<issue_id> --kind <kind> --pane <pane> --timeout 60000 -- <read-only arguments>
```

`<pane>` is `.result.pane.pane_id` of the split response. Use it, not the agent name, as the target of every later command.
If the name is taken (`agent_name_taken`), add a number to it.

The reviewer must have **no tool that can change files, the git state, or GitHub**. Do not rely on a list of allowed
commands: read commands also have arguments that write, such as `git diff --output=<file>`.

| Kind | Read-only arguments |
|------|---------------------|
| `claude` | `--restricted --strict-mcp-config --tools "Read,Grep,Glob" --add-dir "[skill_tmp_dir]" --settings '{"tui":"default"}' --permission-mode dontAsk` |
| `codex` | `--no-daemon --sandbox read-only --ask-for-approval never --disable apps --disable plugins -c 'mcp_servers.codex_tui={command="true",enabled=false}'`, and `-c mcp_servers.<name>.enabled=false` for each enabled server in `codex mcp list` |
| Other | Find arguments with the same effect in the `--help` of that CLI. If there are none, stop |

- Add the model and the effort that the human named with the options of that CLI. The `claude` arguments ignore the user's
  settings files, so the model and effort set there do not apply.
- `"tui":"default"` is needed to read the replies: in the full-screen display, `agent read` can return a cut reply with
  exit 0.
- If the start fails or the agent is `blocked`, stop. Do not answer its dialog on the human's behalf.

## Step 3: Go back and forth (at most 3 rounds)

For round `n` = 1 to 3:

1. Send the request, with a shell timeout longer than the wait:

   ```bash
   herdr agent prompt <pane> 'Read "[skill_tmp_dir]/request-<n>.md" and do what it says.' --wait --timeout 540000
   ```

   On a timeout, do not send it again. Run `herdr agent wait <pane> --timeout 540000` once. If the reviewer still has not
   finished, or is `blocked`, stop.
2. Take the reply out:

   ```bash
   herdr agent read <pane> --source recent-unwrapped --lines 1500
   ```

   Use only the text between the opening and closing markers of this round. In a narrow pane the agent may wrap a marker
   over two lines, so ignore spaces and line breaks when you look for it. If either is missing, read once more; if it is
   still missing, stop. Do not guess a conclusion from a fragment of the screen.
3. Answer every finding: agree and correct `issue-draft.md`, or rebut it with a reason. Check the facts it rests on first.
   - *Should* and *optional*: the author decides whether to adopt them. Do not add a round for them.
   - What the design can settle goes to the notes for the design, not to the Completion criteria. To move a finding that the
     reviewer marked *must*, rebut it and have the next round confirm it.
   - **Ask the human** before a change to a human decision, or a hard-to-reverse decision that is still open, goes into the
     draft, even when the reviewer and the author agree. Write the answer in the draft as a human decision with its source.
     Without an answer, leave that part out of the draft and keep it as a remaining point.
4. A *must* finding is resolved only when the reviewer accepts the answer or withdraws the finding in a later reply, or when
   the human decides it. The author's correction or rebuttal alone does not resolve it.
5. If no *must* finding is unresolved, end the rounds, even at round 1. Otherwise, if `n` < 3, write `request-<n+1>.md`:
   what changed in the draft, the correction or rebuttal for each finding, a request to say for each open *must* finding
   whether it is resolved, and the prohibition and the reply format again with the new round number.

## Step 4: Decide the conclusion

| Conclusion | Condition |
|------------|-----------|
| Ready to run | No *must* finding is unresolved, and no decision waits for the human |
| Fix first | A *must* finding or a decision for the human remains, but the outline of the policy holds |
| Reconsider | An unresolved *must* finding shows that the policy cannot achieve the purpose, or that a simpler alternative should replace it |

## Step 5: Write to the Issue and report

Do this for every conclusion, so that the agreed part and the record remain. If a command fails, stop and report the
failed operation and the paths of the drafts.

1. Fetch the body again with the command of Step 1 into another file and compare it with `issue-original.md`. If it
   differs, someone else changed it or the work has started: write nothing to the Issue, show the difference to the human,
   and stop.
2. If the draft differs from the original, run
   `kaji issue edit <issue_id> --commit --body-file "[skill_tmp_dir]/issue-draft.md"`.
3. Write one comment to `comment.md` and post it with
   `kaji issue comment <issue_id> --commit --body-file "[skill_tmp_dir]/comment.md"`, without a verdict marker. It holds the
   kind and model of the reviewer, the number of rounds, the conclusion, a table of the findings (severity, finding,
   adopted or not and why), the notes for the design, and the remaining points.
4. Close the pane with `herdr pane close <pane>`.
5. Report the conclusion, the remaining points, the number of rounds, and where the result was written. Only for
   "Ready to run", also show the command that starts the workflow (`kaji run <workflow> <issue_id>`). Do not run it.

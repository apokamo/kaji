# Pre-Handoff Review

> When to read: after `/kaji-issue-implement` commits. Do not read it at the start.
> The duties of the Baseline Check / Pre-Handoff Review are not changed or removed; the text was split out only for lazy loading.

Write human-readable output in the output language: follow [_shared/output-language.md](../../_shared/output-language.md).
The heading `## Pre-Handoff Review` and the line prefix `- **Route**:` are machine-matched tokens (§ 4 of that file): write them exactly as shown, whatever the output language is.

This reference checks "design consistency, test evidence, scope mixing, and the auto-close rule" from a third-party viewpoint at `/kaji-issue-implement` Step 8.5 (just before the handoff to `/kaji-issue-review-code`). Because it comes after Step 8 (commit), both inputs it needs, `git diff [git_remote]/[default_branch]...HEAD` and the target commit hash, are available. **Do not create a duplicate checklist**. It refers to the `/kaji-issue-review-code` SKILL.md as the single source of the rubric, and branches to subagent / self-check depending on capability.

#### Step 8.5.1: Capability decision and branching (fixed to one method)

The main session runs the following flow. **Trying whether the Agent tool can be used is the only branching condition** (it does not depend on environment variables or agent context).

1. The main session tries to **launch the `kaji-code-reviewer` subagent with the Agent tool**
   - **Launch succeeds** (the response text from the subagent can be obtained) → route: `subagent`
   - **Agent tool not available** (on Codex / Antigravity etc. the tool is undefined / the launch fails / `.claude/agents/kaji-code-reviewer.md` is not loaded) → route: `self-check (subagent unavailable, fallback)`

#### Step 8.5.2: Execution per route

##### Route A: subagent (Claude Code session)

1. The main session **fetches the following in advance** (the subagent has no Bash, so they are injected into the prompt as text):
   - The full text of `git diff [git_remote]/[default_branch]...HEAD`
   - The latest test output of the resolved `test` / `commit` procedure (if Step 7 ran the full resolved gate, the test part of that output; if it was split into 7a / 7b, the output of the 7b comparison)
   - The latest output of the other resolved `commit` gate commands, such as lint / format / type check (if Step 7 ran the full resolved gate, the relevant part of that output; if it was split into 7a / 7b, the output of 7a). Quote the resolved commands and their sources ([_shared/project-procedures.md](../../_shared/project-procedures.md))

   The output of Step 7 is already kept on either path; do not re-run the same commands to get evidence.
   - The full text of `[worktree_dir]/.kaji-artifacts/baseline/baseline.json`. If it is `status: known_failures`,
     also get the output of the Step 7b comparison procedure. If it is `status: clean` or `status: not_applicable`, take the test output of the full resolved gate
     as the final result, and do not re-run the comparison only to get evidence
   - The target commit hash
   - The output language: resolve it with [_shared/output-language.md](../../_shared/output-language.md) § 1
     (the context variable `output_language`; otherwise `kaji config output-language 2>/dev/null || echo en`)

2. Launch it with the Agent tool, specifying `subagent_type: "kaji-code-reviewer"`. Build the prompt following the template below.

   > **SoT of the input contract**: the meaning of each section (`## Diff` / `## Test Output` / `## Quality Check` / `## Baseline Failures` / target commit / design document path / output language) and the required/optional rules have their single source in `.claude/agents/kaji-code-reviewer.md` § Input (received through the prompt). The template below mirrors it — when changing the contract, update the agent markdown first, then bring this template in line.

   ````markdown
   # Pre-Handoff Code Review (kaji workflow)

   - Target commit: <git-sha>
   - Design document: <worktree_dir>/draft/design/issue-<id>-*.md
   - Issue: [issue_ref]
   - Output language: <output_language>

   ## Diff

   ```
   (full text of git diff [git_remote]/[default_branch]...HEAD)
   ```

   ## Test Output

   ```
   (test output of the resolved `test` / `commit` procedure. On the full-gate path, the test part of that output)
   ```

   ## Quality Check

   ```
   (the resolved `commit` gate commands with their sources, and their output other than the tests. On the full-gate path, the relevant part of that output)
   ```

   ## Baseline Failures

   (baseline.json. With known_failures, also attach the output of the comparison procedure. A missing artifact means the handoff is not possible)
   ````

3. Post the Markdown output returned by the subagent as a dedicated Issue comment in Step 8.5.5 (the main session is responsible for posting).
   Before posting, check that its human-readable text is in the output language. If it is not (for example, the subagent wrote
   English while the output language is `ja`), the main session rewrites the headings, labels, and evidence text into the output
   language without changing their meaning. It keeps `## Pre-Handoff Review`, the `- **Route**:` line, the result marks, and the
   self-assessment value (`Yes` / `No` / `With fixes`) exactly as returned.

##### Route B: self-check (agents without support, such as Codex / Antigravity)

1. The main session itself reads `.claude/agents/kaji-code-reviewer.md` with the `Read` tool and **applies the rubric in that markdown within the main session**.
2. While referring in its own session to the inputs of § Route A above (diff / test output / quality check / baseline / output language), it generates Markdown that follows `kaji-code-reviewer.md` § Output format, in the output language.
3. It states the route as `self-check (subagent unavailable, fallback)` and posts it as a dedicated Issue comment in Step 8.5.5.

> **When it cannot be decided**: if the capability attempt can be told neither as success nor as failure (the response cannot be obtained because of a timeout or similar), fall to the safe side and run Route B (self-check). State the route as `self-check (subagent ambiguous, fallback)`.

#### Step 8.5.3: Verdict loop and layer separation

The verdict returned by the subagent / self-check is a **pre-handoff self-assessment**, not a formal kaji workflow verdict.

| verdict | Handling |
|---------|----------|
| `Yes` | Handoff possible. Go to Step 9 (implementation completion report) (the implementation commit is already fixed in Step 8) |
| `With fixes` | The main session applies the findings → re-run the quality check of Step 7 (the full resolved `commit` gate with a `clean` / `not_applicable` baseline, 7a / 7b with baseline failures) → stage the fixes with `git add` → update the implementation commit with `git commit --amend --no-edit` → re-run this Step 8.5 (loop) |
| `No` | Major fixes needed. The main session fixes → re-run the quality check of Step 7 (same as above) → stage the fixes with `git add` → update the implementation commit with `git commit --amend --no-edit` → re-run this Step 8.5 |
| No verdict line is output / cannot be parsed | When the subagent, cut off by `maxTurns` or similar, returned neither the `Pre-Handoff Review Verdict` section nor any of `Yes` / `No` / `With fixes`. Fall back **only once** to Route B (self-check) and re-run. State the route as `self-check (subagent unparseable, fallback)`. If it still cannot be parsed after the fallback, copy the full main session output into the Issue comment, treat the verdict field as `No` (fixes required), and go to the next loop. **To avoid endless restarts, do not fall back to the subagent route again** |

> **Why `--amend`**: it keeps the implementation as a single implementation commit (with the prefix matching the Issue type), so that at each loop `git diff [git_remote]/[default_branch]...HEAD` and the target commit hash show "the current state after the fixes". The worktree is an unpushed feature branch, so amending is safe. **`git add` before `--amend` is required**: amend uses the index content by default, so if the fixes are not staged with `git add`, they are not reflected in the amended commit, `git diff [git_remote]/[default_branch]...HEAD` and the target commit hash keep pointing to the state before the fixes, and the same findings come back.

**Loop limit**: when `With fixes` / `No` has been returned 3 times in a row, do not abort; the main session summarizes the fix policy in an Issue comment and leaves a BACK-equivalent decision to `/kaji-issue-review-code` (the pre-handoff self-assessment loop does not issue a formal verdict).

**Mechanical count of the loop iterations (required)**: the main session does not self-report with a counter in its own session; it **actually counts the `## Pre-Handoff Review` sections in the Issue comments**. Step 8.5.5 posts a dedicated `## Pre-Handoff Review` comment for each run of this Step 8.5 (= each loop attempt), so the Issue comments become a persistent counter.

```bash
PHR_COUNT=$(kaji issue view [issue_id] --comments 2>/dev/null | grep -c '^## Pre-Handoff Review$')
```

- Re-fetch `PHR_COUNT` **right after** posting the evidence comment in Step 8.5.5. If **the actual posted count `PHR_COUNT` is 3 or more** and this self-assessment verdict is not `Yes` → the loop limit is reached. Do not repeat this Step 8.5 any more; post the following handover comment with `kaji issue comment`, then go to Step 9:

  > **Pre-Handoff Review loop limit reached**: `With fixes` / `No` was returned 3 times in a row (number of `## Pre-Handoff Review` in the Issue comments = N). The self-assessment loop on the main session side does not converge, so a BACK-equivalent decision is requested from `/kaji-issue-review-code`. For the unresolved findings, see the findings section of the latest `## Pre-Handoff Review` comment.

- If `PHR_COUNT` is less than 3 and the verdict is not `Yes` → go back to the quality check of Step 7 as usual and continue the loop

> **Purpose**: if the very session caught in the loop holds the counter, it keeps a weakness of the same shape as "optimism bias" (past Issue: history). Making the Issue comments the authoritative source of the count replaces it with a count that does not go through the main session's self-report.

| Layer | verdict | Issued by |
|-------|---------|-----------|
| Self-assessment (this Step) | `Yes` / `No` / `With fixes` | `kaji-code-reviewer` subagent or main-session self-check |
| Formal verdict | `PASS` / `RETRY` / `BACK` / `ABORT` | `/kaji-issue-review-code` (next session recommended) |

#### Step 8.5.4: Output format (handed over to Step 8.5.5)

The output common to subagent / self-check follows `.claude/agents/kaji-code-reviewer.md` § Output format. Always state the route first.
The heading `## Pre-Handoff Review` and the `- **Route**:` line are written exactly as below in any output language (`/kaji-issue-review-code` Step 1.4 matches them with `grep`). The other headings and labels follow the output language.

```markdown
## Pre-Handoff Review

- **Route**: subagent / self-check (subagent unavailable, fallback)
- **Launched agent**: kaji-code-reviewer / main-session (capability=<agent_name>)
- **Target commit**: <git-sha>

### 1. Design consistency
- Result: ✅ / ⚠️ / ❌
- Basis: ...

### 2. Test evidence
- Result: ✅ / ⚠️ / ❌
- Basis: ...

### 3. Scope mixing
- Result: ✅ / ⚠️ / ❌
- Basis: ...

### 4. Auto-close rule
- Result: ✅ / ⚠️ / ❌
- Basis: ...

### Findings
- Finding 1: ...
- Finding 2: ...

### Pre-Handoff Review Verdict
- **Yes** / **No** / **With fixes**
```

> **Rule compliance**: do not write an auto-close hazard pattern (`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` / `Implement(s|ing|ed)?` directly followed by `#[0-9]`) in this comment body. Refer to findings uniformly in the form `Finding N` / `Must Fix item N` / `point N` (see: [`docs/dev/shared_skill_rules.md` § avoiding auto-close keywords](../../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance)).

#### Step 8.5.5: Posting the Pre-Handoff Review evidence (MANDATORY)

Each time this Step 8.5 is run (= each verdict loop attempt), **immediately post the `## Pre-Handoff Review` block generated in that attempt as a dedicated Issue comment**. This is the primary posting path of the PHR output; Step 9 (implementation completion report) does not post it again.

````bash
kaji issue comment [issue_id] --commit --body "$(cat <<'PHR_EOF'
(paste the full "## Pre-Handoff Review" block generated in the format of Step 8.5.4)
PHR_EOF
)"
````

After posting, re-fetch `PHR_COUNT` and check the loop limit as in Step 8.5.3. Since each attempt is recorded persistently as one comment, `PHR_COUNT` is a correct counter of the within-run loop attempts. The hard gate of `/kaji-issue-review-code` Step 1.4 checks that a `## Pre-Handoff Review` section exists; the dedicated comment this step posts satisfies it.

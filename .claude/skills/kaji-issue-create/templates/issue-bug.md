# Issue body template: bug (bug fix)

The body template `kaji-issue-create` uses when it files an Issue with `type=fix` (label `type:bug`).

Write the body in the output language: follow [_shared/output-language.md](../../_shared/output-language.md). The headings below are the English names from its section 5.

**Template body**

```markdown
## Summary

(In one sentence: in which module / CLI command / feature, and what differs from what is expected)

## Purpose

### Observed Behavior (OB)

(The broken behavior that was observed.
 Evidence: quote logs, the output of the command that reproduced it, etc.)

\`\`\`
(Paste error logs, stack traces, output)
\`\`\`

### Expected Behavior (EB)

(The behavior there should be.
 Evidence: specification path / existing test name / Issue with the user request / document path)

### Steps to Reproduce

1. Preconditions: data / environment (environment variables, input data)
2. Command run / operation steps
3. Observed output

## Completion criteria

(The result expected under the reported reproduction conditions. Replace the examples with the outcomes of this Issue)

- [ ] (e.g. With the preconditions and command in "Steps to Reproduce", the command exits 0 and prints the N records of the input file)
- [ ] (e.g. An input file that is really broken is still rejected with an error that names the file)

### Post-workflow checks

- None

## Impact (initial assessment)

- Affected modules / commands: (e.g. every workflow execution path of kaji run)
- Severity: (e.g. data loss / cannot operate / broken display / minor)
- Workaround: (e.g. none / recovers by re-running the workflow)

## References

- Related Issue/PR: #xxx (similar bugs, past fixes in the same module)
- Related log output
- (Other primary sources)
```

**Checkpoints when writing the body**

To pass review-ready with a bug Issue, the following are required:

1. **Concrete OB**: an error log or command output is pasted
2. **Evidence for EB**: "how it should be" is backed by a primary source (specification / existing test / Issue)
3. **Complete reproduction steps**: preconditions + operation + observed result are written as a numbered list
4. **A bug that cannot be reproduced must not be filed as an Issue**: if it cannot be reproduced, downgrade it to an investigation Issue. However, if the body or a linked page has a real-world failure log that directly shows the OB (failed command, error message, exit code, API response, execution log of a related Issue/PR, etc.), **and a permanent regression test that verifies the EB for that OB can be built**, it is admissible, and the real log can stand in for the pre-implementation Red evidence (the pre-implementation FAIL log of a synthetic reproduction may be skipped; a Green regression test after the fix is required). A genuinely non-reproducible bug whose OB cannot be verified by a regression test even with a real log is downgraded to an investigation Issue (the real-log substitute is an exception only for the pre-implementation Red log; it does not waive reproducibility itself)
5. **Outcomes in the completion criteria** (common aspect 4): write the result expected under the reported reproduction conditions, matching the EB, and any behavior around it that must stay as it is
   - Do not list the steps and checks common to all bug Issues (identifying the root cause in a design document, adding a regression test, looking for other breakage with the same root cause, the existing tests passing, the pre-commit gate). The workflow that runs the Issue requires the ones that apply to it
   - Keep what the requester explicitly asked for in addition, such as a design document, a regression test for a specific case, or a compatibility condition. When a test or a verification tool is itself what is broken, its expected behavior is an outcome, even if the wording has a command name or `PASS`
   - Source of truth: [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
6. **Separating post-workflow checks** (common aspect 14): move to the final subsection only the checks after merge, real-environment rollout, or an external response, which do not give the same result independent of the environment when the workflow is retried (RETRY). If there are such checks, replace `- None` with concrete `- [ ]` items
   - When you write post-workflow checks, add the subheading `#### When it can be checked` after the check items and write when the check can be done in the format of the source of truth [`workflow_completion_criteria.md` § Check timing formats](../../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). If there is nothing to wait for, write `- 即時` (e.g. `- release: v0.25.0 の後`, `- close: #123 の close の後`)

**Hints for filling it in**

- Split vague statements such as "happens sometimes" or "differs by environment" into an investigation Issue
- Do not mix OB and EB. Separate them clearly into their own sections
- Write severity in terms of operational impact (not technical difficulty)

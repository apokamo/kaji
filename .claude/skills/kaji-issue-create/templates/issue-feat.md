# Issue body template: feat (new feature)

The body template `kaji-issue-create` uses when it files an Issue with `type=feat` (label `type:feature`).

Write the body in the output language: follow [_shared/output-language.md](../../_shared/output-language.md). The headings below are the English names from its section 5.

**Template body**

```markdown
## Summary

(What, against what, and what to do. Name the target module / directory / file path.
 Sum up the new feature's name and the value it provides in one sentence)

## Scope boundary (feat only, required)

This Issue is **closed within the scope of feat (new feature)** and does **not include** the following changes:

- Bug fixes (file them as separate Issues)
- Refactoring (internal structure changes without measurable improvement metrics)
- Docs-only updates (document revisions without code changes)

**Do not delete** this section; it is needed to meet aspect 9 (explicit scope boundary) of `kaji-issue-review-ready`.
If mixing cannot be avoided, state the reason in this section.

## Purpose

### Current problem

(What the existing features cannot do. Which use case is not met.
 Primary sources for it: existing Issues, logs of user requests, paths of related documents, etc.)

### Target state

(What becomes possible after this Issue is done.
 Write at least one user story in the form "As a [Role], I want to [Action] so that [Goal]"
 — required to meet aspect 8 of `kaji-issue-review-ready`)

## Completion criteria

(What the user can observe after the change, and what must not happen. Replace the examples with the outcomes of this Issue)

- [ ] (e.g. `<command> --format json` prints the same items as the table output, as a JSON array)
- [ ] (e.g. An unknown `--format` value exits with a non-zero code, names the accepted values, and writes no file)
- [ ] (e.g. Without `--format`, the output is the same as before)

### Post-workflow checks

- None

## References

- Related Issue/PR: #xxx (if any)
- Reference documents: docs/xxx
- (Other primary-source URLs)
```

**Checkpoints when writing the body**

To meet **common aspects 1-7, 14, 15 + feat-specific aspects 8-9** of `kaji-issue-review-ready`, always collect the following in the dialogue:

1. **Target area** (common aspects 2, 7): name the target module / directory / file path
2. **Use case / user story** (feat aspect 8): at least one story in the form "As a [Role], I want to [Action] so that [Goal]", or bullets for "who / in what situation / wants to do what / how it helps". An abstract "add a new feature" is not enough
3. **Scope boundary declaration** (feat aspect 9): a statement that explicitly excludes mixing in bug fixes / refactoring / docs-only changes. Fill in the "Scope boundary" section above
4. **Outcomes in the completion criteria** (common aspect 4): write the behavior the user can observe for a given operation and the side effects that must not occur, in a form that can be judged by CLI or by eye, such as "... is shown" or "... is included in the response"
   - Do not list the steps and checks common to all Issues (writing a design document, tests that follow it, updating the affected documents, the whole existing test suite passing, the pre-commit gate). The workflow that runs the Issue requires the ones that apply to it
   - Keep what the requester explicitly asked for in addition, such as a design document, a specific test, or a compatibility condition. When a test or a verification tool is itself what changes, its expected behavior is an outcome, even if the wording has a command name or `PASS`
   - Source of truth: [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
5. **Explicit primary sources** (common aspect 5): the existing Issues / logs / document paths behind the current problem
6. **Alternatives considered**: the evidence that the existing features cannot serve instead (asked in depth by `kaji-issue-review-design`)
7. **Separating post-workflow checks** (common aspect 14): move to the final subsection only the checks after merge, real-environment rollout, or an external response, which do not give the same result independent of the environment when the workflow is retried (RETRY). If there are such checks, replace `- None` with concrete `- [ ]` items
   - When you write post-workflow checks, add the subheading `#### When it can be checked` after the check items and write when the check can be done in the format of the source of truth [`workflow_completion_criteria.md` § Check timing formats](../../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). If there is nothing to wait for, write `- 即時` (e.g. `- release: v0.25.0 の後`, `- close: #123 の close の後`)

**Hints for filling it in**

- Replace subjective words such as "make it convenient" or "improve" with concrete use cases
- Do not write the technical implementation approach in the Issue body (the design document covers it)
- If there is a reason for the timing ("why now"), add it to "Purpose" (deadline, dependent Issue, etc.)

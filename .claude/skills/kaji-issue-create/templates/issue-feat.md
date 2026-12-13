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

- [ ] (A condition that can be judged objectively. e.g. `kaji run` returns the expected output)
- [ ] (e.g. the target command works correctly)
- [ ] Design document written (`draft/design/issue-<issue_id>-<slug>.md`)
- [ ] Tests written (cover S/M/L following the test strategy in the design document)
- [ ] Affected documents updated (see the "Affected documents" section of the design document)
- [ ] The pre-commit quality gate (the `commit` procedure of the repository's AGENTS.md / CLAUDE.md) passes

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
4. **Judgeable completion criteria** (common aspect 4): a form that can be judged by CLI or by eye, such as "... is shown" or "... is included in the response"
5. **Explicit primary sources** (common aspect 5): the existing Issues / logs / document paths behind the current problem
6. **Alternatives considered**: the evidence that the existing features cannot serve instead (asked in depth by `kaji-issue-review-design`)
7. **Separating post-workflow checks** (common aspect 14): move to the final subsection only the checks after merge, real-environment rollout, or an external response, which do not give the same result independent of the environment when the workflow is retried (RETRY). If there are such checks, replace `- None` with concrete `- [ ]` items
   - When you write post-workflow checks, add the subheading `#### When it can be checked` after the check items and write when the check can be done in the format of the source of truth [`workflow_completion_criteria.md` § Check timing formats](../../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). If there is nothing to wait for, write `- 即時` (e.g. `- release: v0.25.0 の後`, `- close: #123 の close の後`)

**Hints for filling it in**

- Replace subjective words such as "make it convenient" or "improve" with concrete use cases
- Do not write the technical implementation approach in the Issue body (the design document covers it)
- If there is a reason for the timing ("why now"), add it to "Purpose" (deadline, dependent Issue, etc.)

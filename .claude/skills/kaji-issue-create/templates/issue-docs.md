# Issue body template: docs (documentation change)

The body template `kaji-issue-create` uses when it files an Issue with `type=docs` (label `type:docs`).

Write the body in the output language: follow [_shared/output-language.md](../../_shared/output-language.md). The headings below are the English names from its section 5.

**This Issue proceeds through the docs-only workflow** (`/kaji-i-doc-update` → `/kaji-i-doc-review` → `/kaji-i-doc-final-check` → `/kaji-i-pr`).
If code changes come with it, do not handle it here; file it as `feat` / `fix` / `refactor`.

**Template body**

```markdown
## Summary

(Name the path or area of the target documents + one sentence on what changes)

Target documents:
- `docs/xxx/yyy.md`
- (for a whole area) all workflow-related files under `docs/dev/`

## Purpose

### Current problem

(What is missing, wrong, or outdated.
 Evidence: places that diverge from the implementation, cases that caused confusion in operation, review history, etc.)

### Target state

(What becomes clear after the change, and who it helps and how)

## Change approach

- Factual consistency: the implementation, CLI, and configuration files match the documents
- Implementation consistency: sample commands / code actually work
- Operational consistency: operating procedures follow the current skill and script layout

## Completion criteria

(What the reader can decide or do after the change. Replace the examples with the outcomes of this Issue)

- [ ] (e.g. From the procedure, the reader can decide whether to go on to the initial setup or the reconfiguration)
- [ ] (e.g. A reader who hits error X can find its cause and the recovery steps in the troubleshooting page)

### Post-workflow checks

- None

## Out of scope

- Code changes (if code changes are needed, file a separate Issue as feat / fix / refactor)
- Adding tests (docs-only needs no tests)

## References

- Related Issue/PR: #xxx
- Referenced documents: docs/xxx
- Implementation locations (what the docs are checked against)
```

**Checkpoints when writing the body**

What the body must meet is defined in [Readiness criteria](../../kaji-issue-review-ready/SKILL.md#readiness-criteria) of `kaji-issue-review-ready`. Collect the following in the dialogue:

1. **The target document paths are named**: concrete paths, not only an area, keep `kaji-i-doc-update` from getting lost
2. **Declaration that no code changes mix in**: state it in "Out of scope"
3. **Consistency aspects**: in "Change approach", name what this change must be checked against (factual, implementation, operational consistency)
4. **Outcomes in the completion criteria**: write what the reader can decide or do. Do not list the steps and checks common to all docs Issues (review PASS, link check, consistency check); the workflow and skills run them anyway. Keep a check that the requester explicitly asked for in addition. Source of truth: [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
5. **Separating post-workflow checks**: move to the final subsection only the checks after merge, real-environment rollout, or an external response, which do not give the same result independent of the environment when the workflow is retried (RETRY). If there are such checks, replace `- None` with concrete `- [ ]` items
   - When you write post-workflow checks, add the subheading `#### When it can be checked` after the check items and write when the check can be done in the format of the source of truth [`workflow_completion_criteria.md` § Check timing formats](../../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). If there is nothing to wait for, write `- 即時` (e.g. `- release: v0.25.0 の後`, `- close: #123 の close の後`)

**Hints for filling it in**

- For cross-cutting updates over several documents (such as changing skill definitions all at once), consider a parent Issue + child Issues
- A new ADR in docs can use `type=docs` (for how ADR numbers are assigned, see `docs/adr/README.md`)
- If code changes and docs updates cannot be separated, put the work on the `type=feat` / `type=fix` side and include the docs update in the completion criteria

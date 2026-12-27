# Issue body template: refactor (refactoring)

The body template `kaji-issue-create` uses when it files an Issue with `type=refactor` (label `type:refactor`).

Write the body in the output language: follow [_shared/output-language.md](../../_shared/output-language.md). The headings below are the English names from its section 5.

**Template body**

```markdown
## Summary

(In one sentence: the target module / files and the goal of the refactoring.
 e.g. "Reorganize the step execution module from a single class into three classes with separated responsibilities")

## Purpose

### Current problem (measurable)

(Describe the readability / maintainability / testability problem as objective observed values.
 Subjective words such as "the code is messy" or "I want to improve it" are not allowed)

Examples of observed values:
- Circular dependencies: N detected by `import-linter` (quote the output)
- Duplicate code: grep `<pattern>` finds the same logic in N places
- Untestability: a concrete example where no mock injection point can be found and no unit test can be written
- Execution time: benchmark results (`pytest --benchmark`, etc.)
- Coverage of the target module: X%

### Improvement metrics (measurable targets)

Set quantitative or qualitative targets that map one to one to the current problem:
- (e.g.) 0 circular dependencies
- (e.g.) merge the duplicates into one place, N lines fewer
- (e.g.) Small tests can be written for the target function (not possible now)
- (e.g.) X% less execution time

## Completion criteria

(The measurable target, and the public interface and behavior to keep. Replace the examples with the outcomes of this Issue)

- [ ] (e.g. `import-linter` reports 0 circular dependencies in `src/<package>/<module>`; 3 when the Issue was filed)
- [ ] (e.g. The names, arguments, and return values of the functions exported by `<module>` do not change)
- [ ] (e.g. The output and exit codes of `<command>` do not change)

### Post-workflow checks

- None

## Explicit target scope

- Target files / directories: (e.g. `src/<package>/<module>` and related modules)
- Public interface: unchanged / changed (if changed, the impact)
- No mixing: do not mix in features / bug fixes (if they mix, use a separate Issue)
- No mixing with docs-only updates: state it also when docs changes come with it

## References

- Related Issue/PR: #xxx
- Reference refactoring techniques / design patterns
- The relevant places in the target code (file path:line)
```

**Checkpoints when writing the body**

What the body must meet is defined in [Readiness criteria](../../kaji-issue-review-ready/SKILL.md#readiness-criteria) of `kaji-issue-review-ready`. Collect the following in the dialogue:

1. **The current problem is observable**: it is reduced to tool output / measured values, not subjective words such as "messy" or "hard to understand"
2. **Improvement metrics are fixed, quantitatively or qualitatively**: in a form usable to judge completion
3. **Explicit target scope**: the target module / directory / file path and a "no mixing" declaration
4. **Behavior absolutely does not change**: not even a word of "while we're at it" is allowed
5. **Outcomes in the completion criteria**: write the improvement metrics with how to measure them, and name the public interface and behavior to keep. If a public interface changes, write which one and how
   - Do not list the steps and checks common to all refactor Issues (recording the baseline in a design document, adding safety-net tests, all existing tests passing, the pre-commit gate). The workflow that runs the Issue requires the ones that apply to it
   - Keep what the requester explicitly asked for in addition, such as a design document, a specific test, or a compatibility condition. When a test or a verification tool is itself what is refactored, the behavior it must keep is an outcome, even if the wording has a command name or `PASS`
   - Source of truth: [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
6. **Separating post-workflow checks**: move to the final subsection only the checks after merge, real-environment rollout, or an external response, which do not give the same result independent of the environment when the workflow is retried (RETRY). If there are such checks, replace `- None` with concrete `- [ ]` items
   - When you write post-workflow checks, add the subheading `#### When it can be checked` after the check items and write when the check can be done in the format of the source of truth [`workflow_completion_criteria.md` § Check timing formats](../../../../docs/dev/workflow_completion_criteria.md#check-timing-formats). If there is nothing to wait for, write `- 即時` (e.g. `- release: v0.25.0 の後`, `- close: #123 の close の後`)

**Hints for filling it in**

- For a performance refactoring, if benchmark results (before values) can be taken when the Issue is created, paste them into the body
- If a public interface change is unavoidable, reconsider whether classifying it as feat / fix fits better
- Split a large refactoring into staged Issues (e.g. extract → replace → delete as separate PRs)

# Implementation Report Template

Read this template only just before `/kaji-issue-implement` Step 9.

Write the comment in the output language: follow [_shared/output-language.md](../../_shared/output-language.md)
(headings, labels, and prose below follow the output language; markers, commands, and verdict status values do not).

## Issue comment

Make `<STATUS>` match the formal status this skill returns. Always add the verdict marker.

````bash
kaji issue comment [issue_id] --commit \
  --verdict-step implement --verdict-status <STATUS> \
  --body "$(cat <<'COMMENT_EOF'
## Implementation completion report (TDD)

Implemented with TDD based on the design.

### What was done

- **Tests / verification**: (tests added or updated, or change-specific verification)
- **Implementation**: (what was implemented)

### Test results

```
(paste the test output of the resolved `test` / `commit` procedure kept in the last Step 7 run as is. On the full-gate path, the test part of that output)
```

| Item | Result |
|------|--------|
| Total tests | XX |
| passed | XX |
| failed | XX (baseline: YY, regression: 0) |
| errors | XX (baseline: YY, regression: 0) |
| skipped | XX |
| Small tests | XX passed |
| Medium tests | XX passed |
| Large tests | XX passed |

### Quality check results

```
(paste the resolved `commit` gate commands with their sources, and their output kept in the last Step 7 run as is. On the full-gate path, the part other than the tests)
```

### Changed files

- `path/to/file`: (what changed)

### Pre-Handoff Review result

- Target commit: <git-sha>
- Gaps corrected: XX
- Gaps left: XX
- Comment: (link)

### Staged check of the Completion criteria

- [ ] (condition 1): ✅ handled by the implementation / ❌ not met
- [ ] (condition 2): ✅ confirmed by tests / ❌ not met
- (unconfirmed condition): (why it is not confirmed here; `/kaji-issue-review-code` checks every condition)

### Next step

Run the code review with `/kaji-issue-review-code [issue_id]`.

---VERDICT---
status: <STATUS>
reason: |
  (reason for the decision)
evidence: |
  (concrete evidence: resolved `test` / `commit` gate output, Pre-Handoff Review)
suggestion: |
  (next action on BACK/ABORT. If not needed, leave the part after `suggestion: |` empty)
---END_VERDICT---
COMMENT_EOF
)"
````

Do not add the verdict marker to the dedicated Baseline Check and Pre-Handoff Review comments. Do not re-post the Pre-Handoff Review body; refer to and summarize the latest comment.

## Session completion report

```markdown
## Implementation complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Tests | XX added / updated |
| Quality check | All pass |

### Next step

Run the code review with `/kaji-issue-review-code [issue_id]`.
```

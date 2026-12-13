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
(paste the test output of the resolved `test` / `commit` procedure kept in Step 7 as is. On the full-gate path, the test part of that output)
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
(paste the resolved `commit` gate commands with their sources, and their output kept in Step 7 as is. On the full-gate path, the part other than the tests)
```

### Changed files

- `path/to/file`: (what changed)

### Pre-Handoff Review result

- Number of Pre-Handoff Review comments (`PHR_COUNT`): XX
- Final verdict: Yes / With fixes / No
- Latest comment: (link or posting time)

### Disposition table (only when re-entering from a final-check send-back)

(When SKILL.md Step 2.8 is `open`. Format: `_shared/rebuttal.md` § 1.1. If it does not apply, delete this section)

- Input: <URL of the final-check BACK_IMPLEMENT comment>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree / Rebuttal | (reason) | (where it changed and the version / evidence, alternative, remaining risk) |

### Staged check of the Completion criteria

- [ ] (condition 1): ✅ handled by the implementation / ❌ not met
- [ ] (condition 2): ✅ confirmed by tests / ❌ not met
- (unconfirmed condition): to be checked in final-check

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

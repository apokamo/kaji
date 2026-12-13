---
description: Measures and structures the pytest baseline before implementation deterministically, and returns the workflow verdict.
name: kaji-baseline-precheck
exec_script: kaji_harness.scripts.baseline_precheck
---

# Baseline Precheck

After the design review PASS and before the implementation starts, measures the pytest baseline once without starting an agent.

## Input

- `KAJI_WORKTREE_DIR`: the worktree to measure
- `KAJI_ISSUE_ID`: where the evidence comment is posted
- `KAJI_BRANCH_NAME`: the branch recorded in the artifact
- `KAJI_GIT_REMOTE` / `KAJI_DEFAULT_BRANCH`: the base for detecting implementation commits, `<KAJI_GIT_REMOTE>/<KAJI_DEFAULT_BRANCH>`
  (the default branch on the remote; the local default branch is not used)
- `KAJI_VERDICT_PATH`: where the pure YAML verdict is saved

## Output

The source of truth for the structured artifact is
`[worktree]/.kaji-artifacts/baseline/baseline.json`. `clean` / `known_failures` return
PASS, and `blocked` / `invalid` return ABORT. When the base ref cannot be resolved, no artifact is created and it
returns ABORT with `baseline_base_ref_unresolvable`. For the detailed policy, see
[`docs/dev/baseline-check.md`](../../../docs/dev/baseline-check.md).

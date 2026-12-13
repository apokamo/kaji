---
description: Runs the repository's worktree preparation (the `worktree` procedure) in a new worktree before an agentless step that needs dependencies, such as the baseline of dev-small, and returns the workflow verdict.
name: kaji-worktree-prepare
---

# Worktree Prepare

The `prepare` step of dev-small (`.kaji/wf/custom/dev/dev-small.yaml`):
`start` → **`prepare`** → `baseline` → `change`.

`start` and `baseline` run no agent, and the baseline runs the tests with whatever the worktree has.
Without this step, nothing would run the repository's preparation (installing dependencies, generating
ignored files, ...) before the baseline, and the baseline would measure an unprepared worktree.
This step runs only the `worktree` procedure, so that the next agentless step measures a prepared worktree.
The rule it follows is [_shared/project-procedures.md § Worktree preparation](../_shared/project-procedures.md#worktree-preparation).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

| Variable | Description |
|----------|-------------|
| `issue_id` / `issue_ref` | Where the report comment is posted |
| `step_id` | This step (`prepare`) |
| `worktree_dir` | The worktree that `start` created |

Only when `worktree_dir` is absent, get the absolute path with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
Run Bash as `cd [worktree_dir] && ...` every time.

## Procedure

### Step 1: Resolve the `worktree` procedure

Resolve only the `worktree` category with [_shared/project-procedures.md](../_shared/project-procedures.md)
(§ Where to look) from `[worktree_dir]`. Keep the sources (`file#section`) and every searched document.

### Step 2: Run the preparation

- **Defined**: run every command the procedure describes in `[worktree_dir]`, in the order it gives.
  Every command must exit 0.
  - A command fails (non-zero exit, or it cannot be started): stop at once. Do not run the remaining
    commands and do not try other commands of your own choice. Return `ABORT` with the failing command,
    its exit code, and the end of its output. The baseline must not run on an unprepared worktree.
- **Missing** (`no_entry` / `empty_section` / `broken_link`): `worktree` is optional. Write
  `worktree: not defined` and the documents searched in the report, and continue to Step 3 (no extra
  preparation is needed).

Do not run the `test` or `commit` procedures here, and do not edit or commit tracked files.

### Step 3: Check that the worktree is still clean

```bash
cd [worktree_dir] && git status --porcelain
```

The baseline stops with `dirty_worktree` on any change to a tracked file or any untracked file.
If the output is not empty, return `ABORT` listing the paths, with the suggestion to ignore the files the
preparation generates (for example in `.gitignore`) or to change the procedure.

### Step 4: Report

Post the report comment with the verdict marker (always, for `PASS` and `ABORT`):

```bash
kaji issue comment [issue_id] \
  --verdict-step [step_id] --verdict-status <STATUS> --body-file - <<'EOF'
# Worktree preparation

- Worktree: `[worktree_dir]`
- `worktree` procedure: <sources, or `worktree: not defined` and the documents searched>
- Commands run: <each command and its exit code, or "none">
- `git status --porcelain`: <empty, or the paths>

<On ABORT: the failing command, its exit code, and the end of its output>

---VERDICT---
...
---END_VERDICT---
EOF
```

## Verdict output

| status | Condition |
|--------|-----------|
| PASS | The procedure is defined and every command exited 0, or it is not defined (`worktree: not defined`); and `git status --porcelain` is empty |
| ABORT | A preparation command failed, or the worktree is dirty after the preparation |

```text
---VERDICT---
status: PASS
reason: |
  Worktree prepared (or: worktree: not defined)
evidence: |
  The resolved sources, each command and its exit code, and the empty git status
suggestion: |
---END_VERDICT---
```

For `ABORT`, `suggestion` names the failing command or the dirty paths and the fix in the repository's
documents. Print the same block on stdout.

## Scope

Only runs the repository's preparation inside the target worktree and posts the Issue comment.
Do not edit or commit tracked files, push, create PRs, change labels, create or remove worktrees,
or start other workflows. Do not delete what the preparation created; on `ABORT`, keep the worktree as it is.

---
description: Runs a workflow by hand to verify it. On failure, does not continue; investigates the cause and records it on the Issue. On success, also records observations and sticking points on the Issue.
name: kaji-run-verify
---

# Kaji Run Verify

Standardizes manual verification of a workflow with `kaji run`.
The run is for verification: when an error occurs, stop at that point and give priority to investigating the cause
and commenting on the Issue.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| Real-run verification after changing a workflow | ✅ Required |
| When asked "run `kaji run .kaji/wf/... <issue>` and leave the result on the Issue" | ✅ Recommended |
| You just want to carry on with normal feature development | ⚠️ Optional |
| You only want static validation of the YAML | ❌ `kaji validate` alone is enough |

## Input

### Manual run (slash command)

```
$ARGUMENTS = <workflow-path> <issue_id> [kaji run options...]
```

- `workflow-path` (required): e.g. `.kaji/wf/official/dev.yaml`
- `issue_id` (required): GitHub Issue number
- `kaji run options...` (optional): pass `--from` / `--step` / `--workdir` / `--quiet` etc. through as is

### Examples

```bash
/kaji-run-verify .kaji/wf/official/dev.yaml 73
/kaji-run-verify .kaji/wf/official/dev.yaml 73 --from fix-code
/kaji-run-verify .kaji/wf/official/dev.yaml 73 --workdir ../kaji-feat-73
```

## Background reading

Refer to the following as needed.

1. **Workflow definition**: `docs/dev/workflow-authoring.md`
2. **Skill authoring rules**: `docs/dev/skill-authoring.md`
3. **Shared worktree resolution**: `../_shared/worktree-resolve.md`

## Common rules

- When an error occurs, do not move on by re-running `kaji run`. First finish the cause investigation and the Issue
  comment.
- While a long run is in progress, you need not poll for status in small steps; an interval of **about 2 minutes** is a
  reasonable guide. Even with no new output, do not treat it as stopped right away as long as the `kaji run` process is
  still running.
- Do not over-react by stopping on send-backs within a review / fix / verify cycle or on transient failures the agent can
  fix by itself, treating them as a failure of the whole workflow. Decide to stop when `kaji run` itself exits, when
  there is a clear hang, or when there is an anomaly that needs human intervention.
- Record `Observations` and `Sticking points` even on success. If there are none, write `None`.
- Do not paste the whole raw log into the Issue comment; include only the key points and the excerpts needed.
- When the cause cannot be asserted, write the **Confirmed facts** and the **Hypotheses** separately.

## Steps

### Step 1: Parse the arguments

Get the following from `$ARGUMENTS`.

1. `workflow_path`
2. `issue_id`
3. `extra_args` (the remaining arguments, passed through to `kaji run` as is)

Resolve `workflow_path` as a path relative to the main repository, and check that the file exists.

### Step 2: Resolve the worktree (only when `--workdir` is not given)

Only when `extra_args` does not contain `--workdir`, resolve the worktree from the Issue body with the procedure in
[_shared/worktree-resolve.md](../_shared/worktree-resolve.md).

- If it is resolved: add `--workdir [resolved-path]` to `kaji run`
- If it cannot be resolved: you may continue without `--workdir`, but state so in the Issue comment

### Step 3: Pre-validation

First run `kaji validate`. Run `kaji` from the environment it is installed in: if the `develop` procedure resolved
with [_shared/project-procedures.md](../_shared/project-procedures.md) describes how to activate the development
environment, do that first (also for Step 4).

```bash
cd [main-repo-absolute-path] && kaji validate [workflow-path]
```

- exit 0: go on
- exit 1 or higher: **stop here**
  - Treat it as a YAML definition error or an argument error
  - Do not run `kaji run`
  - Note the key points of stdout / stderr

### Step 4: Run the workflow

Run `kaji run` while saving the log.

```bash
LOG_FILE=$(mktemp)
cd [main-repo-absolute-path] && \
  kaji run [workflow-path] [issue_id] [extra_args...] 2>&1 | tee "$LOG_FILE"
RUN_EXIT=${PIPESTATUS[0]}
```

### Step 5: Judge and investigate

#### 5.1 On success (exit 0)

Organize the following and comment on the Issue:

- The command run
- The `workdir` used
- The options used
- Key points of the log
- Observations / sticking points
- Tips for next time

#### 5.2 On failure (non-zero exit)

**Stop right there; do not continue running.**

Investigate at least the following.

1. **Where it stopped**
   - The last step started / the steps that succeeded / the step that failed
2. **Kind of exit code**
   - `1`: workflow ABORT or an unexpected error
   - `2`: definition error (invalid YAML, skill not found, argument error, etc.)
   - `3`: runtime error (CLI run failure, timeout, verdict parse failure, etc.)
3. **Related files**
   - The workflow YAML
   - The SKILL.md the failed step points to
   - If needed, the Issue body, the worktree state, and the relevant logs
4. **Organize the cause**
   - Confirmed facts
   - Likely cause hypotheses
   - Additional actions needed

Investigate as follows when needed.

```bash
sed -n '1,220p' [workflow-path]
kaji issue view [issue_id] --comments
git worktree list
```

### Step 6: Issue comment

Always comment on the Issue, whether it succeeded or failed.
Use `kaji issue comment --body-file - <<'EOF'` and record it based on the templates below.

#### Success template

````bash
kaji issue comment [issue_id] --commit --body-file - <<'EOF'
# Workflow run verification result

## Commands run

```bash
kaji validate [workflow-path]
kaji run [workflow-path] [issue_id] [extra_args...]
```

## Result

| Item | Value |
|------|-------|
| Workflow | `[workflow-path]` |
| Issue | [issue_ref] |
| Exit Code | 0 |
| Workdir | `[resolved-or-explicit-workdir]` |
| Validation | PASS |

## Log key points

```text
(an excerpt of the main output, about 10-30 lines)
```

## Observations / sticking points

- (if none, `None`)

## Tips for next time

- (if none, `None`)
EOF
````

#### Failure template

````bash
kaji issue comment [issue_id] --commit --body-file - <<'EOF'
# Workflow run verification result

## Commands run

```bash
kaji validate [workflow-path]
kaji run [workflow-path] [issue_id] [extra_args...]
```

## Failure summary

| Item | Value |
|------|-------|
| Workflow | `[workflow-path]` |
| Issue | [issue_ref] |
| Exit Code | `[exit-code]` |
| Stopped at | `[step-or-phase]` |
| Workdir | `[resolved-or-explicit-workdir]` |
| Validation | PASS / FAIL |

## Cause investigation

### Confirmed facts

- ...

### Cause hypotheses

- ...

### Additional commands checked

- `...`

## Log excerpt

```text
(an excerpt that is enough to see the cause of the failure)
```

## Observations / sticking points

- ...

## Tips for next time

- ...

## Proposed actions

- ...
EOF
````

## Completion report

On success:

```
## Workflow run verification complete

| Item | Value |
|------|-------|
| Workflow | [workflow-path] |
| Issue | [issue_ref] |
| Verdict | PASS |

Commented the verification result and tips on the Issue.
```

On failure:

```
## Workflow run verification stopped

| Item | Value |
|------|-------|
| Workflow | [workflow-path] |
| Issue | [issue_ref] |
| Verdict | ABORT |

Commented the investigation of the failure cause on the Issue.
```

## Verdict output

After the run finishes, output the verdict in the following format:

---VERDICT---
status: PASS
reason: |
  Manual verification of the workflow finished and the result was recorded on the Issue
evidence: |
  kaji validate and kaji run finished; commented the log key points, observations, and tips on the Issue
suggestion: |
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | `kaji validate` and `kaji run` succeeded, and the Issue comment is done |
| ABORT | Validation failure, run failure, missing prerequisites, or a cause investigation is needed |

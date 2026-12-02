---
description: Slash command wrapper that starts dev.yaml with --from review-poll --before close and, when it ends, prints a verdict that includes guidance to run /issue-close.
name: review-cycle
---

# Review Cycle

A slash command wrapper skill that starts `kaji run .kaji/wf/official/dev.yaml <issue_id> --from review-poll --before close`
through Bash and, when it ends, prints a verdict that includes guidance to run `/issue-close`.

`--before close` stops just before the close step, so after running the workflow through this skill,
on PASS you run `/issue-close <issue_id>` **by hand** (to run everything through close automatically,
drop `--before close` and start with `--from review-poll` only).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).
The messages and verdict text in the script below are fixed strings written by the script.

## When to use

| Timing | This skill |
|--------|-----------|
| You want to automate the PR review loop with one command (close is checked by hand) | ✅ Required |
| You want to run everything through close automatically | ❌ Use `kaji run .kaji/wf/official/dev.yaml <id> --from review-poll` instead (without `--before close`) |
| An environment with `provider.type='github'` where codex auto-review runs | ✅ Prerequisite (the `review-poll` step watches the auto-review signals) |

**Position in the workflow**: i-pr → [PR created] → **/review-cycle** → (on PASS, /issue-close by hand)

## Input

```
/review-cycle <issue_id>
```

- `$ARGUMENTS = <issue_id>` (the Issue number only. The `review` skill inside the workflow looks up the PR ID from it)
- Following the rules in [skill-authoring.md § Manual execution](../../../docs/dev/skill-authoring.md#手動実行スラッシュコマンド),
  take the slash command arguments from `$ARGUMENTS` (do not use shell positional parameters)
- If it is not given (`$ARGUMENTS` is empty), the skill prints `usage: /review-cycle <issue_id>` to
  stderr and prints an ABORT verdict to stdout without running `kaji run`

## Procedure

### Step 1: Parse the arguments

Take the first token of `$ARGUMENTS` as `issue_id`. If `$ARGUMENTS` is empty, or the
first token is an empty string, **do not run `kaji run`**; print the usage to stderr and
return an ABORT verdict (see the "ABORT path when the argument is missing" below).

The pseudocode below is meant to be run by Claude (the agent) through Bash. The agent expands `$ARGUMENTS`,
the slash command argument string (for example `23`), directly.

```bash
set -u  # no set -e (pick up the exit code explicitly)

# Step 1: check the argument
#   $ARGUMENTS is the slash command argument string. Take its first token as issue_id.
#   Reading the first whitespace-separated field with `read -r` avoids including later arguments by mistake.
read -r ISSUE_ID _REST <<<"${ARGUMENTS:-}"
if [ -z "${ISSUE_ID:-}" ]; then
    echo "usage: /review-cycle <issue_id>" >&2
    cat <<'VERDICT_EOF'
---VERDICT---
status: ABORT
reason: |
  Missing required argument: <issue_id>.
evidence: |
  $ARGUMENTS was empty or did not contain an issue_id token.
suggestion: |
  Re-invoke as /review-cycle <issue_id> (e.g. /review-cycle 23).
---END_VERDICT---
VERDICT_EOF
    exit 2
fi

# Step 2: start kaji run
#   Let stdout pass through as is, and capture only stderr with tee so that
#   the ^Workflow aborted: signal (kaji_harness/cli_main.py:395-401) can be grepped later.
STDERR_LOG=$(mktemp)
trap 'rm -f "$STDERR_LOG"' EXIT

kaji run .kaji/wf/official/dev.yaml "$ISSUE_ID" --from review-poll --before close \
    2> >(tee "$STDERR_LOG" >&2)
EXIT=$?

HAS_ABORT_MARKER=0
if grep -q '^Workflow aborted:' "$STDERR_LOG"; then
    HAS_ABORT_MARKER=1
fi

# Step 3: message for people, printed before the verdict block
case "$EXIT" in
    0)
        echo
        echo "review-cycle finished (workflow PASS). Next, run /issue-close $ISSUE_ID."
        ;;
    1)
        if [ "$HAS_ABORT_MARKER" -eq 1 ]; then
            echo "review-cycle ended with an ABORT verdict. Check the Issue." >&2
        else
            echo "review-cycle ended with exit 1, but the 'Workflow aborted:' marker was not found. This may be an unexpected error. Check stderr." >&2
        fi
        ;;
    2)
        echo "review-cycle ended with a definition error / configuration error (exit 2). Check kaji validate and .kaji/config.toml." >&2
        ;;
    3)
        echo "review-cycle ended with a runtime error (exit 3). Check the traceback in stderr." >&2
        ;;
    *)
        echo "review-cycle ended with an unknown exit code $EXIT." >&2
        ;;
esac

# Step 4: print the verdict block (required / docs/dev/skill-authoring.md, verdict output rules)
if [ "$EXIT" -eq 0 ]; then
    cat <<VERDICT_EOF
---VERDICT---
status: PASS
reason: |
  review-cycle workflow completed successfully (exit 0).
evidence: |
  kaji run .kaji/wf/official/dev.yaml $ISSUE_ID --from review-poll --before close exited with code 0.
suggestion: |
  Run /issue-close $ISSUE_ID to merge the PR and clean up.
---END_VERDICT---
VERDICT_EOF
else
    # Every exit != 0 becomes ABORT. reason / suggestion tell the cause and the next action apart.
    case "$EXIT" in
        1)
            if [ "$HAS_ABORT_MARKER" -eq 1 ]; then
                REASON="workflow ABORT verdict (exit 1, 'Workflow aborted:' marker present in stderr)"
                SUGG="Inspect the Issue and Issue comments for the failing step's verdict, then decide whether to /pr-fix manually or close the workflow."
            else
                REASON="exit 1 without 'Workflow aborted:' marker — possibly an unexpected exception in cli_main.py"
                SUGG="Check stderr / traceback. Re-execute the failing step manually for diagnosis."
            fi
            ;;
        2)
            REASON="definition error / config error (exit 2)"
            SUGG="Run 'kaji validate .kaji/wf/official/dev.yaml' to surface the YAML or skill error; verify .kaji/config.toml has [provider]."
            ;;
        3)
            REASON="runtime error in kaji run (exit 3)"
            SUGG="Inspect stderr traceback. The failing CLI dispatch or verdict parse is logged there."
            ;;
        *)
            REASON="unknown exit code $EXIT"
            SUGG="Inspect kaji run stdout/stderr. This exit code is not defined in the exit code section of docs/dev/workflow-authoring.md."
            ;;
    esac
    cat <<VERDICT_EOF
---VERDICT---
status: ABORT
reason: |
  $REASON
evidence: |
  kaji run .kaji/wf/official/dev.yaml $ISSUE_ID --from review-poll --before close exited with code $EXIT.
  Workflow aborted marker in stderr: $HAS_ABORT_MARKER (1 = present, 0 = absent).
suggestion: |
  $SUGG
---END_VERDICT---
VERDICT_EOF
fi
```

### What the exit codes mean (primary sources)

Follow [workflow-authoring.md § Exit codes](../../../docs/dev/workflow-authoring.md#終了コード) and the constant
definitions in `kaji_harness/cli_main.py:50-56`:

| exit code | Meaning | This skill's verdict |
|-----------|---------|----------------------|
| 0 (`EXIT_OK`) | workflow PASS | `PASS` |
| 1 (`EXIT_ABORT`) + `^Workflow aborted:` in stderr | A regular ABORT verdict | `ABORT` (reason says "workflow ABORT verdict") |
| 1 (`EXIT_ABORT`) + no marker | The `except Exception` path in `cli_main.py` (an unexpected exception) | `ABORT` (reason says "unexpected error"; suggestion: check stderr) |
| 2 (`EXIT_DEFINITION_ERROR` / `EXIT_CONFIG_NOT_FOUND` / `EXIT_INVALID_INPUT`) | Definition / configuration error | `ABORT` (suggestion: check `kaji validate` / `.kaji/config.toml`) |
| 3 (`EXIT_RUNTIME_ERROR`) | runtime error | `ABORT` (suggestion: check the traceback) |
| Other | Unknown exit code | `ABORT` (reason: unknown) |

> **Ambiguity of exit 1**: in the `cli_main.py` implementation, both a "regular ABORT" and an "unexpected exception"
> end up as `EXIT_ABORT (=1)`. On a regular ABORT, however,
> `print(f"Workflow aborted: ...", file=sys.stderr)` (`cli_main.py:398`) always runs,
> so grep stderr for `^Workflow aborted:` to tell them apart.

### Why the result is reduced to PASS / ABORT

This skill runs as a top-level slash command that is not part of a workflow runner cycle.
`RETRY` / `BACK` in [skill-authoring.md § Choosing a verdict](../../../docs/dev/skill-authoring.md#verdict-の選択基準)
have no meaning for this skill, so the result is reduced to the two values `PASS` / `ABORT`.

## Verdict output

Print the verdict block produced in Step 4 of the pseudocode above **to stdout as is**.
Put the `/issue-close` guidance for people both in the normal output before the verdict block (Step 3) and in
the verdict's `reason` / `suggestion`.

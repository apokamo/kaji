---
description: Slash command wrapper that starts dev.yaml with --from review-poll --before close and, when it ends, prints a verdict that includes guidance to run /kaji-issue-close.
name: kaji-review-cycle
---

# Review Cycle

A slash command wrapper skill that starts `kaji run .kaji/wf/official/dev.yaml <issue_id> --from review-poll --before close`
through Bash and, when it ends, prints a verdict that includes guidance to run `/kaji-issue-close`.

`--before close` stops just before the close step, so after running the workflow through this skill,
on PASS you run `/kaji-issue-close <issue_id>` **by hand** (to run everything through close automatically,
drop `--before close` and start with `--from review-poll` only).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).
The script resolves the output language itself (§ 1 of that file: `kaji config output-language`, `en` on failure).
With `en` it prints the final verdict block. With any other language it prints a `---VERDICT_DRAFT---` block in English,
and you write the final verdict block from it in the output language (see "Verdict output").

## When to use

| Timing | This skill |
|--------|-----------|
| You want to automate the PR review loop with one command (close is checked by hand) | ✅ Required |
| You want to run everything through close automatically | ❌ Use `kaji run .kaji/wf/official/dev.yaml <id> --from review-poll` instead (without `--before close`) |
| An environment with `provider.type='github'` where codex auto-review runs | ✅ Prerequisite (the `review-poll` step watches the auto-review signals) |

**Position in the workflow**: kaji-i-pr → [PR created] → **/kaji-review-cycle** → (on PASS, /kaji-issue-close by hand)

## Input

```
/kaji-review-cycle <issue_id>
```

- `$ARGUMENTS = <issue_id>` (the Issue number only. The `kaji-review` skill inside the workflow looks up the PR ID from it)
- Following the rules in [skill-authoring.md § Input section](../../../docs/dev/skill-authoring.md#input-section),
  take the slash command arguments from `$ARGUMENTS` (do not use shell positional parameters)
- If it is not given (`$ARGUMENTS` is empty), the skill prints `usage: /kaji-review-cycle <issue_id>` to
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

# Step 0: resolve the output language (_shared/output-language.md § 1) and define the verdict printer.
#   en → print the final verdict block.
#   Any other language → print the same content as a ---VERDICT_DRAFT--- block (English) with the language,
#   and Claude writes the final ---VERDICT--- block in that language (see "Verdict output").
OUTPUT_LANGUAGE=$(kaji config output-language 2>/dev/null) || OUTPUT_LANGUAGE=en
[ -n "$OUTPUT_LANGUAGE" ] || OUTPUT_LANGUAGE=en
OUTPUT_PRIMARY=$(printf '%s' "${OUTPUT_LANGUAGE%%-*}" | tr '[:upper:]' '[:lower:]')

emit_verdict() {  # emit_verdict <STATUS> <reason> <evidence> <suggestion>
    #   Read the arguments through an array: Claude Code replaces a dollar sign followed by a digit in the skill text.
    local fields=("$@") begin='---VERDICT---' end='---END_VERDICT---'
    if [ "$OUTPUT_PRIMARY" != "en" ]; then
        begin='---VERDICT_DRAFT---' end='---END_VERDICT_DRAFT---'
        echo "output_language: $OUTPUT_LANGUAGE"
    fi
    echo "$begin"
    echo "status: ${fields[0]}"
    echo "reason: |"
    printf '%s\n' "${fields[1]}" | sed 's/^/  /'
    echo "evidence: |"
    printf '%s\n' "${fields[2]}" | sed 's/^/  /'
    echo "suggestion: |"
    printf '%s\n' "${fields[3]}" | sed 's/^/  /'
    echo "$end"
}

# Step 1: check the argument
#   $ARGUMENTS is the slash command argument string. Take its first token as issue_id.
#   Reading the first whitespace-separated field with `read -r` avoids including later arguments by mistake.
read -r ISSUE_ID _REST <<<"${ARGUMENTS:-}"
if [ -z "${ISSUE_ID:-}" ]; then
    echo "usage: /kaji-review-cycle <issue_id>" >&2
    emit_verdict ABORT \
        "Missing required argument: <issue_id>." \
        '$ARGUMENTS was empty or did not contain an issue_id token.' \
        "Re-invoke as /kaji-review-cycle <issue_id> (e.g. /kaji-review-cycle 23)."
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

# Step 3: message for people, printed before the verdict block (console log; the verdict carries the same guidance)
case "$EXIT" in
    0)
        echo
        echo "kaji-review-cycle finished (workflow PASS). Next, run /kaji-issue-close $ISSUE_ID."
        ;;
    1)
        if [ "$HAS_ABORT_MARKER" -eq 1 ]; then
            echo "kaji-review-cycle ended with an ABORT verdict. Check the Issue." >&2
        else
            echo "kaji-review-cycle ended with exit 1, but the 'Workflow aborted:' marker was not found. This may be an unexpected error. Check stderr." >&2
        fi
        ;;
    2)
        echo "kaji-review-cycle ended with a definition error / configuration error (exit 2). Check kaji validate and .kaji/config.toml." >&2
        ;;
    3)
        echo "kaji-review-cycle ended with a runtime error (exit 3). Check the traceback in stderr." >&2
        ;;
    *)
        echo "kaji-review-cycle ended with an unknown exit code $EXIT." >&2
        ;;
esac

# Step 4: print the verdict block (required / docs/dev/skill-authoring.md, verdict output rules)
if [ "$EXIT" -eq 0 ]; then
    emit_verdict PASS \
        "kaji-review-cycle workflow completed successfully (exit 0)." \
        "kaji run .kaji/wf/official/dev.yaml $ISSUE_ID --from review-poll --before close exited with code 0." \
        "Run /kaji-issue-close $ISSUE_ID to merge the PR and clean up."
else
    # Every exit != 0 becomes ABORT. reason / suggestion tell the cause and the next action apart.
    case "$EXIT" in
        1)
            if [ "$HAS_ABORT_MARKER" -eq 1 ]; then
                REASON="workflow ABORT verdict (exit 1, 'Workflow aborted:' marker present in stderr)"
                SUGG="Inspect the Issue and Issue comments for the failing step's verdict, then decide whether to /kaji-pr-fix manually or close the workflow."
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
    emit_verdict ABORT "$REASON" \
        "kaji run .kaji/wf/official/dev.yaml $ISSUE_ID --from review-poll --before close exited with code $EXIT.
Workflow aborted marker in stderr: $HAS_ABORT_MARKER (1 = present, 0 = absent)." \
        "$SUGG"
fi
```

### What the exit codes mean (primary sources)

Follow [workflow-authoring.md § Exit codes](../../../docs/dev/workflow-authoring.md#exit-codes) and the constant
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
`RETRY` / `BACK` in [skill-authoring.md § Choosing a verdict](../../../docs/dev/skill-authoring.md#choosing-a-verdict)
have no meaning for this skill, so the result is reduced to the two values `PASS` / `ABORT`.

## Verdict output

- **Output language `en`**: print the verdict block produced in Step 4 of the pseudocode above **to stdout as is**.
- **Any other output language** (the script printed `output_language: <tag>` and a `---VERDICT_DRAFT---` block):
  write the final block yourself and print it to stdout. Replace `---VERDICT_DRAFT---` / `---END_VERDICT_DRAFT---`
  with `---VERDICT---` / `---END_VERDICT---`, keep the `status` value exactly as drafted, and rewrite `reason` /
  `evidence` / `suggestion` in the output language with the same meaning
  ([_shared/output-language.md](../_shared/output-language.md) § 2). Keep commands, file paths, the Issue number,
  the exit code, the marker value, and `Workflow aborted:` exactly as drafted. Do not print the draft block as the verdict,
  and do not change the exit code → status mapping.

Put the `/kaji-issue-close` guidance for people both in the normal output before the verdict block (Step 3) and in
the verdict's `reason` / `suggestion`.

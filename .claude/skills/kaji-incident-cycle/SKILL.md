---
description: Slash command wrapper that starts the Layer 2 incident investigation review cycle by hand with one command. It runs kaji run .kaji/wf/official/incident.yaml <incident_issue_id> through Bash and reduces the exit code to a verdict.
name: kaji-incident-cycle
---

# Incident Cycle (slash wrapper)

A slash command wrapper skill (same shape as `/kaji-review-cycle`) that runs
`kaji run .kaji/wf/official/incident.yaml <incident_issue_id>` through Bash. It is the **manual entry point** for
Layer 2 (incident root-cause investigation and countermeasure proposal).

- It is started by hand only (#303 decision C). Automatic start and automatic promotion are not implemented.
- Every terminal state is a "proposal". People carry out label transitions, closing, and consolidation. There is
  no close step, so `--before` is not used.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).
The script resolves the output language itself (§ 1 of that file: `kaji config output-language`, `en` on failure).
With `en` it prints the final verdict block. With any other language it prints a `---VERDICT_DRAFT---` block in English,
and you write the final verdict block from it in the output language (see "Verdict output").

## When to use

| Timing | This skill |
|--------|------------|
| You want to run the investigation cycle of an incident filed by Layer 1 with one command | ✅ Required |
| An environment with `provider.type='github'` | ✅ Prerequisite (`incident.yaml` has `requires_provider: github`) |

**Position in the workflow**: Layer 1 files the incident → **/kaji-incident-cycle** → (a person decides the disposition)

## Input

```
/kaji-incident-cycle <incident_issue_id>
```

- `$ARGUMENTS = <incident_issue_id>` (the number of the incident issue filed by Layer 1).
- Following the manual-execution (slash command) rule in `docs/dev/skill-authoring.md`, take the argument from `$ARGUMENTS`.
- If it is not given (`$ARGUMENTS` is empty), do not run `kaji run`; print the usage to stderr and
  return an **ABORT verdict**.

## Steps

Claude runs the following pseudo code through Bash. `$ARGUMENTS` is the argument string of the slash command.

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

# Step 1: check the argument (ABORT path when it is missing)
read -r ISSUE_ID _REST <<<"${ARGUMENTS:-}"
if [ -z "${ISSUE_ID:-}" ]; then
    echo "usage: /kaji-incident-cycle <incident_issue_id>" >&2
    emit_verdict ABORT \
        "Missing required argument: <incident_issue_id>." \
        '$ARGUMENTS was empty or did not contain an incident_issue_id token.' \
        "Re-invoke as /kaji-incident-cycle <incident_issue_id> (e.g. /kaji-incident-cycle 314)."
    exit 2
fi

# Step 2: start kaji run
#   Capture only stderr with tee, and grep it for the ^Workflow aborted: signal afterwards.
STDERR_LOG=$(mktemp)
trap 'rm -f "$STDERR_LOG"' EXIT

kaji run .kaji/wf/official/incident.yaml "$ISSUE_ID" \
    2> >(tee "$STDERR_LOG" >&2)
EXIT=$?

HAS_ABORT_MARKER=0
if grep -q '^Workflow aborted:' "$STDERR_LOG"; then
    HAS_ABORT_MARKER=1
fi

# Step 3: print the verdict block (exit code → verdict reduction contract: 0 → PASS / non-zero → ABORT)
if [ "$EXIT" -eq 0 ]; then
    echo
    echo "kaji-incident-cycle finished (workflow PASS). Read the final proposal comment; a person decides the disposition: label transition, close, bug-issue drafting, or consolidation."
    emit_verdict PASS \
        "incident workflow completed successfully (exit 0)." \
        "kaji run .kaji/wf/official/incident.yaml $ISSUE_ID exited with code 0." \
        "Review the final proposal comment on the incident issue and decide label transition / close / bug-issue drafting / consolidation (human judgement)."
else
    # Reduce every exit != 0 to ABORT.
    case "$EXIT" in
        1)
            if [ "$HAS_ABORT_MARKER" -eq 1 ]; then
                REASON="workflow ABORT verdict (exit 1, 'Workflow aborted:' marker present in stderr)"
                SUGG="Inspect the incident issue comments for the aborting step's verdict. Re-run with --from review --reset-cycle after human review if the review cycle exhausted."
            else
                REASON="exit 1 without 'Workflow aborted:' marker — possibly an unexpected exception in cli_main.py"
                SUGG="Check stderr / traceback. Re-execute the failing step manually for diagnosis."
            fi
            ;;
        2)
            REASON="definition error / config error (exit 2)"
            SUGG="Run 'kaji validate .kaji/wf/official/incident.yaml'; verify .kaji/config.toml [provider] type is github."
            ;;
        3)
            REASON="runtime error in kaji run (exit 3)"
            SUGG="Inspect stderr traceback."
            ;;
        *)
            REASON="unknown exit code $EXIT"
            SUGG="Inspect kaji run stdout/stderr."
            ;;
    esac
    emit_verdict ABORT "$REASON" \
        "kaji run .kaji/wf/official/incident.yaml $ISSUE_ID exited with code $EXIT.
Workflow aborted marker in stderr: $HAS_ABORT_MARKER (1 = present, 0 = absent)." \
        "$SUGG"
fi
```

### Exit code → verdict reduction contract

This skill runs as a top-level slash command that is not part of a workflow runner cycle.
`RETRY` / `BACK` have no meaning here, so the result is reduced to two values: **exit 0 → `PASS` / non-zero → `ABORT`**
(the meaning of each exit code follows the exit-code section of `docs/dev/workflow-authoring.md`).

## Verdict output

- **Output language `en`**: **print the verdict block produced by the pseudo code above to stdout as is.**
- **Any other output language** (the script printed `output_language: <tag>` and a `---VERDICT_DRAFT---` block):
  write the final block yourself and print it to stdout. Replace `---VERDICT_DRAFT---` / `---END_VERDICT_DRAFT---`
  with `---VERDICT---` / `---END_VERDICT---`, keep the `status` value exactly as drafted, and rewrite `reason` /
  `evidence` / `suggestion` in the output language with the same meaning
  ([_shared/output-language.md](../_shared/output-language.md) § 2). Keep commands, file paths, the Issue number,
  the exit code, the marker value, and `Workflow aborted:` exactly as drafted. Do not print the draft block as the verdict,
  and do not change the exit code → status mapping.

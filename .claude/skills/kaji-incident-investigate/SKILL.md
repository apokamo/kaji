---
description: Layer 2. Reads the incident issue and the local run artifacts, writes a root-cause investigation artifact following investigation steps ① to ⑥ of #301, and posts its full text as a comment on the incident issue. When no conclusion can be asserted, PASS with INCONCLUSIVE is allowed.
name: kaji-incident-investigate
---

# Incident Investigate (investigator / proposer)

Takes an incident issue filed by Layer 1 (#304) as input, investigates the cause, writes the investigation artifact
(`<artifact_root>/<incident_issue_id>/investigation/report.md`), and posts its full text as a comment.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

> **Not being able to assert a conclusion is not a failure.** When evidence is missing, do not force a conclusion;
> choose `INCONCLUSIVE` and fill in the rejected hypotheses, the missing evidence, and the reproduction record.
> **The investigation conclusion (conclusion) and the review verdict (PASS/RETRY/ABORT) are separate axes**: if the
> write-up is sufficient, the verdict can be PASS even when the conclusion is `INCONCLUSIVE` (EPIC #303 decision D).

**Position in the workflow**: **investigate** → review → (fix → verify) → report

## Input

### Through the harness (context variables)

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | ID of the incident issue under investigation |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

### Manual run (slash command)

```
$ARGUMENTS = <incident_issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it. Otherwise use the first token of `$ARGUMENTS` as
`issue_id`.

## Common rules for all kaji-incident-* skills

- **Do not refer to `worktree_dir`**: an incident issue has no `type:*` label and no worktree, so the injected
  `worktree_dir` points to a path that does not exist. Work only in the main repo (read), the investigation artifact
  directory (write), and a disposable verification environment.
- **Resolve the artifact root uniquely from the main worktree** (Issue #305): `kaji run` collects the run/state
  artifacts into **the main worktree's `.kaji-artifacts`** through `resolve_artifacts_dir()`. When a skill is started
  from the cwd of a feature worktree (for example `kaji-feat-305`), there is no `.kaji-artifacts` there. Therefore
  **never refer to a cwd-relative `.kaji-artifacts`**. Each skill first resolves the absolute root and uses that same
  root for every read and write of the source run, the ledger, and the investigation report:
  ```bash
  ART="$(kaji config artifacts-dir)"   # absolute path based on the main worktree (no side effects)
  ```
  From here on, `<artifact_root>` in this document means `$ART`.
- **Three verdict paths**: end of the work report comment → stdout → artifact `verdict.yaml` (publish it with
  `kaji verdict publish` from the prompt; do not write it directly). Always add
  `kaji issue comment <id> --verdict-step <step> --verdict-status <STATUS>` to the comment.
- **Wait for long-running commands in the foreground with an explicit timeout**. Do not rely on background runs or
  wake-style tools (to avoid the upstream bug of #301,
  [anthropics/claude-code#59864](https://github.com/anthropics/claude-code/issues/59864)).
- **No side effects** (every terminal state is a "proposal"; #303 decision D): **do not** add or remove labels,
  close / reopen issues, file bug issues, carry out a consolidation, or change code / commit / push / create PRs.
- **Sanitize logs**: `<artifact_root>/<issue>/runs/<run_id>/run.log` is a raw log. When quoting it in a comment /
  artifact, mask tokens, credentials, and secret URLs in the same way as the existing `sanitize_evidence`.
- **Avoid the auto-close hazard**: follow the auto close keyword avoidance rule in `docs/dev/shared_skill_rules.md`.

### Resolving `kind_label`

The incident label name is not fixed; it follows `[incident] kind_label` in `.kaji/config.toml` (default
`kaji:incident` when omitted). A skill that has a prerequisite guard resolves it with the following block before the
check. The block **only resolves the value**: on success, `KIND_LABEL` holds only the label value and the exit code is 0.
On failure (`.kaji/config.toml` not found / invalid TOML / `[incident]` is not a table /
`kind_label` is empty or not a string / no `python3` (3.11 or later)), it prints the reason to stderr and
**exits non-zero**. In that case, do not go on to the label check; ABORT and put the stderr cause in the suggestion
(do not silently fall back to the default). Use the default only when `[incident]` or the `kind_label` key is absent.

```bash
# Resolve kind_label (search .kaji/config.toml from the cwd towards the parents; same search rule as KajiConfig.discover)
if ! KIND_LABEL="$(python3 - <<'PY'
import pathlib, sys, tomllib
cwd = pathlib.Path.cwd().resolve()
for d in (cwd, *cwd.parents):
    cfg = d / ".kaji" / "config.toml"
    if cfg.is_file():
        break
else:
    sys.exit("kaji config not found: .kaji/config.toml")
data = tomllib.loads(cfg.read_text(encoding="utf-8"))  # invalid TOML raises → non-zero exit
section = data.get('incident', {})
if not isinstance(section, dict):
    sys.exit(f"{cfg}: [incident] must be a table")
label = section.get("kind_label", "kaji:incident")
if not isinstance(label, str) or not label.strip():
    sys.exit(f"{cfg}: incident.kind_label must be a non-empty string")
print(label)
PY
)"; then
    echo "ABORT: cannot resolve kind_label (see the stderr above for the reason)" >&2
    exit 1
fi
```

`[incident]` is read only from the tracked `.kaji/config.toml` (the overlay `config.local.toml` is
ignored). The value is validated when `kaji run` starts, so this procedure only reads it.
The label check compares `labels[].name` with `KIND_LABEL` case-insensitively.

## Steps

### Step 0: Prerequisite guard (violated → ABORT)

Resolve `KIND_LABEL` as in "Resolving `kind_label`" of the common rules. If it cannot be resolved, ABORT.
On success, check the following.

```bash
kaji issue view [issue_id] --json labels,body
```

- The issue's `labels[].name` has an entry that matches `KIND_LABEL` (case-insensitive)
- The first line of the body has the identity marker (`<!-- kaji-incident: ... -->`)

If either is missing, do not start the investigation; ABORT (put "steps to check whether the target is an incident
issue" in the suggestion).

### Step 1: Read the input

0. Resolve the artifact root (see the common rules; every path below is based on this absolute root):
   ```bash
   ART="$(kaji config artifacts-dir)"
   ```
1. Read the incident issue body and all comments (the occurrence markers):
   ```bash
   kaji issue view [issue_id] --comments
   ```
2. From the occurrence markers, derive the list of run_ids to investigate and the recurrence count N (the number of
   unique `run_id`s).
3. Read the local run artifacts (`run.log` / `result.json` / `steps/` in `$ART/<source_issue>/runs/<run_id>/`)
   and the ledger `$ART/incidents/occurrences.jsonl`.

### Step 2: Carry out investigation steps ① to ⑥ (the record of #301 is the material)

| Step | Content | Main input |
|------|---------|------------|
| ① Is it transient? | Assess the transient possibility from the recurrence count N, whether auto-resume recovered by itself, and the interval between occurrences | Occurrence markers, `occurrences.jsonl` |
| ② Check the identity signature | Read the identity marker / fingerprint block and check that the signature matches the actual failure (including detecting over-consolidation) | Issue body, the normalization spec in `kaji_harness/recovery/signature.py` |
| ③ Version timeline | Lay out the CLI / dependency version changes around the failing runs and their correlation with when the failure occurred | `run.log`, CHANGELOG, `git log` |
| ④ Match against known upstream bugs | Search the upstream issue tracker and release notes independently with `WebSearch` / `WebFetch` | Upstream repository (e.g. anthropics/claude-code) |
| ⑤ Reproduction experiment | Try a minimal reproduction in a disposable environment (a temporary worktree from `git worktree add --detach` plus an isolated venv, or a scratch dir). Always record the result (succeeded / failed / reason it could not be done) | Run artifacts, reproduction commands |
| ⑥ Separate internal / external causes | From the results of ① to ⑤, reach one of the 6 conclusion values, or, as `INCONCLUSIVE`, list the rejected hypotheses and the missing evidence | Records of ① to ⑤ |

- Discard the disposable environment of ⑤ after the investigation (`git worktree remove` / delete the scratch dir).
- Even when reproduction was not possible, always record "the reason it could not be done" (never leave it blank).

### Step 3: Write the investigation artifact

Using `.claude/skills/kaji-incident-investigate/artifact-template.md` as the template,
write `$ART/[issue_id]/investigation/report.md` (create the parent directory with `mkdir -p`). Required sections:

- Metadata (target / run_id list / N / proposer model / model value source)
- Readable summary / Conclusion (the 6 conclusion values) / Evidence (citations) / Investigation steps record ① to ⑥ /
  Rejected hypotheses / Semantically similar incidents / Proposed countermeasures / Missing evidence

**Record the model metadata** (#303 decision B): record the model ID running this session in `Proposer model` of the
metadata. The source is **primary: the session's self-reported value** (the running model ID given by the system
prompt; it reflects the model actually selected after a `--model` override), **secondary: the configured value**
(`model` in the workflow YAML). State `self-reported` / `configured` in `Model value source`. `Reviewer model` and the
fields after it are added by the review step (they may be blank in this step).

**Meet the acceptance criteria** (#303 decisions A / D):

- When the conclusion is anything other than `INCONCLUSIVE`: **an actual reproduction, or a quote from the actual
  failure log (a citation with `<run_id>:<file>`), is required**. Without it, the review returns RETRY.
- When the conclusion is `INCONCLUSIVE`: the rejected hypotheses (with refuting evidence), the list of missing
  evidence, and the reproduction record are required.

### Step 4: Post the comment (persist the source of truth)

Post the full text of the investigation artifact as a comment on the incident issue. The artifact is a working copy in
a gitignored area; **the comment is the source of truth** (long-term memory that is not affected by worktree removal).
Always add the verdict marker.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step investigate --verdict-status <STATUS> \
  --body-file "$ART/[issue_id]/investigation/report.md"
```

## Verdict output

Leave it on the three paths: end of the work report comment → stdout → artifact `verdict.yaml`. Publish the artifact
last with `kaji verdict publish` from the prompt (do not write `verdict.yaml` directly).

---VERDICT---
status: PASS
reason: |
  Wrote the investigation artifact and posted a write-up that meets the acceptance criteria
evidence: |
  conclusion=<value>, citation <run_id>:<path>, records of ① to ⑥ present
suggestion: |
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | Wrote the investigation artifact and it meets the acceptance criteria (proof, or a sufficient INCONCLUSIVE write-up) |
| ABORT | A broken prerequisite, such as the target not being an incident (no `KIND_LABEL` label / no identity marker) or `kind_label` cannot be resolved |

> investigate never returns `RETRY` (`investigate.on` in `incident.yaml` has only `{PASS, ABORT}`).
> Gaps in the investigation are sent to fix by the later review issuing RETRY.

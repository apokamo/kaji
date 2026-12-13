# Incident label operations guide (2 axes)

[日本語版](incident-labels.ja.md)

This document summarizes the meaning and transition intent of the `kaji:incident` label system handled by layer 1
of failure triage (the incident detection and aggregation layer; Issue #304 / EPIC #303). For the declarative
label definitions, see [`.github/labels.yml`](../../.github/labels.yml); for general label operations, see
[labels.md](./labels.md). For the behavior of layer 1, see
[workflow_guide.md](./workflow_guide.md) § Layer 1: incident detection and aggregation.

## Structure of the 2 axes

Incident labels consist of **one kind key** and **two orthogonal axes**.

- **Kind key** `kaji:incident`: a search key that marks an incident issue filed by layer 1.
  Layer 1 searches all issues with this label for matching. It is always added at filing time.
- **status axis**: the handling status of the incident.
- **classification axis**: the cause classification of the incident.

## Label list and transition intent

The label names below are the default names. In repositories that rename them with `[incident]`, read them as the
configured names.

| Label | Axis | Added by | Meaning / transition intent |
|--------|-----|--------|-----------------|
| `kaji:incident` | kind key | layer 1 (always, at filing) | The incident issue itself. The key for search and matching |
| `kaji:incident:investigating` | status | layer 1 (initial value at filing) | Under investigation. The initial state that layer 1 adds automatically at filing |
| `kaji:incident:mitigated` | status | human | Temporarily mitigated (permanent fix not yet done). A human moves it here based on decisions from layer 2 onward |
| `kaji:incident:resolved` | status | human | Permanently resolved |
| `kaji:incident:cause:internal` | classification | human | Caused inside kaji. A human adds it based on the layer 2 investigation conclusion |
| `kaji:incident:cause:upstream` | classification | human | Caused upstream (external CLI / API). Added by a human |
| `kaji:incident:cause:environment` | classification | human | Caused by the execution environment. Added by a human |
| `kaji:incident:cause:transient` | classification | **added automatically by layer 1** | Transient. Layer 1 adds it on auto-resume self-recovery and closes the issue immediately |

## Label names can be changed in config (the default has the `kaji:` prefix)

The label names that layer 1 uses for filing, search, and transitions can be changed in `[incident]` of
`.kaji/config.toml` (key specification: [configuration.md § `[incident]`](../reference/configuration.md)).
When unset, the default names carry the `kaji:` prefix, to make them easy to tell apart from general incidents such
as production outages. kaji code refers to only the following 3 labels; the rest are added by humans and have no
config key (they are shown in the table below as the recommended naming).

| Default name (recommended name) | Config key |
|------------------|----------|
| `kaji:incident` | `kind_label` |
| `kaji:incident:investigating` | `initial_status_label` |
| `kaji:incident:mitigated` | — (added by a human) |
| `kaji:incident:resolved` | — (added by a human) |
| `kaji:incident:cause:internal` | — (added by a human) |
| `kaji:incident:cause:upstream` | — (added by a human) |
| `kaji:incident:cause:environment` | — (added by a human) |
| `kaji:incident:cause:transient` | `transient_label` |

- There is no compatibility search or compatibility check for the old names. Duplicate search uses only `kind_label`,
  and the transient check uses only `transient_label`. A repository that keeps using the old names specifies them in
  `[incident]` ([Migrating from the old names](#migrating-from-the-old-names)).
- The target of the guide link at the end of the incident body can be changed with `labels_guide_path`.

## Scope of automatic labeling (where layer 1 touches labels)

Layer 1 operates labels **automatically** in only the following 2 places. All other transitions are done by humans
(including the writes of `/kaji-maintainer-sweep` after the maintainer's approval; see below).

1. **At filing**: adds `kaji:incident` + `kaji:incident:investigating`.
2. **At transient immediate close**: when the child run of `--auto-recover` reaches `COMPLETE` (self-recovery), for
   the incident that this run filed, it adds `kaji:incident:cause:transient`, removes
   `kaji:incident:investigating`, and closes the issue.

`mitigated` / `resolved` on the status axis and `internal` / `upstream` / `environment` on the classification axis
are **all added by humans**. Layer 1 never adds them automatically.

`/kaji-maintainer-sweep` (Issue #546) proposes a disposition for each open incident and, **only after the maintainer
approves the shown plan**, writes it in a fixed order: for a close with grounds, the grounds comment → the label
change (one edit; the old label of the changed axis is removed so that exactly one status label of
`mitigated` / `resolved` and exactly one classification label of `internal` / `upstream` / `environment` remain)
→ close; for a consolidation, a comment naming the target and the grounds → close (not planned). For a
`/kaji-incident-cycle` proposal it writes nothing and only shows the command. These writes are the maintainer's
decision carried out by the script; nothing is written without approval.

## Relation to the matching rules

Layer 1 applies the first matching row below (`plan_incident_action`).

| State of the matched existing incident | Layer 1 action |
|--------------------------------|-------------------|
| open | Append an occurrence comment (count +1) |
| closed and has `kaji:incident:cause:transient` | Append an occurrence comment without reopening |
| closed without `kaji:incident:cause:transient` | File a new incident issue and link it to the old issue |
| no match | File a new issue |

- A closed incident with `kaji:incident:cause:transient` (one auto-closed by layer 1) stays closed afterward while
  occurrences are appended, and becomes input for deciding whether to escalate a frequent pattern.
- The last closed-incident rule applies both after a handoff and after permanent resolution. The new issue's
  link to the previous incident is based on the matching signature.

## Causes that layer 1 does not record as incidents

For a cause that belongs to `INCIDENT_EXEMPT_CAUSES` (`kaji_harness/recovery/models.py`), layer 1 does none of
filing a new issue / appending a recurrence / appending to the local `occurrences.jsonl` (it is not part of the
population for matching). The triage comment, run artifacts, and console output are kept, so no information is lost.

| cause | Reason for exclusion | Source |
|-------|----------|------|
| `user_precondition_error` | A known user precondition error (example: a Herdr session is required; also includes `TmuxSessionRequiredError` from past tmux runs). The error message contains the cause and the remedy, so no failure investigation is needed | Issue #322 |
| `user_interrupted` | Interruption by the user (Ctrl-C). Not a harness defect; a human looks at the artifacts and decides whether to resume | Issue #403 |
| `agent_pane_interrupted` | The Herdr agent pane disappeared after the agent was interrupted (the shell in the agent's pane was exited, the pane was closed, and so on). Not a harness defect. Unlike `user_interrupted`, manual resume is not refused on the grounds of this cause | Issue #579 |
| `agent_declared_abort` | A legitimate ABORT verdict returned by the agent (safe stop / request for manual confirmation). A normal termination under the contract, not a failure | Issue #405 |
| `cycle_exhausted` | The safety valve working as intended when a cycle reaches `max_iterations`. The triage comment already presents the next action with `--reset-cycle` | Issue #405 |

`agent_declared_abort` / `cycle_exhausted` are terminations without an exception, so the canonical input of the
identifying signature (`attempt_error` / `workflow_end_error`) is always empty, and the fingerprint degenerates to a
per-cause constant. Since `cause` itself is part of the matching key, these 2 causes are never mixed with each other.
Before the exclusion, this degeneration caused safe stops within the same cause, with different target steps and
different actual stop reasons, to be wrongly aggregated into a single incident issue per cause (Issue #405).

## Transitions are not mechanically enforced

The transition order of the status axis and the classification axis (example: investigating → mitigated → resolved)
is **not mechanically enforced**. Layer 1 handles only the initial state and the transient auto-close; later
operational decisions (declaring the cause classification, mitigation, and resolution) are left to humans and to
layer 2 (investigation and proposals; Issue #305).

## Investigation flow and disposition decisions (layer 2, Issue #305)

Layer 2 (incident root-cause investigation and countermeasure proposals; started manually) takes an incident issue
filed by layer 1 as input and runs the review convergence cycle of
**investigate → review → fix → verify → final proposal**. For details, see
[workflow_guide.md](./workflow_guide.md) § Layer 2: investigation and proposals.

- **Start**: `/kaji-incident-cycle <incident_issue_id>` (manual only).
- **Output**: a final proposal comment that contains the investigation conclusion (conclusion) + countermeasures + a
  disposition menu. **It does not perform label transitions, closing, turning it into a bug issue, or
  consolidation** (all of these are human disposition decisions).
- **The investigation conclusion and the review verdict are separate axes** (EPIC #303 decision D): when evidence is
  insufficient it returns `INCONCLUSIVE` (rejected hypotheses + missing evidence), and if the write-up is sufficient
  it can still be PASS as review quality.

### conclusion → recommended labels and follow-up actions (disposition menu)

The mapping table that the final proposal comment presents. **All execution is done by humans** (directly, or by
approving the plan of `/kaji-maintainer-sweep`). Layer 2 does not touch labels.

| Investigation conclusion (conclusion) | Recommended classification label | Guide for the status axis | Follow-up action (performed by a human) |
|------------------------|----------------------------|-----------------|------------------------------|
| `internal-bug` | `kaji:incident:cause:internal` | `kaji:incident:mitigated` → `kaji:incident:resolved` | File the bug issue draft; decide on mitigation / permanent fix |
| `upstream` | `kaji:incident:cause:upstream` | `kaji:incident:mitigated`, etc. | Report to / watch the upstream issue; apply a workaround |
| `environment` | `kaji:incident:cause:environment` | `kaji:incident:mitigated`, etc. | Fix the execution environment; update the operating procedure |
| `transient` | `kaji:incident:cause:transient` (may already be added automatically by layer 1) | usually stays closed | Monitor the recurrence frequency; decide on escalation if frequent |
| `duplicate` | follow the consolidation target | aggregate into the consolidation target | Aggregate into the consolidation target issue (performed by a human) |
| `INCONCLUSIVE` | do not add | keep `kaji:incident:investigating` | Re-investigate after collecting the missing evidence |

- Adding `kaji:incident:cause:*` and transitioning to `kaji:incident:mitigated` / `kaji:incident:resolved` are
  **done by humans** after receiving the layer 2 proposal (except for the transient label that layer 1 adds
  automatically). A human may carry them out by approving the plan of `/kaji-maintainer-sweep`.
  Layer 2 does not operate labels automatically.
- `risk-accepted` is disposition vocabulary reserved for humans and does not appear in the output of the layer 2
  agent (conclusion / proposal text). Declaring risk acceptance is done by a human.

### Closing after handing off to a follow-up issue

Once the impact has ended, a maintainer can close the incident after filing a follow-up issue for the fix or further
investigation and linking the two issues to each other. Record the context and next action in the follow-up issue,
and track the remaining work there. Use `kaji:incident:resolved` when the incident is permanently resolved.

If layer 1 files a new incident for the same signature while the follow-up is still open, link the new incident to
that follow-up issue so remediation can be tracked in one place.

## Migrating from the old names

The procedure for moving a repository that uses labels with the default names before kaji v0.21.0 (without the
`kaji:` prefix) to the default names. To keep the history of existing incident Issues (labels already added), use
**in-place renaming with `gh label edit --name`**.
kaji has no compatibility search or compatibility check for the old names
([ADR 008](../adr/008-no-backward-compat-layer.md)), so during any period when old-name labels and the default
config exist at the same time, incident records are lost (see below).

### 1. Determining the impact

Check the labels with `gh label list --search incident --limit 100`, and decide together with whether `[incident]`
exists in `.kaji/config.toml`.

| `[incident]` | Labels on GitHub | State | Action |
|--------------|-------------------|------|------|
| specifies the old names | old names | operating normally with the old names | To keep them, do nothing ("Keeping the old names" below). To migrate, rename → remove `[incident]` |
| none (default) | old names | **affected** (no labels with the default names exist, so records are being lost) | Rename immediately (no config change needed) |
| none (default) | default names | already migrated | none |

### 2. Keeping the old names

If you do not migrate, state the old names explicitly in `.kaji/config.toml`. The precondition guard of the layer 2
skill also follows these config values.

```toml
[incident]
kind_label = "incident"
initial_status_label = "incident:investigating"
transient_label = "incident:cause:transient"
```

### 3. Rename order and the window of lost records

- **Rename the labels first**. If declarative label sync (a mechanism like kaji's `labels-sync.yml` that only adds
  and updates and never deletes) applies the new definitions first, the default-name labels are created **empty**.
  `gh label edit --name` fails if the target name already exists. Update the sync definitions
  (`.github/labels.yml` and so on) after the rename.
- Between the rename and the moment the removal of `[incident]` from `.kaji/config.toml` reaches the default branch,
  kaji files and searches with the old names. Since the old-name labels no longer exist, GitHub rejects the labels,
  and the record is lost with a WARNING (fail-open, so triage continues). Conversely, switching the config first has
  the same result, because it uses default names that do not exist.
- To keep this window as small as possible, follow these rules.
  - Put the update of the label sync definitions and the removal of `[incident]` into **the same change (the same
    merge)**.
  - Do it at a time when no `kaji run` is running, and do not start a new run until the change is applied. Do not
    cross the time when a periodic sync, such as a weekly one, runs.
  - Update the checkout from which you start `kaji run` to the latest default branch. If you start `kaji run` from a
    work branch that branched off before the rename (and has the old config), it adds labels with the old names.
  - If the triage of a run that ended during the window printed a WARNING, file that incident manually.

### 4. Rename procedure

To check which items carry a label, count both Issues and PRs, including closed ones (deleting a label removes it
from both).

```bash
# Set of Issue / PR numbers that carry label L (closed included)
# If listing either Issues or PRs fails, print nothing and exit non-zero (never an empty success)
labeled() {
  local issues prs
  issues=$(gh issue list --state all --label "$1" --limit 1000 --json number --jq '.[].number') || return 1
  prs=$(gh pr list --state all --label "$1" --limit 1000 --json number --jq '.[].number') || return 1
  printf '%s\n%s\n' "$issues" "$prs" | sed '/^$/d' | sort -n
}
```

When retrieval fails, `labeled` exits non-zero and prints nothing. **Empty output means "not labeled", but a non-zero
exit means "unknown"**. On a non-zero exit, do not use the result; stop saving, judging, and deleting, fix the cause
(authentication, network), and then redo the step that failed. For that reason, follow these patterns.

- Capture the result in a variable once and check the exit code: `nums=$(labeled "<name>") || { echo "listing failed" >&2; exit 1; }`.
  Do not use `[ -z "$(labeled ...)" ]` or a pipe (`labeled ... | ...`), because they hide the exit code.
- When saving to a file, replace it only on success: `labeled "<old name>" > "before-<old name>.tmp" && mv "before-<old name>.tmp" "before-<old name>.txt"`
  (if you redirect directly to `> before-<old name>.txt`, a failure leaves an empty file, which is later misread as
  "not labeled").

1. **Save the labeled items**: for each of the 8 old names, save the set of numbers for the old name to
   `before-<old name>.txt` with the saving method above (through `.tmp`).
2. **Determine the state per pair and process it**: with `gh label list --search incident --limit 100 --json name`,
   check the presence of each pair of old name and default name, and follow the table below. Do not rename all pairs
   unconditionally. If something fails midway, redo this step from the beginning (the decision depends only on the
   current state).

   | State | Condition | Processing |
   |------|------|------|
   | A. Not migrated | old name present, default name absent | `gh label edit "<old name>" --name "<default name>"` (the usual path) |
   | B. Already migrated | old name absent, default name present | Do nothing |
   | C. Empty default name created first | both present, `labeled "<default name>"` is empty | `gh label delete "<default name>" --yes` → the same rename as A |
   | D. Default name already in use | both present, `labeled "<default name>"` is not empty | Relabel → verify → delete the old name (below) |
   | E. Abnormal | both absent | Stop and investigate the cause |

   **The 8 commands for state A** (if even one fails, stop, check the cause, and redo step 2):

   ```bash
   gh label edit "incident" --name "kaji:incident"
   gh label edit "incident:investigating" --name "kaji:incident:investigating"
   gh label edit "incident:mitigated" --name "kaji:incident:mitigated"
   gh label edit "incident:resolved" --name "kaji:incident:resolved"
   gh label edit "incident:cause:internal" --name "kaji:incident:cause:internal"
   gh label edit "incident:cause:upstream" --name "kaji:incident:cause:upstream"
   gh label edit "incident:cause:environment" --name "kaji:incident:cause:environment"
   gh label edit "incident:cause:transient" --name "kaji:incident:cause:transient"
   ```

   **Processing for state D**:
   1. For each number in `labeled "<old name>"`, run
      `gh issue edit <number> --add-label "<default name>" --remove-label "<old name>"` for an Issue, or
      `gh pr edit <number> --add-label "<default name>" --remove-label "<old name>"` for a PR.
   2. Exit condition: `labeled "<old name>"` is empty, and every number in `before-<old name>.txt` is contained in
      `labeled "<default name>"`. If not satisfied, do not delete; repeat 1 for the remaining numbers.
   3. Only after the exit condition is satisfied, run `gh label delete "<old name>" --yes`.
3. **Apply the config and the label sync definitions**: remove the old-name settings in `[incident]` from
   `.kaji/config.toml`, update the incident label names in the label sync definitions to the default names, and apply
   both to the default branch as the same change.
4. **Verify**:
   - `gh label list --search incident` shows the 8 default names and 0 old names.
   - For each of the 8 pairs, every number in `before-<old name>.txt` is contained in `labeled "<default name>"`
     (compare by number set, not by count, so that issues newly filed after the rename do not hide a shortfall in
     the count).
   - In the execution log of the label sync, no default-name label was newly created (`Created`).

### 5. When old-name labels are recreated after the change is applied

If applying the change crosses a periodic sync, the old sync definitions may recreate the old-name labels empty.
Confirm that `labeled "<old name>"` is empty, then delete it with `gh label delete "<old name>" --yes`. If labeled
items remain, follow the processing for state D in step 4 (relabel → check the exit condition → delete).

## Related documents

- [labels.md](./labels.md) — operations guide for all GitHub labels
- [workflow_guide.md](./workflow_guide.md) § Failure triage and auto recovery / Layer 1
- [failure-recovery.ja.md](../cli-guides/failure-recovery.ja.md) — triage / recovery CLI reference

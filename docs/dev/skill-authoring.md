# Skill Authoring Manual

[日本語版](skill-authoring.ja.md)

How to write skills that kaji_harness calls.

## Role of a skill

A skill is a prompt asset that does "the actual work of one step". The harness controls what runs and in what order; the skill body itself is loaded and run natively by the agent (Claude Code / Codex / Antigravity).

**The harness does not read the contents of a skill**. Loading the skill is fully delegated to the CLI. However, the harness does depend on the output contract of the `VERDICT` produced as the run result.

## File layout

The skill files live in the canonical directory given by `paths.skill_dir` in `.kaji/config.toml`. Directories for other agents (e.g. `.agents/skills/`) are set up as symbolic links to the canonical directory. The harness resolves the path from `skill_dir` and the `skill` field (the `agent` field is not used for path resolution). `skill_dir` is relative to the project root (the directory that holds `.kaji/config.toml`), not to the step's `workdir`.

```toml
# .kaji/config.toml
[paths]
skill_dir = ".claude/skills"   # Required. The canonical directory
```

```
.claude/skills/           # Canonical directory (given by skill_dir)
  kaji-issue-design
  kaji-issue-implement
  kaji-issue-review-code

.agents/skills/           # Symlinks for other agents
  kaji-issue-review-code -> ../../.claude/skills/kaji-issue-review-code
```

Each skill is a directory that contains `SKILL.md`.

### Skill resolution for codex steps (`$<skill>` and `.agents/skills`)

In an `agent: codex` step, the harness makes the first line of the prompt `$<skill> — run this skill.` and
calls the skill explicitly (claude / antigravity get ``Run the skill `<skill>`.``).
Both new runs and resume use the same form. When codex is started in an interactive terminal, the
same line is also put at the start of the initial message passed to the agent.

Codex resolves `$<skill>` from `.agents/skills/<skill>/SKILL.md` at each level from the startup cwd up to
the Git repo root (both ends included). It does not use `.agents/skills` above the repo root.
A `$<skill>` that cannot be resolved is not an error; it is treated as a plain string, and Codex goes looking for the file
on its own (fail-open). To prevent this, preflight (shared by `kaji run` / `kaji validate` / `kaji recover` / the series loader)
checks the following for each codex step and, if anything is missing, stops with an error before starting Codex.

- The starting point is the step's effective workdir (`step.workdir` > the workflow's `workdir` > project root). From the
  real path with symlinks resolved, up to the nearest ancestor that has `.git` (a directory, or the `gitdir:` file of a
  worktree / submodule), the `.agents/skills/<skill>/SKILL.md` at each level is a candidate; it passes if any one exists
- If the workdir is in another Git repo outside kaji's project root, that repo's root is the boundary.
  The project root's `.agents/skills` does not count. In nested repos it stops at the inner root
- For a workdir with no Git repo found, only the single location `.agents/skills/<skill>/SKILL.md` directly under the workdir is checked
- User / admin scope skills are not treated as passing
- Skill names containing `..` are rejected. Candidate symlinks that point to another directory inside the Git repo are allowed;
  those that leave the repo after resolve (for a workdir outside a Git repo, leave the workdir) are rejected. If even one
  same-name candidate in range leaves, it fails even when another correct candidate exists
- Skills that declare `exec_script` are out of scope because they do not start an agent
- Only existence and path safety are guaranteed. Whether the SKILL.md frontmatter `name` matches the directory name is not checked
  (since resolution is by `$<directory name>`, keep `name` the same as the directory name)

For skills used by codex steps, always provide `.agents/skills/<skill>` as a symlink to the canonical directory
somewhere between the workdir and the Git repo root (usually at the repo root)
(e.g. `.agents/skills/kaji-review -> ../../.claude/skills/kaji-review`). Even when a subdirectory is the workdir,
no copy in the subdirectory is needed if it is at the repo root.

Verified Codex versions are codex-cli 0.159.2 (verified on a real machine that `$<skill>` is
injected as a skill by `codex exec` / `codex exec resume`) and codex-cli 0.163.0 (verified on a real machine that skills at the
repo root, an intermediate directory, and the root of a worktree made with `git worktree add` are injected from a cwd in a subdirectory,
and that skills above the repo root are not injected. #489). No minimum version is enforced.

## Naming and project procedures

- Every executable kaji skill is named `kaji-<name>` (Issue #669). The prefix is added once
  (`kaji-run-verify` keeps its name); the vendored `show-and-grill` and the internal `_shared`
  are not renamed. There are no aliases for old names. Workflow step IDs do not carry the prefix.
- A skill does not hardcode the development procedures of one repository (environment
  activation, test commands, the pre-commit gate (quality checks), commit rules including how to
  split changes into commits, worktree preparation, coding conventions). It resolves the `develop` /
  `test` / `commit` / `worktree` procedures from the repository's `AGENTS.md` (or `CLAUDE.md`) with
  [`.claude/skills/_shared/project-procedures.md`](../../.claude/skills/_shared/project-procedures.md),
  and a step that runs tests or commits stops with `ABORT` when a required procedure is missing.
  `tests/test_project_procedures.py` checks the distributed skills for leftover kaji-specific
  procedures. kaji's own procedures are in the Development procedures section of `AGENTS.md`.

## Shipping a skill in the kaji package

Skills under `.claude/skills/` are the source of truth for the official assets that the kaji wheel and sdist ship
(Issue #670). When you add, rename, or remove a skill directory, classify it in
`kaji_harness/distribution/allowlist.toml`: `[skills] include` (shipped) or exactly one group of
`[skills.exclude]` (starter, herdr, release, maintainer, custom). When a shipped skill mentions a
`docs/….md` path or links to one, classify that path in `[docs]` (`bundle` when the skill instructs reading it,
otherwise `reference` / `destination` / `placeholder`). An unclassified skill or document, a broken reference, or a
forbidden skill stops `make check`. Procedure: [distribution.md](distribution.md).

## Progressive disclosure and lazy loading

`SKILL.md` is limited to the step's responsibility, required invariants, execution order, and which material to read when. Long procedures and output templates that are not always needed are split out under the skill and read in the Step that uses them.

```text
.claude/skills/kaji-issue-implement/
  SKILL.md
  references/             # Situation-dependent detailed procedures / rubric mirror
  templates/              # Report templates used only near the end
```

- `references/`: detailed procedures loaded lazily while keeping the responsibility. State the load Step in `SKILL.md`
- `templates/`: templates read right before generating a comment or report. Do not include them in the up-front prerequisite knowledge
- Source-of-truth conventions referenced across the repo are placed in `docs/`. Do not copy rule text under a skill
- If a quickref is provided, put only the minimal discipline and pointers to the source of truth in it, and define the sync responsibility in `documentation_update_criteria.md`
- Name the range to refer to (a section, a version, a diff) only when the range changes the judgment. Leave how to read to the agent: do not write whether to read a file in part or in full, when to re-read it, or that it is read for the first time
- Externalization must not remove responsibilities such as gates, evidence, verdicts, and stop criteria

The mere existence of a reference file does not guarantee that the agent reads it, so state in the relevant Step of `SKILL.md` which material to use and what to use it for.

## Skill language and output language

Since Issue #582, skills are written in English, and the artifacts an agent writes for people are written in the per-repository output language.

- **Skills are written in English**: skills in `.claude/skills/` and subagent definitions in `.claude/agents/` are written in English.
  The English text is the only source of truth; no Japanese copy is kept. When translating or rewriting, do not change procedures,
  decision criteria, verdict statuses, transitions, or commands, and do not loosen or tighten conditions for the sake of wording.
- **Output language**: Issue comments, Issue / PR titles and bodies, design documents, and the verdict `reason` / `evidence` /
  `suggestion` are written in `[output] language` of `.kaji/config.toml` (a BCP 47 language tag. Default `en`).
  For agent steps via the harness, it is passed through the context variable `output_language` and the `## Output language` section of the prompt.
  A manually started skill (such as `/kaji-pr-fix`) gets the effective value with `kaji config output-language`.
  For configuration details, see [configuration.md](../reference/configuration.md).
- **Reference to the rules document**: every skill that writes artifacts references
  [`.claude/skills/_shared/output-language.md`](../../.claude/skills/_shared/output-language.md)
  (how the output language is decided, how headings are written and read, the list of machine-matched tokens, and the mapping table between English heading names and existing Japanese headings).
  Inside a skill, write headings by their English names, and state at the top "write in the output language following `_shared/output-language.md`".
- **Do not translate machine-matched tokens**: strings matched by `grep` / `jq` / code and strings shared between skills
  (`<!-- kaji-verdict: ... -->`, `---VERDICT---` and status values, `<!-- kaji-follow-up-* -->`,
  `## Pre-Handoff Review`, `- **Route**:`, the 5 check-timing formats, `> **Worktree**:` / `> **Branch**:`,
  `type:*` labels, CHANGELOG headings, and so on) are written as-is regardless of the output language, and read as-is.
  The source of truth for the list is `_shared/output-language.md` § 4.
- **Places where Japanese may remain (allowlist)**: a skill may keep Japanese only in machine-matched tokens that are not translated,
  matching that reads existing Japanese that is not rewritten (old headings, `- **経路**:`, and so on), link targets (inside `](...)`;
  e.g. Japanese anchors of `.ja.md` files, `docs/adr/`, and `docs/rfc/`), the `ja` column of the mapping table in `_shared/output-language.md`,
  and the examples of the user's language in the vendored `show-and-grill`. The allowlist is kept in one place in
  `tests/test_skill_language.py` and specified by file and line string. The same test also checks that skills that write artifacts
  reference `_shared/output-language.md`.
- **Links to `docs/`**: relative links from skills to `docs/` are kept (checked by `make verify-docs`).

## SKILL.md format

```markdown
---
name: kaji-issue-review-code
description: "Run a code review and return a verdict"
---

# Issue Review Code

(Skill description and prompt body)

## Output format

Always output the verdict in the following format:

---VERDICT---
status: PASS
reason: |
  The code under review is consistent with the design document and meets the quality criteria.
evidence: |
  - Test coverage: 87% (target 80% or more)
  - ruff / mypy: no errors
  - All requirements of the design document are implemented
suggestion: |
---END_VERDICT---
```

### exec_script: deterministic skills without LLM relay

A deterministic skill that needs no LLM judgment (GitHub API polling, fixed algorithm computation, and so on) can,
by adding the `exec_script` field to its frontmatter, skip the agent spawn and choose the route where the harness
runs it directly as a subprocess `python -m <module>`.

> **For inline use, consider `exec:` in workflow.yaml**: when you want to declare an ad-hoc deterministic step
> (metrics collection / artifact dump / external CLI call) that is closed within that workflow without going through SKILL.md,
> you can write `exec:` in a workflow.yaml step without adding a skill file (Issue #205).
> As a rule of thumb, deterministic processing that is named, reusable, or worth documenting is an `exec_script` skill, and one-off inline
> processing is an `exec:` step. For a comparison of the two, see
> [`workflow-authoring.md` § exec-step (script step)](workflow-authoring.md).

```markdown
---
name: kaji-review-poll
description: codex auto-review polling
exec_script: kaji_harness.scripts.review_poll_entry
---
```

| Field | Type | Required | Description |
|-----------|-----|------|------|
| `exec_script` | str | Optional | Python module dotted path. Run as `python -m <value>` |

Current exec_script skills: `kaji-review-poll` (`kaji_harness.scripts.review_poll_entry`) and `kaji-issue-start`
(`kaji_harness.scripts.issue_start`. Issue #569). In both, the manual CLI (`kaji pr review-poll` /
`kaji issue start <issue_id>`) joins the same entry `main`.

**Constraints**:
- The value may only be dot-separated Python identifiers (`[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*`).
  A violation fails fast with `SkillFrontmatterError` at skill load (path traversal / shell metacharacters are
  blocked at the syntax stage).
- In a step that calls a skill with this set, the workflow YAML `agent` / `model` / `effort` are ignored
  (the harness emits a WARN). The step may omit `agent`.

**Input (injected by the harness as env)**:

| env variable | Description |
|----------|------|
| `KAJI_ISSUE_ID` | canonical issue id |
| `KAJI_ISSUE_REF` | Human-readable Issue reference |
| `KAJI_STEP_ID` | Running step id |
| `KAJI_WORKTREE_DIR` | Absolute path of the Issue worktree |
| `KAJI_BRANCH_NAME` | Issue branch name |
| `KAJI_PROVIDER_TYPE` | `github` |
| `KAJI_GIT_REMOTE` | git remote name (default `origin`) |
| `KAJI_DEFAULT_BRANCH` | default branch name |
| `KAJI_PR_ID` | Number of the open PR, as a numeric string. Injected only when it was decided ([which PR](../cli-guides/github-mode.md#213-which-pr-a-workflow-uses-kaji-issue-resolve-pr)) |
| `KAJI_PR_REF` | PR reference in `gh:<n>` form. Injected together with `KAJI_PR_ID` |
| `KAJI_TMP_DIR` | Attempt-specific temporary work directory (normalized absolute path. Issue #407). When it is set, `kaji issue` / `kaji pr` treat the call as part of a step and stop a `gh` that does not finish within 60 seconds ([details](../cli-guides/github-mode.md#36-gh--did-not-finish-within-60-seconds-and-was-stopped)) |
| `TMPDIR` / `TMP` / `TEMP` | Same value as `KAJI_TMP_DIR`. Steers standard temporary-file APIs to the same directory |

`KAJI_TMP_DIR` / `TMPDIR` / `TMP` / `TEMP` are set in the process environment of **all dispatch routes including agent steps**, not only `exec_script`
(headless / interactive terminal / `exec` / `exec_script`) (agent routes get only these 4 variables plus
`KAJI_VERDICT_CONTRACT`, which points to the verdict publication contract (Issue #568. See § Verdict output rules below). The other `KAJI_*` are for script-like routes only). The actual location is `tmp/kaji/<issue_id>/<NNNN>/` directly under the project root (a sequence number within the Issue. Issue #508),
and variables of the same name in the parent environment are overwritten. kaji-specific processing may reference `$KAJI_TMP_DIR` explicitly
(e.g. `git diff > "$KAJI_TMP_DIR/diff.txt"`). The runner itself only sets the environment variables and neither forbids nor forces a process's explicit
writes to `/tmp`. However, the skill procedures in this repo (`.claude/skills/`) do not write files under absolute `/tmp` paths
that do not contain the Issue number (because they collide with workflows of other Issues running at the same time. Issue #548).
A skill's temporary files are placed in the location resolved once with [`_shared/skill-tmp-resolve.md`](../../.claude/skills/_shared/skill-tmp-resolve.md), which runs [`kaji issue tmp-dir`](../cli-guides/issue-close.md#kaji-issue-tmp-dir)
(`KAJI_TMP_DIR` via the harness; `tmp/kaji/<issue_id>/manual-XXXXXX/` of the main checkout when started manually). The resolution does not persist across Bash calls, so each command
reuses the resolved absolute path instead of referencing `$KAJI_TMP_DIR` directly. The resolved path may contain spaces, so commands
wrap the whole path in double quotes, as in `"[skill_tmp_dir]/<file name>"`. The exception is paths that contain the Issue number
(the `git worktree add` target of `kaji-incident-review`. Placing it under `tmp/` of the main checkout makes it a nested worktree, and
the deletion in `kaji-issue-close` leaves a stale worktree registration), and `tests/test_skill_tmp_paths.py` checks
all of `.claude/skills/`. The runner does not delete the dirs it creates. The per-Issue `tmp/kaji/<issue_id>/` is deleted by `kaji-issue-close` after the Issue is closed
(via the harness, the close step's own attempt dir and its parent dir are kept). For details, see
[ARCHITECTURE.md](../ARCHITECTURE.md) § layout of run artifacts.

**Output contract**:
- Writing the verdict block to stdout is the script's responsibility (same shape as the existing `kaji_harness.scripts.codex_review_poll.emit_verdict()`).
- On the exec_script route, **comment fallback is not performed either** (Issue #449). The verdict's source of truth is only stdout and
  `KAJI_VERDICT_PATH`; a verdict left only in an Issue comment is not adopted.
- On the exec_script route, **the AI formatter fallback is not called** (to prevent fabrication + keep determinism).
  A missing delimiter fails loud with `VerdictNotFound`.
- After emitting the verdict, the script **always ends with `return 0`**. Business failures such as ABORT / RETRY are
  expressed by the verdict status and must not be expressed by `sys.exit(1)`.
- Catastrophic failures (a missing dependent CLI, import errors, and so on) may be raised. The harness treats them as ERROR
  via `ScriptExecutionError` (a non-zero exit always fails loud, regardless of whether stdout has a verdict).

## Verdict output rules

Every skill must leave the following verdict through **3 routes** when its work is done (Issue #220).

```
---VERDICT---
status: <PASS | RETRY | BACK | ABORT>
reason: |
  (Summarize the reason for the decision in 1-2 sentences)
evidence: |
  (Concrete information backing the decision: test results, review findings, diffs, and so on)
suggestion: |
  (Required for ABORT/BACK: proposal for the next action)
---END_VERDICT---
```

The order in which a skill writes to each route is as follows. This is a separate concept from the harness verdict resolution order described below.

1. **End of the work report Issue comment (fallback)**: append the `---VERDICT---` block above as-is to the end of the work report comment. Do not create a dedicated verdict comment; just add it to the end of the existing work report comment.
2. **stdout (compatibility fallback)**: output the same `---VERDICT---` block to stdout too.
3. **artifact `verdict.yaml` (primary / published last)**: an agent step publishes with `kaji verdict publish --status=<S> --reason=<R> --evidence=<E> [--suggestion=<G>]`, shown in the prompt's output requirements (Issue #568). The agent must not write `verdict_path` directly. Each value uses the `--field=value` form, with the body written as-is in a heredoc whose delimiter word is quoted (`<<'KAJI_VERDICT_EOF'`). The command determines the publish target and allowed statuses (the keys of `step.on`) from the contract `verdict-contract.json` that the runner writes per attempt (pointed to by env `KAJI_VERDICT_CONTRACT`), runs normalization (trimming leading/trailing whitespace, replacing YAML-forbidden control characters with `U+FFFD`) and validation (status, non-empty reason / evidence, non-empty suggestion for ABORT / BACK*), and publishes, atomically and without overwriting (a temporary file in the same directory + `os.link`), pure YAML (no `---VERDICT---` delimiter) that the existing parser reads back to the same values. exec_script still writes to env `KAJI_VERDICT_PATH` itself as before.

   | exit | Meaning | Agent response |
   |:---:|------|------|
   | 0 | Published (one stdout line `verdict published: step=... attempt=NNN status=... path=...`) | Finish |
   | 1 | Invalid input (status outside `on:`, empty reason / evidence, empty suggestion for ABORT / BACK*). `verdict.yaml` is not created | Read stderr, fix the values, and run again within the same attempt |
   | 2 | Situation error (`KAJI_VERDICT_CONTRACT` not set, contract missing / corrupt / inconsistent, a finished attempt that has `result.json`, `verdict.yaml` already exists = already published) | Do not run again. Report without hand-writing `verdict_path` |
   | 3 | I/O error (including file systems that cannot create hard links) or a serialization invariant violation. `verdict.yaml` has not been created | Same as above |

The harness resolves these 3 routes in the order **artifact → comment → stdout** (for details, see [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md) § Verdict decision mechanism). On the comment route of an agent step, comments whose body line 1 has a `kaji-verdict` marker pointing to another step are excluded from the candidates (Issue #449. Comments without a marker are candidates as before). exec / exec_script steps have no comment route. Publishing to `verdict_path` is the primary route; embedding the verdict only in the argument of `kaji issue comment --body` or in the input of another command is not judged unless it is also left in the artifact / the end of the work report comment / stdout. Posting the decision comment is best-effort. `kaji issue comment` tries posting once and only ends non-zero (exit 3) on failure; it has neither a delivery guarantee (in-CLI retry / persistent outbox) nor idempotency. Re-running after a stop between posting and publishing `verdict.yaml` can post the same report again. If a valid `verdict.yaml` is already published, the decision is settled by it, but when the artifact is absent and resolution falls to the comment fallback, a previous attempt's comment from the same second may be adopted, or a corrupt block in the latest comment may cause `VerdictParseError`. Posts are not merged or deduplicated (only the start report is deduped after matching in #569. For the rationale and the conditions for reconsideration, see [ADR 013](../adr/013-verdict-comment-publication.md)).
In the interactive terminal runner, the appearance of `verdict.yaml` is the completion trigger for the next step, so the agent finishes external side effects such as posting the Issue comment, and then publishes `verdict.yaml` last with `kaji verdict publish`. The success of `os.link` is the point at which publication is final; content in the middle of being written is never visible as a completion trigger. The runner still reads an existing hand-written `verdict.yaml` (exec_script output or artifacts from before the migration) as before.

Example of a published `verdict.yaml` (pure YAML):

```yaml
status: PASS
reason: |
  Consistent with the design document and meets the quality criteria
evidence: |
  ruff / mypy / pytest all pass
suggestion: |
```

**A missing verdict fails loud** (Issue #193 / #220): if the session ends with no artifact `verdict.yaml`, no block at the end of a work report comment from the current attempt onward, and no `---VERDICT---` delimiter in stdout at all, the harness does not fill the gap with the AI formatter and raises `VerdictNotFound` as a `HarnessError` (mapped to `EXIT_RUNTIME_ERROR (= 3)`). Conversely, when `verdict.yaml` "exists but is corrupt / missing required fields / has an invalid status", it also fails loud (no fallthrough to comment / stdout). Even when a restart is expected via `ScheduleWakeup` or the like, the skill is responsible for leaving the verdict through the 3 routes above at the point the main session ends.

> **Policy for phasing out the stdout route**: verdict output to stdout stays for now as a fallback for compatibility with skills not yet migrated and with existing stdout-based tests. After all skills have moved to writing `verdict.yaml`, phasing out the stdout route will be considered in a separate Issue.

### Choosing a verdict

| verdict | When to use |
|---------|---------|
| `PASS` | The goal is achieved and it is fine to proceed to the next step |
| `RETRY` | There is a problem that can be solved by re-running the same step |
| `BACK` | There is a problem that cannot be solved without fixing an earlier step |
| `ABORT` | There is a serious problem for which the whole workflow should stop |

**Constraints**:
- For `ABORT` / `BACK`, `suggestion` is required (empty string not allowed)
- `evidence` is required (empty string not allowed)
- `reason` is required (empty string not allowed)
- Only the 4 values above are valid for `status`

### Using YAML block scalars

`reason` / `evidence` / `suggestion` are always written as YAML literal block scalars (`|`), even when one line is enough
(Issue #536). Break the line after `|` and indent each line by the same 2 spaces. In a block scalar, `: `, `#`, quotes, `\`, and line breaks are
kept as content without escaping. A plain scalar (unquoted) raises `ScannerError` on `: `, and everything after ` #` is treated as a comment and
silently truncated; a double-quoted one (`"..."`) breaks on `"` / `\` in the value, and line breaks are folded into spaces.
Notes such as "required for ABORT / BACK" are written outside the block, not mixed into the YAML value. For an unneeded `suggestion`, leave the part after `suggestion: |` empty.

```
---VERDICT---
status: RETRY
reason: |
  3 tests are failing
evidence: |
  FAILED tests/test_workflow_parser.py::TestValidationErrors::test_empty_steps
  FAILED tests/test_cli_args.py::TestBuildClaudeArgs::test_basic_args
  FAILED tests/test_state_persistence.py::TestSessionState::test_load_or_create
suggestion: |
  Fix the failing tests before retrying.
  The workflow_parser error in particular appears to be a type-checking problem.
---END_VERDICT---
```

## Context variables injected by the harness

The following variables are injected automatically into the skill prompt.

| Variable | Type | Description |
|------|-----|------|
| `issue_id` | str | Normalized Issue ID (GitHub Issue number. e.g. `"153"`) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>`. e.g. `"#153"`) |
| `step_id` | str | Current step ID |
| `design_path` | str | Repository-relative path of the design document. `issue-<id>-<slug>.md` under `[paths].design_dir` (legacy default `draft/design` when unset) (Issue #397) |
| `verdict_path` | str | Absolute path of the `verdict.yaml` for this attempt (Issue #220). Agent steps do not write it directly; they publish with `kaji verdict publish` (Issue #568). On the exec_script route it is injected as env `KAJI_VERDICT_PATH`, and the script writes it itself |
| `step_timeout_seconds` | int | Step timeout (seconds) applied to this attempt. The resolved value (step → workflow → config) (Issue #421. Agent steps only) |
| `attempt_started_at_utc` | str | Attempt start time. ISO 8601 UTC (`2026-10-03T04:27:28Z`), sub-second part truncated (Issue #421) |
| `attempt_deadline_utc` | str | Hard deadline of this attempt. Same format, sub-second part truncated (on the conservative side, at or before the real deadline). Not extended (Issue #421) |
| `previous_verdict` | str | Summary of the previous step's verdict (resume steps, etc.) |
| `cycle_count` | int | Current cycle iteration (steps inside a cycle only) |
| `max_iterations` | int | Upper limit of cycle iterations (steps inside a cycle only) |
| `pr_requires_code_review` | str | `true` when the running workflow has a step with the skill `kaji-issue-review-code`, otherwise `false`. It depends only on the definition, so it is the same when you start with `--from`. When it is `false`, `kaji-i-pr` gives `--no-code-review` to `kaji issue create-pr` (Issue #800) |
| `output_language` | str | Output language. Effective value of `[output] language` (default `en`). Artifacts are written in this language (Issue #582. Agent steps only. § Skill language and output language) |

A skill does not hardcode the location of the design document as a fixed path; it references the injected `[design_path]` (you can also get only the directory with `kaji config design-dir`).

The prompt of an agent step also contains a `## Skill source` section right after the variables (Issue #728). It gives the absolute path of the skill directory in the checkout that started the step, and tells the agent to follow that copy even after it moves to `worktree_dir`. The path is the place that preflight checked, so it stays the same when the step sets `workdir` to a subdirectory or another repository. The `## Output language` section names `_shared/output-language.md` under the same path. A skill therefore does not need to say which copy of `_shared/` to read. The section also tells the agent to follow `_shared/principles.md`, the principles shared by every step, so a workflow skill does not need its own reference to it. Each of these two files is named only when it exists, so a repository that has only its own skills needs no `_shared/` (Issue #842). For the principle and the reason, see [Which version of kaji and the skills runs](../guides/git-worktree.md#which-version-of-kaji-and-the-skills-runs).

`previous_verdict` is injected into steps with `resume` set. It is not injected into steps that need independent evaluation, such as `review-code`. In fix skills, the detailed review content in Issue comments is the source of truth, and `previous_verdict` is treated as a supplementary summary.

## Execution deadline and pre-deadline checkpoint

The prompt of an agent step contains a `## Execution deadline` section and the 3 variables above (Issue #421). The hard deadline is not extended, and
if `verdict_path` is still unpublished when it is reached, the harness ends the session ([workflow-authoring.md](workflow-authoring.md)
§ Timeout and attempt deadline). Skills that do long-running processing follow these rules.

- Before starting long-running processing and at the boundaries of major phases, check the remaining time with `date -u +%Y-%m-%dT%H:%M:%SZ`, and
  wrap up leaving a reserve time R for commits, comments, and verdict publication. Not applied when the variables are absent (manual execution)
- Keep verdict-last even at a pre-deadline checkpoint: finish external side effects (commits, Issue comments) and then, last,
  publish to `verdict_path` with `kaji verdict publish`. Use only statuses included in the prompt's status candidates (the keys of `step.on`), and
  do not output a status that is not a candidate. Giving RETRY a meaning within the checkpoint procedure is up to the skill; the common prompt does not
  give RETRY a meaning (the RETRY transition target differs per step)
- When handing over to the next attempt with a self-RETRY, do not bypass the cycle limit (`max_iterations`). Do not falsify the
  status to avoid the limit. Repeated checkpoints without progress, or processing that will not fit in any attempt, are not made RETRY but
  are sent to human judgment (ABORT / BACK if caused by the design)
- Concrete example: `.claude/skills/kaji-issue-implement/SKILL.md` Step 1.5

## Using GitHub Issues

Skills use GitHub Issues as long-term memory.

```bash
# Comment the work result on the Issue
kaji issue comment <issue_id> --body "..."

# Update the Issue body (record the state)
kaji issue edit <issue_id> --body "..."
```

**Rule**: review skills (review-\*, verify-\*) record their results as comments on the Issue. Implementation skills comment a completion report.

### Put cross-skill contracts in the CLI / harness layer (ADR 008 decision 3)

A contract in which one skill's output is consumed mechanically by another skill (a producer / consumer contract)
is put **in the CLI / harness layer (code), not in SKILL.md prose**. A prose contract has producer and
consumer maintained separately with no mechanism to match them, so it breaks silently (a mismatch
raises no error, and zero detections behave as "nothing applicable").

- Bad example: the consumer expects via regex that "the producer will write `[x] Changes Requested / BACK` in its comment", but
  that wording does not exist in the producer template, so detection never works even once
  (root cause of Issue #261).
- Good example: the producer always adds `kaji issue comment --verdict-step/--verdict-status`, and
  the CLI embeds the marker line deterministically. The consumer references only that marker. The contract's
  source of truth is in the CLI code (with vocabulary validation), and it is hard to break even with skill customization in downstream repos.
  Guidance for applying the BREAKING change can also be explained entirely as "add / replace one call line".

For detailed operation, see [`shared_skill_rules.md`](shared_skill_rules.md) § Verdict marker contract.

## Writing review skills

State what to check and the criteria for the verdict. Do not add a preamble that only stresses a critical attitude, such as one that starts with `CRITICAL`.

For design and code reviews, the source of truth for what counts as `Must Fix` is
[`.claude/skills/_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md) § 2.
It applies only to the six design and code review, fix, and verify skills listed in its § 1.

## Writing skills that work both manually and via the harness

Skills targeted by a workflow are designed to **work in both** harness-driven runs and manual slash commands.

### Input section

Use an `## Input` section instead of `## Arguments`, and describe both input sources.

```markdown
## Input

In a workflow, use the context variables `issue_id` and `issue_ref`. In a manual run, `issue_id` is the first argument of
`$ARGUMENTS`, and `issue_ref` is `#<issue_id>`.
```

**Priority**: context variables > `$ARGUMENTS`. When the harness injects the variables, use them; in manual execution, get the values from `$ARGUMENTS` as before.

**`$<digit>` forbidden**: when a skill is started manually with arguments, Claude Code replaces `$0`, `$1`, and so on in the SKILL.md body with the argument values (code blocks included). If you write awk's `$1` / `$0` or a shell positional parameter in the body, the command breaks in manual execution. In `.claude/skills/**/*.md`, do not write a sequence where a digit directly follows `$`; replace it with equivalent forms such as `cut`, `grep -m 1`, or `while IFS= read -r`. The same applies to explanatory text. `tests/test_skill_placeholders.py` detects any that slip in.

### Manual-only skills

Skills that handle phases before a workflow starts, like `kaji-issue-create`, are not targets of harness-driven runs. They add verdict output, but keep the existing `$ARGUMENTS` for input.
`kaji-issue-start` runs as the workflow's `start` step via exec_script (using `KAJI_ISSUE_ID`), and when run manually it passes
the `issue_id` from `$ARGUMENTS` to `kaji issue start` (Issue #569).

### Getting review results in fix skills

`kaji-issue-fix-ready`, `kaji-issue-fix-design`, and `kaji-issue-fix-code` get the verdict they use as input with `kaji issue read-verdicts`, whether via the harness or run manually. They do not search the Issue comments themselves. On any exit code other than 0, the skill returns `ABORT`. `previous_verdict` is only supplementary information, and it is passed only to workflow steps with `resume`.

```bash
# kaji-issue-fix-ready
kaji issue read-verdicts [issue_id] --for fix-ready

# kaji-issue-fix-code
kaji issue read-verdicts [issue_id] --for fix-code

# kaji-issue-fix-design
kaji issue read-verdicts [issue_id] --for fix-design
```

For which verdict is selected and what the exit codes mean, see [`shared_skill_rules.md`](shared_skill_rules.md) § Verdict marker contract.

## Related documents

- [Workflow authoring manual](workflow-authoring.md)
- [Test conventions](testing-convention.md)
- [Architecture](../ARCHITECTURE.md)

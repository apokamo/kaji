---
name: kaji-onboard
description: After kaji init, survey an existing repository and propose the smallest AGENTS.md lines that let kaji skills find its develop / test / commit / worktree procedures, with sources and diffs. Writes only the changes the user approves, and changes nothing when the procedures already resolve.
---

# kaji onboard

Makes the development procedures of an existing repository readable for kaji skills without
rewriting its rules. kaji skills find procedures with the rules of
[project-procedures.md](../_shared/project-procedures.md): four categories (`develop`, `test`,
`commit`, `worktree`) read from the entry document (`AGENTS.md`, or `CLAUDE.md` when there is no
`AGENTS.md`). This skill finds what the repository already does (Makefile, `package.json`,
`pyproject.toml`, CI, existing documents) and proposes only the missing lines, each with its source
and a diff.

Write human-readable output (the report, the questions) in the output language: follow
[output-language.md](../_shared/output-language.md).

## When to use

- Started by hand in the root of a repository after `kaji init`, usually because the kaji install
  guide (INSTALL.md of kaji) or the `agents-md` line of `kaji doctor` recommends it. It is not a
  workflow step.
- Only when the procedures cannot be read from the entry document. When they can, the skill ends
  with `No changes.` (step 4).

Background for the install: [Adopting kaji in an existing GitHub repository](../../../docs/guides/adopting-kaji.md).

## Absolute rules

- Before approval, write nothing. Write only the changes the user approved. If the user declines
  everything, change nothing.
- Never invent a procedure. Every proposed line has a source in the repository (`file:line`) or an
  answer of the user.
- Do not choose for the user when sources disagree.
- Never commit or push. The user reviews and commits the changes later (INSTALL.md of kaji, step
  "Review and commit the changes").
- Never change build or quality gate settings: Makefile, CI files (`.github/workflows/` and
  similar), `package.json`, `pyproject.toml`, linter or test runner configuration.
- Never change custom skills (skills in `.claude/skills/` that `.kaji/manifest.json` does not
  record) or anything under `.kaji/`.
- Never create a new document that duplicates an existing one (a new CONTRIBUTING, a new testing
  guide, ...). Link to the existing section instead of copying its text.

## Procedure

### 1. Preconditions

Run from the root of the git repository. If `.kaji/config.toml` does not exist, write nothing:
tell the user to install and initialize kaji first (`uv tool install kaji`, then
`kaji init --profile <profile>`), and end.

### 2. Survey (read-only)

Read, and write nothing:

- The entry document: `AGENTS.md`, or `CLAUDE.md` when there is no `AGENTS.md`, and the relative
  links on its procedure lines
- `README`, `CONTRIBUTING`, and development documents under `docs/`
- Makefile targets, the `scripts` of `package.json`, the tool settings of `pyproject.toml`
- The commands that CI runs (`.github/workflows/*.yml` and similar)
- Custom skills: directories under `.claude/skills/` that `.kaji/manifest.json` does not record

Record the source of every command you find as `file:line`.

### 3. Classify the four categories

Judge `develop`, `test`, `commit`, and `worktree` with the rules of
[project-procedures.md](../_shared/project-procedures.md) ("Where to look" and the "Satisfied
when" column). `test` and `commit` need an executable command; for `commit`, a command run as the
gate before committing. Give every category one state:

| State | Meaning | Action |
|---|---|---|
| `resolved` | The entry document already gives it | Change nothing |
| `proposable` | Not resolved, but existing commands support one answer (for example CI and the Makefile both run `make test`) | Propose a line |
| `unknown` | No command or statement supports an answer | Ask the user |
| `conflict` | Sources disagree (for example CI runs `npm test`, CONTRIBUTING says `yarn test`) | Show both sources and ask the user to choose |

### 4. End without changes when nothing is missing

If `test` and `commit` are `resolved` and there is no `conflict`, report `No changes.` with the
table of step 9 and end. This check comes first on every run, so running the skill again never
proposes lines that are already there.

### 5. Ask about `unknown` and `conflict`

For an `unknown` category, ask the user. Never invent a procedure; without an answer, the category
is not written.

For a `conflict`, show both sources and let the user choose. Do not choose for the user. Without a
choice, the category is not written.

### 6. Propose

For each category to change, show:

- The smallest lines to add. Prefer a relative link to the existing section over copying its text.
- The source of each line (`file:line`, or "answer of the user").
- A unified diff of the target file.

Where to write:

- `AGENTS.md` exists: add only the missing lines to its existing procedure section. Do not add a
  second section with the same purpose.
- No `AGENTS.md`, but `CLAUDE.md` exists: propose a short new `AGENTS.md` that has only the
  category lines and links to the matching sections of `CLAUDE.md`. Do not move or copy the content
  of `CLAUDE.md`; kaji reads `AGENTS.md` first, so the lines must link to `CLAUDE.md` where the
  procedures are. A line in `CLAUDE.md` that points to `AGENTS.md` is a separate, optional proposal.
- Neither exists: propose a short new `AGENTS.md` with only the category lines.

Write the lines in the language of the existing entry document; a new `AGENTS.md` is in English.

### 7. Approve and write

Ask for approval of each proposal. Write only the changes the user approved. A declined category is
not written. If the user declines everything, change nothing.

Before writing, check that the target file has not changed since you showed the proposal. If it
changed, do not write: survey again from step 2.

### 8. Check again

Classify the four categories again, run `kaji doctor`, and keep its output for the report.

### 9. Report

Report a table of every category (state, source, proposal, and whether it was approved), then
always these three items:

1. **Final state of the required procedures**: `test` and `commit`, each `resolved` or
   `unresolved`, with the source.
2. **Changed files**: the files written with approval in this run, or "none".
3. When `test` or `commit` is `unresolved`: say that the user must not go on, so do not commit,
   create an Issue, or start the first `kaji run`, and how to resume (add a line for the category
   to `AGENTS.md`, or run this skill again, until both resolve).

An optional category (`develop` / `worktree`) that is not defined is reported as `not defined` and
is never a reason to stop.

Example of a run on a repository that is already set up:

```text
| Category | State    | Source                               | Proposal |
| develop  | resolved | AGENTS.md#development                | none     |
| test     | resolved | AGENTS.md#development -> Makefile:12 | none     |
| commit   | resolved | AGENTS.md#development                | none     |
| worktree | resolved | AGENTS.md#development                | none     |
No changes.
Final state of the required procedures: test resolved, commit resolved
Changed files: none
```

# AI Documentation Management Policy

Language: English | [日本語](ai-docs-management.ja.md)

## Overview

Docs-as-Code operating rules for kaji. Documentation is managed in the same
repository as code and goes through the same review process.

## Principles

### 1. Documentation is part of the code

- Manage Markdown under `docs/`
- Include documentation updates caused by code changes in the same PR
- Check documentation impact in each phase and finalize it in `/kaji-issue-review-code`

### 2. Progressive disclosure

- Keep documents small
- If they grow, structure and split them
- Do not write information that can be inferred from code

### 3. Deleting is harder than adding

- Decide whether a new addition is truly necessary
- Actively delete and slim down unnecessary information
- Do not write concrete code in documentation; point to the real code instead

## Documentation structure

Documentation is categorized based on the
[Diataxis framework](https://diataxis.fr/). The source of truth for category to
directory mapping is [docs/README.md](../README.md) (documentation index). This
document does not duplicate that table.

## Workflow integration

The primary source for deciding whether documentation updates are needed is
[documentation_update_criteria.md](../dev/documentation_update_criteria.md).
This section describes how that decision is integrated into workflows.

### dev

Documentation consistency is protected by three lines of defense:

1. **Design document table**: include an "Affected documentation" table in the
   design document and make the expected scope explicit
2. **Impact check during implementation**: check again against the actual diff, and
   write the documents that the design decided on
3. **`/kaji-issue-review-code`**: compare the documents with the table and the change,
   and send work back if anything is missing or contradicts the change

### docs

1. Update documentation with `/kaji-i-doc-update`
2. Review consistency with `/kaji-i-doc-review`
3. Run link checks and completion-condition verification with `/kaji-i-doc-final-check`

## Design document lifecycle

| Phase | Location | Description |
|-------|----------|-------------|
| In progress | `<design_dir>/issue-XXX-*.md` (default `draft/design`; set via `[paths].design_dir`) | In the worktree; committed |
| After the merge | The same path on the default branch | `kaji issue prepare-pr` writes the path in the NOTE block of the issue body before the PR is created |
| Permanent documents | `docs/adr/` or `docs/dev/` | Written during implementation as independent documents (ADR / general guide), only when the design decided that one is needed |

# Procedure for keeping a design document permanently (promotion)

A shared procedure referenced from `kaji-i-dev-final-check`.
Among the design documents in `[design_dir]/`, those worth keeping permanently as architecture decisions or general
guidelines are promoted to `docs/adr/` or `docs/dev/`.

Write the promoted document and the note added to the design document in the output language: follow
[_shared/output-language.md](output-language.md).

## Preconditions

- `[design_dir]/issue-[issue_id]-*.md` exists
- The content of the design document matches "When to promote" below

## When to promote

| Condition | Promote to |
|-----------|------------|
| Technology choices and policy decisions about the architecture | As an ADR in `docs/adr/NNNN-title.md` |
| General development guidelines / workflow conventions | As a guide in `docs/dev/xxx.md` |
| Anything else | No promotion needed (archiving in the Issue body is enough) |

> Promotion is optional. Not every design document is a promotion target. If it does not apply, skip it and end with
> only the archiving in the Issue body that `kaji-i-dev-final-check` does.

## Promotion procedure

### 1. Decide whether to promote

Check whether the content of the design document matches the table in "When to promote". If unsure, decide that no
promotion is needed and stop at archiving in the Issue body.

### 2. Create the target file

| Promote to | Path to create | Naming convention |
|------------|----------------|-------------------|
| ADR | `docs/adr/NNNN-title.md` | `NNNN` is the next number after the existing ADRs (4 digits, zero-padded); `title` is lowercase English kebab-case |
| Development guide | `docs/dev/xxx.md` | `xxx` is lowercase English snake_case. Match the naming habits of existing files |

### 3. Convert the content

Do not copy `[design_dir]/issue-[issue_id]-*.md` as is; rewrite it as an independent, permanent document:

- Remove Issue-specific context (direct references to Issue numbers, worktree paths, relative links from
  `[design_dir]/`, and so on)
- Summarize temporary discussion from design time, such as "Background" and "OB/EB", and keep only the decisions
- Rewrite references as paths under `docs/` (avoid relative paths starting with `../../`)

### 4. Reference from the design document

At the top of the original `[design_dir]/issue-[issue_id]-*.md` (right after the Summary section), add a link to the
promoted document. This lets readers find the permanent version even after `kaji-i-dev-final-check` archives the design in
the Issue body.

Example:
```markdown
> This design has been promoted to `docs/adr/0012-xxx.md`. See it for the latest decisions.
```

### 5. Commit

Put the promoted document and the update to the design document in one commit:

```bash
git add docs/adr/NNNN-title.md [design_dir]/issue-[issue_id]-*.md
git commit -m "docs: promote design to docs/adr/NNNN-title for [issue_ref]"
```

When promoting to `docs/dev/`, likewise use `docs: promote design to docs/dev/xxx for [issue_ref]`.

## Notes

- The promoted document is not a copy of the draft design document; make it **independent content as a permanent
  document**
- Do not include temporary information such as Issue numbers or worktree paths in the promoted document
- Leave `[design_dir]/issue-[issue_id]-*.md` as is (it disappears naturally when the worktree is deleted)
- To avoid ADR number collisions, check the largest existing number with `ls docs/adr/` before numbering

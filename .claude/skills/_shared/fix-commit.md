# Committing a fix (shared procedure)

How a skill that fixes review findings keeps other changes in the worktree apart from its fix, passes the gate, and commits.
Used by `kaji-issue-fix-code` and `kaji-pr-fix`. The skills point to the sections here and do not copy them.
How to find the `commit` procedure of the repository: [project-procedures.md](project-procedures.md).

## 1. Check the changes that are already there

Before you change any file:

```bash
git -C [worktree_dir] status --porcelain --untracked-files=all
```

| Listed file | Handling |
|-------------|----------|
| Changed for the `Agree` rows of this fix (for example, an interrupted earlier fix) | Continue from it, and include it in the commit |
| Any other change, or one you cannot tell, in a file you are not going to fix | Leave the file and its staged state as they are, and keep it out of the commit |
| Any other change, or one you cannot tell, in a file you are going to fix | Stop before changing that file: do not commit, and return `ABORT`. In the `suggestion`, name the file and say to commit or move the existing change, then run the skill again |

When it turns out during the fix that another file must change, check it against this list before changing it.

## 2. Pass condition of the gate

**Do not commit until all criteria are met**. If something fails, fix the cause and run it again.

- If a non-destructive format check of the gate FAILs on formatting differences, format with the formatter
  that the repository's procedures name, include the resulting diff in the commit, and check again.
- How the baseline artifact changes the gate and the tests:
  [project-procedures.md § Baseline artifact](project-procedures.md#baseline-artifact).
  When a comparison is needed, it must report 0 regressions.
- A missing artifact means a workflow without a baseline step only when you can confirm that; otherwise the baseline
  is missing. A missing or stale baseline is a failed gate, not a pass
  (stale: [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md)).

## 3. Commit only the files of the fix

```bash
cd [worktree_dir] && git --literal-pathspecs add -- <fix-files> && git --literal-pathspecs commit -m "<message>" -- <fix-files>
```

`<message>` is the message that the skill gives. `<fix-files>` are the files changed for the `Agree` rows, including
formatted, added and deleted files, and both paths of a rename. Leave out the files that § 1 keeps out of the commit, even if
the formatter changed them. `git add` fails on a path that `git rm` or `git mv` already removed; leave such a path out of
`git add` only.

Quote each path for the shell, and keep `--literal-pathspecs`: otherwise a name such as `[id].tsx` also matches `i.tsx`, and
the staged state of that file is lost.

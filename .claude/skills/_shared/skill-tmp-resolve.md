# Resolving the temporary directory for skills (shared procedure)

Resolves where to put temporary files when a skill's procedure uses them (a file for editing the Issue body, a
follow-up body, measurement results, and so on). Fixed names directly under the host-shared `/tmp` are not used,
because they collide with the workflow of another Issue running at the same time (Issue #548).

| How it is started | Resolved to |
|-------------------|-------------|
| Through the harness (`KAJI_TMP_DIR` is set) | The physical path of `KAJI_TMP_DIR`, which the runner creates per attempt |
| Started by hand (`KAJI_TMP_DIR` is not set) | `tmp/kaji/[issue_id]/manual-XXXXXX/` in the default branch checkout (newly created each time) |

Source of truth: [`docs/dev/skill-authoring.md`](../../../docs/dev/skill-authoring.md) § `KAJI_TMP_DIR`

## Procedure

Right before the first step that uses a temporary file, replace `[issue_id]` and run the block **only once**.
Use an existing directory inside the repo (a worktree or the main checkout) as the cwd.

```sh
# kaji-skill-tmp-resolve
kaji issue tmp-dir [issue_id]
```

Started by hand, the command selects the default branch checkout with the same conditions as `kaji close`
([`docs/cli-guides/issue-close.md`](../../../docs/cli-guides/issue-close.md)), and creates nothing if it is ambiguous.
Through the harness, it does not select a checkout.

Record the single line of standard output (an absolute path) as `[skill_tmp_dir]`. In later commands, embed the actual
value in the form `"[skill_tmp_dir]/<file name>"`, with the whole path in double quotes.

## Usage rules

- **Resolve once and reuse it**: Claude Code's Bash loses shell state on every call. The manual path creates a new
  directory on every run, so do not rerun the block, and do not refer to `$KAJI_TMP_DIR` directly in each command
- **Quote the whole path**: the resolved path contains the absolute path of the checkout, so it may contain spaces.
  In command arguments and redirect targets, wrap it in double quotes like `"[skill_tmp_dir]/issue-body.md"` and pass it
  as one word. Without quotes, the shell splits it at spaces and creates or truncates unintended files. If the resolved
  path contains `"` `$` `` ` `` `\`, these are expanded even inside double quotes, so stop without going on to later
  commands
- **Stop on failure**: if the exit code is non-zero or the standard output is empty, do not go on to later commands that
  use temporary files (fetching or editing the Issue body, creating a follow-up, and so on); stop under that skill's
  failure rules. Do not fall back to a shared place such as `/tmp` (the collisions would come back)
- **No need to delete it yourself**: the directories of both paths are under `<main checkout>/tmp/kaji/[issue_id]/`,
  and `kaji close finish` (run by `/kaji-issue-close`) deletes them after the Issue is closed. `tmp/kaji/` is hidden from git by
  `.gitignore` (content `*`)
- `manual-XXXXXX` from a manual start does not match the runner's numbering rule `^[0-9]{4,6}$`, so it does not
  interfere with the runner's sequence numbers
- Do not write files under an absolute `/tmp` path that does not contain the Issue number in a skill's procedure.
  `tests/test_skill_tmp_paths.py` checks the whole `.claude/skills/`

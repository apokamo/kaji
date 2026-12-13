# Resolving the worktree path (shared procedure)

## Procedure

1. **Get the worktree information from the Issue body**:
   ```bash
   kaji issue view [issue_id] --json body -q '.body'
   ```

2. **Extract the relative path of the worktree**:
   - In the form `> **Worktree**: \`../kaji-[prefix]-[issue_id]\``

3. **Convert it to an absolute path**:
   ```bash
   MAIN_REPO=$(git rev-parse --show-toplevel)
   WORKTREE_PATH=$(realpath "$MAIN_REPO/../kaji-[prefix]-[issue_id]")
   ```

4. **Check that it exists**:
   - If it does not exist, tell the user to run `/kaji-issue-start [issue_id]` and stop

## Notes

- In Claude Code, the Bash cwd is reset every time
- Run every Bash command as `cd [absolute-path] && command`
- Use absolute paths with the Read/Edit/Write tools

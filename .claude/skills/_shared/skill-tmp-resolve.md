# Resolving the temporary directory for skills (shared procedure)

Resolves where to put temporary files when a skill's procedure uses them (a file for editing the Issue body, a
follow-up body, measurement results, and so on). Fixed names directly under the host-shared `/tmp` are not used,
because they collide with the workflow of another Issue running at the same time (Issue #548).

| How it is started | Resolved to |
|-------------------|-------------|
| Through the harness (`KAJI_TMP_DIR` is set) | The physical path of `KAJI_TMP_DIR`, which the runner creates per attempt |
| Started by hand (`KAJI_TMP_DIR` is not set) | `tmp/kaji/[issue_id]/manual-XXXXXX/` in the default branch checkout (newly created each time with `mktemp -d`) |

Source of truth: [`docs/dev/skill-authoring.md`](../../../docs/dev/skill-authoring.md) § `KAJI_TMP_DIR`

## Procedure

Right before the first step that uses a temporary file, replace the placeholders at the top of the block with actual
values and run it **only once**.
Use an existing directory inside the repo (a worktree or the main checkout) as the cwd. The body runs in POSIX sh
(works with both GNU and BSD; it does not use `realpath` / `readlink -f` / `mktemp --tmpdir`).

- Replace `[issue_id]` inside the single quotes. For `[default_branch]`, put the actual value as a single line, as is,
  on the line inside the quoted here-document, without escaping it (do not escape `'` and the like). If the value
  contains even one ASCII control character (0x00–0x1F and 0x7F, including NUL, LF, and CR) or `:` (including when the
  only such character is a trailing LF), put the single character `:` instead of the whole value.
  A valid ref name contains neither control characters nor `:` (git-check-ref-format(1)), and `:` does not pass
  `git check-ref-format`, so on the manual path this value is treated as an invalid name. The here-document terminator
  `KAJI:DEFAULT_BRANCH:EOF` contains `:`, so it never equals the value line after replacement (a value without `:`, or
  the single character `:`)
- Make this judgement on the bytes before the value enters the shell (the shell cannot keep NUL, and what remains after
  dropping NUL can become a valid name; for example `ma`+NUL+`in` → `main`). When you get the value from
  `kaji config default-branch` by hand, check the output while it is still in the pipe with the following, and put `:`
  if either holds (checking after capturing it with `$(...)` does not work, because NUL is already lost).
  Values from other sources, such as the value the harness passes, are judged by the same criterion (whether the bytes
  contain a control character or `:`)
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` is not 0 (a control character
    other than LF, or `:`)
  - `kaji config default-branch | wc -l` is not 1 (there is an LF besides the trailing LF the CLI adds)
- The manual path selects the default branch checkout with the same selection conditions as kaji-issue-close Step 2 /
  Step 5.6: a name that passes `git check-ref-format "refs/heads/<name>"`; exactly one checkout in
  `git worktree list --porcelain -z` has `branch refs/heads/<name>`; its registration is not prunable; its path
  (before and after resolution) is absolute and contains no newline or `'`; it is the top level of a worktree of the
  same repository as the cwd; and it has that branch checked out.
  If these are not met, exit non-zero without creating a temporary directory. Requirements: Git 2.36 or later
  (`git worktree list -z`) and `tr`
- Through the harness (`KAJI_TMP_DIR` is set), the main checkout is not selected and the default branch name is not
  validated

```sh
# kaji-skill-tmp-resolve
NL='
'
# Put the default branch name as a single line, as is, on the value line of the next here-document (do not escape it.
# If the value contains a control character (including NUL, LF, and CR) or :, put : instead of the whole value. Judge
# on the bytes before the value enters the shell).
# The here-document terminator KAJI:DEFAULT_BRANCH:EOF contains :, so it never equals the value line after replacement
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
DEFAULT_BRANCH=$DEFAULT_BRANCH ISSUE_ID='[issue_id]' sh -s <<'KAJI_SKILL_TMP_EOF'
set -eu
# >>> kaji-select-main (identical text in kaji-issue-close Step 5.6 and _shared/skill-tmp-resolve.md)
# Select exactly one checkout of the default branch. The selection conditions are the same as kaji-issue-close Step 2.
# On success, put the physical path in KAJI_MAIN and return 0; on failure, put the reason in KAJI_REASON and return 1
km_nl='
'
kaji_list_pass() { # KM_LF = what an LF in a path is mapped to ('\001' or '\002')
  # Map the NUL-separated list to one record per line. Receive git's exit status in the last record kaji-list-exit
  { git worktree list --porcelain -z 2>/dev/null; printf 'kaji-list-exit %s\000' "$?"; } \
    | LC_ALL=C tr '\000\n' "\\n$KM_LF" \
    | {
      kl_exit=''; kl_count=0; kl_pruned=0; kl_cand=''; kl_wt=''; kl_seen=0; kl_main=0; kl_prune=0
      while IFS= read -r kl_rec || [ -n "$kl_rec" ]; do
        case $kl_rec in
          'worktree '* | 'kaji-list-exit '*)
            # Count the previous worktree (prunable comes after branch)
            if [ "$kl_main" = 1 ]; then
              kl_count=$((kl_count + 1)); kl_cand=$kl_wt
              if [ "$kl_prune" = 1 ]; then kl_pruned=1; fi
            fi
            kl_main=0; kl_prune=0
            case $kl_rec in
              'worktree '*) kl_seen=1; kl_wt=${kl_rec#worktree } ;;
              *) kl_exit=${kl_rec#kaji-list-exit } ;;
            esac ;;
          "branch refs/heads/$DEFAULT_BRANCH") if [ "$kl_seen" = 1 ]; then kl_main=1; fi ;;
          prunable | 'prunable '*) kl_prune=1 ;;
        esac
      done
      printf '%s\n%s\n%s\n%s.' "$kl_exit" "$kl_count" "$kl_pruned" "$kl_cand"
    }
}
kaji_phys() { # get the physical path of km_in into KAJI_PHYS (a sentinel keeps $(...) from dropping trailing newlines)
  KAJI_PHYS=$(CDPATH= cd -P -- "$km_in" 2>/dev/null && pwd -P && printf .) || return 1
  KAJI_PHYS=${KAJI_PHYS%.}; KAJI_PHYS=${KAJI_PHYS%"$km_nl"}
}
kaji_git_dir() { # get the physical path of git -C "$km_in" rev-parse --path-format=absolute "$km_opt" into KAJI_PHYS
  km_gp=$(git -C "$km_in" rev-parse --path-format=absolute "$km_opt" 2>/dev/null && printf .) || return 1
  km_gp=${km_gp%.}; km_gp=${km_gp%"$km_nl"}
  km_in=$km_gp; kaji_phys
}
kaji_select_main() {
  KAJI_MAIN=''; KAJI_REASON=''
  if ! git check-ref-format "refs/heads/$DEFAULT_BRANCH" >/dev/null 2>&1; then
    KAJI_REASON="invalid default branch name: $DEFAULT_BRANCH"; return 1
  fi
  # Read the list twice, changing only what an LF in a path maps to (\001 the first time, \002 the second). Bytes already there
  # are the same in both, so if the results differ by even one byte, the candidate path contains a newline (or the list changed meanwhile)
  km_a=$(KM_LF='\001'; kaji_list_pass) || km_a=''
  km_b=$(KM_LF='\002'; kaji_list_pass) || km_b=''
  case $km_a in
    *.) ;;
    *) KAJI_REASON='cannot read the result of git worktree list'; return 1 ;;
  esac
  km_r=${km_a%.}
  km_exit=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_count=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_pruned=${km_r%%"$km_nl"*}; km_cand=${km_r#*"$km_nl"}
  if [ "$km_exit" != 0 ]; then
    KAJI_REASON="git worktree list failed (exit ${km_exit:-unknown})"; return 1
  fi
  case $km_count in
    1) ;;
    0) KAJI_REASON="no checkout of $DEFAULT_BRANCH found"; return 1 ;;
    *) KAJI_REASON="several checkouts of $DEFAULT_BRANCH"; return 1 ;;
  esac
  if [ "$km_pruned" != 0 ]; then
    KAJI_REASON='the main checkout registration is prunable (stale)'; return 1
  fi
  if [ "$km_a" != "$km_b" ]; then
    KAJI_REASON='main checkout path contains a newline (or the list changed while being read)'; return 1
  fi
  case $km_cand in
    *"'"* | *"$km_nl"*) KAJI_REASON="main checkout path contains '"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='main checkout path is not absolute'; return 1 ;;
  esac
  # cd -P resolves the candidate itself, so the resolved path points to the same dir as the candidate
  km_in=$km_cand; kaji_phys || { KAJI_REASON='cannot resolve main checkout'; return 1; }
  km_main=$KAJI_PHYS
  case $km_main in
    *"'"* | *"$km_nl"*) KAJI_REASON="resolved main checkout path contains a newline or '"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='resolved main checkout path is not absolute'; return 1 ;;
  esac
  # The chosen checkout is the top of a worktree of the same repository as the working dir, with the default branch checked out
  km_in=.; km_opt=--git-common-dir; kaji_git_dir || { KAJI_REASON='cannot determine the repository of the working dir'; return 1; }
  km_start=$KAJI_PHYS
  km_in=$km_main; km_opt=--git-common-dir
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_start" ]; then
    KAJI_REASON='main checkout belongs to a different repository than the working dir'; return 1
  fi
  km_in=$km_main; km_opt=--show-toplevel
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_main" ]; then
    KAJI_REASON='main checkout is not the top of a worktree'; return 1
  fi
  if [ "$(git -C "$km_main" symbolic-ref -q HEAD 2>/dev/null)" != "refs/heads/$DEFAULT_BRANCH" ]; then
    KAJI_REASON='main checkout does not have the default branch checked out'; return 1
  fi
  KAJI_MAIN=$km_main
}
# <<< kaji-select-main
if [ -n "${KAJI_TMP_DIR:-}" ]; then
  # In the bare `cd ... && pwd` form, set -e does not catch a failure on the left side of the AND list, so exit 1 explicitly
  RESOLVED=$(CDPATH= cd -P -- "$KAJI_TMP_DIR" && pwd -P) || {
    echo "skill-tmp-resolve: cannot resolve KAJI_TMP_DIR: $KAJI_TMP_DIR" >&2; exit 1
  }
  [ -n "$RESOLVED" ] || { echo "skill-tmp-resolve: KAJI_TMP_DIR resolved to an empty path" >&2; exit 1; }
  printf '%s\n' "$RESOLVED"
  exit 0   # No fallback to the manual path (and no main checkout selection or default branch name validation)
fi
case $ISSUE_ID in
  '' | *[!0123456789]*) echo "skill-tmp-resolve: issue_id is not a number: $ISSUE_ID" >&2; exit 1 ;;
esac
# Validate the default branch name and identify exactly one checkout of it (same selection conditions as kaji-issue-close Step 2 / Step 5.6; supports a bare layout)
kaji_select_main || { echo "skill-tmp-resolve: $KAJI_REASON" >&2; exit 1; }
MAIN=$KAJI_MAIN
mkdir -p "$MAIN/tmp/kaji/$ISSUE_ID"
[ -e "$MAIN/tmp/kaji/.gitignore" ] || printf '*\n' > "$MAIN/tmp/kaji/.gitignore"
mktemp -d "$MAIN/tmp/kaji/$ISSUE_ID/manual-XXXXXX"
KAJI_SKILL_TMP_EOF
```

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
  and Step 5.6 of `/kaji-issue-close` collects them after the Issue is closed. `tmp/kaji/` is hidden from git by
  `.gitignore` (content `*`)
- `manual-XXXXXX` from a manual start does not match the runner's numbering rule `^[0-9]{4,6}$`, so it does not
  interfere with the runner's sequence numbers
- Do not write files under an absolute `/tmp` path that does not contain the Issue number in a skill's procedure.
  `tests/test_skill_tmp_paths.py` checks the whole `.claude/skills/`

# Changelog

All notable changes to kaji are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **A step whose `workdir` is a subdirectory or another repository gets the right place
  of the skill files** (#841). `kaji validate` and the check before a run looked for the
  skills under the project root, but the prompt named `<workdir>/<skill_dir>`, so the
  agent could stop at the first step because the files were not there. The prompt now
  names `<project root>/<skill_dir>`, the place that was checked. The agent still starts
  in `workdir`. Two things change:
  - When `workdir` is another checkout with its own skills, the prompt names the skills
    of the project root, not the ones in `workdir`.
  - The prompt names `_shared/output-language.md` by its absolute path, also for a
    workflow without `workdir`.
- **The prompt no longer tells the agent to follow shared files that do not exist**
  (#842). In a repository that has only its own skills, without `<skill_dir>/_shared/`,
  the prompt still named `_shared/principles.md` and `_shared/output-language.md`, and
  agents reported the missing files in their results. Each file is now named only when
  it exists. The output language is still given, and a missing `_shared/` is not an error.
- **`kaji validate --project-root` checks the skills in the same place as `kaji run`**
  (#843). With a directory below the one that holds `.kaji/config.toml`, the config was
  read from the parent but the skills were looked up under the given directory, so a
  workflow that runs could fail validation, and one that cannot run could pass.
  `--project-root` is now the starting directory for config discovery, like
  `kaji run --workdir`, and the skills are checked from the directory that holds the config.

## [0.33.0] - 2026-12-28

### BREAKING CHANGE

- **`kaji pr review-poll` decides the PR by itself and reads only the configured
  repository** (#816). It took the PR number from `KAJI_PR_ID` and the repository of
  the reviews from the git remote, so it could watch another PR or repository.
  - What breaks: `review-poll` no longer reads `KAJI_PR_ID` and `KAJI_GIT_REMOTE`. It
    uses `[provider.github] repo`, and it needs the kaji NOTE (Worktree and Branch
    lines) at the top of the Issue body. Without a readable NOTE, or without exactly
    one PR to use, it ends with `ABORT`. The harness still passes both variables to
    `exec` / `exec_script` steps.
  - How to tell if you are affected: run
    `rg -n 'KAJI_PR_ID|KAJI_GIT_REMOTE' .kaji .claude scripts`, and look for places
    that set them for `kaji pr review-poll`. You are also affected when
    `[provider.github] repo` and the git remote are different repositories and the
    reviews are in the one of the remote, or when the Issue was not started with
    `kaji issue start`.
  - How to adapt: name the PR with `kaji issue set-pr-note <issue> --pr <pr>`, and set
    `[provider.github] repo` to the repository that has the PR. Update the CLI and the
    skills together (`kaji update`): the new skills call `kaji issue resolve-pr`.
  - See `docs/cli-guides/github-mode.md` § 2.1.3.

- **The standard dev workflow has no `final-check` step** (#800). It repeated the
  checks of the code review, and it could change the version after the review had
  passed it. `/kaji-issue-review-code` now compares every completion criterion and
  the documents, and `/kaji-i-pr` sends out only the version that passed.
  - What breaks: the skill `kaji-i-dev-final-check` and the file
    `_shared/promote-design.md` are gone, and `official/dev.yaml` goes from
    `review-code` / `verify-code` to `pr`. In a workflow with a
    `kaji-issue-review-code` step, `/kaji-i-pr` stops when the review did not
    record the version, when there are commits or uncommitted changes after it, or
    when the completion criteria changed. The Issue body gets the path of the
    design document instead of a copy. `official/docs.yaml` keeps its final check.
  - How to tell if you are affected: run
    `rg -n 'kaji-i-dev-final-check|promote-design' .kaji .claude .agents`. You are
    also affected when a workflow of your own changes or commits files between
    `kaji-issue-review-code` and `kaji-i-pr`.
  - How to adapt: run `kaji update` if you did not edit these files. In a workflow of
    your own, delete the `final-check` step and send the `PASS` of `review-code` and
    `verify-code` to `pr`; a step of your own between them may check, but must not
    commit. If you edited the skill, move your checks into
    `/kaji-issue-review-code`. If you edited `kaji-issue-review-code` or
    `kaji-issue-verify-code`, add the `--verdict-meta` options of the new version
    (`head`, and `criteria` in the first), and update the CLI and these skills
    together. For an Issue in progress, resume with
    `kaji run <workflow> <issue> --from review-code`: `--from final-check` no longer
    exists, and `--from pr` stops because the old review did not record the version.
    When you run `/kaji-i-pr` by hand for an Issue of the `dev-small` workflow, add
    the argument: `/kaji-i-pr <issue> dev-small`.
  - See `docs/cli-guides/github-mode.md` § 2.1.2.

- **`kaji issue` / `kaji pr` commands inside a workflow step stop after 60
  seconds** (#783). They passed the output of `gh` through without a time limit,
  so a `gh` that never returned held the step until its deadline.
  - What breaks: inside a step, a command that passes the output of `gh` through
    now exits 3 when `gh` does not finish within 60 seconds. This includes
    commands that wait on purpose, such as `kaji pr checks --watch`. Commands that
    you run yourself in a terminal still have no limit.
  - How to tell if you are affected: run
    `rg -n 'kaji (pr|issue) .*--watch' .claude/skills .kaji/wf scripts`, and look for
    other `kaji pr` / `kaji issue` commands in skills and workflows that take longer
    than a minute. The skills and workflows of kaji have none.
  - How to adapt: call `gh` directly for these commands, for example
    `gh pr checks <pr> --watch`. See `docs/cli-guides/github-mode.md` § 3.6.

- **`kaji watch once` exits 3 when it cannot confirm a change on GitHub** (#783).
  A failed label update or stop report was only a warning, and the command exited
  0. The loop checks again in its next poll, but `once` has no next poll.
  - What breaks: `kaji watch once` (without `--dry-run`) now exits 3 instead of 0
    in this case. It still prints the plan to stdout, and names the Issues on
    stderr.
  - How to tell if you are affected: run `rg -n 'kaji watch once'` in your scripts
    and scheduled jobs, and look for callers that use the exit code.
    `kaji watch once --dry-run` and the loop of `kaji watch start` are unchanged.
  - How to adapt: run `kaji watch once` again. It reads GitHub first and sends only
    what is missing. See `docs/cli-guides/watch.md`.

- **`kaji watch` no longer launches a triage for a stop that is already
  resolved** (#737). An event that waited for an open triage tab to close was
  launched without checking whether the stop had been handled in the meantime.
  Right before the launch, `kaji watch` now checks the records, the Issue, and
  the latest run, and sets a resolved event to the new final state `skipped`.
  - What breaks: `kaji watch events --json` carries
    `schema_version: 3`, and `events[].launch_status` can be `skipped`. The other
    JSON documents and the notification payload are unchanged.
  - How to tell if you are affected: check scripts that consume
    `kaji watch events --json` for a strict schema-version check or exhaustive
    branching on `launch_status`. Consumers of the other JSON documents and
    the notification payload are unaffected.
  - How to adapt: a script that checks `schema_version == 2` of `events --json`
    must also accept 3; one that branches on `launch_status` must handle
    `skipped`. Restart a running watch to use the fix. If you go back to an older
    kaji, it moves a `state.json` that contains `skipped` aside as
    `*.broken-<time>` and starts from an empty state.
  - See `docs/cli-guides/watch.md` (Events and triage, Schema history).

- **`kaji issue edit` refuses an empty body** (#719). A script that failed to
  fetch or edit the body could still run the update and clear the Issue. This
  happened to 10 Issues of kaji's own repository.
  - What breaks: when the body from `--body` / `-b`, `--body-file` / `-F` or the
    standard input is empty or whitespace only, the command now exits 2 without
    calling `gh`, and updates nothing. It used to clear the body and exit 0. A
    `--body-file` that cannot be read also exits 2 instead of 1. Other edits are
    unchanged.
  - How to tell if you are affected: search your skills and scripts with
    `rg -n 'kaji issue edit' .claude/skills scripts`, and check whether one of them
    clears a body on purpose or compares the exit code with 1.
  - How to adapt: to clear a body on purpose, use `gh issue edit <id> --body ""`
    directly. When an edit is refused, fetch the current body again and redo it.
    See `docs/cli-guides/github-mode.md` § 2.

- **`kaji issue resolve-verdict` rejects broken run history** (#721).
  - What breaks: when no Issue verdict marker takes precedence, an empty step
    directory, a broken latest attempt, or a recovery chain that ends before its
    recorded root or has inconsistent roots now exits 4 instead of returning an
    older verdict with exit 0. Results for valid records are unchanged.
  - How to tell if you are affected: search custom consumers with
    `rg -n 'resolve-verdict' .claude/skills scripts`. Check whether they rely on
    an older verdict when the current run history is broken.
  - How to adapt: handle exit 4 as an unavailable verdict; repair the run records
    or rerun the review before continuing. Do not substitute an older approval.
    Uncustomized consumers need no edits. For customized consumers, see
    `docs/ARCHITECTURE.md` (Choosing run / attempt) and the implementation in
    upstream commit `b941e3b8` of Issue 721.

- **`kaji close finish` transfers the post-workflow checks itself, and
  `--follow-up` and `kaji close mark-follow-up` are removed** (#767). Moving the
  unchecked checks to a follow-up Issue was bash in `/kaji-issue-close`, and a
  copying mistake could stop a close after the merge.
  - What breaks: `kaji close finish --follow-up ...` and
    `kaji close mark-follow-up` exit 2 without changing anything. Neither was in a
    release (0.32.0 has no `kaji close`), so this affects only skills copied from
    the main branch after #721.
  - How to tell if you are affected: run
    `rg -n 'close finish|mark-follow-up' .claude/skills scripts` and look for
    `--follow-up` and `mark-follow-up`.
  - How to adapt: copy `kaji-issue-close/SKILL.md` again if you have not
    customized it. In a customized skill, remove the steps between
    `kaji close cleanup` and `kaji close finish` that search for, create, label,
    and mark the follow-up Issue, call `finish` without `--follow-up`, and report
    `follow_up_result` from its JSON. See the change of `SKILL.md` in the upstream
    PR for #767 and `docs/cli-guides/issue-close.md` (Transfer of the post-workflow
    checks).

- **Starting a watched series or `kaji watch` requires
  `[execution] herdr_workspace`** (#705). `run_watched execute`
  (`/kaji-run-watched`), `kaji watch start` and `kaji watch once` (without
  `--dry-run`) start in the Herdr workspace whose `label` is exactly the
  configured name. The workspace no longer comes from the inherited
  `HERDR_WORKSPACE_ID`, which could be the ID of another project (for example
  through a shared agent daemon).
  - What breaks: these three commands exit 2, before any side effect, when the
    setting is missing or invalid, when no workspace or more than one has that
    label, or when `herdr workspace list` fails or returns an invalid response.
    There is no fallback to the environment or the focused workspace, and no CLI
    option. Re-running a draft after the setting changed to another workspace
    also exits 2. Running watch loops, recorded events, triage, `watch retry`
    and the read-only commands are unchanged.
  - How to tell if you are affected: you declare `[watch]` and start series or
    monitoring with these commands, and
    `grep -n herdr_workspace .kaji/config.local.toml .kaji/config.toml` prints
    nothing. Repositories that do not use them need no change.
  - How to adapt: run `herdr workspace list`, and add
    `herdr_workspace = "<label>"` under `[execution]` in
    `.kaji/config.local.toml` of the checkout that runs the commands before the
    next start. If two workspaces share the label, rename one of them.

### Added

- **`kaji issue criteria` and `kaji issue create-pr`** (#800, #815). The first prints
  the completion criteria of an Issue and their digest. The second confirms that the
  version and the criteria are the ones that the code review passed, checks the
  criteria in the Issue body, writes the path of the design document, pushes exactly
  that version, creates the PR, confirms its version, and writes its number in the
  Issue body. The JSON output tells how far it went, and stderr tells what to do next.
  Workflows without a code review use `--no-code-review`. Skills also get the context
  variable `pr_requires_code_review`.

- **Every agent step follows the same principles, `_shared/principles.md`**
  (#781). The step prompt gives its absolute path, and `/kaji-issue-create`,
  `/kaji-grill-me` and `/kaji-issue-policy-check` link to it. It has two principles:
  choose what makes the whole simpler, and bring in outside knowledge, try it, and
  adjust.
  - The instructions that made an agent prefer the smallest or least invasive change
    are gone from the design, implementation and fix skills. They now ask for the fix
    that meets the required outcome and leaves the whole simplest. Refactoring
    unrelated to the purpose is still kept out.
  - Run `kaji update` after upgrading kaji to get the document. Until then the prompt
    names a file that does not exist in your repository; no step stops for it.

- **The new skill `/kaji-issue-policy-check` questions the policy of an Issue
  before a workflow runs on it** (#768). A human starts it in a Herdr pane. The
  author's session goes back and forth, at most 3 rounds, with a new read-only
  reviewer session, writes what was agreed into the Issue, and reports whether it
  is ready to run. It is optional and not shipped in the kaji package. See
  `docs/dev/workflow_guide.md` for when to use it.

- **`kaji close` (`merge`, `cleanup`, `finish`, `mark-done`) and
  `kaji issue tmp-dir`** (#721). They do the fixed parts of `/kaji-issue-close` and
  of resolving a skill's temporary directory, which were bash in the skills. See
  `docs/cli-guides/issue-close.md` for what stops a close and how to continue.

### Changed

- **The four skills of the PR phase no longer check the provider themselves** (#817).
  `/kaji-i-pr`, `/kaji-review`, `/kaji-pr-fix` and `/kaji-pr-verify` started with a check
  that `provider.type` is `github`, the only value that kaji accepts.
  - When `[provider]` is missing or invalid, the first `kaji issue` command of the skill
    stops with exit code 2 before anything is written or pushed. The skill still returns
    `ABORT`, and the evidence now has the error of the command, which says what is wrong.
  - Unchanged: everything in a repository with a valid config, and the variable
    `provider_type` that the harness passes to the steps.
- **`/kaji-i-pr` creates the PR with one command and is much shorter** (#815). It used
  to run about 90 lines of shell code between two commands and to combine three
  descriptions of what a failure means. Now `kaji issue create-pr` does the work, and
  one table decides the status.
  - The command refuses a PR body that would close another Issue, or that does not have
    exactly one `Closes` line for its own Issue. The step used to leave this to the agent.
  - The template of the PR body no longer has a test item that is already checked. The
    test plan has the commands that were run and their results.
  - The completion report on stdout is gone. The verdict has the same information.
  - `gh pr create` has the limit of 60 seconds also in a manual run.
  - Unchanged: the conditions for `PASS`, `RETRY` and `ABORT`, and where to resume.
  - The new skill needs the new command, so update the CLI and then the skills.
- **The result of `/kaji-review` says what was compared with what, and the skill no longer
  repeats itself** (#813).
  - The result on the PR has "What was compared" instead of the list of sources and the
    table that graded five aspects. An approval has it too, with the places and the
    commands.
  - Approve and Changes Requested use one template with the decision at the top. An
    approval can list optional suggestions. "Next step" is gone; the verdict has it.
  - What to look at is a short list in the skill itself. It used to point to the aspects
    of `/kaji-issue-review-code`.
  - The completion report on stdout is gone. The PR comment and the verdict carry the
    same information.
  - Unchanged: the conditions for `PASS`, `RETRY` and `ABORT`, the handling of existing
    findings, the columns of the Remaining items, and the markers of the PR comments.
- **`/kaji-review` does not repeat the checks that the code review passed, and approves
  only the version it reviewed** (#812). Its `PASS` leads straight to the merge.
  - It skips the tests and the gate only when the latest verdict of
    `/kaji-issue-review-code` or `/kaji-issue-verify-code` is a valid `PASS` for the
    head of the PR, and names that verdict in the result. Otherwise it runs them as
    before, with the rules of `_shared/verify-gate.md`: `RETRY` when changing the branch
    fixes a failure, `ABORT` when it does not.
  - It returns `ABORT` when the worktree is not at the head of the PR, has uncommitted
    changes, or when the head or the start of the diff changes during the review. The
    verdict tells how to resume.
  - Without a design document it compares with the Issue body in every workflow. It used
    to do so only for dev-small, so a docs PR had nothing to compare with.
  - It reads the reviews and the conversation as well as the inline comments, and does
    not approve while a finding there still applies.
  - `kaji issue read-verdicts --for review` is new: it prints the version that the code
    review passed. `/kaji-review` needs it, so update the CLI and then the skills, as
    `docs/guides/adopting-kaji.md` describes. With an older CLI it ends with `ABORT`.
- **`/kaji-pr-verify` runs `kaji pr resolve-thread` directly and no longer repeats the
  shared rules** (#811).
  - It reads the output and the exit code of the command itself. It used to wrap the
    command in shell code with a temporary file, and a mistake in that code once kept the
    command from starting at all. The result on the PR now has the exit code too.
  - Approve and Changes Requested use one template. Both can list the observations
    outside the verdict.
  - The completion report on stdout is gone, except for the threads that could not be
    resolved. The PR comment and the verdict carry the same information.
  - Unchanged: the conditions for `PASS`, `RETRY` and `ABORT`, which threads are resolved,
    what happens when resolving fails, and the columns of the Remaining items.
- **`/kaji-pr-verify` approves only a version that passes the tests and the gate and is
  the head of the PR** (#810). Its `PASS` leads straight to the merge.
  - A failure of the tests or the gate is never a `PASS`. It returns `RETRY` when
    changing the branch fixes the failure, and `ABORT` when it does not. It used to say
    nothing about a failure that the fix did not cause.
  - It returns `ABORT` when the tested version differs from the head of the PR: the fix
    was not pushed, or the PR got another commit. The verdict has both versions and
    how to resume.
  - It also runs the `test` commands that the gate does not run and the checks for each
    kind of change, and compares with the baseline when tests already failed at the
    start of the work, like `/kaji-issue-verify-code`. Both skills read these rules
    from the new file `_shared/verify-gate.md`.
  - The table of the status lists every reason for `ABORT`. An `ABORT` after the tests
    is posted as an ordinary comment on the PR.
  - The result has the tested version, the head of the PR, and the exit code of each
    command.
  - Unchanged: the problems that do not send the PR back, how threads are resolved, the
    verdict values, and `/kaji-issue-verify-code`.
- **`/kaji-pr-fix` reads the review that sent the PR back, and no longer repeats the
  shared rules** (#807).
  - It accepts the automatic Codex review that `review-poll` sends back. That review
    arrives as `COMMENTED`, and the skill told the agent to return `ABORT` unless a
    review was `CHANGES_REQUESTED`.
  - In a workflow it finds the step that sent the PR back in `run.log`, and uses only
    the review or the Remaining items of that step. It returns `ABORT` when it cannot
    identify them, instead of using an older review or the findings of another person.
  - In a manual run it still uses the latest Changes Requested. When there is none, it
    uses the Codex review of the current head, unless a later Approve closed it.
  - It commits only the files of the fix. It used to commit every change in the
    worktree. When a file that it must fix already has an unrelated change, it stops
    with `ABORT`. Commit or move that change, then run the skill again.
  - It compares with the baseline when tests already failed at the start of the work,
    like `/kaji-issue-fix-code`. Both skills read these rules from the new file
    `_shared/fix-commit.md`.
  - The completion report on stdout is gone. The PR comment and the verdict carry the
    same information.
  - Unchanged: the condition for `PASS`, the other reasons for `ABORT`, the columns of
    the Disposition table, and `/kaji-issue-fix-code`.
- **`/kaji-issue-fix-ready` follows the shared rules and no longer repeats them** (#804).
  - It edits the Issue body in a file and passes the file to kaji. It used to pass the
    body as an argument in double quotes, where the shell expands backquotes and `$`.
  - It corrects the `type:` label when it agrees with a finding about it, and records
    the labels before and after the change. When the running workflow cannot handle the
    label that fits, it returns `ABORT`.
  - It says what to do when a finding asks for a human decision or its source: write
    what is missing when it exists. Otherwise write an AI assumption when the decision
    can be changed later, and return `ABORT` when it cannot.
  - It returns `ABORT` when the latest `RETRY` comment has no rows in the Remaining
    items, or when the place for temporary files cannot be resolved. All reasons for
    `ABORT` are in one table.
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - Unchanged: the condition for `PASS`, the other reasons for `ABORT`, the columns of
    the Disposition table, the verdict values and the verdict marker.
- **`/kaji-issue-review-ready` sends an Issue back only for a problem that causes
  trouble if the work starts as is** (#802). It used to return `RETRY` for any
  finding, including a missing section or the format of a check timing.
  - `RETRY` now needs one of five criteria that is not met: the target is decided, the
    completion can be judged, the premises have evidence, human decisions can be
    traced, and the type label fits. They are in one place, the section "Readiness
    criteria" of the skill.
  - Every other finding stays in the report under "Improvement suggestions" and the
    verdict is `PASS`. `/kaji-issue-fix-ready` does not read them.
  - The review compares the output of `kaji issue criteria` with the body, so it finds
    completion criteria that a later step cannot read.
  - The numbered aspects are gone. A skill or document of yours that names one, such as
    "aspect 14", should link to "Readiness criteria". `/kaji-issue-fix-ready`,
    `/kaji-issue-create` and its templates do so. The heading "Scope boundary (feat
    only, required)" of the feature template is now "Scope boundary"; existing Issues
    are still read.
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - Unchanged: the conditions for `ABORT`, the judgment of the Disposition table in a
    re-review, the columns of the tables, the verdict values and the verdict marker.
- **`/kaji-issue-verify-design` and `/kaji-issue-verify-code` follow the shared rules
  and no longer repeat them** (#795).
  - verify-design accepts a row that fix-design rewrote as an AI assumption because no
    human decision was found. It checks that there is no such decision, that the policy
    is unchanged, and that the grounds and a later check are written. The text could be
    read as leaving such a row unresolved. This does not replace a missing primary source.
  - In a workflow, both skills work in the `worktree_dir` that kaji passes. A manual
    run still reads it from the Issue body.
  - Both skills point to the rule for a recorded version that can no longer be
    referenced (`_shared/rebuttal.md` § 1.4).
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - Unchanged: the other conditions for `PASS`, `RETRY` and `ABORT`, the columns of the
    tables, and the verdict marker.
- **`/kaji-issue-verify-code` sends back regressions and failed tests itself** (#794).
  It used to record a regression caused by the fix and still return `PASS`, and did not
  say what to return when the tests failed.
  - A `Must Fix`-level regression is now a `Regression N` row in the Remaining items, and
    the verdict is `RETRY`. fix-code agrees or rebuts it like any other row.
  - When the tests or the gate do not pass, the verdict is never `PASS`. It is `RETRY`
    when changing the branch can fix it, and `ABORT` when it cannot or when the baseline
    needed for the comparison is missing or stale. Known failures alone still pass.
  - `_shared/rebuttal.md` § 5 has one rule for every verify skill instead of a table, and
    `/kaji-i-dev-final-check` no longer reads the regressions that verify-code recorded.
  - You may see more `RETRY` from this step. The limit of the cycle is unchanged.
  - Unchanged: the other verify skills, the definition of `Must Fix`, when a rebuttal is
    allowed, and the columns of the tables.
- **`/kaji-issue-fix-design` and `/kaji-issue-fix-code` follow the shared rules and
  no longer repeat them** (#789).
  - fix-code commits only the files of the fix. It used to commit every change in the
    worktree. When a file that it must fix already has an unrelated change, or one it
    cannot tell, it stops with `ABORT` before changing that file. Commit or move that
    change, then run the skill again.
  - fix-code runs the gate as is in a workflow without a baseline step. A baseline
    that is missing or stale in a workflow that has the step is still a failed gate.
  - fix-design says what to do when a finding asks for the source of a human
    decision: write the reference when it exists. Otherwise write an AI assumption
    when the decision can be changed later, and return `ABORT` when it cannot.
  - In a workflow, both skills work in the `worktree_dir` that kaji passes. A manual
    run still reads it from the Issue body.
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - `docs/dev/skill-authoring.md` shows `kaji issue read-verdicts` as the way for a
    fix skill to get its input.
  - Unchanged: when a rebuttal is allowed, the columns of the Disposition table, the
    verdict values and the verdict marker.
- **`/kaji-issue-review-code` judges by the same rules as the design and
  implementation skills, and no longer repeats its checks** (#787).
  - A structural change that the approved design document needs is not scope mixing.
    Changes beyond the scope of the Issue are still checked.
  - For refactor, the tests pass by the decision of Step 1.5, which compares with the
    baseline when it has known failures. A safety-net test is needed only where the
    existing tests are not enough; otherwise the implementation completion report
    gives the evidence. `docs/dev/workflow_completion_criteria.md` says the same.
  - Without exactly one `type:*` label, or with `type:docs`, the skill returns
    `ABORT` and names the skill to go to. The text also asked for a send-back, which
    could let the workflow go on without a code review.
  - The rules for `Any`, type hints and generic exceptions are gone. The coding
    conventions of your repository's `develop` procedure apply.
  - The aspects for each type are one list, and the report shows only those that
    apply. The conditions for using a real failure log are only in
    `docs/dev/workflow_completion_criteria.md`.
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - Unchanged: the conditions for `PASS`, `RETRY`, `BACK` and `BACK_IMPLEMENT`, the
    definition of `Must Fix`, the verdict marker and the table of remaining items.
- **`/kaji-issue-review-design` no longer repeats its checks or the shared
  documents** (#779). Each rule that the reviewer and the designer both read is now
  in one place.
  - Key decisions are checked once, in Step 1.5, by
    `_shared/critical-decision-checklist.md`. The section "Key decision audit" of
    Step 2 is gone; a skill or document of yours that names it should point to
    Step 1.5.
  - What to look at closely for each type is one list. It says that alternatives are
    optional for feat, that a reproduction test is required for bug, and that
    refactor needs a bridging test only when the existing tests are not enough, as
    the type guides of `/kaji-issue-design` already do.
  - The references to the testing convention name sections that exist.
  - The completion report on stdout is gone. The Issue comment and the verdict carry
    the same information.
  - Unchanged: the conditions for `PASS`, `RETRY` and `ABORT`, the definition of
    `Must Fix`, the verdict marker and the comment format.
- **The transfer of post-workflow checks at close follows fixed rules** (#767).
  `kaji close finish` makes the same follow-up Issue as before, except for these
  points. See `docs/cli-guides/issue-close.md`.
  - Only the English and Japanese headings of the Issue templates are recognized.
    When `## Completion criteria` is not found and a `- [ ]` is left in the Issue,
    the close stops and shows the names to use. The agent used to read headings in
    any language.
  - A follow-up found by its title is used only when it has the marker of the
    parent, because `/kaji-maintainer-sweep` does not find it without one.
  - A `- [ ]` below `#### When it can be checked` stops the close, because it can be
    a check or a timing.
  - The follow-up is written in English unless `[output] language` is `ja`.
  - The reference docs are only the existing documents that the completion criteria
    name, not every `docs/` path in the Issue body.
- **The type guides of `/kaji-issue-design` no longer contradict or repeat the
  skill** (#766). The template of the skill is the base of the design document for
  every type, and the guides for feat, bug and refactor say only what the type adds.
  - bug: a bug can be designed when it has been reproduced, or when a real-world
    failure log shows the observed behavior and a regression test can verify the
    expected one. The numbered steps to reproduce are still required. Refactoring is
    not mixed in.
  - refactor: the design stays within the scope of the Issue. A split that changes
    the purpose or the Completion criteria follows Step 1.55 of the skill.
  - Unchanged: what each type writes in the design document, the criteria of
    `/kaji-issue-review-design`, the verdict values and the comment formats.
- **The type guides of `/kaji-issue-implement` no longer contradict or repeat the
  skill** (#760). The guides for feat, bug and refactor keep only what is specific
  to the type.
  - bug: the reproduction test asserts the EB, so it fails before the fix and
    passes after it (`/kaji-issue-design` says the same now). Step 5 of the skill
    makes no readability or structure improvements for a bug.
  - refactor: the safety-net tests pass before the change. Commits are split as the
    repository's `commit` procedure says. With `known_failures`, the comparison of
    Step 7 decides. When a target can only be reached by changing the design, the
    step returns `BACK` and does not edit the design document.
  - Unchanged: the evidence each type needs, the criteria of
    `/kaji-issue-review-code`, the verdict values and the comment formats.
- **`/kaji-issue-implement` is shorter, and `docs/dev/implement-quickref.md` is
  removed** (#752). The skill drops rules that repeat the source-of-truth
  documents or the step prompt, and instructions on how to read files. Each Step
  now points to the document it uses. In a workflow the skill works in the
  `worktree_dir` that kaji passes; a manual run still reads it from the Issue body.
  - Unchanged: the conditions that stop the implementation, the handling of each
    baseline result, the pre-deadline checkpoint, the verdict values, the Step
    numbers and the comment formats. A missing `test` or `commit` procedure now
    stops the step in Step 2.7, before the tests are written.
  - `kaji update` deletes the installed `.kaji/docs/dev/implement-quickref.md` if
    you have not edited it. If you have, it reports an `edited` conflict, changes
    nothing and exits 1; resolve it as described in `docs/guides/adopting-kaji.md`
    § Resolving update conflicts, then run `kaji update` again.
- **`fix-design` and `fix-change` use the same tier as the other fix steps.**
  `fix-design` of the official dev workflow and `fix-change` of `dev-small` move
  from `create-standard` to `create-strong`, like `fix-ready`, `fix-code`,
  `pr-fix`, and `doc-fix`, because each of them decides whether to accept or
  rebut a finding. With the `default` profile they now run at `high` effort
  instead of `medium`, and with `thorough` at `xhigh` instead of `high`.

- **`/kaji-issue-design` is shorter, and the design document needs the section on
  long-running acceptance only when it applies** (#745). The skill drops outdated
  notes, repeated explanations and the checklist for reviewing its own sections
  (629 lines before, 330 now). `/kaji-issue-review-design` no longer asks for
  "Placement of long-running acceptance" in a design without such verification.
  When a design has one, the section still needs numbers that fit the timeout, or a
  separate step or workflow; without either, the review returns `RETRY` as before.
  The skill now looks for, writes and commits the design document in the directory of
  the `design_path` that kaji passes, so it also follows `[paths] design_dir`.
  - Unchanged: the conditions that stop the design, the restart after a send-back,
    the verdict values, and the other sections of the design document. Existing
    design documents with a "None" section stay valid.
- **Design and code reviews send back only important problems that can really
  occur** (#739). `_shared/review-proportionality.md` § 2 now defines `Must Fix`
  for `kaji-issue-{review,fix,verify}-{design,code}`: a violation (completion
  criteria, a human decision, a required convention, a quality gate, a missing
  required test, or a design that leaves the central behavior undecided), real
  harm on a path that occurs in supported use, or an irreversible loss or safety
  problem even if rare. Every other finding stays in the report as `Should Fix`
  and is not a reason for a send-back. A gap in a viewpoint weighted High is no
  longer `Must Fix` by itself, and a design problem found in the code review
  returns `BACK` only when it is `Must Fix`. The fix can rebut a finding as
  `Not a Must Fix`, and the verify judges it by the same definition.
  - Unchanged: the send-backs for missing primary sources, provenance, type
    labels, Pre-Handoff Review evidence or required tests, and for failed quality
    gates; the verdict values, the report columns, and all other reviews.
- **`/kaji-issue-close` and `_shared/skill-tmp-resolve.md` call the new commands**
  (#721). The new skills need a `kaji` that has these commands: update kaji before,
  or together with, the skills. With an older kaji they stop at the first command,
  before anything is merged. A close that was stopped can be continued from the
  stage named in its `resume` text, and it keeps working when updating main changes
  the running `kaji`.
- **The Pre-Handoff Review of `/kaji-issue-implement` only compares the design
  document with the implementation and tests** (#711). After the commit, the
  session that implemented the change goes through every item of the design's
  interface, error handling and test strategy once, corrects the gaps, and posts
  one comment. A gap may stay only under one of the four rebuttal conditions of
  `_shared/rebuttal.md`, with the condition, evidence and remaining risk
  recorded; `/kaji-issue-review-code` now judges that reason and makes the gap a
  Must Fix when it does not hold. The checks for scope mixing, test output and
  auto-close keywords, the `Yes` / `No` / `With fixes` self-assessment and the
  repeat limit are gone from this step;
  `docs/dev/development_workflow.md` § Pre-Handoff Review lists where each check
  is done. Comments in the earlier format still pass `/kaji-issue-review-code`.
- **The subagent definition `.claude/agents/kaji-code-reviewer.md` is removed**
  (#711). `kaji update` deletes the installed file if you have not edited it. If
  you have, it reports an `edited` conflict, changes nothing and exits 1;
  resolve it as described in `docs/guides/adopting-kaji.md` § Resolving update
  conflicts, then run `kaji update` again.
- **`/kaji-issue-design` no longer scores its own design document** (#736). The
  Self-Check step before the commit and the `Self-Check result` section of the
  design comment are gone. The session reads the criteria of
  `/kaji-issue-review-design` before it starts writing, and that independent
  review makes the judgment. `docs/dev/development_workflow.md` § Pre-Handoff
  Review lists where each point is checked. The stop on an undecided one-way
  door, the check of the completion criteria and the design document template are
  unchanged.
- **The skills read past verdicts with the new command
  `kaji issue read-verdicts <issue_id> --for <step_id>`** (#720). It replaces the
  bash and `jq` blocks that 11 skills used to find open send-backs, count the
  send-backs of the final check, and pick the report to fix. The marker grammar
  now exists only in `kaji_harness/providers/markers.py`, and the rules only in
  `kaji_harness/verdict_history.py`. When the comments cannot be fetched or the
  response is broken, the command exits with a non-zero code and no output, and
  the skill returns `ABORT`. `docs/cli-guides/github-mode.md` § 2.1.1 describes the
  output and the exit codes.
  - The updated skills need this version of kaji. With an older `kaji`, the
    command fails and these skills return `ABORT`: update kaji before, or
    together with, the skills.
  - The two `dev-small` skills now follow the marker grammar like the others: a
    marker with metadata is accepted, and a first line with text after the marker
    is not. The other skills select the same comments as before.

### Fixed

- **A `.kaji/config.local.toml` of the main worktree that is not UTF-8 no longer stops
  kaji in a feature worktree** (#753). `kaji run`, `kaji issue`, and `kaji pr` ended with
  a traceback while they compared the provider of the two worktrees. They now skip the
  comparison and continue, as they already did for a file with broken TOML.
- **`kaji watch` ends the suppression of a `handoff` when `recovered` is recorded, even
  if the clock went back** (#821). It compared the times of the two records, so after a
  clock step back (seen on WSL2) a recovered Issue could stay suppressed, and a new
  `handoff` after `recovered` could fail to suppress. It now uses the order of the
  records in `records.jsonl`. The format of the file is unchanged.
- **Every step after the PR creation works on the same PR** (#816). When the harness
  passed no PR number, `review-poll` and `/kaji-review` took the first PR that a text
  search for the Issue number found, even one of another branch, and `/kaji-pr-fix` and
  `/kaji-pr-verify` took the first PR of the branch. All of them now use the rule of
  `kaji close merge`: the open PR in the NOTE, or the only PR of the branch. When that
  does not decide it, they stop, list the candidates, and tell how to name one. The new
  read-only command `kaji issue resolve-pr` prints the result. `/kaji-run-watched` now
  leaves out only the Issue whose branch has two open PRs, instead of failing the whole
  plan.
- **`/kaji-i-pr` creates the PR against the configured `default_branch`** (#814). It
  always used `main`. In a repository with another `default_branch`, the `pr` step
  stopped when there was no `main`, or created a PR against the wrong branch. The
  base branch is now `[provider.github] default_branch`, both in a workflow and in a
  manual run. A manual run that cannot read the config stops without creating a PR.
  Nothing changes when `default_branch` is `main` or not set. A PR that already has
  the wrong base branch is not corrected.
- **A `gh` that never returns no longer stops a workflow or `kaji watch`** (#783).
  kaji started `gh` without a time limit, so one call that did not return held
  `review-poll`, the preparation before the first step, or the watch forever. Every
  `gh` now has a limit of 60 seconds, except in `kaji doctor` (30 seconds, as before)
  and in `kaji issue` / `kaji pr` commands that pass the output of `gh` through when
  you run them yourself (no limit). A read is tried once more unless the caller
  already repeats it. A write is never sent again, and the error says that the
  change may already be done on GitHub. After that, the existing handling of a
  failed `gh` applies: for example, `review-poll` reads again and ends with `ABORT`
  after three failures in a row, and `kaji watch` skips the round.
- **`kaji watch` no longer posts a second stop report after a post whose result was
  unknown** (#783). The next poll found the report on the Issue, but took it for
  missing because a comment read from GitHub carries no URL.
- **`/kaji-issue-review-design` reviews the whole design before it sends it back**
  (#778). When a source was missing or the design departed from a human decision,
  the skill could return `RETRY` without the design review. The workflow does not
  run it again after the fix, so the design reached the implementation without a
  review. The skill now reports these gaps together with its other findings, and
  `/kaji-issue-verify-design` checks that an added source supports the design
  claim. An undecided one-way door or an unresolved contradiction between sources
  of truth still stops with `ABORT` before the review. The verdicts, the report
  format and the workflow transitions are unchanged.
- **Interrupting Codex and closing its Herdr pane no longer files an incident**
  (#770). The check compared the end of the screen with a fixed text, which the exit
  screen of recent Codex versions (seen with 0.172.0 and 0.180.0) does not match,
  so the stop was recorded as `dispatch_failure`. kaji now reads the last turn
  event of the Codex session record (rollout) and uses the screen only when no
  rollout can be used. A failure shown after the interruption is recorded as an
  incident, also when Codex redraws the interruption notice after it. See
  `docs/cli-guides/failure-recovery.md` (How an interruption is decided).
- **`/kaji-issue-design` answers a send-back that comes before the implementation
  is committed** (#763). When `implement` returned `BACK` without a commit, the
  skill treated the restart as a first run, whose steps do not tell the agent to
  answer the findings. It now goes to the restart flow when the send-back is newer
  than the last `design` `PASS`. For this, the output of
  `kaji issue read-verdicts --for design` / `implement` / `doc-update` has the new
  field `latest_open_after_pass`; the other fields and the exit codes are
  unchanged. See `docs/cli-guides/github-mode.md` § 2.1.1.
- **The `baseline` step reuses a valid baseline instead of measuring again** (#761).
  When `implement` returned `BACK` and left uncommitted changes, the second
  `baseline` run stopped the workflow with `dirty_worktree`, although a valid
  result was already stored. The step now returns `PASS` with `reused=true`
  without running pytest whenever the stored result is valid, also when only the
  design document changed. To measure again on purpose, see
  `docs/dev/baseline-check.md` (Re-measurement and resume).
- **The skills after the design step follow `[paths] design_dir`** (#751). The
  design review and its fix, the code review, the final check, the docs-only
  skills, `/kaji-review` and a manual `/kaji-issue-implement` looked for the
  design document in `draft/design/` even when `design_dir` named another
  directory, so they missed it or read an old one left there. They now use the
  directory of the `design_path` that kaji passes, or the output of
  `kaji config design-dir` in a manual run.
  Only repositories that changed `design_dir` are affected; the default is still
  `draft/design`.
- **A config file or `SKILL.md` that is not UTF-8 text is reported with its name
  and the reason** (#725). `kaji validate` stopped with a traceback when
  `.kaji/config.toml`, `.kaji/config.local.toml` or the `SKILL.md` of a workflow
  step was not UTF-8 text; it now prints `not UTF-8 text: ...` with the path (and
  the skill name), goes on with the remaining files, and exits 1. `kaji run` now
  exits 2 instead of 1 for these files, and the other commands that read the
  config report the error as they do for a TOML syntax error. `kaji doctor`,
  `kaji init` and `kaji update` now name the config file (exit codes unchanged).
- **A comment body from a non-blocking standard input is posted in full** (#738).
  `kaji issue comment --verdict-*` and `kaji pr review` with `--body-file -`
  stopped reading when the writer paused, posted only the first part and exited
  0, so the `---VERDICT---` block at the end could be missing. When the first
  data was late, they ended with a traceback and posted nothing. They now read
  until the writer closes the input, as `kaji issue edit` does.
- **`kaji watch` no longer exits right after it starts because of the previous
  watch** (#729). The count of consecutive empty polls stayed in
  `_watch/state.json`, so a new watch whose first poll saw no target (for example
  when a label just added was not listed yet) could print `watch finished` and
  leave the series without monitoring. The loop now counts from 0 when it
  starts, and exits only after 2 consecutive empty polls of its own.
  `kaji watch once` counts as before.
- **An agent step follows the skill files of the checkout that started it, and
  `make check` inspects the code of the worktree** (#728). The step prompt has a
  new `## Skill source` section with the absolute path of the skill directory to
  follow; a copy in another checkout, such as the worktree, is a deliverable.
  Without it, an agent could follow a worktree procedure that calls a command
  the running `kaji` does not have yet, and stop. In kaji's own repository,
  `make validate-workflows` and the tests that start `kaji` as a child process
  no longer run the main checkout's code from a worktree.
- **A YAML file that is not UTF-8 text is reported with its name and the reason**
  (#714). `kaji validate` and `kaji validate-series` stopped with a traceback and
  did not check the remaining files; they now print
  `could not read <path>: not UTF-8 text: ...` for that file, go on with the
  rest, and exit 1. `kaji run-series` now names the file (exit 2, unchanged).
  `kaji run` and `kaji recover` now print the same error and exit 2 instead of a
  traceback with exit 1, as they do for a YAML syntax error. `run_watched plan`
  now reports the Issue, the series, the reason and the `--member` hint in its
  JSON when the YAML of the previous series is not UTF-8 text.
- **`/kaji-i-pr` no longer loses the Issue body when it adds the PR number**
  (#713). The step left the whole edit to the agent, and a failed edit command
  replaced the body with an empty one. It now runs the new command
  `kaji issue set-pr-note <id> --pr <pr>`, which changes only the PR line of the
  NOTE, reads the body back, and reports `added`, `updated`, `unchanged`,
  `not_updated` or `unconfirmed`. The step stops with `ABORT` when the state of
  the body is unknown. In addition, kaji now fails instead of treating an Issue
  response without a body as an empty body, and commands that update an Issue
  body through kaji's provider (`prepend-note`, `issue start`,
  `/kaji-maintainer-sweep`) pass it through stdin, so a long body no longer hits
  the length limit of a command-line argument.
- **`kaji watch` detects a running Herdr step that waits for input** (#709).
  `pane_idle` was never raised for a running step, so a step stopped at a trust
  dialog or a question stayed unnoticed until its timeout. `latest_run.pane` of
  `kaji status --json` is now filled while the step runs, from the ownership the
  runner records at launch, and has the optional field `kaji_run` (the pane's
  ownership token; `schema_version` stays 1). `kaji watch` confirms the
  ownership with that token instead of the run directory ID. A pane whose
  ownership cannot be confirmed is no longer counted as idle, raises no
  `pane_idle`, and is left out of `log_stall` event files;
  `/kaji-watch-triage` checks the tokens again before it uses the pane.
- **`/kaji-maintainer-sweep` no longer mistakes its own comment for a change by
  someone else** (#708). GitHub can set an Issue's `updated_at` a second after
  the `created_at` of the comment that `apply` just posted, and `apply` then
  stopped with exit 4 although nobody had touched the Issue. The check after the
  first comment now compares the title, body, labels and state with `collect`,
  compares the posted comment with the approved text, and reads the Issue
  timeline, without a grace period. A real change by someone else (comment, body,
  labels, state, title and so on) still stops with exit 4. The checks before each
  later write now also cover the title and the text of the posted comment.

### Docs

- **The completion criteria of an Issue list only the outcomes of that Issue**
  (#702, #703). The templates of `/kaji-issue-create` no longer have fixed items for
  the steps and checks that every workflow requires (writing a design document, a
  review `PASS`, the pre-commit gate); these still run. `/kaji-issue-review-ready`
  does not send an Issue back only because they are not listed. In the docs workflow,
  `/kaji-i-doc-final-check` requires a review approval of the current version, and
  accepts a `doc-verify` `PASS` after a fix as one. See
  `docs/dev/workflow_completion_criteria.md`.
- The skill authoring guide no longer prescribes how an agent reads files or
  recommends an emphatic preamble for review skills, and leaves commit units and
  quality checks to the procedures of the repository (#754).

### Internal

- `test_output_language_cli_subprocess` has the `large` marker, so `pytest -m large`
  runs it (#734).
- `.gitignore` covers the source tree that an sdist build creates in the repository
  root, so tests that copy the tree no longer fail during `make verify-packaging`
  (#731).

## [0.32.0] - 2026-12-15

### Changed / Docs / Internal

- **Design and code reviews separate the required outcome from the means, and
  fixes stay proportionate to the finding** (#696). A new shared rule,
  `.claude/skills/_shared/review-proportionality.md`, is used only by
  `kaji-issue-{review,fix,verify}-{design,code}`. The review writes the required
  outcome and its reason in each Must Fix row of the Remaining items and makes a
  means required only when the contract specifies it; the fix first checks
  whether deletion, reuse, or a local fix is enough and states the reason for an
  added responsibility in the existing Reason column; rebuttal condition 4
  compares benefit, maintenance cost and new failures, and the acceptable
  remaining risk; the verify accepts an alternative fix that meets the outcome
  as `Fixed`, keeps another path with the same cause `Unresolved / remains`, and
  records optional simplifications as `Suggestion on the fix` outside the
  verdict. `_shared/rebuttal.md`, the verdict values, the table columns, and
  the handling of regressions are unchanged.
- The official dev workflow now assigns `verify-design` to `check-strong`, matching
  `verify-code`. In kaji's own profiles, `check-strong` uses Codex `gpt-6.3-astra`
  at medium effort in `default` and high effort in `thorough`. New installations
  receive the updated `default` mapping. Existing repositories keep their own
  tier mappings when they run `kaji update`.
- A new RFC, `docs/rfc/review-proportionality.md`, examines excessive demands
  and rebuttals in AI reviews: evidence for blocking findings, separating the
  review threshold from the fix scope, and cumulative scope (#683).
- `/kaji-release` Step 4: when fixing a `make check` failure needs a code
  change, the fix is recorded in an Issue and goes through a dev workflow and a
  reviewed PR before the release continues; `--dry-run` stops at the failure.
  The CHANGELOG test for the #669 BREAKING entry now searches only inside each
  `### BREAKING CHANGE` subsection (#688).
- The PTY recorder Ctrl+C test writes its marker with `os.write`, so a SIGINT
  during a buffered write no longer fails the test with a reentrant
  `RuntimeError` (#692).

## [0.31.0] - 2026-12-14

### BREAKING CHANGE

- **Every official skill is renamed with a `kaji-` prefix, and skills take the
  development procedures from the repository's `AGENTS.md`** (#669). Each
  executable kaji skill gets `kaji-` once (`issue-start` → `kaji-issue-start`,
  `i-pr` → `kaji-i-pr`, `review` → `kaji-review`, `herdr-kaji-launch` →
  `kaji-herdr-kaji-launch`); `kaji-run-verify`, the vendored `show-and-grill`
  and `_shared` keep their names. Workflow step IDs do not change. Skills no
  longer run kaji's own `.venv` / `make check` / ruff / mypy / pytest or read
  `docs/reference/python/`: they resolve the `develop` / `test` / `commit` /
  `worktree` procedures from `AGENTS.md` (or `CLAUDE.md`) and the sections it
  links, following `.claude/skills/_shared/project-procedures.md`.
  - What breaks: the slash commands, the `.claude/skills/` and
    `.agents/skills/` directory names, and the workflow YAML `skill:` values of
    the official skills. There is no alias for the old names: `kaji validate`
    and `kaji run` fail for a workflow that still names an old skill. A step
    that runs tests or commits stops with `ABORT` (it never passes) when
    `AGENTS.md` gives no executable `test` / `commit` command, and reports the
    missing category, the reason (`no_entry` / `empty_section` /
    `broken_link` / `no_command`) and the documents it searched. Every step
    that commits, design documents and docs included, runs the `commit` gate
    first unless `AGENTS.md` explicitly exempts that kind of commit. Steps that
    run tests or commit first run the `worktree` preparation (a failure stops
    the step); the custom `dev-small` workflow runs it in a new `prepare` step
    (`kaji-worktree-prepare`) between `start` and the agentless `baseline`.
    Extra checks for docs, packaging and workflow files also come
    from `AGENTS.md`. `kaji issue start` links `.venv` only when the main
    checkout has one. The
    `baseline` step returns the new PASS status `not_applicable` (no pytest
    run, no known-failure allowance) when the repository declares no pytest
    configuration or its `.venv/bin/python` cannot import pytest (proved by
    the probe's marker line, not by an exit code alone); before,
    such repositories stopped with `invalid` → ABORT.
  - How to tell if you are affected: run these in the repository root. Any
    output means you are affected; then read each hit with the table of the
    design document (`skill:` values, frontmatter `name:`, slash commands,
    `skills/` paths and skill names in prose are old official names; step IDs
    such as `review-poll` in `id:` / `on:` / `--from` / `step=` are kept, and so
    are the incident cycle name `incident-review` and the maintainer-sweep
    folder `_watch/maintainer-sweep`; your own skills are kept).

    ```bash
    # (1) old official skill directories and Codex links
    for n in baseline-precheck grill-me herdr-kaji-launch i-dev-final-check i-doc-final-check i-doc-fix i-doc-review i-doc-update i-doc-verify i-pr incident-cycle incident-fix incident-investigate incident-report incident-review incident-verify issue-close issue-create issue-design issue-fix-code issue-fix-design issue-fix-ready issue-implement issue-review-code issue-review-design issue-review-ready issue-small-change-execute issue-small-change-review issue-start issue-verify-code issue-verify-design maintainer-sweep pr-fix pr-verify release-starter review-cycle review-poll review-starter-update run-watched series-create update-starter watch-triage review release; do ls -d ".claude/skills/$n" ".agents/skills/$n" 2>/dev/null; done
    # (2) old names that are not common words, in any form
    git grep -nE "(^|[^A-Za-z0-9_-])(baseline-precheck|grill-me|herdr-kaji-launch|i-dev-final-check|i-doc-final-check|i-doc-fix|i-doc-review|i-doc-update|i-doc-verify|i-pr|incident-cycle|incident-fix|incident-investigate|incident-report|incident-review|incident-verify|issue-close|issue-create|issue-design|issue-fix-code|issue-fix-design|issue-fix-ready|issue-implement|issue-review-code|issue-review-design|issue-review-ready|issue-small-change-execute|issue-small-change-review|issue-start|issue-verify-code|issue-verify-design|maintainer-sweep|pr-fix|pr-verify|release-starter|review-cycle|review-poll|review-starter-update|run-watched|series-create|update-starter|watch-triage)([^A-Za-z0-9_-]|$)" -- . ':!CHANGELOG.md' ':!draft/' ':!docs/adr/' ':!docs/rfc/'
    # (3) the common-word names review / release where a name is written
    git grep -nE "(skill|name): *[\"']?(review|release)[\"']? *(#.*)?$|(^|[^A-Za-z0-9_./-])/(review|release)([^A-Za-z0-9_-]|$)|skills/(review|release)([^A-Za-z0-9_-]|$)|\`(review|release)\`" -- . ':!CHANGELOG.md' ':!draft/' ':!docs/adr/' ':!docs/rfc/'
    ```

    Also check that the `test` and `commit` lines of your `AGENTS.md` give a
    command, for example `- commit: run pnpm lint && pnpm test before every commit`.
  - What to do (keep your own skills; leave no old official directory or link):
    1. For each directory found by (1), compare it with the previous official
       skill: `diff -r .claude/skills/<old> <kaji v0.30.0>/.claude/skills/<old>`.
       No difference means an unmodified official skill; a difference means a
       customised official skill or your own skill with the same name. If it
       is your own skill, leave it (the new names start with `kaji-`, so they
       no longer collide).
    2. Unmodified official skills: delete the old directory, then copy the new
       `kaji-*` directories and workflow YAML from this release. Copying over
       the old tree is not enough, because the old directory would stay.
    3. Customised official skills: `git mv` the directory to the new name and
       fix the frontmatter `name:`, the YAML `skill:` values and the
       references between skills with the same rule (prefix `kaji-` once;
       `kaji-run-verify` and `show-and-grill` are excluded). Move quality gate
       commands you wrote into the skill to the `test` / `commit` lines of
       `AGENTS.md`. The pull request of #669 shows the full diff.
    4. Codex links: delete only the `.agents/skills/<old>` links that point to
       the official directories moved in step 2 or 3, and create them again
       with the new names. Leave links that point elsewhere.
    5. Run (1)–(3) again; only your own skills may remain.
  - Runs started with the old names: finish them in the old checkout. In the
    updated checkout, start a new run (`--from` still takes the same step IDs,
    and resume restrictions now match `kaji-issue-start` / `kaji-i-pr` /
    `kaji-issue-close`).

### Added

- **`kaji update` brings the official assets that `kaji init` copied up to the
  installed kaji, keeping your edits** (#673). It compares
  `.kaji/manifest.json` (the previous distribution), the working tree, and the
  bundled assets: unedited workflows, skills, agent definitions, kaji docs, and
  `.agents/skills/<name>` links are updated or removed when retired, new ones
  are added where nothing exists, and files that already match are not
  rewritten. Any conflict (edited, deleted, occupied, wrong kind, invalid
  parent), a missing or broken manifest, or a manifest path outside the managed
  areas stops the whole update before anything is written (exit 1).
  `--dry-run` shows the plan; applying asks on a terminal, and `--yes` is the
  only way to apply without one. The manifest is rewritten last, only after the
  writes and the workflow validation succeeded, so a rerun after a failure
  applies only the rest. Settings, your own skills and documents, and GitHub
  labels are never touched. `kaji doctor` now suggests `kaji update --dry-run`
  when the manifest records another kaji version. Guide:
  `docs/guides/adopting-kaji.md` § Updating kaji's assets.
- **`kaji init` adopts kaji in an existing GitHub repository** (#584). The
  first time, it installs the bundled official workflows, skills, agent
  definitions and `.agents/skills` links, `.kaji/config.toml` (GitHub
  repository guessed from the git remote, bundled profiles),
  `.kaji/manifest.json` and two `.gitignore` files, saves your profile in the
  untracked `.kaji/config.local.toml`, and offers to create the missing GitHub
  labels. In a repository where kaji is already adopted (a team member's clone,
  or one made from the starter) it keeps the shared files and only sets your
  profile. It never overwrites or deletes files: if kaji is partly installed or
  a file is in the way, it lists the paths and stops before writing anything.
  `--dry-run` shows the local and GitHub changes only; without a terminal,
  `--profile` (and `--remote` when remotes disagree) are required and labels
  are created only with `--setup-labels`. It never commits or pushes. Guide:
  `docs/guides/adopting-kaji.md`.
- **`kaji doctor` shows whether a repository is ready for kaji and how to fix
  it, without changing anything** (#671). It checks Git, the GitHub remote,
  `gh` (2.50.0 or newer) and its authentication, the required labels, the
  official workflows and skills for every profile, the configuration, the
  agent CLIs of your profile, uncommitted shared files and `AGENTS.md`, and
  prints OK / WARN / NG with the reason and the next step. It writes no files,
  changes nothing on GitHub, never prints secrets, and runs external commands
  with a time limit. Exit 0 means no NG; exit 1 means at least one NG
  (including outside a repository, broken settings and network failures).
- **`INSTALL.md` and the bundled `/kaji-onboard` skill let an AI agent adopt
  kaji in an existing repository** (#672). `INSTALL.md` is self-contained: the
  agent surveys the repository read-only, installs kaji, previews and runs
  `kaji init`, checks with `kaji doctor`, then commits, pushes, creates the
  first Issue and starts the first `kaji run`, asking for approval before each
  external change. When `AGENTS.md` / `CLAUDE.md` do not give the `test` /
  `commit` procedures, `/kaji-onboard` reads the Makefile, `package.json`,
  `pyproject.toml`, CI and documents and proposes the smallest `AGENTS.md`
  lines with their sources and a diff; it asks instead of inventing a command,
  writes only what you approve, and never commits. Guide:
  `docs/guides/adopting-kaji.md` § Adopting kaji with an AI agent.
- **The wheel and sdist ship the official workflows, skills, and an
  initialization-only profile template** (#670). The build selects
  `.kaji/wf/official/*.yaml`, the official dev / docs / incident skills, the
  filing, requirements-interview and PR-review skills, `_shared`, the review
  agent definitions, and the kaji documents those skills instruct reading
  (installed under `.kaji/docs/`) with one allowlist,
  `kaji_harness/distribution/allowlist.toml`. Starter maintenance, Herdr,
  release, maintainer-only and custom skills are not shipped. The profile
  template holds only the `default`, `claude-only` and `codex-only` tier tables
  of kaji's own `.kaji/config.toml`. The internal API
  `kaji_harness.distribution.load_bundle()` reads the installed copy (the
  entry point for the upcoming `kaji init`, #584); an editable install has no
  bundle. `kaji validate`, `kaji run` and resumes never read the template, so a
  repository without `[profiles]` still fails (ADR 014 revision).
  `make check` stops on an unclassified skill, workflow or document, a broken
  reference, or a forbidden skill; `make verify-packaging` and the PyPI publish
  workflow check that the sdist and the wheels ship identical assets. The build
  now also requires `pydantic>=2` (`[build-system] requires`). See
  `docs/dev/distribution.md`.

### Changed

- **Codex model assignments of kaji's profiles** (#674). Every `routine` tier
  that used `gpt-6-luna` (`default`, `codex-only`, `thorough`,
  `thorough-swapped`) now uses Codex `gpt-6.1-terra` / `medium`. In
  `thorough`, `check-strong` and `check-standard` now use Codex
  `gpt-6.3-astra` / `medium` and `create-standard` uses Claude Opus / `high`.
  The profile template shipped in the wheel (#670) carries the new `default` /
  `codex-only` values. The workflow guides and the configuration reference
  follow.

## [0.30.0] - 2026-12-13

### Added

- **`/maintainer-sweep` sweeps follow-up and incident Issues with
  approval** (#546). The maintainer starts it by hand outside a workflow. A
  deterministic script (`python -m kaji_harness.scripts.maintainer_sweep
  collect` / `table` / `apply`) collects every open follow-up Issue and every
  open incident Issue, decides whether each follow-up can be checked yet, and
  validates the judgements. The maintainer sees one table with the op list and
  every comment body and approves it once; only then `apply` writes in a fixed
  order (evidence comment → item checks → close → `state:done`; for incidents,
  grounds comment → label change → close), checks `updated_at` and the body
  hash right before each write, and records each op so a stopped run resumes
  only the remaining ops. There is no way to write without approval.
- **`kaji watch send-continue`** (#661). Sends `continue` + Enter to a step
  pane only after claiming a slot in the attempt's shared
  `continue-ledger.json`, the same ledger the runner uses for its
  provider-error resends. Exit 6 means the ledger refused the claim and
  nothing was sent. `/watch-triage` now sends `continue` through it.
- **`/watch-triage` never approves a dangerous-operation or permission
  screen** (#656). On such a screen it does not approve, does not refuse to
  recover automatically either, and hands the run to the maintainer without
  stopping it. A contract test pins the rule.

### Fixed

- **The Herdr runner recovers a Claude agent stopped at a provider error**
  (#661). When `terminal.log` has not grown for 120 seconds and the screen is
  the `❯ Resend your message to try again` prompt after an `API Error` line
  (Claude only, pane ownership and `agent_status` `idle` / `done` checked),
  the runner resends `continue` up to 3 times per attempt (shared with
  `/watch-triage`). If the agent does not resume, the step ends early with a
  transient `CLIExecutionError` (triaged as `dispatch_failure`, recoverable
  candidate) instead of waiting for the step timeout. `pane-metadata.json`
  gets `provider_stall`.
- **Herdr preflight diagnoses a stale `HERDR_PANE_ID`** (#659). A
  `pane_not_found` from `herdr pane current` now names the ID, the likely
  cause (a stale ID inherited from a long-lived process such as Codex's
  shared app-server daemon) and the workarounds, and creates no pane. When the
  pane exists but kaji does not run under it, kaji logs a warning. The
  `herdr-kaji-launch` skill checks that the caller pane exists before
  splitting.
- **The terminal recorder docs match the `recording` state's real meaning**
  (#648). ADR 007, the CLI guide (en/ja) and the recorder docstring now say
  that `terminal.log.state` stays `recording` when the Herdr pane is closed
  from outside. Runtime behavior and state values are unchanged.

### Changed / Docs / Internal

- The Python Starter guide (en/ja) and the starter-sync runbook match the
  published `kaji-v0.29.0` snapshot (#650).
- The incident label guide and workflow guide (en/ja) describe closing an
  incident after handing the fix or further investigation to another Issue,
  and limit `resolved` to a permanent fix (#653).
- `starter-fix` is a managed label in `.github/labels.yml` (#645).

## [0.29.0] - 2026-12-12

### Added

- **`/run-watched` continues a stopped series** (#639). `run_watched plan`
  accepts a `state:planned` Issue that is still pending in a stopped series
  (and in no running series) as a continuation instead of excluding it,
  shows it in the plan, and always asks for approval. When no profile is
  specified, the member takes the profile from the stopped series' YAML
  (`profile_origin: previous_series`); a `:<profile>` suffix still wins.
  `execute` checks again that the continuation is still valid before it
  changes anything. The stopped series' `state.json` and YAML are only read.
- **`run_watched execute` runs from a linked worktree of the default
  branch** (#640). Stage 0 no longer requires the main checkout
  (git-dir == common-dir); checking out the default branch is enough, so the
  `main/` worktree of a bare-repo layout can run `execute`. Feature branches
  and a detached HEAD still exit 2.

### Fixed

- **Each series member runs with the profile chosen for it** (#638). A
  series member can name a `profile`, and `run_watched plan` /
  `series_generate` accept `<workflow>[:<profile>]` per Issue. The profile
  decided at start is recorded in the series state and every child
  `kaji run` gets `--profile`, so the profile shown before the run is the one
  that runs. On `--resume` the order is parent `profile.json` > state record >
  member profile > config. `validate-series` and `--dry-run` show each
  member's profile and where it came from. States written by 0.28.0 still
  resume.

### Changed / Docs / Internal

- The `run-watched`, `watch-triage`, and `series-create` skills, the watch
  guide, failure recovery, configuration, ARCHITECTURE, and the label notes
  (en/ja) describe per-member profiles, continuations, and linked worktrees
  (#638, #639, #640). `/series-create` no longer treats `thorough` as a
  workflow variant.

## [0.28.0] - 2026-12-07

### BREAKING CHANGE

- **Agent prompts and harness reports are in English, and the output language
  is a setting** (#582). The prompt the harness gives an agent step
  (`prompt.txt`) is now in English and carries the context variable
  `output_language` and an `## Output language` section. Agents write Issue
  comments, Issue / PR bodies, design documents, and verdict text in the
  language set by the new `[output] language` key of `.kaji/config.toml`
  (BCP 47 style tag, default `en`, not overlaid). Reports the harness writes
  itself (start report, failure triage, incident Issues, baseline check, and
  so on) are always in English. `kaji config output-language` prints the
  effective value for skills started by hand.
  - What breaks: without `[output]`, agent artifacts and harness reports that
    used to be Japanese are now English.
  - How to tell if you are affected: `grep -n '^\[output\]' .kaji/config.toml`
    prints nothing.
  - What to do: add `[output]` and `language = "ja"` (or your language) to
    `.kaji/config.toml`.
- **The root `CLAUDE.md` is removed; agent instructions live only in
  `AGENTS.md`** (#582). `AGENTS.md` is now in English and includes the
  Claude Code rules that used to be in `CLAUDE.md` (no auto-memory, no Serena
  in Claude Code, the skill table). Skills and subagent definitions are now
  written in English.
  - What breaks: a Claude Code that does not read `AGENTS.md` gets no
    instructions for this repository. Claude Code reads it from v2.1.277
    (v2.1.281 for some sessions, such as Amazon Bedrock or telemetry
    disabled), and with the default `claude-md-or-agents-md` setting it does
    not read `AGENTS.md` when a `CLAUDE.md` (including `CLAUDE.local.md` and
    `.claude/CLAUDE.md`) exists in the working folder or above.
  - How to tell if you are affected: `claude --version` is older than
    2.1.277 (2.1.281 for those sessions), or
    `ls CLAUDE.md CLAUDE.local.md .claude/CLAUDE.md` (also in parent folders)
    finds a file while Project instructions in `/config` is
    `claude-md-or-agents-md`.
  - What to do: update Claude Code, and remove the extra `CLAUDE.md` or set
    Project instructions to `claude-md-and-agents-md`. See README §
    Prerequisites.
- **The route line of the Pre-Handoff Review comment is now
  `- **Route**:`** (#582). `issue-implement` and `kaji-code-reviewer` write
  `- **Route**:` instead of `- **経路**:`, whatever the output language is.
  `issue-review-code` Step 1.4 still reads the old `- **経路**:` line in
  existing comments.
  - What breaks: a tool or script of your own that greps Pre-Handoff Review
    comments for `- **経路**:` misses new comments.
  - How to tell if you are affected: search your own scripts for `経路`
    (for example `grep -rn '経路' <your scripts>`).
  - What to do: match `^- \*\*(Route|経路)\*\*:` instead.
- **Workflow steps declare a `tier`, and profiles pick the agent, model, and
  effort** (#612, [ADR 014](docs/adr/014-workflow-step-tier-profiles.md),
  supersedes ADR 011). A step writes either `tier:` only, or all of `agent`,
  `model`, and `effort`. `[profiles.<profile>.tiers.<tier>]` in
  `.kaji/config.toml` maps each tier to `{ agent, model, effort }`. Choose the
  profile with `kaji run --profile <name>` or `[execution] profile` in
  `.kaji/config.local.toml` (which can only select, not define, profiles);
  otherwise the profile named `default` is used. `kaji validate` checks every
  profile (or only `--profile`) and `--show-resolved` prints the resolved
  table; `kaji run` prints the same table at start and writes
  `runs/<run_id>/profile.json`. Automatic resumes (`kaji recover`,
  `kaji watch retry`, series `--resume`) pass the recorded profile name on.
  kaji's official `dev` / `docs` / `incident` and custom `dev-small` /
  `starter-sync` workflows use the tiers `create-strong`, `create-standard`,
  `check-strong`, `check-standard`, and `routine`. The variants
  `dev-thorough`, `dev-thorough-codex`, `docs-codex`, and
  `docs-thorough-codex` are removed (and the `wf:dev-thorough` label); use the
  profiles `thorough`, `thorough-swapped`, `swapped`, or `codex-only` instead.
  The `implement` step of `dev` now has a 6000-second timeout.
  - What breaks: a step that sets only some of `agent` / `model` / `effort`
    fails to load. Adopting the new official YAML without `[profiles]` fails
    with `[profile default] ... no profile is selected`. A resumed step whose
    saved session was created before this change, or by a different agent
    than the step now resolves to, stops before the agent starts
    (`SessionAgentMismatchError`).
  - How to tell if you are affected: `kaji validate .kaji/wf/**/*.yaml`
    reports `write either 'tier' only or all of 'agent', 'model' and
    'effort'`, or `tier` errors that name a profile.
  - **Migration**: complete partial steps with all three keys (or switch them
    to `tier:`). Before taking the tier-based official YAML, add a
    `[profiles.default.tiers]` table with the five tiers to
    `.kaji/config.toml` (see `docs/reference/configuration.md`). Replace
    `.kaji/wf/custom/dev/dev-thorough.yaml` and the other removed variants
    with the official workflow plus `--profile` / `[execution] profile`. For a
    stopped resume, re-run from the session's origin step with
    `kaji run <workflow> <issue> --from <step>`.

### Fixed

- **`kaji pr reviews` and `kaji pr review-comments` return every page**
  (#597). Both commands fetch and combine all GitHub API pages before
  applying `--json` / `--jq`, so reviews and inline comments beyond the first
  30 are no longer dropped. `pr-fix` and the shared review guidance no longer
  stop at 30 items.
- **Watch, series, triage, and retry tabs open in the launching pane's
  workspace** (#627). kaji records the Herdr workspace of the pane that
  started `kaji watch` / `/run-watched` and passes it to series members,
  events, and retries, instead of using the workspace selected on screen. A
  tab with the same name in another workspace is no longer reused.
- **`issue-close` and `skill-tmp-resolve` select the default-branch checkout
  safely** (#602, #608). Step 5.6 and the shared `skill-tmp-resolve` read
  `git worktree list --porcelain -z`, so a worktree path that contains a
  newline is no longer mistaken for another checkout. Steps 2, 4, and 5.6
  receive the default branch name through a quoted here-document and map
  control characters and `:` before it reaches the shell, so names that
  contain `'` or a line matching the here-document terminator no longer run
  as commands. When no checkout can be selected, nothing is deleted or
  created.
- **`issue-close` counts follow-up markers only on whole lines** (#618). A
  marker quoted inside a sentence of the parent or follow-up Issue no longer
  makes the skill `ABORT`; a trailing CR is tolerated.
- **README links work on PyPI** (#615). File, directory, and in-page links
  in `README.md` use absolute GitHub URLs, and
  `tests/test_readme_links.py` keeps them that way.
- **`make verify-docs` checks heading anchors the way GitHub renders them**
  (#624). Headings are extracted from rendered Markdown (code blocks, inline
  code, and comments no longer produce anchors; setext and HTML headings do)
  and slugs follow GitHub's rules, so links to anchors that do not exist on
  GitHub are reported. The 21 links that relied on the old slugs are fixed.

### Changed / Docs / Internal

- Workflow Codex models move to `gpt-6.1-sol` (Sol steps) and `gpt-6-astra`
  (Astra steps) in `.kaji/wf/official/` and `.kaji/wf/custom/` (#622).
  Agents, effort, transitions, and the `gpt-6-luna` steps are unchanged; the
  assignment table in `docs/dev/workflow_guide.md` is updated to match.
- kaji's documents (except ADRs and RFCs) are now written in English, with
  the Japanese versions kept as `.ja.md` and language switch links (#583).
  `docs/README.md` describes the translation policy.
- The README opening is restructured so a first-time reader can decide to try
  kaji from the first screen, and the new `docs/reference/stability.md`
  states what may change before 1.0 (#581).
- `docs/reference/configuration.md` documents `kaji config provider-type` and
  `kaji config artifacts-dir` (#630).
- The `show-and-grill` skill (v0.2.0) is vendored as an alternative to
  `grill-me` that shows a page of figures and tables for each question.
- `i-dev-final-check` Step 7.5-1 detects the design document attachment with
  a one-line whole-line `grep` again (#621).

## [0.27.0] - 2026-11-29

### Added

- **Shared rebuttal rules for review cycles** (#591). The new
  `.claude/skills/_shared/rebuttal.md` defines when a fix-side skill may
  rebut a review finding instead of fixing it, what the rebuttal must record
  (a disposition table per finding), and how the verify side judges each row.
  The fix / verify / final-check skills of the dev, docs, incident, and PR
  review cycles, and `issue-design` / `issue-implement` / `i-doc-update` on
  re-entry, now follow it. From the second `BACK` on, final-check skills limit
  the reasons they may send work back for.
- **`kaji config default-branch`** (#589) prints the effective
  `provider.github.default_branch` (overlay applied; `main` when unset).
  Manually invoked skills such as `/pr-verify`, which do not receive the
  harness-injected `[default_branch]`, use it.

### Fixed

- **A Herdr agent pane that disappears during the verdict wait is handled as
  a step failure** (#579). When `process-info` reports the pane as missing,
  the runner confirms it with `pane get`, then fails the actual workflow step
  with the session resolved and diagnostics written to `pane-metadata.json`.
  If `terminal.log` ends with the agent's interruption, the failure is
  classified as the new cause `agent_pane_interrupted`
  (`AgentPaneInterruptedError`): no incident is recorded, the decision is
  `comment_only`, and `kaji recover --retry-failed-step` /
  `kaji run-series --resume` are not refused on the cause. Other
  disappearances stay `dispatch_failure` and are recorded as incidents.
- **`issue-close` resolves the default-branch checkout in every shell block**
  (#593). Each block finds the checkout of the default branch on its own,
  including in bare repository layouts, and stops when it is missing or
  ambiguous, instead of relying on the working directory of an earlier
  block.
- **`pr-verify` runs `kaji pr resolve-thread` again** (#589). Step 3.5
  redirected stderr to an unset variable, so the redirection failed and the
  command never ran. The block now creates its own stderr file and reports
  the CLI exit code. `issue-close` also reports `watch_labels_result` in its
  PASS tables and in the ABORT verdict.
- **`kaji watch retry`, `/run-watched` and `run-series` launch the running
  kaji, not the `kaji` on `PATH`** (#590). The `kaji recover` command that
  `kaji watch retry` runs in the `kaji-retry-<issue>` tab, the
  `validate-series` / `run-series --dry-run` checks and the
  `kaji-series-<id>` tab command of `run_watched execute`, and each
  `kaji run` member that `run-series` starts used to begin with a bare
  `kaji`. New Herdr tabs do not inherit the caller's `PATH` or venv, so they
  ran whichever `kaji` came first on `PATH` (for example a global tool of
  another version) or failed when none was there. These commands now start
  with the running Python (`sys.executable`) and load `kaji_harness` from
  the same source root as the parent process; the arguments from the
  subcommand onward are unchanged. If the running Python cannot be
  determined, `kaji watch retry` and `run_watched execute` exit 2 and
  `run-series` exits 3 before recording or launching anything.

- **`kaji pr review-poll` falls back at once when the bot review fails**
  (#572). When the bot's `codex-review-state:v1` reports a `code_review` or
  `security_review` as `status: "failed"` for the current PR head (full SHA
  match), review-poll now returns `BACK_FALLBACK` as soon as it observes the
  failure, and the workflow moves to the independent `review` step. Before, a
  remaining bot `eyes` reaction kept the poll in progress until
  `IN_PROGRESS_TIMEOUT_SEC` (1800 s) and the run ended with `ABORT`, stopping
  sequential series. The poll ignores `has_any_findings` on a failed review.
  A `completed` review with findings on the current head still takes
  priority with `RETRY`, and `failed` states for older heads do not trigger
  fallback.

### Changed / Docs / Internal

- Workflow Codex models were upgraded in `.kaji/wf/official/` and
  `.kaji/wf/custom/` (model IDs:
  [8a65c43](https://github.com/apokamo/kaji/commit/8a65c434e82f02d2b204f85b0f17e744fa3260fa));
  the assignment table in `docs/dev/workflow_guide.md` is updated to match.
- README / README.ja describe how to update kaji, and the release runbook
  and `/release` skill verify the published version with
  `uvx kaji@X.Y.Z --version` (#588).

## [0.26.0] - 2026-11-28

### Added

- **Series monitoring with `kaji watch`** (#543). `kaji watch` monitors the
  Issues queued in a series without an LLM: every poll (180 s) it recomputes
  each Issue's `state:*` label from `kaji status` facts and fixes only the
  difference on GitHub. When a run stops (`aborted` / `pane_idle` /
  `log_stall`), it posts a report comment, sends an optional external
  notification (`notify_command`), and opens the `/watch-triage` skill in a
  new Herdr tab. Subcommands: `start`, `status`, `once [--dry-run]`,
  `record`, `retry`, `events`. The feature is **opt-in**: it works only in
  repositories that declare a `[watch]` table in the tracked
  `.kaji/config.toml`; the six `state:*` contract labels must exist on
  GitHub (kaji does not create them). See `docs/cli-guides/watch.md`.
- **`/run-watched` skill** (#543): the entry point that queues the
  maintainer-specified Issues as a series, labels them `state:planned`,
  resolves each Issue's workflow from its `wf:<name>` label, and launches the
  series under `kaji watch`.
- **`issue-close` manages `state:*` labels in `[watch]` repositories**
  (#543). After closing, it adds `state:done` and removes the other
  `state:*` labels; a follow-up Issue gets `state:needs-maintainer`. Both go
  through `python -m kaji_harness.scripts.watch_labels`, which prints
  `watch labels: skipped (no [watch])` and does nothing in repositories
  without `[watch]`.
- **Bounded automatic recovery in `/watch-triage`** (#545). `/watch-triage`
  may undo exactly five kinds of stop without the maintainer's approval:
  `continue-sent` (transient provider error), `wait` (usage limit with a
  reset time), `dialog-answered` (trust / import dialog for a path inside the
  checkout or a worktree), `question-answered` (agent question of class 1 or
  2), and `retry-sent` (environment-caused member failure, via
  `kaji watch retry` → `kaji recover --retry-failed-step`). Each action is
  recorded first and counted against a per-unit limit; `kaji watch record` /
  `retry` exit 5 when the limit is reached. `kaji watch recoveries` lists the
  records. Any other recovery still needs the maintainer's approval.
- **`kaji status` facts are available as a library query**
  (`kaji_harness.runstate.query`, #543), the same path `kaji watch` uses. The
  `kaji status --json` output is unchanged.

### Changed / Docs / Internal

- New label groups `state:*` (6) and `wf:*` (4) in `.github/labels.yml` and
  `docs/dev/labels.md` (#543).
- The kaji repository itself declares `[watch]` in `.kaji/config.toml`.
- New guides: `docs/cli-guides/watch.md` / `watch.ja.md`; `[watch]` in
  `docs/reference/configuration.md`; workflow guide, architecture, and
  README updated (#543, #545).

## [0.25.0] - 2026-11-15

### BREAKING CHANGE

- **`issue-fix-ready` reads the review-ready verdict only from the
  `step=review-ready` verdict marker** (#547). It used to search the Issue
  comments for the latest `## レディネスレビュー` heading. It now takes the
  latest comment whose first line starts with
  `<!-- kaji-verdict: step=review-ready `, checks the whole line against the
  marker grammar of `kaji_harness/providers/markers.py` (including duplicate
  meta keys), and continues only when that latest marker is valid and its
  status is `RETRY`. There is no fallback to the heading search.
  - **Broken contract**: a review-ready comment without the marker is no
    longer accepted as input; `issue-fix-ready` stops with `ABORT` and does
    not edit the Issue body. It also stops with `ABORT` when the latest
    `step=review-ready` marker is malformed, and does not fall back to an
    older valid `RETRY`.
  - **How to check whether you are affected**: (a) for an Issue in progress,
    look at the first line of the latest review-ready comment; if it is not
    `<!-- kaji-verdict: step=review-ready status=... -->`, the Issue is
    affected. (b) In a repository with customized skills, you are affected if
    your `issue-review-ready` posts its comment without
    `--verdict-step review-ready --verdict-status`, or your `issue-fix-ready`
    still searches for the heading.
  - **Migration**: add `--verdict-step review-ready --verdict-status <STATUS>`
    to every `kaji issue comment` in your `issue-review-ready`, and replace
    Step 1 of your `issue-fix-ready` with the upstream version. To port the
    change, see the diffs of commit `892d136` (markers in the producers and
    the marker-based Step 1) and commit `ec2e685` (Step 1 stops with `ABORT`
    when `kaji` or `jq` exits non-zero, and discards partial output). For
    an Issue in progress, re-run `issue-review-ready` so that a marked
    review-ready comment exists. No compatibility fallback is provided.
- **`kaji run-series --resume` resumes failed or interrupted members from
  their failed step** (#540).
  - **Broken contract**: resuming a member no longer restarts its workflow
    from the first step. A safety-gate refusal stops the series with exit 1.
  - **How to check whether you are affected**: search scripts and workflow
    instructions for `run-series --resume`; any caller relying on earlier
    steps being repeated after a member failure is affected.
  - **Migration**: let `--resume` retry the failed step when earlier work
    should be preserved. If the whole workflow must run again, start a new
    series run explicitly after reviewing its side effects. See #540 for the
    safety-gate and recovery behavior.

### Fixed

- **The judgment comments of ten more skills carry the verdict marker**
  (#547). `issue-review-ready`, `issue-fix-ready`, `issue-fix-design`,
  `issue-verify-design`, `issue-fix-code`, `issue-verify-code`,
  `i-doc-update`, `i-doc-review`, `i-doc-fix`, and `i-doc-verify` now always
  pass `--verdict-step <step id> --verdict-status <STATUS>` to
  `kaji issue comment`, including for `PASS`, so the first line of the comment
  is `<!-- kaji-verdict: step=<step id> status=<STATUS> -->`. Without it,
  the runner's comment fallback kept these work reports as candidates for
  every step, and `kaji issue resolve-verdict --step <step id>` could not find
  them. `i-doc-review`, `i-doc-fix`, and `i-doc-verify` now have an explicit
  comment command and template instead of a prose instruction. The starter
  repositories get these skill changes through the next starter sync.
- **The comments of `i-doc-final-check`, `issue-start`, and `issue-close`
  carry the verdict marker** (#554). `i-doc-final-check` (the `final-check`
  step of the docs workflows) now posts its result with an explicit
  `kaji issue comment --verdict-step final-check --verdict-status <STATUS>`
  for every status, including `BACK`. `issue-start` and `issue-close` post
  their report only on success, with `--verdict-step start` /
  `--verdict-step close` and `--verdict-status PASS`. `issue-start` now has an
  explicit comment command instead of a report template only. Without the
  marker, these comments stayed candidates for every step in the runner's
  comment fallback, and `kaji issue resolve-verdict --step final-check`
  could not find the final-check judgment.
- **Agent verdicts are validated and published atomically** (#568).
  `kaji verdict publish` checks the current attempt's status and required
  fields, serializes the YAML, and creates the artifact without overwriting
  an existing verdict. It respects the caller's umask.
- **`issue-start` creates worktrees from the fetched remote default branch
  and supports safe reruns** (#549, #569). The start operation now runs in
  one process, verifies an existing worktree before reuse, and aborts on
  path, branch, or symlink conflicts.
- **`review-poll` accepts a completed Codex security review with null
  findings only after independent checks pass** (#557). It rejects
  unresolved bot threads and non-summary bot comments; approval evidence
  uses schema v3.
- **Workflow recovery and diagnostics are more reliable**: `issue-close`
  preserves reviewed SHAs and follow-up Issue IDs across shell calls
  (#537, #551); skills use per-Issue temporary paths (#548); interactive
  resume closes holder panes before launch (#532); Herdr error reports
  retain their cause (#527, #560); and verdict examples use valid YAML
  (#536). The fallback review approval source is clarified (#523).

### Added

- **`kaji status [--json] <issue>...` / `kaji status [--json] --series <id>`**
  reports run and series state from local artifacts (#540): the latest run, whether
  it is running, ended (with the `workflow_end` status) or vanished (no
  `workflow_end` and no live process), the failed step and attempt, the failure
  cause, worktree / branch, the step's Herdr pane, and the series top-level and
  member status. `--json` emits schema v1 (see `docs/cli-guides/run-status.md`);
  unreadable artifacts become `null` fields plus `read_errors`, still with exit 0.
  The command is read-only. To tell a live run from a killed one, `kaji run` now
  writes `runs/<run_id>/process.json` and a launch record under
  `<artifacts>/<issue>/launches/` (written before the Issue is resolved; if it
  cannot be written, `kaji run` exits 3 before resolving the Issue).
- **`kaji recover <workflow> <issue> --retry-failed-step [--run-id <id>]`**
  retries a failed run once from its failed step after kaji checks the safety
  gates (#540). Refusal exits 4 with one `retry-gate: <name> ...` line per gate;
  otherwise the child's exit code is returned. No recovery budget, no GitHub
  writes; the request is recorded in the run's `recovery.json` (`retries`) and
  `run.log`. `recovery-chain.json` gains `chain_index` and `trigger`.
- **`kaji pr resolve-thread <pr> --comment <comment_id>`** resolves the GitHub
  review thread that contains an inline review comment (#528). The comment ID
  is the REST `id` that `kaji pr review-comments` returns and
  `reply-to-comment --to` takes; the thread root or any reply works. kaji finds
  the thread through GraphQL `reviewThreads` (all pages of threads and of each
  thread's comments) and calls `resolveReviewThread`. It prints one JSON line
  (`comment_id`, `thread_id`, `result`). An already-resolved thread succeeds
  with `result: "already_resolved"` and writes nothing. A comment that is not
  in any review thread of the PR exits 2; `viewerCanResolve: false`, `gh`
  failures, and unexpected responses exit 3. GitHub only; there is no
  unresolve command. `pr-verify` now resolves a thread when every earlier
  finding in it is confirmed fixed or its rebuttal is accepted, and leaves
  other threads open. A failed resolve is reported in the review comment and
  the completion report and does not change the verdict. The starter
  repositories get this `pr-verify` change through the next starter sync.
- **Follow-up Issues record when their completion should be checked**
  (#538).

### Changed

- **Series resume handles already-completed Issues and safety-gate failures**
  (#540). A member whose Issue was closed as completed
  outside the series is marked completed and the series continues; other closed
  states stop the series as before. The member resume goes through the same
  safety gates as `--retry-failed-step`; a refusal stops the series (exit 1) with
  `stop_reason` `member <issue> resume refused by safety gate: gates=<names>`.
- **ADR 013 records the decision for verdict comment publication and retry
  duplication** (#570).

## [0.24.0] - 2026-10-20

This release finishes two removals that were announced in v0.23.0: the tmux
interactive terminal backend and the legacy review-poll path, together with
approval evidence `schema_version: 1`. The Herdr backend gets a PTY-based
`terminal.log` again, `issue-close` now deletes the Issue's temporary
directory, and attempt temp paths are shorter so Unix sockets fit.

### BREAKING CHANGE

- **The review-poll legacy codex review markup path and approval evidence
  `schema_version: 1` are removed** (#478), after their deprecation in
  v0.23.0 (apokamo/kaji#473). `review-poll` now decides PASS / RETRY only from
  the `<!-- codex-review-state:v1 {...} -->` in the bot's review summary
  comment; the review body heading (`### 💡 Codex Review`) and the summary
  table (`Code Review` row) are no longer read, PR commits are no longer
  fetched for short-SHA matching, and the stderr deprecation warning is gone.
  PASS evidence is always `schema_version: 2`. The CLI arguments, exit codes,
  verdict format, and timeouts are unchanged.
  - **Broken contract**: a summary comment without `codex-review-state:v1`
    no longer produces PASS / RETRY. `review-poll` keeps waiting and ends
    through the existing timeouts: `BACK_FALLBACK` after
    `NO_REACTION_TIMEOUT_SEC` (60s) when no `eyes` reaction was seen, or
    `ABORT` after `IN_PROGRESS_TIMEOUT_SEC` (1800s) once `eyes` was seen.
    `issue-close` rejects `schema_version: 1` approval evidence as an I1
    violation (ABORT), and `load_evidence()` raises `ValidationError` for it.
  - **How to check whether you are affected**: look for
    `<!-- codex-review-state:v1` in the bot's review summary comment on a
    recent PR, and for `"schema_version": 1` in `review-poll-evidence.json`
    of review-poll attempts whose PR is not yet closed. If every summary
    carries the state and no open PR has v1 evidence, you are not affected.
  - **Migration**: nothing to change in kaji configuration; the state is
    emitted by `chatgpt-codex-connector[bot]`. For a PR approved with v1
    evidence before upgrading, re-run
    `kaji run <workflow> <issue> --from review-poll` to write v2 evidence
    before `issue-close`.
- **The tmux interactive terminal backend is removed** (#515, parent #466),
  after its deprecation in v0.23.0 (#475). Herdr is the only
  `interactive_terminal` backend; the headless runner is unchanged.
  `interactive_terminal_backend` and `--interactive-terminal-backend` remain
  but accept only `herdr`, which is now the default. The #475 deprecation
  warning is replaced by errors.
  - **Broken contract**: `interactive_terminal_backend = "tmux"` in
    `.kaji/config.toml` or `.kaji/config.local.toml` fails config loading
    with `ConfigLoadError` naming the file that defines it, for every
    `kaji run` including headless runs; `--agent-runner headless` /
    `--interactive-terminal-backend herdr` cannot override it.
    `--interactive-terminal-backend tmux` is a usage error (exit 2). With
    `agent_runner = "interactive_terminal"` and no backend set, kaji now
    uses Herdr and raises `HerdrSessionRequiredError` when run outside a
    Herdr pane (no fallback). `TmuxSessionRequiredError` is no longer
    raised; past run artifacts with that type name are still classified as
    `user_precondition_error`.
  - **How to check whether you are affected**: run
    `grep -nE 'interactive_terminal_backend|agent_runner' .kaji/config.toml .kaji/config.local.toml`
    and search your scripts for `--interactive-terminal-backend` and
    `--agent-runner interactive-terminal`. A representative `kaji run`
    confirms it: an affected config fails at config loading and names the
    file.
  - **Migration**: set `interactive_terminal_backend = "herdr"` (or remove
    the key) and run `kaji run` inside a Herdr pane, or use
    `agent_runner = "headless"`. Change or remove `"tmux"` in **both**
    `.kaji/config.toml` and `.kaji/config.local.toml`, and drop
    `--interactive-terminal-backend tmux` from scripts. See
    [Migrating from tmux](docs/cli-guides/interactive-terminal-runner.md#migrating-from-tmux).

### Added

- The Herdr backend now records `terminal.log` as raw PTY bytes through a
  kaji-owned Python PTY recorder, including alternate-screen output from
  Claude (fullscreen) and Codex, so abnormal-exit provider error diagnosis
  works again (#515, #476). `pane-metadata.json` reports
  `transcript_kind = "raw_pty_recording"`, `transcript_recorder_state`,
  `transcript_truncated` (`false` / `true` / `null`), `transcript_error`,
  and `transcript_bytes`; `transcript_revision` is `null`. The rendered
  `pane read` snapshot is no longer captured. The log has no size limit and
  contains everything printed to the agent's screen.
- **`issue-close` deletes the Issue's temporary directory** (#509). After
  the Issue is closed, a new step removes `<main checkout>/tmp/kaji/<issue_id>/`.
  When run through the harness it keeps the close step's own
  `KAJI_TMP_DIR` and its parent directory. If a safety condition is not
  met, the step skips the deletion. Either way the result goes into the
  completion report, and the verdict does not change.

### Fixed

- **Attempt temp directories are short enough for AF_UNIX sockets** (#508).
  Per-attempt temp directories are now numbered within the Issue:
  `<project_root>/tmp/kaji/<issue_id>/<NNNN>/`. Before, the long path made
  tools such as Chrome and Playwright fail to create Unix sockets
  (`sun_path` limit exceeded). Each attempt's `tmp_dir` is recorded in
  `run.log` (`step_start`) and `result.json` (`AttemptResult.tmp_dir`). If a
  Chrome-style socket path could still exceed the platform limit (Linux 107 /
  macOS 103 bytes), kaji emits a `tmp_dir_path_warning` and keeps
  dispatching. The old layout is ignored, not migrated.
- **`ScriptExecutionError` keeps the stderr cause line** (#516). The message
  used to hold only the first 200 characters of stderr. That dropped the
  failure cause, usually the last line, from `result.json`, `run.log`, and
  incidents, and unrelated failures shared one incident fingerprint. For
  `exec_script` and `exec:` failures, the message now carries a bounded
  summary built from the last non-empty normalized stderr line. The full
  stderr is still available.
- **`issue-close` follow-up Issues contain only the template body** (#520).
  The follow-up template file no longer has an explanatory heading, prose,
  or a code fence around the body, so agents can no longer paste them into
  the new Issue.
- **Skill shell examples no longer break when Claude Code substitutes
  arguments** (#524). Claude Code replaces `$0` / `$1` in `SKILL.md` with
  slash command arguments, and that broke commands in `issue-close`,
  `release`, and `review-cycle` when they were run by hand. These examples
  now use equivalent forms without `$<digit>` tokens. The restriction is
  documented in the skill authoring guide, and a static test enforces it.

### Changed

- Proposed ADR 012, which decides against adding a decision timestamp to
  `verdict.yaml`, with an evaluation of how option C tolerates missing data
  and of the limits of step scoping (#440).
- The configuration reference now cites `config.py` by symbol instead of by
  line number (#486).

## [0.23.2] - 2026-10-18

### Fixed

- **Headless agent CLI no longer inherits kaji's stdin** (#494). Child
  processes now receive `DEVNULL`, preventing Codex from waiting for EOF on
  an open parent pipe until the step times out. Added a regression test.
- **Codex skill preflight searches up to the Git repository root** (#489).
  When a step runs from a repository subdirectory, preflight now finds skills
  in parent `.agents/skills` directories. Symlink targets remain restricted
  to the repository root; workdirs outside a Git repository still use the
  immediate directory.

### Changed

- Documented the headless stdin behavior and Codex skill lookup boundary in
  the architecture and skill authoring guides (#494, #489).
- Recorded the Herdr full terminal transcript feasibility investigation and
  revised its follow-up recommendation to use the existing #466 child Issue
  (#476).

## [0.23.1] - 2026-10-18

This release lets starter sync carry fixes that exist only in a starter
repository, with no matching change in kaji itself. The kaji package and its
CLI are unchanged.

### Changed

- **Starter sync now includes starter-only fix Issues** (#490). Until now,
  `update-starter` and `review-starter-update` built their investigation set
  only from the kaji changes between two Releases, so a fix needed only in a
  starter (for example the CI failure in kaji-starter-typescript, #477) had
  no path into a starter Release. Both skills now also find open kaji Issues
  that have the `starter-fix` label and a body line
  `starter_repo: <owner/repo>` that matches the target starter exactly. They
  put each such Issue into one of the 3 categories. The reviewer rebuilds this
  set on its own and checks it against the updater's table. The
  starter-sync runbook documents the procedure and explains why this is not
  part of the `kaji starter` CLI decision. The tracking Issue v1 schema and the
  `kaji starter` CLI are unchanged.

### Internal

- Added a static test that checks the five starter-sync documents describe the
  discovery condition (`starter-fix` label + exact `starter_repo:` line) the
  same way (#490).

## [0.23.0] - 2026-10-17

This release removes the deprecated local provider, deprecates the tmux
backend of the interactive terminal runner, and makes review-poll read Codex's
machine-readable review state so it no longer misses reviews that start with an
HTML comment.

### BREAKING CHANGE

- **The local provider is removed** (#448), after its deprecation in v0.21.0.
  kaji now supports only the GitHub provider. `kaji local init`,
  `kaji sync from-github`, `kaji sync status`, and the official
  `.kaji/wf/official/local/` workflows (`dev-local.yaml` / `docs-local.yaml`)
  are gone, and skills no longer carry `provider_type == local` branches.
  `--commit` on `kaji issue ...` is still accepted and stays a no-op on GitHub.
  - **Broken contract**: `provider.type = "local"` (including from the
    `.kaji/config.local.toml` overlay) is now a configuration error (exit 2).
    `kaji local init` / `kaji sync from-github` / `kaji sync status` no longer
    exist. `requires_provider: local` in a workflow YAML fails validation
    (valid values are `github` / `any`). Local-format Issue IDs
    (`local-<machine>-<n>`, `<machine>-<n>`) and `.kaji/issues/` are no longer
    read; only `<n>` and `gh:<n>` remain. A `[provider.local]` table is
    ignored.
  - **How to check whether you are affected**: run `kaji config provider-type`
    and see whether it fails with exit 2, or run
    `grep -rnE 'type *= *"local"|requires_provider: *local' .kaji/`. No
    failure and no hits means you are not affected.
  - **Migration**: before upgrading, move any `.kaji/issues/` Issues you still
    need to GitHub Issues. Set `provider.type = "github"` and
    `[provider.github] repo` (see `docs/cli-guides/github-mode.md`), and remove
    `type = "local"` from `.kaji/config.local.toml`. Delete custom workflows
    with `requires_provider: local` or change them to `github`. An
    uncustomized starter only needs the starter update for this release; for
    customized skills, port the local-branch removals from the PR for #448.

### Deprecated

- **The tmux backend of the interactive terminal runner** is deprecated and
  will be removed in a subsequent release (#475, parent #466). Herdr becomes
  the only interactive terminal backend; the headless runner stays. In this
  release tmux still works unchanged. `kaji run` now prints a deprecation
  warning to stderr once per process when tmux is used by the interactive
  runner (explicitly or as the default), when the merged `[execution]` config
  explicitly sets `interactive_terminal_backend = "tmux"`, or when
  `--interactive-terminal-backend tmux` is given. stdout, exit codes, and run
  artifacts are unchanged.
  - **Broken contract**: after removal, `interactive_terminal_backend = "tmux"`
    in `.kaji/config.toml` or `.kaji/config.local.toml` (after the per-key
    overlay merge) fails config loading even for headless runs, and
    `--agent-runner headless` / `--interactive-terminal-backend herdr` cannot
    bypass it. `--interactive-terminal-backend tmux` is rejected. With
    `agent_runner = "interactive_terminal"` and no backend set, the default
    becomes Herdr, so `kaji run` must run inside a Herdr pane.
  - **How to check whether you are affected**: look for
    `WARNING: the tmux interactive terminal backend is deprecated` in the
    stderr of `kaji run`, or run
    `grep -nE 'interactive_terminal_backend *= *"tmux"|agent_runner *= *"interactive_terminal"' .kaji/config.toml .kaji/config.local.toml`
    and check scripts for `--interactive-terminal-backend tmux` and
    `--agent-runner interactive-terminal`. These searches only identify
    candidates: quoting, spacing, or dynamically built arguments may hide
    matches. Use the warning from a representative `kaji run` that reaches
    config loading and CLI override application to confirm its effective settings.
  - **How to migrate**: either switch to Herdr (install Herdr, set
    `interactive_terminal_backend = "herdr"`, and run `kaji run` inside a
    Herdr pane) or use the headless runner (`agent_runner = "headless"`). In
    both cases remove `interactive_terminal_backend = "tmux"` from both
    `.kaji/config.toml` and `.kaji/config.local.toml`. See
    `docs/cli-guides/interactive-terminal-runner.md#tmux-backend-deprecation`.
- **review-poll legacy codex review markup path** is deprecated and will be
  removed in the next release (apokamo/kaji#473, tracked in #478). When the
  bot's review summary comment carries no `<!-- codex-review-state:v1 {...} -->`,
  `review-poll` still decides RETRY from the review body heading
  (`### 💡 Codex Review`) and PASS from the summary table (`Code Review` row),
  and now prints a deprecation warning to stderr once when that path decides
  the result. Approval evidence written by this path stays `schema_version: 1`,
  and `issue-close` keeps accepting it during the deprecation period.
  - **Broken contract**: after removal, a summary comment without
    `codex-review-state:v1` will no longer produce PASS / RETRY, and
    `issue-close` will reject `schema_version: 1` approval evidence.
  - **How to check whether you are affected**: look for
    `kaji: deprecation: review-poll used the legacy codex review markup` in the
    review-poll step's `stderr.log`, or for `"schema_version": 1` in
    `review-poll-evidence.json`. No hits means you are not affected.
  - **How to migrate**: nothing to change in kaji configuration; the state is
    emitted by `chatgpt-codex-connector[bot]`. If your repository's summary
    comments still lack the state, report it on #478 before upgrading past
    the removal.

### Changed

- `review-poll` PASS through `codex-review-state:v1` saves approval evidence
  as `schema_version: 2` (`ReviewPollEvidenceV2`): `approval.review_state`
  records the summary comment and the observed `code_review` /
  `security_review` state, and `checks` drops `short_sha_matching_pr_commits`
  because the full SHA is matched directly. `issue-close` verifies v1 and v2
  with one jq program switched by `schema_version` (#473).
- Official workflow model assignments are corrected (#480):
  `.kaji/wf/official/dev.yaml` runs implement / fix-code / pr-fix on
  `claude / opus / high` again (implement / fix-code with `timeout: 3600`),
  routine steps (start / pr / close) use `gpt-6-luna`, and incident
  review / verify use `codex / gpt-6.1-sol`. The assignment rules are
  documented in `docs/dev/workflow_guide.md` § モデル割り当てルール.

### Fixed

- `review-poll` no longer misses a Codex review whose body starts with an HTML
  comment such as `<!-- codex-review-receipt:v1 -->`, which left the step
  `in_progress` until `IN_PROGRESS_TIMEOUT_SEC` (1800s) aborted it instead of
  returning RETRY (#473). The machine-readable `codex-review-state:v1` in the
  bot's summary comment is now the primary signal for both RETRY and PASS
  (full head SHA, `status`, `has_any_findings`; a head-bound
  `security_review` that is still running blocks PASS and one with findings
  returns RETRY). PASS still requires a later trusted bot `+1`. A state that
  is present but unparsable or of an unknown version returns `BACK_FALLBACK`
  immediately. Without the state, the legacy path now skips leading HTML
  comments before matching the review heading.

### Internal

- Split the interactive terminal runner into a dispatch module, shared helpers
  (`interactive_terminal_common.py`), and the tmux implementation
  (`interactive_terminal_tmux.py`), so the Herdr backend no longer imports the
  tmux module (#474).

## [0.22.0] - 2026-10-05

This release adds configurable design document paths and attempt-local temporary
directories, binds automated review approval to a PR's head commit, and fixes
workflow execution and Codex resume issues.

### BREAKING CHANGE

- **A codex step now requires `<workdir>/.agents/skills/<skill>/SKILL.md`**
  (#408). Preflight (`kaji run`, `kaji validate`, `kaji recover`, series
  loader) checks this path in addition to the canonical `paths.skill_dir`, and
  stops before launching Codex when it is missing, escapes the workdir, or the
  skill name contains `..`. `exec_script` skills are exempt.
  - **Broken contract**: a repository that ran codex steps without
    `.agents/skills` (Codex found the skill by searching files) now fails
    preflight.
  - **How to check whether you are affected**: run `kaji validate
    <workflow.yaml>` for each workflow with codex steps. A missing
    `<workdir>/.agents/skills/<skill>/SKILL.md` preflight error identifies an
    affected workflow.
  - **Migration**: for an uncustomized skill layout, copy the current skill
    links. Otherwise add `.agents/skills/<skill>` as a symlink to the canonical
    skill directory for each codex step, e.g. `.agents/skills/review ->
    ../../.claude/skills/review`. Check the effective workdir of each step;
    see #408 / PR #462 and `docs/dev/skill-authoring.md`.

### Added

- Added `[paths].design_dir` to configure where design documents live, with
  path validation, provider propagation, and `kaji config design-dir` for
  inspection. The default remains `draft/design` (#397).
- Added an attempt-specific directory under `tmp/kaji/` and injected
  `KAJI_TMP_DIR`, `TMPDIR`, `TMP`, and `TEMP` into exec, script, headless, tmux,
  and Herdr steps (#407).
- Bound `review-poll` approval to the current PR head SHA and saved structured
  PASS evidence for `issue-close` to verify. Head changes or ambiguous evidence
  now prevent approval (#429).

### Changed

- **`incident-*` skills now follow `[incident] kind_label`** (#457). The
  precondition guard of `incident-investigate` and `incident-review` no longer
  checks for a fixed `incident` label: it resolves `kind_label` from the tracked
  `.kaji/config.toml` (default `kaji:incident`) and checks that label. If the
  config cannot be read or `kind_label` is invalid, the skill aborts instead of
  falling back to the default. This removes the 0.21.0 restriction that a
  repository using the default names could not run the second-layer
  investigation. kaji's own repository now runs with the default label names
  (its `[incident]` override and the old-name `.github/labels.yml` entries are
  gone).
- The `dev-small` change step now aborts before implementation when the Issue's
  completion criteria cannot be met by that workflow. Its review and verify
  steps apply the same check (#444).

### Fixed

- Codex steps now invoke their skill explicitly with `$<skill>` instead of
  naming it in backticks, so Codex injects the skill rather than searching the
  filesystem for it. This applies to `codex exec`, `codex exec resume`, and the
  initial message of the interactive terminal runner (wrapper argument 10,
  `skill_invocation`). Claude and Antigravity prompts are unchanged (#408).
- Added the missing `.agents/skills/review` symlink so the `review` step of
  kaji's own workflows is discoverable by Codex (#408).
- Scoped verdict comment fallback to the current agent step. `exec` and
  `exec_script` steps no longer use comment fallback, so a prior step's comment
  cannot supply their verdict (#449).
- Applied one attempt deadline across prompts and headless, tmux, and Herdr
  execution, including retries and launcher waits (#421).
- Fixed Codex sandbox-policy resume to pass `-c sandbox_mode` because
  `codex exec resume` does not accept `-s`; new sessions still use `-s` (#458).

### Docs

- Added a migration guide for moving existing `incident` labels to the `kaji:`
  default names, with detection, in-place rename commands, ordering notes for
  label-sync automation, and recovery steps (#457; see
  `docs/dev/incident-labels.md` § 旧名からの移行手順).

### Internal

- Made the Herdr launcher cleanup regression test reliable with long temporary
  paths (#465).

## [0.21.0] - 2026-10-01

This release makes the incident label names configurable (with new `kaji:`
default names), consolidates starter-sync tracking into one Issue per starter,
adds the trial `dev-small` workflow, lets `kaji issue resolve-verdict` fall back
to run artifacts, and deprecates the local provider.

### BREAKING CHANGE

- **Default names of the failure-triage incident labels** now carry a `kaji:`
  prefix so that kaji workflow incidents are not confused with product
  incidents (#434). The eight labels are `kaji:incident`,
  `kaji:incident:investigating`, `kaji:incident:mitigated`,
  `kaji:incident:resolved`, `kaji:incident:cause:internal`,
  `kaji:incident:cause:upstream`, `kaji:incident:cause:environment`, and
  `kaji:incident:cause:transient`.
  - **Broken contract**: with no `[incident]` configuration, kaji files,
    searches, and transitions incident Issues with the new names. There is no
    compatibility lookup: the duplicate search does not match the old
    `incident` label, and the old `incident:cause:transient` label is not
    recognised as transient. A repository that keeps the old labels and the
    default configuration will file duplicate incident Issues, and GitHub
    rejects the request if a configured label does not exist (recording is
    fail-open, so triage continues with a WARNING).
  - **How to check whether you are affected**: you are affected if
    `.kaji/config.toml` has no `[incident]` section and the repository uses
    the old labels (`gh label list --search incident` lists `incident` or
    `incident:*` labels without the `kaji:` prefix).
  - **How to keep the old names**: add this to `.kaji/config.toml`:

    ```toml
    [incident]
    kind_label = "incident"
    initial_status_label = "incident:investigating"
    transient_label = "incident:cause:transient"
    ```

  - **Not migrated by this change**: existing labels and Issues are not
    renamed or migrated, and `.github/labels.yml`, the `incident-*` skills, and
    label docs still use the old names; the migration is tracked in a
    follow-up Issue. The `incident-investigate` skill's precondition guard
    checks for the old `incident` label, so a repository that adopts the new
    default names must not rely on that skill until the follow-up lands.

- **starter-sync tracking Issue body schema** has moved from a single
  `target_kaji_release:` field to the v1 `## Sync tasks` table schema, so that
  a managed starter's unfinished sync work is tracked in one open Issue per
  unfinished period instead of one Issue per kaji Release (#423).
  - **Broken contract**: `kaji starter tracking-plan` / `kaji starter
    task-plan` require the tracking Issue body's first line to be the
    `<!-- kaji-starter-sync: v1 -->` schema marker followed by a `## Sync
    tasks` table (`target_kaji_release` / `status` / `batch` / `result`
    columns). A body without the marker (the old single-`target_kaji_release:`
    schema) is rejected fail-loud (`decision: ABORT`, not silently accepted).
  - **How to check whether you are affected**: run
    `gh issue list --label starter-sync --state open --json number,body`
    and check whether any body is missing the
    `<!-- kaji-starter-sync: v1 -->` first line. The pre-existing #401 / #413
    / #419 tracking Issues use the old schema and are unaffected until they
    are next used by `/update-starter` or `/release`'s Step 8 handoff.
  - **How to migrate**: rewrite each affected tracking Issue body to the v1
    schema by hand (see
    `docs/operations/release/starter-sync-runbook.md` § Tracking Issue for
    the exact format). This Issue does not migrate #401 / #413 / #419
    automatically; that is separate maintainer work.

### Added

- Added an optional `[incident]` section to `.kaji/config.toml` to set the
  incident kind / initial-status / transient label names and the label
  operation guide path embedded in incident bodies. Invalid values (empty,
  duplicate, unknown keys, and so on) fail at config load. The section is not
  overlaid by `config.local.toml` (#434).
- Added the `dev-small` custom workflow as a trial for small changes whose
  design decisions are already settled in the Issue. It runs readiness,
  worktree, baseline, a combined policy/implement/verify step
  (`issue-small-change-execute`), and an independent review and final check
  (`issue-small-change-review`) before the existing PR review and close steps,
  without a design document, design review, Pre-Handoff Review, or final-check
  step. It is repository-specific, explicitly selected, and not published to
  the starters. The standard `dev` workflow is unchanged (#427).

- Added `--run <run_id>` and `--current-verdict-path <path>` to `kaji issue
  resolve-verdict` to give it a run context, and a new exit code `7` for
  "the run's latest attempt artifact is unusable" (`verdict.yaml` missing or
  corrupt, or `result.json` abnormal or contradicting it). Exit codes `4`-`6`
  and the marker output are unchanged (#426).

### Fixed

- `kaji issue resolve-verdict` no longer stops with exit 4 when the producer
  step already saved a harness-managed `verdict.yaml` but the verdict marker
  comment is missing. The marker still wins when it exists; only when it is
  absent and a run context is known (`--run`, `--current-verdict-path`, or the
  `KAJI_VERDICT_PATH` that the runner injects into exec steps) does it fall back
  to the latest attempt of that run (or its recorded recovery parent when the
  step never ran) and return JSON with `source: "artifact"`, `run_id`,
  `requested_run_id`, `attempt`, `verdict_path` and `ended_at` (#426).
- The standard skills and `docs/dev/baseline-check.md` now pass `--worktree`
  to `baseline_precheck --compare` / `--evaluate`, because agent steps do not
  receive `KAJI_WORKTREE_DIR` and could otherwise measure the wrong checkout
  (#430).

### Deprecated

- The local provider (`provider.type = "local"`) and the local-only commands
  `kaji local init`, `kaji sync from-github`, and `kaji sync status` are
  deprecated starting with this release. They remain available in this
  release; removal is planned for a subsequent release after one release of
  deprecation warnings (no removal version is fixed yet). kaji now prints a
  deprecation warning to stderr (once per process) when the provider resolves
  to `local` or one of those commands runs; stdout and exit codes are
  unchanged. Migrate to the GitHub provider (`provider.type = "github"`)
  (#438).

### Changed

- The official workflows (`.kaji/wf/official/`) now run the Codex steps that
  used `gpt-5.6-sol` on `gpt-6.1-sol`, and five of those steps move from
  `effort: high` to `effort: medium`. Steps on `gpt-5.6-luna` are unchanged
  (#436).

## [0.20.1] - 2026-08-30

This patch release hardens Herdr startup on fresh panes and restores statusline
reset-time compatibility with BSD `date`.

### Fixed

- Wait for a fresh Herdr pane's shell to become ready before dispatching a
  short, attempt-local launcher; confirm the launcher start marker before
  liveness polling, preserve shell-only liveness identity, and scope the
  launcher's `umask` to its marker file (#415, #418).
- Support BSD `date` when calculating the statusline reset time.

## [0.20.0] - 2026-08-25

This release adds Herdr as an interactive-terminal backend and improves the
recovery evidence and incident handling for abnormal interactive workflow
termination.

### Added

- Added a Herdr 0.8.2+ backend for `interactive_terminal` steps, selectable
  with `[execution].interactive_terminal_backend = "herdr"`. The existing
  tmux backend remains the default. The integration covers pane lifecycle and
  ownership, agent launch, verdict collection, cleanup, and recovery (#396,
  #412).

### Fixed

- Persist recoverable Codex session IDs when an interactive workflow times out
  or its pane exits unexpectedly, record user interruption as an explicit
  workflow error, and include session and orphan-pane evidence in recovery
  reports (#403, #404).
- Exclude the normal safety-stop causes `agent_declared_abort` and
  `cycle_exhausted` from incident creation and occurrence recording while
  preserving triage output and run artifacts (#405, #410).

## [0.19.0] - 2026-08-22

This release removes the deprecated `inject_verdict` workflow field, adds the
TypeScript managed starter, and expands the maintained workflow and Codex
worktree guidance.

### BREAKING CHANGE

- **`inject_verdict`** (workflow step field) has been removed from the engine
  and the public workflow schema (apokamo/kaji#310, #383).
  - **Broken contract**: workflow steps that declare `inject_verdict` (any
    value, including `false`) no longer parse. `kaji validate`, `kaji run`,
    `kaji recover`, and series member validation all stop with an explicit
    migration error instead of silently ignoring the field or injecting
    `previous_verdict` into the step prompt. `resume`-based `previous_verdict`
    injection is unchanged.
  - **How to check whether you are affected**: run
    `rg -n 'inject_verdict' .kaji/wf/` in your repository. Zero hits means you
    are not affected. You can also confirm with
    `find .kaji/wf -name '*.yaml' -exec kaji validate {} +` (recurses into
    every depth regardless of shell `globstar` settings, unlike
    `.kaji/wf/**/*.yaml`); an affected file fails with the migration error.
  - **How to migrate**: for an uncustomized managed workflow, refresh it from
    the upstream copy. For a customized workflow, remove the `inject_verdict`
    line from the affected step. If that step needs the prior step's verdict,
    replace it with `resume: <step-id>` for same-agent session continuation,
    or call `kaji issue resolve-verdict <issue-id> --step <step-id>` to read
    the prior verdict explicitly. See `docs/dev/workflow-authoring.md` §
    削除済みフィールド for details, and issue #383 and its PR for the
    contract removal.

### Added

- Registered `apokamo/kaji-starter-typescript` as a managed starter and added
  English and Japanese setup guides for using kaji in TypeScript repositories
  (#391).
- Added the `dev-thorough-codex` custom workflow variant, assigning design and
  implementation to Codex and independent review and verification to Claude.

### Changed

- Updated the `docs-fable` custom workflow so Claude handles documentation
  updates and fixes while Codex performs review and verification.

### Docs

- Documented the Codex-specific Serena code-intelligence policy, including
  absolute-path worktree root validation, process and cache isolation, stable
  version pinning, and the boundary with native search tools (#78).

## [0.18.0] - 2026-07-25

This release adds Antigravity CLI support and a managed starter synchronization
workflow, removes the unreproducible Gemini CLI integration, and introduces an
advance warning for the upcoming `inject_verdict` removal.

### BREAKING CHANGE

- **Gemini CLI is no longer a supported agent.**
  - **Broken contract**: workflow steps that specify `agent: gemini` no longer
    validate or run. The Gemini adapter, command construction, formatter,
    interactive-terminal support, packaging metadata, and CLI guide have been
    removed.
  - **How to check whether you are affected**: run
    `rg -n 'agent:[[:space:]]*gemini([[:space:]#]|$)' .kaji/wf/` in each
    downstream repository. Zero hits means its workflow YAML is not affected.
  - **How to migrate**: for an uncustomized managed workflow, refresh it from
    the v0.18.0 upstream copy. For customized workflows, replace `gemini` with
    `claude`, `codex`, or `antigravity` and review agent-specific `model`,
    `effort`, execution-policy, output-format, and resume assumptions.
    Antigravity is the closest newly supported CLI option but does not support
    session resume. See upstream commit `d3dccc3` and issue #377 for the
    contract removal.

### Added

- Added Antigravity CLI (`antigravity` / `agy`) as a supported agent for
  headless and interactive-terminal execution. The integration includes
  capability validation, plain-text streaming, model/effort and execution
  policy arguments, wrapper support, and an explicit validation error for
  unsupported resume sessions (#376).
- Added `.kaji/wf/custom/operations/starter-sync.yaml` to connect
  `update-starter`, `review-starter-update`, and `release-starter`, including a
  bounded review retry cycle and an approval boundary before publication
  (#374).

### Deprecated

- **`inject_verdict`** (workflow step field) is deprecated and will be removed
  in the next minor release (apokamo/kaji#310, #381). `kaji validate` and
  `kaji run` now print a deprecation warning to stderr for any workflow file
  that declares `inject_verdict` on one or more steps (aggregated to a single
  line per file regardless of how many steps declare it). The field's current
  behavior — injecting `previous_verdict` into the step prompt — is unchanged
  in this release.
  - **Broken contract**: after removal, `inject_verdict` will no longer inject
    `previous_verdict` into the step prompt; the field will become an explicit
    migration error instead of being silently ignored.
  - **How to check whether you are affected**: run
    `rg -n 'inject_verdict' .kaji/wf/` in your repository. Zero hits means you
    are not affected.
  - **How to migrate**: replace `inject_verdict: true` with `resume:
    <step-id>` for same-agent session continuation. For cross-agent steps
    where `resume` cannot be used, call `kaji issue resolve-verdict
    <issue-id> --step <step-id>` to read the prior verdict explicitly. Remove
    any explicit `inject_verdict: false` (equivalent to omitting the field).
    See `docs/dev/workflow-authoring.md` § `inject_verdict`（非推奨）for details.

### Changed

- `kaji validate` now prints preflight's non-fatal warnings (`⚠ {path}:
  {warning}`) to stderr, including the `inject_verdict` deprecation warning
  above and the existing exec_script skill warning (`agent` / `model` /
  `effort` ignored). Exit code behavior is unchanged.
- Updated the agent contract, architecture, configuration reference, workflow
  authoring guidance, and interactive-terminal documentation for the
  Antigravity addition and Gemini removal.

### Fixed

- `LocalProvider` now exposes persisted `close_reason` values through
  `Issue.state_reason`, restoring the close/view/list contract used by series
  gates (#373).
- GitHub-backed operations now preflight the installed GitHub CLI version and
  reject `gh` older than 2.50.0 with an actionable error before requesting the
  unsupported `stateReason` field (#372).

## [0.17.0] - 2026-07-24

This release separates kaji-provided workflow YAML from repository-owned
custom workflows and records the single-layer workflow overlay design for
future implementation.

### BREAKING CHANGE

- **Broken contract**: workflow YAML no longer lives directly under `.kaji/wf/`.
  Every path that names a workflow file — `kaji run` / `kaji validate` /
  `kaji recover` arguments, `.kaji/series/*.yaml` `workflow:` entries, scripts,
  and CI steps — now fails with "File not found" (#352). Workflow YAML is split
  by ownership: `.kaji/wf/official/**` is provided, updated, and
  regression-tested by kaji; `.kaji/wf/custom/**` is owned by the repository.
  No alias, symlink, or fallback for the old paths is provided
  (`docs/adr/008-no-backward-compat-layer.md`).
  - **How to check whether you are affected**: run
    `rg -n '\.kaji/wf/[a-z0-9-]+\.yaml' .` in your repository. Zero hits means
    you are not affected.
  - **How to migrate**: move each workflow to its new location and update every
    hit.

    | Old | New | Ownership |
    |---|---|---|
    | `.kaji/wf/dev.yaml` | `.kaji/wf/official/dev.yaml` | official |
    | `.kaji/wf/docs.yaml` | `.kaji/wf/official/docs.yaml` | official |
    | `.kaji/wf/incident.yaml` | `.kaji/wf/official/incident.yaml` | official |
    | `.kaji/wf/dev-local.yaml` | `.kaji/wf/official/local/dev-local.yaml` | official |
    | `.kaji/wf/docs-local.yaml` | `.kaji/wf/official/local/docs-local.yaml` | official |
    | agent / model / effort variants | `.kaji/wf/custom/<category>/<name>.yaml` | custom |

    If you never customized a shipped workflow, re-copying the new layout is
    enough. Do not edit `official/**` in place — copy it into `custom/**`,
    change `name:` to match the new filename stem, then run `kaji validate`.
    The canonical contract is `docs/dev/workflow-authoring.md` § ファイル配置.
  - **What kaji stops guaranteeing for `custom/**`**: kaji's pytest inventory,
    contract, and structural/routing invariants now target `.kaji/wf/official/**`
    only. Tracked custom YAML is still statically validated (L1 parse/schema,
    L2 workflow reference integrity, L3 skill metadata) by
    `make validate-workflows`, but the following *behavioral* regressions are no
    longer detected by kaji's test suite for workflows you move to `custom/**`:
    the `review-poll` exec argv (`["kaji", "pr", "review-poll"]`), the baseline
    step's agentless configuration and `{"PASS": "implement", "ABORT": "end"}`
    routing, the `description` series auto-selection contract, `review-code`
    routing, self-RETRY cycle membership, and workflow set inventory. This is a
    deliberate trade-off that prioritizes the ownership boundary.
  - **Managed starter**: the starter repository is not changed by this release.
    It follows via the post-release starter-sync process
    (`docs/operations/release/starter-sync-runbook.md`).

### Docs

- Record the decision to use a single-layer workflow overlay, including merge
  semantics, validation constraints, provenance requirements, and the planned
  implementation boundary (#331, ADR 011).
- Replace the GitHub Release badge with PyPI version and download badges.

### Internal

- Scope workflow inventory and behavioral invariant tests to
  `.kaji/wf/official/**`, while retaining static validation for tracked custom
  workflows, and classify repository workflow file-I/O tests as Medium (#352).

## [0.16.1] - 2026-07-20

### Fixed

- Validate the documented types for workflow `name`, `description`, and
  `execution_policy`, plus step `skill`, `model`, and `max_budget_usd`, at the
  YAML parse boundary. Malformed values now raise field-specific
  `WorkflowValidationError` messages instead of leaking `TypeError` or being
  silently accepted (#360).
- Reject an unrepresentable `max_budget_usd` (for example a 1000-digit YAML
  integer) with a field-specific `WorkflowValidationError` instead of letting a
  raw `OverflowError` escape `kaji validate` as a traceback (#360).

## [0.16.0] - 2026-07-18

This release tightens workflow validation and execution preflight, adds a
deterministic test baseline gate, and introduces the managed-starter release
workflow. It also strengthens the human-decision and post-workflow handoff
contracts used by the development lifecycle.

### BREAKING CHANGE

- **Broken contract**: `kaji_harness.recovery.NON_RESUMABLE_STEPS` is removed and
  renamed to `NON_RESUMABLE_SKILLS` (#349). Code that imports the old name now
  fails with `ImportError`. `kaji` CLI execution/arguments/exit codes,
  `recovery.json` schema, and workflow YAML schema are all unchanged.
  - **How to check whether you are affected**: run
    `grep -rn 'NON_RESUMABLE_STEPS' .` in your repository. Zero hits means you
    are not affected.
  - **How to migrate**: replace each hit with `NON_RESUMABLE_SKILLS`. The value
    and meaning are unchanged (`frozenset({"issue-start", "i-pr", "issue-close"})`);
    the rename reflects that recovery now resolves the denylist against
    `Step.skill` instead of the workflow step ID. kaji ships no backward
    compatibility layer (ADR 008); see #349 for the full contract change.

### Added

- Add a deterministic baseline precheck before implementation in all four
  development workflow variants. The check records structured pytest evidence,
  distinguishes known failures from regressions, and prevents implementation
  from starting when the baseline is invalid or blocked (#346).
- Add `update-starter`, `review-starter-update`, and `release-starter` skills,
  deterministic starter release-plan support, and the canonical runbook for
  independently synchronizing and releasing managed starter repositories
  (#341).
- Tighten workflow validation by checking supported agent names, requiring an
  `on.PASS` transition, and rejecting steps that are unreachable from the first
  workflow step (#339).
- Add the explicit `grill-me` interview skill for resolving important decisions
  before Issue creation and recording their provenance in the Issue (#329).
- Add a standalone workflow token-usage measurement tool and baseline, with
  aggregation by workflow, step, agent, model, and effort (#325).

### Fixed

- Resolve the non-resumable recovery gate by `Step.skill` rather than workflow
  step ID, so irreversible skills cannot be resumed automatically through an
  aliased step (#349).
- Apply the shared L1/L2/L3 workflow preflight to `validate`, `run`, `recover`,
  and every member of a series before execution; aggregate validation failures
  and reject stale or invalid series plans before launching work (#338).
- Reject duplicate workflow step IDs before later definitions can be silently
  shadowed during transition, resume, or cycle validation (#355).
- Reject non-string step IDs, resume and cycle references, and verdict keys at
  the parse boundary with `WorkflowValidationError` instead of leaking raw type
  errors or accepting invalid values (#357).

### Docs

- Preserve human-approved critical decisions across review and design, stop on
  unresolved one-way doors, and record decision provenance in the Issue (#328).
- Separate checks that can only happen after merge, deployment, or an external
  response from workflow completion criteria, and create idempotent follow-up
  Issues for unfinished post-workflow checks (#327).
- Reorganize `issue-implement` around progressive disclosure, a compact
  implementation quick reference, and delayed loading of handoff material
  (#326).

### Internal

- Update GitHub Actions dependencies to Node 24-native major versions and pin
  the affected action references (#336).
- Update workflow agent/model variants and add plans for sequential Issue
  series.

## [0.15.0] - 2026-07-14

This release adds a sequential series runner that drives an ordered list of
Issues through their workflows, and completes the decomposition of the
monolithic `cli_main.py` into a layered `commands/` package with enforced module
boundaries. The `cli_main` compatibility shim is removed in the process.

### BREAKING CHANGE

- **Broken contract**: the `kaji_harness/cli_main.py` re-export compatibility shim
  is removed (#284). Code that imports or monkeypatches command handlers, helpers,
  or `subprocess` through `kaji_harness.cli_main` now fails with `ImportError` or
  `AttributeError`. The console entry point (`kaji = kaji_harness.cli_main:main`)
  is unchanged, so running the `kaji` CLI as a command is unaffected.
  - **How to check whether you are affected**: run
    `grep -rn 'kaji_harness\.cli_main\.\|from kaji_harness\.cli_main import' .`
    in your repository. Zero hits means you are not affected.
  - **How to migrate**: point each hit at the concrete module under
    `kaji_harness/commands/` (`commands.run`, `commands.issue`, `commands.pr`,
    `commands.config`, and so on). Test patch targets move the same way:
    `kaji_harness.cli_main.subprocess.run` becomes
    `kaji_harness.commands.<module>.subprocess.run`. kaji ships no backward
    compatibility layer (ADR 008); see #283 / #284, `docs/ARCHITECTURE.md`, and
    `docs/dev/testing-convention.md` for the full boundary description.

### Added

- A sequential series runner that drives an explicitly ordered list of Issues
  through their workflows: `kaji validate-series` and `kaji run-series` (with
  `--dry-run` and `--resume`), plus a `/series-create` skill that generates a
  validated series definition without starting execution. The runner advances to
  the next member only after the preceding workflow exits successfully and its
  Issue is closed with reason `completed` (#313).

### Fixed

- Exclude interactive-runner launch failures that occur outside a tmux session
  from automatic incident recording; these are missing preconditions rather than
  failures worth filing repeatedly (#322).
- Preserve degenerate cache entries in `list_issues` so that cache rebuilds no
  longer drop entries (#323).
- Apply the closed-issue preflight to resumed series members as well, so already
  closed Issues are not re-run (#313).

### Docs

- Added a README section comparing kaji with other agent orchestration tools
  (#314).
- Aligned `/i-pr` and the shared skill rules with the finalized closing-keyword
  policy, and distinguished the linked-PR path from the commit-message path in
  the github-mode and commit-flow guides (#318).

### Internal

- Mechanically split `cli_main.py` into the `kaji_harness/commands/` package
  (#283).
- Removed cross-module imports of private symbols and made private imports through
  sub-package facades a forbidden pattern (#285, ADR 009).
- Moved domain logic out of the CLI layer (local issue commits, recovery target
  selection, worktree note composition, verdict marker resolution) into the
  provider and service layers, and enforced runtime layer import direction with a
  fitness test (#286).
- Split runner and local provider responsibilities (#323).
- Migrated test imports to the concrete modules under `commands/`, removing the
  last dependencies on the `cli_main` shim (#284).
- Updated workflow agent and model assignments (dev-thorough-fable, docs-fable).

## [0.14.0] - 2026-07-13

This release adds two-layer incident management, automated workflow failure
triage and one-shot recovery, and explicit recovery from exhausted workflow
cycles. It also improves provider-error handling, run artifact isolation, and
Codex tool-result readability.

### Added

- Incident detection and aggregation based on redacted failure signatures.
  New incidents open GitHub Issues, recurring occurrences append comments, and
  transient incidents can be closed automatically; local fail-open occurrence
  records and an incident label taxonomy are included (#304).
- A second-layer incident investigation workflow with investigate, review, fix,
  verify, and report stages, structured evidence artifacts, and a convergent
  review cycle (#305).
- Workflow failure triage for ERROR and eligible ABORT outcomes, including
  structured reports, recovery-chain budgeting, Issue comments, and an optional
  one-shot automatic resume after transient failures (#288).
- `kaji run --reset-cycle`, used with `--from <step>`, as the supported way to
  reset an exhausted target cycle before resuming a workflow (#189).
- `kaji config artifacts-dir` so incident workflows resolve their shared
  artifact root from the main worktree instead of the current feature worktree
  (#305).

### Fixed

- Treat model-capacity errors embedded in interactive-terminal transcripts as
  transient recovery candidates while preserving authentication and permission
  markers for the sensitive-failure safety gate (#296).
- Normalize YAML-forbidden control characters at the verdict parsing boundary,
  record sanitization findings without leaking raw control characters, and
  persist sanitized verdict artifacts (#298).
- Decode doubly encoded Unicode escapes in Codex MCP tool results for human
  readable console output while retaining raw logs and safely handling control
  characters and lone surrogates (#137).
- Allocate unique, second-resolution run directories with deterministic numeric
  suffixes, preventing rapid reruns from sharing logs and artifacts (#292).
- Retry Claude Extended Thinking block-mutation responses through the existing
  transient CLI retry path (#213).
- Resolve recovery child workflow paths before changing working directory,
  enforce provider requirements during recovery, and strengthen recovery budget
  and state validation (#288).

### Docs

- Added incident operations, failure recovery, cycle-reset, logging, workflow,
  and configuration guidance together with the corresponding design records
  (#137, #189, #288, #296, #298, #304, #305).
- Added the `epic` metadata label and documented handling for Epic parent Issues
  (#287).

### Internal

- Expanded `cli_main` characterization coverage and added a reproducible patch
  target inventory ahead of its planned decomposition (#282).
- Updated Codex workflow model assignments and tuned implement / fix-code
  timeouts for thorough workflows.
- Removed redundant verdict injection from fix steps that already use Issue
  comment fallback.

## [0.13.0] - 2026-07-09

This release publishes kaji as an installable PyPI package, adds the Trusted
Publisher release pipeline, and includes workflow reliability fixes and the
documentation translation refresh since 0.12.1.

### BREAKING CHANGE

- **壊れる契約**: `issue-design` Step 1.6 の BACK 経由再起動検出は、判定コメントの
  見出し・checkbox 表現（`[x] Changes Requested / BACK` / `| 判定 |` テーブル / 判定
  見出しゲート）を **読まなくなった**。検出対象は `kaji issue comment
  --verdict-step/--verdict-status` が付与する body 1 行目マーカー
  `<!-- kaji-verdict: step=<step> status=<STATUS> -->` のみ。マーカーを付与しない判定
  コメントは BACK 再入として検出されず、「設計書あり + 設計後コミットあり + マーカー
  なし」の曖昧状態は上書きに進まず ABORT で停止する（#261）。
  - **影響の判定方法**: 下流 repo で
    `grep -rn 'Changes Requested / BACK' .claude/skills/` がヒットする場合、旧 consumer を
    保持しており更新が必要。producer 側は
    `grep -rln 'kaji issue comment' .claude/skills/issue-review-code .claude/skills/i-dev-final-check`
    等で判定コメント投稿箇所を特定する。
  - **適用指針**: 未カスタマイズなら該当 SKILL.md の再コピー + kaji 本体更新で完結。
    カスタマイズ済み repo は、producer 側は判定コメント投稿コマンドへ
    `--verdict-step <step> --verdict-status <STATUS>` を付与（呼び出し 1 行の差し替え）、
    consumer 側は本 PR の `issue-design` Step 1.6 diff を自版へ移植する（上流 PR: #261）。

### Added

- PyPI publish pipeline: `.github/workflows/publish-pypi.yml` now builds
  distributions on GitHub Release `published`, runs strict metadata checks,
  smoke-tests the wheel entry point through `uv tool install`, and publishes via
  PyPI Trusted Publisher using the `pypi` GitHub environment (#270).
- PyPI package metadata and install documentation. `pyproject.toml` now carries
  project URLs plus author / maintainer metadata, and the READMEs document
  `uv tool install kaji` as the primary install path (#270).
- `kaji issue comment` に verdict マーカー付与機能（`--verdict-step` /
  `--verdict-status`）を追加。CLI が comment body 1 行目に決定的な HTML マーカー
  `<!-- kaji-verdict: step=<step> status=<STATUS> -->` を埋め込み、cross-skill 契約
  （BACK 再入検出）を CLI 層に固定する。github / local 両 provider で同一の振る舞い、
  語彙検証は fail-loud（#261）。
- Python starter repository guide and links from the top-level documentation
  indexes (#242).

### Fixed

- Fixed the `issue-design` BACK detection command, local-provider self-RETRY
  cycle membership, and the mutating `make check` format gate. `make check` now
  uses format checks, while mutating formatting is explicit through `make fmt`
  (#259).
- BACK 判定コメントの producer / consumer 契約不一致を恒久修正。旧 consumer regex
  （`[x] Changes Requested / BACK`）は producer が一度も出力しておらず、BACK 経由の
  design 再入が常に「初回起動」と誤判定され既存設計書を上書きしうる欠陥だった。
  producer は全判定コメントで verdict マーカーを無条件付与し、consumer はマーカーのみを
  参照する（#261）。
- Fixed the publish workflow action pinning and wheel smoke-test install syntax
  before the first PyPI release (#270).

### Docs

- Reworked the public README workflow diagram and terminal demo assets so the
  repository front page reflects the current GitHub workflow (#269, #277, #279).
- Switched the configuration reference and several user-facing docs to the
  English-canonical + `.ja.md` companion policy, with updated indexes and
  language-switcher links (#264, #265, #266, #268, #272).
- Added and refined configuration reference documentation, including standard
  GitHub operation examples and README config snippets (#253).
- Added root `AGENTS.md`, reduced `CLAUDE.md` to Claude-specific notes, and
  included `AGENTS.md` in `make verify-docs` (#243, #256).
- ADR 008「後方互換レイヤを提供しない（BREAKING 明示ポリシー）」を追加。付随して
  `shared_skill_rules.md` / `skill-authoring.md` / `release` skill / cli-guides に契約と
  BREAKING 3 要素要件を反映（#261）。

## [0.12.1] - 2026-06-24

Maintenance release. No external API or runtime behavior changes: internal
cleanup of the `review-poll` CLI dispatch, workflow inventory consolidation,
and documentation.

### Changed

- Split `review-poll` out of the shared `kaji pr` builtin dispatch into its own
  branch in `_handle_pr`, removing the `del repo_override` workaround and
  documenting in code that it intentionally accepts no repo argument (repo is
  resolved from `KAJI_GIT_REMOTE` / the git remote, not a CLI flag) (#246).
- Consolidated the tracked workflows into the five GitHub/local everyday
  workflows (#247).

### Fixed

- Dispatch the public `review-poll` step through the `kaji` CLI entry point.
- Restored test isolation so the console progress logging test no longer
  pollutes the kaji root logger (#250).

### Docs

- Refreshed README for the public launch and added design notes for #246 /
  #247 / #250.

## [0.12.0] - 2026-06-08

This release adds the interactive terminal runner path for subscription CLI
usage, introduces direct `exec` workflow steps, and improves workflow
observability through structured verdict artifacts, attempt results, and
console progress logging.

### Added

- `interactive_terminal` agent runner. `kaji run` can now launch normal
  Claude/Codex CLI sessions in tmux-backed panes and resolve step completion
  from artifact-primary `verdict.yaml` files (#224, #230).
- `exec` workflow step type. Workflow YAML can now declare deterministic
  subprocess steps directly, separate from LLM agent steps and `exec_script`
  skill wrappers (#205).
- Artifact-primary verdict resolution and attempt-scoped log layout. Verdicts
  are read from `verdict.yaml` first, then issue comments and stdout fallback;
  step logs now live under `attempt-NNN/` directories (#220).
- Per-attempt `result.json` artifacts and attempt-aware `run.log` events for
  exit status, signal, timing, and session metadata (#222).
- `kaji issue prepend-note`, a deterministic helper used by `/issue-start` to
  prepend worktree notes without model-dependent markdown formatting drift
  (#200).
- `full-cycle-xhigh` workflow variant (#220).

### Changed

- The interactive terminal runner now uses tmux as the single backend, replacing
  the earlier kitty/proc-scan prototype with Linux/macOS-aligned tmux pane
  management (#230).
- tmux agent panes are kept to a right-column maximum of two managed panes,
  pruning older kaji-created panes while preserving user-created panes (#238).
- `review-poll` builtin workflow steps now use the `exec` step type directly,
  removing ignored agent fields and the extra skill dispatch layer (#234).
- Interactive terminal pane launch progress now includes `step`, `agent`, and
  `timeout` fields in INFO logs for easier run tracking (#232).

### Fixed

- Fixed `/issue-start` note insertion so the blockquote/body blank line is
  preserved through a deterministic Python path instead of heredoc reproduction
  by an agent (#200).
- Fixed attempt result persistence around verdict parse errors, same-second
  issue comments, terminal success cleanup, and voluntary process exits (#220,
  #222).
- Fixed interactive terminal edge cases including packaged wrapper discovery,
  early terminal exit detection, truecolor environment setup, and non-fatal
  tmux `pipe-pane` failures after a verdict is already present (#224, #230).
- Fixed verdict artifact ordering relative to issue comments (#220).
- Added review-poll heartbeat output during API retry and eyes-grace sleeps
  (#235).

### Docs

- Added ADRs for artifact-primary verdicts, attempt result JSON, and the
  interactive terminal runner (#220, #222, #224).
- Added and updated CLI/developer documentation for interactive terminal
  execution, workflow authoring, skill authoring, logging, and provider-specific
  guides (#205, #224, #230, #238).
- Archived interactive terminal PoC evidence and design records for the tmux
  backend work (#224, #230).

## [0.11.2] - 2026-06-01

### Fixed

- resumed workflow が Issue の現在ラベルから毎回 `worktree_dir` / `branch_name`
  を再合成していたため、`review-ready` 等で `type:*` ラベルが workflow 途中に
  追加されると `exec_script` step（例: `review-poll`）の cwd が `issue-start`
  で作成された worktree から乖離し `FileNotFoundError` で workflow が ERROR
  終了していた問題を修正。`SessionState` に「初めて physical に存在を確認した
  worktree/branch」を構造化保存し、以降の run/step ではそちらを `IssueContext`
  の正本として override する。旧 kaji 版で作られた `session-state.json` に対しては
  `git worktree list --porcelain` から backfill で救済する (#218)。
- `review_poll_entry` が `KAJI_WORKTREE_DIR` 不存在時に Python traceback で
  死んでいた問題を修正。存在検査を追加し ABORT verdict として診断可能にする (#218)。

### Internal

- `kaji_harness/worktree_discovery.py` を追加: `discover_existing_worktree()` /
  `AmbiguousWorktreeError`。known prefix + 規約準拠 basename + physical
  existence の 3 条件 AND で SessionState backfill 候補を発見する (#218)。
- `SessionState` に `worktree_dir` / `branch_name` の Optional フィールドと
  `capture_worktree()` 冪等 helper を追加。既存 state JSON は新規 key 不在でも
  load 可能（後方互換） (#218)。
- `release` skill を `.agents/skills` からも参照できるよう symlink を追加。

## [0.11.1] - 2026-05-31

`paths.worktree_prefix` config option を追加し、consumer プロジェクトの
worktree ディレクトリ prefix が `kaji-` 以外の場合に `build_worktree_dir()`
が FileNotFoundError を起こす問題を修正したパッチリリース。

### Fixed

- `build_worktree_dir()` が worktree prefix を `kaji-` でハードコードしていた
  問題を修正。`[paths].worktree_prefix` config option として外部化し、未設定時は
  従来どおり `kaji-` prefix にフォールバックして後方互換を維持 (#215, #216)。

### Internal

- `PathsConfig` に `worktree_prefix: str = ""` フィールドを追加。空文字は未設定を
  意味し、`build_worktree_dir()` 内で `"kaji"` にフォールバックする（区切りの
  ハイフンは連結側が付与）。非空値は安全な単一パスセグメントとして validation 済み (#215)。
- local provider M-1/M-2 worktree_prefix plumbing テストを追加 (#215)。

## [0.11.0] - 2026-05-29

GitLab forge 対応を撤去し GitHub 単独運用へ回帰したリリース。あわせて
skill frontmatter の `exec_script` による LLM 中継なし script step、codex
auto-review polling 用の `review-poll` skill、final-check / review-code の
BACK verdict 分割など workflow 周りの改善を含む。

### Added

- `exec_script` skill frontmatter — LLM 中継を挟まず deterministic に script
  step を dispatch する仕組み (#204)。
- `review-poll` skill — codex auto-review (chatgpt-codex-connector[bot]) の
  reactions / reviews を polling し PASS / RETRY / BACK_FALLBACK を判定する
  (#182)。
- final-check の `BACK` verdict を `BACK_DESIGN` / `BACK_IMPLEMENT` に分割し、
  差し戻し先（design / implement）を verdict 自体で表現できるようにした
  (#158)。
- github PR auto-injection と `kaji sync from-github`（gl:34）。

### Changed

- GitLab forge 対応を完全撤去し GitHub 単独運用に切り替え。`glab` 依存・
  GitLab provider・関連 workflow の `requires_provider: gitlab` を削除
  (#191)。
- release-please 資産を削除し、release 運用を `/release` skill 単独に統一
  (#195)。
- `Step.max_turns` を廃止し、CLI guide を追従更新 (#167)。
- forge workflow の `requires_provider` を `any` に緩和 (#169)。

### Fixed

- `issue-review-code` Step 1.4 hard gate の `BACK` が approve 済み設計を
  再起動して ABORT する意味衝突を、専用 verdict `BACK_IMPLEMENT` の導入で
  解消 (#192)。
- `verify-docs` がコードブロック内の正規表現を broken link と誤検出する
  欠陥を、escape-aware scanner + markdown-it-py への切り替えで修正 (#190)。
- verdict 不在時に AI formatter が PASS を捏造する問題を、delimiter 存在を
  gate にすることで抑止 (#193)。
- Codex の stream-level error event を recoverable として扱い、失敗判定から
  除外 (#196)。
- GitHub self-PR で `kaji pr review --request-changes` / `--approve` を
  marker comment fallback で成立させる (#199, #186)。
- `review-poll` の `exec_script` が `--jq` スカラー出力を JSON parse して
  失敗する問題を、生文字列解決で修正 (#209)。
- `artifacts_dir` を main worktree 基準で解決 (#177)。
- `_forward_to_gh` / `_forward_to_glab` が inline `--repo` / `-R` 形式を
  検出できない欠陥を修正 (#172)。
- `issue-implement` Step 7.6 Pre-Handoff Review の順序矛盾を修正（commit
  step の後段へ移動）(#171)。
- linked worktree での provider overlay 乖離を WARN するよう修正（gl:28）。

### Docs

- bug 証跡 rubric に、実世界障害ログによる実装前 Red 代替の escape clause を
  追加 (#211)。

## [0.10.1] - 2026-05-18

### Fixed

- `kaji run` の terminal step 後始末で、kaji 自身が撃った
  `process.terminate()` 起因の returncode を失敗判定から除外。Claude Code
  CLI は SIGTERM を trap し shell 慣例の正値 143 で exit するため、成功した
  terminal success ステップが誤って `CLIExecutionError` 化される不具合を
  修正 (gl:25)。

### Changed

- GitLab を tracked repository の既定 forge に昇格。`.kaji/config.toml` の
  `provider.type` を `github` → `gitlab`、builtin workflow
  (`implement-to-pr.yaml` / `feature-development-light.yaml`) の
  `requires_provider` を `gitlab` に変更。CLAUDE.md の forge ガイダンスも
  GitLab 前提に更新。

### Internal

- 開発フェーズ番号ベース命名の 15 テストファイル（`test_phaseXX*.py`）を
  ドメインベース命名に正規化し、命名規約を `testing-convention.md` に明文化。
  テストロジック・テスト ID・公開 IF は不変 (gl:30)。

## [0.10.0] - 2026-05-17

This release makes a **multi-provider architecture** the backbone of
kaji. Issue / PR operations now route through a `Provider` abstraction
with GitHub, GitLab, and local-filesystem backends, and a `[provider]`
section is now mandatory in `.kaji/config.toml`. It also adds a GitLab
provider (`provider.type='gitlab'`) and a `review-cycle` workflow.

### BREAKING CHANGE

- `[provider]` section is now **required** in `.kaji/config.toml`.
  `kaji issue` / `kaji pr` / `kaji run` exit 2 with a setup message if it
  is missing. Previously, missing `[provider]` triggered a one-time WARN
  and fell back to GitHub passthrough.
- `.kaji/config.toml` itself is now required to invoke `kaji issue` /
  `kaji pr`. The legacy passthrough that forwarded these commands to
  `gh` outside of a kaji repository has been removed.
- `provider.local.machine_id` is now validated at config load time
  (must match `[a-z0-9]{1,16}`). Hand-edited `config.local.toml` with
  invalid values (`PC1`, `pc-1`, 17+ characters, etc.) now fails fast
  with `ConfigLoadError` instead of crashing later in `kaji issue` /
  `kaji run`.
- `kaji pr ...` (including `pr create` / `pr list` / `pr review-comments`
  / `pr reviews` / `pr reply-to-comment`) now exits 2 with a `forge-only`
  error message when run under `provider.type='local'`. Previously, the
  call was passed through to `gh pr` even in local mode, risking
  accidental PR creation against the GitHub remote.
- `kaji run` now validates that `workflow.requires_provider` matches
  `config.provider.type` before dispatching the runner. Mismatches exit 2
  with a switching guide (e.g. running `feature-development.yaml` under
  `provider.type='local'` exits 2 instead of stopping mid-workflow at the
  `i-pr` step).
- `prompt.build_prompt(...)` requires `issue_context: IssueContext` (no
  longer Optional). All callers must pass the resolved `IssueContext`
  from `WorkflowRunner._resolve_run_issue_context()`. The internal
  `if issue_context is not None:` fallback paths have been removed.

### Added

#### Provider abstraction & local mode

- `IssueProvider` Protocol + `IssueContext` providing 9 context variables
  (`issue_id`, `issue_ref`, `issue_input`, `branch_prefix`,
  `branch_name`, `worktree_dir`, `design_path`, `provider_type`,
  `default_branch`; `step_id` continues to come from the step
  definition).
- `LocalProvider` for GitHub-independent issue management
  (`.kaji/issues/<id>-<slug>/issue.md`, file-based CRUD, POSIX flock for
  the ID counter, atomic frontmatter writes via `os.replace`).
- `kaji local init` CLI (overlay-only: writes `.kaji/config.local.toml`,
  never the tracked `.kaji/config.toml`; hostname-based machine_id
  candidate; `.gitignore` integration).
- `kaji config provider-type` — read-only subcommand that prints the
  resolved provider type (`github` / `local` / `gitlab`) on stdout.
- `Workflow.requires_provider` field (`"github"` / `"local"` /
  `"gitlab"` / `"any"`, default `"any"`). Declares which provider type a
  workflow expects; builtin `.kaji/wf/*.yaml` declare it explicitly.
- `feature-development-local.yaml` workflow (final step is `issue-close`
  instead of `i-pr`; no PR concept under local mode) and
  `docs-maintenance-local.yaml` (lets `type:docs` issues run under
  `provider.type='local'` without hitting the bare-provider PR guard).
- `kaji_harness/providers/_mappings.py` `LABEL_TO_PREFIX` table —
  canonical source of `type:* label → branch_prefix` mapping.
- ID normalization across `local-<machine>-<n>` / `<machine>-<n>` /
  numeric / `gh:N` / `gl:N` forms.
- Step 0 provider-check guard in the `pr-fix` / `pr-verify` / `i-pr`
  skills — forge-only skills ABORT under `provider.type='local'` with
  guidance toward the bare-mode alternatives.
- `docs/operations/local-mode-runbook.md` — operations runbook covering
  single-PC / multi-PC setup, the daily Issue lifecycle, code
  synchronisation strategy, forge migration judgement criteria, and
  troubleshooting.

#### GitLab provider

- `GitLabProvider` — `provider.type='gitlab'` backed by the `glab` CLI
  (mutating ops) and `glab api` (reads). 8-method `IssueProvider`
  implementation with `GitLabProviderConfig` and config-overlay support.
- `kaji issue` / `kaji pr` GitLab passthrough with a `gl:N` issue-id
  form. Skill-facing args stay GitHub-shaped (`--body`, `edit`,
  `comment`, `--base`, `--head`); the dispatcher rewrites them to `glab`
  equivalents. Unsupported subcommands are rejected with exit 2 instead
  of being silently passed through.
- `GitLabProvider.resolve_pr_context()` + `PRContext` dataclass —
  resolves the MR for the current branch and injects `pr_id` / `pr_ref`
  into skill prompts.
- `kaji sync from-gitlab` / `kaji sync status` — fetch GitLab issues into
  a local read cache with an all-or-nothing 3-phase contract
  (fetch → stale check → atomic write) and paginated retrieval.

#### Workflows & skills

- `review-cycle.yaml` / `review-close.yaml` workflows and the
  `/review-cycle` skill — drive the `review → pr-fix ⇄ pr-verify` loop
  (and optionally `issue-close`) with a single command.

### Changed

- `kaji issue` / `kaji pr` dispatch now routes through the
  `get_provider()` factory; `--repo` is auto-injected when
  `[provider.github] repo` is configured.
- `cmd_run` validates the provider configuration before constructing the
  runner; `[provider]` misconfiguration is reported as exit 2 and no
  longer surfaces as an `IssueContextResolutionError` at exit 3.
- `LocalProvider.close_issue(reason=None)` now writes
  `close_reason: "completed"` (was an empty string), aligning with the
  GitHub Issue API default.
- Repositioned local-mode from "BCP for GitHub outage" to "primary SoT
  during validation period"; GitHub recovery is no longer a precondition
  for the project.

### Fixed

- `kaji run` step が CLI セッションの terminal event（Claude/Gemini
  `type:"result"` / Codex `turn.completed` / `turn.failed`）受信後も
  stdout EOF を待ち続けて `default_timeout` まで blocking する不具合を
  修正。`CLIEventAdapter` に `is_terminal_event` / `is_terminal_failure`
  を追加し、stream loop が terminal event 観測時に break して
  `terminate -> wait(5) -> kill` で後始末する。timer は最終ガードとして
  温存し、`terminal_seen` 観測時は `timer.cancel()` 先行で grace wait
  中の race を構造的に排除。Claude/Gemini の failure terminal は
  `is_terminal_failure` で `CLIExecutionError` に伝搬する。
- `kaji issue create/edit/comment` now accept `--body-file` (and `-` for
  stdin) under the GitLab provider; the flag is expanded to `--body`
  before reaching `glab`, restoring contract parity with the GitHub and
  local providers.

### Removed

- WARN-then-fallback path for a missing `[provider]` section (now
  fail-fast — see BREAKING CHANGE above).
- Legacy `kaji issue` / `kaji pr` passthrough outside kaji repositories
  (now fail-fast — see BREAKING CHANGE above).

### Internal

- Migrated the skill suite from kamo2: `_shared/` rewrite, `docs/dev`
  workflow-doc renames, lifecycle / readiness / PR-gate skills, and the
  `i-pr` / `i-dev-final-check` / `i-doc-final-check` skills.
- Local-mode Phase 1/2 scaffolding: `kaji issue` / `kaji pr` wrappers,
  str-typed issue ids, and `kaji pr review-comments` / `reviews` /
  `reply-to-comment`.
- Hardening: `resolve_main_worktree()` fail-fast, `LocalProvider`
  `repo_root` pinned to the main worktree, and `large_local` subprocess
  E2E fixtures (pytest markers `large_local` / `large_forge`, target
  `make test-large-local`).
- `CodexAdapter` `command_execution` / `file_change` / `web_search`
  rendering was merged and then reverted within this release window — no
  net change in 0.10.0.

### Migration

For existing GitHub-based usage, add to `.kaji/config.toml`:

    [provider]
    type = "github"

    [provider.github]
    repo = "<owner>/<repo>"

For local-first usage, run `kaji local init` (creates
`.kaji/config.local.toml` overlay). See `docs/cli-guides/local-mode.md`.

For **custom workflow YAMLs** that include forge-only skills (`i-pr` /
`pr-fix` / `pr-verify` / direct `kaji pr` invocations), add to opt into
the new fail-fast guard:

    requires_provider: github

The default value `any` keeps existing custom workflows running, but the
guard will not catch provider mismatches until the field is set. See
`docs/dev/workflow-authoring.md` for details.

The exit-code contract is now:

- Configuration / provider setup problems → exit 2
  (`EXIT_INVALID_INPUT` / `EXIT_CONFIG_NOT_FOUND`)
- Issue resolution problems (missing local issue dir, agent CLI not
  found, runtime exceptions) → exit 3 (`EXIT_RUNTIME_ERROR`)

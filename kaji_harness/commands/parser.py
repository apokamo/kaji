"""parser 構築・subcommand 登録（#283 R1 で cli_main.py から分割）。"""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from ..config import TMUX_BACKEND_MIGRATION_DOCS, TMUX_BACKEND_REMOVED
from ..providers.context import parse_pr_number


def _get_version() -> str:
    """Return the installed package version, or 'unknown' if not found."""
    try:
        return version("kaji")
    except PackageNotFoundError:
        return "unknown"


def _interactive_terminal_backend(value: str) -> str:
    """Reject the removed tmux backend with a migration hint (Issue #515).

    Other values are returned unchanged so argparse ``choices`` reports them as
    ``invalid choice``.
    """
    if value == "tmux":
        raise argparse.ArgumentTypeError(
            f"{TMUX_BACKEND_REMOVED}; use --interactive-terminal-backend herdr inside a "
            f"Herdr pane, or --agent-runner headless. See {TMUX_BACKEND_MIGRATION_DOCS}"
        )
    return value


def create_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="kaji",
        description="AI-driven development workflow orchestrator",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {_get_version()}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _register_run(subparsers)
    _register_recover(subparsers)
    _register_status(subparsers)
    _register_watch(subparsers)
    _register_validate(subparsers)
    _register_series(subparsers)
    _register_issue(subparsers)
    _register_pr(subparsers)
    _register_config(subparsers)
    _register_starter(subparsers)
    _register_verdict(subparsers)
    _register_close(subparsers)
    _register_init(subparsers)
    _register_doctor(subparsers)
    _register_update(subparsers)
    return parser


_INIT_DESCRIPTION = """\
Adopt kaji in an existing GitHub repository.

First time in a repository: installs the bundled official workflows, skills, and
agent definitions, the .agents/skills links for Codex, .kaji/config.toml (GitHub
repository guessed from the git remote, bundled profiles), .kaji/manifest.json,
and two .gitignore files. It also saves your profile in the untracked
.kaji/config.local.toml and offers to create the missing GitHub labels.

Joining a team (a repository where kaji is already adopted, also from the
starter): the shared files are kept as they are; only your profile is set.

kaji init never overwrites or deletes files. If kaji is partly installed or a
file is in the way, it lists the paths and stops before writing anything.
"""

_INIT_EPILOG = """\
examples:
  kaji init --dry-run                  show the local and GitHub changes only
  kaji init                            first time, interactive
  kaji init --profile claude-only --setup-labels
                                       non-interactive (for example an AI agent)
  kaji init --profile codex-only       after cloning an adopted repository
  gh auth login && kaji init --setup-labels
                                       retry the missing labels later

non-interactive use: without a terminal, pass --profile (and --remote when
several remotes point to different repositories); labels are created only with
--setup-labels. When a choice cannot be made, kaji init exits non-zero and
prints the command to run next.

before the first run, commit and push the shared files (kaji never commits or
pushes):
  git add .kaji .claude .agents .kaji-artifacts/.gitignore
  git commit -m "chore: adopt kaji" && git push

guide: docs/guides/adopting-kaji.md
"""


def _register_init(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register ``kaji init`` (Issue #584)."""
    p = subparsers.add_parser(
        "init",
        help="Adopt kaji in an existing GitHub repository",
        description=_INIT_DESCRIPTION,
        epilog=_INIT_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--profile",
        default=None,
        metavar="NAME",
        help="Your profile (required without a terminal when none is set yet)",
    )
    p.add_argument(
        "--remote",
        default=None,
        metavar="NAME",
        help="git remote that decides provider.github.repo and git_remote "
        "(required without a terminal when remotes point to different repositories)",
    )
    p.add_argument(
        "--setup-labels",
        action="store_true",
        help="Create the missing GitHub labels (approval; also retries later)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the local and GitHub changes only; write, create, and ask nothing",
    )


_DOCTOR_DESCRIPTION = """\
Diagnose whether this repository is ready for kaji, without changing anything.

Checks Git, the GitHub remote, gh (2.50.0 or newer) and its authentication, the
required GitHub labels, the official workflows and skills (every profile), the
configuration, the agent CLIs of your selected profile, uncommitted shared files,
and AGENTS.md. Each item shows OK, WARN, or NG with the reason and what to do next.

Diagnosis only: kaji doctor writes no files, changes nothing on GitHub, does not
refresh gh credentials, and starts no agent. Run it before the first kaji run.
"""

_DOCTOR_EPILOG = """\
exit status:
  0  no NG (warnings are allowed)
  1  one or more NG items (including outside a repository, broken settings,
     and network failures, which are never treated as success)

examples:
  kaji doctor && kaji run .kaji/wf/official/dev.yaml 123
  uv run kaji doctor                   in a repository made from the starter

guide: docs/guides/adopting-kaji.md
"""


def _register_doctor(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register ``kaji doctor`` (Issue #671)."""
    subparsers.add_parser(
        "doctor",
        help="Diagnose the kaji setup of this repository (read-only)",
        description=_DOCTOR_DESCRIPTION,
        epilog=_DOCTOR_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


_UPDATE_DESCRIPTION = """\
Update the official workflows, skills, agent definitions, kaji docs, and Codex
skill links that kaji init copied, to the version bundled with this kaji.

kaji update compares .kaji/manifest.json (what was distributed), the working
tree, and the bundled assets. It updates or removes only files you have not
edited, and adds new files only where nothing exists yet. If any path conflicts
(edited, deleted, occupied, wrong kind, invalid parent), nothing is written.
.kaji/manifest.json is rewritten last, only after everything succeeded.

It never touches .kaji/config.toml, .kaji/config.local.toml, the .gitignore
files, your own skills and documents, or GitHub labels. Run it after upgrading
the CLI (uv tool upgrade kaji), with the managed files committed.
"""

_UPDATE_EPILOG = """\
exit status:
  0  updated, already up to date, declined, or a dry run without conflicts
  1  conflicts, or a missing or broken manifest (nothing was written)
  2  outside a git repository, or no terminal without --yes
  3  no or broken bundled assets, or the update failed partway
     (the manifest is unchanged; fix the cause and rerun kaji update)

examples:
  kaji update --dry-run                show the plan only
  kaji update                          show the plan and ask before applying
  kaji update --yes                    apply without asking (AI agents, scripts)

guide: docs/guides/adopting-kaji.md#updating-kajis-assets
"""


def _register_update(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register ``kaji update`` (Issue #673).

    Abbreviated options are rejected: applying without a terminal needs the full ``--yes``
    (``--y`` or ``--ye`` must not approve writes).
    """
    p = subparsers.add_parser(
        "update",
        help="Update the official assets kaji init copied, keeping your edits",
        description=_UPDATE_DESCRIPTION,
        epilog=_UPDATE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the additions, updates, removals, and conflicts only; write and ask nothing",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="Apply without asking (the only way to apply without a terminal)",
    )


def _register_verdict(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register the internal ``verdict`` command group used inside agent steps (Issue #568).

    Every field defaults to an empty string so that a missing value is reported by the
    publish validation (exit 1, fixable in the same attempt) instead of argparse (exit 2).
    """
    verdict = subparsers.add_parser(
        "verdict", help="Agent step verdict helpers (internal; used inside kaji agent steps)"
    )
    verdict_subs = verdict.add_subparsers(dest="verdict_command", required=True)
    publish = verdict_subs.add_parser(
        "publish",
        help="Validate this agent step's verdict and publish verdict.yaml atomically",
    )
    publish.add_argument(
        "--status", default="", help="Verdict status; one of the step's on: keys (required)"
    )
    publish.add_argument("--reason", default="", help="Reason for the verdict (required)")
    publish.add_argument("--evidence", default="", help="Concrete evidence (required)")
    publish.add_argument(
        "--suggestion",
        default="",
        help="Next action; required for ABORT and BACK* statuses",
    )


def _register_close(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register the ``close`` command group used by ``/kaji-issue-close`` (Issue #721)."""
    close = subparsers.add_parser(
        "close", help="Merge an Issue's PR and clean up (used by the kaji-issue-close skill)"
    )
    subs = close.add_subparsers(dest="close_command", required=True)

    def pr_number(value: str) -> int:
        return int(parse_pr_number(value))

    def add(name: str, help_text: str, issue_help: str = "Issue ID") -> argparse.ArgumentParser:
        parser = subs.add_parser(name, help=help_text)
        parser.add_argument("issue_id", help=issue_help)
        return parser

    def add_pr(parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--pr", type=pr_number, required=True, help="PR number printed by `kaji close merge`"
        )

    def add_start(parser: argparse.ArgumentParser) -> None:
        # No default: forgetting the option must not lead to a merge without the approval check.
        start = parser.add_mutually_exclusive_group(required=True)
        start.add_argument(
            "--current-verdict-path",
            default=None,
            help="verdict_path of this step (started through the harness)",
        )
        start.add_argument(
            "--manual", action="store_true", help="Started by hand; the person is the approver"
        )

    merge = add("merge", "Check the approval and merge the PR")
    add_start(merge)
    cleanup = add("cleanup", "Remove the worktree and the branches, then update main")
    add_pr(cleanup)
    finish = add("finish", "Close the Issue, add state:done, and delete its temporary directory")
    add_pr(finish)
    add_start(finish)
    finish.add_argument(
        "--follow-up",
        required=True,
        help="'none', or the ID of the follow-up Issue that took over the unchecked items",
    )
    add(
        "mark-follow-up",
        "Add state:needs-maintainer to the follow-up Issue (only with [watch])",
        "follow-up Issue ID",
    )
    add("mark-done", "Add only state:done again after it failed in finish (only with [watch])")


def _register_starter(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register deterministic managed-starter helper commands."""
    starter = subparsers.add_parser("starter", help="Managed starter maintenance helpers")
    starter_subs = starter.add_subparsers(dest="starter_command", required=True)
    starter_subs.add_parser(
        "release-plan",
        help="Read release observations as JSON from stdin and emit a deterministic plan",
    )
    starter_subs.add_parser(
        "tracking-plan",
        help="Read tracking-issue observations as JSON from stdin and emit a deterministic plan",
    )
    starter_subs.add_parser(
        "task-plan",
        help="Read task-sync observations as JSON from stdin and emit a deterministic plan",
    )


def _register_config(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the ``config`` subcommand group.

    Phase 4 で ``kaji config provider-type`` を read-only で公開する。
    Skill / 自動化スクリプトが overlay (``.kaji/config.local.toml``) を
    考慮した正しい provider type を取得するための入口。
    """
    p = subparsers.add_parser("config", help="Read-only config inspection commands")
    config_subs = p.add_subparsers(dest="config_command", required=True)
    pt = config_subs.add_parser(
        "provider-type",
        help="Print resolved provider.type ('github')",
    )
    pt.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    # Issue #589: 手動起動の skill が harness 注入の `[default_branch]` の代わりに
    # overlay 込みの `provider.github.default_branch` を副作用なく取得するための read-only エントリ。
    db = config_subs.add_parser(
        "default-branch",
        help="Print resolved provider.github.default_branch (default: 'main')",
    )
    db.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    # Issue #582: 手動起動の skill が harness 注入の `output_language` の代わりに
    # `[output] language` の実効値を副作用なく取得するための read-only エントリ。
    ol = config_subs.add_parser(
        "output-language",
        help="Print resolved [output] language (default: 'en')",
    )
    ol.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    # Issue #305: kaji-incident-* skill 群が main worktree 基準の artifact root を
    # 副作用なく取得するための read-only エントリ。`kaji run` と同じ
    # `resolve_artifacts_dir()` を経由するため、feature worktree から呼んでも
    # main worktree に集約された run/state artifact の絶対パスを返す。
    ad = config_subs.add_parser(
        "artifacts-dir",
        help="Print resolved artifacts dir (main-worktree-based absolute path)",
    )
    ad.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    # Issue #397: `[paths].design_dir`（未設定時は legacy default `draft/design`）の実効値を
    # 副作用なく取得するための read-only エントリ。
    dd = config_subs.add_parser(
        "design-dir",
        help="Print effective design directory ([paths].design_dir or 'draft/design')",
    )
    dd.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )


def _register_run(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the `run` subcommand."""
    p = subparsers.add_parser("run", help="Run a workflow")
    p.add_argument("workflow", type=Path, help="Path to workflow YAML file")
    p.add_argument(
        "issue",
        type=str,
        help="Issue ID (GitHub number like '153')",
    )
    p.add_argument("--from", dest="from_step", help="Resume from a specific step")
    p.add_argument("--step", dest="single_step", help="Run a single step only")
    p.add_argument(
        "--before",
        dest="before_step",
        help="Stop just before dispatching <step> (exclusive barrier).",
    )
    p.add_argument(
        "--reset-cycle",
        dest="reset_cycle",
        action="store_true",
        help="Reset the iteration count of the cycle that --from's step belongs "
        "to before running (requires --from).",
    )
    p.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    p.add_argument("--quiet", action="store_true", help="Suppress agent output streaming")
    # Issue #235: 起動コンソール progress（stdlib logging）の閾値。--quiet とは独立で、
    # agent/exec の stdout streaming 抑制（--quiet）と harness progress 表示を分離する。
    p.add_argument(
        "--log-level",
        dest="log_level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Console progress log level (default: INFO).",
    )
    # Issue #224: per-run overrides for the [execution] runner backend. These take
    # precedence over both config.local.toml and config.toml (precedence 1).
    p.add_argument(
        "--agent-runner",
        dest="agent_runner",
        choices=["headless", "interactive-terminal"],
        default=None,
        help="Override the agent runner backend for this run.",
    )
    p.add_argument(
        "--interactive-terminal-backend",
        dest="interactive_terminal_backend",
        type=_interactive_terminal_backend,
        choices=["herdr"],
        default=None,
        help="Override the terminal backend used by the interactive runner.",
    )
    close_group = p.add_mutually_exclusive_group()
    close_group.add_argument(
        "--interactive-terminal-close-on-verdict",
        dest="close_on_verdict",
        action="store_true",
        default=None,
        help="Close the interactive terminal after the verdict is detected.",
    )
    close_group.add_argument(
        "--no-interactive-terminal-close-on-verdict",
        dest="close_on_verdict",
        action="store_false",
        default=None,
        help="Keep the interactive terminal open after the verdict is detected.",
    )
    _add_recovery_arguments(p)


def _add_recovery_arguments(p: argparse.ArgumentParser) -> None:
    """Issue #288: failure triage / auto recovery の per-run override と chain flag。"""
    triage_group = p.add_mutually_exclusive_group()
    triage_group.add_argument(
        "--failure-triage",
        dest="failure_triage",
        action="store_true",
        default=None,
        help="Classify the failure and record a triage report when the run fails.",
    )
    triage_group.add_argument(
        "--no-failure-triage",
        dest="failure_triage",
        action="store_false",
        default=None,
        help="Disable failure triage for this run.",
    )
    recover_group = p.add_mutually_exclusive_group()
    recover_group.add_argument(
        "--auto-recover",
        dest="auto_recover",
        action="store_true",
        default=None,
        help="Automatically resume once (per recovery chain) after a recoverable failure.",
    )
    recover_group.add_argument(
        "--no-auto-recover",
        dest="auto_recover",
        action="store_false",
        default=None,
        help="Disable the automatic child run for this run.",
    )
    # 以下 2 つは handler が child run 起動時に付与する内部伝播用（手動指定も可）。
    p.add_argument(
        "--recovery-root",
        dest="recovery_root",
        default=None,
        help="Root run_id of the recovery chain this run belongs to.",
    )
    p.add_argument(
        "--recovery-trigger",
        dest="recovery_trigger",
        choices=("auto_recover", "retry_failed_step", "series_resume"),
        default=None,
        help=(
            "What started this recovery child (recorded in recovery-chain.json; "
            "default auto_recover; requires --recovery-root)."
        ),
    )
    p.add_argument(
        "--recovery-parent",
        dest="recovery_parent",
        default=None,
        help="Direct parent run_id (requires --recovery-root).",
    )
    p.add_argument(
        "--profile",
        default=None,
        help=(
            "Profile that resolves step tiers to agent / model / effort "
            "(default: [execution] profile in config.local.toml / config.toml, then 'default')"
        ),
    )


def _register_recover(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the ``recover`` subcommand (Issue #288).

    失敗 run の artifact に対して failure triage handler を手動起動する入口。
    調査・再調査・opt-in 再開に使う。
    """
    p = subparsers.add_parser("recover", help="Run failure triage against a failed run's artifacts")
    p.add_argument("workflow", type=Path, help="Workflow YAML used by the target run")
    p.add_argument("issue", type=str, help="Issue ID (GitHub number)")
    p.add_argument(
        "--run-id",
        dest="run_id",
        default=None,
        help="Target run_id (default: the newest run for the issue).",
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--auto-recover",
        dest="auto_recover",
        action="store_true",
        default=False,
        help="Allow the handler to start a child run when the decision is 'resume'.",
    )
    mode.add_argument(
        "--retry-failed-step",
        dest="retry_failed_step",
        action="store_true",
        default=False,
        help=(
            "Retry the target run once from its failed step after kaji's safety gates pass "
            "(no triage decision, no recovery budget, no GitHub writes; exit 4 when refused)."
        ),
    )
    p.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )


def _register_status(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the read-only ``status`` subcommand (Issue #540)."""
    p = subparsers.add_parser(
        "status", help="Show run / series state (read-only; --json for the schema v1 output)"
    )
    p.add_argument("issues", nargs="*", help="Issue ID(s) (GitHub number or gh:<number>)")
    p.add_argument("--series", dest="series", default=None, help="Series id (_series/<id>)")
    p.add_argument("--json", action="store_true", help="Print the JSON document (schema v1)")
    p.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )


def _register_watch(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the ``watch`` subcommand (Issue #543)."""
    p = subparsers.add_parser("watch", help="Monitor series Issues and sync state:* labels")
    sub = p.add_subparsers(dest="watch_command", required=True)

    def workdir(parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--workdir",
            type=Path,
            default=Path.cwd(),
            help="Starting directory for config discovery (default: current directory)",
        )

    workdir(sub.add_parser("start", help="Start the monitor loop in a Herdr tab (idempotent)"))
    status = sub.add_parser("status", help="Show monitored Issues (read-only)")
    status.add_argument("--json", action="store_true", help="Print the JSON document (schema v1)")
    workdir(status)
    once = sub.add_parser("once", help="Run one poll")
    once.add_argument("--dry-run", action="store_true", help="Compute and print; write nothing")
    workdir(once)
    record = sub.add_parser("record", help="Record a triage outcome for an event")
    record.add_argument("--event", required=True, help="Event file under _watch/events/")
    record.add_argument(
        "--outcome",
        required=True,
        choices=(
            "handoff",
            "still-working",
            "not-stalled",
            "recovered",
            "continue-sent",
            "wait",
            "dialog-answered",
            "question-answered",
        ),
    )
    record.add_argument("--comment-url", default=None)
    record.add_argument("--summary", default=None)
    record.add_argument("--reason", default=None, help="Why (automatic recovery outcomes)")
    record.add_argument("--until", default=None, help="Resume time, ISO 8601 with zone (wait)")
    record.add_argument(
        "--path",
        dest="paths",
        action="append",
        default=None,
        help="Absolute path inside the repo checkouts (dialog-answered; repeatable)",
    )
    workdir(record)
    retry = sub.add_parser(
        "retry", help="Retry an environment-caused failure once (kaji recover --retry-failed-step)"
    )
    retry.add_argument("--event", required=True, help="aborted event file under _watch/events/")
    retry.add_argument("--reason", required=True, help="Why the failure is environment-caused")
    workdir(retry)
    send_continue = sub.add_parser(
        "send-continue",
        help="Send continue to the step pane through the shared continue ledger (exit 6: refused)",
    )
    send_continue.add_argument(
        "--event", required=True, help="pane_idle event file under _watch/events/"
    )
    workdir(send_continue)
    events = sub.add_parser("events", help="List events and records (read-only)")
    events.add_argument("--json", action="store_true", help="Print the JSON document (schema v2)")
    workdir(events)
    recoveries = sub.add_parser("recoveries", help="List automatic recoveries (read-only)")
    recoveries.add_argument("--issue", type=int, default=None, help="Only this Issue")
    recoveries.add_argument("--json", action="store_true", help="Print the JSON document")
    workdir(recoveries)


def _register_issue(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the `issue` subcommand.

    ``provider.type='github'`` → ``gh issue`` passthrough（``--repo`` 自動注入）。
    """
    p = subparsers.add_parser(
        "issue",
        help="Issue operations (provider-aware: github passthrough)",
        add_help=False,
    )
    p.add_argument("args", nargs=argparse.REMAINDER, help="Arguments forwarded to 'gh issue'")


def _register_pr(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register the `pr` subcommand.

    Phase 3-e: すべての引数を `gh pr` に転送する（`provider.type='github'` 時に
    ``--repo`` を自動注入）。`pr merge` は method flag
    (``--merge`` / ``--squash`` / ``--rebase``) を露出せず、内部で常に
    ``--merge`` (= ``--no-ff`` 相当) 固定で gh に渡す
    (`docs/guides/git-commit-flow.md` の merge 規約に従う)。
    """
    p = subparsers.add_parser(
        "pr",
        help="Pull request operations (Phase 1: gh pr passthrough)",
        add_help=False,
    )
    p.add_argument("args", nargs=argparse.REMAINDER, help="Arguments forwarded to 'gh pr'")


def _register_validate(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register the `validate` subcommand."""
    p = subparsers.add_parser("validate", help="Validate workflow YAML files")
    p.add_argument("files", nargs="+", type=Path, help="Workflow YAML file(s) to validate")
    p.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="Project root for skill lookup (default: auto-detect from config or pyproject.toml)",
    )
    p.add_argument(
        "--profile",
        default=None,
        help="Validate with this profile only (default: every profile in .kaji/config.toml)",
    )
    p.add_argument(
        "--show-resolved",
        action="store_true",
        help="Print each step's agent / model / effort after applying the profile(s)",
    )


def _register_series(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register sequential series validation and execution commands."""
    validate = subparsers.add_parser(
        "validate-series", help="Validate sequential series YAML files"
    )
    validate.add_argument("series", nargs="+", type=Path, help="Path(s) to series YAML file(s)")
    validate.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )

    run = subparsers.add_parser("run-series", help="Run a sequential issue series")
    run.add_argument("series", type=Path, help="Path to series YAML file")
    run.add_argument("--dry-run", action="store_true", help="Print the validated plan only")
    run.add_argument("--resume", action="store_true", help="Resume from persisted series state")
    run.add_argument(
        "--workdir",
        type=Path,
        default=Path.cwd(),
        help="Starting directory for config discovery (default: current directory)",
    )
    run.add_argument("--quiet", action="store_true", help="Pass --quiet to member workflows")

"""``main()`` dispatch + exit code mapping（#283 R1 で cli_main.py から分割）。"""

from __future__ import annotations

from .close import cmd_close
from .config import (
    cmd_config_artifacts_dir,
    cmd_config_default_branch,
    cmd_config_design_dir,
    cmd_config_output_language,
    cmd_config_provider_type,
)
from .doctor import cmd_doctor
from .exit_codes import EXIT_ABORT
from .init import cmd_init
from .issue import _handle_issue
from .parser import create_parser
from .pr import _handle_pr
from .recover import cmd_recover
from .run import cmd_run
from .series import cmd_run_series, cmd_validate_series
from .starter import cmd_starter_release_plan, cmd_starter_task_plan, cmd_starter_tracking_plan
from .status import cmd_status
from .update import cmd_update
from .validate import cmd_validate
from .verdict import cmd_verdict_publish
from .watch import cmd_watch


def main(argv: list[str] | None = None) -> int:
    """Main entrypoint."""
    parser = create_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        return cmd_init(args)
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "update":
        return cmd_update(args)
    if args.command == "recover":
        return cmd_recover(args)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "watch":
        return cmd_watch(args)
    if args.command == "validate":
        return cmd_validate(args)
    if args.command == "validate-series":
        return cmd_validate_series(args)
    if args.command == "run-series":
        return cmd_run_series(args)
    if args.command == "issue":
        return _handle_issue(args.args)
    if args.command == "pr":
        return _handle_pr(args.args)
    if args.command == "config":
        if args.config_command == "provider-type":
            return cmd_config_provider_type(args)
        if args.config_command == "default-branch":
            return cmd_config_default_branch(args)
        if args.config_command == "output-language":
            return cmd_config_output_language(args)
        if args.config_command == "artifacts-dir":
            return cmd_config_artifacts_dir(args)
        if args.config_command == "design-dir":
            return cmd_config_design_dir(args)
        parser.print_help()
        return EXIT_ABORT
    if args.command == "starter":
        if args.starter_command == "release-plan":
            return cmd_starter_release_plan()
        if args.starter_command == "tracking-plan":
            return cmd_starter_tracking_plan()
        if args.starter_command == "task-plan":
            return cmd_starter_task_plan()
        parser.print_help()
        return EXIT_ABORT
    if args.command == "close":
        return cmd_close(args)
    if args.command == "verdict":
        if args.verdict_command == "publish":
            return cmd_verdict_publish(args)
        parser.print_help()
        return EXIT_ABORT

    parser.print_help()
    return EXIT_ABORT

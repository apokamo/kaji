"""CLI handlers for sequential series validation and execution."""

from __future__ import annotations

import argparse
import sys

from ..artifacts import resolve_artifacts_dir
from ..config import KajiConfig
from ..errors import (
    ConfigLoadError,
    ConfigNotFoundError,
    HarnessError,
    SeriesAbortedError,
    SeriesInputError,
    SeriesValidationError,
)
from ..providers import actual_provider_type, get_provider
from ..providers.github import GitHubProviderError
from ..series import (
    SeriesRunner,
    inherited_member_profiles,
    load_series,
    member_profiles,
    parse_series,
    series_fingerprint,
    series_state_path,
    validate_series_members,
)
from .exit_codes import (
    EXIT_ABORT,
    EXIT_INVALID_INPUT,
    EXIT_OK,
    EXIT_RUNTIME_ERROR,
    EXIT_VALIDATION_ERROR,
)


def _discover_series_config(args: argparse.Namespace) -> KajiConfig:
    """Discover repository configuration from the explicit workdir."""
    start_dir = args.workdir.resolve()
    if not start_dir.is_dir():
        raise SeriesInputError(f"--workdir is not a directory: {args.workdir}")
    return KajiConfig.discover(start_dir=start_dir)


def cmd_validate_series(args: argparse.Namespace) -> int:
    """Validate a series without accessing provider or creating artifacts."""
    try:
        config = _discover_series_config(args)
    except (ConfigNotFoundError, ConfigLoadError, SeriesInputError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    failed = False
    for path in args.series:
        try:
            series = load_series(path.resolve(), config)
        except SeriesValidationError as exc:
            failed = True
            print(f"✗ {path}", file=sys.stderr)
            for error in exc.errors:
                print(f"  - {error}", file=sys.stderr)
        else:
            print(f"✓ {path} ({len(series.members)} members)")
    return EXIT_VALIDATION_ERROR if failed else EXIT_OK


def cmd_run_series(args: argparse.Namespace) -> int:
    """Print a dry-run plan or execute a validated sequential series."""
    try:
        config = _discover_series_config(args)
        provider = get_provider(config)
        if actual_provider_type(config) != "github":
            raise SeriesInputError("run-series requires provider.type='github'")
        # Issue #612: --resume で再開する member は親 run の記録の名前、それ以外は現在の選択。
        # 同じ名前で preflight・dry-run の表示・子 run の argv をそろえる。
        # closed の Issue の member は再開されない（runner が完了として飛ばすか止める）ので、
        # その親の記録は読まない。
        resume_artifacts_dir = resolve_artifacts_dir(config) if args.resume else None
        series = parse_series(args.series.resolve())
        inherited = (
            inherited_member_profiles(
                series_state_path(resume_artifacts_dir, series.id),
                resume_artifacts_dir,
                lambda issue: provider.view_issue(str(issue)).state == "closed",
            )
            if resume_artifacts_dir is not None
            else {}
        )
        validate_series_members(series, config, inherited)
        fingerprint = series_fingerprint(series)
        if args.dry_run:
            profiles = member_profiles(series, config, inherited)
            print(f"✓ {args.series} ({len(series.members)} members)")
            print(f"fingerprint: {fingerprint}")
            for index, member in enumerate(series.members, start=1):
                profile = profiles[index - 1]
                name = profile.selection.name or "(none)"
                print(
                    f"{index}. issue #{member.issue}: {member.workflow} "
                    f"profile={name} ({profile.origin})"
                )
            return EXIT_OK
        runner = SeriesRunner(
            config=series,
            repo_root=config.repo_root,
            artifacts_dir=resume_artifacts_dir or resolve_artifacts_dir(config),
            provider=provider,
            quiet=args.quiet,
        )
        return runner.run(resume=args.resume)
    except SeriesValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except (ConfigNotFoundError, ConfigLoadError, SeriesInputError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except SeriesAbortedError as exc:
        print(f"Series stopped: {exc}", file=sys.stderr)
        return EXIT_ABORT
    except HarnessError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    except (GitHubProviderError, OSError) as exc:
        print(f"Runtime error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR

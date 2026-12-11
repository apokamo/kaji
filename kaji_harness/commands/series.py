"""CLI handlers for sequential series validation and execution."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from functools import cache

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
    MemberProfile,
    SeriesConfig,
    SeriesRunner,
    inherited_member_profiles,
    load_series,
    member_profiles,
    parse_series,
    recorded_member_profiles,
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


def _member_profile_lines(series: SeriesConfig, profiles: Sequence[MemberProfile]) -> list[str]:
    """Return one ``<n>. issue #<issue>: <workflow> profile=<name> (<origin>)`` per member."""
    return [
        profile.format_line(number, member.issue, member.workflow)
        for number, (member, profile) in enumerate(zip(series.members, profiles, strict=True), 1)
    ]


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
            profiles = member_profiles(series, config, {})
        except SeriesValidationError as exc:
            failed = True
            print(f"✗ {path}", file=sys.stderr)
            for error in exc.errors:
                print(f"  - {error}", file=sys.stderr)
        else:
            print(f"✓ {path} ({len(series.members)} members)")
            for line in _member_profile_lines(series, profiles):
                print(f"  {line}")
    return EXIT_VALIDATION_ERROR if failed else EXIT_OK


def cmd_run_series(args: argparse.Namespace) -> int:
    """Print a dry-run plan or execute a validated sequential series."""
    try:
        config = _discover_series_config(args)
        provider = get_provider(config)
        if actual_provider_type(config) != "github":
            raise SeriesInputError("run-series requires provider.type='github'")
        # Issue #612 / #638: 各 member の profile 名を起動前に決め、preflight・表示・子 run の
        # argv（--profile）をその名前でそろえる。--resume は 親 run の記録 > state の記録名 >
        # member の profile > 設定。closed の Issue の member は再開も起動もされない（runner が
        # 完了として飛ばすか止める）ので、その親の記録も state の記録名も読まない。
        resume_artifacts_dir = resolve_artifacts_dir(config) if args.resume else None
        series = parse_series(args.series.resolve())
        inherited: dict[int, str] = {}
        recorded: dict[int, str] = {}
        if resume_artifacts_dir is not None:

            @cache
            def issue_closed(issue: int) -> bool:
                return provider.view_issue(str(issue)).state == "closed"

            state_path = series_state_path(resume_artifacts_dir, series.id)
            inherited = inherited_member_profiles(state_path, resume_artifacts_dir, issue_closed)
            recorded = recorded_member_profiles(state_path, issue_closed)
        validate_series_members(series, config, inherited, recorded)
        profiles = member_profiles(series, config, inherited, recorded)
        fingerprint = series_fingerprint(series)
        if args.dry_run:
            print(f"✓ {args.series} ({len(series.members)} members)")
            print(f"fingerprint: {fingerprint}")
            for line in _member_profile_lines(series, profiles):
                print(line)
            return EXIT_OK
        runner = SeriesRunner(
            config=series,
            repo_root=config.repo_root,
            artifacts_dir=resume_artifacts_dir or resolve_artifacts_dir(config),
            provider=provider,
            quiet=args.quiet,
            member_profiles=[profile.selection.name for profile in profiles],
        )
        if not args.resume:
            for line in _member_profile_lines(series, profiles):
                print(f"series {series.id}: {line}")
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

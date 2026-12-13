"""CLI of ``python -m kaji_harness.scripts.maintainer_sweep`` (Issue #546).

- ``collect``: GET only. Writes ``collected.json`` into a new sweep folder.
- ``table``: no write to GitHub. Prints the plan and ``plan-sha256``; ``--ops-output`` writes
  ``ops.json``.
- ``apply``: writes to GitHub only with ``--approved-plan-sha`` that matches the rebuilt plan.

Exit codes (same values as ``kaji_harness.commands.exit_codes``; scripts do not import the
command layer): 0 done, 2 input / precondition violation, 3 GitHub failure, 4 external change.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from kaji_harness.artifacts import resolve_artifacts_dir
from kaji_harness.config import KajiConfig
from kaji_harness.errors import ConfigLoadError, ConfigNotFoundError, WatchPreconditionError
from kaji_harness.providers import IssueProvider, get_provider
from kaji_harness.scripts.maintainer_sweep.apply import (
    EXIT_INVALID_INPUT,
    EXIT_OK,
    EXIT_RUNTIME_ERROR,
    Applier,
    ApplyStopError,
    verify_approval,
    verify_target_repo,
)
from kaji_harness.scripts.maintainer_sweep.collect import (
    collect_issues,
    new_sweep_id,
    sweep_root,
    write_collected,
)
from kaji_harness.scripts.maintainer_sweep.github import GhRunner, SweepGitHub, SweepGitHubError
from kaji_harness.scripts.maintainer_sweep.models import (
    SCHEMA_VERSION,
    Collected,
    IncidentLabels,
    OpsFile,
    SweepInputError,
    load_collected,
    write_json_atomic,
)
from kaji_harness.scripts.maintainer_sweep.table import PlanValidationError, build_plan
from kaji_harness.scripts.watch_labels import apply_action
from kaji_harness.watch.preflight import check_watch_preconditions

__all__ = ["create_parser", "main"]


def create_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(
        prog="python -m kaji_harness.scripts.maintainer_sweep",
        description="Deterministic part of the /kaji-maintainer-sweep skill",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="collect open follow-up / incident Issues")
    collect.add_argument("--workdir", default=".")
    collect.add_argument("--today", default=None, help="YYYY-MM-DD (tests)")
    table = sub.add_parser("table", help="validate judgements and print the plan")
    table.add_argument("--sweep", required=True)
    table.add_argument("--ops-output", action="store_true")
    table.add_argument("--workdir", default=".")
    apply = sub.add_parser("apply", help="run the approved ops")
    apply.add_argument("--sweep", required=True)
    apply.add_argument("--approved-plan-sha", required=True)
    apply.add_argument("--workdir", default=".")
    return parser


def _load_config(workdir: str) -> KajiConfig:
    config = KajiConfig.discover(start_dir=Path(workdir).resolve())
    if config.provider is None or config.provider.type != "github":
        raise SweepInputError("maintainer sweep requires provider.type = 'github'")
    if not config.provider.github.repo:
        raise SweepInputError("provider.github.repo is not set")
    return config


def _sweep_dir(config: KajiConfig, sweep_id: str) -> Path:
    if "/" in sweep_id or sweep_id in ("", ".", ".."):
        raise SweepInputError(f"invalid sweep id: {sweep_id!r}")
    path = sweep_root(resolve_artifacts_dir(config)) / sweep_id
    if not (path / "collected.json").is_file():
        raise SweepInputError(f"sweep not found: {path}")
    return path


def _run_collect(args: argparse.Namespace, config: KajiConfig, runner: GhRunner | None) -> int:
    assert config.provider is not None
    today = date.fromisoformat(args.today) if args.today else date.today()
    moment = datetime.now().astimezone()
    artifacts_dir = resolve_artifacts_dir(config)
    sweep_id = new_sweep_id(artifacts_dir, moment)
    client = SweepGitHub(config.provider.github.repo, runner)
    incident = config.incident
    try:
        collected = collect_issues(
            client,
            sweep_id=sweep_id,
            today=today,
            collected_at=moment.isoformat(timespec="seconds"),
            incident_labels=IncidentLabels(
                kind_label=incident.kind_label,
                initial_status_label=incident.initial_status_label,
                transient_label=incident.transient_label,
            ),
            watch_declared=config.watch is not None,
        )
    except SweepGitHubError as exc:
        print(f"Error: collection is incomplete: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    sweep_dir = sweep_root(artifacts_dir) / sweep_id
    write_collected(sweep_dir, collected)
    counts = {
        kind: sum(1 for issue in collected.issues if issue.kind == kind)
        for kind in ("followup", "incident")
    }
    print(f"sweep: {sweep_id}")
    print(f"dir: {sweep_dir}")
    print(f"followup: {counts['followup']} / incident: {counts['incident']}")
    for issue in collected.issues:
        timing = issue.timing.status if issue.timing is not None else "-"
        print(f"- #{issue.number} {issue.kind} timing={timing} {issue.title}")
    return EXIT_OK


def _run_table(args: argparse.Namespace, config: KajiConfig) -> int:
    sweep_dir = _sweep_dir(config, args.sweep)
    collected = load_collected(sweep_dir / "collected.json")
    try:
        plan = build_plan(collected, sweep_dir)
    except PlanValidationError as exc:
        for violation in exc.violations:
            print(f"violation: {violation}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    sys.stdout.write(plan.text)
    print(f"\nplan-sha256: {plan.sha256}")
    if args.ops_output:
        ops_file = OpsFile(
            schema_version=SCHEMA_VERSION,
            sweep_id=collected.sweep_id,
            plan_sha256=plan.sha256,
            ops=plan.ops,
        )
        write_json_atomic(sweep_dir / "ops.json", ops_file.model_dump_json(indent=2) + "\n")
        print(f"ops: {sweep_dir / 'ops.json'}")
    return EXIT_OK


def _default_mark_done(provider: IssueProvider, number: int) -> None:
    apply_action(provider, "mark-done", str(number))


def _run_apply(
    args: argparse.Namespace,
    config: KajiConfig,
    runner: GhRunner | None,
    provider: IssueProvider | None,
) -> int:
    assert config.provider is not None
    sweep_dir = _sweep_dir(config, args.sweep)
    collected: Collected = load_collected(sweep_dir / "collected.json")
    applier: Applier | None = None
    try:
        verify_target_repo(collected, config.provider.github.repo)
        resolved = provider if provider is not None else get_provider(config)
        ops = verify_approval(collected, sweep_dir, args.approved_plan_sha)
        if any(op.op == "mark-done" for op in ops):
            try:
                check_watch_preconditions(config, require_herdr=False, provider=resolved)
            except WatchPreconditionError as exc:
                raise ApplyStopError(EXIT_INVALID_INPUT, str(exc)) from exc
            except Exception as exc:  # noqa: BLE001 — label list failure (gh) maps to exit 3
                raise ApplyStopError(EXIT_RUNTIME_ERROR, f"failed to list labels: {exc}") from exc
        applier = Applier(
            sweep_dir=sweep_dir,
            collected=collected,
            ops=ops,
            provider=resolved,
            reader=SweepGitHub(config.provider.github.repo, runner),
            mark_done=_default_mark_done,
        )
        lines = applier.run()
    except ApplyStopError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        if applier is not None:
            done, remaining = applier.remaining()
            print(f"done seqs: {done}", file=sys.stderr)
            print(f"remaining seqs: {remaining}", file=sys.stderr)
        return exc.code
    for line in lines:
        print(line)
    print(f"applied: {len(lines)} ops (sweep {collected.sweep_id})")
    return EXIT_OK


def main(
    argv: list[str] | None = None,
    *,
    runner: GhRunner | None = None,
    provider: IssueProvider | None = None,
) -> int:
    """Run a subcommand and return the process exit code.

    Args:
        argv: Arguments (``sys.argv`` when omitted).
        runner: Injected ``gh`` runner for the GET layer (tests).
        provider: Injected write provider (tests).

    Returns:
        0 done, 2 input / precondition violation, 3 GitHub failure, 4 external change.
    """
    args = create_parser().parse_args(argv)
    try:
        config = _load_config(args.workdir)
        if args.command == "collect":
            return _run_collect(args, config, runner)
        if args.command == "table":
            return _run_table(args, config)
        return _run_apply(args, config, runner, provider)
    except (ConfigNotFoundError, ConfigLoadError, SweepInputError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

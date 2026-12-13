"""Small tests for ``kaji doctor`` (Issue #671): pure logic with fake ``git`` / ``gh`` callers."""

from __future__ import annotations

import ast
import os
import subprocess
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from kaji_harness.commands.doctor import format_report
from kaji_harness.config import (
    ExecutionConfig,
    GitHubProviderConfig,
    KajiConfig,
    PathsConfig,
    ProviderConfig,
)
from kaji_harness.doctor import CHECKS, Check, CheckResult, DoctorContext, Status, has_ng, proc
from kaji_harness.doctor import checks as doctor_checks
from kaji_harness.doctor.redact import summarize
from kaji_harness.doctor.runner import run_checks
from kaji_harness.errors import ConfigLoadError
from kaji_harness.models import Step, Workflow
from kaji_harness.profiles import Profile, ProfileSelection, TierBinding

pytestmark = pytest.mark.small

SECRET = "SECRET-xyz"
_DOCTOR_DIR = Path(__file__).resolve().parents[1] / "kaji_harness" / "doctor"


class FakeRunner:
    """Answers ``git`` / ``gh`` calls from a table and records them (args, token)."""

    def __init__(self, answers: dict[tuple[str, ...], proc.ProcResult] | None = None) -> None:
        self.answers = answers or {}
        self.calls: list[tuple[tuple[str, ...], str | None]] = []

    def __call__(
        self, args: Sequence[str], *, cwd: Path, token: str | None = None
    ) -> proc.ProcResult:
        key = tuple(args)
        self.calls.append((key, token))
        return self.answers.get(key, proc.ProcResult(returncode=1))


def _ok(stdout: str = "") -> proc.ProcResult:
    return proc.ProcResult(returncode=0, stdout=stdout)


def _config(
    repo: str = "acme/widget",
    *,
    profile: str | None = None,
    profiles: dict[str, Profile] | None = None,
) -> KajiConfig:
    return KajiConfig(
        repo_root=Path("/repo"),
        paths=PathsConfig(artifacts_dir=".kaji-artifacts", skill_dir=".claude/skills"),
        execution=ExecutionConfig(
            default_timeout=60,
            profile=profile,
            profile_source="config.local" if profile is not None else None,
        ),
        provider=ProviderConfig(type="github", github=GitHubProviderConfig(repo=repo)),
        profiles=profiles or {},
    )


def _ctx(
    *,
    git: FakeRunner | None = None,
    gh: FakeRunner | None = None,
    config: KajiConfig | None = None,
    shared_repo: str | None = "acme/widget",
    binaries: tuple[str, ...] = ("git", "gh", "claude", "codex"),
) -> DoctorContext:
    return DoctorContext(
        cwd=Path("/repo"),
        which=lambda name: f"/usr/bin/{name}" if name in binaries else None,
        git=git or FakeRunner(),
        gh=gh or FakeRunner(),
        running_version="9.9.9",
        root=Path("/repo"),
        config=config,
        shared_repo=shared_repo,
    )


def _binding(agent: str) -> TierBinding:
    return TierBinding(agent=agent, model="m", effort="high")


_PROFILES = {
    "default": Profile(tiers={"thinker": _binding("claude"), "doer": _binding("codex")}),
    "claude-only": Profile(tiers={"thinker": _binding("claude"), "doer": _binding("claude")}),
}


def _workflow() -> Workflow:
    return Workflow(
        name="dev",
        description="",
        execution_policy="auto",
        steps=[
            Step(id="design", skill="s", tier="thinker"),
            Step(id="code", skill="s", tier="doer"),
        ],
    )


# ---- runner ---------------------------------------------------------------------------------


def _fixed(check_id: str, status: Status) -> Check:
    return Check(check_id, (), lambda _ctx: CheckResult(check_id, status, "fixed"))


class TestRunner:
    def test_dependent_of_ng_is_not_run_and_names_the_prerequisite(self) -> None:
        ran: list[str] = []

        def dependent(_ctx: DoctorContext) -> CheckResult:
            ran.append("b")
            return CheckResult("b", Status.OK, "ran")

        results = run_checks([_fixed("a", Status.NG), Check("b", ("a",), dependent)], _ctx())
        assert ran == []
        assert results[1].status is Status.NG
        assert "prerequisite a is NG" in results[1].reason
        assert results[1].next_steps == ("fix a, then run kaji doctor again",)

    def test_independent_checks_run_after_ng_and_exception(self) -> None:
        def boom(_ctx: DoctorContext) -> CheckResult:
            raise RuntimeError(f"token {SECRET}")

        results = run_checks(
            [_fixed("a", Status.NG), Check("b", (), boom), _fixed("c", Status.OK)], _ctx()
        )
        assert [r.status for r in results] == [Status.NG, Status.NG, Status.OK]
        assert "RuntimeError" in results[1].reason
        assert SECRET not in results[1].reason

    def test_warn_prerequisite_does_not_block(self) -> None:
        results = run_checks([_fixed("a", Status.WARN), _fixed("b", Status.OK)], _ctx())
        assert results[1].status is Status.OK

    def test_dependency_on_a_later_check_is_a_definition_error(self) -> None:
        with pytest.raises(ValueError):
            run_checks([Check("a", ("b",), lambda _c: CheckResult("a", Status.OK, ""))], _ctx())

    @pytest.mark.parametrize(
        ("statuses", "expected"),
        [
            ([Status.OK], False),
            ([Status.OK, Status.WARN], False),
            ([Status.WARN, Status.NG], True),
            ([Status.NG, Status.NG], True),
        ],
    )
    def test_has_ng(self, statuses: list[Status], expected: bool) -> None:
        assert has_ng([CheckResult("x", s, "") for s in statuses]) is expected

    def test_checks_are_in_the_designed_order_and_dependencies_point_backwards(self) -> None:
        ids = [check.id for check in CHECKS]
        assert ids == [
            "git",
            "config",
            "remote",
            "gh",
            "gh-auth",
            "labels",
            "workflows",
            "manifest",
            "agents",
            "uncommitted",
            "agents-md",
        ]
        for index, check in enumerate(CHECKS):
            assert set(check.depends_on) <= set(ids[:index])

    def test_report_format_and_summary(self) -> None:
        lines = format_report(
            [
                CheckResult("git", Status.OK, "fine"),
                CheckResult("gh-auth", Status.NG, "not logged in", ("gh auth login",)),
                CheckResult("agents-md", Status.WARN, "AGENTS.md not found", ("add it",)),
            ],
            Path("/repo"),
        )
        assert lines[0] == "kaji doctor: /repo"
        assert lines[1].startswith("[OK]   git")
        assert lines[2].startswith("[NG]   gh-auth")
        assert lines[3].strip() == "next: gh auth login"
        assert lines[4].startswith("[WARN] agents-md")
        assert lines[-1] == "Summary: 1 OK, 1 WARN, 1 NG"


# ---- gh -------------------------------------------------------------------------------------


class TestGhVersion:
    @pytest.mark.parametrize(
        ("stdout", "status"),
        [
            ("gh version 2.50.0 (2024-05-29)\nhttps://...", Status.OK),
            ("gh version 2.49.9 (2024-05-01)", Status.NG),
            ("gh version 3.0.0", Status.OK),
            ("custom build", Status.WARN),
            ("", Status.WARN),
        ],
    )
    def test_version_threshold(self, stdout: str, status: Status) -> None:
        gh = FakeRunner({("--version",): _ok(stdout)})
        assert doctor_checks.check_gh(_ctx(gh=gh)).status is status

    def test_non_zero_exit_is_ng_without_output(self) -> None:
        gh = FakeRunner({("--version",): proc.ProcResult(returncode=3, stdout=SECRET)})
        result = doctor_checks.check_gh(_ctx(gh=gh))
        assert result.status is Status.NG
        assert SECRET not in result.reason

    def test_missing_gh_is_ng(self) -> None:
        result = doctor_checks.check_gh(_ctx(binaries=("git",)))
        assert result.status is Status.NG
        assert "2.50.0" in result.next_steps[0]

    def test_timeout_is_ng(self) -> None:
        gh = FakeRunner({("--version",): proc.ProcResult(returncode=None, timed_out=True)})
        assert doctor_checks.check_gh(_ctx(gh=gh)).status is Status.NG


_TOKEN_HELP_NEW = ("auth", "token", "--help")
_TOKEN_NEW = ("auth", "token", "--hostname", "github.com", "--no-refresh")
_TOKEN_OLD = ("auth", "token", "--hostname", "github.com")
_API_REPO = ("api", "--method", "GET", "--hostname", "github.com", "repos/acme/widget")
_CREDENTIAL_REPO = f"https://x-access-token:{SECRET}@github.com/acme/widget.git"


class TestGhAuth:
    def test_uses_no_refresh_when_available_and_passes_token_only_to_api(self) -> None:
        gh = FakeRunner(
            {
                _TOKEN_HELP_NEW: _ok("--hostname string\n--no-refresh  do not refresh"),
                _TOKEN_NEW: _ok(f"{SECRET}\n"),
                _API_REPO: _ok("{}"),
            }
        )
        ctx = _ctx(gh=gh, config=_config())
        result = doctor_checks.check_gh_auth(ctx)
        assert result.status is Status.OK
        assert gh.calls == [(_TOKEN_HELP_NEW, None), (_TOKEN_NEW, None), (_API_REPO, SECRET)]
        assert ctx.gh_token == SECRET
        assert SECRET not in repr(ctx)
        assert SECRET not in result.reason

    def test_old_gh_without_no_refresh(self) -> None:
        gh = FakeRunner(
            {_TOKEN_HELP_NEW: _ok("--hostname string"), _TOKEN_OLD: _ok("tok"), _API_REPO: _ok()}
        )
        assert doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config())).status is Status.OK
        assert (_TOKEN_OLD, None) in gh.calls
        assert all("--no-refresh" not in args for args, _ in gh.calls)

    def test_no_token_means_gh_auth_login(self) -> None:
        gh = FakeRunner({_TOKEN_HELP_NEW: _ok("")})
        result = doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config()))
        assert result.status is Status.NG
        assert result.next_steps == ("gh auth login",)

    def test_api_failure_suggests_refresh_and_login(self) -> None:
        gh = FakeRunner(
            {
                _TOKEN_HELP_NEW: _ok(""),
                _TOKEN_OLD: _ok("tok"),
                _API_REPO: proc.ProcResult(returncode=1, stdout=SECRET),
            }
        )
        result = doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config()))
        assert result.status is Status.NG
        joined = " ".join(result.next_steps)
        assert "gh auth refresh" in joined and "gh auth login" in joined
        assert SECRET not in result.reason + joined

    def test_never_calls_auth_status_or_refresh(self) -> None:
        gh = FakeRunner({_TOKEN_HELP_NEW: _ok(""), _TOKEN_OLD: _ok("tok"), _API_REPO: _ok()})
        doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config()))
        for args, _ in gh.calls:
            assert args[:2] not in {("auth", "status"), ("auth", "refresh")}
            if args[0] == "api":
                assert args[1:3] == ("--method", "GET")

    def test_placeholder_repo_is_not_sent_to_gh(self) -> None:
        gh = FakeRunner()
        result = doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config("<owner>/<repo>")))
        assert result.status is Status.NG
        assert gh.calls == []

    def test_credential_url_repo_is_not_shown_or_sent(self) -> None:
        gh = FakeRunner()
        result = doctor_checks.check_gh_auth(_ctx(gh=gh, config=_config(_CREDENTIAL_REPO)))
        assert result.status is Status.NG
        assert gh.calls == []
        assert SECRET not in "\n".join(format_report([result], Path("/repo")))

    @pytest.mark.parametrize(
        "help_answer",
        [proc.ProcResult(returncode=1), proc.ProcResult(returncode=1, stdout="--no-refresh")],
    )
    def test_failed_token_help_stops_before_reading_the_token(
        self, help_answer: proc.ProcResult
    ) -> None:
        gh = FakeRunner({_TOKEN_HELP_NEW: help_answer, _TOKEN_OLD: _ok("tok"), _API_REPO: _ok()})
        ctx = _ctx(gh=gh, config=_config())
        result = doctor_checks.check_gh_auth(ctx)
        assert result.status is Status.NG
        assert gh.calls == [(_TOKEN_HELP_NEW, None)]
        assert ctx.gh_token is None

    def test_api_host_is_pinned_even_with_another_gh_host(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GH_HOST", "enterprise.example.test")
        calls: list[list[str]] = []

        def fake_run(
            argv: Sequence[str], *, cwd: Path | None, timeout: float, env: dict[str, str] | None
        ) -> proc.ProcResult:
            calls.append(list(argv))
            if "--help" in argv:
                return _ok("--no-refresh")
            return _ok("tok" if argv[1] == "auth" else "[]")

        monkeypatch.setattr(proc, "_run", fake_run)
        ctx = _ctx(config=_config())
        ctx.gh = proc.run_gh
        assert doctor_checks.check_gh_auth(ctx).status is Status.OK
        doctor_checks.check_labels(ctx)
        api_calls = [argv for argv in calls if argv[1] == "api"]
        assert len(api_calls) == 2
        for argv in api_calls:
            assert argv[argv.index("--hostname") + 1] == "github.com"


# ---- remote ---------------------------------------------------------------------------------


def _remote_git(url: str) -> FakeRunner:
    return FakeRunner({("remote", "get-url", "origin"): _ok(url + "\n")})


class TestRemote:
    def test_case_insensitive_match(self) -> None:
        result = doctor_checks.check_remote(
            _ctx(git=_remote_git("git@github.com:Acme/Widget.git"), config=_config())
        )
        assert result.status is Status.OK

    def test_placeholder_repo_is_ng(self) -> None:
        result = doctor_checks.check_remote(
            _ctx(
                git=_remote_git("https://github.com/acme/widget.git"),
                config=_config("<owner>/<repo>"),
            )
        )
        assert result.status is Status.NG
        assert 'repo = "acme/widget"' in result.next_steps[0]

    def test_non_github_remote_is_ng_and_url_is_not_shown(self) -> None:
        url = f"https://user:{SECRET}@gitlab.example.com/acme/widget.git"
        result = doctor_checks.check_remote(_ctx(git=_remote_git(url), config=_config()))
        assert result.status is Status.NG
        assert SECRET not in result.reason + " ".join(result.next_steps)

    def test_credential_url_in_repo_setting_is_not_shown(self) -> None:
        result = doctor_checks.check_remote(
            _ctx(
                git=_remote_git("https://github.com/acme/widget.git"),
                config=_config(_CREDENTIAL_REPO),
            )
        )
        assert result.status is Status.NG
        assert 'repo = "acme/widget"' in result.next_steps[0]
        assert SECRET not in "\n".join(format_report([result], Path("/repo")))

    def test_credential_url_as_shared_repo_is_not_shown(self) -> None:
        result = doctor_checks.check_remote(
            _ctx(
                git=_remote_git("https://github.com/acme/widget.git"),
                config=_config(),
                shared_repo=_CREDENTIAL_REPO,
            )
        )
        assert result.status is Status.WARN
        assert "(not owner/repo)" in result.reason
        assert SECRET not in "\n".join(format_report([result], Path("/repo")))

    def test_credentials_in_github_url_are_not_shown(self) -> None:
        url = f"https://x-access-token:{SECRET}@github.com/acme/widget.git"
        result = doctor_checks.check_remote(_ctx(git=_remote_git(url), config=_config()))
        assert result.status is Status.OK
        assert SECRET not in result.reason

    def test_missing_remote_is_ng(self) -> None:
        result = doctor_checks.check_remote(_ctx(config=_config()))
        assert result.status is Status.NG

    def test_effective_differs_from_shared_is_warn(self) -> None:
        result = doctor_checks.check_remote(
            _ctx(
                git=_remote_git("https://github.com/acme/fork.git"),
                config=_config("acme/fork"),
                shared_repo="acme/widget",
            )
        )
        assert result.status is Status.WARN
        assert "acme/fork" in result.reason and "acme/widget" in result.reason


# ---- labels ---------------------------------------------------------------------------------

_ALL_LABELS = [
    "type:feature",
    "type:bug",
    "type:refactor",
    "type:docs",
    "type:test",
    "type:chore",
    "type:perf",
    "type:security",
    "kaji:incident",
    "kaji:incident:investigating",
    "kaji:incident:cause:transient",
]


def _labels_api(repo: str) -> tuple[str, ...]:
    return (
        "api",
        "--method",
        "GET",
        "--hostname",
        "github.com",
        "--paginate",
        "--slurp",
        f"repos/{repo}/labels?per_page=100",
    )


def _pages(names: list[str]) -> str:
    import json

    return json.dumps([[{"name": n} for n in names[:5]], [{"name": n} for n in names[5:]]])


class TestLabels:
    def test_all_present_across_pages(self) -> None:
        gh = FakeRunner({_labels_api("acme/widget"): _ok(_pages(_ALL_LABELS))})
        ctx = _ctx(gh=gh, config=_config())
        ctx.gh_token = "tok"
        assert doctor_checks.check_labels(ctx).status is Status.OK
        assert gh.calls[0][1] == "tok"

    def test_some_missing_suggests_init(self) -> None:
        gh = FakeRunner({_labels_api("acme/widget"): _ok(_pages(_ALL_LABELS[:-2]))})
        result = doctor_checks.check_labels(_ctx(gh=gh, config=_config()))
        assert result.status is Status.NG
        assert "kaji:incident:investigating" in result.reason
        assert result.next_steps == ("kaji init --setup-labels",)

    @pytest.mark.parametrize(
        "answer",
        [
            proc.ProcResult(returncode=1, stdout="[]"),
            proc.ProcResult(returncode=None, timed_out=True),
            proc.ProcResult(returncode=0, stdout="not json"),
            proc.ProcResult(returncode=0, stdout='[[{"color": "fff"}]]'),
        ],
    )
    def test_listing_failure_does_not_determine_missing(self, answer: proc.ProcResult) -> None:
        gh = FakeRunner({_labels_api("acme/widget"): answer})
        result = doctor_checks.check_labels(_ctx(gh=gh, config=_config()))
        assert result.status is Status.NG
        assert "not determined" in result.reason
        assert "kaji init --setup-labels" not in " ".join(result.next_steps)

    def test_effective_differs_from_shared_does_not_offer_init_alone(self) -> None:
        gh = FakeRunner({_labels_api("acme/fork"): _ok(_pages(["type:feature"]))})
        result = doctor_checks.check_labels(
            _ctx(gh=gh, config=_config("acme/fork"), shared_repo="acme/widget")
        )
        assert result.status is Status.NG
        assert "kaji init --setup-labels" not in result.next_steps
        assert "[provider.github]" in result.next_steps[0]
        assert "type:bug" in result.next_steps[1]
        assert [args for args, _ in gh.calls] == [_labels_api("acme/fork")]

    def test_credential_url_as_shared_repo_is_not_shown(self) -> None:
        gh = FakeRunner({_labels_api("acme/fork"): _ok(_pages(["type:feature"]))})
        result = doctor_checks.check_labels(
            _ctx(gh=gh, config=_config("acme/fork"), shared_repo=_CREDENTIAL_REPO)
        )
        assert result.status is Status.NG
        assert "(not owner/repo)" in result.reason
        assert SECRET not in "\n".join(format_report([result], Path("/repo")))


# ---- agents ---------------------------------------------------------------------------------


class TestAgents:
    def _ctx_with(self, profile: str | None, binaries: tuple[str, ...]) -> DoctorContext:
        ctx = _ctx(config=_config(profile=profile, profiles=_PROFILES), binaries=binaries)
        ctx.workflows = {".kaji/wf/official/dev.yaml": _workflow()}
        return ctx

    def test_claude_only_does_not_require_codex(self) -> None:
        result = doctor_checks.check_agents(self._ctx_with("claude-only", ("claude",)))
        assert result.status is Status.OK

    def test_default_requires_both(self) -> None:
        result = doctor_checks.check_agents(self._ctx_with(None, ("claude",)))
        assert result.status is Status.NG
        assert "codex" in result.reason
        assert "kaji init --profile claude-only" in result.next_steps[1]

    def test_undefined_profile_is_ng(self) -> None:
        result = doctor_checks.check_agents(self._ctx_with("nope", ("claude", "codex")))
        assert result.status is Status.NG
        assert result.next_steps[0].startswith("kaji init --profile <")

    def test_explicit_agent_step_is_included(self) -> None:
        workflow = Workflow(
            name="w",
            description="",
            execution_policy="auto",
            steps=[Step(id="x", skill="s", agent="codex", model="m")],
        )
        agents = doctor_checks.selected_agents(
            [workflow], ProfileSelection(name=None, source="none"), _config(), Path("/repo")
        )
        assert agents == {"codex"}


# ---- manifest / overlay classification of values that need no files ------------------------


class TestRedact:
    def test_config_load_error_shows_class_and_position_only(self) -> None:
        try:
            tomllib.loads(f"a = = {SECRET}")
        except tomllib.TOMLDecodeError as cause:
            exc = ConfigLoadError(Path("/repo/.kaji/config.local.toml"), f"invalid TOML: {cause}")
            exc.__cause__ = cause
        text = summarize(exc, path=exc.path, root=Path("/repo"))
        assert text.startswith(".kaji/config.local.toml: ConfigLoadError")
        assert "line 1" in text
        assert SECRET not in text

    def test_validation_error_shows_loc_only(self) -> None:
        class Model(BaseModel):
            value: int

        try:
            Model.model_validate({"value": SECRET})
        except ValidationError as cause:
            exc = ConfigLoadError(Path("/repo/.kaji/config.toml"), str(cause))
            exc.__cause__ = cause
        text = summarize(exc, path=exc.path, root=Path("/repo"))
        assert "value" in text
        assert SECRET not in text


# ---- proc -----------------------------------------------------------------------------------


class TestProc:
    def test_timeout_becomes_unknown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def raise_timeout(*_a: object, **_k: object) -> object:
            raise subprocess.TimeoutExpired(cmd="gh", timeout=1)

        monkeypatch.setattr(proc.subprocess, "run", raise_timeout)
        result = proc.run_gh(["--version"], cwd=Path("/"))
        assert result.returncode is None and result.timed_out and not result.ran

    def test_start_failure_becomes_unknown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def raise_oserror(*_a: object, **_k: object) -> object:
            raise FileNotFoundError("gh")

        monkeypatch.setattr(proc.subprocess, "run", raise_oserror)
        result = proc.run_git(["status"], cwd=Path("/"))
        assert result.returncode is None and not result.timed_out

    def test_token_goes_only_to_the_child_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, object] = {}

        def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            seen.update(kwargs)
            seen["argv"] = argv
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr=SECRET)

        monkeypatch.setattr(proc.subprocess, "run", fake_run)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        result = proc.run_gh(["api", "--method", "GET", "repos/a/b"], cwd=Path("/"), token="tok")
        env = seen["env"]
        assert isinstance(env, dict)
        assert env["GH_TOKEN"] == "tok"
        assert env["GH_NO_UPDATE_NOTIFIER"] == "1"
        assert env["GH_PROMPT_DISABLED"] == "1"
        assert "GH_TOKEN" not in os.environ
        assert seen["timeout"] == proc.GH_TIMEOUT_SECONDS
        assert seen["check"] is False
        assert SECRET not in repr(result)


# ---- import boundary ------------------------------------------------------------------------


class TestImportBoundary:
    def test_doctor_does_not_use_untimed_callers(self) -> None:
        for path in _DOCTOR_DIR.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    names = {alias.name for alias in node.names}
                    assert module != "kaji_harness.repo_init.git", path
                    assert module != "kaji_harness.repo_init", path
                    assert "GitHubProvider" not in names, path
                    assert not module.startswith("kaji_harness.distribution"), path
                if isinstance(node, ast.Name):
                    assert node.id != "GitHubProvider", path

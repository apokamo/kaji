"""Small tests for the pure logic of ``kaji init`` (Issue #584)."""

from __future__ import annotations

import json
import tomllib

import pytest

from kaji_harness.profiles import Profile, parse_profiles
from kaji_harness.providers.models import Label
from kaji_harness.repo_init import (
    LabelSpec,
    LocalConfigError,
    ManifestError,
    RepoManifest,
    missing_labels,
    parse_github_remote_url,
    plan_labels,
    profile_candidates,
    render_config,
    render_manifest,
    required_labels,
    resolve_remote,
    set_profile_text,
)
from kaji_harness.repo_init.labels import TYPE_LABELS, create_missing
from kaji_harness.repo_init.local_profile import parse_local_config
from kaji_harness.repo_init.manifest import parse_manifest
from kaji_harness.repo_init.remotes import RemoteResolutionError
from kaji_harness.repo_init.shared import toml_string

pytestmark = pytest.mark.small

_TEMPLATE = """# Profiles: map tiers to agent / model / effort.

[profiles.default.tiers]
"fast" = { agent = "claude", model = "sonnet", effort = "high" }
"deep" = { agent = "codex", model = "gpt-5", effort = "high" }

[profiles.claude-only.tiers]
"fast" = { agent = "claude", model = "sonnet", effort = "high" }
"deep" = { agent = "claude", model = "opus", effort = "high" }

[profiles.codex-only.tiers]
"fast" = { agent = "codex", model = "gpt-5", effort = "high" }
"deep" = { agent = "codex", model = "gpt-5", effort = "high" }
"""


def _profiles() -> dict[str, Profile]:
    return parse_profiles(tomllib.loads(_TEMPLATE)["profiles"])


class TestParseGithubRemoteUrl:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("git@github.com:acme/widget.git", "acme/widget"),
            ("git@github.com:acme/widget", "acme/widget"),
            ("ssh://git@github.com/acme/widget.git", "acme/widget"),
            ("ssh://git@github.com:22/acme/widget", "acme/widget"),
            ("https://github.com/acme/widget.git", "acme/widget"),
            ("https://github.com/acme/widget", "acme/widget"),
            ("https://github.com/acme/widget/", "acme/widget"),
            ("https://token@github.com/acme/my.repo.git", "acme/my.repo"),
            ("HTTPS://GitHub.com/Acme/Widget", "Acme/Widget"),
        ],
    )
    def test_github_urls(self, url: str, expected: str) -> None:
        assert parse_github_remote_url(url) == expected

    @pytest.mark.parametrize(
        "url",
        [
            "git@gitlab.com:acme/widget.git",
            "https://github.example.com/acme/widget",
            "https://github.com/acme",
            "https://github.com/acme/widget/tree/main",
            "http://github.com/acme/widget",
            "/srv/git/widget.git",
            "",
            "github.com",
            "https://github.com/acme/..",
        ],
    )
    def test_non_github_or_broken_urls(self, url: str) -> None:
        assert parse_github_remote_url(url) is None


class TestResolveRemote:
    def test_single_github_remote(self) -> None:
        choice = resolve_remote([("upstream", "git@github.com:acme/widget.git")], None)
        assert choice.chosen is not None
        assert (choice.chosen.name, choice.chosen.repo) == ("upstream", "acme/widget")

    def test_same_repo_on_several_remotes_prefers_origin(self) -> None:
        remotes = [
            ("mirror", "https://github.com/acme/widget"),
            ("origin", "git@github.com:acme/widget.git"),
        ]
        choice = resolve_remote(remotes, None)
        assert choice.chosen is not None and choice.chosen.name == "origin"

    def test_different_repos_are_ambiguous(self) -> None:
        remotes = [
            ("origin", "git@github.com:me/widget.git"),
            ("upstream", "git@github.com:acme/widget.git"),
        ]
        choice = resolve_remote(remotes, None)
        assert choice.chosen is None
        assert [c.name for c in choice.candidates] == ["origin", "upstream"]

    def test_remote_option_resolves_ambiguity(self) -> None:
        remotes = [
            ("origin", "git@github.com:me/widget.git"),
            ("upstream", "git@github.com:acme/widget.git"),
        ]
        choice = resolve_remote(remotes, "upstream")
        assert choice.chosen is not None and choice.chosen.repo == "acme/widget"

    def test_unknown_remote_option(self) -> None:
        with pytest.raises(RemoteResolutionError, match="does not exist"):
            resolve_remote([("origin", "git@github.com:acme/widget.git")], "nope")

    def test_non_github_remote_option(self) -> None:
        remotes = [
            ("origin", "git@github.com:acme/widget.git"),
            ("lab", "git@gitlab.com:acme/widget.git"),
        ]
        with pytest.raises(RemoteResolutionError, match="does not point to a GitHub"):
            resolve_remote(remotes, "lab")

    def test_no_github_remote(self) -> None:
        with pytest.raises(RemoteResolutionError, match="no git remote"):
            resolve_remote([("lab", "git@gitlab.com:acme/widget.git")], None)


class TestProfileCandidates:
    @pytest.mark.parametrize(
        ("found", "candidates", "recommended"),
        [
            ({"claude", "codex"}, ("default", "claude-only", "codex-only"), "default"),
            ({"claude"}, ("claude-only",), "claude-only"),
            ({"codex"}, ("codex-only",), "codex-only"),
            (set(), (), None),
        ],
    )
    def test_candidates_follow_detected_clis(
        self, found: set[str], candidates: tuple[str, ...], recommended: str | None
    ) -> None:
        result = profile_candidates(_profiles(), lambda b: f"/bin/{b}" if b in found else None)
        assert result.candidates == candidates
        assert result.recommended == recommended
        assert set(result.detected) == found


class TestLocalConfigEdit:
    def test_no_file(self) -> None:
        assert set_profile_text(None, "default") == '[execution]\nprofile = "default"\n'

    def test_no_execution_table_keeps_other_content(self) -> None:
        text = '# mine\n[provider.github]\nrepo = "me/fork"\n'
        new = set_profile_text(text, "claude-only")
        assert new.startswith(text)
        data = tomllib.loads(new)
        assert data["execution"] == {"profile": "claude-only"}
        assert data["provider"] == {"github": {"repo": "me/fork"}}

    def test_execution_without_profile(self) -> None:
        text = "[execution]\nagent_runner = \"headless\"  # keep\n\n[provider]\ntype = 'github'\n"
        new = set_profile_text(text, "default")
        assert '[execution]\nprofile = "default"\nagent_runner = "headless"  # keep\n' in new
        assert tomllib.loads(new)["provider"] == {"type": "github"}

    @pytest.mark.parametrize(
        ("old", "expected"),
        [
            ('profile = "default"', 'profile = "codex-only"'),
            ("profile='claude-only'", 'profile="codex-only"'),
            ('  "profile" = "a\\"b"', '  "profile" = "codex-only"'),
        ],
    )
    def test_replaces_only_the_value(self, old: str, expected: str) -> None:
        text = f"# top comment\n[execution]   \n{old}\ndefault_timeout = 60\n"
        new = set_profile_text(text, "codex-only")
        assert new == f"# top comment\n[execution]   \n{expected}\ndefault_timeout = 60\n"

    def test_keeps_inline_comment_and_crlf(self) -> None:
        text = (
            "# mine\r\n[execution]\r\n"
            'profile = "default" # preserve me\r\n'
            'agent_runner = "headless"\r\n'
        )
        new = set_profile_text(text, "codex-only")
        assert new == text.replace('"default"', '"codex-only"')

    def test_comment_without_trailing_newline_is_kept(self) -> None:
        text = "[execution]\nprofile = 'default'\t# keep"
        assert (
            set_profile_text(text, "claude-only") == '[execution]\nprofile = "claude-only"\t# keep'
        )

    def test_added_lines_follow_crlf(self) -> None:
        text = '# mine\r\n[provider]\r\ntype = "github"\r\n'
        new = set_profile_text(text, "default")
        assert new == text + '\r\n[execution]\r\nprofile = "default"\r\n'
        header_only = '[execution] # mine\r\nagent_runner = "headless"\r\n'
        assert set_profile_text(header_only, "default") == (
            '[execution] # mine\r\nprofile = "default"\r\nagent_runner = "headless"\r\n'
        )

    def test_multiline_string_is_rejected(self) -> None:
        with pytest.raises(LocalConfigError, match="by hand"):
            set_profile_text('[execution]\nprofile = """default"""\n', "claude-only")

    def test_same_value_is_stable(self) -> None:
        text = '[execution]\nprofile = "default"\n'
        assert set_profile_text(text, "default") == text

    def test_unsupported_form_is_rejected(self) -> None:
        with pytest.raises(LocalConfigError, match="by hand"):
            set_profile_text('execution = { profile = "default" }\n', "claude-only")

    def test_parse_rejects_profiles_and_broken_toml(self) -> None:
        with pytest.raises(LocalConfigError, match=r"\[profiles\]"):
            parse_local_config('[profiles.x.tiers]\n"a" = { agent = "claude", model = "m" }\n')
        with pytest.raises(LocalConfigError, match="invalid TOML"):
            parse_local_config("[execution\n")

    def test_parse_reads_profile(self) -> None:
        assert parse_local_config('[execution]\nprofile = "default"\n').profile == "default"
        assert parse_local_config(None).profile is None


class TestLabels:
    def test_required_labels_follow_incident_config(self) -> None:
        names = [
            s.name
            for s in required_labels(
                kind_label="inc", initial_status_label="inc:new", transient_label="inc:flaky"
            )
        ]
        assert names == [s.name for s in TYPE_LABELS] + ["inc", "inc:new", "inc:flaky"]
        assert len(TYPE_LABELS) == 8

    def test_missing_is_case_insensitive(self) -> None:
        required = [LabelSpec("type:bug", "f38ba8", ""), LabelSpec("type:docs", "b4befe", "")]
        assert [s.name for s in missing_labels(required, ["TYPE:BUG"])] == ["type:docs"]

    def test_listing_failure_does_not_claim_missing(self) -> None:
        class Broken:
            def list_labels_all(self) -> list[Label]:
                raise RuntimeError("HTTP 403")

            def create_label(self, name: str, color: str, description: str) -> bool:
                raise AssertionError("must not create")

        plan = plan_labels(Broken(), [LabelSpec("type:bug", "f38ba8", "")])
        assert plan.missing is None
        assert "403" in plan.error

    def test_create_missing_reports_each_outcome(self) -> None:
        class Client:
            def list_labels_all(self) -> list[Label]:
                return []

            def create_label(self, name: str, color: str, description: str) -> bool:
                if name == "b":
                    return False
                if name == "c":
                    raise RuntimeError("denied")
                return True

        result = create_missing(Client(), [LabelSpec(n, "000000", "") for n in "abc"])
        assert result.created == ("a",)
        assert result.already_present == ("b",)
        assert result.failed == (("c", "denied"),)


class TestManifest:
    def _manifest(self) -> RepoManifest:
        return RepoManifest.model_validate(
            {
                "schema": 1,
                "kaji_version": "1.2.3",
                "files": [{"path": ".kaji/wf/official/dev.yaml", "sha256": "a" * 64}],
                "links": [
                    {
                        "path": ".agents/skills/kaji-issue-design",
                        "target": "../../.claude/skills/kaji-issue-design",
                    }
                ],
            }
        )

    def test_round_trip(self) -> None:
        manifest = self._manifest()
        text = render_manifest(manifest)
        assert parse_manifest(text) == manifest
        assert json.loads(text)["schema"] == 1

    @pytest.mark.parametrize(
        "change",
        [
            {"extra": 1},
            {"schema": 2},
            {"files": [{"path": "../evil", "sha256": "a" * 64}]},
            {"files": [{"path": "/etc/passwd", "sha256": "a" * 64}]},
            {"files": [{"path": ".kaji/./x", "sha256": "a" * 64}]},
            {"files": [{"path": ".kaji/x", "sha256": "A" * 64}]},
            {"links": [{"path": ".agents/skills/x", "target": "/abs"}]},
            {"files": []},
            {"links": []},
            {"files": [{"path": ".claude/skills/x/SKILL.md", "sha256": "a" * 64}]},
            {"files": [{"path": ".kaji/wf/official/sub/dev.yaml", "sha256": "a" * 64}]},
        ],
    )
    def test_invalid_documents_are_rejected(self, change: dict[str, object]) -> None:
        document = json.loads(render_manifest(self._manifest()))
        document.update(change)
        with pytest.raises(ManifestError):
            parse_manifest(json.dumps(document))


class TestRenderConfig:
    def test_config_holds_paths_provider_and_every_profile(self) -> None:
        text = render_config(
            profiles_template=_TEMPLATE,
            repo="acme/widget",
            default_branch="trunk",
            git_remote="upstream",
        )
        data = tomllib.loads(text)
        assert data["paths"] == {"artifacts_dir": ".kaji-artifacts", "skill_dir": ".claude/skills"}
        assert data["provider"] == {
            "type": "github",
            "github": {"repo": "acme/widget", "default_branch": "trunk", "git_remote": "upstream"},
        }
        assert set(parse_profiles(data["profiles"])) == {"default", "claude-only", "codex-only"}

    def test_non_bmp_git_names_stay_readable_toml(self) -> None:
        # json.dumps would write "main\ud83d\ude80" (UTF-16 surrogates), which TOML rejects.
        text = render_config(
            profiles_template=_TEMPLATE,
            repo="acme/widget",
            default_branch="main🚀",
            git_remote="上流🚀",
        )
        assert "\\ud83d" not in text
        assert tomllib.loads(text)["provider"]["github"] == {
            "repo": "acme/widget",
            "default_branch": "main🚀",
            "git_remote": "上流🚀",
        }

    @pytest.mark.parametrize(
        "value",
        [
            "main🚀",
            "\U0010ffff",
            "機能/日本語",
            'a"b\\c',
            "tab\there",
            "nl\nx",
            "nul\x00",
            "del\x7f",
        ],
    )
    def test_toml_string_round_trips(self, value: str) -> None:
        assert tomllib.loads(f"v = {toml_string(value)}\n") == {"v": value}

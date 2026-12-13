"""Small tests for the distribution allowlist, transforms, and bundle index (Issue #670)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from kaji_harness.distribution import BundleIndex, load_bundle_from, storage_path_for
from kaji_harness.distribution._builder import (
    DocsClassification,
    _classify_names,
    build_profiles_template,
    check_profiles_template,
    extract_workflow_skills,
    install_path_for,
    install_path_from_storage,
    is_relative_link,
    parse_allowlist,
    reference_url,
    resolve_link,
    split_anchor,
    transform_markdown,
)
from kaji_harness.errors import (
    AllowlistError,
    BundleIntegrityError,
    BundleUnavailableError,
    DistributionError,
    HarnessError,
)

_ALLOWLIST = """\
schema = 1
[workflows]
include = [".kaji/wf/official/dev.yaml"]
[skills]
include = ["_shared", "a-skill"]
[skills.exclude]
release = ["kaji-release"]
[agents]
include = [".claude/agents/reviewer.md"]
[docs]
bundle = ["docs/dev/rules.md"]
reference = ["docs/ARCHITECTURE.md"]
destination = ["docs/README.md"]
placeholder = ["docs/xxx/yyy.md"]
[profiles]
source = ".kaji/config.toml"
include = ["default"]
[forbidden]
skills = ["kaji-release"]
paths = [".kaji/series/"]
"""

_DOCS = DocsClassification(
    bundle=frozenset({"docs/dev/rules.md", "docs/dev/shared_skill_rules.md"}),
    reference=frozenset({"docs/ARCHITECTURE.md"}),
    destination=frozenset({"docs/README.md"}),
    placeholder=frozenset({"docs/xxx/yyy.md"}),
)
_SOURCES = [
    ".claude/skills/a-skill/SKILL.md",
    ".claude/skills/_shared/rebuttal.md",
    "docs/dev/rules.md",
    "docs/dev/shared_skill_rules.md",
]
_INSTALL_MAP = {src: install_path_for(src) for src in _SOURCES}
_DIRS = frozenset({".claude", ".claude/skills", ".claude/skills/a-skill", ".claude/skills/_shared"})


def _transform(source: str, text: str) -> tuple[str, list[str]]:
    out, problems = transform_markdown(
        source,
        text,
        install_map=_INSTALL_MAP,
        directories=_DIRS,
        docs=_DOCS,
        kaji_version="1.2.3",
    )
    return out, [p.kind for p in problems]


@pytest.mark.small
class TestAllowlistValidation:
    def test_valid_allowlist_parses(self) -> None:
        allow = parse_allowlist(_ALLOWLIST, Path("allowlist.toml"))
        assert allow.skills.include == ("_shared", "a-skill")
        assert allow.skills.exclude == {"release": ("kaji-release",)}

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("schema = 1", "schema = 2"),
            ("[forbidden]", "unknown = 1\n[forbidden]"),
            ('"a-skill"]', '"A Skill"]'),
            ('include = [".kaji/wf/official/dev.yaml"]', 'include = ["../dev.yaml"]'),
            ('include = [".kaji/wf/official/dev.yaml"]', 'include = ["/abs/dev.yaml"]'),
        ],
    )
    def test_invalid_allowlist_raises(self, old: str, new: str) -> None:
        with pytest.raises(AllowlistError) as info:
            parse_allowlist(_ALLOWLIST.replace(old, new), Path("allowlist.toml"))
        assert isinstance(info.value, DistributionError)
        assert isinstance(info.value, HarnessError)
        assert isinstance(info.value.cause, ValidationError)

    def test_broken_toml_raises(self) -> None:
        with pytest.raises(AllowlistError):
            parse_allowlist("schema = [", Path("allowlist.toml"))

    def test_include_and_exclude_overlap_is_ambiguous(self) -> None:
        problems = _classify_names(["a", "b"], ["a", "b"], ["b"], "skill")
        assert [(p.kind, p.subject) for p in problems] == [("ambiguous", "b")]

    def test_unclassified_and_missing(self) -> None:
        problems = _classify_names(["a", "new"], ["a", "gone"], [], "skill")
        assert {(p.kind, p.subject) for p in problems} == {
            ("unclassified", "new"),
            ("missing_source", "gone"),
        }


@pytest.mark.small
class TestPathMapping:
    def test_docs_move_under_kaji_docs(self) -> None:
        assert install_path_for("docs/dev/x.md") == ".kaji/docs/dev/x.md"
        assert install_path_for(".claude/skills/a/SKILL.md") == ".claude/skills/a/SKILL.md"

    @pytest.mark.parametrize(
        "path",
        [".kaji/wf/official/dev.yaml", ".claude/skills/a/SKILL.md", ".kaji/docs/dev/x.md"],
    )
    def test_storage_alias_round_trip(self, path: str) -> None:
        storage = storage_path_for(path)
        assert not any(part.startswith(".") for part in storage.split("/"))
        assert install_path_from_storage(storage) == path

    def test_reference_url_is_version_pinned(self) -> None:
        assert (
            reference_url("docs/ARCHITECTURE.md", "1.2.3")
            == "https://github.com/apokamo/kaji/blob/v1.2.3/docs/ARCHITECTURE.md"
        )


@pytest.mark.small
class TestLinkResolution:
    def test_split_anchor(self) -> None:
        assert split_anchor("a.md#sec") == ("a.md", "#sec")
        assert split_anchor("a.md") == ("a.md", "")

    def test_resolve_normalizes_dotdot(self) -> None:
        assert resolve_link("docs/dev/a.md", "../../.claude/x.md") == ".claude/x.md"
        assert resolve_link("docs/a.md", "../../outside.md") is None

    @pytest.mark.parametrize("target", ["https://x/y.md", "#anchor", "/abs.md", "mailto:a@b"])
    def test_absolute_targets_are_not_relative(self, target: str) -> None:
        assert not is_relative_link(target)


@pytest.mark.small
class TestMarkdownTransform:
    def test_link_from_moved_doc_to_shared_skill_is_recomputed(self) -> None:
        text = "[r](../../.claude/skills/_shared/rebuttal.md#x)"
        out, kinds = _transform("docs/dev/shared_skill_rules.md", text)
        assert out == "[r](../../../.claude/skills/_shared/rebuttal.md#x)"
        assert kinds == []

    def test_link_from_skill_to_bundle_doc_points_to_kaji_docs(self) -> None:
        out, kinds = _transform(
            ".claude/skills/a-skill/SKILL.md", "[q](../../../docs/dev/rules.md)"
        )
        assert out == "[q](../../../.kaji/docs/dev/rules.md)"
        assert kinds == []

    def test_link_with_unchanged_relation_is_byte_identical(self) -> None:
        text = "[s](../_shared/rebuttal.md#a) and [d](./rules.md)"
        out, _ = _transform(".claude/skills/a-skill/SKILL.md", text.split(" and ")[0])
        assert out == text.split(" and ")[0]
        out, _ = _transform("docs/dev/shared_skill_rules.md", "[d](./rules.md)")
        assert out == "[d](./rules.md)"

    def test_reference_link_becomes_pinned_url(self) -> None:
        out, _ = _transform("docs/dev/rules.md", "[a](../ARCHITECTURE.md#top)")
        assert out == "[a](https://github.com/apokamo/kaji/blob/v1.2.3/docs/ARCHITECTURE.md#top)"

    def test_unbundled_non_reference_link_is_broken(self) -> None:
        out, kinds = _transform(".claude/skills/a-skill/SKILL.md", "[x](../excluded/SKILL.md)")
        assert out == "[x](../excluded/SKILL.md)"
        assert kinds == ["broken_reference"]

    def test_unclassified_doc_link(self) -> None:
        _, kinds = _transform(".claude/skills/a-skill/SKILL.md", "[x](../../../docs/new.md)")
        assert kinds == ["unclassified_doc"]

    def test_body_paths(self) -> None:
        text = (
            "Read `docs/dev/rules.md`, see docs/ARCHITECTURE.md, update `docs/README.md`, "
            "write `docs/xxx/yyy.md`."
        )
        out, kinds = _transform(".claude/skills/a-skill/SKILL.md", text)
        assert out == (
            "Read `.kaji/docs/dev/rules.md`, see "
            "https://github.com/apokamo/kaji/blob/v1.2.3/docs/ARCHITECTURE.md, update "
            "`docs/README.md`, write `docs/xxx/yyy.md`."
        )
        assert kinds == []

    def test_unclassified_body_path(self) -> None:
        _, kinds = _transform(".claude/skills/a-skill/SKILL.md", "see `docs/other.md`")
        assert kinds == ["unclassified_doc"]

    def test_transform_is_deterministic_and_leaves_other_text(self) -> None:
        text = "plain text, a URL https://example.com/docs/a.md, and `](...)` in code.\n"
        first, kinds = _transform(".claude/skills/a-skill/SKILL.md", text)
        assert first == text
        assert kinds == []
        assert _transform(".claude/skills/a-skill/SKILL.md", text)[0] == first

    def test_asset_path_to_unbundled_skill_is_broken(self) -> None:
        _, kinds = _transform(
            ".claude/skills/a-skill/SKILL.md", "run `.claude/skills/excluded/SKILL.md`"
        )
        assert kinds == ["broken_reference"]

    def test_bare_skill_name_mention_is_not_broken(self) -> None:
        _, kinds = _transform(".claude/skills/a-skill/SKILL.md", "see kaji-maintainer-sweep")
        assert kinds == []


@pytest.mark.small
class TestProfilesTemplate:
    _SOURCE = """\
[provider]
type = "github"
[provider.github]
repo = "owner/repo"
[watch]
[profiles.default.tiers]
create-strong = { agent = "claude", model = "opus", effort = "high" }
[profiles.thorough.tiers]
create-strong = { agent = "claude", model = "opus", effort = "xhigh" }
"""

    def test_only_selected_profile_tables(self) -> None:
        template, problems = build_profiles_template(self._SOURCE, ["default"])
        assert problems == []
        assert "provider" not in template
        assert "owner/repo" not in template
        assert "thorough" not in template
        assert "[profiles.default.tiers]" in template
        assert template.startswith("# kaji profile template (initialization only).")

    def test_missing_profile_is_a_problem(self) -> None:
        _, problems = build_profiles_template(self._SOURCE, ["default", "codex-only"])
        assert [(p.kind, p.subject) for p in problems] == [("template_contamination", "codex-only")]

    def test_contaminated_template_is_detected(self) -> None:
        template = '[provider]\ntype = "github"\n[profiles.extra.tiers]\nx = {agent = "c"}\n'
        kinds = {(p.kind, p.subject) for p in check_profiles_template(template, ["default"])}
        assert kinds == {
            ("template_contamination", "provider"),
            ("template_contamination", "extra"),
        }


@pytest.mark.small
class TestWorkflowSkillExtraction:
    def test_extracts_skill_lines(self) -> None:
        text = (
            "steps:\n  - id: a\n    skill: one\n  - id: b\n    exec: [kaji, x]\n    skill: 'two'\n"
        )
        assert extract_workflow_skills(text) == ["one", "two"]


@pytest.mark.small
class TestBundleIndex:
    def _data(self, tmp_path: Path, content: bytes = b"body\n") -> Path:
        data = tmp_path / "data"
        target = data / storage_path_for(".claude/skills/a/SKILL.md")
        target.parent.mkdir(parents=True)
        target.write_bytes(b"body\n")
        (data / "profiles.toml").write_text("# t\n", encoding="utf-8")
        index = {
            "schema": 1,
            "kaji_version": "1.2.3",
            "skills": ["a"],
            "files": [
                {
                    "path": ".claude/skills/a/SKILL.md",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
        }
        (data / "index.json").write_text(json.dumps(index), encoding="utf-8")
        return data

    def test_valid_index_loads(self, tmp_path: Path) -> None:
        bundle = load_bundle_from(self._data(tmp_path))
        assert bundle.kaji_version == "1.2.3"
        assert [f.read_bytes() for f in bundle.files()] == [b"body\n"]

    def test_sha_mismatch_raises(self, tmp_path: Path) -> None:
        with pytest.raises(BundleIntegrityError):
            load_bundle_from(self._data(tmp_path, content=b"other\n"))

    @pytest.mark.parametrize(("key", "value"), [("schema", 2), ("extra", 1)])
    def test_unknown_schema_or_key_raises(self, tmp_path: Path, key: str, value: int) -> None:
        data = self._data(tmp_path)
        index = json.loads((data / "index.json").read_text(encoding="utf-8"))
        index[key] = value
        (data / "index.json").write_text(json.dumps(index), encoding="utf-8")
        with pytest.raises(BundleIntegrityError):
            load_bundle_from(data)

    def test_unlisted_file_raises(self, tmp_path: Path) -> None:
        data = self._data(tmp_path)
        (data / "files" / "claude" / "stray.md").write_text("x", encoding="utf-8")
        with pytest.raises(BundleIntegrityError):
            load_bundle_from(data)

    def test_pycache_from_byte_compile_is_ignored(self, tmp_path: Path) -> None:
        data = self._data(tmp_path)
        cache = data / "files" / "claude" / "__pycache__"
        cache.mkdir()
        (cache / "x.cpython-312.pyc").write_bytes(b"\0")
        assert load_bundle_from(data).skills == ("a",)

    def test_missing_data_is_unavailable(self, tmp_path: Path) -> None:
        with pytest.raises(BundleUnavailableError):
            load_bundle_from(tmp_path / "nope")

    def test_index_model_forbids_extra(self) -> None:
        with pytest.raises(ValidationError):
            BundleIndex.model_validate(
                {"schema": 1, "kaji_version": "1", "skills": [], "files": [], "x": 1}
            )

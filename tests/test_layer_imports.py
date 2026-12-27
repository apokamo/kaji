"""Fitness tests for runtime import direction between architectural layers."""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

LAYER_RANK = {
    "foundation": 0,
    "provider": 1,
    "application": 2,
    "command": 3,
    "shim": 4,
}

MODULE_LAYERS: dict[str, str] = {
    "kaji_harness.__init__": "foundation",
    "kaji_harness.agents": "foundation",
    "kaji_harness.continue_ledger": "foundation",
    "kaji_harness.deadline": "foundation",
    "kaji_harness.design_dir": "foundation",
    "kaji_harness.errors": "foundation",
    "kaji_harness.fsio": "foundation",
    "kaji_harness.gh": "provider",
    "kaji_harness.providers": "provider",
    "kaji_harness.adapters": "application",
    "kaji_harness.artifact_verdict": "application",
    "kaji_harness.artifacts": "application",
    "kaji_harness.baseline": "application",
    "kaji_harness.cli": "application",
    "kaji_harness.close_follow_up": "application",
    "kaji_harness.close_launcher": "application",
    "kaji_harness.completion_criteria": "application",
    "kaji_harness.config": "application",
    "kaji_harness.distribution": "application",
    "kaji_harness.doctor": "application",
    "kaji_harness.console_log": "application",
    "kaji_harness.interactive_terminal": "application",
    "kaji_harness.interactive_terminal_common": "application",
    "kaji_harness.interactive_terminal_herdr": "application",
    "kaji_harness.interactive_terminal_recorder": "foundation",
    "kaji_harness.issue_close": "application",
    "kaji_harness.issue_markdown": "foundation",
    "kaji_harness.issue_start": "application",
    "kaji_harness.issue_tmp": "application",
    "kaji_harness.logger": "application",
    "kaji_harness.models": "application",
    "kaji_harness.preflight": "application",
    "kaji_harness.profiles": "application",
    "kaji_harness.prompt": "application",
    "kaji_harness.pull_request_target": "application",
    "kaji_harness.pytest_baseline_plugin": "application",
    "kaji_harness.recovery": "application",
    "kaji_harness.repo_init": "application",
    "kaji_harness.result": "application",
    "kaji_harness.review_poll_evidence": "application",
    "kaji_harness.runner": "application",
    "kaji_harness.runstate": "application",
    "kaji_harness.script_exec": "application",
    "kaji_harness.self_command": "application",
    "kaji_harness.series": "application",
    "kaji_harness.scripts": "application",
    "kaji_harness.skill": "application",
    "kaji_harness.state": "application",
    "kaji_harness.starter_release": "application",
    "kaji_harness.starter_tracking": "application",
    "kaji_harness.verdict": "application",
    "kaji_harness.verdict_history": "application",
    "kaji_harness.verdict_publish": "application",
    "kaji_harness.watch": "application",
    "kaji_harness.workflow": "application",
    "kaji_harness.worktree_discovery": "application",
    "kaji_harness.commands": "command",
    "kaji_harness.cli_main": "shim",
}


@dataclass(frozen=True)
class ImportEdge:
    """One import dependency discovered in a module's AST."""

    source: str
    target: str
    runtime: bool
    lineno: int


@dataclass(frozen=True)
class LayerViolation:
    """A runtime import from a lower layer to a higher layer."""

    source: str
    target: str
    source_layer: str
    target_layer: str
    lineno: int


def layer_of(module: str) -> str:
    """Return the architectural layer for ``module`` using longest-prefix matching."""
    matches = [
        (prefix, layer)
        for prefix, layer in MODULE_LAYERS.items()
        if module == prefix or module.startswith(f"{prefix}.")
    ]
    if not matches:
        raise ValueError(f"unclassified module: {module}")
    return max(matches, key=lambda item: len(item[0]))[1]


def module_name_for_path(path: Path, package_root: Path) -> str:
    """Convert a Python file below ``package_root`` to its dotted module name."""
    relative = path.relative_to(package_root).with_suffix("")
    return ".".join((package_root.name, *relative.parts))


def discover_modules(package_root: Path) -> frozenset[str]:
    """Return every Python module below ``package_root``, including initializers."""
    return frozenset(
        module_name_for_path(path, package_root) for path in package_root.rglob("*.py")
    )


def _is_type_checking_guard(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "TYPE_CHECKING"
    return isinstance(node, ast.Attribute) and node.attr == "TYPE_CHECKING"


def _resolve_import_from(node: ast.ImportFrom, module_name: str) -> str:
    if node.level == 0:
        return node.module or ""
    parts = module_name.split(".")
    if node.level >= len(parts):
        raise ValueError(f"relative import escapes package in {module_name}:{node.lineno}")
    base_parts = parts[: -node.level]
    if node.module:
        base_parts.extend(node.module.split("."))
    return ".".join(base_parts)


def iter_runtime_imports(
    source_text: str,
    module_name: str,
    modules: frozenset[str],
) -> list[ImportEdge]:
    """Collect imports and distinguish ``TYPE_CHECKING``-only edges from runtime edges."""
    edges: list[ImportEdge] = []

    def walk(node: ast.AST, *, runtime: bool) -> None:
        if isinstance(node, ast.Import):
            edges.extend(
                ImportEdge(module_name, alias.name, runtime, node.lineno) for alias in node.names
            )
            return
        if isinstance(node, ast.ImportFrom):
            base = _resolve_import_from(node, module_name)
            for alias in node.names:
                child = f"{base}.{alias.name}" if base else alias.name
                target = child if child in modules else base
                edges.append(ImportEdge(module_name, target, runtime, node.lineno))
            return
        if isinstance(node, ast.If) and _is_type_checking_guard(node.test):
            for child in node.body:
                walk(child, runtime=False)
            for child in node.orelse:
                walk(child, runtime=runtime)
            return
        for child in ast.iter_child_nodes(node):
            walk(child, runtime=runtime)

    walk(ast.parse(source_text), runtime=True)
    return edges


def classify_layer_source(
    source_text: str,
    module_name: str,
    modules: frozenset[str],
) -> list[LayerViolation]:
    """Return prohibited runtime import edges from ``source_text``."""
    source_layer = layer_of(module_name)
    violations: list[LayerViolation] = []
    for edge in iter_runtime_imports(source_text, module_name, modules):
        if not edge.runtime or not (
            edge.target == "kaji_harness" or edge.target.startswith("kaji_harness.")
        ):
            continue
        target_layer = layer_of(edge.target)
        violates_foundation = source_layer == "foundation"
        violates_rank = LAYER_RANK[source_layer] < LAYER_RANK[target_layer]
        if violates_foundation or violates_rank:
            violations.append(
                LayerViolation(
                    source=edge.source,
                    target=edge.target,
                    source_layer=source_layer,
                    target_layer=target_layer,
                    lineno=edge.lineno,
                )
            )
    return violations


PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "kaji_harness"

SYNTHETIC_MODULES = frozenset(
    {
        "kaji_harness.__init__",
        "kaji_harness.commands.issue",
        "kaji_harness.errors",
        "kaji_harness.fsio",
        "kaji_harness.models",
        "kaji_harness.providers.github",
        "kaji_harness.runner",
    }
)


@pytest.mark.small
class TestLayerClassification:
    def test_longest_prefix_classifies_provider_module(self) -> None:
        assert layer_of("kaji_harness.providers.github") == "provider"

    def test_unclassified_module_fails_loud(self) -> None:
        with pytest.raises(ValueError, match="unclassified module"):
            layer_of("kaji_harness.unknown")


@pytest.mark.small
class TestRuntimeImportClassification:
    def test_provider_to_application_symbol_import_is_violation(self) -> None:
        violations = classify_layer_source(
            "from ..runner import WorkflowRunner\n",
            "kaji_harness.providers.github",
            SYNTHETIC_MODULES,
        )
        assert [violation.target for violation in violations] == ["kaji_harness.runner"]

    @pytest.mark.parametrize(
        "guard",
        ["TYPE_CHECKING", "typing.TYPE_CHECKING"],
    )
    def test_type_checking_import_is_not_runtime_violation(self, guard: str) -> None:
        source = f"if {guard}:\n    from ..runner import WorkflowRunner\n"
        assert (
            classify_layer_source(source, "kaji_harness.providers.github", SYNTHETIC_MODULES) == []
        )
        edges = iter_runtime_imports(
            source,
            "kaji_harness.providers.github",
            SYNTHETIC_MODULES,
        )
        assert len(edges) == 1
        assert edges[0].runtime is False

    @pytest.mark.parametrize(
        ("source", "module_name"),
        [
            ("from .providers import IssueProvider\n", "kaji_harness.runner"),
            ("from ..runner import WorkflowRunner\n", "kaji_harness.commands.issue"),
            ("from .commands import issue\n", "kaji_harness.cli_main"),
        ],
    )
    def test_downward_imports_are_allowed(self, source: str, module_name: str) -> None:
        assert classify_layer_source(source, module_name, SYNTHETIC_MODULES) == []

    def test_child_module_import_is_resolved_before_layer_check(self) -> None:
        violations = classify_layer_source(
            "from .. import runner\n",
            "kaji_harness.providers.github",
            SYNTHETIC_MODULES,
        )
        assert [violation.target for violation in violations] == ["kaji_harness.runner"]

    def test_foundation_child_module_import_is_allowed_from_provider(self) -> None:
        assert (
            classify_layer_source(
                "from .. import errors\n",
                "kaji_harness.providers.github",
                SYNTHETIC_MODULES,
            )
            == []
        )

    def test_foundation_symbol_import_is_allowed_from_provider(self) -> None:
        assert (
            classify_layer_source(
                "from ..errors import ConfigLoadError\n",
                "kaji_harness.providers.github",
                SYNTHETIC_MODULES,
            )
            == []
        )

    @pytest.mark.parametrize("module_name", ["kaji_harness.fsio", "kaji_harness.__init__"])
    def test_foundation_cannot_import_internal_module(self, module_name: str) -> None:
        violations = classify_layer_source(
            "from .models import Step\n",
            module_name,
            SYNTHETIC_MODULES,
        )
        assert [violation.target for violation in violations] == ["kaji_harness.models"]

    def test_plain_import_reverse_dependency_is_detected(self) -> None:
        violations = classify_layer_source(
            "import kaji_harness.runner\n",
            "kaji_harness.providers.github",
            SYNTHETIC_MODULES,
        )
        assert [violation.target for violation in violations] == ["kaji_harness.runner"]

    def test_function_local_import_remains_runtime_dependency(self) -> None:
        source = "def load():\n    from ..runner import WorkflowRunner\n"
        violations = classify_layer_source(
            source,
            "kaji_harness.providers.github",
            SYNTHETIC_MODULES,
        )
        assert [violation.target for violation in violations] == ["kaji_harness.runner"]


@pytest.mark.medium
class TestRealTreeLayerDirection:
    def test_all_modules_are_classified(self) -> None:
        modules = discover_modules(PACKAGE_ROOT)
        assert modules
        assert {module for module in modules if layer_of(module) is None} == set()

    def test_mapping_entries_are_not_stale(self) -> None:
        modules = discover_modules(PACKAGE_ROOT)
        stale = {
            prefix
            for prefix in MODULE_LAYERS
            if not any(module == prefix or module.startswith(f"{prefix}.") for module in modules)
        }
        assert stale == set()

    def test_runtime_imports_follow_layer_direction(self) -> None:
        modules = discover_modules(PACKAGE_ROOT)
        violations = []
        for path in sorted(PACKAGE_ROOT.rglob("*.py")):
            module_name = module_name_for_path(path, PACKAGE_ROOT)
            violations.extend(classify_layer_source(path.read_text(), module_name, modules))
        assert violations == []


def _all_edges() -> list[ImportEdge]:
    modules = discover_modules(PACKAGE_ROOT)
    edges: list[ImportEdge] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        module_name = module_name_for_path(path, PACKAGE_ROOT)
        edges.extend(iter_runtime_imports(path.read_text(), module_name, modules))
    return edges


def _top_level(target: str) -> str:
    return target.split(".", 1)[0]


_DISTRIBUTION = "kaji_harness.distribution"
_DISTRIBUTION_THIRD_PARTY = {"pydantic"}


_REPO_INIT = "kaji_harness.repo_init"
_INIT_COMMAND = "kaji_harness.commands.init"
_UPDATE_COMMAND = "kaji_harness.commands.update"
_DOCTOR = "kaji_harness.doctor"
_REPO_INIT_SHARED = "kaji_harness.repo_init.shared"


def _within(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


@pytest.mark.small
class TestDistributionIsALeaf:
    """Issue #670 / #584 / ADR 014: the bundled template is for initialization only.

    Only ``kaji_harness.repo_init`` (the logic of ``kaji init`` and ``kaji update``) imports
    ``kaji_harness.distribution``, and only ``kaji_harness.commands.init``,
    ``kaji_harness.commands.update`` (Issue #673), and ``kaji_harness.doctor`` (Issue #671, the
    pure parts: labels, manifest, remotes) import ``kaji_harness.repo_init``. ``kaji_harness.doctor`` never imports the distribution package or
    ``kaji_harness.repo_init.shared`` directly. Configuration, profiles, workflow, preflight, run, and recovery
    therefore cannot read the bundled profile template. The distribution package itself depends
    only on ``kaji_harness.errors``, pydantic, and the standard library (the build hook imports it
    in the isolated build env).
    """

    def test_only_repo_init_imports_distribution(self) -> None:
        importers = {
            edge.source
            for edge in _all_edges()
            if _within(edge.target, _DISTRIBUTION) and not _within(edge.source, _DISTRIBUTION)
        }
        assert importers
        assert {source for source in importers if not _within(source, _REPO_INIT)} == set()

    def test_only_init_and_update_commands_and_doctor_import_repo_init(self) -> None:
        importers = {
            edge.source
            for edge in _all_edges()
            if _within(edge.target, _REPO_INIT) and not _within(edge.source, _REPO_INIT)
        }
        assert {_INIT_COMMAND, _UPDATE_COMMAND} <= importers
        assert {source for source in importers if not _within(source, _DOCTOR)} == {
            _INIT_COMMAND,
            _UPDATE_COMMAND,
        }

    def test_doctor_does_not_import_distribution_or_repo_init_shared(self) -> None:
        bad = {
            edge.target
            for edge in _all_edges()
            if _within(edge.source, _DOCTOR)
            if _within(edge.target, _DISTRIBUTION)
            or _within(edge.target, _REPO_INIT_SHARED)
            or edge.target == _REPO_INIT
        }
        assert bad == set()

    def test_distribution_imports_only_errors_pydantic_and_stdlib(self) -> None:
        allowed_internal = {"kaji_harness.errors", _DISTRIBUTION}
        bad = {
            edge.target
            for edge in _all_edges()
            if edge.source == _DISTRIBUTION or edge.source.startswith(f"{_DISTRIBUTION}.")
            if not (
                edge.target in allowed_internal
                or edge.target.startswith(f"{_DISTRIBUTION}.")
                or _top_level(edge.target) in _DISTRIBUTION_THIRD_PARTY
                or _top_level(edge.target) in sys.stdlib_module_names
                or edge.target == "__future__"
            )
        }
        assert bad == set()

    def test_errors_imports_only_stdlib(self) -> None:
        bad = {
            edge.target
            for edge in _all_edges()
            if edge.source == "kaji_harness.errors" and edge.runtime
            if _top_level(edge.target) not in sys.stdlib_module_names
            and edge.target != "__future__"
        }
        assert bad == set()

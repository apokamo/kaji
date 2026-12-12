"""Tests for .github/labels.yml — declarative label catalogue validation.

このテストは labels.yml の機械的妥当性のみを検証する。意味的な妥当性
（例: type:* と meta の分類が正しいか）は CODEOWNERS / レビューで担保する。

設計: docs/rfc/github-labels-standardization.md / draft/design/issue-154-labels-standardization.md
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

LABELS_YML = Path(__file__).resolve().parent.parent / ".github" / "labels.yml"
COLOR_RE = re.compile(r"^[0-9a-f]{6}$")


@pytest.fixture(scope="module")
def labels_config() -> dict[str, Any]:
    with LABELS_YML.open(encoding="utf-8") as f:
        config = yaml.safe_load(f)
    assert isinstance(config, dict), "labels.yml must parse to a mapping"
    return config


@pytest.mark.small
def test_labels_yml_is_valid(labels_config: dict[str, Any]) -> None:
    """labels.yml の機械的妥当性: parse / 必須フィールド / hex 形式 / 名前重複なし。"""
    labels = labels_config.get("labels")
    assert isinstance(labels, list) and labels, "labels must be a non-empty list"

    seen: set[str] = set()
    for index, label in enumerate(labels):
        assert isinstance(label, dict), f"label at index {index} must be a mapping"

        name = label.get("name")
        color = label.get("color")
        description = label.get("description")

        assert isinstance(name, str) and name, f"label at index {index} missing name"
        assert isinstance(color, str) and color, f"label '{name}' missing color"
        assert isinstance(description, str) and description, f"label '{name}' missing description"

        assert COLOR_RE.match(color), (
            f"label '{name}' has invalid color '{color}' (must be 6-char lowercase hex without '#')"
        )

        assert name not in seen, f"duplicate label name: '{name}'"
        seen.add(name)


_STATE_LABELS = {
    "state:planned",
    "state:running",
    "state:aborted",
    "state:done",
    "state:hold",
    "state:needs-maintainer",
}
_WF_LABELS = {"wf:dev", "wf:dev-small", "wf:docs"}


@pytest.mark.small
def test_watch_label_contract(labels_config: dict[str, Any]) -> None:
    """state:* 6 個と wf:* 3 個だけが定義され、未定義と決めたラベルがない（#543 D2）。"""
    names = {label["name"] for label in labels_config["labels"]}
    assert {n for n in names if n.startswith("state:")} == _STATE_LABELS
    assert {n for n in names if n.startswith("wf:")} == _WF_LABELS
    assert not any(n.startswith("prio:") for n in names)
    assert len(names) == 39


@pytest.mark.small
def test_starter_fix_label_is_defined(labels_config: dict[str, Any]) -> None:
    """update-starter が発見に使う ``starter-fix`` が meta ラベルとして定義されている（#645）。"""
    by_name = {label["name"]: label for label in labels_config["labels"]}
    assert "starter-fix" in by_name
    assert by_name["starter-fix"]["color"] == "bac2de"
    assert "Issue #490" in by_name["starter-fix"]["description"]


@pytest.mark.small
def test_wf_labels_resolve_to_exactly_one_workflow(labels_config: dict[str, Any]) -> None:
    """``wf:<name>`` が ``.kaji/wf/**/*.yaml`` の ``name:`` にちょうど 1 個ずつ一致する。"""
    wf_root = LABELS_YML.parent.parent / ".kaji" / "wf"
    workflow_names: list[str] = []
    for path in wf_root.rglob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            workflow_names.append(data["name"])
    for label in labels_config["labels"]:
        name = label["name"]
        if name.startswith("wf:"):
            assert workflow_names.count(name.removeprefix("wf:")) == 1, name

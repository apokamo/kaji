"""Small tests: GitHubProvider label listing without a limit and label creation (Issue #584).

``subprocess.run`` is mocked; the tests check the ``gh`` call contract.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.providers.github import GitHubProvider, GitHubProviderError

pytestmark = pytest.mark.small


@pytest.fixture
def provider(tmp_path: Path) -> GitHubProvider:
    return GitHubProvider(repo="owner/name", repo_root=tmp_path)


def _run_with(captured: list[list[str]], returncode: int, stdout: str = "", stderr: str = ""):  # type: ignore[no-untyped-def]
    def fake_run(cmd, **kw):  # type: ignore[no-untyped-def]
        captured.append(cmd)
        if cmd[:2] == ["gh", "--version"]:
            return subprocess.CompletedProcess(cmd, 0, "gh version 2.60.0 (2024-10-01)\n", "")
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    return (
        patch("kaji_harness.providers.github.shutil.which", return_value="/usr/bin/gh"),
        patch("kaji_harness.providers.github.subprocess.run", side_effect=fake_run),
    )


def test_list_labels_all_paginates_without_limit(provider: GitHubProvider) -> None:
    pages = [[{"name": f"l{i}", "color": "fff", "description": None} for i in range(100)]] * 3
    captured: list[list[str]] = []
    which, run = _run_with(captured, 0, json.dumps(pages))
    with which, run:
        labels = provider.list_labels_all()
    assert len(labels) == 300
    api = [c for c in captured if c[:2] == ["gh", "api"]]
    assert api == [["gh", "api", "--paginate", "--slurp", "repos/owner/name/labels?per_page=100"]]
    assert not any("--limit" in c for c in captured)


def test_list_labels_all_failure_raises(provider: GitHubProvider) -> None:
    which, run = _run_with([], 1, stderr="HTTP 502")
    with which, run, pytest.raises(GitHubProviderError, match="502"):
        provider.list_labels_all()


def test_create_label_without_force(provider: GitHubProvider) -> None:
    captured: list[list[str]] = []
    which, run = _run_with(captured, 0)
    with which, run:
        assert provider.create_label("type:bug", "f38ba8", "Bug fix") is True
    create = [c for c in captured if c[:3] == ["gh", "label", "create"]]
    assert create == [
        [
            "gh",
            "label",
            "create",
            "type:bug",
            "--repo",
            "owner/name",
            "--color",
            "f38ba8",
            "--description",
            "Bug fix",
        ]
    ]


def test_create_label_already_exists_is_not_an_error(provider: GitHubProvider) -> None:
    which, run = _run_with([], 1, stderr='label with name "type:bug" already exists; use `--force`')
    with which, run:
        assert provider.create_label("type:bug", "f38ba8", "Bug fix") is False


def test_create_label_permission_error_raises(provider: GitHubProvider) -> None:
    which, run = _run_with([], 1, stderr="HTTP 403: Resource not accessible by integration")
    with which, run, pytest.raises(GitHubProviderError, match="403"):
        provider.create_label("type:bug", "f38ba8", "Bug fix")

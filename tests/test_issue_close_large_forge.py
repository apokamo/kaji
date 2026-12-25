"""Large-forge: PR を読む処理が、実際の GitHub の応答を受理する（Issue #721。読み取りだけ）。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from kaji_harness.config import KajiConfig
from kaji_harness.providers import GitHubProvider, get_provider

pytestmark = [pytest.mark.large, pytest.mark.large_forge]

# merge 済みで、head branch が削除された PR（Issue #720）
_NUMBER = 727
_BRANCH = "refactor/720"


def test_reads_a_merged_pull_request() -> None:
    provider = get_provider(KajiConfig.discover(Path(__file__).resolve().parent.parent))
    assert isinstance(provider, GitHubProvider)
    found = provider.view_pull_request(_NUMBER)
    assert (found.number, found.state, found.head_branch) == (_NUMBER, "MERGED", _BRANCH)
    assert found.url.endswith(f"/pull/{_NUMBER}")
    assert len(found.head_sha) == 40
    assert found.is_cross_repository is False
    assert found in provider.list_branch_pull_requests(_BRANCH)


def test_reads_all_open_issues_without_pull_requests() -> None:
    """follow-up を題名で探す一覧（Issue #767）。"""
    provider = get_provider(KajiConfig.discover(Path(__file__).resolve().parent.parent))
    assert isinstance(provider, GitHubProvider)
    found = provider.search_issues_all(labels=[], state="open")
    assert found
    assert all(issue.state == "open" and issue.title for issue in found)
    assert len({issue.id for issue in found}) == len(found)
    pulls = subprocess.run(
        ["gh", "pr", "list", "--repo", provider.repo, "--limit", "200", "--json", "number"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert not {str(pr["number"]) for pr in json.loads(pulls.stdout)} & {i.id for i in found}

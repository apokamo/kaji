"""``kaji issue read-verdicts`` が、実在する ``verdict.yaml`` を読まないこと（Issue #720、#812）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from kaji_harness.commands.issue import _handle_issue_read_verdicts
from kaji_harness.providers.github import GitHubProvider

pytestmark = pytest.mark.medium


@pytest.mark.parametrize(
    ("for_step", "status", "code"),
    [
        pytest.param("fix-code", "RETRY", 4, id="fix-code"),
        pytest.param("review", "PASS", 0, id="review"),
    ],
)
def test_the_artifact_never_changes_the_result(
    for_step: str,
    status: str,
    code: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """判定のコメントがなければ、``verdict.yaml`` があっても、ないときと同じ結果になる。"""
    monkeypatch.setattr(GitHubProvider, "list_issue_comments_strict", lambda *_: [])
    monkeypatch.delenv("KAJI_VERDICT_PATH", raising=False)
    provider = GitHubProvider(repo="owner/name", repo_root=tmp_path)

    def run() -> tuple[int, str, str]:
        rc = _handle_issue_read_verdicts(provider, ["12", "--for", for_step])
        captured = capsys.readouterr()
        return rc, captured.out, captured.err

    without_artifact = run()
    assert without_artifact[0] == code

    attempt = tmp_path / ".kaji-artifacts/12/runs/260903210335/steps/review-code/attempt-001"
    attempt.mkdir(parents=True)
    verdict = attempt / "verdict.yaml"
    verdict.write_text(
        f"status: {status}\nreason: r\nevidence: e\nsuggestion: ''\n", encoding="utf-8"
    )
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict))
    assert run() == without_artifact

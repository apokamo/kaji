"""Continuation of a stopped series for ``/kaji-run-watched`` (Issue #639).

止まった series に ``pending`` のまま残った Issue を「止まった series の続き」と判定し、
前の series の YAML から member の ``profile`` を読み出す。series の ``state.json`` と YAML は
読むだけで書かない。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..errors import ContinuationProfileError, SeriesValidationError
from ..runstate.query import list_series
from ..runstate.schema import JsonDict, literal_values
from ..series.loader import parse_series, series_state_path
from ..series.models import series_fingerprint
from ..series.state import SeriesState

#: kaji の series の ``status`` の値（``SeriesState.status`` の Literal から導く）
SERIES_STATUSES = frozenset(literal_values(SeriesState.model_fields["status"].annotation))


@dataclass(frozen=True)
class SeriesFacts:
    """続きの判定に使う 1 series の事実（検証済み）。

    Attributes:
        id: series の ID。
        status: ``running`` / ``stopped`` / ``completed``。
        updated_at: state の最終更新時刻（timezone 付き）。
        members: ``(Issue 番号, member の status)`` の列。
    """

    id: str
    status: str
    updated_at: datetime
    members: tuple[tuple[int, str], ...]

    def member_status(self, issue: int) -> str | None:
        """Issue の member の status を返す。

        Returns:
            member の status。その Issue が member に無ければ None。
        """
        for member_issue, status in self.members:
            if member_issue == issue:
                return status
        return None


@dataclass(frozen=True)
class Continuations:
    """続きの判定の結果。

    Attributes:
        by_issue: 続きと判定した Issue → 止まった series の ID。
        error: series の state を読めず判定をあきらめた理由（読めたら None）。
    """

    by_issue: Mapping[int, str] = field(default_factory=dict)
    error: str | None = None


def stopped_series_of(series_list: Sequence[SeriesFacts], issue: int) -> str | None:
    """Issue が止まった series の続きなら、その series の ID を返す。

    Issue を members に含む series のうち ``(updated_at, id)`` が最大のものを今の series とし、
    それが ``stopped`` で member が ``pending``、かつ ``running`` の series のどれにも
    入っていないときだけ続きとする。

    Args:
        series_list: 全 series の事実。
        issue: Issue 番号。

    Returns:
        止まった series の ID。続きでなければ None。
    """
    containing = [s for s in series_list if s.member_status(issue) is not None]
    if not containing:
        return None
    current = max(containing, key=lambda s: (s.updated_at, s.id))
    if current.status != "stopped" or current.member_status(issue) != "pending":
        return None
    if any(s.status == "running" for s in containing):
        return None
    return current.id


def _series_facts(raw: JsonDict) -> SeriesFacts | str:
    """``list_series`` の 1 件を検証し、事実か読めない理由を返す。"""
    series_id = str(raw.get("id"))
    if raw.get("read_errors"):
        return f"series {series_id} state is unreadable: {raw['read_errors']}"
    status = raw.get("status")
    if status not in SERIES_STATUSES:
        return f"series {series_id} has an unknown status: {status!r}"
    updated_at = raw.get("updated_at")
    try:
        moment = datetime.fromisoformat(updated_at) if isinstance(updated_at, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        return f"series {series_id} has an invalid updated_at: {updated_at!r}"
    members = tuple((member["issue"], member["status"]) for member in raw.get("members") or [])
    return SeriesFacts(id=series_id, status=str(status), updated_at=moment, members=members)


def find_continuations(artifacts_dir: Path, issues: Collection[int]) -> Continuations:
    """``issues`` のうち止まった series の続きを判定する。

    series の state を 1 つでも読めなければ全件をあきらめる（fail closed）。

    Args:
        artifacts_dir: artifacts の root。
        issues: 判定する Issue（``state:planned`` が付いたもの）。空なら state を読まない。

    Returns:
        続きの Issue と series の ID、または読めなかった理由。
    """
    if not issues:
        return Continuations()
    series_list: list[SeriesFacts] = []
    for raw in list_series(artifacts_dir):
        facts = _series_facts(raw)
        if isinstance(facts, str):
            return Continuations(error=facts)
        series_list.append(facts)
    by_issue = {
        issue: series_id
        for issue in issues
        if (series_id := stopped_series_of(series_list, issue)) is not None
    }
    return Continuations(by_issue=by_issue)


def previous_series_profiles(
    repo_root: Path, artifacts_dir: Path, series_id: str
) -> dict[int, str | None]:
    """止まった series の YAML から member の ``profile`` を読む。

    YAML は ``.kaji/series/<series_id>.yaml`` とし、``id`` と fingerprint が series の
    ``state.json`` と一致したときだけ使う（起動したときの YAML と同じと確かめる）。

    Args:
        repo_root: default branch を checkout した checkout（main checkout か linked
            worktree）の root。
        artifacts_dir: artifacts の root。
        series_id: 止まった series の ID。

    Returns:
        Issue → YAML の member の ``profile``（書かれていなければ None）。

    Raises:
        ContinuationProfileError: YAML が無い・読めない・schema に合わない、state を読めない、
            または ``id`` か fingerprint が state と合わない場合。
    """
    path = repo_root / ".kaji" / "series" / f"{series_id}.yaml"
    try:
        series = parse_series(path)
        state = SeriesState.load(series_state_path(artifacts_dir, series_id))
    except SeriesValidationError as exc:
        raise ContinuationProfileError(series_id, str(exc)) from exc
    if series.id != series_id:
        raise ContinuationProfileError(series_id, f"{path} has id {series.id!r}")
    if series_fingerprint(series) != state.fingerprint:
        raise ContinuationProfileError(
            series_id, f"{path} differs from the YAML the series was started with"
        )
    return {member.issue: member.profile for member in series.members}

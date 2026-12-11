"""Public API for sequential series execution."""

from __future__ import annotations

from .generator import generate_series_yaml
from .loader import (
    MemberProfile,
    inherited_member_profiles,
    load_series,
    member_profiles,
    parse_series,
    recorded_member_profiles,
    series_state_path,
    validate_series_members,
)
from .lock import SeriesLock
from .models import (
    GateResult,
    SeriesConfig,
    SeriesMember,
    evaluate_member_gate,
    is_valid_profile_name,
    is_valid_series_id,
    parse_workflow_spec,
    series_fingerprint,
)
from .runner import SeriesRunner
from .state import MemberState, SeriesState

__all__ = [
    "GateResult",
    "MemberProfile",
    "SeriesConfig",
    "SeriesLock",
    "SeriesMember",
    "SeriesRunner",
    "SeriesState",
    "MemberState",
    "evaluate_member_gate",
    "generate_series_yaml",
    "inherited_member_profiles",
    "is_valid_profile_name",
    "is_valid_series_id",
    "load_series",
    "member_profiles",
    "parse_series",
    "parse_workflow_spec",
    "recorded_member_profiles",
    "series_fingerprint",
    "series_state_path",
    "validate_series_members",
]

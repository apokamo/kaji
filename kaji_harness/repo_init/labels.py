"""``kaji init`` が作る GitHub ラベル（Issue #584）。

必要なラベルは、同梱 skill / workflow が自動で付けるものだけ: ``kaji-issue-create`` の type 対応表の
``type:*`` 8 個と、incident の第 1 層が自動で付ける 3 個（``[incident]`` の設定値）。既存ラベルは
変えず、同名（大文字小文字を区別しない）が無いものだけを不足とする。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from kaji_harness.providers.models import Label


@dataclass(frozen=True)
class LabelSpec:
    """作るラベルの名前・色（6 桁 hex）・説明。"""

    name: str
    color: str
    description: str


TYPE_LABELS: tuple[LabelSpec, ...] = (
    LabelSpec("type:feature", "a6e3a1", "New feature"),
    LabelSpec("type:bug", "f38ba8", "Bug or regression fix"),
    LabelSpec("type:refactor", "89b4fa", "Internal improvement without behavior change"),
    LabelSpec("type:docs", "b4befe", "Documentation"),
    LabelSpec("type:test", "94e2d5", "Tests"),
    LabelSpec("type:chore", "fab387", "Chores and maintenance"),
    LabelSpec("type:perf", "f9e2af", "Performance improvement"),
    LabelSpec("type:security", "eba0ac", "Security fix or hardening"),
)

_INCIDENT_KIND = ("eba0ac", "Incident filed by kaji failure triage (kind key)")
_INCIDENT_INITIAL = ("f9e2af", "Incident status: investigating (initial value at filing)")
_INCIDENT_TRANSIENT = ("9399b2", "Incident cause: transient (self-recovered by auto-resume)")


def required_labels(
    *, kind_label: str, initial_status_label: str, transient_label: str
) -> list[LabelSpec]:
    """必要なラベル（``type:*`` 8 個 + ``[incident]`` の 3 個）を返す。"""
    return [
        *TYPE_LABELS,
        LabelSpec(kind_label, *_INCIDENT_KIND),
        LabelSpec(initial_status_label, *_INCIDENT_INITIAL),
        LabelSpec(transient_label, *_INCIDENT_TRANSIENT),
    ]


def missing_labels(required: Iterable[LabelSpec], existing: Iterable[str]) -> list[LabelSpec]:
    """``required`` のうち、``existing`` に同名（大文字小文字を区別しない）が無いもの。"""
    present = {name.casefold() for name in existing}
    return [spec for spec in required if spec.name.casefold() not in present]


class LabelClient(Protocol):
    """ラベルの全件取得と作成（``GitHubProvider`` が満たす）。"""

    def list_labels_all(self) -> list[Label]:
        """repo のラベルを全件返す。"""
        ...

    def create_label(self, name: str, color: str, description: str) -> bool:
        """ラベルを作る。既にあれば ``False``。"""
        ...


@dataclass(frozen=True)
class LabelPlan:
    """ラベルの確認結果。``missing`` が ``None`` なら全件を取れず不足を断定できない。"""

    missing: tuple[LabelSpec, ...] | None
    error: str = ""


def plan_labels(client: LabelClient, required: Iterable[LabelSpec]) -> LabelPlan:
    """既存ラベルを全件取得して不足を求める。取得に失敗したら不足を断定しない。"""
    try:
        existing = client.list_labels_all()
    except Exception as exc:  # noqa: BLE001 - gh の失敗はすべて「確認できない」として報告する
        return LabelPlan(missing=None, error=str(exc) or type(exc).__name__)
    return LabelPlan(missing=tuple(missing_labels(required, (label.name for label in existing))))


@dataclass(frozen=True)
class LabelCreation:
    """作成の結果。"""

    created: tuple[str, ...]
    already_present: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]


def create_missing(client: LabelClient, missing: Iterable[LabelSpec]) -> LabelCreation:
    """不足ラベルを作る（``--force`` なしなので既存ラベルは変えない）。"""
    created: list[str] = []
    present: list[str] = []
    failed: list[tuple[str, str]] = []
    for spec in missing:
        try:
            if client.create_label(spec.name, spec.color, spec.description):
                created.append(spec.name)
            else:
                present.append(spec.name)
        except Exception as exc:  # noqa: BLE001 - 失敗は一覧にして再試行を案内する
            failed.append((spec.name, str(exc) or type(exc).__name__))
    return LabelCreation(tuple(created), tuple(present), tuple(failed))

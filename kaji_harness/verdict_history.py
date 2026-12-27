"""Issue コメントから過去の判定を読む規則。

``kaji issue read-verdicts``（Issue #720）と、``kaji issue resolve-verdict`` / ``kaji close`` が
使う最新の marker の解決（``resolve_latest_verdict``）、``kaji issue prepare-pr`` と
``read-verdicts --for review`` が使う合格した版の解決（``resolve_passed_review``、Issue #800 / #812）を持つ。

「ある step が始めるときに読む過去の判定」を Issue コメントの列から選ぶ。差し戻しの数え方の
ような skill をまたぐ契約を、SKILL.md ではなくコードの 1 つの表に置く（ADR 008 決定 3）。
marker の文法は ``providers.markers`` だけが持ち、ここには規則だけを書く。

差し戻しの数え方の正本は ``.claude/skills/_shared/rebuttal.md`` § 6。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from .errors import (
    VerdictMarkerMalformedError,
    VerdictMarkerMetaMissingError,
    VerdictMarkerNotFoundError,
)
from .providers import Comment
from .providers.markers import (
    KajiVerdictMarker,
    build_kaji_verdict_marker,
    is_verdict_marker_candidate,
    parse_kaji_verdict_marker,
)


@dataclass(frozen=True)
class _Entry:
    """正規の marker を持つコメント 1 件と、コメント列での位置。"""

    position: int
    marker: KajiVerdictMarker
    comment: Comment

    def as_json(self) -> dict[str, str]:
        return {
            "step": self.marker.step,
            "status": self.marker.status,
            "created_at": self.comment.created_at,
            "body": self.comment.body,
        }


@dataclass(frozen=True)
class _Selector:
    """marker の条件。``steps`` が空なら、どの step でもよい。"""

    steps: tuple[str, ...]
    statuses: tuple[str, ...]

    def matches(self, marker: KajiVerdictMarker) -> bool:
        return marker.status in self.statuses and (not self.steps or marker.step in self.steps)

    def __str__(self) -> str:
        return f"{' / '.join(self.steps) or 'any step'} {' / '.join(self.statuses)}"


@dataclass(frozen=True)
class RereviewRule:
    """最新の ``review RETRY`` に ``fix PASS`` が応じ、まだ再レビューしていないか。"""

    review: str
    fix: str


@dataclass(frozen=True)
class SendBackRule:
    """受け手の step に、未処理の差し戻しが残っているか。

    ``consumable`` に合う差し戻しだけが、後の ``receiver PASS`` で処理済みになる。
    """

    receiver: str
    targets: _Selector
    consumable: _Selector


@dataclass(frozen=True)
class CountRule:
    """過去の run の分も処理済みの分も含めた通算。"""

    targets: _Selector


@dataclass(frozen=True)
class InputRule:
    """条件ごとに最新の 1 件。``required`` なら、1 つでも欠ければ失敗とする。"""

    selectors: tuple[_Selector, ...]
    required: bool = True


@dataclass(frozen=True)
class LatestCandidateRule:
    """``step`` の最新の候補 1 件だけを見る入力。不正な marker でも候補から外さない。"""

    step: str
    status: str


@dataclass(frozen=True)
class PassedReviewRule:
    """コードレビューが合格にした版。ないことも正常な結果で、その理由を返す。"""


ReadRule = (
    RereviewRule | SendBackRule | CountRule | InputRule | LatestCandidateRule | PassedReviewRule
)


def _final_check(*statuses: str) -> _Selector:
    return _Selector(("final-check",), statuses)


def _retry_of(*steps: str) -> InputRule:
    return InputRule((_Selector(steps, ("RETRY",)),))


_REVIEW_CHANGE_RETRY = _Selector(("review-change", "verify-change"), ("RETRY",))

# キーは「判定を読む側」の workflow step id。``--for`` の契約そのもの。
READ_RULES: Mapping[str, ReadRule] = MappingProxyType(
    {
        "review-ready": RereviewRule(review="review-ready", fix="fix-ready"),
        # final-check 以外からの差し戻しは、後に design PASS があっても数え続ける。
        "design": SendBackRule(
            receiver="design",
            targets=_Selector((), ("BACK", "BACK_DESIGN")),
            consumable=_final_check("BACK_DESIGN"),
        ),
        "implement": SendBackRule(
            receiver="implement",
            targets=_final_check("BACK_IMPLEMENT"),
            consumable=_final_check("BACK_IMPLEMENT"),
        ),
        "doc-update": SendBackRule(
            receiver="doc-update",
            targets=_final_check("BACK"),
            consumable=_final_check("BACK"),
        ),
        "final-check": CountRule(_final_check("BACK", "BACK_DESIGN", "BACK_IMPLEMENT")),
        "fix-ready": LatestCandidateRule(step="review-ready", status="RETRY"),
        "fix-design": _retry_of("review-design", "verify-design"),
        "fix-code": _retry_of("review-code", "verify-code"),
        # 初回の change には、応じるべき RETRY がまだない。
        "change": InputRule((_Selector(("change",), ("RETRY",)),), required=False),
        "fix-change": InputRule((_REVIEW_CHANGE_RETRY,)),
        "review-change": InputRule((_Selector(("change",), ("PASS",)),)),
        "verify-change": InputRule((_Selector(("fix-change",), ("PASS",)), _REVIEW_CHANGE_RETRY)),
        "review": PassedReviewRule(),
    }
)


def read_verdicts(comments: Sequence[Comment], for_step: str) -> dict[str, object]:
    """``for_step`` が始めるときに読む過去の判定を返す。

    Args:
        comments: 投稿順の Issue コメント。取得の失敗や欠落は、渡す前に検出しておくこと。
        for_step: 判定を読む側の step id（``READ_RULES`` のキー）。

    Returns:
        JSON にそのまま出力できる辞書。形は規則の種類ごとに決まる。

    Raises:
        KeyError: ``for_step`` が ``READ_RULES`` にない。
        VerdictMarkerNotFoundError: 必要な入力がない。
        VerdictMarkerMalformedError: 最新の候補の marker が不正（``fix-ready`` のみ）。
    """
    rule = READ_RULES[for_step]
    result: dict[str, object] = {"for": for_step}
    if isinstance(rule, LatestCandidateRule):
        return {**result, "inputs": [_latest_candidate(comments, rule).as_json()]}
    history = _history(comments)
    match rule:
        case RereviewRule():
            return {**result, "state": _rereview_state(history, rule)}
        case SendBackRule():
            return {**result, **_send_backs(history, rule)}
        case CountRule():
            return {**result, "back_count": len(_select(history, rule.targets))}
        case InputRule():
            return {**result, "inputs": _inputs(history, rule)}
        case PassedReviewRule():
            return {**result, **_passed_review(comments)}


def _first_line(body: str) -> str:
    """``\\n`` だけで区切った 1 行目。``str.splitlines()`` は U+2028 などでも区切るため使わない。"""
    return body.split("\n", 1)[0]


def _history(comments: Sequence[Comment]) -> list[_Entry]:
    entries: list[_Entry] = []
    for position, comment in enumerate(comments):
        marker = parse_kaji_verdict_marker(_first_line(comment.body).removesuffix("\r"))
        if marker is not None:
            entries.append(_Entry(position, marker, comment))
    return entries


def _select(history: Sequence[_Entry], selector: _Selector) -> list[_Entry]:
    return [entry for entry in history if selector.matches(entry.marker)]


def _last_position(history: Sequence[_Entry], step: str, status: str) -> int:
    """最後に合った位置。なければ、どの位置よりも前を表す ``-1``。"""
    matched = _select(history, _Selector((step,), (status,)))
    return matched[-1].position if matched else -1


def _rereview_state(history: Sequence[_Entry], rule: RereviewRule) -> str:
    retry = _last_position(history, rule.review, "RETRY")
    if retry < 0 or _last_position(history, rule.fix, "PASS") < retry:
        return "normal"
    reviewed_again = any(e.marker.step == rule.review and e.position > retry for e in history)
    return "normal" if reviewed_again else "rereview"


def _send_backs(history: Sequence[_Entry], rule: SendBackRule) -> dict[str, object]:
    targets = _select(history, rule.targets)
    done = _last_position(history, rule.receiver, "PASS")
    still_open = [
        entry
        for entry in targets
        if entry.position > done or not rule.consumable.matches(entry.marker)
    ]
    latest = still_open[-1] if still_open else None
    state = "open" if latest else "closed" if targets else "none"
    return {
        "state": state,
        "open_count": len(still_open),
        "latest_open": latest.as_json() if latest else None,
        # 処理済みにならない差し戻しは、対応した後も open に残る。それと新しい差し戻しを分ける。
        "latest_open_after_pass": latest is not None and latest.position > done,
    }


def _inputs(history: Sequence[_Entry], rule: InputRule) -> list[dict[str, str]]:
    inputs: list[dict[str, str]] = []
    for selector in rule.selectors:
        matched = _select(history, selector)
        if matched:
            inputs.append(matched[-1].as_json())
        elif rule.required:
            raise VerdictMarkerNotFoundError(f"no comment with a verdict marker for: {selector}")
    return inputs


def _latest_candidate(comments: Sequence[Comment], rule: LatestCandidateRule) -> _Entry:
    for position in range(len(comments) - 1, -1, -1):
        comment = comments[position]
        # 末尾の CR も除かずに検証する。CR の付いた marker は不正として止める（以前の skill と同じ）。
        line = _first_line(comment.body)
        if not is_verdict_marker_candidate(line, step=rule.step):
            continue
        marker = parse_kaji_verdict_marker(line)
        if marker is None:
            raise VerdictMarkerMalformedError(
                f"latest verdict marker for step {rule.step!r} is malformed: {line!r}"
            )
        if marker.status != rule.status:
            raise VerdictMarkerNotFoundError(
                f"latest verdict for step {rule.step!r} is {marker.status}, not {rule.status}"
            )
        return _Entry(position, marker, comment)
    raise VerdictMarkerNotFoundError(f"no verdict marker found for step {rule.step!r}")


@dataclass(frozen=True)
class ResolvedVerdictMarker:
    """Latest valid verdict marker plus its provider timestamp.

    Attributes:
        step: Producing workflow step.
        status: Verdict status.
        meta: Validated marker metadata.
        created_at: Provider-neutral ISO 8601 comment timestamp.
    """

    step: str
    status: str
    meta: dict[str, str]
    created_at: str


def resolve_latest_verdict(
    comments: Sequence[Comment],
    *,
    step: str,
    required_meta: tuple[str, ...] = (),
) -> ResolvedVerdictMarker:
    """Resolve the latest marker for one step and validate required metadata.

    ``Comment`` lists are provider-normalized in posting order, so reverse scan
    deterministically makes every later verdict supersede earlier verdicts.

    Args:
        comments: Provider-neutral Issue comments in posting order.
        step: Producing step to select.
        required_meta: Metadata keys that must exist on the latest marker.

    Returns:
        The latest parsed marker and its comment timestamp.

    Raises:
        VerdictMarkerNotFoundError: No marker exists for the requested step.
        VerdictMarkerMalformedError: The latest matching marker is malformed.
        VerdictMarkerMetaMissingError: A required metadata key is absent.
    """
    build_kaji_verdict_marker(step, "PASS")  # fail-loud step grammar validation
    for comment in reversed(comments):
        first_line = comment.body.splitlines()[0] if comment.body.splitlines() else ""
        if not is_verdict_marker_candidate(first_line, step=step):
            continue
        marker = parse_kaji_verdict_marker(first_line)
        if marker is None or marker.step != step:
            raise VerdictMarkerMalformedError(
                f"latest verdict marker for step {step!r} is malformed"
            )
        missing = [key for key in required_meta if key not in marker.meta]
        if missing:
            raise VerdictMarkerMetaMissingError(
                f"latest verdict marker for step {step!r} is missing metadata: {', '.join(missing)}"
            )
        return _resolved_marker(marker, comment.created_at)
    raise VerdictMarkerNotFoundError(f"no verdict marker found for step {step!r}")


def _resolved_marker(marker: KajiVerdictMarker, created_at: str) -> ResolvedVerdictMarker:
    """Combine a parsed marker with its comment timestamp."""
    return ResolvedVerdictMarker(
        step=marker.step,
        status=marker.status,
        meta=marker.meta,
        created_at=created_at,
    )


_REVIEW_STEP = "review-code"
_REVIEW_STEPS = (_REVIEW_STEP, "verify-code")


@dataclass(frozen=True)
class PassedReview:
    """コードレビューが合格にした版と、照合した完了条件。

    Attributes:
        step: 合格にした step。
        created_at: その判定の投稿の時刻。
        body: その判定のコメントの全文。
        head: 合格にした commit の SHA。
        criteria: ``review-code`` が照合した完了条件の digest。
    """

    step: str
    created_at: str
    body: str
    head: str
    criteria: str


def resolve_passed_review(comments: Sequence[Comment]) -> PassedReview:
    """最新の ``review-code`` / ``verify-code`` の合格から、合格した版を読む。

    条件をすべて照合するのは ``review-code`` だけなので、``verify-code`` が合格にしたときも、digest は
    最新の ``review-code`` から読む。

    Args:
        comments: 投稿順の Issue コメント。取得の失敗や欠落は、渡す前に検出しておくこと。

    Returns:
        合格した版と、照合した条件の digest。

    Raises:
        VerdictMarkerNotFoundError: 判定がない、または最新の判定が ``PASS`` でない。
        VerdictMarkerMalformedError: 最新の候補の marker が不正。古い合格には戻らない。
        VerdictMarkerMetaMissingError: ``head`` か ``criteria`` の記録がない。
    """
    latest = next(
        (
            (step, comment)
            for comment in reversed(comments)
            for step in _REVIEW_STEPS
            if is_verdict_marker_candidate(_first_line(comment.body), step=step)
        ),
        None,
    )
    if latest is None:
        raise VerdictMarkerNotFoundError(
            f"no verdict marker found for steps {' / '.join(_REVIEW_STEPS)}"
        )
    latest_step, comment = latest
    status = resolve_latest_verdict(comments, step=latest_step).status
    if status != "PASS":
        raise VerdictMarkerNotFoundError(
            f"latest verdict for step {latest_step!r} is {status}, not PASS"
        )
    passed = resolve_latest_verdict(comments, step=latest_step, required_meta=("head",))
    review = resolve_latest_verdict(comments, step=_REVIEW_STEP, required_meta=("criteria",))
    return PassedReview(
        step=latest_step,
        created_at=comment.created_at,
        body=comment.body,
        head=passed.meta["head"],
        criteria=review.meta["criteria"],
    )


def _passed_review(comments: Sequence[Comment]) -> dict[str, object]:
    try:
        review = resolve_passed_review(comments)
    except (
        VerdictMarkerNotFoundError,
        VerdictMarkerMalformedError,
        VerdictMarkerMetaMissingError,
    ) as exc:
        return {"passed": None, "reason": str(exc)}
    passed = {
        "step": review.step,
        "status": "PASS",
        "created_at": review.created_at,
        "body": review.body,
        "head": review.head,
    }
    return {"passed": passed, "reason": None}

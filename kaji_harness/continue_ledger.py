"""Shared ``continue`` send ledger of one step attempt (Issue #661).

The Herdr runner (provider-error stall recovery) and ``kaji watch send-continue``
(``/kaji-watch-triage`` の ``continue-sent``) both send ``continue`` to the same agent pane.
Before sending, each sender claims one slot in ``continue-ledger.json`` of the attempt
directory under an exclusive ``flock``, so the total number of sends per attempt never
exceeds ``CONTINUE_MAX_SENDS`` whichever sender goes first, and a send whose outcome is
unknown stops every later send.

Time values are wall-clock epoch seconds (``time.time()``): the ledger is shared across
processes, so ``time.monotonic()`` cannot be used.
"""

from __future__ import annotations

import fcntl
import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONTINUE_LEDGER_FILENAME = "continue-ledger.json"
#: runner と watch-triage の合計（attempt 単位）。
CONTINUE_MAX_SENDS = 3
#: 送り手を問わず、直前の送信の確定からこの間は送らない。
CONTINUE_COOLDOWN_SECONDS = 120.0
#: claim から settle までの上限。超えた ``pending`` は送り手の異常終了とみなす。
CONTINUE_LEASE_SECONDS = 60.0
#: 最後の送信の確定後、諦める前に復帰を待つ時間。
RECOVERY_GRACE_SECONDS = 120.0

#: 入力を送ってよい ``agent_status``（許可リスト。runner と ``send-continue`` で共通）。
#: ``blocked``（承認・permission の確認画面）・``working``・``unknown`` には送らない。
CONTINUE_SEND_ALLOWED_AGENT_STATUSES = frozenset({"idle", "done"})

ContinueSender = Literal["runner", "watch-triage"]
ContinueResult = Literal["pending", "sent", "failed", "uncertain"]
SettledResult = Literal["sent", "failed", "uncertain"]


class LedgerOwner(BaseModel):
    """Ownership tokens of the agent pane, written by the runner at launch."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    pane_id: str = Field(min_length=1)
    origin_pane: str = Field(min_length=1)
    kaji_run: str = Field(min_length=1)


class ContinueRecord(BaseModel):
    """One claimed ``continue`` send."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    sender: ContinueSender
    claimed_at: float
    lease_until: float
    result: ContinueResult
    settled_at: float | None = None


class ContinueLedger(BaseModel):
    """Persisted ``continue-ledger.json`` content."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    owner: LedgerOwner | None = None
    records: list[ContinueRecord] = Field(default_factory=list)


@dataclass(frozen=True)
class LedgerView:
    """Decision snapshot of the ledger at ``now``.

    Attributes:
        may_send: A new ``continue`` may be claimed now.
        may_give_up: The sends are exhausted or blocked, nobody is sending, and the
            recovery grace after the last settled send has passed.
        last_settled_at: Settle time of the latest non-live record (``None`` if none).
        sends: Number of claimed records (claims consume the budget).
        valid: The ledger file was missing or readable and valid.
    """

    may_send: bool
    may_give_up: bool
    last_settled_at: float | None
    sends: int
    valid: bool
    has_uncertain: bool = False


def ledger_path(attempt_dir: Path) -> Path:
    """Return the ledger path of one attempt directory."""
    return attempt_dir / CONTINUE_LEDGER_FILENAME


@contextmanager
def _locked(attempt_dir: Path) -> Iterator[None]:
    attempt_dir.mkdir(parents=True, exist_ok=True)
    lock_path = attempt_dir / f"{CONTINUE_LEDGER_FILENAME}.lock"
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _parse(attempt_dir: Path) -> ContinueLedger:
    """Parse the ledger; a missing file is empty, an unreadable or invalid one raises."""
    try:
        text = ledger_path(attempt_dir).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ContinueLedger()
    return ContinueLedger.model_validate_json(text)


def _load(attempt_dir: Path) -> ContinueLedger | None:
    """Load the ledger; a missing file is empty, an unreadable or invalid one is ``None``."""
    try:
        return _parse(attempt_dir)
    except (OSError, UnicodeDecodeError, ValidationError):
        return None


def _save(attempt_dir: Path, ledger: ContinueLedger) -> None:
    path = ledger_path(attempt_dir)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_text(ledger.model_dump_json(indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _effective(record: ContinueRecord, now: float) -> ContinueRecord:
    """A ``pending`` record past its lease is an abnormally ended sender: ``uncertain``."""
    if record.result == "pending" and now >= record.lease_until:
        return record.model_copy(update={"result": "uncertain", "settled_at": record.lease_until})
    return record


def _view(ledger: ContinueLedger | None, now: float) -> LedgerView:
    if ledger is None:
        return LedgerView(
            may_send=False, may_give_up=False, last_settled_at=None, sends=0, valid=False
        )
    records = [_effective(record, now) for record in ledger.records]
    live = any(record.result == "pending" for record in records)
    uncertain = any(record.result == "uncertain" for record in records)
    settled = [record.settled_at for record in records if record.settled_at is not None]
    last_settled_at = max(settled) if settled else None
    sends = len(records)
    since_settle = None if last_settled_at is None else now - last_settled_at
    may_send = (
        not live
        and not uncertain
        and sends < CONTINUE_MAX_SENDS
        and (since_settle is None or since_settle >= CONTINUE_COOLDOWN_SECONDS)
    )
    may_give_up = (
        not live
        and (sends >= CONTINUE_MAX_SENDS or uncertain)
        and since_settle is not None
        and since_settle >= RECOVERY_GRACE_SECONDS
    )
    return LedgerView(
        may_send=may_send,
        may_give_up=may_give_up,
        last_settled_at=last_settled_at,
        sends=sends,
        valid=True,
        has_uncertain=uncertain,
    )


def inspect(attempt_dir: Path, *, now: float) -> LedgerView:
    """Return whether a send may be claimed and whether the waiter may give up.

    A broken ledger (unreadable / JSON / Pydantic failure) yields both false, so
    uncertainty never turns into a send or into closing the pane.
    """
    with _locked(attempt_dir):
        return _view(_load(attempt_dir), now)


def claim(attempt_dir: Path, *, sender: ContinueSender, now: float) -> int | None:
    """Re-check ``may_send`` under the lock and record a ``pending`` send before sending.

    Returns:
        The 1-based record number to settle later, or ``None`` when the claim is refused.

    Raises:
        OSError: The ledger cannot be written.
    """
    with _locked(attempt_dir):
        ledger = _load(attempt_dir)
        if ledger is None or not _view(ledger, now).may_send:
            return None
        record = ContinueRecord(
            sender=sender,
            claimed_at=now,
            lease_until=now + CONTINUE_LEASE_SECONDS,
            result="pending",
        )
        _save(attempt_dir, ledger.model_copy(update={"records": [*ledger.records, record]}))
        return len(ledger.records) + 1


def settle(attempt_dir: Path, number: int, result: SettledResult, *, now: float) -> bool:
    """Record the outcome of claim ``number`` while its lease is still valid.

    A settle after the lease expired is refused: the record stays ``uncertain``.

    Returns:
        True when the outcome was written.

    Raises:
        OSError: The ledger cannot be written.
    """
    with _locked(attempt_dir):
        ledger = _load(attempt_dir)
        if ledger is None or not 1 <= number <= len(ledger.records):
            return False
        record = ledger.records[number - 1]
        if record.result != "pending" or now >= record.lease_until:
            return False
        records = list(ledger.records)
        records[number - 1] = record.model_copy(update={"result": result, "settled_at": now})
        _save(attempt_dir, ledger.model_copy(update={"records": records}))
        return True


def register_owner(attempt_dir: Path, owner: LedgerOwner) -> None:
    """Record the agent pane's ownership tokens so other senders can confirm ownership.

    Raises:
        OSError: The ledger cannot be written.
    """
    with _locked(attempt_dir):
        ledger = _load(attempt_dir)
        if ledger is None:
            return
        _save(attempt_dir, ledger.model_copy(update={"owner": owner}))


def read_owner(attempt_dir: Path) -> LedgerOwner | None:
    """Return the registered pane ownership (``None`` if absent or unreadable)."""
    with _locked(attempt_dir):
        ledger = _load(attempt_dir)
    return None if ledger is None else ledger.owner


def peek_owner(attempt_dir: Path) -> LedgerOwner | None:
    """Return the registered pane ownership without writing anything (Issue #709).

    Unlike ``read_owner`` it takes no lock and creates no file, so the read-only
    ``kaji status`` can use it. The ledger is replaced atomically, so a read never sees a
    partial write.

    Returns:
        The owner, or ``None`` when the ledger is missing or has no owner.

    Raises:
        OSError: The ledger cannot be read.
        UnicodeDecodeError: The ledger is not UTF-8.
        ValidationError: The ledger content is invalid.
    """
    return _parse(attempt_dir).owner

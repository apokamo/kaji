"""Deterministic helpers for the ``/kaji-maintainer-sweep`` skill (Issue #546).

``python -m kaji_harness.scripts.maintainer_sweep collect|table|apply``

The skill (LLM) only reads the Issues whose check time has come and writes
``judgements.json`` and ``comments/<n>.md``. Collection, timing decisions, judgement
validation, plan rendering, and the approved writes (with reconciliation and resume) are
done by this package.
"""

from __future__ import annotations

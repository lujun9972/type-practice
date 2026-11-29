"""Segment payout — the shared XP/time contract for finished segments.

One module owns both the payload shape (SegmentResultModel) and the
awarding rule, so PUT /api/progress (index-dedup, static materials) and
the anki award endpoint (full dynamic session) cannot drift apart.
Zero app-internal imports: pure contract, trivially testable.
"""
from __future__ import annotations

from pydantic import BaseModel


class SegmentResultModel(BaseModel):
    """One finished segment's result — shared by both payout endpoints.

    Payout fields (index/correctChars/timeMs) are required: a missing
    field must fail loudly (422), never silently award 0 XP. accuracy is
    display-only data (stored for per-segment score review, never part
    of the payout), so it tolerates absence.
    """

    index: int
    correctChars: int
    timeMs: int
    accuracy: int = 0


def award(
    results: list[SegmentResultModel],
    *,
    already_counted: set[int] | None = None,
) -> tuple[int, int]:
    """Compute (xp, whole seconds) earned by the given segment results.

    already_counted: indices whose results were already awarded on an
    earlier save. PUT /api/progress passes the stored indices so re-saves
    don't re-award; the dynamic-session award endpoint passes None —
    every result of the session is newly earned.
    """
    counted = already_counted or set()
    fresh = [r for r in results if r.index not in counted]
    total_xp = sum(r.correctChars for r in fresh)
    total_ms = sum(r.timeMs for r in fresh)
    return total_xp, total_ms // 1000

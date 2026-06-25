"""Temporal scoring helpers for clustering.

This module owns date normalization, distance checks, and temporal score calculations. It consumes datetime values from prepared messages/documents. It does not perform content matching."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

from rapidfuzz import fuzz

from jmail_utils.repair.cluster.heuristics.models import _PreparedDocument


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value

def _hours_apart(left: datetime | None, right: datetime | None) -> float | None:
    if left is None or right is None:
        return None
    return abs((_as_utc_naive(left) - _as_utc_naive(right)).total_seconds()) / 3600.0

def _days_apart(left: datetime | None, right: datetime | None) -> int | None:
    if left is None or right is None:
        return None
    return abs((_as_utc_naive(left).date() - _as_utc_naive(right).date()).days)

def _sort_datetime_key(value: datetime | None) -> tuple[int, int, int, int, int, int, int]:
    if value is None:
        return (-1, -1, -1, -1, -1, -1, -1)
    value = _as_utc_naive(value)
    return (
        value.year,
        value.month,
        value.day,
        value.hour,
        value.minute,
        value.second,
        value.microsecond,
    )

def _temporal_score(left_sent_at: datetime | None, right_sent_at: datetime | None) -> float:
    if left_sent_at is None or right_sent_at is None:
        return 0.0
    left = _as_utc_naive(left_sent_at)
    right = _as_utc_naive(right_sent_at)
    delta_seconds = abs((left - right).total_seconds())
    same_day = left.date() == right.date()
    minute_alignment = abs(((left.hour * 60) + left.minute) - ((right.hour * 60) + right.minute)) <= 1
    if delta_seconds <= 5 * 60:
        return 1.0
    if same_day and minute_alignment:
        return 0.9
    if delta_seconds <= 6 * 3600:
        return 0.7
    if delta_seconds <= 12 * 3600:
        return 0.5
    if same_day:
        return 0.3
    return 0.0

def _partial_ratio(left_text: str, right_text: str) -> float:
    if not left_text or not right_text:
        return 0.0
    return fuzz.partial_ratio(left_text, right_text) / 100.0

def _should_compute_partial_ratio(
    left_text: str,
    right_text: str,
    *,
    token_overlap_score: float,
    sender_support: bool,
    subject_support: bool,
    temporal_score: float,
    threshold: float,
) -> bool:
    if not left_text or not right_text:
        return False
    if len(left_text) > 1200 or len(right_text) > 1200:
        return False
    if not (sender_support or subject_support or temporal_score >= 0.5):
        return False
    if token_overlap_score >= threshold:
        return False
    return token_overlap_score >= max(0.35, threshold - 0.25)

def _minimum_datetime_gap(left_times: Sequence[datetime], right_times: Sequence[datetime]) -> float | None:
    if not left_times or not right_times:
        return None
    left_sorted = [_as_utc_naive(value) for value in left_times]
    right_sorted = [_as_utc_naive(value) for value in right_times]
    best_seconds = float("inf")
    left_index = 0
    right_index = 0
    while left_index < len(left_sorted) and right_index < len(right_sorted):
        delta = abs((left_sorted[left_index] - right_sorted[right_index]).total_seconds())
        if delta < best_seconds:
            best_seconds = delta
        if left_sorted[left_index] <= right_sorted[right_index]:
            left_index += 1
        else:
            right_index += 1
    if best_seconds == float("inf"):
        return None
    return best_seconds / 3600.0

def _minimum_date_gap_days(left_times: Sequence[datetime], right_times: Sequence[datetime]) -> int | None:
    if not left_times or not right_times:
        return None
    left_dates = sorted({_as_utc_naive(value).date() for value in left_times})
    right_dates = sorted({_as_utc_naive(value).date() for value in right_times})
    best_days: int | None = None
    left_index = 0
    right_index = 0
    while left_index < len(left_dates) and right_index < len(right_dates):
        delta = abs((left_dates[left_index] - right_dates[right_index]).days)
        best_days = delta if best_days is None else min(best_days, delta)
        if left_dates[left_index] <= right_dates[right_index]:
            left_index += 1
        else:
            right_index += 1
    return best_days

def _document_temporal_score(left: _PreparedDocument, right: _PreparedDocument) -> float:
    gap_hours = _minimum_datetime_gap(left.message_sent_times, right.message_sent_times)
    if gap_hours is None:
        return 0.0
    if gap_hours <= (5 / 60):
        return 1.0
    if gap_hours <= 6:
        return 0.7
    if gap_hours <= 12:
        return 0.5
    days_apart = _minimum_date_gap_days(left.message_sent_times, right.message_sent_times)
    if days_apart == 0:
        return 0.3
    return 0.0

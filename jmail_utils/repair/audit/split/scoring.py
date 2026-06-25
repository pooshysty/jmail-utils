"""Evidence scoring helpers for split-boundary candidates."""

from __future__ import annotations

import re
from typing import Sequence

_BOILERPLATE_RE = re.compile(
    r"\b(confidentiality notice|privileged and confidential|unsubscribe|terms of use|privacy policy)\b",
    re.IGNORECASE,
)


def _score_reasons(reasons: Sequence[str]) -> float:
    reason_set = set(reasons)
    score = 0.0
    if "explicit_forward_marker" in reason_set or "explicit_original_message_marker" in reason_set:
        score += 2.0
    if "compact_header_block" in reason_set:
        score += 2.7
    if "gmail_on_wrote_marker" in reason_set:
        score += 1.35
    if "redacted_sender_on_wrote_marker" in reason_set:
        score += 1.05
    if "line_continued_on_wrote_marker" in reason_set:
        score += 0.35
    if "inline_ocr_on_wrote_marker" in reason_set:
        score += 0.5
    if "multiple_gmail_on_wrote_markers" in reason_set:
        score += 1.45
    if "parsed_nested_from" in reason_set:
        score += 0.55
    if "parsed_nested_date" in reason_set:
        score += 0.65
    if "nested_message_id_header" in reason_set:
        score += 1.4
    if "multiple_header_blocks" in reason_set:
        score += 0.55
    if "multiple_mobile_signatures" in reason_set:
        score += 0.35
    return score


def _severity_from_score(score: float) -> str:
    if score >= 6.2:
        return "high"
    if score >= 2.65:
        return "medium"
    return "low"


def _append_reason(reasons: list[str], reason: str) -> None:
    if reason not in reasons:
        reasons.append(reason)


def _candidate_span_is_short(line_start_zero_based: int, line_end_zero_based: int) -> bool:
    return (line_end_zero_based - line_start_zero_based + 1) <= 1


def _looks_like_boilerplate(text: str) -> bool:
    return bool(_BOILERPLATE_RE.search(text or ""))


__all__ = []

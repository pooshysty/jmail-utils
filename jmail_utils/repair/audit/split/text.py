"""Text normalization, overlap, and snippet helpers for split-audit rows."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import re
from typing import Sequence

from jmail_utils.normalize.body import normalize_body, normalize_body_with_quote_markers, split_body_views
from jmail_utils.normalize.similarity import containment_offset, content_overlap

_WHITESPACE_RE = re.compile(r"\s+")
_LOW_TRUST_CONTACT_MARKER_RE = re.compile(r"\b(?:tel|telephone|phone|fax|cell|cel|mobile|mob|direct)\b", re.IGNORECASE)
_LOW_TRUST_ADDRESS_MARKER_RE = re.compile(
    r"\b(?:avenue|ave|street|st|road|rd|drive|dr|boulevard|blvd|lane|ln|suite|ste|floor|fl|plaza|way|place|pl|court|ct|terrace|ter|building|bldg|room|apt|apartment|parkway|pkwy|po box)\b",
    re.IGNORECASE,
)
_LOW_TRUST_ORG_MARKER_RE = re.compile(
    r"\b(?:inc|llc|llp|ltd|corp|corporation|company|co|associates|group|partners|holdings|capital|management|consulting|foundation|office|enterprises|pllc)\b",
    re.IGNORECASE,
)
_LOW_TRUST_POSTAL_MARKER_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
_LOW_TRUST_CONFIDENTIALITY_MARKERS = (
    "information contained in this communication is confidential",
    "attorney client privileged",
    "unauthorized use",
)
_LOW_TRUST_LARRY_SCHEDULING_MARKERS = (
    "please direct all scheduling inquiries to my office",
    "follow me on twitter",
)


def normalize_body_newlines(body: str | None) -> str:
    return (body or "").replace("\r\n", "\n").replace("\r", "\n")

def _body_view_counts(body: str | None) -> tuple[int, int, float]:
    views = split_body_views(normalize_body_with_quote_markers(body or ""))
    lead_count = len(views.lead_in_tokens)
    quoted_count = len(views.quoted_tokens)
    ratio = quoted_count / max(lead_count, 1)
    return lead_count, quoted_count, round(ratio, 3)

def _normalized_token_count(text: str | None) -> int:
    return len(normalize_body(text).split())


def _normalized_visible_length(text: str | None) -> int:
    return len(_normalized_for_overlap(normalize_body(text)))


def _candidate_body_overlap(candidate_payload: str | None, existing_body: str | None) -> float:
    if not candidate_payload or not existing_body:
        return 0.0
    if _normalized_visible_length(candidate_payload) < 40 or _normalized_visible_length(existing_body) < 40:
        return 0.0
    return round(content_overlap(candidate_payload, existing_body), 3)


def _candidate_payload_contained(candidate_payload: str | None, existing_body: str | None) -> bool:
    if not candidate_payload or not existing_body:
        return False
    left = normalize_body(candidate_payload)
    right = normalize_body(existing_body)
    if len(left) < 80 or len(right) < 80:
        return False
    return containment_offset(left, right, min_chars=80) is not None

def _candidate_short_payload_exact_match(candidate_payload: str | None, existing_body: str | None) -> bool:
    if not candidate_payload or not existing_body:
        return False
    left = normalize_body(candidate_payload)
    right = normalize_body(existing_body)
    if left != right:
        return False
    return len(left) >= 35 and len(left.split()) >= 5

def _low_trust_candidate_context_reason(text: str | None) -> str:
    normalized = _normalized_for_overlap(text)
    if not normalized:
        return ""

    if (
        _LOW_TRUST_LARRY_SCHEDULING_MARKERS[0] in normalized
        and (
            _LOW_TRUST_LARRY_SCHEDULING_MARKERS[1] in normalized
            or "larrysummers.com" in normalized
            or "lawrencesummers.com" in normalized
        )
    ):
        return "scheduling_footer"

    if (
        _LOW_TRUST_CONFIDENTIALITY_MARKERS[0] in normalized
        and (
            _LOW_TRUST_CONFIDENTIALITY_MARKERS[1] in normalized
            or _LOW_TRUST_CONFIDENTIALITY_MARKERS[2] in normalized
            or "all rights reserved" in normalized
            or "copyright" in normalized
        )
    ):
        return "confidentiality_disclaimer"

    token_count = len(normalized.split())
    phone_hits = len(_LOW_TRUST_CONTACT_MARKER_RE.findall(normalized))
    has_address = bool(_LOW_TRUST_ADDRESS_MARKER_RE.search(normalized) or _LOW_TRUST_POSTAL_MARKER_RE.search(normalized))
    has_org = bool(_LOW_TRUST_ORG_MARKER_RE.search(normalized))
    redaction_count = normalized.count("redaction")
    if (
        token_count <= 60
        and has_address
        and (
            phone_hits >= 2
            or (phone_hits >= 1 and has_org)
            or (has_org and redaction_count >= 1)
        )
    ):
        return "contact_block"

    return ""

def _same_instant_or_date(left: datetime, right: datetime) -> bool:
    if _datetimes_close(left, right, tolerance=timedelta(seconds=1)):
        return True
    return left.date() == right.date()


def _datetimes_close(left: datetime, right: datetime, *, tolerance: timedelta) -> bool:
    left_cmp = left.replace(tzinfo=None) if left.tzinfo is not None else left
    right_cmp = right.replace(tzinfo=None) if right.tzinfo is not None else right
    try:
        return abs(left_cmp - right_cmp) <= tolerance
    except TypeError:
        return False


def _candidate_context_text(lines: Sequence[str], line_start: int, line_end: int) -> str:
    start_index = max(line_start - 1, 0)
    end_index = min(max(line_end, line_start), len(lines))
    context_end = min(len(lines), end_index + 20)
    return "\n".join(lines[start_index:context_end])


def _message_head(body: str | None, *, max_lines: int = 30) -> str:
    lines = normalize_body_newlines(body).split("\n")
    return "\n".join(lines[:max_lines])


def _normalized_for_overlap(text: str | None) -> str:
    return _WHITESPACE_RE.sub(" ", (text or "").lower()).strip()


def _head_text_overlaps(left: str, right: str) -> bool:
    if len(left) < 80 or len(right) < 80:
        return False
    left_head = left[:220]
    right_head = right[:220]
    return left_head in right or right_head in left


def _body_fingerprint(text: str | None) -> str:
    normalized = _normalized_for_overlap(text)
    return hashlib.sha1(normalized[:2000].encode("utf-8")).hexdigest()

def _snippet(lines: Sequence[str], start_line: int, end_line: int, *, before: int, after: int) -> str:
    if not lines:
        return ""
    start_index = max(start_line - 1 - before, 0)
    end_index = min(end_line + after, len(lines))
    pieces = [line.strip() for line in lines[start_index:end_index] if line.strip()]
    return _truncate_review_text(" / ".join(pieces), max_length=1000)


def _truncate_review_text(text: str, *, max_length: int) -> str:
    if len(text) <= max_length:
        return text
    return text[: max_length - 1].rstrip() + "…"

def _single_metadata_value(value: object) -> str | int | None:
    if value in (None, ""):
        return None
    if isinstance(value, (tuple, list, set, frozenset)):
        cleaned = [item for item in value if item not in (None, "")]
        if len(cleaned) == 1:
            return str(cleaned[0])
        return None
    return value if isinstance(value, int) else str(value)

__all__ = ["normalize_body_newlines"]

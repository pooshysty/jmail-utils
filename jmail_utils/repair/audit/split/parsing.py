"""Header-field parsing helpers for split-boundary candidates."""

from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime
import re

from jmail_utils.normalize.datetime import parse_datetime

_MESSAGE_ID_VALUE_RE = re.compile(r"<([^<>\s]+@[^<>\s]+)>")
_WHITESPACE_RE = re.compile(r"\s+")
_ON_WROTE_DATE_PREFIX_RE = re.compile(
    r"^"
    r"(?P<date>"
    r"(?:(?:mon|tue|wed|thu|fri|sat|sun)\w*,?\s+)?"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*"
    r"\s+\d{1,2},?\s+\d{4},?\s*=?\s*(?:at\s+)?"
    r"\d{1,2}(?::|\s)\d{2}"
    r"(?:\s+(?:u\s+change|change|u|redaction)){0,3}"
    r"\s+(?:am|pm)"
    r")\b",
    re.IGNORECASE,
)


def _clean_field(value: object, *, max_length: int = 1000) -> str | None:
    if value is None:
        return None
    text = _WHITESPACE_RE.sub(" ", str(value)).strip()
    if max_length > 0 and len(text) > max_length:
        text = text[: max_length - 1].rstrip() + "..."
    return text or None


def _parseable_on_wrote_date_text(value: str | None) -> str:
    """Normalize redacted/OCR-damaged ``On ... wrote:`` date phrases."""

    text = _clean_field(value, max_length=240) or ""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"=\s*at\b", " at", text, flags=re.IGNORECASE)
    text = re.sub(r",?\s+at\s+", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(\d{1,2})\s+(\d{2})\s+(?:(?:u\s+change|change|u|redaction)\s+){0,3}(am|pm)\b",
        r"\1:\2 \3",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b([A-Za-z]{3,9})\s+(\d{1,2})\.\s+(\d{4})\.", r"\1 \2, \3", text)
    text = re.sub(r"(\d{1,2})\.\s+(\d{4})\.", r"\1, \2", text)
    text = re.sub(r"(\d{4})\.(?=\s+\d{1,2}:\d{2}\s*(?:AM|PM)\b)", r"\1", text, flags=re.IGNORECASE)
    return text.strip(" .,\t")


def _date_text_candidates(value: str | None) -> tuple[str, ...]:
    text = _clean_field(value, max_length=240) or ""
    if not text:
        return ()
    candidates = [text]
    normalized = _parseable_on_wrote_date_text(text)
    if normalized and normalized not in candidates:
        candidates.append(normalized)
    return tuple(candidates)


def _parse_date(value: str | None) -> datetime | None:
    am_pm_patterns = (
        "%A, %B %d, %Y %I:%M:%S %p",
        "%A, %B %d, %Y %I:%M %p",
        "%A, %B %d, %Y, %I:%M:%S %p",
        "%A, %B %d, %Y, %I:%M %p",
        "%a, %d %b %Y %I:%M:%S %p",
        "%a, %d %b %Y %I:%M %p",
        "%a, %b %d, %Y %I:%M:%S %p",
        "%a, %b %d, %Y %I:%M %p",
        "%a %b %d %Y %I:%M:%S %p",
        "%a %b %d %Y %I:%M %p",
        "%B %d, %Y %I:%M:%S %p",
        "%B %d, %Y %I:%M %p",
        "%B %d %Y %I:%M:%S %p",
        "%B %d %Y %I:%M %p",
        "%b %d, %Y %I:%M:%S %p",
        "%b %d, %Y %I:%M %p",
        "%b %d %Y %I:%M:%S %p",
        "%b %d %Y %I:%M %p",
    )
    for text in _date_text_candidates(value):
        parsed = parse_datetime(text)
        if parsed is not None:
            return parsed
        for pattern in am_pm_patterns:
            try:
                return datetime.strptime(text, pattern)
            except ValueError:
                continue
        try:
            return parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError, OverflowError):
            continue
    return None


def _extract_on_wrote_date_text(value: str) -> str:
    text = _clean_field(value, max_length=240) or ""
    if not text:
        return ""
    match = _ON_WROTE_DATE_PREFIX_RE.match(text)
    if match:
        return _parseable_on_wrote_date_text(match.group("date"))
    return _parseable_on_wrote_date_text(text)


def _extract_header_message_ids(text: str | None) -> tuple[str, ...]:
    values: set[str] = set()
    raw = str(text or "")
    for value in _MESSAGE_ID_VALUE_RE.findall(raw):
        normalized = _normalize_message_id(value)
        if normalized:
            values.add(normalized)
    for token in re.split(r"[\s,;]+", raw):
        normalized = _normalize_message_id(token)
        if normalized:
            values.add(normalized)
    return tuple(sorted(values))


def _normalize_message_id(value: str | None) -> str:
    text = str(value or "").strip().strip("<>").strip().casefold()
    if not text or "@" not in text or len(text) > 240:
        return ""
    return text


__all__ = []

"""Strong identifier extraction for merge guards.

This module owns recognition and normalization of order, tracking, reference, invoice, and reservation identifiers. It consumes subject/body text and returns comparable identifier keys. It does not decide cluster membership by itself."""

from __future__ import annotations

from collections import defaultdict
import html
import re
from typing import Sequence

_STRONG_IDENTIFIER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("order", re.compile(r"\border\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
    ("tracking", re.compile(r"\btracking\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
    ("reference", re.compile(r"\b(?:reference|ref)\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
    ("confirmation", re.compile(r"\bconfirmation\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
    ("invoice", re.compile(r"\binvoice\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
    ("reservation", re.compile(r"\b(?:reservation|booking|ticket|case|claim|request)\s*(?:number|no\.?|id|#)\s*[:#-]?\s*([a-z0-9][a-z0-9\-]{5,})", re.IGNORECASE)),
)


def _normalize_identifier_value(value: str) -> str:
    text = html.unescape(value or "").strip().strip(":;,.#()[]{}<>\"'")
    text = text.replace("—", "-").replace("–", "-")
    text = re.sub(r"\s+", "", text).lower()
    text = re.sub(r"[^a-z0-9\-]", "", text)
    if len(text) < 6:
        return ""
    if not any(char.isdigit() for char in text):
        return ""
    return text


def extract_strong_identifiers(*parts: str | None) -> frozenset[str]:
    text = "\n".join(part for part in parts if part)
    if not text:
        return frozenset()
    decoded = html.unescape(text)
    identifiers: set[str] = set()
    for kind, pattern in _STRONG_IDENTIFIER_PATTERNS:
        for match in pattern.finditer(decoded):
            value = _normalize_identifier_value(match.group(1))
            if value:
                identifiers.add(f"{kind}:{value}")
    return frozenset(identifiers)


def _group_strong_identifiers(identifiers: frozenset[str]) -> dict[str, frozenset[str]]:
    grouped: dict[str, set[str]] = defaultdict(set)
    for identifier in identifiers:
        kind, _, value = identifier.partition(":")
        if kind and value:
            grouped[kind].add(value)
    return {kind: frozenset(values) for kind, values in grouped.items()}


def _has_conflicting_strong_identifiers(left: frozenset[str], right: frozenset[str]) -> bool:
    if not left or not right:
        return False
    if left & right:
        return False
    left_grouped = _group_strong_identifiers(left)
    right_grouped = _group_strong_identifiers(right)
    for kind in left_grouped.keys() & right_grouped.keys():
        if left_grouped[kind] and right_grouped[kind] and left_grouped[kind].isdisjoint(right_grouped[kind]):
            return True
    return False
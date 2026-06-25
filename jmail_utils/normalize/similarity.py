"""Small text-similarity helpers.

This module owns token overlap, containment, and short-body subset checks used by clustering. It consumes normalized tokens or strings. It does not choose merge policies."""

from __future__ import annotations

import re
from typing import Sequence

from rapidfuzz import fuzz

from jmail_utils.normalize.body import normalize_body, normalized_body_shingles


def token_overlap(left_tokens: Sequence[str], right_tokens: Sequence[str]) -> float:
    left_set = frozenset(left_tokens)
    right_set = frozenset(right_tokens)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / min(len(left_set), len(right_set))

def short_token_subset(left_tokens: Sequence[str], right_tokens: Sequence[str], max_tokens: int) -> bool:
    left_tuple = tuple(left_tokens)
    right_tuple = tuple(right_tokens)
    if not left_tuple or not right_tuple:
        return False
    smaller, larger = (left_tuple, right_tuple) if len(left_tuple) <= len(right_tuple) else (right_tuple, left_tuple)
    if len(smaller) > max_tokens:
        return False
    return frozenset(smaller).issubset(frozenset(larger))

def containment_offset(left_text: str, right_text: str, min_chars: int) -> int | None:
    left_clean = re.sub(r"\s+", " ", left_text).strip()
    right_clean = re.sub(r"\s+", " ", right_text).strip()
    if not left_clean or not right_clean:
        return None
    shorter, longer = (left_clean, right_clean) if len(left_clean) <= len(right_clean) else (right_clean, left_clean)
    if len(shorter) < max(1, min_chars):
        return None
    index = longer.find(shorter)
    return index if index >= 0 else None

def content_overlap(left: str | None, right: str | None, *, n: int = 3) -> float:
    """Overlap coefficient for normalized body shingles.

    The overlap is scaled by the smaller shingle set so that quoted or superseding thread
    documents still compare strongly to the shorter source email they contain.
    """

    left_text = normalize_body(left)
    right_text = normalize_body(right)
    left_shingles = normalized_body_shingles(left_text, n=n)
    right_shingles = normalized_body_shingles(right_text, n=n)
    if left_shingles and right_shingles:
        return len(left_shingles & right_shingles) / min(len(left_shingles), len(right_shingles))

    if not left_text or not right_text:
        return 0.0
    return fuzz.partial_ratio(left_text, right_text) / 100.0

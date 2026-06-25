"""Subject-line normalization.

This module owns removal of reply/forward prefixes and subject punctuation cleanup. It consumes raw subject text and returns normalized subjects. It does not compare messages directly."""

from __future__ import annotations

from functools import lru_cache
import html
import re

from jmail_utils.normalize.constants import _REDACTION_TOKEN, _REDaction_PATTERN


_RE_PREFIX_PATTERN = re.compile(r"^(?:(?:re|fw|fwd)\s*:\s*)+", re.IGNORECASE)

@lru_cache(maxsize=200000)
def normalize_subject(value: str | None) -> str:
    """Normalize a subject line for duplicate/thread comparisons."""

    if not value:
        return ""
    text = html.unescape(value).lower().strip()
    text = _REDaction_PATTERN.sub(f" {_REDACTION_TOKEN} ", text)
    text = text.replace("=", "")
    text = _RE_PREFIX_PATTERN.sub("", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text in {"no subject", "subject"}:
        return ""
    return text

def subject_overlap(left: str | None, right: str | None) -> bool:
    return bool(normalize_subject(left) and normalize_subject(left) == normalize_subject(right))

"""Contact and sender normalization helpers.

This module owns email/name canonicalization and sender alias application. It consumes raw contact strings and alias maps. It does not group participants or read entity tables."""

from __future__ import annotations

from functools import lru_cache
import html
import re
from typing import Mapping

from jmail_utils.normalize.constants import _REDACTION_TOKEN, _REDaction_PATTERN


_EMAIL_PATTERN = re.compile(r"([a-z0-9._%+\-=®]+@[a-z0-9.-]+)", re.IGNORECASE)

DEFAULT_EMAIL_ALIASES: dict[str, str] = {
    "jeeyacation@gmail.com": "jeevacation@gmail.com",
    "leevacation@gmail.com": "jeevacation@gmail.com",
    "jecvacation@gmail.com": "jeevacation@gmail.com",
    "jcevacation@gmail.com": "jeevacation@gmail.com",
    "ieevacation@gmail.com": "jeevacation@gmail.com",
    "sieevacation@gmail.com": "jeevacation@gmail.com",
    "jeevacation@gmailcom": "jeevacation@gmail.com",
    "jeevacation®gmail.com": "jeevacation@gmail.com",
    "jeevacation@gmail.co": "jeevacation@gmail.com",
    "jeevacation@gmail.con": "jeevacation@gmail.com",
    "jeevacation@gmail.corn": "jeevacation@gmail.com",
    "jeevacation@gmai1.com": "jeevacation@gmail.com",
    "jeevac=tion@gmail.com": "jeevacation@gmail.com",
    "jeevaction@gmail.com": "jeevacation@gmail.com",
}

DEFAULT_SENDER_ALIASES: dict[str, str] = {
    "je vacation": "jeffrey epstein",
    "je vacation ": "jeffrey epstein",
    "jeevacation": "jeffrey epstein",
    "je mail": "jeffrey epstein",
    "je jail": "jeffrey epstein",
}

_NAME_KEY_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")

_NAME_KEY_ANGLE_BLOCK_PATTERN = re.compile(r"<[^>]*$|^[^<]*>")

_NAME_KEY_PAREN_BLOCK_PATTERN = re.compile(r"\([^)]*\)")

_NAME_KEY_NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9█ ]+")

_NAME_KEY_WHITESPACE_PATTERN = re.compile(r"\s+")

_NAME_KEY_NOISE_VALUES = frozenset({"", "unknown", "redaction"})

_NAME_KEY_TRAILING_NOISE_TOKENS = frozenset({"com", "org", "net", "gov", "edu", "mailto"})

def normalize_name_key(value: str | None) -> str:
    """Normalize a raw participant string into a contact-search/display key.

    This strips embedded mailbox fragments, tag residue, and common OCR artifacts
    while preserving the human-readable name tokens we still want to search on.
    """

    if not value:
        return ""
    text = html.unescape(value)
    text = _NAME_KEY_HTML_TAG_PATTERN.sub(" ", text)
    text = _NAME_KEY_ANGLE_BLOCK_PATTERN.sub(" ", text)
    text = _NAME_KEY_PAREN_BLOCK_PATTERN.sub(" ", text)
    text = _EMAIL_PATTERN.sub(" ", text)
    text = text.replace("=", " ")
    if "," in text:
        pieces = [piece.strip() for piece in text.split(",") if piece.strip()]
        if len(pieces) >= 2:
            text = " ".join(pieces[1:] + [pieces[0]])
    text = text.lower()
    text = _NAME_KEY_NON_ALNUM_PATTERN.sub(" ", text)
    text = _NAME_KEY_WHITESPACE_PATTERN.sub(" ", text).strip()
    if text in _NAME_KEY_NOISE_VALUES:
        return ""

    tokens = [token for token in text.split() if token]
    while tokens and (tokens[-1] in _NAME_KEY_TRAILING_NOISE_TOKENS or tokens[-1].startswith("█")):
        tokens.pop()
    if len(tokens) >= 3 and len(tokens[-1]) == 1:
        tokens = tokens[:-1]
    if len(tokens) == 3 and len(tokens[1]) == 1:
        tokens = [tokens[0], tokens[2]]
    return " ".join(tokens)

@lru_cache(maxsize=50000)
def extract_email_address(text: str | None) -> str | None:
    if not text:
        return None
    match = _EMAIL_PATTERN.search(text.lower())
    if not match:
        return None
    return canonicalize_email_address(match.group(1))

def canonicalize_email_address(
    value: str | None,
    email_aliases: Mapping[str, str] | None = None,
) -> str | None:
    """Normalize email addresses and repair a few common OCR/encoding artifacts."""

    if not value:
        return None
    email_aliases = email_aliases or DEFAULT_EMAIL_ALIASES
    text = html.unescape(value).strip().lower()
    text = text.replace(" ", "")
    text = text.replace("®", "@")
    text = text.replace("=", "")
    text = text.replace("<", "").replace(">", "")
    text = text.replace("gmai1.com", "gmail.com")
    text = text.replace("gmailcom", "gmail.com")
    text = text.replace("gmail.con", "gmail.com")
    text = text.replace("gmail.corn", "gmail.com")
    text = text.replace("@gmai1.", "@gmail.")
    text = text.replace("..", ".")
    if text in email_aliases:
        return email_aliases[text]
    return text

def canonicalize_name(
    value: str | None,
    sender_aliases: Mapping[str, str] | None = None,
) -> str:
    if not value:
        return "unknown"
    sender_aliases = sender_aliases or DEFAULT_SENDER_ALIASES
    text = html.unescape(value).lower()
    text = _REDaction_PATTERN.sub(f" {_REDACTION_TOKEN} ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("=", "")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or text in {"unknown", _REDACTION_TOKEN}:
        return "unknown"
    return sender_aliases.get(text, text)

def normalize_sender(
    value: str | None,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> str:
    """Return a canonical sender key.

    Email addresses win when present because they are more stable than OCR'd display names.
    """

    email = extract_email_address(value)
    if email:
        return canonicalize_email_address(email, email_aliases) or "unknown"
    return canonicalize_name(value, sender_aliases)

def sender_compatible(
    left: str | None,
    right: str | None,
    *,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> bool:
    """Guarded sender alignment for low-information comparisons.

    Exact sender equality is strongest. Matching canonical display names also count. Unknown senders
    are treated as neutral so that guarded low-information rules can still use them.
    """

    left_key = normalize_sender(left, email_aliases=email_aliases, sender_aliases=sender_aliases)
    right_key = normalize_sender(right, email_aliases=email_aliases, sender_aliases=sender_aliases)
    if left_key != "unknown" and left_key == right_key:
        return True
    left_name = canonicalize_name(left, sender_aliases)
    right_name = canonicalize_name(right, sender_aliases)
    if left_name != "unknown" and left_name == right_name:
        return True
    if left_key == "unknown" or right_key == "unknown" or left_name == "unknown" or right_name == "unknown":
        return True
    return False

def sender_overlap(
    left: str | None,
    right: str | None,
    *,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> bool:
    left_key = normalize_sender(left, email_aliases=email_aliases, sender_aliases=sender_aliases)
    right_key = normalize_sender(right, email_aliases=email_aliases, sender_aliases=sender_aliases)
    if left_key == "unknown" or right_key == "unknown":
        return False
    return left_key == right_key

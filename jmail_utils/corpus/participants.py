"""Participant extraction from corpus rows.

This module owns parsing sender, recipient, cc, and bcc fields into normalized
participant values for downstream maps and search. It consumes raw row metadata
and strings. It does not group contacts into entities.
"""

from __future__ import annotations

from functools import lru_cache
import json
from typing import Iterable

from jmail_utils.normalize.contacts import canonicalize_email_address, extract_email_address, normalize_name_key


@lru_cache(maxsize=200_000)
def parse_recipient_contacts(value: str | None) -> tuple[str, ...]:
    text = str(value or "").strip()
    if not text:
        return ()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"recipient payload is not valid JSON: {text[:120]!r}") from exc
    if not isinstance(payload, list):
        raise ValueError(f"recipient payload must be a JSON list, got {type(payload).__name__}: {text[:120]!r}")
    contacts: list[str] = []
    for index, item in enumerate(payload):
        if item is None:
            continue
        if not isinstance(item, str):
            raise ValueError(f"recipient payload item {index} must be a string, got {type(item).__name__}")
        contact = item.strip()
        if contact:
            contacts.append(contact)
    return tuple(contacts)


@lru_cache(maxsize=500_000)
def _participant_entry_keys(raw_contact: str | None) -> tuple[str, str]:
    text = str(raw_contact or "").strip()
    if not text:
        return "", ""
    email_key = canonicalize_email_address(extract_email_address(text)) or ""
    name_key = normalize_name_key(text)
    return name_key, email_key


def participant_term_keys(values: Iterable[str]) -> tuple[frozenset[str], frozenset[str]]:
    name_keys: set[str] = set()
    email_keys: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        name_key, email_key = _participant_entry_keys(text)
        if name_key:
            name_keys.add(name_key)
        if email_key:
            email_keys.add(email_key)
    return frozenset(name_keys), frozenset(email_keys)


def _iter_message_participants(
    sender: str | None,
    to_recipients: str | None,
    cc_recipients: str | None,
    bcc_recipients: str | None,
) -> Iterable[str]:
    if sender and str(sender).strip():
        yield str(sender)
    yield from parse_recipient_contacts(to_recipients)
    yield from parse_recipient_contacts(cc_recipients)
    yield from parse_recipient_contacts(bcc_recipients)


def row_matches_participant_terms(
    sender: str | None,
    to_recipients: str | None,
    cc_recipients: str | None,
    bcc_recipients: str | None,
    *,
    name_keys: frozenset[str],
    email_keys: frozenset[str],
) -> bool:
    if not name_keys and not email_keys:
        return True
    for raw_contact in _iter_message_participants(sender, to_recipients, cc_recipients, bcc_recipients):
        entry_name_key, entry_email_key = _participant_entry_keys(raw_contact)
        if entry_email_key and entry_email_key in email_keys:
            return True
        if entry_name_key and entry_name_key in name_keys:
            return True
    return False


__all__ = ["parse_recipient_contacts", "participant_term_keys", "row_matches_participant_terms"]

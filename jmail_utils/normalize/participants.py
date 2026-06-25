"""Participant key normalization.

This module owns extraction of comparable participant keys from metadata values. It consumes raw sender/recipient values and alias maps. It does not resolve contacts to entity groups."""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.normalize.contacts import canonicalize_name, extract_email_address, normalize_sender

_PARTICIPANT_SPLIT_PATTERN = re.compile(r"[;,]")


def iter_metadata_strings(value: Any) -> Iterable[str]:
    """Yield all string leaves from nested metadata structures."""

    if value is None:
        return
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, Mapping):
        for nested in value.values():
            yield from iter_metadata_strings(nested)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for nested in value:
            yield from iter_metadata_strings(nested)


def participant_keys_from_values(
    values: Sequence[Any],
    *,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Build stable participant keys from raw sender/recipient/metadata values."""

    candidates: set[str] = set()
    for value in values:
        for nested in iter_metadata_strings(value):
            for part in _PARTICIPANT_SPLIT_PATTERN.split(nested):
                cleaned = part.strip()
                if not cleaned:
                    continue
                normalized = normalize_sender(
                    cleaned,
                    email_aliases=email_aliases,
                    sender_aliases=sender_aliases,
                )
                if normalized != "unknown":
                    candidates.add(normalized)
                else:
                    name = canonicalize_name(cleaned, sender_aliases=sender_aliases)
                    if name != "unknown":
                        candidates.add(name)
                email = extract_email_address(cleaned)
                if email:
                    candidates.add(email)
    return tuple(sorted(candidates))

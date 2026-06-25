"""Message key extraction for recovery.

This module owns header id, participant, body, and date key extraction used by risky-singleton candidate matching. It consumes EmailMessage objects and normalized body views. It does not attach or quarantine components."""

from __future__ import annotations

import hashlib
import re
from typing import Mapping

from jmail_utils.core.models import EmailMessage
from jmail_utils.normalize.body import normalize_body_with_quote_markers, split_body_views
from jmail_utils.normalize.contacts import normalize_sender
from jmail_utils.normalize.subject import normalize_subject
from jmail_utils.repair.cluster.recovery.constants import (
    _ANGLE_MESSAGE_ID_RE,
    _IN_REPLY_TO_HEADER_RE,
    _MESSAGE_ID_HEADER_RE,
    _QUOTED_BLOCK_MIN_TOKENS,
    _REFERENCES_HEADER_RE,
    _SUBSTANTIAL_BODY_MIN_TOKENS,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.recovery.models import _KeyBundle


def _stable_hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8", errors="ignore")).hexdigest()


def _normalized_day(value) -> str:
    if value is None:
        return ""
    if getattr(value, "tzinfo", None) is not None:
        value = value.astimezone().replace(tzinfo=None)
    return value.date().isoformat()

def _normalize_message_id(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip().strip("<>").strip().casefold()
    if not text or "@" not in text:
        return ""
    return text

def _extract_header_message_ids(text: str, pattern: re.Pattern[str]) -> tuple[str, ...]:
    values: set[str] = set()
    for match in pattern.finditer(text or ""):
        header_value = match.group(1) or ""
        angle_ids = _ANGLE_MESSAGE_ID_RE.findall(header_value)
        if angle_ids:
            for value in angle_ids:
                normalized = _normalize_message_id(value)
                if normalized:
                    values.add(normalized)
            continue
        candidate = _normalize_message_id(header_value.split()[0] if header_value.split() else header_value)
        if candidate:
            values.add(candidate)
    return tuple(sorted(values))

def _message_key_bundle(message: EmailMessage, config: MergeConfig) -> _KeyBundle:
    raw_text = "\n".join(part for part in (message.subject or "", message.body or "") if part)

    body_views = split_body_views(normalize_body_with_quote_markers(message.body or ""))
    primary: dict[str, tuple[str, ...]] = {}
    supporting: dict[str, tuple[str, ...]] = {}

    message_ids = _extract_header_message_ids(raw_text, _MESSAGE_ID_HEADER_RE)
    if message_ids:
        primary["message_id"] = tuple(f"message_id:{value}" for value in message_ids)
        supporting["reply_anchor"] = tuple(f"reply_anchor:{value}" for value in message_ids)

    body_hash = ""
    if body_views.token_count >= _SUBSTANTIAL_BODY_MIN_TOKENS and body_views.full_text:
        body_hash = _stable_hash(body_views.full_text)
        primary["body_hash"] = (f"body_hash:{body_hash}",)

    if len(body_views.quoted_tokens) >= _QUOTED_BLOCK_MIN_TOKENS and body_views.quoted_text:
        primary["quoted_hash"] = (f"quoted_hash:{_stable_hash(body_views.quoted_text)}",)

    sender_key = normalize_sender(
        message.sender,
        email_aliases=config.email_aliases,
        sender_aliases=config.sender_aliases,
    )
    sent_day = _normalized_day(message.sent_at)
    if body_hash and sender_key and sender_key != "unknown" and sent_day:
        primary["sender_day_body"] = (f"sender_day_body:{sender_key}:{sent_day}:{body_hash}",)

    reply_anchor_values: set[str] = set(supporting.get("reply_anchor", ()))
    for value in _extract_header_message_ids(raw_text, _IN_REPLY_TO_HEADER_RE):
        reply_anchor_values.add(f"reply_anchor:{value}")
    for value in _extract_header_message_ids(raw_text, _REFERENCES_HEADER_RE):
        reply_anchor_values.add(f"reply_anchor:{value}")
    if reply_anchor_values:
        supporting["reply_anchor"] = tuple(sorted(reply_anchor_values))

    return _KeyBundle(primary_by_type=primary, supporting_by_type=supporting)

def _index_add(index: dict[str, object], key: str, cluster_id: str) -> None:
    existing = index.get(key)
    if existing is None:
        index[key] = cluster_id
        return
    if isinstance(existing, str):
        if existing != cluster_id:
            index[key] = {existing, cluster_id}
        return
    existing.add(cluster_id)

def _index_get(index: Mapping[str, object], key: str) -> tuple[str, ...]:
    existing = index.get(key)
    if existing is None:
        return ()
    if isinstance(existing, str):
        return (existing,)
    return tuple(sorted(existing))

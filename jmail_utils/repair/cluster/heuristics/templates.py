"""Template-family safeguards for generated emails.

This module owns detection and anchor extraction for auto-reply, delivery, shipping, and travel templates plus generic-subject guards. It consumes prepared messages/documents. It does not build clusters or fetch corpus rows."""

from __future__ import annotations

from collections import Counter
import re
from typing import Sequence

from jmail_utils.normalize.contacts import canonicalize_email_address, canonicalize_name
from jmail_utils.normalize.subject import normalize_subject
from jmail_utils.repair.cluster.heuristics.constants import (
    _NON_DISTINCTIVE_TEMPLATE_EMAILS,
    _TEMPLATE_AUTOREPLY_BODY_MARKERS,
    _TEMPLATE_AUTOREPLY_SUBJECT_MARKERS,
    _TEMPLATE_DELIVERY_BODY_MARKERS,
    _TEMPLATE_DELIVERY_SUBJECT_PREFIXES,
    _TEMPLATE_SHIPPING_BODY_MARKERS,
    _TEMPLATE_SHIPPING_SUBJECT_PREFIXES,
    _TEMPLATE_TRAVEL_BODY_MARKERS,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig, _PreparedDocument, _PreparedMessage


def template_families_for_prepared_message(prepared: _PreparedMessage) -> frozenset[str]:
    subject = prepared.normalized_subject
    raw_text = f"{prepared.message.subject or ''}\n{prepared.message.body or ''}".casefold()
    families: set[str] = set()

    if (
        any(marker in subject for marker in _TEMPLATE_AUTOREPLY_SUBJECT_MARKERS)
        or any(marker in raw_text for marker in _TEMPLATE_AUTOREPLY_BODY_MARKERS)
    ):
        families.add("auto_reply")

    if (
        any(subject.startswith(prefix) for prefix in _TEMPLATE_DELIVERY_SUBJECT_PREFIXES)
        or any(marker in raw_text for marker in _TEMPLATE_DELIVERY_BODY_MARKERS)
    ):
        families.add("delivery_status")

    shipping_hits = sum(marker in raw_text for marker in _TEMPLATE_SHIPPING_BODY_MARKERS)
    if any(subject.startswith(prefix) for prefix in _TEMPLATE_SHIPPING_SUBJECT_PREFIXES) or shipping_hits >= 2:
        families.add("shipping_notification")

    travel_hits = sum(marker in raw_text for marker in _TEMPLATE_TRAVEL_BODY_MARKERS)
    if travel_hits >= 2:
        families.add("travel_itinerary")

    return frozenset(families)

def _auto_reply_subject_tail(subject: str) -> str:
    if not subject or not any(marker in subject for marker in _TEMPLATE_AUTOREPLY_SUBJECT_MARKERS):
        return ""
    match = re.search(r"\b(?:re|fw|fwd)\b\s+(.*)$", subject)
    return match.group(1).strip() if match else ""

def template_anchor_values_for_prepared_message(
    prepared: _PreparedMessage,
    families: frozenset[str],
) -> frozenset[str]:
    if not families:
        return frozenset()

    raw_body = prepared.message.body or ""
    raw_subject = prepared.message.subject or ""
    raw_text = f"{raw_subject}\n{raw_body}"
    anchors: set[str] = set()

    if "auto_reply" in families:
        subject_tail = _auto_reply_subject_tail(prepared.normalized_subject)
        if subject_tail:
            anchors.add(f"auto_reply_subject_tail:{subject_tail}")

    if "delivery_status" in families:
        for candidate_email in re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+", raw_text):
            normalized_email = canonicalize_email_address(candidate_email)
            if normalized_email and normalized_email not in _NON_DISTINCTIVE_TEMPLATE_EMAILS:
                anchors.add(f"delivery_email:{normalized_email}")
        for match in re.finditer(r"(?im)^subject:\s*(.+)$", raw_text):
            original_subject = normalize_subject(match.group(1))
            if original_subject and not original_subject.startswith("delivery status notification"):
                anchors.add(f"delivery_subject:{original_subject}")
        for match in re.finditer(r"(?im)^message-id:\s*<?([^>\s]+)>?", raw_text):
            message_id = match.group(1).strip().casefold()
            if message_id:
                anchors.add(f"delivery_message_id:{message_id}")

    if "shipping_notification" in families or "travel_itinerary" in families:
        label_patterns = (
            (r"order\s+number", "transaction_order"),
            (r"carrier\s+tracking\s+number", "transaction_tracking"),
            (r"delivery\s+reference\s+number", "transaction_delivery_ref"),
            (r"record\s+locator", "transaction_locator"),
        )
        for label_pattern, prefix in label_patterns:
            for match in re.finditer(
                rf"(?is)\b{label_pattern}\b\s*:?\s*([A-Z0-9\-]{{4,40}})",
                raw_text,
            ):
                value = match.group(1).strip().upper()
                if value:
                    anchors.add(f"{prefix}:{value}")
        for match in re.finditer(r"(?is)\bship\s+to\b\s*:?\s*([^|\n\r]{2,80})", raw_text):
            ship_to_value = match.group(1).strip()
            ship_to_name = canonicalize_name(ship_to_value.split(",", 1)[0])
            if ship_to_name and ship_to_name != "unknown":
                anchors.add(f"transaction_ship_to:{ship_to_name}")

    return frozenset(anchors)

def template_pair_support(
    left: _PreparedDocument,
    right: _PreparedDocument,
    *,
    document_overlap: float,
    temporal_score: float,
    subject_overlap: bool,
    sender_overlap: bool,
    config: MergeConfig,
) -> bool:
    if not config.guard_template_families:
        return True

    shared_families = left.template_families & right.template_families
    if not shared_families:
        return True

    shared_anchors = left.template_anchor_values & right.template_anchor_values
    shared_template_subjects = left.template_subjects & right.template_subjects

    for family in shared_families:
        if family == "auto_reply":
            if shared_template_subjects or shared_anchors:
                return True
            continue
        if family == "delivery_status":
            if shared_anchors:
                return True
            continue
        if family == "shipping_notification":
            if shared_anchors:
                return True
            if document_overlap >= config.template_exact_duplicate_overlap and temporal_score >= 0.5:
                return True
            continue
        if family == "travel_itinerary":
            if shared_anchors:
                return True
            if document_overlap >= config.template_exact_duplicate_overlap and temporal_score >= 0.5:
                return True
            if (
                len(left.messages) > 1
                and len(right.messages) > 1
                and document_overlap >= config.medium_document_overlap
                and temporal_score >= 0.5
                and (subject_overlap or sender_overlap)
            ):
                return True
            continue
        # Unknown families default to permissive
        return True

    return False

def generic_subjects_for_prepared_documents(
    prepared_documents: Sequence[_PreparedDocument],
    config: MergeConfig,
) -> frozenset[str]:
    subject_counts: Counter[str] = Counter()
    sender_diversity: dict[str, set[str]] = {}
    for prepared in prepared_documents:
        subject = prepared.primary_subject
        if not subject:
            continue
        if len(subject.split()) > config.generic_subject_max_token_count:
            continue
        subject_counts[subject] += 1
        keys = set(prepared.normalized_senders) | set(prepared.normalized_sender_names)
        if keys:
            sender_diversity.setdefault(subject, set()).update(keys)
    return frozenset(
        subject
        for subject, count in subject_counts.items()
        if count >= config.generic_subject_doc_frequency_threshold
        and len(sender_diversity.get(subject, set())) >= config.generic_subject_sender_diversity_threshold
    )

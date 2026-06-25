"""Preparation of hydrated emails for clustering.

This module owns normalization, body views, subject/sender keys, strong identifiers, template anchors, and date candidates for documents and messages. It consumes EmailDocument/EmailMessage objects and MergeConfig. It does not decide whether two documents merge."""

from __future__ import annotations

from collections import Counter
from typing import Any, Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.body import (
    BodyViews,
    normalize_body_with_quote_markers,
    normalized_body_shingles,
    normalized_body_tokens,
    split_body_views,
)
from jmail_utils.normalize.contacts import canonicalize_name, normalize_sender
from jmail_utils.normalize.participants import participant_keys_from_values
from jmail_utils.normalize.subject import normalize_subject
from jmail_utils.repair.cluster.heuristics.constants import (
    _DEGENERATE_HEAD_PHRASES,
    _LAYOUT_HEAD_TOKENS,
    _PARTICIPANT_METADATA_KEYS,
)
from jmail_utils.repair.cluster.heuristics.identifiers import extract_strong_identifiers
from jmail_utils.repair.cluster.heuristics.models import MergeConfig, _PreparedDocument, _PreparedMessage
from jmail_utils.repair.cluster.heuristics.temporal import _as_utc_naive, _sort_datetime_key
from jmail_utils.repair.cluster.heuristics.templates import (
    template_anchor_values_for_prepared_message,
    template_families_for_prepared_message,
)


def _truthy_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "t"}

def _is_promotional_document(document: EmailDocument) -> bool:
    if _truthy_flag(document.metadata.get("is_promotional")):
        return True
    return any(_truthy_flag(message.metadata.get("is_promotional")) for message in document.messages)

def _is_exploded_source_bucket_document(document: EmailDocument) -> bool:
    return _truthy_flag(document.metadata.get("exploded_source_document"))

def _subject_anchor_support(subject: str, candidates: Sequence[str]) -> int:
    subject_tokens = frozenset(subject.split())
    support = 0
    for candidate in candidates:
        if candidate == subject:
            continue
        candidate_tokens = frozenset(candidate.split())
        if subject in candidate or candidate in subject:
            support += 1
            continue
        if subject_tokens and candidate_tokens and (subject_tokens <= candidate_tokens or candidate_tokens <= subject_tokens):
            support += 1
    return support

def _primary_subject_from_messages(prepared_messages: Sequence[_PreparedMessage]) -> str:
    ordered_subjects = [prepared.normalized_subject for prepared in prepared_messages if prepared.normalized_subject]
    if not ordered_subjects:
        return ""
    counts = Counter(ordered_subjects)
    candidates = tuple(dict.fromkeys(ordered_subjects))
    order = {subject: index for index, subject in enumerate(candidates)}
    return min(
        counts,
        key=lambda subject: (
            -counts[subject],
            -_subject_anchor_support(subject, candidates),
            len(subject.split()),
            len(subject),
            order[subject],
            subject,
        ),
    )

def _is_wrapper_like_document(prepared: _PreparedDocument, config: MergeConfig) -> bool:
    return (
        len(prepared.messages) >= config.wrapper_subject_suppression_row_threshold
        or len(prepared.normalized_subjects) >= config.wrapper_subject_suppression_subject_threshold
        or len(prepared.candidate_dates) >= config.wrapper_subject_suppression_date_threshold
    )

def _is_degenerate_body_head_signature(signature: str, config: MergeConfig) -> bool:
    if not signature or not config.suppress_degenerate_body_head:
        return False
    tokens = tuple(token for token in signature.split() if token)
    if not tokens:
        return True
    if any(phrase in signature for phrase in _DEGENERATE_HEAD_PHRASES):
        return True
    if tokens.count("zwnj") >= max(1, len(tokens) // 3):
        return True
    if len(tokens) >= 4 and len(set(tokens)) <= 2:
        return True
    layout_hits = sum(token in _LAYOUT_HEAD_TOKENS for token in tokens)
    if layout_hits >= max(3, len(tokens) - 1):
        return True
    return False

def _participant_keys_from_document(document: EmailDocument, config: MergeConfig) -> frozenset[str]:
    values: list[Any] = []
    for key in _PARTICIPANT_METADATA_KEYS:
        values.append(document.metadata.get(key))
    for message in document.messages:
        values.append(message.sender)
        for key in _PARTICIPANT_METADATA_KEYS:
            values.append(message.metadata.get(key))
    return frozenset(
        participant_keys_from_values(
            values,
            email_aliases=config.email_aliases,
            sender_aliases=config.sender_aliases,
        )
    )


def _canonical_current_body(body_views: BodyViews) -> str:
    if body_views.lead_in_text:
        return body_views.lead_in_text
    return body_views.full_text


def prepare_message(message: EmailMessage, config: MergeConfig) -> _PreparedMessage:
    normalized_body_with_markers = normalize_body_with_quote_markers(message.body)
    body_views = split_body_views(
        normalized_body_with_markers,
        short_body_token_limit=config.short_body_token_limit,
        very_short_body_token_limit=config.very_short_body_token_limit,
    )
    canonical_body = _canonical_current_body(body_views)
    canonical_tokens = normalized_body_tokens(canonical_body)
    canonical_token_set = frozenset(canonical_tokens)
    canonical_shingles = normalized_body_shingles(canonical_body)
    return _PreparedMessage(
        message=message,
        normalized_body=canonical_body,
        normalized_subject=normalize_subject(message.subject),
        normalized_sender=normalize_sender(
            message.sender,
            email_aliases=config.email_aliases,
            sender_aliases=config.sender_aliases,
        ),
        normalized_sender_name=canonicalize_name(message.sender, sender_aliases=config.sender_aliases),
        body_views=body_views,
        token_set=canonical_token_set,
        token_count=len(canonical_tokens),
        is_low_information=len(canonical_tokens) <= config.short_body_token_limit,
        is_very_short=len(canonical_tokens) <= config.very_short_body_token_limit,
        shingles=canonical_shingles,
        lead_in_shingles=body_views.lead_in_shingles,
        quoted_shingles=body_views.quoted_shingles,
        strong_identifiers=extract_strong_identifiers(message.subject, message.body),
    )

def _document_body_head_signature(prepared_messages: Sequence[_PreparedMessage], config: MergeConfig) -> str:
    head_tokens: list[str] = []
    for prepared in prepared_messages:
        for token in prepared.body_views.tokens:
            head_tokens.append(token)
            if len(head_tokens) >= config.body_head_token_count:
                break
        if len(head_tokens) >= config.body_head_token_count:
            break
    if len(head_tokens) < config.body_head_min_tokens:
        return ""
    return " ".join(head_tokens[: config.body_head_token_count])

def _document_probe_signatures(prepared_messages: Sequence[_PreparedMessage], config: MergeConfig) -> tuple[str, ...]:
    ordered_tokens: list[str] = []
    for prepared in prepared_messages:
        ordered_tokens.extend(prepared.body_views.tokens)
    if len(ordered_tokens) < 3:
        return ()
    shingles = [" ".join(ordered_tokens[index : index + 3]) for index in range(len(ordered_tokens) - 2)]
    if len(shingles) <= config.body_probe_count * 2:
        return tuple(dict.fromkeys(shingles))
    probes = [
        *shingles[: config.body_probe_count],
        shingles[len(shingles) // 2],
        *shingles[-config.body_probe_count :],
    ]
    return tuple(dict.fromkeys(probes))

def prepare_document(document: EmailDocument, config: MergeConfig) -> _PreparedDocument:
    prepared_messages = tuple(prepare_message(message, config) for message in document.messages)
    normalized_subjects = frozenset(
        prepared.normalized_subject
        for prepared in prepared_messages
        if prepared.normalized_subject
    )
    normalized_senders = frozenset(
        prepared.normalized_sender
        for prepared in prepared_messages
        if prepared.normalized_sender and prepared.normalized_sender != "unknown"
    )
    normalized_sender_names = frozenset(
        prepared.normalized_sender_name
        for prepared in prepared_messages
        if prepared.normalized_sender_name and prepared.normalized_sender_name != "unknown"
    )
    if len(prepared_messages) == 1:
        # Fast path for single-message docs to reduce duplication
        normalized_body = prepared_messages[0].normalized_body
        token_set = set(prepared_messages[0].token_set)
        token_count = prepared_messages[0].token_count
        doc_shingles = prepared_messages[0].shingles
    else:
        normalized_body = "\n".join(prepared.normalized_body for prepared in prepared_messages if prepared.normalized_body)
        token_set = set()
        token_count = 0
        for prepared in prepared_messages:
            token_set.update(prepared.token_set)
            token_count += prepared.token_count
        doc_shingles = normalized_body_shingles(normalized_body)
    message_sent_times = tuple(sorted(
        (m.message.sent_at for m in prepared_messages if m.message.sent_at is not None),
        key=_sort_datetime_key,
    ))
    min_sent_at = message_sent_times[0] if message_sent_times else document.earliest_sent_at
    max_sent_at = message_sent_times[-1] if message_sent_times else document.latest_sent_at
    candidate_dates = tuple(sorted({_as_utc_naive(sent_at).date() for sent_at in message_sent_times}))
    if not candidate_dates and min_sent_at is not None:
        candidate_dates = (_as_utc_naive(min_sent_at).date(),)
    strong_identifiers: set[str] = set()
    template_families: set[str] = set()
    template_anchor_values: set[str] = set()
    template_subjects: set[str] = set()
    for prepared in prepared_messages:
        strong_identifiers.update(prepared.strong_identifiers)
        message_template_families = template_families_for_prepared_message(prepared)
        if message_template_families:
            template_families.update(message_template_families)
            template_subjects.add(prepared.normalized_subject)
            template_anchor_values.update(
                template_anchor_values_for_prepared_message(prepared, message_template_families)
            )
    return _PreparedDocument(
        document=document,
        messages=prepared_messages,
        normalized_subjects=normalized_subjects,
        informative_subjects=normalized_subjects,
        normalized_senders=normalized_senders,
        normalized_sender_names=normalized_sender_names,
        normalized_body=normalized_body,
        shingles=doc_shingles,
        token_set=frozenset(token_set),
        token_count=token_count,
        low_information_message_count=sum(1 for prepared in prepared_messages if prepared.is_low_information),
        message_sent_times=message_sent_times,
        min_sent_at=min_sent_at,
        max_sent_at=max_sent_at,
        participant_keys=_participant_keys_from_document(document, config),
        candidate_dates=candidate_dates,
        primary_subject=_primary_subject_from_messages(prepared_messages),
        body_head_signature=_document_body_head_signature(prepared_messages, config),
        body_probe_signatures=_document_probe_signatures(prepared_messages, config),
        strong_identifiers=frozenset(strong_identifiers),
        template_families=frozenset(template_families),
        template_anchor_values=frozenset(template_anchor_values),
        template_subjects=frozenset(template_subjects),
    )

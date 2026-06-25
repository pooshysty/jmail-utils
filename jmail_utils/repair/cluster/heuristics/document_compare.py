"""Prepared-document comparison helpers for clustering."""

from __future__ import annotations

from collections import Counter

from jmail_utils.core.models import EmailDocument
from jmail_utils.normalize.similarity import token_overlap

from jmail_utils.repair.cluster.heuristics.identifiers import _has_conflicting_strong_identifiers
from jmail_utils.repair.cluster.heuristics.message_compare import (
    _compare_prepared_messages,
    _content_overlap_from_shingles,
)
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig, PairFeatures, _PreparedDocument
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.heuristics.templates import template_pair_support
from jmail_utils.repair.cluster.heuristics.temporal import (
    _document_temporal_score,
    _minimum_date_gap_days,
    _minimum_datetime_gap,
    _partial_ratio,
    _should_compute_partial_ratio,
)

_FINANCIAL_THREAD_MAX_GAP_HOURS = 1.25
_FINANCIAL_THREAD_SUBJECT_TOKENS = frozenset({
    "wire",
    "wires",
    "wt",
})


def _has_financial_thread_subject_overlap(left: _PreparedDocument, right: _PreparedDocument) -> bool:
    for subject in left.informative_subjects & right.informative_subjects:
        tokens = tuple(token for token in subject.split() if token)
        informative_tokens = tuple(token for token in tokens if len(token) > 1)
        if (
            len(informative_tokens) >= 2
            and len(subject) >= 8
            and bool(_FINANCIAL_THREAD_SUBJECT_TOKENS & frozenset(tokens))
        ):
            return True
    return False


def extract_pair_features(left: _PreparedDocument, right: _PreparedDocument, config: MergeConfig) -> PairFeatures:
    document_overlap = _content_overlap_from_shingles(left.shingles, right.shingles, left.normalized_body, right.normalized_body)
    document_token_overlap = token_overlap(left.token_set, right.token_set)
    temporal_score = _document_temporal_score(left, right)
    subject_overlap = bool(left.informative_subjects & right.informative_subjects)
    sender_overlap = bool(left.normalized_senders & right.normalized_senders)
    participant_keys = left.participant_keys & right.participant_keys
    participant_overlap = bool(participant_keys)
    template_pair_supported = template_pair_support(
        left,
        right,
        document_overlap=document_overlap,
        temporal_score=temporal_score,
        subject_overlap=subject_overlap,
        sender_overlap=sender_overlap,
        config=config,
    )
    identifier_conflict = config.block_conflicting_strong_identifiers and _has_conflicting_strong_identifiers(
        left.strong_identifiers,
        right.strong_identifiers,
    )
    document_partial_ratio = 0.0
    if _should_compute_partial_ratio(
        left.normalized_body,
        right.normalized_body,
        token_overlap_score=document_token_overlap,
        sender_support=sender_overlap,
        subject_support=subject_overlap,
        temporal_score=temporal_score,
        threshold=config.ocr_token_overlap_threshold,
    ):
        document_partial_ratio = _partial_ratio(left.normalized_body, right.normalized_body)

    max_message_overlap = 0.0
    duplicate_links = 0
    thread_links = 0
    reason_counts: Counter[str] = Counter()

    for left_message in left.messages:
        for right_message in right.messages:
            comparison = _compare_prepared_messages(left_message, right_message, config)
            max_message_overlap = max(max_message_overlap, comparison.overlap)
            duplicate_links += int(comparison.is_duplicate)
            thread_links += int(comparison.is_thread_link)
            for reason in comparison.reasons:
                reason_counts[reason] += 1

    days_apart = _minimum_date_gap_days(left.message_sent_times, right.message_sent_times)
    low_information_support = reason_counts["short_subject_wrapper"] > 0
    datetime_gap_hours = _minimum_datetime_gap(left.message_sent_times, right.message_sent_times)

    return PairFeatures(
        left_doc_id=left.document.doc_id,
        right_doc_id=right.document.doc_id,
        document_overlap=document_overlap,
        document_token_overlap=document_token_overlap,
        document_partial_ratio=document_partial_ratio,
        temporal_score=temporal_score,
        days_apart=days_apart,
        datetime_gap_hours=datetime_gap_hours,
        subject_overlap=subject_overlap,
        sender_overlap=sender_overlap,
        participant_overlap=participant_overlap,
        participant_key_count=len(participant_keys),
        template_pair_supported=template_pair_supported,
        identifier_conflict=identifier_conflict,
        max_message_overlap=max_message_overlap,
        duplicate_links=duplicate_links,
        thread_links=thread_links,
        message_reason_counts=dict(reason_counts),
        low_information_support=low_information_support,
        left_token_count=left.token_count,
        right_token_count=right.token_count,
        financial_subject_overlap=_has_financial_thread_subject_overlap(left, right),
    )


def classify_pair_features(features: PairFeatures, config: MergeConfig) -> DocumentComparison:
    reason_counts = features.message_reason_counts
    substantive_documents = (
        features.left_token_count > config.short_body_token_limit
        and features.right_token_count > config.short_body_token_limit
    )

    strong_body = substantive_documents and features.template_pair_supported and (
        features.document_overlap >= config.strong_document_overlap
        and (features.days_apart is None or features.days_apart <= config.same_thread_window.days)
        and features.temporal_score > 0.0
        and not features.identifier_conflict
    )
    shared_duplicate = features.template_pair_supported and features.duplicate_links > 0 and not features.identifier_conflict and not (
        reason_counts.get("same_sender_ocr_duplicate", 0) > 0 or reason_counts.get("short_subject_wrapper", 0) > 0
    )
    same_sender_body_rescue = features.template_pair_supported and (
        features.document_overlap >= config.strong_document_overlap
        and features.document_token_overlap >= max(config.strong_document_overlap, 0.75)
        and features.sender_overlap
        and not features.subject_overlap
        and features.left_token_count > config.short_body_token_limit
        and features.right_token_count > config.short_body_token_limit
        and not features.identifier_conflict
    )
    quoted_tail = features.template_pair_supported and reason_counts.get("quoted_tail_overlap", 0) > 0 and not features.identifier_conflict and (
        features.temporal_score >= 0.5 or features.subject_overlap or features.document_overlap >= config.weak_document_overlap
    )
    ocr_rescue = features.template_pair_supported and reason_counts.get("same_sender_ocr_duplicate", 0) > 0 and not features.identifier_conflict
    short_wrapper = features.template_pair_supported and reason_counts.get("short_subject_wrapper", 0) > 0 and not features.identifier_conflict
    within_thread_window = features.days_apart is None or features.days_apart <= config.same_thread_window.days
    body_overlap_plus_metadata = features.template_pair_supported and within_thread_window and not features.identifier_conflict and (
        (features.thread_links > 0 and (features.document_overlap >= config.medium_document_overlap or features.subject_overlap or features.temporal_score >= 0.5))
        or (
            features.document_overlap >= config.medium_document_overlap
            and features.temporal_score > 0.0
            and (features.subject_overlap or features.sender_overlap or features.temporal_score >= 0.3)
        )
        or (
            features.document_overlap >= config.weak_document_overlap
            and features.subject_overlap
            and features.temporal_score > 0.0
        )
        or (
            features.document_overlap >= 0.50
            and features.sender_overlap
            and features.temporal_score >= 0.3
        )
    )
    financial_subject_temporal_thread = features.template_pair_supported and not features.identifier_conflict and (
        features.financial_subject_overlap
        and features.datetime_gap_hours is not None
        and features.datetime_gap_hours <= _FINANCIAL_THREAD_MAX_GAP_HOURS
        and features.participant_overlap
        and not (
            strong_body
            or shared_duplicate
            or same_sender_body_rescue
            or quoted_tail
            or ocr_rescue
            or short_wrapper
            or body_overlap_plus_metadata
        )
        and (
            features.participant_key_count >= 2
            or features.document_overlap >= config.weak_document_overlap
            or features.max_message_overlap >= 0.30
        )
    )

    duplicate_reasons: list[str] = []
    attachment_reasons: list[str] = []
    thread_reasons: list[str] = []
    if strong_body:
        duplicate_reasons.append("strong_body_overlap")
    if shared_duplicate:
        duplicate_reasons.append("shared_duplicate_message")
    if same_sender_body_rescue:
        duplicate_reasons.append("same_sender_body_overlap")
    if ocr_rescue:
        duplicate_reasons.append("same_sender_ocr_duplicate")
    if short_wrapper:
        attachment_reasons.append("short_subject_wrapper")
    if quoted_tail:
        thread_reasons.append("quoted_tail_overlap")
    if body_overlap_plus_metadata:
        thread_reasons.append("body_overlap_plus_metadata")
    if financial_subject_temporal_thread:
        thread_reasons.append("financial_subject_temporal_thread")

    reasons = tuple(dict.fromkeys([*duplicate_reasons, *attachment_reasons, *thread_reasons]))
    primary_reason = reasons[0] if reasons else ""
    is_related = bool(reasons)

    return DocumentComparison(
        left_doc_id=features.left_doc_id,
        right_doc_id=features.right_doc_id,
        document_overlap=features.document_overlap,
        max_message_overlap=features.max_message_overlap,
        duplicate_links=features.duplicate_links,
        thread_links=features.thread_links,
        subject_overlap=features.subject_overlap,
        sender_overlap=features.sender_overlap,
        days_apart=features.days_apart,
        is_related=is_related,
        reason=primary_reason,
        token_overlap=features.document_token_overlap,
        partial_ratio=features.document_partial_ratio,
        temporal_score=features.temporal_score,
        low_information_support=features.low_information_support,
        reasons=reasons,
        duplicate_reasons=tuple(duplicate_reasons),
        attachment_reasons=tuple(attachment_reasons),
        thread_reasons=tuple(thread_reasons),
        conflicting_strong_identifiers=features.identifier_conflict,
    )


def _compare_prepared_documents(left: _PreparedDocument, right: _PreparedDocument, config: MergeConfig) -> DocumentComparison:
    return classify_pair_features(extract_pair_features(left, right, config), config)



def compare_documents(
    left: EmailDocument,
    right: EmailDocument,
    config: MergeConfig | None = None,
) -> DocumentComparison:
    """Compare two documents and decide whether they should be clustered together."""

    config = config or MergeConfig()
    return _compare_prepared_documents(prepare_document(left, config), prepare_document(right, config), config)

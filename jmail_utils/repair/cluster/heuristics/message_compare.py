"""Prepared-message comparison helpers for clustering."""

from __future__ import annotations

from jmail_utils.core.models import EmailMessage
from jmail_utils.normalize.similarity import containment_offset, short_token_subset, token_overlap

from jmail_utils.repair.cluster.heuristics.identifiers import _has_conflicting_strong_identifiers
from jmail_utils.repair.cluster.heuristics.models import MergeConfig, MessageComparison, _PreparedMessage
from jmail_utils.repair.cluster.heuristics.prepare import prepare_message
from jmail_utils.repair.cluster.heuristics.temporal import (
    _hours_apart,
    _partial_ratio,
    _should_compute_partial_ratio,
    _temporal_score,
)

def _content_overlap_from_shingles(
    left_shingles: frozenset[str],
    right_shingles: frozenset[str],
    left_body: str,
    right_body: str,
) -> float:
    if left_shingles and right_shingles:
        return len(left_shingles & right_shingles) / min(len(left_shingles), len(right_shingles))
    return 0.0



def _sender_positive_match(left: _PreparedMessage, right: _PreparedMessage) -> bool:
    if left.normalized_sender != "unknown" and left.normalized_sender == right.normalized_sender:
        return True
    if left.normalized_sender_name != "unknown" and left.normalized_sender_name == right.normalized_sender_name:
        return True
    return False



def _sender_compatible_messages(left: _PreparedMessage, right: _PreparedMessage) -> bool:
    if _sender_positive_match(left, right):
        return True
    if (
        left.normalized_sender == "unknown"
        or right.normalized_sender == "unknown"
        or left.normalized_sender_name == "unknown"
        or right.normalized_sender_name == "unknown"
    ):
        return True
    return False



def _quoted_overlap(left: _PreparedMessage, right: _PreparedMessage) -> float:
    overlaps = [0.0]
    if left.body_views.quoted_text and right.normalized_body:
        overlaps.append(
            _content_overlap_from_shingles(
                left.quoted_shingles,
                right.shingles,
                left.body_views.quoted_text,
                right.normalized_body,
            )
        )
    if right.body_views.quoted_text and left.normalized_body:
        overlaps.append(
            _content_overlap_from_shingles(
                right.quoted_shingles,
                left.shingles,
                right.body_views.quoted_text,
                left.normalized_body,
            )
        )
    return max(overlaps)



def _starts_with_short_note(left: _PreparedMessage, right: _PreparedMessage) -> bool:
    shorter, longer = (left, right) if len(left.normalized_body) <= len(right.normalized_body) else (right, left)
    short_text = shorter.normalized_body.strip()
    long_text = longer.normalized_body.strip()
    if not short_text or not long_text:
        return False
    if len(long_text) <= len(short_text) + 4:
        return False
    return long_text.startswith(short_text)



def _message_containment_offset(left: _PreparedMessage, right: _PreparedMessage, config: MergeConfig) -> int | None:
    shorter_length = min(len(left.normalized_body), len(right.normalized_body))
    min_chars = min(config.containment_prefix_chars, max(3, shorter_length))
    return containment_offset(left.normalized_body, right.normalized_body, min_chars=min_chars)



def _ocr_duplicate_support(
    left: _PreparedMessage,
    right: _PreparedMessage,
    *,
    same_subject: bool,
    temporal_score: float,
    token_overlap_score: float,
    partial_ratio_score: float,
    config: MergeConfig,
) -> bool:
    if not _sender_positive_match(left, right):
        return False
    if temporal_score < 0.5:
        return False
    if left.normalized_subject and right.normalized_subject and not same_subject:
        return False
    min_text_length = min(len(left.normalized_body), len(right.normalized_body))
    if min_text_length < 8 and min(left.token_count, right.token_count) < 2:
        return False
    return (
        token_overlap_score >= config.ocr_token_overlap_threshold
        or partial_ratio_score >= config.ocr_partial_ratio_threshold
    )



def _short_wrapper_support(
    left: _PreparedMessage,
    right: _PreparedMessage,
    *,
    same_subject: bool,
    temporal_score: float,
    containment: int | None,
    config: MergeConfig,
) -> bool:
    shorter, longer = (left, right) if left.token_count <= right.token_count else (right, left)
    if not shorter.is_low_information:
        return False
    if not same_subject:
        return False
    if temporal_score < 0.7:
        return False
    prefix_support = _starts_with_short_note(shorter, longer)
    subset_support = short_token_subset(
        shorter.body_views.tokens,
        longer.body_views.tokens,
        max_tokens=config.short_body_token_limit,
    )
    containment_support = containment is not None and containment <= config.containment_prefix_chars
    return prefix_support or subset_support or containment_support



def _compare_prepared_messages(left: _PreparedMessage, right: _PreparedMessage, config: MergeConfig) -> MessageComparison:
    overlap = _content_overlap_from_shingles(left.shingles, right.shingles, left.normalized_body, right.normalized_body)
    token_overlap_score = token_overlap(left.token_set, right.token_set)
    same_subject = bool(left.normalized_subject and left.normalized_subject == right.normalized_subject)
    same_sender = bool(left.normalized_sender != "unknown" and left.normalized_sender == right.normalized_sender)
    sender_positive = _sender_positive_match(left, right)
    sender_compatible = _sender_compatible_messages(left, right)
    identifier_conflict = config.block_conflicting_strong_identifiers and _has_conflicting_strong_identifiers(
        left.strong_identifiers,
        right.strong_identifiers,
    )
    hours_apart = _hours_apart(left.message.sent_at, right.message.sent_at)
    temporal_score = _temporal_score(left.message.sent_at, right.message.sent_at)
    within_email_window = hours_apart is None or hours_apart <= config.same_email_window.total_seconds() / 3600.0
    within_thread_window = hours_apart is None or hours_apart <= config.same_thread_window.total_seconds() / 3600.0
    quoted_overlap = _quoted_overlap(left, right)
    containment = _message_containment_offset(left, right, config)
    partial_ratio_score = 0.0
    if _should_compute_partial_ratio(
        left.normalized_body,
        right.normalized_body,
        token_overlap_score=token_overlap_score,
        sender_support=sender_positive,
        subject_support=same_subject,
        temporal_score=temporal_score,
        threshold=config.ocr_token_overlap_threshold,
    ):
        partial_ratio_score = _partial_ratio(left.normalized_body, right.normalized_body)

    duplicate_reasons: list[str] = []
    thread_reasons: list[str] = []
    substantive_pair = not (left.is_low_information or right.is_low_information)
    exact_meaningful_short_duplicate = (
        min(left.token_count, right.token_count) >= 3
        and left.normalized_body
        and left.normalized_body == right.normalized_body
        and within_email_window
        and (same_subject or same_sender or sender_positive)
    )

    strong_duplicate = ((
        substantive_pair
        and overlap >= config.strong_message_overlap
        and within_email_window
        and (same_subject or same_sender or overlap >= 0.98)
    ) or exact_meaningful_short_duplicate) and not identifier_conflict
    if strong_duplicate:
        duplicate_reasons.append("strong_body_overlap")

    short_wrapper_duplicate = _short_wrapper_support(
        left,
        right,
        same_subject=same_subject,
        temporal_score=temporal_score,
        containment=containment,
        config=config,
    ) and within_email_window and not identifier_conflict
    if short_wrapper_duplicate:
        duplicate_reasons.append("short_subject_wrapper")

    ocr_duplicate = substantive_pair and _ocr_duplicate_support(
        left,
        right,
        same_subject=same_subject,
        temporal_score=temporal_score,
        token_overlap_score=token_overlap_score,
        partial_ratio_score=partial_ratio_score,
        config=config,
    ) and within_thread_window and not identifier_conflict
    if ocr_duplicate:
        duplicate_reasons.append("same_sender_ocr_duplicate")

    medium_overlap_thread = substantive_pair and not identifier_conflict and (
        overlap >= config.medium_message_overlap
        and within_thread_window
        and temporal_score > 0.0
        and (same_subject or same_sender or overlap >= config.strong_message_overlap)
    )
    if medium_overlap_thread:
        thread_reasons.append("body_overlap_plus_metadata")

    strong_quoted_tail_thread = quoted_overlap >= 0.95 and within_email_window and temporal_score >= 0.5
    quoted_tail_thread = (
        quoted_overlap >= max(config.medium_message_overlap, 0.70)
        and within_thread_window
        and temporal_score >= 0.5
        and (same_subject or sender_compatible or temporal_score >= 0.7 or strong_quoted_tail_thread)
        and not identifier_conflict
    )
    if quoted_tail_thread:
        thread_reasons.append("quoted_tail_overlap")

    is_duplicate = bool(duplicate_reasons)
    is_thread_link = bool(duplicate_reasons or thread_reasons)
    ordered_reasons = tuple(dict.fromkeys([*duplicate_reasons, *thread_reasons]))
    primary_reason = ordered_reasons[0] if ordered_reasons else ""
    return MessageComparison(
        overlap=overlap,
        same_subject=same_subject,
        same_sender=same_sender,
        hours_apart=hours_apart,
        is_duplicate=is_duplicate,
        is_thread_link=is_thread_link,
        token_overlap=token_overlap_score,
        partial_ratio=partial_ratio_score,
        temporal_score=temporal_score,
        sender_compatible=sender_compatible,
        quoted_overlap=quoted_overlap,
        containment_offset=containment,
        reason=primary_reason,
        reasons=ordered_reasons,
        conflicting_strong_identifiers=identifier_conflict,
    )



def compare_messages(left: EmailMessage, right: EmailMessage, config: MergeConfig | None = None) -> MessageComparison:
    config = config or MergeConfig()
    return _compare_prepared_messages(prepare_message(left, config), prepare_message(right, config), config)

"""Clustering heuristic models and config.

This module owns policy/config data classes and prepared-message/document structures shared by heuristic modules. It consumes primitive thresholds and hydrated email models. It does not run comparisons."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Mapping

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.body import BodyViews
from jmail_utils.normalize.contacts import DEFAULT_EMAIL_ALIASES, DEFAULT_SENDER_ALIASES


@dataclass(frozen=True)
class MergeConfig:
    """Configuration for duplicate and thread clustering."""

    same_email_window: timedelta = timedelta(hours=36)
    same_thread_window: timedelta = timedelta(days=7)
    strong_message_overlap: float = 0.90
    medium_message_overlap: float = 0.60
    strong_document_overlap: float = 0.80
    medium_document_overlap: float = 0.55
    weak_document_overlap: float = 0.20
    exhaustive_pair_limit: int = 64
    email_aliases: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_EMAIL_ALIASES))
    sender_aliases: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_SENDER_ALIASES))
    ocr_token_overlap_threshold: float = 0.70
    ocr_partial_ratio_threshold: float = 0.84
    short_body_token_limit: int = 5
    very_short_body_token_limit: int = 2
    short_note_attachment_hours: float = 12.0
    strong_attachment_hours: float = 1.0
    attachment_min_score: int = 5
    attachment_margin: int = 2
    containment_prefix_chars: int = 80
    participant_pair_bucket_limit: int = 6
    participant_pair_day_window: int = 1
    candidate_day_window: int = 1
    body_head_token_count: int = 6
    body_head_min_tokens: int = 4
    body_probe_count: int = 5
    use_sender_probe_buckets: bool = True
    auto_corpus_partition: bool = True
    corpus_partition_min_documents: int = 2048
    primary_subject_only: bool = True
    wrapper_subject_suppression_row_threshold: int = 6
    wrapper_subject_suppression_subject_threshold: int = 3
    wrapper_subject_suppression_date_threshold: int = 3
    suppress_promotional_subject_day: bool = True
    generic_subject_doc_frequency_threshold: int = 12
    generic_subject_sender_diversity_threshold: int = 5
    generic_subject_max_token_count: int = 3
    suppress_degenerate_body_head: bool = True
    block_conflicting_strong_identifiers: bool = True
    # Guard overly generic template-family pairs unless distinctive anchors match
    guard_template_families: bool = True
    template_exact_duplicate_overlap: float = 0.98

@dataclass(frozen=True)
class MessageComparison:
    overlap: float
    same_subject: bool
    same_sender: bool
    hours_apart: float | None
    is_duplicate: bool
    is_thread_link: bool
    token_overlap: float = 0.0
    partial_ratio: float = 0.0
    temporal_score: float = 0.0
    sender_compatible: bool = False
    quoted_overlap: float = 0.0
    containment_offset: int | None = None
    reason: str = ""
    reasons: tuple[str, ...] = ()
    conflicting_strong_identifiers: bool = False

@dataclass(frozen=True)
class DocumentComparison:
    left_doc_id: str
    right_doc_id: str
    document_overlap: float
    max_message_overlap: float
    duplicate_links: int
    thread_links: int
    subject_overlap: bool
    sender_overlap: bool
    days_apart: int | None
    is_related: bool
    reason: str
    token_overlap: float = 0.0
    partial_ratio: float = 0.0
    temporal_score: float = 0.0
    low_information_support: bool = False
    reasons: tuple[str, ...] = ()
    duplicate_reasons: tuple[str, ...] = ()
    attachment_reasons: tuple[str, ...] = ()
    thread_reasons: tuple[str, ...] = ()
    conflicting_strong_identifiers: bool = False

@dataclass(frozen=True, slots=True)
class PairFeatures:
    left_doc_id: str
    right_doc_id: str
    document_overlap: float
    document_token_overlap: float
    document_partial_ratio: float
    temporal_score: float
    days_apart: int | None
    datetime_gap_hours: float | None
    subject_overlap: bool
    sender_overlap: bool
    participant_overlap: bool
    participant_key_count: int
    template_pair_supported: bool
    identifier_conflict: bool
    max_message_overlap: float
    duplicate_links: int
    thread_links: int
    message_reason_counts: Mapping[str, int]
    low_information_support: bool
    left_token_count: int
    right_token_count: int
    financial_subject_overlap: bool

@dataclass(frozen=True)
class _PreparedMessage:
    # Keep a reference to the original message to reduce scalar duplication
    message: EmailMessage
    normalized_body: str
    normalized_subject: str
    normalized_sender: str
    normalized_sender_name: str
    body_views: BodyViews
    token_set: frozenset[str]
    token_count: int
    is_low_information: bool
    is_very_short: bool
    shingles: frozenset[str]
    lead_in_shingles: frozenset[str]
    quoted_shingles: frozenset[str]
    strong_identifiers: frozenset[str]

@dataclass(frozen=True)
class _PreparedDocument:
    document: EmailDocument
    messages: tuple[_PreparedMessage, ...]
    normalized_subjects: frozenset[str]
    informative_subjects: frozenset[str]
    normalized_senders: frozenset[str]
    normalized_sender_names: frozenset[str]
    normalized_body: str
    shingles: frozenset[str]
    token_set: frozenset[str]
    token_count: int
    low_information_message_count: int
    message_sent_times: tuple[datetime, ...]
    min_sent_at: datetime | None
    max_sent_at: datetime | None
    participant_keys: frozenset[str]
    candidate_dates: tuple[date, ...]
    primary_subject: str
    body_head_signature: str
    body_probe_signatures: tuple[str, ...]
    strong_identifiers: frozenset[str]
    # Template-family features for guarding generic pairs
    template_families: frozenset[str]
    template_anchor_values: frozenset[str]
    template_subjects: frozenset[str]

@dataclass(frozen=True)
class _ClusterProfile:
    cluster_key: str
    doc_ids: tuple[str, ...]
    normalized_subjects: frozenset[str]
    normalized_senders: frozenset[str]
    normalized_sender_names: frozenset[str]
    participant_keys: frozenset[str]
    time_min: datetime | None
    time_max: datetime | None
    message_sent_times: tuple[datetime, ...]
    has_long_content: bool
    messages: tuple[_PreparedMessage, ...]

@dataclass(frozen=True)
class ClusterPolicy:
    name: str
    union_reasons: frozenset[str]
    attach_low_information_singletons: bool = False

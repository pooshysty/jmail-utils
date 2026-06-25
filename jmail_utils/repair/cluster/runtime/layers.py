"""Typed records for reusable cluster runtime layers.

This module owns primitive record shapes and reconstruction helpers for cached
runtime layers. It does not perform sanitation, preparation, comparison, or
membership decisions.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
import json
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.sanitation import DocumentSanitationDecision
from jmail_utils.normalize.body import BodyViews
from jmail_utils.repair.cluster.heuristics.blocking import _partition_prepared_documents, iter_candidate_pairs
from jmail_utils.repair.cluster.heuristics.document_compare import classify_pair_features, extract_pair_features
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig, PairFeatures
from jmail_utils.repair.cluster.heuristics.models import _PreparedDocument, _PreparedMessage
from jmail_utils.repair.cluster.runtime.manifest import canonical_json


def _datetime_to_text(value: datetime | None) -> str:
    return "" if value is None else value.isoformat()


def _datetime_from_text(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    return datetime.fromisoformat(text)


def _date_to_text(value: date) -> str:
    return value.isoformat()


def _date_from_text(value: object) -> date:
    return date.fromisoformat(str(value))


def _json_text(value: object) -> str:
    return canonical_json(value)


def _json_loads(value: object, *, fallback: object) -> object:
    text = str(value or "").strip()
    if not text:
        return fallback
    return json.loads(text)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return int(text)


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return float(text)


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return None if text == "" else text


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _string_tuple_json(values: Iterable[object]) -> str:
    return _json_text([str(value) for value in values])


def _sorted_string_tuple_json(values: Iterable[object]) -> str:
    return _json_text(sorted(str(value) for value in values))


def _load_string_tuple(value: object) -> tuple[str, ...]:
    loaded = _json_loads(value, fallback=[])
    if not isinstance(loaded, list):
        return ()
    return tuple(str(item) for item in loaded)


def _load_string_frozenset(value: object) -> frozenset[str]:
    return frozenset(_load_string_tuple(value))


def _datetime_tuple_json(values: Iterable[datetime]) -> str:
    return _json_text([_datetime_to_text(value) for value in values])


def _load_datetime_tuple(value: object) -> tuple[datetime, ...]:
    return tuple(
        parsed
        for parsed in (_datetime_from_text(item) for item in _json_loads(value, fallback=[]))
        if parsed is not None
    )


def _date_tuple_json(values: Iterable[date]) -> str:
    return _json_text([_date_to_text(value) for value in values])


def _load_date_tuple(value: object) -> tuple[date, ...]:
    return tuple(_date_from_text(item) for item in _json_loads(value, fallback=[]))


@dataclass(frozen=True)
class SanitizedMessageRecord:
    partition_index: int
    original_doc_id: str
    sanitized_doc_id: str
    message_ordinal: int
    row_id: str | None
    message_index: int | None
    sent_at: datetime | None
    subject: str | None
    sender: str | None
    body: str
    metadata_json: str
    sanitation_label: str
    sanitation_reasons_json: str
    source_doc_id: str
    exploded_message_ordinal: int | None

    @classmethod
    def from_document_message(
        cls,
        *,
        partition_index: int,
        original_doc_id: str,
        document: EmailDocument,
        message_ordinal: int,
        message: EmailMessage,
    ) -> "SanitizedMessageRecord":
        sanitation_reasons = document.metadata.get("sanitation_reasons")
        if sanitation_reasons is None:
            sanitation_reasons = []
        return cls(
            partition_index=int(partition_index),
            original_doc_id=str(original_doc_id),
            sanitized_doc_id=document.doc_id,
            message_ordinal=int(message_ordinal),
            row_id=message.row_id,
            message_index=message.message_index,
            sent_at=message.sent_at,
            subject=message.subject,
            sender=message.sender,
            body=message.body,
            metadata_json=_json_text(
                {
                    "document": dict(document.metadata),
                    "message": dict(message.metadata),
                    "message_doc_id": message.doc_id,
                }
            ),
            sanitation_label=str(document.metadata.get("sanitation_label", "clean")),
            sanitation_reasons_json=_json_text(sanitation_reasons),
            source_doc_id=str(document.metadata.get("source_doc_id", "")),
            exploded_message_ordinal=_optional_int(document.metadata.get("exploded_message_ordinal")),
        )

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "SanitizedMessageRecord":
        return cls(
            partition_index=int(row["partition_index"]),
            original_doc_id=str(row["original_doc_id"]),
            sanitized_doc_id=str(row["sanitized_doc_id"]),
            message_ordinal=int(row["message_ordinal"]),
            row_id=_optional_str(row.get("row_id")),
            message_index=_optional_int(row.get("message_index")),
            sent_at=_datetime_from_text(row.get("sent_at")),
            subject=_optional_str(row.get("subject")),
            sender=_optional_str(row.get("sender")),
            body=str(row.get("body") or ""),
            metadata_json=str(row.get("metadata_json") or "{}"),
            sanitation_label=str(row.get("sanitation_label") or "clean"),
            sanitation_reasons_json=str(row.get("sanitation_reasons_json") or "[]"),
            source_doc_id=str(row.get("source_doc_id") or ""),
            exploded_message_ordinal=_optional_int(row.get("exploded_message_ordinal")),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "partition_index": self.partition_index,
            "original_doc_id": self.original_doc_id,
            "sanitized_doc_id": self.sanitized_doc_id,
            "message_ordinal": self.message_ordinal,
            "row_id": self.row_id or "",
            "message_index": "" if self.message_index is None else self.message_index,
            "sent_at": _datetime_to_text(self.sent_at),
            "subject": self.subject or "",
            "sender": self.sender or "",
            "body": self.body,
            "metadata_json": self.metadata_json,
            "sanitation_label": self.sanitation_label,
            "sanitation_reasons_json": self.sanitation_reasons_json,
            "source_doc_id": self.source_doc_id,
            "exploded_message_ordinal": "" if self.exploded_message_ordinal is None else self.exploded_message_ordinal,
        }


@dataclass(frozen=True)
class SanitationDecisionRecord:
    original_doc_id: str
    label: str
    reasons_json: str
    message_count: int
    distinct_year_count: int
    year_span: int
    marker_hits: int
    marker_families: int
    placeholder_date_hits: int
    synthetic_message_count: int
    repeated_body_count: int
    repeated_subject_count: int
    mixed_subject_count: int
    duplicate_body_ratio: float
    known_source_bucket_layout: bool
    notes: str
    metadata_json: str

    @classmethod
    def from_decision(cls, decision: DocumentSanitationDecision) -> "SanitationDecisionRecord":
        return cls(
            original_doc_id=decision.doc_id,
            label=decision.label,
            reasons_json=_json_text(decision.reasons),
            message_count=decision.message_count,
            distinct_year_count=decision.distinct_year_count,
            year_span=decision.year_span,
            marker_hits=decision.marker_hits,
            marker_families=decision.marker_families,
            placeholder_date_hits=decision.placeholder_date_hits,
            synthetic_message_count=decision.synthetic_message_count,
            repeated_body_count=decision.repeated_body_count,
            repeated_subject_count=decision.repeated_subject_count,
            mixed_subject_count=decision.mixed_subject_count,
            duplicate_body_ratio=decision.duplicate_body_ratio,
            known_source_bucket_layout=decision.known_source_bucket_layout,
            notes=decision.notes,
            metadata_json=_json_text(decision.metadata),
        )

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "SanitationDecisionRecord":
        return cls(
            original_doc_id=str(row["original_doc_id"]),
            label=str(row["label"]),
            reasons_json=str(row.get("reasons_json") or "[]"),
            message_count=int(row.get("message_count") or 0),
            distinct_year_count=int(row.get("distinct_year_count") or 0),
            year_span=int(row.get("year_span") or 0),
            marker_hits=int(row.get("marker_hits") or 0),
            marker_families=int(row.get("marker_families") or 0),
            placeholder_date_hits=int(row.get("placeholder_date_hits") or 0),
            synthetic_message_count=int(row.get("synthetic_message_count") or 0),
            repeated_body_count=int(row.get("repeated_body_count") or 0),
            repeated_subject_count=int(row.get("repeated_subject_count") or 0),
            mixed_subject_count=int(row.get("mixed_subject_count") or 0),
            duplicate_body_ratio=float(row.get("duplicate_body_ratio") or 0.0),
            known_source_bucket_layout=_bool_value(row.get("known_source_bucket_layout")),
            notes=str(row.get("notes") or ""),
            metadata_json=str(row.get("metadata_json") or "{}"),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "original_doc_id": self.original_doc_id,
            "label": self.label,
            "reasons_json": self.reasons_json,
            "message_count": self.message_count,
            "distinct_year_count": self.distinct_year_count,
            "year_span": self.year_span,
            "marker_hits": self.marker_hits,
            "marker_families": self.marker_families,
            "placeholder_date_hits": self.placeholder_date_hits,
            "synthetic_message_count": self.synthetic_message_count,
            "repeated_body_count": self.repeated_body_count,
            "repeated_subject_count": self.repeated_subject_count,
            "mixed_subject_count": self.mixed_subject_count,
            "duplicate_body_ratio": self.duplicate_body_ratio,
            "known_source_bucket_layout": self.known_source_bucket_layout,
            "notes": self.notes,
            "metadata_json": self.metadata_json,
        }

    def to_decision(self) -> DocumentSanitationDecision:
        return DocumentSanitationDecision(
            doc_id=self.original_doc_id,
            label=self.label,
            reasons=tuple(str(value) for value in _json_loads(self.reasons_json, fallback=[])),
            message_count=self.message_count,
            distinct_year_count=self.distinct_year_count,
            year_span=self.year_span,
            marker_hits=self.marker_hits,
            marker_families=self.marker_families,
            placeholder_date_hits=self.placeholder_date_hits,
            synthetic_message_count=self.synthetic_message_count,
            repeated_body_count=self.repeated_body_count,
            repeated_subject_count=self.repeated_subject_count,
            mixed_subject_count=self.mixed_subject_count,
            duplicate_body_ratio=self.duplicate_body_ratio,
            known_source_bucket_layout=self.known_source_bucket_layout,
            notes=self.notes,
            metadata=dict(_json_loads(self.metadata_json, fallback={})),
        )


@dataclass(frozen=True)
class PreparedMessageRecord:
    partition_index: int
    doc_id: str
    message_ordinal: int
    row_id: str | None
    message_index: int | None
    sent_at: datetime | None
    subject: str | None
    sender: str | None
    body: str
    normalized_body: str
    normalized_subject: str
    normalized_sender: str
    normalized_sender_name: str
    body_view_full_text: str
    body_view_lead_in_text: str
    body_view_quoted_text: str
    body_view_tokens_json: str
    body_view_token_set_json: str
    body_view_shingles_json: str
    body_view_lead_in_tokens_json: str
    body_view_quoted_tokens_json: str
    body_view_lead_in_token_set_json: str
    body_view_quoted_token_set_json: str
    token_set_json: str
    token_count: int
    is_low_information: bool
    is_very_short: bool
    shingles_json: str
    lead_in_shingles_json: str
    quoted_shingles_json: str
    strong_identifiers_json: str
    metadata_json: str

    @classmethod
    def from_prepared(
        cls,
        *,
        partition_index: int,
        doc_id: str,
        message_ordinal: int,
        prepared: _PreparedMessage,
    ) -> "PreparedMessageRecord":
        body_views = prepared.body_views
        return cls(
            partition_index=int(partition_index),
            doc_id=doc_id,
            message_ordinal=int(message_ordinal),
            row_id=prepared.message.row_id,
            message_index=prepared.message.message_index,
            sent_at=prepared.message.sent_at,
            subject=prepared.message.subject,
            sender=prepared.message.sender,
            body=prepared.message.body,
            normalized_body=prepared.normalized_body,
            normalized_subject=prepared.normalized_subject,
            normalized_sender=prepared.normalized_sender,
            normalized_sender_name=prepared.normalized_sender_name,
            body_view_full_text=body_views.full_text,
            body_view_lead_in_text=body_views.lead_in_text,
            body_view_quoted_text=body_views.quoted_text,
            body_view_tokens_json=_string_tuple_json(body_views.tokens),
            body_view_token_set_json=_sorted_string_tuple_json(body_views.token_set),
            body_view_shingles_json=_sorted_string_tuple_json(body_views.shingles),
            body_view_lead_in_tokens_json=_string_tuple_json(body_views.lead_in_tokens),
            body_view_quoted_tokens_json=_string_tuple_json(body_views.quoted_tokens),
            body_view_lead_in_token_set_json=_sorted_string_tuple_json(body_views.lead_in_token_set),
            body_view_quoted_token_set_json=_sorted_string_tuple_json(body_views.quoted_token_set),
            token_set_json=_sorted_string_tuple_json(prepared.token_set),
            token_count=prepared.token_count,
            is_low_information=prepared.is_low_information,
            is_very_short=prepared.is_very_short,
            shingles_json=_sorted_string_tuple_json(prepared.shingles),
            lead_in_shingles_json=_sorted_string_tuple_json(prepared.lead_in_shingles),
            quoted_shingles_json=_sorted_string_tuple_json(prepared.quoted_shingles),
            strong_identifiers_json=_sorted_string_tuple_json(prepared.strong_identifiers),
            metadata_json=_json_text(
                {
                    "message": dict(prepared.message.metadata),
                    "message_doc_id": prepared.message.doc_id,
                }
            ),
        )

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "PreparedMessageRecord":
        return cls(
            partition_index=int(row["partition_index"]),
            doc_id=str(row["doc_id"]),
            message_ordinal=int(row["message_ordinal"]),
            row_id=_optional_str(row.get("row_id")),
            message_index=_optional_int(row.get("message_index")),
            sent_at=_datetime_from_text(row.get("sent_at")),
            subject=_optional_str(row.get("subject")),
            sender=_optional_str(row.get("sender")),
            body=str(row.get("body") or ""),
            normalized_body=str(row.get("normalized_body") or ""),
            normalized_subject=str(row.get("normalized_subject") or ""),
            normalized_sender=str(row.get("normalized_sender") or ""),
            normalized_sender_name=str(row.get("normalized_sender_name") or ""),
            body_view_full_text=str(row.get("body_view_full_text") or ""),
            body_view_lead_in_text=str(row.get("body_view_lead_in_text") or ""),
            body_view_quoted_text=str(row.get("body_view_quoted_text") or ""),
            body_view_tokens_json=str(row.get("body_view_tokens_json") or "[]"),
            body_view_token_set_json=str(row.get("body_view_token_set_json") or "[]"),
            body_view_shingles_json=str(row.get("body_view_shingles_json") or "[]"),
            body_view_lead_in_tokens_json=str(row.get("body_view_lead_in_tokens_json") or "[]"),
            body_view_quoted_tokens_json=str(row.get("body_view_quoted_tokens_json") or "[]"),
            body_view_lead_in_token_set_json=str(row.get("body_view_lead_in_token_set_json") or "[]"),
            body_view_quoted_token_set_json=str(row.get("body_view_quoted_token_set_json") or "[]"),
            token_set_json=str(row.get("token_set_json") or "[]"),
            token_count=int(row.get("token_count") or 0),
            is_low_information=_bool_value(row.get("is_low_information")),
            is_very_short=_bool_value(row.get("is_very_short")),
            shingles_json=str(row.get("shingles_json") or "[]"),
            lead_in_shingles_json=str(row.get("lead_in_shingles_json") or "[]"),
            quoted_shingles_json=str(row.get("quoted_shingles_json") or "[]"),
            strong_identifiers_json=str(row.get("strong_identifiers_json") or "[]"),
            metadata_json=str(row.get("metadata_json") or "{}"),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "partition_index": self.partition_index,
            "doc_id": self.doc_id,
            "message_ordinal": self.message_ordinal,
            "row_id": self.row_id or "",
            "message_index": "" if self.message_index is None else self.message_index,
            "sent_at": _datetime_to_text(self.sent_at),
            "subject": self.subject or "",
            "sender": self.sender or "",
            "body": self.body,
            "normalized_body": self.normalized_body,
            "normalized_subject": self.normalized_subject,
            "normalized_sender": self.normalized_sender,
            "normalized_sender_name": self.normalized_sender_name,
            "body_view_full_text": self.body_view_full_text,
            "body_view_lead_in_text": self.body_view_lead_in_text,
            "body_view_quoted_text": self.body_view_quoted_text,
            "body_view_tokens_json": self.body_view_tokens_json,
            "body_view_token_set_json": self.body_view_token_set_json,
            "body_view_shingles_json": self.body_view_shingles_json,
            "body_view_lead_in_tokens_json": self.body_view_lead_in_tokens_json,
            "body_view_quoted_tokens_json": self.body_view_quoted_tokens_json,
            "body_view_lead_in_token_set_json": self.body_view_lead_in_token_set_json,
            "body_view_quoted_token_set_json": self.body_view_quoted_token_set_json,
            "token_set_json": self.token_set_json,
            "token_count": self.token_count,
            "is_low_information": self.is_low_information,
            "is_very_short": self.is_very_short,
            "shingles_json": self.shingles_json,
            "lead_in_shingles_json": self.lead_in_shingles_json,
            "quoted_shingles_json": self.quoted_shingles_json,
            "strong_identifiers_json": self.strong_identifiers_json,
            "metadata_json": self.metadata_json,
        }

    def to_prepared_message(self) -> _PreparedMessage:
        payload = _json_loads(self.metadata_json, fallback={})
        if not isinstance(payload, Mapping):
            payload = {}
        message_doc_id = str(payload.get("message_doc_id") or self.doc_id)
        message_metadata = dict(payload.get("message") or {})
        body_views = BodyViews(
            full_text=self.body_view_full_text,
            lead_in_text=self.body_view_lead_in_text,
            quoted_text=self.body_view_quoted_text,
            tokens=_load_string_tuple(self.body_view_tokens_json),
            token_set=_load_string_frozenset(self.body_view_token_set_json),
            shingles=_load_string_frozenset(self.body_view_shingles_json),
            is_low_information=self.is_low_information,
            is_very_short=self.is_very_short,
            lead_in_tokens=_load_string_tuple(self.body_view_lead_in_tokens_json),
            quoted_tokens=_load_string_tuple(self.body_view_quoted_tokens_json),
            lead_in_token_set=_load_string_frozenset(self.body_view_lead_in_token_set_json),
            quoted_token_set=_load_string_frozenset(self.body_view_quoted_token_set_json),
            lead_in_shingles=_load_string_frozenset(self.lead_in_shingles_json),
            quoted_shingles=_load_string_frozenset(self.quoted_shingles_json),
            token_count=self.token_count,
        )
        return _PreparedMessage(
            message=EmailMessage(
                row_id=self.row_id,
                doc_id=message_doc_id,
                message_index=self.message_index,
                sent_at=self.sent_at,
                subject=self.subject,
                sender=self.sender,
                body=self.body,
                metadata=message_metadata,
            ),
            normalized_body=self.normalized_body,
            normalized_subject=self.normalized_subject,
            normalized_sender=self.normalized_sender,
            normalized_sender_name=self.normalized_sender_name,
            body_views=body_views,
            token_set=_load_string_frozenset(self.token_set_json),
            token_count=self.token_count,
            is_low_information=self.is_low_information,
            is_very_short=self.is_very_short,
            shingles=_load_string_frozenset(self.shingles_json),
            lead_in_shingles=_load_string_frozenset(self.lead_in_shingles_json),
            quoted_shingles=_load_string_frozenset(self.quoted_shingles_json),
            strong_identifiers=_load_string_frozenset(self.strong_identifiers_json),
        )


@dataclass(frozen=True)
class PreparedDocumentRecord:
    partition_index: int
    doc_id: str
    source_doc_id: str
    message_count: int
    normalized_subjects_json: str
    informative_subjects_json: str
    normalized_senders_json: str
    normalized_sender_names_json: str
    normalized_body: str
    shingles_json: str
    token_set_json: str
    token_count: int
    low_information_message_count: int
    message_sent_times_json: str
    min_sent_at: datetime | None
    max_sent_at: datetime | None
    participant_keys_json: str
    candidate_dates_json: str
    primary_subject: str
    body_head_signature: str
    body_probe_signatures_json: str
    strong_identifiers_json: str
    template_families_json: str
    template_anchor_values_json: str
    template_subjects_json: str
    metadata_json: str

    @classmethod
    def from_prepared(
        cls,
        prepared: _PreparedDocument,
        *,
        partition_index: int,
    ) -> "PreparedDocumentRecord":
        document = prepared.document
        return cls(
            partition_index=int(partition_index),
            doc_id=document.doc_id,
            source_doc_id=str(document.metadata.get("source_doc_id", "")),
            message_count=len(prepared.messages),
            normalized_subjects_json=_sorted_string_tuple_json(prepared.normalized_subjects),
            informative_subjects_json=_sorted_string_tuple_json(prepared.informative_subjects),
            normalized_senders_json=_sorted_string_tuple_json(prepared.normalized_senders),
            normalized_sender_names_json=_sorted_string_tuple_json(prepared.normalized_sender_names),
            normalized_body=prepared.normalized_body,
            shingles_json=_sorted_string_tuple_json(prepared.shingles),
            token_set_json=_sorted_string_tuple_json(prepared.token_set),
            token_count=prepared.token_count,
            low_information_message_count=prepared.low_information_message_count,
            message_sent_times_json=_datetime_tuple_json(prepared.message_sent_times),
            min_sent_at=prepared.min_sent_at,
            max_sent_at=prepared.max_sent_at,
            participant_keys_json=_sorted_string_tuple_json(prepared.participant_keys),
            candidate_dates_json=_date_tuple_json(prepared.candidate_dates),
            primary_subject=prepared.primary_subject,
            body_head_signature=prepared.body_head_signature,
            body_probe_signatures_json=_string_tuple_json(prepared.body_probe_signatures),
            strong_identifiers_json=_sorted_string_tuple_json(prepared.strong_identifiers),
            template_families_json=_sorted_string_tuple_json(prepared.template_families),
            template_anchor_values_json=_sorted_string_tuple_json(prepared.template_anchor_values),
            template_subjects_json=_sorted_string_tuple_json(prepared.template_subjects),
            metadata_json=_json_text(document.metadata),
        )

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "PreparedDocumentRecord":
        return cls(
            partition_index=int(row["partition_index"]),
            doc_id=str(row["doc_id"]),
            source_doc_id=str(row.get("source_doc_id") or ""),
            message_count=int(row.get("message_count") or 0),
            normalized_subjects_json=str(row.get("normalized_subjects_json") or "[]"),
            informative_subjects_json=str(row.get("informative_subjects_json") or "[]"),
            normalized_senders_json=str(row.get("normalized_senders_json") or "[]"),
            normalized_sender_names_json=str(row.get("normalized_sender_names_json") or "[]"),
            normalized_body=str(row.get("normalized_body") or ""),
            shingles_json=str(row.get("shingles_json") or "[]"),
            token_set_json=str(row.get("token_set_json") or "[]"),
            token_count=int(row.get("token_count") or 0),
            low_information_message_count=int(row.get("low_information_message_count") or 0),
            message_sent_times_json=str(row.get("message_sent_times_json") or "[]"),
            min_sent_at=_datetime_from_text(row.get("min_sent_at")),
            max_sent_at=_datetime_from_text(row.get("max_sent_at")),
            participant_keys_json=str(row.get("participant_keys_json") or "[]"),
            candidate_dates_json=str(row.get("candidate_dates_json") or "[]"),
            primary_subject=str(row.get("primary_subject") or ""),
            body_head_signature=str(row.get("body_head_signature") or ""),
            body_probe_signatures_json=str(row.get("body_probe_signatures_json") or "[]"),
            strong_identifiers_json=str(row.get("strong_identifiers_json") or "[]"),
            template_families_json=str(row.get("template_families_json") or "[]"),
            template_anchor_values_json=str(row.get("template_anchor_values_json") or "[]"),
            template_subjects_json=str(row.get("template_subjects_json") or "[]"),
            metadata_json=str(row.get("metadata_json") or "{}"),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "partition_index": self.partition_index,
            "doc_id": self.doc_id,
            "source_doc_id": self.source_doc_id,
            "message_count": self.message_count,
            "normalized_subjects_json": self.normalized_subjects_json,
            "informative_subjects_json": self.informative_subjects_json,
            "normalized_senders_json": self.normalized_senders_json,
            "normalized_sender_names_json": self.normalized_sender_names_json,
            "normalized_body": self.normalized_body,
            "shingles_json": self.shingles_json,
            "token_set_json": self.token_set_json,
            "token_count": self.token_count,
            "low_information_message_count": self.low_information_message_count,
            "message_sent_times_json": self.message_sent_times_json,
            "min_sent_at": _datetime_to_text(self.min_sent_at),
            "max_sent_at": _datetime_to_text(self.max_sent_at),
            "participant_keys_json": self.participant_keys_json,
            "candidate_dates_json": self.candidate_dates_json,
            "primary_subject": self.primary_subject,
            "body_head_signature": self.body_head_signature,
            "body_probe_signatures_json": self.body_probe_signatures_json,
            "strong_identifiers_json": self.strong_identifiers_json,
            "template_families_json": self.template_families_json,
            "template_anchor_values_json": self.template_anchor_values_json,
            "template_subjects_json": self.template_subjects_json,
            "metadata_json": self.metadata_json,
        }

    def to_prepared_document(self, messages: Sequence[_PreparedMessage]) -> _PreparedDocument:
        document = EmailDocument(
            doc_id=self.doc_id,
            messages=tuple(message.message for message in messages),
            metadata=dict(_json_loads(self.metadata_json, fallback={})),
        )
        return _PreparedDocument(
            document=document,
            messages=tuple(messages),
            normalized_subjects=_load_string_frozenset(self.normalized_subjects_json),
            informative_subjects=_load_string_frozenset(self.informative_subjects_json),
            normalized_senders=_load_string_frozenset(self.normalized_senders_json),
            normalized_sender_names=_load_string_frozenset(self.normalized_sender_names_json),
            normalized_body=self.normalized_body,
            shingles=_load_string_frozenset(self.shingles_json),
            token_set=_load_string_frozenset(self.token_set_json),
            token_count=self.token_count,
            low_information_message_count=self.low_information_message_count,
            message_sent_times=_load_datetime_tuple(self.message_sent_times_json),
            min_sent_at=self.min_sent_at,
            max_sent_at=self.max_sent_at,
            participant_keys=_load_string_frozenset(self.participant_keys_json),
            candidate_dates=_load_date_tuple(self.candidate_dates_json),
            primary_subject=self.primary_subject,
            body_head_signature=self.body_head_signature,
            body_probe_signatures=_load_string_tuple(self.body_probe_signatures_json),
            strong_identifiers=_load_string_frozenset(self.strong_identifiers_json),
            template_families=_load_string_frozenset(self.template_families_json),
            template_anchor_values=_load_string_frozenset(self.template_anchor_values_json),
            template_subjects=_load_string_frozenset(self.template_subjects_json),
        )


@dataclass(frozen=True)
class CandidatePairRecord:
    partition_index: int
    local_pair_ordinal: int
    left_doc_id: str
    right_doc_id: str
    candidate_sources_json: str = "[]"

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "CandidatePairRecord":
        return cls(
            partition_index=int(row["partition_index"]),
            local_pair_ordinal=int(row["local_pair_ordinal"]),
            left_doc_id=str(row["left_doc_id"]),
            right_doc_id=str(row["right_doc_id"]),
            candidate_sources_json=str(row.get("candidate_sources_json") or "[]"),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "partition_index": self.partition_index,
            "local_pair_ordinal": self.local_pair_ordinal,
            "left_doc_id": self.left_doc_id,
            "right_doc_id": self.right_doc_id,
            "candidate_sources_json": self.candidate_sources_json,
        }


@dataclass(frozen=True)
class PairFeatureRecord:
    partition_index: int
    local_pair_ordinal: int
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
    message_reason_counts_json: str
    low_information_support: bool
    left_token_count: int
    right_token_count: int
    financial_subject_overlap: bool

    @classmethod
    def from_features(
        cls,
        *,
        candidate_pair: CandidatePairRecord,
        features: PairFeatures,
    ) -> "PairFeatureRecord":
        return cls(
            partition_index=candidate_pair.partition_index,
            local_pair_ordinal=candidate_pair.local_pair_ordinal,
            left_doc_id=features.left_doc_id,
            right_doc_id=features.right_doc_id,
            document_overlap=features.document_overlap,
            document_token_overlap=features.document_token_overlap,
            document_partial_ratio=features.document_partial_ratio,
            temporal_score=features.temporal_score,
            days_apart=features.days_apart,
            datetime_gap_hours=features.datetime_gap_hours,
            subject_overlap=features.subject_overlap,
            sender_overlap=features.sender_overlap,
            participant_overlap=features.participant_overlap,
            participant_key_count=features.participant_key_count,
            template_pair_supported=features.template_pair_supported,
            identifier_conflict=features.identifier_conflict,
            max_message_overlap=features.max_message_overlap,
            duplicate_links=features.duplicate_links,
            thread_links=features.thread_links,
            message_reason_counts_json=_json_text(features.message_reason_counts),
            low_information_support=features.low_information_support,
            left_token_count=features.left_token_count,
            right_token_count=features.right_token_count,
            financial_subject_overlap=features.financial_subject_overlap,
        )

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> "PairFeatureRecord":
        return cls(
            partition_index=int(row["partition_index"]),
            local_pair_ordinal=int(row["local_pair_ordinal"]),
            left_doc_id=str(row["left_doc_id"]),
            right_doc_id=str(row["right_doc_id"]),
            document_overlap=float(row.get("document_overlap") or 0.0),
            document_token_overlap=float(row.get("document_token_overlap") or 0.0),
            document_partial_ratio=float(row.get("document_partial_ratio") or 0.0),
            temporal_score=float(row.get("temporal_score") or 0.0),
            days_apart=_optional_int(row.get("days_apart")),
            datetime_gap_hours=_optional_float(row.get("datetime_gap_hours")),
            subject_overlap=_bool_value(row.get("subject_overlap")),
            sender_overlap=_bool_value(row.get("sender_overlap")),
            participant_overlap=_bool_value(row.get("participant_overlap")),
            participant_key_count=int(row.get("participant_key_count") or 0),
            template_pair_supported=_bool_value(row.get("template_pair_supported")),
            identifier_conflict=_bool_value(row.get("identifier_conflict")),
            max_message_overlap=float(row.get("max_message_overlap") or 0.0),
            duplicate_links=int(row.get("duplicate_links") or 0),
            thread_links=int(row.get("thread_links") or 0),
            message_reason_counts_json=str(row.get("message_reason_counts_json") or "{}"),
            low_information_support=_bool_value(row.get("low_information_support")),
            left_token_count=int(row.get("left_token_count") or 0),
            right_token_count=int(row.get("right_token_count") or 0),
            financial_subject_overlap=_bool_value(row.get("financial_subject_overlap")),
        )

    def to_row(self) -> dict[str, object]:
        return {
            "partition_index": self.partition_index,
            "local_pair_ordinal": self.local_pair_ordinal,
            "left_doc_id": self.left_doc_id,
            "right_doc_id": self.right_doc_id,
            "document_overlap": self.document_overlap,
            "document_token_overlap": self.document_token_overlap,
            "document_partial_ratio": self.document_partial_ratio,
            "temporal_score": self.temporal_score,
            "days_apart": "" if self.days_apart is None else self.days_apart,
            "datetime_gap_hours": "" if self.datetime_gap_hours is None else self.datetime_gap_hours,
            "subject_overlap": self.subject_overlap,
            "sender_overlap": self.sender_overlap,
            "participant_overlap": self.participant_overlap,
            "participant_key_count": self.participant_key_count,
            "template_pair_supported": self.template_pair_supported,
            "identifier_conflict": self.identifier_conflict,
            "max_message_overlap": self.max_message_overlap,
            "duplicate_links": self.duplicate_links,
            "thread_links": self.thread_links,
            "message_reason_counts_json": self.message_reason_counts_json,
            "low_information_support": self.low_information_support,
            "left_token_count": self.left_token_count,
            "right_token_count": self.right_token_count,
            "financial_subject_overlap": self.financial_subject_overlap,
        }

    def to_pair_features(self) -> PairFeatures:
        reason_counts = _json_loads(self.message_reason_counts_json, fallback={})
        if not isinstance(reason_counts, Mapping):
            reason_counts = {}
        return PairFeatures(
            left_doc_id=self.left_doc_id,
            right_doc_id=self.right_doc_id,
            document_overlap=self.document_overlap,
            document_token_overlap=self.document_token_overlap,
            document_partial_ratio=self.document_partial_ratio,
            temporal_score=self.temporal_score,
            days_apart=self.days_apart,
            datetime_gap_hours=self.datetime_gap_hours,
            subject_overlap=self.subject_overlap,
            sender_overlap=self.sender_overlap,
            participant_overlap=self.participant_overlap,
            participant_key_count=self.participant_key_count,
            template_pair_supported=self.template_pair_supported,
            identifier_conflict=self.identifier_conflict,
            max_message_overlap=self.max_message_overlap,
            duplicate_links=self.duplicate_links,
            thread_links=self.thread_links,
            message_reason_counts={str(key): int(value) for key, value in reason_counts.items()},
            low_information_support=self.low_information_support,
            left_token_count=self.left_token_count,
            right_token_count=self.right_token_count,
            financial_subject_overlap=self.financial_subject_overlap,
        )


def sanitized_message_records_from_documents(
    documents: Sequence[EmailDocument],
    *,
    partition_index: int,
) -> tuple[SanitizedMessageRecord, ...]:
    records: list[SanitizedMessageRecord] = []
    for document in documents:
        original_doc_id = str(document.metadata.get("source_doc_id") or document.doc_id)
        for message_ordinal, message in enumerate(document.messages):
            records.append(
                SanitizedMessageRecord.from_document_message(
                    partition_index=partition_index,
                    original_doc_id=original_doc_id,
                    document=document,
                    message_ordinal=message_ordinal,
                    message=message,
                )
            )
    return tuple(records)


def sanitation_decision_records_from_decisions(
    decisions: Mapping[str, DocumentSanitationDecision],
) -> tuple[SanitationDecisionRecord, ...]:
    return tuple(SanitationDecisionRecord.from_decision(decisions[doc_id]) for doc_id in sorted(decisions))


def documents_from_sanitized_message_records(
    records: Iterable[SanitizedMessageRecord],
) -> tuple[EmailDocument, ...]:
    grouped: dict[str, list[SanitizedMessageRecord]] = defaultdict(list)
    first_seen: dict[str, int] = {}
    for index, record in enumerate(records):
        grouped[record.sanitized_doc_id].append(record)
        first_seen.setdefault(record.sanitized_doc_id, index)

    documents: list[EmailDocument] = []
    for doc_id in sorted(grouped, key=lambda value: first_seen[value]):
        doc_records = sorted(grouped[doc_id], key=lambda record: record.message_ordinal)
        first_record = doc_records[0]
        metadata_payload = _json_loads(first_record.metadata_json, fallback={})
        if not isinstance(metadata_payload, Mapping):
            metadata_payload = {}
        document_metadata = dict(metadata_payload.get("document") or {})
        messages: list[EmailMessage] = []
        for record in doc_records:
            payload = _json_loads(record.metadata_json, fallback={})
            if not isinstance(payload, Mapping):
                payload = {}
            message_metadata = dict(payload.get("message") or {})
            message_doc_id = str(payload.get("message_doc_id") or record.sanitized_doc_id)
            messages.append(
                EmailMessage(
                    row_id=record.row_id,
                    doc_id=message_doc_id,
                    message_index=record.message_index,
                    sent_at=record.sent_at,
                    subject=record.subject,
                    sender=record.sender,
                    body=record.body,
                    metadata=message_metadata,
                )
            )
        documents.append(
            EmailDocument(
                doc_id=doc_id,
                messages=tuple(messages),
                metadata=document_metadata,
            )
        )
    return tuple(documents)


def prepared_records_from_documents(
    prepared_documents: Sequence[_PreparedDocument],
    *,
    partition_index: int,
) -> tuple[tuple[PreparedDocumentRecord, ...], tuple[PreparedMessageRecord, ...]]:
    document_records: list[PreparedDocumentRecord] = []
    message_records: list[PreparedMessageRecord] = []
    for prepared in prepared_documents:
        document_records.append(PreparedDocumentRecord.from_prepared(prepared, partition_index=partition_index))
        for message_ordinal, prepared_message in enumerate(prepared.messages):
            message_records.append(
                PreparedMessageRecord.from_prepared(
                    partition_index=partition_index,
                    doc_id=prepared.document.doc_id,
                    message_ordinal=message_ordinal,
                    prepared=prepared_message,
                )
            )
    return tuple(document_records), tuple(message_records)


def prepared_documents_from_records(
    document_records: Iterable[PreparedDocumentRecord],
    message_records: Iterable[PreparedMessageRecord],
) -> tuple[_PreparedDocument, ...]:
    grouped_messages: dict[str, list[PreparedMessageRecord]] = defaultdict(list)
    for record in message_records:
        grouped_messages[record.doc_id].append(record)

    prepared_documents: list[_PreparedDocument] = []
    for document_record in document_records:
        messages = tuple(
            record.to_prepared_message()
            for record in sorted(grouped_messages.get(document_record.doc_id, ()), key=lambda item: item.message_ordinal)
        )
        prepared_documents.append(document_record.to_prepared_document(messages))
    return tuple(prepared_documents)


def candidate_pair_records_from_prepared_documents(
    prepared_documents: Sequence[_PreparedDocument],
    config: MergeConfig,
    *,
    partition_index: int,
) -> tuple[CandidatePairRecord, ...]:
    records: list[CandidatePairRecord] = []
    for subpartition in _partition_prepared_documents(prepared_documents, config):
        for left, right in iter_candidate_pairs(subpartition, config):
            records.append(
                CandidatePairRecord(
                    partition_index=int(partition_index),
                    local_pair_ordinal=len(records),
                    left_doc_id=left.document.doc_id,
                    right_doc_id=right.document.doc_id,
                )
            )
    return tuple(records)


def prepared_candidate_pairs_from_records(
    records: Iterable[CandidatePairRecord],
    prepared_by_doc_id: Mapping[str, _PreparedDocument],
) -> tuple[tuple[_PreparedDocument, _PreparedDocument], ...]:
    pairs: list[tuple[_PreparedDocument, _PreparedDocument]] = []
    for record in sorted(records, key=lambda item: (item.partition_index, item.local_pair_ordinal)):
        pairs.append((prepared_by_doc_id[record.left_doc_id], prepared_by_doc_id[record.right_doc_id]))
    return tuple(pairs)


def pair_feature_records_from_candidate_pairs(
    records: Iterable[CandidatePairRecord],
    prepared_by_doc_id: Mapping[str, _PreparedDocument],
    config: MergeConfig,
) -> tuple[PairFeatureRecord, ...]:
    feature_records: list[PairFeatureRecord] = []
    for record in sorted(records, key=lambda item: (item.partition_index, item.local_pair_ordinal)):
        left = prepared_by_doc_id[record.left_doc_id]
        right = prepared_by_doc_id[record.right_doc_id]
        feature_records.append(
            PairFeatureRecord.from_features(
                candidate_pair=record,
                features=extract_pair_features(left, right, config),
            )
        )
    return tuple(feature_records)


def pair_features_from_records(records: Iterable[PairFeatureRecord]) -> tuple[PairFeatures, ...]:
    return tuple(record.to_pair_features() for record in sorted(records, key=lambda item: (item.partition_index, item.local_pair_ordinal)))


def document_comparisons_from_pair_feature_records(
    records: Iterable[PairFeatureRecord],
    config: MergeConfig,
) -> tuple[DocumentComparison, ...]:
    return tuple(classify_pair_features(features, config) for features in pair_features_from_records(records))


__all__ = [
    "CandidatePairRecord",
    "PairFeatureRecord",
    "PreparedDocumentRecord",
    "PreparedMessageRecord",
    "SanitationDecisionRecord",
    "SanitizedMessageRecord",
    "candidate_pair_records_from_prepared_documents",
    "document_comparisons_from_pair_feature_records",
    "documents_from_sanitized_message_records",
    "pair_feature_records_from_candidate_pairs",
    "pair_features_from_records",
    "prepared_candidate_pairs_from_records",
    "prepared_documents_from_records",
    "prepared_records_from_documents",
    "sanitation_decision_records_from_decisions",
    "sanitized_message_records_from_documents",
]

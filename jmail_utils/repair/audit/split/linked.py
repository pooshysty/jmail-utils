"""Linked-cluster evidence loading and row enrichment for split audits."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage

from jmail_utils.repair.audit.split.parsing import _clean_field
from jmail_utils.repair.audit.split.scoring import _append_reason
from jmail_utils.repair.audit.split.matching import _best_body_overlap, _candidate_match_evidence, _match_reason_codes
from jmail_utils.repair.audit.split.models import (
    CandidateMatchEvidence,
    HeaderBlockCandidate,
    LinkedClusterEntry,
    NestedMessageAuditRow,
)
from jmail_utils.repair.audit.split.text import normalize_body_newlines
from jmail_utils.repair.audit.split.urls import _datetime_to_text

def load_linked_document_cluster_map(path: str | Path | None) -> dict[str, LinkedClusterEntry]:
    if path is None:
        return {}
    cluster_path = Path(path).expanduser().resolve()
    entries: dict[str, LinkedClusterEntry] = {}
    with cluster_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            doc_id = (raw.get("doc_id") or "").strip()
            if not doc_id:
                continue
            linked_text = raw.get("linked_doc_ids") or ""
            linked_doc_ids = tuple(
                dict.fromkeys(piece.strip() for piece in linked_text.split("|") if piece.strip())
            )
            if doc_id not in linked_doc_ids:
                linked_doc_ids = (doc_id, *linked_doc_ids)
            try:
                doc_count = int(raw.get("doc_count") or len(linked_doc_ids))
            except ValueError:
                doc_count = len(linked_doc_ids)
            entries[doc_id] = LinkedClusterEntry(
                cluster_id=(raw.get("cluster_id") or "").strip(),
                doc_id=doc_id,
                linked_doc_ids=linked_doc_ids,
                doc_count=doc_count,
            )
    return entries

def _cluster_member_ids_for_matching(
    entry: LinkedClusterEntry,
    source_doc_id: str,
    *,
    cluster_max_docs: int | None,
) -> tuple[str, ...]:
    ids = tuple(doc_id for doc_id in entry.linked_doc_ids if doc_id != source_doc_id)
    if cluster_max_docs is None:
        return ids
    return ids[: max(int(cluster_max_docs), 0)]


def row_with_cluster_evidence(
    row: NestedMessageAuditRow,
    source_document: EmailDocument,
    cluster_documents: Sequence[EmailDocument],
    entry: LinkedClusterEntry,
) -> NestedMessageAuditRow:
    """Attach linked-cluster evidence to a split-audit row."""
    source_message = _source_message_for_row(source_document, row)
    if source_message is None:
        return replace(
            row,
            cluster_evidence_checked=True,
            cluster_id=entry.cluster_id,
            cluster_doc_count=entry.doc_count,
            possible_missing_cluster_split=row.possible_missing_split,
        )

    candidate = _candidate_from_audit_row(row)
    source_lines = normalize_body_newlines(source_message.body).split("\n")
    match_doc_ids: list[str] = []
    match_row_ids: list[str] = []
    match_summaries: list[str] = []
    match_evidence: list[CandidateMatchEvidence] = []
    for document in cluster_documents:
        for existing in document.messages:
            evidence = _candidate_match_evidence(
                candidate,
                source_lines,
                existing,
                require_identity_when_parsed_from=True,
            )
            if evidence is None:
                continue
            match_evidence.append(evidence)
            if document.doc_id not in match_doc_ids:
                match_doc_ids.append(document.doc_id)
            if existing.row_id and existing.row_id not in match_row_ids:
                match_row_ids.append(existing.row_id)
            summary = _cluster_match_summary(document, existing)
            if summary not in match_summaries:
                match_summaries.append(summary)

    match_count = len(match_evidence)
    likely_split_elsewhere = match_count > 0
    reasons = list(row.reason_codes)
    if likely_split_elsewhere:
        _append_reason(reasons, "possibly_already_split_same_cluster")
    elif row.possible_missing_split:
        _append_reason(reasons, "likely_missing_split_no_cluster_match")

    return replace(
        row,
        reason_codes=tuple(dict.fromkeys(reasons)),
        cluster_evidence_checked=True,
        cluster_id=entry.cluster_id,
        cluster_doc_count=entry.doc_count,
        same_cluster_match_count=match_count,
        same_cluster_match_reasons=_match_reason_codes(match_evidence),
        same_cluster_best_body_overlap=_best_body_overlap(match_evidence),
        likely_split_elsewhere_in_cluster=likely_split_elsewhere,
        possible_missing_cluster_split=row.possible_missing_split and not likely_split_elsewhere,
        cluster_match_doc_ids=tuple(match_doc_ids[:20]),
        cluster_match_row_ids=tuple(match_row_ids[:20]),
        cluster_match_summaries=tuple(match_summaries[:20]),
    )


def _cluster_match_summary(document: EmailDocument, message: EmailMessage) -> str:
    parts = (
        document.doc_id,
        message.row_id or "",
        _datetime_to_text(message.sent_at),
        _clean_field(message.sender, max_length=120) or "",
        _clean_field(message.subject, max_length=160) or "",
    )
    return " :: ".join(parts)


def _source_message_for_row(document: EmailDocument, row: NestedMessageAuditRow) -> EmailMessage | None:
    for message in document.messages:
        if row.row_id and message.row_id == row.row_id:
            return message
    for message in document.messages:
        if row.message_index is not None and message.message_index == row.message_index:
            return message
    return None


def _candidate_from_audit_row(row: NestedMessageAuditRow) -> HeaderBlockCandidate:
    return HeaderBlockCandidate(
        marker_type=row.marker_type,
        line_start=row.line_start,
        line_end=row.line_end,
        raw_marker_line=None,
        parsed_from=row.parsed_from,
        parsed_to=row.parsed_to,
        parsed_cc=row.parsed_cc,
        parsed_date_raw=row.parsed_date_raw,
        parsed_date=row.parsed_date,
        parsed_subject=row.parsed_subject,
        parsed_message_ids=row.parsed_message_ids,
        header_labels=row.header_labels,
        reason_codes=row.reason_codes,
        evidence_score=row.evidence_score,
        severity=row.severity,
    )

__all__ = ["load_linked_document_cluster_map", "row_with_cluster_evidence"]

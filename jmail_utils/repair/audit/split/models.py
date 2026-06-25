"""Data containers for split-audit findings and outputs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jmail_utils.core.artifacts import pipe_join

from jmail_utils.repair.audit.split.urls import _datetime_to_text, public_jmail_thread_url

@dataclass(frozen=True)
class HeaderBlockCandidate:
    marker_type: str
    line_start: int
    line_end: int
    raw_marker_line: str | None
    parsed_from: str | None
    parsed_to: str | None
    parsed_cc: str | None
    parsed_date_raw: str | None
    parsed_date: datetime | None
    parsed_subject: str | None
    parsed_message_ids: tuple[str, ...]
    header_labels: tuple[str, ...]
    reason_codes: tuple[str, ...]
    evidence_score: float
    severity: str

@dataclass(frozen=True)
class NestedMessageAuditRow:
    doc_id: str
    row_id: str | None
    message_index: int | None
    source_sent_at: datetime | None
    source_sender: str | None
    source_subject: str | None
    source_body_len: int

    candidate_index: int
    marker_type: str
    line_start: int
    line_end: int
    parsed_from: str | None
    parsed_to: str | None
    parsed_cc: str | None
    parsed_date_raw: str | None
    parsed_date: datetime | None
    parsed_subject: str | None
    parsed_message_ids: tuple[str, ...]
    header_labels: tuple[str, ...]

    evidence_score: float
    severity: str
    reason_codes: tuple[str, ...]

    doc_message_count: int
    same_doc_match_count: int
    likely_already_split: bool
    possible_missing_split: bool

    snippet_before: str
    snippet_after: str
    body_fingerprint: str

    same_doc_match_row_ids: tuple[str, ...] = ()
    same_doc_match_reasons: tuple[str, ...] = ()
    same_doc_best_body_overlap: float = 0.0
    source_lead_in_token_count: int = 0
    source_quoted_token_count: int = 0
    source_quoted_to_lead_ratio: float = 0.0
    candidate_payload_token_count: int = 0

    cluster_evidence_checked: bool = False
    cluster_id: str | None = None
    cluster_doc_count: int = 0
    same_cluster_match_count: int = 0
    same_cluster_match_reasons: tuple[str, ...] = ()
    same_cluster_best_body_overlap: float = 0.0
    likely_split_elsewhere_in_cluster: bool = False
    possible_missing_cluster_split: bool = False
    cluster_match_doc_ids: tuple[str, ...] = ()
    cluster_match_row_ids: tuple[str, ...] = ()
    cluster_match_summaries: tuple[str, ...] = ()
    source_key: str = "unknown"
    source_family: str = "unknown"
    source_label: str = "Unknown source"
    account_email: str | None = None
    folder_path: str | None = None
    email_drop_id: str | None = None
    release_batch: str | int | None = None

    def to_csv_row(self) -> dict[str, object]:
        return {
            "doc_id": self.doc_id,
            "jmail_url": public_jmail_thread_url(self.doc_id),
            "source_key": self.source_key,
            "source_family": self.source_family,
            "source_label": self.source_label,
            "account_email": self.account_email or "",
            "folder_path": self.folder_path or "",
            "email_drop_id": self.email_drop_id or "",
            "release_batch": "" if self.release_batch is None else self.release_batch,
            "row_id": self.row_id or "",
            "message_index": "" if self.message_index is None else self.message_index,
            "source_sent_at": _datetime_to_text(self.source_sent_at),
            "source_sender": self.source_sender or "",
            "source_subject": self.source_subject or "",
            "source_body_len": self.source_body_len,
            "doc_message_count": self.doc_message_count,
            "candidate_index": self.candidate_index,
            "severity": self.severity,
            "evidence_score": round(self.evidence_score, 3),
            "reason_codes": pipe_join(self.reason_codes),
            "marker_type": self.marker_type,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "parsed_from": self.parsed_from or "",
            "parsed_to": self.parsed_to or "",
            "parsed_cc": self.parsed_cc or "",
            "parsed_date_raw": self.parsed_date_raw or "",
            "parsed_date": _datetime_to_text(self.parsed_date),
            "parsed_subject": self.parsed_subject or "",
            "parsed_message_ids": pipe_join(self.parsed_message_ids),
            "header_labels": pipe_join(self.header_labels),
            "same_doc_match_count": self.same_doc_match_count,
            "same_doc_match_row_ids": pipe_join(self.same_doc_match_row_ids),
            "same_doc_match_reasons": pipe_join(self.same_doc_match_reasons),
            "same_doc_best_body_overlap": round(self.same_doc_best_body_overlap, 3),
            "likely_already_split": self.likely_already_split,
            "possible_missing_split": self.possible_missing_split,
            "source_lead_in_token_count": self.source_lead_in_token_count,
            "source_quoted_token_count": self.source_quoted_token_count,
            "source_quoted_to_lead_ratio": round(self.source_quoted_to_lead_ratio, 3),
            "candidate_payload_token_count": self.candidate_payload_token_count,
            "cluster_evidence_checked": self.cluster_evidence_checked,
            "cluster_id": self.cluster_id or "",
            "cluster_doc_count": self.cluster_doc_count,
            "same_cluster_match_count": self.same_cluster_match_count,
            "same_cluster_match_reasons": pipe_join(self.same_cluster_match_reasons),
            "same_cluster_best_body_overlap": round(self.same_cluster_best_body_overlap, 3),
            "likely_split_elsewhere_in_cluster": self.likely_split_elsewhere_in_cluster,
            "possible_missing_cluster_split": self.possible_missing_cluster_split,
            "cluster_match_doc_ids": pipe_join(self.cluster_match_doc_ids),
            "cluster_match_jmail_urls": pipe_join(public_jmail_thread_url(doc_id) for doc_id in self.cluster_match_doc_ids),
            "cluster_match_row_ids": pipe_join(self.cluster_match_row_ids),
            "cluster_match_summaries": pipe_join(self.cluster_match_summaries),
            "body_fingerprint": self.body_fingerprint,
            "snippet_before": self.snippet_before,
            "snippet_after": self.snippet_after,
        }

    def to_json_dict(self) -> dict[str, object]:
        row = self.to_csv_row()
        row["reason_codes"] = list(self.reason_codes)
        row["header_labels"] = list(self.header_labels)
        row["parsed_message_ids"] = list(self.parsed_message_ids)
        row["same_doc_match_row_ids"] = list(self.same_doc_match_row_ids)
        row["same_doc_match_reasons"] = list(self.same_doc_match_reasons)
        row["same_cluster_match_reasons"] = list(self.same_cluster_match_reasons)
        row["cluster_match_doc_ids"] = list(self.cluster_match_doc_ids)
        row["cluster_match_jmail_urls"] = [public_jmail_thread_url(doc_id) for doc_id in self.cluster_match_doc_ids]
        row["cluster_match_row_ids"] = list(self.cluster_match_row_ids)
        row["cluster_match_summaries"] = list(self.cluster_match_summaries)
        row["source_sent_at"] = _datetime_to_text(self.source_sent_at)
        row["parsed_date"] = _datetime_to_text(self.parsed_date)
        return row

@dataclass(frozen=True)
class LinkedClusterEntry:
    cluster_id: str
    doc_id: str
    linked_doc_ids: tuple[str, ...]
    doc_count: int

@dataclass(frozen=True)
class CandidateMatchEvidence:
    row_id: str | None
    doc_id: str
    message_index: int | None
    score: float
    reason_codes: tuple[str, ...]
    body_overlap: float = 0.0

@dataclass(frozen=True)
class NestedMessageAuditResult:
    csv_path: Path | None
    jsonl_path: Path | None
    row_count: int
    scanned_document_count: int
    examples_path: Path | None = None

SplitAuditRow = NestedMessageAuditRow
SplitAuditResult = NestedMessageAuditResult

__all__ = [
    "CandidateMatchEvidence",
    "HeaderBlockCandidate",
    "LinkedClusterEntry",
    "NestedMessageAuditResult",
    "NestedMessageAuditRow",
    "SplitAuditResult",
    "SplitAuditRow",
]

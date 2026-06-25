"""Split-boundary audit workflow.

This package finds embedded forwarded/original-message headers and related
evidence that may indicate missing message splits. It is diagnostic only: it
does not mutate corpus rows, repair body text, or change clustering behavior.
"""

from __future__ import annotations

from jmail_utils.repair.audit.split.constants import AUDIT_CSV_FIELDS, SEVERITY_ORDER
from jmail_utils.repair.audit.split.detectors import scan_nested_message_candidates
from jmail_utils.repair.audit.split.linked import load_linked_document_cluster_map, row_with_cluster_evidence
from jmail_utils.repair.audit.split.models import (
    CandidateMatchEvidence,
    HeaderBlockCandidate,
    LinkedClusterEntry,
    NestedMessageAuditResult,
    NestedMessageAuditRow,
    SplitAuditResult,
    SplitAuditRow,
)
from jmail_utils.repair.audit.split.review_queue import (
    SPLIT_REVIEW_QUEUE_FIELDS,
    build_split_review_queue_rows,
    split_hypothesis_label,
    split_review_bucket,
    write_split_review_queue,
)
from jmail_utils.repair.audit.split.text import normalize_body_newlines
from jmail_utils.repair.audit.split.urls import public_jmail_thread_id, public_jmail_thread_url
from jmail_utils.repair.audit.split.workflow import (
    audit_document,
    iter_nested_message_audit_rows,
    iter_split_audit_rows,
    write_nested_message_audit,
    write_split_audit,
)

__all__ = [
    "AUDIT_CSV_FIELDS",
    "SPLIT_REVIEW_QUEUE_FIELDS",
    "SEVERITY_ORDER",
    "CandidateMatchEvidence",
    "HeaderBlockCandidate",
    "LinkedClusterEntry",
    "NestedMessageAuditResult",
    "NestedMessageAuditRow",
    "SplitAuditResult",
    "SplitAuditRow",
    "audit_document",
    "build_split_review_queue_rows",
    "iter_nested_message_audit_rows",
    "iter_split_audit_rows",
    "load_linked_document_cluster_map",
    "normalize_body_newlines",
    "public_jmail_thread_id",
    "public_jmail_thread_url",
    "row_with_cluster_evidence",
    "scan_nested_message_candidates",
    "split_hypothesis_label",
    "split_review_bucket",
    "write_nested_message_audit",
    "write_split_review_queue",
    "write_split_audit",
]

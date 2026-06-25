"""Public façade for document and message clustering heuristics."""

from __future__ import annotations

from jmail_utils.repair.cluster.heuristics.blocking import body_head_bucket_keys, subject_day_bucket_keys
from jmail_utils.repair.cluster.heuristics.document_compare import compare_documents
from jmail_utils.repair.cluster.heuristics.clustering import (
    cluster_documents,
    cluster_from_prepared_and_evidence,
    cluster_from_evidence,
    generate_document_evidence_from_prepared,
    generate_document_evidence,
)
from jmail_utils.repair.cluster.heuristics.merge_rules import (
    dedupe_messages,
    explode_source_bucket_documents,
    merge_cluster,
)
from jmail_utils.repair.cluster.heuristics.message_compare import compare_messages

__all__ = [
    "body_head_bucket_keys",
    "cluster_documents",
    "cluster_from_evidence",
    "compare_documents",
    "compare_messages",
    "dedupe_messages",
    "explode_source_bucket_documents",
    "cluster_from_prepared_and_evidence",
    "generate_document_evidence_from_prepared",
    "generate_document_evidence",
    "merge_cluster",
    "subject_day_bucket_keys",
]

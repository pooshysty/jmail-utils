from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.sanitation import sanitize_documents
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import build_cluster_membership
from jmail_utils.repair.cluster.runtime.layers import (
    PreparedDocumentRecord,
    PreparedMessageRecord,
    prepared_documents_from_records,
    prepared_records_from_documents,
)


def _doc(doc_id: str, body: str, *, subject: str = "Dinner", sender: str = "Alice <alice@example.com>") -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            EmailMessage(
                row_id=f"row-{doc_id}",
                doc_id=doc_id,
                message_index=0,
                sent_at=datetime(2026, 6, 7, 12, 0, tzinfo=timezone.utc),
                subject=subject,
                sender=sender,
                body=body,
                metadata={"message_kind": "unit"},
            ),
        ),
        metadata={"account_email": "acct@example.com"},
    )


def _prepared_documents() -> tuple:
    docs = (
        _doc("doc-1", "Dinner is confirmed tonight at seven with the same guests."),
        _doc("doc-2", "Dinner is confirmed tonight at seven with the same guests."),
        _doc("doc-3", "Completely unrelated travel planning note for next month.", subject="Travel"),
    )
    sanitized, _ = sanitize_documents(docs)
    config = MergeConfig()
    return tuple(prepare_document(document, config) for document in sanitized)


def test_prepared_records_round_trip_prepared_documents() -> None:
    prepared = _prepared_documents()
    document_records, message_records = prepared_records_from_documents(prepared, partition_index=11)
    row_document_records = tuple(PreparedDocumentRecord.from_row(record.to_row()) for record in document_records)
    row_message_records = tuple(PreparedMessageRecord.from_row(record.to_row()) for record in message_records)

    reconstructed = prepared_documents_from_records(row_document_records, row_message_records)

    assert reconstructed == prepared
    assert all(record.partition_index == 11 for record in row_document_records)
    assert all(record.partition_index == 11 for record in row_message_records)


def test_reconstructed_prepared_documents_match_membership() -> None:
    prepared = _prepared_documents()
    document_records, message_records = prepared_records_from_documents(prepared, partition_index=0)
    reconstructed = prepared_documents_from_records(document_records, message_records)
    config = MergeConfig()

    live = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY)
    replayed = build_cluster_membership(reconstructed, config, SCOPED_THREAD_POLICY)

    assert replayed == live

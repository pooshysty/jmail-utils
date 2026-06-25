from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.sanitation import sanitize_documents
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.runtime.layers import (
    SanitationDecisionRecord,
    SanitizedMessageRecord,
    documents_from_sanitized_message_records,
    sanitation_decision_records_from_decisions,
    sanitized_message_records_from_documents,
)


def _message(doc_id: str, index: int, *, body: str, subject: str = "Subject") -> EmailMessage:
    return EmailMessage(
        row_id=f"row-{doc_id}-{index}",
        doc_id=doc_id,
        message_index=index,
        sent_at=datetime(2026, 6, 7, 12, index, tzinfo=timezone.utc),
        subject=subject,
        sender="Alice <alice@example.com>",
        body=body,
        metadata={"message_meta": index},
    )


def _clean_document() -> EmailDocument:
    return EmailDocument(
        doc_id="clean-doc",
        messages=(_message("clean-doc", 0, body="A normal message body with enough unique words."),),
        metadata={"account_email": "acct@example.com"},
    )


def _exploding_document() -> EmailDocument:
    messages = tuple(
        _message(
            "explode-doc",
            index,
            body="Same repeated body block used to force sanitation explosion.",
            subject=f"Repeated {index % 2}",
        )
        for index in range(8)
    )
    return EmailDocument(
        doc_id="explode-doc",
        messages=messages,
        metadata={"document_source_key": "unit-test"},
    )


def test_sanitized_message_records_round_trip_sanitized_documents() -> None:
    sanitized, decisions = sanitize_documents((_clean_document(), _exploding_document()))
    records = sanitized_message_records_from_documents(sanitized, partition_index=7)
    row_records = tuple(SanitizedMessageRecord.from_row(record.to_row()) for record in records)

    reconstructed = documents_from_sanitized_message_records(row_records)

    assert reconstructed == tuple(sanitized)
    assert len(reconstructed) == 9
    assert all(record.partition_index == 7 for record in row_records)
    assert any(record.original_doc_id == "explode-doc" and record.source_doc_id == "explode-doc" for record in row_records)
    assert decisions["explode-doc"].label == "explode"


def test_reconstructed_sanitized_documents_prepare_equivalently() -> None:
    sanitized, _ = sanitize_documents((_clean_document(), _exploding_document()))
    records = sanitized_message_records_from_documents(sanitized, partition_index=0)
    reconstructed = documents_from_sanitized_message_records(records)
    config = MergeConfig()

    live_prepared = tuple(prepare_document(document, config) for document in sanitized)
    reconstructed_prepared = tuple(prepare_document(document, config) for document in reconstructed)

    assert [prepared.document.doc_id for prepared in live_prepared] == [
        prepared.document.doc_id for prepared in reconstructed_prepared
    ]
    assert [prepared.primary_subject for prepared in live_prepared] == [
        prepared.primary_subject for prepared in reconstructed_prepared
    ]
    assert [prepared.token_count for prepared in live_prepared] == [
        prepared.token_count for prepared in reconstructed_prepared
    ]
    assert [prepared.shingles for prepared in live_prepared] == [
        prepared.shingles for prepared in reconstructed_prepared
    ]


def test_sanitation_decision_records_round_trip_decisions() -> None:
    _, decisions = sanitize_documents((_clean_document(), _exploding_document()))
    records = sanitation_decision_records_from_decisions(decisions)
    row_records = tuple(SanitationDecisionRecord.from_row(record.to_row()) for record in records)
    reconstructed = {record.original_doc_id: record.to_decision() for record in row_records}

    assert reconstructed == decisions
    assert [record.original_doc_id for record in records] == sorted(decisions)

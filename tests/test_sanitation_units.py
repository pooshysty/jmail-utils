from __future__ import annotations

from datetime import datetime

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison
from jmail_utils.repair.cluster.evidence import bridge_edge_rows
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.sanitation import (
    SANITATION_DECISION_CSV_FIELDS,
    classify_document_sanitation,
    sanitize_documents,
)



def _message(
    doc_id: str,
    index: int,
    *,
    sent_at: datetime | None,
    subject: str,
    sender: str,
    body: str,
    message_index: int | None = None,
) -> EmailMessage:
    return EmailMessage(
        row_id=f"{doc_id}:{index}",
        doc_id=doc_id,
        message_index=index if message_index is None else message_index,
        sent_at=sent_at,
        subject=subject,
        sender=sender,
        body=body,
        metadata={},
    )



def test_fixture_contamination_is_quarantined() -> None:
    document = EmailDocument(
        doc_id="DOC_FIXTURE",
        messages=(
            _message(
                "DOC_FIXTURE",
                0,
                sent_at=datetime(2018, 3, 20, 10, 0),
                subject="Travel",
                sender="Lesley Groff",
                body="Please confirm the itinerary for the trip.",
            ),
            _message(
                "DOC_FIXTURE",
                1,
                sent_at=datetime(2023, 10, 1, 9, 0),
                subject="Meeting Confirmation",
                sender="John Doe",
                body="Meeting Confirmation for Jane Smith on 2023-10-01.",
            ),
            _message(
                "DOC_FIXTURE",
                2,
                sent_at=datetime(2021, 6, 15, 12, 0),
                subject="Flight Details",
                sender="Jane Smith",
                body="Flight Details for John Doe on 2021-06-15.",
            ),
        ),
        metadata={},
    )

    decision = classify_document_sanitation(document)
    assert decision.label == "quarantine"
    assert "fixture_marker_contamination" in decision.reasons
    assert decision.marker_families >= 2
    assert decision.placeholder_date_hits >= 2



def test_known_source_bucket_layout_is_exploded() -> None:
    document = EmailDocument(
        doc_id="DOC_BUCKET",
        messages=(
            _message(
                "DOC_BUCKET",
                0,
                sent_at=datetime(2018, 7, 1, 9, 0),
                subject="same subject",
                sender="A",
                body="first body",
                message_index=0,
            ),
            _message(
                "DOC_BUCKET",
                1,
                sent_at=datetime(2018, 7, 2, 9, 0),
                subject="same subject",
                sender="B",
                body="second body",
                message_index=0,
            ),
        ),
        metadata={"email_drop_id": "yahoo_2"},
    )

    decision = classify_document_sanitation(document)
    assert decision.label == "explode"
    sanitized, decisions = sanitize_documents([document])
    assert decisions[document.doc_id].label == "explode"
    assert len(sanitized) == 2
    assert all(doc.metadata.get("source_doc_id") == "DOC_BUCKET" for doc in sanitized)


def test_mixed_provenance_bucket_layout_is_exploded_and_reported() -> None:
    document = EmailDocument(
        doc_id="DOC_MIXED_DDOS",
        messages=(
            _message(
                "DOC_MIXED_DDOS",
                0,
                sent_at=datetime(2008, 1, 12, 10, 55),
                subject="update",
                sender="Cecilia Steen <cecilia.steen@gmail.com>",
                body="Yahoo-side body",
                message_index=0,
            ),
            _message(
                "DOC_MIXED_DDOS",
                1,
                sent_at=datetime(2013, 7, 22, 14, 28),
                subject="Re: Update",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Unrelated Ehud-side body",
                message_index=0,
            ),
        ),
        metadata={
            "document_source_key": "mixed_provenance",
            "row_source_keys": (
                "ehud_barak_reconstructed_leak",
                "jeeproject_yahoo_leak",
            ),
        },
    )

    decision = classify_document_sanitation(document)
    assert decision.label == "explode"
    assert "known_source_bucket_layout" in decision.reasons

    row = decision.to_row()
    assert row["meta_document_source_key"] == "mixed_provenance"
    assert row["meta_row_source_keys"] == "ehud_barak_reconstructed_leak | jeeproject_yahoo_leak"

    sanitized, decisions = sanitize_documents([document])
    assert decisions[document.doc_id].label == "explode"
    assert len(sanitized) == 2
    assert all(doc.metadata.get("source_doc_id") == "DOC_MIXED_DDOS" for doc in sanitized)
    assert all(doc.metadata.get("document_source_key") == "mixed_provenance" for doc in sanitized)
    assert all(
        doc.metadata.get("row_source_keys")
        == (
            "ehud_barak_reconstructed_leak",
            "jeeproject_yahoo_leak",
        )
        for doc in sanitized
    )


def test_sanitation_decision_csv_fields_match_exported_row_metadata() -> None:
    document = EmailDocument(
        doc_id="DOC_BUCKET",
        messages=(
            _message(
                "DOC_BUCKET",
                0,
                sent_at=datetime(2018, 7, 1, 9, 0),
                subject="same subject",
                sender="A",
                body="first body",
                message_index=0,
            ),
            _message(
                "DOC_BUCKET",
                1,
                sent_at=datetime(2018, 7, 2, 9, 0),
                subject="same subject",
                sender="B",
                body="second body",
                message_index=0,
            ),
        ),
        metadata={"account_email": "jeeproject@yahoo.com", "email_drop_id": "yahoo_2"},
    )

    row = classify_document_sanitation(document).to_row()

    assert set(row) == set(SANITATION_DECISION_CSV_FIELDS)
    assert row["meta_account_email"] == "jeeproject@yahoo.com"
    assert row["meta_email_drop_id"] == "yahoo_2"
    assert row["meta_document_source_key"] == ""
    assert row["meta_row_source_keys"] == ""



def test_clean_document_stays_clean() -> None:
    document = EmailDocument(
        doc_id="DOC_CLEAN",
        messages=(
            _message(
                "DOC_CLEAN",
                0,
                sent_at=datetime(2018, 3, 20, 10, 0),
                subject="Dinner plans",
                sender="Jeffrey Epstein <jeevacation@gmail.com>",
                body="Let's have dinner at 8.",
            ),
            _message(
                "DOC_CLEAN",
                1,
                sent_at=datetime(2018, 3, 20, 10, 30),
                subject="Re: Dinner plans",
                sender="Lesley Groff",
                body="Confirmed. I'll make the reservation.",
            ),
        ),
        metadata={},
    )
    decision = classify_document_sanitation(document)
    assert decision.label == "clean"



def test_bridge_edge_export_surfaces_weak_connector_between_duplicate_cores() -> None:
    evidence = [
        DocumentComparison(
            left_doc_id="A1",
            right_doc_id="A2",
            document_overlap=0.98,
            max_message_overlap=0.99,
            duplicate_links=1,
            thread_links=0,
            subject_overlap=True,
            sender_overlap=True,
            days_apart=0,
            is_related=True,
            reason="shared_duplicate_message",
            reasons=("shared_duplicate_message",),
            duplicate_reasons=("shared_duplicate_message",),
        ),
        DocumentComparison(
            left_doc_id="B1",
            right_doc_id="B2",
            document_overlap=0.98,
            max_message_overlap=0.99,
            duplicate_links=1,
            thread_links=0,
            subject_overlap=True,
            sender_overlap=True,
            days_apart=0,
            is_related=True,
            reason="strong_body_overlap",
            reasons=("strong_body_overlap",),
            duplicate_reasons=("strong_body_overlap",),
        ),
        DocumentComparison(
            left_doc_id="A2",
            right_doc_id="B1",
            document_overlap=0.56,
            max_message_overlap=0.61,
            duplicate_links=0,
            thread_links=1,
            subject_overlap=True,
            sender_overlap=False,
            days_apart=1,
            is_related=True,
            reason="body_overlap_plus_metadata",
            reasons=("body_overlap_plus_metadata",),
            thread_reasons=("body_overlap_plus_metadata",),
        ),
    ]

    rows = bridge_edge_rows(evidence)
    assert len(rows) == 1
    assert rows[0]["left_doc_id"] == "A2"
    assert rows[0]["right_doc_id"] == "B1"
    assert rows[0]["left_duplicate_core_size"] == 2
    assert rows[0]["right_duplicate_core_size"] == 2



def test_cluster_documents_apply_sanitation_drops_quarantined_fixture_doc() -> None:
    contaminated = EmailDocument(
        doc_id="DOC_FIXTURE",
        messages=(
            _message(
                "DOC_FIXTURE",
                0,
                sent_at=datetime(2018, 3, 20, 10, 0),
                subject="Travel",
                sender="Lesley Groff",
                body="Please confirm the itinerary for the trip.",
            ),
            _message(
                "DOC_FIXTURE",
                1,
                sent_at=datetime(2023, 10, 1, 9, 0),
                subject="Meeting Confirmation",
                sender="John Doe",
                body="Meeting Confirmation for Jane Smith on 2023-10-01.",
            ),
            _message(
                "DOC_FIXTURE",
                2,
                sent_at=datetime(2021, 6, 15, 12, 0),
                subject="Flight Details",
                sender="Jane Smith",
                body="Flight Details for John Doe on 2021-06-15.",
            ),
        ),
        metadata={},
    )
    clean = EmailDocument(
        doc_id="DOC_CLEAN",
        messages=(
            _message(
                "DOC_CLEAN",
                0,
                sent_at=datetime(2018, 3, 20, 10, 0),
                subject="Dinner plans",
                sender="Jeffrey Epstein <jeevacation@gmail.com>",
                body="Let's have dinner at 8.",
            ),
        ),
        metadata={},
    )

    clusters = cluster_documents([contaminated, clean], apply_sanitation=True)
    assert len(clusters) == 1
    assert clusters[0].doc_ids == ("DOC_CLEAN",)



def test_cluster_documents_apply_sanitation_explodes_known_source_bucket_layout() -> None:
    document = EmailDocument(
        doc_id="DOC_BUCKET",
        messages=(
            _message(
                "DOC_BUCKET",
                0,
                sent_at=datetime(2018, 7, 1, 9, 0),
                subject="same subject",
                sender="A",
                body="first body",
                message_index=0,
            ),
            _message(
                "DOC_BUCKET",
                1,
                sent_at=datetime(2018, 7, 2, 9, 0),
                subject="same subject",
                sender="B",
                body="second body",
                message_index=0,
            ),
        ),
        metadata={"email_drop_id": "yahoo_2"},
    )

    clusters = cluster_documents([document], apply_sanitation=True)
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    assert len(clusters) == 2
    assert cluster_map["DOC_BUCKET::sanitized:000"] == {"DOC_BUCKET::sanitized:000"}
    assert cluster_map["DOC_BUCKET::sanitized:001"] == {"DOC_BUCKET::sanitized:001"}


def test_cluster_documents_apply_sanitation_explodes_mixed_provenance_bucket() -> None:
    document = EmailDocument(
        doc_id="DOC_MIXED_DDOS",
        messages=(
            _message(
                "DOC_MIXED_DDOS",
                0,
                sent_at=datetime(2008, 1, 12, 10, 55),
                subject="update",
                sender="Cecilia Steen <cecilia.steen@gmail.com>",
                body="Yahoo-side body",
                message_index=0,
            ),
            _message(
                "DOC_MIXED_DDOS",
                1,
                sent_at=datetime(2013, 7, 22, 14, 28),
                subject="Re: Update",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Unrelated Ehud-side body",
                message_index=0,
            ),
        ),
        metadata={
            "document_source_key": "mixed_provenance",
            "row_source_keys": (
                "ehud_barak_reconstructed_leak",
                "jeeproject_yahoo_leak",
            ),
        },
    )

    clusters = cluster_documents([document], apply_sanitation=True)
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    assert len(clusters) == 2
    assert cluster_map["DOC_MIXED_DDOS::sanitized:000"] == {"DOC_MIXED_DDOS::sanitized:000"}
    assert cluster_map["DOC_MIXED_DDOS::sanitized:001"] == {"DOC_MIXED_DDOS::sanitized:001"}

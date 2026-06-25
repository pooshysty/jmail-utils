from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import (
    body_head_bucket_keys,
    subject_day_bucket_keys,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.heuristics.templates import generic_subjects_for_prepared_documents
from jmail_utils.core.models import EmailDocument, EmailMessage



def _message(
    *,
    row_id: str,
    doc_id: str,
    sent_at: str,
    subject: str | None,
    sender: str | None,
    body: str,
    message_index: int = 0,
    metadata: dict | None = None,
) -> EmailMessage:
    return EmailMessage(
        row_id=row_id,
        doc_id=doc_id,
        message_index=message_index,
        sent_at=datetime.fromisoformat(sent_at.replace("Z", "+00:00")).astimezone(timezone.utc),
        subject=subject,
        sender=sender,
        body=body,
        metadata=metadata or {},
    )



def _document(doc_id: str, messages: list[EmailMessage], *, metadata: dict | None = None) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages), metadata=metadata or {})



def test_primary_subject_anchor_prefers_shorter_base_variant_for_subject_day() -> None:
    config = MergeConfig()
    document = _document(
        "rothschild-wrapper-lite",
        [
            _message(
                row_id="m1",
                doc_id="rothschild-wrapper-lite",
                sent_at="2017-05-22T09:00:00Z",
                subject="Rothschild",
                sender="Richard Kahn",
                body="Please show market color for 100k Rothschild paper.",
            ),
            _message(
                row_id="m2",
                doc_id="rothschild-wrapper-lite",
                sent_at="2017-05-22T09:15:00Z",
                subject="Re: Rothschild C",
                sender="Tazia Illyas",
                body="We are seeing a thin market so far.",
                message_index=1,
            ),
        ],
    )

    prepared = prepare_document(document, config)
    keys = subject_day_bucket_keys(prepared, config)

    assert prepared.primary_subject == "rothschild"
    assert keys
    assert all(key.endswith(":rothschild") for key in keys)



def test_wrapper_like_document_suppresses_subject_day_but_keeps_body_head() -> None:
    config = MergeConfig()
    document = _document(
        "wrapper-hub",
        [
            _message(
                row_id=f"m{index}",
                doc_id="wrapper-hub",
                sent_at="2017-05-22T09:00:00Z",
                subject=f"Rothschild variant {index}",
                sender="Richard Kahn",
                body="Market color remains thin across Europe today.",
                message_index=index,
            )
            for index in range(6)
        ],
    )

    prepared = prepare_document(document, config)

    assert subject_day_bucket_keys(prepared, config) == frozenset()
    assert body_head_bucket_keys(prepared, config)



def test_promotional_document_is_head_only_for_blocking() -> None:
    config = MergeConfig()
    document = _document(
        "promo-1",
        [
            _message(
                row_id="promo-1-0",
                doc_id="promo-1",
                sent_at="2017-08-08T10:00:00Z",
                subject="Important security information inside",
                sender="alerts@example.com",
                body="Please review the latest account security notice immediately.",
            )
        ],
        metadata={"is_promotional": True},
    )

    prepared = prepare_document(document, config)

    assert subject_day_bucket_keys(prepared, config) == frozenset()
    assert body_head_bucket_keys(prepared, config)



def test_degenerate_layout_head_is_suppressed() -> None:
    config = MergeConfig()
    document = _document(
        "layout-head",
        [
            _message(
                row_id="layout-head-0",
                doc_id="layout-head",
                sent_at="2017-08-08T10:00:00Z",
                subject="Daily alert",
                sender="alerts@example.com",
                body="email only view html click here to view this email in browser",
            )
        ],
    )

    prepared = prepare_document(document, config)

    assert prepared.body_head_signature
    assert body_head_bucket_keys(prepared, config) == frozenset()



def test_generic_subject_guard_suppresses_high_frequency_diverse_subject() -> None:
    config = MergeConfig(
        generic_subject_doc_frequency_threshold=4,
        generic_subject_sender_diversity_threshold=3,
    )
    documents = [
        _document(
            f"meeting-{index}",
            [
                _message(
                    row_id=f"meeting-{index}-0",
                    doc_id=f"meeting-{index}",
                    sent_at="2017-09-12T10:00:00Z",
                    subject="Meeting",
                    sender=f"person-{index}@example.com",
                    body=f"Could we meet later today? note {index}",
                )
            ],
        )
        for index in range(5)
    ]

    prepared_documents = [prepare_document(document, config) for document in documents]
    generic_subjects = generic_subjects_for_prepared_documents(prepared_documents, config)

    assert "meeting" in generic_subjects
    assert subject_day_bucket_keys(prepared_documents[0], config, generic_subjects=generic_subjects) == frozenset()

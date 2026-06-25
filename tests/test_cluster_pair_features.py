from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.heuristics.document_compare import (
    _compare_prepared_documents,
    classify_pair_features,
    extract_pair_features,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document


def _doc(doc_id: str, body: str) -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            EmailMessage(
                row_id=f"row-{doc_id}",
                doc_id=doc_id,
                message_index=0,
                sent_at=datetime(2026, 6, 7, 12, 0, tzinfo=timezone.utc),
                subject="Meeting logistics",
                sender="Alice <alice@example.com>",
                body=body,
                metadata={"to_recipients": "Bob <bob@example.com>"},
            ),
        ),
        metadata={},
    )


def test_extract_pair_features_surfaces_primitive_duplicate_signals() -> None:
    config = MergeConfig()
    left = prepare_document(_doc("doc-1", "Please confirm the meeting location tomorrow with the team."), config)
    right = prepare_document(_doc("doc-2", "Please confirm the meeting location tomorrow with the team."), config)

    features = extract_pair_features(left, right, config)

    assert features.left_doc_id == "doc-1"
    assert features.right_doc_id == "doc-2"
    assert features.document_overlap >= config.strong_document_overlap
    assert features.document_token_overlap >= config.strong_document_overlap
    assert features.subject_overlap is True
    assert features.sender_overlap is True
    assert features.participant_overlap is True
    assert features.duplicate_links == 1
    assert features.message_reason_counts["strong_body_overlap"] == 1


def test_classify_pair_features_matches_prepared_document_comparison() -> None:
    config = MergeConfig()
    left = prepare_document(_doc("doc-1", "Please confirm the meeting location tomorrow with the team."), config)
    right = prepare_document(_doc("doc-2", "Please confirm the meeting location tomorrow with the team."), config)

    features = extract_pair_features(left, right, config)

    assert classify_pair_features(features, config) == _compare_prepared_documents(left, right, config)

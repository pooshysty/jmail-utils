from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.heuristics.document_compare import _compare_prepared_documents, extract_pair_features
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import build_cluster_membership
from jmail_utils.repair.cluster.runtime.layers import (
    PairFeatureRecord,
    candidate_pair_records_from_prepared_documents,
    document_comparisons_from_pair_feature_records,
    pair_feature_records_from_candidate_pairs,
    pair_features_from_records,
    prepared_candidate_pairs_from_records,
)


def _doc(doc_id: str, body: str, *, subject: str = "Meeting logistics") -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            EmailMessage(
                row_id=f"row-{doc_id}",
                doc_id=doc_id,
                message_index=0,
                sent_at=datetime(2026, 6, 7, 12, 0, tzinfo=timezone.utc),
                subject=subject,
                sender="Alice <alice@example.com>",
                body=body,
                metadata={"to_recipients": "Bob <bob@example.com>"},
            ),
        ),
        metadata={},
    )


def _prepared() -> tuple:
    config = MergeConfig()
    return tuple(
        prepare_document(document, config)
        for document in (
            _doc("doc-1", "Please confirm the meeting location tomorrow with the same team."),
            _doc("doc-2", "Please confirm the meeting location tomorrow with the same team."),
            _doc("doc-3", "Please confirm the meeting location tomorrow with the same team."),
            _doc("doc-4", "A separate note about flights next month.", subject="Flights"),
        )
    )


def test_pair_feature_records_round_trip_features() -> None:
    config = MergeConfig()
    prepared = _prepared()
    prepared_lookup = {document.document.doc_id: document for document in prepared}
    candidate_records = candidate_pair_records_from_prepared_documents(prepared, config, partition_index=7)

    records = pair_feature_records_from_candidate_pairs(candidate_records, prepared_lookup, config)
    row_records = tuple(PairFeatureRecord.from_row(record.to_row()) for record in records)
    prepared_pairs = prepared_candidate_pairs_from_records(candidate_records, prepared_lookup)
    expected_features = tuple(extract_pair_features(left, right, config) for left, right in prepared_pairs)

    assert pair_features_from_records(row_records) == expected_features
    assert [record.local_pair_ordinal for record in row_records] == list(range(len(row_records)))
    assert all(record.partition_index == 7 for record in row_records)
    assert all(record.message_reason_counts_json.startswith("{") for record in row_records)


def test_pair_feature_records_replay_document_comparisons() -> None:
    config = MergeConfig()
    prepared = _prepared()
    prepared_lookup = {document.document.doc_id: document for document in prepared}
    candidate_records = candidate_pair_records_from_prepared_documents(prepared, config, partition_index=0)
    records = pair_feature_records_from_candidate_pairs(candidate_records, prepared_lookup, config)
    row_records = tuple(PairFeatureRecord.from_row(record.to_row()) for record in records)
    prepared_pairs = prepared_candidate_pairs_from_records(candidate_records, prepared_lookup)

    replayed = document_comparisons_from_pair_feature_records(row_records, config)
    live = tuple(_compare_prepared_documents(left, right, config) for left, right in prepared_pairs)

    assert replayed == live


def test_pair_feature_records_replay_membership() -> None:
    config = MergeConfig()
    prepared = _prepared()
    prepared_lookup = {document.document.doc_id: document for document in prepared}
    candidate_records = candidate_pair_records_from_prepared_documents(prepared, config, partition_index=0)
    records = pair_feature_records_from_candidate_pairs(candidate_records, prepared_lookup, config)
    comparisons = document_comparisons_from_pair_feature_records(records, config)

    live = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY)
    replayed = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY, comparisons=comparisons)

    assert replayed == live

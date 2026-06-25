from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.heuristics.blocking import _partition_prepared_documents, iter_candidate_pairs
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import build_cluster_membership
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.runtime.layers import (
    CandidatePairRecord,
    candidate_pair_records_from_prepared_documents,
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
                metadata={},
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


def _direct_pairs(prepared: tuple, config: MergeConfig) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for subpartition in _partition_prepared_documents(prepared, config):
        for left, right in iter_candidate_pairs(subpartition, config):
            pairs.append((left.document.doc_id, right.document.doc_id))
    return tuple(pairs)


def test_candidate_pair_records_match_live_pair_iteration_order() -> None:
    config = MergeConfig()
    prepared = _prepared()

    records = candidate_pair_records_from_prepared_documents(prepared, config, partition_index=4)
    row_records = tuple(CandidatePairRecord.from_row(record.to_row()) for record in records)

    assert tuple((record.left_doc_id, record.right_doc_id) for record in row_records) == _direct_pairs(prepared, config)
    assert [record.local_pair_ordinal for record in row_records] == list(range(len(row_records)))
    assert all(record.partition_index == 4 for record in row_records)


def test_candidate_pair_records_rehydrate_prepared_pairs() -> None:
    config = MergeConfig()
    prepared = _prepared()
    prepared_lookup = {prepared_doc.document.doc_id: prepared_doc for prepared_doc in prepared}
    records = candidate_pair_records_from_prepared_documents(prepared, config, partition_index=0)

    pairs = prepared_candidate_pairs_from_records(records, prepared_lookup)

    assert tuple((left.document.doc_id, right.document.doc_id) for left, right in pairs) == _direct_pairs(prepared, config)
    assert len(pairs) == build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY).candidate_pair_count

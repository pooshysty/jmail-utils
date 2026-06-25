from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_FIELDS,
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.eval.snapshots import (
    compare_membership_snapshots,
    compare_pair_decision_snapshots,
    evaluate_pair_labels,
    load_membership_snapshot,
    membership_snapshot_from_assignment_rows,
    pair_decision_snapshot_from_pair_feature_records,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.runtime.layers import PairFeatureRecord


def _feature_record(
    left_doc_id: str = "doc-1",
    right_doc_id: str = "doc-2",
    *,
    document_overlap: float = 0.85,
) -> PairFeatureRecord:
    return PairFeatureRecord(
        partition_index=0,
        local_pair_ordinal=0,
        left_doc_id=left_doc_id,
        right_doc_id=right_doc_id,
        document_overlap=document_overlap,
        document_token_overlap=0.90,
        document_partial_ratio=0.0,
        temporal_score=0.8,
        days_apart=0,
        datetime_gap_hours=0.25,
        subject_overlap=True,
        sender_overlap=True,
        participant_overlap=True,
        participant_key_count=2,
        template_pair_supported=True,
        identifier_conflict=False,
        max_message_overlap=0.85,
        duplicate_links=0,
        thread_links=0,
        message_reason_counts_json="{}",
        low_information_support=False,
        left_token_count=12,
        right_token_count=12,
        financial_subject_overlap=False,
    )


def test_membership_snapshot_ignores_synthetic_cluster_id_churn() -> None:
    baseline = membership_snapshot_from_assignment_rows(
        (
            {"doc_id": "doc-1", "cluster_id": "cluster_000001"},
            {"doc_id": "doc-2", "cluster_id": "cluster_000001"},
            {"doc_id": "doc-3", "cluster_id": "cluster_000002"},
        )
    )
    candidate = membership_snapshot_from_assignment_rows(
        (
            {"doc_id": "doc-2", "cluster_id": "renumbered_a"},
            {"doc_id": "doc-1", "cluster_id": "renumbered_a"},
            {"doc_id": "doc-3", "cluster_id": "renumbered_b"},
        )
    )

    assert compare_membership_snapshots(baseline, candidate).has_drift is False


def test_membership_snapshot_reports_changed_membership() -> None:
    baseline = membership_snapshot_from_assignment_rows(
        (
            {"doc_id": "doc-1", "cluster_id": "a"},
            {"doc_id": "doc-2", "cluster_id": "a"},
        )
    )
    candidate = membership_snapshot_from_assignment_rows(
        (
            {"doc_id": "doc-1", "cluster_id": "a"},
            {"doc_id": "doc-2", "cluster_id": "b"},
        )
    )

    diff = compare_membership_snapshots(baseline, candidate)

    assert diff.changed_docs == ("doc-1", "doc-2")


def test_load_membership_snapshot_reads_cluster_assignment_jsonl(tmp_path: Path) -> None:
    jsonl_path = write_jsonl_rows(
        tmp_path / "cluster_assignments.jsonl",
        (
            {"doc_id": "doc-1", "cluster_id": "cluster-a", "cluster_size": 2, "source_doc_id": ""},
            {"doc_id": "doc-2", "cluster_id": "cluster-a", "cluster_size": 2, "source_doc_id": ""},
        ),
        record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
        fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
    )

    snapshot = load_membership_snapshot(jsonl_path)

    assert snapshot.clusters
    assert snapshot.doc_cluster_fingerprints.keys() == {"doc-1", "doc-2"}


def test_pair_decision_snapshot_separates_feature_and_policy_changes() -> None:
    record = _feature_record()
    feature_changed_record = replace(record, document_overlap=0.86)
    baseline = pair_decision_snapshot_from_pair_feature_records((record,), MergeConfig())
    feature_changed = pair_decision_snapshot_from_pair_feature_records((feature_changed_record,), MergeConfig())
    policy_changed = pair_decision_snapshot_from_pair_feature_records(
        (record,),
        MergeConfig(strong_document_overlap=0.95, medium_document_overlap=0.95, weak_document_overlap=0.95),
    )

    assert compare_pair_decision_snapshots(baseline, feature_changed).changed_features == (("doc-1", "doc-2"),)
    assert compare_pair_decision_snapshots(baseline, policy_changed).changed_policy_decisions == (("doc-1", "doc-2"),)


def test_pair_label_report_flags_missing_positive_candidate_pairs() -> None:
    snapshot = pair_decision_snapshot_from_pair_feature_records((_feature_record(),), MergeConfig())

    report = evaluate_pair_labels(
        (
            {"left_doc_id": "doc-1", "right_doc_id": "doc-2", "label": "positive"},
            {"left_doc_id": "doc-1", "right_doc_id": "doc-x", "label": "positive"},
            {"left_doc_id": "doc-7", "right_doc_id": "doc-8", "label": "negative"},
        ),
        snapshot,
    )

    assert report.label_count == 3
    assert report.positive_label_count == 2
    assert report.labeled_candidate_count == 1
    assert report.missing_positive_pairs == (("doc-1", "doc-x"),)
    assert report.has_blocking_failures is True

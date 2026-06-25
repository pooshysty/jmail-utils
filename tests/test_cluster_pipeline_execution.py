from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import pytest

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.blocking import DocumentSummary
from jmail_utils.repair.cluster.artifacts import (
    RELATED_EVIDENCE_RECORD_TYPE,
    SANITATION_DECISION_RECORD_TYPE,
    read_cluster_assignment_rows,
    read_jsonl_rows,
)
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.pipeline.execution import execute_cluster_pipeline_partitions
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition
from jmail_utils.repair.cluster.pipeline.outputs import (
    cluster_pipeline_output_files,
    open_cluster_pipeline_writers,
)
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan
from jmail_utils.repair.cluster.runtime.builders import ClusterRuntimeLayerCache
from jmail_utils.repair.cluster.runtime.store import ClusterRuntimeCacheStore


class _FakeDocuments:
    def __init__(self, documents: Sequence[EmailDocument]) -> None:
        self._documents = {document.doc_id: document for document in documents}
        self.fetch_calls: list[tuple[str, ...]] = []

    def fetch_documents(self, doc_ids: Sequence[str]) -> list[EmailDocument]:
        self.fetch_calls.append(tuple(doc_ids))
        return [self._documents[doc_id] for doc_id in doc_ids if doc_id in self._documents]


def _message(doc_id: str, body: str) -> EmailMessage:
    return EmailMessage(
        row_id=f"row-{doc_id}",
        doc_id=doc_id,
        message_index=0,
        sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        subject="Meeting logistics",
        sender="alice@example.com",
        body=body,
        metadata={"to_recipients": "bob@example.com"},
    )


def _document(doc_id: str, body: str, *, source_doc_id: str = "") -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(_message(doc_id, body),),
        metadata={"source_doc_id": source_doc_id} if source_doc_id else {},
    )


def _summary(doc_id: str, *, message_count: int = 1) -> DocumentSummary:
    return DocumentSummary(
        doc_id=doc_id,
        min_sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        max_sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        normalized_subjects=("meeting logistics",),
        normalized_senders=("alice@example.com",),
        participant_keys=("email:alice@example.com", "email:bob@example.com"),
        message_count=message_count,
        distinct_day_count=1,
        is_promotional=False,
    )


def test_execute_cluster_pipeline_partitions_emits_assignments_and_metrics(tmp_path: Path) -> None:
    body = "Please confirm the meeting location tomorrow at the office with the team."
    documents = _FakeDocuments(
        (
            _document("doc-1", body, source_doc_id="source-a"),
            _document("doc-2", body, source_doc_id="source-b"),
        )
    )
    summary_by_doc_id = {
        "doc-1": _summary("doc-1"),
        "doc-2": _summary("doc-2"),
        "doc-3": _summary("doc-3", message_count=2),
    }
    dispatch_plan = PipelineDispatchPlan(
        direct_singleton_doc_ids=("doc-3",),
        scheduled_partitions=(ScheduledPartition(partition_index=0, doc_ids=("doc-1", "doc-2")),),
        scheduled_partition_sizes=(2,),
        force_singleton_doc_count=0,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )
    files = cluster_pipeline_output_files(tmp_path)
    writers = open_cluster_pipeline_writers(
        files,
        skip_sanitation_rows=False,
        no_evidence_export=False,
    )

    result = execute_cluster_pipeline_partitions(
        documents=documents,
        dispatch_plan=dispatch_plan,
        summary_by_doc_id=summary_by_doc_id,
        config=MergeConfig(),
        policy=SCOPED_THREAD_POLICY,
        batch_size=10,
        artifact_writers=writers,
        skip_sanitation_rows=False,
        no_evidence_export=False,
        no_candidate_count=False,
    )

    assignment_rows = read_cluster_assignment_rows(files.cluster_assignments_jsonl)
    assert assignment_rows == [
        {"doc_id": "doc-3", "cluster_id": "cluster_000000", "cluster_size": "1", "source_doc_id": ""},
        {"doc_id": "doc-1", "cluster_id": "cluster_000001", "cluster_size": "2", "source_doc_id": "source-a"},
        {"doc_id": "doc-2", "cluster_id": "cluster_000001", "cluster_size": "2", "source_doc_id": "source-b"},
    ]
    assert documents.fetch_calls == [("doc-1", "doc-2")]
    assert result.cluster_sizes == (1, 2)
    assert result.cluster_count == 2
    assert result.direct_singleton_doc_count == 1
    assert result.direct_singleton_multi_message_doc_count == 1
    assert result.fetched_doc_count == 2
    assert result.sanitized_doc_count == 2
    assert result.sanitized_message_count == 2
    assert result.sanitation_decision_count == 2
    assert result.sanitation_counts["clean"] == 2
    assert result.candidate_pair_count == 1
    assert result.related_comparison_count == 1
    assert result.evidence_rows_written == 1
    assert result.stage_timings_s["fetch"] >= 0
    assert result.stage_timings_s["sanitation"] >= 0
    assert result.stage_timings_s["preparation"] >= 0
    assert result.stage_timings_s["membership_comparison"] >= 0
    assert result.stage_timings_s["assignment_writing"] >= 0
    assert result.stage_timings_s["evidence_writing"] >= 0
    assert read_jsonl_rows(files.sanitation_decisions_jsonl, record_type=SANITATION_DECISION_RECORD_TYPE) == []
    assert len(read_jsonl_rows(files.related_evidence_jsonl, record_type=RELATED_EVIDENCE_RECORD_TYPE)) == 1


def test_execute_cluster_pipeline_partitions_fails_on_missing_fetched_document(tmp_path: Path) -> None:
    body = "Please confirm the meeting location tomorrow at the office with the team."
    documents = _FakeDocuments((_document("doc-1", body),))
    summary_by_doc_id = {
        "doc-1": _summary("doc-1"),
        "doc-2": _summary("doc-2"),
    }
    dispatch_plan = PipelineDispatchPlan(
        direct_singleton_doc_ids=(),
        scheduled_partitions=(ScheduledPartition(partition_index=4, doc_ids=("doc-1", "doc-2")),),
        scheduled_partition_sizes=(2,),
        force_singleton_doc_count=0,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )
    writers = open_cluster_pipeline_writers(
        cluster_pipeline_output_files(tmp_path),
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )

    with pytest.raises(RuntimeError, match="missing fetched documents for partition 4"):
        execute_cluster_pipeline_partitions(
            documents=documents,
            dispatch_plan=dispatch_plan,
            summary_by_doc_id=summary_by_doc_id,
            config=MergeConfig(),
            policy=SCOPED_THREAD_POLICY,
            batch_size=10,
            artifact_writers=writers,
            skip_sanitation_rows=True,
            no_evidence_export=True,
            no_candidate_count=True,
        )


def test_execute_cluster_pipeline_partitions_reuses_warm_runtime_layers(tmp_path: Path) -> None:
    config = MergeConfig()
    body = "Please confirm the meeting location tomorrow at the office with the team."
    source_documents = (
        _document("doc-1", body, source_doc_id="source-a"),
        _document("doc-2", body, source_doc_id="source-b"),
    )
    summary_by_doc_id = {
        "doc-1": _summary("doc-1"),
        "doc-2": _summary("doc-2"),
        "doc-3": _summary("doc-3", message_count=2),
    }
    dispatch_plan = PipelineDispatchPlan(
        direct_singleton_doc_ids=("doc-3",),
        scheduled_partitions=(ScheduledPartition(partition_index=0, doc_ids=("doc-1", "doc-2")),),
        scheduled_partition_sizes=(2,),
        force_singleton_doc_count=0,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )
    store = ClusterRuntimeCacheStore(tmp_path / "cache")

    cold_files = cluster_pipeline_output_files(tmp_path / "cold")
    cold_writers = open_cluster_pipeline_writers(
        cold_files,
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )
    cold_documents = _FakeDocuments(source_documents)
    cold_cache = ClusterRuntimeLayerCache(
        store=store,
        mode="read-write",
        corpus_fingerprint="sha256:test-corpus",
        config=config,
    )

    cold_result = execute_cluster_pipeline_partitions(
        documents=cold_documents,
        dispatch_plan=dispatch_plan,
        summary_by_doc_id=summary_by_doc_id,
        config=config,
        policy=SCOPED_THREAD_POLICY,
        batch_size=10,
        artifact_writers=cold_writers,
        skip_sanitation_rows=True,
        no_evidence_export=True,
        no_candidate_count=False,
        runtime_cache=cold_cache,
    )

    warm_files = cluster_pipeline_output_files(tmp_path / "warm")
    warm_writers = open_cluster_pipeline_writers(
        warm_files,
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )
    warm_documents = _FakeDocuments(source_documents)
    warm_cache = ClusterRuntimeLayerCache(
        store=store,
        mode="read-write",
        corpus_fingerprint="sha256:test-corpus",
        config=config,
    )

    warm_result = execute_cluster_pipeline_partitions(
        documents=warm_documents,
        dispatch_plan=dispatch_plan,
        summary_by_doc_id=summary_by_doc_id,
        config=config,
        policy=SCOPED_THREAD_POLICY,
        batch_size=10,
        artifact_writers=warm_writers,
        skip_sanitation_rows=True,
        no_evidence_export=True,
        no_candidate_count=False,
        runtime_cache=warm_cache,
    )

    assert read_cluster_assignment_rows(warm_files.cluster_assignments_jsonl) == read_cluster_assignment_rows(cold_files.cluster_assignments_jsonl)
    assert cold_documents.fetch_calls == [("doc-1", "doc-2")]
    assert warm_documents.fetch_calls == []
    assert cold_result.fetched_doc_count == 2
    assert warm_result.fetched_doc_count == 0
    assert warm_result.sanitized_doc_count == cold_result.sanitized_doc_count
    assert warm_result.candidate_pair_count == cold_result.candidate_pair_count
    assert warm_result.related_comparison_count == cold_result.related_comparison_count
    assert warm_result.cache_layers["sanitized_documents"]["hit_count"] == 1
    assert warm_result.cache_layers["prepared_documents"]["hit_count"] == 1
    assert warm_result.cache_layers["candidate_pairs"]["hit_count"] == 1
    assert warm_result.cache_layers["pair_features"]["hit_count"] == 1


def test_execute_cluster_pipeline_partitions_workers_match_serial_outputs(tmp_path: Path) -> None:
    config = MergeConfig()
    body_a = "Please confirm the meeting location tomorrow at the office with the team."
    body_b = "Please confirm the dinner reservation tonight with the same guests."
    documents = (
        _document("doc-1", body_a, source_doc_id="source-a1"),
        _document("doc-2", body_a, source_doc_id="source-a2"),
        _document("doc-4", body_b, source_doc_id="source-b1"),
        _document("doc-5", body_b, source_doc_id="source-b2"),
    )
    summary_by_doc_id = {
        "doc-1": _summary("doc-1"),
        "doc-2": _summary("doc-2"),
        "doc-3": _summary("doc-3", message_count=2),
        "doc-4": _summary("doc-4"),
        "doc-5": _summary("doc-5"),
    }
    dispatch_plan = PipelineDispatchPlan(
        direct_singleton_doc_ids=("doc-3",),
        scheduled_partitions=(
            ScheduledPartition(partition_index=0, doc_ids=("doc-1", "doc-2")),
            ScheduledPartition(partition_index=1, doc_ids=("doc-4", "doc-5")),
        ),
        scheduled_partition_sizes=(2, 2),
        force_singleton_doc_count=0,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )

    serial_files = cluster_pipeline_output_files(tmp_path / "serial")
    serial_result = execute_cluster_pipeline_partitions(
        documents=_FakeDocuments(documents),
        dispatch_plan=dispatch_plan,
        summary_by_doc_id=summary_by_doc_id,
        config=config,
        policy=SCOPED_THREAD_POLICY,
        batch_size=10,
        artifact_writers=open_cluster_pipeline_writers(
            serial_files,
            skip_sanitation_rows=True,
            no_evidence_export=False,
        ),
        skip_sanitation_rows=True,
        no_evidence_export=False,
        no_candidate_count=False,
        worker_count=1,
    )

    worker_files = cluster_pipeline_output_files(tmp_path / "workers")
    worker_result = execute_cluster_pipeline_partitions(
        documents=_FakeDocuments(documents),
        dispatch_plan=dispatch_plan,
        summary_by_doc_id=summary_by_doc_id,
        config=config,
        policy=SCOPED_THREAD_POLICY,
        batch_size=10,
        artifact_writers=open_cluster_pipeline_writers(
            worker_files,
            skip_sanitation_rows=True,
            no_evidence_export=False,
        ),
        skip_sanitation_rows=True,
        no_evidence_export=False,
        no_candidate_count=False,
        worker_count=2,
    )

    assert read_cluster_assignment_rows(worker_files.cluster_assignments_jsonl) == read_cluster_assignment_rows(serial_files.cluster_assignments_jsonl)
    assert read_jsonl_rows(worker_files.related_evidence_jsonl, record_type=RELATED_EVIDENCE_RECORD_TYPE) == read_jsonl_rows(serial_files.related_evidence_jsonl, record_type=RELATED_EVIDENCE_RECORD_TYPE)
    assert worker_result.cluster_sizes == serial_result.cluster_sizes
    assert worker_result.candidate_pair_count == serial_result.candidate_pair_count
    assert worker_result.related_comparison_count == serial_result.related_comparison_count
    assert worker_result.worker_partition_count == 2
    assert worker_result.failed_worker_partition_count == 0

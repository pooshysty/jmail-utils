"""Scheduled partition execution for the streamed clustering pipeline."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
from time import perf_counter
from typing import Mapping, Protocol, Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.blocking import DocumentSummary
from jmail_utils.corpus.sanitation import sanitize_documents
from jmail_utils.repair.cluster.artifacts import TOP_CLUSTER_LIMIT, assignment_row, push_top_cluster, top_cluster_key
from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy, MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import NullEvidenceSink, build_cluster_membership
from jmail_utils.repair.cluster.pipeline.constants import EVIDENCE_LIMIT
from jmail_utils.repair.cluster.pipeline.outputs import (
    ClusterPipelineWriters,
    LimitedEvidenceSink,
    evidence_row,
    membership_cluster_row,
    summary_singleton_cluster_row,
)
from jmail_utils.repair.cluster.pipeline.partitions import batched_partition_items
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan
from jmail_utils.repair.cluster.runtime.builders import ClusterRuntimeLayerCache
from jmail_utils.repair.cluster.runtime.layers import SanitationDecisionRecord

logger = logging.getLogger(__name__)


class DocumentFetcher(Protocol):
    def fetch_documents(self, doc_ids: Sequence[str]) -> list[EmailDocument]:
        ...


class _CollectingEvidenceSink:
    def __init__(self) -> None:
        self.comparisons = []

    @property
    def rows_written(self) -> int:
        return len(self.comparisons)

    def observe(self, comparison) -> None:
        if comparison.is_related:
            self.comparisons.append(comparison)


@dataclass(frozen=True)
class _PartitionWorkResult:
    partition_index: int
    sanitized_documents: tuple[EmailDocument, ...]
    decision_records: tuple[SanitationDecisionRecord, ...]
    prepared_documents: tuple
    membership: object
    evidence_rows: tuple[dict[str, object], ...]
    stage_timings_s: Mapping[str, float]


@dataclass(frozen=True)
class ClusterPipelineExecutionResult:
    top_cluster_rows: tuple[dict[str, object], ...]
    cluster_sizes: tuple[int, ...]
    candidate_pair_count: int
    related_comparison_count: int
    sanitation_counts: Counter[str]
    sanitation_decision_count: int
    sanitized_doc_count: int
    sanitized_message_count: int
    fetched_doc_count: int
    direct_singleton_doc_count: int
    direct_singleton_multi_message_doc_count: int
    evidence_rows_written: int
    cluster_count: int
    stage_timings_s: Mapping[str, float]
    cache_layers: Mapping[str, object] = field(default_factory=dict)
    worker_partition_count: int = 0
    failed_worker_partition_count: int = 0


def _process_live_partition(
    *,
    partition_index: int,
    partition_documents: Sequence[EmailDocument],
    config: MergeConfig,
    policy: ClusterPolicy,
    no_evidence_export: bool,
) -> _PartitionWorkResult:
    stage_timings: Counter[str] = Counter()

    started = perf_counter()
    sanitized_documents, decisions = sanitize_documents(partition_documents)
    decision_records = tuple(SanitationDecisionRecord.from_decision(decision) for decision in decisions.values())
    stage_timings["sanitation"] += perf_counter() - started

    started = perf_counter()
    prepared_documents = tuple(prepare_document(document, config) for document in sanitized_documents)
    stage_timings["preparation"] += perf_counter() - started

    collecting_sink = None if no_evidence_export else _CollectingEvidenceSink()
    started = perf_counter()
    membership = build_cluster_membership(
        prepared_documents,
        config,
        policy,
        evidence_sink=collecting_sink,
    )
    stage_timings["membership_comparison"] += perf_counter() - started
    evidence_rows = (
        ()
        if collecting_sink is None
        else tuple(evidence_row(comparison) for comparison in collecting_sink.comparisons)
    )
    return _PartitionWorkResult(
        partition_index=partition_index,
        sanitized_documents=tuple(sanitized_documents),
        decision_records=decision_records,
        prepared_documents=prepared_documents,
        membership=membership,
        evidence_rows=evidence_rows,
        stage_timings_s=dict(stage_timings),
    )


def execute_cluster_pipeline_partitions(
    *,
    documents: DocumentFetcher,
    dispatch_plan: PipelineDispatchPlan,
    summary_by_doc_id: Mapping[str, DocumentSummary],
    config: MergeConfig,
    policy: ClusterPolicy,
    batch_size: int,
    artifact_writers: ClusterPipelineWriters,
    skip_sanitation_rows: bool,
    no_evidence_export: bool,
    no_candidate_count: bool,
    runtime_cache: ClusterRuntimeLayerCache | None = None,
    worker_count: int = 1,
) -> ClusterPipelineExecutionResult:
    assignment_writer = artifact_writers.assignment_writer
    sanitation_writer = artifact_writers.sanitation_writer
    evidence_writer = artifact_writers.evidence_writer
    evidence_sink = (
        NullEvidenceSink()
        if no_evidence_export
        else LimitedEvidenceSink(evidence_writer, limit=EVIDENCE_LIMIT)
    )

    next_cluster_index = 0
    top_cluster_rows: list[dict[str, object]] = []
    cluster_sizes: list[int] = []
    candidate_pair_count = 0
    related_comparison_count = 0
    sanitation_counts: Counter[str] = Counter()
    sanitation_decision_count = 0
    sanitized_doc_count = 0
    sanitized_message_count = 0
    fetched_doc_count = 0
    direct_singleton_doc_count = 0
    direct_singleton_multi_message_doc_count = 0
    evidence_rows_written = 0
    stage_timings: Counter[str] = Counter()
    worker_partition_count = 0
    failed_worker_partition_count = 0

    if no_candidate_count:
        logger.info("--no-candidate-count is a no-op; candidate pairs are counted during membership comparison")

    def should_materialize_top_cluster_row(cluster_size: int, doc_ids: Sequence[str]) -> bool:
        if len(top_cluster_rows) < TOP_CLUSTER_LIMIT:
            return True
        candidate_key = (-int(cluster_size), " | ".join(doc_ids))
        return candidate_key < top_cluster_key(top_cluster_rows[-1])

    def emit_summary_singleton(doc_id: str) -> None:
        nonlocal next_cluster_index, direct_singleton_doc_count, direct_singleton_multi_message_doc_count
        cluster_id = f"cluster_{next_cluster_index:06d}"
        next_cluster_index += 1
        summary = summary_by_doc_id[doc_id]
        if should_materialize_top_cluster_row(1, (doc_id,)):
            cluster_row = summary_singleton_cluster_row(cluster_id, summary, config)
            push_top_cluster(top_cluster_rows, cluster_row)
        cluster_sizes.append(1)
        started = perf_counter()
        assignment_writer.write(assignment_row(doc_id, cluster_id, 1))
        stage_timings["assignment_writing"] += perf_counter() - started
        direct_singleton_doc_count += 1
        if int(getattr(summary, "message_count", 0) or 0) > 1:
            direct_singleton_multi_message_doc_count += 1

    try:
        for doc_id in dispatch_plan.direct_singleton_doc_ids:
            emit_summary_singleton(doc_id)

        logger.info(
            "dispatch summary direct_singletons=%d direct_singleton_multi_message=%d "
            "skipped_risky_singletons=%d risky_singleton_fetches=%d force_singletons=%d "
            "scheduled_partitions=%d scheduled_docs=%d scheduled_pair_upper_bound=%d",
            direct_singleton_doc_count,
            direct_singleton_multi_message_doc_count,
            dispatch_plan.skipped_risky_singleton_doc_count,
            dispatch_plan.risky_singleton_fetch_doc_count,
            dispatch_plan.force_singleton_doc_count,
            len(dispatch_plan.scheduled_partitions),
            dispatch_plan.scheduled_doc_count,
            dispatch_plan.scheduled_pair_upper_bound,
        )

        batches = list(batched_partition_items(dispatch_plan.scheduled_partitions, int(batch_size)))
        partitions_done = 0
        docs_processed = 0

        for batch_index, batch in enumerate(batches, start=1):
            cached_sanitized = {}
            cached_prepared = {}
            needs_fetch = list(batch)
            if runtime_cache is not None:
                needs_fetch = []
                for scheduled in batch:
                    sanitized_layer = runtime_cache.read_sanitized(
                        partition_index=scheduled.partition_index,
                        doc_ids=scheduled.doc_ids,
                    )
                    if sanitized_layer is None:
                        needs_fetch.append(scheduled)
                        continue
                    cached_sanitized[scheduled.partition_index] = sanitized_layer
                    prepared_layer = runtime_cache.read_prepared(
                        partition_index=scheduled.partition_index,
                        doc_ids=scheduled.doc_ids,
                        sanitized_manifest=sanitized_layer.manifest,
                    )
                    if prepared_layer is not None:
                        cached_prepared[scheduled.partition_index] = prepared_layer

            batch_doc_ids = [doc_id for item in needs_fetch for doc_id in item.doc_ids]
            started = perf_counter()
            fetched_documents = documents.fetch_documents(batch_doc_ids) if batch_doc_ids else []
            stage_timings["fetch"] += perf_counter() - started
            fetched_lookup = {document.doc_id: document for document in fetched_documents}
            fetched_doc_count += len(fetched_documents)
            if runtime_cache is None and worker_count > 1 and batch:
                work_by_partition_index: dict[int, _PartitionWorkResult] = {}
                with ThreadPoolExecutor(max_workers=worker_count) as executor:
                    futures = {}
                    for scheduled in batch:
                        missing_doc_ids = [doc_id for doc_id in scheduled.doc_ids if doc_id not in fetched_lookup]
                        if missing_doc_ids:
                            raise RuntimeError(
                                f"missing fetched documents for partition {scheduled.partition_index}: {missing_doc_ids[:5]}"
                            )
                        partition_documents = [fetched_lookup[doc_id] for doc_id in scheduled.doc_ids]
                        future = executor.submit(
                            _process_live_partition,
                            partition_index=scheduled.partition_index,
                            partition_documents=partition_documents,
                            config=config,
                            policy=policy,
                            no_evidence_export=no_evidence_export,
                        )
                        futures[future] = scheduled.partition_index
                    for future in as_completed(futures):
                        partition_index = futures[future]
                        try:
                            work_by_partition_index[partition_index] = future.result()
                        except Exception as exc:
                            failed_worker_partition_count += 1
                            raise RuntimeError(f"worker failed for partition {partition_index}") from exc

                worker_partition_count += len(batch)
                for scheduled in batch:
                    work = work_by_partition_index[scheduled.partition_index]
                    stage_timings.update(work.stage_timings_s)
                    sanitation_decision_count += len(work.decision_records)
                    sanitation_counts.update(record.label for record in work.decision_records)
                    sanitized_doc_count += len(work.sanitized_documents)
                    sanitized_message_count += sum(len(document.messages) for document in work.sanitized_documents)
                    if not skip_sanitation_rows:
                        for record in work.decision_records:
                            decision = record.to_decision()
                            if decision.label != "clean":
                                sanitation_writer.write(decision.to_row())
                    if not no_evidence_export:
                        for row in work.evidence_rows:
                            if evidence_rows_written >= EVIDENCE_LIMIT:
                                break
                            started = perf_counter()
                            evidence_writer.write(row)
                            stage_timings["evidence_writing"] += perf_counter() - started
                            evidence_rows_written += 1
                    prepared_documents = work.prepared_documents
                    prepared_by_doc_id = {prepared.document.doc_id: prepared for prepared in prepared_documents}
                    membership = work.membership
                    candidate_pair_count += membership.candidate_pair_count
                    related_comparison_count += membership.related_comparison_count
                    for cluster in membership.clusters:
                        cluster_id = f"cluster_{next_cluster_index:06d}"
                        next_cluster_index += 1
                        cluster_size = len(cluster.doc_ids)
                        if should_materialize_top_cluster_row(cluster_size, cluster.doc_ids):
                            cluster_row = membership_cluster_row(cluster_id, cluster, prepared_by_doc_id)
                            push_top_cluster(top_cluster_rows, cluster_row)
                        cluster_sizes.append(cluster_size)
                        for doc_id in cluster.doc_ids:
                            document = prepared_by_doc_id[doc_id].document
                            started = perf_counter()
                            assignment_writer.write(
                                assignment_row(
                                    document.doc_id,
                                    cluster_id,
                                    cluster_size,
                                    source_doc_id=str(document.metadata.get("source_doc_id", "")),
                                )
                            )
                            stage_timings["assignment_writing"] += perf_counter() - started
                partitions_done += len(batch)
                docs_processed += len(batch_doc_ids)
                logger.info(
                    "progress batch=%d/%d partitions_done=%d/%d docs_fetched=%d/%d sanitized_docs=%d clusters=%d",
                    batch_index,
                    len(batches),
                    partitions_done,
                    len(dispatch_plan.scheduled_partitions),
                    docs_processed,
                    dispatch_plan.scheduled_doc_count,
                    sanitized_doc_count,
                    next_cluster_index,
                )
                continue
            for scheduled in batch:
                sanitized_layer = cached_sanitized.get(scheduled.partition_index)
                prepared_layer = cached_prepared.get(scheduled.partition_index)
                sanitized_manifest = sanitized_layer.manifest if sanitized_layer is not None else None
                prepared_manifest = prepared_layer.manifest if prepared_layer is not None else None

                if sanitized_layer is None:
                    missing_doc_ids = [doc_id for doc_id in scheduled.doc_ids if doc_id not in fetched_lookup]
                    if missing_doc_ids:
                        raise RuntimeError(
                            f"missing fetched documents for partition {scheduled.partition_index}: {missing_doc_ids[:5]}"
                        )
                    partition_documents = [fetched_lookup[doc_id] for doc_id in scheduled.doc_ids]
                    started = perf_counter()
                    sanitized_documents, decisions = sanitize_documents(partition_documents)
                    decision_records = tuple(SanitationDecisionRecord.from_decision(decision) for decision in decisions.values())
                    stage_timings["sanitation"] += perf_counter() - started
                    if runtime_cache is not None:
                        sanitized_manifest = runtime_cache.write_sanitized(
                            partition_index=scheduled.partition_index,
                            doc_ids=scheduled.doc_ids,
                            documents=sanitized_documents,
                            decisions=decisions,
                        )
                else:
                    sanitized_documents = sanitized_layer.documents
                    decision_records = sanitized_layer.decision_records

                sanitation_decision_count += len(decision_records)
                sanitation_counts.update(record.label for record in decision_records)
                sanitized_doc_count += len(sanitized_documents)
                sanitized_message_count += sum(len(document.messages) for document in sanitized_documents)
                if not skip_sanitation_rows:
                    for record in decision_records:
                        decision = record.to_decision()
                        if decision.label != "clean":
                            sanitation_writer.write(decision.to_row())

                if prepared_layer is None:
                    started = perf_counter()
                    prepared_documents = tuple(prepare_document(document, config) for document in sanitized_documents)
                    stage_timings["preparation"] += perf_counter() - started
                    if runtime_cache is not None and sanitized_manifest is not None:
                        prepared_manifest = runtime_cache.write_prepared(
                            partition_index=scheduled.partition_index,
                            doc_ids=scheduled.doc_ids,
                            prepared_documents=prepared_documents,
                            sanitized_manifest=sanitized_manifest,
                        )
                else:
                    prepared_documents = prepared_layer.prepared_documents

                prepared_by_doc_id = {prepared.document.doc_id: prepared for prepared in prepared_documents}

                comparisons = None
                if runtime_cache is not None and prepared_manifest is not None:
                    candidate_layer = runtime_cache.read_candidate_pairs(
                        partition_index=scheduled.partition_index,
                        doc_ids=scheduled.doc_ids,
                        prepared_manifest=prepared_manifest,
                    )
                    candidate_records = None
                    candidate_manifest = None
                    if candidate_layer is not None:
                        candidate_records = candidate_layer.records
                        candidate_manifest = candidate_layer.manifest
                    elif runtime_cache.write_enabled:
                        candidate_records = runtime_cache.build_candidate_pairs(
                            partition_index=scheduled.partition_index,
                            prepared_documents=prepared_documents,
                            config=config,
                        )
                        candidate_manifest = runtime_cache.write_candidate_pairs(
                            partition_index=scheduled.partition_index,
                            doc_ids=scheduled.doc_ids,
                            records=candidate_records,
                            prepared_manifest=prepared_manifest,
                        )

                    if candidate_records is not None and candidate_manifest is not None:
                        pair_feature_layer = runtime_cache.read_pair_features(
                            partition_index=scheduled.partition_index,
                            doc_ids=scheduled.doc_ids,
                            prepared_manifest=prepared_manifest,
                            candidate_pair_manifest=candidate_manifest,
                        )
                        pair_feature_records = None
                        if pair_feature_layer is not None:
                            pair_feature_records = pair_feature_layer.records
                        elif runtime_cache.write_enabled:
                            pair_feature_records = runtime_cache.build_pair_features(
                                records=candidate_records,
                                prepared_documents=prepared_documents,
                                config=config,
                            )
                            runtime_cache.write_pair_features(
                                partition_index=scheduled.partition_index,
                                doc_ids=scheduled.doc_ids,
                                records=pair_feature_records,
                                prepared_manifest=prepared_manifest,
                                candidate_pair_manifest=candidate_manifest,
                            )
                        if pair_feature_records is not None:
                            comparisons = runtime_cache.comparisons_from_pair_features(pair_feature_records, config)

                started = perf_counter()
                membership = build_cluster_membership(
                    prepared_documents,
                    config,
                    policy,
                    evidence_sink=evidence_sink,
                    comparisons=comparisons,
                )
                stage_timings["membership_comparison"] += perf_counter() - started
                candidate_pair_count += membership.candidate_pair_count
                related_comparison_count += membership.related_comparison_count
                evidence_rows_written = evidence_sink.rows_written
                for cluster in membership.clusters:
                    cluster_id = f"cluster_{next_cluster_index:06d}"
                    next_cluster_index += 1
                    cluster_size = len(cluster.doc_ids)
                    if should_materialize_top_cluster_row(cluster_size, cluster.doc_ids):
                        cluster_row = membership_cluster_row(cluster_id, cluster, prepared_by_doc_id)
                        push_top_cluster(top_cluster_rows, cluster_row)
                    cluster_sizes.append(cluster_size)
                    for doc_id in cluster.doc_ids:
                        document = prepared_by_doc_id[doc_id].document
                        started = perf_counter()
                        assignment_writer.write(
                            assignment_row(
                                document.doc_id,
                                cluster_id,
                                cluster_size,
                                source_doc_id=str(document.metadata.get("source_doc_id", "")),
                            )
                        )
                        stage_timings["assignment_writing"] += perf_counter() - started
            partitions_done += len(batch)
            docs_processed += len(batch_doc_ids)
            logger.info(
                "progress batch=%d/%d partitions_done=%d/%d docs_fetched=%d/%d sanitized_docs=%d clusters=%d",
                batch_index,
                len(batches),
                partitions_done,
                len(dispatch_plan.scheduled_partitions),
                docs_processed,
                dispatch_plan.scheduled_doc_count,
                sanitized_doc_count,
                next_cluster_index,
            )

        if hasattr(evidence_sink, "elapsed_s"):
            stage_timings["evidence_writing"] += float(getattr(evidence_sink, "elapsed_s"))
        else:
            stage_timings["evidence_writing"] += 0.0

        return ClusterPipelineExecutionResult(
            top_cluster_rows=tuple(top_cluster_rows),
            cluster_sizes=tuple(cluster_sizes),
            candidate_pair_count=candidate_pair_count,
            related_comparison_count=related_comparison_count,
            sanitation_counts=sanitation_counts,
            sanitation_decision_count=sanitation_decision_count,
            sanitized_doc_count=sanitized_doc_count,
            sanitized_message_count=sanitized_message_count,
            fetched_doc_count=fetched_doc_count,
            direct_singleton_doc_count=direct_singleton_doc_count,
            direct_singleton_multi_message_doc_count=direct_singleton_multi_message_doc_count,
            evidence_rows_written=evidence_rows_written,
            cluster_count=next_cluster_index,
            stage_timings_s=dict(stage_timings),
            cache_layers=runtime_cache.metrics() if runtime_cache is not None else {},
            worker_partition_count=worker_partition_count,
            failed_worker_partition_count=failed_worker_partition_count,
        )
    finally:
        artifact_writers.close()


__all__ = [
    "ClusterPipelineExecutionResult",
    "DocumentFetcher",
    "execute_cluster_pipeline_partitions",
]

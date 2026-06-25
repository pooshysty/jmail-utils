"""Candidate discovery and strong-identifier indexes for risky-singleton recovery."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Mapping, Sequence

from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.subject import normalize_subject

from jmail_utils.repair.cluster.artifacts import TOP_CLUSTER_LIMIT
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.pipeline import (
    prepartition_doc_ids_via_summaries,
    singleton_summary_requires_fetch,
    summary_primary_subject,
)
from jmail_utils.repair.cluster.recovery.constants import _CLUSTER_SUFFIX_RE
from jmail_utils.repair.cluster.recovery.fragments import _batched, _materialize_records_for_raw_document
from jmail_utils.repair.cluster.recovery.keys import _index_add, _index_get, _message_key_bundle
from jmail_utils.repair.cluster.recovery.models import AssignmentRecord, RecoveredComponent, _ProbeSummary

def _next_cluster_index(records: Sequence[AssignmentRecord]) -> int:
    next_index = 0
    for record in records:
        match = _CLUSTER_SUFFIX_RE.search(record.cluster_id)
        if not match:
            continue
        next_index = max(next_index, int(match.group(1)) + 1)
    return next_index


def _top_cluster_ids(cluster_sizes: Mapping[str, int], *, limit: int = TOP_CLUSTER_LIMIT) -> list[str]:
    ordered = sorted(cluster_sizes.items(), key=lambda item: (-int(item[1]), str(item[0])))
    return [cluster_id for cluster_id, _ in ordered[:limit]]

def find_risky_singleton_doc_ids(
    summary_store: CorpusSummaries,
    *,
    config: MergeConfig | None = None,
    force_singleton_primary_subject: Sequence[str] = (),
) -> tuple[set[str], dict[str, object]]:
    config = config or MergeConfig()
    partitions, summaries = prepartition_doc_ids_via_summaries(summary_store, config)
    summary_by_doc_id = {summary.doc_id: summary for summary in summaries}
    force_subjects = {
        normalize_subject(value)
        for value in force_singleton_primary_subject
        if normalize_subject(value)
    }
    risky_doc_ids: set[str] = set()
    partition_sizes = [len(partition) for partition in partitions]
    singleton_partition_count = 0
    for partition in partitions:
        if len(partition) != 1:
            continue
        singleton_partition_count += 1
        doc_id = partition[0]
        summary = summary_by_doc_id[doc_id]
        primary_subject = summary_primary_subject(summary, config)
        if primary_subject and primary_subject in force_subjects:
            continue
        if singleton_summary_requires_fetch(summary):
            risky_doc_ids.add(doc_id)
    stats = {
        "partition_count": len(partitions),
        "largest_partition_size": max(partition_sizes, default=0),
        "singleton_partition_count": singleton_partition_count,
        "pair_upper_bound": sum(size * (size - 1) // 2 for size in partition_sizes),
        "risky_singleton_partition_count": len(risky_doc_ids),
        "force_singleton_subject_count": len(force_subjects),
    }
    return risky_doc_ids, stats


def build_strong_cluster_index(
    documents: CorpusDocuments,
    baseline_records: Sequence[AssignmentRecord],
    *,
    excluded_source_doc_ids: set[str] | None = None,
    config: MergeConfig | None = None,
    batch_size: int = 5000,
) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    config = config or MergeConfig()
    excluded = excluded_source_doc_ids or set()
    records_by_source: dict[str, list[AssignmentRecord]] = defaultdict(list)
    for record in baseline_records:
        if record.raw_source_doc_id in excluded:
            continue
        records_by_source[record.raw_source_doc_id].append(record)

    primary_index: dict[str, object] = {}
    supporting_index: dict[str, object] = {}
    stats: Counter[str] = Counter(
        {
            "raw_source_doc_count": len(records_by_source),
            "excluded_source_doc_count": len(excluded),
            "materialized_doc_count": 0,
            "indexed_message_count": 0,
            "primary_key_assignment_count": 0,
            "supporting_key_assignment_count": 0,
        }
    )
    primary_key_type_counts: Counter[str] = Counter()
    supporting_key_type_counts: Counter[str] = Counter()

    raw_source_doc_ids = sorted(records_by_source)
    for batch_doc_ids in _batched(raw_source_doc_ids, max(1, int(batch_size))):
        fetched = {document.doc_id: document for document in documents.fetch_documents(batch_doc_ids)}
        for source_doc_id in batch_doc_ids:
            raw_document = fetched.get(source_doc_id)
            if raw_document is None:
                raise RuntimeError(f"missing fetched source document for recovery index: {source_doc_id}")
            for record, document in _materialize_records_for_raw_document(raw_document, records_by_source[source_doc_id]):
                stats["materialized_doc_count"] += 1
                for message in document.messages:
                    stats["indexed_message_count"] += 1
                    bundle = _message_key_bundle(message, config)
                    for key_type, keys in bundle.primary_by_type.items():
                        if not keys:
                            continue
                        primary_key_type_counts[key_type] += len(keys)
                        for key in keys:
                            _index_add(primary_index, key, record.cluster_id)
                            stats["primary_key_assignment_count"] += 1
                    for key_type, keys in bundle.supporting_by_type.items():
                        if not keys:
                            continue
                        supporting_key_type_counts[key_type] += len(keys)
                        for key in keys:
                            _index_add(supporting_index, key, record.cluster_id)
                            stats["supporting_key_assignment_count"] += 1

    index_stats = {
        **dict(stats),
        "primary_bucket_count": len(primary_index),
        "supporting_bucket_count": len(supporting_index),
        "primary_key_type_counts": dict(primary_key_type_counts),
        "supporting_key_type_counts": dict(supporting_key_type_counts),
    }
    return {"primary": primary_index, "supporting": supporting_index}, index_stats


def _probe_component(
    component: RecoveredComponent,
    strong_index: Mapping[str, Mapping[str, object]],
    config: MergeConfig,
) -> _ProbeSummary:
    primary_cluster_hits: set[str] = set()
    supporting_cluster_hits: set[str] = set()
    primary_hit_count = 0
    supporting_hit_count = 0
    hit_key_types: set[str] = set()

    for message in component.document.messages:
        bundle = _message_key_bundle(message, config)
        for key_type, keys in bundle.primary_by_type.items():
            if not keys:
                continue
            for key in keys:
                clusters = _index_get(strong_index["primary"], key)
                if not clusters:
                    continue
                primary_hit_count += 1
                hit_key_types.add(key_type)
                primary_cluster_hits.update(clusters)
        for key_type, keys in bundle.supporting_by_type.items():
            if not keys:
                continue
            for key in keys:
                clusters = _index_get(strong_index["supporting"], key)
                if not clusters:
                    continue
                supporting_hit_count += 1
                hit_key_types.add(key_type)
                supporting_cluster_hits.update(clusters)

    if not primary_cluster_hits:
        return _ProbeSummary(
            status="leave_singleton",
            primary_hit_count=primary_hit_count,
            supporting_hit_count=supporting_hit_count,
            hit_key_types=tuple(sorted(hit_key_types)),
        )

    if len(primary_cluster_hits) > 1:
        return _ProbeSummary(
            status="quarantine",
            primary_hit_count=primary_hit_count,
            supporting_hit_count=supporting_hit_count,
            hit_key_types=tuple(sorted(hit_key_types)),
            conflicting_cluster_ids=tuple(sorted(primary_cluster_hits)),
        )

    target_cluster_id = next(iter(primary_cluster_hits))
    supporting_conflicts = supporting_cluster_hits - {target_cluster_id}
    if supporting_conflicts:
        return _ProbeSummary(
            status="quarantine",
            primary_hit_count=primary_hit_count,
            supporting_hit_count=supporting_hit_count,
            hit_key_types=tuple(sorted(hit_key_types)),
            conflicting_cluster_ids=tuple(sorted(primary_cluster_hits | supporting_conflicts)),
        )

    return _ProbeSummary(
        status="attach",
        target_cluster_id=target_cluster_id,
        primary_hit_count=primary_hit_count,
        supporting_hit_count=supporting_hit_count,
        hit_key_types=tuple(sorted(hit_key_types)),
    )

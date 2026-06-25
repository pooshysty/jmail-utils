"""Partition dispatch planning for the streamed clustering pipeline.

This module decides which prepartitions can be finalized from summaries and
which must be fetched for full document comparison. It consumes summary rows and
pipeline options. It does not fetch documents, write artifacts, or run merge
heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from jmail_utils.corpus.blocking import DocumentSummary

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition
from jmail_utils.repair.cluster.pipeline.partitions import singleton_summary_requires_fetch, summary_primary_subject


@dataclass(frozen=True)
class PipelineDispatchPlan:
    direct_singleton_doc_ids: tuple[str, ...]
    scheduled_partitions: tuple[ScheduledPartition, ...]
    scheduled_partition_sizes: tuple[int, ...]
    force_singleton_doc_count: int
    skipped_risky_singleton_doc_count: int
    risky_singleton_fetch_doc_count: int

    @property
    def scheduled_doc_count(self) -> int:
        return sum(len(partition.doc_ids) for partition in self.scheduled_partitions)

    @property
    def scheduled_pair_upper_bound(self) -> int:
        return sum(size * (size - 1) // 2 for size in self.scheduled_partition_sizes)


def plan_pipeline_dispatch(
    partitions: Sequence[tuple[str, ...]],
    summary_by_doc_id: Mapping[str, DocumentSummary],
    config: MergeConfig,
    *,
    force_singleton_subjects: set[str],
    fetch_all_singleton_prepartitions: bool,
    skip_risky_singleton_fetches: bool,
) -> PipelineDispatchPlan:
    direct_singletons: list[str] = []
    scheduled_partitions: list[ScheduledPartition] = []
    scheduled_partition_sizes: list[int] = []
    force_singleton_doc_count = 0
    risky_singleton_fetch_doc_count = 0
    skipped_risky_singleton_doc_count = 0

    for partition_index, partition in enumerate(partitions):
        remaining_doc_ids = list(partition)
        if force_singleton_subjects:
            forced_doc_ids = [
                doc_id
                for doc_id in remaining_doc_ids
                if summary_primary_subject(summary_by_doc_id[doc_id], config) in force_singleton_subjects
            ]
            if forced_doc_ids:
                forced_doc_id_set = set(forced_doc_ids)
                direct_singletons.extend(forced_doc_ids)
                force_singleton_doc_count += len(forced_doc_ids)
                remaining_doc_ids = [doc_id for doc_id in remaining_doc_ids if doc_id not in forced_doc_id_set]
        if not remaining_doc_ids:
            continue
        if len(remaining_doc_ids) == 1 and not fetch_all_singleton_prepartitions:
            summary = summary_by_doc_id[remaining_doc_ids[0]]
            requires_fetch = singleton_summary_requires_fetch(summary)
            if skip_risky_singleton_fetches or not requires_fetch:
                direct_singletons.append(remaining_doc_ids[0])
                if requires_fetch:
                    skipped_risky_singleton_doc_count += 1
                continue
            risky_singleton_fetch_doc_count += 1
        scheduled_partitions.append(
            ScheduledPartition(partition_index=partition_index, doc_ids=tuple(remaining_doc_ids))
        )
        scheduled_partition_sizes.append(len(remaining_doc_ids))

    return PipelineDispatchPlan(
        direct_singleton_doc_ids=tuple(direct_singletons),
        scheduled_partitions=tuple(scheduled_partitions),
        scheduled_partition_sizes=tuple(scheduled_partition_sizes),
        force_singleton_doc_count=force_singleton_doc_count,
        skipped_risky_singleton_doc_count=skipped_risky_singleton_doc_count,
        risky_singleton_fetch_doc_count=risky_singleton_fetch_doc_count,
    )


__all__ = ["PipelineDispatchPlan", "plan_pipeline_dispatch"]

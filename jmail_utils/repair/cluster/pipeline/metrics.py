"""Metrics payload builders for the linked-cluster pipeline."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.repair.cluster.artifacts import threshold_counts
from jmail_utils.repair.cluster.pipeline.partitions import SummaryPartitionPlan
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan


def sanitation_summary(decision_count: int, sanitation_counts: Mapping[str, int]) -> dict[str, int]:
    return {
        "decision_count": int(decision_count),
        "clean_count": int(sanitation_counts.get("clean", 0)),
        "review_count": int(sanitation_counts.get("review", 0)),
        "explode_count": int(sanitation_counts.get("explode", 0)),
        "quarantine_count": int(sanitation_counts.get("quarantine", 0)),
    }


def prepartition_only_metrics(
    *,
    parquet: str | Path,
    policy_name: str,
    row_count: int,
    raw_doc_count: int,
    loaded_doc_count: int,
    partition_plan: SummaryPartitionPlan,
    safe_alias_report: Mapping[str, object],
    cache: Mapping[str, object] | None = None,
    workers: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "parquet": str(Path(parquet).expanduser().resolve()),
        "policy": str(policy_name),
        "raw_row_count": int(row_count),
        "raw_doc_count": int(raw_doc_count),
        "loaded_doc_count": int(loaded_doc_count),
        "partition_count": len(partition_plan.filtered_partitions),
        "largest_partition_size": max(partition_plan.filtered_partition_sizes, default=0),
        "partition_threshold_counts": threshold_counts(partition_plan.filtered_partition_sizes),
        "partition_pair_upper_bound": partition_plan.filtered_pair_upper_bound,
        "cache": dict(cache or {"mode": "off", "dir": "", "layers": {}}),
        "workers": dict(workers or {"count": 1, "partition_count": 0, "failed_partition_count": 0}),
        "safe_alias_report": dict(safe_alias_report),
    }


def final_pipeline_metrics(
    *,
    parquet: str | Path,
    policy_name: str,
    row_count: int,
    raw_doc_count: int,
    loaded_doc_count: int,
    sanitized_doc_count: int,
    sanitized_message_count: int,
    sanitation_decision_count: int,
    sanitation_counts: Counter[str],
    partition_plan: SummaryPartitionPlan,
    dispatch_plan: PipelineDispatchPlan,
    candidate_pair_count: int,
    related_comparison_count: int,
    related_evidence_count: int,
    cluster_count: int,
    cluster_sizes: Sequence[int],
    direct_singleton_doc_count: int,
    direct_singleton_multi_message_doc_count: int,
    fetched_doc_count: int,
    stage_timings_s: Mapping[str, float],
    safe_alias_report: Mapping[str, object],
    cache: Mapping[str, object] | None = None,
    workers: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "parquet": str(Path(parquet).expanduser().resolve()),
        "policy": str(policy_name),
        "raw_row_count": int(row_count),
        "raw_doc_count": int(raw_doc_count),
        "loaded_doc_count": int(loaded_doc_count),
        "sanitized_doc_count": int(sanitized_doc_count),
        "sanitized_message_count": int(sanitized_message_count),
        "sanitation": sanitation_summary(sanitation_decision_count, sanitation_counts),
        "partition_count": len(partition_plan.filtered_partitions),
        "largest_partition_size": max(partition_plan.filtered_partition_sizes, default=0),
        "partition_threshold_counts": threshold_counts(partition_plan.filtered_partition_sizes),
        "partition_pair_upper_bound": partition_plan.filtered_pair_upper_bound,
        "scheduled_partition_count": len(dispatch_plan.scheduled_partitions),
        "largest_scheduled_partition_size": max(dispatch_plan.scheduled_partition_sizes, default=0),
        "scheduled_partition_pair_upper_bound": dispatch_plan.scheduled_pair_upper_bound,
        "candidate_pair_count": int(candidate_pair_count),
        "related_comparison_count": int(related_comparison_count),
        "related_evidence_count": int(related_evidence_count),
        "cluster_count": int(cluster_count),
        "largest_cluster_size": max(cluster_sizes, default=0),
        "cluster_threshold_counts": threshold_counts(cluster_sizes),
        "direct_singleton_doc_count": int(direct_singleton_doc_count),
        "direct_singleton_multi_message_doc_count": int(direct_singleton_multi_message_doc_count),
        "force_singleton_doc_count": dispatch_plan.force_singleton_doc_count,
        "skipped_risky_singleton_doc_count": dispatch_plan.skipped_risky_singleton_doc_count,
        "risky_singleton_fetch_doc_count": dispatch_plan.risky_singleton_fetch_doc_count,
        "scheduled_doc_count": dispatch_plan.scheduled_doc_count,
        "fetched_doc_count": int(fetched_doc_count),
        "cache": dict(cache or {"mode": "off", "dir": "", "layers": {}}),
        "workers": dict(workers or {"count": 1, "partition_count": 0, "failed_partition_count": 0}),
        "stage_timings_s": {key: round(float(value), 6) for key, value in sorted(stage_timings_s.items())},
        "safe_alias_report": dict(safe_alias_report),
    }


__all__ = ["final_pipeline_metrics", "prepartition_only_metrics", "sanitation_summary"]

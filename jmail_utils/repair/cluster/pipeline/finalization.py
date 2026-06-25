"""Final artifact writing for the streamed clustering pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
    CLUSTER_SUMMARY_FIELDS,
    LARGEST_CLUSTER_RECORD_TYPE,
    SIZE_DISTRIBUTION_FIELDS,
    size_distribution,
    write_json,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.pipeline.execution import ClusterPipelineExecutionResult
from jmail_utils.repair.cluster.pipeline.metrics import final_pipeline_metrics, prepartition_only_metrics
from jmail_utils.repair.cluster.pipeline.models import ClusterPipelineResult
from jmail_utils.repair.cluster.pipeline.outputs import (
    ClusterPipelineOutputFiles,
    final_cluster_pipeline_paths,
    prepartition_cluster_pipeline_paths,
)
from jmail_utils.repair.cluster.pipeline.partitions import SummaryPartitionPlan
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan


def write_prepartition_cluster_pipeline_result(
    *,
    destination: str | Path,
    parquet: str | Path,
    policy_name: str,
    row_count: int,
    raw_doc_count: int,
    loaded_doc_count: int,
    partition_plan: SummaryPartitionPlan,
    safe_alias_report: Mapping[str, object],
    safe_alias_report_json: str | Path | None,
    manifest_json: str | Path,
    partition_size_distribution_jsonl: str | Path,
    largest_partitions_jsonl: str | Path,
    cache: Mapping[str, object] | None = None,
    workers: Mapping[str, object] | None = None,
) -> ClusterPipelineResult:
    metrics = prepartition_only_metrics(
        parquet=parquet,
        policy_name=policy_name,
        row_count=row_count,
        raw_doc_count=raw_doc_count,
        loaded_doc_count=loaded_doc_count,
        partition_plan=partition_plan,
        safe_alias_report=safe_alias_report,
        cache=cache,
        workers=workers,
    )
    metrics_json = Path(destination) / "metrics.json"
    write_json(metrics_json, metrics)
    paths = prepartition_cluster_pipeline_paths(
        destination=destination,
        manifest_json=manifest_json,
        metrics_json=metrics_json,
        partition_size_distribution_jsonl=partition_size_distribution_jsonl,
        largest_partitions_jsonl=largest_partitions_jsonl,
        safe_alias_report_json=safe_alias_report_json,
    )
    return ClusterPipelineResult(paths=paths, metrics=metrics)


def write_final_cluster_pipeline_result(
    *,
    destination: str | Path,
    parquet: str | Path,
    policy_name: str,
    row_count: int,
    raw_doc_count: int,
    loaded_doc_count: int,
    partition_plan: SummaryPartitionPlan,
    dispatch_plan: PipelineDispatchPlan,
    execution: ClusterPipelineExecutionResult,
    safe_alias_report: Mapping[str, object],
    safe_alias_report_json: str | Path | None,
    output_files: ClusterPipelineOutputFiles,
    manifest_json: str | Path,
    partition_size_distribution_jsonl: str | Path,
    largest_partitions_jsonl: str | Path,
    skip_sanitation_rows: bool,
    no_evidence_export: bool,
    cache: Mapping[str, object] | None = None,
    workers: Mapping[str, object] | None = None,
) -> ClusterPipelineResult:
    cluster_size_distribution_rows = size_distribution(execution.cluster_sizes)
    write_jsonl_rows(
        output_files.cluster_size_distribution_jsonl,
        cluster_size_distribution_rows,
        record_type=CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
        fieldnames=SIZE_DISTRIBUTION_FIELDS,
    )
    write_jsonl_rows(
        output_files.largest_clusters_jsonl,
        execution.top_cluster_rows,
        record_type=LARGEST_CLUSTER_RECORD_TYPE,
        fieldnames=CLUSTER_SUMMARY_FIELDS,
    )

    metrics = final_pipeline_metrics(
        parquet=parquet,
        policy_name=policy_name,
        row_count=row_count,
        raw_doc_count=raw_doc_count,
        loaded_doc_count=loaded_doc_count,
        sanitized_doc_count=execution.sanitized_doc_count,
        sanitized_message_count=execution.sanitized_message_count,
        sanitation_decision_count=execution.sanitation_decision_count,
        sanitation_counts=execution.sanitation_counts,
        partition_plan=partition_plan,
        dispatch_plan=dispatch_plan,
        candidate_pair_count=execution.candidate_pair_count,
        related_comparison_count=execution.related_comparison_count,
        related_evidence_count=execution.evidence_rows_written,
        cluster_count=execution.cluster_count,
        cluster_sizes=execution.cluster_sizes,
        direct_singleton_doc_count=execution.direct_singleton_doc_count,
        direct_singleton_multi_message_doc_count=execution.direct_singleton_multi_message_doc_count,
        fetched_doc_count=execution.fetched_doc_count,
        stage_timings_s=execution.stage_timings_s,
        safe_alias_report=safe_alias_report,
        cache=cache,
        workers=workers,
    )
    metrics_json = Path(destination) / "metrics.json"
    write_json(metrics_json, metrics)
    paths = final_cluster_pipeline_paths(
        destination=destination,
        manifest_json=manifest_json,
        metrics_json=metrics_json,
        partition_size_distribution_jsonl=partition_size_distribution_jsonl,
        largest_partitions_jsonl=largest_partitions_jsonl,
        safe_alias_report_json=safe_alias_report_json,
        output_files=output_files,
        skip_sanitation_rows=skip_sanitation_rows,
        no_evidence_export=no_evidence_export,
    )
    return ClusterPipelineResult(paths=paths, metrics=metrics)


__all__ = [
    "write_final_cluster_pipeline_result",
    "write_prepartition_cluster_pipeline_result",
]

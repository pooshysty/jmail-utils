from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from jmail_utils.repair.cluster.pipeline.execution import ClusterPipelineExecutionResult
from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
    LARGEST_CLUSTER_RECORD_TYPE,
    read_jsonl_rows,
)
from jmail_utils.repair.cluster.pipeline.finalization import (
    write_final_cluster_pipeline_result,
    write_prepartition_cluster_pipeline_result,
)
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition
from jmail_utils.repair.cluster.pipeline.outputs import cluster_pipeline_output_files
from jmail_utils.repair.cluster.pipeline.partitions import SummaryPartitionPlan
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan


def _partition_plan() -> SummaryPartitionPlan:
    return SummaryPartitionPlan(
        doc_ids=("doc-1", "doc-2", "doc-3"),
        partitions=(("doc-1", "doc-2"), ("doc-3",)),
        document_summaries=(),
        summary_by_doc_id={},
        partition_sizes_all=(2, 1),
        singleton_partition_count=1,
        pair_upper_bound_all=1,
        filtered_partitions=(("doc-1", "doc-2"),),
        filtered_partition_sizes=(2,),
        filtered_pair_upper_bound=1,
    )


def _dispatch_plan() -> PipelineDispatchPlan:
    return PipelineDispatchPlan(
        direct_singleton_doc_ids=("doc-3",),
        scheduled_partitions=(ScheduledPartition(partition_index=0, doc_ids=("doc-1", "doc-2")),),
        scheduled_partition_sizes=(2,),
        force_singleton_doc_count=1,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_write_prepartition_cluster_pipeline_result_writes_metrics_and_paths(tmp_path: Path) -> None:
    result = write_prepartition_cluster_pipeline_result(
        destination=tmp_path,
        parquet=tmp_path / "emails.parquet",
        policy_name="scoped_thread",
        row_count=10,
        raw_doc_count=3,
        loaded_doc_count=3,
        partition_plan=_partition_plan(),
        safe_alias_report={"added_email_aliases": 1},
        safe_alias_report_json=tmp_path / "safe_alias_report.json",
        manifest_json=tmp_path / "manifest.json",
        partition_size_distribution_jsonl=tmp_path / "partition_size_distribution.jsonl",
        largest_partitions_jsonl=tmp_path / "largest_partitions.jsonl",
    )

    metrics_json = tmp_path / "metrics.json"
    assert _read_json(metrics_json) == result.metrics
    assert result.metrics["partition_count"] == 1
    assert result.metrics["safe_alias_report"] == {"added_email_aliases": 1}
    assert result.paths.metrics_json == metrics_json
    assert result.paths.cluster_assignments_jsonl is None
    assert result.paths.partition_size_distribution_jsonl == tmp_path / "partition_size_distribution.jsonl"
    assert result.paths.largest_partitions_jsonl == tmp_path / "largest_partitions.jsonl"


def test_write_final_cluster_pipeline_result_writes_artifacts_metrics_and_paths(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)
    execution = ClusterPipelineExecutionResult(
        top_cluster_rows=(
            {
                "cluster_id": "cluster_000001",
                "cluster_size": 3,
                "message_count": 4,
                "canonical_message_count": 2,
                "doc_ids": "doc-1 | doc-2 | doc-3",
                "source_doc_ids": "",
                "top_subjects": "meeting",
                "top_senders": "alice@example.com",
            },
        ),
        cluster_sizes=(1, 3),
        candidate_pair_count=4,
        related_comparison_count=3,
        sanitation_counts=Counter({"clean": 2, "review": 1}),
        sanitation_decision_count=3,
        sanitized_doc_count=3,
        sanitized_message_count=4,
        fetched_doc_count=2,
        direct_singleton_doc_count=1,
        direct_singleton_multi_message_doc_count=1,
        evidence_rows_written=2,
        cluster_count=2,
        stage_timings_s={"fetch": 0.25, "membership_comparison": 0.5},
    )

    result = write_final_cluster_pipeline_result(
        destination=tmp_path,
        parquet=tmp_path / "emails.parquet",
        policy_name="scoped_thread",
        row_count=10,
        raw_doc_count=3,
        loaded_doc_count=3,
        partition_plan=_partition_plan(),
        dispatch_plan=_dispatch_plan(),
        execution=execution,
        safe_alias_report={"added_sender_aliases": 2},
        safe_alias_report_json=None,
        output_files=files,
        manifest_json=tmp_path / "manifest.json",
        partition_size_distribution_jsonl=tmp_path / "partition_size_distribution.jsonl",
        largest_partitions_jsonl=tmp_path / "largest_partitions.jsonl",
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )

    assert _read_json(tmp_path / "metrics.json") == result.metrics
    assert result.metrics["largest_cluster_size"] == 3
    assert result.metrics["related_comparison_count"] == 3
    assert result.metrics["related_evidence_count"] == 2
    assert result.metrics["stage_timings_s"] == {"fetch": 0.25, "membership_comparison": 0.5}
    assert result.metrics["sanitation"] == {
        "decision_count": 3,
        "clean_count": 2,
        "review_count": 1,
        "explode_count": 0,
        "quarantine_count": 0,
    }
    assert read_jsonl_rows(files.cluster_size_distribution_jsonl, record_type=CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE) == [
        {"size": "1", "count": "1"},
        {"size": "3", "count": "1"},
    ]
    assert read_jsonl_rows(files.largest_clusters_jsonl, record_type=LARGEST_CLUSTER_RECORD_TYPE)[0]["cluster_id"] == "cluster_000001"
    assert result.paths.cluster_assignments_jsonl == files.cluster_assignments_jsonl
    assert result.paths.sanitation_decisions_jsonl is None
    assert result.paths.related_evidence_jsonl is None
    assert result.paths.cluster_size_distribution_jsonl == files.cluster_size_distribution_jsonl
    assert result.paths.largest_clusters_jsonl == files.largest_clusters_jsonl

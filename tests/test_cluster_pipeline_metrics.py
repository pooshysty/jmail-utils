from __future__ import annotations

from collections import Counter
from pathlib import Path

from jmail_utils.repair.cluster.pipeline.metrics import (
    final_pipeline_metrics,
    prepartition_only_metrics,
    sanitation_summary,
)
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition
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
        skipped_risky_singleton_doc_count=2,
        risky_singleton_fetch_doc_count=3,
    )


def test_sanitation_summary_uses_expected_counts() -> None:
    assert sanitation_summary(5, Counter({"clean": 2, "review": 1, "explode": 1, "quarantine": 1})) == {
        "decision_count": 5,
        "clean_count": 2,
        "review_count": 1,
        "explode_count": 1,
        "quarantine_count": 1,
    }


def test_prepartition_only_metrics_shape(tmp_path: Path) -> None:
    parquet = tmp_path / "emails.parquet"

    metrics = prepartition_only_metrics(
        parquet=parquet,
        policy_name="scoped_thread",
        row_count=10,
        raw_doc_count=3,
        loaded_doc_count=3,
        partition_plan=_partition_plan(),
        safe_alias_report={"added_email_aliases": 1},
    )

    assert metrics["parquet"] == str(parquet.resolve())
    assert metrics["policy"] == "scoped_thread"
    assert metrics["partition_count"] == 1
    assert metrics["partition_threshold_counts"] == {">=2": 1, ">=5": 0, ">=10": 0, ">=20": 0, ">=50": 0, ">=100": 0, ">=200": 0, ">=500": 0}
    assert metrics["cache"] == {"mode": "off", "dir": "", "layers": {}}
    assert metrics["workers"] == {"count": 1, "partition_count": 0, "failed_partition_count": 0}
    assert metrics["safe_alias_report"] == {"added_email_aliases": 1}


def test_final_pipeline_metrics_shape(tmp_path: Path) -> None:
    parquet = tmp_path / "emails.parquet"

    metrics = final_pipeline_metrics(
        parquet=parquet,
        policy_name="scoped_thread",
        row_count=10,
        raw_doc_count=3,
        loaded_doc_count=3,
        sanitized_doc_count=4,
        sanitized_message_count=5,
        sanitation_decision_count=3,
        sanitation_counts=Counter({"clean": 2, "review": 1}),
        partition_plan=_partition_plan(),
        dispatch_plan=_dispatch_plan(),
        candidate_pair_count=7,
        related_comparison_count=6,
        related_evidence_count=8,
        cluster_count=9,
        cluster_sizes=(1, 2, 10),
        direct_singleton_doc_count=1,
        direct_singleton_multi_message_doc_count=1,
        fetched_doc_count=2,
        stage_timings_s={"fetch": 0.1234567, "membership_comparison": 1.5},
        safe_alias_report={"added_sender_aliases": 2},
    )

    assert metrics["sanitation"]["review_count"] == 1
    assert metrics["scheduled_partition_count"] == 1
    assert metrics["scheduled_doc_count"] == 2
    assert metrics["scheduled_partition_pair_upper_bound"] == 1
    assert metrics["candidate_pair_count"] == 7
    assert metrics["related_comparison_count"] == 6
    assert metrics["related_evidence_count"] == 8
    assert metrics["largest_cluster_size"] == 10
    assert metrics["force_singleton_doc_count"] == 1
    assert metrics["cache"] == {"mode": "off", "dir": "", "layers": {}}
    assert metrics["workers"] == {"count": 1, "partition_count": 0, "failed_partition_count": 0}
    assert metrics["stage_timings_s"] == {"fetch": 0.123457, "membership_comparison": 1.5}
    assert metrics["safe_alias_report"] == {"added_sender_aliases": 2}

from __future__ import annotations

from collections import Counter
from pathlib import Path

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.pipeline.config import ClusterPipelineMergeSetup
from jmail_utils.repair.cluster.pipeline.execution import ClusterPipelineExecutionResult
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition
from jmail_utils.repair.cluster.pipeline.partitions import SummaryPartitionPlan
from jmail_utils.repair.cluster.pipeline.runner import run_corpus_cluster_pipeline
from jmail_utils.repair.cluster.pipeline.scheduling import PipelineDispatchPlan
import jmail_utils.repair.cluster.pipeline.runner as runner_mod


class _FakeConnection:
    def close(self) -> None:
        return None


def _partition_plan() -> SummaryPartitionPlan:
    return SummaryPartitionPlan(
        doc_ids=("doc-1",),
        partitions=(("doc-1",),),
        document_summaries=(),
        summary_by_doc_id={},
        partition_sizes_all=(1,),
        singleton_partition_count=1,
        pair_upper_bound_all=0,
        filtered_partitions=(("doc-1",),),
        filtered_partition_sizes=(1,),
        filtered_pair_upper_bound=0,
    )


def _dispatch_plan() -> PipelineDispatchPlan:
    return PipelineDispatchPlan(
        direct_singleton_doc_ids=(),
        scheduled_partitions=(ScheduledPartition(partition_index=0, doc_ids=("doc-1",)),),
        scheduled_partition_sizes=(1,),
        force_singleton_doc_count=0,
        skipped_risky_singleton_doc_count=0,
        risky_singleton_fetch_doc_count=0,
    )


def test_run_corpus_cluster_pipeline_accepts_cache_options(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(runner_mod, "CorpusConnection", lambda *args, **kwargs: _FakeConnection())
    monkeypatch.setattr(runner_mod, "CorpusDocuments", lambda connection: object())
    monkeypatch.setattr(runner_mod, "CorpusSummaries", lambda connection: object())
    monkeypatch.setattr(runner_mod, "corpus_scalar_counts", lambda summaries: (10, 1))
    monkeypatch.setattr(runner_mod, "query_doc_ids", lambda summaries, limit_docs: ["doc-1"])
    monkeypatch.setattr(
        runner_mod,
        "load_cluster_pipeline_merge_setup",
        lambda **kwargs: ClusterPipelineMergeSetup(config=MergeConfig(), alias_report={}, safe_alias_report_json=None),
    )
    monkeypatch.setattr(runner_mod, "corpus_fingerprint", lambda path: "sha256:test-corpus")
    build_summary_calls = 0

    def fake_build_summary_partition_plan(*args, **kwargs):
        nonlocal build_summary_calls
        build_summary_calls += 1
        return _partition_plan()

    monkeypatch.setattr(runner_mod, "build_summary_partition_plan", fake_build_summary_partition_plan)
    monkeypatch.setattr(runner_mod, "plan_pipeline_dispatch", lambda *args, **kwargs: _dispatch_plan())

    def fake_execute(**kwargs):
        kwargs["artifact_writers"].close()
        return ClusterPipelineExecutionResult(
            top_cluster_rows=(),
            cluster_sizes=(1,),
            candidate_pair_count=0,
            related_comparison_count=0,
            sanitation_counts=Counter(),
            sanitation_decision_count=0,
            sanitized_doc_count=0,
            sanitized_message_count=0,
            fetched_doc_count=0,
            direct_singleton_doc_count=0,
            direct_singleton_multi_message_doc_count=0,
            evidence_rows_written=0,
            cluster_count=1,
            stage_timings_s={},
        )

    monkeypatch.setattr(runner_mod, "execute_cluster_pipeline_partitions", fake_execute)

    result = run_corpus_cluster_pipeline(
        tmp_path / "emails.parquet",
        outdir=tmp_path / "out",
        cache_dir=tmp_path / "cache",
        cache_mode="read-write",
        workers=2,
    )

    assert result.metrics["cache"]["mode"] == "read-write"
    assert result.metrics["cache"]["dir"] == str((tmp_path / "cache").resolve())
    assert result.metrics["cache"]["layers"]["summary_partitions"]["miss_count"] == 1
    assert result.metrics["cache"]["layers"]["summary_partitions"]["write_count"] == 1
    assert result.metrics["workers"] == {"count": 2, "partition_count": 0, "failed_partition_count": 0}
    assert build_summary_calls == 1

    warm_result = run_corpus_cluster_pipeline(
        tmp_path / "emails.parquet",
        outdir=tmp_path / "warm-out",
        cache_dir=tmp_path / "cache",
        cache_mode="read-write",
        workers=2,
    )

    assert warm_result.metrics["cache"]["layers"]["summary_partitions"]["hit_count"] == 1
    assert build_summary_calls == 1

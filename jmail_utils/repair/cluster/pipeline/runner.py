"""Top-level orchestration for streamed corpus clustering."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
import logging
from pathlib import Path
from time import perf_counter
from typing import Sequence

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.subject import normalize_subject

from jmail_utils.repair.cluster.artifacts import (
    LARGEST_PARTITION_RECORD_TYPE,
    LARGEST_PARTITIONS_BASENAME,
    PARTITION_SIZE_DISTRIBUTION_BASENAME,
    PARTITION_SIZE_DISTRIBUTION_RECORD_TYPE,
    PARTITION_SUMMARY_FIELDS,
    SIZE_DISTRIBUTION_FIELDS,
    corpus_scalar_counts,
    size_distribution,
    write_json,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.pipeline.config import load_cluster_pipeline_merge_setup
from jmail_utils.repair.cluster.pipeline.constants import POLICIES
from jmail_utils.repair.cluster.pipeline.execution import execute_cluster_pipeline_partitions
from jmail_utils.repair.cluster.pipeline.finalization import (
    write_final_cluster_pipeline_result,
    write_prepartition_cluster_pipeline_result,
)
from jmail_utils.repair.cluster.pipeline.models import ClusterPipelineResult
from jmail_utils.repair.cluster.pipeline.outputs import (
    cluster_pipeline_manifest,
    cluster_pipeline_output_files,
    largest_partition_rows,
    open_cluster_pipeline_writers,
)
from jmail_utils.repair.cluster.pipeline.partitions import (
    build_summary_partition_plan,
    query_doc_ids,
)
from jmail_utils.repair.cluster.pipeline.scheduling import plan_pipeline_dispatch
from jmail_utils.repair.cluster.runtime.builders import ClusterRuntimeLayerCache
from jmail_utils.repair.cluster.runtime.manifest import corpus_fingerprint
from jmail_utils.repair.cluster.runtime.store import DEFAULT_CLUSTER_CACHE_DIR, ClusterRuntimeCacheStore

logger = logging.getLogger(__name__)


def run_corpus_cluster_pipeline(
    parquet_path: str | Path,
    *,
    outdir: str | Path,
    database_path: str | Path | None = None,
    mapping_table: str | Path | None = None,
    policy: str | ClusterPolicy = SCOPED_THREAD_POLICY.name,
    batch_size: int = 5000,
    limit_docs: int | None = None,
    min_safe_alias_occurrences: int = 2,
    prepartition_only: bool = False,
    max_partitions: int | None = None,
    min_partition_size: int = 1,
    no_evidence_export: bool = False,
    no_candidate_count: bool = False,
    skip_sanitation_rows: bool = False,
    fetch_all_singleton_prepartitions: bool = False,
    skip_risky_singleton_fetches: bool = False,
    force_singleton_primary_subject: Sequence[str] = (),
    cache_dir: str | Path | None = None,
    cache_mode: str = "off",
    workers: int = 1,
) -> ClusterPipelineResult:
    parquet = Path(parquet_path).expanduser().resolve()
    destination = Path(outdir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if cache_mode not in {"off", "read", "write", "read-write"}:
        raise ValueError(f"Unknown cluster cache mode: {cache_mode}")
    worker_count = int(workers)
    if worker_count < 1:
        raise ValueError("workers must be >= 1")
    resolved_cache_dir = (
        ""
        if cache_dir is None and cache_mode == "off"
        else str(Path(cache_dir or DEFAULT_CLUSTER_CACHE_DIR).expanduser().resolve())
    )
    cache_metrics = {"mode": str(cache_mode), "dir": resolved_cache_dir, "layers": {}}
    worker_metrics = {"count": worker_count, "partition_count": 0, "failed_partition_count": 0}
    stage_timings: Counter[str] = Counter()
    cache_store = ClusterRuntimeCacheStore(resolved_cache_dir) if cache_mode != "off" else None

    if isinstance(policy, ClusterPolicy):
        resolved_policy = policy
    else:
        try:
            resolved_policy = POLICIES[str(policy)]
        except KeyError as exc:
            raise ValueError(f"Unknown cluster policy: {policy}") from exc

    logger.info(
        "starting linked-cluster pipeline parquet=%s outdir=%s policy=%s",
        parquet,
        destination,
        resolved_policy.name,
    )
    started = perf_counter()
    connection = CorpusConnection(parquet, database_path=database_path)
    stage_timings["connection_setup"] += perf_counter() - started
    try:
        started = perf_counter()
        documents = CorpusDocuments(connection)
        summaries = CorpusSummaries(connection)
        stage_timings["corpus_services"] += perf_counter() - started
        started = perf_counter()
        row_count, raw_doc_count = corpus_scalar_counts(summaries)
        stage_timings["corpus_counts"] += perf_counter() - started
        started = perf_counter()
        doc_ids = query_doc_ids(summaries, limit_docs)
        stage_timings["doc_id_query"] += perf_counter() - started

        started = perf_counter()
        merge_setup = load_cluster_pipeline_merge_setup(
            mapping_table=mapping_table,
            destination=destination,
            min_safe_alias_occurrences=min_safe_alias_occurrences,
            cache_store=cache_store,
            cache_mode=cache_mode,
        )
        stage_timings["merge_setup"] += perf_counter() - started
        config = merge_setup.config
        if merge_setup.cache_layers:
            cache_metrics = {
                **cache_metrics,
                "layers": {
                    **dict(cache_metrics["layers"]),
                    **dict(merge_setup.cache_layers),
                },
            }
        runtime_cache = None
        if cache_mode != "off":
            started = perf_counter()
            runtime_cache = ClusterRuntimeLayerCache(
                store=cache_store or ClusterRuntimeCacheStore(resolved_cache_dir),
                mode=cache_mode,
                corpus_fingerprint=corpus_fingerprint(parquet),
                config=config,
            )
            stage_timings["cache_manifest"] += perf_counter() - started

        logger.info("building summary-based prepartitions for loaded_docs=%d", len(doc_ids))
        summary_partition_layer = (
            runtime_cache.read_summary_partition_plan(
                doc_ids=doc_ids,
                min_partition_size=min_partition_size,
                max_partitions=max_partitions,
            )
            if runtime_cache is not None
            else None
        )
        if summary_partition_layer is not None:
            partition_plan = summary_partition_layer.partition_plan
        else:
            started = perf_counter()
            partition_plan = build_summary_partition_plan(
                summaries,
                config,
                doc_ids,
                min_partition_size=min_partition_size,
                max_partitions=max_partitions,
            )
            stage_timings["prepartition"] += perf_counter() - started
            if runtime_cache is not None:
                runtime_cache.write_summary_partition_plan(
                    partition_plan=partition_plan,
                    min_partition_size=min_partition_size,
                    max_partitions=max_partitions,
                )
        summary_by_doc_id = partition_plan.summary_by_doc_id
        logger.info(
            "prepartition complete partitions=%d largest=%d singleton_partitions=%d pair_upper_bound=%d",
            len(partition_plan.partitions),
            max(partition_plan.partition_sizes_all, default=0),
            partition_plan.singleton_partition_count,
            partition_plan.pair_upper_bound_all,
        )

        manifest = cluster_pipeline_manifest(
            parquet=parquet,
            policy_name=resolved_policy.name,
            database_path=database_path,
            mapping_table=mapping_table,
            batch_size=batch_size,
            limit_docs=limit_docs,
            min_safe_alias_occurrences=min_safe_alias_occurrences,
            max_partitions=max_partitions,
            min_partition_size=min_partition_size,
            fetch_all_singleton_prepartitions=fetch_all_singleton_prepartitions,
            force_singleton_primary_subject=force_singleton_primary_subject,
            cache_dir=cache_dir,
            cache_mode=cache_mode,
            workers=worker_count,
        )
        if runtime_cache is not None:
            cache_metrics = {
                **cache_metrics,
                "layers": {
                    **dict(cache_metrics["layers"]),
                    **runtime_cache.metrics(),
                },
            }
        manifest["cache"] = cache_metrics
        manifest_json = destination / "manifest.json"
        started = perf_counter()
        write_json(manifest_json, manifest)
        stage_timings["manifest_writing"] += perf_counter() - started

        partition_size_distribution_jsonl = destination / f"{PARTITION_SIZE_DISTRIBUTION_BASENAME}.jsonl"
        largest_partitions_jsonl = destination / f"{LARGEST_PARTITIONS_BASENAME}.jsonl"
        started = perf_counter()
        partition_size_rows = size_distribution(partition_plan.filtered_partition_sizes)
        largest_partition_artifact_rows = largest_partition_rows(partition_plan.filtered_partitions)
        write_jsonl_rows(
            partition_size_distribution_jsonl,
            partition_size_rows,
            record_type=PARTITION_SIZE_DISTRIBUTION_RECORD_TYPE,
            fieldnames=SIZE_DISTRIBUTION_FIELDS,
        )
        write_jsonl_rows(
            largest_partitions_jsonl,
            largest_partition_artifact_rows,
            record_type=LARGEST_PARTITION_RECORD_TYPE,
            fieldnames=PARTITION_SUMMARY_FIELDS,
        )
        stage_timings["partition_artifact_writing"] += perf_counter() - started

        if prepartition_only:
            return write_prepartition_cluster_pipeline_result(
                destination=destination,
                parquet=parquet,
                policy_name=resolved_policy.name,
                row_count=row_count,
                raw_doc_count=raw_doc_count,
                loaded_doc_count=len(doc_ids),
                partition_plan=partition_plan,
                safe_alias_report=merge_setup.alias_report,
                safe_alias_report_json=merge_setup.safe_alias_report_json,
                manifest_json=manifest_json,
                partition_size_distribution_jsonl=partition_size_distribution_jsonl,
                largest_partitions_jsonl=largest_partitions_jsonl,
                cache=cache_metrics,
                workers=worker_metrics,
            )

        output_files = cluster_pipeline_output_files(destination)
        artifact_writers = open_cluster_pipeline_writers(
            output_files,
            skip_sanitation_rows=skip_sanitation_rows,
            no_evidence_export=no_evidence_export,
        )

        force_singleton_subjects = {
            normalize_subject(value)
            for value in force_singleton_primary_subject
            if normalize_subject(value)
        }
        if force_singleton_subjects:
            logger.info("force_singleton_primary_subjects=%s", sorted(force_singleton_subjects))

        started = perf_counter()
        dispatch_plan = plan_pipeline_dispatch(
            partition_plan.filtered_partitions,
            summary_by_doc_id,
            config,
            force_singleton_subjects=force_singleton_subjects,
            fetch_all_singleton_prepartitions=fetch_all_singleton_prepartitions,
            skip_risky_singleton_fetches=skip_risky_singleton_fetches,
        )
        stage_timings["dispatch_planning"] += perf_counter() - started
        started = perf_counter()
        execution = execute_cluster_pipeline_partitions(
            documents=documents,
            dispatch_plan=dispatch_plan,
            summary_by_doc_id=summary_by_doc_id,
            config=config,
            policy=resolved_policy,
            batch_size=batch_size,
            artifact_writers=artifact_writers,
            skip_sanitation_rows=skip_sanitation_rows,
            no_evidence_export=no_evidence_export,
            no_candidate_count=no_candidate_count,
            runtime_cache=runtime_cache,
            worker_count=worker_count,
        )
        stage_timings["execution_total"] += perf_counter() - started
        worker_metrics = {
            **worker_metrics,
            "partition_count": execution.worker_partition_count,
            "failed_partition_count": execution.failed_worker_partition_count,
        }
        cache_metrics = {
            **cache_metrics,
            "layers": {
                **dict(cache_metrics["layers"]),
                **(runtime_cache.metrics() if runtime_cache is not None else dict(execution.cache_layers)),
            },
        }
        manifest["cache"] = cache_metrics
        write_json(manifest_json, manifest)
        execution_for_metrics = replace(
            execution,
            stage_timings_s={
                **dict(stage_timings),
                **dict(execution.stage_timings_s),
            },
        )

        result = write_final_cluster_pipeline_result(
            destination=destination,
            parquet=parquet,
            policy_name=resolved_policy.name,
            row_count=row_count,
            raw_doc_count=raw_doc_count,
            loaded_doc_count=len(doc_ids),
            partition_plan=partition_plan,
            dispatch_plan=dispatch_plan,
            execution=execution_for_metrics,
            safe_alias_report=merge_setup.alias_report,
            safe_alias_report_json=merge_setup.safe_alias_report_json,
            output_files=output_files,
            manifest_json=manifest_json,
            partition_size_distribution_jsonl=partition_size_distribution_jsonl,
            largest_partitions_jsonl=largest_partitions_jsonl,
            skip_sanitation_rows=skip_sanitation_rows,
            no_evidence_export=no_evidence_export,
            cache=cache_metrics,
            workers=worker_metrics,
        )

        logger.info(
            "pipeline complete loaded_docs=%d direct_singletons=%d scheduled_docs=%d "
            "sanitized_docs=%d clusters=%d largest_cluster_size=%d",
            len(doc_ids),
            execution.direct_singleton_doc_count,
            dispatch_plan.scheduled_doc_count,
            execution.sanitized_doc_count,
            execution.cluster_count,
            result.metrics["largest_cluster_size"],
        )
        return result
    finally:
        connection.close()

__all__ = ["run_corpus_cluster_pipeline"]

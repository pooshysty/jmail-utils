"""Public build helper for linked-document cluster artifacts.

This module owns the high-level orchestration wrapper that runs the corpus clustering pipeline and flattens assignments into runtime linked-cluster rows. It consumes parquet paths and pipeline options, writing audit artifacts and linked-cluster runtime maps. It does not define merge heuristics."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from jmail_utils.core.artifacts import DEFAULT_LINKED_DOCUMENT_CLUSTERS
from jmail_utils.repair.cluster.assignments import build_linked_document_cluster_rows_from_cluster_assignments
from jmail_utils.search.clusters import write_linked_document_cluster_rows
from jmail_utils.repair.cluster.pipeline import ClusterPipelineResult, run_corpus_cluster_pipeline


@dataclass(frozen=True)
class LinkedClusterBuildResult:
    pipeline: ClusterPipelineResult
    linked_document_clusters_path: Path | None
    linked_document_clusters_row_count: int

    def as_dict(self) -> dict[str, object]:
        payload = {
            "linked_document_clusters_row_count": self.linked_document_clusters_row_count,
            **self.pipeline.paths.as_dict(),
        }
        if self.linked_document_clusters_path is not None:
            payload["linked_document_clusters_path"] = str(self.linked_document_clusters_path)
        return payload


def build_linked_document_cluster_artifacts_from_corpus(
    parquet_path: str | Path,
    *,
    outdir: str | Path,
    linked_document_clusters_path: str | Path | None = None,
    database_path: str | Path | None = None,
    mapping_table: str | Path | None = None,
    policy: str = "scoped_thread",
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
) -> LinkedClusterBuildResult:
    pipeline = run_corpus_cluster_pipeline(
        parquet_path,
        outdir=outdir,
        database_path=database_path,
        mapping_table=mapping_table,
        policy=policy,
        batch_size=batch_size,
        limit_docs=limit_docs,
        min_safe_alias_occurrences=min_safe_alias_occurrences,
        prepartition_only=prepartition_only,
        max_partitions=max_partitions,
        min_partition_size=min_partition_size,
        no_evidence_export=no_evidence_export,
        no_candidate_count=no_candidate_count,
        skip_sanitation_rows=skip_sanitation_rows,
        fetch_all_singleton_prepartitions=fetch_all_singleton_prepartitions,
        skip_risky_singleton_fetches=skip_risky_singleton_fetches,
        force_singleton_primary_subject=force_singleton_primary_subject,
        cache_dir=cache_dir,
        cache_mode=cache_mode,
        workers=workers,
    )
    cluster_assignments = pipeline.paths.cluster_assignments_jsonl
    if prepartition_only or cluster_assignments is None:
        return LinkedClusterBuildResult(
            pipeline=pipeline,
            linked_document_clusters_path=None,
            linked_document_clusters_row_count=0,
        )

    output_path = Path(linked_document_clusters_path).expanduser().resolve() if linked_document_clusters_path else pipeline.paths.outdir / DEFAULT_LINKED_DOCUMENT_CLUSTERS.name
    rows = build_linked_document_cluster_rows_from_cluster_assignments(cluster_assignments)
    paths = write_linked_document_cluster_rows(rows, output_path)
    return LinkedClusterBuildResult(
        pipeline=pipeline,
        linked_document_clusters_path=paths.linked_document_clusters_path,
        linked_document_clusters_row_count=len(rows),
    )


__all__ = [
    "LinkedClusterBuildResult",
    "build_linked_document_cluster_artifacts_from_corpus",
]

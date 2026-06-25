"""Public API for the streamed corpus clustering pipeline."""

from __future__ import annotations

from jmail_utils.repair.cluster.artifacts import (
    cluster_summary_row as actual_cluster_row,
    corpus_scalar_counts,
    size_distribution,
    threshold_counts,
    top_cluster_key,
)
from jmail_utils.repair.cluster.pipeline.constants import POLICIES, TOP_CLUSTER_LIMIT
from jmail_utils.repair.cluster.pipeline.models import ClusterPipelinePaths, ClusterPipelineResult
from jmail_utils.repair.cluster.pipeline.partitions import (
    prepartition_doc_ids_via_summaries,
    singleton_summary_requires_fetch,
    summary_primary_subject,
)
from jmail_utils.repair.cluster.pipeline.runner import run_corpus_cluster_pipeline

__all__ = [
    "ClusterPipelinePaths",
    "ClusterPipelineResult",
    "POLICIES",
    "TOP_CLUSTER_LIMIT",
    "actual_cluster_row",
    "corpus_scalar_counts",
    "prepartition_doc_ids_via_summaries",
    "run_corpus_cluster_pipeline",
    "singleton_summary_requires_fetch",
    "size_distribution",
    "summary_primary_subject",
    "threshold_counts",
    "top_cluster_key",
]

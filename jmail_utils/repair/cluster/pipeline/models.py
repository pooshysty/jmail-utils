"""Small data containers used by the streamed clustering pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jmail_utils.repair.cluster.artifacts import JsonlEmitter


@dataclass(frozen=True)
class ScheduledPartition:
    partition_index: int
    doc_ids: tuple[str, ...]


@dataclass(frozen=True)
class ClusterPipelinePaths:
    outdir: Path
    manifest_json: Path
    metrics_json: Path
    partition_size_distribution_jsonl: Path
    largest_partitions_jsonl: Path
    safe_alias_report_json: Path | None = None
    cluster_assignments_jsonl: Path | None = None
    sanitation_decisions_jsonl: Path | None = None
    related_evidence_jsonl: Path | None = None
    cluster_size_distribution_jsonl: Path | None = None
    largest_clusters_jsonl: Path | None = None

    def as_dict(self) -> dict[str, str]:
        payload: dict[str, str] = {
            "outdir": str(self.outdir),
            "manifest_json": str(self.manifest_json),
            "metrics_json": str(self.metrics_json),
            "partition_size_distribution_jsonl": str(self.partition_size_distribution_jsonl),
            "largest_partitions_jsonl": str(self.largest_partitions_jsonl),
        }
        optional = {
            "safe_alias_report_json": self.safe_alias_report_json,
            "cluster_assignments_jsonl": self.cluster_assignments_jsonl,
            "sanitation_decisions_jsonl": self.sanitation_decisions_jsonl,
            "related_evidence_jsonl": self.related_evidence_jsonl,
            "cluster_size_distribution_jsonl": self.cluster_size_distribution_jsonl,
            "largest_clusters_jsonl": self.largest_clusters_jsonl,
        }
        for key, value in optional.items():
            if value is not None:
                payload[key] = str(value)
        return payload


@dataclass(frozen=True)
class ClusterPipelineResult:
    paths: ClusterPipelinePaths
    metrics: dict[str, object]


__all__ = ["ClusterPipelinePaths", "ClusterPipelineResult", "JsonlEmitter", "ScheduledPartition"]

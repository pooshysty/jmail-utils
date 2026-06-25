"""JSONL row builders and aggregate helpers for clustering outputs."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Mapping, Sequence

from jmail_utils.corpus.blocking import DocumentSummary
from jmail_utils.corpus.sanitation import SANITATION_DECISION_CSV_FIELDS

from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_FIELDS,
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    CLUSTER_SIZE_DISTRIBUTION_BASENAME,
    CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
    CLUSTER_SUMMARY_FIELDS,
    JsonlEmitter,
    LARGEST_CLUSTER_RECORD_TYPE,
    LARGEST_CLUSTERS_BASENAME,
    PARTITION_SIZE_DISTRIBUTION_BASENAME,
    RELATED_EVIDENCE_RECORD_TYPE,
    RELATED_EVIDENCE_BASENAME,
    SANITATION_DECISION_RECORD_TYPE,
    SANITATION_DECISIONS_BASENAME,
    TOP_CLUSTER_LIMIT,
    assignment_row,
    cluster_summary_row,
    corpus_scalar_counts,
    push_top_cluster,
    size_distribution,
    threshold_counts,
    top_cluster_key as _top_cluster_key,
)
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig, _PreparedDocument
from jmail_utils.repair.cluster.membership import DocumentClusterMembership
from jmail_utils.repair.cluster.pipeline.models import ClusterPipelinePaths
from jmail_utils.repair.cluster.pipeline.partitions import summary_primary_subject
from jmail_utils.repair.cluster.runtime.store import DEFAULT_CLUSTER_CACHE_DIR

RELATED_EVIDENCE_FIELDS: tuple[str, ...] = (
    "left_doc_id",
    "right_doc_id",
    "document_overlap",
    "max_message_overlap",
    "reason",
    "reasons",
    "duplicate_reasons",
    "thread_reasons",
    "conflicting_strong_identifiers",
)


@dataclass(frozen=True)
class ClusterPipelineOutputFiles:
    cluster_assignments_jsonl: Path
    sanitation_decisions_jsonl: Path
    related_evidence_jsonl: Path
    cluster_size_distribution_jsonl: Path
    largest_clusters_jsonl: Path


@dataclass(frozen=True)
class ClusterPipelineWriters:
    assignment_writer: JsonlEmitter
    sanitation_writer: JsonlEmitter
    evidence_writer: JsonlEmitter

    def close(self) -> None:
        self.assignment_writer.close()
        self.sanitation_writer.close()
        self.evidence_writer.close()


class LimitedEvidenceSink:
    def __init__(self, writer: JsonlEmitter, *, limit: int) -> None:
        self._writer = writer
        self._limit = int(limit)
        self._rows_written = 0
        self._elapsed_s = 0.0

    @property
    def rows_written(self) -> int:
        return self._rows_written

    @property
    def elapsed_s(self) -> float:
        return self._elapsed_s

    def observe(self, comparison: DocumentComparison) -> None:
        if not comparison.is_related or self._rows_written >= self._limit:
            return
        started = perf_counter()
        self._writer.write(evidence_row(comparison))
        self._elapsed_s += perf_counter() - started
        self._rows_written += 1


def cluster_pipeline_output_files(destination: str | Path) -> ClusterPipelineOutputFiles:
    root = Path(destination).expanduser().resolve()
    return ClusterPipelineOutputFiles(
        cluster_assignments_jsonl=root / "cluster_assignments.jsonl",
        sanitation_decisions_jsonl=root / f"{SANITATION_DECISIONS_BASENAME}.jsonl",
        related_evidence_jsonl=root / f"{RELATED_EVIDENCE_BASENAME}.jsonl",
        cluster_size_distribution_jsonl=root / f"{CLUSTER_SIZE_DISTRIBUTION_BASENAME}.jsonl",
        largest_clusters_jsonl=root / f"{LARGEST_CLUSTERS_BASENAME}.jsonl",
    )


def prepartition_cluster_pipeline_paths(
    *,
    destination: str | Path,
    manifest_json: str | Path,
    metrics_json: str | Path,
    partition_size_distribution_jsonl: str | Path,
    largest_partitions_jsonl: str | Path,
    safe_alias_report_json: str | Path | None,
) -> ClusterPipelinePaths:
    return ClusterPipelinePaths(
        outdir=Path(destination).expanduser().resolve(),
        manifest_json=Path(manifest_json),
        metrics_json=Path(metrics_json),
        partition_size_distribution_jsonl=Path(partition_size_distribution_jsonl),
        largest_partitions_jsonl=Path(largest_partitions_jsonl),
        safe_alias_report_json=(Path(safe_alias_report_json) if safe_alias_report_json is not None else None),
    )


def final_cluster_pipeline_paths(
    *,
    destination: str | Path,
    manifest_json: str | Path,
    metrics_json: str | Path,
    partition_size_distribution_jsonl: str | Path,
    largest_partitions_jsonl: str | Path,
    safe_alias_report_json: str | Path | None,
    output_files: ClusterPipelineOutputFiles,
    skip_sanitation_rows: bool,
    no_evidence_export: bool,
) -> ClusterPipelinePaths:
    return ClusterPipelinePaths(
        outdir=Path(destination).expanduser().resolve(),
        manifest_json=Path(manifest_json),
        metrics_json=Path(metrics_json),
        partition_size_distribution_jsonl=Path(partition_size_distribution_jsonl),
        largest_partitions_jsonl=Path(largest_partitions_jsonl),
        safe_alias_report_json=(Path(safe_alias_report_json) if safe_alias_report_json is not None else None),
        cluster_assignments_jsonl=output_files.cluster_assignments_jsonl,
        sanitation_decisions_jsonl=(None if skip_sanitation_rows else output_files.sanitation_decisions_jsonl),
        related_evidence_jsonl=(None if no_evidence_export else output_files.related_evidence_jsonl),
        cluster_size_distribution_jsonl=output_files.cluster_size_distribution_jsonl,
        largest_clusters_jsonl=output_files.largest_clusters_jsonl,
    )


def cluster_pipeline_manifest(
    *,
    parquet: str | Path,
    policy_name: str,
    database_path: str | Path | None,
    mapping_table: str | Path | None,
    batch_size: int,
    limit_docs: int | None,
    min_safe_alias_occurrences: int,
    max_partitions: int | None,
    min_partition_size: int,
    fetch_all_singleton_prepartitions: bool,
    force_singleton_primary_subject: Sequence[str],
    cache_dir: str | Path | None = None,
    cache_mode: str = "off",
    workers: int = 1,
) -> dict[str, object]:
    resolved_cache_dir = (
        ""
        if cache_dir is None and cache_mode == "off"
        else str(Path(cache_dir or DEFAULT_CLUSTER_CACHE_DIR).expanduser().resolve())
    )
    return {
        "file": str(Path(parquet).expanduser().resolve()),
        "policy": str(policy_name),
        "database_path": str(Path(database_path).expanduser().resolve()) if database_path else "",
        "mapping_table": str(Path(mapping_table).expanduser().resolve()) if mapping_table else "",
        "batch_size": int(batch_size),
        "limit_docs": limit_docs,
        "min_safe_alias_occurrences": int(min_safe_alias_occurrences),
        "max_partitions": max_partitions,
        "min_partition_size": int(min_partition_size),
        "fetch_all_singleton_prepartitions": bool(fetch_all_singleton_prepartitions),
        "force_singleton_primary_subject": list(force_singleton_primary_subject),
        "cache_mode": str(cache_mode),
        "cache_dir": resolved_cache_dir,
        "workers": int(workers),
    }


def open_cluster_pipeline_writers(
    files: ClusterPipelineOutputFiles,
    *,
    skip_sanitation_rows: bool,
    no_evidence_export: bool,
) -> ClusterPipelineWriters:
    assignment_writer = JsonlEmitter(
        files.cluster_assignments_jsonl,
        record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
        fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
    )
    assignment_writer.open()

    sanitation_writer = JsonlEmitter(
        files.sanitation_decisions_jsonl,
        record_type=SANITATION_DECISION_RECORD_TYPE,
        fieldnames=SANITATION_DECISION_CSV_FIELDS,
    )
    if not skip_sanitation_rows:
        sanitation_writer.open()

    evidence_writer = JsonlEmitter(
        files.related_evidence_jsonl,
        record_type=RELATED_EVIDENCE_RECORD_TYPE,
        fieldnames=RELATED_EVIDENCE_FIELDS,
    )
    if not no_evidence_export:
        evidence_writer.open()

    return ClusterPipelineWriters(
        assignment_writer=assignment_writer,
        sanitation_writer=sanitation_writer,
        evidence_writer=evidence_writer,
    )


def _summary_top_subjects(summary: DocumentSummary, config: MergeConfig) -> str:
    primary = summary_primary_subject(summary, config)
    if primary:
        return primary
    values = tuple(subject for subject in summary.normalized_subjects if subject)
    return " | ".join(values[:5])


def _summary_top_senders(summary: DocumentSummary) -> str:
    values = tuple(sender for sender in summary.normalized_senders if sender)
    return " | ".join(values[:5])


def summary_singleton_cluster_row(cluster_id: str, summary: DocumentSummary, config: MergeConfig) -> dict[str, object]:
    return {
        "cluster_id": cluster_id,
        "cluster_size": 1,
        "message_count": int(getattr(summary, "message_count", 0) or 0),
        "canonical_message_count": "",
        "doc_ids": summary.doc_id,
        "source_doc_ids": "",
        "top_subjects": _summary_top_subjects(summary, config),
        "top_senders": _summary_top_senders(summary),
    }


def actual_cluster_row(cluster_id: str, cluster) -> dict[str, object]:
    return cluster_summary_row(cluster_id, cluster)


def _top_counter_values(values: Sequence[str], *, limit: int = 5) -> str:
    counter = Counter(value.strip() for value in values if value and value.strip())
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return " | ".join(value for value, _count in ordered)


def membership_cluster_row(
    cluster_id: str,
    cluster: DocumentClusterMembership,
    prepared_by_doc_id: Mapping[str, _PreparedDocument],
) -> dict[str, object]:
    documents = tuple(prepared_by_doc_id[doc_id].document for doc_id in cluster.doc_ids)
    source_doc_ids = tuple(
        dict.fromkeys(
            str(document.metadata.get("source_doc_id", ""))
            for document in documents
            if str(document.metadata.get("source_doc_id", ""))
        )
    )
    subjects = tuple(str(message.subject or "") for document in documents for message in document.messages)
    senders = tuple(str(message.sender or "") for document in documents for message in document.messages)
    return {
        "cluster_id": cluster_id,
        "cluster_size": len(cluster.doc_ids),
        "message_count": sum(len(document.messages) for document in documents),
        "canonical_message_count": "",
        "doc_ids": " | ".join(cluster.doc_ids),
        "source_doc_ids": " | ".join(source_doc_ids),
        "top_subjects": _top_counter_values(subjects),
        "top_senders": _top_counter_values(senders),
    }


def _assignment_row(doc_id: str, cluster_id: str, cluster_size: int, *, source_doc_id: str = "") -> dict[str, object]:
    return assignment_row(doc_id, cluster_id, cluster_size, source_doc_id=source_doc_id)


def largest_partition_rows(
    partitions: Sequence[tuple[str, ...]],
    limit: int = TOP_CLUSTER_LIMIT,
) -> list[dict[str, object]]:
    largest = sorted(
        ((len(partition), partition) for partition in partitions),
        key=lambda item: (-item[0], item[1]),
    )[:limit]
    return [
        {"partition_index": index, "size": size, "doc_ids": " | ".join(doc_ids)}
        for index, (size, doc_ids) in enumerate(largest)
    ]


def top_cluster_key(row: dict[str, object]) -> tuple[int, str]:
    return _top_cluster_key(row)


def _push_top_cluster(
    top_rows: list[dict[str, object]],
    row: dict[str, object],
    *,
    limit: int = TOP_CLUSTER_LIMIT,
) -> None:
    push_top_cluster(top_rows, row, limit=limit)


def evidence_row(comparison) -> dict[str, object]:
    return {
        "left_doc_id": comparison.left_doc_id,
        "right_doc_id": comparison.right_doc_id,
        "document_overlap": round(comparison.document_overlap, 4),
        "max_message_overlap": round(comparison.max_message_overlap, 4),
        "reason": comparison.reason,
        "reasons": " | ".join(comparison.reasons),
        "duplicate_reasons": " | ".join(comparison.duplicate_reasons),
        "thread_reasons": " | ".join(comparison.thread_reasons),
        "conflicting_strong_identifiers": comparison.conflicting_strong_identifiers,
    }


__all__ = [
    "CLUSTER_ASSIGNMENT_FIELDS",
    "RELATED_EVIDENCE_FIELDS",
    "ClusterPipelineWriters",
    "ClusterPipelineOutputFiles",
    "LimitedEvidenceSink",
    "actual_cluster_row",
    "cluster_pipeline_manifest",
    "cluster_pipeline_output_files",
    "corpus_scalar_counts",
    "evidence_row",
    "final_cluster_pipeline_paths",
    "largest_partition_rows",
    "membership_cluster_row",
    "open_cluster_pipeline_writers",
    "prepartition_cluster_pipeline_paths",
    "size_distribution",
    "summary_singleton_cluster_row",
    "threshold_counts",
    "top_cluster_key",
]

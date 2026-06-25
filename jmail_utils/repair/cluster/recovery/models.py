"""Risky-singleton recovery data models.

This module owns records, plans, decisions, paths, and summary containers for recovery workflows. It is consumed by recovery engine/io. It does not read files or run merge decisions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from jmail_utils.core.artifacts import pipe_join as _pipe_join
from jmail_utils.core.models import EmailDocument


@dataclass(frozen=True)
class AssignmentRecord:
    doc_id: str
    cluster_id: str
    source_doc_id: str = ""

    @property
    def raw_source_doc_id(self) -> str:
        return self.source_doc_id or self.doc_id

@dataclass(frozen=True)
class RecoveredComponent:
    source_doc_id: str
    component_index: int
    component_doc_ids: tuple[str, ...]
    document: EmailDocument
    message_count: int

@dataclass(frozen=True)
class ComponentDecision:
    source_doc_id: str
    component_index: int
    component_doc_ids: tuple[str, ...]
    message_count: int
    status: str
    target_cluster_id: str = ""
    primary_hit_count: int = 0
    supporting_hit_count: int = 0
    hit_key_types: tuple[str, ...] = ()
    conflicting_cluster_ids: tuple[str, ...] = ()
    subjects: tuple[str, ...] = ()
    senders: tuple[str, ...] = ()

    def to_row(self) -> dict[str, object]:
        return {
            "source_doc_id": self.source_doc_id,
            "component_index": self.component_index,
            "component_doc_ids": _pipe_join(self.component_doc_ids),
            "component_doc_count": len(self.component_doc_ids),
            "message_count": self.message_count,
            "status": self.status,
            "target_cluster_id": self.target_cluster_id,
            "primary_hit_count": self.primary_hit_count,
            "supporting_hit_count": self.supporting_hit_count,
            "hit_key_types": _pipe_join(self.hit_key_types),
            "conflicting_cluster_ids": _pipe_join(self.conflicting_cluster_ids),
            "subjects": _pipe_join(self.subjects),
            "senders": _pipe_join(self.senders),
        }

@dataclass(frozen=True)
class RiskySingletonRecoveryPaths:
    outdir: Path
    manifest_json: Path
    metrics_json: Path
    recovery_decisions_csv: Path
    recovery_components_csv: Path
    cluster_assignments_jsonl: Path
    linked_document_clusters_path: Path
    cluster_size_distribution_jsonl: Path
    largest_clusters_jsonl: Path

    def as_dict(self) -> dict[str, str]:
        return {
            "outdir": str(self.outdir),
            "manifest_json": str(self.manifest_json),
            "metrics_json": str(self.metrics_json),
            "recovery_decisions_csv": str(self.recovery_decisions_csv),
            "recovery_components_csv": str(self.recovery_components_csv),
            "cluster_assignments_jsonl": str(self.cluster_assignments_jsonl),
            "linked_document_clusters_path": str(self.linked_document_clusters_path),
            "cluster_size_distribution_jsonl": str(self.cluster_size_distribution_jsonl),
            "largest_clusters_jsonl": str(self.largest_clusters_jsonl),
        }

@dataclass(frozen=True)
class RiskySingletonRecoveryResult:
    paths: RiskySingletonRecoveryPaths
    metrics: dict[str, object]

@dataclass(frozen=True)
class _ProbeSummary:
    status: str
    target_cluster_id: str = ""
    primary_hit_count: int = 0
    supporting_hit_count: int = 0
    hit_key_types: tuple[str, ...] = ()
    conflicting_cluster_ids: tuple[str, ...] = ()

@dataclass(frozen=True)
class _KeyBundle:
    primary_by_type: Mapping[str, tuple[str, ...]]
    supporting_by_type: Mapping[str, tuple[str, ...]]

@dataclass(frozen=True)
class RootDocumentRecoveryProfile:
    message_count: int
    normalized_subject_count: int
    normalized_sender_count: int
    distinct_day_count: int
    distinct_year_count: int
    year_span: int
    dominant_subject_share: float
    duplicate_body_ratio: float
    known_source_bucket_layout: bool
    can_attach_whole_doc: bool
    reasons: tuple[str, ...] = ()

@dataclass(frozen=True)
class _RecoveryPlan:
    components: tuple[RecoveredComponent, ...]
    summaries: tuple[_ProbeSummary, ...]
    route: str
    notes: tuple[str, ...] = ()

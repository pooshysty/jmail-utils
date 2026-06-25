"""Streaming document-cluster membership construction.

This module owns corpus-runtime document grouping. It consumes prepared
documents, candidate pair generation, document comparison, and merge policy; it
does not format CSV rows or build merged thread representations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol, Sequence

from jmail_utils.repair.cluster.heuristics.blocking import (
    _partition_prepared_documents,
    iter_candidate_pairs,
)
from jmail_utils.repair.cluster.heuristics.document_compare import _compare_prepared_documents
from jmail_utils.repair.cluster.heuristics.merge_rules import (
    _attach_low_information_singletons,
    _group_doc_ids,
)
from jmail_utils.repair.cluster.heuristics.models import (
    ClusterPolicy,
    DocumentComparison,
    MergeConfig,
    _PreparedDocument,
)
from jmail_utils.repair.cluster.heuristics.temporal import _sort_datetime_key
from jmail_utils.repair.utils.disjoint_set import DisjointSet


class EvidenceSink(Protocol):
    @property
    def rows_written(self) -> int:
        ...

    def observe(self, comparison: DocumentComparison) -> None:
        ...


class NullEvidenceSink:
    @property
    def rows_written(self) -> int:
        return 0

    def observe(self, comparison: DocumentComparison) -> None:
        return None


@dataclass(frozen=True)
class DocumentClusterMembership:
    doc_ids: tuple[str, ...]


@dataclass(frozen=True)
class ClusterMembershipResult:
    clusters: tuple[DocumentClusterMembership, ...]
    candidate_pair_count: int
    related_comparison_count: int


def _comparison_matches_policy(comparison: DocumentComparison, policy: ClusterPolicy) -> bool:
    return bool(comparison.reasons) and not policy.union_reasons.isdisjoint(comparison.reasons)


def build_cluster_membership(
    prepared_documents: Sequence[_PreparedDocument],
    config: MergeConfig,
    policy: ClusterPolicy,
    *,
    evidence_sink: EvidenceSink | None = None,
    comparisons: Iterable[DocumentComparison] | None = None,
) -> ClusterMembershipResult:
    prepared = tuple(prepared_documents)
    doc_ids = tuple(prepared_doc.document.doc_id for prepared_doc in prepared)
    if len(set(doc_ids)) != len(doc_ids):
        raise ValueError("duplicate prepared document ids")

    sink = evidence_sink or NullEvidenceSink()
    union_find = DisjointSet(doc_ids)
    candidate_pair_count = 0
    related_comparison_count = 0

    if comparisons is None:
        comparison_iterable = (
            _compare_prepared_documents(left, right, config)
            for partition in _partition_prepared_documents(prepared, config)
            for left, right in iter_candidate_pairs(partition, config)
        )
    else:
        comparison_iterable = comparisons

    for comparison in comparison_iterable:
        candidate_pair_count += 1
        if comparison.is_related:
            related_comparison_count += 1
            sink.observe(comparison)
        if comparison.is_related and _comparison_matches_policy(comparison, policy):
            union_find.union(comparison.left_doc_id, comparison.right_doc_id)

    if policy.attach_low_information_singletons:
        _attach_low_information_singletons(prepared, union_find, config)

    prepared_lookup = {prepared_doc.document.doc_id: prepared_doc for prepared_doc in prepared}
    grouped_doc_ids = _group_doc_ids(prepared, union_find)
    clusters: list[DocumentClusterMembership] = []
    for grouped in grouped_doc_ids.values():
        ordered_doc_ids = tuple(
            prepared_doc.document.doc_id
            for prepared_doc in sorted(
                (prepared_lookup[doc_id] for doc_id in grouped),
                key=lambda prepared_doc: (
                    _sort_datetime_key(prepared_doc.document.earliest_sent_at),
                    prepared_doc.document.doc_id,
                ),
            )
        )
        clusters.append(DocumentClusterMembership(doc_ids=ordered_doc_ids))

    clusters.sort(key=lambda cluster: (-len(cluster.doc_ids), cluster.doc_ids))
    return ClusterMembershipResult(
        clusters=tuple(clusters),
        candidate_pair_count=candidate_pair_count,
        related_comparison_count=related_comparison_count,
    )


__all__ = [
    "ClusterMembershipResult",
    "DocumentClusterMembership",
    "EvidenceSink",
    "NullEvidenceSink",
    "build_cluster_membership",
]

"""Normalized cluster and pair-decision snapshots for iteration evals."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import string_value
from jmail_utils.repair.cluster.artifacts import read_cluster_assignment_rows
from jmail_utils.repair.cluster.heuristics.document_compare import classify_pair_features
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig
from jmail_utils.repair.cluster.runtime.layers import PairFeatureRecord
from jmail_utils.repair.cluster.runtime.manifest import stable_hash


def _pair_key(left_doc_id: str, right_doc_id: str) -> tuple[str, str]:
    left = str(left_doc_id)
    right = str(right_doc_id)
    return (left, right) if left <= right else (right, left)


def _cluster_fingerprint(doc_ids: Iterable[str]) -> str:
    return stable_hash(tuple(sorted(str(doc_id) for doc_id in doc_ids)))


@dataclass(frozen=True)
class MembershipSnapshot:
    clusters: Mapping[str, tuple[str, ...]]
    doc_cluster_fingerprints: Mapping[str, str]


@dataclass(frozen=True)
class MembershipDiff:
    missing_docs: tuple[str, ...]
    added_docs: tuple[str, ...]
    changed_docs: tuple[str, ...]

    @property
    def has_drift(self) -> bool:
        return bool(self.missing_docs or self.added_docs or self.changed_docs)


@dataclass(frozen=True)
class PairDecisionSnapshot:
    decisions: Mapping[tuple[str, str], DocumentComparison]
    feature_hashes: Mapping[tuple[str, str], str]


@dataclass(frozen=True)
class PairDecisionDiff:
    missing_pairs: tuple[tuple[str, str], ...]
    added_pairs: tuple[tuple[str, str], ...]
    changed_features: tuple[tuple[str, str], ...]
    changed_policy_decisions: tuple[tuple[str, str], ...]

    @property
    def has_drift(self) -> bool:
        return bool(
            self.missing_pairs
            or self.added_pairs
            or self.changed_features
            or self.changed_policy_decisions
        )


@dataclass(frozen=True)
class PairLabelReport:
    label_count: int
    positive_label_count: int
    missing_positive_pairs: tuple[tuple[str, str], ...]
    labeled_candidate_count: int

    @property
    def has_blocking_failures(self) -> bool:
        return bool(self.missing_positive_pairs)


def membership_snapshot_from_assignment_rows(rows: Iterable[Mapping[str, object]]) -> MembershipSnapshot:
    grouped: dict[str, list[str]] = {}
    for row in rows:
        doc_id = string_value(row.get("doc_id"))
        cluster_id = string_value(row.get("cluster_id"))
        if not doc_id or not cluster_id:
            continue
        grouped.setdefault(cluster_id, []).append(doc_id)

    clusters: dict[str, tuple[str, ...]] = {}
    doc_cluster_fingerprints: dict[str, str] = {}
    for doc_ids in grouped.values():
        normalized_doc_ids = tuple(sorted(dict.fromkeys(doc_ids)))
        fingerprint = _cluster_fingerprint(normalized_doc_ids)
        clusters[fingerprint] = normalized_doc_ids
        for doc_id in normalized_doc_ids:
            doc_cluster_fingerprints[doc_id] = fingerprint

    return MembershipSnapshot(
        clusters=dict(sorted(clusters.items())),
        doc_cluster_fingerprints=dict(sorted(doc_cluster_fingerprints.items())),
    )


def load_membership_snapshot(cluster_assignments: str | Path) -> MembershipSnapshot:
    return membership_snapshot_from_assignment_rows(read_cluster_assignment_rows(cluster_assignments))


def compare_membership_snapshots(
    baseline: MembershipSnapshot,
    candidate: MembershipSnapshot,
) -> MembershipDiff:
    baseline_docs = set(baseline.doc_cluster_fingerprints)
    candidate_docs = set(candidate.doc_cluster_fingerprints)
    shared_docs = baseline_docs & candidate_docs
    changed_docs = tuple(
        sorted(
            doc_id
            for doc_id in shared_docs
            if baseline.doc_cluster_fingerprints[doc_id] != candidate.doc_cluster_fingerprints[doc_id]
        )
    )
    return MembershipDiff(
        missing_docs=tuple(sorted(baseline_docs - candidate_docs)),
        added_docs=tuple(sorted(candidate_docs - baseline_docs)),
        changed_docs=changed_docs,
    )


def _feature_hash(record: PairFeatureRecord) -> str:
    row = dict(record.to_row())
    row.pop("partition_index", None)
    row.pop("local_pair_ordinal", None)
    return stable_hash(row)


def pair_decision_snapshot_from_pair_feature_records(
    records: Sequence[PairFeatureRecord],
    config: MergeConfig,
) -> PairDecisionSnapshot:
    decisions: dict[tuple[str, str], DocumentComparison] = {}
    feature_hashes: dict[tuple[str, str], str] = {}
    for record in records:
        key = _pair_key(record.left_doc_id, record.right_doc_id)
        decisions[key] = classify_pair_features(record.to_pair_features(), config)
        feature_hashes[key] = _feature_hash(record)
    return PairDecisionSnapshot(
        decisions=dict(sorted(decisions.items())),
        feature_hashes=dict(sorted(feature_hashes.items())),
    )


def _decision_fingerprint(comparison: DocumentComparison) -> tuple[object, ...]:
    return (
        comparison.is_related,
        comparison.reason,
        comparison.reasons,
        comparison.duplicate_reasons,
        comparison.attachment_reasons,
        comparison.thread_reasons,
        comparison.conflicting_strong_identifiers,
    )


def compare_pair_decision_snapshots(
    baseline: PairDecisionSnapshot,
    candidate: PairDecisionSnapshot,
) -> PairDecisionDiff:
    baseline_pairs = set(baseline.decisions)
    candidate_pairs = set(candidate.decisions)
    shared_pairs = baseline_pairs & candidate_pairs
    changed_features: list[tuple[str, str]] = []
    changed_policy: list[tuple[str, str]] = []
    for key in sorted(shared_pairs):
        if baseline.feature_hashes.get(key) != candidate.feature_hashes.get(key):
            changed_features.append(key)
            continue
        if _decision_fingerprint(baseline.decisions[key]) != _decision_fingerprint(candidate.decisions[key]):
            changed_policy.append(key)
    return PairDecisionDiff(
        missing_pairs=tuple(sorted(baseline_pairs - candidate_pairs)),
        added_pairs=tuple(sorted(candidate_pairs - baseline_pairs)),
        changed_features=tuple(changed_features),
        changed_policy_decisions=tuple(changed_policy),
    )


def _is_positive_label(label: object) -> bool:
    return string_value(label).casefold() in {"1", "true", "yes", "positive", "related", "match"}


def evaluate_pair_labels(
    label_rows: Iterable[Mapping[str, object]],
    snapshot: PairDecisionSnapshot,
) -> PairLabelReport:
    labels = list(label_rows)
    positive_pairs = tuple(
        _pair_key(string_value(row.get("left_doc_id")), string_value(row.get("right_doc_id")))
        for row in labels
        if _is_positive_label(row.get("label"))
    )
    candidate_pairs = set(snapshot.decisions)
    missing_positive_pairs = tuple(
        sorted(pair for pair in positive_pairs if pair[0] and pair[1] and pair not in candidate_pairs)
    )
    labeled_candidate_count = sum(
        1
        for row in labels
        if _pair_key(string_value(row.get("left_doc_id")), string_value(row.get("right_doc_id"))) in candidate_pairs
    )
    return PairLabelReport(
        label_count=len(labels),
        positive_label_count=len(positive_pairs),
        missing_positive_pairs=missing_positive_pairs,
        labeled_candidate_count=labeled_candidate_count,
    )


__all__ = [
    "MembershipDiff",
    "MembershipSnapshot",
    "PairDecisionDiff",
    "PairDecisionSnapshot",
    "PairLabelReport",
    "compare_membership_snapshots",
    "compare_pair_decision_snapshots",
    "evaluate_pair_labels",
    "load_membership_snapshot",
    "membership_snapshot_from_assignment_rows",
    "pair_decision_snapshot_from_pair_feature_records",
]

"""Evidence helpers for related-document decisions.

This module owns serializable structures and formatting utilities for cluster comparison evidence. It consumes comparison metadata from heuristics and emits deterministic values for audit CSVs. It does not decide whether documents should merge."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from jmail_utils.repair.cluster.heuristics.models import DocumentComparison
from jmail_utils.repair.cluster.models import DocumentCluster
from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.sanitation import DocumentSanitationDecision


from jmail_utils.repair.utils.disjoint_set import DisjointSet as _UnionFind
_REASON_SCORE = {
    "shared_duplicate_message": 0.99,
    "strong_body_overlap": 0.97,
    "same_sender_body_overlap": 0.95,
    "same_sender_ocr_duplicate": 0.93,
    "quoted_tail_overlap": 0.90,
    "short_subject_wrapper": 0.86,
    "financial_subject_temporal_thread": 0.78,
    "body_overlap_plus_metadata": 0.74,
}
_DUPLICATE_REASONS = {
    "shared_duplicate_message",
    "strong_body_overlap",
    "same_sender_body_overlap",
    "same_sender_ocr_duplicate",
}
_WEAK_REASONS = {
    "short_subject_wrapper",
    "quoted_tail_overlap",
    "financial_subject_temporal_thread",
    "body_overlap_plus_metadata",
}


@dataclass(frozen=True)
class ClusterConfidence:
    score: float
    bucket: str
    weakest_reason: str



def score_comparison(comparison: DocumentComparison) -> float:
    score = 0.0
    for reason in comparison.reasons:
        score = max(score, _REASON_SCORE.get(reason, 0.70))
    score = max(score, min(0.995, 0.55 + 0.30 * float(comparison.document_overlap) + 0.15 * float(comparison.max_message_overlap)))
    if comparison.duplicate_links > 0:
        score = max(score, 0.985)
    elif comparison.thread_links > 1:
        score = max(score, 0.90)
    return round(min(score, 0.995), 3)



def pair_evidence_rows(
    evidence: Sequence[DocumentComparison],
    *,
    sanitation_decisions: Mapping[str, DocumentSanitationDecision] | None = None,
) -> list[dict[str, object]]:
    sanitation_decisions = sanitation_decisions or {}
    rows: list[dict[str, object]] = []
    for comparison in evidence:
        left_decision = sanitation_decisions.get(comparison.left_doc_id)
        right_decision = sanitation_decisions.get(comparison.right_doc_id)
        rows.append({
            "left_doc_id": comparison.left_doc_id,
            "right_doc_id": comparison.right_doc_id,
            "reason": comparison.reason,
            "reasons": " | ".join(comparison.reasons),
            "duplicate_reasons": " | ".join(comparison.duplicate_reasons),
            "attachment_reasons": " | ".join(comparison.attachment_reasons),
            "thread_reasons": " | ".join(comparison.thread_reasons),
            "score": score_comparison(comparison),
            "document_overlap": round(comparison.document_overlap, 4),
            "max_message_overlap": round(comparison.max_message_overlap, 4),
            "duplicate_links": comparison.duplicate_links,
            "thread_links": comparison.thread_links,
            "subject_overlap": comparison.subject_overlap,
            "sender_overlap": comparison.sender_overlap,
            "days_apart": comparison.days_apart,
            "temporal_score": round(comparison.temporal_score, 4),
            "token_overlap": round(comparison.token_overlap, 4),
            "partial_ratio": round(comparison.partial_ratio, 4),
            "low_information_support": comparison.low_information_support,
            "left_sanitation_label": left_decision.label if left_decision else "clean",
            "right_sanitation_label": right_decision.label if right_decision else "clean",
            "either_flagged": bool(left_decision and left_decision.label != "clean") or bool(right_decision and right_decision.label != "clean"),
        })
    rows.sort(key=lambda row: (-float(row["score"]), str(row["left_doc_id"]), str(row["right_doc_id"])))
    return rows



def duplicate_core_map(evidence: Sequence[DocumentComparison]) -> dict[str, tuple[str, int]]:
    doc_ids = sorted({comparison.left_doc_id for comparison in evidence} | {comparison.right_doc_id for comparison in evidence})
    union_find = _UnionFind(doc_ids)
    for comparison in evidence:
        if comparison.duplicate_reasons:
            union_find.union(comparison.left_doc_id, comparison.right_doc_id)
    groups: dict[str, list[str]] = defaultdict(list)
    for doc_id in doc_ids:
        groups[union_find.find(doc_id)].append(doc_id)
    sizes = {root: len(doc_list) for root, doc_list in groups.items()}
    return {doc_id: (union_find.find(doc_id), sizes[union_find.find(doc_id)]) for doc_id in doc_ids}



def bridge_edge_rows(
    evidence: Sequence[DocumentComparison],
    *,
    sanitation_decisions: Mapping[str, DocumentSanitationDecision] | None = None,
) -> list[dict[str, object]]:
    sanitation_decisions = sanitation_decisions or {}
    core_map = duplicate_core_map(evidence)
    rows: list[dict[str, object]] = []
    for comparison in evidence:
        if not comparison.reasons:
            continue
        if set(comparison.reasons) <= _DUPLICATE_REASONS:
            continue
        left_core, left_core_size = core_map.get(comparison.left_doc_id, (comparison.left_doc_id, 1))
        right_core, right_core_size = core_map.get(comparison.right_doc_id, (comparison.right_doc_id, 1))
        if left_core == right_core:
            continue
        left_decision = sanitation_decisions.get(comparison.left_doc_id)
        right_decision = sanitation_decisions.get(comparison.right_doc_id)
        rows.append({
            "left_doc_id": comparison.left_doc_id,
            "right_doc_id": comparison.right_doc_id,
            "reason": comparison.reason,
            "reasons": " | ".join(comparison.reasons),
            "score": score_comparison(comparison),
            "left_duplicate_core": left_core,
            "right_duplicate_core": right_core,
            "left_duplicate_core_size": left_core_size,
            "right_duplicate_core_size": right_core_size,
            "document_overlap": round(comparison.document_overlap, 4),
            "max_message_overlap": round(comparison.max_message_overlap, 4),
            "duplicate_links": comparison.duplicate_links,
            "thread_links": comparison.thread_links,
            "days_apart": comparison.days_apart,
            "left_sanitation_label": left_decision.label if left_decision else "clean",
            "right_sanitation_label": right_decision.label if right_decision else "clean",
        })
    rows.sort(
        key=lambda row: (
            -(int(row["left_duplicate_core_size"]) + int(row["right_duplicate_core_size"])),
            float(row["score"]),
            str(row["left_doc_id"]),
            str(row["right_doc_id"]),
        )
    )
    return rows



def _cluster_edge_map(evidence: Sequence[DocumentComparison]) -> dict[tuple[str, str], DocumentComparison]:
    edge_map: dict[tuple[str, str], DocumentComparison] = {}
    for comparison in evidence:
        key = tuple(sorted((comparison.left_doc_id, comparison.right_doc_id)))
        edge_map[key] = comparison
    return edge_map



def _cluster_confidence(doc_ids: Sequence[str], evidence: Sequence[DocumentComparison]) -> ClusterConfidence:
    ordered_doc_ids = tuple(sorted(doc_ids))
    if len(ordered_doc_ids) <= 1:
        return ClusterConfidence(score=1.0, bucket="singleton", weakest_reason="")
    union_find = _UnionFind(ordered_doc_ids)
    scored_edges = []
    for comparison in evidence:
        score = score_comparison(comparison)
        scored_edges.append((score, comparison.reason, comparison))
    scored_edges.sort(key=lambda item: (-item[0], item[1], item[2].left_doc_id, item[2].right_doc_id))
    weakest_score = 1.0
    weakest_reason = ""
    selected = 0
    for score, reason, comparison in scored_edges:
        if union_find.find(comparison.left_doc_id) == union_find.find(comparison.right_doc_id):
            continue
        union_find.union(comparison.left_doc_id, comparison.right_doc_id)
        weakest_score = min(weakest_score, score)
        weakest_reason = reason
        selected += 1
        if selected == len(ordered_doc_ids) - 1:
            break
    if weakest_score >= 0.95:
        bucket = "high"
    elif weakest_score >= 0.85:
        bucket = "medium"
    else:
        bucket = "low"
    return ClusterConfidence(score=round(weakest_score, 3), bucket=bucket, weakest_reason=weakest_reason)



def _cluster_subjects(cluster: DocumentCluster) -> tuple[str, ...]:
    subjects: list[str] = []
    for document in cluster.documents:
        for message in document.messages:
            if message.subject:
                subjects.append(message.subject.strip())
    counter = Counter(subjects)
    return tuple(subject for subject, _ in counter.most_common(5))



def _cluster_senders(cluster: DocumentCluster) -> tuple[str, ...]:
    senders: list[str] = []
    for document in cluster.documents:
        for message in document.messages:
            if message.sender:
                senders.append(message.sender.strip())
    counter = Counter(senders)
    return tuple(sender for sender, _ in counter.most_common(5))



def cluster_evidence_rows(
    clusters: Sequence[DocumentCluster],
    evidence: Sequence[DocumentComparison],
    *,
    sanitation_decisions: Mapping[str, DocumentSanitationDecision] | None = None,
) -> list[dict[str, object]]:
    sanitation_decisions = sanitation_decisions or {}
    edge_map = _cluster_edge_map(evidence)
    rows: list[dict[str, object]] = []

    for cluster in clusters:
        doc_ids = tuple(document.doc_id for document in cluster.documents)
        doc_id_set = set(doc_ids)
        cluster_edges = [
            comparison
            for key, comparison in edge_map.items()
            if key[0] in doc_id_set and key[1] in doc_id_set
        ]
        reason_counter: Counter[str] = Counter()
        weak_edge_count = 0
        duplicate_edge_count = 0
        for comparison in cluster_edges:
            reason_counter.update(comparison.reasons)
            if set(comparison.reasons) & _WEAK_REASONS:
                weak_edge_count += 1
            if set(comparison.reasons) & _DUPLICATE_REASONS:
                duplicate_edge_count += 1

        decisions = [sanitation_decisions.get(doc_id) for doc_id in doc_ids]
        flagged = [decision for decision in decisions if decision is not None and decision.label != "clean"]
        label_counts = Counter(decision.label for decision in flagged if decision is not None)
        confidence = _cluster_confidence(doc_ids, cluster_edges)

        if label_counts.get("quarantine", 0) > 0:
            action_recommendation = "quarantine_doc"
        elif label_counts.get("explode", 0) > 0:
            action_recommendation = "validate_explode"
        elif confidence.bucket == "low" or weak_edge_count > duplicate_edge_count:
            action_recommendation = "inspect_bridge_chain"
        else:
            action_recommendation = "verify_cluster"

        priority = (
            len(doc_ids) * (3 if confidence.bucket == "low" else 2 if confidence.bucket == "medium" else 1)
            + weak_edge_count * 2
            + label_counts.get("quarantine", 0) * 20
            + label_counts.get("explode", 0) * 10
            + label_counts.get("review", 0) * 5
        )

        rows.append({
            "cluster_id": doc_ids[0] if doc_ids else "",
            "cluster_size": len(doc_ids),
            "doc_ids": " | ".join(doc_ids),
            "confidence_bucket": confidence.bucket,
            "confidence_score": confidence.score,
            "weakest_reason": confidence.weakest_reason,
            "edge_count": len(cluster_edges),
            "duplicate_edge_count": duplicate_edge_count,
            "weak_edge_count": weak_edge_count,
            "top_reasons": " | ".join(f"{reason}:{count}" for reason, count in reason_counter.most_common(6)),
            "top_subjects": " | ".join(_cluster_subjects(cluster)),
            "top_senders": " | ".join(_cluster_senders(cluster)),
            "quarantine_doc_count": label_counts.get("quarantine", 0),
            "explode_doc_count": label_counts.get("explode", 0),
            "review_doc_count": label_counts.get("review", 0),
            "flagged_doc_ids": " | ".join(
                decision.doc_id for decision in sorted(flagged, key=lambda item: (-item.severity, item.doc_id))
            ),
            "priority": priority,
            "action_recommendation": action_recommendation,
        })

    rows.sort(key=lambda row: (-int(row["priority"]), -int(row["cluster_size"]), str(row["cluster_id"])))
    return rows



def build_cluster_review_queue(
    clusters: Sequence[DocumentCluster],
    evidence: Sequence[DocumentComparison],
    *,
    sanitation_decisions: Mapping[str, DocumentSanitationDecision] | None = None,
    limit: int | None = None,
) -> list[dict[str, object]]:
    rows = cluster_evidence_rows(clusters, evidence, sanitation_decisions=sanitation_decisions)
    if limit is not None:
        return rows[:limit]
    return rows

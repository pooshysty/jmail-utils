"""Public in-memory document clustering orchestration."""

from __future__ import annotations

from typing import Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.repair.cluster.models import DocumentCluster
from jmail_utils.repair.utils.disjoint_set import DisjointSet

from jmail_utils.repair.cluster.heuristics.blocking import iter_candidate_pairs, _partition_prepared_documents
from jmail_utils.repair.cluster.heuristics.document_compare import _compare_prepared_documents
from jmail_utils.repair.cluster.heuristics.merge_rules import (
    _attach_low_information_singletons,
    _group_doc_ids,
    explode_source_bucket_documents,
    merge_cluster,
)
from jmail_utils.repair.cluster.heuristics.models import (
    ClusterPolicy,
    DocumentComparison,
    MergeConfig,
    _PreparedDocument,
)
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.heuristics.temporal import _sort_datetime_key

def _prepare_input_documents(
    documents: Sequence[EmailDocument],
    config: MergeConfig,
    *,
    explode_source_buckets: bool,
) -> tuple[_PreparedDocument, ...]:
    if explode_source_buckets:
        documents = explode_source_bucket_documents(documents)
    return tuple(prepare_document(document, config) for document in documents)



def generate_document_evidence_from_prepared(
    prepared_documents: Sequence[_PreparedDocument],
    config: MergeConfig,
    *,
    include_unrelated: bool = False,
) -> list[DocumentComparison]:
    evidence: list[DocumentComparison] = []
    for partition in _partition_prepared_documents(prepared_documents, config):
        for left, right in iter_candidate_pairs(partition, config):
            comparison = _compare_prepared_documents(left, right, config)
            if include_unrelated or comparison.is_related:
                evidence.append(comparison)
    evidence.sort(key=lambda item: (item.left_doc_id, item.right_doc_id))
    return evidence



def _comparison_matches_policy(comparison: DocumentComparison, policy: ClusterPolicy) -> bool:
    return bool(policy.union_reasons & set(comparison.reasons))



def cluster_from_prepared_and_evidence(
    prepared_documents: Sequence[_PreparedDocument],
    evidence: Sequence[DocumentComparison],
    config: MergeConfig,
    policy: ClusterPolicy,
) -> list[DocumentCluster]:
    union_find = DisjointSet([prepared.document.doc_id for prepared in prepared_documents])
    document_lookup = {prepared.document.doc_id: prepared.document for prepared in prepared_documents}

    for comparison in evidence:
        if _comparison_matches_policy(comparison, policy):
            union_find.union(comparison.left_doc_id, comparison.right_doc_id)

    if policy.attach_low_information_singletons:
        _attach_low_information_singletons(prepared_documents, union_find, config)

    grouped_doc_ids = _group_doc_ids(prepared_documents, union_find)

    clusters: list[DocumentCluster] = []
    for doc_ids in grouped_doc_ids.values():
        ordered_documents = tuple(
            sorted(
                (document_lookup[doc_id] for doc_id in doc_ids),
                key=lambda document: (
                    _sort_datetime_key(document.earliest_sent_at),
                    document.doc_id,
                ),
            )
        )
        merged = merge_cluster(ordered_documents, config=config)
        clusters.append(
            DocumentCluster(
                doc_ids=tuple(document.doc_id for document in ordered_documents),
                documents=ordered_documents,
                merged=merged,
            )
        )
    clusters.sort(key=lambda cluster: (_sort_datetime_key(cluster.documents[0].earliest_sent_at), cluster.doc_ids))
    return clusters



def _documents_for_evidence_or_clustering(
    documents: Sequence[EmailDocument],
    *,
    apply_sanitation: bool,
    drop_quarantined: bool,
    keep_review_documents: bool,
) -> list[EmailDocument]:
    prepared = list(documents)
    if not apply_sanitation:
        return prepared
    from jmail_utils.corpus.sanitation import sanitize_documents

    sanitized, _decisions = sanitize_documents(
        prepared,
        drop_quarantined=drop_quarantined,
        keep_review_documents=keep_review_documents,
    )
    return sanitized



def generate_document_evidence(
    documents: Sequence[EmailDocument],
    config: MergeConfig | None = None,
    *,
    explode_source_buckets: bool = False,
    apply_sanitation: bool = False,
    drop_quarantined: bool = True,
    keep_review_documents: bool = True,
    include_unrelated: bool = False,
) -> list[DocumentComparison]:
    """Generate pairwise document evidence without clustering it transitively."""

    config = config or MergeConfig()
    candidate_documents = _documents_for_evidence_or_clustering(
        documents,
        apply_sanitation=apply_sanitation,
        drop_quarantined=drop_quarantined,
        keep_review_documents=keep_review_documents,
    )
    prepared_documents = _prepare_input_documents(
        candidate_documents,
        config,
        explode_source_buckets=explode_source_buckets,
    )
    return generate_document_evidence_from_prepared(
        prepared_documents,
        config,
        include_unrelated=include_unrelated,
    )



def cluster_from_evidence(
    documents: Sequence[EmailDocument],
    evidence: Sequence[DocumentComparison],
    config: MergeConfig | None = None,
    *,
    explode_source_buckets: bool = False,
    apply_sanitation: bool = False,
    drop_quarantined: bool = True,
    keep_review_documents: bool = True,
    policy: ClusterPolicy | None = None,
) -> list[DocumentCluster]:
    """Cluster documents from explicit pairwise evidence under a chosen policy."""

    config = config or MergeConfig()
    policy = policy or SCOPED_THREAD_POLICY
    candidate_documents = _documents_for_evidence_or_clustering(
        documents,
        apply_sanitation=apply_sanitation,
        drop_quarantined=drop_quarantined,
        keep_review_documents=keep_review_documents,
    )
    prepared_documents = _prepare_input_documents(
        candidate_documents,
        config,
        explode_source_buckets=explode_source_buckets,
    )
    return cluster_from_prepared_and_evidence(prepared_documents, evidence, config, policy)



def cluster_documents(
    documents: Sequence[EmailDocument],
    config: MergeConfig | None = None,
    *,
    explode_source_buckets: bool = False,
    apply_sanitation: bool = False,
    drop_quarantined: bool = True,
    keep_review_documents: bool = True,
    policy: ClusterPolicy | None = None,
) -> list[DocumentCluster]:
    """Cluster documents under a chosen policy and build merged thread objects.

    The default ``SCOPED_THREAD_POLICY`` preserves the existing related-thread behavior for
    reasonably scoped candidate sets. Use ``GLOBAL_DEDUPE_POLICY`` or
    ``GLOBAL_DEDUPE_WITH_ATTACH_POLICY`` when you want corpus-level duplicate-safe clustering
    with weaker overlap edges kept out of the transitive closure.
    """

    config = config or MergeConfig()
    policy = policy or SCOPED_THREAD_POLICY
    candidate_documents = _documents_for_evidence_or_clustering(
        documents,
        apply_sanitation=apply_sanitation,
        drop_quarantined=drop_quarantined,
        keep_review_documents=keep_review_documents,
    )
    prepared_documents = _prepare_input_documents(
        candidate_documents,
        config,
        explode_source_buckets=explode_source_buckets,
    )
    evidence = generate_document_evidence_from_prepared(prepared_documents, config)
    return cluster_from_prepared_and_evidence(prepared_documents, evidence, config, policy)

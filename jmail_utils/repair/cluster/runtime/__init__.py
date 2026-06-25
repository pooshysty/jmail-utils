"""Runtime-layer cache and replay helpers for cluster iteration.

This package owns cache manifests, cache storage, and layer records. Import
runtime builders directly from ``jmail_utils.repair.cluster.runtime.builders``
to avoid loading pipeline orchestration from lightweight manifest imports.
"""
from jmail_utils.repair.cluster.runtime.manifest import (
    LAYER_MANIFEST_SCHEMA_VERSION,
    LayerManifest,
    canonical_json,
    config_hash,
    corpus_fingerprint,
    layer_identity_hash,
    policy_hash,
    selection_hash,
    stable_hash,
)
from jmail_utils.repair.cluster.runtime.layers import (
    CandidatePairRecord,
    PairFeatureRecord,
    PreparedDocumentRecord,
    PreparedMessageRecord,
    SanitationDecisionRecord,
    SanitizedMessageRecord,
    candidate_pair_records_from_prepared_documents,
    document_comparisons_from_pair_feature_records,
    documents_from_sanitized_message_records,
    pair_feature_records_from_candidate_pairs,
    pair_features_from_records,
    prepared_candidate_pairs_from_records,
    prepared_documents_from_records,
    prepared_records_from_documents,
    sanitation_decision_records_from_decisions,
    sanitized_message_records_from_documents,
)
from jmail_utils.repair.cluster.runtime.store import (
    DEFAULT_CLUSTER_CACHE_DIR,
    CacheLayerMetrics,
    CacheLayerPaths,
    CacheLookup,
    ClusterRuntimeCacheStore,
)

__all__ = [
    "DEFAULT_CLUSTER_CACHE_DIR",
    "LAYER_MANIFEST_SCHEMA_VERSION",
    "CacheLayerMetrics",
    "CacheLayerPaths",
    "CacheLookup",
    "CandidatePairRecord",
    "ClusterRuntimeCacheStore",
    "LayerManifest",
    "PairFeatureRecord",
    "PreparedDocumentRecord",
    "PreparedMessageRecord",
    "SanitationDecisionRecord",
    "SanitizedMessageRecord",
    "candidate_pair_records_from_prepared_documents",
    "canonical_json",
    "config_hash",
    "corpus_fingerprint",
    "document_comparisons_from_pair_feature_records",
    "documents_from_sanitized_message_records",
    "layer_identity_hash",
    "pair_feature_records_from_candidate_pairs",
    "pair_features_from_records",
    "policy_hash",
    "prepared_candidate_pairs_from_records",
    "prepared_documents_from_records",
    "prepared_records_from_documents",
    "sanitation_decision_records_from_decisions",
    "sanitized_message_records_from_documents",
    "selection_hash",
    "stable_hash",
]

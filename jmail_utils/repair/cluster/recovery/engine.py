"""Public façade for risky-singleton recovery."""

from __future__ import annotations

from jmail_utils.repair.cluster.recovery.fragments import explode_document_for_recovery
from jmail_utils.repair.cluster.recovery.indexing import (
    build_strong_cluster_index,
    find_risky_singleton_doc_ids,
    _index_add,
    _message_key_bundle,
)
from jmail_utils.repair.cluster.recovery.low_trust import _low_trust_split_component_body_hash_anchor_reason
from jmail_utils.repair.cluster.recovery.models import (
    AssignmentRecord,
    ComponentDecision,
    RecoveredComponent,
    RiskySingletonRecoveryPaths,
    RiskySingletonRecoveryResult,
    _ProbeSummary,
)
from jmail_utils.repair.cluster.recovery.output import recover_risky_singletons_from_corpus
from jmail_utils.repair.cluster.recovery.planning import (
    _plan_document_recovery,
    componentize_risky_singleton,
    root_document_recovery_profile,
)

__all__ = [
    "AssignmentRecord",
    "ComponentDecision",
    "RecoveredComponent",
    "RiskySingletonRecoveryPaths",
    "RiskySingletonRecoveryResult",
    "_ProbeSummary",
    "_index_add",
    "_low_trust_split_component_body_hash_anchor_reason",
    "_message_key_bundle",
    "_plan_document_recovery",
    "build_strong_cluster_index",
    "componentize_risky_singleton",
    "explode_document_for_recovery",
    "find_risky_singleton_doc_ids",
    "recover_risky_singletons_from_corpus",
    "root_document_recovery_profile",
]

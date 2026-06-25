"""Constants and policy registry for the streamed clustering pipeline."""

from __future__ import annotations

from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy
from jmail_utils.repair.cluster.heuristics.policies import (
    GLOBAL_DEDUPE_POLICY,
    GLOBAL_DEDUPE_WITH_ATTACH_POLICY,
    SCOPED_THREAD_POLICY,
)
from jmail_utils.repair.cluster.artifacts import CLUSTER_SIZE_THRESHOLDS, TOP_CLUSTER_LIMIT

POLICIES: dict[str, ClusterPolicy] = {
    SCOPED_THREAD_POLICY.name: SCOPED_THREAD_POLICY,
    GLOBAL_DEDUPE_POLICY.name: GLOBAL_DEDUPE_POLICY,
    GLOBAL_DEDUPE_WITH_ATTACH_POLICY.name: GLOBAL_DEDUPE_WITH_ATTACH_POLICY,
}
THRESHOLDS = CLUSTER_SIZE_THRESHOLDS
EVIDENCE_LIMIT = 100_000

__all__ = ["EVIDENCE_LIMIT", "POLICIES", "THRESHOLDS", "TOP_CLUSTER_LIMIT"]

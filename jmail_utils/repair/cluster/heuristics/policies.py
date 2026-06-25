"""Named merge policies.

This module owns stable ClusterPolicy presets for scoped threads and global dedupe modes. It is consumed by the clustering engine and pipeline. It does not compare documents directly."""

from __future__ import annotations

from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy


SCOPED_THREAD_POLICY = ClusterPolicy(
    name="scoped_thread",
    union_reasons=frozenset({
        "strong_body_overlap",
        "shared_duplicate_message",
        "same_sender_body_overlap",
        "same_sender_ocr_duplicate",
        "short_subject_wrapper",
        "quoted_tail_overlap",
        "body_overlap_plus_metadata",
        "financial_subject_temporal_thread",
    }),
    attach_low_information_singletons=True,
)

GLOBAL_DEDUPE_POLICY = ClusterPolicy(
    name="global_dedupe",
    union_reasons=frozenset({
        "strong_body_overlap",
        "shared_duplicate_message",
        "same_sender_body_overlap",
        "same_sender_ocr_duplicate",
    }),
    attach_low_information_singletons=False,
)

GLOBAL_DEDUPE_WITH_ATTACH_POLICY = ClusterPolicy(
    name="global_dedupe_with_attach",
    union_reasons=GLOBAL_DEDUPE_POLICY.union_reasons,
    attach_low_information_singletons=True,
)

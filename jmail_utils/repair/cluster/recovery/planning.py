"""Recovery componentization and attachment planning rules."""

from __future__ import annotations

from collections import Counter
from typing import Mapping

from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.sanitation import classify_document_sanitation
from jmail_utils.normalize.contacts import normalize_sender
from jmail_utils.normalize.subject import normalize_subject

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.recovery.fragments import (
    _component_document,
    _normalize_component_mode,
    _whole_document_component,
    explode_document_for_recovery,
)
from jmail_utils.repair.cluster.recovery.indexing import _probe_component
from jmail_utils.repair.cluster.recovery.keys import _normalized_day
from jmail_utils.repair.cluster.recovery.low_trust import (
    _leave_singleton_summary,
    _low_trust_split_component_body_hash_anchor_reason,
    _low_trust_whole_doc_body_hash_anchor_reason,
)
from jmail_utils.repair.cluster.recovery.models import (
    RecoveredComponent,
    RootDocumentRecoveryProfile,
    _ProbeSummary,
    _RecoveryPlan,
)

def root_document_recovery_profile(
    document: EmailDocument,
    *,
    config: MergeConfig | None = None,
    sanitation_decision=None,
) -> RootDocumentRecoveryProfile:
    config = config or MergeConfig()
    decision = sanitation_decision or classify_document_sanitation(document)

    normalized_subjects = [normalize_subject(message.subject) for message in document.messages]
    normalized_subjects = [value for value in normalized_subjects if value]
    normalized_senders = [
        normalize_sender(
            message.sender,
            email_aliases=config.email_aliases,
            sender_aliases=config.sender_aliases,
        )
        for message in document.messages
    ]
    normalized_senders = [value for value in normalized_senders if value and value != "unknown"]
    distinct_days = sorted({_normalized_day(message.sent_at) for message in document.messages if _normalized_day(message.sent_at)})
    years = sorted({int(message.sent_at.year) for message in document.messages if message.sent_at is not None and 1900 <= int(message.sent_at.year) <= 2100})

    dominant_subject_share = 0.0
    if normalized_subjects:
        dominant_subject_share = max(Counter(normalized_subjects).values()) / max(1, len(normalized_subjects))

    reasons: list[str] = []
    can_attach_whole_doc = True
    if decision.label == "quarantine":
        can_attach_whole_doc = False
        reasons.append("sanitation_quarantine")
    if decision.label == "explode":
        can_attach_whole_doc = False
        reasons.append("sanitation_explode")
    if decision.known_source_bucket_layout:
        can_attach_whole_doc = False
        reasons.append("known_source_bucket_layout")
    if decision.distinct_year_count >= 2 or decision.year_span >= 2:
        can_attach_whole_doc = False
        reasons.append("multi_year_bundle")
    if len(document.messages) > 60:
        can_attach_whole_doc = False
        reasons.append("very_large_doc")
    if len(set(normalized_subjects)) > 6:
        can_attach_whole_doc = False
        reasons.append("many_subject_families")
    if len(set(normalized_senders)) > 12:
        can_attach_whole_doc = False
        reasons.append("many_senders")
    if len(distinct_days) > 120:
        can_attach_whole_doc = False
        reasons.append("wide_day_span")
    if decision.duplicate_body_ratio >= 0.40:
        can_attach_whole_doc = False
        reasons.append("repeated_body_blocks")

    return RootDocumentRecoveryProfile(
        message_count=len(document.messages),
        normalized_subject_count=len(set(normalized_subjects)),
        normalized_sender_count=len(set(normalized_senders)),
        distinct_day_count=len(distinct_days),
        distinct_year_count=len(years),
        year_span=(years[-1] - years[0]) if len(years) >= 2 else 0,
        dominant_subject_share=dominant_subject_share,
        duplicate_body_ratio=float(decision.duplicate_body_ratio),
        known_source_bucket_layout=bool(decision.known_source_bucket_layout),
        can_attach_whole_doc=can_attach_whole_doc,
        reasons=tuple(reasons),
    )


def _componentize_by_split_recluster(document: EmailDocument, *, config: MergeConfig | None = None) -> list[RecoveredComponent]:
    config = config or MergeConfig()
    exploded = explode_document_for_recovery(document)
    if not exploded:
        return []
    if len(exploded) == 1:
        return [
            RecoveredComponent(
                source_doc_id=document.doc_id,
                component_index=0,
                component_doc_ids=(exploded[0].doc_id,),
                document=exploded[0],
                message_count=1,
            )
        ]
    clusters = cluster_documents(exploded, config=config, policy=SCOPED_THREAD_POLICY)
    components: list[RecoveredComponent] = []
    ordered_clusters = sorted(
        clusters,
        key=lambda cluster: (
            cluster.documents[0].earliest_sent_at.isoformat() if cluster.documents and cluster.documents[0].earliest_sent_at is not None else "",
            cluster.doc_ids,
        ),
    )
    for component_index, cluster in enumerate(ordered_clusters):
        component_doc_ids = tuple(sorted(cluster.doc_ids))
        component_document = _component_document(document.doc_id, component_index, cluster)
        components.append(
            RecoveredComponent(
                source_doc_id=document.doc_id,
                component_index=component_index,
                component_doc_ids=component_doc_ids,
                document=component_document,
                message_count=sum(len(child.messages) for child in cluster.documents),
            )
        )
    return components


def componentize_risky_singleton(
    document: EmailDocument,
    *,
    config: MergeConfig | None = None,
    mode: str = "split_recluster",
    sanitation_decision=None,
) -> list[RecoveredComponent]:
    config = config or MergeConfig()
    component_mode = _normalize_component_mode(mode)
    if component_mode == "root_doc":
        profile = root_document_recovery_profile(document, config=config, sanitation_decision=sanitation_decision)
        if profile.can_attach_whole_doc:
            return [_whole_document_component(document)]
    return _componentize_by_split_recluster(document, config=config)


def _plan_document_recovery(
    document: EmailDocument,
    strong_index: Mapping[str, Mapping[str, object]],
    config: MergeConfig,
    *,
    component_mode: str = "split_recluster",
    sanitation_decision=None,
) -> _RecoveryPlan:
    normalized_mode = _normalize_component_mode(component_mode)
    if normalized_mode == "split_recluster":
        components = tuple(_componentize_by_split_recluster(document, config=config))
        summaries = tuple(_probe_component(component, strong_index, config) for component in components)
        return _RecoveryPlan(components=components, summaries=summaries, route="split_recluster")

    decision = sanitation_decision or classify_document_sanitation(document)
    profile = root_document_recovery_profile(document, config=config, sanitation_decision=decision)
    whole_component = _whole_document_component(document)
    whole_summary = _probe_component(whole_component, strong_index, config)
    low_trust_anchor_reason = _low_trust_whole_doc_body_hash_anchor_reason(document, strong_index, config, whole_summary)
    base_notes = [f"whole_doc_probe={whole_summary.status}"]
    if profile.reasons:
        base_notes.append(f"profile_reasons={','.join(profile.reasons)}")
    if low_trust_anchor_reason:
        base_notes.append(f"low_trust_body_hash_anchor={low_trust_anchor_reason}")

    if whole_summary.status == "leave_singleton":
        return _RecoveryPlan((whole_component,), (whole_summary,), "whole_doc_leave_singleton", tuple(base_notes))
    if whole_summary.status == "attach" and profile.can_attach_whole_doc and not low_trust_anchor_reason:
        return _RecoveryPlan((whole_component,), (whole_summary,), "whole_doc_attach", tuple(base_notes))

    split_components = tuple(_componentize_by_split_recluster(document, config=config))
    split_summaries = tuple(_probe_component(component, strong_index, config) for component in split_components)
    split_component_veto_details: list[str] = []
    adjusted_split_summaries: list[_ProbeSummary] = []
    for component, summary in zip(split_components, split_summaries):
        component_low_trust_reason = _low_trust_split_component_body_hash_anchor_reason(
            component,
            strong_index,
            config,
            summary,
        )
        if component_low_trust_reason:
            adjusted_split_summaries.append(_leave_singleton_summary(summary))
            split_component_veto_details.append(f"{component.component_index}:{component_low_trust_reason}")
            continue
        adjusted_split_summaries.append(summary)
    split_summaries = tuple(adjusted_split_summaries)
    if low_trust_anchor_reason:
        fallback_route = "split_fallback_low_trust_anchor"
    else:
        fallback_route = "split_fallback_conflict" if whole_summary.status == "quarantine" else "split_fallback_noncoherent_attach"
    fallback_notes = [*base_notes, f"fallback_component_count={len(split_components)}"]
    if split_component_veto_details:
        fallback_notes.append(f"low_trust_component_vetoes={len(split_component_veto_details)}")
        fallback_notes.append(f"low_trust_component_veto_details={','.join(split_component_veto_details)}")
    if len(split_components) == 1 and len(split_summaries) == 1:
        only_summary = split_summaries[0]
        if low_trust_anchor_reason and only_summary.status == "attach":
            return _RecoveryPlan(
                (whole_component,),
                (_leave_singleton_summary(only_summary),),
                "whole_doc_leave_singleton_low_trust_anchor",
                tuple(fallback_notes),
            )
        collapsed_route = "whole_doc_attach_after_fallback" if only_summary.status == "attach" else "whole_doc_quarantine_after_fallback" if only_summary.status == "quarantine" else "whole_doc_leave_singleton_after_fallback"
        return _RecoveryPlan((whole_component,), (only_summary,), collapsed_route, tuple(fallback_notes))
    return _RecoveryPlan(split_components, split_summaries, fallback_route, tuple(fallback_notes))

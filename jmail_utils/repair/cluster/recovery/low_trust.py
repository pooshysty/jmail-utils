"""Low-trust body-hash vetoes for recovery planning."""

from __future__ import annotations

import re
from typing import Mapping, Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.normalize.body import normalize_body_with_quote_markers, split_body_views

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.recovery.constants import (
    _LOW_TRUST_ADDRESS_MARKER_RE,
    _LOW_TRUST_CONFIDENTIALITY_MARKERS,
    _LOW_TRUST_CONTACT_MARKER_RE,
    _LOW_TRUST_LARRY_SCHEDULING_MARKERS,
    _LOW_TRUST_ORG_MARKER_RE,
    _LOW_TRUST_POSTAL_MARKER_RE,
)
from jmail_utils.repair.cluster.recovery.keys import _index_get, _message_key_bundle
from jmail_utils.repair.cluster.recovery.models import RecoveredComponent, _ProbeSummary

def _low_trust_component_veto_count(notes: Sequence[str]) -> int:
    prefix = "low_trust_component_vetoes="
    for note in notes:
        if not note.startswith(prefix):
            continue
        try:
            return max(0, int(note[len(prefix) :]))
        except ValueError:
            return 0
    return 0

def _low_trust_body_hash_anchor_reason(normalized_body: str) -> str:
    text = re.sub(r"\s+", " ", normalized_body or "").strip()
    if not text:
        return ""

    if (
        _LOW_TRUST_LARRY_SCHEDULING_MARKERS[0] in text
        and (
            _LOW_TRUST_LARRY_SCHEDULING_MARKERS[1] in text
            or "larrysummers.com" in text
            or "lawrencesummers.com" in text
        )
    ):
        return "larry_scheduling_footer"

    if (
        _LOW_TRUST_CONFIDENTIALITY_MARKERS[0] in text
        and (
            _LOW_TRUST_CONFIDENTIALITY_MARKERS[1] in text
            or _LOW_TRUST_CONFIDENTIALITY_MARKERS[2] in text
            or "all rights reserved" in text
            or "copyright" in text
        )
    ):
        return "confidentiality_disclaimer"

    phone_hits = len(_LOW_TRUST_CONTACT_MARKER_RE.findall(text))
    has_address = bool(_LOW_TRUST_ADDRESS_MARKER_RE.search(text) or _LOW_TRUST_POSTAL_MARKER_RE.search(text))
    has_org = bool(_LOW_TRUST_ORG_MARKER_RE.search(text))
    redaction_count = text.count("redaction")
    token_count = len(text.split())
    if (
        token_count <= 40
        and has_address
        and (
            phone_hits >= 2
            or (phone_hits >= 1 and has_org)
            or (has_org and redaction_count >= 1)
        )
    ):
        return "contact_block"

    return ""



def _low_trust_whole_doc_body_hash_anchor_reason(
    document: EmailDocument,
    strong_index: Mapping[str, Mapping[str, object]],
    config: MergeConfig,
    summary: _ProbeSummary,
) -> str:
    if summary.status != "attach":
        return ""
    if summary.hit_key_types != ("body_hash",):
        return ""
    if summary.primary_hit_count != 1:
        return ""

    matched_reason = ""
    matched_count = 0
    for message in document.messages:
        bundle = _message_key_bundle(message, config)
        for key in bundle.primary_by_type.get("body_hash", ()):
            clusters = _index_get(strong_index["primary"], key)
            if clusters != (summary.target_cluster_id,):
                continue
            matched_count += 1
            normalized_body = split_body_views(normalize_body_with_quote_markers(message.body or "")).full_text
            reason = _low_trust_body_hash_anchor_reason(normalized_body)
            if reason:
                matched_reason = reason
    if matched_count == 1:
        return matched_reason
    return ""



def _leave_singleton_summary(summary: _ProbeSummary) -> _ProbeSummary:
    return _ProbeSummary(
        status="leave_singleton",
        primary_hit_count=summary.primary_hit_count,
        supporting_hit_count=summary.supporting_hit_count,
        hit_key_types=summary.hit_key_types,
        conflicting_cluster_ids=summary.conflicting_cluster_ids,
    )



def _low_trust_split_component_body_hash_anchor_reason(
    component: RecoveredComponent,
    strong_index: Mapping[str, Mapping[str, object]],
    config: MergeConfig,
    summary: _ProbeSummary,
) -> str:
    if summary.status != "attach":
        return ""
    if summary.hit_key_types != ("body_hash",):
        return ""
    if not component.document.messages:
        return ""

    matched_count = 0
    matched_reason = ""
    per_message_reasons: list[str] = []
    for message in component.document.messages:
        normalized_body = split_body_views(normalize_body_with_quote_markers(message.body or "")).full_text
        per_message_reasons.append(_low_trust_body_hash_anchor_reason(normalized_body))
        bundle = _message_key_bundle(message, config)
        for key in bundle.primary_by_type.get("body_hash", ()):
            clusters = _index_get(strong_index["primary"], key)
            if clusters != (summary.target_cluster_id,):
                continue
            matched_count += 1
            if per_message_reasons[-1]:
                matched_reason = per_message_reasons[-1]

    if matched_count <= 0:
        return ""

    if (
        component.message_count == 1
        and len(component.component_doc_ids) == 1
        and len(component.document.messages) == 1
        and matched_count == 1
    ):
        return matched_reason

    if component.message_count > 4:
        return ""
    if all(reason == "contact_block" for reason in per_message_reasons):
        return "contact_block"
    return ""

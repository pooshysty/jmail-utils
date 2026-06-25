"""Email registry and contact resolution helpers for entity grouping."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Mapping

from jmail_utils.repair.entities.group.models import CandidateIndex, EmailRegistryEntry, ResolvedContact
from jmail_utils.repair.entities.group.names import _looks_like_person_name, _title_case_name, resolve_name_key
from jmail_utils.repair.entities.group.shared import _EMAIL_OWNER_OVERRIDES


def build_email_registry(
    contact_catalog: Mapping[str, Mapping[str, object]],
    candidate_index: CandidateIndex,
) -> dict[str, EmailRegistryEntry]:
    email_occurrences: Counter[str] = Counter()
    email_name_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for raw_contact, stat in contact_catalog.items():
        occurrences = int(stat.get("occurrences") or 0)
        email = str(stat.get("canonical_email") or "")
        name_key = str(stat.get("normalized_name") or "")
        if not email or occurrences <= 0:
            continue
        email_occurrences[email] += occurrences
        resolved = resolve_name_key(name_key, candidate_index)
        if resolved is not None:
            email_name_counts[email][resolved.canonical_name] += occurrences
        elif _looks_like_person_name(name_key):
            email_name_counts[email][_title_case_name(name_key)] += occurrences

    registry: dict[str, EmailRegistryEntry] = {}
    for email, total_occurrences in email_occurrences.items():
        if email in _EMAIL_OWNER_OVERRIDES:
            canonical_name = _EMAIL_OWNER_OVERRIDES[email]
            top_names = tuple(name for name, _ in email_name_counts[email].most_common(5))
            registry[email] = EmailRegistryEntry(
                email=email,
                canonical_name=canonical_name,
                status="trusted_override",
                total_occurrences=total_occurrences,
                distinct_name_count=len(email_name_counts[email]),
                top_name_share=(
                    1.0
                    if not email_name_counts[email]
                    else round(email_name_counts[email][canonical_name] / max(1, sum(email_name_counts[email].values())), 3)
                ),
                top_names=top_names,
            )
            continue

        name_counts = email_name_counts[email]
        if not name_counts:
            registry[email] = EmailRegistryEntry(
                email=email,
                canonical_name=None,
                status="unresolved_email",
                total_occurrences=total_occurrences,
                distinct_name_count=0,
                top_name_share=0.0,
                top_names=(),
            )
            continue

        top_name, top_count = name_counts.most_common(1)[0]
        total_named = sum(name_counts.values())
        share = top_count / max(1, total_named)
        if len(name_counts) == 1 and total_occurrences <= 5:
            status = "weak_single_name"
        elif (share >= 0.75 and top_count >= 3) or (share >= 0.60 and top_count >= 10):
            status = "trusted_email"
        else:
            status = "ambiguous_shared_email"
        registry[email] = EmailRegistryEntry(
            email=email,
            canonical_name=top_name,
            status=status,
            total_occurrences=total_occurrences,
            distinct_name_count=len(name_counts),
            top_name_share=round(share, 3),
            top_names=tuple(name for name, _ in name_counts.most_common(5)),
        )
    return registry


def _role_mix(roles: Counter[str]) -> str:
    return f"S:{roles.get('sender', 0)}/R:{roles.get('to', 0) + roles.get('cc', 0) + roles.get('bcc', 0)}"


def resolve_contact(
    stat: Mapping[str, object],
    candidate_index: CandidateIndex,
    email_registry: Mapping[str, EmailRegistryEntry],
) -> ResolvedContact:
    """Resolve one raw contact statistic row into a canonical contact decision."""
    email = str(stat.get("canonical_email") or "")
    name_key = str(stat.get("normalized_name") or "")
    if email:
        entry = email_registry.get(email)
        if entry and entry.canonical_name and entry.status in {"trusted_override", "trusted_email"}:
            score = 0.995 if entry.status == "trusted_override" else 0.99
            return ResolvedContact(
                canonical_name=entry.canonical_name,
                confidence_bucket="high",
                confidence_score=score,
                evidence="direct_email_match",
                matched_via_email=True,
            )
    resolved = resolve_name_key(name_key, candidate_index)
    if resolved is not None:
        return resolved
    if email:
        entry = email_registry.get(email)
        if entry and entry.canonical_name and entry.status == "weak_single_name":
            return ResolvedContact(
                canonical_name=entry.canonical_name,
                confidence_bucket="medium",
                confidence_score=0.84,
                evidence="weak_email_owner",
                matched_via_email=True,
            )
        return ResolvedContact(
            canonical_name=email,
            confidence_bucket="low",
            confidence_score=0.55,
            evidence="email_only_group",
            matched_via_email=True,
        )
    if name_key and _looks_like_person_name(name_key):
        return ResolvedContact(
            canonical_name=_title_case_name(name_key),
            confidence_bucket="low",
            confidence_score=0.65,
            evidence="standalone_name_group",
            matched_via_email=False,
        )
    fallback = name_key or "unknown"
    return ResolvedContact(
        canonical_name=_title_case_name(fallback) if fallback != "unknown" else fallback,
        confidence_bucket="low",
        confidence_score=0.40,
        evidence="unresolved_contact",
        matched_via_email=False,
    )

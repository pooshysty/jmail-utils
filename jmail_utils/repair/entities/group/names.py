"""Name-candidate generation and fuzzy contact-name resolution."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Mapping

from jmail_utils.normalize.contacts import normalize_name_key

from jmail_utils.repair.entities.group.contacts import _display_name_from_raw, compact_name_key
from jmail_utils.repair.entities.group.models import CandidateIndex, ResolvedContact, _CandidateName
from jmail_utils.repair.entities.group.shared import (
    _MANUAL_ALIAS_ROWS,
    _MANUAL_PREFIX_RULES,
    _MANUAL_SUBSTRING_RULES,
    _NICKNAME_PREFIXES,
    _NOISE_NAME_KEYS,
    _PARTICLE_TOKENS,
    _levenshtein_distance,
)


def _looks_like_person_name(name_key: str) -> bool:
    if not name_key or name_key in _NOISE_NAME_KEYS:
        return False
    tokens = name_key.split()
    if len(tokens) < 2 or len(tokens) > 5:
        return False
    if any(any(char.isdigit() for char in token) for token in tokens):
        return False
    return True


def _title_case_name(name_key: str) -> str:
    return " ".join(token.capitalize() if token not in _PARTICLE_TOKENS else token for token in name_key.split())


def _manual_alias_map() -> tuple[dict[str, str], dict[str, str]]:
    exact: dict[str, str] = {}
    compact: dict[str, str] = {}
    for alias, canonical in _MANUAL_ALIAS_ROWS:
        exact[normalize_name_key(alias)] = canonical
        compact[compact_name_key(alias)] = canonical
        exact[normalize_name_key(canonical)] = canonical
        compact[compact_name_key(canonical)] = canonical
    return exact, compact


_EXACT_MANUAL_ALIASES, _COMPACT_MANUAL_ALIASES = _manual_alias_map()


def resolve_manual_name(name_key: str) -> str | None:
    if not name_key:
        return None
    if name_key in _EXACT_MANUAL_ALIASES:
        return _EXACT_MANUAL_ALIASES[name_key]
    compact = compact_name_key(name_key)
    if compact in _COMPACT_MANUAL_ALIASES:
        return _COMPACT_MANUAL_ALIASES[compact]
    for needle, canonical in _MANUAL_SUBSTRING_RULES:
        if needle in name_key or needle in compact:
            return canonical
    for prefix, canonical in _MANUAL_PREFIX_RULES:
        if name_key.startswith(prefix) or compact.startswith(compact_name_key(prefix)):
            return canonical
    return None


def _best_display_for_name(name_key: str, examples: Counter[str]) -> str:
    manual = resolve_manual_name(name_key)
    if manual:
        return manual
    cleaned_examples = [
        (raw, count)
        for raw, count in examples.most_common()
        if raw and raw.strip() and _display_name_from_raw(raw)
    ]
    for raw, _count in cleaned_examples:
        display = _display_name_from_raw(raw)
        if display:
            # Prefer a human-looking display variant instead of title-casing everything.
            return display
    return _title_case_name(name_key)


def build_candidate_names(contact_catalog: Mapping[str, Mapping[str, object]], *, min_occurrences: int = 5) -> dict[str, _CandidateName]:
    name_counts: Counter[str] = Counter()
    name_examples: dict[str, Counter[str]] = defaultdict(Counter)
    for raw_contact, stat in contact_catalog.items():
        name_key = str(stat.get("normalized_name") or "")
        occurrences = int(stat.get("occurrences") or 0)
        if not name_key or occurrences <= 0:
            continue
        if not _looks_like_person_name(name_key):
            continue
        canonical_display = resolve_manual_name(name_key)
        canonical_key = normalize_name_key(canonical_display) if canonical_display else name_key
        name_counts[canonical_key] += occurrences
        name_examples[canonical_key][raw_contact] += occurrences

    for canonical in {canonical for _alias, canonical in _MANUAL_ALIAS_ROWS}:
        canonical_key = normalize_name_key(canonical)
        name_counts.setdefault(canonical_key, 0)
        name_examples.setdefault(canonical_key, Counter())

    candidates: dict[str, _CandidateName] = {}
    for canonical_key, occurrences in name_counts.items():
        if occurrences < min_occurrences and canonical_key not in _EXACT_MANUAL_ALIASES:
            continue
        display = _best_display_for_name(canonical_key, name_examples[canonical_key])
        candidates[canonical_key] = _CandidateName(key=canonical_key, display=display, occurrences=occurrences)
    return candidates


def _is_prefix_pair(left: str, right: str) -> bool:
    return (left.startswith(right) and len(right) >= 2) or (right.startswith(left) and len(left) >= 2)


def _nickname_compatible(observed: str, canonical: str) -> bool:
    if observed == canonical:
        return True
    if canonical.startswith(observed) and len(observed) >= 2:
        return True
    if observed.startswith(canonical) and len(canonical) >= 2:
        return True
    return canonical in _NICKNAME_PREFIXES.get(observed, ()) or observed in _NICKNAME_PREFIXES.get(canonical, ())


def _score_candidate_name(observed_key: str, candidate: _CandidateName) -> tuple[float, str] | None:
    candidate_key = candidate.key
    if observed_key == candidate_key:
        return (0.97, "exact_full_name")

    observed_compact = observed_key.replace(" ", "")
    candidate_compact = candidate_key.replace(" ", "")
    if observed_compact == candidate_compact:
        return (0.96, "compact_name_match")
    if candidate_compact.startswith(observed_compact) and len(observed_compact) >= max(4, len(candidate_compact) - 5):
        return (0.95, "compact_prefix_match")
    if observed_compact.startswith(candidate_compact) and len(candidate_compact) >= 4:
        return (0.92, "compact_superset_match")

    observed_tokens = observed_key.split()
    candidate_tokens = candidate_key.split()

    if len(candidate_tokens) == len(observed_tokens) + 1 and candidate_tokens[1] in _PARTICLE_TOKENS:
        reduced = [candidate_tokens[0], *candidate_tokens[2:]]
        if reduced == observed_tokens:
            return (0.95, "optional_particle_match")

    if len(observed_tokens) >= 2 and len(candidate_tokens) >= 2:
        observed_first, observed_last = observed_tokens[0], observed_tokens[-1]
        candidate_first, candidate_last = candidate_tokens[0], candidate_tokens[-1]
        first_distance = _levenshtein_distance(observed_first, candidate_first)
        last_distance = _levenshtein_distance(observed_last, candidate_last)
        missing_first_char = observed_first and candidate_first and (
            observed_first == candidate_first[1:] or candidate_first == observed_first[1:]
        )
        if _is_prefix_pair(observed_last, candidate_last) and _nickname_compatible(observed_first, candidate_first):
            return (0.93, "surname_prefix_first_prefix")
        if last_distance <= 1 and (_nickname_compatible(observed_first, candidate_first) or first_distance <= 1 or missing_first_char):
            return (0.92, "small_edit_distance")
        if last_distance == 0 and missing_first_char:
            return (0.91, "missing_first_character")

    return None


def resolve_name_key(name_key: str, candidate_index: CandidateIndex) -> ResolvedContact | None:
    if not name_key:
        return None
    manual = resolve_manual_name(name_key)
    if manual:
        return ResolvedContact(
            canonical_name=manual,
            confidence_bucket="high",
            confidence_score=0.99,
            evidence="manual_name_alias",
            matched_via_email=False,
        )

    candidate = candidate_index.candidates.get(name_key)
    if candidate is not None:
        return ResolvedContact(
            canonical_name=candidate.display,
            confidence_bucket="high",
            confidence_score=0.97,
            evidence="exact_full_name",
            matched_via_email=False,
        )

    best_score = 0.0
    best_candidate: _CandidateName | None = None
    best_reason = ""
    for candidate in candidate_index.lookup_pool(name_key):
        scored = _score_candidate_name(name_key, candidate)
        if scored is None:
            continue
        score, reason = scored
        if score > best_score:
            best_score = score
            best_candidate = candidate
            best_reason = reason

    if best_candidate is None:
        return None

    if best_score >= 0.93:
        bucket = "high"
    elif best_score >= 0.88:
        bucket = "medium"
    else:
        bucket = "low"
    return ResolvedContact(
        canonical_name=best_candidate.display,
        confidence_bucket=bucket,
        confidence_score=round(best_score, 3),
        evidence=best_reason,
        matched_via_email=False,
    )

"""Contact search query matching against loaded participant entity scopes."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Sequence

from rapidfuzz import fuzz

from jmail_utils.core.artifacts import clean_term, dedupe_terms
from jmail_utils.normalize.contacts import canonicalize_email_address, extract_email_address, normalize_name_key
from jmail_utils.search.contacts.models import ContactMatch, SearchScope
from jmail_utils.search.contacts.scopes import build_search_scopes_from_entity_tables
from jmail_utils.search.contacts.source import discover_entity_table_source

logger = logging.getLogger(__name__)


def _scope_canonical_name_key(scope: SearchScope) -> str:
    return normalize_name_key(scope.contact_canonical_name) if scope.contact_canonical_name else ""


def _scope_name_keys(scope: SearchScope) -> set[str]:
    keys = {_scope_canonical_name_key(scope)} if scope.contact_canonical_name else set()
    keys.update(normalize_name_key(term) for term in scope.name_terms if term)
    return {key for key in keys if key}


def _scope_alias_name_keys(scope: SearchScope) -> set[str]:
    keys = _scope_name_keys(scope)
    canonical_key = _scope_canonical_name_key(scope)
    if canonical_key:
        keys.discard(canonical_key)
    return keys


def _scope_email_keys(scope: SearchScope) -> set[str]:
    keys = {scope.address_canonical_email, scope.primary_address_email}
    keys.update(scope.email_terms)
    normalized = {canonicalize_email_address(term) or term for term in keys if term}
    return {key for key in normalized if key}


def _fuzzy_name_matches(scopes: Sequence[SearchScope], query_key: str, *, threshold: float = 0.9) -> list[SearchScope]:
    matches: list[tuple[float, SearchScope]] = []
    for scope in scopes:
        best = max((fuzz.ratio(query_key, key) / 100.0 for key in _scope_name_keys(scope)), default=0.0)
        if best >= threshold:
            matches.append((best, scope))
    matches.sort(key=lambda item: (-item[0], -item[1].total_occurrences, item[1].contact_canonical_name.casefold(), item[1].scope_id))
    return [scope for _, scope in matches]


def _ordered_matches(scopes: Sequence[SearchScope]) -> list[SearchScope]:
    return sorted(
        scopes,
        key=lambda scope: (-scope.total_occurrences, scope.contact_canonical_name.casefold(), scope.scope_type, scope.scope_id),
    )


def _prioritized_scope_search_terms(scope: SearchScope, *, max_terms: int | None) -> tuple[str, ...]:
    ordered = dedupe_terms(
        [
            scope.contact_canonical_name,
            scope.address_canonical_email,
            scope.primary_address_email,
            *scope.name_terms,
            *scope.email_terms,
        ]
    )
    if max_terms is None or max_terms < 0:
        return ordered
    return ordered[:max_terms]

def resolve_contact_matches(
    path_or_dir: str | Path,
    queries: Iterable[str],
    *,
    max_scopes_per_query: int = 8,
) -> tuple[ContactMatch, ...]:
    normalized_queries = tuple(clean_term(str(query)) for query in queries if clean_term(str(query)))
    source = discover_entity_table_source(path_or_dir)
    contact_scopes, address_scopes = build_search_scopes_from_entity_tables(source)
    ordered_contacts = _ordered_matches(tuple(contact_scopes.values()))
    ordered_addresses = _ordered_matches(tuple(address_scopes.values()))
    matches: list[ContactMatch] = []

    for query in normalized_queries:
        extracted_email = extract_email_address(query)
        email_query = canonicalize_email_address(extracted_email) if extracted_email else ""
        query_name_key = normalize_name_key(query)
        selected: list[tuple[str, SearchScope]] = []

        if email_query:
            selected.extend(
                ("address_email_exact", scope)
                for scope in ordered_addresses
                if email_query in _scope_email_keys(scope)
            )
            if not selected:
                selected.extend(
                    ("contact_email_exact", scope)
                    for scope in ordered_contacts
                    if email_query in _scope_email_keys(scope)
                )
        else:
            selected.extend(
                ("contact_canonical_name_exact", scope)
                for scope in ordered_contacts
                if query_name_key and query_name_key == _scope_canonical_name_key(scope)
            )
            if not selected:
                selected.extend(
                    ("address_canonical_name_exact", scope)
                    for scope in ordered_addresses
                    if query_name_key and query_name_key == _scope_canonical_name_key(scope)
                )
            if not selected:
                selected.extend(
                    ("contact_name_exact", scope)
                    for scope in ordered_contacts
                    if query_name_key in _scope_alias_name_keys(scope)
                )
            if not selected:
                selected.extend(
                    ("address_name_exact", scope)
                    for scope in ordered_addresses
                    if query_name_key in _scope_alias_name_keys(scope)
                )
            if not selected:
                selected.extend(("contact_name_fuzzy", scope) for scope in _fuzzy_name_matches(ordered_contacts, query_name_key))
            if not selected:
                selected.extend(("address_name_fuzzy", scope) for scope in _fuzzy_name_matches(ordered_addresses, query_name_key))

        seen_scope_ids: set[tuple[str, str]] = set()
        for matched_via, scope in selected:
            key = (scope.scope_type, scope.scope_id)
            if key in seen_scope_ids:
                continue
            seen_scope_ids.add(key)
            matches.append(
                ContactMatch(
                    query=query,
                    matched_via=matched_via,
                    scope=scope,
                    search_terms=scope.search_terms,
                )
            )
            if len(seen_scope_ids) >= max_scopes_per_query:
                break
    logger.debug("Resolved %d contact matches for %d queries", len(matches), len(normalized_queries))
    return tuple(matches)


def expand_contact_search_terms(
    path_or_dir: str | Path,
    queries: Iterable[str],
    *,
    max_terms_per_match: int | None = 24,
) -> tuple[str, ...]:
    normalized_queries = tuple(clean_term(str(query)) for query in queries if clean_term(str(query)))
    matches = resolve_contact_matches(path_or_dir, normalized_queries)
    expanded: list[str] = list(normalized_queries)
    for match in matches:
        expanded.extend(_prioritized_scope_search_terms(match.scope, max_terms=max_terms_per_match))
    return dedupe_terms(expanded)


__all__ = ["expand_contact_search_terms", "resolve_contact_matches"]

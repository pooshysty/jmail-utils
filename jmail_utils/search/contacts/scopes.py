"""Loading baseline/resolved entity tables into query-time search scopes."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Mapping

from jmail_utils.core.artifacts import dedupe_terms, int_value, pipe_split, string_value
from jmail_utils.normalize.contacts import canonicalize_email_address, extract_email_address, normalize_name_key
from jmail_utils.search.contacts.models import EntityTableSource, SearchScope
from jmail_utils.search.contacts.source import discover_entity_table_source
from jmail_utils.search.contacts.tables import read_entity_table_rows

logger = logging.getLogger(__name__)


def _split_search_terms(*values: str) -> tuple[str, ...]:
    pieces: list[str] = []
    for value in values:
        pieces.extend(pipe_split(value))
    return dedupe_terms(pieces)


def _entity_scope_key(row: Mapping[str, object], *, resolved: bool) -> str:
    if resolved:
        return string_value(row.get("resolved_group_id")) or string_value(row.get("root_group_id")) or string_value(row.get("group_id"))
    return string_value(row.get("group_id"))


def _explicit_override_terms(row: Mapping[str, object]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    raw_contact = string_value(row.get("raw_contact"))
    observed_email = canonicalize_email_address(string_value(row.get("observed_email"))) or ""
    extracted_email = canonicalize_email_address(extract_email_address(raw_contact)) or ""

    raw_name_key = normalize_name_key(raw_contact) if raw_contact else ""
    canonical_name_keys = {
        normalize_name_key(string_value(row.get("canonical_name"))),
        normalize_name_key(string_value(row.get("effective_group_canonical_name"))),
        normalize_name_key(string_value(row.get("resolved_canonical_name"))),
    }
    canonical_name_keys.discard("")

    plain_email_literal = bool(extracted_email) and raw_contact.casefold() in {
        extracted_email.casefold(),
        f"<{extracted_email}>".casefold(),
    }
    keep_raw_name_term = bool(raw_contact) and (
        (not extracted_email and not observed_email)
        or (raw_name_key and raw_name_key not in canonical_name_keys and not plain_email_literal)
    )

    name_terms = dedupe_terms((raw_contact,)) if keep_raw_name_term else ()
    email_terms = dedupe_terms(term for term in (observed_email, extracted_email) if term)
    if not name_terms and not email_terms and raw_contact:
        name_terms = (raw_contact,)
    return name_terms, email_terms


def build_search_scopes_from_entity_tables(source: EntityTableSource) -> tuple[dict[str, SearchScope], dict[str, SearchScope]]:
    logger.info(
        "Loading contact search scopes from %s entity tables: mapping=%s summary=%s",
        source.label,
        source.mapping_table,
        source.summary_table,
    )
    summary_rows = read_entity_table_rows(source.summary_table)
    mapping_rows = read_entity_table_rows(source.mapping_table)

    contact_name_terms_by_scope: dict[str, list[str]] = {}
    contact_email_terms_by_scope: dict[str, list[str]] = {}
    address_name_terms_by_scope: dict[str, list[str]] = {}
    address_email_terms_by_scope: dict[str, list[str]] = {}
    preferred_contact_name_terms_by_scope: dict[str, list[str]] = {}
    preferred_contact_email_terms_by_scope: dict[str, list[str]] = {}
    preferred_address_name_terms_by_scope: dict[str, list[str]] = {}
    preferred_address_email_terms_by_scope: dict[str, list[str]] = {}
    address_total_occurrences: dict[str, int] = {}
    summaries: dict[str, dict[str, str]] = {}
    primary_email_by_scope: dict[str, str] = {}

    for row in summary_rows:
        scope_id = string_value(row.get("entity_id")) if source.resolved else string_value(row.get("group_id"))
        if not scope_id:
            continue
        summaries[scope_id] = dict(row)
        contact_name_terms_by_scope.setdefault(scope_id, []).extend(
            _split_search_terms(
                string_value(row.get("canonical_name")),
                string_value(row.get("group_examples")),
                string_value(row.get("source_canonical_names")),
            )
        )
        canonical_email = canonicalize_email_address(string_value(row.get("canonical_email"))) or ""
        if canonical_email:
            contact_email_terms_by_scope.setdefault(scope_id, []).append(canonical_email)
            primary_email_by_scope[scope_id] = canonical_email
        else:
            primary_email_by_scope.setdefault(scope_id, "")

    for row in mapping_rows:
        if source.resolved and string_value(row.get("is_active")).casefold() in {"no", "false", "0", "inactive"}:
            continue
        scope_id = _entity_scope_key(row, resolved=source.resolved)
        if not scope_id or scope_id not in summaries:
            continue
        summary_row = summaries[scope_id]
        row_name_terms = _split_search_terms(
            string_value(row.get("canonical_name")),
            string_value(row.get("effective_group_canonical_name")),
            string_value(row.get("resolved_canonical_name")),
            string_value(row.get("display_name")),
            string_value(row.get("group_examples")),
        )
        contact_name_terms_by_scope.setdefault(scope_id, []).extend(row_name_terms)
        row_email_terms = [
            canonicalize_email_address(string_value(row.get("canonical_email"))) or "",
            canonicalize_email_address(string_value(row.get("effective_group_canonical_email"))) or "",
            canonicalize_email_address(string_value(row.get("resolved_canonical_email"))) or "",
            canonicalize_email_address(string_value(row.get("observed_email"))) or "",
            extract_email_address(string_value(row.get("raw_contact"))) or "",
        ]
        contact_email_terms_by_scope.setdefault(scope_id, []).extend(term for term in row_email_terms if term)

        variant_decision = string_value(row.get("variant_decision")).casefold()
        has_explicit_variant_override = bool(variant_decision) and variant_decision != "reject_alias"
        if has_explicit_variant_override:
            override_name_terms, override_email_terms = _explicit_override_terms(row)
            preferred_contact_name_terms_by_scope.setdefault(scope_id, []).extend((*override_name_terms, *override_email_terms))
            preferred_contact_email_terms_by_scope.setdefault(scope_id, []).extend(override_email_terms)

        address_email = (
            canonicalize_email_address(string_value(row.get("observed_email")))
            or extract_email_address(string_value(row.get("raw_contact")))
            or canonicalize_email_address(string_value(row.get("canonical_email")))
            or ""
        )
        if not address_email:
            continue
        address_id = f"{scope_id}:{address_email}"
        address_total_occurrences[address_id] = address_total_occurrences.get(address_id, 0) + max(1, int_value(row.get("occurrences")))
        address_name_terms = _split_search_terms(
            string_value(summary_row.get("canonical_name")),
            string_value(row.get("canonical_name")),
            string_value(row.get("effective_group_canonical_name")),
            string_value(row.get("resolved_canonical_name")),
            string_value(row.get("display_name")),
            string_value(row.get("group_examples")),
        )
        address_name_terms_by_scope.setdefault(address_id, []).extend(address_name_terms)
        address_email_terms = [
            address_email,
            canonicalize_email_address(string_value(row.get("observed_email"))) or "",
            extract_email_address(string_value(row.get("raw_contact"))) or "",
        ]
        address_email_terms_by_scope.setdefault(address_id, []).extend(
            term for term in address_email_terms if term
        )
        if has_explicit_variant_override:
            override_name_terms, override_email_terms = _explicit_override_terms(row)
            preferred_address_name_terms_by_scope.setdefault(address_id, []).extend((*override_name_terms, *override_email_terms))
            preferred_address_email_terms_by_scope.setdefault(address_id, []).extend(override_email_terms)

    contact_scopes: dict[str, SearchScope] = {}
    for scope_id, row in summaries.items():
        canonical_name = string_value(row.get("canonical_name")) or "unknown"
        canonical_email = canonicalize_email_address(string_value(row.get("canonical_email"))) or ""
        total_occurrences = int_value(
            row.get("group_total_occurrences")
            or row.get("active_row_count")
            or row.get("total_occurrences")
        )
        name_terms = dedupe_terms(
            [
                *preferred_contact_name_terms_by_scope.get(scope_id, []),
                *contact_name_terms_by_scope.get(scope_id, []),
            ]
        )
        email_terms = tuple(
            canonicalize_email_address(term) or term
            for term in dedupe_terms(
                [
                    *preferred_contact_email_terms_by_scope.get(scope_id, []),
                    *contact_email_terms_by_scope.get(scope_id, []),
                ]
            )
        )
        contact_scopes[scope_id] = SearchScope(
            scope_type="contact",
            contact_id=scope_id,
            contact_canonical_name=canonical_name,
            address_id="",
            address_canonical_email=canonical_email,
            primary_address_email=canonical_email,
            total_occurrences=total_occurrences,
            name_terms=name_terms,
            email_terms=email_terms,
        )

    address_scopes: dict[str, SearchScope] = {}
    for address_id, total_occurrences in address_total_occurrences.items():
        scope_id, _separator, address_email = address_id.partition(":")
        summary_row = summaries.get(scope_id, {})
        canonical_name = string_value(summary_row.get("canonical_name")) or "unknown"
        primary_email = primary_email_by_scope.get(scope_id, "")
        name_terms = dedupe_terms(
            [
                *preferred_address_name_terms_by_scope.get(address_id, []),
                *(address_name_terms_by_scope.get(address_id, []) or (canonical_name,)),
            ]
        )
        email_terms = tuple(
            canonicalize_email_address(term) or term
            for term in dedupe_terms(
                [
                    *preferred_address_email_terms_by_scope.get(address_id, []),
                    *(address_email_terms_by_scope.get(address_id, []) or (address_email,)),
                ]
            )
        )
        address_scopes[address_id] = SearchScope(
            scope_type="address",
            contact_id=scope_id,
            contact_canonical_name=canonical_name,
            address_id=address_id,
            address_canonical_email=address_email,
            primary_address_email=primary_email,
            total_occurrences=total_occurrences,
            name_terms=name_terms,
            email_terms=email_terms,
        )

    for scope_id, contact_scope in contact_scopes.items():
        canonical_email = contact_scope.address_canonical_email
        if not canonical_email:
            continue
        address_id = f"{scope_id}:{canonical_email}"
        if address_id in address_scopes:
            continue
        logger.debug(
            "Synthesizing canonical address scope %s from summary rows because no mapping rows carried that email",
            address_id,
        )
        address_scopes[address_id] = SearchScope(
            scope_type="address",
            contact_id=scope_id,
            contact_canonical_name=contact_scope.contact_canonical_name,
            address_id=address_id,
            address_canonical_email=canonical_email,
            primary_address_email=contact_scope.primary_address_email,
            total_occurrences=contact_scope.total_occurrences,
            name_terms=contact_scope.name_terms,
            email_terms=(canonical_email,),
        )

    logger.debug(
        "Loaded %d contact scopes and %d address scopes from %s entity tables in %s",
        len(contact_scopes),
        len(address_scopes),
        source.label,
        source.directory,
    )
    return contact_scopes, address_scopes


def load_contact_search_scopes(path_or_dir: str | Path) -> tuple[SearchScope, ...]:
    source = discover_entity_table_source(path_or_dir)
    contact_scopes, address_scopes = build_search_scopes_from_entity_tables(source)
    scopes = [*contact_scopes.values(), *address_scopes.values()]
    scopes.sort(key=lambda scope: (-scope.total_occurrences, scope.contact_canonical_name.casefold(), scope.scope_id))
    return tuple(scopes)


__all__ = ["build_search_scopes_from_entity_tables", "load_contact_search_scopes"]

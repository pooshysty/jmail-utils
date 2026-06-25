"""Participant entity table loading and contact query resolution."""

from __future__ import annotations

from jmail_utils.core.artifacts import (
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
)
from jmail_utils.search.contacts.matching import expand_contact_search_terms, resolve_contact_matches
from jmail_utils.search.contacts.models import ContactMatch, EntityTableSource, SearchScope
from jmail_utils.search.contacts.scopes import load_contact_search_scopes
from jmail_utils.search.contacts.source import discover_entity_table_source

__all__ = [
    "ENTITY_GROUP_MAPPING_BASENAME",
    "ENTITY_GROUP_RESOLVED_MAPPING_BASENAME",
    "ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME",
    "ENTITY_GROUP_SUMMARY_BASENAME",
    "ContactMatch",
    "EntityTableSource",
    "SearchScope",
    "discover_entity_table_source",
    "expand_contact_search_terms",
    "load_contact_search_scopes",
    "resolve_contact_matches",
]

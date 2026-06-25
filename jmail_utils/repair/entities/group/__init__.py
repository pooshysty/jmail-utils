"""Public façade for participant entity grouping from corpus contacts."""

from __future__ import annotations

from jmail_utils.repair.entities.group.contacts import build_contact_catalog, iter_parquet_contacts, parse_contact
from jmail_utils.repair.entities.group.models import CandidateIndex, EmailRegistryEntry, ParsedContact, ResolvedContact
from jmail_utils.repair.entities.group.names import build_candidate_names, resolve_name_key
from jmail_utils.repair.entities.group.registry import build_email_registry, resolve_contact
from jmail_utils.repair.entities.group.review import (
    build_name_anchor_queue,
    build_name_variant_review_queue,
    export_name_review_queues,
)
from jmail_utils.repair.entities.group.tables import build_entity_tables, export_entity_tables, write_entity_tables

__all__ = [
    "CandidateIndex",
    "EmailRegistryEntry",
    "ParsedContact",
    "ResolvedContact",
    "build_candidate_names",
    "build_contact_catalog",
    "build_email_registry",
    "build_entity_tables",
    "build_name_anchor_queue",
    "build_name_variant_review_queue",
    "export_entity_tables",
    "export_name_review_queues",
    "iter_parquet_contacts",
    "parse_contact",
    "resolve_contact",
    "resolve_name_key",
    "write_entity_tables",
]

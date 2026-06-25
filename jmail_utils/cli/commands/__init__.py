"""Command callback package for the Jmail CLI.

The package re-exports command handlers and constants used by the argparse
parser while keeping each command family in a smaller sibling module. It is the
import boundary for CLI wiring only; domain behavior remains in alias, corpus,
cluster, parity, render, and audit packages.
"""

from __future__ import annotations

from jmail_utils.core.artifacts import (
    DEFAULT_ENTITY_GROUP_PREFIX,
    DEFAULT_ENTITY_OVERRIDES_DIR,
    DEFAULT_LINKED_DOCUMENT_CLUSTERS,
    DEFAULT_MAPS_DIR,
    DEFAULT_PARQUET,
    DEFAULT_SEARCH_PARITY_FIXTURE,
    DEFAULT_SEARCH_PARITY_LINKED_DOCUMENT_CLUSTERS,
    DEFAULT_SEARCH_PARITY_MAPS_DIR,
    DEFAULT_SEARCH_PARITY_REFERENCE,
)
from jmail_utils.cli.commands.audit import (
    _cmd_audit_blocking,
    _cmd_audit_cluster_review_queue,
    _cmd_audit_entity_emails,
    _cmd_audit_nested_messages,
    _cmd_audit_source_summary,
    _cmd_audit_split_review_queue,
)
from jmail_utils.cli.commands.build import (
    _cmd_build_linked_document_clusters,
    _cmd_build_maps,
    _cmd_build_participant_entities,
    _cmd_build_participant_review_queues,
    _cmd_build_resolved_participant_entities,
)
from jmail_utils.cli.commands.common import LOG_LEVELS, _add_corpus_argument, _maps_dir_path, configure_logging, logger
from jmail_utils.cli.commands.contacts import _cmd_resolve_contact
from jmail_utils.cli.commands.document import _cmd_document
from jmail_utils.cli.commands.parity import _cmd_parity_maps, _cmd_parity_overrides, _cmd_parity_search
from jmail_utils.cli.commands.review import (
    DEFAULT_REVIEW_DECISIONS_PATH,
    _cmd_review_build_queue,
    _cmd_review_decide,
    _cmd_review_serve,
    _cmd_review_serve_entities,
    _cmd_review_summary,
)
from jmail_utils.cli.commands.schema import _cmd_schema
from jmail_utils.cli.commands.search import _cmd_search

__all__ = [
    "DEFAULT_ENTITY_GROUP_PREFIX",
    "DEFAULT_ENTITY_OVERRIDES_DIR",
    "DEFAULT_LINKED_DOCUMENT_CLUSTERS",
    "DEFAULT_MAPS_DIR",
    "DEFAULT_PARQUET",
    "DEFAULT_REVIEW_DECISIONS_PATH",
    "DEFAULT_SEARCH_PARITY_FIXTURE",
    "DEFAULT_SEARCH_PARITY_LINKED_DOCUMENT_CLUSTERS",
    "DEFAULT_SEARCH_PARITY_MAPS_DIR",
    "DEFAULT_SEARCH_PARITY_REFERENCE",
    "LOG_LEVELS",
    "_add_corpus_argument",
    "_cmd_audit_blocking",
    "_cmd_audit_cluster_review_queue",
    "_cmd_audit_entity_emails",
    "_cmd_audit_nested_messages",
    "_cmd_audit_source_summary",
    "_cmd_audit_split_review_queue",
    "_cmd_build_linked_document_clusters",
    "_cmd_build_maps",
    "_cmd_build_participant_entities",
    "_cmd_build_participant_review_queues",
    "_cmd_build_resolved_participant_entities",
    "_cmd_document",
    "_cmd_parity_maps",
    "_cmd_parity_overrides",
    "_cmd_parity_search",
    "_cmd_review_build_queue",
    "_cmd_review_decide",
    "_cmd_review_serve",
    "_cmd_review_serve_entities",
    "_cmd_review_summary",
    "_cmd_resolve_contact",
    "_cmd_schema",
    "_cmd_search",
    "_maps_dir_path",
    "configure_logging",
    "logger",
]

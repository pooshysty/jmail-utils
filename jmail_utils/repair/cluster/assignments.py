"""Cluster-assignment flattening for runtime linked-cluster maps.

This module owns the current conversion from streamed cluster assignment
rows into linked-document runtime rows. It consumes assignment
artifacts produced by the clustering and recovery pipelines, collapses fragment ids
through ``source_doc_id`` when present, and returns deterministic lookup rows for
runtime expansion. It does not read parquet data or decide cluster membership.
"""

from __future__ import annotations

from collections import defaultdict
import logging
from pathlib import Path

from jmail_utils.core.artifacts import pipe_join as _pipe_join, string_value as _string
from jmail_utils.repair.cluster.artifacts import CLUSTER_ASSIGNMENTS_BASENAME, read_cluster_assignment_rows

logger = logging.getLogger(__name__)


def build_linked_document_cluster_rows_from_cluster_assignments(
    path_or_dir: str | Path,
) -> list[dict[str, object]]:
    """Flatten cluster assignment rows into linked-document lookup rows."""

    source = Path(path_or_dir).expanduser().resolve()
    rows = read_cluster_assignment_rows(source)

    normalized_member_ids_by_cluster: dict[str, set[str]] = defaultdict(set)
    lookup_keys_by_cluster: dict[str, set[str]] = defaultdict(set)
    fragment_row_count = 0
    for row in rows:
        cluster_id = _string(row.get("cluster_id"))
        raw_doc_id = _string(row.get("doc_id"))
        source_doc_id = _string(row.get("source_doc_id"))
        if not cluster_id:
            continue
        normalized_doc_id = source_doc_id or raw_doc_id
        if not normalized_doc_id:
            continue
        normalized_member_ids_by_cluster[cluster_id].add(normalized_doc_id)
        if raw_doc_id:
            lookup_keys_by_cluster[cluster_id].add(raw_doc_id)
        lookup_keys_by_cluster[cluster_id].add(normalized_doc_id)
        if source_doc_id and raw_doc_id and source_doc_id != raw_doc_id:
            fragment_row_count += 1

    flattened: list[dict[str, object]] = []
    for cluster_id, linked_members in normalized_member_ids_by_cluster.items():
        ordered_linked_members = tuple(sorted(linked_members))
        if len(ordered_linked_members) <= 1:
            continue
        linked_doc_ids = _pipe_join(ordered_linked_members)
        doc_count = len(ordered_linked_members)
        for doc_id in sorted(lookup_keys_by_cluster[cluster_id]):
            flattened.append(
                {
                    "cluster_id": cluster_id,
                    "doc_id": doc_id,
                    "linked_doc_ids": linked_doc_ids,
                    "doc_count": doc_count,
                }
            )

    flattened.sort(key=lambda row: (str(row["cluster_id"]), str(row["doc_id"])))
    logger.info(
        "flattened cluster assignments from %s into %d linked-document rows (%d fragment rows collapsed)",
        source,
        len(flattened),
        fragment_row_count,
    )
    return flattened


__all__ = [
    "CLUSTER_ASSIGNMENTS_BASENAME",
    "build_linked_document_cluster_rows_from_cluster_assignments",
]

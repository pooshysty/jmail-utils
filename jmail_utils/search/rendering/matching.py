"""Rendering of matched search documents.

This module owns full-document dump generation for search results, including optional linked-cluster expansion. It consumes row-search and document services, a SearchQuery, and runtime maps. It does not define search SQL."""

from __future__ import annotations

from typing import Sequence

from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.search.clusters import (
    expand_doc_ids_with_linked_document_clusters,
    linked_document_cluster_doc_ids_by_doc_id,
)
from jmail_utils.search.models import SearchQuery
from jmail_utils.search.rendering.constants import DEFAULT_MATCH_COLUMNS
from jmail_utils.search.rendering.document import render_document
from jmail_utils.search.rendering.utils import _matching_results_by_doc


def dump_matching_documents(
    row_search: CorpusRowSearch,
    documents: CorpusDocuments,
    query: SearchQuery,
    *,
    include_columns: Sequence[str] = DEFAULT_MATCH_COLUMNS,
    include_document_metadata: bool = True,
    include_message_metadata: bool = True,
    linked_clusters_path: str | None = None,
    include_linked_clusters: bool = False,
) -> str:
    _, matches_by_doc = _matching_results_by_doc(row_search, query, include_columns=include_columns)
    if not matches_by_doc:
        return ""

    ordered_match_doc_ids = sorted(
        matches_by_doc,
        key=lambda doc_id: (
            matches_by_doc[doc_id][0].sent_at.isoformat() if matches_by_doc[doc_id][0].sent_at else "",
            doc_id,
        ),
    )
    linked_cluster_index = linked_document_cluster_doc_ids_by_doc_id(linked_clusters_path) if include_linked_clusters else {}
    ordered_doc_ids = (
        expand_doc_ids_with_linked_document_clusters(ordered_match_doc_ids, linked_clusters_path)
        if include_linked_clusters
        else ordered_match_doc_ids
    )
    fetched_documents = {document.doc_id: document for document in documents.fetch_documents(ordered_doc_ids)}

    chunks: list[str] = []
    for doc_id in ordered_doc_ids:
        document = fetched_documents.get(doc_id)
        if document is None:
            continue
        linked_cluster_doc_ids = linked_cluster_index.get(doc_id, ()) if include_linked_clusters else ()
        chunks.append(
            render_document(
                document,
                matching_rows=matches_by_doc.get(doc_id, ()),
                include_document_metadata=include_document_metadata,
                include_message_metadata=include_message_metadata,
                linked_cluster_doc_ids=linked_cluster_doc_ids,
            ).rstrip()
        )
    return "\n\n".join(chunks).rstrip() + ("\n" if chunks else "")

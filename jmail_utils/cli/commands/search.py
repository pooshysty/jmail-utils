"""Search and dump CLI command handlers.

This module owns ``jmail search`` behavior: query construction, contact-term
expansion, optional linked-cluster expansion for text dumps, CSV export, and
terminal rendering of row matches. It consumes a parquet corpus plus optional
runtime maps and writes only the requested search outputs. It deliberately does
not register argparse options or build the whole default map set except through
explicit bootstrap helpers requested by CLI flags.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.search.contacts import expand_contact_search_terms
from jmail_utils.search.query import search_corpus
from jmail_utils.search.models import SearchQuery
from jmail_utils.normalize.datetime import parse_datetime
from jmail_utils.search.rendering.constants import DEFAULT_MATCH_COLUMNS
from jmail_utils.search.rendering.matching import dump_matching_documents
from jmail_utils.cli.commands.common import (
    _entity_tables_dir,
    _existing_entity_tables_for_query,
    _existing_linked_document_clusters_for_query,
    _linked_document_clusters_path,
    _load_corpus_connection,
    _write_rows_csv,
)


def _build_search_query(args: argparse.Namespace) -> SearchQuery:
    contact_queries = tuple(term for term in (args.contact or []) if str(term).strip())
    entity_tables = _existing_entity_tables_for_query(args, required=bool(contact_queries))
    contact_terms = (
        expand_contact_search_terms(
            entity_tables,
            contact_queries,
            max_terms_per_match=args.max_contact_terms_per_match,
        )
        if entity_tables and contact_queries
        else contact_queries
    )
    participant_terms = tuple(term for term in (args.participant or []) if str(term).strip())
    return SearchQuery(
        start=parse_datetime(args.start),
        end=parse_datetime(args.end),
        any_terms=tuple(args.any_terms or ()),
        all_terms=tuple(args.all_terms or ()),
        contact_terms=contact_terms,
        participant_terms=participant_terms,
        search_in=tuple(args.search_in or ("all",)),
        limit=args.limit,
        order=args.order,
        case_sensitive=args.case_sensitive,
    )


def _cmd_search(args: argparse.Namespace) -> int:
    if args.include_linked_clusters and not args.dump:
        raise ValueError("--include-linked-clusters only applies when --dump is also set")
    if args.include_linked_clusters:
        _existing_linked_document_clusters_for_query(args, required=True)

    connection = _load_corpus_connection(args)
    try:
        row_search = CorpusRowSearch(connection)
        documents = CorpusDocuments(connection)
        query = _build_search_query(args)
        include_columns = list(args.include_columns or ())
        results = search_corpus(row_search, query, include_columns=include_columns)
        dump_columns = tuple(dict.fromkeys([*DEFAULT_MATCH_COLUMNS, *include_columns]))

        if args.export_csv:
            output = _write_rows_csv(results, args.export_csv, include_columns)
            print(f"rows_csv: {output}")

        if args.dump:
            text = dump_matching_documents(
                row_search,
                documents,
                query,
                include_columns=dump_columns,
                include_document_metadata=not args.no_document_metadata,
                include_message_metadata=not args.no_message_metadata,
                linked_clusters_path=(str(_linked_document_clusters_path(args)) if args.include_linked_clusters else None),
                include_linked_clusters=args.include_linked_clusters,
            )
            output = Path(args.dump).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text, encoding="utf-8")
            print(f"dump_txt: {output}")

        if not args.export_csv and not args.dump:
            for result in results:
                sent_at = str(result.sent_at) if result.sent_at else ""
                print(f"{sent_at} | {result.row_id} | {result.doc_id} | {result.subject or ''} | {result.sender or ''}")
                print(f"  {result.snippet}")
                for column in include_columns:
                    print(f"  {column}: {result.extra_columns.get(column, '')}")
                print()
        print(f"matches: {len(results)}")
        return 0
    finally:
        connection.close()

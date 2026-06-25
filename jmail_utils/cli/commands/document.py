"""Single-document rendering CLI command.

This module owns the ``jmail document`` handler. It consumes one doc_id and a
parquet-backed corpus, renders that document with the configured metadata
visibility, and prints the result. It does not perform search expansion or
write generated maps.
"""

from __future__ import annotations

import argparse
import sys

from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.search.rendering.document import render_document
from jmail_utils.cli.commands.common import _load_corpus_connection


def _cmd_document(args: argparse.Namespace) -> int:
    connection = _load_corpus_connection(args)
    try:
        document = CorpusDocuments(connection).get_document(args.doc_id)
        if document is None:
            print("Document not found", file=sys.stderr)
            return 1
        print(
            render_document(
                document,
                include_document_metadata=not args.no_document_metadata,
                include_message_metadata=not args.no_message_metadata,
            ),
            end="",
        )
        return 0
    finally:
        connection.close()

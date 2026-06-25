from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

duckdb = pytest.importorskip("duckdb")

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.corpus.provenance import classify_document_source
from jmail_utils.search.query import search_corpus
from jmail_utils.search.models import SearchQuery


@contextmanager
def _corpus_services(parquet_path: Path) -> Iterator[tuple[CorpusDocuments, CorpusRowSearch]]:
    connection = CorpusConnection(parquet_path)
    try:
        yield CorpusDocuments(connection), CorpusRowSearch(connection)
    finally:
        connection.close()



def _write_parquet(path: Path) -> None:
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-yahoo', 'shared-doc', 0, 'Cecilia Steen <cecilia.steen@gmail.com>', 'update', '[]', '[]', '[]', '2008-01-12T10:55:16.000Z', 'Hallo JE!', '', 0, 'jeeproject@yahoo.com', 'yahoo_2', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-ehud', 'shared-doc', 0, 'Ehud Barak <ehbarak1@gmail.com>', 'Re: Update', '[]', '[]', '[]', '2013-07-22T14:28:52.000Z', 'Some unrelated message', '', 0, 'ehbarak1@gmail.com', 'ehud_ddos_dropsite_1', NULL, FALSE, 8, FALSE, '')
            ) AS t(
                id,
                doc_id,
                message_index,
                sender,
                subject,
                to_recipients,
                cc_recipients,
                bcc_recipients,
                sent_at,
                content_markdown,
                content_html,
                attachments,
                account_email,
                email_drop_id,
                folder_path,
                is_promotional,
                release_batch,
                epstein_is_sender,
                all_participants
            )
        ) TO '{path_sql}' (FORMAT 'parquet')
        """
    )



def test_fetch_documents_surfaces_mixed_provenance_metadata(tmp_path: Path) -> None:
    parquet_path = tmp_path / 'mixed.parquet'
    _write_parquet(parquet_path)

    with _corpus_services(parquet_path) as (documents, _row_search):
        document = documents.get_document('shared-doc')

    assert document is not None
    assert document.metadata['document_source_key'] == 'mixed_provenance'
    assert document.metadata['row_source_keys'] == (
        'ehud_barak_reconstructed_leak',
        'jeeproject_yahoo_leak',
    )
    assert document.metadata['account_email'] is None
    assert document.metadata['account_emails'] == (
        'ehbarak1@gmail.com',
        'jeeproject@yahoo.com',
    )
    assert document.metadata['email_drop_id'] is None
    assert document.metadata['email_drop_ids'] == (
        'ehud_ddos_dropsite_1',
        'yahoo_2',
    )
    assert document.metadata['release_batch'] is None
    assert document.metadata['release_batches'] == (1, 8)
    assert classify_document_source(document).source_key == 'mixed_provenance'



def _write_body_precedence_parquet(path: Path) -> None:
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-md', 'doc-markdown', 0, 'Alice <alice@example.com>', 'alpha', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'plain markdown body', '<p>html only marker</p>', '[]', 'alice@example.com', 'original', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-html', 'doc-html', 0, 'Bob <bob@example.com>', 'beta', '[]', '[]', '[]', '2015-01-02T00:00:00.000Z', NULL, '<p>html fallback body</p>', '[]', 'bob@example.com', 'original', 'Inbox', FALSE, 1, FALSE, '')
            ) AS t(
                id,
                doc_id,
                message_index,
                sender,
                subject,
                to_recipients,
                cc_recipients,
                bcc_recipients,
                sent_at,
                content_markdown,
                content_html,
                attachments,
                account_email,
                email_drop_id,
                folder_path,
                is_promotional,
                release_batch,
                epstein_is_sender,
                all_participants
            )
        ) TO '{path_sql}' (FORMAT 'parquet')
        """
    )



def test_fetch_documents_prefers_markdown_body_over_html_when_both_are_present(tmp_path: Path) -> None:
    parquet_path = tmp_path / 'body-precedence.parquet'
    _write_body_precedence_parquet(parquet_path)

    with _corpus_services(parquet_path) as (documents, _row_search):
        fetched = {document.doc_id: document for document in documents.fetch_documents(['doc-markdown', 'doc-html'])}

    assert fetched['doc-markdown'].messages[0].body == 'plain markdown body'
    assert fetched['doc-html'].messages[0].body == '<p>html fallback body</p>'



def test_search_body_uses_legacy_markdown_first_semantics(tmp_path: Path) -> None:
    parquet_path = tmp_path / 'body-search.parquet'
    _write_body_precedence_parquet(parquet_path)

    with _corpus_services(parquet_path) as (_documents, row_search):
        markdown_hits = search_corpus(row_search, SearchQuery(any_terms=('plain markdown body',), search_in=('body',)))
        assert [result.doc_id for result in markdown_hits] == ['doc-markdown']

        html_marker_hits = search_corpus(row_search, SearchQuery(any_terms=('html only marker',), search_in=('body',)))
        assert html_marker_hits == []

        html_fallback_hits = search_corpus(row_search, SearchQuery(any_terms=('html fallback body',), search_in=('body',)))
        assert [result.doc_id for result in html_fallback_hits] == ['doc-html']


def _write_participant_search_parquet(path: Path) -> None:
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-eb', 'doc-eb', 0, 'e b <ehbarak1@gmail.com>', 'alias row', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'body', '', '[]', 'ehbarak1@gmail.com', 'original', 'Inbox', FALSE, 1, FALSE, ' e b <ehbarak1@gmail.com> [] [] [] '),
                    ('row-fp', 'doc-fp', 0, 'Bonnie Benedek <bonnie@example.com>', 'false positive bait', '["Jean-Marie B. <jb@example.com>"]', '[]', '[]', '2015-01-02T00:00:00.000Z', 'body', '', '[]', 'bonnie@example.com', 'original', 'Inbox', FALSE, 1, FALSE, ' bonnie benedek <bonnie@example.com> ["Jean-Marie B. <jb@example.com>"] [] [] '),
                    ('row-gmax', 'doc-gmax', 0, 'G Max', 'normalized variant', '[]', '[]', '[]', '2015-01-03T00:00:00.000Z', 'body', '', '[]', 'gmax1@mindspring.com', 'original', 'Inbox', FALSE, 1, FALSE, ' g max [] [] [] ')
            ) AS t(
                id,
                doc_id,
                message_index,
                sender,
                subject,
                to_recipients,
                cc_recipients,
                bcc_recipients,
                sent_at,
                content_markdown,
                content_html,
                attachments,
                account_email,
                email_drop_id,
                folder_path,
                is_promotional,
                release_batch,
                epstein_is_sender,
                all_participants
            )
        ) TO '{path_sql}' (FORMAT 'parquet')
        """
    )


def test_search_participant_terms_use_exact_normalized_matching_not_raw_substrings(tmp_path: Path) -> None:
    parquet_path = tmp_path / 'participant-search.parquet'
    _write_participant_search_parquet(parquet_path)

    with _corpus_services(parquet_path) as (_documents, row_search):
        results = search_corpus(row_search, SearchQuery(participant_terms=('e b',), search_in=('participants',)))

    assert [result.doc_id for result in results] == ['doc-eb']


def test_search_participant_terms_match_normalized_participant_variants_exactly(tmp_path: Path) -> None:
    parquet_path = tmp_path / 'participant-search.parquet'
    _write_participant_search_parquet(parquet_path)

    with _corpus_services(parquet_path) as (_documents, row_search):
        results = search_corpus(row_search, SearchQuery(participant_terms=('G. Max',), search_in=('participants',)))

    assert [result.doc_id for result in results] == ['doc-gmax']

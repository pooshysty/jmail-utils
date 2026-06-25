from __future__ import annotations

from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.search.models import SearchQuery
from jmail_utils.search.query import search_corpus


def _write_tied_timestamp_parquet(path: Path) -> None:
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-c', 'doc-b', 2, 'Sender C', 'tie subject', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'tie body c', '', 0, '', '', '', FALSE, 1, FALSE, ''),
                    ('row-a', 'doc-a', 1, 'Sender A', 'tie subject', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'tie body a', '', 0, '', '', '', FALSE, 1, FALSE, ''),
                    ('row-b', 'doc-a', 0, 'Sender B', 'tie subject', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'tie body b', '', 0, '', '', '', FALSE, 1, FALSE, '')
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


def test_search_order_has_stable_tie_breakers_for_equal_timestamps(tmp_path: Path) -> None:
    parquet_path = tmp_path / "tied.parquet"
    _write_tied_timestamp_parquet(parquet_path)

    connection = CorpusConnection(parquet_path)
    try:
        row_search = CorpusRowSearch(connection)
        results = search_corpus(
            row_search,
            SearchQuery(any_terms=("tie",), search_in=("body",), limit=10),
        )
    finally:
        connection.close()

    assert [result.row_id for result in results] == ["row-b", "row-a", "row-c"]

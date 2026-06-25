"""Document summaries, corpus counts, doc-id lookup, and participant row streaming."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.provenance import source_key_case_sql


@dataclass(frozen=True)
class CorpusDocumentSummaryRow:
    """Raw document summary values used by corpus-side diagnostics."""

    doc_id: str
    min_sent_at: object | None
    max_sent_at: object | None
    subjects: tuple[Any, ...]
    senders: tuple[Any, ...]
    participant_values: tuple[Any, ...]
    account_email: Any | None
    is_promotional: Any | None
    message_count: int
    distinct_day_count: int


class CorpusSummaries:
    """Run aggregate and streaming queries that do not hydrate full documents."""

    def __init__(self, connection: CorpusConnection) -> None:
        self._connection = connection

    def fetch_document_summary_rows(self) -> list[CorpusDocumentSummaryRow]:
        """Fetch raw document-level summary rows for corpus diagnostics."""

        account_sql = "account_email" if self._connection.has_column("account_email") else "NULL"
        promo_sql = "is_promotional" if self._connection.has_column("is_promotional") else "NULL"
        query = f"""
        SELECT
            cast(doc_id AS VARCHAR) AS doc_id,
            min({self._connection.sent_ts_expression()}) AS min_sent_at,
            max({self._connection.sent_ts_expression()}) AS max_sent_at,
            list(DISTINCT subject) AS subjects,
            list(DISTINCT sender) AS senders,
            list(DISTINCT {self._connection.sql_value('all_participants')}) AS participant_values,
            any_value({account_sql}) AS account_email,
            any_value({promo_sql}) AS is_promotional,
            count(*) AS message_count,
            count(DISTINCT date({self._connection.sent_ts_expression()})) AS distinct_day_count
        FROM {self._connection.relation_sql}
        GROUP BY doc_id
        """
        rows = self._connection.connection.execute(query).fetchall()
        return [
            CorpusDocumentSummaryRow(
                doc_id=str(doc_id),
                min_sent_at=min_sent_at,
                max_sent_at=max_sent_at,
                subjects=tuple(subjects or ()),
                senders=tuple(senders or ()),
                participant_values=tuple(participant_values or ()),
                account_email=account_email,
                is_promotional=is_promotional,
                message_count=int(message_count or 0),
                distinct_day_count=int(distinct_day_count or 0),
            )
            for (
                doc_id,
                min_sent_at,
                max_sent_at,
                subjects,
                senders,
                participant_values,
                account_email,
                is_promotional,
                message_count,
                distinct_day_count,
            ) in rows
        ]

    def row_and_document_count(self) -> tuple[int, int]:
        """Return total corpus row count and distinct document count."""

        query = f"SELECT count(*) AS row_count, count(DISTINCT doc_id) AS doc_count FROM {self._connection.relation_sql}"
        row_count, doc_count = self._connection.connection.execute(query).fetchone()
        return int(row_count), int(doc_count)

    def distinct_doc_ids(
        self,
        *,
        limit: int | None = None,
        source_keys: Sequence[str] | None = None,
        limit_per_source: int | None = None,
    ) -> list[str]:
        cleaned_source_keys = tuple(str(value).strip() for value in (source_keys or ()) if str(value).strip())
        params: list[object] = []
        source_key_sql = source_key_case_sql()

        if limit_per_source is not None:
            where_clause = ""
            if cleaned_source_keys:
                where_clause = "WHERE source_key IN (" + ", ".join("?" for _ in cleaned_source_keys) + ")"
                params.extend(cleaned_source_keys)
            query = f"""
            WITH doc_sources AS (
                SELECT doc_id, min(source_key) AS source_key
                FROM (
                    SELECT DISTINCT cast(doc_id AS VARCHAR) AS doc_id, {source_key_sql} AS source_key
                    FROM {self._connection.relation_sql}
                )
                GROUP BY doc_id
            ), ranked AS (
                SELECT
                    doc_id,
                    source_key,
                    row_number() OVER (PARTITION BY source_key ORDER BY doc_id) AS source_rank
                FROM doc_sources
                {where_clause}
            )
            SELECT doc_id
            FROM ranked
            WHERE source_rank <= ?
            ORDER BY source_key, doc_id
            """
            params.append(max(int(limit_per_source), 0))
            if limit is not None:
                query += " LIMIT ?"
                params.append(max(int(limit), 0))
            rows = self._connection.connection.execute(query, params).fetchall()
            return [str(row[0]) for row in rows]

        where_clause = ""
        if cleaned_source_keys:
            where_clause = f"WHERE {source_key_sql} IN (" + ", ".join("?" for _ in cleaned_source_keys) + ")"
            params.extend(cleaned_source_keys)
        query = f"SELECT DISTINCT cast(doc_id AS VARCHAR) AS doc_id FROM {self._connection.relation_sql} {where_clause} ORDER BY doc_id"
        if limit is not None:
            query += " LIMIT ?"
            params.append(max(int(limit), 0))
        rows = self._connection.connection.execute(query, params).fetchall()
        return [str(row[0]) for row in rows]

    def iter_participant_rows(
        self,
        *,
        batch_size: int = 10_000,
    ) -> Iterable[tuple[str | None, str | None, str | None, str | None, str | None]]:
        """Stream participant-facing message fields without materializing full documents."""

        query = f"""
        SELECT
            sender,
            to_recipients,
            cc_recipients,
            bcc_recipients,
            {self._connection.sql_value('all_participants')} AS all_participants
        FROM {self._connection.relation_sql}
        """
        cursor = self._connection.connection.execute(query)
        while True:
            rows = cursor.fetchmany(int(batch_size))
            if not rows:
                return
            for row in rows:
                yield row


__all__ = ["CorpusDocumentSummaryRow", "CorpusSummaries"]

"""Row-search SQL and result models for corpus access."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.corpus.connection import CorpusConnection

SEARCH_TEXT_FIELDS = ("subject", "sender", "to", "cc", "bcc", "participants", "body")
SEARCH_EXTRA_COLUMNS = {
    "to_recipients",
    "cc_recipients",
    "bcc_recipients",
    "all_participants",
    "account_email",
    "folder_path",
    "email_drop_id",
    "release_batch",
    "attachments",
    "is_promotional",
    "epstein_is_sender",
    "message_index",
}


@dataclass(frozen=True)
class CorpusSearchRequest:
    """Store-level row search configuration independent of runtime search models."""

    start: datetime | None = None
    end: datetime | None = None
    any_terms: tuple[str, ...] = ()
    all_terms: tuple[str, ...] = ()
    search_in: tuple[str, ...] = ("all",)
    limit: int | None = 200
    order: str = "asc"
    case_sensitive: bool = False
    include_broken_dates_when_unbounded: bool = True
    include_columns: tuple[str, ...] = ()
    include_participant_fields: bool = False


@dataclass(frozen=True)
class CorpusSearchRow:
    """A corpus row returned by the store search boundary."""

    row_id: str
    doc_id: str
    sent_at: datetime | None
    subject: str | None
    sender: str | None
    snippet: str
    extra_columns: Mapping[str, Any] = field(default_factory=dict)
    to_recipients: str | None = None
    cc_recipients: str | None = None
    bcc_recipients: str | None = None


class CorpusRowSearch:
    """Run row-level text/date search over a corpus relation."""

    def __init__(self, connection: CorpusConnection) -> None:
        self._connection = connection

    def _search_text_expression(self, field: str) -> str:
        if field == "subject":
            return self._connection.sql_value("subject")
        if field == "sender":
            return self._connection.sql_value("sender")
        if field == "to":
            return self._connection.sql_value("to_recipients")
        if field == "cc":
            return self._connection.sql_value("cc_recipients")
        if field == "bcc":
            return self._connection.sql_value("bcc_recipients")
        if field == "participants":
            return self._connection.sql_value("all_participants")
        if field == "body":
            return self._connection.body_expression()
        raise ValueError(f"Unknown search field: {field}")

    def _text_expressions_for_search(self, search_in: Sequence[str]) -> tuple[str, ...]:
        if not search_in or "all" in search_in:
            fields = SEARCH_TEXT_FIELDS
        else:
            fields = tuple(field for field in search_in if field in SEARCH_TEXT_FIELDS)
        return tuple(self._search_text_expression(field) for field in fields)

    @staticmethod
    def _combined_text_expression(expressions: Iterable[str], *, lowercase: bool = False) -> str:
        parts = [expression for expression in expressions if expression]
        expr = " || ' ' || ".join(parts) if parts else "''"
        return f"lower({expr})" if lowercase else expr

    def iter_search_rows(self, request: CorpusSearchRequest, *, batch_size: int = 10_000) -> Iterable[CorpusSearchRow]:
        """Stream row-level search candidates without exposing DuckDB details."""

        search_expressions = self._text_expressions_for_search(request.search_in)
        raw_text_expression = self._combined_text_expression(search_expressions, lowercase=False)
        text_expression = self._combined_text_expression(search_expressions, lowercase=not request.case_sensitive)
        sent_ts_sql = self._connection.sent_ts_expression()
        broken_date_sql = self._connection.broken_date_expression()
        message_index_sort_sql = "try_cast(message_index AS INTEGER)" if self._connection.has_column("message_index") else "0"

        where_clauses: list[str] = ["1=1"]
        params: list[object] = []
        if request.start is not None or request.end is not None:
            where_clauses.append(f"{sent_ts_sql} IS NOT NULL")
            where_clauses.append(f"NOT {broken_date_sql}")
            if request.start is not None:
                where_clauses.append(f"{sent_ts_sql} >= ?")
                params.append(request.start)
            if request.end is not None:
                where_clauses.append(f"{sent_ts_sql} < ?")
                params.append(request.end)
        elif not request.include_broken_dates_when_unbounded:
            where_clauses.append(f"NOT {broken_date_sql}")

        def _clean_terms(values: Iterable[str]) -> tuple[str, ...]:
            return tuple(str(value).strip() for value in values if str(value).strip())

        def _needle(term: str) -> str:
            return term if request.case_sensitive else term.lower()

        any_terms = _clean_terms(request.any_terms)
        all_terms = _clean_terms(request.all_terms)
        if any_terms:
            where_clauses.append("(" + " OR ".join(f"strpos({text_expression}, ?) > 0" for _ in any_terms) + ")")
            params.extend(_needle(term) for term in any_terms)
        if all_terms:
            where_clauses.append("(" + " AND ".join(f"strpos({text_expression}, ?) > 0" for _ in all_terms) + ")")
            params.extend(_needle(term) for term in all_terms)

        extra_selects = [
            column
            for column in request.include_columns
            if column in SEARCH_EXTRA_COLUMNS and self._connection.has_column(column)
        ]
        participant_selects = [
            "coalesce(cast(to_recipients AS VARCHAR), '') AS _filter_to_recipients"
            if self._connection.has_column("to_recipients")
            else "'' AS _filter_to_recipients",
            "coalesce(cast(cc_recipients AS VARCHAR), '') AS _filter_cc_recipients"
            if self._connection.has_column("cc_recipients")
            else "'' AS _filter_cc_recipients",
            "coalesce(cast(bcc_recipients AS VARCHAR), '') AS _filter_bcc_recipients"
            if self._connection.has_column("bcc_recipients")
            else "'' AS _filter_bcc_recipients",
        ] if request.include_participant_fields else []
        snippet_expression = raw_text_expression if request.case_sensitive else text_expression
        select_columns = ",\n            ".join(
            [
                "cast(id AS VARCHAR) AS row_id",
                "cast(doc_id AS VARCHAR) AS doc_id",
                f"{sent_ts_sql} AS sent_ts",
                "subject",
                "sender",
                (
                    "left(replace(replace(replace("
                    + snippet_expression
                    + ", '\n', ' '), '\r', ' '), '  ', ' '), 320) AS snippet"
                ),
                *extra_selects,
                *participant_selects,
            ]
        )
        sort_prefix = f"CASE WHEN {sent_ts_sql} IS NULL THEN 1 WHEN {broken_date_sql} THEN 1 ELSE 0 END"
        order_direction = "ASC" if request.order == "asc" else "DESC"
        limit_clause = "" if request.limit is None else f"LIMIT {int(request.limit)}"
        sql = f"""
        SELECT
            {select_columns}
        FROM {self._connection.relation_sql}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY
            {sort_prefix} ASC,
            sent_ts {order_direction} NULLS LAST,
            cast(doc_id AS VARCHAR) ASC,
            {message_index_sort_sql} ASC NULLS LAST,
            cast(id AS VARCHAR) ASC
        {limit_clause}
        """
        cursor = self._connection.connection.execute(sql, params)
        resolved_batch_size = max(int(batch_size), 1)
        while True:
            rows = cursor.fetchmany(resolved_batch_size)
            if not rows:
                return
            for row in rows:
                row_id, doc_id, sent_ts, subject, sender, snippet, *extras = row
                extra_values = extras[: len(extra_selects)]
                participant_values = extras[len(extra_selects) : len(extra_selects) + 3]
                to_recipients = cc_recipients = bcc_recipients = None
                if request.include_participant_fields:
                    to_recipients, cc_recipients, bcc_recipients = participant_values
                yield CorpusSearchRow(
                    row_id=str(row_id),
                    doc_id=str(doc_id),
                    sent_at=sent_ts,
                    subject=subject,
                    sender=sender,
                    snippet=str(snippet or ""),
                    extra_columns={column: value for column, value in zip(extra_selects, extra_values)},
                    to_recipients=to_recipients,
                    cc_recipients=cc_recipients,
                    bcc_recipients=bcc_recipients,
                )


__all__ = ["CorpusRowSearch", "CorpusSearchRequest", "CorpusSearchRow", "SEARCH_EXTRA_COLUMNS", "SEARCH_TEXT_FIELDS"]

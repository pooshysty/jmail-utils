"""Source-family summaries and review-sampling strata.

This module owns lightweight corpus stratification for review planning. It
counts documents by provenance family and emits bounded sample rows by source
and document shape. It does not hydrate documents, classify labels, or mutate
runtime artifacts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.provenance import source_key_case_sql, source_registry


@dataclass(frozen=True)
class SourceSummaryRow:
    source_key: str
    source_label: str
    source_family: str
    is_official_release: bool
    is_leak: bool
    is_reconstructed_email: bool
    doc_shape_is_trustworthy: bool
    row_count: int
    doc_count: int
    single_row_doc_count: int
    multi_row_doc_count: int
    max_rows_per_doc: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReviewSampleRow:
    source_key: str
    source_label: str
    source_family: str
    sample_kind: str
    doc_id: str
    message_count: int
    row_source_keys: str
    sample_subject: str
    sample_sender: str
    jmail_url: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _source_key_sql(connection: CorpusConnection) -> str:
    account_email_column = "account_email" if connection.has_column("account_email") else "NULL"
    email_drop_id_column = "email_drop_id" if connection.has_column("email_drop_id") else "NULL"
    return source_key_case_sql(
        account_email_column=account_email_column,
        email_drop_id_column=email_drop_id_column,
    )


def _doc_stats_cte(connection: CorpusConnection) -> str:
    source_key_sql = _source_key_sql(connection)
    subject_sql = connection.sql_value("subject")
    sender_sql = connection.sql_value("sender")
    return f"""
    WITH row_sources AS (
        SELECT
            cast(doc_id AS VARCHAR) AS doc_id,
            {source_key_sql} AS source_key,
            nullif({subject_sql}, '') AS subject,
            nullif({sender_sql}, '') AS sender
        FROM {connection.relation_sql}
    ), doc_stats AS (
        SELECT
            CASE
                WHEN count(DISTINCT source_key) > 1 THEN 'mixed_provenance'
                ELSE min(source_key)
            END AS source_key,
            doc_id,
            count(*) AS message_count,
            string_agg(DISTINCT source_key, ' | ' ORDER BY source_key) AS row_source_keys,
            coalesce(min(subject), '') AS sample_subject,
            coalesce(min(sender), '') AS sample_sender
        FROM row_sources
        GROUP BY doc_id
    )
    """


def public_jmail_thread_url(doc_id: str) -> str:
    return f"https://jmail.world/thread/{doc_id}?view=inbox"


def summarize_sources(connection: CorpusConnection) -> list[SourceSummaryRow]:
    """Return document and row counts grouped by provenance source."""

    registry = source_registry()
    query = f"""
    {_doc_stats_cte(connection)}
    SELECT
        source_key,
        sum(message_count) AS row_count,
        count(*) AS doc_count,
        count(*) FILTER (WHERE message_count = 1) AS single_row_doc_count,
        count(*) FILTER (WHERE message_count > 1) AS multi_row_doc_count,
        max(message_count) AS max_rows_per_doc
    FROM doc_stats
    GROUP BY source_key
    ORDER BY row_count DESC, source_key
    """
    rows = connection.connection.execute(query).fetchall()
    summaries: list[SourceSummaryRow] = []
    for source_key, row_count, doc_count, single_count, multi_count, max_rows in rows:
        descriptor = registry.get(str(source_key), registry["unknown"])
        summaries.append(
            SourceSummaryRow(
                source_key=str(source_key),
                source_label=descriptor.label,
                source_family=descriptor.family,
                is_official_release=descriptor.is_official_release,
                is_leak=descriptor.is_leak,
                is_reconstructed_email=descriptor.is_reconstructed_email,
                doc_shape_is_trustworthy=descriptor.doc_shape_is_trustworthy,
                row_count=int(row_count or 0),
                doc_count=int(doc_count or 0),
                single_row_doc_count=int(single_count or 0),
                multi_row_doc_count=int(multi_count or 0),
                max_rows_per_doc=int(max_rows or 0),
            )
        )
    return summaries


def review_sample_rows(connection: CorpusConnection, *, sample_size: int = 5) -> list[ReviewSampleRow]:
    """Return bounded document samples by source and coarse document shape.

    The sample kinds are intentionally simple:

    - ``source_first`` gives deterministic per-source coverage;
    - ``multi_row`` surfaces already-split or grouped documents;
    - ``largest_doc`` surfaces bundled, threaded, or badly grouped documents.
    """

    registry = source_registry()
    limit = max(int(sample_size), 0)
    if limit <= 0:
        return []
    query = f"""
    {_doc_stats_cte(connection)}
    , ranked AS (
        SELECT
            source_key,
            'source_first' AS sample_kind,
            doc_id,
            message_count,
            row_source_keys,
            sample_subject,
            sample_sender,
            row_number() OVER (PARTITION BY source_key ORDER BY doc_id) AS sample_rank
        FROM doc_stats
        UNION ALL
        SELECT
            source_key,
            'multi_row' AS sample_kind,
            doc_id,
            message_count,
            row_source_keys,
            sample_subject,
            sample_sender,
            row_number() OVER (PARTITION BY source_key ORDER BY message_count DESC, doc_id) AS sample_rank
        FROM doc_stats
        WHERE message_count > 1
        UNION ALL
        SELECT
            source_key,
            'largest_doc' AS sample_kind,
            doc_id,
            message_count,
            row_source_keys,
            sample_subject,
            sample_sender,
            row_number() OVER (PARTITION BY source_key ORDER BY message_count DESC, doc_id) AS sample_rank
        FROM doc_stats
    )
    SELECT
        source_key,
        sample_kind,
        doc_id,
        message_count,
        row_source_keys,
        sample_subject,
        sample_sender
    FROM ranked
    WHERE sample_rank <= ?
    ORDER BY source_key, sample_kind, sample_rank, doc_id
    """
    rows = connection.connection.execute(query, [limit]).fetchall()
    samples: list[ReviewSampleRow] = []
    for source_key, sample_kind, doc_id, message_count, row_source_keys, subject, sender in rows:
        descriptor = registry.get(str(source_key), registry["unknown"])
        doc_id_text = str(doc_id)
        samples.append(
            ReviewSampleRow(
                source_key=str(source_key),
                source_label=descriptor.label,
                source_family=descriptor.family,
                sample_kind=str(sample_kind),
                doc_id=doc_id_text,
                message_count=int(message_count or 0),
                row_source_keys=str(row_source_keys or ""),
                sample_subject=str(subject or ""),
                sample_sender=str(sender or ""),
                jmail_url=public_jmail_thread_url(doc_id_text),
            )
        )
    return samples


def source_summary_payload(connection: CorpusConnection, *, sample_size: int = 5) -> dict[str, object]:
    summaries = summarize_sources(connection)
    samples = review_sample_rows(connection, sample_size=sample_size)
    return {
        "schema_version": 1,
        "source_count": len(summaries),
        "sample_size_per_source_and_kind": max(int(sample_size), 0),
        "sample_kinds": ["source_first", "multi_row", "largest_doc"],
        "sources": [row.to_dict() for row in summaries],
        "review_samples": [row.to_dict() for row in samples],
        "review_loop": {
            "purpose": "enumerate corpus strata before creating small source-backed review batches",
            "labels_to_capture": ["yes", "no", "uncertain"],
            "note": "Use these samples to seed bounded review queues; do not treat them as labels or repaired outcomes.",
        },
    }


def rows_to_dicts(rows: Iterable[SourceSummaryRow | ReviewSampleRow]) -> list[dict[str, Any]]:
    return [row.to_dict() for row in rows]


__all__ = [
    "ReviewSampleRow",
    "SourceSummaryRow",
    "public_jmail_thread_url",
    "review_sample_rows",
    "rows_to_dicts",
    "source_summary_payload",
    "summarize_sources",
]

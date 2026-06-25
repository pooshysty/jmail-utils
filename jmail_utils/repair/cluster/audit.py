"""Cluster audit reader for generated cluster artifacts.

This module owns DuckDB-backed summaries and examples over clustering JSONL
artifacts. It consumes an output directory containing assignment/evidence files
and returns diagnostic rows. It does not run clustering or rewrite artifacts.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
import csv
import logging
import re
from typing import Any, Iterable, Mapping, Sequence

import duckdb
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    CLUSTER_ASSIGNMENTS_BASENAME,
    LARGEST_CLUSTER_RECORD_TYPE,
    LARGEST_CLUSTERS_BASENAME,
)
from jmail_utils.corpus.provenance import classify_document_source
from jmail_utils.core.artifacts import pipe_join
from jmail_utils.core.models import EmailDocument, EmailMessage


_SANITIZED_DOC_ID_RE = re.compile(r"^(?P<source>.+)::sanitized:(?P<ordinal>\d{3})$")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClusterQueueEntry:
    cluster_id: str
    cluster_size: int
    source_doc_count: int
    example_doc_id: str
    top_subjects: str
    top_senders: str


@dataclass(frozen=True)
class ClusterMemberRecord:
    doc_id: str
    source_doc_id: str
    is_sanitized_fragment: bool
    fragment_ordinal: int | None
    document: EmailDocument
    preview_subject: str
    preview_sender: str
    preview_text: str


CLUSTER_AUDIT_COLUMNS = [
    "schema_version",
    "reviewer",
    "experiment_name",
    "cluster_output_dir",
    "cluster_id",
    "cluster_fingerprint",
    "queue_position",
    "cluster_size",
    "source_doc_count",
    "decision",
    "note",
    "top_subjects",
    "top_senders",
    "kept_doc_ids",
    "kept_source_doc_ids",
    "dropped_doc_ids",
    "dropped_source_doc_ids",
    "doc_ids_snapshot",
    "source_doc_ids_snapshot",
    "created_at",
]

CLUSTER_REVIEW_QUEUE_COLUMNS = [
    "review_id",
    "review_label",
    "reviewer",
    "reviewed_at",
    "review_note",
    "hypothesis_label",
    "review_question",
    "review_bucket",
    "cluster_output_dir",
    "cluster_id",
    "cluster_fingerprint",
    "queue_position",
    "cluster_size",
    "source_doc_count",
    "omitted_member_count",
    "sanitized_fragment_count",
    "source_keys",
    "source_families",
    "top_subjects",
    "top_senders",
    "sample_doc_ids",
    "sample_source_doc_ids",
    "sample_jmail_urls",
    "sample_subjects",
    "sample_senders",
    "sample_previews",
]

_CLUSTER_REVIEW_QUESTION = "Should these documents be inspected together as the same duplicate/thread family?"


def _sql_path(path: Path) -> str:
    return path.as_posix().replace("'", "''")


class ClusterAuditStore:
    """Lazy access to archive-wide cluster outputs plus the source corpus.

    The store keeps a small DuckDB connection open for cluster assignment lookups
    while deferring message-body fetches to the document service only for the
    currently inspected cluster.
    """

    def __init__(
        self,
        output_dir: str | Path,
        corpus_path: str | Path,
        *,
        database_path: str | Path | None = None,
    ) -> None:
        self.output_dir = Path(output_dir).expanduser().resolve()
        if not self.output_dir.exists():
            raise FileNotFoundError(f"Cluster output directory not found: {self.output_dir}")

        cluster_assignments_jsonl = self.output_dir / f"{CLUSTER_ASSIGNMENTS_BASENAME}.jsonl"
        self.cluster_assignments_path = cluster_assignments_jsonl
        if not self.cluster_assignments_path.exists():
            raise FileNotFoundError(f"cluster assignment artifact not found under: {self.output_dir}")

        largest_clusters_jsonl = self.output_dir / f"{LARGEST_CLUSTERS_BASENAME}.jsonl"
        self.largest_clusters_path = largest_clusters_jsonl
        self._conn = duckdb.connect()
        self._conn.execute(
            f"""
            CREATE VIEW cluster_assignments AS
            SELECT
                CAST(doc_id AS VARCHAR) AS doc_id,
                CAST(cluster_id AS VARCHAR) AS cluster_id,
                CAST(cluster_size AS VARCHAR) AS cluster_size,
                CAST(source_doc_id AS VARCHAR) AS source_doc_id
            FROM read_json_auto('{_sql_path(self.cluster_assignments_path)}', format='newline_delimited')
            WHERE record_type = '{CLUSTER_ASSIGNMENT_RECORD_TYPE}'
            """
        )
        if self.largest_clusters_path.exists():
            self._conn.execute(
                f"""
                CREATE VIEW largest_clusters AS
                SELECT
                    CAST(cluster_id AS VARCHAR) AS cluster_id,
                    CAST(cluster_size AS VARCHAR) AS cluster_size,
                    CAST(message_count AS VARCHAR) AS message_count,
                    CAST(canonical_message_count AS VARCHAR) AS canonical_message_count,
                    CAST(doc_ids AS VARCHAR) AS doc_ids,
                    CAST(source_doc_ids AS VARCHAR) AS source_doc_ids,
                    CAST(top_subjects AS VARCHAR) AS top_subjects,
                    CAST(top_senders AS VARCHAR) AS top_senders
                FROM read_json_auto('{_sql_path(self.largest_clusters_path)}', format='newline_delimited')
                WHERE record_type = '{LARGEST_CLUSTER_RECORD_TYPE}'
                """
            )
            self._has_largest_clusters = True
        else:
            self._has_largest_clusters = False

        self._corpus_connection = CorpusConnection(corpus_path, database_path=database_path)
        self._documents = CorpusDocuments(self._corpus_connection)
        self._member_cache: dict[str, tuple[ClusterMemberRecord, ...]] = {}
        self._member_ref_cache: dict[str, tuple[tuple[str, str], ...]] = {}
        self._summary_cache: dict[str, dict[str, Any]] = {}

    def close(self) -> None:
        self._corpus_connection.close()
        self._conn.close()

    def cluster_queue(
        self,
        *,
        min_cluster_size: int = 2,
        search_text: str = "",
        limit: int | None = None,
    ) -> tuple[ClusterQueueEntry, ...]:
        params: list[Any] = [int(min_cluster_size)]
        where_clause = ""
        needle = str(search_text).strip().lower()
        if needle:
            like_value = f"%{needle}%"
            largest_search_clause = ""
            if self._has_largest_clusters:
                largest_search_clause = """
                OR lower(coalesce(largest.top_subjects, '')) LIKE ?
                OR lower(coalesce(largest.top_senders, '')) LIKE ?
                """
            where_clause = """
            WHERE (
                lower(grouped.cluster_id) LIKE ?
                OR lower(grouped.example_doc_id) LIKE ?
                {largest_search_clause}
                OR EXISTS (
                    SELECT 1
                    FROM cluster_assignments member_rows
                    WHERE member_rows.cluster_id = grouped.cluster_id
                      AND (
                          lower(member_rows.doc_id) LIKE ?
                          OR lower(coalesce(nullif(member_rows.source_doc_id, ''), '')) LIKE ?
                      )
                )
            )
            """.format(largest_search_clause=largest_search_clause)
            params.extend([like_value, like_value])
            if self._has_largest_clusters:
                params.extend([like_value, like_value])
            params.extend([like_value, like_value])
        limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
        join_clause = "LEFT JOIN largest_clusters largest USING (cluster_id)" if self._has_largest_clusters else ""
        top_subjects_sql = "coalesce(largest.top_subjects, '')" if self._has_largest_clusters else "''"
        top_senders_sql = "coalesce(largest.top_senders, '')" if self._has_largest_clusters else "''"
        rows = self._conn.execute(
            f"""
            WITH grouped AS (
                SELECT
                    cluster_id,
                    max(try_cast(cluster_size AS INTEGER)) AS cluster_size,
                    count(*) AS assignment_count,
                    count(DISTINCT coalesce(nullif(source_doc_id, ''), doc_id)) AS source_doc_count,
                    min(doc_id) AS example_doc_id
                FROM cluster_assignments
                GROUP BY cluster_id
                HAVING max(try_cast(cluster_size AS INTEGER)) >= ?
            )
            SELECT
                grouped.cluster_id,
                grouped.cluster_size,
                grouped.source_doc_count,
                grouped.example_doc_id,
                {top_subjects_sql} AS top_subjects,
                {top_senders_sql} AS top_senders
            FROM grouped
            {join_clause}
            {where_clause}
            ORDER BY grouped.cluster_size DESC, grouped.cluster_id ASC
            {limit_clause}
            """,
            params,
        ).fetchall()
        return tuple(
            ClusterQueueEntry(
                cluster_id=str(cluster_id or ""),
                cluster_size=int(cluster_size or 0),
                source_doc_count=int(source_doc_count or 0),
                example_doc_id=str(example_doc_id or ""),
                top_subjects=str(top_subjects or ""),
                top_senders=str(top_senders or ""),
            )
            for cluster_id, cluster_size, source_doc_count, example_doc_id, top_subjects, top_senders in rows
        )

    def cluster_member_refs(self, cluster_id: str) -> tuple[tuple[str, str], ...]:
        cluster_id = str(cluster_id)
        cached = self._member_ref_cache.get(cluster_id)
        if cached is not None:
            return cached

        rows = self._conn.execute(
            """
            SELECT
                doc_id,
                coalesce(nullif(source_doc_id, ''), '') AS source_doc_id
            FROM cluster_assignments
            WHERE cluster_id = ?
            ORDER BY coalesce(nullif(source_doc_id, ''), doc_id), doc_id
            """,
            [cluster_id],
        ).fetchall()
        refs = tuple((str(doc_id or ""), str(source_doc_id or "")) for doc_id, source_doc_id in rows)
        self._member_ref_cache[cluster_id] = refs
        return refs

    def cluster_member_refs_many(self, cluster_ids: Sequence[str]) -> dict[str, tuple[tuple[str, str], ...]]:
        normalized_ids = tuple(dict.fromkeys(str(cluster_id) for cluster_id in cluster_ids))
        missing_ids = [cluster_id for cluster_id in normalized_ids if cluster_id not in self._member_ref_cache]
        chunk_size = 500
        for offset in range(0, len(missing_ids), chunk_size):
            chunk = missing_ids[offset : offset + chunk_size]
            if not chunk:
                continue
            placeholders = ", ".join("?" for _ in chunk)
            rows = self._conn.execute(
                f"""
                SELECT
                    cluster_id,
                    doc_id,
                    coalesce(nullif(source_doc_id, ''), '') AS source_doc_id
                FROM cluster_assignments
                WHERE cluster_id IN ({placeholders})
                ORDER BY cluster_id, coalesce(nullif(source_doc_id, ''), doc_id), doc_id
                """,
                list(chunk),
            ).fetchall()
            grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
            for cluster_id, doc_id, source_doc_id in rows:
                grouped[str(cluster_id or "")].append((str(doc_id or ""), str(source_doc_id or "")))
            for cluster_id in chunk:
                self._member_ref_cache[cluster_id] = tuple(grouped.get(cluster_id, ()))
        return {cluster_id: self._member_ref_cache.get(cluster_id, ()) for cluster_id in normalized_ids}

    def _cluster_member_records_from_rows(
        self,
        assignment_rows: Sequence[tuple[str, str]],
        source_documents: Mapping[str, EmailDocument],
    ) -> tuple[ClusterMemberRecord, ...]:
        members: list[ClusterMemberRecord] = []
        for raw_doc_id, raw_source_doc_id in assignment_rows:
            doc_id = str(raw_doc_id or "")
            source_doc_id = str(raw_source_doc_id or "")
            fetch_doc_id = source_doc_id or doc_id
            source_document = source_documents.get(fetch_doc_id)
            if source_document is None:
                continue
            member_document, is_fragment, fragment_ordinal = resolve_cluster_member_document(
                doc_id,
                source_document,
                source_doc_id=source_doc_id or None,
            )
            members.append(
                ClusterMemberRecord(
                    doc_id=doc_id,
                    source_doc_id=source_doc_id,
                    is_sanitized_fragment=is_fragment,
                    fragment_ordinal=fragment_ordinal,
                    document=member_document,
                    preview_subject=first_non_empty_subject(member_document),
                    preview_sender=first_non_empty_sender(member_document),
                    preview_text=document_preview_text(member_document),
                )
            )

        members.sort(
            key=lambda item: (
                item.document.earliest_sent_at.isoformat() if item.document.earliest_sent_at is not None else "",
                item.document.latest_sent_at.isoformat() if item.document.latest_sent_at is not None else "",
                item.source_doc_id or item.doc_id,
                item.doc_id,
            )
        )
        return tuple(members)

    def _hydrate_cluster_member_rows(self, assignment_rows: Sequence[tuple[str, str]]) -> tuple[ClusterMemberRecord, ...]:
        source_doc_ids: list[str] = []
        seen_source_doc_ids: set[str] = set()
        for doc_id, source_doc_id in assignment_rows:
            source = str(source_doc_id or doc_id or "")
            if source and source not in seen_source_doc_ids:
                seen_source_doc_ids.add(source)
                source_doc_ids.append(source)
        source_documents = {document.doc_id: document for document in self._documents.fetch_documents(source_doc_ids)}
        return self._cluster_member_records_from_rows(assignment_rows, source_documents)

    def cluster_members(self, cluster_id: str) -> tuple[ClusterMemberRecord, ...]:
        cluster_id = str(cluster_id)
        cached = self._member_cache.get(cluster_id)
        if cached is not None:
            return cached

        cached_members = self._hydrate_cluster_member_rows(self.cluster_member_refs(cluster_id))
        self._member_cache[cluster_id] = cached_members
        return cached_members

    def cluster_sample_members(self, cluster_id: str, *, limit: int = 5) -> tuple[ClusterMemberRecord, ...]:
        if limit <= 0:
            return ()
        return self._hydrate_cluster_member_rows(self.cluster_member_refs(cluster_id)[:limit])

    def cluster_sample_members_many(
        self,
        cluster_ids: Sequence[str],
        *,
        limit: int = 5,
    ) -> dict[str, tuple[ClusterMemberRecord, ...]]:
        normalized_ids = tuple(dict.fromkeys(str(cluster_id) for cluster_id in cluster_ids))
        if limit <= 0:
            return {cluster_id: () for cluster_id in normalized_ids}
        refs_by_cluster = self.cluster_member_refs_many(normalized_ids)
        sample_rows_by_cluster = {
            cluster_id: refs_by_cluster.get(cluster_id, ())[:limit]
            for cluster_id in normalized_ids
        }
        source_doc_ids: list[str] = []
        seen_source_doc_ids: set[str] = set()
        for sample_rows in sample_rows_by_cluster.values():
            for doc_id, source_doc_id in sample_rows:
                source = str(source_doc_id or doc_id or "")
                if source and source not in seen_source_doc_ids:
                    seen_source_doc_ids.add(source)
                    source_doc_ids.append(source)
        source_documents = {document.doc_id: document for document in self._documents.fetch_documents(source_doc_ids)}
        return {
            cluster_id: self._cluster_member_records_from_rows(sample_rows, source_documents)
            for cluster_id, sample_rows in sample_rows_by_cluster.items()
        }

    def cluster_summary(self, cluster_id: str) -> dict[str, Any]:
        cluster_id = str(cluster_id)
        cached = self._summary_cache.get(cluster_id)
        if cached is not None:
            return cached

        if self._has_largest_clusters:
            row = self._conn.execute(
                """
                SELECT
                    cluster_id,
                    try_cast(cluster_size AS INTEGER) AS cluster_size,
                    try_cast(message_count AS INTEGER) AS message_count,
                    try_cast(canonical_message_count AS INTEGER) AS canonical_message_count,
                    coalesce(top_subjects, '') AS top_subjects,
                    coalesce(top_senders, '') AS top_senders
                FROM largest_clusters
                WHERE cluster_id = ?
                LIMIT 1
                """,
                [cluster_id],
            ).fetchone()
            if row is not None:
                summary = {
                    "cluster_id": str(row[0] or ""),
                    "cluster_size": int(row[1] or 0),
                    "message_count": int(row[2] or 0),
                    "canonical_message_count": int(row[3] or 0),
                    "top_subjects": str(row[4] or ""),
                    "top_senders": str(row[5] or ""),
                }
                self._summary_cache[cluster_id] = summary
                return summary

        members = self.cluster_members(cluster_id)
        subject_counter: Counter[str] = Counter()
        sender_counter: Counter[str] = Counter()
        message_count = 0
        for member in members:
            message_count += len(member.document.messages)
            for message in member.document.messages:
                subject = str(message.subject or "").strip()
                sender = str(message.sender or "").strip()
                if subject:
                    subject_counter[subject] += 1
                if sender:
                    sender_counter[sender] += 1
        summary = {
            "cluster_id": cluster_id,
            "cluster_size": len(members),
            "message_count": message_count,
            "canonical_message_count": len(members),
            "top_subjects": " | ".join(subject for subject, _ in subject_counter.most_common(5)),
            "top_senders": " | ".join(sender for sender, _ in sender_counter.most_common(5)),
        }
        self._summary_cache[cluster_id] = summary
        return summary


def first_non_empty_subject(document: EmailDocument) -> str:
    for message in document.messages:
        subject = str(message.subject or "").strip()
        if subject:
            return subject
    return ""


def first_non_empty_sender(document: EmailDocument) -> str:
    for message in document.messages:
        sender = str(message.sender or "").strip()
        if sender:
            return sender
    return ""


def document_preview_text(document: EmailDocument, *, max_chars: int = 240) -> str:
    for message in document.messages:
        body = " ".join(str(message.body or "").split())
        if body:
            if len(body) > max_chars:
                return body[: max_chars - 1].rstrip() + "…"
            return body
    return ""


def split_pipe_values(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in str(value).split("|") if item and str(item).strip())


def cluster_fingerprint(doc_ids: Sequence[str]) -> str:
    joined = "\n".join(sorted(str(doc_id).strip() for doc_id in doc_ids if str(doc_id).strip()))
    return sha1(joined.encode("utf-8")).hexdigest()[:16]


def public_jmail_thread_url(doc_id: str) -> str:
    return f"https://jmail.world/thread/{doc_id}?view=inbox"


def _member_source_keys(members: Sequence[ClusterMemberRecord]) -> tuple[str, ...]:
    keys = {
        classify_document_source(member.document).source_key
        for member in members
    }
    return tuple(sorted(key for key in keys if key))


def _member_source_families(members: Sequence[ClusterMemberRecord]) -> tuple[str, ...]:
    families = {
        classify_document_source(member.document).family
        for member in members
    }
    return tuple(sorted(family for family in families if family))


def cluster_review_bucket(entry: ClusterQueueEntry, members: Sequence[ClusterMemberRecord]) -> str:
    sanitized_count = sum(1 for member in members if member.is_sanitized_fragment)
    source_keys = _member_source_keys(members)
    if sanitized_count:
        return "sanitized_fragment_cluster"
    if len(source_keys) > 1:
        return "multi_source_cluster"
    if entry.cluster_size >= 10:
        return "large_cluster"
    return "ordinary_cluster"


def build_cluster_review_queue_rows_from_entries(
    entries: Sequence[ClusterQueueEntry],
    *,
    member_lookup,
    cluster_output_dir: str | Path,
    members_per_cluster: int = 5,
) -> list[dict[str, object]]:
    """Return bounded review rows from cluster queue entries and member previews."""

    if members_per_cluster <= 0:
        raise ValueError("members_per_cluster must be positive")

    rows: list[dict[str, object]] = []
    output_dir = str(Path(cluster_output_dir).expanduser().resolve())
    for queue_position, entry in enumerate(entries, start=1):
        members = tuple(member_lookup(entry.cluster_id))
        sample_members = members[:members_per_cluster]
        doc_ids = tuple(member.doc_id for member in members)
        sample_doc_ids = tuple(member.doc_id for member in sample_members)
        sample_source_doc_ids = tuple(member.source_doc_id or member.doc_id for member in sample_members)
        sanitized_count = sum(1 for member in members if member.is_sanitized_fragment)
        rows.append(
            {
                "review_id": f"cluster-review-{queue_position:05d}",
                "review_label": "",
                "reviewer": "",
                "reviewed_at": "",
                "review_note": "",
                "hypothesis_label": "candidate_related_cluster",
                "review_question": _CLUSTER_REVIEW_QUESTION,
                "review_bucket": cluster_review_bucket(entry, members),
                "cluster_output_dir": output_dir,
                "cluster_id": entry.cluster_id,
                "cluster_fingerprint": cluster_fingerprint(doc_ids),
                "queue_position": queue_position,
                "cluster_size": entry.cluster_size,
                "source_doc_count": entry.source_doc_count,
                "omitted_member_count": max(len(members) - len(sample_members), 0),
                "sanitized_fragment_count": sanitized_count,
                "source_keys": pipe_join(_member_source_keys(members)),
                "source_families": pipe_join(_member_source_families(members)),
                "top_subjects": entry.top_subjects,
                "top_senders": entry.top_senders,
                "sample_doc_ids": pipe_join(sample_doc_ids),
                "sample_source_doc_ids": pipe_join(sample_source_doc_ids),
                "sample_jmail_urls": pipe_join(public_jmail_thread_url(doc_id) for doc_id in sample_source_doc_ids),
                "sample_subjects": pipe_join(member.preview_subject for member in sample_members),
                "sample_senders": pipe_join(member.preview_sender for member in sample_members),
                "sample_previews": pipe_join(member.preview_text for member in sample_members),
            }
        )
    return rows


def build_cluster_review_queue_rows(
    store: ClusterAuditStore,
    *,
    limit: int | None = 50,
    min_cluster_size: int = 2,
    members_per_cluster: int = 5,
    search_text: str = "",
) -> list[dict[str, object]]:
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative or omitted")
    if min_cluster_size <= 0:
        raise ValueError("min_cluster_size must be positive")
    entries = store.cluster_queue(
        min_cluster_size=min_cluster_size,
        search_text=search_text,
        limit=limit,
    )
    return build_cluster_review_queue_rows_from_entries(
        entries,
        member_lookup=store.cluster_members,
        cluster_output_dir=store.output_dir,
        members_per_cluster=members_per_cluster,
    )


def write_cluster_review_queue(
    *,
    cluster_output_dir: str | Path,
    corpus_path: str | Path,
    out: str | Path,
    database_path: str | Path | None = None,
    limit: int | None = 50,
    min_cluster_size: int = 2,
    members_per_cluster: int = 5,
    search_text: str = "",
) -> Path:
    store = ClusterAuditStore(cluster_output_dir, corpus_path, database_path=database_path)
    try:
        rows = build_cluster_review_queue_rows(
            store,
            limit=limit,
            min_cluster_size=min_cluster_size,
            members_per_cluster=members_per_cluster,
            search_text=search_text,
        )
    finally:
        store.close()
    output = Path(out).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CLUSTER_REVIEW_QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return output


def load_latest_cluster_reviews(path: str | Path) -> dict[str, dict[str, str]]:
    audit_path = Path(path).expanduser().resolve()
    if not audit_path.exists() or audit_path.stat().st_size == 0:
        logger.info("No prior cluster audit file found at %s", audit_path)
        return {}
    latest: dict[str, dict[str, str]] = {}
    with audit_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            cluster_id = str(row.get("cluster_id", "")).strip()
            if not cluster_id:
                continue
            latest[cluster_id] = {str(key): str(value or "") for key, value in row.items()}
    return latest


def ensure_cluster_audit_file(path: str | Path) -> Path:
    audit_path = Path(path).expanduser().resolve()
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    if audit_path.exists():
        return audit_path
    with audit_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CLUSTER_AUDIT_COLUMNS)
        writer.writeheader()
    return audit_path


def append_cluster_audit_row(path: str | Path, row: dict[str, object]) -> Path:
    audit_path = ensure_cluster_audit_file(path)
    normalized_row = {column: row.get(column, "") for column in CLUSTER_AUDIT_COLUMNS}
    with audit_path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CLUSTER_AUDIT_COLUMNS)
        writer.writerow(normalized_row)
    return audit_path


def resolve_cluster_member_document(
    doc_id: str,
    source_document: EmailDocument,
    *,
    source_doc_id: str | None = None,
) -> tuple[EmailDocument, bool, int | None]:
    source_doc_id = str(source_doc_id or "").strip()
    match = _SANITIZED_DOC_ID_RE.match(str(doc_id))
    if match and source_doc_id:
        fragment_ordinal = int(match.group("ordinal"))
        messages = tuple(sorted(source_document.messages, key=_message_sort_key))
        if 0 <= fragment_ordinal < len(messages):
            return (
                EmailDocument(
                    doc_id=str(doc_id),
                    messages=(messages[fragment_ordinal],),
                    metadata={
                        **source_document.metadata,
                        "source_doc_id": source_doc_id,
                        "exploded_message_ordinal": fragment_ordinal,
                        "source_doc_message_count": len(source_document.messages),
                    },
                ),
                True,
                fragment_ordinal,
            )
    metadata = dict(source_document.metadata)
    if source_doc_id:
        metadata.setdefault("source_doc_id", source_doc_id)
    return EmailDocument(doc_id=str(doc_id), messages=tuple(source_document.messages), metadata=metadata), False, None


def _message_sort_key(message: EmailMessage) -> tuple[str, int, str]:
    return (
        message.sent_at.isoformat() if message.sent_at is not None else "",
        message.message_index if message.message_index is not None else -1,
        str(message.row_id or ""),
    )


__all__ = [
    "CLUSTER_AUDIT_COLUMNS",
    "CLUSTER_REVIEW_QUEUE_COLUMNS",
    "ClusterAuditStore",
    "ClusterMemberRecord",
    "ClusterQueueEntry",
    "append_cluster_audit_row",
    "build_cluster_review_queue_rows",
    "build_cluster_review_queue_rows_from_entries",
    "cluster_fingerprint",
    "cluster_review_bucket",
    "document_preview_text",
    "ensure_cluster_audit_file",
    "first_non_empty_sender",
    "first_non_empty_subject",
    "load_latest_cluster_reviews",
    "public_jmail_thread_url",
    "resolve_cluster_member_document",
    "split_pipe_values",
    "write_cluster_review_queue",
]

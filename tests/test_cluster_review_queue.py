from __future__ import annotations

from pathlib import Path

import pytest

from jmail_utils.cli.parser import build_parser
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_FIELDS,
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    CLUSTER_SUMMARY_FIELDS,
    LARGEST_CLUSTER_RECORD_TYPE,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.audit import (
    ClusterAuditStore,
    ClusterMemberRecord,
    ClusterQueueEntry,
    build_cluster_review_queue_rows_from_entries,
)


def _document(
    doc_id: str,
    *,
    source_key: str,
    subject: str = "Subject",
    sender: str = "sender@example.com",
) -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            EmailMessage(
                row_id=f"row-{doc_id}",
                doc_id=doc_id,
                message_index=0,
                sent_at=None,
                subject=subject,
                sender=sender,
                body=f"Preview body for {doc_id}",
                metadata={},
            ),
        ),
        metadata={"document_source_key": source_key},
    )


def _member(
    doc_id: str,
    *,
    source_key: str = "jeeproject_yahoo_leak",
    source_doc_id: str = "",
    sanitized: bool = False,
) -> ClusterMemberRecord:
    document = _document(
        source_doc_id or doc_id,
        source_key=source_key,
        subject=f"Subject {doc_id}",
        sender=f"{doc_id}@example.com",
    )
    return ClusterMemberRecord(
        doc_id=doc_id,
        source_doc_id=source_doc_id,
        is_sanitized_fragment=sanitized,
        fragment_ordinal=0 if sanitized else None,
        document=document,
        preview_subject=f"Subject {doc_id}",
        preview_sender=f"{doc_id}@example.com",
        preview_text=f"Preview body for {doc_id}",
    )


def _write_review_parquet(path: Path) -> None:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-doc-1', 'doc-1', 0, 'Alice <alice@example.com>', 'Subject A', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'body one', '', 0, 'alice@example.com', 'original', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-doc-2', 'doc-2', 0, 'Bob <bob@example.com>', 'Subject B', '[]', '[]', '[]', '2015-01-02T00:00:00.000Z', 'body two', '', 0, 'bob@example.com', 'original', 'Inbox', FALSE, 1, FALSE, '')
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


def test_cluster_audit_store_reads_jsonl_assignments(tmp_path: Path) -> None:
    parquet_path = tmp_path / "emails.parquet"
    _write_review_parquet(parquet_path)
    write_jsonl_rows(
        tmp_path / "cluster_assignments.jsonl",
        (
            {"doc_id": "doc-1", "cluster_id": "jsonl-cluster", "cluster_size": 2, "source_doc_id": ""},
            {"doc_id": "doc-2", "cluster_id": "jsonl-cluster", "cluster_size": 2, "source_doc_id": ""},
        ),
        record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
        fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
    )
    write_jsonl_rows(
        tmp_path / "largest_clusters.jsonl",
        (
            {
                "cluster_id": "jsonl-cluster",
                "cluster_size": 2,
                "message_count": 2,
                "canonical_message_count": 2,
                "doc_ids": "doc-1 | doc-2",
                "source_doc_ids": "",
                "top_subjects": "jsonl subject",
                "top_senders": "jsonl@example.com",
            },
        ),
        record_type=LARGEST_CLUSTER_RECORD_TYPE,
        fieldnames=CLUSTER_SUMMARY_FIELDS,
    )

    store = ClusterAuditStore(tmp_path, parquet_path)
    try:
        entries = store.cluster_queue(min_cluster_size=2)
        assert store.cluster_assignments_path == (tmp_path / "cluster_assignments.jsonl").resolve()
        assert store.largest_clusters_path == (tmp_path / "largest_clusters.jsonl").resolve()
    finally:
        store.close()

    assert [entry.cluster_id for entry in entries] == ["jsonl-cluster"]
    assert entries[0].source_doc_count == 2
    assert entries[0].top_subjects == "jsonl subject"


def test_cluster_review_queue_rows_keep_labels_blank_and_sample_members() -> None:
    entries = (
        ClusterQueueEntry(
            cluster_id="cluster-a",
            cluster_size=3,
            source_doc_count=2,
            example_doc_id="doc-a",
            top_subjects="Subject A",
            top_senders="sender-a@example.com",
        ),
    )
    members = {
        "cluster-a": (
            _member("doc-a"),
            _member("doc-b::sanitized:000", source_doc_id="doc-b", sanitized=True),
            _member("doc-c"),
        )
    }

    rows = build_cluster_review_queue_rows_from_entries(
        entries,
        member_lookup=lambda cluster_id: members[cluster_id],
        cluster_output_dir="maps",
        members_per_cluster=2,
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["review_id"] == "cluster-review-00001"
    assert row["review_label"] == ""
    assert row["review_note"] == ""
    assert row["hypothesis_label"] == "candidate_related_cluster"
    assert row["review_bucket"] == "sanitized_fragment_cluster"
    assert row["omitted_member_count"] == 1
    assert row["sanitized_fragment_count"] == 1
    assert row["sample_doc_ids"] == "doc-a | doc-b::sanitized:000"
    assert row["sample_source_doc_ids"] == "doc-a | doc-b"
    assert "same duplicate/thread family" in str(row["review_question"])


def test_cluster_review_queue_detects_multi_source_cluster() -> None:
    entries = (
        ClusterQueueEntry(
            cluster_id="cluster-b",
            cluster_size=2,
            source_doc_count=2,
            example_doc_id="doc-a",
            top_subjects="Subject B",
            top_senders="sender-b@example.com",
        ),
    )
    members = {
        "cluster-b": (
            _member("doc-a", source_key="jeeproject_yahoo_leak"),
            _member("doc-b", source_key="doj_epstein_files_transparency_act"),
        )
    }

    rows = build_cluster_review_queue_rows_from_entries(
        entries,
        member_lookup=lambda cluster_id: members[cluster_id],
        cluster_output_dir="maps",
    )

    assert rows[0]["review_bucket"] == "multi_source_cluster"
    assert rows[0]["source_keys"] == "doj_epstein_files_transparency_act | jeeproject_yahoo_leak"


def test_cluster_review_queue_parser_smoke() -> None:
    args = build_parser().parse_args(
        [
            "audit",
            "cluster-review-queue",
            "--file",
            "emails.parquet",
            "--cluster-output-dir",
            "maps",
            "--out",
            "reports/cluster_review_queue.csv",
            "--limit",
            "25",
            "--members-per-cluster",
            "3",
            "--search-text",
            "nigeria",
        ]
    )

    assert args.command == "audit"
    assert args.audit_command == "cluster-review-queue"
    assert args.file == "emails.parquet"
    assert args.cluster_output_dir == "maps"
    assert args.out == "reports/cluster_review_queue.csv"
    assert args.limit == 25
    assert args.members_per_cluster == 3
    assert args.search_text == "nigeria"

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.blocking import DocumentSummary
from jmail_utils.repair.cluster.artifacts import JsonlEmitter
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import DocumentClusterMembership
from jmail_utils.repair.cluster.pipeline.outputs import (
    CLUSTER_ASSIGNMENT_FIELDS,
    LimitedEvidenceSink,
    RELATED_EVIDENCE_FIELDS,
    cluster_pipeline_manifest,
    cluster_pipeline_output_files,
    final_cluster_pipeline_paths,
    membership_cluster_row,
    open_cluster_pipeline_writers,
    prepartition_cluster_pipeline_paths,
    summary_singleton_cluster_row,
)


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_cluster_pipeline_output_files_use_stable_names(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)

    assert files.cluster_assignments_jsonl == tmp_path / "cluster_assignments.jsonl"
    assert files.sanitation_decisions_jsonl == tmp_path / "sanitation_decisions.jsonl"
    assert files.related_evidence_jsonl == tmp_path / "related_evidence.jsonl"
    assert files.cluster_size_distribution_jsonl == tmp_path / "cluster_size_distribution.jsonl"
    assert files.largest_clusters_jsonl == tmp_path / "largest_clusters.jsonl"


def test_cluster_pipeline_manifest_preserves_stable_fields(tmp_path: Path) -> None:
    parquet = tmp_path / "emails.parquet"
    mapping_table = tmp_path / "maps" / "entity_group_resolved_mapping.jsonl"
    database_path = tmp_path / "state" / "emails.duckdb"

    manifest = cluster_pipeline_manifest(
        parquet=parquet,
        policy_name="scoped_thread",
        database_path=database_path,
        mapping_table=mapping_table,
        batch_size=250,
        limit_docs=1000,
        min_safe_alias_occurrences=3,
        max_partitions=20,
        min_partition_size=2,
        fetch_all_singleton_prepartitions=True,
        force_singleton_primary_subject=("your order is on its way",),
        cache_dir=tmp_path / "state" / "cluster_cache",
        cache_mode="read-write",
        workers=4,
    )

    assert manifest == {
        "file": str(parquet.resolve()),
        "policy": "scoped_thread",
        "database_path": str(database_path.resolve()),
        "mapping_table": str(mapping_table.resolve()),
        "batch_size": 250,
        "limit_docs": 1000,
        "min_safe_alias_occurrences": 3,
        "max_partitions": 20,
        "min_partition_size": 2,
        "fetch_all_singleton_prepartitions": True,
        "force_singleton_primary_subject": ["your order is on its way"],
        "cache_mode": "read-write",
        "cache_dir": str((tmp_path / "state" / "cluster_cache").resolve()),
        "workers": 4,
    }


def test_prepartition_cluster_pipeline_paths_only_include_prepartition_artifacts(tmp_path: Path) -> None:
    paths = prepartition_cluster_pipeline_paths(
        destination=tmp_path,
        manifest_json=tmp_path / "manifest.json",
        metrics_json=tmp_path / "metrics.json",
        partition_size_distribution_jsonl=tmp_path / "partition_size_distribution.jsonl",
        largest_partitions_jsonl=tmp_path / "largest_partitions.jsonl",
        safe_alias_report_json=tmp_path / "safe_alias_report.json",
    )

    assert paths.as_dict() == {
        "outdir": str(tmp_path.resolve()),
        "manifest_json": str(tmp_path / "manifest.json"),
        "metrics_json": str(tmp_path / "metrics.json"),
        "partition_size_distribution_jsonl": str(tmp_path / "partition_size_distribution.jsonl"),
        "largest_partitions_jsonl": str(tmp_path / "largest_partitions.jsonl"),
        "safe_alias_report_json": str(tmp_path / "safe_alias_report.json"),
    }


def test_final_cluster_pipeline_paths_control_optional_outputs(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)

    paths = final_cluster_pipeline_paths(
        destination=tmp_path,
        manifest_json=tmp_path / "manifest.json",
        metrics_json=tmp_path / "metrics.json",
        partition_size_distribution_jsonl=tmp_path / "partition_size_distribution.jsonl",
        largest_partitions_jsonl=tmp_path / "largest_partitions.jsonl",
        safe_alias_report_json=None,
        output_files=files,
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )

    assert paths.cluster_assignments_jsonl == files.cluster_assignments_jsonl
    assert paths.sanitation_decisions_jsonl is None
    assert paths.related_evidence_jsonl is None
    assert paths.cluster_size_distribution_jsonl == files.cluster_size_distribution_jsonl
    assert paths.largest_clusters_jsonl == files.largest_clusters_jsonl
    assert "safe_alias_report_json" not in paths.as_dict()
    assert "sanitation_decisions_jsonl" not in paths.as_dict()
    assert "related_evidence_jsonl" not in paths.as_dict()


def test_final_cluster_pipeline_paths_include_enabled_optional_outputs(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)

    paths = final_cluster_pipeline_paths(
        destination=tmp_path,
        manifest_json=tmp_path / "manifest.json",
        metrics_json=tmp_path / "metrics.json",
        partition_size_distribution_jsonl=tmp_path / "partition_size_distribution.jsonl",
        largest_partitions_jsonl=tmp_path / "largest_partitions.jsonl",
        safe_alias_report_json=tmp_path / "safe_alias_report.json",
        output_files=files,
        skip_sanitation_rows=False,
        no_evidence_export=False,
    )

    assert paths.as_dict() == {
        "outdir": str(tmp_path.resolve()),
        "manifest_json": str(tmp_path / "manifest.json"),
        "metrics_json": str(tmp_path / "metrics.json"),
        "partition_size_distribution_jsonl": str(tmp_path / "partition_size_distribution.jsonl"),
        "largest_partitions_jsonl": str(tmp_path / "largest_partitions.jsonl"),
        "safe_alias_report_json": str(tmp_path / "safe_alias_report.json"),
        "cluster_assignments_jsonl": str(files.cluster_assignments_jsonl),
        "sanitation_decisions_jsonl": str(files.sanitation_decisions_jsonl),
        "related_evidence_jsonl": str(files.related_evidence_jsonl),
        "cluster_size_distribution_jsonl": str(files.cluster_size_distribution_jsonl),
        "largest_clusters_jsonl": str(files.largest_clusters_jsonl),
    }


def test_open_cluster_pipeline_writers_controls_optional_outputs(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)
    writers = open_cluster_pipeline_writers(
        files,
        skip_sanitation_rows=True,
        no_evidence_export=True,
    )
    try:
        writers.assignment_writer.write(
            {
                "doc_id": "doc-1",
                "cluster_id": "cluster-1",
                "cluster_size": 1,
                "source_doc_id": "",
            }
        )
    finally:
        writers.close()

    records = _read_jsonl(files.cluster_assignments_jsonl)
    assert records[0]["record_type"] == "cluster_assignment"
    assert [field for field in CLUSTER_ASSIGNMENT_FIELDS if field not in records[0]] == []
    assert not files.sanitation_decisions_jsonl.exists()
    assert not files.related_evidence_jsonl.exists()


def test_open_cluster_pipeline_writers_creates_empty_optional_jsonl(tmp_path: Path) -> None:
    files = cluster_pipeline_output_files(tmp_path)
    writers = open_cluster_pipeline_writers(
        files,
        skip_sanitation_rows=False,
        no_evidence_export=False,
    )
    writers.close()

    assert files.related_evidence_jsonl.exists()
    assert files.related_evidence_jsonl.read_text(encoding="utf-8") == ""
    assert files.sanitation_decisions_jsonl.exists()
    assert files.sanitation_decisions_jsonl.read_text(encoding="utf-8") == ""


def test_summary_singleton_cluster_row_leaves_canonical_count_blank() -> None:
    summary = DocumentSummary(
        doc_id="doc-1",
        min_sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        max_sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        normalized_subjects=("meeting logistics",),
        normalized_senders=("alice@example.com",),
        participant_keys=("email:alice@example.com",),
        message_count=3,
        distinct_day_count=1,
        is_promotional=False,
    )

    row = summary_singleton_cluster_row("cluster_000001", summary, MergeConfig())

    assert row["canonical_message_count"] == ""


def _document(doc_id: str, *, source_doc_id: str = "", subject: str = "Meeting", sender: str = "alice@example.com") -> EmailDocument:
    message = EmailMessage(
        row_id=f"row-{doc_id}",
        doc_id=doc_id,
        message_index=0,
        sent_at=datetime(2014, 1, 2, 12, 0, tzinfo=timezone.utc),
        subject=subject,
        sender=sender,
        body="Please confirm the meeting location tomorrow.",
    )
    return EmailDocument(
        doc_id=doc_id,
        messages=(message,),
        metadata={"source_doc_id": source_doc_id} if source_doc_id else {},
    )


def test_membership_cluster_row_preserves_runtime_schema_without_merge() -> None:
    config = MergeConfig()
    documents = (
        _document("doc-1", source_doc_id="source-a", subject="Beta", sender="bob@example.com"),
        _document("doc-2", source_doc_id="source-a", subject="Alpha", sender="alice@example.com"),
        _document("doc-3", source_doc_id="source-b", subject="Alpha", sender="alice@example.com"),
    )
    prepared_by_doc_id = {document.doc_id: prepare_document(document, config) for document in documents}
    cluster = DocumentClusterMembership(doc_ids=("doc-1", "doc-2", "doc-3"))

    row = membership_cluster_row("cluster_000002", cluster, prepared_by_doc_id)

    assert row == {
        "cluster_id": "cluster_000002",
        "cluster_size": 3,
        "message_count": 3,
        "canonical_message_count": "",
        "doc_ids": "doc-1 | doc-2 | doc-3",
        "source_doc_ids": "source-a | source-b",
        "top_subjects": "Alpha | Beta",
        "top_senders": "alice@example.com | bob@example.com",
    }


def _comparison(left_doc_id: str, right_doc_id: str, *, is_related: bool = True) -> DocumentComparison:
    return DocumentComparison(
        left_doc_id=left_doc_id,
        right_doc_id=right_doc_id,
        document_overlap=1.0 if is_related else 0.0,
        max_message_overlap=1.0 if is_related else 0.0,
        duplicate_links=1 if is_related else 0,
        thread_links=0,
        subject_overlap=is_related,
        sender_overlap=is_related,
        days_apart=0,
        is_related=is_related,
        reason="exact_duplicate" if is_related else "",
        reasons=("exact_duplicate",) if is_related else (),
        duplicate_reasons=("exact_duplicate",) if is_related else (),
    )


def test_limited_evidence_sink_respects_limit(tmp_path: Path) -> None:
    path = tmp_path / "evidence.jsonl"
    writer = JsonlEmitter(path, record_type="related_evidence", fieldnames=RELATED_EVIDENCE_FIELDS)
    sink = LimitedEvidenceSink(writer, limit=1)
    try:
        sink.observe(_comparison("doc-1", "doc-2"))
        sink.observe(_comparison("doc-3", "doc-4"))
    finally:
        writer.close()

    records = _read_jsonl(path)
    assert sink.rows_written == 1
    assert records[0]["record_type"] == "related_evidence"
    assert len(records) == 1


def test_limited_evidence_sink_ignores_unrelated_comparisons(tmp_path: Path) -> None:
    path = tmp_path / "evidence.jsonl"
    writer = JsonlEmitter(path, record_type="related_evidence", fieldnames=RELATED_EVIDENCE_FIELDS)
    sink = LimitedEvidenceSink(writer, limit=10)
    try:
        sink.observe(_comparison("doc-1", "doc-2", is_related=False))
    finally:
        writer.close()

    assert sink.rows_written == 0
    assert not path.exists()

from __future__ import annotations

from pathlib import Path

import pytest

from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_FIELDS,
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.assignments import build_linked_document_cluster_rows_from_cluster_assignments


def test_build_linked_document_cluster_rows_from_cluster_assignments_prefers_source_docs(tmp_path: Path) -> None:
    jsonl_path = tmp_path / "cluster_assignments.jsonl"
    write_jsonl_rows(
        jsonl_path,
        [
            {"cluster_id": "cluster-1", "doc_id": "doc-1", "source_doc_id": "", "cluster_size": 3},
            {"cluster_id": "cluster-1", "doc_id": "doc-2::sanitized:001", "source_doc_id": "doc-2", "cluster_size": 3},
            {"cluster_id": "cluster-1", "doc_id": "doc-3", "source_doc_id": "doc-3", "cluster_size": 3},
            {"cluster_id": "cluster-2", "doc_id": "solo-doc", "source_doc_id": "", "cluster_size": 1},
        ],
        record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
        fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
    )

    rows = build_linked_document_cluster_rows_from_cluster_assignments(jsonl_path)
    row_by_doc_id = {row["doc_id"]: row for row in rows}

    assert set(row_by_doc_id) == {"doc-1", "doc-2", "doc-2::sanitized:001", "doc-3"}
    assert row_by_doc_id["doc-2"]["linked_doc_ids"] == "doc-1 | doc-2 | doc-3"
    assert row_by_doc_id["doc-2::sanitized:001"]["linked_doc_ids"] == "doc-1 | doc-2 | doc-3"
    assert row_by_doc_id["doc-3"]["doc_count"] == 3


def test_build_linked_document_cluster_rows_reads_jsonl_assignment_directory(tmp_path: Path) -> None:
    write_jsonl_rows(
        tmp_path / "cluster_assignments.jsonl",
        [
            {"cluster_id": "jsonl-cluster", "doc_id": "doc-1", "source_doc_id": "", "cluster_size": 2},
            {"cluster_id": "jsonl-cluster", "doc_id": "doc-2", "source_doc_id": "", "cluster_size": 2},
        ],
        record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
        fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
    )

    rows = build_linked_document_cluster_rows_from_cluster_assignments(tmp_path)

    assert [row["doc_id"] for row in rows] == ["doc-1", "doc-2"]


def test_build_linked_document_cluster_rows_rejects_csv_assignments(tmp_path: Path) -> None:
    csv_path = tmp_path / "assignments.csv"
    csv_path.write_text("cluster_id,doc_id,source_doc_id,cluster_size\nold,doc,,1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="cluster assignment artifacts must be JSONL"):
        build_linked_document_cluster_rows_from_cluster_assignments(csv_path)

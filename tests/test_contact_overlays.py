from __future__ import annotations

import logging
from pathlib import Path

import pytest

from jmail_utils.search.contacts import discover_entity_table_source
from jmail_utils.search.clusters import (
    expand_doc_ids_with_linked_document_clusters,
    load_linked_document_cluster_rows,
    write_linked_document_cluster_rows,
)
from jmail_utils.search.contacts.tables import write_entity_table_records

def test_discover_entity_table_source_prefers_resolved_tables(tmp_path: Path) -> None:
    write_entity_table_records(
        tmp_path / "entity_group_mapping.jsonl",
        [{"group_id": "G1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com"}],
    )
    write_entity_table_records(
        tmp_path / "entity_group_summary.jsonl",
        [{"group_id": "G1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com", "group_total_occurrences": 3}],
    )
    write_entity_table_records(
        tmp_path / "entity_group_resolved_mapping.jsonl",
        [{"group_id": "G1", "root_group_id": "G1", "resolved_group_id": "RG1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com"}],
    )
    write_entity_table_records(
        tmp_path / "entity_group_resolved_summary.jsonl",
        [{"entity_id": "RG1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com", "group_total_occurrences": 3}],
    )

    source = discover_entity_table_source(tmp_path)

    assert source.resolved is True
    assert source.mapping_table.name == "entity_group_resolved_mapping.jsonl"
    assert source.summary_table.name == "entity_group_resolved_summary.jsonl"
    assert source.label == "resolved"


def test_discover_entity_table_source_accepts_resolved_jsonl_file_path(tmp_path: Path) -> None:
    write_entity_table_records(
        tmp_path / "entity_group_resolved_mapping.jsonl",
        [{"group_id": "JSONL", "root_group_id": "JSONL", "resolved_group_id": "JSONL", "canonical_name": "JSONL", "canonical_email": ""}],
    )
    write_entity_table_records(
        tmp_path / "entity_group_resolved_summary.jsonl",
        [{"entity_id": "JSONL", "canonical_name": "JSONL", "canonical_email": "", "group_total_occurrences": 1}],
    )

    source = discover_entity_table_source(tmp_path / "entity_group_resolved_mapping.jsonl")

    assert source.resolved is True
    assert source.mapping_table.name == "entity_group_resolved_mapping.jsonl"
    assert source.summary_table.name == "entity_group_resolved_summary.jsonl"



def test_discover_entity_table_source_falls_back_to_baseline_with_explicit_warning(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    write_entity_table_records(
        tmp_path / "entity_group_mapping.jsonl",
        [{"group_id": "G1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com"}],
    )
    write_entity_table_records(
        tmp_path / "entity_group_summary.jsonl",
        [{"group_id": "G1", "canonical_name": "Alice Example", "canonical_email": "alice@example.com", "group_total_occurrences": 3}],
    )

    caplog.set_level(logging.WARNING)
    source = discover_entity_table_source(tmp_path)

    assert source.resolved is False
    assert source.mapping_table.name == "entity_group_mapping.jsonl"
    assert source.summary_table.name == "entity_group_summary.jsonl"
    assert "Resolved participant entity tables are unavailable" in caplog.text
    assert "entity_group_resolved_mapping.jsonl" in caplog.text
    assert "entity_group_resolved_summary.jsonl" in caplog.text



def test_discover_entity_table_source_rejects_unknown_csv_path(tmp_path: Path) -> None:
    bogus_csv = tmp_path / "some_other_table.csv"
    bogus_csv.write_text("x\n1\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="Unsupported participant entity table path"):
        discover_entity_table_source(bogus_csv)



def test_linked_document_clusters_round_trip_and_expand(tmp_path: Path) -> None:
    output = tmp_path / "linked_document_clusters.jsonl"
    rows = [
        {
            "cluster_id": "cluster-000001",
            "doc_id": "doc-1",
            "linked_doc_ids": "doc-1 | doc-2 | doc-3",
            "doc_count": 3,
        },
        {
            "cluster_id": "cluster-000001",
            "doc_id": "doc-2",
            "linked_doc_ids": "doc-1 | doc-2 | doc-3",
            "doc_count": 3,
        },
        {
            "cluster_id": "cluster-000001",
            "doc_id": "doc-3",
            "linked_doc_ids": "doc-1 | doc-2 | doc-3",
            "doc_count": 3,
        },
    ]

    paths = write_linked_document_cluster_rows(rows, output)
    loaded = load_linked_document_cluster_rows(output)
    expanded = expand_doc_ids_with_linked_document_clusters(["doc-2", "doc-4"], output)

    assert paths.linked_document_clusters_path.exists()
    assert [row.doc_id for row in loaded] == ["doc-1", "doc-2", "doc-3"]
    assert expanded == ["doc-1", "doc-2", "doc-3", "doc-4"]


def test_linked_document_clusters_jsonl_round_trip_and_directory_preference(tmp_path: Path) -> None:
    jsonl_rows = [
        {
            "cluster_id": "jsonl-cluster",
            "doc_id": "jsonl-doc",
            "linked_doc_ids": ("jsonl-doc", "jsonl-peer"),
            "doc_count": 2,
        }
    ]
    paths = write_linked_document_cluster_rows(jsonl_rows, tmp_path / "linked_document_clusters.jsonl")

    loaded = load_linked_document_cluster_rows(tmp_path)
    expanded = expand_doc_ids_with_linked_document_clusters(["jsonl-doc"], tmp_path)

    assert paths.linked_document_clusters_path.name == "linked_document_clusters.jsonl"
    assert [row.doc_id for row in loaded] == ["jsonl-doc"]
    assert loaded[0].linked_doc_ids == ("jsonl-doc", "jsonl-peer")
    assert expanded == ["jsonl-doc", "jsonl-peer"]

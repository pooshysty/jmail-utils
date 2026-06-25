from __future__ import annotations

from pathlib import Path

from jmail_utils.parity.search import (
    compare_search_parity_snapshots,
    generate_search_parity_snapshot,
    load_search_parity_snapshot,
)


ROOT = Path(__file__).resolve().parents[1]


def test_search_parity_reference_matches_subset_fixture() -> None:
    generated = generate_search_parity_snapshot(
        ROOT / "tests/fixtures/search_parity_subset.parquet",
        entity_tables_dir=ROOT / "tests/fixtures/search_parity_maps",
        linked_document_clusters_path=ROOT / "tests/fixtures/search_parity_linked_document_clusters.jsonl",
    )
    reference = load_search_parity_snapshot(ROOT / "tests/fixtures/search_parity_reference.json")

    report = compare_search_parity_snapshots(generated, reference)

    assert report["checks"]["search_outputs_byte_identical"] is True


def test_search_parity_report_surfaces_order_drift() -> None:
    reference = {
        "fingerprint": "reference",
        "cases": [
            {
                "name": "case",
                "fingerprint": "reference-case",
                "output": {"row_ids": ["row-1", "row-2"], "doc_ids": ["doc-1", "doc-2"], "rows": []},
            }
        ],
    }
    generated = {
        "fingerprint": "generated",
        "cases": [
            {
                "name": "case",
                "fingerprint": "generated-case",
                "output": {"row_ids": ["row-2", "row-1"], "doc_ids": ["doc-2", "doc-1"], "rows": []},
            }
        ],
    }

    report = compare_search_parity_snapshots(generated, reference)

    assert report["byte_identical"] is False
    assert report["cases"]["case"]["row_order_identical"] is False
    assert report["cases"]["case"]["generated_only_row_ids"] == []
    assert report["cases"]["case"]["reference_only_row_ids"] == []

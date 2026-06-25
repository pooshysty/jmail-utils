from __future__ import annotations

from pathlib import Path

from jmail_utils.repair.entities.resolution import export_resolved_entity_tables
from jmail_utils.core.artifacts import (
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
)
from jmail_utils.parity.overrides import compare_overrides_to_resolved_maps, summarize_overrides
from jmail_utils.review.data.overrides import (
    ENTITY_GROUP_LINK_RECORD_TYPE,
    ENTITY_NAME_DECISION_RECORD_TYPE,
    write_override_records,
)
from jmail_utils.search.contacts.tables import read_entity_table_rows, write_entity_table_records


def test_parity_overrides_reproduces_resolved_maps(tmp_path: Path) -> None:
    maps = tmp_path / "maps"
    overrides = maps / "overrides"
    overrides.mkdir(parents=True)

    summary = [
        {
            "group_id": "G1",
            "canonical_name": "Alice Example",
            "canonical_email": "alice@example.com",
            "group_total_occurrences": "2",
            "group_examples": "Alice Example",
        },
        {
            "group_id": "G2",
            "canonical_name": "Alic Example",
            "canonical_email": "alic@example.com",
            "group_total_occurrences": "1",
            "group_examples": "Alic Example",
        },
    ]
    mapping = [
        {
            "group_id": "G1",
            "canonical_name": "Alice Example",
            "canonical_email": "alice@example.com",
            "raw_contact": "Alice Example",
            "display_name": "Alice Example",
            "observed_email": "",
            "occurrences": 2,
            "role_mix": "S:2/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.99,
            "evidence": "exact_full_name",
        },
        {
            "group_id": "G2",
            "canonical_name": "Alic Example",
            "canonical_email": "alic@example.com",
            "raw_contact": "Alic Example",
            "display_name": "Alic Example",
            "observed_email": "",
            "occurrences": 1,
            "role_mix": "S:1/R:0",
            "confidence_bucket": "medium",
            "confidence_score": 0.8,
            "evidence": "small_edit_distance",
        },
    ]

    write_entity_table_records(maps / "entity_group_summary.jsonl", summary, record_type=ENTITY_GROUP_SUMMARY_BASENAME)
    write_entity_table_records(maps / "entity_group_mapping.jsonl", mapping, record_type=ENTITY_GROUP_MAPPING_BASENAME)
    write_entity_table_records(
        maps / "entity_group_review_candidates.jsonl",
        mapping,
        record_type=ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    )
    write_override_records(
        overrides / "entity_names.jsonl",
        [
            {
                "schema_version": 1,
                "record_type": ENTITY_NAME_DECISION_RECORD_TYPE,
                "decision_type": "anchor",
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "",
                "legacy": {},
            },
        ],
    )
    write_override_records(
        overrides / "entity_group_links.jsonl",
        [
            {
                "schema_version": 1,
                "record_type": ENTITY_GROUP_LINK_RECORD_TYPE,
                "source_group_id": "G2",
                "source_canonical_name": "Alic Example",
                "source_canonical_email": "alic@example.com",
                "target_group_id": "G1",
                "target_canonical_name": "Alice Example",
                "target_canonical_email": "alice@example.com",
                "decision": "merge_into_root",
                "note": "",
                "created_at": "",
                "legacy": {},
            },
        ],
    )

    export_resolved_entity_tables(
        {"summary": summary, "mapping": mapping, "review": mapping},
        maps,
        overrides_dir=overrides,
    )
    assert read_entity_table_rows(maps / "entity_group_resolved_summary.jsonl")[0]["entity_id"] == "G1"

    report = compare_overrides_to_resolved_maps(tables_dir=maps, overrides_dir=overrides, reference_dir=maps)

    assert report["checks"]["resolved_maps_byte_identical"] is True
    assert report["generated_resolved"]["merged_entity_count"] == 1
    assert report["overrides"]["group_links"]["effective_source_group_count"] == 1


def test_summarize_overrides_reports_shadowed_rows(tmp_path: Path) -> None:
    overrides = tmp_path / "overrides"
    overrides.mkdir()
    summary = [
        {
            "group_id": "G1",
            "canonical_name": "Alice Example",
            "canonical_email": "alice@example.com",
            "group_total_occurrences": "1",
        }
    ]
    write_override_records(
        overrides / "entity_names.jsonl",
        [
            {
                "schema_version": 1,
                "record_type": ENTITY_NAME_DECISION_RECORD_TYPE,
                "decision_type": "anchor",
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "",
                "decision": "needs_review",
                "note": "",
                "created_at": "",
                "legacy": {},
            },
            {
                "schema_version": 1,
                "record_type": ENTITY_NAME_DECISION_RECORD_TYPE,
                "decision_type": "anchor",
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "",
                "legacy": {},
            },
        ],
    )
    write_override_records(overrides / "entity_group_links.jsonl", [])

    report = summarize_overrides(overrides, summary)

    assert report["names"]["shadowed_row_count"] == 1
    assert report["names"]["effective_anchor_decision_counts"] == {"confirm_anchor": 1}

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from jmail_utils.repair.entities.resolution import build_resolved_entity_tables
from jmail_utils.review.data.overrides import (
    ENTITY_GROUP_LINKS_JSONL_FILENAME,
    ENTITY_NAMES_JSONL_FILENAME,
    SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME,
    import_entity_override_csvs,
    load_entity_group_anchor_rows,
    load_entity_group_link_rows,
    load_entity_name_decision_rows,
    load_override_records,
)
from jmail_utils.search.contacts.email_audit import load_suspicious_email_terms


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _base_tables() -> dict[str, list[dict[str, object]]]:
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
            "occurrences": "2",
            "role_mix": "S:2/R:0",
            "confidence_bucket": "high",
            "confidence_score": "0.99",
            "evidence": "exact_full_name",
        },
        {
            "group_id": "G2",
            "canonical_name": "Alic Example",
            "canonical_email": "alic@example.com",
            "raw_contact": "Alic Example",
            "display_name": "Alic Example",
            "observed_email": "",
            "occurrences": "1",
            "role_mix": "S:1/R:0",
            "confidence_bucket": "medium",
            "confidence_score": "0.8",
            "evidence": "small_edit_distance",
        },
        {
            "group_id": "G2",
            "canonical_name": "Alic Example",
            "canonical_email": "alic@example.com",
            "raw_contact": "Bad Alias",
            "display_name": "Bad Alias",
            "observed_email": "",
            "occurrences": "1",
            "role_mix": "S:1/R:0",
            "confidence_bucket": "low",
            "confidence_score": "0.3",
            "evidence": "standalone_name_group",
        },
    ]
    return {"summary": summary, "mapping": mapping, "review": mapping}


def _write_legacy_overrides(overrides: Path) -> None:
    _write_csv(
        overrides / "names_overrides.csv",
        ["decision_type", "group_id", "canonical_name", "canonical_email", "raw_contact", "decision", "note", "created_at"],
        [
            {
                "decision_type": "anchor",
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "2026-06-01T00:00:00Z",
            },
            {
                "decision_type": "variant",
                "group_id": "G2",
                "canonical_name": "Alic Example",
                "canonical_email": "alic@example.com",
                "raw_contact": "Bad Alias",
                "decision": "reject_alias",
                "note": "noise",
                "created_at": "2026-06-01T00:01:00Z",
            },
        ],
    )
    _write_csv(
        overrides / "group_anchor_overrides.csv",
        ["group_id", "canonical_name", "canonical_email", "new_canonical_name", "new_canonical_email", "note", "created_at"],
        [
            {
                "group_id": "G2",
                "canonical_name": "Alic Example",
                "canonical_email": "alic@example.com",
                "new_canonical_name": "Alice Example",
                "new_canonical_email": "alice@example.com",
                "note": "repair alias",
                "created_at": "2026-06-01T00:02:00Z",
            }
        ],
    )
    _write_csv(
        overrides / "entity_group_links.csv",
        [
            "source_group_id",
            "source_canonical_name",
            "source_canonical_email",
            "target_group_id",
            "target_canonical_name",
            "target_canonical_email",
            "decision",
            "note",
            "created_at",
        ],
        [
            {
                "source_group_id": "G2",
                "source_canonical_name": "Alic Example",
                "source_canonical_email": "alic@example.com",
                "target_group_id": "G1",
                "target_canonical_name": "Alice Example",
                "target_canonical_email": "alice@example.com",
                "decision": "merge_into_root",
                "note": "same entity",
                "created_at": "2026-06-01T00:03:00Z",
            }
        ],
    )
    _write_csv(
        overrides / "suspicious_email_terms.csv",
        ["email", "decision", "note", "created_at"],
        [
            {"email": "first@example.test", "decision": "flag_suspicious", "note": "", "created_at": ""},
            {"email": "second@example.test", "decision": "flag_suspicious", "note": "", "created_at": ""},
            {"email": "first@example.test", "decision": "clear_flag", "note": "", "created_at": ""},
        ],
    )


def test_entity_override_csv_imports_to_jsonl_and_preserves_resolution_facts(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy_overrides"
    reviewed = tmp_path / "review" / "overrides"
    _write_legacy_overrides(legacy)

    paths = import_entity_override_csvs(legacy, reviewed)

    assert paths["entity_names"].name == ENTITY_NAMES_JSONL_FILENAME
    assert paths["entity_group_links"].name == ENTITY_GROUP_LINKS_JSONL_FILENAME
    assert paths["suspicious_email_terms"].name == SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME
    assert len(load_entity_name_decision_rows(reviewed)) == 2
    assert len(load_entity_group_anchor_rows(reviewed)) == 1
    assert len(load_entity_group_link_rows(reviewed)) == 1
    assert load_suspicious_email_terms(reviewed / SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME) == ("second@example.test",)

    tables = _base_tables()
    resolved = build_resolved_entity_tables(tables, reviewed)
    rows = {row["raw_contact"]: row for row in resolved["resolved_mapping"]}
    assert rows["Alic Example"]["resolved_group_id"] == "G1"
    assert rows["Bad Alias"]["is_active"] == "no"
    assert rows["Bad Alias"]["variant_decision"] == "reject_alias"
    assert resolved["resolved_summary"] == [
        {
            "entity_id": "G1",
            "canonical_name": "Alice Example",
            "canonical_email": "alice@example.com",
            "root_group_id": "G1",
            "source_group_count": 2,
            "source_group_ids": "G1 | G2",
            "source_canonical_names": "Alice Example | Alice Example",
            "active_row_count": 2,
            "inactive_row_count": 1,
            "group_total_occurrences": 3,
            "inactive_occurrences": 1,
            "group_examples": "Alice Example | Alic Example",
            "merge_basis": "manual_group_link",
        }
    ]


def test_override_jsonl_loader_rejects_malformed_and_invalid_records(tmp_path: Path) -> None:
    unsupported = tmp_path / "unsupported.jsonl"
    unsupported.write_text('{"schema_version": 1}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported record_type"):
        load_override_records(unsupported)

    malformed = tmp_path / "malformed.jsonl"
    malformed.write_text("not-json\n", encoding="utf-8")

    with pytest.raises(ValueError, match="malformed JSONL"):
        load_override_records(malformed)

    invalid = tmp_path / "invalid.jsonl"
    invalid.write_text(
        '{"schema_version": 1, "record_type": "entity_name_decision", "decision_type": "maybe", "decision": "x", "legacy": {}}\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing required fields"):
        load_override_records(invalid)

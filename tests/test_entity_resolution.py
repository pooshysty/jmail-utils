from __future__ import annotations

import csv
from pathlib import Path

from jmail_utils.repair.entities.resolution import (
    alias_maps_from_entity_mapping_rows,
    build_resolved_entity_tables,
    load_alias_maps_from_entity_mapping_table,
    load_safe_alias_maps_from_entity_mapping_table,
    safe_alias_maps_from_entity_mapping_rows,
)
from jmail_utils.review.data.overrides import (
    ENTITY_GROUP_ANCHOR_RECORD_TYPE,
    ENTITY_GROUP_LINK_RECORD_TYPE,
    ENTITY_NAME_DECISION_RECORD_TYPE,
    write_override_records,
)
from jmail_utils.search.contacts.tables import write_entity_table_records


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _reviewed_record(record_type: str, row: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": 1,
        "record_type": record_type,
        **row,
        "legacy": {},
    }


def _write_entity_name_overrides(
    overrides: Path,
    *,
    decisions: list[dict[str, object]] | None = None,
    anchors: list[dict[str, object]] | None = None,
) -> None:
    decisions = decisions or []
    anchors = anchors or []
    write_override_records(
        overrides / "entity_names.jsonl",
        [
            *(_reviewed_record(ENTITY_NAME_DECISION_RECORD_TYPE, row) for row in decisions),
            *(_reviewed_record(ENTITY_GROUP_ANCHOR_RECORD_TYPE, row) for row in anchors),
        ],
    )


def _write_entity_group_links(overrides: Path, rows: list[dict[str, object]]) -> None:
    write_override_records(
        overrides / "entity_group_links.jsonl",
        [_reviewed_record(ENTITY_GROUP_LINK_RECORD_TYPE, row) for row in rows],
    )



def _base_tables() -> dict[str, list[dict[str, object]]]:
    summary = [
        {
            "group_id": "G00001",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "group_total_occurrences": 100,
            "group_examples": "Jeffrey Epstein | Jeffrey E.",
        },
        {
            "group_id": "G00004",
            "canonical_name": "Jeffre Epstein",
            "canonical_email": "eevacation@gmail.com",
            "group_total_occurrences": 12,
            "group_examples": "Jeffre Epstein | Bad Alias",
        },
        {
            "group_id": "G00035",
            "canonical_name": "A. de Rothschild",
            "canonical_email": "ader@aderfam.ch",
            "group_total_occurrences": 200,
            "group_examples": "A. de Rothschild | ader@aderfam.ch",
        },
        {
            "group_id": "G00072",
            "canonical_name": "Ariane de Rothschild",
            "canonical_email": "perso@aderfam.ch",
            "group_total_occurrences": 150,
            "group_examples": "Ariane de Rothschild | perso@aderfam.ch",
        },
        {
            "group_id": "G03273",
            "canonical_name": "Amanda Gefter",
            "canonical_email": "newscientist@example.com",
            "group_total_occurrences": 10,
            "group_examples": "Amanda Gefter | Amanda Gefter <amanda@newscientist.com>",
        },
    ]
    mapping = [
        {
            "group_id": "G00001",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Jeffrey Epstein",
            "display_name": "Jeffrey Epstein",
            "observed_email": "",
            "occurrences": 90,
            "role_mix": "S:90/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.99,
            "evidence": "manual_name_alias",
        },
        {
            "group_id": "G00001",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Jeffrey Epstein <jeevacation@gmail.com>",
            "display_name": "Jeffrey Epstein",
            "observed_email": "jeevacation@gmail.com",
            "occurrences": 10,
            "role_mix": "S:10/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.995,
            "evidence": "direct_email_match",
        },
        {
            "group_id": "G00004",
            "canonical_name": "Jeffre Epstein",
            "canonical_email": "eevacation@gmail.com",
            "raw_contact": "Jeffre Epstein",
            "display_name": "Jeffre Epstein",
            "observed_email": "",
            "occurrences": 9,
            "role_mix": "S:9/R:0",
            "confidence_bucket": "medium",
            "confidence_score": 0.91,
            "evidence": "small_edit_distance",
        },
        {
            "group_id": "G00004",
            "canonical_name": "Jeffre Epstein",
            "canonical_email": "eevacation@gmail.com",
            "raw_contact": "Bad Alias",
            "display_name": "Bad Alias",
            "observed_email": "",
            "occurrences": 3,
            "role_mix": "S:3/R:0",
            "confidence_bucket": "low",
            "confidence_score": 0.4,
            "evidence": "standalone_name_group",
        },
        {
            "group_id": "G00035",
            "canonical_name": "A. de Rothschild",
            "canonical_email": "ader@aderfam.ch",
            "raw_contact": "A. de Rothschild",
            "display_name": "A. de Rothschild",
            "observed_email": "",
            "occurrences": 190,
            "role_mix": "S:190/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.99,
            "evidence": "exact_full_name",
        },
        {
            "group_id": "G00072",
            "canonical_name": "Ariane de Rothschild",
            "canonical_email": "perso@aderfam.ch",
            "raw_contact": "Ariane de Rothschild",
            "display_name": "Ariane de Rothschild",
            "observed_email": "",
            "occurrences": 140,
            "role_mix": "S:140/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.99,
            "evidence": "exact_full_name",
        },
        {
            "group_id": "G03273",
            "canonical_name": "Amanda Gefter",
            "canonical_email": "newscientist@example.com",
            "raw_contact": "Amanda Gefter <amanda@newscientist.com>",
            "display_name": "Amanda Gefter",
            "observed_email": "amanda@newscientist.com",
            "occurrences": 10,
            "role_mix": "S:10/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.99,
            "evidence": "exact_full_name",
        },
    ]
    return {"summary": summary, "mapping": mapping}



def test_same_canonical_email_merge_and_reject_alias(tmp_path: Path) -> None:
    overrides = tmp_path / "overrides"
    _write_entity_name_overrides(
        overrides,
        decisions=[
            {
                "decision_type": "anchor",
                "group_id": "G00001",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "2026-04-05T00:00:00+00:00",
            },
            {
                "decision_type": "anchor",
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "2026-04-05T00:01:00+00:00",
            },
            {
                "decision_type": "variant",
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "raw_contact": "Bad Alias",
                "decision": "reject_alias",
                "note": "noise",
                "created_at": "2026-04-05T00:02:00+00:00",
            },
        ],
        anchors=[
            {
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "new_canonical_name": "Jeffre Epstein",
                "new_canonical_email": "jeevacation@gmail.com",
                "note": "repair OCR email",
                "created_at": "2026-04-05T00:03:00+00:00",
            }
        ],
    )

    resolved = build_resolved_entity_tables(_base_tables(), overrides)
    rows = {row["raw_contact"]: row for row in resolved["resolved_mapping"]}

    assert rows["Jeffre Epstein"]["resolved_group_id"] == "G00001"
    assert rows["Jeffre Epstein"]["resolved_canonical_name"] == "Jeffrey Epstein"
    assert rows["Jeffre Epstein"]["resolved_canonical_email"] == "jeevacation@gmail.com"
    assert rows["Jeffre Epstein"]["effective_group_canonical_email"] == "jeevacation@gmail.com"
    assert rows["Jeffre Epstein"]["merge_basis"] == "same_canonical_email"

    assert rows["Bad Alias"]["resolved_group_id"] == "G00001"
    assert rows["Bad Alias"]["is_active"] == "no"
    assert rows["Bad Alias"]["variant_decision"] == "reject_alias"

    summary_rows = {row["entity_id"]: row for row in resolved["resolved_summary"]}
    assert summary_rows["G00001"]["active_row_count"] == 3
    assert summary_rows["G00001"]["inactive_row_count"] == 1
    assert summary_rows["G00001"]["group_total_occurrences"] == 109
    assert summary_rows["G00001"]["inactive_occurrences"] == 3



def test_manual_group_link_and_root_anchor_override(tmp_path: Path) -> None:
    overrides = tmp_path / "overrides"
    _write_entity_group_links(
        overrides,
        [
            {
                "source_group_id": "G00072",
                "source_canonical_name": "Ariane de Rothschild",
                "source_canonical_email": "perso@aderfam.ch",
                "target_group_id": "G00035",
                "target_canonical_name": "A. de Rothschild",
                "target_canonical_email": "ader@aderfam.ch",
                "decision": "merge_into_root",
                "note": "same entity",
                "created_at": "2026-04-05T00:00:00+00:00",
            }
        ],
    )
    _write_entity_name_overrides(
        overrides,
        anchors=[
            {
                "group_id": "G00035",
                "canonical_name": "A. de Rothschild",
                "canonical_email": "ader@aderfam.ch",
                "new_canonical_name": "Ariane de Rothschild",
                "new_canonical_email": "perso@aderfam.ch",
                "note": "promote better root anchor",
                "created_at": "2026-04-05T00:01:00+00:00",
            }
        ],
    )

    resolved = build_resolved_entity_tables(_base_tables(), overrides)
    rows = {row["raw_contact"]: row for row in resolved["resolved_mapping"]}

    assert rows["Ariane de Rothschild"]["resolved_group_id"] == "G00035"
    assert rows["Ariane de Rothschild"]["resolved_canonical_name"] == "Ariane de Rothschild"
    assert rows["Ariane de Rothschild"]["resolved_canonical_email"] == "perso@aderfam.ch"
    assert rows["Ariane de Rothschild"]["merge_basis"] == "manual_group_link"

    summary_rows = {row["entity_id"]: row for row in resolved["resolved_summary"]}
    assert summary_rows["G00035"]["source_group_count"] == 2
    assert summary_rows["G00035"]["canonical_name"] == "Ariane de Rothschild"
    assert summary_rows["G00035"]["canonical_email"] == "perso@aderfam.ch"



def test_override_rows_can_resolve_by_canonical_identity_when_group_ids_change(tmp_path: Path) -> None:
    overrides = tmp_path / "overrides"
    _write_entity_name_overrides(
        overrides,
        decisions=[
            {
                "decision_type": "anchor",
                "group_id": "G99999",
                "canonical_name": "Amanda Gefter",
                "canonical_email": "newscientist@example.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "old export id",
                "created_at": "2026-04-05T00:00:00+00:00",
            }
        ],
        anchors=[
            {
                "group_id": "G99999",
                "canonical_name": "Amanda Gefter",
                "canonical_email": "newscientist@example.com",
                "new_canonical_name": "Amanda Gefter",
                "new_canonical_email": "amanda@newscientist.com",
                "note": "old export id",
                "created_at": "2026-04-05T00:01:00+00:00",
            }
        ],
    )

    resolved = build_resolved_entity_tables(_base_tables(), overrides)
    rows = {row["raw_contact"]: row for row in resolved["resolved_mapping"]}
    amanda_row = rows["Amanda Gefter <amanda@newscientist.com>"]

    assert amanda_row["anchor_decision"] == "confirm_anchor"
    assert amanda_row["effective_group_canonical_email"] == "amanda@newscientist.com"
    assert amanda_row["resolved_canonical_email"] == "amanda@newscientist.com"



def test_alias_maps_from_resolved_mapping_skip_inactive_variants(tmp_path: Path) -> None:
    overrides = tmp_path / "overrides"
    _write_entity_name_overrides(
        overrides,
        decisions=[
            {
                "decision_type": "anchor",
                "group_id": "G00001",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "2026-04-05T00:00:00+00:00",
            },
            {
                "decision_type": "anchor",
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "raw_contact": "",
                "decision": "confirm_anchor",
                "note": "",
                "created_at": "2026-04-05T00:01:00+00:00",
            },
            {
                "decision_type": "variant",
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "raw_contact": "Bad Alias",
                "decision": "reject_alias",
                "note": "noise",
                "created_at": "2026-04-05T00:02:00+00:00",
            },
        ],
        anchors=[
            {
                "group_id": "G00004",
                "canonical_name": "Jeffre Epstein",
                "canonical_email": "eevacation@gmail.com",
                "new_canonical_name": "Jeffre Epstein",
                "new_canonical_email": "jeevacation@gmail.com",
                "note": "repair OCR email",
                "created_at": "2026-04-05T00:03:00+00:00",
            }
        ],
    )

    resolved = build_resolved_entity_tables(_base_tables(), overrides)
    email_aliases, sender_aliases = alias_maps_from_entity_mapping_rows(resolved["resolved_mapping"])

    assert email_aliases["eevacation@gmail.com"] == "jeevacation@gmail.com"
    assert sender_aliases["jeffre epstein"] == "jeffrey epstein"
    assert "bad alias" not in sender_aliases

    mapping_jsonl = tmp_path / "resolved_mapping.jsonl"
    write_entity_table_records(
        mapping_jsonl,
        resolved["resolved_mapping"],
        record_type="entity_group_resolved_mapping",
    )
    loaded_jsonl_email_aliases, loaded_jsonl_sender_aliases = load_alias_maps_from_entity_mapping_table(mapping_jsonl)
    assert loaded_jsonl_email_aliases == email_aliases
    assert loaded_jsonl_sender_aliases == sender_aliases



def test_safe_alias_maps_drop_conflicts_and_unsafe_variants(tmp_path: Path) -> None:
    rows = [
        {
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Jeffre Epstein",
            "display_name": "Jeffre Epstein",
            "observed_email": "jjeevacation@gmail.com",
            "occurrences": 9,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "J Epstein",
            "display_name": "J Epstein",
            "observed_email": "",
            "occurrences": 6,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "John Epstein",
            "resolved_canonical_email": "john.epstein@gmail.com",
            "canonical_name": "John Epstein",
            "canonical_email": "john.epstein@gmail.com",
            "raw_contact": "J Epstein",
            "display_name": "J Epstein",
            "observed_email": "",
            "occurrences": 5,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Jeffrey Epstein",
            "display_name": "Jeffrey Epstein",
            "observed_email": "jeevacationx@gmail.com",
            "occurrences": 5,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "Jeffrey Epstein Alt",
            "resolved_canonical_email": "jeevacation1@gmail.com",
            "canonical_name": "Jeffrey Epstein Alt",
            "canonical_email": "jeevacation1@gmail.com",
            "raw_contact": "Jeffrey Epstein Alt",
            "display_name": "Jeffrey Epstein Alt",
            "observed_email": "jeevacationx@gmail.com",
            "occurrences": 5,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "Amanda Gefter",
            "resolved_canonical_email": "newscientist@example.com",
            "canonical_name": "Amanda Gefter",
            "canonical_email": "newscientist@example.com",
            "raw_contact": "Amanda Gefter <amanda@newscientist.com>",
            "display_name": "Amanda Gefter",
            "observed_email": "amanda@newscientist.com",
            "occurrences": 10,
            "is_active": "yes",
        },
        {
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Assistant",
            "display_name": "Assistant",
            "observed_email": "assistant@gmail.com",
            "occurrences": 12,
            "is_active": "yes",
        },
    ]

    email_aliases, sender_aliases, report = safe_alias_maps_from_entity_mapping_rows(rows, min_occurrences=2)

    assert email_aliases["jjeevacation@gmail.com"] == "jeevacation@gmail.com"
    assert sender_aliases["jeffre epstein"] == "jeffrey epstein"
    assert "assistant@gmail.com" not in email_aliases
    assert "assistant" not in sender_aliases
    assert "amanda@newscientist.com" not in email_aliases
    assert "j epstein" not in sender_aliases
    assert "jeevacationx@gmail.com" not in email_aliases
    assert report.rejected_conflicting_email_aliases >= 1
    assert report.rejected_conflicting_sender_aliases >= 1
    assert report.rejected_unsafe_email_aliases >= 1
    assert report.rejected_unsafe_sender_aliases >= 1

    mapping_jsonl = tmp_path / "safe_mapping.jsonl"
    write_entity_table_records(mapping_jsonl, rows, record_type="entity_group_resolved_mapping")
    loaded_jsonl_email_aliases, loaded_jsonl_sender_aliases, loaded_jsonl_report = load_safe_alias_maps_from_entity_mapping_table(
        mapping_jsonl,
        min_occurrences=2,
    )
    assert loaded_jsonl_email_aliases == email_aliases
    assert loaded_jsonl_sender_aliases == sender_aliases
    assert loaded_jsonl_report.to_row() == report.to_row()

from __future__ import annotations

from pathlib import Path

import pytest

from jmail_utils.search.contacts import expand_contact_search_terms, load_contact_search_scopes, resolve_contact_matches
from jmail_utils.search.contacts.tables import write_entity_table_records


def _write_resolved_entity_tables(directory: Path, *, mapping_rows: list[dict[str, object]], summary_rows: list[dict[str, object]]) -> Path:
    write_entity_table_records(directory / "entity_group_resolved_mapping.jsonl", mapping_rows)
    write_entity_table_records(directory / "entity_group_resolved_summary.jsonl", summary_rows)
    return directory


def _default_entity_tables(directory: Path) -> Path:
    summary_rows = [
        {
            "entity_id": "GJE",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "root_group_id": "GJE",
            "source_group_count": 1,
            "source_group_ids": "GJE",
            "source_canonical_names": "Jeffrey Epstein",
            "active_row_count": 2,
            "inactive_row_count": 0,
            "group_total_occurrences": 42,
            "inactive_occurrences": 0,
            "group_examples": "Jeffrey Epstein <jeevacation@gmail.com> | J. Epstein <jeeproject@yahoo.com>",
            "merge_basis": "single_group",
        },
        {
            "entity_id": "GEB",
            "canonical_name": "Ehud Barak",
            "canonical_email": "ehbarak1@gmail.com",
            "root_group_id": "GEB",
            "source_group_count": 1,
            "source_group_ids": "GEB",
            "source_canonical_names": "Ehud Barak",
            "active_row_count": 1,
            "inactive_row_count": 0,
            "group_total_occurrences": 12,
            "inactive_occurrences": 0,
            "group_examples": "Ehud Barak <ehbarak1@gmail.com>",
            "merge_basis": "single_group",
        },
    ]
    mapping_rows = [
        {
            "group_id": "GJE",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeevacation@gmail.com",
            "raw_contact": "Jeffrey Epstein <jeevacation@gmail.com>",
            "display_name": "Jeffrey Epstein",
            "observed_email": "jeevacation@gmail.com",
            "email_status": "trusted_email",
            "occurrences": 25,
            "role_mix": "S:25/R:0",
            "confidence_bucket": "high",
            "confidence_score": 1.0,
            "evidence": "direct_email_match",
            "group_variant_count": 2,
            "group_total_occurrences": 42,
            "group_examples": "Jeffrey Epstein | J. Epstein",
            "effective_group_canonical_name": "Jeffrey Epstein",
            "effective_group_canonical_email": "jeevacation@gmail.com",
            "resolved_group_id": "GJE",
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "root_group_id": "GJE",
            "source_group_count": 1,
            "anchor_decision": "approved",
            "variant_decision": "approved",
            "is_active": "yes",
            "merge_basis": "single_group",
        },
        {
            "group_id": "GJE",
            "canonical_name": "Jeffrey Epstein",
            "canonical_email": "jeeproject@yahoo.com",
            "raw_contact": "J. Epstein <jeeproject@yahoo.com>",
            "display_name": "J. Epstein",
            "observed_email": "jeeproject@yahoo.com",
            "email_status": "trusted_email",
            "occurrences": 17,
            "role_mix": "S:17/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.98,
            "evidence": "direct_email_match",
            "group_variant_count": 2,
            "group_total_occurrences": 42,
            "group_examples": "Jeffrey Epstein | J. Epstein",
            "effective_group_canonical_name": "Jeffrey Epstein",
            "effective_group_canonical_email": "jeevacation@gmail.com",
            "resolved_group_id": "GJE",
            "resolved_canonical_name": "Jeffrey Epstein",
            "resolved_canonical_email": "jeevacation@gmail.com",
            "root_group_id": "GJE",
            "source_group_count": 1,
            "anchor_decision": "approved",
            "variant_decision": "approved",
            "is_active": "yes",
            "merge_basis": "single_group",
        },
        {
            "group_id": "GEB",
            "canonical_name": "Ehud Barak",
            "canonical_email": "ehbarak1@gmail.com",
            "raw_contact": "Ehud Bara <ehbarak1@gmail.com>",
            "display_name": "Ehud Bara",
            "observed_email": "ehbarak1@gmail.com",
            "email_status": "trusted_email",
            "occurrences": 12,
            "role_mix": "S:12/R:0",
            "confidence_bucket": "high",
            "confidence_score": 0.97,
            "evidence": "manual_name_alias",
            "group_variant_count": 1,
            "group_total_occurrences": 12,
            "group_examples": "Ehud Barak | Ehud Bara",
            "effective_group_canonical_name": "Ehud Barak",
            "effective_group_canonical_email": "ehbarak1@gmail.com",
            "resolved_group_id": "GEB",
            "resolved_canonical_name": "Ehud Barak",
            "resolved_canonical_email": "ehbarak1@gmail.com",
            "root_group_id": "GEB",
            "source_group_count": 1,
            "anchor_decision": "approved",
            "variant_decision": "approved",
            "is_active": "yes",
            "merge_basis": "single_group",
        },
    ]
    return _write_resolved_entity_tables(directory, mapping_rows=mapping_rows, summary_rows=summary_rows)



def test_resolve_contact_name_prefers_contact_scope(tmp_path: Path) -> None:
    tables_dir = _default_entity_tables(tmp_path / "maps")

    matches = resolve_contact_matches(tables_dir, ["Jeffrey Epstein"])

    assert matches
    assert matches[0].scope.scope_type == "contact"
    assert matches[0].scope.contact_id == "GJE"
    assert "jeeproject@yahoo.com" in matches[0].search_terms


def test_load_contact_search_scopes_from_jsonl_entity_tables(tmp_path: Path) -> None:
    tables_dir = _write_resolved_entity_tables(
        tmp_path / "maps",
        summary_rows=[
            {
                "entity_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "source_group_ids": "GJE",
                "source_canonical_names": "Jeffrey Epstein",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 25,
                "inactive_occurrences": 0,
                "group_examples": "Jeffrey Epstein",
                "merge_basis": "single_group",
            }
        ],
        mapping_rows=[
            {
                "group_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffrey Epstein <jeevacation@gmail.com>",
                "display_name": "Jeffrey Epstein",
                "observed_email": "jeevacation@gmail.com",
                "email_status": "trusted_email",
                "occurrences": 25,
                "role_mix": "S:25/R:0",
                "confidence_bucket": "high",
                "confidence_score": 1.0,
                "evidence": "direct_email_match",
                "group_variant_count": 1,
                "group_total_occurrences": 25,
                "group_examples": "Jeffrey Epstein",
                "effective_group_canonical_name": "Jeffrey Epstein",
                "effective_group_canonical_email": "jeevacation@gmail.com",
                "resolved_group_id": "GJE",
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "approved",
                "is_active": "yes",
                "merge_basis": "single_group",
            }
        ],
    )

    scopes = load_contact_search_scopes(tables_dir)
    matches = resolve_contact_matches(tables_dir, ["Jeffrey Epstein"])

    assert scopes[0].contact_id == "GJE"
    assert matches[0].scope.contact_id == "GJE"



def test_resolve_contact_name_prefers_canonical_exact_over_large_alias_bucket(tmp_path: Path) -> None:
    tables_dir = _write_resolved_entity_tables(
        tmp_path / "maps",
        summary_rows=[
            {
                "entity_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "source_group_ids": "GJE",
                "source_canonical_names": "Jeffrey Epstein",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 400000,
                "inactive_occurrences": 0,
                "group_examples": "Jeffrey Epstein | Ehud Barak | Lesley Groff",
                "merge_basis": "single_group",
            },
            {
                "entity_id": "GEB",
                "canonical_name": "Ehud Barak",
                "canonical_email": "ehbarak1@gmail.com",
                "root_group_id": "GEB",
                "source_group_count": 1,
                "source_group_ids": "GEB",
                "source_canonical_names": "Ehud Barak",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 2800,
                "inactive_occurrences": 0,
                "group_examples": "Ehud Barak | Ehud Bara",
                "merge_basis": "single_group",
            },
        ],
        mapping_rows=[
            {
                "group_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffrey Epstein <jeevacation@gmail.com>",
                "display_name": "Jeffrey Epstein",
                "observed_email": "jeevacation@gmail.com",
                "email_status": "trusted_email",
                "occurrences": 400000,
                "role_mix": "S:400000/R:0",
                "confidence_bucket": "high",
                "confidence_score": 1.0,
                "evidence": "direct_email_match",
                "group_variant_count": 1,
                "group_total_occurrences": 400000,
                "group_examples": "Jeffrey Epstein | Ehud Barak | Lesley Groff",
                "effective_group_canonical_name": "Jeffrey Epstein",
                "effective_group_canonical_email": "jeevacation@gmail.com",
                "resolved_group_id": "GJE",
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "approved",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
            {
                "group_id": "GEB",
                "canonical_name": "Ehud Barak",
                "canonical_email": "ehbarak1@gmail.com",
                "raw_contact": "Ehud Bara <ehbarak1@gmail.com>",
                "display_name": "Ehud Bara",
                "observed_email": "ehbarak1@gmail.com",
                "email_status": "trusted_email",
                "occurrences": 2800,
                "role_mix": "S:2800/R:0",
                "confidence_bucket": "high",
                "confidence_score": 0.97,
                "evidence": "manual_name_alias",
                "group_variant_count": 1,
                "group_total_occurrences": 2800,
                "group_examples": "Ehud Barak | Ehud Bara",
                "effective_group_canonical_name": "Ehud Barak",
                "effective_group_canonical_email": "ehbarak1@gmail.com",
                "resolved_group_id": "GEB",
                "resolved_canonical_name": "Ehud Barak",
                "resolved_canonical_email": "ehbarak1@gmail.com",
                "root_group_id": "GEB",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "approved",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
        ],
    )

    matches = resolve_contact_matches(tables_dir, ["Ehud Barak"])

    assert matches
    assert matches[0].scope.contact_id == "GEB"
    assert matches[0].scope.contact_canonical_name == "Ehud Barak"
    assert matches[0].matched_via == "contact_canonical_name_exact"



def test_resolve_contact_email_prefers_address_scope(tmp_path: Path) -> None:
    tables_dir = _default_entity_tables(tmp_path / "maps")

    matches = resolve_contact_matches(tables_dir, ["jeeproject@yahoo.com"])

    assert matches
    assert matches[0].scope.scope_type == "address"
    assert matches[0].scope.address_id == "GJE:jeeproject@yahoo.com"
    assert matches[0].scope.address_canonical_email == "jeeproject@yahoo.com"



def test_expand_contact_search_terms_includes_aliases_and_emails(tmp_path: Path) -> None:
    tables_dir = _default_entity_tables(tmp_path / "maps")

    expanded = expand_contact_search_terms(tables_dir, ["Ehud Bara"])

    assert expanded[0] == "Ehud Bara"
    assert "Ehud Barak" in expanded
    assert "ehbarak1@gmail.com" in expanded



def test_load_contact_search_scopes_orders_by_occurrence_then_name(tmp_path: Path) -> None:
    tables_dir = _default_entity_tables(tmp_path / "maps")

    scopes = load_contact_search_scopes(tables_dir)

    assert [scope.scope_id for scope in scopes[:3]] == ["GJE", "GJE:jeevacation@gmail.com", "GJE:jeeproject@yahoo.com"]


def test_expand_contact_search_terms_prioritizes_explicit_accept_alias_variants(tmp_path: Path) -> None:
    tables_dir = _write_resolved_entity_tables(
        tmp_path / "maps",
        summary_rows=[
            {
                "entity_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "source_group_ids": "GJE",
                "source_canonical_names": "Jeffrey Epstein",
                "active_row_count": 3,
                "inactive_row_count": 0,
                "group_total_occurrences": 100,
                "inactive_occurrences": 0,
                "group_examples": "Jeffrey Epstein",
                "merge_basis": "single_group",
            }
        ],
        mapping_rows=[
            {
                "group_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffrey Epstei",
                "display_name": "Jeffrey Epstei",
                "observed_email": "",
                "email_status": "",
                "occurrences": 30,
                "role_mix": "S:30/R:0",
                "confidence_bucket": "high",
                "confidence_score": 0.9,
                "evidence": "ocr_variant",
                "group_variant_count": 3,
                "group_total_occurrences": 100,
                "group_examples": "Jeffrey Epstei",
                "effective_group_canonical_name": "Jeffrey Epstein",
                "effective_group_canonical_email": "jeevacation@gmail.com",
                "resolved_group_id": "GJE",
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
            {
                "group_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffrey E stein",
                "display_name": "Jeffrey E stein",
                "observed_email": "",
                "email_status": "",
                "occurrences": 24,
                "role_mix": "S:24/R:0",
                "confidence_bucket": "high",
                "confidence_score": 0.9,
                "evidence": "ocr_variant",
                "group_variant_count": 3,
                "group_total_occurrences": 100,
                "group_examples": "Jeffrey E stein",
                "effective_group_canonical_name": "Jeffrey Epstein",
                "effective_group_canonical_email": "jeevacation@gmail.com",
                "resolved_group_id": "GJE",
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
            {
                "group_id": "GJE",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffrey / e / Epstein",
                "display_name": "Jeffrey / e / Epstein",
                "observed_email": "",
                "email_status": "",
                "occurrences": 12,
                "role_mix": "S:12/R:0",
                "confidence_bucket": "high",
                "confidence_score": 0.9,
                "evidence": "manual_alias",
                "group_variant_count": 3,
                "group_total_occurrences": 100,
                "group_examples": "Jeffrey / e / Epstein",
                "effective_group_canonical_name": "Jeffrey Epstein",
                "effective_group_canonical_email": "jeevacation@gmail.com",
                "resolved_group_id": "GJE",
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "root_group_id": "GJE",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "accept_alias",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
        ],
    )

    expanded = expand_contact_search_terms(
        tables_dir,
        ["Jeffrey Epstein"],
        max_terms_per_match=4,
    )

    assert expanded == (
        "Jeffrey Epstein",
        "jeevacation@gmail.com",
        "Jeffrey / e / Epstein",
        "Jeffrey Epstei",
    )



def test_accept_alias_only_prioritizes_the_explicit_variant_not_group_examples(tmp_path: Path) -> None:
    tables_dir = _write_resolved_entity_tables(
        tmp_path / "maps",
        summary_rows=[
            {
                "entity_id": "GALIAS",
                "canonical_name": "Alias Person",
                "canonical_email": "primary@example.com",
                "root_group_id": "GALIAS",
                "source_group_count": 1,
                "source_group_ids": "GALIAS",
                "source_canonical_names": "Alias Person",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 50,
                "inactive_occurrences": 0,
                "group_examples": "J <alias@example.com> | Jeffrey <alias@example.com>",
                "merge_basis": "single_group",
            }
        ],
        mapping_rows=[
            {
                "group_id": "GALIAS",
                "canonical_name": "Alias Person",
                "canonical_email": "primary@example.com",
                "raw_contact": "alias@example.com",
                "display_name": "",
                "observed_email": "alias@example.com",
                "email_status": "trusted_email",
                "occurrences": 50,
                "role_mix": "S:50/R:0",
                "confidence_bucket": "high",
                "confidence_score": 0.99,
                "evidence": "direct_email_match",
                "group_variant_count": 3,
                "group_total_occurrences": 50,
                "group_examples": "J <alias@example.com> | Jeffrey <alias@example.com>",
                "effective_group_canonical_name": "Alias Person",
                "effective_group_canonical_email": "primary@example.com",
                "resolved_group_id": "GALIAS",
                "resolved_canonical_name": "Alias Person",
                "resolved_canonical_email": "primary@example.com",
                "root_group_id": "GALIAS",
                "source_group_count": 1,
                "anchor_decision": "approved",
                "variant_decision": "accept_alias",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
        ],
    )

    expanded = expand_contact_search_terms(
        tables_dir,
        ["Alias Person"],
        max_terms_per_match=3,
    )

    assert expanded == (
        "Alias Person",
        "primary@example.com",
        "alias@example.com",
    )



def test_flat_entity_table_runtime_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Unsupported participant entity table path"):
        resolve_contact_matches(tmp_path / "flat_entity_table.csv", ["Jeffrey Epstein"])

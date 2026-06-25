from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from jmail_utils.cli.commands.audit import _cmd_audit_entity_emails
from jmail_utils.cli.parser import build_parser
from jmail_utils.core.artifacts import CANONICAL_EMAIL_REGISTRY_BASENAME
from jmail_utils.review.data.overrides import SUSPICIOUS_EMAIL_TERM_RECORD_TYPE, write_override_records
from jmail_utils.search.contacts.email_audit import audit_entity_email_terms, load_suspicious_email_terms
from jmail_utils.search.contacts.tables import write_entity_table_records

def _write_entity_tables(directory: Path, *, write_suspicious_terms: bool = True) -> Path:
    if write_suspicious_terms:
        write_override_records(
            directory / "suspicious_email_terms.jsonl",
            [
                {
                    "schema_version": 1,
                    "record_type": SUSPICIOUS_EMAIL_TERM_RECORD_TYPE,
                    "email": "ghislaine.maxwell@state.gov",
                    "decision": "flag_suspicious",
                    "note": "fixture source-review flag",
                    "created_at": "2026-06-07T00:00:00Z",
                    "legacy": {},
                }
            ],
        )
    write_entity_table_records(
        directory / "entity_group_resolved_summary.jsonl",
        [
            {
                "entity_id": "G1",
                "canonical_name": "Ghislaine Maxwell",
                "canonical_email": "ghislaine.maxwell@state.gov",
                "root_group_id": "G1",
                "source_group_count": 1,
                "source_group_ids": "G1",
                "source_canonical_names": "Ghislaine Maxwell",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 2,
                "inactive_occurrences": 0,
                "group_examples": "Ghislaine Maxwell <Ghislaine.Maxwell@state.gov>",
                "merge_basis": "single_group",
            },
            {
                "entity_id": "G2",
                "canonical_name": "Placeholder Person",
                "canonical_email": "placeholder@example.com",
                "root_group_id": "G2",
                "source_group_count": 1,
                "source_group_ids": "G2",
                "source_canonical_names": "Placeholder Person",
                "active_row_count": 1,
                "inactive_row_count": 0,
                "group_total_occurrences": 1,
                "inactive_occurrences": 0,
                "group_examples": "Placeholder Person <placeholder@example.com>",
                "merge_basis": "single_group",
            },
        ],
    )
    write_entity_table_records(
        directory / "entity_group_resolved_mapping.jsonl",
        [
            {
                "group_id": "G1",
                "canonical_name": "Ghislaine Maxwell",
                "canonical_email": "ghislaine.maxwell@state.gov",
                "raw_contact": "Ghislaine Maxwell <Ghislaine.Maxwell@state.gov>",
                "display_name": "Ghislaine Maxwell",
                "observed_email": "ghislaine.maxwell@state.gov",
                "email_status": "primary_email",
                "occurrences": 1,
                "role_mix": "S:0/R:1",
                "confidence_bucket": "high",
                "confidence_score": 0.97,
                "evidence": "exact_full_name",
                "group_variant_count": 1,
                "group_total_occurrences": 2,
                "group_examples": "Ghislaine Maxwell <Ghislaine.Maxwell@state.gov>",
                "effective_group_canonical_name": "Ghislaine Maxwell",
                "effective_group_canonical_email": "ghislaine.maxwell@state.gov",
                "resolved_group_id": "G1",
                "resolved_canonical_name": "Ghislaine Maxwell",
                "resolved_canonical_email": "ghislaine.maxwell@state.gov",
                "root_group_id": "G1",
                "source_group_count": 1,
                "anchor_decision": "confirm_anchor",
                "variant_decision": "",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
            {
                "group_id": "G2",
                "canonical_name": "Placeholder Person",
                "canonical_email": "placeholder@example.com",
                "raw_contact": "Placeholder Person <placeholder@example.com>",
                "display_name": "Placeholder Person",
                "observed_email": "placeholder@example.com",
                "email_status": "primary_email",
                "occurrences": 1,
                "role_mix": "S:1/R:0",
                "confidence_bucket": "low",
                "confidence_score": 0.55,
                "evidence": "email_only_group",
                "group_variant_count": 1,
                "group_total_occurrences": 1,
                "group_examples": "Placeholder Person <placeholder@example.com>",
                "effective_group_canonical_name": "Placeholder Person",
                "effective_group_canonical_email": "placeholder@example.com",
                "resolved_group_id": "G2",
                "resolved_canonical_name": "Placeholder Person",
                "resolved_canonical_email": "placeholder@example.com",
                "root_group_id": "G2",
                "source_group_count": 1,
                "anchor_decision": "",
                "variant_decision": "",
                "is_active": "yes",
                "merge_basis": "single_group",
            },
        ],
    )
    write_entity_table_records(
        directory / "canonical_email_registry.jsonl",
        [
            {
                "canonical_name": "Placeholder Person",
                "email": "placeholder@example.com",
                "email_status": "unresolved_email",
                "total_occurrences": 1,
                "distinct_name_count": 0,
                "top_name_share": 0.0,
                "top_names": "",
            }
        ],
        record_type=CANONICAL_EMAIL_REGISTRY_BASENAME,
    )
    return directory


def test_entity_email_audit_reports_maps_registry_and_runtime_scope_terms(tmp_path: Path) -> None:
    tables_dir = _write_entity_tables(tmp_path / "maps")

    payload = audit_entity_email_terms(tables_dir)
    rows = payload["rows"]
    row_keys = {(row["surface"], row["email"], row["issue_kinds"]) for row in rows}

    assert payload["distinct_email_count"] == 2
    assert payload["issue_kind_counts"]["placeholder_domain"] > 0
    assert payload["issue_kind_counts"]["suspicious_email"] > 0
    assert ("mapping", "ghislaine.maxwell@state.gov", "suspicious_email") in row_keys
    assert ("canonical_email_registry", "placeholder@example.com", "placeholder_domain") in row_keys
    assert ("search_scope", "placeholder@example.com", "placeholder_domain") in row_keys


def test_entity_email_audit_reads_jsonl_email_registry(tmp_path: Path) -> None:
    tables_dir = _write_entity_tables(tmp_path / "maps")
    write_entity_table_records(
        tables_dir / "canonical_email_registry.jsonl",
        [
            {
                "canonical_name": "JSONL Registry",
                "email": "jsonl-registry@example.com",
                "email_status": "unresolved_email",
                "total_occurrences": 1,
                "distinct_name_count": 1,
                "top_name_share": 1.0,
                "top_names": "JSONL Registry",
            }
        ],
        record_type=CANONICAL_EMAIL_REGISTRY_BASENAME,
    )

    payload = audit_entity_email_terms(tables_dir)
    row_keys = {(row["surface"], row["email"], row["issue_kinds"]) for row in payload["rows"]}

    assert ("canonical_email_registry", "jsonl-registry@example.com", "placeholder_domain") in row_keys


def test_suspicious_email_terms_loader_uses_last_row_wins(tmp_path: Path) -> None:
    path = tmp_path / "suspicious_email_terms.jsonl"
    write_override_records(
        path,
        [
            {"schema_version": 1, "record_type": SUSPICIOUS_EMAIL_TERM_RECORD_TYPE, "email": "first@example.test", "decision": "flag_suspicious", "note": "", "created_at": "", "legacy": {}},
            {"schema_version": 1, "record_type": SUSPICIOUS_EMAIL_TERM_RECORD_TYPE, "email": "second@example.test", "decision": "flag_suspicious", "note": "", "created_at": "", "legacy": {}},
            {"schema_version": 1, "record_type": SUSPICIOUS_EMAIL_TERM_RECORD_TYPE, "email": "first@example.test", "decision": "clear_flag", "note": "", "created_at": "", "legacy": {}},
        ],
    )

    assert load_suspicious_email_terms(path) == ("second@example.test",)


def test_suspicious_email_terms_loader_requires_file_by_default(tmp_path: Path) -> None:
    path = tmp_path / "missing_suspicious_email_terms.jsonl"

    with pytest.raises(FileNotFoundError, match="suspicious email terms file not found"):
        load_suspicious_email_terms(path)


def test_entity_email_audit_reports_missing_default_suspicious_terms(tmp_path: Path) -> None:
    tables_dir = _write_entity_tables(tmp_path / "maps", write_suspicious_terms=False)

    payload = audit_entity_email_terms(tables_dir)

    assert payload["suspicious_email_terms_exists"] is False
    assert payload["suspicious_email_terms_explicit"] is False
    assert "suspicious_email" not in payload["issue_kind_counts"]
    assert payload["issue_kind_counts"]["placeholder_domain"] > 0


def test_entity_email_audit_requires_explicit_suspicious_terms(tmp_path: Path) -> None:
    tables_dir = _write_entity_tables(tmp_path / "maps", write_suspicious_terms=False)
    missing_jsonl = tmp_path / "missing_suspicious_email_terms.jsonl"

    with pytest.raises(FileNotFoundError, match="suspicious_email_terms.jsonl"):
        audit_entity_email_terms(tables_dir, suspicious_email_terms=missing_jsonl)


def test_entity_email_audit_parser_smoke() -> None:
    args = build_parser().parse_args(
        [
            "audit",
            "entity-emails",
            "--entity-tables",
            "maps",
            "--out",
            "reports/entity_email_audit.json",
            "--rows-out",
            "reports/entity_email_rows.csv",
        ]
    )

    assert args.command == "audit"
    assert args.audit_command == "entity-emails"
    assert args.entity_tables == "maps"
    assert args.out == "reports/entity_email_audit.json"
    assert args.rows_out == "reports/entity_email_rows.csv"
    assert args.suspicious_email_terms is None


def test_entity_email_audit_command_stdout_is_json_without_output_path(tmp_path: Path, capsys) -> None:
    tables_dir = _write_entity_tables(tmp_path / "maps")
    rows_path = tmp_path / "rows.csv"

    result = _cmd_audit_entity_emails(
        argparse.Namespace(
            entity_tables=str(tables_dir),
            out=None,
            rows_out=str(rows_path),
            placeholder_domain=["example.com", "example.org", "example.net", "example.invalid"],
            suspicious_email=[],
            suspicious_email_terms=None,
        )
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["distinct_email_count"] == 2
    assert "entity_email_audit_rows_csv" not in captured.out
    assert "entity_email_audit_rows_csv" in captured.err
    assert rows_path.exists()

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from jmail_utils.repair.entities.group import (
    CandidateIndex,
    resolve_contact,
    build_candidate_names,
    build_email_registry,
    export_name_review_queues,
    parse_contact,
    write_entity_tables,
)
from jmail_utils.search.contacts.tables import read_entity_table_rows


_FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _parse_role_mix(value: str | None, occurrences: int) -> Counter[str]:
    roles: Counter[str] = Counter()
    if not value:
        roles["sender"] = occurrences
        return roles
    sender_part, recipient_part = value.split("/")
    roles["sender"] = int(sender_part.split(":", 1)[1])
    # The names pipeline collapses all recipient-side roles into a single R count in the CSV.
    roles["to"] = int(recipient_part.split(":", 1)[1])
    return roles


def _load_seed_catalog() -> dict[str, dict[str, object]]:
    seed_rows = json.loads((_FIXTURE_DIR / "name_seed_catalog.json").read_text(encoding="utf-8"))
    case_rows = json.loads((_FIXTURE_DIR / "name_cases.json").read_text(encoding="utf-8"))
    catalog: dict[str, dict[str, object]] = {}
    for row in [*seed_rows, *case_rows]:
        raw_contact = row["raw_contact"]
        occurrences = int(row["occurrences"])
        parsed = parse_contact(raw_contact)
        if raw_contact in catalog:
            catalog[raw_contact]["occurrences"] = int(catalog[raw_contact]["occurrences"]) + occurrences
            continue
        catalog[raw_contact] = {
            "raw_contact": raw_contact,
            "display_name": parsed.display_name or "",
            "normalized_name": parsed.normalized_name,
            "raw_email": parsed.raw_email or "",
            "canonical_email": parsed.canonical_email or "",
            "occurrences": occurrences,
            "roles": _parse_role_mix(row.get("role_mix"), occurrences),
        }
    return catalog


def _build_resolver_components() -> tuple[dict[str, dict[str, object]], CandidateIndex, dict[str, object]]:
    contact_catalog = _load_seed_catalog()
    candidate_names = build_candidate_names(contact_catalog, min_occurrences=5)
    candidate_index = CandidateIndex(candidate_names)
    email_registry = build_email_registry(contact_catalog, candidate_index)
    return contact_catalog, candidate_index, email_registry


def test_parse_contact_reorders_comma_names_and_strips_incomplete_angle_blocks() -> None:
    parsed = parse_contact('"=Farkas, Jonathan" <█████████>')
    assert parsed.display_name == "Jonathan Farkas"
    assert parsed.normalized_name == "jonathan farkas"

    parsed = parse_contact("Jonathan Farkas <j██████████")
    assert parsed.display_name == "Jonathan Farkas"
    assert parsed.normalized_name == "jonathan farkas"



def test_real_corpus_fixture_cases_resolve_to_expected_groups() -> None:
    _contact_catalog, candidate_index, email_registry = _build_resolver_components()
    case_rows = json.loads((_FIXTURE_DIR / "name_cases.json").read_text(encoding="utf-8"))

    for case in case_rows:
        parsed = parse_contact(case["raw_contact"])
        stat = {
            "raw_contact": case["raw_contact"],
            "display_name": parsed.display_name or "",
            "normalized_name": parsed.normalized_name,
            "raw_email": parsed.raw_email or "",
            "canonical_email": parsed.canonical_email or "",
            "occurrences": case["occurrences"],
            "roles": Counter({"sender": int(case["occurrences"])}),
        }
        resolved = resolve_contact(stat, candidate_index, email_registry)
        assert resolved.canonical_name == case["expected_canonical_name"], case["raw_contact"]
        assert resolved.confidence_bucket == case["expected_confidence_bucket"], case["raw_contact"]
        assert resolved.evidence == case["expected_evidence"], case["raw_contact"]



def test_direct_email_owner_is_high_confidence_and_shared_mailbox_stays_ambiguous() -> None:
    _contact_catalog, candidate_index, email_registry = _build_resolver_components()

    assert email_registry["jeevacation@gmail.com"].status == "trusted_override"
    assert email_registry["jeeproject@yahoo.com"].status == "ambiguous_shared_email"
    assert email_registry["lesley.jee@gmail.com"].status == "trusted_email"

    parsed = parse_contact("Jonathan Farkas <jeevacation@gmail.com>")
    stat = {
        "raw_contact": "Jonathan Farkas <jeevacation@gmail.com>",
        "display_name": parsed.display_name or "",
        "normalized_name": parsed.normalized_name,
        "raw_email": parsed.raw_email or "",
        "canonical_email": parsed.canonical_email or "",
        "occurrences": 1,
        "roles": Counter({"sender": 1}),
    }
    resolved = resolve_contact(stat, candidate_index, email_registry)
    assert resolved.canonical_name == "Jeffrey Epstein"
    assert resolved.confidence_bucket == "high"
    assert resolved.evidence == "direct_email_match"


def test_write_entity_tables_emits_jsonl_runtime_tables(tmp_path: Path) -> None:
    tables = {
        "mapping": [
            {
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "Alice Example <alice@example.com>",
            }
        ],
        "summary": [
            {
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "group_total_occurrences": 1,
            }
        ],
        "review": [
            {
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "Alic Example",
                "occurrences": 1,
            }
        ],
        "email_registry": [
            {
                "canonical_name": "Alice Example",
                "email": "alice@example.com",
                "email_status": "trusted_email",
            }
        ],
    }

    paths = write_entity_tables(tables, tmp_path)

    assert paths["mapping"].name == "entity_group_mapping.jsonl"
    assert paths["summary"].name == "entity_group_summary.jsonl"
    assert paths["review"].name == "entity_group_review_candidates.jsonl"
    assert paths["email_registry"].name == "canonical_email_registry.jsonl"
    assert read_entity_table_rows(paths["mapping"]) == [
        {
            "group_id": "G1",
            "canonical_name": "Alice Example",
            "canonical_email": "alice@example.com",
            "raw_contact": "Alice Example <alice@example.com>",
        }
    ]
    assert read_entity_table_rows(paths["review"])[0]["raw_contact"] == "Alic Example"
    assert read_entity_table_rows(paths["email_registry"])[0]["email"] == "alice@example.com"


def test_export_name_review_queues_emits_jsonl_review_surfaces(tmp_path: Path) -> None:
    tables = {
        "summary": [
            {
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "group_total_occurrences": 10,
                "review_rows": 1,
                "medium_mapped_rows": 1,
                "low_mapped_rows": 0,
                "high_mapped_rows": 1,
                "group_examples": "Alice Example",
            }
        ],
        "review": [
            {
                "group_id": "G1",
                "canonical_name": "Alice Example",
                "canonical_email": "alice@example.com",
                "raw_contact": "Alic Example",
                "display_name": "Alic Example",
                "observed_email": "",
                "email_status": "",
                "occurrences": 2,
                "confidence_bucket": "medium",
                "confidence_score": 0.8,
                "evidence": "small_edit_distance",
                "group_total_occurrences": 10,
                "group_examples": "Alice Example",
            }
        ],
    }

    paths = export_name_review_queues(tables, tmp_path)

    assert paths["anchor_queue"].name == "entity_group_anchor_queue.jsonl"
    assert paths["variant_queue"].name == "entity_group_review_queue.jsonl"
    assert read_entity_table_rows(paths["anchor_queue"])[0]["recommended_action"] == "confirm_anchor"
    assert read_entity_table_rows(paths["variant_queue"])[0]["raw_contact"] == "Alic Example"

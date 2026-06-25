"""Override parity helpers.

This module owns checks that baseline entity tables plus overrides reproduce resolved maps. It consumes tables and override directories and returns diff reports. It does not build raw entity groups from parquet or own general override validation."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import tempfile
from typing import Any, Mapping, Sequence

from jmail_utils.repair.entities.resolution import (
    build_group_summary_index,
    build_resolved_entity_tables,
    load_group_anchor_overrides,
    load_group_link_overrides,
    load_name_review_state,
    require_overrides_dir,
    resolve_group_id,
)
from jmail_utils.core.artifacts import (
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
    int_value,
    string_value,
)
from jmail_utils.parity.csv import compare_rows, sample_values
from jmail_utils.review.data.overrides import (
    ENTITY_GROUP_LINKS_JSONL_FILENAME,
    ENTITY_NAMES_JSONL_FILENAME,
    load_entity_group_anchor_rows,
    load_entity_group_link_rows,
    load_entity_name_decision_rows,
)
from jmail_utils.search.contacts.tables import read_entity_table_records, read_entity_table_rows, write_entity_table_records

def load_entity_group_tables(tables_dir: str | Path, *, prefix: str = "entity_group") -> dict[str, list[dict[str, object]]]:
    base = Path(tables_dir).expanduser().resolve()
    mapping_jsonl = base / f"{prefix}_mapping.jsonl"
    review_jsonl = base / f"{prefix}_review_candidates.jsonl"
    summary_jsonl = base / f"{prefix}_summary.jsonl"
    return {
        "mapping": read_entity_table_records(
            mapping_jsonl,
            record_type=ENTITY_GROUP_MAPPING_BASENAME,
        ),
        "review": read_entity_table_records(
            review_jsonl,
            record_type=ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
            missing_ok=True,
        ),
        "summary": read_entity_table_records(
            summary_jsonl,
            record_type=ENTITY_GROUP_SUMMARY_BASENAME,
        ),
    }


def _row_source(root: Path, jsonl_filename: str) -> Path:
    return root / jsonl_filename


def _summarize_key_counts(keys: Sequence[tuple[str, ...]], *, sample_limit: int = 10) -> dict[str, Any]:
    counts = Counter(keys)
    duplicate_keys = {key: count for key, count in counts.items() if count > 1}
    return {
        "effective_key_count": len(counts),
        "shadowed_row_count": sum(count - 1 for count in duplicate_keys.values()),
        "shadowed_key_count": len(duplicate_keys),
        "shadowed_key_sample": sample_values((" | ".join(key) for key in duplicate_keys), limit=sample_limit),
    }


def _analyze_names_overrides(overrides_dir: Path, summary_rows: Sequence[Mapping[str, object]], *, sample_limit: int) -> dict[str, Any]:
    rows = load_entity_name_decision_rows(overrides_dir, missing_ok=True)
    summary_index = build_group_summary_index(summary_rows)
    effective_keys: list[tuple[str, ...]] = []
    unresolved_rows = 0
    ignored_rows = 0
    decision_type_counts: Counter[str] = Counter()
    raw_decision_counts: Counter[str] = Counter()

    for row in rows:
        decision_type = string_value(row.get("decision_type"))
        decision = string_value(row.get("decision"))
        decision_type_counts[decision_type or "<blank>"] += 1
        raw_decision_counts[decision or "<blank>"] += 1
        group_id = resolve_group_id(
            row.get("group_id"),
            row.get("canonical_name"),
            row.get("canonical_email"),
            summary_index,
        )
        if not group_id:
            unresolved_rows += 1
            continue
        if decision_type == "anchor":
            effective_keys.append(("anchor", group_id))
        elif decision_type == "variant":
            raw_contact = string_value(row.get("raw_contact"))
            if not raw_contact:
                ignored_rows += 1
                continue
            effective_keys.append(("variant", group_id, raw_contact))
        else:
            ignored_rows += 1

    state = load_name_review_state(overrides_dir, summary_rows)
    return {
        "path": str(_row_source(overrides_dir, ENTITY_NAMES_JSONL_FILENAME).resolve()),
        "raw_row_count": len(rows),
        "raw_decision_type_counts": dict(sorted(decision_type_counts.items())),
        "raw_decision_counts": dict(sorted(raw_decision_counts.items())),
        "unresolved_row_count": unresolved_rows,
        "ignored_row_count": ignored_rows,
        **_summarize_key_counts(effective_keys, sample_limit=sample_limit),
        "effective_anchor_count": len(state.anchor_decisions),
        "effective_anchor_decision_counts": dict(sorted(Counter(state.anchor_decisions.values()).items())),
        "effective_variant_count": len(state.variant_decisions),
        "effective_variant_decision_counts": dict(sorted(Counter(state.variant_decisions.values()).items())),
    }


def _analyze_group_anchor_overrides(overrides_dir: Path, summary_rows: Sequence[Mapping[str, object]], *, sample_limit: int) -> dict[str, Any]:
    rows = load_entity_group_anchor_rows(overrides_dir, missing_ok=True)
    summary_index = build_group_summary_index(summary_rows)
    effective_keys: list[tuple[str, ...]] = []
    unresolved_rows = 0
    raw_rows_with_name = 0
    raw_rows_with_email = 0

    for row in rows:
        group_id = resolve_group_id(
            row.get("group_id"),
            row.get("canonical_name"),
            row.get("canonical_email"),
            summary_index,
        )
        if not group_id:
            unresolved_rows += 1
            continue
        if string_value(row.get("new_canonical_name")):
            raw_rows_with_name += 1
        if string_value(row.get("new_canonical_email")):
            raw_rows_with_email += 1
        effective_keys.append((group_id,))

    effective = load_group_anchor_overrides(overrides_dir, summary_rows)
    return {
        "path": str(_row_source(overrides_dir, ENTITY_NAMES_JSONL_FILENAME).resolve()),
        "raw_row_count": len(rows),
        "raw_rows_with_new_name": raw_rows_with_name,
        "raw_rows_with_new_email": raw_rows_with_email,
        "unresolved_row_count": unresolved_rows,
        **_summarize_key_counts(effective_keys, sample_limit=sample_limit),
        "effective_group_count": len(effective),
        "effective_groups_with_new_name": sum(1 for row in effective.values() if string_value(row.get("new_canonical_name"))),
        "effective_groups_with_new_email": sum(1 for row in effective.values() if string_value(row.get("new_canonical_email"))),
    }


def _analyze_group_link_overrides(overrides_dir: Path, summary_rows: Sequence[Mapping[str, object]], *, sample_limit: int) -> dict[str, Any]:
    rows = load_entity_group_link_rows(overrides_dir, missing_ok=True)
    summary_index = build_group_summary_index(summary_rows)
    effective_keys: list[tuple[str, ...]] = []
    unresolved_source_rows = 0
    unresolved_target_rows = 0
    raw_decision_counts: Counter[str] = Counter()

    for row in rows:
        decision = string_value(row.get("decision"))
        raw_decision_counts[decision or "<blank>"] += 1
        source_group_id = resolve_group_id(
            row.get("source_group_id"),
            row.get("source_canonical_name"),
            row.get("source_canonical_email"),
            summary_index,
        )
        if not source_group_id:
            unresolved_source_rows += 1
            continue
        target_group_id = resolve_group_id(
            row.get("target_group_id"),
            row.get("target_canonical_name"),
            row.get("target_canonical_email"),
            summary_index,
        )
        if not target_group_id:
            unresolved_target_rows += 1
        effective_keys.append((source_group_id,))

    effective = load_group_link_overrides(overrides_dir, summary_rows)
    effective_decisions = Counter(string_value(row.get("decision")) or "<blank>" for row in effective.values())
    return {
        "path": str(_row_source(overrides_dir, ENTITY_GROUP_LINKS_JSONL_FILENAME).resolve()),
        "raw_row_count": len(rows),
        "raw_decision_counts": dict(sorted(raw_decision_counts.items())),
        "unresolved_source_row_count": unresolved_source_rows,
        "unresolved_target_row_count": unresolved_target_rows,
        **_summarize_key_counts(effective_keys, sample_limit=sample_limit),
        "effective_source_group_count": len(effective),
        "effective_decision_counts": dict(sorted(effective_decisions.items())),
    }


def summarize_overrides(overrides_dir: str | Path, summary_rows: Sequence[Mapping[str, object]], *, sample_limit: int = 10) -> dict[str, Any]:
    root = require_overrides_dir(overrides_dir)
    names_rows = load_entity_name_decision_rows(root, missing_ok=True)
    anchor_rows = load_entity_group_anchor_rows(root, missing_ok=True)
    link_rows = load_entity_group_link_rows(root, missing_ok=True)
    files = {
        ENTITY_NAMES_JSONL_FILENAME: {
            "path": str(_row_source(root, ENTITY_NAMES_JSONL_FILENAME).resolve()),
            "present": _row_source(root, ENTITY_NAMES_JSONL_FILENAME).exists(),
            "raw_row_count": len(names_rows) + len(anchor_rows),
        },
        ENTITY_GROUP_LINKS_JSONL_FILENAME: {
            "path": str(_row_source(root, ENTITY_GROUP_LINKS_JSONL_FILENAME).resolve()),
            "present": _row_source(root, ENTITY_GROUP_LINKS_JSONL_FILENAME).exists(),
            "raw_row_count": len(link_rows),
        },
    }
    return {
        "overrides_dir": str(root),
        "files": files,
        "names": _analyze_names_overrides(root, summary_rows, sample_limit=sample_limit),
        "group_anchors": _analyze_group_anchor_overrides(root, summary_rows, sample_limit=sample_limit),
        "group_links": _analyze_group_link_overrides(root, summary_rows, sample_limit=sample_limit),
    }


def _resolved_stats(resolved_tables: Mapping[str, Sequence[Mapping[str, object]]]) -> dict[str, Any]:
    mapping_rows = list(resolved_tables.get("resolved_mapping", ()))
    summary_rows = list(resolved_tables.get("resolved_summary", ()))
    merge_basis_counts = Counter(string_value(row.get("merge_basis")) or "<blank>" for row in summary_rows)
    source_group_counts = [int_value(row.get("source_group_count")) for row in summary_rows]
    return {
        "resolved_mapping_row_count": len(mapping_rows),
        "resolved_entity_count": len(summary_rows),
        "active_mapping_row_count": sum(1 for row in mapping_rows if string_value(row.get("is_active")).lower() != "no"),
        "inactive_mapping_row_count": sum(1 for row in mapping_rows if string_value(row.get("is_active")).lower() == "no"),
        "mapping_rows_with_changed_group": sum(
            1 for row in mapping_rows if string_value(row.get("group_id")) != string_value(row.get("resolved_group_id"))
        ),
        "merged_entity_count": sum(1 for value in source_group_counts if value > 1),
        "max_source_group_count": max(source_group_counts or [0]),
        "merge_basis_counts": dict(sorted(merge_basis_counts.items())),
    }


def compare_overrides_to_resolved_maps(
    *,
    tables_dir: str | Path,
    overrides_dir: str | Path,
    reference_dir: str | Path | None = None,
    prefix: str = "entity_group",
    sample_limit: int = 10,
) -> dict[str, Any]:
    tables_root = Path(tables_dir).expanduser().resolve()
    reference_root = Path(reference_dir).expanduser().resolve() if reference_dir is not None else tables_root
    overrides_root = require_overrides_dir(overrides_dir)
    tables = load_entity_group_tables(tables_root, prefix=prefix)
    resolved_tables = build_resolved_entity_tables(tables, overrides_root)

    with tempfile.TemporaryDirectory(prefix="jmail_parity_overrides_") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        generated_mapping = write_entity_table_records(
            temp_dir / f"{prefix}_resolved_mapping.jsonl",
            resolved_tables.get("resolved_mapping", ()),
            record_type=ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
        )
        generated_summary = write_entity_table_records(
            temp_dir / f"{prefix}_resolved_summary.jsonl",
            resolved_tables.get("resolved_summary", ()),
            record_type=ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
        )
        reference_mapping = reference_root / f"{prefix}_resolved_mapping.jsonl"
        reference_summary = reference_root / f"{prefix}_resolved_summary.jsonl"
        mapping_report = compare_rows(
            generated_mapping,
            generated_rows=read_entity_table_rows(generated_mapping),
            reference_path=reference_mapping,
            reference_rows=read_entity_table_rows(reference_mapping) if reference_mapping.exists() else None,
            id_fields=("resolved_group_id", "raw_contact"),
        )
        summary_report = compare_rows(
            generated_summary,
            generated_rows=read_entity_table_rows(generated_summary),
            reference_path=reference_summary,
            reference_rows=read_entity_table_rows(reference_summary) if reference_summary.exists() else None,
            id_fields=("entity_id",),
        )

    mapping_byte_identical = bool(mapping_report.get("byte_identical"))
    summary_byte_identical = bool(summary_report.get("byte_identical"))
    return {
        "tables_dir": str(tables_root),
        "reference_dir": str(reference_root),
        "prefix": prefix,
        "baseline": {
            "mapping_row_count": len(tables.get("mapping", ())),
            "summary_row_count": len(tables.get("summary", ())),
            "review_row_count": len(tables.get("review", ())),
        },
        "overrides": summarize_overrides(overrides_root, tables.get("summary", ()), sample_limit=sample_limit),
        "generated_resolved": _resolved_stats(resolved_tables),
        "reference": {
            "resolved_mapping": mapping_report,
            "resolved_summary": summary_report,
        },
        "checks": {
            "resolved_mapping_byte_identical": mapping_byte_identical,
            "resolved_summary_byte_identical": summary_byte_identical,
            "resolved_maps_byte_identical": mapping_byte_identical and summary_byte_identical,
        },
    }

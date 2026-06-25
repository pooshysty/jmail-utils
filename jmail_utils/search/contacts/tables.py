"""Runtime participant entity table JSONL helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import (
    CANONICAL_EMAIL_REGISTRY_BASENAME,
    ENTITY_GROUP_ANCHOR_QUEUE_BASENAME,
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_REVIEW_QUEUE_BASENAME,
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
    pipe_join,
    string_value,
)

SCHEMA_VERSION = 1

ENTITY_TABLE_RECORD_TYPES_BY_BASENAME: dict[str, str] = {
    ENTITY_GROUP_MAPPING_BASENAME: ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME: ENTITY_GROUP_SUMMARY_BASENAME,
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME: ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME: ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME: ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_ANCHOR_QUEUE_BASENAME: ENTITY_GROUP_ANCHOR_QUEUE_BASENAME,
    ENTITY_GROUP_REVIEW_QUEUE_BASENAME: ENTITY_GROUP_REVIEW_QUEUE_BASENAME,
    CANONICAL_EMAIL_REGISTRY_BASENAME: CANONICAL_EMAIL_REGISTRY_BASENAME,
}
ENTITY_TABLE_BASENAMES: tuple[str, ...] = tuple(ENTITY_TABLE_RECORD_TYPES_BY_BASENAME)
ENTITY_TABLE_RECORD_TYPES: frozenset[str] = frozenset(ENTITY_TABLE_RECORD_TYPES_BY_BASENAME.values())

_METADATA_FIELDS = frozenset({"schema_version", "record_type"})
_ENTITY_GROUP_MAPPING_FIELDS: tuple[str, ...] = (
    "group_id",
    "canonical_name",
    "canonical_email",
    "raw_contact",
    "display_name",
    "observed_email",
    "email_status",
    "occurrences",
    "role_mix",
    "confidence_bucket",
    "confidence_score",
    "evidence",
    "group_variant_count",
    "group_total_occurrences",
    "group_examples",
)
_FIELD_ORDER_BY_RECORD_TYPE: dict[str, tuple[str, ...]] = {
    ENTITY_GROUP_MAPPING_BASENAME: _ENTITY_GROUP_MAPPING_FIELDS,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME: _ENTITY_GROUP_MAPPING_FIELDS,
    ENTITY_GROUP_SUMMARY_BASENAME: (
        "group_id",
        "canonical_name",
        "canonical_email",
        "group_variant_count",
        "group_total_occurrences",
        "group_examples",
        "high_mapped_rows",
        "medium_mapped_rows",
        "low_mapped_rows",
        "review_rows",
    ),
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME: (
        *_ENTITY_GROUP_MAPPING_FIELDS,
        "effective_group_canonical_name",
        "effective_group_canonical_email",
        "resolved_group_id",
        "resolved_canonical_name",
        "resolved_canonical_email",
        "root_group_id",
        "source_group_count",
        "anchor_decision",
        "variant_decision",
        "is_active",
        "merge_basis",
    ),
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME: (
        "entity_id",
        "canonical_name",
        "canonical_email",
        "root_group_id",
        "source_group_count",
        "source_group_ids",
        "source_canonical_names",
        "active_row_count",
        "inactive_row_count",
        "group_total_occurrences",
        "inactive_occurrences",
        "group_examples",
        "merge_basis",
    ),
    ENTITY_GROUP_ANCHOR_QUEUE_BASENAME: (
        "group_id",
        "canonical_name",
        "canonical_email",
        "group_total_occurrences",
        "review_rows",
        "high_mapped_rows",
        "medium_mapped_rows",
        "low_mapped_rows",
        "group_examples",
        "priority_score",
        "review_tier",
        "recommended_action",
    ),
    ENTITY_GROUP_REVIEW_QUEUE_BASENAME: (
        "group_id",
        "canonical_name",
        "canonical_email",
        "raw_contact",
        "display_name",
        "observed_email",
        "email_status",
        "occurrences",
        "confidence_bucket",
        "confidence_score",
        "evidence",
        "group_total_occurrences",
        "group_examples",
        "priority_score",
        "recommended_action",
    ),
    CANONICAL_EMAIL_REGISTRY_BASENAME: (
        "canonical_name",
        "email",
        "email_status",
        "total_occurrences",
        "distinct_name_count",
        "top_name_share",
        "top_names",
    ),
}


def _json_ready(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_ready(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return str(value)


def _row_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return pipe_join(value)
    if isinstance(value, Mapping):
        return json.dumps(_json_ready(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(value)


def _record_row(record: Mapping[str, object]) -> dict[str, str]:
    fields = _FIELD_ORDER_BY_RECORD_TYPE.get(string_value(record.get("record_type")), ())
    row: dict[str, str] = {}
    for field in fields:
        if field in record:
            row[field] = _row_cell(record[field])
    for key, value in record.items():
        field = str(key)
        if field in _METADATA_FIELDS or field in row:
            continue
        row[field] = _row_cell(value)
    return row


def entity_table_jsonl_path(directory: str | Path, basename: str) -> Path:
    if basename not in ENTITY_TABLE_RECORD_TYPES_BY_BASENAME:
        raise ValueError(f"unsupported participant entity table basename: {basename!r}")
    return Path(directory).expanduser().resolve() / f"{basename}.jsonl"


def entity_table_record_type_for_path(path: str | Path) -> str:
    basename = Path(path).stem
    try:
        return ENTITY_TABLE_RECORD_TYPES_BY_BASENAME[basename]
    except KeyError:
        raise ValueError(f"unsupported participant entity table path: {Path(path).expanduser().resolve()}") from None


def validate_entity_table_record(
    record: Mapping[str, object],
    *,
    line_number: int | None = None,
    record_type: str | None = None,
) -> None:
    prefix = f"line {line_number}: " if line_number is not None else ""
    actual_record_type = string_value(record.get("record_type"))
    if actual_record_type not in ENTITY_TABLE_RECORD_TYPES:
        raise ValueError(f"{prefix}unsupported record_type: {record.get('record_type')!r}")
    if record_type is not None and actual_record_type != record_type:
        raise ValueError(f"{prefix}expected record_type {record_type!r}, got {actual_record_type!r}")
    if record.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{prefix}unsupported schema_version: {record.get('schema_version')!r}")
    row_fields = [field for field in record if field not in _METADATA_FIELDS]
    if not row_fields:
        raise ValueError(f"{prefix}record must include runtime row fields")


def _read_entity_table_jsonl_records(
    path: str | Path,
    *,
    record_type: str | None = None,
    missing_ok: bool = False,
) -> list[dict[str, object]]:
    source = Path(path).expanduser().resolve()
    if not source.exists():
        if missing_ok:
            return []
        raise FileNotFoundError(f"participant entity table not found: {source}")
    if source.suffix.lower() != ".jsonl":
        raise ValueError(f"unsupported participant entity table format: {source}")

    if record_type is not None:
        expected_record_type = record_type
    else:
        try:
            expected_record_type = entity_table_record_type_for_path(source)
        except ValueError:
            expected_record_type = None
    records: list[dict[str, object]] = []
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                record = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {line_number}: malformed JSONL: {exc.msg}") from None
            if not isinstance(record, dict):
                raise ValueError(f"line {line_number}: JSONL record must be an object")
            validate_entity_table_record(record, line_number=line_number, record_type=expected_record_type)
            records.append(record)
    return records


def read_entity_table_records(
    path: str | Path,
    *,
    record_type: str | None = None,
    missing_ok: bool = False,
) -> list[dict[str, object]]:
    return [
        {str(key): value for key, value in record.items() if str(key) not in _METADATA_FIELDS}
        for record in _read_entity_table_jsonl_records(path, record_type=record_type, missing_ok=missing_ok)
    ]


def read_entity_table_rows(
    path: str | Path,
    *,
    record_type: str | None = None,
    missing_ok: bool = False,
) -> list[dict[str, str]]:
    return [
        _record_row(record)
        for record in _read_entity_table_jsonl_records(path, record_type=record_type, missing_ok=missing_ok)
    ]


def write_entity_table_records(
    path: str | Path,
    rows: Iterable[Mapping[str, object]],
    *,
    record_type: str | None = None,
) -> Path:
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    actual_record_type = record_type or entity_table_record_type_for_path(output)
    if actual_record_type not in ENTITY_TABLE_RECORD_TYPES:
        raise ValueError(f"unsupported participant entity table record_type: {actual_record_type!r}")
    with output.open("w", encoding="utf-8") as handle:
        for row in rows:
            record = {
                "schema_version": SCHEMA_VERSION,
                "record_type": actual_record_type,
            }
            record.update({str(key): _json_ready(value) for key, value in row.items() if key not in _METADATA_FIELDS})
            validate_entity_table_record(record, record_type=actual_record_type)
            handle.write(json.dumps(_json_ready(record), ensure_ascii=False, sort_keys=True))
            handle.write("\n")
    return output

__all__ = [
    "ENTITY_TABLE_BASENAMES",
    "ENTITY_TABLE_RECORD_TYPES",
    "ENTITY_TABLE_RECORD_TYPES_BY_BASENAME",
    "SCHEMA_VERSION",
    "entity_table_jsonl_path",
    "entity_table_record_type_for_path",
    "read_entity_table_records",
    "read_entity_table_rows",
    "validate_entity_table_record",
    "write_entity_table_records",
]

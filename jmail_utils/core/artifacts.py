"""Artifact paths, names, CSV helpers, and pipe-list helpers.

This module owns stable artifact filenames/default paths plus deterministic CSV
reading/writing helpers used by runtime maps, repair outputs, and parity reports. It
does not know about corpus schemas or repair/search semantics."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Mapping, Sequence

DEFAULT_PARQUET = Path(".workspace/data/emails.parquet")
DEFAULT_MAPS_DIR = Path("maps")
DEFAULT_REVIEW_DIR = Path("review")
DEFAULT_REVIEW_OVERRIDES_DIR = DEFAULT_REVIEW_DIR / "overrides"

LINKED_DOCUMENT_CLUSTERS_BASENAME = "linked_document_clusters"
DEFAULT_LINKED_DOCUMENT_CLUSTERS = DEFAULT_MAPS_DIR / f"{LINKED_DOCUMENT_CLUSTERS_BASENAME}.jsonl"

DEFAULT_ENTITY_GROUP_PREFIX = "entity_group"
CANONICAL_EMAIL_REGISTRY_BASENAME = "canonical_email_registry"
ENTITY_GROUP_MAPPING_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_mapping"
ENTITY_GROUP_SUMMARY_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_summary"
ENTITY_GROUP_RESOLVED_MAPPING_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_resolved_mapping"
ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_resolved_summary"
ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_review_candidates"
ENTITY_GROUP_REVIEW_QUEUE_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_review_queue"
ENTITY_GROUP_ANCHOR_QUEUE_BASENAME = f"{DEFAULT_ENTITY_GROUP_PREFIX}_anchor_queue"

DEFAULT_ENTITY_GROUP_MAPPING = DEFAULT_MAPS_DIR / f"{ENTITY_GROUP_MAPPING_BASENAME}.jsonl"
DEFAULT_ENTITY_GROUP_REVIEW = DEFAULT_MAPS_DIR / f"{ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME}.jsonl"
DEFAULT_ENTITY_GROUP_SUMMARY = DEFAULT_MAPS_DIR / f"{ENTITY_GROUP_SUMMARY_BASENAME}.jsonl"
DEFAULT_CANONICAL_EMAIL_REGISTRY = DEFAULT_MAPS_DIR / f"{CANONICAL_EMAIL_REGISTRY_BASENAME}.jsonl"
DEFAULT_ENTITY_GROUP_RESOLVED_MAPPING = DEFAULT_MAPS_DIR / f"{ENTITY_GROUP_RESOLVED_MAPPING_BASENAME}.jsonl"
DEFAULT_ENTITY_GROUP_RESOLVED_SUMMARY = DEFAULT_MAPS_DIR / f"{ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME}.jsonl"
DEFAULT_ENTITY_OVERRIDES_DIR = DEFAULT_REVIEW_OVERRIDES_DIR

DEFAULT_SEARCH_PARITY_FIXTURE = Path("tests/fixtures/search_parity_subset.parquet")
DEFAULT_SEARCH_PARITY_MAPS_DIR = Path("tests/fixtures/search_parity_maps")
DEFAULT_SEARCH_PARITY_LINKED_DOCUMENT_CLUSTERS = Path("tests/fixtures/search_parity_linked_document_clusters.jsonl")
DEFAULT_SEARCH_PARITY_REFERENCE = Path("tests/fixtures/search_parity_reference.json")


def string_value(value: object) -> str:
    """Return a stripped string while treating null-ish CSV values as empty."""

    if value is None:
        return ""
    text = str(value)
    if text.lower() == "nan":
        return ""
    return text.strip()


def int_value(value: object) -> int:
    """Parse an integer-ish CSV value, returning zero for blanks and invalid cells."""

    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        try:
            return int(float(string_value(value) or 0))
        except (TypeError, ValueError, OverflowError):
            return 0


def clean_term(value: str) -> str:
    return " ".join(str(value or "").split()).strip()


def dedupe_terms(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        term = clean_term(value)
        key = term.lower()
        if not term or key in seen:
            continue
        seen.add(key)
        ordered.append(term)
    return tuple(ordered)


def pipe_join(values: Iterable[object]) -> str:
    return " | ".join(str(value) for value in values if str(value))


def pipe_split(value: object) -> tuple[str, ...]:
    text = string_value(value)
    if not text:
        return ()
    return tuple(piece.strip() for piece in text.split("|") if piece.strip())


def read_csv_rows(path: str | Path, *, missing_ok: bool = False) -> list[dict[str, str]]:
    csv_path = Path(path).expanduser().resolve()
    if not csv_path.exists():
        if missing_ok:
            return []
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    if csv_path.stat().st_size == 0:
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [
            {str(key): ("" if value is None else str(value)) for key, value in row.items()}
            for row in reader
            if row is not None
        ]


def validate_csv_row_schema(
    row: Mapping[str, object],
    fieldnames: Sequence[str],
    *,
    path: str | Path,
) -> None:
    expected = {str(name) for name in fieldnames}
    actual = {str(key) for key in row.keys()}
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if not missing and not unexpected:
        return
    details: list[str] = []
    if missing:
        details.append(f"missing fields: {', '.join(missing)}")
    if unexpected:
        details.append(f"unexpected fields: {', '.join(unexpected)}")
    raise ValueError(f"CSV row schema mismatch for {Path(path).expanduser().resolve()}: {'; '.join(details)}")


def write_csv_rows(
    path: str | Path,
    rows: Iterable[Mapping[str, object]],
    *,
    fieldnames: Sequence[str] | None = None,
) -> Path:
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    materialized = list(rows)
    if not materialized:
        output.write_text("", encoding="utf-8")
        return output
    names = list(fieldnames or materialized[0].keys())
    for row in materialized:
        validate_csv_row_schema(row, names, path=output)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=names)
        writer.writeheader()
        for row in materialized:
            writer.writerow(row)
    return output

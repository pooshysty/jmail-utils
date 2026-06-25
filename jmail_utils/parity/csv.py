"""Legacy CSV and row-artifact parity comparison utilities.

This module owns byte and row comparison helpers for generated artifacts. CSV
comparison remains as a migration helper; structured runtime formats can use
``compare_rows`` with their own loaders.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import read_csv_rows


def sample_values(values: Iterable[object], *, limit: int = 10) -> list[str]:
    ordered = sorted({str(value) for value in values if str(value)})
    return ordered[:limit]


def artifact_md5(path: str | Path) -> str:
    md5 = hashlib.md5()
    with Path(path).expanduser().resolve().open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            md5.update(chunk)
    return md5.hexdigest()


def csv_md5(path: str | Path) -> str:
    return artifact_md5(path)


def row_key(row: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((str(key), "" if value is None else str(value)) for key, value in row.items()))


def id_keys(rows: Sequence[Mapping[str, object]], id_fields: Sequence[str]) -> set[str]:
    keys: set[str] = set()
    for row in rows:
        parts = [str(row.get(field) or "") for field in id_fields]
        if any(parts):
            keys.add(" | ".join(parts))
    return keys


def compare_rows(
    generated_path: str | Path,
    *,
    generated_rows: Sequence[Mapping[str, object]],
    reference_path: str | Path | None = None,
    reference_rows: Sequence[Mapping[str, object]] | None = None,
    id_fields: Sequence[str] = (),
) -> dict[str, Any]:
    generated = Path(generated_path).expanduser().resolve()
    generated_md5 = artifact_md5(generated)
    report: dict[str, Any] = {
        "generated_path": str(generated),
        "generated_row_count": len(generated_rows),
        "generated_md5": generated_md5,
    }

    if reference_path is None:
        report["reference_missing"] = True
        return report

    reference = Path(reference_path).expanduser().resolve()
    if not reference.exists():
        report["reference_missing"] = True
        report["reference_path"] = str(reference)
        return report

    reference_md5 = artifact_md5(reference)
    byte_identical = generated_md5 == reference_md5
    if reference_rows is None:
        raise ValueError("reference_rows is required when reference_path exists")
    report.update(
        {
            "reference_path": str(reference),
            "reference_row_count": len(reference_rows),
            "reference_md5": reference_md5,
            "byte_identical": byte_identical,
        }
    )

    if byte_identical:
        report.update(
            {
                "exact_row_overlap_count": len(generated_rows),
                "generated_only_row_count": 0,
                "reference_only_row_count": 0,
            }
        )
        if id_fields:
            generated_ids = id_keys(generated_rows, id_fields)
            report.update(
                {
                    "shared_id_count": len(generated_ids),
                    "generated_only_id_count": 0,
                    "reference_only_id_count": 0,
                    "generated_only_id_sample": [],
                    "reference_only_id_sample": [],
                }
            )
        return report

    generated_keys = {row_key(row) for row in generated_rows}
    reference_keys = {row_key(row) for row in reference_rows}
    report.update(
        {
            "exact_row_overlap_count": len(generated_keys & reference_keys),
            "generated_only_row_count": len(generated_keys - reference_keys),
            "reference_only_row_count": len(reference_keys - generated_keys),
        }
    )

    if id_fields:
        generated_ids = id_keys(generated_rows, id_fields)
        reference_ids = id_keys(reference_rows, id_fields)
        report.update(
            {
                "shared_id_count": len(generated_ids & reference_ids),
                "generated_only_id_count": len(generated_ids - reference_ids),
                "reference_only_id_count": len(reference_ids - generated_ids),
                "generated_only_id_sample": sample_values(generated_ids - reference_ids),
                "reference_only_id_sample": sample_values(reference_ids - generated_ids),
            }
        )

    return report


def compare_csv(
    generated_path: str | Path,
    *,
    reference_path: str | Path | None = None,
    id_fields: Sequence[str] = (),
) -> dict[str, Any]:
    generated_csv = Path(generated_path).expanduser().resolve()
    reference_rows = (
        read_csv_rows(Path(reference_path).expanduser().resolve())
        if reference_path is not None and Path(reference_path).expanduser().resolve().exists()
        else None
    )
    return compare_rows(
        generated_csv,
        generated_rows=read_csv_rows(generated_csv),
        reference_path=reference_path,
        reference_rows=reference_rows,
        id_fields=id_fields,
    )

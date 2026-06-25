from __future__ import annotations

import csv
from pathlib import Path

import pytest

from jmail_utils.repair.audit.reocr_ranker import load_seed_manifest, load_source_pdf_map
from jmail_utils.review.data.reocr import (
    import_reocr_pilot_manifest_csv,
    import_reocr_source_pdf_csv,
    load_reocr_pilot_candidate_records,
    load_reocr_records,
    load_reocr_source_pdf_records,
    reocr_source_pdf_record_from_csv_row,
    source_pdf_lookup_key,
    validate_reocr_records,
)


def test_reocr_jsonl_imports_source_map_and_pilot_manifest(tmp_path: Path) -> None:
    source_csv = tmp_path / "source_pdfs.csv"
    source_jsonl = tmp_path / "source_pdfs.jsonl"
    with source_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("doc_id", "source_pdf_url", "requires_mirror_lookup", "source_note_file"))
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "vol00009-efta00083075-pdf",
                "source_pdf_url": "https://filestein.com/pdf/852792",
                "requires_mirror_lookup": "false",
                "source_note_file": "manual.md",
            }
        )

    pilot_csv = tmp_path / "pilot.csv"
    pilot_jsonl = tmp_path / "pilot.jsonl"
    with pilot_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=(
                "doc_id",
                "source_pdf_url",
                "tier",
                "failure_mode",
                "expected_extraction_behavior",
                "validation_notes",
                "source_note_file",
                "requires_mirror_lookup",
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "EFTA01268347",
                "source_pdf_url": "https://filestein.com/pdf/3405",
                "tier": "tier1",
                "failure_mode": "Redacted On wrote boundary",
                "expected_extraction_behavior": "Segment visible boundary",
                "validation_notes": "source checked",
                "source_note_file": "manual.md",
                "requires_mirror_lookup": "false",
            }
        )

    import_reocr_source_pdf_csv(source_csv, source_jsonl)
    import_reocr_pilot_manifest_csv(pilot_csv, pilot_jsonl)

    source_records = load_reocr_source_pdf_records(source_jsonl)
    pilot_records = load_reocr_pilot_candidate_records(pilot_jsonl)
    assert source_records[0]["record_type"] == "reocr_pdf_source"
    assert source_records[0]["lookup_key"] == "efta00083075"
    assert source_records[0]["requires_mirror_lookup"] is False
    assert pilot_records[0]["record_type"] == "reocr_pilot_candidate"
    assert pilot_records[0]["tier"] == "tier1"

    source_map = load_source_pdf_map([source_jsonl])
    seed_manifest = load_seed_manifest(pilot_jsonl)
    assert source_pdf_lookup_key("vol00009-efta00083075-pdf") == "efta00083075"
    assert source_map["efta00083075"].source_pdf_url == "https://filestein.com/pdf/852792"
    assert seed_manifest["EFTA01268347"].tier == "tier1"
    assert seed_manifest["EFTA01268347"].source_pdf_url == "https://filestein.com/pdf/3405"


def test_reocr_jsonl_loader_rejects_invalid_records(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"record_type": "reocr_pdf_source"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="missing required fields"):
        load_reocr_records(bad)


def test_reocr_validator_rejects_duplicate_lookup_keys() -> None:
    record = reocr_source_pdf_record_from_csv_row(
        {
            "doc_id": "vol00009-efta00083075-pdf",
            "source_pdf_url": "https://filestein.com/pdf/852792",
            "requires_mirror_lookup": "false",
        },
        row_number=1,
    )
    duplicate = dict(record, doc_id="EFTA00083075")

    with pytest.raises(ValueError, match="duplicate reocr_pdf_source lookup_key: efta00083075"):
        validate_reocr_records([record, duplicate])

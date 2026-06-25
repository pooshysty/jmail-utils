from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "resolve_reocr_source_pdfs.py"
SPEC = importlib.util.spec_from_file_location("resolve_reocr_source_pdfs", SCRIPT_PATH)
assert SPEC is not None
resolver = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = resolver
SPEC.loader.exec_module(resolver)


def test_efta_document_id_normalizes_volume_wrapper() -> None:
    assert resolver.efta_document_id("vol00009-efta00083075-pdf") == "EFTA00083075"
    assert resolver.efta_document_id("EFTA02202116") == "EFTA02202116"


def test_parse_filestein_pdf_url_from_viewer_attribute() -> None:
    html = '<div id="viewer" data-pdf-url="/pdf/852792"></div>'

    assert resolver.parse_filestein_pdf_url(html) == "https://filestein.com/pdf/852792"


def test_iter_candidate_doc_ids_skips_existing_pdf_urls_and_dedupes_lookup_keys(tmp_path) -> None:
    candidates_csv = tmp_path / "ranked.csv"
    with candidates_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("doc_id", "source_pdf_url"))
        writer.writeheader()
        writer.writerow({"doc_id": "EFTA_A", "source_pdf_url": "https://filestein.com/pdf/1"})
        writer.writerow({"doc_id": "vol00009-efta00083075-pdf", "source_pdf_url": ""})
        writer.writerow({"doc_id": "EFTA00083075", "source_pdf_url": ""})
        writer.writerow({"doc_id": "EFTA_B", "source_pdf_url": ""})

    assert resolver.iter_candidate_doc_ids(candidates_csv) == ["vol00009-efta00083075-pdf", "EFTA_B"]


def test_merge_source_pdf_rows_preserves_existing_and_adds_new() -> None:
    existing_rows = [
        resolver.SourcePdfResolution("EFTA_A", "https://filestein.com/pdf/1", False, "manual"),
        resolver.SourcePdfResolution("EFTA_EMPTY", "", True, "manual"),
    ]
    new_rows = [
        resolver.SourcePdfResolution("EFTA_A", "https://filestein.com/pdf/999", False, "resolver"),
        resolver.SourcePdfResolution("EFTA_EMPTY", "https://filestein.com/pdf/2", False, "resolver"),
        resolver.SourcePdfResolution("vol00009-efta00083075-pdf", "https://filestein.com/pdf/852792", False, "resolver"),
        resolver.SourcePdfResolution("EFTA_UNRESOLVED", "", True, "resolver"),
    ]

    merged = resolver.merge_source_pdf_rows(existing_rows, new_rows)

    assert [row.doc_id for row in merged] == ["EFTA_A", "EFTA_EMPTY", "vol00009-efta00083075-pdf"]
    assert merged[0].source_pdf_url == "https://filestein.com/pdf/1"
    assert merged[1].source_pdf_url == "https://filestein.com/pdf/2"
    assert merged[2].source_pdf_url == "https://filestein.com/pdf/852792"


def test_read_and_write_source_pdf_resolution_rows_round_trip(tmp_path) -> None:
    path = tmp_path / "source_pdfs.csv"
    rows = [
        resolver.SourcePdfResolution("EFTA_A", "https://filestein.com/pdf/1", False, "manual"),
        resolver.SourcePdfResolution("EFTA_B", "", True, "resolver"),
    ]

    assert resolver.write_source_pdf_map(rows, path) == 2

    assert resolver.read_source_pdf_resolution_rows(path) == rows


def test_read_and_write_source_pdf_resolution_rows_jsonl_round_trip(tmp_path) -> None:
    path = tmp_path / "source_pdfs.jsonl"
    rows = [
        resolver.SourcePdfResolution("EFTA_A", "https://filestein.com/pdf/1", False, "manual"),
        resolver.SourcePdfResolution("EFTA_B", "", True, "resolver"),
    ]

    assert resolver.write_source_pdf_map(rows, path) == 2

    assert resolver.read_source_pdf_resolution_rows(path) == rows

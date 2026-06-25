#!/usr/bin/env python
"""Resolve Filestein raw PDF URLs for ranked DOJ re-OCR candidates."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from jmail_utils.repair.audit.reocr_ranker import load_source_pdf_map, source_pdf_lookup_key
from jmail_utils.review.data.reocr import (
    load_reocr_source_pdf_records,
    reocr_source_pdf_record_from_csv_row,
    write_reocr_records,
)

FILESTEIN_DOCUMENT_URL = "https://filestein.com/Document/{doc_id}"
FILESTEIN_BASE_URL = "https://filestein.com"
PDF_URL_RE = re.compile(r"""data-pdf-url=["'](?P<path>/pdf/\d+)["']""")
FIELDNAMES = ("doc_id", "source_pdf_url", "requires_mirror_lookup", "source_note_file")


@dataclass(frozen=True)
class SourcePdfResolution:
    doc_id: str
    source_pdf_url: str
    requires_mirror_lookup: bool
    source_note_file: str

    def to_csv_row(self) -> dict[str, object]:
        return {
            "doc_id": self.doc_id,
            "source_pdf_url": self.source_pdf_url,
            "requires_mirror_lookup": str(self.requires_mirror_lookup).lower(),
            "source_note_file": self.source_note_file,
        }


def efta_document_id(doc_id: str | None) -> str:
    """Return the public EFTA id to use for DOJ mirror lookup."""

    key = source_pdf_lookup_key(doc_id)
    return key.upper() if key.startswith("efta") else ""


def parse_filestein_pdf_url(html: str) -> str:
    match = PDF_URL_RE.search(html)
    if match is None:
        return ""
    return f"{FILESTEIN_BASE_URL}{match.group('path')}"


def fetch_filestein_document_html(doc_id: str, *, timeout: float) -> str:
    request = Request(
        FILESTEIN_DOCUMENT_URL.format(doc_id=doc_id),
        headers={"User-Agent": "jmail-utils-reocr-source-pdf-resolver/1.0"},
    )
    with urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def resolve_filestein_pdf_url(doc_id: str, *, timeout: float) -> str:
    efta_id = efta_document_id(doc_id)
    if not efta_id:
        return ""
    html = fetch_filestein_document_html(efta_id, timeout=timeout)
    return parse_filestein_pdf_url(html)


def iter_candidate_doc_ids(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        doc_ids: list[str] = []
        seen: set[str] = set()
        for row in reader:
            doc_id = str(row.get("doc_id", "") or "").strip()
            if not doc_id:
                continue
            if row.get("source_pdf_url"):
                continue
            key = source_pdf_lookup_key(doc_id)
            if key in seen:
                continue
            seen.add(key)
            doc_ids.append(doc_id)
    return doc_ids


def write_source_pdf_map(rows: list[SourcePdfResolution], path: Path) -> int:
    if path.suffix.lower() == ".jsonl":
        records = [
            reocr_source_pdf_record_from_csv_row(row.to_csv_row(), row_number=index)
            for index, row in enumerate(rows, start=1)
        ]
        write_reocr_records(path, records)
        return len(records)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row.to_csv_row())
    return len(rows)


def read_source_pdf_resolution_rows(path: Path) -> list[SourcePdfResolution]:
    if path.suffix.lower() == ".jsonl":
        return [
            SourcePdfResolution(
                doc_id=str(record.get("doc_id", "") or "").strip(),
                source_pdf_url=str(record.get("source_pdf_url", "") or "").strip(),
                requires_mirror_lookup=bool(record.get("requires_mirror_lookup")),
                source_note_file=str(record.get("source_note_file", "") or "").strip(),
            )
            for record in load_reocr_source_pdf_records(path)
            if str(record.get("doc_id", "") or "").strip()
        ]
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return [
            SourcePdfResolution(
                doc_id=str(row.get("doc_id", "") or "").strip(),
                source_pdf_url=str(row.get("source_pdf_url", "") or "").strip(),
                requires_mirror_lookup=str(row.get("requires_mirror_lookup", "") or "").lower() == "true",
                source_note_file=str(row.get("source_note_file", "") or "").strip(),
            )
            for row in reader
            if str(row.get("doc_id", "") or "").strip()
        ]


def merge_source_pdf_rows(
    existing_rows: list[SourcePdfResolution],
    new_rows: list[SourcePdfResolution],
) -> list[SourcePdfResolution]:
    merged: list[SourcePdfResolution] = []
    index_by_key: dict[str, int] = {}

    for row in existing_rows:
        key = source_pdf_lookup_key(row.doc_id)
        if key in index_by_key:
            continue
        index_by_key[key] = len(merged)
        merged.append(row)

    for row in new_rows:
        if not row.source_pdf_url:
            continue
        key = source_pdf_lookup_key(row.doc_id)
        if key in index_by_key:
            existing_index = index_by_key[key]
            if not merged[existing_index].source_pdf_url:
                merged[existing_index] = row
            continue
        index_by_key[key] = len(merged)
        merged.append(row)

    return merged


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", required=True, help="Ranked re-OCR candidate CSV.")
    parser.add_argument("--existing-map", action="append", default=[], help="Existing source-PDF map CSV/JSONL to skip.")
    parser.add_argument("--out", required=True, help="Resolved source-PDF map output CSV/JSONL.")
    parser.add_argument("--limit", type=int, default=25, help="Maximum unresolved candidate docs to query.")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout per document, in seconds.")
    parser.add_argument("--note-file", default="resolver:filestein", help="source_note_file value for resolved rows.")
    parser.add_argument(
        "--update-map",
        default=None,
        help="Optional source-PDF map CSV/JSONL to update in place with newly resolved rows.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    existing = load_source_pdf_map([Path(path) for path in args.existing_map])
    candidate_doc_ids = [
        doc_id
        for doc_id in iter_candidate_doc_ids(Path(args.candidates))
        if source_pdf_lookup_key(doc_id) not in existing
    ][: max(0, args.limit)]

    resolved_rows: list[SourcePdfResolution] = []
    for doc_id in candidate_doc_ids:
        efta_id = efta_document_id(doc_id)
        if not efta_id:
            resolved_rows.append(
                SourcePdfResolution(
                    doc_id=doc_id,
                    source_pdf_url="",
                    requires_mirror_lookup=True,
                    source_note_file=args.note_file,
                )
            )
            continue
        try:
            source_pdf_url = resolve_filestein_pdf_url(efta_id, timeout=args.timeout)
        except (HTTPError, URLError, TimeoutError) as exc:
            print(f"warning: failed to resolve {efta_id}: {exc}", file=sys.stderr)
            source_pdf_url = ""
        resolved_rows.append(
            SourcePdfResolution(
                doc_id=efta_id,
                source_pdf_url=source_pdf_url,
                requires_mirror_lookup=not bool(source_pdf_url),
                source_note_file=args.note_file,
            )
        )

    count = write_source_pdf_map(resolved_rows, Path(args.out))
    updated_count = 0
    if args.update_map:
        update_path = Path(args.update_map)
        existing_rows = read_source_pdf_resolution_rows(update_path) if update_path.exists() else []
        updated_count = write_source_pdf_map(merge_source_pdf_rows(existing_rows, resolved_rows), update_path)
    print(f"source_pdf_map_csv: {Path(args.out).resolve()}")
    print(f"source_pdf_rows: {count}")
    print(f"source_pdf_resolved_rows: {sum(1 for row in resolved_rows if row.source_pdf_url)}")
    print(f"source_pdf_unresolved_rows: {sum(1 for row in resolved_rows if not row.source_pdf_url)}")
    if args.update_map:
        print(f"source_pdf_updated_map_csv: {Path(args.update_map).resolve()}")
        print(f"source_pdf_updated_map_rows: {updated_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

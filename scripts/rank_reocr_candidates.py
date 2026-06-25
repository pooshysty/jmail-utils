#!/usr/bin/env python
"""Build a doc-level smart re-OCR candidate queue from split-audit CSVs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jmail_utils.repair.audit.reocr_ranker import (
    DEFAULT_SOURCE_KEYS,
    load_seed_manifest,
    load_source_pdf_map,
    rank_reocr_candidates,
    summarize_candidates,
    write_ranked_candidates,
    write_summary,
    write_summary_to_handle,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-csv", action="append", default=[], help="Split-audit CSV path. May be repeated.")
    parser.add_argument(
        "--artifact-csv",
        action="append",
        default=[],
        help="Residual body-artifact CSV path. May be repeated.",
    )
    parser.add_argument(
        "--cluster-delta-csv",
        action="append",
        default=[],
        help="Doc-level linked-cluster delta CSV path. May be repeated.",
    )
    parser.add_argument("--seed-manifest", default=None, help="Optional source-backed pilot manifest JSONL or legacy CSV.")
    parser.add_argument(
        "--source-pdf-map",
        action="append",
        default=[],
        help="JSONL or legacy CSV with known raw PDF mirrors. May be repeated.",
    )
    parser.add_argument("--out", required=True, help="Ranked candidate CSV output path.")
    parser.add_argument("--summary", default=None, help="Optional JSON summary output path.")
    parser.add_argument("--limit", type=int, default=None, help="Optional maximum rows to write.")
    parser.add_argument(
        "--source-key",
        action="append",
        default=[],
        help=f"Source key to include. Defaults to {', '.join(DEFAULT_SOURCE_KEYS)}.",
    )
    parser.add_argument(
        "--include-unknown-source",
        action="store_true",
        help="Also include rows whose split-audit source_key is blank or unknown.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.audit_csv and not args.artifact_csv and not args.cluster_delta_csv:
        parser.error("at least one --audit-csv, --artifact-csv, or --cluster-delta-csv is required")

    seed_manifest = load_seed_manifest(Path(args.seed_manifest)) if args.seed_manifest else {}
    source_pdf_map = load_source_pdf_map([Path(path) for path in args.source_pdf_map])
    candidates = rank_reocr_candidates(
        [Path(path) for path in args.audit_csv],
        artifact_csv_paths=[Path(path) for path in args.artifact_csv],
        cluster_delta_csv_paths=[Path(path) for path in args.cluster_delta_csv],
        seed_manifest=seed_manifest,
        source_pdf_map=source_pdf_map,
        source_keys=tuple(args.source_key) if args.source_key else DEFAULT_SOURCE_KEYS,
        include_unknown_source=args.include_unknown_source,
    )
    written_count = write_ranked_candidates(candidates, Path(args.out), limit=args.limit)
    summary = summarize_candidates(candidates, written_count=written_count)
    if args.summary:
        write_summary(summary, Path(args.summary))
    else:
        write_summary_to_handle(summary, sys.stdout)
    print(f"ranked_reocr_candidates_csv: {Path(args.out).resolve()}")
    print(f"ranked_reocr_candidate_docs: {len(candidates)}")
    print(f"ranked_reocr_written_docs: {written_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

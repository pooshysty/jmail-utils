#!/usr/bin/env python
"""Export source-ready smart re-OCR candidates from a ranked candidate CSV."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


OUTPUT_FIELDNAMES = (
    "source_ready_rank",
    "ranker_rank",
    "doc_id",
    "score",
    "corpus_priority_tier",
    "source_pdf_url",
    "jmail_url",
    "review_focus",
    "expected_extraction_behavior",
    "possible_missing_rows",
    "high_rows",
    "medium_rows",
    "artifact_rows",
    "artifact_matches",
    "cluster_delta_rows",
    "cluster_added_links",
    "cluster_removed_links",
    "top_reason_codes",
    "score_reasons",
    "artifact_patterns",
    "cluster_delta_reasons",
    "sample_subject",
    "sample_sender",
    "in_seed_manifest",
    "seed_tier",
)


GENERATED_ARTIFACT_PATTERNS = {
    "key_information",
    "this_is_email",
    "image_is_email",
    "image_is_not_chart",
    "not_chart",
    "image_contains",
    "image_displays",
    "context_summary",
    "email_number_summary",
    "topics_discussed",
}


def _split_pipe(value: str | None) -> set[str]:
    if not value:
        return set()
    return {part.strip() for part in value.split("|") if part.strip()}


def _truthy(value: object) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _int(value: object) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _float(value: object) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _ascii_text(value: object) -> str:
    text = str(value or "")
    text = text.replace("\u2588", "[redacted]")
    return text.encode("ascii", "replace").decode("ascii")


def review_focus(row: dict[str, str]) -> str:
    reason_codes = _split_pipe(row.get("top_reason_codes"))
    score_reasons = _split_pipe(row.get("score_reasons"))
    artifact_patterns = _split_pipe(row.get("artifact_patterns"))
    focus: list[str] = []

    if _int(row.get("cluster_delta_rows")):
        focus.append("linked_cluster_delta_review")
    if _int(row.get("artifact_rows")):
        if score_reasons & {"generated_summary_residue", "analytical_summary_residue"}:
            focus.append("generated_summary_residue_review")
        elif artifact_patterns & GENERATED_ARTIFACT_PATTERNS:
            focus.append("generated_summary_residue_review")
        else:
            focus.append("visual_or_attachment_artifact_review")
    if reason_codes & {
        "gmail_on_wrote_marker",
        "multiple_gmail_on_wrote_markers",
        "redacted_sender_on_wrote_marker",
        "line_continued_on_wrote_marker",
        "inline_ocr_on_wrote_marker",
    }:
        focus.append("quoted_reply_boundary_segmentation")
    if reason_codes & {
        "explicit_original_message_marker",
        "explicit_forward_marker",
        "compact_header_block",
        "multiple_header_blocks",
    }:
        focus.append("forwarded_header_block_segmentation")
    if not focus:
        focus.append("source_ready_manual_review")
    return " | ".join(focus)


def expected_extraction_behavior(focus: str) -> str:
    expectations: list[str] = []
    if "quoted_reply_boundary_segmentation" in focus:
        expectations.append("segment visible On-wrote quoted replies into source-backed message slices")
    if "forwarded_header_block_segmentation" in focus:
        expectations.append("segment visible forwarded/original header blocks without inventing missing metadata")
    if "generated_summary_residue_review" in focus:
        expectations.append("exclude generated summary prose from canonical body and preserve visible artifacts separately")
    if "visual_or_attachment_artifact_review" in focus:
        expectations.append("keep attachment or visual-layout artifacts out of canonical body unless visible as message text")
    if "linked_cluster_delta_review" in focus:
        expectations.append("compare extracted bodies against linked-cluster membership before accepting changes")
    if not expectations:
        expectations.append("transcribe visible email text with page references and preserve redactions")
    return " | ".join(expectations)


def exportable_candidate(row: dict[str, str], source_ready_rank: int) -> dict[str, object]:
    focus = review_focus(row)
    return {
        "source_ready_rank": source_ready_rank,
        "ranker_rank": _ascii_text(row.get("rank", "")),
        "doc_id": _ascii_text(row.get("doc_id", "")),
        "score": _ascii_text(row.get("score", "")),
        "corpus_priority_tier": _ascii_text(row.get("corpus_priority_tier", "")),
        "source_pdf_url": _ascii_text(row.get("source_pdf_url", "")),
        "jmail_url": _ascii_text(row.get("jmail_url", "")),
        "review_focus": focus,
        "expected_extraction_behavior": expected_extraction_behavior(focus),
        "possible_missing_rows": _ascii_text(row.get("possible_missing_rows", "0")),
        "high_rows": _ascii_text(row.get("high_rows", "0")),
        "medium_rows": _ascii_text(row.get("medium_rows", "0")),
        "artifact_rows": _ascii_text(row.get("artifact_rows", "0")),
        "artifact_matches": _ascii_text(row.get("artifact_matches", "0")),
        "cluster_delta_rows": _ascii_text(row.get("cluster_delta_rows", "0")),
        "cluster_added_links": _ascii_text(row.get("cluster_added_links", "0")),
        "cluster_removed_links": _ascii_text(row.get("cluster_removed_links", "0")),
        "top_reason_codes": _ascii_text(row.get("top_reason_codes", "")),
        "score_reasons": _ascii_text(row.get("score_reasons", "")),
        "artifact_patterns": _ascii_text(row.get("artifact_patterns", "")),
        "cluster_delta_reasons": _ascii_text(row.get("cluster_delta_reasons", "")),
        "sample_subject": _ascii_text(row.get("sample_subject", "")),
        "sample_sender": _ascii_text(row.get("sample_sender", "")),
        "in_seed_manifest": _ascii_text(row.get("in_seed_manifest", "")),
        "seed_tier": _ascii_text(row.get("seed_tier", "")),
    }


def source_ready_candidates(
    ranked_csv: Path,
    *,
    min_score: float = 0.0,
    tiers: set[str] | None = None,
    limit: int | None = None,
) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    with ranked_csv.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if not str(row.get("source_pdf_url", "") or "").strip():
                continue
            if _truthy(row.get("requires_mirror_lookup")):
                continue
            if _float(row.get("score")) < min_score:
                continue
            if tiers and row.get("corpus_priority_tier") not in tiers:
                continue
            output.append(exportable_candidate(row, len(output) + 1))
            if limit is not None and len(output) >= limit:
                break
    return output


def write_manifest(rows: list[dict[str, object]], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranked-csv", required=True, help="Ranked re-OCR candidate CSV.")
    parser.add_argument("--out", required=True, help="Source-ready manifest output CSV.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum source-ready rows to write.")
    parser.add_argument("--min-score", type=float, default=0.0, help="Minimum ranker score to include.")
    parser.add_argument(
        "--tier",
        action="append",
        default=[],
        help="Corpus priority tier to include. May be repeated. Defaults to all tiers.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    rows = source_ready_candidates(
        Path(args.ranked_csv),
        min_score=args.min_score,
        tiers=set(args.tier) if args.tier else None,
        limit=args.limit,
    )
    count = write_manifest(rows, Path(args.out))
    print(f"source_ready_manifest_csv: {Path(args.out).resolve()}")
    print(f"source_ready_manifest_rows: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

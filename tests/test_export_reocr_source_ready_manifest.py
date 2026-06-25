from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "export_reocr_source_ready_manifest.py"
SPEC = importlib.util.spec_from_file_location("export_reocr_source_ready_manifest", SCRIPT_PATH)
assert SPEC is not None
exporter = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = exporter
SPEC.loader.exec_module(exporter)


FIELDNAMES = (
    "rank",
    "doc_id",
    "score",
    "corpus_priority_tier",
    "source_pdf_url",
    "requires_mirror_lookup",
    "jmail_url",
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


def _write_ranked_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def test_source_ready_candidates_filter_and_label_review_focus(tmp_path) -> None:
    ranked_csv = tmp_path / "ranked.csv"
    _write_ranked_csv(
        ranked_csv,
        [
            {
                "rank": "1",
                "doc_id": "EFTA_A",
                "score": "120",
                "corpus_priority_tier": "corpus_a_score_ge_100",
                "source_pdf_url": "https://filestein.com/pdf/1",
                "requires_mirror_lookup": "False",
                "jmail_url": "https://jmail.world/thread/EFTA_A?view=inbox",
                "possible_missing_rows": "3",
                "high_rows": "1",
                "medium_rows": "2",
                "artifact_rows": "0",
                "artifact_matches": "0",
                "cluster_delta_rows": "0",
                "cluster_added_links": "0",
                "cluster_removed_links": "0",
                "top_reason_codes": "gmail_on_wrote_marker | compact_header_block",
                "score_reasons": "possible_missing_split | header_structure",
                "artifact_patterns": "",
                "cluster_delta_reasons": "",
                "sample_subject": "A \u2588",
                "sample_sender": "Sender A",
                "in_seed_manifest": "False",
                "seed_tier": "",
            },
            {
                "rank": "2",
                "doc_id": "EFTA_B",
                "score": "110",
                "corpus_priority_tier": "corpus_a_score_ge_100",
                "source_pdf_url": "",
                "requires_mirror_lookup": "True",
                "jmail_url": "",
                "possible_missing_rows": "1",
                "high_rows": "0",
                "medium_rows": "1",
                "artifact_rows": "0",
                "artifact_matches": "0",
                "cluster_delta_rows": "0",
                "cluster_added_links": "0",
                "cluster_removed_links": "0",
                "top_reason_codes": "gmail_on_wrote_marker",
                "score_reasons": "possible_missing_split",
                "artifact_patterns": "",
                "cluster_delta_reasons": "",
                "sample_subject": "",
                "sample_sender": "",
                "in_seed_manifest": "False",
                "seed_tier": "",
            },
            {
                "rank": "3",
                "doc_id": "EFTA_C",
                "score": "80",
                "corpus_priority_tier": "corpus_b_score_ge_75",
                "source_pdf_url": "https://filestein.com/pdf/3",
                "requires_mirror_lookup": "False",
                "jmail_url": "",
                "possible_missing_rows": "0",
                "high_rows": "0",
                "medium_rows": "0",
                "artifact_rows": "1",
                "artifact_matches": "2",
                "cluster_delta_rows": "1",
                "cluster_added_links": "1",
                "cluster_removed_links": "0",
                "top_reason_codes": "",
                "score_reasons": "generated_summary_residue | linked_cluster_added",
                "artifact_patterns": "key_information",
                "cluster_delta_reasons": "generated_summary_cleanup",
                "sample_subject": "C",
                "sample_sender": "Sender C",
                "in_seed_manifest": "True",
                "seed_tier": "tier1",
            },
        ],
    )

    rows = exporter.source_ready_candidates(ranked_csv)

    assert [row["doc_id"] for row in rows] == ["EFTA_A", "EFTA_C"]
    assert rows[0]["source_ready_rank"] == 1
    assert rows[0]["ranker_rank"] == "1"
    assert rows[0]["review_focus"] == (
        "quoted_reply_boundary_segmentation | forwarded_header_block_segmentation"
    )
    assert "segment visible On-wrote quoted replies" in rows[0]["expected_extraction_behavior"]
    assert rows[0]["sample_subject"] == "A [redacted]"
    assert rows[1]["review_focus"] == "linked_cluster_delta_review | generated_summary_residue_review"


def test_write_manifest_round_trip_with_limit_and_tier_filter(tmp_path) -> None:
    ranked_csv = tmp_path / "ranked.csv"
    out_csv = tmp_path / "manifest.csv"
    _write_ranked_csv(
        ranked_csv,
        [
            {
                "rank": "1",
                "doc_id": "EFTA_A",
                "score": "120",
                "corpus_priority_tier": "corpus_a_score_ge_100",
                "source_pdf_url": "https://filestein.com/pdf/1",
                "requires_mirror_lookup": "False",
                "jmail_url": "",
                "possible_missing_rows": "1",
                "high_rows": "0",
                "medium_rows": "1",
                "artifact_rows": "0",
                "artifact_matches": "0",
                "cluster_delta_rows": "0",
                "cluster_added_links": "0",
                "cluster_removed_links": "0",
                "top_reason_codes": "gmail_on_wrote_marker",
                "score_reasons": "possible_missing_split",
                "artifact_patterns": "",
                "cluster_delta_reasons": "",
                "sample_subject": "",
                "sample_sender": "",
                "in_seed_manifest": "False",
                "seed_tier": "",
            },
            {
                "rank": "2",
                "doc_id": "EFTA_B",
                "score": "80",
                "corpus_priority_tier": "corpus_b_score_ge_75",
                "source_pdf_url": "https://filestein.com/pdf/2",
                "requires_mirror_lookup": "False",
                "jmail_url": "",
                "possible_missing_rows": "1",
                "high_rows": "0",
                "medium_rows": "1",
                "artifact_rows": "0",
                "artifact_matches": "0",
                "cluster_delta_rows": "0",
                "cluster_added_links": "0",
                "cluster_removed_links": "0",
                "top_reason_codes": "gmail_on_wrote_marker",
                "score_reasons": "possible_missing_split",
                "artifact_patterns": "",
                "cluster_delta_reasons": "",
                "sample_subject": "",
                "sample_sender": "",
                "in_seed_manifest": "False",
                "seed_tier": "",
            },
        ],
    )

    rows = exporter.source_ready_candidates(
        ranked_csv,
        tiers={"corpus_a_score_ge_100"},
        limit=1,
    )
    assert exporter.write_manifest(rows, out_csv) == 1

    output_rows = list(csv.DictReader(out_csv.open(newline="", encoding="utf-8")))
    assert len(output_rows) == 1
    assert output_rows[0]["doc_id"] == "EFTA_A"
    assert output_rows[0]["source_ready_rank"] == "1"

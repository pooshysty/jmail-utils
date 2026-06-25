from __future__ import annotations

import csv

from jmail_utils.repair.audit.reocr_ranker import (
    load_seed_manifest,
    load_source_pdf_map,
    rank_reocr_candidates,
    source_pdf_lookup_key,
    summarize_candidates,
    write_ranked_candidates,
)


FIELDNAMES = (
    "doc_id",
    "jmail_url",
    "source_key",
    "source_family",
    "source_subject",
    "source_sender",
    "severity",
    "evidence_score",
    "reason_codes",
    "marker_type",
    "possible_missing_split",
    "likely_already_split",
    "likely_split_elsewhere_in_cluster",
    "source_quoted_to_lead_ratio",
)


def _write_csv(path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def test_ranker_collapses_split_audit_rows_to_doj_doc_queue(tmp_path) -> None:
    audit_csv = tmp_path / "audit.csv"
    seed_csv = tmp_path / "seed.csv"
    _write_csv(
        audit_csv,
        [
            {
                "doc_id": "EFTA_A",
                "jmail_url": "https://jmail.world/thread/EFTA_A?view=inbox",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "source_subject": "Wire",
                "source_sender": "Sender A",
                "severity": "high",
                "evidence_score": "6.2",
                "reason_codes": "explicit_original_message_marker | compact_header_block | likely_missing_split | source_high_quoted_burden",
                "marker_type": "explicit_original_message",
                "possible_missing_split": "True",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "12.5",
            },
            {
                "doc_id": "EFTA_A",
                "jmail_url": "https://jmail.world/thread/EFTA_A?view=inbox",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "source_subject": "Wire",
                "source_sender": "Sender A",
                "severity": "medium",
                "evidence_score": "4.0",
                "reason_codes": "gmail_on_wrote_marker | redacted_sender_on_wrote_marker | line_continued_on_wrote_marker | likely_missing_split",
                "marker_type": "gmail_on_wrote",
                "possible_missing_split": "True",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "5.0",
            },
            {
                "doc_id": "YAHOO_B",
                "jmail_url": "https://jmail.world/thread/YAHOO_B?view=inbox",
                "source_key": "jeeproject_yahoo_leak",
                "source_family": "leak",
                "source_subject": "Yahoo",
                "source_sender": "Sender B",
                "severity": "high",
                "evidence_score": "10",
                "reason_codes": "likely_missing_split",
                "marker_type": "compact_header_block",
                "possible_missing_split": "True",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "50",
            },
            {
                "doc_id": "EFTA_C",
                "jmail_url": "https://jmail.world/thread/EFTA_C?view=inbox",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "source_subject": "Already split",
                "source_sender": "Sender C",
                "severity": "medium",
                "evidence_score": "3",
                "reason_codes": "compact_header_block | possibly_already_split_same_doc",
                "marker_type": "compact_header_block",
                "possible_missing_split": "False",
                "likely_already_split": "True",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "2",
            },
        ],
    )
    with seed_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("doc_id", "source_pdf_url", "tier", "requires_mirror_lookup"))
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "EFTA_A",
                "source_pdf_url": "https://filestein.com/pdf/1",
                "tier": "tier1",
                "requires_mirror_lookup": "false",
            }
        )

    candidates = rank_reocr_candidates([audit_csv], seed_manifest=load_seed_manifest(seed_csv))

    assert [candidate.doc_id for candidate in candidates] == ["EFTA_A", "EFTA_C"]
    assert candidates[0].possible_missing_rows == 2
    assert candidates[0].high_rows == 1
    assert candidates[0].medium_rows == 1
    assert candidates[0].in_seed_manifest is True
    assert candidates[0].seed_tier == "tier1"
    assert candidates[0].source_pdf_url == "https://filestein.com/pdf/1"
    assert candidates[0].corpus_priority_tier == "corpus_d_score_ge_40"
    assert candidates[0].source_readiness == "source_pdf_known"
    assert "explicit_forward_or_original" in candidates[0].score_reasons
    assert "redacted_boundary" in candidates[0].score_reasons
    assert candidates[1].possible_missing_rows == 0


def test_ranker_writes_limited_csv_and_summary(tmp_path) -> None:
    audit_csv = tmp_path / "audit.csv"
    pdf_csv = tmp_path / "source_pdfs.csv"
    out_csv = tmp_path / "ranked.csv"
    _write_csv(
        audit_csv,
        [
            {
                "doc_id": "EFTA_A",
                "jmail_url": "",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "source_subject": "",
                "source_sender": "",
                "severity": "high",
                "evidence_score": "7",
                "reason_codes": "likely_missing_split",
                "marker_type": "gmail_on_wrote",
                "possible_missing_split": "True",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "3",
            },
            {
                "doc_id": "EFTA_B",
                "jmail_url": "",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "source_subject": "",
                "source_sender": "",
                "severity": "medium",
                "evidence_score": "3",
                "reason_codes": "compact_header_block",
                "marker_type": "compact_header_block",
                "possible_missing_split": "False",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "1",
            },
        ],
    )
    with pdf_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("doc_id", "source_pdf_url", "requires_mirror_lookup"))
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "EFTA_A",
                "source_pdf_url": "https://filestein.com/pdf/1",
                "requires_mirror_lookup": "false",
            }
        )

    candidates = rank_reocr_candidates([audit_csv], source_pdf_map=load_source_pdf_map([pdf_csv]))
    written = write_ranked_candidates(candidates, out_csv, limit=1)
    rows = list(csv.DictReader(out_csv.open(newline="", encoding="utf-8")))
    summary = summarize_candidates(candidates, written_count=written)

    assert written == 1
    assert len(rows) == 1
    assert rows[0]["rank"] == "1"
    assert rows[0]["doc_id"] == "EFTA_A"
    assert rows[0]["corpus_priority_tier"] == "corpus_e_score_lt_40"
    assert rows[0]["source_readiness"] == "source_pdf_known"
    assert summary["candidate_docs"] == 2
    assert summary["written_docs"] == 1
    assert summary["possible_missing_rows"] == 1
    assert summary["requires_mirror_lookup_docs"] == 1
    assert summary["written_requires_mirror_lookup_docs"] == 0
    assert summary["score_buckets"][">=40"] == 0
    assert summary["written_score_buckets"][">=40"] == 0
    assert summary["corpus_priority_tiers"] == {"corpus_e_score_lt_40": 2}
    assert summary["written_corpus_priority_tiers"] == {"corpus_e_score_lt_40": 1}
    assert summary["written_source_readiness"] == {"source_pdf_known": 1}
    assert summary["source_readiness_by_corpus_priority_tier"] == {
        "corpus_e_score_lt_40": {"source_pdf_known": 1, "mirror_lookup_needed": 1}
    }
    assert summary["written_source_readiness_by_corpus_priority_tier"] == {
        "corpus_e_score_lt_40": {"source_pdf_known": 1}
    }


def test_ranker_can_include_artifact_only_docs(tmp_path) -> None:
    audit_csv = tmp_path / "audit.csv"
    artifact_csv = tmp_path / "artifacts.csv"
    _write_csv(audit_csv, [])
    with artifact_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("pattern", "doc_id", "source_key", "lead_tokens", "quoted_tokens", "match_count", "snippet"),
        )
        writer.writeheader()
        writer.writerow(
            {
                "pattern": "key_information",
                "doc_id": "EFTA_ARTIFACT",
                "source_key": "doj_epstein_files_transparency_act",
                "lead_tokens": "1",
                "quoted_tokens": "25",
                "match_count": "2",
                "snippet": "Key Information",
            }
        )
        writer.writerow(
            {
                "pattern": "key_information",
                "doc_id": "YAHOO_ARTIFACT",
                "source_key": "jeeproject_yahoo_leak",
                "lead_tokens": "1",
                "quoted_tokens": "25",
                "match_count": "10",
                "snippet": "Key Information",
            }
        )

    candidates = rank_reocr_candidates([audit_csv], artifact_csv_paths=[artifact_csv])

    assert [candidate.doc_id for candidate in candidates] == ["EFTA_ARTIFACT"]
    assert candidates[0].candidate_rows == 0
    assert candidates[0].artifact_rows == 1
    assert candidates[0].artifact_matches == 2
    assert candidates[0].artifact_patterns == ("key_information",)
    assert "generated_summary_residue" in candidates[0].score_reasons


def test_ranker_infers_doj_volume_rows_from_stale_unknown_source(tmp_path) -> None:
    audit_csv = tmp_path / "audit.csv"
    artifact_csv = tmp_path / "artifacts.csv"
    _write_csv(audit_csv, [])
    with artifact_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("pattern", "doc_id", "source_key", "lead_tokens", "quoted_tokens", "match_count", "snippet"),
        )
        writer.writeheader()
        writer.writerow(
            {
                "pattern": "key_information",
                "doc_id": "vol00009-efta00083075-pdf",
                "source_key": "unknown",
                "lead_tokens": "1",
                "quoted_tokens": "25",
                "match_count": "1",
                "snippet": "Key Information",
            }
        )

    candidates = rank_reocr_candidates([audit_csv], artifact_csv_paths=[artifact_csv])

    assert [candidate.doc_id for candidate in candidates] == ["vol00009-efta00083075-pdf"]
    assert candidates[0].source_key == "doj_epstein_files_transparency_act"
    assert candidates[0].source_family == "official_release"


def test_source_pdf_map_matches_volume_wrapper_to_inner_efta_doc(tmp_path) -> None:
    audit_csv = tmp_path / "audit.csv"
    pdf_csv = tmp_path / "source_pdfs.csv"
    _write_csv(
        audit_csv,
        [
            {
                "doc_id": "vol00009-efta00083075-pdf",
                "jmail_url": "",
                "source_key": "unknown",
                "source_family": "unknown",
                "source_subject": "",
                "source_sender": "",
                "severity": "high",
                "evidence_score": "7",
                "reason_codes": "likely_missing_split",
                "marker_type": "gmail_on_wrote",
                "possible_missing_split": "True",
                "likely_already_split": "False",
                "likely_split_elsewhere_in_cluster": "False",
                "source_quoted_to_lead_ratio": "3",
            }
        ],
    )
    with pdf_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("doc_id", "source_pdf_url", "requires_mirror_lookup"))
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "EFTA00083075",
                "source_pdf_url": "https://filestein.com/pdf/852792",
                "requires_mirror_lookup": "false",
            }
        )

    candidates = rank_reocr_candidates([audit_csv], source_pdf_map=load_source_pdf_map([pdf_csv]))

    assert source_pdf_lookup_key("vol00009-efta00083075-pdf") == "efta00083075"
    assert candidates[0].source_pdf_url == "https://filestein.com/pdf/852792"
    assert candidates[0].requires_mirror_lookup is False
    assert candidates[0].source_key == "doj_epstein_files_transparency_act"


def test_ranker_can_include_cluster_delta_only_docs(tmp_path) -> None:
    cluster_delta_csv = tmp_path / "cluster_delta.csv"
    with cluster_delta_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=(
                "doc_id",
                "source_key",
                "source_family",
                "added_linked_doc_count",
                "removed_linked_doc_count",
                "added_reasons",
                "removed_reasons",
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "EFTA_CLUSTER",
                "source_key": "doj_epstein_files_transparency_act",
                "source_family": "official_release",
                "added_linked_doc_count": "2",
                "removed_linked_doc_count": "1",
                "added_reasons": "body_overlap_plus_metadata | quoted_tail_overlap",
                "removed_reasons": "generated_summary_overlap",
            }
        )

    candidates = rank_reocr_candidates([], cluster_delta_csv_paths=[cluster_delta_csv])
    summary = summarize_candidates(candidates)

    assert [candidate.doc_id for candidate in candidates] == ["EFTA_CLUSTER"]
    assert candidates[0].cluster_delta_rows == 1
    assert candidates[0].cluster_added_links == 2
    assert candidates[0].cluster_removed_links == 1
    assert candidates[0].score >= 40.0
    assert candidates[0].corpus_priority_tier == "corpus_d_score_ge_40"
    assert candidates[0].source_readiness == "mirror_lookup_needed"
    assert "body_overlap_plus_metadata" in candidates[0].cluster_delta_reasons
    assert "linked_cluster_added" in candidates[0].score_reasons
    assert "linked_cluster_removed" in candidates[0].score_reasons
    assert "generated_cleanup_cluster_delta" in candidates[0].score_reasons
    assert summary["cluster_delta_docs"] == 1
    assert summary["cluster_added_links"] == 2
    assert summary["cluster_removed_links"] == 1
    assert summary["score_buckets"][">=40"] == 1
    assert summary["written_cluster_delta_docs"] == 1
    assert summary["corpus_priority_tiers"] == {"corpus_d_score_ge_40": 1}
    assert summary["source_readiness_by_corpus_priority_tier"] == {
        "corpus_d_score_ge_40": {"mirror_lookup_needed": 1}
    }

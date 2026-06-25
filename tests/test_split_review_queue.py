from __future__ import annotations

import argparse
import csv
from pathlib import Path

from jmail_utils.cli.commands.audit import _cmd_audit_split_review_queue
from jmail_utils.cli.parser import build_parser
from jmail_utils.repair.audit.split.review_queue import build_split_review_queue_rows


def _row(
    doc_id: str,
    *,
    source_key: str,
    severity: str,
    evidence_score: str,
    reason_codes: str = "",
    possible_missing_split: str = "False",
    likely_already_split: str = "False",
    marker_type: str = "compact_header_block",
) -> dict[str, object]:
    return {
        "doc_id": doc_id,
        "jmail_url": f"https://jmail.world/thread/{doc_id}",
        "source_key": source_key,
        "source_family": "test_family",
        "source_label": source_key,
        "row_id": f"row-{doc_id}",
        "message_index": "0",
        "candidate_index": "0",
        "severity": severity,
        "evidence_score": evidence_score,
        "reason_codes": reason_codes,
        "marker_type": marker_type,
        "possible_missing_split": possible_missing_split,
        "likely_already_split": likely_already_split,
        "possible_missing_cluster_split": "False",
        "likely_split_elsewhere_in_cluster": "False",
        "parsed_from": "Nested <nested@example.com>",
        "parsed_date": "2011-02-01T11:45:00",
        "parsed_subject": "Nested subject",
        "source_sender": "Source <source@example.com>",
        "source_subject": "Source subject",
        "snippet_before": "before",
        "snippet_after": "after",
        "cluster_match_doc_ids": "",
        "cluster_match_jmail_urls": "",
        "body_fingerprint": "abc",
    }


def test_split_review_queue_is_stratified_and_keeps_label_fields_blank() -> None:
    rows = [
        _row("a-high-1", source_key="source_a", severity="high", evidence_score="7.0", possible_missing_split="True"),
        _row("a-high-2", source_key="source_a", severity="high", evidence_score="6.0", possible_missing_split="True"),
        _row("a-medium-1", source_key="source_a", severity="medium", evidence_score="4.0", likely_already_split="True"),
        _row("b-high-1", source_key="source_b", severity="high", evidence_score="8.0", possible_missing_split="True"),
        _row("b-low-1", source_key="source_b", severity="low", evidence_score="2.0", possible_missing_split="True"),
    ]

    queue = build_split_review_queue_rows(rows, limit=10, per_bucket=1, min_severity="medium")
    ids = [row["doc_id"] for row in queue]

    assert ids == ["a-high-1", "a-medium-1", "b-high-1"]
    assert all(row["review_label"] == "" for row in queue)
    assert all(row["review_note"] == "" for row in queue)
    assert queue[0]["hypothesis_label"] == "candidate_missing_split"
    assert queue[1]["hypothesis_label"] == "candidate_already_represented"
    assert "should be split" in str(queue[0]["review_question"])


def test_split_review_queue_can_keep_full_buckets() -> None:
    rows = [
        _row("a-high-1", source_key="source_a", severity="high", evidence_score="7.0", possible_missing_split="True"),
        _row("a-high-2", source_key="source_a", severity="high", evidence_score="6.0", possible_missing_split="True"),
        _row("a-high-3", source_key="source_a", severity="high", evidence_score="5.0", possible_missing_split="True"),
    ]

    queue = build_split_review_queue_rows(rows, limit=None, per_bucket=None, min_severity="medium")

    assert [row["doc_id"] for row in queue] == ["a-high-1", "a-high-2", "a-high-3"]


def test_split_review_queue_parser_smoke() -> None:
    args = build_parser().parse_args(
        [
            "audit",
            "split-review-queue",
            "--audit-csv",
            "reports/nested.csv",
            "--out",
            "reports/split_review.csv",
            "--limit",
            "25",
            "--per-bucket",
            "2",
            "--min-severity",
            "high",
        ]
    )

    assert args.command == "audit"
    assert args.audit_command == "split-review-queue"
    assert args.audit_csv == "reports/nested.csv"
    assert args.out == "reports/split_review.csv"
    assert args.limit == 25
    assert args.per_bucket == 2
    assert args.min_severity == "high"


def test_split_review_queue_command_writes_header_and_rows(tmp_path: Path) -> None:
    audit_path = tmp_path / "nested.csv"
    out_path = tmp_path / "review.csv"
    rows = [
        _row("a-high-1", source_key="source_a", severity="high", evidence_score="7.0", possible_missing_split="True"),
    ]
    with audit_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    result = _cmd_audit_split_review_queue(
        argparse.Namespace(
            audit_csv=str(audit_path),
            out=str(out_path),
            limit=10,
            per_bucket=5,
            min_severity="medium",
        )
    )

    with out_path.open("r", encoding="utf-8", newline="") as handle:
        written = list(csv.DictReader(handle))
    assert result == 0
    assert len(written) == 1
    assert written[0]["review_id"] == "split-review-00001"
    assert written[0]["review_label"] == ""

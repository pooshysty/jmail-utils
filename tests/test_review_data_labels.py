from __future__ import annotations

import csv
from pathlib import Path

import pytest

from jmail_utils.review.data.labels import (
    compare_split_boundary_label_inputs,
    import_split_review_csv,
    load_review_label_records,
    load_split_boundary_labels,
    split_boundary_case_id,
    split_boundary_input_hash,
    split_review_csv_rows_to_label_records,
    validate_review_label_records,
    write_review_label_records,
)


def _split_queue_row(**overrides: str) -> dict[str, str]:
    row = {
        "review_id": "split-review-00001",
        "review_label": "yes",
        "reviewer": "reviewer-a",
        "reviewed_at": "2026-06-01T12:00:00Z",
        "review_note": "source PDF confirms a missing split",
        "hypothesis_label": "candidate_missing_split",
        "review_question": "Does this candidate represent an email that should be split into its own message?",
        "review_bucket": "missing_split_hypothesis",
        "doc_id": "EFTA01268347",
        "jmail_url": "https://jmail.world/thread/EFTA01268347?view=inbox",
        "source_key": "doj_epstein_files_transparency_act",
        "source_family": "official_release",
        "source_label": "DOJ/EFTA",
        "row_id": "row-1",
        "message_index": "0",
        "candidate_index": "1",
        "severity": "high",
        "evidence_score": "6.5",
        "marker_type": "compact_header_block",
        "reason_codes": "compact_header_block | likely_missing_split",
        "possible_missing_split": "True",
        "likely_already_split": "False",
        "possible_missing_cluster_split": "False",
        "likely_split_elsewhere_in_cluster": "False",
        "parsed_from": "Nested <nested@example.com>",
        "parsed_date": "2011-02-01T11:45:00",
        "parsed_subject": "Nested subject",
        "source_sender": "Source <source@example.com>",
        "source_subject": "Source subject",
        "snippet_before": "before",
        "snippet_after": "after",
        "cluster_match_doc_ids": "EFTA00000001",
        "cluster_match_jmail_urls": "https://jmail.world/thread/EFTA00000001?view=inbox",
        "body_fingerprint": "abc123",
    }
    row.update(overrides)
    return row


def test_split_review_queue_csv_import_preserves_review_facts() -> None:
    row = _split_queue_row()

    records = split_review_csv_rows_to_label_records([row])

    assert len(records) == 1
    record = records[0]
    assert record["schema_version"] == 1
    assert record["task_type"] == "split_boundary"
    assert record["case_id"] == "split_boundary:EFTA01268347:row-1:0:1"
    assert record["label"] == "yes"
    assert record["reviewer"] == "reviewer-a"
    assert record["note"] == "source PDF confirms a missing split"
    assert record["input_hash"] == split_boundary_input_hash(row)
    assert record["evidence_refs"] == [
        {"type": "jmail_url", "value": "https://jmail.world/thread/EFTA01268347?view=inbox"},
        {"type": "jmail_url", "value": "https://jmail.world/thread/EFTA00000001?view=inbox"},
    ]
    assert record["legacy"]["review_id"] == "split-review-00001"
    assert record["legacy"]["raw"]["body_fingerprint"] == "abc123"


def test_legacy_unsplit_feedback_csv_import_preserves_domain_facts() -> None:
    rows = [
        {
            "bucket": "source-marker leakage",
            "review_status": "do_not_split",
            "doc_id": "EFTA01263288",
            "jmail_url": "https://jmail.world/thread/EFTA01263288?view=inbox",
            "user_note": "source marker only",
        },
        {
            "bucket": "mobile signature",
            "review_status": "incorrectly_unsplit",
            "doc_id": "EFTA01775836",
            "jmail_url": "https://jmail.world/thread/EFTA01775836?view=inbox",
            "user_note": "missing message boundary",
        },
    ]

    records = split_review_csv_rows_to_label_records(rows)

    assert [record["label"] for record in records] == ["no", "yes"]
    assert len({record["case_id"] for record in records}) == 2
    assert records[0]["message_index"] is None
    assert records[0]["candidate_index"] is None
    assert records[0]["legacy_status"] == "do_not_split"
    assert records[0]["legacy"]["coordinate_source"] == "legacy_doc_level_feedback"
    assert records[1]["note"] == "missing message boundary"


def test_jsonl_load_validates_and_round_trips(tmp_path: Path) -> None:
    records = split_review_csv_rows_to_label_records([_split_queue_row()])
    path = write_review_label_records(tmp_path / "labels.jsonl", records)

    loaded = load_review_label_records(path)

    assert loaded == records
    assert load_split_boundary_labels(path) == records


def test_validator_rejects_invalid_records_and_duplicates() -> None:
    valid = split_review_csv_rows_to_label_records([_split_queue_row()])[0]

    missing = dict(valid)
    missing.pop("case_id")
    with pytest.raises(ValueError, match="missing required fields: case_id"):
        validate_review_label_records([missing])

    invalid_label = dict(valid, label="maybe")
    with pytest.raises(ValueError, match="invalid label"):
        validate_review_label_records([invalid_label])

    invalid_task = dict(valid, task_type="cluster_membership")
    with pytest.raises(ValueError, match="unsupported task_type"):
        validate_review_label_records([invalid_task])

    with pytest.raises(ValueError, match="duplicate case_id"):
        validate_review_label_records([valid, dict(valid)])


def test_loader_rejects_malformed_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text('{"case_id": "ok"}\nnot-json\n', encoding="utf-8")

    with pytest.raises(ValueError, match="line 2: malformed JSONL"):
        load_review_label_records(path)


def test_import_from_csv_file_and_compare_current_inputs(tmp_path: Path) -> None:
    current = _split_queue_row()
    changed = _split_queue_row(doc_id="EFTA00000002", row_id="row-2", candidate_index="0", review_note="changed")
    missing = _split_queue_row(doc_id="EFTA00000003", row_id="row-3", candidate_index="0", review_note="missing")
    rows = [current, changed, missing]
    csv_path = tmp_path / "split_review.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(current.keys()))
        writer.writeheader()
        writer.writerows(rows)

    records = split_review_csv_rows_to_label_records(rows)
    records.extend(
        split_review_csv_rows_to_label_records(
            [
                {
                    "bucket": "legacy doc-level",
                    "review_status": "eml_parser_issue_unsure",
                    "doc_id": "EFTA00000004",
                    "jmail_url": "https://jmail.world/thread/EFTA00000004?view=inbox",
                    "user_note": "old feedback lacks candidate coordinates",
                }
            ]
        )
    )
    path = write_review_label_records(tmp_path / "labels.jsonl", records)
    loaded = load_split_boundary_labels(path)
    current_changed = dict(changed, snippet_after="regenerated evidence changed")
    new_unreviewed = _split_queue_row(doc_id="EFTA00000005", row_id="row-5", candidate_index="0")

    report = compare_split_boundary_label_inputs(
        loaded,
        [current, current_changed, new_unreviewed],
    )

    assert report["exact_match_count"] == 1
    assert report["changed_input_count"] == 1
    assert report["missing_current_count"] == 1
    assert report["stale_label_count"] == 1
    assert report["unreviewed_current_count"] == 1
    assert split_boundary_case_id(doc_id="EFTA00000003", row_id="row-3", message_index=0, candidate_index=0) in report[
        "missing_current_sample"
    ]


def test_import_split_review_csv_writes_jsonl(tmp_path: Path) -> None:
    csv_path = tmp_path / "legacy.csv"
    jsonl_path = tmp_path / "labels.jsonl"
    rows = [
        {
            "bucket": "mobile signature",
            "review_status": "partially_split_missing_boundary",
            "doc_id": "EFTA01786636",
            "jmail_url": "https://jmail.world/thread/EFTA01786636?view=inbox",
            "user_note": "partially split",
        }
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    output = import_split_review_csv(csv_path, jsonl_path)

    loaded = load_split_boundary_labels(output)
    assert output == jsonl_path.resolve()
    assert len(loaded) == 1
    assert loaded[0]["label"] == "yes"

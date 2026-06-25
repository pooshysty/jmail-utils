"""Small split-boundary review queues from nested-message audit CSVs."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import read_csv_rows, string_value
from jmail_utils.repair.audit.split.constants import SEVERITY_ORDER

SPLIT_REVIEW_QUEUE_FIELDS: tuple[str, ...] = (
    "review_id",
    "review_label",
    "reviewer",
    "reviewed_at",
    "review_note",
    "hypothesis_label",
    "review_question",
    "review_bucket",
    "doc_id",
    "jmail_url",
    "source_key",
    "source_family",
    "source_label",
    "row_id",
    "message_index",
    "candidate_index",
    "line_start",
    "line_end",
    "severity",
    "evidence_score",
    "marker_type",
    "reason_codes",
    "possible_missing_split",
    "likely_already_split",
    "possible_missing_cluster_split",
    "likely_split_elsewhere_in_cluster",
    "parsed_from",
    "parsed_date",
    "parsed_subject",
    "source_sent_at",
    "source_sender",
    "source_subject",
    "doc_message_count",
    "snippet_before",
    "snippet_after",
    "cluster_match_doc_ids",
    "cluster_match_jmail_urls",
    "body_fingerprint",
)

_REVIEW_QUESTION = "Does this candidate represent an email that should be split into its own message?"


def _truthy(value: object) -> bool:
    return string_value(value).casefold() in {"1", "true", "yes", "y"}


def _float_value(value: object) -> float:
    try:
        return float(string_value(value) or 0.0)
    except ValueError:
        return 0.0


def _int_text(value: object) -> str:
    text = string_value(value)
    if not text:
        return ""
    try:
        return str(int(float(text)))
    except ValueError:
        return text


def _reason_codes(row: Mapping[str, object]) -> str:
    return string_value(row.get("reason_codes"))


def _has_reason(row: Mapping[str, object], term: str) -> bool:
    return term in _reason_codes(row)


def split_review_bucket(row: Mapping[str, object]) -> str:
    """Return a coarse review bucket for stratified split-label queues."""

    if _truthy(row.get("possible_missing_cluster_split")) or _truthy(row.get("possible_missing_split")):
        return "missing_split_hypothesis"
    if _truthy(row.get("likely_split_elsewhere_in_cluster")) or _truthy(row.get("likely_already_split")):
        return "already_split_or_clustered"
    if _has_reason(row, "normal_forwarded_wrapper_context") or _has_reason(row, "eml_quoted_history_marker_only_context"):
        return "quoted_history_or_forwarded_wrapper"
    if _has_reason(row, "low_trust_candidate_context"):
        return "low_trust_candidate"
    return "ambiguous_boundary"


def split_hypothesis_label(row: Mapping[str, object]) -> str:
    bucket = split_review_bucket(row)
    if bucket == "missing_split_hypothesis":
        return "candidate_missing_split"
    if bucket == "already_split_or_clustered":
        return "candidate_already_represented"
    if bucket == "quoted_history_or_forwarded_wrapper":
        return "candidate_quote_history"
    if bucket == "low_trust_candidate":
        return "candidate_low_trust"
    return "candidate_ambiguous"


def _candidate_sort_key(row: Mapping[str, object]) -> tuple[float, str, str, str, str]:
    return (
        -_float_value(row.get("evidence_score")),
        string_value(row.get("doc_id")),
        string_value(row.get("row_id")),
        _int_text(row.get("message_index")),
        _int_text(row.get("candidate_index")),
    )


def _bucket_sort_key(bucket: tuple[str, str, str]) -> tuple[str, int, str]:
    source_key, severity, review_bucket = bucket
    return (source_key, -SEVERITY_ORDER.get(severity, -1), review_bucket)


def _materialize_review_row(index: int, row: Mapping[str, object]) -> dict[str, object]:
    return {
        "review_id": f"split-review-{index:05d}",
        "review_label": "",
        "reviewer": "",
        "reviewed_at": "",
        "review_note": "",
        "hypothesis_label": split_hypothesis_label(row),
        "review_question": _REVIEW_QUESTION,
        "review_bucket": split_review_bucket(row),
        "doc_id": string_value(row.get("doc_id")),
        "jmail_url": string_value(row.get("jmail_url")),
        "source_key": string_value(row.get("source_key")) or "unknown",
        "source_family": string_value(row.get("source_family")) or "unknown",
        "source_label": string_value(row.get("source_label")) or "Unknown source",
        "row_id": string_value(row.get("row_id")),
        "message_index": _int_text(row.get("message_index")),
        "candidate_index": _int_text(row.get("candidate_index")),
        "line_start": _int_text(row.get("line_start")),
        "line_end": _int_text(row.get("line_end")),
        "severity": string_value(row.get("severity")),
        "evidence_score": string_value(row.get("evidence_score")),
        "marker_type": string_value(row.get("marker_type")),
        "reason_codes": _reason_codes(row),
        "possible_missing_split": string_value(row.get("possible_missing_split")),
        "likely_already_split": string_value(row.get("likely_already_split")),
        "possible_missing_cluster_split": string_value(row.get("possible_missing_cluster_split")),
        "likely_split_elsewhere_in_cluster": string_value(row.get("likely_split_elsewhere_in_cluster")),
        "parsed_from": string_value(row.get("parsed_from")),
        "parsed_date": string_value(row.get("parsed_date")),
        "parsed_subject": string_value(row.get("parsed_subject")),
        "source_sent_at": string_value(row.get("source_sent_at")),
        "source_sender": string_value(row.get("source_sender")),
        "source_subject": string_value(row.get("source_subject")),
        "doc_message_count": string_value(row.get("doc_message_count")),
        "snippet_before": string_value(row.get("snippet_before")),
        "snippet_after": string_value(row.get("snippet_after")),
        "cluster_match_doc_ids": string_value(row.get("cluster_match_doc_ids")),
        "cluster_match_jmail_urls": string_value(row.get("cluster_match_jmail_urls")),
        "body_fingerprint": string_value(row.get("body_fingerprint")),
    }


def build_split_review_queue_rows(
    audit_rows: Sequence[Mapping[str, object]],
    *,
    limit: int | None = 200,
    per_bucket: int | None = 5,
    min_severity: str = "medium",
) -> list[dict[str, object]]:
    """Return a bounded, stratified review queue from split-audit rows."""

    if min_severity not in SEVERITY_ORDER:
        raise ValueError(f"Unknown min_severity: {min_severity}")
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative or omitted")

    min_level = SEVERITY_ORDER[min_severity]
    grouped: dict[tuple[str, str, str], list[Mapping[str, object]]] = defaultdict(list)
    for row in audit_rows:
        severity = string_value(row.get("severity"))
        if SEVERITY_ORDER.get(severity, -1) < min_level:
            continue
        source_key = string_value(row.get("source_key")) or "unknown"
        bucket = split_review_bucket(row)
        grouped[(source_key, severity, bucket)].append(row)

    bucket_rows: list[tuple[tuple[str, str, str], list[Mapping[str, object]]]] = []
    for bucket, rows in grouped.items():
        sorted_rows = sorted(rows, key=_candidate_sort_key)
        if per_bucket is not None and per_bucket > 0:
            sorted_rows = sorted_rows[:per_bucket]
        bucket_rows.append((bucket, sorted_rows))
    bucket_rows.sort(key=lambda item: _bucket_sort_key(item[0]))

    selected: list[Mapping[str, object]] = []
    max_rows = None if limit is None else max(int(limit), 0)
    index = 0
    while True:
        added = False
        for _bucket, rows in bucket_rows:
            if index >= len(rows):
                continue
            if max_rows is not None and len(selected) >= max_rows:
                return [_materialize_review_row(row_index, row) for row_index, row in enumerate(selected, start=1)]
            selected.append(rows[index])
            added = True
        if not added:
            break
        index += 1

    return [_materialize_review_row(row_index, row) for row_index, row in enumerate(selected, start=1)]


def write_split_review_queue(
    audit_csv: str | Path,
    out_csv: str | Path,
    *,
    limit: int | None = 200,
    per_bucket: int = 5,
    min_severity: str = "medium",
) -> Path:
    rows = build_split_review_queue_rows(
        read_csv_rows(audit_csv),
        limit=limit,
        per_bucket=per_bucket,
        min_severity=min_severity,
    )
    output = Path(out_csv).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SPLIT_REVIEW_QUEUE_FIELDS))
        writer.writeheader()
        writer.writerows(rows)
    return output


__all__ = [
    "SPLIT_REVIEW_QUEUE_FIELDS",
    "build_split_review_queue_rows",
    "split_hypothesis_label",
    "split_review_bucket",
    "write_split_review_queue",
]

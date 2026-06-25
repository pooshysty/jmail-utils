"""Shared cluster artifact row builders and writers.

This module owns deterministic JSONL runtime row shapes and bounded spreadsheet
export helpers shared by the main clustering pipeline and risky-singleton
recovery. It does not fetch corpus rows, decide cluster membership, or apply
recovery policy.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping, Sequence, TextIO

from jmail_utils.core.artifacts import validate_csv_row_schema
from jmail_utils.corpus.summaries import CorpusSummaries

CLUSTER_SIZE_THRESHOLDS = (2, 5, 10, 20, 50, 100, 200, 500)
TOP_CLUSTER_LIMIT = 250
SCHEMA_VERSION = 1
CLUSTER_ASSIGNMENTS_BASENAME = "cluster_assignments"
CLUSTER_SIZE_DISTRIBUTION_BASENAME = "cluster_size_distribution"
LARGEST_CLUSTERS_BASENAME = "largest_clusters"
LARGEST_PARTITIONS_BASENAME = "largest_partitions"
PARTITION_SIZE_DISTRIBUTION_BASENAME = "partition_size_distribution"
RELATED_EVIDENCE_BASENAME = "related_evidence"
SANITATION_DECISIONS_BASENAME = "sanitation_decisions"
CLUSTER_ASSIGNMENT_RECORD_TYPE = "cluster_assignment"
CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE = "cluster_size_distribution"
LARGEST_CLUSTER_RECORD_TYPE = "largest_cluster"
LARGEST_PARTITION_RECORD_TYPE = "largest_partition"
PARTITION_SIZE_DISTRIBUTION_RECORD_TYPE = "partition_size_distribution"
RELATED_EVIDENCE_RECORD_TYPE = "related_evidence"
SANITATION_DECISION_RECORD_TYPE = "sanitation_decision"
CLUSTER_ASSIGNMENT_FIELDS: tuple[str, ...] = ("doc_id", "cluster_id", "cluster_size", "source_doc_id")
SIZE_DISTRIBUTION_FIELDS: tuple[str, ...] = ("size", "count")
CLUSTER_SUMMARY_FIELDS: tuple[str, ...] = (
    "cluster_id",
    "cluster_size",
    "message_count",
    "canonical_message_count",
    "doc_ids",
    "source_doc_ids",
    "top_subjects",
    "top_senders",
)
PARTITION_SUMMARY_FIELDS: tuple[str, ...] = ("partition_index", "size", "doc_ids")


def _json_ready(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_ready(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return str(value)


def _row_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " | ".join(str(item) for item in value if str(item))
    if isinstance(value, Mapping):
        return json.dumps(_json_ready(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(value)


class JsonlEmitter:
    def __init__(self, path: Path, *, record_type: str, fieldnames: Sequence[str]) -> None:
        self.path = path
        self.record_type = str(record_type)
        self.fieldnames = tuple(str(fieldname) for fieldname in fieldnames)
        self._handle: TextIO | None = None
        self.rows_written = 0

    def open(self) -> None:
        if self._handle is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("w", encoding="utf-8")

    def write(self, row: dict[str, object]) -> None:
        self.open()
        assert self._handle is not None
        validate_csv_row_schema(row, self.fieldnames, path=self.path)
        record = {
            "schema_version": SCHEMA_VERSION,
            "record_type": self.record_type,
            **{field: _json_ready(row.get(field, "")) for field in self.fieldnames},
        }
        self._handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
        self._handle.write("\n")
        self.rows_written += 1

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


def read_jsonl_rows(
    path: str | Path,
    *,
    record_type: str,
    fieldnames: Sequence[str] | None = None,
    missing_ok: bool = False,
) -> list[dict[str, str]]:
    source = Path(path).expanduser().resolve()
    if not source.exists():
        if missing_ok:
            return []
        raise FileNotFoundError(f"JSONL artifact not found: {source}")
    rows: list[dict[str, str]] = []
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                record = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {line_number}: malformed JSONL: {exc.msg}") from None
            if not isinstance(record, dict):
                raise ValueError(f"line {line_number}: JSONL record must be an object")
            if record.get("schema_version") != SCHEMA_VERSION:
                raise ValueError(f"line {line_number}: unsupported schema_version: {record.get('schema_version')!r}")
            if record.get("record_type") != record_type:
                raise ValueError(f"line {line_number}: unsupported record_type: {record.get('record_type')!r}")
            fields = tuple(fieldnames or [field for field in record if field not in {"schema_version", "record_type"}])
            row = {str(field): _row_cell(record.get(field, "")) for field in fields}
            for key, value in record.items():
                field = str(key)
                if field in {"schema_version", "record_type"} or field in row:
                    continue
                row[field] = _row_cell(value)
            rows.append(row)
    return rows


def write_jsonl_rows(
    path: str | Path,
    rows: Iterable[Mapping[str, object]],
    *,
    record_type: str,
    fieldnames: Sequence[str],
) -> Path:
    output = Path(path).expanduser().resolve()
    emitter = JsonlEmitter(output, record_type=record_type, fieldnames=fieldnames)
    try:
        for row in rows:
            emitter.write(dict(row))
    finally:
        emitter.close()
    return output


def read_cluster_assignment_rows(path_or_dir: str | Path) -> list[dict[str, str]]:
    source = Path(path_or_dir).expanduser().resolve()
    if source.is_dir():
        source = source / f"{CLUSTER_ASSIGNMENTS_BASENAME}.jsonl"
    if source.suffix.lower() == ".jsonl":
        return read_jsonl_rows(
            source,
            record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
            fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
        )
    raise ValueError(f"cluster assignment artifacts must be JSONL: {source}")


def write_json(path: str | Path, payload: object) -> Path:
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def _value_counts(values: Iterable[str], limit: int = 5) -> str:
    counter = Counter(value.strip() for value in values if value and str(value).strip())
    return " | ".join(value for value, _ in counter.most_common(limit))


def size_distribution(values: Iterable[int]) -> list[dict[str, int]]:
    counts = Counter(int(value) for value in values)
    return [{"size": size, "count": count} for size, count in sorted(counts.items())]


def threshold_counts(values: Iterable[int]) -> dict[str, int]:
    materialized = [int(value) for value in values]
    return {f">={threshold}": sum(1 for value in materialized if value >= threshold) for threshold in CLUSTER_SIZE_THRESHOLDS}


def corpus_scalar_counts(summary_store: CorpusSummaries) -> tuple[int, int]:
    return summary_store.row_and_document_count()


def assignment_row(doc_id: str, cluster_id: str, cluster_size: int, *, source_doc_id: str = "") -> dict[str, object]:
    return {
        "doc_id": doc_id,
        "cluster_id": cluster_id,
        "cluster_size": cluster_size,
        "source_doc_id": source_doc_id,
    }


def assignment_rows(records: Sequence[object], cluster_sizes: dict[str, int]) -> list[dict[str, object]]:
    return [
        assignment_row(
            str(getattr(record, "doc_id", "")),
            str(getattr(record, "cluster_id", "")),
            int(cluster_sizes.get(str(getattr(record, "cluster_id", "")), 0)),
            source_doc_id=str(getattr(record, "source_doc_id", "")),
        )
        for record in records
    ]


def cluster_summary_row(cluster_id: str, cluster) -> dict[str, object]:
    subjects = [message.subject or "" for document in cluster.documents for message in document.messages]
    senders = [message.sender or "" for document in cluster.documents for message in document.messages]
    source_doc_ids = [str(document.metadata.get("source_doc_id", "")) for document in cluster.documents]
    return {
        "cluster_id": cluster_id,
        "cluster_size": len(cluster.doc_ids),
        "message_count": sum(len(document.messages) for document in cluster.documents),
        "canonical_message_count": len(cluster.merged.messages),
        "doc_ids": " | ".join(cluster.doc_ids),
        "source_doc_ids": " | ".join(value for value in source_doc_ids if value),
        "top_subjects": _value_counts(subjects),
        "top_senders": _value_counts(senders),
    }


def top_cluster_key(row: dict[str, object]) -> tuple[int, str]:
    return (-int(row["cluster_size"]), str(row["doc_ids"]))


def push_top_cluster(
    top_rows: list[dict[str, object]],
    row: dict[str, object],
    *,
    limit: int = TOP_CLUSTER_LIMIT,
) -> None:
    key = top_cluster_key(row)
    if len(top_rows) >= limit and key >= top_cluster_key(top_rows[-1]):
        return
    insert_at = len(top_rows)
    for index, existing in enumerate(top_rows):
        if key < top_cluster_key(existing):
            insert_at = index
            break
    top_rows.insert(insert_at, row)
    if len(top_rows) > limit:
        top_rows.pop()


__all__ = [
    "CLUSTER_SIZE_THRESHOLDS",
    "CLUSTER_ASSIGNMENT_FIELDS",
    "CLUSTER_ASSIGNMENT_RECORD_TYPE",
    "CLUSTER_ASSIGNMENTS_BASENAME",
    "CLUSTER_SIZE_DISTRIBUTION_BASENAME",
    "CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE",
    "CLUSTER_SUMMARY_FIELDS",
    "LARGEST_CLUSTER_RECORD_TYPE",
    "LARGEST_CLUSTERS_BASENAME",
    "LARGEST_PARTITION_RECORD_TYPE",
    "LARGEST_PARTITIONS_BASENAME",
    "PARTITION_SIZE_DISTRIBUTION_BASENAME",
    "PARTITION_SIZE_DISTRIBUTION_RECORD_TYPE",
    "PARTITION_SUMMARY_FIELDS",
    "RELATED_EVIDENCE_BASENAME",
    "RELATED_EVIDENCE_RECORD_TYPE",
    "SANITATION_DECISIONS_BASENAME",
    "SANITATION_DECISION_RECORD_TYPE",
    "SIZE_DISTRIBUTION_FIELDS",
    "TOP_CLUSTER_LIMIT",
    "JsonlEmitter",
    "SCHEMA_VERSION",
    "assignment_row",
    "assignment_rows",
    "cluster_summary_row",
    "corpus_scalar_counts",
    "push_top_cluster",
    "read_cluster_assignment_rows",
    "read_jsonl_rows",
    "size_distribution",
    "threshold_counts",
    "top_cluster_key",
    "write_json",
    "write_jsonl_rows",
]

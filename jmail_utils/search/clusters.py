"""Runtime linked-document cluster map IO.

This module owns JSONL row normalization, writing, loading, and lookup expansion
for linked_document_clusters runtime maps. It consumes linked-cluster rows and
doc_id lookups. It does not compute cluster membership.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import LINKED_DOCUMENT_CLUSTERS_BASENAME
from jmail_utils.core.artifacts import int_value, pipe_split, string_value


logger = logging.getLogger(__name__)
SCHEMA_VERSION = 1
LINKED_DOCUMENT_CLUSTER_RECORD_TYPE = "linked_document_cluster"


@dataclass(frozen=True)
class LinkedDocumentClusterRow:
    cluster_id: str
    doc_id: str
    linked_doc_ids: tuple[str, ...]
    doc_count: int


@dataclass(frozen=True)
class LinkedDocumentClusterPaths:
    linked_document_clusters_path: Path

    def as_dict(self) -> dict[str, Path]:
        return {
            "linked_document_clusters_path": self.linked_document_clusters_path,
        }


def _linked_doc_ids(value: object) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(string_value(item) for item in value if string_value(item))
    return pipe_split(value)


def _linked_json_record(row: Mapping[str, object]) -> dict[str, object]:
    linked_doc_ids = _linked_doc_ids(row.get("linked_doc_ids"))
    return {
        "schema_version": SCHEMA_VERSION,
        "record_type": LINKED_DOCUMENT_CLUSTER_RECORD_TYPE,
        "cluster_id": string_value(row.get("cluster_id")),
        "doc_id": string_value(row.get("doc_id")),
        "linked_doc_ids": list(linked_doc_ids),
        "doc_count": int_value(row.get("doc_count")) or len(linked_doc_ids),
    }


def _write_linked_document_cluster_jsonl(rows: Sequence[Mapping[str, object]], output_path: str | Path) -> Path:
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(_linked_json_record(row), ensure_ascii=False, sort_keys=True))
            handle.write("\n")
    return output


def write_linked_document_cluster_rows(
    rows: Sequence[dict[str, object]],
    output_path: str | Path,
) -> LinkedDocumentClusterPaths:
    target = Path(output_path).expanduser().resolve()
    if target.suffix and target.suffix.lower() != ".jsonl":
        raise ValueError(f"linked-document cluster runtime maps must be JSONL: {target}")
    output = _write_linked_document_cluster_jsonl(
        rows,
        target if target.suffix.lower() == ".jsonl" else target / f"{LINKED_DOCUMENT_CLUSTERS_BASENAME}.jsonl",
    )
    logger.info("Wrote linked-document clusters to %s (%d rows)", output, len(rows))
    return LinkedDocumentClusterPaths(linked_document_clusters_path=output)


def _load_linked_document_cluster_jsonl(path: Path) -> list[LinkedDocumentClusterRow]:
    rows: list[LinkedDocumentClusterRow] = []
    with path.open("r", encoding="utf-8") as handle:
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
            if record.get("record_type") != LINKED_DOCUMENT_CLUSTER_RECORD_TYPE:
                raise ValueError(f"line {line_number}: unsupported record_type: {record.get('record_type')!r}")
            rows.append(
                LinkedDocumentClusterRow(
                    cluster_id=string_value(record.get("cluster_id")),
                    doc_id=string_value(record.get("doc_id")),
                    linked_doc_ids=_linked_doc_ids(record.get("linked_doc_ids")),
                    doc_count=int_value(record.get("doc_count")),
                )
            )
    return rows


def load_linked_document_cluster_rows(path_or_dir: str | Path) -> list[LinkedDocumentClusterRow]:
    source = Path(path_or_dir).expanduser().resolve()
    if source.is_dir():
        runtime_path = source / f"{LINKED_DOCUMENT_CLUSTERS_BASENAME}.jsonl"
    else:
        runtime_path = source
    if runtime_path.suffix.lower() != ".jsonl":
        raise ValueError(f"unsupported linked-document cluster map format: {runtime_path}")
    if runtime_path.suffix.lower() == ".jsonl":
        rows = _load_linked_document_cluster_jsonl(runtime_path)
        if not rows:
            logger.info("Linked document clusters JSONL is empty: %s", runtime_path)
            return []
        logger.debug("Loaded %d linked-document cluster rows from %s", len(rows), runtime_path)
        return rows


def linked_document_cluster_doc_ids_by_doc_id(path_or_dir: str | Path | None) -> dict[str, tuple[str, ...]]:
    if path_or_dir is None:
        logger.info("No linked-document cluster map was provided; linked-cluster expansion is disabled")
        return {}
    return {row.doc_id: row.linked_doc_ids for row in load_linked_document_cluster_rows(path_or_dir)}


def expand_doc_ids_with_linked_document_clusters(
    doc_ids: Sequence[str],
    path_or_dir: str | Path | None,
) -> list[str]:
    if path_or_dir is None:
        return list(dict.fromkeys(str(doc_id) for doc_id in doc_ids))
    index = {row.doc_id: row.linked_doc_ids for row in load_linked_document_cluster_rows(path_or_dir)}
    expanded: list[str] = []
    seen: set[str] = set()
    for doc_id in doc_ids:
        doc_key = str(doc_id)
        linked_doc_ids = index.get(doc_key, (doc_key,))
        for linked_doc_id in linked_doc_ids:
            if linked_doc_id in seen:
                continue
            seen.add(linked_doc_id)
            expanded.append(linked_doc_id)
        if doc_key not in seen:
            seen.add(doc_key)
            expanded.append(doc_key)
    return expanded

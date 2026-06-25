"""Review-case queues and append-only review decisions.

This module owns the v1 generic review surface format. It consumes existing
split-audit and cluster-audit evidence, hydrates bounded parquet previews, and
writes JSONL cases/decisions. It does not change repair heuristics or runtime
maps.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import DEFAULT_REVIEW_DIR, pipe_join, pipe_split, string_value
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.provenance import classify_document_source
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.body import normalize_body
from jmail_utils.repair.audit.split.review_queue import build_split_review_queue_rows
from jmail_utils.repair.audit.split.urls import public_jmail_thread_url
from jmail_utils.repair.audit.split.workflow import iter_nested_message_audit_rows
from jmail_utils.repair.cluster.audit import (
    ClusterAuditStore,
    ClusterMemberRecord,
    ClusterQueueEntry,
    cluster_fingerprint,
)
from jmail_utils.review.data.labels import split_boundary_case_id, stable_json_hash
from jmail_utils.review.data.reocr import load_reocr_source_pdf_records, source_pdf_lookup_key

SCHEMA_VERSION = 1
REVIEW_CASE_RECORD_TYPE = "document_review_case"
REVIEW_DECISION_RECORD_TYPE = "document_review_decision"
REVIEW_BUILD_TOOL_NAME = "jmail review build-queue"
REVIEW_SERVE_TOOL_NAME = "jmail review serve documents"
REVIEW_DECIDE_TOOL_NAME = "jmail review decide"

SPLIT_BOUNDARY_TASK = "split_boundary"
DUPLICATE_CLUSTER_TASK = "duplicate_cluster"
SUPPORTED_TASK_TYPES = frozenset({SPLIT_BOUNDARY_TASK, DUPLICATE_CLUSTER_TASK})

DEFAULT_REVIEW_DECISIONS_PATH = DEFAULT_REVIEW_DIR / "labels" / "document_review_decisions.jsonl"
DEFAULT_REVIEW_SOURCE_PDF_MAP = DEFAULT_REVIEW_DIR / "sources" / "reocr_pdf_sources.jsonl"

REVIEW_CASE_REQUIRED_FIELDS: tuple[str, ...] = (
    "schema_version",
    "record_type",
    "case_id",
    "task_type",
    "source_key",
    "source_family",
    "review_bucket",
    "priority",
    "hypothesis",
    "review_question",
    "decision_options",
    "doc_ids",
    "source_refs",
    "current_split",
    "proposed_splits",
    "candidate_documents",
    "evidence",
    "input_hash",
    "tool_name",
    "tool_version",
)

REVIEW_DECISION_REQUIRED_FIELDS: tuple[str, ...] = (
    "schema_version",
    "record_type",
    "decision_id",
    "case_id",
    "task_type",
    "decision",
    "selected_proposal_id",
    "reviewer",
    "reviewed_at",
    "note",
    "documents_have_identical_emails",
    "recommend_reocr",
    "case_input_hash",
    "source_key",
    "doc_ids",
    "source_refs",
    "case_snapshot",
    "tool_name",
    "tool_version",
)

SPLIT_DECISION_OPTIONS: tuple[dict[str, str], ...] = (
    {
        "value": "current_document_split_correct",
        "label": "No change -- current split is correct",
        "description": "Reject the candidate boundary because the current document split should stay as-is.",
    },
    {
        "value": "proposed_split_correct",
        "label": "Wrong split -- proposed split fixes it",
        "description": "Accept the displayed candidate boundary as the correct split fix.",
    },
    {
        "value": "needs_different_split",
        "label": "Wrong split -- but proposed split is wrong too",
        "description": "The current split is wrong, but this proposed boundary is not enough or not clearly correct.",
    },
    {
        "value": "uncertain",
        "label": "Uncertain / needs investigation",
        "description": "The reviewer cannot decide from this UI and wants more source context or LLM inspection.",
    },
)

CLUSTER_DECISION_OPTIONS: tuple[dict[str, str], ...] = (
    {
        "value": "cluster_correct",
        "label": "Cluster is correct",
        "description": "The items belong together as duplicates, near-duplicates, or members of one thread family.",
    },
    {
        "value": "cluster_incorrect",
        "label": "Cluster is incorrect",
        "description": "The current cluster should not be accepted as one duplicate/thread family.",
    },
    {
        "value": "uncertain",
        "label": "Uncertain / needs investigation",
        "description": "The reviewer wants more timestamp, source-document, header, or similarity inspection before deciding.",
    },
)

SourcePdfLookup = Mapping[str, Mapping[str, object]]


def _json_ready(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_ready(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return str(value)


def _iso_datetime(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ""


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _optional_int(value: object) -> int | None:
    text = string_value(value)
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _float_value(value: object) -> float:
    try:
        return float(string_value(value) or 0.0)
    except ValueError:
        return 0.0


def _truncate_text(value: object, max_chars: int) -> str:
    text = str(value or "")
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "..."


def _message_payload(message: EmailMessage, *, max_body_chars: int) -> dict[str, object]:
    body = normalize_body(message.body or "")
    return {
        "row_id": message.row_id or "",
        "message_index": message.message_index,
        "sent_at": _iso_datetime(message.sent_at),
        "subject": message.subject or "",
        "sender": message.sender or "",
        "to_recipients": string_value(message.metadata.get("to_recipients")),
        "cc_recipients": string_value(message.metadata.get("cc_recipients")),
        "bcc_recipients": string_value(message.metadata.get("bcc_recipients")),
        "attachments": string_value(message.metadata.get("attachments")),
        "body_length": len(message.body or ""),
        "body_preview": _truncate_text(body, max_body_chars),
    }


def document_payload(
    document: EmailDocument,
    *,
    max_body_chars: int = 4000,
    source_refs: Sequence[Mapping[str, str]] = (),
) -> dict[str, object]:
    """Return a bounded, source-aware view of the current parquet split."""

    source = classify_document_source(document)
    return {
        "doc_id": document.doc_id,
        "jmail_url": public_jmail_thread_url(document.doc_id),
        "source_refs": [dict(ref) for ref in source_refs],
        "source_key": source.source_key,
        "source_family": source.family,
        "source_label": source.label,
        "message_count": len(document.messages),
        "earliest_sent_at": _iso_datetime(document.earliest_sent_at),
        "latest_sent_at": _iso_datetime(document.latest_sent_at),
        "row_source_keys": list(document.metadata.get("row_source_keys") or ()),
        "messages": [_message_payload(message, max_body_chars=max_body_chars) for message in document.messages],
    }


def load_source_pdf_lookup(path: str | Path | None) -> dict[str, dict[str, object]]:
    """Load the optional reviewed DOJ source-PDF map keyed by lookup id."""

    if path is None:
        return {}
    source_path = Path(path).expanduser()
    if not source_path.exists():
        return {}
    return {
        string_value(record.get("lookup_key")).casefold(): record
        for record in load_reocr_source_pdf_records(source_path)
        if string_value(record.get("lookup_key"))
    }


def source_refs_for_doc_ids(
    doc_ids: Iterable[object],
    *,
    source_pdf_lookup: SourcePdfLookup | None = None,
    extra_jmail_urls: Iterable[object] = (),
) -> list[dict[str, str]]:
    """Return deduped browser/source references for a set of document ids."""

    lookup = source_pdf_lookup or {}
    refs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add_ref(ref_type: str, value: str, *, label: str = "") -> None:
        if not value:
            return
        key = (ref_type, value)
        if key in seen:
            return
        seen.add(key)
        refs.append({"type": ref_type, "label": label, "value": value})

    for doc_id in doc_ids:
        doc_text = string_value(doc_id)
        if not doc_text:
            continue
        add_ref("jmail_url", public_jmail_thread_url(doc_text), label=doc_text)
        source_record = lookup.get(source_pdf_lookup_key(doc_text).casefold())
        if source_record is None:
            continue
        source_url = string_value(source_record.get("source_pdf_url"))
        if source_url:
            add_ref("source_pdf_url", source_url, label=f"source PDF for {doc_text}")
        elif source_record.get("requires_mirror_lookup") is True:
            add_ref("source_pdf_lookup_required", source_pdf_lookup_key(doc_text), label=doc_text)

    for url in extra_jmail_urls:
        add_ref("jmail_url", string_value(url))
    return refs


def _finalize_case(record: dict[str, object]) -> dict[str, object]:
    payload = {key: value for key, value in record.items() if key != "input_hash"}
    record["input_hash"] = stable_json_hash(payload)
    validate_review_case_record(record)
    return record


def review_case_from_split_queue_row(
    row: Mapping[str, object],
    document: EmailDocument,
    *,
    source_pdf_lookup: SourcePdfLookup | None = None,
    tool_version: str = "",
    max_body_chars: int = 4000,
) -> dict[str, object]:
    """Convert one split-review queue row into a generic review case."""

    doc_id = string_value(row.get("doc_id"))
    row_id = string_value(row.get("row_id"))
    message_index = _optional_int(row.get("message_index"))
    candidate_index = _optional_int(row.get("candidate_index"))
    case_id = split_boundary_case_id(
        doc_id=doc_id,
        row_id=row_id,
        message_index=message_index,
        candidate_index=candidate_index,
    )
    cluster_doc_ids = pipe_split(row.get("cluster_match_doc_ids"))
    source_refs = source_refs_for_doc_ids(
        (doc_id, *cluster_doc_ids),
        source_pdf_lookup=source_pdf_lookup,
        extra_jmail_urls=pipe_split(row.get("cluster_match_jmail_urls")),
    )
    proposal_id = f"split-candidate-{candidate_index if candidate_index is not None else 0}"
    evidence = {
        "review_id": string_value(row.get("review_id")),
        "hypothesis_label": string_value(row.get("hypothesis_label")),
        "severity": string_value(row.get("severity")),
        "evidence_score": _float_value(row.get("evidence_score")),
        "marker_type": string_value(row.get("marker_type")),
        "reason_codes": list(pipe_split(row.get("reason_codes"))),
        "possible_missing_split": string_value(row.get("possible_missing_split")),
        "likely_already_split": string_value(row.get("likely_already_split")),
        "possible_missing_cluster_split": string_value(row.get("possible_missing_cluster_split")),
        "likely_split_elsewhere_in_cluster": string_value(row.get("likely_split_elsewhere_in_cluster")),
        "body_fingerprint": string_value(row.get("body_fingerprint")),
        "cluster_match_doc_ids": list(cluster_doc_ids),
        "cluster_match_jmail_urls": list(pipe_split(row.get("cluster_match_jmail_urls"))),
    }
    proposed_split = {
        "proposal_id": proposal_id,
        "proposal_type": "split_boundary",
        "label": "Split candidate boundary into a separate message",
        "doc_id": doc_id,
        "row_id": row_id,
        "message_index": message_index,
        "candidate_index": candidate_index,
        "line_start": _optional_int(row.get("line_start")),
        "line_end": _optional_int(row.get("line_end")),
        "parsed_from": string_value(row.get("parsed_from")),
        "parsed_date": string_value(row.get("parsed_date")),
        "parsed_subject": string_value(row.get("parsed_subject")),
        "snippet_before": string_value(row.get("snippet_before")),
        "snippet_after": string_value(row.get("snippet_after")),
        "evidence": evidence,
    }
    source_key = string_value(row.get("source_key")) or classify_document_source(document).source_key
    source_family = string_value(row.get("source_family")) or classify_document_source(document).family
    case = {
        "schema_version": SCHEMA_VERSION,
        "record_type": REVIEW_CASE_RECORD_TYPE,
        "case_id": case_id,
        "task_type": SPLIT_BOUNDARY_TASK,
        "source_key": source_key,
        "source_family": source_family,
        "review_bucket": string_value(row.get("review_bucket")) or "ambiguous_boundary",
        "priority": _float_value(row.get("evidence_score")),
        "hypothesis": "A nested or forwarded message boundary may be missing in the current document split.",
        "review_question": "Does the proposed boundary identify the correct split for this document?",
        "decision_options": list(SPLIT_DECISION_OPTIONS),
        "doc_ids": [doc_id],
        "source_refs": source_refs,
        "current_split": document_payload(
            document,
            max_body_chars=max_body_chars,
            source_refs=source_refs_for_doc_ids((doc_id,), source_pdf_lookup=source_pdf_lookup),
        ),
        "proposed_splits": [proposed_split],
        "candidate_documents": [],
        "evidence": {
            **evidence,
            "source_label": string_value(row.get("source_label")),
            "source_sender": string_value(row.get("source_sender")),
            "source_subject": string_value(row.get("source_subject")),
        },
        "input_hash": "",
        "tool_name": REVIEW_BUILD_TOOL_NAME,
        "tool_version": tool_version,
    }
    return _finalize_case(case)


def _member_source_keys(members: Sequence[ClusterMemberRecord]) -> tuple[str, ...]:
    return tuple(sorted({classify_document_source(member.document).source_key for member in members}))


def _member_source_families(members: Sequence[ClusterMemberRecord]) -> tuple[str, ...]:
    return tuple(sorted({classify_document_source(member.document).family for member in members}))


def _cluster_review_bucket_from_summary(
    entry: ClusterQueueEntry,
    *,
    source_keys: Sequence[str],
    sanitized_fragment_count: int,
) -> str:
    if sanitized_fragment_count:
        return "sanitized_fragment_cluster"
    if len(set(source_keys)) > 1:
        return "multi_source_cluster"
    if entry.cluster_size >= 10:
        return "large_cluster"
    return "ordinary_cluster"


def _sanitized_fragment_count(doc_ids: Iterable[str]) -> int:
    return sum(1 for doc_id in doc_ids if "::sanitized:" in str(doc_id))


def review_case_from_cluster_entry(
    entry: ClusterQueueEntry,
    members: Sequence[ClusterMemberRecord],
    *,
    cluster_output_dir: str | Path,
    members_per_case: int = 5,
    all_member_doc_ids: Sequence[str] | None = None,
    sanitized_fragment_count: int | None = None,
    review_bucket: str | None = None,
    source_pdf_lookup: SourcePdfLookup | None = None,
    tool_version: str = "",
    max_body_chars: int = 2500,
) -> dict[str, object]:
    """Convert one linked-cluster candidate into a generic review case."""

    if members_per_case <= 0:
        raise ValueError("members_per_case must be positive")

    sample_members = tuple(members[:members_per_case])
    all_doc_ids = tuple(all_member_doc_ids or tuple(member.source_doc_id or member.doc_id for member in members))
    sample_doc_ids = tuple(member.source_doc_id or member.doc_id for member in sample_members)
    fingerprint = cluster_fingerprint(all_doc_ids)
    source_keys = _member_source_keys(sample_members)
    source_families = _member_source_families(sample_members)
    source_key = source_keys[0] if len(source_keys) == 1 else "mixed_provenance" if source_keys else "unknown"
    source_family = source_families[0] if len(source_families) == 1 else "mixed" if source_families else "unknown"
    sanitized_count = (
        sum(1 for member in members if member.is_sanitized_fragment)
        if sanitized_fragment_count is None
        else int(sanitized_fragment_count)
    )
    case_review_bucket = review_bucket or _cluster_review_bucket_from_summary(
        entry,
        source_keys=source_keys,
        sanitized_fragment_count=sanitized_count,
    )
    case_id = f"duplicate_cluster:{entry.cluster_id}:{fingerprint}"
    candidate_documents = [
        document_payload(
            member.document,
            max_body_chars=max_body_chars,
            source_refs=source_refs_for_doc_ids((member.source_doc_id or member.doc_id,), source_pdf_lookup=source_pdf_lookup),
        )
        for member in sample_members
    ]
    case = {
        "schema_version": SCHEMA_VERSION,
        "record_type": REVIEW_CASE_RECORD_TYPE,
        "case_id": case_id,
        "task_type": DUPLICATE_CLUSTER_TASK,
        "source_key": source_key,
        "source_family": source_family,
        "review_bucket": case_review_bucket,
        "priority": float(entry.cluster_size),
        "hypothesis": "These documents may be duplicate snapshots, subsets, or supersets of the same underlying email/thread.",
        "review_question": "Should these documents stay in one duplicate/thread-family cluster?",
        "decision_options": list(CLUSTER_DECISION_OPTIONS),
        "doc_ids": list(sample_doc_ids),
        "source_refs": source_refs_for_doc_ids(sample_doc_ids, source_pdf_lookup=source_pdf_lookup),
        "current_split": {"documents": candidate_documents},
        "proposed_splits": [],
        "candidate_documents": candidate_documents,
        "evidence": {
            "cluster_output_dir": str(Path(cluster_output_dir).expanduser().resolve()),
            "cluster_id": entry.cluster_id,
            "cluster_fingerprint": fingerprint,
            "cluster_size": entry.cluster_size,
            "source_doc_count": entry.source_doc_count,
            "sample_doc_ids": list(sample_doc_ids),
            "omitted_member_count": max(len(all_doc_ids) - len(sample_members), 0),
            "sanitized_fragment_count": sanitized_count,
            "source_keys": list(source_keys),
            "source_families": list(source_families),
            "top_subjects": entry.top_subjects,
            "top_senders": entry.top_senders,
            "sample_subjects": [member.preview_subject for member in sample_members],
            "sample_senders": [member.preview_sender for member in sample_members],
            "sample_previews": [member.preview_text for member in sample_members],
        },
        "input_hash": "",
        "tool_name": REVIEW_BUILD_TOOL_NAME,
        "tool_version": tool_version,
    }
    return _finalize_case(case)


def _stratify_cases(cases: Sequence[Mapping[str, object]], *, limit: int | None) -> list[dict[str, object]]:
    """Round-robin cases across task/source/bucket strata."""

    grouped: dict[tuple[str, str, str], list[Mapping[str, object]]] = defaultdict(list)
    for case in cases:
        key = (
            string_value(case.get("task_type")),
            string_value(case.get("source_key")) or "unknown",
            string_value(case.get("review_bucket")) or "unknown",
        )
        grouped[key].append(case)

    bucket_rows: list[tuple[tuple[str, str, str], list[Mapping[str, object]]]] = []
    for key, values in grouped.items():
        bucket_rows.append(
            (
                key,
                sorted(
                    values,
                    key=lambda item: (
                        -_float_value(item.get("priority")),
                        string_value(item.get("case_id")),
                    ),
                ),
            )
        )
    bucket_rows.sort(key=lambda item: item[0])

    selected: list[dict[str, object]] = []
    max_rows = None if limit is None else max(int(limit), 0)
    index = 0
    while True:
        added = False
        for _key, values in bucket_rows:
            if index >= len(values):
                continue
            if max_rows is not None and len(selected) >= max_rows:
                return selected
            selected.append(dict(values[index]))
            added = True
        if not added:
            break
        index += 1
    return selected


def build_split_review_cases(
    connection: CorpusConnection,
    *,
    source_pdf_lookup: SourcePdfLookup | None = None,
    split_limit: int | None = None,
    split_per_bucket: int | None = None,
    split_min_severity: str = "medium",
    split_scan_limit_docs: int | None = None,
    split_scan_limit_per_source: int | None = 500,
    split_source_keys: Sequence[str] = (),
    cluster_map_path: str | Path | None = None,
    batch_size: int = 5000,
    max_body_chars: int = 4000,
) -> list[dict[str, object]]:
    """Build split-boundary review cases from nested-message audit evidence."""

    documents = CorpusDocuments(connection)
    summaries = CorpusSummaries(connection)
    audit_rows = [
        row.to_csv_row()
        for row in iter_nested_message_audit_rows(
            documents,
            summaries,
            source_keys=split_source_keys,
            limit_per_source=split_scan_limit_per_source,
            batch_size=batch_size,
            min_severity=split_min_severity,
            limit_docs=split_scan_limit_docs,
            cluster_map_path=cluster_map_path,
        )
    ]
    review_rows = build_split_review_queue_rows(
        audit_rows,
        limit=split_limit,
        per_bucket=split_per_bucket,
        min_severity=split_min_severity,
    )
    doc_ids = [string_value(row.get("doc_id")) for row in review_rows if string_value(row.get("doc_id"))]
    documents_by_id = {document.doc_id: document for document in documents.fetch_documents(doc_ids)}
    cases: list[dict[str, object]] = []
    for row in review_rows:
        document = documents_by_id.get(string_value(row.get("doc_id")))
        if document is None:
            continue
        cases.append(
            review_case_from_split_queue_row(
                row,
                document,
                source_pdf_lookup=source_pdf_lookup,
                max_body_chars=max_body_chars,
            )
        )
    return cases


def build_cluster_review_cases(
    *,
    corpus_path: str | Path,
    cluster_output_dir: str | Path,
    database_path: str | Path | None = None,
    source_pdf_lookup: SourcePdfLookup | None = None,
    cluster_limit: int | None = None,
    cluster_min_size: int = 2,
    cluster_members_per_case: int = 5,
    cluster_search_text: str = "",
    max_body_chars: int = 2500,
) -> list[dict[str, object]]:
    """Build probable-duplicate review cases from linked-cluster artifacts."""

    store = ClusterAuditStore(cluster_output_dir, corpus_path, database_path=database_path)
    try:
        entries = store.cluster_queue(
            min_cluster_size=cluster_min_size,
            search_text=cluster_search_text,
            limit=cluster_limit,
        )
        cluster_ids = tuple(entry.cluster_id for entry in entries)
        member_refs_by_cluster = store.cluster_member_refs_many(cluster_ids)
        sample_members_by_cluster = store.cluster_sample_members_many(cluster_ids, limit=cluster_members_per_case)
        cases: list[dict[str, object]] = []
        for entry in entries:
            member_refs = member_refs_by_cluster.get(entry.cluster_id, ())
            sample_members = sample_members_by_cluster.get(entry.cluster_id, ())
            all_member_doc_ids = tuple(source_doc_id or doc_id for doc_id, source_doc_id in member_refs)
            sanitized_count = _sanitized_fragment_count(doc_id for doc_id, _source_doc_id in member_refs)
            source_keys = _member_source_keys(sample_members)
            cases.append(
                review_case_from_cluster_entry(
                    entry,
                    sample_members,
                    cluster_output_dir=cluster_output_dir,
                    members_per_case=cluster_members_per_case,
                    all_member_doc_ids=all_member_doc_ids,
                    sanitized_fragment_count=sanitized_count,
                    review_bucket=_cluster_review_bucket_from_summary(
                        entry,
                        source_keys=source_keys,
                        sanitized_fragment_count=sanitized_count,
                    ),
                    source_pdf_lookup=source_pdf_lookup,
                    max_body_chars=max_body_chars,
                )
            )
        return cases
    finally:
        store.close()


def build_review_cases(
    *,
    corpus_path: str | Path,
    database_path: str | Path | None = None,
    source_pdf_map: str | Path | None = DEFAULT_REVIEW_SOURCE_PDF_MAP,
    include_split: bool = True,
    include_clusters: bool = True,
    total_limit: int | None = None,
    cluster_output_dir: str | Path = "maps",
    cluster_map_path: str | Path | None = "maps/linked_document_clusters.jsonl",
    split_limit: int | None = None,
    split_per_bucket: int | None = None,
    split_min_severity: str = "medium",
    split_scan_limit_docs: int | None = None,
    split_scan_limit_per_source: int | None = 500,
    split_source_keys: Sequence[str] = (),
    cluster_limit: int | None = None,
    cluster_min_size: int = 2,
    cluster_members_per_case: int = 5,
    cluster_search_text: str = "",
    batch_size: int = 5000,
    max_body_chars: int = 4000,
) -> list[dict[str, object]]:
    """Build a mixed, source-stratified v1 review queue."""

    source_pdf_lookup = load_source_pdf_lookup(source_pdf_map)
    cases: list[dict[str, object]] = []
    if include_split:
        connection = CorpusConnection(corpus_path, database_path=database_path)
        try:
            cases.extend(
                build_split_review_cases(
                    connection,
                    source_pdf_lookup=source_pdf_lookup,
                    split_limit=split_limit,
                    split_per_bucket=split_per_bucket,
                    split_min_severity=split_min_severity,
                    split_scan_limit_docs=split_scan_limit_docs,
                    split_scan_limit_per_source=split_scan_limit_per_source,
                    split_source_keys=split_source_keys,
                    cluster_map_path=cluster_map_path,
                    batch_size=batch_size,
                    max_body_chars=max_body_chars,
                )
            )
        finally:
            connection.close()
    if include_clusters:
        cases.extend(
            build_cluster_review_cases(
                corpus_path=corpus_path,
                cluster_output_dir=cluster_output_dir,
                database_path=database_path,
                source_pdf_lookup=source_pdf_lookup,
                cluster_limit=cluster_limit,
                cluster_min_size=cluster_min_size,
                cluster_members_per_case=cluster_members_per_case,
                cluster_search_text=cluster_search_text,
                max_body_chars=min(max_body_chars, 2500),
            )
        )
    return _stratify_cases(cases, limit=total_limit)


def validate_review_case_record(record: Mapping[str, object], *, line_number: int | None = None) -> None:
    prefix = f"line {line_number}: " if line_number is not None else ""
    missing = [field for field in REVIEW_CASE_REQUIRED_FIELDS if field not in record]
    if missing:
        raise ValueError(f"{prefix}missing required fields: {', '.join(missing)}")
    if record["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"{prefix}unsupported schema_version: {record['schema_version']!r}")
    if record["record_type"] != REVIEW_CASE_RECORD_TYPE:
        raise ValueError(f"{prefix}unsupported record_type: {record['record_type']!r}")
    if record["task_type"] not in SUPPORTED_TASK_TYPES:
        raise ValueError(f"{prefix}unsupported task_type: {record['task_type']!r}")
    for field in ("case_id", "source_key", "source_family", "review_bucket", "hypothesis", "review_question", "input_hash", "tool_name"):
        if not string_value(record.get(field)):
            raise ValueError(f"{prefix}{field} must be non-empty")
    if not isinstance(record.get("decision_options"), list) or not record.get("decision_options"):
        raise ValueError(f"{prefix}decision_options must be a non-empty list")
    for option in record.get("decision_options", []):
        if (
            not isinstance(option, Mapping)
            or not string_value(option.get("value"))
            or not string_value(option.get("label"))
            or not string_value(option.get("description"))
        ):
            raise ValueError(f"{prefix}decision_options entries must contain value, label, and description")
    for field in ("doc_ids", "source_refs", "proposed_splits", "candidate_documents"):
        if not isinstance(record.get(field), list):
            raise ValueError(f"{prefix}{field} must be a list")
    for field in ("current_split", "evidence"):
        if not isinstance(record.get(field), Mapping):
            raise ValueError(f"{prefix}{field} must be an object")
    if not isinstance(record.get("tool_version"), str):
        raise ValueError(f"{prefix}tool_version must be a string")


def validate_review_case_records(records: Iterable[Mapping[str, object]]) -> None:
    seen: set[str] = set()
    for line_number, record in enumerate(records, start=1):
        validate_review_case_record(record, line_number=line_number)
        case_id = string_value(record.get("case_id"))
        if case_id in seen:
            raise ValueError(f"line {line_number}: duplicate case_id: {case_id}")
        seen.add(case_id)


def load_review_cases(path: str | Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    with Path(path).expanduser().open("r", encoding="utf-8") as handle:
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
            records.append(record)
    validate_review_case_records(records)
    return records


def write_review_cases(path: str | Path, records: Sequence[Mapping[str, object]]) -> Path:
    validate_review_case_records(records)
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(_json_ready(record), ensure_ascii=False, sort_keys=True))
            handle.write("\n")
    return output


def _decision_options_for_case(case: Mapping[str, object]) -> set[str]:
    options = case.get("decision_options")
    if not isinstance(options, list):
        return set()
    return {string_value(option.get("value")) for option in options if isinstance(option, Mapping)}


def review_decision_record(
    case: Mapping[str, object],
    *,
    decision: str,
    selected_proposal_id: str = "",
    reviewer: str = "",
    note: str = "",
    documents_have_identical_emails: bool | None = None,
    recommend_reocr: bool | None = None,
    reviewed_at: str | None = None,
    tool_name: str = REVIEW_SERVE_TOOL_NAME,
    tool_version: str = "",
) -> dict[str, object]:
    """Return one append-only decision record for a review case."""

    validate_review_case_record(case)
    decision_text = string_value(decision)
    if decision_text not in _decision_options_for_case(case):
        raise ValueError(f"invalid decision for {case['case_id']}: {decision!r}")
    identical_emails = False if documents_have_identical_emails is None else bool(documents_have_identical_emails)
    if identical_emails and string_value(case.get("task_type")) != DUPLICATE_CLUSTER_TASK:
        raise ValueError("documents_have_identical_emails is only valid for duplicate-cluster cases")
    reviewed_at_text = reviewed_at or _utc_now_text()
    reocr_recommended = False if recommend_reocr is None else bool(recommend_reocr)
    payload = {
        "case_id": string_value(case.get("case_id")),
        "decision": decision_text,
        "selected_proposal_id": string_value(selected_proposal_id),
        "reviewer": string_value(reviewer),
        "reviewed_at": reviewed_at_text,
        "note": string_value(note),
        "documents_have_identical_emails": identical_emails,
        "recommend_reocr": reocr_recommended,
    }
    payload_hash = stable_json_hash(payload)[:12]
    record = {
        "schema_version": SCHEMA_VERSION,
        "record_type": REVIEW_DECISION_RECORD_TYPE,
        "decision_id": f"document_review_decision:{payload['case_id']}:{reviewed_at_text}:{payload_hash}",
        "case_id": payload["case_id"],
        "task_type": string_value(case.get("task_type")),
        "decision": decision_text,
        "selected_proposal_id": payload["selected_proposal_id"],
        "reviewer": payload["reviewer"],
        "reviewed_at": reviewed_at_text,
        "note": payload["note"],
        "documents_have_identical_emails": identical_emails,
        "recommend_reocr": reocr_recommended,
        "case_input_hash": string_value(case.get("input_hash")),
        "source_key": string_value(case.get("source_key")),
        "doc_ids": list(case.get("doc_ids") or ()),
        "source_refs": list(case.get("source_refs") or ()),
        "case_snapshot": dict(case),
        "tool_name": tool_name,
        "tool_version": tool_version,
    }
    validate_review_decision_record(record)
    return record


def validate_review_decision_record(record: Mapping[str, object], *, line_number: int | None = None) -> None:
    prefix = f"line {line_number}: " if line_number is not None else ""
    missing = [field for field in REVIEW_DECISION_REQUIRED_FIELDS if field not in record]
    if missing:
        raise ValueError(f"{prefix}missing required fields: {', '.join(missing)}")
    if record["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"{prefix}unsupported schema_version: {record['schema_version']!r}")
    if record["record_type"] != REVIEW_DECISION_RECORD_TYPE:
        raise ValueError(f"{prefix}unsupported record_type: {record['record_type']!r}")
    if record["task_type"] not in SUPPORTED_TASK_TYPES:
        raise ValueError(f"{prefix}unsupported task_type: {record['task_type']!r}")
    for field in ("decision_id", "case_id", "decision", "reviewed_at", "case_input_hash", "source_key", "tool_name"):
        if not string_value(record.get(field)):
            raise ValueError(f"{prefix}{field} must be non-empty")
    for field in ("selected_proposal_id", "reviewer", "note", "tool_version"):
        if not isinstance(record.get(field), str):
            raise ValueError(f"{prefix}{field} must be a string")
    if not isinstance(record.get("documents_have_identical_emails"), bool):
        raise ValueError(f"{prefix}documents_have_identical_emails must be a boolean")
    if not isinstance(record.get("recommend_reocr"), bool):
        raise ValueError(f"{prefix}recommend_reocr must be a boolean")
    for field in ("doc_ids", "source_refs"):
        if not isinstance(record.get(field), list):
            raise ValueError(f"{prefix}{field} must be a list")
    for field in ("case_snapshot",):
        if not isinstance(record.get(field), Mapping):
            raise ValueError(f"{prefix}{field} must be an object")
    try:
        datetime.fromisoformat(string_value(record.get("reviewed_at")).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{prefix}reviewed_at must be ISO-8601") from None


def load_review_decisions(path: str | Path, *, missing_ok: bool = False) -> list[dict[str, object]]:
    decision_path = Path(path).expanduser()
    if not decision_path.exists():
        if missing_ok:
            return []
        raise FileNotFoundError(f"review decision file not found: {decision_path}")
    records: list[dict[str, object]] = []
    with decision_path.open("r", encoding="utf-8") as handle:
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
            validate_review_decision_record(record, line_number=line_number)
            records.append(record)
    return records


def latest_review_decisions_by_case(path: str | Path, *, missing_ok: bool = True) -> dict[str, dict[str, object]]:
    latest: dict[str, dict[str, object]] = {}
    for record in load_review_decisions(path, missing_ok=missing_ok):
        latest[string_value(record.get("case_id"))] = record
    return latest


def append_review_decision(path: str | Path, record: Mapping[str, object]) -> Path:
    validate_review_decision_record(record)
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_json_ready(record), ensure_ascii=False, sort_keys=True))
        handle.write("\n")
    return output


def queue_summary(cases: Sequence[Mapping[str, object]]) -> dict[str, object]:
    task_counts: dict[str, int] = defaultdict(int)
    source_counts: dict[str, int] = defaultdict(int)
    bucket_counts: dict[str, int] = defaultdict(int)
    for case in cases:
        task_counts[string_value(case.get("task_type")) or "unknown"] += 1
        source_counts[string_value(case.get("source_key")) or "unknown"] += 1
        bucket_counts[string_value(case.get("review_bucket")) or "unknown"] += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "case_count": len(cases),
        "task_counts": dict(sorted(task_counts.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "bucket_counts": dict(sorted(bucket_counts.items())),
    }


def cases_to_tsv_preview(cases: Sequence[Mapping[str, object]]) -> str:
    rows = ["case_id\ttask_type\tsource_key\treview_bucket\tdoc_ids\thypothesis"]
    for case in cases:
        rows.append(
            "\t".join(
                [
                    string_value(case.get("case_id")),
                    string_value(case.get("task_type")),
                    string_value(case.get("source_key")),
                    string_value(case.get("review_bucket")),
                    pipe_join(case.get("doc_ids") or ()),
                    string_value(case.get("hypothesis")),
                ]
            )
        )
    return "\n".join(rows) + "\n"


__all__ = [
    "CLUSTER_DECISION_OPTIONS",
    "DEFAULT_REVIEW_DECISIONS_PATH",
    "DEFAULT_REVIEW_SOURCE_PDF_MAP",
    "DUPLICATE_CLUSTER_TASK",
    "REVIEW_CASE_RECORD_TYPE",
    "REVIEW_DECIDE_TOOL_NAME",
    "REVIEW_DECISION_RECORD_TYPE",
    "REVIEW_SERVE_TOOL_NAME",
    "SCHEMA_VERSION",
    "SPLIT_BOUNDARY_TASK",
    "SPLIT_DECISION_OPTIONS",
    "append_review_decision",
    "build_cluster_review_cases",
    "build_review_cases",
    "build_split_review_cases",
    "cases_to_tsv_preview",
    "document_payload",
    "latest_review_decisions_by_case",
    "load_review_cases",
    "load_review_decisions",
    "load_source_pdf_lookup",
    "queue_summary",
    "review_case_from_cluster_entry",
    "review_case_from_split_queue_row",
    "review_decision_record",
    "source_refs_for_doc_ids",
    "validate_review_case_record",
    "validate_review_case_records",
    "validate_review_decision_record",
    "write_review_cases",
]

"""Public workflow for split-boundary candidate CSV/JSONL output."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import re
from typing import Iterator, Mapping, Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.provenance import classify_document_source
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.subject import normalize_subject

from jmail_utils.repair.audit.split.constants import AUDIT_CSV_FIELDS, SEVERITY_ORDER
from jmail_utils.repair.audit.split.detectors import _candidate_payload_text, scan_nested_message_candidates
from jmail_utils.repair.audit.split.examples import _collect_example_row, _write_examples_markdown
from jmail_utils.repair.audit.split.linked import (
    _cluster_member_ids_for_matching,
    load_linked_document_cluster_map,
    row_with_cluster_evidence,
)
from jmail_utils.repair.audit.split.matching import (
    _best_body_overlap,
    _match_reason_codes,
    _match_row_key,
    _same_document_match_evidence,
)
from jmail_utils.repair.audit.split.models import (
    HeaderBlockCandidate,
    LinkedClusterEntry,
    NestedMessageAuditResult,
    NestedMessageAuditRow,
)
from jmail_utils.repair.audit.split.scoring import _append_reason, _severity_from_score
from jmail_utils.repair.audit.split.text import (
    _body_fingerprint,
    _body_view_counts,
    _candidate_context_text,
    _low_trust_candidate_context_reason,
    _normalized_token_count,
    _same_instant_or_date,
    _single_metadata_value,
    _snippet,
    normalize_body_newlines,
)

_FORWARDED_SUBJECT_PREFIX_RE = re.compile(r"^\s*(?:fw|fwd)\s*:", re.IGNORECASE)


def _forwarded_wrapper_subject_matches(source_subject: str | None, nested_subject: str | None) -> bool:
    source = normalize_subject(source_subject)
    nested = normalize_subject(nested_subject)
    if source == nested:
        return True
    if not source or not nested:
        return False

    source_tokens = source.split()
    nested_tokens = nested.split()
    shorter = nested if len(nested) <= len(source) else source
    longer = source if len(nested) <= len(source) else nested
    shorter_tokens = nested_tokens if len(nested) <= len(source) else source_tokens
    if len(shorter_tokens) < 5 and len(shorter) < 30:
        return False
    return longer.startswith(shorter)


def _likely_normal_forwarded_wrapper_context(
    *,
    source_key: str,
    source_subject: str | None,
    candidate: HeaderBlockCandidate,
) -> bool:
    """Return whether a header block looks like preserved forwarded-body context.

    In the leak/reconstructed sources, top-level ``FW:`` rows often store the
    forwarded message headers as body content. Those are useful quote-history
    boundaries, but browser review showed they are not automatically missing
    source-document splits.
    """

    if source_key not in {"jeeproject_yahoo_leak", "ehud_barak_reconstructed_leak"}:
        return False
    if not source_subject or not _FORWARDED_SUBJECT_PREFIX_RE.match(source_subject):
        return False
    if "compact_header_block" not in candidate.reason_codes:
        return False
    if not candidate.parsed_subject:
        return False
    return _forwarded_wrapper_subject_matches(source_subject, candidate.parsed_subject)


def _allow_multi_quoted_transport_headers(source_key: str) -> bool:
    return source_key in {"jeeproject_yahoo_leak", "ehud_barak_reconstructed_leak"}


def _likely_eml_quoted_history_marker_only_context(
    *,
    source_key: str,
    doc_message_count: int,
    candidate: HeaderBlockCandidate,
) -> bool:
    """Return whether a marker-only candidate is just deep quoted EML history."""

    if source_key not in {"jeeproject_yahoo_leak", "ehud_barak_reconstructed_leak"}:
        return False
    if doc_message_count <= 1:
        return False
    if not candidate.marker_type.startswith("explicit_"):
        return False
    if "compact_header_block" in candidate.reason_codes:
        return False
    if candidate.parsed_from or candidate.parsed_date is not None or candidate.parsed_subject:
        return False
    return bool(candidate.raw_marker_line and candidate.raw_marker_line.lstrip().startswith(">"))


def audit_document(document: EmailDocument, *, snippet_lines: int = 4) -> tuple[NestedMessageAuditRow, ...]:
    rows: list[NestedMessageAuditRow] = []
    doc_message_count = len(document.messages)
    doc_reason = "single_row_doc" if doc_message_count == 1 else "multi_row_doc"
    source_descriptor = classify_document_source(document)
    scanned_by_message: dict[tuple[str | None, int | None], tuple[HeaderBlockCandidate, ...]] = {}
    allow_multi_quoted_transport_headers = _allow_multi_quoted_transport_headers(source_descriptor.source_key)

    for message in document.messages:
        scanned_by_message[(message.row_id, message.message_index)] = scan_nested_message_candidates(
            message.body,
            allow_multi_quoted_transport_headers=allow_multi_quoted_transport_headers,
        )

    for message in document.messages:
        candidates = scanned_by_message[(message.row_id, message.message_index)]
        compact_count = sum(1 for candidate in candidates if "compact_header_block" in candidate.reason_codes)
        any_parsed_identity = any(candidate.parsed_date is not None or bool(candidate.parsed_from) for candidate in candidates)
        lines = normalize_body_newlines(message.body).split("\n")
        source_view = _body_view_counts(message.body)
        for candidate_index, candidate in enumerate(candidates):
            same_doc_matches = _same_document_match_evidence(document, message, candidate, lines)
            same_doc_match_count = len(same_doc_matches)
            likely_already_split = same_doc_match_count > 0
            reasons = list(candidate.reason_codes)
            score = candidate.evidence_score
            reasons.append(doc_reason)

            candidate_context = _candidate_context_text(lines, candidate.line_start, candidate.line_end)
            candidate_payload = _candidate_payload_text(lines, candidate.line_start, candidate.line_end)
            candidate_payload_token_count = _normalized_token_count(candidate_payload)
            low_trust_reason = _low_trust_candidate_context_reason(candidate_context)
            if low_trust_reason:
                _append_reason(reasons, "low_trust_candidate_context")
                _append_reason(reasons, f"low_trust_{low_trust_reason}")
                score -= 0.75

            if source_view[1] >= 20 and source_view[1] > max(source_view[0] * 2, 20):
                _append_reason(reasons, "source_high_quoted_burden")

            if compact_count >= 2:
                _append_reason(reasons, "multiple_header_blocks")
                score += 0.7

            if candidate.parsed_date is not None and message.sent_at is not None:
                if _same_instant_or_date(candidate.parsed_date, message.sent_at):
                    score -= 0.45
                else:
                    _append_reason(reasons, "nested_date_differs_from_source")
                    score += 0.9

            if candidate.parsed_subject and message.subject:
                nested_subject = normalize_subject(candidate.parsed_subject)
                source_subject = normalize_subject(message.subject)
                if nested_subject and source_subject and nested_subject != source_subject:
                    _append_reason(reasons, "nested_subject_differs_from_source")
                    score += 0.35

            normal_forwarded_wrapper_context = _likely_normal_forwarded_wrapper_context(
                source_key=source_descriptor.source_key,
                source_subject=message.subject,
                candidate=candidate,
            )
            if normal_forwarded_wrapper_context:
                _append_reason(reasons, "normal_forwarded_wrapper_context")
                score -= 4.0

            eml_quoted_history_marker_only_context = _likely_eml_quoted_history_marker_only_context(
                source_key=source_descriptor.source_key,
                doc_message_count=doc_message_count,
                candidate=candidate,
            )
            if eml_quoted_history_marker_only_context:
                _append_reason(reasons, "eml_quoted_history_marker_only_context")
                score -= 2.0

            if likely_already_split:
                _append_reason(reasons, "possibly_already_split_same_doc")
                score -= 1.15

            severity = _severity_from_score(score)
            if (
                not normal_forwarded_wrapper_context
                and not likely_already_split
                and doc_message_count == 1
                and compact_count >= 2
                and any_parsed_identity
                and "compact_header_block" in candidate.reason_codes
            ):
                severity = "high"
                score = max(score, 6.0)
            if (
                not normal_forwarded_wrapper_context
                and not likely_already_split
                and "compact_header_block" in candidate.reason_codes
                and any(code in candidate.reason_codes for code in ("explicit_forward_marker", "explicit_original_message_marker"))
                and "nested_date_differs_from_source" in reasons
            ):
                severity = "high"
                score = max(score, 6.0)
            if normal_forwarded_wrapper_context and severity != "low":
                severity = "low"
            if eml_quoted_history_marker_only_context and severity != "low":
                severity = "low"
            if low_trust_reason and severity == "high":
                severity = "medium"
            if likely_already_split and severity == "high":
                severity = "medium"

            possible_missing_split = SEVERITY_ORDER[severity] >= SEVERITY_ORDER["medium"] and not likely_already_split
            if possible_missing_split:
                _append_reason(reasons, "likely_missing_split")

            rows.append(
                NestedMessageAuditRow(
                    doc_id=document.doc_id,
                    row_id=message.row_id,
                    message_index=message.message_index,
                    source_sent_at=message.sent_at,
                    source_sender=message.sender,
                    source_subject=message.subject,
                    source_body_len=len(message.body or ""),
                    candidate_index=candidate_index,
                    marker_type=candidate.marker_type,
                    line_start=candidate.line_start,
                    line_end=candidate.line_end,
                    parsed_from=candidate.parsed_from,
                    parsed_to=candidate.parsed_to,
                    parsed_cc=candidate.parsed_cc,
                    parsed_date_raw=candidate.parsed_date_raw,
                    parsed_date=candidate.parsed_date,
                    parsed_subject=candidate.parsed_subject,
                    parsed_message_ids=candidate.parsed_message_ids,
                    header_labels=candidate.header_labels,
                    evidence_score=round(max(score, 0.0), 3),
                    severity=severity,
                    reason_codes=tuple(dict.fromkeys(reasons)),
                    doc_message_count=doc_message_count,
                    same_doc_match_count=same_doc_match_count,
                    likely_already_split=likely_already_split,
                    possible_missing_split=possible_missing_split,
                    snippet_before=_snippet(lines, candidate.line_start, candidate.line_start, before=snippet_lines, after=0),
                    snippet_after=_snippet(lines, candidate.line_end, candidate.line_end, before=0, after=snippet_lines),
                    body_fingerprint=_body_fingerprint(candidate_context),
                    same_doc_match_row_ids=tuple(_match_row_key(match) for match in same_doc_matches[:20]),
                    same_doc_match_reasons=_match_reason_codes(same_doc_matches),
                    same_doc_best_body_overlap=_best_body_overlap(same_doc_matches),
                    source_lead_in_token_count=source_view[0],
                    source_quoted_token_count=source_view[1],
                    source_quoted_to_lead_ratio=source_view[2],
                    candidate_payload_token_count=candidate_payload_token_count,
                    source_key=source_descriptor.source_key,
                    source_family=source_descriptor.family,
                    source_label=source_descriptor.label,
                    account_email=_single_metadata_value(document.metadata.get("account_email")),
                    folder_path=_single_metadata_value(document.metadata.get("folder_path")),
                    email_drop_id=_single_metadata_value(document.metadata.get("email_drop_id")),
                    release_batch=_single_metadata_value(document.metadata.get("release_batch")),
                )
            )
    return tuple(rows)

def iter_nested_message_audit_rows(
    documents: CorpusDocuments,
    summaries: CorpusSummaries,
    *,
    doc_ids: Sequence[str] | None = None,
    source_keys: Sequence[str] | None = None,
    limit_per_source: int | None = None,
    batch_size: int = 5000,
    min_severity: str = "medium",
    limit_docs: int | None = None,
    snippet_lines: int = 4,
    cluster_map_path: str | Path | None = None,
    cluster_max_docs: int | None = 250,
) -> Iterator[NestedMessageAuditRow]:
    min_level = SEVERITY_ORDER[min_severity]
    target_doc_ids = _resolve_target_doc_ids(
        summaries,
        doc_ids=doc_ids,
        limit_docs=limit_docs,
        source_keys=source_keys,
        limit_per_source=limit_per_source,
    )
    cluster_index = load_linked_document_cluster_map(cluster_map_path) if cluster_map_path else None
    for batch in _batched(target_doc_ids, batch_size):
        batch_documents = documents.fetch_documents(batch)
        for row in _audit_documents_with_optional_cluster_evidence(
            documents,
            batch_documents,
            cluster_index=cluster_index,
            cluster_max_docs=cluster_max_docs,
            snippet_lines=snippet_lines,
        ):
            if SEVERITY_ORDER[row.severity] >= min_level:
                yield row

def write_nested_message_audit(
    documents: CorpusDocuments,
    summaries: CorpusSummaries,
    *,
    csv_path: str | Path | None = None,
    jsonl_path: str | Path | None = None,
    examples_path: str | Path | None = None,
    examples_per_bucket: int = 5,
    examples_per_source: int = 3,
    doc_ids: Sequence[str] | None = None,
    source_keys: Sequence[str] | None = None,
    limit_per_source: int | None = None,
    batch_size: int = 5000,
    min_severity: str = "medium",
    limit_docs: int | None = None,
    snippet_lines: int = 4,
    cluster_map_path: str | Path | None = None,
    cluster_max_docs: int | None = 250,
) -> NestedMessageAuditResult:
    if min_severity not in SEVERITY_ORDER:
        raise ValueError(f"Unknown min_severity: {min_severity}")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if snippet_lines < 0:
        raise ValueError("snippet_lines must be non-negative")
    if examples_per_bucket <= 0:
        raise ValueError("examples_per_bucket must be positive")
    if examples_per_source <= 0:
        raise ValueError("examples_per_source must be positive")
    if cluster_max_docs is not None and cluster_max_docs < 0:
        raise ValueError("cluster_max_docs must be non-negative or omitted")

    resolved_doc_ids = _resolve_target_doc_ids(
        summaries,
        doc_ids=doc_ids,
        limit_docs=limit_docs,
        source_keys=source_keys,
        limit_per_source=limit_per_source,
    )
    cluster_index = load_linked_document_cluster_map(cluster_map_path) if cluster_map_path else None
    output_csv = Path(csv_path).expanduser().resolve() if csv_path else None
    output_jsonl = Path(jsonl_path).expanduser().resolve() if jsonl_path else None
    output_examples = Path(examples_path).expanduser().resolve() if examples_path else None
    if output_csv is not None:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
    if output_jsonl is not None:
        output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    if output_examples is not None:
        output_examples.parent.mkdir(parents=True, exist_ok=True)

    row_count = 0
    min_level = SEVERITY_ORDER[min_severity]
    csv_handle = None
    jsonl_handle = None
    example_buckets: dict[tuple[str, str], list[NestedMessageAuditRow]] = {}
    try:
        writer: csv.DictWriter[str] | None = None
        if output_csv is not None:
            csv_handle = output_csv.open("w", encoding="utf-8", newline="")
            writer = csv.DictWriter(csv_handle, fieldnames=AUDIT_CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
        if output_jsonl is not None:
            jsonl_handle = output_jsonl.open("w", encoding="utf-8")

        for batch in _batched(resolved_doc_ids, batch_size):
            batch_documents = documents.fetch_documents(batch)
            for row in _audit_documents_with_optional_cluster_evidence(
                documents,
                batch_documents,
                cluster_index=cluster_index,
                cluster_max_docs=cluster_max_docs,
                snippet_lines=snippet_lines,
            ):
                if SEVERITY_ORDER[row.severity] < min_level:
                    continue
                row_count += 1
                _collect_example_row(
                    example_buckets,
                    row,
                    examples_per_bucket=examples_per_bucket,
                    examples_per_source=examples_per_source,
                )
                if writer is not None:
                    writer.writerow(row.to_csv_row())
                if jsonl_handle is not None:
                    jsonl_handle.write(json.dumps(row.to_json_dict(), ensure_ascii=False, sort_keys=True) + "\n")
    finally:
        if csv_handle is not None:
            csv_handle.close()
        if jsonl_handle is not None:
            jsonl_handle.close()

    if output_examples is not None:
        _write_examples_markdown(
            output_examples,
            example_buckets,
            row_count=row_count,
            scanned_document_count=len(resolved_doc_ids),
            cluster_evidence_enabled=cluster_index is not None,
        )

    return NestedMessageAuditResult(
        csv_path=output_csv,
        jsonl_path=output_jsonl,
        row_count=row_count,
        scanned_document_count=len(resolved_doc_ids),
        examples_path=output_examples,
    )

def _audit_documents_with_optional_cluster_evidence(
    documents_service: CorpusDocuments,
    documents: Sequence[EmailDocument],
    *,
    cluster_index: Mapping[str, LinkedClusterEntry] | None,
    cluster_max_docs: int | None,
    snippet_lines: int,
) -> Iterator[NestedMessageAuditRow]:
    documents = tuple(documents)
    if not cluster_index:
        for document in documents:
            yield from audit_document(document, snippet_lines=snippet_lines)
        return

    rows_by_doc: dict[str, tuple[NestedMessageAuditRow, ...]] = {}
    entry_by_doc: dict[str, LinkedClusterEntry] = {}
    local_documents = {document.doc_id: document for document in documents}
    cluster_fetch_ids: set[str] = set()

    for document in documents:
        rows = audit_document(document, snippet_lines=snippet_lines)
        rows_by_doc[document.doc_id] = rows
        entry = cluster_index.get(document.doc_id)
        if not rows or entry is None:
            continue
        entry_by_doc[document.doc_id] = entry
        for linked_doc_id in _cluster_member_ids_for_matching(entry, document.doc_id, cluster_max_docs=cluster_max_docs):
            if linked_doc_id not in local_documents:
                cluster_fetch_ids.add(linked_doc_id)

    if cluster_fetch_ids:
        for fetched in documents_service.fetch_documents(sorted(cluster_fetch_ids)):
            local_documents[fetched.doc_id] = fetched

    for document in documents:
        entry = entry_by_doc.get(document.doc_id)
        if entry is None:
            yield from rows_by_doc[document.doc_id]
            continue
        cluster_documents = tuple(
            local_documents[linked_doc_id]
            for linked_doc_id in _cluster_member_ids_for_matching(entry, document.doc_id, cluster_max_docs=cluster_max_docs)
            if linked_doc_id in local_documents
        )
        for row in rows_by_doc[document.doc_id]:
            yield row_with_cluster_evidence(row, document, cluster_documents, entry)

def _resolve_target_doc_ids(
    summaries: CorpusSummaries,
    *,
    doc_ids: Sequence[str] | None,
    limit_docs: int | None,
    source_keys: Sequence[str] | None = None,
    limit_per_source: int | None = None,
) -> list[str]:
    if doc_ids:
        seen: set[str] = set()
        resolved: list[str] = []
        for doc_id in doc_ids:
            doc_key = str(doc_id)
            if doc_key in seen:
                continue
            seen.add(doc_key)
            resolved.append(doc_key)
        if limit_docs is not None:
            resolved = resolved[: max(int(limit_docs), 0)]
        return resolved
    return summaries.distinct_doc_ids(limit=limit_docs, source_keys=source_keys, limit_per_source=limit_per_source)


def _batched(values: Sequence[str], batch_size: int) -> Iterator[list[str]]:
    size = max(int(batch_size), 1)
    for index in range(0, len(values), size):
        yield list(values[index : index + size])

iter_split_audit_rows = iter_nested_message_audit_rows
write_split_audit = write_nested_message_audit

__all__ = [
    "audit_document",
    "iter_nested_message_audit_rows",
    "iter_split_audit_rows",
    "write_nested_message_audit",
    "write_split_audit",
]

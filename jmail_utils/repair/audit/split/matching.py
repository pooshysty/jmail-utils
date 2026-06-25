"""Same-document and linked-cluster candidate match evidence."""

from __future__ import annotations

from datetime import timedelta
from typing import Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.contacts import extract_email_address, normalize_name_key
from jmail_utils.normalize.subject import normalize_subject

from jmail_utils.repair.audit.split.detectors import _candidate_payload_text
from jmail_utils.repair.audit.split.models import CandidateMatchEvidence, HeaderBlockCandidate
from jmail_utils.repair.audit.split.parsing import _extract_header_message_ids
from jmail_utils.repair.audit.split.scoring import _append_reason
from jmail_utils.repair.audit.split.text import (
    _candidate_body_overlap,
    _candidate_context_text,
    _candidate_payload_contained,
    _candidate_short_payload_exact_match,
    _datetimes_close,
    _head_text_overlaps,
    _message_head,
    _normalized_for_overlap,
    _normalized_visible_length,
)

def _same_document_match_evidence(
    document: EmailDocument,
    source_message: EmailMessage,
    candidate: HeaderBlockCandidate,
    source_lines: Sequence[str],
) -> tuple[CandidateMatchEvidence, ...]:
    matches: list[CandidateMatchEvidence] = []
    for existing in document.messages:
        if _is_same_message(source_message, existing):
            continue
        evidence = _candidate_match_evidence(
            candidate,
            source_lines,
            existing,
            require_identity_when_parsed_from=False,
        )
        if evidence is not None:
            matches.append(evidence)
    return tuple(sorted(matches, key=lambda match: (-match.score, match.doc_id, match.row_id or "", match.message_index or -1)))


def _same_document_match_count(
    document: EmailDocument,
    source_message: EmailMessage,
    candidate: HeaderBlockCandidate,
    source_lines: Sequence[str],
) -> int:
    return len(_same_document_match_evidence(document, source_message, candidate, source_lines))


def _is_same_message(left: EmailMessage, right: EmailMessage) -> bool:
    if left is right:
        return True
    if left.row_id is not None and right.row_id is not None:
        return left.row_id == right.row_id
    return left.message_index == right.message_index and left.doc_id == right.doc_id


def _same_cluster_candidate_match(
    candidate: HeaderBlockCandidate,
    source_lines: Sequence[str],
    existing: EmailMessage,
) -> bool:
    return _candidate_match_evidence(
        candidate,
        source_lines,
        existing,
        require_identity_when_parsed_from=True,
    ) is not None


def _same_document_candidate_match(
    candidate: HeaderBlockCandidate,
    source_lines: Sequence[str],
    existing: EmailMessage,
) -> bool:
    return _candidate_match_evidence(
        candidate,
        source_lines,
        existing,
        require_identity_when_parsed_from=False,
    ) is not None


def _candidate_match_evidence(
    candidate: HeaderBlockCandidate,
    source_lines: Sequence[str],
    existing: EmailMessage,
    *,
    require_identity_when_parsed_from: bool,
) -> CandidateMatchEvidence | None:
    """Return conservative evidence that an embedded candidate is represented by an existing row.

    This mirrors the canonicalization fork's useful safety lesson: body overlap is
    never enough by itself when the parsed nested sender is known.  It must be
    backed by a positive identity signal, an exact Message-ID anchor, or multiple
    send-event fields.
    """

    dimensions = 0
    score = 0.0
    reasons: list[str] = []
    identity_matches = False

    candidate_message_ids = set(candidate.parsed_message_ids)
    existing_message_ids = set(_message_ids_for_message(existing))
    shared_message_ids = candidate_message_ids & existing_message_ids
    if shared_message_ids:
        dimensions += 1
        score += 3.0
        reasons.append("shared_message_id")

    candidate_email = extract_email_address(candidate.parsed_from)
    existing_email = extract_email_address(existing.sender)
    if candidate_email and existing_email and candidate_email == existing_email:
        dimensions += 1
        score += 2.0
        identity_matches = True
        reasons.append("nested_from_email_matches_sender")
    elif candidate.parsed_from and existing.sender:
        candidate_name = normalize_name_key(candidate.parsed_from)
        existing_name = normalize_name_key(existing.sender)
        if candidate_name and existing_name and candidate_name == existing_name:
            dimensions += 1
            score += 1.0
            identity_matches = True
            reasons.append("nested_from_name_matches_sender")

    if require_identity_when_parsed_from and candidate.parsed_from and not identity_matches and not shared_message_ids:
        return None

    if candidate.parsed_subject and existing.subject:
        nested_subject = normalize_subject(candidate.parsed_subject)
        existing_subject = normalize_subject(existing.subject)
        if nested_subject and existing_subject and nested_subject == existing_subject:
            dimensions += 1
            score += 1.35
            reasons.append("nested_subject_matches_row")

    if candidate.parsed_date is not None and existing.sent_at is not None:
        if _datetimes_close(candidate.parsed_date, existing.sent_at, tolerance=timedelta(hours=8)):
            dimensions += 1
            score += 2.0
            reasons.append("nested_date_within_8h")
        elif candidate.parsed_date.date() == existing.sent_at.date():
            dimensions += 1
            score += 1.0
            reasons.append("nested_date_same_day")

    candidate_payload = _candidate_payload_text(source_lines, candidate.line_start, candidate.line_end)
    body_overlap = _candidate_body_overlap(candidate_payload, existing.body)
    has_body_match = False
    if body_overlap >= 0.86 and _normalized_visible_length(candidate_payload) >= 60:
        dimensions += 1
        score += min(2.0, 1.0 + body_overlap)
        reasons.append("candidate_payload_body_overlap")
        has_body_match = True

    if _candidate_payload_contained(candidate_payload, existing.body):
        dimensions += 1
        score += 1.35
        reasons.append("candidate_payload_contained_in_row")
        has_body_match = True

    if not has_body_match and _candidate_short_payload_exact_match(candidate_payload, existing.body):
        dimensions += 1
        score += 1.6
        reasons.append("candidate_short_payload_exact_match")

    candidate_context = _normalized_for_overlap(_candidate_context_text(source_lines, candidate.line_start, candidate.line_end))
    existing_head = _normalized_for_overlap(_message_head(existing.body))
    if _head_text_overlaps(candidate_context, existing_head):
        dimensions += 1
        score += 1.2
        reasons.append("candidate_context_head_overlap")

    if shared_message_ids:
        if dimensions >= 2 and score >= 4.0:
            return _match_evidence(existing, score, reasons, body_overlap)
        return None

    if candidate.parsed_from:
        if dimensions >= 2 and score >= 3.0:
            return _match_evidence(existing, score, reasons, body_overlap)
        return None

    if dimensions >= 3 and score >= 4.0:
        return _match_evidence(existing, score, reasons, body_overlap)
    return None


def _match_evidence(
    message: EmailMessage,
    score: float,
    reasons: Sequence[str],
    body_overlap: float,
) -> CandidateMatchEvidence:
    return CandidateMatchEvidence(
        row_id=message.row_id,
        doc_id=message.doc_id,
        message_index=message.message_index,
        score=round(score, 3),
        reason_codes=tuple(dict.fromkeys(reasons)),
        body_overlap=round(body_overlap, 3),
    )


def _match_row_key(match: CandidateMatchEvidence) -> str:
    return match.row_id or f"{match.doc_id}:{'' if match.message_index is None else match.message_index}"


def _match_reason_codes(matches: Sequence[CandidateMatchEvidence]) -> tuple[str, ...]:
    reasons: list[str] = []
    for match in matches:
        for reason in match.reason_codes:
            _append_reason(reasons, reason)
    return tuple(reasons[:30])


def _best_body_overlap(matches: Sequence[CandidateMatchEvidence]) -> float:
    return max((match.body_overlap for match in matches), default=0.0)

def _message_ids_for_message(message: EmailMessage) -> tuple[str, ...]:
    return _extract_header_message_ids("\n".join(part for part in (message.subject or "", message.body or "") if part))

__all__ = []

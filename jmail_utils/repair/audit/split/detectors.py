"""Detection and scoring of embedded split-boundary header candidates."""

from __future__ import annotations

import re
from typing import Mapping, Sequence

from jmail_utils.repair.audit.split.models import HeaderBlockCandidate
from jmail_utils.repair.audit.split.parsing import (
    _clean_field,
    _extract_header_message_ids,
    _extract_on_wrote_date_text,
    _parse_date,
)
from jmail_utils.repair.audit.split.scoring import (
    _append_reason,
    _candidate_span_is_short,
    _looks_like_boilerplate,
    _score_reasons,
    _severity_from_score,
)
from jmail_utils.repair.audit.split.text import normalize_body_newlines

_QUOTE_PREFIX_PATTERN = r"(?:>+\s*)?"
_HEADER_RE = re.compile(
    r"^\s*>?\s*(from|sent|date|to|cc|bcc|subject|reply-to|message-id|in-reply-to|references)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_MULTI_QUOTED_HEADER_RE = re.compile(
    rf"^\s*{_QUOTE_PREFIX_PATTERN}(from|sent|date|to|cc|bcc|subject|reply-to|message-id|in-reply-to|references)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_OCR_WROTE_WORD_PATTERN = r"wro\s*=?\s*(?:te|t|e)\s*=?"
_ON_WROTE_RE = re.compile(rf"^\s*>?\s*on\b.{{6,260}}\b{_OCR_WROTE_WORD_PATTERN}\s*:\s*$", re.IGNORECASE)
_ON_WROTE_PREAMBLE_RE = re.compile(r"^\s*>?\s*on\b.{6,260}[\.:]?\s*$", re.IGNORECASE)
_WROTE_LINE_RE = re.compile(rf"^\s*>?\s*{_OCR_WROTE_WORD_PATTERN}\s*:\s*$", re.IGNORECASE)
_WROTE_CONTINUATION_LINE_RE = re.compile(
    rf"^\s*>?\s*.{{0,220}}\b{_OCR_WROTE_WORD_PATTERN}\s*:\s*$",
    re.IGNORECASE,
)
_INLINE_OCR_ON_WROTE_RE = re.compile(
    r"\bon\s+"
    r"(?P<date>"
    r"(?:(?:mon|tue|wed|thu|fri|sat|sun)\w*\s+)?"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*"
    r"\s+\d{1,2},?\s+\d{4}"
    r"(?:\s+at)?\s+\d{1,2}\s+\d{2}"
    r"(?:\s+(?:u\s+change|change|u|redaction)){0,3}"
    r"\s+(?:am|pm)"
    r")"
    rf"(?P<tail>.{{0,200}}?)\b{_OCR_WROTE_WORD_PATTERN}(?=\s*:|\s|$)",
    re.IGNORECASE,
)
_BEGIN_FORWARDED_RE = re.compile(r"^\s*>?\s*begin\s+forwarded\s+message\s*:\s*$", re.IGNORECASE)
_MOBILE_SIGNATURE_RE = re.compile(
    r"^\s*>?\s*(sent\s+from\s+my\s+i(?:phone|pad)|sent\s+via\s+blackberry)\b",
    re.IGNORECASE,
)
_SIGNATURE_BOUNDARY_RE = re.compile(r"^\s*>?\s*(regards|best|thanks|thank you|sincerely)\s*,?\s*$", re.IGNORECASE)
_EMAIL_IN_ANGLE_RE = re.compile(r"([^<>\n\r]{0,120})<([^<>\s]+@[^<>\s]+)>")
_MARKER_INLINE_TAG_RE = re.compile(r"</?(?:change|u|b|i|em|strong|span|font)[^>]*>", re.IGNORECASE)

def scan_nested_message_candidates(
    body: str | None,
    *,
    allow_multi_quoted_transport_headers: bool = False,
) -> tuple[HeaderBlockCandidate, ...]:
    """Return conservative nested-message candidates found in a raw message body.

    The scanner deliberately works over raw lines rather than quote/footer-stripped body
    text.  Candidates are evidence records for review; no caller should treat them as a
    repaired message split.
    """

    text = normalize_body_newlines(body)
    if not text.strip():
        return ()
    lines = text.split("\n")
    candidates: list[HeaderBlockCandidate] = []
    header_cluster_spans: set[tuple[int, int]] = set()
    consumed_header_lines: set[int] = set()

    mobile_signature_lines = _signature_line_indices(lines, _MOBILE_SIGNATURE_RE)
    signature_boundary_lines = _signature_line_indices(lines, _SIGNATURE_BOUNDARY_RE)
    has_multiple_mobile_signatures = len(mobile_signature_lines) >= 2

    # Explicit forwarded/original markers are high-precision anchors.  When they
    # contain a nearby compact header cluster, merge both signals into one row.
    for index, line in enumerate(lines):
        marker_type, marker_reason = _explicit_marker_type(line)
        if marker_type is None or marker_reason is None:
            continue
        cluster = _find_header_cluster_after(
            lines,
            index + 1,
            window=20,
            allow_multi_quote_prefix=allow_multi_quoted_transport_headers,
        )
        if cluster is not None:
            fields, labels, header_start, header_end = cluster
            header_cluster_spans.add((header_start, header_end))
            consumed_header_lines.update(range(header_start, header_end + 1))
            reasons = [marker_reason, "compact_header_block"]
            reasons.extend(_field_reason_codes(fields))
            candidate = _make_candidate(
                marker_type=marker_type,
                line_start=index,
                line_end=header_end,
                raw_marker_line=line,
                fields=fields,
                labels=labels,
                reasons=reasons,
                mobile_signature_boost=has_multiple_mobile_signatures,
                span_text="\n".join(lines[index : header_end + 1]),
            )
        else:
            candidate = _make_candidate(
                marker_type=marker_type,
                line_start=index,
                line_end=index,
                raw_marker_line=line,
                fields={},
                labels=(),
                reasons=[marker_reason],
                mobile_signature_boost=has_multiple_mobile_signatures,
                span_text=line,
            )
        candidates.append(candidate)

    on_wrote_markers = _find_on_wrote_markers(lines)
    multiple_on_wrote = len(on_wrote_markers) >= 2
    for marker in on_wrote_markers:
        fields = _parse_on_wrote_line(marker["canonical_line"])
        cluster = _find_header_cluster_after(
            lines,
            marker["line_end"] + 1,
            window=12,
            allow_multi_quote_prefix=allow_multi_quoted_transport_headers,
        )
        labels: tuple[str, ...] = ()
        line_end = marker["line_end"]
        reasons = ["gmail_on_wrote_marker"]
        if marker["continued"]:
            reasons.append("line_continued_on_wrote_marker")
        if marker.get("inline_ocr"):
            reasons.append("inline_ocr_on_wrote_marker")
        if _is_redacted_sender_on_wrote(fields):
            reasons.append("redacted_sender_on_wrote_marker")
        if multiple_on_wrote:
            reasons.append("multiple_gmail_on_wrote_markers")
        if cluster is not None:
            header_fields, labels, header_start, header_end = cluster
            header_cluster_spans.add((header_start, header_end))
            consumed_header_lines.update(range(header_start, header_end + 1))
            merged = dict(header_fields)
            for key, value in fields.items():
                merged.setdefault(key, value)
            fields = merged
            line_end = header_end
            reasons.append("compact_header_block")
        reasons.extend(_field_reason_codes(fields))
        candidates.append(
            _make_candidate(
                marker_type="gmail_on_wrote",
                line_start=marker["line_start"],
                line_end=line_end,
                raw_marker_line=marker["raw_marker_line"],
                fields=fields,
                labels=labels,
                reasons=reasons,
                mobile_signature_boost=has_multiple_mobile_signatures,
                span_text="\n".join(lines[marker["line_start"] : line_end + 1]),
            )
        )

    # Standalone compact header blocks.  Skip clusters already merged into an
    # explicit marker or On-wrote marker candidate.
    index = 0
    while index < len(lines):
        if index in consumed_header_lines:
            index += 1
            continue
        if _HEADER_RE.match(lines[index]):
            cluster = _collect_header_cluster(lines, index, window=10)
            if cluster is not None:
                fields, labels, header_start, header_end = cluster
                if (header_start, header_end) not in header_cluster_spans:
                    reasons = ["compact_header_block", *_field_reason_codes(fields)]
                    candidates.append(
                        _make_candidate(
                            marker_type="compact_header_block",
                            line_start=header_start,
                            line_end=header_end,
                            raw_marker_line=None,
                            fields=fields,
                            labels=labels,
                            reasons=reasons,
                            mobile_signature_boost=has_multiple_mobile_signatures,
                            span_text="\n".join(lines[header_start : header_end + 1]),
                        )
                    )
                    header_cluster_spans.add((header_start, header_end))
                consumed_header_lines.update(range(header_start, header_end + 1))
                index = header_end + 1
                continue
        index += 1

    if has_multiple_mobile_signatures and not candidates:
        first = mobile_signature_lines[0]
        last = mobile_signature_lines[-1]
        candidates.append(
            _make_candidate(
                marker_type="mobile_signature_boundary",
                line_start=first,
                line_end=last,
                raw_marker_line=lines[first],
                fields={},
                labels=(),
                reasons=["multiple_mobile_signatures"],
                mobile_signature_boost=False,
                span_text="\n".join(lines[first : last + 1]),
            )
        )
    elif has_multiple_mobile_signatures:
        candidates = [
            _candidate_with_reason(candidate, "multiple_mobile_signatures", score_boost=0.35)
            for candidate in candidates
        ]

    candidates = _apply_body_level_reasons(candidates)
    return tuple(sorted(candidates, key=lambda candidate: (candidate.line_start, candidate.line_end, candidate.marker_type)))

def _explicit_marker_type(line: str) -> tuple[str | None, str | None]:
    if _BEGIN_FORWARDED_RE.match(line):
        return "explicit_forwarded_message", "explicit_forward_marker"
    cleaned = re.sub(r"[\s\-_:]+", "", line).lower()
    cleaned = cleaned.lstrip(">")
    if cleaned in {"forwardedmessage", "beginforwardedmessage"}:
        return "explicit_forwarded_message", "explicit_forward_marker"
    if cleaned == "originalmessage":
        return "explicit_original_message", "explicit_original_message_marker"
    if "forwardedmessage" in cleaned and len(cleaned) <= 40:
        return "explicit_forwarded_message", "explicit_forward_marker"
    if "originalmessage" in cleaned and len(cleaned) <= 40:
        return "explicit_original_message", "explicit_original_message_marker"
    return None, None


def _signature_line_indices(lines: Sequence[str], pattern: re.Pattern[str]) -> list[int]:
    return [index for index, line in enumerate(lines) if pattern.match(line)]


def _find_on_wrote_markers(lines: Sequence[str]) -> list[dict[str, object]]:
    """Return same-line and line-continued ``On ... wrote:`` boundaries.

    Some PDF/OCR exports redact the sender between ``On <date>`` and ``wrote:``;
    the surviving text can become two physical lines, for example
    ``On Nov 13, 2018, at 3:42 PM.`` followed by ``wrote:``.  Treat that as a
    boundary candidate while recording a specific reason code for review.
    """

    markers: list[dict[str, object]] = []
    consumed: set[int] = set()
    for index, line in enumerate(lines):
        visible_line = _marker_visible_line(line)
        if index in consumed:
            continue
        if _ON_WROTE_RE.match(visible_line):
            markers.append(
                {
                    "line_start": index,
                    "line_end": index,
                    "raw_marker_line": line,
                    "canonical_line": visible_line,
                    "continued": False,
                }
            )
            continue
        wrote_line_index = _line_continued_wrote_index(lines, index)
        if wrote_line_index is not None and _ON_WROTE_PREAMBLE_RE.match(visible_line):
            canonical = f"{visible_line.rstrip()} wrote:"
            markers.append(
                {
                    "line_start": index,
                    "line_end": wrote_line_index,
                    "raw_marker_line": "\n".join(lines[index : wrote_line_index + 1]),
                    "canonical_line": canonical,
                    "continued": True,
                }
            )
            consumed.update(range(index + 1, wrote_line_index + 1))
            continue
        for match in _INLINE_OCR_ON_WROTE_RE.finditer(visible_line):
            raw = match.group(0).strip()
            date_text = match.group("date").strip()
            markers.append(
                {
                    "line_start": index,
                    "line_end": index,
                    "raw_marker_line": raw,
                    "canonical_line": f"On {date_text} wrote:",
                    "continued": False,
                    "inline_ocr": True,
                }
            )
    return markers


def _marker_visible_line(line: str) -> str:
    return _MARKER_INLINE_TAG_RE.sub("", line)


def _line_continued_wrote_index(lines: Sequence[str], index: int) -> int | None:
    blank_count = 0
    for candidate_index in range(index + 1, min(len(lines), index + 4)):
        visible_line = _marker_visible_line(lines[candidate_index])
        if _WROTE_LINE_RE.match(visible_line) or _WROTE_CONTINUATION_LINE_RE.match(visible_line):
            return candidate_index
        if not visible_line.strip():
            blank_count += 1
            if blank_count <= 2:
                continue
        break
    return None


def _is_redacted_sender_on_wrote(fields: Mapping[str, str]) -> bool:
    return bool(fields.get("date")) and not _clean_field(fields.get("from"))


def _is_on_wrote_marker_at(lines: Sequence[str], index: int) -> bool:
    if index < 0 or index >= len(lines):
        return False
    if _ON_WROTE_RE.match(lines[index]):
        return True
    return _ON_WROTE_PREAMBLE_RE.match(lines[index]) is not None and _line_continued_wrote_index(lines, index) is not None


def _find_header_cluster_after(
    lines: Sequence[str],
    start_index: int,
    *,
    window: int,
    allow_multi_quote_prefix: bool = False,
) -> tuple[dict[str, str], tuple[str, ...], int, int] | None:
    stop = min(len(lines), start_index + window)
    header_re = _MULTI_QUOTED_HEADER_RE if allow_multi_quote_prefix else _HEADER_RE
    for index in range(start_index, stop):
        if header_re.match(lines[index]):
            cluster = _collect_header_cluster(
                lines,
                index,
                window=max(10, stop - index),
                allow_multi_quote_prefix=allow_multi_quote_prefix,
            )
            if cluster is not None:
                return cluster
    return None


def _collect_header_cluster(
    lines: Sequence[str],
    start_index: int,
    *,
    window: int = 10,
    allow_multi_quote_prefix: bool = False,
) -> tuple[dict[str, str], tuple[str, ...], int, int] | None:
    fields: dict[str, str] = {}
    labels: list[str] = []
    last_header_index: int | None = None
    can_continue_previous_header = False
    non_header_gaps = 0
    stop = min(len(lines), start_index + window)
    header_re = _MULTI_QUOTED_HEADER_RE if allow_multi_quote_prefix else _HEADER_RE

    for index in range(start_index, stop):
        line = lines[index]
        match = header_re.match(line)
        if not match:
            if not labels:
                return None
            if not line.strip():
                non_header_gaps += 1
                can_continue_previous_header = False
                if non_header_gaps > 1:
                    break
                continue
            # A short continuation line may be part of a wrapped address/date;
            # other text means the compact cluster ended.  Do not fold a body
            # paragraph merely because it is indented after the header block's
            # blank separator.
            if _is_header_continuation_line(line) and last_header_index is not None and can_continue_previous_header:
                label = labels[-1]
                fields[label] = " ".join(piece for piece in (fields.get(label, ""), line.strip()) if piece)
                last_header_index = index
                can_continue_previous_header = True
                continue
            break
        non_header_gaps = 0
        can_continue_previous_header = True
        label = match.group(1).lower()
        value = match.group(2).strip()
        if label not in labels:
            labels.append(label)
        fields.setdefault(label, value)
        last_header_index = index

    if last_header_index is None:
        return None
    if not _is_strong_header_cluster(set(labels)):
        return None
    return fields, tuple(labels), start_index, last_header_index


def _is_header_continuation_line(line: str) -> bool:
    return bool(
        line[:1].isspace()
        or re.match(r"^\s*>+\s+\S", line)
        or re.match(r"^\s*[+-]\d{4}(?:\s|$)", line)
    )


def _is_strong_header_cluster(labels: set[str]) -> bool:
    return (
        "from" in labels
        and {"sent", "date"}.intersection(labels)
        and {"to", "cc", "bcc", "subject"}.intersection(labels)
        and len(labels) >= 3
    )


def _parse_on_wrote_line(line: str) -> dict[str, str]:
    text = re.sub(r"^\s*>?\s*on\s+", "", line, flags=re.IGNORECASE)
    text = re.sub(r"\s+wrote\s*:\s*$", "", text, flags=re.IGNORECASE).strip()
    fields: dict[str, str] = {}
    email_match = _EMAIL_IN_ANGLE_RE.search(text)
    if email_match:
        name = email_match.group(1).strip(" ,")
        if "," in name:
            name = name.rsplit(",", 1)[-1].strip(" ,")
        email = email_match.group(2).strip()
        fields["from"] = f"{name} <{email}>" if name else email
    else:
        # Apple Mail often ends the preamble with the display name after the last comma.
        pieces = [piece.strip() for piece in text.split(",") if piece.strip()]
        if pieces:
            possible_name = pieces[-1]
            if (
                1 <= len(possible_name.split()) <= 6
                and not re.search(r"\d", possible_name)
                and not _looks_like_placeholder_mailto_fragment(possible_name)
            ):
                fields["from"] = possible_name
    # Preserve the preamble as date evidence only when it parses cleanly.  The
    # value may be OCR/redaction damaged, so keep the normalized parseable form.
    date_text = _extract_on_wrote_date_text(text)
    if _parse_date(date_text) is not None:
        fields["date"] = date_text
    return fields


def _looks_like_placeholder_mailto_fragment(value: str) -> bool:
    text = value.casefold()
    return "mailt" in text or "<" in text or ">" in text


def _make_candidate(
    *,
    marker_type: str,
    line_start: int,
    line_end: int,
    raw_marker_line: str | None,
    fields: Mapping[str, str],
    labels: Sequence[str],
    reasons: Sequence[str],
    mobile_signature_boost: bool,
    span_text: str,
) -> HeaderBlockCandidate:
    parsed_from = _clean_field(fields.get("from"), max_length=500)
    parsed_to = _clean_field(fields.get("to"), max_length=500)
    parsed_cc = _clean_field(fields.get("cc"), max_length=500)
    parsed_subject = _clean_field(fields.get("subject"), max_length=500)
    parsed_message_ids = _extract_header_message_ids("\n".join(str(value) for key, value in fields.items() if key in {"message-id", "in-reply-to", "references"}))
    date_raw = _clean_field(fields.get("sent") or fields.get("date"), max_length=200)
    parsed_date = _parse_date(date_raw)
    reason_codes = list(dict.fromkeys(reasons))
    if parsed_from:
        _append_reason(reason_codes, "parsed_nested_from")
    if parsed_date is not None:
        _append_reason(reason_codes, "parsed_nested_date")
    if parsed_message_ids:
        _append_reason(reason_codes, "nested_message_id_header")
    if mobile_signature_boost:
        _append_reason(reason_codes, "multiple_mobile_signatures")
    if _looks_like_boilerplate(span_text):
        _append_reason(reason_codes, "possible_boilerplate_text")

    score = _score_reasons(reason_codes)
    if _candidate_span_is_short(line_start, line_end) and "compact_header_block" not in reason_codes:
        score -= 0.35
    if "possible_boilerplate_text" in reason_codes:
        score -= 0.8
    severity = _severity_from_score(score)
    if marker_type == "mobile_signature_boundary":
        severity = "low"
        score = min(score, 1.25)
    if (
        marker_type == "gmail_on_wrote"
        and "multiple_gmail_on_wrote_markers" not in reason_codes
        and "compact_header_block" not in reason_codes
        and "redacted_sender_on_wrote_marker" not in reason_codes
    ):
        severity = "low"
    if marker_type.startswith("explicit_") and "compact_header_block" not in reason_codes:
        severity = "low"

    return HeaderBlockCandidate(
        marker_type=marker_type,
        line_start=line_start + 1,
        line_end=line_end + 1,
        raw_marker_line=raw_marker_line,
        parsed_from=parsed_from,
        parsed_to=parsed_to,
        parsed_cc=parsed_cc,
        parsed_date_raw=date_raw,
        parsed_date=parsed_date,
        parsed_subject=parsed_subject,
        parsed_message_ids=parsed_message_ids,
        header_labels=tuple(labels),
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        evidence_score=round(max(score, 0.0), 3),
        severity=severity,
    )


def _candidate_with_reason(candidate: HeaderBlockCandidate, reason: str, *, score_boost: float) -> HeaderBlockCandidate:
    if reason in candidate.reason_codes:
        return candidate
    reasons = (*candidate.reason_codes, reason)
    score = candidate.evidence_score + score_boost
    severity = _severity_from_score(score)
    if candidate.marker_type == "mobile_signature_boundary":
        severity = "low"
    return HeaderBlockCandidate(
        marker_type=candidate.marker_type,
        line_start=candidate.line_start,
        line_end=candidate.line_end,
        raw_marker_line=candidate.raw_marker_line,
        parsed_from=candidate.parsed_from,
        parsed_to=candidate.parsed_to,
        parsed_cc=candidate.parsed_cc,
        parsed_date_raw=candidate.parsed_date_raw,
        parsed_date=candidate.parsed_date,
        parsed_subject=candidate.parsed_subject,
        parsed_message_ids=candidate.parsed_message_ids,
        header_labels=candidate.header_labels,
        reason_codes=reasons,
        evidence_score=round(score, 3),
        severity=severity,
    )


def _apply_body_level_reasons(candidates: Sequence[HeaderBlockCandidate]) -> list[HeaderBlockCandidate]:
    compact_count = sum(1 for candidate in candidates if "compact_header_block" in candidate.reason_codes)
    if compact_count < 2:
        return list(candidates)
    return [_candidate_with_reason(candidate, "multiple_header_blocks", score_boost=0.55) for candidate in candidates]


def _field_reason_codes(fields: Mapping[str, str]) -> list[str]:
    reasons: list[str] = []
    if _clean_field(fields.get("from")):
        reasons.append("parsed_nested_from")
    if _parse_date(_clean_field(fields.get("sent") or fields.get("date"))) is not None:
        reasons.append("parsed_nested_date")
    if _extract_header_message_ids("\n".join(str(value) for key, value in fields.items() if key in {"message-id", "in-reply-to", "references"})):
        reasons.append("nested_message_id_header")
    return reasons


def _candidate_payload_text(lines: Sequence[str], line_start: int, line_end: int, *, max_lines: int = 40) -> str:
    start_index = min(max(line_end, line_start), len(lines))
    pieces: list[str] = []
    for index in range(start_index, min(len(lines), start_index + max_lines)):
        line = lines[index]
        marker_type, _ = _explicit_marker_type(line)
        if pieces and (marker_type is not None or _is_on_wrote_marker_at(lines, index)):
            break
        if pieces and _HEADER_RE.match(line) and _collect_header_cluster(lines, index, window=10) is not None:
            break
        pieces.append(line)
    return "\n".join(pieces).strip()

__all__ = ["scan_nested_message_candidates"]

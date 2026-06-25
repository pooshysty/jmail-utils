"""Document sanitation and source-fragment decisions.

This module owns safe splitting/exclusion of problematic source-bucket documents before clustering. It consumes hydrated documents and provenance metadata, returning sanitized document records. It does not perform nested-message body repair."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
import re
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.corpus.provenance import should_explode_document
from jmail_utils.core.models import EmailDocument, EmailMessage, sort_messages
from jmail_utils.normalize.body import normalize_body
from jmail_utils.normalize.subject import normalize_subject


_LABEL_SEVERITY = {
    "clean": 0,
    "review": 1,
    "explode": 2,
    "quarantine": 3,
}

_FIXTURE_MARKER_PATTERNS: Mapping[str, re.Pattern[str]] = {
    "john_doe": re.compile(r"\bjohn\s+doe\b", re.IGNORECASE),
    "jane_smith": re.compile(r"\bjane\s+smith\b", re.IGNORECASE),
    "meeting_confirmation": re.compile(r"\bmeeting\s+confirmation\b", re.IGNORECASE),
    "flight_details": re.compile(r"\bflight\s+details\b", re.IGNORECASE),
}
_PLACEHOLDER_DATES = {
    date(2021, 6, 15),
    date(2023, 10, 1),
}
_PLACEHOLDER_DATE_PATTERNS = (
    re.compile(r"\b2021[-/]06[-/]15\b"),
    re.compile(r"\b2023[-/]10[-/]01\b"),
    re.compile(r"\bjun(?:e)?\s+15\s*,?\s*2021\b", re.IGNORECASE),
    re.compile(r"\boct(?:ober)?\s+0?1\s*,?\s*2023\b", re.IGNORECASE),
)
_SYNTHETIC_SUBJECT_KEYS = {
    "meeting confirmation",
    "flight details",
}

SANITATION_DECISION_CSV_FIELDS = (
    "doc_id",
    "label",
    "reasons",
    "message_count",
    "distinct_year_count",
    "year_span",
    "marker_hits",
    "marker_families",
    "placeholder_date_hits",
    "synthetic_message_count",
    "repeated_body_count",
    "repeated_subject_count",
    "mixed_subject_count",
    "duplicate_body_ratio",
    "known_source_bucket_layout",
    "notes",
    "meta_account_email",
    "meta_email_drop_id",
    "meta_document_source_key",
    "meta_row_source_keys",
    "meta_source_doc_id",
)


@dataclass(frozen=True)
class DocumentSanitationDecision:
    doc_id: str
    label: str
    reasons: tuple[str, ...] = ()
    message_count: int = 0
    distinct_year_count: int = 0
    year_span: int = 0
    marker_hits: int = 0
    marker_families: int = 0
    placeholder_date_hits: int = 0
    synthetic_message_count: int = 0
    repeated_body_count: int = 0
    repeated_subject_count: int = 0
    mixed_subject_count: int = 0
    duplicate_body_ratio: float = 0.0
    known_source_bucket_layout: bool = False
    notes: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def severity(self) -> int:
        return _LABEL_SEVERITY.get(self.label, 0)

    @property
    def is_actionable(self) -> bool:
        return self.label != "clean"

    def to_row(self) -> dict[str, object]:
        row = {
            "doc_id": self.doc_id,
            "label": self.label,
            "reasons": " | ".join(self.reasons),
            "message_count": self.message_count,
            "distinct_year_count": self.distinct_year_count,
            "year_span": self.year_span,
            "marker_hits": self.marker_hits,
            "marker_families": self.marker_families,
            "placeholder_date_hits": self.placeholder_date_hits,
            "synthetic_message_count": self.synthetic_message_count,
            "repeated_body_count": self.repeated_body_count,
            "repeated_subject_count": self.repeated_subject_count,
            "mixed_subject_count": self.mixed_subject_count,
            "duplicate_body_ratio": round(self.duplicate_body_ratio, 4),
            "known_source_bucket_layout": self.known_source_bucket_layout,
            "notes": self.notes,
        }
        for key, value in self.metadata.items():
            row[f"meta_{key}"] = value
        return row


@dataclass(frozen=True)
class CorpusSanitationSummary:
    decision_count: int
    clean_count: int
    review_count: int
    explode_count: int
    quarantine_count: int

    def to_row(self) -> dict[str, int]:
        return {
            "decision_count": self.decision_count,
            "clean_count": self.clean_count,
            "review_count": self.review_count,
            "explode_count": self.explode_count,
            "quarantine_count": self.quarantine_count,
        }



def _message_text(message: EmailMessage) -> str:
    subject = message.subject or ""
    sender = message.sender or ""
    body = message.body or ""
    return f"{subject}\n{sender}\n{body}"



def _message_marker_hits(message: EmailMessage) -> tuple[int, set[str]]:
    text = _message_text(message)
    families = {name for name, pattern in _FIXTURE_MARKER_PATTERNS.items() if pattern.search(text)}
    return len(families), families



def _placeholder_date_hits(message: EmailMessage) -> int:
    count = 0
    if message.sent_at is not None and message.sent_at.date() in _PLACEHOLDER_DATES:
        count += 1
    text = _message_text(message)
    if any(pattern.search(text) for pattern in _PLACEHOLDER_DATE_PATTERNS):
        count += 1
    return count



def _normalized_body_key(message: EmailMessage) -> str:
    normalized = normalize_body(message.body)
    if len(normalized) < 8:
        return ""
    # Use the full normalized text for recall, but cap gigantic rows so repeated blocks still collide.
    return normalized[:4000]



def _iter_years(messages: Sequence[EmailMessage]) -> Iterable[int]:
    for message in messages:
        if message.sent_at is None:
            continue
        year = int(message.sent_at.year)
        if 1970 <= year <= 2035:
            yield year


def _join_metadata_values(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " | ".join(str(item) for item in value if str(item).strip())
    if isinstance(value, (set, frozenset)):
        return " | ".join(str(item) for item in sorted(value) if str(item).strip())
    return str(value)


def classify_document_sanitation(document: EmailDocument) -> DocumentSanitationDecision:
    """Classify a document before clustering.

    The goal is to catch the specific corpus pathologies seen in the Jmail dump:
    stitched multi-year bundles, synthetic fixture contamination, and known DDoS/drop-site
    subject buckets that should be exploded into one-message documents before dedupe.
    """

    messages = tuple(document.messages)
    message_count = len(messages)
    subject_counts: Counter[str] = Counter()
    body_counts: Counter[str] = Counter()
    years = sorted(set(_iter_years(messages)))
    marker_hits = 0
    marker_families: set[str] = set()
    placeholder_hits = 0
    synthetic_message_count = 0

    for message in messages:
        subject_key = normalize_subject(message.subject)
        synthetic_message = False
        if subject_key:
            subject_counts[subject_key] += 1
            if subject_key in _SYNTHETIC_SUBJECT_KEYS:
                synthetic_message = True
        body_key = _normalized_body_key(message)
        if body_key:
            body_counts[body_key] += 1

        hit_count, families = _message_marker_hits(message)
        marker_hits += hit_count
        marker_families.update(families)
        if families:
            synthetic_message = True
        if synthetic_message:
            synthetic_message_count += 1

        placeholder_hits += _placeholder_date_hits(message)

    distinct_year_count = len(years)
    year_span = (years[-1] - years[0]) if len(years) >= 2 else 0
    repeated_body_count = sum(count - 1 for count in body_counts.values() if count > 1)
    repeated_subject_count = sum(count - 1 for count in subject_counts.values() if count > 1)
    mixed_subject_count = len(subject_counts)
    duplicate_body_ratio = (repeated_body_count / message_count) if message_count else 0.0
    known_source_bucket_layout = should_explode_document(document)

    reasons: list[str] = []
    label = "clean"
    notes: list[str] = []

    def promote(new_label: str, reason: str, note: str | None = None) -> None:
        nonlocal label
        if _LABEL_SEVERITY[new_label] > _LABEL_SEVERITY[label]:
            label = new_label
        if reason not in reasons:
            reasons.append(reason)
        if note and note not in notes:
            notes.append(note)

    if known_source_bucket_layout:
        promote(
            "explode",
            "known_source_bucket_layout",
            "Known source-specific subject bucket with many message_index=0 rows.",
        )

    if marker_families:
        promote(
            "review",
            "fixture_marker_presence",
            "Contains synthetic marker content such as Meeting Confirmation or placeholder names.",
        )
    if placeholder_hits:
        promote(
            "review",
            "placeholder_dates",
            "Contains placeholder timestamps used in synthetic fixture rows.",
        )

    mixed_real_and_synthetic = 0 < synthetic_message_count < message_count
    strong_fixture_contamination = (
        message_count >= 3
        and len(marker_families) >= 2
        and placeholder_hits >= 1
        and (mixed_real_and_synthetic or repeated_body_count >= 2)
    )
    if strong_fixture_contamination:
        promote(
            "quarantine",
            "fixture_marker_contamination",
            "Synthetic rows appear embedded alongside real content and can create false bridges.",
        )

    if message_count >= 20 and year_span >= 2:
        promote(
            "review",
            "multi_year_bundle",
            "Document spans multiple years and is likely a stitched export bucket rather than a clean thread.",
        )
    elif message_count >= 10 and year_span >= 2:
        promote(
            "review",
            "wide_date_span",
            "Document has enough rows and year spread to deserve manual inspection.",
        )

    if message_count >= 10 and year_span >= 2 and repeated_body_count >= 5:
        promote(
            "explode",
            "stitched_bundle_repeated_bodies",
            "Multi-year bundle contains repeated bodies that are safer as one-message elements.",
        )

    if message_count >= 15 and mixed_subject_count >= 8 and year_span >= 2:
        promote(
            "review",
            "mixed_subject_families",
            "Document contains many distinct subject families across a wide time range.",
        )

    if message_count >= 8 and duplicate_body_ratio >= 0.35:
        promote(
            "explode",
            "repeated_body_blocks",
            "Repeated normalized message bodies suggest a bucketized export rather than a clean thread.",
        )

    if message_count >= 50 and year_span >= 3:
        promote(
            "quarantine",
            "extreme_multi_year_bundle",
            "Very large multi-year document is unsafe to let participate in automatic transitive closure.",
        )

    if message_count >= 50 and mixed_subject_count >= 12 and repeated_body_count >= 10:
        promote(
            "quarantine",
            "high_entropy_stitched_bundle",
            "Large bucket mixes many subject families and repeated message blocks.",
        )

    return DocumentSanitationDecision(
        doc_id=document.doc_id,
        label=label,
        reasons=tuple(reasons),
        message_count=message_count,
        distinct_year_count=distinct_year_count,
        year_span=year_span,
        marker_hits=marker_hits,
        marker_families=len(marker_families),
        placeholder_date_hits=placeholder_hits,
        synthetic_message_count=synthetic_message_count,
        repeated_body_count=repeated_body_count,
        repeated_subject_count=repeated_subject_count,
        mixed_subject_count=mixed_subject_count,
        duplicate_body_ratio=duplicate_body_ratio,
        known_source_bucket_layout=known_source_bucket_layout,
        notes=" ".join(notes),
        metadata={
            "account_email": document.metadata.get("account_email", ""),
            "email_drop_id": document.metadata.get("email_drop_id", ""),
            "document_source_key": document.metadata.get("document_source_key", ""),
            "row_source_keys": _join_metadata_values(document.metadata.get("row_source_keys", "")),
            "source_doc_id": document.metadata.get("source_doc_id", ""),
        },
    )



def classify_documents_sanitation(documents: Sequence[EmailDocument]) -> list[DocumentSanitationDecision]:
    return [classify_document_sanitation(document) for document in documents]



def summarize_sanitation(decisions: Sequence[DocumentSanitationDecision]) -> CorpusSanitationSummary:
    counts: Counter[str] = Counter(decision.label for decision in decisions)
    return CorpusSanitationSummary(
        decision_count=len(decisions),
        clean_count=counts.get("clean", 0),
        review_count=counts.get("review", 0),
        explode_count=counts.get("explode", 0),
        quarantine_count=counts.get("quarantine", 0),
    )




def explode_document(document: EmailDocument, *, reason: str = "explode") -> list[EmailDocument]:
    """Explode a multi-message document into one-message elements.

    The original ``doc_id`` is preserved in metadata as ``source_doc_id``.
    """

    exploded: list[EmailDocument] = []
    for index, message in enumerate(sort_messages(document.messages)):
        exploded.append(
            EmailDocument(
                doc_id=f"{document.doc_id}::sanitized:{index:03d}",
                messages=(message,),
                metadata={
                    **document.metadata,
                    "source_doc_id": document.doc_id,
                    "sanitation_label": "explode",
                    "sanitation_reason": reason,
                    "exploded_message_ordinal": index,
                    "source_doc_message_count": len(document.messages),
                },
            )
        )
    return exploded



def annotate_document(document: EmailDocument, decision: DocumentSanitationDecision) -> EmailDocument:
    metadata = {
        **document.metadata,
        "sanitation_label": decision.label,
        "sanitation_reasons": list(decision.reasons),
    }
    return EmailDocument(doc_id=document.doc_id, messages=document.messages, metadata=metadata)



def sanitize_documents(
    documents: Sequence[EmailDocument],
    *,
    drop_quarantined: bool = True,
    keep_review_documents: bool = True,
) -> tuple[list[EmailDocument], dict[str, DocumentSanitationDecision]]:
    """Apply sanitation decisions to a batch of documents.

    - ``clean``: keep as-is
    - ``review``: keep, but annotate metadata unless ``keep_review_documents`` is false
    - ``explode``: split into one-message documents
    - ``quarantine``: drop by default so the document cannot bridge other clusters
    """

    decisions = {document.doc_id: classify_document_sanitation(document) for document in documents}
    sanitized: list[EmailDocument] = []
    for document in documents:
        decision = decisions[document.doc_id]
        if decision.label == "explode":
            sanitized.extend(explode_document(document, reason="|".join(decision.reasons) or "explode"))
            continue
        if decision.label == "quarantine":
            if not drop_quarantined:
                sanitized.append(annotate_document(document, decision))
            continue
        if decision.label == "review" and not keep_review_documents:
            continue
        sanitized.append(annotate_document(document, decision))
    return sanitized, decisions



def sanitation_rows(decisions: Sequence[DocumentSanitationDecision]) -> list[dict[str, object]]:
    rows = [decision.to_row() for decision in decisions]
    rows.sort(
        key=lambda row: (
            -_LABEL_SEVERITY.get(str(row["label"]), 0),
            -int(row["message_count"]),
            -int(row["marker_hits"]),
            str(row["doc_id"]),
        )
    )
    return rows

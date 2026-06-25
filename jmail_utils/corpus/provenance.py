"""Document provenance classification.

This module owns source-key and explosion decisions based on corpus metadata. It consumes hydrated EmailDocument metadata and returns classification records. It does not sanitize body text or write audit artifacts."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from jmail_utils.core.models import EmailDocument


@dataclass(frozen=True)
class SourceDescriptor:
    """High-level provenance classification for a corpus row or document."""

    source_key: str
    label: str
    family: str
    is_official_release: bool
    is_leak: bool
    is_reconstructed_email: bool
    doc_shape_is_trustworthy: bool
    reason: str


_SOURCE_REGISTRY: dict[str, SourceDescriptor] = {
    "doj_epstein_files_transparency_act": SourceDescriptor(
        source_key="doj_epstein_files_transparency_act",
        label="DOJ / Epstein Files Transparency Act release",
        family="official_release",
        is_official_release=True,
        is_leak=False,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=True,
        reason="efta_doc_id",
    ),
    "house_oversight_release": SourceDescriptor(
        source_key="house_oversight_release",
        label="House Oversight release",
        family="official_release",
        is_official_release=True,
        is_leak=False,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=True,
        reason="house_oversight_doc_id_or_original_drop",
    ),
    "jeeproject_yahoo_leak": SourceDescriptor(
        source_key="jeeproject_yahoo_leak",
        label="JEE Project Yahoo leak",
        family="leak",
        is_official_release=False,
        is_leak=True,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=False,
        reason="jeeproject_account_or_drop",
    ),
    "ehud_barak_reconstructed_leak": SourceDescriptor(
        source_key="ehud_barak_reconstructed_leak",
        label="Ehud Barak reconstructed leak",
        family="leak",
        is_official_release=False,
        is_leak=True,
        is_reconstructed_email=True,
        doc_shape_is_trustworthy=False,
        reason="ehud_barak_account_or_drop",
    ),
    "unknown": SourceDescriptor(
        source_key="unknown",
        label="Unknown source",
        family="unknown",
        is_official_release=False,
        is_leak=False,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=False,
        reason="no_matching_rule",
    ),
    "mixed_provenance": SourceDescriptor(
        source_key="mixed_provenance",
        label="Mixed provenance",
        family="mixed",
        is_official_release=False,
        is_leak=False,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=False,
        reason="multiple_row_level_source_keys",
    ),
}

_EHUD_BARAK_ACCOUNT_EMAILS = frozenset({
    "ehbarak1@gmail.com",
    "ehud.barak@hyperion-eb.com",
})
_DOJ_VOLUME_EFTA_DOC_ID_RE = re.compile(r"^vol\d+-efta\d+-pdf$")


def _text(value: Any) -> str:
    return str(value or "").strip().lower()


def _descriptor(source_key: str) -> SourceDescriptor:
    return _SOURCE_REGISTRY.get(source_key, _SOURCE_REGISTRY["unknown"])


def classify_source_metadata(
    *,
    doc_id: str | None = None,
    account_email: str | None = None,
    email_drop_id: str | None = None,
    release_batch: int | str | None = None,
) -> SourceDescriptor:
    """Classify a corpus row/document into a stable provenance family.

    The rules intentionally lean on the explicit metadata already present in the parquet
    rather than on fuzzy content heuristics.
    """

    del release_batch  # reserved for future refinements; current rules do not need it.

    doc_id_text = _text(doc_id)
    account_email_text = _text(account_email)
    email_drop_id_text = _text(email_drop_id)

    if doc_id_text.startswith("house_oversight_") or email_drop_id_text == "original":
        return _descriptor("house_oversight_release")
    if doc_id_text.startswith("efta") or _DOJ_VOLUME_EFTA_DOC_ID_RE.match(doc_id_text):
        return _descriptor("doj_epstein_files_transparency_act")
    if email_drop_id_text == "yahoo_2" or account_email_text == "jeeproject@yahoo.com":
        return _descriptor("jeeproject_yahoo_leak")
    if email_drop_id_text == "ehud_ddos_dropsite_1" or account_email_text in _EHUD_BARAK_ACCOUNT_EMAILS:
        return _descriptor("ehud_barak_reconstructed_leak")
    return _descriptor("unknown")


def classify_document_source(document: EmailDocument) -> SourceDescriptor:
    """Classify a document using the corpus metadata already attached to it."""

    document_source_key = _text(document.metadata.get("document_source_key"))
    if document_source_key:
        return _descriptor(document_source_key)

    row_source_keys = document.metadata.get("row_source_keys")
    if isinstance(row_source_keys, (list, tuple, set, frozenset)):
        normalized_keys = {str(value).strip() for value in row_source_keys if str(value).strip()}
        if len(normalized_keys) == 1:
            return _descriptor(next(iter(normalized_keys)))
        if len(normalized_keys) > 1:
            return _descriptor("mixed_provenance")

    return classify_source_metadata(
        doc_id=document.doc_id,
        account_email=str(document.metadata.get("account_email") or ""),
        email_drop_id=str(document.metadata.get("email_drop_id") or ""),
        release_batch=document.metadata.get("release_batch"),
    )


def document_has_subject_bucket_layout(document: EmailDocument) -> bool:
    """Return whether the document looks like a source-side subject bucket.

    The affected leak subsets often bundle many standalone emails under one ``doc_id`` while
    keeping every row at ``message_index == 0``. That shape should not be treated as a true
    thread/document boundary.
    """

    if len(document.messages) <= 1:
        return False
    return all(message.message_index in (0, None) for message in document.messages)


def should_explode_document(document: EmailDocument) -> bool:
    """Return whether the document should be exploded into per-message synthetic docs."""

    classification = classify_document_source(document)
    return (not classification.doc_shape_is_trustworthy) and document_has_subject_bucket_layout(document)


def source_key_case_sql(
    *,
    doc_id_column: str = "doc_id",
    account_email_column: str = "account_email",
    email_drop_id_column: str = "email_drop_id",
) -> str:
    """Return a DuckDB CASE expression that mirrors :func:`classify_source_metadata`."""

    return f"""
    CASE
        WHEN lower(coalesce({doc_id_column}, '')) LIKE 'house_oversight_%'
          OR lower(coalesce({email_drop_id_column}, '')) = 'original'
            THEN 'house_oversight_release'
        WHEN lower(coalesce({doc_id_column}, '')) LIKE 'efta%'
          OR regexp_matches(lower(coalesce({doc_id_column}, '')), '^vol[0-9]+-efta[0-9]+-pdf$')
            THEN 'doj_epstein_files_transparency_act'
        WHEN lower(coalesce({email_drop_id_column}, '')) = 'yahoo_2'
          OR lower(coalesce({account_email_column}, '')) = 'jeeproject@yahoo.com'
            THEN 'jeeproject_yahoo_leak'
        WHEN lower(coalesce({email_drop_id_column}, '')) = 'ehud_ddos_dropsite_1'
          OR lower(coalesce({account_email_column}, '')) IN ('ehbarak1@gmail.com', 'ehud.barak@hyperion-eb.com')
            THEN 'ehud_barak_reconstructed_leak'
        ELSE 'unknown'
    END
    """.strip()


def source_registry() -> dict[str, SourceDescriptor]:
    """Return a copy of the static source registry keyed by ``source_key``."""

    return dict(_SOURCE_REGISTRY)

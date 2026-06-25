"""Document-to-text rendering.

This module owns deterministic plain-text formatting of hydrated EmailDocument objects. It consumes documents and metadata flags. It does not search or expand linked clusters."""

from __future__ import annotations

from typing import Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.normalize.body import normalize_body
from jmail_utils.search.models import SearchResult
from jmail_utils.search.rendering.utils import _stringify


def render_document(
    document: EmailDocument,
    *,
    matching_rows: Sequence[SearchResult] = (),
    include_document_metadata: bool = True,
    include_message_metadata: bool = True,
    linked_cluster_doc_ids: Sequence[str] = (),
) -> str:
    lines: list[str] = []
    lines.append("=" * 80)
    lines.append(f"doc_id: {document.doc_id}")
    if document.earliest_sent_at is not None:
        lines.append(f"earliest_sent_at: {document.earliest_sent_at.isoformat()}")
    if document.latest_sent_at is not None:
        lines.append(f"latest_sent_at: {document.latest_sent_at.isoformat()}")
    if linked_cluster_doc_ids:
        lines.append(f"linked_cluster_doc_ids: {', '.join(linked_cluster_doc_ids)}")
    if include_document_metadata:
        for key in (
            "document_source_key",
            "row_source_keys",
            "account_emails",
            "folder_paths",
            "email_drop_ids",
            "release_batches",
            "is_promotional",
            "epstein_is_sender",
        ):
            if key in document.metadata:
                lines.append(f"{key}: {_stringify(document.metadata.get(key))}")
    if matching_rows:
        lines.append("matching_rows:")
        for row in matching_rows:
            lines.append(
                "  - "
                + " | ".join(
                    [
                        f"row_id={row.row_id}",
                        f"sent_at={row.sent_at.isoformat() if row.sent_at else ''}",
                        f"subject={row.subject or ''}",
                        f"sender={row.sender or ''}",
                    ]
                    + [
                        f"{column}={_stringify(value)}"
                        for column, value in sorted(row.extra_columns.items())
                        if value not in (None, "", (), [], set(), frozenset())
                    ]
                )
            )
    lines.append("")

    for index, message in enumerate(document.messages, start=1):
        lines.append("-" * 80)
        lines.append(f"message {index}")
        if include_message_metadata:
            lines.append(f"  row_id: {message.row_id}")
            lines.append(f"  message_index: {message.message_index}")
            lines.append(f"  sent_at: {message.sent_at.isoformat() if message.sent_at else ''}")
            lines.append(f"  subject: {message.subject or ''}")
            lines.append(f"  sender: {message.sender or ''}")
            for key in ("to_recipients", "cc_recipients", "bcc_recipients", "all_participants", "attachments"):
                value = message.metadata.get(key)
                if value not in (None, ""):
                    lines.append(f"  {key}: {_stringify(value)}")
            lines.append("")
        lines.append(normalize_body(message.body))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"

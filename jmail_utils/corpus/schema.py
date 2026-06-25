"""Corpus schema validation primitives.

This module owns required/optional column definitions and validation errors for parquet inputs. It consumes column metadata discovered by the corpus store. It does not open parquet files directly."""

from __future__ import annotations

from dataclasses import dataclass


_REQUIRED_COLUMNS = (
    "id",
    "doc_id",
    "sender",
    "subject",
    "to_recipients",
    "cc_recipients",
    "bcc_recipients",
    "sent_at",
)

_EXPECTED_OPTIONAL_COLUMNS = (
    "message_index",
    "content_markdown",
    "content_html",
    "attachments",
    "account_email",
    "email_drop_id",
    "folder_path",
    "is_promotional",
    "release_batch",
    "epstein_is_sender",
    "all_participants",
)

@dataclass(frozen=True)
class CorpusSchema:
    columns: tuple[dict[str, str], ...]
    missing_required: tuple[str, ...]
    missing_optional: tuple[str, ...]
    unexpected: tuple[str, ...]

    @property
    def available_names(self) -> tuple[str, ...]:
        return tuple(column["name"] for column in self.columns)

    @property
    def is_compatible(self) -> bool:
        return not self.missing_required

class SchemaValidationError(ValueError):
    pass

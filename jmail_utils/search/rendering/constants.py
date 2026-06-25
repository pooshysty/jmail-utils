"""Render defaults for search and dump output.

This module owns stable metadata column names used by document dumping. It is consumed by CLI and render helpers. It does not render content itself."""

from __future__ import annotations

DEFAULT_MATCH_COLUMNS = (
    "to_recipients",
    "cc_recipients",
    "bcc_recipients",
    "all_participants",
    "account_email",
    "folder_path",
    "email_drop_id",
    "release_batch",
)

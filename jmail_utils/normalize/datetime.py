"""Datetime parsing helpers.

This module owns tolerant conversion of string values into datetime objects used by corpus search and clustering. It consumes primitive date/time text. It does not query parquet files."""

from __future__ import annotations

from datetime import datetime


def parse_datetime(value: str | datetime | None) -> datetime | None:
    """Parse common timestamp values found in the corpus."""

    if value is None or isinstance(value, datetime):
        return value
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None

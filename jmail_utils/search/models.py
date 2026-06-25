"""Search query and result data models.

This module owns immutable structures passed between CLI, corpus queries, and rendering. It consumes primitive query parameters and row output fields. It does not execute SQL or format documents."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping


@dataclass(frozen=True)
class SearchQuery:
    """Generic corpus search configuration."""

    start: datetime | None = None
    end: datetime | None = None
    any_terms: tuple[str, ...] = ()
    all_terms: tuple[str, ...] = ()
    contact_terms: tuple[str, ...] = ()
    participant_terms: tuple[str, ...] = ()
    search_in: tuple[str, ...] = ("all",)
    limit: int = 200
    order: str = "asc"
    case_sensitive: bool = False
    include_broken_dates_when_unbounded: bool = True


@dataclass(frozen=True)
class SearchResult:
    """A row returned by corpus search."""

    row_id: str
    doc_id: str
    sent_at: datetime | None
    subject: str | None
    sender: str | None
    snippet: str
    extra_columns: Mapping[str, Any] = field(default_factory=dict)

"""Data containers for participant entity table search."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jmail_utils.core.artifacts import dedupe_terms


@dataclass(frozen=True)
class SearchScope:
    scope_type: str
    contact_id: str
    contact_canonical_name: str
    address_id: str
    address_canonical_email: str
    primary_address_email: str
    total_occurrences: int
    name_terms: tuple[str, ...]
    email_terms: tuple[str, ...]

    @property
    def scope_id(self) -> str:
        return self.address_id if self.scope_type == "address" else self.contact_id

    @property
    def search_terms(self) -> tuple[str, ...]:
        return dedupe_terms((*self.name_terms, *self.email_terms))


@dataclass(frozen=True)
class ContactMatch:
    query: str
    matched_via: str
    scope: SearchScope
    search_terms: tuple[str, ...]


@dataclass(frozen=True)
class EntityTableSource:
    directory: Path
    mapping_table: Path
    summary_table: Path
    resolved: bool

    @property
    def label(self) -> str:
        return "resolved" if self.resolved else "baseline"


__all__ = ["SearchScope", "ContactMatch", "EntityTableSource"]

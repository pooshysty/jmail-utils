"""Entity-map email term audits for placeholder and suspicious domains.

This module owns a small diagnostic over participant/entity JSONL tables and the runtime
search scopes derived from them. It does not modify maps, apply overrides, or
decide whether a term is source-verified.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from jmail_utils.core.artifacts import DEFAULT_MAPS_DIR, DEFAULT_REVIEW_OVERRIDES_DIR, string_value
from jmail_utils.normalize.contacts import canonicalize_email_address
from jmail_utils.review.data.overrides import (
    SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME,
    load_suspicious_email_term_rows,
)
from jmail_utils.search.contacts.scopes import load_contact_search_scopes
from jmail_utils.search.contacts.source import discover_entity_table_source
from jmail_utils.search.contacts.tables import read_entity_table_rows


DEFAULT_PLACEHOLDER_DOMAINS = ("example.com", "example.org", "example.net", "example.invalid")
DEFAULT_SUSPICIOUS_EMAILS: tuple[str, ...] = ()
SUSPICIOUS_EMAIL_ACTIVE_DECISIONS = frozenset({"flag", "flag_suspicious", "suspicious"})
SUSPICIOUS_EMAIL_CLEAR_DECISIONS = frozenset({"clear", "clear_flag", "ignore", "not_suspicious"})
ENTITY_EMAIL_AUDIT_CSV_FIELDS = (
    "surface",
    "row_number",
    "record_id",
    "field",
    "email",
    "domain",
    "issue_kinds",
    "canonical_name",
    "canonical_email",
    "observed_email",
    "email_status",
    "raw_contact",
    "source_path",
)

_EMAIL_TOKEN_RE = re.compile(r"[A-Za-z0-9._%+\-=®]+@[A-Za-z0-9.-]+")


@dataclass(frozen=True)
class EntityEmailAuditRow:
    surface: str
    row_number: int
    record_id: str
    field: str
    email: str
    domain: str
    issue_kinds: str
    canonical_name: str = ""
    canonical_email: str = ""
    observed_email: str = ""
    email_status: str = ""
    raw_contact: str = ""
    source_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalized_domain(value: str) -> str:
    return value.strip().lower().lstrip("@")


def _normalized_email_set(values: Iterable[str]) -> frozenset[str]:
    normalized: set[str] = set()
    for value in values:
        email = canonicalize_email_address(value)
        if email:
            normalized.add(email)
    return frozenset(normalized)


def load_suspicious_email_terms(path: str | Path, *, missing_ok: bool = False) -> tuple[str, ...]:
    """Load analyst-flagged suspicious email terms from a JSONL file.

    Rows are keyed by normalized email and use last-row-wins semantics, matching
    the participant override files. Active decisions flag a term for audit;
    clear decisions remove a previous flag.
    """

    decisions: dict[str, bool] = {}
    for row in load_suspicious_email_term_rows(Path(path), missing_ok=missing_ok):
        email = canonicalize_email_address(row.get("email"))
        if not email:
            continue
        decision = string_value(row.get("decision")).casefold() or "flag_suspicious"
        if decision in SUSPICIOUS_EMAIL_CLEAR_DECISIONS:
            decisions[email] = False
        elif decision in SUSPICIOUS_EMAIL_ACTIVE_DECISIONS:
            decisions[email] = True
    return tuple(sorted(email for email, active in decisions.items() if active))


def _iter_emails(value: object) -> Iterable[str]:
    seen: set[str] = set()
    text = string_value(value)
    for match in _EMAIL_TOKEN_RE.finditer(text):
        email = canonicalize_email_address(match.group(0))
        if not email or email in seen:
            continue
        seen.add(email)
        yield email


def _issue_kinds(email: str, *, placeholder_domains: frozenset[str], suspicious_emails: frozenset[str]) -> tuple[str, ...]:
    _local, separator, domain = email.rpartition("@")
    if not separator:
        return ()
    kinds: list[str] = []
    if domain in placeholder_domains:
        kinds.append("placeholder_domain")
    if email in suspicious_emails:
        kinds.append("suspicious_email")
    return tuple(kinds)


def _record_id(row: Mapping[str, object], *, resolved: bool) -> str:
    if resolved:
        for key in ("resolved_group_id", "entity_id", "root_group_id", "group_id"):
            value = string_value(row.get(key))
            if value:
                return value
    for key in ("group_id", "entity_id", "email"):
        value = string_value(row.get(key))
        if value:
            return value
    return ""


def _context_value(row: Mapping[str, object], *keys: str) -> str:
    for key in keys:
        value = string_value(row.get(key))
        if value:
            return value
    return ""


def _audit_csv_rows(
    rows: Sequence[Mapping[str, object]],
    *,
    surface: str,
    source_path: Path,
    resolved: bool,
    placeholder_domains: frozenset[str],
    suspicious_emails: frozenset[str],
) -> list[EntityEmailAuditRow]:
    audit_rows: list[EntityEmailAuditRow] = []
    for row_number, row in enumerate(rows, start=2):
        record_id = _record_id(row, resolved=resolved)
        canonical_name = _context_value(row, "resolved_canonical_name", "canonical_name")
        canonical_email = _context_value(row, "resolved_canonical_email", "effective_group_canonical_email", "canonical_email", "email")
        observed_email = _context_value(row, "observed_email")
        email_status = _context_value(row, "email_status")
        raw_contact = _context_value(row, "raw_contact")
        for field, value in row.items():
            for email in _iter_emails(value):
                kinds = _issue_kinds(email, placeholder_domains=placeholder_domains, suspicious_emails=suspicious_emails)
                if not kinds:
                    continue
                _local, _separator, domain = email.rpartition("@")
                audit_rows.append(
                    EntityEmailAuditRow(
                        surface=surface,
                        row_number=row_number,
                        record_id=record_id,
                        field=str(field),
                        email=email,
                        domain=domain,
                        issue_kinds=" | ".join(kinds),
                        canonical_name=canonical_name,
                        canonical_email=canonical_email,
                        observed_email=observed_email,
                        email_status=email_status,
                        raw_contact=raw_contact,
                        source_path=str(source_path),
                    )
                )
    return audit_rows


def _audit_search_scopes(
    entity_tables: str | Path,
    *,
    placeholder_domains: frozenset[str],
    suspicious_emails: frozenset[str],
) -> list[EntityEmailAuditRow]:
    audit_rows: list[EntityEmailAuditRow] = []
    for index, scope in enumerate(load_contact_search_scopes(entity_tables), start=1):
        term_groups = (("name_terms", scope.name_terms), ("email_terms", scope.email_terms))
        for field, terms in term_groups:
            for term in terms:
                for email in _iter_emails(term):
                    kinds = _issue_kinds(email, placeholder_domains=placeholder_domains, suspicious_emails=suspicious_emails)
                    if not kinds:
                        continue
                    _local, _separator, domain = email.rpartition("@")
                    audit_rows.append(
                        EntityEmailAuditRow(
                            surface="search_scope",
                            row_number=index,
                            record_id=scope.scope_id,
                            field=field,
                            email=email,
                            domain=domain,
                            issue_kinds=" | ".join(kinds),
                            canonical_name=scope.contact_canonical_name,
                            canonical_email=scope.primary_address_email,
                            observed_email=scope.address_canonical_email if scope.scope_type == "address" else "",
                            email_status="",
                            raw_contact="",
                            source_path=str(Path(entity_tables).expanduser().resolve()),
                        )
                    )
    return audit_rows


def audit_entity_email_terms(
    entity_tables: str | Path,
    *,
    placeholder_domains: Iterable[str] = DEFAULT_PLACEHOLDER_DOMAINS,
    suspicious_emails: Iterable[str] = DEFAULT_SUSPICIOUS_EMAILS,
    suspicious_email_terms: str | Path | None = None,
) -> dict[str, object]:
    """Return placeholder/suspicious email diagnostics for entity maps and scopes."""

    source = discover_entity_table_source(entity_tables)
    placeholder_domain_set = frozenset(_normalized_domain(value) for value in placeholder_domains if _normalized_domain(value))
    canonical_suspicious_terms_path = (DEFAULT_REVIEW_OVERRIDES_DIR / SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME).resolve()
    use_repo_default_review = source.directory == DEFAULT_MAPS_DIR.expanduser().resolve()
    suspicious_email_terms_path = (
        Path(suspicious_email_terms).expanduser().resolve()
        if suspicious_email_terms is not None
        else canonical_suspicious_terms_path
        if use_repo_default_review and canonical_suspicious_terms_path.exists()
        else source.directory / SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME
    )
    suspicious_terms_explicit = suspicious_email_terms is not None
    suspicious_terms_exists = suspicious_email_terms_path.exists()
    if suspicious_terms_explicit or suspicious_terms_exists:
        configured_suspicious_emails = load_suspicious_email_terms(suspicious_email_terms_path)
    else:
        configured_suspicious_emails = ()
    suspicious_email_set = _normalized_email_set(tuple(suspicious_emails) + configured_suspicious_emails)

    mapping_rows = read_entity_table_rows(source.mapping_table)
    summary_rows = read_entity_table_rows(source.summary_table)
    registry_jsonl_path = source.directory / "canonical_email_registry.jsonl"
    registry_rows = read_entity_table_rows(registry_jsonl_path, record_type="canonical_email_registry", missing_ok=True)

    audit_rows: list[EntityEmailAuditRow] = []
    audit_rows.extend(
        _audit_csv_rows(
            mapping_rows,
            surface="mapping",
            source_path=source.mapping_table,
            resolved=source.resolved,
            placeholder_domains=placeholder_domain_set,
            suspicious_emails=suspicious_email_set,
        )
    )
    audit_rows.extend(
        _audit_csv_rows(
            summary_rows,
            surface="summary",
            source_path=source.summary_table,
            resolved=source.resolved,
            placeholder_domains=placeholder_domain_set,
            suspicious_emails=suspicious_email_set,
        )
    )
    audit_rows.extend(
        _audit_csv_rows(
            registry_rows,
            surface="canonical_email_registry",
            source_path=registry_jsonl_path,
            resolved=False,
            placeholder_domains=placeholder_domain_set,
            suspicious_emails=suspicious_email_set,
        )
    )
    audit_rows.extend(
        _audit_search_scopes(
            source.directory,
            placeholder_domains=placeholder_domain_set,
            suspicious_emails=suspicious_email_set,
        )
    )
    audit_rows.sort(key=lambda row: (row.surface, row.email, row.record_id, row.field, row.row_number))

    issue_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    surface_counts: Counter[str] = Counter()
    for row in audit_rows:
        for kind in row.issue_kinds.split(" | "):
            if kind:
                issue_counts[kind] += 1
        domain_counts[row.domain] += 1
        surface_counts[row.surface] += 1

    return {
        "schema_version": 1,
        "entity_table_source": {
            "directory": str(source.directory),
            "mapping_path": str(source.mapping_table),
            "summary_path": str(source.summary_table),
            "resolved": source.resolved,
        },
        "placeholder_domains": sorted(placeholder_domain_set),
        "suspicious_emails": sorted(suspicious_email_set),
        "suspicious_email_terms_path": str(suspicious_email_terms_path),
        "suspicious_email_terms_exists": suspicious_terms_exists,
        "suspicious_email_terms_explicit": suspicious_terms_explicit,
        "row_count": len(audit_rows),
        "distinct_email_count": len({row.email for row in audit_rows}),
        "issue_kind_counts": dict(sorted(issue_counts.items())),
        "domain_counts": dict(sorted(domain_counts.items())),
        "surface_counts": dict(sorted(surface_counts.items())),
        "rows": [row.to_dict() for row in audit_rows],
        "review_note": (
            "This audit reports suspicious entity-map email terms. It does not prove the term is false; "
            "verify against source material or explicit overrides before changing runtime search expansion."
        ),
    }


__all__ = [
    "DEFAULT_PLACEHOLDER_DOMAINS",
    "DEFAULT_SUSPICIOUS_EMAILS",
    "ENTITY_EMAIL_AUDIT_CSV_FIELDS",
    "EntityEmailAuditRow",
    "SUSPICIOUS_EMAIL_TERMS_FILENAME",
    "audit_entity_email_terms",
    "load_suspicious_email_terms",
]

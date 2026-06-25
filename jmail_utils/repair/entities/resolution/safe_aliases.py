"""Safe alias map export from resolved entity mapping rows."""

from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
import re
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import int_value as _int, string_value as _string
from jmail_utils.normalize.contacts import canonicalize_email_address, canonicalize_name, extract_email_address
from jmail_utils.search.contacts.tables import read_entity_table_rows as _read_entity_table_rows

from jmail_utils.repair.entities.resolution.models import SafeAliasBuildReport

_SAFE_ALIAS_GENERIC_EMAIL_LOCALS = frozenset({
    "admin",
    "assistant",
    "billing",
    "bookings",
    "compliance",
    "contact",
    "events",
    "help",
    "info",
    "legal",
    "mail",
    "media",
    "noreply",
    "no-reply",
    "notifications",
    "office",
    "press",
    "reservations",
    "sales",
    "staff",
    "support",
    "team",
    "unknown",
})

_SAFE_ALIAS_GENERIC_SENDER_TOKENS = frozenset({
    "account",
    "admin",
    "assistant",
    "associates",
    "avenue",
    "blackberry",
    "blvd",
    "building",
    "cell",
    "co",
    "com",
    "company",
    "confidential",
    "consulting",
    "corp",
    "corporation",
    "court",
    "drive",
    "email",
    "fax",
    "floor",
    "gmail",
    "group",
    "hotmail",
    "http",
    "https",
    "inc",
    "iphone",
    "llc",
    "llp",
    "ltd",
    "management",
    "mobile",
    "new",
    "note",
    "ny",
    "office",
    "org",
    "outlook",
    "phone",
    "plaza",
    "road",
    "sent",
    "ste",
    "street",
    "suite",
    "tel",
    "telephone",
    "unknown",
    "view",
    "www",
    "yahoo",
    "york",
})

_SAFE_ALIAS_NAME_PARTICLES = frozenset({"de", "del", "der", "di", "du", "la", "le", "van", "von"})
_SAFE_ALIAS_EMAIL_PATTERN = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")


def _sequence_ratio(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _normalized_email_key(value: str) -> str:
    email = canonicalize_email_address(_string(value))
    return _string(email).casefold()


def _email_parts(value: str) -> tuple[str, str] | None:
    text = _normalized_email_key(value)
    if not text or not _SAFE_ALIAS_EMAIL_PATTERN.match(text):
        return None
    local, domain = text.split("@", 1)
    if not local or not domain:
        return None
    return local, domain


def _is_safe_email_alias(candidate_email: str, target_email: str) -> bool:
    candidate_parts = _email_parts(candidate_email)
    target_parts = _email_parts(target_email)
    if not candidate_parts or not target_parts:
        return False
    candidate_local, candidate_domain = candidate_parts
    target_local, target_domain = target_parts
    if candidate_domain != target_domain:
        return False
    if candidate_local in _SAFE_ALIAS_GENERIC_EMAIL_LOCALS:
        return False
    if candidate_local == target_local:
        return False
    if min(len(candidate_local), len(target_local)) >= 4 and (
        candidate_local in target_local or target_local in candidate_local
    ):
        return True
    return _sequence_ratio(candidate_local, target_local) >= 0.75


def _sender_alias_candidate_strings(row: Mapping[str, object]) -> tuple[str, ...]:
    values: list[str] = []
    display_name = _string(row.get("display_name"))
    if display_name:
        values.append(display_name)
    raw_contact = _string(row.get("raw_contact"))
    if raw_contact:
        if "<" in raw_contact:
            prefix = raw_contact.split("<", 1)[0].strip().strip('"')
            if prefix:
                values.append(prefix)
        elif "@" not in raw_contact:
            values.append(raw_contact)
    return tuple(dict.fromkeys(values))


def _is_safe_sender_alias(candidate_name: str, target_name: str) -> bool:
    candidate = canonicalize_name(candidate_name)
    target = canonicalize_name(target_name)
    if not candidate or not target or candidate in {"", "unknown"} or target in {"", "unknown"}:
        return False
    if candidate == target:
        return False

    candidate_tokens = tuple(token for token in candidate.split() if token)
    target_tokens = tuple(token for token in target.split() if token)
    if len(candidate_tokens) < 2:
        return False
    if sum(char.isalpha() for char in candidate) < 6:
        return False
    if len(candidate_tokens) > len(target_tokens) + 2:
        return False
    if any(any(char.isdigit() for char in token) for token in candidate_tokens):
        return False
    if any(token in _SAFE_ALIAS_GENERIC_SENDER_TOKENS for token in candidate_tokens):
        return False

    candidate_meaningful = {
        token
        for token in candidate_tokens
        if len(token) >= 3 and token not in _SAFE_ALIAS_NAME_PARTICLES
    }
    target_meaningful = {
        token
        for token in target_tokens
        if len(token) >= 3 and token not in _SAFE_ALIAS_NAME_PARTICLES
    }
    shared_meaningful = candidate_meaningful & target_meaningful
    ratio = _sequence_ratio(candidate, target)

    surname_match = bool(
        candidate_tokens
        and target_tokens
        and (
            (candidate_tokens[-1] == target_tokens[-1] and len(candidate_tokens[-1]) >= 3)
            or (len(candidate_tokens[-1]) >= 3 and target_tokens[-1].startswith(candidate_tokens[-1]))
            or (len(target_tokens[-1]) >= 3 and candidate_tokens[-1].startswith(target_tokens[-1]))
        )
    )
    initial_match = (
        len(candidate_tokens) >= 2
        and len(target_tokens) >= 2
        and candidate_tokens[0] == target_tokens[0]
        and len(candidate_tokens[0]) >= 4
        and len(candidate_tokens[-1]) == 1
        and candidate_tokens[-1] == target_tokens[-1][:1]
    )

    if initial_match:
        return True
    if surname_match and shared_meaningful:
        return True
    if shared_meaningful and ratio >= 0.72:
        return True
    return ratio >= 0.88


def alias_maps_from_entity_mapping_rows(
    mapping_rows: Sequence[Mapping[str, object]],
    *,
    include_inactive: bool = False,
    min_occurrences: int = 1,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Build MergeConfig-compatible alias maps from entity mapping rows.

    The input may be either the raw mapping table or the resolved mapping table emitted by
    ``build_resolved_entity_tables()`` / ``export_resolved_entity_tables()``. When resolved
    columns are present, the resolved canonical name/email win. Inactive rows from the resolved
    mapping are skipped by default so analyst-rejected variants do not re-enter the runtime
    alias graph.
    """

    merged_email_aliases = dict(email_aliases or {})
    merged_sender_aliases = dict(sender_aliases or {})

    for row in mapping_rows:
        occurrences = _int(row.get("occurrences")) or 1
        if occurrences < max(1, min_occurrences):
            continue

        active_flag = _string(row.get("is_active")).lower()
        if not include_inactive and active_flag in {"no", "false", "0"}:
            continue

        target_email = canonicalize_email_address(
            _string(row.get("resolved_canonical_email")) or _string(row.get("canonical_email"))
        )
        target_name = canonicalize_name(
            _string(row.get("resolved_canonical_name")) or _string(row.get("canonical_name"))
        )

        candidate_emails: set[str] = set()
        observed_email = canonicalize_email_address(_string(row.get("observed_email")))
        if observed_email:
            candidate_emails.add(observed_email)
        for candidate_value in (
            _string(row.get("effective_group_canonical_email")),
            _string(row.get("canonical_email")),
        ):
            candidate_email = canonicalize_email_address(candidate_value)
            if candidate_email:
                candidate_emails.add(candidate_email)
        raw_contact_email = extract_email_address(_string(row.get("raw_contact")))
        if raw_contact_email:
            candidate_emails.add(raw_contact_email)

        if target_email:
            for candidate_email in candidate_emails:
                if candidate_email != target_email:
                    merged_email_aliases[candidate_email] = target_email

        if target_name and target_name != "unknown":
            for candidate_value in (_string(row.get("raw_contact")), _string(row.get("display_name"))):
                candidate_name = canonicalize_name(candidate_value)
                if candidate_name and candidate_name != "unknown" and candidate_name != target_name:
                    merged_sender_aliases[candidate_name] = target_name

    return merged_email_aliases, merged_sender_aliases



def load_alias_maps_from_entity_mapping_table(
    mapping_table: str | Path,
    *,
    include_inactive: bool = False,
    min_occurrences: int = 1,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    rows = _read_entity_table_rows(Path(mapping_table), missing_ok=True)
    return alias_maps_from_entity_mapping_rows(
        rows,
        include_inactive=include_inactive,
        min_occurrences=min_occurrences,
        email_aliases=email_aliases,
        sender_aliases=sender_aliases,
    )



def safe_alias_maps_from_entity_mapping_rows(
    mapping_rows: Sequence[Mapping[str, object]],
    *,
    include_inactive: bool = False,
    min_occurrences: int = 2,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str], SafeAliasBuildReport]:
    """Build conservative alias maps from reviewed entity mapping rows.

    Unlike :func:`alias_maps_from_entity_mapping_rows`, this helper keeps only aliases that:

    - resolve to exactly one canonical target,
    - meet a minimum aggregated occurrence threshold,
    - and pass conservative safety checks so generic mailbox / footer / address-style aliases
      do not re-enter the runtime graph.
    """

    min_occurrences = max(1, min_occurrences)
    merged_email_aliases = dict(email_aliases or {})
    merged_sender_aliases = dict(sender_aliases or {})

    email_targets: dict[str, set[str]] = defaultdict(set)
    sender_targets: dict[str, set[str]] = defaultdict(set)
    email_support: Counter[str] = Counter()
    sender_support: Counter[str] = Counter()
    unsafe_email_aliases: set[str] = set()
    unsafe_sender_aliases: set[str] = set()

    for row in mapping_rows:
        active_flag = _string(row.get("is_active")).lower()
        if not include_inactive and active_flag in {"no", "false", "0"}:
            continue
        occurrences = _int(row.get("occurrences")) or 1

        target_email = canonicalize_email_address(
            _string(row.get("resolved_canonical_email")) or _string(row.get("canonical_email"))
        )
        if target_email:
            candidate_emails: set[str] = set()
            observed_email = canonicalize_email_address(_string(row.get("observed_email")))
            if observed_email:
                candidate_emails.add(observed_email)
            raw_contact_email = extract_email_address(_string(row.get("raw_contact")))
            if raw_contact_email:
                candidate_emails.add(raw_contact_email)
            for candidate_value in (
                _string(row.get("effective_group_canonical_email")),
                _string(row.get("canonical_email")),
            ):
                candidate_email = canonicalize_email_address(candidate_value)
                if candidate_email:
                    candidate_emails.add(candidate_email)
            for candidate_email in candidate_emails:
                if candidate_email == target_email:
                    continue
                if not _is_safe_email_alias(candidate_email, target_email):
                    unsafe_email_aliases.add(candidate_email)
                    continue
                email_targets[candidate_email].add(target_email)
                email_support[candidate_email] += occurrences

        target_name = canonicalize_name(
            _string(row.get("resolved_canonical_name")) or _string(row.get("canonical_name"))
        )
        if target_name and target_name != "unknown":
            for candidate_value in _sender_alias_candidate_strings(row):
                candidate_name = canonicalize_name(candidate_value)
                if not candidate_name or candidate_name in {"", "unknown"} or candidate_name == target_name:
                    continue
                if not _is_safe_sender_alias(candidate_name, target_name):
                    unsafe_sender_aliases.add(candidate_name)
                    continue
                sender_targets[candidate_name].add(target_name)
                sender_support[candidate_name] += occurrences

    conflicting_email_aliases = {alias for alias, targets in email_targets.items() if len(targets) > 1}
    conflicting_sender_aliases = {alias for alias, targets in sender_targets.items() if len(targets) > 1}
    low_support_email_aliases: set[str] = set()
    low_support_sender_aliases: set[str] = set()

    added_email_aliases = 0
    for alias, targets in sorted(email_targets.items()):
        if alias in conflicting_email_aliases:
            continue
        if email_support[alias] < min_occurrences:
            low_support_email_aliases.add(alias)
            continue
        target = next(iter(targets))
        existing = merged_email_aliases.get(alias)
        if existing and existing != target:
            conflicting_email_aliases.add(alias)
            continue
        if alias not in merged_email_aliases:
            added_email_aliases += 1
        merged_email_aliases[alias] = target

    added_sender_aliases = 0
    for alias, targets in sorted(sender_targets.items()):
        if alias in conflicting_sender_aliases:
            continue
        if sender_support[alias] < min_occurrences:
            low_support_sender_aliases.add(alias)
            continue
        target = next(iter(targets))
        existing = merged_sender_aliases.get(alias)
        if existing and existing != target:
            conflicting_sender_aliases.add(alias)
            continue
        if alias not in merged_sender_aliases:
            added_sender_aliases += 1
        merged_sender_aliases[alias] = target

    report = SafeAliasBuildReport(
        input_row_count=len(mapping_rows),
        added_email_aliases=added_email_aliases,
        added_sender_aliases=added_sender_aliases,
        rejected_conflicting_email_aliases=len(conflicting_email_aliases),
        rejected_conflicting_sender_aliases=len(conflicting_sender_aliases),
        rejected_unsafe_email_aliases=len(unsafe_email_aliases),
        rejected_unsafe_sender_aliases=len(unsafe_sender_aliases),
        rejected_low_support_email_aliases=len(low_support_email_aliases),
        rejected_low_support_sender_aliases=len(low_support_sender_aliases),
    )
    return merged_email_aliases, merged_sender_aliases, report



def load_safe_alias_maps_from_entity_mapping_table(
    mapping_table: str | Path,
    *,
    include_inactive: bool = False,
    min_occurrences: int = 2,
    email_aliases: Mapping[str, str] | None = None,
    sender_aliases: Mapping[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str], SafeAliasBuildReport]:
    rows = _read_entity_table_rows(Path(mapping_table), missing_ok=True)
    return safe_alias_maps_from_entity_mapping_rows(
        rows,
        include_inactive=include_inactive,
        min_occurrences=min_occurrences,
        email_aliases=email_aliases,
        sender_aliases=sender_aliases,
    )

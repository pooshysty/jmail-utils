"""Raw contact parsing and corpus contact catalog construction."""

from __future__ import annotations

from collections import Counter
import html
from pathlib import Path
from typing import Iterator

from jmail_utils.corpus.participants import parse_recipient_contacts
from jmail_utils.normalize.contacts import extract_email_address, normalize_name_key

from jmail_utils.repair.entities.group.models import ParsedContact
from jmail_utils.repair.entities.group.shared import (
    _ANGLE_BLOCK_PATTERN,
    _EMAIL_PATTERN,
    _INCOMPLETE_ANGLE_PATTERN,
    _INCOMPLETE_BRACKET_PATTERN,
    _PAREN_BLOCK_PATTERN,
    _WHITESPACE_PATTERN,
)


def compact_name_key(value: str | None) -> str:
    return normalize_name_key(value).replace(" ", "")


def _display_name_from_raw(raw_contact: str) -> str | None:
    text = html.unescape(raw_contact).strip()
    text = _EMAIL_PATTERN.sub(" ", text)
    text = _ANGLE_BLOCK_PATTERN.sub(" ", text)
    text = _INCOMPLETE_ANGLE_PATTERN.sub(" ", text)
    text = _INCOMPLETE_BRACKET_PATTERN.sub(" ", text)
    text = _PAREN_BLOCK_PATTERN.sub(" ", text)
    text = text.replace("=", " ")
    text = _WHITESPACE_PATTERN.sub(" ", text).strip(" \t<>[]()\"'")
    if "," in text:
        pieces = [piece.strip() for piece in text.split(",") if piece.strip()]
        if len(pieces) >= 2:
            text = " ".join(pieces[1:] + [pieces[0]])
    return text or None


def parse_contact(raw_contact: str) -> ParsedContact:
    raw_email_match = _EMAIL_PATTERN.search(raw_contact or "")
    raw_email = raw_email_match.group(1).lower() if raw_email_match else None
    canonical_email = extract_email_address(raw_contact)
    display_name = _display_name_from_raw(raw_contact)
    normalized_name = normalize_name_key(display_name or raw_contact)
    return ParsedContact(
        raw_contact=raw_contact,
        display_name=display_name,
        normalized_name=normalized_name,
        raw_email=raw_email,
        canonical_email=canonical_email,
    )

def iter_parquet_contacts(parquet_path: str | Path) -> Iterator[tuple[str, str]]:
    """Yield ``(role, raw_contact)`` pairs from the parquet corpus.

    The role is one of ``sender``, ``to``, ``cc``, or ``bcc``.
    """

    parquet = Path(parquet_path).expanduser().resolve()
    import duckdb

    con = duckdb.connect()
    cursor = con.execute(
        f"""
        SELECT sender, to_recipients, cc_recipients, bcc_recipients
        FROM read_parquet('{parquet.as_posix()}')
        """
    )
    while True:
        batch = cursor.fetchmany(10_000)
        if not batch:
            break
        for sender, to_recipients, cc_recipients, bcc_recipients in batch:
            if sender:
                yield ("sender", sender)
            for recipient in parse_recipient_contacts(to_recipients):
                yield ("to", recipient)
            for recipient in parse_recipient_contacts(cc_recipients):
                yield ("cc", recipient)
            for recipient in parse_recipient_contacts(bcc_recipients):
                yield ("bcc", recipient)


def _empty_contact_stat(parsed: ParsedContact) -> dict[str, object]:
    return {
        "raw_contact": parsed.raw_contact,
        "display_name": parsed.display_name or "",
        "normalized_name": parsed.normalized_name,
        "raw_email": parsed.raw_email or "",
        "canonical_email": parsed.canonical_email or "",
        "occurrences": 0,
        "roles": Counter(),
    }


def build_contact_catalog(parquet_path: str | Path) -> dict[str, dict[str, object]]:
    catalog: dict[str, dict[str, object]] = {}
    for role, raw_contact in iter_parquet_contacts(parquet_path):
        if raw_contact not in catalog:
            catalog[raw_contact] = _empty_contact_stat(parse_contact(raw_contact))
        stat = catalog[raw_contact]
        stat["occurrences"] = int(stat["occurrences"]) + 1
        roles = stat["roles"]
        assert isinstance(roles, Counter)
        roles[role] += 1
    return catalog

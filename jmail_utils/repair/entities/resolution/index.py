"""Lookup indexes for baseline participant entity summaries."""

from __future__ import annotations

from collections import defaultdict
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import string_value

from jmail_utils.repair.entities.resolution.models import _GroupSummaryIndex
from jmail_utils.repair.entities.resolution.shared import _normalized_email_key, _normalized_name_key


def build_group_summary_index(summary_rows: Sequence[Mapping[str, object]]) -> _GroupSummaryIndex:
    by_group_id: dict[str, Mapping[str, object]] = {}
    by_name: dict[str, list[str]] = defaultdict(list)
    by_email: dict[str, list[str]] = defaultdict(list)
    by_name_email: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in summary_rows:
        group_id = string_value(row.get("group_id"))
        if not group_id:
            continue
        by_group_id[group_id] = row
        name_key = _normalized_name_key(string_value(row.get("canonical_name")))
        email_key = _normalized_email_key(string_value(row.get("canonical_email")))
        if name_key:
            by_name[name_key].append(group_id)
        if email_key:
            by_email[email_key].append(group_id)
        if name_key or email_key:
            by_name_email[(name_key, email_key)].append(group_id)
    return _GroupSummaryIndex(
        by_group_id=by_group_id,
        by_name=dict(by_name),
        by_email=dict(by_email),
        by_name_email=dict(by_name_email),
    )


def resolve_group_id(
    group_id: str | None,
    canonical_name: str | None,
    canonical_email: str | None,
    summary_index: _GroupSummaryIndex,
) -> str | None:
    group_id = string_value(group_id)
    if group_id and group_id in summary_index.by_group_id:
        return group_id

    name_key = _normalized_name_key(string_value(canonical_name))
    email_key = _normalized_email_key(string_value(canonical_email))

    if name_key or email_key:
        matches = summary_index.by_name_email.get((name_key, email_key), [])
        if len(matches) == 1:
            return matches[0]
    if name_key:
        matches = summary_index.by_name.get(name_key, [])
        if len(matches) == 1:
            return matches[0]
    if email_key:
        matches = summary_index.by_email.get(email_key, [])
        if len(matches) == 1:
            return matches[0]
    return None

"""Human override loading for participant entity resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import string_value
from jmail_utils.normalize.contacts import canonicalize_email_address
from jmail_utils.review.data.overrides import (
    load_entity_group_anchor_rows,
    load_entity_group_link_rows,
    load_entity_name_decision_rows,
)

from jmail_utils.repair.entities.resolution.index import build_group_summary_index, resolve_group_id
from jmail_utils.repair.entities.resolution.models import NameReviewState

def require_overrides_dir(overrides_dir: str | Path) -> Path:
    root = Path(overrides_dir).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"participant override directory not found: {root}")
    return root


def load_name_review_state(overrides_dir: str | Path, summary_rows: Sequence[Mapping[str, object]]) -> NameReviewState:
    overrides_root = Path(overrides_dir)
    summary_index = build_group_summary_index(summary_rows)
    anchor_decisions: dict[str, str] = {}
    variant_decisions: dict[tuple[str, str], str] = {}
    for row in load_entity_name_decision_rows(overrides_root, missing_ok=True):
        decision_type = string_value(row.get("decision_type"))
        resolved_group_id = resolve_group_id(
            row.get("group_id"),
            row.get("canonical_name"),
            row.get("canonical_email"),
            summary_index,
        )
        if not resolved_group_id:
            continue
        decision = string_value(row.get("decision"))
        if decision_type == "anchor":
            anchor_decisions[resolved_group_id] = decision
        elif decision_type == "variant":
            raw_contact = string_value(row.get("raw_contact"))
            if not raw_contact:
                continue
            variant_decisions[(resolved_group_id, raw_contact)] = decision
    return NameReviewState(anchor_decisions=anchor_decisions, variant_decisions=variant_decisions)



def load_group_anchor_overrides(
    overrides_dir: str | Path,
    summary_rows: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, str]]:
    overrides_root = Path(overrides_dir)
    summary_index = build_group_summary_index(summary_rows)
    latest: dict[str, dict[str, str]] = {}
    for row in load_entity_group_anchor_rows(overrides_root, missing_ok=True):
        resolved_group_id = resolve_group_id(
            row.get("group_id"),
            row.get("canonical_name"),
            row.get("canonical_email"),
            summary_index,
        )
        if not resolved_group_id:
            continue
        latest[resolved_group_id] = {
            "new_canonical_name": string_value(row.get("new_canonical_name")),
            "new_canonical_email": string_value(canonicalize_email_address(row.get("new_canonical_email"))),
            "note": string_value(row.get("note")),
            "created_at": string_value(row.get("created_at")),
        }
    return latest



def load_group_link_overrides(
    overrides_dir: str | Path,
    summary_rows: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, str]]:
    overrides_root = Path(overrides_dir)
    summary_index = build_group_summary_index(summary_rows)
    latest: dict[str, dict[str, str]] = {}
    for row in load_entity_group_link_rows(overrides_root, missing_ok=True):
        source_group_id = resolve_group_id(
            row.get("source_group_id"),
            row.get("source_canonical_name"),
            row.get("source_canonical_email"),
            summary_index,
        )
        if not source_group_id:
            continue
        target_group_id = resolve_group_id(
            row.get("target_group_id"),
            row.get("target_canonical_name"),
            row.get("target_canonical_email"),
            summary_index,
        )
        latest[source_group_id] = {
            "target_group_id": string_value(target_group_id),
            "decision": string_value(row.get("decision")),
            "note": string_value(row.get("note")),
            "created_at": string_value(row.get("created_at")),
        }
    return latest

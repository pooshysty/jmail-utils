"""Generated review queue exports for participant aliases.

This module owns lightweight review queue generation from baseline entity
tables. It consumes in-memory entity table rows and emits generated review
surfaces. It does not mutate resolved mappings or apply overrides.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import (
    ENTITY_GROUP_ANCHOR_QUEUE_BASENAME,
    ENTITY_GROUP_REVIEW_QUEUE_BASENAME,
)
from jmail_utils.search.contacts.tables import write_entity_table_records


_CONFIDENCE_WEIGHT = {
    "high": 0.5,
    "medium": 1.25,
    "low": 1.0,
}
_EVIDENCE_WEIGHT = {
    "weak_email_owner": 1.5,
    "email_only_group": 1.3,
    "small_edit_distance": 1.2,
    "compact_superset_match": 1.15,
    "standalone_name_group": 1.0,
}



def _summary_by_group(summary_rows: Sequence[Mapping[str, object]]) -> dict[str, Mapping[str, object]]:
    return {str(row.get("group_id", "")): row for row in summary_rows}



def build_name_anchor_queue(
    summary_rows: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for row in summary_rows:
        total_occurrences = int(row.get("group_total_occurrences", 0) or 0)
        review_rows = int(row.get("review_rows", 0) or 0)
        medium_rows = int(row.get("medium_mapped_rows", 0) or 0)
        low_rows = int(row.get("low_mapped_rows", 0) or 0)
        high_rows = int(row.get("high_mapped_rows", 0) or 0)
        impact_score = total_occurrences * max(review_rows, 1)
        if medium_rows > 0:
            impact_score += total_occurrences * 2
        if high_rows > 0 and (medium_rows > 0 or low_rows > 0):
            impact_score += total_occurrences
        if impact_score >= 500:
            review_tier = "priority_anchor"
        elif impact_score >= 150:
            review_tier = "important"
        else:
            review_tier = "routine"
        rows.append({
            "group_id": row.get("group_id", ""),
            "canonical_name": row.get("canonical_name", ""),
            "canonical_email": row.get("canonical_email", ""),
            "group_total_occurrences": total_occurrences,
            "review_rows": review_rows,
            "high_mapped_rows": high_rows,
            "medium_mapped_rows": medium_rows,
            "low_mapped_rows": low_rows,
            "group_examples": row.get("group_examples", ""),
            "priority_score": int(impact_score),
            "review_tier": review_tier,
            "recommended_action": "confirm_anchor" if high_rows > 0 else "inspect_anchor",
        })
    rows.sort(key=lambda row: (-int(row["priority_score"]), str(row["canonical_name"]).lower()))
    return rows



def build_name_variant_review_queue(
    review_rows: Sequence[Mapping[str, object]],
    summary_rows: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    summary_lookup = _summary_by_group(summary_rows)
    rows: list[dict[str, object]] = []
    for row in review_rows:
        group_id = str(row.get("group_id", ""))
        summary = summary_lookup.get(group_id, {})
        total_occurrences = int(summary.get("group_total_occurrences", row.get("group_total_occurrences", 0) or 0) or 0)
        occurrences = int(row.get("occurrences", 0) or 0)
        confidence_bucket = str(row.get("confidence_bucket", "low") or "low")
        evidence = str(row.get("evidence", "") or "")
        email_status = str(row.get("email_status", "") or "")
        score = occurrences + total_occurrences * _CONFIDENCE_WEIGHT.get(confidence_bucket, 1.0)
        score *= _EVIDENCE_WEIGHT.get(evidence, 1.0)
        if email_status in {"ambiguous_shared_email", "ocr_email_variant_candidate", "candidate_group_email"}:
            score *= 1.3
            recommended_action = "review_email_owner"
        elif confidence_bucket == "medium":
            recommended_action = "confirm_alias"
        else:
            recommended_action = "review_alias"
        rows.append({
            "group_id": group_id,
            "canonical_name": row.get("canonical_name", ""),
            "canonical_email": row.get("canonical_email", ""),
            "raw_contact": row.get("raw_contact", ""),
            "display_name": row.get("display_name", ""),
            "observed_email": row.get("observed_email", ""),
            "email_status": email_status,
            "occurrences": occurrences,
            "confidence_bucket": confidence_bucket,
            "confidence_score": row.get("confidence_score", ""),
            "evidence": evidence,
            "group_total_occurrences": total_occurrences,
            "group_examples": row.get("group_examples", summary.get("group_examples", "")),
            "priority_score": round(float(score), 2),
            "recommended_action": recommended_action,
        })
    rows.sort(key=lambda row: (-float(row["priority_score"]), str(row["canonical_name"]).lower(), str(row["raw_contact"]).lower()))
    return rows




def export_name_review_queues(
    tables: Mapping[str, Sequence[Mapping[str, object]]],
    output_dir: str | Path,
    *,
    prefix: str = "entity_group",
) -> dict[str, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    anchor_queue = build_name_anchor_queue(tables.get("summary", ()))
    variant_queue = build_name_variant_review_queue(tables.get("review", ()), tables.get("summary", ()))
    return {
        "anchor_queue": write_entity_table_records(
            output / f"{prefix}_anchor_queue.jsonl",
            anchor_queue,
            record_type=ENTITY_GROUP_ANCHOR_QUEUE_BASENAME,
        ),
        "variant_queue": write_entity_table_records(
            output / f"{prefix}_review_queue.jsonl",
            variant_queue,
            record_type=ENTITY_GROUP_REVIEW_QUEUE_BASENAME,
        ),
    }

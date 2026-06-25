"""Entity mapping/review/summary table construction and writing."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import (
    CANONICAL_EMAIL_REGISTRY_BASENAME,
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
)
from jmail_utils.search.contacts.tables import write_entity_table_records

from jmail_utils.repair.entities.group.contacts import build_contact_catalog
from jmail_utils.repair.entities.group.models import CandidateIndex, EmailRegistryEntry
from jmail_utils.repair.entities.group.names import _looks_like_person_name, build_candidate_names
from jmail_utils.repair.entities.group.registry import _role_mix, build_email_registry, resolve_contact
from jmail_utils.repair.entities.group.shared import _levenshtein_distance


def _email_relation(
    email: str,
    resolved_name: str,
    primary_email: str,
    group_emails: set[str],
    email_registry: Mapping[str, EmailRegistryEntry],
) -> str:
    if not email:
        return "no_email"
    if email == primary_email:
        return "primary_email"
    if email in group_emails:
        return "known_group_email"
    entry = email_registry.get(email)
    if entry and entry.status == "ambiguous_shared_email":
        return "ambiguous_shared_email"
    if primary_email and _levenshtein_distance(email, primary_email) <= 2:
        return "ocr_email_variant_candidate"
    if entry and entry.canonical_name == resolved_name:
        return "candidate_group_email"
    return "new_email_for_group"


def _sorted_group_ids(group_stats: Mapping[str, dict[str, object]]) -> dict[str, str]:
    ordered = sorted(
        group_stats.items(),
        key=lambda item: (-int(item[1]["group_total_occurrences"]), str(item[0]).lower()),
    )
    return {canonical_name: f"G{index + 1:05d}" for index, (canonical_name, _stat) in enumerate(ordered)}


def _group_examples(raw_counts: Counter[str], *, limit: int = 5) -> str:
    return " | ".join(raw for raw, _count in raw_counts.most_common(limit))


def _choose_primary_email(email_counts: Counter[str], email_registry: Mapping[str, EmailRegistryEntry]) -> str:
    trusted = [
        (email, count)
        for email, count in email_counts.items()
        if email_registry.get(email) and email_registry[email].status in {"trusted_override", "trusted_email"}
    ]
    if trusted:
        trusted.sort(key=lambda item: (-item[1], item[0]))
        return trusted[0][0]
    if email_counts:
        return max(email_counts.items(), key=lambda item: (item[1], item[0]))[0]
    return ""


def build_entity_tables(parquet_path: str | Path) -> dict[str, list[dict[str, object]]]:
    contact_catalog = build_contact_catalog(parquet_path)
    candidate_names = build_candidate_names(contact_catalog)
    candidate_index = CandidateIndex(candidate_names)
    email_registry = build_email_registry(contact_catalog, candidate_index)

    resolved_rows: list[dict[str, object]] = []
    group_stats: dict[str, dict[str, object]] = defaultdict(lambda: {
        "group_total_occurrences": 0,
        "raw_counts": Counter(),
        "email_counts": Counter(),
        "bucket_counts": Counter(),
    })

    for raw_contact, stat in contact_catalog.items():
        resolved = resolve_contact(stat, candidate_index, email_registry)
        occurrences = int(stat.get("occurrences") or 0)
        roles = stat.get("roles")
        assert isinstance(roles, Counter)
        canonical_email = str(stat.get("canonical_email") or "")
        resolved_rows.append({
            "canonical_name": resolved.canonical_name,
            "raw_contact": raw_contact,
            "display_name": str(stat.get("display_name") or ""),
            "normalized_name": str(stat.get("normalized_name") or ""),
            "observed_email": canonical_email,
            "occurrences": occurrences,
            "role_mix": _role_mix(roles),
            "confidence_bucket": resolved.confidence_bucket,
            "confidence_score": resolved.confidence_score,
            "evidence": resolved.evidence,
            "matched_via_email": "yes" if resolved.matched_via_email else "no",
        })
        group_stat = group_stats[resolved.canonical_name]
        group_stat["group_total_occurrences"] += occurrences
        group_stat["raw_counts"][raw_contact] += occurrences
        if canonical_email:
            group_stat["email_counts"][canonical_email] += occurrences
        group_stat["bucket_counts"][resolved.confidence_bucket] += 1

    group_id_map = _sorted_group_ids(group_stats)
    group_rows: list[dict[str, object]] = []
    review_rows: list[dict[str, object]] = []
    summary_rows: list[dict[str, object]] = []

    group_primary_emails: dict[str, str] = {}
    group_known_emails: dict[str, set[str]] = {}
    for canonical_name, stat in group_stats.items():
        email_counts = stat["email_counts"]
        assert isinstance(email_counts, Counter)
        primary_email = _choose_primary_email(email_counts, email_registry)
        group_primary_emails[canonical_name] = primary_email
        group_known_emails[canonical_name] = set(email_counts)

    review_counts: Counter[str] = Counter()
    for row in resolved_rows:
        canonical_name = str(row["canonical_name"])
        stat = group_stats[canonical_name]
        raw_counts = stat["raw_counts"]
        assert isinstance(raw_counts, Counter)
        group_examples = _group_examples(raw_counts)
        observed_email = str(row["observed_email"] or "")
        primary_email = group_primary_emails[canonical_name]
        email_status = _email_relation(
            observed_email,
            canonical_name,
            primary_email,
            group_known_emails[canonical_name],
            email_registry,
        )
        group_row = {
            "group_id": group_id_map[canonical_name],
            "canonical_name": canonical_name,
            "canonical_email": primary_email,
            "raw_contact": row["raw_contact"],
            "display_name": row["display_name"],
            "observed_email": observed_email,
            "email_status": email_status,
            "occurrences": row["occurrences"],
            "role_mix": row["role_mix"],
            "confidence_bucket": row["confidence_bucket"],
            "confidence_score": row["confidence_score"],
            "evidence": row["evidence"],
            "group_variant_count": sum(stat["bucket_counts"].values()),
            "group_total_occurrences": stat["group_total_occurrences"],
            "group_examples": group_examples,
        }
        group_rows.append(group_row)
        reviewable_name = _looks_like_person_name(str(row["normalized_name"])) or bool(observed_email)
        needs_review = row["confidence_bucket"] != "high" or email_status in {
            "ambiguous_shared_email",
            "ocr_email_variant_candidate",
            "new_email_for_group",
            "candidate_group_email",
        }
        if needs_review and reviewable_name and canonical_name != "unknown":
            review_rows.append(group_row)
            review_counts[canonical_name] += 1

    for canonical_name, stat in group_stats.items():
        raw_counts = stat["raw_counts"]
        bucket_counts = stat["bucket_counts"]
        assert isinstance(raw_counts, Counter)
        assert isinstance(bucket_counts, Counter)
        summary_rows.append({
            "group_id": group_id_map[canonical_name],
            "canonical_name": canonical_name,
            "canonical_email": group_primary_emails[canonical_name],
            "group_variant_count": sum(bucket_counts.values()),
            "group_total_occurrences": stat["group_total_occurrences"],
            "group_examples": _group_examples(raw_counts),
            "high_mapped_rows": bucket_counts.get("high", 0),
            "medium_mapped_rows": bucket_counts.get("medium", 0),
            "low_mapped_rows": bucket_counts.get("low", 0),
            "review_rows": review_counts.get(canonical_name, 0),
        })

    email_rows: list[dict[str, object]] = []
    for email, entry in sorted(email_registry.items(), key=lambda item: (-item[1].total_occurrences, item[0])):
        email_rows.append({
            "canonical_name": entry.canonical_name or "",
            "email": email,
            "email_status": entry.status,
            "total_occurrences": entry.total_occurrences,
            "distinct_name_count": entry.distinct_name_count,
            "top_name_share": entry.top_name_share,
            "top_names": " | ".join(entry.top_names),
        })

    group_rows.sort(
        key=lambda row: (
            -int(row["group_total_occurrences"]),
            str(row["canonical_name"]).lower(),
            -int(row["occurrences"]),
            str(row["raw_contact"]).lower(),
        )
    )
    review_rows.sort(
        key=lambda row: (
            -int(row["group_total_occurrences"]),
            str(row["canonical_name"]).lower(),
            str(row["confidence_bucket"]),
            -int(row["occurrences"]),
        )
    )
    summary_rows.sort(key=lambda row: (-int(row["group_total_occurrences"]), str(row["canonical_name"]).lower()))

    return {
        "mapping": group_rows,
        "review": review_rows,
        "summary": summary_rows,
        "email_registry": email_rows,
    }


def write_entity_tables(
    tables: Mapping[str, Sequence[Mapping[str, object]]],
    output_dir: str | Path,
    *,
    prefix: str = "entity_group",
) -> dict[str, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    mapping_rows = tables.get("mapping", ())
    summary_rows = tables.get("summary", ())
    review_rows = tables.get("review", ())
    email_registry_rows = tables.get("email_registry", ())
    return {
        "mapping": write_entity_table_records(
            output / f"{prefix}_mapping.jsonl",
            mapping_rows,
            record_type=ENTITY_GROUP_MAPPING_BASENAME,
        ),
        "review": write_entity_table_records(
            output / f"{prefix}_review_candidates.jsonl",
            review_rows,
            record_type=ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
        ),
        "summary": write_entity_table_records(
            output / f"{prefix}_summary.jsonl",
            summary_rows,
            record_type=ENTITY_GROUP_SUMMARY_BASENAME,
        ),
        "email_registry": write_entity_table_records(
            output / "canonical_email_registry.jsonl",
            email_registry_rows,
            record_type=CANONICAL_EMAIL_REGISTRY_BASENAME,
        ),
    }


def export_entity_tables(parquet_path: str | Path, output_dir: str | Path, *, prefix: str = "entity_group") -> dict[str, Path]:
    tables = build_entity_tables(parquet_path)
    return write_entity_tables(tables, output_dir, prefix=prefix)

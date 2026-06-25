"""Resolved entity table construction and export."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import (
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    int_value as _int,
    string_value as _string,
)
from jmail_utils.normalize.contacts import canonicalize_email_address
from jmail_utils.repair.utils.disjoint_set import DisjointSet
from jmail_utils.search.contacts.tables import write_entity_table_records

from jmail_utils.repair.entities.resolution.overrides import (
    load_group_anchor_overrides,
    load_group_link_overrides,
    load_name_review_state,
)
from jmail_utils.repair.entities.resolution.shared import _CLEAR_LINK_DECISIONS, _MERGE_DECISIONS


def _follow_parent(group_id: str, parent_map: Mapping[str, str]) -> str:
    current = group_id
    seen: set[str] = set()
    while (
        current in parent_map
        and parent_map[current]
        and parent_map[current] not in seen
        and parent_map[current] != current
    ):
        seen.add(current)
        current = parent_map[current]
    return current



def _would_create_cycle(source_group_id: str, target_group_id: str, parent_map: Mapping[str, str]) -> bool:
    current = target_group_id
    seen: set[str] = set()
    while current in parent_map and current not in seen:
        if current == source_group_id:
            return True
        seen.add(current)
        current = parent_map[current]
    return current == source_group_id



def _choose_component_root(
    members: Sequence[str],
    *,
    explicit_root_candidates: set[str],
    approved_groups: set[str],
    group_state: Mapping[str, Mapping[str, object]],
) -> str:
    def _score(group_id: str) -> tuple[int, int, int, str]:
        meta = group_state[group_id]
        return (
            1 if group_id in approved_groups else 0,
            1 if _string(meta.get("effective_canonical_name")) else 0,
            _int(meta.get("group_total_occurrences")),
            group_id,
        )

    candidate_pool = [group_id for group_id in members if group_id in explicit_root_candidates]
    if not candidate_pool:
        candidate_pool = [group_id for group_id in members if group_id in approved_groups]
    if not candidate_pool:
        candidate_pool = list(members)
    candidate_pool = sorted(candidate_pool)
    return max(candidate_pool, key=_score)



def _choose_entity_email(root_group_id: str, members: Sequence[str], group_state: Mapping[str, Mapping[str, object]]) -> str:
    root_email = _string(group_state[root_group_id].get("effective_canonical_email"))
    if root_email:
        return root_email
    email_counts: Counter[str] = Counter()
    for group_id in members:
        email = _string(group_state[group_id].get("effective_canonical_email"))
        if email:
            email_counts[email] += _int(group_state[group_id].get("group_total_occurrences"))
    if not email_counts:
        return ""
    return email_counts.most_common(1)[0][0]



def _choose_entity_name(root_group_id: str, members: Sequence[str], group_state: Mapping[str, Mapping[str, object]]) -> str:
    root_name = _string(group_state[root_group_id].get("effective_canonical_name"))
    if root_name:
        return root_name
    name_counts: Counter[str] = Counter()
    for group_id in members:
        name = _string(group_state[group_id].get("effective_canonical_name"))
        if name:
            name_counts[name] += _int(group_state[group_id].get("group_total_occurrences"))
    if not name_counts:
        return "unknown"
    return name_counts.most_common(1)[0][0]


def _stable_row_tiebreaker(row: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(key), _string(value))
        for key, value in sorted(row.items(), key=lambda item: str(item[0]))
    )



def build_resolved_entity_tables(
    tables: Mapping[str, Sequence[Mapping[str, object]]],
    overrides_dir: str | Path,
) -> dict[str, list[dict[str, object]]]:
    summary_rows = [dict(row) for row in tables.get("summary", ())]
    mapping_rows = [dict(row) for row in tables.get("mapping", ())]
    if not summary_rows or not mapping_rows:
        return {"resolved_mapping": [], "resolved_summary": []}

    review_state = load_name_review_state(overrides_dir, summary_rows)
    approved_groups = review_state.approved_groups
    group_anchor_overrides = load_group_anchor_overrides(overrides_dir, summary_rows)
    group_link_overrides = load_group_link_overrides(overrides_dir, summary_rows)

    group_state: dict[str, dict[str, object]] = {}
    for row in summary_rows:
        group_id = _string(row.get("group_id"))
        base_name = _string(row.get("canonical_name"))
        base_email = _string(canonicalize_email_address(row.get("canonical_email")))
        override = group_anchor_overrides.get(group_id, {})
        effective_name = _string(override.get("new_canonical_name")) or base_name
        effective_email = _string(override.get("new_canonical_email")) or base_email
        group_state[group_id] = {
            "base_canonical_name": base_name,
            "base_canonical_email": base_email,
            "effective_canonical_name": effective_name,
            "effective_canonical_email": effective_email,
            "group_total_occurrences": _int(row.get("group_total_occurrences")),
        }

    parent_map: dict[str, str] = {}
    for source_group_id, row in group_link_overrides.items():
        decision = _string(row.get("decision"))
        target_group_id = _string(row.get("target_group_id"))
        if decision in _CLEAR_LINK_DECISIONS:
            parent_map.pop(source_group_id, None)
            continue
        if decision not in _MERGE_DECISIONS or not target_group_id or source_group_id == target_group_id:
            continue
        if source_group_id not in group_state or target_group_id not in group_state:
            continue
        if _would_create_cycle(source_group_id, target_group_id, parent_map):
            continue
        parent_map[source_group_id] = target_group_id

    dsu = DisjointSet(group_state.keys())
    for source_group_id, target_group_id in parent_map.items():
        dsu.union(source_group_id, target_group_id)

    email_buckets: dict[str, list[str]] = defaultdict(list)
    for group_id, meta in group_state.items():
        email = _string(meta.get("effective_canonical_email"))
        if email and group_id in approved_groups:
            email_buckets[email].append(group_id)
    for grouped_ids in email_buckets.values():
        if len(grouped_ids) < 2:
            continue
        grouped_ids = sorted(set(grouped_ids))
        head = grouped_ids[0]
        for group_id in grouped_ids[1:]:
            dsu.union(head, group_id)

    component_members: dict[str, list[str]] = defaultdict(list)
    for group_id in group_state:
        component_members[dsu.find(group_id)].append(group_id)

    explicit_root_candidates_by_component: dict[str, set[str]] = defaultdict(set)
    for group_id in group_state:
        if group_id in parent_map or group_id in parent_map.values():
            component_root = dsu.find(group_id)
            explicit_root_candidates_by_component[component_root].add(_follow_parent(group_id, parent_map))

    email_merge_components: set[str] = set()
    for grouped_ids in email_buckets.values():
        if len(grouped_ids) > 1:
            email_merge_components.add(dsu.find(grouped_ids[0]))

    component_resolution: dict[str, dict[str, object]] = {}
    for component_id, members in component_members.items():
        sorted_members = sorted(members)
        root_group_id = _choose_component_root(
            sorted_members,
            explicit_root_candidates=explicit_root_candidates_by_component.get(component_id, set()),
            approved_groups=approved_groups,
            group_state=group_state,
        )
        resolved_name = _choose_entity_name(root_group_id, sorted_members, group_state)
        resolved_email = _choose_entity_email(root_group_id, sorted_members, group_state)
        merge_basis_bits: list[str] = []
        if explicit_root_candidates_by_component.get(component_id):
            merge_basis_bits.append("manual_group_link")
        if component_id in email_merge_components:
            merge_basis_bits.append("same_canonical_email")
        component_resolution[component_id] = {
            "entity_id": root_group_id,
            "root_group_id": root_group_id,
            "resolved_canonical_name": resolved_name,
            "resolved_canonical_email": resolved_email,
            "source_group_ids": tuple(sorted_members),
            "source_group_count": len(sorted_members),
            "merge_basis": "|".join(merge_basis_bits) or "self",
        }

    resolved_mapping_rows: list[dict[str, object]] = []
    resolved_examples: dict[str, Counter[str]] = defaultdict(Counter)
    resolved_source_names: dict[str, Counter[str]] = defaultdict(Counter)
    resolved_active_occurrences: Counter[str] = Counter()
    resolved_inactive_occurrences: Counter[str] = Counter()
    resolved_active_rows: Counter[str] = Counter()
    resolved_inactive_rows: Counter[str] = Counter()

    for row in mapping_rows:
        source_group_id = _string(row.get("group_id"))
        if source_group_id not in group_state:
            continue
        component_id = dsu.find(source_group_id)
        entity = component_resolution[component_id]
        raw_contact = _string(row.get("raw_contact"))
        variant_decision = review_state.variant_decisions.get((source_group_id, raw_contact), "")
        is_active = variant_decision != "reject_alias"
        resolved_row = dict(row)
        resolved_row.update({
            "effective_group_canonical_name": _string(group_state[source_group_id].get("effective_canonical_name")),
            "effective_group_canonical_email": _string(group_state[source_group_id].get("effective_canonical_email")),
            "resolved_group_id": entity["entity_id"],
            "resolved_canonical_name": entity["resolved_canonical_name"],
            "resolved_canonical_email": entity["resolved_canonical_email"],
            "root_group_id": entity["root_group_id"],
            "source_group_count": entity["source_group_count"],
            "anchor_decision": review_state.anchor_decisions.get(source_group_id, ""),
            "variant_decision": variant_decision,
            "is_active": "yes" if is_active else "no",
            "merge_basis": entity["merge_basis"],
        })
        resolved_mapping_rows.append(resolved_row)

        occurrences = _int(row.get("occurrences"))
        entity_id = _string(entity["entity_id"])
        resolved_source_names[entity_id][_string(row.get("canonical_name"))] += max(occurrences, 1)
        if is_active:
            resolved_examples[entity_id][raw_contact] += max(occurrences, 1)
            resolved_active_occurrences[entity_id] += occurrences
            resolved_active_rows[entity_id] += 1
        else:
            resolved_inactive_occurrences[entity_id] += occurrences
            resolved_inactive_rows[entity_id] += 1

    resolved_mapping_rows.sort(
        key=lambda row: (
            str(row.get("resolved_group_id", "")),
            -_int(row.get("occurrences")),
            _string(row.get("raw_contact")),
            _string(row.get("group_id")),
            _string(row.get("canonical_name")),
            _string(row.get("canonical_email")),
            _stable_row_tiebreaker(row),
        )
    )

    resolved_summary_rows: list[dict[str, object]] = []
    for component_id, entity in sorted(
        component_resolution.items(),
        key=lambda item: (-resolved_active_occurrences[_string(item[1]["entity_id"])], _string(item[1]["entity_id"])),
    ):
        entity_id = _string(entity["entity_id"])
        source_group_ids = tuple(sorted(_string(group_id) for group_id in entity.get("source_group_ids", ())))
        source_names = [group_state[group_id]["effective_canonical_name"] for group_id in source_group_ids if group_id in group_state]
        resolved_summary_rows.append({
            "entity_id": entity_id,
            "canonical_name": _string(entity.get("resolved_canonical_name")),
            "canonical_email": _string(entity.get("resolved_canonical_email")),
            "root_group_id": _string(entity.get("root_group_id")),
            "source_group_count": _int(entity.get("source_group_count")),
            "source_group_ids": " | ".join(source_group_ids),
            "source_canonical_names": " | ".join(source_names),
            "active_row_count": resolved_active_rows[entity_id],
            "inactive_row_count": resolved_inactive_rows[entity_id],
            "group_total_occurrences": resolved_active_occurrences[entity_id],
            "inactive_occurrences": resolved_inactive_occurrences[entity_id],
            "group_examples": " | ".join(raw for raw, _count in resolved_examples[entity_id].most_common(5)),
            "merge_basis": _string(entity.get("merge_basis")),
        })

    return {
        "resolved_mapping": resolved_mapping_rows,
        "resolved_summary": resolved_summary_rows,
    }

def export_resolved_entity_tables(
    tables: Mapping[str, Sequence[Mapping[str, object]]],
    output_dir: str | Path,
    *,
    overrides_dir: str | Path,
    prefix: str = "entity_group",
) -> dict[str, Path]:
    resolved_tables = build_resolved_entity_tables(tables, overrides_dir)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    mapping_rows = resolved_tables.get("resolved_mapping", ())
    summary_rows = resolved_tables.get("resolved_summary", ())
    return {
        "resolved_mapping": write_entity_table_records(
            output / f"{prefix}_resolved_mapping.jsonl",
            mapping_rows,
            record_type=ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
        ),
        "resolved_summary": write_entity_table_records(
            output / f"{prefix}_resolved_summary.jsonl",
            summary_rows,
            record_type=ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
        ),
    }

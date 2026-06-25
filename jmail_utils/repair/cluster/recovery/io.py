"""IO helpers for recovery artifacts.

This module owns JSON loading and assignment-row helpers used by risky-singleton
recovery. It consumes generated pipeline outputs and returns typed records or
primitive rows. It does not decide recovery actions.
"""

from __future__ import annotations

import json
from pathlib import Path
from collections import Counter, defaultdict
from typing import Sequence

from jmail_utils.repair.entities.resolution import load_safe_alias_maps_from_entity_mapping_table
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.artifacts import read_cluster_assignment_rows
from jmail_utils.repair.cluster.recovery.models import AssignmentRecord


def _assignment_jsonl_path(path_or_dir: str | Path) -> Path:
    source = Path(path_or_dir).expanduser().resolve()
    return source / "cluster_assignments.jsonl" if source.is_dir() else source

def _load_json_if_exists(path: Path) -> dict[str, object]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))

def _load_assignment_records(path_or_dir: str | Path) -> list[AssignmentRecord]:
    return [
        AssignmentRecord(
            doc_id=str(row.get("doc_id") or ""),
            cluster_id=str(row.get("cluster_id") or ""),
            source_doc_id=str(row.get("source_doc_id") or ""),
        )
        for row in read_cluster_assignment_rows(_assignment_jsonl_path(path_or_dir))
        if str(row.get("doc_id") or "") and str(row.get("cluster_id") or "")
    ]

def _load_baseline_manifest(path_or_dir: str | Path) -> dict[str, object]:
    baseline_dir = Path(path_or_dir).expanduser().resolve()
    if baseline_dir.is_file():
        baseline_dir = baseline_dir.parent
    return _load_json_if_exists(baseline_dir / "manifest.json")

def _load_baseline_metrics(path_or_dir: str | Path) -> dict[str, object]:
    baseline_dir = Path(path_or_dir).expanduser().resolve()
    if baseline_dir.is_file():
        baseline_dir = baseline_dir.parent
    return _load_json_if_exists(baseline_dir / "metrics.json")

def _candidate_config_from_mapping(
    mapping_table: str | Path | None,
    *,
    min_safe_alias_occurrences: int = 2,
) -> MergeConfig:
    if mapping_table is None:
        return MergeConfig()
    email_aliases, sender_aliases, _ = load_safe_alias_maps_from_entity_mapping_table(
        mapping_table,
        min_occurrences=max(1, int(min_safe_alias_occurrences)),
    )
    return MergeConfig(email_aliases=email_aliases, sender_aliases=sender_aliases)

def _cluster_size_map(records: Sequence[AssignmentRecord]) -> dict[str, int]:
    counts: Counter[str] = Counter(record.cluster_id for record in records)
    return dict(counts)

def _build_assignment_index(
    records: Sequence[AssignmentRecord],
) -> tuple[dict[str, AssignmentRecord], dict[str, list[AssignmentRecord]]]:
    by_doc_id: dict[str, AssignmentRecord] = {}
    by_source: dict[str, list[AssignmentRecord]] = defaultdict(list)
    for record in records:
        by_doc_id[record.doc_id] = record
        by_source[record.raw_source_doc_id].append(record)
    return by_doc_id, by_source

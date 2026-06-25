"""Discovery and validation of participant entity runtime tables."""

from __future__ import annotations

import logging
from pathlib import Path

from jmail_utils.core.artifacts import (
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_MAPPING_BASENAME,
    ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
)
from jmail_utils.search.contacts.models import EntityTableSource
from jmail_utils.search.contacts.tables import ENTITY_TABLE_BASENAMES

logger = logging.getLogger(__name__)
_ENTITY_TABLE_FILENAMES = {
    f"{basename}.jsonl"
    for basename in ENTITY_TABLE_BASENAMES
}


def _entity_table_input_directory(path_or_dir: str | Path) -> Path:
    source = Path(path_or_dir).expanduser().resolve()
    if source.is_dir():
        return source
    if source.name in _ENTITY_TABLE_FILENAMES:
        return source.parent
    if source.suffix.lower() in {".csv", ".jsonl"}:
        expected = ", ".join(sorted(_ENTITY_TABLE_FILENAMES))
        raise FileNotFoundError(
            f"Unsupported participant entity table path: {source}. Point the CLI at a directory or one of: {expected}."
        )
    return source


def _pair(directory: Path, mapping_basename: str, summary_basename: str) -> tuple[Path, Path]:
    return directory / f"{mapping_basename}.jsonl", directory / f"{summary_basename}.jsonl"


def discover_entity_table_source(path_or_dir: str | Path) -> EntityTableSource:
    directory = _entity_table_input_directory(path_or_dir)
    resolved_candidates = [
        _pair(directory, ENTITY_GROUP_RESOLVED_MAPPING_BASENAME, ENTITY_GROUP_RESOLVED_SUMMARY_BASENAME),
    ]
    baseline_candidates = [
        _pair(directory, ENTITY_GROUP_MAPPING_BASENAME, ENTITY_GROUP_SUMMARY_BASENAME),
    ]

    for mapping_path, summary_path in resolved_candidates:
        if mapping_path.exists() and summary_path.exists():
            logger.info(
                "Using resolved participant entity tables from %s (mapping=%s summary=%s)",
                directory,
                mapping_path,
                summary_path,
            )
            return EntityTableSource(
                directory=directory,
                mapping_table=mapping_path,
                summary_table=summary_path,
                resolved=True,
            )

    for mapping_path, summary_path in baseline_candidates:
        if mapping_path.exists() and summary_path.exists():
            resolved_missing = [
                path.name
                for candidate_pair in resolved_candidates
                for path in candidate_pair
                if not path.exists()
            ]
            logger.warning(
                "Resolved participant entity tables are unavailable under %s (missing: %s); using baseline entity tables instead.",
                directory,
                ", ".join(resolved_missing),
            )
            return EntityTableSource(
                directory=directory,
                mapping_table=mapping_path,
                summary_table=summary_path,
                resolved=False,
            )

    partial_files = [
        path.name
        for candidate_pair in (*resolved_candidates, *baseline_candidates)
        for path in candidate_pair
        if path.exists()
    ]
    if partial_files:
        resolved_missing = [
            path.name
            for candidate_pair in resolved_candidates
            for path in candidate_pair
            if not path.exists()
        ]
        baseline_missing = [
            path.name
            for candidate_pair in baseline_candidates
            for path in candidate_pair
            if not path.exists()
        ]
        raise FileNotFoundError(
            "Incomplete participant entity tables under "
            f"{directory}. Present: {', '.join(sorted(partial_files))}. "
            f"Missing resolved candidate files: {', '.join(resolved_missing) or 'none'}. "
            f"Missing baseline candidate files: {', '.join(baseline_missing) or 'none'}."
        )

    raise FileNotFoundError(
        f"No participant entity tables found under {directory}. Expected either "
        "`entity_group_resolved_mapping.jsonl` + `entity_group_resolved_summary.jsonl`, "
        "or `entity_group_mapping.jsonl` + `entity_group_summary.jsonl`."
    )


__all__ = ["discover_entity_table_source"]

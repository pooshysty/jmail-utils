"""Shared command helpers for the Jmail CLI.

This module owns cross-command plumbing: logging setup, argparse helpers,
filesystem resolution, CSV/JSON writers, corpus construction, and bootstrap
helpers for runtime maps. It consumes argparse namespaces and repo artifact
constants, and it produces resolved paths or small side-effectful outputs used
by command-family modules. Command registration lives in ``jmail_utils.cli.parser``;
family-specific behavior lives in sibling modules rather than here.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
import sys
from typing import Sequence

from jmail_utils.search.contacts import discover_entity_table_source
from jmail_utils.core.artifacts import (
    ENTITY_GROUP_MAPPING_BASENAME,
    ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
    ENTITY_GROUP_SUMMARY_BASENAME,
    DEFAULT_ENTITY_OVERRIDES_DIR,
    DEFAULT_ENTITY_GROUP_PREFIX,
    DEFAULT_LINKED_DOCUMENT_CLUSTERS,
    DEFAULT_MAPS_DIR,
    DEFAULT_PARQUET,
)
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.search.contacts.tables import read_entity_table_rows
from jmail_utils.search.models import SearchResult

LOG_LEVELS = ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG")
logger = logging.getLogger("jmail_utils.cli.commands")


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, str(level).upper(), logging.WARNING),
        format="%(levelname)s %(name)s: %(message)s",
        force=True,
    )


def _add_corpus_argument(parser: argparse.ArgumentParser, *, include_db: bool = False) -> None:
    parser.add_argument("--file", default=str(DEFAULT_PARQUET), help="Path to the parquet corpus")
    if include_db:
        parser.add_argument("--db", default=None, help="Optional DuckDB database path for cached repeated queries")


def _resolve_output_path(path_value: str | Path, basename: str) -> Path:
    path = Path(path_value).expanduser().resolve()
    return path / basename if path.exists() and path.is_dir() else path


def _entity_tables_dir(args: argparse.Namespace) -> Path:
    return Path(args.entity_tables).expanduser().resolve()


def _maps_dir_path(args: argparse.Namespace) -> Path:
    return Path(args.maps_dir).expanduser().resolve()


def _overrides_dir_path(args: argparse.Namespace, *, default_base: Path | None = None) -> Path:
    raw = getattr(args, "overrides_dir", None)
    if raw is not None:
        return Path(raw).expanduser().resolve()
    canonical = DEFAULT_ENTITY_OVERRIDES_DIR.expanduser().resolve()
    default_maps = DEFAULT_MAPS_DIR.expanduser().resolve()
    if canonical.exists() and (default_base is None or default_base.expanduser().resolve() == default_maps):
        return canonical
    base = default_base or _maps_dir_path(args)
    return base / "overrides"


def _default_entity_mapping_table(prefer_dir: str | Path | None = None) -> Path | None:
    root = Path(prefer_dir).expanduser().resolve() if prefer_dir is not None else Path(DEFAULT_MAPS_DIR).expanduser().resolve()
    try:
        source = discover_entity_table_source(root)
    except FileNotFoundError:
        logger.info(
            "No participant entity mapping table found under %s; linked-cluster safe-alias loading is disabled",
            root,
        )
        return None
    logger.info("Using %s participant entity mapping table: %s", source.label, source.mapping_table)
    return source.mapping_table


def _linked_cluster_outdir(args: argparse.Namespace) -> Path:
    if getattr(args, "outdir", None):
        return Path(args.outdir).expanduser().resolve()
    output = Path(args.out).expanduser().resolve()
    if output.suffix and output.suffix.lower() != ".jsonl":
        raise ValueError(f"linked-document cluster runtime maps must be JSONL: {output}")
    return output.parent if output.suffix.lower() == ".jsonl" else output


def _linked_cluster_output_path(args: argparse.Namespace, outdir: Path) -> Path:
    output = Path(args.out).expanduser().resolve()
    if output.suffix and output.suffix.lower() != ".jsonl":
        raise ValueError(f"linked-document cluster runtime maps must be JSONL: {output}")
    if output.suffix.lower() == ".jsonl":
        return output
    return outdir / DEFAULT_LINKED_DOCUMENT_CLUSTERS.name


def _linked_document_clusters_path(args: argparse.Namespace) -> Path:
    return _resolve_output_path(args.linked_document_clusters, DEFAULT_LINKED_DOCUMENT_CLUSTERS.name)


def _load_entity_group_tables(input_dir: str | Path, *, prefix: str) -> dict[str, list[dict[str, str]]]:
    base = Path(input_dir).expanduser().resolve()
    mapping_jsonl = base / f"{prefix}_mapping.jsonl"
    review_jsonl = base / f"{prefix}_review_candidates.jsonl"
    summary_jsonl = base / f"{prefix}_summary.jsonl"
    return {
        "mapping": read_entity_table_rows(
            mapping_jsonl,
            record_type=ENTITY_GROUP_MAPPING_BASENAME,
        ),
        "review": read_entity_table_rows(
            review_jsonl,
            record_type=ENTITY_GROUP_REVIEW_CANDIDATES_BASENAME,
            missing_ok=True,
        ),
        "summary": read_entity_table_rows(
            summary_jsonl,
            record_type=ENTITY_GROUP_SUMMARY_BASENAME,
        ),
    }


def _bootstrap_hint(parquet_path: str | Path) -> str:
    return f"jmail build maps --file {Path(parquet_path).expanduser().resolve()}"


def _load_corpus_connection(args: argparse.Namespace) -> CorpusConnection:
    return CorpusConnection(args.file, database_path=getattr(args, "db", None))


def _write_rows_csv(rows: Sequence[SearchResult], output_path: str | Path, include_columns: list[str]) -> Path:
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["row_id", "doc_id", "sent_at", "subject", "sender", "snippet", *include_columns])
        for result in rows:
            writer.writerow(
                [
                    result.row_id,
                    result.doc_id,
                    str(result.sent_at) if result.sent_at else "",
                    result.subject or "",
                    result.sender or "",
                    result.snippet,
                    *[result.extra_columns.get(column, "") for column in include_columns],
                ]
            )
    return output


def _write_json_report(report: dict[str, object], output_path: str | Path | None) -> None:
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if output_path:
        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload, encoding="utf-8")
        print(f"report_json: {output}")
    else:
        print(payload)


def _parity_report_has_failure(value: object) -> bool:
    if isinstance(value, dict):
        if value.get("reference_missing") is True:
            return True
        if "byte_identical" in value and value.get("byte_identical") is not True:
            return True
        return any(_parity_report_has_failure(child) for child in value.values())
    if isinstance(value, list):
        return any(_parity_report_has_failure(child) for child in value)
    return False


def _build_missing_entity_tables(args: argparse.Namespace) -> Path:
    from jmail_utils.repair.entities.group import build_entity_tables, write_entity_tables
    from jmail_utils.repair.entities.resolution import export_resolved_entity_tables, require_overrides_dir

    output_dir = _entity_tables_dir(args)
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Building participant entity tables at %s", output_dir)
    tables = build_entity_tables(args.file)
    write_entity_tables(tables, output_dir, prefix=DEFAULT_ENTITY_GROUP_PREFIX)
    overrides_dir = _overrides_dir_path(args, default_base=output_dir)
    require_overrides_dir(overrides_dir)
    logger.info("Applying participant entity overrides from %s", overrides_dir)
    export_resolved_entity_tables(
        tables,
        output_dir,
        overrides_dir=overrides_dir,
        prefix=DEFAULT_ENTITY_GROUP_PREFIX,
    )
    discover_entity_table_source(output_dir)
    return output_dir


def _existing_entity_tables_for_query(args: argparse.Namespace, *, required: bool) -> Path | None:
    path = _entity_tables_dir(args)
    try:
        discover_entity_table_source(path)
        return path
    except FileNotFoundError as exc:
        error_message = str(exc)
    if required and getattr(args, "build_missing_maps", False):
        print(f"building missing participant entity tables: {path}", file=sys.stderr)
        return _build_missing_entity_tables(args)
    if required:
        raise FileNotFoundError(
            f"{error_message} Build them first with `{_bootstrap_hint(args.file)}` or pass --build-missing-maps."
        )
    return None


def _existing_linked_document_clusters_for_query(args: argparse.Namespace, *, required: bool) -> Path | None:
    path = _linked_document_clusters_path(args)
    if path.exists():
        return path
    if required:
        raise FileNotFoundError(
            f"linked document clusters map not found at {path}. Build it first with `{_bootstrap_hint(args.file)}`."
        )
    return None

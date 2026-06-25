"""Parity-check CLI command handlers.

This module owns ``jmail parity`` subcommands. It consumes generated or
checked-in map artifacts plus a real parquet corpus and writes JSON reports
about byte-for-byte parity. It does not repair artifacts or build maps except
through the comparison routines under ``jmail_utils.parity``.
"""

from __future__ import annotations

import argparse

from jmail_utils.cli.commands.common import (
    _entity_tables_dir,
    _linked_document_clusters_path,
    _overrides_dir_path,
    _parity_report_has_failure,
    _write_json_report,
)


def _cmd_parity_overrides(args: argparse.Namespace) -> int:
    from jmail_utils.parity.overrides import compare_overrides_to_resolved_maps

    report = compare_overrides_to_resolved_maps(
        tables_dir=args.tables_dir,
        overrides_dir=args.overrides_dir,
        reference_dir=args.reference_dir,
        prefix=args.prefix,
        sample_limit=args.sample_limit,
    )
    _write_json_report(report, args.out)
    return 1 if args.fail_on_diff and _parity_report_has_failure(report) else 0


def _cmd_parity_maps(args: argparse.Namespace) -> int:
    from jmail_utils.parity.maps import compare_runtime_maps

    entity_tables = _entity_tables_dir(args)
    overrides_dir = _overrides_dir_path(args, default_base=entity_tables)
    linked_clusters = _linked_document_clusters_path(args)
    report = compare_runtime_maps(
        args.file,
        reference_entity_tables_dir=(entity_tables if entity_tables.exists() else None),
        overrides_dir=(overrides_dir if overrides_dir.exists() else None),
        reference_linked_document_clusters=(linked_clusters if linked_clusters.exists() else None),
    )
    _write_json_report(report, args.out)
    return 1 if args.fail_on_diff and _parity_report_has_failure(report) else 0


def _cmd_parity_search(args: argparse.Namespace) -> int:
    from jmail_utils.parity.search import (
        compare_search_parity_snapshots,
        generate_search_parity_snapshot,
        load_search_parity_snapshot,
        write_search_parity_snapshot,
    )

    snapshot = generate_search_parity_snapshot(
        args.file,
        entity_tables_dir=args.entity_tables,
        linked_document_clusters_path=args.linked_document_clusters,
        database_path=getattr(args, "db", None),
    )
    if args.write_reference:
        output = write_search_parity_snapshot(snapshot, args.reference)
        print(f"search_parity_reference: {output}")
        return 0

    reference = load_search_parity_snapshot(args.reference)
    report = compare_search_parity_snapshots(snapshot, reference)
    _write_json_report(report, args.out)
    return 1 if args.fail_on_diff and _parity_report_has_failure(report) else 0

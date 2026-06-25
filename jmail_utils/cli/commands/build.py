"""Build-family CLI command handlers.

This module owns ``jmail build`` subcommands for participant entity maps,
linked-document cluster maps, and the default runtime map bundle. It consumes
parquet corpora and checked-in override tables, then writes generated
artifacts. It does not own search rendering, parity comparison, or argparse
registration.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from jmail_utils.core.artifacts import DEFAULT_ENTITY_GROUP_PREFIX
from jmail_utils.cli.commands.common import (
    _default_entity_mapping_table,
    _linked_cluster_outdir,
    _linked_cluster_output_path,
    _linked_document_clusters_path,
    _load_entity_group_tables,
    _maps_dir_path,
    _overrides_dir_path,
)


def _cmd_build_participant_entities(args: argparse.Namespace) -> int:
    from jmail_utils.repair.entities.group import build_entity_tables, export_name_review_queues, write_entity_tables
    from jmail_utils.repair.entities.resolution import export_resolved_entity_tables, require_overrides_dir

    tables = build_entity_tables(args.file)
    paths = write_entity_tables(tables, args.outdir, prefix=args.prefix)
    if args.review_queues:
        paths.update(export_name_review_queues(tables, args.outdir, prefix=args.prefix))
    if args.overrides_dir:
        require_overrides_dir(args.overrides_dir)
        paths.update(
            export_resolved_entity_tables(
                tables,
                args.outdir,
                overrides_dir=args.overrides_dir,
                prefix=args.prefix,
            )
        )
    for label, output_path in paths.items():
        print(f"{label}: {output_path}")
    return 0


def _cmd_build_resolved_participant_entities(args: argparse.Namespace) -> int:
    from jmail_utils.repair.entities.resolution import export_resolved_entity_tables, require_overrides_dir

    require_overrides_dir(args.overrides_dir)
    tables = _load_entity_group_tables(args.tables_dir, prefix=args.prefix)
    paths = export_resolved_entity_tables(
        tables,
        args.outdir,
        overrides_dir=args.overrides_dir,
        prefix=args.prefix,
    )
    for label, output_path in paths.items():
        print(f"{label}: {output_path}")
    return 0


def _cmd_build_participant_review_queues(args: argparse.Namespace) -> int:
    from jmail_utils.repair.entities.group import export_name_review_queues

    tables = _load_entity_group_tables(args.tables_dir, prefix=args.prefix)
    paths = export_name_review_queues(tables, args.outdir, prefix=args.prefix)
    for label, output_path in paths.items():
        print(f"{label}: {output_path}")
    return 0


def _cmd_build_linked_document_clusters(args: argparse.Namespace) -> int:
    from jmail_utils.repair.cluster.build import build_linked_document_cluster_artifacts_from_corpus

    outdir = _linked_cluster_outdir(args)
    linked_output = _linked_cluster_output_path(args, outdir)
    mapping_table = Path(args.mapping_table).expanduser().resolve() if args.mapping_table else _default_entity_mapping_table()
    result = build_linked_document_cluster_artifacts_from_corpus(
        args.file,
        outdir=outdir,
        linked_document_clusters_path=linked_output,
        database_path=args.db,
        mapping_table=mapping_table,
        policy=args.policy,
        batch_size=args.batch_size,
        limit_docs=args.limit_docs,
        min_safe_alias_occurrences=args.min_safe_alias_occurrences,
        prepartition_only=args.prepartition_only,
        max_partitions=args.max_partitions,
        min_partition_size=args.min_partition_size,
        no_evidence_export=args.no_evidence_export,
        no_candidate_count=args.no_candidate_count,
        skip_sanitation_rows=args.skip_sanitation_rows,
        fetch_all_singleton_prepartitions=args.fetch_all_singleton_prepartitions,
        skip_risky_singleton_fetches=args.skip_risky_singleton_fetches,
        force_singleton_primary_subject=args.force_singleton_primary_subject,
        cache_dir=args.cache_dir,
        cache_mode=args.cache_mode,
        workers=args.workers,
    )
    for key, value in result.pipeline.paths.as_dict().items():
        print(f"{key}: {value}")
    if result.linked_document_clusters_path is not None:
        print(f"linked_document_clusters_path: {result.linked_document_clusters_path}")
        print(f"linked_document_clusters_rows: {result.linked_document_clusters_row_count}")
    metrics = result.pipeline.metrics
    if not args.prepartition_only:
        print(f"cluster_count: {metrics.get('cluster_count', 0)}")
        print(f"largest_cluster_size: {metrics.get('largest_cluster_size', 0)}")
        print(f"scheduled_doc_count: {metrics.get('scheduled_doc_count', 0)}")
        print(f"sanitized_doc_count: {metrics.get('sanitized_doc_count', 0)}")
    return 0


def _cmd_build_maps(args: argparse.Namespace) -> int:
    from jmail_utils.repair.cluster.build import build_linked_document_cluster_artifacts_from_corpus
    from jmail_utils.repair.entities.group import build_entity_tables, export_name_review_queues, write_entity_tables
    from jmail_utils.repair.entities.resolution import export_resolved_entity_tables, require_overrides_dir

    maps_dir = _maps_dir_path(args)
    maps_dir.mkdir(parents=True, exist_ok=True)
    linked_output = _linked_document_clusters_path(args)

    tables = build_entity_tables(args.file)
    entity_paths = write_entity_tables(tables, maps_dir, prefix=args.prefix)
    entity_paths.update(export_name_review_queues(tables, maps_dir, prefix=args.prefix))

    overrides_dir = _overrides_dir_path(args, default_base=maps_dir)
    require_overrides_dir(overrides_dir)
    resolved_paths = export_resolved_entity_tables(
        tables,
        maps_dir,
        overrides_dir=overrides_dir,
        prefix=args.prefix,
    )
    entity_paths.update(resolved_paths)
    mapping_table = resolved_paths["resolved_mapping"]

    cluster_result = build_linked_document_cluster_artifacts_from_corpus(
        args.file,
        outdir=linked_output.parent,
        linked_document_clusters_path=linked_output,
        mapping_table=mapping_table,
        batch_size=args.cluster_batch_size or 5000,
        no_evidence_export=True,
        no_candidate_count=True,
        skip_risky_singleton_fetches=True,
        force_singleton_primary_subject=("your order is on its way",),
    )

    for label, output_path in entity_paths.items():
        print(f"{label}: {output_path}")
    if cluster_result.linked_document_clusters_path is not None:
        print(f"linked_document_clusters_path: {cluster_result.linked_document_clusters_path}")
        print(f"linked_document_clusters_rows: {cluster_result.linked_document_clusters_row_count}")
    print(f"cluster_assignments_jsonl: {cluster_result.pipeline.paths.cluster_assignments_jsonl}")
    return 0

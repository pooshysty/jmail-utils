"""Argparse source of truth for the Jmail CLI.

This module owns subcommand registration, option definitions, defaults, and callback wiring. It consumes command handlers from cli.commands and artifact defaults. It does not perform command side effects or duplicate command documentation."""

from __future__ import annotations

import argparse

from jmail_utils.cli.commands import (
    DEFAULT_ENTITY_GROUP_PREFIX,
    DEFAULT_ENTITY_OVERRIDES_DIR,
    DEFAULT_LINKED_DOCUMENT_CLUSTERS,
    DEFAULT_MAPS_DIR,
    DEFAULT_PARQUET,
    DEFAULT_REVIEW_DECISIONS_PATH,
    DEFAULT_SEARCH_PARITY_FIXTURE,
    DEFAULT_SEARCH_PARITY_LINKED_DOCUMENT_CLUSTERS,
    DEFAULT_SEARCH_PARITY_MAPS_DIR,
    DEFAULT_SEARCH_PARITY_REFERENCE,
    LOG_LEVELS,
    _add_corpus_argument,
    _cmd_audit_blocking,
    _cmd_audit_cluster_review_queue,
    _cmd_audit_entity_emails,
    _cmd_audit_nested_messages,
    _cmd_audit_source_summary,
    _cmd_audit_split_review_queue,
    _cmd_build_linked_document_clusters,
    _cmd_build_maps,
    _cmd_build_participant_entities,
    _cmd_build_participant_review_queues,
    _cmd_build_resolved_participant_entities,
    _cmd_document,
    _cmd_parity_maps,
    _cmd_parity_overrides,
    _cmd_parity_search,
    _cmd_review_build_queue,
    _cmd_review_decide,
    _cmd_review_serve,
    _cmd_review_serve_entities,
    _cmd_review_summary,
    _cmd_resolve_contact,
    _cmd_schema,
    _cmd_search,
)

PIPELINE_POLICY_NAMES = ("global_dedupe", "global_dedupe_with_attach", "scoped_thread")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jmail", description="Browse, audit, and repair Jmail parquet corpora")
    parser.add_argument("--log-level", default="WARNING", choices=LOG_LEVELS)
    subparsers = parser.add_subparsers(dest="command", required=True)

    schema_parser = subparsers.add_parser("schema", help="Inspect the parquet schema")
    _add_corpus_argument(schema_parser)
    schema_parser.set_defaults(func=_cmd_schema)

    search_parser = subparsers.add_parser("search", help="Search the parquet corpus")
    _add_corpus_argument(search_parser, include_db=True)
    search_parser.add_argument(
        "--entity-tables",
        default=str(DEFAULT_MAPS_DIR),
        help="Directory containing participant entity tables (resolved preferred, baseline allowed)",
    )
    search_parser.add_argument(
        "--linked-document-clusters",
        default=str(DEFAULT_LINKED_DOCUMENT_CLUSTERS),
        help="Path to linked_document_clusters runtime map",
    )
    search_parser.add_argument(
        "--max-contact-terms-per-match",
        type=int,
        default=24,
        help="Cap the number of alias terms expanded per matched contact scope",
    )
    search_parser.add_argument("--start", default=None, help="Inclusive start datetime/date")
    search_parser.add_argument("--end", default=None, help="Exclusive end datetime/date")
    search_parser.add_argument("--any", dest="any_terms", nargs="*", default=[], help="Match if any term occurs")
    search_parser.add_argument("--all", dest="all_terms", nargs="*", default=[], help="Match only if all terms occur")
    search_parser.add_argument(
        "--contact",
        nargs="*",
        default=[],
        help="Resolve contact/person names through participant entity tables and match exact normalized participant values",
    )
    search_parser.add_argument(
        "--participant",
        nargs="*",
        default=[],
        help="Match exact normalized participant values parsed from sender / to / cc / bcc",
    )
    search_parser.add_argument(
        "--search-in",
        nargs="*",
        default=["all"],
        help="Fields to search: all, subject, sender, to, cc, bcc, participants, body",
    )
    search_parser.add_argument("--case-sensitive", action="store_true", help="Use case-sensitive text matching")
    search_parser.add_argument("--limit", type=int, default=200, help="Maximum rows to return")
    search_parser.add_argument("--order", choices=["asc", "desc"], default="asc", help="Sort by parsed sent time")
    search_parser.add_argument("--include-columns", nargs="*", default=[], help="Additional columns to include in row output/export")
    search_parser.add_argument("--export-csv", default=None, help="Write row matches to a CSV file")
    search_parser.add_argument("--dump", default=None, help="Write matching documents to a single text file")
    search_parser.add_argument(
        "--include-linked-clusters",
        action="store_true",
        help="When dumping, include full bodies of all linked documents in the linked cluster",
    )
    search_parser.add_argument("--no-document-metadata", action="store_true")
    search_parser.add_argument("--no-message-metadata", action="store_true")
    search_parser.set_defaults(func=_cmd_search)

    document_parser = subparsers.add_parser("document", help="Render a single document by doc_id")
    _add_corpus_argument(document_parser, include_db=True)
    document_parser.add_argument("doc_id", help="Document id to render")
    document_parser.add_argument("--no-document-metadata", action="store_true")
    document_parser.add_argument("--no-message-metadata", action="store_true")
    document_parser.set_defaults(func=_cmd_document)

    contacts_parser = subparsers.add_parser("contacts", help="Contact lookup helpers")
    contacts_subparsers = contacts_parser.add_subparsers(dest="contacts_command", required=True)
    resolve_parser = contacts_subparsers.add_parser("resolve", help="Resolve contact queries through participant entity tables")
    resolve_parser.add_argument(
        "--entity-tables",
        default=str(DEFAULT_MAPS_DIR),
        help="Directory containing participant entity tables (resolved preferred, baseline allowed)",
    )
    resolve_parser.add_argument("--file", default=str(DEFAULT_PARQUET), help="Path to the parquet corpus, used for bootstrap")
    resolve_parser.add_argument("--build-missing-maps", action="store_true", help="Build missing participant entity tables automatically")
    resolve_parser.add_argument("--contact", nargs="+", required=True)
    resolve_parser.set_defaults(func=_cmd_resolve_contact)

    parity_parser = subparsers.add_parser("parity", help="Run reproducibility and drift snapshots")
    parity_subparsers = parity_parser.add_subparsers(dest="parity_command", required=True)

    parity_overrides_parser = parity_subparsers.add_parser(
        "overrides",
        help="Verify that baseline entity tables plus overrides reproduce resolved entity tables",
    )
    parity_overrides_parser.add_argument("--tables-dir", default=str(DEFAULT_MAPS_DIR), help="Directory containing baseline and resolved entity tables")
    parity_overrides_parser.add_argument("--overrides-dir", default=str(DEFAULT_ENTITY_OVERRIDES_DIR), help="Directory containing reviewed participant override JSONL")
    parity_overrides_parser.add_argument("--reference-dir", default=None, help="Directory containing reference resolved entity tables; defaults to --tables-dir")
    parity_overrides_parser.add_argument("--prefix", default=DEFAULT_ENTITY_GROUP_PREFIX)
    parity_overrides_parser.add_argument("--sample-limit", type=int, default=10, help="Maximum sample values in diagnostic arrays")
    parity_overrides_parser.add_argument("--out", default=None, help="Optional JSON output path")
    parity_overrides_parser.add_argument("--fail-on-diff", action="store_true", help="Exit nonzero when referenced entity tables differ")
    parity_overrides_parser.set_defaults(func=_cmd_parity_overrides)

    parity_maps_parser = parity_subparsers.add_parser(
        "maps",
        help="Rebuild runtime maps from parquet and compare them to reference artifacts",
    )
    _add_corpus_argument(parity_maps_parser)
    parity_maps_parser.add_argument("--entity-tables", default=str(DEFAULT_MAPS_DIR), help="Directory containing reference participant entity tables")
    parity_maps_parser.add_argument("--overrides-dir", default=None, help="Override directory; defaults to review/overrides when present, then ENTITY_TABLES/overrides")
    parity_maps_parser.add_argument("--linked-document-clusters", default=str(DEFAULT_LINKED_DOCUMENT_CLUSTERS), help="Reference linked_document_clusters runtime map")
    parity_maps_parser.add_argument("--out", default=None, help="Optional JSON output path")
    parity_maps_parser.add_argument("--fail-on-diff", action="store_true", help="Exit nonzero when rebuilt runtime maps differ")
    parity_maps_parser.set_defaults(func=_cmd_parity_maps)

    parity_search_parser = parity_subparsers.add_parser(
        "search",
        help="Compare representative search outputs against a reference snapshot",
    )
    parity_search_parser.add_argument("--file", default=str(DEFAULT_SEARCH_PARITY_FIXTURE), help="Path to the search parity parquet fixture")
    parity_search_parser.add_argument("--db", default=None, help="Optional DuckDB database path for cached repeated queries")
    parity_search_parser.add_argument(
        "--entity-tables",
        default=str(DEFAULT_SEARCH_PARITY_MAPS_DIR),
        help="Directory containing participant entity tables for search parity",
    )
    parity_search_parser.add_argument(
        "--linked-document-clusters",
        default=str(DEFAULT_SEARCH_PARITY_LINKED_DOCUMENT_CLUSTERS),
        help="Path to linked_document_clusters runtime map for search parity",
    )
    parity_search_parser.add_argument(
        "--reference",
        default=str(DEFAULT_SEARCH_PARITY_REFERENCE),
        help="Search parity JSON reference snapshot",
    )
    parity_search_parser.add_argument("--out", default=None, help="Optional JSON report output path")
    parity_search_parser.add_argument("--write-reference", action="store_true", help="Write a new search parity reference snapshot")
    parity_search_parser.add_argument("--fail-on-diff", action="store_true", help="Exit nonzero when search output differs from the reference")
    parity_search_parser.set_defaults(func=_cmd_parity_search)

    build_parser = subparsers.add_parser("build", help="Build derived repo artifacts")
    build_subparsers = build_parser.add_subparsers(dest="build_command", required=True)

    participant_entities_parser = build_subparsers.add_parser(
        "participant-entities",
        help="Build participant entity tables from a parquet corpus",
    )
    _add_corpus_argument(participant_entities_parser)
    participant_entities_parser.add_argument("--outdir", default=str(DEFAULT_MAPS_DIR), help="Output directory for participant entity artifacts")
    participant_entities_parser.add_argument("--prefix", default=DEFAULT_ENTITY_GROUP_PREFIX, help="Filename prefix for mapping/review/summary artifacts")
    participant_entities_parser.add_argument(
        "--overrides-dir",
        default=None,
        help="Optional overrides directory; when provided, also emit resolved entity tables",
    )
    participant_entities_parser.add_argument(
        "--review-queues",
        action="store_true",
        help="Also emit anchor/review queue artifacts from the generated tables",
    )
    participant_entities_parser.set_defaults(func=_cmd_build_participant_entities)

    resolve_participant_entities_parser = build_subparsers.add_parser(
        "resolve-participant-entities",
        help="Resolve existing participant entity tables with analyst overrides",
    )
    resolve_participant_entities_parser.add_argument("--tables-dir", default=str(DEFAULT_MAPS_DIR), help="Directory containing baseline entity-group artifacts")
    resolve_participant_entities_parser.add_argument("--outdir", default=str(DEFAULT_MAPS_DIR), help="Output directory for resolved entity artifacts")
    resolve_participant_entities_parser.add_argument("--prefix", default=DEFAULT_ENTITY_GROUP_PREFIX, help="Filename prefix for mapping/review/summary artifacts")
    resolve_participant_entities_parser.add_argument(
        "--overrides-dir",
        default=str(DEFAULT_ENTITY_OVERRIDES_DIR),
        help="Directory containing reviewed participant override JSONL",
    )
    resolve_participant_entities_parser.set_defaults(func=_cmd_build_resolved_participant_entities)

    participant_review_parser = build_subparsers.add_parser(
        "participant-review-queues",
        help="Generate anchor/review queue artifacts from existing participant entity tables",
    )
    participant_review_parser.add_argument("--tables-dir", default=str(DEFAULT_MAPS_DIR), help="Directory containing baseline entity-group artifacts")
    participant_review_parser.add_argument("--outdir", default=str(DEFAULT_MAPS_DIR), help="Output directory for review queue artifacts")
    participant_review_parser.add_argument("--prefix", default=DEFAULT_ENTITY_GROUP_PREFIX, help="Filename prefix for mapping/review/summary artifacts")
    participant_review_parser.set_defaults(func=_cmd_build_participant_review_queues)

    linked_clusters_parser = build_subparsers.add_parser(
        "linked-document-clusters",
        help="Build linked-cluster artifacts and linked_document_clusters runtime map from a parquet corpus",
    )
    _add_corpus_argument(linked_clusters_parser, include_db=True)
    linked_clusters_parser.add_argument("--mapping-table", default=None, help="Optional entity-group mapping table for safe alias loading")
    linked_clusters_parser.add_argument("--policy", default="scoped_thread", choices=sorted(PIPELINE_POLICY_NAMES), help="Cluster policy")
    linked_clusters_parser.add_argument("--batch-size", type=int, default=5000, help="Maximum number of documents to fetch per streamed batch")
    linked_clusters_parser.add_argument("--limit-docs", type=int, default=None, help="Optional cap on distinct doc_ids for smoke tests")
    linked_clusters_parser.add_argument("--min-safe-alias-occurrences", type=int, default=2, help="Minimum aggregated support for safe aliases")
    linked_clusters_parser.add_argument("--prepartition-only", action="store_true", help="Only compute prepartition artifacts; do not fetch/cluster documents")
    linked_clusters_parser.add_argument("--max-partitions", type=int, default=None, help="Process only the largest N partitions")
    linked_clusters_parser.add_argument("--min-partition-size", type=int, default=1, help="Process only partitions with size >= N")
    linked_clusters_parser.add_argument("--no-evidence-export", action="store_true", help="Skip related evidence artifacts for speed")
    linked_clusters_parser.add_argument("--no-candidate-count", action="store_true", help="Deprecated no-op; candidate pairs are counted during membership comparison")
    linked_clusters_parser.add_argument("--skip-sanitation-rows", action="store_true", help="Do not emit sanitation decision artifacts")
    linked_clusters_parser.add_argument("--fetch-all-singleton-prepartitions", action="store_true", help="Fetch/sanitize every singleton prepartition")
    linked_clusters_parser.add_argument("--skip-risky-singleton-fetches", action="store_true", help="Direct-finalize risky singleton prepartitions without fetch")
    linked_clusters_parser.add_argument("--force-singleton-primary-subject", action="append", default=[], help="Normalized primary subject(s) to emit as singleton clusters without fetch. May be repeated.")
    linked_clusters_parser.add_argument("--cache-dir", default=None, help="Optional cluster runtime cache directory; defaults to state/cluster_cache when cache mode is enabled")
    linked_clusters_parser.add_argument("--cache-mode", default="off", choices=("off", "read", "write", "read-write"), help="Cluster runtime cache mode")
    linked_clusters_parser.add_argument("--workers", type=int, default=1, help="Number of deterministic cluster runtime workers")
    linked_clusters_parser.add_argument("--outdir", default=None, help="Optional directory for audit artifacts; defaults to the linked runtime-map parent")
    linked_clusters_parser.add_argument("--out", default=str(DEFAULT_LINKED_DOCUMENT_CLUSTERS), help="linked_document_clusters runtime-map output path or directory")
    linked_clusters_parser.set_defaults(func=_cmd_build_linked_document_clusters)

    maps_parser = build_subparsers.add_parser("maps", help="Build the default runtime entity tables and linked-document cluster map")
    _add_corpus_argument(maps_parser)
    maps_parser.add_argument("--cluster-batch-size", type=int, default=None)
    maps_parser.add_argument("--maps-dir", default=str(DEFAULT_MAPS_DIR))
    maps_parser.add_argument("--prefix", default=DEFAULT_ENTITY_GROUP_PREFIX)
    maps_parser.add_argument(
        "--overrides-dir",
        default=None,
        help="Optional overrides directory; defaults to review/overrides for repo maps, then MAPS_DIR/overrides",
    )
    maps_parser.add_argument("--linked-document-clusters", default=str(DEFAULT_LINKED_DOCUMENT_CLUSTERS))
    maps_parser.set_defaults(func=_cmd_build_maps)

    audit_parser = subparsers.add_parser("audit", help="Audit helpers")
    audit_subparsers = audit_parser.add_subparsers(dest="audit_command", required=True)
    blocking_parser = audit_subparsers.add_parser("blocking-stats", help="Estimate blocking pressure for clustering")
    _add_corpus_argument(blocking_parser, include_db=True)
    blocking_parser.add_argument("--out", default=None)
    blocking_parser.set_defaults(func=_cmd_audit_blocking)

    source_summary_parser = audit_subparsers.add_parser(
        "source-summary",
        help="Summarize provenance families and emit bounded review-sampling strata",
    )
    _add_corpus_argument(source_summary_parser, include_db=True)
    source_summary_parser.add_argument("--out", default=None, help="Optional JSON output path")
    source_summary_parser.add_argument("--samples-out", default=None, help="Optional CSV output path for review sample rows")
    source_summary_parser.add_argument(
        "--sample-size",
        type=int,
        default=5,
        help="Maximum docs per source and sample kind",
    )
    source_summary_parser.set_defaults(func=_cmd_audit_source_summary)

    entity_emails_parser = audit_subparsers.add_parser(
        "entity-emails",
        help="Audit placeholder and suspicious email terms in entity maps and contact search scopes",
    )
    entity_emails_parser.add_argument("--entity-tables", default=str(DEFAULT_MAPS_DIR), help="Directory containing entity map artifacts")
    entity_emails_parser.add_argument("--out", default=None, help="Optional JSON output path")
    entity_emails_parser.add_argument("--rows-out", default=None, help="Optional CSV output path for flagged email rows")
    entity_emails_parser.add_argument(
        "--suspicious-email-terms",
        default=None,
        help="JSONL of analyst-flagged suspicious email terms; defaults to review/overrides for repo maps",
    )
    entity_emails_parser.add_argument(
        "--placeholder-domain",
        action="append",
        default=["example.com", "example.org", "example.net", "example.invalid"],
        help="Placeholder domain to flag; may be repeated",
    )
    entity_emails_parser.add_argument(
        "--suspicious-email",
        action="append",
        default=[],
        help="Additional suspicious email to flag for this run; may be repeated",
    )
    entity_emails_parser.set_defaults(func=_cmd_audit_entity_emails)

    nested_parser = audit_subparsers.add_parser("nested-messages", help="Audit likely missing nested/forwarded/quoted message splits")
    _add_corpus_argument(nested_parser, include_db=True)
    nested_parser.add_argument("--out", default=None, help="CSV output path")
    nested_parser.add_argument("--jsonl", default=None, help="Optional JSONL output path")
    nested_parser.add_argument("--examples-out", default=None, help="Optional Markdown sanity examples output path")
    nested_parser.add_argument("--examples-per-bucket", type=int, default=5, help="Number of examples to keep for each sanity bucket")
    nested_parser.add_argument("--examples-per-source", type=int, default=3, help="Number of examples to keep per source family within each sanity bucket")
    nested_parser.add_argument("--cluster-map", default=None, help="Optional linked_document_clusters runtime map for same-cluster split evidence")
    nested_parser.add_argument("--cluster-max-docs", type=int, default=250, help="Maximum linked documents to compare per source document; use a negative value to disable the cap")
    nested_parser.add_argument("--batch-size", type=int, default=5000, help="Number of documents to fetch per batch")
    nested_parser.add_argument("--min-severity", choices=["low", "medium", "high"], default="medium")
    nested_parser.add_argument("--include-low", action="store_true", help="Include low-severity candidates regardless of --min-severity")
    nested_parser.add_argument("--limit", type=int, default=None, help="Optional cap on documents scanned")
    nested_parser.add_argument("--limit-per-source", type=int, default=None, help="Optional cap per provenance source key; avoids sorted-doc samples dominated by one source")
    nested_parser.add_argument("--source-key", action="append", default=[], help="Limit scan to a provenance source key; may be repeated")
    nested_parser.add_argument("--doc-id", action="append", default=[], help="Specific doc_id to scan; may be repeated")
    nested_parser.add_argument("--snippet-lines", type=int, default=4, help="Lines of context before/after each candidate")
    nested_parser.set_defaults(func=_cmd_audit_nested_messages)

    split_review_parser = audit_subparsers.add_parser(
        "split-review-queue",
        help="Build a bounded yes/no review queue from a nested-message audit CSV",
    )
    split_review_parser.add_argument("--audit-csv", required=True, help="CSV produced by jmail audit nested-messages")
    split_review_parser.add_argument("--out", required=True, help="Output CSV path for reviewer labels")
    split_review_parser.add_argument("--limit", type=int, default=200, help="Maximum review rows to emit")
    split_review_parser.add_argument("--per-bucket", type=int, default=5, help="Maximum rows per source/severity/review-bucket stratum")
    split_review_parser.add_argument("--min-severity", choices=["low", "medium", "high"], default="medium")
    split_review_parser.set_defaults(func=_cmd_audit_split_review_queue)

    cluster_review_parser = audit_subparsers.add_parser(
        "cluster-review-queue",
        help="Build a bounded yes/no review queue from linked-cluster artifacts",
    )
    _add_corpus_argument(cluster_review_parser, include_db=True)
    cluster_review_parser.add_argument(
        "--cluster-output-dir",
        default=str(DEFAULT_MAPS_DIR),
        help="Directory containing cluster assignment artifacts and optional largest-cluster summaries",
    )
    cluster_review_parser.add_argument("--out", required=True, help="Output CSV path for reviewer labels")
    cluster_review_parser.add_argument("--limit", type=int, default=50, help="Maximum clusters to emit")
    cluster_review_parser.add_argument("--min-cluster-size", type=int, default=2, help="Minimum linked-cluster size to review")
    cluster_review_parser.add_argument("--members-per-cluster", type=int, default=5, help="Maximum member previews per cluster row")
    cluster_review_parser.add_argument("--search-text", default="", help="Optional cluster/doc/subject/sender text filter")
    cluster_review_parser.set_defaults(func=_cmd_audit_cluster_review_queue)

    review_parser = subparsers.add_parser("review", help="Build and serve lightweight manual review queues")
    review_subparsers = review_parser.add_subparsers(dest="review_command", required=True)

    review_build_parser = review_subparsers.add_parser(
        "build-queue",
        help="Build a mixed JSONL review queue from split and duplicate-cluster evidence",
    )
    _add_corpus_argument(review_build_parser, include_db=True)
    review_build_parser.add_argument("--out", required=True, help="Output JSONL review queue")
    review_build_parser.add_argument("--preview-tsv", default=None, help="Optional small TSV index for quick scanning")
    review_build_parser.add_argument(
        "--source-pdf-map",
        default="review/sources/reocr_pdf_sources.jsonl",
        help="Reviewed DOJ source-PDF map used to add source links when available",
    )
    review_build_parser.add_argument("--limit", type=int, default=None, help="Optional total review cases after source/task stratification")
    review_build_parser.add_argument("--skip-split", action="store_true", help="Do not include split-boundary candidates")
    review_build_parser.add_argument("--skip-clusters", action="store_true", help="Do not include probable duplicate-cluster candidates")
    review_build_parser.add_argument("--source-key", action="append", default=[], help="Limit split scan to a provenance source key; may be repeated")
    review_build_parser.add_argument("--cluster-output-dir", default=str(DEFAULT_MAPS_DIR), help="Directory containing cluster assignment artifacts")
    review_build_parser.add_argument("--cluster-map", default=str(DEFAULT_LINKED_DOCUMENT_CLUSTERS), help="linked_document_clusters map for split evidence")
    review_build_parser.add_argument("--split-limit", type=int, default=None, help="Optional maximum split cases before final stratification")
    review_build_parser.add_argument(
        "--split-per-bucket",
        type=int,
        default=None,
        help="Optional maximum split rows per source/severity/bucket stratum",
    )
    review_build_parser.add_argument("--split-min-severity", choices=["low", "medium", "high"], default="medium")
    review_build_parser.add_argument("--split-scan-limit-docs", type=int, default=None, help="Optional cap on total docs scanned for split evidence")
    review_build_parser.add_argument(
        "--split-scan-limit-per-source",
        type=int,
        default=500,
        help="Optional cap per provenance source for split scanning; use a negative value to scan all",
    )
    review_build_parser.add_argument("--cluster-limit", type=int, default=None, help="Optional maximum cluster cases before final stratification")
    review_build_parser.add_argument("--cluster-min-size", type=int, default=2, help="Minimum linked-cluster size to review")
    review_build_parser.add_argument("--cluster-members-per-case", type=int, default=5, help="Maximum cluster members shown in each case")
    review_build_parser.add_argument("--cluster-search-text", default="", help="Optional cluster/doc/subject/sender filter")
    review_build_parser.add_argument("--batch-size", type=int, default=5000, help="Document fetch batch size for split scanning")
    review_build_parser.add_argument("--max-body-chars", type=int, default=4000, help="Maximum parquet body preview chars per message")
    review_build_parser.set_defaults(func=_cmd_review_build_queue)

    review_serve_parser = review_subparsers.add_parser("serve", help="Serve local browser UIs for review workflows")
    review_serve_subparsers = review_serve_parser.add_subparsers(dest="review_serve_command", required=True)

    review_serve_documents_parser = review_serve_subparsers.add_parser("documents", help="Serve the document split/cluster review UI")
    review_serve_documents_parser.add_argument("--queue", required=True, help="JSONL queue produced by jmail review build-queue")
    review_serve_documents_parser.add_argument(
        "--decisions",
        default=str(DEFAULT_REVIEW_DECISIONS_PATH),
        help="Append-only JSONL decision path",
    )
    review_serve_documents_parser.add_argument("--host", default="127.0.0.1")
    review_serve_documents_parser.add_argument("--port", type=int, default=8765)
    review_serve_documents_parser.set_defaults(func=_cmd_review_serve)

    review_entities_parser = review_serve_subparsers.add_parser("entities", help="Serve a read-only placeholder UI for participant entity review")
    review_entities_parser.add_argument("--maps-dir", default=str(DEFAULT_MAPS_DIR), help="Directory containing generated entity map queues")
    review_entities_parser.add_argument("--overrides-dir", default=str(DEFAULT_ENTITY_OVERRIDES_DIR), help="Directory containing reviewed entity overrides")
    review_entities_parser.add_argument("--host", default="127.0.0.1")
    review_entities_parser.add_argument("--port", type=int, default=8766)
    review_entities_parser.set_defaults(func=_cmd_review_serve_entities)

    review_decide_parser = review_subparsers.add_parser("decide", help="Append one review decision without opening the browser UI")
    review_decide_parser.add_argument("--queue", required=True, help="JSONL queue produced by jmail review build-queue")
    review_decide_parser.add_argument(
        "--decisions",
        default=str(DEFAULT_REVIEW_DECISIONS_PATH),
        help="Append-only JSONL decision path",
    )
    review_decide_parser.add_argument("--case-id", required=True)
    review_decide_parser.add_argument("--decision", required=True)
    review_decide_parser.add_argument("--selected-proposal-id", default="")
    review_decide_parser.add_argument("--reviewer", default="")
    review_decide_parser.add_argument("--note", default="")
    review_decide_parser.add_argument(
        "--documents-are-identical-email-sets",
        action="store_true",
        help="For duplicate-cluster cases, mark that every document contains the same email set",
    )
    review_decide_parser.add_argument("--recommend-reocr", action="store_true")
    review_decide_parser.set_defaults(func=_cmd_review_decide)

    review_summary_parser = review_subparsers.add_parser("summary", help="Summarize queue and reviewed decision coverage")
    review_summary_parser.add_argument("--queue", required=True, help="JSONL queue produced by jmail review build-queue")
    review_summary_parser.add_argument(
        "--decisions",
        default=str(DEFAULT_REVIEW_DECISIONS_PATH),
        help="Append-only JSONL decision path",
    )
    review_summary_parser.set_defaults(func=_cmd_review_summary)

    return parser

"""Audit-family CLI command handlers.

This module owns ``jmail audit`` subcommands for blocking pressure and split
boundary evidence. It consumes a parquet-backed corpus and writes
optional diagnostics. It does not mutate canonical bodies or generated runtime
maps.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from jmail_utils.corpus.blocking import estimate_candidate_pair_budget
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.source_summary import review_sample_rows, summarize_sources
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.cli.commands.common import _load_corpus_connection
from jmail_utils.repair.cluster.audit import write_cluster_review_queue
from jmail_utils.repair.audit.split import write_split_review_queue
from jmail_utils.search.contacts.email_audit import ENTITY_EMAIL_AUDIT_CSV_FIELDS, audit_entity_email_terms


def _cmd_audit_blocking(args: argparse.Namespace) -> int:
    connection = _load_corpus_connection(args)
    try:
        stats = estimate_candidate_pair_budget(CorpusSummaries(connection))
        payload = {name: value.to_dict() for name, value in stats.items()}
        if args.out:
            output = Path(args.out).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"blocking_stats: {output}")
            return 0
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    finally:
        connection.close()


def _cmd_audit_source_summary(args: argparse.Namespace) -> int:
    connection = _load_corpus_connection(args)
    try:
        summaries = summarize_sources(connection)
        samples = review_sample_rows(connection, sample_size=args.sample_size)
    finally:
        connection.close()

    payload = {
        "schema_version": 1,
        "source_count": len(summaries),
        "sample_size_per_source_and_kind": max(int(args.sample_size), 0),
        "sample_kinds": ["source_first", "multi_row", "largest_doc"],
        "sources": [row.to_dict() for row in summaries],
        "review_samples": [row.to_dict() for row in samples],
        "review_loop": {
            "purpose": "enumerate corpus strata before creating small source-backed review batches",
            "labels_to_capture": ["yes", "no", "uncertain"],
            "note": "Use these samples to seed bounded review queues; do not treat them as labels or repaired outcomes.",
        },
    }

    status_stream = sys.stdout if args.out else sys.stderr

    if args.out:
        output = Path(args.out).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"source_summary_json: {output}", file=status_stream)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.samples_out:
        samples_output = Path(args.samples_out).expanduser().resolve()
        samples_output.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "source_key",
            "source_label",
            "source_family",
            "sample_kind",
            "doc_id",
            "message_count",
            "row_source_keys",
            "sample_subject",
            "sample_sender",
            "jmail_url",
        ]
        with samples_output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(row.to_dict() for row in samples)
        print(f"source_review_samples_csv: {samples_output}", file=status_stream)

    print(f"source_summary_source_count: {len(summaries)}", file=status_stream)
    print(f"source_review_sample_rows: {len(samples)}", file=status_stream)
    return 0


def _cmd_audit_entity_emails(args: argparse.Namespace) -> int:
    payload = audit_entity_email_terms(
        args.entity_tables,
        placeholder_domains=args.placeholder_domain,
        suspicious_emails=args.suspicious_email,
        suspicious_email_terms=args.suspicious_email_terms,
    )
    rows = list(payload["rows"])
    status_stream = sys.stdout if args.out else sys.stderr

    if args.out:
        output = Path(args.out).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"entity_email_audit_json: {output}", file=status_stream)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.rows_out:
        rows_output = Path(args.rows_out).expanduser().resolve()
        rows_output.parent.mkdir(parents=True, exist_ok=True)
        with rows_output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(ENTITY_EMAIL_AUDIT_CSV_FIELDS))
            writer.writeheader()
            writer.writerows(rows)
        print(f"entity_email_audit_rows_csv: {rows_output}", file=status_stream)

    print(f"entity_email_audit_rows: {payload['row_count']}", file=status_stream)
    print(f"entity_email_audit_distinct_emails: {payload['distinct_email_count']}", file=status_stream)
    return 0


def _cmd_audit_nested_messages(args: argparse.Namespace) -> int:
    from jmail_utils.repair.audit.split import write_nested_message_audit

    min_severity = "low" if args.include_low else args.min_severity
    connection = _load_corpus_connection(args)
    try:
        cluster_max_docs = None if getattr(args, "cluster_max_docs", 250) is not None and args.cluster_max_docs < 0 else args.cluster_max_docs
        result = write_nested_message_audit(
            CorpusDocuments(connection),
            CorpusSummaries(connection),
            csv_path=args.out,
            jsonl_path=args.jsonl,
            examples_path=getattr(args, "examples_out", None),
            examples_per_bucket=getattr(args, "examples_per_bucket", 5),
            examples_per_source=getattr(args, "examples_per_source", 3),
            doc_ids=tuple(args.doc_id or ()),
            source_keys=tuple(args.source_key or ()),
            limit_per_source=getattr(args, "limit_per_source", None),
            batch_size=args.batch_size,
            min_severity=min_severity,
            limit_docs=args.limit,
            snippet_lines=args.snippet_lines,
            cluster_map_path=getattr(args, "cluster_map", None),
            cluster_max_docs=cluster_max_docs,
        )
    finally:
        connection.close()

    if result.csv_path is not None:
        print(f"nested_message_candidates_csv: {result.csv_path}")
    if result.jsonl_path is not None:
        print(f"nested_message_candidates_jsonl: {result.jsonl_path}")
    if result.examples_path is not None:
        print(f"nested_message_examples_markdown: {result.examples_path}")
    print(f"nested_message_candidates_rows: {result.row_count}")
    print(f"nested_message_scanned_documents: {result.scanned_document_count}")
    return 0


def _cmd_audit_split_review_queue(args: argparse.Namespace) -> int:
    output = write_split_review_queue(
        args.audit_csv,
        args.out,
        limit=args.limit,
        per_bucket=args.per_bucket,
        min_severity=args.min_severity,
    )
    print(f"split_review_queue_csv: {output}")
    return 0


def _cmd_audit_cluster_review_queue(args: argparse.Namespace) -> int:
    output = write_cluster_review_queue(
        cluster_output_dir=args.cluster_output_dir,
        corpus_path=args.file,
        database_path=args.db,
        out=args.out,
        limit=args.limit,
        min_cluster_size=args.min_cluster_size,
        members_per_cluster=args.members_per_cluster,
        search_text=args.search_text,
    )
    print(f"cluster_review_queue_csv: {output}")
    return 0

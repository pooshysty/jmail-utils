"""Review-engine CLI command handlers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jmail_utils.core.artifacts import string_value
from jmail_utils.review.engine.queue import (
    DEFAULT_REVIEW_DECISIONS_PATH,
    REVIEW_DECIDE_TOOL_NAME,
    append_review_decision,
    build_review_cases,
    cases_to_tsv_preview,
    latest_review_decisions_by_case,
    load_review_cases,
    queue_summary,
    review_decision_record,
    write_review_cases,
)
from jmail_utils.review.engine.entity_server import run_entity_review_server
from jmail_utils.review.engine.server import run_review_server


def _cmd_review_build_queue(args: argparse.Namespace) -> int:
    split_scan_limit_per_source = (
        None
        if args.split_scan_limit_per_source is not None and args.split_scan_limit_per_source < 0
        else args.split_scan_limit_per_source
    )
    cases = build_review_cases(
        corpus_path=args.file,
        database_path=args.db,
        source_pdf_map=args.source_pdf_map,
        include_split=not args.skip_split,
        include_clusters=not args.skip_clusters,
        total_limit=args.limit,
        cluster_output_dir=args.cluster_output_dir,
        cluster_map_path=args.cluster_map,
        split_limit=args.split_limit,
        split_per_bucket=args.split_per_bucket,
        split_min_severity=args.split_min_severity,
        split_scan_limit_docs=args.split_scan_limit_docs,
        split_scan_limit_per_source=split_scan_limit_per_source,
        split_source_keys=tuple(args.source_key or ()),
        cluster_limit=args.cluster_limit,
        cluster_min_size=args.cluster_min_size,
        cluster_members_per_case=args.cluster_members_per_case,
        cluster_search_text=args.cluster_search_text,
        batch_size=args.batch_size,
        max_body_chars=args.max_body_chars,
    )
    output = write_review_cases(args.out, cases)
    summary = queue_summary(cases)
    print(f"review_queue_jsonl: {output}")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    if args.preview_tsv:
        preview_output = Path(args.preview_tsv).expanduser().resolve()
        preview_output.parent.mkdir(parents=True, exist_ok=True)
        preview_output.write_text(cases_to_tsv_preview(cases), encoding="utf-8")
        print(f"review_queue_preview_tsv: {preview_output}")
    return 0


def _cmd_review_serve(args: argparse.Namespace) -> int:
    run_review_server(
        args.queue,
        decisions_path=args.decisions,
        host=args.host,
        port=args.port,
    )
    return 0


def _cmd_review_serve_entities(args: argparse.Namespace) -> int:
    run_entity_review_server(
        maps_dir=args.maps_dir,
        overrides_dir=args.overrides_dir,
        host=args.host,
        port=args.port,
    )
    return 0


def _cmd_review_decide(args: argparse.Namespace) -> int:
    cases = {string_value(case.get("case_id")): case for case in load_review_cases(args.queue)}
    case = cases.get(args.case_id)
    if case is None:
        raise ValueError(f"case_id not found in queue: {args.case_id}")
    record = review_decision_record(
        case,
        decision=args.decision,
        selected_proposal_id=args.selected_proposal_id,
        reviewer=args.reviewer,
        note=args.note,
        documents_have_identical_emails=args.documents_are_identical_email_sets,
        recommend_reocr=args.recommend_reocr,
        tool_name=REVIEW_DECIDE_TOOL_NAME,
    )
    output = append_review_decision(args.decisions, record)
    print(f"review_decision_jsonl: {output}")
    print(f"decision_id: {record['decision_id']}")
    return 0


def _cmd_review_summary(args: argparse.Namespace) -> int:
    cases = load_review_cases(args.queue)
    decisions = latest_review_decisions_by_case(args.decisions, missing_ok=True)
    payload = {
        **queue_summary(cases),
        "reviewed_case_count": len(decisions),
        "unreviewed_case_count": max(len(cases) - len(decisions), 0),
        "decisions_path": str(Path(args.decisions).expanduser().resolve()),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


__all__ = [
    "DEFAULT_REVIEW_DECISIONS_PATH",
    "_cmd_review_build_queue",
    "_cmd_review_decide",
    "_cmd_review_serve",
    "_cmd_review_serve_entities",
    "_cmd_review_summary",
]

"""Artifact writing and top-level risky-singleton recovery workflow."""

from __future__ import annotations

from collections import Counter, defaultdict
import logging
from pathlib import Path
import shutil
from types import SimpleNamespace
from typing import Sequence

from jmail_utils.core.artifacts import DEFAULT_LINKED_DOCUMENT_CLUSTERS, pipe_join as _pipe_join, write_csv_rows
from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.sanitation import classify_document_sanitation
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.search.clusters import write_linked_document_cluster_rows

from jmail_utils.repair.cluster.assignments import build_linked_document_cluster_rows_from_cluster_assignments
from jmail_utils.repair.cluster.artifacts import (
    CLUSTER_ASSIGNMENT_FIELDS,
    CLUSTER_ASSIGNMENT_RECORD_TYPE,
    CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
    CLUSTER_SUMMARY_FIELDS,
    LARGEST_CLUSTER_RECORD_TYPE,
    SIZE_DISTRIBUTION_FIELDS,
    TOP_CLUSTER_LIMIT,
    assignment_rows,
    cluster_summary_row,
    corpus_scalar_counts,
    size_distribution,
    threshold_counts,
    top_cluster_key,
    write_json,
    write_jsonl_rows,
)
from jmail_utils.repair.cluster.heuristics.engine import merge_cluster
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.recovery.fragments import (
    _batched,
    _is_raw_singleton_record,
    _materialize_records_for_raw_document,
    _normalize_component_mode,
)
from jmail_utils.repair.cluster.recovery.indexing import (
    _next_cluster_index,
    _top_cluster_ids,
    build_strong_cluster_index,
    find_risky_singleton_doc_ids,
)
from jmail_utils.repair.cluster.recovery.io import (
    _build_assignment_index,
    _candidate_config_from_mapping,
    _cluster_size_map,
    _load_assignment_records,
    _load_baseline_manifest,
    _load_baseline_metrics,
)
from jmail_utils.repair.cluster.recovery.low_trust import _low_trust_component_veto_count
from jmail_utils.repair.cluster.recovery.models import (
    AssignmentRecord,
    ComponentDecision,
    RiskySingletonRecoveryPaths,
    RiskySingletonRecoveryResult,
)
from jmail_utils.repair.cluster.recovery.planning import _plan_document_recovery

logger = logging.getLogger(__name__)

def _copy_if_exists(source: Path, destination: Path) -> None:
    if source.exists() and source.is_file():
        shutil.copy2(source, destination)


def _materialize_cluster_documents(documents_service: CorpusDocuments, records: Sequence[AssignmentRecord]) -> list[EmailDocument]:
    documents: list[EmailDocument] = []
    records_by_source: dict[str, list[AssignmentRecord]] = defaultdict(list)
    for record in records:
        records_by_source[record.raw_source_doc_id].append(record)
    raw_source_doc_ids = sorted(records_by_source)
    for batch_doc_ids in _batched(raw_source_doc_ids, 500):
        fetched = {document.doc_id: document for document in documents_service.fetch_documents(batch_doc_ids)}
        for raw_source_doc_id in batch_doc_ids:
            raw_document = fetched.get(raw_source_doc_id)
            if raw_document is None:
                raise RuntimeError(f"missing fetched source document for cluster materialization: {raw_source_doc_id}")
            for _record, document in _materialize_records_for_raw_document(raw_document, records_by_source[raw_source_doc_id]):
                documents.append(document)
    documents.sort(
        key=lambda document: (
            document.earliest_sent_at.isoformat() if document.earliest_sent_at is not None else "",
            document.doc_id,
        )
    )
    return documents


def _top_subjects_for_document(document: EmailDocument) -> str:
    counts = Counter((message.subject or "").strip() for message in document.messages if (message.subject or "").strip())
    return " | ".join(value for value, _ in counts.most_common(5))


def _top_senders_for_document(document: EmailDocument) -> str:
    counts = Counter((message.sender or "").strip() for message in document.messages if (message.sender or "").strip())
    return " | ".join(value for value, _ in counts.most_common(5))


def recover_risky_singletons_from_corpus(
    parquet_path: str | Path,
    *,
    baseline_cluster_assignments: str | Path,
    outdir: str | Path,
    linked_document_clusters_path: str | Path | None = None,
    database_path: str | Path | None = None,
    mapping_table: str | Path | None = None,
    batch_size: int = 5000,
    min_safe_alias_occurrences: int = 2,
    component_mode: str = "split_recluster",
) -> RiskySingletonRecoveryResult:
    parquet = Path(parquet_path).expanduser().resolve()
    destination = Path(outdir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)

    baseline_source = Path(baseline_cluster_assignments).expanduser().resolve()
    baseline_dir = baseline_source if baseline_source.is_dir() else baseline_source.parent
    baseline_records = _load_assignment_records(baseline_source)
    baseline_manifest = _load_baseline_manifest(baseline_source)
    baseline_metrics = _load_baseline_metrics(baseline_source)

    resolved_mapping_table = mapping_table or baseline_manifest.get("mapping_table") or None
    config = _candidate_config_from_mapping(
        resolved_mapping_table,
        min_safe_alias_occurrences=min_safe_alias_occurrences,
    )
    normalized_component_mode = _normalize_component_mode(component_mode)

    baseline_cluster_sizes = _cluster_size_map(baseline_records)
    baseline_by_doc_id, _baseline_by_source = _build_assignment_index(baseline_records)

    connection = CorpusConnection(parquet, database_path=database_path)
    try:
        documents = CorpusDocuments(connection)
        summaries = CorpusSummaries(connection)
        risky_doc_ids, risky_partition_stats = find_risky_singleton_doc_ids(
            summaries,
            config=config,
            force_singleton_primary_subject=tuple(baseline_manifest.get("force_singleton_primary_subject") or ()),
        )
        candidate_doc_ids = {
            doc_id
            for doc_id in risky_doc_ids
            if doc_id in baseline_by_doc_id and _is_raw_singleton_record(baseline_by_doc_id[doc_id], baseline_cluster_sizes)
        }
        logger.info(
            "identified risky singleton candidates=%d (risky singleton partitions=%d)",
            len(candidate_doc_ids),
            len(risky_doc_ids),
        )

        strong_index, index_stats = build_strong_cluster_index(
            documents,
            baseline_records,
            excluded_source_doc_ids=set(candidate_doc_ids),
            config=config,
            batch_size=batch_size,
        )

        final_by_doc_id = {record.doc_id: record for record in baseline_records}
        component_rows: list[dict[str, object]] = []
        decision_rows: list[dict[str, object]] = []

        stats: Counter[str] = Counter(
            {
                "risky_singleton_count": len(risky_doc_ids),
                "risky_singletons_processed": len(candidate_doc_ids),
                "risky_singletons_left_singleton": 0,
                "risky_singletons_quarantined": 0,
                "risky_singletons_split_into_multiple_components": 0,
                "risky_singletons_attached_to_existing_cluster": 0,
                "attached_component_count": 0,
                "attached_existing_cluster_count": 0,
                "recovered_component_singleton_cluster_count": 0,
                "recovery_raw_doc_fetch_count": 0,
                "docs_with_attach_and_leftovers": 0,
                "docs_with_attach_and_quarantine_components": 0,
                "components_left_singleton_after_split": 0,
                "components_quarantined_after_split": 0,
                "whole_doc_attach_count": 0,
                "whole_doc_leave_singleton_count": 0,
                "whole_doc_quarantine_count": 0,
                "whole_doc_low_trust_anchor_veto_count": 0,
                "root_doc_split_fallback_count": 0,
                "root_doc_conflict_fallback_count": 0,
                "root_doc_noncoherent_hit_fallback_count": 0,
                "root_doc_low_trust_anchor_fallback_count": 0,
                "docs_with_split_component_low_trust_veto_count": 0,
                "split_component_low_trust_anchor_veto_count": 0,
            }
        )
        touched_existing_clusters: set[str] = set()
        next_cluster_index = _next_cluster_index(baseline_records)

        for batch_doc_ids in _batched(sorted(candidate_doc_ids), max(1, min(1000, int(batch_size)))):
            fetched = {document.doc_id: document for document in documents.fetch_documents(batch_doc_ids)}
            stats["recovery_raw_doc_fetch_count"] += len(fetched)
            for source_doc_id in batch_doc_ids:
                raw_document = fetched.get(source_doc_id)
                if raw_document is None:
                    raise RuntimeError(f"missing fetched risky singleton source document: {source_doc_id}")
                raw_decision = classify_document_sanitation(raw_document)
                top_subjects = _top_subjects_for_document(raw_document)
                top_senders = _top_senders_for_document(raw_document)

                if raw_decision.label == "quarantine":
                    stats["risky_singletons_quarantined"] += 1
                    decision_rows.append(
                        {
                            "source_doc_id": source_doc_id,
                            "raw_label": raw_decision.label,
                            "raw_reasons": _pipe_join(raw_decision.reasons),
                            "component_count": 0,
                            "attached_component_count": 0,
                            "quarantined_component_count": 0,
                            "final_status": "quarantine",
                            "attached_cluster_ids": "",
                            "component_doc_ids": "",
                            "notes": "raw_document_quarantine",
                            "top_subjects": top_subjects,
                            "top_senders": top_senders,
                        }
                    )
                    continue

                plan = _plan_document_recovery(
                    raw_document,
                    strong_index,
                    config,
                    component_mode=normalized_component_mode,
                    sanitation_decision=raw_decision,
                )
                components = list(plan.components)
                summaries = list(plan.summaries)
                split_component_veto_count = _low_trust_component_veto_count(plan.notes)
                if split_component_veto_count:
                    stats["docs_with_split_component_low_trust_veto_count"] += 1
                    stats["split_component_low_trust_anchor_veto_count"] += split_component_veto_count
                if len(components) > 1:
                    stats["risky_singletons_split_into_multiple_components"] += 1
                if normalized_component_mode == "root_doc":
                    if plan.route in {"whole_doc_attach", "whole_doc_attach_after_fallback"}:
                        stats["whole_doc_attach_count"] += 1
                    elif plan.route in {"whole_doc_leave_singleton", "whole_doc_leave_singleton_after_fallback"}:
                        stats["whole_doc_leave_singleton_count"] += 1
                    elif plan.route == "whole_doc_quarantine_after_fallback":
                        stats["whole_doc_quarantine_count"] += 1
                    elif plan.route == "whole_doc_leave_singleton_low_trust_anchor":
                        stats["whole_doc_leave_singleton_count"] += 1
                        stats["whole_doc_low_trust_anchor_veto_count"] += 1
                    elif plan.route.startswith("split_fallback"):
                        stats["root_doc_split_fallback_count"] += 1
                        if "low_trust_anchor" in plan.route:
                            stats["whole_doc_low_trust_anchor_veto_count"] += 1
                            stats["root_doc_low_trust_anchor_fallback_count"] += 1
                        elif plan.route.endswith("conflict"):
                            stats["root_doc_conflict_fallback_count"] += 1
                        else:
                            stats["root_doc_noncoherent_hit_fallback_count"] += 1

                component_decisions: list[ComponentDecision] = []
                attached_cluster_ids: list[str] = []
                attached_component_count = 0
                left_component_count = 0
                quarantined_component_count = 0

                for component, summary in zip(components, summaries):
                    if summary.status == "attach":
                        attached_cluster_ids.append(summary.target_cluster_id)
                        attached_component_count += 1
                    elif summary.status == "quarantine":
                        quarantined_component_count += 1
                    else:
                        left_component_count += 1

                    decision = ComponentDecision(
                        source_doc_id=source_doc_id,
                        component_index=component.component_index,
                        component_doc_ids=component.component_doc_ids,
                        message_count=component.message_count,
                        status=summary.status,
                        target_cluster_id=summary.target_cluster_id,
                        primary_hit_count=summary.primary_hit_count,
                        supporting_hit_count=summary.supporting_hit_count,
                        hit_key_types=summary.hit_key_types,
                        conflicting_cluster_ids=summary.conflicting_cluster_ids,
                        subjects=tuple(sorted({message.subject or "" for message in component.document.messages if message.subject})),
                        senders=tuple(sorted({message.sender or "" for message in component.document.messages if message.sender})),
                    )
                    component_decisions.append(decision)
                    component_rows.append(decision.to_row())

                if attached_component_count == 0:
                    if quarantined_component_count > 0:
                        stats["risky_singletons_quarantined"] += 1
                        final_status = "quarantine"
                    else:
                        stats["risky_singletons_left_singleton"] += 1
                        final_status = "leave_singleton"
                    decision_rows.append(
                        {
                            "source_doc_id": source_doc_id,
                            "raw_label": raw_decision.label,
                            "raw_reasons": _pipe_join(raw_decision.reasons),
                            "component_count": len(component_decisions),
                            "attached_component_count": 0,
                            "quarantined_component_count": quarantined_component_count,
                            "final_status": final_status,
                            "attached_cluster_ids": "",
                            "component_doc_ids": _pipe_join(doc_id for decision in component_decisions for doc_id in decision.component_doc_ids),
                            "notes": _pipe_join((f"component_mode={normalized_component_mode}", f"route={plan.route}", *plan.notes)),
                            "top_subjects": top_subjects,
                            "top_senders": top_senders,
                        }
                    )
                    continue

                if source_doc_id in final_by_doc_id:
                    del final_by_doc_id[source_doc_id]

                for decision in component_decisions:
                    if decision.status == "attach":
                        target_cluster_id = decision.target_cluster_id
                        touched_existing_clusters.add(target_cluster_id)
                        stats["attached_component_count"] += 1
                        for doc_id in decision.component_doc_ids:
                            assigned_source_doc_id = source_doc_id if doc_id != source_doc_id else ""
                            final_by_doc_id[doc_id] = AssignmentRecord(
                                doc_id=doc_id,
                                cluster_id=target_cluster_id,
                                source_doc_id=assigned_source_doc_id,
                            )
                        continue

                    cluster_id = f"cluster_{next_cluster_index:06d}"
                    next_cluster_index += 1
                    stats["recovered_component_singleton_cluster_count"] += 1
                    if decision.status == "quarantine":
                        stats["components_quarantined_after_split"] += 1
                    else:
                        stats["components_left_singleton_after_split"] += 1
                    for doc_id in decision.component_doc_ids:
                        assigned_source_doc_id = source_doc_id if doc_id != source_doc_id else ""
                        final_by_doc_id[doc_id] = AssignmentRecord(
                            doc_id=doc_id,
                            cluster_id=cluster_id,
                            source_doc_id=assigned_source_doc_id,
                        )

                stats["risky_singletons_attached_to_existing_cluster"] += 1
                if left_component_count or quarantined_component_count:
                    stats["docs_with_attach_and_leftovers"] += 1
                if quarantined_component_count:
                    stats["docs_with_attach_and_quarantine_components"] += 1

                decision_rows.append(
                    {
                        "source_doc_id": source_doc_id,
                        "raw_label": raw_decision.label,
                        "raw_reasons": _pipe_join(raw_decision.reasons),
                        "component_count": len(component_decisions),
                        "attached_component_count": attached_component_count,
                        "quarantined_component_count": quarantined_component_count,
                        "final_status": "attached",
                        "attached_cluster_ids": _pipe_join(sorted(dict.fromkeys(attached_cluster_ids))),
                        "component_doc_ids": _pipe_join(doc_id for decision in component_decisions for doc_id in decision.component_doc_ids),
                        "notes": _pipe_join((f"component_mode={normalized_component_mode}", f"route={plan.route}", *plan.notes)),
                        "top_subjects": top_subjects,
                        "top_senders": top_senders,
                    }
                )

        final_records = sorted(final_by_doc_id.values(), key=lambda record: (record.cluster_id, record.doc_id))
        final_cluster_sizes = _cluster_size_map(final_records)
        stats["attached_existing_cluster_count"] = len(touched_existing_clusters)
        stats["cluster_sizes_changed_count"] = len(touched_existing_clusters)

        final_assignment_rows = assignment_rows(final_records, final_cluster_sizes)
        cluster_assignments_jsonl = write_jsonl_rows(
            destination / "cluster_assignments.jsonl",
            final_assignment_rows,
            record_type=CLUSTER_ASSIGNMENT_RECORD_TYPE,
            fieldnames=CLUSTER_ASSIGNMENT_FIELDS,
        )

        cluster_size_distribution_rows = size_distribution(final_cluster_sizes.values())
        cluster_size_distribution_jsonl = write_jsonl_rows(
            destination / "cluster_size_distribution.jsonl",
            cluster_size_distribution_rows,
            record_type=CLUSTER_SIZE_DISTRIBUTION_RECORD_TYPE,
            fieldnames=SIZE_DISTRIBUTION_FIELDS,
        )

        top_cluster_ids = _top_cluster_ids(final_cluster_sizes, limit=TOP_CLUSTER_LIMIT)
        top_cluster_id_set = set(top_cluster_ids)
        records_by_cluster: dict[str, list[AssignmentRecord]] = defaultdict(list)
        for record in final_records:
            if record.cluster_id in top_cluster_id_set:
                records_by_cluster[record.cluster_id].append(record)
        top_rows: list[dict[str, object]] = []
        for cluster_id in top_cluster_ids:
            cluster_documents_list = _materialize_cluster_documents(documents, records_by_cluster.get(cluster_id, []))
            if not cluster_documents_list:
                continue
            merged = merge_cluster(cluster_documents_list)
            cluster_obj = SimpleNamespace(
                doc_ids=tuple(sorted(document.doc_id for document in cluster_documents_list)),
                documents=tuple(cluster_documents_list),
                merged=merged,
            )
            top_rows.append(cluster_summary_row(cluster_id, cluster_obj))
        top_rows.sort(key=lambda row: top_cluster_key(row))
        largest_clusters_jsonl = write_jsonl_rows(
            destination / "largest_clusters.jsonl",
            top_rows,
            record_type=LARGEST_CLUSTER_RECORD_TYPE,
            fieldnames=CLUSTER_SUMMARY_FIELDS,
        )

        linked_output = Path(linked_document_clusters_path).expanduser().resolve() if linked_document_clusters_path else destination / DEFAULT_LINKED_DOCUMENT_CLUSTERS.name
        linked_rows = build_linked_document_cluster_rows_from_cluster_assignments(cluster_assignments_jsonl)
        linked_paths = write_linked_document_cluster_rows(linked_rows, linked_output)

        recovery_decisions_csv = destination / "recovery_decisions.csv"
        recovery_components_csv = destination / "recovery_components.csv"
        write_csv_rows(recovery_decisions_csv, decision_rows)
        write_csv_rows(recovery_components_csv, component_rows)

        _copy_if_exists(baseline_dir / "partition_size_distribution.jsonl", destination / "partition_size_distribution.jsonl")
        _copy_if_exists(baseline_dir / "largest_partitions.jsonl", destination / "largest_partitions.jsonl")
        _copy_if_exists(baseline_dir / "safe_alias_report.json", destination / "safe_alias_report.json")
        _copy_if_exists(baseline_dir / "sanitation_decisions.jsonl", destination / "sanitation_decisions.jsonl")
        _copy_if_exists(baseline_dir / "related_evidence.jsonl", destination / "related_evidence.jsonl")

        manifest = {
            "file": str(parquet),
            "database_path": str(Path(database_path).expanduser().resolve()) if database_path else "",
            "mapping_table": str(Path(resolved_mapping_table).expanduser().resolve()) if resolved_mapping_table else "",
            "baseline_cluster_assignments": str(baseline_source),
            "batch_size": int(batch_size),
            "min_safe_alias_occurrences": int(min_safe_alias_occurrences),
            "force_singleton_primary_subject": list(baseline_manifest.get("force_singleton_primary_subject") or ()),
            "component_mode": normalized_component_mode,
        }
        manifest_json = destination / "manifest.json"
        write_json(manifest_json, manifest)

        row_count, raw_doc_count = corpus_scalar_counts(summaries)
        final_metrics = {
            "parquet": str(parquet),
            "policy": str(baseline_metrics.get("policy") or baseline_manifest.get("policy") or SCOPED_THREAD_POLICY.name),
            "component_mode": normalized_component_mode,
            "raw_row_count": row_count,
            "raw_doc_count": raw_doc_count,
            "baseline": baseline_metrics,
            "candidate_detection": risky_partition_stats,
            "index": index_stats,
            "recovery": dict(stats),
            "final": {
                "assignment_row_count": len(final_records),
                "cluster_count": len(final_cluster_sizes),
                "largest_cluster_size": max(final_cluster_sizes.values(), default=0),
                "cluster_threshold_counts": threshold_counts(list(final_cluster_sizes.values())),
                "linked_document_clusters_row_count": len(linked_rows),
            },
        }
        metrics_json = destination / "metrics.json"
        write_json(metrics_json, final_metrics)

        paths = RiskySingletonRecoveryPaths(
            outdir=destination,
            manifest_json=manifest_json,
            metrics_json=metrics_json,
            recovery_decisions_csv=recovery_decisions_csv,
            recovery_components_csv=recovery_components_csv,
            cluster_assignments_jsonl=cluster_assignments_jsonl,
            linked_document_clusters_path=linked_paths.linked_document_clusters_path,
            cluster_size_distribution_jsonl=cluster_size_distribution_jsonl,
            largest_clusters_jsonl=largest_clusters_jsonl,
        )
        return RiskySingletonRecoveryResult(paths=paths, metrics=final_metrics)
    finally:
        connection.close()

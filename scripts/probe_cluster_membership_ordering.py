"""Probe sorted-evidence membership against streaming membership.

This is an implementation-time diagnostic for
``issues/strategy/cluster_runtime_iteration_refactor_spec.md``. It intentionally
avoids ``merge_cluster`` so the comparison isolates document membership.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.sanitation import sanitize_documents
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.subject import normalize_subject
from jmail_utils.repair.cluster.heuristics.blocking import (
    _partition_prepared_documents,
    iter_candidate_pairs,
)
from jmail_utils.repair.cluster.heuristics.document_compare import _compare_prepared_documents
from jmail_utils.repair.cluster.heuristics.merge_rules import (
    _attach_low_information_singletons,
    _group_doc_ids,
)
from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy, MergeConfig, _PreparedDocument
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.heuristics.temporal import _sort_datetime_key
from jmail_utils.repair.cluster.membership import build_cluster_membership
from jmail_utils.repair.cluster.pipeline.config import load_cluster_pipeline_merge_setup
from jmail_utils.repair.cluster.pipeline.constants import POLICIES
from jmail_utils.repair.cluster.pipeline.partitions import batched_partition_items, build_summary_partition_plan, query_doc_ids
from jmail_utils.repair.cluster.pipeline.scheduling import plan_pipeline_dispatch
from jmail_utils.repair.utils.disjoint_set import DisjointSet


def _comparison_matches_policy(reasons: tuple[str, ...], policy: ClusterPolicy) -> bool:
    return bool(reasons) and not policy.union_reasons.isdisjoint(reasons)


def _normalized_groups(
    prepared: tuple[_PreparedDocument, ...],
    union_find: DisjointSet[str],
) -> tuple[tuple[str, ...], ...]:
    prepared_lookup = {prepared_doc.document.doc_id: prepared_doc for prepared_doc in prepared}
    grouped_doc_ids = _group_doc_ids(prepared, union_find)
    groups: list[tuple[str, ...]] = []
    for doc_ids in grouped_doc_ids.values():
        ordered = tuple(
            prepared_doc.document.doc_id
            for prepared_doc in sorted(
                (prepared_lookup[doc_id] for doc_id in doc_ids),
                key=lambda prepared_doc: (
                    _sort_datetime_key(prepared_doc.document.earliest_sent_at),
                    prepared_doc.document.doc_id,
                ),
            )
        )
        groups.append(ordered)
    return tuple(sorted(groups))


def _sorted_evidence_membership(
    prepared: tuple[_PreparedDocument, ...],
    config: MergeConfig,
    policy: ClusterPolicy,
) -> tuple[tuple[tuple[str, ...], ...], int, int]:
    doc_ids = tuple(prepared_doc.document.doc_id for prepared_doc in prepared)
    union_find = DisjointSet(doc_ids)
    candidate_pair_count = 0
    related_comparisons = []
    for partition in _partition_prepared_documents(prepared, config):
        for left, right in iter_candidate_pairs(partition, config):
            candidate_pair_count += 1
            comparison = _compare_prepared_documents(left, right, config)
            if comparison.is_related:
                related_comparisons.append(comparison)

    related_comparisons.sort(key=lambda item: (item.left_doc_id, item.right_doc_id))
    for comparison in related_comparisons:
        if _comparison_matches_policy(comparison.reasons, policy):
            union_find.union(comparison.left_doc_id, comparison.right_doc_id)

    if policy.attach_low_information_singletons:
        _attach_low_information_singletons(prepared, union_find, config)

    return _normalized_groups(prepared, union_find), candidate_pair_count, len(related_comparisons)


def _streaming_membership(
    prepared: tuple[_PreparedDocument, ...],
    config: MergeConfig,
    policy: ClusterPolicy,
) -> tuple[tuple[tuple[str, ...], ...], int, int]:
    result = build_cluster_membership(prepared, config, policy)
    return tuple(sorted(cluster.doc_ids for cluster in result.clusters)), result.candidate_pair_count, result.related_comparison_count


def run_probe(args: argparse.Namespace) -> dict[str, object]:
    started = perf_counter()
    connection = CorpusConnection(args.file, database_path=args.db)
    try:
        documents = CorpusDocuments(connection)
        summaries = CorpusSummaries(connection)
        merge_setup = load_cluster_pipeline_merge_setup(
            mapping_table=args.mapping_table,
            destination=args.outdir,
            min_safe_alias_occurrences=args.min_safe_alias_occurrences,
        )
        config = merge_setup.config
        policy = POLICIES[args.policy]
        doc_ids = query_doc_ids(summaries, args.limit_docs)
        partition_plan = build_summary_partition_plan(
            summaries,
            config,
            doc_ids,
            min_partition_size=args.min_partition_size,
            max_partitions=args.max_partitions,
        )
        force_singleton_subjects = {
            normalize_subject(value)
            for value in args.force_singleton_primary_subject
            if normalize_subject(value)
        }
        dispatch_plan = plan_pipeline_dispatch(
            partition_plan.filtered_partitions,
            partition_plan.summary_by_doc_id,
            config,
            force_singleton_subjects=force_singleton_subjects,
            fetch_all_singleton_prepartitions=args.fetch_all_singleton_prepartitions,
            skip_risky_singleton_fetches=args.skip_risky_singleton_fetches,
        )

        mismatches: list[dict[str, object]] = []
        sanitized_total = 0
        scheduled_partitions_compared = 0
        candidate_pair_count = 0
        related_comparison_count = 0
        max_prepared_size = 0

        for batch_index, batch in enumerate(batched_partition_items(dispatch_plan.scheduled_partitions, args.batch_size), start=1):
            batch_doc_ids = [doc_id for item in batch for doc_id in item.doc_ids]
            fetched_documents = documents.fetch_documents(batch_doc_ids)
            fetched_lookup = {document.doc_id: document for document in fetched_documents}
            for scheduled in batch:
                partition_documents = [fetched_lookup[doc_id] for doc_id in scheduled.doc_ids if doc_id in fetched_lookup]
                sanitized_documents, _decisions = sanitize_documents(partition_documents)
                sanitized_total += len(sanitized_documents)
                prepared = tuple(prepare_document(document, config) for document in sanitized_documents)
                max_prepared_size = max(max_prepared_size, len(prepared))
                old_groups, old_pairs, old_related = _sorted_evidence_membership(prepared, config, policy)
                new_groups, new_pairs, new_related = _streaming_membership(prepared, config, policy)
                candidate_pair_count += new_pairs
                related_comparison_count += new_related
                scheduled_partitions_compared += 1
                if old_pairs != new_pairs or old_related != new_related or old_groups != new_groups:
                    mismatches.append(
                        {
                            "partition_index": scheduled.partition_index,
                            "prepared_size": len(prepared),
                            "old_candidate_pair_count": old_pairs,
                            "new_candidate_pair_count": new_pairs,
                            "old_related_comparison_count": old_related,
                            "new_related_comparison_count": new_related,
                            "old_groups": old_groups[:5],
                            "new_groups": new_groups[:5],
                        }
                    )
                    if len(mismatches) >= args.max_mismatches:
                        break
            if mismatches and len(mismatches) >= args.max_mismatches:
                break
            if args.progress_every and batch_index % args.progress_every == 0:
                print(
                    "progress",
                    {
                        "batch": batch_index,
                        "scheduled_partitions_compared": scheduled_partitions_compared,
                        "elapsed_s": round(perf_counter() - started, 1),
                    },
                    flush=True,
                )

        return {
            "file": str(Path(args.file).expanduser().resolve()),
            "limit_docs": args.limit_docs,
            "scheduled_partitions_total": len(dispatch_plan.scheduled_partitions),
            "scheduled_docs": dispatch_plan.scheduled_doc_count,
            "scheduled_partitions_compared": scheduled_partitions_compared,
            "sanitized_total": sanitized_total,
            "max_prepared_size": max_prepared_size,
            "candidate_pair_count": candidate_pair_count,
            "related_comparison_count": related_comparison_count,
            "streaming_membership_mismatches": len(mismatches),
            "mismatch_samples": mismatches,
            "elapsed_s": round(perf_counter() - started, 3),
        }
    finally:
        connection.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True)
    parser.add_argument("--db", default=None)
    parser.add_argument("--mapping-table", default=None)
    parser.add_argument("--outdir", default="/private/tmp/jmail_membership_ordering_probe")
    parser.add_argument("--policy", default="scoped_thread", choices=sorted(POLICIES))
    parser.add_argument("--limit-docs", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=5000)
    parser.add_argument("--min-safe-alias-occurrences", type=int, default=2)
    parser.add_argument("--min-partition-size", type=int, default=1)
    parser.add_argument("--max-partitions", type=int, default=None)
    parser.add_argument("--fetch-all-singleton-prepartitions", action="store_true")
    parser.add_argument("--skip-risky-singleton-fetches", action="store_true")
    parser.add_argument("--force-singleton-primary-subject", action="append", default=[])
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--max-mismatches", type=int, default=5)
    return parser.parse_args()


def main() -> int:
    result = run_probe(parse_args())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["streaming_membership_mismatches"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

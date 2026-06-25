"""Document summary partitioning for streamed clustering."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Iterable, Sequence

from jmail_utils.corpus.blocking import DocumentSummary, fetch_document_summaries
from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.repair.utils.disjoint_set import DisjointSet as _UnionFind

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.pipeline.models import ScheduledPartition


@dataclass(frozen=True)
class SummaryPartitionPlan:
    doc_ids: tuple[str, ...]
    partitions: tuple[tuple[str, ...], ...]
    document_summaries: tuple[DocumentSummary, ...]
    summary_by_doc_id: dict[str, DocumentSummary]
    partition_sizes_all: tuple[int, ...]
    singleton_partition_count: int
    pair_upper_bound_all: int
    filtered_partitions: tuple[tuple[str, ...], ...]
    filtered_partition_sizes: tuple[int, ...]
    filtered_pair_upper_bound: int


def batched_partition_items(items: Sequence[ScheduledPartition], max_docs: int) -> Iterable[list[ScheduledPartition]]:
    batch: list[ScheduledPartition] = []
    batch_doc_count = 0
    max_docs = max(1, int(max_docs))
    for item in items:
        item_doc_count = len(item.doc_ids)
        if batch and batch_doc_count + item_doc_count > max_docs:
            yield batch
            batch = []
            batch_doc_count = 0
        batch.append(item)
        batch_doc_count += item_doc_count
    if batch:
        yield batch


def query_doc_ids(summary_store: CorpusSummaries, limit_docs: int | None) -> list[str]:
    doc_ids = summary_store.distinct_doc_ids()
    if limit_docs is not None:
        return doc_ids[: int(limit_docs)]
    return doc_ids


def partition_pair_upper_bound(partition_sizes: Iterable[int]) -> int:
    return sum(int(size) * (int(size) - 1) // 2 for size in partition_sizes)


def filter_partitions(
    partitions: Sequence[tuple[str, ...]],
    *,
    min_partition_size: int = 1,
    max_partitions: int | None = None,
) -> tuple[tuple[str, ...], ...]:
    filtered: list[tuple[str, ...]] = []
    for partition in partitions:
        if min_partition_size > 1 and len(partition) < min_partition_size:
            continue
        filtered.append(tuple(partition))
        if max_partitions is not None and len(filtered) >= int(max_partitions):
            break
    return tuple(filtered)


def build_summary_partition_plan(
    summary_store: CorpusSummaries,
    config: MergeConfig,
    doc_ids: Sequence[str],
    *,
    min_partition_size: int = 1,
    max_partitions: int | None = None,
) -> SummaryPartitionPlan:
    allowed_doc_ids = set(doc_ids)
    partitions, document_summaries = prepartition_doc_ids_via_summaries(summary_store, config, allowed_doc_ids)
    normalized_partitions = tuple(tuple(partition) for partition in partitions)
    normalized_summaries = tuple(document_summaries)
    partition_sizes_all = tuple(len(partition) for partition in normalized_partitions)
    filtered_partitions = filter_partitions(
        normalized_partitions,
        min_partition_size=min_partition_size,
        max_partitions=max_partitions,
    )
    filtered_partition_sizes = tuple(len(partition) for partition in filtered_partitions)
    return SummaryPartitionPlan(
        doc_ids=tuple(doc_ids),
        partitions=normalized_partitions,
        document_summaries=normalized_summaries,
        summary_by_doc_id={summary.doc_id: summary for summary in normalized_summaries},
        partition_sizes_all=partition_sizes_all,
        singleton_partition_count=sum(1 for size in partition_sizes_all if size == 1),
        pair_upper_bound_all=partition_pair_upper_bound(partition_sizes_all),
        filtered_partitions=filtered_partitions,
        filtered_partition_sizes=filtered_partition_sizes,
        filtered_pair_upper_bound=partition_pair_upper_bound(filtered_partition_sizes),
    )


def summary_primary_subject(summary: DocumentSummary, config: MergeConfig) -> str:
    subjects = tuple(subject for subject in summary.normalized_subjects if subject)
    if not subjects:
        return ""
    if len(subjects) == 1:
        return subjects[0]
    return min(subjects, key=lambda s: (len(s.split()), len(s), s))


def _generic_subjects_for_summaries(summaries: Sequence[DocumentSummary], config: MergeConfig) -> set[str]:
    counts: dict[str, int] = {}
    diversity: dict[str, set[str]] = {}
    for summary in summaries:
        primary = summary_primary_subject(summary, config)
        if not primary:
            continue
        if len(primary.split()) > config.generic_subject_max_token_count:
            continue
        counts[primary] = counts.get(primary, 0) + 1
        keys = set(getattr(summary, "normalized_senders", ()) or ())
        if keys:
            diversity.setdefault(primary, set()).update(keys)
    generic = set()
    for subject, count in counts.items():
        if (
            count >= config.generic_subject_doc_frequency_threshold
            and len(diversity.get(subject, set())) >= config.generic_subject_sender_diversity_threshold
        ):
            generic.add(subject)
    return generic


def _summary_is_wrapper_like(summary: DocumentSummary, config: MergeConfig) -> bool:
    return (
        int(getattr(summary, "message_count", 0)) >= config.wrapper_subject_suppression_row_threshold
        or len(summary.normalized_subjects) >= config.wrapper_subject_suppression_subject_threshold
        or int(getattr(summary, "distinct_day_count", 0)) >= config.wrapper_subject_suppression_date_threshold
    )


def _summary_candidate_dates(summary: DocumentSummary, config: MergeConfig):
    if summary.min_sent_at is None:
        return ()
    base = summary.min_sent_at
    if hasattr(base, "tzinfo") and base.tzinfo is not None:
        base = base.astimezone().replace(tzinfo=None)
    base_date = base.date()
    dates = {base_date}

    for offset in range(-config.candidate_day_window, config.candidate_day_window + 1):
        dates.add(base_date + timedelta(days=offset))
    return tuple(sorted(dates))


def prepartition_doc_ids_via_summaries(
    summary_store: CorpusSummaries,
    config: MergeConfig,
    allowed_doc_ids: set[str] | None = None,
) -> tuple[list[tuple[str, ...]], list[DocumentSummary]]:
    summaries = fetch_document_summaries(summary_store, config)
    if allowed_doc_ids is not None:
        summaries = [summary for summary in summaries if summary.doc_id in allowed_doc_ids]
    if len(summaries) < max(config.exhaustive_pair_limit + 1, config.corpus_partition_min_documents):
        return [tuple(summary.doc_id for summary in summaries)], summaries

    generic_subjects = _generic_subjects_for_summaries(summaries, config)
    buckets: dict[str, list[str]] = {}
    for summary in summaries:
        if getattr(summary, "is_promotional", False) and config.suppress_promotional_subject_day:
            subjects = ()
        elif _summary_is_wrapper_like(summary, config):
            subjects = ()
        elif config.primary_subject_only:
            subject = summary_primary_subject(summary, config)
            if not subject or subject in generic_subjects:
                subjects = ()
            else:
                subjects = (subject,)
        else:
            subjects = tuple(subject for subject in summary.normalized_subjects if subject not in generic_subjects)

        dates = _summary_candidate_dates(summary, config)
        for bucket_date in dates:
            for subject in subjects:
                key = f"subject_day:{bucket_date.isoformat()}:{subject}"
                buckets.setdefault(key, []).append(summary.doc_id)

    union_find = _UnionFind([summary.doc_id for summary in summaries])
    for bucket_doc_ids in buckets.values():
        if len(bucket_doc_ids) < 2:
            continue
        anchor = bucket_doc_ids[0]
        for doc_id in bucket_doc_ids[1:]:
            union_find.union(anchor, doc_id)

    groups: dict[str, list[str]] = {}
    for summary in summaries:
        groups.setdefault(union_find.find(summary.doc_id), []).append(summary.doc_id)
    partitions = [tuple(sorted(doc_ids)) for doc_ids in groups.values()]
    partitions.sort(key=lambda part: (-len(part), part))
    return partitions, summaries


def _summary_year_span(summary: DocumentSummary) -> int:
    if summary.min_sent_at is None or summary.max_sent_at is None:
        return 0
    left = summary.min_sent_at
    right = summary.max_sent_at
    if hasattr(left, "tzinfo") and left.tzinfo is not None:
        left = left.astimezone().replace(tzinfo=None)
    if hasattr(right, "tzinfo") and right.tzinfo is not None:
        right = right.astimezone().replace(tzinfo=None)
    return abs(int(right.year) - int(left.year))


def singleton_summary_requires_fetch(summary: DocumentSummary) -> bool:
    message_count = int(getattr(summary, "message_count", 0) or 0)
    distinct_day_count = int(getattr(summary, "distinct_day_count", 0) or 0)
    if message_count <= 1:
        return False
    if message_count >= 10:
        return True
    if distinct_day_count >= 3:
        return True
    if _summary_year_span(summary) >= 2:
        return True
    return False


__all__ = [
    "SummaryPartitionPlan",
    "batched_partition_items",
    "build_summary_partition_plan",
    "filter_partitions",
    "partition_pair_upper_bound",
    "prepartition_doc_ids_via_summaries",
    "query_doc_ids",
    "singleton_summary_requires_fetch",
    "summary_primary_subject",
]

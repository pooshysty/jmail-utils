"""Candidate bucket construction and pair iteration for clustering."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import combinations
from typing import Iterable, Sequence

from jmail_utils.repair.utils.disjoint_set import DisjointSet

from jmail_utils.repair.cluster.heuristics.models import MergeConfig, _PreparedDocument
from jmail_utils.repair.cluster.heuristics.prepare import (
    _is_degenerate_body_head_signature,
    _is_exploded_source_bucket_document,
    _is_promotional_document,
    _is_wrapper_like_document,
)
from jmail_utils.repair.cluster.heuristics.templates import generic_subjects_for_prepared_documents
from jmail_utils.repair.cluster.heuristics.temporal import _sort_datetime_key


def _group_doc_ids(prepared_documents: Sequence[_PreparedDocument], union_find: DisjointSet[str]) -> dict[str, list[str]]:
    grouped_doc_ids: dict[str, list[str]] = {}
    for prepared in prepared_documents:
        grouped_doc_ids.setdefault(union_find.find(prepared.document.doc_id), []).append(prepared.document.doc_id)
    return grouped_doc_ids

def _participant_pair_bucket_keys(prepared: _PreparedDocument, config: MergeConfig) -> frozenset[str]:
    # Suppress weak/global buckets for promotional exploded source-bucket docs
    if _is_promotional_document(prepared.document) and _is_exploded_source_bucket_document(prepared.document):
        return frozenset()
    if not prepared.candidate_dates or len(prepared.participant_keys) < 2:
        return frozenset()

    participants = tuple(sorted(prepared.participant_keys))
    if len(participants) > config.participant_pair_bucket_limit:
        return frozenset()

    keys: set[str] = set()
    for sent_date in prepared.candidate_dates:
        for offset_days in range(-config.participant_pair_day_window, config.participant_pair_day_window + 1):
            bucket_date = sent_date + timedelta(days=offset_days)
            for left_participant, right_participant in combinations(participants, 2):
                keys.add(
                    f"participant_pair:{bucket_date.isoformat()}:{left_participant}|{right_participant}"
                )
    return frozenset(keys)



def _candidate_bucket_dates(prepared: _PreparedDocument, day_window: int) -> tuple[date, ...]:
    if not prepared.candidate_dates:
        return ()
    bucket_dates = {
        sent_date + timedelta(days=offset_days)
        for sent_date in prepared.candidate_dates
        for offset_days in range(-day_window, day_window + 1)
    }
    return tuple(sorted(bucket_dates))



def _subject_day_subjects(
    prepared: _PreparedDocument,
    config: MergeConfig,
    *,
    generic_subjects: frozenset[str],
) -> tuple[str, ...]:
    if not prepared.candidate_dates:
        return ()
    if config.suppress_promotional_subject_day and _is_promotional_document(prepared.document):
        return ()
    if _is_wrapper_like_document(prepared, config):
        return ()
    if config.primary_subject_only:
        if not prepared.primary_subject:
            return ()
        subjects = (prepared.primary_subject,)
    else:
        subjects = tuple(sorted(prepared.informative_subjects))
    if generic_subjects:
        subjects = tuple(subject for subject in subjects if subject not in generic_subjects)
    return tuple(dict.fromkeys(subjects))



def subject_day_bucket_keys(
    prepared: _PreparedDocument,
    config: MergeConfig,
    *,
    generic_subjects: frozenset[str] = frozenset(),
) -> frozenset[str]:
    """Return stable subject/date candidate-bucket keys for a prepared document."""
    subjects = _subject_day_subjects(prepared, config, generic_subjects=generic_subjects)
    if not subjects:
        return frozenset()
    keys = {
        f"subject_day:{bucket_date.isoformat()}:{subject}"
        for bucket_date in _candidate_bucket_dates(prepared, config.candidate_day_window)
        for subject in subjects
    }
    return frozenset(keys)



def _sender_day_bucket_keys(prepared: _PreparedDocument) -> frozenset[str]:
    if not prepared.normalized_senders or not prepared.candidate_dates:
        return frozenset()
    keys = {
        f"sender_day:{sent_date.isoformat()}:{sender}"
        for sent_date in prepared.candidate_dates
        for sender in prepared.normalized_senders
    }
    return frozenset(keys)



def body_head_bucket_keys(prepared: _PreparedDocument, config: MergeConfig) -> frozenset[str]:
    """Return stable body-head candidate-bucket keys for a prepared document."""
    if _is_promotional_document(prepared.document) and _is_exploded_source_bucket_document(prepared.document):
        return frozenset()
    if not prepared.body_head_signature or _is_degenerate_body_head_signature(prepared.body_head_signature, config):
        return frozenset()
    if prepared.candidate_dates:
        keys = {
            f"body_head_day:{bucket_date.isoformat()}:{prepared.body_head_signature}"
            for bucket_date in _candidate_bucket_dates(prepared, config.candidate_day_window)
        }
        return frozenset(keys)
    return frozenset({f"body_head:{prepared.body_head_signature}"})




def _body_probe_bucket_keys(prepared: _PreparedDocument, config: MergeConfig) -> frozenset[str]:
    if _is_promotional_document(prepared.document) and _is_exploded_source_bucket_document(prepared.document):
        return frozenset()
    if not prepared.body_probe_signatures:
        return frozenset()
    if prepared.candidate_dates:
        keys = {
            f"body_probe_day:{bucket_date.isoformat()}:{probe}"
            for bucket_date in _candidate_bucket_dates(prepared, config.candidate_day_window)
            for probe in prepared.body_probe_signatures
        }
        return frozenset(keys)
    return frozenset({f"body_probe:{probe}" for probe in prepared.body_probe_signatures})



def _sender_probe_bucket_keys(prepared: _PreparedDocument, config: MergeConfig) -> frozenset[str]:
    if _is_promotional_document(prepared.document) and _is_exploded_source_bucket_document(prepared.document):
        return frozenset()
    if not config.use_sender_probe_buckets:
        return frozenset()
    if not prepared.normalized_senders or not prepared.body_probe_signatures:
        return frozenset()
    keys = {
        f"sender_probe:{sender}:{probe}"
        for sender in prepared.normalized_senders
        for probe in prepared.body_probe_signatures
    }
    return frozenset(keys)


def _partition_prepared_documents(
    prepared_documents: Sequence[_PreparedDocument],
    config: MergeConfig,
) -> tuple[tuple[_PreparedDocument, ...], ...]:
    if not config.auto_corpus_partition:
        return (tuple(prepared_documents),)
    if len(prepared_documents) < max(config.exhaustive_pair_limit + 1, config.corpus_partition_min_documents):
        return (tuple(prepared_documents),)

    generic_subjects = generic_subjects_for_prepared_documents(prepared_documents, config)
    union_find = DisjointSet([prepared.document.doc_id for prepared in prepared_documents])
    buckets: dict[str, list[_PreparedDocument]] = {}
    for prepared in prepared_documents:
        keys: set[str] = set()
        keys.update(subject_day_bucket_keys(prepared, config, generic_subjects=generic_subjects))
        keys.update(body_head_bucket_keys(prepared, config))
        for key in keys:
            buckets.setdefault(key, []).append(prepared)

    for bucket in buckets.values():
        if len(bucket) < 2:
            continue
        anchor = bucket[0]
        for prepared in bucket[1:]:
            union_find.union(anchor.document.doc_id, prepared.document.doc_id)

    grouped_doc_ids = _group_doc_ids(prepared_documents, union_find)
    prepared_lookup = {prepared.document.doc_id: prepared for prepared in prepared_documents}
    partitions = [tuple(prepared_lookup[doc_id] for doc_id in doc_ids) for doc_ids in grouped_doc_ids.values()]
    partitions.sort(
        key=lambda partition: (
            -len(partition),
            _sort_datetime_key(min((prepared.min_sent_at for prepared in partition), default=None)),
            tuple(prepared.document.doc_id for prepared in partition),
        )
    )
    return tuple(partitions)


def iter_candidate_pairs(prepared_documents: Sequence[_PreparedDocument], config: MergeConfig) -> Iterable[tuple[_PreparedDocument, _PreparedDocument]]:
    if len(prepared_documents) <= config.exhaustive_pair_limit:
        yield from combinations(prepared_documents, 2)
        return

    generic_subjects = generic_subjects_for_prepared_documents(prepared_documents, config)
    buckets: dict[str, list[_PreparedDocument]] = {}
    for prepared in prepared_documents:
        keys: set[str] = set()
        keys.update(subject_day_bucket_keys(prepared, config, generic_subjects=generic_subjects))
        keys.update(_sender_day_bucket_keys(prepared))
        keys.update(body_head_bucket_keys(prepared, config))
        keys.update(_body_probe_bucket_keys(prepared, config))
        keys.update(_sender_probe_bucket_keys(prepared, config))
        keys.update(_participant_pair_bucket_keys(prepared, config))
        if not keys:
            continue
        for key in keys:
            buckets.setdefault(key, []).append(prepared)

    seen: set[tuple[str, str]] = set()
    for bucket in buckets.values():
        for left, right in combinations(bucket, 2):
            pair = tuple(sorted((left.document.doc_id, right.document.doc_id)))
            if pair in seen:
                continue
            seen.add(pair)
            yield left, right

"""Cluster merge and low-information attachment rules."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import combinations
from typing import Mapping, Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.provenance import should_explode_document
from jmail_utils.normalize.similarity import containment_offset, short_token_subset
from jmail_utils.repair.cluster.models import MessageCluster, MergedDocument
from jmail_utils.repair.utils.disjoint_set import DisjointSet

from jmail_utils.repair.cluster.heuristics.message_compare import _compare_prepared_messages, _starts_with_short_note
from jmail_utils.repair.cluster.heuristics.models import (
    MergeConfig,
    _ClusterProfile,
    _PreparedDocument,
    _PreparedMessage,
)
from jmail_utils.repair.cluster.heuristics.prepare import prepare_message
from jmail_utils.repair.cluster.heuristics.temporal import (
    _as_utc_naive,
    _minimum_date_gap_days,
    _minimum_datetime_gap,
    _sort_datetime_key,
)

def _prepared_message_quality(prepared: _PreparedMessage) -> tuple[int, int, str]:
    visible_body = prepared.normalized_body.replace("redaction", "")
    return (
        len(visible_body),
        len(prepared.shingles),
        prepared.message.row_id or "",
    )



def dedupe_messages(messages: Sequence[EmailMessage], config: MergeConfig | None = None) -> list[MessageCluster]:
    """Collapse near-identical message rows into canonical message clusters."""

    config = config or MergeConfig()
    keyed_messages: list[tuple[str, EmailMessage]] = []
    for index, message in enumerate(messages):
        key = message.row_id or f"{message.doc_id}:{message.message_index}:{index}"
        keyed_messages.append((key, message))

    prepared_messages = {key: prepare_message(message, config) for key, message in keyed_messages}
    union_find = DisjointSet([key for key, _ in keyed_messages])
    for (left_key, _), (right_key, _) in combinations(keyed_messages, 2):
        comparison = _compare_prepared_messages(prepared_messages[left_key], prepared_messages[right_key], config)
        if comparison.is_duplicate:
            union_find.union(left_key, right_key)

    groups: dict[str, list[tuple[str, EmailMessage]]] = {}
    for key, message in keyed_messages:
        groups.setdefault(union_find.find(key), []).append((key, message))

    clusters: list[MessageCluster] = []
    for members in groups.values():
        ordered_members = tuple(
            message
            for _, message in sorted(
                members,
                key=lambda item: (_prepared_message_quality(prepared_messages[item[0]]), item[0]),
                reverse=True,
            )
        )
        representative = ordered_members[0]
        clusters.append(
            MessageCluster(
                message_keys=tuple(key for key, _ in sorted(members, key=lambda item: item[0])),
                representative=representative,
                members=ordered_members,
            )
        )
    clusters.sort(
        key=lambda cluster: (
            _sort_datetime_key(cluster.representative.sent_at),
            cluster.representative.doc_id,
            cluster.representative.row_id or "",
        )
    )
    return clusters



def merge_cluster(documents: Sequence[EmailDocument], config: MergeConfig | None = None) -> MergedDocument:
    """Merge a related-document cluster into a single ordered thread."""

    config = config or MergeConfig()
    doc_ids = tuple(sorted(document.doc_id for document in documents))
    all_messages = [message for document in documents for message in document.messages]
    message_clusters = dedupe_messages(all_messages, config=config)
    merged_messages = tuple(cluster.representative for cluster in message_clusters)
    return MergedDocument(
        doc_ids=doc_ids,
        messages=merged_messages,
        metadata={
            "source_document_count": len(documents),
            "source_message_count": len(all_messages),
            "canonical_message_count": len(merged_messages),
        },
    )



def _group_doc_ids(prepared_documents: Sequence[_PreparedDocument], union_find: DisjointSet[str]) -> dict[str, list[str]]:
    grouped_doc_ids: dict[str, list[str]] = {}
    for prepared in prepared_documents:
        grouped_doc_ids.setdefault(union_find.find(prepared.document.doc_id), []).append(prepared.document.doc_id)
    return grouped_doc_ids



def _is_low_information_document(document: _PreparedDocument, config: MergeConfig) -> bool:
    if not document.messages:
        return False
    if document.low_information_message_count == len(document.messages):
        return True
    return document.token_count <= config.short_body_token_limit



def _document_has_long_content(document: _PreparedDocument, config: MergeConfig) -> bool:
    return any(len(message.body_views.tokens) > config.short_body_token_limit for message in document.messages)



def _build_cluster_profiles(
    grouped_doc_ids: Mapping[str, Sequence[str]],
    prepared_lookup: Mapping[str, _PreparedDocument],
    config: MergeConfig,
) -> list[_ClusterProfile]:
    profiles: list[_ClusterProfile] = []
    for cluster_key, doc_ids in grouped_doc_ids.items():
        prepared_documents = [prepared_lookup[doc_id] for doc_id in doc_ids]
        normalized_subjects: set[str] = set()
        normalized_senders: set[str] = set()
        normalized_sender_names: set[str] = set()
        participant_keys: set[str] = set()
        message_sent_times: list[datetime] = []
        messages: list[_PreparedMessage] = []
        has_long_content = False
        for prepared_document in prepared_documents:
            normalized_subjects.update(prepared_document.informative_subjects)
            normalized_senders.update(prepared_document.normalized_senders)
            normalized_sender_names.update(prepared_document.normalized_sender_names)
            participant_keys.update(prepared_document.participant_keys)
            message_sent_times.extend(prepared_document.message_sent_times)
            messages.extend(prepared_document.messages)
            has_long_content = has_long_content or _document_has_long_content(prepared_document, config)
        message_sent_times = sorted(message_sent_times, key=_sort_datetime_key)
        profiles.append(
            _ClusterProfile(
                cluster_key=cluster_key,
                doc_ids=tuple(sorted(doc_ids)),
                normalized_subjects=frozenset(normalized_subjects),
                normalized_senders=frozenset(normalized_senders),
                normalized_sender_names=frozenset(normalized_sender_names),
                participant_keys=frozenset(participant_keys),
                time_min=message_sent_times[0] if message_sent_times else None,
                time_max=message_sent_times[-1] if message_sent_times else None,
                message_sent_times=tuple(message_sent_times),
                has_long_content=has_long_content,
                messages=tuple(messages),
            )
        )
    return profiles



def _profile_subject_day_index(profiles: Sequence[_ClusterProfile]) -> dict[tuple[str, date], set[str]]:
    index: dict[tuple[str, date], set[str]] = {}
    for profile in profiles:
        dates = {_as_utc_naive(sent_at).date() for sent_at in profile.message_sent_times}
        if not dates and profile.time_min is not None:
            dates = {_as_utc_naive(profile.time_min).date()}
        for subject in profile.normalized_subjects:
            for value in dates:
                index.setdefault((subject, value), set()).add(profile.cluster_key)
    return index



def _attachment_sender_support(document: _PreparedDocument, profile: _ClusterProfile) -> bool:
    if document.normalized_senders & profile.normalized_senders:
        return True
    if document.normalized_sender_names & profile.normalized_sender_names:
        return True
    return False



def _attachment_body_support(document: _PreparedDocument, profile: _ClusterProfile, config: MergeConfig) -> bool:
    for message in document.messages:
        if not message.is_low_information:
            continue
        for candidate in profile.messages:
            if short_token_subset(
                message.body_views.tokens,
                candidate.body_views.tokens,
                max_tokens=config.short_body_token_limit,
            ):
                return True
            offset = containment_offset(
                message.normalized_body,
                candidate.normalized_body,
                min_chars=min(config.containment_prefix_chars, max(3, len(message.normalized_body))),
            )
            if offset is not None and offset <= config.containment_prefix_chars:
                return True
            if _starts_with_short_note(message, candidate):
                return True
    return False



def _score_attachment(document: _PreparedDocument, profile: _ClusterProfile, config: MergeConfig) -> int:
    score = 2
    gap_hours = _minimum_datetime_gap(document.message_sent_times, profile.message_sent_times)
    if gap_hours is None or gap_hours > config.short_note_attachment_hours:
        return -1
    if gap_hours <= config.strong_attachment_hours:
        score += 3
    elif gap_hours <= 6.0:
        score += 2
    else:
        score += 1
    if _attachment_sender_support(document, profile):
        score += 1
    if document.participant_keys and profile.participant_keys and (document.participant_keys & profile.participant_keys):
        score += 2
    if _attachment_body_support(document, profile, config):
        score += 2
    if profile.has_long_content:
        score += 1
    return score



def _attach_low_information_singletons(
    prepared_documents: Sequence[_PreparedDocument],
    union_find: _UnionFind,
    config: MergeConfig,
) -> None:
    prepared_lookup = {prepared.document.doc_id: prepared for prepared in prepared_documents}
    grouped_doc_ids = _group_doc_ids(prepared_documents, union_find)
    profiles = _build_cluster_profiles(grouped_doc_ids, prepared_lookup, config)
    profile_lookup = {profile.cluster_key: profile for profile in profiles}
    index = _profile_subject_day_index(profiles)

    for profile in profiles:
        if len(profile.doc_ids) != 1:
            continue
        document = prepared_lookup[profile.doc_ids[0]]
        if not _is_low_information_document(document, config):
            continue
        if not document.informative_subjects or not document.message_sent_times:
            continue

        candidate_ids: set[str] = set()
        document_dates = {_as_utc_naive(sent_at).date() for sent_at in document.message_sent_times}
        for subject in document.informative_subjects:
            for sent_date in document_dates:
                for offset_days in (-1, 0, 1):
                    candidate_ids.update(index.get((subject, sent_date + timedelta(days=offset_days)), set()))

        scored_candidates: list[tuple[int, str]] = []
        for candidate_id in candidate_ids:
            if candidate_id == profile.cluster_key:
                continue
            candidate = profile_lookup[candidate_id]
            if not (candidate.has_long_content or len(candidate.doc_ids) > 1):
                continue
            if not (document.informative_subjects & candidate.normalized_subjects):
                continue
            days_apart = _minimum_date_gap_days(document.message_sent_times, candidate.message_sent_times)
            if days_apart is None or days_apart > 1:
                continue
            score = _score_attachment(document, candidate, config)
            if score >= 0:
                scored_candidates.append((score, candidate_id))

        if not scored_candidates:
            continue
        scored_candidates.sort(key=lambda item: (-item[0], item[1]))
        best_score, best_candidate_id = scored_candidates[0]
        second_best_score = scored_candidates[1][0] if len(scored_candidates) > 1 else -999
        if best_score < config.attachment_min_score:
            continue
        if best_score - second_best_score < config.attachment_margin:
            continue
        union_find.union(document.document.doc_id, profile_lookup[best_candidate_id].doc_ids[0])




def explode_source_bucket_documents(documents: Sequence[EmailDocument]) -> list[EmailDocument]:
    """Explode source-bucket documents into one-message documents.

    This is useful for the Yahoo/Barak leak subsets where a single ``doc_id`` can bundle many
    standalone emails sharing a subject line. The original ``doc_id`` is preserved in the child
    document metadata under ``source_doc_id``.
    """

    exploded: list[EmailDocument] = []
    for document in documents:
        if not should_explode_document(document):
            exploded.append(document)
            continue
        ordered_messages = tuple(
            sorted(
                document.messages,
                key=lambda message: (
                    _sort_datetime_key(message.sent_at),
                    message.message_index if message.message_index is not None else -1,
                    message.row_id or "",
                ),
            )
        )
        for index, message in enumerate(ordered_messages):
            exploded.append(
                EmailDocument(
                    doc_id=f"{document.doc_id}::element:{index:03d}",
                    messages=(message,),
                    metadata={
                        **document.metadata,
                        "source_doc_id": document.doc_id,
                        "source_doc_message_count": len(document.messages),
                        "exploded_source_document": True,
                        "exploded_message_ordinal": index,
                    },
                )
            )
    return exploded

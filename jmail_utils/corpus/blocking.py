"""Blocking pressure diagnostics for clustering.

This module owns estimates of candidate-pair volume by corpus blocking keys. It consumes summary rows and emits summary stats. It does not run merges or write runtime maps."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Mapping, Sequence

from jmail_utils.corpus.summaries import CorpusSummaries
from jmail_utils.normalize.contacts import DEFAULT_EMAIL_ALIASES, DEFAULT_SENDER_ALIASES, normalize_sender
from jmail_utils.normalize.participants import participant_keys_from_values
from jmail_utils.normalize.subject import normalize_subject


@dataclass(frozen=True)
class BlockingConfig:
    """Configuration for corpus-side summary extraction and blocker diagnostics.

    This lives outside ``dedupe.py`` so the read/query layer can inspect corpus-wide
    metadata without importing the clustering engine.
    """

    email_aliases: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_EMAIL_ALIASES))
    sender_aliases: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_SENDER_ALIASES))
    participant_pair_bucket_limit: int = 6
    participant_pair_day_window: int = 1
    candidate_day_window: int = 1


@dataclass(frozen=True)
class DocumentSummary:
    doc_id: str
    min_sent_at: object | None
    max_sent_at: object | None
    normalized_subjects: tuple[str, ...]
    normalized_senders: tuple[str, ...]
    participant_keys: tuple[str, ...]
    message_count: int
    distinct_day_count: int
    is_promotional: bool


@dataclass(frozen=True)
class BlockingStrategyStats:
    name: str
    document_count: int
    documents_without_keys: int
    bucket_count: int
    paired_bucket_count: int
    pair_upper_bound: int
    top_buckets: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "document_count": self.document_count,
            "documents_without_keys": self.documents_without_keys,
            "bucket_count": self.bucket_count,
            "paired_bucket_count": self.paired_bucket_count,
            "pair_upper_bound": self.pair_upper_bound,
            "top_buckets": list(self.top_buckets),
        }


def _participant_keys_from_summary_values(values: Sequence[Any], config: BlockingConfig) -> tuple[str, ...]:
    return participant_keys_from_values(
        values,
        email_aliases=config.email_aliases,
        sender_aliases=config.sender_aliases,
    )


def _candidate_date(summary: DocumentSummary):
    if summary.min_sent_at is None:
        return None
    value = summary.min_sent_at
    if hasattr(value, "tzinfo") and value.tzinfo is not None:
        value = value.astimezone().replace(tzinfo=None)
    return value.date()



def _simple_summary_bucket_keys(summary: DocumentSummary, config: BlockingConfig) -> frozenset[str]:
    keys: set[str] = set()
    sent_date = _candidate_date(summary)
    if sent_date is not None:
        keys.add(f"day:{sent_date.isoformat()}")
    for subject in summary.normalized_subjects:
        keys.add(f"subject:{subject}")
    for sender in summary.normalized_senders:
        keys.add(f"sender:{sender}")
    if sent_date is not None and 2 <= len(summary.participant_keys) <= config.participant_pair_bucket_limit:
        for offset_days in range(-config.participant_pair_day_window, config.participant_pair_day_window + 1):
            bucket_date = sent_date + timedelta(days=offset_days)
            for index, left_participant in enumerate(summary.participant_keys):
                for right_participant in summary.participant_keys[index + 1 :]:
                    keys.add(
                        f"participant_pair:{bucket_date.isoformat()}:{left_participant}|{right_participant}"
                    )
    return frozenset(keys)



def _windowed_summary_bucket_keys(summary: DocumentSummary, config: BlockingConfig) -> frozenset[str]:
    keys: set[str] = set()
    sent_date = _candidate_date(summary)
    if sent_date is not None:
        for subject in summary.normalized_subjects:
            for offset_days in range(-config.candidate_day_window, config.candidate_day_window + 1):
                bucket_date = sent_date + timedelta(days=offset_days)
                keys.add(f"subject_day:{bucket_date.isoformat()}:{subject}")
        for sender in summary.normalized_senders:
            keys.add(f"sender_day:{sent_date.isoformat()}:{sender}")
    if sent_date is not None and 2 <= len(summary.participant_keys) <= config.participant_pair_bucket_limit:
        for offset_days in range(-config.participant_pair_day_window, config.participant_pair_day_window + 1):
            bucket_date = sent_date + timedelta(days=offset_days)
            for index, left_participant in enumerate(summary.participant_keys):
                for right_participant in summary.participant_keys[index + 1 :]:
                    keys.add(
                        f"participant_pair:{bucket_date.isoformat()}:{left_participant}|{right_participant}"
                    )
    return frozenset(keys)



def _strategy_stats(
    name: str,
    summaries: Sequence[DocumentSummary],
    config: BlockingConfig,
    *,
    key_fn,
    top_n: int,
) -> BlockingStrategyStats:
    bucket_sizes: Counter[str] = Counter()
    documents_without_keys = 0
    for summary in summaries:
        keys = tuple(key_fn(summary, config))
        if not keys:
            documents_without_keys += 1
            continue
        for key in keys:
            bucket_sizes[key] += 1
    pair_upper_bound = sum(size * (size - 1) // 2 for size in bucket_sizes.values() if size > 1)
    return BlockingStrategyStats(
        name=name,
        document_count=len(summaries),
        documents_without_keys=documents_without_keys,
        bucket_count=len(bucket_sizes),
        paired_bucket_count=sum(1 for size in bucket_sizes.values() if size > 1),
        pair_upper_bound=pair_upper_bound,
        top_buckets=tuple(bucket_sizes.most_common(top_n)),
    )



def _normalized_sender_keys(senders: Sequence[str] | None, config: BlockingConfig) -> tuple[str, ...]:
    normalized: set[str] = set()
    for sender in senders or []:
        value = normalize_sender(
            sender,
            email_aliases=config.email_aliases,
            sender_aliases=config.sender_aliases,
        )
        if value != "unknown":
            normalized.add(value)
    return tuple(sorted(normalized))



def fetch_document_summaries(summary_store: CorpusSummaries, config: BlockingConfig | None = None) -> list[DocumentSummary]:
    """Build document summaries for blocker diagnostics and large-batch partitioning."""

    resolved = config or BlockingConfig()
    summaries: list[DocumentSummary] = []
    for row in summary_store.fetch_document_summary_rows():
        normalized_subjects = tuple(
            sorted({normalize_subject(subject) for subject in row.subjects if normalize_subject(subject)})
        )
        normalized_senders = _normalized_sender_keys(row.senders, resolved)
        participant_keys = _participant_keys_from_summary_values(
            [*row.participant_values, row.account_email],
            resolved,
        )
        summaries.append(
            DocumentSummary(
                doc_id=row.doc_id,
                min_sent_at=row.min_sent_at,
                max_sent_at=row.max_sent_at,
                normalized_subjects=normalized_subjects,
                normalized_senders=normalized_senders,
                participant_keys=participant_keys,
                message_count=row.message_count,
                distinct_day_count=row.distinct_day_count,
                is_promotional=bool(row.is_promotional) if row.is_promotional is not None else False,
            )
        )
    return summaries



def estimate_candidate_pair_budget(
    summary_store: CorpusSummaries,
    config: BlockingConfig | None = None,
    *,
    top_n: int = 20,
) -> dict[str, BlockingStrategyStats]:
    """Estimate metadata-side candidate-pair pressure across coarse blocking strategies."""

    resolved = config or BlockingConfig()
    summaries = fetch_document_summaries(summary_store, resolved)
    return {
        "simple_summary": _strategy_stats(
            "simple_summary",
            summaries,
            resolved,
            key_fn=_simple_summary_bucket_keys,
            top_n=top_n,
        ),
        "windowed_summary": _strategy_stats(
            "windowed_summary",
            summaries,
            resolved,
            key_fn=_windowed_summary_bucket_keys,
            top_n=top_n,
        ),
    }

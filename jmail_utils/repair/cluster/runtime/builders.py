"""Runtime-layer cache builders for scheduled cluster partitions.

This module owns cache orchestration for reusable runtime layers. It consumes
plain heuristic functions and typed layer records; it does not decide cluster
policy or emit final runtime artifacts.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
import json
from time import perf_counter
from typing import Mapping, Sequence

from jmail_utils.core.models import EmailDocument
from jmail_utils.corpus.blocking import DocumentSummary
from jmail_utils.corpus.sanitation import DocumentSanitationDecision
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig, _PreparedDocument
from jmail_utils.repair.cluster.pipeline.partitions import SummaryPartitionPlan
from jmail_utils.repair.cluster.runtime.layers import (
    CandidatePairRecord,
    PairFeatureRecord,
    PreparedDocumentRecord,
    PreparedMessageRecord,
    SanitationDecisionRecord,
    SanitizedMessageRecord,
    candidate_pair_records_from_prepared_documents,
    document_comparisons_from_pair_feature_records,
    documents_from_sanitized_message_records,
    pair_feature_records_from_candidate_pairs,
    prepared_documents_from_records,
    prepared_records_from_documents,
    sanitized_message_records_from_documents,
)
from jmail_utils.repair.cluster.runtime.manifest import LayerManifest, canonical_json, config_hash, selection_hash
from jmail_utils.repair.cluster.runtime.store import ClusterRuntimeCacheStore

SUMMARY_PARTITIONS_LAYER = "summary_partitions"
SANITIZED_DOCUMENTS_LAYER = "sanitized_documents"
PREPARED_DOCUMENTS_LAYER = "prepared_documents"
CANDIDATE_PAIRS_LAYER = "candidate_pairs"
PAIR_FEATURES_LAYER = "pair_features"


@dataclass(frozen=True)
class CachedSummaryPartitionLayer:
    partition_plan: SummaryPartitionPlan
    manifest: LayerManifest


@dataclass(frozen=True)
class CachedSanitizedLayer:
    documents: tuple[EmailDocument, ...]
    decision_records: tuple[SanitationDecisionRecord, ...]
    manifest: LayerManifest

    @property
    def decisions(self) -> dict[str, DocumentSanitationDecision]:
        return {record.original_doc_id: record.to_decision() for record in self.decision_records}


@dataclass(frozen=True)
class CachedPreparedLayer:
    prepared_documents: tuple[_PreparedDocument, ...]
    manifest: LayerManifest


@dataclass(frozen=True)
class CachedCandidatePairLayer:
    records: tuple[CandidatePairRecord, ...]
    manifest: LayerManifest


@dataclass(frozen=True)
class CachedPairFeatureLayer:
    records: tuple[PairFeatureRecord, ...]
    manifest: LayerManifest


@dataclass
class _LayerStats:
    hit_count: int = 0
    miss_count: int = 0
    write_count: int = 0
    rows_read: int = 0
    rows_written: int = 0
    read_s: float = 0.0
    write_s: float = 0.0
    reasons: Counter[str] = field(default_factory=Counter)

    def to_dict(self) -> dict[str, object]:
        return {
            "hit_count": self.hit_count,
            "miss_count": self.miss_count,
            "write_count": self.write_count,
            "rows_read": self.rows_read,
            "rows_written": self.rows_written,
            "read_s": round(self.read_s, 6),
            "write_s": round(self.write_s, 6),
            "reasons": dict(sorted(self.reasons.items())),
        }


class RuntimeCacheStats:
    def __init__(self) -> None:
        self._layers: defaultdict[str, _LayerStats] = defaultdict(_LayerStats)

    def record_lookup(self, layer: str, *, hit: bool, reason: str, elapsed_s: float) -> None:
        stats = self._layers[layer]
        stats.read_s += elapsed_s
        if hit:
            stats.hit_count += 1
        else:
            stats.miss_count += 1
            stats.reasons[str(reason)] += 1

    def record_rows_read(self, layer: str, *, row_count: int, elapsed_s: float) -> None:
        stats = self._layers[layer]
        stats.rows_read += int(row_count)
        stats.read_s += elapsed_s

    def record_write(self, layer: str, *, row_count: int, elapsed_s: float) -> None:
        stats = self._layers[layer]
        stats.write_count += 1
        stats.rows_written += int(row_count)
        stats.write_s += elapsed_s

    def to_dict(self) -> dict[str, object]:
        return {layer: stats.to_dict() for layer, stats in sorted(self._layers.items())}


def _json_layer_text(payload: Mapping[str, object]) -> str:
    return canonical_json(payload) + "\n"


def _load_json_layer(text: str) -> Mapping[str, object]:
    payload = json.loads(text or "{}")
    if not isinstance(payload, Mapping):
        raise ValueError("runtime cache layer content must be a JSON object")
    return payload


def _row_count(payload: Mapping[str, object]) -> int:
    count = 0
    for value in payload.values():
        if isinstance(value, list):
            count += len(value)
    return count


def _partition_selection_hash(*, partition_index: int, doc_ids: Sequence[str]) -> str:
    return selection_hash(
        {
            "partition_index": int(partition_index),
            "doc_ids": tuple(str(doc_id) for doc_id in doc_ids),
        }
    )


def _summary_selection_hash(
    *,
    doc_ids: Sequence[str],
    min_partition_size: int,
    max_partitions: int | None,
) -> str:
    return selection_hash(
        {
            "doc_ids": tuple(str(doc_id) for doc_id in doc_ids),
            "max_partitions": max_partitions,
            "min_partition_size": int(min_partition_size),
        }
    )


def _datetime_text(value: object | None) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _datetime_value(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    return datetime.fromisoformat(text)


def _summary_to_row(summary: DocumentSummary) -> dict[str, object]:
    return {
        "doc_id": summary.doc_id,
        "min_sent_at": _datetime_text(summary.min_sent_at),
        "max_sent_at": _datetime_text(summary.max_sent_at),
        "normalized_subjects_json": canonical_json(summary.normalized_subjects),
        "normalized_senders_json": canonical_json(summary.normalized_senders),
        "participant_keys_json": canonical_json(summary.participant_keys),
        "message_count": int(summary.message_count),
        "distinct_day_count": int(summary.distinct_day_count),
        "is_promotional": bool(summary.is_promotional),
    }


def _load_tuple_json(value: object) -> tuple[str, ...]:
    loaded = json.loads(str(value or "[]"))
    if not isinstance(loaded, list):
        return ()
    return tuple(str(item) for item in loaded)


def _summary_from_row(row: Mapping[str, object]) -> DocumentSummary:
    return DocumentSummary(
        doc_id=str(row["doc_id"]),
        min_sent_at=_datetime_value(row.get("min_sent_at")),
        max_sent_at=_datetime_value(row.get("max_sent_at")),
        normalized_subjects=_load_tuple_json(row.get("normalized_subjects_json")),
        normalized_senders=_load_tuple_json(row.get("normalized_senders_json")),
        participant_keys=_load_tuple_json(row.get("participant_keys_json")),
        message_count=int(row.get("message_count") or 0),
        distinct_day_count=int(row.get("distinct_day_count") or 0),
        is_promotional=bool(row.get("is_promotional")),
    )


def _summary_partition_plan_payload(plan: SummaryPartitionPlan) -> dict[str, object]:
    return {
        "doc_ids": list(plan.doc_ids),
        "partitions": [list(partition) for partition in plan.partitions],
        "document_summaries": [_summary_to_row(summary) for summary in plan.document_summaries],
        "partition_sizes_all": list(plan.partition_sizes_all),
        "singleton_partition_count": int(plan.singleton_partition_count),
        "pair_upper_bound_all": int(plan.pair_upper_bound_all),
        "filtered_partitions": [list(partition) for partition in plan.filtered_partitions],
        "filtered_partition_sizes": list(plan.filtered_partition_sizes),
        "filtered_pair_upper_bound": int(plan.filtered_pair_upper_bound),
    }


def _summary_partition_plan_from_payload(payload: Mapping[str, object]) -> SummaryPartitionPlan:
    summaries_payload = payload.get("document_summaries") or []
    if not isinstance(summaries_payload, list):
        raise ValueError("invalid summary partition cache payload")
    document_summaries = tuple(_summary_from_row(row) for row in summaries_payload)
    partitions = tuple(tuple(str(doc_id) for doc_id in partition) for partition in payload.get("partitions") or [])
    filtered_partitions = tuple(
        tuple(str(doc_id) for doc_id in partition)
        for partition in payload.get("filtered_partitions") or []
    )
    return SummaryPartitionPlan(
        doc_ids=tuple(str(doc_id) for doc_id in payload.get("doc_ids") or []),
        partitions=partitions,
        document_summaries=document_summaries,
        summary_by_doc_id={summary.doc_id: summary for summary in document_summaries},
        partition_sizes_all=tuple(int(value) for value in payload.get("partition_sizes_all") or []),
        singleton_partition_count=int(payload.get("singleton_partition_count") or 0),
        pair_upper_bound_all=int(payload.get("pair_upper_bound_all") or 0),
        filtered_partitions=filtered_partitions,
        filtered_partition_sizes=tuple(int(value) for value in payload.get("filtered_partition_sizes") or []),
        filtered_pair_upper_bound=int(payload.get("filtered_pair_upper_bound") or 0),
    )


class ClusterRuntimeLayerCache:
    def __init__(
        self,
        *,
        store: ClusterRuntimeCacheStore,
        mode: str,
        corpus_fingerprint: str,
        config: MergeConfig,
    ) -> None:
        if mode not in {"off", "read", "write", "read-write"}:
            raise ValueError(f"Unknown cluster cache mode: {mode}")
        self.store = store
        self.mode = mode
        self.corpus_fingerprint = corpus_fingerprint
        self.read_enabled = mode in {"read", "read-write"}
        self.write_enabled = mode in {"write", "read-write"}
        self.stats = RuntimeCacheStats()
        self._summary_partition_config_hash = config_hash(config)
        self._sanitized_config_hash = config_hash({"sanitation_producer_version": 1})
        self._prepared_config_hash = config_hash(config)
        self._candidate_pair_config_hash = config_hash(config)
        self._pair_feature_config_hash = config_hash(config)

    def metrics(self) -> dict[str, object]:
        return self.stats.to_dict()

    def _manifest(
        self,
        *,
        layer: str,
        producer: str,
        producer_version: int,
        partition_index: int,
        doc_ids: Sequence[str],
        input_layer_hashes: Sequence[str] = (),
        config_hash_value: str,
        row_count: int = 0,
        metadata: Mapping[str, object] | None = None,
    ) -> LayerManifest:
        return LayerManifest.create(
            layer=layer,
            producer=producer,
            producer_version=producer_version,
            corpus_fingerprint=self.corpus_fingerprint,
            selection_hash=_partition_selection_hash(partition_index=partition_index, doc_ids=doc_ids),
            input_layer_hashes=input_layer_hashes,
            config_hash=config_hash_value,
            policy_hash=None,
            row_count=row_count,
            content_hash="",
            metadata=metadata,
        )

    def _run_manifest(
        self,
        *,
        layer: str,
        producer: str,
        producer_version: int,
        selection_hash_value: str,
        config_hash_value: str,
        row_count: int = 0,
        metadata: Mapping[str, object] | None = None,
    ) -> LayerManifest:
        return LayerManifest.create(
            layer=layer,
            producer=producer,
            producer_version=producer_version,
            corpus_fingerprint=self.corpus_fingerprint,
            selection_hash=selection_hash_value,
            input_layer_hashes=(),
            config_hash=config_hash_value,
            policy_hash=None,
            row_count=row_count,
            content_hash="",
            metadata=metadata,
        )

    def expected_summary_partition_manifest(
        self,
        *,
        doc_ids: Sequence[str],
        min_partition_size: int,
        max_partitions: int | None,
    ) -> LayerManifest:
        return self._run_manifest(
            layer=SUMMARY_PARTITIONS_LAYER,
            producer="jmail_utils.repair.cluster.runtime.builders.SummaryPartitionLayerBuilder",
            producer_version=1,
            selection_hash_value=_summary_selection_hash(
                doc_ids=doc_ids,
                min_partition_size=min_partition_size,
                max_partitions=max_partitions,
            ),
            config_hash_value=self._summary_partition_config_hash,
        )

    def read_summary_partition_plan(
        self,
        *,
        doc_ids: Sequence[str],
        min_partition_size: int,
        max_partitions: int | None,
    ) -> CachedSummaryPartitionLayer | None:
        if not self.read_enabled:
            return None
        expected = self.expected_summary_partition_manifest(
            doc_ids=doc_ids,
            min_partition_size=min_partition_size,
            max_partitions=max_partitions,
        )
        lookup = self.store.lookup(expected)
        self.stats.record_lookup(SUMMARY_PARTITIONS_LAYER, hit=lookup.hit, reason=lookup.reason, elapsed_s=lookup.read_s)
        if not lookup.hit or lookup.manifest is None:
            return None
        started = perf_counter()
        payload = _load_json_layer(self.store.read_text_layer(lookup.manifest))
        partition_plan = _summary_partition_plan_from_payload(payload)
        self.stats.record_rows_read(
            SUMMARY_PARTITIONS_LAYER,
            row_count=len(partition_plan.document_summaries) + len(partition_plan.partitions),
            elapsed_s=perf_counter() - started,
        )
        return CachedSummaryPartitionLayer(partition_plan=partition_plan, manifest=lookup.manifest)

    def write_summary_partition_plan(
        self,
        *,
        partition_plan: SummaryPartitionPlan,
        min_partition_size: int,
        max_partitions: int | None,
    ) -> LayerManifest | None:
        if not self.write_enabled:
            return None
        payload = _summary_partition_plan_payload(partition_plan)
        row_count = len(partition_plan.document_summaries) + len(partition_plan.partitions)
        expected = self.expected_summary_partition_manifest(
            doc_ids=partition_plan.doc_ids,
            min_partition_size=min_partition_size,
            max_partitions=max_partitions,
        )
        manifest = self._run_manifest(
            layer=expected.layer,
            producer=expected.producer,
            producer_version=expected.producer_version,
            selection_hash_value=expected.selection_hash,
            config_hash_value=expected.config_hash,
            row_count=row_count,
            metadata={
                "partition_count": len(partition_plan.filtered_partitions),
                "loaded_doc_count": len(partition_plan.doc_ids),
            },
        )
        started = perf_counter()
        stored = self.store.write_text_layer(manifest, _json_layer_text(payload), filename="summary_partitions.json")
        self.stats.record_write(SUMMARY_PARTITIONS_LAYER, row_count=row_count, elapsed_s=perf_counter() - started)
        return stored

    def expected_sanitized_manifest(self, *, partition_index: int, doc_ids: Sequence[str]) -> LayerManifest:
        return self._manifest(
            layer=SANITIZED_DOCUMENTS_LAYER,
            producer="jmail_utils.repair.cluster.runtime.builders.SanitizedLayerBuilder",
            producer_version=1,
            partition_index=partition_index,
            doc_ids=doc_ids,
            config_hash_value=self._sanitized_config_hash,
        )

    def expected_prepared_manifest(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        sanitized_manifest: LayerManifest,
    ) -> LayerManifest:
        return self._manifest(
            layer=PREPARED_DOCUMENTS_LAYER,
            producer="jmail_utils.repair.cluster.runtime.builders.PreparedLayerBuilder",
            producer_version=1,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=(sanitized_manifest.content_hash,),
            config_hash_value=self._prepared_config_hash,
        )

    def expected_candidate_pair_manifest(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        prepared_manifest: LayerManifest,
    ) -> LayerManifest:
        return self._manifest(
            layer=CANDIDATE_PAIRS_LAYER,
            producer="jmail_utils.repair.cluster.runtime.builders.CandidatePairLayerBuilder",
            producer_version=1,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=(prepared_manifest.content_hash,),
            config_hash_value=self._candidate_pair_config_hash,
        )

    def expected_pair_feature_manifest(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        prepared_manifest: LayerManifest,
        candidate_pair_manifest: LayerManifest,
    ) -> LayerManifest:
        return self._manifest(
            layer=PAIR_FEATURES_LAYER,
            producer="jmail_utils.repair.cluster.runtime.builders.PairFeatureLayerBuilder",
            producer_version=1,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=(prepared_manifest.content_hash, candidate_pair_manifest.content_hash),
            config_hash_value=self._pair_feature_config_hash,
        )

    def read_sanitized(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
    ) -> CachedSanitizedLayer | None:
        expected = self.expected_sanitized_manifest(partition_index=partition_index, doc_ids=doc_ids)
        return self._read_sanitized(expected)

    def _read_sanitized(self, expected: LayerManifest) -> CachedSanitizedLayer | None:
        if not self.read_enabled:
            return None
        lookup = self.store.lookup(expected)
        self.stats.record_lookup(SANITIZED_DOCUMENTS_LAYER, hit=lookup.hit, reason=lookup.reason, elapsed_s=lookup.read_s)
        if not lookup.hit or lookup.manifest is None:
            return None
        started = perf_counter()
        payload = _load_json_layer(self.store.read_text_layer(lookup.manifest))
        message_rows = payload.get("messages") or []
        decision_rows = payload.get("decisions") or []
        if not isinstance(message_rows, list) or not isinstance(decision_rows, list):
            raise ValueError("invalid sanitized cache payload")
        message_records = tuple(SanitizedMessageRecord.from_row(row) for row in message_rows)
        decision_records = tuple(SanitationDecisionRecord.from_row(row) for row in decision_rows)
        documents = documents_from_sanitized_message_records(message_records)
        self.stats.record_rows_read(
            SANITIZED_DOCUMENTS_LAYER,
            row_count=len(message_records) + len(decision_records),
            elapsed_s=perf_counter() - started,
        )
        return CachedSanitizedLayer(documents=documents, decision_records=decision_records, manifest=lookup.manifest)

    def write_sanitized(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        documents: Sequence[EmailDocument],
        decisions: Mapping[str, DocumentSanitationDecision],
    ) -> LayerManifest | None:
        if not self.write_enabled:
            return None
        message_records = sanitized_message_records_from_documents(documents, partition_index=partition_index)
        decision_records = tuple(SanitationDecisionRecord.from_decision(decision) for decision in decisions.values())
        payload = {
            "messages": [record.to_row() for record in message_records],
            "decisions": [record.to_row() for record in decision_records],
        }
        text = _json_layer_text(payload)
        expected = self.expected_sanitized_manifest(partition_index=partition_index, doc_ids=doc_ids)
        manifest = self._manifest(
            layer=expected.layer,
            producer=expected.producer,
            producer_version=expected.producer_version,
            partition_index=partition_index,
            doc_ids=doc_ids,
            config_hash_value=expected.config_hash,
            row_count=_row_count(payload),
            metadata={
                "sanitized_doc_count": len(documents),
                "sanitized_message_count": len(message_records),
                "sanitation_decision_count": len(decision_records),
            },
        )
        started = perf_counter()
        stored = self.store.write_text_layer(manifest, text, filename="sanitized_documents.json")
        self.stats.record_write(SANITIZED_DOCUMENTS_LAYER, row_count=_row_count(payload), elapsed_s=perf_counter() - started)
        return stored

    def read_prepared(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        sanitized_manifest: LayerManifest,
    ) -> CachedPreparedLayer | None:
        if not self.read_enabled:
            return None
        expected = self.expected_prepared_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            sanitized_manifest=sanitized_manifest,
        )
        lookup = self.store.lookup(expected)
        self.stats.record_lookup(PREPARED_DOCUMENTS_LAYER, hit=lookup.hit, reason=lookup.reason, elapsed_s=lookup.read_s)
        if not lookup.hit or lookup.manifest is None:
            return None
        started = perf_counter()
        payload = _load_json_layer(self.store.read_text_layer(lookup.manifest))
        document_rows = payload.get("documents") or []
        message_rows = payload.get("messages") or []
        if not isinstance(document_rows, list) or not isinstance(message_rows, list):
            raise ValueError("invalid prepared cache payload")
        document_records = tuple(PreparedDocumentRecord.from_row(row) for row in document_rows)
        message_records = tuple(PreparedMessageRecord.from_row(row) for row in message_rows)
        prepared_documents = prepared_documents_from_records(document_records, message_records)
        self.stats.record_rows_read(
            PREPARED_DOCUMENTS_LAYER,
            row_count=len(document_records) + len(message_records),
            elapsed_s=perf_counter() - started,
        )
        return CachedPreparedLayer(prepared_documents=prepared_documents, manifest=lookup.manifest)

    def write_prepared(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        prepared_documents: Sequence[_PreparedDocument],
        sanitized_manifest: LayerManifest,
    ) -> LayerManifest | None:
        if not self.write_enabled:
            return None
        document_records, message_records = prepared_records_from_documents(prepared_documents, partition_index=partition_index)
        payload = {
            "documents": [record.to_row() for record in document_records],
            "messages": [record.to_row() for record in message_records],
        }
        text = _json_layer_text(payload)
        expected = self.expected_prepared_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            sanitized_manifest=sanitized_manifest,
        )
        manifest = self._manifest(
            layer=expected.layer,
            producer=expected.producer,
            producer_version=expected.producer_version,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=expected.input_layer_hashes,
            config_hash_value=expected.config_hash,
            row_count=_row_count(payload),
            metadata={
                "prepared_doc_count": len(document_records),
                "prepared_message_count": len(message_records),
            },
        )
        started = perf_counter()
        stored = self.store.write_text_layer(manifest, text, filename="prepared_documents.json")
        self.stats.record_write(PREPARED_DOCUMENTS_LAYER, row_count=_row_count(payload), elapsed_s=perf_counter() - started)
        return stored

    def read_candidate_pairs(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        prepared_manifest: LayerManifest,
    ) -> CachedCandidatePairLayer | None:
        if not self.read_enabled:
            return None
        expected = self.expected_candidate_pair_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            prepared_manifest=prepared_manifest,
        )
        lookup = self.store.lookup(expected)
        self.stats.record_lookup(CANDIDATE_PAIRS_LAYER, hit=lookup.hit, reason=lookup.reason, elapsed_s=lookup.read_s)
        if not lookup.hit or lookup.manifest is None:
            return None
        started = perf_counter()
        payload = _load_json_layer(self.store.read_text_layer(lookup.manifest))
        rows = payload.get("candidate_pairs") or []
        if not isinstance(rows, list):
            raise ValueError("invalid candidate-pair cache payload")
        records = tuple(CandidatePairRecord.from_row(row) for row in rows)
        self.stats.record_rows_read(CANDIDATE_PAIRS_LAYER, row_count=len(records), elapsed_s=perf_counter() - started)
        return CachedCandidatePairLayer(records=records, manifest=lookup.manifest)

    def write_candidate_pairs(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        records: Sequence[CandidatePairRecord],
        prepared_manifest: LayerManifest,
    ) -> LayerManifest | None:
        if not self.write_enabled:
            return None
        payload = {"candidate_pairs": [record.to_row() for record in records]}
        text = _json_layer_text(payload)
        expected = self.expected_candidate_pair_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            prepared_manifest=prepared_manifest,
        )
        manifest = self._manifest(
            layer=expected.layer,
            producer=expected.producer,
            producer_version=expected.producer_version,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=expected.input_layer_hashes,
            config_hash_value=expected.config_hash,
            row_count=len(records),
        )
        started = perf_counter()
        stored = self.store.write_text_layer(manifest, text, filename="candidate_pairs.json")
        self.stats.record_write(CANDIDATE_PAIRS_LAYER, row_count=len(records), elapsed_s=perf_counter() - started)
        return stored

    def build_candidate_pairs(
        self,
        *,
        partition_index: int,
        prepared_documents: Sequence[_PreparedDocument],
        config: MergeConfig,
    ) -> tuple[CandidatePairRecord, ...]:
        return candidate_pair_records_from_prepared_documents(
            prepared_documents,
            config,
            partition_index=partition_index,
        )

    def read_pair_features(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        prepared_manifest: LayerManifest,
        candidate_pair_manifest: LayerManifest,
    ) -> CachedPairFeatureLayer | None:
        if not self.read_enabled:
            return None
        expected = self.expected_pair_feature_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            prepared_manifest=prepared_manifest,
            candidate_pair_manifest=candidate_pair_manifest,
        )
        lookup = self.store.lookup(expected)
        self.stats.record_lookup(PAIR_FEATURES_LAYER, hit=lookup.hit, reason=lookup.reason, elapsed_s=lookup.read_s)
        if not lookup.hit or lookup.manifest is None:
            return None
        started = perf_counter()
        payload = _load_json_layer(self.store.read_text_layer(lookup.manifest))
        rows = payload.get("pair_features") or []
        if not isinstance(rows, list):
            raise ValueError("invalid pair-feature cache payload")
        records = tuple(PairFeatureRecord.from_row(row) for row in rows)
        self.stats.record_rows_read(PAIR_FEATURES_LAYER, row_count=len(records), elapsed_s=perf_counter() - started)
        return CachedPairFeatureLayer(records=records, manifest=lookup.manifest)

    def write_pair_features(
        self,
        *,
        partition_index: int,
        doc_ids: Sequence[str],
        records: Sequence[PairFeatureRecord],
        prepared_manifest: LayerManifest,
        candidate_pair_manifest: LayerManifest,
    ) -> LayerManifest | None:
        if not self.write_enabled:
            return None
        payload = {"pair_features": [record.to_row() for record in records]}
        text = _json_layer_text(payload)
        expected = self.expected_pair_feature_manifest(
            partition_index=partition_index,
            doc_ids=doc_ids,
            prepared_manifest=prepared_manifest,
            candidate_pair_manifest=candidate_pair_manifest,
        )
        manifest = self._manifest(
            layer=expected.layer,
            producer=expected.producer,
            producer_version=expected.producer_version,
            partition_index=partition_index,
            doc_ids=doc_ids,
            input_layer_hashes=expected.input_layer_hashes,
            config_hash_value=expected.config_hash,
            row_count=len(records),
        )
        started = perf_counter()
        stored = self.store.write_text_layer(manifest, text, filename="pair_features.json")
        self.stats.record_write(PAIR_FEATURES_LAYER, row_count=len(records), elapsed_s=perf_counter() - started)
        return stored

    def build_pair_features(
        self,
        *,
        records: Sequence[CandidatePairRecord],
        prepared_documents: Sequence[_PreparedDocument],
        config: MergeConfig,
    ) -> tuple[PairFeatureRecord, ...]:
        prepared_by_doc_id = {prepared.document.doc_id: prepared for prepared in prepared_documents}
        return pair_feature_records_from_candidate_pairs(records, prepared_by_doc_id, config)

    def comparisons_from_pair_features(
        self,
        records: Sequence[PairFeatureRecord],
        config: MergeConfig,
    ) -> tuple[DocumentComparison, ...]:
        return document_comparisons_from_pair_feature_records(records, config)


__all__ = [
    "CANDIDATE_PAIRS_LAYER",
    "PAIR_FEATURES_LAYER",
    "PREPARED_DOCUMENTS_LAYER",
    "SANITIZED_DOCUMENTS_LAYER",
    "SUMMARY_PARTITIONS_LAYER",
    "CachedCandidatePairLayer",
    "CachedPairFeatureLayer",
    "CachedPreparedLayer",
    "CachedSanitizedLayer",
    "CachedSummaryPartitionLayer",
    "ClusterRuntimeLayerCache",
    "RuntimeCacheStats",
]

"""Merge configuration setup for the linked-cluster pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from time import perf_counter
from typing import Mapping

from jmail_utils.repair.cluster.artifacts import write_json
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.runtime.manifest import LayerManifest, canonical_json, config_hash, file_sha256, selection_hash
from jmail_utils.repair.cluster.runtime.store import ClusterRuntimeCacheStore
from jmail_utils.repair.entities.resolution import load_safe_alias_maps_from_entity_mapping_table

SAFE_ALIAS_MAPS_LAYER = "safe_alias_maps"
SAFE_ALIAS_REPORT_FIELDS = (
    "input_row_count",
    "added_email_aliases",
    "added_sender_aliases",
    "rejected_conflicting_email_aliases",
    "rejected_conflicting_sender_aliases",
    "rejected_unsafe_email_aliases",
    "rejected_unsafe_sender_aliases",
    "rejected_low_support_email_aliases",
    "rejected_low_support_sender_aliases",
)


@dataclass(frozen=True)
class ClusterPipelineMergeSetup:
    config: MergeConfig
    alias_report: dict[str, object]
    safe_alias_report_json: Path | None
    cache_layers: Mapping[str, object] = field(default_factory=dict)


def _safe_alias_metrics(
    *,
    hit_count: int = 0,
    miss_count: int = 0,
    write_count: int = 0,
    rows_read: int = 0,
    rows_written: int = 0,
    read_s: float = 0.0,
    write_s: float = 0.0,
    reason: str = "",
) -> dict[str, object]:
    reasons = {reason: miss_count} if reason and miss_count else {}
    return {
        SAFE_ALIAS_MAPS_LAYER: {
            "hit_count": int(hit_count),
            "miss_count": int(miss_count),
            "write_count": int(write_count),
            "rows_read": int(rows_read),
            "rows_written": int(rows_written),
            "read_s": round(float(read_s), 6),
            "write_s": round(float(write_s), 6),
            "reasons": reasons,
        }
    }


def _safe_alias_manifest(mapping_table: str | Path, *, min_occurrences: int) -> LayerManifest:
    mapping_path = Path(mapping_table).expanduser().resolve()
    return LayerManifest.create(
        layer=SAFE_ALIAS_MAPS_LAYER,
        producer="jmail_utils.repair.cluster.pipeline.config.SafeAliasMapBuilder",
        producer_version=1,
        corpus_fingerprint=f"mapping-sha256:{file_sha256(mapping_path)}",
        selection_hash=selection_hash(
            {
                "mapping_table_name": mapping_path.name,
                "min_occurrences": int(min_occurrences),
            }
        ),
        input_layer_hashes=(),
        config_hash=config_hash({"safe_alias_producer_version": 1}),
        policy_hash=None,
        row_count=0,
        content_hash="",
    )


def _safe_alias_payload(
    *,
    email_aliases: Mapping[str, str],
    sender_aliases: Mapping[str, str],
    alias_report: Mapping[str, object],
) -> dict[str, object]:
    return {
        "email_aliases": dict(sorted(email_aliases.items())),
        "sender_aliases": dict(sorted(sender_aliases.items())),
        "alias_report": dict(alias_report),
    }


def _ordered_safe_alias_report(alias_report: Mapping[str, object]) -> dict[str, object]:
    ordered = {field: alias_report[field] for field in SAFE_ALIAS_REPORT_FIELDS if field in alias_report}
    for key, value in alias_report.items():
        if key not in ordered:
            ordered[str(key)] = value
    return ordered


def _read_safe_alias_cache(
    store: ClusterRuntimeCacheStore,
    expected: LayerManifest,
) -> tuple[dict[str, str], dict[str, str], dict[str, object], dict[str, object]] | None:
    lookup = store.lookup(expected)
    if not lookup.hit or lookup.manifest is None:
        return None
    started = perf_counter()
    payload = json.loads(store.read_text_layer(lookup.manifest))
    if not isinstance(payload, dict):
        raise ValueError("invalid safe-alias cache payload")
    email_aliases = {str(key): str(value) for key, value in dict(payload.get("email_aliases") or {}).items()}
    sender_aliases = {str(key): str(value) for key, value in dict(payload.get("sender_aliases") or {}).items()}
    alias_report = _ordered_safe_alias_report(dict(payload.get("alias_report") or {}))
    rows_read = len(email_aliases) + len(sender_aliases)
    metrics = _safe_alias_metrics(
        hit_count=1,
        rows_read=rows_read,
        read_s=lookup.read_s + (perf_counter() - started),
    )
    return email_aliases, sender_aliases, alias_report, metrics


def _write_safe_alias_cache(
    store: ClusterRuntimeCacheStore,
    expected: LayerManifest,
    *,
    email_aliases: Mapping[str, str],
    sender_aliases: Mapping[str, str],
    alias_report: Mapping[str, object],
) -> dict[str, object]:
    payload = _safe_alias_payload(
        email_aliases=email_aliases,
        sender_aliases=sender_aliases,
        alias_report=alias_report,
    )
    row_count = len(email_aliases) + len(sender_aliases)
    manifest = LayerManifest.create(
        layer=expected.layer,
        producer=expected.producer,
        producer_version=expected.producer_version,
        corpus_fingerprint=expected.corpus_fingerprint,
        selection_hash=expected.selection_hash,
        input_layer_hashes=expected.input_layer_hashes,
        config_hash=expected.config_hash,
        policy_hash=None,
        row_count=row_count,
        content_hash="",
        metadata={"alias_report": dict(alias_report)},
    )
    started = perf_counter()
    store.write_text_layer(manifest, canonical_json(payload) + "\n", filename="safe_alias_maps.json")
    return _safe_alias_metrics(write_count=1, rows_written=row_count, write_s=perf_counter() - started)


def load_cluster_pipeline_merge_setup(
    *,
    mapping_table: str | Path | None,
    destination: str | Path,
    min_safe_alias_occurrences: int = 2,
    cache_store: ClusterRuntimeCacheStore | None = None,
    cache_mode: str = "off",
) -> ClusterPipelineMergeSetup:
    """Return merge config plus optional safe-alias report for a pipeline run."""

    if mapping_table is None:
        return ClusterPipelineMergeSetup(
            config=MergeConfig(),
            alias_report={},
            safe_alias_report_json=None,
        )

    min_occurrences = max(1, int(min_safe_alias_occurrences))
    read_enabled = cache_store is not None and cache_mode in {"read", "read-write"}
    write_enabled = cache_store is not None and cache_mode in {"write", "read-write"}
    expected = _safe_alias_manifest(mapping_table, min_occurrences=min_occurrences) if cache_store is not None else None
    cache_layers: dict[str, object] = {}
    cached = _read_safe_alias_cache(cache_store, expected) if read_enabled and expected is not None else None
    if cached is not None:
        email_aliases, sender_aliases, alias_report, cache_layers = cached
    else:
        read_s = 0.0
        reason = ""
        if read_enabled and cache_store is not None and expected is not None:
            lookup = cache_store.lookup(expected)
            read_s = lookup.read_s
            reason = lookup.reason
        email_aliases, sender_aliases, report = load_safe_alias_maps_from_entity_mapping_table(
            mapping_table,
            min_occurrences=min_occurrences,
        )
        alias_report = _ordered_safe_alias_report(report.to_row())
        if read_enabled:
            cache_layers = _safe_alias_metrics(miss_count=1, read_s=read_s, reason=reason or "miss")
        if write_enabled and cache_store is not None and expected is not None:
            write_metrics = _write_safe_alias_cache(
                cache_store,
                expected,
                email_aliases=email_aliases,
                sender_aliases=sender_aliases,
                alias_report=alias_report,
            )
            if cache_layers:
                layer = dict(cache_layers[SAFE_ALIAS_MAPS_LAYER])
                write_layer = write_metrics[SAFE_ALIAS_MAPS_LAYER]
                layer["write_count"] = write_layer["write_count"]
                layer["rows_written"] = write_layer["rows_written"]
                layer["write_s"] = write_layer["write_s"]
                cache_layers = {SAFE_ALIAS_MAPS_LAYER: layer}
            else:
                cache_layers = write_metrics
    safe_alias_report_json = Path(destination).expanduser().resolve() / "safe_alias_report.json"
    write_json(safe_alias_report_json, alias_report)
    return ClusterPipelineMergeSetup(
        config=MergeConfig(email_aliases=email_aliases, sender_aliases=sender_aliases),
        alias_report=alias_report,
        safe_alias_report_json=safe_alias_report_json,
        cache_layers=cache_layers,
    )


__all__ = ["ClusterPipelineMergeSetup", "SAFE_ALIAS_MAPS_LAYER", "load_cluster_pipeline_merge_setup"]

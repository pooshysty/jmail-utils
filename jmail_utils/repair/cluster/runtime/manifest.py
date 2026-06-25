"""Stable manifest and hash helpers for cluster runtime layers.

This module owns deterministic serialization for cache keys and layer
manifests. It consumes primitive values, dataclass configs, and paths. It does
not inspect clustering heuristics or decide whether cache contents are valid.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import date, datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from jmail_utils.repair.cluster.heuristics.models import ClusterPolicy


LAYER_MANIFEST_SCHEMA_VERSION = 1


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        if value == float("inf") or value == float("-inf") or value != value:
            raise ValueError(f"non-finite float is not canonical JSON serializable: {value!r}")
        return value
    if isinstance(value, Path):
        return str(value.expanduser().resolve())
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, timedelta):
        return {"seconds": value.total_seconds()}
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {
            str(key): _jsonable(value[key])
            for key in sorted(value.keys(), key=lambda item: str(item))
        }
    if isinstance(value, (set, frozenset)):
        materialized = [_jsonable(item) for item in value]
        return sorted(materialized, key=lambda item: canonical_json(item))
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    raise TypeError(f"value of type {type(value).__name__} is not canonical JSON serializable")


def canonical_json(value: Any) -> str:
    """Serialize a value to stable compact JSON."""

    return json.dumps(
        _jsonable(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def stable_hash(value: Any) -> str:
    """Return a SHA-256 hash of a value's canonical JSON representation."""

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_sha256(path: str | Path, *, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).expanduser().resolve().open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def corpus_fingerprint(path: str | Path) -> str:
    """Return a content fingerprint for a corpus parquet file."""

    return f"sha256:{file_sha256(path)}"


def _dataclass_payload(config: object, selected_fields: Iterable[str] | None) -> dict[str, Any]:
    if not is_dataclass(config) or isinstance(config, type):
        raise TypeError("config_hash expects a dataclass instance or a mapping")
    available = {field.name for field in fields(config)}
    names = tuple(sorted(available if selected_fields is None else set(selected_fields)))
    missing = tuple(name for name in names if name not in available)
    if missing:
        raise ValueError(f"unknown config fields: {', '.join(missing)}")
    return {name: getattr(config, name) for name in names}


def config_hash(config: object, *, selected_fields: Iterable[str] | None = None) -> str:
    """Hash a full config or an explicit config-field subset."""

    if isinstance(config, Mapping):
        if selected_fields is None:
            payload = dict(config)
        else:
            names = tuple(sorted(set(selected_fields)))
            missing = tuple(name for name in names if name not in config)
            if missing:
                raise ValueError(f"unknown config fields: {', '.join(missing)}")
            payload = {name: config[name] for name in names}
        return stable_hash(payload)
    return stable_hash(_dataclass_payload(config, selected_fields))


def selection_hash(selection: Mapping[str, object] | None = None, **options: object) -> str:
    """Hash run-selection options such as limits, filters, and dispatch flags."""

    payload: dict[str, object] = {}
    if selection:
        payload.update(selection)
    payload.update(options)
    return stable_hash(payload)


def policy_hash(policy: ClusterPolicy | Mapping[str, object] | None) -> str | None:
    if policy is None:
        return None
    if isinstance(policy, Mapping):
        return stable_hash(policy)
    return stable_hash(
        {
            "attach_low_information_singletons": policy.attach_low_information_singletons,
            "name": policy.name,
            "union_reasons": sorted(policy.union_reasons),
        }
    )


def layer_identity_hash(payload: Mapping[str, object]) -> str:
    """Hash the fields that identify reusable layer inputs."""

    return stable_hash(payload)


@dataclass(frozen=True)
class LayerManifest:
    schema_version: int
    layer: str
    producer: str
    producer_version: int
    corpus_fingerprint: str
    selection_hash: str
    input_layer_hashes: tuple[str, ...]
    config_hash: str
    policy_hash: str | None
    created_at_utc: str
    row_count: int
    content_hash: str
    metadata: Mapping[str, object] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        layer: str,
        producer: str,
        producer_version: int,
        corpus_fingerprint: str,
        selection_hash: str,
        input_layer_hashes: Iterable[str] = (),
        config_hash: str,
        policy_hash: str | None = None,
        row_count: int,
        content_hash: str,
        created_at_utc: str | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> "LayerManifest":
        return cls(
            schema_version=LAYER_MANIFEST_SCHEMA_VERSION,
            layer=layer,
            producer=producer,
            producer_version=int(producer_version),
            corpus_fingerprint=corpus_fingerprint,
            selection_hash=selection_hash,
            input_layer_hashes=tuple(input_layer_hashes),
            config_hash=config_hash,
            policy_hash=policy_hash,
            created_at_utc=created_at_utc or _utc_now_iso(),
            row_count=int(row_count),
            content_hash=content_hash,
            metadata=dict(metadata or {}),
        )

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> "LayerManifest":
        schema_version = int(payload.get("schema_version", 0))
        if schema_version != LAYER_MANIFEST_SCHEMA_VERSION:
            raise ValueError(f"unsupported layer manifest schema_version: {schema_version}")
        return cls(
            schema_version=schema_version,
            layer=str(payload["layer"]),
            producer=str(payload["producer"]),
            producer_version=int(payload["producer_version"]),
            corpus_fingerprint=str(payload["corpus_fingerprint"]),
            selection_hash=str(payload["selection_hash"]),
            input_layer_hashes=tuple(str(value) for value in payload.get("input_layer_hashes", ())),
            config_hash=str(payload["config_hash"]),
            policy_hash=(None if payload.get("policy_hash") is None else str(payload["policy_hash"])),
            created_at_utc=str(payload["created_at_utc"]),
            row_count=int(payload["row_count"]),
            content_hash=str(payload["content_hash"]),
            metadata=dict(payload.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "layer": self.layer,
            "producer": self.producer,
            "producer_version": self.producer_version,
            "corpus_fingerprint": self.corpus_fingerprint,
            "selection_hash": self.selection_hash,
            "input_layer_hashes": list(self.input_layer_hashes),
            "config_hash": self.config_hash,
            "policy_hash": self.policy_hash,
            "created_at_utc": self.created_at_utc,
            "row_count": self.row_count,
            "content_hash": self.content_hash,
            "metadata": dict(self.metadata),
        }

    @property
    def identity_hash(self) -> str:
        return layer_identity_hash(
            {
                "schema_version": self.schema_version,
                "layer": self.layer,
                "producer": self.producer,
                "producer_version": self.producer_version,
                "corpus_fingerprint": self.corpus_fingerprint,
                "selection_hash": self.selection_hash,
                "input_layer_hashes": self.input_layer_hashes,
                "config_hash": self.config_hash,
                "policy_hash": self.policy_hash,
            }
        )

    @property
    def manifest_hash(self) -> str:
        return stable_hash(self.to_dict())


__all__ = [
    "LAYER_MANIFEST_SCHEMA_VERSION",
    "LayerManifest",
    "canonical_json",
    "config_hash",
    "corpus_fingerprint",
    "file_sha256",
    "layer_identity_hash",
    "policy_hash",
    "selection_hash",
    "stable_hash",
]

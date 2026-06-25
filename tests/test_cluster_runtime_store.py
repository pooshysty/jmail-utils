from __future__ import annotations

from pathlib import Path

import pytest

from jmail_utils.repair.cluster.runtime.manifest import LayerManifest
from jmail_utils.repair.cluster.runtime.store import (
    CacheLayerMetrics,
    ClusterRuntimeCacheStore,
    atomic_write_bytes,
)
import jmail_utils.repair.cluster.runtime.store as store_module


def _manifest(*, config_hash: str = "config", selection_hash: str = "selection") -> LayerManifest:
    return LayerManifest.create(
        layer="prepared_documents",
        producer="tests.PreparedLayerBuilder",
        producer_version=1,
        corpus_fingerprint="sha256:corpus",
        selection_hash=selection_hash,
        input_layer_hashes=("sanitized",),
        config_hash=config_hash,
        policy_hash=None,
        row_count=3,
        content_hash="",
        created_at_utc="2026-06-07T00:00:00Z",
    )


def test_store_writes_validates_and_reads_text_layer(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")
    manifest = _manifest()

    stored = store.write_text_layer(manifest, '{"rows":[1,2,3]}\n')
    lookup = store.lookup(manifest)

    assert lookup.hit is True
    assert lookup.reason == "hit"
    assert lookup.manifest == stored
    assert lookup.manifest is not None
    assert lookup.manifest.content_hash.startswith("sha256:")
    assert lookup.manifest.metadata["content_file"] == "data.json"
    assert store.read_text_layer(stored) == '{"rows":[1,2,3]}\n'


def test_lookup_reports_missing_manifest_for_unbuilt_layer(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")

    lookup = store.lookup(_manifest())

    assert lookup.hit is False
    assert lookup.reason == "missing_manifest"
    assert lookup.manifest is None


def test_lookup_rejects_stale_layer_identity(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")
    store.write_text_layer(_manifest(config_hash="old-config"), "old")

    lookup = store.lookup(_manifest(config_hash="new-config"))

    assert lookup.hit is False
    assert lookup.reason == "missing_manifest"


def test_lookup_rejects_invalid_manifest_json(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")
    manifest = _manifest()
    paths = store.paths_for_manifest(manifest)
    paths.layer_dir.mkdir(parents=True)
    paths.manifest_json.write_text("{not json", encoding="utf-8")

    lookup = store.lookup(manifest)

    assert lookup.hit is False
    assert lookup.reason == "invalid_manifest"


def test_lookup_rejects_content_hash_mismatch(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")
    manifest = _manifest()
    stored = store.write_text_layer(manifest, "original")
    store.paths_for_manifest(stored).content_path("data.json").write_text("corrupt", encoding="utf-8")

    lookup = store.lookup(manifest)

    assert lookup.hit is False
    assert lookup.reason == "content_hash_mismatch"
    assert lookup.manifest == stored


def test_lookup_rejects_missing_content_file(tmp_path: Path) -> None:
    store = ClusterRuntimeCacheStore(tmp_path / "cache")
    manifest = _manifest()
    stored = store.write_text_layer(manifest, "original")
    store.paths_for_manifest(stored).content_path("data.json").unlink()

    lookup = store.lookup(manifest)

    assert lookup.hit is False
    assert lookup.reason == "missing_content"


def test_atomic_write_failure_does_not_leave_valid_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "cache" / "manifest.json"

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(store_module.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        atomic_write_bytes(target, b'{"valid":true}\n')

    assert not target.exists()
    assert list(target.parent.glob(".manifest.json.*.tmp")) == []


def test_cache_layer_metrics_shape() -> None:
    metrics = CacheLayerMetrics(
        hit=False,
        key="abc",
        row_count=12,
        read_s=0.1234567,
        write_s=0.2,
        reason="missing_manifest",
    )

    assert metrics.to_dict() == {
        "hit": False,
        "key": "abc",
        "row_count": 12,
        "read_s": 0.123457,
        "write_s": 0.2,
        "reason": "missing_manifest",
    }

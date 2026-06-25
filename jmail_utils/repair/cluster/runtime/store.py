"""Cache-store primitives for cluster runtime layers.

This module owns cache paths, atomic writes, manifest loading, and content
validation. It does not build runtime layers or decide clustering behavior.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter
from typing import Mapping

from jmail_utils.repair.cluster.runtime.manifest import LayerManifest, canonical_json, file_sha256


DEFAULT_CLUSTER_CACHE_DIR = Path("state/cluster_cache")
DEFAULT_CONTENT_FILE = "data.json"


def _sha256_content_hash(path: str | Path) -> str:
    return f"sha256:{file_sha256(path)}"


def _fsync_parent(path: Path) -> None:
    try:
        directory_fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def atomic_write_bytes(path: str | Path, data: bytes) -> Path:
    """Write bytes atomically in the target directory."""

    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
        _fsync_parent(target)
        return target
    except BaseException:
        if temp_path is not None and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise


def atomic_write_text(path: str | Path, text: str) -> Path:
    return atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: str | Path, payload: Mapping[str, object]) -> Path:
    return atomic_write_text(path, canonical_json(payload) + "\n")


@dataclass(frozen=True)
class CacheLayerPaths:
    layer_dir: Path
    manifest_json: Path

    def content_path(self, filename: str = DEFAULT_CONTENT_FILE) -> Path:
        return self.layer_dir / filename


@dataclass(frozen=True)
class CacheLookup:
    hit: bool
    reason: str
    manifest: LayerManifest | None
    paths: CacheLayerPaths
    read_s: float


@dataclass(frozen=True)
class CacheLayerMetrics:
    hit: bool
    key: str
    row_count: int
    read_s: float
    write_s: float
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "hit": self.hit,
            "key": self.key,
            "row_count": self.row_count,
            "read_s": round(float(self.read_s), 6),
            "write_s": round(float(self.write_s), 6),
            "reason": self.reason,
        }


class ClusterRuntimeCacheStore:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or DEFAULT_CLUSTER_CACHE_DIR).expanduser().resolve()

    def paths_for(self, layer: str, identity_hash: str) -> CacheLayerPaths:
        layer_dir = self.root / layer / identity_hash
        return CacheLayerPaths(layer_dir=layer_dir, manifest_json=layer_dir / "manifest.json")

    def paths_for_manifest(self, manifest: LayerManifest) -> CacheLayerPaths:
        return self.paths_for(manifest.layer, manifest.identity_hash)

    def lookup(self, expected: LayerManifest) -> CacheLookup:
        started = perf_counter()
        paths = self.paths_for_manifest(expected)
        if not paths.manifest_json.exists():
            return CacheLookup(False, "missing_manifest", None, paths, perf_counter() - started)
        try:
            payload = json.loads(paths.manifest_json.read_text(encoding="utf-8"))
            manifest = LayerManifest.from_dict(payload)
        except Exception:
            return CacheLookup(False, "invalid_manifest", None, paths, perf_counter() - started)
        if manifest.identity_hash != expected.identity_hash:
            return CacheLookup(False, "identity_mismatch", manifest, paths, perf_counter() - started)

        content_file = str(manifest.metadata.get("content_file") or "")
        if content_file:
            content_path = paths.content_path(content_file)
            if not content_path.exists():
                return CacheLookup(False, "missing_content", manifest, paths, perf_counter() - started)
            if _sha256_content_hash(content_path) != manifest.content_hash:
                return CacheLookup(False, "content_hash_mismatch", manifest, paths, perf_counter() - started)

        return CacheLookup(True, "hit", manifest, paths, perf_counter() - started)

    def write_manifest(self, manifest: LayerManifest) -> Path:
        paths = self.paths_for_manifest(manifest)
        return atomic_write_json(paths.manifest_json, manifest.to_dict())

    def write_text_layer(
        self,
        manifest: LayerManifest,
        text: str,
        *,
        filename: str = DEFAULT_CONTENT_FILE,
        metadata: Mapping[str, object] | None = None,
    ) -> LayerManifest:
        paths = self.paths_for_manifest(manifest)
        content_path = paths.content_path(filename)
        atomic_write_text(content_path, text)
        next_metadata = {
            **dict(manifest.metadata),
            **dict(metadata or {}),
            "content_file": filename,
        }
        stored_manifest = replace(
            manifest,
            content_hash=_sha256_content_hash(content_path),
            metadata=next_metadata,
        )
        self.write_manifest(stored_manifest)
        return stored_manifest

    def read_text_layer(self, manifest: LayerManifest, *, filename: str | None = None) -> str:
        paths = self.paths_for_manifest(manifest)
        content_file = filename or str(manifest.metadata.get("content_file") or DEFAULT_CONTENT_FILE)
        return paths.content_path(content_file).read_text(encoding="utf-8")


__all__ = [
    "DEFAULT_CLUSTER_CACHE_DIR",
    "DEFAULT_CONTENT_FILE",
    "CacheLayerMetrics",
    "CacheLayerPaths",
    "CacheLookup",
    "ClusterRuntimeCacheStore",
    "atomic_write_bytes",
    "atomic_write_json",
    "atomic_write_text",
]

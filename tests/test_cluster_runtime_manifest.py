from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import SCOPED_THREAD_POLICY
from jmail_utils.repair.cluster.runtime.manifest import (
    LAYER_MANIFEST_SCHEMA_VERSION,
    LayerManifest,
    canonical_json,
    config_hash,
    corpus_fingerprint,
    policy_hash,
    selection_hash,
    stable_hash,
)


def test_canonical_json_and_hash_are_independent_of_mapping_order() -> None:
    left = {"b": [3, 2], "a": {"z": True, "x": None}}
    right = {"a": {"x": None, "z": True}, "b": [3, 2]}

    assert canonical_json(left) == canonical_json(right)
    assert stable_hash(left) == stable_hash(right)


def test_corpus_fingerprint_uses_file_content(tmp_path: Path) -> None:
    first = tmp_path / "first.parquet"
    second = tmp_path / "second.parquet"
    first.write_bytes(b"same corpus bytes")
    second.write_bytes(b"same corpus bytes")

    assert corpus_fingerprint(first) == corpus_fingerprint(second)

    second.write_bytes(b"different corpus bytes")

    assert corpus_fingerprint(first) != corpus_fingerprint(second)
    assert corpus_fingerprint(first).startswith("sha256:")


def test_config_hash_changes_for_relevant_config_field() -> None:
    base = MergeConfig()
    changed = replace(base, strong_document_overlap=base.strong_document_overlap + 0.01)

    assert config_hash(base) != config_hash(changed)


def test_config_hash_subset_ignores_irrelevant_config_fields() -> None:
    base = MergeConfig()
    changed_irrelevant = replace(base, strong_document_overlap=base.strong_document_overlap + 0.01)
    changed_relevant = replace(base, same_thread_window=timedelta(days=9))
    selected_fields = ("same_thread_window",)

    assert config_hash(base, selected_fields=selected_fields) == config_hash(
        changed_irrelevant,
        selected_fields=selected_fields,
    )
    assert config_hash(base, selected_fields=selected_fields) != config_hash(
        changed_relevant,
        selected_fields=selected_fields,
    )


def test_config_hash_rejects_unknown_subset_field() -> None:
    with pytest.raises(ValueError, match="unknown config fields"):
        config_hash(MergeConfig(), selected_fields=("not_a_real_field",))


def test_selection_hash_is_stable_for_option_order() -> None:
    assert selection_hash({"limit_docs": 20_000, "workers": 1}) == selection_hash(
        {"workers": 1, "limit_docs": 20_000}
    )


def test_policy_hash_captures_policy_shape() -> None:
    assert policy_hash(SCOPED_THREAD_POLICY) == policy_hash(
        {
            "name": SCOPED_THREAD_POLICY.name,
            "union_reasons": sorted(SCOPED_THREAD_POLICY.union_reasons),
            "attach_low_information_singletons": SCOPED_THREAD_POLICY.attach_low_information_singletons,
        }
    )


def test_layer_manifest_round_trips_and_identity_ignores_observation_fields() -> None:
    first = LayerManifest.create(
        layer="prepared_documents",
        producer="tests.PreparedLayerBuilder",
        producer_version=1,
        corpus_fingerprint="sha256:corpus",
        selection_hash="selection",
        input_layer_hashes=("sanitized",),
        config_hash="config",
        policy_hash=None,
        created_at_utc="2026-06-07T00:00:00Z",
        row_count=10,
        content_hash="content",
        metadata={"path": "prepared.parquet"},
    )
    second = LayerManifest.create(
        layer="prepared_documents",
        producer="tests.PreparedLayerBuilder",
        producer_version=1,
        corpus_fingerprint="sha256:corpus",
        selection_hash="selection",
        input_layer_hashes=("sanitized",),
        config_hash="config",
        policy_hash=None,
        created_at_utc="2026-06-08T00:00:00Z",
        row_count=99,
        content_hash="different-content",
        metadata={"path": "other.parquet"},
    )

    assert LayerManifest.from_dict(first.to_dict()) == first
    assert first.to_dict()["schema_version"] == LAYER_MANIFEST_SCHEMA_VERSION
    assert first.identity_hash == second.identity_hash
    assert first.manifest_hash != second.manifest_hash


def test_layer_manifest_rejects_unknown_schema_version() -> None:
    payload = LayerManifest.create(
        layer="candidate_pairs",
        producer="tests.CandidatePairLayerBuilder",
        producer_version=1,
        corpus_fingerprint="sha256:corpus",
        selection_hash="selection",
        config_hash="config",
        row_count=0,
        content_hash="empty",
    ).to_dict()
    payload["schema_version"] = 999

    with pytest.raises(ValueError, match="unsupported layer manifest schema_version"):
        LayerManifest.from_dict(payload)

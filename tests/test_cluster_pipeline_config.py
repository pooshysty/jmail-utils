from __future__ import annotations

import json
from pathlib import Path

from jmail_utils.repair.cluster.heuristics.models import MergeConfig
import jmail_utils.repair.cluster.pipeline.config as config_mod
from jmail_utils.repair.cluster.pipeline.config import load_cluster_pipeline_merge_setup
from jmail_utils.repair.cluster.runtime.store import ClusterRuntimeCacheStore
from jmail_utils.search.contacts.tables import write_entity_table_records


def _write_mapping_table(path: Path) -> None:
    write_entity_table_records(
        path,
        [
            {
                "resolved_canonical_name": "Jeffrey Epstein",
                "resolved_canonical_email": "jeevacation@gmail.com",
                "canonical_name": "Jeffrey Epstein",
                "canonical_email": "jeevacation@gmail.com",
                "raw_contact": "Jeffre Epstein <jjeevacation@gmail.com>",
                "display_name": "Jeffre Epstein",
                "observed_email": "jjeevacation@gmail.com",
                "occurrences": 3,
                "is_active": "yes",
            }
        ],
        record_type="entity_group_resolved_mapping",
    )


def test_load_cluster_pipeline_merge_setup_without_mapping_has_empty_report(tmp_path: Path) -> None:
    setup = load_cluster_pipeline_merge_setup(
        mapping_table=None,
        destination=tmp_path,
        min_safe_alias_occurrences=2,
    )

    assert setup.alias_report == {}
    assert setup.safe_alias_report_json is None
    assert setup.config.email_aliases == MergeConfig().email_aliases
    assert setup.config.sender_aliases == MergeConfig().sender_aliases
    assert not (tmp_path / "safe_alias_report.json").exists()


def test_load_cluster_pipeline_merge_setup_loads_safe_aliases_and_writes_report(tmp_path: Path) -> None:
    mapping_table = tmp_path / "maps" / "entity_group_resolved_mapping.jsonl"
    _write_mapping_table(mapping_table)

    setup = load_cluster_pipeline_merge_setup(
        mapping_table=mapping_table,
        destination=tmp_path / "out",
        min_safe_alias_occurrences=2,
    )

    assert setup.config.email_aliases["jjeevacation@gmail.com"] == "jeevacation@gmail.com"
    assert setup.config.sender_aliases["jeffre epstein"] == "jeffrey epstein"
    assert setup.safe_alias_report_json == (tmp_path / "out" / "safe_alias_report.json").resolve()
    assert setup.alias_report["input_row_count"] == 1
    assert json.loads(setup.safe_alias_report_json.read_text(encoding="utf-8")) == setup.alias_report


def test_load_cluster_pipeline_merge_setup_reuses_safe_alias_cache(tmp_path: Path, monkeypatch) -> None:
    mapping_table = tmp_path / "maps" / "entity_group_resolved_mapping.jsonl"
    _write_mapping_table(mapping_table)
    store = ClusterRuntimeCacheStore(tmp_path / "cache")

    cold = load_cluster_pipeline_merge_setup(
        mapping_table=mapping_table,
        destination=tmp_path / "cold-out",
        min_safe_alias_occurrences=2,
        cache_store=store,
        cache_mode="read-write",
    )

    def fail_loader(*args, **kwargs):
        raise AssertionError("safe alias table loader should not run on cache hit")

    monkeypatch.setattr(config_mod, "load_safe_alias_maps_from_entity_mapping_table", fail_loader)

    warm = load_cluster_pipeline_merge_setup(
        mapping_table=mapping_table,
        destination=tmp_path / "warm-out",
        min_safe_alias_occurrences=2,
        cache_store=store,
        cache_mode="read-write",
    )

    assert cold.config.email_aliases == warm.config.email_aliases
    assert cold.config.sender_aliases == warm.config.sender_aliases
    assert warm.cache_layers["safe_alias_maps"]["hit_count"] == 1
    assert json.loads(warm.safe_alias_report_json.read_text(encoding="utf-8")) == cold.alias_report

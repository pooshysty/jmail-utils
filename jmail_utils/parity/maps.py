"""Runtime map parity orchestration.

This module owns rebuilding participant and linked-cluster runtime maps from parquet, then comparing them to references. It consumes real parquet data and checked-in maps, writing temporary artifacts and reports. It does not change reference maps."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import logging
from pathlib import Path
import tempfile
from time import perf_counter
from typing import Any

from jmail_utils.core.artifacts import DEFAULT_LINKED_DOCUMENT_CLUSTERS, pipe_join
from jmail_utils.repair.entities.group import build_entity_tables, write_entity_tables
from jmail_utils.repair.entities.resolution import export_resolved_entity_tables
from jmail_utils.repair.cluster.build import build_linked_document_cluster_artifacts_from_corpus
from jmail_utils.parity.csv import compare_rows
from jmail_utils.search.clusters import load_linked_document_cluster_rows
from jmail_utils.search.contacts.tables import read_entity_table_rows

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MapBuildTiming:
    name: str
    seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _compare_entity_table(
    generated_path: Path,
    *,
    reference_tables_dir: Path | None,
    basename: str,
    id_fields: tuple[str, ...],
) -> dict[str, Any]:
    generated_rows = read_entity_table_rows(generated_path)
    if reference_tables_dir is None:
        return compare_rows(
            generated_path,
            generated_rows=generated_rows,
            reference_path=None,
            id_fields=id_fields,
        )
    reference_jsonl = reference_tables_dir / f"{basename}.jsonl"
    reference_rows = read_entity_table_rows(reference_jsonl) if reference_jsonl.exists() else None
    return compare_rows(
        generated_path,
        generated_rows=generated_rows,
        reference_path=reference_jsonl,
        reference_rows=reference_rows,
        id_fields=id_fields,
    )


def _linked_cluster_parity_rows(path: str | Path) -> list[dict[str, object]]:
    return [
        {
            "cluster_id": row.cluster_id,
            "doc_id": row.doc_id,
            "linked_doc_ids": pipe_join(row.linked_doc_ids),
            "doc_count": str(row.doc_count),
        }
        for row in load_linked_document_cluster_rows(path)
    ]


def compare_runtime_maps(
    parquet_path: str | Path,
    *,
    reference_entity_tables_dir: str | Path | None = None,
    overrides_dir: str | Path | None = None,
    reference_linked_document_clusters: str | Path | None = None,
) -> dict[str, Any]:
    parquet = Path(parquet_path).expanduser().resolve()
    logger.info("Comparing runtime maps against corpus %s", parquet)
    report: dict[str, Any] = {"parquet_path": str(parquet), "timings": []}

    with tempfile.TemporaryDirectory(prefix="jmail_parity_maps_") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        generated_tables_dir = temp_dir / "entity_tables"
        generated_tables_dir.mkdir(parents=True, exist_ok=True)

        start = perf_counter()
        entity_tables = build_entity_tables(parquet)
        report["timings"].append(MapBuildTiming("build_entity_tables", perf_counter() - start).to_dict())

        start = perf_counter()
        baseline_paths = write_entity_tables(entity_tables, generated_tables_dir)
        report["timings"].append(MapBuildTiming("write_entity_tables", perf_counter() - start).to_dict())

        reference_tables_dir = Path(reference_entity_tables_dir).expanduser().resolve() if reference_entity_tables_dir is not None else None
        baseline_report = {
            "mapping": _compare_entity_table(
                baseline_paths["mapping"],
                reference_tables_dir=reference_tables_dir,
                basename=baseline_paths["mapping"].stem,
                id_fields=("group_id", "raw_contact"),
            ),
            "summary": _compare_entity_table(
                baseline_paths["summary"],
                reference_tables_dir=reference_tables_dir,
                basename=baseline_paths["summary"].stem,
                id_fields=("group_id",),
            ),
            "review": _compare_entity_table(
                baseline_paths["review"],
                reference_tables_dir=reference_tables_dir,
                basename=baseline_paths["review"].stem,
                id_fields=("group_id", "raw_contact"),
            ),
            "email_registry": _compare_entity_table(
                baseline_paths["email_registry"],
                reference_tables_dir=reference_tables_dir,
                basename=baseline_paths["email_registry"].stem,
                id_fields=("email",),
            ),
        }

        resolved_report: dict[str, Any]
        cluster_mapping_table = baseline_paths["mapping"]
        if overrides_dir is not None and Path(overrides_dir).expanduser().resolve().exists():
            resolved_overrides = Path(overrides_dir).expanduser().resolve()
            start = perf_counter()
            resolved_paths = export_resolved_entity_tables(entity_tables, generated_tables_dir, overrides_dir=resolved_overrides)
            report["timings"].append(MapBuildTiming("export_resolved_entity_tables", perf_counter() - start).to_dict())
            cluster_mapping_table = resolved_paths["resolved_mapping"]
            resolved_report = {
                "overrides_dir": str(resolved_overrides),
                "mapping": _compare_entity_table(
                    resolved_paths["resolved_mapping"],
                    reference_tables_dir=reference_tables_dir,
                    basename=resolved_paths["resolved_mapping"].stem,
                    id_fields=("resolved_group_id", "raw_contact"),
                ),
                "summary": _compare_entity_table(
                    resolved_paths["resolved_summary"],
                    reference_tables_dir=reference_tables_dir,
                    basename=resolved_paths["resolved_summary"].stem,
                    id_fields=("entity_id",),
                ),
            }
        else:
            resolved_report = {
                "generated": False,
                "reason": (
                    f"overrides directory not provided or missing: {Path(overrides_dir).expanduser().resolve()}"
                    if overrides_dir is not None
                    else "overrides directory not provided"
                ),
            }

        report["entity_tables"] = {"generated_dir": str(generated_tables_dir), "baseline": baseline_report, "resolved": resolved_report}

        generated_linked_output = temp_dir / DEFAULT_LINKED_DOCUMENT_CLUSTERS.name
        start = perf_counter()
        cluster_result = build_linked_document_cluster_artifacts_from_corpus(
            parquet,
            outdir=temp_dir / "linked_clusters",
            linked_document_clusters_path=generated_linked_output,
            mapping_table=cluster_mapping_table,
            batch_size=5000,
            no_evidence_export=True,
            no_candidate_count=True,
            skip_risky_singleton_fetches=True,
            force_singleton_primary_subject=("your order is on its way",),
        )
        report["timings"].append(MapBuildTiming("build_linked_document_clusters", perf_counter() - start).to_dict())

        linked_reference = (
            Path(reference_linked_document_clusters).expanduser().resolve()
            if reference_linked_document_clusters is not None
            else None
        )
        linked_report = compare_rows(
            generated_linked_output,
            generated_rows=_linked_cluster_parity_rows(generated_linked_output),
            reference_path=linked_reference,
            reference_rows=(_linked_cluster_parity_rows(linked_reference) if linked_reference is not None and linked_reference.exists() else None),
            id_fields=("doc_id",),
        )
        linked_report.update(
            {
                "cluster_assignments_jsonl": str(cluster_result.pipeline.paths.cluster_assignments_jsonl),
                "generated_cluster_count": cluster_result.pipeline.metrics.get("cluster_count", 0),
                "generated_largest_cluster_size": cluster_result.pipeline.metrics.get("largest_cluster_size", 0),
                "generated_scheduled_doc_count": cluster_result.pipeline.metrics.get("scheduled_doc_count", 0),
                "generated_sanitized_doc_count": cluster_result.pipeline.metrics.get("sanitized_doc_count", 0),
            }
        )
        report["linked_document_clusters"] = linked_report

    return report

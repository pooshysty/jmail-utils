"""Search-output parity snapshots.

This module owns a small, representative search parity matrix for fast
refactor guardrails. It consumes a parquet fixture plus runtime map fixtures and
returns JSON-serializable snapshots or comparison reports. It does not build
repair artifacts or define search behavior.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.documents import CorpusDocuments
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.normalize.datetime import parse_datetime
from jmail_utils.search.contacts import expand_contact_search_terms
from jmail_utils.search.query import search_corpus
from jmail_utils.search.models import SearchQuery, SearchResult
from jmail_utils.search.rendering.constants import DEFAULT_MATCH_COLUMNS
from jmail_utils.search.rendering.matching import dump_matching_documents
from jmail_utils.parity.csv import sample_values


SEARCH_PARITY_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class SearchParityCase:
    name: str
    any_terms: tuple[str, ...] = ()
    all_terms: tuple[str, ...] = ()
    contact_queries: tuple[str, ...] = ()
    participant_terms: tuple[str, ...] = ()
    search_in: tuple[str, ...] = ("all",)
    start: str | None = None
    end: str | None = None
    limit: int = 5
    order: str = "asc"
    case_sensitive: bool = False
    include_columns: tuple[str, ...] = ()
    dump: bool = False
    include_linked_clusters: bool = False


DEFAULT_SEARCH_PARITY_CASES = (
    SearchParityCase(
        name="raw_any_nigeria",
        any_terms=("nigeria",),
        search_in=("all",),
        limit=3,
    ),
    SearchParityCase(
        name="bounded_all_agreement_security",
        all_terms=("agreement", "security"),
        search_in=("all",),
        start="2009-01-01",
        end="2011-01-01",
        limit=5,
    ),
    SearchParityCase(
        name="participant_exact_gmax",
        participant_terms=("G. Max",),
        search_in=("participants",),
        limit=4,
    ),
    SearchParityCase(
        name="contact_alias_ehud",
        contact_queries=("Ehud Bara",),
        search_in=("participants",),
        include_columns=("to_recipients", "all_participants"),
        limit=4,
    ),
    SearchParityCase(
        name="linked_dump_rent",
        any_terms=("rent per year",),
        search_in=("body",),
        include_columns=DEFAULT_MATCH_COLUMNS,
        limit=1,
        dump=True,
        include_linked_clusters=True,
    ),
)


def _json_fingerprint(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _clean_terms(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(str(value).strip() for value in values if str(value).strip())


def _case_to_query(case: SearchParityCase, *, entity_tables_dir: str | Path | None) -> tuple[SearchQuery, tuple[str, ...]]:
    contact_queries = _clean_terms(case.contact_queries)
    if contact_queries:
        if entity_tables_dir is None:
            raise FileNotFoundError(f"case {case.name} requires participant entity tables for contact expansion")
        contact_terms = expand_contact_search_terms(entity_tables_dir, contact_queries)
    else:
        contact_terms = ()
    query = SearchQuery(
        start=parse_datetime(case.start),
        end=parse_datetime(case.end),
        any_terms=_clean_terms(case.any_terms),
        all_terms=_clean_terms(case.all_terms),
        contact_terms=contact_terms,
        participant_terms=_clean_terms(case.participant_terms),
        search_in=_clean_terms(case.search_in) or ("all",),
        limit=int(case.limit),
        order=case.order,
        case_sensitive=case.case_sensitive,
    )
    return query, contact_terms


def _serialize_result(result: SearchResult) -> dict[str, Any]:
    return {
        "row_id": result.row_id,
        "doc_id": result.doc_id,
        "sent_at": str(result.sent_at) if result.sent_at else "",
        "subject": result.subject or "",
        "sender": result.sender or "",
        "snippet": result.snippet,
        "extra_columns": {key: "" if value is None else str(value) for key, value in sorted(result.extra_columns.items())},
    }


def _snapshot_case(
    row_search: CorpusRowSearch,
    documents: CorpusDocuments,
    case: SearchParityCase,
    *,
    entity_tables_dir: str | Path | None,
    linked_document_clusters_path: str | Path | None,
) -> dict[str, Any]:
    query, contact_terms = _case_to_query(case, entity_tables_dir=entity_tables_dir)
    results = search_corpus(row_search, query, include_columns=case.include_columns)
    rows = [_serialize_result(result) for result in results]
    output: dict[str, Any] = {
        "rows": rows,
        "row_ids": [row["row_id"] for row in rows],
        "doc_ids": [row["doc_id"] for row in rows],
    }
    if case.dump:
        dump_text = dump_matching_documents(
            row_search,
            documents,
            query,
            include_columns=case.include_columns or DEFAULT_MATCH_COLUMNS,
            linked_clusters_path=str(linked_document_clusters_path) if linked_document_clusters_path is not None else None,
            include_linked_clusters=case.include_linked_clusters,
        )
        output["dump"] = {
            "sha256": hashlib.sha256(dump_text.encode("utf-8")).hexdigest(),
            "line_count": len(dump_text.splitlines()),
            "char_count": len(dump_text),
        }
    payload = {
        "name": case.name,
        "case": asdict(case),
        "expanded_contact_terms": list(contact_terms),
        "output": output,
    }
    payload["fingerprint"] = _json_fingerprint(payload)
    return payload


def generate_search_parity_snapshot(
    parquet_path: str | Path,
    *,
    entity_tables_dir: str | Path | None = None,
    linked_document_clusters_path: str | Path | None = None,
    database_path: str | Path | None = None,
    cases: Sequence[SearchParityCase] = DEFAULT_SEARCH_PARITY_CASES,
) -> dict[str, Any]:
    connection = CorpusConnection(parquet_path, database_path=database_path)
    try:
        row_search = CorpusRowSearch(connection)
        documents = CorpusDocuments(connection)
        case_payloads = [
            _snapshot_case(
                row_search,
                documents,
                case,
                entity_tables_dir=entity_tables_dir,
                linked_document_clusters_path=linked_document_clusters_path,
            )
            for case in cases
        ]
    finally:
        connection.close()
    snapshot = {
        "schema_version": SEARCH_PARITY_SCHEMA_VERSION,
        "case_count": len(case_payloads),
        "cases": case_payloads,
    }
    snapshot["fingerprint"] = _json_fingerprint(snapshot)
    return snapshot


def load_search_parity_snapshot(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).expanduser().resolve().read_text(encoding="utf-8"))


def write_search_parity_snapshot(snapshot: Mapping[str, Any], path: str | Path) -> Path:
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output


def compare_search_parity_snapshots(
    generated: Mapping[str, Any],
    reference: Mapping[str, Any] | None,
) -> dict[str, Any]:
    generated_cases = {str(case.get("name")): case for case in generated.get("cases", ()) if case.get("name")}
    report: dict[str, Any] = {
        "schema_version": SEARCH_PARITY_SCHEMA_VERSION,
        "generated_case_count": len(generated_cases),
        "generated_fingerprint": generated.get("fingerprint"),
    }
    if reference is None:
        report["reference_missing"] = True
        return report

    reference_cases = {str(case.get("name")): case for case in reference.get("cases", ()) if case.get("name")}
    report.update(
        {
            "reference_case_count": len(reference_cases),
            "reference_fingerprint": reference.get("fingerprint"),
            "byte_identical": generated.get("fingerprint") == reference.get("fingerprint"),
        }
    )

    case_reports: dict[str, Any] = {}
    matched = 0
    generated_only = set(generated_cases) - set(reference_cases)
    reference_only = set(reference_cases) - set(generated_cases)
    for name in sorted(set(generated_cases) & set(reference_cases)):
        generated_case = generated_cases[name]
        reference_case = reference_cases[name]
        generated_output = generated_case.get("output", {})
        reference_output = reference_case.get("output", {})
        generated_row_ids = tuple(generated_output.get("row_ids", ()))
        reference_row_ids = tuple(reference_output.get("row_ids", ()))
        generated_doc_ids = set(generated_output.get("doc_ids", ()))
        reference_doc_ids = set(reference_output.get("doc_ids", ()))
        case_identical = generated_case.get("fingerprint") == reference_case.get("fingerprint")
        if case_identical:
            matched += 1
        case_reports[name] = {
            "byte_identical": case_identical,
            "generated_fingerprint": generated_case.get("fingerprint"),
            "reference_fingerprint": reference_case.get("fingerprint"),
            "row_order_identical": generated_row_ids == reference_row_ids,
            "row_count": len(generated_row_ids),
            "reference_row_count": len(reference_row_ids),
            "generated_only_row_ids": sample_values(set(generated_row_ids) - set(reference_row_ids)),
            "reference_only_row_ids": sample_values(set(reference_row_ids) - set(generated_row_ids)),
            "generated_only_doc_ids": sample_values(generated_doc_ids - reference_doc_ids),
            "reference_only_doc_ids": sample_values(reference_doc_ids - generated_doc_ids),
        }
        generated_dump = generated_output.get("dump")
        reference_dump = reference_output.get("dump")
        if generated_dump is not None or reference_dump is not None:
            case_reports[name]["dump_sha256_identical"] = (
                isinstance(generated_dump, Mapping)
                and isinstance(reference_dump, Mapping)
                and generated_dump.get("sha256") == reference_dump.get("sha256")
            )

    report["cases"] = case_reports
    report["checks"] = {
        "matched_case_count": matched,
        "generated_only_case_count": len(generated_only),
        "reference_only_case_count": len(reference_only),
        "generated_only_case_sample": sample_values(generated_only),
        "reference_only_case_sample": sample_values(reference_only),
        "search_outputs_byte_identical": bool(report["byte_identical"]),
    }
    return report


__all__ = [
    "DEFAULT_SEARCH_PARITY_CASES",
    "SEARCH_PARITY_SCHEMA_VERSION",
    "SearchParityCase",
    "compare_search_parity_snapshots",
    "generate_search_parity_snapshot",
    "load_search_parity_snapshot",
    "write_search_parity_snapshot",
]

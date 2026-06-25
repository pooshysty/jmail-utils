# Runtime Search vs Repair

This repo has two product surfaces that share lower-level utilities.

## Runtime Search

Runtime search answers analyst queries over a parquet corpus. It should stay small and depend only on stable runtime inputs:

```text
.workspace/data/emails.parquet
maps/entity_group_resolved_mapping.jsonl
maps/entity_group_resolved_summary.jsonl
maps/linked_document_clusters.jsonl
```

Runtime search owns:

- row-level search;
- contact and participant lookup;
- document rendering and dumps;
- optional linked-cluster expansion during dumps.

## Repair

Repair is offline corpus work. It produces or validates runtime artifacts, but it is not part of the search path.

Repair owns:

- participant/entity table generation and overrides;
- linked-document clustering;
- dedupe and sanitation heuristics;
- audits;
- repair artifact reproducibility and drift reports.

## Shared Code

Shared modules are allowed when they are boring primitives. They currently remain as top-level packages rather than a `shared/` namespace:

- `core/`;
- `normalize/`;
- `corpus/`.

The dependency rule is:

```text
runtime search -> shared
repair -> shared
repair -> runtime artifacts by file/API contract
shared -> neither runtime search nor repair
```

Before moving code across these boundaries, run:

```bash
uv run pytest tests/test_search_parity.py
uv run jmail parity search --fail-on-diff
```

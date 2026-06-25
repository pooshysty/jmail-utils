# Artifact Taxonomy

This repo has three different kinds of durable value: local source material,
human-reviewed decisions, and generated artifacts that make runtime search and
repair workflows reproducible. They should not be treated as the same thing
just because some legacy import/export helpers still mention CSV.

The target flow is:

```text
candidate queue -> reviewed JSONL truth -> generated runtime/report artifact
```

Candidate queues are prompts for review. Reviewed JSONL records are the durable
decision layer. Runtime and report artifacts are generated from source data plus
reviewed inputs, even when some generated outputs are checked in for startup,
search, parity, or handoff convenience.

## Human-Validated Inputs

Human-validated inputs are expensive reviewed labels, source records, manifests,
and correctives that should be preserved and versioned. They are not generated
map output, and unlabeled rows should never be read as implicitly correct.

Current examples:

- `review/overrides/entity_names.jsonl`;
- `review/overrides/entity_group_links.jsonl`;
- `review/overrides/suspicious_email_terms.jsonl`;
- `review/labels/split_boundary.jsonl`;
- `review/sources/reocr_pdf_sources.jsonl`;
- `review/manifests/reocr_pilot_candidates.jsonl`.

Target examples live under `review/`:

```text
review/
  labels/
  overrides/
  sources/
  manifests/
```

## Runtime Generated Artifacts

Runtime generated artifacts are rebuildable outputs checked in because runtime
search or common query workflows read them directly.

Current canonical runtime examples:

- `maps/entity_group_resolved_mapping.jsonl`;
- `maps/entity_group_resolved_summary.jsonl`;
- `maps/linked_document_clusters.jsonl`.

Search reads the JSONL runtime artifacts directly. CSV migration importers
remain only as explicit one-off conversion helpers, not as runtime fallbacks or
checked-in map contracts.

## Rebuild And Audit Generated Map Artifacts

These checked-in artifacts make rebuilds, audits, parity, and review handoffs
reproducible, but they are still generated outputs rather than reviewed truth.

Current examples under `maps/`:

- baseline participant/entity tables such as `entity_group_mapping.jsonl`,
  `entity_group_summary.jsonl`, and `canonical_email_registry.jsonl`;
- generated participant review surfaces such as
  `entity_group_review_candidates.jsonl`, `entity_group_anchor_queue.jsonl`, and
  `entity_group_review_queue.jsonl`;
- clustering pipeline artifacts such as `cluster_assignments.jsonl`,
  `sanitation_decisions.jsonl`, size distributions, largest-cluster tables,
  `manifest.json`, `metrics.json`, and `safe_alias_report.json`.

These files can be useful checked-in evidence, but they should have a rebuild
path and a retirement path during the runtime format migration.

## Generated Review Queues And Reports

Generated review queues and reports are reproducible exports used to drive
human review. They are not durable truth, even if a reviewer later fills in
columns while migrating old workflows.

Examples:

- split-boundary audit rows and split review queues;
- linked-cluster review queues;
- ranked Re-OCR queues and source-ready Re-OCR manifests;
- audit JSON and CSV row reports under `.workspace/reports/` or
  `.workspace/out/`.

During migration, CSV may remain useful as a local spreadsheet export. It should
be disposable and untracked unless a specific legacy importer still needs it.
Durable reviewed labels should move to validated JSONL records with stable
case IDs, label enums, reviewer fields, notes, and input hashes.

## Scratch And Source Artifacts

Scratch and source artifacts are local files used for investigation, corpus
access, or expensive rebuild work. They can be large and may contain source
material that should not be committed.

Examples:

- `.workspace/data/emails.parquet`;
- rendered PDFs, page images, and source mirrors;
- local DuckDB databases and caches under `state/`;
- temporary investigations under `.workspace/out/`;
- local reports under `.workspace/reports/`;
- benchmarks and parity reports that are not chosen as checked-in references.

Keep these untracked. The default local corpus path is
`.workspace/data/emails.parquet`; pass `--file PATH` explicitly for any other
local corpus location.

## Label Truth Versus Export Surfaces

A label is a reviewed decision with a stable identity and enough context to
detect stale evidence. A queue or report is a generated surface that helps a
human decide what to label.

For split-boundary work, for example:

```text
nested-message audit output -> split review queue -> reviewed split label JSONL
```

The audit output and queue can be regenerated as detectors improve. The reviewed
label JSONL record is the durable source of truth. Its `case_id` should identify
the semantic review target, while its input hash should describe exactly what
evidence was reviewed so stale labels can be reported instead of silently
trusted.

## Current CSV Policy

CSV is a legacy interface in this repo. Runtime maps, reviewed override inputs,
and checked-in rebuild/parity artifacts now use JSONL. CSV remains only for
explicit local report/export surfaces and focused migration importers. The
end-state policy is:

- no CSV as durable reviewed/source truth;
- no CSV as tracked generated review queues or manifests;
- no CSV as generated runtime maps;
- no CSV as rebuild/parity contracts once structured replacements are proven.

Any CSV reader or writer that remains should be a migration importer/exporter
or a deliberate local spreadsheet convenience, not the canonical persisted
interface.

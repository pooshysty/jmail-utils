# Workflows

This page collects the common repo workflows in one place. For exact argument details, see `docs/cli.md` or run the matching `--help` command.

Default corpus commands look for `.workspace/data/emails.parquet`. Keep the parquet corpus local and untracked, or pass `--file PATH` for a different location. For artifact ownership and CSV migration rules, see [`artifact-taxonomy.md`](artifact-taxonomy.md).

## Setup and tests

```bash
uv venv
source .venv/bin/activate
uv pip install -e '.[dev]'
uv run pytest
```

Inspect the top-level CLI:

```bash
uv run jmail --help
```

## Inspect the parquet schema

```bash
uv run jmail schema --file .workspace/data/emails.parquet
```

## Search the corpus

Basic text search:

```bash
uv run jmail search --file .workspace/data/emails.parquet --any nigeria --search-in all
uv run jmail search --file .workspace/data/emails.parquet --start 2009-01-01 --end 2011-01-01 --all agreement security
```

Contact-aware search through participant/entity tables:

```bash
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak"
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak" --participant "Lesley Groff"
```

Search and export rows:

```bash
uv run jmail search --file .workspace/data/emails.parquet --any report --case-sensitive --export-csv .workspace/reports/report_rows.csv
```

Search and dump rendered matching documents:

```bash
uv run jmail search --file .workspace/data/emails.parquet --any report --dump .workspace/reports/report_dump.txt
```

Include related documents from linked-document clusters in a dump:

```bash
uv run jmail search --file .workspace/data/emails.parquet --any nigeria --dump .workspace/reports/nigeria_dump.txt --include-linked-clusters
```

If runtime maps are missing, build them before searching:

```bash
uv run jmail build maps --file .workspace/data/emails.parquet
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak"
```

## Render one document

```bash
uv run jmail document --file .workspace/data/emails.parquet EFTA02549096
```

## Resolve contacts

Resolve a contact using checked-in entity tables:

```bash
uv run jmail contacts resolve --entity-tables maps --contact "Ehud Barak"
```

Resolve a contact and allow missing participant maps to be bootstrapped from the parquet:

```bash
uv run jmail contacts resolve --file .workspace/data/emails.parquet --contact "Jeffrey Epstein" --build-missing-maps
```

## Build participant/entity artifacts

Build the automatic baseline participant tables:

```bash
uv run jmail build participant-entities --file .workspace/data/emails.parquet
```

Build baseline tables and also emit resolved tables from overrides:

```bash
uv run jmail build participant-entities --file .workspace/data/emails.parquet --overrides-dir review/overrides
```

Apply existing overrides to existing baseline tables:

```bash
uv run jmail build resolve-participant-entities --tables-dir maps --overrides-dir review/overrides
```

Generate review queues from existing baseline participant tables:

```bash
uv run jmail build participant-review-queues --tables-dir maps
```

Audit suspicious and placeholder email terms from the current maps and contact search scopes:

```bash
uv run jmail audit entity-emails \
  --entity-tables maps \
  --rows-out .workspace/reports/entity_email_audit_rows.csv
```

The reviewed override JSONL files under `review/overrides/` improve contact search by encoding manual labels. `review/overrides/suspicious_email_terms.jsonl` is different: it is a review list for source-unverified or hallucinated-looking email terms and does not change the resolved maps by itself. The audit loads that review list for repo-default maps and reports whether it was found; use `--suspicious-email-terms` to point at a different JSONL review list.

## Build linked-document clusters

Build the linked-document cluster runtime map:

```bash
uv run jmail build linked-document-clusters --file .workspace/data/emails.parquet
```

Use a specific participant mapping for safe-alias loading:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl
```

Write cluster audit outputs to a specific directory while writing the runtime map to a specific path:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --outdir .workspace/reports/linked-cluster-audit \
  --out maps/linked_document_clusters.jsonl
```

## Build the default map set

This is the bootstrap command for the default runtime maps:

```bash
uv run jmail build maps --file .workspace/data/emails.parquet
```

It builds participant/entity tables, applies overrides when available, and builds the linked-document cluster map.

## Run Reproducibility Snapshots

Run the fast representative search-output snapshot:

```bash
uv run jmail parity search --fail-on-diff
```

Check that baseline participant tables plus overrides reproduce the resolved runtime participant tables:

```bash
uv run jmail parity overrides \
  --tables-dir maps \
  --overrides-dir review/overrides \
  --out parity_overrides.json \
  --fail-on-diff
```

Regenerate runtime maps from the full parquet and compare them to checked-in references:

```bash
uv run jmail parity maps \
  --file .workspace/data/emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out parity_maps.json \
  --fail-on-diff
```

Use these commands as byte-for-byte guardrails during mechanical refactors. During outcome-improvement work or format migrations, compare normalized behavioral facts rather than treating raw CSV shape as the final authority, and pair drift with source-backed review labels.

## Run audits

Summarize source families and emit bounded review samples:

```bash
uv run jmail audit source-summary \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/source_summary.json \
  --samples-out .workspace/reports/source_review_samples.csv \
  --sample-size 5
```

Estimate candidate-pair blocking pressure for clustering:

```bash
uv run jmail audit blocking-stats --file .workspace/data/emails.parquet --db state/emails.duckdb
```

Audit likely unsplit nested, forwarded, or quoted messages:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/nested_message_candidates.csv \
  --jsonl .workspace/reports/nested_message_candidates.jsonl \
  --examples-out .workspace/reports/nested_message_examples.md
```

Use a linked-cluster map as supporting evidence for the split-boundary audit:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --cluster-map maps/linked_document_clusters.jsonl \
  --out .workspace/reports/nested_message_candidates.csv
```

Build a bounded yes/no review queue from the split-boundary audit:

```bash
uv run jmail audit split-review-queue \
  --audit-csv .workspace/reports/nested_message_candidates.csv \
  --out .workspace/reports/split_review_queue.csv \
  --limit 200 \
  --per-bucket 5
```

Fill in `review_label` as `yes`, `no`, or `uncertain`, and use `review_note` for source-check details. This queue is a generated review surface for validation and benchmark building; it does not repair the corpus by itself and is not durable label truth. Import reviewed split decisions into `review/labels/split_boundary.jsonl` with `jmail_utils.review.data.labels` so the JSONL record becomes the durable reviewed label.

Build a bounded linked-cluster review queue from cluster artifacts:

```bash
uv run jmail audit cluster-review-queue \
  --file .workspace/data/emails.parquet \
  --cluster-output-dir maps \
  --out .workspace/reports/cluster_review_queue.csv \
  --limit 50 \
  --members-per-cluster 5
```

Use this queue to validate whether sampled cluster members should be inspected together as the same duplicate/thread family. It does not rebuild clusters or update runtime maps.

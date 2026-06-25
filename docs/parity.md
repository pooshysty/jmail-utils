# Parity And Drift Snapshots

Parity commands compare generated artifacts to checked-in references. They are useful for reproducibility and drift reporting, but they do not prove that the reference outcome is correct.

For artifact ownership and the migration target away from persisted CSV contracts, see [`artifact-taxonomy.md`](artifact-taxonomy.md).

They are especially useful after mechanical refactors: a command can move code around, split modules, or simplify implementation details while confirming that map outputs did not change. When the goal is to improve outcomes, treat parity output as a structured diff report. A mismatch may be expected, but it still needs a source-backed explanation and, ideally, labeled examples.

## Override parity

Override parity verifies this flow:

```text
baseline participant tables
        +
 review/overrides/entity_names.jsonl
 review/overrides/entity_group_links.jsonl
        |
        v
resolved participant tables
```

Command:

```bash
uv run jmail parity overrides \
  --tables-dir maps \
  --overrides-dir review/overrides \
  --out parity_overrides.json \
  --fail-on-diff
```

Use this when changing:

- participant resolution override JSONL under `review/overrides/`;
- participant override loading;
- participant/entity resolution;
- resolved map writing.

This check does not require the full parquet corpus.

`review/overrides/suspicious_email_terms.jsonl` is an audit/review label file, not a resolved-map input. Validate it through `jmail audit entity-emails`, not override parity.

## Runtime-map parity

Runtime-map parity regenerates the repo's runtime maps from the full parquet and compares them to checked-in references:

```bash
uv run jmail parity maps \
  --file .workspace/data/emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out parity_maps.json \
  --fail-on-diff
```

Use this when changing:

- corpus store or search normalization;
- participant/entity generation;
- linked-document clustering;
- linked-cluster import/flattening;
- structured runtime artifact writing or legacy CSV import/export paths.

## Interpreting Results

`--fail-on-diff` turns missing or non-identical reference artifacts into a nonzero exit code. Use it for CI-style checks.

Without `--fail-on-diff`, parity reports are diagnostic: they can show byte-digest differences, row-count differences, row-set differences, and sample mismatches.

A byte mismatch with matching logical rows usually points to ordering, formatting, or serialization drift. A row-set mismatch is behavioral and should be investigated before updating checked-in references.

Important distinction:

- **Refactor mode**: parity should usually stay byte-identical or logically identical.
- **Outcome-improvement mode**: parity may intentionally differ, but the diff should be evaluated against source-backed labels, sampled review, and acceptance criteria.

Do not refresh a reference snapshot merely because a new output is cleaner-looking. Refresh it only after the changed behavior has a documented reason and the relevant review examples still pass.

## Parity During Format Migrations

Shape-changing migrations should compare normalized behavioral facts, not raw old-format bytes. A legacy CSV artifact and a new structured artifact should both load into comparable domain facts such as entity mappings, active aliases, linked-cluster membership sets, reviewed labels, or Re-OCR source-map entries.

Use this pattern during migrations:

```text
legacy artifact -> importer/adapter -> normalized facts
new artifact    -> loader          -> normalized facts
normalized diff -> parity report   -> accept/fix/defer
```

Temporary dual readers belong in migration or parity code only. Do not let them become silent runtime compatibility shims.

## Label-Backed Benchmarks

Parity snapshots are useful for drift, but outcome improvement needs labels. Keep review labels small and source-backed:

- use `jmail audit source-summary` to choose source-aware review strata;
- use `jmail audit nested-messages` to generate split-boundary evidence;
- use `jmail audit split-review-queue` to produce bounded yes/no/uncertain rows with notes;
- only promote labeled examples into benchmark fixtures when the source-backed expectation is clear.

This keeps benchmark growth intentional. A labeled queue can show that a heuristic should change; a parity mismatch only shows that behavior changed.

## Search-output parity

Search-output parity compares a curated subset fixture against a frozen JSON snapshot. It is intentionally fast enough to run during refactors that move runtime search code away from repair/audit/dedupe code.

```bash
uv run jmail parity search --fail-on-diff
```

The default fixture covers representative runtime behavior:

- raw text search;
- bounded all-term search;
- exact normalized participant search;
- alias-aware contact expansion through runtime entity tables;
- linked-cluster-expanded dump output.

To refresh the snapshot after an intentional search behavior change:

```bash
uv run jmail parity search --write-reference
uv run jmail parity search --fail-on-diff
```

The search parity fixture is a small parquet subset plus tiny runtime map fixtures under `tests/fixtures/`. It does not prove full-corpus parity, but it catches ordering, matching, contact expansion, snippet, and dump drift before broader validation.

Search output order is part of the runtime contract. Corpus row search sorts by:

1. usable dated rows before null/broken-date rows;
2. normalized timestamp in the requested direction;
3. `doc_id`, `message_index`, and row `id` as stable tie-breakers.

Bounded date searches exclude null or broken-year dates. Unbounded searches include broken-year rows by default because otherwise broad corpus browsing can silently hide damaged records; use the generated snapshot as a drift report when changing that behavior.

## Implementation map

| Module | Role |
|---|---|
| `jmail_utils/parity/csv.py` | CSV comparison by byte digest, row count, row set, and optional logical IDs. |
| `jmail_utils/parity/overrides.py` | Baseline-plus-overrides versus resolved participant map comparison. |
| `jmail_utils/parity/maps.py` | Full runtime-map rebuild and comparison from the parquet corpus. |
| `jmail_utils/parity/search.py` | Fast representative search-output snapshot and comparison. |

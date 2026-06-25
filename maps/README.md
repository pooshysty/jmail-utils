# maps

This directory is for runtime-generated participant/entity maps, linked-document cluster maps, and generated audit/rebuild artifacts. Canonical human-reviewed inputs live under `../review/`.

For the repo-wide artifact ownership model, see [`../docs/artifact-taxonomy.md`](../docs/artifact-taxonomy.md). In that target model, `maps/` is generated runtime and rebuild output; reviewed truth moves to `review/`.

The important split is **human-curated inputs** versus **generated artifacts**. The curated inputs are not ground truth for the whole archive; they are the labels that have been created so far from manual review, user notes, and source-checking specific failures.

## Human-Curated Inputs

The reviewed inputs for these generated maps are intentionally kept outside
`maps/`:

| File | Purpose |
|---|---|
| `../review/overrides/entity_names.jsonl` | Confirms canonical group anchors and accepts/rejects individual raw-contact variants. |
| `../review/overrides/entity_group_links.jsonl` | Merges one participant group into another participant group. |
| `../review/overrides/suspicious_email_terms.jsonl` | Flags mailbox terms that should be audited as hallucinated, reconstructed, or otherwise source-unverified. This file is audit/review configuration, not a participant merge rule. |

The JSONL override loaders preserve last-row-wins behavior for repeated keys. `review/overrides/suspicious_email_terms.jsonl` uses the same append-friendly idea: a later `clear_flag` row can clear an earlier suspicious flag without rewriting history.

How the current labels were created:

- Manual review and user notes identified known contact aliases, OCR variants, and mistaken entity anchors.
- The entity resolution overrides encode those reviewed decisions so rebuilt maps can preserve them.
- The canonical suspicious email terms JSONL currently seeds the addresses called out in `../issues/hallucinated_addresses.md`, where source review suggested domains were hallucinated or unverified.

Limits:

- These labels are incomplete. Unlabeled rows are not implicitly correct.
- A corrected canonical name or email can improve search without proving that every source occurrence is clean.
- A suspicious email flag is a review signal; it does not by itself remove the term from search or prove the value is false.
- Some failures require source validation, re-OCR, or body/provenance repair rather than another alias override.

Run `jmail parity overrides` to see duplicate/shadowed resolution override rows and to verify that the resolution override inputs reproduce the resolved maps. Run `jmail audit entity-emails` to inspect suspicious and placeholder email terms in the current runtime maps/search scopes.

## Generated artifacts

| File | Built from | Runtime essential? | Notes |
|---|---|---:|---|
| `entity_group_resolved_mapping.jsonl` | baseline participant tables + reviewed overrides | Yes | Canonical runtime contact alias map. Analyst-rejected variants are marked inactive. |
| `entity_group_resolved_summary.jsonl` | baseline participant tables + reviewed overrides | Yes | Canonical runtime entity summary and merge-component metadata. |
| `linked_document_clusters.jsonl` | parquet corpus + participant entity mapping | Feature-dependent | Canonical linked-cluster expansion map, especially for `--include-linked-clusters`. |
| `entity_group_mapping.jsonl` | parquet corpus | Rebuild/runtime input | Canonical baseline automatic group-to-raw-contact table. |
| `entity_group_summary.jsonl` | parquet corpus | Rebuild/runtime input | Canonical baseline automatic participant group summary. |
| `entity_group_review_candidates.jsonl` | parquet corpus | Review workflow | Canonical generated candidate rows for analyst review. |
| `canonical_email_registry.jsonl` | parquet corpus | Informative | Canonical registry/debug table for observed canonical emails. |
| `entity_group_anchor_queue.jsonl` | baseline participant tables | Review workflow | Canonical generated queue of groups needing anchor confirmation. |
| `entity_group_review_queue.jsonl` | baseline participant tables | Review workflow | Canonical generated queue of raw-contact variants needing review. |
| `cluster_assignments.jsonl` | linked-document clustering pipeline | Rebuild/audit input | Canonical streamed assignment table used to flatten `linked_document_clusters.jsonl`. |
| `manifest.json`, `metrics.json` | linked-document clustering pipeline | Audit workflow | Build settings and summary metrics for the latest linked-cluster run. |
| `partition_size_distribution.jsonl`, `largest_partitions.jsonl` | linked-document clustering pipeline | Audit workflow | Canonical prepartition size diagnostics. |
| `cluster_size_distribution.jsonl`, `largest_clusters.jsonl` | linked-document clustering pipeline | Audit workflow | Canonical final cluster size diagnostics. |
| `safe_alias_report.json`, `sanitation_decisions.jsonl` | linked-document clustering pipeline | Audit workflow | Alias loading and canonical document sanitation diagnostics. |

For a new runtime user, the small essential set is:

```text
maps/entity_group_resolved_mapping.jsonl
maps/entity_group_resolved_summary.jsonl
maps/linked_document_clusters.jsonl
```

For a rebuild or current review handoff, keep the baseline participant tables and the canonical reviewed overrides:

```text
maps/entity_group_mapping.jsonl
maps/entity_group_summary.jsonl
maps/entity_group_review_candidates.jsonl
maps/canonical_email_registry.jsonl
review/overrides/entity_names.jsonl
review/overrides/entity_group_links.jsonl
review/overrides/suspicious_email_terms.jsonl
```

The queue files are useful generated review surfaces; they are not durable label truth and are not needed for ordinary search.

## Common commands

Build the baseline participant tables from the parquet:

```bash
uv run jmail build participant-entities --file .workspace/data/emails.parquet
```

Apply the override inputs and write the resolved runtime tables:

```bash
uv run jmail build resolve-participant-entities --tables-dir maps --overrides-dir review/overrides
```

Build linked-document clusters:

```bash
uv run jmail build linked-document-clusters --file .workspace/data/emails.parquet
```

Build the default map set in one command:

```bash
uv run jmail build maps --file .workspace/data/emails.parquet
```

Verify generated maps:

```bash
uv run jmail parity overrides --tables-dir maps --overrides-dir review/overrides --fail-on-diff
uv run jmail parity maps --file .workspace/data/emails.parquet --out parity_maps.json --fail-on-diff
```

Audit suspicious email terms from the current maps and search scopes:

```bash
uv run jmail audit entity-emails --entity-tables maps --rows-out .workspace/reports/entity_email_audit_rows.csv
```

For workflow details, see [`../docs/workflows.md`](../docs/workflows.md), [`../docs/entity-resolution.md`](../docs/entity-resolution.md), [`../docs/linked-clustering.md`](../docs/linked-clustering.md), and [`../docs/parity.md`](../docs/parity.md).

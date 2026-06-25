# Audits

Audit commands diagnose corpus and clustering behavior. They are meant for investigation and validation, not for ordinary search.

Audit CSVs and reports are generated review or investigation surfaces, not durable reviewed truth. For the artifact ownership model, including the target `candidate queue -> reviewed JSONL truth -> generated runtime/report artifact` flow, see [`artifact-taxonomy.md`](artifact-taxonomy.md).

## Source-Family Summary

`source-summary` is the first lightweight review-planning hook. It counts corpus rows and documents by provenance family and can emit bounded sample rows by source and document shape.

```bash
uv run jmail audit source-summary \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/source_summary.json \
  --samples-out .workspace/reports/source_review_samples.csv \
  --sample-size 5
```

The JSON output includes source-family counts, single-row versus multi-row document counts, maximum rows per document, and a small review-loop note. The optional sample CSV includes three deterministic sample kinds per source:

- `source_first`: stable per-source coverage;
- `multi_row`: already-split or grouped documents;
- `largest_doc`: bundled, threaded, or badly grouped documents.

Documents whose rows disagree on source family are counted under `mixed_provenance`, with the row-level keys preserved in the sample CSV. The known cases are DDOS-side import contamination between `jeeproject_yahoo_leak` and `ehud_barak_reconstructed_leak`; treat them as special/excluded validation rows, not as real cross-source threads. See [`../issues/mixed_thread_ddos_docs.md`](../issues/mixed_thread_ddos_docs.md).

Use this before designing a review batch so sampling does not silently collapse onto the largest DOJ/EFTA family. The sample rows are not labels and do not imply repairs.

For the reviewer-facing source and damage taxonomy, see [`source-taxonomy.md`](source-taxonomy.md).

Implementation:

```text
jmail_utils/corpus/source_summary.py
```

## Entity Email Audit

`entity-emails` reports placeholder-domain and issue-listed suspicious email terms in participant/entity maps and in the runtime contact-search scopes derived from those maps. It is a diagnostic for hallucinated or reconstructed mailbox domains; it does not mutate maps or prove that a term is false.

```bash
uv run jmail audit entity-emails \
  --entity-tables maps \
  --out .workspace/reports/entity_email_audit.json \
  --rows-out .workspace/reports/entity_email_audit_rows.csv
```

By default it flags placeholder domains (`example.com`, `example.org`, `example.net`, `example.invalid`). For the repo-default `maps` directory, it also loads the reviewed analyst list at `review/overrides/suspicious_email_terms.jsonl`; active rows are loaded with last-row-wins semantics. That JSONL currently seeds the addresses listed in [`../issues/hallucinated_addresses.md`](../issues/hallucinated_addresses.md). If no review list is available, the audit still runs and reports `suspicious_email_terms_exists=false` in the JSON output.

Additional domains or one-off addresses can be appended for a run:

```bash
uv run jmail audit entity-emails \
  --placeholder-domain redacted.example \
  --suspicious-email person@invented.example
```

Use `--suspicious-email-terms` to point at a different JSONL review list. Explicit review-list paths are validated; a missing explicit file is an error.

The JSON output includes counts by issue kind, domain, and surface. The optional CSV contains one row per flagged term with map/search-scope context. Use it to create bounded source-verification batches before changing contact expansion or entity-map ingestion rules.

Implementation:

```text
jmail_utils/search/contacts/email_audit.py
```

## Blocking pressure

`blocking-stats` estimates candidate-pair pressure for clustering. Use it to understand whether candidate generation is becoming too broad or whether a proposed clustering change may create an expensive comparison set.

```bash
uv run jmail audit blocking-stats \
  --file .workspace/data/emails.parquet \
  --db state/emails.duckdb
```

Optional output:

```bash
uv run jmail audit blocking-stats \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/blocking_stats.json
```

Implementation:

```text
jmail_utils/corpus/blocking.py
```

## Split-boundary audit

`nested-messages` finds likely missing message splits: nested, forwarded, quoted, or compact-header message content inside documents. The CLI name is historical; the implementation lives under the split-audit package.

Basic CSV output:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/nested_message_candidates.csv
```

CSV plus JSONL and Markdown examples:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/nested_message_candidates.csv \
  --jsonl .workspace/reports/nested_message_candidates.jsonl \
  --examples-out .workspace/reports/nested_message_examples.md
```

Use linked-cluster evidence while auditing:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --cluster-map maps/linked_document_clusters.jsonl \
  --out .workspace/reports/nested_message_candidates.csv
```

Useful controls:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --min-severity high \
  --limit 1000 \
  --out .workspace/reports/high_severity_nested_messages.csv
```

Build a small review queue from a nested-message audit CSV:

```bash
uv run jmail audit split-review-queue \
  --audit-csv .workspace/reports/nested_message_candidates.csv \
  --out .workspace/reports/split_review_queue.csv \
  --limit 200 \
  --per-bucket 5
```

The review queue is a bounded labeling aid, not a dashboard, durable truth store, or repair step. It keeps blank `review_label`, `reviewer`, `reviewed_at`, and `review_note` fields, then carries the split hypothesis and evidence columns needed for a human yes/no/uncertain judgment. Sampling is stratified by source, severity, and review bucket so the queue does not collapse onto one damaged-data family.

Suggested `review_label` values:

- `yes`: this candidate should be split into a separate message;
- `no`: this candidate is quoted/history/source context and should not be split;
- `uncertain`: the evidence is not enough without source review or re-OCR.

Durable reviewed split-boundary labels live in
`review/labels/split_boundary.jsonl`. The Python helpers in
`jmail_utils.review.data.labels` validate the JSONL schema, import reviewed
split-review CSV rows, and compare reviewed input hashes against regenerated
candidate evidence so exact, changed, missing, and stale labels are reported
separately.

Implementation:

```text
jmail_utils/repair/audit/split/
```

### Detector Scope

The split-boundary audit is diagnostic. It should emit candidates and evidence; it should not mutate the corpus, repair canonical body text, or change clustering behavior by itself.

The main detector families are:

- explicit forwarded/original-message markers followed by structured headers;
- Gmail/Apple `On ... wrote:` quote markers;
- compact `From` / `Sent` or `Date` / `To` / `Subject` header clusters;
- raw RFC/MIME header fragments inside body text;
- repeated mobile/signature boundaries as low-confidence supporting evidence;
- same-document or linked-cluster matches that suggest the nested material may already exist as a separate row or related document.

A lone quote marker should usually remain low severity. High-confidence repair candidates need stronger structure, such as a forwarded/original delimiter plus headers, multiple compact header blocks, or raw MIME headers.

For the broader open body-repair problem, including EFTA/source-marker leakage that is not itself an embedded email, see [`../issues/unsplit_or_improperly_split_documents.md`](../issues/unsplit_or_improperly_split_documents.md).

## Cluster Review Queue

`cluster-review-queue` builds a bounded CSV review queue from linked-cluster artifacts. It reads `cluster_assignments.jsonl` from a cluster output directory and uses optional `largest_clusters.jsonl` summaries when present. It fetches a small number of member previews from the corpus and emits one row per cluster hypothesis.

```bash
uv run jmail audit cluster-review-queue \
  --file .workspace/data/emails.parquet \
  --cluster-output-dir maps \
  --out .workspace/reports/cluster_review_queue.csv \
  --limit 50 \
  --members-per-cluster 5
```

The queue asks whether the sampled documents should be inspected together as the same duplicate/thread family. It is for validation and benchmark curation; it does not rebuild clusters or change `maps/linked_document_clusters.jsonl`.

Implementation:

```text
jmail_utils/repair/cluster/audit.py
```

### Smart Re-OCR Candidate Ranking

`scripts/rank_reocr_candidates.py` collapses row-level split-audit CSVs, optional residual-artifact CSVs, and optional linked-cluster delta CSVs into a doc-level DOJ PDF re-OCR triage queue. It is diagnostic; it does not call a model or mutate corpus text.

```bash
uv run python scripts/rank_reocr_candidates.py \
  --audit-csv .workspace/out/nested_current_partial_cluster_evidence.csv \
  --artifact-csv .workspace/out/residual_body_artifacts_after_image_descriptor_cleanup.csv \
  --cluster-delta-csv .workspace/out/reocr_cluster_delta_generated_summary_cleanup.csv \
  --seed-manifest review/manifests/reocr_pilot_candidates.jsonl \
  --source-pdf-map review/sources/reocr_pdf_sources.jsonl \
  --out .workspace/reports/reocr_ranked_candidates_enriched_from_partial_broad_audit.csv \
  --summary .workspace/reports/reocr_ranked_candidates_enriched_from_partial_broad_audit_summary.json \
  --limit 20000
```

The ranker backfills stale blank/`unknown` source rows from stable doc metadata, so DOJ Vol 9 ids shaped like `vol00009-efta00083075-pdf` are included in the default DOJ queue. It also maps known raw PDF mirrors into `source_pdf_url` and marks remaining rows as `requires_mirror_lookup=True`.

Each ranked row includes a score-derived `corpus_priority_tier` plus an independent `source_readiness` value. The JSON summary includes whole-queue and written-slice score buckets, corpus-priority-tier counts, source-PDF counts, mirror-lookup counts, cluster-delta counts, and `source_readiness_by_corpus_priority_tier` cross-tabs. Use those fields for corpus-scale tiering discussions instead of treating the small pilot manifest's `Tier 1` / `Tier 2` labels as prevalence estimates.

Export the source-ready slice from the capped ranked queue when a manager/new-agent handoff needs a model-reviewable candidate manifest rather than a raw mirror map:

```bash
uv run python scripts/export_reocr_source_ready_manifest.py \
  --ranked-csv .workspace/reports/reocr_ranked_candidates_enriched_from_partial_broad_audit.csv \
  --out .workspace/reports/reocr_source_ready_top20k_candidates.csv
```

Use `scripts/resolve_reocr_source_pdfs.py` to resolve a bounded batch of ranked rows that still need Filestein lookup:

```bash
uv run python scripts/resolve_reocr_source_pdfs.py \
  --candidates .workspace/reports/reocr_ranked_candidates_enriched_from_partial_broad_audit.csv \
  --existing-map review/sources/reocr_pdf_sources.jsonl \
  --out .workspace/reports/reocr_top_unresolved_filestein_resolved.jsonl \
  --update-map review/sources/reocr_pdf_sources.jsonl \
  --limit 25
```

## Provenance and sanitation helpers

The corpus package contains the shared helpers used by the corpus store, clustering, and diagnostics:

```text
jmail_utils/corpus/provenance.py
jmail_utils/corpus/sanitation.py
jmail_utils/corpus/source_artifacts.py
```

These modules classify source/provenance information, sanitation decisions, and strict source/index marker artifacts that are useful when explaining clustering and body-normalization behavior. The audit package should depend on them; clustering and corpus code should not depend on audit-only reporting modules.

## Historical issue notes

Open issues and concrete data-quality notes live under [`../issues/`](../issues/). Keep those notes issue-focused; put durable operating instructions in this `docs/` directory.

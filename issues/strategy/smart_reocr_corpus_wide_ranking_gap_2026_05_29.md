# Smart Re-OCR Corpus-Wide Ranking Gap

Status: open / split-audit, residual-artifact, and linked-cluster-delta ranker added; Vol 9 provenance normalization, known mirror-map enrichment, and Filestein resolver helper added; broader automated mirror discovery and corpus-tier calibration pending.

The current smart re-OCR manifest is a hand-curated pilot seed, not a corpus-wide candidate list. The small Tier 1/Tier 2 counts should not be interpreted as evidence that only a few dozen DOJ PDFs could benefit from smarter extraction.

## Current Scale Evidence

Known current counts:

- `emails.parquet` contains 1,057,877 distinct `doc_id` values.
- `review/manifests/reocr_pilot_candidates.jsonl` contains 46 rows total:
  - 25 Tier 1 pilot docs;
  - 16 Tier 2 pilot docs;
  - 1 Tier 2/control doc;
  - 4 control docs.
- `.workspace/out/reocr_pilot_tier1_current_nested.csv` is only the current split-audit baseline for the 25 Tier 1 seed docs:
  - 20 medium/high rows;
  - 11 docs with rows;
  - all 20 rows still `possible_missing_split=True`.
- `.workspace/out/nested_sample_rowdocs_after_eml_marker_only_context.csv` is an apples-to-apples prior row-doc sample, not a corpus-wide queue:
  - 1,861 medium/high rows;
  - 1,079 docs;
  - 1,636 rows still `possible_missing_split=True`.
- `.workspace/out/nested_current_partial_cluster_evidence.csv` is an interrupted broad audit and is too noisy to use directly, but it shows the expected scale:
  - 205,113 medium/high rows;
  - 100,403 docs;
  - 194,840 rows marked `possible_missing_split=True`;
  - 195,494 rows from `doj_epstein_files_transparency_act`.

Conclusion: a real corpus-wide smart re-OCR triage queue should likely contain thousands or tens of thousands of candidate documents after ranking and deduplication. The current 46-row manifest is intentionally small because it is source-backed and visually reviewed enough to support a first pilot.

## Why The Small Pilot Still Matters

The pilot queue is meant to validate the extraction contract, not estimate total prevalence.

It covers the main known failure classes:

- redacted and OCR-damaged `On ... wrote:` boundaries;
- generated image-summary and email-summary contamination;
- visual signature cards;
- attachment/header metadata;
- legal/footer contamination;
- clustering deltas after footer/signature cleanup;
- negative controls where a stronger model must not invent boundaries.

Those classes should become features in a corpus-wide ranker after the pilot proves the smart re-OCR schema and evaluation loop.

## Initial Ranker

An initial split-audit and residual-artifact ranker now exists:

- module: `jmail_utils/repair/audit/reocr_ranker.py`
- script: `scripts/rank_reocr_candidates.py`
- tests: `tests/test_reocr_ranker.py`

Example command:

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

Initial split-only output from the interrupted broad audit:

- 95,749 DOJ candidate docs after source filtering;
- 20,000 top rows written to scratch CSV;
- 187,104 `possible_missing_split` rows represented;
- 35,308 high rows and 160,186 medium rows represented;
- 16 source-backed seed-manifest docs found in the interrupted broad-audit candidate universe.

Current enriched output using `.workspace/out/residual_body_artifacts_after_image_descriptor_cleanup.csv`, `.workspace/out/reocr_cluster_delta_generated_summary_cleanup.csv`, and Vol 9 provenance normalization:

- 98,300 DOJ candidate docs after source filtering;
- 191,038 `possible_missing_split` rows represented;
- 36,775 high rows and 163,340 medium rows represented;
- 452 artifact rows across 230 artifact-bearing DOJ docs;
- 10 cluster-delta docs represented from the generated-summary cleanup comparison;
- 14 added linked-document relationships represented by those cluster deltas;
- all 10 cluster-delta docs appear in the capped top 20,000, ranked between 9,462 and 18,337;
- 22 source-backed seed-manifest docs found;
- 149 candidate docs have known `source_pdf_url` values across the full candidate queue;
- 124 of the capped top 20,000 rows have known `source_pdf_url` values, while 19,876 still require mirror lookup;
- `EFTA01345530` enters the top 20,000 because generated-summary residue is now scored in addition to its split-audit row.

Useful score buckets in the capped top 20,000 after linked-cluster integration:

- 13 docs score at least 300;
- 87 docs score at least 200;
- 1,540 docs score at least 100;
- 4,203 docs score at least 75;
- 13,132 docs score at least 50;
- the capped row 20,000 score is 40.37.

Current ranker-generated corpus tiers in the capped top 20,000:

- 1,540 `corpus_a_score_ge_100` docs;
- 2,663 `corpus_b_score_ge_75` docs;
- 8,929 `corpus_c_score_ge_50` docs;
- 6,868 `corpus_d_score_ge_40` docs.

Current written-slice source readiness by corpus tier:

- A tier: 107 source-known docs and 1,433 docs still needing mirror lookup;
- B tier: 1 source-known doc and 2,662 docs still needing mirror lookup;
- C tier: 11 source-known docs and 8,918 docs still needing mirror lookup;
- D tier: 5 source-known docs and 6,863 docs still needing mirror lookup.

Expanded source-ready manifest:

- The historical `issues/smart_reocr_source_ready_top20k_candidates_2026_05_29.csv` contains the 124 source-ready rows from the capped top-20k queue; regenerate future source-ready queues under `.workspace/reports/`.
- Tier split: 107 A, 1 B, 11 C, and 5 D rows.
- Main review-focus labels: 56 quoted-reply plus forwarded-header segmentation rows, 48 quoted-reply segmentation rows, 8 forwarded-header segmentation rows, 6 generated-summary residue rows, and 6 linked-cluster delta rows.

The whole 98,300-doc candidate universe also contains 77,690 `corpus_e_score_lt_40` docs below the current review cutoff. These buckets are triage thresholds, not validated quality tiers. They support the user's expectation that a real corpus-wide queue should contain thousands of candidates once the 46-row source-backed pilot manifest is expanded.

Previous enriched output before Vol 9 normalization required `--include-unknown-source`:

- 98,293 candidate docs;
- 95,879 `doj_epstein_files_transparency_act` docs plus 2,414 `unknown` docs;
- 452 artifact rows across 230 artifact-bearing docs;
- 461 `unknown` docs in the top 20,000.

Artifact-only command for generated-summary/layout residue:

```bash
uv run python scripts/rank_reocr_candidates.py \
  --artifact-csv .workspace/out/residual_body_artifacts_after_image_descriptor_cleanup.csv \
  --seed-manifest review/manifests/reocr_pilot_candidates.jsonl \
  --source-pdf-map review/sources/reocr_pdf_sources.jsonl \
  --out .workspace/reports/reocr_ranked_artifact_only_candidates.csv \
  --summary .workspace/reports/reocr_ranked_artifact_only_candidates_summary.json \
  --limit 5000
```

Artifact-only output:

- 230 docs;
- 452 artifact rows;
- all 230 docs classified as `doj_epstein_files_transparency_act` after Vol 9 source normalization;
- 9 artifact-only docs have known `source_pdf_url` values, while 221 still require mirror lookup.

The current ranker is deliberately transparent and heuristic. It scores doc-level aggregates from row-level split-audit evidence, residual artifact evidence, and linked-cluster delta evidence: possible-missing counts, severity, evidence score, quoted-to-lead ratio, explicit forward/original markers, compact headers, redacted/OCR-damaged `On ... wrote:` boundaries, generated-summary residue, visual/chart residue, cleanup-driven cluster membership changes, and already-split penalties.

Source-check sanity sample:

- Top ranked doc from this run: `EFTA02202116`.
- Filestein raw PDF: `https://filestein.com/pdf/499876`.
- Visual finding: the PDF spans 11 pages / `EFTA02202116` through `EFTA02202126`; rendered pages show a real multi-message travel thread with many redacted `On ... wrote:` boundaries, mailto fragments, OCR-damaged characters, and page-level thread slices. This is a legitimate smart re-OCR / segmentation candidate, not merely an OCR-to-OCR text comparison.
- Second ranked doc after resolver pass: `EFTA02064991` / Filestein `https://filestein.com/pdf/400499`.
- Visual finding: the PDF spans 8 pages; rendered pages 1-2 show a dense real reply chain with quoted `On ... wrote:` and `Original Message` boundaries, redactions, and stacked quote prefixes. This validates the resolver output on a top-ranked document and supports keeping it high in the smart re-OCR queue.
- First newly resolved doc from the next Filestein batch: `EFTA02150123` / Filestein `https://filestein.com/pdf/461325`.
- Visual finding: the PDF spans 15 pages / `EFTA02150123` onward; rendered pages 1-2 show a real email thread around `The Hodges for GM of the Island`, including visible `On ... wrote:` boundaries, stacked `From` / `Sent` / `To` / `Subject` blocks, redactions, visual image placeholders, and page-level thread slices. This validates the latest resolver batch on a high-ranked document.
- First visually checked doc from the automated `--update-map` resolver batch: `EFTA01421706` / Filestein `https://filestein.com/pdf/70515`.
- Visual finding: the PDF spans 29 pages / `EFTA01421706` onward; rendered pages 1-2 show a real `Rothschild - Being shown an offer!` thread with visible `On ... wrote:` boundaries, stacked headers, redactions, DB signature/contact material, and quoted message slices. This validates the in-place map update workflow on a high-ranked document.
- First visually checked doc from the next resolver batch: `EFTA02206184` / Filestein `https://filestein.com/pdf/502157`.
- Visual finding: the PDF spans 46 pages / `EFTA02206184` onward; rendered pages 1-2 show a real `Round Trip ticket Barcelona/Miami` thread with nested `On ... wrote:` boundaries, redactions, repeated Centurion Relationship Manager signature/contact blocks, and page-continuation slices. This validates that the expanded source-known A-tier queue is surfacing real split-boundary work, not just OCR text similarity.
- First visually checked doc from the following resolver batch: `EFTA01891465` / Filestein `https://filestein.com/pdf/282225`.
- Visual finding: the PDF spans 5 pages / `EFTA01891465` onward; rendered pages 1-2 show a dense short-message conversation with many real `On ... wrote:` boundaries, redactions, interleaved one-line replies, and visible page-continuation. This is a strong split-boundary source check for ranker signals around repeated Gmail-style quoted messages.
- Top artifact-only doc: `vol00009-efta00083075-pdf` / Filestein `https://filestein.com/pdf/852792`.
- Visual finding: the PDF spans 72 pages / `EFTA00083075` through `EFTA00083146`; rendered pages show large redaction blocks, ordinary email body text, attachment metadata, and visible link-preview/image-placeholder cards. This validates artifact ranking as a layout/content separation signal, but not every artifact phrase is source-generated summary prose.
- Second artifact-only doc: `vol00009-efta00040288-pdf` / Filestein `https://filestein.com/pdf/849798`.
- Visual finding: Filestein identifies DataSet 9 and a 55-page range, `EFTA00040288` through `EFTA00040342`; rendered pages show a real DOJ PDF with large redactions, email headers, link-preview boxes, and nested forwarded-message structure. This independently supports treating `volNNNNN-eftaNNNNN-pdf` ids as DOJ/EFTA official-release rows.

## Remaining Missing Pieces

The repo now has a broader doc-level candidate ranker that combines split-audit, artifact, and linked-cluster delta evidence. The remaining gaps are mirror discovery, corpus-tier calibration, and human/source validation.

The next ranker pass should add or refine:

- more raw PDF availability discovered from Filestein/Yirah or other mirrors;
- explicit corpus-scale tier labels that do not reuse the pilot `Tier 1` / `Tier 2` meaning;
- additional provenance normalization only if future non-Vol 9 DOJ-shaped ids appear;
- source family filters that keep Yahoo/Ehud EML and mixed-provenance edge cases out of the DOJ PDF queue.

The fuller ranker should continue to output:

- `doc_id`;
- candidate score;
- source PDF URL if known;
- source family;
- top reason families;
- row counts by severity;
- `possible_missing_split` count;
- whether the doc already appears in the source-backed pilot manifest;
- whether raw PDF mirror lookup is still required.

## Guardrails

- Do not feed the interrupted broad audit or the ranked CSV directly to a model. They are triage artifacts, not visually verified extraction inputs.
- Do not mix Yahoo/Ehud EML parser failures into a DOJ PDF re-OCR queue.
- Do not count mixed-provenance issue rows as representative corpus-wide failures.
- Do not treat current split-audit row count as the only ranking signal; generated-summary and clustering cases can have no current medium/high split rows and still be important.

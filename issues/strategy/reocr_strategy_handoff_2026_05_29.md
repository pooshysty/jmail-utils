# Smart Re-OCR Strategy Handoff

Date: 2026-05-29

Status: open / consolidated handoff memo.

This memo replaces the older split between a new-agent handoff and a separate smart re-OCR strategy report. It exists to preserve the useful outcomes from the canonicalization pass without forcing future readers to reconcile overlapping documents.

## Objective

Prepare a selective DOJ/EFTA PDF smart re-OCR pilot that can be run later with a stronger multimodal model and a strict structured-output schema.

The goal is not prettier text. The goal is fewer source-backed canonicalization, split-boundary, and clustering errors without losing provenance or creating new cluster glue.

Do not implement smart re-OCR as the next default action just because this memo exists. The immediate next work is to package and validate a small pilot with source-backed examples, then decide whether model extraction improves measurable outcomes.

## Scope Boundary

Use this workflow for:

- DOJ/EFTA official-release PDFs.
- Volume-style DOJ ids such as `volNNNNN-eftaNNNNN-pdf`, which are normalized into the DOJ source family by the current ranker.
- Rows where raw PDF mirrors can be fetched and visually inspected, especially through Filestein `/Document/{DOC_ID}` to `/pdf/{id}`.
- Documents whose current body text visibly disagrees with rendered source pages.

Do not use this workflow for:

- Yahoo leak rows.
- Ehud Barak reconstructed leak rows.
- Known mixed-provenance DDOS issue rows.

Yahoo/Ehud rows are raw EML-derived records. Their hard problems are EML parsing, MIME/body stripping, quote-history duplication, transport headers, and attached-message segmentation. Track those in `issues/eml_parser_issues.md`.

## Read These First

- `issues/strategy/canonicalization_strategy_intuitions_2026_05_29.md`: conceptual failure taxonomy and why heuristics are probes/guardrails, not the final fix.
- `issues/strategy/smart_reocr_pilot_candidates_2026_05_29.md`: source-backed starter queue, controls, and explicit EML out-of-scope rows.
- `review/manifests/reocr_pilot_candidates.jsonl`: canonical source-backed starter manifest for the same queue.
- `issues/strategy/smart_reocr_corpus_wide_ranking_gap_2026_05_29.md`: scale evidence, ranker status, mirror-lookup gaps, and corpus-tier caveats.
- `.workspace/reports/reocr_source_ready_top20k_candidates.csv`: regenerated source-ready slice of the capped top-20k ranker output for review after the small pilot seed.
- `issues/eml_parser_issues.md`: separate Yahoo/Ehud EML workstream.
- `issues/mixed_thread_ddos_docs.md`: mixed-provenance DDOS contamination that should not drive general heuristics.

## Current Repo State

Deterministic cleanup and audit work already produced useful guardrails:

- Source-marker cleanup is implemented in body normalization for strict EFTA/source markers.
- Split-boundary audit remains diagnostic and can emit bounded review queues.
- Re-OCR candidate ranking exists at `scripts/rank_reocr_candidates.py`.
- Source-ready manifest export exists at `scripts/export_reocr_source_ready_manifest.py`.
- The ranker accepts cluster-delta CSVs with `--cluster-delta-csv`; no checked-in cluster-delta generator script currently exists.
- Filestein PDF resolver support exists at `scripts/resolve_reocr_source_pdfs.py`.

The tracked pilot queue is intentionally small:

- `review/manifests/reocr_pilot_candidates.jsonl` has 46 rows.
- Tier 1 / Tier 2 in that file mean small pilot-review batches, not corpus-scale priority tiers.
- The Tier 1 split-audit baseline from 2026-05-29 scanned 25 docs and found 20 medium/high nested-message rows across 11 docs. All 20 emitted rows were still `possible_missing_split=True`.

The broader ranker shows this is not a 46-document problem:

- The current enriched broad-audit ranker produced 98,300 DOJ candidate docs after source filtering.
- The capped top 20,000 queue includes split-audit, residual-artifact, and linked-cluster-delta signals.
- 149 docs currently have known raw PDF URLs across the full candidate queue.
- The historical source-ready queue had 124 rows; regenerate current source-ready queues under `.workspace/reports/`.
- Corpus-scale tiers come from `corpus_priority_tier`; PDF availability comes from `source_readiness`. Keep those separate.

Treat the ranker outputs as triage artifacts, not model-ready truth.

## Why Re-OCR Is Worth Testing

Manual heuristics reduced noise and made the failure taxonomy clearer, but the marginal return is declining. Remaining DOJ/PDF failures often require visual layout reconstruction that parquet OCR already damaged:

- Redacted `On ... wrote:` boundaries split across visual line fragments.
- Header fields broken by OCR line wrapping, redaction tags, or generated descriptions.
- Visual signature cards and legal footers inserted as ordinary prose.
- Generated image summaries such as `This image is not a chart` or `Key Information`.
- Attachments, source stamps, Bates/source ids, and document ids mixed into body text.
- Single-line OCR collapses where line offsets are not enough for safe automatic repair.

These are cases where a stronger multimodal extraction pass can beat more regex work, but only if output is constrained, source-referenced, and evaluated.

## Source-Check Rules

For DOJ/EFTA PDFs:

1. Open `https://filestein.com/Document/{DOC_ID}`.
2. Extract `data-pdf-url`, usually `/pdf/{numeric_id}`.
3. Download `https://filestein.com/pdf/{numeric_id}`.
4. Render pages, for example with `pdftoppm -png -r 180`.
5. Inspect rendered pages visually.

Do not compare Filestein OCR text to parquet OCR text and treat that as validation. That only compares one OCR output to another.

For Yahoo/Ehud examples:

- Use local raw EML files under `data/`.
- Keep `data/` untracked and out of commits.
- Do not use the Filestein PDF workflow.

## Candidate Selection

Start with a ranked queue, not full-corpus model calls.

High-priority DOJ candidates include:

- reviewed official-release docs labeled `incorrectly_unsplit`, `partially_split_missing_boundary`, or persistent medium/high split-audit rows;
- docs with generated-summary residue in current normalized body text;
- redacted or OCR-damaged `On ... wrote:` evidence visible in raw PDF pages;
- empty or near-empty canonical lead-ins where the PDF visibly has body text;
- high quoted-to-lead burden where the source image shows multiple messages;
- docs whose linked-cluster membership changed after footer/signature/generated-summary cleanup;
- docs whose related evidence is dominated by legal disclaimers, source stamps, attachment lists, or signature cards.

Lower-priority candidates include:

- rows already cleanly handled by deterministic cleanup and stable in audits;
- rows whose only issue is source-stamp leakage already removed from canonical body views;
- docs where the split audit finds normal forwarded context rather than a missing source split.

Refresh the broad ranked queue before any model call:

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

Use `scripts/export_reocr_source_ready_manifest.py` when the handoff needs model-reviewable source-known candidates rather than the raw ranked queue. Write regenerated queues under `.workspace/reports/`.

## Model Task Definition

The model should transcribe and segment visible email evidence. It should not summarize.

Core instructions:

- Use only visible content.
- Do not infer hidden redacted names, senders, dates, domains, or subjects.
- Preserve page order and reading order.
- Segment visible email conversations into message units when visible boundaries indicate a reply, forward, attached message, or original message.
- Preserve visible email headers as headers, not body text.
- Mark redactions explicitly.
- Keep DOJ/source stamps, Bates-like ids, confidentiality stamps, attachment lists, legal footers, and visual signature cards out of canonical `body_text`.
- Preserve uncertainty with confidence fields instead of guessing.
- Include page and region references for every extracted segment and artifact.

Known DOJ/Epstein extraction traps:

- Redacted senders can make an `On <date> ... wrote:` boundary appear as a date line followed by a separate `wrote:` line.
- OCR may damage `wrote:` as `wro e:`, `wro=e:`, or `wrot=:`.
- Attachment lists can appear before the real body.
- Generated OCR summaries are not visible email prose.
- Legal disclaimers and source stamps are not message body text.
- Yahoo/Ehud raw EML rows are out of scope.

## Output Contract

Use JSONL or one JSON document per source PDF. Keep raw OCR replacement, canonical body views, and provenance metadata separate.

Minimum top-level shape:

```json
{
  "doc_id": "EFTA01268347",
  "source_pdf_url": "https://filestein.com/pdf/3405",
  "pages": [],
  "message_segments": [],
  "source_artifacts": [],
  "attachments": [],
  "visual_signature_cards": [],
  "legal_footers": [],
  "uncertain_regions": [],
  "model_notes": []
}
```

Minimum `message_segments` shape:

```json
{
  "segment_id": "EFTA01268347:m1",
  "role": "current|quoted|forwarded|original|attached_message|unknown",
  "page_refs": [{"page": 1, "region": "top|middle|bottom|unknown"}],
  "headers": {
    "from": {"text": "visible text or null", "confidence": "high|medium|low"},
    "sent": {"text": "visible text or null", "confidence": "high|medium|low"},
    "to": {"text": "visible text or null", "confidence": "high|medium|low"},
    "cc": {"text": "visible text or null", "confidence": "high|medium|low"},
    "subject": {"text": "visible text or null", "confidence": "high|medium|low"}
  },
  "body_text": "visible body text only",
  "signature_text": "sign-off and human signature if part of the message",
  "excluded_footer_ids": [],
  "boundary_evidence": ["Original Message", "On ... wrote", "Begin forwarded message"],
  "redactions": [{"kind": "black_box|placeholder|unknown", "near_text": "On Jan 15, 2019"}],
  "confidence": "high|medium|low"
}
```

Important distinctions:

- `body_text` contains actual message prose.
- `signature_text` contains sign-offs and normal human signatures when part of the message.
- `visual_signature_cards` contains separate card-like logos, addresses, phone blocks, and generated contact summaries.
- `legal_footers` contains institutional disclaimers.
- `source_artifacts` contains EFTA ids, DB-SDNY, SDNY_GM, confidentiality stamps, Bates-like ids, and similar release/provenance markers.

## Evaluation Gates

Do not accept re-OCR output because it looks cleaner.

Required checks:

- Visually spot-check rendered pages for every pilot batch.
- Compare old body views vs re-OCR body views: lead-in token count, quoted token count, quoted-to-lead ratio, low-information flags, and generated-summary residue.
- Rerun reviewed-doc split audit and prior-sample row-doc audit.
- Rerun bounded linked-cluster build only after body text changes affect clustering inputs.
- Compare meaningful cluster memberships, not cluster ids.
- Inspect linked-cluster deltas where components merge or split.
- Verify source artifacts remain available in sidecars and absent from canonical body text.
- Verify false-positive traps remain preserved: ordinary prose mentioning attachments, scheduling or one-word sign-offs, address-like words such as `circle` or `mobile`, and normal forwarded context.

Pilot acceptance thresholds:

- No generated summary prose appears in canonical body text.
- No new legal-footer/signature-card body overlap dominates linked evidence.
- Reviewed true missing-split examples improve or remain audit-visible.
- Reviewed no-split/normal-forward examples do not become high-confidence split repairs.
- Cluster largest size does not grow unexpectedly.
- Any meaningful cluster merge has a source-backed explanation.

## Integration Plan

1. Build or refresh the candidate queue.
2. Run a small 25 to 50 PDF pilot after manager approval.
3. Store pilot outputs under `.workspace/out/reocr_pilot_YYYY_MM_DD/` with original parquet body, rendered pages, model JSON, and comparison summaries together.
4. Add sidecar ingestion keyed by `doc_id`, page, and segment id. Do not overwrite `emails.parquet`.
5. Add a body-view adapter that can use selected sidecar `message_segments` for allowlisted docs.
6. Compare split-audit, row-doc sample, and bounded linked-cluster outcomes before accepting outputs.
7. Expand only to high-confidence candidate families after the pilot shows stable gains.

Avoid:

- Replacing parquet text in place.
- Using model output without page references.
- Treating model summaries as transcript.
- Mixing EML parser fixes into the PDF re-OCR workflow.
- Letting model output silently erase redactions, source stamps, or uncertain regions.
- Continuing broad regex work unless it is needed as an evaluation probe or safety guardrail.

## Practical Next Step

Review `review/manifests/reocr_pilot_candidates.jsonl`, refresh the DOJ-only ranked queue, and prepare a manager-readable pilot package.

The package should include:

- candidate docs and source PDF URLs;
- reason families and expected extraction behavior;
- controls where stronger extraction must not invent a split;
- old body-view snippets and source-render references;
- the validation checks that will decide whether the pilot helped.

The success criterion is fewer source-backed split/canonicalization errors without new clustering glue or lost provenance.

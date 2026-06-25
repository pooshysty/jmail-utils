# Source And Damage Taxonomy

The corpus should be reviewed as a set of source families, not as one uniform email dataset. Each family has different failure modes, and a good validation batch should sample across those families before changing clustering, splitting, entity resolution, or re-OCR strategy.

The stable `source_key` values come from `jmail_utils/corpus/provenance.py`. Use `jmail audit source-summary` to see their current corpus counts and bounded examples.

## Current Source Keys

| `source_key` | What it means | Common damage modes | Review implications |
|---|---|---|---|
| `jeeproject_yahoo_leak` | DDOS/JEE Project Yahoo material, parsed from old Yahoo-era EML. | Old-client quoting, MIME/attachment conventions, repeated forwarded headers, subject-bucket documents, transport-header leakage. | Review split hypotheses carefully: quoted history and already-split same-document rows are common. Sample both single-row and multi-row docs. |
| `ehud_barak_reconstructed_leak` | DDOS Ehud Barak reconstructed/Gmail-like leak material. | HTML-like source cast into EML, reconstruction artifacts, parser artifacts, body stripping, quote history, mixed imported rows. | Treat row/document shape as low-trust. Keep DDOS mixed-provenance cases out of validation truth sets unless the review is specifically about contamination. |
| `doj_epstein_files_transparency_act` | DOJ/EFTA PDF releases and volume-style EFTA PDF document IDs. | OCR damage, redactions, Bates/source stamps, legal-production duplicates, generated image summaries, under-split or over-split rendered PDFs. | Source validation often requires the PDF image, not only parquet text. Separate source-marker leakage from true embedded-message splits. |
| `house_oversight_release` | House Oversight release rows, including original-drop metadata. | PDF/rendering artifacts, release-batch variance, redactions, OCR/split-boundary damage. | Sample separately from DOJ/EFTA even when both are official releases; release processes and artifacts can differ. |
| `mixed_provenance` | A document whose rows disagree on source classification. | Known DDOS import contamination between Yahoo and Ehud/Barak-style rows; possible bad grouping. | Do not treat as a real cross-source thread by default. Use as a contamination audit bucket, not as ordinary clustering validation. |
| `unknown` | Rows/documents that do not match current metadata rules. | Missing or stale metadata, unrecognized source formats, classifier gaps. | Sample periodically. Either improve metadata classification or keep them out of source-specific benchmarks. |

## Damage Classes To Sample

A useful review batch should include more than "top-scoring bad examples." At minimum, sample these classes when outcome changes are being evaluated:

- source family: each `source_key`, including `unknown` and `mixed_provenance`;
- document shape: single-row docs, multi-row docs, largest docs per source;
- split-boundary evidence: likely missing split, likely already split, quote-history/forwarded-wrapper, low-trust candidate;
- OCR/source-artifact evidence: Bates/source stamps, confidentiality stamps, generated image summaries, redaction artifacts;
- entity/contact evidence: placeholder domains, suspicious reconstructed emails, rejected aliases, manually merged groups;
- cluster shape: singleton docs, small related clusters, largest clusters, and clusters affected by sanitation decisions.

## Review Labels

Keep labels simple and source-backed. For split review queues, use:

- `yes`: the candidate should be split into a separate message;
- `no`: the candidate is quote history, source context, or already represented elsewhere;
- `uncertain`: the reviewer cannot decide from current parquet/rendered context.

Use `review_note` for the reason, especially when the reviewer checked a source PDF/raw EML. If the right fix is not a split, say so: examples include source-marker extraction, contact override, source-verification, re-OCR, or no repair.

## Commands

Start with source strata:

```bash
uv run jmail audit source-summary \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/source_summary.json \
  --samples-out .workspace/reports/source_review_samples.csv
```

Generate split-boundary evidence and a bounded label queue:

```bash
uv run jmail audit nested-messages \
  --file .workspace/data/emails.parquet \
  --cluster-map maps/linked_document_clusters.jsonl \
  --out .workspace/reports/nested_message_candidates.csv

uv run jmail audit split-review-queue \
  --audit-csv .workspace/reports/nested_message_candidates.csv \
  --out .workspace/reports/split_review_queue.csv \
  --limit 200 \
  --per-bucket 5
```

Audit questionable email terms:

```bash
uv run jmail audit entity-emails \
  --entity-tables maps \
  --rows-out .workspace/reports/entity_email_audit_rows.csv
```

## How This Relates To Benchmarks

Parity snapshots report drift. Labels explain whether drift is good or bad.

Promote a reviewed example into a benchmark only when the expected outcome is clear and source-backed. Keep ambiguous rows in review queues instead of turning them into brittle tests.

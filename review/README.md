# Review

This directory is for review workflows and human judgment. It is separate from
`maps/`.

`maps/` contains generated runtime artifacts. Rebuild those from the corpus,
entity code, cluster code, and reviewed inputs.

`review/` contains review queues, human decisions, and small source/support
records that make those decisions reproducible.

The practical flow is:

```text
generated queue -> human decision JSONL -> regenerated maps/reports
```

## Layout

```text
review/
  queues/      generated review queues that the local UI can open
  labels/      human decisions from review queues
  overrides/   human participant-entity decisions consumed when maps rebuild
  sources/     source lookup records used to link review cases to native files
  manifests/   curated review/evaluation manifests
```

## Current UI

The active review UI is the document-review surface:

```bash
uv run jmail review build-queue \
  --file .workspace/data/emails.parquet \
  --out review/queues/document_review_queue.jsonl \
  --preview-tsv review/queues/document_review_queue.tsv

uv run jmail review serve documents \
  --queue review/queues/document_review_queue.jsonl \
  --decisions review/labels/document_review_decisions.jsonl
```

It reviews split-boundary and duplicate/thread-family cases. Decisions are
append-only records in `labels/document_review_decisions.jsonl`.
The note field has a microphone button; configure `JMAIL_STT_COMMAND` for local
Whisper-style transcription or `OPENAI_API_KEY` for hosted transcription. The
hosted path defaults to `gpt-4o-transcribe` with English review-note context.

There is also a minimal entity-review placeholder:

```bash
uv run jmail review serve entities \
  --maps-dir maps \
  --overrides-dir review/overrides
```

That page reads the existing generated entity queues from `maps/` and the
existing manual overrides from `review/overrides/`. The older entity-review UI
was removed because it was not worth preserving as product UI. The placeholder
keeps the workflow visible and gives the rebuild a home without pretending the
full reviewer experience has been rebuilt.

## Buckets

### `queues/`

Generated queues for a review UI. They are convenient snapshots, not durable
truth. The current first-class queue is:

- `queues/document_review_queue.jsonl`: split-boundary and duplicate-cluster
  cases for `jmail review serve documents`.

### `labels/`

Human decisions produced by a review task.

- `labels/document_review_decisions.jsonl`: decisions saved by the current
  document-review UI.
- `labels/split_boundary.jsonl`: older imported split-boundary labels retained
  as durable reviewed facts.

### `overrides/`

Human/manual participant-entity decisions used when rebuilding `maps/`.

- `overrides/entity_names.jsonl`: anchor and variant decisions for entity
  groups.
- `overrides/entity_group_links.jsonl`: reviewed group-to-root merges.
- `overrides/suspicious_email_terms.jsonl`: audit flags for suspicious or
  source-unverified email terms. These feed `jmail audit entity-emails`; they
  do not rewrite entity maps by themselves.

These are not generated maps. They are reviewed inputs that map generation and
parity checks consume.

### `sources/`

Source lookup records. These are support data for review cases, not generated
runtime maps.

- `sources/reocr_pdf_sources.jsonl`: source-checked links from EFTA/DOJ document
  ids to native PDF URLs. The document-review UI uses this for source pills.

### `manifests/`

Curated lists used for targeted review or evaluation.

- `manifests/reocr_pilot_candidates.jsonl`: curated OCR/source-quality pilot
  cases. Re-OCR is currently only a recommendation checkbox in the active
  document-review UI, not a separate review workflow.

## TODO: Entity Review

The minimal entity page should become a real workflow only when we need more
entity labels. The rebuild should:

- present anchor cases from `maps/entity_group_anchor_queue.jsonl`;
- present alias/variant cases from `maps/entity_group_review_queue.jsonl`;
- show existing last-row-wins decisions from `review/overrides/`;
- save new anchor, alias, and group-link decisions back to
  `review/overrides/`;
- rerun map generation and parity checks after review.

Until then, `review/overrides/` remains the durable manual input from prior
entity review, and `jmail review serve entities` is intentionally a read-only
placeholder.

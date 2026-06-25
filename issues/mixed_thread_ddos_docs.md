# mixed_thread_ddos_docs

Status: open / core guardrails implemented; validation-specific exclusion remains.

These are the known `doc_id` values where rows from the DDOS-derived leak imports were stitched into the same published Jmail document even though they are clearly unrelated threads.

## Main point

This is **not** an official-release mixing problem.

All known mixed-provenance cases share the same broader source family: they come from the DDOS-side imports rather than from DOJ / EFTA or House Oversight releases. The row-level clash is specifically between:

- `jeeproject_yahoo_leak`
- `ehud_barak_reconstructed_leak`

The rows inside each affected `doc_id` are from different inboxes, different senders / recipients, different dates, and different real-world threads. The most plausible explanation is a one-off import bug when some DDOS-derived material was loaded into the Jmail corpus.

## Why this matters

If code assumes `doc_id` is a trustworthy thread boundary, these documents silently contaminate:

- query dumps,
- thread clustering,
- provenance classification,
- any validation workflow that compares hacked data against official releases.

The loader should therefore preserve row-level source families and mark the document as `mixed_provenance` when the rows disagree.

## Current repo state

- `jmail_utils/corpus/documents.py` preserves row-level source keys on hydrated documents and marks disagreeing documents as `document_source_key = mixed_provenance`.
- `jmail_utils/corpus/source_summary.py` reports document-level `mixed_provenance` buckets and keeps the row-level source keys in review samples.
- `jmail_utils/corpus/sanitation.py` emits `meta_document_source_key` and `meta_row_source_keys` in sanitation decisions.
- `tests/test_source_summary.py`, `tests/test_corpus_documents.py`, and `tests/test_sanitation_units.py` cover mixed-provenance surfacing and pre-clustering explosion.
- A real-corpus `source-summary` run on `emails.parquet` reports 3 mixed-provenance documents and 19 rows, matching the known DDOS contamination set below.

## Known affected documents

### `3ac340832f29c11538fbe2d6f75e8bcc`

- Row-level source families: `jeeproject_yahoo_leak`, `ehud_barak_reconstructed_leak`
- DDOS-side issue: one Yahoo leak message was appended to an unrelated Ehud Barak reconstructed thread bundle.
- Why it is obviously unrelated:
  - different inboxes: `jeeproject@yahoo.com` vs `ehbarak1@gmail.com`
  - different date ranges: `2008-01-12` vs `2013-04-20` through `2014-02-25`
  - different participants and thread content
- Example rows:
  - Yahoo row: `bc7f059c5510eb18491a0af1d2cc353a`, subject `update`, sender `Cecilia Steen <cecilia.steen@gmail.com>`
  - Ehud rows: `2419a7cb54f449f68ff9fe94e5071ba5`, `8b3b3568f268533623cee4433e1a93ed`, `adca5d7c2ed6d0f01937aa03a8deec7e`, etc.

### `5494af1f14a8c19939968c3e9e2d4f79`

- Row-level source families: `jeeproject_yahoo_leak`, `ehud_barak_reconstructed_leak`
- DDOS-side issue: one Yahoo leak message was appended to an unrelated Ehud / Lesley / Nili thread.
- Why it is obviously unrelated:
  - different inboxes: `jeeproject@yahoo.com` vs `ehbarak1@gmail.com`
  - different date ranges: `2008-02-05` vs `2015-09-11` to `2015-09-12`
  - different sender / recipient sets and different conversational context
- Example rows:
  - Yahoo row: `d18ad54aa4bcddc4a0343c807b202bfc`, subject `question`, sender `<Maemarcia@aol.com>`
  - Ehud-side rows: `6e86f4c30ee28af846c962deb4bacd7a`, `2773916115c8cf27e6603d4b276900d1`, `da3fb6355c69d8d2b2907a9738e2588d`, etc.

### `d48788168076b999d36c4f3ccb75ba2f`

- Row-level source families: `jeeproject_yahoo_leak`, `ehud_barak_reconstructed_leak`
- DDOS-side issue: one Yahoo leak message was appended to an unrelated Ehud / Sultan meeting thread.
- Why it is obviously unrelated:
  - different inboxes: `jeeproject@yahoo.com` vs `ehbarak1@gmail.com`
  - different date ranges: `2008-04-06` vs `2014-07-15` and `2015-06-18`
  - different participants and different thread subject usage
- Example rows:
  - Yahoo row: `78838fa7d3c6d5d711fafb62d4b98e9f`, subject `meeting`, sender `<jpm6929@aol.com>`
  - Ehud-side rows: `74b885964f3497c3fa27834dc6950eca`, `38b93fa63f1a5cc3d71b83f8899a9b17`

## Recommended handling

- Keep row-level source-family metadata on every loaded document.
- Mark any disagreeing document as `document_source_key = mixed_provenance`.
- Treat these as import-path contamination, not as real mixed threads.
- When validating leaked material against official releases, exclude or specially flag these `doc_id` values so they do not skew any matching logic.

## Success criteria

- Mixed-provenance documents remain explicitly marked instead of silently treated as ordinary thread documents.
- Validation jobs can exclude or separately report the known affected `doc_id` values.
- Clustering logic does not use these documents as broad glue between unrelated source families.

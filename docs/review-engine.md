# Review Engine V1

The review engine is a lightweight local loop for ambiguous document cases. It
does not repair the corpus by itself. It builds JSONL queues from existing audit
evidence, serves a local browser reviewer, and appends structured human
decisions to tracked JSONL under `review/labels/`.

## Build a Queue

```bash
uv run jmail review build-queue \
  --file .workspace/data/emails.parquet \
  --out review/queues/document_review_queue.jsonl \
  --preview-tsv review/queues/document_review_queue.tsv
```

By default this includes:

- split-boundary candidates from `jmail audit nested-messages`;
- probable duplicate/thread-family cases from linked cluster artifacts in
  `maps/`;
- source-stratified ordering across task, source key, and review bucket;
- Jmail links inside each document cell;
- reviewed DOJ source-PDF links from
  `review/sources/reocr_pdf_sources.jsonl` when available;
- bounded previews of the current parquet split.

The mixed queue defaults to the full generated ambiguous queue after the split
scan step. It does not apply total, split-case, cluster-case, or per-bucket case
caps by default. The split scanner still uses a per-source document cap for
interactive builds; pass `--split-scan-limit-per-source -1` for an exhaustive
split scan.

Use explicit bounds for smoke runs or intentionally sampled review batches:

```bash
uv run jmail review build-queue \
  --file .workspace/data/emails.parquet \
  --out review/queues/split_only_review_queue.jsonl \
  --skip-clusters \
  --split-min-severity high \
  --split-scan-limit-per-source 250
```

Use `--limit`, `--split-limit`, `--split-per-bucket`, or `--cluster-limit` to
cap generated cases. Keep generated queue files under `review/queues/` unless
you are writing an unrelated ad hoc report.

## Review in Browser

```bash
uv run jmail review serve documents \
  --queue review/queues/document_review_queue.jsonl \
  --decisions review/labels/document_review_decisions.jsonl
```

Open the printed `review_url`. The browser UI can filter the loaded queue by all,
split, or cluster cases and shows progress through the current filter. The
server indexes the JSONL file and pages sidebar summaries into the browser, then
loads one full case at a time; this keeps full generated queues usable without
shipping the entire queue to the UI. Each document cell includes source badges,
normalized EFTA/House identifiers where available, Jmail/source link pills, the
current parquet split, the candidate split or duplicate-cluster hypothesis, and
a readable evidence summary with raw JSON behind an expander. Saving appends a
JSONL decision record. Re-reviewing a case appends a new row; consumers should
use last-row-wins semantics.

The note field includes a `Microphone` button. It records audio in the browser
and sends it only to the local review server for transcription, then appends the
transcript to `Reviewer note`.

Transcription is optional. Configure one backend:

- local Whisper medium or another command with `JMAIL_STT_COMMAND`, for example
  a command that accepts an audio file path and prints transcript text to
  stdout;
- OpenAI hosted transcription with `OPENAI_API_KEY`, optionally setting
  `JMAIL_STT_MODEL` (defaults to `gpt-4o-transcribe`; set `whisper-1` if you
  specifically want hosted Whisper).

For local commands, `{audio}`, `{output}`, and `{outdir}` placeholders are
expanded when present. Without placeholders, the audio path is appended as the
last argument.

Hosted transcription defaults to English review-note dictation context. Override
that with `JMAIL_STT_LANGUAGE` or `JMAIL_STT_PROMPT` if the review notes are not
English or need different vocabulary.

## Review from CLI

```bash
uv run jmail review decide \
  --queue review/queues/document_review_queue.jsonl \
  --case-id split_boundary:EFTA01268347:row-1:0:0 \
  --decision proposed_split_correct \
  --selected-proposal-id split-candidate-0 \
  --note "Raw PDF confirms the redacted-sender boundary." \
  --recommend-reocr
```

Check coverage:

```bash
uv run jmail review summary \
  --queue review/queues/document_review_queue.jsonl \
  --decisions review/labels/document_review_decisions.jsonl
```

## Decision Format

Decision records use `record_type=document_review_decision`. Each row contains:

- the reviewed `case_id`, task type, source key, and doc ids;
- the selected structured decision;
- optional reviewer and natural-language reviewer note;
- `documents_have_identical_emails`, a duplicate-cluster-only checkbox exposed
  as `Documents are identical email sets`;
- `recommend_reocr`, an independent recommendation flag that can be combined
  with any decision;
- the case input hash;
- the source references;
- a bounded `case_snapshot` so an LLM or later agent can inspect what the human
  saw even if the generated queue is not checked in.

The first supported task types are:

- `split_boundary`, with decisions `current_document_split_correct`,
  `proposed_split_correct`, `needs_different_split`, and `uncertain`;
- `duplicate_cluster`, with decisions `cluster_correct`, `cluster_incorrect`,
  and `uncertain`.

For duplicate clusters, `Cluster is correct` means the documents belong in the
same thread/duplicate family. The `Documents are identical email sets` checkbox
is narrower: use it only when each document contains the same emails. Leave it
unchecked when the documents belong together but one has more/fewer emails or a
different subset of the same thread, and describe that in the reviewer note.

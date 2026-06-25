# jmail_utils

`jmail_utils` is a library and CLI for browsing, auditing, and repairing the Jmail parquet corpus.

The Epstein Files are a layered archive of emails that moved through different release channels, legal production systems, renderers, OCR engines, EML parsers, redaction processes, and document splitters before becoming rows in the local parquet corpus.

That means a single row in the Jmail parquet can be an EML parser artifact, a PDF snapshot of a single message, a threaded conversation flattened into one body, a forwarded or quoted branch, a duplicated legal-production copy, or some mixture of those. The repo's job is to make the ambiguity inspectable, preserve source-backed evidence, support useful browsing, and generate repair hypotheses that can be tested against human review and source material.

I've found it too difficult to fully de-duplicate the corpus with pure regex heuristics. So, I've pivoted the workflow to a "review queue" where we can flag/triage ambiguous cases, inspect manually, take notes, and then either improve the heuristics or re-OCR the worst cases.

## Quickstart

```bash
uv venv
source .venv/bin/activate
uv pip install -e '.[dev]'
uv run pytest
```

Place the local parquet corpus at `.workspace/data/emails.parquet` for default CLI commands, or pass `--file PATH` explicitly for another local copy. The parquet file is local data and must not be committed.

Search the corpus:

```bash
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak"
uv run jmail search --file .workspace/data/emails.parquet --any nigeria --dump .workspace/reports/nigeria_dump.txt --include-linked-clusters
```

Build the default runtime maps:

```bash
uv run jmail build maps --file .workspace/data/emails.parquet
```

Run reproducibility snapshots:

```bash
uv run jmail parity search --fail-on-diff
uv run jmail parity overrides --tables-dir maps --overrides-dir review/overrides --fail-on-diff
uv run jmail parity maps --file .workspace/data/emails.parquet --out parity_maps.json --fail-on-diff
```

## Driving Philosophy

Treat every cleaned, clustered, or canonicalized output as a hypothesis until it is source-backed.

The archive has several major source families, and they fail differently:

- **DDOS Ehud Barak Gmail release**: HTML-like material cast into EML and then parsed by Jmail's EML parser. Its hard problems are parser behavior, HTML/body stripping, quote history, and reconstruction artifacts.
- **DDOS Yahoo release**: older raw EML, from a pre-Gmail period, with unusual attachment and client conventions. Its hard problems are MIME/body parsing, duplicated parts, old-client quoting, and transport/header leakage.
- **DOJ/EFTA and House Oversight PDF releases**: rendered legal-production PDFs generated from different upstream sources such as investigations, subpoenas, and local police records. Their hard problems are visual layout, Bates/source stamps, redactions, layered reproduction marks, damaged OCR, generated image summaries, and bad split boundaries.

All of these sources then underwent some kind of splitting into Jmail documents and rows. Because the input material was already noisy, splitting can produce documents that are duplicated, under-split, over-split, mixed across threads, or linked only by weak evidence. Many important provenance signals are visible in the original PDFs or raw EMLs, but are missing, flattened, or damaged in the parquet text.

The practical rules for this repo are:

- **Browsing must stay usable even when repair is incomplete.** Runtime search should depend on small, explicit artifact contracts rather than repair internals.
- **Repair outputs are not truth.** Participant maps, linked clusters, sanitation rows, nested-message candidates, and re-OCR queues are evidence-bearing hypotheses.
- **Source modality matters.** PDF/OCR problems, raw EML parser problems, and legal-production duplication problems need separate evaluation paths.
- **Provenance should be preserved outside canonical body text.** Bates numbers, source stamps, confidentiality stamps, attachment lists, legal footers, and visual signature cards may be real source artifacts without being message prose.
- **Benchmarks should measure drift and improvement, not freeze bad behavior forever.** Existing parity checks are useful as reproducibility snapshots, but outcome improvement needs labeled examples, sampled review queues, and source-backed acceptance criteria.
- **Prefer one validated path over silent fallbacks.** Do not keep stale legacy code paths that take over quietly. Optional behavior should be explicit, named, and covered by tests.

The current runtime artifacts are:

- **participant/entity maps**, used by contact-aware search;
- **linked-document clusters**, used to expand a search hit across related documents.

The current repair/audit artifacts are more tentative: they help identify duplicate/overlapping documents, likely bad split boundaries, questionable aliases, source-artifact leakage, and candidates for selective smart re-OCR. They should be reviewed as a triage system, not handed over as final archive truth.

## Artifact Formats

See [`docs/artifact-taxonomy.md`](docs/artifact-taxonomy.md) for the repo-wide artifact ownership model.

The most important ownership boundary is:

- `maps/` contains **runtime-generated maps and rebuild artifacts**. These files are produced by the CLI from the local parquet corpus, code, and reviewed inputs. They may be useful for search, parity, local handoff, or debugging, but they are not human-generated validation truth.
- `review/` contains **human-generated validation inputs and outputs**. Durable labels, overrides, source records, and curated manifests live under `review/labels/`, `review/overrides/`, `review/sources/`, and `review/manifests/`; those are the records to preserve and version. Generated queues under `review/queues/` are prompts for review, not durable truth.

Do not make CSV carry more structure than it can safely represent. Runtime maps and reviewed inputs now use JSONL; CSV remains only for explicit local report/export surfaces and focused migration importers. Spreadsheet tools can rewrite dates, ids, emails, blank values, and quoting, which makes CSV a poor long-lived format for nested evidence and labels.

The durable target flow is:

```text
candidate queue -> reviewed JSONL truth -> generated runtime/report artifact
```

CSV review queues remain useful triage surfaces. Treat them as generated inputs or exports for review, not as canonical labels. Split-boundary reviewed labels now have a v1 JSONL path under `review/labels/split_boundary.jsonl`.

## Desired Evaluation Shape

The repo needs a small, bounded validation loop rather than a sprawling dashboard. The useful target is a reviewer workflow that can:

1. sample across source families, OCR quality, release tranches, cluster sizes, and damage modes;
2. show the raw document context next to the current parquet rendering;
3. present a concrete hypothesis, such as "these documents are duplicates," "this document contains an unsplit nested message," or "this alias should not be merged";
4. let a reviewer answer yes/no/uncertain and add a short note;
5. feed those labels back into benchmarks that track quality changes, not just byte-for-byte parity.

Until that loop exists, treat the existing tests and parity commands as guardrails for code movement and artifact reproducibility, not as a claim that the current outcomes are optimal.

The first source-stratification hook for that loop is:

```bash
uv run jmail audit source-summary \
  --file .workspace/data/emails.parquet \
  --out .workspace/reports/source_summary.json \
  --samples-out .workspace/reports/source_review_samples.csv
```

It enumerates source families and emits small review samples by source and document shape. Use it to decide where labels and benchmark cases are needed before changing clustering or canonicalization behavior.

For split-boundary review, generate nested-message evidence and then a small label queue:

```bash
uv run jmail audit nested-messages --file .workspace/data/emails.parquet --out .workspace/reports/nested_message_candidates.csv
uv run jmail audit split-review-queue --audit-csv .workspace/reports/nested_message_candidates.csv --out .workspace/reports/split_review_queue.csv
```

For the newer mixed review surface, build a JSONL queue and serve the local
browser reviewer:

```bash
uv run jmail review build-queue --file .workspace/data/emails.parquet --out review/queues/document_review_queue.jsonl
uv run jmail review serve documents --queue review/queues/document_review_queue.jsonl --decisions review/labels/document_review_decisions.jsonl
```

This v1 queue combines split-boundary hypotheses and probable duplicate
document/thread clusters. Human decisions are append-only JSONL records intended
to be checked in; generated review queues should normally stay under
`review/queues/`.

For the reviewer-facing source taxonomy and damage classes, see [`docs/source-taxonomy.md`](docs/source-taxonomy.md).
For the v1 review engine workflow, see [`docs/review-engine.md`](docs/review-engine.md).

## Conceptual map

| Concept | Meaning | Primary package |
|---|---|---|
| Corpus row / message | A single row from the parquet corpus, normalized into an email-like model. | `corpus/`, `core/models.py` |
| Document / `doc_id` | A published Jmail document, which may contain one message, a thread snapshot, or forwarded/nested material. | `corpus/`, `search/rendering/` |
| Participant entity | A canonical contact group built from messy sender/to/cc/bcc variants. | `repair/entities/` |
| Runtime entity maps | Rebuildable JSONL artifacts used by contact-aware search. Generated into `maps/`; not human validation truth. | `maps/`, `search/contacts/` |
| Human review records | Labels, overrides, source records, and curated manifests created or accepted by a reviewer. These are durable validation inputs. | `review/` |
| Linked-document cluster | A group of related documents produced by the clustering pipeline. | `repair/cluster/` |
| Parity / benchmark snapshot | A reproducibility or drift check. Useful for detecting behavior changes, but not a proof that the old outcome is correct. | `parity/` |
| Audit | Diagnostic tooling for corpus quality, clustering pressure, provenance, sanitation, and nested messages. | `repair/audit/`, `corpus/` |

A useful mental model:

```text
local parquet corpus
        |
        v
  DuckDB-backed corpus store and normalization
        |
        +--------------------------+
        |                          |
        v                          v
 participant/entity maps     linked-document clusters
        |                          |
        +------------+-------------+
                     v
              search / render / dumps
                     |
                     v
              benchmark snapshots and audits
```

## Runtime artifacts

For ordinary runtime search, the essential runtime-generated maps are:

```text
maps/entity_group_resolved_mapping.jsonl
maps/entity_group_resolved_summary.jsonl
maps/linked_document_clusters.jsonl
```

These `maps/` files are outputs, not human decisions. Rebuild them from the
local parquet corpus, the code, and the human-reviewed inputs in `review/`.

Human-generated validation records belong in `review/`: labels, overrides,
source records, and curated manifests. Generated review queues are different;
they may live under `review/queues/` as local prompts for a reviewer, but the
reviewer's durable answer should be written under `review/labels/` or
`review/overrides/` as appropriate.

See [`maps/README.md`](maps/README.md) for the generated map inventory and
[`review/README.md`](review/README.md) for the human-review buckets.

## Cluster Runtime Cache And Evaluation Loop

Linked-document clustering is the slowest runtime-map build because it is doing more than grouping ids. It has to decide whether messy corpus documents should be inspected together during search. A "document" may be one message, a PDF rendering of a message, a chunk of a thread, a forwarded branch, or a bad split that contains several things at once.

The clustering pipeline is easiest to understand as layers:

```text
.workspace/data/emails.parquet
        |
        v
selected document ids and participant maps
        |
        v
sanitized documents
        |
        v
prepared document features
        |
        v
candidate pairs
        |
        v
pair features
        |
        v
policy decisions and union membership
        |
        v
cluster assignments and linked_document_clusters.jsonl
```

These layers are deliberately separated because upcoming clustering work should be an evaluation loop, not a one-shot rebuild ritual. The common loop should be:

1. build or reuse the expensive lower layers;
2. change a clustering policy, reason rule, union behavior, review report, or evaluation comparison;
3. rerun the cheap decision layer;
4. compare output drift against labels, review queues, parity snapshots, and source evidence;
5. keep or reject the heuristic change.

### What The Cache Is For

The runtime cache stores reusable lower-layer facts. It is not a stored answer key for final clusters.

Good cache contents:

- sanitized document rows;
- prepared body/subject/participant/date features;
- candidate pairs produced by the current blocking setup;
- primitive pair features that a policy can classify.

Bad cache contents as reusable truth:

- final cluster ids;
- "accepted" links from one experiment reused as facts in another experiment;
- stale artifacts accepted because the file path happened to match.

Reasoning: if we cache final cluster decisions, fast reruns stop exercising the code we are trying to improve. That makes the evaluation loop fast but misleading. Cache inputs and primitive features; recompute policy decisions and final membership.

### Cold Runs And Warm Runs

A cold run has to fetch documents, sanitize bodies, prepare features, generate candidate pairs, compute pair features, classify links, union clusters, and write artifacts.

A warm run can skip the lower layers only when the exact cache keys still match. In real use, a cache is warm when all of these are the same:

- the cache directory and cache mode allow reads;
- the `.workspace/data/emails.parquet` content is unchanged;
- the participant mapping / safe-alias inputs are unchanged;
- the document selection options are unchanged, including limits, partition caps, and singleton/recovery flags;
- the relevant merge/config fields for the cached layer are unchanged;
- the code-level producer versions for those layers are unchanged.

In the intended eval loop, cache warmth matters most when editing logic above pair-feature extraction: policy thresholds that consume existing features, reason selection, final union behavior, eval reports, output comparison, and labeling workflows. Those changes should be able to replay quickly after one cold build.

Cache warmth matters less, and should often disappear, when changing logic below the decision layer: sanitation, body normalization, document preparation, blocking, candidate generation, safe-alias setup, or pair-feature extraction. Those changes alter the facts being compared, so rebuilding lower layers is the correct behavior.

The current invalidation is intentionally conservative. Some `MergeConfig` edits may invalidate more layers than strictly necessary because the layer hashes still include broad config slices. That is annoying for speed, but acceptable for correctness. Tightening those hashes is a future optimization; weakening validation is not.

### How To Run Cached Cluster Builds

Use cache disabled when you want a pure baseline or when debugging cache behavior:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --cache-mode off
```

Use a local ignored cache directory for iteration:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --cache-dir state/cluster_cache \
  --cache-mode read-write
```

Repeat the same command after policy/eval-only edits to get the warm-cache path. Inspect the emitted metrics JSON for cache hits, misses, writes, fetched-document counts, and stage timings.

### How To Interpret Speedups

The first full-run optimization target was not Rust. The measured bottleneck was Python-side sanitation and preparation, plus repeated lower-layer recomputation. Membership comparison was much smaller than the total run, so rewriting only the union/comparison part could not produce a large full-run speedup by itself.

Recent benchmark context:

- full cold/default build improved from about `473.95s` to about `426.15s`, roughly `10.1%` faster;
- a 5k-document all-layer cache test improved from about `26.44s` cold to about `0.88s` warm, roughly `30x` for that replay shape;
- no full-corpus warm-cache number has been established yet, so do not claim one without measuring it.

The important product result is not just "one full build is faster." The important result is that strategy experiments can avoid paying the full fetch/sanitize/prepare/pair-feature cost every time, as long as they stay above the cached layer boundary.

Rust may still be useful later for a narrow kernel if profiling shows that candidate comparison or feature extraction remains dominant after caching and normalization fixes. It should not be the first move for broad clustering work, because a premature port would leave the largest recomputation costs in place and make heuristic iteration harder.

### Ordering, Workers, And Determinism

Ordering matters for reproducibility, not because the product needs a particular cluster id order.

The clustering code should treat relation evidence as an unordered set for membership purposes. Historical probes showed no membership drift when moving away from the old sorted-evidence union path. That means implementation order was not carrying meaningful business logic there.

However, output order still matters operationally:

- CSVs should be deterministic so parity diffs are readable;
- worker execution should emit through parent-side deterministic ordering;
- benchmark snapshots should compare normalized membership where row order is irrelevant;
- if a refactor changes only ordering, the report should say that clearly instead of pretending cluster quality changed.

### How To Think About Parity Drift

A parity diff is a smoke alarm, not a verdict. Checked-in maps are useful reproducibility snapshots, but they may preserve old behavior that is merely stable, not correct.

When cluster maps drift, ask two separate questions:

1. Did the code change what it meant to change?
2. Is the new output better, worse, or just different against source-backed labels?

For mechanical refactors, expect byte-identical output or a very narrow explained diff. For outcome-improvement work, expect parity to move, but pair that movement with review queues, source checks, and benchmark reports.

Historical checkpoint checks are useful when judging drift. Recent investigation found that some map artifact drift predated the latest runtime optimization work; current output matched the immediate pre-switch baseline even though it differed from older generated maps. That distinction matters: not every mismatch is a regression from the newest change.

### Contributor Rules Of Thumb

- Do not add a cache that silently changes correctness. A stale cache must be ignored or reported stale.
- Do not use pickles for persisted runtime layers. Cache artifacts should survive Python object-layout changes.
- Do not store cache artifacts under `maps/`, `issues/`, or tracked source directories.
- Do not make final clusters an input to later clustering experiments.
- Do keep cache manifests human-readable and exact enough to explain hits and misses.
- Do keep heuristic code usable as plain Python functions over typed inputs so pieces can be evaluated, replaced, or eventually ported.
- Do run parity checks for mechanical refactors and labeled/source-backed review for behavior changes.
- Do treat speed as a way to improve evaluation quality, not as permission to skip evaluation.

## Repo layout

```text
jmail_utils/
  core/       # shared email/message dataclasses and artifact constants/CSV helpers
  normalize/  # contact, participant, subject, datetime, body, and similarity normalization
  corpus/     # DuckDB/parquet store, schema, document hydration, provenance, sanitation, blocking summaries
  search/     # runtime search models, contact lookup, linked-cluster map readers, rendering
  repair/     # offline entity repair, clustering, audits, build helpers
  parity/     # map and override reproducibility checks
  cli/        # command parser and command handlers
maps/          # runtime-generated maps and rebuild artifacts
review/        # human-generated labels/overrides/source records; ignored generated queues
issues/        # open issues, regressions, root-cause writeups, and handoff notes
tests/         # unit, regression, parity, smoke, and fixture tests
```

## Maintenance Notes

### Keep Corpus Access Explicit

The old `JmailCorpus` adapter has been removed. Callers should construct a `CorpusConnection`, then pass the focused service they actually need:

- `CorpusRowSearch` for row-level runtime search.
- `CorpusDocuments` for document hydration and provenance metadata.
- `CorpusSummaries` for counts, document summaries, doc-id listing, and participant row streaming.

Avoid reintroducing a broad corpus facade unless a caller genuinely needs to coordinate multiple focused services behind a stable public API.

### Keep The Cluster Pipeline Runner Bounded

`run_corpus_cluster_pipeline` now has helper modules for config setup, partition planning, scheduling, scheduled partition execution, output schemas, artifact path assembly, manifest construction, metrics payloads, and final result writing. The runner still coordinates the high-level run sequence plus manifest and prepartition artifact setup.

Current boundaries:

- Keep the existing helper boundaries: `config.py`, `partitions.py`, `scheduling.py`, `outputs.py`, and `metrics.py`.
- Keep scheduled partition execution in one stage that owns document fetching, sanitation, preparation, evidence generation, clustering, assignment rows, fail-fast missing-document checks, and progress counters.
- Keep final result writing in one stage that writes size distributions, largest clusters, metrics JSON, and returns the final `ClusterPipelineResult` through the existing path helpers.
- Keep CSV schemas and metrics schemas as explicit helpers so schema drift fails before a long corpus run.
- Preserve existing output shapes during mechanical refactors with `uv run pytest tests/test_dedupe_units.py tests/test_risky_singleton_recovery.py tests/test_cluster_assignments.py`, a fixture build smoke, and full `jmail parity maps` when behavior-affecting code changes. When the goal is to improve outcomes, use those checks as drift reports and pair them with labeled/source-backed review.

## Documentation

- [`docs/architecture.md`](docs/architecture.md): bird's-eye architecture and data flow.
- [`docs/runtime-vs-repair.md`](docs/runtime-vs-repair.md): boundary between runtime search and repair workflows.
- [`docs/artifact-taxonomy.md`](docs/artifact-taxonomy.md): artifact ownership, local-data convention, and CSV migration direction.
- [`docs/source-taxonomy.md`](docs/source-taxonomy.md): source families, damage classes, and sampling implications.
- [`docs/workflows.md`](docs/workflows.md): common commands for search, builds, parity, audits, fixtures, and snapshots.
- [`docs/cli.md`](docs/cli.md): generated CLI reference from argparse.
- [`docs/entity-resolution.md`](docs/entity-resolution.md): participant/entity maps and override semantics.
- [`docs/linked-clustering.md`](docs/linked-clustering.md): linked-document clustering concepts and outputs.
- [`docs/parity.md`](docs/parity.md): reproducibility snapshots and how to interpret diffs.
- [`docs/audits.md`](docs/audits.md): available audit commands and their outputs.
- [`docs/development.md`](docs/development.md): development setup, import style, and documentation conventions.

For the exact current CLI surface, regenerate `docs/cli.md` with `uv run python scripts/generate_cli_docs.py --out docs/cli.md` or run the matching `--help` command.

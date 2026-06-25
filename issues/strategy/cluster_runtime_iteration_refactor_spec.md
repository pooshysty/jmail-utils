# Cluster Runtime Iteration Refactor Spec

Status: open / implementation spec

## Previous Spec Disposition

`cluster_membership_fast_runtime_build_spec.md` was deleted because it is no longer an open plan. Its required runtime path now exists:

- `jmail_utils/repair/cluster/pipeline/execution.py` calls `build_cluster_membership(...)`;
- runtime clustering no longer materializes all related evidence before membership;
- runtime assignment and linked-cluster artifacts no longer require `merge_cluster(...)`;
- `related_comparison_count` and evidence rows written are separate metrics;
- candidate pairs are counted during actual comparison;
- ordering probes showed no membership drift against the old sorted-evidence union path.

Keep `issues/strategy/cluster_membership_fast_runtime_benchmarks.md`. That file is historical evidence and performance context, not an open implementation plan.

## Executive Summary

The next speed work should not be a Rust rewrite first. The current full direct checked-mapping build is dominated by repeated Python-side sanitation and preparation work, not by union-find membership:

| Stage | Current full-run seconds |
|---|---:|
| sanitation | 184.394718 |
| preparation | 150.145211 |
| membership comparison | 54.510912 |
| fetch | 33.732445 |
| assignment writing | 2.353649 |

Total measured wall time was `473.95s`. Even making membership comparison infinitely fast would only remove about `11.5%` of that run. Rust is a reasonable later kernel option only if profiling after this refactor still shows pure comparison kernels as the bottleneck. A premature rewrite would leave the largest costs in place and make heuristic/eval iteration harder.

The correct next refactor is a layered, deterministic runtime pipeline:

1. Persist reusable intermediate layers below the clustering decision layer.
2. Fuse duplicate normalization work between sanitation and preparation.
3. Parallelize independent partition work with deterministic parent-side emission.
4. Split pair-feature extraction from policy/union decisions so strategy changes can replay quickly.
5. Add membership-normalized benchmark and label/eval snapshots that compare outputs without requiring every run to rebuild every prior layer.

The core constraint is that speed must not box us into today's clustering methodology. Cache primitive inputs and reusable features. Do not cache final cluster decisions as the source of truth.

## Problem

We need fast iteration because upcoming work will be strategy-heavy:

- change clustering heuristics;
- compare output deltas;
- inspect pair and cluster disagreements;
- label examples;
- revise policy;
- rerun parity/benchmark snapshots.

The current pipeline still rebuilds expensive intermediate state for each snapshot:

1. fetch hydrated documents;
2. classify sanitation;
3. sometimes explode or drop documents;
4. normalize body text again for preparation;
5. tokenize, shingle, extract subjects/senders/participants/templates;
6. enumerate candidate pairs;
7. compute pair features and policy reasons;
8. union related pairs;
9. project structured runtime and audit artifacts.

That is fine for one production build. It is bad for iterative evaluation. Most strategy changes should not require re-fetching, re-sanitizing, and re-normalizing the corpus.

## Current Evidence

The benchmark history establishes three important facts.

First, the old fast-membership work was worthwhile but not enough. The full checked-mapping runtime improved from `564.43s` at `912de7f` to `473.95s` after the membership optimization, about `16.0%` faster.

Second, the current slow stages are below membership:

- `fetch + sanitation + preparation` is about `368.27s` of measured stage time;
- `sanitation + preparation` alone is about `334.54s`;
- `membership_comparison` is about `54.51s`.

Third, historical map drift was not introduced by the streaming membership optimization:

- May checked-in maps reproduce at `3869387`;
- immediate pre-switch baseline `912de7f` already differs from those maps;
- current membership output is byte-identical to `912de7f` for `linked_document_clusters.jsonl` and `cluster_assignments.jsonl`.

Reasoning: the next optimization should attack recomputation and iteration latency. Optimizing only membership comparison, whether in Python or Rust, has a small ceiling unless sanitation/preparation and pair-feature replay are handled first.

## Design Goal

Make clustering experiments cheap to rerun while preserving deterministic runtime artifacts.

The target steady-state workflow is:

1. Build or reuse cached sanitized documents.
2. Build or reuse cached prepared document features.
3. Build or reuse candidate pairs and pair features.
4. Apply one or more policies or heuristic revisions.
5. Produce deterministic cluster memberships and runtime artifacts.
6. Produce benchmark/eval reports that explain pair and cluster deltas.

The design must let us replace candidate generation, feature extraction, policy scoring, union strategy, or future Rust kernels independently.

## Non-Goals

- Do not rewrite the whole cluster module in Rust in this phase.
- Do not change default clustering semantics.
- Do not cache final cluster IDs as an input to later runs.
- Do not add a fallback from new output to old output.
- Do not make cache hits required for correctness.
- Do not persist Python pickles.
- Do not introduce PyArrow as a dependency just to write cache artifacts.
- Do not move broad unrelated canonicalization or Re-OCR work into this refactor.
- Do not remove the existing audit/debug helpers in `heuristics/clustering.py` unless a later cleanup specifically targets them.

## Core Methodology Constraint

Every persisted layer must be below the decision boundary it is meant to accelerate.

That means:

- sanitized document caches may know sanitation decisions, exploded document IDs, message text, and metadata;
- prepared-document caches may know normalized bodies, tokens, shingles, participants, dates, strong identifiers, and template anchors;
- candidate-pair caches may know which pairs are worth comparing under a blocking config;
- pair-feature caches may know primitive comparison metrics and reusable support signals;
- policy outputs may know reasons, related/not-related decisions, and union choices;
- final membership snapshots may know cluster groups and linked-doc expansions.

Only the lower layers should be reused across strategy changes. Policy decisions and cluster membership are cheap, disposable outputs.

Reasoning: if we cache clusters too early, the eval loop becomes fast but lies to us. We would stop exercising the code we are trying to change.

## Required Architecture

Add a small runtime-layer subsystem under clustering. Exact filenames can vary only if the same ownership boundaries are preserved.

Expected module boundaries:

| Module area | Owns | Must not own |
|---|---|---|
| `repair/cluster/runtime/manifest.py` | layer keys, schema versions, config hashes, corpus fingerprint records | cluster heuristics |
| `repair/cluster/runtime/store.py` | cache root layout, atomic writes, cache lookup, validation | sanitation or comparison logic |
| `repair/cluster/runtime/layers.py` | typed layer records and protocols | DuckDB-specific query details |
| `repair/cluster/runtime/builders.py` | orchestration of layer construction and reuse | policy heuristics |
| `repair/cluster/heuristics/prepare.py` | prepared-feature construction from sanitized documents/messages | storage |
| `repair/cluster/heuristics/document_compare.py` | pair feature extraction and policy classification | cache manifests |
| `repair/cluster/membership.py` | union and deterministic group ordering | persisted cache IO |
| `repair/cluster/eval/` | benchmark snapshots, label input, delta reports | production artifact writing |

Reasoning: storage and orchestration are operational concerns. Heuristics should remain plain Python functions over typed inputs so we can replace them or port kernels later.

## Cache Store Contract

Add a cache root, defaulting to a local ignored directory such as `state/cluster_cache`. The CLI must allow:

```text
--cache-dir PATH
--cache-mode off|read|write|read-write
--workers N
```

Rules:

- Default behavior must remain correct with cache disabled.
- Cache artifacts must not be written under `issues/`, `maps/`, or any tracked source directory.
- Cache writes must be atomic: write to a temp path, fsync/close, then rename.
- A cache hit is valid only when the layer manifest matches exactly.
- A stale or incompatible cache entry must be ignored or reported as stale; it must never be partially reused.
- Cache manifests must be human-readable JSON.
- Bulk layer data should be written through DuckDB as tables or DuckDB-written Parquet/CSV, since DuckDB is already a dependency.
- Do not use pickle. The layer files must survive Python object layout changes.

Each layer manifest must include:

```json
{
  "schema_version": 1,
  "layer": "prepared_documents",
  "producer": "jmail_utils.repair.cluster.runtime.builders.PreparedLayerBuilder",
  "producer_version": 1,
  "corpus_fingerprint": "...",
  "selection_hash": "...",
  "input_layer_hashes": ["..."],
  "config_hash": "...",
  "policy_hash": null,
  "created_at_utc": "...",
  "row_count": 0,
  "content_hash": "..."
}
```

Hashing rules:

- `corpus_fingerprint` must identify the source parquet contents, not just the file path. Use a raw file SHA-256 by default unless a future benchmark proves that hashing dominates runs.
- `selection_hash` must include `limit_docs`, `max_partitions`, `min_partition_size`, force-singleton subjects, risky-singleton flags, and any doc-id filter.
- `config_hash` must be canonical JSON of only the config fields that affect the layer.
- `policy_hash` must be null below the policy layer.
- `content_hash` must hash the serialized layer content after writing.
- Manifests must include enough paths and counts for debugging, but paths alone must never validate a hit.

Reasoning: broad "trust me" caches create silent parity failures. Layer-specific hashes keep invalidation exact enough to be useful without tying unrelated experiments together.

## Layer 0: Corpus And Run Manifest

Inputs:

- parquet corpus;
- resolved mapping table and alias setup;
- CLI run options;
- selected policy name;
- merge config.

Output:

- a run manifest containing corpus fingerprint, option hashes, policy hash, and selected cache keys.

Invalidates on:

- corpus content change;
- mapping or alias config change;
- doc selection or dispatch option change;
- relevant `MergeConfig` field change.

Acceptance requirements:

- `manifest.json` in normal output must record cache mode, cache keys used, cache hits/misses by layer, and worker count.
- Existing non-cache manifest fields must remain.
- A run with `--cache-mode off` must not require a cache root.

## Layer 1: Summary Partition And Dispatch

Current code:

- `build_summary_partition_plan(...)`;
- `plan_pipeline_dispatch(...)`;
- direct singleton emission from summaries.

Persisted output:

- `summary_by_doc_id` fields needed by direct singleton artifact projection;
- filtered prepartitions;
- dispatch plan;
- partition sizes and upper bounds.

Invalidates on:

- corpus fingerprint;
- doc selection;
- mapping/alias config that affects summary normalization;
- partition-relevant `MergeConfig` fields;
- dispatch flags.

Must not include:

- hydrated message bodies;
- pair decisions;
- cluster memberships.

Reasoning: this layer is relatively cheap compared with sanitation/preparation, but caching it makes every later layer addressable by stable partition index and doc-id membership.

## Layer 2: Sanitized Documents

Current code:

- `sanitize_documents(...)`;
- `classify_document_sanitation(...)`;
- `explode_document(...)`;
- `annotate_document(...)`.

Persisted output should be a typed table with one row per sanitized message:

```text
partition_index
original_doc_id
sanitized_doc_id
message_ordinal
row_id
message_index
sent_at
subject
sender
body
metadata_json
sanitation_label
sanitation_reasons_json
source_doc_id
exploded_message_ordinal
```

Also persist sanitation decisions separately:

```text
original_doc_id
label
reasons_json
message_count
distinct_year_count
year_span
marker_hits
marker_families
placeholder_date_hits
synthetic_message_count
repeated_body_count
repeated_subject_count
mixed_subject_count
duplicate_body_ratio
known_source_bucket_layout
notes
metadata_json
```

Invalidates on:

- corpus fingerprint;
- dispatch plan hash;
- sanitation producer version;
- provenance rules used by `should_explode_document(...)`;
- body normalization version used by sanitation classification.

Must not include:

- prepared shingles;
- pair features;
- related/not-related decisions.

Implementation requirement:

Refactor sanitation and preparation so body normalization can be shared where possible. Today, sanitation calls `normalize_body(...)` to compute repeated body keys, then preparation calls `normalize_body_with_quote_markers(...)`, `split_body_views(...)`, tokenization, and shingling. The refactor should introduce a reusable per-message normalization work product so the same raw body is not normalized from scratch in both phases.

Reasoning: sanitation is the single largest measured stage. Persisting sanitized documents avoids replaying it for policy experiments. Sharing normalization reduces cold-run time too.

## Layer 3: Prepared Documents

Current code:

- `prepare_message(...)`;
- `prepare_document(...)`;
- normalizers in `jmail_utils.normalize.*`;
- template and identifier extraction.

Persisted output should be serializable primitive records, not `_PreparedDocument` pickles.

Document-level fields:

```text
partition_index
doc_id
source_doc_id
message_count
normalized_subjects_json
informative_subjects_json
normalized_senders_json
normalized_sender_names_json
normalized_body
shingles_json
token_set_json
token_count
low_information_message_count
message_sent_times_json
min_sent_at
max_sent_at
participant_keys_json
candidate_dates_json
primary_subject
body_head_signature
body_probe_signatures_json
strong_identifiers_json
template_families_json
template_anchor_values_json
template_subjects_json
metadata_json
```

Message-level fields:

```text
partition_index
doc_id
message_ordinal
row_id
message_index
sent_at
subject
sender
normalized_body
normalized_subject
normalized_sender
normalized_sender_name
body_view_full_text
body_view_lead_in_text
body_view_quoted_text
token_set_json
token_count
is_low_information
is_very_short
shingles_json
lead_in_shingles_json
quoted_shingles_json
strong_identifiers_json
metadata_json
```

Invalidates on:

- sanitized layer hash;
- `MergeConfig` fields used by preparation;
- alias mapping hash;
- body, subject, participant, contact, template, temporal, and identifier producer versions.

Must not include:

- candidate pairs;
- pair comparison decisions;
- union policy reasons.

Implementation requirement:

Add explicit conversion functions:

```python
prepared_document_to_record(...)
prepared_document_from_record(...)
prepared_message_to_record(...)
prepared_message_from_record(...)
```

They must round-trip enough information that `build_cluster_membership(...)` receives equivalent prepared inputs.

Reasoning: prepared features are expensive and reusable across many strategy changes. Storing primitive records keeps future Rust or vectorized kernels possible because the boundary is data, not Python objects.

## Layer 4: Candidate Pairs

Current code:

- `_partition_prepared_documents(...)`;
- `iter_candidate_pairs(...)`.

Persisted output:

```text
partition_index
local_pair_ordinal
left_doc_id
right_doc_id
candidate_sources_json
```

`candidate_sources_json` is optional for the first implementation. If included, it should contain bucket families or keys that caused the pair to be emitted. It must not be required by membership.

Invalidates on:

- prepared layer hash;
- blocking producer version;
- blocking-relevant `MergeConfig` fields.

Must not include:

- comparison metrics;
- related/not-related;
- union decisions.

Ordering:

- pair order must be deterministic;
- each partition owns a local ordinal;
- parent orchestration must emit or consume pairs by `(partition_index, local_pair_ordinal)`.

Reasoning: candidate generation is methodology-specific, but still below policy. Persisting it lets us measure whether a strategy change is due to blocking or due to comparison/policy.

## Layer 5: Pair Features

Current code currently mixes feature extraction and policy classification inside `_compare_prepared_documents(...)`.

Refactor target:

```python
@dataclass(frozen=True)
class PairFeatures:
    left_doc_id: str
    right_doc_id: str
    document_overlap: float
    document_token_overlap: float
    document_partial_ratio: float
    temporal_score: float
    days_apart: int | None
    datetime_gap_hours: float | None
    subject_overlap: bool
    sender_overlap: bool
    participant_overlap: bool
    participant_key_count: int
    template_pair_supported: bool
    identifier_conflict: bool
    max_message_overlap: float
    duplicate_links: int
    thread_links: int
    message_reason_counts: Mapping[str, int]
    low_information_support: bool
```

Then policy classification becomes:

```python
def classify_pair_features(
    features: PairFeatures,
    config: MergeConfig,
) -> DocumentComparison:
    ...
```

Persisted output:

```text
partition_index
local_pair_ordinal
left_doc_id
right_doc_id
document_overlap
document_token_overlap
document_partial_ratio
temporal_score
days_apart
datetime_gap_hours
subject_overlap
sender_overlap
participant_overlap
participant_key_count
template_pair_supported
identifier_conflict
max_message_overlap
duplicate_links
thread_links
message_reason_counts_json
low_information_support
feature_debug_json
```

Invalidates on:

- prepared layer hash;
- candidate-pair layer hash;
- feature extractor producer version;
- config fields that affect feature extraction, not policy thresholds only.

Policy threshold changes should not invalidate pair features when the primitive feature values remain sufficient.

Must not include:

- final `is_related`;
- final `reasons`;
- final union decisions.

Exception:

- A benchmark/debug output may include previous policy decisions beside features, but that file is not the pair-feature cache and must not validate cache reuse.

Reasoning: this is the most important anti-boxing boundary. Once features are separated from decisions, we can evaluate many policies against the same expensive comparisons. If a future method needs new features, it bumps the feature schema or adds fields. It does not invalidate the concept of replay.

## Layer 6: Policy Decisions And Membership

Current code:

- `build_cluster_membership(...)`;
- `_comparison_matches_policy(...)`;
- `_attach_low_information_singletons(...)`;

Refactor target:

- `build_cluster_membership(...)` must accept either prepared documents plus live comparison, or prepared documents plus an ordered stream of `DocumentComparison` objects produced from cached pair features.
- The default no-cache path must continue to compute live comparisons.
- The cached path must classify pair features into `DocumentComparison` objects and feed the same membership engine.

Persisted output:

- no required cache;
- optional benchmark snapshot of policy decisions and membership may be written under the run output directory.

Invalidates on:

- policy hash;
- policy-relevant `MergeConfig` thresholds;
- prepared layer hash for low-information singleton attachment;
- pair-feature layer hash when using cached features.

Must not include:

- artifact projection rules as part of membership logic.

Reasoning: policy and union are cheap enough to replay. Keeping this layer disposable is what lets eval/labeling move quickly.

## Layer 7: Artifact Projection

Current code:

- assignment writing in `jmail_utils/repair/cluster/pipeline/execution.py`;
- `membership_cluster_row(...)`;
- `jmail_utils/repair/cluster/assignments.py` flattening to `linked_document_clusters.jsonl`;
- final metrics writing.

Rules:

- Artifacts must be projected from membership outputs, not loaded from a final-cluster cache.
- Parent process owns final artifact writing.
- In worker mode, workers may return cluster records for a partition, but the parent assigns global `cluster_000000` IDs in deterministic partition order.
- `linked_document_clusters.jsonl` and `cluster_assignments.jsonl` must remain byte-identical to current default behavior when cache is disabled and no strategy change is made.
- If parallelism changes only row production timing, output ordering must still be identical.

Reasoning: artifact determinism is the user-facing parity contract. Worker scheduling must not leak into artifact order.

## Layer 8: Eval And Label Snapshots

Add an eval layer that consumes generated artifacts and, when available, pair features.

Snapshot types:

1. Membership snapshot:
   - sorted `doc_id -> linked_doc_ids`;
   - cluster fingerprints independent of synthetic `cluster_id`;
   - largest cluster summary by fingerprint.
2. Pair decision snapshot:
   - candidate pair IDs;
   - primitive pair features;
   - policy decisions;
   - changed reason sets versus a reference run.
3. Label evaluation report:
   - labels loaded from a typed JSONL store;
   - pass/fail/unknown by label;
   - false merge and false split queues.

Minimum label JSONL shape:

```json
{
  "schema_version": 1,
  "label_id": "cluster-label-000001",
  "scope": "pair",
  "left_doc_id": "EFTA...",
  "right_doc_id": "EFTA...",
  "expected": "related|unrelated|uncertain",
  "reason": "source-backed duplicate body with same sender",
  "source_refs": ["https://..."],
  "created_at_utc": "..."
}
```

Cluster labels use:

```json
{
  "schema_version": 1,
  "label_id": "cluster-label-000002",
  "scope": "membership",
  "doc_ids": ["..."],
  "expected": "same_cluster|different_clusters|uncertain",
  "reason": "...",
  "source_refs": []
}
```

Rules:

- Labels are source/eval data, not cache validation data.
- CSV review queues may be exported, but canonical labels must be JSONL or another typed format.
- Eval reports must compare membership by doc-id sets, not by synthetic cluster IDs.
- Pair labels must be evaluable from pair features when the pair is in the candidate set.
- Missing candidate pairs for a positive pair label must be reported as blocking failure, not silently ignored.

Reasoning: eval needs to tell us whether changes are improvements or regressions. It cannot do that if it relies on synthetic row ordering or checked-in runtime maps alone.

## Parallel Execution Contract

Add partition-level parallelism after layer contracts exist.

Rules:

- Worker inputs are immutable layer records and config.
- Workers may build sanitized, prepared, candidate-pair, pair-feature, or local membership records for assigned partitions.
- Workers must not write final runtime or audit artifacts.
- Workers may write partition-local cache shards only through the cache store, using atomic paths.
- Parent process validates cache manifests and merges shards.
- Parent process emits final artifacts in deterministic order.
- Every worker result must include `partition_index`, input layer hashes, output counts, elapsed timings, and error context.
- A failed worker must fail the whole run. Do not emit partial final artifacts as success.

Ordering:

```text
global output order =
  direct singleton order from dispatch plan,
  then scheduled partition order,
  then membership cluster order inside each partition,
  then doc order inside each cluster
```

Evidence rows:

- For no-evidence runtime builds, keep `NullEvidenceSink`.
- For evidence export in worker mode, workers should return bounded evidence rows with `(partition_index, local_pair_ordinal)` and the parent writes in sorted order.
- Do not let worker completion order determine evidence row order.

Reasoning: multiprocessing can produce real cold-run speedups, but only if nondeterminism is contained.

## Rust Position

Do not start by rewriting the cluster module in Rust.

Rust becomes reasonable only after:

1. sanitized/prepared/pair-feature layers exist;
2. warm runs prove the remaining bottleneck is a pure kernel;
3. the kernel API accepts batches of primitive data;
4. output parity is tested against Python on fixtures and a corpus slice.

Acceptable future Rust target:

```text
Prepared primitive records + candidate pair arrays -> PairFeatures arrays
```

Unacceptable Rust target:

```text
Python calls Rust once per pair with Python objects.
```

Reasoning: per-pair FFI would likely erase the win. A batch kernel behind the pair-feature boundary can be swapped in without changing policy, membership, eval, or artifact projection.

## CLI And User Workflows

### Cold Production Build

```bash
uv run jmail build linked-document-clusters \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --outdir .workspace/out/cluster_run \
  --cache-mode off
```

Expected behavior:

- identical behavior to current default;
- no cache required.

### Warm Iteration Build

```bash
uv run jmail build linked-document-clusters \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --outdir .workspace/out/cluster_run_next \
  --cache-dir state/cluster_cache \
  --cache-mode read-write \
  --workers 8
```

Expected behavior:

- reuse valid sanitized/prepared/pair-feature layers;
- rebuild invalid layers only;
- record hits/misses in metrics.

### Policy/Eval Replay

```python
from jmail_utils.repair.cluster.eval.snapshots import (
    compare_membership_snapshots,
    load_membership_snapshot,
)

reference = load_membership_snapshot(".workspace/out/cluster_run_reference/cluster_assignments.jsonl")
candidate = load_membership_snapshot(".workspace/out/cluster_run_next/cluster_assignments.jsonl")
diff = compare_membership_snapshots(reference, candidate)
```

Expected behavior:

- do not fetch or sanitize corpus rows if valid lower layers exist;
- classify cached pair features with the selected policy;
- produce membership, pair-decision, and label reports.

There is no top-level `jmail cluster eval` command today. If this needs a CLI, add one deliberately or introduce a small checked-in script around `jmail_utils.repair.cluster.eval.snapshots`; the layer contracts must still be production quality.

## Implementation Sequence

Keep commits small. Do not combine semantic heuristic changes with cache infrastructure.

### Commit 1: Add Layer Manifest Primitives

Add:

- layer manifest dataclass;
- canonical JSON hash helper;
- corpus fingerprint helper;
- config hash helper;
- unit tests for stable hashes and invalidation.

No pipeline behavior change.

Acceptance:

- tests prove dict order does not change hashes;
- changing one relevant config field changes the expected layer hash;
- changing an irrelevant config field does not change a layer-specific hash if that layer declares a subset.

### Commit 2: Add Cache Store Skeleton

Add:

- cache root resolution;
- atomic write helper;
- manifest read/write;
- stale-hit rejection;
- cache metrics model.

No cluster behavior change.

Acceptance:

- invalid manifest is rejected;
- content hash mismatch is rejected;
- temp write failure does not leave a valid-looking cache entry.

### Commit 3: Introduce Sanitized Document Records

Refactor sanitation output into serializable records and reconstruction helpers.

Acceptance:

- existing sanitation tests pass;
- sanitizing then reconstructing documents yields equivalent `EmailDocument` inputs for preparation;
- default pipeline output remains byte-identical.

### Commit 4: Fuse Normalization Work Where Safe

Introduce a per-message normalization work product shared by sanitation and preparation.

Acceptance:

- sanitation decisions are unchanged on tests and a corpus slice;
- prepared records are unchanged on tests and a corpus slice;
- cold-run stage timings show sanitation/preparation improvement or the benchmark explains why not.

### Commit 5: Add Prepared Document Layer

Persist and reload prepared document/message records.

Acceptance:

- `build_cluster_membership(...)` on reloaded prepared records matches live prepared records by normalized membership groups;
- default no-cache pipeline remains byte-identical;
- warm run can skip preparation when cache is valid.

### Commit 6: Add Candidate Pair Layer

Persist ordered candidate pairs by partition.

Acceptance:

- live pair enumeration and cached pair enumeration match exactly by `(left_doc_id, right_doc_id)` and order;
- candidate counts in metrics remain correct;
- cache invalidates on blocking config changes.

### Commit 7: Split Pair Features From Policy Decisions

Extract `PairFeatures` and `classify_pair_features(...)`.

Acceptance:

- current `_compare_prepared_documents(...)` remains available as a compatibility wrapper;
- wrapper output is unchanged for existing tests;
- cached feature classification produces the same `DocumentComparison` as live comparison on fixtures and a corpus slice.

### Commit 8: Add Pair Feature Layer

Persist pair features and replay policy decisions from the cache.

Acceptance:

- strategy-only changes can replay from pair features without rebuilding sanitation/preparation;
- positive pair labels fail clearly when the pair is missing from the candidate set;
- metrics report feature cache hit/miss and replay counts.

### Commit 9: Add Deterministic Worker Execution

Parallelize layer builders by partition.

Acceptance:

- `--workers 1` and `--workers N` produce byte-identical runtime artifacts;
- worker completion order does not affect evidence or assignment rows;
- worker errors fail the run with partition context.

### Commit 10: Add Eval Snapshots

Add membership and pair-decision snapshots plus label report loading.

Acceptance:

- membership comparator ignores synthetic cluster ID churn;
- pair-decision comparator identifies changed features, changed policy decisions, and missing candidate pairs separately;
- label report can run against cached pair features.

## Required Tests

Focused new tests:

```text
tests/test_cluster_runtime_manifest.py
tests/test_cluster_runtime_store.py
tests/test_cluster_runtime_sanitized_layer.py
tests/test_cluster_runtime_prepared_layer.py
tests/test_cluster_runtime_candidate_pairs.py
tests/test_cluster_pair_features.py
tests/test_cluster_runtime_parallel.py
tests/test_cluster_eval_snapshots.py
```

Existing tests that must stay green:

```text
tests/test_cluster_membership.py
tests/test_cluster_pipeline_execution.py
tests/test_cluster_pipeline_outputs.py
tests/test_cluster_pipeline_finalization.py
tests/test_cluster_assignments.py
tests/test_search_parity.py
tests/test_dedupe_units.py
tests/test_dedupe_candidate_generation.py
tests/test_dedupe_low_information.py
tests/test_risky_singleton_recovery.py
tests/test_sanitation_units.py
tests/test_corpus_blocker_safeguards.py
tests/test_template_anchors.py
```

Representative commands:

```bash
uv run pytest
```

```bash
uv run jmail parity search --fail-on-diff
```

When `emails.parquet` is available:

```bash
uv run jmail parity maps \
  --file emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out /private/tmp/jmail_parity_maps_after_cluster_runtime_refactor.json \
  --fail-on-diff
```

The map parity command may still fail because checked-in entity/cluster maps currently drift from the generated maps. If it fails, the report must show whether linked-cluster membership changed relative to the current pre-refactor baseline.

## Performance Gates

Use the current full direct checked-mapping build as the baseline:

```text
wall: 473.95s
candidate_pair_count: 421,599
related_comparison_count: 279,403
linked rows: 166,031
cluster_count: 945,615
```

Cold-run gate:

- with `--cache-mode off --workers 1`, default artifacts must be byte-identical to the current baseline;
- cold wall time must not regress by more than `10%` unless the commit explicitly adds instrumentation only and documents why.

Warm prepared-layer gate:

- after a valid prepared-layer cache exists, a no-strategy-change rebuild should skip fetch, sanitation, and preparation;
- target wall time is under `285s` on the same machine and corpus, about `40%` faster than current full baseline.

Warm pair-feature gate:

- after a valid pair-feature cache exists, a policy/eval replay should not fetch, sanitize, prepare, enumerate candidates, or recompute pair features;
- target wall time is under `145s`, about `70%` faster than current full baseline.

Parallel gate:

- `--workers N` should improve cold or partially warm runs without changing outputs;
- if multiprocessing overhead prevents improvement, keep the deterministic worker framework but default `--workers` to `1` until a later commit fixes the overhead.

Reasoning: these gates force the implementation to deliver iteration speed, not just cleaner architecture.

## Correctness Gates

Before accepting the full refactor:

- `cluster_assignments.jsonl` matches current baseline byte-for-byte for default config.
- `linked_document_clusters.jsonl` matches current baseline byte-for-byte for default config.
- `largest_clusters.jsonl` either matches current baseline or documents an intentional audit-only ordering/summary diff.
- Membership-normalized comparator reports no cluster membership drift for default config.
- Search parity still passes.
- Cache disabled, cold cache, warm cache, and mixed stale cache runs produce the same membership.
- `--workers 1` and `--workers N` produce the same membership and artifact rows.
- Stale cache entries are rejected with explicit metrics.
- No final artifact is emitted as successful when a worker fails.

## Metrics Additions

Add these metrics to `metrics.json`:

```json
{
  "cache": {
    "mode": "read-write",
    "dir": "state/cluster_cache",
    "layers": {
      "sanitized_documents": {
        "hit": false,
        "key": "...",
        "row_count": 0,
        "read_s": 0.0,
        "write_s": 0.0
      }
    }
  },
  "workers": {
    "count": 1,
    "partition_count": 0,
    "failed_partition_count": 0
  },
  "stage_timings_s": {
    "cache_manifest": 0.0,
    "cache_read": 0.0,
    "cache_write": 0.0,
    "fetch": 0.0,
    "sanitation": 0.0,
    "preparation": 0.0,
    "candidate_pair_generation": 0.0,
    "pair_feature_extraction": 0.0,
    "policy_classification": 0.0,
    "membership_union": 0.0,
    "assignment_writing": 0.0
  }
}
```

Keep existing metric names where their meaning remains valid:

- `candidate_pair_count`;
- `related_comparison_count`;
- `related_evidence_count`;
- `cluster_count`;
- `largest_cluster_size`;
- `scheduled_doc_count`;
- `sanitized_doc_count`.

Do not overload `related_evidence_count`; it remains rows actually written to related-evidence artifacts.

## Explicit Do-Not-Do List

- Do not add a global `fast=True` branch across many functions.
- Do not let cache reads change semantics.
- Do not treat cached final clusters as the source of truth.
- Do not include policy hashes in sanitized, prepared, candidate-pair, or pair-feature cache keys unless that policy actually changes the layer content.
- Do not use worker completion order for row order.
- Do not write final artifacts from workers.
- Do not store Python object reprs or pickles in cache files.
- Do not make Rust own artifact projection, policy, labels, or eval reports.
- Do not hide membership drift behind a fallback.
- Do not update checked-in maps as part of this refactor unless explicitly requested.

## Expected Outcome

After this refactor, normal production builds remain deterministic and parity-checkable. Iteration becomes much cheaper:

- sanitation/preparation work can be reused across policy experiments;
- candidate-pair and pair-feature work can be reused across threshold/reason changes;
- eval can explain whether deltas are blocking, comparison, policy, or union changes;
- parallel execution can speed cold or partially warm builds without creating output nondeterminism;
- a later Rust kernel can be added behind the pair-feature boundary if profiling still justifies it.

That gives us speed without committing to today's clustering strategy.

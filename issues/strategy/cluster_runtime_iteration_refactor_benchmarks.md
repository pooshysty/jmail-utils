# Cluster Runtime Iteration Refactor Benchmarks

Status: active implementation notes

## 2026-06-07 Initial 5k Sanity Baseline

Commit under test:

```text
4b69b07 Add cluster runtime cache store
```

This commit adds manifest/cache-store infrastructure only. It is not wired into the runtime pipeline, so this benchmark is a phase sanity baseline rather than an expected speedup point.

Command:

```bash
uv run jmail build linked-document-clusters \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --outdir /private/tmp/jmail_cluster_runtime_refactor_bench_5k_4b69b07 \
  --out /private/tmp/jmail_cluster_runtime_refactor_bench_5k_4b69b07/linked_document_clusters.jsonl \
  --limit-docs 5000 \
  --batch-size 5000 \
  --no-evidence-export \
  --skip-sanitation-rows \
  --no-candidate-count \
  --skip-risky-singleton-fetches \
  --force-singleton-primary-subject "your order is on its way"
```

Result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 22.24 | 24.01 | 0.98 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.010311,
  "evidence_writing": 0.0,
  "fetch": 0.387156,
  "membership_comparison": 0.007909,
  "preparation": 0.12111,
  "sanitation": 0.170835
}
```

Interpretation:

- No runtime improvement is expected yet because cache-store code is not used by the pipeline.
- The 5k slice is dominated by fixed startup, summary partitioning, and alias setup work rather than scheduled-doc clustering stages.
- Use this mostly to catch gross regressions while developing cache plumbing. Use larger slices once cached sanitation/preparation and pair-feature replay are wired in.

## 2026-06-07 Post Sanitized-Layer Records

Commit under test:

```text
1e7aba2 Add sanitized runtime layer records
```

This commit adds primitive sanitized-message and sanitation-decision records plus reconstruction tests. The runtime pipeline still does not read or write these layer records.

Command matched the initial 5k baseline, using `.venv/bin/python -m jmail_utils.cli.main` instead of `uv run` to avoid uv cache permission noise in the sandbox.

Result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 22.14 | 24.31 | 0.97 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.010673,
  "evidence_writing": 0.0,
  "fetch": 0.381865,
  "membership_comparison": 0.008573,
  "preparation": 0.123237,
  "sanitation": 0.176297
}
```

Interpretation:

- No output drift: linked rows, cluster count, scheduled docs, sanitized docs, candidate pairs, and related comparisons matched the initial 5k baseline.
- Wall time moved from `22.24s` to `22.14s`, well inside normal noise for this small slice.

## 2026-06-07 Post Prepared-Layer Records

Commit under test:

```text
9113e19 Add prepared runtime layer records
```

This commit adds primitive prepared-document and prepared-message records, row round-trips, and membership replay tests. The runtime pipeline still does not read or write these layer records.

Command matched the initial 5k baseline, using `.venv/bin/python -m jmail_utils.cli.main`.

Result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 22.00 | 24.23 | 0.97 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.011755,
  "evidence_writing": 0.0,
  "fetch": 0.38133,
  "membership_comparison": 0.008647,
  "preparation": 0.121201,
  "sanitation": 0.175229
}
```

Interpretation:

- No output or count drift relative to the previous 5k baselines.
- Wall time remained within noise while record conversion code is still out of the production path.

## 2026-06-07 Cache Option Plumbing Benchmark

Commit under test:

```text
40791c9 Plumb cluster runtime cache options
```

First benchmark attempt with `--cache-mode read-write --cache-dir /private/tmp/jmail_cluster_runtime_refactor_cache_40791c9 --workers 1` failed after `21.09s`:

```text
TypeError: open_cluster_pipeline_csv_writers() got an unexpected keyword argument 'cache'
```

Cause: cache/worker metrics were accidentally passed to `open_cluster_pipeline_csv_writers(...)` instead of only to finalization. A runner-level test was added so full pipeline cache-option plumbing is covered, not only parser and finalization helpers.

Fixed benchmark command:

```bash
.venv/bin/python -m jmail_utils.cli.main build linked-document-clusters \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --outdir /private/tmp/jmail_cluster_runtime_refactor_bench_5k_40791c9_fix \
  --out /private/tmp/jmail_cluster_runtime_refactor_bench_5k_40791c9_fix/linked_document_clusters.jsonl \
  --limit-docs 5000 \
  --batch-size 5000 \
  --no-evidence-export \
  --skip-sanitation-rows \
  --no-candidate-count \
  --skip-risky-singleton-fetches \
  --force-singleton-primary-subject "your order is on its way" \
  --cache-mode read-write \
  --cache-dir /private/tmp/jmail_cluster_runtime_refactor_cache_40791c9_fix \
  --workers 1
```

Fixed result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k + cache options | 21.96 | 24.35 | 0.97 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.010263,
  "evidence_writing": 0.0,
  "fetch": 0.376263,
  "membership_comparison": 0.007691,
  "preparation": 0.117721,
  "sanitation": 0.170547
}
```

Cache/worker metrics:

```json
{
  "cache": {
    "mode": "read-write",
    "dir": "/private/tmp/jmail_cluster_runtime_refactor_cache_40791c9_fix",
    "layers": {}
  },
  "workers": {
    "count": 1,
    "partition_count": 0,
    "failed_partition_count": 0
  }
}
```

Interpretation:

- The benchmark caught a real integration regression before the fix was committed.
- After the fix, output counts match the prior 5k baselines and cache/worker settings are recorded in both manifest and metrics.

## 2026-06-08 Post Candidate-Pair Records

Commit under test:

```text
e68c2fa Add candidate pair runtime records
```

This commit adds candidate-pair records and replay helpers. The production pipeline still computes pairs in the existing execution path.

Tests:

```bash
uv run pytest tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_membership.py
uv run pytest tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py
```

Results: `11 passed`, then `38 passed`.

Interpretation:

- No benchmark was recorded at this point because the new code was not wired into the production path. The next benchmark was taken after the pair-feature split.

## 2026-06-08 Pair-Feature Split Benchmark

Commit under test:

```text
4fffb6f Split cluster pair features from policy
```

This commit splits comparison into feature extraction plus policy classification. The change is methodologically important because it allows replaying cached pair features through revised policy logic without refetching, resanitizing, or reparsing documents.

Command matched the earlier 5k baseline with `--cache-mode off --workers 1`, using `.venv/bin/python -m jmail_utils.cli.main`.

Result, first run:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 32.41 | 33.29 | 1.65 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.013411,
  "evidence_writing": 0.0,
  "fetch": 0.908339,
  "membership_comparison": 0.012034,
  "preparation": 0.188631,
  "sanitation": 0.278493
}
```

Result, immediate rerun:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k rerun | 30.20 | 31.68 | 1.60 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.015196,
  "evidence_writing": 0.0,
  "fetch": 1.111235,
  "membership_comparison": 0.012813,
  "preparation": 0.184417,
  "sanitation": 0.262661
}
```

Interpretation:

- Output counts still match the prior 5k baselines.
- Wall time regressed materially versus the earlier 22s runs.
- The measured comparison-stage regression was only about 4ms to 5ms on 97 candidate pairs, so it could not explain the roughly 8s to 10s wall-time increase.
- Additional runner-level timing was needed before making further performance claims.

## 2026-06-08 Pair-Feature Classification Overhead Fix

Commit under test:

```text
16c46e4 Reduce pair feature classification overhead
```

This commit changes `PairFeatures` to a slotted frozen dataclass and avoids copying reason counts during classification.

Tests:

```bash
uv run pytest tests/test_cluster_pair_features.py tests/test_cluster_membership.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py
```

Result: `27 passed`.

Benchmark result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 28.90 | 30.92 | 1.25 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "assignment_writing": 0.011726,
  "evidence_writing": 0.0,
  "fetch": 0.457003,
  "membership_comparison": 0.009782,
  "preparation": 0.148986,
  "sanitation": 0.220298
}
```

Interpretation:

- Classification overhead moved back near the pre-split level.
- Wall time remained around 7s slower than the earlier 22s baselines, so the remaining slowdown was likely outside the measured partition execution stages.

## 2026-06-08 Runner-Level Timing Probe

Uncommitted instrumentation under test:

```text
jmail_utils/repair/cluster/pipeline/runner.py runner-level stage timings
```

This probe adds coarse timings for connection setup, corpus count/query setup, alias/merge setup, summary prepartitioning, dispatch planning, and total partition execution.

Tests:

```bash
uv run pytest tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pair_features.py
```

Result: `10 passed`.

Benchmark result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k + runner timing | 29.09 | 31.44 | 1.29 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Expanded stage timings:

```json
{
  "assignment_writing": 0.016298,
  "connection_setup": 0.007066,
  "corpus_counts": 0.025442,
  "corpus_services": 0.000003,
  "dispatch_planning": 0.006256,
  "doc_id_query": 0.276157,
  "evidence_writing": 0.0,
  "execution_total": 1.031448,
  "fetch": 0.549896,
  "manifest_writing": 0.000395,
  "membership_comparison": 0.013148,
  "merge_setup": 2.763002,
  "partition_artifact_writing": 0.003342,
  "preparation": 0.182411,
  "prepartition": 24.483325,
  "sanitation": 0.255782
}
```

Interpretation:

- The 5k runtime is dominated by `prepartition`, not by candidate-pair comparison.
- `execution_total` was about 1.0s and `membership_comparison` was about 13ms, so rewriting pair comparison in Rust would not move this 5k benchmark unless larger/full runs show a different profile.
- The next optimization pass should keep the pair-feature cache work, but the highest immediate runtime leverage is summary prepartitioning and alias/merge setup. Those layers also need manifests/caches so policy experiments can skip invariant front-half work.

## 2026-06-08 Post Pair-Feature Records

Uncommitted change under test:

```text
Add PairFeatureRecord serialization and replay helpers
```

This change adds pair-feature records, row round-trips, and replay from cached features to `DocumentComparison`. The production pipeline still computes features in the live comparison path.

Tests:

```bash
uv run pytest tests/test_cluster_runtime_pair_features.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_pair_features.py
uv run pytest tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py
```

Results: `6 passed`, then `52 passed`.

Benchmark result:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k | 27.10 | 29.21 | 1.21 | 106 | 4,964 | 103 | 121 | 97 | 52 |

Expanded stage timings:

```json
{
  "assignment_writing": 0.012187,
  "connection_setup": 0.007366,
  "corpus_counts": 0.030861,
  "corpus_services": 0.000003,
  "dispatch_planning": 0.005222,
  "doc_id_query": 0.319356,
  "evidence_writing": 0.0,
  "execution_total": 0.940836,
  "fetch": 0.510843,
  "manifest_writing": 0.000394,
  "membership_comparison": 0.010429,
  "merge_setup": 2.732998,
  "partition_artifact_writing": 0.002647,
  "preparation": 0.154045,
  "prepartition": 22.60117,
  "sanitation": 0.243293
}
```

Interpretation:

- Output counts still match every 5k baseline.
- No speedup was expected because the new pair-feature records are not yet in the production path.
- The bottleneck profile is unchanged: `prepartition` and `merge_setup` dominate this slice, while live comparison remains a very small fraction of wall time.

## 2026-06-08 Runtime Layer Cache Builders

Uncommitted change under test:

```text
Add per-partition sanitized, prepared, candidate-pair, and pair-feature cache builders
```

This change wires runtime layer cache reads/writes into scheduled partition execution. Cache-off runs keep the live path. Read-write runs write cold layers, and warm runs replay cached pair features through the same membership engine. The normal output manifest now records actual cache layer metrics after execution.

Tests:

```bash
uv run pytest tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_runner.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_runtime_store.py
uv run pytest tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py tests/test_cluster_pair_features.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py
```

Results: `15 passed`, then `74 passed`.

Cache-off benchmark:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k cache off | 31.71 | 32.87 | 1.63 | 106 | 4,964 | 103 | 103 | 121 | 97 | 52 |

Cold read-write benchmark:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k cold cache | 29.51 | 30.67 | 1.71 | 106 | 4,964 | 103 | 103 | 121 | 97 | 52 |

Warm read-write benchmark:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k warm cache | 29.87 | 30.94 | 1.33 | 106 | 4,964 | 103 | 0 | 121 | 97 | 52 |

Warm cache layer metrics:

```json
{
  "candidate_pairs": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "pair_features": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "prepared_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 242},
  "sanitized_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 224}
}
```

Warm expanded stage timings:

```json
{
  "assignment_writing": 0.013042,
  "cache_manifest": 0.23924,
  "connection_setup": 0.00868,
  "corpus_counts": 0.028839,
  "dispatch_planning": 0.007039,
  "doc_id_query": 0.298117,
  "execution_total": 0.184488,
  "fetch": 0.000002,
  "membership_comparison": 0.002884,
  "merge_setup": 3.022572,
  "prepartition": 25.550374
}
```

Artifact parity checks:

```text
linked_document_clusters.jsonl cache-off vs warm: cmp exit 0
cluster_assignments.jsonl cache-off vs warm: cmp exit 0
```

Interpretation:

- Warm cache behavior is correct for scheduled partitions: no corpus documents were fetched, and all four runtime layers hit 50/50 partitions.
- The production artifacts were byte-identical between cache-off and warm-cache runs for the two primary outputs.
- The scheduled execution stage dropped from about `1.41s` cold cache to `0.18s` warm cache, and membership replay dropped to about `3ms`.
- Wall time did not improve on this 5k slice because `prepartition` and `merge_setup` still dominate the run. The next optimization should cache Layer 1 summary partition/dispatch and then alias/merge setup if possible.

## 2026-06-08 Summary Partition Cache

Uncommitted change under test:

```text
Add summary_partitions runtime layer cache
```

This change persists the summary partition plan and document summaries. Warm runs can skip `build_summary_partition_plan(...)` while still recomputing cheap dispatch and projecting direct-singleton artifacts from cached summaries.

Tests:

```bash
uv run pytest tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_runtime_store.py
uv run pytest tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py tests/test_cluster_pair_features.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py
```

Results: `12 passed`, then `74 passed`.

Cold read-write benchmark with a fresh cache:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k cold summary cache | 26.76 | 28.38 | 1.39 | 106 | 4,964 | 103 | 103 | 121 | 97 | 52 |

Warm read-write benchmark using the same cache:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k warm summary cache | 3.31 | 3.44 | 0.20 | 106 | 4,964 | 103 | 0 | 121 | 97 | 52 |

Warm cache layer metrics:

```json
{
  "candidate_pairs": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "pair_features": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "prepared_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 242},
  "sanitized_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 224},
  "summary_partitions": {"hit_count": 1, "miss_count": 0, "write_count": 0, "rows_read": 9947}
}
```

Warm expanded stage timings:

```json
{
  "assignment_writing": 0.011873,
  "cache_manifest": 0.180533,
  "connection_setup": 0.007536,
  "corpus_counts": 0.025765,
  "dispatch_planning": 0.004844,
  "doc_id_query": 0.252752,
  "execution_total": 0.113285,
  "fetch": 0.000001,
  "membership_comparison": 0.001699,
  "merge_setup": 2.508619,
  "partition_artifact_writing": 0.002171
}
```

Artifact parity checks:

```text
linked_document_clusters.jsonl cold vs warm: cmp exit 0
cluster_assignments.jsonl cold vs warm: cmp exit 0
```

Interpretation:

- This is the first material iteration-speed win in the refactor: warm 5k runtime dropped from roughly `27s` to `3.31s`.
- The summary partition layer eliminated the prior `prepartition` bottleneck on warm runs.
- Remaining warm wall time is now dominated by alias/merge setup at about `2.51s`, plus corpus doc-id/count queries and corpus fingerprinting.
- The lower runtime layers are still doing their job: no scheduled documents were fetched, and membership replay remained under `2ms`.

## 2026-06-08 Safe-Alias Map Cache

Uncommitted change under test:

```text
Cache safe_alias_maps before MergeConfig construction
```

This change caches conservative alias maps and the safe-alias report by mapping-table content hash and `min_safe_alias_occurrences`. It is intentionally implemented in `jmail_utils/repair/cluster/pipeline/config.py`, not the runtime layer builder class, because it is needed before `MergeConfig` exists.

Tests:

```bash
uv run pytest tests/test_cluster_pipeline_config.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_runtime_store.py
uv run pytest tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_config.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py tests/test_cluster_pair_features.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py
uv run pytest tests/test_cluster_pipeline_config.py
```

Results: `15 passed`, `77 passed`, then `3 passed` after the cached report-order fix.

Cold read-write benchmark with a fresh all-layer cache:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k cold all-layer cache | 26.44 | 27.85 | 1.29 | 106 | 4,964 | 103 | 103 | 121 | 97 | 52 |

Warm read-write benchmark using the same cache:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k warm all-layer cache | 0.88 | 1.15 | 0.15 | 106 | 4,964 | 103 | 0 | 121 | 97 | 52 |

Warm rerun after report-order fix:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k warm all-layer cache | 0.93 | 1.19 | 0.16 | 106 | 4,964 | 103 | 0 | 121 | 97 | 52 |

Warm cache layer metrics after the report-order fix:

```json
{
  "safe_alias_maps": {"hit_count": 1, "miss_count": 0, "write_count": 0, "rows_read": 4581},
  "summary_partitions": {"hit_count": 1, "miss_count": 0, "write_count": 0, "rows_read": 9947},
  "candidate_pairs": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "pair_features": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 97},
  "prepared_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 242},
  "sanitized_documents": {"hit_count": 50, "miss_count": 0, "write_count": 0, "rows_read": 224}
}
```

Warm expanded stage timings after the report-order fix:

```json
{
  "assignment_writing": 0.011317,
  "cache_manifest": 0.201456,
  "connection_setup": 0.006746,
  "corpus_counts": 0.029763,
  "dispatch_planning": 0.0048,
  "doc_id_query": 0.28445,
  "execution_total": 0.135033,
  "fetch": 0.000002,
  "membership_comparison": 0.002484,
  "merge_setup": 0.024612,
  "partition_artifact_writing": 0.002152
}
```

Artifact parity checks after the report-order fix:

```text
linked_document_clusters.jsonl cold vs warm: cmp exit 0
cluster_assignments.jsonl cold vs warm: cmp exit 0
safe_alias_report.json cold vs warm: cmp exit 0
```

Interpretation:

- Warm 5k iteration now runs in under a second while preserving byte-identical primary outputs and safe-alias report output.
- The remaining measured warm costs are corpus fingerprinting (`cache_manifest`, about `0.20s`), doc-id query (`0.28s`), and cached execution/artifact writes (`0.14s`).
- This is now fast enough for tight label/eval loops on small snapshots. Larger snapshots still need benchmarking because cache read volume and artifact writing will scale.

## 2026-06-08 Deterministic Worker Framework

Uncommitted change under test:

```text
Add cache-off threaded scheduled-partition workers with parent-side ordered emission
```

This change parallelizes cache-off scheduled partition work when `--workers N` is greater than `1`. The parent still writes evidence rows, cluster assignments, and cluster IDs in scheduled partition order. Cache-enabled execution remains sequential for now because shared cache writes and aggregate cache metrics need a separate shard/merge design.

Tests:

```bash
uv run pytest tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_runner.py
uv run pytest tests/test_cluster_eval_snapshots.py tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_config.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py tests/test_cluster_pair_features.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py
```

Results: `5 passed`, then `82 passed`.

Cache-off worker comparison:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Worker partitions | Fetched docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k workers=1 | 23.77 | 24.98 | 1.11 | 106 | 4,964 | 103 | 0 | 103 | 97 | 52 |
| 5k workers=2 | 23.15 | 25.08 | 1.16 | 106 | 4,964 | 103 | 50 | 103 | 97 | 52 |

Artifact parity checks:

```text
linked_document_clusters.jsonl workers=1 vs workers=2: cmp exit 0
cluster_assignments.jsonl workers=1 vs workers=2: cmp exit 0
```

Interpretation:

- The deterministic worker framework preserves primary artifact bytes for this 5k slice.
- Workers do not materially improve the 5k wall time because the run is dominated by summary prepartition and safe-alias setup, not scheduled partition execution.
- The `sanitation` and `preparation` stage timings in worker mode are summed worker time, not wall-clock critical path time. That is acceptable for now but should be made explicit if we later use these fields for worker efficiency reports.
- Cache-enabled warm runs remain the main speed path for iteration; worker parallelism is available for cache-off/cold no-cache execution but needs process-based or shard-aware cache work before it is likely to matter on large cold builds.

## 2026-06-08 Shared Body Normalization

Uncommitted change under test:

```text
Derive normalize_body(...) from normalize_body_with_quote_markers(...)
```

This change makes plain body normalization reuse the quote-marked normalized text, so sanitation primes the expensive normalization cache used by preparation. The public `normalize_body(...)` output is unchanged.

Tests:

```bash
uv run pytest tests/test_normalize_quote_and_footer.py tests/test_sanitation_units.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_membership.py tests/test_dedupe_units.py tests/test_dedupe_low_information.py
uv run pytest tests/test_cluster_eval_snapshots.py tests/test_cluster_runtime_manifest.py tests/test_cluster_runtime_store.py tests/test_cluster_runtime_sanitized_layer.py tests/test_cluster_runtime_prepared_layer.py tests/test_cluster_runtime_candidate_pairs.py tests/test_cluster_runtime_pair_features.py tests/test_cluster_pipeline_config.py tests/test_cluster_pipeline_runner.py tests/test_cluster_pipeline_execution.py tests/test_cluster_pipeline_outputs.py tests/test_cluster_pipeline_metrics.py tests/test_cluster_pipeline_finalization.py tests/test_cluster_membership.py tests/test_cluster_pair_features.py tests/test_dedupe_units.py tests/test_dedupe_candidate_generation.py tests/test_dedupe_low_information.py tests/test_sanitation_units.py tests/test_normalize_quote_and_footer.py
```

Results: `99 passed`, then `152 passed`.

Cache-off benchmark:

| Scope | Wall s | User s | Sys s | Linked rows | Cluster count | Scheduled docs | Fetched docs | Sanitized docs | Candidate pairs | Related comparisons |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5k cache off | 24.82 | 26.13 | 1.15 | 106 | 4,964 | 103 | 103 | 121 | 97 | 52 |

Stage timings:

```json
{
  "execution_total": 0.643729,
  "fetch": 0.399125,
  "membership_comparison": 0.008862,
  "merge_setup": 2.714332,
  "preparation": 0.042438,
  "prepartition": 20.604046,
  "sanitation": 0.174508
}
```

Artifact parity checks versus the previous current cache-off workers=1 run:

```text
linked_document_clusters.jsonl: cmp exit 0
cluster_assignments.jsonl: cmp exit 0
safe_alias_report.json: cmp exit 0
```

Interpretation:

- The change preserved output bytes on the 5k slice.
- Scheduled-stage timings improved: preparation dropped from about `0.144s` to `0.042s`; sanitation dropped from about `0.214s` to `0.175s`.
- Wall time remains governed by prepartition and merge setup when cache is disabled, so the visible win is mainly for cold scheduled work and larger scheduled slices.

## 2026-06-08 Final Verification

Commit range under verification:

```text
9c48014..e713b34
```

Full test suite:

```bash
uv run pytest
```

Result: `317 passed`.

Search parity:

```bash
uv run jmail parity search --fail-on-diff
```

Result: passed, `byte_identical: true`, `generated_fingerprint` matched `reference_fingerprint`.

Map parity:

```bash
uv run jmail parity maps \
  --file emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out /private/tmp/jmail_parity_maps_after_cluster_runtime_refactor.json \
  --fail-on-diff
```

Result: failed because checked-in maps differ from generated maps, consistent with the known historical drift documented in the spec.

Key linked-cluster generated values from the report:

| Metric | Generated |
|---|---:|
| `linked_document_clusters` rows | 166,031 |
| `cluster_count` | 945,615 |
| `largest_cluster_size` | 262 |
| `scheduled_doc_count` | 184,756 |
| `sanitized_doc_count` | 184,989 |
| `build_linked_document_clusters` time | 426.15s |

The generated linked-cluster counts match the current runtime baseline recorded in the spec (`166,031` linked rows and `945,615` clusters), while the reference checked-in `maps/linked_document_clusters.jsonl` has `170,196` rows. This is the pre-existing map drift, not evidence that the cache refactor changed default generated membership.

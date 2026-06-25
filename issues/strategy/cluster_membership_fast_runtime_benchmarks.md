# Cluster Membership Fast Runtime Benchmarks

Status: active implementation notes

## 2026-06-07 20k Runtime Build

Corpus and options:

```bash
.venv/bin/python -m jmail_utils.cli.main build linked-document-clusters \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --outdir /private/tmp/jmail_cluster_bench_<label>_20k \
  --out /private/tmp/jmail_cluster_bench_<label>_20k/linked_document_clusters.jsonl \
  --limit-docs 20000 \
  --batch-size 5000 \
  --no-evidence-export \
  --skip-sanitation-rows \
  --no-candidate-count
```

Notes:

- Used `.venv/bin/python` instead of `uv run` because sandboxed `uv` failed before Python startup.
- Baseline revision is `912de7f` (`Add limited cluster evidence sink`), immediately before the pipeline switched to `build_cluster_membership`.
- `--no-candidate-count` gives the old path its fastest available metric mode. On the new path it is a documented no-op because candidate pairs are counted during comparison.

| Revision | Change | Wall s | User s | Sys s | vs baseline |
|---|---:|---:|---:|---:|---:|
| `912de7f` | old evidence-first runtime path | 121.60 | 117.18 | 2.50 | baseline |
| `e98d8ae` | initial membership-engine pipeline switch | 123.44 | 116.80 | 2.48 | -1.5% |
| `6928279` | avoid policy checks for unrelated pairs | 118.87 | 113.04 | 2.36 | +2.2% |
| `28903bb` | skip discarded largest-cluster row materialization | 106.22 | 105.51 | 2.18 | +12.7% |

Final `28903bb` metrics:

```json
{
  "candidate_pair_count": 362289,
  "related_comparison_count": 8292,
  "related_evidence_count": 0,
  "cluster_count": 19359,
  "largest_cluster_size": 63,
  "scheduled_doc_count": 5230,
  "sanitized_doc_count": 7865,
  "sanitized_message_count": 12374,
  "stage_timings_s": {
    "assignment_writing": 0.069219,
    "evidence_writing": 0.0,
    "fetch": 1.746277,
    "membership_comparison": 57.962627,
    "preparation": 9.160043,
    "sanitation": 12.102631
  }
}
```

Artifact comparison against baseline:

| Artifact | Result |
|---|---|
| `cluster_assignments.jsonl` | byte-identical |
| `linked_document_clusters.jsonl` | byte-identical |
| `largest_clusters.jsonl` | intentional diff |

`largest_clusters.jsonl` differs because runtime rows now leave `canonical_message_count` blank instead of calling `merge_cluster`. Among the 250 top rows, 158 also have top-subject/top-sender tie-order differences because the runtime row builder sorts by `(-count, value)` instead of old insertion-order `Counter.most_common` ties.

## Interpretation

The initial streaming-membership switch did not win by itself on the 20k slice. The retained costs were still dominated by comparison, sanitation, preparation, prepartitioning, and avoidable largest-cluster row materialization. The material win came after:

- avoiding policy reason set work for unrelated comparisons;
- not building largest-cluster summary rows that cannot enter the top-250 output.

The runtime membership and linked-cluster artifacts stayed stable where product behavior depends on them.

## Ordering Probes

Added repeatable probe:

```bash
.venv/bin/python scripts/probe_cluster_membership_ordering.py \
  --file emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl \
  --batch-size 5000
```

The probe compares old sorted-evidence union membership against new streaming membership on scheduled partitions. It does not call `merge_cluster`.

| Scope | Scheduled partitions | Scheduled docs | Sanitized docs | Max prepared partition | Candidate pairs | Related comparisons | Mismatches | Elapsed s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `--limit-docs 20000` | 1,798 | 5,230 | 7,865 | 811 | 362,289 | 8,292 | 0 | 158.849 |
| full corpus | 93,077 | 220,329 | 226,699 | 811 | 867,886 | 308,438 | 0 | 1,072.858 |

## Parity Gates

Search parity passed:

```bash
uv run jmail parity search --fail-on-diff
```

Initial runtime map parity was blocked before linked-cluster generation:

```bash
uv run jmail parity maps \
  --file emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out /private/tmp/jmail_parity_maps_after_membership.json \
  --fail-on-diff
```

Failure:

```text
recipient payload item 1 must be a string, got NoneType
```

The same command fails at baseline revision `912de7f`, before the pipeline switch, so this is a pre-existing entity-table generation blocker rather than a cluster-membership regression.

Follow-up: `parse_recipient_contacts(...)` was changed to ignore `null` entries inside recipient JSON lists. After that, runtime map parity reached linked-cluster generation but still failed due broad entity-table/reference drift. The linked-cluster stage took `642.223s` in that parity command, and generated `166,031` linked rows versus `170,196` checked-in rows.

## Historical Map Checkpoint Sanity

The checked-in `maps/*.csv` artifacts only appear in git history at:

```text
c81b096 2026-05-27 23:33:17 -0700 Initial workspace baseline
```

The files themselves have May 5 mtimes, but the repo does not contain a separate May 5 generation commit.

Exact `c81b096` sanity run:

```bash
./.venv/bin/python -m jmail_utils.cli.main \
  build linked-document-clusters \
  --file ./emails.parquet \
  --mapping-table ./maps/entity_group_resolved_mapping.jsonl \
  --outdir /private/tmp/jmail_cluster_full_refmapping_maps_checkpoint \
  --out /private/tmp/jmail_cluster_full_refmapping_maps_checkpoint/linked_document_clusters.jsonl \
  --batch-size 5000 \
  --no-evidence-export \
  --skip-sanitation-rows \
  --no-candidate-count \
  --skip-risky-singleton-fetches \
  --force-singleton-primary-subject "your order is on its way"
```

Result: failed after `83.46s`:

```text
AttributeError: 'list' object has no attribute 'fetch_documents'
```

Cause: `c81b096` shadows the `documents = CorpusDocuments(...)` fetcher with a local `documents = [fetched_lookup[doc_id] ...]` list inside the scheduled-partition loop. The next batch then calls `documents.fetch_documents(...)` on that list. So the exact initial checkpoint cannot reproduce the full maps as checked in.

Nearest runnable checkpoint:

```text
3869387 2026-05-27 23:53:21 -0700 Fix linked cluster pipeline sanitation output
```

Same full direct build command at `3869387` completed:

| Revision | Wall s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Compared against checked-in maps |
|---|---:|---:|---:|---:|---:|---|
| `3869387` | 548.23 | 170,196 | 942,139 | 184,756 | 184,989 | byte-identical for `linked_document_clusters.jsonl`, `cluster_assignments.jsonl`, and `largest_clusters.jsonl` |

Immediate pre-switch baseline:

```text
912de7f Add limited cluster evidence sink
```

Same full direct build command at `912de7f` completed:

| Revision | Wall s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Compared against `3869387`/maps |
|---|---:|---:|---:|---:|---:|---|
| `912de7f` | 564.43 | 166,031 | 945,615 | 184,756 | 184,989 | differs from maps |

Current implementation after membership optimization:

| Revision | Wall s | Linked rows | Cluster count | Scheduled docs | Sanitized docs | Compared against `912de7f` |
|---|---:|---:|---:|---:|---:|---|
| current (`e5fcaa1` plus local null-recipient fix) | 473.95 | 166,031 | 945,615 | 184,756 | 184,989 | byte-identical for `linked_document_clusters.jsonl` and `cluster_assignments.jsonl`; `largest_clusters.jsonl` intentionally differs |

Conclusion:

- The May checked-in maps are reproducible at `3869387`.
- The checked-in map drift was introduced after `3869387` and before the membership optimization.
- The membership optimization itself did not change runtime linked-cluster membership relative to immediate pre-switch baseline `912de7f`.
- The latest changes are performance-positive versus `912de7f` on the full direct checked-mapping build: `473.95s` vs `564.43s` wall time, about `16.0%` faster.

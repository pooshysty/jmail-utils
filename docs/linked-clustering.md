# Linked-document clustering

Linked-document clustering groups documents that should be treated as related during search and dump workflows.

For artifact ownership, including the distinction between generated review queues, durable reviewed labels, and runtime generated artifacts, see [`artifact-taxonomy.md`](artifact-taxonomy.md).

This is necessary because a single real-world email thread can appear in several corpus forms:

- duplicated release copies;
- overlapping thread snapshots;
- forwarded or nested message branches;
- source documents that contain multiple messages;
- sanitized fragments created during clustering;
- low-information wrapper documents that need conservative handling.

## Runtime artifact

The runtime map is:

```text
maps/linked_document_clusters.jsonl
```

Search uses this map when `--include-linked-clusters` is requested during dump generation.

Example:

```bash
uv run jmail search \
  --file .workspace/data/emails.parquet \
  --any nigeria \
  --dump .workspace/reports/nigeria_dump.txt \
  --include-linked-clusters
```

## Main build command

```bash
uv run jmail build linked-document-clusters --file .workspace/data/emails.parquet
```

Use a resolved participant mapping for safe-alias loading:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --mapping-table maps/entity_group_resolved_mapping.jsonl
```

Write audit outputs and the runtime map explicitly:

```bash
uv run jmail build linked-document-clusters \
  --file .workspace/data/emails.parquet \
  --outdir .workspace/reports/linked-cluster-audit \
  --out maps/linked_document_clusters.jsonl
```

## Pipeline shape

At a high level, clustering does this:

```text
fetch corpus document summaries
        |
        v
prepartition documents with cheap keys
        |
        v
fetch candidate partitions
        |
        v
sanitize / split unsafe source rows where needed
        |
        v
compare messages and documents with scoped heuristics
        |
        v
write cluster assignments and audit outputs
        |
        v
flatten to linked_document_clusters.jsonl
```

The pipeline is intentionally conservative about weak global glue. Subject-only, sender-only, footer-only, and generic-template evidence can create large false-positive clusters, so stronger evidence and scoped policies are preferred.

## Manual Validation Basis

The linked-cluster generator is not a generic dedupe model. Its current shape came from manual inspection of Jmail documents, manually labeled examples, and heuristics added to explain those examples. The old labeling/evaluation dashboard was removed because it was too slow and made the codebase sprawl; do not recreate that shape by default.

Treat the current cluster output as a source-backed hypothesis:

- a linked cluster means "these documents are useful to inspect together," not "these are perfectly identical";
- a singleton means "no safe link was found under current rules," not "this document is unique";
- a sanitation/explosion decision means "the raw document shape was risky," not "the repair is final";
- a parity match means "the artifact did not drift," not "the cluster is correct."

When changing cluster behavior, preserve the distinction between mechanical refactor checks and outcome-improvement checks. Mechanical refactors should keep existing outputs stable. Outcome-improving changes should be evaluated with source-backed labels and sampled review, even when parity changes are expected.

## Bounded Review Loop

A useful cluster review loop should stay small and source-backed:

1. choose a bounded batch from cluster audit artifacts, stratified by source family, cluster size, confidence, sanitation label, and weak-edge burden;
2. show enough context to answer one concrete question: "should these documents be inspected together as the same duplicate/thread family?";
3. record `yes`, `no`, or `uncertain` plus a short source-check note;
4. promote only clear, source-backed decisions into regression fixtures or benchmark cases.

The goal is not to label the whole archive. The goal is to make heuristic changes accountable. Ambiguous cases should stay in review queues until source material, better OCR, or body/provenance repair makes the expected answer clear.

CSV is a local/export format for bounded spreadsheet review queues and audit exports. Canonical labels should move to JSONL or another typed store so nested evidence, nulls, ids, and reviewer decisions are not compressed into fragile spreadsheet cells.

Useful existing artifacts for such a queue:

- `cluster_assignments.jsonl`: canonical final assignment rows before flattening to `linked_document_clusters.jsonl`;
- `related_evidence.jsonl`: canonical pairwise evidence reasons and scores, when evidence export is enabled;
- `sanitation_decisions.jsonl`: canonical rows for documents that were cleaned, exploded, quarantined, or flagged for review;
- `largest_clusters.jsonl` and size distribution JSONLs: high-blast-radius clusters to sample deliberately;
- `maps/linked_document_clusters.jsonl`: runtime expansion surface to compare against search behavior.

Build a bounded cluster review queue from checked-in or freshly generated cluster artifacts:

```bash
uv run jmail audit cluster-review-queue \
  --file .workspace/data/emails.parquet \
  --cluster-output-dir maps \
  --out .workspace/reports/cluster_review_queue.csv \
  --limit 50 \
  --members-per-cluster 5
```

Each row is one cluster-level hypothesis with blank reviewer fields. Use `review_label=yes` when the sampled documents should be inspected together as the same duplicate/thread family, `no` when the link is wrong or misleading, and `uncertain` when source material or more context is needed. The queue is an export/review surface, not canonical label truth.

## Risky-singleton recovery

Some documents are risky to compare globally in the main pass, especially wrapper or bundle documents that might contain unrelated material. The recovery stage is a second pass that tries to attach only safely supported singleton components to existing clusters.

The recovery code lives under:

```text
jmail_utils/repair/cluster/recovery/
```

The key design rule is: recover recall from suspicious singleton documents without reopening the whole archive or introducing weak transitive glue.

### Safe recovery shape

```text
finished main clustering run
        |
        v
build strong message-to-cluster index
        |
        v
process risky singleton documents only
        |
        v
restore/split internal components when needed
        |
        v
attach only components with clean strong evidence
        |
        v
leave singleton or quarantine ambiguous cases
```

### Trusted and untrusted evidence

High-trust attachment evidence includes exact message-level or substantial-content keys, such as:

- exact `Message-ID`;
- exact substantial-body hash;
- exact sufficiently long quoted-block hash;
- exact attachment hash when the attachment is substantive user/document content;
- exact `(normalized sender, sent-day, substantial-body-hash)`;
- exact `In-Reply-To` or `References` only as supporting evidence.

Do not use these as global attach keys:

- subject alone;
- sender alone;
- recipient overlap alone;
- footer similarity;
- weak fuzzy body similarity;
- generic shipping, receipt, alert, or scheduling-template text.

### Component policy

A risky raw document may contain one coherent thread, several unrelated threads, or a mix of useful messages and low-information footer fragments.

When one restored component has a clean strong hit to an existing cluster, attach that coherent component. Do not attach the whole raw container merely because one fragment matched. If different components hit different clusters, split and attach component-by-component. If decomposition or evidence is contradictory, leave the document singleton or quarantine it.

The recovery code also vetoes low-trust body-hash anchors such as contact-card fragments, confidentiality disclaimers, and scheduling footers when they are the only evidence for attachment.

### Useful validation metrics

When changing recovery behavior, report at least:

1. risky singleton count;
2. risky singletons processed;
3. risky singletons left singleton;
4. risky singletons quarantined;
5. risky singletons split into multiple components;
6. risky singletons attached to an existing cluster;
7. number of attached components;
8. number of cluster sizes changed;
9. runtime and fetched-document counts.

## Parity check

The full runtime-map parity check regenerates linked-document clusters from the parquet and compares them to the checked-in reference:

```bash
uv run jmail parity maps \
  --file .workspace/data/emails.parquet \
  --entity-tables maps \
  --linked-document-clusters maps/linked_document_clusters.jsonl \
  --out parity_maps.json \
  --fail-on-diff
```

## Implementation map

| Module | Role |
|---|---|
| `jmail_utils/repair/cluster/pipeline/` | Streamed clustering pipeline package: public runner, partition planning, dispatch scheduling, and batch execution. |
| `jmail_utils/repair/cluster/build.py` | Public build helper that produces runtime linked-cluster artifacts. |
| `jmail_utils/repair/cluster/heuristics/` | Message/document comparison heuristics, policies, identifiers, templates, and temporal checks. |
| `jmail_utils/repair/cluster/recovery/` | Risky-singleton recovery pass. |
| `jmail_utils/repair/cluster/artifacts.py` | Shared cluster artifact row builders, JSONL writers, bounded CSV export helpers, and size metrics used by pipeline and recovery. |
| `jmail_utils/repair/cluster/evidence.py` | Evidence structures/helpers for related documents. |
| `jmail_utils/search/clusters.py` | Runtime linked-cluster row model and JSONL reader/writer. |
| `jmail_utils/repair/cluster/assignments.py` | Current flattening from assignment rows into runtime linked-cluster rows. |

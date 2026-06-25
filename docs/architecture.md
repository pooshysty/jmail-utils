# Architecture

`jmail_utils` turns a noisy parquet email corpus into searchable runtime artifacts and repair/audit outputs.

The repo's center of gravity is not a single model or one command. It is a small pipeline:

```text
.workspace/data/emails.parquet
        |
        v
+-------------------------------------+
| DuckDB corpus store + normalization |
+-------------------------------------+
        |
        +-------------------------------+
        |                               |
        v                               v
+---------------------+       +-------------------------+
| participant entities |       | linked document clusters |
+---------------------+       +-------------------------+
        |                               |
        +---------------+---------------+
                        v
              search, rendering, dumps
                        |
                        v
                drift snapshots and audits
```

## Core concepts

### Corpus row / message

A corpus row is one parquet row normalized into an email-like record. It may have subject, sender, recipients, parsed dates, body fields, provenance fields, and source identifiers. Runtime code opens a `CorpusConnection`, then uses focused corpus services rather than reading parquet files directly.

Primary implementation areas:

- `jmail_utils/corpus/connection.py`
- `jmail_utils/corpus/search_rows.py`
- `jmail_utils/corpus/summaries.py`
- `jmail_utils/corpus/schema.py`
- `jmail_utils/core/models.py`

### Document / `doc_id`

A `doc_id` identifies a published Jmail document. One document may contain one message, several rows from the same thread, a forwarded message, quoted material, or mixed/nested material.

Search returns row-level matches, but rendering and dump workflows usually operate at the document level.

Primary implementation areas:

- `jmail_utils/corpus/documents.py`
- `jmail_utils/search/rendering/document.py`
- `jmail_utils/search/rendering/matching.py`

### Participant entity

A participant entity is the repo's best answer to: "Which messy contact strings are really the same person or mailbox?"

The automatic build groups raw participant variants from `sender`, `to`, `cc`, and `bcc`. Human labels then correct names, anchors, rejected variants, and group merges. Related review labels can also flag suspicious email terms for audit without changing resolved maps.

Primary implementation areas:

- `jmail_utils/repair/entities/group/`
- `jmail_utils/repair/entities/resolution/`
- `jmail_utils/search/contacts/`

### Linked-document cluster

A linked-document cluster groups documents that should be considered related during search/dump workflows. This handles duplicate releases, overlapping thread snapshots, forwarded branches, and sanitized fragments.

Primary implementation areas:

- `jmail_utils/repair/cluster/pipeline/`
- `jmail_utils/repair/cluster/build.py`
- `jmail_utils/repair/cluster/heuristics/`
- `jmail_utils/repair/cluster/recovery/`
- `jmail_utils/search/clusters.py`

### Parity / Drift Snapshots

Parity commands compare generated artifacts against checked-in references. They are useful after refactors because they separate behavioral changes from mechanical code movement, but they are drift reports rather than proof that the checked-in outcome is correct.

Primary implementation areas:

- `jmail_utils/parity/csv.py`
- `jmail_utils/parity/overrides.py`
- `jmail_utils/parity/maps.py`

### Audit

Audits diagnose corpus and clustering problems without necessarily producing runtime artifacts. Current audit areas include candidate blocking pressure, provenance, sanitation decisions, and likely missing message splits.

Primary implementation areas:

- `jmail_utils/corpus/blocking.py`
- `jmail_utils/corpus/provenance.py`
- `jmail_utils/corpus/sanitation.py`
- `jmail_utils/repair/audit/split/`

## Package responsibilities

| Package | Responsibility |
|---|---|
| `core/` | Shared email/message dataclasses plus artifact constants and CSV helpers. |
| `normalize/` | Pure-ish normalization for contacts, participants, body text, subject text, datetimes, and similarity inputs. |
| `corpus/` | DuckDB/parquet store, schema validation, message/document fetching, provenance, sanitation, and corpus blocking summaries. |
| `search/` | Runtime search models, row search, contact lookup, linked-cluster map readers, and document rendering. |
| `repair/` | Offline participant/entity repair, linked-document clustering, audit commands, fixtures, and version snapshots. |
| `parity/` | CSV, override, runtime-map, and search-output reproducibility/drift snapshots. |
| `cli/` | `argparse` parser and command handlers. |

## Artifact flow

### Participant/entity maps

```text
parquet corpus
   |
   v
entity_group_mapping.jsonl
entity_group_summary.jsonl
entity_group_review_candidates.jsonl
canonical_email_registry.jsonl
   |
   +-- review/overrides/entity_names.jsonl
   +-- review/overrides/entity_group_links.jsonl
   |
   v
entity_group_resolved_mapping.jsonl
entity_group_resolved_summary.jsonl
```

Runtime contact search reads the resolved JSONL maps when they are present. The
old checked-in CSV runtime map contract has been retired.

`review/overrides/suspicious_email_terms.jsonl` lives with the analyst labels but is consumed by `jmail audit entity-emails`; it is not a participant-resolution input.

### Linked-document clusters

```text
parquet corpus
   |
   +-- optional participant entity mapping for safe aliases
   |
   v
linked-document clustering pipeline
   |
   +-- audit outputs such as cluster assignments, metrics, size distributions, evidence, sanitation decisions
   |
   v
maps/linked_document_clusters.jsonl
```

Search uses `maps/linked_document_clusters.jsonl` only when linked-cluster expansion is requested.

## Runtime versus build-time data

The runtime essentials are small:

```text
maps/entity_group_resolved_mapping.jsonl
maps/entity_group_resolved_summary.jsonl
maps/linked_document_clusters.jsonl
```

The repo also keeps baseline tables, override inputs, queues, and debug/supporting artifacts because they make rebuilds and review workflows reproducible.

## Where to start

- For the runtime-search versus repair boundary, see [`runtime-vs-repair.md`](runtime-vs-repair.md).
- For source families and damage classes, see [`source-taxonomy.md`](source-taxonomy.md).
- For common commands, see [`workflows.md`](workflows.md).
- For participant/entity map details, see [`entity-resolution.md`](entity-resolution.md).
- For clustering details, see [`linked-clustering.md`](linked-clustering.md).
- For reproducibility and drift snapshots, see [`parity.md`](parity.md).
- For development conventions, see [`development.md`](development.md).

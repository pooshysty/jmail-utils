# CLI reference

Generated from `jmail_utils.cli.parser.build_parser()`.

## `jmail`

```text
usage: jmail [-h] [--log-level {CRITICAL,ERROR,WARNING,INFO,DEBUG}]
             {schema,search,document,contacts,parity,build,audit,review} ...

Browse, audit, and repair Jmail parquet corpora

positional arguments:
  {schema,search,document,contacts,parity,build,audit,review}
    schema              Inspect the parquet schema
    search              Search the parquet corpus
    document            Render a single document by doc_id
    contacts            Contact lookup helpers
    parity              Run reproducibility and drift snapshots
    build               Build derived repo artifacts
    audit               Audit helpers
    review              Build and serve lightweight manual review queues

options:
  -h, --help            show this help message and exit
  --log-level {CRITICAL,ERROR,WARNING,INFO,DEBUG}
```

### `jmail audit`

```text
usage: jmail audit [-h]
                   {blocking-stats,source-summary,entity-emails,nested-messages,split-review-queue,cluster-review-queue}
                   ...

positional arguments:
  {blocking-stats,source-summary,entity-emails,nested-messages,split-review-queue,cluster-review-queue}
    blocking-stats      Estimate blocking pressure for clustering
    source-summary      Summarize provenance families and emit bounded review-
                        sampling strata
    entity-emails       Audit placeholder and suspicious email terms in entity
                        maps and contact search scopes
    nested-messages     Audit likely missing nested/forwarded/quoted message
                        splits
    split-review-queue  Build a bounded yes/no review queue from a nested-
                        message audit CSV
    cluster-review-queue
                        Build a bounded yes/no review queue from linked-
                        cluster artifacts

options:
  -h, --help            show this help message and exit
```

#### `jmail audit blocking-stats`

```text
usage: jmail audit blocking-stats [-h] [--file FILE] [--db DB] [--out OUT]

options:
  -h, --help   show this help message and exit
  --file FILE  Path to the parquet corpus
  --db DB      Optional DuckDB database path for cached repeated queries
  --out OUT
```

#### `jmail audit cluster-review-queue`

```text
usage: jmail audit cluster-review-queue [-h] [--file FILE] [--db DB]
                                        [--cluster-output-dir CLUSTER_OUTPUT_DIR]
                                        --out OUT [--limit LIMIT]
                                        [--min-cluster-size MIN_CLUSTER_SIZE]
                                        [--members-per-cluster MEMBERS_PER_CLUSTER]
                                        [--search-text SEARCH_TEXT]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --cluster-output-dir CLUSTER_OUTPUT_DIR
                        Directory containing cluster assignment artifacts and
                        optional largest-cluster summaries
  --out OUT             Output CSV path for reviewer labels
  --limit LIMIT         Maximum clusters to emit
  --min-cluster-size MIN_CLUSTER_SIZE
                        Minimum linked-cluster size to review
  --members-per-cluster MEMBERS_PER_CLUSTER
                        Maximum member previews per cluster row
  --search-text SEARCH_TEXT
                        Optional cluster/doc/subject/sender text filter
```

#### `jmail audit entity-emails`

```text
usage: jmail audit entity-emails [-h] [--entity-tables ENTITY_TABLES]
                                 [--out OUT] [--rows-out ROWS_OUT]
                                 [--suspicious-email-terms SUSPICIOUS_EMAIL_TERMS]
                                 [--placeholder-domain PLACEHOLDER_DOMAIN]
                                 [--suspicious-email SUSPICIOUS_EMAIL]

options:
  -h, --help            show this help message and exit
  --entity-tables ENTITY_TABLES
                        Directory containing entity map artifacts
  --out OUT             Optional JSON output path
  --rows-out ROWS_OUT   Optional CSV output path for flagged email rows
  --suspicious-email-terms SUSPICIOUS_EMAIL_TERMS
                        JSONL of analyst-flagged suspicious email terms;
                        defaults to review/overrides for repo maps
  --placeholder-domain PLACEHOLDER_DOMAIN
                        Placeholder domain to flag; may be repeated
  --suspicious-email SUSPICIOUS_EMAIL
                        Additional suspicious email to flag for this run; may
                        be repeated
```

#### `jmail audit nested-messages`

```text
usage: jmail audit nested-messages [-h] [--file FILE] [--db DB] [--out OUT]
                                   [--jsonl JSONL]
                                   [--examples-out EXAMPLES_OUT]
                                   [--examples-per-bucket EXAMPLES_PER_BUCKET]
                                   [--examples-per-source EXAMPLES_PER_SOURCE]
                                   [--cluster-map CLUSTER_MAP]
                                   [--cluster-max-docs CLUSTER_MAX_DOCS]
                                   [--batch-size BATCH_SIZE]
                                   [--min-severity {low,medium,high}]
                                   [--include-low] [--limit LIMIT]
                                   [--limit-per-source LIMIT_PER_SOURCE]
                                   [--source-key SOURCE_KEY] [--doc-id DOC_ID]
                                   [--snippet-lines SNIPPET_LINES]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --out OUT             CSV output path
  --jsonl JSONL         Optional JSONL output path
  --examples-out EXAMPLES_OUT
                        Optional Markdown sanity examples output path
  --examples-per-bucket EXAMPLES_PER_BUCKET
                        Number of examples to keep for each sanity bucket
  --examples-per-source EXAMPLES_PER_SOURCE
                        Number of examples to keep per source family within
                        each sanity bucket
  --cluster-map CLUSTER_MAP
                        Optional linked_document_clusters runtime map for
                        same-cluster split evidence
  --cluster-max-docs CLUSTER_MAX_DOCS
                        Maximum linked documents to compare per source
                        document; use a negative value to disable the cap
  --batch-size BATCH_SIZE
                        Number of documents to fetch per batch
  --min-severity {low,medium,high}
  --include-low         Include low-severity candidates regardless of --min-
                        severity
  --limit LIMIT         Optional cap on documents scanned
  --limit-per-source LIMIT_PER_SOURCE
                        Optional cap per provenance source key; avoids sorted-
                        doc samples dominated by one source
  --source-key SOURCE_KEY
                        Limit scan to a provenance source key; may be repeated
  --doc-id DOC_ID       Specific doc_id to scan; may be repeated
  --snippet-lines SNIPPET_LINES
                        Lines of context before/after each candidate
```

#### `jmail audit source-summary`

```text
usage: jmail audit source-summary [-h] [--file FILE] [--db DB] [--out OUT]
                                  [--samples-out SAMPLES_OUT]
                                  [--sample-size SAMPLE_SIZE]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --out OUT             Optional JSON output path
  --samples-out SAMPLES_OUT
                        Optional CSV output path for review sample rows
  --sample-size SAMPLE_SIZE
                        Maximum docs per source and sample kind
```

#### `jmail audit split-review-queue`

```text
usage: jmail audit split-review-queue [-h] --audit-csv AUDIT_CSV --out OUT
                                      [--limit LIMIT]
                                      [--per-bucket PER_BUCKET]
                                      [--min-severity {low,medium,high}]

options:
  -h, --help            show this help message and exit
  --audit-csv AUDIT_CSV
                        CSV produced by jmail audit nested-messages
  --out OUT             Output CSV path for reviewer labels
  --limit LIMIT         Maximum review rows to emit
  --per-bucket PER_BUCKET
                        Maximum rows per source/severity/review-bucket stratum
  --min-severity {low,medium,high}
```

### `jmail build`

```text
usage: jmail build [-h]
                   {participant-entities,resolve-participant-entities,participant-review-queues,linked-document-clusters,maps}
                   ...

positional arguments:
  {participant-entities,resolve-participant-entities,participant-review-queues,linked-document-clusters,maps}
    participant-entities
                        Build participant entity tables from a parquet corpus
    resolve-participant-entities
                        Resolve existing participant entity tables with
                        analyst overrides
    participant-review-queues
                        Generate anchor/review queue artifacts from existing
                        participant entity tables
    linked-document-clusters
                        Build linked-cluster artifacts and
                        linked_document_clusters runtime map from a parquet
                        corpus
    maps                Build the default runtime entity tables and linked-
                        document cluster map

options:
  -h, --help            show this help message and exit
```

#### `jmail build linked-document-clusters`

```text
usage: jmail build linked-document-clusters [-h] [--file FILE] [--db DB]
                                            [--mapping-table MAPPING_TABLE]
                                            [--policy {global_dedupe,global_dedupe_with_attach,scoped_thread}]
                                            [--batch-size BATCH_SIZE]
                                            [--limit-docs LIMIT_DOCS]
                                            [--min-safe-alias-occurrences MIN_SAFE_ALIAS_OCCURRENCES]
                                            [--prepartition-only]
                                            [--max-partitions MAX_PARTITIONS]
                                            [--min-partition-size MIN_PARTITION_SIZE]
                                            [--no-evidence-export]
                                            [--no-candidate-count]
                                            [--skip-sanitation-rows]
                                            [--fetch-all-singleton-prepartitions]
                                            [--skip-risky-singleton-fetches]
                                            [--force-singleton-primary-subject FORCE_SINGLETON_PRIMARY_SUBJECT]
                                            [--cache-dir CACHE_DIR]
                                            [--cache-mode {off,read,write,read-write}]
                                            [--workers WORKERS]
                                            [--outdir OUTDIR] [--out OUT]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --mapping-table MAPPING_TABLE
                        Optional entity-group mapping table for safe alias
                        loading
  --policy {global_dedupe,global_dedupe_with_attach,scoped_thread}
                        Cluster policy
  --batch-size BATCH_SIZE
                        Maximum number of documents to fetch per streamed
                        batch
  --limit-docs LIMIT_DOCS
                        Optional cap on distinct doc_ids for smoke tests
  --min-safe-alias-occurrences MIN_SAFE_ALIAS_OCCURRENCES
                        Minimum aggregated support for safe aliases
  --prepartition-only   Only compute prepartition artifacts; do not
                        fetch/cluster documents
  --max-partitions MAX_PARTITIONS
                        Process only the largest N partitions
  --min-partition-size MIN_PARTITION_SIZE
                        Process only partitions with size >= N
  --no-evidence-export  Skip related evidence artifacts for speed
  --no-candidate-count  Deprecated no-op; candidate pairs are counted during
                        membership comparison
  --skip-sanitation-rows
                        Do not emit sanitation decision artifacts
  --fetch-all-singleton-prepartitions
                        Fetch/sanitize every singleton prepartition
  --skip-risky-singleton-fetches
                        Direct-finalize risky singleton prepartitions without
                        fetch
  --force-singleton-primary-subject FORCE_SINGLETON_PRIMARY_SUBJECT
                        Normalized primary subject(s) to emit as singleton
                        clusters without fetch. May be repeated.
  --cache-dir CACHE_DIR
                        Optional cluster runtime cache directory; defaults to
                        state/cluster_cache when cache mode is enabled
  --cache-mode {off,read,write,read-write}
                        Cluster runtime cache mode
  --workers WORKERS     Number of deterministic cluster runtime workers
  --outdir OUTDIR       Optional directory for audit artifacts; defaults to
                        the linked runtime-map parent
  --out OUT             linked_document_clusters runtime-map output path or
                        directory
```

#### `jmail build maps`

```text
usage: jmail build maps [-h] [--file FILE]
                        [--cluster-batch-size CLUSTER_BATCH_SIZE]
                        [--maps-dir MAPS_DIR] [--prefix PREFIX]
                        [--overrides-dir OVERRIDES_DIR]
                        [--linked-document-clusters LINKED_DOCUMENT_CLUSTERS]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --cluster-batch-size CLUSTER_BATCH_SIZE
  --maps-dir MAPS_DIR
  --prefix PREFIX
  --overrides-dir OVERRIDES_DIR
                        Optional overrides directory; defaults to
                        review/overrides for repo maps, then
                        MAPS_DIR/overrides
  --linked-document-clusters LINKED_DOCUMENT_CLUSTERS
```

#### `jmail build participant-entities`

```text
usage: jmail build participant-entities [-h] [--file FILE] [--outdir OUTDIR]
                                        [--prefix PREFIX]
                                        [--overrides-dir OVERRIDES_DIR]
                                        [--review-queues]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --outdir OUTDIR       Output directory for participant entity artifacts
  --prefix PREFIX       Filename prefix for mapping/review/summary artifacts
  --overrides-dir OVERRIDES_DIR
                        Optional overrides directory; when provided, also emit
                        resolved entity tables
  --review-queues       Also emit anchor/review queue artifacts from the
                        generated tables
```

#### `jmail build participant-review-queues`

```text
usage: jmail build participant-review-queues [-h] [--tables-dir TABLES_DIR]
                                             [--outdir OUTDIR]
                                             [--prefix PREFIX]

options:
  -h, --help            show this help message and exit
  --tables-dir TABLES_DIR
                        Directory containing baseline entity-group artifacts
  --outdir OUTDIR       Output directory for review queue artifacts
  --prefix PREFIX       Filename prefix for mapping/review/summary artifacts
```

#### `jmail build resolve-participant-entities`

```text
usage: jmail build resolve-participant-entities [-h] [--tables-dir TABLES_DIR]
                                                [--outdir OUTDIR]
                                                [--prefix PREFIX]
                                                [--overrides-dir OVERRIDES_DIR]

options:
  -h, --help            show this help message and exit
  --tables-dir TABLES_DIR
                        Directory containing baseline entity-group artifacts
  --outdir OUTDIR       Output directory for resolved entity artifacts
  --prefix PREFIX       Filename prefix for mapping/review/summary artifacts
  --overrides-dir OVERRIDES_DIR
                        Directory containing reviewed participant override
                        JSONL
```

### `jmail contacts`

```text
usage: jmail contacts [-h] {resolve} ...

positional arguments:
  {resolve}
    resolve   Resolve contact queries through participant entity tables

options:
  -h, --help  show this help message and exit
```

#### `jmail contacts resolve`

```text
usage: jmail contacts resolve [-h] [--entity-tables ENTITY_TABLES]
                              [--file FILE] [--build-missing-maps] --contact
                              CONTACT [CONTACT ...]

options:
  -h, --help            show this help message and exit
  --entity-tables ENTITY_TABLES
                        Directory containing participant entity tables
                        (resolved preferred, baseline allowed)
  --file FILE           Path to the parquet corpus, used for bootstrap
  --build-missing-maps  Build missing participant entity tables automatically
  --contact CONTACT [CONTACT ...]
```

### `jmail document`

```text
usage: jmail document [-h] [--file FILE] [--db DB] [--no-document-metadata]
                      [--no-message-metadata]
                      doc_id

positional arguments:
  doc_id                Document id to render

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --no-document-metadata
  --no-message-metadata
```

### `jmail parity`

```text
usage: jmail parity [-h] {overrides,maps,search} ...

positional arguments:
  {overrides,maps,search}
    overrides           Verify that baseline entity tables plus overrides
                        reproduce resolved entity tables
    maps                Rebuild runtime maps from parquet and compare them to
                        reference artifacts
    search              Compare representative search outputs against a
                        reference snapshot

options:
  -h, --help            show this help message and exit
```

#### `jmail parity maps`

```text
usage: jmail parity maps [-h] [--file FILE] [--entity-tables ENTITY_TABLES]
                         [--overrides-dir OVERRIDES_DIR]
                         [--linked-document-clusters LINKED_DOCUMENT_CLUSTERS]
                         [--out OUT] [--fail-on-diff]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --entity-tables ENTITY_TABLES
                        Directory containing reference participant entity
                        tables
  --overrides-dir OVERRIDES_DIR
                        Override directory; defaults to review/overrides when
                        present, then ENTITY_TABLES/overrides
  --linked-document-clusters LINKED_DOCUMENT_CLUSTERS
                        Reference linked_document_clusters runtime map
  --out OUT             Optional JSON output path
  --fail-on-diff        Exit nonzero when rebuilt runtime maps differ
```

#### `jmail parity overrides`

```text
usage: jmail parity overrides [-h] [--tables-dir TABLES_DIR]
                              [--overrides-dir OVERRIDES_DIR]
                              [--reference-dir REFERENCE_DIR]
                              [--prefix PREFIX] [--sample-limit SAMPLE_LIMIT]
                              [--out OUT] [--fail-on-diff]

options:
  -h, --help            show this help message and exit
  --tables-dir TABLES_DIR
                        Directory containing baseline and resolved entity
                        tables
  --overrides-dir OVERRIDES_DIR
                        Directory containing reviewed participant override
                        JSONL
  --reference-dir REFERENCE_DIR
                        Directory containing reference resolved entity tables;
                        defaults to --tables-dir
  --prefix PREFIX
  --sample-limit SAMPLE_LIMIT
                        Maximum sample values in diagnostic arrays
  --out OUT             Optional JSON output path
  --fail-on-diff        Exit nonzero when referenced entity tables differ
```

#### `jmail parity search`

```text
usage: jmail parity search [-h] [--file FILE] [--db DB]
                           [--entity-tables ENTITY_TABLES]
                           [--linked-document-clusters LINKED_DOCUMENT_CLUSTERS]
                           [--reference REFERENCE] [--out OUT]
                           [--write-reference] [--fail-on-diff]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the search parity parquet fixture
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --entity-tables ENTITY_TABLES
                        Directory containing participant entity tables for
                        search parity
  --linked-document-clusters LINKED_DOCUMENT_CLUSTERS
                        Path to linked_document_clusters runtime map for
                        search parity
  --reference REFERENCE
                        Search parity JSON reference snapshot
  --out OUT             Optional JSON report output path
  --write-reference     Write a new search parity reference snapshot
  --fail-on-diff        Exit nonzero when search output differs from the
                        reference
```

### `jmail review`

```text
usage: jmail review [-h] {build-queue,serve,decide,summary} ...

positional arguments:
  {build-queue,serve,decide,summary}
    build-queue         Build a mixed JSONL review queue from split and
                        duplicate-cluster evidence
    serve               Serve local browser UIs for review workflows
    decide              Append one review decision without opening the browser
                        UI
    summary             Summarize queue and reviewed decision coverage

options:
  -h, --help            show this help message and exit
```

#### `jmail review build-queue`

```text
usage: jmail review build-queue [-h] [--file FILE] [--db DB] --out OUT
                                [--preview-tsv PREVIEW_TSV]
                                [--source-pdf-map SOURCE_PDF_MAP]
                                [--limit LIMIT] [--skip-split]
                                [--skip-clusters] [--source-key SOURCE_KEY]
                                [--cluster-output-dir CLUSTER_OUTPUT_DIR]
                                [--cluster-map CLUSTER_MAP]
                                [--split-limit SPLIT_LIMIT]
                                [--split-per-bucket SPLIT_PER_BUCKET]
                                [--split-min-severity {low,medium,high}]
                                [--split-scan-limit-docs SPLIT_SCAN_LIMIT_DOCS]
                                [--split-scan-limit-per-source SPLIT_SCAN_LIMIT_PER_SOURCE]
                                [--cluster-limit CLUSTER_LIMIT]
                                [--cluster-min-size CLUSTER_MIN_SIZE]
                                [--cluster-members-per-case CLUSTER_MEMBERS_PER_CASE]
                                [--cluster-search-text CLUSTER_SEARCH_TEXT]
                                [--batch-size BATCH_SIZE]
                                [--max-body-chars MAX_BODY_CHARS]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --out OUT             Output JSONL review queue
  --preview-tsv PREVIEW_TSV
                        Optional small TSV index for quick scanning
  --source-pdf-map SOURCE_PDF_MAP
                        Reviewed DOJ source-PDF map used to add source links
                        when available
  --limit LIMIT         Optional total review cases after source/task
                        stratification
  --skip-split          Do not include split-boundary candidates
  --skip-clusters       Do not include probable duplicate-cluster candidates
  --source-key SOURCE_KEY
                        Limit split scan to a provenance source key; may be
                        repeated
  --cluster-output-dir CLUSTER_OUTPUT_DIR
                        Directory containing cluster assignment artifacts
  --cluster-map CLUSTER_MAP
                        linked_document_clusters map for split evidence
  --split-limit SPLIT_LIMIT
                        Optional maximum split cases before final
                        stratification
  --split-per-bucket SPLIT_PER_BUCKET
                        Optional maximum split rows per source/severity/bucket
                        stratum
  --split-min-severity {low,medium,high}
  --split-scan-limit-docs SPLIT_SCAN_LIMIT_DOCS
                        Optional cap on total docs scanned for split evidence
  --split-scan-limit-per-source SPLIT_SCAN_LIMIT_PER_SOURCE
                        Optional cap per provenance source for split scanning;
                        use a negative value to scan all
  --cluster-limit CLUSTER_LIMIT
                        Optional maximum cluster cases before final
                        stratification
  --cluster-min-size CLUSTER_MIN_SIZE
                        Minimum linked-cluster size to review
  --cluster-members-per-case CLUSTER_MEMBERS_PER_CASE
                        Maximum cluster members shown in each case
  --cluster-search-text CLUSTER_SEARCH_TEXT
                        Optional cluster/doc/subject/sender filter
  --batch-size BATCH_SIZE
                        Document fetch batch size for split scanning
  --max-body-chars MAX_BODY_CHARS
                        Maximum parquet body preview chars per message
```

#### `jmail review decide`

```text
usage: jmail review decide [-h] --queue QUEUE [--decisions DECISIONS]
                           --case-id CASE_ID --decision DECISION
                           [--selected-proposal-id SELECTED_PROPOSAL_ID]
                           [--reviewer REVIEWER] [--note NOTE]
                           [--documents-are-identical-email-sets]
                           [--recommend-reocr]

options:
  -h, --help            show this help message and exit
  --queue QUEUE         JSONL queue produced by jmail review build-queue
  --decisions DECISIONS
                        Append-only JSONL decision path
  --case-id CASE_ID
  --decision DECISION
  --selected-proposal-id SELECTED_PROPOSAL_ID
  --reviewer REVIEWER
  --note NOTE
  --documents-are-identical-email-sets
                        For duplicate-cluster cases, mark that every document
                        contains the same email set
  --recommend-reocr
```

#### `jmail review serve`

```text
usage: jmail review serve [-h] {documents,entities} ...

positional arguments:
  {documents,entities}
    documents           Serve the document split/cluster review UI
    entities            Serve a read-only placeholder UI for participant
                        entity review

options:
  -h, --help            show this help message and exit
```

##### `jmail review serve documents`

```text
usage: jmail review serve documents [-h] --queue QUEUE [--decisions DECISIONS]
                                    [--host HOST] [--port PORT]

options:
  -h, --help            show this help message and exit
  --queue QUEUE         JSONL queue produced by jmail review build-queue
  --decisions DECISIONS
                        Append-only JSONL decision path
  --host HOST
  --port PORT
```

##### `jmail review serve entities`

```text
usage: jmail review serve entities [-h] [--maps-dir MAPS_DIR]
                                   [--overrides-dir OVERRIDES_DIR]
                                   [--host HOST] [--port PORT]

options:
  -h, --help            show this help message and exit
  --maps-dir MAPS_DIR   Directory containing generated entity map queues
  --overrides-dir OVERRIDES_DIR
                        Directory containing reviewed entity overrides
  --host HOST
  --port PORT
```

#### `jmail review summary`

```text
usage: jmail review summary [-h] --queue QUEUE [--decisions DECISIONS]

options:
  -h, --help            show this help message and exit
  --queue QUEUE         JSONL queue produced by jmail review build-queue
  --decisions DECISIONS
                        Append-only JSONL decision path
```

### `jmail schema`

```text
usage: jmail schema [-h] [--file FILE]

options:
  -h, --help   show this help message and exit
  --file FILE  Path to the parquet corpus
```

### `jmail search`

```text
usage: jmail search [-h] [--file FILE] [--db DB]
                    [--entity-tables ENTITY_TABLES]
                    [--linked-document-clusters LINKED_DOCUMENT_CLUSTERS]
                    [--max-contact-terms-per-match MAX_CONTACT_TERMS_PER_MATCH]
                    [--start START] [--end END] [--any [ANY_TERMS ...]]
                    [--all [ALL_TERMS ...]] [--contact [CONTACT ...]]
                    [--participant [PARTICIPANT ...]]
                    [--search-in [SEARCH_IN ...]] [--case-sensitive]
                    [--limit LIMIT] [--order {asc,desc}]
                    [--include-columns [INCLUDE_COLUMNS ...]]
                    [--export-csv EXPORT_CSV] [--dump DUMP]
                    [--include-linked-clusters] [--no-document-metadata]
                    [--no-message-metadata]

options:
  -h, --help            show this help message and exit
  --file FILE           Path to the parquet corpus
  --db DB               Optional DuckDB database path for cached repeated
                        queries
  --entity-tables ENTITY_TABLES
                        Directory containing participant entity tables
                        (resolved preferred, baseline allowed)
  --linked-document-clusters LINKED_DOCUMENT_CLUSTERS
                        Path to linked_document_clusters runtime map
  --max-contact-terms-per-match MAX_CONTACT_TERMS_PER_MATCH
                        Cap the number of alias terms expanded per matched
                        contact scope
  --start START         Inclusive start datetime/date
  --end END             Exclusive end datetime/date
  --any [ANY_TERMS ...]
                        Match if any term occurs
  --all [ALL_TERMS ...]
                        Match only if all terms occur
  --contact [CONTACT ...]
                        Resolve contact/person names through participant
                        entity tables and match exact normalized participant
                        values
  --participant [PARTICIPANT ...]
                        Match exact normalized participant values parsed from
                        sender / to / cc / bcc
  --search-in [SEARCH_IN ...]
                        Fields to search: all, subject, sender, to, cc, bcc,
                        participants, body
  --case-sensitive      Use case-sensitive text matching
  --limit LIMIT         Maximum rows to return
  --order {asc,desc}    Sort by parsed sent time
  --include-columns [INCLUDE_COLUMNS ...]
                        Additional columns to include in row output/export
  --export-csv EXPORT_CSV
                        Write row matches to a CSV file
  --dump DUMP           Write matching documents to a single text file
  --include-linked-clusters
                        When dumping, include full bodies of all linked
                        documents in the linked cluster
  --no-document-metadata
  --no-message-metadata
```

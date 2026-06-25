# Participant/entity resolution

Participant/entity resolution answers a practical question: which raw `sender`, `to`, `cc`, and `bcc` strings should be treated as the same person, mailbox, or contact group?

The corpus has OCR artifacts, redactions, display-name variance, mailbox-only rows, reconstructed text, and occasional polluted aliases. The entity tables give search a stable contact layer without rewriting the source corpus.

Entity-map email addresses are not all equally trustworthy. A mailbox domain recovered from OCR, markdown, or LLM-assisted reconstruction should be treated as unverified unless the exact domain string is visible in the source material or approved by an explicit override. Placeholder domains such as `example.com` are audit signals, not source-backed mailbox evidence. See [`../issues/hallucinated_addresses.md`](../issues/hallucinated_addresses.md).

## Table families

### Baseline tables

The automatic build writes canonical JSONL files from the parquet corpus:

```text
maps/entity_group_mapping.jsonl
maps/entity_group_summary.jsonl
maps/entity_group_review_candidates.jsonl
maps/canonical_email_registry.jsonl
```

Their job is to group normalized raw-contact variants and summarize likely canonical anchors.

### Human labels and override inputs

Analyst-edited labels live in `review/overrides/`. They were created from manual data labeling, user notes, and source-review of specific known failures. They are meant to improve search and make rebuilds reproducible while the archive is still being validated.

Resolution inputs:

```text
review/overrides/entity_names.jsonl
review/overrides/entity_group_links.jsonl
```

Audit/review inputs:

```text
review/overrides/suspicious_email_terms.jsonl
```

The override loaders use a last-row-wins rule for repeated keys. This lets analysts append corrections without immediately rewriting old rows. `suspicious_email_terms.jsonl` uses the same append-friendly approach for audit flags: a later `clear_flag` row can clear an earlier suspicious email flag.

Current limits:

- These files are partial labels, not complete ground truth for the corpus.
- An override can make contact search better without proving the source text is clean.
- Suspicious email terms are review flags; they do not by themselves remove terms from runtime search.
- More labeling, source validation, and possibly re-OCR/body repair are still needed for cases where OCR or reconstruction invented domains, merged separate messages, or polluted body text.

### Resolved runtime tables

Applying the overrides produces the runtime tables:

```text
maps/entity_group_resolved_mapping.jsonl
maps/entity_group_resolved_summary.jsonl
```

Search and contact resolution prefer these resolved tables when present.

Runtime contact search currently expands from canonical, resolved, observed, and raw-contact email terms in these tables. That is useful for browsing, but it also means polluted entity-map emails can affect search until a source-verification status is added. Use `jmail audit entity-emails` to find placeholder and suspicious email terms before changing expansion policy.

### Review queues

Review queue files are workflow aids:

```text
maps/entity_group_anchor_queue.jsonl
maps/entity_group_review_queue.jsonl
```

They are useful for analyst review and audit work. They are not required for ordinary runtime search.

## Search behavior

`--contact` resolves a query through participant/entity tables, then expands it into exact normalized participant terms.

`--participant` matches exact normalized participant values parsed from `sender`, `to`, `cc`, and `bcc`.

Typical examples:

```bash
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak"
uv run jmail search --file .workspace/data/emails.parquet --participant "Lesley Groff"
uv run jmail search --file .workspace/data/emails.parquet --contact "Ehud Barak" --participant "Lesley Groff"
```

Contact resolution without running a search:

```bash
uv run jmail contacts resolve --entity-tables maps --contact "Ehud Barak"
```

## Build commands

Build baseline participant tables:

```bash
uv run jmail build participant-entities --file .workspace/data/emails.parquet
```

Build baseline tables and resolved tables in one pass:

```bash
uv run jmail build participant-entities --file .workspace/data/emails.parquet --overrides-dir review/overrides
```

Apply overrides to existing baseline tables:

```bash
uv run jmail build resolve-participant-entities --tables-dir maps --overrides-dir review/overrides
```

Build review queues from existing baseline tables:

```bash
uv run jmail build participant-review-queues --tables-dir maps
```

## Parity check

The override parity check verifies that the override files reproduce the checked-in resolved runtime tables:

```bash
uv run jmail parity overrides \
  --tables-dir maps \
  --overrides-dir review/overrides \
  --out parity_overrides.json \
  --fail-on-diff
```

This check does not require the full parquet corpus.

`suspicious_email_terms.jsonl` is not part of this parity check because it does not build resolved participant maps. It is consumed by the entity-email audit:

```bash
uv run jmail audit entity-emails \
  --entity-tables maps \
  --rows-out .workspace/reports/entity_email_audit_rows.csv
```

The audit always checks placeholder domains. For repo-default `maps`, it loads `review/overrides/suspicious_email_terms.jsonl` when present and reports `suspicious_email_terms_exists` in JSON output. Use `--suspicious-email-terms` to point at a different JSONL review list; explicit paths are validated and a missing file is an error.

## Implementation map

| Module | Role |
|---|---|
| `jmail_utils/repair/entities/group/` | Builds baseline entity groups and reviewer queues from corpus participants. |
| `jmail_utils/repair/entities/resolution/` | Applies override inputs, writes resolved tables, and exports safe alias maps. |
| `jmail_utils/search/contacts/` | Loads entity tables and expands contact search terms. |
| `jmail_utils/normalize/contacts.py` | Contact-string parsing, alias repair defaults, and normalization helpers. |
| `jmail_utils/corpus/participants.py` | Corpus participant extraction helpers. |

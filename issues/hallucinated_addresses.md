# hallucinated_addresses

Status: open / confirmed in checked-in entity maps; diagnostic audit and review-list hook added.

LLM-assisted extraction and cleanup can hallucinate mailbox domains when the source document redacts the domain but leaves the local part / name visible.

## Recurring pattern

A common weak pattern is the model filling in redacted domains with `@example.com` when it sees a visible name or local-part prefix but the actual domain is missing from the source.

## More serious failure mode

There are also cases where the model invents **specific real domains** that do not appear in the source document at all, and those invented addresses then end up in the text content stored in the Jmail DB.

## Example to review

- Ground-truth PDF: <https://www.justice.gov/epstein/files/DataSet%2011/EFTA02333083.pdf>
- Jmail thread page with hallucinated domains in stored text: <https://jmail.world/thread/EFTA02333083>

Hallucinated addresses called out for this example:

- `Doug.band@nokia.com`
- `Doug.Band@state.gov`
- `Ghislaine.Maxwell@state.gov`

## Current repo evidence

The checked-in runtime entity outputs currently contain some of this contamination:

- `maps/entity_group_resolved_mapping.jsonl` contains `Ghislaine Maxwell <Ghislaine.Maxwell@state.gov>`.
- `maps/entity_group_resolved_mapping.jsonl` contains `Doug Band <Doug.Band@state.gov>`.
- `maps/entity_group_resolved_mapping.jsonl` contains `ghislaine.maxwell@example.com`.
- A quick scan found placeholder-domain addresses in `maps/entity_group_resolved_mapping.jsonl`, `maps/entity_group_resolved_summary.jsonl`, and `maps/canonical_email_registry.jsonl`.

`jmail_utils/search/contacts/scopes.py` currently loads canonical, resolved, observed, and raw-contact email terms into runtime contact search scopes without a source-verification layer. That means a plausible reconstructed address can become a search expansion term even when the source PDF only showed a redacted domain.

`jmail audit entity-emails` now reports placeholder-domain and suspicious email terms across the checked-in entity maps, `canonical_email_registry.jsonl`, and runtime contact search scopes. For repo-default maps, it looks for the reviewed list at `review/overrides/suspicious_email_terms.jsonl`; active rows are loaded with last-row-wins semantics. When no review list is available, the audit still runs and reports `suspicious_email_terms_exists=false` instead of silently pretending a review list was loaded. When a caller supplies `--suspicious-email-terms`, that explicit JSONL path is validated and a missing file is an error.

This remains diagnostic only. It does not remove terms, update resolved maps, or decide whether an address is source-verified.

A local run on June 7, 2026 against `maps/` reported:

- 17,825 flagged row occurrences across 428 distinct emails.
- 17,752 placeholder-domain row occurrences, all under `example.com`.
- 73 suspicious-address row occurrences: 5 for `doug.band@nokia.com`, 5 for `doug.band@state.gov`, and 63 for `ghislaine.maxwell@state.gov`.
- Surface counts: 14,844 in `mapping`, 2,083 in runtime `search_scope`, 470 in `summary`, and 428 in `canonical_email_registry`.

## Why this matters

- It pollutes search results.
- It can create false entity links.
- It can distort alias tables if downstream code treats stored text as evidence.
- It is especially dangerous because the hallucinated value can look more structured and more plausible than the redacted source.

## Suggested guardrail

Any mailbox recovered from OCR / markdown / LLM reconstruction should be classed as **unverified** unless the exact domain string appears in the ground-truth source or in another independently verified record.

## How to address

- Treat recovered mailbox domains as unverified unless the exact domain appears in the ground-truth source or in another independently verified record.
- Keep source text, OCR text, and reconstructed/LLM-assisted text distinguishable in metadata.
- Do not feed unverified reconstructed addresses into participant/entity maps as if they were source-observed addresses.
- Add regression examples for any corrected hallucinated-domain cases.

Near-term guardrail:

- Maintain issue-listed suspicious addresses in `review/overrides/suspicious_email_terms.jsonl` while this review list is useful, then use `jmail audit entity-emails` to produce bounded source-verification batches for placeholder domains (`example.com`, `example.org`, `example.net`, `example.invalid`) and flagged suspicious addresses in mapping, summary, registry, and runtime search-scope expansion.
- Add an explicit email-verification status before changing runtime contact expansion. Do not silently drop terms from search until the verifier can explain whether the address was source-observed, override-approved, reconstructed-only, or rejected.

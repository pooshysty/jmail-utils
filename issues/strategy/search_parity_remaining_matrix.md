# Search benchmark remaining matrix

Status: open / benchmark curation needed; deterministic tie-breaking implemented.

This started as an old-vs-current parity task after a difficult refactor. That framing is no longer quite right: search parity should now be treated as a fast benchmark/drift snapshot, not as a requirement to preserve every historical outcome.

## Current coverage

- `tests/test_search_parity.py` freezes a small fixture-backed search benchmark covering raw content search, bounded all-term search, participant search, alias-aware contact search, and linked-cluster-expanded dump output.
- `tests/test_search_ordering.py` pins tied-timestamp ordering.
- `jmail_utils/corpus/search_rows.py` now orders by date usability, normalized timestamp, `doc_id`, `message_index`, and row `id`.
- `docs/parity.md` documents the search ordering contract and the current unbounded broken-date behavior.

## Why this matters

Search is user-facing. Map and cluster outputs can be reproducible while search still drifts because of ordering, date parsing, tie-breaking, participant matching, snippet generation, or dump expansion behavior.

## Remaining work

- Expand the fixture only when there is a concrete user-facing search behavior to protect.
- Add source-backed examples for damaged-date behavior if unbounded broken-date inclusion is revisited.
- Keep linked-cluster dump coverage focused on representative cases; do not rebuild a sprawling dashboard around this.
- When search behavior intentionally improves, update the reference snapshot with a short reason in the relevant PR/commit notes rather than treating the mismatch as a parity failure.

## Success criteria

- Representative raw, bounded, participant, alias-aware, and dump queries remain covered by the fixture benchmark.
- Result order stays deterministic across runs.
- Any intentional search behavior change is documented as benchmark drift, not silently absorbed.
- Linked-cluster expansion remains tested through dump output, because linked expansion is only meaningful for rendered/dumped documents.

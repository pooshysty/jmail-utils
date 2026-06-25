# Search/Repair Refactor Brief

Status: implemented boundary note. Keep this as an invariant and cleanup reference, not as an active migration plan.

The repo has two product surfaces:

- runtime search;
- offline repair.

The current package layout should keep that boundary visible in code without changing output file shapes.

## Rules

- No compatibility shims are required.
- CLI command names and output file formats should stay stable.
- Runtime search may consume repair-produced artifacts by file contract.
- Runtime search should not import repair internals.
- Repair may import shared primitives and runtime artifact readers only when it is validating or emitting the same file contract.

## Boundaries

```text
jmail_utils.search
  Runtime search behavior:
  - SearchQuery / SearchResult
  - parquet row search
  - contact/participant search expansion
  - document rendering and dumps
  - linked-cluster runtime-map expansion for dumps

jmail_utils.repair
  Offline corpus repair and audit behavior:
  - participant/entity table building
  - overrides and review queues
  - linked-document clustering
  - sanitation, dedupe, recovery
  - audits

shared top-level packages
  Boring primitives used by both:
  - core/
  - corpus/
  - normalize/
```

The priority is to remove misleading runtime/repair mixing around search while keeping shared primitives boring and top-level.

## Completed Moves

- `alias/tables*.py` runtime contact lookup moved to `search/contacts/`.
- `corpus/store.py` was removed; corpus access now uses focused `connection`, `search_rows`, `documents`, and `summaries` modules.
- `search/corpus_access.py` was renamed to `search/query.py`.
- `cluster/linked.py` runtime linked-cluster lookup moved to `search/clusters.py`.
- `models/search.py` moved to `search/models.py`.
- repair-only cluster models moved to `repair/cluster/models.py`.
- shared email/message dataclasses moved to `core/models.py`; `models/` was removed.
- `render/` search/document rendering moved to `search/rendering/`.
- `config/defaults.py` was removed; contact alias repair defaults now live next to contact normalization.
- `core/artifacts.py` owns artifact path constants and CSV artifact helpers.
- repair-only disjoint sets moved to `repair/utils/disjoint_set.py`.
- repair-side `alias/`, `cluster/`, `audit/`, and `build/` moved under `repair/`.
- old import paths were removed instead of shimmed.

## Guardrails

Fast parity:

```bash
uv run pytest tests/test_search_parity.py
uv run jmail parity search --fail-on-diff
```

Full sanity:

```bash
uv run pytest
```

The search parity fixture is intentionally small. It checks representative raw search, bounded search, participant matching, contact expansion, and linked dump output. It is not a full-corpus proof.

## Definition of Done

- Search-facing code has a clear home under `jmail_utils.search`.
- Repair-facing build/audit/dedupe/cluster code no longer looks like part of runtime search.
- CLI behavior remains stable.
- Runtime artifact file shapes remain stable.
- `uv run pytest` passes.
- `uv run jmail parity search --fail-on-diff` passes.

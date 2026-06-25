# Development

## Setup

```bash
uv venv
source .venv/bin/activate
uv pip install -e '.[dev]'
uv run pytest
```

Run a focused test:

```bash
uv run pytest tests/test_query_contacts.py
```

Run the CLI from the working tree:

```bash
uv run jmail --help
python -m jmail_utils.cli --help
```

## Import style

Import from concrete implementation modules rather than package roots. Package `__init__.py` files are intentionally kept as package markers.

Examples:

```python
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.search.models import SearchQuery
from jmail_utils.normalize.subject import normalize_subject
from jmail_utils.repair.cluster.heuristics.engine import compare_messages
```

Avoid adding compatibility re-exports to package roots unless there is a concrete external API need.
The old compatibility-shaped module `jmail_utils.repair.cluster.importers` is intentionally absent: linked-cluster assignment flattening belongs in `jmail_utils.repair.cluster.assignments`, and full map comparison belongs in `jmail_utils.parity.maps`.

Helpers that are intentionally exercised by tests or shared across modules should use public names in their concrete modules. Recent examples are `prepare_document`, `prepare_message`, `extract_strong_identifiers`, `normalize_body_with_quote_markers`, and template-family helpers. Keep underscored functions as implementation details covered through higher-level behavior.

## Corpus body loading invariant

When reading body text from the parquet, preserve the explicit markdown-first body source precedence:

```sql
coalesce(content_markdown, content_html, '')
```

Do not concatenate markdown and HTML into the same body/search text. Concatenating `content_markdown || ' ' || content_html` previously introduced HTML residue into body comparison, snippets, search text, and linked-cluster evidence. That was enough to change token overlap and split a known linked-cluster family.

Keep this invariant in mind when changing:

- `jmail_utils/corpus/connection.py`;
- `jmail_utils/corpus/documents.py`;
- `jmail_utils/corpus/search_rows.py`;
- search text assembly;
- body normalization;
- clustering evidence;
- audit code that expects raw body text.

## Documentation conventions

Use the root README for orientation only:

- what the repo does;
- the core concepts;
- quickstart commands;
- links to deeper docs.

Use `docs/` for durable workflows and conceptual explanations.

Use [`artifact-taxonomy.md`](artifact-taxonomy.md) for artifact ownership, the `.workspace/data/emails.parquet` local-data convention, reviewed-data targets, and CSV migration rules.

Use `maps/README.md` for local explanation of the checked-in JSONL runtime maps and generated artifacts in `maps/`.

Use `issues/` only for unresolved defects, data-quality problems, regression risks, or implementation tasks with concrete examples and a way to address them. Do not use issue files as durable generated queues or canonical reviewed-label stores. When an issue is implemented, migrate the durable lesson into docs or tests and delete the stale issue file.

## Keeping command docs current

The parser in `jmail_utils/cli/parser.py` is the source of truth for the current CLI. When a command changes:

1. update the parser help text;
2. update the relevant workflow doc;
3. regenerate `docs/cli.md` with `uv run python scripts/generate_cli_docs.py --out docs/cli.md`;
4. run the matching `uv run jmail ... --help` command to catch stale option names;
5. remove obsolete examples instead of preserving multiple generations of command syntax.

## Tests worth running after documentation-adjacent refactors

For pure documentation changes, a full test run is usually enough:

```bash
uv run pytest
```

For changes that touch entity maps, search, or clustering, run focused tests before full parity:

```bash
uv run pytest tests/test_query_contacts.py tests/test_entity_resolution.py tests/test_participant_entities.py
uv run pytest tests/test_regression_cases.py tests/test_query_render.py
uv run pytest tests/test_search_parity.py
uv run pytest tests/test_dedupe_units.py tests/test_risky_singleton_recovery.py
```

Then run the relevant parity command from [`parity.md`](parity.md).

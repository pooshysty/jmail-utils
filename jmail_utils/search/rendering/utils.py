"""Small render formatting utilities.

This module owns metadata formatting and text separators shared by renderers. It consumes primitive dicts and strings. It does not access corpus data."""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from jmail_utils.corpus.search_rows import CorpusRowSearch
from jmail_utils.search.models import SearchQuery, SearchResult
from jmail_utils.search.query import search_corpus
from jmail_utils.search.rendering.constants import DEFAULT_MATCH_COLUMNS


def _stringify(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set, frozenset)):
        return ", ".join(str(item) for item in value)
    return str(value)

def _matching_results_by_doc(
    row_search: CorpusRowSearch,
    query: SearchQuery,
    *,
    include_columns: Sequence[str] = DEFAULT_MATCH_COLUMNS,
) -> tuple[list[SearchResult], dict[str, list[SearchResult]]]:
    results = search_corpus(row_search, query, include_columns=include_columns)
    by_doc: dict[str, list[SearchResult]] = defaultdict(list)
    for result in results:
        by_doc[result.doc_id].append(result)
    return results, by_doc

"""Runtime search queries over the corpus store."""

from __future__ import annotations

import logging
from typing import Iterable, Sequence

from jmail_utils.corpus.participants import participant_term_keys, row_matches_participant_terms
from jmail_utils.corpus.search_rows import CorpusRowSearch, CorpusSearchRequest, CorpusSearchRow
from jmail_utils.search.models import SearchQuery, SearchResult

logger = logging.getLogger(__name__)


def search_corpus(
    row_search: CorpusRowSearch,
    query: SearchQuery,
    *,
    include_columns: Sequence[str] = (),
) -> list[SearchResult]:
    def _clean_terms(values: Iterable[str]) -> tuple[str, ...]:
        return tuple(str(value).strip() for value in values if str(value).strip())

    any_terms = _clean_terms(query.any_terms)
    all_terms = _clean_terms(query.all_terms)
    contact_terms = _clean_terms(query.contact_terms)
    participant_terms = _clean_terms(query.participant_terms)

    participant_query_terms = contact_terms + participant_terms
    participant_name_keys, participant_email_keys = participant_term_keys(participant_query_terms)
    participant_exact_filter = bool(participant_name_keys or participant_email_keys)

    results: list[SearchResult] = []

    def _append_result(row: CorpusSearchRow) -> None:
        results.append(
            SearchResult(
                row_id=row.row_id,
                doc_id=row.doc_id,
                sent_at=row.sent_at,
                subject=row.subject,
                sender=row.sender,
                snippet=row.snippet,
                extra_columns=row.extra_columns,
            )
        )

    request = CorpusSearchRequest(
        start=query.start,
        end=query.end,
        any_terms=any_terms,
        all_terms=all_terms,
        search_in=_clean_terms(query.search_in) or ("all",),
        limit=None if participant_exact_filter else int(query.limit),
        order=query.order,
        case_sensitive=query.case_sensitive,
        include_broken_dates_when_unbounded=query.include_broken_dates_when_unbounded,
        include_columns=tuple(include_columns),
        include_participant_fields=participant_exact_filter,
    )
    rows = row_search.iter_search_rows(request)

    if not participant_exact_filter:
        for row in rows:
            _append_result(row)
        logger.info("Search returned %s rows", len(results))
        return results

    while len(results) < int(query.limit):
        try:
            row = next(rows)
        except StopIteration:
            break
        if not row_matches_participant_terms(
            row.sender,
            row.to_recipients,
            row.cc_recipients,
            row.bcc_recipients,
            name_keys=participant_name_keys,
            email_keys=participant_email_keys,
        ):
            continue
        _append_result(row)
    logger.info("Search returned %s rows", len(results))
    return results


__all__ = ["search_corpus"]

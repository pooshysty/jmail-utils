from __future__ import annotations

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.search.models import SearchQuery, SearchResult
from jmail_utils.normalize.datetime import parse_datetime
from jmail_utils.search.rendering.document import render_document
from jmail_utils.search.rendering.matching import dump_matching_documents


class _FakeDocuments:
    def __init__(self, documents: list[EmailDocument]) -> None:
        self._documents = {document.doc_id: document for document in documents}

    def fetch_documents(self, doc_ids: list[str]):
        return [self._documents[doc_id] for doc_id in doc_ids if doc_id in self._documents]



def test_render_document_includes_document_and_message_metadata() -> None:
    document = EmailDocument(
        doc_id="doc-1",
        metadata={
            "document_source_key": "jeeproject_yahoo_leak",
            "row_source_keys": ("jeeproject_yahoo_leak",),
            "account_emails": ("jeeproject@yahoo.com",),
        },
        messages=(
            EmailMessage(
                row_id="row-1",
                doc_id="doc-1",
                message_index=0,
                sent_at=parse_datetime("2008-01-12T10:55:16Z"),
                subject="update",
                sender="Cecilia Steen <cecilia.steen@gmail.com>",
                body="Hello\n\nworld",
                metadata={"to_recipients": "jeevacation@gmail.com"},
            ),
        ),
    )

    rendered = render_document(document)

    assert "doc_id: doc-1" in rendered
    assert "document_source_key: jeeproject_yahoo_leak" in rendered
    assert "row_id: row-1" in rendered
    assert "to_recipients: jeevacation@gmail.com" in rendered
    assert "hello world" in rendered



def test_dump_matching_documents_emits_each_document_once(monkeypatch) -> None:  # noqa: ANN001
    doc = EmailDocument(
        doc_id="doc-1",
        metadata={"document_source_key": "mixed_provenance"},
        messages=(
            EmailMessage(
                row_id="row-1",
                doc_id="doc-1",
                message_index=0,
                sent_at=parse_datetime("2015-09-11T18:30:22Z"),
                subject="Fwd: question",
                sender="Nili Priell Barak <nilipriell@gmail.com>",
                body="FYI",
                metadata={},
            ),
            EmailMessage(
                row_id="row-2",
                doc_id="doc-1",
                message_index=0,
                sent_at=parse_datetime("2015-09-11T19:28:56Z"),
                subject="Re: question",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Hi Leslie",
                metadata={},
            ),
        ),
    )
    results = [
        SearchResult(
            row_id="row-1",
            doc_id="doc-1",
            sent_at=parse_datetime("2015-09-11T18:30:22Z"),
            subject="Fwd: question",
            sender="Nili Priell Barak <nilipriell@gmail.com>",
            snippet="FYI",
            extra_columns={"account_email": "ehbarak1@gmail.com"},
        ),
        SearchResult(
            row_id="row-2",
            doc_id="doc-1",
            sent_at=parse_datetime("2015-09-11T19:28:56Z"),
            subject="Re: question",
            sender="Ehud Barak <ehbarak1@gmail.com>",
            snippet="Hi Leslie",
            extra_columns={"account_email": "ehbarak1@gmail.com"},
        ),
    ]
    row_search = object()
    documents = _FakeDocuments(documents=[doc])

    def fake_search_corpus(candidate, query: SearchQuery, *, include_columns=()):  # noqa: ANN001
        del query, include_columns
        assert candidate is row_search
        return list(results)

    monkeypatch.setattr("jmail_utils.search.rendering.utils.search_corpus", fake_search_corpus)

    dumped = dump_matching_documents(row_search, documents, SearchQuery(any_terms=("question",)))

    assert dumped.count("doc_id: doc-1") == 1
    assert "matching_rows:" in dumped
    assert "row_id=row-1" in dumped
    assert "row_id=row-2" in dumped
    assert "Fwd: question" in dumped
    assert "Re: question" in dumped

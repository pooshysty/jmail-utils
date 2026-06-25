from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents, compare_documents, dedupe_messages
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.core.models import EmailDocument, EmailMessage



def _message(
    *,
    row_id: str,
    doc_id: str,
    sent_at: str,
    subject: str | None,
    sender: str | None,
    body: str,
    message_index: int = 0,
) -> EmailMessage:
    return EmailMessage(
        row_id=row_id,
        doc_id=doc_id,
        message_index=message_index,
        sent_at=datetime.fromisoformat(sent_at.replace("Z", "+00:00")),
        subject=subject,
        sender=sender,
        body=body,
    )



def _document(doc_id: str, messages: list[EmailMessage]) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages))



def test_dedupe_messages_collapses_ocr_variants() -> None:
    messages = [
        _message(
            row_id="a",
            doc_id="doc-a",
            sent_at="2012-01-29T18:12:00Z",
            subject="Nina Keita",
            sender="Lesley Groff",
            body="Nina Keita is confirmed to come see you tomorrow, Monday jan 30 around 6pm Sent from my iPhone",
        ),
        _message(
            row_id="b",
            doc_id="doc-b",
            sent_at="2012-01-29T18:12:00Z",
            subject="Re: Nina Keita",
            sender="Lesley Groff",
            body="Nina Keita is confirmed to come see you tomorrow Monday jan 30 around 6pm",
        ),
    ]
    clusters = dedupe_messages(messages)
    assert len(clusters) == 1
    assert clusters[0].representative.row_id in {"a", "b"}



def test_compare_documents_links_same_thread_via_quoted_body_overlap() -> None:
    left = _document(
        "left",
        [
            _message(
                row_id="l1",
                doc_id="left",
                sent_at="2013-04-21T18:43:52Z",
                subject="Re:",
                sender="ehud barak <ehbarak1@gmail.com>",
                body="Shall we meet 6pm at your place for a. Overview of the coming days?",
            ),
            _message(
                row_id="l2",
                doc_id="left",
                sent_at="2013-04-21T19:10:32Z",
                subject="Re:",
                sender="ehud barak <ehbarak1@gmail.com>",
                body="OK. EB Sent from my iPhone",
            ),
        ],
    )
    right = _document(
        "right",
        [
            _message(
                row_id="r1",
                doc_id="right",
                sent_at="2013-04-21T18:18:07Z",
                subject=None,
                sender="Jeffrey Epstein <jeevacation@gmail.com>",
                body="i will be back tonight at 5 -- The information contained in this communication is confidential",
            ),
            _message(
                row_id="r2",
                doc_id="right",
                sent_at="2013-04-21T19:09:12Z",
                subject="Re:",
                sender="Jeffrey Epstein <jeevacation@gmail.com>",
                body="630 On Sunday, April 21, 2013, ehud barak wrote: Shall we meet 6pm at your place for a. Overview of the coming days?",
            ),
        ],
    )
    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is True
    assert comparison.document_overlap >= 0.75



def test_cluster_documents_merges_overlapping_documents() -> None:
    exact = _document(
        "doc-1",
        [
            _message(
                row_id="m1",
                doc_id="doc-1",
                sent_at="2018-04-29T21:11:00Z",
                subject=None,
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="I'm hoping for Mongolia as summit -- <=r> please no=e",
            )
        ],
    )
    superseding = _document(
        "doc-2",
        [
            _message(
                row_id="m2",
                doc_id="doc-2",
                sent_at="2018-04-29T21:35:00Z",
                subject="RE:",
                sender="Ganbat Chuluunkhuu (RVJ)",
                body="Yes. Would be great.",
            ),
            _message(
                row_id="m3",
                doc_id="doc-2",
                sent_at="2018-04-29T21:11:00Z",
                subject=None,
                sender="Jeffrey E. <jeevacation@gmail.com>",
                body="I'm hoping for Mongolia as summit",
            ),
        ],
    )
    unrelated = _document(
        "doc-3",
        [
            _message(
                row_id="m4",
                doc_id="doc-3",
                sent_at="2018-04-30T09:00:00Z",
                subject="Completely different",
                sender="Somebody Else <other@example.com>",
                body="No textual overlap here.",
            )
        ],
    )
    clusters = cluster_documents([exact, superseding, unrelated])
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    assert cluster_map["doc-1"] == {"doc-1", "doc-2"}
    assert cluster_map["doc-3"] == {"doc-3"}

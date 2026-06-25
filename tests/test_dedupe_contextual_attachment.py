from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents, compare_documents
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
        sent_at=datetime.fromisoformat(sent_at.replace("Z", "+00:00")).astimezone(timezone.utc),
        subject=subject,
        sender=sender,
        body=body,
    )



def _document(doc_id: str, messages: list[EmailMessage]) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages))



def test_contextual_short_reply_attaches_in_second_pass() -> None:
    short_reply = _document(
        "short",
        [
            _message(
                row_id="short-0",
                doc_id="short",
                sent_at="2015-10-04T22:19:00Z",
                subject="Re: Did u teach Mongolia",
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="time left message",
            )
        ],
    )
    original = _document(
        "long",
        [
            _message(
                row_id="long-0",
                doc_id="long",
                sent_at="2015-10-04T22:13:00Z",
                subject="Did u teach Mongolia",
                sender="Lawrence H. Summers",
                body="Sent from my iPhone\n\nPlease direct all scheduling inquiries to my office at: lhsoffice@lawrencesummers.com\n\nFollow me on twitter: \n\nwww.larrysummers.com",
            )
        ],
    )

    pairwise = compare_documents(short_reply, original, MergeConfig())
    assert pairwise.is_related is False

    clusters = cluster_documents([short_reply, original], MergeConfig())
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    assert cluster_map["short"] == {"long", "short"}



def test_ambiguous_contextual_attachment_remains_unmerged() -> None:
    short_reply = _document(
        "short",
        [
            _message(
                row_id="short-0",
                doc_id="short",
                sent_at="2015-10-04T22:19:00Z",
                subject="Re: Did u teach Mongolia",
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="time left message",
            )
        ],
    )
    candidate_a = _document(
        "candidate-a",
        [
            _message(
                row_id="a-0",
                doc_id="candidate-a",
                sent_at="2015-10-04T22:13:00Z",
                subject="Did u teach Mongolia",
                sender="Lawrence H. Summers",
                body="Please direct all scheduling inquiries to my office at: lhsoffice@lawrencesummers.com and call me back with a time.",
            )
        ],
    )
    candidate_b = _document(
        "candidate-b",
        [
            _message(
                row_id="b-0",
                doc_id="candidate-b",
                sent_at="2015-10-04T22:23:00Z",
                subject="Did u teach Mongolia",
                sender="Another Person <other@example.com>",
                body="Please call me back with a time and the itinerary details for the Mongolia scheduling note.",
            )
        ],
    )

    for candidate in (candidate_a, candidate_b):
        assert compare_documents(short_reply, candidate, MergeConfig()).is_related is False

    clusters = cluster_documents([short_reply, candidate_a, candidate_b], MergeConfig())
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    assert cluster_map["short"] == {"short"}
    assert cluster_map["candidate-a"] == {"candidate-a"}
    assert cluster_map["candidate-b"] == {"candidate-b"}

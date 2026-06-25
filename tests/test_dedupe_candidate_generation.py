from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents
from jmail_utils.core.models import EmailDocument, EmailMessage



def _message(
    *,
    row_id: str,
    doc_id: str,
    sent_at: str,
    subject: str | None,
    sender: str | None,
    body: str,
    to_recipients: str = "",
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
        metadata={"to_recipients": to_recipients},
    )



def _document(doc_id: str, message: EmailMessage) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=(message,))



def test_large_candidate_set_uses_participant_pairs_for_subjectless_adjacent_day_match() -> None:
    original = _document(
        "original",
        _message(
            row_id="original-0",
            doc_id="original",
            sent_at="2008-06-26T21:45:03Z",
            subject="(no subject)",
            sender="Wexner, Les <LesW@Limitedbrands.com>",
            to_recipients="jeeproject@yahoo.com",
            body=(
                "Abigail told me the result...all I can say is I feel sorry. "
                "You violated your own number 1 rule... Always be careful."
            ),
        ),
    )
    reply = _document(
        "reply",
        _message(
            row_id="reply-0",
            doc_id="reply",
            sent_at="2008-06-27T00:14:06Z",
            subject="Re:",
            sender="J. Epstein <jeeproject@yahoo.com>",
            to_recipients="lesw@limitedbrands.com",
            body=(
                "no excuse\n\n"
                "----- Original Message ----\n"
                'From: "Wexner, Les" <LesW@Limitedbrands.com>\n'
                "To: jeeproject@yahoo.com\n"
                "Sent: Thursday, June 26, 2008 5:45:03 PM\n"
                "Subject: \n\n"
                "Abigail told me the result...all I can say is I feel sorry. "
                "You violated your own number 1 rule... Always be careful."
            ),
        ),
    )

    filler_documents = [
        _document(
            f"filler-{index:02d}",
            _message(
                row_id=f"filler-{index:02d}-0",
                doc_id=f"filler-{index:02d}",
                sent_at=f"2008-07-{(index % 28) + 1:02d}T12:00:00Z",
                subject=f"filler subject {index}",
                sender=f"person-{index}@example.com",
                body=f"placeholder body {index}",
            ),
        )
        for index in range(65)
    ]

    clusters = cluster_documents([original, reply, *filler_documents])
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}

    assert cluster_map["original"] == {"original", "reply"}
    assert cluster_map["reply"] == {"original", "reply"}

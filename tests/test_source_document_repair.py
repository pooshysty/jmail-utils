from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents, explode_source_bucket_documents
from jmail_utils.corpus.provenance import should_explode_document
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
    to_recipients: str = "",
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



def test_should_explode_document_and_explode_multi_row_zero_index_doc() -> None:
    document = EmailDocument(
        doc_id="subject-bucket-1",
        messages=(
            _message(
                row_id="m0",
                doc_id="subject-bucket-1",
                sent_at="2015-03-03T01:51:12Z",
                subject="Touch Base JE",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Hi Jeff. Can we talk?",
            ),
            _message(
                row_id="m1",
                doc_id="subject-bucket-1",
                sent_at="2015-03-08T22:05:38Z",
                subject="Touch Base JE",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Hi Jeff. Still in Paris?",
            ),
        ),
        metadata={"account_email": "ehbarak1@gmail.com", "email_drop_id": "ehud_ddos_dropsite_1"},
    )

    assert should_explode_document(document) is True

    exploded = explode_source_bucket_documents([document])
    assert len(exploded) == 2
    assert all(len(child.messages) == 1 for child in exploded)
    assert [child.doc_id for child in exploded] == [
        "subject-bucket-1::element:000",
        "subject-bucket-1::element:001",
    ]
    assert all(child.metadata["source_doc_id"] == "subject-bucket-1" for child in exploded)
    assert all(child.metadata["exploded_source_document"] is True for child in exploded)



def test_explode_source_bucket_documents_leaves_regular_thread_doc_alone() -> None:
    document = EmailDocument(
        doc_id="original-thread",
        messages=(
            _message(
                row_id="m0",
                doc_id="original-thread",
                sent_at="2015-03-03T01:51:12Z",
                subject="Touch Base JE",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Hi Jeff. Can we talk?",
                message_index=0,
            ),
            _message(
                row_id="m1",
                doc_id="original-thread",
                sent_at="2015-03-03T02:01:12Z",
                subject="Re: Touch Base JE",
                sender="Jeffrey E. <jeevacation@gmail.com>",
                body="340 775 2525",
                message_index=1,
            ),
        ),
        metadata={"account_email": "jeevacation@gmail.com", "email_drop_id": "original"},
    )

    assert should_explode_document(document) is False
    exploded = explode_source_bucket_documents([document])
    assert exploded == [document]



def test_cluster_documents_exploded_source_does_not_merge_weekly_same_subject_series() -> None:
    document = EmailDocument(
        doc_id="weekly-report-bucket",
        messages=(
            _message(
                row_id="m0",
                doc_id="weekly-report-bucket",
                sent_at="2008-01-04T20:40:29Z",
                subject="Report",
                sender="John Amerling <john_amerling@earthlink.net>",
                body="Lafayette Contractors, LLC\nWeekly status report attached.",
            ),
            _message(
                row_id="m1",
                doc_id="weekly-report-bucket",
                sent_at="2008-01-11T20:47:52Z",
                subject="Report",
                sender="John Amerling <john_amerling@earthlink.net>",
                body="Lafayette Contractors, LLC\nWeekly status report attached.",
            ),
            _message(
                row_id="m2",
                doc_id="weekly-report-bucket",
                sent_at="2008-01-18T20:20:46Z",
                subject="Report",
                sender="John Amerling <john_amerling@earthlink.net>",
                body="Lafayette Contractors, LLC\nWeekly status report attached.",
            ),
        ),
        metadata={"account_email": "jeeproject@yahoo.com", "email_drop_id": "yahoo_2"},
    )

    clusters = cluster_documents([document], explode_source_buckets=True)
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}

    assert len(clusters) == 3
    assert cluster_map["weekly-report-bucket::element:000"] == {"weekly-report-bucket::element:000"}
    assert cluster_map["weekly-report-bucket::element:001"] == {"weekly-report-bucket::element:001"}
    assert cluster_map["weekly-report-bucket::element:002"] == {"weekly-report-bucket::element:002"}



def test_cluster_documents_exploded_source_can_rebuild_same_day_reply_chain() -> None:
    document = EmailDocument(
        doc_id="touch-base-bucket",
        messages=(
            _message(
                row_id="m0",
                doc_id="touch-base-bucket",
                sent_at="2014-05-02T13:08:52Z",
                subject="Re: touch Base JE",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body="Jeff Hi",
                to_recipients="jeevacation@gmail.com",
            ),
            _message(
                row_id="m1",
                doc_id="touch-base-bucket",
                sent_at="2014-05-02T15:03:40Z",
                subject="Re: touch Base JE",
                sender="Jeffrey E. <jeevacation@gmail.com>",
                body=(
                    "ok, see you on the 18th. send terje the paragraph for mongolia today.\n\n"
                    "On Fri, May 2, 2014, Ehud wrote:\n"
                    "Jeff Hi"
                ),
                to_recipients="ehbarak1@gmail.com",
            ),
            _message(
                row_id="m2",
                doc_id="touch-base-bucket",
                sent_at="2014-05-02T15:13:58Z",
                subject="Re: touch Base JE",
                sender="Ehud Barak <ehbarak1@gmail.com>",
                body=(
                    "I will today or at most Saturday morning.\n\n"
                    "On Fri, May 2, 2014, Jeffrey wrote:\n"
                    "ok, see you on the 18th. send terje the paragraph for mongolia today."
                ),
                to_recipients="jeevacation@gmail.com",
            ),
        ),
        metadata={"account_email": "ehbarak1@gmail.com", "email_drop_id": "ehud_ddos_dropsite_1"},
    )

    clusters = cluster_documents([document], explode_source_buckets=True)
    assert len(clusters) == 1
    assert set(clusters[0].doc_ids) == {
        "touch-base-bucket::element:000",
        "touch-base-bucket::element:001",
        "touch-base-bucket::element:002",
    }

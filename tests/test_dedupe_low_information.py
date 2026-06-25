from __future__ import annotations

import json
from pathlib import Path

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents, compare_documents
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_message
from jmail_utils.repair.cluster.heuristics.policies import (
    GLOBAL_DEDUPE_POLICY,
    GLOBAL_DEDUPE_WITH_ATTACH_POLICY,
    SCOPED_THREAD_POLICY,
)
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.datetime import parse_datetime


FIXTURE_PATH = Path("tests/fixtures/recall_seed_cases.json")



def _load_cases() -> list[dict]:
    return json.loads(FIXTURE_PATH.read_text())



def _to_documents(payload: list[dict]) -> list[tuple[str, list[EmailDocument]]]:
    cases: list[tuple[str, list[EmailDocument]]] = []
    for case in payload:
        documents: list[EmailDocument] = []
        for document in case["documents"]:
            documents.append(
                EmailDocument(
                    doc_id=document["doc_id"],
                    metadata=document.get("metadata", {}),
                    messages=tuple(
                        EmailMessage(
                            row_id=message["row_id"],
                            doc_id=message["doc_id"],
                            message_index=message["message_index"],
                            sent_at=parse_datetime(message["sent_at"]),
                            subject=message["subject"],
                            sender=message["sender"],
                            body=message["body"],
                            metadata=message.get("metadata", {}),
                        )
                        for message in document["messages"]
                    ),
                )
            )
        cases.append((case["case_id"], documents))
    return cases



def _case_documents(case_id: str) -> list[EmailDocument]:
    for loaded_case_id, documents in _to_documents(_load_cases()):
        if loaded_case_id == case_id:
            return documents
    raise KeyError(case_id)



def _run_recall_seed_cases() -> tuple[int, int]:
    payload = _load_cases()
    cases = _to_documents(payload)
    by_id = {case["case_id"]: case for case in payload}
    passed = 0

    for case_id, documents in cases:
        clusters = cluster_documents(documents)
        cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
        expected = set(by_id[case_id]["expected_cluster_doc_ids"])
        actual = cluster_map[next(iter(expected))]
        if expected.issubset(actual):
            passed += 1

    return passed, len(cases)



def test_recall_seed_cases_cluster_together() -> None:
    passed, total = _run_recall_seed_cases()
    assert passed == total



def test_compare_documents_reports_short_subject_wrapper_reason() -> None:
    left, right = _case_documents("short_forward_note_iran_noose")
    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is True
    assert comparison.reason == "short_subject_wrapper"



def test_compare_documents_reports_quoted_tail_reason() -> None:
    left, right = _case_documents("quote_tail_reply_always_be_careful")
    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is True
    assert "quoted_tail_overlap" in comparison.reasons


def test_prepare_message_uses_lead_in_for_canonical_body() -> None:
    message = EmailMessage(
        row_id="row-1",
        doc_id="doc-1",
        message_index=0,
        sent_at=parse_datetime("2008-05-20T22:53:44+00:00"),
        subject="Re: Love from Prague",
        sender="J. Epstein <jeeproject@yahoo.com>",
        body="""where

On Tue, May 20, 2008 at 5:25 PM, Petra wrote:
> what would be big help if u know anyone who could donate an office downtown
> it would make many people happy and being able to work for children
""",
    )

    prepared = prepare_message(message, MergeConfig())

    assert prepared.normalized_body == "where"
    assert prepared.token_count == 0
    assert prepared.is_low_information is True
    assert "office downtown" in prepared.body_views.quoted_text


def test_quoted_history_overlap_is_thread_evidence_not_duplicate_evidence() -> None:
    original = EmailDocument(
        doc_id="original",
        messages=(
            EmailMessage(
                row_id="original-1",
                doc_id="original",
                message_index=0,
                sent_at=parse_datetime("2008-05-20T21:25:52+00:00"),
                subject="Re: Love from Prague",
                sender="Petra Nemcova <petranemcova@mac.com>",
                body="what would be big help if u know anyone who could donate an office downtown",
            ),
        ),
    )
    reply = EmailDocument(
        doc_id="reply",
        messages=(
            EmailMessage(
                row_id="reply-1",
                doc_id="reply",
                message_index=0,
                sent_at=parse_datetime("2008-05-20T22:53:44+00:00"),
                subject="Re: Love from Prague",
                sender="J. Epstein <jeeproject@yahoo.com>",
                body="""where

On Tue, May 20, 2008 at 5:25 PM, Petra wrote:
> what would be big help if u know anyone who could donate an office downtown
""",
            ),
        ),
    )

    comparison = compare_documents(original, reply, MergeConfig())

    assert comparison.is_related is True
    assert comparison.duplicate_reasons == ()
    assert "quoted_tail_overlap" in comparison.thread_reasons


def test_exact_quoted_tail_links_reply_to_prior_message_with_different_sender() -> None:
    original = EmailDocument(
        doc_id="original",
        messages=(
            EmailMessage(
                row_id="original-1",
                doc_id="original",
                message_index=0,
                sent_at=parse_datetime("2008-01-07T05:21:08+00:00"),
                subject="(no subject)",
                sender="Nick Leese <nleese@example.com>",
                body="my boy how are you i have the pics of the kids and will scan and send to you tomorrow",
            ),
        ),
    )
    reply = EmailDocument(
        doc_id="reply",
        messages=(
            EmailMessage(
                row_id="reply-1",
                doc_id="reply",
                message_index=0,
                sent_at=parse_datetime("2008-01-07T12:36:18+00:00"),
                subject="Re:",
                sender="J. Epstein <jeeproject@yahoo.com>",
                body="""I'm still in New York.

On Jan 7, 2008, at 12:21 AM, Nick wrote:
> my boy how are you i have the pics of the kids and will scan and send to you tomorrow
""",
            ),
        ),
    )

    comparison = compare_documents(original, reply, MergeConfig())

    assert comparison.is_related is True
    assert comparison.duplicate_reasons == ()
    assert "quoted_tail_overlap" in comparison.thread_reasons


def test_financial_subject_temporal_thread_links_short_multi_message_slices() -> None:
    prompt = EmailDocument(
        doc_id="prompt",
        messages=(
            EmailMessage(
                row_id="prompt-1",
                doc_id="prompt",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:19:00+00:00"),
                subject="RE: NES WT to Tes",
                sender="Jj Litchford",
                body="What is Darren's call back number?",
                metadata={"to_recipients": "Amanda Kirby"},
            ),
        ),
    )
    later_slice = EmailDocument(
        doc_id="later-slice",
        messages=(
            EmailMessage(
                row_id="later-1",
                doc_id="later-slice",
                message_index=0,
                sent_at=parse_datetime("2015-09-11T00:20:00+00:00"),
                subject="RE: NES WT to Tes",
                sender="Amanda Kirby",
                body=(
                    "But wires under $50,000 don't need a callback. Just a signature verification\n\n"
                    "Best,\nAmanda Kirby\n\n"
                    "[x]\n\nAmanda Kirby\nDeutsche Bank Trust Company Americas\nWM Americas\n"
                    "345 Park Avenue, 24th Fl\n10154-0004 New York, NY, USA\nTel.\nFax\nEmail\n"
                    "Passion to Perform"
                ),
                metadata={"to_recipients": "Jj Litchford"},
            ),
            EmailMessage(
                row_id="later-2",
                doc_id="later-slice",
                message_index=1,
                sent_at=parse_datetime("2015-09-11T00:22:19+00:00"),
                subject="RE: NES WT to Tes",
                sender="Jj Litchford",
                body="Man I am not good at this.",
                metadata={"to_recipients": "Amanda Kirby"},
            ),
        ),
    )

    comparison = compare_documents(prompt, later_slice, MergeConfig())

    assert comparison.is_related is True
    assert comparison.duplicate_reasons == ()
    assert "financial_subject_temporal_thread" in comparison.thread_reasons

    scoped_clusters = cluster_documents([prompt, later_slice], policy=SCOPED_THREAD_POLICY)
    global_clusters = cluster_documents([prompt, later_slice], policy=GLOBAL_DEDUPE_POLICY)

    assert len(scoped_clusters) == 1
    assert len(global_clusters) == 2


def test_financial_subject_temporal_thread_requires_specific_subject_and_participants() -> None:
    left = EmailDocument(
        doc_id="left",
        messages=(
            EmailMessage(
                row_id="left-1",
                doc_id="left",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:19:00+00:00"),
                subject="Update",
                sender="Jj Litchford",
                body="Please check the branch call.",
                metadata={"to_recipients": "Amanda Kirby"},
            ),
        ),
    )
    right = EmailDocument(
        doc_id="right",
        messages=(
            EmailMessage(
                row_id="right-1",
                doc_id="right",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:25:00+00:00"),
                subject="Re: Update",
                sender="Amanda Kirby",
                body="Working on it.",
                metadata={"to_recipients": "Jj Litchford"},
            ),
            EmailMessage(
                row_id="right-2",
                doc_id="right",
                message_index=1,
                sent_at=parse_datetime("2015-09-10T23:28:00+00:00"),
                subject="Re: Update",
                sender="Amanda Kirby",
                body="Will follow up.",
                metadata={"to_recipients": "Jj Litchford"},
            ),
        ),
    )
    no_participant = EmailDocument(
        doc_id="no-participant",
        messages=(
            EmailMessage(
                row_id="no-participant-1",
                doc_id="no-participant",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:25:00+00:00"),
                subject="RE: NES WT to Tes",
                sender="Unrelated Sender",
                body="Branch has a separate request.",
                metadata={"to_recipients": "Other Person"},
            ),
        ),
    )
    thin_participant = EmailDocument(
        doc_id="thin-participant",
        messages=(
            EmailMessage(
                row_id="thin-participant-1",
                doc_id="thin-participant",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:35:00+00:00"),
                subject="RE: NES WT to Tes",
                sender="Jj Litchford",
                body="Separate update.",
                metadata={"to_recipients": "Outside Person"},
            ),
        ),
    )
    stale_slice = EmailDocument(
        doc_id="stale-slice",
        messages=(
            EmailMessage(
                row_id="stale-slice-1",
                doc_id="stale-slice",
                message_index=0,
                sent_at=parse_datetime("2015-09-11T05:30:00+00:00"),
                subject="RE: NES WT to Tes",
                sender="Amanda Kirby",
                body="But wires under $50,000 don't need a callback. Just a signature verification",
                metadata={"to_recipients": "Jj Litchford"},
            ),
        ),
    )
    generic_financial = EmailDocument(
        doc_id="generic-financial",
        messages=(
            EmailMessage(
                row_id="generic-financial-1",
                doc_id="generic-financial",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:31:00+00:00"),
                subject="Re: Epstein assets to transfer",
                sender="Amanda Kirby",
                body="Separate asset movement update.",
                metadata={"to_recipients": "Jj Litchford"},
            ),
        ),
    )
    generic_financial_reply = EmailDocument(
        doc_id="generic-financial-reply",
        messages=(
            EmailMessage(
                row_id="generic-financial-reply-1",
                doc_id="generic-financial-reply",
                message_index=0,
                sent_at=parse_datetime("2015-09-10T23:40:00+00:00"),
                subject="Re: Epstein assets to transfer",
                sender="Jj Litchford",
                body="I will check separately.",
                metadata={"to_recipients": "Amanda Kirby"},
            ),
        ),
    )

    generic_comparison = compare_documents(left, right, MergeConfig())
    missing_participant_comparison = compare_documents(left, no_participant, MergeConfig())
    thin_participant_comparison = compare_documents(no_participant, thin_participant, MergeConfig())
    stale_comparison = compare_documents(no_participant, stale_slice, MergeConfig())
    generic_financial_comparison = compare_documents(generic_financial, generic_financial_reply, MergeConfig())

    assert "financial_subject_temporal_thread" not in generic_comparison.thread_reasons
    assert "financial_subject_temporal_thread" not in missing_participant_comparison.thread_reasons
    assert "financial_subject_temporal_thread" not in thin_participant_comparison.thread_reasons
    assert "financial_subject_temporal_thread" not in stale_comparison.thread_reasons
    assert "financial_subject_temporal_thread" not in generic_financial_comparison.thread_reasons



def test_compare_documents_reports_same_sender_ocr_reason() -> None:
    left, right = _case_documents("same_sender_ocr_duplicate_white_house")
    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is True
    assert comparison.reason == "same_sender_ocr_duplicate"


if __name__ == "__main__":
    passed, total = _run_recall_seed_cases()
    print(f"recall seed cases: {passed}/{total} passed")


def test_global_dedupe_policy_does_not_union_regression_thread_only_edge() -> None:
    fixture_path = Path("tests/fixtures/regressions/03-epstein-israel-and-the-cia-how-the-iran-contra-planes-landed-at-les-wexner-s-bas.json")
    payload = json.loads(fixture_path.read_text())
    documents = {
        document["doc_id"]: EmailDocument(
            doc_id=document["doc_id"],
            metadata=document.get("metadata", {}),
            messages=tuple(
                EmailMessage(
                    row_id=message["row_id"],
                    doc_id=document["doc_id"],
                    message_index=message["message_index"],
                    sent_at=parse_datetime(message["sent_at"]),
                    subject=message["subject"],
                    sender=message["sender"],
                    body=message["body"],
                    metadata=message.get("metadata", {}),
                )
                for message in document["messages"]
            ),
        )
        for document in payload["documents"]
    }
    left = documents["EFTA02298836"]
    right = documents["EFTA02724623"]

    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.duplicate_reasons == ()
    assert comparison.thread_reasons == ("body_overlap_plus_metadata",)

    scoped_clusters = cluster_documents([left, right], policy=SCOPED_THREAD_POLICY)
    global_clusters = cluster_documents([left, right], policy=GLOBAL_DEDUPE_POLICY)

    assert len(scoped_clusters) == 1
    assert set(scoped_clusters[0].doc_ids) == {left.doc_id, right.doc_id}
    assert len(global_clusters) == 2
    assert {cluster.doc_ids[0] for cluster in global_clusters} == {left.doc_id, right.doc_id}



def test_global_dedupe_with_attach_can_still_absorb_low_information_wrapper() -> None:
    left, right = _case_documents("short_forward_note_iran_noose")
    strict_clusters = cluster_documents([left, right], policy=GLOBAL_DEDUPE_POLICY)
    attached_clusters = cluster_documents([left, right], policy=GLOBAL_DEDUPE_WITH_ATTACH_POLICY)

    assert len(strict_clusters) == 2
    assert len(attached_clusters) == 1
    assert set(attached_clusters[0].doc_ids) == {left.doc_id, right.doc_id}


def test_compare_documents_ignores_numeric_singleton_overlap() -> None:
    left = EmailDocument(
        doc_id="left",
        messages=(
            EmailMessage(
                row_id="left-1",
                doc_id="left",
                message_index=0,
                sent_at=parse_datetime("2017-09-12T16:18:00+00:00"),
                subject=None,
                sender="Jeffrey Epstein <jeevacation@gmail.com>",
                body="1",
            ),
        ),
    )
    right = EmailDocument(
        doc_id="right",
        messages=(
            EmailMessage(
                row_id="right-1",
                doc_id="right",
                message_index=0,
                sent_at=parse_datetime("2017-09-12T05:30:00+00:00"),
                subject="Re: Interview with Futurism",
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="scheduled. would you have 30 min 1 h before after. will tell you some more ideas about your interviews and science support",
            ),
        ),
    )

    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is False
    assert comparison.reasons == ()


def test_global_dedupe_policy_does_not_union_documents_on_shared_yes_messages() -> None:
    left = EmailDocument(
        doc_id="left",
        messages=(
            EmailMessage(
                row_id="left-1",
                doc_id="left",
                message_index=0,
                sent_at=parse_datetime("2017-09-12T07:07:00+00:00"),
                subject="Re: Interview with Futurism",
                sender="Jeffrey E. <jeevacation@gmail.com>",
                body="yes",
            ),
            EmailMessage(
                row_id="left-2",
                doc_id="left",
                message_index=1,
                sent_at=parse_datetime("2017-09-12T05:30:00+00:00"),
                subject="Re: Interview with Futurism",
                sender="Jeffrey E. <jeevacation@gmail.com>",
                body="scheduled. would you have 30 min 1 h before after. will tell you some more ideas about your interviews and science support",
            ),
        ),
    )
    right = EmailDocument(
        doc_id="right",
        messages=(
            EmailMessage(
                row_id="right-1",
                doc_id="right",
                message_index=0,
                sent_at=parse_datetime("2017-09-12T20:31:26+00:00"),
                subject="Re:",
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="yes",
            ),
            EmailMessage(
                row_id="right-2",
                doc_id="right",
                message_index=1,
                sent_at=parse_datetime("2017-09-12T20:13:00+00:00"),
                subject="Re: New iPhone",
                sender="jeffrey E. <jeevacation@gmail.com>",
                body="the new iphone 8 will be announced today. i assume everyone will want one. so give lesley your preference.",
            ),
        ),
    )

    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.duplicate_reasons == ()

    scoped_clusters = cluster_documents([left, right], policy=SCOPED_THREAD_POLICY)
    global_clusters = cluster_documents([left, right], policy=GLOBAL_DEDUPE_POLICY)

    assert len(scoped_clusters) == 2
    assert len(global_clusters) == 2



def test_compare_documents_does_not_link_messages_that_only_share_signature_tail() -> None:
    signature = """

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584
"""
    left = EmailDocument(
        doc_id="left",
        messages=(
            EmailMessage(
                row_id="left-1",
                doc_id="left",
                message_index=0,
                sent_at=parse_datetime("2017-08-08T10:00:00+00:00"),
                subject="Order we would like priced today",
                sender="Richard Kahn",
                body="Buy 113 strike FXE call expiring tomorrow.\nThank you" + signature,
            ),
        ),
    )
    right = EmailDocument(
        doc_id="right",
        messages=(
            EmailMessage(
                row_id="right-1",
                doc_id="right",
                message_index=0,
                sent_at=parse_datetime("2017-08-08T14:00:00+00:00"),
                subject="Re: trading meeting",
                sender="Richard Kahn",
                body="Can we move appointment to next week.\nThank you" + signature,
            ),
        ),
    )

    comparison = compare_documents(left, right, MergeConfig())
    assert comparison.is_related is False
    assert comparison.reasons == ()

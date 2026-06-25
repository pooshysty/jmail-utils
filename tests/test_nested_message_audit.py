from __future__ import annotations

from datetime import datetime

from jmail_utils.repair.audit.split import (
    LinkedClusterEntry,
    NestedMessageAuditRow,
    row_with_cluster_evidence,
    audit_document,
    load_linked_document_cluster_map,
    public_jmail_thread_id,
    public_jmail_thread_url,
    scan_nested_message_candidates,
)
from jmail_utils.repair.audit.split.workflow import _resolve_target_doc_ids
from jmail_utils.cli.parser import build_parser
from jmail_utils.core.models import EmailDocument, EmailMessage


def _message(
    row_id: str,
    doc_id: str,
    *,
    body: str,
    sender: str | None = "Top Sender <top@example.com>",
    subject: str | None = "Top subject",
    sent_at: datetime | None = datetime(2011, 2, 2, 9, 0),
    message_index: int | None = 0,
) -> EmailMessage:
    return EmailMessage(
        row_id=row_id,
        doc_id=doc_id,
        message_index=message_index,
        sent_at=sent_at,
        subject=subject,
        sender=sender,
        body=body,
        metadata={},
    )


def _document(doc_id: str, *messages: EmailMessage) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages), metadata={})


def _document_with_metadata(doc_id: str, *messages: EmailMessage, metadata: dict[str, object]) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages), metadata=metadata)


def test_original_message_marker_with_headers_detected_and_fields_extracted() -> None:
    body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Sent: 2011-02-01T11:45:00
To: John Smith <john@example.com>
Subject: Project hello

Nested body."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.marker_type == "explicit_original_message"
    assert candidate.parsed_from == "Jane Doe <jane@example.com>"
    assert candidate.parsed_to == "John Smith <john@example.com>"
    assert candidate.parsed_subject == "Project hello"
    assert candidate.parsed_date == datetime(2011, 2, 1, 11, 45)
    assert candidate.header_labels == ("from", "sent", "to", "subject")
    assert "explicit_original_message_marker" in candidate.reason_codes
    assert "compact_header_block" in candidate.reason_codes


def test_header_cluster_does_not_swallow_indented_body_after_blank_separator() -> None:
    body = """----- Forwarded Message ----
From: J. Epstein <jeeproject@yahoo.com>
To: Mitch Webber <mwebber@law.harvard.edu>
Cc: dersh@law.harvard.edu
Sent: Thursday, November 9, 2006 11:38:23 PM
Subject: Re: Fwd: Vicky Eiger memo

 Some ramblings that are the forwarded body, not a wrapped subject.
"""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].parsed_subject == "Re: Fwd: Vicky Eiger memo"


def test_gmail_on_wrote_marker_detected() -> None:
    body = """Thanks.

On Tue, Feb 1, 2011 at 11:45 AM, Jane Doe <jane@example.com> wrote:
> Previous note."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "gmail_on_wrote"
    assert candidates[0].parsed_from == "Jane Doe <jane@example.com>"
    assert candidates[0].severity == "low"
    assert "gmail_on_wrote_marker" in candidates[0].reason_codes


def test_inline_ocr_on_wrote_marker_detected_with_redacted_sender_noise() -> None:
    body = (
        "thank you richard kahn change u on nov 13 2018 at 3 42 u change pm. "
        "wrote hello richard it was a pleasure speaking with you."
    )

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "gmail_on_wrote"
    assert candidates[0].parsed_date == datetime(2018, 11, 13, 15, 42)
    assert candidates[0].severity == "medium"
    assert "inline_ocr_on_wrote_marker" in candidates[0].reason_codes
    assert "redacted_sender_on_wrote_marker" in candidates[0].reason_codes


def test_markup_wrapped_redacted_on_wrote_marker_detected() -> None:
    body = """Reply text.

<change><u>On Nov 13, 2018, at 3:42</u></change> PM.
wrote:

Older body."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "gmail_on_wrote"
    assert candidates[0].parsed_date == datetime(2018, 11, 13, 15, 42)
    assert "line_continued_on_wrote_marker" in candidates[0].reason_codes
    assert "redacted_sender_on_wrote_marker" in candidates[0].reason_codes


def test_inline_ocr_on_wrote_marker_detects_wrot_and_wroe_variants() -> None:
    body = (
        "wrote first result seems good on sep 10 2011 at 1 13 pm jeffrey epstein "
        "mailto jeevacation@gmail.com wroe good stormin carib. "
        "on sat sep 10 2011 at 6 42 am mailto redaction wrot i will call you."
    )

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 2
    assert {candidate.parsed_date for candidate in candidates} == {
        datetime(2011, 9, 10, 13, 13),
        datetime(2011, 9, 10, 6, 42),
    }
    assert all("inline_ocr_on_wrote_marker" in candidate.reason_codes for candidate in candidates)


def test_soft_break_on_wrote_marker_detects_wrote_ocr_variants() -> None:
    body = """Sent from my iPad

On Sep 10, 2011,=at 1:13 PM, Jeffrey Epstein < <mailto:jeevacation@gmail.com> wro=e:

good, storm in carib

On Sat, Sep 10, 2011 at 6:42 AM, < <mailto:redacted> wrot=:

I will call you."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 2
    assert {candidate.parsed_date for candidate in candidates} == {
        datetime(2011, 9, 10, 13, 13),
        datetime(2011, 9, 10, 6, 42),
    }
    assert all(candidate.severity == "medium" for candidate in candidates)


def test_compact_header_block_detected_without_forward_marker() -> None:
    body = """Context paragraph.

From: Jane Doe <jane@example.com>
Date: Monday, May 05, 2008 4:28 PM
To: John Smith <john@example.com>
Subject: Standalone block

Nested body."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "compact_header_block"
    assert candidates[0].parsed_date == datetime(2008, 5, 5, 16, 28)
    assert candidates[0].severity == "medium"
    assert "compact_header_block" in candidates[0].reason_codes


def test_sparse_forward_payload_header_block_detected() -> None:
    body = """Context.

Date: Thu, 09 Nov 2006 19:52:48
-0500

To: avid@mycingular.blackberry.net, dersh@law.harvard.edu

From: Mitch Webber <mwebber@law.harvard.edu>

Subject: Vicky Eiger memo

Bcc: mwebber@law.harvard.edu

Alan,
Nested body."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "compact_header_block"
    assert candidates[0].line_start == 3
    assert candidates[0].parsed_from == "Mitch Webber <mwebber@law.harvard.edu>"
    assert candidates[0].parsed_subject == "Vicky Eiger memo"
    assert candidates[0].parsed_date_raw == "Thu, 09 Nov 2006 19:52:48 -0500"


def test_repeated_mobile_signatures_are_low_supporting_evidence_only() -> None:
    body = """Short reply.
Sent from my iPhone

Older reply.
Sent via BlackBerry"""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    assert candidates[0].marker_type == "mobile_signature_boundary"
    assert candidates[0].severity == "low"
    assert "multiple_mobile_signatures" in candidates[0].reason_codes


def test_same_doc_matching_marks_likely_already_split() -> None:
    nested_body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Sent: 2011-02-01T11:45:00
To: Top Sender <top@example.com>
Subject: Already split

Nested body."""
    source = _message("row-1", "doc-1", body=nested_body, subject="Re: Already split")
    existing = _message(
        "row-2",
        "doc-1",
        body="Nested body.",
        sender="Jane Doe <jane@example.com>",
        subject="Already split",
        sent_at=datetime(2011, 2, 1, 11, 45),
        message_index=1,
    )

    rows = audit_document(_document("doc-1", source, existing))

    assert len(rows) == 1
    assert rows[0].likely_already_split is True
    assert rows[0].possible_missing_split is False
    assert rows[0].same_doc_match_count == 1
    assert "possibly_already_split_same_doc" in rows[0].reason_codes


def test_same_doc_matching_uses_short_exact_payload_without_source_marker_weight() -> None:
    nested_body = """Wrapper text.

-----Original Message-----
From: |(USANYS) ◄
Sent: 2021-04-10T03:16:00
To: (USANYS)
Subject:

Do you mind sending me the briefing and affidavits?

Sent from my iPhone

EFTA00071553"""
    source = _message(
        "row-1",
        "doc-short-exact",
        body=nested_body,
        subject="Fwd: Times v BOP Briefs and Affidavits",
        sent_at=datetime(2021, 4, 10, 8, 26, 20),
    )
    existing = _message(
        "row-2",
        "doc-short-exact",
        body="Do you mind sending me the briefing and affidavits?",
        sender="(USANYS)",
        subject=None,
        sent_at=datetime(2021, 4, 10, 3, 16),
        message_index=1,
    )

    rows = audit_document(_document("doc-short-exact", source, existing))

    assert len(rows) == 1
    assert rows[0].same_doc_match_count == 1
    assert rows[0].likely_already_split is True
    assert rows[0].possible_missing_split is False
    assert "candidate_short_payload_exact_match" in rows[0].same_doc_match_reasons
    assert "possibly_already_split_same_doc" in rows[0].reason_codes


def test_double_quoted_original_message_headers_match_already_split_row() -> None:
    nested_body = """Top reply.

>> Original Message
>> From: Jane Doe <jane@example.com>
>> Sent: 2011-02-01T11:45:00
>> To: Top Sender <top@example.com>
>> Subject: Already split
>>
>> Nested body."""
    source = _message("row-1", "doc-quoted", body=nested_body, subject="Re: Already split")
    existing = _message(
        "row-2",
        "doc-quoted",
        body="Nested body.",
        sender="Jane Doe <jane@example.com>",
        subject="Already split",
        sent_at=datetime(2011, 2, 1, 11, 45),
        message_index=1,
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-quoted",
            source,
            existing,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].marker_type == "explicit_original_message"
    assert rows[0].parsed_from == "Jane Doe <jane@example.com>"
    assert rows[0].parsed_subject == "Already split"
    assert rows[0].same_doc_match_count == 1
    assert rows[0].likely_already_split is True
    assert rows[0].possible_missing_split is False
    assert "compact_header_block" in rows[0].reason_codes
    assert "possibly_already_split_same_doc" in rows[0].reason_codes


def test_double_quoted_original_message_headers_do_not_expand_official_release_rows() -> None:
    body = """>> Original Message
>> From: Jane Doe <jane@example.com>
>> Sent: 2011-02-01T11:45:00
>> To: Top Sender <top@example.com>
>> Subject: Official release nested
>>
>> Nested body."""
    source = _message("row-1", "EFTA99999998", body=body, subject="Re: Official release nested")

    rows = audit_document(_document("EFTA99999998", source))

    assert len(rows) == 1
    assert rows[0].marker_type == "explicit_original_message"
    assert rows[0].severity == "low"
    assert rows[0].possible_missing_split is False
    assert "compact_header_block" not in rows[0].reason_codes


def test_single_row_document_with_two_header_blocks_is_possible_missing_split() -> None:
    body = """Top message.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: John Smith <john@example.com>
Subject: First nested

Middle context.

From: Alice Example <alice@example.com>
Date: 2011-01-31T10:01:00
To: Jane Doe <jane@example.com>
Subject: Second nested

Older context."""
    source = _message("row-1", "doc-2", body=body)

    rows = audit_document(_document("doc-2", source))

    assert len(rows) == 2
    assert {row.severity for row in rows} == {"high"}
    assert all(row.possible_missing_split for row in rows)
    assert all("multiple_header_blocks" in row.reason_codes for row in rows)
    assert all("single_row_doc" in row.reason_codes for row in rows)
    assert all("likely_missing_split" in row.reason_codes for row in rows)


def test_forwarded_leak_wrapper_header_block_is_not_missing_split_by_default() -> None:
    body = """Please see below.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Lesley Groff <lesley@example.com>
Subject: Project hello

Nested body."""
    source = _message(
        "row-1",
        "doc-forward-wrapper",
        body=body,
        subject="FW: Project hello",
        sender="Lesley Groff <lesley@example.com>",
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-forward-wrapper",
            source,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].severity == "low"
    assert rows[0].possible_missing_split is False
    assert "normal_forwarded_wrapper_context" in rows[0].reason_codes
    assert "likely_missing_split" not in rows[0].reason_codes


def test_marker_only_deep_quoted_eml_history_is_not_missing_split_by_default() -> None:
    body = """Current reply.

-----Original Message-----
From: Alice Example <alice@example.com>
Date: 2011-02-01T11:45:00
To: J. Epstein <jeeproject@yahoo.com>
Subject: First nested

First nested body.

-----Original Message-----
From: Bob Example <bob@example.com>
Date: 2011-01-31T10:01:00
To: Alice Example <alice@example.com>
Subject: Second nested

Second nested body.

>-----Original Message-----
>From: Carol Example <carol@example.com>
>
>Date: 2011-01-30T09:00:00
>To: Bob Example <bob@example.com>
>Subject: Deep quoted history
>
>Deep quoted body."""
    source = _message(
        "row-1",
        "doc-eml-quoted-history",
        body=body,
        subject="Re: First nested",
        sender="J. Epstein <jeeproject@yahoo.com>",
    )
    existing = _message(
        "row-2",
        "doc-eml-quoted-history",
        body="Another already grouped message.",
        subject="First nested",
        sender="Alice Example <alice@example.com>",
        sent_at=datetime(2011, 2, 1, 11, 45),
        message_index=1,
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-eml-quoted-history",
            source,
            existing,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    marker_only = [
        row for row in rows
        if row.marker_type == "explicit_original_message" and not row.header_labels
    ]
    assert len(marker_only) == 1
    assert marker_only[0].severity == "low"
    assert marker_only[0].possible_missing_split is False
    assert "eml_quoted_history_marker_only_context" in marker_only[0].reason_codes
    assert "likely_missing_split" not in marker_only[0].reason_codes


def test_forwarded_leak_wrapper_allows_long_wrapped_subject_truncation() -> None:
    body = """Please see below.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Lesley Groff <lesley@example.com>
Subject: Seminar on Deep Learning Friday 03/14 - FOR JEFFREY'S
ATTENTION

Nested body."""
    source = _message(
        "row-1",
        "doc-forward-wrapper-wrap",
        body=body,
        subject="FW: Seminar on Deep Learning Friday 03/14 - FOR JEFFREY'S ATTENTION",
        sender="Lesley Groff <lesley@example.com>",
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-forward-wrapper-wrap",
            source,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].severity == "low"
    assert rows[0].possible_missing_split is False
    assert "normal_forwarded_wrapper_context" in rows[0].reason_codes
    assert "likely_missing_split" not in rows[0].reason_codes


def test_forwarded_leak_wrapper_partial_subject_requires_substantial_prefix() -> None:
    body = """Please see below.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Lesley Groff <lesley@example.com>
Subject: Update

Nested body."""
    source = _message(
        "row-1",
        "doc-forward-wrapper-short",
        body=body,
        subject="FW: Update for Jeffrey",
        sender="Lesley Groff <lesley@example.com>",
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-forward-wrapper-short",
            source,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].possible_missing_split is True
    assert "normal_forwarded_wrapper_context" not in rows[0].reason_codes
    assert "likely_missing_split" in rows[0].reason_codes


def test_forwarded_leak_wrapper_keeps_empty_subject_exact_match_suppressed() -> None:
    body = """Please see below.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Lesley Groff <lesley@example.com>
Subject: (no subject)

Nested body."""
    source = _message(
        "row-1",
        "doc-forward-wrapper-empty-subject",
        body=body,
        subject="FW: (no subject)",
        sender="Lesley Groff <lesley@example.com>",
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-forward-wrapper-empty-subject",
            source,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].severity == "low"
    assert rows[0].possible_missing_split is False
    assert "normal_forwarded_wrapper_context" in rows[0].reason_codes


def test_re_forwarded_leak_wrapper_header_block_remains_missing_split_candidate() -> None:
    body = """Yes, please pay this.

----- Original Message -----
From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: J. Epstein <jeeproject@yahoo.com>
Subject: Fwd: Project hello

Nested body."""
    source = _message(
        "row-1",
        "doc-re-forward-wrapper",
        body=body,
        subject="Re: Fwd: Project hello",
        sender="J. Epstein <jeeproject@yahoo.com>",
    )

    rows = audit_document(
        _document_with_metadata(
            "doc-re-forward-wrapper",
            source,
            metadata={"email_drop_id": "yahoo_2", "account_email": "jeeproject@yahoo.com"},
        )
    )

    assert len(rows) == 1
    assert rows[0].severity == "high"
    assert rows[0].possible_missing_split is True
    assert "normal_forwarded_wrapper_context" not in rows[0].reason_codes
    assert "likely_missing_split" in rows[0].reason_codes


def test_official_release_forwarded_subject_header_block_remains_missing_split_candidate() -> None:
    body = """Please see below.

From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Lesley Groff <lesley@example.com>
Subject: Project hello

Nested body."""
    source = _message(
        "row-1",
        "EFTA99999999",
        body=body,
        subject="FW: Project hello",
        sender="Lesley Groff <lesley@example.com>",
    )

    rows = audit_document(_document("EFTA99999999", source))

    assert len(rows) == 1
    assert rows[0].severity == "medium"
    assert rows[0].possible_missing_split is True
    assert "normal_forwarded_wrapper_context" not in rows[0].reason_codes




def test_cluster_matching_marks_likely_split_elsewhere() -> None:
    nested_body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Sent: 2011-02-01T11:45:00
To: Top Sender <top@example.com>
Subject: Already split elsewhere

Nested body that also appears as its own row elsewhere."""
    source = _message("row-1", "doc-1", body=nested_body, subject="Re: Already split elsewhere")
    source_doc = _document("doc-1", source)
    existing_elsewhere = _message(
        "row-9",
        "doc-9",
        body="Nested body that also appears as its own row elsewhere.",
        sender="Jane Doe <jane@example.com>",
        subject="Already split elsewhere",
        sent_at=datetime(2011, 2, 1, 11, 45),
    )

    row = audit_document(source_doc)[0]
    with_cluster = row_with_cluster_evidence(
        row,
        source_doc,
        (_document("doc-9", existing_elsewhere),),
        LinkedClusterEntry(
            cluster_id="cluster-1",
            doc_id="doc-1",
            linked_doc_ids=("doc-1", "doc-9"),
            doc_count=2,
        ),
    )

    assert with_cluster.cluster_evidence_checked is True
    assert with_cluster.likely_split_elsewhere_in_cluster is True
    assert with_cluster.possible_missing_cluster_split is False
    assert with_cluster.same_cluster_match_count == 1
    assert with_cluster.cluster_match_doc_ids == ("doc-9",)
    assert with_cluster.cluster_match_summaries == (
        "doc-9 :: row-9 :: 2011-02-01T11:45:00 :: Jane Doe <jane@example.com> :: Already split elsewhere",
    )
    assert "possibly_already_split_same_cluster" in with_cluster.reason_codes


def test_load_linked_document_cluster_map(tmp_path) -> None:
    path = tmp_path / "clusters.csv"
    path.write_text(
        "cluster_id,doc_id,linked_doc_ids,doc_count\n"
        "cluster-1,doc-1,doc-1 | doc-2 | doc-3,3\n",
        encoding="utf-8",
    )

    entries = load_linked_document_cluster_map(path)

    assert entries["doc-1"].cluster_id == "cluster-1"
    assert entries["doc-1"].linked_doc_ids == ("doc-1", "doc-2", "doc-3")
    assert entries["doc-1"].doc_count == 3


def test_plain_body_yields_no_candidates() -> None:
    body = "Hello, just confirming lunch tomorrow. No quoted headers here."
    assert scan_nested_message_candidates(body) == ()


def test_csv_row_conversion_flattens_tuple_fields_consistently() -> None:
    row = NestedMessageAuditRow(
        doc_id="doc-1",
        row_id="row-1",
        message_index=0,
        source_sent_at=datetime(2011, 2, 2, 9, 0),
        source_sender="Top Sender <top@example.com>",
        source_subject="Top subject",
        source_body_len=100,
        candidate_index=0,
        marker_type="compact_header_block",
        line_start=2,
        line_end=5,
        parsed_from="Jane Doe <jane@example.com>",
        parsed_to="John Smith <john@example.com>",
        parsed_cc=None,
        parsed_date_raw="2011-02-01T11:45:00",
        parsed_date=datetime(2011, 2, 1, 11, 45),
        parsed_subject="Nested subject",
        parsed_message_ids=(),
        header_labels=("from", "date", "to", "subject"),
        evidence_score=3.5,
        severity="medium",
        reason_codes=("compact_header_block", "parsed_nested_date"),
        doc_message_count=1,
        same_doc_match_count=0,
        likely_already_split=False,
        possible_missing_split=True,
        snippet_before="before",
        snippet_after="after",
        body_fingerprint="abc123",
    )

    csv_row = row.to_csv_row()

    assert csv_row["jmail_url"] == "https://jmail.world/thread/doc-1?view=inbox"
    assert csv_row["source_key"] == "unknown"
    assert csv_row["source_family"] == "unknown"
    assert csv_row["reason_codes"] == "compact_header_block | parsed_nested_date"
    assert csv_row["header_labels"] == "from | date | to | subject"
    assert csv_row["parsed_date"] == "2011-02-01T11:45:00"
    assert csv_row["parsed_message_ids"] == ""
    assert csv_row["likely_already_split"] is False
    assert csv_row["cluster_match_doc_ids"] == ""
    assert csv_row["cluster_match_summaries"] == ""
    assert csv_row["cluster_match_jmail_urls"] == ""
    assert csv_row["cluster_evidence_checked"] is False


def test_audit_row_includes_document_source_metadata() -> None:
    body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Sent: 2011-02-01T11:45:00
To: John Smith <john@example.com>
Subject: Project hello

Nested body."""
    source = _message("row-1", "doc-source", body=body)

    rows = audit_document(
        _document_with_metadata(
            "doc-source",
            source,
            metadata={
                "document_source_key": "jeeproject_yahoo_leak",
                "account_email": "jeeproject@yahoo.com",
                "folder_path": "Inbox",
                "email_drop_id": "yahoo_2",
                "release_batch": 1,
            },
        )
    )

    assert rows[0].source_key == "jeeproject_yahoo_leak"
    assert rows[0].source_family == "leak"
    assert rows[0].account_email == "jeeproject@yahoo.com"
    assert rows[0].folder_path == "Inbox"
    assert rows[0].email_drop_id == "yahoo_2"
    assert rows[0].release_batch == 1


def test_public_jmail_thread_urls_follow_ui_routes() -> None:
    assert public_jmail_thread_url("HOUSE_OVERSIGHT_026304") == "https://jmail.world/thread/HOUSE_OVERSIGHT_026304"
    assert public_jmail_thread_url("EFTA01936285") == "https://jmail.world/thread/EFTA01936285?view=inbox"
    assert public_jmail_thread_url("c94481acdf0a176cead7592309477f48") == "https://jmail.world/thread/c94481acdf0a176cead7592309477f48?view=inbox"
    assert public_jmail_thread_id("abc123::sanitized:000") == "abc123"
    assert public_jmail_thread_url("abc123::sanitized:000") == "https://jmail.world/thread/abc123?view=inbox"


def test_nested_messages_cli_parser_smoke() -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "audit",
            "nested-messages",
            "--file",
            "emails.parquet",
            "--out",
            "out.csv",
            "--cluster-map",
            "maps/linked_document_clusters.jsonl",
            "--examples-out",
            "examples.md",
            "--source-key",
            "jeeproject_yahoo_leak",
            "--limit-per-source",
            "10",
            "--examples-per-source",
            "2",
        ]
    )

    assert args.command == "audit"
    assert args.audit_command == "nested-messages"
    assert args.file == "emails.parquet"
    assert args.out == "out.csv"
    assert args.cluster_map == "maps/linked_document_clusters.jsonl"
    assert args.examples_out == "examples.md"
    assert args.source_key == ["jeeproject_yahoo_leak"]
    assert args.limit_per_source == 10
    assert args.examples_per_source == 2
    assert args.func.__name__ == "_cmd_audit_nested_messages"


def test_explicit_doc_ids_are_deduped_before_audit_scan() -> None:
    class ExplodingSummaries:
        def distinct_doc_ids(self, **kwargs):
            raise AssertionError("explicit doc IDs should not query summary IDs")

    doc_ids = ["doc-1", "doc-2", "doc-1", "doc-3", "doc-2"]

    assert _resolve_target_doc_ids(ExplodingSummaries(), doc_ids=doc_ids, limit_docs=None) == [
        "doc-1",
        "doc-2",
        "doc-3",
    ]
    assert _resolve_target_doc_ids(ExplodingSummaries(), doc_ids=doc_ids, limit_docs=2) == ["doc-1", "doc-2"]


def test_message_id_header_is_parsed_as_exact_anchor_evidence() -> None:
    body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Top Sender <top@example.com>
Subject: Message id split
Message-ID: <abc.123@example.com>

Nested body with a stable exact id anchor."""
    source = _message("row-1", "doc-mid", body=body, subject="Re: Message id split")
    existing = _message(
        "row-2",
        "doc-mid",
        body="Message-ID: <abc.123@example.com>\n\nNested body with a stable exact id anchor.",
        sender="Jane Doe <jane@example.com>",
        subject="Message id split",
        sent_at=datetime(2011, 2, 1, 11, 45),
        message_index=1,
    )

    rows = audit_document(_document("doc-mid", source, existing))

    assert rows[0].parsed_message_ids == ("abc.123@example.com",)
    assert "nested_message_id_header" in rows[0].reason_codes
    assert "shared_message_id" in rows[0].same_doc_match_reasons
    assert rows[0].likely_already_split is True


def test_low_trust_confidentiality_context_is_downranked_for_review() -> None:
    body = """Top reply.

-----Original Message-----
From: Legal Notice <notice@example.com>
Date: 2011-02-01T11:45:00
To: Top Sender <top@example.com>
Subject: Notice

The information contained in this communication is confidential and may be attorney client privileged. Unauthorized use is prohibited. Copyright all rights reserved."""
    source = _message("row-1", "doc-lowtrust", body=body, subject="Notice wrapper")

    rows = audit_document(_document("doc-lowtrust", source))

    assert len(rows) == 1
    assert "low_trust_candidate_context" in rows[0].reason_codes
    assert "low_trust_confidentiality_disclaimer" in rows[0].reason_codes
    assert rows[0].severity != "high"


def test_cluster_matching_requires_nested_sender_identity_when_sender_is_known() -> None:
    body = """Top reply.

-----Original Message-----
From: Jane Doe <jane@example.com>
Date: 2011-02-01T11:45:00
To: Top Sender <top@example.com>
Subject: Shared compound chain

Nested body that also appears in a compound forwarded chain."""
    source = _message("row-1", "doc-cluster-strict", body=body, subject="Re: Shared compound chain")
    source_doc = _document("doc-cluster-strict", source)
    compound_elsewhere = _message(
        "row-9",
        "doc-elsewhere",
        body="Nested body that also appears in a compound forwarded chain.",
        sender="Different Person <different@example.com>",
        subject="Shared compound chain",
        sent_at=datetime(2011, 2, 1, 11, 45),
    )

    row = audit_document(source_doc)[0]
    with_cluster = row_with_cluster_evidence(
        row,
        source_doc,
        (_document("doc-elsewhere", compound_elsewhere),),
        LinkedClusterEntry(
            cluster_id="cluster-strict",
            doc_id="doc-cluster-strict",
            linked_doc_ids=("doc-cluster-strict", "doc-elsewhere"),
            doc_count=2,
        ),
    )

    assert with_cluster.same_cluster_match_count == 0
    assert with_cluster.likely_split_elsewhere_in_cluster is False
    assert with_cluster.possible_missing_cluster_split is True


def test_line_continued_redacted_on_wrote_marker_detected() -> None:
    body = """Thanks.

On Nov 13, 2018, at 3:42 PM.
wrote:
> Redacted prior note."""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.marker_type == "gmail_on_wrote"
    assert candidate.line_start == 3
    assert candidate.line_end == 4
    assert candidate.parsed_from is None
    assert candidate.parsed_date == datetime(2018, 11, 13, 15, 42)
    assert candidate.severity == "medium"
    assert "line_continued_on_wrote_marker" in candidate.reason_codes
    assert "redacted_sender_on_wrote_marker" in candidate.reason_codes


def test_blank_gap_line_continued_redacted_on_wrote_marker_detected() -> None:
    body = """sorry i missed you today

On Jan 15. 2019. at 4:54 PM.

wrote:

Rich,

Thank you for taking the time to speak to me today.
"""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.marker_type == "gmail_on_wrote"
    assert candidate.line_start == 3
    assert candidate.line_end == 5
    assert candidate.parsed_from is None
    assert candidate.parsed_date == datetime(2019, 1, 15, 16, 54)
    assert candidate.severity == "medium"
    assert "line_continued_on_wrote_marker" in candidate.reason_codes
    assert "redacted_sender_on_wrote_marker" in candidate.reason_codes


def test_mailto_tail_line_continued_on_wrote_marker_detected() -> None:
    body = """9 ok

<u>On Mon, Sep 13, 2010 at</u> 9:51 PM, <mailto
<mailtc > wro e:

Jeffrey,
Redacted person is asking if she can come later tomorrow.
"""

    candidates = scan_nested_message_candidates(body)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.marker_type == "gmail_on_wrote"
    assert candidate.line_start == 3
    assert candidate.line_end == 4
    assert candidate.parsed_from is None
    assert candidate.parsed_date == datetime(2010, 9, 13, 21, 51)
    assert candidate.severity == "medium"
    assert "line_continued_on_wrote_marker" in candidate.reason_codes
    assert "redacted_sender_on_wrote_marker" in candidate.reason_codes


def test_redacted_on_wrote_marker_is_possible_missing_split() -> None:
    body = """Reply from visible sender.

On Jan 15. 2019. at 4:54 PM. wrote:
> Redacted prior note."""
    source = _message(
        "row-redacted",
        "doc-redacted-on-wrote",
        body=body,
        sent_at=datetime(2019, 1, 16, 9, 0),
        subject="Re: redacted sender chain",
    )

    rows = audit_document(_document("doc-redacted-on-wrote", source))

    assert len(rows) == 1
    assert rows[0].marker_type == "gmail_on_wrote"
    assert rows[0].parsed_from is None
    assert rows[0].parsed_date == datetime(2019, 1, 15, 16, 54)
    assert rows[0].possible_missing_split is True
    assert "redacted_sender_on_wrote_marker" in rows[0].reason_codes
    assert "likely_missing_split" in rows[0].reason_codes

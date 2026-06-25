from __future__ import annotations

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.corpus.provenance import (
    classify_document_source,
    classify_source_metadata,
    document_has_subject_bucket_layout,
    should_explode_document,
    source_key_case_sql,
)


def _document(doc_id: str, *, account_email: str | None = None, email_drop_id: str | None = None, message_indexes=(0,)) -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=tuple(
            EmailMessage(
                row_id=f"row-{index}",
                doc_id=doc_id,
                message_index=message_index,
                sent_at=None,
                subject="subject",
                sender="sender@example.com",
                body="body",
                metadata={},
            )
            for index, message_index in enumerate(message_indexes)
        ),
        metadata={
            "account_email": account_email,
            "email_drop_id": email_drop_id,
        },
    )



def test_classify_source_metadata_efta() -> None:
    source = classify_source_metadata(doc_id="EFTA01234567")
    assert source.source_key == "doj_epstein_files_transparency_act"
    assert source.is_official_release is True
    assert source.doc_shape_is_trustworthy is True



def test_classify_source_metadata_doj_volume_efta_doc() -> None:
    source = classify_source_metadata(doc_id="vol00009-efta00083075-pdf")
    assert source.source_key == "doj_epstein_files_transparency_act"
    assert source.is_official_release is True
    assert source.doc_shape_is_trustworthy is True



def test_classify_source_metadata_house_oversight() -> None:
    source = classify_source_metadata(doc_id="HOUSE_OVERSIGHT_012345")
    assert source.source_key == "house_oversight_release"
    assert source.is_official_release is True
    assert source.is_leak is False



def test_classify_source_metadata_jeeproject_yahoo() -> None:
    source = classify_source_metadata(account_email="jeeproject@yahoo.com")
    assert source.source_key == "jeeproject_yahoo_leak"
    assert source.is_leak is True
    assert source.is_reconstructed_email is False
    assert source.doc_shape_is_trustworthy is False



def test_classify_source_metadata_ehud_barak_reconstructed() -> None:
    source = classify_source_metadata(email_drop_id="ehud_ddos_dropsite_1")
    assert source.source_key == "ehud_barak_reconstructed_leak"
    assert source.is_leak is True
    assert source.is_reconstructed_email is True
    assert source.doc_shape_is_trustworthy is False



def test_document_source_and_explode_for_subject_bucket() -> None:
    document = _document(
        "9ed3cf0dc144d9ef7df792bb2fa74c52",
        account_email="jeeproject@yahoo.com",
        email_drop_id="yahoo_2",
        message_indexes=(0, 0, 0),
    )
    source = classify_document_source(document)
    assert source.source_key == "jeeproject_yahoo_leak"
    assert document_has_subject_bucket_layout(document) is True
    assert should_explode_document(document) is True



def test_document_not_exploded_when_shape_looks_like_real_thread() -> None:
    document = _document(
        "9ed3cf0dc144d9ef7df792bb2fa74c52",
        account_email="jeeproject@yahoo.com",
        email_drop_id="yahoo_2",
        message_indexes=(0, 1, 2),
    )
    assert document_has_subject_bucket_layout(document) is False
    assert should_explode_document(document) is False



def test_source_key_case_sql_mentions_all_known_families() -> None:
    sql = source_key_case_sql()
    assert "house_oversight_release" in sql
    assert "doj_epstein_files_transparency_act" in sql
    assert "vol[0-9]+-efta[0-9]+-pdf" in sql
    assert "jeeproject_yahoo_leak" in sql
    assert "ehud_barak_reconstructed_leak" in sql

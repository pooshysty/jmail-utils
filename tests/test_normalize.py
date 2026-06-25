from __future__ import annotations

from jmail_utils.normalize.body import normalize_body, normalize_body_with_quote_markers, split_body_views
from jmail_utils.normalize.contacts import normalize_name_key, normalize_sender
from jmail_utils.normalize.subject import normalize_subject



def test_subject_prefixes_are_stripped() -> None:
    assert normalize_subject("Re: Fwd: RE: Nigeria") == "nigeria"



def test_sender_aliases_handle_common_ocr_variants() -> None:
    assert normalize_sender("Jeffrey Epstein <jeeyacation@gmail.com>") == "jeevacation@gmail.com"
    assert normalize_sender("jeffrey E. <jeevac=tion@gmail.com>") == "jeevacation@gmail.com"



def test_body_normalization_drops_common_boilerplate() -> None:
    text = """Hello there.\n\nThe information contained in this communication is confidential and intended only for the addressee.\nSent from my iPhone"""
    normalized = normalize_body(text)
    assert "hello there" in normalized
    assert "confidential" not in normalized
    assert "iphone" not in normalized


def test_body_normalization_drops_source_artifact_markers() -> None:
    text = """Please process the attached wire.

CONFIDENTIAL

DB-SDNY-0057569
SDNY_GM_00203753
EFTA01366063
EFTA_00115048
EFTA_R1_00122444
"""

    normalized = normalize_body(text)

    assert "please process the attached wire" in normalized
    assert "confidential" not in normalized
    assert "db sdny" not in normalized
    assert "sdny gm" not in normalized
    assert "efta" not in normalized


def test_quote_marked_body_views_drop_source_artifact_markers() -> None:
    text = """See below.

----- Original Message -----
From: Ameritrade New Accounts <newaccounts@tdameritrade.com>
Subject: The forms you recently requested

Please return the form.

CONFIDENTIAL
DB-SDNY-0057569\\nSDNY_GM_00203753\\nEFTA01366063
"""

    marked = normalize_body_with_quote_markers(text)
    views = split_body_views(marked)

    assert views.lead_in_text == "see below."
    assert "please return the form" in views.quoted_text
    assert "confidential" not in views.full_text
    assert "db sdny" not in views.full_text
    assert "sdny gm" not in views.full_text
    assert "efta" not in views.full_text


def test_body_normalization_preserves_alphanumeric_glued_source_marker_text() -> None:
    text = "Tracking URL: https://example.invalid/path/abcDB-SDNY-0057569\\nvalue"

    normalized = normalize_body(text)

    assert "abcdb sdny 0057569" in normalized



def test_normalize_name_key_reorders_comma_names_and_strips_incomplete_angle_blocks() -> None:
    assert normalize_name_key('"=Farkas, Jonathan" <█████████>') == 'jonathan farkas'
    assert normalize_name_key('Jonathan Farkas <j██████████') == 'jonathan farkas'


def test_normalize_name_key_strips_embedded_mailbox_fragments() -> None:
    assert normalize_name_key('Jeffrey Epstein <jeevacation@gmail.com>') == 'jeffrey epstein'
    assert normalize_name_key('The American Lawyer <bkarp@paulweiss.com>') == 'the american lawyer'

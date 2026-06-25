from __future__ import annotations

import pytest

from jmail_utils.corpus.participants import (
    parse_recipient_contacts,
    participant_term_keys,
    row_matches_participant_terms,
)


def test_parse_recipient_contacts_requires_json_list_of_strings() -> None:
    assert parse_recipient_contacts('["A Person <a@example.com>", ""]') == ("A Person <a@example.com>",)
    assert parse_recipient_contacts('["A Person <a@example.com>", null, ""]') == ("A Person <a@example.com>",)
    assert parse_recipient_contacts(None) == ()
    assert parse_recipient_contacts("") == ()

    with pytest.raises(ValueError, match="not valid JSON"):
        parse_recipient_contacts('["A Person"')

    with pytest.raises(ValueError, match="must be a JSON list"):
        parse_recipient_contacts('"A Person <a@example.com>"')

    with pytest.raises(ValueError, match="item 0 must be a string"):
        parse_recipient_contacts("[123]")


def test_participant_matching_fails_on_invalid_recipient_json() -> None:
    name_keys, email_keys = participant_term_keys(["A Person"])

    with pytest.raises(ValueError, match="not valid JSON"):
        row_matches_participant_terms(
            "Sender <sender@example.com>",
            '["A Person"',
            "[]",
            None,
            name_keys=name_keys,
            email_keys=email_keys,
        )

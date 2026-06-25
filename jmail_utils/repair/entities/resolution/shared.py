"""Shared constants and lookup-key helpers for resolved entity construction."""

from __future__ import annotations

from jmail_utils.core.artifacts import string_value
from jmail_utils.normalize.contacts import canonicalize_email_address

_MERGE_DECISIONS = {"merge_into_root", "subset_of", "same_entity"}
_CLEAR_LINK_DECISIONS = {"clear_link", "unlink"}


def _normalized_name_key(value: str) -> str:
    return string_value(value).casefold()



def _normalized_email_key(value: str) -> str:
    email = canonicalize_email_address(string_value(value))
    return string_value(email).casefold()

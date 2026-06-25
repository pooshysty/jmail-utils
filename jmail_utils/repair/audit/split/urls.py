"""Jmail URL formatting helpers for split-audit review rows."""

from __future__ import annotations

from datetime import datetime
import re
from urllib.parse import quote

JMAIL_THREAD_BASE_URL = "https://jmail.world/thread"
_SANITIZED_DOC_ID_RE = re.compile(r"^(?P<source>.+?)::sanitized:\d+$")


def public_jmail_thread_id(doc_id: str | None) -> str:
    """Return the public Jmail thread id for an audit doc id.

    Sanitized fragment ids are internal audit ids, so browser links should point
    at the original source document before the ``::sanitized:NNN`` suffix.
    """

    text = str(doc_id or "").strip()
    match = _SANITIZED_DOC_ID_RE.match(text)
    if match is not None:
        return match.group("source")
    return text


def public_jmail_thread_url(doc_id: str | None) -> str:
    """Return the browser URL for a corpus document/thread id."""

    thread_id = public_jmail_thread_id(doc_id)
    encoded = quote(thread_id, safe="")
    query = "" if thread_id.upper().startswith("HOUSE_OVERSIGHT_") else "?view=inbox"
    return f"{JMAIL_THREAD_BASE_URL}/{encoded}{query}"


def _datetime_to_text(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ""


__all__ = ["public_jmail_thread_id", "public_jmail_thread_url"]

"""Runtime document rendering helpers for search results."""

from __future__ import annotations

from jmail_utils.search.rendering.document import render_document
from jmail_utils.search.rendering.matching import dump_matching_documents

__all__ = ["dump_matching_documents", "render_document"]

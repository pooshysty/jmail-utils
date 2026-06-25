"""Normalization constants shared across helpers.

This module owns stopwords, redaction tokens, and quote markers used by normalization modules. It is consumed by body/contact/subject processing. It does not perform transformations itself."""

from __future__ import annotations

import re

_QUOTE_SEPARATOR_TOKEN = "qsepmarker"

_REDACTION_TOKEN = "redaction"

_REDaction_PATTERN = re.compile(r"█+")

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "cc", "for", "from",
    "fw", "fwd", "had", "has", "have", "he", "her", "him", "his", "http", "https", "i", "if", "in",
    "into", "is", "it", "its", "just", "let", "me", "message", "my", "not", "now", "of", "on", "or",
    "our", "out", "please", "pls", "qsepmarker", "re", "redaction", "reply", "sent", "she", "than",
    "that", "the", "their", "them", "then", "there", "they", "this", "to", "was", "were", "what",
    "when", "where", "which", "who", "will", "with", "www", "you", "your",
}

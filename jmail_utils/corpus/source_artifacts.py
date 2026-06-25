"""Detection and conservative removal of source/index markers in body text.

This module owns body-level source-artifact detection for leaked provenance/index
stamps such as DB-SDNY, EFTA, and SDNY_GM identifiers. It deliberately does not
decide nested-message split boundaries; callers should run nested-message
repair/audit as a separate stage after source artifacts have been extracted.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

# The boundary rule intentionally handles two separators:
#
# * normal non-alphanumeric boundaries, e.g. ``\nEFTA01366063``;
# * literal escaped-newline text from OCR/layout dumps, e.g.
#   ``SDNY_GM_00203753\\nEFTA01366063``.
#
# It rejects alphanumeric-glued tracking/URL fragments such as
# ``...-1EFTA_R1_00122444EFTA01791963...`` while still matching the strict
# source/index marker forms called out in the body-repair issue.
_SOURCE_ARTIFACT_MARKER_PATTERN = r"DB-SDNY-\d{5,}|EFTA_R1_?\d{3,}|EFTA_\d{5,}|EFTA\d{5,}|SDNY_GM_\d{5,}"

_SOURCE_ARTIFACT_MARKER_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])|(?<=\\n))"
    rf"(?P<marker>{_SOURCE_ARTIFACT_MARKER_PATTERN})"
    r"(?=$|[^A-Za-z0-9]|\\n)"
)

_SOURCE_ARTIFACT_LINE_RE = re.compile(
    rf"(?m)^[ \t]*(?:{_SOURCE_ARTIFACT_MARKER_PATTERN})[ \t]*$"
)

_SOURCE_ARTIFACT_CONFIDENTIAL_FOOTER_RE = re.compile(
    rf"(?im)^[ \t]*confidential[ \t]*(?:\n[ \t]*)+(?=(?:{_SOURCE_ARTIFACT_MARKER_PATTERN})[ \t]*(?:\n|\\n|$))"
)

_ESCAPED_NEWLINE_CONFIDENTIAL_FOOTER_RE = re.compile(
    rf"(?i)(?P<prefix>^|\\n)confidential\\n(?={_SOURCE_ARTIFACT_MARKER_PATTERN}(?:\n|\\n|$))"
)

_ESCAPED_NEWLINE_MARKER_RUN_RE = re.compile(
    rf"(?:^|\\n)(?:{_SOURCE_ARTIFACT_MARKER_PATTERN})(?=\\n|$)"
)


@dataclass(frozen=True)
class SourceArtifactMarker:
    """A strict source/index marker found in body text."""

    marker: str
    marker_type: str
    start: int
    end: int
    separator_style: str
    context_before: str
    context_after: str


@dataclass(frozen=True)
class SourceArtifactRepairResult:
    """Result of extracting source/index markers from body text."""

    raw_body: str
    cleaned_body: str
    markers: tuple[SourceArtifactMarker, ...]

    @property
    def changed(self) -> bool:
        return self.cleaned_body != self.raw_body


def classify_source_artifact_marker(marker: str) -> str:
    """Return a stable marker family name for a strict source/index marker."""

    text = str(marker or "")
    if text.startswith("DB-SDNY-"):
        return "db_sdny"
    if text.startswith("SDNY_GM_"):
        return "sdny_gm"
    if text.startswith("EFTA_R1"):
        return "efta_r1"
    if text.startswith("EFTA_"):
        return "efta_underscore"
    if text.startswith("EFTA"):
        return "efta"
    return "unknown"


def iter_source_artifact_markers(body: str | None, *, context_chars: int = 80) -> Iterable[SourceArtifactMarker]:
    """Yield strict source/index markers found in ``body``.

    A literal ``\\n`` sequence immediately before or after the marker is treated
    as a separator because some OCR/layout rows preserve escaped newlines inside
    ``content_markdown``. Alphanumeric-glued markers are ignored to avoid a known
    tracking-URL false-positive class.
    """

    text = str(body or "")
    for match in _SOURCE_ARTIFACT_MARKER_RE.finditer(text):
        marker = match.group("marker")
        before = text[max(0, match.start() - context_chars) : match.start()]
        after = text[match.end() : min(len(text), match.end() + context_chars)]
        separator_style = "escaped_newline" if before.endswith(r"\n") or after.startswith(r"\n") else "normal_boundary"
        yield SourceArtifactMarker(
            marker=marker,
            marker_type=classify_source_artifact_marker(marker),
            start=match.start("marker"),
            end=match.end("marker"),
            separator_style=separator_style,
            context_before=before,
            context_after=after,
        )


def detect_source_artifact_markers(body: str | None, *, context_chars: int = 80) -> tuple[SourceArtifactMarker, ...]:
    """Return strict source/index markers found in ``body``."""

    return tuple(iter_source_artifact_markers(body, context_chars=context_chars))


def remove_source_artifact_markers(body: str | None) -> str:
    """Return ``body`` with strict source/index markers removed.

    The cleanup is intentionally conservative. It removes standalone marker lines
    first, then marker tokens that sit after escaped-newline separators. It does
    not remove arbitrary text around the marker or attempt nested-message splits.
    """

    text = str(body or "")
    if not text:
        return ""
    cleaned = _SOURCE_ARTIFACT_CONFIDENTIAL_FOOTER_RE.sub("", text)
    cleaned = _ESCAPED_NEWLINE_CONFIDENTIAL_FOOTER_RE.sub(lambda match: match.group("prefix"), cleaned)
    cleaned = _SOURCE_ARTIFACT_LINE_RE.sub("", cleaned)
    cleaned = _ESCAPED_NEWLINE_MARKER_RUN_RE.sub("", cleaned)
    cleaned = _SOURCE_ARTIFACT_MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"(?:\\n){3,}", r"\n\n", cleaned)
    return cleaned.strip()


def repair_source_artifacts(body: str | None) -> SourceArtifactRepairResult:
    """Extract source/index markers and return raw/cleaned body views."""

    raw_body = str(body or "")
    markers = detect_source_artifact_markers(raw_body)
    if not markers:
        return SourceArtifactRepairResult(raw_body=raw_body, cleaned_body=raw_body, markers=())
    return SourceArtifactRepairResult(
        raw_body=raw_body,
        cleaned_body=remove_source_artifact_markers(raw_body),
        markers=markers,
    )


__all__ = [name for name in globals() if not name.startswith("_")]

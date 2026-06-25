"""Repair-side cluster result data models.

This module owns lightweight immutable containers for message/document cluster outputs. It is consumed by repair clustering and audit code. It does not implement matching or IO."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from jmail_utils.core.models import EmailDocument, EmailMessage


@dataclass(frozen=True)
class MessageCluster:
    """A group of message rows considered to represent the same canonical email."""

    message_keys: tuple[str, ...]
    representative: EmailMessage
    members: tuple[EmailMessage, ...]


@dataclass(frozen=True)
class MergedDocument:
    """A merged thread assembled from one or more related source documents."""

    doc_ids: tuple[str, ...]
    messages: tuple[EmailMessage, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentCluster:
    """A related-document cluster with its merged thread representation."""

    doc_ids: tuple[str, ...]
    documents: tuple[EmailDocument, ...]
    merged: MergedDocument

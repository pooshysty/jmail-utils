"""Core email corpus data models.

This module owns EmailMessage and EmailDocument containers plus ordering helpers. It consumes primitive row values from corpus access. It does not normalize, search, or cluster by itself."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class EmailMessage:
    """A single parsed email row from the corpus."""

    row_id: str | None
    doc_id: str
    message_index: int | None
    sent_at: datetime | None
    subject: str | None
    sender: str | None
    body: str
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EmailDocument:
    """A published Jmail document or thread, identified by ``doc_id``."""

    doc_id: str
    messages: tuple[EmailMessage, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def earliest_sent_at(self) -> datetime | None:
        dates = [message.sent_at for message in self.messages if message.sent_at is not None]
        return min(dates) if dates else None

    @property
    def latest_sent_at(self) -> datetime | None:
        dates = [message.sent_at for message in self.messages if message.sent_at is not None]
        return max(dates) if dates else None

    @property
    def subjects(self) -> tuple[str, ...]:
        return tuple(message.subject or "" for message in self.messages if message.subject)

    @property
    def senders(self) -> tuple[str, ...]:
        return tuple(message.sender or "" for message in self.messages if message.sender)


def sort_messages(messages: Sequence[EmailMessage]) -> tuple[EmailMessage, ...]:
    """Return messages in stable chronological/message-index/row-id order."""

    return tuple(
        sorted(
            messages,
            key=lambda message: (
                message.sent_at.isoformat() if message.sent_at is not None else "",
                message.message_index if message.message_index is not None else -1,
                message.row_id or "",
            ),
        )
    )

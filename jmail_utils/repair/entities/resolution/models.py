"""Data containers for resolved participant entity construction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True)
class NameReviewState:
    anchor_decisions: dict[str, str]
    variant_decisions: dict[tuple[str, str], str]

    @property
    def approved_groups(self) -> set[str]:
        return {group_id for group_id, decision in self.anchor_decisions.items() if decision == "confirm_anchor"}


@dataclass(frozen=True)
class _GroupSummaryIndex:
    by_group_id: dict[str, Mapping[str, object]]
    by_name: dict[str, list[str]]
    by_email: dict[str, list[str]]
    by_name_email: dict[tuple[str, str], list[str]]


@dataclass(frozen=True)
class SafeAliasBuildReport:
    input_row_count: int
    added_email_aliases: int
    added_sender_aliases: int
    rejected_conflicting_email_aliases: int
    rejected_conflicting_sender_aliases: int
    rejected_unsafe_email_aliases: int
    rejected_unsafe_sender_aliases: int
    rejected_low_support_email_aliases: int = 0
    rejected_low_support_sender_aliases: int = 0

    def to_row(self) -> dict[str, int]:
        return {
            "input_row_count": self.input_row_count,
            "added_email_aliases": self.added_email_aliases,
            "added_sender_aliases": self.added_sender_aliases,
            "rejected_conflicting_email_aliases": self.rejected_conflicting_email_aliases,
            "rejected_conflicting_sender_aliases": self.rejected_conflicting_sender_aliases,
            "rejected_unsafe_email_aliases": self.rejected_unsafe_email_aliases,
            "rejected_unsafe_sender_aliases": self.rejected_unsafe_sender_aliases,
            "rejected_low_support_email_aliases": self.rejected_low_support_email_aliases,
            "rejected_low_support_sender_aliases": self.rejected_low_support_sender_aliases,
        }

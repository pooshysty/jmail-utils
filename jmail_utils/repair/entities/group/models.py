"""Data containers for participant entity grouping."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True)
class ParsedContact:
    raw_contact: str
    display_name: str | None
    normalized_name: str
    raw_email: str | None
    canonical_email: str | None


@dataclass(frozen=True)
class ResolvedContact:
    canonical_name: str
    confidence_bucket: str
    confidence_score: float
    evidence: str
    matched_via_email: bool


@dataclass(frozen=True)
class EmailRegistryEntry:
    email: str
    canonical_name: str | None
    status: str
    total_occurrences: int
    distinct_name_count: int
    top_name_share: float
    top_names: tuple[str, ...]


@dataclass(frozen=True)
class _CandidateName:
    key: str
    display: str
    occurrences: int


class CandidateIndex:
    """Lookup index for canonical-name candidates used by contact resolution."""

    def __init__(self, candidates: Mapping[str, _CandidateName]) -> None:
        self.candidates = dict(candidates)
        self.by_last: dict[str, list[_CandidateName]] = defaultdict(list)
        self.by_last_prefix2: dict[str, list[_CandidateName]] = defaultdict(list)
        for candidate in candidates.values():
            tokens = candidate.key.split()
            if not tokens:
                continue
            last = tokens[-1]
            self.by_last[last].append(candidate)
            self.by_last_prefix2[last[:2]].append(candidate)

    def lookup_pool(self, name_key: str) -> list[_CandidateName]:
        tokens = name_key.split()
        if not tokens:
            return []
        last = tokens[-1]
        pool: dict[str, _CandidateName] = {}
        for candidate in self.by_last.get(last, ()):  # exact last-name bucket
            pool[candidate.key] = candidate
        if len(last) >= 2:
            for candidate in self.by_last_prefix2.get(last[:2], ()):  # truncated surname bucket
                pool[candidate.key] = candidate
        return list(pool.values())

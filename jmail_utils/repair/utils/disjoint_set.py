"""Repair-side disjoint-set data structure.

This module owns union/find bookkeeping shared by repair clustering and entity
resolution. It consumes hashable item ids and returns deterministic components. It
does not encode any email-specific merge policy."""

from __future__ import annotations

from collections import defaultdict
from typing import DefaultDict, Generic, Hashable, Iterable, TypeVar

T = TypeVar("T", bound=Hashable)


class DisjointSet(Generic[T]):
    """Union-find / disjoint-set with path compression and union by rank."""

    def __init__(self, items: Iterable[T]) -> None:
        self._parent: dict[T, T] = {item: item for item in items}
        self._rank: dict[T, int] = {item: 0 for item in self._parent}

    def find(self, item: T) -> T:
        parent = self._parent[item]
        if parent != item:
            self._parent[item] = self.find(parent)
        return self._parent[item]

    def union(self, left: T, right: T) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return
        left_rank = self._rank[left_root]
        right_rank = self._rank[right_root]
        if left_rank < right_rank:
            self._parent[left_root] = right_root
        elif left_rank > right_rank:
            self._parent[right_root] = left_root
        else:
            self._parent[right_root] = left_root
            self._rank[left_root] += 1

    def groups(self) -> dict[T, list[T]]:
        grouped: DefaultDict[T, list[T]] = defaultdict(list)
        for item in self._parent:
            grouped[self.find(item)].append(item)
        return dict(grouped)

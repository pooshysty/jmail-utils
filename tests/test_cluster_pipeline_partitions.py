from __future__ import annotations

from jmail_utils.repair.cluster.pipeline.partitions import filter_partitions, partition_pair_upper_bound


def test_partition_pair_upper_bound_sums_per_partition_pairs() -> None:
    assert partition_pair_upper_bound([1, 2, 3, 10]) == 0 + 1 + 3 + 45


def test_filter_partitions_applies_min_size_before_limit() -> None:
    partitions = (
        ("a",),
        ("b", "c", "d"),
        ("e", "f"),
        ("g",),
    )

    assert filter_partitions(partitions, min_partition_size=2, max_partitions=1) == (("b", "c", "d"),)


def test_filter_partitions_preserves_order_without_limit() -> None:
    partitions = (
        ("a", "b"),
        ("c",),
        ("d", "e", "f"),
    )

    assert filter_partitions(partitions) == partitions

"""Unit tests for Reciprocal Rank Fusion (RRF) merge algorithm."""

import math

import pytest

from app.domain.rrf import rrf_merge


def test_hand_computed_score_ranks_1_and_3() -> None:
    """An item in both lists at ranks 1 and 3 scores 1/61 + 1/63."""
    list_1 = ["doc_a", "doc_b"]
    list_2 = ["doc_c", "doc_d", "doc_a"]

    merged = rrf_merge([list_1, list_2], k=60)

    # doc_a has rank 1 in list_1 (score 1/61), rank 3 in list_2 (score 1/63)
    expected_score = (1.0 / 61.0) + (1.0 / 63.0)
    assert merged[0][0] == "doc_a"
    assert math.isclose(merged[0][1], expected_score, rel_tol=1e-9)


def test_ties_broken_by_best_rank() -> None:
    """Ties with identical scores are broken by best (lowest) rank in any list."""
    # With k=1:
    # item_x: rank 1 (list_2) + rank 5 (list_3) = 1/2 + 1/6 = 2/3 (best rank 1)
    # item_y: rank 2 (list_1) + rank 2 (list_2) = 1/3 + 1/3 = 2/3 (best rank 2)
    # y is seen in list_1 first, but x has best rank 1 < 2, so x wins tiebreak.
    list_1 = ["filler_1", "item_y"]
    list_2 = ["item_x", "item_y"]
    list_3 = ["filler_1", "filler_2", "filler_3", "filler_4", "item_x"]

    merged = rrf_merge([list_1, list_2, list_3], k=1)

    items = [item for item, _ in merged]
    assert items.index("item_x") < items.index("item_y")
    score_x = dict(merged)["item_x"]
    score_y = dict(merged)["item_y"]
    assert math.isclose(score_x, 2.0 / 3.0, rel_tol=1e-9)
    assert math.isclose(score_y, 2.0 / 3.0, rel_tol=1e-9)


def test_ties_broken_by_first_appearance() -> None:
    """Ties with identical scores and identical best ranks are broken by first appearance."""
    list_1 = ["item_a", "item_b"]
    list_2 = ["item_c", "item_d"]

    merged = rrf_merge([list_1, list_2], k=60)

    # item_a and item_c both have score 1/61 and best rank 1 -> item_a seen first
    # item_b and item_d both have score 1/62 and best rank 2 -> item_b seen first
    assert merged[0] == ("item_a", 1.0 / 61.0)
    assert merged[1] == ("item_c", 1.0 / 61.0)
    assert merged[2] == ("item_b", 1.0 / 62.0)
    assert merged[3] == ("item_d", 1.0 / 62.0)


def test_one_empty_list() -> None:
    """Merging when one list is empty returns items from the non-empty list."""
    merged = rrf_merge([["item_a", "item_b"], []], k=60)
    assert merged == [("item_a", 1.0 / 61.0), ("item_b", 1.0 / 62.0)]

    assert rrf_merge([[], []]) == []
    assert rrf_merge([]) == []


def test_three_lists() -> None:
    """Merging three lists calculates additive RRF scores correctly."""
    list_1 = ["item_a", "item_b"]
    list_2 = ["item_b", "item_c"]
    list_3 = ["item_a", "item_c"]

    merged = rrf_merge([list_1, list_2, list_3], k=60)

    # item_a: rank 1 (list_1) + rank 1 (list_3) = 2/61
    # item_b: rank 2 (list_1) + rank 1 (list_2) = 1/62 + 1/61
    # item_c: rank 2 (list_2) + rank 2 (list_3) = 2/62
    score_a = 2.0 / 61.0
    score_b = (1.0 / 62.0) + (1.0 / 61.0)
    score_c = 2.0 / 62.0

    assert [item for item, _ in merged] == ["item_a", "item_b", "item_c"]
    assert math.isclose(merged[0][1], score_a, rel_tol=1e-9)
    assert math.isclose(merged[1][1], score_b, rel_tol=1e-9)
    assert math.isclose(merged[2][1], score_c, rel_tol=1e-9)


def test_negative_k_raises() -> None:
    """A negative k constant raises ValueError."""
    with pytest.raises(ValueError, match="non-negative"):
        rrf_merge([["item_a"]], k=-1)

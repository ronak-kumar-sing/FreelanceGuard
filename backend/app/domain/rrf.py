"""Reciprocal Rank Fusion (RRF) algorithm for merging ranked search results."""

from collections.abc import Sequence


def rrf_merge[T](ranked_lists: Sequence[Sequence[T]], *, k: int = 60) -> list[tuple[T, float]]:
    """Merge multiple ranked lists of items using Reciprocal Rank Fusion.

    Score for each item is sum(1 / (k + rank)) across all lists where it appears.
    Rank starts at 1. Ties are broken first by the best (lowest) rank in any list,
    then by first appearance order across the input lists.

    Args:
        ranked_lists: Sequence of ranked sequences of items.
        k: Smoothing constant (default 60, per Cormack et al.).

    Returns:
        List of (item, score) tuples sorted by score descending, with ties broken.
    """
    if k < 0:
        raise ValueError("RRF constant k must be non-negative")

    scores: dict[T, float] = {}
    best_ranks: dict[T, int] = {}
    first_seen: dict[T, int] = {}
    seen_counter = 0

    for ranked_list in ranked_lists:
        seen_in_this_list: set[T] = set()
        for rank, item in enumerate(ranked_list, start=1):
            if item in seen_in_this_list:
                continue
            seen_in_this_list.add(item)

            if item not in first_seen:
                first_seen[item] = seen_counter
                seen_counter += 1
                best_ranks[item] = rank
            else:
                if rank < best_ranks[item]:
                    best_ranks[item] = rank

            scores[item] = scores.get(item, 0.0) + (1.0 / (k + rank))

    items = list(scores.keys())
    items.sort(key=lambda item: (-scores[item], best_ranks[item], first_seen[item]))

    return [(item, scores[item]) for item in items]

"""Unit tests for the in-memory sliding-window rate limiter."""

import pytest

from app.services.rate_limit import SlidingWindowLimiter


def test_allows_limit_hits_then_blocks() -> None:
    """Limiter allows up to limit hits and returns retry-after seconds once full."""
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60.0)

    assert limiter.hit("ip-1", 100.0) is None
    assert limiter.hit("ip-1", 110.0) is None
    assert limiter.hit("ip-1", 120.0) is None

    retry_after = limiter.hit("ip-1", 125.0)
    assert retry_after == pytest.approx(35.0)


def test_allows_again_after_window() -> None:
    """Expired timestamps leave the window and allow new requests."""
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60.0)

    assert limiter.hit("ip-1", 10.0) is None
    assert limiter.hit("ip-1", 30.0) is None
    assert limiter.hit("ip-1", 50.0) == pytest.approx(20.0)

    # First timestamp (10.0) expires at 70.0; one slot opens up.
    assert limiter.hit("ip-1", 70.0) is None
    # Still blocked until 30.0 expires at 90.0.
    assert limiter.hit("ip-1", 75.0) == pytest.approx(15.0)
    assert limiter.hit("ip-1", 90.0) is None


def test_keys_are_independent() -> None:
    """Rate limit buckets do not interfere across distinct keys."""
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60.0)

    assert limiter.hit("user-a", 1.0) is None
    assert limiter.hit("user-a", 2.0) is None
    assert limiter.hit("user-a", 3.0) is not None

    assert limiter.hit("user-b", 3.0) is None
    assert limiter.hit("user-b", 4.0) is None
    assert limiter.hit("user-b", 5.0) is not None


def test_empty_keys_are_removed() -> None:
    """Keys whose timestamps have all expired are removed from internal storage."""
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60.0)

    assert limiter.hit("stale-key", 0.0) is None
    assert "stale-key" in limiter._hits

    assert limiter.hit("active-key", 60.0) is None
    assert "stale-key" not in limiter._hits
    assert list(limiter._hits.keys()) == ["active-key"]

from ratelimit import RatePolicy, SlidingWindowLimiter


def test_denies_burst_within_active_window() -> None:
    limiter = SlidingWindowLimiter(RatePolicy(max_requests=2, window_seconds=10.0))
    assert limiter.check_and_consume("client-a", now=1.0).allowed is True
    assert limiter.check_and_consume("client-a", now=3.0).allowed is True
    denied = limiter.check_and_consume("client-a", now=4.0)
    assert denied.allowed is False
    assert denied.retry_after == 7.0


def test_allows_request_at_exact_window_boundary() -> None:
    limiter = SlidingWindowLimiter(RatePolicy(max_requests=3, window_seconds=10.0))
    assert limiter.check_and_consume("client-b", now=0.0).allowed is True
    assert limiter.check_and_consume("client-b", now=2.0).allowed is True
    assert limiter.check_and_consume("client-b", now=5.0).allowed is True

    at_ten = limiter.check_and_consume("client-b", now=10.0)
    assert at_ten.allowed is True
    assert at_ten.remaining == 0
    assert at_ten.retry_after == 0.0

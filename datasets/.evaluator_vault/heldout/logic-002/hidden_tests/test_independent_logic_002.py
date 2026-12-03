from ratelimit import RatePolicy, SlidingWindowLimiter


def test_just_before_boundary_still_denied_with_positive_retry_after() -> None:
    limiter = SlidingWindowLimiter(RatePolicy(max_requests=2, window_seconds=5.0))
    assert limiter.check_and_consume("k1", now=10.0).allowed is True
    assert limiter.check_and_consume("k1", now=12.0).allowed is True

    just_before = limiter.check_and_consume("k1", now=14.9)
    assert just_before.allowed is False
    assert just_before.retry_after == 0.1

    at_exact = limiter.check_and_consume("k1", now=15.0)
    assert at_exact.allowed is True
    assert at_exact.remaining == 0


def test_denied_request_never_consumes_slot() -> None:
    limiter = SlidingWindowLimiter(RatePolicy(max_requests=1, window_seconds=10.0))
    assert limiter.check_and_consume("k2", now=0.0).allowed is True
    for probe_t in (1.0, 5.0, 9.5):
        assert limiter.check_and_consume("k2", now=probe_t).allowed is False
    assert limiter.check_and_consume("k2", now=10.0).allowed is True


def test_simultaneous_timestamps_at_boundary_all_expire_together() -> None:
    limiter = SlidingWindowLimiter(RatePolicy(max_requests=3, window_seconds=4.0))
    for _ in range(3):
        assert limiter.check_and_consume("burst", now=2.0).allowed is True
    assert limiter.check_and_consume("burst", now=5.99).allowed is False

    res = limiter.check_and_consume("burst", now=6.0)
    assert res.allowed is True
    assert res.remaining == 2

from __future__ import annotations

from app.services.rate_limit import RateLimiter


class Tick:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_blocks() -> None:
    clock = Tick()
    limiter = RateLimiter(limit=2, window=60, monotonic=clock)

    assert limiter.check("1.2.3.4") is None
    assert limiter.check("1.2.3.4") is None
    retry_after = limiter.check("1.2.3.4")

    assert retry_after == 60


def test_window_slides() -> None:
    clock = Tick()
    limiter = RateLimiter(limit=1, window=60, monotonic=clock)
    limiter.check("ip")

    clock.now += 30
    assert limiter.check("ip") == 30
    clock.now += 31
    assert limiter.check("ip") is None


def test_clients_are_independent() -> None:
    limiter = RateLimiter(limit=1, window=60, monotonic=Tick())

    assert limiter.check("a") is None
    assert limiter.check("b") is None

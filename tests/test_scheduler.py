from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta

from token_limits.model import (
    AuthError,
    ProviderUnavailableError,
    RateLimitError,
    Snapshot,
    Window,
)
from token_limits.providers.base import Provider
from token_limits.scheduler import MIN_REFRESH_INTERVAL, ProviderState, Scheduler


class FakeProvider(Provider):
    def __init__(
        self,
        provider_id: str,
        behavior,
    ) -> None:
        self.id = provider_id
        self.name = provider_id.title()
        self.mark = provider_id[0].upper()
        self._behavior = behavior
        self.calls = 0

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        self.calls += 1
        return self._behavior(self.calls)


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_interval_enforces_minimum_one_minute() -> None:
    sched = Scheduler([], interval_seconds=10.0)
    assert sched.interval_seconds == MIN_REFRESH_INTERVAL

    sched.set_interval(5.0)
    assert sched.interval_seconds == MIN_REFRESH_INTERVAL

    sched.set_interval(300.0)
    assert sched.interval_seconds == 300.0


def test_timeout_isolates_slow_provider() -> None:
    release_slow = threading.Event()
    fast = FakeProvider(
        "fast",
        lambda _: Snapshot("fast", (Window("5-hour", 35.0),)),
    )

    def slow_fetch(_: int) -> Snapshot:
        release_slow.wait(timeout=2.0)
        return Snapshot("slow", (Window("5-hour", 10.0),))

    slow = FakeProvider("slow", slow_fetch)

    sched = Scheduler([fast, slow], timeout_seconds=0.15)
    t0 = time.monotonic()
    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    elapsed = time.monotonic() - t0
    release_slow.set()

    assert elapsed < 1.0
    fast_state = sched.get_state("fast")
    slow_state = sched.get_state("slow")
    assert fast_state is not None and fast_state.snapshot is not None
    assert fast_state.snapshot.windows[0].used_percent == 35.0
    assert fast_state.error is None

    assert slow_state is not None
    assert slow_state.snapshot is None
    assert slow_state.stale is False
    assert slow_state.error is not None and "Timed out" in slow_state.error


def test_rate_limit_applies_backoff_for_automatic_refreshes() -> None:
    clock = FakeClock(datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC))

    def rate_limited(call: int) -> Snapshot:
        if call <= 2:
            raise RateLimitError("HTTP 429 Too Many Requests", retry_after=120.0)
        return Snapshot("rl", (Window("5-hour", 42.0),), fetched_at=clock())

    provider = FakeProvider("rl", rate_limited)
    sched = Scheduler([provider], interval_seconds=300.0, clock=clock)

    # First automatic refresh -> rate limited -> backoff = max(300*2, 120) = 600s
    sched.refresh_due()
    assert sched.wait_idle(timeout=2.0)
    state = sched.get_state("rl")
    assert state is not None
    assert state.consecutive_rate_limits == 1
    assert state.backoff_until == clock() + timedelta(seconds=600.0)
    assert provider.calls == 1

    # Advancing by regular interval (300s) should NOT trigger automatic fetch
    clock.advance(300.0)
    assert sched.refresh_due() == []
    assert provider.calls == 1

    # Advancing past 600s triggers second fetch -> second rate limit -> 1200s backoff
    clock.advance(301.0)
    assert sched.refresh_due() == ["rl"]
    assert sched.wait_idle(timeout=2.0)
    state = sched.get_state("rl")
    assert state is not None
    assert state.consecutive_rate_limits == 2
    assert state.backoff_until == clock() + timedelta(seconds=1200.0)

    # Manual refresh bypasses backoff and succeeds, resetting streak
    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    state = sched.get_state("rl")
    assert state is not None
    assert state.consecutive_rate_limits == 0
    assert state.backoff_until is None
    assert state.snapshot is not None
    assert state.snapshot.windows[0].used_percent == 42.0


def test_failure_after_success_marks_snapshot_stale() -> None:
    clock = FakeClock(datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC))

    def flaky(call: int) -> Snapshot:
        if call == 1:
            return Snapshot(
                "flaky",
                (Window("5-hour", 55.0), Window("Weekly", 72.0)),
                fetched_at=clock(),
            )
        raise AuthError("Token expired; run `claude` to sign in again")

    provider = FakeProvider("flaky", flaky)
    updates: list[ProviderState] = []
    sched = Scheduler(
        [provider],
        clock=clock,
        on_update=lambda _pid, st: updates.append(st),
    )

    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    first = sched.get_state("flaky")
    assert first is not None and first.snapshot is not None
    assert first.stale is False
    first_fetched_at = first.snapshot.fetched_at

    clock.advance(600.0)
    sched.refresh_due()
    assert sched.wait_idle(timeout=2.0)
    second = sched.get_state("flaky")
    assert second is not None
    assert second.stale is True
    assert second.error == "Token expired; run `claude` to sign in again"
    assert second.snapshot is not None
    assert second.snapshot.stale is True
    assert second.snapshot.fetched_at == first_fetched_at
    assert second.last_success_at == first_fetched_at
    assert [w.used_percent for w in second.snapshot.windows] == [55.0, 72.0]
    assert len(updates) >= 2


def test_removing_provider_stops_fetching_and_drops_state() -> None:
    p1 = FakeProvider("a", lambda _: Snapshot("a", (Window("W", 20.0),)))
    p2 = FakeProvider("b", lambda _: Snapshot("b", (Window("W", 30.0),)))
    sched = Scheduler([p1, p2])

    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    assert set(sched.get_all_states()) == {"a", "b"}

    sched.set_providers([p1])
    assert set(sched.get_all_states()) == {"a"}
    assert sched.refresh_now() == ["a"]
    assert sched.wait_idle(timeout=2.0)
    assert p1.calls == 2
    assert p2.calls == 1


def test_unexpected_exception_does_not_leak_raw_message() -> None:
    def boom(_: int) -> Snapshot:
        raise RuntimeError("secret-token-xyz-123")

    p = FakeProvider("oops", boom)
    sched = Scheduler([p])
    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    state = sched.get_state("oops")
    assert state is not None
    assert state.error == "Unexpected error (RuntimeError)"
    assert "secret-token-xyz-123" not in state.error


def test_provider_unavailable_preserves_safe_message() -> None:
    p = FakeProvider(
        "miss",
        lambda _: (_ for _ in ()).throw(ProviderUnavailableError("agy CLI not found")),
    )
    sched = Scheduler([p])
    sched.refresh_now()
    assert sched.wait_idle(timeout=2.0)
    state = sched.get_state("miss")
    assert state is not None
    assert state.error == "agy CLI not found"

from datetime import UTC, datetime

import pytest

from token_limits.model import (
    AuthError,
    ParseError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitError,
    Severity,
    Snapshot,
    Window,
    severity_for,
)
from token_limits.providers.base import Provider


def test_window_from_remaining_fraction() -> None:
    w = Window.from_remaining_fraction("5-hour", 0.78)
    assert w.used_percent == pytest.approx(22.0)
    assert w.remaining_percent == pytest.approx(78.0)
    assert w.reset_at is None
    assert w.id == "5_hour"


def test_window_from_remaining_percent() -> None:
    w = Window.from_remaining_percent("Weekly", 5.0)
    assert w.used_percent == pytest.approx(95.0)
    assert w.display_percent(remaining=False) == pytest.approx(95.0)
    assert w.display_percent(remaining=True) == pytest.approx(5.0)
    assert w.severity() is Severity.CRITICAL


def test_window_clamping() -> None:
    assert Window("Over", 145.0).used_percent == 100.0
    assert Window("Under", -12.5).used_percent == 0.0
    assert Window.from_remaining_fraction("NegativeRem", -0.2).used_percent == 100.0
    assert Window.from_remaining_fraction("OverRem", 1.5).used_percent == 0.0


def test_window_missing_reset_time_and_utc_normalization() -> None:
    w_none = Window("Plan", 40.0)
    assert w_none.reset_at is None

    naive = datetime(2026, 12, 28, 15, 0, 0)
    w_naive = Window("Plan", 40.0, reset_at=naive)
    assert w_naive.reset_at == datetime(2026, 12, 28, 15, 0, 0, tzinfo=UTC)


def test_severity_thresholds() -> None:
    assert severity_for(0.0) is Severity.NORMAL
    assert severity_for(69.9) is Severity.NORMAL
    assert severity_for(70.0) is Severity.WARNING
    assert severity_for(89.9) is Severity.WARNING
    assert severity_for(90.0) is Severity.CRITICAL
    assert severity_for(100.0) is Severity.CRITICAL


def test_snapshot_headline_and_stale() -> None:
    w1 = Window("5-hour", 30.0)
    w2 = Window("Weekly", 85.0)
    snap = Snapshot(provider_id="demo", windows=(w1, w2))

    assert snap.headline_window() == w2
    assert snap.headline_window("5-hour") == w1
    assert snap.headline_window("5_hour") == w1
    assert snap.headline_window("nonexistent") == w2

    stale = snap.as_stale("Request timed out")
    assert stale.stale is True
    assert stale.error == "Request timed out"
    assert stale.windows == snap.windows
    assert stale.fetched_at == snap.fetched_at

    empty = Snapshot(provider_id="demo", windows=())
    assert empty.headline_window() is None


def test_provider_base_contract() -> None:
    class DummyProvider(Provider):
        id = "dummy"
        name = "Dummy"
        mark = "D"

        def detect(self) -> bool:
            return True

        def fetch(self) -> Snapshot:
            return Snapshot(provider_id=self.id, windows=(Window("Session", 10.0),))

    p = DummyProvider()
    assert p.detect() is True
    snap = p.fetch()
    assert snap.provider_id == "dummy"
    assert len(snap.windows) == 1


def test_error_hierarchy() -> None:
    assert issubclass(AuthError, ProviderError)
    assert issubclass(RateLimitError, ProviderError)
    assert issubclass(ProviderUnavailableError, ProviderError)
    assert issubclass(ParseError, ProviderError)
    rl = RateLimitError("Too many requests", retry_after=120.0)
    assert rl.retry_after == 120.0

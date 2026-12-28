"""Background refresh scheduler with per-provider timeouts, backoff, and stale state."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from token_limits.model import (
    ProviderError,
    RateLimitError,
    Snapshot,
    utc_now,
)
from token_limits.providers.base import Provider

logger = logging.getLogger(__name__)

DEFAULT_REFRESH_INTERVAL = 300.0
MIN_REFRESH_INTERVAL = 60.0
DEFAULT_PROVIDER_TIMEOUT = 15.0
MAX_BACKOFF_SECONDS = 3600.0


@dataclass(frozen=True)
class ProviderState:
    """Observed refresh state for a single provider."""

    provider_id: str
    snapshot: Snapshot | None = None
    error: str | None = None
    stale: bool = False
    last_success_at: datetime | None = None
    last_attempt_at: datetime | None = None
    next_refresh_at: datetime | None = None
    backoff_until: datetime | None = None
    consecutive_rate_limits: int = 0
    refreshing: bool = False


UpdateCallback = Callable[[str, ProviderState], None]


class Scheduler:
    """Manages periodic and on-demand refreshes with failure isolation."""

    def __init__(
        self,
        providers: Sequence[Provider] = (),
        *,
        interval_seconds: float = DEFAULT_REFRESH_INTERVAL,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT,
        on_update: UpdateCallback | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._interval_seconds = max(MIN_REFRESH_INTERVAL, float(interval_seconds))
        self._timeout_seconds = max(0.05, float(timeout_seconds))
        self._on_update = on_update
        self._clock = clock

        self._lock = threading.RLock()
        self._providers: dict[str, Provider] = {}
        self._states: dict[str, ProviderState] = {}
        self._generations: dict[str, int] = {}
        self._in_flight: set[str] = set()
        self._idle_cond = threading.Condition(self._lock)

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._loop_thread: threading.Thread | None = None

        self.set_providers(providers)

    @property
    def interval_seconds(self) -> float:
        return self._interval_seconds

    def set_interval(self, interval_seconds: float) -> None:
        with self._lock:
            self._interval_seconds = max(MIN_REFRESH_INTERVAL, float(interval_seconds))
            self._wake_event.set()

    def set_providers(self, providers: Sequence[Provider]) -> None:
        with self._lock:
            new_map = {p.id: p for p in providers}
            removed = set(self._providers) - set(new_map)
            for pid in removed:
                self._providers.pop(pid, None)
                self._states.pop(pid, None)
                self._generations[pid] = self._generations.get(pid, 0) + 1
                self._in_flight.discard(pid)
            for pid, provider in new_map.items():
                self._providers[pid] = provider
                if pid not in self._states:
                    self._states[pid] = ProviderState(provider_id=pid)
                    self._generations.setdefault(pid, 0)
            self._idle_cond.notify_all()
            self._wake_event.set()

    def get_state(self, provider_id: str) -> ProviderState | None:
        with self._lock:
            return self._states.get(provider_id)

    def get_all_states(self) -> dict[str, ProviderState]:
        with self._lock:
            return dict(self._states)

    def start(self, *, refresh_immediately: bool = True) -> None:
        with self._lock:
            if self._loop_thread is not None and self._loop_thread.is_alive():
                return
            self._stop_event.clear()
            self._wake_event.clear()
            if refresh_immediately:
                self.refresh_now()
            self._loop_thread = threading.Thread(
                target=self._run_loop,
                name="token-limits-scheduler",
                daemon=True,
            )
            self._loop_thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._loop_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._loop_thread = None

    def refresh_now(self, provider_ids: Sequence[str] | None = None) -> list[str]:
        """Trigger immediate background refresh for all or selected providers."""
        with self._lock:
            targets = (
                list(self._providers.keys())
                if provider_ids is None
                else [pid for pid in provider_ids if pid in self._providers]
            )
        launched: list[str] = []
        for pid in targets:
            if self._launch_refresh(pid):
                launched.append(pid)
        return launched

    def refresh_due(self) -> list[str]:
        """Trigger background refresh for providers whose next_refresh_at is due."""
        now = self._clock()
        due: list[str] = []
        with self._lock:
            for pid, state in self._states.items():
                if pid in self._in_flight:
                    continue
                if state.next_refresh_at is None or state.next_refresh_at <= now:
                    due.append(pid)
        launched: list[str] = []
        for pid in due:
            if self._launch_refresh(pid):
                launched.append(pid)
        return launched

    def wait_idle(self, timeout: float = 5.0) -> bool:
        """Wait until no provider refreshes are currently in flight."""
        deadline = self._clock() + timedelta(seconds=timeout)
        with self._idle_cond:
            while self._in_flight:
                remaining = (deadline - self._clock()).total_seconds()
                if remaining <= 0:
                    return False
                self._idle_cond.wait(timeout=min(remaining, 0.05))
            return True

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self.refresh_due()
            wait_seconds = self._seconds_until_next_due()
            self._wake_event.wait(timeout=wait_seconds)
            self._wake_event.clear()

    def _seconds_until_next_due(self) -> float:
        now = self._clock()
        with self._lock:
            soonest: float | None = None
            for pid, state in self._states.items():
                if pid in self._in_flight:
                    continue
                if state.next_refresh_at is None:
                    return 0.1
                delta = (state.next_refresh_at - now).total_seconds()
                if soonest is None or delta < soonest:
                    soonest = delta
        if soonest is None:
            return 1.0
        return max(0.05, min(soonest, 5.0))

    def _launch_refresh(self, provider_id: str) -> bool:
        with self._lock:
            provider = self._providers.get(provider_id)
            if provider is None or provider_id in self._in_flight:
                return False
            self._in_flight.add(provider_id)
            generation = self._generations.get(provider_id, 0) + 1
            self._generations[provider_id] = generation
            state = self._states[provider_id]
            updated = replace(state, refreshing=True)
            self._states[provider_id] = updated

        self._notify(provider_id, updated)

        watcher = threading.Thread(
            target=self._run_provider_with_timeout,
            args=(provider, generation),
            name=f"refresh-{provider_id}",
            daemon=True,
        )
        watcher.start()
        return True

    def _run_provider_with_timeout(self, provider: Provider, generation: int) -> None:
        done = threading.Event()
        result_box: dict[str, object] = {}

        def _worker() -> None:
            try:
                result_box["snapshot"] = provider.fetch()
            except Exception as exc:  # noqa: BLE001
                result_box["error"] = exc
            finally:
                done.set()

        worker = threading.Thread(
            target=_worker,
            name=f"fetch-{provider.id}",
            daemon=True,
        )
        worker.start()

        finished = done.wait(timeout=self._timeout_seconds)
        now = self._clock()

        if not finished:
            logger.warning(
                "Provider %s timed out after %.1fs",
                provider.id,
                self._timeout_seconds,
            )
            self._record_failure(
                provider.id,
                generation,
                reason=f"Timed out after {self._timeout_seconds:g}s",
                now=now,
                rate_limit_retry_after=None,
                is_rate_limit=False,
            )
            return

        if "snapshot" in result_box:
            snapshot = result_box["snapshot"]
            assert isinstance(snapshot, Snapshot)
            self._record_success(provider.id, generation, snapshot, now)
            return

        exc = result_box.get("error")
        if isinstance(exc, RateLimitError):
            reason = str(exc) or "Rate limited"
            logger.warning("Provider %s rate limited: %s", provider.id, reason)
            self._record_failure(
                provider.id,
                generation,
                reason=reason,
                now=now,
                rate_limit_retry_after=exc.retry_after,
                is_rate_limit=True,
            )
        elif isinstance(exc, ProviderError):
            reason = str(exc) or "Provider error"
            logger.warning("Provider %s failed: %s", provider.id, reason)
            self._record_failure(
                provider.id,
                generation,
                reason=reason,
                now=now,
                rate_limit_retry_after=None,
                is_rate_limit=False,
            )
        else:
            err_type = type(exc).__name__ if exc is not None else "UnknownError"
            logger.warning("Provider %s failed unexpectedly (%s)", provider.id, err_type)
            self._record_failure(
                provider.id,
                generation,
                reason=f"Unexpected error ({err_type})",
                now=now,
                rate_limit_retry_after=None,
                is_rate_limit=False,
            )

    def _record_success(
        self,
        provider_id: str,
        generation: int,
        snapshot: Snapshot,
        now: datetime,
    ) -> None:
        with self._lock:
            if self._generations.get(provider_id) != generation:
                return
            if provider_id not in self._providers:
                return
            clean_snapshot = Snapshot(
                provider_id=snapshot.provider_id or provider_id,
                windows=snapshot.windows,
                fetched_at=snapshot.fetched_at,
                stale=False,
                error=None,
            )
            updated = ProviderState(
                provider_id=provider_id,
                snapshot=clean_snapshot,
                error=None,
                stale=False,
                last_success_at=clean_snapshot.fetched_at,
                last_attempt_at=now,
                next_refresh_at=now + timedelta(seconds=self._interval_seconds),
                backoff_until=None,
                consecutive_rate_limits=0,
                refreshing=False,
            )
            self._states[provider_id] = updated
            self._in_flight.discard(provider_id)
            self._idle_cond.notify_all()
            self._wake_event.set()

        self._notify(provider_id, updated)

    def _record_failure(
        self,
        provider_id: str,
        generation: int,
        *,
        reason: str,
        now: datetime,
        rate_limit_retry_after: float | None,
        is_rate_limit: bool,
    ) -> None:
        with self._lock:
            if self._generations.get(provider_id) != generation:
                return
            if provider_id not in self._providers:
                return
            prev = self._states[provider_id]
            if is_rate_limit:
                streak = prev.consecutive_rate_limits + 1
                delay = min(
                    MAX_BACKOFF_SECONDS,
                    self._interval_seconds * (2**streak),
                )
                if rate_limit_retry_after is not None:
                    delay = max(delay, float(rate_limit_retry_after))
                backoff_until = now + timedelta(seconds=delay)
                next_refresh = backoff_until
            else:
                streak = prev.consecutive_rate_limits
                backoff_until = prev.backoff_until
                next_refresh = now + timedelta(seconds=self._interval_seconds)

            if prev.snapshot is not None:
                stale_snapshot = prev.snapshot.as_stale(reason)
                stale = True
            else:
                stale_snapshot = None
                stale = False

            updated = ProviderState(
                provider_id=provider_id,
                snapshot=stale_snapshot,
                error=reason,
                stale=stale,
                last_success_at=prev.last_success_at,
                last_attempt_at=now,
                next_refresh_at=next_refresh,
                backoff_until=backoff_until,
                consecutive_rate_limits=streak,
                refreshing=False,
            )
            self._states[provider_id] = updated
            self._in_flight.discard(provider_id)
            self._idle_cond.notify_all()
            self._wake_event.set()

        self._notify(provider_id, updated)

    def _notify(self, provider_id: str, state: ProviderState) -> None:
        if self._on_update is None:
            return
        try:
            self._on_update(provider_id, state)
        except Exception:  # noqa: BLE001
            logger.exception("on_update callback failed for %s", provider_id)

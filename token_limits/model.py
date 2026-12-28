"""Core usage limit data model and error types."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def clamp_percent(value: float) -> float:
    """Clamp a percentage value into [0.0, 100.0]."""
    if math.isnan(value):
        raise ValueError("Percentage cannot be NaN")
    if value < 0.0:
        return 0.0
    if value > 100.0:
        return 100.0
    return float(value)


def normalize_window_id(label: str) -> str:
    """Derive a stable identifier from a human-readable window label."""
    slug = re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")
    return slug or "window"


class Severity(StrEnum):
    """Visual warning severity derived from used percentage."""

    NORMAL = "normal"
    WARNING = "warning"
    CRITICAL = "critical"


def severity_for(
    used_percent: float,
    *,
    warning_threshold: float = 70.0,
    critical_threshold: float = 90.0,
) -> Severity:
    """Classify a used percentage into normal, warning, or critical."""
    pct = clamp_percent(used_percent)
    if pct >= critical_threshold:
        return Severity.CRITICAL
    if pct >= warning_threshold:
        return Severity.WARNING
    return Severity.NORMAL


class ProviderError(Exception):
    """Base error for provider failures. Messages must never contain secrets."""


class AuthError(ProviderError):
    """Raised when credentials are missing, expired, or rejected."""


class RateLimitError(ProviderError):
    """Raised when a provider source rate-limits requests."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderUnavailableError(ProviderError):
    """Raised when a CLI, network endpoint, or source is unavailable."""


class ParseError(ProviderError):
    """Raised when a provider response cannot be parsed."""


@dataclass(frozen=True)
class Window:
    """A single rate-limit or quota window."""

    label: str
    used_percent: float
    reset_at: datetime | None = None
    id: str = ""
    detail: str | None = None

    def __post_init__(self) -> None:
        clamped = clamp_percent(self.used_percent)
        object.__setattr__(self, "used_percent", clamped)
        if not self.id:
            object.__setattr__(self, "id", normalize_window_id(self.label))
        if self.reset_at is not None and self.reset_at.tzinfo is None:
            object.__setattr__(
                self, "reset_at", self.reset_at.replace(tzinfo=UTC)
            )

    @property
    def remaining_percent(self) -> float:
        """Percentage of quota remaining (0.0 to 100.0)."""
        return clamp_percent(100.0 - self.used_percent)

    def display_percent(self, *, remaining: bool = False) -> float:
        """Return either used or remaining percentage."""
        return self.remaining_percent if remaining else self.used_percent

    def severity(
        self,
        *,
        warning_threshold: float = 70.0,
        critical_threshold: float = 90.0,
    ) -> Severity:
        """Warning level is always tied to used percentage."""
        return severity_for(
            self.used_percent,
            warning_threshold=warning_threshold,
            critical_threshold=critical_threshold,
        )

    @classmethod
    def from_remaining_fraction(
        cls,
        label: str,
        remaining_fraction: float,
        *,
        reset_at: datetime | None = None,
        id: str = "",
        detail: str | None = None,
    ) -> Window:
        """Create a Window from a remaining fraction in [0.0, 1.0]."""
        if math.isnan(remaining_fraction):
            raise ValueError("Remaining fraction cannot be NaN")
        used_percent = (1.0 - float(remaining_fraction)) * 100.0
        return cls(
            label=label,
            used_percent=used_percent,
            reset_at=reset_at,
            id=id,
            detail=detail,
        )

    @classmethod
    def from_remaining_percent(
        cls,
        label: str,
        remaining_percent: float,
        *,
        reset_at: datetime | None = None,
        id: str = "",
        detail: str | None = None,
    ) -> Window:
        """Create a Window from a remaining percentage in [0.0, 100.0]."""
        if math.isnan(remaining_percent):
            raise ValueError("Remaining percent cannot be NaN")
        return cls(
            label=label,
            used_percent=100.0 - float(remaining_percent),
            reset_at=reset_at,
            id=id,
            detail=detail,
        )


@dataclass(frozen=True)
class Snapshot:
    """A point-in-time usage reading for one provider."""

    provider_id: str
    windows: tuple[Window, ...] = field(default_factory=tuple)
    fetched_at: datetime = field(default_factory=utc_now)
    stale: bool = False
    error: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.windows, tuple):
            object.__setattr__(self, "windows", tuple(self.windows))
        if self.fetched_at.tzinfo is None:
            object.__setattr__(
                self, "fetched_at", self.fetched_at.replace(tzinfo=UTC)
            )

    def headline_window(self, configured: str | None = None) -> Window | None:
        """Return the configured headline window, or the window with highest used %."""
        if not self.windows:
            return None
        if configured:
            target = configured.strip().lower()
            target_norm = normalize_window_id(configured)
            for window in self.windows:
                if (
                    window.id.lower() == target
                    or window.id.lower() == target_norm
                    or window.label.strip().lower() == target
                ):
                    return window
        return max(self.windows, key=lambda w: w.used_percent)

    def as_stale(self, reason: str) -> Snapshot:
        """Return a copy marked stale with the given reason."""
        return Snapshot(
            provider_id=self.provider_id,
            windows=self.windows,
            fetched_at=self.fetched_at,
            stale=True,
            error=reason,
        )

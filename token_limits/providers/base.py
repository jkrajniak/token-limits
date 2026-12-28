"""Provider base interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from token_limits.model import Snapshot


class Provider(ABC):
    """Base contract for built-in and user-supplied usage providers."""

    id: str
    name: str
    mark: str

    @abstractmethod
    def detect(self) -> bool:
        """Return True if this provider's tool or login appears present locally."""

    @abstractmethod
    def fetch(self) -> Snapshot:
        """Fetch current usage limits and return a Snapshot.

        Implementations should raise ProviderError subclasses (AuthError,
        RateLimitError, ProviderUnavailableError, ParseError) on failure, and
        must never include credentials or cookies in error messages or logs.
        """

"""Shared read-only credential and HTTPS helpers for built-in providers."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from token_limits.model import (
    AuthError,
    ParseError,
    ProviderUnavailableError,
    RateLimitError,
)


def parse_iso_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp or Unix epoch seconds into a UTC datetime."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def keychain_item_exists(service: str, *, timeout: float = 5.0) -> bool:
    """Check whether a macOS Keychain generic password exists without triggering a secret prompt."""
    try:
        proc = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", service],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def read_keychain_secret(
    service: str,
    *,
    provider_name: str,
    timeout: float = 10.0,
) -> str | None:
    """Read a macOS Keychain generic password secret in read-only mode.

    Returns None if the item does not exist. Raises AuthError if access is denied.
    Never includes secret material in errors.
    """
    try:
        proc = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", service, "-w"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProviderUnavailableError(
            f"Timed out reading {provider_name} credentials from Keychain"
        ) from exc
    except OSError as exc:
        raise ProviderUnavailableError(
            f"Could not access macOS Keychain for {provider_name}"
        ) from exc

    if proc.returncode == 0:
        secret = proc.stdout.strip()
        return secret or None

    # errSecItemNotFound is 44 on macOS `security`
    if proc.returncode == 44:
        return None

    stderr_lower = (proc.stderr or "").lower()
    if "could not be found" in stderr_lower:
        return None
    if any(
        k in stderr_lower
        for k in ("denied", "not allowed", "canceled", "cancelled", "interaction")
    ):
        raise AuthError(
            f"Keychain access denied for {provider_name}. Allow access in macOS Keychain."
        )
    raise AuthError(
        f"Could not read {provider_name} credentials from Keychain (status {proc.returncode})"
    )


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    return max(0.0, seconds)


def https_get_json(
    url: str,
    *,
    headers: dict[str, str],
    provider_name: str,
    expected_host: str,
    auth_hint: str,
    timeout: float = 12.0,
) -> Any:
    """Perform an HTTPS GET to the expected vendor host and decode JSON.

    Credentials in `headers` are never echoed in errors or logs.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != expected_host:
        raise ProviderUnavailableError(
            f"Refused request for {provider_name}: unexpected destination"
        )

    req = Request(url, headers=headers, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except HTTPError as exc:
        code = exc.code
        retry_after = _parse_retry_after(
            exc.headers.get("Retry-After") if exc.headers else None
        )
        if code in (401, 403):
            raise AuthError(auth_hint) from None
        if code == 429:
            raise RateLimitError(
                f"{provider_name} rate limited (HTTP 429)",
                retry_after=retry_after,
            ) from None
        raise ProviderUnavailableError(
            f"{provider_name} request failed (HTTP {code})"
        ) from None
    except TimeoutError:
        raise ProviderUnavailableError(f"{provider_name} request timed out") from None
    except URLError:
        raise ProviderUnavailableError(f"Could not reach {provider_name}") from None
    except OSError:
        raise ProviderUnavailableError(
            f"Network error contacting {provider_name}"
        ) from None

    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ParseError(f"{provider_name} returned invalid JSON") from None

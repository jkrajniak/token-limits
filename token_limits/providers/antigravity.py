"""Antigravity usage provider via the official `agy` CLI."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from token_limits.model import (
    AuthError,
    ParseError,
    ProviderUnavailableError,
    RateLimitError,
    Snapshot,
    Window,
    utc_now,
)
from token_limits.providers.base import Provider

_DEFAULT_SEARCH_PATHS = (
    Path.home() / ".local" / "bin" / "agy",
    Path("/opt/homebrew/bin/agy"),
    Path("/usr/local/bin/agy"),
    Path.home() / ".antigravity" / "bin" / "agy",
    Path("/Applications/Antigravity.app/Contents/Resources/app/bin/agy"),
)

_WINDOW_NAMES = {
    "5h": "5-hour",
    "weekly": "Weekly",
}

_WINDOW_ORDER = {
    "5h": 0,
    "weekly": 1,
}


def resolve_agy_binary(explicit_path: str | Path | None = None) -> Path | None:
    """Resolve the `agy` executable path, even under a minimal launchd PATH."""
    candidates: list[Path] = []
    if explicit_path is not None:
        candidates.append(Path(explicit_path).expanduser())
    which = shutil.which("agy")
    if which:
        candidates.append(Path(which))
    candidates.extend(_DEFAULT_SEARCH_PATHS)

    seen: set[Path] = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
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


def parse_antigravity_usage(
    payload: str | bytes | dict[str, Any],
    *,
    fetched_at: datetime | None = None,
) -> Snapshot:
    """Parse `agy usage --json` output into a Snapshot without performing I/O."""
    if isinstance(payload, (str, bytes)):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ParseError("Antigravity CLI returned invalid JSON") from exc
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ParseError("Antigravity CLI returned unexpected payload type")

    if not isinstance(data, dict):
        raise ParseError("Antigravity CLI returned non-object JSON")

    status = str(data.get("status", "")).upper()
    if status and status != "SUCCESS":
        err_text = str(data.get("error", "") or data.get("message", "")).lower()
        if any(k in err_text for k in ("auth", "login", "sign in", "unauthenticated")):
            raise AuthError("Not signed in to Antigravity. Run `agy login` to sign in.")
        if "rate" in err_text or "429" in err_text or "too many" in err_text:
            raise RateLimitError("Antigravity usage endpoint rate limited")
        raise ProviderUnavailableError(
            f"Antigravity CLI returned status {status}"
        )

    command = data.get("command")
    if not isinstance(command, dict):
        raise ProviderUnavailableError(
            "Antigravity CLI output missing usage data; update `agy` to a newer version"
        )
    cmd_data = command.get("data")
    if not isinstance(cmd_data, dict):
        raise ProviderUnavailableError(
            "Antigravity CLI output missing usage data; update `agy` to a newer version"
        )
    groups = cmd_data.get("groups")
    if not isinstance(groups, list):
        raise ParseError("Antigravity usage response missing model groups")

    windows: list[Window] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        group_name = str(group.get("name") or "Antigravity").strip()
        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        ordered_buckets = sorted(
            (b for b in buckets if isinstance(b, dict)),
            key=lambda b: _WINDOW_ORDER.get(str(b.get("window", "")).lower(), 99),
        )
        for bucket in ordered_buckets:
            remaining = bucket.get("remaining_fraction")
            if remaining is None or isinstance(remaining, bool):
                continue
            try:
                remaining_val = float(remaining)
            except (TypeError, ValueError) as exc:
                raise ParseError("Invalid remaining_fraction in Antigravity usage") from exc
            window_key = str(bucket.get("window") or "").strip().lower()
            window_label = _WINDOW_NAMES.get(
                window_key,
                str(bucket.get("name") or window_key or "Limit").strip(),
            )
            label = f"{group_name} ({window_label})"
            bucket_id = str(bucket.get("id") or "").strip()
            reset_at = _parse_iso_datetime(bucket.get("reset_time"))
            windows.append(
                Window.from_remaining_fraction(
                    label=label,
                    remaining_fraction=remaining_val,
                    reset_at=reset_at,
                    id=bucket_id,
                )
            )

    return Snapshot(
        provider_id="antigravity",
        windows=tuple(windows),
        fetched_at=fetched_at or utc_now(),
    )


class AntigravityProvider(Provider):
    """Fetches Antigravity quota via `agy usage --json`."""

    id = "antigravity"
    name = "Antigravity"
    mark = "A"

    def __init__(
        self,
        *,
        binary_path: str | Path | None = None,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._binary_path = binary_path
        self._timeout_seconds = timeout_seconds

    def _find_binary(self) -> Path | None:
        if self._binary_path is not None:
            p = Path(self._binary_path).expanduser()
            return p if (p.is_file() and os.access(p, os.X_OK)) else None
        return resolve_agy_binary()

    def detect(self) -> bool:
        return self._find_binary() is not None

    def fetch(self) -> Snapshot:
        binary = self._find_binary()
        if binary is None:
            raise ProviderUnavailableError(
                "Antigravity CLI (`agy`) not found. Install it or add it to PATH."
            )

        try:
            proc = subprocess.run(
                [str(binary), "usage", "--json"],
                capture_output=True,
                text=True,
                timeout=self._timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ProviderUnavailableError(
                "Antigravity CLI (`agy`) not found. Install it or add it to PATH."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ProviderUnavailableError("Antigravity CLI timed out") from exc
        except OSError as exc:
            raise ProviderUnavailableError("Failed to launch Antigravity CLI") from exc

        if proc.returncode != 0:
            stderr_lower = (proc.stderr or "").lower()
            stdout_lower = (proc.stdout or "").lower()
            combined = f"{stderr_lower}\n{stdout_lower}"
            if any(
                k in combined
                for k in ("not logged in", "not signed in", "unauthenticated", "login required")
            ):
                raise AuthError(
                    "Not signed in to Antigravity. Run `agy login` to sign in."
                )
            if any(
                k in combined
                for k in ("unknown command", "unknown flag", "unrecognized", "usage:")
            ):
                raise ProviderUnavailableError(
                    "Antigravity CLI does not support `agy usage --json`. Update `agy`."
                )
            if "429" in combined or "rate limit" in combined or "too many requests" in combined:
                raise RateLimitError("Antigravity CLI reported rate limiting")
            raise ProviderUnavailableError(
                f"Antigravity CLI exited with status {proc.returncode}"
            )

        return parse_antigravity_usage(proc.stdout)

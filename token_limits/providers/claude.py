"""Claude usage provider reading Claude Code's existing OAuth credentials."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from token_limits.model import (
    AuthError,
    ParseError,
    Snapshot,
    Window,
    utc_now,
)
from token_limits.providers._common import (
    https_get_json,
    keychain_item_exists,
    parse_iso_datetime,
    read_keychain_secret,
)
from token_limits.providers.base import Provider

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_HOST = "api.anthropic.com"
CLAUDE_KEYCHAIN_SERVICE = "Claude Code-credentials"
CLAUDE_CREDENTIALS_FILE = Path.home() / ".claude" / ".credentials.json"
CLAUDE_AUTH_HINT = "Claude Code login expired or missing. Run `claude` to sign in again."

_KNOWN_WINDOWS: tuple[tuple[str, str], ...] = (
    ("five_hour", "5-hour"),
    ("seven_day", "Weekly"),
    ("seven_day_sonnet", "Weekly (Sonnet)"),
    ("seven_day_opus", "Weekly (Opus)"),
    ("seven_day_oauth_apps", "Weekly (OAuth apps)"),
    ("seven_day_cowork", "Weekly (Cowork)"),
)


def parse_claude_credentials(
    raw: str | dict[str, Any],
    *,
    now: datetime | None = None,
) -> str:
    """Extract an unexpired Claude OAuth access token from credentials JSON.

    Never refreshes or mutates the credential store.
    """
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise AuthError(CLAUDE_AUTH_HINT) from None
    elif isinstance(raw, dict):
        data = raw
    else:
        raise AuthError(CLAUDE_AUTH_HINT)

    if not isinstance(data, dict):
        raise AuthError(CLAUDE_AUTH_HINT)

    oauth = data.get("claudeAiOauth")
    if not isinstance(oauth, dict):
        oauth = data

    token = oauth.get("accessToken") or oauth.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise AuthError(CLAUDE_AUTH_HINT)

    expires_at = parse_iso_datetime(oauth.get("expiresAt") or oauth.get("expires_at"))
    current = now or utc_now()
    if expires_at is not None and expires_at <= current:
        raise AuthError(
            "Claude Code token expired. Run `claude` to sign in or refresh it."
        )

    return token.strip()


def parse_claude_usage(
    payload: str | bytes | dict[str, Any],
    *,
    fetched_at: datetime | None = None,
) -> Snapshot:
    """Parse `GET api.anthropic.com/api/oauth/usage` JSON into a Snapshot."""
    if isinstance(payload, (str, bytes)):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            raise ParseError("Claude returned invalid JSON") from None
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ParseError("Claude returned unexpected payload type")

    if not isinstance(data, dict):
        raise ParseError("Claude returned non-object JSON")

    windows: list[Window] = []
    seen_keys: set[str] = set()

    for key, label in _KNOWN_WINDOWS:
        entry = data.get(key)
        if not isinstance(entry, dict):
            continue
        util = entry.get("utilization")
        if util is None:
            util = entry.get("utilization_precise")
        if util is None or isinstance(util, bool):
            continue
        try:
            used_pct = float(util)
        except (TypeError, ValueError):
            raise ParseError(f"Claude window `{key}` has invalid utilization") from None
        reset_at = parse_iso_datetime(entry.get("resets_at") or entry.get("reset_at"))
        windows.append(
            Window(
                id=key,
                label=label,
                used_percent=used_pct,
                reset_at=reset_at,
            )
        )
        seen_keys.add(key)

    # Also capture any additional model-specific `seven_day_*` windows dynamically
    for key, entry in data.items():
        if key in seen_keys or not key.startswith("seven_day_"):
            continue
        if not isinstance(entry, dict):
            continue
        util = entry.get("utilization")
        if util is None:
            util = entry.get("utilization_precise")
        if util is None or isinstance(util, bool):
            continue
        try:
            used_pct = float(util)
        except (TypeError, ValueError):
            continue
        suffix = key.removeprefix("seven_day_").replace("_", " ").strip().title()
        reset_at = parse_iso_datetime(entry.get("resets_at") or entry.get("reset_at"))
        windows.append(
            Window(
                id=key,
                label=f"Weekly ({suffix})",
                used_percent=used_pct,
                reset_at=reset_at,
            )
        )

    if not windows:
        raise ParseError("Claude usage response contained no limit windows")

    return Snapshot(
        provider_id="claude",
        windows=tuple(windows),
        fetched_at=fetched_at or utc_now(),
    )


class ClaudeProvider(Provider):
    """Fetches Claude Code usage limits using read-only OAuth credentials."""

    id = "claude"
    name = "Claude"
    mark = "C"

    def __init__(
        self,
        *,
        credentials_path: Path | None = None,
        keychain_service: str = CLAUDE_KEYCHAIN_SERVICE,
        usage_url: str = CLAUDE_USAGE_URL,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._credentials_path = credentials_path or CLAUDE_CREDENTIALS_FILE
        self._keychain_service = keychain_service
        self._usage_url = usage_url
        self._timeout_seconds = timeout_seconds

    def detect(self) -> bool:
        if keychain_item_exists(self._keychain_service):
            return True
        return self._credentials_path.is_file()

    def _read_raw_credentials(self) -> str:
        secret = read_keychain_secret(
            self._keychain_service,
            provider_name=self.name,
            timeout=self._timeout_seconds,
        )
        if secret:
            return secret
        if self._credentials_path.is_file():
            try:
                content = self._credentials_path.read_text(encoding="utf-8").strip()
            except OSError:
                raise AuthError(
                    "Could not read Claude credentials file. Run `claude` to sign in."
                ) from None
            if content:
                return content
        raise AuthError(CLAUDE_AUTH_HINT)

    def fetch(self) -> Snapshot:
        raw = self._read_raw_credentials()
        token = parse_claude_credentials(raw)
        data = https_get_json(
            self._usage_url,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-beta": "oauth-2025-04-20",
                "User-Agent": "claude-code/2.1.0",
                "Accept": "application/json",
            },
            provider_name=self.name,
            expected_host=CLAUDE_HOST,
            auth_hint=CLAUDE_AUTH_HINT,
            timeout=self._timeout_seconds,
        )
        return parse_claude_usage(data)

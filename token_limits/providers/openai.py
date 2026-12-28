"""OpenAI (ChatGPT/Codex plan) usage provider reading Codex CLI credentials."""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from token_limits.model import (
    AuthError,
    ParseError,
    Snapshot,
    Window,
    utc_now,
)
from token_limits.providers._common import https_get_json, parse_iso_datetime
from token_limits.providers.base import Provider

OPENAI_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
OPENAI_HOST = "chatgpt.com"
OPENAI_AUTH_HINT = "Not signed in to OpenAI. Run `codex login` to sign in."


def default_codex_auth_path() -> Path:
    """Resolve `$CODEX_HOME/auth.json` or `~/.codex/auth.json`."""
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        return Path(codex_home).expanduser() / "auth.json"
    return Path.home() / ".codex" / "auth.json"


def _decode_jwt_payload(token: str) -> dict[str, Any] | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
    except Exception:  # noqa: BLE001
        return None
    return payload if isinstance(payload, dict) else None


def parse_openai_credentials(
    raw: str | dict[str, Any],
    *,
    now: datetime | None = None,
) -> tuple[str, str | None]:
    """Extract `(access_token, account_id)` from Codex CLI's `auth.json`.

    Never refreshes or modifies the credential file.
    """
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise AuthError(OPENAI_AUTH_HINT) from None
    elif isinstance(raw, dict):
        data = raw
    else:
        raise AuthError(OPENAI_AUTH_HINT)

    if not isinstance(data, dict):
        raise AuthError(OPENAI_AUTH_HINT)

    tokens = data.get("tokens")
    if not isinstance(tokens, dict):
        tokens = data

    access_token = tokens.get("access_token") or tokens.get("accessToken")
    if not isinstance(access_token, str) or not access_token.strip():
        raise AuthError(OPENAI_AUTH_HINT)
    access_token = access_token.strip()

    jwt_payload = _decode_jwt_payload(access_token)
    if jwt_payload is not None:
        expires_at = parse_iso_datetime(jwt_payload.get("exp"))
        current = now or utc_now()
        if expires_at is not None and expires_at <= current:
            raise AuthError(
                "OpenAI Codex login expired. Run `codex login` to sign in again."
            )

    account_id = tokens.get("account_id") or tokens.get("accountId")
    if not isinstance(account_id, str) or not account_id.strip():
        account_id = None
        id_token = tokens.get("id_token") or tokens.get("idToken")
        if isinstance(id_token, str):
            id_payload = _decode_jwt_payload(id_token)
            if isinstance(id_payload, dict):
                auth_claim = id_payload.get("https://api.openai.com/auth")
                if isinstance(auth_claim, dict):
                    acct = auth_claim.get("chatgpt_account_id")
                    if isinstance(acct, str) and acct.strip():
                        account_id = acct.strip()
    else:
        account_id = account_id.strip()

    return access_token, account_id


def _window_label(limit_seconds: Any, default: str) -> str:
    if isinstance(limit_seconds, (int, float)) and not isinstance(limit_seconds, bool):
        secs = int(limit_seconds)
        if secs == 18000:
            return "5-hour"
        if secs == 604800:
            return "Weekly"
        if secs == 86400:
            return "Daily"
        if secs > 0 and secs % 86400 == 0:
            days = secs // 86400
            return f"{days}-day"
        if secs > 0 and secs % 3600 == 0:
            hours = secs // 3600
            return f"{hours}-hour"
    return default


def _parse_window_entry(
    entry: Any,
    *,
    window_id: str,
    default_label: str,
    fetched_at: datetime,
    label_prefix: str = "",
) -> Window | None:
    if not isinstance(entry, dict):
        return None
    used = entry.get("used_percent")
    if used is None or isinstance(used, bool):
        return None
    try:
        used_pct = float(used)
    except (TypeError, ValueError):
        raise ParseError(f"OpenAI window `{window_id}` has invalid used_percent") from None

    reset_at = parse_iso_datetime(entry.get("reset_at"))
    if reset_at is None:
        reset_after = entry.get("reset_after_seconds")
        if isinstance(reset_after, (int, float)) and not isinstance(reset_after, bool):
            reset_at = fetched_at + timedelta(seconds=max(0.0, float(reset_after)))

    base_label = _window_label(entry.get("limit_window_seconds"), default_label)
    label = f"{label_prefix} ({base_label})" if label_prefix else base_label
    return Window(
        id=window_id,
        label=label,
        used_percent=used_pct,
        reset_at=reset_at,
    )


def parse_openai_usage(
    payload: str | bytes | dict[str, Any],
    *,
    fetched_at: datetime | None = None,
) -> Snapshot:
    """Parse `GET https://chatgpt.com/backend-api/wham/usage` JSON into a Snapshot."""
    if isinstance(payload, (str, bytes)):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            raise ParseError("OpenAI returned invalid JSON") from None
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ParseError("OpenAI returned unexpected payload type")

    if not isinstance(data, dict):
        raise ParseError("OpenAI returned non-object JSON")

    now = fetched_at or utc_now()
    windows: list[Window] = []

    rate_limit = data.get("rate_limit")
    if isinstance(rate_limit, dict):
        primary = _parse_window_entry(
            rate_limit.get("primary_window"),
            window_id="primary",
            default_label="5-hour",
            fetched_at=now,
        )
        if primary is not None:
            windows.append(primary)

        secondary = _parse_window_entry(
            rate_limit.get("secondary_window"),
            window_id="secondary",
            default_label="Weekly",
            fetched_at=now,
        )
        if secondary is not None:
            windows.append(secondary)

    review_limit = data.get("code_review_rate_limit")
    if isinstance(review_limit, dict):
        review_primary = _parse_window_entry(
            review_limit.get("primary_window"),
            window_id="code_review",
            default_label="Weekly",
            fetched_at=now,
            label_prefix="Code review",
        )
        if review_primary is not None:
            windows.append(review_primary)

    if not windows:
        raise ParseError("OpenAI usage response contained no limit windows")

    return Snapshot(
        provider_id="openai",
        windows=tuple(windows),
        fetched_at=now,
    )


class OpenAIProvider(Provider):
    """Fetches ChatGPT/Codex plan usage limits using `~/.codex/auth.json`."""

    id = "openai"
    name = "OpenAI"
    mark = "O"

    def __init__(
        self,
        *,
        auth_path: Path | None = None,
        usage_url: str = OPENAI_USAGE_URL,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._auth_path = auth_path
        self._usage_url = usage_url
        self._timeout_seconds = timeout_seconds

    def _resolved_auth_path(self) -> Path:
        return self._auth_path if self._auth_path is not None else default_codex_auth_path()

    def detect(self) -> bool:
        path = self._resolved_auth_path()
        if not path.is_file():
            return False
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(data, dict):
            return False
        tokens = data.get("tokens")
        if isinstance(tokens, dict):
            return bool(tokens.get("access_token") or tokens.get("accessToken"))
        return bool(data.get("access_token") or data.get("accessToken"))

    def fetch(self) -> Snapshot:
        path = self._resolved_auth_path()
        if not path.is_file():
            raise AuthError(OPENAI_AUTH_HINT)
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            raise AuthError(OPENAI_AUTH_HINT) from None

        access_token, account_id = parse_openai_credentials(raw)
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "User-Agent": "codex-cli",
        }
        if account_id:
            headers["ChatGPT-Account-Id"] = account_id

        data = https_get_json(
            self._usage_url,
            headers=headers,
            provider_name=self.name,
            expected_host=OPENAI_HOST,
            auth_hint=OPENAI_AUTH_HINT,
            timeout=self._timeout_seconds,
        )
        return parse_openai_usage(data)

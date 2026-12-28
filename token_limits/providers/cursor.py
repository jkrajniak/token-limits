"""Cursor ("Cursor (Grok Build)") usage provider."""

from __future__ import annotations

import base64
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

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

CURSOR_USAGE_URL = "https://cursor.com/api/usage-summary"
CURSOR_HOST = "cursor.com"
CURSOR_KEYCHAIN_SERVICE = "cursor-access-token"
CURSOR_STATE_DB = (
    Path.home()
    / "Library"
    / "Application Support"
    / "Cursor"
    / "User"
    / "globalStorage"
    / "state.vscdb"
)
CURSOR_AUTH_HINT = "Cursor login expired or missing. Open Cursor or run Cursor CLI login."


def build_cursor_session_cookie(
    access_token: str,
    *,
    now: datetime | None = None,
) -> str:
    """Build the WorkosCursorSessionToken cookie value from a Cursor JWT access token."""
    token = access_token.strip()
    if not token:
        raise AuthError(CURSOR_AUTH_HINT)

    # Already formatted as <user_id>::<jwt> or <user_id>%3A%3A<jwt>
    if "%3A%3A" in token:
        return token
    if "::" in token:
        user_part, jwt_part = token.split("::", 1)
        return f"{quote(user_part, safe='')}%3A%3A{jwt_part}"

    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError(CURSOR_AUTH_HINT)

    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
    except Exception:  # noqa: BLE001
        raise AuthError(CURSOR_AUTH_HINT) from None

    if not isinstance(payload, dict):
        raise AuthError(CURSOR_AUTH_HINT)

    expires_at = parse_iso_datetime(payload.get("exp"))
    current = now or utc_now()
    if expires_at is not None and expires_at <= current:
        raise AuthError("Cursor token expired. Open Cursor to sign in again.")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise AuthError(CURSOR_AUTH_HINT)

    user_id = sub.split("|", 1)[1] if "|" in sub else sub
    user_id = user_id.strip()
    if not user_id:
        raise AuthError(CURSOR_AUTH_HINT)

    return f"{quote(user_id, safe='')}%3A%3A{token}"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _format_cents(used_cents: float, limit_cents: float) -> str:
    return f"${used_cents / 100.0:.2f} / ${limit_cents / 100.0:.2f}"


def parse_cursor_usage(
    payload: str | bytes | dict[str, Any],
    *,
    fetched_at: datetime | None = None,
) -> Snapshot:
    """Parse `GET https://cursor.com/api/usage-summary` JSON into a Snapshot."""
    if isinstance(payload, (str, bytes)):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            raise ParseError("Cursor returned invalid JSON") from None
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ParseError("Cursor returned unexpected payload type")

    if not isinstance(data, dict):
        raise ParseError("Cursor returned non-object JSON")

    reset_at = parse_iso_datetime(data.get("billingCycleEnd"))
    windows: list[Window] = []

    individual = data.get("individualUsage")
    if isinstance(individual, dict):
        plan = individual.get("plan")
        if isinstance(plan, dict) and plan.get("enabled", True):
            total_pct = plan.get("totalPercentUsed")
            used = plan.get("used")
            limit = plan.get("limit")

            used_pct: float | None = None
            if _is_number(total_pct):
                used_pct = float(total_pct)
            elif _is_number(used) and _is_number(limit) and float(limit) > 0:
                used_pct = (float(used) / float(limit)) * 100.0

            if used_pct is not None:
                detail_parts: list[str] = []
                auto_pct = plan.get("autoPercentUsed")
                api_pct = plan.get("apiPercentUsed")
                if _is_number(auto_pct):
                    detail_parts.append(f"Auto {round(float(auto_pct))}%")
                if _is_number(api_pct):
                    detail_parts.append(f"API {round(float(api_pct))}%")
                windows.append(
                    Window(
                        id="plan",
                        label="Included plan",
                        used_percent=used_pct,
                        reset_at=reset_at,
                        detail=" · ".join(detail_parts) if detail_parts else None,
                    )
                )

        ind_on_demand = individual.get("onDemand")
        if (
            isinstance(ind_on_demand, dict)
            and ind_on_demand.get("enabled")
            and _is_number(ind_on_demand.get("limit"))
            and float(ind_on_demand["limit"]) > 0
            and _is_number(ind_on_demand.get("used"))
        ):
            used_c = float(ind_on_demand["used"])
            limit_c = float(ind_on_demand["limit"])
            windows.append(
                Window(
                    id="on_demand",
                    label="On-demand",
                    used_percent=(used_c / limit_c) * 100.0,
                    reset_at=reset_at,
                    detail=_format_cents(used_c, limit_c),
                )
            )

    # Team on-demand limit when individual on-demand has no personal limit
    has_individual_od = any(w.id == "on_demand" for w in windows)
    team = data.get("teamUsage")
    if not has_individual_od and isinstance(team, dict):
        team_od = team.get("onDemand")
        if (
            isinstance(team_od, dict)
            and team_od.get("enabled")
            and _is_number(team_od.get("limit"))
            and float(team_od["limit"]) > 0
            and _is_number(team_od.get("used"))
        ):
            used_c = float(team_od["used"])
            limit_c = float(team_od["limit"])
            windows.append(
                Window(
                    id="team_on_demand",
                    label="Team on-demand",
                    used_percent=(used_c / limit_c) * 100.0,
                    reset_at=reset_at,
                    detail=_format_cents(used_c, limit_c),
                )
            )

    if not windows and data.get("isUnlimited") is True:
        windows.append(
            Window(
                id="plan",
                label="Included plan",
                used_percent=0.0,
                reset_at=reset_at,
                detail="Unlimited",
            )
        )

    if not windows:
        raise ParseError("Cursor usage response contained no limit windows")

    return Snapshot(
        provider_id="cursor",
        windows=tuple(windows),
        fetched_at=fetched_at or utc_now(),
    )


def _read_vscdb_access_token(db_path: Path) -> str | None:
    """Read `cursorAuth/accessToken` from Cursor's state.vscdb in strictly read-only mode."""
    if not db_path.is_file():
        return None
    uri = f"file:{quote(str(db_path))}?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        row = conn.execute(
            "SELECT value FROM ItemTable WHERE key = ?",
            ("cursorAuth/accessToken",),
        ).fetchone()
        if row and row[0]:
            token = str(row[0]).strip()
            return token or None
        return None
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            conn.close()


class CursorProvider(Provider):
    """Fetches Cursor plan and on-demand usage limits."""

    id = "cursor"
    name = "Cursor (Grok Build)"
    mark = "G"

    def __init__(
        self,
        *,
        state_db_path: Path | None = None,
        keychain_service: str = CURSOR_KEYCHAIN_SERVICE,
        usage_url: str = CURSOR_USAGE_URL,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._state_db_path = state_db_path or CURSOR_STATE_DB
        self._keychain_service = keychain_service
        self._usage_url = usage_url
        self._timeout_seconds = timeout_seconds

    def detect(self) -> bool:
        if keychain_item_exists(self._keychain_service):
            return True
        return self._state_db_path.is_file()

    def _read_access_token(self) -> str:
        secret = read_keychain_secret(
            self._keychain_service,
            provider_name=self.name,
            timeout=self._timeout_seconds,
        )
        if secret:
            return secret
        vscdb_token = _read_vscdb_access_token(self._state_db_path)
        if vscdb_token:
            return vscdb_token
        raise AuthError(CURSOR_AUTH_HINT)

    def fetch(self) -> Snapshot:
        access_token = self._read_access_token()
        cookie_value = build_cursor_session_cookie(access_token)
        data = https_get_json(
            self._usage_url,
            headers={
                "Cookie": f"WorkosCursorSessionToken={cookie_value}",
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0",
            },
            provider_name=self.name,
            expected_host=CURSOR_HOST,
            auth_hint=CURSOR_AUTH_HINT,
            timeout=self._timeout_seconds,
        )
        return parse_cursor_usage(data)

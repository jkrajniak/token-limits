import base64
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from token_limits.model import AuthError, ParseError
from token_limits.providers.cursor import (
    CursorProvider,
    build_cursor_session_cookie,
    parse_cursor_usage,
)

FIXTURE = Path(__file__).parent / "fixtures" / "cursor_usage.json"


def _make_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "HS256"}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{hdr}.{body}.sig"


def test_build_cursor_session_cookie_and_expiry() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    valid = _make_jwt({"sub": "auth0|user_abc123", "exp": int(now.timestamp()) + 3600})
    cookie = build_cursor_session_cookie(valid, now=now)
    assert cookie == f"user_abc123%3A%3A{valid}"

    expired = _make_jwt({"sub": "auth0|user_abc123", "exp": int(now.timestamp()) - 10})
    with pytest.raises(AuthError, match="expired"):
        build_cursor_session_cookie(expired, now=now)


def test_parse_cursor_usage_fixture() -> None:
    snap = parse_cursor_usage(FIXTURE.read_text(encoding="utf-8"))
    assert snap.provider_id == "cursor"
    assert [w.label for w in snap.windows] == ["Included plan", "Team on-demand"]
    assert snap.windows[0].used_percent == pytest.approx(32.10753424657534)
    assert snap.windows[0].detail == "Auto 21% · API 100%"
    assert snap.windows[0].reset_at == datetime(2027, 1, 7, 9, 2, 22, tzinfo=UTC)
    assert snap.windows[1].used_percent == pytest.approx((26097 / 160000) * 100.0)
    assert snap.windows[1].detail == "$260.97 / $1600.00"


def test_parse_cursor_individual_ondemand_and_fallback_ratio() -> None:
    payload = {
        "billingCycleEnd": "2027-01-15T00:00:00.000Z",
        "individualUsage": {
            "plan": {"enabled": True, "used": 250, "limit": 500},
            "onDemand": {"enabled": True, "used": 1250, "limit": 5000},
        },
    }
    snap = parse_cursor_usage(payload)
    assert [w.label for w in snap.windows] == ["Included plan", "On-demand"]
    assert snap.windows[0].used_percent == pytest.approx(50.0)
    assert snap.windows[1].used_percent == pytest.approx(25.0)
    assert snap.windows[1].detail == "$12.50 / $50.00"


def test_parse_cursor_empty_raises() -> None:
    with pytest.raises(ParseError):
        parse_cursor_usage({})


def test_cursor_reads_vscdb_readonly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "state.vscdb"
    jwt = _make_jwt({"sub": "auth0|user_local", "exp": 2_000_000_000})
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO ItemTable VALUES (?, ?)", ("cursorAuth/accessToken", jwt))
    conn.commit()
    conn.close()

    monkeypatch.setattr("token_limits.providers.cursor.keychain_item_exists", lambda _s: False)
    monkeypatch.setattr("token_limits.providers.cursor.read_keychain_secret", lambda *_a, **_k: None)

    captured_headers: dict[str, str] = {}

    def fake_get(_url: str, *, headers: dict[str, str], **_kwargs):
        captured_headers.update(headers)
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    monkeypatch.setattr("token_limits.providers.cursor.https_get_json", fake_get)

    provider = CursorProvider(state_db_path=db_path)
    assert provider.detect() is True
    assert provider.name == "Cursor (Grok Build)"
    snap = provider.fetch()
    assert len(snap.windows) == 2
    assert captured_headers["Cookie"] == f"WorkosCursorSessionToken=user_local%3A%3A{jwt}"

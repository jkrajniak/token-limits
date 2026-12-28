import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from token_limits.model import AuthError, ParseError
from token_limits.providers.claude import (
    ClaudeProvider,
    parse_claude_credentials,
    parse_claude_usage,
)

FIXTURE = Path(__file__).parent / "fixtures" / "claude_usage.json"


def test_parse_claude_all_windows() -> None:
    snap = parse_claude_usage(FIXTURE.read_text(encoding="utf-8"))
    assert snap.provider_id == "claude"
    assert [w.label for w in snap.windows] == [
        "5-hour",
        "Weekly",
        "Weekly (Sonnet)",
        "Weekly (Opus)",
    ]
    assert [w.used_percent for w in snap.windows] == [9.0, 18.0, 42.0, 75.0]
    assert snap.windows[0].reset_at == datetime(2026, 12, 28, 13, 30, 0, tzinfo=UTC)
    assert snap.windows[1].reset_at == datetime(2026, 12, 29, 13, 0, 0, tzinfo=UTC)


def test_parse_claude_dynamic_model_window() -> None:
    payload = {
        "five_hour": {"utilization": 12.0, "resets_at": None},
        "seven_day": {"utilization": 25.0, "resets_at": None},
        "seven_day_haiku": {"utilization": 5.0, "resets_at": None},
    }
    snap = parse_claude_usage(payload)
    assert [w.label for w in snap.windows] == ["5-hour", "Weekly", "Weekly (Haiku)"]


def test_parse_claude_credentials_valid_and_expired() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    future_ms = int((now.timestamp() + 3600) * 1000)
    past_ms = int((now.timestamp() - 60) * 1000)

    valid_raw = json.dumps(
        {"claudeAiOauth": {"accessToken": "tok-valid", "expiresAt": future_ms}}
    )
    assert parse_claude_credentials(valid_raw, now=now) == "tok-valid"

    expired_raw = json.dumps(
        {"claudeAiOauth": {"accessToken": "tok-expired", "expiresAt": past_ms}}
    )
    with pytest.raises(AuthError, match="expired"):
        parse_claude_credentials(expired_raw, now=now)


def test_parse_claude_empty_payload_raises() -> None:
    with pytest.raises(ParseError):
        parse_claude_usage({})


def test_claude_fallback_to_credentials_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    creds = tmp_path / ".credentials.json"
    creds.write_text(
        json.dumps({"claudeAiOauth": {"accessToken": "file-token"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "token_limits.providers.claude.keychain_item_exists",
        lambda _svc: False,
    )
    monkeypatch.setattr(
        "token_limits.providers.claude.read_keychain_secret",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        "token_limits.providers.claude.https_get_json",
        lambda *_args, **_kwargs: json.loads(FIXTURE.read_text(encoding="utf-8")),
    )

    provider = ClaudeProvider(credentials_path=creds)
    assert provider.detect() is True
    snap = provider.fetch()
    assert len(snap.windows) == 4

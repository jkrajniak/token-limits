import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from token_limits.model import AuthError, ParseError
from token_limits.providers.openai import (
    OpenAIProvider,
    parse_openai_credentials,
    parse_openai_usage,
)

FIXTURE = Path(__file__).parent / "fixtures" / "openai_usage.json"


def _make_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "RS256"}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{hdr}.{body}.sig"


def test_parse_openai_usage_fixture() -> None:
    fetched = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    snap = parse_openai_usage(FIXTURE.read_text(encoding="utf-8"), fetched_at=fetched)
    assert snap.provider_id == "openai"
    assert [w.label for w in snap.windows] == [
        "5-hour",
        "Weekly",
        "Code review (Weekly)",
    ]
    assert [w.used_percent for w in snap.windows] == [27.0, 64.0, 15.0]
    assert snap.windows[0].reset_at == datetime.fromtimestamp(1798468800, tz=UTC)
    assert snap.windows[2].reset_at == fetched + timedelta(seconds=300000)


def test_openai_signed_out_missing_auth_file(tmp_path: Path) -> None:
    provider = OpenAIProvider(auth_path=tmp_path / "missing-auth.json")
    assert provider.detect() is False
    with pytest.raises(AuthError, match="codex login"):
        provider.fetch()


def test_parse_openai_credentials_account_id_from_id_token_and_expiry() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    access = _make_jwt({"exp": int(now.timestamp()) + 3600})
    id_tok = _make_jwt({"https://api.openai.com/auth": {"chatgpt_account_id": "acct-123"}})
    tok, acct = parse_openai_credentials(
        {"tokens": {"access_token": access, "id_token": id_tok}},
        now=now,
    )
    assert tok == access
    assert acct == "acct-123"

    expired = _make_jwt({"exp": int(now.timestamp()) - 10})
    with pytest.raises(AuthError, match="expired"):
        parse_openai_credentials({"tokens": {"access_token": expired}}, now=now)


def test_parse_openai_empty_raises() -> None:
    with pytest.raises(ParseError):
        parse_openai_usage({})


def test_openai_fetch_sends_expected_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    auth_file = tmp_path / "auth.json"
    auth_file.write_text(
        json.dumps({"tokens": {"access_token": "tok-abc", "account_id": "acct-xyz"}}),
        encoding="utf-8",
    )
    captured: dict[str, str] = {}

    def fake_get(_url: str, *, headers: dict[str, str], **_kwargs):
        captured.update(headers)
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    monkeypatch.setattr("token_limits.providers.openai.https_get_json", fake_get)

    provider = OpenAIProvider(auth_path=auth_file)
    assert provider.detect() is True
    snap = provider.fetch()
    assert len(snap.windows) == 3
    assert captured["Authorization"] == "Bearer tok-abc"
    assert captured["ChatGPT-Account-Id"] == "acct-xyz"

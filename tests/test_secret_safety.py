"""Verify that no built-in provider leaks credentials in logs or errors across failure paths."""

from __future__ import annotations

import base64
import io
import json
import logging
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from token_limits.model import ProviderError
from token_limits.providers.antigravity import AntigravityProvider
from token_limits.providers.claude import ClaudeProvider
from token_limits.providers.cursor import CursorProvider
from token_limits.providers.openai import OpenAIProvider
from token_limits.scheduler import Scheduler

MARKER = "SECRET_MARKER_TOKEN_9f8e7d6c5b4a"


def _jwt_with_marker(*, exp: int, sub: str = "auth0|user_test") -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "HS256"}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(
        json.dumps({"sub": sub, "exp": exp, "nonce": MARKER}).encode()
    ).decode().rstrip("=")
    return f"{hdr}.{body}.{MARKER}"


def _assert_no_marker(message: str, caplog: pytest.LogCaptureFixture) -> None:
    assert MARKER not in message, f"Marker leaked in error message: {message}"
    for record in caplog.records:
        rendered = record.getMessage()
        assert MARKER not in rendered, f"Marker leaked in log: {rendered}"


def _make_http_error(code: int, body: str = "") -> HTTPError:
    return HTTPError(
        url="https://example.invalid/usage",
        code=code,
        msg=f"err {MARKER}",
        hdrs={},  # type: ignore[arg-type]
        fp=io.BytesIO(body.encode("utf-8")),
    )


def _run_via_scheduler(provider, caplog: pytest.LogCaptureFixture) -> None:
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        try:
            provider.fetch()
            raise AssertionError(f"Expected {provider.id} failure path to raise")
        except ProviderError as exc:
            _assert_no_marker(str(exc), caplog)

    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        sched = Scheduler([provider], timeout_seconds=2.0)
        sched.refresh_now()
        assert sched.wait_idle(timeout=2.0)
        state = sched.get_state(provider.id)
        assert state is not None and state.error is not None
        _assert_no_marker(state.error, caplog)


def test_claude_never_leaks_marker_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    valid_creds = json.dumps(
        {"claudeAiOauth": {"accessToken": MARKER, "expiresAt": 4_000_000_000_000}}
    )
    expired_creds = json.dumps(
        {"claudeAiOauth": {"accessToken": MARKER, "expiresAt": 1_000_000_000_000}}
    )
    bad_json_creds = f"not-json-{MARKER}"

    # 1. Expired token
    monkeypatch.setattr(
        "token_limits.providers.claude.read_keychain_secret",
        lambda *_a, **_k: expired_creds,
    )
    _run_via_scheduler(ClaudeProvider(credentials_path=tmp_path / "none"), caplog)

    # 2. Malformed credentials JSON containing marker
    monkeypatch.setattr(
        "token_limits.providers.claude.read_keychain_secret",
        lambda *_a, **_k: bad_json_creds,
    )
    _run_via_scheduler(ClaudeProvider(credentials_path=tmp_path / "none"), caplog)

    # 3. Keychain error whose stderr contains marker
    monkeypatch.setattr(
        "token_limits.providers.claude.read_keychain_secret",
        ClaudeProvider._read_raw_credentials,
    )
    monkeypatch.undo()
    monkeypatch.setattr(
        "token_limits.providers._common.subprocess.run",
        lambda *_a, **_k: subprocess.CompletedProcess(
            args=[], returncode=36, stdout="", stderr=f"denied {MARKER}"
        ),
    )
    _run_via_scheduler(ClaudeProvider(credentials_path=tmp_path / "none"), caplog)

    # 4. Network / HTTP / parse errors while sending marker token
    monkeypatch.setattr(
        "token_limits.providers.claude.read_keychain_secret",
        lambda *_a, **_k: valid_creds,
    )
    for exc in (
        _make_http_error(401, f"invalid {MARKER}"),
        _make_http_error(403, f"forbidden {MARKER}"),
        _make_http_error(429, f"rate limit {MARKER}"),
        _make_http_error(500, f"server {MARKER}"),
        URLError(f"boom {MARKER}"),
        TimeoutError(f"timeout {MARKER}"),
    ):
        monkeypatch.setattr(
            "token_limits.providers._common.urlopen",
            lambda *_a, _e=exc, **_k: (_ for _ in ()).throw(_e),
        )
        _run_via_scheduler(ClaudeProvider(credentials_path=tmp_path / "none"), caplog)

    # 5. Invalid JSON response containing marker
    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return f"<html>{MARKER}</html>".encode()

    monkeypatch.setattr("token_limits.providers._common.urlopen", lambda *_a, **_k: _FakeResp())
    _run_via_scheduler(ClaudeProvider(credentials_path=tmp_path / "none"), caplog)


def test_cursor_never_leaks_marker_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    valid_jwt = _jwt_with_marker(exp=4_000_000_000)
    expired_jwt = _jwt_with_marker(exp=1_000_000_000)

    # 1. Expired JWT
    monkeypatch.setattr(
        "token_limits.providers.cursor.read_keychain_secret",
        lambda *_a, **_k: expired_jwt,
    )
    _run_via_scheduler(CursorProvider(state_db_path=tmp_path / "none.db"), caplog)

    # 2. Malformed raw token
    monkeypatch.setattr(
        "token_limits.providers.cursor.read_keychain_secret",
        lambda *_a, **_k: f"bad-{MARKER}",
    )
    _run_via_scheduler(CursorProvider(state_db_path=tmp_path / "none.db"), caplog)

    # 3. HTTP / network failures
    monkeypatch.setattr(
        "token_limits.providers.cursor.read_keychain_secret",
        lambda *_a, **_k: valid_jwt,
    )
    for exc in (
        _make_http_error(401, MARKER),
        _make_http_error(429, MARKER),
        _make_http_error(503, MARKER),
        URLError(MARKER),
    ):
        monkeypatch.setattr(
            "token_limits.providers._common.urlopen",
            lambda *_a, _e=exc, **_k: (_ for _ in ()).throw(_e),
        )
        _run_via_scheduler(CursorProvider(state_db_path=tmp_path / "none.db"), caplog)


def test_openai_never_leaks_marker_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    auth_file = tmp_path / "auth.json"

    # 1. Expired JWT
    auth_file.write_text(
        json.dumps({"tokens": {"access_token": _jwt_with_marker(exp=1_000_000_000)}}),
        encoding="utf-8",
    )
    _run_via_scheduler(OpenAIProvider(auth_path=auth_file), caplog)

    # 2. Malformed auth.json containing marker
    auth_file.write_text(f"broken-{MARKER}", encoding="utf-8")
    _run_via_scheduler(OpenAIProvider(auth_path=auth_file), caplog)

    # 3. HTTP / network failures
    auth_file.write_text(
        json.dumps(
            {
                "tokens": {
                    "access_token": _jwt_with_marker(exp=4_000_000_000),
                    "account_id": f"acct-{MARKER}",
                }
            }
        ),
        encoding="utf-8",
    )
    for exc in (
        _make_http_error(401, MARKER),
        _make_http_error(429, MARKER),
        _make_http_error(500, MARKER),
        URLError(MARKER),
    ):
        monkeypatch.setattr(
            "token_limits.providers._common.urlopen",
            lambda *_a, _e=exc, **_k: (_ for _ in ()).throw(_e),
        )
        _run_via_scheduler(OpenAIProvider(auth_path=auth_file), caplog)


def test_antigravity_never_leaks_marker_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_bin = tmp_path / "agy"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    for result in (
        subprocess.CompletedProcess([], 1, stdout=MARKER, stderr=f"error {MARKER}"),
        subprocess.CompletedProcess([], 1, stdout="", stderr=f"not logged in {MARKER}"),
        subprocess.CompletedProcess([], 2, stdout="", stderr=f"unknown flag {MARKER}"),
        subprocess.CompletedProcess([], 0, stdout=f"not json {MARKER}", stderr=""),
        subprocess.CompletedProcess(
            [],
            0,
            stdout=json.dumps({"status": "ERROR", "error": f"failed {MARKER}"}),
            stderr="",
        ),
    ):
        monkeypatch.setattr(
            "token_limits.providers.antigravity.subprocess.run",
            lambda *_a, _r=result, **_k: _r,
        )
        _run_via_scheduler(AntigravityProvider(binary_path=fake_bin), caplog)

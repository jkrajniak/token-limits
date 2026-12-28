import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from token_limits.model import AuthError, ParseError, ProviderUnavailableError
from token_limits.providers.antigravity import (
    AntigravityProvider,
    parse_antigravity_usage,
)

FIXTURE = Path(__file__).parent / "fixtures" / "antigravity_usage.json"


def test_parse_antigravity_both_groups() -> None:
    snap = parse_antigravity_usage(FIXTURE.read_text(encoding="utf-8"))
    assert snap.provider_id == "antigravity"
    assert len(snap.windows) == 4

    labels = [w.label for w in snap.windows]
    assert labels == [
        "Gemini Models (5-hour)",
        "Gemini Models (Weekly)",
        "Claude and GPT models (5-hour)",
        "Claude and GPT models (Weekly)",
    ]
    assert [w.id for w in snap.windows] == [
        "gemini-5h",
        "gemini-weekly",
        "3p-5h",
        "3p-weekly",
    ]

    assert snap.windows[0].used_percent == pytest.approx((1.0 - 0.8285492658615112) * 100.0)
    assert snap.windows[0].reset_at == datetime(2026, 12, 28, 9, 47, 12, tzinfo=UTC)
    assert snap.windows[1].used_percent == pytest.approx((1.0 - 0.7573327422142029) * 100.0)
    assert snap.windows[1].reset_at == datetime(2027, 1, 3, 8, 53, 19, tzinfo=UTC)
    assert snap.windows[2].used_percent == pytest.approx(0.0)
    assert snap.windows[2].reset_at is None
    assert snap.windows[3].used_percent == pytest.approx(0.0)
    assert snap.windows[3].reset_at is None


def test_parse_antigravity_invalid_json_and_old_output() -> None:
    with pytest.raises(ParseError):
        parse_antigravity_usage("not json")

    with pytest.raises(ProviderUnavailableError, match="update"):
        parse_antigravity_usage({"status": "SUCCESS"})


def test_antigravity_missing_cli(tmp_path: Path) -> None:
    provider = AntigravityProvider(binary_path=tmp_path / "missing-agy")
    assert provider.detect() is False
    with pytest.raises(ProviderUnavailableError, match="not found"):
        provider.fetch()


def test_antigravity_old_cli_flag_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_bin = tmp_path / "agy"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    def fake_run(*_args, **_kwargs):
        return subprocess.CompletedProcess(
            args=[str(fake_bin), "usage", "--json"],
            returncode=2,
            stdout="",
            stderr="Error: unknown flag: --json",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = AntigravityProvider(binary_path=fake_bin)
    assert provider.detect() is True
    with pytest.raises(ProviderUnavailableError, match="Update"):
        provider.fetch()


def test_antigravity_not_logged_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_bin = tmp_path / "agy"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    def fake_run(*_args, **_kwargs):
        return subprocess.CompletedProcess(
            args=[str(fake_bin), "usage", "--json"],
            returncode=1,
            stdout="",
            stderr="Not logged in",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = AntigravityProvider(binary_path=fake_bin)
    with pytest.raises(AuthError, match="agy login"):
        provider.fetch()

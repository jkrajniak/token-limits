# ruff: noqa: E402
from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

AppKit = pytest.importorskip("AppKit")
Foundation = pytest.importorskip("Foundation")

from token_limits.config import AppConfig, load_config
from token_limits.model import Severity, Snapshot, Window
from token_limits.providers.base import Provider
from token_limits.providers.loader import UserProviderLoadError
from token_limits.scheduler import ProviderState
from token_limits.ui.app import MenuBarController
from token_limits.ui.menu import (
    build_ring_specs,
    format_age,
    format_countdown,
    format_window_percent,
    populate_menu,
)


class _FakeProvider(Provider):
    def __init__(self, pid: str, name: str, mark: str, fetch_fn) -> None:
        self.id = pid
        self.name = name
        self.mark = mark
        self._fetch_fn = fetch_fn
        self.calls = 0

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        self.calls += 1
        return self._fetch_fn(self.calls)


def test_formatting_countdown_age_and_percent() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    assert format_countdown(None, now=now) == ""
    assert format_countdown(now + timedelta(seconds=10), now=now) == "resets soon"
    assert format_countdown(now + timedelta(minutes=25), now=now) == "resets in 25m"
    assert format_countdown(now + timedelta(hours=2, minutes=15), now=now) == "resets in 2h 15m"
    assert format_countdown(now + timedelta(days=3, hours=4), now=now) == "resets in 3d 4h"

    assert format_age(None, now=now) == "never"
    assert format_age(now - timedelta(seconds=20), now=now) == "just now"
    assert format_age(now - timedelta(minutes=7), now=now) == "7m ago"
    assert format_age(now - timedelta(hours=3), now=now) == "3h ago"

    w = Window("5-hour", 95.0)
    assert format_window_percent(w, remaining=False) == "95%"
    assert format_window_percent(w, remaining=True) == "5% left"


def test_dropdown_used_remaining_stale_and_errors() -> None:
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
    p1 = _FakeProvider("claude", "Claude", "C", lambda _: Snapshot("claude"))
    p2 = _FakeProvider("openai", "OpenAI", "O", lambda _: Snapshot("openai"))

    snap_ok = Snapshot(
        "claude",
        (
            Window("5-hour", 95.0, reset_at=now + timedelta(hours=2)),
            Window("Weekly", 40.0, reset_at=None),
        ),
        fetched_at=now - timedelta(minutes=12),
    ).as_stale("Rate limited (HTTP 429)")

    states = {
        "claude": ProviderState(
            provider_id="claude",
            snapshot=snap_ok,
            error="Rate limited (HTTP 429)",
            stale=True,
            last_success_at=now - timedelta(minutes=12),
        ),
        "openai": ProviderState(
            provider_id="openai",
            snapshot=None,
            error="Not signed in to OpenAI. Run `codex login` to sign in.",
            stale=False,
        ),
    }

    cfg_used = AppConfig(
        enabled_providers=["claude", "openai"],
        display_mode="used",
        show_percent=True,
    )
    rings_used = build_ring_specs([p1, p2], states, cfg_used)
    assert len(rings_used) == 2
    assert rings_used[0].used_percent == 95.0
    assert rings_used[0].display_percent == 95.0
    assert rings_used[0].severity is Severity.CRITICAL
    assert rings_used[0].stale is True
    assert rings_used[1].used_percent is None

    menu_used = AppKit.NSMenu.alloc().init()
    populate_menu(
        menu_used,
        all_providers=[p1, p2],
        states=states,
        config=cfg_used,
        user_provider_errors=[UserProviderLoadError("bad.py", "SyntaxError: invalid")],
        now=now,
    )
    titles_used = [item.title() for item in menu_used.itemArray() if not item.isSeparatorItem()]
    assert any("Claude" in t and "Stale" in t for t in titles_used)
    assert any("Stale (12m ago): Rate limited (HTTP 429)" in t for t in titles_used)
    assert any("5-hour: 95% (resets in 2h)" in t for t in titles_used)
    assert any("Weekly: 40%" in t and "resets" not in t for t in titles_used)
    assert any("codex login" in t for t in titles_used)
    assert any("bad.py" in t for t in titles_used)

    # Remaining mode: 95% used -> "5% left" in critical severity
    cfg_rem = AppConfig(
        enabled_providers=["claude", "openai"],
        display_mode="remaining",
        show_percent=True,
    )
    rings_rem = build_ring_specs([p1, p2], states, cfg_rem)
    assert rings_rem[0].display_percent == 5.0
    assert rings_rem[0].severity is Severity.CRITICAL

    menu_rem = AppKit.NSMenu.alloc().init()
    populate_menu(menu_rem, all_providers=[p1, p2], states=states, config=cfg_rem, now=now)
    titles_rem = [item.title() for item in menu_rem.itemArray() if not item.isSeparatorItem()]
    assert any("5-hour: 5% left (resets in 2h)" in t for t in titles_rem)


def test_scheduler_ui_responsiveness_while_provider_sleeps(tmp_path: Path) -> None:
    release = threading.Event()
    fast = _FakeProvider(
        "fast",
        "Fast",
        "F",
        lambda _: Snapshot("fast", (Window("5-hour", 25.0),)),
    )

    def _sleepy(_call: int) -> Snapshot:
        release.wait(timeout=3.0)
        return Snapshot("slow", (Window("5-hour", 10.0),))

    slow = _FakeProvider("slow", "Slow", "S", _sleepy)

    cfg = load_config([fast, slow], path=tmp_path / "config.toml")
    controller = MenuBarController.alloc().initWithProviders_config_userErrors_launchAgentPath_(
        [fast, slow],
        cfg,
        [],
        tmp_path / "agent.plist",
    )

    t0 = time.monotonic()
    controller.start(attach_status_bar=False, refresh_immediately=True)
    # Trigger manual refresh and open menu while `slow` is still sleeping
    controller.refreshNow_(None)
    controller.menuWillOpen_(controller.menu)
    elapsed = time.monotonic() - t0
    assert elapsed < 0.5, f"UI blocked while provider slept ({elapsed:.2f}s)"

    # Pump main runloop briefly so fast provider's main-thread callback executes
    Foundation.NSRunLoop.currentRunLoop().runUntilDate_(
        Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.15)
    )
    fast_state = controller.scheduler.get_state("fast")
    assert fast_state is not None and fast_state.snapshot is not None
    assert fast_state.snapshot.windows[0].used_percent == 25.0

    release.set()
    assert controller.scheduler.wait_idle(timeout=2.0)
    controller.shutdown()


def test_menu_settings_persist_across_restart(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    plist_path = tmp_path / "com.token-limits.app.plist"
    p1 = _FakeProvider("claude", "Claude", "C", lambda _: Snapshot("claude", (Window("5h", 10.0),)))
    p2 = _FakeProvider("cursor", "Cursor (Grok Build)", "G", lambda _: Snapshot("cursor", (Window("Plan", 20.0),)))

    cfg = load_config([p1, p2], path=cfg_path)
    controller = MenuBarController.alloc().initWithProviders_config_userErrors_launchAgentPath_(
        [p1, p2],
        cfg,
        [],
        plist_path,
    )
    controller.start(attach_status_bar=False, refresh_immediately=False)

    # Toggle show percent, remaining mode, disable cursor, enable start-at-login
    controller.toggleShowPercent_(None)
    controller.setRemainingMode_(None)
    dummy_sender = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Cursor", None, "")
    dummy_sender.setRepresentedObject_("cursor")
    controller.toggleProvider_(dummy_sender)
    controller.toggleStartAtLogin_(None)
    controller.shutdown()

    # Reload from disk as if restarted
    reloaded = load_config([p1, p2], path=cfg_path)
    assert reloaded.show_percent is True
    assert reloaded.display_mode == "remaining"
    assert reloaded.enabled_providers == ["claude"]
    assert plist_path.is_file()

    # Disable start at login and switch back to used mode
    controller2 = MenuBarController.alloc().initWithProviders_config_userErrors_launchAgentPath_(
        [p1, p2],
        reloaded,
        [],
        plist_path,
    )
    controller2.setUsedMode_(None)
    controller2.toggleStartAtLogin_(None)
    controller2.shutdown()

    reloaded2 = load_config([p1, p2], path=cfg_path)
    assert reloaded2.display_mode == "used"
    assert not plist_path.exists()

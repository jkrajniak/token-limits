# ruff: noqa: E402
from __future__ import annotations

from pathlib import Path

import pytest

AppKit = pytest.importorskip("AppKit")

from token_limits.config import load_config
from token_limits.model import Snapshot, Window
from token_limits.providers.base import Provider
from token_limits.scheduler import ProviderState
from token_limits.ui.app import MenuBarController
from token_limits.ui.settings import SettingsWindowController


class _FakeProvider(Provider):
    def __init__(self, pid: str, name: str, mark: str, windows: tuple[Window, ...]) -> None:
        self.id = pid
        self.name = name
        self.mark = mark
        self._windows = windows

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        return Snapshot(provider_id=self.id, windows=self._windows)


def test_settings_window_edits_persist_and_apply_live(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    plist_path = tmp_path / "com.token-limits.app.plist"

    p1 = _FakeProvider(
        "claude",
        "Claude",
        "C",
        (Window("5-hour", 20.0, id="five_hour"), Window("Weekly", 65.0, id="seven_day")),
    )
    p2 = _FakeProvider(
        "cursor",
        "Cursor (Grok Build)",
        "G",
        (Window("Included plan", 30.0, id="plan"),),
    )

    cfg = load_config([p1, p2], path=cfg_path)
    controller = MenuBarController.alloc().initWithProviders_config_userErrors_launchAgentPath_(
        [p1, p2],
        cfg,
        [],
        plist_path,
    )
    controller.start(attach_status_bar=False, refresh_immediately=False)

    # Seed states so headline popup populates real window labels
    states = {
        "claude": ProviderState(provider_id="claude", snapshot=p1.fetch()),
        "cursor": ProviderState(provider_id="cursor", snapshot=p2.fetch()),
    }
    settings = SettingsWindowController.alloc().initWithProviders_config_userErrors_launchAgentPath_getStates_onChange_(
        [p1, p2],
        cfg,
        [],
        plist_path,
        lambda: states,
        controller._on_settings_changed,
    )
    win = settings.window
    assert win.title() == "TokenLimits Settings"

    # Toggle display mode to remaining
    settings._mode_seg.setSelectedSegment_(1)
    settings.displayModeChanged_(settings._mode_seg)
    assert cfg.display_mode == "remaining"

    # Toggle show percent
    settings._show_percent_check.setState_(AppKit.NSControlStateValueOn)
    settings.showPercentChanged_(settings._show_percent_check)
    assert cfg.show_percent is True

    # Adjust thresholds
    settings._warning_field.setStringValue_("65")
    settings._critical_field.setStringValue_("85")
    settings.thresholdsChanged_(None)
    assert cfg.warning_threshold == 65.0
    assert cfg.critical_threshold == 85.0

    # Change refresh interval to 10 minutes (index 3 -> 600s)
    settings._refresh_popup.selectItemAtIndex_(3)
    settings.refreshIntervalChanged_(settings._refresh_popup)
    assert cfg.refresh_interval_seconds == 600
    assert controller.scheduler.interval_seconds == 600.0

    # Choose specific headline window for claude ("5-hour" -> index 1 -> "five_hour")
    claude_popup = settings._headline_popups["claude"]
    claude_popup.selectItemAtIndex_(1)
    settings.headlinePopupChanged_(claude_popup)
    assert cfg.headline_windows["claude"] == "five_hour"

    # Disable cursor via provider checkbox
    cursor_chk = settings._provider_checks["cursor"]
    cursor_chk.setState_(AppKit.NSControlStateValueOff)
    settings.providerCheckboxChanged_(cursor_chk)
    assert cfg.enabled_providers == ["claude"]

    # Toggle Start at Login on
    settings._login_check.setState_(AppKit.NSControlStateValueOn)
    settings.startAtLoginChanged_(settings._login_check)
    assert plist_path.is_file()

    controller.shutdown()

    # Reload from TOML to confirm everything persisted
    reloaded = load_config([p1, p2], path=cfg_path)
    assert reloaded.display_mode == "remaining"
    assert reloaded.show_percent is True
    assert reloaded.warning_threshold == 65.0
    assert reloaded.critical_threshold == 85.0
    assert reloaded.refresh_interval_seconds == 600
    assert reloaded.headline_windows == {"claude": "five_hour"}
    assert reloaded.enabled_providers == ["claude"]

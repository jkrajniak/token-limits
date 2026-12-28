"""Native macOS Settings window for TokenLimits."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

import AppKit
import Foundation
import objc

from token_limits.config import AppConfig, save_config
from token_limits.launch_agent import is_start_at_login_enabled, set_start_at_login
from token_limits.providers.base import Provider
from token_limits.providers.loader import UserProviderLoadError
from token_limits.scheduler import ProviderState

WINDOW_WIDTH = 480.0
CONTENT_PAD = 20.0
AUTO_HEADLINE_LABEL = "Auto (highest used)"

REFRESH_CHOICES: tuple[tuple[str, int], ...] = (
    ("Every 1 minute", 60),
    ("Every 2 minutes", 120),
    ("Every 5 minutes", 300),
    ("Every 10 minutes", 600),
    ("Every 15 minutes", 900),
    ("Every 30 minutes", 1800),
)


def _make_label(
    text: str,
    frame,
    *,
    bold: bool = False,
    size: float = 13.0,
    secondary: bool = False,
    align: int = AppKit.NSTextAlignmentLeft,
) -> AppKit.NSTextField:
    field = AppKit.NSTextField.labelWithString_(text)
    field.setFrame_(frame)
    field.setFont_(
        AppKit.NSFont.boldSystemFontOfSize_(size)
        if bold
        else AppKit.NSFont.systemFontOfSize_(size)
    )
    field.setTextColor_(
        AppKit.NSColor.secondaryLabelColor() if secondary else AppKit.NSColor.labelColor()
    )
    field.setAlignment_(align)
    return field


def _make_separator(x: float, y: float, width: float) -> AppKit.NSBox:
    box = AppKit.NSBox.alloc().initWithFrame_(Foundation.NSMakeRect(x, y, width, 1.0))
    box.setBoxType_(AppKit.NSBoxSeparator)
    return box


class SettingsWindowController(Foundation.NSObject):
    """Manages the native AppKit Settings window with live-applying controls."""

    def initWithProviders_config_userErrors_launchAgentPath_getStates_onChange_(
        self,
        all_providers: Sequence[Provider],
        config: AppConfig,
        user_errors: Sequence[UserProviderLoadError],
        launch_agent_path: Path | None,
        get_states: Callable[[], dict[str, ProviderState]],
        on_change: Callable[[str | None], None],
    ):
        self = objc.super(SettingsWindowController, self).init()
        if self is None:
            return None
        self._all_providers: list[Provider] = list(all_providers)
        self._config: AppConfig = config
        self._user_errors: list[UserProviderLoadError] = list(user_errors)
        self._launch_agent_path: Path | None = launch_agent_path
        self._get_states = get_states
        self._on_change = on_change

        self._window: AppKit.NSWindow | None = None
        self._provider_checks: dict[str, AppKit.NSButton] = {}
        self._headline_popups: dict[str, AppKit.NSPopUpButton] = {}
        self._headline_ids: dict[str, list[str | None]] = {}
        self._mode_seg: AppKit.NSSegmentedControl | None = None
        self._show_percent_check: AppKit.NSButton | None = None
        self._warning_field: AppKit.NSTextField | None = None
        self._critical_field: AppKit.NSTextField | None = None
        self._refresh_popup: AppKit.NSPopUpButton | None = None
        self._login_check: AppKit.NSButton | None = None
        self._error_label: AppKit.NSTextField | None = None
        self._centered = False
        return self

    @property
    def window(self) -> AppKit.NSWindow:
        if self._window is None:
            self._build_window()
        assert self._window is not None
        return self._window

    @objc.python_method
    def show(self) -> None:
        win = self.window
        self.sync_from_config()
        if not self._centered:
            win.center()
            self._centered = True
        if AppKit.NSApp is not None:
            AppKit.NSApp.activateIgnoringOtherApps_(True)
        win.makeKeyAndOrderFront_(None)

    @objc.python_method
    def close(self) -> None:
        if self._window is not None:
            self._window.orderOut_(None)

    @objc.python_method
    def _build_window(self) -> None:
        num_providers = max(1, len(self._all_providers))
        has_errors = bool(self._config.load_error or self._user_errors)
        extra_err_h = 34.0 if has_errors else 0.0
        providers_h = 26.0 + num_providers * 30.0
        display_h = 128.0
        general_h = 84.0
        footer_h = 46.0
        height = CONTENT_PAD * 2 + extra_err_h + providers_h + display_h + general_h + footer_h + 36.0

        style = (
            AppKit.NSWindowStyleMaskTitled
            | AppKit.NSWindowStyleMaskClosable
            | AppKit.NSWindowStyleMaskMiniaturizable
        )
        win = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0.0, 0.0, WINDOW_WIDTH, height),
            style,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        win.setTitle_("TokenLimits Settings")
        win.setReleasedWhenClosed_(False)

        content = win.contentView()
        inner_w = WINDOW_WIDTH - CONTENT_PAD * 2
        y = height - CONTENT_PAD

        # Optional config / user provider error banner
        if has_errors:
            y -= 28.0
            err_msg = self._config.load_error or (
                f"{len(self._user_errors)} user provider error(s) — check dropdown or config.toml"
            )
            err_lbl = _make_label(
                err_msg,
                Foundation.NSMakeRect(CONTENT_PAD, y, inner_w, 24.0),
                size=11.5,
            )
            err_lbl.setTextColor_(AppKit.NSColor.systemRedColor())
            content.addSubview_(err_lbl)
            self._error_label = err_lbl
            y -= 6.0

        # --- Providers Section ---
        y -= 20.0
        content.addSubview_(
            _make_label(
                "Providers",
                Foundation.NSMakeRect(CONTENT_PAD, y, 200.0, 20.0),
                bold=True,
                size=13.0,
            )
        )
        content.addSubview_(
            _make_label(
                "Headline ring window",
                Foundation.NSMakeRect(CONTENT_PAD + inner_w - 190.0, y + 1.0, 190.0, 18.0),
                size=11.0,
                secondary=True,
                align=AppKit.NSTextAlignmentRight,
            )
        )
        y -= 6.0

        self._provider_checks.clear()
        self._headline_popups.clear()
        for provider in self._all_providers:
            y -= 30.0
            chk = AppKit.NSButton.checkboxWithTitle_target_action_(
                f"{provider.name} · {provider.mark}",
                self,
                "providerCheckboxChanged:",
            )
            chk.setFrame_(Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 4.0, 225.0, 22.0))
            chk.setIdentifier_(provider.id)
            content.addSubview_(chk)
            self._provider_checks[provider.id] = chk

            popup = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(
                Foundation.NSMakeRect(CONTENT_PAD + inner_w - 195.0, y + 2.0, 195.0, 25.0),
                False,
            )
            popup.setTarget_(self)
            popup.setAction_("headlinePopupChanged:")
            popup.setIdentifier_(provider.id)
            content.addSubview_(popup)
            self._headline_popups[provider.id] = popup

        y -= 12.0
        content.addSubview_(_make_separator(CONTENT_PAD, y, inner_w))

        # --- Display Section ---
        y -= 28.0
        content.addSubview_(
            _make_label(
                "Display",
                Foundation.NSMakeRect(CONTENT_PAD, y, inner_w, 20.0),
                bold=True,
                size=13.0,
            )
        )

        # Percentage mode segmented control
        y -= 32.0
        content.addSubview_(
            _make_label(
                "Percentage mode:",
                Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 3.0, 150.0, 20.0),
                size=12.5,
            )
        )
        seg = AppKit.NSSegmentedControl.segmentedControlWithLabels_trackingMode_target_action_(
            ["Used (%)", "Remaining (%)"],
            AppKit.NSSegmentSwitchTrackingSelectOne,
            self,
            "displayModeChanged:",
        )
        seg.setFrame_(Foundation.NSMakeRect(CONTENT_PAD + 165.0, y + 1.0, 215.0, 25.0))
        content.addSubview_(seg)
        self._mode_seg = seg

        # Show percent text checkbox
        y -= 30.0
        show_chk = AppKit.NSButton.checkboxWithTitle_target_action_(
            "Show percentage text next to rings in the menu bar",
            self,
            "showPercentChanged:",
        )
        show_chk.setFrame_(Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 2.0, inner_w - 8.0, 22.0))
        content.addSubview_(show_chk)
        self._show_percent_check = show_chk

        # Warning & critical thresholds
        y -= 34.0
        content.addSubview_(
            _make_label(
                "Warning at (% used):",
                Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 3.0, 138.0, 20.0),
                size=12.5,
            )
        )
        warn_field = AppKit.NSTextField.alloc().initWithFrame_(
            Foundation.NSMakeRect(CONTENT_PAD + 144.0, y + 2.0, 52.0, 23.0)
        )
        warn_field.setAlignment_(AppKit.NSTextAlignmentRight)
        warn_field.setTarget_(self)
        warn_field.setAction_("thresholdsChanged:")
        content.addSubview_(warn_field)
        self._warning_field = warn_field

        content.addSubview_(
            _make_label(
                "Critical at:",
                Foundation.NSMakeRect(CONTENT_PAD + 224.0, y + 3.0, 74.0, 20.0),
                size=12.5,
            )
        )
        crit_field = AppKit.NSTextField.alloc().initWithFrame_(
            Foundation.NSMakeRect(CONTENT_PAD + 300.0, y + 2.0, 52.0, 23.0)
        )
        crit_field.setAlignment_(AppKit.NSTextAlignmentRight)
        crit_field.setTarget_(self)
        crit_field.setAction_("thresholdsChanged:")
        content.addSubview_(crit_field)
        self._critical_field = crit_field

        apply_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Apply",
            self,
            "thresholdsChanged:",
        )
        apply_btn.setFrame_(
            Foundation.NSMakeRect(CONTENT_PAD + inner_w - 68.0, y + 1.0, 68.0, 25.0)
        )
        content.addSubview_(apply_btn)

        y -= 14.0
        content.addSubview_(_make_separator(CONTENT_PAD, y, inner_w))

        # --- General Section ---
        y -= 28.0
        content.addSubview_(
            _make_label(
                "General",
                Foundation.NSMakeRect(CONTENT_PAD, y, inner_w, 20.0),
                bold=True,
                size=13.0,
            )
        )

        y -= 32.0
        content.addSubview_(
            _make_label(
                "Refresh interval:",
                Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 3.0, 150.0, 20.0),
                size=12.5,
            )
        )
        refresh_popup = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            Foundation.NSMakeRect(CONTENT_PAD + 165.0, y + 1.0, 185.0, 25.0),
            False,
        )
        for label, _secs in REFRESH_CHOICES:
            refresh_popup.addItemWithTitle_(label)
        refresh_popup.setTarget_(self)
        refresh_popup.setAction_("refreshIntervalChanged:")
        content.addSubview_(refresh_popup)
        self._refresh_popup = refresh_popup

        y -= 30.0
        login_chk = AppKit.NSButton.checkboxWithTitle_target_action_(
            "Start TokenLimits automatically at login",
            self,
            "startAtLoginChanged:",
        )
        login_chk.setFrame_(Foundation.NSMakeRect(CONTENT_PAD + 4.0, y + 2.0, inner_w - 8.0, 22.0))
        content.addSubview_(login_chk)
        self._login_check = login_chk

        y -= 14.0
        content.addSubview_(_make_separator(CONTENT_PAD, y, inner_w))

        # --- Footer ---
        footer_y = CONTENT_PAD - 2.0
        open_cfg_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Open config.toml…",
            self,
            "openConfigFile:",
        )
        open_cfg_btn.setFrame_(Foundation.NSMakeRect(CONTENT_PAD, footer_y, 148.0, 28.0))
        content.addSubview_(open_cfg_btn)

        done_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Done",
            self,
            "closeWindow:",
        )
        done_btn.setKeyEquivalent_("\r")
        done_btn.setFrame_(
            Foundation.NSMakeRect(WINDOW_WIDTH - CONTENT_PAD - 80.0, footer_y, 80.0, 28.0)
        )
        content.addSubview_(done_btn)

        self._window = win
        self.sync_from_config()

    @objc.python_method
    def sync_from_config(self) -> None:
        """Refresh all Settings controls to match current AppConfig and live snapshots."""
        if self._window is None:
            return
        enabled_set = set(self._config.enabled_providers)
        states = self._get_states()

        for provider in self._all_providers:
            chk = self._provider_checks.get(provider.id)
            if chk is not None:
                chk.setState_(
                    AppKit.NSControlStateValueOn
                    if provider.id in enabled_set
                    else AppKit.NSControlStateValueOff
                )

            popup = self._headline_popups.get(provider.id)
            if popup is not None:
                popup.removeAllItems()
                popup.addItemWithTitle_(AUTO_HEADLINE_LABEL)
                ids: list[str | None] = [None]

                state = states.get(provider.id)
                if state is not None and state.snapshot is not None:
                    for w in state.snapshot.windows:
                        popup.addItemWithTitle_(w.label)
                        ids.append(w.id)

                configured = self._config.headline_windows.get(provider.id)
                selected_idx = 0
                if configured:
                    matched = False
                    for idx, wid in enumerate(ids):
                        if wid is not None and wid.lower() == configured.lower():
                            selected_idx = idx
                            matched = True
                            break
                    if not matched and state is not None and state.snapshot is not None:
                        for idx, w in enumerate(state.snapshot.windows, start=1):
                            if w.label.lower() == configured.lower():
                                selected_idx = idx
                                matched = True
                                break
                    if not matched:
                        popup.addItemWithTitle_(configured)
                        ids.append(configured)
                        selected_idx = len(ids) - 1

                self._headline_ids[provider.id] = ids
                popup.selectItemAtIndex_(selected_idx)
                popup.setEnabled_(provider.id in enabled_set)

        if self._mode_seg is not None:
            self._mode_seg.setSelectedSegment_(1 if self._config.remaining_mode else 0)

        if self._show_percent_check is not None:
            self._show_percent_check.setState_(
                AppKit.NSControlStateValueOn
                if self._config.show_percent
                else AppKit.NSControlStateValueOff
            )

        if self._warning_field is not None:
            self._warning_field.setStringValue_(f"{self._config.warning_threshold:g}")
        if self._critical_field is not None:
            self._critical_field.setStringValue_(f"{self._config.critical_threshold:g}")

        if self._refresh_popup is not None:
            secs = int(self._config.refresh_interval_seconds)
            self._refresh_popup.removeAllItems()
            selected = 0
            found = False
            for idx, (label, val) in enumerate(REFRESH_CHOICES):
                self._refresh_popup.addItemWithTitle_(label)
                if val == secs:
                    selected = idx
                    found = True
            if not found:
                self._refresh_popup.addItemWithTitle_(f"Custom ({secs}s)")
                selected = len(REFRESH_CHOICES)
            self._refresh_popup.selectItemAtIndex_(selected)

        if self._login_check is not None:
            enabled = is_start_at_login_enabled(self._launch_agent_path)
            self._login_check.setState_(
                AppKit.NSControlStateValueOn if enabled else AppKit.NSControlStateValueOff
            )

    # --- Control Actions ---

    def providerCheckboxChanged_(self, sender) -> None:
        provider_id = sender.identifier()
        if not isinstance(provider_id, str):
            return
        is_on = sender.state() == AppKit.NSControlStateValueOn
        wanted = set(self._config.enabled_providers)
        newly_enabled: str | None = None
        if is_on:
            if provider_id not in wanted:
                newly_enabled = provider_id
            wanted.add(provider_id)
        else:
            wanted.discard(provider_id)

        self._config.enabled_providers = [p.id for p in self._all_providers if p.id in wanted]
        save_config(self._config)
        popup = self._headline_popups.get(provider_id)
        if popup is not None:
            popup.setEnabled_(is_on)
        self._on_change(newly_enabled)

    def headlinePopupChanged_(self, sender) -> None:
        provider_id = sender.identifier()
        if not isinstance(provider_id, str):
            return
        idx = int(sender.indexOfSelectedItem())
        ids = self._headline_ids.get(provider_id, [None])
        chosen = ids[idx] if 0 <= idx < len(ids) else None
        if chosen is None:
            self._config.headline_windows.pop(provider_id, None)
        else:
            self._config.headline_windows[provider_id] = chosen
        save_config(self._config)
        self._on_change(None)

    def displayModeChanged_(self, sender) -> None:
        self._config.display_mode = "remaining" if sender.selectedSegment() == 1 else "used"
        save_config(self._config)
        self._on_change(None)

    def showPercentChanged_(self, sender) -> None:
        self._config.show_percent = sender.state() == AppKit.NSControlStateValueOn
        save_config(self._config)
        self._on_change(None)

    def thresholdsChanged_(self, _sender) -> None:
        if self._warning_field is None or self._critical_field is None:
            return
        try:
            warn = float(self._warning_field.stringValue().strip())
        except ValueError:
            warn = self._config.warning_threshold
        try:
            crit = float(self._critical_field.stringValue().strip())
        except ValueError:
            crit = self._config.critical_threshold

        self._config.warning_threshold = max(1.0, min(99.0, warn))
        self._config.critical_threshold = max(self._config.warning_threshold, min(100.0, crit))
        self._config.normalized()
        self._warning_field.setStringValue_(f"{self._config.warning_threshold:g}")
        self._critical_field.setStringValue_(f"{self._config.critical_threshold:g}")
        save_config(self._config)
        self._on_change(None)

    def refreshIntervalChanged_(self, sender) -> None:
        idx = int(sender.indexOfSelectedItem())
        if 0 <= idx < len(REFRESH_CHOICES):
            self._config.refresh_interval_seconds = REFRESH_CHOICES[idx][1]
            self._config.normalized()
            save_config(self._config)
            self._on_change(None)

    def startAtLoginChanged_(self, sender) -> None:
        enabled = sender.state() == AppKit.NSControlStateValueOn
        set_start_at_login(enabled, plist_path=self._launch_agent_path)
        self._on_change(None)

    def openConfigFile_(self, _sender) -> None:
        path = self._config.config_path
        if not path.exists():
            save_config(self._config)
        url = Foundation.NSURL.fileURLWithPath_(str(path))
        AppKit.NSWorkspace.sharedWorkspace().openURL_(url)

    def closeWindow_(self, _sender) -> None:
        self.thresholdsChanged_(None)
        self.close()

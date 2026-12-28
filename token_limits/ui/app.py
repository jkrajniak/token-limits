"""PyObjC macOS menu bar application entry point and controller."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

import AppKit
import Foundation
import objc

from token_limits.config import (
    AppConfig,
    default_user_providers_dir,
    load_config,
    save_config,
)
from token_limits.launch_agent import is_start_at_login_enabled, set_start_at_login
from token_limits.model import Snapshot, Window, utc_now
from token_limits.providers import builtin_providers
from token_limits.providers.base import Provider
from token_limits.providers.loader import UserProviderLoadError, load_user_providers
from token_limits.scheduler import ProviderState, Scheduler
from token_limits.ui.menu import build_ring_specs, populate_menu
from token_limits.ui.rings import render_status_bar_image
from token_limits.ui.settings import SettingsWindowController

logger = logging.getLogger(__name__)


class MenuBarController(Foundation.NSObject):
    """Bridges the background Scheduler, AppConfig, and macOS NSStatusItem."""

    def initWithProviders_config_userErrors_launchAgentPath_(
        self,
        all_providers: Sequence[Provider],
        config: AppConfig,
        user_errors: Sequence[UserProviderLoadError],
        launch_agent_path: Path | None,
    ):
        self = objc.super(MenuBarController, self).init()
        if self is None:
            return None
        self._all_providers: list[Provider] = list(all_providers)
        self._config: AppConfig = config
        self._user_errors: list[UserProviderLoadError] = list(user_errors)
        self._launch_agent_path: Path | None = launch_agent_path
        self._status_item = None
        self._menu: AppKit.NSMenu = AppKit.NSMenu.alloc().initWithTitle_("TokenLimits")
        self._menu.setDelegate_(self)
        self._menu_open = False
        self._observing_appearance = False
        self._settings_controller: SettingsWindowController | None = None

        self._scheduler = Scheduler(
            self._enabled_providers(),
            interval_seconds=self._config.refresh_interval_seconds,
            on_update=self._on_scheduler_update,
        )
        return self

    @property
    def config(self) -> AppConfig:
        return self._config

    @property
    def scheduler(self) -> Scheduler:
        return self._scheduler

    @property
    def menu(self) -> AppKit.NSMenu:
        return self._menu

    @objc.python_method
    def _enabled_providers(self) -> list[Provider]:
        enabled = set(self._config.enabled_providers)
        return [p for p in self._all_providers if p.id in enabled]

    @objc.python_method
    def _is_dark_menu_bar(self) -> bool:
        if self._status_item is not None and self._status_item.button() is not None:
            appearance = self._status_item.button().effectiveAppearance()
            if appearance is not None:
                best = appearance.bestMatchFromAppearancesWithNames_(
                    [AppKit.NSAppearanceNameAqua, AppKit.NSAppearanceNameDarkAqua]
                )
                return best == AppKit.NSAppearanceNameDarkAqua
        appearance = AppKit.NSApp.effectiveAppearance() if AppKit.NSApp else None
        if appearance is not None:
            best = appearance.bestMatchFromAppearancesWithNames_(
                [AppKit.NSAppearanceNameAqua, AppKit.NSAppearanceNameDarkAqua]
            )
            return best == AppKit.NSAppearanceNameDarkAqua
        return False

    @objc.python_method
    def start(self, *, attach_status_bar: bool = True, refresh_immediately: bool = True) -> None:
        if attach_status_bar:
            status_bar = AppKit.NSStatusBar.systemStatusBar()
            self._status_item = status_bar.statusItemWithLength_(
                AppKit.NSVariableStatusItemLength
            )
            self._status_item.setMenu_(self._menu)
            button = self._status_item.button()
            if button is not None and not self._observing_appearance:
                button.addObserver_forKeyPath_options_context_(
                    self,
                    "effectiveAppearance",
                    Foundation.NSKeyValueObservingOptionNew,
                    0,
                )
                self._observing_appearance = True
            Foundation.NSDistributedNotificationCenter.defaultCenter().addObserver_selector_name_object_(
                self,
                "appearanceChanged:",
                "AppleInterfaceThemeChangedNotification",
                None,
            )

        self.redraw_ui()
        self._scheduler.start(refresh_immediately=refresh_immediately)

    @objc.python_method
    def shutdown(self) -> None:
        if self._settings_controller is not None:
            self._settings_controller.close()
        self._scheduler.stop()
        if self._status_item is not None:
            button = self._status_item.button()
            if button is not None and self._observing_appearance:
                try:
                    button.removeObserver_forKeyPath_(self, "effectiveAppearance")
                except Exception:  # noqa: BLE001
                    pass
                self._observing_appearance = False
            Foundation.NSDistributedNotificationCenter.defaultCenter().removeObserver_(self)
            AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
            self._status_item = None

    @objc.python_method
    def _on_scheduler_update(self, _provider_id: str, _state: ProviderState) -> None:
        # Always dispatch UI updates onto the main AppKit thread.
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "handleMainThreadUpdate:",
            None,
            False,
        )

    def handleMainThreadUpdate_(self, _sender) -> None:
        self.redraw_ui()

    def appearanceChanged_(self, _notification) -> None:
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "handleMainThreadUpdate:",
            None,
            False,
        )

    def observeValueForKeyPath_ofObject_change_context_(
        self, key_path, _obj, _change, _context
    ) -> None:
        if key_path == "effectiveAppearance":
            self.redraw_ui()

    def menuWillOpen_(self, _menu) -> None:
        self._menu_open = True
        self.rebuild_menu()

    def menuDidClose_(self, _menu) -> None:
        self._menu_open = False

    @objc.python_method
    def _on_settings_changed(self, newly_enabled_id: str | None) -> None:
        self._scheduler.set_interval(self._config.refresh_interval_seconds)
        self._scheduler.set_providers(self._enabled_providers())
        self.redraw_ui()
        if newly_enabled_id:
            self._scheduler.refresh_now([newly_enabled_id])

    @objc.python_method
    def _ensure_settings_controller(self) -> SettingsWindowController:
        if self._settings_controller is None:
            self._settings_controller = (
                SettingsWindowController.alloc().initWithProviders_config_userErrors_launchAgentPath_getStates_onChange_(
                    self._all_providers,
                    self._config,
                    self._user_errors,
                    self._launch_agent_path,
                    self._scheduler.get_all_states,
                    self._on_settings_changed,
                )
            )
        return self._settings_controller

    @objc.python_method
    def _sync_settings_panel(self) -> None:
        if self._settings_controller is not None:
            self._settings_controller.sync_from_config()

    @objc.python_method
    def redraw_ui(self) -> None:
        states = self._scheduler.get_all_states()
        specs = build_ring_specs(self._all_providers, states, self._config)
        if self._status_item is not None:
            button = self._status_item.button()
            if button is not None:
                image = render_status_bar_image(specs, dark=self._is_dark_menu_bar())
                button.setImage_(image)
                button.setToolTip_("TokenLimits")
        if not self._menu_open:
            self.rebuild_menu()
        self._sync_settings_panel()

    @objc.python_method
    def rebuild_menu(self) -> None:
        populate_menu(
            self._menu,
            all_providers=self._all_providers,
            states=self._scheduler.get_all_states(),
            config=self._config,
            user_provider_errors=self._user_errors,
            login_enabled=is_start_at_login_enabled(self._launch_agent_path),
            target=self,
        )

    # --- Menu Actions ---

    def refreshNow_(self, _sender) -> None:
        self._scheduler.refresh_now()

    def toggleProvider_(self, sender) -> None:
        provider_id = sender.representedObject()
        if not isinstance(provider_id, str):
            return
        if provider_id in self._config.enabled_providers:
            self._config.enabled_providers = [
                pid for pid in self._config.enabled_providers if pid != provider_id
            ]
            newly_enabled = False
        else:
            # Keep display order matching all_providers
            wanted = set(self._config.enabled_providers) | {provider_id}
            self._config.enabled_providers = [
                p.id for p in self._all_providers if p.id in wanted
            ]
            newly_enabled = True

        save_config(self._config)
        self._scheduler.set_providers(self._enabled_providers())
        self.redraw_ui()
        if newly_enabled:
            self._scheduler.refresh_now([provider_id])

    def toggleShowPercent_(self, _sender) -> None:
        self._config.show_percent = not self._config.show_percent
        save_config(self._config)
        self.redraw_ui()

    def setUsedMode_(self, _sender) -> None:
        if self._config.display_mode != "used":
            self._config.display_mode = "used"
            save_config(self._config)
            self.redraw_ui()

    def setRemainingMode_(self, _sender) -> None:
        if self._config.display_mode != "remaining":
            self._config.display_mode = "remaining"
            save_config(self._config)
            self.redraw_ui()

    def toggleStartAtLogin_(self, _sender) -> None:
        currently = is_start_at_login_enabled(self._launch_agent_path)
        set_start_at_login(not currently, plist_path=self._launch_agent_path)
        self.rebuild_menu()
        self._sync_settings_panel()

    def openSettings_(self, _sender) -> None:
        self._ensure_settings_controller().show()

    def openConfig_(self, _sender) -> None:
        path = self._config.config_path
        if not path.exists():
            save_config(self._config)
        url = Foundation.NSURL.fileURLWithPath_(str(path))
        AppKit.NSWorkspace.sharedWorkspace().openURL_(url)

    def quitApp_(self, _sender) -> None:
        self.shutdown()
        if AppKit.NSApp is not None:
            AppKit.NSApp.terminate_(None)


class _AppDelegate(Foundation.NSObject):
    """NSApplication delegate managing controller lifecycle."""

    def initWithController_(self, controller: MenuBarController):
        self = objc.super(_AppDelegate, self).init()
        if self is None:
            return None
        self._controller = controller
        self._sig_timer = None
        return self

    def applicationDidFinishLaunching_(self, _notification) -> None:
        self._controller.start(attach_status_bar=True, refresh_immediately=True)
        # Keep Python signal handlers responsive while NSApp runs
        self._sig_timer = (
            Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                0.5, self, "tick:", None, True
            )
        )

    def tick_(self, _timer) -> None:
        pass

    def applicationWillTerminate_(self, _notification) -> None:
        if self._sig_timer is not None:
            self._sig_timer.invalidate()
            self._sig_timer = None
        self._controller.shutdown()


def _demo_providers() -> list[Provider]:
    """Fake providers for `--demo` visual testing without live credentials."""

    class _DemoProvider(Provider):
        def __init__(self, pid: str, name: str, mark: str, windows, sleep_s: float = 0.0):
            self.id = pid
            self.name = name
            self.mark = mark
            self._windows = windows
            self._sleep_s = sleep_s

        def detect(self) -> bool:
            return True

        def fetch(self) -> Snapshot:
            if self._sleep_s > 0:
                time.sleep(self._sleep_s)
            now = utc_now()
            return Snapshot(
                provider_id=self.id,
                windows=tuple(
                    Window(
                        label=label,
                        used_percent=pct,
                        reset_at=(now + timedelta(minutes=mins)) if mins else None,
                        detail=detail,
                    )
                    for label, pct, mins, detail in self._windows
                ),
                fetched_at=now,
            )

    return [
        _DemoProvider(
            "claude",
            "Claude",
            "C",
            [("5-hour", 24.0, 145, None), ("Weekly", 72.0, 2900, None)],
        ),
        _DemoProvider(
            "antigravity",
            "Antigravity",
            "A",
            [
                ("Gemini Models (5-hour)", 18.0, 42, None),
                ("Gemini Models (Weekly)", 35.0, 7200, None),
                ("Claude and GPT models (5-hour)", 0.0, None, None),
                ("Claude and GPT models (Weekly)", 0.0, None, None),
            ],
        ),
        _DemoProvider(
            "cursor",
            "Cursor (Grok Build)",
            "G",
            [("Included plan", 93.0, 14400, "Auto 41% · API 93%")],
        ),
        _DemoProvider(
            "openai",
            "OpenAI",
            "O",
            [("5-hour", 40.0, 95, None), ("Weekly", 55.0, 5400, None)],
            sleep_s=0.4,
        ),
    ]


def create_controller(
    *,
    config_path: Path | None = None,
    demo: bool = False,
    launch_agent_path: Path | None = None,
) -> MenuBarController:
    """Wire built-in providers, config, and user providers into a MenuBarController."""
    if demo:
        all_providers = _demo_providers()
        cfg = AppConfig(
            enabled_providers=[p.id for p in all_providers],
            config_path=config_path or Path("/tmp/token-limits-demo.toml"),
        ).normalized()
        user_errors: list[UserProviderLoadError] = []
    else:
        builtins = builtin_providers()
        cfg = load_config(builtins, path=config_path)
        user_dir = default_user_providers_dir(cfg.config_path)
        loaded_user, user_errors = load_user_providers(
            cfg.user_providers,
            user_dir,
            existing_ids={p.id for p in builtins},
        )
        all_providers = [*builtins, *loaded_user]
        # Auto-enable newly loaded user providers if not explicitly listed in enabled_providers?
        # Keep enabled_providers explicit, except enable user providers that were named in config
        # when not already present so placing + listing in config shows them on restart.
        for up in loaded_user:
            if up.id not in cfg.enabled_providers:
                cfg.enabled_providers.append(up.id)

    return MenuBarController.alloc().initWithProviders_config_userErrors_launchAgentPath_(
        all_providers,
        cfg,
        user_errors,
        launch_agent_path,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="token-limits",
        description="TokenLimits: macOS menu bar app showing AI provider usage limits.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.toml (defaults to ~/.config/token-limits/config.toml).",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run with sample providers instead of live accounts.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging (credentials are never logged).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)

    controller = create_controller(config_path=args.config, demo=args.demo)
    delegate = _AppDelegate.alloc().initWithController_(controller)
    app.setDelegate_(delegate)

    def _handle_sigint(_signum, _frame) -> None:
        controller.shutdown()
        app.terminate_(None)

    signal.signal(signal.SIGINT, _handle_sigint)
    signal.signal(signal.SIGTERM, _handle_sigint)

    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

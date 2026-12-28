"""Dropdown menu construction and custom bar views for macOS NSMenu."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime

import AppKit
import Foundation
import objc

from token_limits.config import AppConfig
from token_limits.model import Severity, Window, clamp_percent, utc_now
from token_limits.providers.base import Provider
from token_limits.providers.loader import UserProviderLoadError
from token_limits.scheduler import ProviderState
from token_limits.ui.rings import RingSpec, color_for_severity

MENU_WIDTH = 300.0
PAD_X = 14.0


def format_countdown(reset_at: datetime | None, *, now: datetime | None = None) -> str:
    """Format time remaining until reset, or empty string when absent."""
    if reset_at is None:
        return ""
    current = now or utc_now()
    seconds = (reset_at - current).total_seconds()
    if seconds <= 30:
        return "resets soon"
    total_minutes = int(math.ceil(seconds / 60.0))
    days, rem_minutes = divmod(total_minutes, 60 * 24)
    hours, minutes = divmod(rem_minutes, 60)
    if days > 0:
        return f"resets in {days}d {hours}h" if hours else f"resets in {days}d"
    if hours > 0:
        return f"resets in {hours}h {minutes}m" if minutes else f"resets in {hours}h"
    return f"resets in {max(1, minutes)}m"


def format_age(dt: datetime | None, *, now: datetime | None = None) -> str:
    """Format elapsed time since a past timestamp."""
    if dt is None:
        return "never"
    current = now or utc_now()
    seconds = max(0.0, (current - dt).total_seconds())
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes}m ago"
    hours = int(minutes // 60)
    if hours < 24:
        return f"{hours}h ago"
    days = int(hours // 24)
    return f"{days}d ago"


def format_window_percent(window: Window, *, remaining: bool) -> str:
    """Format a window percentage in used or remaining mode."""
    if remaining:
        return f"{round(window.remaining_percent)}% left"
    return f"{round(window.used_percent)}%"


def build_ring_specs(
    providers: Sequence[Provider],
    states: dict[str, ProviderState],
    config: AppConfig,
) -> list[RingSpec]:
    """Build RingSpec list for all enabled providers in display order."""
    enabled = set(config.enabled_providers)
    specs: list[RingSpec] = []
    for provider in providers:
        if provider.id not in enabled:
            continue
        state = states.get(provider.id)
        snapshot = state.snapshot if state is not None else None
        headline = (
            snapshot.headline_window(config.headline_windows.get(provider.id))
            if snapshot is not None
            else None
        )
        if headline is None:
            specs.append(
                RingSpec(
                    mark=provider.mark,
                    used_percent=None,
                    show_percent=config.show_percent,
                )
            )
            continue

        sev = headline.severity(
            warning_threshold=config.warning_threshold,
            critical_threshold=config.critical_threshold,
        )
        specs.append(
            RingSpec(
                mark=provider.mark,
                used_percent=headline.used_percent,
                display_percent=headline.display_percent(remaining=config.remaining_mode),
                severity=sev,
                stale=bool(state.stale if state is not None else snapshot.stale),
                show_percent=config.show_percent,
            )
        )
    return specs


def _is_view_dark(view: AppKit.NSView) -> bool:
    appearance = view.effectiveAppearance()
    if appearance is None:
        return False
    best = appearance.bestMatchFromAppearancesWithNames_(
        [AppKit.NSAppearanceNameAqua, AppKit.NSAppearanceNameDarkAqua]
    )
    return best == AppKit.NSAppearanceNameDarkAqua


class ProviderHeaderView(AppKit.NSView):
    """Dropdown section header showing provider name and refresh status."""

    def initWithFrame_title_subtitle_stale_(
        self,
        frame,
        title: str,
        subtitle: str,
        stale: bool,
    ):
        self = objc.super(ProviderHeaderView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._title = title
        self._subtitle = subtitle
        self._stale = bool(stale)
        return self

    def drawRect_(self, _dirty_rect) -> None:
        dark = _is_view_dark(self)
        bounds = self.bounds()
        width = bounds.size.width

        title_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.boldSystemFontOfSize_(12.0),
            AppKit.NSForegroundColorAttributeName: AppKit.NSColor.labelColor(),
        }
        Foundation.NSString.stringWithString_(self._title).drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(PAD_X, 4.0),
            title_attrs,
        )

        if self._subtitle:
            sub_color = (
                color_for_severity(Severity.WARNING, dark=dark)
                if self._stale
                else AppKit.NSColor.secondaryLabelColor()
            )
            sub_attrs = {
                AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(10.5),
                AppKit.NSForegroundColorAttributeName: sub_color,
            }
            ns_sub = Foundation.NSString.stringWithString_(self._subtitle)
            sub_size = ns_sub.sizeWithAttributes_(sub_attrs)
            ns_sub.drawAtPoint_withAttributes_(
                Foundation.NSMakePoint(width - PAD_X - sub_size.width, 4.5),
                sub_attrs,
            )


class UsageBarView(AppKit.NSView):
    """Custom dropdown row with label, percentage, coloured progress bar, and reset countdown."""

    def initWithFrame_label_percentText_fillPercent_severity_detail_countdown_(
        self,
        frame,
        label: str,
        percent_text: str,
        fill_percent: float,
        severity: Severity,
        detail: str,
        countdown: str,
    ):
        self = objc.super(UsageBarView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._label = label
        self._percent_text = percent_text
        self._fill_percent = clamp_percent(fill_percent)
        self._severity = severity
        self._detail = detail
        self._countdown = countdown
        return self

    def drawRect_(self, _dirty_rect) -> None:
        dark = _is_view_dark(self)
        bounds = self.bounds()
        width = bounds.size.width
        height = bounds.size.height
        has_footer = bool(self._detail or self._countdown)

        # Top row: window label + percentage
        top_y = height - 18.0
        label_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(
                11.5, AppKit.NSFontWeightRegular
            ),
            AppKit.NSForegroundColorAttributeName: AppKit.NSColor.labelColor(),
        }
        Foundation.NSString.stringWithString_(self._label).drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(PAD_X, top_y),
            label_attrs,
        )

        pct_color = (
            color_for_severity(self._severity, dark=dark)
            if self._severity in (Severity.WARNING, Severity.CRITICAL)
            else AppKit.NSColor.labelColor()
        )
        pct_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.monospacedDigitSystemFontOfSize_weight_(
                11.5, AppKit.NSFontWeightMedium
            ),
            AppKit.NSForegroundColorAttributeName: pct_color,
        }
        ns_pct = Foundation.NSString.stringWithString_(self._percent_text)
        pct_size = ns_pct.sizeWithAttributes_(pct_attrs)
        ns_pct.drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(width - PAD_X - pct_size.width, top_y),
            pct_attrs,
        )

        # Progress bar
        bar_w = width - PAD_X * 2.0
        bar_h = 5.5
        bar_y = (18.0 if has_footer else 7.0)
        bar_rect = Foundation.NSMakeRect(PAD_X, bar_y, bar_w, bar_h)
        track = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            bar_rect, bar_h / 2.0, bar_h / 2.0
        )
        track_color = (
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.14)
            if dark
            else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.10)
        )
        track_color.setFill()
        track.fill()

        if self._fill_percent > 0.0:
            fill_w = max(bar_h, bar_w * (self._fill_percent / 100.0))
            fill_rect = Foundation.NSMakeRect(PAD_X, bar_y, min(bar_w, fill_w), bar_h)
            fill_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                fill_rect, bar_h / 2.0, bar_h / 2.0
            )
            color_for_severity(self._severity, dark=dark).setFill()
            fill_path.fill()

        # Footer row: detail on left, countdown on right
        if has_footer:
            foot_attrs = {
                AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(10.0),
                AppKit.NSForegroundColorAttributeName: AppKit.NSColor.secondaryLabelColor(),
            }
            if self._detail:
                Foundation.NSString.stringWithString_(self._detail).drawAtPoint_withAttributes_(
                    Foundation.NSMakePoint(PAD_X, 3.0),
                    foot_attrs,
                )
            if self._countdown:
                ns_cd = Foundation.NSString.stringWithString_(self._countdown)
                cd_size = ns_cd.sizeWithAttributes_(foot_attrs)
                ns_cd.drawAtPoint_withAttributes_(
                    Foundation.NSMakePoint(width - PAD_X - cd_size.width, 3.0),
                    foot_attrs,
                )


class NoticeView(AppKit.NSView):
    """Multi-line notice row for errors, stale warnings, and sign-in hints."""

    def initWithFrame_text_severity_(self, frame, text: str, severity: Severity | None):
        self = objc.super(NoticeView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._text = text
        self._severity = severity
        return self

    def drawRect_(self, _dirty_rect) -> None:
        dark = _is_view_dark(self)
        bounds = self.bounds()
        if self._severity is not None:
            color = color_for_severity(self._severity, dark=dark)
        else:
            color = AppKit.NSColor.secondaryLabelColor()

        para = AppKit.NSMutableParagraphStyle.alloc().init()
        para.setLineBreakMode_(AppKit.NSLineBreakByWordWrapping)
        attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(10.5),
            AppKit.NSForegroundColorAttributeName: color,
            AppKit.NSParagraphStyleAttributeName: para,
        }
        rect = Foundation.NSMakeRect(
            PAD_X, 3.0, bounds.size.width - PAD_X * 2.0, bounds.size.height - 6.0
        )
        Foundation.NSString.stringWithString_(self._text).drawInRect_withAttributes_(
            rect, attrs
        )


def _notice_height(text: str, width: float = MENU_WIDTH) -> float:
    para = AppKit.NSMutableParagraphStyle.alloc().init()
    para.setLineBreakMode_(AppKit.NSLineBreakByWordWrapping)
    attrs = {
        AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(10.5),
        AppKit.NSParagraphStyleAttributeName: para,
    }
    rect = Foundation.NSString.stringWithString_(text).boundingRectWithSize_options_attributes_(
        Foundation.NSMakeSize(width - PAD_X * 2.0, 200.0),
        AppKit.NSStringDrawingUsesLineFragmentOrigin,
        attrs,
    )
    return max(20.0, math.ceil(rect.size.height) + 8.0)


def _make_view_item(view: AppKit.NSView, *, title: str = "") -> AppKit.NSMenuItem:
    item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
    item.setView_(view)
    return item


def _make_action_item(
    title: str,
    action: str,
    target,
    *,
    key: str = "",
    checked: bool = False,
    represented: object = None,
) -> AppKit.NSMenuItem:
    item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        title, action, key
    )
    if target is not None:
        item.setTarget_(target)
    if checked:
        item.setState_(AppKit.NSControlStateValueOn)
    if represented is not None:
        item.setRepresentedObject_(represented)
    return item


def populate_menu(
    menu: AppKit.NSMenu,
    *,
    all_providers: Sequence[Provider],
    states: dict[str, ProviderState],
    config: AppConfig,
    user_provider_errors: Sequence[UserProviderLoadError] = (),
    login_enabled: bool = False,
    target=None,
    now: datetime | None = None,
) -> AppKit.NSMenu:
    """Populate an NSMenu with all enabled provider windows, notices, and settings."""
    menu.removeAllItems()
    menu.setAutoenablesItems_(False)
    current = now or utc_now()
    enabled_set = set(config.enabled_providers)

    if config.load_error:
        notice = NoticeView.alloc().initWithFrame_text_severity_(
            Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(config.load_error)),
            config.load_error,
            Severity.CRITICAL,
        )
        menu.addItem_(_make_view_item(notice, title=config.load_error))
        menu.addItem_(AppKit.NSMenuItem.separatorItem())

    enabled_providers = [p for p in all_providers if p.id in enabled_set]
    if not enabled_providers:
        msg = "No providers enabled. Enable one under Providers below."
        notice = NoticeView.alloc().initWithFrame_text_severity_(
            Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(msg)),
            msg,
            None,
        )
        menu.addItem_(_make_view_item(notice, title=msg))
        menu.addItem_(AppKit.NSMenuItem.separatorItem())
    else:
        for provider in enabled_providers:
            state = states.get(provider.id)
            if state is None:
                subtitle = "Waiting…"
                stale = False
            elif state.refreshing and state.last_success_at is None:
                subtitle = "Refreshing…"
                stale = False
            elif state.stale and state.last_success_at is not None:
                subtitle = f"Stale · {format_age(state.last_success_at, now=current)}"
                stale = True
            elif state.last_success_at is not None:
                age = format_age(state.last_success_at, now=current)
                subtitle = f"Refreshing · {age}" if state.refreshing else f"Updated {age}"
                stale = False
            else:
                subtitle = "Unavailable"
                stale = False

            header = ProviderHeaderView.alloc().initWithFrame_title_subtitle_stale_(
                Foundation.NSMakeRect(0, 0, MENU_WIDTH, 22.0),
                provider.name,
                subtitle,
                stale,
            )
            menu.addItem_(_make_view_item(header, title=f"{provider.name} ({subtitle})"))

            if state is not None and state.stale and state.error:
                stale_age = format_age(state.last_success_at, now=current)
                stale_msg = f"Stale ({stale_age}): {state.error}"
                notice = NoticeView.alloc().initWithFrame_text_severity_(
                    Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(stale_msg)),
                    stale_msg,
                    Severity.WARNING,
                )
                menu.addItem_(_make_view_item(notice, title=stale_msg))

            snapshot = state.snapshot if state is not None else None
            if snapshot is not None and snapshot.windows:
                for window in snapshot.windows:
                    pct_text = format_window_percent(window, remaining=config.remaining_mode)
                    fill_pct = window.display_percent(remaining=config.remaining_mode)
                    sev = window.severity(
                        warning_threshold=config.warning_threshold,
                        critical_threshold=config.critical_threshold,
                    )
                    countdown = format_countdown(window.reset_at, now=current)
                    detail = window.detail or ""
                    row_h = 44.0 if (detail or countdown) else 32.0
                    row = UsageBarView.alloc().initWithFrame_label_percentText_fillPercent_severity_detail_countdown_(
                        Foundation.NSMakeRect(0, 0, MENU_WIDTH, row_h),
                        window.label,
                        pct_text,
                        fill_pct,
                        sev,
                        detail,
                        countdown,
                    )
                    item_title = f"{window.label}: {pct_text}"
                    if countdown:
                        item_title = f"{item_title} ({countdown})"
                    menu.addItem_(_make_view_item(row, title=item_title))
            elif state is not None and state.error:
                notice = NoticeView.alloc().initWithFrame_text_severity_(
                    Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(state.error)),
                    state.error,
                    Severity.CRITICAL,
                )
                menu.addItem_(_make_view_item(notice, title=state.error))
            else:
                msg = "Fetching limits…" if (state is not None and state.refreshing) else "No data yet"
                notice = NoticeView.alloc().initWithFrame_text_severity_(
                    Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(msg)),
                    msg,
                    None,
                )
                menu.addItem_(_make_view_item(notice, title=msg))

            menu.addItem_(AppKit.NSMenuItem.separatorItem())

    if user_provider_errors:
        hdr = ProviderHeaderView.alloc().initWithFrame_title_subtitle_stale_(
            Foundation.NSMakeRect(0, 0, MENU_WIDTH, 22.0),
            "User provider errors",
            f"{len(user_provider_errors)}",
            True,
        )
        menu.addItem_(_make_view_item(hdr, title="User provider errors"))
        for err in user_provider_errors:
            msg = f"{err.entry}: {err.reason}"
            notice = NoticeView.alloc().initWithFrame_text_severity_(
                Foundation.NSMakeRect(0, 0, MENU_WIDTH, _notice_height(msg)),
                msg,
                Severity.CRITICAL,
            )
            menu.addItem_(_make_view_item(notice, title=msg))
        menu.addItem_(AppKit.NSMenuItem.separatorItem())

    # Controls
    menu.addItem_(_make_action_item("Refresh Now", "refreshNow:", target, key="r"))

    providers_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        "Providers", None, ""
    )
    providers_sub = AppKit.NSMenu.alloc().initWithTitle_("Providers")
    providers_sub.setAutoenablesItems_(False)
    for provider in all_providers:
        providers_sub.addItem_(
            _make_action_item(
                provider.name,
                "toggleProvider:",
                target,
                checked=(provider.id in enabled_set),
                represented=provider.id,
            )
        )
    providers_item.setSubmenu_(providers_sub)
    menu.addItem_(providers_item)

    display_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        "Display", None, ""
    )
    display_sub = AppKit.NSMenu.alloc().initWithTitle_("Display")
    display_sub.setAutoenablesItems_(False)
    display_sub.addItem_(
        _make_action_item(
            "Show Percentage in Menu Bar",
            "toggleShowPercent:",
            target,
            checked=config.show_percent,
        )
    )
    display_sub.addItem_(AppKit.NSMenuItem.separatorItem())
    display_sub.addItem_(
        _make_action_item(
            "Show Used (%)",
            "setUsedMode:",
            target,
            checked=(not config.remaining_mode),
        )
    )
    display_sub.addItem_(
        _make_action_item(
            "Show Remaining (%)",
            "setRemainingMode:",
            target,
            checked=config.remaining_mode,
        )
    )
    display_item.setSubmenu_(display_sub)
    menu.addItem_(display_item)

    menu.addItem_(
        _make_action_item(
            "Start at Login",
            "toggleStartAtLogin:",
            target,
            checked=login_enabled,
        )
    )
    menu.addItem_(_make_action_item("Settings…", "openSettings:", target, key=","))
    menu.addItem_(AppKit.NSMenuItem.separatorItem())
    menu.addItem_(_make_action_item("Quit TokenLimits", "quitApp:", target, key="q"))
    return menu

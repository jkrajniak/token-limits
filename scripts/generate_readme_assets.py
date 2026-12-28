"""Generate hero banners (light/dark) and a UI preview image for README.md."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import AppKit
import Foundation

from scripts.generate_icon import render_icon_bitmap
from token_limits.model import Severity, Window, utc_now
from token_limits.ui.menu import (
    MENU_WIDTH,
    NoticeView,
    ProviderHeaderView,
    UsageBarView,
    format_countdown,
    format_window_percent,
)
from token_limits.ui.rings import (
    RingSpec,
    render_status_bar_image,
    save_nsimage_png,
)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "docs" / "assets"


def _make_bitmap(width: float, height: float, scale: float = 2.0) -> AppKit.NSBitmapImageRep:
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None,
        int(round(width * scale)),
        int(round(height * scale)),
        8,
        4,
        True,
        False,
        AppKit.NSCalibratedRGBColorSpace,
        0,
        0,
    )
    rep.setSize_(Foundation.NSMakeSize(width, height))
    return rep


def _save_rep(rep: AppKit.NSBitmapImageRep, width: float, height: float, path: Path) -> Path:
    img = AppKit.NSImage.alloc().initWithSize_(Foundation.NSMakeSize(width, height))
    img.addRepresentation_(rep)
    return save_nsimage_png(img, path)


def render_banner(output_path: Path, *, dark: bool, scale: float = 2.0) -> Path:
    """Render a transparent-background README hero banner for light or dark GitHub themes."""
    w, h = 640.0, 148.0
    rep = _make_bitmap(w, h, scale=scale)
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    try:
        # Subtle pill card background
        card_rect = Foundation.NSMakeRect(6.0, 6.0, w - 12.0, h - 12.0)
        card = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(card_rect, 22.0, 22.0)
        if dark:
            bg = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(
                AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.11, 0.13, 0.17, 1.0),
                AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.07, 0.08, 0.11, 1.0),
            )
            border = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.12)
            ink = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.96, 0.97, 0.99, 1.0)
            sub_ink = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.68, 0.72, 0.78, 1.0)
            pill_bg = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.07)
            pill_border = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.14)
        else:
            bg = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(
                AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.98, 0.99, 1.00, 1.0),
                AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.93, 0.95, 0.97, 1.0),
            )
            border = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.10)
            ink = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.09, 0.11, 0.15, 1.0)
            sub_ink = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.35, 0.39, 0.45, 1.0)
            pill_bg = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.04)
            pill_border = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.10)

        bg.drawInBezierPath_angle_(card, -90.0)
        card.setLineWidth_(1.2)
        border.setStroke()
        card.stroke()

        # App icon on left
        icon_rep = render_icon_bitmap(256)
        icon_img = AppKit.NSImage.alloc().initWithSize_(Foundation.NSMakeSize(92.0, 92.0))
        icon_img.addRepresentation_(icon_rep)
        icon_img.drawInRect_(Foundation.NSMakeRect(28.0, (h - 92.0) / 2.0, 92.0, 92.0))

        # Wordmark + subtitle
        title_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(
                38.0, AppKit.NSFontWeightBold
            ),
            AppKit.NSForegroundColorAttributeName: ink,
        }
        Foundation.NSString.stringWithString_("TokenLimits").drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(138.0, 68.0),
            title_attrs,
        )

        sub_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(
                14.0, AppKit.NSFontWeightRegular
            ),
            AppKit.NSForegroundColorAttributeName: sub_ink,
        }
        Foundation.NSString.stringWithString_(
            "macOS menu bar ring gauges for AI usage limits"
        ).drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(140.0, 42.0),
            sub_attrs,
        )

        # Mini live menu-bar pill on top-right
        rings = [
            RingSpec(mark="C", used_percent=22.0, severity=Severity.NORMAL),
            RingSpec(mark="A", used_percent=74.0, severity=Severity.WARNING),
            RingSpec(mark="G", used_percent=93.0, severity=Severity.CRITICAL),
            RingSpec(mark="O", used_percent=41.0, severity=Severity.NORMAL),
        ]
        bar_img = render_status_bar_image(rings, dark=dark, scale=scale)
        bw, bh = bar_img.size().width, bar_img.size().height
        pill_w = bw + 20.0
        pill_h = bh + 12.0
        px = w - pill_w - 28.0
        py = h - pill_h - 32.0
        pill = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            Foundation.NSMakeRect(px, py, pill_w, pill_h), pill_h / 2.0, pill_h / 2.0
        )
        pill_bg.setFill()
        pill.fill()
        pill.setLineWidth_(1.0)
        pill_border.setStroke()
        pill.stroke()

        bar_img.drawInRect_(Foundation.NSMakeRect(px + 10.0, py + 6.0, bw, bh))
    finally:
        AppKit.NSGraphicsContext.restoreGraphicsState()

    return _save_rep(rep, w, h, output_path)


def _draw_dropdown_panel(
    *,
    x: float,
    y_top: float,
    dark: bool,
    remaining_mode: bool,
    scale: float,
) -> None:
    """Draw a realistic macOS menu bar strip + dropdown card using our real AppKit views."""
    now = utc_now()
    panel_w = MENU_WIDTH
    bar_h = 28.0
    gap = 6.0

    appearance_name = AppKit.NSAppearanceNameDarkAqua if dark else AppKit.NSAppearanceNameAqua
    appearance = AppKit.NSAppearance.appearanceNamed_(appearance_name)

    # Sample data
    sections = [
        (
            "Claude",
            "Updated 1m ago",
            False,
            None,
            [
                Window("5-hour", 18.0, reset_at=now + timedelta(hours=3, minutes=20)),
                Window("Weekly", 46.0, reset_at=now + timedelta(days=3, hours=11)),
            ],
        ),
        (
            "Antigravity",
            "Updated 1m ago",
            False,
            None,
            [
                Window("Gemini Models (5-hour)", 74.0, reset_at=now + timedelta(minutes=38)),
                Window("Gemini Models (Weekly)", 28.0, reset_at=now + timedelta(days=5, hours=18)),
            ],
        ),
        (
            "Cursor (Grok Build)",
            "Updated 2m ago",
            False,
            None,
            [
                Window(
                    "Included plan",
                    92.0,
                    reset_at=now + timedelta(days=9, hours=4),
                    detail="Auto 42% · API 92%",
                ),
            ],
        ),
        (
            "OpenAI",
            "Stale · 18m ago",
            True,
            "Stale (18m ago): OpenAI rate limited (HTTP 429)",
            [
                Window("5-hour", 55.0, reset_at=now + timedelta(hours=1, minutes=45)),
            ],
        ),
    ]

    # Build views to compute exact height
    items: list[tuple[str, AppKit.NSView | None, float]] = []
    for idx, (name, subtitle, stale, notice_text, windows) in enumerate(sections):
        if idx > 0:
            items.append(("sep", None, 9.0))
        hdr = ProviderHeaderView.alloc().initWithFrame_title_subtitle_stale_(
            Foundation.NSMakeRect(0, 0, panel_w, 22.0), name, subtitle, stale
        )
        items.append(("view", hdr, 22.0))
        if notice_text:
            nv = NoticeView.alloc().initWithFrame_text_severity_(
                Foundation.NSMakeRect(0, 0, panel_w, 22.0), notice_text, Severity.WARNING
            )
            items.append(("view", nv, 22.0))
        for w in windows:
            cd = format_countdown(w.reset_at, now=now)
            detail = w.detail or ""
            rh = 44.0 if (detail or cd) else 32.0
            row = UsageBarView.alloc().initWithFrame_label_percentText_fillPercent_severity_detail_countdown_(
                Foundation.NSMakeRect(0, 0, panel_w, rh),
                w.label,
                format_window_percent(w, remaining=remaining_mode),
                w.display_percent(remaining=remaining_mode),
                w.severity(),
                detail,
                cd,
            )
            items.append(("view", row, rh))

    pad_v = 8.0
    panel_h = pad_v * 2 + sum(h for _, _, h in items)

    # Menu bar strip at top
    bar_rect = Foundation.NSMakeRect(x, y_top - bar_h, panel_w, bar_h)
    bar_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(bar_rect, 8.0, 8.0)
    bar_bg = (
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.14, 0.15, 0.18, 1.0)
        if dark
        else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.91, 0.92, 0.94, 1.0)
    )
    bar_bg.setFill()
    bar_path.fill()

    label_text = "Dark · Remaining %" if remaining_mode else "Light · Used %"
    label_color = (
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.78, 0.81, 0.86, 1.0)
        if dark
        else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.30, 0.34, 0.40, 1.0)
    )
    Foundation.NSString.stringWithString_(label_text).drawAtPoint_withAttributes_(
        Foundation.NSMakePoint(x + 12.0, y_top - bar_h + 7.5),
        {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(
                11.0, AppKit.NSFontWeightMedium
            ),
            AppKit.NSForegroundColorAttributeName: label_color,
        },
    )

    ring_specs = [
        RingSpec("C", 46.0, 54.0 if remaining_mode else 46.0, Severity.NORMAL, False, False),
        RingSpec("A", 74.0, 26.0 if remaining_mode else 74.0, Severity.WARNING, False, False),
        RingSpec("G", 92.0, 8.0 if remaining_mode else 92.0, Severity.CRITICAL, False, False),
        RingSpec("O", 55.0, 45.0 if remaining_mode else 55.0, Severity.NORMAL, True, False),
    ]
    rings_img = render_status_bar_image(ring_specs, dark=dark, scale=scale)
    rw, rh = rings_img.size().width, rings_img.size().height
    rings_img.drawInRect_(
        Foundation.NSMakeRect(x + panel_w - rw - 10.0, y_top - bar_h + (bar_h - rh) / 2.0, rw, rh)
    )

    # Dropdown popover panel below menu bar
    panel_y = y_top - bar_h - gap - panel_h
    panel_rect = Foundation.NSMakeRect(x, panel_y, panel_w, panel_h)
    panel_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(panel_rect, 11.0, 11.0)
    panel_bg = (
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.16, 0.17, 0.20, 1.0)
        if dark
        else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.98, 0.98, 0.99, 1.0)
    )
    panel_border = (
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.14)
        if dark
        else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.12)
    )
    panel_bg.setFill()
    panel_path.fill()
    panel_path.setLineWidth_(1.0)
    panel_border.setStroke()
    panel_path.stroke()

    # Render each custom NSView inside the chosen macOS appearance
    prev_app = AppKit.NSAppearance.currentAppearance()
    AppKit.NSAppearance.setCurrentAppearance_(appearance)
    try:
        cursor_y = panel_y + panel_h - pad_v
        for kind, view, item_h in items:
            cursor_y -= item_h
            if kind == "sep":
                sep_y = cursor_y + item_h / 2.0
                sep = AppKit.NSBezierPath.bezierPath()
                sep.setLineWidth_(1.0)
                sep.moveToPoint_(Foundation.NSMakePoint(x + 12.0, sep_y))
                sep.lineToPoint_(Foundation.NSMakePoint(x + panel_w - 12.0, sep_y))
                sep_col = (
                    AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.10)
                    if dark
                    else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.08)
                )
                sep_col.setStroke()
                sep.stroke()
            elif view is not None:
                view.setAppearance_(appearance)
                AppKit.NSGraphicsContext.saveGraphicsState()
                t = Foundation.NSAffineTransform.transform()
                t.translateXBy_yBy_(x, cursor_y)
                t.concat()
                view.drawRect_(view.bounds())
                AppKit.NSGraphicsContext.restoreGraphicsState()
    finally:
        AppKit.NSAppearance.setCurrentAppearance_(prev_app)


def render_showcase(output_path: Path, *, scale: float = 2.0) -> Path:
    """Render side-by-side Light (Used %) and Dark (Remaining %) menu bar + dropdown previews."""
    w, h = 660.0, 480.0
    rep = _make_bitmap(w, h, scale=scale)
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    try:
        # Subtle split backdrop
        left_bg = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            Foundation.NSMakeRect(4.0, 4.0, w / 2.0 - 8.0, h - 8.0), 16.0, 16.0
        )
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.88, 0.90, 0.93, 1.0).setFill()
        left_bg.fill()

        right_bg = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            Foundation.NSMakeRect(w / 2.0 + 4.0, 4.0, w / 2.0 - 8.0, h - 8.0), 16.0, 16.0
        )
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.09, 0.10, 0.12, 1.0).setFill()
        right_bg.fill()

        _draw_dropdown_panel(x=16.0, y_top=h - 16.0, dark=False, remaining_mode=False, scale=scale)
        _draw_dropdown_panel(
            x=w / 2.0 + 14.0, y_top=h - 16.0, dark=True, remaining_mode=True, scale=scale
        )
    finally:
        AppKit.NSGraphicsContext.restoreGraphicsState()

    return _save_rep(rep, w, h, output_path)


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    b_light = render_banner(ASSETS_DIR / "banner-light.png", dark=False)
    b_dark = render_banner(ASSETS_DIR / "banner-dark.png", dark=True)
    showcase = render_showcase(ASSETS_DIR / "preview.png")
    print(f"Generated {b_light}, {b_dark}, {showcase}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

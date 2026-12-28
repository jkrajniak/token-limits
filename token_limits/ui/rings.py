"""Ring gauge rendering for the macOS menu bar using PyObjC/AppKit."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import AppKit
import Foundation

from token_limits.model import Severity, clamp_percent

BAR_HEIGHT = 22.0
RING_DIAMETER = 17.5
RING_STROKE = 2.3
RING_GAP_COMPACT = 5.0
RING_GAP_WITH_TEXT = 7.0
TEXT_GAP = 2.5
PADDING_X = 2.0


@dataclass(frozen=True)
class RingSpec:
    """Visual parameters for one provider ring gauge."""

    mark: str
    used_percent: float | None = None
    display_percent: float | None = None
    severity: Severity | None = None
    stale: bool = False
    show_percent: bool = False


def color_for_severity(
    severity: Severity | None,
    *,
    dark: bool,
    alpha: float = 1.0,
) -> AppKit.NSColor:
    """Return a legible status colour for light or dark menu bars."""
    if severity is Severity.CRITICAL:
        r, g, b = (1.0, 0.27, 0.23) if dark else (0.86, 0.15, 0.15)
    elif severity is Severity.WARNING:
        r, g, b = (1.0, 0.62, 0.04) if dark else (0.85, 0.47, 0.02)
    else:
        r, g, b = (0.19, 0.82, 0.35) if dark else (0.11, 0.62, 0.28)
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, alpha)


def _ink_color(*, dark: bool, alpha: float = 1.0) -> AppKit.NSColor:
    val = 1.0 if dark else 0.0
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(val, val, val, alpha)


def _track_color(*, dark: bool, dimmed: bool = False) -> AppKit.NSColor:
    if dark:
        alpha = 0.16 if dimmed else 0.24
        return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, alpha)
    alpha = 0.12 if dimmed else 0.18
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, alpha)


def _percent_text(spec: RingSpec) -> str:
    if spec.used_percent is None:
        return "—"
    pct = spec.display_percent if spec.display_percent is not None else spec.used_percent
    return f"{round(clamp_percent(pct))}%"


def _text_attributes(
    *,
    size: float,
    weight: float,
    color: AppKit.NSColor,
    monospaced_digits: bool = False,
) -> dict:
    if monospaced_digits:
        font = AppKit.NSFont.monospacedDigitSystemFontOfSize_weight_(size, weight)
    else:
        font = AppKit.NSFont.systemFontOfSize_weight_(size, weight)
    return {
        AppKit.NSFontAttributeName: font,
        AppKit.NSForegroundColorAttributeName: color,
    }


def _measure_text(text: str, attrs: dict) -> tuple[float, float]:
    ns_str = Foundation.NSString.stringWithString_(text)
    size = ns_str.sizeWithAttributes_(attrs)
    return float(size.width), float(size.height)


def _draw_single_ring(
    spec: RingSpec,
    *,
    x: float,
    y_center: float,
    dark: bool,
) -> float:
    """Draw one ring (and optional percentage label) and return the width consumed."""
    radius = (RING_DIAMETER - RING_STROKE) / 2.0
    cx = x + RING_DIAMETER / 2.0
    cy = y_center
    no_data = spec.used_percent is None

    # Track circle
    track = AppKit.NSBezierPath.bezierPath()
    track.setLineWidth_(RING_STROKE)
    track.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
        Foundation.NSMakePoint(cx, cy),
        radius,
        0.0,
        360.0,
        False,
    )
    fill_pct = (
        clamp_percent(
            spec.display_percent if spec.display_percent is not None else spec.used_percent
        )
        if not no_data
        else 0.0
    )
    if not no_data and fill_pct == 0.0 and spec.severity is Severity.CRITICAL:
        color_for_severity(Severity.CRITICAL, dark=dark, alpha=0.45).setStroke()
    else:
        _track_color(dark=dark, dimmed=no_data).setStroke()
    track.stroke()

    # Fill arc (clockwise from 12 o'clock)
    if not no_data and fill_pct > 0.0:
        sweep = max(3.6, 360.0 * (fill_pct / 100.0))
        arc = AppKit.NSBezierPath.bezierPath()
        arc.setLineWidth_(RING_STROKE)
        arc.setLineCapStyle_(AppKit.NSLineCapStyleRound)
        arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
            Foundation.NSMakePoint(cx, cy),
            radius,
            90.0,
            90.0 - sweep,
            True,
        )
        fill_alpha = 0.55 if spec.stale else 1.0
        color_for_severity(spec.severity, dark=dark, alpha=fill_alpha).setStroke()
        arc.stroke()

    # Center provider mark
    mark = (spec.mark or "?")[:2]
    font_size = 8.5 if len(mark) == 1 else 6.8
    mark_alpha = 0.42 if no_data else (0.72 if spec.stale else 0.92)
    mark_attrs = _text_attributes(
        size=font_size,
        weight=AppKit.NSFontWeightBold,
        color=_ink_color(dark=dark, alpha=mark_alpha),
    )
    mw, mh = _measure_text(mark, mark_attrs)
    Foundation.NSString.stringWithString_(mark).drawAtPoint_withAttributes_(
        Foundation.NSMakePoint(cx - mw / 2.0, cy - mh / 2.0 - 0.3),
        mark_attrs,
    )

    # Error mark (no data) or stale dot
    if no_data:
        badge_d = 6.2
        bx = x + RING_DIAMETER - badge_d + 1.2
        by = cy + RING_DIAMETER / 2.0 - badge_d + 1.0
        badge = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
            Foundation.NSMakeRect(bx, by, badge_d, badge_d)
        )
        color_for_severity(Severity.CRITICAL, dark=dark, alpha=0.95).setFill()
        badge.fill()
        bang_attrs = _text_attributes(
            size=5.4,
            weight=AppKit.NSFontWeightHeavy,
            color=AppKit.NSColor.whiteColor(),
        )
        bw, bh = _measure_text("!", bang_attrs)
        Foundation.NSString.stringWithString_("!").drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(bx + (badge_d - bw) / 2.0, by + (badge_d - bh) / 2.0 - 0.2),
            bang_attrs,
        )
    elif spec.stale:
        dot_d = 4.6
        dx = x + RING_DIAMETER - dot_d + 0.8
        dy = cy - RING_DIAMETER / 2.0 - 0.4
        dot = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
            Foundation.NSMakeRect(dx, dy, dot_d, dot_d)
        )
        color_for_severity(Severity.WARNING, dark=dark, alpha=0.95).setFill()
        dot.fill()

    consumed = RING_DIAMETER

    if spec.show_percent:
        label = _percent_text(spec)
        if no_data:
            text_color = _ink_color(dark=dark, alpha=0.45)
        elif spec.severity in (Severity.WARNING, Severity.CRITICAL):
            text_color = color_for_severity(
                spec.severity,
                dark=dark,
                alpha=0.72 if spec.stale else 1.0,
            )
        else:
            text_color = _ink_color(dark=dark, alpha=0.65 if spec.stale else 0.90)
        pct_attrs = _text_attributes(
            size=11.0,
            weight=AppKit.NSFontWeightMedium,
            color=text_color,
            monospaced_digits=True,
        )
        tw, th = _measure_text(label, pct_attrs)
        Foundation.NSString.stringWithString_(label).drawAtPoint_withAttributes_(
            Foundation.NSMakePoint(x + RING_DIAMETER + TEXT_GAP, cy - th / 2.0 - 0.3),
            pct_attrs,
        )
        consumed += TEXT_GAP + tw

    return consumed


def measure_status_bar_width(specs: Sequence[RingSpec]) -> float:
    """Compute the logical width in points needed for a row of rings."""
    items = list(specs) or [RingSpec(mark="–", used_percent=None)]
    total = PADDING_X * 2.0
    dummy_attrs = _text_attributes(
        size=11.0,
        weight=AppKit.NSFontWeightMedium,
        color=AppKit.NSColor.blackColor(),
        monospaced_digits=True,
    )
    for idx, spec in enumerate(items):
        if idx > 0:
            total += RING_GAP_WITH_TEXT if spec.show_percent else RING_GAP_COMPACT
        total += RING_DIAMETER
        if spec.show_percent:
            tw, _ = _measure_text(_percent_text(spec), dummy_attrs)
            total += TEXT_GAP + tw
    return math.ceil(total)


def render_status_bar_image(
    specs: Sequence[RingSpec],
    *,
    dark: bool,
    scale: float = 2.0,
    background_color: AppKit.NSColor | None = None,
) -> AppKit.NSImage:
    """Render one or more provider ring gauges into a crisp Retina NSImage."""
    items = list(specs) or [RingSpec(mark="–", used_percent=None)]
    width = max(RING_DIAMETER + PADDING_X * 2.0, measure_status_bar_width(items))
    height = BAR_HEIGHT

    px_w = max(1, int(round(width * scale)))
    px_h = max(1, int(round(height * scale)))

    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None,
        px_w,
        px_h,
        8,
        4,
        True,
        False,
        AppKit.NSCalibratedRGBColorSpace,
        0,
        0,
    )
    rep.setSize_(Foundation.NSMakeSize(width, height))

    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    try:
        if background_color is not None:
            background_color.setFill()
            AppKit.NSBezierPath.fillRect_(Foundation.NSMakeRect(0.0, 0.0, width, height))

        x = PADDING_X
        y_center = height / 2.0
        for idx, spec in enumerate(items):
            if idx > 0:
                x += RING_GAP_WITH_TEXT if spec.show_percent else RING_GAP_COMPACT
            x += _draw_single_ring(spec, x=x, y_center=y_center, dark=dark)
    finally:
        AppKit.NSGraphicsContext.restoreGraphicsState()

    image = AppKit.NSImage.alloc().initWithSize_(Foundation.NSMakeSize(width, height))
    image.addRepresentation_(rep)
    image.setTemplate_(False)
    return image


def save_nsimage_png(image: AppKit.NSImage, output_path: Path) -> Path:
    """Write an NSImage to disk as a PNG file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    reps = image.representations()
    bitmap = None
    for rep in reps:
        if isinstance(rep, AppKit.NSBitmapImageRep):
            bitmap = rep
            break
    if bitmap is None:
        tiff = image.TIFFRepresentation()
        bitmap = AppKit.NSBitmapImageRep.imageRepWithData_(tiff)
    png_data = bitmap.representationUsingType_properties_(
        AppKit.NSBitmapImageFileTypePNG,
        {},
    )
    png_data.writeToFile_atomically_(str(output_path), True)
    return output_path


def render_preview_sheet(output_path: Path, *, scale: float = 2.0) -> Path:
    """Render a light + dark preview contact sheet PNG of all ring states."""
    sample_compact = [
        RingSpec(mark="C", used_percent=22.0, severity=Severity.NORMAL),
        RingSpec(mark="A", used_percent=76.0, severity=Severity.WARNING),
        RingSpec(mark="G", used_percent=95.0, severity=Severity.CRITICAL),
        RingSpec(mark="O", used_percent=48.0, severity=Severity.NORMAL, stale=True),
        RingSpec(mark="E", used_percent=None),
    ]
    sample_pct_used = [
        RingSpec(mark="C", used_percent=22.0, display_percent=22.0, severity=Severity.NORMAL, show_percent=True),
        RingSpec(mark="A", used_percent=76.0, display_percent=76.0, severity=Severity.WARNING, show_percent=True),
        RingSpec(mark="G", used_percent=95.0, display_percent=95.0, severity=Severity.CRITICAL, show_percent=True),
        RingSpec(mark="O", used_percent=None, show_percent=True),
    ]
    sample_pct_rem = [
        RingSpec(mark="C", used_percent=22.0, display_percent=78.0, severity=Severity.NORMAL, show_percent=True),
        RingSpec(mark="G", used_percent=95.0, display_percent=5.0, severity=Severity.CRITICAL, show_percent=True),
        RingSpec(mark="O", used_percent=60.0, display_percent=40.0, severity=Severity.NORMAL, stale=True, show_percent=True),
    ]

    rows = [
        ("Light · compact (normal / warn / crit / stale / no-data)", False, sample_compact),
        ("Dark · compact (normal / warn / crit / stale / no-data)", True, sample_compact),
        ("Light · used %", False, sample_pct_used),
        ("Dark · used %", True, sample_pct_used),
        ("Light · remaining % (95% used -> 5% critical)", False, sample_pct_rem),
        ("Dark · remaining % (95% used -> 5% critical)", True, sample_pct_rem),
    ]

    sheet_w = 560.0
    row_h = 40.0
    sheet_h = row_h * len(rows)

    px_w = int(round(sheet_w * scale))
    px_h = int(round(sheet_h * scale))
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None,
        px_w,
        px_h,
        8,
        4,
        True,
        False,
        AppKit.NSCalibratedRGBColorSpace,
        0,
        0,
    )
    rep.setSize_(Foundation.NSMakeSize(sheet_w, sheet_h))
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    try:
        for idx, (caption, dark, specs) in enumerate(rows):
            y_bottom = sheet_h - (idx + 1) * row_h
            bg = (
                AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.13, 0.14, 0.16, 1.0)
                if dark
                else AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.94, 0.95, 0.96, 1.0)
            )
            bg.setFill()
            AppKit.NSBezierPath.fillRect_(Foundation.NSMakeRect(0.0, y_bottom, sheet_w, row_h))

            caption_attrs = _text_attributes(
                size=11.0,
                weight=AppKit.NSFontWeightRegular,
                color=_ink_color(dark=dark, alpha=0.85),
            )
            Foundation.NSString.stringWithString_(caption).drawAtPoint_withAttributes_(
                Foundation.NSMakePoint(14.0, y_bottom + 13.0),
                caption_attrs,
            )

            img = render_status_bar_image(specs, dark=dark, scale=scale)
            img_size = img.size()
            dest = Foundation.NSMakeRect(
                sheet_w - img_size.width - 14.0,
                y_bottom + (row_h - img_size.height) / 2.0,
                img_size.width,
                img_size.height,
            )
            img.drawInRect_(dest)
    finally:
        AppKit.NSGraphicsContext.restoreGraphicsState()

    image = AppKit.NSImage.alloc().initWithSize_(Foundation.NSMakeSize(sheet_w, sheet_h))
    image.addRepresentation_(rep)
    return save_nsimage_png(image, output_path)

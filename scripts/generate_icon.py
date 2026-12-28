"""Generate a crisp macOS .icns app icon for TokenLimits using AppKit + iconutil."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import AppKit
import Foundation

ICON_SIZES = (16, 32, 64, 128, 256, 512, 1024)


def render_icon_bitmap(size_px: int) -> AppKit.NSBitmapImageRep:
    """Render a square TokenLimits macOS app icon at `size_px` x `size_px`."""
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None,
        size_px,
        size_px,
        8,
        4,
        True,
        False,
        AppKit.NSCalibratedRGBColorSpace,
        0,
        0,
    )
    rep.setSize_(Foundation.NSMakeSize(float(size_px), float(size_px)))

    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    try:
        s = float(size_px)
        inset = s * 0.09
        box = Foundation.NSMakeRect(inset, inset, s - 2 * inset, s - 2 * inset)
        radius = (s - 2 * inset) * 0.225

        # Rounded squircle background with subtle vertical dark gradient
        bg_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            box, radius, radius
        )
        grad = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.14, 0.16, 0.21, 1.0),
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.07, 0.08, 0.11, 1.0),
        )
        grad.drawInBezierPath_angle_(bg_path, -90.0)

        # Subtle inner border highlight
        bg_path.setLineWidth_(max(1.0, s * 0.012))
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.14).setStroke()
        bg_path.stroke()

        # 2x2 ring gauges inside the icon
        ring_specs = [
            # (cx_ratio, cy_ratio, sweep_pct, (r, g, b))
            (0.355, 0.645, 0.34, (0.19, 0.82, 0.35)),  # top-left: green
            (0.645, 0.645, 0.76, (1.00, 0.62, 0.04)),  # top-right: amber
            (0.355, 0.355, 0.92, (1.00, 0.27, 0.23)),  # bottom-left: red
            (0.645, 0.355, 0.56, (0.20, 0.78, 0.92)),  # bottom-right: cyan
        ]
        ring_r = s * 0.105
        stroke_w = max(1.5, s * 0.036)

        for cx_r, cy_r, frac, (r, g, b) in ring_specs:
            center = Foundation.NSMakePoint(s * cx_r, s * cy_r)

            track = AppKit.NSBezierPath.bezierPath()
            track.setLineWidth_(stroke_w)
            track.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
                center, ring_r, 0.0, 360.0, False
            )
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 1.0, 1.0, 0.16).setStroke()
            track.stroke()

            arc = AppKit.NSBezierPath.bezierPath()
            arc.setLineWidth_(stroke_w)
            arc.setLineCapStyle_(AppKit.NSLineCapStyleRound)
            arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
                center, ring_r, 90.0, 90.0 - 360.0 * frac, True
            )
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1.0).setStroke()
            arc.stroke()
    finally:
        AppKit.NSGraphicsContext.restoreGraphicsState()

    return rep


def _write_png(rep: AppKit.NSBitmapImageRep, path: Path) -> None:
    png_data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
    png_data.writeToFile_atomically_(str(path), True)


def generate_icns(output_icns: Path, *, preview_png: Path | None = None) -> Path:
    """Create a multi-resolution macOS .icns file using `iconutil`."""
    output_icns.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "TokenLimits.iconset"
        iconset.mkdir()

        bitmaps = {sz: render_icon_bitmap(sz) for sz in ICON_SIZES}

        mapping = [
            ("icon_16x16.png", 16),
            ("icon_16x16@2x.png", 32),
            ("icon_32x32.png", 32),
            ("icon_32x32@2x.png", 64),
            ("icon_128x128.png", 128),
            ("icon_128x128@2x.png", 256),
            ("icon_256x256.png", 256),
            ("icon_256x256@2x.png", 512),
            ("icon_512x512.png", 512),
            ("icon_512x512@2x.png", 1024),
        ]
        for filename, sz in mapping:
            _write_png(bitmaps[sz], iconset / filename)

        if preview_png is not None:
            preview_png.parent.mkdir(parents=True, exist_ok=True)
            _write_png(bitmaps[512], preview_png)

        subprocess.run(
            ["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(output_icns)],
            check=True,
        )
    return output_icns


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("packaging/TokenLimits.icns")
    preview = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    result = generate_icns(out, preview_png=preview)
    print(f"Generated {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

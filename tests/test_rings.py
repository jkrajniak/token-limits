from pathlib import Path

import pytest

pytest.importorskip("AppKit")

from token_limits.model import Severity
from token_limits.ui.rings import (
    RingSpec,
    render_preview_sheet,
    render_status_bar_image,
    save_nsimage_png,
)


def test_render_rings_light_and_dark(tmp_path: Path) -> None:
    specs = [
        RingSpec(mark="C", used_percent=22.0, severity=Severity.NORMAL),
        RingSpec(mark="A", used_percent=75.0, severity=Severity.WARNING),
        RingSpec(mark="G", used_percent=95.0, severity=Severity.CRITICAL),
        RingSpec(mark="O", used_percent=None),
    ]
    light_img = render_status_bar_image(specs, dark=False)
    dark_img = render_status_bar_image(specs, dark=True)
    assert light_img.size().width > 60
    assert light_img.size().height == 22.0
    assert dark_img.size().width == light_img.size().width

    out = save_nsimage_png(light_img, tmp_path / "light.png")
    assert out.is_file()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_rings_with_percentages_and_empty_list(tmp_path: Path) -> None:
    with_pct = render_status_bar_image(
        [
            RingSpec(
                mark="C",
                used_percent=95.0,
                display_percent=5.0,
                severity=Severity.CRITICAL,
                show_percent=True,
            )
        ],
        dark=True,
    )
    without_pct = render_status_bar_image(
        [RingSpec(mark="C", used_percent=95.0, severity=Severity.CRITICAL, show_percent=False)],
        dark=True,
    )
    assert with_pct.size().width > without_pct.size().width

    empty = render_status_bar_image([], dark=False)
    assert empty.size().width >= 18.0

    sheet = render_preview_sheet(tmp_path / "sheet.png")
    assert sheet.is_file()
    assert sheet.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

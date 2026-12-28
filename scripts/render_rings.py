"""Render ring gauge variants to a PNG contact sheet for visual review."""

from __future__ import annotations

import sys
from pathlib import Path

from token_limits.ui.rings import render_preview_sheet


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("renders/rings_preview.png")
    path = render_preview_sheet(out)
    print(f"Rendered ring preview to {path}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Clean-Room Original macOS AppIcon Generator for `LifeAnalytics.app` (Daylight Chronometer).

Renders at 2x supersampled resolution (2048x2048 -> 1024x1024 LANCZOS) a crisp porcelain
squircle housing a precision deep-ink chronometer bezel, cardinal hour ticks, active cobalt
Deep Work arc, and cobalt axis pin, then packs `AppIcon.icns` via macOS `/usr/bin/iconutil`.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ICONSET_DIR = BASE_DIR / "build" / "AppIcon.iconset"
OUTPUT_ICNS = BASE_DIR / "dist" / "LifeAnalytics.app" / "Contents" / "Resources" / "AppIcon.icns"

ICON_SPECS = [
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


def render_master_png(size: int = 1024) -> "object":
    from PIL import Image, ImageDraw

    ss = size * 2
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    pad = int(ss * 0.085)
    radius = int(ss * 0.225)
    squircle = [pad, pad, ss - pad, ss - pad]

    # Matte porcelain instrument face (#FFFFFF) with crisp architectural border (#D5E2F0)
    draw.rounded_rectangle(
        squircle,
        radius=radius,
        fill=(255, 255, 255, 255),
        outline=(208, 222, 238, 255),
        width=max(4, ss // 110),
    )

    cx = ss // 2
    cy = ss // 2
    dial_r = int(ss * 0.285)
    dial_box = [cx - dial_r, cy - dial_r, cx + dial_r, cy + dial_r]
    ring_w = max(8, ss // 28)

    # Recessed chronometer track (#EEF4FA) + deep ink outer calibration ring (#0E1E2E)
    outer_r = int(ss * 0.325)
    outer_box = [cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r]
    draw.ellipse(outer_box, outline=(14, 30, 46, 255), width=max(6, ss // 44))
    draw.ellipse(dial_box, outline=(232, 240, 249, 255), width=ring_w)

    # Active Cobalt Deep Work progress arc (#1D63ED) from 12 o'clock (-90 deg) to ~240 deg
    draw.arc(dial_box, start=-90, end=155, fill=(29, 99, 237, 255), width=ring_w)

    # Cardinal calibration ticks at 12, 3, 6, 9 o'clock
    tick_inner = int(ss * 0.215)
    tick_outer = int(ss * 0.242)
    tick_w = max(4, ss // 96)
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        x1 = int(round(cx + tick_inner * math.cos(rad)))
        y1 = int(round(cy + tick_inner * math.sin(rad)))
        x2 = int(round(cx + tick_outer * math.cos(rad)))
        y2 = int(round(cy + tick_outer * math.sin(rad)))
        draw.line([(x1, y1), (x2, y2)], fill=(91, 110, 130, 255), width=tick_w)

    # Precision Cobalt center pin (#1D63ED)
    pin_r = int(ss * 0.088)
    draw.ellipse([cx - pin_r, cy - pin_r, cx + pin_r, cy + pin_r], fill=(29, 99, 237, 255))

    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ICONSET_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_ICNS.parent.mkdir(parents=True, exist_ok=True)

    try:
        from PIL import Image

        master = render_master_png(1024)
        for filename, px_size in ICON_SPECS:
            resized = master.resize((px_size, px_size), Image.Resampling.LANCZOS)
            resized.save(ICONSET_DIR / filename, format="PNG")
    except ImportError:
        print("Pillow not installed; skipping PNG iconset generation.")
        return

    if sys.platform == "darwin":
        subprocess.run(
            ["/usr/bin/iconutil", "-c", "icns", str(ICONSET_DIR), "-o", str(OUTPUT_ICNS)],
            check=True,
        )
        print(f"Generated {OUTPUT_ICNS}")


if __name__ == "__main__":
    main()

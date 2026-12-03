#!/usr/bin/env python3
"""
Clean-Room Original macOS AppIcon Generator for `LifeAnalytics.app`.

Draws a deep-ocean to electric-cyan rounded squircle with a stylized pulse wave
and focus ring using Pillow, then packs `AppIcon.icns` via macOS `/usr/bin/iconutil`.
"""

from __future__ import annotations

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

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.08)
    radius = int(size * 0.22)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(15, 23, 42, 255),
        outline=(56, 189, 248, 255),
        width=max(2, size // 48),
    )

    # Focus ring
    ring_pad = int(size * 0.20)
    draw.ellipse(
        [ring_pad, ring_pad, size - ring_pad, size - ring_pad],
        outline=(37, 99, 235, 230),
        width=max(3, size // 28),
    )

    # Productivity Pulse polyline across center
    pts = [
        (int(size * 0.24), int(size * 0.54)),
        (int(size * 0.38), int(size * 0.54)),
        (int(size * 0.45), int(size * 0.32)),
        (int(size * 0.54), int(size * 0.68)),
        (int(size * 0.62), int(size * 0.44)),
        (int(size * 0.76), int(size * 0.44)),
    ]
    draw.line(pts, fill=(16, 185, 129, 255), width=max(4, size // 22), joint="curve")
    return img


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

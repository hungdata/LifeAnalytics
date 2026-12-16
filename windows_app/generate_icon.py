#!/usr/bin/env python3
"""
Clean-Room Multi-Size Windows `.ico` Generator for `LifeAnalytics.exe` (Daylight Chronometer).

Renders at 2x supersampled resolution (2048x2048 -> LANCZOS) a crisp porcelain squircle
housing a precision deep-ink chronometer bezel, cardinal calibration ticks, active Cobalt
(`#2563EB`) Deep Work progress arc, and center axis pin, then packs all 7 Windows 10/11
High-DPI sizes (`16, 24, 32, 48, 64, 128, 256` px) into `windows_app/build/AppIcon.ico`.
"""

from __future__ import annotations

import io
import math
import struct
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
BUILD_DIR = BASE_DIR / "build"
OUTPUT_ICO = BUILD_DIR / "AppIcon.ico"

WINDOWS_ICO_SIZES: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)


def render_master_chronometer_png(size: int = 1024) -> "object":
    from PIL import Image, ImageDraw

    ss = size * 2
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    pad = int(ss * 0.075)
    radius = int(ss * 0.225)
    squircle = [pad, pad, ss - pad, ss - pad]

    # Matte Daylight Porcelain face (#FFFFFF) with crisp architectural border (#D0DEEE)
    draw.rounded_rectangle(
        squircle,
        radius=radius,
        fill=(255, 255, 255, 255),
        outline=(208, 222, 238, 255),
        width=max(4, ss // 105),
    )

    cx = ss // 2
    cy = ss // 2
    dial_r = int(ss * 0.288)
    dial_box = [cx - dial_r, cy - dial_r, cx + dial_r, cy + dial_r]
    ring_w = max(8, ss // 26)

    # Deep Ink outer bezel (#0E1E2E) + Glacier chronometer track (#E8F0F9)
    outer_r = int(ss * 0.332)
    outer_box = [cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r]
    draw.ellipse(outer_box, outline=(14, 30, 46, 255), width=max(6, ss // 42))
    draw.ellipse(dial_box, outline=(232, 240, 249, 255), width=ring_w)

    # Active Cobalt Deep Work progress arc (#2563EB) from 12 o'clock (-90 deg) to 155 deg
    draw.arc(dial_box, start=-90, end=155, fill=(37, 99, 235, 255), width=ring_w)

    # Cardinal calibration ticks at 12, 3, 6, 9 o'clock
    tick_inner = int(ss * 0.214)
    tick_outer = int(ss * 0.244)
    tick_w = max(4, ss // 92)
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        x1 = int(round(cx + tick_inner * math.cos(rad)))
        y1 = int(round(cy + tick_inner * math.sin(rad)))
        x2 = int(round(cx + tick_outer * math.cos(rad)))
        y2 = int(round(cy + tick_outer * math.sin(rad)))
        draw.line([(x1, y1), (x2, y2)], fill=(91, 110, 130, 255), width=tick_w)

    # Precision Cobalt center pin (#2563EB)
    pin_r = int(ss * 0.090)
    draw.ellipse([cx - pin_r, cy - pin_r, cx + pin_r, cy + pin_r], fill=(37, 99, 235, 255))

    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def pack_png_frames_to_ico(frames: list[tuple[int, bytes]]) -> bytes:
    """
    Pack `(px_size, png_bytes)` entries into a standards-compliant 32-bit RGBA Windows `.ico`
    container (`ICONDIR` magic `\\x00\\x00\\x01\\x00` + `ICONDIRENTRY` table + lossless PNG payloads).
    """
    count = len(frames)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + (16 * count)
    entries: list[bytes] = []
    payloads: list[bytes] = []

    for px, png_data in frames:
        dim_byte = 0 if px >= 256 else px
        entry = struct.pack(
            "<BBBBHHII",
            dim_byte,  # bWidth
            dim_byte,  # bHeight
            0,  # bColorCount (truecolor)
            0,  # bReserved
            1,  # wPlanes
            32,  # wBitCount (32-bit RGBA)
            len(png_data),  # dwBytesInRes
            offset,  # dwImageOffset
        )
        entries.append(entry)
        payloads.append(png_data)
        offset += len(png_data)

    return header + b"".join(entries) + b"".join(payloads)


def generate_windows_ico(output_path: Path = OUTPUT_ICO) -> Path:
    """Generate multi-size `AppIcon.ico` (`16, 24, 32, 48, 64, 128, 256` px) and return its path."""
    from PIL import Image

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    master = render_master_chronometer_png(1024)
    frames: list[tuple[int, bytes]] = []
    for px in WINDOWS_ICO_SIZES:
        resized = master.resize((px, px), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        frames.append((px, buf.getvalue()))

    ico_bytes = pack_png_frames_to_ico(frames)
    if ico_bytes[:4] != b"\x00\x00\x01\x00":
        raise RuntimeError("Invalid Windows ICO magic header generated")
    output_path.write_bytes(ico_bytes)
    return output_path


def main() -> None:
    out = generate_windows_ico(OUTPUT_ICO)
    print(f"Generated {out} ({out.stat().st_size} bytes, sizes={list(WINDOWS_ICO_SIZES)})")


if __name__ == "__main__":
    main()

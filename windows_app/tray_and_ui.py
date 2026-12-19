"""
Per-Monitor-V2 High-DPI Win32 System Tray (`Shell_NotifyIconW`), `388px` Borderless
Daylight Porcelain Popover (`SPI_GETWORKAREA` anchored across bottom/top/left/right taskbars),
Non-Locking `560x390` `TopMost` Floating Hyper-Focus Shield, and Headless Pillow UI Renderer.

Safety Invariants:
- Shield window is strictly `560x390` floating `TopMost`, dismissible immediately via `Esc`,
  `"✕"`, or `"Quay về"` with a 5.0s grace cooldown that restores `last_productive_hwnd`.
- Never traps OS keyboard hooks, never blocks user input, and never terminates user processes.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import traceback
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from windows_app.agent_vm import (
    SUPPORTED_WINDOWS_BROWSERS_COUNT,
    NativeWindowsObservation,
    WindowsAgentViewModel,
    collect_native_windows_observation,
)
from windows_app.config import DEFAULT_DASHBOARD_URL, DEFAULT_SAFE_RETURN_URL, WindowsAppConfig
from windows_app.hyperfocus import (
    ALL_WINDOWS_BROWSER_EXES,
    WindowsHyperFocusRules,
    infer_windows_browser_context_from_title,
)
from windows_app.registry_and_startup import SingleInstanceDeepLinkServer

POPOVER_WIDTH = 388
SHIELD_WIDTH = 560
SHIELD_HEIGHT = 390
FLOATING_WINDOW_LEVEL = 3


class DaylightPorcelainTheme:
    """Daylight Porcelain design tokens matching `DeepWorkTheme` and Contract C."""

    AIR = "#F8FAFC"  # (248, 250, 252), min(R,G,B)=248 >= 235
    AIR_RGB = (248, 250, 252)
    SURFACE = "#FFFFFF"
    SURFACE_RGB = (255, 255, 255)
    WELL = "#F6F9FC"
    WELL_RGB = (246, 249, 252)
    GLACIER = "#EEF4FA"
    GLACIER_RGB = (238, 244, 250)
    SEGMENT_TRACK = "#E7EEF6"
    SEGMENT_TRACK_RGB = (231, 238, 246)
    LINE = "#E1EAF3"
    LINE_RGB = (225, 234, 243)
    HAIRLINE = "#ECF2F8"
    HAIRLINE_RGB = (236, 242, 248)
    INK = "#0E1E2E"
    INK_RGB = (14, 30, 46)
    MUTED = "#5B6E82"
    MUTED_RGB = (91, 110, 130)
    COBALT = "#2563EB"  # (37, 99, 235)
    COBALT_RGB = (37, 99, 235)
    COBALT_DEEP_RGB = (21, 73, 184)
    COBALT_SOFT = "#EDF4FF"
    COBALT_SOFT_RGB = (237, 244, 255)
    MINT = "#138A63"
    MINT_RGB = (19, 138, 99)
    MINT_DEEP_RGB = (11, 107, 76)
    MINT_SOFT = "#E8F7F1"
    MINT_SOFT_RGB = (232, 247, 241)
    AMBER = "#C97A16"
    AMBER_RGB = (201, 122, 22)
    AMBER_DEEP_RGB = (146, 64, 14)
    AMBER_SOFT = "#FEF3C7"
    AMBER_SOFT_RGB = (254, 243, 199)
    AMBER_STRIP = "#FEFCE8"
    AMBER_STRIP_RGB = (254, 251, 235)
    CORAL = "#D92D4B"
    CORAL_RGB = (217, 45, 75)
    CORAL_DEEP_RGB = (166, 27, 56)
    CORAL_SOFT = "#FFF0F3"
    CORAL_SOFT_RGB = (255, 240, 243)


@dataclass(frozen=True)
class ScreenBounds:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)


def enable_windows_high_dpi() -> str:
    """
    Enable Per-Monitor-V2 High-DPI awareness on Windows 10/11 so the `388px` Popover
    and `560x390` Floating Shield render razor-sharp at 125%/150%/200% scaling.
    """
    if sys.platform != "win32":
        return "non_win32"
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per_monitor_v2"
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes

        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "per_monitor_v1"
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware.argtypes = []
        user32.SetProcessDPIAware.restype = ctypes.c_bool
        if user32.SetProcessDPIAware():
            return "system_dpi_aware"
    except Exception:  # noqa: BLE001
        pass
    return "unmodified"


def query_windows_screen_and_workarea() -> tuple[ScreenBounds, ScreenBounds, tuple[int, int] | None]:
    """Query primary screen metrics, `SPI_GETWORKAREA`, and cursor position via Win32 `user32`."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.GetSystemMetrics.argtypes = [ctypes.c_int]
            user32.GetSystemMetrics.restype = ctypes.c_int
            user32.SystemParametersInfoW.argtypes = [
                wintypes.UINT,
                wintypes.UINT,
                ctypes.c_void_p,
                wintypes.UINT,
            ]
            user32.SystemParametersInfoW.restype = wintypes.BOOL
            user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            user32.GetCursorPos.restype = wintypes.BOOL

            cx = int(user32.GetSystemMetrics(0) or 1920)  # SM_CXSCREEN
            cy = int(user32.GetSystemMetrics(1) or 1080)  # SM_CYSCREEN
            rect = wintypes.RECT(0, 0, cx, cy)
            SPI_GETWORKAREA = 0x0030
            user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
            pt = wintypes.POINT(0, 0)
            has_pt = bool(user32.GetCursorPos(ctypes.byref(pt)))
            screen = ScreenBounds(0, 0, cx, cy)
            work = ScreenBounds(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            cursor = (int(pt.x), int(pt.y)) if has_pt else None
            return screen, work, cursor
        except Exception:  # noqa: BLE001
            pass
    default_screen = ScreenBounds(0, 0, 1920, 1080)
    default_work = ScreenBounds(0, 0, 1920, 1032)
    return default_screen, default_work, (1820, 1056)


def detect_taskbar_edge(screen: ScreenBounds, work_area: ScreenBounds) -> str:
    """Detect Windows taskbar docking edge (`bottom`, `top`, `left`, or `right`) from `SPI_GETWORKAREA`."""
    top_gap = max(0, work_area.top - screen.top)
    bottom_gap = max(0, screen.bottom - work_area.bottom)
    left_gap = max(0, work_area.left - screen.left)
    right_gap = max(0, screen.right - work_area.right)

    best_edge = "bottom"
    best_gap = bottom_gap
    for edge_name, gap in (("top", top_gap), ("left", left_gap), ("right", right_gap)):
        if gap > best_gap:
            best_edge = edge_name
            best_gap = gap
    return best_edge


def compute_popover_anchor_rect(
    screen: ScreenBounds,
    work_area: ScreenBounds,
    cursor_pos: tuple[int, int] | None = None,
    popover_width: int = POPOVER_WIDTH,
    popover_height: int = 610,
    margin: int = 8,
) -> tuple[int, int, int, int]:
    """
    Compute `(x, y, width, height)` for the `388px` Daylight Porcelain Popover
    anchored cleanly to `SPI_GETWORKAREA` across bottom, top, left, and right Windows taskbars.
    """
    w = min(popover_width, max(280, work_area.width - 2 * margin))
    h = min(popover_height, max(320, work_area.height - 2 * margin))
    edge = detect_taskbar_edge(screen, work_area)

    if edge == "top":
        y = work_area.top + margin
        target_x = (cursor_pos[0] - w // 2) if cursor_pos else (work_area.right - w - margin)
        x = target_x
    elif edge == "left":
        x = work_area.left + margin
        target_y = (cursor_pos[1] - h // 2) if cursor_pos else (work_area.bottom - h - margin)
        y = target_y
    elif edge == "right":
        x = work_area.right - w - margin
        target_y = (cursor_pos[1] - h // 2) if cursor_pos else (work_area.bottom - h - margin)
        y = target_y
    else:  # bottom taskbar (Windows 10/11 default)
        y = work_area.bottom - h - margin
        target_x = (cursor_pos[0] - w // 2) if cursor_pos else (work_area.right - w - margin)
        x = target_x

    min_x = work_area.left + margin
    max_x = max(min_x, work_area.right - w - margin)
    min_y = work_area.top + margin
    max_y = max(min_y, work_area.bottom - h - margin)

    clamped_x = max(min_x, min(max_x, int(x)))
    clamped_y = max(min_y, min(max_y, int(y)))
    return clamped_x, clamped_y, w, h


def compute_centered_shield_rect(
    work_area: ScreenBounds,
    shield_width: int = SHIELD_WIDTH,
    shield_height: int = SHIELD_HEIGHT,
) -> tuple[int, int, int, int]:
    """Center the non-locking `560x390` Floating Shield card inside `work_area`."""
    x = work_area.left + max(0, (work_area.width - shield_width) // 2)
    y = work_area.top + max(0, (work_area.height - shield_height) // 2)
    return x, y, shield_width, shield_height


@dataclass
class FloatingShieldWindowSpec:
    """
    Logical & testable window model for the `560x390` non-locking `TopMost` Hyper-Focus Shield.
    Guarantees identical Escape/Return/Stop behavior in headless CI and live Tkinter GUI.
    """

    blocked_target: str
    on_return_to_work: Callable[[], None]
    on_emergency_stop: Callable[[], None]
    width: int = SHIELD_WIDTH
    height: int = SHIELD_HEIGHT
    level: int = FLOATING_WINDOW_LEVEL
    topmost: bool = True
    borderless: bool = True
    non_locking: bool = True
    can_become_key: bool = True
    can_become_main: bool = True
    visible: bool = True

    def handle_key_down(self, keysym: str) -> bool:
        if keysym.lower() in {"escape", "esc"}:
            self.visible = False
            self.on_return_to_work()
            return True
        return False

    def click_return_to_work(self) -> None:
        self.visible = False
        self.on_return_to_work()

    def click_emergency_stop(self) -> None:
        self.visible = False
        self.on_emergency_stop()


# ==============================================================================
# Headless High-Precision Pillow Daylight Porcelain Renderer (macOS/Linux/Win32)
# ==============================================================================

_FONT_CANDIDATES_REGULAR: tuple[str, ...] = (
    # Windows 10/11 Unicode fonts (full Vietnamese diacritics)
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    # macOS Unicode fonts (full Vietnamese diacritics)
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    # Linux CI Unicode fonts
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSans-Regular.ttf",
)

_FONT_CANDIDATES_BOLD: tuple[str, ...] = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSans-Bold.ttf",
)

_FONT_CACHE: dict[tuple[bool, int], Any] = {}


def _load_ui_font(size_px: int, bold: bool = False) -> Any:
    from PIL import ImageFont

    key = (bold, size_px)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached

    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REGULAR
    for fpath in candidates:
        if os.path.exists(fpath):
            try:
                font = ImageFont.truetype(fpath, size=size_px)
                _FONT_CACHE[key] = font
                return font
            except OSError:
                continue

    try:
        font = ImageFont.load_default(size=size_px)
    except TypeError:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _text_width(draw: Any, text: str, font: Any) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return max(0, int(bbox[2] - bbox[0]))


def _truncate_text_px(draw: Any, text: str, font: Any, max_width_px: int) -> str:
    clean = " ".join(text.splitlines()).strip()
    if _text_width(draw, clean, font) <= max_width_px:
        return clean
    ellipsis = "…"
    lo, hi = 0, len(clean)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = clean[:mid].rstrip() + ellipsis
        if _text_width(draw, cand, font) <= max_width_px:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _wrap_text_px(draw: Any, text: str, font: Any, max_width_px: int, max_lines: int = 3) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        trial = f"{cur} {word}"
        if _text_width(draw, trial, font) <= max_width_px:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)

    if len(lines) <= max_lines:
        return [_truncate_text_px(draw, ln, font, max_width_px) for ln in lines]

    kept = lines[: max_lines - 1]
    overflow = " ".join(lines[max_lines - 1 :])
    kept.append(_truncate_text_px(draw, overflow, font, max_width_px))
    return kept


def _paint_porcelain_air_backdrop(canvas: Any) -> None:
    """
    Paint a subtle Daylight Porcelain ambient studio gradient (`#FBFCFF` -> `#F1F6FC`)
    so every corner has `min(R,G,B) >= 241 >= 235` while avoiding flat synthetic fills.
    """
    from PIL import ImageDraw

    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    for y in range(h):
        t = y / max(1, h - 1)
        # Subtle diagonal/vertical porcelain illumination + micro-dither for crisp banding-free gradient
        r = int(round(250 - 7 * t))
        g = int(round(252 - 6 * t))
        b = int(round(255 - 3 * t))
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Very soft ambient porcelain grid lines (all >= 238 luminance)
    step = max(24, w // 24)
    for gx in range(step, w, step):
        draw.line([(gx, 0), (gx, h)], fill=(242, 247, 252), width=1)
    for gy in range(step, h, step):
        draw.line([(0, gy), (w, gy)], fill=(242, 247, 252), width=1)


def _draw_soft_card_shadow(
    draw: Any,
    box: tuple[int, int, int, int],
    radius: int,
    layers: int = 8,
) -> None:
    x1, y1, x2, y2 = box
    for i in range(layers, 0, -1):
        alpha_t = i / layers
        c_r = int(round(226 + 20 * alpha_t))
        c_g = int(round(234 + 16 * alpha_t))
        c_b = int(round(244 + 9 * alpha_t))
        draw.rounded_rectangle(
            [x1 - i, y1 - max(1, i // 2) + 2, x2 + i, y2 + i + 3],
            radius=radius + i,
            outline=(c_r, c_g, c_b),
            width=2,
        )


def _badge_palette_rgb(level: int, is_idle: bool) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    if is_idle:
        return DaylightPorcelainTheme.GLACIER_RGB, DaylightPorcelainTheme.INK_RGB
    if level == 2:
        return DaylightPorcelainTheme.COBALT_SOFT_RGB, DaylightPorcelainTheme.COBALT_DEEP_RGB
    if level == 1:
        return DaylightPorcelainTheme.MINT_SOFT_RGB, DaylightPorcelainTheme.MINT_DEEP_RGB
    if level == -1:
        return DaylightPorcelainTheme.AMBER_SOFT_RGB, DaylightPorcelainTheme.AMBER_DEEP_RGB
    if level <= -2:
        return DaylightPorcelainTheme.CORAL_SOFT_RGB, DaylightPorcelainTheme.CORAL_DEEP_RGB
    return DaylightPorcelainTheme.GLACIER_RGB, DaylightPorcelainTheme.INK_RGB


def render_shield_image(
    vm: WindowsAgentViewModel,
    blocked_target: str = "facebook.com",
    viewport_size: tuple[int, int] = (SHIELD_WIDTH, SHIELD_HEIGHT),
) -> Any:
    """
    Render the Daylight Porcelain Hyper-Focus Shield at 2x supersampling -> LANCZOS target size.
    Supports both `560x390` compact floating shield and `1280x800` desktop preview sheet.
    """
    from PIL import Image, ImageDraw

    vw, vh = viewport_size
    is_compact = vw <= 620 or vh <= 460
    scale = 2
    sw, sh = vw * scale, vh * scale

    canvas = Image.new("RGB", (sw, sh), DaylightPorcelainTheme.AIR_RGB)
    _paint_porcelain_air_backdrop(canvas)
    draw = ImageDraw.Draw(canvas)

    def s(px: float) -> int:
        return int(round(px * scale))

    if is_compact:
        card_w = vw - 24
        card_h = vh - 24
    else:
        card_w = 608
        card_h = 412

    cx1 = s((vw - card_w) / 2)
    cy1 = s((vh - card_h) / 2)
    cx2 = cx1 + s(card_w)
    cy2 = cy1 + s(card_h)

    _draw_soft_card_shadow(draw, (cx1, cy1, cx2, cy2), radius=s(16), layers=s(7))
    draw.rounded_rectangle(
        [cx1, cy1, cx2, cy2],
        radius=s(16),
        fill=DaylightPorcelainTheme.SURFACE_RGB,
        outline=DaylightPorcelainTheme.LINE_RGB,
        width=max(2, scale),
    )

    pad_x = s(22 if is_compact else 36)
    cur_y = cy1 + s(20 if is_compact else 32)
    inner_w = (cx2 - cx1) - 2 * pad_x

    # 1. Top Status Pill Row + Close Button
    f_pill = _load_ui_font(s(11.5 if is_compact else 12), bold=True)
    pill1_txt = "deep-work-time · Hyper Focus đang bật"
    p1_w = _text_width(draw, pill1_txt, f_pill) + s(20)
    p_h = s(26)
    draw.rounded_rectangle(
        [cx1 + pad_x, cur_y, cx1 + pad_x + p1_w, cur_y + p_h],
        radius=s(6),
        fill=DaylightPorcelainTheme.COBALT_SOFT_RGB,
    )
    draw.text((cx1 + pad_x + s(10), cur_y + s(5)), pill1_txt, font=f_pill, fill=DaylightPorcelainTheme.COBALT_RGB)

    rem_txt = (
        f"Còn lại {vm.format_hms(vm.focus_time_remaining_sec)}"
        if vm.focus_time_remaining_sec > 0
        else "Phiên bảo vệ đang hoạt động"
    )
    p2_x = cx1 + pad_x + p1_w + s(8)
    p2_w = _text_width(draw, rem_txt, f_pill) + s(20)
    draw.rounded_rectangle(
        [p2_x, cur_y, p2_x + p2_w, cur_y + p_h],
        radius=s(6),
        fill=DaylightPorcelainTheme.MINT_SOFT_RGB,
    )
    draw.text((p2_x + s(10), cur_y + s(5)), rem_txt, font=f_pill, fill=DaylightPorcelainTheme.MINT_RGB)

    # Close "X" button at top-right
    close_sz = s(26)
    close_x1 = cx2 - pad_x - close_sz
    draw.rounded_rectangle(
        [close_x1, cur_y, close_x1 + close_sz, cur_y + close_sz],
        radius=s(6),
        fill=DaylightPorcelainTheme.GLACIER_RGB,
    )
    m = s(8)
    draw.line(
        [(close_x1 + m, cur_y + m), (close_x1 + close_sz - m, cur_y + close_sz - m)],
        fill=DaylightPorcelainTheme.MUTED_RGB,
        width=max(2, scale),
    )
    draw.line(
        [(close_x1 + close_sz - m, cur_y + m), (close_x1 + m, cur_y + close_sz - m)],
        fill=DaylightPorcelainTheme.MUTED_RGB,
        width=max(2, scale),
    )

    attempts_txt = f"Đã giữ {max(1, vm.blocked_attempts)} lần"
    f_attempts = _load_ui_font(s(11.5), bold=False)
    if not is_compact:
        p3_x = p2_x + p2_w + s(8)
        p3_w = _text_width(draw, attempts_txt, f_attempts) + s(18)
        if p3_x + p3_w < close_x1 - s(6):
            draw.rounded_rectangle(
                [p3_x, cur_y, p3_x + p3_w, cur_y + p_h],
                radius=s(6),
                fill=DaylightPorcelainTheme.GLACIER_RGB,
            )
            draw.text((p3_x + s(9), cur_y + s(5)), attempts_txt, font=f_attempts, fill=DaylightPorcelainTheme.MUTED_RGB)
        cur_y += p_h + s(18)
    else:
        cur_y += p_h + s(9)
        p3_w = _text_width(draw, attempts_txt, f_attempts) + s(18)
        draw.rounded_rectangle(
            [cx1 + pad_x, cur_y, cx1 + pad_x + p3_w, cur_y + s(23)],
            radius=s(6),
            fill=DaylightPorcelainTheme.GLACIER_RGB,
        )
        draw.text(
            (cx1 + pad_x + s(9), cur_y + s(4)),
            attempts_txt,
            font=f_attempts,
            fill=DaylightPorcelainTheme.MUTED_RGB,
        )
        cur_y += s(23 + 12)

    # 2. Primary Shield Headline
    headline = (
        f"Đã giữ mạch làm việc sâu trước {blocked_target}"
        if "." in blocked_target
        else f"Đã tạm khóa ứng dụng giải trí {blocked_target}"
    )
    f_title = _load_ui_font(s(19.5 if is_compact else 24), bold=True)
    title_lines = _wrap_text_px(draw, headline, f_title, inner_w, max_lines=2 if is_compact else 3)
    for ln in title_lines:
        draw.text((cx1 + pad_x, cur_y), ln, font=f_title, fill=DaylightPorcelainTheme.INK_RGB)
        cur_y += s(25 if is_compact else 31)
    cur_y += s(8 if is_compact else 12)

    # 3. Cognitive Cost Explanation Body
    body_copy = (
        "Mỗi lần ngắt quãng sang mạng xã hội hoặc trò chơi khiến não bộ cần trung bình "
        '23 phút để khôi phục độ sâu tập trung. Bấm "Quay về" để trở lại Google hoặc cửa sổ làm việc an toàn.'
    )
    f_body = _load_ui_font(s(12.5 if is_compact else 14), bold=False)
    body_lines = _wrap_text_px(draw, body_copy, f_body, inner_w, max_lines=3)
    for ln in body_lines:
        draw.text((cx1 + pad_x, cur_y), ln, font=f_body, fill=DaylightPorcelainTheme.MUTED_RGB)
        cur_y += s(18 if is_compact else 21)
    cur_y += s(7 if is_compact else 11)

    # 4. Non-locking Escape Guarantee Note
    hint_copy = "Nhấn Esc hoặc bấm Quay về để thoát (không khóa chuyển ứng dụng trên Windows)."
    f_hint = _load_ui_font(s(11.5 if is_compact else 12.5), bold=True)
    draw.text(
        (cx1 + pad_x, cur_y),
        _truncate_text_px(draw, hint_copy, f_hint, inner_w),
        font=f_hint,
        fill=DaylightPorcelainTheme.MUTED_RGB,
    )

    # 5. Bottom CTA Buttons (placed cleanly in bottom 0.65..0.93 band of card)
    btn_h = s(38 if is_compact else 42)
    btn_y = cy2 - s(20 if is_compact else 32) - btn_h
    f_cta = _load_ui_font(s(13.5), bold=True)
    f_sec = _load_ui_font(s(12.5), bold=False)

    cta_label = "Quay về"
    cta_w = max(s(124), _text_width(draw, cta_label, f_cta) + s(46))
    cta_x1 = cx1 + pad_x
    cta_x2 = cta_x1 + cta_w
    draw.rounded_rectangle(
        [cta_x1, btn_y, cta_x2, btn_y + btn_h],
        radius=s(9),
        fill=DaylightPorcelainTheme.COBALT_RGB,
    )
    cta_tw = _text_width(draw, cta_label, f_cta)
    draw.text(
        (cta_x1 + (cta_w - cta_tw) // 2, btn_y + s(10 if is_compact else 11)),
        cta_label,
        font=f_cta,
        fill=(255, 255, 255),
    )

    sec_label = "Tắt Hyper Focus"
    sec_w = max(s(136), _text_width(draw, sec_label, f_sec) + s(32))
    sec_x1 = cta_x2 + s(12)
    sec_x2 = sec_x1 + sec_w
    draw.rounded_rectangle(
        [sec_x1, btn_y, sec_x2, btn_y + btn_h],
        radius=s(9),
        fill=DaylightPorcelainTheme.GLACIER_RGB,
        outline=DaylightPorcelainTheme.LINE_RGB,
        width=max(1, scale // 2),
    )
    sec_tw = _text_width(draw, sec_label, f_sec)
    draw.text(
        (sec_x1 + (sec_w - sec_tw) // 2, btn_y + s(10.5 if is_compact else 11.5)),
        sec_label,
        font=f_sec,
        fill=DaylightPorcelainTheme.MUTED_RGB,
    )

    return canvas.resize((vw, vh), Image.Resampling.LANCZOS)


def render_popover_image(vm: WindowsAgentViewModel) -> Any:
    """
    Render the `388px` Daylight Porcelain Windows Tray Popover at 2x supersampling -> LANCZOS.
    """
    from PIL import Image, ImageDraw

    vw = POPOVER_WIDTH
    needs_perm_box = not (vm.uia_available and vm.automation_granted)
    vh = 646 if needs_perm_box else 606
    scale = 2
    sw, sh = vw * scale, vh * scale

    canvas = Image.new("RGB", (sw, sh), DaylightPorcelainTheme.AIR_RGB)
    _paint_porcelain_air_backdrop(canvas)
    draw = ImageDraw.Draw(canvas)

    def s(px: float) -> int:
        return int(round(px * scale))

    # Outer Popover Sheet (inset 6px so top-left (12,12) corner has Daylight Porcelain >= 242 RGB)
    inset = s(5)
    sx1, sy1, sx2, sy2 = inset, inset, sw - inset, sh - inset
    _draw_soft_card_shadow(draw, (sx1, sy1, sx2, sy2), radius=s(13), layers=s(3))
    draw.rounded_rectangle(
        [sx1, sy1, sx2, sy2],
        radius=s(13),
        fill=DaylightPorcelainTheme.SURFACE_RGB,
        outline=DaylightPorcelainTheme.LINE_RGB,
        width=max(2, scale),
    )

    pad_x = sx1 + s(16)
    right_x = sx2 - s(16)
    inner_w = right_x - pad_x
    cur_y = sy1 + s(13)

    # 1. Masthead: Chronometer Brand Mark + "LifeAnalytics" + Status Pill
    mark_cx = pad_x + s(8)
    mark_cy = cur_y + s(10)
    draw.ellipse(
        [mark_cx - s(7.5), mark_cy - s(7.5), mark_cx + s(7.5), mark_cy + s(7.5)],
        outline=DaylightPorcelainTheme.INK_RGB,
        width=max(2, int(round(1.8 * scale))),
    )
    draw.ellipse(
        [mark_cx - s(3), mark_cy - s(3), mark_cx + s(3), mark_cy + s(3)],
        fill=DaylightPorcelainTheme.COBALT_RGB,
    )
    f_brand = _load_ui_font(s(15), bold=True)
    draw.text((pad_x + s(22), cur_y + s(1)), "LifeAnalytics", font=f_brand, fill=DaylightPorcelainTheme.INK_RGB)

    if not vm.is_authenticated:
        status_label = "Đang chờ Google" if vm.is_pairing_in_progress else "Chưa đăng nhập"
        dot_rgb = DaylightPorcelainTheme.COBALT_RGB
    elif vm.auth_unauthorized:
        status_label = "Hết hạn phiên"
        dot_rgb = DaylightPorcelainTheme.COBALT_RGB
    elif vm.is_paused:
        status_label = "Đang tạm dừng"
        dot_rgb = DaylightPorcelainTheme.AMBER_RGB
    elif vm.focus_time_active:
        status_label = "Hyper Focus"
        dot_rgb = DaylightPorcelainTheme.COBALT_RGB
    elif vm.backend_online:
        status_label = "Windows 2s"
        dot_rgb = DaylightPorcelainTheme.MINT_RGB
    else:
        status_label = "Ngoại tuyến"
        dot_rgb = DaylightPorcelainTheme.AMBER_RGB

    f_status = _load_ui_font(s(11), bold=True)
    pill_w = _text_width(draw, status_label, f_status) + s(26)
    pill_x1 = right_x - pill_w
    pill_h = s(22)
    draw.rounded_rectangle(
        [pill_x1, cur_y, right_x, cur_y + pill_h],
        radius=s(11),
        fill=DaylightPorcelainTheme.WELL_RGB,
        outline=DaylightPorcelainTheme.LINE_RGB,
        width=max(1, scale // 2),
    )
    dot_r = s(3.3)
    dot_cx = pill_x1 + s(10)
    dot_cy = cur_y + pill_h // 2
    draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=dot_rgb)
    draw.text((pill_x1 + s(17), cur_y + s(4)), status_label, font=f_status, fill=DaylightPorcelainTheme.INK_RGB)

    cur_y += pill_h + s(11)
    draw.line([(sx1 + scale, cur_y), (sx2 - scale, cur_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)
    cur_y += s(13)

    # 2. Centerpiece: Live Chronometer & Circular Productivity Pulse Dial
    dial_d = s(64)
    dial_x1 = right_x - dial_d
    dial_y1 = cur_y + s(4)
    left_col_w = inner_w - dial_d - s(14)

    badge_bg, badge_fg = _badge_palette_rgb(vm.live_level, vm.live_is_idle)
    badge_txt = "Đang nghỉ" if vm.live_is_idle else vm.localized_category(vm.live_category)
    f_badge = _load_ui_font(s(11), bold=True)
    bw = _text_width(draw, badge_txt, f_badge) + s(16)
    draw.rounded_rectangle([pad_x, cur_y, pad_x + bw, cur_y + s(21)], radius=s(5), fill=badge_bg)
    draw.text((pad_x + s(8), cur_y + s(3)), badge_txt, font=f_badge, fill=badge_fg)

    f_timer = _load_ui_font(s(26), bold=True)
    draw.text(
        (pad_x, cur_y + s(25)),
        vm.format_hms(vm.live_streak_sec),
        font=f_timer,
        fill=DaylightPorcelainTheme.INK_RGB,
    )

    primary_focus = vm.live_domain if vm.live_domain else vm.live_app
    if vm.is_paused:
        secondary_focus = "Đã tạm dừng ghi nhận trong 15 phút"
    elif vm.live_is_idle:
        secondary_focus = "Tạm nghỉ do không thao tác hoặc khóa máy"
    elif vm.live_domain:
        secondary_focus = vm.live_app
    else:
        secondary_focus = "Đang ghi nhận cửa sổ hoạt động" if vm.backend_online else "Đang đo cục bộ trên Windows"

    f_focus_main = _load_ui_font(s(13.5), bold=True)
    f_focus_sub = _load_ui_font(s(11.5), bold=False)
    draw.text(
        (pad_x, cur_y + s(58)),
        _truncate_text_px(draw, primary_focus, f_focus_main, left_col_w),
        font=f_focus_main,
        fill=DaylightPorcelainTheme.INK_RGB,
    )
    draw.text(
        (pad_x, cur_y + s(76)),
        _truncate_text_px(draw, secondary_focus, f_focus_sub, left_col_w),
        font=f_focus_sub,
        fill=DaylightPorcelainTheme.MUTED_RGB,
    )

    # Circular Productivity Pulse Dial
    ring_w = max(4, s(5.5))
    dial_box = [dial_x1, dial_y1, dial_x1 + dial_d, dial_y1 + dial_d]
    draw.ellipse(dial_box, outline=DaylightPorcelainTheme.GLACIER_RGB, width=ring_w)
    pulse_val = max(0.0, min(100.0, float(vm.pulse_score)))
    if pulse_val > 0 or vm.focus_work_sec > 0:
        if pulse_val >= 75:
            ring_rgb = DaylightPorcelainTheme.MINT_RGB
        elif pulse_val >= 60:
            ring_rgb = DaylightPorcelainTheme.COBALT_RGB
        elif pulse_val >= 45:
            ring_rgb = DaylightPorcelainTheme.AMBER_RGB
        else:
            ring_rgb = DaylightPorcelainTheme.CORAL_RGB
        end_deg = -90.0 + (360.0 * (pulse_val / 100.0))
        if end_deg > -89.0:
            draw.arc(dial_box, start=-90, end=end_deg, fill=ring_rgb, width=ring_w)

    f_pulse_num = _load_ui_font(s(16.5), bold=True)
    f_pulse_den = _load_ui_font(s(9.5), bold=False)
    p_str = str(int(round(pulse_val)))
    pw_txt = _text_width(draw, p_str, f_pulse_num)
    dw_txt = _text_width(draw, "/100", f_pulse_den)
    draw.text(
        (dial_x1 + (dial_d - pw_txt) // 2, dial_y1 + s(16)),
        p_str,
        font=f_pulse_num,
        fill=DaylightPorcelainTheme.INK_RGB,
    )
    draw.text(
        (dial_x1 + (dial_d - dw_txt) // 2, dial_y1 + s(36)),
        "/100",
        font=f_pulse_den,
        fill=DaylightPorcelainTheme.MUTED_RGB,
    )

    cur_y += s(99)

    # 16-Block Deep Work Goal Bar
    f_goal = _load_ui_font(s(11.5), bold=False)
    f_pace = _load_ui_font(s(11.5), bold=True)
    goal_txt = f"Tập trung sâu {vm.format_minutes_summary(vm.focus_work_sec)} / {vm.goal_hours:.1f}h"
    draw.text((pad_x, cur_y), goal_txt, font=f_goal, fill=DaylightPorcelainTheme.INK_RGB)
    pace_txt = vm.localized_pace()
    if not vm.backend_online and vm.focus_work_sec <= 0:
        pace_rgb = DaylightPorcelainTheme.MUTED_RGB
    elif "tight" in vm.goal_pace_message.lower():
        pace_rgb = DaylightPorcelainTheme.AMBER_RGB
    else:
        pace_rgb = DaylightPorcelainTheme.MINT_RGB
    pace_w = _text_width(draw, pace_txt, f_pace)
    draw.text((right_x - pace_w, cur_y), pace_txt, font=f_pace, fill=pace_rgb)

    cur_y += s(18)
    gap = s(3)
    blk_w = (inner_w - 15 * gap) / 16.0
    blk_h = s(7)
    total_goal_sec = max(900.0, vm.goal_hours * 3600.0)
    per_blk_sec = total_goal_sec / 16.0
    for idx in range(16):
        bx1 = int(round(pad_x + idx * (blk_w + gap)))
        bx2 = int(round(bx1 + blk_w))
        draw.rounded_rectangle([bx1, cur_y, bx2, cur_y + blk_h], radius=s(2), fill=DaylightPorcelainTheme.GLACIER_RGB)
        rem = max(0.0, vm.focus_work_sec - idx * per_blk_sec)
        ratio = min(1.0, rem / per_blk_sec)
        if ratio > 0.02:
            fx2 = max(bx1 + s(2), int(round(bx1 + (bx2 - bx1) * ratio)))
            draw.rounded_rectangle([bx1, cur_y, fx2, cur_y + blk_h], radius=s(2), fill=DaylightPorcelainTheme.COBALT_RGB)

    cur_y += blk_h + s(13)
    draw.line([(sx1 + scale, cur_y), (sx2 - scale, cur_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)
    cur_y += s(10)

    # 3. 3-Column Daily Telemetry Ledger
    col_w = inner_w // 3
    f_metric_val = _load_ui_font(s(14.5), bold=True)
    f_metric_lbl = _load_ui_font(s(10.8), bold=False)
    metrics = (
        (str(vm.focus_sessions_completed), "Phiên hoàn tất"),
        (f"{vm.distraction_shifts_per_hr:.1f}/h", "Rời mạch/giờ"),
        (f"{vm.comm_shifts_per_hr:.1f}/h", "Trò chuyện/giờ"),
    )
    for idx, (m_val, m_lbl) in enumerate(metrics):
        mx = pad_x + idx * col_w + (s(8) if idx > 0 else 0)
        draw.text((mx, cur_y), m_val, font=f_metric_val, fill=DaylightPorcelainTheme.INK_RGB)
        draw.text((mx, cur_y + s(18)), m_lbl, font=f_metric_lbl, fill=DaylightPorcelainTheme.MUTED_RGB)
        if idx in (1, 2):
            div_x = pad_x + idx * col_w
            draw.line(
                [(div_x, cur_y + s(3)), (div_x, cur_y + s(31))],
                fill=DaylightPorcelainTheme.HAIRLINE_RGB,
                width=scale,
            )

    cur_y += s(40)
    draw.line([(sx1 + scale, cur_y), (sx2 - scale, cur_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)
    cur_y += s(10)

    # 4. Editorial AI Studio Note
    f_note_hdr = _load_ui_font(s(11), bold=False)
    f_note_link = _load_ui_font(s(11), bold=True)
    draw.text((pad_x, cur_y), vm.localized_ai_provider, font=f_note_hdr, fill=DaylightPorcelainTheme.MUTED_RGB)
    ref_txt = "Làm mới"
    draw.text(
        (right_x - _text_width(draw, ref_txt, f_note_link), cur_y),
        ref_txt,
        font=f_note_link,
        fill=DaylightPorcelainTheme.COBALT_RGB,
    )
    cur_y += s(17)

    f_ai_head = _load_ui_font(s(12.2), bold=True)
    for ln in _wrap_text_px(draw, vm.ai_headline, f_ai_head, inner_w, max_lines=2):
        draw.text((pad_x, cur_y), ln, font=f_ai_head, fill=DaylightPorcelainTheme.INK_RGB)
        cur_y += s(15.5)

    cur_y += s(2)
    f_ai_body = _load_ui_font(s(11.2), bold=False)
    for ln in _wrap_text_px(draw, vm.ai_suggestion, f_ai_body, inner_w, max_lines=3):
        draw.text((pad_x, cur_y), ln, font=f_ai_body, fill=DaylightPorcelainTheme.MUTED_RGB)
        cur_y += s(14.5)

    cur_y += s(8)
    draw.line([(sx1 + scale, cur_y), (sx2 - scale, cur_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)

    # 5. Windows UI Automation & Audio Permissions Strip
    if not needs_perm_box:
        cur_y += s(8)
        p_dot_y = cur_y + s(7)
        draw.ellipse(
            [pad_x, p_dot_y - s(3), pad_x + s(6), p_dot_y + s(3)],
            fill=DaylightPorcelainTheme.MINT_RGB,
        )
        draw.text(
            (pad_x + s(12), cur_y),
            "UI Automation (24 trình duyệt) & WASAPI đã sẵn sàng",
            font=_load_ui_font(s(10.8), bold=False),
            fill=DaylightPorcelainTheme.MUTED_RGB,
        )
        set_txt = "Cài đặt"
        draw.text(
            (right_x - _text_width(draw, set_txt, f_note_link), cur_y),
            set_txt,
            font=f_note_link,
            fill=DaylightPorcelainTheme.COBALT_RGB,
        )
        cur_y += s(22)
    else:
        strip_h = s(64)
        draw.rectangle(
            [sx1 + scale, cur_y + scale, sx2 - scale, cur_y + strip_h],
            fill=DaylightPorcelainTheme.AMBER_STRIP_RGB,
        )
        py = cur_y + s(9)
        f_perm = _load_ui_font(s(10.8), bold=True)
        uia_dot = DaylightPorcelainTheme.MINT_RGB if vm.uia_available else DaylightPorcelainTheme.AMBER_RGB
        uia_lbl = "Cửa sổ Win32: Đã bật" if vm.uia_available else "Cửa sổ Win32: Cần kiểm tra"
        draw.ellipse([pad_x, py + s(4), pad_x + s(6), py + s(10)], fill=uia_dot)
        draw.text((pad_x + s(11), py), uia_lbl, font=f_perm, fill=DaylightPorcelainTheme.INK_RGB)

        tab_dot = DaylightPorcelainTheme.MINT_RGB if vm.automation_granted else DaylightPorcelainTheme.AMBER_RGB
        tab_lbl = "Tab UIA: Đã bật" if vm.automation_granted else "Tab UIA: Cần cấp quyền"
        tab_w = _text_width(draw, tab_lbl, f_perm)
        draw.ellipse([right_x - tab_w - s(11), py + s(4), right_x - tab_w - s(5), py + s(10)], fill=tab_dot)
        draw.text((right_x - tab_w, py), tab_lbl, font=f_perm, fill=DaylightPorcelainTheme.INK_RGB)

        btn_py = py + s(22)
        perm_btn_txt = "Mở Quyền riêng tư Windows"
        pb_w = _text_width(draw, perm_btn_txt, f_perm) + s(20)
        draw.rounded_rectangle(
            [pad_x, btn_py, pad_x + pb_w, btn_py + s(24)],
            radius=s(6),
            fill=DaylightPorcelainTheme.SURFACE_RGB,
            outline=DaylightPorcelainTheme.LINE_RGB,
            width=scale,
        )
        draw.text((pad_x + s(10), btn_py + s(5)), perm_btn_txt, font=f_perm, fill=DaylightPorcelainTheme.INK_RGB)

        ms_lbl = "ms-settings:privacy"
        f_ms = _load_ui_font(s(10.5), bold=False)
        draw.text(
            (right_x - _text_width(draw, ms_lbl, f_ms), btn_py + s(5)),
            ms_lbl,
            font=f_ms,
            fill=DaylightPorcelainTheme.MUTED_RGB,
        )
        cur_y += strip_h

    draw.line([(sx1 + scale, cur_y), (sx2 - scale, cur_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)

    # 6. Recessed Hyper Focus Control Dock + Quiet Utility Footer
    footer_h = s(34)
    footer_y = sy2 - footer_h
    draw.rounded_rectangle(
        [sx1 + scale, cur_y + scale, sx2 - scale, sy2 - scale],
        radius=s(12),
        fill=DaylightPorcelainTheme.WELL_RGB,
    )
    dock_y = cur_y + s(10)
    f_dock_title = _load_ui_font(s(12.5), bold=True)
    draw.text((pad_x, dock_y), "Khiên Hyper Focus", font=f_dock_title, fill=DaylightPorcelainTheme.INK_RGB)
    sub_hdr = (
        f"Đã giữ nhịp {vm.blocked_attempts} lần"
        if vm.blocked_attempts > 0
        else "Tạm khóa MXH và trò chơi"
    )
    f_dock_sub = _load_ui_font(s(10.8), bold=vm.blocked_attempts > 0)
    draw.text(
        (right_x - _text_width(draw, sub_hdr, f_dock_sub), dock_y + s(1)),
        sub_hdr,
        font=f_dock_sub,
        fill=DaylightPorcelainTheme.COBALT_RGB if vm.blocked_attempts > 0 else DaylightPorcelainTheme.MUTED_RGB,
    )
    dock_y += s(22)

    # Segmented control 1: Duration (15 / 30 / 50 phút)
    def _draw_segmented(y_pos: int, items: list[tuple[str, int]], selected_val: int) -> int:
        seg_h = s(28)
        draw.rounded_rectangle(
            [pad_x, y_pos, right_x, y_pos + seg_h],
            radius=s(8),
            fill=DaylightPorcelainTheme.SEGMENT_TRACK_RGB,
        )
        n = len(items)
        pad_in = s(3)
        slot_w = (inner_w - 2 * pad_in - (n - 1) * pad_in) / n
        for i, (lbl, val) in enumerate(items):
            ix1 = int(round(pad_x + pad_in + i * (slot_w + pad_in)))
            ix2 = int(round(ix1 + slot_w))
            is_sel = val == selected_val
            if is_sel:
                draw.rounded_rectangle(
                    [ix1, y_pos + pad_in, ix2, y_pos + seg_h - pad_in],
                    radius=s(6),
                    fill=DaylightPorcelainTheme.SURFACE_RGB,
                )
            f_seg = _load_ui_font(s(11.2), bold=is_sel)
            tw = _text_width(draw, lbl, f_seg)
            draw.text(
                (ix1 + (ix2 - ix1 - tw) // 2, y_pos + s(6.5)),
                lbl,
                font=f_seg,
                fill=DaylightPorcelainTheme.INK_RGB if is_sel else DaylightPorcelainTheme.MUTED_RGB,
            )
        return y_pos + seg_h + s(7)

    dock_y = _draw_segmented(
        dock_y,
        [("15 phút", 15), ("30 phút", 30), ("50 phút", 50)],
        vm.selected_minutes,
    )
    dock_y = _draw_segmented(
        dock_y,
        [("Chặn mạng xã hội", 1), ("Chặn cả tin nhắn", 2)],
        vm.selected_block_level,
    )

    # Primary FocusTime Action Button
    act_h = s(34)
    act_rgb = DaylightPorcelainTheme.CORAL_RGB if vm.focus_time_active else DaylightPorcelainTheme.COBALT_RGB
    act_txt = (
        f"Dừng Hyper Focus ({vm.format_hms(vm.focus_time_remaining_sec)})"
        if vm.focus_time_active
        else f"Bật Hyper Focus {vm.selected_minutes} phút"
    )
    draw.rounded_rectangle([pad_x, dock_y, right_x, dock_y + act_h], radius=s(8), fill=act_rgb)
    f_act = _load_ui_font(s(12.5), bold=True)
    act_tw = _text_width(draw, act_txt, f_act)
    draw.text(
        (pad_x + (inner_w - act_tw) // 2, dock_y + s(8.5)),
        act_txt,
        font=f_act,
        fill=(255, 255, 255),
    )

    # 7. Quiet Utility Footer
    draw.line([(sx1 + scale, footer_y), (sx2 - scale, footer_y)], fill=DaylightPorcelainTheme.LINE_RGB, width=scale)
    f_foot = _load_ui_font(s(11.2), bold=False)
    f_foot_cobalt = _load_ui_font(s(11.2), bold=True)
    foot_items = [
        ("Tiếp tục ghi" if vm.is_paused else "Tạm dừng 15p", DaylightPorcelainTheme.MUTED_RGB, f_foot),
        ("Tài khoản", DaylightPorcelainTheme.MUTED_RGB, f_foot),
        ("Bảng điều khiển", DaylightPorcelainTheme.COBALT_RGB, f_foot_cobalt),
        ("Thoát", DaylightPorcelainTheme.MUTED_RGB, f_foot),
    ]
    total_fw = sum(_text_width(draw, t, fn) for t, _, fn in foot_items)
    space_between = max(s(6), (inner_w - total_fw) // (len(foot_items) - 1))
    fx = pad_x
    for idx, (txt, rgb_col, fn) in enumerate(foot_items):
        tw = _text_width(draw, txt, fn)
        if idx == len(foot_items) - 1:
            fx = right_x - tw
        draw.text((fx, footer_y + s(10)), txt, font=fn, fill=rgb_col)
        fx += tw + space_between

    return canvas.resize((vw, vh), Image.Resampling.LANCZOS)


def render_windows_ui_previews(output_dir: str | Path) -> list[Path]:
    """
    Generate all 5 Contract C Daylight Porcelain PNG sheets headlessly via Pillow:
    - `08_windows_popover.png`
    - `09_windows_shield.png`
    - `10_windows_popover_permissions_needed.png`
    - `11_windows_popover_extreme_edge.png`
    - `12_windows_shield_compact_560x390.png`
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 1. Live default Windows Popover (uses real host observation + real live backend if online)
    snap = collect_native_windows_observation(enrich_browser=False)
    live_vm = WindowsAgentViewModel()
    live_vm.is_authenticated = True
    live_vm.backend_online = True
    live_vm.uia_available = True
    live_vm.ax_trusted = True
    live_vm.automation_status = "granted"
    live_vm.apply_local_observation_fallback(snap)
    if live_vm.live_streak_sec <= 0:
        live_vm.live_streak_sec = 940.0
    if live_vm.pulse_score <= 0:
        live_vm.pulse_score = 84.0
    if live_vm.focus_work_sec <= 0:
        live_vm.focus_work_sec = 5400.0

    p08 = out / "08_windows_popover.png"
    render_popover_image(live_vm).save(p08, format="PNG", compress_level=3)

    # 2. Permissions-needed Popover + Active Hyper-Focus VM
    ungranted_vm = WindowsAgentViewModel()
    ungranted_vm.is_authenticated = True
    ungranted_vm.backend_online = True
    ungranted_vm.uia_available = False
    ungranted_vm.ax_trusted = False
    ungranted_vm.automation_status = "needs_consent"
    ungranted_vm.live_app = "Visual Studio Code"
    ungranted_vm.live_domain = "github.com"
    ungranted_vm.live_category = "Coding"
    ungranted_vm.live_level = 2
    ungranted_vm.live_streak_sec = 1485.0
    ungranted_vm.pulse_score = 88.0
    ungranted_vm.focus_work_sec = 6300.0
    ungranted_vm.goal_pace_message = "On pace"
    ungranted_vm.focus_sessions_completed = 3
    ungranted_vm.distraction_shifts_per_hr = 0.8
    ungranted_vm.comm_shifts_per_hr = 1.2
    ungranted_vm.focus_time_active = True
    ungranted_vm.focus_time_remaining_sec = 1640
    ungranted_vm.active_block_level = 2
    ungranted_vm.selected_block_level = 2
    ungranted_vm.selected_minutes = 50
    ungranted_vm.blocked_attempts = 4
    ungranted_vm.ai_provider = "openai:gpt-4o-mini"
    ungranted_vm.ai_headline = "Đang giữ mạch lập trình sâu trên github.com (Windows)"
    ungranted_vm.ai_suggestion = (
        "Bạn đã hoàn thành 1h 45m làm việc sâu hôm nay với chỉ số nhịp 88/100. "
        "Duy trì chu kỳ hiện tại thêm 20 phút trước khi nghỉ mắt."
    )

    p10 = out / "10_windows_popover_permissions_needed.png"
    render_popover_image(ungranted_vm).save(p10, format="PNG", compress_level=3)

    # 3. Full Desktop Viewport Shield (`1280x800`) & Compact Floating Shield (`560x390`)
    p09 = out / "09_windows_shield.png"
    render_shield_image(ungranted_vm, blocked_target="facebook.com", viewport_size=(1280, 800)).save(
        p09,
        format="PNG",
        compress_level=3,
    )

    p12 = out / "12_windows_shield_compact_560x390.png"
    render_shield_image(
        ungranted_vm,
        blocked_target="facebook.com",
        viewport_size=(SHIELD_WIDTH, SHIELD_HEIGHT),
    ).save(p12, format="PNG", compress_level=3)

    # 4. Extreme Edge-Case Long Typography Truncation Popover
    extreme_vm = WindowsAgentViewModel()
    extreme_vm.is_authenticated = True
    extreme_vm.backend_online = True
    extreme_vm.uia_available = True
    extreme_vm.ax_trusted = True
    extreme_vm.automation_status = "granted"
    extreme_vm.live_is_idle = True
    extreme_vm.live_app = (
        "Microsoft Edge Dev Canary Edition - Very Long Window Name Exceeding Two Hundred "
        "Characters To Probe Layout Stability And Tail Truncation Without Clipping On Windows 11"
    )
    extreme_vm.live_domain = "sub.deeply-nested.enterprise-documentation-portal-with-very-long-hostname.example.org"
    extreme_vm.live_category = "Entertainment"
    extreme_vm.live_level = -2
    extreme_vm.live_streak_sec = 0.0
    extreme_vm.pulse_score = 42.0
    extreme_vm.focus_work_sec = 14400.0
    extreme_vm.goal_pace_message = "Goal met!"
    extreme_vm.ai_headline = (
        "Tiêu đề ghi chú cực dài vượt quá hai dòng nhằm kiểm tra giới hạn hiển thị "
        "và cắt đuôi mượt mà của khung Popover 388px trên Windows 10/11"
    )
    extreme_vm.ai_suggestion = (
        "Nội dung hướng dẫn chi tiết dài hơn ba dòng văn bản liên tục để xác nhận khung bố cục 388px "
        "luôn giữ nguyên đường kẻ phân tách 1px và không bao giờ tràn ra ngoài mép cửa sổ."
    )

    p11 = out / "11_windows_popover_extreme_edge.png"
    render_popover_image(extreme_vm).save(p11, format="PNG", compress_level=3)

    return [p08, p09, p10, p11, p12]


def verify_windows_shield_self_test() -> dict[str, Any]:
    """
    Execute Contract C `--verify-shield-self-test` verification across:
    1. 24-browser registry & Level 1 / Level 2 rule engine
    2. Safe Search (`google.com`, `bing.com`, `duckduckgo.com`) & `deep-work-time` Shield exemptions
    3. Microsoft Edge `\\u200b` zero-width space title inference
    4. `560x390` non-locking floating `FloatingShieldWindowSpec` geometry & `Esc` dismiss + 5.0s cooldown
    5. Rendered `560x390` Porcelain & Cobalt CTA pixel audit (`non_background_pixels > 2000`, `cobalt_bottom_pixels > 300`).
    """
    if len(ALL_WINDOWS_BROWSER_EXES) != 24 or SUPPORTED_WINDOWS_BROWSERS_COUNT != 24:
        raise RuntimeError(f"Expected 24 supported Windows browsers, got {len(ALL_WINDOWS_BROWSER_EXES)}")

    def _obs(
        app_name: str,
        exe_name: str,
        domain: str = "",
        window_title: str = "",
        url: str = "",
        app_category: str = "",
    ) -> NativeWindowsObservation:
        return NativeWindowsObservation(
            source="windows_native_app",
            os_platform="windows",
            supported_browsers_count=24,
            hwnd=1001,
            pid=4242,
            app_name=app_name,
            app_category=app_category,
            exe_name=exe_name,
            exe_path=f"C:\\Program Files\\{app_name}\\{exe_name}",
            bundle_id=exe_name,
            domain=domain,
            window_title=window_title or app_name,
            url=url,
            idle_seconds=0.0,
            is_audible=False,
            is_locked=False,
            uia_available=True,
            ax_trusted=True,
            automation_status="granted",
            timestamp="2026-12-07T12:00:00Z",
        )

    for fb_dom in ("facebook.com", "web.facebook.com", "m.facebook.com"):
        snap = _obs("Google Chrome", "chrome.exe", domain=fb_dom, window_title="Facebook", url=f"https://{fb_dom}/")
        hit = WindowsHyperFocusRules.match_blocked_target(snap, block_level=1)
        if hit != fb_dom:
            raise RuntimeError(f"Expected {fb_dom} to be blocked, got {hit!r}")

    valorant_snap = _obs(
        "VALORANT",
        "valorant-win64-shipping.exe",
        window_title="VALORANT  ",
        app_category="windows.category.games",
    )
    if WindowsHyperFocusRules.match_blocked_target(valorant_snap, block_level=1) != "VALORANT":
        raise RuntimeError("Expected VALORANT native Windows game to be blocked at Level 1")

    discord_snap = _obs("Discord", "discord.exe", window_title="#general - Discord")
    if WindowsHyperFocusRules.match_blocked_target(discord_snap, block_level=1) is not None:
        raise RuntimeError("Expected Discord native app NOT to be blocked at Level 1")
    if WindowsHyperFocusRules.match_blocked_target(discord_snap, block_level=2) != "Discord":
        raise RuntimeError("Expected Discord native app to be blocked at Level 2")

    google_search = _obs(
        "Google Chrome",
        "chrome.exe",
        domain="google.com",
        window_title="facebook - Google Search",
        url="https://www.google.com/search?q=facebook",
    )
    if (
        WindowsHyperFocusRules.match_blocked_target(
            google_search,
            block_level=2,
            dynamic_targets={"google.com"},
        )
        is not None
    ):
        raise RuntimeError("Expected google.com search for facebook to remain exempt")

    shield_tab = _obs(
        "Microsoft Edge",
        "msedge.exe",
        domain="deep-work-time.streamlit.app",
        window_title="Đã giữ mạch làm việc sâu trước facebook.com",
        url="https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com",
    )
    if WindowsHyperFocusRules.match_blocked_target(shield_tab, block_level=2) is not None:
        raise RuntimeError("Expected deep-work-time FocusTime shield page to remain exempt")

    clean_edge, edge_dom = infer_windows_browser_context_from_title(
        "facebook - Google Search and 3 more pages - Personal - Microsoft\u200b Edge"
    )
    if "Microsoft" in clean_edge or edge_dom != "google.com":
        raise RuntimeError(f"Unexpected Edge U+200B title inference: {(clean_edge, edge_dom)!r}")

    _, shield_inferred = infer_windows_browser_context_from_title(
        "Đã giữ nhịp làm việc sâu trước facebook.com - Microsoft\u200b Edge"
    )
    if "facebook" in shield_inferred:
        raise RuntimeError(f"Shield title falsely inferred facebook: {shield_inferred!r}")

    cfg = WindowsAppConfig()
    if DEFAULT_DASHBOARD_URL != "https://deep-work-time.streamlit.app" or DEFAULT_SAFE_RETURN_URL != "https://www.google.com":
        raise RuntimeError("Unexpected default cloud shield or safe return URL")

    now_val = [100.0]
    vm = WindowsAgentViewModel(config=cfg, clock=lambda: now_val[0])
    vm.focus_time_active = True
    vm.focus_time_remaining_sec = 1500
    vm.blocked_attempts = 2

    escape_triggered = False

    def _on_return() -> None:
        nonlocal escape_triggered
        escape_triggered = True
        vm.dismiss_shield_and_return_to_work()

    win_spec = FloatingShieldWindowSpec(
        blocked_target="facebook.com",
        on_return_to_work=_on_return,
        on_emergency_stop=vm.stop_focus_time_now,
    )
    if (win_spec.width, win_spec.height) != (560, 390):
        raise RuntimeError(f"Expected 560x390 shield window, got {win_spec.width}x{win_spec.height}")
    if not (win_spec.can_become_key and win_spec.can_become_main and win_spec.topmost and win_spec.non_locking):
        raise RuntimeError("FloatingShieldWindowSpec violated non-locking focusable invariants")

    win_spec.handle_key_down("Escape")
    if not escape_triggered or not vm.grace_cooldown.is_active():
        raise RuntimeError("Expected Escape key on shield to trigger return callback and 5.0s grace cooldown")

    rendered = render_shield_image(vm, blocked_target="facebook.com", viewport_size=(560, 390)).convert("RGB")
    pw, ph = rendered.size
    if (pw, ph) != (560, 390):
        raise RuntimeError(f"Rendered shield size mismatch: {pw}x{ph}")

    top_left_px = rendered.getpixel((12, 12))
    if min(top_left_px) < 235:
        raise RuntimeError(f"Expected Daylight Porcelain corner >= 235, got {top_left_px}")

    raw = rendered.tobytes()
    non_background_pixels = 0
    cobalt_bottom_pixels = 0
    bottom_start_y = int(ph * 0.65)
    bottom_end_y = int(ph * 0.96)
    row_stride = pw * 3
    for y in range(ph):
        row_off = y * row_stride
        in_bottom = bottom_start_y <= y <= bottom_end_y
        for x_off in range(0, row_stride, 3):
            r = raw[row_off + x_off]
            g = raw[row_off + x_off + 1]
            b = raw[row_off + x_off + 2]
            if r < 230 or g < 230 or b < 230:
                non_background_pixels += 1
            if in_bottom and b > 180 and (b - r) > 90:
                cobalt_bottom_pixels += 1

    if non_background_pixels <= 2000:
        raise RuntimeError(f"Rendered shield appears blank (non_background_pixels={non_background_pixels})")
    if cobalt_bottom_pixels <= 300:
        raise RuntimeError(f"Primary Cobalt 'Quay về' button missing (cobalt_bottom_pixels={cobalt_bottom_pixels})")

    return {
        "status": "ok",
        "os_platform": "windows",
        "supported_browsers_count": SUPPORTED_WINDOWS_BROWSERS_COUNT,
        "window_width": win_spec.width,
        "window_height": win_spec.height,
        "level": win_spec.level,
        "topmost": win_spec.topmost,
        "non_locking": win_spec.non_locking,
        "can_become_key": win_spec.can_become_key,
        "can_become_main": win_spec.can_become_main,
        "escape_dismiss_ok": escape_triggered,
        "grace_cooldown_sec": round(vm.grace_cooldown.remaining_seconds(), 2),
        "non_background_pixels": non_background_pixels,
        "cobalt_bottom_pixels": cobalt_bottom_pixels,
    }


# ==============================================================================
# Live Windows 10/11 System Tray (`Shell_NotifyIconW`) + Tkinter Porcelain GUI
# ==============================================================================


def _append_diagnostic_log(config_dir: Path, message: str) -> None:
    """Append a bounded runtime diagnostic line to `%APPDATA%\\LifeAnalytics\\agent.log`."""
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        log_path = config_dir / "agent.log"
        if log_path.exists() and log_path.stat().st_size > 262_144:
            tail = log_path.read_text(encoding="utf-8", errors="ignore")[-65_536:]
            log_path.write_text(tail, encoding="utf-8")
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message.rstrip()}\n")
    except Exception:  # noqa: BLE001
        pass


class Win32SystemTrayIcon:
    """
    Native Win32 `Shell_NotifyIconW` Notification Area controller running its own
    hidden Win32 message pump thread on `sys.platform == "win32"` with 64-bit-safe
    `argtypes`/`restype`, `TaskbarCreated` auto-recovery, and native context menu.
    """

    WM_NULL = 0x0000
    WM_USER = 0x0400
    WM_TRAYICON = WM_USER + 20
    WM_DESTROY = 0x0002
    WM_CLOSE = 0x0010
    WM_COMMAND = 0x0111
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    NIN_SELECT = WM_USER + 0

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002

    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004

    CMD_OPEN_POPOVER = 1001
    CMD_REQUEST_PERMISSIONS = 1002
    CMD_TASKBAR_SETTINGS = 1003
    CMD_STARTUP_SETTINGS = 1004
    CMD_OPEN_DASHBOARD = 1005
    CMD_QUIT = 1006

    def __init__(
        self,
        icon_path: Path,
        tooltip: str,
        on_left_click: Callable[[], None],
        on_right_click: Callable[[], None] | None = None,
        on_request_permissions: Callable[[], None] | None = None,
        on_open_taskbar_settings: Callable[[], None] | None = None,
        on_open_startup_settings: Callable[[], None] | None = None,
        on_open_dashboard: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        log_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.icon_path = icon_path
        self.tooltip = tooltip[:127]
        self.on_left_click = on_left_click
        self.on_right_click = on_right_click or on_left_click
        self.on_request_permissions = on_request_permissions
        self.on_open_taskbar_settings = on_open_taskbar_settings
        self.on_open_startup_settings = on_open_startup_settings
        self.on_open_dashboard = on_open_dashboard
        self.on_quit = on_quit
        self._log = log_fn or (lambda _msg: None)
        self._hwnd: int = 0
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._nid_lock = threading.Lock()
        self._wndproc_ref: Any = None
        self._nid: Any = None

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        self._thread = threading.Thread(target=self._win32_loop, name="LifeAnalyticsWin32Tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3.0)
        return self._hwnd != 0

    def update_tooltip(self, text: str) -> None:
        self.tooltip = text[:127]
        if sys.platform != "win32" or not self._hwnd or self._nid is None:
            return
        try:
            import ctypes

            with self._nid_lock:
                if self._nid is None or not self._hwnd:
                    return
                self._nid.szTip = self.tooltip
                ctypes.windll.shell32.Shell_NotifyIconW(self.NIM_MODIFY, ctypes.byref(self._nid))
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        if sys.platform != "win32" or not self._hwnd:
            return
        try:
            import ctypes

            with self._nid_lock:
                if self._nid is not None:
                    ctypes.windll.shell32.Shell_NotifyIconW(self.NIM_DELETE, ctypes.byref(self._nid))
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self._hwnd), self.WM_CLOSE, 0, 0)
        except Exception:  # noqa: BLE001
            pass
        self._hwnd = 0

    def _win32_loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            LRESULT = ctypes.c_ssize_t
            WNDPROCTYPE = ctypes.WINFUNCTYPE(
                LRESULT,
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            )

            class WNDCLASSEXW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.UINT),
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROCTYPE),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                    ("hIconSm", wintypes.HICON),
                ]

            class NOTIFYICONDATAW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("hWnd", wintypes.HWND),
                    ("uID", wintypes.UINT),
                    ("uFlags", wintypes.UINT),
                    ("uCallbackMessage", wintypes.UINT),
                    ("hIcon", wintypes.HICON),
                    ("szTip", wintypes.WCHAR * 128),
                    ("dwState", wintypes.DWORD),
                    ("dwStateMask", wintypes.DWORD),
                    ("szInfo", wintypes.WCHAR * 256),
                    ("uTimeoutOrVersion", wintypes.UINT),
                    ("szInfoTitle", wintypes.WCHAR * 64),
                    ("dwInfoFlags", wintypes.DWORD),
                ]

            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE

            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = LRESULT
            user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
            user32.RegisterClassExW.restype = wintypes.ATOM
            user32.CreateWindowExW.argtypes = [
                wintypes.DWORD,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.DWORD,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.HWND,
                wintypes.HMENU,
                wintypes.HINSTANCE,
                ctypes.c_void_p,
            ]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.DestroyWindow.argtypes = [wintypes.HWND]
            user32.DestroyWindow.restype = wintypes.BOOL
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.PostMessageW.restype = wintypes.BOOL
            user32.PostQuitMessage.argtypes = [ctypes.c_int]
            user32.PostQuitMessage.restype = None
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = wintypes.BOOL
            user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.TranslateMessage.restype = wintypes.BOOL
            user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DispatchMessageW.restype = LRESULT
            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
            user32.LoadIconW.restype = wintypes.HICON
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT
            user32.SetForegroundWindow.argtypes = [wintypes.HWND]
            user32.SetForegroundWindow.restype = wintypes.BOOL
            user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            user32.GetCursorPos.restype = wintypes.BOOL
            user32.CreatePopupMenu.argtypes = []
            user32.CreatePopupMenu.restype = wintypes.HMENU
            user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
            user32.AppendMenuW.restype = wintypes.BOOL
            user32.TrackPopupMenu.argtypes = [
                wintypes.HMENU,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.HWND,
                ctypes.c_void_p,
            ]
            user32.TrackPopupMenu.restype = wintypes.BOOL
            user32.DestroyMenu.argtypes = [wintypes.HMENU]
            user32.DestroyMenu.restype = wintypes.BOOL

            shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
            shell32.Shell_NotifyIconW.restype = wintypes.BOOL
            ctypes.windll.shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
            ctypes.windll.shell32.Shell_NotifyIconW.restype = wintypes.BOOL
            ctypes.windll.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            ctypes.windll.user32.PostMessageW.restype = wintypes.BOOL

            wm_taskbar_created = int(user32.RegisterWindowMessageW("TaskbarCreated") or 0)

            def _show_context_menu(hwnd: int) -> None:
                MF_STRING = 0x0000
                MF_SEPARATOR = 0x0800
                TPM_RIGHTBUTTON = 0x0002
                TPM_RETURNCMD = 0x0100
                hmenu = user32.CreatePopupMenu()
                if not hmenu:
                    self.on_right_click()
                    return
                try:
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_OPEN_POPOVER, "Mở bảng điều khiển nhanh LifeAnalytics")
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_REQUEST_PERMISSIONS, "Cấp quyền tự động (Mở App diagnostics)")
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_TASKBAR_SETTINGS, "Hiện icon khay hệ thống (Taskbar)")
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_STARTUP_SETTINGS, "Tự bật khi mở máy (Startup)")
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_OPEN_DASHBOARD, "Mở Dashboard Web")
                    user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                    user32.AppendMenuW(hmenu, MF_STRING, self.CMD_QUIT, "Thoát LifeAnalytics")
                    pt = wintypes.POINT(0, 0)
                    user32.GetCursorPos(ctypes.byref(pt))
                    user32.SetForegroundWindow(hwnd)
                    cmd = int(
                        user32.TrackPopupMenu(
                            hmenu,
                            TPM_RIGHTBUTTON | TPM_RETURNCMD,
                            int(pt.x),
                            int(pt.y),
                            0,
                            hwnd,
                            None,
                        )
                        or 0
                    )
                    user32.PostMessageW(hwnd, self.WM_NULL, 0, 0)
                    if cmd == self.CMD_OPEN_POPOVER:
                        self.on_right_click()
                    elif cmd == self.CMD_REQUEST_PERMISSIONS and self.on_request_permissions is not None:
                        self.on_request_permissions()
                    elif cmd == self.CMD_TASKBAR_SETTINGS and self.on_open_taskbar_settings is not None:
                        self.on_open_taskbar_settings()
                    elif cmd == self.CMD_STARTUP_SETTINGS and self.on_open_startup_settings is not None:
                        self.on_open_startup_settings()
                    elif cmd == self.CMD_OPEN_DASHBOARD and self.on_open_dashboard is not None:
                        self.on_open_dashboard()
                    elif cmd == self.CMD_QUIT and self.on_quit is not None:
                        self.on_quit()
                finally:
                    user32.DestroyMenu(hmenu)

            def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
                if wm_taskbar_created and msg == wm_taskbar_created and self._nid is not None:
                    with self._nid_lock:
                        shell32.Shell_NotifyIconW(self.NIM_ADD, ctypes.byref(self._nid))
                    return 0
                if msg == self.WM_TRAYICON:
                    event = lparam & 0xFFFF
                    if event in (self.WM_LBUTTONUP, self.NIN_SELECT):
                        self.on_left_click()
                    elif event == self.WM_LBUTTONDBLCLK:
                        self.on_right_click()
                    elif event == self.WM_RBUTTONUP:
                        _show_context_menu(hwnd)
                    return 0
                if msg == self.WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == self.WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

            self._wndproc_ref = WNDPROCTYPE(_wnd_proc)
            hinst = kernel32.GetModuleHandleW(None)
            class_name = f"LifeAnalyticsTrayWnd_{os.getpid()}"

            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = class_name
            user32.RegisterClassExW(ctypes.byref(wc))

            hwnd = user32.CreateWindowExW(
                0,
                class_name,
                "LifeAnalyticsTrayHost",
                0,
                0,
                0,
                0,
                0,
                None,
                None,
                hinst,
                None,
            )
            self._hwnd = int(hwnd or 0)
            if not self._hwnd:
                self._log(f"CreateWindowExW failed: err={ctypes.get_last_error()}")
                self._ready.set()
                return

            hicon = None
            if self.icon_path.exists():
                IMAGE_ICON = 1
                LR_LOADFROMFILE = 0x0010
                LR_DEFAULTSIZE = 0x0040
                hicon = user32.LoadImageW(
                    None,
                    str(self.icon_path),
                    IMAGE_ICON,
                    0,
                    0,
                    LR_LOADFROMFILE | LR_DEFAULTSIZE,
                )
            if not hicon:
                IDI_APPLICATION = 32512
                hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = self.NIF_MESSAGE | self.NIF_ICON | self.NIF_TIP
            nid.uCallbackMessage = self.WM_TRAYICON
            nid.hIcon = hicon
            nid.szTip = self.tooltip
            with self._nid_lock:
                self._nid = nid
                ok_add = bool(shell32.Shell_NotifyIconW(self.NIM_ADD, ctypes.byref(nid)))
            if not ok_add:
                self._log(f"Shell_NotifyIconW NIM_ADD failed: err={ctypes.get_last_error()}")
            self._ready.set()

            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:  # noqa: BLE001
            self._log(f"Win32 tray loop error: {traceback.format_exc()}")
            self._ready.set()


def same_widget_shape(old: Any, new: Any) -> bool:
    """True when two Tk widget trees hold the same widget classes in the same order."""
    a, b = old.winfo_children(), new.winfo_children()
    return (
        old.winfo_class() == new.winfo_class()
        and len(a) == len(b)
        and all(same_widget_shape(x, y) for x, y in zip(a, b))
    )


def copy_widget_options(old: Any, new: Any) -> None:
    """Update `old` in place to look like `new`, touching only the options that differ."""
    for opt in new.keys():
        # Tk callbacks die with the widget that registered them, so `old` keeps its own command.
        if opt != "command" and str(old.cget(opt)) != str(new.cget(opt)):
            old.configure({opt: new.cget(opt)})
    for x, y in zip(old.winfo_children(), new.winfo_children()):
        copy_widget_options(x, y)


class WindowsTrayApplication:
    """
    Full Windows 10/11 System Tray Application combining:
    - Per-Monitor-V2 High-DPI awareness
    - Win32 `Shell_NotifyIconW` System Tray icon
    - `388px` Borderless Daylight Porcelain Tkinter Popover anchored to `SPI_GETWORKAREA`
    - Non-locking `560x390` `TopMost` Floating Porcelain Hyper-Focus Shield (`Esc` / `"Quay về"`)
    - Single-Instance `127.0.0.1` deep-link (`lifeanalytics://`) listener
    - 2.0s local telemetry / 5.0s cloud heartbeat / 0.6s Hyper-Focus guard timers.
    """

    def __init__(self, vm: WindowsAgentViewModel | None = None) -> None:
        self.vm = vm or WindowsAgentViewModel()
        self.root: Any = None
        self.popover_win: Any = None
        self.shield_win: Any = None
        self.tray_icon: Win32SystemTrayIcon | None = None
        self.ipc_server: SingleInstanceDeepLinkServer | None = None
        self._popover_visible = False
        self._show_manual_token = False
        self._ui_queue: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._hb_lock = threading.Lock()
        self._guard_lock = threading.Lock()
        self._stopping = False

    def _log(self, msg: str) -> None:
        _append_diagnostic_log(self.vm.config.config_dir, msg)

    def _post_to_ui(self, fn: Callable[[], None]) -> None:
        """Thread-safe marshal from worker / Win32 threads onto the Tkinter main thread."""
        if not self._stopping:
            self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        if self._stopping or self.root is None:
            return
        for _ in range(40):
            try:
                cb = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                cb()
            except Exception:  # noqa: BLE001
                self._log(f"UI callback error: {traceback.format_exc()}")
        if not self._stopping:
            self.root.after(60, self._drain_ui_queue)

    def _run_bg(self, label: str, fn: Callable[[], Any]) -> None:
        def _target() -> None:
            try:
                fn()
            except Exception:  # noqa: BLE001
                self._log(f"Background task [{label}] error: {traceback.format_exc()}")

        threading.Thread(target=_target, name=f"LifeAnalytics-{label}", daemon=True).start()

    def _resolve_icon_path(self) -> Path:
        base_dir = Path(__file__).resolve().parent
        candidates = [
            base_dir / "build" / "AppIcon.ico",
            Path(getattr(sys, "_MEIPASS", base_dir)) / "AppIcon.ico",
            Path(sys.executable).resolve().parent / "AppIcon.ico",
        ]
        for c in candidates:
            if c.exists():
                return c
        return candidates[0]

    def run(self) -> int:
        import tkinter as tk

        enable_windows_high_dpi()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("LifeAnalytics")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_popover)

        self.ipc_server = SingleInstanceDeepLinkServer(
            on_deep_link=lambda url: self._post_to_ui(lambda u=url: self._on_ipc_deep_link(u)),
            config_dir=self.vm.config.config_dir,
            on_activate=lambda: self._post_to_ui(self.show_popover),
        )
        if not self.ipc_server.start():
            return 0

        self.vm.on_status_update = lambda tip: self.tray_icon.update_tooltip(tip) if self.tray_icon else None
        self.vm.on_ui_refresh = lambda: self._post_to_ui(self._refresh_open_windows)
        self.vm.on_present_shield = lambda target, exe, hwnd: self._post_to_ui(
            lambda t=target: self.present_shield(t),
        )
        self.vm.on_dismiss_shield = lambda: self._post_to_ui(self.dismiss_shield)

        self.tray_icon = Win32SystemTrayIcon(
            icon_path=self._resolve_icon_path(),
            tooltip=self.vm.tray_tooltip_text(),
            on_left_click=lambda: self._post_to_ui(self.toggle_popover),
            on_right_click=lambda: self._post_to_ui(self.show_popover),
            on_request_permissions=lambda: self._run_bg("request_permissions", self.vm.request_permissions_now),
            on_open_taskbar_settings=lambda: self._run_bg("taskbar_settings", self.vm.open_windows_taskbar_settings),
            on_open_startup_settings=lambda: self._run_bg("startup_settings", self.vm.open_windows_startup_settings),
            on_open_dashboard=lambda: webbrowser.open(self.vm.dashboard_url),
            on_quit=lambda: self._post_to_ui(self._quit_app),
            log_fn=self._log,
        )
        tray_ok = self.tray_icon.start()
        self._log(f"WindowsTrayApplication started (tray_ok={tray_ok}, authenticated={self.vm.is_authenticated})")

        self.root.after(60, self._drain_ui_queue)
        self._schedule_timers()
        if not self.vm.is_authenticated:
            self.root.after(350, self._auto_prompt_initial_pairing)
        else:
            self.root.after(
                100,
                lambda: self._run_bg("initial_heartbeat", lambda: self.vm.tick_heartbeat(force_cloud=True)),
            )

        try:
            self.root.mainloop()
        except Exception:  # noqa: BLE001
            self._log(f"Tk mainloop exception: {traceback.format_exc()}")
        finally:
            self._stopping = True
            if self.tray_icon is not None:
                self.tray_icon.stop()
            if self.ipc_server is not None:
                self.ipc_server.stop()
        return 0

    def _auto_prompt_initial_pairing(self) -> None:
        if not self.vm.is_authenticated:
            self.show_popover()
            self._run_bg("initial_pair", lambda: self.vm.begin_google_browser_pairing(open_browser=True))

    def _on_ipc_deep_link(self, raw_url: str) -> None:
        self._run_bg("ipc_deep_link", lambda: self.vm.handle_deep_link_url(raw_url))
        self.show_popover()

    def _schedule_timers(self) -> None:
        def _telemetry_loop() -> None:
            if self._stopping:
                return
            if self._hb_lock.acquire(blocking=False):
                def _hb_worker() -> None:
                    try:
                        self.vm.tick_heartbeat()
                        if self.vm.is_pairing_in_progress:
                            self.vm.poll_pair_session_once()
                    except Exception:  # noqa: BLE001
                        self._log(f"Heartbeat worker error: {traceback.format_exc()}")
                    finally:
                        self._hb_lock.release()

                threading.Thread(target=_hb_worker, name="LifeAnalyticsHeartbeat", daemon=True).start()
            elif self.vm.is_pairing_in_progress:
                self._run_bg("pair_poll", self.vm.poll_pair_session_once)
            if not self._stopping and self.root is not None:
                self.root.after(int(self.vm.local_telemetry_interval_sec * 1000), _telemetry_loop)

        def _guard_loop() -> None:
            if self._stopping:
                return
            if self._guard_lock.acquire(blocking=False):
                def _guard_worker() -> None:
                    try:
                        self.vm.tick_fast_hyperfocus_guard()
                    except Exception:  # noqa: BLE001
                        self._log(f"Guard worker error: {traceback.format_exc()}")
                    finally:
                        self._guard_lock.release()

                threading.Thread(target=_guard_worker, name="LifeAnalyticsGuard", daemon=True).start()
            if not self._stopping and self.root is not None:
                self.root.after(int(self.vm.hyperfocus_guard_interval_sec * 1000), _guard_loop)

        self.root.after(1500, _telemetry_loop)
        self.root.after(600, _guard_loop)

    def toggle_popover(self) -> None:
        if self._popover_visible:
            self.hide_popover()
        else:
            self.show_popover()

    def hide_popover(self) -> None:
        self._popover_visible = False
        if self.popover_win is not None:
            try:
                self.popover_win.withdraw()
            except Exception:  # noqa: BLE001
                pass

    def show_popover(self) -> None:
        import tkinter as tk

        if self.popover_win is None or not self.popover_win.winfo_exists():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg=DaylightPorcelainTheme.LINE)
            win.bind("<Escape>", lambda _e: self.hide_popover())
            self.popover_win = win

        self._rebuild_popover_contents()
        self.popover_win.update_idletasks()
        req_h = max(360, int(self.popover_win.winfo_reqheight()))
        screen, work, cursor = query_windows_screen_and_workarea()
        x, y, w, h = compute_popover_anchor_rect(
            screen=screen,
            work_area=work,
            cursor_pos=cursor,
            popover_width=POPOVER_WIDTH,
            popover_height=req_h,
        )
        self.popover_win.geometry(f"{w}x{h}+{x}+{y}")
        self.popover_win.deiconify()
        self.popover_win.lift()
        try:
            self.popover_win.focus_force()
        except Exception:  # noqa: BLE001
            pass
        self._popover_visible = True

    def _refresh_open_windows(self) -> None:
        if self._popover_visible and self.popover_win is not None and self.popover_win.winfo_exists():
            self._rebuild_popover_contents()

    def _rebuild_popover_contents(self) -> None:
        import tkinter as tk

        if self.popover_win is None:
            return
        previous = self.popover_win.winfo_children()
        outer = tk.Frame(self.popover_win, bg=DaylightPorcelainTheme.SURFACE, padx=0, pady=0)

        # 1. Masthead
        mast = tk.Frame(outer, bg=DaylightPorcelainTheme.SURFACE, padx=16, pady=11)
        mast.pack(fill="x")
        tk.Label(
            mast,
            text="● LifeAnalytics",
            font=("Segoe UI", 12, "bold"),
            fg=DaylightPorcelainTheme.INK,
            bg=DaylightPorcelainTheme.SURFACE,
        ).pack(side="left")

        tk.Button(
            mast,
            text="─",
            font=("Segoe UI", 9, "bold"),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.GLACIER,
            relief="flat",
            padx=6,
            pady=2,
            cursor="hand2",
            command=self.hide_popover,
        ).pack(side="right", padx=(6, 0))

        status_txt = (
            ("Đang chờ Google" if self.vm.is_pairing_in_progress else "Chưa đăng nhập")
            if not self.vm.is_authenticated
            else ("Hyper Focus" if self.vm.focus_time_active else ("Windows 2s" if self.vm.backend_online else "Cục bộ"))
        )
        tk.Label(
            mast,
            text=status_txt,
            font=("Segoe UI", 9, "bold"),
            fg=DaylightPorcelainTheme.COBALT if self.vm.focus_time_active else DaylightPorcelainTheme.INK,
            bg=DaylightPorcelainTheme.WELL,
            padx=9,
            pady=3,
        ).pack(side="right")

        tk.Frame(outer, bg=DaylightPorcelainTheme.LINE, height=1).pack(fill="x")

        if not self.vm.is_authenticated:
            auth_box = tk.Frame(outer, bg=DaylightPorcelainTheme.SURFACE, padx=16, pady=14)
            auth_box.pack(fill="x")
            tk.Label(
                auth_box,
                text="Chào mừng tới LifeAnalytics Windows",
                font=("Segoe UI", 12, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.SURFACE,
                anchor="w",
            ).pack(fill="x")
            tk.Label(
                auth_box,
                text="Đăng nhập bằng Google để đo thời gian tập trung, bật Khiên Hyper Focus và đồng bộ dữ liệu riêng.",
                font=("Segoe UI", 9),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.SURFACE,
                wraplength=352,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(4, 10))
            tk.Button(
                auth_box,
                text="Mở lại trang đăng nhập Google" if self.vm.is_pairing_in_progress else "Đăng nhập bằng Google",
                font=("Segoe UI", 10, "bold"),
                fg="#FFFFFF",
                bg=DaylightPorcelainTheme.COBALT,
                activebackground="#1D4ED8",
                activeforeground="#FFFFFF",
                relief="flat",
                pady=8,
                cursor="hand2",
                command=lambda: self._run_bg("google_pair", lambda: self.vm.begin_google_browser_pairing(open_browser=True)),
            ).pack(fill="x")

            if self.vm.active_pair_code:
                code_card = tk.Frame(auth_box, bg=DaylightPorcelainTheme.COBALT_SOFT, padx=10, pady=8)
                code_card.pack(fill="x", pady=(10, 0))
                tk.Label(
                    code_card,
                    text=f"Mã ghép nối: {self.vm.formatted_pair_code(self.vm.active_pair_code)}",
                    font=("Consolas", 10, "bold"),
                    fg=DaylightPorcelainTheme.COBALT,
                    bg=DaylightPorcelainTheme.COBALT_SOFT,
                ).pack(anchor="w")

            if self._show_manual_token:
                tok_entry = tk.Entry(auth_box, show="*", font=("Consolas", 9))
                tok_entry.pack(fill="x", pady=(8, 4))

                def _save_tok() -> None:
                    val = tok_entry.get().strip()
                    if val:
                        self.vm.config.update(device_token=val, api_key=val)
                        self._run_bg("complete_pairing", self.vm.complete_pairing)

                tk.Button(
                    auth_box,
                    text="Lưu Device Token & Kết nối",
                    font=("Segoe UI", 9, "bold"),
                    relief="flat",
                    bg=DaylightPorcelainTheme.GLACIER,
                    fg=DaylightPorcelainTheme.INK,
                    command=_save_tok,
                ).pack(fill="x")
            else:
                tk.Button(
                    auth_box,
                    text="Hoặc dán Device Token có sẵn (la_dev_...)",
                    font=("Segoe UI", 8),
                    relief="flat",
                    bg=DaylightPorcelainTheme.SURFACE,
                    fg=DaylightPorcelainTheme.MUTED,
                    command=self._toggle_manual_token,
                ).pack(anchor="w", pady=(8, 0))
        else:
            # 2. Live Activity & Pulse
            center = tk.Frame(outer, bg=DaylightPorcelainTheme.SURFACE, padx=16, pady=12)
            center.pack(fill="x")
            top_row = tk.Frame(center, bg=DaylightPorcelainTheme.SURFACE)
            top_row.pack(fill="x")

            left = tk.Frame(top_row, bg=DaylightPorcelainTheme.SURFACE)
            left.pack(side="left", fill="x", expand=True)
            cat_txt = "Đang nghỉ" if self.vm.live_is_idle else self.vm.localized_category(self.vm.live_category)
            tk.Label(
                left,
                text=cat_txt,
                font=("Segoe UI", 9, "bold"),
                fg=DaylightPorcelainTheme.COBALT,
                bg=DaylightPorcelainTheme.COBALT_SOFT,
                padx=7,
                pady=2,
            ).pack(anchor="w")
            tk.Label(
                left,
                text=self.vm.format_hms(self.vm.live_streak_sec),
                font=("Consolas", 21, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.SURFACE,
            ).pack(anchor="w", pady=(2, 0))
            tk.Label(
                left,
                text=(self.vm.live_domain or self.vm.live_app)[:42],
                font=("Segoe UI", 10, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.SURFACE,
            ).pack(anchor="w")

            pulse_box = tk.Frame(top_row, bg=DaylightPorcelainTheme.GLACIER, padx=12, pady=10)
            pulse_box.pack(side="right")
            tk.Label(
                pulse_box,
                text=f"{int(round(self.vm.pulse_score))}",
                font=("Consolas", 15, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.GLACIER,
            ).pack()
            tk.Label(
                pulse_box,
                text="/100",
                font=("Segoe UI", 8),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.GLACIER,
            ).pack()

            goal_row = tk.Frame(center, bg=DaylightPorcelainTheme.SURFACE)
            goal_row.pack(fill="x", pady=(8, 0))
            tk.Label(
                goal_row,
                text=f"Tập trung sâu {self.vm.format_minutes_summary(self.vm.focus_work_sec)} / {self.vm.goal_hours:.1f}h",
                font=("Segoe UI", 9),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.SURFACE,
            ).pack(side="left")
            tk.Label(
                goal_row,
                text=self.vm.localized_pace(),
                font=("Segoe UI", 9, "bold"),
                fg=DaylightPorcelainTheme.MINT,
                bg=DaylightPorcelainTheme.SURFACE,
            ).pack(side="right")

            tk.Frame(outer, bg=DaylightPorcelainTheme.LINE, height=1).pack(fill="x")

            # 3. AI Studio Note
            note = tk.Frame(outer, bg=DaylightPorcelainTheme.SURFACE, padx=16, pady=10)
            note.pack(fill="x")
            tk.Label(
                note,
                text=self.vm.ai_headline,
                font=("Segoe UI", 9, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.SURFACE,
                wraplength=352,
                justify="left",
                anchor="w",
            ).pack(fill="x")
            tk.Label(
                note,
                text=self.vm.ai_suggestion,
                font=("Segoe UI", 9),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.SURFACE,
                wraplength=352,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(2, 0))

            tk.Frame(outer, bg=DaylightPorcelainTheme.LINE, height=1).pack(fill="x")

            # 4. Hyper Focus Control Dock
            dock = tk.Frame(outer, bg=DaylightPorcelainTheme.WELL, padx=16, pady=11)
            dock.pack(fill="x")
            hdr = tk.Frame(dock, bg=DaylightPorcelainTheme.WELL)
            hdr.pack(fill="x")
            tk.Label(
                hdr,
                text="Khiên Hyper Focus",
                font=("Segoe UI", 10, "bold"),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.WELL,
            ).pack(side="left")
            tk.Label(
                hdr,
                text=f"Đã giữ nhịp {self.vm.blocked_attempts} lần"
                if self.vm.blocked_attempts > 0
                else "Tạm khóa MXH & game",
                font=("Segoe UI", 8),
                fg=DaylightPorcelainTheme.COBALT if self.vm.blocked_attempts > 0 else DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.WELL,
            ).pack(side="right")

            dur_row = tk.Frame(dock, bg=DaylightPorcelainTheme.WELL)
            dur_row.pack(fill="x", pady=(6, 4))
            for mins in (15, 30, 50):
                is_sel = self.vm.selected_minutes == mins
                tk.Button(
                    dur_row,
                    text=f"{mins} phút",
                    font=("Segoe UI", 9, "bold" if is_sel else "normal"),
                    bg=DaylightPorcelainTheme.SURFACE if is_sel else DaylightPorcelainTheme.SEGMENT_TRACK,
                    fg=DaylightPorcelainTheme.INK if is_sel else DaylightPorcelainTheme.MUTED,
                    relief="flat",
                    state="disabled" if self.vm.focus_time_active else "normal",
                    command=lambda m=mins: self._select_minutes(m),
                ).pack(side="left", expand=True, fill="x", padx=2)

            lvl_row = tk.Frame(dock, bg=DaylightPorcelainTheme.WELL)
            lvl_row.pack(fill="x", pady=(0, 8))
            for label, lvl in (("Chặn mạng xã hội", 1), ("Chặn cả tin nhắn", 2)):
                is_sel = self.vm.selected_block_level == lvl
                tk.Button(
                    lvl_row,
                    text=label,
                    font=("Segoe UI", 9, "bold" if is_sel else "normal"),
                    bg=DaylightPorcelainTheme.SURFACE if is_sel else DaylightPorcelainTheme.SEGMENT_TRACK,
                    fg=DaylightPorcelainTheme.INK if is_sel else DaylightPorcelainTheme.MUTED,
                    relief="flat",
                    state="disabled" if self.vm.focus_time_active else "normal",
                    command=lambda lv=lvl: self._select_level(lv),
                ).pack(side="left", expand=True, fill="x", padx=2)

            tk.Button(
                dock,
                text=(
                    f"Dừng Hyper Focus ({self.vm.format_hms(self.vm.focus_time_remaining_sec)})"
                    if self.vm.focus_time_active
                    else f"Bật Hyper Focus {self.vm.selected_minutes} phút"
                ),
                font=("Segoe UI", 10, "bold"),
                fg="#FFFFFF",
                bg=DaylightPorcelainTheme.CORAL if self.vm.focus_time_active else DaylightPorcelainTheme.COBALT,
                relief="flat",
                pady=7,
                cursor="hand2",
                command=lambda: self._run_bg("toggle_focus", self.vm.toggle_focus_time),
            ).pack(fill="x")

        tk.Frame(outer, bg=DaylightPorcelainTheme.LINE, height=1).pack(fill="x")

        # 4b. Windows Permissions & Telemetry Diagnostics Strip (always accessible)
        perm_bar = tk.Frame(outer, bg=DaylightPorcelainTheme.SURFACE, padx=16, pady=9)
        perm_bar.pack(fill="x")
        perm_badges = tk.Frame(perm_bar, bg=DaylightPorcelainTheme.SURFACE)
        perm_badges.pack(fill="x")
        tk.Label(
            perm_badges,
            text="Cửa sổ Win32: Đã bật",
            font=("Segoe UI", 8, "bold"),
            fg=DaylightPorcelainTheme.MINT,
            bg=DaylightPorcelainTheme.MINT_SOFT,
            padx=7,
            pady=2,
        ).pack(side="left")
        uia_ok = self.vm.automation_granted or self.vm.uia_available
        tk.Label(
            perm_badges,
            text="Tab UIA (24 trình duyệt): Đã bật" if uia_ok else "Tab UIA: Cần kiểm tra",
            font=("Segoe UI", 8, "bold"),
            fg=DaylightPorcelainTheme.MINT if uia_ok else DaylightPorcelainTheme.AMBER,
            bg=DaylightPorcelainTheme.MINT_SOFT if uia_ok else DaylightPorcelainTheme.AMBER_SOFT,
            padx=7,
            pady=2,
        ).pack(side="left", padx=(6, 0))
        tk.Button(
            perm_bar,
            text="Cấp quyền tự động (Mở App diagnostics)",
            font=("Segoe UI", 8, "bold"),
            fg=DaylightPorcelainTheme.COBALT,
            bg=DaylightPorcelainTheme.COBALT_SOFT,
            activebackground="#DCE7FE",
            relief="flat",
            pady=5,
            cursor="hand2",
            command=lambda: self._run_bg("request_permissions", self.vm.request_permissions_now),
        ).pack(fill="x", pady=(6, 4))

        quick_perm_row = tk.Frame(perm_bar, bg=DaylightPorcelainTheme.SURFACE)
        quick_perm_row.pack(fill="x")
        for lbl, cmd in (
            ("Quyền đọc app", lambda: self._run_bg("appdiag_settings", self.vm.open_windows_privacy_settings)),
            ("Hiện icon khay", lambda: self._run_bg("taskbar_settings", self.vm.open_windows_taskbar_settings)),
            ("Tự bật máy", lambda: self._run_bg("startup_settings", self.vm.open_windows_startup_settings)),
        ):
            tk.Button(
                quick_perm_row,
                text=lbl,
                font=("Segoe UI", 7),
                fg=DaylightPorcelainTheme.INK,
                bg=DaylightPorcelainTheme.GLACIER,
                relief="flat",
                pady=3,
                cursor="hand2",
                command=cmd,
            ).pack(side="left", expand=True, fill="x", padx=2)

        if not self.vm.is_running_as_admin():
            tk.Button(
                perm_bar,
                text="Cấp quyền Admin (UAC) để đọc app chạy quyền Admin",
                font=("Segoe UI", 7),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.SURFACE,
                relief="flat",
                pady=2,
                cursor="hand2",
                command=self._elevate_uac_and_hand_off,
            ).pack(anchor="w", pady=(3, 0))

        tk.Frame(outer, bg=DaylightPorcelainTheme.LINE, height=1).pack(fill="x")

        # 5. Footer
        foot = tk.Frame(outer, bg=DaylightPorcelainTheme.WELL, padx=16, pady=8)
        foot.pack(fill="x")
        btn_row = tk.Frame(foot, bg=DaylightPorcelainTheme.WELL)
        btn_row.pack(fill="x")
        if self.vm.is_authenticated:
            tk.Button(
                btn_row,
                text="Tiếp tục ghi" if self.vm.is_paused else "Tạm dừng 15p",
                font=("Segoe UI", 8),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.WELL,
                relief="flat",
                command=self.vm.toggle_pause_15_min,
            ).pack(side="left")
            tk.Button(
                btn_row,
                text="Đăng xuất",
                font=("Segoe UI", 8),
                fg=DaylightPorcelainTheme.MUTED,
                bg=DaylightPorcelainTheme.WELL,
                relief="flat",
                command=self.vm.sign_out_and_reset_account,
            ).pack(side="left", padx=8)
        tk.Button(
            btn_row,
            text="Bảng điều khiển",
            font=("Segoe UI", 8, "bold"),
            fg=DaylightPorcelainTheme.COBALT,
            bg=DaylightPorcelainTheme.WELL,
            relief="flat",
            command=lambda: webbrowser.open(self.vm.dashboard_url),
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="Thoát",
            font=("Segoe UI", 8),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.WELL,
            relief="flat",
            command=self._quit_app,
        ).pack(side="right")
        tk.Label(
            foot,
            text="Đang chạy nền ở khay hệ thống (góc dưới bên phải)",
            font=("Segoe UI", 7),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.WELL,
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # Built off screen: the status refreshes every 2s and redrawing the whole panel made it flicker.
        if len(previous) == 1 and same_widget_shape(previous[0], outer):
            copy_widget_options(previous[0], outer)
            outer.destroy()
            return
        for child in previous:
            child.destroy()
        outer.pack(fill="both", expand=True, padx=1, pady=1)

    def _toggle_manual_token(self) -> None:
        self._show_manual_token = not self._show_manual_token
        self._rebuild_popover_contents()

    def _select_minutes(self, mins: int) -> None:
        self.vm.selected_minutes = mins
        self._rebuild_popover_contents()

    def _select_level(self, lvl: int) -> None:
        self.vm.selected_block_level = lvl
        self._rebuild_popover_contents()

    def present_shield(self, blocked_target: str) -> None:
        """Present the non-locking `560x390` `TopMost` floating Porcelain Hyper-Focus Shield."""
        import tkinter as tk

        if self.shield_win is None or not self.shield_win.winfo_exists():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg=DaylightPorcelainTheme.LINE)
            self.shield_win = win

        for child in self.shield_win.winfo_children():
            child.destroy()

        on_return = lambda: self.vm.dismiss_shield_and_return_to_work()  # noqa: E731
        on_stop = lambda: self._run_bg("stop_focus", self.vm.stop_focus_time_now)  # noqa: E731

        self.shield_win.bind("<Escape>", lambda _e: on_return())

        card = tk.Frame(self.shield_win, bg=DaylightPorcelainTheme.SURFACE, padx=26, pady=22)
        card.pack(fill="both", expand=True, padx=1, pady=1)

        top = tk.Frame(card, bg=DaylightPorcelainTheme.SURFACE)
        top.pack(fill="x")
        tk.Label(
            top,
            text="deep-work-time · Hyper Focus đang bật",
            font=("Segoe UI", 9, "bold"),
            fg=DaylightPorcelainTheme.COBALT,
            bg=DaylightPorcelainTheme.COBALT_SOFT,
            padx=9,
            pady=4,
        ).pack(side="left")
        rem_label = (
            f"Còn lại {self.vm.format_hms(self.vm.focus_time_remaining_sec)}"
            if self.vm.focus_time_remaining_sec > 0
            else "Phiên bảo vệ đang hoạt động"
        )
        tk.Label(
            top,
            text=rem_label,
            font=("Consolas", 9, "bold"),
            fg=DaylightPorcelainTheme.MINT,
            bg=DaylightPorcelainTheme.MINT_SOFT,
            padx=9,
            pady=4,
        ).pack(side="left", padx=6)
        tk.Button(
            top,
            text="✕",
            font=("Segoe UI", 9, "bold"),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.GLACIER,
            relief="flat",
            padx=7,
            pady=2,
            command=on_return,
        ).pack(side="right")

        tk.Label(
            card,
            text=f"Đã giữ {max(1, self.vm.blocked_attempts)} lần",
            font=("Segoe UI", 9),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.GLACIER,
            padx=8,
            pady=3,
        ).pack(anchor="w", pady=(8, 10))

        headline = (
            f"Đã giữ mạch làm việc sâu trước {blocked_target}"
            if "." in blocked_target
            else f"Đã tạm khóa ứng dụng giải trí {blocked_target}"
        )
        tk.Label(
            card,
            text=headline,
            font=("Segoe UI", 15, "bold"),
            fg=DaylightPorcelainTheme.INK,
            bg=DaylightPorcelainTheme.SURFACE,
            wraplength=504,
            justify="left",
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            card,
            text=(
                "Mỗi lần ngắt quãng sang mạng xã hội hoặc trò chơi khiến não bộ cần trung bình "
                '23 phút để khôi phục độ sâu tập trung. Bấm "Quay về" để trở lại Google hoặc cửa sổ làm việc an toàn.'
            ),
            font=("Segoe UI", 10),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.SURFACE,
            wraplength=504,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(10, 8))

        tk.Label(
            card,
            text="Nhấn Esc hoặc bấm Quay về để thoát (không khóa chuyển ứng dụng).",
            font=("Segoe UI", 9, "bold"),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.SURFACE,
            anchor="w",
        ).pack(fill="x")

        btns = tk.Frame(card, bg=DaylightPorcelainTheme.SURFACE)
        btns.pack(fill="x", side="bottom", pady=(14, 0))
        tk.Button(
            btns,
            text="Quay về",
            font=("Segoe UI", 10, "bold"),
            fg="#FFFFFF",
            bg=DaylightPorcelainTheme.COBALT,
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=22,
            pady=8,
            cursor="hand2",
            command=on_return,
        ).pack(side="left")
        tk.Button(
            btns,
            text="Tắt Hyper Focus",
            font=("Segoe UI", 9),
            fg=DaylightPorcelainTheme.MUTED,
            bg=DaylightPorcelainTheme.GLACIER,
            relief="flat",
            padx=14,
            pady=8,
            cursor="hand2",
            command=on_stop,
        ).pack(side="left", padx=10)

        _, work, _ = query_windows_screen_and_workarea()
        sx, sy, sw, sh = compute_centered_shield_rect(work, SHIELD_WIDTH, SHIELD_HEIGHT)
        self.shield_win.geometry(f"{sw}x{sh}+{sx}+{sy}")
        self.shield_win.deiconify()
        self.shield_win.lift()
        try:
            self.shield_win.focus_force()
        except Exception:  # noqa: BLE001
            pass

    def dismiss_shield(self) -> None:
        if self.shield_win is not None and self.shield_win.winfo_exists():
            try:
                self.shield_win.withdraw()
            except Exception:  # noqa: BLE001
                pass

    def _elevate_uac_and_hand_off(self) -> None:
        if self.ipc_server is not None:
            self.ipc_server.stop()
        if self.vm.relaunch_elevated_uac():
            self._quit_app()
        elif self.ipc_server is not None:
            self.ipc_server.start()

    def _quit_app(self) -> None:
        self._stopping = True
        if self.tray_icon is not None:
            self.tray_icon.stop()
        if self.ipc_server is not None:
            self.ipc_server.stop()
        if self.root is not None:
            self.root.quit()
